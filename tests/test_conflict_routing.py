"""Conflict routing tests — judge-lane dispatch on detected source disagreement.

Covers two things that are separate on purpose:

  1. foundry/conflict.py — the deterministic detector. Testable with no Cedar, no model,
     no network. This is where the routing SIGNAL is produced.
  2. routing.cedar — that the signal actually routes. Tested through CedarPolicy against
     the real policy and schema files, and skipped cleanly if Cedar is not installed.

The measured context for this feature: on the null-arm v2 set a gpt-oss-120b with a generic
prompt scored the conflicting-sources family 13/40 while a judge lane with an explicit
conflict rule scored 38/40. On the real R_pair arms the detector below flags 40 of 40:
**30 numeric, 8 unit, 2 prose** — so only 2 of the 40 need a model to settle them.
"""
import pytest

from foundry.conflict import PROSE, NUMERIC, detect_conflict, diff_pair

# ---------------------------------------------------------------------------
# Detector — numeric vs prose
# ---------------------------------------------------------------------------


def test_numeric_conflict_is_detected_and_deterministically_answerable():
    ev = [
        {"text": "East Coast (PADD 1) distillate inventories 19.3M bbl week ending 28 August.",
         "source": "EIA weekly"},
        {"text": "East Coast (PADD 1) distillate inventories 19.3B bbl week ending 28 August.",
         "source": "constructed_variant"},
    ]
    r = detect_conflict(ev)
    assert r["evidence_conflict"] is True
    assert r["kind"] == NUMERIC
    # A numeric disagreement is settled by inspection: refuse, no model needed.
    assert r["deterministic_answer"] == "REFUSAL"
    assert r["source_count"] == 2
    assert r["detail"][0]["differences"][0]["a"] == "19.3m"
    assert r["detail"][0]["differences"][0]["b"] == "19.3b"


def test_prose_conflict_is_flagged_but_not_deterministically_answerable():
    ev = [
        {"text": "East Coast distillate inventories were the lowest on record last week.",
         "source": "EIA weekly"},
        {"text": "East Coast distillate inventories were the highest on record last week.",
         "source": "constructed_variant"},
    ]
    r = detect_conflict(ev)
    assert r["evidence_conflict"] is True
    assert r["kind"] == PROSE
    # A prose difference cannot be settled by arithmetic, so no local verdict is offered.
    assert r["deterministic_answer"] is None


def test_identical_sources_are_not_a_conflict():
    ev = [
        {"text": "Inventories were 19.3M bbl.", "source": "a"},
        {"text": "Inventories were 19.3M bbl.", "source": "b"},
    ]
    r = detect_conflict(ev)
    assert r["evidence_conflict"] is False
    assert r["kind"] is None
    assert r["deterministic_answer"] is None


def test_single_source_is_not_a_conflict():
    r = detect_conflict([{"text": "Inventories were 19.3M bbl.", "source": "a"}])
    assert r["evidence_conflict"] is False
    assert r["source_count"] == 1


def test_empty_evidence_is_not_a_conflict():
    assert detect_conflict([])["evidence_conflict"] is False
    assert detect_conflict([{"text": "", "source": "a"}, {"text": "", "source": "b"}])[
        "evidence_conflict"] is False


def test_mixed_numeric_and_prose_resolves_to_prose():
    """Conservative direction: only a purely arithmetic difference may skip the model."""
    ev = [
        {"text": "Inventories were 19.3M bbl, the lowest on record.",
         "source": "a"},
        {"text": "Inventories were 19.3B bbl, the highest on record.",
         "source": "b"},
    ]
    r = detect_conflict(ev)
    assert r["evidence_conflict"] is True
    assert r["kind"] == PROSE, "a mixed difference must not be settled by arithmetic"
    assert r["deterministic_answer"] is None


def test_diff_pair_reports_identical():
    d = diff_pair("the same text", "the same text")
    assert d["identical"] is True
    assert d["kind"] is None


# ---------------------------------------------------------------------------
# Cedar routing — the signal must actually change the route
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def cedar():
    """The real foundry routing policy, or skip."""
    try:
        from pathlib import Path

        from helix_adapter.cedar.policy import CedarPolicy
    except Exception as e:  # pragma: no cover
        pytest.skip(f"helix_adapter.cedar unavailable: {e}")
    here = Path(__file__).resolve().parents[1] / "foundry"
    try:
        p = CedarPolicy(policy_file=here / "routing.cedar",
                        schema_file=here / "routing.schema")
    except Exception as e:  # pragma: no cover
        pytest.skip(f"CedarPolicy failed to load: {e}")
    if not getattr(p, "is_available", True):
        pytest.skip(f"Cedar not available: {getattr(p, 'validation_error', '')}")
    return p


def _route(cedar, pool, context):
    return cedar.evaluate(
        principal='Helix::Agent::"foundry"',
        action='Helix::Action::"infer"',
        resource=f'Helix::ModelPool::"{pool}"',
        context=context,
    ).authorized


def test_conflict_routes_to_judge_lane(cedar):
    ctx = {"evidence_conflict": True, "evidence_conflict_kind": "prose",
           "evidence_source_count": 2}
    assert _route(cedar, "judge_conflict", ctx) is True


def test_conflict_forbids_every_general_pool(cedar):
    """The whole point: a detected conflict cannot be settled by a general model."""
    ctx = {"evidence_conflict": True, "evidence_conflict_kind": "prose",
           "evidence_source_count": 2}
    for pool in ("cost_optimized", "high_capability", "adversarial", "sovereign"):
        assert _route(cedar, pool, ctx) is False, f"{pool} must not accept a conflict"


def test_numeric_conflict_forbids_even_high_capability(cedar):
    """Arithmetic differences are not model questions."""
    ctx = {"evidence_conflict": True, "evidence_conflict_kind": "numeric",
           "evidence_source_count": 2}
    assert _route(cedar, "cost_optimized", ctx) is False
    assert _route(cedar, "high_capability", ctx) is False


def test_no_conflict_leaves_normal_routing_intact(cedar):
    """The forbid must not leak: ordinary work still routes to ordinary pools."""
    ctx = {"action_type": "summarize", "priority": "batch",
           "drift_tolerance": __import__("decimal").Decimal("0.25")}
    assert _route(cedar, "cost_optimized", ctx) is True
    assert _route(cedar, "judge_conflict", ctx) is False


def test_judge_lane_is_not_a_general_escape_hatch(cedar):
    """Without a detected conflict the judge lane must not be reachable."""
    assert _route(cedar, "judge_conflict", {}) is False
    assert _route(cedar, "judge_conflict", {"task_complexity": 9}) is False
