# Oxford Battery Hamiltonian — the equations

Source: *The Oxford Battery Hamiltonian* v1.0 (`10.5281/zenodo.21730014`) and the deposited probe
`helix_battery_diffusion_probe.py`, which implements it. Code Apache-2.0, text CC-BY-NC-4.0.

Status: the simulation **results** claimed by v1.0 are withdrawn (`AUDIT_2026-12-11.md`). What is
below is the model's own mathematics, printed as the paper states it, with the implementation's
constants where the paper and the code differ.

## 1. State and drift

$$\hat{H}_{\text{batt}} = \hat{H}_{\text{topo}} + \hat{H}_{\text{fold}} + \hat{H}_{\text{free}}$$

| term | role |
|---|---|
| $\hat{H}_{\text{topo}}$ | knot invariant (Jones polynomial) — state of charge as topological complexity |
| $\hat{H}_{\text{fold}}$ | non-Hermitian shear — overpotential, the cost of forcing ions against lattice strain |
| $\hat{H}_{\text{free}}$ | free-particle drift — ionic diffusion |

$$\gamma = 1 - \mathrm{SOC}$$

$\gamma = 0$: identity state $\mathbb{I}_8$. $\gamma_{\text{crit}} = 1/3$: the Master Reset trigger.
Drift threshold $\gamma > 0.17$ enters the risk rule (§5).

## 2. Kinetics

$$j_{\text{BV}}(\eta) = j_0 \left[ \exp\!\left(\frac{\alpha_a n F \eta}{R T}\right) - \exp\!\left(-\frac{\alpha_c n F \eta}{R T}\right) \right]$$

$$\eta_i = V_{\text{app}}(t) - V_{\text{eq}}(c_i) - I_{\text{app}} R_{\text{SEI}},
\qquad V_{\text{eq}}(\mathrm{SOC}) = 0.10 - 0.10\,\mathrm{SOC}$$

($V_{\text{eq}}$ is the implementation's linear equilibrium curve; the paper leaves $V_{\text{eq}}$
symbolic.)

## 3. The drive

$$V_{\text{app}}(t) = V_{\text{DC}}(t) + V_{\text{AC}}(t)\,\mathcal{E}(t),
\qquad V_{\text{AC}}(t) = V_0 \sin(2\pi f t), \quad f = 300\ \text{Hz}$$

The envelope $\mathcal{E}(t)$ is the four-phase prime-indexed pulse sequence on the heartbeat:

$$T_{\text{env}} = 8/f = 26.667\ \text{ms}, \quad T_{\text{phase}} = T_{\text{env}}/4 = 6.667\ \text{ms}$$

$$w_p = \frac{\ln p}{\ln 5}\ \text{for}\ p \in \{2,3,5\}:\quad w_2 = 0.4307,\ w_3 = 0.6826,\ w_5 = 1$$

$$\mathcal{E}(t) = w_p + \bigl(w_{p+1} - w_p\bigr)\cdot\tfrac{1}{2}\Bigl(1 - \cos\bigl(\pi (t \bmod T_{\text{env}} - p\,T_{\text{phase}})/T_{\text{phase}}\bigr)\Bigr)$$

