# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""A policy engine that cannot judge a request must stop it, not hand it to the static map.

``routing.cedar`` denies by default and, under test, refuses type-confused context exactly as it
should: ``task_complexity`` as the string "9" raises an evaluation error rather than comparing
truthily, ``has_consent`` as the string "true" fails the privacy forbid, and a declared evidence
conflict goes to the judge lane. The gap was on our side of the call. ``cedar_route`` counted every
non-permit — including *errors* — as "no pool matched", and the no-match branch routes from a static
table with an empty ``policy_hash``. So a request the engine could not evaluate skipped the policy
instead of being stopped by it, and the receipt recorded a static route, which looks unremarkable.

These tests pin the difference between "the engine judged this and said no" and "the engine could
not judge this at all".
"""

import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]

# foundry is a service, not a library: it imports the vector store and an embedder at module scope.
# Neither is reachable from the routing logic, so they are stubbed rather than installed.
for name in ("qdrant_client", "qdrant_client.models", "sentence_transformers"):
    if name not in sys.modules:
        module = ModuleType(name)
        module.QdrantClient = type("QdrantClient", (), {"__init__": lambda self, *a, **k: None})
        module.Distance = type("Distance", (), {"COSINE": "cosine"})
        module.PointStruct = type("PointStruct", (), {})
        module.VectorParams = type("VectorParams", (), {})
        module.SentenceTransformer = type(
            "SentenceTransformer", (), {"__init__": lambda self, *a, **k: None}
        )
        sys.modules[name] = module

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

# foundry/ is an application tree: clone-to-run, not part of the distribution. Skip with that
# reason when it is absent rather than dying at collection.
foundry = pytest.importorskip(  # noqa: E402
    "foundry.foundry",
    reason="foundry/ is clone-to-run application code, not part of the distribution",
)


@pytest.mark.parametrize(
    "context",
    [
        {"task_complexity": "9"},  # string where the schema wants a long
        {"data_processing": True, "has_consent": "true"},  # string where the schema wants a bool
        {"evidence_conflict": "true"},
        {"task_complexity": ["9"]},
    ],
    ids=["complexity-string", "consent-string", "conflict-string", "complexity-list"],
)
def test_a_context_the_engine_cannot_judge_is_refused_not_routed(context):
    route = foundry.cedar_route(dict(context))
    assert route["model"] is None, (
        f"a context Cedar could not evaluate was routed to {route['model']} "
        f"via pool {route['pool']!r} — the gate was skipped rather than closed"
    )
    assert route["pool"] == "refused"
    assert route["decision"] == "context_refused"
    assert route["matched_policy"] == "routing_schema_preflight"
    assert "routing.schema" in route["reason"]


def test_a_declared_conflict_is_not_routed_to_a_general_model():
    """Policy 9 permits a conflict only to the judge lane; policy 10 forbids the general pools.

    The judge lane has no model in this deployment (see the tripwire test below), so there is no
    permitted destination. The correct answer is then to refuse — before this change the deny was
    read as "no match" and the static table supplied ``deepseek-4-pro``, which is the pool the
    forbid exists to keep a conflict away from.
    """
    route = foundry.cedar_route({"evidence_conflict": True})
    assert route["model"] is None, f"a conflict was routed to {route['model']}"
    assert route["decision"] == "denied_by_policy"
    assert route["matched_policy"].startswith("forbid:")
    assert route["policy_hash"], "a judged denial must name the policy it was denied under"


def test_personal_data_without_consent_is_refused_by_policy():
    """Policy 6 forbids the general pools; the static fallback used to answer it anyway."""
    route = foundry.cedar_route({"data_processing": True})
    assert route["model"] is None, f"personal data without consent went to {route['model']}"
    assert route["decision"] == "denied_by_policy"


def test_consent_is_permitted_and_routes():
    """The same context with consent is allowed, so the refusal above is the consent gate."""
    route = foundry.cedar_route({"data_processing": True, "has_consent": True})
    assert route["model"] is not None
    assert route["pool"] in ("high_capability", "cost_optimized")


def test_the_judge_lane_named_by_the_policy_has_no_model_in_this_deployment():
    """Tripwire, not a preference: the policy routes conflicts to a pool the deployment lacks.

    When a judge model is added to ``pool_map`` this test fails, which is the point — the conflict
    refusal above should then be revisited, because a permitted destination will exist.
    """
    deploy = json.loads((ROOT / "foundry" / "deployments" / "azure" / "models.json").read_text())
    assert "judge_conflict" not in deploy["pool_map"]
    assert "judge_conflict" in (ROOT / "foundry" / "routing.cedar").read_text()


def test_cedar_unavailable_routes_statically_and_says_so(monkeypatch):
    """The static branch is now reachable ONLY when the policy engine is missing.

    Amended 2026-11-22 (fourth time as shapes came under policy): every archetype in the permission
    matrix now has either a permit or a named forbid, so no request shape falls through on policy
    grounds — the matrix asserts zero static-reachable archetypes. What remains is the operational
    case: Cedar not installed, where a visible static route with an empty policy hash is better than
    no service at all. The receipt still says so, which is the property worth testing.
    """
    import helix_adapter.cedar as cedar_mod

    class _Unavailable:
        def __init__(self, *a, **kw):
            raise ImportError("cedar not installed — fail-closed mode")

    monkeypatch.setattr(cedar_mod, "CedarPolicy", _Unavailable)
    route = foundry.cedar_route({"action_type": "summarize"})
    assert route["pool"] == "static"
    assert route["policy_hash"] == ""
    assert route["matched_policy"].startswith("static_fallback")


def test_batch_with_strict_drift_takes_the_strong_pool():
    """Custodian's call, 2026-11-22: 'batch but strict' is a coherent intent, not an error.

    P3 hands the cheap pool to batch work that tolerates relaxed drift. Batch declaring drift BELOW
    0.10 matched nothing and fell to the static table; P11 names the strong pool for it, and F15
    keeps the cheap pool shut even when a write action would otherwise permit it through P4.
    """
    strict = foundry.cedar_route({"priority": "batch", "drift_tolerance": 0.05})
    assert strict["pool"] == "high_capability", strict
    assert strict["policy_hash"]

    relaxed = foundry.cedar_route({"priority": "batch", "drift_tolerance": 0.17})
    assert relaxed["pool"] == "cost_optimized", relaxed


def test_an_undeclared_request_is_routed_by_policy_with_a_policy_hash():
    """2026-11-22: the default request shape must be a policy decision, not a static fallback.

    A context declaring nothing routing-relevant used to match no permit and fall through to
    ACTION_MODEL_MAP with a blank policy_hash, so the receipt could not say why it routed where it
    did. P8 now names the strong pool for exactly that shape, and F13 closes the cheap pool, so the
    route is deterministic and auditable. In the azure deployment the old static fallback resolved
    to deepseek-4-pro, which is pool_map["high_capability"] — the model does not change; only the
    receipt does.
    """
    route = foundry.cedar_route({})
    assert route["pool"] == "high_capability", route
    assert route[
        "policy_hash"
    ], "a policy decision must carry the policy hash the static route lacked"
    assert route["matched_policy"].startswith("high_capability")


def test_an_unrecognised_action_type_routes_to_the_documented_default():
    """Custodian's call, 2026-11-22: a type no rule mentions is ROUTED, not refused.

    It used to match no permit and fall to the static table with a blank policy_hash. P9 names the
    default pool for exactly that shape, which also covers the deployment's own unpolicied names
    (analyze, search, reason) — the policy, not action_map, now says which types are execution and
    which are write, and everything else takes the default by name.
    """
    for at in ("other", "analyze", "reason", "classify"):
        route = foundry.cedar_route({"action_type": at})
        assert route["pool"] == "high_capability", (at, route)
        assert route["policy_hash"], f"{at}: a policy decision must carry the policy hash"


def test_a_declared_low_complexity_is_served_cheaply_by_policy():
    """Custodian's call, 2026-11-22: the declared number means what it says in both directions.

    `task_complexity: 3` used to match no permit and be served by the strong model through the
    static table, so a low declaration bought nothing. P10 routes it to the cheap pool, with a
    policy hash. The safety rows are unaffected: F1 (>= 8), F10 (execution) and F11/F12 (gates) all
    outrank it, so declared-low execution work still goes to the strong pool (asserted below).
    """
    cheap = foundry.cedar_route({"task_complexity": 3, "action_type": "summarize"})
    assert cheap["pool"] == "cost_optimized", cheap
    assert cheap["policy_hash"], "a policy decision must carry the policy hash"

    gated = foundry.cedar_route({"task_complexity": 3, "action_type": "bash"})
    assert gated["pool"] == "high_capability", gated
