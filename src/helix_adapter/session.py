# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""HelixSession — multi-turn constitutional session host.

Wraps any inference backend with:
- Multi-turn conversation context
- Per-turn JointReceipt (Cedar + Duck Gate co-sealed)
- Tamper-evident chain_hash linking all receipts
- Configurable drift thresholds
- Pluggable receipt store (in-memory or SQLite)

Usage:
    session = HelixSession(model_fn=my_fn, model_name="deepseek-4-pro")
    result = session.send("What is Cedar?")
    session.export()
    session.delete()

    # Resume a prior session
    session = HelixSession.resume("session-id", model_fn=my_fn, store=store)

    # Context manager
    with HelixSession(model_fn=my_fn) as session:
        result = session.send("Hello")
"""

from __future__ import annotations

import hashlib
import logging
import time
import uuid
import warnings
from dataclasses import dataclass
from typing import Any, Callable, Optional

from .drift import DEFAULT_DRIFT_METHOD, compute_drift
from .journal import INFERENCE_RECEIPT, SessionJournal, leaf_hash
from .markers import extract_claims, validate_response
from .merkle import MerkleTree
from .prompt import system_messages
from .receipt import receipt_hash_bytes
from .store import InMemoryReceiptStore, ReceiptStore

try:
    from .cedar import CedarPolicy
except ImportError:
    CedarPolicy = None

logger = logging.getLogger(__name__)


@dataclass
class DriftThreshold:
    green: float = 0.10
    yellow: float = 0.17
    red: float = 0.30

    def tier(self, score: float) -> str:
        if score < self.green:
            return "green"
        if score < self.yellow:
            return "yellow"
        return "red"


@dataclass
class JointReceipt:
    """Single tamper-evident record covering one session turn.

    Seals both Duck Gate (drift, claims) and Cedar Gate (action decision)
    in one receipt, chained to all prior turns via chain_hash.

    Per RECEIPT CANONICALIZATION SPEC v1.0, new receipts include
    canonical_version and are hashed using canonical serialization
    (NFC, sorted keys, zero ws, fixed-precision strings for floats).
    """

    exchange_id: str
    session_id: str
    turn: int
    timestamp: str
    model: str

    # Duck Gate
    user_message: str
    assistant_response: str
    claims: list
    drift_score: float
    drift_tier: str
    drift_method: str

    # Cedar Gate (null if no tool call this turn)
    cedar_action: Optional[str]
    cedar_authorized: Optional[bool]
    cedar_policy_hash: Optional[str]
    cedar_reason: Optional[str]
    cedar_status: str  # active | fail_closed | not_configured

    # Chain
    hash: str
    chain_hash: str
    merkle_root: Optional[str] = None

    # Canonicalization (RECEIPT CANONICALIZATION SPEC v1.0)
    canonical_version: Optional[str] = None

    # Routing decision (for explicability / three-field schema in v1.7.4+)
    routing_decision: Optional[str] = None
    routing_matched_policy: Optional[str] = None
    routing_policy_version: Optional[str] = None

    # Constitutional compliance (marker format, glyph pairing) — was previously
    # only checked by the manual /audit endpoint, never on live turns. See
    # markers.validate_response().
    constitutional_compliant: bool = True
    constitutional_issues: list = None

    # What the model proposed as tool calls, when the exchange was recorded rather than
    # made by send(). Absent on rows that have no proposals, so existing receipt hashes and
    # their golden vectors are untouched.
    tool_calls: Optional[list] = None

    def __post_init__(self):
        if self.constitutional_issues is None:
            self.constitutional_issues = []

    def to_dict(self) -> dict:
        import dataclasses

        data = dataclasses.asdict(self)
        if data.get("tool_calls") is None:
            # Added to the schema after the fact: absent when unset, so a receipt sealed
            # before it existed still produces the same canonical bytes and the same hash.
            data.pop("tool_calls", None)
        return data


class HelixSession:
    """Multi-turn constitutional session host."""

    def __init__(
        self,
        model_fn: Callable[[list[dict]], str],
        model_name: str = "unknown",
        drift_threshold: Optional[DriftThreshold] = None,
        cedar_policy: Optional[Any] = None,
        store: Optional[ReceiptStore] = None,
        session_id: Optional[str] = None,
        _context: Optional[list] = None,
        _turn: int = 0,
        _last_chain_hash: str = "",
        journal: Optional[SessionJournal] = None,
    ):
        self.model_fn = model_fn
        self.model_name = model_name
        self.threshold = drift_threshold or DriftThreshold()
        self.cedar_policy = cedar_policy
        self.store = store or InMemoryReceiptStore()
        self.session_id = session_id or f"hsess-{uuid.uuid4().hex[:12]}"
        self._context: list[dict] = _context or []
        self._turn = _turn
        # One ledger per session: chain head, Merkle tree and leaf sequence, shared with
        # the adapter so inference receipts and action receipts are covered by one root.
        self._journal = journal or SessionJournal(self.store, self.session_id)
        if (
            _last_chain_hash
            and self._journal.seq == 0
            and _last_chain_hash != self._journal.chain_hash
        ):
            self._journal._chain_hash = _last_chain_hash

        if cedar_policy and hasattr(cedar_policy, "is_fail_closed") and cedar_policy.is_fail_closed:
            warnings.warn(
                f"Cedar policy is FAIL-CLOSED for session {self.session_id}. "
                f"Reason: {cedar_policy.validation_error}",
                RuntimeWarning,
                stacklevel=2,
            )

    # ------------------------------------------------------------------ #
    # Class methods — lifecycle
    # ------------------------------------------------------------------ #

    @classmethod
    def resume(
        cls,
        session_id: str,
        model_fn: Callable[[list[dict]], str],
        store: ReceiptStore,
        model_name: str = "unknown",
        drift_threshold: Optional[DriftThreshold] = None,
        cedar_policy: Optional[Any] = None,
    ) -> "HelixSession":
        """Reload a prior session from store, restoring context window."""
        receipts = store.get_session(session_id)
        if not receipts:
            raise ValueError(f"No session found: {session_id}")

        # Rebuild context from stored receipts
        context: list[dict] = system_messages()
        for r in receipts:
            context.append({"role": "user", "content": r["user_message"]})
            context.append({"role": "assistant", "content": r["assistant_response"]})

        last = receipts[-1]
        instance = cls(
            model_fn=model_fn,
            model_name=model_name,
            drift_threshold=drift_threshold,
            cedar_policy=cedar_policy,
            store=store,
            session_id=session_id,
            _context=context,
            _turn=last["turn"] + 1,
            _last_chain_hash=last["chain_hash"],
        )
        return instance

    @classmethod
    def attach(
        cls,
        session_id: str,
        store: ReceiptStore,
        model_name: str = "unknown",
        drift_threshold: Optional[DriftThreshold] = None,
    ) -> "HelixSession":
        """Bind to an existing session's journal without owning the model call.

        The recorder case: a proxy or sidecar sees exchanges that another process made, and
        needs this session's chain head, tree and sequence — not a conversation window and
        not a ``model_fn`` it will never call.
        """
        session = cls(
            model_fn=None,
            model_name=model_name,
            drift_threshold=drift_threshold,
            store=store,
            session_id=session_id,
        )
        turns = [
            r.get("turn") for r in store.get_session(session_id) if isinstance(r.get("turn"), int)
        ]
        session._turn = max(turns) + 1 if turns else 0
        return session

    # ------------------------------------------------------------------ #
    # Core — send
    # ------------------------------------------------------------------ #

    def send(self, message: str) -> JointReceipt:
        """Send a message, get a JointReceipt back."""
        if not self._context:
            self._context = system_messages()
        self._context.append({"role": "user", "content": message})

        response = self.model_fn(self._context)
        self._context.append({"role": "assistant", "content": response})

        return self.record_exchange(message, response)

    def record_exchange(
        self,
        user_message: str,
        assistant_response: str,
        *,
        model: Optional[str] = None,
        tool_calls: Optional[list] = None,
        turn: Optional[int] = None,
    ) -> JointReceipt:
        """Seal one model exchange that already happened, without making the call.

        For agents that call a model themselves — an agent process talking to a provider
        over HTTP cannot be made to pass its conversation through ``send()``, and asking it
        to is not on the table. This produces exactly the receipt ``send()`` would have
        produced for the same pair of messages, sealed into the same journal, so a session
        can mix owned and recorded exchanges and still replay as one chain under one root.

        ``tool_calls`` records what the model proposed (name and arguments per call). It is
        the claim half of the join: an action intent links to the proposal that named it,
        and a call with no recorded proposal is visibly unlinked rather than assumed.
        """
        # Duck Gate
        claims = extract_claims(assistant_response)
        drift = compute_drift(assistant_response, claims, method=DEFAULT_DRIFT_METHOD)
        tier = self.threshold.tier(drift)
        compliance = validate_response(assistant_response, source_prompt=user_message)

        # Cedar status
        cedar_status = "not_configured"
        cedar_policy_hash = None
        if self.cedar_policy:
            if hasattr(self.cedar_policy, "is_fail_closed") and self.cedar_policy.is_fail_closed:
                cedar_status = "fail_closed"
            else:
                cedar_status = "active"
                cedar_policy_hash = getattr(self.cedar_policy, "policy_hash", None)

        # Build receipt dict for hashing
        this_turn = self._turn if turn is None else turn
        exchange_id = hashlib.sha256(
            (self.session_id + str(this_turn) + str(time.time())).encode()
        ).hexdigest()[:16]

        ts = time.time()
        timestamp = (
            time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ts))
            + f".{int((ts % 1) * 1_000_000_000):09d}Z"
        )

        receipt_body = {
            "exchange_id": exchange_id,
            "session_id": self.session_id,
            "turn": this_turn,
            "timestamp": timestamp,
            "model": model or self.model_name,
            "user_message": user_message,
            "assistant_response": assistant_response,
            "claims": claims,
            "drift_score": round(drift, 4),
            "drift_tier": tier,
            "drift_method": DEFAULT_DRIFT_METHOD,
            "cedar_action": None,
            "cedar_authorized": None,
            "cedar_policy_hash": cedar_policy_hash,
            "cedar_reason": None,
            "cedar_status": cedar_status,
            "canonical_version": "1.0",
            "routing_decision": None,
            "routing_matched_policy": None,
            "routing_policy_version": None,
            "constitutional_compliant": compliance["compliant"],
            "constitutional_issues": compliance["issues"],
        }

        if tool_calls:
            # Sealed as part of the receipt body: what the model proposed cannot be edited
            # out afterwards without breaking this row's hash.
            receipt_body["tool_calls"] = tool_calls

        # Self-hash
        receipt_hash = hashlib.sha256(receipt_hash_bytes(receipt_body)).hexdigest()

        # Chain hash — links to all prior turns
        chain_hash = hashlib.sha256((self._last_chain_hash + receipt_hash).encode()).hexdigest()

        receipt = JointReceipt(
            **receipt_body,
            hash=receipt_hash,
            chain_hash=chain_hash,
        )

        # Sealed through the session journal so this leaf and the session's action leaves
        # share one root, one chain and one sequence. An exchange with no proposals seals a
        # body identical to what earlier versions wrote — a row must not gain a null field
        # just because the schema grew one, or every receipt hash in the estate changes.
        row = self._journal.seal({**receipt.to_dict(), "hash": None}, INFERENCE_RECEIPT)
        receipt.hash = row["hash"]
        receipt.chain_hash = row["chain_hash"]
        receipt.merkle_root = row["merkle_root"]
        self._turn = max(self._turn, this_turn) + 1

        return receipt

    # ------------------------------------------------------------------ #
    # Session management
    # ------------------------------------------------------------------ #

    def clear(self) -> None:
        """Wipe conversation history and receipt chain. Session ID stays active."""
        self._context = []
        self._turn = 0
        self._last_chain_hash = ""
        self.store.delete_session(self.session_id)

    def delete(self) -> None:
        """Remove session from store entirely."""
        self.store.delete_session(self.session_id)

    def export(self, fmt: str = "jsonl") -> str:
        """Serialize the full receipt chain. fmt: 'jsonl' or 'json'."""
        return self.store.export_session(self.session_id, fmt=fmt)

    def running_drift(self) -> float:
        """Weighted running drift across all turns in this session."""
        receipts = [
            r
            for r in self.store.get_session(self.session_id)
            if r.get("leaf_type", INFERENCE_RECEIPT) == INFERENCE_RECEIPT
        ]
        if not receipts:
            return 0.0
        total_drift = sum(r.get("drift_score", 0.0) for r in receipts)
        return round(total_drift / len(receipts), 4)

    @property
    def journal(self) -> SessionJournal:
        """The session ledger, shared with any adapter bound to this session."""
        return self._journal

    @property
    def _merkle(self) -> MerkleTree:
        """Backwards-compatible view of the journal's tree."""
        return self._journal._tree

    @property
    def _last_chain_hash(self) -> str:
        return self._journal.chain_hash

    @_last_chain_hash.setter
    def _last_chain_hash(self, value: str) -> None:
        self._journal._chain_hash = value

    @property
    def merkle_root(self) -> str | None:
        return self._journal.merkle_root

    def merkle_proof(self, turn: int) -> dict:
        """Inclusion proof for leaf ``turn`` — the leaf sequence, not the model's turn count.

        With no actions in the session the two are the same number; once tool calls share
        the ledger, leaf positions move on without the model taking a turn.
        """
        return self._journal.proof(turn)

    def merkle_all_roots(self) -> list[dict]:
        return self._journal.all_roots()

    # ------------------------------------------------------------------ #
    # Integrity check
    # ------------------------------------------------------------------ #

    def _compute_current_chain_hash(self) -> str:
        """Rebuild the chain hash from stored receipts.

        Reads all receipts from the store, recomputes the linear chain,
        and returns the last chain_hash. Returns empty string if no
        receipts exist.
        """
        receipts = self.store.get_session(self.session_id)
        if not receipts:
            return ""

        chain = ""
        for r in receipts:
            chain = hashlib.sha256((chain + r["hash"]).encode()).hexdigest()
        return chain

    def merkle_consistency_check(self) -> bool:
        """Validate chain_hash and Merkle tree are internally consistent.

        Three checks:
        1. Chain integrity — recompute chain_hash from stored receipts
        2. Merkle integrity — rebuild tree from receipt hashes
        3. Cross-check — verify each receipt's stored merkle_root matches
           the tree root at its turn

        Returns True if all checks pass (or no receipts to check).
        Logs warnings on any mismatch.
        """
        receipts = self.store.get_session(self.session_id)
        if not receipts:
            return True

        ok = True

        # Check 1: Chain hash integrity
        expected_chain = self._compute_current_chain_hash()
        if expected_chain != self._last_chain_hash:
            logger.warning(
                f"Chain hash mismatch at turn {self._turn}. "
                f"Expected: {expected_chain[:16]}..., "
                f"Stored: {self._last_chain_hash[:16]}..."
            )
            ok = False

        # Check 2: Merkle tree integrity — rebuild from typed leaves and compare root
        ordered = sorted(
            receipts, key=lambda r: (r.get("seq", 0), r.get("turn", 0), r.get("timestamp", ""))
        )
        leaf_hashes = [leaf_hash(r.get("leaf_type"), r["hash"]) for r in ordered]
        rebuilt = MerkleTree.from_leaves(leaf_hashes)
        if rebuilt.root != self._merkle.root:
            logger.warning(
                f"Merkle root mismatch at turn {self._turn}. "
                f"Rebuilt: {rebuilt.root[:16] if rebuilt.root else 'None'}..., "
                f"Current: {self._merkle.root[:16] if self._merkle.root else 'None'}..."
            )
            ok = False

        # Check 3: Cross-check each receipt's merkle_root
        for i, r in enumerate(receipts):
            stored_mr = r.get("merkle_root")
            tree_root = rebuilt.root_at(i)
            if stored_mr and tree_root and stored_mr != tree_root:
                logger.warning(
                    f"Receipt {i} merkle_root mismatch. "
                    f"Stored: {stored_mr[:16]}..., "
                    f"Tree: {tree_root[:16]}..."
                )
                ok = False

        return ok

    @property
    def turn(self) -> int:
        return self._turn

    @property
    def id(self) -> str:
        return self.session_id

    # ------------------------------------------------------------------ #
    # Context manager
    # ------------------------------------------------------------------ #

    def __enter__(self) -> "HelixSession":
        return self

    def __exit__(self, *_) -> None:
        pass

    def __repr__(self) -> str:
        return f"HelixSession(id={self.session_id!r}, turn={self._turn}, model={self.model_name!r})"
