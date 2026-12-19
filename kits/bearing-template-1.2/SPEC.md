# Cross-Roller Bearing Tilt and Contact 1.2 (`cross-roller-bearing-tilt-contact@1.2`) — `ComponentSpec` Contract

## 1. Contract & Budgets (`Carbon-JAX v3.2`, `allowlist v8`)
- **Kind:** `component` (`float64`, `max_nodes = 800`, `float_const_bytes_max = 1,024 B`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `latency_cpu_ms = 2.5 ms`)
- **Public Dataset:** `216` 2-way coupled 3D continuum housing-flange & crossed-roller contact cases (`train.npz`) + `32` practice cases (`practice.npz`)
- **Entrypoints (`recipe_v3.py`):** `init(key, kit)` and `forward(params, x_cont, x_disc, kit) -> (y_pred, log_sigma)` (`(16,)`, `(16,)`)

## 2. Input Vector (`19` channels: `17` continuous + `2` discrete design classes)
| Index | Channel | Kind | Bounds / Domain | Unit |
|---:|---|---|---|---|
| `0` | `pitch_diameter_mm` | `continuous` | `[72.0, 168.0]` | `mm` |
| `1` | `roller_diameter_mm` | `continuous` | `[5.0, 12.0]` | `mm` |
| `2` | `roller_length_mm` | `continuous` | `[4.5, 11.2]` | `mm` |
| `3` | `roller_count_disc` | `discrete even integer {20, 22, ..., 36}` | `[20.0, 36.0]` | `1` |
| `4` | `raceway_crown_um` | `continuous` | `[1.2, 7.6]` | `um` |
| `5` | `preload_interference_um` | `continuous` | `[0.8, 18.5]` | `um` |
| `6` | `flange_thickness_mm` | `continuous` | `[3.4, 14.2]` | `mm` |
| `7` | `housing_modulus_gpa` | `continuous` | `[68.0, 206.0]` | `GPa` |
| `8` | `radial_load_n` | `continuous` | `[180.0, 2650.0]` | `N` |
| `9` | `axial_load_n` | `continuous` | `[80.0, 1850.0]` | `N` |
| `10` | `overturning_moment_nm` | `continuous` | `[20.0, 340.0]` | `N_m` |
| `11` | `load_azimuth_deg` | `continuous` | `[0.0, 45.0]` | `deg` |
| `12` | `bolt_clamp_preload_kn` | `continuous` | `[3.2, 22.5]` | `kN` |
| `13` | `speed_rpm` | `continuous` | `[8.0, 125.0]` | `rpm` |
| `14` | `operating_temp_c` | `continuous` | `[-15.0, 95.0]` | `degC` |
| `15` | `shaft_to_housing_delta_t_c` | `continuous` | `[-10.0, 44.0]` | `degC` |
| `16` | `bolt_torque_asymmetry_frac` | `continuous` | `[0.0, 0.45]` | `1` |
| `17` | `bulkhead_saddle_waviness_um` | `continuous` | `[0.0, 26.0]` | `um` |
| `18` | `steel_grade_disc` | `discrete design class {0, 1, 2}` | `[0.0, 2.0]` | `1` |

## 3. Output Vector (`16` 3D Continuum Channels)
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
| `10` | `active_loaded_roller_fraction` | `1.0` | `1` |
| `11` | `bore_warp_cos2_um` | `0.3` | `um` |
| `12` | `bore_warp_sin2_um` | `0.3` | `um` |
| `13` | `bore_warp_mode3_amp_um` | `0.3` | `um` |
| `14` | `bore_warp_cos4_um` | `0.3` | `um` |
| `15` | `bore_warp_sin4_um` | `0.3` | `um` |

## 4. Audited Physical Conservation & Monotonicity Gates (`bearing_1_2_v3:check_laws`)
1. **Physical Positivity & Load-Zone Bounds:** Channels `0..10` and `13` (`bore_warp_mode3_amp_um`) `> 0`, and `0 < active_loaded_roller_fraction < 1`.
2. **Overturning Moment Law:** Increasing `overturning_moment_nm` (`30 -> 300 N*m`) strictly increases `overturning_tilt_arcmin`, `flange_liftoff_gap_p95_um`, `bolt_fillet_vm_p95_mpa`, `housing_strain_energy_mj`, and `coupled_peak_hertz_tau_mpa`.
3. **Flange Flexural Stiffness Law:** Increasing `flange_thickness_mm` (`4.0 -> 14.0 mm`) strictly decreases `overturning_tilt_arcmin` and `bolt_fillet_vm_p95_mpa`.
4. **Saddle Waviness & Radial Thermal Interference Laws:** Increasing `bulkhead_saddle_waviness_um` (`1.0 -> 24.0 um`) strictly increases `bore_radial_ovalization_rms_um`; increasing `shaft_to_housing_delta_t_c` (`-8.0 -> +40.0 degC`) strictly increases `coupled_peak_hertz_tau_mpa` and `active_loaded_roller_fraction`.

## 5. Transferable Continuum Physics, Unilateral Contact & Generalization Structure
- **Two-Way Coupled Structural Ring Compliance & Piecewise Hertzian Contact:** Alternating crossed cylindrical rollers transfer radial, axial, and overturning loads across perpendicular raceway shoulders whose local radial clearance evolves with 3D housing ovalization (`bore_radial_ovalization_rms_um`), conical shoulder twist, and logarithmic roller crowning (`raceway_crown_um`).
- **Differential Radial Thermal Interference vs. Load-Zone Collapse:** Inner-to-outer radial thermal gradients (`shaft_to_housing_delta_t_c`) combine with bulk housing-to-steel thermal expansion (`operating_temp_c`, `housing_modulus_gpa`) and assembly interference (`preload_interference_um`) to shift net raceway interference — driving smooth transitions between unloaded clearance deadbands (low `active_loaded_roller_fraction`) and full-circumference thermal preload lockup (elevated `coupled_peak_hertz_tau_mpa`).
- **Asymmetric Flange Prying Separation:** Oblique overturning moments (`load_azimuth_deg`) interacting with uneven bolt-quadrant clamping (`bolt_clamp_preload_kn`, `bolt_torque_asymmetry_frac`) and mounting-surface out-of-flatness (`bulkhead_saddle_waviness_um`) unload local flange sectors into unilateral separation (`flange_liftoff_gap_p95_um`), shifting load paths into bolt-boss fillets and inter-bolt webs.

## 6. Local Verification
```bash
PYTHONDONTWRITEBYTECODE=1 python -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge cross-roller-bearing-tilt-contact --version 1.2 \
  --kit kits/bearing-template-1.2
```
