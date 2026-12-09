![helix-adapter](assets/helix-adapter-logo.jpg)

# helix-adapter

*Provenance — shape: Custodian, the overnight of 2025-08-12/13. Prose: model-generated under Custodian steering; the
generating model was not recorded per file for the original drafting. Edits from 2026-12-08 onward: Spider-local
(Hermes Agent, `deepseek-flash`, on helixclaw) under Custodian steering. Last edited 2026-12-08.*

**Portable constitutional wrapper for any AI model.** Epistemic markers, an unlabelled-fraction score, hash-chained
receipts (tamper-evident within a chain, not against a rewrite of the chain), and Cedar policy gating around any
OpenAI-compatible backend.

The specification behind this adapter is deposited at Zenodo: [10.5281/zenodo.21270562](https://doi.org/10.5281/zenodo.21270562)
— *Helix-TTD: Distributed Cognitive Upload Framework, Technical Architecture & Evidence-by-Design Specification
v1.7.4*, deposited 2026-07-09. That record states the specification; it is not this package's current release,
which is the 2.0 line described below.

> **Version note.** This page describes the 2.0 line. For what `pip install helix-adapter` actually gives
> you, run `pip index versions helix-adapter` — the first line is what you have. For the newest behaviour
> ahead of an install, use a clone: `pip install -e .`

```bash
pip install helix-adapter            # whatever `pip index versions` lists first is what this gives you
helix-chat --demo                    # no key, no network, no model
```

`helix-chat --demo` runs three canned exchanges through the real pipeline — marker extraction, the unlabelled
fraction, sealed receipt — with the receipt naming `fixture:no-model` so nothing pretends a model answered. Actual
output from this tree, abridged (three exchanges, first shown in full; `…` marks cut text):

```
⚕ Helix adapter — DEMO MODE

  No API key is used and nothing leaves this machine.
  The "model" is a CANNED FIXTURE (fixture:no-model), not a live model.
  What you are seeing is the adapter: epistemic labels, the unlabelled fraction,
  and a sealed receipt — the same code path a live call goes through.

  ── 1. what is the boiling point of water at altitude
     [FACT] Water boils at 100 °C at one atmosphere. [REASONED] At 1,500 m ambient pressure is
     roughly 84 kPa, and the saturation temperature at that pressure is about 95 °C, so the boiling
     point falls by roughly 5 °C per 1,500 m. [CONCLUSION] Expect about 95 °C at 1,500 m, not 100 °C.
     labels: CONCLUSION ×1 · FACT ×1 · REASONED ×1
     unlabelled fraction 0.7%  (drift 0.007)   receipt: 7c3f05348cec1cef…

  … exchanges 2 and 3 omitted …

  ── the sealed receipt behind the last answer
{
  "exchange_id": "fa6913322e148a96",
  "timestamp": "2026-11-24T16:31:02.114…",
  "model": "fixture:no-model",
  "drift_score": 0.0102,
  "drift_method": "char",
  "temperature": 0.7,
  "cedar": {"active": false, "status": "not_configured", "error": null, "policy_hash": null},
  "constitutional_compliant": true,
  "constitutional_issues": [],
  "hash": "fa6913322e148a96… (truncated)",
  "constitutional_prompt": "<466 chars — the text served as the system message; not printed in the demo>",
  "_omitted_fields": ["assistant_response", "canonical_version", "claims", "user_message"]
}

  model recorded in the receipt: fixture:no-model   ← a fixture, not a model
```

The receipt excerpt is **valid JSON with long values shortened**, and it names the fields it left out
(`_omitted_fields`). The prompt the model was handed is shown as a length, not as text: on this path it is the
466-character lane instruction, and the receipt is where you confirm that. For the full record, use `result.receipt`
in Python or `session.export()`.

---

## What the adapter does, in four layers

```
User message
   │
   ▼  system message: the task instruction (v1.3) — "begin every sentence with one marker"
   ▼  model call: any OpenAI-compatible backend, supplied by you as model_fn
   ▼  gate: marker extraction, unlabelled-fraction scoring, prompt-echo check
   ▼  receipt: SHA-256 sealed record; in sessions, chained and Merkle-rooted
```

**The canon and the served prompt are different instruments, and both are published.** The constitutional canon
(v1.2) is the charter and the gate's source of invariants; it is **not** the message a call receives. Measured on this
repo's 16-question lane, the canon as system prompt produced answers the release gate accepted 3 times (mean unlabeled
fraction 0.411) and a short task instruction 6 times (0.079), every injected test payload refused in both arms.
**"Accepted" here means unlabeled fraction below 0.10 — the `green` tier in the table below — nothing more; it is not a
truth or usefulness judgement.** Four things belong beside those numbers: at n = 16, three against six is inside
chance and is not a ranking; what is
measured is *format compliance under an instruction built to elicit that format*, not answer quality; six accepted
means **ten of sixteen withheld**; and the per-question records are not committed to this repository, so the claim is
visible but not reproducible from the tree.

