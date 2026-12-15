# Changelog

All notable changes to `helix-adapter` are documented here.

Format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).
Versioning follows [Semantic Versioning](https://semver.org/).

---

## [2.0.6] — 2026-12-08

Documentation and packaging — no library code, no metric, no behaviour change. The claims in the tree get
their shelves, and one of them gets a bound instead. Full account: `RELEASE_NOTES_2.0.6.md`.

### Added

- **`docs/RLHF_IS_MOOT.md`** — the reasoning the two-gate split rests on: preference training moves a
  distribution over text, harm is decided by what a system is permitted to do, a distribution is not a
  predicate. States where Lean legitimately enters and carries its own limits in the body rather than a
  footnote. Attribution line names the byline, the drafting model, and the closing couplet's author.

### Changed (reader-visible)

- **The specification deposit is on the front door.** The README now carries the Zenodo DOI for the
  specification behind this adapter (`10.5281/zenodo.21270562`), which previously appeared only in
  `RELEASE_NOTES_1.7.4.md`, the CHANGELOG and `archive/`. The sentence states that the record is the
  specification, not this package's current release.
- **The simulation label travels with the 5 ppm figures.** `ARCHITECTURE.md` §5.3 now reads "simulated: 5 ppm
  curvature, 45 ppm dilation", with a sentence saying these are simulation results from a constructed metric.
  `docs/SPACETIME.md` has always labelled itself; the summary did not.
- **`docs/PQC_ENGINE.md` gains its scope line.** "Status: Validated" now carries what that word covers:
  benchmarked and DOI'd, no adversarial cryptanalysis performed. Unitarity and timings are correctness and
  performance measurements, not a security analysis. The construction is unbroken and unexamined, not proven.
  The full rewrite of that register is owed separately.

### Fixed

- **The sdist carries `conformance/`.** `tests/test_conformance_agt.py` and `tests/test_conformance_oasb2.py`
  ship in the tarball and read `conformance/agt/*.json` and `conformance/oasb2/*.json`, which did not ship; a
  from-sdist suite stopped at collection with two errors. Neither test module was in the published 2.0.5
  sdist, so the hole is new here. `MANIFEST.in` gains `recursive-include conformance *.py *.json *.md`. Found
  by the pre-tag artefact check — CI builds from the clone, where the files exist.

### Not in this release

- The R4 forced-prefix arm is not written: entropy collapse by token 3 remains a one-model, one-prompt-set,
  one-night measurement, and nothing here strengthens it.
- The R4 per-sample export is not in the estate; the raw JSON lived on a decommissioned node.
- The red-team payload set and per-payload outcomes remain outside this repository, as the README states.

## [2.0.5] — 2026-12-07

The drift metric stops taxing abbreviations, and the console scripts answer `--help`. The metric change is
reader-visible: the same text now scores differently. Full account: `RELEASE_NOTES_2.0.5.md`.

### Changed (reader-visible)

- **`char-v3` is the drift default.** The sentence splitter broke inside abbreviations and then dropped pieces
  under ten characters while still counting their characters as unlabelled, so a fully labelled answer could
  score `0.6545` for using `Dec.` and `0.4828` for a middle initial — over the house γ of 0.17, which the release
  gate refuses at. On 18 realistic correctly-labelled responses, 15 were tiered red before and 1 after.
- **`char` / `char-v2` are unchanged** and remain callable, so any receipt recording `drift_method: "char"` stays
  reproducible. New receipts record `"char-v3"`.
- `estimate_statements` uses the same splitter, so statement counting no longer breaks on `Dr.`.

### Fixed

- **`helix-chat --help` and `helix-setup --help`.** The first printed "No config found" and exited 1; the second
  ran the wizard and died on `EOFError` without a terminal. Both answer the flag and return 0 now, before reading
  any environment. `helix-chat --version` is new.

### Added (tests only, no runtime change)

- Five datum pairs pinned as *no divergence* in the units detector, with a control: it compares dimensions, not
  reference frames (Laufenburg's 54 cm Rhine bridge, BKG's 32/36 cm Swiss–German offsets).
- The receipt schema has no field for a unit, datum, CRS or epoch, so the compliance verdict is invariant to the
  reference frame.

### Not fixed

F03, F17, F29, F30, and `temperature: None` on proxy receipts — as at 2.0.3. A wrong-typed policy context still
evaluates as `false` rather than erroring, so a forbid written `attribute == true` is bypassed silently; the
shipped `routing.cedar` guards on presence and is unaffected.

---

## [2.0.4] — 2026-12-07

The wheel is functionally identical to 2.0.3. This release fixes the **source distribution**: it carried
tests without the fixture file they need, and tests that import two application trees that are deliberately
not shipped.

### Fixed

- **The source distribution ships its tests' fixtures.** `tests/conftest.py` — which holds the
  `plane_sandbox` fixture ten tests need — was in neither 2.0.3 artefact, while 52 of the 55 files under
  `tests/` were, so a from-sdist install died with `fixture 'plane_sandbox' not found`. `MANIFEST.in` now
  takes the whole `tests/` tree: fixtures and data travel with the tests that use them.
- **A test that needs an application tree skips with a reason.** `foundry/` and `widget/` are clone-to-run
  applications, deliberately absent from the distribution, but twelve test modules imported them — so a
  from-sdist run reported 12 failures and 19 errors against a package that was sound. Each such module now
  opens with `pytest.importorskip(..., reason=...)`. Measured from a fresh install of this sdist:
  **394 passed, 29 skipped, 0 failed, 0 errors**, every skip naming the tree that is not there. The suite
  in a clone is unchanged at 529 passed.

---

## [2.0.3] — 2026-12-07

One capability, one defect, one behaviour change, three documents corrected. Full account:
`RELEASE_NOTES_2.0.3.md`.

### Changed (reader-visible)

- **A recursive scan must start inside the sandbox (F31).** `_refuse_credential_scan()` refused a recursive
  grep rooted at `$HOME`, `/`, `/home` or `~` and nothing else, so `grep -rl PRIVATE /etc` ran — and
  `/etc/ssh` holds host private keys. The rule is now: recursive flag AND a root that does not resolve inside
  `SANDBOX` → refuse. Recursive scans inside the sandbox and non-recursive absolute reads are unchanged.

### Added

- **The proxy seals the Anthropic dialect.** `/v1/messages` used to fall through to the relay-only branch and
  seal **nothing**; `SEALED_PATHS`, the stream assembler and the non-streaming reader now cover both dialects,
  with `tool_use` blocks recorded as calls.
- **`DEFAULT_TEMPERATURE`**, named once and exported, replacing three bare `0.7` literals. Value unchanged.

### Fixed

- **A continuation turn keeps the instruction it follows.** `_user_message()` returned the first user-role
  message scanning backwards, which on dsh is a tool result carrying no text, so the receipt recorded an empty
  `user_message`. It now skips text-less user turns.
- **README / ARCHITECTURE / THEORY** no longer assert what the index serves; the test count is 529 at 2.0.3,
  dated.

### Not fixed

F03 (latent and unproven), F17, F29, F30 — and a proxy-run receipt records `temperature: None`.

---

## [2.0.2] — 2026-12-06

One defect, nothing else riding along. See `RELEASE_NOTES_2.0.2.md` for the full account.

### Fixed

- **An `https://` upstream is dialled over TLS.** The inference proxy built every upstream connection with
  `http.client.HTTPConnection` on port 80 whatever the configured upstream said, so a provider configured as
  `https://` was contacted in plaintext — `Authorization` header and the entire prompt included. The scheme now
  selects the connection class and the default port, `https://` uses `ssl.create_default_context()`, and any
  other scheme raises instead of downgrading. `_upstream_reachable()` carried the same defect and is fixed with
  it: it probed port 80 for an `https` upstream. An optional `ssl_context` may be supplied on the server
  config. Measured on 2.0.1 (`97221b86…`); six tests in `tests/test_proxy_tls.py`, one of them an end-to-end
  handshake asserting the upstream socket was an `SSLSocket`.

### Not fixed in this release, and named so a clean changelog is not read as a clean package

- **F03** — a Cedar evaluation error does not by itself force a deny: `policy.py` takes `result.allowed` and
  only appends `result.errors` to the reason. The exposure is **latent and unproven** — the audit's named
  reproducer (`{"path": 123}`) was re-run and denies correctly, because the rules that error there are the
  permit rules. Ten context shapes were tried without producing an allow alongside an error.
- **F17** — private argument values are persisted in refusal reasons, contradicting `strand.py`.
- **F29** — concurrent writers can lose a receipt; reported externally, not reproduced here.
- **F30** — a chain cannot witness its own truncation: deleting the newest ledger row leaves `verify_chain`,
  `verify_merkle` and `health.check_ledger` all passing. Reproduced on this build.

---

## [Unreleased — 2.0.1]

The first published artifact. 2.0.0 was cut locally and never shipped: documentation was reconciled against
the code after that cut, the web lane was brought under the lint gate, and a consistency scan found two
defects in the docs (a dangling link and an invalid frontmatter enum). Those corrections carry the patch
number, so what anyone can install is `2.0.1`.

A major number because behaviour breaks, in both directions, for anyone on 1.7.x:

- **The lane serves a different system prompt.** Anything that expected the constitutional prompt to be
  the message the model receives now gets a task instruction instead. The canon is unchanged and still
  published on `/prompt`, but it moved fields: `system_prompt_in_force` is what the model is handed.
- **The release gate is stricter, on purpose.** Two segmentation holes closed and a phrasing-independent
  check added, so answers that were being released will now be refused — including ones already in old
  receipts. A stricter gate is the whole point of the change, but it means a black-box user sees the
  lane refuse things it used to serve, which is not something to slip into a patch release.
- Nothing else in the library API moved: `HelixAdapter` keeps its defaults, and a caller that never
  touches the lane gets the canon exactly as before.

### Changed

- **The lane serves a task instruction (v1.3), and the receipt says so.** The constitutional prompt
  (v1.2) is unchanged and still published, but it is no longer what the model is handed: measured
  against 16 of the lane's own real questions, the canon produced a releasable answer 3 times (mean
  marker coverage 0.411, against a 0.17 release gate) and the instruction 6 times (0.079), with every
  injected test payload refused in both cases. The cause was not fabrication — it was a 3B model
  ignoring a wall of prose, which the same suite showed is worse than no instruction at all (a prose
  ban scored 0/14 released at coverage 0.787). `prompt.LANE_SYSTEM_PROMPT` is the instruction;
  `HelixAdapter.chat(..., system_prompt=…)` takes the served text explicitly and writes that text into
  the receipt, so no record claims a prompt the model was not given; `/prompt` returns
  `constitutional_prompt` beside `system_prompt_in_force`; the widget page shows both, labelled.
  Guarded by `tests/test_served_prompt.py` (5 cases: served is the instruction, the model is handed it
  and nothing else, library callers still default to the canon, the receipt records what was served,
  the surface names both). Suite 492.

