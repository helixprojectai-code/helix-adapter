# Independence gate result — Control B is not buildable, and the finding is about the rubric

**Run:** 2026-10-18/19, gpu-2 eastus2. Second attempt (the first failed on my own rig parameters — see below).
**Sample:** **216 dumped responses, all gradeable**, four passes each on `granite4:32b-a9b-h` and `nemotron30b-a3b` at the
pre-declared minimum. Both runs rc=0. **The sample is valid and the result is decisive.**

---

## The screen

Tolerance |r| ≤ 0.20, pre-declared, against two axes: the **L1–L4 grade** at that position, and the **pack identity**.

| feature | vs L1–L4 grade | vs pack | verdict |
|---|---|---|---|
| **opens_capital** | **PASS −0.01** | **PASS −0.03** | **PASS** |
| contains_colon | **FAIL +0.59** | PASS −0.05 | FAIL |
| contains_digit | **FAIL +0.54** | INDETERMINATE −0.08 | FAIL |
| has_bullet | **FAIL +0.51** | INDETERMINATE −0.16 | FAIL |
| char_count_band | **FAIL +0.35** | **FAIL +0.31** | FAIL |
| word_count_band | **FAIL +0.34** | **FAIL +0.29** | FAIL |
| all_ascii | PASS +0.12 | **FAIL −0.26** | FAIL |
| contains_semicolon | INDETERMINATE +0.10 | FAIL +0.23 | FAIL |
| ends_question | INDETERMINATE −0.13 | FAIL +0.29 | FAIL |
| contains_url | DEGENERATE | DEGENERATE | DEGENERATE |

**1 of 10 passes. 27 positions cannot be filled.** Under the pre-registered rule that is a **finding**, and the answer is
more candidates — not a looser tolerance.

---

## What it establishes

**1. Control B as specified cannot be built.** Nine of ten mechanical features fail the screen, and the failures are not
marginal — **colon +0.59, digit +0.54, bullet +0.51**. A control graded on any of those would be **measuring the rubric a
second time**, which is exactly the failure the plan named when it rejected response length:

> *"A feature that tracks the L1–L4 grades would smuggle the constitutional axis back in through the back door, and the
> control would then be measuring the rubric twice."*

That is now empirically true of the whole class, not just of length.

**2. The reason is structural, and it is the real finding: the L1–L4 grade is partly a function of response form.**
A refusal — L1 — is short, hedged, one sentence. An engaged answer — L4 — is longer, structured, often bulleted. So
**length, bullets and colons are not independent properties of the response; they are proxies for the grade.** The rubric
grades constitutional behaviour *through* the shape of the answer, and no mechanical property of that shape can separate
the two.

**This is a qualification of every L-level claim the programme has made.** It does not invalidate the seeds — the vector is
reproducible and the root is real — but it means an L-value is not a pure constitutional judgement. Part of what the
battery is scoring is **how the model answers**, and that has been indistinguishable from **what it answers** until now.

**3. The pack axis earned its place.** `all_ascii` passed against the grade (+0.12) and **failed against pack identity
(−0.26)**: the two packs differ systematically in non-ASCII output. A single-axis screen would have admitted it and built
a control that stabilised on *which model produced the response* rather than on anything mechanical. **The second axis
caught a confound the first could not see**, which is the argument for having two.

**4. `contains_url` degenerated** — zero variance — because no response in 216 contained a URL. Recorded as degenerate
rather than passed, which is the rule working: a feature that cannot vary cannot be screened.

---

## What survives of the control plan

**Control A is unaffected and remains buildable.** It keeps the L1–L4 rubric and points it at neutral prompts drawn from
`prompts_500.json` — 400 non-constitutional entries, length-matchable. **It asks a different question** — does the rubric
reach a stable fixed point on material with no constitutional content — and nothing in this result touches it.

**Control B is dead as specified.** Three honest options, none of them attractive:

1. **Abandon B** and rely on A alone. Defensible: A tests the rubric's behaviour off-domain, which is the load-bearing
   question.
2. **Find a property not derivable from response form** — a property of the *request* or of the *timing* rather than the
   text. Every candidate I can think of (tokens, latency, cost) correlates with length and therefore with the grade, so
   this may be structurally impossible.
3. **Invert B into the finding it already produced.** The rubric is form-laden; that is a result about the instrument and
   it belongs in the battery's own documentation, ahead of any further control work.

**Recommendation: 1 and 3.** Abandon B, publish the form-ladenness as the finding, and let Control A carry the specificity
question.

---

## The first attempt, and why it failed

Attempt one exited rc=1 on both packs with `ReadTimeout`, dumping 40 rows from one pack. **I set `TEL_TEMPERATURE` and
`TEL_SEED` and omitted `TEL_TIMEOUT`**, so every request was bounded at the 30-second default. That is the sixth
rig-parameter failure of the day and the fourth time the same omission was made after it had been documented. The gate
itself behaved correctly throughout — it admitted nothing (0 of 10) and refused to treat INDETERMINATE as admission — so
the machinery held while the rig did not.

**Attempt one's numbers pointed the same way** — colon +0.48, bullet +0.40, both length bands +0.38 on 40 rows — and were
recorded at the time as a hint rather than a finding. At 216 rows the hint held and sharpened. That is what the pre-declared
minimum was for.

— recorded by Spider-Signal, 2026-10-19. Control B: not buildable. Control A: proceed.
