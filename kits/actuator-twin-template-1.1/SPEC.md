# `coupled-actuator-nextstate-twin` `1.1` — Public Challenge Specification (`StateSpaceSpec`)

- **Physical System:** Coupled multiphysics permanent-magnet (PM) actuator, compliant quasi-direct-drive (QDD) stage, and cantilevered ribbed mounting bracket with liquid cooling jacket and relief notch. Models 50-step (`dt_s = 0.1 s`, `T = 5.0 s`) coupled electromagnetic, thermal, and structural boundary sensor dynamics from sparse initial measurements (`obs_0`, 5 channels).
- **Contract & Budgets:** `kind = "state_space"`, `tier = "embedded"`, `dtype = "float64"`, `horizon = 50`, `dt_s = 0.1`, `1 <= d_z <= 64`, `params <= 128 KiB` (`131,072 B`), `kit <= 4 KiB` (`240 B` provided), warm `step` CPU latency **`<= 3.1 ms`**, `value_and_grad <= 50.0 ms`, JIT compile `<= 15.0 s`.
- **Inputs:**
  - `theta` `(10,)`: `[0] stator_stack_len_mm`, `[1] airgap_nom_mm`, `[2] winding_fill_factor`, `[3] rib_thickness_mm`, `[4] bracket_arm_len_mm`, `[5] notch_radius_mm`, `[6] qdd_gear_ratio`, `[7] qdd_torsional_stiffness_scale`, `[8] coolant_flow_lpm`, `[9] pm_remanence_scale`.
  - `obs_0` `(5,)`: `[0] theta_out_0_rad`, `[1] omega_r_0_rad_s`, `[2] t_endwinding_rtd_0_c`, `[3] t_housing_ntc_0_c`, `[4] torque_out_0_nm`.
  - `u_t` `(4,)` per `0.1 s` step: `[0] i_d_ref_a` (A), `[1] i_q_ref_a` (A), `[2] t_coolant_in_c` (°C), `[3] tau_load_nm` (N·m).
- **Outputs `y_t` & `log_sigma_t` `(8,)`:**
  - `[0] theta_out_rad` (rad), `[1] omega_r_rad_s` (rad/s), `[2] t_endwinding_rtd_c` (°C), `[3] t_housing_ntc_c` (°C), `[4] notch_strain_ue` (microstrain), `[5] tip_accel_mps2` (m/s²), `[6] torque_out_nm` (N·m), `[7] v_emf_bus_v` (V).
- **Read-Only `kit` Tensors:** `channel_nominal_scales (8,)`, `theta_nominal_mid (10,)`, `u_nominal_scales (4,)`, `sensor_units_code (8,)`.
- **Audited Physical Invariants (`check_actuator_laws_v3`):**
  1. **Quiescent Passivity:** Under zero drive (`i_d = i_q = tau_load = 0`) starting from rest, rotor speed, output torque, and shaft angle drift remain bounded and passive.
  2. **Thermal Heating Monotonicity:** Sustained quadrature current `|i_q|` increases end-winding RTD and housing NTC temperatures relative to the zero-drive baseline and initial state.
  3. **Torque & Velocity Polarity:** Positive vs. negative `i_q` drive produces consistent positive vs. negative output torque and rotor velocity sign separation.
  4. **Strain, EMF & Kinematic Consistency:** Active loaded drive produces non-trivial notch strain and bus EMF response above quiescent levels, and `Delta theta_out / dt` remains consistent with `omega_r / qdd_gear_ratio`.
- **Local Verification:**
  ```bash
  PYTHONDONTWRITEBYTECODE=1 python -B -m carbon.jax_exam_v3.cli preflight \
    --challenge coupled-actuator-nextstate-twin --version 1.1 \
    --kit kits/actuator-twin-template-1.1
  ```
