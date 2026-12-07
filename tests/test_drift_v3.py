# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0
"""The drift metric, versioned: `char-v3` exists because `char` taxed abbreviations.

WHY THIS FILE EXISTS

`_char_drift_v2` split sentences on `(?<=[.!?])\\s+`, which breaks inside an abbreviation, and then dropped
any piece shorter than ten characters from the sentence list while still counting those characters in the
total. Two consequences, both measured 2026-12-07 on this box:

  * a fully labelled answer scored above zero, by exactly the characters after the abbreviation:
    "[FACT] The elevation is 271.50 m ü. M." → 0.0789, and the same claim naming the German zero
    ("ü. NHN") → 0.1250, because the tail was longer;
  * worse, the labelled piece could fall under the floor and lose its label altogether:
    "[FACT] Filed 7 Dec. 2026 as the record of the incident." → **0.6545**,
    "[FACT] J. Park wrote Ferry. [REASONED] That is documented." → **0.4828**.

Both are far over the house γ of 0.17, so a correct, fully labelled answer could be tiered red — and in the
release-gate path, refused — for using a date abbreviation or a middle initial.

So the metric has a version. `char-v3` is the default; `char` / `char-v2` keep the old arithmetic exactly,
because a receipt sealed before today says `drift_method: "char"` and its score has to stay reproducible.
The v2 numbers above are pinned below, so "reproducible" is a test and not a promise.
"""

from __future__ import annotations

import pytest

from helix_adapter.drift import (
    DEFAULT_DRIFT_METHOD,
    compute_drift,
    compute_running_drift,
    estimate_statements,
    split_sentences,
)
from helix_adapter.markers import extract_claims

#: The method a receipt sealed before 2026-12-07 records.
LEGACY_METHOD = "char"


def drift(text: str, method: str = DEFAULT_DRIFT_METHOD) -> float:
    """Score a response the way the pipeline does: claims extracted from the text first."""
    return compute_drift(text, extract_claims(text), method=method)


def test_the_default_method_is_the_new_one():
    """A default is what every caller gets, so it is asserted rather than assumed."""
    assert DEFAULT_DRIFT_METHOD == "char-v3"
    text = "[FACT] Water boils at 100 °C at sea level."
    assert compute_drift(text, extract_claims(text)) == drift(text, "char-v3")


def test_a_fully_labelled_abbreviation_scores_exactly_zero():
    """The tax is gone: the datum spelling that started this is no longer billed as unlabelled text."""
    text = "[FACT] The elevation is 271.50 m ü. M."
    assert drift(text) == 0.0
    assert drift(text, LEGACY_METHOD) == pytest.approx(
        0.07894736842105265
    ), "v2 must stay reproducible"


def test_a_date_abbreviation_does_not_lose_its_label():
    """The 0.6545: "Dec." split the sentence and both halves fell under the ten-character floor."""
    text = "[FACT] Filed 7 Dec. 2026 as the record of the incident."
    assert drift(text) == 0.0
    assert drift(text, LEGACY_METHOD) == pytest.approx(0.6545454545454545)
    assert (
        drift(text, LEGACY_METHOD) > 0.17
    ), "v2 tiered a fully labelled answer red — that is why v3 exists"


def test_a_middle_initial_does_not_lose_its_label():
    """The 0.4828: "J. Park" is one person, not a sentence boundary."""
    text = "[FACT] J. Park wrote Ferry. [REASONED] That is documented."
    assert drift(text) == 0.0
    assert drift(text, LEGACY_METHOD) == pytest.approx(0.4827586206896552)


@pytest.mark.parametrize(
    "abbreviation",
    [
        "Dr. Smith",
        "Mr. Hope",
        "Mrs. Hope",
        "Ms. Hope",
        "St. Gallen",
        "No. 5",
        "Fig. 3",
        "e.g. this case",
        "i.e. the same case",
        "etc. and so on",
        "approx. 271 m",
        "U.S. Army",
        "Prof. Marti",
        "al. et al",
    ],
)
def test_common_abbreviations_do_not_end_a_sentence(abbreviation):
    """Every one of these is a full stop that is not a sentence end."""
    text = f"[FACT] The note from {abbreviation} records the value as read."
    assert len(split_sentences(text)) == 1, f"{abbreviation!r} was treated as a sentence boundary"
    assert drift(text) == 0.0


@pytest.mark.parametrize(
    "first,second",
    [
        ("It is short.", "Yes."),
        ("[FACT] The value is 12.", "Yes."),
        ("[FACT] Done.", "It is fine."),
    ],
)
def test_short_sentences_are_still_classified(first, second):
    """No minimum sentence length in the coverage path: a piece is labelled or it is not."""
    text = f"{first} {second}"
    pieces = split_sentences(text)
    assert len(pieces) == 2
    assert drift(text) > 0.0, "an unlabelled short sentence must count against the response"


def test_every_character_is_attributed_to_exactly_one_piece():
    """The property the whole metric leans on: pieces plus nothing else are the string."""
    for text in [
        "[FACT] One claim. [FACT] Another claim.",
        "[FACT] Dr. Smith said so.  Then more text followed it.",
        "No marker here at all.  Just prose that keeps going.",
        "[FACT] Trailing whitespace after a stop.   ",
    ]:
        assert "".join(split_sentences(text)) == text


def test_a_clean_multi_sentence_answer_is_exactly_zero():
    """v2 left a crumb of drift on the whitespace between sentences. v3 does not."""
    text = (
        "[FACT] Water boils at 100 °C at sea level.\n"
        "[REASONED] Pressure falls with altitude, so it boils cooler.\n"
        "[CONCLUSION] The kettle in Quito behaves differently."
    )
    assert drift(text) == 0.0
    assert 0.0 < drift(text, LEGACY_METHOD) < 0.05, "v2's remaining tax, kept visible"


def test_an_unlabelled_response_still_scores_one():
    """The fix must not turn the metric permissive: no markers, real prose, maximum drift."""
    text = "The speed of light is 299,792,458 m/s and this is a well-known fact of nature."
    assert drift(text) == 1.0
    assert drift(text, LEGACY_METHOD) == 1.0


def test_the_blind_spot_rule_survives_the_version():
    """A long response with no extracted claims is 1.0 whatever the method says."""
    text = "x" * 60
    assert drift(text) == 1.0
    assert drift(text, LEGACY_METHOD) == 1.0


def test_an_unknown_method_still_falls_back_to_sentence_level():
    """Kept from v2's dispatch: an unrecognised name is sentence-level, not an exception."""
    text = "[FACT] One. [REASONED] Two."
    assert compute_drift(text, extract_claims(text), method="whatever") == compute_drift(
        text, extract_claims(text), method="sentence"
    )


def test_estimate_statements_no_longer_splits_inside_an_abbreviation():
    """Statement counting used the same splitter, so it inherited the same bug."""
    text = "[FACT] Dr. Smith wrote it. [REASONED] That is documented in the record."
    assert estimate_statements(text) == 2


def test_running_drift_uses_the_version_it_is_given():
    exchanges = [
        {
            "assistant_response": "[FACT] Filed 7 Dec. 2026 as the record.",
            "claims": [{"label": "FACT"}],
        },
        {"assistant_response": "[FACT] The value is 271.50 m ü. M.", "claims": [{"label": "FACT"}]},
    ]
    assert compute_running_drift(exchanges) < compute_running_drift(exchanges, method=LEGACY_METHOD)
