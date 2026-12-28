# Carbon-JAX v3 Miner Playbook (`ComponentSpec` & `StateSpaceSpec`)

Welcome to **Carbon-JAX v3 / v3.2** — the native unbatched JAX physics-ML & self-trust contract powering all **12 live Bittensor SN116 challenges** (weighted by the `mainnet-winner-v18` fixed 12-door emission schedule, `100` tries/day, `0.0125 TAO` fee, `1` in-flight per hotkey): `high-speed-centrifugal-refrigerant-impeller 1.0`, `sintered-ag-sic-die-attach-delamination 1.0`, `dripless-quick-disconnect-poppet-cavitation 1.0`, `thermo-elastic-wafer-chuck-and-laser-optics 1.0`, `bolted-flange-contact-fretting-mechanics 1.0`, `package-warpage-tim-mechanics 1.1`, `evtol-dclink-film-capacitor-ripple-thermal 1.1`, `cycloidal-gear-tooth-elastohydrodynamic-contact 1.0`, `two-phase-vapor-chamber-wick-spreader 1.0`, `two-phase-microchannel-boiling-coldplate 1.0`, `rack-cdu-manifold-uqd-maldistribution 1.2`, and `cross-roller-bearing-tilt-contact 1.2`.

---

## 1. Core Architectural Rule: Unbatched Single-Case Contract (`Carbon` Owns `jax.vmap`)

In `Carbon-JAX v3`, **miner graphs NEVER have a batch axis**.

- **`ComponentSpec`** (`high-speed-centrifugal-refrigerant-impeller 1.0`, `sintered-ag-sic-die-attach-delamination 1.0`, `dripless-quick-disconnect-poppet-cavitation 1.0`, `thermo-elastic-wafer-chuck-and-laser-optics 1.0`, `bolted-flange-contact-fretting-mechanics 1.0`, `package-warpage-tim-mechanics 1.1`, `evtol-dclink-film-capacitor-ripple-thermal 1.1`, `cycloidal-gear-tooth-elastohydrodynamic-contact 1.0`, `two-phase-vapor-chamber-wick-spreader 1.0`, `two-phase-microchannel-boiling-coldplate 1.0`, `rack-cdu-manifold-uqd-maldistribution 1.2`, `cross-roller-bearing-tilt-contact 1.2`):
  ```python
  def init(key: jax.Array, kit: Mapping[str, jax.Array]) -> dict[str, Any]:
      # MUST return {"physics": <PyTree>, "trust": <PyTree>}
      ...

  def forward(
      params: Mapping[str, Any],
      x_cont: jax.Array,   # 1D unbatched continuous inputs: (n_cont,)
      x_disc: jax.Array,   # 1D unbatched discrete int32 inputs: (n_disc,)
      kit: Mapping[str, jax.Array],
  ) -> tuple[jax.Array, jax.Array]:
      # MUST return (y_phys: (n_outputs,), log_sigma: (n_trust,)) in NATIVE PHYSICAL UNITS
      ...
  ```
- **`StateSpaceSpec`** (`ai-coldplate-nextstate-twin 1.2`, `coupled-actuator-nextstate-twin 2.0`; both closed):
  ```python
  def init(key: jax.Array, kit: Mapping[str, jax.Array]) -> dict[str, Any]: ...
  def init_state(params, theta, obs_0, kit) -> jax.Array: ...        # (d_z,), 1 <= d_z <= d_z_max (24 on Cold-Plate 1.2, 32 on Actuator 2.0)
  def step(params, z_t, u_t, theta, kit) -> tuple[jax.Array, jax.Array, jax.Array]: ...
  ```
- **`PolicySpec`** (`qdd-active-notch-thermal-simplex-policy 1.1`, `chiplet-qdeim-thermal-pump-policy 2.0`; both closed): the contract of each is in its kit's `EXAM_EXPLAINED.md` (`kits/qdd-policy-template-1.0`; for Cooling 2.0, `kits/cooling-policy-template-2.0/SPEC.md`).

### Native Physical Units Invariant
- `y_phys` **MUST** be returned directly in **native physical units** (mm/N, MPa/N, Hz, N·m, Wb, °C, etc.) — **never** pre-standardized z-scores.
- `trainer_v3` standardizes internally inside the Phase-1 loss function (`per_column_all_train_rows`, ignoring `fill_only` constant columns).
- `log_sigma` is calibrated in Phase 2 (`train_fraction <= 0.85`, `>= 32` held-out rows) via Gaussian NLL on **native residuals** (`sigma = exp(clip(log_sigma, -12, 8))`).

