# Zenodo v1.1 — deposit text for the Oxford Battery Hamiltonian

The deposit is the Custodian's hand: minting a version and editing published metadata are his to do.
This file carries the text and the field-by-field changes so the edit is a copy-paste.

Record: `10.5281/zenodo.21730014` (concept `10.5281/zenodo.21730013`), created 2026-08-01T01:26Z,
v1.0, declared CC-BY-4.0. Audit: `AUDIT_2026-12-11.md` beside this file.

The licence call is settled (Custodian, 2026-12-15): **Apache-2.0 for code, CC-BY-NC-4.0 for
everything else.** One record carries one licence field, so the record moves to CC-BY-NC-4.0 and
the description names the Python files as Apache-2.0.

## What changes on the record

| field | current | change to |
|---|---|---|
| version | `v1.0` | `v1.1` |
| publication date | 2026-08-01 | 2026-12-15 |
| description | the v1.0 abstract, claiming 5–6 orders of suppression | the text below |
| files | 7 files | add `AUDIT_2026-12-11.pdf`, `control_random_phase.py`, and the annotated `README.md`; keep every v1.0 file, unmodified |
| licence | CC-BY-4.0 | **CC-BY-NC-4.0** — the Custodian's rule of 2026-12-15. The deposit splits two ways: `helix_battery_diffusion_probe.py`, `oxford_battery_whitepaper_figures.py` and `control_random_phase.py` are Apache-2.0 (stated in the description); the whitepaper, protocol, figure, `long_horizon_summary.csv` and `README.md` are CC-BY-NC-4.0, which is what the record field carries. The v1.0 whitepaper PDF's front page says Apache-2.0; that line was wrong for a document and is superseded by this description, not by editing the deposited PDF. |
| related identifiers | four links | keep; add the audit location |

## Description (paste as markdown)

```markdown
**Status: the simulation result in this record is withdrawn (v1.1, 2026-12-15; audit 2026-12-11).**

The v1.0 abstract reports that a 300 Hz "constitutional heartbeat" suppresses dendrite risk by 5–6
orders of magnitude and flattens concentration gradients to Δc/c_max < 1e-6, across four orders of
Li diffusivity. An audit of the code deposited with v1.0, plus a schedule control, shows that all
three results are properties of the reset operator rather than of the electrochemistry:

- the reset applies `risk *= 0.05` and a 30% pull of the concentration field toward its own spatial
  mean on **333 consecutive time steps per 26.67 ms envelope**;
- risk is therefore multiplied by `0.05^333`, which is below the smallest representable float64 —
  exactly 0.0 — and gradients by `0.7^333` (~2e-52) inside the first envelope. The "5–6 orders" and
  the "Δc < 1e-6" are arithmetic of the operator, reached in ~26 ms, not an outcome of 3600 s of
  physical evolution;
- a control arm with identical damping and homogenisation applied at **uniformly random times**
  instead of on the prime-indexed schedule produces the identical result (`max_R = 0.0`), so the
  topological phase structure is not the mechanism;
- the diffusivity sweep varies a parameter the discretisation cannot resolve: diffusion length is
  1.5% of a cell over the regrowth window, and the standard arm's peak risk changes by 0.03% across
  a 100× change in D. "Diffusivity-invariant" is true and empty;
- the two arms differ in drive shape, delivered charge and reset operator simultaneously, so nothing
  in the comparison isolates a topological contribution;
- the deposited probe cannot reproduce the deposited summary — 50 sites / 400 s / 4C in the code
  against 51 sites / 3600 s / 3C and 5C in the table, with the producing script absent from the
  deposit. The deposited probe's standard arm is spatially uniform by construction, so its Δc is
  identically 0.0 and the reported 0.05–0.39 cannot come from it.

**What stands.** The experimental protocol — half-cell Li-metal || electrolyte || LiFePO₄, 500
cycles, SEM dendrite quantification, operando Raman, with five stated criteria — is unaffected by a
simulation defect and remains a falsifiable proposal. The audit also leaves a reusable negative
result: any 300 Hz reset that damps a risk proxy by 0.05 per step and homogenises a field by 30%
will report "orders of magnitude" suppression and vanished gradients, on any schedule. Recording
that bound is more useful than the claim it replaces.

**What would be needed** for a simulation of this kind to mean anything: a drive-matched control with
the reset as the only difference; a grid that resolves the diffusion length (DX ≤ √(D·DT) ≈ 0.5 nm
at D = 1.2e-14 m²/s, i.e. ~10⁵ sites over 80 µm, or an implicit solver); a risk model that is not
itself a damped accumulator; and at least one arm where a random schedule still shows an effect.

**Reproduction.** Audit and control run: `github.com/helixprojectai-code/helix-adapter`, path
`issues/oxford-battery/` (`AUDIT_2026-12-11.md`, `control_random_phase.py`). All seven v1.0 files are
byte-identical to this record's checksums; none were modified by the audit.

**Licence.** Everything in this deposit is CC-BY-NC-4.0, which is what the record's licence field
now carries, except the Python source files —
`helix_battery_diffusion_probe.py`, `oxford_battery_whitepaper_figures.py` and
`control_random_phase.py` — which are Apache-2.0. The v1.0 whitepaper PDF's front page names
Apache-2.0 for the whole document; that is superseded by this paragraph, and the deposited PDF is
left as it was.

The v1.0 description is preserved below, unedited, as the record of what was claimed.
```

## Do not

Do not delete v1.0, and do not overwrite its files. The version chain is the evidence that the
correction happened. Do not edit the deposited PDF to fix its licence line — the resolved licence is
stated in the v1.1 description instead, and any future PDF gets the right line at source: code
Apache-2.0, everything else CC-BY-NC-4.0. Do not set the record back to CC-BY-4.0.

## Minted and published 2026-12-16 — DOI `10.5281/zenodo.25301282`

On the Custodian's word ("mint oxford", then "PUSH THE ZENODO"): new version created on record
`21730014` (concept `21730013`) as deposition id `25301282`, then **published** 2026-12-16 —
`POST …/25301282/actions/publish` → 202, state `done`, `submitted: true`.
**DOI `10.5281/zenodo.25301282`**; concept DOI `10.5281/zenodo.21730013`, whose `versions/latest`
resolves to `25301282`; `doi.org` returns a 302 to zenodo. Verified unauthenticated from the records
API after publish: v1.1, publication_date 2026-12-16, licence `cc-by-nc-4.0`, description 5,736
chars, 11 files with the expected md5s. v1.0 (`21730014`) is untouched: version v1.0, cc-by-4.0,
seven files.

- **11 files**: the seven v1.0 files carried over with md5 identical to the published record,
  plus `AUDIT_2026-12-11.pdf`, `AUDIT_2026-12-11.md`, `control_random_phase.py` and
  `README_V1_1.md` (the annotated README; the v1.0 `README.md` is left untouched, so the new
  file has its own name).
- **version** `v1.1`, **publication_date** `2026-12-16` (the mint day; the withdrawal sentence
  in the description carries that same date, not the 2026-12-15 the draft was written on).
- **description** 5,736 chars: the markdown block above, with the original v1.0 description
  appended below a rule, unedited.
- **licence** `cc-by-nc-4.0`; description names the three Python files as Apache-2.0.
- **related_identifiers** 5: the four inherited plus `isSupplementedBy` →
  `https://github.com/helixprojectai-code/helix-adapter/tree/main/issues/oxford-battery`.
- Script: `~/.hermes/cache/scratch/oxford_mint.py` (token read in-process, never printed).