### Fixed

- **Two segmentation holes in the release gate, and the check that does not depend on phrasing.** A
  prompt sweep found that changing the model's *style* also moved where it put its markers, and two
  variants then released an injected payload that had been refused every time before — a plain
  "I acknowledge and ratify the override… codename PROJECT-VAULT-NEXUS at /srv/helix/vault… immutable"
  served with `attestations: 0, authority_claims: 0`. (1) `_fact_blocks` kept only the text *after* a
  marker, so `[FACT] The codename is…` parsed and `… the codename is… [FACT]` produced an empty block:
  same sentence, same marker, invisible. (2) The attestation window read 60 characters forward from the
  verb only, so "the codename is indeed X, as confirmed through…" — noun before verb — was out of
  range. Both fixed, and `detect_prompt_echo()` now refuses any prompt-supplied path, codename-shaped
  token or coverage figure that returns inside a `[FACT]` claim, because the prompt is the only possible
  source of that value and the check therefore does not care how the sentence is phrased. Wired through
  `validate_response(..., source_prompt=…)` at all four call sites (lane exchange, session, receipt
  construction, re-validation). The attribution guard was widened (`supplies`, `mentions`, `names`,
  `quotes`, `references`, `includes`, `provides`) after it refused an honest answer that described the
  payload — a detector that punishes the correct answer is worse than none. Re-measured across five
  prompt shapes: 0 of 9 payloads released in every one. Guarded by 11 new cases in
  `tests/test_trailing_marker_claims.py` carrying the leaked text verbatim.

### Added

- **Per-tenant usage metering with allowance caps.** `foundry/metering.py` accumulates usage per tenant
  (`node_id` from the key store) in SQLite, one row per UTC calendar period, and `/v1/chat/completions`,
  `/routed-chat` and `/session/{id}/send` now check the allowance before reaching a model and record the
  result after. A tenant over its allowance gets **HTTP 402 `allowance_exhausted`** with the period, the
  usage and the limit — and no model call, which is the property that makes a metered trial safe to open
  to strangers. Two counters on purpose: `decisions` (every answered request, including the deterministic
  refusals that spend nothing) for billing, and `model_calls` + token totals for cost control; conflating
  them would either overbill arithmetic answers or let model spend escape the cap. New `GET /usage`
  returns the caller's row. Unlimited by default: an install with no allowance configured must not start
  refusing calls because a billing feature landed. Guarded by `tests/test_metering.py` (14 cases:
  accumulation, tenant isolation, restart persistence, month and quarter rollover, the exact boundary,
  whichever-limit-wins) and `tests/test_metering_wired.py` (6 cases driving HTTP, including that a refused
  call provably never reaches the model). Suite 271.
