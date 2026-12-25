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
SHA256_RE = re.compile(r"^[0-9A-Fa-f]{64}$")
DECISION_ID_RE = re.compile(r"\b(D-\d{3,})\b")
HYPOTHESIS_ID_RE = re.compile(r"\b(H-\d{3,})\b")
PHASE_NUM_RE = re.compile(r"^(?:phase\s*)?([1-8])([ab])?(?:\b|\.)", re.IGNORECASE)
OPEN_ITEM_RE = re.compile(r"^(?:(\[[ xX]\])\s+)?\*{0,2}((?:Q|D-)\d+)\*{0,2}\s*:\s*(.*)$")
KV_BULLET_RE = re.compile(r"^[-*]\s+\*{0,2}`?([a-z_]+)`?\*{0,2}\s*:\s*(.+)$")
IGNORED_DIR_ENTRIES = {".gitkeep", ".keep", ".ds_store", "thumbs.db"}
WORKBOOK_EXTENSIONS = {".xlsx", ".xlsm", ".csv", ".tsv", ".json", ".jsonl", ".po"}

ALLOWED_SCAN_STATUS = {"success", "blocked", "failed", "uncertain", "skipped"}
ALLOWED_PROOF_STATUS = {"success", "blocked", "failed", "uncertain", "skipped", "pending"}
ALLOWED_ROOT_KINDS = {"dev", "game", "artifact", "backup", "deploy", "save", "temp"}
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
ALLOWED_ACTIVE_TRACKS = {"undecided", "analyze", "localize", "parallel", "converged"}
ALLOWED_BUDGET_MODES = {"not_ready", "original_span_no_grow", "profile_verified_budget"}
ALLOWED_PROMOTION_PLAN_STATUS = {"success", "prepared", "promoted"}
PLACEHOLDER_EVIDENCE_TOKENS = {"none", "null", "n/a", "na", "tbd", "todo", "unknown", "pending", "-"}

EXPECTED_REPORT_TYPES: dict[str, set[str]] = {
    "readiness": {"readiness_report", "readiness"},
    "engine_structure_scan": {"engine_structure_scan"},
    "container_contract": {"container_contract", "container_contract_report"},
    "repack_contract": {"repack_contract", "repack_contract_report"},
    "font_glyph_scope": {"font_glyph_scope", "font_glyph_scope_report"},
    "text_output_trace": {"text_output_trace", "text_output_trace_report"},
    "workbook_shape": {"workbook_shape", "workbook_shape_report"},
    "preflight": {"preflight", "preflight_report"},
    "font_coverage": {"font_coverage", "font_coverage_report"},
    "deployment_verification": {"deployment_verification", "deployment_verification_report"},
    "regression_matrix": {"regression_matrix", "regression_matrix_report"},
    "release_package": {"release_package", "release_package_report"},
}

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


def has_reparse_ancestor(path: Path) -> bool:
    """Reject symlinks and junctions on path itself or any existing ancestor segment."""
    probe = path if path.is_absolute() else Path.cwd() / path
    for part in (probe, *probe.parents):
        if is_reparse_path(part):
            return True
    return False


def validate_root_dir(raw_path: str, kind: str, must_exist: bool) -> Path:
    path = Path(raw_path)
    if has_reparse_ancestor(path):
        raise GuideInspectionError("ERR_GUIDE_ROOT_SYMLINK", f"{kind} root or ancestor must not be a symlink or junction")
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


def _no_duplicate_object_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON key rejected: {key}")
        obj[key] = value
    return obj


def write_report_atomic(out_path: Path, payload: dict[str, Any]) -> None:
    """Write report via temp file + os.replace; refuse overwriting unrelated or other-title files."""
    if has_reparse_ancestor(out_path):
        raise GuideInspectionError("ERR_GUIDE_OUT_SYMLINK", "output path or ancestor must not be a symlink or junction")
    if out_path.exists():
        if not out_path.is_file():
            raise GuideInspectionError("ERR_GUIDE_OUT_NOT_FILE", "output path exists and is not a regular file")
        try:
            existing_raw = out_path.read_text(encoding="utf-8")
            existing_obj = json.loads(
                existing_raw,
                object_pairs_hook=_no_duplicate_object_pairs,
                parse_constant=_reject_nonstandard_json,
            )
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
        existing_target = existing_obj.get("target")
        new_target = payload.get("target")
        existing_title = existing_target.get("title") if isinstance(existing_target, dict) else None
        new_title = new_target.get("title") if isinstance(new_target, dict) else None
        if (
            not isinstance(existing_title, str)
            or not existing_title
            or not isinstance(new_title, str)
            or not new_title
            or existing_title != new_title
        ):
            raise GuideInspectionError(
                "ERR_GUIDE_OUT_REFUSE_OVERWRITE",
                "refusing to overwrite existing report with missing, invalid, or different target title",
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


def rel_dir_has_real_files(
    root: Path,
    rel_path: str,
    max_depth: int = 2,
    ignore_readme: bool = False,
) -> bool:
    """Return True only if directory contains a regular non-placeholder, non-reparse file within max_depth."""
    resolved = safe_resolve_child(root, rel_path)
    if resolved is None or not resolved.is_dir():
        return False
    stack: list[tuple[Path, int]] = [(resolved, 0)]
    while stack:
        cur, depth = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    name_low = entry.name.lower()
                    if name_low in IGNORED_DIR_ENTRIES:
                        continue
                    if ignore_readme and name_low.startswith("readme"):
                        continue
                    epath = Path(entry.path)
                    if is_reparse_path(epath):
                        continue
                    try:
                        if entry.is_file(follow_symlinks=False):
                            return True
                        if depth < max_depth and entry.is_dir(follow_symlinks=False):
                            stack.append((epath, depth + 1))
                    except OSError:
                        continue
        except OSError:
            continue
    return False


def rel_dir_has_workbooks(root: Path, rel_path: str) -> bool:
    """Return True only if a non-empty real workbook file exists, ignoring README, lock files, and empty dirs."""
    resolved = safe_resolve_child(root, rel_path)
    if resolved is None or not resolved.is_dir():
        return False
    stack: list[tuple[Path, int]] = [(resolved, 0)]
    while stack:
        cur, depth = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    name = entry.name
                    name_low = name.lower()
                    if (
                        name_low in IGNORED_DIR_ENTRIES
                        or name.startswith("~$")
                        or name_low.startswith(".~lock.")
                        or name_low.startswith("readme")
                    ):
                        continue
                    epath = Path(entry.path)
                    if is_reparse_path(epath):
                        continue
                    try:
                        if entry.is_file(follow_symlinks=False):
                            if Path(name_low).suffix in WORKBOOK_EXTENSIONS and entry.stat(follow_symlinks=False).st_size > 0:
                                return True
                        elif depth < 2 and entry.is_dir(follow_symlinks=False):
                            stack.append((epath, depth + 1))
                    except OSError:
                        continue
        except OSError:
            continue
    return False


def read_json_safe(
    root: Path,
    root_kind: str,
    rel_path: str,
    warnings: list[str],
) -> tuple[bool, dict[str, Any] | None, bool]:
    """Return (exists, parsed_dict, malformed) while rejecting duplicate keys, NaN/Infinity, and deep nesting."""
    resolved = safe_resolve_child(root, rel_path)
    if resolved is None or not resolved.is_file():
        return False, None, False
    try:
        raw = resolved.read_text(encoding="utf-8")
        obj = json.loads(
            raw,
            object_pairs_hook=_no_duplicate_object_pairs,
            parse_constant=_reject_nonstandard_json,
        )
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
    expected_report_types: set[str] | None = None,
    advisory_warnings: list[str] | None = None,
) -> dict[str, Any]:
    """Validate report_type, status, errors, target.title, and proof failures before trusting as evidence."""
    exists, obj, bad = read_json_safe(root, root_kind, rel_path, warnings)
    if not exists:
        return {"exists": False, "valid": False, "needs_review": False, "obj": None}
    if bad or obj is None:
        return {"exists": True, "valid": False, "needs_review": True, "obj": None}

    needs_review = False
    if expected_report_types is not None:
        rep_type = obj.get("report_type")
        if not isinstance(rep_type, str) or rep_type not in expected_report_types:
            warnings.append(f"report_type_mismatch:{root_kind}:{rel_path}")
            needs_review = True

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

    if "target" in obj and obj.get("target") is not None:
        target_obj = obj.get("target")
        if not isinstance(target_obj, dict):
            warnings.append(f"report_target_invalid:{root_kind}:{rel_path}")
            needs_review = True
        else:
            if "title" in target_obj and target_obj.get("title") is not None:
                rep_title = target_obj.get("title")
                if not isinstance(rep_title, str):
                    warnings.append(f"report_title_mismatch:{root_kind}:{rel_path}")
                    needs_review = True
                elif rep_title == "":
                    if advisory_warnings is not None:
                        advisory_warnings.append(f"report_title_missing:{root_kind}:{rel_path}")
                elif rep_title != expected_title:
                    warnings.append(f"report_title_mismatch:{root_kind}:{rel_path}")
                    needs_review = True
            elif advisory_warnings is not None:
                advisory_warnings.append(f"report_title_missing:{root_kind}:{rel_path}")
    elif advisory_warnings is not None:
        advisory_warnings.append(f"report_title_missing:{root_kind}:{rel_path}")

    if "proof_layers" in obj:
        proofs = obj.get("proof_layers")
        if not isinstance(proofs, dict):
            warnings.append(f"report_proof_invalid:{root_kind}:{rel_path}:proof_layers")
            needs_review = True
        else:
            for layer_name in ("extraction", "build_apply", "package_release", "runtime_memory", "runtime_visible"):
                if layer_name not in proofs:
                    continue
                lval = proofs.get(layer_name)
                if not isinstance(lval, str) or lval not in ALLOWED_PROOF_STATUS:
                    warnings.append(f"report_proof_invalid:{root_kind}:{rel_path}:{layer_name}")
                    needs_review = True
                elif layer_name != "runtime_visible" and lval in ("failed", "blocked"):
                    warnings.append(f"report_proof_failed:{root_kind}:{rel_path}:{layer_name}")
                    needs_review = True

    return {"exists": True, "valid": not needs_review, "needs_review": needs_review, "obj": obj}


def _report_proof_layer(res: dict[str, Any], layer: str) -> str | None:
    if not isinstance(res["obj"], dict):
        return None
    proofs = res["obj"].get("proof_layers")
    if not isinstance(proofs, dict):
        return None
    val = proofs.get(layer)
    return val if isinstance(val, str) else None


def _report_target_matches(res: dict[str, Any], expected_title: str) -> bool:
    if not isinstance(res["obj"], dict):
        return False
    target_obj = res["obj"].get("target")
    return isinstance(target_obj, dict) and target_obj.get("title") == expected_title


def _report_proof_success(res: dict[str, Any], layer: str, expected_title: str) -> bool:
    if not res["valid"] or not _report_target_matches(res, expected_title):
        return False
    return _report_proof_layer(res, layer) == "success"


def _is_valid_sha256(val: Any) -> bool:
    return isinstance(val, str) and SHA256_RE.fullmatch(val) is not None


def _is_safe_posix_rel_path(val: Any) -> bool:
    if not isinstance(val, str) or not val or val != val.strip():
        return False
    if val.startswith("/") or "\\" in val or ":" in val or _is_placeholder(val):
        return False
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in val):
        return False
    parts = val.split("/")
    return not any(p in ("", ".", "..") or not p.strip() or _is_placeholder(p) for p in parts)


def _is_valid_sealed_file_entry(item: Any) -> bool:
    if not isinstance(item, dict):
        return False
    rk = item.get("root_kind")
    return (
        isinstance(rk, str)
        and rk in ALLOWED_ROOT_KINDS
        and _is_safe_posix_rel_path(item.get("rel_path"))
        and _is_valid_sha256(item.get("sha256"))
    )


def _evaluate_source_lock(
    dev_root: Path,
    rel_path: str,
    warnings: list[str],
    advisory_warnings: list[str],
) -> dict[str, Any]:
    """Validate source_lock schema strictly while allowing empty entries as in_progress."""
    base = evaluate_struct_json(dev_root, "dev", rel_path, warnings)
    if not base["exists"]:
        return {"exists": False, "valid": False, "empty": False, "unverified": False, "needs_review": False}
    if base["needs_review"] or not isinstance(base["obj"], dict):
        return {"exists": True, "valid": False, "empty": False, "unverified": False, "needs_review": True}
    entries = base["obj"].get("entries")
    if not isinstance(entries, list):
        warnings.append(f"invalid_source_lock:dev:{rel_path}")
        return {"exists": True, "valid": False, "empty": False, "unverified": False, "needs_review": True}
    if len(entries) == 0:
        return {"exists": True, "valid": False, "empty": True, "unverified": False, "needs_review": False}
    seen_keys: set[tuple[str, str]] = set()
    has_unverified = False
    for item in entries:
        if not isinstance(item, dict):
            warnings.append(f"invalid_source_lock:dev:{rel_path}")
            return {"exists": True, "valid": False, "empty": False, "unverified": False, "needs_review": True}
        rk = item.get("root_kind")
        rp = item.get("rel_path")
        sh = item.get("sha256")
        sz = item.get("size")
        bl = item.get("baseline")
        if (
            not isinstance(rk, str)
            or rk not in ALLOWED_ROOT_KINDS
            or not _is_safe_posix_rel_path(rp)
            or not _is_valid_sha256(sh)
            or not isinstance(sz, int)
            or isinstance(sz, bool)
            or sz < 0
            or not isinstance(bl, str)
            or not bl.strip()
        ):
            warnings.append(f"invalid_source_lock:dev:{rel_path}")
            return {"exists": True, "valid": False, "empty": False, "unverified": False, "needs_review": True}
        key = (rk, rp)
        if key in seen_keys:
            warnings.append(f"invalid_source_lock:dev:{rel_path}")
            return {"exists": True, "valid": False, "empty": False, "unverified": False, "needs_review": True}
        seen_keys.add(key)
        if bl.strip().lower() == "unverified":
            has_unverified = True
    if has_unverified and "source_lock_baseline_unverified" not in advisory_warnings:
        advisory_warnings.append("source_lock_baseline_unverified")
    return {"exists": True, "valid": True, "empty": False, "unverified": has_unverified, "needs_review": False}


