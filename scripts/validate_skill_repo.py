#!/usr/bin/env python3
"""Validate jhf-kr-patch skill repository integrity and zero hardcoded paths (fail-closed)."""

from __future__ import annotations

import argparse
import ipaddress
import json
import re
import subprocess
import sys
import unicodedata
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ROOT_RESOLVED = ROOT.resolve()
SKILLS_DIR = ROOT / "skills"
MAIN_SKILL = SKILLS_DIR / "jhf-kr-patch"
REFS_DIR = MAIN_SKILL / "references"
TEMPLATES_DIR = MAIN_SKILL / "templates"
EXPECTED_VERSION = "0.4.2"
EXPECTED_PLUGIN_NAME = "jhf-kr-patch"
EXPECTED_SKILLS = (
    "game-engine-deep-research",
    "game-engine-structure-scan",
    "jhf-kr-patch",
    "jhf-kr-patch-analyze",
    "jhf-kr-patch-guide",
    "jhf-kr-patch-localize",
)
EXPECTED_REF_COUNT = 16
MAIN_SKILL_MAX_BYTES = 8 * 1024

MANIFEST_PATHS = (
    ROOT / ".claude-plugin" / "plugin.json",
    ROOT / ".claude-plugin" / "marketplace.json",
    ROOT / ".codex-plugin" / "plugin.json",
)

TEXT_SUFFIXES = {".md", ".py", ".json", ".yaml", ".yml", ".toml", ".txt"}
TEXT_FILENAMES = {".gitignore", ".gitattributes", "LICENSE", "NOTICE"}
BINARY_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".webp", ".woff", ".woff2"}
FALLBACK_IGNORE_PARTS = {
    ".git",
    "__pycache__",
    ".venv",
    "venv",
    "node_modules",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
}

# Generic path/host hardcoding patterns (no personal path literals embedded here)
PATH_LEAK_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "windows-drive-path",
        re.compile(
            r"(?<![A-Za-z0-9_])(?:[A-Za-z]:[\\/][^\s\\/:*?\"<>|'`]|[A-Za-z]:(?:Users|Games|Steam|Program|Projects)\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "unc-network-path",
        re.compile(
            r"(?:(?<![A-Za-z0-9_./:\\])\\\\(?:\?\\UNC\\)?[^\s\\/:*?\"<>|'`]+\$?[\\/][^\s\\/:*?\"<>|'`]+"
            r"|(?<![A-Za-z0-9_.:/])" + r"/" + r"/" + r"[^\s\\/:*?\"<>|'`\[\](){}]+" + r"/" + r"[^\s\\/:*?\"<>|'`\[\](){}]+"
            r"|\b(?:smb|file):" + r"/" + r"/" + r"(?:/+[^\s\"'<>`]+|[A-Za-z0-9_.-]+/[^\s\"'<>`]*))",
            re.IGNORECASE,
        ),
    ),
    (
        "unix-abs-path",
        re.compile(
            r"(?<![A-Za-z0-9_<*>:/\\])/(?:Users|home|root|mnt|var|opt|tmp|srv|data|etc|Volumes|Applications|cygdrive)/"
            r"|(?<![A-Za-z0-9_<*>:/\\])/" + r"usr/(?:local|sbin|lib|share)/"
            r"|(?<![A-Za-z0-9_<*>:/\\])/" + r"usr/bin/(?!env\b)"
            r"|(?<![A-Za-z0-9_<*>:/\\])/[c-z]/[A-Za-z0-9_.-]+/"
        ),
    ),
    (
        "os-install-env-path",
        re.compile(
            r"%(?:PROGRAMFILES|PROGRAMFILES\(X86\)|PROGRAMW6432|PROGRAMDATA|APPDATA|LOCALAPPDATA"
            r"|USERPROFILE|ALLUSERSPROFILE|SYSTEMROOT|SYSTEMDRIVE|HOMEDRIVE|HOMEPATH|PUBLIC|TEMP|TMP)%"
            r"|\$\{?env:(?:USERPROFILE|APPDATA|LOCALAPPDATA|PROGRAMFILES|PROGRAMFILES\(X86\)|PROGRAMDATA|SYSTEMROOT|SYSTEMDRIVE|HOME|TEMP|TMP)\}?"
            r"|os\.(?:environ(?:\.get\s*\(|\s*\[)|getenv\s*\()\s*[\"'](?:USERPROFILE|APPDATA|LOCALAPPDATA|PROGRAMFILES|PROGRAMDATA|HOME)[\"']"
            r"|(?<![A-Za-z0-9_])(?:\$HOME|\$\{HOME\}|~)[\\/][A-Za-z0-9_.-]+",
            re.IGNORECASE,
        ),
    ),
    (
        "windows-registry-root",
        re.compile(
            r"\b(?:HK(?:CU|LM|CR|U|CC)|HKEY_(?:CURRENT_USER|LOCAL_MACHINE|CLASSES_ROOT|USERS|CURRENT_CONFIG))(?::?[\\/]|(?=\b))",
            re.IGNORECASE,
        ),
    ),
    (
        "platform-install-subpath",
        re.compile(
            r"(?:steamapps[\\/]common|SteamLibrary[\\/]|Program Files(?: \(x86\))?[\\/]Steam)",
            re.IGNORECASE,
        ),
    ),
    (
        "tailnet-or-private-host",
        re.compile(
            r"(?:\.ts\.net\b|\bnas\.local\b)",
            re.IGNORECASE,
        ),
    ),
)

# Fragment literals prevent this script from triggering its own IP/secret scanners.
IPV4_CANDIDATE_RE = re.compile(r"(?<![A-Za-z0-9_.])(\d{1,3}(?:\.\d{1,3}){3})(?!(?:\.\d|[A-Za-z0-9_]))")
PRIVATE_IPV4_NETS = (
    ipaddress.ip_network("10." + "0.0.0/8"),
    ipaddress.ip_network("172." + "16.0.0/12"),
    ipaddress.ip_network("192." + "168.0.0/16"),
    ipaddress.ip_network("100." + "64.0.0/10"),
)

