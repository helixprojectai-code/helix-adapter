# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""Ledger health — the read side of the action plane, and the arming rule.

Two properties:

* A gate with no ledger is refused at construction. A Cedar policy that can deny and
  execute while nothing durable records the attempt is the arrangement this whole line of
  work exists to remove, and it should not be reachable by forgetting a keyword argument.
* The health check reports, not just computes: chains replay per session, and an intent
  that never got an outcome is surfaced as an investigation item rather than left sitting
  in a table for a human to notice.
"""

import json

import pytest

from helix_adapter.adapter import HelixAdapter
from helix_adapter.cedar.policy import CedarPolicy
from helix_adapter.health import check_ledger, main
from helix_adapter.receipt import make_action_receipt
from helix_adapter.store import InMemoryReceiptStore, SQLiteReceiptStore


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


class _Ledger:
    """Build properly chained action receipts — a chain has to be threaded, not assumed."""

    def __init__(self, store):
        self.store = store
        self._prev: dict[str, str] = {}

    def add(self, session_id, turn, phase, verdict, action_id, name="write_file"):
        receipt = make_action_receipt(
            session_id=session_id,
            turn=turn,
            model="stub",
            phase=phase,
            verdict=verdict,
            action={
                "name": name,
                "principal": 'Helix::Agent::"default"',
                "action": f'Helix::Action::"{name}"',
                "resource": 'Helix::Environment::"default"',
            },
            action_id=action_id,
            prev_chain_hash=self._prev.get(session_id, ""),
        )
        self._prev[session_id] = receipt["chain_hash"]
        self.store.save(receipt)
        return receipt


# ---------------------------------------------------------------------------
# Arming the gate requires a ledger
# ---------------------------------------------------------------------------


def test_an_armed_gate_without_a_ledger_refuses_to_construct():
    """Deny-capable and invisible is the configuration being removed."""
    policy = _cedar()
    with pytest.raises(ValueError) as exc:
        HelixAdapter(model_fn=_model_fn, cedar_policy=policy)
    message = str(exc.value)
    assert "store" in message
    assert "ledger" in message or "receipt" in message


def test_an_armed_gate_with_a_ledger_constructs(tmp_path):
    """The requirement must not be a blanket ban."""
    adapter = HelixAdapter(
        model_fn=_model_fn,
        cedar_policy=_cedar(),
        store=SQLiteReceiptStore(str(tmp_path / "ledger.db")),
    )

    @adapter.register_tool("write_file")
    def write_file(path: str):
        return "ok"

    assert adapter.get_tool("write_file") is not None


def test_an_ungated_adapter_needs_no_ledger():
    """No gate, nothing to arm: the Duck Gate path stays as it was."""
    adapter = HelixAdapter(model_fn=_model_fn)
    assert adapter.store is None
    assert adapter.cedar_policy is None


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------


def test_a_clean_ledger_is_healthy():
    store = InMemoryReceiptStore()
    ledger = _Ledger(store)
    ledger.add("s1", 0, "intent", "proposed", "a1")
    ledger.add("s1", 1, "outcome", "executed", "a1")

    report = check_ledger(store)
    assert report["healthy"] is True
    assert report["receipts"] == 2
    assert report["unresolved"] == []
    assert report["sessions"] == [
        {"session_id": "s1", "receipts": 2, "chain_ok": True, "merkle_ok": True}
    ]


def test_an_interrupted_action_is_surfaced():
    """An intent with no outcome is an investigation item, not a statistic."""
    store = InMemoryReceiptStore()
    ledger = _Ledger(store)
    ledger.add("s1", 0, "intent", "proposed", "a1")
    ledger.add("s1", 1, "outcome", "executed", "a1")
    ledger.add("s1", 2, "intent", "proposed", "a2", name="wallet_transfer")

    report = check_ledger(store)
    assert report["healthy"] is False
    assert len(report["unresolved"]) == 1
    orphan = report["unresolved"][0]
    assert orphan["action_id"] == "a2"
    assert orphan["tool"] == "wallet_transfer"
    assert orphan["session_id"] == "s1"
    assert orphan["turn"] == 2


def test_chains_are_checked_per_session_not_across_them():
    """Every session starts its chain at the empty hash; a global replay would fail.

    Two sessions interleaved in one store is the normal case — one adapter per process per
    session — so a health check that replays the whole table as a single chain would report
    a break that does not exist.
    """
    store = InMemoryReceiptStore()
    ledger = _Ledger(store)
    ledger.add("s1", 0, "intent", "proposed", "a1")
    ledger.add("s2", 0, "intent", "proposed", "b1")
    ledger.add("s1", 1, "outcome", "executed", "a1")
    ledger.add("s2", 1, "outcome", "executed", "b1")

    report = check_ledger(store)
    assert report["healthy"] is True, report
    assert {s["session_id"] for s in report["sessions"]} == {"s1", "s2"}
    assert all(s["chain_ok"] for s in report["sessions"])


def test_a_broken_chain_is_unhealthy():
    """Editing a stored row must show up as a finding, not as a clean bill of health."""
    store = InMemoryReceiptStore()
    ledger = _Ledger(store)
    ledger.add("s1", 0, "intent", "proposed", "a1")
    ledger.add("s1", 1, "outcome", "executed", "a1")
    store._data["s1"][1]["verdict"] = "failed"

    report = check_ledger(store)
    assert report["healthy"] is False
    assert report["sessions"][0]["chain_ok"] is False


def test_cli_exits_zero_when_healthy_and_one_when_not(tmp_path, capsys):
    db = tmp_path / "ledger.db"
    store = SQLiteReceiptStore(db)
    ledger = _Ledger(store)
    ledger.add("s1", 0, "intent", "proposed", "a1")
    ledger.add("s1", 1, "outcome", "executed", "a1")

    assert main(["--db", str(db)]) == 0
    out = capsys.readouterr().out
    assert "healthy" in out.lower()
    assert "unresolved: 0" in out

    ledger.add("s1", 2, "intent", "proposed", "a2")
    assert main(["--db", str(db)]) == 1
    out = capsys.readouterr().out
    assert "unresolved: 1" in out
    assert "write_file" in out


def test_cli_json_mode_is_machine_readable(tmp_path, capsys):
    db = tmp_path / "ledger.db"
    store = SQLiteReceiptStore(db)
    ledger = _Ledger(store)
    ledger.add("s1", 0, "intent", "proposed", "a1")

    assert main(["--db", str(db), "--json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["healthy"] is False
    assert report["unresolved"][0]["action_id"] == "a1"


def test_cli_on_a_missing_ledger_is_not_a_failure(tmp_path, capsys):
    """No ledger yet is an absence, not an incident — a cron must not page for it."""
    assert main(["--db", str(tmp_path / "nothing-here.db")]) == 0
    assert "no ledger" in capsys.readouterr().out.lower()
