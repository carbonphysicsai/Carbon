# `cowos-pinfin-jet-coldplate` `1.0` — Public Challenge Specification (`ComponentSpec`, `v3.2`)

- **Physical System:** 3D multi-chiplet CoWoS liquid-cooled package (`Logic` die surrounded by 4 asymmetric `HBM4` stacks) cooled by a top-inlet impingement micro-manifold and staggered micro-pin-fin array in PG25 water-glycol (3D conjugate heat transfer + `21x21` `DieTop` 2D POD spatial field reconstruction for 4-pin Q-DEIM virtual sensing).
- **Contract & `v3.2` Hardening Budgets:** `kind = "component"`, `tier = "component"`, `dtype = "float64"`, `n_inputs = 12` (all continuous), `n_outputs = 18`, `n_trust = 18`, `max_nodes <= 800`, `float_const_bytes_max <= 1024` (`forbid_sub32_float_consts = true`: zero `float16`/`bfloat16` or inline `>=2D` float constants), `oob_nan_margin = 0.15` (`±15%` out-of-box finiteness with physical positivity floors), `params <= 128 KiB`, `kit <= 4 KiB`, warm `forward` CPU latency **`<= 2.5 ms`**, `value_and_grad <= 50.0 ms`, directional design-sensitivity evaluation included.
- **Inputs `x_cont` `(12,)`:**
  - `[0] logic_power_w [350.0, 1400.0]`, `[1] hbm4_total_power_w [80.0, 360.0]`, `[2] flow_lpm [1.2, 6.0]`, `[3] inlet_temp_c [25.0, 45.0]`, `[4] pin_diameter_mm [0.30, 0.90]`, `[5] pin_pitch_mm [0.65, 1.80]`, `[6] pin_height_mm [1.20, 3.80]`, `[7] jet_slot_width_mm [0.80, 2.80]`, `[8] base_thickness_mm [0.80, 2.60]`, `[9] r_tim_k_m2_w [1.5e-5, 9.0e-5]`, `[10] logic_hotspot_skew [1.0, 2.4]`, `[11] hbm_gap_mm [0.40, 2.20]`.
- **Outputs `y_pred` & `log_sigma` `(18,)`:**
  - `[0] t_logic_peak_c` (°C), `[1] t_logic_mean_c` (°C), `[2] t_hbm4_max_c` (°C), `[3] delta_p_kpa` (kPa), `[4] dt_jet_to_perimeter_c` (°C), `[5] h_eff_pinbank_w_m2k` (W/m²K), `[6] r_th_logic_k_w` (K/W), `[7] r_bleed_logic_to_hbm_k_w` (K/W), `[8] t_fluid_out_c` (°C), `[9] q_flux_logic_w_m2` (W/m²), `[10..17] dietop_pod_0_c .. dietop_pod_7_c` (°C, 8 spatial `21x21` `DieTop` 2D Cosine/Legendre POD amplitudes for modes `(1,0),(0,1),(2,0),(0,2),(1,1),(3,0),(0,3),(2,2)` reconstructing `T_21x21 = t_logic_mean_c + sum_k c_k Phi_k(x,y)`).
- **Read-Only `kit` Constants:** `pg25_ref_props (5,)`, `cowos_footprint_mm (6,)`, `dietop_pod_1d (4, 21)` (`672 B` orthonormal 1D basis `[1, x, 0.5*(3x^2-1), cos(pi*x)]`).
- **Typed MoE Ports:** `ThermalInterfacePort` (`die_thermal_in`, `die_thermal_out`) and `HydraulicPort` (`coolant_in`, `coolant_out`).
- **Audited Off-Bank Physical Laws (`cowos_1_0_v3:check_laws`):**
  1. Positivity & thermal hierarchy: `delta_p_kpa > 0`, `h_eff_pinbank_w_m2k > 0`, `r_th_logic_k_w > 0`, `q_flux_logic_w_m2 > 0`, `t_logic_peak_c >= t_logic_mean_c >= inlet_temp_c`, `t_hbm4_max_c >= inlet_temp_c`, `t_fluid_out_c >= inlet_temp_c`, and reconstructed `21x21` `DieTop` field stays physical (`>= inlet_temp_c - 8 °C`).
  2. Flow monotonicity: increasing `flow_lpm` (`1.6 -> 5.2 LPM`) strictly increases `delta_p_kpa` and `h_eff_pinbank_w_m2k`, and strictly reduces `t_logic_peak_c`, `t_hbm4_max_c`, and `t_fluid_out_c`.
  3. Logic & HBM4 heating + lateral thermal bleed: increasing `logic_power_w` (`450 -> 1250 W`) strictly increases `t_logic_peak_c`, `t_hbm4_max_c`, and reconstructed `21x21` `DieTop` peak temperature.
  4. TIM degradation monotonicity: increasing `r_tim_k_m2_w` (`2.0e-5 -> 8.0e-5 K·m²/W`) strictly increases `t_logic_peak_c` and `r_th_logic_k_w`.
- **Local Verification:**
  ```bash
  PYTHONDONTWRITEBYTECODE=1 python -B -m carbon.jax_exam_v3.cli preflight \
    --spec-dir kits --challenge cowos-pinfin-jet-coldplate --version 1.0 \
    --kit kits/cowos-pinfin-jet-coldplate-template-1.0
  ```
