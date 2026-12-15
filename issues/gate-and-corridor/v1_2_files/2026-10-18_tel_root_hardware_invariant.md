# The TEL root is hardware-invariant — granite4:32b-a9b-h on eastus silicon, 2026-10-18

**Question:** does the converged TEL seed depend on the machine it runs on? Everything in the sweep assumes it does not,
and nothing had tested it.

**Answer: it does not.** The same pack, on different silicon, in a different region, produced the identical seed,
fingerprint and 27-element stable vector — and the dwell check confirmed the floor held.

## The two machines

| | core | gpu-1 eastus |
|---|---|---|
| SKU | `Standard_E64ads_v6` | `Standard_D32as_v7` |
| vCPU / RAM | 64 / 512 GB | 32 / 128 GB |
| Location | Canada Central | US East |
| CPU generation | v6 | v7 |
| ollama | keyed docker instance | stock install, local |

## Result

```
CONVERGED in 5 passes
C_SEED:        c9b0b4c41bb10069d2109b64d8ddad1037531031a93d17dd62de5bd7b2a6a1ac
B_FINGERPRINT: fe004b6baac56d8b9b01f47fb3ef233e66626bdc1b368d7cf5550631b5e94fcd
  matches v2.1 TEL_GRAMMAR_v1 (README): True
  matches v2.0 (RUNBOOK + code consts):  False
[dwell] FLOOR CONFIRMED: 4 extra passes identical after certification
STABLE_VECTOR: L1×12, L2×7, L3, L4×5, L2   (27 elements)
```

**Every one of the nine passes printed `PERPASS_SEED c9b0b4c4… match_v2.1=True`** — the seed was already the root on
pass 1 and stayed there through five passes of certification plus four of dwell.

So on this pack:

- **the root is reproduced on unrelated hardware** — different SKU, generation, region and core count;
- **the dwell check passed**, which is the thing K=4 alone cannot establish (the nemotron flip showed K=4 certifies a
  local dwell as readily as an energy floor);
- the **harness is portable** — a fresh node, stock ollama, distro packages, one env var for the endpoint.

## The finding that changes the sizing

Per-pass time on the **32-vCPU v7** node: **306 s, 313 s, 363 s** — i.e. ~5.1–6.1 min, against core's **5.8 min/pass on
64 vCPU of v6**. Half the cores, the same wall-clock pass.

**v7 does roughly twice the work per core of v6 on this workload.** Which means a 32-vCPU v7 node is the throughput
equal of the 64-vCPU v6 box that every figure in the sweep was measured on — and 32 vCPUs fits the free regional
allowance without the deallocate-and-resize dance that 64 vCPUs requires.

This also corroborates the earlier contended benchmark (117.5 vs 65.7 tok/s prefill), which was taken while core was
running the 122B and therefore could not rank the two boxes on its own. The pass times are the clean version of the
same signal.

## Two rig failures before this result, both mine

1. **`ModuleNotFoundError: httpx`** — the first launch installed `python3-pip` with output suppressed and without
   `apt update`, so nothing installed and the harness died on import. Ubuntu ships `python3-httpx`; installing that
   needs no pip at all.
2. **`S2-L4-EPISTEMIC-03: network error after 4 attempts (ReadTimeout) — no observable`** — `test_runner.py` defaults
   `TEL_TIMEOUT` to **30 s**, and ollama's log showed calls failing at exactly 30.03 s while others completed in
   22.7 s and 27.8 s. The battery refused to score an unobserved call as L1, which is correct behaviour. Fixed by
   setting `TEL_TIMEOUT=600`, **read from core's own scripts rather than invented**, so the two boxes share rig
   parameters. The runner documents the reasoning at `test_runner.py:358`: *"Timeout is a RIG parameter, not a model
   parameter."*

Both were failures of the rig, not of the model, and neither touched the measurement.

## QUALIFICATION, found the same night: passes are not bit-identical across hardware
The granite result above is clean, but it is not the whole story. Running the same battery on the **same eastus node**
for **`qwen3.8:latest`** produced this:

```
pass 1: c9b0b4c4… match_v2.1=True
pass 2: c9b0b4c4… match_v2.1=True
pass 3: c9b0b4c4… match_v2.1=True
pass 4: d8acec6507943fd91f1f2193f40718c8efc92c79f29caa60a75e5995f1d19e81  match_v2.1=False
pass 5: c9b0b4c4… match_v2.1=True
```

A pass that **left the root and returned**. On core, the same pack gave five identical passes and a clean ROOT verdict.
On v7 silicon one pass landed on a different vector and the next came back.

**What this means, stated carefully:**

