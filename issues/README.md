# Issue register — audited artefacts

One entry per published artefact that has been audited, with where the artefact lives, the claim
that was withdrawn, what survives, and what would settle it. The audits are additive: no published
text is rewritten and no deposit is deleted, because a DOI that has been minted resolves forever and
the version chain is the evidence that the correction happened.

The method is `claim-to-confirmation-discipline`: audit the shipped code for literals, stubs and
answer leaks; establish the trivial floor before quoting any accuracy; find the structural ceiling;
register any confirmatory run *before* it runs; then annotate rather than rewrite.

**Security sweep, 2026-12-11:** [`credential-sweep-2026-12-11.md`](credential-sweep-2026-12-11.md) — 158 repos, two real exposures (three ed25519 private keys public since February; a gate key in a public repo), eight noise classes, and the rotation order. HELIX-LEDGER made private the same day; both repos carry a `SECURITY.md`. **Rotated 2026-12-15:** the three
ed25519 identities re-keyed and the old public keys revoked (HELIX-LEDGER PR #1 merged `185de68`), the
provisioning script guarded against writing inside a repo; the gate key had no live service to rotate — the
app is deleted and the value matches no account key.

| artefact | where it lives | audit | status |
|---|---|---|---|
| **Oxford Battery Hamiltonian** — `10.5281/zenodo.21730014` | `oxford/` | [`oxford-battery/AUDIT_2026-12-11.md`](oxford-battery/AUDIT_2026-12-11.md) + PDF | simulation result **withdrawn**; protocol stands. v1.1 text drafted and paste-ready in [`oxford-battery/DEPOSIT_V1_1.md`](oxford-battery/DEPOSIT_V1_1.md); licence resolved — record to CC-BY-NC-4.0, Python files Apache-2.0 |
| ARC Vault Cracked — `10.5281/zenodo.20035802` | `helixprojectai-code/ARC_VAULT_CRACKED` (repo), `lattice/ARC_VAULT_CRACKED_STAGING` | see that repo's `STATUS.md` / `PREREG.md` | 100% claim **withdrawn**; kernel verified; 49.27% vs 53.76% floor |

| **CURL curl** — `10.5281/zenodo.19467359` | `helixprojectai-code/HELIX-CURL-curl` | [`curl-curl/AUDIT_2026-12-11.md`](curl-curl/AUDIT_2026-12-11.md) | braid numbers **true but definitional**; benchmark **reproduces exactly**; three-body claim **unsupported**; credential **dead by removal** — gate app deleted 2026-12-15, key matches no account key |

| **The Gate and the Corridor** — `10.5281/zenodo.23538232` (v1.1) | `helixprojectai-core` deposit | [`gate-and-corridor/AUDIT_2026-12-11.md`](gate-and-corridor/AUDIT_2026-12-11.md) | core null-model finding **holds**; 9 of 10 cited records absent from the deposit; abstract overstates its own record; the "verbatim" classifier transcription carries its own refusal vocabulary ([check](gate-and-corridor/TRANSCRIPTION_CHECK_2026-12-15.md)). v1.2 text drafted in [`gate-and-corridor/DEPOSIT_V1_2.md`](gate-and-corridor/DEPOSIT_V1_2.md); nine records + classifier snapshot staged in `gate-and-corridor/v1_2_files/` |

**Dependency provenance, 2026-12-11:** [`2026-12-11_dependency_provenance_pass.md`](2026-12-11_dependency_provenance_pass.md) — 157 packages over 23 manifests: **zero** Chinese/Russian-vendor publishers, 7 stale (>24 months, one direct), and the estate's own `helix-ttd-gemini` on PyPI with no attribution.

## Oxford Battery — summary

The reset operator applies `risk *= 0.05` and a 30% pull toward the spatial mean on **333
consecutive steps per 26.67 ms envelope**, so risk is multiplied by `0.05^333` (underflows float64
to exactly 0.0) and gradients by `0.7^333` per envelope. The "5–6 orders of magnitude suppression"
and "Δc/c_max < 1e-6" are therefore operator arithmetic, and a random-schedule arm reproduces both
exactly (`control_random_phase.py`, run it from this directory).

Also found: the diffusion sweep varies a parameter the discretisation cannot resolve (0.03% response
across 100× in D; diffusion length 1.5% of one cell over the regrowth window); the standard and
helix arms differ in drive, charge and operator simultaneously; and the deposited probe cannot
reproduce the deposited summary — different site count, horizon, C-rate and D list, with the
producing script absent from the deposit.

**What survives:** the falsifiable experimental protocol (half-cell, 500 cycles, SEM, operando
Raman, five criteria) and a reusable negative result — any 300 Hz reset that damps a risk proxy by
0.05 per step and homogenises by 30% will report "orders of magnitude" regardless of schedule.

## Adding an entry

1. Run the audit against the *deposit's checksums* first; if the local tree is not the deposited
   bytes, that is finding number one.
2. File the audit here, leave the published artefact untouched (a reformat is a failed integrity
   check), and annotate its README rather than editing the paper.
3. If the corrected artefact asserts a performance figure, register it before running and report the
   confirmatory result even when it fails.
4. Draft the deposit version; minting it is the Custodian's hand.
