# Dig — the Jones evaluations, the finite-field side, and what 0.376 actually is

Follow-up to `BENCH_2026-12-11_trace_algebra.md`. Three things were checked: whether the √2 the
Hamiltonian layer needs exists anywhere in the trefoil's Jones evaluations, what a divisibility
statement about this stack *would* look like, and what `Ω = 47/125` means once it stops being cited
as a constant.

Trefoil Jones polynomial in the standard convention: `V(t) = −t⁻⁴ + t⁻³ + t⁻¹`.

## 1. √2 is not at e^{2πi/5} — but it nearly appears at e^{iπ/7}

| evaluation point | V(3₁) | \|V\| |
|---|---|---|
| `t = ζ₅ = e^{2πi/5}` | `−0.809017 − 1.314328i` | **1.543362** |
| `t = ζ₁₄ = e^{iπ/7}` | `+1.346011 − 0.433884i` | **1.41421356237309502** |
| `√2` | — | 1.41421356237309505 |

At 60-digit precision `|V(ζ₁₄)|² − 2 = −8.9e-17`: the value agrees with √2 to seventeen digits and
is **not** equal to it. So the number the Hamiltonian layer needs is a float64 near-miss that appears
only at a **14th** root of unity — `14 = 2·7`, where 7 is a prime the framework's three-prime triad
`{2,3,5}` excludes. The published evaluation point gives 1.5434, nowhere near it.

Exact values worth having, since the paper reports none of them:

- `|V(ζ₅)|² = 7/2 − √5/2` exactly → 1.543362
- `V(ζ₂) = −3` → the trefoil's determinant, the one divisibility fact in the neighbourhood
- `V(ζ₃) = +1`, `V(ζ₄) = −1`, `V(ζ₆) = −i√3`, `|V(ζ₈)| = √3`, `|V(ζ₁₀)| = φ`

## 2. The divisibility statement that would carry information

A primitive 5th root of unity reduces modulo `p` iff `p ≡ 1 (mod 5)`. Otherwise it lives in a
degree-2 or degree-4 extension:

| `p mod 5` | `ord₅(p)` | field for `ζ₅` |
|---|---|---|
| 1 | 1 | `F_p` |
| 4 | 2 | `F_p²` |
| 2, 3 | 4 | `F_p⁴` |
| 0 (`p = 5`) | — | no reduction; 5 is not a unit |

Verified on p = 2, 3, 7, 11, 13, 19, 29, 31, 41, 61, 71, 101, 151, 191, 251, 401. That is the shape a
real invariant takes on this stack: `V(K)` at a root of unity is a Gauss-sum-flavoured quantity, and
its arithmetic depends on `p mod 5` in exactly this way. Nothing in the corpus uses it, and it is
where a constant like 0.376 could honestly acquire meaning — as a residue-class-dependent average,
not a universal number.

## 3. `Ω = 47/125` is a measure, not a constant

`dim ker K / dim V = 47/125 = 0.376` is exactly the probability that a Haar-random vector in `C^125`
lands in a 47-dimensional subspace. As a β-distributed projection, `|P_E ψ|² ~ Beta(47, 78)`:

- mean **0.376**
- sd **0.043152** — **11.5%** of the mean, 1σ band `0.333 … 0.419`

So even for a generic state the figure moves by ±0.043. Measured against the estate's own encodings
(58 grid tensors from the seven vendored ARC tasks, projected through `P_E`):

- mean **0.384325**, sd **0.046577**, range **0.2568 … 0.4648**
- **19 of 58** encodings lie outside the Haar 1σ band
- 31 of 58 above 0.376

The encodings are structured, not Haar-random, and they scatter ±20% around 0.376. Citing 0.376 as a
property of the pipeline is therefore wrong at the level of its own data by more than the effect it
would be used to explain.

## Corrected in passing

An earlier note in this session claimed the bisection located √2 at a *non-integer* n. That was a
rounding artefact of the search: n = 14 exactly, with the near-miss above. The correction is recorded
here rather than in place, because the earlier claim was published to the chat and not to the file.

## 4. The mod-p table, built — and it degenerates

Exact structure of the trefoil's value at a primitive 5th root of unity:

- `V(3₁)(ζ₅) = −√5/4 − 1/4 − i·√(50−10√5)/4`
- minimal polynomial over `Q`: **`x⁴ + x³ + 6x² + 6x + 11`** — degree 4, as it should be, since
  `Q(ζ₅)/Q` is Galois of degree 4
- discriminant **78125 = 5⁷** — ramified only at 5
- trace `Σ_k V(ζ₅^k) = −1` exactly, norm `∏_k V(ζ₅^k) = 11` exactly (the smallest prime ≡ 1 mod 5)
- the four Galois conjugates are two distinct magnitudes: `|V| = 1.543362` (k = 1, 4) and
  `|V| = 2.148961` (k = 2, 3). So `|V| = 1.5434` is **one of two conjugate magnitudes, not a
  canonical number**; only the trace and the norm are Galois-invariant.

Splitting type of that quartic modulo `p` for every prime `p ≡ 1 (mod 5)` below 400
(11, 31, 41, 61, 71, 101, 131, 151, 181, 191, 211, 241, 251, 271, 281, 311, 331):

| type | primes |
|---|---|
| `1,1,1,1` (splits completely) | all 17 |

**It carries no information beyond `p ≡ 1 (mod 5)`.** That is forced: when `p ≡ 1 mod 5`, `ζ₅ ∈ F_p`,
so all four conjugates are already in `F_p` and the quartic must split. Conversely for `p ≢ 1 mod 5`
there is no `ζ₅` to evaluate at. So the residue pattern is exactly the residue-class condition and
nothing more — an "invariant" that restates its own hypothesis.

## Where the arithmetic is not trivial

The uniform splitting is an artefact of holding the level fixed at 5. The non-trivial structure on
this stack lives at **varying level**: `q = e^{2πi/r}` for `r` the order of the quantum parameter,
where the Melvin–Morton expansion and the Ohtsuki series are defined, and where the value depends on
`r` in a way that is not reducible to a residue class. That is the computation nobody in the corpus
has done, and it is the only route on this stack by which a constant like `0.376` could acquire
meaning rather than decoration.

Recorded as a negative result: the fixed-level mod-p table is now built, and it is empty of content.
