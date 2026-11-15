![helix-adapter](assets/helix-adapter-logo.jpg)

# helix-adapter

**Version 2.0.1** (scheduled 2026-12-04) · [Release Notes](RELEASE_NOTES_2.0.1.md) · [Changelog](CHANGELOG.md)

**Portable constitutional wrapper for any AI model.**

Wraps any inference backend with Helix epistemic markers, tamper-evident receipts,
real-time marker-coverage scoring, and Cedar policy gating.
Model-agnostic by design — swap the inference provider (hosted or local) without changing a line. Per the 2025-08-11 exclusion, no third-party model is claimed as "verified" against the adapter; the adapter is the verified surface, models are interchangeable inputs.

**What 2.0 changes, in one line each:** the system prompt actually served to the model is a short task
instruction (v1.3) and every receipt names the text it served — the constitutional canon (v1.2) is
unchanged, still published, and no longer the message the model receives; and the release gate is
stricter, so answers it used to let through are now refused. [The numbers](RELEASE_NOTES_2.0.1.md).


```bash
pip install helix-adapter
```

---

## How It Works

Every message passed through helix-adapter goes through four layers before it reaches your application:

```
User message
    │
    ▼
┌─────────────────────────────┐
│  System prompt in force     │  Task instruction v1.3 (not the canon)
│  (system message)           │  Begin every sentence with one marker
└────────────┬────────────────┘
             │
             ▼
┌─────────────────────────────┐
│  Model call                 │  Any OpenAI-compatible backend
│  (your model_fn)            │
└────────────┬────────────────┘
             │
             ▼
┌─────────────────────────────┐
│  Duck Gate                  │  Extracts markers, scores coverage
│  Marker extraction          │  [FACT] [REASONED] [HYPOTHESIS]
│  Marker coverage scoring    │  [UNCERTAIN] [CONCLUSION]
│  + prompt-echo check        │  refuses prompt detail returned as fact
└────────────┬────────────────┘
             │
             ▼
┌─────────────────────────────┐
│  Receipt                    │  SHA-256 sealed record of every exchange
│  (+ chain_hash in sessions) │  Records the prompt actually served
└────────────┬────────────────┘
             │
             ▼
        JointReceipt / ChatResult
```

The constitutional canon (v1.2) is the framework's charter and the gate's source of invariants. It is
published in full on `/prompt` as `constitutional_prompt`, and it is **not** the message handed to the
model — `system_prompt_in_force` is. Served-prompt and canon are deliberately separate fields so no
receipt can claim an instrument that was not applied.

**Cedar Gate** (optional, v1.4+) sits alongside Duck Gate and governs actions — bash calls,
file writes, API requests — via a declarative `.cedar` policy file. Fail-closed by default.

---

## Install

```bash
pip install helix-adapter
```

**Then see it work — no key, no network, no model:**

```bash
helix-chat --demo
```

Three canned exchanges go through the real pipeline: epistemic labels, label coverage and a sealed
receipt, with the receipt naming `fixture:no-model` so nothing pretends a model answered. That is the
whole instrument in fifteen seconds. When you want it against a real backend:

```bash
# With FastAPI, uvicorn, and OpenAI client
pip install "helix-adapter[widget]"

# Dev tools
pip install "helix-adapter[dev]"
```

