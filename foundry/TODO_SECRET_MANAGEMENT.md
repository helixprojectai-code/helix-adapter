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

What "closed" means, minimally — the short-term list, nothing from the Vault column:

1. The key database is `0600` at rest and the volume mount is documented with its owner and mode.
2. `foundry_auth.py` writes an audit line per validation attempt: timestamp, `node_id`, allow/deny,
   and the hash prefix only. **Never the key.**
3. The keygen/rotation procedure is a runbook section a second person could follow.
4. A key can be revoked without hand-editing SQLite — even a documented `foundry_keygen.py` subcommand
   is enough.

The medium- and long-term items (Vault, encryption at rest, identity-bound lifecycle) are real work
and are **not** release blockers. Items 1–4 are the difference between a dev fixture and something a
client's security reviewer will accept.

**Why this section exists:** the file said "TODO" with no statement of what would make it done, which
is how a TODO sits open for four months beside a keygen module and becomes invisible. A ship gate
with a checklist is a record; a TODO is a mood.


