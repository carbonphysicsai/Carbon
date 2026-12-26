# Dripless Quick-Disconnect Poppet & Cavitation 1.0 (`dripless-quick-disconnect-poppet-cavitation@1.0`) — `ComponentSpec` Contract

## 1. Contract & Budgets (`Carbon-JAX v3.2`, `allowlist v8`)
- **Kind:** `component` (`float64`, `max_nodes = 800`, `float_const_bytes_max = 1,024 B`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `latency_cpu_ms = 2.5 ms`, `param_bytes_max = 131,072 B`)
- **Public Dataset:** `160` 3D `CalculiX C3D10` thermo-structural poppet-guide/locking-raceway/gland + coupled 2D `(s, theta)` annular vena-contracta & Schnerr-Sauer cavitation cases (`train.npz`) + `32` practice cases (`practice.npz`)
- **Entrypoints (`recipe_v3.py`):** `init(key, kit)` and `forward(params, x_cont, x_disc, kit) -> (y_pred, log_sigma)` (`(16,)`, `(16,)`)

## 2. Input Vector (`18` channels: `17` continuous + `1` discrete alloy/elastomer/coolant class)
| Index | Channel | Kind | Bounds / Domain | Unit |
|---:|---|---|---|---|
| `0` | `nominal_bore_dia_mm` | `continuous` | `[9.0, 25.0]` | `mm` |
| `1` | `poppet_stroke_max_mm` | `continuous` | `[2.2, 7.8]` | `mm` |
| `2` | `poppet_cone_half_angle_deg` | `continuous` | `[22.0, 58.0]` | `deg` |
| `3` | `annular_gap_ratio` | `continuous` | `[0.18, 0.56]` | `1` |
| `4` | `spring_preload_n` | `continuous` | `[14.0, 115.0]` | `N` |
| `5` | `spring_rate_n_per_mm` | `continuous` | `[3.5, 32.0]` | `N_per_mm` |
| `6` | `volumetric_flow_lpm` | `continuous` | `[2.5, 42.0]` | `L_per_min` |
| `7` | `supply_static_pressure_kpa` | `continuous` | `[95.0, 520.0]` | `kPa` |
| `8` | `coolant_inlet_temp_c` | `continuous` | `[18.0, 78.0]` | `degC` |
| `9` | `hose_side_moment_nm` | `continuous` | `[0.4, 24.0]` | `N_m` |
| `10` | `oring_initial_squeeze_pct` | `continuous` | `[11.0, 28.0]` | `pct` |
| `11` | `seat_edge_radius_mm` | `continuous` | `[0.15, 1.60]` | `mm` |
| `12` | `surface_roughness_um` | `continuous` | `[0.3, 4.2]` | `um` |
| `13` | `fouling_particulate_index` | `continuous` | `[0.0, 0.85]` | `1` |
| `14` | `ambient_delta_t_c` | `continuous` | `[-15.0, 65.0]` | `degC` |
| `15` | `mate_cycles_log10` | `continuous` | `[2.0, 5.5]` | `1` |
| `16` | `dissolved_gas_ppm` | `continuous` | `[5.0, 85.0]` | `ppm` |
| `17` | `uqd_seal_fluid_disc` | `discrete {0: 316L/EPDM/PG25, 1: 6061-T6/FKM/PAO, 2: Ti-6Al-4V/FFKM/HFE}` | `[0.0, 2.0]` | `1` |

