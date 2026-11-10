# TODO: Foundry Secret Management

**Current State (2026-07-15):**
- API keys stored in SQLite at `/root/.helix/foundry_keys.db`
- Database path set via `FOUNDRY_KEYS_DB` environment variable in Dockerfile
- Database mounted as volume from host: `/mnt/workdisk/foundry:/root/.helix`

**Issues with Current Approach:**
1. API key database is on-disk in plaintext (local SQLite)
2. Mounted volume requires proper file permissions management
3. No encryption of database at rest
4. No audit logging of key access/usage
5. Key rotation requires manual database manipulation

**Recommended Solutions (Priority Order):**

### Short-term (Local/Dev)
- [ ] Wrap `foundry_keys.db` access with proper permissions (mode 0600)
- [ ] Add audit logging to `foundry_auth.py` for key validation attempts
- [ ] Document key generation procedure in runbook

### Medium-term (Infrastructure)
- [ ] Integrate with HashiCorp Vault for secret storage
- [ ] Implement key rotation workflow
- [ ] Add encryption at rest for database

### Long-term (Constitutional)
- [ ] Tie API key lifecycle to node identity (U(B) ∈ SU(8))
- [ ] Implement time-bound key tokens with drift detection
- [ ] Audit trail that feeds into constitutional compliance checks

**References:**
- `foundry_auth.py` — API key validation logic
- `foundry_keygen.py` — Key generation CLI
- `foundry_db.py` — Database path configuration (lines 16-18)
- Docker volume mount: `deploy/core-node/docker-compose.yml`

---

## SHIP GATE — added 2026-11-05

This TODO is **acceptable while Foundry runs on estate hardware it controls**. It is **not**
acceptable the moment Foundry is offered to anyone outside the estate, and it blocks that day
regardless of what else is ready.

**Key-store layout, corrected 2026-11-05.** The store is `~/.helix/foundry_keys.db`, overridden by
`FOUNDRY_KEYS_DB`; the container uses `/root/.helix/foundry_keys.db`, which is the same relative path
under the foundry user's home. `foundry_db.py`'s fallback used to be `~/helix/keys/foundry_keys.db` —
a directory nothing creates, so an unset variable silently opened an **empty** store rather than
failing. Fixed, and `tests/test_key_store_path.py` fails if the legacy path returns.

**Stale stores found on the estate, parked not deleted (both mode 0644, both holding one key):**

| file | where it is now | dated |
|---|---|---|
| `~/helix/keys/foundry_keys.db` | `helixclaw:~/ops/parked/foundry_keys.db.stale-20260715` (0600) | 2026-07-15 |
| `~/helix/keys/foundry_keys.db.broken` | `helixclaw:~/ops/parked/foundry_keys.db.broken-20260630` (0600) | 2026-06-30 |
| `/mnt/workdisk/foundry/foundry_keys.db.broken` | `core:/mnt/workdisk/foundry/parked/foundry_keys.db.broken-20260715` (0600) | 2026-07-15 |

The live store (`/mnt/workdisk/foundry/foundry_keys.db`, 11 keys) is `0600` and was not touched. Keys
are stored as SHA-256 hashes, so a read of a stale store does not yield a usable key — which is why
these are a permissions defect and not a breach.

What "closed" means, minimally — the short-term list, nothing from the Vault column:

1. The key database is `0600` at rest and the volume mount is documented with its owner and mode.
   **DONE 2026-11-09.** Live store `0600`; directory `0700`; archived and parked copies `0600` by
   instruction and by helper (`secure_store_files()`); mount documented below in the runbook §1.
2. `foundry_auth.py` writes an audit line per validation attempt: timestamp, `node_id`, allow/deny,
   and the hash prefix only. **Never the key.**
   **DONE 2026-11-09.** One line per attempt, allow and deny, with `reason=` on denials. The
   `basicConfig(DEBUG)` call and the two DEBUG statements that printed `api_key[:8]` and, on a miss,
   enumerated every hash and node in the store are gone. `tests/test_auth_audit.py` fails if either
   comes back — verified by reintroducing both and watching the tests bite.
3. The keygen/rotation procedure is a runbook section a second person could follow.
   **DONE 2026-11-09.** Runbook §2 below.
4. A key can be revoked without hand-editing SQLite.
   **DONE 2026-11-09.** `--revoke` existed; it is now in the runbook (§2.3) with what to check
   afterwards, so a second person finds it there rather than in `--help`.

The medium- and long-term items (Vault, encryption at rest, identity-bound lifecycle) are real work
and are **not** release blockers. Items 1–4 are the difference between a dev fixture and something a
client's security reviewer will accept.

**Why this section exists:** the file said "TODO" with no statement of what would make it done, which
is how a TODO sits open for four months beside a keygen module and becomes invisible. A ship gate
with a checklist is a record; a TODO is a mood.

---

## RUNBOOK

