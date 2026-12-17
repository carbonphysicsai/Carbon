# `package-warpage-tim-mechanics` `1.0` — Public Challenge Specification (`ComponentSpec`, `v3.2`)

- **Physical System:** Coupled 2D/3D thermo-mechanical CoWoS silicon/organic-substrate/bolted-copper-cold-plate warpage and nonlinear Winkler compliant TIM bondline compression with localized TIM micro-void maps, predicting dome & mid-edge bow, center/corner/quadrant-skew bondline thickness, contact pressure, corner lift-off, die/TIM stresses, and spatially degraded `R_TIM`.
- **Contract & `v3.2` Hardening Budgets:** `kind = "component"`, `tier = "component"`, `dtype = "float64"`, `n_inputs = 11` (all continuous), `n_outputs = 12`, `n_trust = 12`, `max_nodes <= 800`, `float_const_bytes_max <= 1024` (`forbid_sub32_float_consts = true`), `oob_nan_margin = 0.15`, `params <= 128 KiB`, `kit <= 4 KiB`, warm `forward` CPU latency **`<= 2.5 ms`**, `value_and_grad <= 50.0 ms`, directional design-sensitivity evaluation included.
- **Inputs `x_cont` `(11,)`:**
  - `[0] package_side_mm [45.0, 85.0]`, `[1] die_thickness_mm [0.55, 0.95]`, `[2] substrate_thickness_mm [0.90, 2.20]`, `[3] coldplate_base_mm [1.00, 3.50]`, `[4] tim_nominal_blt_um [30.0, 150.0]`, `[5] tim_modulus_mpa [0.80, 12.0]`, `[6] tim_k_bulk_w_mk [2.5, 10.0]`, `[7] bolt_preload_n [120.0, 680.0]`, `[8] delta_t_operating_c [25.0, 85.0]`, `[9] void_area_fraction [0.0, 0.28]`, `[10] substrate_cte_ppm_k [11.0, 18.5]`.
- **Outputs `y_pred` & `log_sigma` `(12,)`:**
  - `[0] dome_bow_um` (µm), `[1] blt_center_um` (µm), `[2] blt_corner_min_um` (µm), `[3] contact_pressure_mean_mpa` (MPa), `[4] corner_liftoff_fraction` (0..1), `[5] tim_peak_shear_mpa` (MPa), `[6] tim_peak_peel_mpa` (MPa), `[7] die_max_tensile_mpa` (MPa), `[8] r_tim_eff_k_m2_w` (K·m²/W), `[9] r_tim_hotspot_k_m2_w` (K·m²/W), `[10] bow_edge_mid_um` (µm), `[11] blt_quadrant_skew_um` (µm).
- **Read-Only `kit` Constants:** `stack_elastic_cte (4, 3)`.
- **Typed MoE Ports:** `ThermalInterfacePort` (`die_heat_in`, `tim_contact_out` coupling `r_contact_k_m2_w -> Door 5 die_thermal_in x[9]`) and `MechanicalWrenchPort` (`clamp_wrench_in`, `warpage_wrench_out`).
- **Audited Off-Bank Physical Laws (`warpage_1_0_v3:check_laws`):**
  1. Physical bounds & resistance ordering: `dome_bow_um > 0`, `blt_center_um > 0`, `blt_corner_min_um > 0`, `contact_pressure_mean_mpa > 0`, `bow_edge_mid_um > 0`, `blt_quadrant_skew_um > 0`, `0 <= corner_liftoff_fraction <= 1`, stresses `>= 0`, and `r_tim_hotspot_k_m2_w >= r_tim_eff_k_m2_w > 0`.
  2. Bolt preload compression law: increasing `bolt_preload_n` (`160 -> 620 N`) strictly increases `contact_pressure_mean_mpa` and strictly decreases `blt_center_um` and `r_tim_eff_k_m2_w`.
  3. Thermal excursion warpage law: increasing `delta_t_operating_c` (`30 -> 80 °C`) strictly increases `dome_bow_um`, `bow_edge_mid_um`, `tim_peak_shear_mpa`, and `die_max_tensile_mpa`.
  4. TIM conductivity & void degradation law: increasing `void_area_fraction` (`0.0 -> 0.24`) strictly increases `r_tim_eff_k_m2_w` and `r_tim_hotspot_k_m2_w`; increasing `tim_k_bulk_w_mk` (`3.0 -> 9.0 W/mK`) strictly lowers `r_tim_eff_k_m2_w`.
- **Local Verification:**
  ```bash
  PYTHONDONTWRITEBYTECODE=1 python -B -m carbon.jax_exam_v3.cli preflight \
    --spec-dir kits --challenge package-warpage-tim-mechanics --version 1.0 \
    --kit kits/package-warpage-tim-mechanics-template-1.0
  ```

## Transferable Continuum Physics, Interface Mechanics & Generalization Structure

- **Scale-Invariant Multi-Layer Thermo-Elastic Bending:** Package warpage arises from differential thermal expansion (`substrate_cte_ppm_k`, `delta_t_operating_c`, and constituent layer properties in `kit["stack_elastic_cte"]`) balanced against composite multi-layer plate flexural rigidity across normalized span and thickness scales (`package_side_mm`, `die_thickness_mm`, `substrate_thickness_mm`, `lid_thickness_mm`, `coldplate_base_mm`).
- **Two-Way Compliant Foundation & Unilateral Contact Separation:** Deforming multi-layer plates compress a compliant interfacial layer (`tim_nominal_blt_um`, `tim_modulus_mpa`) under external mechanical preload (`bolt_preload_n`). When thermally driven curvature approaches foundation compliance, peripheral contact unloads smoothly toward unilateral liftoff (`corner_liftoff_fraction`), redistributing contact pressure and heat flux toward interior zones.
- **Interfacial Constriction & Percolation Spreading:** Distributed micro-voids (`void_area_fraction`) interact nonlinearly with spatially varying bondline compression and structural plate stiffness, degrading effective and hotspot thermal conductance through 3D lateral constriction spreading around voided zones in addition to bulk material conductivity (`tim_k_bulk_w_mk`).
- **Transfer Guidance:** Unregularized dimensional polynomials overfit training interiors and diverge when span, stiffness, and void fraction extrapolate together; structure models around dimensionless flexural-to-foundation compliance ratios, preload-curvature equilibrium, and smooth unilateral saturation.
