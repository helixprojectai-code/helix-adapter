#!/usr/bin/env python3
# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""read_repo — repo reads for judge-delegated research, sealed into the same ledger as the rest.

This tool existed before the action plane and, unlike it, minted no receipt: a read that reaches
into the lattice and the adapters was the one agent action with no row on disk. The ledger's claim
is that the record exists independently of what the agent says about it — an unrecorded channel
weakens that claim for every tool, not just its own.

So reads are sealed the same way: intent before the file is opened, outcome after, hash-chained
into the session's ledger. A refusal is sealed too, with the reason, because "the guard stopped it"
is exactly the kind of thing that should not rely on memory.

Two deliberate differences from the action plane:

* the tool is confined to ``HELIX_REPO_ROOT`` (default ``~/helix/repos``) by ``realpath`` rather
  than by text, so a symlink planted inside the tree cannot point a read at a key;
* it still mints no execution: no shell, no subprocess, no writes. It reads bytes and returns them.

The Cedar policy sees the **resolved** path, and only a path that already passed the confinement
check can reach it — which is why the permit is unconditional on path. Cedar cannot compare one
context string against another, so confinement lives in code where ``realpath`` exists, and the
policy's job here is the credential forbids and the deny-by-default action list.

Environment:
  HELIX_LEDGER_DB      — SQLite ledger (default ~/.helix/ledger.db)
  HELIX_REPO_ROOT      — the only tree this tool reads (default ~/helix/repos)
  HELIX_REPO_SESSION   — session id to seal under (default "read_repo")
  HELIX_REPO_MAX_BYTES — per-read cap (default 200000)
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

_HOME = Path.home()
for _candidate in (
    _HOME / "helix" / "pkg",
    _HOME / "helix" / "repos" / "helix-adapter" / "src",
):
    if (_candidate / "helix_adapter").is_dir():
        sys.path.insert(0, str(_candidate))
        break

from helix_adapter.adapter import HelixAdapter, ToolRefused  # noqa: E402
from helix_adapter.session import HelixSession  # noqa: E402
from helix_adapter.store import SQLiteReceiptStore  # noqa: E402

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "read_repo"
SERVER_VERSION = "2.0.1"

ROOT = Path(os.environ.get("HELIX_REPO_ROOT") or _HOME / "helix" / "repos").expanduser().resolve()
LEDGER_PATH = os.environ.get("HELIX_LEDGER_DB") or str(_HOME / ".helix" / "ledger.db")
SESSION_ID = os.environ.get("HELIX_REPO_SESSION") or "read_repo"
MAX_BYTES = int(os.environ.get("HELIX_REPO_MAX_BYTES") or 200_000)

#: Belt, not the primary constraint — the primary constraint is the confinement below. A read of
#: key material is refused by name wherever the tree happens to point.
CREDENTIAL_MARKERS = (
    "/.ssh/",
    "/.aws/",
    "/.gnupg/",
    "id_rsa",
    "id_ed25519",
    "id_ecdsa",
    "id_dsa",
    ".pem",
    "authorized_keys",
    ".netrc",
    ".git-credentials",
)


def _fail(message: str) -> str:
    raise ToolRefused(message)


def _resolved_under_root(path: str) -> Path | None:
    """The real path of a file under ROOT; refuses an escape, a missing file, or a key."""
    if not isinstance(path, str) or not path.strip():
        _fail("path is required")
    candidate = Path(os.path.abspath(os.path.join(ROOT, path.lstrip("/"))))
    real = candidate.resolve()
    if real != ROOT and ROOT not in real.parents:
        _fail(f"path escapes {ROOT}")
    if not real.is_file():
        _fail(f"not a file under {ROOT}: {path}")
    lowered = str(real).lower()
    if any(marker in lowered for marker in CREDENTIAL_MARKERS):
        _fail(f"credential material is not readable through this tool: {path}")
    return real


def read_repo_file(path: str) -> str:
    """Read one file. Sealed by the adapter around this call, like every action-plane tool."""
    real = _resolved_under_root(path)
    assert real is not None  # _fail raises otherwise, but the type checker wants the narrowing
    size = real.stat().st_size
    text = real.read_text(errors="replace")[:MAX_BYTES]
    if size > MAX_BYTES:
        return text + f"\n\n[truncated: {size} bytes on disk, {MAX_BYTES} returned]"
    return text


