#!/usr/bin/env python3
"""Validate commit message format against Conventional Commits rules.

Allowed format:
  <type>[(<scope>)][!]: <subject>

Allowed types: feat|fix|docs|chore|refactor|test|perf|build|ci|style|revert
Scope: optional, ASCII alphanumeric and . _ / - tokens only
Subject: non-empty after single space; leading whitespace is rejected
"""

import re
import sys

CONVENTIONAL_PATTERN = re.compile(
    r"(feat|fix|docs|chore|refactor|test|perf|build|ci|style|revert)"
    r"(\([A-Za-z0-9._/-]+\))?"
    r"!?: (\S.*)",
    re.UNICODE,
)

# Restrict auto-generated exceptions to standard Git commit templates with visible text.
AUTO_GENERATED_PATTERN = re.compile(
    r"(Merge (?:branch|branches|commit|pull request|remote-tracking branch(?:es)?|tag) \S.*"
    r"|(?:Revert|Reapply) \"\S.*\""
    r"|(?:fixup|squash|amend)! \S.*)",
    re.UNICODE,
)

INVISIBLE_CHARS = "\u200b\u200c\u200d\ufeff"

FORMAT_ERROR_MESSAGE = (
    "ERR_COMMIT_MSG_FORMAT: expected <type>[(<scope>)][!]: <subject> "
    "(types: feat|fix|docs|chore|refactor|test|perf|build|ci|style|revert; "
    "scope: ASCII [A-Za-z0-9._/-])."
)


def main() -> int:
    # pre-commit passes the COMMIT_EDITMSG file path during the commit-msg stage.
    if len(sys.argv) < 2:
        print("ERR_COMMIT_MSG_ARGS: usage: check_commit_msg.py <commit-msg-file>", file=sys.stderr)
        return 1

    commit_msg_file = sys.argv[1]
    try:
        with open(commit_msg_file, encoding="utf-8-sig") as f:
            content = f.read()
    except (OSError, UnicodeDecodeError) as exc:
        print(f"ERR_COMMIT_MSG_READ: failed to read commit message file ({type(exc).__name__})", file=sys.stderr)
        return 1

    # Inspect only the first non-comment line without stripping leading spaces on the subject itself.
    subject_line = ""
    for line in content.splitlines():
        if not line.strip():
            continue
        if line.lstrip().startswith("#"):
            continue
        subject_line = line.rstrip("\r\n")
        break

    if not subject_line:
        print("ERR_COMMIT_MSG_EMPTY: commit message is empty", file=sys.stderr)
        return 1

    visible = "".join(ch for ch in subject_line if ch not in INVISIBLE_CHARS and not ch.isspace())
    if not visible:
        print("ERR_COMMIT_MSG_EMPTY: commit message contains no visible characters", file=sys.stderr)
        return 1

    if AUTO_GENERATED_PATTERN.fullmatch(subject_line):
        return 0

    match = CONVENTIONAL_PATTERN.fullmatch(subject_line)
    if match:
        subj_visible = "".join(ch for ch in match.group(3) if ch not in INVISIBLE_CHARS and not ch.isspace())
        if subj_visible:
            return 0

    print(FORMAT_ERROR_MESSAGE, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