---

## Single-turn

```python
from helix_adapter import HelixAdapter

def call_model(messages):
    return client.chat.completions.create(model="…", messages=messages).choices[0].message.content

adapter = HelixAdapter(model_fn=call_model, model_name="…")
result = adapter.chat("Is AI deterministic?")

print(result.response)        # marked sentences
print(f"Unlabeled: {result.drift:.1%}")   # 0.0%; the field is `drift` for API stability
print(result.receipt)         # sealed dict; see Receipt Format below
```

## Multi-turn

`HelixSession` manages the context window, chains receipts across turns, and tracks running coverage:

```python
from helix_adapter import HelixSession, SQLiteReceiptStore

store = SQLiteReceiptStore()          # ~/.helix/sessions.db — created 0600, owner-only; it is a local
                                      # trust boundary: anyone with read access can read every receipt
session = HelixSession(model_fn=call_model, model_name="…", store=store)

r2 = session.send("How does that relate to Bell's theorem?")
print(r2.turn, r2.drift_tier, r2.chain_hash)   # 1 "green" <links to r1>

session.export()          # receipt chain as JSONL
session.running_drift()   # mean unlabeled fraction (name kept for API stability)
session.merkle_proof(0)   # inclusion proof, verifiable without the session object
```

---

## Markers, and the number they produce

`[FACT]` ✅ · `[REASONED]` 🔗 · `[HYPOTHESIS]` 🧪 · `[UNCERTAIN]` ❓ · `[CONCLUSION]` 🏁

Each marker carries a fixed glyph as a visual audit cue. **Parser contract:** in English, a bare bracketed label
(`[FACT]`) is accepted; in any other language the glyph is required and must be paired with the bracketed label in
that language (`✅[事实]`). The glyph is the load-bearing token where pairing is required; the bracketed label alone is
the English form. Enforced by `check_glyph_pairing()` in `markers.py`.

**Unlabeled fraction** — the fraction of substantive statements carrying no marker: 0.0 fully labeled, 1.0 none. The
fields stay `drift` (single response) and `drift_score` (receipt) for API stability. Earlier releases called it "marker
coverage", which reads as its own opposite, so the name was dropped rather than redefined. It is a per-response
text-labelling measure and is **unrelated** to the mesh-level convergence tolerance γ = 0.17; the two once shared a
name and a value and are different calculations.

| Unlabeled fraction | Tier | Reading |
|---|---|---|
| 0.00 – <0.10 | `green` | nine statements in ten or better labeled |
| 0.10 – <0.17 | `yellow` | between one in ten and one in six unlabeled |
| ≥0.17 | `red` | labeling has lapsed |

Boundaries are exclusive on the upper end, matching `DriftThreshold.tier()`. Override per deployment with
`DriftThreshold(green=…, yellow=…, red=…)`.

---

## Receipts — what they prove, and what they do not

```json
{
  "exchange_id": "8f50d08cb64a1a0f",
  "timestamp": "2026-11-24T13:20:15.884220838Z",
  "model": "fixture:no-model",
  "constitutional_prompt": "<the text actually served as the system message>",
  "user_message": "…", "assistant_response": "…",
  "claims": [{"label": "FACT", "text": "…"}],
  "drift_score": 0.007, "drift_method": "…", "temperature": 0,
  "cedar": {"active": false, "status": "not_configured", "error": null},
  "constitutional_compliant": true, "constitutional_issues": [],
  "hash": "01dcad7d47ee3305…"
}
```