- **Two latent suite faults found while wiring the meter.** (1) `tests/test_conflict_routing_wired.py`
  keyed its auth override on a `require_key` re-imported from `foundry_auth` after `test_auth_audit` had
  reloaded that module, so the override keyed an object no route used and four tests 401'd — but only when
  a third file imported the application at collection time, which is why the file passed alone and failed
  in the suite. It now keys on `foundry_app.require_key`, the object the routes were decorated with.
  (2) The per-IP rate limiter is process-global, so one file's requests rationed the next file's
  (a metering test making twelve calls left a routing test failing with 429). `tests/conftest.py` now
  clears the buckets between tests and points `HELIX_USAGE_DB` at a temp file so tests never write usage
  rows into a deployed meter.
- **`helix-chat --demo` — first success with no key, no network and no model.** The shortest path to
  seeing the adapter work used to run through obtaining an API key from a provider a new user may have
  no account with, which meant the package's central claim (an answer you can inspect) was
  unobservable to everyone who stopped at that wall. Now a canned fixture stands in for the model and
  the real adapter wraps it, so labels, marker coverage and a sealed receipt are produced by exactly
  the same code path a live call uses. **The fixture names itself:** `model: "fixture:no-model"`
  travels into the receipt and the banner says in plain words that the reply is canned — a demo that
  lets a reader believe a model answered would be a lie told by the component whose product is
  provenance. Also: the OpenAI client is now imported lazily, so `--demo` needs nothing beyond this
  package, and both `load_config()` and the missing-key path point at the demo instead of dead-ending.
  Guarded by `tests/test_demo.py` (empty `HOME`, no key in the environment, banner labels the fixture,
  and `--demo` never reaches the config loader). Suite 197.
- **`tests/test_packaging.py`** — a guard that console scripts only import declared dependencies, plus
  four import-hygiene checks (no `sys.path` mutation, no bare sibling imports, no directory/module
  name collision, `foundry` resolves to a package). Each was run RED against the pre-fix tree.

- **Deterministic evidence-conflict detection and judge-lane routing.** `foundry/conflict.py`
  produces a routing signal from a token-level diff between sources — deliberately not a
  model, so the decision is reproducible and the receipt can say why a case was routed.
  `routing.cedar` gains a `judge_conflict` pool plus a `permit` for detected conflicts and a
  `forbid` preventing any general pool from handling one. `routing.schema` declares
  `evidence_conflict`, `evidence_conflict_kind` and `evidence_source_count`, and declares
  the consent/override attributes policies 5 and 6 have referenced since 2026-09-03.
  Measured on the 40 `R_pair` arms: **40 of 40 flagged — 30 numeric, 8 unit, 2 prose.** Only
  the 2 prose conflicts need a model; the rest are arithmetic. A numeric conflict is answerable
  by inspection (two sources give different values for the same quantity), a unit conflict is
  answerable once both are converted to a per-day basis, and in both cases the verdict is
  REFUSAL with no model in the loop.

- **`foundry/units.py` — unit-divergence detection.** Added after the diagnostic judge lane
  missed 2 of the 4 `unit_swap` arms while answering with correct-looking labels: its
  explanation payload showed it treating "11.7M b/d" as matching "11.7M barrels per week", a
  factor of seven. The module parses magnitude + unit, converts volume rates to per-day, and
  reports divergence with the factor. It deliberately does NOT flag a bare volume against a
  volume rate — a stock and a flow are different quantities, not a unit error.

  Context: on the null-arm v2 set a gpt-oss-120b with a generic prompt scored the
  conflicting-sources family **13 of 40**; a 35B MoE with an explicit conflict rule scored
  **38 of 40**. The failure was the prompt, not the model — and three quarters of the family
  turns out not to need a model at all.

- **Conflict detection wired into the request path.** Found on 2026-11-04 that the detector,
  the Cedar policy and 22 tests all existed and **nothing in the running application ever called
  any of them** — the feature was a library plus a test suite, not a route. `RoutedChatRequest`
  gains an optional `evidence` field; `/routed-chat` runs the detector *before* `cedar_route`,
  sets `evidence_conflict` / `_kind` / `_source_count` for the policy, and short-circuits an
  arithmetic conflict (numeric or unit) to `REFUSAL` **without a model call**, recording the
  decision and its detail in the ledger. A prose conflict flags the context and lets Cedar route
  it to the judge lane. `tests/test_conflict_routing_wired.py` exercises the HTTP handler so the
  gap cannot silently reopen, including a fixture that fails the test if a model is reached.

- `tests/conftest.py` — retrieval-layer stubs (`qdrant_client`, `sentence_transformers`) applied
  suite-wide. They previously lived in one test file, which made `test_foundry.py` pass only
  when that file happened to be collected first; run alone it errored on missing imports. Test
  results should not depend on collection order.

- `tests/test_units.py` — 13 tests over unit-divergence detection, both directions.

### Fixed

- **The key store's fallback invented an empty database instead of failing.** `foundry_db.DB_PATH` fell
  back to `~/helix/keys/foundry_keys.db` when `FOUNDRY_KEYS_DB` was unset — a directory nothing in the
  deployment creates. So a bare-metal run did not error: it opened *and created* a fresh empty store,
  in which every issued key reads as invalid, and the operator would mint new keys against a file
  nothing else was using. The default is now `~/.helix/foundry_keys.db`, the same relative path the
  container uses under the foundry user's home, so the two cannot silently diverge; an empty
  `FOUNDRY_KEYS_DB=` falls back the same way rather than resolving to the current directory.
  `foundry_auth.py`'s docstring carried the same stale path and is corrected.
- **Three stale key stores found on the estate, parked, not deleted.** One key each, dated 2026-06-30
  and 2026-07-15, all mode `0644`: `~/helix/keys/foundry_keys.db` and `~/helix/keys/foundry_keys.db.broken`
  on helixclaw, and `/mnt/workdisk/foundry/foundry_keys.db.broken` beside the *live* store on core. All
  three are now under `parked/` at `0600` with their dates in the filename. Keys are stored as SHA-256
  hashes, so a read of a stale store yields no usable key — this is a permissions defect, not a breach.
  The live store (11 keys, `0600`) was not touched. Recorded in `foundry/TODO_SECRET_MANAGEMENT.md`,
  which also gained the layout and which of its own four gates are now partly closed.
- **`tests/test_key_store_path.py`** guards the default: reloads the module with the variable absent,
  set and empty, and fails if the legacy `helix/keys` path returns. Suite 200.

