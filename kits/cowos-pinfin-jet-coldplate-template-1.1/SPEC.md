# CoWoS Pin-Fin & Impingement-Jet Cold-Plate 1.1 (`cowos-pinfin-jet-coldplate@1.1`) — `ComponentSpec` Contract

## 1. Contract & Budgets (`Carbon-JAX v3.2`, `allowlist v8`)
- **Kind:** `component` (`float64`, `max_nodes = 800`, `float_const_bytes_max = 1,024 B`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `latency_cpu_ms = 2.5 ms`)
- **Public Dataset:** `216` 3D `OpenFOAM chtMultiRegionSimpleFoam` CHT cases (`train.npz`) + `32` practice cases (`practice.npz`)
- **Backward-Compatible Signature:** Identical `12 -> 18` inputs, outputs, `kit_tensors`, and `ports` to `1.0`.

## 2. Input Vector (`12` continuous channels)
| Index | Channel | Bounds | Unit |
|---:|---|---|---|
| `0` | `logic_power_w` | `[350.0, 1400.0]` | `watt` |
| `1` | `hbm4_total_power_w` | `[80.0, 360.0]` | `watt` |
| `2` | `flow_lpm` | `[1.2, 6.0]` | `litre_per_minute` |
| `3` | `inlet_temp_c` | `[25.0, 45.0]` | `celsius` |
| `4` | `pin_diameter_mm` | `[0.3, 0.9]` | `millimetre` |
| `5` | `pin_pitch_mm` | `[0.65, 1.8]` | `millimetre` |
| `6` | `pin_height_mm` | `[1.2, 3.8]` | `millimetre` |
| `7` | `jet_slot_width_mm` | `[0.8, 2.8]` | `millimetre` |
| `8` | `base_thickness_mm` | `[0.8, 2.6]` | `millimetre` |
| `9` | `r_tim_k_m2_w` | `[1.5e-05, 9e-05]` | `kelvin_square_metre_per_watt` |
| `10` | `logic_hotspot_skew` | `[1.0, 2.4]` | `dimensionless` |
| `11` | `hbm_gap_mm` | `[0.4, 2.2]` | `millimetre` |

## 3. Output Vector (`18` 3D CHT + `21x21` DieTop Spatial POD Channels)
| Index | Channel | Weight | Unit |
|---:|---|---:|---|
| `0` | `t_logic_peak_c` | `1.0` | `celsius` |
| `1` | `t_logic_mean_c` | `1.0` | `celsius` |
| `2` | `t_hbm4_max_c` | `1.0` | `celsius` |
| `3` | `delta_p_kpa` | `1.0` | `kilopascal` |
| `4` | `dt_jet_to_perimeter_c` | `1.0` | `celsius` |
| `5` | `h_eff_pinbank_w_m2k` | `1.0` | `watt_per_square_metre_kelvin` |
| `6` | `r_th_logic_k_w` | `0.05` | `kelvin_per_watt` |
| `7` | `r_bleed_logic_to_hbm_k_w` | `1.0` | `kelvin_per_watt` |
| `8` | `t_fluid_out_c` | `0.05` | `celsius` |
| `9` | `q_flux_logic_w_m2` | `0.05` | `watt_per_square_metre` |
| `10` | `dietop_pod_0_c` | `0.25` | `celsius` |
| `11` | `dietop_pod_1_c` | `0.25` | `celsius` |
| `12` | `dietop_pod_2_c` | `0.25` | `celsius` |
| `13` | `dietop_pod_3_c` | `0.25` | `celsius` |
| `14` | `dietop_pod_4_c` | `0.25` | `celsius` |
| `15` | `dietop_pod_5_c` | `0.25` | `celsius` |
| `16` | `dietop_pod_6_c` | `0.25` | `celsius` |
| `17` | `dietop_pod_7_c` | `0.25` | `celsius` |
