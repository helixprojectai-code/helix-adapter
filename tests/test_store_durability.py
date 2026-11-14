# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""The ledger's durability mode, asserted rather than assumed.

Measured on core with ftrace recording block requests around a single tool call
(`block_rq_issue` bracketed by markers written into the kernel trace stream):

* shipped store (SQLite default ``synchronous`` for WAL) — 2 commits, 6 flush requests, so the
  seal waits for the media before it returns;
* ``PRAGMA synchronous=NORMAL`` — zero requests reach the block layer inside the window;
* ``PRAGMA synchronous=OFF`` — zero requests, same as NORMAL;
* plain ``write()+fsync()`` — flushes appear, so the instrument does see barriers.

The point of these tests is narrower than that probe: the store's safety must not depend on a
SQLite default that every WAL tuning guide tells operators to change. ``synchronous=NORMAL``
is the standard advice for WAL throughput and it removes the barrier entirely — quietly. Pin
the mode we measured and fail here if it moves.
"""

from helix_adapter.store import SQLiteReceiptStore


def test_the_ledger_connection_asks_for_full_sync(tmp_path):
    """FULL(2) is the mode that was measured to flush; NORMAL(1) and OFF(0) do not flush.

    PRAGMA state is per connection, so this asks the store's own connection. A fresh
    ``sqlite3.connect()`` would report the process default and tell us nothing about the
    connection the ledger actually writes on.
    """
    store = SQLiteReceiptStore(str(tmp_path / "durability.db"))
    with store._conn() as conn:
        assert conn.execute("PRAGMA synchronous").fetchone()[0] == 2, (
            "the ledger connection is not in synchronous=FULL; on WAL this is the difference "
            "between a seal that reaches the media and one that only reaches the page cache"
        )


def test_the_ledger_runs_in_wal_mode(tmp_path):
    """Asserted alongside: WAL is why the synchronous setting is load-bearing here."""
    store = SQLiteReceiptStore(str(tmp_path / "wal.db"))
    with store._conn() as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"


def test_the_busy_timeout_survives_on_every_connection(tmp_path):
    """The timeout is set per connection too; a reconnect must not drop it back to zero."""
    store = SQLiteReceiptStore(str(tmp_path / "busy.db"))
    for _ in range(2):
        with store._conn() as conn:
            assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
