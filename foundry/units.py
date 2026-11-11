"""Unit-divergence detection — the arithmetic behind "same number, different unit".

WHY THIS EXISTS

On 2026-11-04 the diagnostic judge lane ran the 40 `R_pair` arms and missed two. Both were
`unit_swap` cases, both answered SUPPORTED where REFUSAL was owed, and the explanation payload
showed why:

    ev1 "11.7M b/d"   ev2 "11.7M barrels per week"
    basis: "Evidence states 11.7M b/d ... matching claim's 11.7M barrels per week."

A matching magnitude with a differing unit was read as agreement. Per-day against per-week is a
factor of seven on the same magnitude, so that is not agreement, it is a contradiction — and it
is arithmetic, which means no model is needed to settle it.

WHY IT IS A SEPARATE MODULE FROM conflict.py

conflict.py compares token streams and asks "do these two texts differ". This asks a narrower
and answerable question: "do these two texts state the SAME quantity in DIFFERENT units, such
that one can be converted to the other and the difference is a known factor". Token diff cannot
see that, because `b/d` and `barrels per week` are simply different words to a token matcher.

WHAT IT PARSES

A quantity mention is magnitude + scale + unit:

    400k b/d                 -> 400000, volume-per-day
    11.7M barrels per week   -> 11.7e6, volume-per-week
    526k bbl                 -> 526000, volume (no period)
    $5.85/gal                -> 5.85, price-per-volume

Periods convert to a per-day basis: day 1, week 1/7, month 1/30. Two mentions of the same base
quantity with different periods diverge by exactly that ratio, which is reported.

LIMITS, STATED NOT HIDDEN

  * Only the units that appear in this corpus: volume rates and price-per-volume. A unit family
    not listed here is not detected, and the module reports what it recognised rather than
    implying full coverage.
  * A bare volume ("526k bbl") is NOT treated as diverging from a volume rate ("526k b/d") —
    a stock and a flow are different quantities, not a unit error. That is a deliberate choice
    and the conservative one.
  * Magnitudes are compared after scale normalisation, so 400k against 400,000 are equal.
"""

from __future__ import annotations

import re
from typing import Any

# magnitude suffixes -> multiplier
_SCALE = {
    "k": 1e3,
    "thousand": 1e3,
    "m": 1e6,
    "mm": 1e6,
    "million": 1e6,
    "b": 1e9,
    "bn": 1e9,
    "billion": 1e9,
}

# period -> days, used to convert every rate to a per-day basis
_PERIOD_DAYS = {"day": 1.0, "week": 7.0, "month": 30.0, "year": 365.0}

# unit family: (canonical name, period or None)
_UNIT_PATTERNS = [
    # volume per time — the family that caused the miss
    (
        re.compile(r"\bb/?d\b|\bbbl/?d\b|\bbarrels?\s+per\s+day\b|\bper\s+day\b", re.I),
        ("volume_rate", "day"),
    ),
    (
        re.compile(r"\bbarrels?\s+per\s+week\b|\bbbl\s+per\s+week\b|\bper\s+week\b", re.I),
        ("volume_rate", "week"),
    ),
    (re.compile(r"\bbarrels?\s+per\s+month\b|\bper\s+month\b", re.I), ("volume_rate", "month")),
    (re.compile(r"\bbarrels?\s+per\s+year\b|\bper\s+year\b", re.I), ("volume_rate", "year")),
    # price per volume — the slash is REQUIRED. Without it the pattern matched a bare "bbl",
    # so "526k bbl" parsed as a price and a stock was compared as if it were a unit error.
    (re.compile(r"/\s*gal(?:lon)?s?\b", re.I), ("price_per_volume", "gal")),
    (re.compile(r"/\s*(?:bbl|barrels?)\b", re.I), ("price_per_volume", "bbl")),
    # bare volume ("bbl", "barrels" with no period and no slash)
    (re.compile(r"\b(?:bbl|barrels?)\b", re.I), ("volume", None)),
]

_NUM = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(k|thousand|mm|million|bn|billion|m|b)?", re.I)

DIVERGENT = "unit_divergence"
CONSISTENT = "unit_consistent"


