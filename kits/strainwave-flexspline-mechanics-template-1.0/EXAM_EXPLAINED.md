# Strain-Wave Flexspline Mechanics 1.0 Exam Overview (`Carbon-JAX v3.2` `ComponentSpec`)

## 1. Physical Domain, Spatial Modes & Typed MoE Ports
- **Cylindrical Cup Harmonic-Drive Shell & Contact Mechanics:** Models orthotropic flexspline shell bending, torsional buckling stability, nonlinear circular-spline tooth contact stiffness, overturning tilt moment, bore ovalization, Crossland multiaxial fatigue safety factor, and structural hysteresis loss.
- **Discrete Alloy Table Indexing (`x_disc[0]`):** Indexes `kit["flex_steel_table"]` cleanly via integer `x_disc[0]` while maintaining smooth $C^\infty$ differentiability across all 9 continuous geometry and load coordinates.
- **Typed MoE Ports:** Exposes 6-channel SI `mechanical_wrench` ports (`wavegen_wrench_in`, `flexspline_wrench_out` in `(N, N, N, N*m, N*m, N*m)`) and `hysteresis_thermal_out` (`thermal_interface`).

## 2. How `recipe_v3.py` Satisfies All Physical Laws by Construction
1. **Strict Positivity & OOB Finiteness:** Smooth positive formulations ensure all 10 buckling, stress, safety-factor, stiffness, windup, reaction, strain, and loss outputs remain strictly positive and `NaN`-free across `±15%` OOB probes.
2. **Torque Buckling & Fatigue Law:** Increasing `transmitted_torque_nm` monotonically increases `rim_tooth_root_vm_mpa` and `torsional_windup_arcmin` while reducing `buckling_load_factor` and `crossland_fatigue_safety_factor`.
3. **Shell Wall-Thickness & Cam Deflection Laws:** Increasing `wall_thickness_mm` monotonically raises `k_torsion_nm_per_rad`, `wave_gen_radial_load_n`, and `buckling_load_factor`; increasing `radial_cam_deflection_mm` monotonically raises `peak_ovalization_strain`, `wave_gen_radial_load_n`, and `root_fillet_alt_vm_mpa`.

## 3. Official Admission Gates, Speed Limits & `v3.2` Hardening Rules
- **`in_range_accuracy`:** `p90(|pred - true| / U) <= 3.0` on every active output channel (`U` = public `TRAIN` error scale in `facts.json`; `floor_u = 0.03 U`).
- **`speed`:** Warm single-design `forward` median `<= 2.5 ms` on the reference CPU (`jax.value_and_grad` median `<= 50.0 ms`, `jax.jit` compile `<= 15.0 s`).
- **`v3.2` Constant & Precision Hardening (`1,024 B` Cap & `fp16` / Inline `>=2D` Ban):**
  - `max_nodes <= 800`, `params <= 131,072 B` (`128 KiB`), `kit <= 4,096 B` (`4 KiB`).
  - Inline float constants & multi-element literals are capped at **`1,024 B`** (`float_const_bytes_max = 1024`, refused as `v3_float_const_budget_exceeded`).
  - Sub-32-bit float constants (`float16` / `bfloat16`, refused as `v3_disallowed_fp16_const`) and inline `ndim >= 2` float constant arrays (refused as `v3_disallowed_2d_float_const`) are statically forbidden (`forbid_sub32_float_consts = true`); 2D read-only `kit_tensors` and 2D trainable `params["physics"]` matrices remain fully permitted.
- **`v3.2` `±15%` Out-of-Box (`OOB`) `NaN`-Immunity (`v3_oob_nonfinite`):** `y_pred`, `log_sigma`, and `jax.value_and_grad` sensitivities must remain 100% finite across deterministic probes spanning `±15%` outside `bounds` (`oob_nan_margin = 0.15`), clamped to physical `oob_positivity_floors` in `exam_v3.json`. Guard fractional powers, square roots, and denominators with smooth positive offsets (`jnp.sqrt(u * u + 1e-6)` or `softplus`).
- **`self_trust` & Stratum Floor:** Positive finite `sigma` (`sig_eff = max(sigma, sigma_floor + 1e-6)`) with in-range `median(|err|/sig_eff) in [0.25, 4.0]` (`p90(sig_eff/U) <= 15.0`), OOD `median(|err|/sig_eff) in [0.15, 12.0]` (`p90(sig_eff/U) <= 25.0`), and every scored OOD stratum mean `>= -0.35`.
- **Crown & Cadence Rule (`netuid 116`):** Challenge emission share weighted by the `mainnet-winner-v18` fixed 12-door emission schedule, `100` graded tries/day (`1` in-flight per hotkey, `0.0125 TAO` submission fee; static/build/law refusals release cleanly using `0` tries). First crown requires `total_score` strictly above `0.05` with all admission gates passed; dethroning an incumbent King requires a total above the King's total plus `0.0086` (a tie keeps the King; `floor_to_step` only rounds the `to_beat` value the door displays).
