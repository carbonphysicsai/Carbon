# Rack CDU Manifold and UQD Maldistribution 1.1 (`rack-cdu-manifold-uqd-maldistribution@1.1`) — `ComponentSpec` Contract

## 1. Contract & Budgets (`Carbon-JAX v3.2`, `allowlist v8`)
- **Kind:** `component` (`float64`, `max_nodes = 800`, `float_const_bytes_max = 1,024 B`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `latency_cpu_ms = 2.5 ms`)
- **Public Dataset:** `216` 3D `OpenFOAM` swirling-elbow & Venturi-baffle CFD cases (`train.npz`) + `32` practice cases (`practice.npz`)

## 2. Input Vector (`17` channels: `16` continuous + `1` discrete)
| Index | Channel | Kind | Bounds | Unit |
|---:|---|---|---|---|
| `0` | `header_inlet_id_mm` | `continuous` | `[22.0, 44.0]` | `mm` |
| `1` | `header_taper_ratio` | `continuous` | `[0.56, 1.0]` | `1` |
| `2` | `branch_id_mm` | `continuous` | `[8.0, 15.0]` | `mm` |
| `3` | `branch_pitch_mm` | `continuous` | `[58.0, 125.0]` | `mm` |
| `4` | `supply_pressure_kpa` | `continuous` | `[120.0, 300.0]` | `kPa` |
| `5` | `inlet_temp_c` | `continuous` | `[18.0, 42.0]` | `degC` |
| `6` | `glycol_frac` | `continuous` | `[0.0, 0.45]` | `1` |
| `7` | `uqd_cv_nom` | `continuous` | `[0.6, 1.45]` | `1` |
| `8` | `uqd_skew_sled1_frac` | `continuous` | `[0.0, 0.58]` | `1` |
| `9` | `uqd_skew_sled8_frac` | `continuous` | `[0.0, 0.58]` | `1` |
| `10` | `hot_unplug_surge_frac` | `continuous` | `[0.0, 0.65]` | `1` |
| `11` | `inlet_elbow_swirl_num` | `continuous` | `[0.15, 1.35]` | `1` |
| `12` | `baffle_rib_blockage_frac` | `continuous` | `[0.04, 0.44]` | `1` |
| `13` | `elevation_head_m` | `continuous` | `[1.1, 2.5]` | `m` |
| `14` | `return_backpressure_kpa` | `continuous` | `[22.0, 68.0]` | `kPa` |
| `15` | `pump_speed_ratio` | `continuous` | `[0.72, 1.2]` | `1` |
| `16` | `manifold_feed_disc` | `discrete` | `[0.0, 2.0]` | `1` |

## 3. Output Vector (`18` 3D OpenFOAM Field Channels)
| Index | Channel | Weight | Unit |
|---:|---|---:|---|
| `0` | `sled1_flow_lpm` | `1.0` | `L/min` |
| `1` | `sled2_flow_lpm` | `1.0` | `L/min` |
| `2` | `sled3_flow_lpm` | `1.0` | `L/min` |
| `3` | `sled4_flow_lpm` | `1.0` | `L/min` |
| `4` | `sled5_flow_lpm` | `1.0` | `L/min` |
| `5` | `sled6_flow_lpm` | `1.0` | `L/min` |
| `6` | `sled7_flow_lpm` | `1.0` | `L/min` |
| `7` | `sled8_flow_lpm` | `1.0` | `L/min` |
| `8` | `total_rack_flow_lpm` | `0.5` | `L/min` |
| `9` | `header_total_dp_kpa` | `0.35` | `kPa` |
| `10` | `collar_vena_contracta_suction_kpa` | `1.0` | `kPa` |
| `11` | `maldistribution_std_pct` | `1.0` | `pct` |
| `12` | `worst_branch_starvation_ratio` | `1.0` | `1` |
| `13` | `tee_core_vorticity_p90_s_inv` | `1.0` | `1/s` |
| `14` | `branch_velocity_distortion_idx` | `1.0` | `1` |
| `15` | `header_p_mode1_kpa` | `0.35` | `kPa` |
| `16` | `header_p_mode2_kpa` | `0.35` | `kPa` |
| `17` | `header_swirl_mode1_s_inv` | `0.35` | `1/s` |

## 4. Transferable Continuum Hydraulics, Topological Symmetries & Conservation Laws

### A. Competing Axial Momentum Recovery vs. Frictional & Swirl Dissipation
- **Header Static-Pressure Balance:** Parallel branch flow sharing is governed by the competition between **axial Bernoulli static-pressure recovery** (as trunk fluid decelerates past successive branch takeoffs, shaped by `header_taper_ratio` and `header_inlet_id_mm`) and **distributed wall friction, form drag, and hydrostatic head** (`branch_pitch_mm`, `baffle_rib_blockage_frac`, `elevation_head_m`, and temperature/glycol-dependent viscosity via `inlet_temp_c`, `glycol_frac`).
- **3D Secondary Swirl & Takeoff Vena-Contracta Coupling:** Upstream rotational swirl (`inlet_elbow_swirl_num`) interacts nonlinearly with net driving pressure head (`supply_pressure_kpa`, `return_backpressure_kpa`, `pump_speed_ratio`) to distort branch entry velocity profiles (`branch_velocity_distortion_idx`, `tee_core_vorticity_p90_s_inv`) and induce localized takeoff collar suction (`collar_vena_contracta_suction_kpa`).

### B. Topological Network Routing Classes (`manifold_feed_disc in {0, 1, 2}`)
- Represents three generalizable parallel-network hydraulic routing symmetries rather than one fixed manifold drawing:
  - `0` (**Co-Current Z-Routing**): Supply and return headers flow in the same axial direction, equalizing total path length across branches while shifting static-pressure recovery toward distal takeoffs.
  - `1` (**Counter-Current U-Routing**): Supply and return connect from the same end, creating a monotonically decaying differential pressure profile from proximal to distal branches.
  - `2` (**Symmetric Central / Split Routing**): Centrally fed trunk symmetry that partitions axial header velocity and shifts axial pressure and swirl spatial modes (`header_p_mode1_kpa`, `header_p_mode2_kpa`, `header_swirl_mode1_s_inv`).

### C. Conservation & Network Redistribution Principles
- **Network Mass Conservation & Impedance Coupling:** Parallel branch flows conserve total trunk throughput (`total_rack_flow_lpm`), while localized quick-disconnect flow-coefficient restrictions (`uqd_cv_nom`, `uqd_skew_sled1_frac`, `uqd_skew_sled8_frac`) and transient check-valve surge blockage (`hot_unplug_surge_frac`) redistribute flow globally across all parallel branches through the shared header pressure field.