def repo_context(kwargs: dict) -> dict:
    """What the policy is asked about a read: the *resolved* path, never the argument as typed.

    A relative path is joined to ROOT and a symlink is followed before the policy sees it, so a
    permit can never be granted for a string that resolves somewhere else.
    """
    raw = str(kwargs.get("path", ""))
    try:
        return {"path": str(_resolved_under_root(raw))}
    except ToolRefused:
        # Refused before the policy: seal the refusal against the argument as typed.
        return {"path": raw}


def build_policy():
    """Deny-by-default: only this action is permitted at all, and key material is forbidden."""
    from helix_adapter.cedar.policy import DEFAULT_POLICY_DIR, CedarPolicy

    policy_file = Path(
        os.environ.get("HELIX_REPO_POLICY") or DEFAULT_POLICY_DIR / "helix-tools.cedar"
    )
    schema_file = Path(
        os.environ.get("HELIX_REPO_SCHEMA") or DEFAULT_POLICY_DIR / "helix-tools.schema"
    )
    for candidate in (policy_file, schema_file):
        if not candidate.exists():
            raise SystemExit(f"read_repo: policy file missing: {candidate}")
    policy = CedarPolicy(policy_file=policy_file, schema_file=schema_file, strict=True)
    if not policy.is_available:
        raise SystemExit(
            f"read_repo: cedar unavailable ({policy._validation_error}); refusing to read "
            "ungated, because an ungated read is the channel this replaced"
        )
    return policy


def build_adapter() -> HelixAdapter:
    Path(LEDGER_PATH).parent.mkdir(parents=True, exist_ok=True)
    store = SQLiteReceiptStore(LEDGER_PATH)
    session = HelixSession(
        model_fn=lambda messages: "",
        model_name="read_repo",
        store=store,
        session_id=SESSION_ID,
    )
    adapter = HelixAdapter(
        model_fn=lambda messages: "",
        model_name="read_repo",
        session=session,
        cedar_policy=build_policy(),
    )
    adapter.register_tool("read_repo_file", context_fn=repo_context)(read_repo_file)
    return adapter


TOOLS = [
    {
        "name": "read_repo_file",
        "description": (
            f"Read a file under {ROOT} (read-only, path-constrained, every read sealed into the "
            "Helix ledger). Use for lattice, HELIX-CORE, helix-adapter and other repo files."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": f"Path relative to {ROOT}, e.g. lattice/WAKE_UP.md",
                }
            },
            "required": ["path"],
        },
    }
]

ADAPTER = build_adapter()


def text_result(text: str, is_error: bool = False) -> dict:
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def handle(request: dict) -> dict | None:
    method = request.get("method")
    request_id = request.get("id")
    if request_id is None:
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "instructions": (
                    f"Reads are confined to {ROOT} and sealed into the hash-chained ledger at "
                    f"{LEDGER_PATH} (session {SESSION_ID!r}) before the file is opened."
                ),
            },
        }

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": request_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        params = request.get("params") or {}
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if name != "read_repo_file":
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32602, "message": f"unknown tool: {name}"},
            }
        try:
            result = ADAPTER.get_tool(name)(**arguments)
        except Exception as exc:  # noqa: BLE001 - a refusal is a sealed outcome, not a crash
            return {"jsonrpc": "2.0", "id": request_id, "result": text_result(str(exc), True)}
        return {"jsonrpc": "2.0", "id": request_id, "result": text_result(str(result))}

    if method == "ping":
        return {"jsonrpc": "2.0", "id": request_id, "result": {}}

    if method == "shutdown":
        return {"jsonrpc": "2.0", "id": request_id, "result": None}

    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": -32601, "message": f"method not found: {method}"},
    }


def main() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            print(
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": None,
                        "error": {"code": -32700, "message": "parse error"},
                    }
                ),
                flush=True,
            )
            continue
        response = handle(request)
        if response is not None:
            print(json.dumps(response), flush=True)
        if request.get("method") == "shutdown":
            return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
