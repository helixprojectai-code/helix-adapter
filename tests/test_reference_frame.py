# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0
"""A sealed receipt cannot say which zero a number was measured from — and the drift score
moves anyway, for a reason that has nothing to do with zeroes.

WHY THIS FILE EXISTS

`foundry/units.py` compares dimensions: barrels per day against barrels per week is caught,
arithmetically, and refused. It cannot compare reference frames, because a datum is not in the string.
The pinned false negative for that lives in `test_units.py`, next to the Rhine bridge that finished 54 cm
out because two countries measure metres from different zeros.

This file pins what happens one layer down, in the artefact an auditor reads. A receipt records the
response text, the claims, the drift score, the Cedar status and a chained hash. It records no unit, no
datum, no coordinate system, no epoch. Two consequences, both measured here:

  1. The COMPLIANCE VERDICT is invariant to the reference frame. The gate says the same thing about the
     same elevation above Geneva as above the North Sea, because it cannot see either.

  2. The DRIFT SCORE is not invariant — and the reason is a defect in the sentence splitter, not a
     sensitivity to datums. `_char_drift_v2` splits sentences on `(?<=[.!?])\\s+`, which breaks inside an
     ABBREVIATION: "271.50 m ü. M." splits after "ü.", the fragment "M." falls below the ten-character
     sentence floor and is DROPPED from the labelled set while still counting in the character total. So a
     fully-labelled single-claim answer scores above zero, and the penalty is exactly the characters after
     the abbreviation. Naming the same zero as "ü. M" costs less drift than "ü. NHN" — by arithmetic, not
     by meaning. "Dr. Smith", "e.g. this", "No. 5", "St. Gallen" and "Fig. 3" all pay the same tax.

If someone fixes the splitter for abbreviations, the arithmetic assertions below fail by design. That is
the intent: the fix is a decision about how statements are counted, and it must not arrive silently.
"""

from __future__ import annotations

import pytest

from helix_adapter.drift import compute_drift
from helix_adapter.markers import extract_claims
from helix_adapter.receipt import make_receipt

#: Two names for the same thing, differing in length. The Swiss zero is the Mediterranean via the Repère
#: Pierre du Niton at 373.6 m; the German one is the North Sea via the Amsterdam peil.
SWISS = "ü. M"
GERMAN = "ü. NHN"

#: Fields that legitimately move when the prose moves: the text, its extracted claims, the sealing
#: timestamp, the per-exchange id, the hash committing to them — plus `drift_score`, included with its
#: reason stated: it is a character ratio over a mis-split sentence set.
PROSE_AND_RATIO_FIELDS = {
    "assistant_response",
    "claims",
    "timestamp",
    "exchange_id",
    "hash",
    "drift_score",
}

#: Words that would indicate the receipt had grown a notion of a reference frame.
REFERENCE_FRAME_TERMS = (
    "unit",
    "datum",
    "reference",
    "frame",
    "crs",
    "epoch",
    "coordinate",
    "srid",
)


def _response(datum: str, tail: str = "") -> str:
    return f"[FACT] The elevation is 271.50 m {datum}.{tail}"


def _sealed(response: str) -> dict:
    claims = extract_claims(response)
    return make_receipt(
        user_message="how high is the bridge deck?",
        assistant_response=response,
        claims=claims,
        model="probe (no model called)",
        drift_score=compute_drift(response, claims),
    )


def test_a_receipt_cannot_record_which_zero_a_number_was_measured_from():
    """The field list is the finding: there is nowhere in the sealed record for a reference frame."""
    receipt = _sealed(_response(SWISS))
    offenders = [k for k in receipt if any(term in k.lower() for term in REFERENCE_FRAME_TERMS)]
    assert not offenders, (
        "the receipt schema now carries a reference-frame field "
        f"({offenders}); that is a provenance capability — pin it deliberately here, and say where the "
        "datum comes from, because nothing in the current pipeline could supply one"
    )


