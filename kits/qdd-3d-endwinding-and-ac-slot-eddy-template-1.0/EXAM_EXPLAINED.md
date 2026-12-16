# QDD 3D End-Winding & AC Slot Eddy 1.0 Exam Overview (`Carbon-JAX v3.2` `ComponentSpec`)

## 1. Physical Domain, Spatial Modes & Typed MoE Ports
- **Two-Stage Coupled AC Slot AC skin-proximity Eddy-Current & 3D End-Winding Thermal PDE:** Couples high-frequency (`fundamental + PWM`) skin and open-slot fringing proximity copper loss ($k_{\text{AC}} \ge 1$) into 3D anisotropic copper-iron-epoxy potted overhang heat conduction.
- **8 Spatial Overhang & Slot-Crown Thermal Modes (`outputs[10..17]`):** Predicts circumferential/axial harmonic modes (`c0, c1, s1, c2, s2, c4`, `endw_axial_skew_c`, `slot_crown_dt_c`) supporting 4-pin NTC hotspot reconstruction.
- **Typed MoE Ports:** Exposes 7-channel `electromagnetic` ports (`phase_drive_in`, `slot_ac_em_out`) and `endwinding_thermal_out` (`thermal_interface`).

## 2. How `recipe_v3.py` Satisfies All Physical Laws by Construction
1. **Exact AC/DC & Thermal Hierarchy:** Parameterizes `k_ac_loss_ratio >= 1.0`, `p_cu_ac_total_w >= p_cu_dc_w > 0`, `t_endwinding_peak_c >= t_active_slot_mean_c >= housing_temp_c`, `t_endwinding_peak_c >= endw_harm_c0_c >= housing_temp_c`, `0 < axial_housing_heat_fraction < 1`, and `0.5 <= torque_axial_fringing_factor <= 1.0`.
2. **Frequency Skin/Proximity Monotonicity:** Increasing `fundamental_freq_hz` monotonically raises `k_ac_loss_ratio`, `p_cu_ac_total_w`, and `t_endwinding_peak_c`.
3. **Potting Conduction & Joule Heating Laws:** Increasing `potting_k_w_mk` monotonically lowers `t_endwinding_peak_c`, `dt_endturn_over_stack_c`, and `r_th_endwinding_k_w` while increasing `axial_housing_heat_fraction`; increasing `current_density_a_mm2` monotonically increases DC/AC copper losses and winding temperatures.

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
