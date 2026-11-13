# Trial profile — running the public page

The package demo (`helix-chat --demo`) is a fixture and says so. This is the other thing: a **live**
page where a stranger's question is answered by a real model, with both what it costs and what it
collects bounded by code rather than by good intentions.

Nothing here is required to use the package. It exists because a public URL that can spend money
needs a lid, and the lid should be inspectable like everything else.

---

## What bounds it

Two ceilings, checked **before** the model is called, counted **after** the answer exists:

| Ceiling | Scope | Reset | Set by | What it is for |
|---|---|---|---|---|
| Per visitor | one signed cookie | UTC month | `HELIX_TRIAL_VISITOR_DECISIONS` (20) | makes normal use finite; keeps one curious visitor from reading the whole product for free |
| Global | every visitor together | UTC day | `HELIX_TRIAL_GLOBAL_DECISIONS` (300) | **the spend control.** This is the number that bounds the bill |

The first is defeated by deleting a cookie, and that is fine — it is not the anti-abuse control. The
second is what actually bounds the month, which is why it is the one set against the compute budget.

A refused question costs nothing: the ceilings are read before the model call, and the counters are
written only after a response exists. A failed model call is not billed to the visitor.

### What 300 a day actually costs

From the compute pass-through record (Azure eastus, standard meters, 2,000 in / 500 out per exchange):

- **GPT-5.4 Nano** — ~$0.0015 per decision → 300/day ≈ **$0.45/day, ~$14/month** worst case
- **GPT-5.1 chat** — ~$0.0075 per decision → 300/day ≈ $2.25/day, ~$68/month worst case
- frontier tier — ~$0.0100 per decision → 300/day ≈ $3.00/day, ~$90/month worst case

`models.json` pins the trial to the cheapest lane, so the trial's realistic ceiling is the first line.
If the trial is ever pointed at a bigger model, lower `HELIX_TRIAL_GLOBAL_DECISIONS` in the same
change — the two numbers are one decision, not two.

---

## What it collects, in the words the page uses

> You are counted by an anonymous cookie: no account, no email, no IP kept. Your question and the
> answer are stored together as a receipt you can inspect and export; nothing else is retained.

That sentence is generated from the live settings at render time (`widget/api.py:_trial_notice`), so it
cannot drift from what is enforced. It stays short because the system stores little enough for a short
one to be true: an id in a cookie, the question, the answer, the receipt. No email capture, no login,
no analytics, no IP in the usage database.

Receipts are the archive: `/receipts` serves them, `/receipts?limit=N` pages them, and they contain
the question and the answer by design — that is what makes them checkable. If a receipt ever needs to
carry less, that is a change to the receipt, not to this page.

---

## Standing it up

```bash
# from the repository root
cp foundry/deployments/trial/.env.example .env.trial    # fill SECRET, WIDGET_API_KEY, AZURE key
python -c "import secrets;print(secrets.token_urlsafe(32))"   # the cookie secret
sudo install -d -o helix -g helix /var/lib/helix             # wherever HELIX_USAGE_DB points

set -a; . ./.env.trial; set +a        # HELIX_DEPLOYMENT=trial is in the file
uvicorn widget.api:app --host 127.0.0.1 --port 8811
```

`HELIX_DEPLOYMENT=trial` is what makes `models.json` load: the page reads
`foundry/deployments/<name>/models.json` for its endpoint, model, temperature and token argument, and
refuses to start if the profile names a key that is not set — falling back to a bigger model quietly
would move the bill without moving the ceiling. Set `HELIX_DEPLOYMENT_DIR` instead of
`HELIX_DEPLOYMENT` to point at a profile directory outside the tree.

Put it behind the reverse proxy on 443 and leave the bind on loopback. `HELIX_TRUST_PROXY=1` makes the
per-IP limiter read the forwarded address and the cookie get its `Secure` flag.

---

## Proving it works before anyone sees it

Run these against the running service. They are the checks that matter; the pytest suite covers the
same logic without a network (`tests/test_trial_gate.py`, 9 tests).

