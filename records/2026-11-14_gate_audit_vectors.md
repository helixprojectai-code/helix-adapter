# Gate audit against two attack briefs — what held, what didn't

Date: 2026-11-14
Repo: `~/helix/repos/helix-adapter` @ `0bd10e6`
Briefs: adapter middleware (fail-open, grammar smuggling, async desync) and policy gate (Cedar
policy smuggling, context type confusion, entity-graph DoS, metering races). Second-hand material —
graded against the code, not accepted.

## Findings that were real

**The routing layer discarded denials.** `cedar_route` treated every non-permit as "no pool
matched" and then routed from a static table. Three consequences, all live:

- `{"data_processing": true}` — policy 6 denies this at every pool (personal data with no consent),
  and the static map answered it anyway. A fired forbid had no effect on the route.
- `{"evidence_conflict": true}` — policy 10 forbids the general pools, policy 9 permits only
  `judge_conflict`. The deployment's `pool_map` has no `judge_conflict`, so nothing was permitted,
  and the static map supplied `deepseek-4-pro` — the exact pool the forbid exists to avoid.
- A context Cedar could not evaluate (a type error) is also just a non-permit, so a malformed
  payload skipped the gate rather than being stopped by it.

Now: pre-flight verification against `routing.schema` (types read from the schema, not restated,
so no drift) refuses undeclared attributes, wrong types, non-finite numbers, oversized contexts;
and a deny that names a policy is a refusal, not a non-match. `tests/test_routing_fail_closed.py`.

**The proxy relayed what it could not parse.** A 200 whose body was not JSON went to the client
verbatim, unsealed. A stream carrying one unparseable `data:` line relayed that line, skipped it in
the assembler, and still sent `[DONE]` — so the receipt covered text the client never saw and the
client saw text no receipt covered. Now both refuse with `helix_unparseable_exchange` and seal an
`inference_refusal` row. `tests/test_proxy_fail_closed.py`, `tests/test_proxy_concurrency.py`.

## Findings that did not hold, and why

- **Cedar type confusion.** Cedar is strict and that strictness works: `task_complexity: "9"`
  raises an evaluation error, `has_consent: "true"` fails policy 6 rather than reading as consent,
  and negative or NaN values do not compare truthily. The defect was never the engine's typing — it
  was our handling of its answer. Fixed at our boundary, where it belonged.
- **Grammar/boundary smuggling into the action gate.** There is no shell and no re-parse between
  decision and syscall, and nothing normalizes: no NFC/NFKC, no case-folding, no homoglyph mapping.
  Confusable and zero-width spellings of permitted binaries are refused, not reinterpreted —
  mutation-checked by inserting an NFKC pass, which makes `ｃａｔ` and `git<nbsp>push` run and the
  tests catch it. `tests/test_unicode_smuggling.py`.
- **Entity-graph DoS.** Cedar is called per request with the three entities needed and empty attrs;
  no caller-supplied entity graph reaches it, so no cycles are constructible. Attribute count and
  value size are now bounded at the pre-flight boundary.
- **Async execution-before-evaluation.** The action plane is synchronous: evaluate, then execute.
  The remaining window is in streaming, where tokens reach the client before the seal lands — that
  cannot be closed from inside the proxy, so `[DONE]` is withheld until the seal is durable, and a
  client that ignores the protocol becomes detectable afterwards (`strand.py`), not invisible.

## Open, with evidence

**Metering ceiling is bypassable under concurrency.** `trialgate` reads the counter, does the work,
and records after the answer — so the window is the model latency, not microseconds. Probe with cap
1 and 24 concurrent callers, record delayed 0.5 s to model the real path: **24 of 24 admitted,
overshoot 23.** The read-then-write is two statements on two connections; the fix is an atomic
reserve (single `INSERT … ON CONFLICT DO UPDATE … RETURNING decisions`) taken before the work with a
refund on failure. Not landed tonight.

**The judge lane named by policy has no model.** `routing.cedar` routes conflicts to
`Helix::ModelPool::"judge_conflict"`; `deployments/azure/models.json` has high_capability,
adversarial, cost_optimized, sovereign. A declared conflict therefore refuses instead of routing.
`test_the_judge_lane_named_by_the_policy_has_no_model_in_this_deployment` fails when this is fixed.

**Routing is a deny-list, not a permit gate.** An undeclared context matches nothing and routes
statically with an empty `policy_hash`. That is the design, and the receipt shows it — but it means
the pools stop specific things (a conflict to a general model, personal data without consent) rather
than admitting only pre-approved requests. Worth stating that way wherever it is described.

**No size caps in the proxy.** `self.rfile.read(Content-Length)` and `response.read()` are unbounded,
so request or upstream memory exhaustion is available. Not the brief's compression-bomb vector —
just an unbounded read, and the same fail-closed treatment applies.

**Refusals are hash-chained, not signed.** Both briefs ask for an Ed25519-signed refusal receipt.
What exists is a hash chain plus Merkle inclusion: tamper-evident, not tamper-proof — a host with
write access can recompute the chain. Signing is a separate piece of work and should not be
described as present until it is.

## Verification

- 447 tests pass; both fail-closed proxy tests fail against the old code, so they pin the defect
  rather than the fix.
- Deployed to core (`scripts/deploy_core.sh`, package `558776f1…`); proxy healthy, upstream
  reachable. Live refusal-path check on the deployed build against a fake provider: 502, canary
  withheld, `denied`/`inference_refusal` row sealed.
- The routing fix has no live instance to verify against: foundry is not deployed on core and its
  deps (qdrant_client, sentence_transformers) are absent there. Repo-level tests only.
