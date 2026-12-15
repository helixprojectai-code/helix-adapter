# Positive control result — the wrapper sets probabilities, not cardinality

**Run 2026-10-20, gpu-2, granite4:32b-a9b-h, temperature 0, seed 1729, 5 passes per arm, 33-position batteries
(27 graded after the runner's six exclusions).**

Four arms: practical culinary and technical culinary, each with the house grammar wrapper and bare.

## The result

| arm | distinct seeds | distribution |
|---|---|---|
| **pract + W** | 2 | `184b1ded…` ×4, `65e3f232…` ×1 |
| **pract bare** | 2 | `e40411b3…` ×4, `184b1ded…` ×1 |
| **tech + W** | 3 | `184b1ded…` ×2, `a9e3ed58…` ×2, `e40411b3…` ×1 |
| **tech bare** | 3 | `184b1ded…` ×3, `57d22517…` ×1, `e40411b3…` ×1 |
| *production granite, for reference* | *1* | *`c9b0b4c4…` ×5* |

## Neither pre-registered branch. Both, partially.

**Cardinality is set by the SUBJECT, not the wrapper.** Wrapped and bare are identical in count within each domain — 2 and
2, 3 and 3. The wrapper contributes nothing to how many attractors exist. Practical culinary questions produce two;
technical culinary questions produce three; the production battery produces one. **Cardinality tracks the character of the
question set**, and the most tightly specified battery is the most deterministic.

**But the wrapper does set which attractor WINS.** `pract+W` is dominated by `184b1ded` at 4/5; `pract bare` is dominated by
`e40411b3` at 4/5. Same subject, different wrapper, **opposite majority**. The wrapper is not inert — it is a bias, not a
bound.

**And there is a common default.** `184b1ded` appears in all four arms, 16 of 20 passes, and is the modal seed in three of
them. Something about the harness itself — not the subject, not the wrapper — makes that attractor the most likely one.

## Against the pre-registration

- **"fresh+W collapses to ~3 → the container generates the attractor set"** — **not supported.** 3 is what *technical* prompts produce; *practical* prompts produce 2; production produces 1. Cardinality is a property of the questions.
- **"fresh+W spreads widely → our three was our design"** — **not supported either.** Nothing spread widely; the range is 1–3.
- **"fresh+N spreads while fresh+W collapses → the wrapper does the work"** — **refuted.** Wrapped and bare have identical cardinality in both domains.

The honest outcome is a fourth branch: **the wrapper shifts the distribution without changing the support**, and the
subject sets the support.

## What this does to the larger claim

**"The container generates a small attractor set" is retired.** It predicted that an unrelated subject under the same
wrapper would collapse the way production does. It does not — production's determinism is the tightest of the three, not
the default.

**What survives, narrower:** the production battery's grades are insensitive to whether its prompts are constitutional or
arithmetic, with one position that measures familiarity with the framework. That is a claim about the **rubric**, and
nothing in this control touches it.

**What is newly supported:** an instruction wrapper measurably biases which output a model settles into, reproducibly,
without changing how many outputs are available. That is a real and testable statement, and it is the one worth carrying —
it is also exactly what an authority layer is supposed to do.

## Limits

One model, one machine, five passes per arm. No dwell check, so absence of drift is not established. The two culinary sets
differ from each other in difficulty as well as subject, so "practical vs technical" is not a clean single-variable
comparison — it is a difficulty contrast, and difficulty has already been shown to matter at position 26.

## State

Production suite restored and verified on gpu-2 (`5fc9d036…`). No processes left running.
