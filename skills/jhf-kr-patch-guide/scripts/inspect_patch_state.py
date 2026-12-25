#!/usr/bin/env python3
"""Read-only project state inspector for jhf-kr-patch and jhf-kr-patch-guide."""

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
PHASE_NUM_RE = re.compile(r"^(?:phase\s*)?([1-8])(?:\b|\.)", re.IGNORECASE)
OPEN_ITEM_RE = re.compile(r"^(?:\[[ xX]\]\s+)?\*{0,2}((?:Q|D-)\d+)\*{0,2}\s*:\s*(.*)$")
IGNORED_DIR_ENTRIES = {".gitkeep", ".keep", ".ds_store", "thumbs.db"}

ALLOWED_SCAN_STATUS = {"success", "blocked", "failed", "uncertain", "skipped"}
ALLOWED_ENGINE_CLASS = {"known_engine", "custom_engine", "unknown"}
ALLOWED_CONFIDENCE = {"confirmed", "strong_hypothesis", "weak_hypothesis", "unknown"}
ALLOWED_NEXT_STEP = {
    "oss_first_unpack_known_engine",
    "oss_first_unpack_known_format_then_ghidra",
    "static_first_ghidra_abi",
    "narrow_rescan_once_then_static_first",
}
ALLOWED_DECISION_STATUS = {"confirmed", "revisit", "open", "pending", "superseded"}
ALLOWED_HYPOTHESIS_STATUS = {"unverified", "confirmed", "revised", "refuted"}

FILE_ATTRIBUTE_REPARSE_POINT = 0x0400
IO_REPARSE_TAG_MOUNT_POINT = 0xA0000003
IO_REPARSE_TAG_SYMLINK = 0xA000000C

STAGE_BANDS: dict[int, str] = {
    1: "pre-Stage",
    2: "pre-Stage",
    3: "pre-Stage",
    4: "Stage 0~1",
    5: "Stage 1",
    6: "Stage 2~4",
    7: "Stage 3~4",
    8: "Stage 5T~7P",
}

PHASE_NAMES: dict[int, str] = {
    1: "workspace_and_safety",
    2: "research_and_triage",
    3: "static_extract_and_runtime_trace",
    4: "canon_workbook_and_cli_scaffold",
    5: "translation_review_and_promotion",
    6: "build_apply_font_launcher_hook",
    7: "stabilization_and_qa",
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
    4: [
        "canon-and-translation-quality.md",
        "workbook-and-promotion.md",
        "pipeline-architecture.md",
        "report-contracts.md",
    ],
    5: [
        "canon-and-translation-quality.md",
        "workbook-and-promotion.md",
        "encoding-and-font-analysis.md",
    ],
    6: [
        "encoding-and-font-analysis.md",
        "launcher-and-runtime-hook.md",
        "build-deploy-and-verify.md",
        "pipeline-architecture.md",
    ],
    7: ["troubleshooting-and-repair.md", "build-deploy-and-verify.md"],
    8: ["release-and-handoff.md"],
}

PHASE_SKILLS: dict[int, str] = {
    1: "jhf-kr-patch-guide",
    2: "game-engine-structure-scan",
    3: "jhf-kr-patch-analyze",
    4: "jhf-kr-patch-localize",
    5: "jhf-kr-patch-localize",
    6: "jhf-kr-patch",
    7: "jhf-kr-patch",
    8: "jhf-kr-patch",
}

PHASE_NEXT_GATES: dict[int, str] = {
    1: "workspace_readiness_review",
    2: "engine_triage_review",
    3: "extraction_review",
    4: "canon_and_workbook_review",
    5: "translation_promotion_review",
    6: "build_apply_and_launcher_review",
    7: "stabilization_regression_review",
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
    if title in (".", "..") or ".." in title or title.startswith(("-", ".")):
        raise GuideInspectionError("ERR_GUIDE_TITLE_INVALID", "title cannot contain '..' or start with '-' or '.'")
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
    """Compare resolved probe paths via samefile to block extended/UNC aliases without cwd false positives."""
    parent_res = parent.resolve(strict=False)
    probe = child.resolve(strict=False)
    if parent_res.exists():
        for cand in (probe, *probe.parents):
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


def _reject_nonstandard_json(token: str) -> Any:
    raise ValueError(f"non-standard JSON constant rejected: {token}")


def write_report_atomic(out_path: Path, payload: dict[str, Any]) -> None:
    """Write report via temp file + os.replace; refuse overwriting unrelated existing files."""
    if is_reparse_path(out_path):
        raise GuideInspectionError("ERR_GUIDE_OUT_SYMLINK", "output path must not be a symlink or junction")
    if out_path.exists():
        if not out_path.is_file():
            raise GuideInspectionError("ERR_GUIDE_OUT_NOT_FILE", "output path exists and is not a regular file")
        try:
            existing_raw = out_path.read_text(encoding="utf-8")
            existing_obj = json.loads(existing_raw, parse_constant=_reject_nonstandard_json)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError) as exc:
            raise GuideInspectionError(
                "ERR_GUIDE_OUT_REFUSE_OVERWRITE",
                f"refusing to overwrite non-JSON or unreadable file ({type(exc).__name__})",
            ) from exc
        if not isinstance(existing_obj, dict) or existing_obj.get("report_type") != REPORT_TYPE:
            raise GuideInspectionError(
                "ERR_GUIDE_OUT_REFUSE_OVERWRITE",
                "refusing to overwrite existing file with different report_type",
            )

    parent = out_path.parent
    data = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    tmp_name: str | None = None
    try:
        parent.mkdir(parents=True, exist_ok=True)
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
    """Return True only if directory contains at least one non-placeholder, non-reparse entry."""
    resolved = safe_resolve_child(root, rel_path)
    if resolved is None or not resolved.is_dir():
        return False
    try:
        with os.scandir(resolved) as it:
            for entry in it:
                if entry.name.lower() in IGNORED_DIR_ENTRIES:
                    continue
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
    """Return (exists, parsed_dict, malformed) while rejecting NaN/Infinity and extreme nesting."""
    resolved = safe_resolve_child(root, rel_path)
    if resolved is None or not resolved.is_file():
        return False, None, False
    try:
        raw = resolved.read_text(encoding="utf-8")
        obj = json.loads(raw, parse_constant=_reject_nonstandard_json)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError):
        warnings.append(f"malformed_report_json:{root_kind}:{rel_path}")
        return True, None, True
    if not isinstance(obj, dict):
        warnings.append(f"malformed_report_json:{root_kind}:{rel_path}")
        return True, None, True
    return True, obj, False


def evaluate_struct_json(
    root: Path,
    root_kind: str,
    rel_path: str,
    warnings: list[str],
) -> dict[str, Any]:
    """Validate structural JSON files (must exist, parse as dict, and be non-empty)."""
    exists, obj, bad = read_json_safe(root, root_kind, rel_path, warnings)
    if not exists:
        return {"exists": False, "valid": False, "needs_review": False, "obj": None}
    if bad or obj is None:
        return {"exists": True, "valid": False, "needs_review": True, "obj": None}
    if len(obj) == 0:
        warnings.append(f"empty_json_artifact:{root_kind}:{rel_path}")
        return {"exists": True, "valid": False, "needs_review": True, "obj": obj}
    return {"exists": True, "valid": True, "needs_review": False, "obj": obj}


def evaluate_result_report(
    root: Path,
    root_kind: str,
    rel_path: str,
    expected_title: str,
    warnings: list[str],
) -> dict[str, Any]:
    """Validate result JSON report status, errors, and target.title before counting as done evidence."""
    exists, obj, bad = read_json_safe(root, root_kind, rel_path, warnings)
    if not exists:
        return {"exists": False, "valid": False, "needs_review": False, "obj": None}
    if bad or obj is None:
        return {"exists": True, "valid": False, "needs_review": True, "obj": None}

    needs_review = False
    status_val = obj.get("status")
    if status_val != "success":
        safe_status = status_val if isinstance(status_val, str) and status_val in ALLOWED_SCAN_STATUS else "invalid"
        warnings.append(f"report_not_success:{root_kind}:{rel_path}:{safe_status}")
        needs_review = True

    err_list = obj.get("errors")
    if isinstance(err_list, list) and len(err_list) > 0:
        warnings.append(f"report_has_errors:{root_kind}:{rel_path}")
        needs_review = True
    elif err_list is not None and not isinstance(err_list, list):
        warnings.append(f"report_has_errors:{root_kind}:{rel_path}")
        needs_review = True

    target_obj = obj.get("target")
    if isinstance(target_obj, dict):
        rep_title = target_obj.get("title")
        if isinstance(rep_title, str) and rep_title and rep_title != expected_title:
            warnings.append(f"report_title_mismatch:{root_kind}:{rel_path}")
            needs_review = True

    return {"exists": True, "valid": not needs_review, "needs_review": needs_review, "obj": obj}


