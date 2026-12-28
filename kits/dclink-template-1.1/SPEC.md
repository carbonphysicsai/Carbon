# eVTOL DC-Link Film Capacitor Ripple & Thermal 1.1 (`evtol-dclink-film-capacitor-ripple-thermal@1.1`) — `ComponentSpec` Contract

## 1. Contract & Budgets (`Carbon-JAX v3.2`, `allowlist v8`)
- **Kind:** `component` (`float64`, `max_nodes = 192`, `hw_cycles <= 12,000`, `c2_kink_ratio <= 18.0`, `float_const_bytes_max = 1,024 B`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `latency_cpu_ms = 2.5 ms`, `param_bytes_max = 131,072 B`)
- **Public Dataset:** `160` 3D perforated-busbar multi-harmonic complex Helmholtz eddy-crowding + 3D orthotropic nonlinear electrothermal FVM + `CalculiX C3D10` schoopage/potting thermo-mechanical cases (`train.npz`) + `32` practice cases (`practice.npz`)
- **Entrypoints (`recipe_v3.py`):** `init(key, kit)` and `forward(params, x_cont, x_disc, kit) -> (y_pred, log_sigma)` (`(12,)`, `(12,)`, `x_cont` shape `(18,)`, `x_disc` shape `(0,)`, `kit_tensors = {}`)

## 2. Input Vector (`18` Continuous Physical, 3D Geometric & Constitutive Channels, `0` Discrete Enums)
| Index | Channel | Kind | Bounds | Unit |
|---:|---|---|---|---|
| `0` | `bobbin_width_mm` | `continuous` | `[32.0, 96.0]` | `mm` |
| `1` | `bobbin_height_mm` | `continuous` | `[28.0, 82.0]` | `mm` |
| `2` | `film_thickness_um` | `continuous` | `[2.4, 7.2]` | `um` |
| `3` | `parallel_bobbin_span_ratio` | `continuous` | `[1.4, 4.2]` | `1` |
| `4` | `busbar_cu_thickness_mm` | `continuous` | `[0.8, 3.6]` | `mm` |
| `5` | `busbar_dielectric_gap_mm` | `continuous` | `[0.15, 1.40]` | `mm` |
| `6` | `busbar_aperture_pitch_ratio` | `continuous` | `[0.16, 0.52]` | `1` |
| `7` | `dc_bus_voltage_v` | `continuous` | `[550.0, 1150.0]` | `V` |
| `8` | `rms_ripple_current_a` | `continuous` | `[30.0, 260.0]` | `A` |
| `9` | `switching_freq_khz` | `continuous` | `[16.0, 72.0]` | `kHz` |
| `10` | `harmonic_crest_factor` | `continuous` | `[1.25, 2.95]` | `1` |
| `11` | `baseplate_coolant_temp_c` | `continuous` | `[25.0, 80.0]` | `degC` |
| `12` | `potting_conductivity_w_mk` | `continuous` | `[0.42, 3.10]` | `W_per_m_K` |
| `13` | `schoopage_contact_res_mohm` | `continuous` | `[0.12, 1.95]` | `mOhm` |
| `14` | `eps_r_film` | `continuous` | `[2.15, 3.25]` | `1` |
| `15` | `tan_delta_base_e4` | `continuous` | `[1.8, 16.5]` | `1` |
| `16` | `k_film_axial_w_mk` | `continuous` | `[1.90, 4.60]` | `W_per_m_K` |
| `17` | `e_potting_bobbin_gpa` | `continuous` | `[2.20, 6.40]` | `GPa` |

## 3. Output Vector (`12` Physics-Dense 3D Port, Eigen-Time, Boltzmann Peak & Spatial Delamination Channels)
| Index | Group | Channel | Weight | Unit |
|---:|---|---|---:|---|
| `0` | `Port Coupling` | `nonlinear_rth_core_to_sink_k_per_kw` | `1.0` | `K_per_kW` |
| `1` | `Port Coupling` | `busbar_3d_loop_esl_nh` | `1.0` | `nH` |
| `2` | `Port Coupling` | `harmonic_coupled_esr_mohm` | `1.0` | `mOhm` |
| `3` | `Port Coupling` | `current_sharing_skew_ratio` | `1.0` | `1` |
| `4` | `3D Eigen-Tau` | `tau_fast_3d_s` | `1.0` | `s` |
| `5` | `3D Eigen-Tau` | `tau_slow_3d_s` | `1.0` | `s` |
| `6` | `Boltzmann / Ripple` | `boltzmann_core_hotspot_delta_t_c` | `1.0` | `degC` |
| `7` | `Boltzmann / Ripple` | `pwm_peak_ripple_voltage_vpp` | `1.0` | `V` |
| `8` | `3D Stress / Fracture` | `schoopage_tab_vonmises_mpa` | `1.0` | `MPa` |
| `9` | `3D Stress / Fracture` | `potting_delam_mixed_mode_err_j_m2` | `1.0` | `J_per_m2` |
| `10` | `Q-DEIM Virtual Sensor` | `qdeim_bus_tab_hotspot_delta_c` | `0.35` | `degC` |
| `11` | `Safety Margin` | `electrothermal_dielectric_safety_margin` | `1.0` | `1` |

