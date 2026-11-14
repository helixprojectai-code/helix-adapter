"""Per-tenant usage accumulation and allowance enforcement — one implementation, two services.

A metered trial is only safe if the meter survives restarts and cannot be argued with, so usage is
kept in SQLite rather than in a process dictionary: one row per tenant per period, incremented
transaction. The same file is the answer to "how much has this client used" at invoice time.

Two counters are kept on purpose:

  * ``decisions``   — every answered request, including the ones settled deterministically without a
    model call, because that is what a client is buying.
  * ``model_calls`` — only the requests that actually spent money, plus the tokens they spent.

Billing reads ``decisions``; cost control reads ``model_calls`` and the token totals. Conflating
would either overbill deterministic refusals or let model spend escape the cap.

Period is a UTC calendar month by default. ``HELIX_METER_PERIOD=quarter`` switches to calendar
quarters, which is the shape clients are invoiced on, and ``day`` gives per-day rows — the public
trial's global ceiling uses that.

This module is the only meter. It lives in the installed package rather than in ``foundry/``
because the trial page is served by ``widget/api.py``, which imports the package and not the
service directory, and two meters would mean two answers to "how much has this been used".
``foundry/metering.py`` re-exports these names for the service code written against that path.

Allowances come from the environment, so a trial client and a paid client differ by one variable
than by a code path:

    HELIX_ALLOWANCE_DECISIONS=500      # 0 or unset means unlimited
    HELIX_ALLOWANCE_TOKENS=5000000     # 0 or unset means unlimited

Either limit alone can cap a tenant; whichever is hit first refuses the call.
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_DB = Path.home() / ".helix" / "usage.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS usage_meter (
    tenant            TEXT    NOT NULL,
    period            TEXT    NOT NULL,
    decisions         INTEGER NOT NULL DEFAULT 0,
    model_calls       INTEGER NOT NULL DEFAULT 0,
    prompt_tokens     INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens      INTEGER NOT NULL DEFAULT 0,
    first_seen        TEXT    NOT NULL,
    updated           TEXT    NOT NULL,
    PRIMARY KEY (tenant, period)
);
"""

_EMPTY = {
    "decisions": 0,
    "model_calls": 0,
    "prompt_tokens": 0,
    "completion_tokens": 0,
    "total_tokens": 0,
}


def db_path() -> Path:
    """Where the meter lives. Overridable so tests never touch the deployed file."""
    override = os.environ.get("HELIX_USAGE_DB", "")
    return Path(override) if override else DEFAULT_DB


def period_key(period: str | None = None, at: datetime | None = None) -> str:
    """The period a usage row belongs to, e.g. ``2026-11-12``, ``2026-11`` or ``2026-Q4``.

    UTC throughout, so a client cannot gain an extra day's allowance by being in the wrong timezone.
    """
    period = (period or os.environ.get("HELIX_METER_PERIOD", "month")).lower()
    at = at or datetime.now(timezone.utc)
    if period not in ("day", "month", "quarter"):
        raise ValueError(
            f"unknown metering period: {period!r} (expected 'day', 'month' or 'quarter')"
        )
    if period == "day":
        return f"{at.year}-{at.month:02d}-{at.day:02d}"
    if period == "quarter":
        return f"{at.year}-Q{(at.month - 1) // 3 + 1}"
    return f"{at.year}-{at.month:02d}"


def _connect(path: Path | None = None) -> sqlite3.Connection:
    target = Path(path) if path else db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=10000")
    conn.executescript(_SCHEMA)
    return conn


def record(
    tenant: str,
    usage: dict | None = None,
    model_call: bool = True,
    period: str | None = None,
    at: datetime | None = None,
    path: Path | None = None,
) -> dict:
    """Add one answered request to the tenant's row for the current period.

    ``usage`` is the token dict captured from the model call; ``model_call=False`` records a
    that spent nothing, which is the deterministic-refusal path.
    """
    if not tenant:
        raise ValueError("tenant required: metering an anonymous request is meaningless")
    usage = usage or {}
    now = (at or datetime.now(timezone.utc)).isoformat()
    key = period_key(period, at)
    prompt = int(usage.get("prompt_tokens", 0) or 0)
    completion = int(usage.get("completion_tokens", 0) or 0)
    total = int(usage.get("total_tokens", 0) or (prompt + completion))
    calls = 1 if model_call else 0

    conn = _connect(path)
    try:
        conn.execute(
            """
            INSERT INTO usage_meter
                (tenant, period, decisions, model_calls, prompt_tokens, completion_tokens,
                 total_tokens, first_seen, updated)
            VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(tenant, period) DO UPDATE SET
                decisions         = decisions + 1,
                model_calls       = model_calls + excluded.model_calls,
                prompt_tokens     = prompt_tokens + excluded.prompt_tokens,
                completion_tokens = completion_tokens + excluded.completion_tokens,
                total_tokens      = total_tokens + excluded.total_tokens,
                updated           = excluded.updated
            """,
            (tenant, key, calls, prompt, completion, total, now, now),
        )
        conn.commit()
        return read(tenant, period=period, at=at, path=path)
    finally:
        conn.close()