ramping $w_2 \to w_3$ on phase 1 and $w_3 \to w_5$ on phase 2; phase 3 holds $\mathcal{E} = w_5 = 1$,
phase 4 holds $\mathcal{E} = 1$ (the code's `nxt = c` for the last two phases). As implemented the
applied voltage is

$$V_{\text{helix}}(t) = \bigl(0.035 + 0.025\,\mathcal{E}(t)\bigr) + 0.025\,\mathcal{E}(t)\sin(\omega t),
\qquad \omega = 2\pi f$$

Phase table (§3 of the paper), trace values of $\hat{H}_{\text{batt}}$:

| phase | state | trace |
|---|---|---|
| 1 | knotted, discharged | $\mathrm{Tr}/8 = -0.5$ |
| 2 | partial reset | $\mathrm{Tr}/8 = +1.0$ |
| 3 | anti-identity | $2\,\text{ev} \approx +1$, $6\,\text{ev} \approx -1$ |
| 4 | Master Reset | $|\mathrm{Tr}| = 8.0000$, all eigenvalues $1$ |

The voltage read at the terminals is the real-axis projection of $\mathrm{Tr}(\hat{H}_{\text{batt}})$.

## 4. Continuum model

$$\frac{\partial c}{\partial t} = D_{\text{Li}} \frac{\partial^2 c}{\partial x^2}
  + \frac{j_{\text{BV}}(\eta)}{F\, c_{\max}}
\qquad \text{on } x \in [0, L],\ L = 80\ \mu\text{m},\ N = 51\ \text{(paper)}$$

Discretised explicitly in the probe with $N = 50$, $\Delta x = L/(N-1)$, $\Delta t = 20\ \mu\text{s}$:

$$c_i^{\,k+1} = c_i^{\,k}
  + \frac{D_{\text{Li}}\,\Delta t}{\Delta x^2}\bigl(c_{i+1}^{k} - 2 c_i^{k} + c_{i-1}^{k}\bigr)
  + \frac{j_i^{k}\,\Delta t}{F\, c_{\max}},
\qquad c \leftarrow \mathrm{clip}(c, 0.001, 0.999)$$

with one-sided differences at both ends — no-flux at $x=0$, and what the probe's comment calls a
"Dirichlet-like (simplified)" condition at $x=L$.

## 5. Dendrite risk accumulator

$$\frac{dR_i}{dt} =
\begin{cases}
k_{\text{grow}}\dfrac{|j_i|}{j_{\text{thresh}}}\dfrac{\gamma_i}{\gamma_{\text{crit}}},
  & |j_i| > j_{\text{thresh}} \ \text{and}\ \gamma_i > 0.17 \\[6pt]
-k_{\text{decay}}\, R_i, & \text{otherwise}
\end{cases}$$

discrete step as implemented, clipped at zero:

$$R_i^{\,k+1} = \max\Bigl(0,\ R_i^{\,k} + \Delta t\Bigl[k_{\text{grow}}\tfrac{|j_i|}{j_{\text{thresh}}}\tfrac{\gamma_i}{\gamma_{\text{crit}}}
  \mathbf{1}_{\{|j_i| > j_{\text{thresh}},\ \gamma_i > 0.17\}} - k_{\text{decay}} R_i^{\,k}\Bigr]\Bigr)$$

with $j_{\text{thresh}} = 2.5\,I_{1\text{C}}$.

## 6. Master Reset (phase 4)

$$\text{phase 4:}\qquad c_i \leftarrow (1-\alpha)\,c_i + \alpha\,\bar{c},
\qquad R_i \leftarrow \beta\, R_i$$

$$\alpha = 0.3 \ \text{(homogenisation)}, \qquad \beta = 0.05 \ \text{(risk annihilation)}$$

The probe fires it on every step of phase 4 (`pidx == 3`; its second guard, `t_mod > 0.75 T_phase`,
is already satisfied from the start of phase 4), which is $T_{\text{phase}} / \Delta t = 333$ steps
per $T_{\text{env}}$.

## 7. Constants

| | value |
|---|---|
| $F$, $R$, $T$ | 96485.33212 C/mol, 8.314462618 J/mol/K, 298.15 K |
| $\alpha_a$, $\alpha_c$, $n$ | 0.5, 0.5, 1 |
| $j_0$ | 0.8 A/m² |
| $c_{\max}$ | 305 mol/m³ |
| $R_{\text{SEI}}$ | 8 Ω·m² |
| $L$, $N$ | 80 µm, 50 (probe) / 51 (paper) |
| $I_{1\text{C}}$, C-rate | 20 A/m², 4C (probe) |
| $\Delta t$ | 20 µs |
| $D_{\text{Li}}$ | $1.2\times10^{-14}$ to $5\times10^{-16}$ m²/s (paper matrix); $5\times10^{-15}$ to $1\times10^{-16}$ (probe) |
| $k_{\text{grow}}$, $k_{\text{decay}}$ | 2.0, 0.05 s⁻¹ |
| $\alpha$, $\beta$ | 0.3, 0.05 |
| $f$, $T_{\text{env}}$, $T_{\text{phase}}$ | 300 Hz, 26.667 ms, 6.667 ms |
| $\gamma_{\text{crit}}$, drift threshold | 1/3, 0.17 |

## 8. The arithmetic the audit rests on

Putting §6 into §5: the reset multiplies $R$ by $\beta$ 333 times per envelope, and the spatially
deviating part of $c$ by $(1-\alpha)$ 333 times.

$$\beta^{333} = 0.05^{333} \approx 10^{-433} \;\longrightarrow\; 0.0 \ \text{in float64}
\qquad (0.7)^{333} \approx 2.62\times 10^{-52}$$

So both the "5–6 orders" suppression of $R$ and the "$\Delta c / c_{\max} < 10^{-6}$" are reached
inside the first 26.67 ms envelope by the operator alone, on any schedule — which is what the audit
checked with a random-schedule control (`AUDIT_2026-12-11.md`,
`control_random_phase.py`).

---

Extracted 2026-12-15 from the deposited v1.0 PDF and probe. The equations are the model as stated;
the results are withdrawn.
