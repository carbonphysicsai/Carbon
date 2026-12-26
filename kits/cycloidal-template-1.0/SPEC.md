# Cycloidal Gear Tooth Elastohydrodynamic Contact 1.0 (`cycloidal-gear-tooth-elastohydrodynamic-contact@1.0`) — `ComponentSpec` Contract

## 1. Contract & Budgets (`Carbon-JAX v3.2`, `allowlist v8`)
- **Kind:** `component` (`float64`, `max_nodes = 800`, `float_const_bytes_max = 1,024 B`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `latency_cpu_ms = 2.5 ms`)
- **Public Dataset:** `216` coupled 3D-sliced multi-tooth Signorini contact, 2D starved TEHD Reynolds + elastic half-space + GW mixed lubrication + conjugate thermal energy, and 4-pin exterior Q-DEIM cases (`train.npz`) + `32` practice cases (`practice.npz`)
- **Entrypoints (`recipe_v3.py`):** `init(key, kit)` and `forward(params, x_cont, x_disc, kit) -> (y_pred, log_sigma)` (`(16,)`, `(16,)`)
- **Published `kit` Tensors:** `kit["x_mid"]` (`(17,)` `float64`), `kit["x_span"]` (`(17,)` `float64`), `kit["y_scale"]` (`(16,)` `float64`), and `kit["cycloid_steel_lube_table"]` (`(3, 6)` `float64`, columns `[E_GPa, nu, sigma_limit_MPa, S_roelands, k_steel_W_mK, mu_bnd]`)

## 2. Input Vector (`18` channels: `17` continuous + `1` discrete steel/lubricant class)
| Index | Channel | Kind | Bounds / Domain | Unit |
|---:|---|---|---|---|
| `0` | `cycloid_pitch_radius_mm` | `continuous` | `[24.0, 78.0]` | `mm` |
| `1` | `disc_face_width_mm` | `continuous` | `[6.0, 22.0]` | `mm` |
| `2` | `pin_roller_radius_mm` | `continuous` | `[1.8, 5.4]` | `mm` |
| `3` | `profile_modification_um` | `continuous` | `[2.0, 28.0]` | `um` |
| `4` | `eccentricity_ratio` | `continuous` | `[0.32, 0.72]` | `1` |
| `5` | `pin_pitch_error_um` | `continuous` | `[1.0, 18.0]` | `um` |
| `6` | `transmitted_torque_nm` | `continuous` | `[35.0, 480.0]` | `N_m` |
| `7` | `input_speed_rpm` | `continuous` | `[400.0, 4200.0]` | `rpm` |
| `8` | `shock_overload_factor` | `continuous` | `[1.0, 3.8]` | `1` |
| `9` | `housing_bulk_temp_c` | `continuous` | `[20.0, 95.0]` | `degC` |
| `10` | `lube_base_viscosity_cst` | `continuous` | `[18.0, 180.0]` | `cSt` |
| `11` | `pressure_viscosity_gpa_inv` | `continuous` | `[11.0, 24.0]` | `inv_GPa` |
| `12` | `composite_roughness_um` | `continuous` | `[0.08, 0.55]` | `um` |
| `13` | `eccentric_bearing_clearance_um` | `continuous` | `[4.0, 32.0]` | `um` |
| `14` | `overturning_tilt_arcmin` | `continuous` | `[0.0, 4.5]` | `arcmin` |
| `15` | `housing_radial_stiffness_gn_m` | `continuous` | `[0.45, 2.8]` | `GN_per_m` |
| `16` | `inlet_meniscus_fill_frac` | `continuous` | `[0.32, 0.96]` | `1` |
| `17` | `steel_lube_class_disc` | `discrete {0: 52100/PAO, 1: 9310/Ester-MoDTC, 2: Cryo-M50/PFPE}` | `[0.0, 2.0]` | `1` |

## 3. Output Vector (`16` TEHD Contact, Fatigue, Stiffness & Q-DEIM Channels)
| Index | Channel | Weight | Unit |
|---:|---|---:|---|
| `0` | `peak_ehd_pressure_gpa` | `1.0` | `GPa` |
| `1` | `min_film_thickness_um` | `1.0` | `um` |
| `2` | `lambda_lubrication_ratio` | `1.0` | `1` |
| `3` | `asperity_load_share_frac` | `1.0` | `1` |
| `4` | `flash_contact_peak_temp_c` | `1.0` | `degC` |
| `5` | `subsurface_octahedral_shear_mpa` | `1.0` | `MPa` |
| `6` | `l10_contact_fatigue_khours` | `1.0` | `khr` |
| `7` | `shock_impact_survival_margin` | `1.0` | `1` |
| `8` | `zero_backlash_torque_ripple_pct` | `1.0` | `pct` |
| `9` | `torsional_stiffness_knm_per_rad` | `1.0` | `kN_m_per_rad` |
| `10` | `ehd_churning_power_loss_w` | `1.0` | `W` |
| `11` | `qdeim_pin1_drive_flange_temp_c` | `1.0` | `degC` |
| `12` | `qdeim_pin2_nondrive_flange_temp_c` | `1.0` | `degC` |
| `13` | `qdeim_pin3_ring_strain_ue` | `1.0` | `1` |
| `14` | `qdeim_pin4_mesh_accel_mps2` | `0.35` | `m_per_s2` |
| `15` | `housing_thermal_dipole_c` | `0.35` | `degC` |