def reserve(
    tenant: str,
    period: str | None = None,
    at: datetime | None = None,
    path: Path | None = None,
) -> int:
    """Take one decision from the tenant's row and return the count *including* it.

    A ceiling read in one statement and spent in another is a ceiling two callers can both fit
    under: both read 0 against a cap of 1, both proceed. The increment therefore happens in the
    same statement as the read, and the caller compares the returned total against its cap. Being
    one over is the answer "refuse", not a reason to read again.
    """
    if not tenant:
        raise ValueError("tenant required: metering an anonymous request is meaningless")
    now = (at or datetime.now(timezone.utc)).isoformat()
    key = period_key(period, at)
    conn = _connect(path)
    try:
        row = conn.execute(
            """
            INSERT INTO usage_meter
                (tenant, period, decisions, model_calls, prompt_tokens, completion_tokens,
                 total_tokens, first_seen, updated)
            VALUES (?, ?, 1, 0, 0, 0, 0, ?, ?)
            ON CONFLICT(tenant, period) DO UPDATE SET
                decisions = decisions + 1,
                updated   = excluded.updated
            RETURNING decisions
            """,
            (tenant, key, now, now),
        ).fetchone()
        conn.commit()
        return int(row[0])
    finally:
        conn.close()


def refund(
    tenant: str,
    period: str | None = None,
    at: datetime | None = None,
    path: Path | None = None,
) -> int:
    """Give a reserved decision back — the work it was reserved for did not happen."""
    now = (at or datetime.now(timezone.utc)).isoformat()
    key = period_key(period, at)
    conn = _connect(path)
    try:
        row = conn.execute(
            """
            UPDATE usage_meter SET decisions = MAX(decisions - 1, 0), updated = ?
            WHERE tenant = ? AND period = ?
            RETURNING decisions
            """,
            (now, tenant, key),
        ).fetchone()
        conn.commit()
        return int(row[0]) if row else 0
    finally:
        conn.close()


def settle(
    tenant: str,
    usage: dict | None = None,
    period: str | None = None,
    at: datetime | None = None,
    path: Path | None = None,
) -> dict:
    """Add the tokens a completed call spent. The decision was already reserved, so it is not
    counted again — otherwise a settled call would bill two questions."""
    usage = usage or {}
    now = (at or datetime.now(timezone.utc)).isoformat()
    key = period_key(period, at)
    prompt = int(usage.get("prompt_tokens", 0) or 0)
    completion = int(usage.get("completion_tokens", 0) or 0)
    total = int(usage.get("total_tokens", 0) or (prompt + completion))
    conn = _connect(path)
    try:
        conn.execute(
            """
            UPDATE usage_meter SET
                model_calls       = model_calls + 1,
                prompt_tokens     = prompt_tokens + ?,
                completion_tokens = completion_tokens + ?,
                total_tokens      = total_tokens + ?,
                updated           = ?
            WHERE tenant = ? AND period = ?
            """,
            (prompt, completion, total, now, tenant, key),
        )
        conn.commit()
    finally:
        conn.close()
    return read(tenant, period=period, at=at, path=path)


def read(
    tenant: str,
    period: str | None = None,
    at: datetime | None = None,
    path: Path | None = None,
) -> dict:
    """The tenant's usage for one period, zeroed if they have never been seen."""
    key = period_key(period, at)
    conn = _connect(path)
    try:
        row = conn.execute(
            "SELECT * FROM usage_meter WHERE tenant = ? AND period = ?", (tenant, key)
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        out: dict = dict(_EMPTY)
        out.update({"tenant": tenant, "period": key})
        return out
    out: dict = {k: row[k] for k in _EMPTY}
    out.update(
        {
            "tenant": tenant,
            "period": key,
            "first_seen": row["first_seen"],
            "updated": row["updated"],
        }
    )
    return out


def _limit(name: str) -> int:
    try:
        return int(os.environ.get(name, "0") or 0)
    except ValueError:
        return 0


def allowance() -> dict:
    """The configured limits. Zero means unlimited for that dimension."""
    return {
        "decisions": _limit("HELIX_ALLOWANCE_DECISIONS"),
        "tokens": _limit("HELIX_ALLOWANCE_TOKENS"),
        "period": os.environ.get("HELIX_METER_PERIOD", "month").lower(),
    }


def check(
    tenant: str,
    period: str | None = None,
    at: datetime | None = None,
    path: Path | None = None,
) -> dict:
    """Whether the tenant may make another call in this period.

    Returns ``allowed`` plus the numbers needed to explain a refusal without leaking anything else.
    Unlimited by default: an install with no allowance configured must not start refusing calls
    because a billing feature was added.
    """
    limits = allowance()
    used = read(tenant, period=period, at=at, path=path)
    reasons = []
    remaining = {}

    if limits["decisions"]:
        left = limits["decisions"] - used["decisions"]
        remaining["decisions"] = max(left, 0)
        if left <= 0:
            reasons.append("decisions")
    if limits["tokens"]:
        left = limits["tokens"] - used["total_tokens"]
        remaining["tokens"] = max(left, 0)
        if left <= 0:
            reasons.append("tokens")

    return {
        "allowed": not reasons,
        "reason": ",".join(reasons) if reasons else "",
        "tenant": tenant,
        "period": used["period"],
        "used": used,
        "limits": limits,
        "remaining": remaining,
    }


def reset(
    tenant: str,
    period: str | None = None,
    at: datetime | None = None,
    path: Path | None = None,
) -> None:
    """Drop one tenant's row for one period. For correcting a bad meter, not for giving favours."""
    key = period_key(period, at)
    conn = _connect(path)
    try:
        conn.execute("DELETE FROM usage_meter WHERE tenant = ? AND period = ?", (tenant, key))
        conn.commit()
    finally:
        conn.close()
