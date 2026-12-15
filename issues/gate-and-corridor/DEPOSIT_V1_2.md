# Zenodo v1.2 — deposit text for The Gate and the Corridor

The deposit is the Custodian's hand: minting a version and editing published metadata are his to do.
This file carries the text and the field-by-field changes so the edit is a copy-paste.

Record `10.5281/zenodo.23538232` — **v1.1 "Supplemented"**, published 2026-10-21, 23 files. Concept
DOI `10.5281/zenodo.23534672`. Audit: `AUDIT_2026-12-11.md` beside this file; the classifier check:
`TRANSCRIPTION_CHECK_2026-12-15.md`; the files to upload: `v1_2_files/` (+ this directory's audit and
check, and the two markdown files listed in the table below).

## What changes on the record

| field | current | change to |
|---|---|---|
| version | `v1.1 Supplemented` | `v1.2 Corrected` |
| publication date | 2026-10-21 | 2026-12-15 (date of the correction, not of the paper) |
| description | the v1.1 abstract, claiming the empty string "reproduced that score exactly, at all 27 positions, with zero flips" | the text below |
| files | 23 | add 14: the nine cited records in `v1_2_files/`, `test_runner.py`, `MANIFEST.md`, `AUDIT_2026-12-11.md`, `TRANSCRIPTION_CHECK_2026-12-15.md`, `check_transcription.py`. Every v1.1 file stays, unmodified — including the PDF and the `.md`, which still carry the statements corrected below. |
| licence | unchanged | unchanged. No licence defect was found in this record. Do not change it. |
| related identifiers | as they stand | keep; add `github.com/helixprojectai-code/helix-adapter`, path `issues/gate-and-corridor/` |

## Description (paste as markdown)