# Fragment literals prevent this script from triggering its own leak scanner.
SENSITIVE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "secret-token",
        re.compile(
            r"(?:"
            + r"\bgh" + r"[pousr]_[A-Za-z0-9]{20,}"
            + r"|\bgithub_" + r"pat_[A-Za-z0-9_]{20,}"
            + r"|(?<![A-Za-z0-9])sk" + r"-[A-Za-z0-9_-]{20,}"
            + r"|\bAKIA" + r"[0-9A-Z]{16}\b"
            + r"|-----BEGIN " + r"(?:[A-Z ]+ )?PRIVATE KEY-----"
            + r"|\bBea" + r"rer\s+[A-Za-z0-9._-]{20,}"
            + r")"
        ),
    ),
    (
        "email-address",
        re.compile(r"\b[A-Za-z0-9._%+-]+" + r"@" + r"[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    ),
)

ALL_LEAK_PATTERNS = PATH_LEAK_PATTERNS + SENSITIVE_PATTERNS
LOCAL_EXTRA_PATTERNS_PATH = ROOT / ".jhf-kr-patch" / "extra_leak_patterns.txt"

# Project-side output filenames allowed inside backticks without living in references/
PROJECT_DOC_ALLOWLIST = {
    "AGENTS.md",
    "CLAUDE.md",
    "README.md",
    "CHANGELOG.md",
    "CONTRIBUTING.md",
    "SKILL.md",
    "RELEASE_NOTES.md",
    "session_boot.md",
    "evidence_packet.md",
    "pipeline.md",
    "term_priority_policy.md",
}

YAML_KEY_RE = re.compile(r"^[A-Za-z0-9_-]+$")
NULL_SCALARS = {"", "null", "Null", "NULL", "~"}
BOOL_SCALARS = {
    "true", "false", "True", "False", "TRUE", "FALSE",
    "yes", "no", "Yes", "No", "YES", "NO",
}
NUMBER_SCALAR_RE = re.compile(r"^[+-]?\d+(?:\.\d+)?$")


def ensure_inside_root(path: Path, errors: list[str]) -> Path | None:
    """Resolve symlinks and junctions before reading any repository file."""
    try:
        resolved = path.resolve(strict=False)
        resolved.relative_to(ROOT_RESOLVED)
        return resolved
    except (OSError, ValueError):
        errors.append(f"ERR_REPO_SYMLINK_ESCAPE: {rel_display(path)}")
        return None


def read_text_once(path: Path, cache: dict[Path, str | None], errors: list[str], code: str) -> str | None:
    if path in cache:
        return cache[path]
    resolved = ensure_inside_root(path, errors)
    if resolved is None:
        cache[path] = None
        return None
    if not resolved.is_file():
        errors.append(f"{code}: missing file {rel_display(path)}")
        cache[path] = None
        return None
    try:
        text = resolved.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        errors.append(f"{code}: unreadable UTF-8 file {rel_display(path)}: {exc}")
        cache[path] = None
        return None
    cache[path] = text
    return text


def rel_display(path: Path) -> str:
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return path.name


def unquote_yaml_scalar(raw: str) -> str | None:
    """Parse a strict single-line YAML string scalar without third-party dependencies."""
    val = raw.strip()
    if val in NULL_SCALARS or val in BOOL_SCALARS or val.startswith("#"):
        return None
    if val[0] in ("[", "{"):
        return None
    if val[0] in ('"', "'"):
        quote = val[0]
        if len(val) < 2 or val[-1] != quote:
            return None
        inner = val[1:-1]
        idx = 0
        while idx < len(inner):
            ch = inner[idx]
            if ch == "\\" and quote == '"':
                if idx + 1 >= len(inner):
                    return None
                nxt = inner[idx + 1]
                if nxt in {'"', "\\", "n", "r", "t", "/", "b", "f", "0"}:
                    idx += 2
                    continue
                if nxt == "u" and idx + 6 <= len(inner) and re.fullmatch(r"[0-9A-Fa-f]{4}", inner[idx + 2:idx + 6]):
                    idx += 6
                    continue
                if nxt == "U" and idx + 10 <= len(inner) and re.fullmatch(r"[0-9A-Fa-f]{8}", inner[idx + 2:idx + 10]):
                    idx += 10
                    continue
                return None
            if ch == quote:
                return None
            idx += 1
        inner_stripped = inner.strip()
        return inner_stripped if inner_stripped else None
    if val.endswith(('"', "'")) and val[0] not in ('"', "'"):
        return None
    if NUMBER_SCALAR_RE.fullmatch(val):
        return None
    if ": " in val or " #" in val:
        return None
    return val


def parse_frontmatter(text: str) -> dict[str, str] | None:
    normalized = text.replace("\r\n", "\n")
    if not normalized.startswith("---\n"):
        return None
    end = normalized.find("\n---\n", 4)
    if end == -1:
        return None
    block = normalized[4:end]
    result: dict[str, str] = {}
    current_key: str | None = None
    in_folded = False
    folded_lines: list[str] = []

    def flush_folded() -> bool:
        nonlocal current_key, in_folded, folded_lines
        if in_folded and current_key is not None:
            joined = " ".join(line.strip() for line in folded_lines if line.strip())
            if not joined:
                return False
            result[current_key] = joined
        in_folded = False
        folded_lines = []
        return True

    for raw_line in block.splitlines():
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        if raw_line.startswith((" ", "\t")):
            if "\t" in raw_line[: len(raw_line) - len(raw_line.lstrip())]:
                return None
            if not current_key:
                return None
            if in_folded:
                folded_lines.append(raw_line)
            else:
                result[current_key] = (result[current_key] + " " + raw_line.strip()).strip()
            continue
        if not flush_folded():
            return None
        if ":" not in raw_line:
            return None
        key, val = raw_line.split(":", 1)
        key = key.strip()
        val_stripped = val.strip()
        if not YAML_KEY_RE.match(key) or key in result:
            return None
        current_key = key
        if val_stripped in (">-", "|", ">", "|-"):
            in_folded = True
            folded_lines = []
            result[key] = ""
        else:
            parsed = unquote_yaml_scalar(val_stripped)
            if parsed is None:
                return None
            result[key] = parsed

    if not flush_folded():
        return None
    return {k: v.strip() for k, v in result.items()} if result else None


def parse_openai_yaml(text: str) -> dict[str, str] | None:
    """Parse minimal interface block in agents/openai.yaml strictly without third-party YAML deps."""
    normalized = text.replace("\r\n", "\n")
    in_interface = False
    seen_interface = False
    result: dict[str, str] = {}
    for raw_line in normalized.splitlines():
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        if "\t" in raw_line[: len(raw_line) - len(raw_line.lstrip())]:
            return None
        if indent == 0:
            if raw_line.strip() == "interface:":
                if seen_interface:
                    return None
                seen_interface = True
                in_interface = True
                continue
            in_interface = False
            continue
        if not in_interface:
            continue
        if indent != 2 or ":" not in raw_line:
            return None
        key, val = raw_line.strip().split(":", 1)
        key = key.strip()
        if not YAML_KEY_RE.match(key) or key in result:
            return None
        parsed = unquote_yaml_scalar(val)
        if parsed is None:
            return None
        result[key] = parsed
    return result if result else None


def collect_repo_files(errors: list[str]) -> list[Path]:
    """Use git ls-files only when ROOT is the git toplevel; otherwise fall back to filtered rglob."""
    paths: list[Path] = []
    use_git = False
    try:
        top_proc = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=ROOT,
            capture_output=True,
            check=True,
        )
        toplevel = Path(top_proc.stdout.decode("utf-8").strip()).resolve()
        use_git = toplevel == ROOT_RESOLVED
    except (OSError, subprocess.CalledProcessError, UnicodeDecodeError):
        use_git = False

    if use_git:
        try:
            proc = subprocess.run(
                ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                cwd=ROOT,
                capture_output=True,
                check=True,
            )
            raw_items = [item for item in proc.stdout.decode("utf-8").split("\0") if item]
            for rel in sorted(set(raw_items)):
                candidate = ROOT / rel
                resolved = ensure_inside_root(candidate, errors)
                if resolved is None:
                    continue
                if resolved.is_file():
                    paths.append(candidate)
        except (OSError, subprocess.CalledProcessError, UnicodeDecodeError):
            use_git = False

    if not use_git:
        for candidate in sorted(ROOT.rglob("*")):
            rel_parts = candidate.relative_to(ROOT).parts
            if any(part in FALLBACK_IGNORE_PARTS for part in rel_parts):
                continue
            resolved = ensure_inside_root(candidate, errors)
            if resolved is None:
                continue
            if resolved.is_file():
                paths.append(candidate)

    required = [MAIN_SKILL / "SKILL.md", *MANIFEST_PATHS]
    found_resolved = {p.resolve(strict=False) for p in paths}
    if not paths or any(req.resolve(strict=False) not in found_resolved for req in required):
        errors.append("ERR_REPO_SCAN_EMPTY: repository scan missed required files or returned empty set")
    return paths


