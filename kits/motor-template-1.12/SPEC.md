# `electric-motor-magnetics` `1.12` — Public Challenge Specification (`ComponentSpec`)

- **What Changed from `1.11 -> 1.12`:** Frame topology remains fixed at `poles = 8, slots = 24`. Inputs expand from `20` to **`24` continuous `float64` inputs** (`speed_rpm` widened to `[500, 12000]`, `magnet_br_scale_1..8` widened to `[0.75, 1.05]`):
  - `[0..5]` geometry (`magnet_mm`, `embrace`, `airgap_mm`, `slot_open_deg`, `tooth_mm`, `slot_bottom_mm`),
  - `[6..7]` operating (`current_density_a_mm2 [0, 24]`, `current_angle_deg [-5, 48]`),
  - `[8..9]` material (`br_t [1.05, 1.40]`, `mur_m [1.00, 1.10]`),
  - `[10..17]` per-pole `magnet_br_scale_1..8 [0.75, 1.05]`,
  - `[18] speed_rpm [500, 12000]`, `[19] housing_temp_c [25, 85]`,
  - **`[20] stack_length_mm [15.0, 60.0]`** (finite-stack axial torque fringing),
  - **`[21] strand_height_mm [0.6, 2.4]`** (high-frequency AC slot copper eddy loss),
  - **`[22] potting_k_w_mk [0.08, 2.60]`** (end-winding potting thermal conductivity),
  - **`[23] pwm_freq_khz [8.0, 32.0]`** (PWM carrier harmonic excitation).
- **Outputs (`251` raw `float64` columns + `14` derived `log_sigma` trust channels):**
  - `[0..247]`: same 248 outputs as Motor 1.11 (`torque_nm[60]`, `phase_flux_A/B/C[180]`, `magnet_min_b_t`, `magnet_b5_t`, `iron_and_magnet_loss_w_per_m`, `winding_temp_c`, `magnet_temp_c`, `limit_crossing_j`, `winding_peak_temp_c`, `magnet_peak_temp_c`).
  - **`[248] k_ac_slot_eddy_ratio`**: (`>= 1.0`, AC-to-DC slot copper eddy loss ratio).
  - **`[249] t_endwinding_peak_c`**: (°C, end-winding peak hotspot temperature `>= winding_temp_c`).
  - **`[250] torque_axial_fringing_factor`**: (`in [0.5, 1.0]`, finite-stack axial flux fringing factor).
  - `log_sigma` `(14,)` calibrates `carbon.scoring.motor112_curve_trust.OUTPUTS`.
- **Read-Only `kit` Tensors (geometry & unit constants only, `576 B <= 4,096 B`):**
  - `rotor_angles_rad (60,)`, `machine_dims (7,)`, `unit_scales (5,)` (`[mm_to_m, deg_to_rad, rpm_to_rads, mu0, t_ref_c]`).
- **Typed MoE `"ports"`:** `em_drive_in`, `em_torque_flux_out` (`kind: "electromagnetic"`), `thermal_boundary_in`, `thermal_hotspot_out` (`kind: "thermal_interface"`).
- **Budgets:** `max_nodes <= 1200`, `params <= 131,072 B` (128 KiB), `float_const <= 8,192 B`, `non_float_const <= 256 B`, warm `forward` CPU latency `<= 15.0 ms`.
- **Audited Off-Bank Physical Laws (`motor_1_12_v3:check_laws`):**
  All Motor 1.11 laws plus:
  - `k_ac_slot_eddy_ratio >= 1.0 - 1e-5` and strictly increases with `speed_rpm` (`8000 vs 1000 RPM`) and `strand_height_mm` (`2.2 vs 0.7 mm`).
  - `t_endwinding_peak_c >= winding_temp_c - 1e-4` and strictly decreases as `potting_k_w_mk` increases (`2.2 vs 0.12 W/mK`).
  - `0.5 <= torque_axial_fringing_factor <= 1.0 + 1e-6` and strictly increases with `stack_length_mm` (`55 vs 18 mm`).
