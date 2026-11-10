# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0

"""API key authentication for Helix Foundry.

Key store: ~/.helix/foundry_keys.db (SQLite, WAL mode) — FOUNDRY_KEYS_DB overrides the location;
           the container uses /root/.helix/foundry_keys.db, the same path under the foundry user's
           home. Keys are stored as SHA-256 hashes, never in the clear.
Audit:     one line per validation attempt — timestamp, verdict, node, hash prefix, client.
           The presented key is never logged, at any level. Set FOUNDRY_AUDIT_LOG to also
           append those lines to a file (created 0600).
Header:    X-API-Key: <key>

Usage:
    from foundry_auth import require_key
    @app.post("/chat")
    async def chat(req: ChatRequest, key: dict = Depends(require_key)):
        ...
"""

import logging
import os
from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request
from fastapi.security import APIKeyHeader

from .foundry_db import get_conn, hash_key

logger = logging.getLogger(__name__)

# Deliberately NO logging.basicConfig() here.
#
# Before 2026-11-09 this module called basicConfig(level=DEBUG) at import, which forced DEBUG on the
# root logger of every process that imported it — and then used that DEBUG stream to print the first
# eight characters of the presented key, plus, on a miss, every hash and node_id in the store. Eight
# characters of a 128-bit token is 32 bits of it in a log file, and a hash enumeration is a gift to
# anyone reading the log to find a key worth attacking.
#
# A library does not own the application's logging configuration, and an auth module never logs key
# material. The audit line below carries the verdict and a hash prefix, which is what an operator
# needs and what a reviewer will accept.

AUDIT_PREFIX_LEN = 12
"""How much of the SHA-256 hash an audit line carries: enough to identify a row, useless to
reconstruct the key."""


def hash_prefix(key_hash: str) -> str:
    return key_hash[:AUDIT_PREFIX_LEN]


def _audit(
    verdict: str,
    node_id: str | None,
    key_hash: str | None,
    request: Request | None,
    reason: str = "",
) -> None:
    """Write one audit line. Contains no key material beyond a hash prefix."""
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    client = "-"
    if request is not None:
        peer = getattr(request, "client", None)
        client = (getattr(peer, "host", None) or "-") if peer is not None else "-"
    parts = [
        f"foundry_auth ts={ts}",
        f"verdict={verdict}",
        f"node={node_id or '-'}",
        f"key={hash_prefix(key_hash) if key_hash else '-'}",
        f"client={client}",
    ]
    if reason:
        parts.append(f"reason={reason}")
    line = " ".join(parts)

    logger.info(line)

    sink = os.environ.get("FOUNDRY_AUDIT_LOG")
    if sink:
        try:
            fd = os.open(sink, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except OSError:  # pragma: no cover - the sink is optional, never fatal
            logger.warning("foundry_auth: audit sink %s is not writable", sink)


_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def require_key(request: Request, x_api_key: str = Depends(_api_key_header)) -> dict:
    api_key = x_api_key

    # If X-API-Key not provided, try Authorization: Bearer header
    if not api_key:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            api_key = auth_header[7:]  # Extract token after "Bearer "

    if not api_key:
        _audit("deny", None, None, request, reason="missing_key")
        raise HTTPException(
            status_code=401,
            detail="X-API-Key header or Authorization: Bearer token required",
        )

    key_hash = hash_key(api_key)
    conn = get_conn()
    try:

        row = conn.execute(
            "SELECT key, node_id, created, last_used, revoked, note FROM api_keys WHERE key = ?",
            (key_hash,),
        ).fetchone()

        if row is None:
            _audit("deny", None, key_hash, request, reason="unknown_key")
            raise HTTPException(status_code=401, detail="Invalid API key")

        if row["revoked"]:
            _audit("deny", row["node_id"], key_hash, request, reason="revoked")
            raise HTTPException(status_code=403, detail="API key revoked")

        conn.execute(
            "UPDATE api_keys SET last_used = ? WHERE key = ?",
            (datetime.now(timezone.utc).isoformat(), key_hash),
        )
        conn.commit()

        _audit("allow", row["node_id"], key_hash, request)

        # Never return the key material (the stored value is only a hash anyway).
        return {
            "node_id": row["node_id"],
            "note": row["note"],
        }
    finally:
        conn.close()
