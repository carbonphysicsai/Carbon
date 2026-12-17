# `qdd-3d-endwinding-and-ac-slot-eddy` `1.0` — Public Challenge Specification (`ComponentSpec`, `v3.2`)

- **Physical System:** Two-stage coupled electromagnetic-thermal QDD stator solver: Stage 1 2D harmonic vector-potential Helmholtz eddy-current PDE (`fundamental + 24 kHz PWM` skin & open-slot proximity loss $k_{\text{AC}}$) coupled into Stage 2 3D cylindrical `(r, theta, z)` anisotropic copper-iron-potting thermal FVM with 8 polar/axial overhang & slot-crown thermal field modes for 4-pin NTC virtual sensing.
- **Contract & `v3.2` Hardening Budgets:** `kind = "component"`, `tier = "component"`, `dtype = "float64"`, `n_inputs = 11` (all continuous), `n_outputs = 18`, `n_trust = 18`, `max_nodes <= 800`, `float_const_bytes_max <= 1024` (`forbid_sub32_float_consts = true`), `oob_nan_margin = 0.15`, `params <= 128 KiB`, `kit <= 4 KiB`, warm `forward` CPU latency **`<= 2.5 ms`**, `value_and_grad <= 50.0 ms`, directional design-sensitivity evaluation included.
- **Inputs `x_cont` `(11,)`:**
  - `[0] stack_length_mm [12.0, 60.0]`, `[1] overhang_length_mm [8.0, 26.0]`, `[2] strand_height_mm [0.60, 2.40]`, `[3] strand_width_mm [0.80, 3.20]`, `[4] layers_per_slot [4.0, 14.0]`, `[5] slot_opening_mm [1.20, 4.20]`, `[6] potting_k_w_mk [0.08, 2.60]`, `[7] fundamental_freq_hz [120.0, 1600.0]`, `[8] pwm_ripple_ratio [0.02, 0.28]`, `[9] current_density_a_mm2 [1.0, 24.0]`, `[10] housing_temp_c [25.0, 90.0]`.
- **Outputs `y_pred` & `log_sigma` `(18,)`:**
  - `[0] k_ac_loss_ratio` ($\ge 1$), `[1] p_cu_dc_w` (W), `[2] p_cu_ac_total_w` (W), `[3] t_active_slot_mean_c` (°C), `[4] t_endwinding_peak_c` (°C), `[5] dt_endturn_over_stack_c` (°C), `[6] axial_housing_heat_fraction` (0..1), `[7] torque_axial_fringing_factor` (0.5..1), `[8] potting_peak_shear_mpa` (MPa), `[9] r_th_endwinding_k_w` (K/W), `[10] endw_harm_c0_c` (°C), `[11] endw_harm_c1_c` (°C), `[12] endw_harm_s1_c` (°C), `[13] endw_harm_c2_c` (°C), `[14] endw_harm_s2_c` (°C), `[15] endw_harm_c4_c` (°C), `[16] endw_axial_skew_c` (°C), `[17] slot_crown_dt_c` (°C).
- **Read-Only `kit` Constants:** `cu_potting_consts (7,)`.
- **Typed MoE Ports:** `ElectroMagneticPort` (`phase_drive_in`, `slot_ac_em_out`, 7 channels) and `ThermalInterfacePort` (`endwinding_thermal_out`).
- **Audited Off-Bank Physical Laws (`endwinding_1_0_v3:check_laws`):**
  1. AC/DC & thermal hierarchy: `k_ac_loss_ratio >= 1.0`, `p_cu_ac_total_w >= p_cu_dc_w > 0`, `t_endwinding_peak_c >= t_active_slot_mean_c >= housing_temp_c`, `t_endwinding_peak_c >= endw_harm_c0_c >= housing_temp_c`, `0 < axial_housing_heat_fraction < 1`, and `0.5 <= torque_axial_fringing_factor <= 1.0`.
  2. Frequency skin/proximity law: increasing `fundamental_freq_hz` (`200 -> 1400 Hz`) strictly increases `k_ac_loss_ratio`, `p_cu_ac_total_w`, and `t_endwinding_peak_c`.
  3. Epoxy potting conduction law: increasing `potting_k_w_mk` (`0.12 -> 2.20 W/mK`) strictly reduces `t_endwinding_peak_c`, `dt_endturn_over_stack_c`, and `r_th_endwinding_k_w`, while increasing `axial_housing_heat_fraction`.
  4. Joule heating monotonicity: increasing `current_density_a_mm2` (`3 -> 20 A/mm²`) strictly increases `p_cu_dc_w`, `p_cu_ac_total_w`, `t_endwinding_peak_c`, and `endw_harm_c0_c`.
- **Local Verification:**
  ```bash
  PYTHONDONTWRITEBYTECODE=1 python -B -m carbon.jax_exam_v3.cli preflight \
    --spec-dir kits --challenge qdd-3d-endwinding-and-ac-slot-eddy --version 1.0 \
    --kit kits/qdd-3d-endwinding-and-ac-slot-eddy-template-1.0
  ```

## Transferable Eddy-Current & 3D Anisotropic Thermal Scaling Principles

- **Dimensionless Electromagnetic Skin, Proximity & Fringing Scaling:** High-frequency AC winding loss amplification (`k_ac_loss_ratio`, `p_cu_ac_total_w`, `p_cu_dc_w`) is governed by conductor height relative to electromagnetic skin penetration depth (`strand_height_mm`, `fundamental_freq_hz`, material properties in `kit["cu_potting_consts"]`), multi-layer slot-leakage flux accumulation (`layers_per_slot`), slot-mouth fringing (`slot_opening_mm`), and high-frequency PWM carrier ripple (`pwm_ripple_ratio`).
- **3D Axial-to-Radial Anisotropic Heat Partitioning:** Active slot dissipation conducts radially into the cooled stator core (`stack_length_mm`, `housing_temp_c`), whereas the uncooled overhang bundle (`overhang_length_mm`) acts as a 3D anisotropic heat-generating region embedded in potting compound (`potting_k_w_mk`). The dimensionless ratio of axial overhang conductance to radial core conductance governs heat-flux partitioning (`axial_housing_heat_fraction`), overhang temperature rise (`dt_endturn_over_stack_c`), 3D end-region magnetic fringing (`torque_axial_fringing_factor`), thermo-elastic potting shear (`potting_peak_shear_mpa`), and circumferential/axial temperature harmonics (`endw_harm_*`, `slot_crown_dt_c`).
- **Transfer Guidance:** Formulate models around dimensionless skin-depth, slot-leakage, and axial-to-radial Biot/conductance ratios so predictions extrapolate smoothly across wide stack-to-overhang aspect ratios.
