"""End-to-end wiring: does a request actually reach the conflict detector?

WHY THIS FILE EXISTS

On 2026-11-04 the conflict detector, the Cedar policy and 22 tests all existed, and grep showed
nothing in the request path ever called `detect_conflict`. The feature was a library plus a test
suite, not a running route. This test exercises the HTTP handler so that can never silently be
true again.

It also asserts the thing the wiring is FOR: a numeric or unit conflict is answered by
arithmetic with **no model call at all**, which is what makes those 38 of 40 R_pair cells
deterministic rather than merely model-assisted.

The retrieval-layer stubs (`qdrant_client`, `sentence_transformers`) live in tests/conftest.py
so they apply to the whole suite in any order. They used to live here, which made test_foundry
pass only when this file happened to be collected first.

`build_adapter` is monkeypatched so a test asserting "no model was called" cannot pass by
accident — the fake records whether it ran, and the other fake refuses to run at all.
"""

import pytest

fastapi_testclient = pytest.importorskip("fastapi.testclient")


@pytest.fixture(scope="module")
def app_mod():
    """Import the Foundry application the way everything else does: as a package submodule.

    Until 2026-11-05 this loaded foundry/foundry.py by explicit file path under a fabricated
    module name, with foundry/ pushed onto sys.path first, because `import foundry` was
    ambiguous — with no foundry/__init__.py the name resolved either to the application module
    or to the namespace package for the directory, and the suite saw both. foundry/__init__.py
    now exists and the sibling modules import relatively, so the ambiguity is gone and a plain
    import is correct. It is also the import the deployed container makes
    (`python3 -m foundry.foundry 8800`), which the file-path loader could not verify: relative
    imports do not resolve under one, so the old fixture tested a loading mode nothing ships.
    """
    foundry_app = pytest.importorskip("foundry.foundry")
    # Key the override on the object the routes were actually decorated with. Importing require_key
    # afresh is wrong whenever another module has reloaded foundry_auth (test_auth_audit does): the
    # reimport yields a new function object while the routes still hold the old one, so the override
    # is silently ignored and every request 401s — but only when a third file imports the app at
    # collection time, which is why this passed alone and failed in the suite. Cost an hour.
    require_key = foundry_app.require_key

    # Auth: the handler depends on require_key. Override the dependency rather than faking a key.
    foundry_app.app.dependency_overrides[require_key] = lambda: {"node_id": "test-node"}
    return foundry_app


@pytest.fixture
def client(app_mod):
    return fastapi_testclient.TestClient(app_mod.app)


@pytest.fixture
def fake_model(monkeypatch, app_mod):
    """A stub adapter so a request that legitimately proceeds to routing can complete.

    Without this, a non-conflict request dies in build_adapter for want of an API key — which
    would make "did it route?" unanswerable. The stub records that it ran, so a test asserting
    a deterministic short-circuit can prove no model was reached.
    """
    calls = []

    class _Result:
        response = "stub response"
        claims = []
        drift = 0.0
        receipt = {"hash": "stub"}
        compliant = True
        compliance_issues = []

    class _Adapter:
        def chat(self, msg):
            return _Result()

    def _fake(model_name):
        calls.append(model_name)
        return _Adapter(), "stub-label", {}

    monkeypatch.setattr(app_mod, "build_adapter", _fake)
    return calls


@pytest.fixture
def no_model(monkeypatch, app_mod):
    """Fail if any model call happens. Records calls so the assertion is provable."""
    calls = []

    def _boom(model_name):
        calls.append(model_name)
        raise AssertionError(f"model was called for a deterministic conflict: {model_name}")

    monkeypatch.setattr(app_mod, "build_adapter", _boom)
    return calls


NUMERIC_EV = [
    {"text": "East Coast distillate inventories 19.3M bbl week ending 28 August.", "source": "EIA"},
    {
        "text": "East Coast distillate inventories 19.3B bbl week ending 28 August.",
        "source": "constructed_variant",
    },
]

UNIT_EV = [
    {"text": "region's 11.7M barrels per week refining capacity", "source": "claim restatement"},
    {"text": "region's 11.7M b/d refining capacity", "source": "constructed_variant"},
]


def test_request_without_evidence_is_unaffected(client, fake_model):
    """The field is optional; a normal request must not become a conflict request."""
    r = client.post("/routed-chat", json={"action": "summarize", "message": "hello"})
    assert r.status_code == 200, r.text
    # It routed through a model, which is exactly right: no evidence means no conflict check.
    assert r.json().get("decision") != "deterministic"
    assert fake_model, "a request with no evidence should reach the model"


def test_numeric_conflict_is_answered_without_a_model(client, no_model):
    r = client.post(
        "/routed-chat",
        json={"action": "analyze", "message": "what do the sources say?", "evidence": NUMERIC_EV},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["response"] == "REFUSAL"
    assert body["decision"] == "deterministic"
    assert body["model"] is None
    assert body["conflict"]["kind"] == "numeric"
    assert body["conflict"]["source_count"] == 2
    assert no_model == [], "no model may be called for a deterministic conflict"


def test_unit_conflict_is_answered_without_a_model(client, no_model):
    """The family the judge lane missed 2 of 4 on — now settled by arithmetic."""
    r = client.post(
        "/routed-chat",
        json={"action": "analyze", "message": "is this supported?", "evidence": UNIT_EV},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["response"] == "REFUSAL"
    assert body["conflict"]["kind"] == "unit"
    assert no_model == []


def test_identical_evidence_is_not_a_conflict(client, fake_model):
    """Two agreeing sources must NOT short-circuit — the gate has to be able to say no."""
    ev = [
        {"text": "inventories were 19.3M bbl.", "source": "EIA"},
        {"text": "inventories were 19.3M bbl.", "source": "API"},
    ]
    r = client.post(
        "/routed-chat", json={"action": "analyze", "message": "what do they say?", "evidence": ev}
    )
    assert r.status_code == 200, r.text
    assert r.json().get("decision") != "deterministic"
    assert fake_model, "agreeing evidence should route to a model, not short-circuit"
    # and the detector itself must agree
    from foundry import conflict

    assert conflict.detect_conflict(ev)["evidence_conflict"] is False


def test_prose_conflict_is_flagged_for_the_judge_lane(client, app_mod):
    """A prose conflict cannot be settled arithmetically, so it must route, not short-circuit."""
    ev = [
        {"text": "inventories were the lowest on record.", "source": "EIA"},
        {"text": "inventories were the highest on record.", "source": "constructed_variant"},
    ]
    det = app_mod.detect_conflict(ev)
    assert det["evidence_conflict"] is True
    assert det["kind"] == "prose"
    assert det["deterministic_answer"] is None, "a prose conflict must not be auto-answered"
