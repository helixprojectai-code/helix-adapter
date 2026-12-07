# helix-adapter 2.0.4 — the source distribution can run its own tests

**Scope: one packaging defect and the test hygiene it exposed. No library code changed.** The wheel is
functionally identical to 2.0.3 — if you install wheels only, this release does not touch you.

## Fixed — the sdist shipped tests without their fixtures

The source distribution carried almost all of `tests/` and not the file those tests need:

| | 2.0.3 sdist | 2.0.4 sdist |
|---|---|---|
| `.py` files under `tests/` | 52 (no `conftest.py`) | 53 (all of them) |
| `tests/fixtures/*` | absent | present |
| a fresh install, then `pytest tests/` | 10 errors: `fixture 'plane_sandbox' not found` | runs |

`tests/conftest.py` holds the `plane_sandbox` fixture ten tests in `test_goose_mcp.py` use, and it was in
neither artefact. `MANIFEST.in` now takes the whole tests tree — `recursive-include tests *.py *.json *.md
*.cedar *.schema *.txt` — because a fixture's data file is as much a part of the suite as the module that
reads it. A suite that ships without its fixtures is the same defect as a module that ships without the data
it loads: the tests are there, and they cannot run.

## Fixed — a test that needs an application tree skips with a reason

`foundry/` and `widget/` are applications in this repository: they run from a clone and are deliberately not
part of the distribution. Tests do travel, so a from-sdist run met twelve modules that import them and died —
at collection (`ModuleNotFoundError: No module named 'foundry'`) or at setup, when a fixture or a helper
imported the tree inside a function.

Measured on the published 2.0.3 sdist with the extras CI installs: **12 failed, 19 errors**. Every one was a
checkout that does not contain an application tree; none was a defect in the package.

Each such module now opens with one line, before its first reference to the tree:

```python
pytest.importorskip("foundry.units",
                    reason="foundry/ is clone-to-run application code, not part of the distribution")
```

`widget` is guarded on the package NAME only: importing `widget.api` at collection time would execute the
application, and one of the tests exists precisely because that import must fail without a key.

A skip that says why is a statement about the checkout. A collection error is a dead run that reads like a
broken package, and that is what a builder saw.

## And one skip that was lying about its cause

`test_consent_gate`'s fixture builds a real `CedarPolicy` from `foundry/routing.cedar` and reported
**"Cedar not available: Policy file is empty — fail-closed mode"** when the file was simply not there. That
reads as broken packaged policy data and sends the next reader hunting a packaging bug that does not exist —
the packaged policy files were fine all along (four of them, in the wheel and in the sdist). The fixture now
checks for the tree first and names it.

## What a from-sdist run looks like now

```
394 passed, 29 skipped
```

Zero failures, zero errors. Every skip names its cause: the absent tree (`foundry/` or `widget/`), or an
optional extra that is not installed. The same suite in a clone is unchanged at **529 passed**.

## Known and NOT fixed

Unchanged from 2.0.3 — nothing here fixes or worsens any of them: **F03** (a Cedar evaluation error does not by
itself force a deny; latent and unproven), **F17** (private argument values persisted in refusal reasons),
**F29** (concurrent writers can lose a receipt), **F30** (a chain cannot witness its own truncation), and a
proxy-run receipt recording `temperature: None`.

## Verification

Every figure above was measured on this release, not copied forward.

- Full suite in a clone: **529 passed**; ruff and black clean over `src/ tests/ foundry/ widget/` (the Lint
  job's own paths).
- sdist inspected: `tests/conftest.py`, `tests/fixtures/*`, both `integrations/*.py`, `MANIFEST.in`, four
  Cedar policy files, 53 `.py` files under `tests/`.
- sdist installed into a fresh venv and its own suite run from the extracted tree: **394 passed, 29 skipped,
  0 failed, 0 errors**.
- wheel inspected: `integrations/` and `tests/` absent **by design**, four policy files and 24 modules
  present — then installed into a throwaway venv with no source tree on the path and exercised: version,
  `import helix_adapter`, `DEFAULT_TEMPERATURE`, authority-claim detection, a real `CedarPolicy()` load and
  `evaluate()` against the shipped policy data, and a canonical receipt hash.

Digests of the published artefacts are recorded in the ops record rather than here: a rebuild of the same
source hashes differently, so a number in this file would be checked against someone else's build.