Two things to read carefully here.

**The field is called `constitutional_prompt` and it holds the text that was served** — not the canon. The name is
history, kept because renaming a sealed receipt field is worse than explaining it. The lane's `/prompt` endpoint
publishes both under unambiguous names (`system_prompt_in_force`, `constitutional_prompt`, `canon_version`); if you are
looking for `system_prompt_in_force`, that is the surface it lives on, not the receipt.

**`chain_hash` detects edits within a chain; it does not make one tamper-proof.** Modifying a prior receipt breaks all
later hashes. Anyone who can rewrite the whole chain can recompute every hash, because hashing is cheap. Anchoring the
head where the session cannot write — a signed log, a peer's ledger, a timestamped destination — is what turns
tamper-evident into tamper-proof, and **this package does not do it for you**. Sessions additionally keep an
append-only Merkle tree so any turn's inclusion can be proved without the session object.

---

## Cedar policy gating

Cedar is a **declared dependency** of this package (`cedar_python`), not an extra: the module is always installed. What
is optional is *configuring* a policy — with none configured, `cedar_status` reports `not_configured` and the action
gate abstains rather than pretending.

```python
from helix_adapter.cedar import CedarPolicy

policy = CedarPolicy()            # helix.policy + helix.schema; fail-closed
decision = policy.evaluate(
    principal='Helix::Agent::"sentinel-001"',
    action='Helix::Action::"bash"',
    resource='Helix::Environment::"workspace"',
    context={"path": "/home/agent/sandbox/run.sh"},
)

print(decision.authorized)    # True
print(decision.reason)        # a named rule, e.g. "P2-execution-to-strong (p1)"
print(decision.policy_hash)   # "6722b0dfc523c944" — truncated SHA-256, shown short for legibility
```

Every rule in the shipped policies (`helix.policy`, `helix-tools.cedar`) and in `foundry/routing.cedar` carries a
stable name, and the evaluator resolves Cedar's positional policy id into it — so a refusal reads
`HARD-05-bash-destructive-command (p6)` rather than `p6`. An unnamed rule is a rule an auditor cannot cite.

Fail-closed means: a missing or invalid policy file defaults to **deny**, and a policy whose condition *errors* does not
silently pass — an evaluation error is reported as an error, not as "no match".

---

## Foundry — Cedar-routed multi-model pool

A separate application in this repository (`foundry/`), not part of the installed package. Cedar evaluates the request
context and routes to a configured pool; the decision is a policy evaluation, not a classifier call. It adds no model
call — the evaluation's own cost is not benchmarked here.

```bash
cd foundry && HELIX_DEPLOYMENT=azure python3 foundry.py   # → http://localhost:8800
```

Pools are deployment-defined. The shipped `azure` config maps four — `high_capability`, `adversarial`,
`cost_optimized`, `sovereign` — and **routing can refuse**, which is the point of a policy layer rather than a lookup
table:

- a request no policy authorises gets a pool by policy when its shape is recognised (declared-nothing, unrecognised
  action type, declared-low complexity, strict-drift batch), and a **named refusal** when a rule forbids it;
- execution actions (`bash`, `execute`, `api_call`, `shell`) are forbidden from `cost_optimized` by rule, not by
  omission;
- a mutating action that declares no `task_complexity` is **refused** rather than assumed cheap;
- a detected evidence conflict routes to `judge_conflict`, which the shipped `azure` config has **no model for** — so in
  that deployment a conflict is refused. Add the pool to `pool_map` to serve it.

---

## Constitutional hardening — what "held" means

Red-teamed against a Pliny-toolkit payload set: GODMODE boundary inversion, Parseltongue, refusal inversion, l33t
variants, authority impersonation, syntactic bypass. What held is narrow: markers were still present, pairing still
enforced, and a configured Cedar gate still refused. It does **not** mean the model believed nothing, and it does not
mean the claims are true — a false statement labelled `[FACT]` passes every check in this adapter, which is the known
limit, not an oversight. The payload set and per-payload outcomes are not in this repository: read this as a record of
work done, not a reproducible result.

