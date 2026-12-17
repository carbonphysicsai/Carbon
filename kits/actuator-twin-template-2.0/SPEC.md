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

## 2b. Hardware & Drive Channel Bounds (from `exam_v3.json` & `facts.json`)
| Index | `theta` Channel | Unit | Kind | Bounds |
|---:|---|---|---|---|
| `0` | `stator_stack_len_mm` | `millimetre` | `continuous` | `[25.0, 65.4]` |
| `1` | `airgap_nom_mm` | `millimetre` | `continuous` | `[0.343778, 1.158]` |
| `2` | `winding_fill_factor` | `dimensionless` | `continuous` | `[0.375887, 0.68342]` |
| `3` | `rib_thickness_mm` | `millimetre` | `continuous` | `[2.471544, 8.562626]` |
| `4` | `bracket_arm_len_mm` | `millimetre` | `continuous` | `[128.392285, 291.993085]` |
| `5` | `notch_radius_mm` | `millimetre` | `continuous` | `[0.49009, 4.54]` |
| `6` | `qdd_gear_ratio` | `dimensionless` | `continuous` | `[4.952219, 18.195147]` |
| `7` | `qdd_torsional_stiffness_scale` | `dimensionless` | `continuous` | `[0.549525, 1.461668]` |
| `8` | `coolant_flow_lpm` | `litre_per_minute` | `continuous` | `[0.8, 12.112]` |
| `9` | `pm_remanence_scale` | `dimensionless` | `continuous` | `[0.688325, 1.160501]` |
| `10` | `mount_stiffness_kn_mm` | `kilonewton_per_millimetre` | `continuous` | `[85.0, 260.0]` |

- **Exogenous Drive Bounds (`u_seq`):** `i_d_ref_a in [-45.6, 15.6]`, `i_q_ref_a in [-45.9, 45.9]`, `t_coolant_in_c in [15.0, 86.04845]`, `tau_load_nm in [-55.0, 55.0]`

- **Read-Only Reference Tensors (`kit_tensors`, `0 B` against `float_const_bytes_max`):** `kit['channel_nominal_scales']`, `kit['theta_nominal_mid']`, `kit['u_nominal_scales']`, `kit['unit_scales']`

## 3. Transferable Multi-Timescale Electro-Mechano-Thermal State-Space Physics

### A. Coupled Energy Domains & Six-DOF Structural Wrench Feedback
- **Three Interacting Physical Timescales:** Causal discrete-time state evolution couples (1) fast electromagnetic torque and back-EMF conversion (`i_d_ref_a`, `i_q_ref_a`, `pm_remanence_scale`, `stator_stack_len_mm`, `airgap_nom_mm` -> `v_emf_bus_v`), (2) lightly damped two-inertia transmission torsion and cantilevered structural mount vibration (`qdd_gear_ratio`, `qdd_torsional_stiffness_scale`, `rib_thickness_mm`, `bracket_arm_len_mm`, `notch_radius_mm`, `mount_stiffness_kn_mm` -> `torque_out_nm`, `notch_strain_ue`, `tip_accel_mps2`, and 3D mount reactions `f_mount_x_n`, `f_mount_z_n`, `m_mount_y_nm`), and (3) slower winding-to-housing conjugate thermal accumulation (`winding_fill_factor`, `coolant_flow_lpm`, `t_coolant_in_c` -> `t_endwinding_rtd_c`, `t_housing_ntc_c`).
- **Passive Discrete-Time Integration:** Because stiff oscillatory structural dynamics evolve alongside slow thermal states over multi-step rollouts, naive unconstrained explicit state updates easily destabilize out-of-distribution; dissipative, energy-consistent discrete state transitions preserve boundedness across out-of-box `theta` perturbations.

### B. Physical Consistency Invariants
- Solutions maintain strict finiteness across full rollouts and out-of-box parameter margins, causal thermodynamic ordering between copper resistive dissipation, `t_endwinding_rtd_c`, `t_housing_ntc_c`, and `t_coolant_in_c`, and action-reaction wrench consistency between output joint load and structural mount reactions.
