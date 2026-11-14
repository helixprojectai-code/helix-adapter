# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""Two processes, one session, one ledger.

The in-process ``threading.Lock`` in the adapter serialises threads. Goose does not run one
thread: it spawns a process per session, and the sidecar serves several. Two processes holding
independent in-memory chain heads can allocate the same ``seq`` and chain from the same parent
— the fork signature — with neither of them noticing.

These tests make that case explicit.
"""

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from helix_adapter.health import check_ledger
from helix_adapter.receipt import verify_chain
from helix_adapter.store import SQLiteReceiptStore

SERVER = Path(__file__).resolve().parents[1] / "integrations" / "goose_mcp.py"
SRC = Path(__file__).resolve().parents[1] / "src"


def drive(ledger: Path, sandbox: Path, session: str, calls: int) -> str:
    requests = [
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": f"call-{index}",
                "method": "tools/call",
                "params": {
                    "name": "helix_run_command",
                    "arguments": {"command": f"echo {session}-{index}"},
                },
            }
        )
        for index in range(calls)
    ]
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
                        "clientInfo": {"name": "race", "version": "1"},
                    },
                }
            ),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        ]
        + requests
        + [json.dumps({"jsonrpc": "2.0", "id": "bye", "method": "shutdown"})]
    )

    completed = subprocess.run(
        [sys.executable, str(SERVER)],
        input="\n".join(lines) + "\n",
        capture_output=True,
        text=True,
        timeout=180,
        env={
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "PYTHONPATH": str(SRC),
            "HELIX_LEDGER_DB": str(ledger),
            "HELIX_MCP_SANDBOX": str(sandbox),
            "HELIX_MCP_SESSION": session,
        },
    )
    return completed.stdout + completed.stderr


def test_two_processes_sharing_a_session_do_not_fork_the_chain(tmp_path):
    ledger = tmp_path / "ledger.db"
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()

    # Same session id from both processes: the case the in-process lock cannot see.
    with ThreadPoolExecutor(max_workers=4) as pool:
        transcripts = list(pool.map(lambda _: drive(ledger, sandbox, "goose-race", 10), range(4)))

    store = SQLiteReceiptStore(str(ledger))
    sealed = store.get_session("goose-race")
    # The transcripts ride in the assertion: a lost leaf is a durability fault, and the reason a
    # process gave up is the only thing that says which one.
    assert len(sealed) == 80, (
        f"expected 40 calls to leave 80 rows, got {len(sealed)}; "
        f"process tails: {[t.strip()[-120:] for t in transcripts if t.strip()]}"
    )

    seqs = [row["seq"] for row in sealed]
    assert seqs == list(range(80)), f"sequence is not gapless — forked or lost rows: {seqs}"

    assert (
        len({row["action_id"] for row in sealed}) == 40
    ), "an intent lost its outcome, or vice versa"
    assert verify_chain(sealed), "the chain does not replay as one line"

    report = check_ledger(store)
    assert report["healthy"] is True, report
    assert report["sessions"][0]["merkle_ok"] is True, "the tree does not match the rows written"
