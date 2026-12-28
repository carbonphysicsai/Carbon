# Two-Phase Vapor-Chamber Wick Spreader 1.0 (`two-phase-vapor-chamber-wick-spreader@1.0`) — `ComponentSpec` Contract

## 1. Contract & Budgets (`Carbon-JAX v3.2`, `allowlist v8`)
- **Kind:** `component` (`float64`, `max_nodes = 192`, `hw_cycles <= 12,000`, `c2_kink_ratio <= 18.0`, `float_const_bytes_max = 1,024 B`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `latency_cpu_ms = 2.5 ms`, `param_bytes_max = 131,072 B`)
- **Public Dataset:** `160` 3D elliptic Darcy-Forchheimer bi-porous liquid-wick + compressible vapor-core FVM + `CalculiX C3D10` sintered pillar thermo-pressure cases (`train.npz`) + `32` practice cases (`practice.npz`)
- **Entrypoints (`recipe_v3.py`):** `init(key, kit)` and `forward(params, x_cont, x_disc, kit) -> (y_pred, log_sigma)` (`(12,)`, `(12,)`, `x_cont` shape `(18,)`, `x_disc` shape `(0,)`, `kit_tensors = {}`)

## 2. Input Vector (`18` Continuous Physical & Constitutive Channels, `0` Discrete Enums)
| Index | Channel | Kind | Bounds | Unit |
|---:|---|---|---|---|
| `0` | `chamber_span_mm` | `continuous` | `[52.0, 118.0]` | `mm` |
| `1` | `evap_wick_thickness_mm` | `continuous` | `[0.35, 1.45]` | `mm` |
| `2` | `vapor_core_height_mm` | `continuous` | `[1.20, 4.60]` | `mm` |
| `3` | `sinter_particle_dia_um` | `continuous` | `[28.0, 135.0]` | `um` |
| `4` | `support_pillar_pitch_mm` | `continuous` | `[6.5, 20.0]` | `mm` |
| `5` | `total_package_power_w` | `continuous` | `[600.0, 2600.0]` | `W` |
| `6` | `chiplet_hotspot_area_frac` | `continuous` | `[0.06, 0.34]` | `1` |
| `7` | `condenser_coldplate_htc_kw_m2k` | `continuous` | `[10.0, 45.0]` | `kW_per_m2_K` |
| `8` | `noncondensable_gas_ppm` | `continuous` | `[2.0, 95.0]` | `ppm` |
| `9` | `socket_clamp_preload_kn` | `continuous` | `[2.5, 15.0]` | `kN` |
| `10` | `k_solid_w_mk` | `continuous` | `[160.0, 405.0]` | `W_per_m_K` |
| `11` | `cp_j_kgk` | `continuous` | `[340.0, 520.0]` | `J_per_kg_K` |
| `12` | `rho_kg_m3` | `continuous` | `[7800.0, 9200.0]` | `kg_per_m3` |
| `13` | `e_modulus_gpa` | `continuous` | `[105.0, 210.0]` | `GPa` |
| `14` | `alpha_cte_ppm_k` | `continuous` | `[7.2, 18.2]` | `ppm_per_K` |
| `15` | `h_fg_kj_kg` | `continuous` | `[420.0, 2420.0]` | `kJ_per_kg` |
| `16` | `sigma_surf_mn_m` | `continuous` | `[18.0, 72.0]` | `mN_per_m` |
| `17` | `mu_pa_s` | `continuous` | `[0.00018, 0.00065]` | `Pa_s` |

## 3. Output Vector (`12` Physics-Dense 3D Port, Eigen-Time, Spatial POD & Two-Phase Channels)
| Index | Group | Channel | Weight | Unit |
|---:|---|---|---:|---|
| `0` | `Port Coupling` | `spreader_nonlinear_rth_k_per_kw` | `1.0` | `K_per_kW` |
| `1` | `Port Coupling` | `liquid_wick_darcy_dp_kpa` | `1.0` | `kPa` |
| `2` | `Port Coupling` | `capillary_utilization_ratio` | `1.0` | `1` |
| `3` | `Port Coupling` | `active_wetted_wick_fraction` | `1.0` | `1` |
| `4` | `3D Eigen-Tau` | `tau_fast_3d_s` | `1.0` | `s` |
| `5` | `3D Eigen-Tau` | `tau_slow_3d_s` | `1.0` | `s` |
| `6` | `Boltzmann / POD` | `boltzmann_evap_hotspot_delta_t_c` | `1.0` | `degC` |
| `7` | `Boltzmann / POD` | `condenser_pod_nonuniformity_c` | `1.0` | `degC` |
| `8` | `Boltzmann / POD` | `boiling_chf_dryout_margin_ratio` | `1.0` | `1` |
| `9` | `Boltzmann / POD` | `boltzmann_pillar_vonmises_mpa` | `1.0` | `MPa` |
| `10` | `Boltzmann / POD` | `lid_thermal_pressure_bow_um` | `0.35` | `um` |
| `11` | `Safety Margin` | `vapor_chamber_safety_margin` | `1.0` | `1` |

