"""Verify the routing context against ``routing.schema`` before any of it reaches Cedar.

Cedar is strict, and that strictness is worth keeping: handed ``task_complexity: "9"`` it raises an
evaluation error rather than comparing a string to a long, and handed ``has_consent: "true"`` it
fails the privacy forbid rather than treating a string as consent. The problem was never Cedar's
typing — it was what *we* did with the answer. A context the engine could not evaluate came back as
"no pool matched", and the no-match branch routes from a static table.

So the fix is to stop guessing at the boundary. Everything in the context is declared in the schema
with a type; verify the payload against that declaration, by name and by type, before evaluation:

* an attribute no policy can read is refused rather than carried along,
* a value whose Python type is not the declared Cedar type is refused — ``True`` is not a ``Long``,
  ``"true"`` is not a ``Bool``, a list is not a ``String``,
* a value that is not finite, or is enormous, is refused before it becomes work.

The declaration is read out of the schema file itself rather than restated here. A second copy of
the type list is a copy that drifts, and the drift is silent: the gate would verify against last
month's contract while Cedar enforced this month's.

Note what this is *not*: it is not a permit check. Verification says "Cedar can judge this", not
"this may proceed". Authorisation stays where it already is, in the policy.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

MAX_ATTRIBUTES = 32
MAX_STRING = 512
MAX_ABS_NUMBER = 10**9

_DECLARATION = re.compile(
    r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*\?\s*:\s*([A-Za-z_][A-Za-z0-9_]*)\s*,?\s*$"
)


class ContextRejected(Exception):
    """The context cannot be judged by the policy engine as written."""


def _action_block(schema_text: str, action: str) -> str:
    """Return the body of ``action "<action>" { ... }``, brace-matched."""
    start = schema_text.find(f'action "{action}"')
    if start < 0:
        raise ContextRejected(f'action "{action}" is not declared in the schema')
    open_brace = schema_text.find("{", start)
    if open_brace < 0:
        raise ContextRejected(f'action "{action}" has no body')
    depth = 0
    for index in range(open_brace, len(schema_text)):
        char = schema_text[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return schema_text[open_brace : index + 1]
    raise ContextRejected(f'action "{action}" body is not closed')


def declared_context_types(schema_path: str | Path, action: str = "infer") -> dict[str, str]:
    """The ``name -> Cedar type`` contract for one action's context, straight from the schema."""
    text = Path(schema_path).read_text()
    block = _action_block(text, action)

    context_at = block.find("context")
    if context_at < 0:
        return {}
    body = block[context_at:]

    depth = 0
    start = body.find("{")
    if start < 0:
        return {}
    end = len(body)
    for index in range(start, len(body)):
        if body[index] == "{":
            depth += 1
        elif body[index] == "}":
            depth -= 1
            if depth == 0:
                end = index
                break

    declared: dict[str, str] = {}
    for raw in body[start + 1 : end].splitlines():
        line = raw.split("//", 1)[0]
        match = _DECLARATION.match(line)
        if match:
            declared[match.group(1)] = match.group(2)
    if not declared:
        raise ContextRejected("the schema declares no context attributes for this action")
    return declared


def _is_long(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and abs(value) <= MAX_ABS_NUMBER


def _is_bool(value: object) -> bool:
    return isinstance(value, bool)


def _is_string(value: object) -> bool:
    return isinstance(value, str) and len(value) <= MAX_STRING


def _is_decimal(value: object) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and abs(value) <= MAX_ABS_NUMBER
    )


_PLAIN = {"Long": "integer", "Bool": "boolean", "String": "string", "decimal": "finite number"}

_CHECKS = {
    "Long": _is_long,
    "Bool": _is_bool,
    "String": _is_string,
    "decimal": _is_decimal,
}


def verify_context(
    context: dict, schema_path: str | Path, action: str = "infer"
) -> dict[str, object]:
    """Return the context unchanged if every attribute matches its declared type.

    Raises :class:`ContextRejected` naming the first offending attribute. The refusal carries the
    attribute name and the expected type — enough to fix the caller, and enough to see in a receipt
    what was refused and why.
    """
    if not isinstance(context, dict):
        raise ContextRejected(f"context must be a mapping, got {type(context).__name__}")
    if len(context) > MAX_ATTRIBUTES:
        raise ContextRejected(
            f"context carries {len(context)} attributes; the schema declares at most "
            f"{MAX_ATTRIBUTES} — refusing before evaluation rather than paying for the walk"
        )

    declared = declared_context_types(schema_path, action)

    for key, value in context.items():
        if key not in declared:
            raise ContextRejected(
                f"attribute {key!r} is not declared in the schema; no policy can read it, so "
                f"passing it through would only be a way to look evaluated"
            )
        expected = declared[key]
        check = _CHECKS.get(expected)
        if check is None:
            raise ContextRejected(
                f"attribute {key!r} is declared as {expected!r}, which this verifier does not know "
                f"how to check — refusing rather than assuming it is safe"
            )
        if not check(value):
            wanted = _PLAIN.get(expected, expected)
            shown = repr(value)
            if len(shown) > 40:
                shown = shown[:40] + "..."
            raise ContextRejected(
                f"attribute {key!r} must be {expected} ({wanted}), "
                f"got {type(value).__name__} {shown}"
            )
    return context
