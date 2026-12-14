# Rack CDU Manifold and UQD Maldistribution 1.0 (ComponentSpec v3.2, allowlist v8) (`rack-cdu-manifold-uqd-maldistribution@1.0`) — `ComponentSpec` Specification

## 1. Physical Continuum Surrogate Contract
- **Contract Kind:** `component` (`ComponentSpec`, pure-JAX `float64` Level-4 `allowlist v8`)
- **Public Training Set:** `240` continuum 3D truth solves (`train.npz`) + `32` disjoint practice cases (`practice.npz`)
- **Anti-Smuggling & Graph Budgets (`v3.2`):** `max_nodes = 800`, `float_const_bytes_max = 1,024 B`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `latency_cpu_ms = 2.5 ms` (`CEILING_SECONDS = 0.0025 s`)
- **Entrypoints (`recipe_v3.py`):**
  - `init(key, kit) -> {"physics": [...], "trust": [...]}`
  - `forward(params, x_cont, x_disc, kit) -> (y_pred, log_sigma)` (`y_pred` shape `(18,)`, `log_sigma` shape `(18,)`)

## 2. Design & Operating Input Vector (`16` channels)
| Index | Channel | Kind | Domain Bounds |
|---:|---|---|---|
| `0` | `header_inlet_id_mm` | `continuous` | `[22.0, 44.0]` |
| `1` | `header_taper_ratio` | `continuous` | `[0.58, 1.0]` |
| `2` | `branch_id_mm` | `continuous` | `[8.0, 15.0]` |
| `3` | `branch_pitch_mm` | `continuous` | `[60.0, 125.0]` |
| `4` | `supply_pressure_kpa` | `continuous` | `[115.0, 290.0]` |
| `5` | `inlet_temp_c` | `continuous` | `[20.0, 38.0]` |
| `6` | `glycol_frac` | `continuous` | `[0.0, 0.38]` |
| `7` | `uqd_cv_nom` | `continuous` | `[0.62, 1.45]` |
| `8` | `uqd_clog_sled1_frac` | `continuous` | `[0.0, 0.55]` |
| `9` | `uqd_clog_sled8_frac` | `continuous` | `[0.0, 0.55]` |
| `10` | `sled_power_base_w` | `continuous` | `[420.0, 1150.0]` |
| `11` | `sled_power_top_skew` | `continuous` | `[0.85, 1.38]` |
| `12` | `elevation_head_m` | `continuous` | `[1.2, 2.4]` |
| `13` | `return_backpressure_kpa` | `continuous` | `[25.0, 68.0]` |
| `14` | `pump_speed_ratio` | `continuous` | `[0.72, 1.18]` |
| `15` | `manifold_layout_disc` | `discrete` | `[0.0, 1.0]` |

## 3. Continuum Output & POD Field Vector (`18` channels)
| Index | Channel | Cell Weight |
|---:|---|---:|
| `0` | `sled1_flow_lpm` | `1.0` |
| `1` | `sled2_flow_lpm` | `1.0` |
| `2` | `sled3_flow_lpm` | `1.0` |
| `3` | `sled4_flow_lpm` | `1.0` |
| `4` | `sled5_flow_lpm` | `1.0` |
| `5` | `sled6_flow_lpm` | `1.0` |
| `6` | `sled7_flow_lpm` | `1.0` |
| `7` | `sled8_flow_lpm` | `1.0` |
| `8` | `total_rack_flow_lpm` | `1.0` |
| `9` | `delta_p_rack_kpa` | `1.0` |
| `10` | `pump_hydraulic_power_w` | `1.0` |
| `11` | `npsha_cavitation_margin_kpa` | `1.0` |
| `12` | `worst_sled_starvation_dt_c` | `1.0` |
| `13` | `maldistribution_std_pct` | `1.0` |
| `14` | `header_pod_0_kpa` | `0.25` |
| `15` | `header_pod_1_kpa` | `0.25` |
| `16` | `header_pod_2_kpa` | `0.25` |
| `17` | `header_pod_3_kpa` | `0.25` |

## 4. Mandatory Physics & Self-Trust Invariants
- $C^1$ smooth primitives only (`0` piecewise `where`/`clip`/`abs`/`max`/`min` kinks in `physics` predictions).
- Domain physical positivity, conservation, and monotonicity laws enforced by `carbon.scoring.v3_plugins.manifold_1_0_v3:check_laws` across interior and `±15%` out-of-box probes.
- Strict graph disconnection between `params["trust"]` and `y_pred`, with calibrated `log_sigma` uncertainty across interior and out-of-distribution regimes.
