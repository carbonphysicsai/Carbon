# `coupled-actuator-nextstate-twin` `2.0` — Public Spec & Continuum Training Bank (`Carbon-JAX v3.2`)

- **Live Validator Door:** `https://actuator-2-0.carbonphysics.ai`
- **Starter Template:** `kits/actuator-twin-template-2.0/`
- **Contract:** `StateSpaceSpec` (`embedded` tier, `float64`, `horizon = 64`, `dt_s = 0.001 s` / `1,000 Hz`, `64 ms` coupled electromagnetic-structural-thermal window resolving a nominal `~132.4 Hz` cantilevered mount resonance)
- **Dataset Shapes (`train.npz` = `288` trajectories, `practice.npz` = `32` trajectories):**
  - `theta: [N, 11]`:
    `0: stator_stack_len_mm [25.0, 65.4]`, `1: airgap_nom_mm [0.343778, 1.158]`, `2: winding_fill_factor [0.375887, 0.68342]`, `3: rib_thickness_mm [2.471544, 8.562626]`, `4: bracket_arm_len_mm [128.392285, 291.993085]`, `5: notch_radius_mm [0.49009, 4.54]`, `6: qdd_gear_ratio [4.952219, 18.195147]`, `7: qdd_torsional_stiffness_scale [0.549525, 1.461668]`, `8: coolant_flow_lpm [0.8, 12.112]`, `9: pm_remanence_scale [0.688325, 1.160501]`, `10: mount_stiffness_kn_mm [85.0, 260.0]`.
  - `obs_0: [N, 6]` (`theta_out_0_rad`, `omega_r_0_rad_s`, `t_endwinding_rtd_0_c`, `t_housing_ntc_0_c`, `torque_out_0_nm`, `tip_disp_0_mm`).
  - `u_seq: [N, 64, 4]` (`i_d_ref_a`, `i_q_ref_a`, `t_coolant_in_c`, `tau_load_nm`).
  - `targets: [N, 64, 11]` (`theta_out_rad`, `omega_r_rad_s`, `t_endwinding_rtd_c`, `t_housing_ntc_c`, `notch_strain_ue`, `tip_accel_mps2`, `torque_out_nm`, `v_emf_bus_v`, `f_mount_x_n`, `f_mount_z_n`, `m_mount_y_nm`).
- **`Carbon-JAX v3.2` Budgets:** `1 <= d_z <= 32`, `max_nodes <= 800`, `params <= 131,072 B`, `kit <= 4,096 B`, `float_const_bytes_max = 1,024 B` (`float64`-only, 1D-only), `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, warm `step <= 2.5 ms` (`0.160 s` / trajectory) & `value_and_grad <= 50.0 ms` reference CPU.
- **Typed MoE Ports:** `stator_dq_in`, `stator_emf_out`, `actuator_thermal_out`, `mount_reaction_wrench_out` (built from the 3 predicted mount channels `y[8..10]`).