def check_skills(errors: list[str], cache: dict[Path, str | None]) -> int:
    if not SKILLS_DIR.is_dir():
        errors.append("ERR_SKILL_DIR_MISSING: skills/ directory is missing.")
        return 0
    skill_dirs = sorted(p for p in SKILLS_DIR.iterdir() if p.is_dir())
    actual_names = tuple(p.name for p in skill_dirs)
    if actual_names != EXPECTED_SKILLS:
        errors.append(
            f"ERR_SKILL_SET: expected skills {EXPECTED_SKILLS}, found {actual_names}"
        )
    for sdir in skill_dirs:
        skill_md = sdir / "SKILL.md"
        text = read_text_once(skill_md, cache, errors, "ERR_SKILL_READ")
        if text is None:
            continue
        size = skill_md.resolve(strict=False).stat().st_size
        if size > MAIN_SKILL_MAX_BYTES:
            errors.append(
                f"ERR_SKILL_SIZE: {rel_display(skill_md)} {size} > {MAIN_SKILL_MAX_BYTES} bytes"
            )
        fm = parse_frontmatter(text)
        if not fm:
            errors.append(f"ERR_SKILL_FRONTMATTER: {rel_display(skill_md)}")
            continue
        if fm.get("name", "") != sdir.name:
            errors.append(f"ERR_SKILL_NAME: {rel_display(skill_md)} name mismatch")
        desc = fm.get("description", "").strip()
        if not desc:
            errors.append(f"ERR_SKILL_DESC: empty description in {rel_display(skill_md)}")
        elif "<" in desc or ">" in desc:
            errors.append(f"ERR_SKILL_DESC_ANGLE: angle bracket not allowed in description of {rel_display(skill_md)}")

        openai_yaml = sdir / "agents" / "openai.yaml"
        ytext = read_text_once(openai_yaml, cache, errors, "ERR_OPENAI_YAML_READ")
        if ytext is None:
            continue
        parsed = parse_openai_yaml(ytext)
        if not parsed:
            errors.append(f"ERR_OPENAI_YAML_PARSE: {rel_display(openai_yaml)}")
            continue
        for key in ("display_name", "short_description", "default_prompt"):
            if not parsed.get(key, "").strip():
                errors.append(
                    f"ERR_OPENAI_YAML_KEY: missing or empty {key!r} in {rel_display(openai_yaml)}"
                )
    return len(skill_dirs)


def parse_json_no_dup_keys(text: str) -> Any:
    """Parse JSON while rejecting duplicate keys in any object."""

    def _no_dup_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        obj: dict[str, Any] = {}
        for key, value in pairs:
            if key in obj:
                raise json.JSONDecodeError(f"duplicate JSON key: {key!r}", text, 0)
            obj[key] = value
        return obj

    return json.loads(text, object_pairs_hook=_no_dup_hook)