def _report_proof_success(res: dict[str, Any], layer: str) -> bool:
    if not res["valid"] or not isinstance(res["obj"], dict):
        return False
    proofs = res["obj"].get("proof_layers")
    return isinstance(proofs, dict) and proofs.get(layer) == "success"


def _is_placeholder(cell: str) -> bool:
    return len(cell) >= 2 and cell.startswith("<") and cell.endswith(">")


def _clean_status_token(cell: str) -> str:
    return cell.strip("*_` ").lower()


def _split_md_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|") and not stripped.endswith("\\|"):
        stripped = stripped[:-1]
    parts = re.split(r"(?<!\\)\|", stripped)
    return [p.strip().replace(r"\|", "|") for p in parts]


def _extract_phase_num(cell: str) -> int | None:
    match = PHASE_NUM_RE.match(cell.strip("*_` "))
    if not match:
        return None
    return int(match.group(1))


def _normalize_origin(cell: str) -> str | None:
    tok = _clean_status_token(cell)
    if tok in ("user", "사용자"):
        return "user"
    if tok in ("reanalysis", "재분석"):
        return "reanalysis"
    return None


def parse_guide_state_md(
    dev_root: Path,
    rel_path: str,
    warnings: list[str],
) -> tuple[list[str], list[str], list[int], list[str], list[dict[str, Any]], bool]:
    """Parse guide_state markdown safely with fence skipping, header widths, and last-row-wins IDs."""
    resolved = safe_resolve_child(dev_root, rel_path)
    if resolved is None or not resolved.is_file():
        return [], [], [], [], [], False
    try:
        text = resolved.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        warnings.append(f"malformed_guide_state:dev:{rel_path}")
        return [], [], [], [], [], True

    decisions_by_id: dict[str, str] = {}
    decision_order: list[str] = []
    hypotheses_by_id: dict[str, dict[str, Any]] = {}
    hypothesis_order: list[str] = []
    open_frontier_ids: list[str] = []
    requested_skipped_phases: list[int] = []

    section = ""
    header_cols = 0
    in_fence = False

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if line.startswith("```") or line.startswith("~~~"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if line.startswith("## "):
            header = line[3:].strip().lower()
            header_cols = 0
            if header.startswith("phase progress"):
                section = "phase_progress"
            elif header.startswith("decision log"):
                section = "decision_log"
            elif header.startswith(("hypotheses", "user claims")):
                section = "hypotheses"
            elif header.startswith("open frontier"):
                section = "open_frontier"
            else:
                section = ""
            continue
        if section == "phase_progress" and line.startswith("|"):
            cells = _split_md_row(line)
            if not cells:
                continue
            if all(re.fullmatch(r":?-{3,}:?", c.replace(" ", "")) for c in cells if c):
                continue
            if header_cols == 0:
                header_cols = len(cells)
                continue
            if len(cells) < 4:
                warnings.append(f"guide_state_row_unparsed:phase_progress:{line_no}")
                continue
            pnum = _extract_phase_num(cells[0])
            if pnum is None:
                warnings.append(f"guide_state_row_unparsed:phase_progress:{line_no}")
                continue
            if _clean_status_token(cells[3]) == "skipped" and pnum not in requested_skipped_phases:
                requested_skipped_phases.append(pnum)
        elif section == "decision_log" and line.startswith("|"):
            cells = _split_md_row(line)
            if not cells:
                continue
            if all(re.fullmatch(r":?-{3,}:?", c.replace(" ", "")) for c in cells if c):
                continue
            if header_cols == 0:
                header_cols = len(cells)
                continue
            if len(cells) < 6:
                warnings.append(f"guide_state_row_unparsed:decision_log:{line_no}")
                continue
            match = DECISION_ID_RE.search(cells[0])
            if not match:
                warnings.append(f"guide_state_row_unparsed:decision_log:{line_no}")
                continue
            issue_cell = cells[2].strip("` ")
            decision_cell = cells[3].strip("` ")
            if _is_placeholder(issue_cell) or _is_placeholder(decision_cell):
                continue
            did = match.group(1)
            row_status = _clean_status_token(cells[-1])
            if row_status not in ALLOWED_DECISION_STATUS:
                warnings.append(f"guide_state_row_unparsed:decision_log:{line_no}")
                continue
            if did in decisions_by_id:
                warnings.append(f"duplicate_id_in_guide_state:{did}")
            else:
                decision_order.append(did)
            decisions_by_id[did] = row_status
        elif section == "hypotheses" and line.startswith("|"):
            cells = _split_md_row(line)
            if not cells:
                continue
            if all(re.fullmatch(r":?-{3,}:?", c.replace(" ", "")) for c in cells if c):
                continue
            if header_cols == 0:
                header_cols = len(cells)
                continue
            if len(cells) < 6:
                warnings.append(f"guide_state_row_unparsed:hypotheses:{line_no}")
                continue
            hmatch = HYPOTHESIS_ID_RE.search(cells[0])
            if not hmatch:
                warnings.append(f"guide_state_row_unparsed:hypotheses:{line_no}")
                continue
            # Use header column count (not row split count) so escaped pipes never misclassify 6-col vs 7-col.
            use_seven_col = header_cols >= 7
            if use_seven_col:
                if len(cells) < 7:
                    warnings.append(f"guide_state_row_unparsed:hypotheses:{line_no}")
                    continue
                origin = _normalize_origin(cells[2])
                claim_cell = cells[3].strip("` ")
            else:
                origin = "user"
                claim_cell = cells[2].strip("` ")
            if _is_placeholder(claim_cell):
                continue
            if origin is None:
                warnings.append(f"guide_state_row_unparsed:hypotheses:{line_no}")
                continue
            row_status = _clean_status_token(cells[-1])
            if row_status not in ALLOWED_HYPOTHESIS_STATUS:
                warnings.append(f"guide_state_row_unparsed:hypotheses:{line_no}")
                continue
            pnum = _extract_phase_num(cells[1])
            hid = hmatch.group(1)
            if hid in hypotheses_by_id:
                warnings.append(f"duplicate_id_in_guide_state:{hid}")
            else:
                hypothesis_order.append(hid)
            hypotheses_by_id[hid] = {"origin": origin, "phase": pnum, "status": row_status}
        elif section == "open_frontier" and (line.startswith("- ") or line.startswith("* ")):
            item = line[2:].strip()
            if not item:
                continue
            qmatch = OPEN_ITEM_RE.match(item)
            if not qmatch:
                continue
            qid = qmatch.group(1)
            body = qmatch.group(2).strip()
            # Ignore untouched template bullet whose leading description is a placeholder.
            if _is_placeholder(body.split("(", 1)[0].strip()):
                continue
            if qid not in open_frontier_ids:
                open_frontier_ids.append(qid)

    recorded_decisions = [d for d in decision_order if decisions_by_id[d] == "confirmed"]
    open_decisions = [d for d in decision_order if decisions_by_id[d] in ("revisit", "open", "pending")]
    for qid in open_frontier_ids:
        if qid not in open_decisions:
            open_decisions.append(qid)

    unverified_hypotheses = [h for h in hypothesis_order if hypotheses_by_id[h]["status"] == "unverified"]
    priority_user_hypotheses: list[dict[str, Any]] = []
    for hid in hypothesis_order:
        meta = hypotheses_by_id[hid]
        if meta["status"] == "unverified" and meta["origin"] == "user" and meta["phase"] is not None:
            priority_user_hypotheses.append({"id": hid, "phase": meta["phase"]})

    requested_skipped_phases.sort()
    return (
        recorded_decisions,
        open_decisions,
        requested_skipped_phases,
        unverified_hypotheses,
        priority_user_hypotheses,
        False,
    )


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


def _safe_enum_field(
    raw_value: Any,
    allowed: set[str],
    field_name: str,
    warnings: list[str],
) -> str | None:
    if raw_value is None:
        return None
    if isinstance(raw_value, str) and raw_value in allowed:
        return raw_value
    warnings.append(f"malformed_scan_enum:{field_name}")
    return None


def inspect_project(
    dev_root: Path,
    title: str,
    artifact_dir: Path | None,
    game_root: Path | None,
) -> dict[str, Any]:
    warnings: list[str] = []
    advisory_warnings: list[str] = []
    errors: list[str] = []
    missing_scaffolds: list[str] = []

    art_is_default = artifact_dir is None
    eff_artifact = dev_root / "analysis_out" if artifact_dir is None else artifact_dir
    if is_reparse_path(eff_artifact):
        raise GuideInspectionError("ERR_GUIDE_ROOT_SYMLINK", "artifact root must not be a symlink or junction")

    inspection_roots = {
        "dev": "provided",
        "artifact": "default_dev_analysis_out" if art_is_default else "provided",
        "game": "provided" if game_root is not None else "not_provided",
    }

    overlap = False
    artifact_overlap = False
    if game_root is not None:
        if path_is_same_or_within(dev_root, game_root) or path_is_same_or_within(game_root, dev_root):
            overlap = True
            warnings.append("in_place_game_root_overlap")
        if path_is_same_or_within(eff_artifact, game_root) or path_is_same_or_within(game_root, eff_artifact):
            artifact_overlap = True
            warnings.append("artifact_in_game_root")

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

    sl_res = evaluate_struct_json(dev_root, "dev", source_lock_rel, warnings)
    if sl_res["valid"]:
        p1_present.append(f"dev:{source_lock_rel}")
    else:
        p1_missing.append(f"dev:{source_lock_rel}")

    rd_res = evaluate_result_report(eff_artifact, "artifact", readiness_rel, title, warnings)
    if rd_res["valid"]:
        p1_present.append(f"artifact:{readiness_rel}")
    else:
        p1_missing.append(f"artifact:{readiness_rel}")

    orig_res = {"exists": False, "valid": True, "needs_review": False, "obj": None}
    if game_root is not None:
        orig_res = evaluate_struct_json(game_root, "game", "_originals/manifest.json", warnings)
        if orig_res["valid"]:
            p1_present.append("game:_originals/manifest.json")
        else:
            p1_missing.append("game:_originals/manifest.json")

    (
        recorded_decision_ids,
        open_decision_ids,
        requested_skipped_phases,
        unverified_hypothesis_ids,
        priority_user_hypotheses,
        guide_state_bad,
    ) = parse_guide_state_md(dev_root, guide_state_rel, warnings)

    p1_needs_review = overlap or artifact_overlap or sl_res["needs_review"] or rd_res["needs_review"] or orig_res["needs_review"] or guide_state_bad
    if p1_needs_review:
        p1_status = "needs_review"
    elif (
        sl_res["valid"]
        and rd_res["valid"]
        and f"dev:{session_boot_rel}" in p1_present
        and f"dev:{master_status_rel}" in p1_present
        and (game_root is None or orig_res["valid"])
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

    scan_res = evaluate_result_report(eff_artifact, "artifact", scan_rel, title, warnings)
    scan_summary: dict[str, Any] = {
        "present": scan_res["exists"] and scan_res["obj"] is not None,
        "status": None,
        "coverage_complete": None,
        "engine_class": None,
        "confidence": None,
        "recommended_next_step": None,
        "oss_unpack_candidate_count": 0,
        "protector_signal_count": 0,
    }
    scan_incomplete = False
    scan_enum_bad = False
    has_protector = False
    if scan_res["exists"] and isinstance(scan_res["obj"], dict):
        scan_obj = scan_res["obj"]
        if scan_res["valid"]:
            p2_present.append(f"artifact:{scan_rel}")
        else:
            p2_missing.append(f"artifact:{scan_rel}")
        cov = scan_obj.get("coverage") if isinstance(scan_obj.get("coverage"), dict) else {}
        cov_complete = cov.get("complete")
        cov_is_true = isinstance(cov_complete, bool) and cov_complete is True
        oss_list = scan_obj.get("oss_unpack_candidates")
        prot_list = scan_obj.get("protector_signals")
        oss_count = len(oss_list) if isinstance(oss_list, list) else 0
        prot_count = len(prot_list) if isinstance(prot_list, list) else 0

        enum_before = len([w for w in warnings if w.startswith("malformed_scan_enum:")])
        safe_status = _safe_enum_field(scan_obj.get("status"), ALLOWED_SCAN_STATUS, "status", warnings)
        safe_engine = _safe_enum_field(scan_obj.get("engine_class"), ALLOWED_ENGINE_CLASS, "engine_class", warnings)
        safe_conf = _safe_enum_field(scan_obj.get("confidence"), ALLOWED_CONFIDENCE, "confidence", warnings)
        safe_next = _safe_enum_field(
            scan_obj.get("recommended_next_step"), ALLOWED_NEXT_STEP, "recommended_next_step", warnings
        )
        enum_after = len([w for w in warnings if w.startswith("malformed_scan_enum:")])
        scan_enum_bad = enum_after > enum_before

        scan_summary.update(
            {
                "status": safe_status,
                "coverage_complete": cov_complete if isinstance(cov_complete, bool) else None,
                "engine_class": safe_engine,
                "confidence": safe_conf,
                "recommended_next_step": safe_next,
                "oss_unpack_candidate_count": oss_count,
                "protector_signal_count": prot_count,
            }
        )
        if not cov_is_true or safe_status != "success" or scan_res["needs_review"] or scan_enum_bad:
            scan_incomplete = True
            if "incomplete_scan_report" not in warnings:
                warnings.append("incomplete_scan_report")
        if prot_count > 0:
            has_protector = True
            advisory_warnings.append("protector_signals_present")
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

    prof_res = evaluate_struct_json(dev_root, "dev", profile_json_rel, warnings)
    if prof_res["valid"]:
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
    needs_narrow_rescan = (
        scan_summary["recommended_next_step"] == "narrow_rescan_once_then_static_first"
        and not prof_res["valid"]
    )
    p2_notes: list[str] = []
    if scan_incomplete:
        p2_notes.append("scan report is incomplete, failed, blocked, or invalid")
    if has_protector:
        p2_notes.append("protector signals detected; keep DRM intact")
    if needs_narrow_rescan:
        p2_notes.append("narrow_rescan_once_then_static_first pending")

    if scan_res["needs_review"] or prof_res["needs_review"] or scan_incomplete:
        p2_status = "needs_review"
    elif (
        scan_res["valid"]
        and scan_summary["coverage_complete"] is True
        and prof_res["valid"]
        and (not oss_step or f"artifact:{matrix_rel}" in p2_present)
    ):
        p2_status = "done"
    elif p2_present or needs_narrow_rescan:
        p2_status = "in_progress"
    else:
        p2_status = "pending"

    # Phase 3: Ghidra/ABI, container, surface & font scope (evidence_packet is optional)
    p3_present: list[str] = []
    p3_missing: list[str] = []
    for ep_rel in (f"tooling/notes/{title}_evidence_packet.md", f"docs/{title}_evidence_packet.md"):
        if rel_exists_file(dev_root, ep_rel):
            p3_present.append(f"dev:{ep_rel}")

    cc_res = evaluate_result_report(
        eff_artifact, "artifact", f"reports/{title}_container_contract_report.json", title, warnings
    )
    rc_res = evaluate_result_report(
        eff_artifact, "artifact", f"reports/{title}_repack_contract_report.json", title, warnings
    )
    fg_res = evaluate_result_report(
        eff_artifact, "artifact", f"reports/{title}_font_glyph_scope.json", title, warnings
    )
    tt_res = evaluate_result_report(
        eff_artifact, "artifact", f"reports/{title}_text_output_trace_report.json", title, warnings
    )
    for rel, res in (
        (f"reports/{title}_container_contract_report.json", cc_res),
        (f"reports/{title}_repack_contract_report.json", rc_res),
        (f"reports/{title}_font_glyph_scope.json", fg_res),
        (f"reports/{title}_text_output_trace_report.json", tt_res),
    ):
        if res["valid"]:
            p3_present.append(f"artifact:{rel}")
        else:
            p3_missing.append(f"artifact:{rel}")

    p3_needs_review = cc_res["needs_review"] or rc_res["needs_review"] or fg_res["needs_review"] or tt_res["needs_review"]
    static_extraction_ready = cc_res["valid"]
    p3_notes: list[str] = []
    if p3_needs_review:
        p3_status = "needs_review"
    elif cc_res["valid"] and rc_res["valid"]:
        p3_status = "done"
    elif p3_present:
        p3_status = "in_progress"
    else:
        p3_status = "pending"

    if static_extraction_ready and p3_status == "in_progress":
        p3_notes.append("runtime_analysis_delegated_to_model_and_user")
        p3_notes.append("early_canon_workbook_and_no_grow_translation_available")

    # Phase 4: Canon, workbook creation & CLI scaffold (Track B entry)
    p4_present: list[str] = []
    p4_missing: list[str] = []
    if rel_exists_file(dev_root, "tooling/localization/term_priority_policy.md"):
        p4_present.append("dev:tooling/localization/term_priority_policy.md")
    else:
        p4_missing.append("dev:tooling/localization/term_priority_policy.md")

    has_workbooks = rel_dir_nonempty(dev_root, "tooling/localization/workbooks")
    if has_workbooks:
        p4_present.append("dev:tooling/localization/workbooks/")
    else:
        p4_missing.append("dev:tooling/localization/workbooks/")

    ws_res = evaluate_result_report(
        eff_artifact, "artifact", f"reports/{title}_workbook_shape_report.json", title, warnings
    )
    if ws_res["valid"]:
        p4_present.append(f"artifact:reports/{title}_workbook_shape_report.json")
    else:
        p4_missing.append(f"artifact:reports/{title}_workbook_shape_report.json")

    for rel in ("tooling/agent_context/pipeline.md", "AGENTS.md"):
        if rel_exists_file(dev_root, rel):
            p4_present.append(f"dev:{rel}")
        else:
            p4_missing.append(f"dev:{rel}")

    sm_res = evaluate_struct_json(dev_root, "dev", "tooling/tests/suite_manifest.json", warnings)
    if sm_res["valid"]:
        p4_present.append("dev:tooling/tests/suite_manifest.json")
    else:
        p4_missing.append("dev:tooling/tests/suite_manifest.json")

    cli_files = find_tooling_cli_files(dev_root)
    if cli_files:
        for cf in cli_files:
            p4_present.append(f"dev:{cf}")
    else:
        p4_missing.append("dev:tooling/<pipeline_pkg>/cli.py")

    if ws_res["needs_review"] or sm_res["needs_review"]:
        p4_status = "needs_review"
    elif (
        "dev:tooling/localization/term_priority_policy.md" in p4_present
        and has_workbooks
        and ws_res["valid"]
        and sm_res["valid"]
        and bool(cli_files)
    ):
        p4_status = "done"
    elif p4_present:
        p4_status = "in_progress"
    else:
        p4_status = "pending"

    # Phase 5: Translation fill, polish, human review & promotion (Track B)
    p5_present: list[str] = []
    p5_missing: list[str] = []
    if has_workbooks:
        p5_present.append("dev:tooling/localization/workbooks/")
    else:
        p5_missing.append("dev:tooling/localization/workbooks/")

    gr_res = evaluate_struct_json(dev_root, "dev", "tooling/localization/registry/glyph_registry.json", warnings)
    if gr_res["valid"]:
        p5_present.append("dev:tooling/localization/registry/glyph_registry.json")

    pf_res = evaluate_result_report(
        eff_artifact, "artifact", f"reports/{title}_preflight_report.json", title, warnings
    )
    if pf_res["valid"]:
        p5_present.append(f"artifact:reports/{title}_preflight_report.json")
    else:
        p5_missing.append(f"artifact:reports/{title}_preflight_report.json")

    pp_exists = False
    pp_bad = False
    for pp_rel in ("prepared-promotion-plan.json", "reports/prepared-promotion-plan.json"):
        pp_cand = evaluate_struct_json(eff_artifact, "artifact", pp_rel, warnings)
        if pp_cand["exists"]:
            pp_exists = True
            pp_bad = pp_bad or pp_cand["needs_review"]
            if pp_cand["valid"]:
                p5_present.append(f"artifact:{pp_rel}")
            break
    if not pp_exists:
        p5_missing.append("artifact:prepared-promotion-plan.json")

    if gr_res["needs_review"] or pf_res["needs_review"] or pp_bad:
        p5_status = "needs_review"
    elif has_workbooks and pf_res["valid"] and (not gr_res["exists"] or gr_res["valid"]):
        p5_status = "done"
    elif p5_present:
        p5_status = "in_progress"
    else:
        p5_status = "pending"

    # Phase 6: In-game apply & sealed build including font, launcher, and optional hook (Convergence)
    p6_present: list[str] = []
    p6_missing: list[str] = []
    if rel_dir_nonempty(dev_root, "tooling/launchers"):
        p6_present.append("dev:tooling/launchers/")
    else:
        p6_missing.append("dev:tooling/launchers/")

    if rel_dir_nonempty(dev_root, "tooling/runtime"):
        p6_present.append("dev:tooling/runtime/")

    fc_res = evaluate_result_report(
        eff_artifact, "artifact", f"reports/{title}_font_coverage_report.json", title, warnings
    )
    if fc_res["valid"]:
        p6_present.append(f"artifact:reports/{title}_font_coverage_report.json")
    else:
        p6_missing.append(f"artifact:reports/{title}_font_coverage_report.json")

    bp_res = {"exists": False, "valid": False, "needs_review": False, "obj": None}
    for bp_rel in ("patch_build/build_plan.json", "build_plan.json"):
        cand = evaluate_struct_json(eff_artifact, "artifact", bp_rel, warnings)
        if cand["exists"]:
            bp_res = cand
            if cand["valid"]:
                p6_present.append(f"artifact:{bp_rel}")
            break
    if not bp_res["valid"]:
        p6_missing.append("artifact:patch_build/build_plan.json")

    sp_res = {"exists": False, "valid": False, "needs_review": False, "obj": None}
    for sp_rel in ("patch_build/source_provenance.json", "source_provenance.json"):
        cand = evaluate_struct_json(eff_artifact, "artifact", sp_rel, warnings)
        if cand["exists"]:
            sp_res = cand
            if cand["valid"]:
                p6_present.append(f"artifact:{sp_rel}")
            break
    if not sp_res["valid"]:
        p6_missing.append("artifact:patch_build/source_provenance.json")

    dv_res = evaluate_result_report(
        eff_artifact, "artifact", f"reports/{title}_deployment_verification_report.json", title, warnings
    )
    if dv_res["valid"]:
        p6_present.append(f"artifact:reports/{title}_deployment_verification_report.json")
    else:
        p6_missing.append(f"artifact:reports/{title}_deployment_verification_report.json")

    if fc_res["needs_review"] or bp_res["needs_review"] or sp_res["needs_review"] or dv_res["needs_review"]:
        p6_status = "needs_review"
    elif (
        "dev:tooling/launchers/" in p6_present
        and fc_res["valid"]
        and bp_res["valid"]
        and sp_res["valid"]
        and dv_res["valid"]
    ):
        p6_status = "done"
    elif p6_present:
        p6_status = "in_progress"
    else:
        p6_status = "pending"

    # Phase 7: Stabilization, 8-axis regression & single-variable repair QA
    p7_present: list[str] = []
    p7_missing: list[str] = []
    rm_res = evaluate_result_report(
        eff_artifact, "artifact", f"reports/{title}_regression_matrix.json", title, warnings
    )
    if rm_res["valid"]:
        p7_present.append(f"artifact:reports/{title}_regression_matrix.json")
    else:
        p7_missing.append(f"artifact:reports/{title}_regression_matrix.json")

    if rm_res["needs_review"]:
        p7_status = "needs_review"
    elif rm_res["valid"]:
        p7_status = "done"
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

    rp_res = evaluate_result_report(
        eff_artifact, "artifact", f"reports/{title}_release_package_report.json", title, warnings
    )
    if rp_res["valid"]:
        p8_present.append(f"artifact:reports/{title}_release_package_report.json")
    else:
        p8_missing.append(f"artifact:reports/{title}_release_package_report.json")

    if rp_res["needs_review"]:
        p8_status = "needs_review"
    elif (
        "artifact:release_plans/" in p8_present
        and "artifact:release_candidates/" in p8_present
        and rp_res["valid"]
    ):
        p8_status = "done"
    elif p8_present:
        p8_status = "in_progress"
    else:
        p8_status = "pending"

    p1_notes: list[str] = []
    if overlap:
        p1_notes.append("in_place_game_root_overlap")
    if artifact_overlap:
        p1_notes.append("artifact_in_game_root")
    if guide_state_bad:
        p1_notes.append("malformed_guide_state")

    phase_states = [
        build_phase_entry(1, p1_status, p1_present, p1_missing, p1_notes),
        build_phase_entry(2, p2_status, p2_present, p2_missing, p2_notes),
        build_phase_entry(3, p3_status, p3_present, p3_missing, p3_notes),
        build_phase_entry(4, p4_status, p4_present, p4_missing),
        build_phase_entry(5, p5_status, p5_present, p5_missing),
        build_phase_entry(6, p6_status, p6_present, p6_missing),
        build_phase_entry(7, p7_status, p7_present, p7_missing),
        build_phase_entry(8, p8_status, p8_present, p8_missing),
    ]

    # Apply agreed skips only when a phase is neither done nor blocked by hard review warnings.
    applied_skipped_phases: list[int] = []
    for entry in phase_states:
        pnum = entry["phase"]
        if pnum in requested_skipped_phases:
            if entry["status"] == "needs_review":
                warnings.append(f"skip_blocked_by_needs_review:phase_{pnum}")
            elif entry["status"] != "done":
                entry["status"] = "skipped"
                entry["notes"].append("marked skipped in guide_state")
                applied_skipped_phases.append(pnum)

    # Surface unverified user hypotheses on their phase notes.
    for item in priority_user_hypotheses:
        phase_idx = item["phase"] - 1
        if 0 <= phase_idx < len(phase_states):
            phase_states[phase_idx]["notes"].append(f"verify_user_hypothesis_first:{item['id']}")

    # Priority order for recommended_phase:
    # 1) path overlap -> 1, 2) earliest needs_review, 3) earliest incomplete/pending or user-hypothesis phase,
    # 4) all done/skipped with phases_done < 8 -> scope reassessment on phase 1.
    next_gate_override: str | None = None
    phases_done = sum(1 for p in phase_states if p["status"] == "done")
    review_phases = [p["phase"] for p in phase_states if p["status"] == "needs_review"]
    open_phases = [p["phase"] for p in phase_states if p["status"] not in ("done", "skipped")]
    if overlap or artifact_overlap:
        recommended_phase = 1
    elif review_phases:
        recommended_phase = review_phases[0]
    elif open_phases:
        recommended_phase = open_phases[0]
    elif phases_done < 8:
        recommended_phase = 1
        next_gate_override = "scope_reassessment_required"
    else:
        recommended_phase = 8

    recommended_skill = PHASE_SKILLS[recommended_phase]
    if next_gate_override == "scope_reassessment_required":
        recommended_skill = "jhf-kr-patch-guide"
    elif recommended_phase == 2:
        if not scan_summary["present"] or scan_incomplete or needs_narrow_rescan:
            recommended_skill = "game-engine-structure-scan"
        elif oss_step and f"artifact:{matrix_rel}" not in p2_present:
            recommended_skill = "game-engine-deep-research"
        else:
            recommended_skill = "jhf-kr-patch-guide"

    # Expose unverified user hypotheses at or before recommended_phase so they are never silently bypassed.
    pending_priority_user_hypotheses = [
        item for item in priority_user_hypotheses if item["phase"] <= recommended_phase
    ]

    uncertain_markers = (
        "malformed_report_json:",
        "malformed_guide_state:",
        "incomplete_scan_report",
        "malformed_scan_enum:",
        "empty_json_artifact:",
    )
    has_uncertain = any(w.startswith(uncertain_markers) for w in warnings)
    if overlap or artifact_overlap:
        status = "blocked"
        failure_type: str | None = "path_mismatch"
    elif has_uncertain or scan_incomplete or guide_state_bad:
        status = "uncertain"
        failure_type = None
    else:
        status = "success"
        failure_type = None

    # Proof layers require underlying reports to attest success; disk presence alone never upgrades proofs.
    if scan_incomplete or scan_res["needs_review"] or cc_res["needs_review"] or rc_res["needs_review"]:
        extraction_layer = "uncertain"
    elif _report_proof_success(cc_res, "extraction") and _report_proof_success(rc_res, "extraction"):
        extraction_layer = "success"
    else:
        extraction_layer = "pending"

    if (
        bp_res["valid"]
        and sp_res["valid"]
        and rm_res["valid"]
        and dv_res["valid"]
        and (_report_proof_success(rm_res, "build_apply") or _report_proof_success(dv_res, "build_apply"))
    ):
        build_apply_layer = "success"
    else:
        build_apply_layer = "pending"

    if (
        "artifact:release_plans/" in p8_present
        and "artifact:release_candidates/" in p8_present
        and _report_proof_success(rp_res, "package_release")
    ):
        package_release_layer = "success"
    else:
        package_release_layer = "pending"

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
        "phases_done": phases_done,
        "phases_skipped": len(applied_skipped_phases),
        "phases_in_progress": sum(1 for p in phase_states if p["status"] == "in_progress"),
        "phases_needs_review": sum(1 for p in phase_states if p["status"] == "needs_review"),
        "phases_pending": sum(1 for p in phase_states if p["status"] == "pending"),
        "present_artifacts_total": sum(len(p["present_artifacts"]) for p in phase_states),
        "missing_artifacts_total": sum(len(p["missing_artifacts"]) for p in phase_states),
        "recorded_decisions": len(recorded_decision_ids),
        "open_decisions": len(open_decision_ids),
        "unverified_hypotheses": len(unverified_hypothesis_ids),
        "unverified_user_hypotheses": len(priority_user_hypotheses),
        "warnings": len(warnings),
        "advisory_warnings": len(advisory_warnings),
    }

    # Derive two-track summary and translation budget mode without altering proof gates.
    # Allow early localization when static extraction is ready or an existing workbook is already present.
    localization_ready = static_extraction_ready or has_workbooks
    if phase_states[2]["status"] == "done":
        translation_budget_mode = "profile_verified_budget"
    elif localization_ready:
        translation_budget_mode = "original_span_no_grow"
    else:
        translation_budget_mode = "not_ready"

    parallel_tracks = (
        ["phase_4_early_canon_workbook", "phase_5_parallel_translation_no_grow"]
        if (localization_ready and phase_states[2]["status"] != "done" and not overlap and not artifact_overlap)
        else []
    )

    tech_statuses = [phase_states[i - 1]["status"] for i in (1, 2, 3, 6, 7)]
    if "needs_review" in tech_statuses:
        tech_track_status = "needs_review"
    elif all(s == "done" for s in tech_statuses):
        tech_track_status = "done"
    elif any(s in ("done", "in_progress") for s in tech_statuses):
        tech_track_status = "in_progress"
    else:
        tech_track_status = "pending"

    loc_statuses = [phase_states[i - 1]["status"] for i in (4, 5)]
    if "needs_review" in loc_statuses:
        loc_track_status = "needs_review"
    elif all(s == "done" for s in loc_statuses):
        loc_track_status = "done"
    elif any(s in ("done", "in_progress") for s in loc_statuses):
        loc_track_status = "in_progress"
    elif localization_ready:
        loc_track_status = "eligible"
    else:
        loc_track_status = "locked"

    tracks = {
        "tech_track": {
            "status": tech_track_status,
            "static_extraction_ready": static_extraction_ready,
            "runtime_analysis_delegated": static_extraction_ready and phase_states[2]["status"] != "done",
            "recommended_skill": "jhf-kr-patch-analyze",
            "phases": [1, 2, 3, 6, 7],
        },
        "localization_track": {
            "status": loc_track_status,
            "early_entry_allowed": localization_ready,
            "budget_mode": translation_budget_mode,
            "recommended_skill": "jhf-kr-patch-localize",
            "phases": [4, 5],
        },
        "convergence": {
            "ready": phase_states[2]["status"] == "done" and phase_states[4]["status"] == "done",
            "phases": [6, 7, 8],
        },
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
        "advisory_warnings": advisory_warnings,
        "errors": errors,
        "proof_layers": proof_layers,
        "stop_line": stop_line,
        "next_gate": next_gate_override or PHASE_NEXT_GATES[recommended_phase],
        "inspection_roots": inspection_roots,
        "recommended_phase": recommended_phase,
        "recommended_stage_band": STAGE_BANDS[recommended_phase],
        "recommended_skill": recommended_skill,
        "recommended_references": PHASE_REFERENCES[recommended_phase],
        "translation_budget_mode": translation_budget_mode,
        "parallel_tracks": parallel_tracks,
        "tracks": tracks,
        "phase_states": phase_states,
        "skipped_phases": applied_skipped_phases,
        "recorded_decision_ids": recorded_decision_ids,
        "open_decision_ids": open_decision_ids,
        "unverified_hypothesis_ids": unverified_hypothesis_ids,
        "priority_user_hypotheses": priority_user_hypotheses,
        "pending_priority_user_hypotheses": pending_priority_user_hypotheses,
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


def _ok_report(title: str, layer: str | None = None) -> dict[str, Any]:
    proofs = {
        "extraction": "pending",
        "build_apply": "pending",
        "package_release": "pending",
        "runtime_memory": "pending",
        "runtime_visible": "pending",
    }
    if layer is not None:
        proofs[layer] = "success"
    return {
        "status": "success",
        "errors": [],
        "target": {"title": title},
        "proof_layers": proofs,
    }


def _seed_phase1(dev: Path, art: Path, game: Path, title: str) -> None:
    _write_text(dev / "tooling/notes/session_boot.md", "# boot\n")
    _write_text(dev / f"tooling/notes/{title}_master_status.md", "# status\n")
    _write_text(dev / ".gitignore", "analysis_out/\n")
    _write_text(dev / ".jhf-kr-patch/config.json.example", "{}\n")
    _write_json(dev / f"tooling/config/{title}_source_lock.json", {"entries": []})
    _write_json(art / f"reports/{title}_readiness_report.json", _ok_report(title))
    _write_json(game / "_originals/manifest.json", {"entries": []})


def _seed_phase2(dev: Path, art: Path, title: str, scan_data: dict[str, Any], with_matrix: bool = True) -> None:
    _write_json(art / f"reports/{title}_engine_structure_scan.json", scan_data)
    _write_json(dev / f"tooling/notes/{title}_profile.json", {"engine_class": scan_data.get("engine_class")})
    if with_matrix:
        _write_text(art / f"reports/{title}_known_engine_tool_matrix.md", "# matrix\n")


def _seed_phase3(dev: Path, art: Path, title: str) -> None:
    _write_text(dev / f"tooling/notes/{title}_evidence_packet.md", "# packet\n")
    _write_json(art / f"reports/{title}_container_contract_report.json", _ok_report(title, "extraction"))
    _write_json(art / f"reports/{title}_repack_contract_report.json", _ok_report(title, "extraction"))


def _seed_phase4(dev: Path, art: Path, title: str) -> None:
    _write_text(dev / "tooling/localization/term_priority_policy.md", "# policy\n")
    _write_text(dev / "tooling/localization/workbooks/main.xlsx", "stub\n")
    _write_json(art / f"reports/{title}_workbook_shape_report.json", _ok_report(title))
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
                "errors": [],
                "target": {"title": title},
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
                "errors": [],
                "target": {"title": title},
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

        # 6. Phase 2 complete with protector_signals -> Phase 3 + advisory warning (status remains success)
        dev6, art6, game6 = base / "c6_dev", base / "c6_art", base / "c6_game"
        _seed_phase1(dev6, art6, game6, title)
        _seed_phase2(
            dev6,
            art6,
            title,
            {
                "status": "success",
                "errors": [],
                "target": {"title": title},
                "coverage": {"complete": True},
                "engine_class": "custom_engine",
                "confidence": "weak_hypothesis",
                "recommended_next_step": "static_first_ghidra_abi",
                "oss_unpack_candidates": [],
                "protector_signals": [{"protector": "sample_drm"}],
            },
        )
        r6 = inspect_project(dev6, title, art6, game6)
        _check(r6["status"] == "success", "case 6 advisory does not fail status")
        _check(r6["phase_states"][1]["status"] == "done", "case 6 phase 2 done")
        _check("protector_signals_present" in r6["advisory_warnings"], "case 6 advisory warning")
        _check(r6["recommended_phase"] == 3, "case 6 phase 3")
        _check(r6["recommended_skill"] == "jhf-kr-patch-analyze", "case 6 analyze skill")

        # 7. Phase 3 complete -> Phase 4
        dev7, art7, game7 = base / "c7_dev", base / "c7_art", base / "c7_game"
        _seed_phase1(dev7, art7, game7, title)
        _seed_phase2(
            dev7,
            art7,
            title,
            {
                "status": "success",
                "errors": [],
                "target": {"title": title},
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
        _check(r7["proof_layers"]["extraction"] == "success", "case 7 extraction proof")
        _check(r7["recommended_phase"] == 4, "case 7 phase 4")

        # 8. Phase 4 complete -> Phase 5 (jhf-kr-patch-localize)
        _seed_phase4(dev7, art7, title)
        r8 = inspect_project(dev7, title, art7, game7)
        _check(r8["phase_states"][3]["status"] == "done", "case 8 phase 4 done")
        _check(r8["recommended_phase"] == 5, "case 8 phase 5")
        _check(r8["recommended_skill"] == "jhf-kr-patch-localize", "case 8 localize skill")

        # 9. Invalid title (including inner '..') and --out inside game_root rejected
        for bad_t in ("../escape", "abc..def", "-bad"):
            bad_title_ok = False
            try:
                validate_title(bad_t)
            except GuideInspectionError as exc:
                bad_title_ok = exc.code == "ERR_GUIDE_TITLE_INVALID"
            _check(bad_title_ok, f"case 9 invalid title {bad_t!r}")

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
        _check(r10["phase_states"][3]["status"] == "needs_review", "case 10 phase 4 needs_review")
        _check(
            any(w.startswith("malformed_report_json:artifact:") for w in r10["warnings"]),
            "case 10 malformed json warning",
        )

        hl_target = base / "hardlink_target.json"
        hl_anchor = base / "hardlink_anchor.json"
        _write_json(hl_target, {"report_type": REPORT_TYPE, "old": True})
        try:
            os.link(hl_target, hl_anchor)
            hardlink_supported = True
        except OSError:
            hardlink_supported = False
        if hardlink_supported:
            write_report_atomic(hl_target, {"report_type": REPORT_TYPE, "new": True})
            _check(json.loads(hl_anchor.read_text(encoding="utf-8"))["old"] is True, "case 10 hardlink untouched")
            _check(json.loads(hl_target.read_text(encoding="utf-8"))["new"] is True, "case 10 target replaced")

        # 11. Valid full artifacts across 8 phases still never auto-prove runtime_visible
        _write_text(dev7 / "tooling/localization/term_priority_policy.md", "# policy\n")
        _write_text(dev7 / "tooling/localization/workbooks/main.xlsx", "stub\n")
        _write_json(art7 / f"reports/{title}_workbook_shape_report.json", _ok_report(title))
        _write_json(art7 / f"reports/{title}_preflight_report.json", _ok_report(title))
        _write_text(dev7 / "tooling/launchers/launcher.cs", "// stub\n")
        _write_json(art7 / f"reports/{title}_font_coverage_report.json", _ok_report(title))
        _write_json(art7 / "patch_build/build_plan.json", {"inputs": [{"root_kind": "dev", "rel_path": "a"}]})
        _write_json(art7 / "patch_build/source_provenance.json", {"head": "stub", "dirty": False})
        _write_json(art7 / f"reports/{title}_regression_matrix.json", _ok_report(title, "build_apply"))
        _write_json(art7 / f"reports/{title}_deployment_verification_report.json", _ok_report(title, "build_apply"))
        _write_text(art7 / "release_plans/0.1.0/plan.md", "# plan\n")
        _write_json(art7 / "release_candidates/0.1.0/manifest.json", _ok_report(title))
        _write_json(art7 / f"reports/{title}_release_package_report.json", _ok_report(title, "package_release"))
        r11 = inspect_project(dev7, title, art7, game7)
        _check(r11["counts"]["phases_done"] == 8, "case 11 all 8 phases done")
        _check(r11["proof_layers"]["build_apply"] == "success", "case 11 build_apply proof")
        _check(r11["proof_layers"]["package_release"] == "success", "case 11 package_release proof")
        _check(r11["proof_layers"]["runtime_memory"] == "pending", "case 11 runtime_memory pending")
        _check(r11["proof_layers"]["runtime_visible"] == "pending", "case 11 runtime_visible remains pending")
        _check(str(base) not in json.dumps(r11, ensure_ascii=False), "case 11 abs path leak")

        # 12. Legacy 6-col table compatibility + skipped phases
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
        _check(r12["priority_user_hypotheses"] == [{"id": "H-001", "phase": 2}], "case 12 legacy user priority")
        _check(r12["pending_priority_user_hypotheses"] == [{"id": "H-001", "phase": 2}], "case 12 surfaced before p4")
        _check(r12["counts"]["phases_skipped"] == 3, "case 12 phases_skipped count")
        _check(r12["proof_layers"]["extraction"] == "pending", "case 12 skipped never proves extraction")

        # 13. Hard warnings cannot be bypassed by skipped markers; skipped_phases matches applied only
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
        _check(r13a["skipped_phases"] == [2], "case 13a only applied skips reported")
        _check(r13a["counts"]["phases_skipped"] == len(r13a["skipped_phases"]), "case 13a skip count consistent")
        _check("skip_blocked_by_needs_review:phase_1" in r13a["warnings"], "case 13a skip blocked warning")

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
                    "| 2 | triage | pre-Stage | skipped | | |",
                ]
            )
            + "\n",
        )
        _write_json(
            art13b / f"reports/{title}_engine_structure_scan.json",
            {
                "status": "uncertain",
                "errors": [],
                "target": {"title": title},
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
        _check(r13b["skipped_phases"] == [], "case 13b blocked skip excluded")

        # 14. 7-column Hypotheses & Verification table separates user priority vs reanalysis
        dev14, art14 = base / "c14_dev", base / "c14_art"
        dev14.mkdir()
        art14.mkdir()
        _write_text(
            dev14 / f"tooling/notes/{title}_guide_state.md",
            "\n".join(
                [
                    "## Hypotheses & Verification",
                    "| ID | Phase | 출처 | 가설 | 신뢰도 | 검증 방법 / 결과 | 상태 |",
                    "| --- | --- | --- | --- | --- | --- | --- |",
                    "| H-001 | 2 | user | Suspect custom XOR pack | `weak_hypothesis` | scan | `unverified` |",
                    "| H-002 | 2 | user | Wrong engine guess | `weak_hypothesis` | scan refuted | `refuted` |",
                    "| H-003 | 3 | reanalysis | Try zlib chunk header | `strong_hypothesis` | probe | `unverified` |",
                    "| H-004 | 2 | user | <placeholder untouched> | `weak_hypothesis` | scan | `unverified` |",
                ]
            )
            + "\n",
        )
        r14 = inspect_project(dev14, title, art14, None)
        _check(r14["unverified_hypothesis_ids"] == ["H-001", "H-003"], "case 14 unverified ids")
        _check(r14["priority_user_hypotheses"] == [{"id": "H-001", "phase": 2}], "case 14 priority user only")
        _check("verify_user_hypothesis_first:H-001" in r14["phase_states"][1]["notes"], "case 14 p2 note")

        # 15. Failed reports, mismatched title, empty dicts, and .gitkeep dirs never prove success
        dev15, art15 = base / "c15_dev", base / "c15_art"
        dev15.mkdir()
        art15.mkdir()
        bad_rep = {"status": "failed", "errors": ["bad"], "target": {"title": "other_title"}}
        for rep_name in (
            f"{title}_readiness_report.json",
            f"{title}_container_contract_report.json",
            f"{title}_repack_contract_report.json",
            f"{title}_regression_matrix.json",
            f"{title}_deployment_verification_report.json",
            f"{title}_release_package_report.json",
        ):
            _write_json(art15 / "reports" / rep_name, bad_rep)
        _write_json(art15 / "patch_build/build_plan.json", {})
        _write_json(art15 / "patch_build/source_provenance.json", {})
        _write_text(art15 / "release_plans/.gitkeep", "")
        _write_text(art15 / "release_candidates/.keep", "")
        r15 = inspect_project(dev15, title, art15, None)
        _check(r15["counts"]["phases_done"] == 0, "case 15 zero phases done")
        _check(r15["proof_layers"]["extraction"] == "uncertain", "case 15 extraction not success")
        _check(r15["proof_layers"]["build_apply"] == "pending", "case 15 build_apply pending")
        _check(r15["proof_layers"]["package_release"] == "pending", "case 15 package_release pending")

        # 16. Actual distributed guide-state template produces zero fake decisions/hypotheses/skips
        tpl_path = Path(__file__).resolve().parents[2] / "jhf-kr-patch" / "templates" / "guide-state.md"
        _check(tpl_path.is_file(), "case 16 template exists")
        dev16, art16 = base / "c16_dev", base / "c16_art"
        dev16.mkdir()
        art16.mkdir()
        _write_text(dev16 / f"tooling/notes/{title}_guide_state.md", tpl_path.read_text(encoding="utf-8"))
        r16 = inspect_project(dev16, title, art16, None)
        _check(r16["recorded_decision_ids"] == [], "case 16 no fake decisions")
        _check(r16["unverified_hypothesis_ids"] == [], "case 16 no fake hypotheses")
        _check(r16["skipped_phases"] == [], "case 16 no fake skips")

        # 17. Markdown edge cases: '<' comparator, bold status, Phase label, Korean origin, escaped pipe,
        #     code fence ignore, superscript phase, duplicate ID last-row-wins, checklist Q, CP949 file
        dev17, art17 = base / "c17_dev", base / "c17_art"
        dev17.mkdir()
        art17.mkdir()
        _write_text(
            dev17 / f"tooling/notes/{title}_guide_state.md",
            "\n".join(
                [
                    "```markdown",
                    "## Phase Progress (1~8)",
                    "| 1 | fake | pre | skipped | | |",
                    "```",
                    "## Decision Log",
                    "| ID | Phase | Issue | Decision | Rationale | Reversibility | Status |",
                    "| --- | --- | --- | --- | --- | --- | --- |",
                    "| D-010 | 1 | root | separate | safe | two-way | confirmed |",
                    "| D-010 | 1 | root | changed | updated | two-way | superseded |",
                    "## Hypotheses & Verification",
                    "| ID | Phase | 출처 | 가설 | 신뢰도 | 검증 방법 / 결과 | 상태 |",
                    "| --- | --- | --- | --- | --- | --- | --- |",
                    "| H-010 | Phase 2 | 사용자 | size < 16 header a\\|b | weak_hypothesis | probe | **unverified** |",
                    "| H-011 | 2 | user | dup test | weak_hypothesis | init | unverified |",
                    "| H-011 | 2 | user | dup test | weak_hypothesis | disproved | refuted |",
                    "| H-012 | ² | user | bad superscript | weak_hypothesis | check | unverified |",
                    "## Open Frontier",
                    "- [ ] Q1: confirm header size < 16",
                ]
            )
            + "\n",
        )
        r17 = inspect_project(dev17, title, art17, None)
        _check(r17["skipped_phases"] == [], "case 17 fenced skip ignored")
        _check(r17["recorded_decision_ids"] == [], "case 17 duplicate D-010 last-row superseded")
        _check("duplicate_id_in_guide_state:D-010" in r17["warnings"], "case 17 dup D warning")
        _check("duplicate_id_in_guide_state:H-011" in r17["warnings"], "case 17 dup H warning")
        _check("H-010" in r17["unverified_hypothesis_ids"], "case 17 comparator & bold preserved")
        _check("H-011" not in r17["unverified_hypothesis_ids"], "case 17 H-011 refuted wins")
        _check({"id": "H-010", "phase": 2} in r17["priority_user_hypotheses"], "case 17 Phase 2 + Korean origin")
        _check("Q1" in r17["open_decision_ids"], "case 17 checklist Q1 parsed")

        dev17b = base / "c17b_dev"
        (dev17b / "tooling/notes").mkdir(parents=True)
        (dev17b / f"tooling/notes/{title}_guide_state.md").write_bytes("한글 CP949 내용".encode("cp949"))
        r17b = inspect_project(dev17b, title, None, None)
        _check(r17b["status"] == "uncertain", "case 17b cp949 uncertain")
        _check(any(w.startswith("malformed_guide_state:") for w in r17b["warnings"]), "case 17b cp949 warning")

        # 18. JSON/security edge cases: NaN, deep nesting, huge int, enum leak, str bool, artifact overlap,
        #     refuse overwrite .md, all-skipped scope reassessment
        dev18, art18, game18 = base / "c18_dev", base / "c18_art", base / "c18_game"
        dev18.mkdir()
        art18.mkdir()
        game18.mkdir()
        _write_text(art18 / f"reports/{title}_readiness_report.json", '{"status": "success", "x": NaN}\n')
        _write_text(art18 / f"reports/{title}_workbook_shape_report.json", "[" * 1500 + "]" * 1500)
        _write_text(art18 / f"reports/{title}_preflight_report.json", '{"n": ' + ("9" * 5000) + "}")
        _write_json(
            art18 / f"reports/{title}_engine_structure_scan.json",
            {
                "status": "success",
                "errors": [],
                "target": {"title": title},
                "coverage": {"complete": "false"},
                "engine_class": str(base),
                "confidence": "confirmed",
                "recommended_next_step": "static_first_ghidra_abi",
            },
        )
        r18 = inspect_project(dev18, title, art18, game18)
        _check(r18["status"] == "uncertain", "case 18 json/scan uncertain")
        _check(r18["scan_summary"]["engine_class"] is None, "case 18 enum leak stripped")
        _check(str(base) not in json.dumps(r18, ensure_ascii=False), "case 18 no abs path leak")
        _check(r18["scan_summary"]["coverage_complete"] is None, "case 18 string bool rejected")

        nested_art = game18 / "out_art"
        nested_art.mkdir()
        r18_art = inspect_project(dev18, title, nested_art, game18)
        _check(r18_art["status"] == "blocked", "case 18 artifact in game blocked")
        _check("artifact_in_game_root" in r18_art["warnings"], "case 18 artifact warning")

        unrelated_md = base / "keep_me.md"
        _write_text(unrelated_md, "# do not overwrite\n")
        refused = False
        try:
            write_report_atomic(unrelated_md, {"report_type": REPORT_TYPE})
        except GuideInspectionError as exc:
            refused = exc.code == "ERR_GUIDE_OUT_REFUSE_OVERWRITE"
        _check(refused, "case 18 refuse overwrite unrelated md")

        dev18s, art18s = base / "c18s_dev", base / "c18s_art"
        dev18s.mkdir()
        art18s.mkdir()
        _write_text(
            dev18s / f"tooling/notes/{title}_guide_state.md",
            "\n".join(
                [
                    "## Phase Progress (1~8)",
                    "| Phase | Name | Stage | Status | Evidence | Exit Gate |",
                    "| --- | --- | --- | --- | --- | --- |",
                    *[f"| {p} | p{p} | pre | skipped | | |" for p in range(1, 9)],
                ]
            )
            + "\n",
        )
        r18s = inspect_project(dev18s, title, art18s, None)
        _check(r18s["next_gate"] == "scope_reassessment_required", "case 18 all skipped reassessment")
        _check(r18s["recommended_phase"] == 1, "case 18 all skipped resets to p1")

        # 19. narrow_rescan_once_then_static_first stays in Phase 2 with structure-scan when profile missing
        dev19, art19, game19 = base / "c19_dev", base / "c19_art", base / "c19_game"
        _seed_phase1(dev19, art19, game19, title)
        _write_json(
            art19 / f"reports/{title}_engine_structure_scan.json",
            {
                "status": "success",
                "errors": [],
                "target": {"title": title},
                "coverage": {"complete": True},
                "engine_class": "unknown",
                "confidence": "weak_hypothesis",
                "recommended_next_step": "narrow_rescan_once_then_static_first",
                "oss_unpack_candidates": [],
                "protector_signals": [],
            },
        )
        _write_text(
            dev19 / f"tooling/notes/{title}_guide_state.md",
            "\n".join(
                [
                    "## Hypotheses & Verification",
                    "| ID | Phase | 출처 | 가설 | 신뢰도 | 검증 방법 / 결과 | 상태 |",
                    "| --- | --- | --- | --- | --- | --- | --- |",
                    "| H-001 | 2 | user | Mixed engine guess | weak_hypothesis | rescan | unverified |",
                ]
            )
            + "\n",
        )
        r19 = inspect_project(dev19, title, art19, game19)
        _check(r19["recommended_phase"] == 2, "case 19 keeps phase 2 for narrow rescan")
        _check(r19["recommended_skill"] == "game-engine-structure-scan", "case 19 recommends scanner")
        # 20. Phase 3A static extraction enables parallel Track B (early canon/workbook & no-grow translation)
        dev20, art20, game20 = base / "c20_dev", base / "c20_art", base / "c20_game"
        _seed_phase1(dev20, art20, game20, title)
        _seed_phase2(
            dev20,
            art20,
            title,
            {
                "status": "success",
                "errors": [],
                "target": {"title": title},
                "coverage": {"complete": True},
                "engine_class": "custom_engine",
                "confidence": "weak_hypothesis",
                "recommended_next_step": "static_first_ghidra_abi",
                "oss_unpack_candidates": [],
                "protector_signals": [],
            },
        )
        _write_json(art20 / f"reports/{title}_container_contract_report.json", _ok_report(title))
        r20 = inspect_project(dev20, title, art20, game20)
        _check(r20["recommended_phase"] == 3, "case 20 keeps phase 3")
        _check(r20["recommended_skill"] == "jhf-kr-patch-analyze", "case 20 analyze skill")
        _check(
            r20["tracks"]["tech_track"]["recommended_skill"] == "jhf-kr-patch-analyze",
            "case 20 tech track skill",
        )
        _check(r20["translation_budget_mode"] == "original_span_no_grow", "case 20 no-grow budget mode")
        _check(
            r20["parallel_tracks"] == ["phase_4_early_canon_workbook", "phase_5_parallel_translation_no_grow"],
            "case 20 parallel tracks unlocked",
        )
        _check(r20["tracks"]["localization_track"]["status"] == "eligible", "case 20 loc track eligible")
        _check(
            r20["tracks"]["localization_track"]["recommended_skill"] == "jhf-kr-patch-localize",
            "case 20 loc track skill",
        )
        _check(r20["tracks"]["tech_track"]["runtime_analysis_delegated"] is True, "case 20 runtime delegated")
        _check(r20["tracks"]["convergence"]["ready"] is False, "case 20 convergence not ready")
        _check(r20["proof_layers"]["extraction"] == "pending", "case 20 extraction still pending")

        # 21. Existing workbooks without container_contract_report unlock no-grow localize unless paths overlap
        dev21, art21, game21 = base / "c21_dev", base / "c21_art", base / "c21_game"
        _seed_phase1(dev21, art21, game21, title)
        _write_text(dev21 / "tooling/localization/workbooks/main.xlsx", "stub\n")
        r21 = inspect_project(dev21, title, art21, game21)
        _check(r21["tracks"]["tech_track"]["static_extraction_ready"] is False, "case 21 static still false")
        _check(r21["tracks"]["localization_track"]["early_entry_allowed"] is True, "case 21 workbook unlocks localize")
        _check(r21["translation_budget_mode"] == "original_span_no_grow", "case 21 no-grow budget mode")
        _check(
            r21["parallel_tracks"] == ["phase_4_early_canon_workbook", "phase_5_parallel_translation_no_grow"],
            "case 21 parallel tracks unlocked by workbook",
        )
        nested_game21 = dev21 / "nested_game"
        nested_game21.mkdir()
        r21_overlap = inspect_project(dev21, title, art21, nested_game21)
        _check(r21_overlap["status"] == "blocked", "case 21 overlap blocked")
        _check(r21_overlap["parallel_tracks"] == [], "case 21 overlap suppresses parallel tracks")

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
            print(
                f"OK phase={report['recommended_phase']} status={report['status']} "
                f"skill={report['recommended_skill']} budget={report['translation_budget_mode']} "
                f"warnings={report['counts']['warnings']} "
                f"priority_user_hypotheses={len(report['pending_priority_user_hypotheses'])}"
            )
        else:
            sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        return 0
    except GuideInspectionError as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