## 4. Typed MoE Ports (`exam_v3.json`)
- `em_drive_wrench_in` (`in`, `electromagnetic`, `x[6, 7]`): `transmitted_torque_nm` (`N*m`), `input_speed_rpm` (`rpm`).
- `bearing_tilt_thermal_in` (`in`, `mechanical_wrench`, `x[9, 14]`): `housing_bulk_temp_c` (`degC`), `overturning_tilt_arcmin` (`arcmin`).
- `reducer_joint_sensor_out` (`out`, `mechanical_wrench`, `y[8, 9, 11, 13]`): `zero_backlash_torque_ripple_pct` (`%`), `torsional_stiffness_knm_per_rad` (`kN*m/rad`), `qdeim_pin1_drive_flange_temp_c` (`degC`), `qdeim_pin3_ring_strain_ue` (`1`).
- `housing_thermal_out` (`out`, `thermal_interface`, `y[4, 11, 12, 15]`): `flash_contact_peak_temp_c` (`degC`), `qdeim_pin1_drive_flange_temp_c` (`degC`), `qdeim_pin2_nondrive_flange_temp_c` (`degC`), `housing_thermal_dipole_c` (`degC`).

## 5. Audited Physical Conservation & Monotonicity Gates (`cycloidal_1_0_v3:check_laws`)
1. **Positivity, Bounds & Thermal Ordering:** `peak_ehd_pressure_gpa > 0`, `min_film_thickness_um > 0`, `lambda_lubrication_ratio > 0`, `0 < asperity_load_share_frac < 1`, per-row `flash_contact_peak_temp_c > max(20.0, housing_bulk_temp_c)`, `subsurface_octahedral_shear_mpa > 0`, `l10_contact_fatigue_khours > 0`, `shock_impact_survival_margin > 0`, `zero_backlash_torque_ripple_pct > 0`, `torsional_stiffness_knm_per_rad > 0`, `ehd_churning_power_loss_w > 0`, `qdeim_pin1_drive_flange_temp_c > 20.0`, `qdeim_pin2_nondrive_flange_temp_c > 20.0`, `qdeim_pin3_ring_strain_ue > 0`, and `qdeim_pin4_mesh_accel_mps2 > 0`.
2. **Torque & Shock Overload Law:** Increasing `transmitted_torque_nm` (`60 -> 440 N*m`) or `shock_overload_factor` (`1.5 -> 3.6`) strictly increases `peak_ehd_pressure_gpa`, `subsurface_octahedral_shear_mpa`, `flash_contact_peak_temp_c`, and `qdeim_pin3_ring_strain_ue`, and strictly decreases `l10_contact_fatigue_khours` and `shock_impact_survival_margin`.
3. **Speed, Viscosity & Roughness EHD/Mixed-Lubrication Law:** Increasing `input_speed_rpm` (`500 -> 3800 rpm`) or `lube_base_viscosity_cst` (`24 -> 160 cSt`) strictly increases `min_film_thickness_um` and `lambda_lubrication_ratio` and strictly decreases `asperity_load_share_frac`; increasing `composite_roughness_um` (`0.10 -> 0.50 um`) strictly decreases `lambda_lubrication_ratio` and `l10_contact_fatigue_khours` and strictly increases `asperity_load_share_frac`.
4. **Meniscus Starvation, Thermal & Misalignment/Compliance Law:** Decreasing `inlet_meniscus_fill_frac` (`0.92 -> 0.35`) strictly decreases `min_film_thickness_um` and `lambda_lubrication_ratio` and strictly increases `asperity_load_share_frac` and `flash_contact_peak_temp_c`; increasing `housing_bulk_temp_c` (`30 -> 88 degC`) strictly increases `qdeim_pin1_drive_flange_temp_c`, `qdeim_pin2_nondrive_flange_temp_c`, and `flash_contact_peak_temp_c` and strictly decreases `min_film_thickness_um`; increasing `overturning_tilt_arcmin` (`0.2 -> 4.0 arcmin`) strictly increases `peak_ehd_pressure_gpa` and `subsurface_octahedral_shear_mpa`; increasing `pin_pitch_error_um` (`2.0 -> 16.0 um`) strictly increases `zero_backlash_torque_ripple_pct`; lowering `housing_radial_stiffness_gn_m` (`2.5 -> 0.55 GN/m`) strictly lowers `torsional_stiffness_knm_per_rad`.

## 6. Local Verification
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge cycloidal-gear-tooth-elastohydrodynamic-contact --version 1.0 \
  --kit kits/cycloidal-template-1.0
```
