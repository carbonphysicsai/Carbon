# eVTOL DC-Link Film Capacitor Ripple & Electrothermal 1.0 (`evtol-dclink-film-capacitor-ripple-thermal@1.0`) — `ComponentSpec` Contract

## 1. Contract & Budgets (`Carbon-JAX v3.2`, `allowlist v8`)
- **Kind:** `component` (`float64`, `max_nodes = 800`, `float_const_bytes_max = 1,024 B`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `latency_cpu_ms = 2.5 ms`, `param_bytes_max = 131,072 B`)
- **Public Dataset:** `160` 3D multi-filament `16-68 kHz PEEC` + 3D orthotropic electrothermal FVM + `CalculiX C3D10` schoopage/potting thermo-mechanical cases (`train.npz`) + `32` practice cases (`practice.npz`)
- **Entrypoints (`recipe_v3.py`):** `init(key, kit)` and `forward(params, x_cont, x_disc, kit) -> (y_pred, log_sigma)` (`(16,)`, `(16,)`)

## 2. Input Vector (`18` channels: `17` continuous + `1` discrete dielectric/busbar class)
| Index | Channel | Kind | Bounds / Domain | Unit |
|---:|---|---|---|---|
| `0` | `bobbin_width_mm` | `continuous` | `[32.0, 96.0]` | `mm` |
| `1` | `bobbin_height_mm` | `continuous` | `[28.0, 82.0]` | `mm` |
| `2` | `film_thickness_um` | `continuous` | `[2.6, 7.2]` | `um` |
| `3` | `parallel_bobbin_count` | `continuous` | `[4.0, 16.0]` | `1` |
| `4` | `busbar_cu_thickness_mm` | `continuous` | `[0.8, 3.6]` | `mm` |
| `5` | `busbar_dielectric_gap_mm` | `continuous` | `[0.15, 1.40]` | `mm` |
| `6` | `dc_bus_voltage_v` | `continuous` | `[550.0, 1150.0]` | `V` |
| `7` | `rms_ripple_current_a` | `continuous` | `[25.0, 240.0]` | `A` |
| `8` | `switching_freq_khz` | `continuous` | `[16.0, 68.0]` | `kHz` |
| `9` | `harmonic_crest_factor` | `continuous` | `[1.25, 2.85]` | `1` |
| `10` | `baseplate_coolant_temp_c` | `continuous` | `[25.0, 78.0]` | `degC` |
| `11` | `potting_conductivity_w_mk` | `continuous` | `[0.45, 2.80]` | `W_per_m_K` |
| `12` | `schoopage_contact_res_mohm` | `continuous` | `[0.15, 1.90]` | `mOhm` |
| `13` | `metallization_sheet_ohm_sq` | `continuous` | `[1.8, 12.5]` | `Ohm` |
| `14` | `ambient_air_delta_t_c` | `continuous` | `[-20.0, 55.0]` | `degC` |
| `15` | `mission_hours_log10` | `continuous` | `[2.0, 4.6]` | `1` |
| `16` | `clamp_preload_kn` | `continuous` | `[2.5, 18.0]` | `kN` |
| `17` | `dclink_dielectric_bus_disc` | `discrete {0: BOPP/Kapton-Cu, 1: PEN/Nomex-Cu, 2: COC-PP/AlN-Cu}` | `[0.0, 2.0]` | `1` |

## 3. Output Vector (`16` 3D PEEC, Electrothermal, Stress & Virtual-Sensor Channels)
| Index | Channel | Weight | Unit |
|---:|---|---:|---|
| `0` | `core_hotspot_temp_c` | `1.0` | `degC` |
| `1` | `core_to_base_delta_t_c` | `1.0` | `degC` |
| `2` | `equivalent_esr_mohm` | `1.0` | `mOhm` |
| `3` | `loop_esl_nh` | `1.0` | `nH` |
| `4` | `total_power_loss_w` | `1.0` | `W` |
| `5` | `current_sharing_skew_ratio` | `1.0` | `1` |
| `6` | `dielectric_loss_fraction` | `1.0` | `1` |
| `7` | `peak_ripple_voltage_vpp` | `1.0` | `V` |
| `8` | `schoopage_end_vonmises_mpa` | `1.0` | `MPa` |
| `9` | `potting_interface_shear_mpa` | `1.0` | `MPa` |
| `10` | `capacitance_retention_frac` | `1.0` | `1` |
| `11` | `electrothermal_safety_margin` | `1.0` | `1` |
| `12` | `qdeim_pin1_top_case_temp_c` | `1.0` | `degC` |
| `13` | `qdeim_pin2_bus_tab_temp_c` | `1.0` | `degC` |
| `14` | `qdeim_pin3_endcap_strain_ue` | `0.35` | `1` |
| `15` | `qdeim_pin4_sidewall_strain_ue` | `0.35` | `1` |

## 4. Typed MoE Ports (`exam_v3.json`)
- `inverter_ripple_in`: `dc_bus_voltage_v`, `rms_ripple_current_a`, `switching_freq_khz`, `harmonic_crest_factor`
- `coldplate_mount_in`: `baseplate_coolant_temp_c`, `potting_conductivity_w_mk`, `clamp_preload_kn`
- `dclink_impedance_thermal_out`: `core_hotspot_temp_c`, `equivalent_esr_mohm`, `loop_esl_nh`, `total_power_loss_w`, `peak_ripple_voltage_vpp`
- `qdeim_case_out`: `qdeim_pin1_top_case_temp_c`, `qdeim_pin2_bus_tab_temp_c`, `qdeim_pin3_endcap_strain_ue`, `qdeim_pin4_sidewall_strain_ue`

## 5. Audited Physical Conservation & Monotonicity Gates (`dclink_1_0_v3:check_laws`)
1. **Physical Bounds & Positivity:** `current_sharing_skew_ratio > 1.0`, `0 < dielectric_loss_fraction < 1.0`, `0 < capacitance_retention_frac <= 1.0`, and all remaining outputs strictly positive and finite (`±15%` OOB finite on all valid inputs, guarding signed `ambient_air_delta_t_c` smoothly).
2. **RMS Ripple Current Heating & Stress Law:** Increasing `rms_ripple_current_a` (`40.0 -> 200.0 A`) strictly increases `core_hotspot_temp_c`, `core_to_base_delta_t_c`, `total_power_loss_w`, `peak_ripple_voltage_vpp`, `schoopage_end_vonmises_mpa`, and `qdeim_pin2_bus_tab_temp_c`, while strictly reducing `electrothermal_safety_margin`.
3. **DC Bus Voltage Dielectric & Self-Healing Law:** Increasing `dc_bus_voltage_v` (`600.0 -> 1000.0 V`) strictly increases `core_hotspot_temp_c` and `total_power_loss_w`, while strictly reducing `capacitance_retention_frac` and `electrothermal_safety_margin`.
4. **Busbar Dielectric Gap Inductance Law:** Increasing `busbar_dielectric_gap_mm` (`0.25 -> 1.25 mm`) strictly increases `loop_esl_nh` and `current_sharing_skew_ratio`.
5. **Potting Thermal Conductivity Cooling Law:** Increasing `potting_conductivity_w_mk` (`0.60 -> 2.50 W_per_m_K` at active ripple) strictly decreases `core_hotspot_temp_c` and `core_to_base_delta_t_c`, while strictly increasing `electrothermal_safety_margin`.

## 6. Local Verification
```bash
PYTHONDONTWRITEBYTECODE=1 python -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge evtol-dclink-film-capacitor-ripple-thermal --version 1.0 \
  --kit kits/dclink-template-1.0
```
