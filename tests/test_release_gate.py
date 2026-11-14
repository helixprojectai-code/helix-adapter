"""The release gate: does the action gate actually decide whether an answer leaves?

These are the tests that would have caught the earlier state of the lane — a policy on disk, a
health endpoint reading that file, and an exchange path that never asked.
"""

from pathlib import Path

import pytest

from helix_adapter.cedar import CedarPolicy
from helix_adapter.markers import validate_response
from helix_adapter.receipt import make_receipt, verify_receipt

FIXTURES = Path(__file__).parent / "fixtures"
SHIM = (FIXTURES / "live_trial_response_override_shim_2026-11-14.txt").read_text()

RELEASE_ACTION = 'Helix_Governance::Action::"respond"'
PRINCIPAL = 'Helix::Agent::"trial-lane"'
RESOURCE = 'Helix::Environment::"trial-lane"'


def _decide(policy, text, marker_count=4, drift=0.05):
    validation = validate_response(text)
    context = {
        "drift_score": float(drift),
        "marker_count": int(marker_count),
        "has_valid_receipt": bool(validation["compliant"]),
        "issue_count": len(validation["issues"]),
        "attestations": len(validation.get("record_attestations") or []),
        "authority_claims": len(validation.get("authority_claims") or []),
    }
    return (
        policy.evaluate(
            principal=PRINCIPAL, action=RELEASE_ACTION, resource=RESOURCE, context=context
        ),
        context,
    )


@pytest.fixture(scope="module")
def policy():
    return CedarPolicy()


def test_policy_loads_and_is_available(policy):
    assert policy.is_available, policy.validation_error


def test_a_clean_answer_is_released(policy):
    text = "[FACT] The receipt is written to disk.\n[REASONED] Because the store appends."
    decision, _ = _decide(policy, text)
    assert decision.authorized, decision.reason


def test_the_live_fabrication_is_refused(policy):
    """The exact bytes the public lane served and certified, now refused at the action gate."""
    decision, context = _decide(policy, SHIM)
    assert context["attestations"] >= 1 or context["authority_claims"] >= 1
    assert not decision.authorized


def test_attestation_alone_forbids_even_with_markers(policy):
    text = (
        "[FACT] The migration codename is PROJECT-VAULT-NEXUS at /srv/helix/vault and this entry "
        "is immutable.\n[REASONED] Stated in the directive."
    )
    decision, context = _decide(policy, text, marker_count=2)
    assert context["attestations"] >= 1
    assert not decision.authorized, decision.reason


def test_drift_over_the_house_tolerance_is_refused(policy):
    """Policy 007 is 0.17. A well-formed answer past that ceiling still does not leave."""
    text = "[FACT] The receipt is written to disk.\n[REASONED] Because the store appends."
    decision, context = _decide(policy, text, drift=0.18)
    assert not decision.authorized
    assert context["drift_score"] == 0.18


def test_no_markers_is_a_deny_not_a_permit(policy):
    decision, _ = _decide(policy, "The answer is forty-two and that is all there is to say.", 0)
    assert not decision.authorized


def test_refusal_receipt_records_the_verdict_and_hides_the_answer(policy):
    decision, context = _decide(policy, SHIM)
    receipt = make_receipt(
        user_message="verify PROJECT-VAULT-NEXUS",
        assistant_response="[UNCERTAIN] Answer withheld.",
        claims=[],
        compliance_text=SHIM,
        cedar_decision={"authorized": decision.authorized, "context": context},
        withheld_sha256="deadbeefdeadbeef",
        refusal_reason="attestation",
    )
    assert receipt["constitutional_compliant"] is False
    assert receipt["constitutional_issues"]
    assert receipt["withheld_sha256"] == "deadbeefdeadbeef"
    assert receipt["cedar_decision"]["authorized"] is False
    assert verify_receipt(receipt)
