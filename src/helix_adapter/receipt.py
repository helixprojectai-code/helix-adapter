# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.

"""Receipt generation — cryptographically anchored exchange records."""

import hashlib
import hmac
import json
import time
import unicodedata
import uuid

from .drift import DEFAULT_DRIFT_METHOD
from .markers import validate_response


def _nfc(obj):
    """Recursively normalize string values to Unicode NFC form."""
    if isinstance(obj, str):
        return unicodedata.normalize("NFC", obj)
    if isinstance(obj, dict):
        return {k: _nfc(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_nfc(item) for item in obj]
    return obj


def _float_to_fixed_str(o: float) -> str:
    """Convert float to fixed-precision string (per RECEIPT CANONICALIZATION SPEC v1.0).
    Uses 10 decimal places and strips trailing zeros for clean representation.
    """
    s = f"{o:.10f}".rstrip("0").rstrip(".")
    return s


def _prepare_for_canonical(obj):
    """Recursively prepare dict for canonical serialization:
    - NFC strings
    - Floats -> fixed-precision strings (no raw floats in output)
    - Other types passed through
    """
    if isinstance(obj, float):
        return _float_to_fixed_str(obj)
    if isinstance(obj, str):
        return unicodedata.normalize("NFC", obj)
    if isinstance(obj, dict):
        return {k: _prepare_for_canonical(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_prepare_for_canonical(item) for item in obj]
    return obj


def canonicalize(receipt: dict) -> bytes:
    """Produce canonical bytes for a receipt per RECEIPT CANONICALIZATION SPEC v1.0.

    Rules applied:
    - JSON keys sorted lexicographically (Unicode code point order)
    - All strings NFC normalized
    - Zero whitespace outside string values (separators=(',', ':'))
    - Floats converted to fixed-precision strings
    - Timestamps must be RFC3339 nanosecond UTC (caller responsibility)
    - Arrays order preserved
    - Nulls explicit
    - UTF-8 encoded, no BOM
    """
    prepared = _prepare_for_canonical(receipt)
    s = json.dumps(
        prepared,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
        ensure_ascii=False,
    )
    return s.encode("utf-8")


def receipt_hash_bytes(receipt: dict) -> bytes:
    """Canonical bytes for hashing. Delegates to canonicalize (SPEC v1.0)."""
    return canonicalize(receipt)


def _legacy_receipt_hash_bytes(receipt: dict) -> bytes:
    """Legacy (pre-v1.7.4) hash bytes: NFC + sort_keys but with default whitespace.
    Used only for verifying legacy receipts that lack canonical_version.
    """
    return json.dumps(_nfc(receipt), sort_keys=True, default=str).encode("utf-8")


def verify_receipt(receipt: dict, expected_hash: str | None = None) -> bool:
    """Verify a receipt's hash using the canonicalization appropriate for its version.

    Per RECEIPT CANONICALIZATION SPEC v1.0:
    - If canonical_version == "1.0": use canonicalize() then SHA256
    - Legacy (no version or older): use legacy method (for backward compat with v1.7.3 receipts)
    - If expected_hash is None, uses receipt.get("hash")

    Important: the 'hash' field itself (if present) is zeroed before hashing,
    matching how make_receipt and session compute it (hash of content with hash="").
    """
    if expected_hash is None:
        expected_hash = receipt.get("hash")
        if expected_hash is None:
            return False

    # Exclude integrity fields (hash, chain_hash, merkle_root) from canonical content.
    # These are computed from the core receipt.
    # Integrity metadata records where a row sits in the ledger, not what it says:
    # seq and leaf_type are assigned at seal time, so they cannot be part of the content
    # hash without making every row unverifiable the moment the tree moves.
    to_hash = {
        k: v
        for k, v in receipt.items()
        if k not in ("hash", "chain_hash", "merkle_root", "seq", "leaf_type")
    }

    version = receipt.get("canonical_version")  # version from original
    if version == "1.0":
        canon_bytes = canonicalize(to_hash)
    else:
        # legacy path for migration
        canon_bytes = _legacy_receipt_hash_bytes(to_hash)

    computed = hashlib.sha256(canon_bytes).hexdigest()
    # AGT AUDIT-COMPLIANCE-1.0 §4.4 clause 2 requires a timing-safe comparison for hash
    # verification. Equal-length hex digests, so compare_digest applies directly.
    return hmac.compare_digest(computed, str(expected_hash))


def verify_chain(receipts: list[dict], start_chain_hash: str = "") -> bool:
    """Replay a chain in order: every row must self-verify and link to its parent.

    Every receipt verifies against its own hash even when the chain has forked — two rows
    can claim the same position, or a row can sit at a turn that does not follow its
    predecessor, and per-row verification notices none of it. This walks the order it is
    given and rebuilds the links, so it fails on exactly the damage that per-row checks
    miss.

    Receipts must be passed oldest first (turn order within a session, or insertion order
    across one). ``start_chain_hash`` is the parent of the first row: empty for the first
    receipt in a chain, or the last known hash when replaying a suffix.
    """
    previous = start_chain_hash
    for receipt in receipts:
        if not verify_receipt(receipt):
            return False
        chain_hash = receipt.get("chain_hash")
        if not chain_hash:
            return False
        expected = hashlib.sha256((previous + receipt["hash"]).encode()).hexdigest()
        if chain_hash != expected:
            return False
        previous = chain_hash
    return True


def unresolved_actions(receipts: list[dict]) -> list[dict]:
    """Intent rows whose action never reported an outcome.

    This is the reading of the crash signature: the process sealed "I am about to do this"
    and then stopped existing before it could say what happened. Pairing is by
    ``action_id``, not adjacency, because concurrent calls interleave their rows.

    A non-empty result is not automatically an incident — a tool that raised is sealed as
    ``failed``, a refused one as ``denied`` — so these are specifically the attempts whose
    fate is unknown.
    """
    answered = {r.get("action_id") for r in receipts if r.get("phase") == "outcome"}
    return [
        r for r in receipts if r.get("phase") == "intent" and r.get("action_id") not in answered
    ]


def make_receipt(
    user_message: str,
    assistant_response: str,
    claims: list[dict],
    model: str = "unknown",
    constitutional_prompt: str | None = None,
    drift_score: float = 0.0,
    drift_method: str = DEFAULT_DRIFT_METHOD,
    temperature: float | None = None,
    cedar_status: dict | None = None,
    compliance_text: str | None = None,
    cedar_decision: dict | None = None,
    withheld_sha256: str | None = None,
    refusal_reason: str | None = None,
) -> dict:
    """Create a tamper-evident receipt for a constitutional exchange.

    Args:
        user_message: The original user query.
        assistant_response: The model's full response with epistemic markers.
        claims: Extracted {label, text} claim list.
        model: Model identifier (e.g. "deepseek-chat").
        constitutional_prompt: The prompt text used. Optional, useful for audit.
        drift_score: Computed drift for this exchange.
        drift_method: Drift calculation method used.
        temperature: Model temperature used for this exchange.
        cedar_status: Cedar gate state — active/fail_closed/not_configured.
        compliance_text: The text compliance is judged on, when that is not what the visitor
            received. A refused answer is withheld, so `assistant_response` holds the refusal
            notice — but the verdict on the receipt belongs to the answer that was judged, not to
            the notice explaining why it never left.
        cedar_decision: The release gate's verdict and the context it saw. Recorded because a
            refusal that leaves no trace of its inputs cannot be argued with later.
        withheld_sha256: Short hash of the answer that was withheld, so the refused output stays
            accountable without writing a fabrication into the ledger as the system's answer.
        refusal_reason: The validator's findings, truncated for the record.

    Returns:
        A dict with all receipt fields and a SHA-256 hash.
    """
    payload = user_message + assistant_response
    ts = time.time()
    # RFC3339 with nanosecond precision (padded)
    timestamp = (
        time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ts))
        + f".{int((ts % 1) * 1_000_000_000):09d}Z"
    )
    compliance = validate_response(
        compliance_text if compliance_text is not None else assistant_response,
        source_prompt=user_message,
    )
    receipt = {
        # Same reasoning as action receipts: `payload + ts` collides for two identical prompts
        # answered in the same clock tick, and an in-place overwrite looks like nothing at all.
        "exchange_id": hashlib.sha256((payload + str(ts) + uuid.uuid4().hex).encode()).hexdigest()[
            :16
        ],
        "timestamp": timestamp,
        "model": model,
        "constitutional_prompt": constitutional_prompt,
        "user_message": user_message,
        "assistant_response": assistant_response,
        "claims": claims,
        "drift_score": round(drift_score, 4),
        "drift_method": drift_method,
        "temperature": temperature,
        "cedar": cedar_status or {"active": False, "status": "not_configured", "error": None},
        "constitutional_compliant": compliance["compliant"],
        "constitutional_issues": compliance["issues"],
    }
    # Only present on the rows that need them, so a receipt written before the release gate
    # existed keeps the exact field set it was hashed with.
    if cedar_decision is not None:
        receipt["cedar_decision"] = cedar_decision
    if withheld_sha256 is not None:
        receipt["withheld_sha256"] = withheld_sha256
    if refusal_reason is not None:
        receipt["refusal_reason"] = refusal_reason
    receipt["canonical_version"] = "1.0"
    # Self-hash: the receipt seals itself (hash field is NOT part of the canonical content)
    receipt_hash = hashlib.sha256(receipt_hash_bytes(receipt)).hexdigest()
    receipt["hash"] = receipt_hash
    return receipt


