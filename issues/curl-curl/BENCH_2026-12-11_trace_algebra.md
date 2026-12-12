# Bench — CURL curl 8×8 trace algebra, and the 47/125 coincidence

Two objects on the bench: the braid-matrix constant set the estate still quotes, and the Casimir
sidecar's `Ω = 47/125`. Bench script: `/tmp/curl_bench/bench_curl.py` (reimplemented from the
deposited prototype's own construction, not imported from it).

## Bench A — the four CURL curl constants

| claim | measured | verdict |
|---|---|---|
| `\|Tr(M(γ))\| = 4` constant to < 1e-15 across γ ∈ [0,1] | min 3.999999999999996, max 4.000000000000004, spread **8.0e-15**; all eight \|eigenvalues\| = 1 | **DERIVED but TRIVIAL** — a product of unitaries is unitary. No physical content, no knot content. |
| phase rotates at **3π/4** per unit γ, residual 0 | fitted slope **2.356194490192** rad = **0.750000000000 π**; max residual **5.3e-15** | **DEFINITIONAL** — every crossing is multiplied by the inserted `e^{i(π/4)(1+γ)}`, and the trefoil has three crossings. Slope ≡ crossings × π/4. |
| γ = 1/3 is where the trace crosses the real axis, `Tr/8 = −1/2` | at γ = 1/3: `Tr = −4.000000000000 + 2.0e-15 i`, `Tr/8 = −0.500000000000`, angle exactly π | **DEFINITIONAL** — it is the root of `n(1+γ)/4 = 1` for n = 3. |
| `M⁴(γ=1/3) = I₈`, all eight eigenvalues = 1 | `‖M⁴ − I‖ = 3.0e-15`; eigenvalues of `M(1/3)` are **exactly ±1**; `‖M² − I‖ = 1.5e-15` | **DERIVED, from the same coincidence** — three crossings × π/3 phase = π makes `M` an involution at 1/3. Verified it is *not* an involution elsewhere (γ = 1 gives `M⁴ = I` with `M² ≠ I`). |

**The single load-bearing fact.** All four are consequences of two stipulated quantities: the π/4
phase inserted per crossing, and the trefoil having three crossings. Nothing in the bench measures a
knot, a physical system, or a timescale. The algebra is implemented correctly — the numbers reproduce
to machine epsilon — and it is internally consistent, but it is a parameterised unitary with a
phase dial, not an observation.

**Is `M⁴ = I` a real result?** It is a true theorem about *this construction* at *this* γ. Its
content is exhausted by: eigenvalues ±1 ⟸ total phase π ⟸ γ = 1/3. Reporting it as a discovery is
reporting the coefficient three lines above it.

## Bench B — is `Ω = 47/125` the disputed "Kouns constant"?

- `47/125 = 0.376` exactly, `gcd(47,125) = 1`.
- Larose (`10.5281/zenodo.17156891`): *"the so-called Kouns Constant (Ωc ≈ 0.376, E = 1.50) is not a
  universal invariant but a coordinate artifact."*

**Same number, different kinds of object — and that difference is the finding.**

- The estate's `Ω` is a **ratio of invariant dimensions**: `dim ker K / dim V₂^⊗3 = 47/125`, where
  `ker K` is a canonically defined isotypic component of the spectrum of `C`. That ratio does not
  change under a change of basis, so Larose's specific charge — coordinate dependence — does not
  apply to it.
- But it is **not representation-independent either.** The 47 depends on the choice of polynomial
  `(C−6)(C−30)` and on `V₂^⊗3` specifically. Change the strand representation and the ratio moves.
  So it is invariant under basis change and *contingent on the model*, which is a weaker claim than
  "universal constant" and a stronger one than "coordinate artifact".
- The estate's Casimir filter is credited to Kouns, so the numeric agreement is unlikely to be
  independent convergence. It reads as the same framework's 0.376 re-expressed as a dimension ratio.

**Recommendation:** wherever `Ω = 0.376` is cited, state it as *the dimension ratio of the invariant
kernel in this representation*, and state the two dependencies (the polynomial and the tensor
power). Cited as "0.376" beside a Kouns cred, it will be read as the disputed constant and the
coordinate-artifact objection will land, correctly, on a claim the estate never had to make.

## Cross-reference: the Jones value that isn't

Independent of this bench, the Hamiltonian layer's derivation of `0.17` fails at its first line —
`Jones(3₁)` at `t = e^{2πi/5}` is `−0.809017 − 1.314328i`, `|V| = 1.543362`, not `√2 = 1.414214`.
The 0.17 chain is only self-consistent with the wrong value, and `λ ≈ 0.41` back-solves from
`0.17/(√2−1)`. So the estate's standing drift tolerance has no derivation in the corpus, which CURL
curl v2 independently says when it calls the 0.17 an artefact.