def test_the_compliance_verdict_is_invariant_to_the_datum():
    """Two zeros, one verdict: the gate says the same thing about both, because it cannot see either."""
    swiss = _sealed(_response(SWISS))
    german = _sealed(_response(GERMAN))
    assert swiss["constitutional_compliant"] == german["constitutional_compliant"] is True
    assert swiss["constitutional_issues"] == german["constitutional_issues"] == []


def test_a_fully_labelled_answer_scores_zero_under_the_current_metric():
    """The tax is gone in `char-v3`; the historical arithmetic is pinned beside it so both stay legible.

    Under `char` (v2 — still what every receipt sealed before 2026-12-07 records) this response scores
    0.054: a fully labelled answer, taxed by the characters after the abbreviation. Under the default v3 it
    is exactly 0.000. Neither number is a claim about datums; both are character bookkeeping.
    """
    text = _response(SWISS)
    assert compute_drift(text, extract_claims(text)) == 0.0

    legacy = compute_drift(text, extract_claims(text), method="char")
    labelled_prefix = "[FACT] The elevation is 271.50 m ü."  # what the v2 splitter kept
    assert legacy == pytest.approx(1.0 - len(labelled_prefix) / len(text), abs=1e-9)


def test_the_legacy_metric_moved_with_the_datum_spelling_and_the_current_one_does_not():
    """The old score tracked how the datum was spelled; the current score tracks nothing about it.

    v2: "ü. M" and "ü. NHN" differ for the same claim, because the abbreviation's tail length entered the
    denominator. v3: both exactly 0.000, since an abbreviation no longer ends a sentence.
    """
    swiss = _response(SWISS)
    german = _response(GERMAN)

    assert compute_drift(swiss, extract_claims(swiss)) == 0.0
    assert compute_drift(german, extract_claims(german)) == 0.0

    d_swiss = compute_drift(swiss, extract_claims(swiss), method="char")
    d_german = compute_drift(german, extract_claims(german), method="char")
    assert d_german > d_swiss > 0.0, "the legacy metric taxed the longer datum spelling more"


@pytest.mark.parametrize("tail", ["", " ", "\n", "."])
def test_trailing_characters_no_longer_move_the_score(tail):
    """v3 attributes every character to a piece, so debris after a sentence is labelled along with it.

    Under v2 the same debris was billed as unlabelled text: the score rose for a trailing space, a newline
    or a second full stop on an otherwise perfect answer. Both behaviours are pinned.
    """
    base = _response(SWISS)
    padded = _response(SWISS, tail)
    assert compute_drift(base, extract_claims(base)) == 0.0
    assert compute_drift(padded, extract_claims(padded)) == 0.0
    if tail:
        assert compute_drift(padded, extract_claims(padded), method="char") > compute_drift(
            base, extract_claims(base), method="char"
        )


def test_an_equal_length_datum_swap_is_invisible_to_the_score():
    """The control that makes the point: change the zero, keep the character count, and nothing moves."""
    a = "[FACT] The elevation is 271.50 m ü. M."
    b = "[FACT] The elevation is 271.50 m ü. N."
    assert len(a) == len(b), "fixture check: this pair is meant to be the same length"
    assert compute_drift(a, extract_claims(a)) == compute_drift(b, extract_claims(b))


def test_the_datum_survives_only_as_prose_and_a_length_ratio():
    """The hash commits to the words, so the difference is preserved for a reader — and only for a reader."""
    swiss = _sealed(_response(SWISS))
    german = _sealed(_response(GERMAN))

    differing = {k for k in swiss if swiss[k] != german[k]}
    assert (
        differing
    ), "two receipts differing only in a datum sealed identically — then nothing was kept"
    assert differing <= PROSE_AND_RATIO_FIELDS, (
        "fields outside the prose and the character ratio differ "
        f"({sorted(differing - PROSE_AND_RATIO_FIELDS)}); a structured difference anywhere else would "
        "mean the datum reached it"
    )
    assert (
        swiss["hash"] != german["hash"]
    ), "the chain must commit to the words, including the zero named"