def check_references(errors: list[str], cache: dict[Path, str | None]) -> tuple[int, int]:
    if not REFS_DIR.is_dir() or not TEMPLATES_DIR.is_dir():
        errors.append("ERR_REF_DIR_MISSING: references/ or templates/ directory missing.")
        return 0, 0

    actual_refs = {p.name for p in REFS_DIR.glob("*.md") if p.is_file()}
    actual_templates = {p.name for p in TEMPLATES_DIR.glob("*.md") if p.is_file()}
    if len(actual_refs) != EXPECTED_REF_COUNT:
        errors.append(
            f"ERR_REF_COUNT: expected {EXPECTED_REF_COUNT} references, found {len(actual_refs)}"
        )

    main_text = read_text_once(MAIN_SKILL / "SKILL.md", cache, errors, "ERR_SKILL_READ") or ""
    linked_refs = set(re.findall(r"references/([A-Za-z0-9._-]+\.md)", main_text))
    linked_templates = set(re.findall(r"templates/([A-Za-z0-9._-]+\.md)", main_text))

    for missing in sorted(linked_refs - actual_refs):
        errors.append(f"ERR_REF_MISSING: SKILL.md references/{missing}")
    for orphan in sorted(actual_refs - linked_refs):
        errors.append(f"ERR_REF_ORPHAN: references/{orphan} not linked from SKILL.md")
    for missing in sorted(linked_templates - actual_templates):
        errors.append(f"ERR_TEMPLATE_MISSING: SKILL.md templates/{missing}")

    doc_targets = sorted(SKILLS_DIR.rglob("*.md"))
    for root_doc in (ROOT / "README.md", ROOT / "CONTRIBUTING.md"):
        if root_doc.is_file():
            doc_targets.append(root_doc)

    seen_templates: set[str] = set(linked_templates)
    cross_count = 0
    ref_path_re = re.compile(r"references/([A-Za-z0-9._-]+\.md)")
    tpl_path_re = re.compile(r"templates/([A-Za-z0-9._-]+\.md)")
    script_path_re = re.compile(
        r"(?<![A-Za-z0-9_/-])"
        r"((?:(?:<skill_dir>|<scan_skill_dir>|<guide_skill_dir>)/|(?:\.\./)+|\./|skills/[A-Za-z0-9._-]+/)?"
        r"scripts/[A-Za-z0-9._/-]+\.py)"
        r"(?![A-Za-z0-9_]|\.[A-Za-z0-9_])"
    )
    md_link_re = re.compile(r"\[[^\]]+\]\(([^)#\s]+)(?:#[^)]*)?\)")
    rel_md_re = re.compile(r"`((?:\.\./)+[A-Za-z0-9._/-]+\.md)`")
    bare_md_re = re.compile(r"`([A-Za-z0-9_.-]+\.md)`")
    root_resolved = ROOT.resolve()

    for md_file in doc_targets:
        text = read_text_once(md_file, cache, errors, "ERR_DOC_READ")
        if text is None:
            continue
        for target in ref_path_re.findall(text):
            cross_count += 1
            if target not in actual_refs:
                errors.append(
                    f"ERR_REF_BROKEN: {rel_display(md_file)} -> references/{target}"
                )
        for target in tpl_path_re.findall(text):
            cross_count += 1
            seen_templates.add(target)
            if target not in actual_templates:
                errors.append(
                    f"ERR_TEMPLATE_MISSING: {rel_display(md_file)} -> templates/{target}"
                )
        for script_tok in script_path_re.findall(text):
            cross_count += 1
            if script_tok.startswith(("<skill_dir>/", "<scan_skill_dir>/", "<guide_skill_dir>/")):
                prefix, rest = script_tok.split("/", 1)
                if prefix == "<guide_skill_dir>":
                    cand_paths = [
                        SKILLS_DIR / "jhf-kr-patch-guide" / rest,
                    ]
                elif prefix == "<scan_skill_dir>":
                    cand_paths = [
                        SKILLS_DIR / "game-engine-structure-scan" / rest,
                    ]
                elif md_file.parent == REFS_DIR:
                    cand_paths = [
                        md_file.parent / rest,
                        SKILLS_DIR / "game-engine-structure-scan" / rest,
                    ]
                else:
                    cand_paths = [
                        md_file.parent / rest,
                    ]
            elif script_tok.startswith(("../", "./")):
                cand_paths = [md_file.parent / script_tok]
            elif script_tok.startswith("skills/"):
                cand_paths = [ROOT / script_tok]
            else:
                cand_paths = [ROOT / script_tok, md_file.parent / script_tok]
            found = False
            for cand in cand_paths:
                resolved = cand.resolve(strict=False)
                try:
                    resolved.relative_to(root_resolved)
                except ValueError:
                    continue
                if resolved.is_file():
                    found = True
                    break
            if not found:
                errors.append(
                    f"ERR_SCRIPT_MISSING: {rel_display(md_file)} -> {script_tok}"
                )
        for raw_link in md_link_re.findall(text):
            if raw_link.startswith(("http://", "https://", "mailto:")):
                continue
            cross_count += 1
            resolved = (md_file.parent / raw_link).resolve()
            try:
                resolved.relative_to(root_resolved)
            except ValueError:
                errors.append(
                    f"ERR_REF_ESCAPE: {rel_display(md_file)} -> ({raw_link})"
                )
                continue
            if not resolved.exists():
                errors.append(
                    f"ERR_REF_BROKEN: {rel_display(md_file)} -> ({raw_link})"
                )
        for rel_tok in rel_md_re.findall(text):
            cross_count += 1
            resolved = (md_file.parent / rel_tok).resolve(strict=False)
            try:
                resolved.relative_to(root_resolved)
            except ValueError:
                errors.append(
                    f"ERR_REF_ESCAPE: {rel_display(md_file)} -> `{rel_tok}`"
                )
                continue
            if not resolved.is_file():
                errors.append(
                    f"ERR_REF_BROKEN: {rel_display(md_file)} -> `{rel_tok}`"
                )
        for token in bare_md_re.findall(text):
            if token in PROJECT_DOC_ALLOWLIST:
                continue
            cross_count += 1
            if token in actual_templates:
                seen_templates.add(token)
                continue
            if token not in actual_refs:
                errors.append(
                    f"ERR_REF_STALE: {rel_display(md_file)} -> `{token}`"
                )

    for orphan_tpl in sorted(actual_templates - seen_templates):
        errors.append(f"ERR_TEMPLATE_ORPHAN: templates/{orphan_tpl} is unreferenced")

    # Verify README.md reference listing stays synchronized with actual references/
    readme_text = read_text_once(ROOT / "README.md", cache, errors, "ERR_DOC_READ")
    if readme_text is not None:
        readme_refs = {
            tok
            for tok in bare_md_re.findall(readme_text)
            if tok not in PROJECT_DOC_ALLOWLIST and tok not in actual_templates
        }
        if readme_refs != actual_refs:
            missing_in_readme = sorted(actual_refs - readme_refs)
            extra_in_readme = sorted(readme_refs - actual_refs)
            errors.append(
                f"ERR_README_REF_SYNC: missing={missing_in_readme} extra={extra_in_readme}"
            )

    return len(actual_refs), cross_count


def check_manifests(errors: list[str], cache: dict[Path, str | None]) -> int:
    for mpath in MANIFEST_PATHS:
        text = read_text_once(mpath, cache, errors, "ERR_MANIFEST_READ")
        if text is None:
            continue
        try:
            data = parse_json_no_dup_keys(text)
        except json.JSONDecodeError as exc:
            errors.append(f"ERR_MANIFEST_JSON: {rel_display(mpath)}: {exc}")
            continue
        if not isinstance(data, dict):
            errors.append(f"ERR_MANIFEST_TYPE: {rel_display(mpath)} root must be JSON object")
            continue
        if mpath.name == "marketplace.json":
            if data.get("name") != EXPECTED_PLUGIN_NAME:
                errors.append(
                    f"ERR_MANIFEST_NAME: {rel_display(mpath)} expected {EXPECTED_PLUGIN_NAME}"
                )
            plugins = data.get("plugins")
            if not isinstance(plugins, list) or not plugins:
                errors.append(
                    f"ERR_MANIFEST_PLUGINS: {rel_display(mpath)} plugins must be non-empty list"
                )
                continue
            matched = [
                item
                for item in plugins
                if isinstance(item, dict) and item.get("name") == EXPECTED_PLUGIN_NAME
            ]
            if len(matched) != 1:
                errors.append(
                    f"ERR_MANIFEST_PLUGIN_ENTRY: {rel_display(mpath)} expected 1 entry named {EXPECTED_PLUGIN_NAME}, found {len(matched)}"
                )
                continue
            entry = matched[0]
            if entry.get("version") != EXPECTED_VERSION:
                errors.append(
                    f"ERR_MANIFEST_VERSION: {rel_display(mpath)} expected {EXPECTED_VERSION}"
                )
            if entry.get("source") != "./":
                errors.append(
                    f"ERR_MANIFEST_SOURCE: {rel_display(mpath)} expected source './'"
                )
        else:
            if data.get("name") != EXPECTED_PLUGIN_NAME:
                errors.append(
                    f"ERR_MANIFEST_NAME: {rel_display(mpath)} expected {EXPECTED_PLUGIN_NAME}"
                )
            if data.get("version") != EXPECTED_VERSION:
                errors.append(
                    f"ERR_MANIFEST_VERSION: {rel_display(mpath)} expected {EXPECTED_VERSION}"
                )
            if mpath.parent.name == ".codex-plugin":
                skills_rel = data.get("skills")
                if skills_rel != "./skills/" or not (ROOT / "skills").is_dir():
                    errors.append(
                        f"ERR_MANIFEST_SKILLS: {rel_display(mpath)} invalid skills pointer {skills_rel!r}"
                    )
    return len(MANIFEST_PATHS)


