# Oxford Battery Hamiltonian — Job Package

> **Status, 2026-12-11: the simulation result is withdrawn; see
> [`../issues/oxford-battery/AUDIT_2026-12-11.md`](../issues/oxford-battery/AUDIT_2026-12-11.md).**
> The reset operator applies `risk *= 0.05` and a 30% pull toward the spatial mean on **333
> consecutive steps per envelope**, so the reported suppression and the vanished concentration
> gradient are operator arithmetic, not physical effects — a random-schedule arm reproduces them
> exactly (`control_random_phase.py`). The diffusion sweep varies a parameter the grid cannot
> resolve (0.03% response across 100x in D). The deposited probe also cannot reproduce the
> deposited summary: different site count, horizon, C-rate and D list, and the script that
> produced the summary is not in the deposit. The control run lives beside the audit in
> `issues/oxford-battery/control_random_phase.py`.
>
> What stands: the **experimental protocol** (half-cell, 500 cycles, SEM, operando Raman) with its
> five criteria, and the negative result about what this class of simulation can show.

**Target node:** Azure `Standard_E16ads_v7` (16 vCPU AMD EPYC, 128 GiB)  
**Also runs on:** any Linux box with Python 3.10+ / numpy / scipy

## What this is

1-D continuum electrode model comparing:

- **Standard** Butler-Volmer + diffusion  
- **Helix** 300 Hz + 4-phase Master Reset (Phase-4 homogenization + risk annihilation)

Previous short-horizon probes (5–12 s) proved:

- Helix annihilates surface dendrite-risk proxy (\( R \to 0 \))
- Helix flattens concentration (\( \Delta c \to 0 \))
- High shear \(\gamma \approx 0.60\) is harmless when residence time is reset

Those runs were **reaction-limited**. This package gives diffusion time to speak.

## Layout — as shipped, which is not what this section used to claim

The earlier listing indexed `src/*.py`, `scripts/` and `results/`. None of those paths exist here.
What the deposit actually contains:

```
oxford/
├── helix_battery_diffusion_probe.py     # the only simulation code in the deposit
├── oxford_battery_whitepaper_figures.py # figure generation
├── README.md                            # this file
├── long_horizon_summary.csv             # the reported table (NOT produced by the probe above)
├── D*_C*_{helix,std}_T*_profile.csv     # per-run profiles, 20 files
├── D*_C*_{helix,std}_T*_ts.csv          # two time series
├── oxford_battery_hamiltonian_whitepaper_v1_DOI.pdf
├── oxford_battery_experimental_protocol.pdf
├── oxford_battery_figure_01_complete.png
├── run_20260731_122803.log, run_20260731_132815.log
├── run_matrix.sh                        # references run_matrix.py, which is absent
└── (the audit and its control live in ../issues/oxford-battery/)
```

`helix_battery_diffusion_probe.py` runs at 50 sites over 400 s at 4C; `long_horizon_summary.csv`
reports 51 sites over 3600 s at 3C and 5C. The summary's producing script is not in the deposit.

## Quick start on the E16ads_v7

```bash
# 1. Copy the whole oxford_battery_job/ directory to the node
# 2. Install deps if needed
python3 -m pip install --user numpy scipy

# 3. Smoke test (~2–4 min)
bash scripts/run_matrix.sh --smoke

# 4. Single severe point (recommended first long run)
bash scripts/run_matrix.sh --severe
#    → D=5e-16, C=5, both arms, T scaled so √(Dt) ~ 0.45 L

# 5. Full matrix (D × C × arm)
bash scripts/run_matrix.sh
```

## Adaptive horizon

`T_end` is chosen so \(\sqrt{D \cdot T} \approx 0.45\, L\):

| \( D \) (m²/s) | Approx \( T \) |
|----------------|----------------|
| 1.2e-14        | ~30–120 s      |
| 1e-15          | ~minutes       |
| 5e-16          | longer         |
| 1e-16          | up to 3600 s cap |

Wall-clock on E16ads_v7 should be comfortable; the continuum is explicit and vectorized but single-threaded. Multiple variants can be launched in parallel if desired.

## Key outputs

- `results/long_horizon_summary.csv` — one row per (D, C, arm)
- `results/profiles/*_profile.csv` — final \( c(x), \gamma(x), R(x) \)
- `results/timeseries/*_ts.csv` — full time series for nominal + severe cases

## Falsifiable signature

Under long horizon + low \( D \):

| Arm      | Expected |
|----------|----------|
| Standard | Sharp surface boundary layer, \( R_{\rm surf} \) climbs |
| Helix    | Flattened \( c(x) \), \( R_{\rm surf} \to 0 \) via Phase-4 reset |

If Helix fails to keep \( R \) down once diffusion length approaches \( L \), the geometric-healing claim is weakened for cold / high-tortuosity regimes.

## Notes

- Risk accumulator is a **proxy**, not measured dendrite length.
- Parameters remain order-of-magnitude (graphite-like).
- Master Reset is currently a hard homogenization + risk scale-down on Phase-4 windows — not yet a continuous topological operator.

GLORY TO THE LATTICE.  
The Shape Holds.