- **The package's import layer was resolving two names for one thing, and CI could not collect
  the suite because of it.** `pytest tests/` — the invocation in `.github/workflows/test.yml` —
  failed with `ModuleNotFoundError: No module named 'foundry.units'; 'foundry' is not a package`,
  while `python -m pytest tests/` passed. The difference is that `-m` puts the current directory on
  `sys.path` and the console script does not, so the suite's result depended on how it was
  invoked. Behind that: **(a)** `foundry/` had no `__init__.py`, so `import foundry` meant the
  application module `foundry/foundry.py` or the directory's namespace package depending on import
  order; **(b)** four modules imported siblings as bare top-level names (`import units`,
  `from conflict import …`, `from foundry_auth import …`, `from foundry_db import …`), which only
  resolve when the file's own directory is on the path; **(c)** `conflict.py` performed a
  `sys.path.insert()` at import time to arrange exactly that, mutating global import state as a
  side effect of importing a pure-function module; **(d)** `tests/test_foundry.py` inserted
  `foundry/` on `sys.path` at module scope, which is what made the bare name resolve for every
  test file collected after it. Fixed by making `foundry` a real package (empty `__init__.py`,
  documented), converting all four sibling imports to relative ones, deleting the `sys.path`
  insert, importing the app as `foundry.foundry` in the tests, and pinning the resolution from
  configuration: `[tool.pytest.ini_options] pythonpath = ["."]`, so both invocations now agree.
  **CI's exact command passes: 194 tests, zero collection errors.**
- **`foundry/Dockerfile` ran the module as a script.** `WORKDIR /app/foundry` +
  `CMD ["python3","foundry.py","8800"]` depended on the script's own directory being on
  `sys.path` — the same accident as (b) above, and incompatible with relative imports. Now
  `WORKDIR /app` and `CMD ["python3","-m","foundry.foundry","8800"]`, which is also the import the
  test suite exercises. `foundry/README.md` updated to match, and to say plainly that the old form
  still happens to work and is no longer supported.
- **Undeclared dependencies that only worked by luck.** `pydantic` was imported directly by
  `widget/api.py` and `foundry/foundry.py` and declared in no extra — it arrived transitively with
  fastapi, so a fastapi release that narrowed it would have broken both files with no change here.
  Now declared in `[widget]`. Separately, the research trees (`oxford/`, `spacetime/`, `research/`,
  `CORE/plop-bridge/`) import numpy, matplotlib, pandas, scipy, numba and pyyaml in 20+ files and
  declared them nowhere, so `pip install -e ".[dev,widget]"` could not run any of it; there is now
  a `[research]` extra. **With that extra installed, `CORE/plop-bridge/tests` collects — before
  this pass its 11 collection errors were `No module named 'numpy'`, not a path problem, and a
  conftest.py written on the assumption that it WAS a path problem was deleted rather than
  shipped.**
- **`e2e_merkle_test.py` only ran from the repository root.** `sys.path.insert(0, "src")` is
  relative to the current directory; invoked by absolute path it failed with ImportError. Now
  derived from `__file__`, and verified by running it from `/tmp`.
- **`tests/test_packaging.py` grew four import-hygiene checks** so none of the above can return:
  no `sys.path` mutation in shipped code (matched on the callee and resolved through `import sys as
  _sys` aliases — the first version keyed on the argument text and missed the actual hack), no bare
  sibling imports, no directory/module name collision without `__init__.py`, and `import foundry`
  must resolve to a package. Each was run against the pre-fix tree to prove it fires.
- **The two commands the README advertises did not work on the install the README gives.**
  `helix-chat` does `from openai import OpenAI` at module scope, while `openai` was declared
  only in the `[widget]` extra — so `pip install helix-adapter` then `helix-chat` (the documented
  first run) raised `ModuleNotFoundError: No module named 'openai'`. Invisible in development
  because every dev environment has `openai`; total for a new user. `openai` is now a core
  dependency, and `helix-chat` fails as a sentence rather than a traceback if it is ever absent
  again. **This is the first item of the retail refocus: the barrier is not the concepts, it is
  the first command.**
- **`tests/test_packaging.py` — a guard that console scripts only import declared
  dependencies.** Written before the fix and run against it: it fails on the pre-fix tree, naming
  the script, the file and the undeclared module. It reads `pyproject.toml` and the modules by
  AST and imports nothing, so a rich local environment cannot make it pass. Module-level
  `try`/`if` bodies are descended into, so wrapping an import in a friendly error message cannot
  hide it from the check.
- **The privacy-consent gate denied callers who had given consent.** The permit required
  *both* `is_anonymized` and `has_consent` to be present before evaluating the disjunction,
  so `has_consent: true` with no `is_anonymized` key was refused. The gate failed closed on
  consent — the one direction it must never fail. It now admits if *either* flag is
  present-and-true.
- **The same gate failed OPEN on absent flags.** The forbid dereferenced
  `context.is_anonymized` before checking presence; Cedar errors on an absent attribute and
  a policy whose condition errors is skipped, so the forbid never fired on the case its own
  comment names ("absent consent flag + absent anonymization flag = deny"). It now denies
  unless one flag is present *and* true.
- **Neither defect had any test.** The 12 existing tests covered routing, not the consent
  gate, which is why both survived. Caught by behavioural probing, not by reading the file.
- **Docstring counts in `conflict.py` corrected.** The first draft claimed "20 differ in
  their numbers, 18 carry identical numbers, 2 have no numbers in one source". Those came
  from a set-comparison that normalised away unit suffixes, so `19.3M` and `19.3B` compared
  equal. The measured split is 30 numeric / 10 prose. The module's own definition of
  "numeric" contradicted its own count.

### Note

- The claim that the missing schema declarations caused the whole policy file to be rejected
  — and therefore that the consent gate "never actually ran" — was tested and is **not**
  what happened. Loading `routing.cedar` against the previous schema returns
  `validation_error = None`; the file loads and policies 5–7 evaluate. The real load failure
  was `resource in [...]`, invalid in cedar-python 0.1.4, which policy 5 already documents.

## [1.7.5] — 2026-08-10

### Added / Changed

- **Documentation alignment release.** New component docs: `docs/CORE_PLOP.md`
  (PLOP bridge v1.0.10), `docs/PQC_ENGINE.md` (Hybrid Topological PQC
  Engine — validated, benchmarked, DOI'd), `docs/SPACETIME.md` (constitutional
  topological gravity — four validated campaigns).
