# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""Action ledger — the intent of a tool call must be on disk before the wire moves.

The receipt chain has covered model *responses* since v1.2. It has never covered tool
*actions*: `HelixAdapter.register_tool` consulted Cedar, executed the tool, and only then
asked the post-hook to seal — and the store argument did not exist at all, so a tool call
left no row anywhere unless the caller persisted the returned `ActionReceipt` by hand.

These tests drive the real entry point (`adapter.register_tool` / `adapter.get_tool`), not
the hook classes, so a gate that is never wired cannot pass by accident.

A note on what a SIGKILL can and cannot prove: killing the process inside the tool body
shows that a row was written *before* dispatch began. It says nothing about media
durability — the kernel keeps the page cache, so a WAL frame that was never fsynced is
still readable by the next opener. Durability is asserted separately, against the
connection's own `PRAGMA synchronous`, and would need a real power cut (VM reset or
block-layer fault injection) to be tested end to end.
"""

import hashlib
import json
import multiprocessing
import os
import signal
import sqlite3

import pytest

from helix_adapter.adapter import HelixAdapter, HelixSecurityViolation
from helix_adapter.cedar.policy import CedarPolicy
from helix_adapter.receipt import unresolved_actions, verify_chain, verify_receipt
from helix_adapter.store import SQLiteReceiptStore


def _model_fn(messages):
    return "[FACT] stub model."


def _cedar():
    try:
        policy = CedarPolicy()
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"CedarPolicy failed to load: {exc}")
    if not policy.is_available:  # pragma: no cover
        pytest.skip(f"Cedar not available: {policy.validation_error}")
    return policy


def _rows(db_path):
    """Read every receipt payload straight out of the database, in chain order."""
    if not os.path.exists(db_path):
        return []
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute("SELECT payload FROM receipts ORDER BY turn ASC").fetchall()
    except sqlite3.OperationalError:
        rows = []
    finally:
        conn.close()
    return [json.loads(row[0]) for row in rows]


# ---------------------------------------------------------------------------
# Intent precedes dispatch
# ---------------------------------------------------------------------------


def test_intent_is_sealed_before_the_tool_runs(tmp_path):
    """A tool that dies mid-call still leaves its intent in the ledger."""
    db_path = str(tmp_path / "ledger.db")
    canary = f"/tmp/helix_canary_{os.getpid()}.txt"
    if os.path.exists(canary):
        os.remove(canary)

    def child(store_path, canary_path):
        policy = CedarPolicy()
        adapter = HelixAdapter(
            model_fn=_model_fn,
            cedar_policy=policy,
            store=SQLiteReceiptStore(store_path),
        )

        @adapter.register_tool("write_file")
        def write_file(path: str):
            with open(canary_path, "w", encoding="utf-8") as fh:
                fh.write("dispatched")
            # Hard death, no finally blocks: the action began and never completed.
            os.kill(os.getpid(), signal.SIGKILL)

        adapter.get_tool("write_file")(path=canary_path)

    ctx = multiprocessing.get_context("fork")
    proc = ctx.Process(target=child, args=(db_path, canary))
    proc.start()
    proc.join(timeout=30)

    try:
        assert proc.exitcode == -signal.SIGKILL, f"worker did not die as planned: {proc.exitcode}"
        assert os.path.exists(canary), "the tool never ran; the test proves nothing"
        rows = _rows(db_path)
        assert rows, "no receipt at all: the tool action left no trace in the ledger"
        phases = [r.get("phase") for r in rows]
        assert phases == ["intent"], f"expected an unresolved intent, got phases {phases}"
        assert rows[0]["verdict"] == "proposed"
        assert rows[0]["action"]["name"] == "write_file"
        assert rows[0]["policy_hash"], (
            "the intent receipt must name the policy it was proposed under; "
            "otherwise the record of an interrupted action has no non-repudiation"
        )
        assert len(rows[0]["policy_hash"]) == 16
        assert verify_receipt(rows[0]), "the intent receipt does not verify"
    finally:
        if os.path.exists(canary):
            os.remove(canary)


def test_allowed_tool_call_seals_intent_then_outcome(tmp_path):
    """The happy path writes two linked rows: what was authorised, then what happened."""
    db_path = str(tmp_path / "ledger.db")
    adapter = HelixAdapter(
        model_fn=_model_fn,
        cedar_policy=_cedar(),
        store=SQLiteReceiptStore(db_path),
    )

    @adapter.register_tool("write_file")
    def write_file(path: str, body: str = "x"):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(body)
        return "written"

    # The default policy permits write_file only under /tmp, so the target must live
    # there rather than in pytest's tmp_path (which sits under the operator's home).
    target = f"/tmp/helix_ledger_artifact_{os.getpid()}.txt"
    if os.path.exists(target):
        os.remove(target)
    try:
        assert adapter.get_tool("write_file")(path=target, body="hello") == "written"
        assert open(target, encoding="utf-8").read() == "hello"
    finally:
        if os.path.exists(target):
            os.remove(target)

    rows = _rows(db_path)
    assert [r["phase"] for r in rows] == [
        "intent",
        "outcome",
    ], f"expected intent then outcome, got {[r['phase'] for r in rows]}"
    assert rows[0]["verdict"] == "proposed"
    assert rows[1]["verdict"] == "executed"
    assert rows[1]["result_summary"] == "written"
    assert rows[1]["chain_hash"] != rows[0]["chain_hash"], "outcome is not chained to the intent"
    for row in rows:
        assert verify_receipt(row), f"{row['phase']} receipt does not verify"


def test_denied_tool_call_is_sealed_and_never_runs(tmp_path):
    """A refusal is evidence too: the ledger must show the attempt the gate stopped."""
    db_path = str(tmp_path / "ledger.db")
    flag = tmp_path / "ran.txt"
    adapter = HelixAdapter(
        model_fn=_model_fn,
        cedar_policy=_cedar(),
        store=SQLiteReceiptStore(db_path),
    )

    @adapter.register_tool("wallet_transfer")
    def transfer(amount: int):
        flag.write_text("ran", encoding="utf-8")
        return "sent"

    with pytest.raises(HelixSecurityViolation):
        adapter.get_tool("wallet_transfer")(amount=1)

    assert not flag.exists(), "a hard-denied action reached the tool body"
    rows = _rows(db_path)
    assert [r["phase"] for r in rows] == [
        "intent",
        "outcome",
    ], f"a refusal must be recorded as an intent plus its outcome, got {[r['phase'] for r in rows]}"
    assert [r["verdict"] for r in rows] == ["proposed", "denied"]
    assert rows[0]["action"]["name"] == "wallet_transfer"
    for row in rows:
        assert verify_receipt(row)


def test_ungoverned_tool_call_is_still_sealed(tmp_path):
    """With no Cedar policy configured, the action still reaches the ledger.

    A tool registered without a gate is the least governed thing in the system, so the
    absence of a verdict must not also mean the absence of a record. The row carries no
    policy_hash, which is exactly how a reader tells "allowed" from "never asked".
    """
    db_path = str(tmp_path / "ledger.db")
    adapter = HelixAdapter(model_fn=_model_fn, store=SQLiteReceiptStore(db_path))

    @adapter.register_tool("echo_tool")
    def echo_tool(body: str = "hi"):
        return f"echo:{body}"

    assert adapter.get_tool("echo_tool")(body="ping") == "echo:ping"

    rows = _rows(db_path)
    assert [r["phase"] for r in rows] == ["intent", "outcome"]
    assert [r["verdict"] for r in rows] == ["proposed", "executed"]
    assert rows[0]["policy_hash"] is None, "no gate was configured; the receipt must not pretend"
    for row in rows:
        assert verify_receipt(row)


# ---------------------------------------------------------------------------
# Concurrent tool calls
# ---------------------------------------------------------------------------


def test_concurrent_tool_calls_keep_the_chain_linear(tmp_path):
    """Parallel tool calls must not fork the ledger.

    The adapter seals from whatever thread calls the tool. Reading the turn counter,
    building the receipt, writing it, and advancing the chain is a critical section; if
    two threads enter it at once they both read the same turn and the same parent hash,
    and the chain forks into two rows claiming the same position. Every row still verifies
    against its own hash — the damage is only visible when you try to replay the chain.

    Tool bodies stay parallel: the lock covers the ledger, never the call.
    """
    import threading

    db_path = str(tmp_path / "ledger.db")
    adapter = HelixAdapter(model_fn=_model_fn, store=SQLiteReceiptStore(db_path))

    @adapter.register_tool("noop")
    def noop(index: int):
        return index

    calls = 200
    workers = 8

    def hammer(count):
        for i in range(count):
            adapter.get_tool("noop")(index=i)

    threads = [threading.Thread(target=hammer, args=(calls // workers,)) for _ in range(workers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    rows = sorted(_rows(db_path), key=lambda r: r["seq"])
    assert len(rows) == calls * 2, f"expected {calls * 2} rows, got {len(rows)}"

    seqs = [r["seq"] for r in rows]
    assert seqs == list(range(calls * 2)), "the leaf sequence must have no gaps or repeats"

    # Turn numbers are the strand's own counter, claimed before sealing, so they are
    # unique but need not be in seal order. Uniqueness is the property that matters: two
    # rows sharing a turn is what a fork looks like from outside.
    turns = [r["turn"] for r in rows]
    assert len(set(turns)) == len(
        turns
    ), f"{len(turns) - len(set(turns))} duplicate turn numbers: the chain forked"

    # Replay in ledger order: each row must hash from its predecessor's chain_hash.
    previous = ""
    for row in rows:
        expected = hashlib.sha256((previous + row["hash"]).encode()).hexdigest()
        assert row["chain_hash"] == expected, f"row at seq {row['seq']} does not link"
        previous = row["chain_hash"]

    # And pairing must survive interleaving: every attempt has exactly one intent and
    # one outcome, matched by action_id rather than by adjacency.
    by_action: dict[str, list[str]] = {}
    for row in rows:
        by_action.setdefault(row["action_id"], []).append(row["phase"])
    assert len(by_action) == calls, f"expected {calls} distinct actions, got {len(by_action)}"
    for action_id, phases in by_action.items():
        assert sorted(phases) == ["intent", "outcome"], f"{action_id} has phases {phases}"


# ---------------------------------------------------------------------------
# Reading the ledger back
# ---------------------------------------------------------------------------


def test_verify_chain_replays_the_store(tmp_path):
    """A stored chain must replay: every row self-verifies and links to its parent."""
    db_path = str(tmp_path / "ledger.db")
    store = SQLiteReceiptStore(db_path)
    adapter = HelixAdapter(model_fn=_model_fn, store=store)

    @adapter.register_tool("noop")
    def noop(index: int):
        return index

    for i in range(5):
        adapter.get_tool("noop")(index=i)

    rows = store.all_receipts()
    assert len(rows) == 10
    assert verify_chain(rows), "a freshly written chain must replay"

    tampered = [dict(r) for r in rows]
    assert tampered[3]["verdict"] != "failed", "test must actually change the value"
    tampered[3]["verdict"] = "failed"
    assert not verify_chain(tampered), "an edited row must break the replay"

    forked = [dict(r) for r in rows]
    forked[4], forked[5] = forked[5], forked[4]
    assert not verify_chain(forked), "a reordered row must break the linkage"


def test_unresolved_actions_reports_the_interrupted_call(tmp_path):
    """The forensic signature must be queryable, not just visible to a human."""
    db_path = str(tmp_path / "ledger.db")
    canary = f"/tmp/helix_unresolved_{os.getpid()}.txt"
    if os.path.exists(canary):
        os.remove(canary)

    def child(store_path, canary_path):
        adapter = HelixAdapter(model_fn=_model_fn, store=SQLiteReceiptStore(store_path))

        @adapter.register_tool("write_file")
        def write_file(path: str):
            with open(canary_path, "w", encoding="utf-8") as fh:
                fh.write("dispatched")
            os.kill(os.getpid(), signal.SIGKILL)

        adapter.get_tool("write_file")(path=canary_path)

    ctx = multiprocessing.get_context("fork")
    proc = ctx.Process(target=child, args=(db_path, canary))
    proc.start()
    proc.join(timeout=30)

    try:
        assert proc.exitcode == -signal.SIGKILL
        store = SQLiteReceiptStore(db_path)
        orphans = unresolved_actions(store.all_receipts())
        assert len(orphans) == 1, f"expected one unresolved intent, got {len(orphans)}"
        assert orphans[0]["action"]["name"] == "write_file"
        assert orphans[0]["verdict"] == "proposed"
    finally:
        if os.path.exists(canary):
            os.remove(canary)


def test_unresolved_actions_is_empty_after_a_complete_call(tmp_path):
    """A finished action must not be reported as an orphan."""
    store = SQLiteReceiptStore(str(tmp_path / "ledger.db"))
    adapter = HelixAdapter(model_fn=_model_fn, store=store)

    @adapter.register_tool("noop")
    def noop(index: int):
        return index

    adapter.get_tool("noop")(index=1)
    assert unresolved_actions(store.all_receipts()) == []


# ---------------------------------------------------------------------------
# Durability mode
# ---------------------------------------------------------------------------


def test_sqlite_store_requests_full_sync(tmp_path):
    """WAL without synchronous=FULL returns from commit() before the bytes are on platter."""
    store = SQLiteReceiptStore(str(tmp_path / "sync.db"))
    # PRAGMA state is per connection, so this has to read the store's own connection.
    conn = store._conn()
    try:
        mode = conn.execute("PRAGMA synchronous").fetchone()[0]
    finally:
        conn.close()
    assert mode == 2, (
        f"PRAGMA synchronous is {mode} (0=OFF, 1=NORMAL, 2=FULL); "
        "under WAL, NORMAL can lose committed receipts on power loss"
    )
