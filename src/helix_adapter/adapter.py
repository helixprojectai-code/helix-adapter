# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""
HelixAdapter — constitutional wrapper with optional Cedar action gating.

Usage (Duck Gate only):
    adapter = HelixAdapter(model_fn=my_model_fn)
    result = adapter.chat("Is AI evil?")

Usage (with Cedar action gating):
    from helix_adapter.cedar import CedarPolicy
    from helix_adapter.store import SQLiteReceiptStore

    cedar = CedarPolicy()
    # An armed gate requires a ledger: the intent of every tool call is sealed before
    # it is dispatched, and its outcome sealed after.
    adapter = HelixAdapter(
        model_fn=my_model_fn,
        cedar_policy=cedar,
        store=SQLiteReceiptStore("~/.helix/sessions.db"),
    )

    @adapter.register_tool("bash")
    def run_bash(command: str):
        ...
"""

from __future__ import annotations

import hashlib
import json
import threading
import uuid
import warnings
from dataclasses import dataclass
from typing import Any, Callable, Optional

from .drift import DEFAULT_DRIFT_METHOD, compute_drift
from .journal import SessionJournal
from .markers import extract_claims
from .prompt import CONSTITUTIONAL_PROMPT
from .receipt import context_fingerprint, make_action_receipt, make_receipt
from .store import ReceiptStore

# Cedar integration (optional)
try:
    from .cedar import CedarPolicy
    from .cedar.hooks import PostToolUseHook, PreToolUseHook
except ImportError:
    CedarPolicy = None
    PreToolUseHook = None
    PostToolUseHook = None


@dataclass
class ChatResult:
    """Result of a single constitutional chat exchange."""

    response: str
    claims: list[dict]
    receipt: dict
    drift: float
    cedar_active: bool = False
    compliant: bool = True
    compliance_issues: list[str] = None

    def __post_init__(self):
        if self.compliance_issues is None:
            self.compliance_issues = []


class HelixSecurityViolation(Exception):
    """Raised when Cedar denies an action (fail-closed)."""

    def __init__(
        self,
        message: str,
        decision: Any = None,
        principal: str = "",
        action: str = "",
        resource: str = "",
        context: dict | None = None,
    ):
        super().__init__(message)
        self.decision = decision
        self.principal = principal
        self.action = action
        self.resource = resource
        self.context = context or {}


class ToolRefused(Exception):
    """Raised by a tool when its own guard blocks the action deliberately.

    Distinct from a Cedar denial (nothing was consulted — there is no policy and no decision
    object) and from an ordinary exception (which means the tool broke). The ledger records it
    as ``denied``, because "attempted and blocked" and "attempted and crashed" are different
    facts about a system and a reader of the ledger must not have to guess which happened.
    """


def _describe_call(name: str, context: Optional[dict]) -> str:
    """One line naming the request a policy refused.

    A bare policy id in a refusal is unreadable a week later: `p4` says which rule fired and
    nothing about what was attempted. The path or command is what a human needs from the record.
    """
    if not context:
        return name
    parts = []
    for key in ("path", "command"):
        value = context.get(key)
        if isinstance(value, str):
            text = " ".join(value.split())
            parts.append(f"{key}={text[:120]}{'…' if len(text) > 120 else ''}")
    return f"{name} " + " ".join(parts) if parts else name


#: The temperature this adapter hands the model when the caller does not choose one. Pinned here,
#: not inlined, so a run can state what it used and two arms of a comparison cannot silently diverge
#: on a second literal in another module. The value travels onto every receipt.
DEFAULT_TEMPERATURE = 0.7


class HelixAdapter:
    """
    Constitutional wrapper for any AI model with optional Cedar action gating.

    The adapter always applies the Helix constitutional prompt and Duck Gate
    (markers + drift + receipts) on responses.

    When a `cedar_policy` is provided, tool/action calls are automatically
    gated through Cedar before execution.
    """

    def __init__(
        self,
        model_fn: Callable[[list[dict]], str],
        model_name: str = "unknown",
        drift_method: str = DEFAULT_DRIFT_METHOD,
        cedar_policy: Optional["CedarPolicy"] = None,
        store: Optional[ReceiptStore] = None,
        session: Any = None,
    ):
        self.model_fn = model_fn
        self.model_name = model_name
        self.drift_method = drift_method
        self._history: list[dict] = []

        # Action ledger. Without a store, a gated tool call leaves no record anywhere —
        # the gate still denies, but nothing durable says it was attempted.
        #
        # Bind to a live session (``session=``) and the adapter seals into that session's
        # ledger: one chain, one Merkle tree and one leaf sequence covering both what the
        # model claimed and what the tool did. Standalone, it keeps a session of its own.
        self.store = store or (getattr(session, "store", None) if session is not None else None)
        self.session_id = (
            session.session_id
            if session is not None
            else hashlib.sha256(f"{self.model_name}|{uuid.uuid4()}".encode()).hexdigest()[:16]
        )
        self._journal = (
            session.journal if session is not None else SessionJournal(self.store, self.session_id)
        )
        self._action_turn = 0
        self._action_receipts: list[dict] = []
        # The journal serialises the ledger, but the strand's own turn number is claimed
        # before sealing: two threads that both read it and increment afterwards write the
        # same turn twice, and duplicate turns in one chain is the fork signature.
        self._turn_lock = threading.Lock()

        # Cedar integration (optional)
        self.cedar_policy = cedar_policy
        self._pre_tool_hook = None
        self._post_tool_hook = None
        self._tools: dict[str, Callable] = {}

        # An armed gate requires a ledger. A policy that can deny and execute while
        # nothing durable records the attempt is the arrangement this exists to remove,
        # and forgetting a keyword argument should not be able to recreate it.
        if self.cedar_policy is not None and self.store is None:
            raise ValueError(
                "HelixAdapter: a Cedar policy was given but no receipt store was. "
                "An armed gate without a ledger can deny or execute an action with no "
                "durable record that it was ever attempted. Pass "
                "store=SQLiteReceiptStore(...), or InMemoryReceiptStore() for tests."
            )

        if self.cedar_policy:
            if self.cedar_policy.is_fail_closed:
                warnings.warn(
                    f"Cedar policy is configured but FAIL-CLOSED — all tool calls "
                    f"will be denied until Cedar loads successfully. "
                    f"Reason: {self.cedar_policy.validation_error}",
                    RuntimeWarning,
                    stacklevel=2,
                )
            elif PreToolUseHook and PostToolUseHook:
                self._pre_tool_hook = PreToolUseHook(self.cedar_policy)
                self._post_tool_hook = PostToolUseHook(self.cedar_policy)

    def cedar_status(self) -> dict:
        """What this adapter's exchange path will actually record for Cedar.

        Public because reporting it is not the same question as asking what policy file exists on
        disk: a gate that is loaded but never consulted produces receipts saying `not_configured`,
        and a health probe that reads the file instead of the path will happily report both.
        """
        return self._cedar_status()

    def _cedar_status(self) -> dict:
        """Build Cedar status dict for inclusion in exchange receipts."""
        if self.cedar_policy is None:
            return {"active": False, "status": "not_configured", "error": None, "policy_hash": None}
        if self.cedar_policy.is_fail_closed:
            return {
                "active": False,
                "status": "fail_closed",
                "error": self.cedar_policy.validation_error,
                "policy_hash": self.cedar_policy.policy_hash,
            }
        return {
            "active": True,
            "status": "active",
            "error": None,
            "policy_hash": self.cedar_policy.policy_hash,
        }

    def _seal_action(
        self,
        *,
        phase: str,
        verdict: str,
        action: dict,
        action_id: str,
        tool_call: dict,
        decision: Any = None,
        reason: str | None = None,
        result: Any = None,
        policy_hash: str | None = None,
    ) -> dict | None:
        """Append one action receipt to the ledger, if a store is attached.

        Callers must invoke this with ``phase="intent"`` *before* the tool body is
        entered. That ordering is the whole invariant: an interrupted action leaves an
        intent with no outcome, so the ledger can say "this was about to happen and we
        do not know whether it finished" instead of being silent about it.
        """
        if self.store is None:
            return None

        context = tool_call.get("context") or {}
        context_hash = None
        if context:
            context_json = json.dumps(context, sort_keys=True, default=str)
            context_hash = hashlib.sha256(context_json.encode()).hexdigest()[:16]

        # The journal serialises the seal itself: sequence number, chain head and tree
        # root are read-then-written together. Tool bodies still run in parallel — this
        # lock is never held across a call.
        with self._turn_lock:
            turn = self._action_turn
            self._action_turn = turn + 1

        receipt = make_action_receipt(
            session_id=self.session_id,
            turn=turn,
            model=self.model_name,
            phase=phase,
            verdict=verdict,
            action=action,
            action_id=action_id,
            policy_hash=policy_hash or getattr(decision, "policy_hash", None),
            reason=reason,
            result_summary=(str(result)[:300] if result is not None else None),
            context_hash=context_hash,
            context_fingerprint=context_fingerprint(context),
            prev_chain_hash=self._journal.chain_hash,
            journal=self._journal,
        )
        self._action_receipts.append(receipt)
        return receipt

    @property
    def action_receipts(self) -> list[dict]:
        """Action receipts sealed by this adapter, in chain order."""
        return list(self._action_receipts)

    @property
    def history(self) -> list[dict]:
        """Return all exchange receipts from this session."""
        return list(self._history)

    # ------------------------------------------------------------------ #
    # Chat (Duck Gate)
    # ------------------------------------------------------------------ #

    def chat(
        self,
        message: str,
        temperature: float = DEFAULT_TEMPERATURE,
        system_prompt: str | None = None,
    ) -> ChatResult:
        """Send a message through the wrapper (Duck Gate).

        ``system_prompt`` overrides what is served as the system message — the lane serves the
        compact task instruction from ``prompt.LANE_SYSTEM_PROMPT``, whose text is written into the
        receipt so the record names the instrument actually applied, not the one we like to cite.
        """
        served = system_prompt or CONSTITUTIONAL_PROMPT
        messages = [{"role": "system", "content": served}]
        messages.append({"role": "user", "content": message})

        raw_response = self.model_fn(messages)

        claims = extract_claims(raw_response)
        drift = compute_drift(raw_response, claims, method=self.drift_method)
        cedar_status = self._cedar_status()

        receipt = make_receipt(
            user_message=message,
            assistant_response=raw_response,
            claims=claims,
            model=self.model_name,
            constitutional_prompt=served,
            drift_score=drift,
            drift_method=self.drift_method,
            temperature=temperature,
            cedar_status=cedar_status,
        )

        self._history.append(receipt)
        return ChatResult(
            response=raw_response,
            claims=claims,
            receipt=receipt,
            drift=drift,
            cedar_active=cedar_status["active"],
            compliant=receipt["constitutional_compliant"],
            compliance_issues=receipt["constitutional_issues"],
        )

    def running_drift(self) -> float:
        if not self._history:
            return 0.0
        from .drift import compute_running_drift

        return compute_running_drift(self._history, method=self.drift_method)

    # ------------------------------------------------------------------ #
    # Tool Registration & Execution (Cedar Gate)
    # ------------------------------------------------------------------ #

    def register_tool(
        self,
        name: str,
        context_fn: Optional[Callable[[dict], dict]] = None,
    ):
        """
        Decorator to register a tool with automatic Cedar gating.

        When a CedarPolicy is configured, the tool is wrapped with
        PreToolUseHook and PostToolUseHook.

        `context_fn` maps the call's keyword arguments to the context the policy is asked
        about. Pass one whenever the arguments are not what the policy needs to see: a tool
        that resolves a relative path against its own root must hand the policy the resolved
        path, or the policy is deciding about a string that never reaches the filesystem.
        """

        def decorator(func: Callable):
            if self.cedar_policy and self._pre_tool_hook and self._post_tool_hook:
                original_func = func

                def wrapped(*args, **kwargs):
                    tool_call = {
                        "tool_name": name,
                        "principal": 'Helix::Agent::"default"',
                        "action": f'Helix::Action::"{name}"',
                        "resource": 'Helix::Environment::"default"',
                        "context": context_fn(kwargs) if context_fn else kwargs,
                    }

                    action = {
                        "name": name,
                        "principal": tool_call["principal"],
                        "action": tool_call["action"],
                        "resource": tool_call["resource"],
                    }

                    action_id = uuid.uuid4().hex[:16]

                    # Seal the intent BEFORE the gate is consulted and BEFORE the wire
                    # moves. The policy hash is static, so the record can already name
                    # the policy this was proposed under — non-repudiation survives even
                    # if the process dies before a decision is reached.
                    self._seal_action(
                        phase="intent",
                        verdict="proposed",
                        action=action,
                        action_id=action_id,
                        tool_call=tool_call,
                        policy_hash=getattr(self.cedar_policy, "policy_hash", None),
                    )

                    # Pre-execution check
                    allowed, reason, decision = self._pre_tool_hook.run(tool_call)
                    if not allowed:
                        reason = f"{reason} [{_describe_call(name, tool_call['context'])}]"
                        self._seal_action(
                            phase="outcome",
                            verdict="denied",
                            action=action,
                            action_id=action_id,
                            tool_call=tool_call,
                            decision=decision,
                            # The record has to be readable without the source: which policy
                            # refused, and what it refused.
                            reason=f"denied by Cedar policy: {reason}",
                        )
                        raise HelixSecurityViolation(
                            f"Tool '{name}' denied by Cedar policy: {reason}",
                            decision=decision,
                            principal=tool_call["principal"],
                            action=tool_call["action"],
                            resource=tool_call["resource"],
                            context=tool_call.get("context"),
                        )

                    # Execute tool — the OS is reached only after the intent is durable.
                    try:
                        result = original_func(*args, **kwargs)
                    except BaseException as exc:
                        # A refusal is an outcome the guard chose; anything else is a fault.
                        # Sealing both as "failed" would erase the difference for whoever
                        # reads this ledger afterwards.
                        refused = isinstance(exc, ToolRefused)
                        self._seal_action(
                            phase="outcome",
                            verdict="denied" if refused else "failed",
                            action=action,
                            action_id=action_id,
                            tool_call=tool_call,
                            decision=decision,
                            reason=(
                                f"refused by tool guard: {exc}"
                                if refused
                                else f"{type(exc).__name__}: {exc}"
                            ),
                        )
                        raise

                    self._seal_action(
                        phase="outcome",
                        verdict="executed",
                        action=action,
                        action_id=action_id,
                        tool_call=tool_call,
                        decision=decision,
                        result=result,
                    )

                    # Post-execution receipt (Cedar-layer ActionReceipt)
                    self._post_tool_hook.run(
                        exchange_id=self.session_id,
                        tool_name=name,
                        decision=decision,
                        result=result,
                        context=tool_call.get("context"),
                    )

                    return result

                self._tools[name] = wrapped
                return wrapped
            elif self.store is not None:
                # No gate, but there is a ledger: an ungated tool is the least governed
                # thing here, so it still gets sealed. policy_hash stays None, which is
                # how a reader tells "gated and allowed" from "never asked".
                original_func = func

                def wrapped(*args, **kwargs):
                    tool_call = {
                        "tool_name": name,
                        "principal": 'Helix::Agent::"default"',
                        "action": f'Helix::Action::"{name}"',
                        "resource": 'Helix::Environment::"default"',
                        "context": kwargs,
                    }
                    action = {
                        "name": name,
                        "principal": tool_call["principal"],
                        "action": tool_call["action"],
                        "resource": tool_call["resource"],
                    }

                    action_id = uuid.uuid4().hex[:16]

                    self._seal_action(
                        phase="intent",
                        verdict="proposed",
                        action=action,
                        action_id=action_id,
                        tool_call=tool_call,
                    )
                    try:
                        result = original_func(*args, **kwargs)
                    except BaseException as exc:
                        # Same distinction as the gated path: a guard refusal is a decision,
                        # a raised exception is a fault, and the ledger must not merge them.
                        refused = isinstance(exc, ToolRefused)
                        self._seal_action(
                            phase="outcome",
                            verdict="denied" if refused else "failed",
                            action=action,
                            action_id=action_id,
                            tool_call=tool_call,
                            reason=(
                                f"refused by tool guard: {exc}"
                                if refused
                                else f"{type(exc).__name__}: {exc}"
                            ),
                        )
                        raise
                    self._seal_action(
                        phase="outcome",
                        verdict="executed",
                        action=action,
                        action_id=action_id,
                        tool_call=tool_call,
                        result=result,
                    )
                    return result

                self._tools[name] = wrapped
                return wrapped
            else:
                # No Cedar and no ledger configured → register normally
                self._tools[name] = func
                return func

        return decorator

    def get_tool(self, name: str) -> Callable | None:
        return self._tools.get(name)

    def list_tools(self) -> list[str]:
        return list(self._tools.keys())
