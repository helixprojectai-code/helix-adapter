"""The auth path must audit every attempt and must never log key material.

WHY THIS FILE EXISTS

`foundry/foundry_auth.py` used to call `logging.basicConfig(level=DEBUG)` at import — forcing DEBUG
on the root logger of whatever process imported it — and then wrote two things to that stream:

    logger.debug(f"Presented key: {api_key[:8]}...")
    logger.debug(f"Hash: {key_hash[:16]}...")

and, when the presented key did not match, every hash and node_id in the store.

Eight characters of a 128-bit token is a third of the entropy in a log file, and the enumeration
turns a log into a shopping list. The ship gate in `foundry/TODO_SECRET_MANAGEMENT.md` asks for the
opposite: one audit line per attempt carrying the verdict, the node, a hash prefix and nothing else.

The second half of this file is the permissions half. The store was 0600 on the estate, but SQLite
in WAL mode also writes `<db>-wal` and `<db>-shm` beside it, and those were created with the process
umask — 0644 on a stock box — carrying the same pages as the database. A 32,768-byte `-shm` at 0644
was sitting beside a 0600 store on core when this was written: the fix had been applied to the file
someone remembered, not the files SQLite made for it.
"""

import importlib
import logging
import os
import stat
import subprocess
import sys

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
# foundry/ is clone-to-run application code and is not part of the distribution.
pytest.importorskip(
    "foundry.foundry_db",
    reason="foundry/ is clone-to-run application code, not part of the distribution",
)

from fastapi import Depends, FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

KEY = "hx-0123456789abcdef0123456789abcdef"


@pytest.fixture
def store(tmp_path, monkeypatch):
    """A throwaway store, with the db modules reloaded so DB_PATH points at it."""
    db = tmp_path / "keys" / "foundry_keys.db"
    monkeypatch.setenv("FOUNDRY_KEYS_DB", str(db))
    monkeypatch.delenv("FOUNDRY_AUDIT_LOG", raising=False)

    import foundry.foundry_auth as auth
    import foundry.foundry_db as fdb

    importlib.reload(fdb)
    auth = importlib.reload(auth)

    app = FastAPI()

    @app.get("/whoami")
    def whoami(key: dict = Depends(auth.require_key)):
        return key

    with TestClient(app) as client:
        yield {"db": db, "fdb": fdb, "auth": auth, "client": client}


def _add_key(fdb, raw_key=KEY, node="hermes", revoked=0):
    conn = fdb.get_conn()
    conn.execute(
        "INSERT INTO api_keys (key, node_id, created, last_used, revoked, note) "
        "VALUES (?, ?, '2026-11-09T00:00:00+00:00', NULL, ?, '')",
        (fdb.hash_key(raw_key), node, revoked),
    )
    conn.commit()
    conn.close()


# --- no key material in logs ---------------------------------------------------------------


def test_presented_key_never_reaches_the_log(store, caplog):
    """A valid request must not put the key, or a prefix of it, in any log record."""
    _add_key(store["fdb"])
    caplog.set_level(logging.DEBUG)

    r = store["client"].get("/whoami", headers={"X-API-Key": KEY})
    assert r.status_code == 200

    blob = "\n".join(rec.getMessage() for rec in caplog.records)
    assert KEY not in blob, "the presented key appeared in a log record"
    assert KEY[:8] not in blob, "an 8-character prefix of the key appeared in a log record"
    assert "Presented key" not in blob


def test_miss_does_not_enumerate_the_store(store, caplog):
    """A wrong key must not cause every stored hash and node_id to be logged."""
    _add_key(store["fdb"], raw_key=KEY, node="hermes")
    _add_key(store["fdb"], raw_key="hx-deadbeefdeadbeefdeadbeefdeadbeef", node="other-node")
    caplog.set_level(logging.DEBUG)

    r = store["client"].get("/whoami", headers={"X-API-Key": "hx-nope"})
    assert r.status_code == 401

    blob = "\n".join(rec.getMessage() for rec in caplog.records)
    stored = store["fdb"].hash_key(KEY)
    assert stored[:16] not in blob, "a stored key hash was logged on a failed attempt"
    assert "other-node" not in blob, "another node's id was logged on a failed attempt"


def test_import_does_not_configure_the_root_logger():
    """Importing the auth module must not change the application's logging configuration.

    Checked in a fresh interpreter on purpose: inside pytest the root logger already has handlers,
    so `basicConfig()` is a no-op there and an in-process assertion is blind to it — this test
    passed against the reintroduced bug until it was moved out of process.
    """
    script = (
        "import logging, sys\n"
        "root = logging.getLogger()\n"
        "before = (root.level, len(root.handlers))\n"
        "import foundry.foundry_auth\n"
        "after = (root.level, len(root.handlers))\n"
        "print(before, after, file=sys.stderr)\n"
        "sys.exit(0 if before == after and root.level != logging.DEBUG else 1)\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        cwd=os.getcwd(),
        env={**os.environ, "PYTHONPATH": os.getcwd()},
    )
    assert proc.returncode == 0, (
        "importing foundry_auth changed the root logger; a library must not own the "
        f"application's logging configuration — that is how DEBUG key material reached a log. "
        f"{proc.stderr.strip()}"
    )