def load_optional_local_patterns(errors: list[str]) -> tuple[tuple[str, re.Pattern[str]], ...]:
    """Load optional untracked regex patterns so custom terms stay outside Git."""
    resolved = ensure_inside_root(LOCAL_EXTRA_PATTERNS_PATH, errors)
    if resolved is None or not resolved.is_file():
        return ()
    try:
        raw_text = resolved.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        errors.append(f"ERR_LOCAL_PATTERN_READ: {rel_display(LOCAL_EXTRA_PATTERNS_PATH)}: {exc}")
        return ()
    patterns: list[tuple[str, re.Pattern[str]]] = []
    for line_no, raw_line in enumerate(raw_text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            compiled = re.compile(line, re.IGNORECASE)
        except re.error as exc:
            errors.append(
                f"ERR_LOCAL_PATTERN_REGEX: {rel_display(LOCAL_EXTRA_PATTERNS_PATH)}:{line_no}: {exc}"
            )
            continue
        patterns.append((f"local-pattern-{line_no}", compiled))
    return tuple(patterns)


def scan_private_ipv4(text: str) -> set[tuple[str, int]]:
    hits: set[tuple[str, int]] = set()
    for match in IPV4_CANDIDATE_RE.finditer(text):
        try:
            addr = ipaddress.IPv4Address(match.group(1))
        except ValueError:
            continue
        if any(addr in net for net in PRIVATE_IPV4_NETS):
            line_no = text.count("\n", 0, match.start()) + 1
            hits.add(("private-ip", line_no))
    return hits


def scan_text_for_leaks(
    text: str,
    extra_patterns: tuple[tuple[str, re.Pattern[str]], ...] = (),
) -> list[tuple[str, int]]:
    """Scan both raw text and collapsed double-backslash view to catch escaped leaks."""
    hits: set[tuple[str, int]] = set()
    active_patterns = ALL_LEAK_PATTERNS + extra_patterns
    for view in (text, text.replace("\\\\", "\\")):
        for label, pattern in active_patterns:
            for match in pattern.finditer(view):
                line_no = view.count("\n", 0, match.start()) + 1
                hits.add((label, line_no))
        hits.update(scan_private_ipv4(view))
    return sorted(hits, key=lambda item: (item[1], item[0]))


def iter_json_strings(obj: Any) -> list[str]:
    strings: list[str] = []
    if isinstance(obj, str):
        strings.append(obj)
    elif isinstance(obj, dict):
        for key, value in obj.items():
            strings.append(str(key))
            strings.extend(iter_json_strings(value))
    elif isinstance(obj, list):
        for item in obj:
            strings.extend(iter_json_strings(item))
    return strings


def check_hardcoded_paths_and_eof(
    repo_files: list[Path],
    errors: list[str],
    cache: dict[Path, str | None],
    extra_patterns: tuple[tuple[str, re.Pattern[str]], ...] = (),
) -> tuple[int, int]:
    scanned = 0
    skipped_binary = 0
    git_top = is_git_toplevel()
    for path in repo_files:
        if path.suffix.lower() in BINARY_SUFFIXES:
            if git_top:
                try:
                    tr = subprocess.run(
                        ["git", "ls-files", "--error-unmatch", rel_display(path)],
                        cwd=ROOT,
                        capture_output=True,
                        check=False,
                    )
                    if tr.returncode == 0:
                        errors.append(f"ERR_FORBIDDEN_BINARY: tracked binary asset {rel_display(path)}")
                except OSError:
                    pass
            skipped_binary += 1
            continue
        resolved = ensure_inside_root(path, errors)
        if resolved is None or not resolved.is_file():
            continue
        try:
            raw_bytes = resolved.read_bytes()
        except OSError as exc:
            errors.append(f"ERR_REPO_UTF8: unreadable file {rel_display(path)}: {exc}")
            continue
        if raw_bytes.startswith(b"\xef\xbb\xbf"):
            errors.append(f"ERR_REPO_BOM_ZW: UTF-8 BOM detected in {rel_display(path)}")
        text = read_text_once(path, cache, errors, "ERR_REPO_UTF8")
        if text is None:
            continue
        scanned += 1
        if any(ch in text for ch in ("\u200b", "\u200c", "\u200d", "\ufeff")):
            errors.append(f"ERR_REPO_BOM_ZW: zero-width character detected in {rel_display(path)}")
        if (path.suffix.lower() in TEXT_SUFFIXES or path.name in TEXT_FILENAMES) and text and not text.endswith("\n"):
            errors.append(f"ERR_EOF_NEWLINE: missing trailing newline in {rel_display(path)}")
        for label, line_no in scan_text_for_leaks(text, extra_patterns):
            errors.append(f"ERR_PATH_LEAK: {label} in {rel_display(path)}:{line_no}")
        if path.suffix.lower() == ".json":
            try:
                parsed = parse_json_no_dup_keys(text)
            except json.JSONDecodeError:
                continue
            for value in iter_json_strings(parsed):
                for label, _ in scan_text_for_leaks(value, extra_patterns):
                    errors.append(
                        f"ERR_PATH_LEAK: {label} in {rel_display(path)} (decoded JSON string)"
                    )
    return scanned, skipped_binary


def run_self_tests(errors: list[str]) -> bool:
    """Verify leak detector and metadata parsers using fragmented literals (zero raw leaks in source)."""
    ok = True
    positive_samples = [
        ("win-drive", "C" + ":" + "\\" + "Games" + "\\" + "Title"),
        ("win-drive-unicode", "D" + ":" + "\\" + "한글게임" + "\\" + "자료"),
        ("win-drive-nobs", "D" + ":" + "Games"),
        ("unc-raw", "\\" + "\\" + "nas01" + "\\" + "share" + "\\" + "file"),
        ("unc-unicode", "\\" + "\\" + "server" + "\\" + "공유폴더"),
        ("unc-json-escaped", "\\\\" + "\\\\" + "nas01" + "\\\\" + "share" + "\\\\" + "file"),
        ("unc-slash", "/" + "/" + "server" + "/" + "share"),
        ("unc-slash-unicode", "/" + "/" + "example" + "/" + "공유"),
        ("smb-uri", "smb" + ":" + "/" + "/" + "nas" + "/" + "share"),
        ("file-uri", "file" + ":" + "/" + "/" + "nas" + "/" + "share"),
        ("file-triple-slash", "file" + ":" + "/" + "/" + "/" + "home" + "/" + "alice"),
        ("unix-users", "/" + "Users" + "/" + "alice" + "/x"),
        ("unix-tmp", "/" + "tmp" + "/" + "game"),
        ("unix-etc", "/" + "etc" + "/" + "passwd"),
        ("unix-usr-bin", "/" + "usr" + "/" + "bin" + "/" + "python3"),
        ("unix-volumes", "/" + "Volumes" + "/" + "Game" + "/x"),
        ("gitbash-drive", "/" + "c" + "/" + "Games" + "/x"),
        ("gitbash-drive-z", "/" + "z" + "/" + "Games" + "/x"),
        ("env-programdata", "%" + "ProgramData" + "%"),
        ("pwsh-env", "$" + "env:" + "USERPROFILE" + "\\" + "x"),
        ("py-environ", "os.env" + "iron[\"" + "LOCALAPPDATA" + "\"]"),
        ("py-getenv", "os.get" + "env(\"" + "USERPROFILE" + "\")"),
        ("home-braces", "${" + "HOME}" + "/Games"),
        ("tilde-home", "~" + "/" + "Games"),
        ("tilde-win", "~" + "\\" + "Games"),
        ("reg-short", "HK" + "CU" + "\\" + "Software" + "\\" + "Valve"),
        ("reg-lower", "hk" + "lm" + "\\" + "Software"),
        ("reg-full", "HKEY_" + "LOCAL_MACHINE" + "\\" + "Software"),
        ("steamapps", "steam" + "apps" + "\\\\" + "common"),
        ("program-files-steam", "Program " + "Files (x86)" + "/" + "Steam"),
        ("tailnet", "host" + ".ts" + ".net"),
        ("private-ip-192", "192" + ".168" + ".0" + ".10"),
        ("private-ip-period", "IP " + "192" + ".168" + ".0" + ".10."),
        ("private-ip-10", "10" + ".20" + ".30" + ".40"),
        ("private-ip-172", "172" + ".20" + ".1" + ".2"),
        ("private-ip-cgnat", "100" + ".64" + ".1" + ".2"),
        ("secret-ghp", "gh" + "p_" + "A" * 24),
        ("secret-gho", "gh" + "o_" + "B" * 24),
        ("secret-sk-proj", "sk" + "-proj-" + "C" * 24),
        ("secret-private-key", "-----BEGIN " + "PRIVATE KEY-----"),
        ("secret-bearer", "Bea" + "rer " + "AbCdEfGhIjKlMnOpQrStUvWx"),
        ("email-addr", "user" + "@" + "example" + ".com"),
    ]
    for name, sample in positive_samples:
        if not scan_text_for_leaks(sample):
            errors.append(f"ERR_SELFTEST_MISS: positive sample {name!r} was not detected")
            ok = False

    extra_test = (("local-pattern-1", re.compile(r"custom-block-token", re.IGNORECASE)),)
    if not scan_text_for_leaks("CUSTOM-BLOCK-TOKEN", extra_test):
        errors.append("ERR_SELFTEST_MISS: optional local pattern was not applied")
        ok = False

    gfm_positive = [
        ("single-tilde-pair", "Phase 2~3B, Phase 4~5", "ERR_MD_GFM_TILDE"),
        ("multiline-tilde-pair", "Phase 2~3B,\nPhase 4~5", "ERR_MD_GFM_TILDE"),
        ("table-escaped-pipe-tilde", "| A | B |\n| --- | --- |\n| 1~2 \\| 3~4 | ok |", "ERR_MD_GFM_TILDE"),
        ("orphan-pipe-tilde", "| Phase 2~3B | Phase 4~5 |", "ERR_MD_GFM_TILDE"),
        ("odd-backslash-not-code", "\\`2~3, 4~5`", "ERR_MD_GFM_TILDE"),
        ("punct-broken-bold", "**모드(`a`)**와", "ERR_MD_BROKEN_BOLD"),
        ("code-end-broken-bold", "**`mode`**와", "ERR_MD_BROKEN_BOLD"),
        ("unicode-punct-broken-bold", "**100%**는", "ERR_MD_BROKEN_BOLD"),
        ("opening-broken-bold", "설정**(필수)**", "ERR_MD_BROKEN_BOLD"),
    ]
    for name, sample, expected_code in gfm_positive:
        found_gfm = scan_markdown_gfm_issues(sample)
        if not any(issue.startswith(expected_code) for issue in found_gfm):
            errors.append(
                f"ERR_SELFTEST_GFM_MISS: positive sample {name!r} expected {expected_code}, got {found_gfm}"
            )
            ok = False

    gfm_negative = [
        ("table-separate-cells", "| Col1 | Col2 |\n| --- | --- |\n| 4 (0~1) | Stage 0~7P |"),
        ("table-no-leading-pipe", "Col1 | Col2\n--- | ---\n2~3 | 4~5"),
        ("single-tilde-once", "범위는 Phase 6~8입니다."),
        ("escaped-tilde", "2\\~3, 4\\~5"),
        ("spaced-tilde", "6.5 ~ 7.2, 7.2 ~ 8"),
        ("double-backtick-code", "``2~3, 4~5``"),
        ("even-backslash-code", "\\\\`2~3, 4~5`"),
        ("links-with-tilde", "[a](https://example.com/~u1) [b](https://example.com/~u2)"),
        ("autolinks-with-tilde", "<https://example.com/~u1> and <https://example.com/~u2>"),
        ("html-comment-tilde", "<!-- Phase 2~3B, Phase 4~5 -->"),
        ("indented-code-tilde", "    Phase 2~3B, Phase 4~5"),
        ("nested-fence-4-ticks", "````md\n```\n2~3, 4~5\n```\n````"),
        ("clean-bold-outside-parens", "**모드**(`a`)와"),
        ("clean-bold-before-code", "**모드!**`a`"),
        ("clean-bold-underscore-after", "**(주의)**_텍스트"),
        ("clean-bold-underscore-before", "텍스트_**(주의)**"),
        ("clean-triple-emphasis", "***강조***와"),
    ]
    for name, sample in gfm_negative:
        found_gfm = scan_markdown_gfm_issues(sample)
        if found_gfm:
            errors.append(f"ERR_SELFTEST_GFM_FP: negative sample {name!r} triggered {found_gfm}")
            ok = False

    negative_samples = [
        ("logical-root", "<dev_root>/tooling/notes"),
        ("placeholder-home", "<root>/home/x"),
        ("github-url", "https://github.com/example/kr-patch-skill"),
        ("rel-ref", "references/workspace-and-path-contract.md"),
        ("quoted-colon-slash", '"a:/"'),
        ("escape-newline", "\\n/\\r"),
        ("root-kind", 'root_kind: "dev"'),
        ("invalid-ip", "192" + ".168" + ".999" + ".999"),
        ("word-boundary-games", "D" + ":Gamesmanship"),
        ("env-shebang", "#!/" + "usr" + "/" + "bin" + "/env python3"),
        ("semver-string", "0.3.0"),
    ]
    for name, sample in negative_samples:
        found = scan_text_for_leaks(sample)
        if found:
            errors.append(
                f"ERR_SELFTEST_FP: negative sample {name!r} triggered {found}"
            )
            ok = False

    bad_frontmatters = [
        "---\nname: x\ndescription: null\n---\nbody\n",
        '---\nname: x\ndescription: ""\n---\nbody\n',
        "---\nname: x\ndescription: [broken\n---\nbody\n",
        "---\nname: x\nname: y\ndescription: ok\n---\nbody\n",
        "---\nname: x\ndescription: # comment only\n---\nbody\n",
        "---\nname: x\ndescription: false\n---\nbody\n",
        "---\nname: x\ndescription: 용도: 스캔\n---\nbody\n",
        "---\nname: x\ndescription: >-\n  \n---\nbody\n",
        '---\nname: x\ndescription: "bad\\qescape"\n---\nbody\n',
        "---\nname: x\ndescription: >-\n\tbad\n---\nbody\n",
    ]
    for idx, sample in enumerate(bad_frontmatters, start=1):
        if parse_frontmatter(sample) is not None:
            errors.append(f"ERR_SELFTEST_FM: bad frontmatter #{idx} was accepted")
            ok = False

    bad_openai = [
        "interface:\n  display_name: \"\"\n  short_description: ok\n  default_prompt: ok\n",
        "other:\n  display_name: ok\n  short_description: ok\n  default_prompt: ok\n",
        "interface:\n  display_name: null\n  short_description: ok\n  default_prompt: ok\n",
        "interface:\n  display_name: ok\n  display_name: dup\n  short_description: ok\n  default_prompt: ok\n",
        "interface:\n    display_name: ok\n  short_description: ok\n  default_prompt: ok\n",
    ]
    for idx, sample in enumerate(bad_openai, start=1):
        parsed = parse_openai_yaml(sample)
        if parsed and all(parsed.get(k) for k in ("display_name", "short_description", "default_prompt")):
            errors.append(f"ERR_SELFTEST_YAML: bad openai.yaml #{idx} was accepted")
            ok = False

    return ok


def is_git_toplevel() -> bool:
    try:
        top_proc = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=ROOT,
            capture_output=True,
            check=True,
        )
        return Path(top_proc.stdout.decode("utf-8").strip()).resolve() == ROOT_RESOLVED
    except (OSError, subprocess.CalledProcessError, UnicodeDecodeError):
        return False


