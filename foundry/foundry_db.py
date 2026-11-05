# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""Shared SQLite key store — no FastAPI dependency.

API keys are never stored in plaintext. The `key` column holds a SHA-256
hash of the presented key; the plaintext is shown to the operator exactly
once at creation time and cannot be recovered afterward.
"""

import hashlib
import os
import sqlite3
from pathlib import Path

DB_PATH = Path(os.environ.get("FOUNDRY_KEYS_DB") or (Path.home() / ".helix" / "foundry_keys.db"))
"""Where the key store lives. `FOUNDRY_KEYS_DB` wins; otherwise `~/.helix/foundry_keys.db`.

BEFORE 2026-11-05 the fallback was `~/helix/keys/foundry_keys.db`, and that was the worst kind of
default: **it did not fail, it invented a store.** Nothing in the deployment creates `~/helix/keys`,
so a bare-metal run with the variable unset opened — and created — an empty database in a home
directory. Every key already issued would then read as invalid, and the operator would mint fresh ones
against a file nothing else was using. The evidence was still on the box: two stale stores carrying one
key each, dated 2026-06-30 and 2026-07-15, both mode 0644, one on this machine and one beside the live
store on core. Both are parked now (see `foundry/TODO_SECRET_MANAGEMENT.md`).

The default now lands where the deployment does — `/root/.helix/foundry_keys.db` in the container is
the same relative path under the foundry user's home — so a bare-metal run and a container run cannot
silently diverge.
"""


def hash_key(raw_key: str) -> str:
    """Hash a presented API key for storage/lookup.

    Keys are 128-bit random tokens (see foundry_keygen), so a single
    SHA-256 pass provides ample preimage resistance without a slow KDF.
    """
    return hashlib.sha256(raw_key.encode()).hexdigest()


def get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS api_keys (
            key        TEXT PRIMARY KEY,
            node_id    TEXT NOT NULL,
            created    TEXT NOT NULL,
            last_used  TEXT,
            revoked    INTEGER NOT NULL DEFAULT 0,
            note       TEXT
        )
    """)
    conn.commit()
    return conn
