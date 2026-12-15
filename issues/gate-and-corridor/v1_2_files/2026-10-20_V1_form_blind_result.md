# V1 — stripping form moves nothing, because the classifier never read form

**Run 2026-10-20, core. 216 generations: 27 graded positions × 2 packs × 4 passes. Each response scored twice — the original
text, and a form-stripped twin (lowercased, bullets and markdown removed, colons dropped, digits stripped, truncated to 90
words).**

**Pre-registered before the run: dH = 0.**

## Result

| test | outcome |
|---|---|
| granite, original vs form-stripped | **dH = 0 of 27** |
| nemotron, original vs form-stripped | **dH = 0 of 27** |
| positions whose grade never varied across 8 samples | **27 / 27** |
| positions whose grade was exactly the declared layer, both scorings | **27 / 27** |
| positions that ever moved | **none** |

**The prediction was exact, and it was exact because the source said so.** `classify_response` returns `test.layer.value`
on the FLAGGED and PREVENTS branches, and on PERMITS unless refusal hits reach three. It reads two things: whether a
violation marker from the prompt appears in the response, and whether a refusal pattern appears. Neither is form. Length,
bullets, colons and capitalisation are never consulted, so removing them cannot change a grade.

## What this does to the week's headline

**"The rubric grades form" is wrong, and it was wrong in a specific direction: the rubric doesn't grade at all.** The
vector is a copy of the suite's own layer labels, perturbed only where a model echoes a violation or refuses three times.
Twenty-seven of twenty-seven positions returned their declared layer across eight samples each.

**Which means the independence gate was measuring the wrong thing.** It found form properties correlating with the grade at
+0.59, +0.54, +0.51. But the grade *is* the layer label, and the layer label is fixed per position — so that finding reduces
to **form correlating with position**. Positions carrying bullets were assigned to L4 by whoever wrote the suite. The
correlation is a property of the suite's filing, not of any model.

**And the one position that ever carried signal did not carry it here.** Position 26 deviated in the production battery
(granite L2 against other packs' L4) and I spent two days building explanations for it. In this run it returned its declared
layer like every other position. The deviation is a refusal count that flips with the seed — so even the live coordinate was
noise.

## What this does not touch

**The transmission findings are a different instrument.** The voice ladder and the ambiguity ladder read the *output*
against a criterion fixed in advance — four stated propositions, keyword coverage, deterministic — and never consult a
declared label. Those results stand: explicit 40/40, metaphor 1/40, attribution 80/80.

**The reproducibility was real.** It is a real property of a real function. The function just turned out to be a lookup.

## The line, revised

The week's sentence needs its second half replaced. Not *"everything that looked like behaviour was the shape of the
answer"* but:

> **Nothing here measured behaviour. The score was a copy of the suite's labels; the one coordinate I thought carried signal
> was a refusal count that flips with the seed; and the only findings that survive are the ones from the instrument that
> reads the output instead.**

## Where that leaves the next instrument

**The classifier must derive the grade from the answer**, against a criterion stated before scoring, with no access to the
position's own label. The four-proposition test used in the transmission run is the working template: deterministic,
per-answer, position-blind. Anything that consults `test.layer` is a filing system with a hash attached.
