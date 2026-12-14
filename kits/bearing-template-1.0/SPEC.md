# Cross-Roller Bearing Tilt and Contact 1.0 (ComponentSpec v3.2, allowlist v8) (`cross-roller-bearing-tilt-contact@1.0`) — `ComponentSpec` Specification

## 1. Physical Continuum Surrogate Contract
- **Contract Kind:** `component` (`ComponentSpec`, pure-JAX `float64` Level-4 `allowlist v8`)
- **Public Training Set:** `240` continuum 3D truth solves (`train.npz`) + `32` disjoint practice cases (`practice.npz`)
- **Anti-Smuggling & Graph Budgets (`v3.2`):** `max_nodes = 800`, `float_const_bytes_max = 1,024 B`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `latency_cpu_ms = 2.5 ms` (`CEILING_SECONDS = 0.0025 s`)
- **Entrypoints (`recipe_v3.py`):**
  - `init(key, kit) -> {"physics": [...], "trust": [...]}`
  - `forward(params, x_cont, x_disc, kit) -> (y_pred, log_sigma)` (`y_pred` shape `(14,)`, `log_sigma` shape `(14,)`)

## 2. Design & Operating Input Vector (`15` channels)
| Index | Channel | Kind | Domain Bounds |
|---:|---|---|---|
| `0` | `pitch_diameter_mm` | `continuous` | `[72.0, 165.0]` |
| `1` | `roller_diameter_mm` | `continuous` | `[5.0, 12.0]` |
| `2` | `roller_length_mm` | `continuous` | `[4.5, 11.2]` |
| `3` | `roller_count_disc` | `discrete` | `[20.0, 36.0]` |
| `4` | `raceway_crown_um` | `continuous` | `[1.2, 7.5]` |
| `5` | `preload_interference_um` | `continuous` | `[1.0, 18.0]` |
| `6` | `flange_thickness_mm` | `continuous` | `[4.0, 14.0]` |
| `7` | `housing_modulus_gpa` | `continuous` | `[68.0, 205.0]` |
| `8` | `radial_load_n` | `continuous` | `[180.0, 2400.0]` |
| `9` | `axial_load_n` | `continuous` | `[80.0, 1600.0]` |
| `10` | `overturning_moment_nm` | `continuous` | `[20.0, 280.0]` |
| `11` | `speed_rpm` | `continuous` | `[8.0, 120.0]` |
| `12` | `operating_temp_c` | `continuous` | `[22.0, 88.0]` |
| `13` | `grease_visc_cst` | `continuous` | `[28.0, 140.0]` |
| `14` | `steel_grade_disc` | `discrete` | `[0.0, 2.0]` |

## 3. Continuum Output & POD Field Vector (`14` channels)
| Index | Channel | Cell Weight |
|---:|---|---:|
| `0` | `overturning_tilt_arcmin` | `1.0` |
| `1` | `radial_deflection_um` | `1.0` |
| `2` | `axial_deflection_um` | `1.0` |
| `3` | `peak_hertz_subsurface_tau_mpa` | `1.0` |
| `4` | `edge_truncation_ratio` | `1.0` |
| `5` | `friction_torque_nm` | `1.0` |
| `6` | `log10_l10_fatigue_hours` | `1.0` |
| `7` | `bearing_flange_mass_kg` | `1.0` |
| `8` | `roller_load_pod_0` | `0.25` |
| `9` | `roller_load_pod_1` | `0.25` |
| `10` | `roller_load_pod_2` | `0.25` |
| `11` | `roller_load_pod_3` | `0.25` |
| `12` | `roller_load_pod_4` | `0.25` |
| `13` | `roller_load_pod_5` | `0.25` |

## 4. Mandatory Physics & Self-Trust Invariants
- $C^1$ smooth primitives only (`0` piecewise `where`/`clip`/`abs`/`max`/`min` kinks in `physics` predictions).
- Domain physical positivity, conservation, and monotonicity laws enforced by `carbon.scoring.v3_plugins.bearing_1_0_v3:check_laws` across interior and `±15%` out-of-box probes.
- Strict graph disconnection between `params["trust"]` and `y_pred`, with calibrated `log_sigma` uncertainty across interior and out-of-distribution regimes.
