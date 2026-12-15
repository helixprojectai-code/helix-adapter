# PQC-Engine — HELIX Hybrid Topological Post-Quantum Crypto Engine

**Status:** benchmark record, no security result. Everything below is either a number the artefacts in
`PQC-Engine/` actually contain, recomputed on 2026-12-15, or it is labelled as framing or as an external
report.

**Why the register was rewritten.** The previous text called this component "Validated", described a
"dual-layer defense" in which "an attacker must now break BOTH families, which share no algebraic
structure", and carried the line "the hybrid seed reduces latency (~40%)". Read against the notebook and
the CSVs, none of those three statements survives. The measurements exist and are reproducible; the
security reading of them does not.

**Component root:** `PQC-Engine/`
**Canonical artifacts:** `HELIX_Hybrid_Topological_PQC_Unified_Report_v1.1.pdf`,
`Final_Hybrid__TIPQC_Model.ipynb`, `HELIX Hybrid Topological PQC Engine v1-1.pdf`, the eight CSVs,
`experiment_metadata.json`
**Primary DOIs:** `10.5281/zenodo.21537411`, `10.5281/zenodo.21626653`
**Authors:** Stephen Hope (Founder/Custodian), Bilal Khan (Lead Researcher & Benchmark Harness Author —
fpylll/BKZ/RHF)
**Execution node:** Helix-CORE (Azure `Standard_E16ads_v7`, 16 vCPU AMD EPYC, 128 GiB)
**Provenance:** artefacts uploaded 2026-07-27 (CSVs, notebook) and 2026-07-30 (unified report v1.1);
register rewritten 2026-12-15 by Spider-local (Hermes Agent, `deepseek-flash`, on helixclaw) under
Custodian steering, from the artefacts only.

---

## 1. The 8×8 matrix check

`Final_Hybrid__TIPQC_Model.ipynb` holds an 8×8 `VERIFIED_MATRIX` as a **literal** and checks it with
`verify_topological_matrix`: shape 8×8, `max|UU† − I₈| < 1e-6`, and prints the trace.

| Property | As stored | Rechecked 2026-12-15 |
|---|---|---|
| Imaginary parts | all zero | max \|imag\| = 0.0 |
| Trace | −1.0 + 0.0j | exactly −1 |
| `max\|UU† − I₈\|` | 7.374195032383568 × 10⁻⁹ | 1.11 × 10⁻¹⁶ on the exact entries |
| Determinant | — | +1 |

What the check actually shows, by recomputation:

- Every entry of the literal is `(a + b√3)/8` with integers `a, b` (the values are multiples of √3/8 and of
  1/8: 0.21650635 = √3/8, 0.43301270 = √3/4, 0.64951905 = 3√3/8, 0.8660254 = √3/2). Over Q(√3),
  `64·(UUᵀ − I₈)` is the zero matrix: the matrix is **exactly orthogonal**, determinant +1 — a real element
  of SO(8) ⊂ SU(8), trace exactly −1.
- The measured 7.37 × 10⁻⁹ is therefore **the rounding of the eight-decimal literals**, not a property of a
  computation. The "VERIFIED (< 1e-6)" line reports the precision with which the array was typed.
- **The matrix is not derived from the braid word anywhere in this directory.** `BRAID_WORD`
  (`[1,3,5,7,−6,4,−2,5,3,1]`, 10 crossings, writhe 6) is read only by `compute_writhe` and by
  `generate_topological_seed`. The unified report says the matrix was obtained by translating `B` into
  `U(B) ∈ SU(8)` "via generator composition"; that composition is not in this repository, so the
  representation claim is currently an assertion with no artefact behind it.

## 2. Lattice reduction (LLL/BKZ, fpylll)

`bkz_results.csv` and `rhf_results.csv` (identical rows): dimension 64, deterministic lattice built from
the matrix and the braid word.

| block size | LLL ms | BKZ ms | first vector norm | root-Hermite factor |
|---|---|---|---|---|
| 20 | 2.655 | 4.078 | 9775.774 | 1.00035250 |
| 40 | 2.655 | 4.515 | 9775.774 | 1.00035250 |
| 60 | 2.655 | 4.867 | 9775.774 | 1.00035250 |

`experiment_metadata.json` states the lattice is diagonal-dominant and **not** a q-ary lattice, and the CSV
carries the same note. The first-vector norm is identical at every block size because BKZ found nothing to
improve on the LLL-reduced basis (`max_loops=1`, basis already near-orthogonal).