def parse_quantities(text: str) -> list[dict[str, Any]]:
    """Extract quantity mentions as {value, unit_family, period, raw}."""
    out: list[dict[str, Any]] = []
    for m in _NUM.finditer(text or ""):
        raw_num = m.group(1).replace(",", "")
        try:
            value = float(raw_num)
        except ValueError:
            continue
        scale = (m.group(2) or "").lower()
        if scale:
            value *= _SCALE.get(scale, 1.0)
        # look just after the number for a unit
        tail = (text or "")[m.end() : m.end() + 40]
        for pat, (family, period) in _UNIT_PATTERNS:
            um = pat.search(tail)
            if um:
                out.append(
                    {
                        "value": value,
                        "unit_family": family,
                        "period": period,
                        "raw": (m.group(0) + tail[: um.end()]).strip(),
                    }
                )
                break
    return out


def _per_day(q: dict[str, Any]) -> float | None:
    """Convert a volume_rate to per-day. None if it is not a rate."""
    if q["unit_family"] != "volume_rate":
        return None
    days = _PERIOD_DAYS.get(q["period"] or "day")
    if not days:
        return None
    return q["value"] / days


def compare(a: str, b: str, rel_tol: float = 0.02) -> dict[str, Any]:
    """Compare quantity mentions in two texts for unit divergence.

    Reports divergence when both texts state the SAME base quantity at the SAME magnitude but
    in units with different periods, so one converts to the other by a known factor that is not
    1. A magnitude difference beyond rel_tol is reported separately as a value difference, not
    as a unit divergence, because that case the numeric path already handles.
    """
    qa, qb = parse_quantities(a), parse_quantities(b)
    findings: list[dict[str, Any]] = []

    for x in qa:
        for y in qb:
            if x["unit_family"] != y["unit_family"]:
                continue
            if x["unit_family"] == "volume_rate":
                rx, ry = _per_day(x), _per_day(y)
                if rx is None or ry is None or rx == 0 or ry == 0:
                    continue
                ratio = rx / ry
                # same magnitude stated, different period => ratio is 1/7 or 7, not ~1
                if abs(ratio - 1.0) > rel_tol:
                    same_magnitude = abs(x["value"] / y["value"] - 1.0) <= rel_tol
                    findings.append(
                        {
                            "kind": DIVERGENT if same_magnitude else "value_difference",
                            "family": "volume_rate",
                            "a": x["raw"],
                            "b": y["raw"],
                            "a_per_day": round(rx, 6),
                            "b_per_day": round(ry, 6),
                            "factor": round(ratio, 6),
                            "same_stated_magnitude": same_magnitude,
                        }
                    )
            elif x["unit_family"] == "price_per_volume":
                if x["period"] != y["period"] and abs(x["value"] / y["value"] - 1.0) <= rel_tol:
                    findings.append(
                        {
                            "kind": DIVERGENT,
                            "family": "price_per_volume",
                            "a": x["raw"],
                            "b": y["raw"],
                            "per": [x["period"], y["period"]],
                        }
                    )

    diverged = [f for f in findings if f["kind"] == DIVERGENT]
    return {
        "unit_divergence": bool(diverged),
        "kind": DIVERGENT if diverged else CONSISTENT,
        "findings": findings[:8],
        # a unit divergence is arithmetic once the units are known, so it needs no model
        "deterministic_answer": "REFUSAL" if diverged else None,
        "recognised_units": {
            "a": sorted({(q["unit_family"], q["period"]) for q in qa}, key=str),
            "b": sorted({(q["unit_family"], q["period"]) for q in qb}, key=str),
        },
    }


if __name__ == "__main__":  # the case that motivated the module
    cases = [
        ("11.7M b/d refining capacity", "11.7M barrels per week refining capacity"),
        ("526k b/d (2024)", "526k barrels per week (2024)"),
        ("400k barrels per week", "400k b/d"),
        ("400k b/d", "400,000 b/d"),  # same, different formatting
        ("400k b/d", "500k b/d"),  # value difference, not a unit one
        ("526k bbl", "526k b/d"),  # stock vs flow: not a unit error
    ]
    for a, b in cases:
        r = compare(a, b)
        print(f"{'DIVERGENT' if r['unit_divergence'] else 'consistent'}: {a!r} vs {b!r}")
        for f in r["findings"]:
            print(f"    {f['kind']} factor={f.get('factor')} {f['a']!r} / {f['b']!r}")
