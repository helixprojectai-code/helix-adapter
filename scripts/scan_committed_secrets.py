#!/usr/bin/env python3
# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0
"""Refuse to let a credential reach a commit.

Why this file exists: on 2026-02-14 three ed25519 private keys were committed to a public repo by a
provisioning script that wrote them into `keys/` inside the working tree, and on 2026-04-06 a
44-character gate key was hardcoded in three scripts of another public repo. Both lived in history
for months; rotation, not deletion, was the remedy (see `issues/credential-sweep-2026-12-11.md`).
The runtime guard (`tests/test_credential_guard.py`) stops an agent *reading* key material. This
stops a human or an agent *committing* it.

Usage
    python3 scripts/scan_committed_secrets.py --staged     # what the next commit would contain
    python3 scripts/scan_committed_secrets.py --tracked    # the whole tracked tree (CI)
    python3 scripts/scan_committed_secrets.py PATH [PATH]  # these files

Exit status: 0 clean, 1 hit, 2 usage error. Values are never printed — a hit is reported by rule,
line, length and `sha256[:8]`, because a scanner that echoes the secret into a terminal or a CI log
is a second leak.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
from pathlib import Path

RULES: list[tuple[str, re.Pattern[str]]] = [
    # split so this scanner's own source does not contain the header it looks for
    (
        "private-key-block",
        re.compile("-----" + "BEGIN (?:[A-Z0-9 ]+ )?PRIVATE " + "KEY-----"),
    ),
    ("sk-token", re.compile(r"\bsk-[A-Za-z0-9_\-]{24,}")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("github-token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{60,})\b")),
    ("slack-token", re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}")),
    ("aws-access-key-id", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("jwt", re.compile(r"\bey[A-Za-z0-9_\-]{10,}\.ey[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}")),
    ("bearer-literal", re.compile(r"Bearer\s+(?!\$|<|\{)[A-Za-z0-9._\-]{20,}")),
    (
        "assigned-key-literal",
        re.compile(
            r"""(?i)\b[A-Z0-9_]*(?:KEY|SECRET|TOKEN|PASSWORD)[A-Z0-9_]*\s*[:=]\s*["']"""
            r"""([A-Za-z0-9+/=._\-]{32,})["']"""
        ),
    ),
]

# Shapes that are documentation, not credentials. Applied to the matched value only, so a real key
# on a line that happens to say "test" is still reported.
PLACEHOLDER = re.compile(
    r"(?i)(example|placeholder|your[-_ ]?|redacted|dummy|fake|changeme|xxxx|\.\.\.|…|\{\{|<[a-z_]+>|^\$)"
)
MAX_BYTES = 2_000_000  # a credential is never 2 MB in; skip the rest to keep the hook instant
SKIP_DIRS = {".git", ".venv", "node_modules", "__pycache__", ".pytest_cache", ".ruff_cache"}


def _digit(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", "replace")).hexdigest()[:8]


def scan_text(text: str) -> list[dict[str, object]]:
    """Every rule match in `text`, with the value reduced to its length and hash."""
    hits: list[dict[str, object]] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if "-----" + "BEGIN" in line and "PRIVATE " + "KEY-----" in line:
            hits.append({"rule": "private-key-block", "line": lineno, "value": line.strip()})
        for rule, rx in RULES:
            if rule == "private-key-block":
                continue  # handled above, the header line is the whole match
            for m in rx.finditer(line):
                value = m.group(m.lastindex or 0)
                if PLACEHOLDER.search(value):
                    continue
                if len(set(value)) < 6:  # "aaaaaaaa…" is a test fixture, not a key
                    continue
                hits.append({"rule": rule, "line": lineno, "value": value})
    return hits


ALLOW_FILE = ".credential-scan-allow"


def load_allow(root: Path) -> set[tuple[str, str, str]]:
    """Exemptions: `path rule sha256[:8] reason`, one per line.

    Keyed on the value's hash on purpose — edit the fixture and the exemption stops applying, so an
    allowlist entry cannot quietly become a hole for a real key later.
    """
    allow: set[tuple[str, str, str]] = set()
    path = root / ALLOW_FILE
    if not path.is_file():
        return allow
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 3)
        if len(parts) >= 3:
            allow.add((parts[0], parts[1], parts[2]))
    return allow


def report(
    name: str, hits: list[dict[str, object]], allow: set[tuple[str, str, str]] | None = None
) -> int:
    allow = allow or set()
    key = name.split(":", 1)[1] if name.startswith("staged:") else name
    total = 0
    for h in hits:
        value = str(h["value"])
        digest = _digit(value)
        if (key, str(h["rule"]), digest) in allow:
            continue
        print(f"{name}:{h['line']}  {h['rule']}  sha256:{digest}  len:{len(value)}")
        total += 1
    return total


def scan_path(path: Path, allow: set[tuple[str, str, str]], name: str | None = None) -> int:
    try:
        data = path.read_bytes()[:MAX_BYTES]
    except OSError:
        return 0
    if b"\0" in data[:4096]:  # binary
        return 0
    return report(name or str(path), scan_text(data.decode("utf-8", "replace")), allow)


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], capture_output=True, check=False).stdout


def scan_git(mode: str, allow: set[tuple[str, str, str]]) -> int:
    if mode == "--staged":
        names = git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").split(b"\0")
        total = 0
        for raw in names:
            if not raw:
                continue
            name = raw.decode("utf-8", "replace")
            if any(part in SKIP_DIRS for part in Path(name).parts):
                continue
            blob = git("show", f":{name}")[:MAX_BYTES]
            if b"\0" in blob[:4096]:
                continue
            total += report(f"staged:{name}", scan_text(blob.decode("utf-8", "replace")), allow)
        return total
    total = 0
    for raw in git("ls-files", "-z").split(b"\0"):
        if not raw:
            continue
        path = Path(raw.decode("utf-8", "replace"))
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        total += scan_path(path, allow)
    return total


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Scan for committed credentials (values never printed).")
    ap.add_argument("paths", nargs="*", help="files to scan")
    ap.add_argument("--staged", action="store_true", help="scan the staged blobs (pre-commit hook)")
    ap.add_argument("--tracked", action="store_true", help="scan every tracked file (CI)")
    ap.add_argument("--quiet", action="store_true", help="print nothing when clean")
    args = ap.parse_args(argv)

    root = Path(__file__).resolve().parents[1]
    allow = load_allow(root)
    if args.staged:
        total = scan_git("--staged", allow)
    elif args.tracked:
        total = scan_git("--tracked", allow)
    elif args.paths:
        total = sum(scan_path(Path(p), allow) for p in args.paths)
    else:
        ap.print_usage(sys.stderr)
        print("nothing to scan: pass --staged, --tracked or a path", file=sys.stderr)
        return 2

    if total:
        print(
            f"\n{total} credential-shaped value(s) found. Take the value out of the file and read it "
            "from the environment. If it was ever pushed, deleting it is not the fix — rotate it "
            "first: see issues/credential-sweep-2026-12-11.md.",
            file=sys.stderr,
        )
        return 1
    if not args.quiet:
        print("credential scan: clean")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
