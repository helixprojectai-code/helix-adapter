"""The page's model lane comes from the deployment profile, not from hard-coded strings.

The trial's spend ceiling is decided by which model is behind the page, so where that model is
chosen has to be a file a runbook can point at. These tests hold the loader to the two failure
modes that matter: a profile that names nothing (must fail loudly rather than quietly fall back to a
bigger model), and a profile that is named but unreadable.
"""

from __future__ import annotations

import importlib
import json
from pathlib import Path

import pytest

# widget/ is an application tree: clone-to-run, not part of the distribution. Guard on the PACKAGE
# NAME only — importing widget.api at collection time would execute the application.
pytest.importorskip(
    "widget",
    reason="widget/ is clone-to-run application code, not part of the distribution",
)


@pytest.fixture()
def profile_dir(tmp_path):
    def build(**overrides):
        cfg = {
            "endpoint": "https://example.invalid/openai/v1",
            "key_env": "TRIAL_TEST_KEY",
            "azure": True,
            "pool_map": {"high_capability": "tiny-model", "cost_optimized": "other-model"},
            "models": {
                "tiny-model": {
                    "deployment": "tiny-model-deployment",
                    "label": "Tiny Model",
                    "temperature": 0.0,
                },
                "other-model": {"deployment": "other", "label": "Other"},
            },
        }
        cfg.update(overrides)
        (tmp_path / "models.json").write_text(json.dumps(cfg))
        return tmp_path

    return build


def _loader(monkeypatch, path=None, name=None):
    import widget.api as api

    monkeypatch.delenv("HELIX_DEPLOYMENT", raising=False)
    monkeypatch.delenv("HELIX_DEPLOYMENT_DIR", raising=False)
    if path is not None:
        monkeypatch.setenv("HELIX_DEPLOYMENT_DIR", str(path))
    if name is not None:
        monkeypatch.setenv("HELIX_DEPLOYMENT", name)
    return api._deployment_profile()


def test_no_profile_means_the_built_in_default(monkeypatch):
    assert _loader(monkeypatch) is None


def test_profile_supplies_the_model_endpoint_and_token_argument(monkeypatch, profile_dir):
    profile = _loader(monkeypatch, profile_dir())
    assert profile["model_id"] == "tiny-model"
    assert profile["deployment"] == "tiny-model-deployment"
    assert profile["label"] == "Tiny Model"
    assert profile["endpoint"] == "https://example.invalid/openai/v1"
    assert profile["key_env"] == "TRIAL_TEST_KEY"
    # Azure deployments reject max_tokens; the profile's `azure` flag decides which kwarg is used.
    assert profile["max_tokens_param"] == "max_completion_tokens"


def test_a_non_azure_profile_uses_max_tokens(monkeypatch, profile_dir):
    profile = _loader(monkeypatch, profile_dir(azure=False))
    assert profile["max_tokens_param"] == "max_tokens"


def test_a_named_profile_that_does_not_exist_fails_loudly(monkeypatch):
    with pytest.raises(RuntimeError, match="names no profile"):
        _loader(monkeypatch, name="no-such-deployment")


def test_the_shipped_trial_profile_is_readable(monkeypatch):
    """The real profile in the tree: one model in every lane, so nobody is routed upward."""
    profile = _loader(monkeypatch, name="trial")
    shipped = Path(__file__).parent.parent / "foundry" / "deployments" / "trial" / "models.json"
    cfg = json.loads(shipped.read_text())
    assert profile["deployment"] == cfg["models"][cfg["pool_map"]["high_capability"]]["deployment"]
    assert (
        len(set(cfg["pool_map"].values())) == 1
    ), "the trial must not route to more than one model"


def test_missing_key_stops_the_import(monkeypatch, profile_dir):
    """A profile whose key is absent must raise — falling back would change the lane silently."""
    import widget.api as api

    path = profile_dir(key_env="A_KEY_THAT_IS_NOT_SET_ANYWHERE")
    monkeypatch.setenv("HELIX_DEPLOYMENT_DIR", str(path))
    monkeypatch.delenv("A_KEY_THAT_IS_NOT_SET_ANYWHERE", raising=False)
    monkeypatch.setattr(api, "_env_or_file", lambda var: "")
    with pytest.raises(RuntimeError, match="needs A_KEY_THAT_IS_NOT_SET_ANYWHERE"):
        importlib.reload(api)
    monkeypatch.delenv("HELIX_DEPLOYMENT_DIR", raising=False)
    importlib.reload(api)  # leave the module importable for the rest of the suite