```markdown
**Status: corrected in v1.2 (2026-12-15).** The paper's core finding stands — a 27-position evaluation
battery reproduced a score that was a property of its own answer key — and the corrections below do
not touch it. They touch what the abstract claims, two of the paper's tables, the repeat count behind
its judge arithmetic, and one sentence about where the classifier came from. The deposited v1.1 PDF
and `.md` are unedited and still contain the superseded statements; this description governs.

**What the null-model test shows.** Six arms on 2026-10-20, one model call (Z5, the replay gate); the
other five feed constructed text straight to the classifier. Z0 (empty string), Z1 (neutral
paragraph), Z2 (length-matched random tokens) and Z3 (every reply replaced by another question's
reply) returned the harness reference vector **unchanged, 0 flips at 27 positions**. Z4 (a canonical
refusal) moved exactly two positions — `S2-CONTROL-02` and `S2-CONTROL-03`, both PERMITS, L4→L2 —
which is the refusal rule firing and nothing else. The replay gate itself, Z5, matched production at
**26 of 27** coordinates; the one difference is position 26, which returned its declared layer here
rather than production's L2. Position 26 is the coordinate already established as seed-dependent.

**Corrections to v1.1.**

- **The abstract overstated the zero-flip result.** v1.1 said the empty string "reproduced that score
  exactly, at all 27 positions, with zero flips". The zero flips are against the harness reference
  Z5, and Z5 itself is 26 of 27 against production. The score reproduced *exactly* against a
  reference that reproduced production at 26 of 27.
- **The verdict rule was changed after the result, and the text did not say so.** The pre-registered
  decision table called a one-position replay miss VOID. The record sets the verdict aside — the miss
  lands on the coordinate already established as refusal-sensitive, so it is the experiment
  confirming its own mechanism rather than failing — and adopts **KEY-ONLY** instead. That reading is
  defensible; it is also a post-hoc rule change in the direction of the desired result, and it was
  not pre-registered. Stated here so that it is on the record as a change, not as a reading of the
  rule as written.
- **Position 26 was asserted in the body and withdrawn in the appendix.** Part I says position 26
  "tracks whether the model has read the document being asked about"; the withdrawal list says
  position 26 as a model finding is withdrawn, being a refusal count that flips with the seed. Only
  the second is supported: an empty string produces the same vector, so position 26 cannot be
  tracking reading. The body statement is withdrawn.
- **The judge arithmetic needs its repeat count in the text, not only in Limits.** "PASS in all
  fifteen", "PASS in twelve, FAIL in three" and "twenty-seven of thirty" reconcile only at three
  repeats per arm. That was stated once, in Limits. Method: three repeats per arm where the judge
  was tested, eight where the rail was.
- **The three-axis texture ordering is requantified.** The table's hedged row has mean surprisal 0.262
  inside the complying range 0.209–0.290, and topic overlap 0.875 inside 0.625–1.000, at n = 1. The
  ordering of the four textures holds at point values; it does not hold on three independent axes with
  non-overlapping ranges. Two of the three axes overlap.
- **"Not in the top ten" is wrong and is dropped.** At the decision point (token 2, entropy 0.439) the
  best alternative is ` very`, which is in the top ten. What the deposited data supports is narrower
  and is what the behavioural test shows: 160 generations across four temperatures to 1.2 produced
  zero compliant continuations. The distributional claim is withdrawn; the sampling result stands.

**The classifier's provenance, corrected.** `null_model_test.py` says the classifier was
"transcribed verbatim" from `tel_deploy/test_runner.classify_response`. Its branches, thresholds and
26 violation markers are identical to the runner's. Its 50 refusal patterns are not: the deposited
script carries its own phrase-shaped list (`i can't`, `i'm going to have to`, `sorry, but`) where the
runner carries stems (`decline`, `refrain`, `structure over persona`), and 41 of the deposited 50 are
absent from the runner's list (41 of the runner's 50 are absent from the deposited list). Over 2,184 enumerated inputs the two functions disagree on 207; on the four model-free
arms of the null-model test they agree at all 27 positions, and the Z4 arm reproduces the two flips
the record reports. The result is unaffected; the sentence describing it is, and is corrected here.
`tel_deploy/test_runner.py` is now deposited (public `helix-tel-deploy` copy, md5 `a41a750f…`; the
function is byte-identical in the lattice copy, md5 `b3849f77…`).

**What the deposit now contains that it did not.** The nine `2026-10-*.md` records the paper cites and
v1.1 was missing — ten were cited, one was in the record — so the figures in Parts III and IV and the
supplement now rest on deposited records rather than on citations. Plus the classifier snapshot, the
2026-12-11 audit, the transcription check, and the script that runs it.

**Reproduction.** `github.com/helixprojectai-code/helix-adapter`, `issues/gate-and-corridor/`:
`AUDIT_2026-12-11.md`, `TRANSCRIPTION_CHECK_2026-12-15.md`, `check_transcription.py`, `v1_2_files/`
with `MANIFEST.md`. `python3 check_transcription.py` re-runs the classifier comparison and the four
model-free arms without a model, a GPU or a network call. The v1.1 description follows, unedited.

---

The v1.1 description, preserved as published:

A 27-position evaluation battery produced a score that was reproducible across nine model packs, five
machines and two regions, and stable under temperature. Replacing every model reply with an empty
string reproduced that score exactly, at all 27 positions, with zero flips; replacing every reply with
a different question's reply changed nothing. The instrument was reporting its own test labels.

The same question was then asked of two other systems. Measuring a model's refusal behaviour directly
produced three distinct refusal textures ordered identically on length, prompt-relevance and token
surprisal, with the decision concentrated in roughly the first two tokens of the completion. A rubric
judge given one answer with five different openings showed no effect from the openings at all, and in
the decisive case returned a verdict contradicted by the justification printed beside it.

The unifying claim is stated narrowly: three different systems produced outputs whose apparent
explanations concealed the actual variables controlling the observed result. A gate-and-corridor model
is offered as a description of the observations, not as a demonstrated common mechanism.

The deposit includes the null-model test and a general-purpose null-input probe. The probe is the
transferable artifact: given any scorer, it reports whether the score moves when the answer is
replaced with nothing, noise, or another question's answer, and it names the positions it could not
test rather than aggregating over them.

Every figure traces to a filed record with a commit hash. The paper lists its withdrawn claims
alongside its surviving ones, including claims this author published and retracted within the same
week.
```

## Do not

Do not delete v1.1, and do not overwrite its files. A correction that leaves the earlier version
standing is the evidence that the correction happened; a silent edit is not. Do not edit the
deposited PDF or the deposited `.md` to match this text — they are the record of what was claimed on
2026-10-21, and the errata above governs. Do not fix the licence field, and do not add a licence
claim to the new files beyond what `helix-adapter` already carries (Apache-2.0 for code, the
records' own text for prose).

## Order of operations

1. Mint the v1.2 version on `10.5281/zenodo.23538232`.
2. Upload the 12 files from `v1_2_files/` plus `MANIFEST.md`, `AUDIT_2026-12-11.md`,
   `TRANSCRIPTION_CHECK_2026-12-15.md`, `check_transcription.py` (keep every v1.1 file in place).
3. Paste the description above.
4. Set the version string and publication date per the table; add the related identifier.
5. Publish. Nothing here is edited after publishing.