def _validate_budget_evidence_ref(
    rk: str,
    rp: str,
    dev_root: Path,
    artifact_root: Path,
    game_root: Path | None,
    expected_title: str,
) -> bool:
    """Validate a declarative root_kind + POSIX rel_path budget evidence reference."""
    if rk not in ("dev", "artifact", "game"):
        return False
    rp_clean = rp.strip()
    if not rp_clean or rp_clean.lower() in PLACEHOLDER_EVIDENCE_TOKENS or not _is_safe_posix_rel_path(rp_clean):
        return False
    if any(p.strip().lower() in PLACEHOLDER_EVIDENCE_TOKENS for p in rp_clean.split("/")):
        return False
    root = dev_root if rk == "dev" else (artifact_root if rk == "artifact" else game_root)
    if root is None:
        return False
    target = safe_resolve_child(root, rp_clean)
    if target is None:
        return False
    try:
        if not target.is_file() or target.stat().st_size <= 0:
            return False
    except OSError:
        return False
    if rp_clean.lower().endswith(".json"):
        try:
            raw = target.read_text(encoding="utf-8")
            obj = json.loads(
                raw,
                object_pairs_hook=_no_duplicate_object_pairs,
                parse_constant=_reject_nonstandard_json,
            )
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError):
            return False
        if not isinstance(obj, dict) or not obj:
            return False
        errs = obj.get("errors")
        if (isinstance(errs, list) and len(errs) > 0) or (errs is not None and not isinstance(errs, list)):
            return False
        status = obj.get("status")
        if status is not None and (
            not isinstance(status, str)
            or status.lower() in ("failed", "blocked", "uncertain", "error", "aborted", "rejected", "skipped")
        ):
            return False
        target_obj = obj.get("target")
        if "target" in obj and target_obj is not None:
            if not isinstance(target_obj, dict):
                return False
            if "title" in target_obj and target_obj.get("title") is not None and target_obj.get("title") != expected_title:
                return False
        if "title_id" in obj and obj.get("title_id") is not None and obj.get("title_id") != expected_title:
            return False
        pl = obj.get("proof_layers")
        if isinstance(pl, dict) and "runtime_memory" in pl and pl.get("runtime_memory") != "success":
            return False
    return True


def _is_valid_runtime_budget_evidence(
    val: Any,
    dev_root: Path,
    artifact_root: Path,
    game_root: Path | None,
    expected_title: str,
) -> bool:
    """Accept only valid root-relative path strings, structured root_kind/rel_path dicts, or lists thereof."""
    if isinstance(val, str):
        s = val.strip()
        if not s or ":" not in s:
            return False
        prefix, rest = s.split(":", 1)
        return _validate_budget_evidence_ref(prefix.strip(), rest, dev_root, artifact_root, game_root, expected_title)
    if isinstance(val, dict):
        if not val:
            return False
        if "root_kind" in val:
            rk = val.get("root_kind")
            rp = val.get("rel_path")
            if not isinstance(rk, str) or not isinstance(rp, str):
                return False
            return _validate_budget_evidence_ref(rk.strip(), rp, dev_root, artifact_root, game_root, expected_title)
        for k in ("rel_path", "report", "path"):
            v = val.get(k)
            if isinstance(v, str) and ":" in v:
                prefix, rest = v.strip().split(":", 1)
                if _validate_budget_evidence_ref(prefix.strip(), rest, dev_root, artifact_root, game_root, expected_title):
                    return True
        return False
    if isinstance(val, list):
        return any(
            _is_valid_runtime_budget_evidence(item, dev_root, artifact_root, game_root, expected_title)
            for item in val
        )
    return False


def _is_placeholder(cell: str) -> bool:
    cleaned = cell.strip("*_` ")
    return len(cleaned) >= 2 and cleaned.startswith("<") and cleaned.endswith(">")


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


def _extract_phase_key(cell: str) -> tuple[int, str] | None:
    match = PHASE_NUM_RE.match(cell.strip("*_` "))
    if not match:
        return None
    return int(match.group(1)), (match.group(2) or "").lower()