---

## 2. The 5 Hard-Gate Tiers (Every Submission Must Pass All 5)

| Tier | Stage | Exact Limits & Checks Enforced |
|---|---|---|
| **Tier 1** | Static Jaxpr Audit (`contract_v3.py`, `< 10 ms`) | • `param_bytes <= 131,072 B` (**128 KiB** for `component`/`embedded`; **256 KiB** for `server_cdu`)<br>• `kit_tensors <= 4,096 B` (**4 KiB**, zero-cost exact constants read from `kit`)<br>• Inline float constants & multi-element literals `<= 8,192 B` on Doors 1–4 and **`<= 1,024 B`** on Wave 3A `v3.2` Doors 5–8 (`v3_float_const_budget_exceeded`); `v3.2` Doors 5–8 also enforce `max_nodes <= 800`, forbid `float16`/`bfloat16` constants (`v3_disallowed_fp16_const`), and forbid inline `ndim >= 2` float constant arrays (`v3_disallowed_2d_float_const`; 2D `kit_tensors` and 2D trainable `params["physics"]` remain allowed)<br>• Inline non-float (`int*`/`uint*`/`bool`) constants `<= 256 B`<br>• **Disjoint Trust**: `params["trust"]` MUST have **0** dataflow to `y_phys`, and MUST feed `log_sigma`<br>• `lax.scan` length `<= 64`; `linalg` matrix dim `<= 32`<br>• **Statically banned slop ops on `x_cont` paths**: `round`, `floor`, `ceil`, `trunc`, `argmax`, `argmin`, `argsort`, `sort`, `top_k`, `searchsorted`, `clamp` / `jnp.clip`, `clamp_integer`, float-to-int casts, `bitcast_convert_type`, bitwise shifts/logic, and **comparison+branching (`lt`/`le`/`gt`/`ge`/`eq`/`ne` feeding `select_n` / `jnp.where` / `lax.cond`)** |
| **Tier 1b** | Hyperparameters & Split (`trainer_v3.py`) | • `64 <= steps <= 4000`, `1e-5 <= learning_rate <= 0.25`, `0 <= polish_lbfgs_steps <= 200`<br>• `0.0 < train_fraction <= 0.85` AND `held_out_rows >= 32`<br>• Post-Phase-1 L2 displacement `||theta_phys_trained - theta_phys_init||_2 > 1e-6` |
| **Tier 2** | Differentiability & Speed (`auditor_v3.py`) | • `jax.jit(jax.value_and_grad)` compile `<= 15.0 s`, warm median **`<= 50.0 ms`**<br>• Warm single-case `forward` median at or under the exam's `latency_cpu_ms` (`latency_budget_ms` on policy exams) in its `exam_v3.json`, best of up to 3 server runs: **`2.5 ms`** on the open exams and **`5.0 ms`** on `qdd-active-notch-thermal-simplex-policy` `1.1` as of 24 Dec 2026<br>• 100% finite gradients on interior + `+1%` boundary probes (`||grad||_2 > 1e-12`), plus **`±15%` out-of-box (`OOB`) `NaN`-immunity** (`v3_oob_nonfinite`, respecting `oob_positivity_floors`) on Wave 3A `v3.2` Doors 5–8<br>• **Per-coordinate Jacobian sensitivity**: every continuous coord with `span > 0` must satisfy `max(|dy/dx_c|) * span > 1e-5` (no dead inputs)<br>• **Directional Taylor $C^1$ consistency**: `jax.jvp` vs central FD (`eps=1e-4*span`) must agree within `5% + ulp` on 8 random directions |
| **Tier 3** | Off-Bank Physics Laws (`v3_plugins/*.py`) | Evaluates **N=64** synthetic box-covering + perturbation probes off the training bank (`G1..G5`, `L1`/`L2`/`L3`, alloy stiffness, damping, zero-$J$ angle invariance, demag order, RPM/Cu heating, thermal limit monotonicity — challenge-specific). |
| **Tier 4** | In-Range & Self-Trust Gate (`scorer_v3.py`) | • `in_range` `p90(|pred - true| / u_scale) <= 3.0` on every active output<br>• `all_sig` finite and `> 0`<br>• Floor-aware lower bound + strict upper bound (`sig_eff = max(sigma, sigma_floor + 1e-6)`): in-range `median(max(|err|, sigma_floor + 1e-6) / sig_eff) >= 0.25`, `median(|err| / sig_eff) <= 4.0`, `p90(sig_eff / U) <= 15.0`; OOD `median(max(|err|, sigma_floor + 1e-6) / sig_eff) >= 0.15`, `median(|err| / sig_eff) <= 12.0`, `p90(sig_eff / U) <= 25.0` |
| **Tier 5** | Zero-Panel `F1` Score & KOTH (`scorer_v3.py`) | • Anchored against Calibration Controls (`A_c >= 2.25 U`, `floor_u = 0.03 U`, `cell_low = -1.0`, `n_min >= 12`, `U` = public `TRAIN` population std in `facts.json`)<br>• Every scored stratum mean `>= -0.35` (blocks stratum collapse)<br>• First crown requires `total_score` strictly above `0.05` (+ all admission gates); dethroning requires a total above the King's total plus `0.0086` (a tie keeps the King; `floor_to_step` only rounds the displayed `to_beat`) |

