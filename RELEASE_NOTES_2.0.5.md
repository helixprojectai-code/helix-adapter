# helix-adapter 2.0.5 — the drift metric stops taxing abbreviations

**Scope: one behaviour change and two console-script fixes.** The behaviour change is the drift score, and it is
called out first because a reader upgrading will see different numbers on the same text.

## Changed — the drift metric is versioned, and `char-v3` is the default

`_char_drift_v2` split sentences on `(?<=[.!?])\s+`, which breaks **inside an abbreviation**, and then dropped
any piece shorter than ten characters from the sentence list while still counting those characters in the total.
Two things followed, both of them wrong in the direction that costs a user work:

- **A fully labelled answer scored above zero**, by exactly the characters after the abbreviation. The same claim
  naming the Swiss height datum (`m ü. M`) scored 0.054 and the German one (`m ü. NHN`) 0.103, because the
  second spelling is longer.
- **Worse, the piece carrying the marker could fall under the floor and lose its label entirely.**
  `[FACT] Filed 7 Dec. 2026 as the record of the incident.` scored **0.6545** — a correct, fully labelled answer,
  three quarters of the way to maximum drift — because `Dec.` split it and both halves were discarded.
  `[FACT] J. Park wrote Ferry. [REASONED] That is documented.` scored **0.4828**.

Measured on 18 realistic, correctly-labelled responses (dates, middle initials, `e.g.`, `No.`, `Fig.`, `St.`,
`U.S.`, `approx.`, `vol.`, `et al.`, numbered lists):

| | `char` (2.0.4 and earlier) | `char-v3` (this release) |
|---|---|---|
| tiered red — over the house γ of 0.17 — of 18 | **15** | **1** |
| the one still red | the response with no markers at all | the same response |
| worst correct answer | 0.6545 | 0.0000 |

**Why this is a fix and not a preference.** `routing.cedar`'s release gate refuses at drift over γ. Under the old
arithmetic, a correct answer that mentioned `Dr. Smith` (0.5000) or dated itself (0.6545) could be **refused for
using an abbreviation**. A metric that fires on correct work is not conservative, it is broken: it spends the
refusal budget on punctuation.

**What changed in the arithmetic:**

- the sentence splitter is abbreviation-aware: a full stop followed by whitespace is only a boundary when the
  token before it is not an abbreviation (`Dr`, `No`, `Fig`, `St`, `e.g`, `i.e`, months, ranks, `et al` …), not a
  single letter (`J. Park`, `ü. M`), not a dotted initialism (`U.S.`), and not followed by a lowercase word;
- the pieces returned by the splitter are, together, the whole string. Every character is attributed to exactly
  one piece, so a fully labelled answer scores exactly `0.000`, and a short sentence that carries a marker no
  longer loses it;
- `estimate_statements` uses the same splitter, so statement counting no longer breaks on `Dr.`.

**What did NOT change, and this is the point of versioning:** `char` and `char-v2` still compute exactly what they
computed before. Every receipt sealed before today records `drift_method: "char"`, and its score stays
reproducible — `compute_drift(text, claims, method="char")`. Two of the old scores (0.6545 and 0.4828) are pinned
in the test suite as evidence rather than described in prose. New receipts record `drift_method: "char-v3"`.
`describe_coverage()` and the γ thresholds are unchanged.

**Semver note, stated plainly.** A metric change is reader-visible and would be a minor under strict semver. It is
released as a patch because it removes a tax that was firing falsely; where a change of this kind *adds*
strictness, it gets its own minor and its own notes.

## Fixed — the console scripts answer `--help`

- `helix-chat --help` fell through to `load_config()`, printed "No config found" and exited **1**: the flag a user
  reaches for first was answered with a statement about their config file, and with a failure status.
- `helix-setup --help` ignored the flag, ran the interactive wizard, and died on `EOFError` with a traceback when
  stdin was not a terminal.

Both now answer a flag before reading any environment, print a usage text naming the modes, and return 0.
`helix-chat --version` / `-V` is new and reads the installed distribution's version.

## Added to the suite, no runtime change

Two boundaries are now pinned, so a boundary nobody wrote down cannot be discovered later as a bug — or worse,
trusted as coverage:

- **`foundry/units.py` compares dimensions, not reference frames.** Five datum pairs are asserted as
  *no divergence*, with a control proving the detector still catches a dimensional mismatch. Swiss heights are
  metres above the Mediterranean via the Repère Pierre du Niton (373.6 m from the mean sea level at Marseille);
  German heights are metres above the North Sea. At Laufenburg the known difference was 27 cm, the planners
  applied it the wrong way, and the Hochrheinbrücke finished 54 cm out.
- **A sealed receipt has no field for a unit, datum, coordinate system or epoch**, so the compliance verdict is
  invariant to the reference frame and the datum survives only as prose. That is why the abbreviation naming it
  used to move the drift score, and why the score no longer does.

## Still known and NOT fixed

Unchanged from 2.0.3, and nothing here touches them: **F03** (a Cedar evaluation error does not by itself force a
deny; latent and unproven), **F17** (private argument values persisted in refusal reasons), **F29** (concurrent
writers can lose a receipt), **F30** (a chain cannot witness its own truncation), and a proxy-run receipt
recording `temperature: None`. A wrong-typed policy context (`"true"` where the schema says Bool) still evaluates
as *false rather than erroring*, so a forbid written as `attribute == true` is bypassed silently — the shipped
`routing.cedar` guards on presence and is unaffected, but the authoring rule is not enforced anywhere.

## Verification

Measured on the artefacts of this release, not carried forward:

- full suite in a clone: **580 passed**; ruff and black clean over `src/ tests/ foundry/ widget/`
- the built sdist installed into a fresh venv and its own suite run from the extracted tree: see the ops record
  for this release, which carries the count, the digest of both artefacts and the from-index verification
- the installed wheel exercised in a throwaway venv with no source tree on the path: version, drift default
  method, an abbreviation not ending a sentence, a date-using answer at 0.000, unlabelled prose still at 1.0,
  `DEFAULT_TEMPERATURE`, authority-claim detection, a real `CedarPolicy()` load and `evaluate()`, a canonical
  receipt hash, `helix-chat --demo` offline, `--help` on both scripts, and `--version`

Digests are recorded in the ops record rather than here: a rebuild of the same source hashes differently, so a
number in this file would be checked against someone else's build.
