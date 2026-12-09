# `coupled-actuator-nextstate-twin` `1.0` — Public Challenge Specification (`StateSpaceSpec`)

- **Physical System:** Coupled multi-physics quasi-direct-drive (QDD, `9:1` gear stage, `8`-pole / `24`-slot PMSM bolted to a ribbed structural limb bracket) 50-step dynamical twin capturing coupled `(i_d, i_q)` saturation/demagnetization, copper + `RPM^2` eddy thermal dynamics, and structural vibration/fillet stress.
- **Contract & Budgets:** `kind = "state_space"`, `tier = "embedded"`, `dtype = "float64"`, `horizon = 50`, `dt_s = 0.05` (`2.5 s` window), `1 <= d_z <= 64`, `params <= 128 KiB` (`131,072 B`), `kit <= 4 KiB`, warm `step` CPU latency **`<= 0.31 ms`**, `value_and_grad <= 50.0 ms`.
- **Inputs:**
  - `theta` `(16,)`: Motor `[0..6]` (`magnet_mm [1.5, 4.0]`, `embrace [0.62, 0.88]`, `airgap_mm [0.3, 1.0]`, `tooth_mm [2.5, 4.8]`, `slot_bottom_mm [35.0, 43.0]`, `br_t [1.05, 1.4]`, `min_pole_br_scale [0.75, 1.03]`) + Bracket `[7..15]` (`length_mm [160, 260]`, `width_mm [40, 110]`, `thickness_mm [2, 8]`, `rib_height_mm [8, 18]`, `rib_thickness_mm [2.5, 5.5]`, `relief_length_mm [0, 58]`, `fillet_radius_mm [0.5, 2.4]`, `alloy_index {0,1,2}`, `rib_count {2,3}`).
  - `obs_0` `(5,)`: `[0] omega_rpm_0`, `[1] t_stator_ntc_0_c`, `[2] t_housing_0_c`, `[3] gauge1_root_exx_0`, `[4] gauge2_rib_exx_0`.
  - `u_t` `(5,)` per `0.05 s` step: `[0] j_cmd_a_mm2_t [0, 24]`, `[1] gamma_deg_t [-5, 48]`, `[2] tau_ext_nm_t [-12, 12]`, `[3] load_angle_deg_t [0, 45]`, `[4] housing_temp_c_t [25, 85]`.
- **Outputs `y_t` & `log_sigma_t` `(8,)`:**
  - `[0] torque_mean_nm` (N·m), `[1] omega_rpm` (RPM), `[2] t_winding_peak_c` (°C), `[3] t_magnet_peak_c` (°C), `[4] magnet_b5_derated_t` (T), `[5] tip_dynamic_disp_mm` (mm), `[6] fillet_dynamic_vm_mpa` (MPa), `[7] gauge1_root_exx` (strain).
- **Read-Only `kit` Constants:** `alloy_table (3, 4)`, `motor_dims (7,)`, `thermal_tcr_consts (6,)`, `qdd_inertia_consts (6,)`.
- **Audited Off-Bank Physical Laws (`check_actuator_laws_v3`):**
  1. Non-negativity & thermal lower bound: `tip_dynamic_disp_mm >= 0`, `fillet_dynamic_vm_mpa >= 0`, and `t_winding_peak_c, t_magnet_peak_c >= min_t(housing_temp_c_t) - 0.5`.
  2. Zero-drive dissipative passivity: at `j_cmd = 0, tau_ext = 0`, rotor speed, winding temperature, and dynamic tip displacement remain bounded and decay passively without energy creation.
  3. Zero-current phase-angle invariance: at `j_cmd = 0`, changing `gamma_deg` (`0° vs 35°`) leaves `torque_mean_nm` and `t_winding_peak_c` invariant (`<= 1e-5`; tip: project `(j_cmd, gamma_deg)` into Cartesian `(j_q, j_d)` before neural layers).
  4. Current-to-torque & Joule-heating monotonicity: increasing `j_cmd` (`2 -> 16 A/mm²` at `gamma = 0°`) strictly increases mean torque and late-horizon winding temperature.
  5. Thermal + field-weakening demagnetization law: hot housing + deep `+gamma_deg` (`85 °C, 40°`) strictly lowers `magnet_b5_derated_t` relative to cool quadrature drive (`25 °C, 0°`).
  6. Alloy compliance ordering: on identical geometry and drive, `4130` steel (`alloy_index = 1`) yields strictly smaller `tip_dynamic_disp_mm` than `6061-T6` aluminum (`alloy_index = 0`).
- **Local Verification:**
  ```bash
  PYTHONDONTWRITEBYTECODE=1 python -B -m carbon.jax_exam_v3.cli preflight \
    --spec-dir kits --challenge coupled-actuator-nextstate-twin --version 1.0 \
    --kit kits/actuator-twin-template-1.0
  ```
