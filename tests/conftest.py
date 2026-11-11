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

import sys
import types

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
