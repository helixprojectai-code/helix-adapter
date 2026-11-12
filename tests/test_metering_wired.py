"""Wiring test: does a live request actually hit the meter, and does the cap refuse?

WHY THIS FILE EXISTS

On 2026-11-04 the conflict detector, its Cedar policy and 22 tests all existed while nothing in the
request path called any of them — a library plus a test suite wearing a feature's name. A meter is
the same shape of risk: it can be perfect and still never be consulted. So this file drives
the HTTP handlers and asserts, through the response, that the meter is on the path.

It also pins the commercial property the meter exists for: once a tenant's allowance is spent the
endpoint refuses with 402 and no model is reached, so a trial cannot be run up by a stranger.
"""

import importlib

import pytest

fastapi_testclient = pytest.importorskip("fastapi.testclient")
foundry_app = pytest.importorskip("foundry.foundry")

from foundry import metering  # noqa: E402

require_key = (
    foundry_app.require_key
)  # the object the routes are decorated with, not a fresh import


@pytest.fixture
def app_mod(tmp_path, monkeypatch):
    """The application, with a meter file of its own and an unguessable allowance."""
    monkeypatch.setenv("HELIX_USAGE_DB", str(tmp_path / "usage.db"))
    monkeypatch.delenv("HELIX_ALLOWANCE_TOKENS", raising=False)
    monkeypatch.delenv("HELIX_METER_PERIOD", raising=False)
    importlib.reload(metering)
    # Restore whatever was registered before this fixture ran. Popping unconditionally wiped the
    # override another test module had installed, which made unrelated tests fail with 401 — a leak
    # across files, which is exactly the ordering dependency tests/conftest.py exists to prevent.
    absent = object()
    previous = foundry_app.app.dependency_overrides.get(require_key, absent)
    foundry_app.app.dependency_overrides[require_key] = lambda: {"node_id": "meter-test-node"}
    yield foundry_app
    if previous is absent:
        foundry_app.app.dependency_overrides.pop(require_key, None)
    else:
        foundry_app.app.dependency_overrides[require_key] = previous


@pytest.fixture
def client(app_mod):
    return fastapi_testclient.TestClient(app_mod.app)


@pytest.fixture
def fake_model(monkeypatch, app_mod):
    """A stub adapter that reports the usage a real call would have reported."""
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
        return (
            _Adapter(),
            "stub-label",
            {
                "prompt_tokens": 1200,
                "completion_tokens": 300,
                "total_tokens": 1500,
            },
        )

    monkeypatch.setattr(app_mod, "build_adapter", _fake)
    return calls


@pytest.fixture
def no_model(monkeypatch, app_mod):
    """Make any model call fail loudly, so 'refused before spending' is provable."""
    calls = []

    def _boom(model_name):
        calls.append(model_name)
        raise AssertionError(f"model was called despite the allowance being spent: {model_name}")

    monkeypatch.setattr(app_mod, "build_adapter", _boom)
    return calls


def test_a_model_call_is_counted(client, fake_model, monkeypatch):
    monkeypatch.setenv("HELIX_ALLOWANCE_DECISIONS", "10")
    r = client.post("/routed-chat", json={"action": "summarize", "message": "hello"})
    assert r.status_code == 200, r.text

    used = metering.read("meter-test-node")
    assert used["decisions"] == 1
    assert used["model_calls"] == 1
    assert used["total_tokens"] == 1500


def test_a_deterministic_decision_counts_without_spending(client, no_model, monkeypatch):
    monkeypatch.setenv("HELIX_ALLOWANCE_DECISIONS", "10")
    evidence = [
        {"text": "East Coast distillate inventories 19.3M bbl.", "source": "EIA"},
        {"text": "East Coast distillate inventories 19.3B bbl.", "source": "variant"},
    ]
    r = client.post(
        "/routed-chat",
        json={"action": "analyze", "message": "what do the sources say?", "evidence": evidence},
    )
    assert r.status_code == 200, r.text
    assert r.json()["decision"] == "deterministic"
    assert no_model == []

    used = metering.read("meter-test-node")
    assert used["decisions"] == 1, "a deterministic answer is still a decision the client bought"
    assert used["model_calls"] == 0
    assert used["total_tokens"] == 0


def test_the_cap_refuses_before_a_model_is_reached(client, no_model, monkeypatch):
    monkeypatch.setenv("HELIX_ALLOWANCE_DECISIONS", "1")
    # Spend the single allowed decision on the deterministic path, so no model is needed for it.
    evidence = [
        {"text": "region's 11.7M barrels per week refining capacity", "source": "a"},
        {"text": "region's 11.7M b/d refining capacity", "source": "b"},
    ]
    first = client.post(
        "/routed-chat", json={"action": "analyze", "message": "supported?", "evidence": evidence}
    )
    assert first.status_code == 200, first.text

    second = client.post("/routed-chat", json={"action": "summarize", "message": "hello"})
    assert second.status_code == 402, second.text
    body = second.json()["detail"]
    assert body["error"] == "allowance_exhausted"
    assert body["reason"] == "decisions"
    assert body["used"]["decisions"] == 1
    assert no_model == [], "a refused call must not reach the model"


def test_usage_endpoint_reports_the_meter(client, fake_model, monkeypatch):
    monkeypatch.setenv("HELIX_ALLOWANCE_DECISIONS", "5")
    client.post("/routed-chat", json={"action": "summarize", "message": "hello"})

    r = client.get("/usage")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["node_id"] == "meter-test-node"
    assert body["used"]["decisions"] == 1
    assert body["used"]["total_tokens"] == 1500
    assert body["limits"]["decisions"] == 5
    assert body["remaining"]["decisions"] == 4
    assert body["allowed"] is True


def test_no_allowance_configured_means_no_refusals(client, fake_model, monkeypatch):
    monkeypatch.delenv("HELIX_ALLOWANCE_DECISIONS", raising=False)
    for _ in range(12):
        r = client.post("/routed-chat", json={"action": "summarize", "message": "hello"})
        assert r.status_code == 200, r.text
    assert metering.read("meter-test-node")["decisions"] == 12