def _mask_inline_code(line: str) -> str:
    """Mask inline code span interiors while preserving outer backtick delimiters."""
    out: list[str] = []
    i = 0
    n = len(line)
    while i < n:
        if line[i] == "\\":
            j = i
            while j < n and line[j] == "\\":
                j += 1
            bs_len = j - i
            if bs_len % 2 == 1 and j < n and line[j] == "`":
                out.append(line[i:j + 1])
                i = j + 1
            else:
                out.append(line[i:j])
                i = j
            continue
        if line[i] != "`":
            out.append(line[i])
            i += 1
            continue
        j = i
        while j < n and line[j] == "`":
            j += 1
        tick_len = j - i
        search = j
        close_start = -1
        while search < n:
            if line[search] == "`":
                k = search
                while k < n and line[k] == "`":
                    k += 1
                if k - search == tick_len:
                    close_start = search
                    break
                search = k
            else:
                search += 1
        if close_start != -1:
            out.append(line[i:j])
            out.append("C" * (close_start - j))
            out.append(line[close_start:close_start + tick_len])
            i = close_start + tick_len
        else:
            out.append(line[i:j])
            i = j
    return "".join(out)


def _is_punct_or_symbol(ch: str) -> bool:
    return unicodedata.category(ch)[0] in ("P", "S")


