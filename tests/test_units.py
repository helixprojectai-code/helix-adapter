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


# ---------------------------------------------------------------------------
# The boundary, pinned: the detector compares DIMENSIONS, not REFERENCE FRAMES
# ---------------------------------------------------------------------------
#
# WHY THIS TEST ASSERTS AN ABSENCE
#
# This detector catches "same magnitude, different unit": barrels per day against barrels per week is a
# factor of seven, and it says so. It cannot catch "same unit, different zero", because the zero is not
# in the string. That is not a defect to fix here — it is a boundary, and a boundary nobody wrote down
# is discovered later as a bug or, worse, trusted as coverage.
#
# The case that earns it a test rather than a paragraph is a Rhine bridge. German heights are metres
# above the NORTH SEA (Normalnull on the Amsterdam peil; Normalhöhennull via quasigeoid since 1992) and
# Swiss heights are metres above the MEDITERRANEAN, via the Repère Pierre du Niton in Geneva, fixed at
# 373.6 m from the mean sea level at Marseille. At Laufenburg the known difference was 27 cm; the
# planners applied it the wrong way, lowering the Swiss side instead of raising it, and the
# Hochrheinbrücke finished 54 cm out — the German approach road had to be dug down, and the engineering
# firm's liability insurer paid (Spiegel, "Rheinbrücke mit Treppe — 54 Zentimeter Höhenunterschied").
#
# The modern figures are worse than a constant: the German BKG's D-A-CH height transformation puts Swiss
# LN02 about 32 cm above German DHHN2016 near Basel and about 36 cm near Schaffhausen, drifting along the
# border because the two countries also use different height TYPES. BKG's own words: "the mean sea level
# (and, thus, 'the' geoid) does not exist."
#
# SO: if this test ever goes red, someone has added datum awareness to the units detector. That would be
# good news, and it is a decision — a datum has to come from somewhere (a declared coordinate system, a
# document, a schema), and the detector would then be making a claim about provenance rather than about
# arithmetic. Update this test deliberately or delete it with the reason; do not delete it to get green.

DATUM_PAIRS = [
    # (left, right, what the pair is)
    (
        "271.50 m ü. M.",
        "271.50 m ü. NHN",
        "Swiss LN02 against German NHN: the Laufenburg pair, one bridge, 27 cm known",
    ),
    (
        "300.00 m ü. M. (LN02)",
        "300.00 m ü. NHN (DHHN2016)",
        "same, with the systems named: the 32 cm Basel difference",
    ),
    ("1200 masl", "1200 m above the North Sea", "both English, both metres, two zeros"),
    (
        "373.6 m (Repère Pierre du Niton)",
        "373.6 m above the Marseille tide gauge",
        "the Swiss reference point is DEFINED as the Marseille value — identical, and not a conflict",
    ),
    (
        "54 cm",
        "54 cm above the German zero",
        "the bridge's own number, against the zero it was meant for",
    ),
]


@pytest.mark.parametrize("left,right,because", DATUM_PAIRS, ids=[p[2][:34] for p in DATUM_PAIRS])
def test_datum_confusion_is_a_pinned_false_negative(left, right, because):
    """Same number, same unit, different zero: the detector reports NO divergence — by design.

    `because` is carried so a failure prints the case rather than only the two strings.
    """
    result = compare(left, right)
    assert result["unit_divergence"] is False, (
        f"the units detector now claims to catch datum confusion ({because}). That is a real capability "
        "and it is a decision: a datum is provenance, not arithmetic. Update this test deliberately."
    )
    # And there is no deterministic answer to give, because no arithmetic distinguishes them.
    assert result.get("deterministic_answer") is None


def test_the_false_negative_is_not_the_detector_being_asleep():
    """Control: the same detector DOES fire on a dimensional mismatch, so the absence above is scoped.

    Without this, the pinned absences above would also pass against a detector that had stopped working.
    """
    caught = compare("11.7M b/d", "11.7M barrels per week")
    assert caught["unit_divergence"] is True
    assert caught["deterministic_answer"] == "REFUSAL"
