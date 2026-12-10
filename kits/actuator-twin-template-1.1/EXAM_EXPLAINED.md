# Coupled Actuator Next-State Twin 1.1 Exam Explained (`Carbon-JAX v3`)

## 1. Physical Domain & Partial Observability
`coupled-actuator-nextstate-twin` `1.1` models an 8-pole / 24-slot surface-mounted permanent-magnet (SPM) actuator driving a compliant quasi-direct-drive (QDD) stage mounted on a cantilevered ribbed bracket with an active liquid cooling jacket and machined relief notch.

- **Trajectory Window:** `horizon = 50` steps at `dt_s = 0.1 s` (`5.0 s` total).
- **Partial Initial Observation (`d_obs0 = 5 < d_y = 8`):** Only `theta_out_0_rad`, `omega_r_0_rad_s`, `t_endwinding_rtd_0_c`, `t_housing_ntc_0_c`, and `torque_out_0_nm` are observed at `t = 0`. `notch_strain_ue`, `tip_accel_mps2`, `v_emf_bus_v`, and internal distributed spatial states are unobserved initially and must be inferred causally over the rollout from `theta`, `obs_0`, and `u_seq`.
- **Public Dataset (`train.npz`):** `240` trajectories stored as `float64` (`<f8`) arrays `(theta[240,10], obs_0[240,5], u_seq[240,50,4], targets[240,50,8])`.

## 2. Starter Baseline Architecture (`recipe_v3.py`)
The provided starter kit implements a generic black-box `StateSpaceSpec` baseline (`V3Recipe`) with zero prior assumptions:
1. **Smooth Input Normalization:** Uses `kit["theta_nominal_mid"]` and `kit["u_nominal_scales"]` so all 10 `theta` coordinates, 5 `obs_0` coordinates, and 4 `u_t` coordinates enter the recurrent cell smoothly without discrete control flow.
2. **Compact Gated State-Space Core (`d_z = 32 <= 64`):** Maps `(theta, obs_0)` into initial latent state `z_0`, evolves `z_t -> z_next` with a smooth GRU transition conditioned on `(theta, u_t)`, and predicts `y_t` via a residual SiLU MLP + linear skip scaled by `kit["channel_nominal_scales"]`.
3. **Disjoint Self-Trust Head:** `params["trust"]` maps normalized `(theta, u_t)` directly to `log_sigma_t` `(8,)`, strictly isolated from `z_next` and `y_t` so physics predictions and uncertainty calibration remain decoupled.

## 3. CLI Workflow
1. Run `python -m carbon.jax_exam_v3.cli preflight --challenge coupled-actuator-nextstate-twin --version 1.1 --kit kits/actuator-twin-template-1.1 --json` to inspect parameter/constant budgets, gradient sensitivity across all input coordinates, `C1` Taylor accuracy, step latency, `check_actuator_laws_v3` margins, public holdout NRMSE, and self-trust calibration.
2. Run `python -m carbon.jax_exam_v3.cli build-and-verify-kit --challenge coupled-actuator-nextstate-twin --version 1.1 --kit kits/actuator-twin-template-1.1` to run the full end-to-end training and audit gate.

## 4. Official Admission Gates & Limits
- **`in_range_accuracy`:** `p90(|pred - true| / U) <= 3.0` on every active output (`U` = population std over the `240` public `TRAIN` trajectories in `facts.json`; `floor_u = 0.03 U`).
- **`speed`:** Warm single-case step median `<= 3.1 ms` on the reference CPU (`jax.value_and_grad` median `<= 50.0 ms`, `jax.jit` compile `<= 15.0 s`).
- **`self_trust`:** Positive finite `sigma` with in-range `median(|err|/sigma) in [0.25, 4.0]` (`p90(sigma/U) <= 15.0`) and OOD `median(|err|/sigma) in [0.15, 12.0]` (`p90(sigma/U) <= 25.0`).
- **Crown Rule:** First crown requires `total_score >= 0.050` with all admission gates passed; dethroning an incumbent King requires beating `floor_to_step(king_total, 0.0086) + 0.0086`.
