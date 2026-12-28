# Thermo-Elastic Wafer Chuck & Laser Optics 1.0 (`thermo-elastic-wafer-chuck-and-laser-optics@1.0`) — `ComponentSpec` Contract

## 1. Contract & Budgets (`Carbon-JAX v3.2`, `allowlist v8`)
- **Kind:** `component` (`float64`, `max_nodes = 192`, `hw_cycles <= 12,000`, `c2_kink_ratio <= 18.0`, `float_const_bytes_max = 1,024 B`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `latency_cpu_ms = 2.5 ms`, `param_bytes_max = 131,072 B`)
- **Public Dataset:** `160` 3D dual-zone spiral microchannel CHT + rarefied Knudsen Helium backside conductance FVM + `CalculiX C3D10` sub-micron optical bow cases (`train.npz`) + `32` practice cases (`practice.npz`)
- **Entrypoints (`recipe_v3.py`):** `init(key, kit)` and `forward(params, x_cont, x_disc, kit) -> (y_pred, log_sigma)` (`(12,)`, `(12,)`, `x_cont` shape `(18,)`, `x_disc` shape `(0,)`, `kit_tensors = {}`)

## 2. Input Vector (`18` Continuous Physical & Constitutive Channels, `0` Discrete Enums)
| Index | Channel | Kind | Bounds | Unit |
|---:|---|---|---|---|
| `0` | `chuck_radius_mm` | `continuous` | `[100.0, 165.0]` | `mm` |
| `1` | `top_dielectric_plate_mm` | `continuous` | `[3.5, 12.5]` | `mm` |
| `2` | `spiral_channel_width_mm` | `continuous` | `[1.2, 4.8]` | `mm` |
| `3` | `spiral_channel_height_mm` | `continuous` | `[1.5, 6.5]` | `mm` |
| `4` | `total_thermal_load_w` | `continuous` | `[250.0, 2800.0]` | `W` |
| `5` | `gaussian_beam_peaking_ratio` | `continuous` | `[1.15, 4.20]` | `1` |
| `6` | `coolant_flow_lpm` | `continuous` | `[2.0, 18.0]` | `L_per_min` |
| `7` | `coolant_inlet_temp_c` | `continuous` | `[15.0, 32.0]` | `degC` |
| `8` | `electrostatic_clamp_voltage_v` | `continuous` | `[400.0, 2600.0]` | `V` |
| `9` | `he_backside_pressure_torr` | `continuous` | `[4.0, 45.0]` | `Torr` |
| `10` | `k_solid_w_mk` | `continuous` | `[35.0, 230.0]` | `W_per_m_K` |
| `11` | `cp_j_kgk` | `continuous` | `[680.0, 1050.0]` | `J_per_kg_K` |
| `12` | `rho_kg_m3` | `continuous` | `[2450.0, 3950.0]` | `kg_per_m3` |
| `13` | `e_modulus_gpa` | `continuous` | `[120.0, 410.0]` | `GPa` |
| `14` | `alpha_cte_ppm_k` | `continuous` | `[1.2, 6.8]` | `ppm_per_K` |
| `15` | `mu_pa_s` | `continuous` | `[0.00045, 0.0032]` | `Pa_s` |
| `16` | `cp_fluid_j_kgk` | `continuous` | `[1020.0, 4200.0]` | `J_per_kg_K` |
| `17` | `k_fluid_w_mk` | `continuous` | `[0.062, 0.64]` | `W_per_m_K` |

## 3. Output Vector (`12` Physics-Dense 3D Port, Eigen-Time, Spatial POD & Optical Wavefront Channels)
| Index | Group | Channel | Weight | Unit |
|---:|---|---|---:|---|
| `0` | `Port Coupling` | `spiral_dean_pressure_drop_kpa` | `1.0` | `kPa` |
| `1` | `Port Coupling` | `hydraulic_pumping_power_w` | `1.0` | `W` |
| `2` | `Port Coupling` | `knudsen_he_gap_conductance_kw_m2k` | `1.0` | `kW_per_m2_K` |
| `3` | `Port Coupling` | `local_dechuck_leak_fraction` | `1.0` | `1` |
| `4` | `3D Eigen-Tau` | `tau_fast_3d_s` | `1.0` | `s` |
| `5` | `3D Eigen-Tau` | `tau_slow_3d_s` | `1.0` | `s` |
| `6` | `Boltzmann / POD` | `boltzmann_wafer_hotspot_delta_t_c` | `1.0` | `degC` |
| `7` | `Boltzmann / POD` | `wafer_radial_pod_contrast_c` | `1.0` | `degC` |
| `8` | `Boltzmann / POD` | `surface_pv_optical_bow_um` | `1.0` | `um` |
| `9` | `Boltzmann / POD` | `optical_rms_wavefront_nm` | `1.0` | `nm` |
| `10` | `Boltzmann / POD` | `boltzmann_rib_vonmises_mpa` | `0.35` | `MPa` |
| `11` | `Safety Margin` | `nanometer_flatness_safety_margin` | `1.0` | `1` |

