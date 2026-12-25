#!/usr/bin/env python3
"""Read-only project state inspector for the interactive jhf-kr-patch-guide skill."""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
import tempfile
from pathlib import Path
from typing import Any

REPORT_TYPE = "guide_state_inspection"
SCHEMA_VERSION = "0.2"
TITLE_RE = re.compile(r"^[A-Za-z0-9._-]+$")
DECISION_ID_RE = re.compile(r"\b(D-\d{3,})\b")
HYPOTHESIS_ID_RE = re.compile(r"\b(H-\d{3,})\b")

FILE_ATTRIBUTE_REPARSE_POINT = 0x0400
IO_REPARSE_TAG_MOUNT_POINT = 0xA0000003
IO_REPARSE_TAG_SYMLINK = 0xA000000C

STAGE_BANDS: dict[int, str] = {
    1: "pre-Stage",
    2: "pre-Stage",
    3: "pre-Stage",
    4: "Stage 0",
    5: "Stage 1",
    6: "Stage 2~3",
    7: "Stage 2~4",
    8: "Stage 5T~7P",
}

PHASE_NAMES: dict[int, str] = {
    1: "workspace_and_safety",
    2: "research_and_triage",
    3: "static_container_and_surface",
    4: "cli_and_reports",
    5: "workbook_canon_and_promotion",
    6: "font_launcher_and_hook",
    7: "sealed_build_deploy_and_qa",
    8: "release_l4_and_handoff",
}

PHASE_REFERENCES: dict[int, list[str]] = {
    1: ["workspace-and-path-contract.md", "evidence-and-safety-gates.md"],
    2: ["skill-and-tool-research.md", "engine-triage-and-profile.md"],
    3: [
        "ghidra-and-abi-analysis.md",
        "container-and-repack-analysis.md",
        "surface-and-runtime-ownership.md",
        "encoding-and-font-analysis.md",
    ],
    4: ["pipeline-architecture.md", "report-contracts.md"],
    5: ["workbook-and-promotion.md", "canon-and-translation-quality.md"],
    6: ["encoding-and-font-analysis.md", "launcher-and-runtime-hook.md"],
    7: ["build-deploy-and-verify.md", "troubleshooting-and-repair.md"],
    8: ["release-and-handoff.md"],
}

PHASE_SKILLS: dict[int, str] = {
    1: "jhf-kr-patch-guide",
    2: "game-engine-structure-scan",
    3: "jhf-kr-patch",
    4: "jhf-kr-patch-guide",
    5: "jhf-kr-patch",
    6: "jhf-kr-patch",
    7: "jhf-kr-patch",
    8: "jhf-kr-patch",
}

PHASE_NEXT_GATES: dict[int, str] = {
    1: "workspace_readiness_review",
    2: "engine_triage_review",
    3: "extraction_review",
    4: "pipeline_bootstrap_review",
    5: "workbook_preflight_review",
    6: "font_and_launcher_review",
    7: "build_apply_and_regression_review",
    8: "release_gate_review",
}