def _is_word_char(ch: str) -> bool:
    return ch.isalnum()


def _mask_link_destinations(cleaned: str) -> str:
    """Mask URL payloads inside autolinks and inline link/image destinations for tilde checks."""
    masked = re.sub(
        r"<[A-Za-z][A-Za-z0-9+.-]*:[^\s<>]+>",
        lambda m: "<" + ("U" * (len(m.group(0)) - 2)) + ">",
        cleaned,
    )
    return re.sub(
        r"\]\((<[^>\n]+>|(?:\([^()\n]*\)|[^()\s])+)([ \t]+\"[^\"\n]*\")?\)",
        lambda m: "](" + ("U" * len(m.group(1))) + (m.group(2) or "") + ")",
        masked,
    )


def _strip_html_comments(cleaned: str, in_comment: bool) -> tuple[str, bool]:
    """Replace HTML comment spans with spaces while tracking multi-line state."""
    out: list[str] = []
    i = 0
    n = len(cleaned)
    while i < n:
        if in_comment:
            end = cleaned.find("-->", i)
            if end == -1:
                out.append(" " * (n - i))
                return "".join(out), True
            out.append(" " * (end + 3 - i))
            i = end + 3
            in_comment = False
        else:
            start = cleaned.find("<!--", i)
            if start == -1:
                out.append(cleaned[i:])
                return "".join(out), False
            out.append(cleaned[i:start])
            out.append("    ")
            i = start + 4
            in_comment = True
    return "".join(out), in_comment


def _count_active_single_tildes(seg: str) -> int:
    # Neutralize odd-backslash-escaped tildes and ignore standalone whitespace-bounded '~'.
    unescaped = re.sub(r"(?<!\\)(?:\\\\)*\\~", lambda m: " " * len(m.group(0)), seg)
    count = 0
    for m in re.finditer(r"(?<!~)~(?!~)", unescaped):
        pos = m.start()
        left_ws = pos == 0 or unescaped[pos - 1].isspace()
        right_ws = pos + 1 == len(unescaped) or unescaped[pos + 1].isspace()
        if left_ws and right_ws:
            continue
        count += 1
    return count


