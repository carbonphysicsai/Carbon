# Sintered-Ag SiC Die-Attach & Delamination 1.0 (`sintered-ag-sic-die-attach-delamination@1.0`) — `ComponentSpec` Contract

## 1. Contract & Budgets (`Carbon-JAX v3.2`, `allowlist v8`)
- **Kind:** `component` (`float64`, `max_nodes = 192`, `hw_cycles <= 12,000`, `c2_kink_ratio <= 18.0`, `float_const_bytes_max = 1,024 B`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `latency_cpu_ms = 2.5 ms`, `param_bytes_max = 131,072 B`)
- **Public Dataset:** `160` 3D multi-die inductive Kelvin-gate current-sharing + 3D delamination-barrier electrothermal FVM + `CalculiX C3D10` Anand viscoplastic cases (`train.npz`) + `32` practice cases (`practice.npz`)
- **Entrypoints (`recipe_v3.py`):** `init(key, kit)` and `forward(params, x_cont, x_disc, kit) -> (y_pred, log_sigma)` (`(12,)`, `(12,)`, `x_cont` shape `(18,)`, `x_disc` shape `(0,)`, `kit_tensors = {}`)

## 2. Input Vector (`18` Continuous Physical & Constitutive Channels, `0` Discrete Enums)
| Index | Channel | Kind | Bounds | Unit |
|---:|---|---|---|---|
| `0` | `sic_die_edge_mm` | `continuous` | `[5.5, 11.5]` | `mm` |
| `1` | `ag_sinter_thickness_um` | `continuous` | `[18.0, 75.0]` | `um` |
| `2` | `ag_porosity_frac` | `continuous` | `[0.04, 0.24]` | `1` |
| `3` | `ceramic_substrate_thickness_mm` | `continuous` | `[0.28, 0.72]` | `mm` |
| `4` | `kelvin_gate_loop_skew_nh` | `continuous` | `[0.8, 9.5]` | `nH` |
| `5` | `phase_peak_current_a` | `continuous` | `[120.0, 680.0]` | `A` |
| `6` | `switching_freq_khz` | `continuous` | `[18.0, 85.0]` | `kHz` |
| `7` | `coolant_base_temp_c` | `continuous` | `[30.0, 85.0]` | `degC` |
| `8` | `pinfin_htc_kw_m2k` | `continuous` | `[8.0, 34.0]` | `kW_per_m2_K` |
| `9` | `edge_delam_crack_len_mm` | `continuous` | `[0.12, 1.85]` | `mm` |
| `10` | `baseplate_clamp_preload_kn` | `continuous` | `[2.0, 16.0]` | `kN` |
| `11` | `k_sinter_w_mk` | `continuous` | `[140.0, 310.0]` | `W_per_m_K` |
| `12` | `e_sinter_gpa` | `continuous` | `[22.0, 68.0]` | `GPa` |
| `13` | `sigma_anand_mpa` | `continuous` | `[20.0, 68.0]` | `MPa` |
| `14` | `k_substrate_w_mk` | `continuous` | `[28.0, 210.0]` | `W_per_m_K` |
| `15` | `alpha_cte_substrate_ppm_k` | `continuous` | `[2.6, 7.2]` | `ppm_per_K` |
| `16` | `cp_substrate_j_kgk` | `continuous` | `[680.0, 980.0]` | `J_per_kg_K` |
| `17` | `rho_substrate_kg_m3` | `continuous` | `[2900.0, 3950.0]` | `kg_per_m3` |

## 3. Output Vector (`12` Physics-Dense 3D Port, Eigen-Time, Spatial POD & Boltzmann Peak Channels)
| Index | Group | Channel | Weight | Unit |
|---:|---|---|---:|---|
| `0` | `Port Coupling` | `nonlinear_rth_constriction_k_per_kw` | `1.0` | `K_per_kW` |
| `1` | `Port Coupling` | `dynamic_current_sharing_skew_ratio` | `1.0` | `1` |
| `2` | `Port Coupling` | `hottest_die_coupled_loss_w` | `1.0` | `W` |
| `3` | `Port Coupling` | `delam_mixed_mode_err_j_m2` | `1.0` | `J_per_m2` |
| `4` | `3D Eigen-Tau` | `tau_fast_3d_s` | `1.0` | `s` |
| `5` | `3D Eigen-Tau` | `tau_slow_3d_s` | `1.0` | `s` |
| `6` | `Boltzmann / POD` | `boltzmann_die_hotspot_delta_t_c` | `1.0` | `degC` |
| `7` | `Boltzmann / POD` | `boltzmann_sinter_corner_vm_mpa` | `1.0` | `MPa` |
| `8` | `Boltzmann / POD` | `anand_viscoplastic_strain_pct` | `1.0` | `pct` |
| `9` | `Boltzmann / POD` | `pod_spatial_temp_gradient_c` | `1.0` | `degC` |
| `10` | `Boltzmann / POD` | `qdeim_substrate_corner_strain_ue` | `0.35` | `1` |
| `11` | `Safety Margin` | `thermo_mech_delam_safety_margin` | `1.0` | `1` |

