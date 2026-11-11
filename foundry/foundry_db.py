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
directory. Every key already issued would then read as invalid, and the operator would mint
fresh ones against a file nothing else was using. The evidence was still on the box: two stale
stores carrying one key each, dated 2026-06-30 and 2026-07-15, both mode 0644, one on this
machine and one beside the live store on core. Both are parked now (see
`foundry/TODO_SECRET_MANAGEMENT.md`).

The default now lands where the deployment does — `/root/.helix/foundry_keys.db` in the container
is the same relative path under the foundry user's home — so a bare-metal run and a container run
cannot silently diverge.
"""


def hash_key(raw_key: str) -> str:
    """Hash a presented API key for storage/lookup.

    Keys are 128-bit random tokens (see foundry_keygen), so a single
    SHA-256 pass provides ample preimage resistance without a slow KDF.
    """
    return hashlib.sha256(raw_key.encode()).hexdigest()


def _secure_mode(path: Path, mode: int) -> None:
    """Best-effort chmod: a no-op where POSIX modes do not apply, never an error."""
    try:
        os.chmod(path, mode)
    except (OSError, NotImplementedError):  # pragma: no cover - platform dependent
        pass


def secure_store_files() -> None:
    """Tighten the key store and its SQLite sidecars to owner-only.

    WHY THIS EXISTS (2026-11-09): the store itself was 0600 on the estate, but SQLite in WAL mode
    also writes `<db>-wal` and `<db>-shm` beside it, and those were created with the process umask —
    0644 on a stock box. Those files carry the same pages as the database, so for a key store they
    carry the key hashes. The live finding on core was a `foundry_keys.db.broken-shm` at 0644,
    32,768 bytes, sitting beside a 0600 database: the permissions fix had been applied to the file
    someone remembered and not to the files SQLite made for it.

    Call this after copying or archiving a store too — a parked copy keeps whatever mode it had.
    """
    for path in (
        DB_PATH,
        DB_PATH.with_name(DB_PATH.name + "-wal"),
        DB_PATH.with_name(DB_PATH.name + "-shm"),
    ):
        if path.exists():
            _secure_mode(path, 0o600)
    if DB_PATH.parent.exists():
        _secure_mode(DB_PATH.parent, 0o700)


def get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    _secure_mode(DB_PATH.parent, 0o700)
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
    # Touched after the first write, because that is when SQLite creates -wal and -shm.
    secure_store_files()
    return conn