def scan_markdown_gfm_issues(text: str) -> list[str]:
    """Detect GFM single-tilde strikethrough pairs and single-level CommonMark punctuation-broken bold."""
    issues: list[str] = []
    fence_open_re = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})(.*)$")
    fence_close_re = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})[ \t]*$")
    table_sep_re = re.compile(
        r"^[ ]{0,3}(?:\|[ \t]*:?-{3,}:?[ \t]*\|[ \t]*|\|?[ \t]*:?-{3,}:?[ \t]*(?:\|[ \t]*:?-{3,}:?[ \t]*)+\|?[ \t]*)$"
    )
    hr_re = re.compile(r"^[ ]{0,3}([-*_])(?:\s*\1){2,}\s*$")
    heading_re = re.compile(r"^[ ]{0,3}#{1,6}(?:\s|$)")
    list_item_re = re.compile(r"^[ ]{0,3}(?:[-*+]|\d+[.)])\s+")
    blockquote_re = re.compile(r"^[ ]{0,3}>")
    bold_span_re = re.compile(r"(?<!\*)\*\*(?![\s*])(.+?)(?<![\s*])\*\*(?!\*)")

    in_fence = False
    fence_char = ""
    fence_len = 0
    lines_meta: list[tuple[int, str, bool]] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        if not in_fence:
            m_open = fence_open_re.match(line)
            if m_open:
                marker, info = m_open.group(1), m_open.group(2)
                if not (marker[0] == "`" and "`" in info):
                    in_fence = True
                    fence_char = marker[0]
                    fence_len = len(marker)
                    lines_meta.append((lineno, line, True))
                    continue
            lines_meta.append((lineno, line, False))
        else:
            m_close = fence_close_re.match(line)
            if m_close and m_close.group(1)[0] == fence_char and len(m_close.group(1)) >= fence_len:
                in_fence = False
                fence_char = ""
                fence_len = 0
            lines_meta.append((lineno, line, True))

    para_buf: list[tuple[int, str]] = []
    prev_was_table = False
    in_html_comment = False

    def flush_para() -> None:
        if not para_buf:
            return
        combined = " ".join(part for _, part in para_buf)
        if _count_active_single_tildes(combined) >= 2:
            issues.append(f"ERR_MD_GFM_TILDE: line {para_buf[0][0]}")
        para_buf.clear()

    total = len(lines_meta)
    for idx, (lineno, line, is_fence) in enumerate(lines_meta):
        if is_fence:
            flush_para()
            prev_was_table = False
            continue
        stripped = line.lstrip()
        if not stripped:
            flush_para()
            prev_was_table = False
            continue
        if (
            not para_buf
            and not prev_was_table
            and not in_html_comment
            and (line.startswith("    ") or line.startswith("\t"))
        ):
            continue

        cleaned = _mask_inline_code(line)
        visible_line, in_html_comment = _strip_html_comments(cleaned, in_html_comment)
        if not visible_line.strip():
            flush_para()
            prev_was_table = False
            continue
        tilde_line = _mask_link_destinations(visible_line)
        has_unescaped_pipe = bool(re.search(r"(?<!\\)\|", visible_line))
        next_is_sep = (
            idx + 1 < total
            and not lines_meta[idx + 1][2]
            and bool(table_sep_re.match(lines_meta[idx + 1][1]))
        )
        is_table_row = has_unescaped_pipe and (next_is_sep or prev_was_table)

        if is_table_row:
            flush_para()
            prev_was_table = True
            for cell in re.split(r"(?<!\\)\|", tilde_line):
                if _count_active_single_tildes(cell) >= 2:
                    issues.append(f"ERR_MD_GFM_TILDE: line {lineno}")
                    break
        else:
            prev_was_table = False
            if hr_re.match(line):
                flush_para()
            elif heading_re.match(line):
                flush_para()
                if _count_active_single_tildes(tilde_line) >= 2:
                    issues.append(f"ERR_MD_GFM_TILDE: line {lineno}")
            elif list_item_re.match(line) or blockquote_re.match(line):
                flush_para()
                para_buf.append((lineno, tilde_line))
            else:
                para_buf.append((lineno, tilde_line))

        for m in bold_span_re.finditer(visible_line):
            inner = m.group(1)
            start_pos = m.start()
            end_pos = m.end()
            closing_broken = (
                inner
                and _is_punct_or_symbol(inner[-1])
                and end_pos < len(visible_line)
                and _is_word_char(visible_line[end_pos])
            )
            opening_broken = (
                inner
                and _is_punct_or_symbol(inner[0])
                and start_pos > 0
                and _is_word_char(visible_line[start_pos - 1])
            )
            if closing_broken or opening_broken:
                issues.append(f"ERR_MD_BROKEN_BOLD: line {lineno}")
                break

    flush_para()
    return issues


def check_markdown_gfm_safety(
    repo_files: list[Path],
    errors: list[str],
    cache: dict[Path, str | None],
) -> None:
    for path in repo_files:
        if path.suffix.lower() != ".md":
            continue
        text = read_text_once(path, cache, errors, "ERR_MD_READ")
        if text is None:
            continue
        for issue in scan_markdown_gfm_issues(text):
            errors.append(f"{issue}: {rel_display(path)}")


def check_bundled_scanners(errors: list[str], strict_tracked: bool = False) -> bool:
    """Execute bundled script self-tests in isolated optimized mode and verify Git tracking."""
    bundled_scripts = (
        SKILLS_DIR / "game-engine-structure-scan" / "scripts" / "scan_game_structure.py",
        SKILLS_DIR / "jhf-kr-patch-guide" / "scripts" / "inspect_patch_state.py",
    )
    all_ok = True
    git_top = is_git_toplevel()
    for scanner in bundled_scripts:
        resolved = ensure_inside_root(scanner, errors)
        if resolved is None:
            all_ok = False
            continue
        if not resolved.is_file():
            errors.append(f"ERR_SCANNER_SELFTEST: missing scanner {rel_display(scanner)}")
            all_ok = False
            continue

        rel = rel_display(scanner)
        if git_top:
            try:
                track_proc = subprocess.run(
                    ["git", "ls-files", "--error-unmatch", rel],
                    cwd=ROOT,
                    capture_output=True,
                    check=False,
                )
                if track_proc.returncode != 0:
                    if strict_tracked:
                        errors.append(f"ERR_SCANNER_UNTRACKED: {rel} is not tracked by Git")
                        all_ok = False
                        continue
                    print(f"WARN_SCANNER_UNTRACKED: {rel} is not tracked by Git", file=sys.stderr)
            except OSError as exc:
                if strict_tracked:
                    errors.append(f"ERR_SCANNER_UNTRACKED: git tracking check failed for {rel}: {exc}")
                    all_ok = False
                    continue
        elif strict_tracked:
            errors.append(f"ERR_SCANNER_UNTRACKED: cannot verify Git tracking for {rel} outside Git toplevel")
            all_ok = False
            continue

        try:
            proc = subprocess.run(
                [sys.executable, "-I", "-B", "-O", "-X", "utf8", str(resolved), "--self-test"],
                cwd=ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=30,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            errors.append(f"ERR_SCANNER_SELFTEST: failed to execute {rel}: {exc}")
            all_ok = False
            continue
        if proc.returncode != 0 or (proc.stdout or "").strip() != "SELFTEST_OK":
            detail = (proc.stderr or proc.stdout or "").strip().splitlines()
            msg = detail[-1] if detail else f"exit={proc.returncode}"
            errors.append(f"ERR_SCANNER_SELFTEST: {rel} failed ({msg})")
            all_ok = False
    return all_ok


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate jhf-kr-patch skill repository integrity.")
    parser.add_argument(
        "--strict-tracked",
        action="store_true",
        help="Fail if required bundled scanners are not tracked by Git.",
    )
    args = parser.parse_args()

    errors: list[str] = []
    cache: dict[Path, str | None] = {}

    self_ok = run_self_tests(errors)
    scanner_ok = check_bundled_scanners(errors, strict_tracked=args.strict_tracked)
    skill_count = check_skills(errors, cache)
    ref_count, cross_count = check_references(errors, cache)
    manifest_count = check_manifests(errors, cache)
    extra_patterns = load_optional_local_patterns(errors)
    repo_files = collect_repo_files(errors)
    check_markdown_gfm_safety(repo_files, errors, cache)
    scanned_count, skipped_binary = check_hardcoded_paths_and_eof(
        repo_files, errors, cache, extra_patterns
    )

    if errors:
        print(f"FAIL: {len(errors)} error(s) found:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print(
        f"OK: skills={skill_count}, references={ref_count}, cross_refs={cross_count}, "
        f"manifests={manifest_count} (v{EXPECTED_VERSION}), scanned_files={scanned_count}, "
        f"skipped_binary={skipped_binary}, self_tests={'passed' if (self_ok and scanner_ok) else 'failed'}, "
        f"leaks=0, orphans=0, broken_refs=0"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
