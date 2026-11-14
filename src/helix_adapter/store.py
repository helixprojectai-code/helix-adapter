# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""Receipt stores for HelixSession persistence.

Verification (via verify_receipt) is automatically invoked:
- On every save() (disk-writes for SQLite, in-memory too)
- On get_session() loads (once per process lifetime per session, then trusted in memory)
- On export_session() (for network JSON/JSONL exports)

This turns the Tamper-Evident Custody Layer into an active, automated daemon.
At-rest tampering (direct DB edits) is detected on first load after process start.
"""

from __future__ import annotations

import json
import os
import random
import sqlite3
import threading
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import List

from .receipt import verify_receipt

#: How many times to retry the WAL switch when another process holds the file's lock while
#: we open it. ``PRAGMA journal_mode`` can report SQLITE_BUSY without consulting the busy
#: handler, so the configured timeout does not save us here.
WAL_ATTEMPTS = 40


class LedgerConflict(Exception):
    """Another writer took this ledger position first.

    Raised by a store that can detect it (SQLite, via the unique sequence index) so the
    journal can re-read the ledger and seal into the next position instead of forking the
    chain. In-process locks cannot see another process; the database can.
    """


class ReceiptStore(ABC):
    @abstractmethod
    def save(self, receipt: dict) -> None: ...

    @abstractmethod
    def get_session(self, session_id: str) -> List[dict]: ...

    @abstractmethod
    def list_sessions(self) -> List[str]: ...

    @abstractmethod
    def delete_session(self, session_id: str) -> None: ...

    def export_session(self, session_id: str, fmt: str = "jsonl") -> str:
        receipts = self.get_session(session_id)
        # Automatically verify on export (network JSON-exports) to enforce active tamper-evidence
        for r in receipts:
            if not verify_receipt(r):
                exchange_id = r.get("exchange_id")
                raise ValueError(
                    f"Tamper-evident verification failed during export for receipt {exchange_id}"
                )
        if fmt == "json":
            return json.dumps(receipts, indent=2, default=str)
        return "\n".join(json.dumps(r, default=str) for r in receipts)


class InMemoryReceiptStore(ReceiptStore):
    def __init__(self):
        self._data: dict[str, list[dict]] = {}
        self._verified: set[str] = set()

    def save(self, receipt: dict) -> None:
        if not verify_receipt(receipt):
            exchange_id = receipt.get("exchange_id")
            raise ValueError(f"Tamper-evident verification failed for receipt {exchange_id}")
        sid = receipt["session_id"]
        self._data.setdefault(sid, []).append(receipt)
        # Since this save was verified, mark the session as verified for this process
        self._verified.add(sid)

    def all_receipts(self) -> List[dict]:
        """Every receipt in the store, oldest first — for replay and health checks."""
        return [r for receipts in self._data.values() for r in receipts]

    def get_session(self, session_id: str) -> List[dict]:
        if session_id not in self._verified:
            receipts = self._data.get(session_id, [])
            for r in receipts:
                if not verify_receipt(r):
                    exchange_id = r.get("exchange_id")
                    raise ValueError(
                        f"Tamper-evident verification failed for receipt {exchange_id} on load"
                    )
            self._verified.add(session_id)
        return list(self._data.get(session_id, []))

    def receipts_since(self, session_id: str, after_seq: int) -> List[dict]:
        return [
            r
            for r in self._data.get(session_id, [])
            if r.get("seq") is not None and r["seq"] > after_seq
        ]

    def list_sessions(self) -> List[str]:
        return list(self._data.keys())

    def delete_session(self, session_id: str) -> None:
        self._data.pop(session_id, None)
        self._verified.discard(session_id)


class SQLiteReceiptStore(ReceiptStore):
    def __init__(self, path: str | Path = "~/.helix/sessions.db"):
        self._path = Path(path).expanduser()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()
        self._verified: set[str] = set()
        self._cache: dict[str, list[dict]] = {}  # verified in-memory copy after first load+verify

    def _conn(self) -> sqlite3.Connection:
        # timeout= is the busy timeout: with WAL, concurrent writers from separate
        # threads/processes would otherwise raise "database is locked" immediately
        # instead of waiting for the write lock to clear.
        conn = sqlite3.connect(self._path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=5000")
        # Set the timeout *before* anything that takes a lock, then switch to WAL with
        # retries: journal_mode is not covered by the busy handler — it can return
        # SQLITE_BUSY immediately — so several processes opening a fresh ledger at once
        # kill each other at startup even with a five-second timeout configured.
        for attempt in range(WAL_ATTEMPTS):
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                break
            except sqlite3.OperationalError as exc:
                if "locked" not in str(exc) and "busy" not in str(exc):
                    raise
                if attempt == WAL_ATTEMPTS - 1:
                    raise
                time.sleep(random.uniform(0.002, 0.01) * (attempt + 1))
        # Explicit, not inherited. In WAL mode NORMAL(1) and OFF(0) are the values every
        # throughput guide recommends, and measured on the block layer with ftrace they put
        # *nothing* on the device before the seal returns: the row is committed to the page
        # cache, not to the media. FULL(2) is what was measured to issue and wait for the
        # flush. A ledger whose durability depends on a compiled-in default is one pragma
        # away from being a log of intentions.
        conn.execute("PRAGMA synchronous=FULL")
        return conn

    def _init_db(self) -> None:
        # DDL races with another process initialising the same fresh ledger ("database is
        # locked" on CREATE TABLE / CREATE INDEX). Retry the whole setup rather than dying
        # at startup: a process that cannot open the ledger seals nothing at all.
        for attempt in range(WAL_ATTEMPTS):
            try:
                return self._init_db_once()
            except sqlite3.OperationalError as exc:
                if ("locked" not in str(exc) and "busy" not in str(exc)) or attempt == (
                    WAL_ATTEMPTS - 1
                ):
                    raise
                time.sleep(random.uniform(0.002, 0.01) * (attempt + 1))

    def _init_db_once(self) -> None:
        with self._conn() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS receipts (
                    exchange_id   TEXT PRIMARY KEY,
                    session_id    TEXT NOT NULL,
                    turn          INTEGER NOT NULL,
                    seq           INTEGER,
                    timestamp     TEXT NOT NULL,
                    drift_score   REAL,
                    drift_tier    TEXT,
                    hash          TEXT NOT NULL,
                    chain_hash    TEXT NOT NULL,
                    payload       TEXT NOT NULL
                )
            """)
            # A store created before typed leaves has no seq column. Add it in place
            # rather than refusing to open: existing receipts keep replaying (their seq
            # stays NULL and orders by turn), new ones get a real position.
            columns = {row[1] for row in conn.execute("PRAGMA table_info(receipts)")}
            if "seq" not in columns:
                conn.execute("ALTER TABLE receipts ADD COLUMN seq INTEGER")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_session ON receipts(session_id, turn)")
            # The sequence number is the ledger's serialisation point. Threads are covered by
            # the adapter's lock; separate processes are not, and goose spawns a process per
            # session. A partial index (older rows have no seq) makes the database the
            # arbiter: two processes that both computed position N cannot both store it, and
            # the loser re-reads the ledger and takes N+1 rather than forking the chain.
            try:
                conn.execute(
                    "CREATE UNIQUE INDEX IF NOT EXISTS idx_session_seq "
                    "ON receipts(session_id, seq) WHERE seq IS NOT NULL"
                )
            except sqlite3.IntegrityError as exc:  # pragma: no cover - corrupt store
                raise RuntimeError(
                    "this ledger already contains duplicate sequence numbers for a session "
                    f"({exc}). It is forked, not merely damaged: replay it with "
                    "`python -m helix_adapter.health --db PATH` before writing to it again."
                ) from exc

    def save(self, receipt: dict) -> None:
        if not verify_receipt(receipt):
            exchange_id = receipt.get("exchange_id")
            raise ValueError(f"Tamper-evident verification failed for receipt {exchange_id}")
        with self._conn() as conn:
            try:
                # DO NOTHING, not DO UPDATE: a re-save of the *same* receipt is idempotent, but
                # a different receipt must never be able to take over this row. DO UPDATE moved
                # the row to the incoming seq and rewrote its payload, which is how a second
                # action's intent quietly replaced the first's while both processes saw success.
                # A clash on position still raises LedgerConflict, so the journal retries at the
                # next free position instead of overwriting.
                conn.execute(
                    """INSERT INTO receipts
                       (exchange_id, session_id, turn, seq, timestamp, drift_score,
                        drift_tier, hash, chain_hash, payload)
                       VALUES (?,?,?,?,?,?,?,?,?,?)
                       ON CONFLICT(exchange_id) DO NOTHING""",
                    (
                        receipt["exchange_id"],
                        receipt["session_id"],
                        receipt["turn"],
                        receipt.get("seq"),
                        receipt["timestamp"],
                        receipt.get("drift_score"),
                        receipt.get("drift_tier"),
                        receipt["hash"],
                        receipt["chain_hash"],
                        json.dumps(receipt, default=str),
                    ),
                )
            except sqlite3.IntegrityError as exc:
                if "idx_session_seq" in str(exc) or "receipts.session_id, receipts.seq" in str(exc):
                    raise LedgerConflict(
                        f"sequence {receipt.get('seq')} for session {receipt['session_id']!r} "
                        "was taken by another writer; re-read the ledger and retry"
                    ) from exc
                raise
        # Update in-memory cache if this session was already verified in this process
        sid = receipt["session_id"]
        if sid in self._verified:
            self._cache.setdefault(sid, []).append(receipt)

    def all_receipts(self) -> List[dict]:
        """Every receipt in the store, oldest first — for replay and health checks.

        Ordered by timestamp then turn: action receipts carry their own microsecond
        timestamp, so this stays insertion-accurate across sessions without relying on
        any single session's turn counter.
        """
        with self._conn() as conn:
            rows = conn.execute(
                """SELECT payload FROM receipts
                   ORDER BY session_id ASC, COALESCE(seq, 0) ASC, timestamp ASC, rowid ASC"""
            ).fetchall()
        return [json.loads(r["payload"]) for r in rows]

    def get_session(self, session_id: str) -> List[dict]:
        if session_id in self._verified:
            return list(self._cache.get(session_id, []))

        # First load in this process: verify at-rest data
        with self._conn() as conn:
            rows = conn.execute(
                """SELECT payload FROM receipts WHERE session_id=?
                   ORDER BY COALESCE(seq, 0) ASC, turn ASC""",
                (session_id,),
            ).fetchall()
        receipts = [json.loads(r["payload"]) for r in rows]

        for r in receipts:
            if not verify_receipt(r):
                exchange_id = r.get("exchange_id")
                raise ValueError(
                    f"Tamper-evident verification failed for receipt {exchange_id} "
                    "on load (at-rest tampering detected?)"
                )

        self._verified.add(session_id)
        self._cache[session_id] = receipts
        return list(receipts)

    def fresh_session(self, session_id: str) -> List[dict]:
        """Read this session from disk, bypassing the per-process cache.

        The cache only ever grows with rows *this* process wrote, so a second writer's rows
        are invisible to it — and a journal that re-read a stale cache after losing a
        position race would compute the same taken position forever. Anything recovering from
        contention must read the ledger, not its memory of the ledger.
        """
        with self._conn() as conn:
            rows = conn.execute(
                """SELECT payload FROM receipts WHERE session_id=?
                   ORDER BY COALESCE(seq, 0) ASC, turn ASC""",
                (session_id,),
            ).fetchall()
        receipts = [json.loads(r["payload"]) for r in rows]
        for r in receipts:
            if not verify_receipt(r):
                exchange_id = r.get("exchange_id")
                raise ValueError(
                    f"Tamper-evident verification failed for receipt {exchange_id} on re-read"
                )
        self._verified.add(session_id)
        self._cache[session_id] = receipts
        return list(receipts)

    def receipts_since(self, session_id: str, after_seq: int) -> List[dict]:
        """Rows this session gained past ``after_seq``, oldest first.

        The cheap half of ``fresh_session``: recovering from a lost position race only needs
        the rows another writer added, and re-reading (and re-verifying) the whole session on
        every conflict turns contention into a stampede.
        """
        with self._conn() as conn:
            rows = conn.execute(
                """SELECT payload FROM receipts
                   WHERE session_id=? AND seq IS NOT NULL AND seq > ?
                   ORDER BY seq ASC""",
                (session_id, after_seq),
            ).fetchall()
        return [json.loads(r["payload"]) for r in rows]

    def list_sessions(self) -> List[str]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT session_id FROM receipts GROUP BY session_id ORDER BY MIN(timestamp) DESC"
            ).fetchall()
        return [r["session_id"] for r in rows]

    def delete_session(self, session_id: str) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM receipts WHERE session_id=?", (session_id,))
        self._verified.discard(session_id)
        self._cache.pop(session_id, None)