def _extract_phase_num(cell: str) -> int | None:
    key = _extract_phase_key(cell)
    return key[0] if key is not None else None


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
) -> tuple[list[str], list[str], list[int], list[str], list[dict[str, Any]], bool, dict[str, Any]]:
    """Parse guide_state markdown safely with matching fence markers, Current Position, and last-row-wins IDs."""
    empty_saved: dict[str, Any] = {
        "active_track": None,
        "translation_budget_mode": None,
        "current_phase": None,
    }
    resolved = safe_resolve_child(dev_root, rel_path)
    if resolved is None or not resolved.is_file():
        return [], [], [], [], [], False, empty_saved
    try:
        text = resolved.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        warnings.append(f"malformed_guide_state:dev:{rel_path}")
        return [], [], [], [], [], True, empty_saved

    decisions_by_id: dict[str, str] = {}
    decision_order: list[str] = []
    hypotheses_by_id: dict[str, dict[str, Any]] = {}
    hypothesis_order: list[str] = []
    open_frontier_ids: list[str] = []
    phase_rows: dict[tuple[int, str], str] = {}
    saved_state = dict(empty_saved)
    guide_state_bad = False

    section = ""
    recognized_sections = 0
    header_cols = 0
    fence_char = ""
    fence_len = 0

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if fence_char:
            if line.startswith(fence_char * fence_len) and set(line.rstrip()) == {fence_char}:
                fence_char = ""
                fence_len = 0
            continue
        if line.startswith("```") or line.startswith("~~~"):
            ch = line[0]
            count = len(line) - len(line.lstrip(ch))
            if count >= 3:
                fence_char = ch
                fence_len = count
                continue
        if line.startswith("## "):
            header = line[3:].strip().lower()
            header_cols = 0
            if header.startswith("current position"):
                section = "current_position"
                recognized_sections += 1
            elif header.startswith("phase progress"):
                section = "phase_progress"
                recognized_sections += 1
            elif header.startswith("decision log"):
                section = "decision_log"
                recognized_sections += 1
            elif header.startswith(("hypotheses", "user claims")):
                section = "hypotheses"
                recognized_sections += 1
            elif header.startswith("open frontier"):
                section = "open_frontier"
                recognized_sections += 1
            else:
                section = ""
            continue
        if section == "current_position" and (line.startswith("- ") or line.startswith("* ")):
            kv = KV_BULLET_RE.match(line)
            if not kv:
                continue
            key = kv.group(1).strip().lower()
            raw_val = kv.group(2).strip().split(" (", 1)[0].strip("` ")
            if _is_placeholder(raw_val) or not raw_val:
                continue
            if key == "active_track":
                if raw_val in ALLOWED_ACTIVE_TRACKS:
                    saved_state["active_track"] = raw_val
                else:
                    warnings.append(f"malformed_guide_state:current_position:active_track:{line_no}")
                    guide_state_bad = True
            elif key == "translation_budget_mode":
                if raw_val in ALLOWED_BUDGET_MODES:
                    saved_state["translation_budget_mode"] = raw_val
                else:
                    warnings.append(f"malformed_guide_state:current_position:translation_budget_mode:{line_no}")
                    guide_state_bad = True
            elif key == "current_phase":
                pnum = _extract_phase_num(raw_val)
                if pnum is not None:
                    saved_state["current_phase"] = pnum
                else:
                    warnings.append(f"malformed_guide_state:current_position:current_phase:{line_no}")
                    guide_state_bad = True
        elif section == "phase_progress" and line.startswith("|"):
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
            pkey = _extract_phase_key(cells[0])
            if pkey is None:
                warnings.append(f"guide_state_row_unparsed:phase_progress:{line_no}")
                continue
            if pkey in phase_rows:
                warnings.append(f"duplicate_phase_in_guide_state:phase_{pkey[0]}{pkey[1]}")
            phase_rows[pkey] = _clean_status_token(cells[3])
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
            checkbox = qmatch.group(1)
            if checkbox and checkbox[1].lower() == "x":
                continue
            qid = qmatch.group(2)
            body = qmatch.group(3).strip()
            # Ignore untouched template bullet whose leading description is a placeholder.
            if _is_placeholder(body.split("(", 1)[0].strip()):
                continue
            if decisions_by_id.get(qid) == "confirmed":
                continue
            if qid not in open_frontier_ids:
                open_frontier_ids.append(qid)

    if text.strip() and recognized_sections == 0:
        warnings.append(f"malformed_guide_state:dev:{rel_path}")
        guide_state_bad = True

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

    # Skip Phase 3 with sub-rows only when both 3A and 3B are present and skipped (and any plain 3 row is skipped).
    requested_skipped_phases: list[int] = []
    for pnum in range(1, 9):
        plain_status = phase_rows.get((pnum, ""))
        sub_map = {sub: st for (pn, sub), st in phase_rows.items() if pn == pnum and sub != ""}
        if sub_map:
            if (
                pnum == 3
                and sub_map.get("a") == "skipped"
                and sub_map.get("b") == "skipped"
                and (plain_status is None or plain_status == "skipped")
            ):
                requested_skipped_phases.append(pnum)
        elif plain_status == "skipped":
            requested_skipped_phases.append(pnum)
    return (
        recorded_decisions,
        open_decisions,
        requested_skipped_phases,
        unverified_hypotheses,
        priority_user_hypotheses,
        guide_state_bad,
        saved_state,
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

    sl_res = _evaluate_source_lock(dev_root, source_lock_rel, warnings, advisory_warnings)
    if sl_res["valid"] or sl_res["empty"]:
        p1_present.append(f"dev:{source_lock_rel}")
    else:
        p1_missing.append(f"dev:{source_lock_rel}")

    rd_res = evaluate_result_report(
        eff_artifact,
        "artifact",
        readiness_rel,
        title,
        warnings,
        expected_report_types=EXPECTED_REPORT_TYPES["readiness"],
        advisory_warnings=advisory_warnings,
    )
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
        saved_state,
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

    scan_res = evaluate_result_report(
        eff_artifact,
        "artifact",
        scan_rel,
        title,
        warnings,
        expected_report_types=EXPECTED_REPORT_TYPES["engine_structure_scan"],
        advisory_warnings=advisory_warnings,
    )
    scan_summary: dict[str, Any] = {
        "present": scan_res["exists"] and scan_res["obj"] is not None,
        "status": None,
        "coverage_complete": None,
        "signature_peek_complete": None,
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
        cov_sig_peek = cov.get("signature_peek_complete")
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

        for req_name, req_val in (
            ("engine_class", safe_engine),
            ("confidence", safe_conf),
            ("recommended_next_step", safe_next),
        ):
            if scan_res["valid"] and req_val is None:
                warnings.append(f"missing_scan_enum:{req_name}")
                scan_incomplete = True

        scan_summary.update(
            {
                "status": safe_status,
                "coverage_complete": cov_complete if isinstance(cov_complete, bool) else None,
                "signature_peek_complete": cov_sig_peek if isinstance(cov_sig_peek, bool) else None,
                "engine_class": safe_engine,
                "confidence": safe_conf,
                "recommended_next_step": safe_next,
                "oss_unpack_candidate_count": oss_count,
                "protector_signal_count": prot_count,
            }
        )
        if not cov_is_true or safe_status != "success" or scan_res["needs_review"] or scan_enum_bad:
            scan_incomplete = True
        scan_counts = scan_obj.get("counts")
        if isinstance(scan_counts, dict):
            fs_val = scan_counts.get("files_scanned")
            if isinstance(fs_val, (int, float)) and not isinstance(fs_val, bool) and fs_val == 0 and (cov_is_true or safe_status == "success"):
                warnings.append("scan_files_scanned_zero")
                scan_incomplete = True
        if scan_incomplete and "incomplete_scan_report" not in warnings:
            warnings.append("incomplete_scan_report")
        if prot_count > 0:
            has_protector = True
            advisory_warnings.append("protector_signals_present")
    else:
        p2_missing.append(f"artifact:{scan_rel}")

    prof_res = evaluate_struct_json(dev_root, "dev", profile_json_rel, warnings)
    prof_obj: dict[str, Any] = prof_res["obj"] if isinstance(prof_res["obj"], dict) else {}
    prof_title_matches = False
    if prof_res["valid"]:
        has_prof_identity = any(
            isinstance(prof_obj.get(k), str) and bool(prof_obj.get(k).strip())
            for k in ("engine_class", "title_id", "title")
        )
        if not has_prof_identity:
            warnings.append(f"incomplete_profile_json:dev:{profile_json_rel}")
            prof_res["valid"] = False
            prof_res["needs_review"] = True
        else:
            for tk in ("title_id", "title"):
                if tk in prof_obj and prof_obj.get(tk) is not None:
                    tv = prof_obj.get(tk)
                    if not isinstance(tv, str) or not tv.strip() or tv != title:
                        warnings.append(f"profile_title_mismatch:dev:{profile_json_rel}")
                        prof_res["valid"] = False
                        prof_res["needs_review"] = True
                        break
            if prof_res["valid"]:
                prof_title_matches = prof_obj.get("title_id") == title
    if prof_res["valid"]:
        p2_present.append(f"dev:{profile_json_rel}")
    else:
        p2_missing.append(f"dev:{profile_json_rel}")

    if rel_exists_file(dev_root, profile_md_rel):
        p2_present.append(f"dev:{profile_md_rel}")
    else:
        p2_missing.append(f"dev:{profile_md_rel}")

    prof_engine = prof_obj.get("engine_class") if prof_res["valid"] else None
    oss_step = scan_summary["recommended_next_step"] in (
        "oss_first_unpack_known_engine",
        "oss_first_unpack_known_format_then_ghidra",
    )
    requires_oss_matrix = oss_step or prof_engine == "known_engine"
    need_oss_docs = (not scan_summary["present"]) or requires_oss_matrix
    if rel_exists_file(eff_artifact, matrix_rel):
        p2_present.append(f"artifact:{matrix_rel}")
    elif need_oss_docs:
        p2_missing.append(f"artifact:{matrix_rel}")

    if rel_exists_file(eff_artifact, research_rel):
        p2_present.append(f"artifact:{research_rel}")
    elif need_oss_docs:
        p2_missing.append(f"artifact:{research_rel}")

    rescan_resolved = (
        prof_res["valid"]
        and (
            prof_obj.get("narrow_rescan_completed") is True
            or (isinstance(prof_engine, str) and prof_engine in ("known_engine", "custom_engine"))
        )
    )
    needs_narrow_rescan = (
        scan_summary["recommended_next_step"] == "narrow_rescan_once_then_static_first"
        and not rescan_resolved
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
        and not needs_narrow_rescan
        and (not requires_oss_matrix or f"artifact:{matrix_rel}" in p2_present)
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
        eff_artifact,
        "artifact",
        f"reports/{title}_container_contract_report.json",
        title,
        warnings,
        expected_report_types=EXPECTED_REPORT_TYPES["container_contract"],
        advisory_warnings=advisory_warnings,
    )
    rc_res = evaluate_result_report(
        eff_artifact,
        "artifact",
        f"reports/{title}_repack_contract_report.json",
        title,
        warnings,
        expected_report_types=EXPECTED_REPORT_TYPES["repack_contract"],
        advisory_warnings=advisory_warnings,
    )
    fg_res = evaluate_result_report(
        eff_artifact,
        "artifact",
        f"reports/{title}_font_glyph_scope.json",
        title,
        warnings,
        expected_report_types=EXPECTED_REPORT_TYPES["font_glyph_scope"],
        advisory_warnings=advisory_warnings,
    )
    tt_res = evaluate_result_report(
        eff_artifact,
        "artifact",
        f"reports/{title}_text_output_trace_report.json",
        title,
        warnings,
        expected_report_types=EXPECTED_REPORT_TYPES["text_output_trace"],
        advisory_warnings=advisory_warnings,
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
    cc_ext_layer = _report_proof_layer(cc_res, "extraction")
    static_extraction_ready = cc_res["valid"] and cc_ext_layer in (None, "success", "pending")
    p3_done_proof = _report_proof_success(cc_res, "extraction", title) and _report_proof_success(
        rc_res, "extraction", title
    )
    p3_notes: list[str] = []
    if p3_needs_review:
        p3_status = "needs_review"
    elif cc_res["valid"] and rc_res["valid"] and p3_done_proof:
        p3_status = "done"
    elif p3_present:
        p3_status = "in_progress"
        if cc_res["valid"] and rc_res["valid"] and not p3_done_proof:
            p3_notes.append("extraction_proof_pending")
    else:
        p3_status = "pending"

    # Phase 4: Canon, workbook creation & CLI scaffold (Track B entry)
    p4_present: list[str] = []
    p4_missing: list[str] = []
    if rel_exists_file(dev_root, "tooling/localization/term_priority_policy.md"):
        p4_present.append("dev:tooling/localization/term_priority_policy.md")
    else:
        p4_missing.append("dev:tooling/localization/term_priority_policy.md")

    has_workbooks = rel_dir_has_workbooks(dev_root, "tooling/localization/workbooks")
    if has_workbooks:
        p4_present.append("dev:tooling/localization/workbooks/")
    else:
        p4_missing.append("dev:tooling/localization/workbooks/")

    ws_res = evaluate_result_report(
        eff_artifact,
        "artifact",
        f"reports/{title}_workbook_shape_report.json",
        title,
        warnings,
        expected_report_types=EXPECTED_REPORT_TYPES["workbook_shape"],
        advisory_warnings=advisory_warnings,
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

    p4_cli_only = (
        "dev:tooling/localization/term_priority_policy.md" in p4_present
        and has_workbooks
        and ws_res["valid"]
        and not (sm_res["valid"] and bool(cli_files))
    )

    # Phase 5: Translation fill, polish, human review & promotion (Track B)
    p5_present: list[str] = []
    p5_missing: list[str] = []
    p5_notes: list[str] = []
    if has_workbooks:
        p5_present.append("dev:tooling/localization/workbooks/")
    else:
        p5_missing.append("dev:tooling/localization/workbooks/")

    gr_res = evaluate_struct_json(dev_root, "dev", "tooling/localization/registry/glyph_registry.json", warnings)
    if gr_res["valid"]:
        p5_present.append("dev:tooling/localization/registry/glyph_registry.json")
    requires_glyph_reg = prof_res["valid"] and prof_obj.get("requires_glyph_registry") is True
    missing_required_glyph = requires_glyph_reg and not gr_res["valid"]
    if missing_required_glyph:
        advisory_warnings.append("glyph_registry_seed_required")
        p3_notes.append("glyph_registry_seed_required")
        p5_notes.append("glyph_registry_seed_required")

    pf_res = evaluate_result_report(
        eff_artifact,
        "artifact",
        f"reports/{title}_preflight_report.json",
        title,
        warnings,
        expected_report_types=EXPECTED_REPORT_TYPES["preflight"],
        advisory_warnings=advisory_warnings,
    )
    pf_obj: dict[str, Any] = pf_res["obj"] if isinstance(pf_res["obj"], dict) else {}
    if pf_res["valid"]:
        p5_present.append(f"artifact:reports/{title}_preflight_report.json")
    else:
        p5_missing.append(f"artifact:reports/{title}_preflight_report.json")

    pp_exists = False
    pp_bad = False
    pp_valid = False
    pp_obj: dict[str, Any] = {}
    for pp_rel in ("prepared-promotion-plan.json", "reports/prepared-promotion-plan.json"):
        pp_cand = evaluate_struct_json(eff_artifact, "artifact", pp_rel, warnings)
        if pp_cand["exists"]:
            pp_exists = True
            pp_bad = pp_bad or pp_cand["needs_review"]
            if pp_cand["valid"]:
                cand_obj = pp_cand["obj"] if isinstance(pp_cand["obj"], dict) else {}
                pp_obj = cand_obj
                pp_target = cand_obj.get("target")
                if "target" in cand_obj and cand_obj.get("target") is not None:
                    if not isinstance(pp_target, dict) or (
                        "title" in pp_target
                        and pp_target.get("title") is not None
                        and (not isinstance(pp_target.get("title"), str) or pp_target.get("title") != title)
                    ):
                        warnings.append(f"report_title_mismatch:artifact:{pp_rel}")
                        pp_bad = True
                if "title_id" in cand_obj and cand_obj.get("title_id") is not None:
                    if not isinstance(cand_obj.get("title_id"), str) or cand_obj.get("title_id") != title:
                        warnings.append(f"report_title_mismatch:artifact:{pp_rel}")
                        pp_bad = True
                cand_errors = cand_obj.get("errors")
                if (isinstance(cand_errors, list) and len(cand_errors) > 0) or (
                    cand_errors is not None and not isinstance(cand_errors, list)
                ):
                    warnings.append(f"report_has_errors:artifact:{pp_rel}")
                    pp_bad = True
                cand_status = cand_obj.get("status")
                if cand_status is not None:
                    if not isinstance(cand_status, str):
                        warnings.append(f"report_not_success:artifact:{pp_rel}:invalid")
                        pp_bad = True
                    elif cand_status.lower() in (
                        "failed",
                        "blocked",
                        "aborted",
                        "error",
                        "rejected",
                        "rolled_back",
                    ):
                        warnings.append(f"report_not_success:artifact:{pp_rel}:{cand_status.lower()}")
                        pp_bad = True
                has_seal_evidence = False
                for hash_key in ("sha256", "plan_sha256"):
                    if hash_key in cand_obj:
                        hval = cand_obj.get(hash_key)
                        if hval is None or hval == "":
                            continue
                        if not _is_valid_sha256(hval):
                            warnings.append(f"invalid_promotion_seal:artifact:{pp_rel}:{hash_key}")
                            pp_bad = True
                        else:
                            has_seal_evidence = True
                for list_key in ("entries", "files", "inputs", "outputs"):
                    if list_key in cand_obj:
                        lval = cand_obj.get(list_key)
                        if lval is None:
                            continue
                        if not isinstance(lval, list):
                            warnings.append(f"invalid_promotion_seal:artifact:{pp_rel}:{list_key}")
                            pp_bad = True
                        elif len(lval) > 0:
                            if not all(_is_valid_sealed_file_entry(item) for item in lval):
                                warnings.append(f"invalid_promotion_seal:artifact:{pp_rel}:{list_key}")
                                pp_bad = True
                            else:
                                has_seal_evidence = True
                if not pp_bad:
                    pp_valid = True
                    p5_present.append(f"artifact:{pp_rel}")
            break
    if not pp_exists:
        p5_missing.append("artifact:prepared-promotion-plan.json")
        has_seal_evidence = False

    pp_status = pp_obj.get("status").lower() if isinstance(pp_obj.get("status"), str) else None
    pp_status_allowed = pp_status is None or pp_status in ALLOWED_PROMOTION_PLAN_STATUS
    pp_title_matches = isinstance(pp_obj.get("target"), dict) and pp_obj["target"].get("title") == title
    if not pp_valid:
        has_seal_evidence = False
    plan_valid = pp_valid and not pp_bad and pp_title_matches and pp_status_allowed and has_seal_evidence

    hr_present = "human_reviewed" in pp_obj
    hr_raw = pp_obj.get("human_reviewed")
    hr_valid = (not hr_present) or isinstance(hr_raw, bool)

    pr_present = "promoted" in pp_obj
    pr_raw = pp_obj.get("promoted")
    pr_valid = (not pr_present) or isinstance(pr_raw, bool)

    pf_counts = pf_obj.get("counts") if isinstance(pf_obj.get("counts"), dict) else {}
    has_reviewed_key = "reviewed" in pf_counts
    reviewed_count = pf_counts.get("reviewed")
    reviewed_is_int = isinstance(reviewed_count, int) and not isinstance(reviewed_count, bool)
    reviewed_invalid = has_reviewed_key and (not reviewed_is_int or reviewed_count < 0)
    explicit_zero_reviewed = reviewed_is_int and reviewed_count == 0

    pf_title_ok = _report_target_matches(pf_res, title)
    human_review_verified = (
        hr_valid
        and hr_raw is True
        and not reviewed_invalid
        and not explicit_zero_reviewed
    )
    promotion_completed = (
        pr_valid
        and pp_status_allowed
        and pr_raw is not False
        and (pr_raw is True or pp_status == "promoted")
    )
    promotion_verified = plan_valid and pf_title_ok and human_review_verified and promotion_completed

    common_blocked = p1_status == "needs_review"
    if gr_res["needs_review"] or pf_res["needs_review"] or pp_bad:
        p5_status = "needs_review"
    elif (
        not overlap
        and not artifact_overlap
        and not common_blocked
        and p1_status == "done"
        and p4_status == "done"
        and has_workbooks
        and pf_res["valid"]
        and promotion_verified
        and not missing_required_glyph
        and (not gr_res["exists"] or gr_res["valid"])
    ):
        p5_status = "done"
    elif p5_present:
        p5_status = "in_progress"
        if pf_res["valid"] and not promotion_verified:
            p5_notes.append("human_review_or_promotion_unproven")
    else:
        p5_status = "pending"

    # Phase 6: In-game apply & sealed build including font, launcher, and optional hook (Convergence)
    p6_present: list[str] = []
    p6_missing: list[str] = []
    p6_notes: list[str] = []
    has_launchers = rel_dir_has_real_files(dev_root, "tooling/launchers", ignore_readme=True)
    if has_launchers:
        p6_present.append("dev:tooling/launchers/")
    else:
        p6_missing.append("dev:tooling/launchers/")

    if rel_dir_nonempty(dev_root, "tooling/runtime"):
        p6_present.append("dev:tooling/runtime/")

    fc_res = evaluate_result_report(
        eff_artifact,
        "artifact",
        f"reports/{title}_font_coverage_report.json",
        title,
        warnings,
        expected_report_types=EXPECTED_REPORT_TYPES["font_coverage"],
        advisory_warnings=advisory_warnings,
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
        eff_artifact,
        "artifact",
        f"reports/{title}_deployment_verification_report.json",
        title,
        warnings,
        expected_report_types=EXPECTED_REPORT_TYPES["deployment_verification"],
        advisory_warnings=advisory_warnings,
    )
    if dv_res["valid"]:
        p6_present.append(f"artifact:reports/{title}_deployment_verification_report.json")
    else:
        p6_missing.append(f"artifact:reports/{title}_deployment_verification_report.json")

    # Phase 7: Stabilization, 8-axis regression & single-variable repair QA
    p7_present: list[str] = []
    p7_missing: list[str] = []
    p7_notes: list[str] = []
    rm_res = evaluate_result_report(
        eff_artifact,
        "artifact",
        f"reports/{title}_regression_matrix.json",
        title,
        warnings,
        expected_report_types=EXPECTED_REPORT_TYPES["regression_matrix"],
        advisory_warnings=advisory_warnings,
    )
    if rm_res["valid"]:
        p7_present.append(f"artifact:reports/{title}_regression_matrix.json")
    else:
        p7_missing.append(f"artifact:reports/{title}_regression_matrix.json")

    # Phase 8: Release, L4 proof & handoff
    p8_present: list[str] = []
    p8_missing: list[str] = []
    p8_notes: list[str] = []
    has_release_plans = rel_dir_has_real_files(eff_artifact, "release_plans", ignore_readme=True)
    if has_release_plans:
        p8_present.append("artifact:release_plans/")
    else:
        p8_missing.append("artifact:release_plans/")

    has_release_candidates = rel_dir_has_real_files(eff_artifact, "release_candidates", ignore_readme=True)
    if has_release_candidates:
        p8_present.append("artifact:release_candidates/")
    else:
        p8_missing.append("artifact:release_candidates/")

    rp_res = evaluate_result_report(
        eff_artifact,
        "artifact",
        f"reports/{title}_release_package_report.json",
        title,
        warnings,
        expected_report_types=EXPECTED_REPORT_TYPES["release_package"],
        advisory_warnings=advisory_warnings,
    )
    if rp_res["valid"]:
        p8_present.append(f"artifact:reports/{title}_release_package_report.json")
    else:
        p8_missing.append(f"artifact:reports/{title}_release_package_report.json")

    # Proof layers require underlying reports to attest success with matching target.title.
    if scan_incomplete or scan_res["needs_review"] or cc_res["needs_review"] or rc_res["needs_review"]:
        extraction_layer = "uncertain"
    elif _report_proof_success(cc_res, "extraction", title) and _report_proof_success(rc_res, "extraction", title):
        extraction_layer = "success"
    else:
        extraction_layer = "pending"

    dv_proof_ok = _report_proof_success(dv_res, "build_apply", title)
    dv_proof_bad = dv_res["exists"] and _report_proof_layer(dv_res, "build_apply") in ("failed", "blocked", "uncertain")
    rm_proof_ok = _report_proof_success(rm_res, "build_apply", title)
    rm_proof_bad = rm_res["exists"] and _report_proof_layer(rm_res, "build_apply") in ("failed", "blocked", "uncertain")

    if bp_res["valid"] and sp_res["valid"] and dv_res["valid"] and dv_proof_ok and not dv_proof_bad and not rm_proof_bad:
        build_apply_layer = "success"
    else:
        build_apply_layer = "pending"

    if has_release_plans and has_release_candidates and _report_proof_success(rp_res, "package_release", title):
        package_release_layer = "success"
    else:
        package_release_layer = "pending"

    pre_convergence_done = not overlap and not artifact_overlap and not common_blocked and all(
        st == "done" for st in (p1_status, p3_status, p4_status, p5_status)
    )
    if fc_res["needs_review"] or bp_res["needs_review"] or sp_res["needs_review"] or dv_res["needs_review"]:
        p6_status = "needs_review"
    elif (
        pre_convergence_done
        and has_launchers
        and fc_res["valid"]
        and bp_res["valid"]
        and sp_res["valid"]
        and dv_res["valid"]
        and dv_proof_ok
        and not dv_proof_bad
    ):
        p6_status = "done"
    elif p6_present:
        p6_status = "in_progress"
        if not dv_proof_ok:
            p6_notes.append("build_apply_proof_pending")
    else:
        p6_status = "pending"

    if rm_res["needs_review"]:
        p7_status = "needs_review"
    elif p6_status == "done" and rm_res["valid"] and rm_proof_ok:
        p7_status = "done"
    elif rm_res["valid"]:
        p7_status = "in_progress"
        if not rm_proof_ok:
            p7_notes.append("regression_build_apply_proof_pending")
        elif p6_status != "done":
            p7_notes.append("phase_6_pending")
    else:
        p7_status = "pending"

    if rp_res["needs_review"]:
        p8_status = "needs_review"
    elif p7_status == "done" and has_release_plans and has_release_candidates and rp_res["valid"] and package_release_layer == "success":
        # Keep Phase 8 in_progress until same-run L4 visible proof is recorded outside this inspector.
        p8_status = "in_progress"
        p8_notes.append("package_release_verified_l4_pending")
    elif p8_present:
        p8_status = "in_progress"
        if package_release_layer != "success":
            p8_notes.append("package_release_proof_pending")
        elif p7_status != "done":
            p8_notes.append("phase_7_pending")
    else:
        p8_status = "pending"

    p1_notes: list[str] = []
    if overlap:
        p1_notes.append("in_place_game_root_overlap")
    if artifact_overlap:
        p1_notes.append("artifact_in_game_root")
    if guide_state_bad:
        p1_notes.append("malformed_guide_state")
    if sl_res["empty"]:
        p1_notes.append("source_lock_entries_empty")

    phase_states = [
        build_phase_entry(1, p1_status, p1_present, p1_missing, p1_notes),
        build_phase_entry(2, p2_status, p2_present, p2_missing, p2_notes),
        build_phase_entry(3, p3_status, p3_present, p3_missing, p3_notes),
        build_phase_entry(4, p4_status, p4_present, p4_missing),
        build_phase_entry(5, p5_status, p5_present, p5_missing, p5_notes),
        build_phase_entry(6, p6_status, p6_present, p6_missing, p6_notes),
        build_phase_entry(7, p7_status, p7_present, p7_missing, p7_notes),
        build_phase_entry(8, p8_status, p8_present, p8_missing, p8_notes),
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

    p5_prereq_skipped = (
        phase_states[4]["status"] == "in_progress"
        and promotion_verified
        and has_workbooks
        and pf_res["valid"]
        and not missing_required_glyph
        and not overlap
        and not artifact_overlap
        and not common_blocked
        and (phase_states[0]["status"] == "skipped" or phase_states[3]["status"] == "skipped")
        and phase_states[0]["status"] in ("done", "skipped")
        and phase_states[3]["status"] in ("done", "skipped")
    )
    if p5_prereq_skipped and "prerequisite_phase_unproven" not in phase_states[4]["notes"]:
        phase_states[4]["notes"].append("prerequisite_phase_unproven")

    # Surface unverified user hypotheses on their phase notes.
    for item in priority_user_hypotheses:
        phase_idx = item["phase"] - 1
        if 0 <= phase_idx < len(phase_states):
            phase_states[phase_idx]["notes"].append(f"verify_user_hypothesis_first:{item['id']}")

    uncertain_markers = (
        "malformed_report_json:",
        "malformed_guide_state:",
        "incomplete_scan_report",
        "malformed_scan_enum:",
        "missing_scan_enum:",
        "empty_json_artifact:",
        "incomplete_profile_json:",
        "profile_title_mismatch:",
        "report_type_mismatch:",
        "report_target_invalid:",
        "report_title_mismatch:",
        "report_proof_failed:",
        "report_proof_invalid:",
        "report_not_success:",
        "report_has_errors:",
        "scan_files_scanned_zero",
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

    # Derive two-track state, global blocking, and budget mode strictly from verified evidence.
    is_globally_blocked = overlap or artifact_overlap or status != "success"
    if is_globally_blocked:
        for idx in (5, 6, 7):
            if phase_states[idx]["status"] == "done":
                phase_states[idx]["status"] = "in_progress"
                if "global_blocker_active" not in phase_states[idx]["notes"]:
                    phase_states[idx]["notes"].append("global_blocker_active")
            elif idx == 7 and "package_release_verified_l4_pending" in phase_states[7]["notes"]:
                phase_states[7]["notes"] = [
                    n for n in phase_states[7]["notes"] if n != "package_release_verified_l4_pending"
                ]
                if "global_blocker_active" not in phase_states[7]["notes"]:
                    phase_states[7]["notes"].append("global_blocker_active")
    localization_ready = static_extraction_ready or has_workbooks
    loc_track_blocked = (
        is_globally_blocked
        or common_blocked
        or phase_states[3]["status"] == "needs_review"
        or phase_states[4]["status"] == "needs_review"
    )
    has_gs = "growth_supported" in prof_obj
    has_bv = "budget_verified" in prof_obj
    gs_raw = prof_obj.get("growth_supported")
    bv_raw = prof_obj.get("budget_verified")
    gs_valid = (not has_gs) or (isinstance(gs_raw, bool) and gs_raw is not False)
    bv_valid = (not has_bv) or (isinstance(bv_raw, bool) and bv_raw is not False)
    tt_layer = _report_proof_layer(tt_res, "runtime_memory")
    tt_blocks_budget = tt_res["exists"] and (
        tt_res["needs_review"]
        or not _report_target_matches(tt_res, title)
        or tt_layer != "success"
    )
    tt_ok = _report_proof_success(tt_res, "runtime_memory", title)
    rbe_ok = (not tt_res["exists"]) and _is_valid_runtime_budget_evidence(
        prof_obj.get("runtime_budget_evidence"), dev_root, eff_artifact, game_root, title
    )
    budget_verified_by_profile = (
        prof_res["valid"]
        and prof_title_matches
        and gs_valid
        and bv_valid
        and (gs_raw is True or bv_raw is True)
        and not tt_blocks_budget
        and (tt_ok or rbe_ok)
    )
    if is_globally_blocked or loc_track_blocked or not localization_ready:
        translation_budget_mode = "not_ready"
    elif phase_states[2]["status"] == "done" and budget_verified_by_profile:
        translation_budget_mode = "profile_verified_budget"
    else:
        translation_budget_mode = "original_span_no_grow"

    early_entry_allowed = localization_ready and not loc_track_blocked
    if (
        static_extraction_ready
        and phase_states[2]["status"] == "in_progress"
        and not is_globally_blocked
        and not common_blocked
    ):
        phase_states[2]["notes"].append("runtime_analysis_delegated_to_model_and_user")
        if early_entry_allowed:
            phase_states[2]["notes"].append("early_canon_workbook_and_no_grow_translation_available")
    parallel_tracks = (
        ["phase_4_early_canon_workbook", "phase_5_parallel_translation_no_grow"]
        if (early_entry_allowed and phase_states[2]["status"] != "done")
        else []
    )
    convergence_ready = (not is_globally_blocked) and (not common_blocked) and all(
        phase_states[i - 1]["status"] == "done" for i in (1, 3, 4, 5)
    )

    # Priority order for recommended_phase:
    # 1) path overlap -> 1, 2) earliest needs_review, 3) earliest incomplete/pending phase,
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

    if next_gate_override is None:
        if recommended_phase in (4, 5) and not localization_ready:
            next_gate_override = "input_acquisition_required"
        elif recommended_phase == 5 and p5_prereq_skipped:
            next_gate_override = "scope_reassessment_required"
        elif recommended_phase >= 6 and not convergence_ready:
            next_gate_override = "scope_reassessment_required"
        elif recommended_phase == 7 and phase_states[5]["status"] != "done":
            next_gate_override = "scope_reassessment_required"
        elif recommended_phase == 8 and (
            phase_states[5]["status"] != "done" or phase_states[6]["status"] != "done"
        ):
            next_gate_override = "scope_reassessment_required"

    recommended_skill = PHASE_SKILLS[recommended_phase]
    if next_gate_override in ("scope_reassessment_required", "input_acquisition_required"):
        recommended_skill = "jhf-kr-patch-guide"
    elif recommended_phase == 2:
        if not scan_summary["present"] or scan_incomplete or needs_narrow_rescan:
            recommended_skill = "game-engine-structure-scan"
        elif requires_oss_matrix and f"artifact:{matrix_rel}" not in p2_present:
            recommended_skill = "game-engine-deep-research"
        else:
            recommended_skill = "jhf-kr-patch-guide"
    elif recommended_phase == 4 and p4_cli_only:
        recommended_skill = "jhf-kr-patch"
    elif recommended_phase == 5 and missing_required_glyph:
        recommended_skill = "jhf-kr-patch-analyze"

    # Warn on divergence between saved guide_state declarations and verified disk state.
    saved_track = saved_state["active_track"]
    saved_budget = saved_state["translation_budget_mode"]
    if saved_budget == "profile_verified_budget" and translation_budget_mode != "profile_verified_budget":
        warnings.append("declared_budget_exceeds_verified")
    elif saved_budget == "original_span_no_grow" and translation_budget_mode == "not_ready":
        warnings.append("declared_budget_exceeds_verified")
    if saved_track in ("localize", "parallel") and not early_entry_allowed:
        warnings.append(f"declared_active_track_not_ready:{saved_track}")
    elif saved_track == "converged" and not convergence_ready:
        warnings.append("declared_active_track_not_ready:converged")

    # Derive recommended_action honoring confirmed user track choice after Phase 1 is ready.
    phase1_ready = phase_states[0]["status"] in ("done", "skipped")
    loc_open = [p for p in (4, 5) if phase_states[p - 1]["status"] not in ("done", "skipped")]
    ana_open = [p for p in (2, 3) if phase_states[p - 1]["status"] not in ("done", "skipped")]
    if overlap or artifact_overlap or review_phases or next_gate_override is not None or not phase1_ready:
        recommended_action = {
            "track": "common" if recommended_phase == 1 else ("analyze" if recommended_phase in (2, 3) else ("localize" if recommended_phase in (4, 5) else "convergence")),
            "phase": recommended_phase,
            "skill": recommended_skill,
            "reason": "hard_gate_or_review" if (overlap or artifact_overlap or review_phases) else (next_gate_override or "earliest_open_phase"),
        }
    elif saved_track == "localize" and early_entry_allowed and loc_open:
        loc_phase = loc_open[0]
        if loc_phase == 4 and p4_cli_only:
            loc_skill = "jhf-kr-patch"
        elif loc_phase == 5 and missing_required_glyph:
            loc_skill = "jhf-kr-patch-analyze"
        else:
            loc_skill = "jhf-kr-patch-localize"
        recommended_action = {
            "track": "localize",
            "phase": loc_phase,
            "skill": loc_skill,
            "reason": "confirmed_track_choice",
        }
    elif saved_track == "analyze" and ana_open:
        ana_phase = ana_open[0]
        ana_skill = (
            "game-engine-structure-scan"
            if (ana_phase == 2 and (not scan_summary["present"] or scan_incomplete or needs_narrow_rescan))
            else ("game-engine-deep-research" if (ana_phase == 2 and requires_oss_matrix and f"artifact:{matrix_rel}" not in p2_present) else "jhf-kr-patch-analyze")
        )
        recommended_action = {
            "track": "analyze",
            "phase": ana_phase,
            "skill": ana_skill,
            "reason": "confirmed_track_choice",
        }
    else:
        default_track = (
            "common"
            if recommended_phase == 1
            else ("analyze" if recommended_phase in (2, 3) else ("localize" if recommended_phase in (4, 5) else "convergence"))
        )
        recommended_action = {
            "track": default_track,
            "phase": recommended_phase,
            "skill": recommended_skill,
            "reason": "earliest_open_phase",
        }

    # Expose unverified user hypotheses through whichever active recommendation reaches farthest.
    hyp_horizon = max(recommended_phase, recommended_action["phase"])
    pending_priority_user_hypotheses = [
        item for item in priority_user_hypotheses if item["phase"] <= hyp_horizon
    ]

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

    # Unified track boundary: common [1], analyze [2, 3], localize [4, 5], convergence [6, 7, 8].
    tech_statuses = [phase_states[i - 1]["status"] for i in (2, 3)]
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
    elif early_entry_allowed:
        loc_track_status = "eligible"
    else:
        loc_track_status = "locked"

    tracks = {
        "tech_track": {
            "status": tech_track_status,
            "static_extraction_ready": static_extraction_ready,
            "runtime_analysis_delegated": (
                static_extraction_ready
                and phase_states[2]["status"] not in ("done", "needs_review", "skipped")
                and not is_globally_blocked
                and not common_blocked
            ),
            "recommended_skill": "jhf-kr-patch-analyze",
            "phases": [2, 3],
        },
        "localization_track": {
            "status": loc_track_status,
            "early_entry_allowed": early_entry_allowed,
            "budget_mode": translation_budget_mode,
            "recommended_skill": "jhf-kr-patch-localize",
            "phases": [4, 5],
        },
        "convergence": {
            "ready": convergence_ready,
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
        "saved_state": saved_state,
        "recommended_phase": recommended_phase,
        "recommended_stage_band": STAGE_BANDS[recommended_phase],
        "recommended_skill": recommended_skill,
        "recommended_references": PHASE_REFERENCES[recommended_phase],
        "recommended_action": recommended_action,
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


def _ok_report(
    title: str,
    layer: str | None = None,
    report_type: str | None = None,
    counts: dict[str, Any] | None = None,
) -> dict[str, Any]:
    proofs = {
        "extraction": "pending",
        "build_apply": "pending",
        "package_release": "pending",
        "runtime_memory": "pending",
        "runtime_visible": "pending",
    }
    if layer is not None:
        proofs[layer] = "success"
    rep: dict[str, Any] = {
        "status": "success",
        "errors": [],
        "target": {"title": title},
        "proof_layers": proofs,
    }
    if report_type is not None:
        rep["report_type"] = report_type
    if counts is not None:
        rep["counts"] = counts
    return rep


def _seed_phase1(dev: Path, art: Path, game: Path, title: str) -> None:
    _write_text(dev / "tooling/notes/session_boot.md", "# boot\n")
    _write_text(dev / f"tooling/notes/{title}_master_status.md", "# status\n")
    _write_text(dev / ".gitignore", "analysis_out/\n")
    _write_text(dev / ".jhf-kr-patch/config.json.example", "{}\n")
    _write_json(
        dev / f"tooling/config/{title}_source_lock.json",
        {
            "entries": [
                {
                    "root_kind": "game",
                    "rel_path": "Game.exe",
                    "sha256": "a" * 64,
                    "size": 1024,
                    "baseline": "verified",
                }
            ]
        },
    )
    _write_json(art / f"reports/{title}_readiness_report.json", _ok_report(title, report_type="readiness_report"))
    _write_json(game / "_originals/manifest.json", {"entries": []})


def _seed_phase2(dev: Path, art: Path, title: str, scan_data: dict[str, Any], with_matrix: bool = True) -> None:
    payload = dict(scan_data)
    payload.setdefault("report_type", "engine_structure_scan")
    _write_json(art / f"reports/{title}_engine_structure_scan.json", payload)
    _write_json(
        dev / f"tooling/notes/{title}_profile.json",
        {"title_id": title, "engine_class": payload.get("engine_class")},
    )
    if with_matrix:
        _write_text(art / f"reports/{title}_known_engine_tool_matrix.md", "# matrix\n")


def _seed_phase3(dev: Path, art: Path, title: str) -> None:
    _write_text(dev / f"tooling/notes/{title}_evidence_packet.md", "# packet\n")
    _write_json(
        art / f"reports/{title}_container_contract_report.json",
        _ok_report(title, "extraction", report_type="container_contract_report"),
    )
    _write_json(
        art / f"reports/{title}_repack_contract_report.json",
        _ok_report(title, "extraction", report_type="repack_contract_report"),
    )


def _seed_phase4(dev: Path, art: Path, title: str) -> None:
    _write_text(dev / "tooling/localization/term_priority_policy.md", "# policy\n")
    _write_text(dev / "tooling/localization/workbooks/main.xlsx", "stub\n")
    _write_json(
        art / f"reports/{title}_workbook_shape_report.json",
        _ok_report(title, report_type="workbook_shape_report"),
    )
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
        _write_json(hl_target, {"report_type": REPORT_TYPE, "target": {"title": title}, "old": True})
        try:
            os.link(hl_target, hl_anchor)
            hardlink_supported = True
        except OSError:
            hardlink_supported = False
        if hardlink_supported:
            write_report_atomic(hl_target, {"report_type": REPORT_TYPE, "target": {"title": title}, "new": True})
            _check(json.loads(hl_anchor.read_text(encoding="utf-8"))["old"] is True, "case 10 hardlink untouched")
            _check(json.loads(hl_target.read_text(encoding="utf-8"))["new"] is True, "case 10 target replaced")

        # 11. Valid full artifacts through Phase 8 never auto-prove Phase 8 done or runtime_visible
        _write_json(
            dev7 / f"tooling/notes/{title}_profile.json",
            {"title_id": title, "engine_class": "custom_engine", "growth_supported": True},
        )
        _write_json(
            art7 / f"reports/{title}_text_output_trace_report.json",
            _ok_report(title, "runtime_memory", report_type="text_output_trace_report"),
        )
        _write_text(dev7 / "tooling/localization/term_priority_policy.md", "# policy\n")
        _write_text(dev7 / "tooling/localization/workbooks/main.xlsx", "stub\n")
        _write_json(
            art7 / f"reports/{title}_workbook_shape_report.json",
            _ok_report(title, report_type="workbook_shape_report"),
        )
        _write_json(
            art7 / f"reports/{title}_preflight_report.json",
            _ok_report(title, report_type="preflight_report", counts={"reviewed": 1}),
        )
        _write_json(
            art7 / "prepared-promotion-plan.json",
            {"target": {"title": title}, "sha256": "a" * 64, "human_reviewed": True, "promoted": True},
        )
        _write_text(dev7 / "tooling/launchers/launcher.cs", "// stub\n")
        _write_json(
            art7 / f"reports/{title}_font_coverage_report.json",
            _ok_report(title, report_type="font_coverage_report"),
        )
        _write_json(art7 / "patch_build/build_plan.json", {"inputs": [{"root_kind": "dev", "rel_path": "a"}]})
        _write_json(art7 / "patch_build/source_provenance.json", {"head": "stub", "dirty": False})
        _write_json(
            art7 / f"reports/{title}_regression_matrix.json",
            _ok_report(title, "build_apply", report_type="regression_matrix_report"),
        )
        _write_json(
            art7 / f"reports/{title}_deployment_verification_report.json",
            _ok_report(title, "build_apply", report_type="deployment_verification_report"),
        )
        _write_text(art7 / "release_plans/0.1.0/plan.md", "# plan\n")
        _write_json(art7 / "release_candidates/0.1.0/manifest.json", _ok_report(title))
        _write_json(
            art7 / f"reports/{title}_release_package_report.json",
            _ok_report(title, "package_release", report_type="release_package_report"),
        )
        r11 = inspect_project(dev7, title, art7, game7)
        _check(r11["counts"]["phases_done"] == 7, "case 11 phases 1-7 done, phase 8 awaits L4")
        _check(r11["phase_states"][7]["status"] == "in_progress", "case 11 phase 8 in_progress awaiting L4")
        _check("package_release_verified_l4_pending" in r11["phase_states"][7]["notes"], "case 11 phase 8 note")
        _check(r11["translation_budget_mode"] == "profile_verified_budget", "case 11 verified budget")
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
        _check(r12["next_gate"] == "input_acquisition_required", "case 12 missing inputs require acquisition")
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
                "report_type": "engine_structure_scan",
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
                "report_type": "engine_structure_scan",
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
                "report_type": "engine_structure_scan",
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
        _write_json(dev19 / f"tooling/notes/{title}_profile.json", {"engine_class": "unknown"})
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
        _write_json(
            art20 / f"reports/{title}_container_contract_report.json",
            _ok_report(title, report_type="container_contract_report"),
        )
        r20 = inspect_project(dev20, title, art20, game20)
        _check(r20["recommended_phase"] == 3, "case 20 keeps phase 3")
        _check(r20["recommended_skill"] == "jhf-kr-patch-analyze", "case 20 analyze skill")
        _check(
            r20["tracks"]["tech_track"]["recommended_skill"] == "jhf-kr-patch-analyze",
            "case 20 tech track skill",
        )
        _check(r20["tracks"]["tech_track"]["phases"] == [2, 3], "case 20 tech track phases unified")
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
        _check(r21_overlap["tracks"]["localization_track"]["early_entry_allowed"] is False, "case 21 overlap blocks entry")
        _check(r21_overlap["translation_budget_mode"] == "not_ready", "case 21 overlap resets budget")
        _check(r21_overlap["parallel_tracks"] == [], "case 21 overlap suppresses parallel tracks")

        # 22. profile_verified_budget requires explicit growth/budget verification + trace/runtime evidence
        dev22, art22, game22 = base / "c22_dev", base / "c22_art", base / "c22_game"
        _seed_phase1(dev22, art22, game22, title)
        _seed_phase2(
            dev22,
            art22,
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
        _seed_phase3(dev22, art22, title)
        r22a = inspect_project(dev22, title, art22, game22)
        _check(r22a["translation_budget_mode"] == "original_span_no_grow", "case 22a no profile stays no-grow")
        _write_json(
            dev22 / f"tooling/notes/{title}_profile.json",
            {"title_id": title, "engine_class": "custom_engine", "growth_supported": False},
        )
        _write_json(
            art22 / f"reports/{title}_text_output_trace_report.json",
            _ok_report(title, "runtime_memory", report_type="text_output_trace_report"),
        )
        r22b = inspect_project(dev22, title, art22, game22)
        _check(r22b["translation_budget_mode"] == "original_span_no_grow", "case 22b growth false stays no-grow")
        _write_json(
            dev22 / f"tooling/notes/{title}_profile.json",
            {"title_id": "other_title", "engine_class": "custom_engine", "growth_supported": True},
        )
        r22_other = inspect_project(dev22, title, art22, game22)
        _check(r22_other["translation_budget_mode"] == "not_ready", "case 22 other title profile rejected")
        _write_json(
            dev22 / f"tooling/notes/{title}_profile.json",
            {"title_id": title, "engine_class": "custom_engine", "growth_supported": True, "budget_verified": False},
        )
        r22_bv = inspect_project(dev22, title, art22, game22)
        _check(r22_bv["translation_budget_mode"] == "original_span_no_grow", "case 22 budget_verified=false rejected")
        _write_json(
            dev22 / f"tooling/notes/{title}_profile.json",
            {"title_id": title, "engine_class": "custom_engine", "growth_supported": "false"},
        )
        r22_str = inspect_project(dev22, title, art22, game22)
        _check(r22_str["translation_budget_mode"] == "original_span_no_grow", "case 22 str bool rejected")
        (art22 / f"reports/{title}_text_output_trace_report.json").unlink()
        _write_json(
            dev22 / f"tooling/notes/{title}_profile.json",
            {"title_id": title, "engine_class": "custom_engine", "growth_supported": True, "runtime_budget_evidence": "   "},
        )
        r22_ws = inspect_project(dev22, title, art22, game22)
        _check(r22_ws["translation_budget_mode"] == "original_span_no_grow", "case 22 whitespace evidence rejected")
        _write_json(
            dev22 / f"tooling/notes/{title}_profile.json",
            {"title_id": title, "engine_class": "custom_engine", "growth_supported": True, "runtime_budget_evidence": "none"},
        )
        r22_none = inspect_project(dev22, title, art22, game22)
        _check(r22_none["translation_budget_mode"] == "original_span_no_grow", "case 22 literal none rejected")
        failed_trace = _ok_report(title, report_type="text_output_trace_report")
        failed_trace["proof_layers"]["runtime_memory"] = "failed"
        _write_json(art22 / f"reports/{title}_text_output_trace_report.json", failed_trace)
        _write_json(
            dev22 / f"tooling/notes/{title}_profile.json",
            {"title_id": title, "engine_class": "custom_engine", "growth_supported": True},
        )
        r22_ft = inspect_project(dev22, title, art22, game22)
        _check(r22_ft["translation_budget_mode"] == "not_ready", "case 22 failed trace rejected")
        pending_trace = _ok_report(title, report_type="text_output_trace_report")
        _write_json(art22 / f"reports/{title}_text_output_trace_report.json", pending_trace)
        _write_text(art22 / "reports/valid_ev.json", json.dumps({"target": {"title": title}, "status": "success"}) + "\n")
        _write_json(
            dev22 / f"tooling/notes/{title}_profile.json",
            {
                "title_id": title,
                "engine_class": "custom_engine",
                "growth_supported": True,
                "runtime_budget_evidence": "artifact:reports/valid_ev.json",
            },
        )
        r22_pend = inspect_project(dev22, title, art22, game22)
        _check(r22_pend["translation_budget_mode"] == "original_span_no_grow", "case 22 pending trace blocks bypass")
        miss_layer_trace = _ok_report(title, report_type="text_output_trace_report")
        miss_layer_trace["proof_layers"].pop("runtime_memory", None)
        _write_json(art22 / f"reports/{title}_text_output_trace_report.json", miss_layer_trace)
        r22_ml = inspect_project(dev22, title, art22, game22)
        _check(r22_ml["translation_budget_mode"] == "original_span_no_grow", "case 22 missing runtime_memory blocks bypass")
        _write_json(
            art22 / f"reports/{title}_text_output_trace_report.json",
            _ok_report(title, "runtime_memory", report_type="text_output_trace_report"),
        )
        _write_json(
            dev22 / f"tooling/notes/{title}_profile.json",
            {"title_id": title, "engine_class": "custom_engine", "growth_supported": True},
        )
        r22c = inspect_project(dev22, title, art22, game22)
        _check(r22c["translation_budget_mode"] == "profile_verified_budget", "case 22c verified promotes budget")

        # 23. README/lockfile/empty dir never unlock localize; failed extraction proof blocks unlock
        dev23, art23, game23 = base / "c23_dev", base / "c23_art", base / "c23_game"
        _seed_phase1(dev23, art23, game23, title)
        _write_text(dev23 / "tooling/localization/workbooks/README.md", "# docs only\n")
        _write_text(dev23 / "tooling/localization/workbooks/~$main.xlsx", "lock\n")
        (dev23 / "tooling/localization/workbooks/empty_sub").mkdir(parents=True)
        failed_cc = _ok_report(title, report_type="container_contract_report")
        failed_cc["proof_layers"]["extraction"] = "failed"
        _write_json(art23 / f"reports/{title}_container_contract_report.json", failed_cc)
        r23 = inspect_project(dev23, title, art23, game23)
        _check(r23["tracks"]["localization_track"]["early_entry_allowed"] is False, "case 23 junk/failed stays locked")
        _check(r23["translation_budget_mode"] == "not_ready", "case 23 budget not ready")

        # 24. Blocked/uncertain suppresses convergence; preflight alone never proves Phase 5 done
        dev24, art24, game24 = base / "c24_dev", base / "c24_art", base / "c24_game"
        _seed_phase1(dev24, art24, game24, title)
        _seed_phase2(
            dev24,
            art24,
            title,
            {
                "status": "success",
                "errors": [],
                "target": {"title": title},
                "coverage": {"complete": True},
                "engine_class": "custom_engine",
                "confidence": "confirmed",
                "recommended_next_step": "static_first_ghidra_abi",
                "oss_unpack_candidates": [],
                "protector_signals": [],
            },
        )
        _seed_phase3(dev24, art24, title)
        _seed_phase4(dev24, art24, title)
        _write_json(
            art24 / f"reports/{title}_preflight_report.json",
            _ok_report(title, report_type="preflight_report"),
        )
        r24a = inspect_project(dev24, title, art24, game24)
        _check(r24a["phase_states"][4]["status"] == "in_progress", "case 24a unpromoted phase 5 stays in_progress")
        _check("human_review_or_promotion_unproven" in r24a["phase_states"][4]["notes"], "case 24a note present")
        _check(r24a["tracks"]["convergence"]["ready"] is False, "case 24a convergence closed")
        _write_json(
            art24 / "prepared-promotion-plan.json",
            {"target": {"title": title}, "sha256": "a" * 64, "human_reviewed": True, "promoted": True},
        )
        nested_game24 = dev24 / "inner_game"
        nested_game24.mkdir()
        r24b = inspect_project(dev24, title, art24, nested_game24)
        _check(r24b["status"] == "blocked", "case 24b blocked")
        _check(r24b["tracks"]["localization_track"]["early_entry_allowed"] is False, "case 24b entry blocked")
        _check(r24b["parallel_tracks"] == [], "case 24b parallel empty")
        _check(r24b["tracks"]["convergence"]["ready"] is False, "case 24b convergence blocked")
        _check(r24b["translation_budget_mode"] == "not_ready", "case 24b budget blocked")
        # Incomplete scan with all Phase 3/5 done still blocks convergence
        _write_json(
            art24 / f"reports/{title}_engine_structure_scan.json",
            {
                "report_type": "engine_structure_scan",
                "status": "uncertain",
                "errors": [],
                "target": {"title": title},
                "coverage": {"complete": False},
                "engine_class": "unknown",
                "confidence": "unknown",
                "recommended_next_step": "narrow_rescan_once_then_static_first",
            },
        )
        r24c = inspect_project(dev24, title, art24, game24)
        _check(r24c["status"] == "uncertain", "case 24c uncertain scan")
        _check(r24c["tracks"]["convergence"]["ready"] is False, "case 24c uncertain blocks convergence")

        # 25. Report type mismatch, duplicate JSON keys, numeric title, and other-title overwrite blocked
        dev25, art25, game25 = base / "c25_dev", base / "c25_art", base / "c25_game"
        _seed_phase1(dev25, art25, game25, title)
        _write_json(
            art25 / f"reports/{title}_container_contract_report.json",
            _ok_report(title, "extraction", report_type="engine_structure_scan"),
        )
        _write_text(
            art25 / f"reports/{title}_repack_contract_report.json",
            '{"report_type":"repack_contract_report","status":"failed","status":"success","errors":[],"target":{"title":"'
            + title
            + '"},"proof_layers":{"extraction":"success"}}\n',
        )
        _write_json(
            art25 / f"reports/{title}_workbook_shape_report.json",
            {"report_type": "workbook_shape_report", "status": "success", "errors": [], "target": {"title": 123}},
        )
        r25 = inspect_project(dev25, title, art25, game25)
        _check(r25["proof_layers"]["extraction"] != "success", "case 25 spoofing rejected")
        _check(any(w.startswith("report_type_mismatch:") for w in r25["warnings"]), "case 25 type mismatch warned")
        _check(any(w.startswith("malformed_report_json:") for w in r25["warnings"]), "case 25 dup key rejected")
        _check(any(w.startswith("report_title_mismatch:") for w in r25["warnings"]), "case 25 numeric title rejected")
        other_rep = base / "other_title_inspect.json"
        _write_json(other_rep, {"report_type": REPORT_TYPE, "target": {"title": "other_title"}})
        overwrite_blocked = False
        try:
            write_report_atomic(other_rep, {"report_type": REPORT_TYPE, "target": {"title": title}})
        except GuideInspectionError as exc:
            overwrite_blocked = exc.code == "ERR_GUIDE_OUT_REFUSE_OVERWRITE"
        _check(overwrite_blocked, "case 25 refuse overwriting other title report")

        # 26. Current Position parsing, template clean Q, [x] done, Phase 3A hypothesis, tilde fence, dup phase
        dev26, art26, game26 = base / "c26_dev", base / "c26_art", base / "c26_game"
        _seed_phase1(dev26, art26, game26, title)
        _seed_phase2(
            dev26,
            art26,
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
        _write_json(
            art26 / f"reports/{title}_container_contract_report.json",
            _ok_report(title, report_type="container_contract_report"),
        )
        _write_text(
            dev26 / f"tooling/notes/{title}_guide_state.md",
            "\n".join(
                [
                    "## Current Position",
                    "- `current_phase`: `3A`",
                    "- `active_track`: `localize` (`undecided|analyze|localize|parallel|converged`)",
                    "- `translation_budget_mode`: `profile_verified_budget`",
                    "## Phase Progress (1~8)",
                    "| Phase | Name | Stage | Status | Evidence | Exit Gate |",
                    "| --- | --- | --- | --- | --- | --- |",
                    "| 1 | ws | pre | skipped | | |",
                    "| 1 | ws | pre | pending | | |",
                    "~~~markdown",
                    "```",
                    "## Decision Log",
                    "| D-999 | 1 | fake | fake | fake | two-way | confirmed |",
                    "~~~",
                    "## Hypotheses & Verification",
                    "| ID | Phase | 출처 | 가설 | 신뢰도 | 검증 방법 / 결과 | 상태 |",
                    "| --- | --- | --- | --- | --- | --- | --- |",
                    "| H-020 | 3A | user | check script container | weak_hypothesis | probe | unverified |",
                    "## Open Frontier",
                    "- [x] Q1: answered already",
                    "- Q2: `<template placeholder>` (note: none)",
                    "- [ ] Q3: still open question",
                ]
            )
            + "\n",
        )
        r26 = inspect_project(dev26, title, art26, game26)
        _check(r26["saved_state"]["active_track"] == "localize", "case 26 saved active_track")
        _check(r26["recommended_action"]["skill"] == "jhf-kr-patch-localize", "case 26 honors localize choice")
        _check("declared_budget_exceeds_verified" in r26["warnings"], "case 26 budget drift warned")
        _check("D-999" not in r26["recorded_decision_ids"], "case 26 tilde fence protected")
        _check(r26["open_decision_ids"] == ["Q3"], "case 26 only Q3 remains open")
        _check({"id": "H-020", "phase": 3} in r26["priority_user_hypotheses"], "case 26 Phase 3A hypothesis parsed")
        _check("duplicate_phase_in_guide_state:phase_1" in r26["warnings"], "case 26 dup phase warned")
        _check(1 not in r26["skipped_phases"], "case 26 last phase row wins over skipped")
        # Also verify untouched template reports zero open decisions
        tpl_out_dev, tpl_out_art = base / "c26tpl_dev", base / "c26tpl_art"
        tpl_out_dev.mkdir()
        tpl_out_art.mkdir()
        _write_text(tpl_out_dev / f"tooling/notes/{title}_guide_state.md", tpl_path.read_text(encoding="utf-8"))
        r26_tpl = inspect_project(tpl_out_dev, title, tpl_out_art, None)
        _check(r26_tpl["open_decision_ids"] == [], "case 26 template has zero open decisions")

        # 27. Phase 5 requires plan_valid AND human_review_verified AND promotion_completed
        dev27, art27, game27 = base / "c27_dev", base / "c27_art", base / "c27_game"
        _seed_phase1(dev27, art27, game27, title)
        _seed_phase2(
            dev27,
            art27,
            title,
            {
                "status": "success",
                "errors": [],
                "target": {"title": title},
                "coverage": {"complete": True},
                "engine_class": "custom_engine",
                "confidence": "confirmed",
                "recommended_next_step": "static_first_ghidra_abi",
                "oss_unpack_candidates": [],
                "protector_signals": [],
            },
        )
        _seed_phase3(dev27, art27, title)
        _seed_phase4(dev27, art27, title)
        _write_json(
            art27 / f"reports/{title}_preflight_report.json",
            _ok_report(title, report_type="preflight_report", counts={"reviewed": 0, "draft": 1}),
        )
        _write_json(
            art27 / "prepared-promotion-plan.json",
            {"target": {"title": title}, "human_reviewed": False, "promoted": True},
        )
        r27a = inspect_project(dev27, title, art27, game27)
        _check(r27a["phase_states"][4]["status"] == "in_progress", "case 27a draft-only blocked")
        _check(r27a["tracks"]["convergence"]["ready"] is False, "case 27a convergence closed")
        _write_json(
            art27 / f"reports/{title}_preflight_report.json",
            _ok_report(title, report_type="preflight_report", counts={"reviewed": 1}),
        )
        _write_json(
            art27 / "prepared-promotion-plan.json",
            {"target": {"title": title}, "human_reviewed": True, "promoted": False},
        )
        r27b = inspect_project(dev27, title, art27, game27)
        _check(r27b["phase_states"][4]["status"] == "in_progress", "case 27b unpromoted blocked")
        _write_json(
            art27 / "prepared-promotion-plan.json",
            {"target": {"title": "other_title"}, "status": "failed", "promoted": False},
        )
        r27c = inspect_project(dev27, title, art27, game27)
        _check(r27c["phase_states"][4]["status"] == "needs_review", "case 27c failed/other-title needs_review")
        _check(r27c["tracks"]["convergence"]["ready"] is False, "case 27c convergence closed")

        # 28. Phase 3 done and convergence require valid extraction=success on both reports
        dev28, art28, game28 = base / "c28_dev", base / "c28_art", base / "c28_game"
        _seed_phase1(dev28, art28, game28, title)
        _seed_phase2(
            dev28,
            art28,
            title,
            {
                "status": "success",
                "errors": [],
                "target": {"title": title},
                "coverage": {"complete": True},
                "engine_class": "custom_engine",
                "confidence": "confirmed",
                "recommended_next_step": "static_first_ghidra_abi",
            },
        )
        _seed_phase4(dev28, art28, title)
        _write_json(
            art28 / f"reports/{title}_preflight_report.json",
            _ok_report(title, report_type="preflight_report", counts={"reviewed": 1}),
        )
        _write_json(
            art28 / "prepared-promotion-plan.json",
            {"target": {"title": title}, "sha256": "a" * 64, "human_reviewed": True, "promoted": True},
        )
        for bad_ext in ("pending", "uncertain", "banana"):
            cc_tmp = _ok_report(title, report_type="container_contract_report")
            cc_tmp["proof_layers"]["extraction"] = bad_ext
            _write_json(art28 / f"reports/{title}_container_contract_report.json", cc_tmp)
            _write_json(
                art28 / f"reports/{title}_repack_contract_report.json",
                _ok_report(title, "extraction", report_type="repack_contract_report"),
            )
            r28 = inspect_project(dev28, title, art28, game28)
            _check(r28["phase_states"][2]["status"] != "done", f"case 28 {bad_ext} blocks phase 3 done")
            _check(r28["tracks"]["convergence"]["ready"] is False, f"case 28 {bad_ext} blocks convergence")

        # 29. Common readiness failure, track needs_review, and overlap block allow fields & delegation
        dev29, art29, game29 = base / "c29_dev", base / "c29_art", base / "c29_game"
        _seed_phase1(dev29, art29, game29, title)
        _write_text(dev29 / "tooling/localization/workbooks/main.xlsx", "data\n")
        _write_json(
            art29 / f"reports/{title}_readiness_report.json",
            {"report_type": "readiness_report", "status": "failed", "errors": ["x"], "target": {"title": title}},
        )
        r29a = inspect_project(dev29, title, art29, game29)
        _check(r29a["tracks"]["localization_track"]["early_entry_allowed"] is False, "case 29a readiness blocks entry")
        _check(r29a["translation_budget_mode"] == "not_ready", "case 29a readiness resets budget")
        _write_json(
            art29 / f"reports/{title}_readiness_report.json",
            _ok_report(title, report_type="readiness_report"),
        )
        _seed_phase2(
            dev29,
            art29,
            title,
            {
                "status": "success",
                "errors": [],
                "target": {"title": title},
                "coverage": {"complete": True},
                "engine_class": "custom_engine",
                "confidence": "confirmed",
                "recommended_next_step": "static_first_ghidra_abi",
            },
        )
        _seed_phase3(dev29, art29, title)
        _write_json(
            dev29 / f"tooling/notes/{title}_profile.json",
            {"title_id": title, "engine_class": "custom_engine", "growth_supported": True},
        )
        _write_json(
            art29 / f"reports/{title}_text_output_trace_report.json",
            _ok_report(title, "runtime_memory", report_type="text_output_trace_report"),
        )
        _write_json(
            art29 / f"reports/{title}_preflight_report.json",
            {"report_type": "preflight_report", "status": "blocked", "errors": [], "target": {"title": title}},
        )
        r29b = inspect_project(dev29, title, art29, game29)
        _check(r29b["translation_budget_mode"] == "not_ready", "case 29b blocked preflight resets budget")
        _write_json(
            art29 / f"reports/{title}_container_contract_report.json",
            _ok_report(title, report_type="container_contract_report"),
        )
        nested29 = dev29 / "nested_game"
        nested29.mkdir()
        r29c = inspect_project(dev29, title, art29, nested29)
        _check(r29c["tracks"]["tech_track"]["runtime_analysis_delegated"] is False, "case 29c overlap stops delegation")

        # 30. Phase 6 completes without Phase 7; uncertain deploy not masked by regression; README dirs rejected
        dev30, art30, game30 = base / "c30_dev", base / "c30_art", base / "c30_game"
        _seed_phase1(dev30, art30, game30, title)
        _seed_phase2(
            dev30,
            art30,
            title,
            {
                "status": "success",
                "errors": [],
                "target": {"title": title},
                "coverage": {"complete": True},
                "engine_class": "custom_engine",
                "confidence": "confirmed",
                "recommended_next_step": "static_first_ghidra_abi",
            },
        )
        _seed_phase3(dev30, art30, title)
        _seed_phase4(dev30, art30, title)
        _write_json(
            art30 / f"reports/{title}_preflight_report.json",
            _ok_report(title, report_type="preflight_report", counts={"reviewed": 1}),
        )
        _write_json(
            art30 / "prepared-promotion-plan.json",
            {"target": {"title": title}, "sha256": "a" * 64, "human_reviewed": True, "promoted": True},
        )
        _write_text(dev30 / "tooling/launchers/launcher.cs", "// ok\n")
        _write_json(
            art30 / f"reports/{title}_font_coverage_report.json",
            _ok_report(title, report_type="font_coverage_report"),
        )
        _write_json(art30 / "patch_build/build_plan.json", {"inputs": []})
        _write_json(art30 / "patch_build/source_provenance.json", {"head": "ok"})
        _write_json(
            art30 / f"reports/{title}_deployment_verification_report.json",
            _ok_report(title, "build_apply", report_type="deployment_verification_report"),
        )
        r30a = inspect_project(dev30, title, art30, game30)
        _check(r30a["phase_states"][5]["status"] == "done", "case 30a phase 6 done without phase 7")
        _check(r30a["recommended_phase"] == 7, "case 30a recommends phase 7")
        unc_dv = _ok_report(title, report_type="deployment_verification_report")
        unc_dv["proof_layers"]["build_apply"] = "uncertain"
        _write_json(art30 / f"reports/{title}_deployment_verification_report.json", unc_dv)
        _write_json(
            art30 / f"reports/{title}_regression_matrix.json",
            _ok_report(title, "build_apply", report_type="regression_matrix_report"),
        )
        r30b = inspect_project(dev30, title, art30, game30)
        _check(r30b["phase_states"][5]["status"] != "done", "case 30b uncertain deploy not masked")
        _write_text(art30 / "release_plans/README.md", "# docs\n")
        _write_text(art30 / "release_candidates/README.md", "# docs\n")
        r30c = inspect_project(dev30, title, art30, game30)
        _check("artifact:release_plans/" not in r30c["phase_states"][7]["present_artifacts"], "case 30c README ignored")

        # 31. Glyph seeding routes to analyze (not Phase 5 needs_review); CLI-only Phase 4 routes to jhf-kr-patch
        dev31, art31, game31 = base / "c31_dev", base / "c31_art", base / "c31_game"
        _seed_phase1(dev31, art31, game31, title)
        _seed_phase2(
            dev31,
            art31,
            title,
            {
                "status": "success",
                "errors": [],
                "target": {"title": title},
                "coverage": {"complete": True},
                "engine_class": "custom_engine",
                "confidence": "confirmed",
                "recommended_next_step": "static_first_ghidra_abi",
            },
        )
        _write_json(
            dev31 / f"tooling/notes/{title}_profile.json",
            {"title_id": title, "engine_class": "custom_engine", "requires_glyph_registry": True},
        )
        r31a = inspect_project(dev31, title, art31, game31)
        _check(r31a["recommended_phase"] == 3, "case 31a glyph seed stays phase 3")
        _check(r31a["recommended_skill"] == "jhf-kr-patch-analyze", "case 31a glyph seed recommends analyze")
        _check(r31a["phase_states"][4]["status"] != "needs_review", "case 31a phase 5 not forced needs_review")
        _check("glyph_registry_seed_required" in r31a["phase_states"][2]["notes"], "case 31a phase 3 note")
        _seed_phase3(dev31, art31, title)
        _write_text(dev31 / "tooling/localization/term_priority_policy.md", "# policy\n")
        _write_text(dev31 / "tooling/localization/workbooks/main.xlsx", "data\n")
        _write_json(
            art31 / f"reports/{title}_workbook_shape_report.json",
            _ok_report(title, report_type="workbook_shape_report"),
        )
        r31b = inspect_project(dev31, title, art31, game31)
        _check(r31b["recommended_phase"] == 4, "case 31b phase 4 cli-only")
        _check(r31b["recommended_skill"] == "jhf-kr-patch", "case 31b cli-only recommends main")

        # 32. Phase 1 before saved track, 3A/3B sub-rows, skipped gates, zero-byte xlsx, files_scanned=0,
        #     null/numeric --out overwrite guard, hypothesis horizon, converged drift warning
        dev32, art32 = base / "c32_dev", base / "c32_art"
        dev32.mkdir()
        art32.mkdir()
        _write_text(
            dev32 / f"tooling/notes/{title}_guide_state.md",
            "\n".join(
                [
                    "## Current Position",
                    "- `active_track`: `analyze`",
                    "## Phase Progress (1~8)",
                    "| Phase | Name | Stage | Status | Evidence | Exit Gate |",
                    "| --- | --- | --- | --- | --- | --- |",
                    "| 3A | static | pre | done | | |",
                    "| 3B | runtime | pre | skipped | | |",
                ]
            )
            + "\n",
        )
        r32a = inspect_project(dev32, title, art32, None)
        _check(r32a["recommended_action"]["phase"] == 1, "case 32a phase 1 precedes saved analyze track")
        _check(3 not in r32a["skipped_phases"], "case 32a 3A=done+3B=skipped keeps phase 3 active")
        _check(not any(w.startswith("duplicate_phase_in_guide_state:") for w in r32a["warnings"]), "case 32a no dup warn")

        dev32b, art32b = base / "c32b_dev", base / "c32b_art"
        dev32b.mkdir()
        art32b.mkdir()
        _write_text(
            dev32b / f"tooling/notes/{title}_guide_state.md",
            "\n".join(
                [
                    "## Current Position",
                    "- `active_track`: `converged`",
                    "## Phase Progress (1~8)",
                    "| Phase | Name | Stage | Status | Evidence | Exit Gate |",
                    "| --- | --- | --- | --- | --- | --- |",
                    "| 1 | ws | pre | skipped | | |",
                    "| 2 | scan | pre | skipped | | |",
                    "| 3 | static | pre | skipped | | |",
                    "| 4 | canon | s0 | skipped | | |",
                ]
            )
            + "\n",
        )
        _write_text(dev32b / "tooling/localization/workbooks/empty.xlsx", "")
        _write_text(dev32b / "tooling/localization/workbooks/.~lock.main.xlsx", "lock")
        r32b = inspect_project(dev32b, title, art32b, None)
        _check(r32b["tracks"]["localization_track"]["early_entry_allowed"] is False, "case 32b zero-byte/lock rejected")
        _check(r32b["next_gate"] == "input_acquisition_required", "case 32b skipped 1-4 still needs inputs")
        _check("declared_active_track_not_ready:converged" in r32b["warnings"], "case 32b converged drift warned")

        dev32c, art32c, game32c = base / "c32c_dev", base / "c32c_art", base / "c32c_game"
        _seed_phase1(dev32c, art32c, game32c, title)
        _write_json(
            art32c / f"reports/{title}_engine_structure_scan.json",
            {
                "report_type": "engine_structure_scan",
                "status": "success",
                "errors": [],
                "target": {"title": title},
                "coverage": {"complete": True},
                "counts": {"files_scanned": 0},
                "engine_class": "unknown",
                "confidence": "unknown",
                "recommended_next_step": "narrow_rescan_once_then_static_first",
            },
        )
        r32c = inspect_project(dev32c, title, art32c, game32c)
        _check(r32c["status"] == "uncertain", "case 32c files_scanned=0 uncertain")
        _check("scan_files_scanned_zero" in r32c["warnings"], "case 32c zero-file warning")

        for bad_existing in (
            {"report_type": REPORT_TYPE, "target": {"title": None}},
            {"report_type": REPORT_TYPE, "target": {"title": 777}},
        ):
            bad_out = base / f"bad_owner_{bad_existing['target']['title']}.json"
            _write_json(bad_out, bad_existing)
            refused = False
            try:
                write_report_atomic(bad_out, {"report_type": REPORT_TYPE, "target": {"title": title}})
            except GuideInspectionError as exc:
                refused = exc.code == "ERR_GUIDE_OUT_REFUSE_OVERWRITE"
            _check(refused, f"case 32c refuse overwriting owner={bad_existing['target']['title']!r}")

        # 33. Sealed plan_valid (no circular promoted shortcut), contradiction blocking, and non-dict proof_layers
        dev33, art33, game33 = base / "c33_dev", base / "c33_art", base / "c33_game"
        _seed_phase1(dev33, art33, game33, title)
        _seed_phase2(
            dev33,
            art33,
            title,
            {
                "status": "success",
                "errors": [],
                "target": {"title": title},
                "coverage": {"complete": True},
                "engine_class": "custom_engine",
                "confidence": "confirmed",
                "recommended_next_step": "static_first_ghidra_abi",
            },
        )
        _seed_phase3(dev33, art33, title)
        _seed_phase4(dev33, art33, title)
        _write_json(
            art33 / f"reports/{title}_preflight_report.json",
            _ok_report(title, report_type="preflight_report", counts={"reviewed": 1}),
        )
        for label, bad_plan in (
            ("no_seal", {"target": {"title": title}, "human_reviewed": True, "promoted": True}),
            ("title_id_only", {"title_id": title, "sha256": "a" * 64, "human_reviewed": True, "promoted": True}),
            (
                "uncertain_status",
                {"target": {"title": title}, "sha256": "a" * 64, "status": "uncertain", "human_reviewed": True, "promoted": True},
            ),
            (
                "rolled_back_status",
                {"target": {"title": title}, "sha256": "a" * 64, "status": "rolled_back", "human_reviewed": True, "promoted": True},
            ),
            (
                "draft_status",
                {"target": {"title": title}, "sha256": "a" * 64, "status": "draft", "human_reviewed": True, "promoted": True},
            ),
            (
                "with_errors",
                {"target": {"title": title}, "sha256": "a" * 64, "errors": ["err"], "human_reviewed": True, "promoted": True},
            ),
            (
                "str_human_reviewed",
                {"target": {"title": title}, "sha256": "a" * 64, "human_reviewed": "false", "promoted": True},
            ),
            (
                "bad_sha256",
                {"target": {"title": title}, "sha256": "NOT_A_HASH", "human_reviewed": True, "promoted": True},
            ),
            (
                "mixed_bad_plan_sha",
                {"target": {"title": title}, "sha256": "a" * 64, "plan_sha256": "BAD", "human_reviewed": True, "promoted": True},
            ),
            (
                "mixed_bad_entries",
                {"target": {"title": title}, "sha256": "a" * 64, "entries": [{}], "human_reviewed": True, "promoted": True},
            ),
            (
                "traversal_entry",
                {
                    "target": {"title": title},
                    "entries": [{"root_kind": "dev", "rel_path": "../x", "sha256": "a" * 64}],
                    "human_reviewed": True,
                    "promoted": True,
                },
            ),
            (
                "missing_human_reviewed",
                {"target": {"title": title}, "sha256": "a" * 64, "promoted": True},
            ),
        ):
            _write_json(art33 / "prepared-promotion-plan.json", bad_plan)
            r33_bad = inspect_project(dev33, title, art33, game33)
            _check(r33_bad["phase_states"][4]["status"] != "done", f"case 33 {label} blocks phase 5 done")
            _check(r33_bad["tracks"]["convergence"]["ready"] is False, f"case 33 {label} blocks convergence")

        _write_json(
            art33 / f"reports/{title}_preflight_report.json",
            _ok_report(title, report_type="preflight_report", counts={"reviewed": 0.0}),
        )
        _write_json(
            art33 / "prepared-promotion-plan.json",
            {"target": {"title": title}, "sha256": "a" * 64, "human_reviewed": True, "promoted": True},
        )
        r33_flt = inspect_project(dev33, title, art33, game33)
        _check(r33_flt["phase_states"][4]["status"] != "done", "case 33 float reviewed=0.0 blocked")

        _write_json(
            art33 / f"reports/{title}_preflight_report.json",
            _ok_report(title, report_type="preflight_report", counts={"reviewed": 1}),
        )
        _write_json(
            art33 / "prepared-promotion-plan.json",
            {"target": {"title": title}, "sha256": "A" * 64, "status": "prepared", "human_reviewed": True, "promoted": True},
        )
        r33_ok = inspect_project(dev33, title, art33, game33)
        _check(r33_ok["phase_states"][4]["status"] == "done", "case 33 prepared+promoted+uppercase sha256 allowed")
        _check(r33_ok["tracks"]["convergence"]["ready"] is True, "case 33 convergence ready")

        no_title_pf = _ok_report(title, report_type="preflight_report", counts={"reviewed": 1})
        no_title_pf.pop("target", None)
        _write_json(art33 / f"reports/{title}_preflight_report.json", no_title_pf)
        r33_nt = inspect_project(dev33, title, art33, game33)
        _check(r33_nt["phase_states"][4]["status"] != "done", "case 33 preflight without target title blocks done")
        _write_json(
            art33 / f"reports/{title}_preflight_report.json",
            _ok_report(title, report_type="preflight_report", counts={"reviewed": 1}),
        )

        for bad_proofs in ("failed", ["failed"]):
            bad_cc = _ok_report(title, report_type="container_contract_report")
            bad_cc["proof_layers"] = bad_proofs
            _write_json(art33 / f"reports/{title}_container_contract_report.json", bad_cc)
            r33_p = inspect_project(dev33, title, art33, game33)
            _check(r33_p["status"] == "uncertain", f"case 33 non-dict proof_layers {bad_proofs!r} uncertain")
            _check(r33_p["tracks"]["tech_track"]["static_extraction_ready"] is False, "case 33 blocks static ready")
            _check(r33_p["tracks"]["localization_track"]["early_entry_allowed"] is False, "case 33 blocks early entry")
            _check(r33_p["tracks"]["convergence"]["ready"] is False, "case 33 blocks convergence")
        _write_json(
            art33 / f"reports/{title}_container_contract_report.json",
            _ok_report(title, "extraction", report_type="container_contract_report"),
        )
        bad_pf = _ok_report(title, report_type="preflight_report", counts={"reviewed": 1})
        bad_pf["proof_layers"] = ["failed"]
        _write_json(art33 / f"reports/{title}_preflight_report.json", bad_pf)
        r33_pf = inspect_project(dev33, title, art33, game33)
        _check(r33_pf["status"] == "uncertain", "case 33 non-dict preflight proof_layers uncertain")
        _check(r33_pf["tracks"]["convergence"]["ready"] is False, "case 33 preflight blocks convergence")

        # 34. Budget evidence strict validation, spaces in valid paths, and trace blocking
        dev34, art34, game34 = base / "c34_dev", base / "c34_art", base / "c34_game"
        _seed_phase1(dev34, art34, game34, title)
        _seed_phase2(
            dev34,
            art34,
            title,
            {
                "status": "success",
                "errors": [],
                "target": {"title": title},
                "coverage": {"complete": True},
                "engine_class": "custom_engine",
                "confidence": "confirmed",
                "recommended_next_step": "static_first_ghidra_abi",
            },
        )
        _seed_phase3(dev34, art34, title)
        _write_json(art34 / "reports/budget proof.json", {"target": {"title": title}, "status": "success"})
        _write_text(art34 / "reports/empty_proof.json", "{}\n")
        _write_json(art34 / "reports/other_title_proof.json", {"target": {"title": "other_title"}, "status": "success"})
        _write_json(
            art34 / f"reports/{title}_text_output_trace_report.json",
            _ok_report(title, "runtime_memory", report_type="text_output_trace_report"),
        )
        for label, bad_prof in (
            ("title_only", {"title": title, "engine_class": "custom_engine", "growth_supported": True}),
            ("title_id_null", {"title_id": None, "title": title, "engine_class": "custom_engine", "growth_supported": True}),
            ("bv_null", {"title_id": title, "engine_class": "custom_engine", "growth_supported": True, "budget_verified": None}),
        ):
            _write_json(dev34 / f"tooling/notes/{title}_profile.json", bad_prof)
            r34_p = inspect_project(dev34, title, art34, game34)
            _check(r34_p["translation_budget_mode"] == "original_span_no_grow", f"case 34 {label} stays no-grow")

        (art34 / f"reports/{title}_text_output_trace_report.json").unlink()
        for label, bad_ev in (
            ("dev_none", "dev:none"),
            ("traversal", "artifact:../missing.json"),
            ("dict_none", {"path": "none"}),
            ("dict_bogus", {"root_kind": "bogus", "rel_path": "x"}),
            ("missing_file", "artifact:reports/missing_proof.json"),
            ("empty_json", "artifact:reports/empty_proof.json"),
            ("other_title_json", "artifact:reports/other_title_proof.json"),
            ("temp_uninjected", "temp:missing.json"),
            ("backup_uninjected", "backup:missing.json"),
        ):
            _write_json(
                dev34 / f"tooling/notes/{title}_profile.json",
                {"title_id": title, "engine_class": "custom_engine", "growth_supported": True, "runtime_budget_evidence": bad_ev},
            )
            r34_e = inspect_project(dev34, title, art34, game34)
            _check(r34_e["translation_budget_mode"] == "original_span_no_grow", f"case 34 {label} rejected")

        for label, good_ev in (
            ("str_space", "artifact:reports/budget proof.json"),
            ("dict_space", {"root_kind": "artifact", "rel_path": "reports/budget proof.json"}),
        ):
            _write_json(
                dev34 / f"tooling/notes/{title}_profile.json",
                {"title_id": title, "engine_class": "custom_engine", "growth_supported": True, "runtime_budget_evidence": good_ev},
            )
            r34_g = inspect_project(dev34, title, art34, game34)
            _check(r34_g["translation_budget_mode"] == "profile_verified_budget", f"case 34 {label} accepted")

        for bad_rm in ("pending", "uncertain", "skipped"):
            bad_tr = _ok_report(title, report_type="text_output_trace_report")
            bad_tr["proof_layers"]["runtime_memory"] = bad_rm
            _write_json(art34 / f"reports/{title}_text_output_trace_report.json", bad_tr)
            _write_json(
                dev34 / f"tooling/notes/{title}_profile.json",
                {
                    "title_id": title,
                    "engine_class": "custom_engine",
                    "growth_supported": True,
                    "runtime_budget_evidence": "artifact:reports/budget proof.json",
                },
            )
            r34_t = inspect_project(dev34, title, art34, game34)
            _check(r34_t["translation_budget_mode"] == "original_span_no_grow", f"case 34 trace {bad_rm} blocks bypass")

        # 35. 3A/3B strict skip, mid-project Phase 5 reassessment, global blocker notes/phase clamp, post-convergence skips
        for label, rows, expect_skip in (
            ("3B_only", ["| 3B | runtime | pre | skipped | | |"], False),
            ("3A_only", ["| 3A | static | pre | skipped | | |"], False),
            ("3_plus_3B", ["| 3 | all | pre | in_progress | | |", "| 3B | runtime | pre | skipped | | |"], False),
            ("3A_and_3B", ["| 3A | static | pre | skipped | | |", "| 3B | runtime | pre | skipped | | |"], True),
        ):
            dev35s, art35s, game35s = base / f"c35s_{label}_dev", base / f"c35s_{label}_art", base / f"c35s_{label}_game"
            _seed_phase1(dev35s, art35s, game35s, title)
            _write_json(
                art35s / f"reports/{title}_container_contract_report.json",
                _ok_report(title, report_type="container_contract_report"),
            )
            _write_text(
                dev35s / f"tooling/notes/{title}_guide_state.md",
                "\n".join(
                    [
                        "## Phase Progress (1~8)",
                        "| Phase | Name | Stage | Status | Evidence | Exit Gate |",
                        "| --- | --- | --- | --- | --- | --- |",
                        *rows,
                    ]
                )
                + "\n",
            )
            r35s = inspect_project(dev35s, title, art35s, game35s)
            _check((3 in r35s["skipped_phases"]) is expect_skip, f"case 35 {label} skip={expect_skip}")
            if expect_skip:
                _check(r35s["tracks"]["tech_track"]["runtime_analysis_delegated"] is False, "case 35 skipped p3 no delegation")

        dev35m, art35m = base / "c35m_dev", base / "c35m_art"
        dev35m.mkdir()
        art35m.mkdir()
        _write_text(
            dev35m / f"tooling/notes/{title}_guide_state.md",
            "\n".join(
                [
                    "## Phase Progress (1~8)",
                    "| Phase | Name | Stage | Status | Evidence | Exit Gate |",
                    "| --- | --- | --- | --- | --- | --- |",
                    "| 1 | ws | pre | skipped | | |",
                ]
            )
            + "\n",
        )
        _seed_phase2(
            dev35m,
            art35m,
            title,
            {
                "status": "success",
                "errors": [],
                "target": {"title": title},
                "coverage": {"complete": True},
                "engine_class": "custom_engine",
                "confidence": "confirmed",
                "recommended_next_step": "static_first_ghidra_abi",
            },
        )
        _seed_phase3(dev35m, art35m, title)
        _seed_phase4(dev35m, art35m, title)
        _write_json(
            art35m / f"reports/{title}_preflight_report.json",
            _ok_report(title, report_type="preflight_report", counts={"reviewed": 1}),
        )
        _write_json(
            art35m / "prepared-promotion-plan.json",
            {"target": {"title": title}, "sha256": "a" * 64, "human_reviewed": True, "promoted": True},
        )
        r35m = inspect_project(dev35m, title, art35m, None)
        _check(r35m["phase_states"][4]["status"] == "in_progress", "case 35m phase 5 stays in_progress")
        _check("prerequisite_phase_unproven" in r35m["phase_states"][4]["notes"], "case 35m prereq note")
        _check(r35m["next_gate"] == "scope_reassessment_required", "case 35m reassesses scope")
        _check(r35m["recommended_skill"] == "jhf-kr-patch-guide", "case 35m routes to guide")

        dev35g, art35g, game35g = base / "c35g_dev", base / "c35g_art", base / "c35g_game"
        _seed_phase1(dev35g, art35g, game35g, title)
        _seed_phase2(
            dev35g,
            art35g,
            title,
            {
                "status": "success",
                "errors": [],
                "target": {"title": title},
                "coverage": {"complete": True},
                "counts": {"files_scanned": 0.0},
                "engine_class": "custom_engine",
                "confidence": "confirmed",
                "recommended_next_step": "static_first_ghidra_abi",
            },
        )
        _seed_phase3(dev35g, art35g, title)
        _seed_phase4(dev35g, art35g, title)
        _write_json(
            art35g / f"reports/{title}_preflight_report.json",
            _ok_report(title, report_type="preflight_report", counts={"reviewed": 1}),
        )
        _write_json(
            art35g / "prepared-promotion-plan.json",
            {"target": {"title": title}, "sha256": "a" * 64, "human_reviewed": True, "promoted": True},
        )
        _write_text(dev35g / "tooling/launchers/launcher.cs", "// ok\n")
        _write_json(
            art35g / f"reports/{title}_font_coverage_report.json",
            _ok_report(title, report_type="font_coverage_report"),
        )
        _write_json(art35g / "patch_build/build_plan.json", {"inputs": []})
        _write_json(art35g / "patch_build/source_provenance.json", {"head": "ok"})
        _write_json(
            art35g / f"reports/{title}_deployment_verification_report.json",
            _ok_report(title, "build_apply", report_type="deployment_verification_report"),
        )
        _write_json(
            art35g / f"reports/{title}_regression_matrix.json",
            _ok_report(title, "build_apply", report_type="regression_matrix_report"),
        )
        _write_text(art35g / "release_plans/0.1.0/plan.md", "# plan\n")
        _write_json(art35g / "release_candidates/0.1.0/manifest.json", _ok_report(title))
        _write_json(
            art35g / f"reports/{title}_release_package_report.json",
            _ok_report(title, "package_release", report_type="release_package_report"),
        )
        r35g = inspect_project(dev35g, title, art35g, game35g)
        _check(r35g["status"] == "uncertain", "case 35g float files_scanned=0.0 uncertain")
        _check(r35g["phase_states"][5]["status"] != "done", "case 35g phase 6 clamped")
        _check(r35g["phase_states"][6]["status"] != "done", "case 35g phase 7 clamped")
        _check("package_release_verified_l4_pending" not in r35g["phase_states"][7]["notes"], "case 35g phase 8 l4 note cleared")

        dev35n, art35n, game35n = base / "c35n_dev", base / "c35n_art", base / "c35n_game"
        _seed_phase1(dev35n, art35n, game35n, title)
        _write_json(
            art35n / f"reports/{title}_container_contract_report.json",
            _ok_report(title, report_type="container_contract_report"),
        )
        _write_json(
            art35n / f"reports/{title}_readiness_report.json",
            {"report_type": "readiness_report", "status": "failed", "errors": ["x"], "target": {"title": title}},
        )
        r35n = inspect_project(dev35n, title, art35n, game35n)
        _check("early_canon_workbook_and_no_grow_translation_available" not in r35n["phase_states"][2]["notes"], "case 35n no positive p3 note when blocked")
        _check("runtime_analysis_delegated_to_model_and_user" not in r35n["phase_states"][2]["notes"], "case 35n no delegation p3 note when blocked")

        dev35c, art35c, game35c = base / "c35c_dev", base / "c35c_art", base / "c35c_game"
        _seed_phase1(dev35c, art35c, game35c, title)
        _seed_phase2(
            dev35c,
            art35c,
            title,
            {
                "status": "success",
                "errors": [],
                "target": {"title": title},
                "coverage": {"complete": True},
                "engine_class": "custom_engine",
                "confidence": "confirmed",
                "recommended_next_step": "static_first_ghidra_abi",
            },
        )
        _seed_phase3(dev35c, art35c, title)
        _seed_phase4(dev35c, art35c, title)
        _write_json(
            art35c / f"reports/{title}_preflight_report.json",
            _ok_report(title, report_type="preflight_report", counts={"reviewed": 1}),
        )
        _write_json(
            art35c / "prepared-promotion-plan.json",
            {"target": {"title": title}, "sha256": "a" * 64, "human_reviewed": True, "promoted": True},
        )
        _write_text(
            dev35c / f"tooling/notes/{title}_guide_state.md",
            "\n".join(
                [
                    "## Phase Progress (1~8)",
                    "| Phase | Name | Stage | Status | Evidence | Exit Gate |",
                    "| --- | --- | --- | --- | --- | --- |",
                    "| 6 | build | s2 | skipped | | |",
                ]
            )
            + "\n",
        )
        r35c1 = inspect_project(dev35c, title, art35c, game35c)
        _check(r35c1["recommended_phase"] == 7, "case 35c1 phase 6 skipped recommends 7")
        _check(r35c1["next_gate"] == "scope_reassessment_required", "case 35c1 reassesses scope")
        _check(r35c1["recommended_skill"] == "jhf-kr-patch-guide", "case 35c1 routes to guide")

        _write_text(dev35c / "tooling/launchers/launcher.cs", "// ok\n")
        _write_json(
            art35c / f"reports/{title}_font_coverage_report.json",
            _ok_report(title, report_type="font_coverage_report"),
        )
        _write_json(art35c / "patch_build/build_plan.json", {"inputs": []})
        _write_json(art35c / "patch_build/source_provenance.json", {"head": "ok"})
        _write_json(
            art35c / f"reports/{title}_deployment_verification_report.json",
            _ok_report(title, "build_apply", report_type="deployment_verification_report"),
        )
        _write_text(
            dev35c / f"tooling/notes/{title}_guide_state.md",
            "\n".join(
                [
                    "## Phase Progress (1~8)",
                    "| Phase | Name | Stage | Status | Evidence | Exit Gate |",
                    "| --- | --- | --- | --- | --- | --- |",
                    "| 7 | qa | s3 | skipped | | |",
                ]
            )
            + "\n",
        )
        r35c2 = inspect_project(dev35c, title, art35c, game35c)
        _check(r35c2["recommended_phase"] == 8, "case 35c2 phase 7 skipped recommends 8")
        _check(r35c2["next_gate"] == "scope_reassessment_required", "case 35c2 reassesses scope")
        _check(r35c2["recommended_skill"] == "jhf-kr-patch-guide", "case 35c2 routes to guide")

        # 36. static_first Phase 2 done without OSS matrix/research leaves missing_artifacts empty
        dev36, art36, game36 = base / "c36_dev", base / "c36_art", base / "c36_game"
        _seed_phase1(dev36, art36, game36, title)
        _seed_phase2(
            dev36,
            art36,
            title,
            {
                "status": "success",
                "errors": [],
                "target": {"title": title},
                "coverage": {"complete": True},
                "engine_class": "custom_engine",
                "confidence": "weak_hypothesis",
                "recommended_next_step": "static_first_ghidra_abi",
            },
            with_matrix=False,
        )
        _write_text(dev36 / f"tooling/notes/{title}_profile.md", "# profile\n")
        r36 = inspect_project(dev36, title, art36, game36)
        _check(r36["phase_states"][1]["status"] == "done", "case 36 static_first phase 2 done without matrix")
        _check(r36["phase_states"][1]["missing_artifacts"] == [], "case 36 no spurious missing OSS docs")

        dev36b, art36b, game36b = base / "c36b_dev", base / "c36b_art", base / "c36b_game"
        _seed_phase1(dev36b, art36b, game36b, title)
        _seed_phase2(
            dev36b,
            art36b,
            title,
            {
                "status": "success",
                "errors": [],
                "target": {"title": title},
                "coverage": {"complete": True},
                "engine_class": "known_engine",
                "confidence": "confirmed",
                "recommended_next_step": "oss_first_unpack_known_engine",
            },
            with_matrix=False,
        )
        _write_text(dev36b / f"tooling/notes/{title}_profile.md", "# profile\n")
        r36b = inspect_project(dev36b, title, art36b, game36b)
        _check(
            f"artifact:reports/{title}_known_engine_tool_matrix.md" in r36b["phase_states"][1]["missing_artifacts"]
            and f"artifact:reports/{title}_skill_tool_research.md" in r36b["phase_states"][1]["missing_artifacts"],
            "case 36b known_engine scan requires OSS matrix and research",
        )

        dev36c, art36c, game36c = base / "c36c_dev", base / "c36c_art", base / "c36c_game"
        _seed_phase1(dev36c, art36c, game36c, title)
        _seed_phase2(
            dev36c,
            art36c,
            title,
            {
                "status": "success",
                "errors": [],
                "target": {"title": title},
                "coverage": {"complete": True},
                "engine_class": "unknown",
                "confidence": "weak_hypothesis",
                "recommended_next_step": "narrow_rescan_once_then_static_first",
            },
            with_matrix=False,
        )
        _write_json(
            dev36c / f"tooling/notes/{title}_profile.json",
            {"title_id": title, "engine_class": "known_engine", "narrow_rescan_completed": True},
        )
        _write_text(dev36c / f"tooling/notes/{title}_profile.md", "# profile\n")
        r36c = inspect_project(dev36c, title, art36c, game36c)
        _check(
            f"artifact:reports/{title}_known_engine_tool_matrix.md" in r36c["phase_states"][1]["missing_artifacts"]
            and f"artifact:reports/{title}_skill_tool_research.md" in r36c["phase_states"][1]["missing_artifacts"],
            "case 36c profile known_engine after rescan retains OSS missing artifacts",
        )
        _check(r36c["phase_states"][1]["status"] == "in_progress", "case 36c phase 2 remains in_progress without matrix")
        _check(r36c["recommended_phase"] == 2, "case 36c recommends phase 2 without matrix")
        _check(
            r36c["recommended_skill"] == "game-engine-deep-research",
            "case 36c routes to game-engine-deep-research without matrix",
        )
        _write_text(
            dev36c / f"tooling/notes/{title}_guide_state.md",
            "\n".join(
                [
                    "## Current Position",
                    "- `current_phase`: `2`",
                    "- `active_track`: `analyze`",
                    "- `translation_budget_mode`: `not_ready`",
                ]
            )
            + "\n",
        )
        r36c2 = inspect_project(dev36c, title, art36c, game36c)
        _check(r36c2["recommended_action"]["phase"] == 2, "case 36c2 analyze track stays on phase 2")
        _check(
            r36c2["recommended_action"]["skill"] == "game-engine-deep-research",
            "case 36c2 analyze track routes to game-engine-deep-research",
        )

        # 37. source_lock schema validation: malformed -> needs_review, empty -> in_progress (skippable), unverified -> done+advisory
        for label, bad_sl in (
            ("garbage", {"garbage": True}),
            (
                "dup_entry",
                {
                    "entries": [
                        {"root_kind": "game", "rel_path": "Game.exe", "sha256": "a" * 64, "size": 10, "baseline": "verified"},
                        {"root_kind": "game", "rel_path": "Game.exe", "sha256": "b" * 64, "size": 10, "baseline": "verified"},
                    ]
                },
            ),
            (
                "bad_sha",
                {"entries": [{"root_kind": "game", "rel_path": "Game.exe", "sha256": "BAD", "size": 10, "baseline": "verified"}]},
            ),
            (
                "bool_size",
                {"entries": [{"root_kind": "game", "rel_path": "Game.exe", "sha256": "a" * 64, "size": True, "baseline": "verified"}]},
            ),
            (
                "neg_size",
                {"entries": [{"root_kind": "game", "rel_path": "Game.exe", "sha256": "a" * 64, "size": -1, "baseline": "verified"}]},
            ),
        ):
            dev37, art37, game37 = base / f"c37_{label}_dev", base / f"c37_{label}_art", base / f"c37_{label}_game"
            _seed_phase1(dev37, art37, game37, title)
            _write_json(dev37 / f"tooling/config/{title}_source_lock.json", bad_sl)
            _write_text(
                dev37 / f"tooling/notes/{title}_guide_state.md",
                "\n".join(
                    [
                        "## Phase Progress (1~8)",
                        "| Phase | 이름 | 대응 Stage | 상태 | 근거 | Exit Gate |",
                        "| --- | --- | --- | --- | --- | --- |",
                        "| 1 | ws | pre | skipped | | |",
                    ]
                )
                + "\n",
            )
            r37 = inspect_project(dev37, title, art37, game37)
            _check(r37["phase_states"][0]["status"] == "needs_review", f"case 37 {label} needs_review")
            _check("skip_blocked_by_needs_review:phase_1" in r37["warnings"], f"case 37 {label} blocks skip")

        dev37e, art37e, game37e = base / "c37_empty_dev", base / "c37_empty_art", base / "c37_empty_game"
        _seed_phase1(dev37e, art37e, game37e, title)
        _write_json(dev37e / f"tooling/config/{title}_source_lock.json", {"entries": []})
        r37e = inspect_project(dev37e, title, art37e, game37e)
        _check(r37e["phase_states"][0]["status"] == "in_progress", "case 37 empty entries stays in_progress")
        _check("source_lock_entries_empty" in r37e["phase_states"][0]["notes"], "case 37 empty note present")
        _write_text(
            dev37e / f"tooling/notes/{title}_guide_state.md",
            "\n".join(
                [
                    "## Phase Progress (1~8)",
                    "| Phase | 이름 | 대응 Stage | 상태 | 근거 | Exit Gate |",
                    "| --- | --- | --- | --- | --- | --- |",
                    "| 1 | ws | pre | skipped | | |",
                ]
            )
            + "\n",
        )
        r37es = inspect_project(dev37e, title, art37e, game37e)
        _check(r37es["phase_states"][0]["status"] == "skipped", "case 37 empty entries permits agreed skip")

        dev37u, art37u, game37u = base / "c37_unv_dev", base / "c37_unv_art", base / "c37_unv_game"
        _seed_phase1(dev37u, art37u, game37u, title)
        _write_json(
            dev37u / f"tooling/config/{title}_source_lock.json",
            {"entries": [{"root_kind": "game", "rel_path": "Game.exe", "sha256": "a" * 64, "size": 1024, "baseline": "unverified"}]},
        )
        r37u = inspect_project(dev37u, title, art37u, game37u)
        _check(r37u["phase_states"][0]["status"] == "done", "case 37 unverified baseline completes phase 1 with advisory")
        _check("source_lock_baseline_unverified" in r37u["advisory_warnings"], "case 37 unverified advisory emitted")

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
                f"skill={report['recommended_skill']} "
                f"action={report['recommended_action']['phase']}:{report['recommended_action']['skill']} "
                f"budget={report['translation_budget_mode']} "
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
