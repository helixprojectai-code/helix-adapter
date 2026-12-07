"""Unit-divergence detection — same magnitude, different unit.

The case this closes: on 2026-11-04 the diagnostic judge lane missed 2 of 4 `R_pair` unit_swap
arms, and the explanation payload showed it treating "11.7M b/d" as matching "11.7M barrels per
week". A factor of seven is not agreement. It is arithmetic, so it needs no model.

Both directions are asserted here: cases that MUST be flagged as divergence, and cases that
must NOT be — because a detector that flags every pair containing two numbers is as useless as
one that flags none.
"""

import pytest

# foundry/ is an application tree: clone-to-run, not part of the distribution.
_units = pytest.importorskip(
    "foundry.units",
    reason="foundry/ is clone-to-run application code, not part of the distribution",
)
compare = _units.compare
parse_quantities = _units.parse_quantities

# ---------------------------------------------------------------------------
# Must flag: same magnitude, different period
# ---------------------------------------------------------------------------


def test_per_day_against_per_week_diverges_by_seven():
    r = compare("11.7M b/d refining capacity", "11.7M barrels per week refining capacity")
    assert r["unit_divergence"] is True
    assert r["deterministic_answer"] == "REFUSAL"
    f = r["findings"][0]
    assert f["family"] == "volume_rate"
    assert abs(abs(f["factor"]) - 7.0) < 1e-9 or abs(abs(1 / f["factor"]) - 7.0) < 1e-9


def test_the_other_direction_gives_the_reciprocal_factor():
    r = compare("400k barrels per week", "400k b/d")
    assert r["unit_divergence"] is True
    assert abs(r["findings"][0]["factor"] - 1 / 7) < 1e-6


def test_bbl_per_day_spelling_variants_are_the_same_unit():
    """bbl/d and b/d are the same unit — they must not diverge."""
    r = compare("526k b/d", "526k bbl/d")
    assert r["unit_divergence"] is False


def test_price_per_gallon_against_price_per_barrel_diverges():
    r = compare("$5.85/gal", "$5.85/bbl")
    assert r["unit_divergence"] is True


# ---------------------------------------------------------------------------
# Must NOT flag
# ---------------------------------------------------------------------------


def test_identical_units_do_not_diverge():
    assert compare("400k b/d", "400k b/d")["unit_divergence"] is False


def test_formatting_difference_is_not_a_unit_divergence():
    """400k and 400,000 are the same magnitude written differently."""
    assert compare("400k b/d", "400,000 b/d")["unit_divergence"] is False


def test_a_value_difference_is_not_a_unit_divergence():
    """400k against 500k is a value difference — the numeric path's job, not this one."""
    r = compare("400k b/d", "500k b/d")
    assert r["unit_divergence"] is False
    assert any(f["kind"] == "value_difference" for f in r["findings"])


def test_stock_against_flow_is_not_a_unit_error():
    """A bare volume and a volume rate are different quantities, not a unit mistake."""
    assert compare("526k bbl", "526k b/d")["unit_divergence"] is False


def test_unrelated_text_does_not_diverge():
    assert (
        compare("regular has under has for were", "be figure report general detail")[
            "unit_divergence"
        ]
        is False
    )


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text,value,family,period",
    [
        ("400k b/d", 400_000.0, "volume_rate", "day"),
        ("11.7M barrels per week", 11_700_000.0, "volume_rate", "week"),
        ("526k bbl", 526_000.0, "volume", None),
    ],
)
def test_parse_quantities(text, value, family, period):
    q = parse_quantities(text)
    assert q, f"nothing parsed from {text!r}"
    assert q[0]["value"] == value
    assert q[0]["unit_family"] == family
    assert q[0]["period"] == period


# ---------------------------------------------------------------------------
# Wiring: the detector must classify a unit divergence as deterministic
# ---------------------------------------------------------------------------


def test_detector_marks_unit_divergence_as_deterministic_refusal():
    from foundry.conflict import UNIT, detect_conflict

    ev = [
        {
            "text": "region's 11.7M barrels per week refining capacity",
            "source": "claim restatement",
        },
        {"text": "region's 11.7M b/d refining capacity", "source": "constructed_variant"},
    ]
    r = detect_conflict(ev)
    assert r["evidence_conflict"] is True
    assert r["kind"] == UNIT
    # Settled by arithmetic, so no model is needed — this is what closes the miss.
    assert r["deterministic_answer"] == "REFUSAL"
