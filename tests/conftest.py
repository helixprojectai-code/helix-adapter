"""Shared test fixtures: stub the retrieval layer, not the logic under test.

`qdrant_client` and `sentence_transformers` are absent from the test venv because
sentence-transformers pulls torch. `foundry/foundry.py` imports both at module scope, so
anything that imports the application needs them present.

This originally lived inside tests/test_conflict_routing_wired.py, which had two consequences
worth avoiding:

  * `test_foundry.py` started passing because *another file* had already stubbed the modules —
    a hidden ordering dependency where the suite result depended on collection order;
  * running `test_foundry.py` alone still errored, so the local result and the CI result
    disagreed.

Putting the stubs here makes them apply to every test file in the suite, in any order, and
makes the reason visible in one place.

These stubs are the RETRIEVAL layer only. Nothing stubbed here is the subject of a test; if a
test starts depending on retrieval behaviour it will fail loudly rather than get a fake vector.
"""

import os
import sys
import tempfile
import types

import pytest

# --- application-tree guard ------------------------------------------------------
# `foundry/` and `widget/` are APPLICATIONS in this repository (see the README's map of it): they
# run from a clone and are deliberately not part of the distribution. Tests DO travel in the source
# distribution, so a from-sdist checkout meets test modules that need those trees and cannot have
# them.
#
# The rule is one line at the top of each such module, before the first reference to the tree:
#
#     pytest.importorskip("foundry.units", reason="foundry/ is clone-to-run application code, ...")
#
# A skip that says why is a statement about the checkout — `pytest -q` then reads "skipped: foundry/
# is clone-to-run application code", which is true. An earlier version of this file tried to infer
# those modules from a regex over `from foundry` lines and set collect_ignore; it missed every
# deferred import (fixtures that `import widget.api` at setup, helpers that `import
# foundry.foundry_db` inside a function) and bought 12 failures and 19 errors in a from-sdist run.
# Test modules now guard themselves; there is nothing to infer.

# --- usage meter ----------------------------------------------------------------
# The meter is SQLite and its default path is inside foundry/. Without this, any test that drives a
# request path writes real usage rows into the deployed meter file — test activity showing up in a
# client's invoice data is the worst possible version of a leaked fixture.
if not os.environ.get("HELIX_USAGE_DB"):
    os.environ["HELIX_USAGE_DB"] = os.path.join(tempfile.mkdtemp(prefix="helix-meter-"), "usage.db")


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    """Clear the per-IP request buckets between tests.

    The limiter (20 requests / 60s) is process-global state, so one file's requests ration the next
    file's. Found when a metering test making twelve calls left a routing test failing with 429 —
    a coupling between files, not a fault in either. Each test starts with an empty bucket.
    """
    yield
    foundry = sys.modules.get("foundry.foundry")
    buckets = getattr(foundry, "_rate_buckets", None)
    if buckets is not None:
        buckets.clear()


# --- qdrant_client ---------------------------------------------------------------
_qdrant = types.ModuleType("qdrant_client")
_qdrant.QdrantClient = object
_qdrant_models = types.ModuleType("qdrant_client.models")
_qdrant_models.Distance = object
_qdrant_models.PointStruct = object
_qdrant_models.VectorParams = object
sys.modules.setdefault("qdrant_client", _qdrant)
sys.modules.setdefault("qdrant_client.models", _qdrant_models)

# --- sentence_transformers -------------------------------------------------------
_st = types.ModuleType("sentence_transformers")
_st.SentenceTransformer = object
sys.modules.setdefault("sentence_transformers", _st)


# --- the action plane's sandbox ---------------------------------------------------
@pytest.fixture
def plane_sandbox():
    """A sandbox outside the Hermes home, because the armed policy refuses writes under it.

    pytest's `tmp_path` lives under `~/.hermes` on this host, and the policy forbids writes there —
    correctly: that tree holds the agent's own configuration, skills and cron entries, and a plane
    that can rewrite its own governance is not governed by it.

    Lives here rather than in one test file so every file that drives the plane gets the same
    sandbox rule, in any collection order.
    """
    import shutil
    from pathlib import Path

    # dir="/tmp" explicitly: TMPDIR points into ~/.hermes here, and the whole point is to be
    # outside the tree the policy protects.
    root = Path(tempfile.mkdtemp(prefix="helix-plane-", dir="/tmp"))
    sandbox = root / ".helix" / "sandbox"
    sandbox.mkdir(parents=True)
    try:
        yield sandbox
    finally:
        shutil.rmtree(root, ignore_errors=True)