### §1 Where the store lives, and with what permissions

| context | path | owner | mode |
|---|---|---|---|
| core, host | `/mnt/workdisk/foundry/foundry_keys.db` | `steve:steve` | `0600` |
| core, host directory | `/mnt/workdisk/foundry/` | `steve:steve` | `0700` (was `0755` until 2026-11-09) |
| container `core-node-foundry-1` | `/root/.helix/foundry_keys.db` | root inside, `1000:1000` on the host files | `0600` |
| any node, override | `$FOUNDRY_KEYS_DB` | — | `0600` |

The volume is a bind mount: `/mnt/workdisk/foundry` → `/root/.helix`, read-write. The container runs as
root and the application inside writes as uid 1000, which is `steve` on the host — so a `0700` host
directory still admits the application, and it stops the directory listing that a `0755` allowed.

`foundry_db.py` falls back to `~/.helix/foundry_keys.db` when `FOUNDRY_KEYS_DB` is unset, and never to a
path nothing creates: an unset variable must not open an empty store silently.

**The sidecars matter as much as the database.** SQLite in WAL mode writes
`foundry_keys.db-wal` and `foundry_keys.db-shm` beside the store, and they carry the same pages — for
this store, that means the key hashes. SQLite creates them with the process umask, `0644` on a stock
box, and they vanish when the last connection closes, which is why they escaped the first permissions
pass: on 2026-11-09 core held a 32,768-byte `foundry_keys.db.broken-shm` at `0644` next to a `0600`
database. Both orphans were parked into `parked/` at `0600` and the live store was untouched.
`secure_store_files()` now tightens all three files, and `get_conn()` calls it after the first write —
after, because that is when SQLite creates them.

Check the estate in one line any time:

```sh
find /mnt/workdisk/foundry -maxdepth 2 -name 'foundry_keys*' -perm /077 -ls   # should print nothing
```

### §2 Key lifecycle

Run these from the repo root with the venv active — the module uses relative imports, so the
`-m` form is the one that works:

```sh
cd ~/helix/repos/helix-adapter && source .venv/bin/activate
export FOUNDRY_KEYS_DB=/mnt/workdisk/foundry/foundry_keys.db   # on core; unset means ~/.helix/
```

**2.1 Create a key**

```sh
python -m foundry.foundry_keygen --node <node_id> --note "what this key is for"
```

The key is printed **once** and only its SHA-256 hash is stored. Put it in the client's environment
immediately; if it is lost, revoke and reissue — it cannot be recovered from the store.

**2.2 List keys**

```sh
python -m foundry.foundry_keygen --list
```

Prints the hash prefix, node, status, last use and note. A key that shows `never` under LAST USED and
is not revoked is either unused or never reached the service.

**2.3 Revoke a key**

```sh
python -m foundry.foundry_keygen --revoke hx-<the key>
```

Revocation takes effect on the next request: the row is marked `revoked`, the service answers `403`
and the audit line records `verdict=deny reason=revoked` with that node's id. Confirm with `--list`
(the status column) and with the audit line; do not hand-edit SQLite.

**2.4 Rotate a key**

1. Create the replacement with §2.1, note it as `rotation for <node_id> <date>`.
2. Put the new key into the client and restart it.
3. Confirm one `verdict=allow` audit line for that node with the new hash prefix.
4. Revoke the old key with §2.3 and confirm a `403` on a deliberate request using it.

Steps 1–3 before step 4 is the whole discipline: revoke after the new key is proven, never before.

### §3 Audit lines

One line per validation attempt, on the `foundry.foundry_auth` logger at INFO:

```
foundry_auth ts=2026-11-09T19:31:02+00:00 verdict=allow node=openwebui key=26a8828ee1f5 client=172.18.0.1
foundry_auth ts=2026-11-09T19:31:44+00:00 verdict=deny  node=-        key=4f6e7be44629 client=172.18.0.1 reason=unknown_key
```

`key=` is the first 12 hex characters of the SHA-256 hash: enough to identify the row, useless to
reconstruct the key. Set `FOUNDRY_AUDIT_LOG=/path/to/audit.log` to also append these lines to a file;
the file is created `0600` and a sink that cannot be written logs one warning and never fails a
request.

Four denials are audited: `missing_key` (no header), `unknown_key` (no such hash), `revoked`, and any
future rejection added beside them. **The presented key is never logged at any level** — not in full,
not in prefix. That was the defect this runbook was written alongside; see the comment in
`foundry_auth.py` for why it was worse than it looks.

### §4 What is still open here

- No encryption at rest (Vault, or SQLCipher at minimum) — the store is a permission boundary, not a
  cryptographic one. A root read of the file yields hashes, not keys, which is why the estate treats
  this as acceptable until the gate.
- No expiry or time-bound tokens; a key lives until revoked.
- No per-node rate limiting or anomaly detection on the audit stream.