## 4. Typed MoE Ports (`exam_v3.json`)
- `inverter_switching_in` (`effort`: `kelvin_gate_loop_skew_nh`, `flow`: `phase_peak_current_a`): `phase_peak_current_a`, `switching_freq_khz`, `kelvin_gate_loop_skew_nh`
- `coldplate_boundary_in` (`effort`: `coolant_base_temp_c`, `flow`: `pinfin_htc_kw_m2k`): `coolant_base_temp_c`, `pinfin_htc_kw_m2k`, `baseplate_clamp_preload_kn`
- `agdie_port_coupling_out` (`effort`: `nonlinear_rth_constriction_k_per_kw`, `flow`: `hottest_die_coupled_loss_w`): `nonlinear_rth_constriction_k_per_kw`, `dynamic_current_sharing_skew_ratio`, `hottest_die_coupled_loss_w`, `delam_mixed_mode_err_j_m2`
- `agdie_modal_spatial_out` (`effort`: `boltzmann_die_hotspot_delta_t_c`, `flow`: `tau_slow_3d_s`): `tau_fast_3d_s`, `tau_slow_3d_s`, `boltzmann_die_hotspot_delta_t_c`, `pod_spatial_temp_gradient_c`, `qdeim_substrate_corner_strain_ue`

## 5. Audited Physical Conservation, Density & Smoothness Gates (`agdie_1_0_v3:check_laws`)
1. **Physics-Density, $C^2$ Smoothness & Eigen-Time Ordering:** Graph nodes `<= 192`, total ensemble hardware cycles `<= 12,000`, collinear $C^2$ curvature kink spike ratio `<= 18.0` (avoid non-$C^2$ piecewise kinks such as `maximum`, `minimum`, `abs`, `relu`, or `clip` on continuous features), `0 < tau_fast_3d_s < tau_slow_3d_s` (`y[4] < y[5]`), `dynamic_current_sharing_skew_ratio > 1.0` (`y[1] > 1.0`), and all `12` outputs strictly positive and finite across in-domain and `+-15%` OOB perturbations.
2. **Phase Peak Current Heating & Fatigue Law:** Increasing `phase_peak_current_a` (`x[5]`, `15% -> 85%` of span) strictly increases `hottest_die_coupled_loss_w` (`y[2]`), `boltzmann_die_hotspot_delta_t_c` (`y[6]`), `boltzmann_sinter_corner_vm_mpa` (`y[7]`), `anand_viscoplastic_strain_pct` (`y[8]`), and `pod_spatial_temp_gradient_c` (`y[9]`), while strictly reducing `thermo_mech_delam_safety_margin` (`y[11]`).
3. **Kelvin Gate-Loop Inductance Skew Law:** Increasing `kelvin_gate_loop_skew_nh` (`x[4]`, `15% -> 85%` of span) strictly increases `dynamic_current_sharing_skew_ratio` (`y[1]`), `hottest_die_coupled_loss_w` (`y[2]`), and `boltzmann_die_hotspot_delta_t_c` (`y[6]`).
4. **Perimeter Delamination Crack Barrier Law:** Increasing `edge_delam_crack_len_mm` (`x[9]`, `15% -> 85%` of span) strictly increases `nonlinear_rth_constriction_k_per_kw` (`y[0]`), `delam_mixed_mode_err_j_m2` (`y[3]`), `boltzmann_die_hotspot_delta_t_c` (`y[6]`), and `boltzmann_sinter_corner_vm_mpa` (`y[7]`), while strictly reducing `thermo_mech_delam_safety_margin` (`y[11]`).
5. **Pin-Fin HTC Cooling Relief Law:** Increasing `pinfin_htc_kw_m2k` (`x[8]`, `15% -> 85%` of span at active current) strictly reduces `nonlinear_rth_constriction_k_per_kw` (`y[0]`), `tau_slow_3d_s` (`y[5]`), `boltzmann_die_hotspot_delta_t_c` (`y[6]`), and `anand_viscoplastic_strain_pct` (`y[8]`), while strictly increasing `thermo_mech_delam_safety_margin` (`y[11]`).

## 6. Local Verification
```bash
PYTHONDONTWRITEBYTECODE=1 python -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge sintered-ag-sic-die-attach-delamination --version 1.0 \
  --kit kits/agdie-template-1.0
```
