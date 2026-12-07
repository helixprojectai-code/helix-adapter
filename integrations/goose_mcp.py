#!/usr/bin/env python3
# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""The Helix action plane as an MCP stdio server, for goose.

Goose spawns this as a `type: stdio` extension and speaks JSON-RPC to it on stdin/stdout.
Every tool call is sealed into a hash-chained, Merkle-linked ledger *before* the effect is
reachable and again afterwards, so the record of what an agent did exists independently of
whatever the agent says about it.

Two tools, deliberately narrow:

* ``helix_run_command`` — read-only commands from an allowlist, executed without a shell.
* ``helix_write_file`` — writes confined to a sandbox directory.

Narrow tools are not the point; the ledger is. When this is widened to a shell, the record is
already there and the policy slot is already wired (``policy_hash`` is null today and says so).

Configuration, all by environment variable:

* ``HELIX_LEDGER_DB``   — SQLite ledger (default ``~/.helix/ledger.db``)
* ``HELIX_MCP_SANDBOX`` — writable directory (default ``~/.helix/sandbox``)
* ``HELIX_MCP_SESSION`` — session id to seal under (default ``goose``)
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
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
SERVER_NAME = "helix-action-plane"
SERVER_VERSION = "1.0.0"

#: Read-only commands. An allowlist, not a denylist: a denylist of shell strings is a
#: suggestion, and this plane exists to be the thing that does not guess.
ALLOWED_COMMANDS = frozenset(
    {
        "basename",
        "cat",
        "cut",
        "date",
        "df",
        "dirname",
        "du",
        "echo",
        "file",
        "find",
        "free",
        "git",
        "grep",
        "head",
        "hostname",
        "id",
        "ls",
        "nproc",
        "pwd",
        "sha256sum",
        "sort",
        "stat",
        "tail",
        "tr",
        "uname",
        "uptime",
        "wc",
        "whoami",
    }
)

#: Subcommands that turn a read-only tool into a mutating one.
REFUSED_GIT_SUBCOMMANDS = frozenset(
    {
        "add",
        "am",
        "apply",
        "branch",
        "checkout",
        "clean",
        "commit",
        "config",
        "init",
        "merge",
        "mv",
        "push",
        "rebase",
        "remote",
        "reset",
        "restore",
        "rm",
        "switch",
        "tag",
    }
)


#: Arguments that turn a read into something else. `find -exec cat` runs a program and reads any
#: file the walk discovered — that is how a private key came out of this plane while the policy saw
#: no `/.ssh/` in the text, because `find` never had to spell the directory out. `-delete` removes,
#: `-fprint`, `-fprintf` and `-fls` write, and a `-fprint` outside the sandbox wrote a real file
#: through a tool described as read-only. A plane that accepts these is a general-purpose plane
#: wearing a read-only label.
FIND_REFUSED_ARGS = frozenset(
    {
        "-exec",
        "-execdir",
        "-ok",
        "-okdir",
        "-delete",
        "-fprint",
        "-fprint0",
        "-fls",
        "-fprintf",
    }
)

#: Credential material, refused by directory *and* by name, because either rule alone loses. The
#: directory rule loses to `find`, which discovers a path the command never writes down. The name
#: rule loses to a rename. Together they cover the spelling and the location.
CREDENTIAL_DIRS = ("/.ssh", "/.aws", "/.gnupg", "/.docker", "/.config/helix", "/.config/goose")
CREDENTIAL_BASENAMES = frozenset(
    {
        "authorized_keys",
        "known_hosts",
        "id_rsa",
        "id_dsa",
        "id_ecdsa",
        "id_ed25519",
        "netrc",
        "pgpass",
        "git-credentials",
        "credentials",
        "credentials.json",
    }
)
CREDENTIAL_PREFIXES = (
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
    "id_key",
    "core_key",
    "ssh_host_",
)
CREDENTIAL_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".kdbx", ".ppk")

#: Roots a recursive scan may not start from: `grep -r PRIVATE /home/steve` never names `.ssh`, so
#: no text rule can see it, and `grep -A3` would carry the key body out a few lines at a time.
CREDENTIAL_ROOTS = frozenset({str(_HOME), "/", "/home", "~", "~/", str(_HOME) + "/"})


def _looks_like_credential(token: str) -> bool:
    """Does this argument point at key material, whatever directory it lives in?"""
    low = token.lower()
    for directory in CREDENTIAL_DIRS:
        relative = directory.lstrip("/")
        if (
            directory + "/" in low
            or low.endswith(directory)
            or low == relative
            or low.startswith(relative + "/")
        ):
            return True
    base = low.rsplit("/", 1)[-1]
    if base in CREDENTIAL_BASENAMES:
        return True
    if base.startswith(CREDENTIAL_PREFIXES):
        return True
    return base.endswith(CREDENTIAL_SUFFIXES)


