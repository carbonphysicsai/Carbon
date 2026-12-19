# Two-Phase Microchannel Boiling Cold-Plate 1.0 (`two-phase-microchannel-boiling-coldplate@1.0`) — `ComponentSpec` Contract

## 1. Contract & Budgets (`Carbon-JAX v3.2`, `allowlist v8`)
- **Kind:** `component` (`float64`, `max_nodes = 800`, `float_const_bytes_max = 1,024 B`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `latency_cpu_ms = 2.5 ms`)
- **Public Dataset:** `216` 2-way coupled 3D continuum anisotropic spreader conduction + parallel-channel two-phase boiling/CHF/Ledinegg cases (`train.npz`) + `32` practice cases (`practice.npz`)
- **Entrypoints (`recipe_v3.py`):** `init(key, kit)` and `forward(params, x_cont, x_disc, kit) -> (y_pred, log_sigma)` (`(16,)`, `(16,)`)

## 2. Input Vector (`18` channels: `17` continuous + `1` discrete spreader class)
| Index | Channel | Kind | Bounds / Domain | Unit |
|---:|---|---|---|---|
| `0` | `total_chiplet_power_w` | `continuous` | `[700.0, 2200.0]` | `W` |
| `1` | `logic_power_fraction` | `continuous` | `[0.52, 0.86]` | `1` |
| `2` | `hotspot_skew_x` | `continuous` | `[0.0, 0.58]` | `1` |
| `3` | `hotspot_skew_y` | `continuous` | `[0.0, 0.52]` | `1` |
| `4` | `mass_flux_kg_m2s` | `continuous` | `[180.0, 680.0]` | `kg_per_m2_s` |
| `5` | `inlet_subcooling_c` | `continuous` | `[3.0, 22.0]` | `degC` |
| `6` | `saturation_pressure_kpa` | `continuous` | `[115.0, 340.0]` | `kPa` |
| `7` | `channel_width_mm` | `continuous` | `[0.24, 0.66]` | `mm` |
| `8` | `channel_aspect_ratio` | `continuous` | `[2.4, 6.6]` | `1` |
| `9` | `fin_wall_mm` | `continuous` | `[0.2, 0.56]` | `mm` |
| `10` | `baseplate_thickness_mm` | `continuous` | `[1.1, 3.8]` | `mm` |
| `11` | `tim_resistance_mm2_kw` | `continuous` | `[4.5, 20.0]` | `K_mm2_per_W` |
| `12` | `inlet_orifice_beta` | `continuous` | `[0.36, 0.9]` | `1` |
| `13` | `header_maldist_skew` | `continuous` | `[0.0, 0.46]` | `1` |
| `14` | `nucleation_roughness_um` | `continuous` | `[0.3, 3.2]` | `um` |
| `15` | `fluid_blend_index` | `continuous` | `[0.0, 0.6]` | `1` |
| `16` | `dissolved_gas_ppm` | `continuous` | `[2.0, 90.0]` | `ppm` |
| `17` | `spreader_class_disc` | `discrete spreader class {0: Cu, 1: Orthotropic VC, 2: Cu-Diamond}` | `[0.0, 2.0]` | `1` |

## 3. Output Vector (`16` 3D Continuum & Two-Phase Channels)
| Index | Channel | Weight | Unit |
|---:|---|---:|---|
| `0` | `junction_peak_temp_c` | `1.0` | `degC` |
| `1` | `junction_mean_temp_c` | `1.0` | `degC` |
| `2` | `qdeim_pin1_ne_temp_c` | `1.0` | `degC` |
| `3` | `qdeim_pin2_nw_temp_c` | `1.0` | `degC` |
| `4` | `qdeim_pin3_sw_temp_c` | `1.0` | `degC` |
| `5` | `qdeim_pin4_se_temp_c` | `1.0` | `degC` |
| `6` | `qdeim_hotspot_delta_c` | `1.0` | `degC` |
| `7` | `two_phase_total_dp_kpa` | `1.0` | `kPa` |
| `8` | `exit_vapor_quality_hot_ch` | `1.0` | `1` |
| `9` | `exit_void_fraction_p90` | `1.0` | `1` |
| `10` | `dryout_area_fraction` | `1.0` | `1` |
| `11` | `chf_safety_margin_ratio` | `1.0` | `1` |
| `12` | `flow_starvation_ratio` | `1.0` | `1` |
| `13` | `ledinegg_instability_index` | `1.0` | `1` |
| `14` | `baseplate_dipole_x_c` | `0.35` | `degC` |
| `15` | `baseplate_quadrupole_c` | `0.35` | `degC` |

