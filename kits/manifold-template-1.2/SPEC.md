# Rack CDU Manifold & UQD Maldistribution 1.2 (`rack-cdu-manifold-uqd-maldistribution@1.2`) — `ComponentSpec` Contract

## 1. Contract & Budgets (`Carbon-JAX v3.2`, `allowlist v8`)
- **Kind:** `component` (`float64`, `max_nodes = 800`, `float_const_bytes_max = 1,024 B`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `latency_cpu_ms = 2.5 ms`)
- **Public Dataset:** `216` 3D incompressible Navier-Stokes rack header & 8-branch UQD cases (`train.npz`) + `32` practice cases (`practice.npz`)
- **Entrypoints (`recipe_v3.py`):** `init(key, kit)` and `forward(params, x_cont, x_disc, kit) -> (y_pred, log_sigma)` (`(18,)`, `(18,)`)

## 2. Input Vector (`19` channels: `18` continuous + `1` discrete design class)
| Index | Channel | Kind | Bounds / Domain | Unit |
|---:|---|---|---|---|
| `0` | `header_inlet_id_mm` | `continuous` | `[22.0, 44.0]` | `mm` |
| `1` | `header_taper_ratio` | `continuous` | `[0.56, 1.0]` | `1` |
| `2` | `branch_id_mm` | `continuous` | `[8.0, 15.0]` | `mm` |
| `3` | `branch_pitch_mm` | `continuous` | `[58.0, 125.0]` | `mm` |
| `4` | `supply_pressure_kpa` | `continuous` | `[120.0, 305.0]` | `kPa` |
| `5` | `inlet_temp_c` | `continuous` | `[18.0, 43.0]` | `degC` |
| `6` | `glycol_frac` | `continuous` | `[0.0, 0.45]` | `1` |
| `7` | `uqd_cv_nom` | `continuous` | `[0.58, 1.45]` | `1` |
| `8` | `uqd_skew_sled1_frac` | `continuous` | `[0.0, 0.58]` | `1` |
| `9` | `uqd_skew_sled8_frac` | `continuous` | `[0.0, 0.58]` | `1` |
| `10` | `hot_unplug_surge_frac` | `continuous` | `[0.0, 0.65]` | `1` |
| `11` | `inlet_elbow_swirl_num` | `continuous` | `[0.15, 1.38]` | `1` |
| `12` | `baffle_rib_blockage_frac` | `continuous` | `[0.04, 0.45]` | `1` |
| `13` | `elevation_head_m` | `continuous` | `[1.1, 2.5]` | `m` |
| `14` | `return_backpressure_kpa` | `continuous` | `[22.0, 68.0]` | `kPa` |
| `15` | `pump_speed_ratio` | `continuous` | `[0.72, 1.22]` | `1` |
| `16` | `mid_rack_uqd_fouling_frac` | `continuous` | `[0.0, 0.62]` | `1` |
| `17` | `rack_heat_buoyancy_kw` | `continuous` | `[4.0, 96.0]` | `kW` |
| `18` | `manifold_feed_disc` | `discrete design class {0, 1, 2}` | `[0.0, 2.0]` | `1` |

## 3. Output Vector (`18` 3D Continuum Channels)
| Index | Channel | Weight | Unit |
|---:|---|---:|---|
| `0` | `sled1_flow_lpm` | `1.0` | `L_per_min` |
| `1` | `sled2_flow_lpm` | `1.0` | `L_per_min` |
| `2` | `sled3_flow_lpm` | `1.0` | `L_per_min` |
| `3` | `sled4_flow_lpm` | `1.0` | `L_per_min` |
| `4` | `sled5_flow_lpm` | `1.0` | `L_per_min` |
| `5` | `sled6_flow_lpm` | `1.0` | `L_per_min` |
| `6` | `sled7_flow_lpm` | `1.0` | `L_per_min` |
| `7` | `sled8_flow_lpm` | `1.0` | `L_per_min` |
| `8` | `total_rack_flow_lpm` | `1.0` | `L_per_min` |
| `9` | `header_total_dp_kpa` | `1.0` | `kPa` |
| `10` | `collar_vena_contracta_suction_kpa` | `1.0` | `kPa` |
| `11` | `maldistribution_std_pct` | `1.0` | `percent` |
| `12` | `worst_branch_starvation_ratio` | `1.0` | `1` |
| `13` | `tee_core_vorticity_p90_s_inv` | `1.0` | `per_s` |
| `14` | `branch_velocity_distortion_idx` | `1.0` | `1` |
| `15` | `header_p_mode1_kpa` | `0.3` | `kPa` |
| `16` | `header_p_mode2_kpa` | `0.3` | `kPa` |
| `17` | `header_swirl_mode1_s_inv` | `0.3` | `per_s` |

## 4. Audited Physical Conservation & Monotonicity Gates (`manifold_1_2_v3:check_laws`)
1. **Positivity & 8-Branch Mass Conservation:** Channels `0..14 > 0`, and `|sum(sled1..8_flow_lpm) - total_rack_flow_lpm| / total_rack_flow_lpm <= 0.12`.
2. **Supply Pressure Driving Law:** Increasing `supply_pressure_kpa` (`return_backpressure_kpa + 60 -> +200 kPa`) strictly increases `total_rack_flow_lpm`, `header_total_dp_kpa`, `collar_vena_contracta_suction_kpa`, and `tee_core_vorticity_p90_s_inv`.
3. **End-Sled & Mid-Rack UQD Fouling Starvation Laws:** Increasing `uqd_skew_sled8_frac` (`0.02 -> 0.50`) strictly decreases `sled8_flow_lpm` and strictly increases `worst_branch_starvation_ratio`; increasing `mid_rack_uqd_fouling_frac` (`0.02 -> 0.50`) strictly decreases combined interior flow `sled4_flow_lpm + sled5_flow_lpm` and strictly increases `worst_branch_starvation_ratio`.
4. **Check-Valve Surge Law:** Increasing `hot_unplug_surge_frac` (`0.02 -> 0.60`) strictly decreases `total_rack_flow_lpm`.

## 5. Transferable Continuum Physics, Swirling Branch Hydraulics & Generalization Structure
- **3D Swirling Header Momentum Recovery vs. Vena-Contracta Separation:** Oblique CDU entry swirl (`inlet_elbow_swirl_num`), axial header taper (`header_taper_ratio`), internal constriction baffling (`baffle_rib_blockage_frac`), and discrete header feed topologies (`manifold_feed_disc`) govern static pressure recovery versus T-junction collar separation (`collar_vena_contracta_suction_kpa`, `tee_core_vorticity_p90_s_inv`).
- **Non-Monotonic Multi-Branch Anisotropic Poppet Loss:** Localized blind-mate UQD misalignment and fouling at both rack extremities (`uqd_skew_sled1_frac`, `uqd_skew_sled8_frac`) and interior mid-rack zones (`mid_rack_uqd_fouling_frac`) break smooth spatial flow interpolation across branches, redistributing pressure along the common header.
- **Coupled Thermal Buoyancy & Viscosity Thinning:** Rack heat rejection (`rack_heat_buoyancy_kw`) interacting with coolant composition (`inlet_temp_c`, `glycol_frac`) and vertical column height (`elevation_head_m`) couples temperature-dependent viscous resistance thinning with vertical thermal-siphon buoyancy head.

## 6. Local Verification
```bash
PYTHONDONTWRITEBYTECODE=1 python -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge rack-cdu-manifold-uqd-maldistribution --version 1.2 \
  --kit kits/manifold-template-1.2
```