# --- the audit line ------------------------------------------------------------------------


def test_allow_is_audited_with_a_hash_prefix_and_no_key(store, caplog):
    _add_key(store["fdb"])
    caplog.set_level(logging.INFO)

    assert store["client"].get("/whoami", headers={"X-API-Key": KEY}).status_code == 200

    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("foundry_auth ")]
    assert len(lines) == 1, f"expected exactly one audit line, got {lines}"
    line = lines[0]
    assert "verdict=allow" in line
    assert "node=hermes" in line
    assert f"key={store['fdb'].hash_key(KEY)[:12]}" in line
    assert KEY not in line
    assert "ts=" in line and "client=" in line


@pytest.mark.parametrize(
    "headers,reason,status",
    [
        ({}, "missing_key", 401),
        ({"X-API-Key": "hx-wrong"}, "unknown_key", 401),
    ],
)
def test_denials_are_audited_with_a_reason(store, caplog, headers, reason, status):
    _add_key(store["fdb"])
    caplog.set_level(logging.INFO)

    assert store["client"].get("/whoami", headers=headers).status_code == status

    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("foundry_auth ")]
    assert len(lines) == 1, lines
    assert "verdict=deny" in lines[0]
    assert f"reason={reason}" in lines[0]


def test_revoked_key_is_audited_as_a_denial_with_its_node(store, caplog):
    _add_key(store["fdb"], revoked=1)
    caplog.set_level(logging.INFO)

    assert store["client"].get("/whoami", headers={"X-API-Key": KEY}).status_code == 403

    line = [r.getMessage() for r in caplog.records if r.getMessage().startswith("foundry_auth ")][0]
    assert "verdict=deny" in line and "reason=revoked" in line and "node=hermes" in line


def test_bearer_header_is_audited_too(store, caplog):
    _add_key(store["fdb"])
    caplog.set_level(logging.INFO)

    r = store["client"].get("/whoami", headers={"Authorization": f"Bearer {KEY}"})
    assert r.status_code == 200
    line = [
        rec.getMessage() for rec in caplog.records if rec.getMessage().startswith("foundry_auth ")
    ][0]
    assert "verdict=allow" in line and KEY not in line


def test_audit_sink_is_written_and_owner_only(store, monkeypatch, tmp_path):
    sink = tmp_path / "audit.log"
    monkeypatch.setenv("FOUNDRY_AUDIT_LOG", str(sink))
    _add_key(store["fdb"])

    assert store["client"].get("/whoami", headers={"X-API-Key": KEY}).status_code == 200

    assert sink.exists(), "FOUNDRY_AUDIT_LOG was set but no audit file was written"
    text = sink.read_text()
    assert text.count("foundry_auth ") == 1 and "verdict=allow" in text
    assert KEY not in text
    assert stat.S_IMODE(os.stat(sink).st_mode) == 0o600, "the audit sink is not owner-only"


# --- permissions at rest -------------------------------------------------------------------


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes only")
def test_store_directory_and_file_are_owner_only(store):
    conn = store["fdb"].get_conn()
    conn.execute("SELECT 1")
    conn.commit()
    conn.close()

    db = store["db"]
    assert stat.S_IMODE(os.stat(db).st_mode) == 0o600, "the key store is not 0600"
    assert stat.S_IMODE(os.stat(db.parent).st_mode) == 0o700, "the key store directory is not 0700"


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes only")
def test_sqlite_sidecars_are_owner_only(store):
    """-wal and -shm carry the same pages as the database, so they need the same mode.

    The sidecars live only while a connection is open — SQLite checkpoints and removes them on the
    last close — so the mode has to be observed with the connection still in hand.
    """
    conn = store["fdb"].get_conn()
    try:
        conn.execute(
            "INSERT INTO api_keys (key, node_id, created, last_used, revoked, note) "
            "VALUES (?, 'hermes', '2026-11-09T00:00:00+00:00', NULL, 0, '')",
            (store["fdb"].hash_key(KEY),),
        )
        conn.commit()

        db = store["db"]
        present = [p for p in (db.with_name(db.name + s) for s in ("-wal", "-shm")) if p.exists()]
        assert (
            present
        ), "expected SQLite to have created a WAL sidecar while the connection was open"
        for path in present:
            assert stat.S_IMODE(os.stat(path).st_mode) == 0o600, f"{path.name} is not 0600"
    finally:
        conn.close()


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes only")
def test_secure_store_files_repairs_a_loose_archive_copy(store, tmp_path):
    """A copied store keeps whatever mode it had; the helper must tighten it again."""
    _add_key(store["fdb"])
    copy_path = tmp_path / "archive" / "foundry_keys.db"
    copy_path.parent.mkdir()
    copy_path.write_bytes(store["db"].read_bytes())
    os.chmod(copy_path, 0o644)

    # point the module at the copy and repair
    fdb = store["fdb"]
    original = fdb.DB_PATH
    try:
        fdb.DB_PATH = copy_path
        fdb.secure_store_files()
    finally:
        fdb.DB_PATH = original

    assert stat.S_IMODE(os.stat(copy_path).st_mode) == 0o600
