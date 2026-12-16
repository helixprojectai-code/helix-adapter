# Oxford Battery Hamiltonian — v1.1 annotated README

**Status: the simulation result in this deposit is withdrawn (v1.1; audit dated 2026-12-11).**
This file annotates the v1.0 package. The v1.0 `README.md` is left in the deposit unmodified and
still describes the package as it was claimed to work; read it as the record of what was
submitted, not as a description of what the code does.

## What changed at v1.1

- The claim that a 300 Hz "constitutional heartbeat" suppresses dendrite risk by 5–6 orders of
  magnitude, and flattens concentration gradients to Δc/c_max < 1e-6, is withdrawn. All three
  results are properties of the reset operator, not of the electrochemistry. The audit is
  `AUDIT_2026-12-11.pdf` (source: `AUDIT_2026-12-11.md`).
- The schedule control is `control_random_phase.py`: identical damping and homogenisation applied
  at uniformly random times instead of on the prime-indexed schedule reproduces the result
  (`max_R = 0.0`), so the phase structure is not the mechanism.
- The experimental protocol (half-cell Li-metal || electrolyte || LiFePO₄, 500 cycles, SEM
  dendrite quantification, operando Raman, five stated criteria) is unaffected by a simulation
  defect and remains a falsifiable proposal.
- The record's licence moves from CC-BY-4.0 to **CC-BY-NC-4.0**; the Python source files
  (`helix_battery_diffusion_probe.py`, `oxford_battery_whitepaper_figures.py`,
  `control_random_phase.py`) are Apache-2.0, stated in the record description.

## Files, annotated

| file | what it is at v1.1 |
|---|---|
| `helix_battery_diffusion_probe.py` | the deposited probe, unchanged; 50 sites / 400 s / 4C. Its standard arm is spatially uniform by construction, so its Δc is identically 0.0 and it cannot produce the reported 0.05–0.39. The script that produced `long_horizon_summary.csv` is not in the deposit |
| `oxford_battery_whitepaper_figures.py` | figure generation, unchanged |
| `oxford_battery_hamiltonian_whitepaper_v1_DOI.pdf` | v1.0 whitepaper, unchanged; its front page names Apache-2.0 for the whole document, superseded by the description |
| `oxford_battery_experimental_protocol.pdf` | the protocol; stands, unaffected by the simulation defect |
| `oxford_battery_figure_01_complete.png` | figure, unchanged |
| `long_horizon_summary.csv` | the reported long-horizon table; not reproducible from the deposited probe (51 sites / 3600 s / 3C and 5C against the code's 50 sites / 400 s / 4C) |
| `README.md` | the v1.0 package README, unchanged |
| `AUDIT_2026-12-11.md`, `AUDIT_2026-12-11.pdf` | the audit of the deposited code (new at v1.1) |
| `control_random_phase.py` | the schedule control: reset applied at random times (new at v1.1) |

## Reproduction

Repository: `github.com/helixprojectai-code/helix-adapter`, path `issues/oxford-battery/`
(`AUDIT_2026-12-11.md`, `control_random_phase.py`). All seven v1.0 files are byte-identical to
the v1.0 record's checksums; none were modified by the audit.

## Licence

Everything in this deposit is CC-BY-NC-4.0 except the Python source files
(`helix_battery_diffusion_probe.py`, `oxford_battery_whitepaper_figures.py`,
`control_random_phase.py`), which are Apache-2.0.