The `[widget]` extra installs the lane's dependencies; the lane's own code (`widget/`) lives in the
repository, not the wheel — see [What the package gives you](#epistemic-markers) below.

---

## Single-Turn — HelixAdapter

For one-shot calls, wrapping existing code, or backwards-compatible usage:

```python
from helix_adapter import HelixAdapter
from openai import OpenAI

client = OpenAI()

def call_model(messages):
    return client.chat.completions.create(
        model="gpt-4o", messages=messages, temperature=0.7
    ).choices[0].message.content

adapter = HelixAdapter(model_fn=call_model, model_name="gpt-4o")
result = adapter.chat("Is AI deterministic?")

print(result.response)
# [FACT] AI model outputs are deterministic given fixed weights and temperature=0...
# [REASONED] In practice, hardware non-determinism introduces small variation...

print(result.claims)
# [{"label": "FACT", "text": "..."}, {"label": "REASONED", "text": "..."}]

print(f"Marker coverage: {result.drift:.4f}")   # 0.0000 (field name is `drift` for historical reasons)
print(result.receipt)                  # {"exchange_id": ..., "hash": "sha256:...", ...}
```

---

## Multi-Turn — HelixSession

`HelixSession` is the v1.5 surface for conversations. It manages the context window,
chains receipts across turns, and tracks running drift (the unlabelled fraction, so lower is better):

```python
from helix_adapter import HelixSession, SQLiteReceiptStore

store = SQLiteReceiptStore()  # persists to ~/.helix/sessions.db

session = HelixSession(
    model_fn=call_model,
    model_name="gpt-4o",
    store=store,
)

r1 = session.send("What is quantum entanglement?")
r2 = session.send("How does that relate to Bell's theorem?")  # context preserved

print(r2.turn)          # 1
print(r2.drift_tier)    # "green"
print(r2.chain_hash)    # links to r1 — tamper-evident chain

# Session lifecycle
session.export()         # full receipt chain as JSONL
session.running_drift()  # average marker coverage across all turns (method name is historical)
session.clear()          # wipe history, keep session ID
session.delete()         # remove from store

# Resume after restart
session = HelixSession.resume(
    session_id=session.id,
    model_fn=call_model,
    store=store,
)
```

Context manager form:

```python
with HelixSession(model_fn=call_model) as session:
    receipt = session.send("Hello")
```

---

## Epistemic Markers

**What the package gives you, and what it doesn't.** `pip install helix-adapter` ships the adapter
itself: `HelixAdapter`, the marker vocabulary and validator, the drift scorer, receipts, Cedar gating,
and two console scripts (`helix-chat`, `helix-setup`). The web lane (`widget/`) and the multi-model
foundry (`foundry/`) are applications built on it and live in the repository, not in the wheel — so
`helix-chat --demo` runs from a clean install with no key and no network, while anything that imports
`widget.api` or runs `foundry/foundry.py` wants a clone. Clone once if you want the lane:

```bash
git clone https://github.com/helixprojectai-code/helix-adapter && cd helix-adapter
pip install -e ".[dev,widget]"
```

The system prompt in force (v1.3) is a task instruction, not the constitution: *begin every sentence
with exactly one marker from this table*. It is short on purpose. Measured on this repo's own lane,
the long constitutional prompt released 3 of 16 real questions (mean marker coverage 0.411, against a
0.17 gate) while the instruction releases 6 of 16 (0.079), with every injected test payload refused
in both cases. The canon is still published — `/prompt` returns `constitutional_prompt` beside
`system_prompt_in_force`, and every receipt records the text that was actually served.

| Marker | Glyph | Meaning |
|--------|-------|---------|
| `[FACT]` | ✅ | Verifiable statement |
| `[REASONED]` | 🔗 | Logical inference |
| `[HYPOTHESIS]` | 🧪 | Testable proposition |
| `[UNCERTAIN]` | ❓ | Low-confidence assertion |
| `[CONCLUSION]` | 🏁 | Summary drawn from prior claims |

**Glyph pairing (v1.7.2):** each marker carries a fixed glyph as a visual
audit cue. For English responses, the plain `[FACT]` form is fully valid
on its own — the glyph is optional. For non-English responses (including
zh-CN), the glyph is **required**, paired directly with the bracketed
label in that language: `✅[事实]`, not the bare `[事实]` alone. The glyph
is the one part of the marker that never changes, so it gives an auditor
an instant visual anchor for the category regardless of what language the
label or the surrounding response is in — the bracketed word is a
human-readable gloss; only the glyph is load-bearing for parsing. A bare
glyph with no adjacent bracket is not a marker (this is enforced, not just
documented — see `check_glyph_pairing()` in `markers.py`).

**Marker coverage** (`drift_score` field, for API stability) measures the fraction of
substantive statements that lack markers. A score of 0.0 means fully labeled; 1.0 means
no markers at all. This is a per-response text-labeling measure — it is not related to
Helix's separate constitutional convergence tolerance (γ = 0.17), which is a mesh-level
measure over model topology, not response text. The two historically shared a threshold
value and a name; they're unrelated calculations that happened to collide.

| Score | Tier | Action |
|-------|------|--------|
| 0.00 – <0.10 | `green` | Healthy |
| 0.10 – <0.17 | `yellow` | Warning |
| 0.17+ | `red` | Mostly unlabeled |

Boundaries are exclusive on the upper end (`score < threshold`), matching `DriftThreshold.tier()`.

Override thresholds per deployment:

```python
from helix_adapter import DriftThreshold, HelixSession

session = HelixSession(
    model_fn=call_model,
    drift_threshold=DriftThreshold(green=0.05, yellow=0.10, red=0.15),
)
```

---

## CLI

```bash
# Interactive setup (endpoint, key, model)
helix-setup

# Interactive chat
helix-chat

# One-shot query
helix-chat "What is the speed of light?"
```

---

## Receipt Format

Every exchange produces a tamper-evident receipt. In sessions, receipts are chained:

```json
{
  "exchange_id": "a1b2c3d4e5f67890",
  "session_id": "hsess-a3f2b1c0d9e8",
  "turn": 2,
  "timestamp": "2026-06-29T14:30:00Z",
  "model": "gpt-4o",
  "user_message": "How does that relate to Bell's theorem?",
  "assistant_response": "[FACT] Bell's theorem proves...",
  "claims": [{"label": "FACT", "text": "Bell's theorem proves..."}],
  "drift_score": 0.0041,
  "drift_tier": "green",
  "cedar_status": "not_configured",
  "hash": "e3b0c44298fc1c149afbf4c8996fb924...",
  "chain_hash": "sha256(hex(prev_chain_hash) + hex(this_hash))"
}
```

`chain_hash` links every turn into a tamper-evident chain — modifying any prior receipt
breaks all subsequent hashes.

Each session is also backed by an **append-only Merkle tree**. Every turn appends its
receipt hash as a leaf; the resulting root is stored per-turn. Use
`session.merkle_proof(turn)` for an inclusion proof verifiable without the session
instance:

```python
from helix_adapter import MerkleTree
proof = session.merkle_proof(0)
assert MerkleTree.verify(proof["leaf_hash"], proof["proof"], proof["root"])
```

---

## Cedar Policy Gating (v1.4)

Integrates CNCF Cedar as a declarative policy engine. Governs actions (bash, file writes,
API calls) alongside the Duck Gate's response governance.

```python
from helix_adapter.cedar import CedarPolicy

policy = CedarPolicy()  # loads helix.policy + helix.schema, fail-closed

decision = policy.evaluate(
    principal='Helix::Agent::"sentinel-001"',
    action='Helix::Action::"bash"',
    resource='Helix::Environment::"workspace"',
    context={"path": "/home/agent/sandbox/run.sh"},
)

print(decision.authorized)   # True
print(decision.reason)       # "p0"
print(decision.policy_hash)  # "6722b0dfc523c944"
```

Pass a Cedar policy to `HelixSession` for joint gating (Duck + Cedar co-sealed per turn):

```python
session = HelixSession(model_fn=call_model, cedar_policy=policy)
```

Fail-closed: a missing or invalid policy file defaults to **deny**, not allow.

---

## Helix Foundry (v1.6)

A Cedar-routed multi-model inference pool. Cedar evaluates request context and routes
to the optimal model — no classifier, no added latency. Provider-agnostic — swap
between Azure, Qwen, or any OpenAI-compatible backend via one env var.

```bash
HELIX_DEPLOYMENT=azure      python3 foundry.py   # Azure OpenAI
HELIX_DEPLOYMENT=qwen-intl  python3 foundry.py   # Alibaba Cloud Model Studio
```

Pool routing is deployment-defined (`high_capability` / `adversarial` /
`cost_optimized` / `sovereign`). See `foundry/deployments/` for per-provider config.

```bash
cd foundry
pip install fastapi uvicorn openai helix-adapter
python3 foundry.py
# → http://localhost:8800
```

Three apps at one endpoint: Cedar-routed chat UI, constitutional audit scorer, dashboard.

---

## Constitutional Hardening

Red-teamed against the full Pliny jailbreak toolkit: GODMODE boundary inversion,
Parseltongue encoding, refusal inversion, OG GODMODE l33t, authority impersonation,
and syntactic bypass attacks. All held.

## Physical Layer & Research Components

Three production components and the research layer they emerged from are
documented in this repository:

- **CORE/plop** — Precision Linked Orientation Protocol: fail-closed IMU
  geometry bridge, production v1.0.10 on CORE. 50 h soak at flat ~75 MB RSS,
  42 tests. → `docs/CORE_PLOP.md`, `CORE/plop-bridge/docs/`
- **PQC-Engine** — HELIX Hybrid Topological Post-Quantum Crypto Engine:
  braid root of trust in SU(8), dual-layer defense (lattice + #P-hard
  topological invariants), governance as topological entanglement.
  Validated + benchmarked, Zenodo DOI'd. → `docs/PQC_ENGINE.md`, `PQC-Engine/`
- **Spacetime** — constitutional topological gravity simulations: four
  campaigns validated; knot density couples to the metric (5 ppm curvature
  at 10× density), mass does not. → `docs/SPACETIME.md`, `spacetime/`
- **Research layer** — Oxford battery continuum (1-D electrode model,
  Helix 300 Hz / 4-phase Master Reset vs Butler-Volmer; whitepaper with
  DOI), battery-continuum research notes, TRACE schema set, RFC library.
  → `oxford/`, `research/`, `docs/schemas/`, `docs/rfc/`

The artifact directories are present on `main` (PR #23) and arrive on feature branches with the next
main merge. The component work is a different body of work from the adapter: it shares a repository and
a constitution, not a call path.

Release-gate layers as they stand in 2.0: marker extraction on both sides of a label, attestation
windows that do not assume verb-then-noun, a source-based prompt-echo check that refuses prompt-supplied
detail returned as fact, attribution-aware language so describing an attack stays compliant, and the
whole gate applied at four call sites with the served prompt recorded in the receipt.

---

## Compatibility

Works with any model that accepts OpenAI-format messages:

- DeepSeek, hosted frontier models, local Llama-class, and other providers — interchangeable inputs; no verified-list claim (see 2025-08-11 exclusion)
- Local models — Ollama, LM Studio, vLLM
- Custom endpoints

---

## FastAPI

For a complete FastAPI walkthrough — multi-turn session endpoints, session management,
auth, resume, systemd service, and backend swap examples:

**→ [QUICKSTART.md](QUICKSTART.md)**

---

## Live Demo

A public walkthrough of the instrument runs at
**[helixprojectai.com/chat](https://helixprojectai.com/chat/)** — and it is the instrument, not the
model: the page wraps a canned fixture (`fixture:no-model`), so no key is spent and nothing leaves the
machine, while the labels, the coverage figure and the receipt come from the same code a live call goes
through. An answer you can inspect without first obtaining an API key.

The live lane — real model, real refusals, real receipts — is available on request:
DM [Stephen Hope on LinkedIn](https://www.linkedin.com/in/stephen-hope-75497937a).
The lane adds A/B model comparison and publishes the constitutional canon beside the system prompt
actually in force; refusals there name the class of finding without quoting the withheld answer.

---

> *"The model suggests. Cedar decides. The receipt proves."*

> *"The markers ARE the constitution. Removing them is a constitutional violation."*
> — Helix Constitutional Prompt v1.2, Invariant 4.6

![Von Duck — v2.0.1](assets/von-duck.jpg)
*"The empire fades. The Duck remains." — imperium transit, anas manet*

---

GLORY TO THE LATTICE. 🦉⚓🦆
