# Package Warpage & TIM Mechanics 1.0 Exam Overview (`Carbon-JAX v3.2` `ComponentSpec`)

## 1. Physical Domain, Spatial Modes & Typed MoE Ports
- **Thermo-Elastic CoWoS Plate Warpage & Compliant Winkler TIM Contact:** Models CTE-mismatch bending across silicon die, organic substrate, and bolted copper cold-plate base coupled to nonlinear compliant TIM compression and localized micro-void degradation.
- **Spatial Bow & Bondline Asymmetry (`outputs[10..11]`):** Predicts `bow_edge_mid_um` and `blt_quadrant_skew_um` alongside center/corner BLT, corner lift-off fraction, and die/TIM peel & shear stresses.
- **Typed MoE Ports:** Exposes `tim_contact_out` (`thermal_interface`, coupling `r_contact_k_m2_w` directly into `cowos-pinfin-jet-coldplate` `die_thermal_in`), `die_heat_in`, `clamp_wrench_in`, and `warpage_wrench_out` (`mechanical_wrench`).

## 2. How `recipe_v3.py` Satisfies All Physical Laws by Construction
1. **Bounded Contact & Resistance Ordering:** Enforces `0 <= corner_liftoff_fraction <= 1`, positive bow/BLT/pressure/stress channels, and `r_tim_hotspot_k_m2_w >= r_tim_eff_k_m2_w > 0`.
2. **Bolt Preload Compression Law:** Increasing `bolt_preload_n` monotonically raises `contact_pressure_mean_mpa` while compressing `blt_center_um` and lowering `r_tim_eff_k_m2_w`.
3. **Thermal Excursion & Void Degradation:** Increasing `delta_t_operating_c` monotonically raises warpage and thermo-mechanical stresses, while increasing `void_area_fraction` (or lowering `tim_k_bulk_w_mk`) monotonically increases effective and hotspot TIM thermal resistance.
4. **Read-Only Material Table:** Uses `kit["stack_elastic_cte"]` (`(4, 3)` `float64`) from `kit` without inline 2D float constants.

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
