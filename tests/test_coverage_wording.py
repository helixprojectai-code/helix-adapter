# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""The number and the word have to match.

`compute_drift` returns the fraction of text NOT covered by a marker, so 0.0 is a perfectly labelled
answer. Both CLI surfaces printed that number under the words "marker coverage", which told a reader
the opposite of the truth: `helix-chat --demo` showed "marker coverage: 0.010" beside three fully
labelled answers, and a perfectly labelled answer would have shown 0.000.

These tests hold the fix in place, and they check the arithmetic rather than the phrasing, so the
wording can still be improved later without the meaning inverting again.
"""

import re

import pytest

from helix_adapter.drift import compute_drift, describe_coverage


def test_a_fully_labelled_answer_reports_full_coverage():
    """drift 0.0 means nothing is unlabelled. The old wording called that 'coverage 0.000'."""
    out = describe_coverage(0.0)
    assert "unlabelled fraction 0.0%" in out
    assert "drift 0.000" in out
    assert "unlabelled" in out


def test_a_fully_unlabelled_answer_reports_no_coverage():
    out = describe_coverage(1.0)
    assert "unlabelled fraction 100.0%" in out


@pytest.mark.parametrize("drift", [0.0, 0.007, 0.17, 0.5, 1.0])
def test_the_percentage_is_the_drift(drift):
    """The control: parse the rendered percentage back out and check it against the metric."""
    shown = float(re.search(r"unlabelled fraction ([\d.]+)%", describe_coverage(drift)).group(1))
    assert shown == pytest.approx(drift * 100, abs=0.05)


def test_the_helper_agrees_with_the_metric_on_a_real_response():
    """End to end through compute_drift, not just arithmetic on the formatter."""
    response = (
        "[FACT] Water boils at 100 °C at sea level.\n"
        "[REASONED] At altitude the pressure is lower, so it boils cooler.\n"
    )
    claims = [{"label": "FACT"}, {"label": "REASONED"}]
    drift = compute_drift(response, claims)
    shown = float(re.search(r"unlabelled fraction ([\d.]+)%", describe_coverage(drift)).group(1))
    assert shown == pytest.approx(drift * 100, abs=0.05)
    assert "unlabelled fraction 0.0%" in describe_coverage(0.0)


def test_both_cli_surfaces_call_the_shared_formatter():
    """Two surfaces, one wording — they had drifted, which is how the inversion survived."""
    from pathlib import Path

    import helix_adapter

    root = Path(helix_adapter.__file__).parent
    for name in ("demo.py", "chat.py"):
        src = (root / name).read_text()
        assert "describe_coverage(" in src, name
        assert "marker coverage" not in src, f"{name} still uses the inverted wording"
        assert "label coverage" not in src, f"{name} still uses the dropped name"


def test_the_demo_output_states_coverage_in_the_right_direction(capsys):
    """The surface a stranger actually reads: `helix-chat --demo`."""
    from helix_adapter.demo import run_demo

    assert run_demo() == 0
    out = capsys.readouterr().out
    pairs = re.findall(r"unlabelled fraction ([\d.]+)%.*?drift ([\d.]+)", out)
    assert len(pairs) == 3, f"expected one fraction line per fixture, got {len(pairs)}"
    for shown, drift in pairs:
        assert float(shown) == pytest.approx(float(drift) * 100, abs=0.05)
        assert (
            float(shown) < 10.0
        ), "the fixtures are fully labelled; the unlabelled fraction must read low"
    assert "marker coverage" not in out
