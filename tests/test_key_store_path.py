"""The key store's default location must never invent a second store.

WHY THIS FILE EXISTS

Before 2026-11-05 `foundry_db.DB_PATH` fell back to `~/helix/keys/foundry_keys.db` when
`FOUNDRY_KEYS_DB` was unset. Nothing in the deployment creates that directory, so the failure mode
was not an error: `get_conn()` would happily create an **empty** store in a home directory, every
issued key would read as invalid, and the operator would mint fresh keys against a file nothing else
was using.

The residue is what makes this worth a guard rather than a comment — two stale stores were still on
the estate, one key each, dated 2026-06-30 and 2026-07-15, both world-readable (0644), one on
helixclaw and one beside the live store on core. They are parked now, not deleted. A default that
quietly diverges from the deployment is the kind of defect that costs an afternoon of "the key is
wrong" debugging, so it gets a test that fails the moment it comes back.
"""

import importlib
from pathlib import Path

import pytest

# foundry/ is an application tree: clone-to-run, not part of the distribution. The default this
# file pins lives in foundry/foundry_db.py, so a checkout without the tree has nothing to test.
pytest.importorskip(
    "foundry.foundry_db",
    reason="foundry/ is clone-to-run application code, not part of the distribution",
)


def _default_path(monkeypatch, value):
    """Reload the module with FOUNDRY_KEYS_DB set to `value` (or removed) and return DB_PATH."""
    if value is None:
        monkeypatch.delenv("FOUNDRY_KEYS_DB", raising=False)
    else:
        monkeypatch.setenv("FOUNDRY_KEYS_DB", value)
    import foundry.foundry_db as module

    return importlib.reload(module).DB_PATH


def test_default_lives_under_dot_helix(monkeypatch):
    """The fallback must match where the container puts the store, not a path nothing creates."""
    path = _default_path(monkeypatch, None)
    assert path == Path.home() / ".helix" / "foundry_keys.db"
    assert "helix/keys" not in str(path), (
        "the legacy default is back: it opens an empty store instead of failing, which silently "
        "invalidates every issued key"
    )


def test_env_var_wins(monkeypatch, tmp_path):
    target = tmp_path / "custom.db"
    assert _default_path(monkeypatch, str(target)) == target


def test_empty_env_var_falls_back(monkeypatch):
    """`FOUNDRY_KEYS_DB=` with an empty substitution must not resolve to the current directory."""
    assert _default_path(monkeypatch, "") == Path.home() / ".helix" / "foundry_keys.db"
