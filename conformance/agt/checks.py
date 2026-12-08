# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0
"""Executable checks for AGT clauses that map onto this codebase, each labelled runtime or static.

The distinction matters and is the reason it is in the return value: a runtime check ran something and read the
result; a static check read the source. Mixing them into one "PASS" is how a suite starts certifying things it
never exercised.

Only sections the triage classes X get checks, and only the clauses within them that can be settled here.
"""

from __future__ import annotations

import hashlib
import inspect
from typing import Any

from helix_adapter.merkle import MerkleTree
from helix_adapter.receipt import make_receipt, receipt_hash_bytes, verify_receipt


def _result(clause: str, title: str, ok: bool, evidence: str, kind: str) -> dict[str, Any]:
    return {
        "clause": clause,
        "title": title,
        "verdict": "PASS" if ok else "FAIL",
        "evidence": evidence,
        "kind": kind,
    }


def entry_hash_computation() -> dict[str, Any]:
    """AGT-4.4 — the hash is deterministic, over canonical content, and excludes integrity fields."""
    # The stripping lives in verify_receipt / journal.seal, not in receipt_hash_bytes — testing the wrong
    # layer is how the first version of this check produced a false failure.
    receipt = make_receipt(
        "q", "[FACT] an answer", [{"label": "FACT", "text": "an answer"}], model="stub"
    )
    pinned = receipt["hash"]
    # Determinism is a property of the hash FUNCTION over fixed content. Two make_receipt calls are two
    # different entries — each carries its own timestamp and exchange id — so comparing them measures the
    # clock, not the algorithm.
    content = {
        k: v
        for k, v in receipt.items()
        if k not in ("hash", "chain_hash", "merkle_root", "seq", "leaf_type")
    }
    deterministic = (
        hashlib.sha256(receipt_hash_bytes(content)).hexdigest()
        == hashlib.sha256(receipt_hash_bytes(dict(content))).hexdigest()
        == pinned
    )
    tampered_metadata = dict(
        receipt,
        merkle_root="z" * 64,
        leaf_type="fabricated",
        seq=999,
        chain_hash="y" * 64,
        hash="x" * 64,
    )
    ignored = verify_receipt(tampered_metadata, expected_hash=pinned)
    ok = deterministic and ignored
    first = pinned
    return _result(
        "AGT-4.4-1",
        "Entry Hash Computation",
        ok,
        f"deterministic={deterministic} integrity-fields-ignored-by-verifier={ignored} "
        f"hash={first[:16]}",
        "runtime",
    )


def timing_safe_comparison() -> dict[str, Any]:
    """AGT-4.4 clause 2 — hash verification must use a timing-safe comparison."""
    src = inspect.getsource(__import__("helix_adapter.receipt", fromlist=["verify_receipt"]))
    ok = "compare_digest" in src
    return _result(
        "AGT-4.4-2",
        "Timing-safe hash comparison",
        ok,
        f"compare_digest present in receipt verification: {ok}",
        "static",
    )


def additive_fields_outside_hash() -> dict[str, Any]:
    """AGT-4.3.1 clause 2 — the additive fields are outside the canonical hash, and that is stated, not hidden.

    The clause's own warning is that a tamperer can change these fields without invalidating `entry_hash`, so
    nothing may rely on them for tamper evidence. The check asserts the property rather than pretending otherwise.
    """
    receipt = make_receipt("q", "[FACT] an answer", [{"label": "FACT"}], model="stub")
    base = receipt["hash"]
    mutated = dict(receipt, merkle_root="0" * 64, leaf_type="inference_receipt")
    ok = base == mutated["hash"] and verify_receipt(mutated, expected_hash=base)
    return _result(
        "AGT-4.3.1-2",
        "Additive tamper-evidence fields are outside the hash",
        ok,
        f"changing merkle_root/leaf_type leaves entry_hash unchanged: {ok} "
        f"(so they must not be used as the tamper signal, as the clause says)",
        "runtime",
    )


def event_immutability() -> dict[str, Any]:
    """AGT-6.4 — a sealed event cannot be altered without changing the chain."""
    sealed = make_receipt("q2", "[FACT] two", [{"label": "FACT"}], model="stub")
    # alter the CONTENT and re-derive the hash: immutability means the stored hash no longer matches
    altered = make_receipt("q2", "[FACT] altered", [{"label": "FACT"}], model="stub")
    chain = sealed["hash"]
    new_hash = altered["hash"]
    still_verifies = verify_receipt(dict(altered, hash=chain), expected_hash=chain)
    ok = chain != new_hash and not still_verifies
    return _result(
        "AGT-6.4-1",
        "Event immutability",
        ok,
        f"altered content yields a different hash ({chain[:16]} -> {new_hash[:16]}) and the old hash "
        f"no longer verifies against it: {not still_verifies}",
        "runtime",
    )


def incremental_merkle_tree() -> dict[str, Any]:
    """AGT-9.3 — a Merkle tree built as entries arrive, with proofs available for any prior root."""
    tree = MerkleTree()
    roots = [tree.append(hashlib.sha256(entry).hexdigest()) for entry in (b"a", b"b", b"c", b"d")]
    grew = len(set(roots)) == 4 and tree.leaf_count == 4
    proof_ok = True
    try:
        proof = tree.proof(2)
        proof_ok = bool(proof)
    except Exception:  # noqa: BLE001 - a missing proof is a finding
        proof_ok = False
    ok = grew and proof_ok and tree.root is not None
    return _result(
        "AGT-9.3-1",
        "Incremental Merkle tree",
        ok,
        f"root moves on every append={grew} leaf_count={tree.leaf_count} proof_available={proof_ok}",
        "runtime",
    )


def serialized_writes() -> dict[str, Any]:
    """AGT-3.4 — entry creation is guarded so that concurrent writers cannot interleave.

    Static by necessity: proving serialization needs a store and a contention harness, which is precisely the
    "harness work" class. What is checkable here is that the guard exists where the clause says it must.
    """
    from helix_adapter.journal import SessionJournal

    src = inspect.getsource(SessionJournal)
    has_lock = "RLock" in src or "Lock(" in src
    guarded = "with self._lock" in src
    return _result(
        "AGT-3.4-2",
        "Backend writes serialized",
        has_lock and guarded,
        f"journal guards sealing with a lock: {has_lock and guarded} "
        f"(contention itself is exercised in tests/test_proxy_concurrency.py)",
        "static",
    )


RUNTIME_CHECKS = (
    entry_hash_computation,
    additive_fields_outside_hash,
    event_immutability,
    incremental_merkle_tree,
)
STATIC_CHECKS = (timing_safe_comparison, serialized_writes)


def run_all() -> list[dict[str, Any]]:
    return [check() for check in RUNTIME_CHECKS] + [check() for check in STATIC_CHECKS]


def seal(report: dict[str, Any]) -> str:
    return hashlib.sha256(receipt_hash_bytes(report)).hexdigest()