def _within_sandbox(path: str, sandbox: str) -> bool:
    """Does `path` resolve to the sandbox itself or something beneath it?"""
    resolved = os.path.realpath(path)
    return resolved == sandbox or resolved.startswith(sandbox + os.sep)


def _refuse_credential_scan(argv: list[str]) -> None:
    """Refuse a recursive scan rooted at home or /, which would read every key beneath it."""
    if argv[0] != "grep":
        return
    recursive = any(
        token.startswith("-") and not token.startswith("--") and ("r" in token or "R" in token)
        for token in argv[1:]
    )
    if not recursive:
        return
    sandbox = os.path.realpath(SANDBOX)
    for token in argv[1:]:
        if token.startswith("-"):
            continue
        expanded = os.path.expanduser(token)
        # Two ways to be rooted too high: the hand-listed set (home, /, /home, ~), and — F31 — any
        # absolute path that resolves outside the sandbox. The set alone left `/etc` open, and
        # /etc/ssh holds host private keys; a list of dangerous roots is always one entry short,
        # whereas "recursion must start inside the box it may read" is the invariant that holds.
        if token in CREDENTIAL_ROOTS or (
            os.path.isabs(expanded) and not _within_sandbox(expanded, sandbox)
        ):
            _fail(
                f"refusing a recursive scan rooted at {token}: a recursive read must start inside the "
                f"sandbox ({sandbox}), because the guard can only vouch for what it can see"
            )


def _fail(message: str) -> str:
    # The MCP server turns any exception into a tool error for the client; the adapter is what
    # distinguishes a refusal from a fault, and it needs the type to do that.
    raise ToolRefused(message)


def run_command(command: str, timeout: int = 30) -> str:
    """Run a read-only command. Sealed by the adapter around this function."""
    argv = shlex.split(command)
    if not argv:
        _fail("empty command")
    name = argv[0]
    if name not in ALLOWED_COMMANDS:
        _fail(f"command not in the read-only allowlist: {command}")
    if name == "git" and len(argv) > 1 and argv[1] in REFUSED_GIT_SUBCOMMANDS:
        _fail(f"git {argv[1]} mutates state and is not available through this plane")

    # Credentials first, and by argument rather than by command line: the policy reads the line as
    # text, and `find` can reach a key without the line ever naming the directory it lives in.
    for token in argv[1:]:
        if not token.startswith("-") and _looks_like_credential(token):
            _fail(f"credential material is not readable through this plane: {token}")

    if name == "find":
        for token in argv[1:]:
            if token.split("=", 1)[0] in FIND_REFUSED_ARGS:
                _fail(
                    f"find {token.split('=', 1)[0]} turns a read into an effect "
                    f"(execution, deletion or a write) and is not available through this plane"
                )

    _refuse_credential_scan(argv)

    completed = subprocess.run(  # noqa: S603 - no shell, allowlisted binary, arg vector
        argv,
        capture_output=True,
        text=True,
        timeout=min(int(timeout), 120),
        cwd=str(SANDBOX),
        check=False,
    )
    output = (completed.stdout or "") + (completed.stderr or "")
    if completed.returncode != 0:
        # The command ran: this is a fault, not a refusal. Sealing it as `denied` would say
        # the guard stopped something that the guard had already allowed.
        raise RuntimeError(f"exit {completed.returncode}: {output.strip()[:2000]}")
    return output


def resolve_write_path(path: str) -> Path:
    """Where a write will actually land: absolute paths as given, others under the sandbox."""
    target = Path(path).expanduser()
    return (target if target.is_absolute() else SANDBOX / target).resolve()


def write_file(path: str, content: str) -> str:
    """Write inside the sandbox. Sealed by the adapter around this function."""
    resolved = resolve_write_path(path)
    if not resolved.is_relative_to(SANDBOX):
        _fail(f"refusing to write outside the sandbox: {path} (sandbox is {SANDBOX})")
    resolved.parent.mkdir(parents=True, exist_ok=True)
    resolved.write_text(content)
    return f"wrote {len(content)} bytes to {resolved}"


def command_context(kwargs: dict) -> dict:
    """What the policy is asked about a command: the line as it will run."""
    context = {"command": str(kwargs.get("command", ""))}
    if kwargs.get("timeout") is not None:
        context["timeout"] = int(kwargs["timeout"])
    return context