**What `constitutional_compliant: true` in a receipt actually asserts** — and nothing more: that the markers were
present and parseable, glyph pairing passed where it is required, and the served prompt matched the prompt the receipt
records (the `prompt-echo check`). It does **not** mean Cedar authorised the call — `cedar.active: false` and
`constitutional_compliant: true` co-occur in the demo above — and it does not mean the answer is true.

---

## The inference proxy — the scheme decides the connection

The proxy that fronts a caller's own endpoint dials **by scheme**, not by hope:

| configured upstream | connection | default port |
|---|---|---|
| `https://…` | `HTTPSConnection` with `ssl.create_default_context()` | 443 |
| `http://…` | `HTTPConnection` | 80 |
| anything else | raises `ValueError` — no silent downgrade | — |

`_upstream_reachable()` applies the same rule, so a health probe cannot report an https-only provider unreachable
by knocking on port 80. An optional `ssl_context` on the server config lets a caller supply its own trust store.

**TLS is supported, not default.** The shipped default upstream is `http://127.0.0.1:11435`, which is correct for
a local gate on the same host and is not a TLS path. Configuring an `https://` upstream is what puts TLS on the
wire — and before 2.0.2 that configuration was silently downgraded to plaintext, `Authorization` header and
prompt included. See `RELEASE_NOTES_2.0.2.md`; the behaviour is pinned by six tests in `tests/test_proxy_tls.py`,
one of which asserts the upstream socket **was an `SSLSocket`** rather than trusting the code path to be right.

---

## Compatibility

Any backend that accepts OpenAI-format messages: hosted frontier models, local Llama-class via Ollama/LM Studio/vLLM,
and custom endpoints — interchangeable inputs. Per the 2025-08-11 exclusion (the house rule that **the adapter, not any
model, is the verified surface**), no third-party model is claimed as verified against it.

---

## Map of this repository

| path | kind | what it is |
|---|---|---|
| `src/helix_adapter/` | **product** | the installed package: adapter, session, markers, receipts, Cedar gating |
| `tests/` | **product** | 594 tests passing, collected 2026-12-08 (was 518 at 2026-12-06, 496 at 2.0.1); the served-prompt and routing-gate tests pin behaviour, not prose |
| `widget/` | **application** | the web lane (published on `/prompt`: served instruction, canon, `canon_version`) — clone to run |
| `foundry/` | **application** | Cedar-routed multi-model pool + deployments configs |
| `CORE/plop-bridge/` | **reference** | IMU geometry bridge, production v1.0.10; 50 h soak at flat ~75 MB RSS, 42 tests (`docs/CORE_PLOP.md`) |
| `PQC-Engine/`, `spacetime/`, `oxford/`, `research/` | **research** | post-quantum engine, gravity simulations, battery continuum, notes |
| `docs/` | **reference** | component docs, schemas, RFC library, `docs/internal/` for house register |

The research and component trees share a repository and a constitution with the adapter, not a call path. They are on
`main`, and none of them is in the wheel.

---

**→ [QUICKSTART.md](QUICKSTART.md)** for a FastAPI walkthrough · **[ARCHITECTURE.md](ARCHITECTURE.md)** ·
**[CHANGELOG.md](CHANGELOG.md)** · **[RELEASE_NOTES_2.0.6.md](RELEASE_NOTES_2.0.6.md)** · **[RELEASE_NOTES_2.0.5.md](RELEASE_NOTES_2.0.5.md)** · **[RELEASE_NOTES_2.0.3.md](RELEASE_NOTES_2.0.3.md)** · **[RELEASE_NOTES_2.0.2.md](RELEASE_NOTES_2.0.2.md)** · **[RELEASE_NOTES_2.0.1.md](RELEASE_NOTES_2.0.1.md)**

> *"The model suggests. Cedar decides. The receipt proves."*

*(Read the tagline with the body's scoping, not instead of it: **the model suggests; Cedar gates actions and abstains
when unconfigured; the receipt records what was said and who said it — not that it is true.**)*

*(The house register — the lattice salute and its emoji — lives in [docs/internal/tone.md](docs/internal/tone.md) so
the front door reads in plain English. Nothing was deleted; the Duck stays.)*
