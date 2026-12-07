# helix-adapter 2.0.3 — the receipts cover a second wire dialect, and the guard stops trusting a list

**Scope: one capability, one defect, one behaviour change, and three documents corrected.** The behaviour
change is the guard, and it is called out first because a reader upgrading can meet it.

## Changed — a recursive scan must start inside the sandbox (F31)

`_refuse_credential_scan()` refused a recursive `grep` rooted at `$HOME`, `/`, `/home` or `~`, by comparing
the root token against a hand-listed set. One directory in was unchallenged:

| command | before | now |
|---|---|---|
| `grep -rl PRIVATE /etc` | ran | refused |
| `grep -rl PRIVATE /var` | ran | refused |
| `grep -rl PRIVATE /` | refused | refused |
| `grep -rn hello sub` | allowed | allowed |
| `grep -m1 root /etc/passwd` | allowed | allowed (non-recursive: one file is a read, not a scan) |

The set was right about the shape of the danger and wrong about its extent — `/etc/ssh` holds host private
keys. A list of dangerous roots is always one entry short; the invariant that holds is that recursion must
start inside the box the plane may read. The hand-listed set is kept because it also catches the
non-absolute spellings (`~`, `~/`) an absolute-path test cannot see.

**This is a behaviour change for anything that ran a recursive scan against an absolute path outside its
sandbox.** It was intended to be refused all along; say so rather than let it be discovered as a regression.

**Where this fix actually reaches you — read this before upgrading for it.** The guard lives in
`integrations/goose_mcp.py`, which is **not part of the installable wheel**: it is a deployment adapter for a
read-only MCP runner, not library surface, and a `pip install` has never included it. Deployments run it from a
checkout — that is how the estate's own node runs it — and they pick the fix up by deploying the repository,
not by upgrading the package. As of this release the **source distribution** also carries `integrations/`,
because the sdist already carried the tests that import it and an sdist holding unrunnable tests is the same
defect in a different place. If you install the wheel only, this change does not touch you at all.

## Added — the proxy seals the second wire dialect

The inference proxy's sealed path keyed on `/v1/chat/completions` and its parsers read
`choices[].message.content`. A request on the Anthropic dialect (`/v1/messages`, which is what dsh posts)
therefore fell through to the relay-only branch: **passed through and sealed nothing.** The client saw a
normal reply and the ledger had no row for it — the quiet failure, not a refusal.

- `SEALED_PATHS` now names both dialects, and a path missing from it is documented as *relayed unsealed*,
  because that is how this was found.
- The stream assembler reads `content_block_delta` / `content_block_start` / `input_json_delta` events;
  text deltas append, `tool_use` blocks become recorded calls, `input_json_delta` accumulates arguments, and
  the plumbing events (`message_start`, `message_delta`, `message_stop`, `content_block_stop`, `ping`) are
  ignored as carrying usage only.
- Non-streaming Anthropic replies are read from `content` blocks: text joined, `tool_use` recorded.
- The OpenAI path is untouched, with a control test that proves it.

Proven in production, not only in tests: with the proxy placed in a live dsh lane, a tool-using turn sealed
`tool_calls: ['write', 'read']` where the old code sealed nothing at all.

## Fixed — a continuation turn kept losing the instruction

`_user_message()` returned the first user-role message it met scanning backwards. dsh sends tool RESULTS as
`role: "user"` messages carrying no text, so on a continuation turn that first match flattened to `""` and the
receipt recorded an empty `user_message` — a row that no longer said what was asked. It now skips text-less
user turns and returns the most recent one that carries text.

A second case is **pinned rather than changed**: a tool-using turn has an empty `assistant_response` beside a
populated `tool_calls`. That is correct — the model said nothing — and the test exists so it cannot later be
"fixed" into inventing a summary of what the model did not say.

## Added — the sampling temperature is named once

The adapter's default temperature was a bare `0.7` in three places (the `chat()` default, the `helix-chat`
model call, the setup wizard's probe). Now `DEFAULT_TEMPERATURE`, exported by the package and imported by the
other two, so a run can state the number it used and two arms of a comparison cannot silently diverge on a
second literal. Value unchanged.

## Corrected — three documents that asserted what the index serves

- **README:** the version note claimed "describes 2.0.1, which lands 2026-12-04 UTC" and the install block
  said "1.7.5 until 2026-12-04 UTC, 2.0.1 after". Literals removed; the reader is pointed at
  `pip index versions`. A written version number is a claim with a short half-life.
- **ARCHITECTURE:** "through v2.0.1" → "through the 2.0 line".
- **THEORY:** "492 passing tests at v2.0.1" → 529 at v2.0.2, counted 2026-12-07, with the earlier figures
  kept as history and the new one dated.

## Still known and NOT fixed

- **F03** — a Cedar evaluation error does not by itself force a deny (`policy.py` takes `result.allowed` and
  only appends `result.errors`). **Latent and unproven**: the audit's named reproducer, `{"path": 123}`,
  denies correctly, because the rules that error there are the permit rules.
- **F17** — private argument values are persisted in refusal reasons, contradicting `strand.py`.
- **F29** — concurrent writers can lose a receipt; reported externally, not reproduced here.
- **F30** — a chain cannot witness its own truncation: delete the newest ledger row and `verify_chain`,
  `verify_merkle` and `health.check_ledger` all still pass.
- **A proxy-run receipt records `temperature: None`** — the proxy never passes it into the record, so traffic
  sealed this way loses the sampling value that `chat()` keeps. Found while running the 2.0.2 release, not
  yet fixed.

## Verification

Built and probed before the tag: full suite **529 passed**; ruff and black clean over
`src/ tests/ foundry/ widget/` (the Lint job's own paths); wheel inspected for the four policy files and the
version string; installed into a throwaway venv and exercised there — the scheme tests, a real TLS handshake
against a self-signed local provider with the `Authorization` header forwarded and a receipt sealed, and a live
single-turn call through the estate gate. The digest of the artefact published on PyPI is recorded in the ops
record, not in this file, because a rebuild of the same source hashes differently.