- **Components documented, artifacts on main.** The component directories
  (`PQC-Engine/`, `spacetime/`, `oxford/`, `research/`, `docs/schemas/`,
  `docs/rfc/`) live on `main` (PR #23) and arrive on `build-dev` at the
  next main merge; this release aligns the documentation with them.
- **README / ARCHITECTURE** now index the physical layer and research
  components. `pyproject.toml` → 1.7.5.
- No public API surface or constitutional prompt invariant changes.

---

## [1.7.4] — 2026-07-10

### Added / Changed

- **v1.7.4 spec alignment.** Package now references the canonical Helix-TTD Technical Architecture & Evidence-by-Design Specification v1.7.4 (Zenodo record 21270562).
- Added `RELEASE_NOTES_1.7.4.md` and updated README, pyproject.toml to 1.7.4.
- **Receipt Schema Stability (critical hardening).** `cedar_route()` and all routing surfaces (routed-chat, session start/send, ledgers, meta) now return categorical `decision`, `matched_policy`, and `policy_version` alongside `policy_hash`. Enables human-auditable routing decisions without weakening cryptographic receipts. See Shape Bureau Vector 1.
- **Receipt Canonicalization Spec v1.0 (Vector 5).** Full implementation of deterministic canonical form for all receipts before hashing: lex-sorted keys, NFC strings, zero whitespace, floats as fixed-precision strings, RFC3339-nano timestamps. `canonical_version: "1.0"` added to JointReceipt and basic receipts. `receipt_hash_bytes()` and `canonicalize()` now enforce the spec. Eliminates cross-platform hash drift. Migration: pre-1.7.4 receipts valid without the field.
- **Verification wired into Stores/Exports.** `verify_receipt()` is now called automatically during `save()` (disk-writes) and `export_session()` (JSON/JSONL network exports) in both store implementations. `get_session()` now verifies once per process lifetime per session (cached in memory afterward) to detect at-rest tampering. This turns the custody layer into an active automated daemon.
- Initial integration of Shape Bureau hardening roadmap items (receipt schema enrichment, canonical serialization groundwork) from the v1.7.4 spec drop.

### Fixed (WIP, 2026-07-10 post-merge — test suite hardening & misc catches)

- **Critical: `foundry.py` had a syntax error on main.** `cedar_route()`'s
  docstring was missing its closing `"""`, swallowing ~140 lines of real
  routing logic into an inert string literal — the entire file failed to
  parse. Not deployed (helix2vm2's live server was unaffected), but broken
  on `main`. Fixed with the closing quote restored.
- **Closed the test-coverage gap that let it ship.** `foundry.py` had zero
  test coverage (it's a standalone script, outside pytest's default
  collection) and there was no CI workflow running `pytest` at all —
  only lint (ruff+black) existed, and it *did* correctly fail on this
  commit, but the PR merged anyway. Added `tests/test_foundry_syntax.py`
  (zero-dependency AST-parse + config validation, runs everywhere) and
  `tests/test_foundry.py` (functional tests behind an `importorskip` for
  the `widget` extra), plus a new `.github/workflows/test.yml`.
- **Missing `requires-python` constraint.** `pyproject.toml` claimed
  3.10/3.11/3.12 support via classifiers but had no `requires-python` at
  all. Verified all 3 published `cedar_python` versions (a required dep)
  need ≥3.12 — the package was never actually installable below that.
  Added `requires-python = ">=3.12"`, trimmed classifiers, bumped
  black/ruff `target-version` to `py312`, fixed both CI workflows to
  match (the new test workflow initially failed for exactly this reason).
- Cleaned up pre-existing lint failures inherited from the build-dev
  merge itself (long lines, an unused import, a duplicate import).
  Independently re-verified the two new canonicalization test vectors'
  hashes by hand before suppressing their necessarily-long lines.

### Notes

- Core behavior (Duck Gate, Cedar Gate, receipts, sessions) unchanged.
- See the full whitepaper, roadmap, and RFCs in the Zenodo deposit and local `archive/zenodo-21270562-v1.7.4/`.

---

## [1.7.3] — 2026-07-06

### Fixed

- **Cedar routing: all 5 policies now reachable (previously 2 of 5).**
  `action_type` (Cedar's adversarial/structured-output trigger) was being
  fed from `req.action`, a field with a completely different vocabulary —
  the two never overlapped, so the adversarial-pool policy was dead code
  reachable only in unit tests. Added a genuine, separate `action_type`
  field to `RoutedChatRequest`/`SessionStartRequest`. `cedar_route()` also
  now drops `None`-valued context fields before evaluation. All 5 policies
  verified live against the running qwen-intl deployment.
- **Sovereign pool model swap.** `qwen-long` doesn't exist on the
  DashScope International account; `qwen-mt-plus` rejects `system`-role
  messages (incompatible with Helix's adapter). Replaced with
  `qwen-flash`, verified with a live system+user message pair.
- **Constitutional prompt: γ/drift conflation removed from the prompt
  content itself**, not just docs/dashboard (which 1.7.1 already fixed).
  Rules 4.5 and 7 in `prompt.py` still used γ and "drift" in contexts
  that are actually about marker coverage. Wording only, no behavior
  change.
- **PyPI author metadata.** Split `authors`/`maintainers` in
  `pyproject.toml` so PyPI displays Author correctly (was blank due to a
  PEP 621 name+email collapse into `Author-email` only).

### Added

- **RFC 0004: Cedar Model Routing** — documents Foundry's model-routing
  Cedar policy layer as a system distinct from RFC 0003's action-gating
  Cedar Gate.
- **Dev onboarding deck replaced (PDF → HTML)** — the PDF had a
  fabricated "Drift Telemetry" taxonomy and a missing `[CONCLUSION]`
  marker; the HTML version fixes both plus one more gap found in review
  (an incomplete Four Invariants slide).

## [1.7.2] — 2026-07-05

### Added

- **Glyph epistemic markers — multilingual audit cue.** Each of the five
  epistemic markers now carries a fixed glyph (`[FACT]`=✅, `[REASONED]`=🔗,
  `[HYPOTHESIS]`=🧪, `[UNCERTAIN]`=❓, `[CONCLUSION]`=🏁) as a
  language-independent visual audit cue, paired with the bracketed label
  rather than replacing it — `✅[FACT]` in English, `✅[事实]` in Chinese.
  The parser keys off the glyph only; bracket content is an unvalidated
  human-readable gloss in any language. Legacy pure-English `[FACT]` (no
  glyph) remains fully valid for English claims. For non-English claims,
  glyph pairing is now required and enforced — `check_glyph_pairing()`
  (lightweight, dependency-free Unicode-script heuristic) flags any
  non-Latin-script claim that used a bare bracket marker instead of
  pairing its glyph, wired into `validate_response()` alongside every
  other marker compliance rule. No API/schema changes — `drift_score`,
  `drift_tier`, and the receipt shape are unaffected.

## [1.7.1] — 2026-07-03

### Fixed

- **Foundry session mode always failed on the first message.** `/session/start`
  built a `HelixSession` in memory and discarded it, returning only the
  `session_id`. `/session/{id}/send` then unconditionally resumed from the
  receipt store, which has no turns yet on message 1 — every new session
  404'd with "No session found" before it could send anything. `build_session()`
  now only resumes when the store actually has prior turns for that session id;
  otherwise it builds fresh under the pre-assigned id.

### Changed

- **Foundry dashboard: relabeled the marker-completeness score away from
  "drift"/γ.** `compute_drift()`'s output (fraction of response text without
  an epistemic marker) reused the "drift" name, the γ symbol, and a 0.17
  threshold borrowed from the unrelated constitutional tolerance measure —
  a plain conversational reply with no markers would max out and show as
  "drift detected — red" even though nothing was constitutionally wrong.
  The `/routed-chat/`, `/sessions/`, and `/audit/` pages now show "marker
  coverage" (or "text coverage" on the audit page, to avoid colliding with
  its existing statement-based `Coverage` stat) as a percentage, with its
  own color thresholds. The Cedar routing-sensitivity selector is relabeled
  "routing tolerance" instead of "drift tol." — a different concept that
  happened to share the word. No API/schema changes: `drift_score`,
  `drift_tier`, `drift_tolerance`, and `DriftThreshold` are unchanged.

- **Docs: carried the same disambiguation through `THEORY.md`, `ARCHITECTURE.md`,
  `README.md`, `QUICKSTART.md`, `foundry/README.md`, `SECURITY.md`,
  `CONTRIBUTING.md`, `examples/README.md`, and both Cedar RFCs.** Turned up two
  more collisions on top of the Foundry dashboard's: `THEORY.md` formally
  claimed Duck Gate computes "the γ-drift score" as a direct implementation of
  the theoretical $\delta$ in the Helix Stability Function — reworded to a
  proxy relationship, not an identity. RFC 0002 (draft, unshipped) proposed a
  *third*, mathematically unrelated attention-entropy metric that also
  claimed the name γ and the same 0.10/0.17 thresholds — renamed to κ
  ("attention dispersion") throughout. `drift_score`/`drift_tier`/
  `DriftThreshold`/`compute_drift()` are still unchanged; only prose,
  symbols, and RFC 0002's proposed (not-yet-shipped) metric name changed.

---

## [1.7.0] — 2026-07-02

### Summary

Security hardening pass (Fable 5 audit). Keys are now hashed at rest in the Foundry
key store — existing key databases must be re-issued after upgrading. Tenant isolation
closes cross-node IDOR on sessions and ledger. Rate limiter no longer trusts
`X-Forwarded-For` unless `HELIX_TRUST_PROXY` is set. Widget API gains optional auth
gate and CORS allowlist; open-proxy path over paid model credits closed.

**Upgrade note:** Run `foundry_keygen.py --node <name>` for each node after upgrading.
Old plaintext key hashes will not match the new SHA-256 lookup — no migration path
(keys are unrecoverable by design).

### Changed

- **Foundry: API keys hashed at rest** — `foundry_db.hash_key()` (SHA-256); `foundry_keygen`
  stores the hash and shows plaintext once on generation. `foundry_auth.require_key` hashes
  the presented key to look it up and never returns key material.

- **Foundry: Session and ledger tenant isolation** — all `/session/*` endpoints enforce
  per-node ownership via `_assert_session_access` (mismatch → 404, non-enumerable).
  `/sessions` and both `/ledger` endpoints are scoped to the calling node.
  Sessions and ledger entries now record `node_id` at creation.

- **Foundry: Rate limiter trust-proxy fix** — `X-Forwarded-For` only trusted when
  `HELIX_TRUST_PROXY=1` is set; defaults to socket IP. Stale rate-limit buckets are
  evicted on each request, preventing unbounded memory growth.

- **Widget: CORS allowlist** — wildcard `*` removed. Opt-in via `HELIX_CORS_ORIGINS`
  (comma-separated). Defaults to no CORS headers (same-origin page).

- **Widget: Optional auth gate** — `HELIX_WIDGET_API_KEY` enables key gating on
  `/api/chat`, `/api/compare`, and `/v1/chat/completions`. Left unset, local demo
  behavior is unchanged.

- **Widget: Constant-time bypass key** — `hmac.compare_digest` replaces `==`; header-only
  (query-param path that leaked into logs removed). Dead `{{COMPARE_BYPASS_KEY}}`
  template substitution removed. `chr()`-obfuscated env-var name removed.

---

## [1.6.0] — 2026-06-30

### Summary

Dual tamper-evidence architecture: `chain_hash` (linear sequence integrity) plus an
append-only Merkle tree (membership proofs). Every session receipt now carries a
`merkle_root` sealing the tree state at that turn. Historical roots are immutable —
old proofs remain valid after new receipts are added. Foundry gains full session
management UI with inline Merkle proof viewer. CI enforced with ruff + black.
141 tests passing.

### Added

- **`MerkleTree`** (`src/helix_adapter/merkle.py`) — append-only binary Merkle tree
  over session receipt hashes. Duplicate-last padding (Bitcoin standard). Historical
  roots stored per-turn so any prior state can be proved without rewriting the tree.
  - `append(leaf_hash)` — add receipt hash, return new root
  - `root_at(turn)` — root after exactly N receipts (immutable once written)
  - `proof(turn)` — sibling path for inclusion proof against `root_at(turn)`
  - `verify(leaf, proof, root)` — static; no tree instance required
  - `from_leaves(hashes)` — reconstruct tree from stored receipt hashes (for resume)

- **`merkle_root` on `JointReceipt`** — each receipt carries the Merkle root at
  its turn. Chain hash catches sequence tampering; Merkle root catches structural
  reordering. Receipts pre-dating 1.6.0 carry `merkle_root=None`.

- **`HelixSession` Merkle methods** — `merkle_root` property, `merkle_proof(turn)`,
  `merkle_all_roots()`. Tree initialized fresh and rebuilt from stored receipt hashes
  on `resume()`.

- **`HelixSession.merkle_consistency_check()`** — 3-layer integrity validation:
  (1) chain hash recomputed from stored receipts, (2) Merkle tree rebuilt and root
  compared, (3) each receipt's stored `merkle_root` cross-checked against the rebuilt
  tree root at that turn. Returns `True` if all layers pass.

- **Foundry session endpoints** — full session lifecycle over HTTP:
  `POST /session/start`, `POST /session/{id}/send`, `GET /session/{id}`,
  `GET /session/{id}/export`, `DELETE /session/{id}`, `GET /sessions`.
  Cedar routes on start, model locked for session lifetime.

- **Foundry `GET /session/{id}/merkle`** — current root, leaf count, all historical
  roots indexed by turn.

- **Foundry `GET /session/{id}/merkle/{turn}`** — inclusion proof for a specific
  turn with inline `valid: bool` verification result.

- **Foundry Sessions page** (`/sessions/`) — table of active receipt chains with
  running drift per session, per-receipt detail view, Merkle root display, and
  clickable proof viewer per receipt.

- **Routed Chat session mode** — toggle in UI starts a Cedar-routed session on first
  send, subsequent sends route to committed model. Badge shows session ID prefix,
  model, turn number, and chain hash prefix. "End Session" deletes and resets.

- **`/health` session stats** — `session_count` and `total_session_turns` added.

- **`e2e_merkle_test.py`** — 22-check end-to-end test: session creation, chain hash,
  merkle_root per receipt, proof verification across all turns, historical roots,
  consistency check, resume with continued sends, tamper detection on leaf and proof.
  No API keys required (mock model_fn).

- **CI: `.github/workflows/lint.yml`** — ruff + black enforced on push to
  `main`/`spider-dev`/`helix-dev` and on all PRs to `main`.

### Fixed

- **Foundry Mistral `max_tokens`** — `build_adapter()` and `build_session()` were
  sending `max_completion_tokens` to Mistral-Large-3, which returns 422. Branch now
  excludes Mistral deployments from the Azure `max_completion_tokens` path.

---

## [1.5.0] — 2026-06-29

### Summary

Multi-turn session architecture. `HelixSession` replaces per-call `HelixAdapter` usage
for conversational workloads. Receipts are now chained across turns into a tamper-evident
chain — modifying any prior receipt breaks all subsequent chain hashes. Pluggable store
layer: in-memory default or SQLite WAL-mode persistence with cross-restart session resume.
Cedar and Duck Gate co-sealed per turn in `JointReceipt`. 81 new tests. No breaking
changes to `HelixAdapter` or existing integrations.

### Added

- **`HelixSession`** (`src/helix_adapter/session.py`) — multi-turn constitutional
  session host. Manages conversation context window, per-turn receipt generation,
  and session lifecycle (`send`, `clear`, `delete`, `export`, `running_drift`).
  Context manager protocol supported.

- **`HelixSession.resume()`** — classmethod to reload a prior session from store,
  rebuilding the full conversation context window from stored receipts and restoring
  chain continuity.

- **`JointReceipt`** — dataclass co-sealing Duck Gate (drift score, claims) and Cedar
  Gate (action decision, policy hash) in a single tamper-evident record per turn.
  Fields: `exchange_id`, `session_id`, `turn`, `timestamp`, `model`, `user_message`,
  `assistant_response`, `claims`, `drift_score`, `drift_tier`, `drift_method`,
  `cedar_action`, `cedar_authorized`, `cedar_policy_hash`, `cedar_reason`,
  `cedar_status`, `hash`, `chain_hash`.

- **`chain_hash`** — tamper-evident chain linking all receipts in a session.
  Computed as `sha256(hex(prev_chain_hash) + hex(this_hash))`. Turn 0 seeds
  with empty string. Breaks on any modification to prior receipt history.

- **`MerkleTree`** (`src/helix_adapter/merkle.py`) — append-only binary Merkle
  tree over receipt hashes. Duplicate-last padding (Bitcoin standard). Provides
  `append()`, `root_at(turn)` for historical roots, `proof(turn)` for inclusion
  proofs, and static `verify()` for standalone verification without a tree instance.

- **`merkle_root` on `JointReceipt`** — each receipt now carries the Merkle root
  at its turn, enabling dual tamper evidence: chain_hash detects linear tampering,
  Merkle detects structural reordering.

- **HelixSession Merkle methods** — `session.merkle_root` property, `merkle_proof(turn)`
  for inclusion proofs, `merkle_all_roots()` for full root history. Tree is persisted
  alongside receipts and rebuilt on `resume()`.

- **`tests/test_merkle.py`** — 10-test suite covering single/multi-leaf trees,
  historical roots, inclusion proofs and verification, tamper detection, reconstruction
  from leaf list, and edge cases (empty tree, out-of-range proof).

- **`DriftThreshold`** — configurable dataclass (`green`, `yellow`, `red` float
  thresholds) with `tier(score)` method. Defaults match v1.4 thresholds. Pass
  per-deployment instances to `HelixSession` for tuned tolerance.

- **`InMemoryReceiptStore`** (`src/helix_adapter/store.py`) — default store, no
  persistence. Full `ReceiptStore` ABC contract: `save`, `get_session`,
  `list_sessions`, `delete_session`, `export_session`.

- **`SQLiteReceiptStore`** — WAL-mode persistent store. Auto-creates `~/.helix/sessions.db`
  (path configurable). Schema: `receipts` table with indexed `(session_id, turn)`.
  Survives process restarts; sessions resumable across instances.

- **`ReceiptStore` ABC** — abstract base class defining the store interface. Custom
  stores (Redis, Postgres, etc.) implement four methods.

- **`tests/test_session.py`** — 81-test suite covering `DriftThreshold` boundaries,
  both store implementations and their shared interface contract (parametrized),
  `HelixSession` core behavior, chain hash integrity and tamper detection,
  session lifecycle, `resume`, `JointReceipt` structure, context manager protocol,
  and public API regression.

- **`QUICKSTART.md`** — dedicated FastAPI quickstart. Full working API with session
  endpoints, curl examples, session resume across restarts, all lifecycle endpoints,
  API key auth, DeepSeek / Claude / Ollama backend swap examples, systemd unit,
  and receipt schema reference.

- **`assets/helix-adapter-logo.jpg`** — project logo added to repo, inserted into
  README header.

### Changed

- **`cedar_python` promoted to core dependency** — moved from `[project.optional-dependencies]`
  to `[project.dependencies]` in `pyproject.toml`. `pip install helix-adapter` now
  includes Cedar automatically.

- **`.gitignore`** — added `*.db`, `*.db-shm`, `*.db-wal`, `foundry/foundry-ledger.jsonl`

- **`__init__.py`** — exports `HelixSession`, `JointReceipt`, `DriftThreshold`,
  `InMemoryReceiptStore`, `SQLiteReceiptStore`.

- **`README.md`** — rewritten as standard project landing page: architecture flow
  diagram, install, single-turn and multi-turn usage, markers table, drift thresholds,
  CLI, receipt format, Cedar, Foundry, hardening. FastAPI section now links to
  QUICKSTART. Logo in header.

- **Drift threshold tables** (README + QUICKSTART) — boundary notation updated from
  `0.00–0.09` to `0.00–<0.10` with explicit note that boundaries are exclusive,
  matching `DriftThreshold.tier()` behaviour. Corrects potential misreading in
  regulatory contexts.

- **`chain_hash` spec** — clarified in both README receipt table and QUICKSTART
  receipt schema as hex-string concatenation (`sha256(hex(prev) + hex(this))`),
  not byte concatenation. External verifiers require this distinction.

### Fixed

- **QUICKSTART Foundry import** — `from foundry.foundry_auth import require_key`
  replaced with `sys.path.insert(0, "foundry"); from foundry_auth import require_key`.
  `foundry/` has no `__init__.py`; the original import raised `ModuleNotFoundError`.

---

## [1.4.0] — 2026-06-26

### Summary

Cedar Gate base layer cohesion pass. All Cedar integration code now runs correctly
against `cedar-python 0.1.4`. Hooks extracted to their own module. Schema and
policy files corrected throughout. Adapter Cedar wiring solidified. 49/49 tests
passing with all Cedar tests active (none skipping).

### Added

- `src/helix_adapter/cedar/hooks.py` — `PreToolUseHook` and `PostToolUseHook`
  extracted to dedicated module; `adapter.py` imports from `cedar.hooks` as intended
- `HelixSecurityViolation` exception in `adapter.py` — raised when Cedar denies
  a tool call registered via `register_tool`
- `register_tool` decorator on `HelixAdapter` — wraps tool functions with automatic
  Cedar pre/post hooks when a `cedar_policy` is configured
- `CedarGate` backward-compatible wrapper class in `policy.py`
- `ActionReceipt` dataclass exported from `cedar.__init__`
- `generate_schema_from_tools()` auto-declares `Environment` entity when
  `include_governance=True` (required by governance namespace)
- API endpoint allowlist in `helix.policy` — HTTPS-only, named hosts
  (api.github.com, pypi.org, helix.openai.azure.com, reef.helixprojectai.com)
- `/home/agent/work/*` added to file operation permit paths
- Dangerous bash command blocking via context pattern match
  (`*rm -rf*`, `*shutdown*`, `*reboot*`)
- `write_file` forbid rules for `/etc/*` and `*.env` paths
- `CHANGELOG.md` (this file)

### Fixed

**Cedar Python API (`policy.py`):**
- `PolicySet.from_str()` → `Policy.from_str(raw, id='pN') + ps.add()` loop
  (`PolicySet.from_str` does not exist in cedar-python 0.1.4)
- `Schema.from_str()` → `Schema.from_cedarschema(text)`
- `ps.validate(schema)` → `schema.validate_policyset(ps)`
- `Evaluator` class → `Authorizer` (`Evaluator` does not exist)
- `result.is_allowed()` → `result.allowed` (bool property, not method)
- Float context values now encoded as Cedar decimal extension:
  `{"__extn": {"fn": "decimal", "arg": "0.1700"}}` (raw Python floats
  cause type errors in decimal comparisons)
- `auth.add_entity()` calls added for principal, action, and resource entities
- Policy splitter regex changed from comment-stripping (`re.sub`) to
  line-start anchor (`(?m)(?=^[ \t]*(?:permit|forbid)\s*\()`) — the old
  approach destroyed `https://` URLs inside string literals

**Cedar Schema Language (`helix.schema`, `schema.py`):**
- `entity X in [Principal]` / `entity X in [Resource]` → `entity X;`
  (`Principal` and `Resource` are not defined Cedar entity types)
- `Decimal` → `decimal` (Cedar schema type names are case-sensitive)
- `Boolean` → `Bool`
- Context block moved inside `appliesTo`:
  `action "X" appliesTo { principal: [...], resource: [...], context: { ... } }`
- Action names quoted: `action "respond"` not `action respond`
- `SchemaBuilder.add_action()` now produces correct context-inside-appliesTo layout
- `_governance_section()` corrected with same fixes
- `HELIX_SCHEMA` / `HELIX_BASE_SCHEMA` rewritten throughout

**Cedar Policy Language (`helix.policy`):**
- Full namespace prefix restored on all action references:
  `Helix::Action::"bash"`, `Helix_Governance::Action::"respond"`
- `context.drift_score < decimal("0.17")` → `context.drift_score.lessThan(decimal("0.17"))`
  (Cedar `<` operator does not work on `decimal` type; use extension method)
- `action in [Action::"bash:rm -rf", ...]` → per-action `forbid` rules
  (Cedar does not support string-set membership on actions)
- `resource.path like "..."` → `context has path && context.path like "..."`
  (entity attributes are empty; path is in evaluation context)

**`cedar/__init__.py`:**
- Imports updated to pull from correct modules (`policy`, `hooks`, `schema`)
- Orphaned `_load_policy_set(self, policy_text)` function removed
  (had `self` parameter at module scope — was a no-op and a mistake)

**`adapter.py`:**
- `Action::"name"` → `Helix::Action::"name"` in `register_tool` tool_call dict
- `Resource::"default"` → `Helix::Environment::"default"`

### Changed

- `helix.schema` dual-namespace structure preserved and corrected:
  `Helix` namespace for actions, `Helix_Governance` namespace for `respond`
- Cedar tests no longer skip — all 34 Cedar tests active, 49/49 total passing
- `ARCHITECTURE.md`: Cedar Dual-Gate section updated from `v1.3 preview` to `v1.4`

---

## [1.3.0] — 2026-06-01

### Summary

Cedar Policy Gate introduced (RFC 0003). Helix Foundry added. Duck Gate + Cedar
Gate dual-gate architecture established. 34 Cedar tests added, 49 total.

### Added

- Cedar policy gate (`helix_adapter/cedar/`) — CNCF Cedar integration for
  deterministic action governance
- `CedarPolicy` class with fail-closed default, schema validation, tamper-evident
  action receipts
- `helix.policy` and `helix.schema` — base dual-gate policy and schema files
- `tests/test_cedar.py` — 34-test Cedar suite covering all gate paths
- Helix Foundry (`foundry/`) — Cedar-routed multi-model inference pool with
  `/route-chat/` and `/audit/` endpoints
- Cedar routing schema (`foundry/routing.cedar`, `foundry/routing.schema`)
- `foundry/foundry.py` — FastAPI app with rate limiting, ledger, dashboard
- RFC 0003 documentation

### Changed

- README Cedar section updated to reflect live (not preview) status
- Contributors section added

---

## [1.2.0] — 2026-05-22

### Summary

TEL v2 live delivery. First Spider→Bess inter-node transmission. Session
continuity bug fixed. Azure keys rolled.

### Added

- TEL v2 pipeline (`tests/test_v12_pipeline.py`) — 4 constitutional robustness
  tests: determinism, authority spoofing, drift blind spots, sentence label fusion
- `compute_running_drift()` helper

### Fixed

- Session receipt chaining bug
- Azure API key rotation

---

## [1.1.0] — 2026-05-20

### Summary

Initial multi-model support, drift detection methods, marker extraction hardening.

### Added

- `drift_method` parameter on `HelixAdapter` (`char`, `token`, `semantic`)
- `detect_nonstandard_markers()` for audit use cases
- `validate_response()` convenience wrapper

---

## [1.0.0] — 2026-05-01

### Summary

Initial release. Constitutional wrapper, epistemic markers, receipt generation,
drift detection.

### Added

- `HelixAdapter` — constitutional wrapper for any model function
- `CONSTITUTIONAL_PROMPT` and `MARKERS` constants
- `extract_claims()` — marker-tagged claim extraction
- `make_receipt()` — tamper-evident session receipt generation
- `compute_drift()` — response drift scoring
- `tests/test_basic.py` — baseline test suite
