# Cross-Roller Bearing Tilt and Contact 1.1 (`cross-roller-bearing-tilt-contact@1.1`) — `ComponentSpec` Contract

## 1. Contract & Budgets (`Carbon-JAX v3.2`, `allowlist v8`)
- **Kind:** `component` (`float64`, `max_nodes = 800`, `float_const_bytes_max = 1,024 B`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `latency_cpu_ms = 2.5 ms`)
- **Public Dataset:** `216` 2-way coupled 3D continuum `CalculiX C3D10` cases (`train.npz`) + `32` practice cases (`practice.npz`)
- **Entrypoints (`recipe_v3.py`):** `init(key, kit)` and `forward(params, x_cont, x_disc, kit) -> (y_pred, log_sigma)` (`(15,)`, `(15,)`)

## 2. Input Vector (`17` channels: `15` continuous + `2` discrete)
| Index | Channel | Kind | Bounds | Unit |
|---:|---|---|---|---|
| `0` | `pitch_diameter_mm` | `continuous` | `[72.0, 165.0]` | `mm` |
| `1` | `roller_diameter_mm` | `continuous` | `[5.0, 12.0]` | `mm` |
| `2` | `roller_length_mm` | `continuous` | `[4.5, 11.2]` | `mm` |
| `3` | `roller_count_disc` | `discrete` | `[20.0, 36.0]` | `1` |
| `4` | `raceway_crown_um` | `continuous` | `[1.2, 7.5]` | `um` |
| `5` | `preload_interference_um` | `continuous` | `[1.0, 18.0]` | `um` |
| `6` | `flange_thickness_mm` | `continuous` | `[3.5, 14.0]` | `mm` |
| `7` | `housing_modulus_gpa` | `continuous` | `[68.0, 205.0]` | `GPa` |
| `8` | `radial_load_n` | `continuous` | `[180.0, 2600.0]` | `N` |
| `9` | `axial_load_n` | `continuous` | `[80.0, 1800.0]` | `N` |
| `10` | `overturning_moment_nm` | `continuous` | `[20.0, 320.0]` | `N_m` |
| `11` | `load_azimuth_deg` | `continuous` | `[0.0, 45.0]` | `deg` |
| `12` | `bolt_clamp_preload_kn` | `continuous` | `[3.5, 22.0]` | `kN` |
| `13` | `speed_rpm` | `continuous` | `[8.0, 120.0]` | `rpm` |
| `14` | `operating_temp_c` | `continuous` | `[-15.0, 95.0]` | `degC` |
| `15` | `bulkhead_saddle_waviness_um` | `continuous` | `[0.0, 24.0]` | `um` |
| `16` | `steel_grade_disc` | `discrete` | `[0.0, 2.0]` | `1` |

## 3. Output Vector (`15` 3D Continuum Channels)
| Index | Channel | Weight | Unit |
|---:|---|---:|---|
| `0` | `overturning_tilt_arcmin` | `1.0` | `arcmin` |
| `1` | `cross_axis_wobble_arcmin` | `1.0` | `arcmin` |
| `2` | `bore_radial_ovalization_rms_um` | `1.0` | `um` |
| `3` | `raceway_conical_twist_arcmin` | `1.0` | `arcmin` |
| `4` | `flange_liftoff_gap_p95_um` | `1.0` | `um` |
| `5` | `bolt_fillet_vm_p95_mpa` | `1.0` | `MPa` |
| `6` | `interbolt_web_max_principal_mpa` | `1.0` | `MPa` |
| `7` | `raceway_octahedral_shear_mpa` | `1.0` | `MPa` |
| `8` | `housing_strain_energy_mj` | `1.0` | `mJ` |
| `9` | `coupled_peak_hertz_tau_mpa` | `1.0` | `MPa` |
| `10` | `bore_warp_cos2_um` | `0.3` | `um` |
| `11` | `bore_warp_sin2_um` | `0.3` | `um` |
| `12` | `bore_warp_mode3_amp_um` | `0.3` | `um` |
| `13` | `bore_warp_cos4_um` | `0.3` | `um` |
| `14` | `bore_warp_sin4_um` | `0.3` | `um` |
