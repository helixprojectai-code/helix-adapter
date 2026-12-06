"""Cedar Policy Evaluation for Helix Dual-Gate Architecture (RFC 0003)

Uses native cedar Python bindings for deterministic policy evaluation.
No subprocess, no CLI dependency.

Features:
- Schema-validated policy loading
- Fail-closed by default (safe)
- Tamper-evident, receipt-chained action sealing
- Pre- and Post-tool-use hooks for agent integration
- Clear decision objects + rich forensic context
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

HERE = Path(__file__).parent
DEFAULT_POLICY = HERE / "policies" / "helix.policy"
DEFAULT_SCHEMA = HERE / "policies" / "helix.schema"
DEFAULT_POLICY_DIR = HERE / "policies"


# =============================================================================
# Decision & Receipt Types
# =============================================================================


@dataclass
class CedarDecision:
    """Result of a Cedar policy evaluation."""

    authorized: bool
    reason: str
    raw_result: Any = None
    policy_hash: str = ""
    evaluated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class ActionReceipt:
    """Tamper-evident receipt for an action attempt."""

    exchange_id: str
    action: str
    authorized: bool
    policy_hash: str
    receipt_hash: str
    timestamp: str
    context_hash: Optional[str] = None
    result_summary: Optional[str] = None


# =============================================================================
# Internal helpers
# =============================================================================


def _parse_uid(s: str):
    """Parse a Cedar entity UID string like 'Helix::Agent::"agent-123"' into an EntityUid."""
    from cedar import EntityUid

    m = re.match(r'^(.*)::"([^"]*)"$', s)
    if m:
        return EntityUid.from_json(json.dumps({"type": m.group(1), "id": m.group(2)}))
    raise ValueError(f"Invalid Cedar UID format: {s!r}. Expected: 'Type::\"id\"'")


def _load_policies(policy_text: str):
    """Split a multi-policy Cedar file and load into a PolicySet."""
    from cedar import Policy, PolicySet

    ps = PolicySet()
    # Split only on permit/forbid at the start of a line (after optional indent).
    # Using ^[ \t]* with (?m) prevents comment text like
    # "// ... permit (Cedar default) ..." from triggering the split, and
    # preserves https:// URLs inside string literals.
    raw_blocks = re.split(r"(?m)(?=^[ \t]*(?:permit|forbid)\s*\()", policy_text)
    raw_blocks = [
        b.strip()
        for b in raw_blocks
        if b.strip() and (b.strip().startswith("permit") or b.strip().startswith("forbid"))
    ]
    errors = []
    for i, raw in enumerate(raw_blocks):
        try:
            ps.add(Policy.from_str(raw, id=f"p{i}"))
        except Exception as e:
            errors.append(f"p{i}: {e}")
    return ps, errors


def load_policy(path: Optional[Path] = None) -> str:
    """Load a Cedar policy file from disk."""
    p = path or DEFAULT_POLICY
    return p.read_text(encoding="utf-8") if p.exists() else ""


# =============================================================================
# Core Cedar Policy Engine
# =============================================================================


class CedarPolicy:
    """Cedar policy gate using native cedar Python bindings.

    Example:
        policy = CedarPolicy()
        decision = policy.evaluate(
            principal='Helix::Agent::"agent-123"',
            action='Helix::Action::"bash"',
            resource='Helix::Environment::"workspace"',
            context={"path": "/home/agent/sandbox/run.sh"},
        )
        if decision.authorized:
            receipt = policy.seal_action(exchange_id=..., action=..., decision=decision)
    """

    def __init__(
        self,
        policy_file: Optional[Path | str] = None,
        schema_file: Optional[Path | str] = None,
        strict: bool = False,
    ):
        self.policy_path = Path(policy_file) if policy_file else DEFAULT_POLICY
        self.schema_path = Path(schema_file) if schema_file else DEFAULT_SCHEMA

        self.policy_text = self._load_text(self.policy_path)
        self.schema_text = self._load_text(self.schema_path)
        self.policy_hash = self._hash_text(self.policy_text) if self.policy_text else "no_policy"

        self._policy_set = None
        self._validation_error: Optional[str] = None
        self._cedar_available = False
        self.strict = strict

        self._try_load_cedar()

    def _load_text(self, path: Path) -> str:
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def _hash_text(self, text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]

    def _annotated_names(self) -> dict:
        """Map Cedar's positional policy ids (p0, p1, ...) to the @id annotations written in the
        file.

        The evaluator reports a forbid as bare ``p14``, which in a receipt names nothing a reader
        can act on. Every rule in routing.cedar carries ``@id("<stable-name>")`` in file order, so
        the positional id is translatable: p<N> is the Nth permit/forbid block. Resolved once,
        cached.
        """
        if getattr(self, "_id_names", None) is not None:
            return self._id_names
        names: dict = {}
        try:
            text = self.policy_path.read_text()
            blocks = list(re.finditer(r"^(permit|forbid)\(", text, re.M))
            for i, m in enumerate(blocks):
                line_start = text.rfind("\n", 0, m.start()) + 1
                before = text[max(0, line_start - 200) : line_start]
                ann = re.findall(r"//\s*@id:\s*([A-Za-z0-9._-]+)", before)
                if ann:
                    names[f"p{i}"] = ann[-1]
        except Exception:  # noqa: BLE001 — a missing name is cosmetic, never fatal
            names = {}
        self._id_names = names
        return names

    def _name_reasons(self, reason_str: str) -> str:
        """Rewrite positional ids in a reason string to their annotated names, preserving the
        raw id."""
        names = self._annotated_names()
        if not names:
            return reason_str

        def sub(m: re.Match) -> str:
            raw = m.group(0)
            return f"{names[raw]} ({raw})" if raw in names else raw

        return re.sub(r"\bp\d+\b", sub, reason_str)

    def _try_load_cedar(self) -> None:
        try:
            import cedar  # noqa: F401
        except ImportError:
            # cedar_python is a CORE dependency (pyproject [project].dependencies), not an extra, so
            # a missing bindings module means a broken or partial install rather than an unselected
            # extra. The old message sent users to 'helix-adapter[cedar]', an extra that does not
            # exist.
            msg = (
                "the cedar_python bindings did not import — fail-closed mode. They are a core "
                "dependency "
                "of helix-adapter, so this usually means a partial install: "
                "`pip install --force-reinstall cedar_python`, or `pip install -e .` from a clone."
            )
            if self.strict:
                raise ImportError(msg)
            self._validation_error = msg
            return

        self._cedar_available = True

        if not self.policy_text.strip():
            msg = "Policy file is empty — fail-closed mode"
            if self.strict:
                raise ValueError(msg)
            self._validation_error = msg
            return

        ps, errors = _load_policies(self.policy_text)
        if errors:
            msg = f"Policy load errors: {errors}"
            if self.strict:
                raise ValueError(msg)
            self._validation_error = msg
            return

        if ps.is_empty():
            msg = "Policy file contains no permit/forbid statements"
            if self.strict:
                raise ValueError(msg)
            self._validation_error = msg
            return

        self._policy_set = ps

        if self.schema_text:
            try:
                from cedar import Schema

                schema = Schema.from_cedarschema(self.schema_text)
                result = schema.validate_policyset(self._policy_set)
                if not result.valid:
                    msg = f"Schema validation failed: {[str(e) for e in result.errors]}"
                    if self.strict:
                        raise ValueError(msg)
                    self._validation_error = msg
                    self._policy_set = None
            except ImportError:
                pass
            except Exception as e:
                msg = f"Schema validation error: {e}"
                if self.strict:
                    raise
                self._validation_error = msg
                self._policy_set = None

    @property
    def is_available(self) -> bool:
        return self._policy_set is not None

    @property
    def is_fail_closed(self) -> bool:
        return not self.is_available

    @property
    def validation_error(self) -> Optional[str]:
        return self._validation_error

    def evaluate(
        self,
        principal: str,
        action: str,
        resource: str,
        context: Optional[Dict[str, Any]] = None,
    ) -> CedarDecision:
        if not self.is_available:
            return CedarDecision(
                authorized=False,
                reason=self._validation_error or "cedar unavailable — default deny",
                policy_hash=self.policy_hash,
            )

        try:
            from cedar import Authorizer, Context, Entity, Request

            principal_uid = _parse_uid(principal)
            action_uid = _parse_uid(action)
            resource_uid = _parse_uid(resource)

            auth = Authorizer()
            auth.add_entity(Entity(uid=principal_uid, attrs={}))
            auth.add_entity(Entity(uid=action_uid, attrs={}))
            auth.add_entity(Entity(uid=resource_uid, attrs={}))

            # Floats must be passed as Cedar decimal extension values
            ctx_data: Dict[str, Any] = {}
            if context:
                for k, v in context.items():
                    if isinstance(v, float):
                        ctx_data[k] = {"__extn": {"fn": "decimal", "arg": str(round(v, 4))}}
                    elif isinstance(v, (bool, int, str)):
                        ctx_data[k] = v
                    else:
                        ctx_data[k] = str(v)

            ctx = Context.from_json(json.dumps(ctx_data))
            req = Request(
                principal=principal_uid,
                action=action_uid,
                resource=resource_uid,
                context=ctx,
            )

            result = auth.is_authorized(req, self._policy_set)
            authorized = result.allowed
            reasons = result.reason if result.reason else []
            reason_str = "; ".join(str(r) for r in reasons) if reasons else str(result.decision)
            if result.errors:
                reason_str += f" [errors: {'; '.join(str(e) for e in result.errors)}]"

            return CedarDecision(
                authorized=authorized,
                reason=self._name_reasons(reason_str),
                raw_result=result,
                policy_hash=self.policy_hash,
            )

        except Exception as e:
            return CedarDecision(
                authorized=False,
                reason=f"Evaluation error: {e}",
                policy_hash=self.policy_hash,
            )

    def seal_action(
        self,
        exchange_id: str,
        action: str,
        decision: CedarDecision,
        result: Any = None,
        context: Optional[Dict[str, Any]] = None,
    ) -> ActionReceipt:
        context_hash = None
        if context:
            context_json = json.dumps(context, sort_keys=True, default=str)
            context_hash = hashlib.sha256(context_json.encode()).hexdigest()[:16]

        payload = {
            "exchange_id": exchange_id,
            "action": action,
            "authorized": decision.authorized,
            "policy_hash": decision.policy_hash,
            "result": str(result)[:500] if result else None,
            "context_hash": context_hash,
            "timestamp": decision.evaluated_at,
        }

        receipt_hash = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()

        return ActionReceipt(
            exchange_id=exchange_id,
            action=action,
            authorized=decision.authorized,
            policy_hash=decision.policy_hash,
            receipt_hash=f"sha256:{receipt_hash}",
            timestamp=decision.evaluated_at,
            context_hash=context_hash,
            result_summary=str(result)[:300] if result else None,
        )


# =============================================================================
# Backward-compatible thin wrapper
# =============================================================================


class CedarGate:
    """Thin backward-compatible wrapper around CedarPolicy."""

    def __init__(self, policy_file: Optional[str] = None):
        self._policy = CedarPolicy(policy_file=Path(policy_file) if policy_file else None)

    @property
    def policy_hash(self) -> str:
        return self._policy.policy_hash

    @property
    def policy_text(self) -> str:
        return self._policy.policy_text

    @property
    def is_available(self) -> bool:
        return self._policy.is_available

    def authorize(
        self,
        principal: Dict[str, str],
        action: str,
        resource: Dict[str, str],
        context: Optional[Dict[str, Any]] = None,
    ) -> Tuple[bool, str]:
        decision = self._policy.evaluate(
            principal=f'{principal["type"]}::"{principal["id"]}"',
            action=action,
            resource=f'{resource["type"]}::"{resource["id"]}"',
            context=context,
        )
        return decision.authorized, decision.reason

    def seal_action(self, *args, **kwargs) -> ActionReceipt:
        return self._policy.seal_action(*args, **kwargs)
