# `ai-coldplate-nextstate-twin` `1.0` — Public Challenge Specification (`StateSpaceSpec`)

- **Physical System:** Transient 3D liquid-cooled AI accelerator microchannel cold plate (`20×20 mm` silicon die with 4 independent quadrant power rails + perimeter thermal diode on a `35×35 mm` copper cold plate cooled by PG25 water-glycol, including temperature-dependent subthreshold silicon leakage).
- **Contract & Budgets:** `kind = "state_space"`, `tier = "server_cdu"`, `dtype = "float64"`, `horizon = 50`, `dt_s = 0.10` (`5.0 s` window), `1 <= d_z <= 64`, `params <= 256 KiB` (`262,144 B`), `kit <= 4 KiB`, warm `step` CPU latency **`<= 3.1 ms`**, `value_and_grad <= 50.0 ms`.
- **Inputs:**
  - `theta` `(8,)`: `[0] channel_width_mm [0.22, 0.50]`, `[1] fin_width_mm [0.20, 0.50]`, `[2] channel_depth_mm [1.0, 3.0]`, `[3] base_thickness_mm [0.8, 2.5]`, `[4] tim_thickness_mm [0.03, 0.15]`, `[5] header_area_ratio [1.0, 2.5]`, `[6] ambient_rack_c [22.0, 42.0]`, `[7] split_flow_topology {0, 1}` *(smoothly interpolated—no discrete cast!)*.
  - `obs_0` `(5,)`: `[0] t_edge_diode_0_c`, `[1] t_inlet_0_c`, `[2] t_outlet_0_c`, `[3] delta_p_0_kpa`, `[4] p_total_0_w`.
  - `u_t` `(6,)` per `0.10 s` step: `[0] flow_lpm_t [0.8, 4.5]`, `[1] inlet_c_t [25.0, 42.0]`, `[2..5] p_rail0..3_w_t [2.0, 160.0]`.
- **Outputs `y_t` & `log_sigma_t` `(6,)`:**
  - `[0] t_junction_peak_c` (°C), `[1] t_die_mean_c` (°C), `[2] t_edge_diode_c` (°C), `[3] t_outlet_c` (°C), `[4] delta_p_kpa` (kPa), `[5] p_leakage_w` (W).
- **Read-Only `kit` Constants:** `pg25_poly_coeffs (5, 4)`, `stack_nom_props (7,)`, `rail_and_diode_xy_mm (5, 2)`, `bt31_leakage_ref (4,)`.
- **Audited Off-Bank Physical Laws (`check_coldplate_laws_v3`):**
  1. Non-negativity: `delta_p_kpa >= 0` and `p_leakage_w >= 0` across all steps.
  2. Thermal hierarchy: `t_junction_peak_c >= t_die_mean_c` and `t_junction_peak_c >= min_t(inlet_c_t) - 0.5`.
  3. Idle dissipative passivity: from an `85 °C` hot start under idle rail load (`2 W/rail`, `30 °C` inlet), peak temperature remains bounded (`<= 160 °C`) and strictly relaxes downward over the `5.0 s` window.
  4. Flow monotonicity: increasing coolant flow (`1.0 -> 4.0 LPM`) at fixed rail power strictly increases `delta_p_kpa` and strictly lowers late-horizon `t_outlet_c` and `t_junction_peak_c`.
  5. Heating monotonicity: increasing rail power (`5 -> 120 W/rail`) strictly increases late-horizon `t_junction_peak_c` and `t_outlet_c`.
  6. Split-flow hydraulic topology law: `split_flow_topology = 1` produces strictly lower `delta_p_kpa` than `split_flow_topology = 0` at identical geometry and total flow rate.
- **Local Verification:**
  ```bash
  PYTHONDONTWRITEBYTECODE=1 python -B -m carbon.jax_exam_v3.cli preflight \
    --spec-dir kits --challenge ai-coldplate-nextstate-twin --version 1.0 \
    --kit kits/coldplate-twin-template-1.0
  ```
