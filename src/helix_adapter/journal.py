# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""One chain and one Merkle tree per session, shared by both receipt strands.

A session produces two kinds of record: what the model said (inference receipts) and what
the system did (action intents and outcomes). Sealed into separate logs they can disagree,
and a verifier holding one of them cannot tell. This module gives both strands the same
per-session chain head, the same Merkle tree and the same leaf sequence, so a single root
covers the claim and the effect.

Leaves are typed. ``inference_receipt``, ``action_intent`` and ``action_outcome`` are
hash-domain-separated: the type goes *into* the leaf hash, so re-labelling a row to make a
tool call look like model output breaks the root the same way editing the row would. The
tag is metadata rather than part of the receipt body, which keeps existing receipt hashes
— and their golden vectors — exactly as they were; untagged leaves hash as their own
receipt hash so pre-tag rows still replay.
"""

from __future__ import annotations

import hashlib
import random
import threading
import time
from typing import Any

from .merkle import MerkleTree

INFERENCE_RECEIPT = "inference_receipt"
#: An exchange that was refused before it could be sealed as content — unreadable reply, or a
#: stream that stopped being parseable. Distinct from a receipt because no assistant turn exists.
INFERENCE_REFUSAL = "inference_refusal"
ACTION_INTENT = "action_intent"
ACTION_OUTCOME = "action_outcome"

#: Fields that describe where a receipt sits in the ledger rather than what it says.
#: They are excluded from the receipt's own hash — same rule as chain_hash.
INTEGRITY_FIELDS = ("hash", "chain_hash", "merkle_root", "seq", "leaf_type")

#: How many times a seal will re-read the ledger after losing a position race before it
#: gives up. Each retry means another process sealed in between; a handful is normal on a
#: busy box, an unbounded loop would hide a genuinely broken ledger.
MAX_SEAL_ATTEMPTS = 500


def leaf_hash(leaf_type: str | None, receipt_hash: str) -> str:
    """Domain-separated Merkle leaf.

    Untagged rows return their receipt hash unchanged, so a tree rebuilt from pre-tag
    receipts still reproduces the root those sessions published.
    """
    if leaf_type is None:
        return receipt_hash
    return hashlib.sha256(f"{leaf_type}|{receipt_hash}".encode()).hexdigest()


def verify_merkle(rows: list[dict]) -> bool:
    """Replay a session's typed leaves and check the tree against what was stored.

    The chain and the tree fail differently. A chain replay catches an edited receipt body;
    it cannot see a leaf's *type*, because the type lives outside the receipt hash. Rebuild
    the tree from the stored tags and the difference shows: a row whose label was changed
    no longer reproduces its own recorded root.

    ``rows`` must be in leaf-sequence order.
    """
    if not rows:
        return True
    tree = MerkleTree()
    for row in rows:
        root = tree.append(leaf_hash(row.get("leaf_type"), row["hash"]))
        stored = row.get("merkle_root")
        if stored and stored != root:
            return False
    return True


class SessionJournal:
    """The per-session ledger: one chain, one tree, one leaf sequence.

    Both ``HelixSession`` and ``HelixAdapter`` seal through the same journal, which is what
    makes one session one digest. Sealing is serialised: the sequence number, the chain
    head and the tree root are all read-then-written, and two concurrent seals that both
    read the same head would fork the chain. The lock covers only the seal — never a tool
    call, never a model call.
    """

    def __init__(self, store, session_id: str, *, rebuild: bool = True):
        self.store = store
        self.session_id = session_id
        self._lock = threading.RLock()
        self._tree = MerkleTree()
        self._chain_hash = ""
        self._seq = 0
        self._ledgers_seq: int | None = None
        if rebuild:
            self._rebuild()

    # ------------------------------------------------------------------ #
    # Construction
    # ------------------------------------------------------------------ #

    def _read_ledger(self) -> list[dict]:
        """Read the session's rows from the store, bypassing any per-process cache."""
        reader = getattr(self.store, "fresh_session", None) or self.store.get_session
        return list(reader(self.session_id))

    def _rebuild(self) -> None:
        """Restore chain head, tree and sequence from what is already stored."""
        if self.store is None:
            # No store, nothing persisted: the journal still tracks the session's tree and
            # sequence in memory, it just leaves no record behind.
            return
        rows = [r for r in self._read_ledger()]
        if not rows:
            return
        rows.sort(key=lambda r: (r.get("seq", 0), r.get("turn", 0), r.get("timestamp", "")))
        for row in rows:
            self._tree.append(leaf_hash(row.get("leaf_type"), row["hash"]))
            self._chain_hash = row.get("chain_hash") or self._chain_hash
        self._seq = len(rows)
        self._ledgers_seq = rows[-1].get("seq")

    def _resync(self) -> None:
        """Catch up with rows another writer sealed after our last successful seal.

        Only leaves we do not already hold are appended, so this stays cheap on a long
        session: the tree we have is a prefix of the ledger, and a prefix is enough to
        continue from.
        """
        if self.store is None:
            return
        # Only the rows we do not already hold: a lost race means another writer appended a
        # few leaves, not that the session changed wholesale.
        if self._ledgers_seq is not None and self._tree.leaf_count == self._ledgers_seq + 1:
            gap = getattr(self.store, "receipts_since", None)
            missing = gap(self.session_id, self._ledgers_seq) if gap else []
        else:
            missing = []
        if not missing:
            rows = self._read_ledger()
            if not rows:
                return
            rows.sort(key=lambda r: (r.get("seq", 0), r.get("turn", 0), r.get("timestamp", "")))
            missing = rows[self._tree.leaf_count :]
        for row in missing:
            self._tree.append(leaf_hash(row.get("leaf_type"), row["hash"]))
        if missing:
            self._ledgers_seq = missing[-1].get("seq")
            self._chain_hash = missing[-1].get("chain_hash") or self._chain_hash
            self._seq = (self._ledgers_seq or 0) + 1

    # ------------------------------------------------------------------ #
    # Sealing
    # ------------------------------------------------------------------ #

    def seal(self, body: dict, leaf_type: str | None) -> dict:
        """Hash, chain, tree-append and store one receipt.

        ``body`` is the receipt's content; integrity fields are added here and never
        included in the hash. Returns the stored row, including ``seq`` and
        ``merkle_root``.

        If the store reports that another writer took this position — a second process, which
        no lock in this process can see — the journal discards its in-memory view, rebuilds
        from the ledger and seals into the next position. The content hash does not change on
        retry; only where it sits does.
        """
        from .receipt import receipt_hash_bytes
        from .store import LedgerConflict

        content = {k: v for k, v in body.items() if k not in INTEGRITY_FIELDS}
        receipt_hash = hashlib.sha256(receipt_hash_bytes(content)).hexdigest()

        attempts = 0
        while True:
            with self._lock:
                chain_hash = hashlib.sha256((self._chain_hash + receipt_hash).encode()).hexdigest()
                seq = self._seq
                root = self._tree.append(leaf_hash(leaf_type, receipt_hash))

                row: dict[str, Any] = {
                    **content,
                    "hash": receipt_hash,
                    "chain_hash": chain_hash,
                    "seq": seq,
                    "merkle_root": root,
                }
                if leaf_type is not None:
                    row["leaf_type"] = leaf_type

                if self.store is not None:
                    try:
                        self.store.save(row)
                    except LedgerConflict:
                        attempts += 1
                        if attempts > MAX_SEAL_ATTEMPTS:
                            raise
                        # Another process took this position. Undo our speculative append
                        # (or the tree stays a leaf ahead of the ledger and every later
                        # position is wrong), catch up, and try the next one — after a short
                        # unpredictable pause, or several losers retry in lockstep and keep
                        # losing to each other.
                        self._tree.discard_last()
                        self._resync()
                        time.sleep(random.uniform(0.0005, 0.002) * min(attempts, 20))
                        continue
                self._chain_hash = chain_hash
                self._seq = seq + 1
                self._ledgers_seq = seq
                return row

    # ------------------------------------------------------------------ #
    # Accessors
    # ------------------------------------------------------------------ #

    @property
    def chain_hash(self) -> str:
        return self._chain_hash

    @property
    def merkle_root(self) -> str | None:
        return self._tree.root

    @property
    def seq(self) -> int:
        return self._seq

    @property
    def leaf_count(self) -> int:
        return self._tree.leaf_count

    def proof(self, seq: int) -> dict:
        return self._tree.proof(seq)

    def all_roots(self) -> list[dict]:
        return self._tree.all_roots()

    def __repr__(self) -> str:
        return (
            f"SessionJournal(session_id={self.session_id!r}, seq={self._seq}, "
            f"root={self.merkle_root!r})"
        )
