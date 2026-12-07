"""Functional tests for foundry/foundry.py that need the `widget` extra
(fastapi/openai) — see test_foundry_syntax.py for the zero-dependency checks
that run in every environment regardless.

These skip cleanly (not error) when fastapi/openai aren't installed, since
they're an optional extra, not a core dev dependency.
"""

import importlib
import sys

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("openai")
# foundry/ itself is clone-to-run application code and is not part of the distribution.
pytest.importorskip(
    "foundry.foundry",
    reason="foundry/ is clone-to-run application code, not part of the distribution",
)

APP_MODULE = "foundry.foundry"


@pytest.fixture
def foundry_module(monkeypatch):
    """Import the Foundry application fresh under the default (azure) deployment.

    Import-time side effects are limited to reading deployments/<name>/models.json
    — no live API calls happen until a route handler actually invokes a model,
    so this is safe to import without real credentials.

    The module is imported as `foundry.foundry`, qualified by its package. Until 2026-11-05 this
    file put `foundry/` on sys.path at module scope and imported the bare name `foundry` — which
    (a) resolved to the application file only because that path insert existed, (b) made the bare
    name mean the directory's namespace package for every OTHER test file collected after this
    one, and (c) was the reason `pytest tests/` could not import `foundry.units` at all. The
    path insert is gone; the name is now unambiguous.
    """
    # Scoped, not setdefault: at module scope this leaked HELIX_DEPLOYMENT=azure into every test
    # file collected afterwards, which is exactly the class of bug the docstring above describes.
    # monkeypatch puts the environment back when the test ends.
    monkeypatch.setenv("HELIX_DEPLOYMENT", "azure")
    if APP_MODULE in sys.modules:
        del sys.modules[APP_MODULE]
    return importlib.import_module(APP_MODULE)


def test_foundry_imports_cleanly(foundry_module):
    assert foundry_module.app is not None
    assert len(foundry_module.app.routes) > 0


def test_cedar_route_returns_enriched_schema(foundry_module):
    """v1.7.4 added decision/matched_policy/policy_version to the routing
    return value (Shape Bureau Vector 1 / RFC 0004). Lock the shape down."""
    result = foundry_module.cedar_route({})
    for key in (
        "model",
        "pool",
        "decision",
        "matched_policy",
        "policy_hash",
        "policy_version",
        "reason",
    ):
        assert key in result, f"cedar_route() result missing {key!r}"


def test_cedar_route_none_context_fields_are_dropped(foundry_module):
    """Regression test for the None -> literal "None" string bug fixed in
    1.7.3 — cedar_route() must filter None values before evaluation."""
    result = foundry_module.cedar_route({"action_type": None, "task_complexity": 5})
    # Should not raise, and should resolve to a real pool or the static fallback.
    assert result["pool"] in foundry_module.MODEL_POOLS or result["pool"] == "static"


def test_health_route_responds(foundry_module):
    from fastapi.testclient import TestClient

    client = TestClient(foundry_module.app)
    resp = client.get("/health")
    assert resp.status_code == 200
