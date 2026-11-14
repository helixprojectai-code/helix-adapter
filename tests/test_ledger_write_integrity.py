# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""How a receipt can go missing without anything failing.

Two processes sealed an intent in the same clock tick: `turn` is allocated per process, so both
had `turn=0`, and the exchange id was `sha256(session|turn|phase|timestamp)`. Same tuple, same id.
The store's upsert then did what upserts do — wrote the second payload over the first row — and
the ledger ended up one action short with every call reporting success. Nothing raised, nothing
logged, and the only visible sign was a row count that did not add up.

These tests hold the two properties that make that impossible:

* the exchange id identifies the *attempt* (it carries a uuid), not the moment it happened;
* a receipt may only ever occupy a position by inserting there. It cannot take over a row that
  is already in the ledger, because a row that moves is a chain that does not replay.
"""

import json
import time

import pytest

from helix_adapter.receipt import make_action_receipt, make_receipt
from helix_adapter.store import LedgerConflict, SQLiteReceiptStore


def action(session="s", turn=0, phase="intent", action_id="act-1", verdict="proposed", **kw):
    return make_action_receipt(
        session_id=session,
        turn=turn,
        model="test",
        phase=phase,
        verdict=verdict,
        action={"name": "helix_run_command", "principal": "p", "action": "a", "resource": "r"},
        action_id=action_id,
        **kw,
    )


def test_two_attempts_in_the_same_tick_get_different_ids(monkeypatch):
    """The collision case: same session, same turn, same phase, same instant."""
    monkeypatch.setattr(time, "time", lambda: 1_700_000_000.0)
    first = action(action_id="act-a")
    second = action(action_id="act-b")
    assert (
        first["exchange_id"] != second["exchange_id"]
    ), "two attempts sharing (session, turn, phase, timestamp) must still be two receipts"


def test_two_identical_inference_receipts_get_different_ids(monkeypatch):
    monkeypatch.setattr(time, "time", lambda: 1_700_000_000.0)
    kwargs: dict = {
        "user_message": "same",
        "assistant_response": "same",
        "claims": [],
        "model": "test",
    }
    assert make_receipt(**kwargs)["exchange_id"] != make_receipt(**kwargs)["exchange_id"]


def test_re_saving_a_receipt_is_idempotent_and_leaves_it_in_place(tmp_path):
    store = SQLiteReceiptStore(str(tmp_path / "ledger.db"))
    receipt = action()
    store.save(receipt | {"seq": 0, "merkle_root": "m"})
    store.save(receipt | {"seq": 0, "merkle_root": "m"})  # the retry that actually committed

    rows = store.get_session("s")
    assert len(rows) == 1
    assert rows[0]["seq"] == 0


def test_a_receipt_cannot_take_over_an_occupied_position(tmp_path):
    """The lost-leaf mechanism, made to raise instead of overwriting."""
    store = SQLiteReceiptStore(str(tmp_path / "ledger.db"))
    first = action(action_id="act-first")
    store.save(first | {"seq": 0, "merkle_root": "m1"})

    second = action(action_id="act-second")
    with pytest.raises(LedgerConflict):
        store.save(second | {"seq": 0, "merkle_root": "m2"})

    rows = store.get_session("s")
    assert len(rows) == 1
    kept = json.loads(rows[0]["payload"]) if isinstance(rows[0].get("payload"), str) else rows[0]
    assert (
        kept["action_id"] == "act-first"
    ), "the row in the ledger must still be the first action's"