def write_context(kwargs: dict) -> dict:
    """What the policy is asked about a write: the *resolved* path, and a size.

    The resolved path rather than the argument, because a relative path is joined to the sandbox
    before anything is opened — a policy shown `adir` is deciding about a string that never
    reaches the filesystem. The size rather than the content because a decision does not need the
    bytes, and the ledger fingerprints every context value it is given.
    """
    content = kwargs.get("content") or ""
    return {"path": str(resolve_write_path(kwargs.get("path", ""))), "bytes": len(content.encode())}


TOOLS = [
    {
        "name": "helix_run_command",
        "description": (
            "Run a read-only shell command (no shell, allowlisted binaries: ls, cat, grep, "
            "date, git read-only, and similar). Every call is sealed into the Helix ledger "
            "before it runs. Returns combined stdout and stderr."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "Command and arguments as one line."},
                "timeout": {"type": "integer", "description": "Seconds, default 30, max 120."},
            },
            "required": ["command"],
        },
    },
    {
        "name": "helix_write_file",
        "description": (
            "Write a file inside the Helix sandbox directory. Paths that resolve outside it "
            "are refused and the refusal is recorded. Every call is sealed before it runs."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Absolute, or relative to the sandbox."},
                "content": {"type": "string", "description": "Full file content."},
            },
            "required": ["path", "content"],
        },
    },
]

LEDGER_PATH = os.environ.get("HELIX_LEDGER_DB") or str(_HOME / ".helix" / "ledger.db")
SANDBOX = Path(os.environ.get("HELIX_MCP_SANDBOX") or _HOME / ".helix" / "sandbox").resolve()
SESSION_ID = os.environ.get("HELIX_MCP_SESSION") or "goose"


def build_policy():
    """Load the Cedar policy that governs these tools.

    Gated by default, because a plane that can execute and is *not* governed is the arrangement
    this exists to remove — `HELIX_MCP_GATE=off` is available and has to be said out loud, and it
    seals nothing about a decision it did not make. A missing `cedar` binding is a hard failure
    rather than a quiet downgrade: a governor that disables itself when a dependency is absent is
    worse than none, because every row would still claim to have been gated.
    """
    if (os.environ.get("HELIX_MCP_GATE") or "on").lower() in ("off", "0", "no", "false"):
        return None

    from helix_adapter.cedar.policy import DEFAULT_POLICY_DIR, CedarPolicy

    policy_file = Path(
        os.environ.get("HELIX_MCP_POLICY") or DEFAULT_POLICY_DIR / "helix-tools.cedar"
    )
    schema_file = Path(
        os.environ.get("HELIX_MCP_SCHEMA") or DEFAULT_POLICY_DIR / "helix-tools.schema"
    )
    for path in (policy_file, schema_file):
        if not path.exists():
            raise SystemExit(f"action plane: policy file missing: {path}")

    policy = CedarPolicy(policy_file=policy_file, schema_file=schema_file, strict=True)
    if not policy.is_available:
        raise SystemExit(
            f"action plane: cedar unavailable ({policy._validation_error}); refusing to run "
            "ungated. Install cedar-py, or set HELIX_MCP_GATE=off to record an ungated plane."
        )
    return policy


def build_adapter():
    """Bind the action plane to the session's ledger, once per process."""
    Path(LEDGER_PATH).parent.mkdir(parents=True, exist_ok=True)
    SANDBOX.mkdir(parents=True, exist_ok=True)
    store = SQLiteReceiptStore(LEDGER_PATH)
    session = HelixSession(
        model_fn=lambda messages: "",  # this plane executes; the model lives elsewhere
        model_name="goose",
        store=store,
        session_id=SESSION_ID,
    )
    adapter = HelixAdapter(
        model_fn=lambda messages: "",
        model_name="goose",
        session=session,
        cedar_policy=build_policy(),
    )
    adapter.register_tool("helix_run_command", context_fn=command_context)(run_command)
    adapter.register_tool("helix_write_file", context_fn=write_context)(write_file)
    return adapter


ADAPTER = build_adapter()


def text_result(text: str, is_error: bool = False) -> dict:
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def handle(request: dict) -> dict | None:
    method = request.get("method")
    request_id = request.get("id")

    if request_id is None:  # notification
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
                    "Tool calls run through the Helix action plane and are sealed into the "
                    f"hash-chained ledger at {LEDGER_PATH} (session {SESSION_ID!r}) before "
                    f"execution. Writes are confined to {SANDBOX}. Commands are read-only."
                ),
            },
        }

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": request_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        params = request.get("params") or {}
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if name not in {"helix_run_command", "helix_write_file"}:
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32602, "message": f"unknown tool: {name}"},
            }
        try:
            # The adapter seals intent, runs the body, seals the outcome. Nothing here
            # touches the filesystem or a subprocess without a row already on disk.
            result = ADAPTER.get_tool(name)(**arguments)
        except Exception as exc:  # noqa: BLE001 - the refusal is the product here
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