## 4. Typed MoE Ports (`exam_v3.json`)
- `chiplet_heat_source_in` (`effort`: `chiplet_hotspot_area_frac`, `flow`: `total_package_power_w`): `total_package_power_w`, `chiplet_hotspot_area_frac`, `socket_clamp_preload_kn`
- `coldplate_condenser_in` (`effort`: `noncondensable_gas_ppm`, `flow`: `condenser_coldplate_htc_kw_m2k`): `condenser_coldplate_htc_kw_m2k`, `noncondensable_gas_ppm`
- `vapor_wick_port_out` (`effort`: `liquid_wick_darcy_dp_kpa`, `flow`: `spreader_nonlinear_rth_k_per_kw`): `spreader_nonlinear_rth_k_per_kw`, `liquid_wick_darcy_dp_kpa`, `capillary_utilization_ratio`, `active_wetted_wick_fraction`
- `vapor_modal_spatial_out` (`effort`: `boltzmann_evap_hotspot_delta_t_c`, `flow`: `tau_slow_3d_s`): `tau_fast_3d_s`, `tau_slow_3d_s`, `boltzmann_evap_hotspot_delta_t_c`, `condenser_pod_nonuniformity_c`, `lid_thermal_pressure_bow_um`

## 5. Audited Physical Conservation, Density & Smoothness Gates (`vapor_1_0_v3:check_laws`)
1. **Physics-Density, $C^2$ Smoothness & Eigen-Time Ordering:** Graph nodes `<= 192`, total ensemble hardware cycles `<= 12,000`, collinear $C^2$ curvature kink spike ratio `<= 18.0` (avoid non-$C^2$ piecewise kinks such as `maximum`, `minimum`, `abs`, `relu`, or `clip` on continuous features), `0 < tau_fast_3d_s < tau_slow_3d_s` (`y[4] < y[5]`), `0.0 < active_wetted_wick_fraction <= 1.0` (`0 < y[3] <= 1`), and all `12` outputs strictly positive and finite across in-domain and `+-15%` OOB perturbations.
2. **Package Power Capillary & Dryout Law:** Increasing `total_package_power_w` (`x[5]`, `15% -> 85%` of span) strictly increases `liquid_wick_darcy_dp_kpa` (`y[1]`), `capillary_utilization_ratio` (`y[2]`), `boltzmann_evap_hotspot_delta_t_c` (`y[6]`), and `boltzmann_pillar_vonmises_mpa` (`y[9]`), while strictly reducing `active_wetted_wick_fraction` (`y[3]`), `boiling_chf_dryout_margin_ratio` (`y[8]`), and `vapor_chamber_safety_margin` (`y[11]`).
3. **Chiplet Hotspot Concentration Law:** Increasing `chiplet_hotspot_area_frac` (`x[6]`, `15% -> 85%` of span at active power) strictly reduces `spreader_nonlinear_rth_k_per_kw` (`y[0]`), `capillary_utilization_ratio` (`y[2]`), and `boltzmann_evap_hotspot_delta_t_c` (`y[6]`), while strictly increasing `boiling_chf_dryout_margin_ratio` (`y[8]`) and `vapor_chamber_safety_margin` (`y[11]`).
4. **Condenser Cold-Plate HTC Cooling Law:** Increasing `condenser_coldplate_htc_kw_m2k` (`x[7]`, `15% -> 85%` of span at active power) strictly reduces `tau_slow_3d_s` (`y[5]`) and `boltzmann_evap_hotspot_delta_t_c` (`y[6]`), while strictly increasing `vapor_chamber_safety_margin` (`y[11]`).
5. **Support Pillar Span Stress & Bow Law:** Increasing `support_pillar_pitch_mm` (`x[4]`, `15% -> 85%` of span) strictly increases `boltzmann_pillar_vonmises_mpa` (`y[9]`) and `lid_thermal_pressure_bow_um` (`y[10]`).

## 6. Local Verification
```bash
PYTHONDONTWRITEBYTECODE=1 python -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge two-phase-vapor-chamber-wick-spreader --version 1.0 \
  --kit kits/vapor-template-1.0
```
