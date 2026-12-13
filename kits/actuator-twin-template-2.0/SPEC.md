# `coupled-actuator-nextstate-twin` `2.0` — Tensor & Physics Contract

## 1. Dimensions (`StateSpaceSpec`, `float64`)
- `theta` (`11`): `[stator_stack_len_mm, airgap_nom_mm, winding_fill_factor, rib_thickness_mm, bracket_arm_len_mm, notch_radius_mm, qdd_gear_ratio, qdd_torsional_stiffness_scale, coolant_flow_lpm, pm_remanence_scale, mount_stiffness_kn_mm]`
- `obs_0` (`6`): `[theta_out_0_rad, omega_r_0_rad_s, t_endwinding_rtd_0_c, t_housing_ntc_0_c, torque_out_0_nm, tip_disp_0_mm]`
- `u_seq` (`64 x 4`, `dt_s = 0.001 s`): `[i_d_ref_a, i_q_ref_a, t_coolant_in_c, tau_load_nm]`
- `y_seq` (`64 x 11`): `[theta_out_rad, omega_r_rad_s, t_endwinding_rtd_c, t_housing_ntc_c, notch_strain_ue, tip_accel_mps2, torque_out_nm, v_emf_bus_v, f_mount_x_n, f_mount_z_n, m_mount_y_nm]`

## 2. `v3.2` Hardening & Speed Budgets
- `d_z_max = 32`, `max_nodes = 800`, `param_budget_bytes = 131072`
- `float_const_bytes_max = 1024`, `forbid_sub32_float_consts = true`, `0` 2D inline float constants
- `oob_nan_margin = 0.15` (`±15%` out-of-box finite value & gradient check)
- `latency_cpu_ms = 2.5` ms per `step` (`0.160 s` per 64-step trajectory)
