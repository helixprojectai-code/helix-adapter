# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""Dual-strand integrity: inference receipts and action receipts under one root.

What this pins down:

* Both strands seal into the same per-session chain and Merkle tree, so the model's claim
  and the tool's effect are covered by one digest. Split-brain — a reasoning log that
  verifies while the side-effect log says something else — stops being representable.
* Every leaf carries a type (``inference_receipt`` / ``action_intent`` /
  ``action_outcome``) and the type is inside the leaf hash, not beside it, so re-tagging a
  row is the same class of forgery as editing it.
* Inference coverage metrics keep counting inference receipts only. A tool call is not a
  turn of the model's output, and averaging its absent drift score into the session's
  drift is how a coverage number quietly becomes wrong once actions share the ledger.
"""

import pytest

from helix_adapter.adapter import HelixAdapter
from helix_adapter.health import check_ledger
from helix_adapter.journal import SessionJournal, leaf_hash
from helix_adapter.merkle import MerkleTree
from helix_adapter.receipt import verify_receipt
from helix_adapter.session import HelixSession
from helix_adapter.store import InMemoryReceiptStore


def _labelled_model(messages):
    """A response with no epistemic markers, so drift is a known high number."""
    return "The bridge is closed and the trains are running again."


def _session(store, session_id="sess-dual", journal=None):
    return HelixSession(
        model_fn=_labelled_model,
        model_name="stub",
        store=store,
        session_id=session_id,
        journal=journal,
    )


def _adapter(store, journal=None, session=None):
    adapter = HelixAdapter(
        model_fn=_labelled_model, model_name="stub", store=store, session=session
    )
    if journal is not None:
        adapter._journal = journal
        adapter.session_id = journal.session_id

    @adapter.register_tool("noop")
    def noop(index: int):
        return index

    return adapter


# ---------------------------------------------------------------------------
# One digest over both strands
# ---------------------------------------------------------------------------


def test_one_root_covers_inference_and_action_leaves():
    store = InMemoryReceiptStore()
    session = _session(store)
    adapter = _adapter(store, session=session)

    session.send("hello")
    adapter.get_tool("noop")(index=1)

    rows = store.get_session("sess-dual")
    assert [r["leaf_type"] for r in rows] == [
        "inference_receipt",
        "action_intent",
        "action_outcome",
    ], f"leaf types were {[r.get('leaf_type') for r in rows]}"
    assert [r["seq"] for r in rows] == [0, 1, 2], "one tree means one leaf sequence"

    # The session's published root is the root over all three leaves.
    assert session.merkle_root == rows[-1]["merkle_root"]
    rebuilt = MerkleTree.from_leaves([leaf_hash(r["leaf_type"], r["hash"]) for r in rows])
    assert rebuilt.root == session.merkle_root


def test_every_leaf_proves_inclusion_against_its_own_root():
    store = InMemoryReceiptStore()
    session = _session(store)
    adapter = _adapter(store, session=session)

    session.send("hello")
    adapter.get_tool("noop")(index=1)

    rows = store.get_session("sess-dual")
    tree = MerkleTree.from_leaves([leaf_hash(r["leaf_type"], r["hash"]) for r in rows])
    for row in rows:
        proof = tree.proof(row["seq"])
        assert MerkleTree.verify(
            proof["leaf_hash"], proof["proof"], row["merkle_root"]
        ), f"leaf {row['seq']} ({row['leaf_type']}) does not verify against its stored root"


def test_the_chain_links_across_the_strands():
    """Not two chains that happen to share a table: one chain."""
    store = InMemoryReceiptStore()
    session = _session(store)
    adapter = _adapter(store, session=session)

    session.send("hello")
    adapter.get_tool("noop")(index=1)

    rows = store.get_session("sess-dual")
    previous = ""
    for row in rows:
        assert verify_receipt(row), f"row {row['seq']} does not self-verify"
        assert row["chain_hash"] != previous
        previous = row["chain_hash"]


# ---------------------------------------------------------------------------
# Types are inside the hash
# ---------------------------------------------------------------------------


def test_retagging_a_leaf_breaks_the_root():
    store = InMemoryReceiptStore()
    session = _session(store)
    adapter = _adapter(store, session=session)

    session.send("hello")
    adapter.get_tool("noop")(index=1)
    assert session.merkle_consistency_check() is True

    store._data["sess-dual"][1]["leaf_type"] = "inference_receipt"
    assert session.merkle_consistency_check() is False


def test_health_catches_a_relabelled_leaf():
    """The chain replay cannot see a leaf's type; the tree replay is what catches it.

    Found by probing the real ledger rather than by reading the code: retagging an action
    row as `inference_receipt` left the health check perfectly happy, because every row
    still chained correctly. Type is outside the receipt hash by design, so only the tree
    can notice.
    """
    store = InMemoryReceiptStore()
    session = _session(store)
    adapter = _adapter(store, session=session)
    session.send("hello")
    adapter.get_tool("noop")(index=1)

    assert check_ledger(store)["healthy"] is True

    store._data["sess-dual"][1]["leaf_type"] = "inference_receipt"
    report = check_ledger(store)
    assert report["healthy"] is False
    assert report["sessions"][0]["merkle_ok"] is False
    assert report["sessions"][0]["chain_ok"] is True, "the chain itself is untouched"


def test_legacy_rows_without_a_tag_keep_their_root():
    """Rows written before tagging must replay as they were, not be re-hashed."""
    store = InMemoryReceiptStore()
    journal = SessionJournal(store, "legacy")
    body = {
        "session_id": "legacy",
        "turn": 0,
        "timestamp": "2026-11-01T00:00:00.000000000Z",
        "user_message": "hi",
        "assistant_response": "[FACT] yes.",
        "canonical_version": "1.0",
    }
    row = journal.seal(body, leaf_type=None)
    assert "leaf_type" not in row or row["leaf_type"] is None
    # An untagged leaf is its own hash: no domain prefix, so old roots still verify.
    assert leaf_hash(None, row["hash"]) == row["hash"]
    assert journal.merkle_root == row["hash"]


# ---------------------------------------------------------------------------
# Metrics stay about inference
# ---------------------------------------------------------------------------


def test_inference_coverage_ignores_tool_call_leaves():
    """A tool call is not a turn of model output; it must not move the drift number."""
    solo_store = InMemoryReceiptStore()
    solo = _session(solo_store, session_id="solo")
    solo.send("hello")
    expected = solo.running_drift()

    store = InMemoryReceiptStore()
    session = _session(store)
    adapter = _adapter(store, session=session)
    session.send("hello")
    adapter.get_tool("noop")(index=1)
    adapter.get_tool("noop")(index=2)

    assert len(store.get_session("sess-dual")) == 5, "three action rows and one exchange"
    assert session.running_drift() == pytest.approx(
        expected
    ), "tool-call rows polluted the drift average"