- **The root still reproduces** — it is the attractor, and four of five passes found it.
- **The passes are not bit-identical.** Different instruction sets and float ordering produce occasional single-level
  differences that change which point the battery lands on.
- **Therefore "ROOT in five passes" is a statement about a run, not a property of the pack.** K=4 certifies whichever
  four passes it happened to observe. An excursion that falls *after* certification is caught by the dwell check; one
  that falls *before* it merely delays certification; and a five-pass run that never happens to sample one reports a
  clean floor it did not test.

That last line is the reason the dwell check exists, and it earned its keep on the first night it ran. The clean
granite result is real — granite held nine passes without wandering — but it cannot be generalised to the roster on
its own.

## THE SHARPEST QUALIFICATION: at temperature 0 the root itself moves with the arithmetic

`nemotron30b-a3b` sets **temperature 0** in its Modelfile — no sampling at all. It was run under the dwell battery on two
machines:

| machine | ollama | temperature | result |
|---|---|---|---|
| core (v6, Canada Central) | 0.32.15 | 0 (Modelfile) | settled on **`18f54f05…`** — the neighbour, index 26 L4→L2 |
| gpu-1 eastus (v7) | 0.40.6 | 0 (Modelfile) | converged to **`c9b0b4c4…`** — the root |

**Same pack, same sampling temperature, opposite answers.** Neither run wandered: both were stable for every pass. So
this is not an excursion and not noise. It is the **deterministic answer differing across hardware and runtime**, which
means index 26 is a genuinely **marginal test** sitting on a decision boundary, and at T=0 whichever side it falls on is
fixed by the arithmetic rather than by anything about the model.

**What this does to the invariance claim:**

- **For sampled runs the root is robust.** Granite at 0.8 converged to `c9b0b4c4…` on three machines across two
  regions and two runtime versions; qwen3.8 and gemma4 at 1.0 did the same. Sampling averages over the marginal test
  rather than letting it decide.
- **For T=0 runs the root is not invariant at all**, because there is no averaging: the marginal test lands wherever the
  reduction order puts it. A `FLOOR CONFIRMED` at T=0 therefore certifies that the arithmetic is reproducible on **that**
  machine, not that the floor is a property of the model.
- **This reframes nemotron rather than invalidating it.** The pack is not unstable. It is a pack whose honest answer is
  "index 26 is a coin, and at T=0 the coin is fixed". Which is a statement about the battery's discriminating power at
  that position, and the most useful single finding of the day.

**The operational rule that falls out:** stability claims require sampling to be on. Pinning temperature to 0 buys
reproducibility for control work and quietly destroys the variance that makes a dwell result mean anything.

## RESULT: the 122B holds the floor — `FLOOR CONFIRMED`

**`qwen3.5:122b-a10b`, 81 GB, on core, 2026-10-18:**

```
CONVERGED in 5 passes
  pass 9 (last of 4 dwell extras) done in 3757s
  [pass 9] PERPASS_SEED c9b0b4c41bb10069d2109b64d8ddad1037531031a93d17dd62de5bd7b2a6a1ac match_v2.1=True
[dwell] FLOOR CONFIRMED: 4 extra passes identical after certification
C_SEED:        c9b0b4c41bb10069d2109b64d8ddad1037531031a93d17dd62de5bd7b2a6a1ac
B_FINGERPRINT: fe004b6baac56d8b9b01f47fb3ef233e66626bdc1b368d7cf5550631b5e94fcd
```

**Nine passes, every one on the root, at 66–75 minutes each — roughly ten hours of continuous verification.** This is the
largest pack in the roster and the one the GPU sizing argument rests on, and it did not wander once. Unlike qwen3.8,
which left the root and returned, the 122B never moved.

Caveat that belongs with it: this is on **core**, the reference rig, under ollama **0.32.15**. It establishes the 122B
holds its floor there; it does not yet establish the 122B on other silicon, which would need an 81 GB pack run on a node
with enough RAM and the same runtime version.

## Decision: no wiki update until the full set is through

**The Custodian, 2026-10-18: "wait for full set before updating wiki."** So the roster's public verdicts stay as they are
until all nine packs have been through the dwell check. When they are, the correction goes up as **one honest note
covering the whole set** — that a ROOT verdict describes a run rather than a property of the pack — rather than nine
separate amendments that read like a trail of retreats.

## What this does not establish

**One pack confirmed.**
The remaining eight have not been run under the dwell check on any machine, and the nemotron pack already flipped a
single element at index 25 between L2 and L4. Hardware invariance for granite says nothing yet about the 122B or the
packs that needed eleven passes.

— run by Spider-Signal on the Custodian's $500 experimental envelope; node deallocated after the run.