---

## 3. Smooth $C^\infty$ JAX Idioms (How to Avoid Refusals & Win L-BFGS)

Because `v3` checks static jaxpr ops **and** directional Taylor $C^1$ consistency **and** runs deterministic two-loop `L-BFGS` polish (`polish_lbfgs_steps`), follow these idioms:

| Instead of (BANNED / Non-Smooth) | Use (Smooth $C^\infty$, L-BFGS-Friendly) |
|---|---|
| `jnp.clip(x, lo, hi)` or `jnp.maximum(x, lo)` on `x_cont` | `lo + jax.nn.softplus(x - lo)` (for lower guard), or `lo + (hi - lo) * jax.nn.sigmoid(...)` |
| `jnp.where(x > c, a, b)` / `lax.cond` on `x_cont` | `w = jax.nn.sigmoid((x - c) / scale); w * a + (1.0 - w) * b` |
| `jnp.abs(u)` near `u = 0` (kink breaks $C^1$ Taylor!) | `jnp.sqrt(u * u + 1e-6)` |
| `jnp.argmax` / `jnp.interp` / lookup table on `x_cont` | Smooth Lagrange / RBF / analytical equations; index `kit` only with integer `x_disc` |
| Hardcoding `E, nu, rho` or angles in global arrays | Read exact published constants from `kit["..."]` (`0` inline const bytes!) |

---

## 4. Local Preflight & Verification Workflow

Before submitting, run the non-short-circuiting **Layer-A Preflight** (inspects all budgets, compile/exec timing, per-coordinate sensitivity, Taylor $C^1$, off-bank physics laws, held-out OOF NRMSE, and self-trust calibration in one pass):

```bash
PYTHONPATH=. python -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits \
  --challenge bolted-flange-contact-fretting-mechanics \
  --version 1.0 \
  --kit kits/flange-template-1.0 \
  --json
```

And run the full static + train + audit + portable Level-4 export check:

```bash
PYTHONPATH=. python -m carbon.jax_exam_v3.cli build-and-verify-kit \
  --spec-dir kits \
  --challenge bolted-flange-contact-fretting-mechanics \
  --version 1.0 \
  --kit kits/flange-template-1.0 \
  --out-dir /tmp/flange10_verify
```

For `two-phase-vapor-chamber-wick-spreader` `1.0`, substitute `--challenge two-phase-vapor-chamber-wick-spreader --version 1.0 --kit kits/vapor-template-1.0`.

---

## 5. Optimizing Your Recipe for Top `F1` Score

1. **Use `polish_lbfgs_steps` (`15..60`)**: Pure-JAX two-loop `L-BFGS` after `AdamW` typically cuts PDE/FEA residual error by `2x–5x` in `< 2 s`. Ensure your forward graph is genuinely $C^\infty$ so Armijo line search never stalls.
2. **Encode exact physics laws structurally**:
   - On RB 2.3 (closed), keep `tip_disp` & `G1/G2` strictly linear in `map_share` (`L1`), keep modal & base outputs strictly independent of `map_share` (`L3`), and enforce damping monotonicity (`zeta` -> `daf`).
   - On Motor 1.13 (closed), parameterize current via `(J_q, J_d) = (J*cos(rad), -J*sin(rad))` so `J=0` angle invariance holds identically (`0.0` error), and use zero-mean Fourier harmonics on `kit["rotor_angles_rad"]` so torque ripple preserves exact `mean_torque` monotonicity.
3. **Calibrate `trust` bias near native output scales**: Phase-2 trust calibration runs 128 Adam steps at `lr=0.02`; initializing `trust` output bias near `log(typical_error)` prevents under/over-confidence on multi-scale targets (e.g. `1e-6` strain gauges vs `300 Hz` modes).
