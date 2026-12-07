"""Consent-gate and security-override behaviour — the gate had no tests at all.

WHY THIS FILE EXISTS

On 2026-11-04 a behavioural probe of routing.cedar found the privacy-consent gate
denying callers who HAD given consent. Cases 2 and 3 below were failing while the file's
own text claimed the gate was fail-closed and working. Nothing caught it because no test
anywhere touched `data_processing` / `has_consent` / `is_anonymized` — the 12 tests in
test_conflict_routing.py cover the conflict detector and the judge-lane route only.

TWO DEFECTS, OPPOSITE DIRECTIONS

  * The permit required BOTH flags to be PRESENT before evaluating the disjunction, so
    `has_consent: true` with no `is_anonymized` key was denied. The gate failed closed on
    consent — the one direction it must never fail.
  * The forbid dereferenced `context.is_anonymized` before checking presence. Cedar errors
    on an absent attribute and a policy whose condition errors is SKIPPED, so the forbid
    never fired on the exact case its comment names: "absent consent flag + absent
    anonymization flag = deny". It failed OPEN.

A gate that has never failed is a coin-flip with a confident label, so both directions are
asserted here: inputs that must pass, and inputs that must fail.

WHY BEHAVIOUR AND NOT A GREP

Grepping the file for `has_consent` proves the token is present. It says nothing about
whether a caller with consent is admitted. Every test below calls the policy.
"""

import pytest


@pytest.fixture(scope="module")
def cedar():
    """The real foundry routing policy, or skip."""
    from pathlib import Path

    here = Path(__file__).resolve().parents[1] / "foundry"
    # foundry/ is an application tree — clone-to-run, not part of the distribution. Say THAT, rather
    # than handing CedarPolicy an absent file and reporting "Cedar not available: Policy file is
    # empty", which reads like broken packaged policy data and sends the next reader hunting a
    # packaging bug that does not exist.
    for name in ("routing.cedar", "routing.schema"):
        if not (here / name).is_file():
            pytest.skip(
                f"foundry/{name} is absent: foundry/ is clone-to-run application code, "
                "not part of the distribution"
            )
    try:
        from helix_adapter.cedar.policy import CedarPolicy
    except Exception as e:  # pragma: no cover
        pytest.skip(f"helix_adapter.cedar unavailable: {e}")
    try:
        p = CedarPolicy(policy_file=here / "routing.cedar", schema_file=here / "routing.schema")
    except Exception as e:  # pragma: no cover
        pytest.skip(f"CedarPolicy failed to load: {e}")
    if not getattr(p, "is_available", True):
        pytest.skip(f"Cedar not available: {getattr(p, 'validation_error', '')}")
    return p


POOLS = ["high_capability", "cost_optimized", "adversarial", "sovereign", "judge_conflict"]


def _allowed(cedar, context):
    """Pools this context is permitted to use."""
    return [
        pool
        for pool in POOLS
        if cedar.evaluate(
            principal='Helix::Agent::"foundry"',
            action='Helix::Action::"infer"',
            resource=f'Helix::ModelPool::"{pool}"',
            context=context,
        ).authorized
    ]


# ---------------------------------------------------------------------------
# The direction that must never fail: consent given is admitted
# ---------------------------------------------------------------------------


def test_consent_given_is_admitted(cedar):
    """has_consent=true alone, with no is_anonymized key, must be allowed.

    This is the regression: requiring both keys present denied a consenting caller.
    """
    allowed = _allowed(cedar, {"data_processing": True, "has_consent": True})
    assert "high_capability" in allowed or "cost_optimized" in allowed


def test_anonymised_is_admitted(cedar):
    """is_anonymized=true alone, with no has_consent key, must be allowed."""
    allowed = _allowed(cedar, {"data_processing": True, "is_anonymized": True})
    assert "high_capability" in allowed or "cost_optimized" in allowed


def test_both_flags_present_and_true_is_admitted(cedar):
    allowed = _allowed(cedar, {"data_processing": True, "is_anonymized": True, "has_consent": True})
    assert "high_capability" in allowed or "cost_optimized" in allowed


# ---------------------------------------------------------------------------
# The fail-closed direction: absent or false means deny
# ---------------------------------------------------------------------------


def test_neither_flag_present_is_denied(cedar):
    """The case the old forbid skipped because the absent attribute errored.

    Its own comment says "absent consent flag + absent anonymization flag = deny".
    """
    allowed = _allowed(cedar, {"data_processing": True})
    assert "high_capability" not in allowed
    assert "cost_optimized" not in allowed


def test_both_flags_false_is_denied(cedar):
    allowed = _allowed(
        cedar, {"data_processing": True, "is_anonymized": False, "has_consent": False}
    )
    assert "high_capability" not in allowed
    assert "cost_optimized" not in allowed


def test_consent_false_anonymised_absent_is_denied(cedar):
    allowed = _allowed(cedar, {"data_processing": True, "has_consent": False})
    assert "high_capability" not in allowed
    assert "cost_optimized" not in allowed


# ---------------------------------------------------------------------------
# The gate must not engage when it is not relevant
# ---------------------------------------------------------------------------


def test_no_data_processing_is_not_gated(cedar):
    allowed = _allowed(cedar, {"action_type": "summarize"})
    assert allowed, "ordinary routing must survive with no data_processing flag"


# ---------------------------------------------------------------------------
# Policy 6 — proportional-security override
# ---------------------------------------------------------------------------


def test_override_without_sentinel_is_denied(cedar):
    allowed = _allowed(cedar, {"security_override": True})
    assert "high_capability" not in allowed
    assert "cost_optimized" not in allowed


def test_override_with_sentinel_is_admitted(cedar):
    allowed = _allowed(
        cedar, {"security_override": True, "exception_justification": "sentinel_approved"}
    )
    assert "high_capability" in allowed or "cost_optimized" in allowed


def test_override_with_wrong_justification_is_denied(cedar):
    allowed = _allowed(
        cedar, {"security_override": True, "exception_justification": "self_approved"}
    )
    assert "high_capability" not in allowed
    assert "cost_optimized" not in allowed