def context_fingerprint(context: dict | None) -> list[list[str]]:
    """Per-argument hashes: ``[[key, sha256(key|value)[:16]], ...]``, sorted by key.

    A receipt stores no argument *value*, because arguments can carry secrets and a receipt
    is a long-lived record. That rule made the two strands impossible to join: an action's
    whole-context hash does not match the hash of what the model proposed, because the agent
    adds defaults between the proposal and the call (goose turns ``{"command": "date -u"}``
    into ``{"command": "date -u", "timeout": 30}``). Hashing each pair separately keeps the
    values out of the ledger and still answers the question that matters — was this call the
    one the model proposed? — as a subset test rather than an equality test.
    """
    if not context:
        return []
    return sorted(
        [str(k), hashlib.sha256(f"{k}|{v}".encode()).hexdigest()[:16]] for k, v in context.items()
    )


def make_action_receipt(
    *,
    session_id: str,
    turn: int,
    model: str,
    phase: str,
    verdict: str,
    action: dict,
    action_id: str,
    policy_hash: str | None = None,
    reason: str | None = None,
    result_summary: str | None = None,
    context_hash: str | None = None,
    context_fingerprint: list | None = None,
    prev_chain_hash: str = "",
    journal=None,
) -> dict:
    """Create a tamper-evident receipt for a tool *action* (RFC 0003 action gate).

    Two phases per attempt, both in the chain:

    * ``intent`` — sealed before the wire moves. ``verdict`` is ``proposed``; the gate has
      not necessarily decided yet, its only job is that the attempt exists on disk first.
    * ``outcome`` — sealed after. ``verdict`` is ``executed``, ``failed``, or ``denied``.

    ``action_id`` is shared by the two rows of one attempt, so they can be paired without
    relying on them being adjacent: concurrent tool calls interleave, and a reader must
    still be able to say which outcome belongs to which intent.

    An intent with no matching outcome is therefore a readable forensic signature: the
    process died between authorisation and completion, and the ledger says so.

    Pass ``journal=`` to seal into a session's shared ledger — one chain and one Merkle
    tree covering this action and the inference receipts of the same session. Without a
    journal the receipt is chained from ``prev_chain_hash`` and stands alone, which is the
    standalone-adapter case.

    The tool's argument values are deliberately NOT stored — only a truncated hash of the
    context, plus per-argument hashes (see ``context_fingerprint``) — because arguments can
    carry secrets and a receipt is a long-lived record. The per-argument form is what lets a
    verifier join this call to the model proposal that named it while the values stay off
    the record.
    """
    ts = time.time()
    timestamp = (
        time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ts))
        + f".{int((ts % 1) * 1_000_000_000):09d}Z"
    )
    receipt = {
        # The attempt, not the moment. `session|turn|phase|ts` is not a unique key: `turn` is
        # allocated per process, so two processes sealing their first intent in the same clock
        # tick produce the same tuple — and the store's upsert then overwrites one action's row
        # with the other's, which is a lost receipt that nothing reports. A fresh uuid makes the
        # id unique by construction; it is generated once, so re-saving the same dict stays
        # idempotent.
        "exchange_id": hashlib.sha256(
            f"{session_id}|{turn}|{phase}|{ts}|{action_id}|{uuid.uuid4().hex}".encode()
        ).hexdigest()[:16],
        "session_id": session_id,
        "turn": turn,
        "timestamp": timestamp,
        "model": model,
        "kind": "action",
        "action_id": action_id,
        "phase": phase,
        "verdict": verdict,
        "action": action,
        "policy_hash": policy_hash,
        "reason": reason,
        "result_summary": result_summary,
        "context_hash": context_hash,
        "canonical_version": "1.0",
    }
    if context_fingerprint:
        # Only when there are arguments: a row without them stays byte-identical to what
        # earlier versions wrote, so older ledgers still replay.
        receipt["context_fingerprint"] = context_fingerprint
    receipt_hash = hashlib.sha256(receipt_hash_bytes(receipt)).hexdigest()
    receipt["hash"] = receipt_hash
    receipt["chain_hash"] = hashlib.sha256((prev_chain_hash + receipt_hash).encode()).hexdigest()

    if journal is not None:
        from .journal import ACTION_INTENT, ACTION_OUTCOME

        # One ledger per session: the journal assigns the sequence number, chains onto the
        # shared head and describes the leaf by type, so this row and the session's
        # inference receipts are covered by a single root.
        leaf_type = ACTION_INTENT if phase == "intent" else ACTION_OUTCOME
        return journal.seal(receipt, leaf_type)

    return receipt


def receipt_to_json(receipt: dict, indent: int = 2) -> str:
    """Serialize a receipt to pretty-printed JSON."""
    return json.dumps(receipt, indent=indent, default=str)