class JsonlReceiptStore(ReceiptStore):
    """A ledger that is one append-only JSONL file — the format the trial lane already serves.

    The lane's visitor-facing ledger is `widget/receipts.jsonl`, and an armed gate is not allowed to
    run without something durable behind it (see `HelixAdapter.__init__`). Rather than stand up a
    second ledger in SQLite and have two answers to "what happened", this store writes to the file
    the page reads.

    Deletion is refused: a receipt that can be removed is not a receipt. The SQLite store offers
    `delete_session` for working sessions; here it raises, because this file is a record.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _rows(self) -> List[dict]:
        if not self.path.exists():
            return []
        rows = []
        with self.path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue  # a torn tail from a crash mid-write is skipped, not fatal
        return rows

    def save(self, receipt: dict) -> None:
        with self._lock:
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(receipt, sort_keys=True, default=str) + "\n")
                handle.flush()
                os.fsync(handle.fileno())

    def all_receipts(self) -> List[dict]:
        return self._rows()

    def get_session(self, session_id: str) -> List[dict]:
        return [row for row in self._rows() if row.get("session_id") == session_id]

    def list_sessions(self) -> List[str]:
        seen = []
        for row in self._rows():
            sid = row.get("session_id")
            if sid and sid not in seen:
                seen.append(sid)
        return seen

    def delete_session(self, session_id: str) -> None:
        raise LedgerConflict(
            "JsonlReceiptStore is an append-only record; deleting a session would erase the "
            "evidence the store exists to keep."
        )
