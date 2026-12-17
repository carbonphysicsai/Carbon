# `strainwave-flexspline-mechanics` `1.0` — Public Challenge Specification (`ComponentSpec`, `v3.2`)

- **Physical System:** Cylindrical cup orthotropic harmonic-drive flexspline shell mechanics under elliptical wave-generator radial cam deflection, nonlinear circular-spline tooth-engagement contact stiffness, overturning tilt moment, housing bore ovalization, Crossland multiaxial fatigue, and hysteresis loss.
- **Contract & `v3.2` Hardening Budgets:** `kind = "component"`, `tier = "component"`, `dtype = "float64"`, `n_inputs = 10` (`9` continuous `0..8`, `1` discrete `9`), `n_outputs = 10`, `n_trust = 10`, `max_nodes <= 800`, `float_const_bytes_max <= 1024` (`forbid_sub32_float_consts = true`), `oob_nan_margin = 0.15`, `params <= 128 KiB`, `kit <= 4 KiB`, warm `forward` CPU latency **`<= 2.5 ms`**, `value_and_grad <= 50.0 ms`, directional design-sensitivity evaluation included.
- **Inputs `x_cont` `(9,)` & `x_disc` `(1,)`:**
  - `x_cont`: `[0] pitch_radius_mm [22.0, 55.0]`, `[1] cup_length_mm [18.0, 52.0]`, `[2] wall_thickness_mm [0.25, 0.68]`, `[3] rim_thickness_mm [0.55, 1.40]`, `[4] diaphragm_fillet_mm [0.45, 2.20]`, `[5] radial_cam_deflection_mm [0.18, 0.62]`, `[6] transmitted_torque_nm [5.0, 140.0]`, `[7] tilt_moment_nm [0.0, 45.0]`, `[8] bore_ovalization_um [0.0, 24.0]`.
  - `x_disc`: `[0] steel_grade_index {0, 1, 2}` *(indexing `kit["flex_steel_table"]`)*.
- **Outputs `y_pred` & `log_sigma` `(10,)`:**
  - `[0] buckling_load_factor` (>0), `[1] root_fillet_alt_vm_mpa` (MPa), `[2] rim_tooth_root_vm_mpa` (MPa), `[3] crossland_fatigue_safety_factor` (>0), `[4] k_torsion_nm_per_rad` (N·m/rad), `[5] torsional_windup_arcmin` (arcmin), `[6] wave_gen_radial_load_n` (N), `[7] diaphragm_axial_reaction_n` (N), `[8] peak_ovalization_strain` (strain), `[9] friction_hysteresis_loss_w` (W).
- **Read-Only `kit` Constants:** `flex_steel_table (3, 4)`.
- **Typed MoE Ports:** `MechanicalWrenchPort` (`wavegen_wrench_in`, `flexspline_wrench_out`, 6 channels `(N, N, N, N*m, N*m, N*m)`) and `ThermalInterfacePort` (`hysteresis_thermal_out`).
- **Audited Off-Bank Physical Laws (`flexspline_1_0_v3:check_laws`):**
  1. Positivity: all 10 mechanical, buckling, stiffness, windup, reaction, and loss outputs strictly `> 0`.
  2. Torque loading & buckling cliff law: increasing `transmitted_torque_nm` (`15 -> 120 N·m`) strictly lowers `buckling_load_factor` and `crossland_fatigue_safety_factor`, while strictly increasing `torsional_windup_arcmin` and `rim_tooth_root_vm_mpa`.
  3. Wall thickness shell-stiffness law: increasing `wall_thickness_mm` (`0.28 -> 0.62 mm`) strictly increases `k_torsion_nm_per_rad`, `wave_gen_radial_load_n`, and `buckling_load_factor`.
  4. Wave-generator cam ovalization law: increasing `radial_cam_deflection_mm` (`0.22 -> 0.56 mm`) strictly increases `peak_ovalization_strain`, `wave_gen_radial_load_n`, and `root_fillet_alt_vm_mpa`.
- **Local Verification:**
  ```bash
  PYTHONDONTWRITEBYTECODE=1 python -B -m carbon.jax_exam_v3.cli preflight \
    --spec-dir kits --challenge strainwave-flexspline-mechanics --version 1.0 \
    --kit kits/strainwave-flexspline-mechanics-template-1.0
  ```

## Transferable Thin-Shell Wave Mechanics, Progressive Mesh Contact & Fatigue

- **Dimensionless Cylindrical-Shell Slenderness Trade-Off:** Strain-wave flexspline mechanics are governed by competing dimensionless thin-shell ratios — **radial shell slenderness** (`pitch_radius_mm`, `wall_thickness_mm`), **cup aspect ratio** (`cup_length_mm`, `pitch_radius_mm`), and **normalized elliptical wave-generator deflection** (`radial_cam_deflection_mm`). Thinner shell walls reduce imposed cam-bending alternating stress (`root_fillet_alt_vm_mpa`) and radial bearing reaction (`wave_gen_radial_load_n`), but lower torsional elastic shear-buckling stability (`buckling_load_factor`).
- **Progressive Multi-Tooth Engagement & Housing Ovalization:** Transmitted torsional load (`transmitted_torque_nm`), overturning moment (`tilt_moment_nm`), and housing bore distortion (`bore_ovalization_um`) shift the progressive tooth-contact arc nonlinearly, coupling torsional stiffness (`k_torsion_nm_per_rad`), kinematic windup (`torsional_windup_arcmin`), rim root stress (`rim_tooth_root_vm_mpa`), and diaphragm thrust reaction (`diaphragm_axial_reaction_n`) with fillet stress concentration (`diaphragm_fillet_mm`).
- **Multiaxial Fatigue & Alloy Classes (`steel_grade_index in {0, 1, 2}`):** Indexes read-only alloy stiffness, strength, and endurance properties in `kit["flex_steel_table"]`, mapping combined alternating flexural/shear stress and mean stress into `crossland_fatigue_safety_factor` and cyclic structural damping into `friction_hysteresis_loss_w`.