## 4. Audited Physical Conservation & Monotonicity Gates (`boiling_1_0_v3:check_laws`)
1. **Physical Ordering & Phase Fractions:** `junction_peak_temp_c > junction_mean_temp_c > 20.0`, all four `qdeim_pin*_temp_c > 20.0`, `qdeim_hotspot_delta_c > 0`, `two_phase_total_dp_kpa > 0`, `chf_safety_margin_ratio > 0`, `ledinegg_instability_index > 0`, `0 < flow_starvation_ratio < 1.08`, and `exit_vapor_quality_hot_ch`, `exit_void_fraction_p90`, `dryout_area_fraction` strictly in `(0, 1)`.
2. **Power Vaporization & CHF Law:** Increasing `total_chiplet_power_w` (`760 -> 2140 W`) strictly increases `junction_peak_temp_c`, `junction_mean_temp_c`, `exit_vapor_quality_hot_ch`, and `dryout_area_fraction`, and strictly decreases `chf_safety_margin_ratio`.
3. **Mass-Flux Cooling & Pumping Law:** Increasing `mass_flux_kg_m2s` (`200 -> 660 kg/(m^2*s)`) strictly increases `two_phase_total_dp_kpa` and `chf_safety_margin_ratio`, and strictly decreases `exit_vapor_quality_hot_ch`.
4. **TIM Thermal Impedance Law:** Increasing `tim_resistance_mm2_kw` (`5.0 -> 19.5 K*mm^2/W`) strictly increases `junction_peak_temp_c`, `junction_mean_temp_c`, and `qdeim_hotspot_delta_c`.
5. **Inlet Orifice Stabilization Law:** Tightening `inlet_orifice_beta` (`0.85 -> 0.40`) strictly increases `two_phase_total_dp_kpa` and strictly damps `ledinegg_instability_index`.

## 5. Transferable Continuum Physics, Two-Phase Instabilities & Virtual-Sensing Structure
- **Coupled 3D Anisotropic Lateral Spreading & Dryout Mitigation:** Multi-kilowatt asymmetric logic + HBM4 heat maps redistribute through isotropic or orthotropic baseplates (`spreader_class_disc`, `baseplate_thickness_mm`) before entering parallel micro-fin channels.
- **Ledinegg Flow Excursion & Equal-Header-dP Maldistribution:** Rapid vapor generation over hot channels amplifies two-phase frictional and momentum-acceleration pressure drop, starving hot channels (`flow_starvation_ratio`) unless stabilized by inlet restrictor orifices (`inlet_orifice_beta`) against supply-header dynamic-head skew (`header_maldist_skew`).
- **Critical Heat Flux (`CHF`) Post-Dryout Transition & 4-Pin Exterior `Q-DEIM` Observability:** Once local heat flux approaches quality- and dissolved-gas-degraded CHF limits (`chf_safety_margin_ratio`), local film conductance transitions smoothly toward post-dryout vapor film (`dryout_area_fraction`), shifting the four exterior mounting-flange virtual-sensor pins (`qdeim_pin1..4_*_temp_c`) and `qdeim_hotspot_delta_c`.

## 6. Local Verification
```bash
PYTHONDONTWRITEBYTECODE=1 python -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge two-phase-microchannel-boiling-coldplate --version 1.0 \
  --kit kits/boiling-template-1.0
```
