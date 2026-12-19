# Package Warpage & Cohesive TIM Mechanics 1.1 (`package-warpage-tim-mechanics@1.1`) — `ComponentSpec` Contract

## 1. Contract & Budgets (`Carbon-JAX v3.2`, `allowlist v8`)
- **Kind:** `component` (`float64`, `max_nodes = 800`, `float_const_bytes_max = 1,024 B`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `latency_cpu_ms = 2.5 ms`)
- **Public Dataset:** `216` 2-way coupled 3D continuum thermo-elastic, unilateral cohesive peel, and deformed-mesh 3D heat conduction cases (`train.npz`) + `32` practice cases (`practice.npz`)
- **Entrypoints (`recipe_v3.py`):** `init(key, kit)` and `forward(params, x_cont, x_disc, kit) -> (y_pred, log_sigma)` (`(14,)`, `(14,)`)

## 2. Input Vector (`15` channels: `14` continuous + `1` discrete design class)
| Index | Channel | Kind | Bounds / Domain | Unit |
|---:|---|---|---|---|
| `0` | `package_side_mm` | `continuous` | `[48.0, 92.0]` | `mm` |
| `1` | `die_thickness_mm` | `continuous` | `[0.5, 0.95]` | `mm` |
| `2` | `substrate_thickness_mm` | `continuous` | `[0.85, 2.25]` | `mm` |
| `3` | `coldplate_base_mm` | `continuous` | `[1.1, 3.8]` | `mm` |
| `4` | `tim_nominal_blt_um` | `continuous` | `[25.0, 145.0]` | `um` |
| `5` | `tim_modulus_mpa` | `continuous` | `[0.7, 14.0]` | `MPa` |
| `6` | `tim_k_bulk_w_mk` | `continuous` | `[2.4, 10.5]` | `W_per_m_K` |
| `7` | `bolt_preload_n` | `continuous` | `[95.0, 720.0]` | `N` |
| `8` | `delta_t_operating_c` | `continuous` | `[22.0, 96.0]` | `degC` |
| `9` | `reticle_to_hbm_skew` | `continuous` | `[0.0, 0.65]` | `1` |
| `10` | `cohesive_peel_strength_mpa` | `continuous` | `[0.08, 0.62]` | `MPa` |
| `11` | `bolt_frame_asymmetry_frac` | `continuous` | `[0.0, 0.42]` | `1` |
| `12` | `void_area_fraction` | `continuous` | `[0.0, 0.34]` | `1` |
| `13` | `substrate_cte_ppm_k` | `continuous` | `[10.5, 19.2]` | `ppm_per_K` |
| `14` | `stiffener_class_disc` | `discrete design class {0, 1, 2}` | `[0.0, 2.0]` | `1` |

## 3. Output Vector (`14` 3D Continuum Channels)
| Index | Channel | Weight | Unit |
|---:|---|---:|---|
| `0` | `dome_bow_um` | `1.0` | `um` |
| `1` | `saddle_twist_um` | `1.0` | `um` |
| `2` | `blt_center_um` | `1.0` | `um` |
| `3` | `blt_corner_min_um` | `1.0` | `um` |
| `4` | `blt_corner_max_gap_um` | `1.0` | `um` |
| `5` | `contact_pressure_p90_mpa` | `1.0` | `MPa` |
| `6` | `delaminated_tim_area_frac` | `1.0` | `1` |
| `7` | `tim_peak_shear_mpa` | `1.0` | `MPa` |
| `8` | `tim_peak_peel_mpa` | `1.0` | `MPa` |
| `9` | `die_max_principal_mpa` | `1.0` | `MPa` |
| `10` | `r_tim_eff_mm2_k_w` | `1.0` | `K_mm2_per_W` |
| `11` | `r_tim_hotspot_mm2_k_w` | `1.0` | `K_mm2_per_W` |
| `12` | `die_temp_dipole_x_c` | `0.35` | `degC` |
| `13` | `substrate_strain_energy_mj` | `0.35` | `mJ` |

## 4. Audited Physical Conservation & Monotonicity Gates (`warpage_1_1_v3:check_laws`)
1. **Physical Positivity & Ordering:** `dome_bow_um..die_max_principal_mpa > 0`, `0 < delaminated_tim_area_frac < 1`, `r_tim_hotspot_mm2_k_w >= r_tim_eff_mm2_k_w > 0`, `substrate_strain_energy_mj > 0`.
2. **Clamping Preload Compression Law:** Increasing `bolt_preload_n` (`120 -> 720 N`) strictly increases `contact_pressure_p90_mpa` and strictly decreases `r_tim_eff_mm2_k_w`.
3. **Thermal Excursion Warpage Law:** Increasing `delta_t_operating_c` (`30 -> 90 degC`) strictly increases `dome_bow_um`, `tim_peak_shear_mpa`, `die_max_principal_mpa`, and `substrate_strain_energy_mj`.
4. **Void & Bulk Conductivity Laws:** Increasing `void_area_fraction` (`0.01 -> 0.30`) strictly increases `delaminated_tim_area_frac`, `r_tim_eff_mm2_k_w`, and `r_tim_hotspot_mm2_k_w`; increasing `tim_k_bulk_w_mk` (`3.0 -> 10.0 W/(m*K)`) strictly decreases `r_tim_eff_mm2_k_w`.

## 5. Transferable Continuum Physics, Cohesive Interface Mechanics & Generalization Structure
- **Asymmetric Multi-Layer Plate Bending & Dome-to-Saddle Bifurcation:** Differential thermal expansion across multi-die heterogeneous packages (`delta_t_operating_c`, `substrate_cte_ppm_k`, `reticle_to_hbm_skew`, and discrete perimeter structural restraint classes `stiffener_class_disc`) couples isotropic dome curvature with anticlastic saddle twist (`saddle_twist_um`) under diagonal clamping asymmetry (`bolt_frame_asymmetry_frac`).
- **Unilateral Cohesive Peel & Thin-Bondline Stiffening:** When thermally induced corner prying tractions exceed interfacial peel resistance (`cohesive_peel_strength_mpa`) relative to external mechanical preload (`bolt_preload_n`), peripheral bondline zones transition smoothly into delaminated vapor/air pockets (`delaminated_tim_area_frac`, `blt_corner_max_gap_um`) while compressed interior zones stiffen nonlinearly.
- **3D Lateral Constriction Spreading:** Delaminated zones and pre-existing micro-voids (`void_area_fraction`) force 3D lateral heat spreading through the active die and cold-plate base, amplifying hotspot impedance (`r_tim_hotspot_mm2_k_w`) and lateral thermal dipole skew (`die_temp_dipole_x_c`) far faster than 1D thickness ratios predict.

## 6. Local Verification
```bash
PYTHONDONTWRITEBYTECODE=1 python -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge package-warpage-tim-mechanics --version 1.1 \
  --kit kits/package-warpage-tim-mechanics-template-1.1
```
