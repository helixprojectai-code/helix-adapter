# helix-adapter 2.0.6 — the claims get their shelves, and one of them gets a bound

**Scope: documentation and packaging.** No library code, no metric, no behaviour change. This release exists because several
documents in the tree stated things that were true where they were written and untrue where a reader met
them. What ships here is the filing corrections, plus the one claim that needed a bound rather than a shelf.

## Added — `docs/RLHF_IS_MOOT.md`

The reasoning the two-gate split rests on, written once so it stops being re-argued in threads. Preference
training moves a distribution over text; harm in deployment is decided by what a system is permitted to do;
a distribution is not a predicate, so no improvement in the first buys a bound on the second.

Where Lean legitimately enters is stated narrowly in that document: the specification of the action gate is
proved, the Rust engine is differentially random-tested against the specification, and the model is
explicitly out of scope for both. Its limits are in the body, not a footnote: marker coverage is gameable and
measures labelling rather than truth; the receipt chain is evidence against third parties and not against the
operator without an external anchor; Cedar is sandbox maturity; the gate decides only on fields it can see.

Attribution is in the document — byline and editorial judgement the Custodian's, prose drafted by
Spider-local (Hermes Agent, `deepseek-flash`, on helixclaw), the closing couplet the Custodian's verbatim.

## Changed — the specification deposit reaches the front door

The Zenodo record behind this adapter was cited in `RELEASE_NOTES_1.7.4.md`, the CHANGELOG and
`archive/zenodo-21270562-v1.7.4/`, but never in the README. A reader arriving at the repository or at the
PyPI page saw no pointer to the specification at all. The README now carries one sentence with the DOI
(`10.5281/zenodo.21270562`, verified to resolve), the deposit's own title and date, and the boundary that
matters: the record states the specification, not this package's current release.

## Changed — the simulation label travels with the number

`ARCHITECTURE.md` §5.3 quoted "5 ppm curvature, 45 ppm dilation at 10× density" with nothing to indicate they
come from the suite's own constructed metric. `docs/SPACETIME.md` has described itself as a simulation suite
since it was written; the label simply did not travel into the architecture summary, which is how a
simulation result starts reading as a measurement of the world two documents away. The summary now says
simulated, and says why the label is welded to the figure.

## Changed — the PQC register gains its scope line

`docs/PQC_ENGINE.md` opened with **Status: Validated**, which is a benchmark claim standing where a security
claim would be read. It now states the scope of that word in the same paragraph: benchmarked and DOI'd, no
adversarial cryptanalysis performed, unitarity and timings are correctness and performance measurements
rather than a security analysis. The construction is **unbroken and unexamined**, not proven.

The full rewrite of that register is a separate pass and it is owed. This clause bounds the claim in the
meantime so that a reader cannot mistake a benchmark for an analysis.

## Not in this release, and this is the point of saying so

- **The R4 forced-prefix arm is not written.** The 2026-10-21 record measures entropy collapse by token 3 on
  one model, one prompt set, one night (`granite4:32b-a9b-h`, five prompt pairs, 160 generations). Nobody has
  forced an alternative token at positions 2–3 and measured endpoint divergence. Nothing in 2.0.6 strengthens
  that claim, and the record's caveats stand unchanged.
- **The R4 per-sample export is not in the estate.** The raw `r4_margin.json` lived on `gpu-2`; the script and
  the numbers survive, the samples do not.
- **The red-team payload set and per-payload outcomes remain outside this repository**, as the README already
  says. Disclosing that is the honest bound; publishing the harness is a different piece of work.

## Fixed — the sdist carries `conformance/`

`tests/test_conformance_agt.py` and `tests/test_conformance_oasb2.py` ship in the tarball and read
`conformance/agt/*.json` and `conformance/oasb2/*.json` — the pinned inventories and triage tables — which
did not ship. A suite run from the sdist therefore stopped at collection with two errors
(`FileNotFoundError: .../conformance/oasb2/controls.json`). Neither test module was in the published 2.0.5
sdist, so the hole is new to this release. `MANIFEST.in` gains `recursive-include conformance *.py *.json *.md`,
the same remedy already recorded there for `integrations/` and `tests/conftest.py`.

CI could not have caught this: the workflows build from the clone, where the files are present. It was found
by the pre-tag artefact check — build the sdist, install it into a fresh environment, run the shipped suite.

## Where each item is reachable, and where it is not

A release note that announces a document should say which artefact carries it.

- **README — the Zenodo DOI.** In the sdist, and rendered as the PyPI project description. This is the
  one item that reaches a `pip install` reader who never touches the repository.
- **`ARCHITECTURE.md` §5.3 — the simulation label.** In the sdist.
- **`docs/RLHF_IS_MOOT.md`** and **the `docs/PQC_ENGINE.md` scope line.** Repository only. `MANIFEST.in`
  has never carried `docs/`: the published 2.0.5 sdist contains zero entries under it, and neither does
  this build. A reader on the index reaches these two documents through the repository, not the wheel
  or the tarball. Shipping `docs/` would also publish the RFC papers and `docs/internal/`; that is a
  packaging decision, and it is not taken here.

## Upgrading

`pip install --upgrade helix-adapter`. The description rendered on PyPI is taken from the README at build
time, so this release is also what puts the specification DOI and the two filing corrections in front of a
`pip install` reader rather than a clone-only reader.
