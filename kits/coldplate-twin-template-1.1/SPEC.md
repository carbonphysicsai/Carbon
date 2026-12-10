# `ai-coldplate-nextstate-twin` `1.1` — Public Challenge Specification (`StateSpaceSpec`)

- **Physical System:** Coupled 3D transient liquid-cooled AI accelerator microchannel cold plate (`20×20 mm` silicon die with 4 independent `8×8 mm` quadrant power rails + perimeter thermal diode at `(16.0, 0.0) mm` on a `35×35 mm` copper cold plate, capturing header/channel flow distribution, clamping-dependent TIM interface resistance, and temperature-dependent silicon leakage).
- **Contract & Budgets:** `kind = "state_space"`, `tier = "server_cdu"`, `dtype = "float64"`, `horizon = 50`, `dt_s = 0.10` (`5.0 s` window), `1 <= d_z <= 24`, `max_nodes <= 1000`, `params <= 256 KiB` (`262,144 B`), `kit <= 4 KiB`, warm `step` CPU latency **`<= 3.1 ms`**, `value_and_grad <= 50.0 ms`.
- **Inputs:**
  - `theta` `(10,)`: `[0] channel_width_mm [0.22, 0.50]`, `[1] fin_width_mm [0.20, 0.50]`, `[2] channel_depth_mm [1.0, 3.0]`, `[3] base_thickness_mm [0.8, 2.5]`, `[4] tim_thickness_mm [0.03, 0.15]`, `[5] header_area_ratio [1.0, 2.5]`, `[6] ambient_rack_c [22.0, 42.0]`, `[7] split_flow_topology {0, 1}`, `[8] bolt_preload_n [160.0, 620.0]`, `[9] fouling_skew [-0.30, 0.30]`.
  - `obs_0` `(5,)`: `[0] t_edge_diode_0_c`, `[1] t_inlet_0_c`, `[2] t_outlet_0_c`, `[3] delta_p_0_kpa`, `[4] p_total_0_w`.
  - `u_t` `(6,)` per `0.10 s` step: `[0] flow_lpm_t [0.8, 4.5]`, `[1] inlet_c_t [25.0, 42.0]`, `[2..5] p_rail0..3_w_t [2.0, 160.0]`.
- **Outputs `y_t` & `log_sigma_t` `(8,)`:**
  - `[0] t_junction_peak_c` (°C), `[1] t_die_mean_c` (°C), `[2] t_channel_margin_min_c` (°C), `[3] t_outlet_c` (°C), `[4] delta_p_kpa` (kPa), `[5] p_leakage_w` (W), `[6] dt_tim_bow_penalty_c` (°C), `[7] t_edge_diode_c` (°C).
- **Zero-Leak `kit` Constants (`unit_scales` + `sensor_and_rail_xy_mm` ONLY):**
  - `unit_scales (5,)`: `[mm_to_m, lpm_to_m3s, c_to_k, pa_to_kpa, dt_s]`.
  - `sensor_and_rail_xy_mm (6, 2)`: 4 rail centers `(±4.5, ±4.5) mm`, perimeter Cu diode `(16.0, 0.0) mm`, `[side_cu_mm=35.0, side_die_mm=20.0]`.
- **Typed MoE Ports:** `die_thermal_in` (`thermal_interface`, `u[2..5]`), `die_thermal_out` (`thermal_interface`, `y[0,1,6,7]`), `coolant_in` (`hydraulic`, `u[0,1]`), `coolant_out` (`hydraulic`, `y[3,4,2]`).
- **Audited Off-Bank Physical Laws (`check_coldplate11_laws_v3`):**
  1. Non-negativity: `delta_p_kpa >= 0`, `p_leakage_w >= 0`, `dt_tim_bow_penalty_c >= 0`.
  2. Thermal hierarchy: `t_junction_peak_c >= t_die_mean_c` and `>= min(inlet_c_t) - 0.5`.
  3. Idle passivity: from `85 °C` hot start at `2 W/rail`, bounded `<= 165 °C` and strictly relaxes downward.
  4. Flow monotonicity: `4.0` vs `1.0 LPM` increases `delta_p_kpa` and `t_channel_margin_min_c`, lowers `t_outlet_c` and `t_junction_peak_c`.
  5. Heating monotonicity: `120` vs `5 W/rail` increases `t_junction_peak_c` and `t_outlet_c`, lowers `t_channel_margin_min_c`.
  6. Split-flow hydraulic drop: `split=1` < `split=0` on `delta_p_kpa`.
  7. Bolt-preload TIM bow law: `preload=600 N` strictly lowers `dt_tim_bow_penalty_c` and `t_junction_peak_c` vs `170 N` at high heat flux.