class GuideInspectionError(Exception):
    """Domain error with stable machine-readable code and path-free English message."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


def configure_utf8_stdio() -> None:
    """Ensure UTF-8 output on legacy Windows console code pages."""
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


def validate_title(title: str) -> str:
    if not title or len(title) > 64:
        raise GuideInspectionError("ERR_GUIDE_TITLE_INVALID", "title length must be between 1 and 64")
    if title in (".", "..") or title.startswith(("-", ".")):
        raise GuideInspectionError("ERR_GUIDE_TITLE_INVALID", "title cannot be dot segment or start with '-' or '.'")
    if not TITLE_RE.fullmatch(title):
        raise GuideInspectionError("ERR_GUIDE_TITLE_INVALID", "title contains disallowed characters")
    return title


def is_reparse_stat(st: os.stat_result) -> bool:
    if stat.S_ISLNK(st.st_mode):
        return True
    if os.name == "nt":
        attrs = getattr(st, "st_file_attributes", 0)
        if attrs & FILE_ATTRIBUTE_REPARSE_POINT:
            tag = getattr(st, "st_reparse_tag", 0)
            if tag in (IO_REPARSE_TAG_MOUNT_POINT, IO_REPARSE_TAG_SYMLINK):
                return True
    return False


def is_reparse_path(path: Path) -> bool:
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return is_reparse_stat(st)


def validate_root_dir(raw_path: str, kind: str, must_exist: bool) -> Path:
    path = Path(raw_path)
    if is_reparse_path(path):
        raise GuideInspectionError("ERR_GUIDE_ROOT_SYMLINK", f"{kind} root must not be a symlink or junction")
    if must_exist:
        if not path.exists():
            raise GuideInspectionError("ERR_GUIDE_ROOT_MISSING", f"{kind} root does not exist")
        if not path.is_dir():
            raise GuideInspectionError("ERR_GUIDE_ROOT_NOT_DIR", f"{kind} root is not a directory")
    elif path.exists() and not path.is_dir():
        raise GuideInspectionError("ERR_GUIDE_ROOT_NOT_DIR", f"{kind} root exists and is not a directory")
    return path.resolve(strict=False)


def path_is_same_or_within(child: Path, parent: Path) -> bool:
    """Compare paths using samefile across parents to block extended/UNC path aliases."""
    if not parent.exists():
        try:
            child.resolve(strict=False).relative_to(parent.resolve(strict=False))
            return True
        except ValueError:
            return False
    parent_res = parent.resolve(strict=False)
    probe = child.resolve(strict=False)
    for cand in (child, probe, *child.parents, *probe.parents):
        if not cand.exists():
            continue
        try:
            if os.path.samefile(cand, parent_res):
                return True
        except OSError:
            continue
    try:
        probe.relative_to(parent_res)
        return True
    except ValueError:
        return False


def ensure_out_outside_game_root(out_path: Path, game_root: Path | None) -> None:
    if game_root is None:
        return
    if path_is_same_or_within(out_path, game_root):
        raise GuideInspectionError("ERR_GUIDE_OUT_IN_GAME_ROOT", "output path must not reside inside game root")


def write_report_atomic(out_path: Path, payload: dict[str, Any]) -> None:
    """Write report via temp file + os.replace so hardlink targets cannot be mutated in place."""
    if is_reparse_path(out_path):
        raise GuideInspectionError("ERR_GUIDE_OUT_SYMLINK", "output path must not be a symlink or junction")
    parent = out_path.parent
    parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    tmp_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            prefix=".guide_inspect_",
            suffix=".tmp",
            dir=str(parent),
            delete=False,
        ) as handle:
            tmp_name = handle.name
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, out_path)
        tmp_name = None
    except OSError as exc:
        raise GuideInspectionError("ERR_GUIDE_OUT_WRITE_FAILED", f"failed to write report: {type(exc).__name__}") from exc
    finally:
        if tmp_name is not None:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def safe_resolve_child(root: Path, rel_path: str) -> Path | None:
    """Resolve a POSIX relative path strictly inside root, rejecting reparse segments."""
    if not rel_path or "\\" in rel_path or ":" in rel_path or "\x00" in rel_path:
        return None
    parts = rel_path.split("/")
    if any(p in ("", ".", "..") for p in parts):
        return None
    cur = root
    for part in parts:
        cur = cur / part
        if is_reparse_path(cur):
            return None
    try:
        resolved = cur.resolve(strict=False)
        resolved.relative_to(root)
    except (OSError, ValueError):
        return None
    return resolved


def rel_exists_file(root: Path, rel_path: str) -> bool:
    resolved = safe_resolve_child(root, rel_path)
    return resolved is not None and resolved.is_file()


def rel_dir_nonempty(root: Path, rel_path: str) -> bool:
    resolved = safe_resolve_child(root, rel_path)
    if resolved is None or not resolved.is_dir():
        return False
    try:
        with os.scandir(resolved) as it:
            for entry in it:
                if is_reparse_path(Path(entry.path)):
                    continue
                return True
    except OSError:
        return False
    return False


def find_tooling_cli_files(dev_root: Path) -> list[str]:
    """Check dev:tooling/*/cli.py with depth 2 and symlink blocking."""
    tooling_dir = safe_resolve_child(dev_root, "tooling")
    if tooling_dir is None or not tooling_dir.is_dir():
        return []
    found: list[str] = []
    try:
        with os.scandir(tooling_dir) as it:
            entries = sorted(it, key=lambda e: e.name)
    except OSError:
        return []
    for entry in entries:
        epath = Path(entry.path)
        if is_reparse_path(epath):
            continue
        try:
            if not entry.is_dir(follow_symlinks=False):
                continue
        except OSError:
            continue
        rel = f"tooling/{entry.name}/cli.py"
        if rel_exists_file(dev_root, rel):
            found.append(rel)
    return found


def read_json_safe(
    root: Path,
    root_kind: str,
    rel_path: str,
    warnings: list[str],
) -> tuple[bool, dict[str, Any] | None, bool]:
    """Return (exists, parsed_dict, malformed)."""
    resolved = safe_resolve_child(root, rel_path)
    if resolved is None or not resolved.is_file():
        return False, None, False
    try:
        raw = resolved.read_text(encoding="utf-8")
        obj = json.loads(raw)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        warnings.append(f"malformed_report_json:{root_kind}:{rel_path}")
        return True, None, True
    if not isinstance(obj, dict):
        warnings.append(f"malformed_report_json:{root_kind}:{rel_path}")
        return True, None, True
    return True, obj, False


def parse_guide_state_md(dev_root: Path, rel_path: str) -> tuple[list[str], list[str], list[int], list[str]]:
    """Extract decisions, open items, skipped phases, and unverified hypotheses from guide_state markdown."""
    resolved = safe_resolve_child(dev_root, rel_path)
    if resolved is None or not resolved.is_file():
        return [], [], [], []
    try:
        text = resolved.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return [], [], [], []

    recorded: list[str] = []
    open_ids: list[str] = []
    skipped_phases: list[int] = []
    unverified_hypotheses: list[str] = []
    section = ""

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.startswith("## "):
            header = line[3:].strip().lower()
            if header.startswith("phase progress"):
                section = "phase_progress"
            elif header.startswith("decision log"):
                section = "decision_log"
            elif header.startswith("user claims"):
                section = "user_claims"
            elif header.startswith("open frontier"):
                section = "open_frontier"
            else:
                section = ""
            continue
        if section == "phase_progress" and line.startswith("|"):
            cells = [c.strip().strip("`") for c in line.strip("|").split("|")]
            if len(cells) < 4 or set(cells[0]) <= {"-"}:
                continue
            if cells[0].isdigit():
                pnum = int(cells[0])
                if 1 <= pnum <= 8 and cells[3].lower() == "skipped" and pnum not in skipped_phases:
                    skipped_phases.append(pnum)
        elif section == "decision_log" and line.startswith("|"):
            cells = [c.strip().strip("`") for c in line.strip("|").split("|")]
            if not cells or cells[0] in ("ID", "---") or set(cells[0]) <= {"-"}:
                continue
            match = DECISION_ID_RE.search(cells[0])
            if not match:
                continue
            did = match.group(1)
            row_status = cells[-1].lower() if len(cells) >= 2 else "confirmed"
            if row_status == "confirmed" and did not in recorded:
                recorded.append(did)
            elif row_status in ("revisit", "open", "pending") and did not in open_ids:
                open_ids.append(did)
        elif section == "user_claims" and line.startswith("|"):
            cells = [c.strip().strip("`") for c in line.strip("|").split("|")]
            if len(cells) < 6 or cells[0] in ("ID", "---") or set(cells[0]) <= {"-"}:
                continue
            hmatch = HYPOTHESIS_ID_RE.search(cells[0])
            if not hmatch:
                continue
            # Ignore untouched template placeholder rows whose hypothesis cell still contains angle brackets.
            if "<" in cells[2]:
                continue
            hid = hmatch.group(1)
            if cells[-1].lower() == "unverified" and hid not in unverified_hypotheses:
                unverified_hypotheses.append(hid)
        elif section == "open_frontier" and (line.startswith("- ") or line.startswith("* ")):
            item = line[2:].strip()
            if not item or "<" in item:
                continue
            qmatch = re.match(r"^((?:Q|D-)\d+)\s*:", item)
            if qmatch and qmatch.group(1) not in open_ids:
                open_ids.append(qmatch.group(1))
    skipped_phases.sort()
    return recorded, open_ids, skipped_phases, unverified_hypotheses


def build_phase_entry(
    phase: int,
    status: str,
    present: list[str],
    missing: list[str],
    notes: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "phase": phase,
        "name": PHASE_NAMES[phase],
        "stage_band": STAGE_BANDS[phase],
        "status": status,
        "present_artifacts": present,
        "missing_artifacts": missing,
        "notes": notes or [],
    }


def inspect_project(
    dev_root: Path,
    title: str,
    artifact_dir: Path | None,
    game_root: Path | None,
) -> dict[str, Any]:
    warnings: list[str] = []
    errors: list[str] = []
    missing_scaffolds: list[str] = []

    art_is_default = artifact_dir is None
    eff_artifact = dev_root / "analysis_out" if artifact_dir is None else artifact_dir
    if artifact_dir is not None and is_reparse_path(artifact_dir):
        raise GuideInspectionError("ERR_GUIDE_ROOT_SYMLINK", "artifact root must not be a symlink or junction")

    inspection_roots = {
        "dev": "provided",
        "artifact": "default_dev_analysis_out" if art_is_default else "provided",
        "game": "provided" if game_root is not None else "not_provided",
    }

    overlap = False
    if game_root is not None:
        if path_is_same_or_within(dev_root, game_root) or path_is_same_or_within(game_root, dev_root):
            overlap = True
            warnings.append("in_place_game_root_overlap")

    # Phase 1: Workspace, path contract, safety & readiness
    p1_present: list[str] = []
    p1_missing: list[str] = []
    guide_state_rel = f"tooling/notes/{title}_guide_state.md"
    session_boot_rel = "tooling/notes/session_boot.md"
    master_status_rel = f"tooling/notes/{title}_master_status.md"
    source_lock_rel = f"tooling/config/{title}_source_lock.json"
    readiness_rel = f"reports/{title}_readiness_report.json"

    for rel, label in (
        (guide_state_rel, f"dev:{guide_state_rel}"),
        (session_boot_rel, f"dev:{session_boot_rel}"),
        (master_status_rel, f"dev:{master_status_rel}"),
        (".gitignore", "dev:.gitignore"),
    ):
        if rel_exists_file(dev_root, rel):
            p1_present.append(label)
        else:
            p1_missing.append(label)
            if rel in (guide_state_rel, session_boot_rel, master_status_rel):
                missing_scaffolds.append(label)

    cfg_example_found = False
    for rel in (".jhf-kr-patch/config.json.example", "patch.config.json.example"):
        if rel_exists_file(dev_root, rel):
            p1_present.append(f"dev:{rel}")
            cfg_example_found = True
    if not cfg_example_found:
        p1_missing.append("dev:.jhf-kr-patch/config.json.example")

    sl_exists, _, sl_bad = read_json_safe(dev_root, "dev", source_lock_rel, warnings)
    if sl_exists and not sl_bad:
        p1_present.append(f"dev:{source_lock_rel}")
    elif not sl_exists:
        p1_missing.append(f"dev:{source_lock_rel}")
    else:
        p1_missing.append(f"dev:{source_lock_rel}")

    rd_exists, _, rd_bad = read_json_safe(eff_artifact, "artifact", readiness_rel, warnings)
    if rd_exists and not rd_bad:
        p1_present.append(f"artifact:{readiness_rel}")
    elif not rd_exists:
        p1_missing.append(f"artifact:{readiness_rel}")

    orig_bad = False
    if game_root is not None:
        orig_exists, _, orig_bad = read_json_safe(game_root, "game", "_originals/manifest.json", warnings)
        if orig_exists and not orig_bad:
            p1_present.append("game:_originals/manifest.json")
        else:
            p1_missing.append("game:_originals/manifest.json")

    (
        recorded_decision_ids,
        open_decision_ids,
        skipped_phases,
        unverified_hypothesis_ids,
    ) = parse_guide_state_md(dev_root, guide_state_rel)

    p1_has_malformed = sl_bad or rd_bad or orig_bad
    if overlap:
        p1_status = "needs_review"
    elif p1_has_malformed:
        p1_status = "needs_review"
    elif (
        f"dev:{source_lock_rel}" in p1_present
        and f"artifact:{readiness_rel}" in p1_present
        and f"dev:{session_boot_rel}" in p1_present
        and f"dev:{master_status_rel}" in p1_present
        and (game_root is None or "game:_originals/manifest.json" in p1_present)
    ):
        p1_status = "done"
    elif p1_present:
        p1_status = "in_progress"
    else:
        p1_status = "pending"

    # Phase 2: Structure scan, OSS tool research, profile
    p2_present: list[str] = []
    p2_missing: list[str] = []
    scan_rel = f"reports/{title}_engine_structure_scan.json"
    matrix_rel = f"reports/{title}_known_engine_tool_matrix.md"
    research_rel = f"reports/{title}_skill_tool_research.md"
    profile_json_rel = f"tooling/notes/{title}_profile.json"
    profile_md_rel = f"tooling/notes/{title}_profile.md"

    scan_exists, scan_obj, scan_bad = read_json_safe(eff_artifact, "artifact", scan_rel, warnings)
    scan_summary: dict[str, Any] = {
        "present": scan_exists and not scan_bad,
        "status": None,
        "coverage_complete": None,
        "engine_class": None,
        "confidence": None,
        "recommended_next_step": None,
        "oss_unpack_candidate_count": 0,
        "protector_signal_count": 0,
    }
    scan_incomplete = False
    has_protector = False
    if scan_exists and not scan_bad and scan_obj is not None:
        p2_present.append(f"artifact:{scan_rel}")
        cov = scan_obj.get("coverage") if isinstance(scan_obj.get("coverage"), dict) else {}
        cov_complete = cov.get("complete")
        oss_list = scan_obj.get("oss_unpack_candidates")
        prot_list = scan_obj.get("protector_signals")
        oss_count = len(oss_list) if isinstance(oss_list, list) else 0
        prot_count = len(prot_list) if isinstance(prot_list, list) else 0
        scan_summary.update(
            {
                "status": scan_obj.get("status"),
                "coverage_complete": cov_complete,
                "engine_class": scan_obj.get("engine_class"),
                "confidence": scan_obj.get("confidence"),
                "recommended_next_step": scan_obj.get("recommended_next_step"),
                "oss_unpack_candidate_count": oss_count,
                "protector_signal_count": prot_count,
            }
        )
        if cov_complete is False or scan_obj.get("status") == "uncertain":
            scan_incomplete = True
            warnings.append("incomplete_scan_report")
        if prot_count > 0:
            has_protector = True
            warnings.append("protector_signals_present")
    else:
        p2_missing.append(f"artifact:{scan_rel}")

    if rel_exists_file(eff_artifact, matrix_rel):
        p2_present.append(f"artifact:{matrix_rel}")
    else:
        p2_missing.append(f"artifact:{matrix_rel}")

    if rel_exists_file(eff_artifact, research_rel):
        p2_present.append(f"artifact:{research_rel}")
    else:
        p2_missing.append(f"artifact:{research_rel}")

    prof_json_exists, _, prof_json_bad = read_json_safe(dev_root, "dev", profile_json_rel, warnings)
    if prof_json_exists and not prof_json_bad:
        p2_present.append(f"dev:{profile_json_rel}")
    else:
        p2_missing.append(f"dev:{profile_json_rel}")

    if rel_exists_file(dev_root, profile_md_rel):
        p2_present.append(f"dev:{profile_md_rel}")
    else:
        p2_missing.append(f"dev:{profile_md_rel}")

    oss_step = scan_summary["recommended_next_step"] in (
        "oss_first_unpack_known_engine",
        "oss_first_unpack_known_format_then_ghidra",
    )
    p2_notes: list[str] = []
    if scan_incomplete:
        p2_notes.append("scan report is incomplete or uncertain")
    if has_protector:
        p2_notes.append("protector signals detected; keep DRM intact")

    if scan_bad or prof_json_bad or scan_incomplete:
        p2_status = "needs_review"
    elif (
        scan_summary["present"]
        and scan_summary["coverage_complete"] is True
        and f"dev:{profile_json_rel}" in p2_present
        and (not oss_step or f"artifact:{matrix_rel}" in p2_present)
    ):
        p2_status = "done"
    elif p2_present:
        p2_status = "in_progress"
    else:
        p2_status = "pending"

    # Phase 3: Ghidra/ABI, container, surface & font scope
    p3_present: list[str] = []
    p3_missing: list[str] = []
    ep_found = False
    for ep_rel in (f"tooling/notes/{title}_evidence_packet.md", f"docs/{title}_evidence_packet.md"):
        if rel_exists_file(dev_root, ep_rel):
            p3_present.append(f"dev:{ep_rel}")
            ep_found = True
    if not ep_found:
        p3_missing.append(f"dev:tooling/notes/{title}_evidence_packet.md")

    p3_bad = False
    for rrel in (
        f"reports/{title}_container_contract_report.json",
        f"reports/{title}_repack_contract_report.json",
        f"reports/{title}_font_glyph_scope.json",
        f"reports/{title}_text_output_trace_report.json",
    ):
        exists, _, bad = read_json_safe(eff_artifact, "artifact", rrel, warnings)
        p3_bad = p3_bad or bad
        if exists and not bad:
            p3_present.append(f"artifact:{rrel}")
        else:
            p3_missing.append(f"artifact:{rrel}")

    if p3_bad:
        p3_status = "needs_review"
    elif (
        ep_found
        and f"artifact:reports/{title}_container_contract_report.json" in p3_present
        and f"artifact:reports/{title}_repack_contract_report.json" in p3_present
    ):
        p3_status = "done"
    elif p3_present:
        p3_status = "in_progress"
    else:
        p3_status = "pending"

    # Phase 4: CLI & reports
    p4_present: list[str] = []
    p4_missing: list[str] = []
    for rel in ("tooling/agent_context/pipeline.md", "AGENTS.md"):
        if rel_exists_file(dev_root, rel):
            p4_present.append(f"dev:{rel}")
        else:
            p4_missing.append(f"dev:{rel}")

    sm_exists, _, sm_bad = read_json_safe(dev_root, "dev", "tooling/tests/suite_manifest.json", warnings)
    if sm_exists and not sm_bad:
        p4_present.append("dev:tooling/tests/suite_manifest.json")
    else:
        p4_missing.append("dev:tooling/tests/suite_manifest.json")

    cli_files = find_tooling_cli_files(dev_root)
    if cli_files:
        for cf in cli_files:
            p4_present.append(f"dev:{cf}")
    else:
        p4_missing.append("dev:tooling/<pipeline_pkg>/cli.py")

    if sm_bad:
        p4_status = "needs_review"
    elif (
        "dev:tooling/agent_context/pipeline.md" in p4_present
        and "dev:tooling/tests/suite_manifest.json" in p4_present
        and bool(cli_files)
    ):
        p4_status = "done"
    elif p4_present:
        p4_status = "in_progress"
    else:
        p4_status = "pending"

    # Phase 5: Workbook, canon & promotion
    p5_present: list[str] = []
    p5_missing: list[str] = []
    if rel_exists_file(dev_root, "tooling/localization/term_priority_policy.md"):
        p5_present.append("dev:tooling/localization/term_priority_policy.md")
    else:
        p5_missing.append("dev:tooling/localization/term_priority_policy.md")

    if rel_dir_nonempty(dev_root, "tooling/localization/workbooks"):
        p5_present.append("dev:tooling/localization/workbooks/")
    else:
        p5_missing.append("dev:tooling/localization/workbooks/")

    gr_exists, _, gr_bad = read_json_safe(dev_root, "dev", "tooling/localization/registry/glyph_registry.json", warnings)
    if gr_exists and not gr_bad:
        p5_present.append("dev:tooling/localization/registry/glyph_registry.json")
    else:
        p5_missing.append("dev:tooling/localization/registry/glyph_registry.json")

    ws_exists, _, ws_bad = read_json_safe(eff_artifact, "artifact", f"reports/{title}_workbook_shape_report.json", warnings)
    if ws_exists and not ws_bad:
        p5_present.append(f"artifact:reports/{title}_workbook_shape_report.json")
    else:
        p5_missing.append(f"artifact:reports/{title}_workbook_shape_report.json")

    pf_exists, _, pf_bad = read_json_safe(eff_artifact, "artifact", f"reports/{title}_preflight_report.json", warnings)
    if pf_exists and not pf_bad:
        p5_present.append(f"artifact:reports/{title}_preflight_report.json")
    else:
        p5_missing.append(f"artifact:reports/{title}_preflight_report.json")

    if gr_bad or ws_bad or pf_bad:
        p5_status = "needs_review"
    elif (
        "dev:tooling/localization/term_priority_policy.md" in p5_present
        and "dev:tooling/localization/workbooks/" in p5_present
        and f"artifact:reports/{title}_preflight_report.json" in p5_present
    ):
        p5_status = "done"
    elif p5_present:
        p5_status = "in_progress"
    else:
        p5_status = "pending"

    # Phase 6: Font, launcher & hook
    p6_present: list[str] = []
    p6_missing: list[str] = []
    if rel_dir_nonempty(dev_root, "tooling/launchers"):
        p6_present.append("dev:tooling/launchers/")
    else:
        p6_missing.append("dev:tooling/launchers/")

    if rel_dir_nonempty(dev_root, "tooling/runtime"):
        p6_present.append("dev:tooling/runtime/")
    else:
        p6_missing.append("dev:tooling/runtime/")

    fc_exists, _, fc_bad = read_json_safe(eff_artifact, "artifact", f"reports/{title}_font_coverage_report.json", warnings)
    if fc_exists and not fc_bad:
        p6_present.append(f"artifact:reports/{title}_font_coverage_report.json")
    else:
        p6_missing.append(f"artifact:reports/{title}_font_coverage_report.json")

    if fc_bad:
        p6_status = "needs_review"
    elif (
        "dev:tooling/launchers/" in p6_present
        and "dev:tooling/runtime/" in p6_present
        and f"artifact:reports/{title}_font_coverage_report.json" in p6_present
    ):
        p6_status = "done"
    elif p6_present:
        p6_status = "in_progress"
    else:
        p6_status = "pending"

    # Phase 7: Sealed build, isolated deploy & QA
    p7_present: list[str] = []
    p7_missing: list[str] = []
    bp_found = False
    bp_bad = False
    for bp_rel in ("patch_build/build_plan.json", "build_plan.json"):
        exists, _, bad = read_json_safe(eff_artifact, "artifact", bp_rel, warnings)
        bp_bad = bp_bad or bad
        if exists and not bad:
            p7_present.append(f"artifact:{bp_rel}")
            bp_found = True
            break
    if not bp_found:
        p7_missing.append("artifact:patch_build/build_plan.json")

    sp_found = False
    sp_bad = False
    for sp_rel in ("patch_build/source_provenance.json", "source_provenance.json"):
        exists, _, bad = read_json_safe(eff_artifact, "artifact", sp_rel, warnings)
        sp_bad = sp_bad or bad
        if exists and not bad:
            p7_present.append(f"artifact:{sp_rel}")
            sp_found = True
            break
    if not sp_found:
        p7_missing.append("artifact:patch_build/source_provenance.json")

    rm_exists, _, rm_bad = read_json_safe(eff_artifact, "artifact", f"reports/{title}_regression_matrix.json", warnings)
    if rm_exists and not rm_bad:
        p7_present.append(f"artifact:reports/{title}_regression_matrix.json")
    else:
        p7_missing.append(f"artifact:reports/{title}_regression_matrix.json")

    dv_exists, _, dv_bad = read_json_safe(
        eff_artifact, "artifact", f"reports/{title}_deployment_verification_report.json", warnings
    )
    if dv_exists and not dv_bad:
        p7_present.append(f"artifact:reports/{title}_deployment_verification_report.json")
    else:
        p7_missing.append(f"artifact:reports/{title}_deployment_verification_report.json")

    if bp_bad or sp_bad or rm_bad or dv_bad:
        p7_status = "needs_review"
    elif (
        bp_found
        and sp_found
        and f"artifact:reports/{title}_regression_matrix.json" in p7_present
        and f"artifact:reports/{title}_deployment_verification_report.json" in p7_present
    ):
        p7_status = "done"
    elif p7_present:
        p7_status = "in_progress"
    else:
        p7_status = "pending"

    # Phase 8: Release, L4 proof & handoff
    p8_present: list[str] = []
    p8_missing: list[str] = []
    if rel_dir_nonempty(eff_artifact, "release_plans"):
        p8_present.append("artifact:release_plans/")
    else:
        p8_missing.append("artifact:release_plans/")

    if rel_dir_nonempty(eff_artifact, "release_candidates"):
        p8_present.append("artifact:release_candidates/")
    else:
        p8_missing.append("artifact:release_candidates/")

    rp_exists, _, rp_bad = read_json_safe(
        eff_artifact, "artifact", f"reports/{title}_release_package_report.json", warnings
    )
    if rp_exists and not rp_bad:
        p8_present.append(f"artifact:reports/{title}_release_package_report.json")
    else:
        p8_missing.append(f"artifact:reports/{title}_release_package_report.json")

    if rp_bad:
        p8_status = "needs_review"
    elif (
        "artifact:release_plans/" in p8_present
        and "artifact:release_candidates/" in p8_present
        and f"artifact:reports/{title}_release_package_report.json" in p8_present
    ):
        p8_status = "done"
    elif p8_present:
        p8_status = "in_progress"
    else:
        p8_status = "pending"

    phase_states = [
        build_phase_entry(1, p1_status, p1_present, p1_missing, ["in_place_game_root_overlap"] if overlap else []),
        build_phase_entry(2, p2_status, p2_present, p2_missing, p2_notes),
        build_phase_entry(3, p3_status, p3_present, p3_missing),
        build_phase_entry(4, p4_status, p4_present, p4_missing),
        build_phase_entry(5, p5_status, p5_present, p5_missing),
        build_phase_entry(6, p6_status, p6_present, p6_missing),
        build_phase_entry(7, p7_status, p7_present, p7_missing),
        build_phase_entry(8, p8_status, p8_present, p8_missing),
    ]

    # Apply agreed skips only when a phase is neither done nor blocked by hard review warnings.
    for entry in phase_states:
        if entry["phase"] in skipped_phases and entry["status"] not in ("done", "needs_review"):
            entry["status"] = "skipped"
            entry["notes"].append("marked skipped in guide_state")

    # Choose the earliest phase that still requires work or review.
    recommended_phase = 8
    if overlap:
        recommended_phase = 1
    else:
        for entry in phase_states:
            if entry["status"] not in ("done", "skipped"):
                recommended_phase = entry["phase"]
                break

    # Refine recommended skill for Phase 2 depending on scan state.
    recommended_skill = PHASE_SKILLS[recommended_phase]
    if recommended_phase == 2:
        if not scan_summary["present"] or scan_incomplete:
            recommended_skill = "game-engine-structure-scan"
        elif oss_step and f"artifact:{matrix_rel}" not in p2_present:
            recommended_skill = "game-engine-deep-research"
        else:
            recommended_skill = "jhf-kr-patch-guide"

    malformed_warnings = [w for w in warnings if w.startswith("malformed_report_json:")]
    if overlap:
        status = "blocked"
        failure_type: str | None = "path_mismatch"
    elif scan_incomplete or malformed_warnings:
        status = "uncertain"
        failure_type = None
    else:
        status = "success"
        failure_type = None

    # Conservative proof layers: disk artifact presence never proves runtime_visible.
    extraction_layer = (
        "uncertain"
        if scan_incomplete or scan_bad
        else ("success" if p3_status == "done" else "pending")
    )
    build_apply_layer = "success" if p7_status == "done" else "pending"
    package_release_layer = "success" if p8_status == "done" else "pending"
    proof_layers = {
        "extraction": extraction_layer,
        "build_apply": build_apply_layer,
        "package_release": package_release_layer,
        "runtime_memory": "pending",
        "runtime_visible": "pending",
    }

    if status == "blocked":
        stop_line = "human_gate_extraction"
    elif extraction_layer != "success":
        stop_line = "extraction_pending"
    elif build_apply_layer != "success":
        stop_line = "build_apply_pending"
    elif package_release_layer != "success":
        stop_line = "package_release_pending"
    else:
        stop_line = "runtime_visible_pending"

    counts = {
        "phases_done": sum(1 for p in phase_states if p["status"] == "done"),
        "phases_skipped": sum(1 for p in phase_states if p["status"] == "skipped"),
        "phases_in_progress": sum(1 for p in phase_states if p["status"] == "in_progress"),
        "phases_needs_review": sum(1 for p in phase_states if p["status"] == "needs_review"),
        "phases_pending": sum(1 for p in phase_states if p["status"] == "pending"),
        "present_artifacts_total": sum(len(p["present_artifacts"]) for p in phase_states),
        "missing_artifacts_total": sum(len(p["missing_artifacts"]) for p in phase_states),
        "recorded_decisions": len(recorded_decision_ids),
        "open_decisions": len(open_decision_ids),
        "unverified_hypotheses": len(unverified_hypothesis_ids),
        "warnings": len(warnings),
    }

    return {
        "report_type": REPORT_TYPE,
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "failure_type": failure_type,
        "target": {
            "title": title,
            "version": "",
            "runtime_target": "",
        },
        "inputs": [],
        "outputs": [],
        "counts": counts,
        "warnings": warnings,
        "errors": errors,
        "proof_layers": proof_layers,
        "stop_line": stop_line,
        "next_gate": PHASE_NEXT_GATES[recommended_phase],
        "inspection_roots": inspection_roots,
        "recommended_phase": recommended_phase,
        "recommended_stage_band": STAGE_BANDS[recommended_phase],
        "recommended_skill": recommended_skill,
        "recommended_references": PHASE_REFERENCES[recommended_phase],
        "phase_states": phase_states,
        "skipped_phases": skipped_phases,
        "recorded_decision_ids": recorded_decision_ids,
        "open_decision_ids": open_decision_ids,
        "unverified_hypothesis_ids": unverified_hypothesis_ids,
        "missing_scaffolds": missing_scaffolds,
        "scan_summary": scan_summary,
    }


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(f"SELFTEST_FAIL: {message}")


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _write_json(path: Path, data: dict[str, Any]) -> None:
    _write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def _seed_phase1(dev: Path, art: Path, game: Path, title: str) -> None:
    _write_text(dev / "tooling/notes/session_boot.md", "# boot\n")
    _write_text(dev / f"tooling/notes/{title}_master_status.md", "# status\n")
    _write_text(dev / ".gitignore", "analysis_out/\n")
    _write_text(dev / ".jhf-kr-patch/config.json.example", "{}\n")
    _write_json(dev / f"tooling/config/{title}_source_lock.json", {"entries": []})
    _write_json(art / f"reports/{title}_readiness_report.json", {"status": "success"})
    _write_json(game / "_originals/manifest.json", {"entries": []})


def _seed_phase2(dev: Path, art: Path, title: str, scan_data: dict[str, Any], with_matrix: bool = True) -> None:
    _write_json(art / f"reports/{title}_engine_structure_scan.json", scan_data)
    _write_json(dev / f"tooling/notes/{title}_profile.json", {"engine_class": scan_data.get("engine_class")})
    if with_matrix:
        _write_text(art / f"reports/{title}_known_engine_tool_matrix.md", "# matrix\n")


def _seed_phase3(dev: Path, art: Path, title: str) -> None:
    _write_text(dev / f"tooling/notes/{title}_evidence_packet.md", "# packet\n")
    _write_json(art / f"reports/{title}_container_contract_report.json", {"status": "success"})
    _write_json(art / f"reports/{title}_repack_contract_report.json", {"status": "success"})


def _seed_phase4(dev: Path) -> None:
    _write_text(dev / "tooling/agent_context/pipeline.md", "# pipeline\n")
    _write_json(dev / "tooling/tests/suite_manifest.json", {"suites": {}})
    _write_text(dev / "tooling/demo_pkg/cli.py", "# cli\n")


def run_self_tests() -> int:
    """Run deterministic self-tests using synthetic temp fixtures (safe under -O)."""
    with tempfile.TemporaryDirectory(prefix="jhf_guide_selftest_") as tmp:
        base = Path(tmp).resolve()
        title = "sample_title"

        # 1. Empty new project -> Phase 1, no absolute path leak
        dev1, art1 = base / "c1_dev", base / "c1_art"
        dev1.mkdir()
        art1.mkdir()
        r1 = inspect_project(dev1, title, art1, None)
        _check(r1["status"] == "success", "case 1 status")
        _check(r1["recommended_phase"] == 1, "case 1 phase")
        _check(r1["proof_layers"]["runtime_visible"] == "pending", "case 1 runtime_visible")
        _check(str(base) not in json.dumps(r1, ensure_ascii=False), "case 1 abs path leak")

        # 2. In-place game_root overlap -> blocked/path_mismatch
        dev2 = base / "c2_dev"
        game2 = dev2 / "inner_game"
        game2.mkdir(parents=True)
        r2 = inspect_project(dev2, title, None, game2)
        _check(r2["status"] == "blocked", "case 2 status")
        _check(r2["failure_type"] == "path_mismatch", "case 2 failure_type")
        _check("in_place_game_root_overlap" in r2["warnings"], "case 2 warning")
        _check(r2["recommended_phase"] == 1, "case 2 phase")

        # 3. Phase 1 complete, before scan -> Phase 2 / structure-scan
        dev3, art3, game3 = base / "c3_dev", base / "c3_art", base / "c3_game"
        _seed_phase1(dev3, art3, game3, title)
        r3 = inspect_project(dev3, title, art3, game3)
        _check(r3["phase_states"][0]["status"] == "done", "case 3 phase 1 done")
        _check(r3["recommended_phase"] == 2, "case 3 phase 2")
        _check(r3["recommended_skill"] == "game-engine-structure-scan", "case 3 skill")

        # 4. Phase 2 OSS unpack candidate waiting for tool matrix -> deep-research
        dev4, art4, game4 = base / "c4_dev", base / "c4_art", base / "c4_game"
        _seed_phase1(dev4, art4, game4, title)
        _seed_phase2(
            dev4,
            art4,
            title,
            {
                "status": "success",
                "coverage": {"complete": True},
                "engine_class": "known_engine",
                "confidence": "confirmed",
                "recommended_next_step": "oss_first_unpack_known_engine",
                "oss_unpack_candidates": [{"format": "demo"}],
                "protector_signals": [],
            },
            with_matrix=False,
        )
        r4 = inspect_project(dev4, title, art4, game4)
        _check(r4["recommended_phase"] == 2, "case 4 phase 2")
        _check(r4["recommended_skill"] == "game-engine-deep-research", "case 4 skill")

        # 5. Incomplete scan -> uncertain + Phase 2
        dev5, art5, game5 = base / "c5_dev", base / "c5_art", base / "c5_game"
        _seed_phase1(dev5, art5, game5, title)
        _seed_phase2(
            dev5,
            art5,
            title,
            {
                "status": "uncertain",
                "coverage": {"complete": False},
                "engine_class": "unknown",
                "confidence": "unknown",
                "recommended_next_step": "narrow_rescan_once_then_static_first",
                "oss_unpack_candidates": [],
                "protector_signals": [],
            },
        )
        r5 = inspect_project(dev5, title, art5, game5)
        _check(r5["status"] == "uncertain", "case 5 uncertain")
        _check("incomplete_scan_report" in r5["warnings"], "case 5 warning")
        _check(r5["recommended_phase"] == 2, "case 5 phase 2")

        # 6. Phase 2 complete with protector_signals -> Phase 3 + warning
        dev6, art6, game6 = base / "c6_dev", base / "c6_art", base / "c6_game"
        _seed_phase1(dev6, art6, game6, title)
        _seed_phase2(
            dev6,
            art6,
            title,
            {
                "status": "success",
                "coverage": {"complete": True},
                "engine_class": "custom_engine",
                "confidence": "weak_hypothesis",
                "recommended_next_step": "static_first_ghidra_abi",
                "oss_unpack_candidates": [],
                "protector_signals": [{"protector": "sample_drm"}],
            },
        )
        r6 = inspect_project(dev6, title, art6, game6)
        _check(r6["phase_states"][1]["status"] == "done", "case 6 phase 2 done")
        _check("protector_signals_present" in r6["warnings"], "case 6 warning")
        _check(r6["recommended_phase"] == 3, "case 6 phase 3")

        # 7. Phase 3 complete -> Phase 4
        dev7, art7, game7 = base / "c7_dev", base / "c7_art", base / "c7_game"
        _seed_phase1(dev7, art7, game7, title)
        _seed_phase2(
            dev7,
            art7,
            title,
            {
                "status": "success",
                "coverage": {"complete": True},
                "engine_class": "custom_engine",
                "confidence": "weak_hypothesis",
                "recommended_next_step": "static_first_ghidra_abi",
                "oss_unpack_candidates": [],
                "protector_signals": [],
            },
        )
        _seed_phase3(dev7, art7, title)
        r7 = inspect_project(dev7, title, art7, game7)
        _check(r7["phase_states"][2]["status"] == "done", "case 7 phase 3 done")
        _check(r7["recommended_phase"] == 4, "case 7 phase 4")

        # 8. Phase 4 complete -> Phase 5
        _seed_phase4(dev7)
        r8 = inspect_project(dev7, title, art7, game7)
        _check(r8["phase_states"][3]["status"] == "done", "case 8 phase 4 done")
        _check(r8["recommended_phase"] == 5, "case 8 phase 5")

        # 9. Invalid title and --out inside game_root rejected
        bad_title_ok = False
        try:
            validate_title("../escape")
        except GuideInspectionError as exc:
            bad_title_ok = exc.code == "ERR_GUIDE_TITLE_INVALID"
        _check(bad_title_ok, "case 9 invalid title")

        out_block_ok = False
        try:
            ensure_out_outside_game_root(game7 / "reports/out.json", game7)
        except GuideInspectionError as exc:
            out_block_ok = exc.code == "ERR_GUIDE_OUT_IN_GAME_ROOT"
        _check(out_block_ok, "case 9 out inside game root")

        # 10. Decision parsing + malformed JSON fail-safe + atomic hardlink replacement
        _write_text(
            dev7 / f"tooling/notes/{title}_guide_state.md",
            "\n".join(
                [
                    "## Decision Log",
                    "| ID | Phase | Issue | Decision | Rationale | Reversibility | Status |",
                    "| --- | --- | --- | --- | --- | --- | --- |",
                    "| D-001 | 1 | layout | separate roots | safety | two-way | confirmed |",
                    "| D-002 | 2 | tool | pick extractor | pending | two-way | revisit |",
                    "## Open Frontier",
                    "- Q1: Confirm target executable",
                ]
            )
            + "\n",
        )
        _write_text(art7 / f"reports/{title}_workbook_shape_report.json", "{broken json")
        r10 = inspect_project(dev7, title, art7, game7)
        _check("D-001" in r10["recorded_decision_ids"], "case 10 D-001 parsed")
        _check("D-002" in r10["open_decision_ids"] and "Q1" in r10["open_decision_ids"], "case 10 open parsed")
        _check(r10["status"] == "uncertain", "case 10 malformed json uncertain")
        _check(r10["phase_states"][4]["status"] == "needs_review", "case 10 phase 5 needs_review")
        _check(
            any(w.startswith("malformed_report_json:artifact:") for w in r10["warnings"]),
            "case 10 malformed json warning",
        )

        hl_target = base / "hardlink_target.json"
        hl_anchor = base / "hardlink_anchor.json"
        _write_text(hl_target, '{"old": true}\n')
        try:
            os.link(hl_target, hl_anchor)
            hardlink_supported = True
        except OSError:
            hardlink_supported = False
        if hardlink_supported:
            write_report_atomic(hl_target, {"new": True})
            _check(json.loads(hl_anchor.read_text(encoding="utf-8")) == {"old": True}, "case 10 hardlink untouched")
            _check(json.loads(hl_target.read_text(encoding="utf-8")) == {"new": True}, "case 10 target replaced")

        # 11. Full disk artifacts still never auto-prove runtime_visible
        _write_text(dev7 / "tooling/localization/term_priority_policy.md", "# policy\n")
        _write_text(dev7 / "tooling/localization/workbooks/main.xlsx", "stub\n")
        _write_json(art7 / f"reports/{title}_workbook_shape_report.json", {"status": "success"})
        _write_json(art7 / f"reports/{title}_preflight_report.json", {"status": "success"})
        _write_text(dev7 / "tooling/launchers/launcher.cs", "// stub\n")
        _write_text(dev7 / "tooling/runtime/hook.c", "// stub\n")
        _write_json(art7 / f"reports/{title}_font_coverage_report.json", {"status": "success"})
        _write_json(art7 / "patch_build/build_plan.json", {"inputs": []})
        _write_json(art7 / "patch_build/source_provenance.json", {"head": "stub"})
        _write_json(art7 / f"reports/{title}_regression_matrix.json", {"status": "success"})
        _write_json(art7 / f"reports/{title}_deployment_verification_report.json", {"status": "success"})
        _write_text(art7 / "release_plans/0.1.0/plan.md", "# plan\n")
        _write_json(art7 / "release_candidates/0.1.0/manifest.json", {"status": "success"})
        _write_json(art7 / f"reports/{title}_release_package_report.json", {"status": "success"})
        r11 = inspect_project(dev7, title, art7, game7)
        _check(r11["counts"]["phases_done"] == 8, "case 11 all 8 phases done")
        _check(r11["proof_layers"]["runtime_visible"] == "pending", "case 11 runtime_visible remains pending")
        _check(str(base) not in json.dumps(r11, ensure_ascii=False), "case 11 abs path leak")

        # 12. Mid-adoption skipped phases and user hypothesis isolation
        dev12, art12 = base / "c12_dev", base / "c12_art"
        dev12.mkdir()
        art12.mkdir()
        _write_text(
            dev12 / f"tooling/notes/{title}_guide_state.md",
            "\n".join(
                [
                    "## Phase Progress (1~8)",
                    "| Phase | Name | Stage | Status | Evidence | Exit Gate |",
                    "| --- | --- | --- | --- | --- | --- |",
                    "| 1 | workspace | pre-Stage | skipped | legacy | manual |",
                    "| 2 | triage | pre-Stage | skipped | legacy | manual |",
                    "| 3 | analysis | pre-Stage | skipped | legacy | manual |",
                    "| 4 | cli | Stage 0 | pending | | cli |",
                    "## User Claims & Hypotheses",
                    "| ID | Phase | Claim | Confidence | Verification | Status |",
                    "| --- | --- | --- | --- | --- | --- |",
                    "| H-001 | 2 | Suspect custom XOR pack | `weak_hypothesis` | scan | `unverified` |",
                    "| H-002 | 2 | UTF-8 script files | `strong_hypothesis` | scan | `confirmed` |",
                ]
            )
            + "\n",
        )
        r12 = inspect_project(dev12, title, art12, None)
        _check(r12["skipped_phases"] == [1, 2, 3], "case 12 skipped_phases")
        _check(r12["recommended_phase"] == 4, "case 12 recommended_phase 4")
        _check(r12["unverified_hypothesis_ids"] == ["H-001"], "case 12 unverified hypotheses")
        _check(r12["counts"]["phases_skipped"] == 3, "case 12 phases_skipped count")
        _check(r12["counts"]["unverified_hypotheses"] == 1, "case 12 unverified count")
        _check(r12["proof_layers"]["extraction"] == "pending", "case 12 skipped never proves extraction")

        # 13. Hard warnings cannot be bypassed by skipped markers
        dev13 = base / "c13_dev"
        game13 = dev13 / "nested_game"
        game13.mkdir(parents=True)
        _write_text(
            dev13 / f"tooling/notes/{title}_guide_state.md",
            "\n".join(
                [
                    "## Phase Progress (1~8)",
                    "| Phase | Name | Stage | Status | Evidence | Exit Gate |",
                    "| --- | --- | --- | --- | --- | --- |",
                    "| 1 | workspace | pre-Stage | skipped | | |",
                    "| 2 | triage | pre-Stage | skipped | | |",
                ]
            )
            + "\n",
        )
        r13a = inspect_project(dev13, title, None, game13)
        _check(r13a["status"] == "blocked", "case 13a overlap stays blocked")
        _check(r13a["phase_states"][0]["status"] == "needs_review", "case 13a phase 1 stays needs_review")
        _check(r13a["recommended_phase"] == 1, "case 13a recommended_phase 1")

        dev13b, art13b = base / "c13b_dev", base / "c13b_art"
        dev13b.mkdir()
        art13b.mkdir()
        _write_text(
            dev13b / f"tooling/notes/{title}_guide_state.md",
            "\n".join(
                [
                    "## Phase Progress (1~8)",
                    "| Phase | Name | Stage | Status | Evidence | Exit Gate |",
                    "| --- | --- | --- | --- | --- | --- |",
                    "| 1 | workspace | pre-Stage | skipped | | |",
                    "| 2 | triage | pre-Stage | skipped | | |",
                ]
            )
            + "\n",
        )
        _write_json(
            art13b / f"reports/{title}_engine_structure_scan.json",
            {
                "status": "uncertain",
                "coverage": {"complete": False},
                "engine_class": "unknown",
                "confidence": "unknown",
                "recommended_next_step": "narrow_rescan_once_then_static_first",
                "oss_unpack_candidates": [],
                "protector_signals": [],
            },
        )
        r13b = inspect_project(dev13b, title, art13b, None)
        _check(r13b["phase_states"][1]["status"] == "needs_review", "case 13b incomplete scan stays needs_review")
        _check(r13b["recommended_phase"] == 2, "case 13b recommended_phase 2")

    print("SELFTEST_OK")
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Inspect localization project state read-only without recording host absolute paths."
    )
    parser.add_argument("--dev-root", help="Development repository root path.")
    parser.add_argument("--title", help="Project title token ([A-Za-z0-9._-]+, max 64 chars).")
    parser.add_argument("--artifact-dir", help="Optional artifact directory root (default: <dev_root>/analysis_out).")
    parser.add_argument("--game-root", help="Optional live game root path for read-only overlap and manifest checks.")
    parser.add_argument("--out", help="Optional output JSON report path (must be outside game root).")
    parser.add_argument("--self-test", action="store_true", help="Run built-in deterministic self-tests.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    args = parse_args(argv)
    if args.self_test:
        return run_self_tests()

    if not args.dev_root or not args.title:
        print("ERR_GUIDE_ARGS_MISSING: --dev-root and --title are required", file=sys.stderr)
        return 2

    try:
        title = validate_title(args.title)
        dev_root = validate_root_dir(args.dev_root, "dev", must_exist=True)
        artifact_dir = validate_root_dir(args.artifact_dir, "artifact", must_exist=False) if args.artifact_dir else None
        game_root = validate_root_dir(args.game_root, "game", must_exist=True) if args.game_root else None
        if args.out:
            out_path = Path(args.out)
            ensure_out_outside_game_root(out_path, game_root)
        else:
            out_path = None
        report = inspect_project(dev_root, title, artifact_dir, game_root)
        if out_path is not None:
            write_report_atomic(out_path, report)
        else:
            sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        return 0
    except GuideInspectionError as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