Read plainly: a root-Hermite factor of 1.00035 with no change from block 20 to block 60 is the signature
of a lattice that is **easy** to reduce. This table is a reduction-time measurement on a constructed
near-orthogonal basis. It is not a hardness measurement and it does not bear on ML-KEM's security
(the CSV's own `interpretation` column says "Generic q-ary benchmark, not a formal ML-KEM security proof").

## 3. ML-KEM / ML-DSA latency — what was measured, and what was not

30 samples per arm. `mlkem_latency_results.csv`:

| mode | mean ms | median ms | min | max | sd |
|---|---|---|---|---|---|
| baseline | 0.03918 | 0.01969 | 0.01937 | **0.56834** | 0.09831 |
| topological_seed | 0.02274 | 0.02203 | 0.02171 | 0.02962 | 0.00184 |
| CSV "overhead" | −41.95% | | | | |

`mldsa_latency_results.csv`: baseline mean 0.09776 (median 0.08194, max 0.22866, sd 0.04260) vs seeded mean
0.09077 (median 0.07374, max 0.29398, sd 0.04951); CSV "overhead" −7.15%.

Three things the code says, which the summary row does not:

1. **The seed never enters the KEM.** In `benchmark_mlkem` the seeded arm computes
   `SHA-512(serialize(trace) ‖ braid ‖ nonce)`, hashes it again with the scheme name, assigns the result to
   `_` (`_ = derived_seed`, with the comment "liboqs ML-KEM internally manages its own cryptographic
   randomness"), and then runs the same `oqs.KeyEncapsulation` → `generate_keypair()` → `encap_secret()`
   call. Both arms perform the same cryptographic operation; the seeded arm additionally pays a hash.
   There is no hybrid seed injection in this path, so a latency difference cannot be attributed to one.
2. **The ML-KEM mean gap is one sample.** The baseline arm's spread (sd 0.098) against a median of 0.0197
   is driven by its maximum, 0.568 ms — consistent with the loop timing object construction on its first
   iteration. Removing that single sample leaves a baseline mean of ≈ 0.0209 ms, i.e. the seeded arm is
   *slower*, which is what the medians say directly (0.02203 vs 0.01969, +12%).
3. **The canonical report disagrees with the CSV.** Report v1.1 (2026-07-30) prints ML-KEM 0.0826 ms
   baseline vs 0.0847 ms seeded (+2.44%) and ML-DSA 0.3567 vs 0.3796 (+6.42%) — overhead in both cases.
   The CSV (2026-07-27) reports reductions. The two are different runs of different harness versions;
   `experiment_metadata.json` carries no timestamps, so neither can be dated or reproduced from what is
   in the repository.

**Conclusion for the register:** the ~40% latency reduction claim is withdrawn. What remains is
sub-millisecond timings for ML-KEM-768 and ML-DSA-65 through liboqs-python on this node, with the seeded
arm's only measured effect being the cost of its own hash.

## 4. Seeds, entropy, collisions

`entropy_results.csv`: 1,000 seeds, 64 bytes each (64,000 bytes): 1,000 unique, 0 collisions; entropy
7.9970317 bits/byte (normalized 0.99963); byte frequency min 212, max 293; chi-square uniformity 263.50 on
255 degrees of freedom. `seed_collision_results.csv`: 1,000 inputs, 1,000 unique seeds.

That is a uniformity check on SHA-512 output at this sample size — ordinary, and a statement about the
hash function, not about the braid word.

Seed and receipt functions, as written: `SHA-512(serialize(Trace(U)) ‖ B ‖ nonce)` for the seed;
`SHA-256(B ‖ σ)` for the receipt.

## 5. "Jones polynomial" complexity

`jones_complexity_results.csv` runs 4 → 14 crossings: states 2^c, runtime 0.0129 ms → 4.357 ms.
`synthetic_kauffman_bracket(crossings)` enumerates 2^crossings states and assigns each an exponent
`4·(ones − crossings/2)` with coefficient ±1; `normalize_jones` then shifts by `3·writhe`.

This is a **synthetic state-sum**, not the Kauffman bracket of a knot, and no knot invariant of the braid
is computed anywhere in the directory. The table times the notebook's own loop. It supports no statement
about the hardness of computing knot invariants, and none about unknotting being non-polynomial.

## 6. What is not claimed

- No adversarial cryptanalysis, no reduction, no security estimate — by us or by the benchmark.
- No evidence that braid-group invariants supply a post-quantum hardness assumption; no proof that a
  "dual layer" is stronger than ML-KEM/ML-DSA alone. In the tested path the two layers are connected by a
  hash of **public** data (`Trace(U)`, `B`, a nonce) whose output is then discarded, which is not a
  coupling in any cryptographic sense.
- The governance paragraph that previously sat in this register — Gauss linking numbers binding reasoning
  paths, "infinite potential wells (V → ∞)" making unaligned states "mathematically impossible" — is
  design framing. It is not measured here, and it is not a cryptanalytic statement.
- Nothing in this directory depends on quantum hardware; the benchmarks ran on a classical node.

## 7. The motivating event (external, cited)

Project Eleven's Q-Day Prize, a 1 BTC bounty, was awarded on **24 April 2026** to Giancarlo Lelli for
breaking a 15-bit elliptic-curve key on publicly accessible quantum hardware (reported by CoinDesk and
The Quantum Insider, 24 April 2026; 512× the previous public demonstration). The previous version of this
register dated the event 2026-04-25. One caveat carried in that coverage: the recovery method relies on
classical verification of outputs indistinguishable from random noise — the result is not a Shor speedup
demonstration. This is an external report. We did not verify it and it is not our measurement.

## 8. Owed

- The generator-composition code that produces `U` from `B`, if it exists: without it the SU(8)
  representation claim is unsupported (recompute the literal from the braid word and assert equality).
- A real coupling, if the hybrid claim is to be tested: a KEM/signature API that accepts the derived seed,
  and a timing loop with a discarded warm-up iteration.
- A lattice with a stated, standard construction (q-ary or random) if lattice hardness is to be measured
  at all; the present basis is diagonal-dominant by design.
- A harness version and timestamp in `experiment_metadata.json`, so the CSV and the report cannot silently
  describe different runs again.

## 9. Related

`docs/rfc/quantum_topology_injection.pdf`, `docs/rfc/governance_topological_entanglement.pdf`,
`archive/HELIX_Hybrid_Topological_PQC_Unified_Report.pdf`.