## 3. Output Vector (`16` 3D Hydraulic, Cavitation, Seal Contact & Virtual-Strain Channels)
| Index | Channel | Weight | Unit |
|---:|---|---:|---|
| `0` | `pressure_drop_kpa` | `1.0` | `kPa` |
| `1` | `flow_coefficient_cv` | `1.0` | `1` |
| `2` | `cavitation_vapor_void_peak` | `1.0` | `1` |
| `3` | `choked_flow_margin` | `1.0` | `1` |
| `4` | `poppet_effective_lift_mm` | `1.0` | `mm` |
| `5` | `disconnect_inclusion_ul` | `1.0` | `uL` |
| `6` | `oring_retained_contact_frac` | `1.0` | `1` |
| `7` | `hydraulic_dissipation_w` | `1.0` | `W` |
| `8` | `poppet_guide_vonmises_mpa` | `1.0` | `MPa` |
| `9` | `locking_groove_stress_mpa` | `1.0` | `MPa` |
| `10` | `poppet_cocking_tilt_mrad` | `1.0` | `mrad` |
| `11` | `cavitation_erosion_margin` | `1.0` | `1` |
| `12` | `qdeim_pin1_throat_hoop_strain_ue` | `1.0` | `1` |
| `13` | `qdeim_pin2_gland_axial_strain_ue` | `1.0` | `1` |
| `14` | `qdeim_pin3_collar_bending_strain_ue` | `0.35` | `1` |
| `15` | `qdeim_pin4_outlet_shear_strain_ue` | `0.35` | `1` |

## 4. Typed MoE Ports (`exam_v3.json`)
- `coolant_stream_in`: `volumetric_flow_lpm`, `supply_static_pressure_kpa`, `coolant_inlet_temp_c`
- `mechanical_coupling_in`: `hose_side_moment_nm`, `spring_preload_n`, `oring_initial_squeeze_pct`
- `uqd_hydraulic_seal_out`: `pressure_drop_kpa`, `flow_coefficient_cv`, `cavitation_vapor_void_peak`, `disconnect_inclusion_ul`, `oring_retained_contact_frac`
- `qdeim_strain_out`: `qdeim_pin1_throat_hoop_strain_ue`, `qdeim_pin2_gland_axial_strain_ue`, `qdeim_pin3_collar_bending_strain_ue`, `qdeim_pin4_outlet_shear_strain_ue`

## 5. Audited Physical Conservation & Monotonicity Gates (`uqd_1_0_v3:check_laws`)
1. **Physical Bounds & Positivity:** `0 < cavitation_vapor_void_peak < 1.0`, `0 < oring_retained_contact_frac <= 1.0`, and all remaining outputs strictly positive and finite (`±15%` OOB finite on all valid inputs, guarding signed `ambient_delta_t_c` smoothly).
2. **Volumetric Flow Rate Cavitation & Loss Law:** Increasing `volumetric_flow_lpm` (`6.0 -> 38.0 L_per_min`) strictly increases `pressure_drop_kpa`, `cavitation_vapor_void_peak`, `hydraulic_dissipation_w`, and `qdeim_pin4_outlet_shear_strain_ue`, while strictly reducing `choked_flow_margin` and `cavitation_erosion_margin`.
3. **Supply Static Pressure Cavitation Suppression Law:** Increasing `supply_static_pressure_kpa` (`120.0 -> 480.0 kPa` at active flow) strictly reduces `cavitation_vapor_void_peak` and strictly increases `choked_flow_margin`, `cavitation_erosion_margin`, and `qdeim_pin1_throat_hoop_strain_ue`.
4. **Off-Axis Hose Moment Cocking & Seal Law:** Increasing `hose_side_moment_nm` (`2.0 -> 20.0 N_m`) strictly increases `disconnect_inclusion_ul`, `poppet_guide_vonmises_mpa`, `locking_groove_stress_mpa`, `poppet_cocking_tilt_mrad`, and `qdeim_pin3_collar_bending_strain_ue`, while strictly reducing `oring_retained_contact_frac`.
5. **Nominal Bore Capacity Law:** Increasing `nominal_bore_dia_mm` (`10.0 -> 24.0 mm` at active flow) strictly increases `flow_coefficient_cv` and strictly reduces `pressure_drop_kpa`.

## 6. Local Verification
```bash
PYTHONDONTWRITEBYTECODE=1 python -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge dripless-quick-disconnect-poppet-cavitation --version 1.0 \
  --kit kits/uqd-template-1.0
```
