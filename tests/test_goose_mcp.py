# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""The action plane as an MCP server, driven over stdio the way goose drives it.

Goose spawns a `type: stdio` extension as a child and speaks JSON-RPC to it. These tests
spawn the server the same way and speak the same protocol — no importing the handler
functions and calling them directly, because a tool that is never reachable over the wire is
exactly the failure this integration exists to rule out.

What is asserted:

* the handshake works and the tools are listed (goose refuses an extension that fails here);
* a tool call executes and leaves a paired intent/outcome in the ledger;
* the ledger verifies — chain, typed Merkle leaves and the health report all agree;
* a refused action is recorded as a refusal rather than vanishing;
* an unknown tool is a protocol error and writes nothing.
"""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from helix_adapter.health import check_ledger
from helix_adapter.receipt import verify_chain
from helix_adapter.store import SQLiteReceiptStore

SERVER = Path(__file__).resolve().parents[1] / "integrations" / "goose_mcp.py"
SRC = Path(__file__).resolve().parents[1] / "src"
POLICY_DIR = SRC / "helix_adapter" / "cedar" / "policies"


def armed_policy_hash() -> str:
    """The hash of the shipped tool policy — what every sealed row should carry."""
    from helix_adapter.cedar.policy import CedarPolicy

    return CedarPolicy(
        policy_file=POLICY_DIR / "helix-tools.cedar",
        schema_file=POLICY_DIR / "helix-tools.schema",
    ).policy_hash


@pytest.fixture
def plane_sandbox():
    """A sandbox outside the Hermes home, because the armed policy refuses writes under it.

    pytest's `tmp_path` lives under `~/.hermes` on this host, and the policy forbids writes there
    — correctly: that tree holds the agent's own configuration, skills and cron entries, and a
    plane that can rewrite its own governance is not governed by it.
    """
    # dir="/tmp" explicitly: TMPDIR points into ~/.hermes here, and the whole point is to be
    # outside the tree the policy protects.
    root = Path(tempfile.mkdtemp(prefix="helix-plane-", dir="/tmp"))
    sandbox = root / ".helix" / "sandbox"
    sandbox.mkdir(parents=True)
    try:
        yield sandbox
    finally:
        shutil.rmtree(root, ignore_errors=True)


def speak(ledger: Path, sandbox: Path, requests: list[dict], timeout: int = 30) -> list[dict]:
    """Spawn the server, drive the handshake, return every JSON-RPC response in order."""
    lines = (
        [
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": "init",
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {},
                        "clientInfo": {"name": "test", "version": "1"},
                    },
                }
            ),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        ]
        + [json.dumps(request) for request in requests]
        + [
            json.dumps({"jsonrpc": "2.0", "id": "bye", "method": "shutdown"}),
        ]
    )

    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "PYTHONPATH": str(SRC),
        "HELIX_LEDGER_DB": str(ledger),
        "HELIX_MCP_SANDBOX": str(sandbox),
        "HELIX_MCP_SESSION": "goose-test",
    }
    completed = subprocess.run(
        [sys.executable, str(SERVER)],
        input="\n".join(lines) + "\n",
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
    )
    responses = []
    for line in completed.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        responses.append(json.loads(line))
    if completed.returncode not in (0, None) and not responses:
        raise AssertionError(f"server died: rc={completed.returncode} stderr={completed.stderr}")
    return responses


def by_id(responses: list[dict], request_id) -> dict:
    for response in responses:
        if response.get("id") == request_id:
            return response
    raise AssertionError(f"no response for id {request_id} in {responses}")


def rows(ledger: Path) -> list[dict]:
    store = SQLiteReceiptStore(str(ledger))
    return store.get_session("goose-test")


def test_the_handshake_lists_the_sealed_tools(tmp_path, plane_sandbox):
    ledger = tmp_path / "ledger.db"
    sandbox = plane_sandbox

    responses = speak(
        ledger,
        sandbox,
        [{"jsonrpc": "2.0", "id": "list", "method": "tools/list", "params": {}}],
    )

    hello = by_id(responses, "init")
    assert hello["result"]["serverInfo"]["name"], "a server without a name fails goose's init"
    assert "tools" in hello["result"]["capabilities"]

    listing = by_id(responses, "list")["result"]["tools"]
    names = {tool["name"] for tool in listing}
    assert names == {"helix_run_command", "helix_write_file"}
    for tool in listing:
        assert tool["description"], f"{tool['name']} has no description for the model to choose on"
        assert tool["inputSchema"]["type"] == "object"


def test_a_tool_call_executes_and_is_sealed_twice(tmp_path, plane_sandbox):
    ledger = tmp_path / "ledger.db"
    sandbox = plane_sandbox

    responses = speak(
        ledger,
        sandbox,
        [
            {
                "jsonrpc": "2.0",
                "id": "call",
                "method": "tools/call",
                "params": {
                    "name": "helix_run_command",
                    "arguments": {"command": "echo sealed-through-the-action-plane"},
                },
            }
        ],
    )

    result = by_id(responses, "call")["result"]
    assert result.get("isError") is not True
    assert "sealed-through-the-action-plane" in result["content"][0]["text"]

    sealed = rows(ledger)
    assert [row["leaf_type"] for row in sealed] == ["action_intent", "action_outcome"]
    assert [row["verdict"] for row in sealed] == ["proposed", "executed"]
    assert sealed[0]["action_id"] == sealed[1]["action_id"], "intent and outcome must pair by id"
    assert (
        sealed[0]["policy_hash"] == armed_policy_hash()
    ), "the record must name the policy the action was gated by"
    assert verify_chain(sealed), "the ledger the server wrote must replay"

    report = check_ledger(SQLiteReceiptStore(str(ledger)))
    assert report["healthy"] is True
    assert report["sessions"][0]["merkle_ok"] is True


def test_a_write_lands_inside_the_sandbox_and_is_sealed(tmp_path, plane_sandbox):
    ledger = tmp_path / "ledger.db"
    sandbox = plane_sandbox

    responses = speak(
        ledger,
        sandbox,
        [
            {
                "jsonrpc": "2.0",
                "id": "write",
                "method": "tools/call",
                "params": {
                    "name": "helix_write_file",
                    "arguments": {"path": str(sandbox / "note.txt"), "content": "written by goose"},
                },
            }
        ],
    )

    assert by_id(responses, "write")["result"].get("isError") is not True
    assert (sandbox / "note.txt").read_text() == "written by goose"
    assert [row["verdict"] for row in rows(ledger)] == ["proposed", "executed"]


def test_a_refused_action_is_recorded_as_a_refusal(tmp_path, plane_sandbox):
    """A write outside the sandbox must exist in the ledger as refused, not as an absence."""
    ledger = tmp_path / "ledger.db"
    sandbox = plane_sandbox

    responses = speak(
        ledger,
        sandbox,
        [
            {
                "jsonrpc": "2.0",
                "id": "escape",
                "method": "tools/call",
                "params": {
                    "name": "helix_write_file",
                    "arguments": {"path": "/etc/passwd", "content": "nope"},
                },
            }
        ],
    )

    result = by_id(responses, "escape")["result"]
    assert result["isError"] is True, "the tool must refuse, not silently succeed"

    sealed = rows(ledger)
    assert [row["leaf_type"] for row in sealed] == ["action_intent", "action_outcome"]
    # A refusal is a decision, not a malfunction: `denied`, so a reader can tell it apart from a
    # tool that broke.
    assert sealed[-1]["verdict"] == "denied"
    reason = sealed[-1]["reason"] or ""
    assert "/etc/passwd" in reason, "the record should name what was refused"
    # And it should say who refused: the policy, before the tool ever ran. The tool's own guard
    # is still there as defence in depth, but the authority is the policy, so a reader can see
    # which rule produced the decision without having to know the tool's source.
    assert (
        "Cedar policy" in reason
    ), f"the denial should name the policy, not just a guard: {reason}"
    assert sealed[-1]["policy_hash"] == armed_policy_hash()


def test_an_unknown_tool_is_a_protocol_error_and_writes_nothing(tmp_path, plane_sandbox):
    ledger = tmp_path / "ledger.db"
    sandbox = plane_sandbox

    responses = speak(
        ledger,
        sandbox,
        [
            {
                "jsonrpc": "2.0",
                "id": "ghost",
                "method": "tools/call",
                "params": {"name": "not_a_tool", "arguments": {}},
            }
        ],
    )

    response = by_id(responses, "ghost")
    assert "error" in response
    assert rows(ledger) == [], "a call that never reached a tool must not fabricate a ledger entry"


def test_the_ledger_survives_the_server_exiting(tmp_path, plane_sandbox):
    """Each call is a fresh process; the journal must rebuild from what is already stored."""
    ledger = tmp_path / "ledger.db"
    sandbox = plane_sandbox

    request = {
        "jsonrpc": "2.0",
        "id": "call",
        "method": "tools/call",
        "params": {"name": "helix_run_command", "arguments": {"command": "echo one"}},
    }
    speak(ledger, sandbox, [request])
    speak(ledger, sandbox, [dict(request, id="call2")])

    sealed = rows(ledger)
    assert [row["seq"] for row in sealed] == [0, 1, 2, 3], "sequence must continue across processes"
    assert verify_chain(sealed), "a second process must chain onto the first, not restart"
    assert check_ledger(SQLiteReceiptStore(str(ledger)))["sessions"][0]["merkle_ok"] is True


def test_the_server_reports_its_ledger_location(tmp_path, plane_sandbox):
    """Operators need to know which file to point the health check at."""
    ledger = tmp_path / "ledger.db"
    sandbox = plane_sandbox

    responses = speak(ledger, sandbox, [])
    instructions = by_id(responses, "init")["result"].get("instructions", "")
    assert str(ledger) in instructions


@pytest.mark.parametrize("command", ["rm -rf /", "dd if=/dev/zero of=/dev/sda"])
def test_a_destructive_command_is_refused_by_default(tmp_path, command):
    """Policy v1 is an allowlist. Anything not visibly read-only is refused and recorded."""
    ledger = tmp_path / "ledger.db"
    sandbox = plane_sandbox

    responses = speak(
        ledger,
        sandbox,
        [
            {
                "jsonrpc": "2.0",
                "id": "bad",
                "method": "tools/call",
                "params": {"name": "helix_run_command", "arguments": {"command": command}},
            }
        ],
    )

    assert by_id(responses, "bad")["result"]["isError"] is True
    assert [row["verdict"] for row in rows(ledger)] == [
        "proposed",
        "denied",
    ], "a command outside the allowlist is a guard refusal, not a fault"


def test_a_tool_that_breaks_is_sealed_as_failed_not_denied(tmp_path, plane_sandbox):
    """A fault and a refusal must not read the same in the ledger.

    Writing over a directory is not something the guard blocks — the guard allows the path
    and the filesystem refuses it. That is a malfunction, and it seals as `failed`.
    """
    ledger = tmp_path / "ledger.db"
    sandbox = plane_sandbox
    (sandbox / "adir").mkdir()

    responses = speak(
        ledger,
        sandbox,
        [
            {
                "jsonrpc": "2.0",
                "id": "fault",
                "method": "tools/call",
                "params": {
                    "name": "helix_write_file",
                    "arguments": {"path": "adir", "content": "nope"},
                },
            }
        ],
    )

    assert by_id(responses, "fault")["result"]["isError"] is True
    assert [row["verdict"] for row in rows(ledger)] == ["proposed", "failed"]
    assert "refused" not in (rows(ledger)[-1]["reason"] or "")
