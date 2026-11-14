"""Anonymous per-visitor caps for a public trial endpoint.

WHY THIS EXISTS

The package's own demo page is a fixture and says so. A *live* page is a different animal: it costs
money per question, it is reachable by anyone with the URL, and it will be found by scrapers. The
options are a sign-up wall (which retail shape A exists to avoid) or a cheap anonymous cap. This is
the cap.

DESIGN, AND WHAT IT DELIBERATELY DOES NOT DO

  * **No identity.** The visitor is a random id in a signed cookie. No email, no account, no IP
    stored, nothing that makes the request attributable to a person. Collecting identity in order to
    enforce a spending cap creates a privacy liability larger than the abuse it prevents, and the
    privacy sentence on the page then has to grow into a policy.
  * **Two ceilings, because one is not enough.** A per-visitor ceiling alone is defeated by deleting
    a cookie; it exists to make normal use finite, not to stop a determined person. The global
    ceiling is what actually bounds the bill, so it is the one set against the compute budget.
  * **Off unless configured.** With no secret or no caps, every function is a no-op and the endpoint
    behaves exactly as it did before. A test bench must not start refusing calls because a trial
    feature exists.
  * **Counted in decisions, not tokens.** The chat path returns a labelled answer, not a token
    count, so the page cannot meter spend precisely. Decisions x the worst-case price per decision
    is the honest bound, and the numbers are published in the deployment profile rather than
    guessed at here.

    HELIX_TRIAL_COOKIE_SECRET=<random, 32+ bytes>   # enables the gate; absent means no gate
    HELIX_TRIAL_VISITOR_DECISIONS=20                # per visitor per UTC month
    HELIX_TRIAL_GLOBAL_DECISIONS=300                # all visitors per UTC day
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets

from . import meter

COOKIE_NAME = "helix_trial"
GLOBAL_TENANT = "__trial_global__"
"""The meter tenant that every visitor shares, for the global ceiling. Doubles as a reserved name:
a visitor id is a 32-character hex string, so it can never collide with this."""

VISITOR_PERIOD = "month"
GLOBAL_PERIOD = "day"


def _int(var: str) -> int:
    try:
        return int(os.environ.get(var, "0") or 0)
    except ValueError:
        return 0


def config() -> dict:
    """The gate's settings, read fresh so a test or a reload can change them."""
    secret = os.environ.get("HELIX_TRIAL_COOKIE_SECRET", "")
    visitor = _int("HELIX_TRIAL_VISITOR_DECISIONS")
    global_cap = _int("HELIX_TRIAL_GLOBAL_DECISIONS")
    return {
        "secret": secret,
        "visitor": visitor,
        "global": global_cap,
        "enabled": bool(secret) and (visitor > 0 or global_cap > 0),
    }


def new_visitor_id() -> str:
    return secrets.token_hex(16)


def sign(visitor_id: str, secret: str) -> str:
    """Sign an id so a visitor cannot mint fresh identities by hand-editing the cookie."""
    return hmac.new(secret.encode(), visitor_id.encode(), hashlib.sha256).hexdigest()[:32]


def verify(token: str, secret: str) -> str | None:
    """The visitor id inside a signed cookie, or None if the token is not one we issued."""
    if not token or "." not in token:
        return None
    visitor_id, _, signature = token.partition(".")
    if not visitor_id or len(visitor_id) != 32:
        return None
    if not hmac.compare_digest(sign(visitor_id, secret), signature):
        return None
    return visitor_id


def cookie_value(visitor_id: str) -> str:
    cfg = config()
    return f"{visitor_id}.{sign(visitor_id, cfg['secret'])}"


def visitor_from(request) -> tuple[str | None, bool]:
    """Resolve the caller to a visitor id.

    Returns ``(visitor_id, needs_cookie)``. When the gate is disabled the id is None and the caller
    should behave as it always has.
    """
    cfg = config()
    if not cfg["enabled"]:
        return None, False
    raw = ""
    try:
        raw = request.cookies.get(COOKIE_NAME, "") or ""
    except AttributeError:  # a request object without cookies (unit tests, CLI paths)
        raw = ""
    existing = verify(raw, cfg["secret"])
    if existing:
        return existing, False
    return new_visitor_id(), True