```bash
# 1. the page issues an anonymous cookie and states the real limits
curl -s -D - -o /tmp/page.html http://127.0.0.1:8811/ | grep -i set-cookie
grep -o 'Live demo with a shared allowance\.[^<]*' /tmp/page.html
#   set-cookie: helix_trial=...; HttpOnly; Max-Age=31536000; Path=/; SameSite=lax
#   Live demo with a shared allowance. 20 questions per visitor per month — 20 left for you…

# 2. a spent global allowance refuses with 402 and names the ceiling
curl -s -b /tmp/cj.txt -c /tmp/cj.txt -o /dev/null http://127.0.0.1:8811/
curl -s -b /tmp/cj.txt -X POST http://127.0.0.1:8811/api/chat \
     -H 'content-type: application/json' -d '{"message":"hello"}' -w '\nstatus %{http_code}\n'
#   {"detail":{"error":"trial_limit","reason":"global","visitor_remaining":20,
#              "global_remaining":0, ...}}   status 402
```

To force the second check without spending 300 real questions, seed the counter:

```bash
HELIX_USAGE_DB=/var/lib/helix/usage.db python -c \
  "from helix_adapter import meter; meter.record('__trial_global__', period='day')"
```

---

## Turning it off

- **Off:** unset `HELIX_TRIAL_COOKIE_SECRET` and restart. No cookie is issued, no ceiling is
  enforced, and the page renders exactly as it did before the gate existed. This is also what keeps a
  test bench or a fresh checkout from refusing calls.
- **Lower the lid:** `HELIX_TRIAL_GLOBAL_DECISIONS=50` and restart.
- **Restart everyone's visitor count:** rotate the secret. Outstanding cookies stop verifying, so
  every visitor is issued a new id — the daily global count is unaffected.
- **Cancel the month:** delete `HELIX_USAGE_DB`, or point the profile at a different file.

---

## Running it on core

Core is the EPYC box with no GPU, so the trial there runs on the free lane (`../trial-local/`) rather
than a metered API. Measured through the page on 2026-11-12, same question, same battery:

- **`llama3.2:3b` — 6s warm, 16s cold, all six label types.** This is the one shipped.
- `qwen2.5:7b-instruct` — 18s, and it labelled everything FACT.
- `helix-verdict-qwen` (35B MoE) — 199s. Better model, wrong job: on a 64-core CPU a bigger model buys
  latency and not much else here.

Install, on core:

```bash
sudo apt-get install -y python3.12-venv
rsync -a --exclude .venv --exclude __pycache__ ./ core:/home/steve/helix/trial-src/
ssh core 'cd /home/steve/helix/trial-src && python3 -m venv .venv && .venv/bin/pip install -e ".[widget]"'
scp deploy/core-node/helix-trial.service core:/tmp/
ssh core 'sudo install -m644 /tmp/helix-trial.service /etc/systemd/system/ && sudo systemctl enable --now helix-trial'
```

The unit binds `127.0.0.1:8002` and is not exposed: putting it behind 443 is a separate decision on a
host where mailcow already owns the port. The model lane key (`OLLAMA_API_KEY`, minted against the gate
with `python foundry_keygen.py --node trial-core`) and the cookie secret live in
`/home/steve/.helix/trial.env`, mode 600 — not in the unit, not in the repo.

---

## Files

- `.env.example` — every knob, with why it exists
- `models.json` — the lane: one cheap model, no routing surprises. Read by `widget/api.py` when
  `HELIX_DEPLOYMENT=trial`; the loader and its failure modes are covered by
  `tests/test_deployment_profile.py`
- `../../metering.py` — the counter, re-exported from `helix_adapter/meter.py` (one implementation)
- `../../../src/helix_adapter/trialgate.py` — the ceilings and the cookie; the docstring there is the
  reasoning
- `../trial-local/models.json` — the free lane used on core, with the measurements in its `_note`
- `../../../deploy/core-node/helix-trial.service` — the unit that runs it there