## 4. Typed MoE Ports (`exam_v3.json`)
- `plasma_optical_flux_in` (`effort`: `electrostatic_clamp_voltage_v`, `flow`: `total_thermal_load_w`): `total_thermal_load_w`, `gaussian_beam_peaking_ratio`, `electrostatic_clamp_voltage_v`, `he_backside_pressure_torr`
- `chiller_coolant_in` (`effort`: `coolant_inlet_temp_c`, `flow`: `coolant_flow_lpm`): `coolant_flow_lpm`, `coolant_inlet_temp_c`
- `chuck_hydraulic_seal_out` (`effort`: `spiral_dean_pressure_drop_kpa`, `flow`: `hydraulic_pumping_power_w`): `spiral_dean_pressure_drop_kpa`, `hydraulic_pumping_power_w`, `knudsen_he_gap_conductance_kw_m2k`, `local_dechuck_leak_fraction`
- `chuck_optical_modal_out` (`effort`: `surface_pv_optical_bow_um`, `flow`: `tau_slow_3d_s`): `tau_fast_3d_s`, `tau_slow_3d_s`, `boltzmann_wafer_hotspot_delta_t_c`, `surface_pv_optical_bow_um`, `optical_rms_wavefront_nm`

## 5. Audited Physical Conservation, Density & Smoothness Gates (`chuck_1_0_v3:check_laws`)
1. **Physics-Density, $C^2$ Smoothness & Eigen-Time Ordering:** Graph nodes `<= 192`, total ensemble hardware cycles `<= 12,000`, collinear $C^2$ curvature kink spike ratio `<= 18.0` (avoid non-$C^2$ piecewise kinks such as `maximum`, `minimum`, `abs`, `relu`, or `clip` on continuous features), `0 < tau_fast_3d_s < tau_slow_3d_s` (`y[4] < y[5]`), `0.0 < local_dechuck_leak_fraction < 1.0` (`0 < y[3] < 1`), and all `12` outputs strictly positive and finite across in-domain and `+-15%` OOB perturbations.
2. **Thermal Load Bow & Wavefront Law:** Increasing `total_thermal_load_w` (`x[4]`, `15% -> 85%` of span) strictly increases `boltzmann_wafer_hotspot_delta_t_c` (`y[6]`), `wafer_radial_pod_contrast_c` (`y[7]`), `surface_pv_optical_bow_um` (`y[8]`), and `optical_rms_wavefront_nm` (`y[9]`), while strictly reducing `nanometer_flatness_safety_margin` (`y[11]`).
3. **Coolant Flow Hydraulic & CHT Law:** Increasing `coolant_flow_lpm` (`x[6]`, `15% -> 85%` of span at active load) strictly increases `spiral_dean_pressure_drop_kpa` (`y[0]`) and `hydraulic_pumping_power_w` (`y[1]`), while strictly reducing `tau_slow_3d_s` (`y[5]`) and `boltzmann_wafer_hotspot_delta_t_c` (`y[6]`).
4. **Backside Helium Knudsen Conductance Law:** Increasing `he_backside_pressure_torr` (`x[9]`, `15% -> 85%` of span at active load) strictly increases `knudsen_he_gap_conductance_kw_m2k` (`y[2]`), while strictly reducing `tau_fast_3d_s` (`y[4]`) and `boltzmann_wafer_hotspot_delta_t_c` (`y[6]`).
5. **Electrostatic Clamp & Dechuck Seal Law:** Increasing `electrostatic_clamp_voltage_v` (`x[8]`, `15% -> 85%` of span) strictly increases `knudsen_he_gap_conductance_kw_m2k` (`y[2]`), while strictly reducing `local_dechuck_leak_fraction` (`y[3]`) and `boltzmann_wafer_hotspot_delta_t_c` (`y[6]`).

## 6. Local Verification
```bash
PYTHONDONTWRITEBYTECODE=1 python -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge thermo-elastic-wafer-chuck-and-laser-optics --version 1.0 \
  --kit kits/chuck-template-1.0
```