def check(visitor_id: str | None) -> dict:
    """Whether this visitor may ask another question right now.

    Both ceilings are checked before the model is called: a refused request must not cost anything.
    """
    cfg = config()
    if not cfg["enabled"] or visitor_id is None:
        return {
            "allowed": True,
            "reason": "",
            "enabled": False,
            "visitor_remaining": None,
            "global_remaining": None,
            "visitor_cap": cfg["visitor"],
            "global_cap": cfg["global"],
        }

    reasons = []
    visitor_remaining = None
    global_remaining = None

    if cfg["visitor"]:
        used = meter.read(visitor_id, period=VISITOR_PERIOD)["decisions"]
        visitor_remaining = max(cfg["visitor"] - used, 0)
        if visitor_remaining <= 0:
            reasons.append("visitor")
    if cfg["global"]:
        used = meter.read(GLOBAL_TENANT, period=GLOBAL_PERIOD)["decisions"]
        global_remaining = max(cfg["global"] - used, 0)
        if global_remaining <= 0:
            reasons.append("global")

    return {
        "allowed": not reasons,
        "reason": ",".join(reasons),
        "enabled": True,
        "visitor_remaining": visitor_remaining,
        "global_remaining": global_remaining,
        "visitor_cap": cfg["visitor"],
        "global_cap": cfg["global"],
    }


def begin(visitor_id: str | None) -> dict:
    """Reserve one question against both ceilings, atomically, before the model is called.

    ``check`` reads and ``record`` writes, so between them — and the window is the whole model call
    — a burst of requests all fit under the same cap. This takes the decision up front in one
    statement per ceiling, and hands it back if either cap refuses or the call fails.
    """
    cfg = config()
    if not cfg["enabled"] or visitor_id is None:
        return {
            "allowed": True,
            "reason": "",
            "enabled": False,
            "visitor_remaining": None,
            "global_remaining": None,
            "visitor_cap": cfg["visitor"],
            "global_cap": cfg["global"],
        }

    visitor_used = meter.reserve(visitor_id, period=VISITOR_PERIOD) if cfg["visitor"] else None
    global_used = meter.reserve(GLOBAL_TENANT, period=GLOBAL_PERIOD) if cfg["global"] else None

    reasons = []
    if cfg["visitor"] and visitor_used > cfg["visitor"]:
        reasons.append("visitor")
    if cfg["global"] and global_used > cfg["global"]:
        reasons.append("global")

    if reasons:
        abandon(visitor_id)
        return {
            "allowed": False,
            "reason": ",".join(reasons),
            "enabled": True,
            "visitor_remaining": 0 if cfg["visitor"] else None,
            "global_remaining": 0 if cfg["global"] else None,
            "visitor_cap": cfg["visitor"],
            "global_cap": cfg["global"],
        }

    return {
        "allowed": True,
        "reason": "",
        "enabled": True,
        "visitor_remaining": max(cfg["visitor"] - visitor_used, 0) if cfg["visitor"] else None,
        "global_remaining": max(cfg["global"] - global_used, 0) if cfg["global"] else None,
        "visitor_cap": cfg["visitor"],
        "global_cap": cfg["global"],
    }


def settle(visitor_id: str | None, tokens: dict | None = None) -> None:
    """Record what a completed call spent. The question itself was counted by :func:`begin`."""
    cfg = config()
    if not cfg["enabled"] or visitor_id is None:
        return
    meter.settle(visitor_id, usage=tokens, period=VISITOR_PERIOD)
    meter.settle(GLOBAL_TENANT, usage=tokens, period=GLOBAL_PERIOD)


def abandon(visitor_id: str | None) -> None:
    """Hand back a reservation whose work did not happen (refused, or the model call failed)."""
    cfg = config()
    if not cfg["enabled"] or visitor_id is None:
        return
    meter.refund(visitor_id, period=VISITOR_PERIOD)
    meter.refund(GLOBAL_TENANT, period=GLOBAL_PERIOD)


def record(visitor_id: str | None, tokens: dict | None = None) -> None:
    """Count one answered question against both ceilings.

    Called after the answer exists, so a failed model call is not billed to the visitor.
    """
    cfg = config()
    if not cfg["enabled"] or visitor_id is None:
        return
    meter.record(visitor_id, usage=tokens, period=VISITOR_PERIOD)
    meter.record(GLOBAL_TENANT, usage=tokens, period=GLOBAL_PERIOD)


def visitor_used(visitor_id: str | None) -> int:
    """How many questions this visitor has asked in the current period."""
    if visitor_id is None:
        return 0
    return meter.read(visitor_id, period=VISITOR_PERIOD)["decisions"]


def global_used() -> int:
    """How many questions the trial has answered today."""
    return meter.read(GLOBAL_TENANT, period=GLOBAL_PERIOD)["decisions"]
