# `ai-coldplate-nextstate-twin` `1.2` — Tensor & Physics Contract

## 1. Dimensions (`StateSpaceSpec`, `float64`)
- `theta` (`12`, discrete index `[7]`): `[channel_width_mm, fin_width_mm, channel_depth_mm, base_thickness_mm, tim_thickness_mm, header_area_ratio, ambient_rack_c, split_flow_topology, bolt_preload_n, fouling_skew, r_contact_mm2_k_w, corner_liftoff_fraction]`
- `obs_0` (`5`): `[t_edge_diode_0_c, t_inlet_0_c, t_outlet_0_c, delta_p_0_kpa, p_total_0_w]`
- `u_seq` (`50 x 6`, `dt_s = 0.05 s`): `[flow_lpm_t, inlet_c_t, p_rail0_w_t, p_rail1_w_t, p_rail2_w_t, p_rail3_w_t]`
- `y_seq` (`50 x 11`): `[t_junction_peak_c, t_die_mean_c, t_channel_margin_min_c, t_outlet_c, delta_p_kpa, p_leakage_w, dt_tim_bow_penalty_c, t_qdeim_pin0_c, t_qdeim_pin1_c, t_qdeim_pin2_c, t_qdeim_pin3_c]`

## 2. `v3.2` Hardening & Speed Budgets
- `d_z_max = 24`, `max_nodes = 800`
- `float_const_bytes_max = 1024`, `forbid_sub32_float_consts = true`, `0` 2D inline float constants
- `oob_nan_margin = 0.15` (`±15%` out-of-box finite value & gradient check with `oob_positivity_floors`)
- `latency_cpu_ms = 2.5` ms per `step` (`0.125 s` per 50-step trajectory)
