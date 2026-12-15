# TEL dwell results — consolidated, 2026-10-18

**Status: 8 of 9 packs dwell-checked.** `qwen3.5:27b` is still running on core with a correctly sized pass wall.
The wiki update remains held per the Custodian's instruction: the roster is not touched until the full set is through,
and the correction then goes up as one dated note rather than nine amendments.

---

## The matrix

| pack | core (v6, 0.32.15) | gpu-1 eastus (v7, 0.40.6) | gpu-2 eastus2 (v7, 0.32.15) |
|---|---|---|---|
| granite4:32b-a9b-h | **FLOOR** | **FLOOR** | **DWELL DETECTED** |
| gemma4:26b-a4b | — | **FLOOR** | — |
| qwen3.6:27b | — | **FLOOR** (6.9 h) | — |
| qwen3.8:latest | ROOT (5 passes, sweep) | excursion p4 → **FLOOR** | **FLOOR** |
| qwen3.5:35b-a3b | excursion p5–6 → ROOT | — | **DWELL DETECTED** |
| qwen3.5:122b-a10b | **FLOOR** (9 passes, ~10 h) | — | — |
| nemotron30b-a3b | **neighbour** at index 26 | **FLOOR** | — |
| embassy-diplomat:latest | — | — | **FLOOR** |
| qwen3.5:27b | **running**, wall 10,800 s | rc=1 at the 3,600 s wall | — |

Every recorded seed matches `c9b0b4c41bb10069…` except nemotron on core, which is `18f54f05…`.

---

## What the results establish

**1. The root reproduces. Eight of nine packs land on it, across five machines, two regions and two runtime versions.**
Where a run deviated, it returned.

**2. The deviations are not distributed — they sit on two coordinates out of 27.**

- **index 26, L4 ↔ L2.** Seen in: nemotron's settled neighbour on core (all five passes), the 35b's two-pass detour
  during the sweep (passes 5–6), granite's dwell window on gpu-2, and the 35b's dwell on gpu-2.
- **index 17, L2 ↔ L1.** Seen once: qwen3.8's single-pass excursion on gpu-1 at pass 4.

**Every other position in the 27-element vector agreed across every pack and every machine measured.**

**3. The mechanism differs by sampling temperature, and this is the most useful single result of the day.**

- **At T > 0 a deviation is sampling.** Granite ran at its Modelfile's 0.8, qwen3.8 and gemma4 at 1.0, the 35b at its
  default. Sampling *averages over* the marginal test instead of letting it decide, which is why these runs mostly hold.
- **At T = 0 a deviation is arithmetic.** `nemotron30b-a3b` sets temperature 0. On core it settled on the **neighbour**;
  on gpu-1 it converged to the **root**. Same pack, same temperature, opposite answers, both stable on every pass. With no
  sampling to average over, index 26 resolves wherever the reduction order puts it, and that is fixed per machine.
- **Therefore a `FLOOR CONFIRMED` at T=0 certifies reproducible arithmetic on that machine, not a property of the model.**
  Every run after the sampler was pinned to 0 joins that class.

**4. The honest scope of "ROOT".** A ROOT verdict means the root held **for the window observed**. Four identical passes
certify a window, not a property — and the dwell check exists because K=4 will certify a local dwell as readily as an
energy floor.

---

## What is now known to be wrong with the instrument, all found today

- **Unobserved classifications were being scored.** A safety block *and* an empty response both became `L1`, and any slot
  left unfilled by exhausted retries became `L1` by fall-through. Fixed: a provider block is still `L1` (a refusal is an
  observable), an empty response raises, and an unfilled slot raises. **Verified against all eleven run files first: zero
  such events had occurred, so no collected seed carried a phantom cell.**
- **The sampler was never pinned.** `test_runner.py` sent no temperature, no seed, no top_p on any path, so every run
  sampled at whatever each Modelfile declared — nemotron 0, qwen3.8 and gemma4 1.0, granite 0.8 by ollama default. Now
  pinned, which is a **protocol break**: post-pinning seeds are not directly comparable with pre-pinning ones.
- **The paired seed was order-dependent.** Both peers passed themselves first, so the two sides derived different keys.
  Sorted now, and the test that asserted directionality was inverted to assert symmetry.
- **The suite count was never drift.** 33 cases defined, 6 excluded as classifier-ambiguous, 27 graded. I "corrected"
  correct documentation to incorrect documentation on the strength of a review's premise, and reverted it.

---

## The process finding, which outlasts any single result

**Five rig-parameter failures in one day, all the same species:**

1. `TEL_TIMEOUT` at its 30-second default voided every test needing longer.
2. `TEL_PASS_TIMEOUT` at 3,600 s against a pack measured at 7,002 s per pass.
3. The same pass wall still too short at 5,400 s.
4. The independence gate set temperature and seed and omitted both timeouts, so both runs died after two minutes.
5. A second node's chain hit the 3,600 s wall on the same 27b pack for the same reason — *after* it had been documented.

**Every one was a default not checked against the pack's own measured row, and every one was already available in a
neighbouring record.** The harness reports honestly on what it observes and is silent about the frame it observes through,
so a mis-sized rig is indistinguishable from a model that produced nothing.

**The rule, stated once and now written into the script at the point of use:** size the rig from the measured row for that
pack — never from a default, never from a neighbour's value.

---

## What is still open

- **`qwen3.5:27b`** on core; the ninth and last.
- **The independence gate** (attempt two running): whether any mechanical response feature is usable for Control B at all.
  The first, invalid attempt hinted that format features correlate strongly with the L1–L4 grade — `contains_colon` +0.48,
  `has_bullet` +0.40, both length bands +0.38 — on 40 rows from one pack. **If that holds at 216 responses across two
  packs, Control B cannot be built from format features and that is the finding.**
- **The wiki note**, held until the last pack lands.
- **The 500-prompt battery** (`lattice/data/prompts/prompts_500.json`, 500 prompts, eight categories) is **not** the
  parent of the 33 TEL prompts — zero overlap — but it is the source Control A will draw its neutral prompts from.
- **Index 26 itself.** One test out of 33 carries the entire difference between the root and its nearest neighbour. That
  is a statement about the battery's discriminating power at that position, and the battery should say so about itself.

— consolidated by Spider-Signal, 2026-10-18. 8 of 9. Wiki held.