## 4. Typed MoE Ports (`exam_v3.json`)
- `inverter_ripple_in` (`effort`: `dc_bus_voltage_v`, `flow`: `rms_ripple_current_a`): `dc_bus_voltage_v`, `rms_ripple_current_a`, `switching_freq_khz`, `harmonic_crest_factor`
- `coldplate_mount_in` (`effort`: `baseplate_coolant_temp_c`, `flow`: `potting_conductivity_w_mk`): `baseplate_coolant_temp_c`, `potting_conductivity_w_mk`, `e_potting_bobbin_gpa`
- `dclink_impedance_thermal_out` (`effort`: `pwm_peak_ripple_voltage_vpp`, `flow`: `harmonic_coupled_esr_mohm`): `nonlinear_rth_core_to_sink_k_per_kw`, `busbar_3d_loop_esl_nh`, `harmonic_coupled_esr_mohm`, `current_sharing_skew_ratio`, `pwm_peak_ripple_voltage_vpp`
- `dclink_modal_spatial_out` (`effort`: `boltzmann_core_hotspot_delta_t_c`, `flow`: `tau_slow_3d_s`): `tau_fast_3d_s`, `tau_slow_3d_s`, `boltzmann_core_hotspot_delta_t_c`, `potting_delam_mixed_mode_err_j_m2`, `qdeim_bus_tab_hotspot_delta_c`

## 5. Audited Physical Conservation, Density & Smoothness Gates (`dclink_1_1_v3:check_laws`)
1. **Physics-Density, $C^2$ Smoothness & Eigen-Time Ordering:** Graph nodes `<= 192`, total ensemble hardware cycles `<= 12,000`, collinear $C^2$ curvature kink spike ratio `<= 18.0` (avoid non-$C^2$ piecewise kinks such as `maximum`, `minimum`, `abs`, `relu`, or `clip` on continuous features), `0 < tau_fast_3d_s < tau_slow_3d_s` (`y[4] < y[5]`), `current_sharing_skew_ratio > 1.0` (`y[3] > 1.0`), and all `12` outputs strictly positive and finite across in-domain and `+-15%` OOB perturbations.
2. **RMS Ripple Current Electro-Thermo-Mechanical Law:** Increasing `rms_ripple_current_a` (`x[8]`, `15% -> 85%` of span) strictly increases `boltzmann_core_hotspot_delta_t_c` (`y[6]`), `pwm_peak_ripple_voltage_vpp` (`y[7]`), `schoopage_tab_vonmises_mpa` (`y[8]`), `potting_delam_mixed_mode_err_j_m2` (`y[9]`), and `qdeim_bus_tab_hotspot_delta_c` (`y[10]`), while strictly reducing `electrothermal_dielectric_safety_margin` (`y[11]`).
3. **Laminated Busbar Dielectric Gap Inductance Law:** Increasing `busbar_dielectric_gap_mm` (`x[5]`, `15% -> 85%` of span) strictly increases `busbar_3d_loop_esl_nh` (`y[1]`).
4. **Dielectric Constitutive Dissipation Heating Law:** Increasing `tan_delta_base_e4` (`x[15]`, `15% -> 85%` of span at active ripple current) strictly increases `harmonic_coupled_esr_mohm` (`y[2]`) and `boltzmann_core_hotspot_delta_t_c` (`y[6]`), while strictly reducing `electrothermal_dielectric_safety_margin` (`y[11]`).
5. **Potting Thermal Conductivity Cooling Relief Law:** Increasing `potting_conductivity_w_mk` (`x[12]`, `15% -> 85%` of span at active ripple current) strictly reduces `nonlinear_rth_core_to_sink_k_per_kw` (`y[0]`), `tau_fast_3d_s` (`y[4]`), `tau_slow_3d_s` (`y[5]`), and `boltzmann_core_hotspot_delta_t_c` (`y[6]`), while strictly increasing `electrothermal_dielectric_safety_margin` (`y[11]`).

## 6. Local Verification
```bash
PYTHONDONTWRITEBYTECODE=1 python -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge evtol-dclink-film-capacitor-ripple-thermal --version 1.1 \
  --kit kits/dclink-template-1.1
```
