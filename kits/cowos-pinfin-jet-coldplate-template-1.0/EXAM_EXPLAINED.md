# CoWoS Pin-Fin Jet Cold-Plate 1.0 Exam Overview (`Carbon-JAX v3.2` `ComponentSpec`)

## 1. Physical Domain, Spatial Modes & Typed MoE Ports
- **3D Impingement-Jet & Staggered Micro-Pin-Fin Conjugate Heat Transfer:** Models a liquid-cooled CoWoS multi-chiplet module (`Logic` die surrounded by 4 asymmetric `HBM4` stacks) cooled by top-inlet PG25 water-glycol micro-jets feeding a staggered copper pin-fin bank.
- **`21x21` `DieTop` 2D POD Spatial Field (`outputs[10..17]`):** Predicts 8 orthonormal 2D tensor-product POD mode amplitudes (`(1,0),(0,1),(2,0),(0,2),(1,1),(3,0),(0,3),(2,2)` built from `kit["dietop_pod_1d"]`) so `T_21x21 = t_logic_mean_c + sum_k c_k Phi_k(x,y)` supports 4-pin Q-DEIM hotspot virtual sensing.
- **Typed MoE Ports:** Exposes `die_thermal_in` / `die_thermal_out` (`thermal_interface`, unit-matched to `package-warpage-tim-mechanics` `tim_contact_out` via `r_contact_k_m2_w -> x[9]`) and `coolant_in` / `coolant_out` (`hydraulic`).

## 2. How `recipe_v3.py` Satisfies All Physical Laws by Construction
1. **Positive Smooth Physical Primitives:** Smooth positive guards ensure `delta_p_kpa > 0`, `h_eff_pinbank_w_m2k > 0`, `r_th_logic_k_w > 0`, and `q_flux_logic_w_m2 > 0` across both interior designs and `±15%` out-of-box probes.
2. **Exact Thermal Hierarchy:** Parameterizes `t_logic_mean_c >= inlet_temp_c`, `t_logic_peak_c >= t_logic_mean_c`, `t_hbm4_max_c >= inlet_temp_c`, and `t_fluid_out_c >= inlet_temp_c` structurally via positive thermal-rise increments.
3. **Monotone Flow, Heating, Lateral Bleed & TIM Coupling:** Enforces strict cooling & pressure-drop monotonicity in `flow_lpm`, heating & lateral HBM4 bleed monotonicity in `logic_power_w`, and junction/resistance rise in `r_tim_k_m2_w`.
4. **Zero-Cost Spatial Basis:** Reads `kit["dietop_pod_1d"]` (`672 B`) directly from `kit` with zero inline 2D float constants.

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
