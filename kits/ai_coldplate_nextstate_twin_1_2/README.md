# `ai-coldplate-nextstate-twin` `1.2` — Public Spec & Continuum Training Bank (`Carbon-JAX v3.2`)

- **Live Validator Door:** `https://coldplate-1-2.carbonphysics.ai`
- **Starter Template:** `kits/coldplate-twin-template-1.2/`
- **Contract:** `StateSpaceSpec` (`server_cdu` tier, `float64`, `horizon = 50`, `dt_s = 0.05 s`, `2.50 s` transient burst)
- **Dataset Shapes (`train.npz` = `288` trajectories, `practice.npz` = `32` trajectories):**
  - `theta: [N, 12]` (`theta_disc_indices = [7]` for `split_flow_topology in {0, 1}`):
    `0: channel_width_mm [0.22, 0.50]`, `1: fin_width_mm [0.20, 0.50]`, `2: channel_depth_mm [1.0, 3.0]`, `3: base_thickness_mm [0.8, 2.5]`, `4: tim_thickness_mm [0.03, 0.15]`, `5: header_area_ratio [1.0, 2.5]`, `6: ambient_rack_c [22.0, 42.0]`, `7: split_flow_topology {0, 1}`, `8: bolt_preload_n [160.0, 620.0]`, `9: fouling_skew [-0.30, 0.30]`, `10: r_contact_mm2_k_w [4.0, 95.0]`, `11: corner_liftoff_fraction [0.0, 0.42]`.
  - `obs_0: [N, 5]` (`t_edge_diode_0_c`, `t_inlet_0_c`, `t_outlet_0_c`, `delta_p_0_kpa`, `p_total_0_w`).
  - `u_seq: [N, 50, 6]` (`flow_lpm_t`, `inlet_c_t`, `p_rail0_w_t`, `p_rail1_w_t`, `p_rail2_w_t`, `p_rail3_w_t`).
  - `targets: [N, 50, 11]` (`t_junction_peak_c`, `t_die_mean_c`, `t_channel_margin_min_c`, `t_outlet_c`, `delta_p_kpa`, `p_leakage_w`, `dt_tim_bow_penalty_c`, `t_qdeim_pin0_c`, `t_qdeim_pin1_c`, `t_qdeim_pin2_c`, `t_qdeim_pin3_c` at `kit["qdeim_4pin_xy_mm"]`).
- **`Carbon-JAX v3.2` Budgets:** `1 <= d_z <= 24`, `max_nodes <= 800`, `params <= 262,144 B`, `kit <= 4,096 B`, `float_const_bytes_max = 1,024 B` (`float64`-only, 1D-only), `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, warm `step <= 2.5 ms` (`0.125 s` / trajectory) & `value_and_grad <= 50.0 ms` reference CPU.
- **Typed MoE Ports:** `warpage_tim_contact_in` (TIM contact inputs `theta[10..11]`, with `r_contact_mm2_k_w = 1e6 * r_contact_k_m2_w` converting Door 6 `package-warpage-tim-mechanics` `1.0`'s `K*m^2/W` output to `K*mm^2/W`), `die_thermal_out`, `coolant_in`, `coolant_out`.
