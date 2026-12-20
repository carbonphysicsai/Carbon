# 800V SiC Power Inverter & Laminated Busbar 1.0 (`sic-power-inverter-electrothermal-busbar@1.0`) — `ComponentSpec` Contract

## 1. Contract & Budgets (`Carbon-JAX v3.2`, `allowlist v8`)
- **Kind:** `component` (`float64`, `max_nodes = 800`, `float_const_bytes_max = 1,024 B`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `latency_cpu_ms = 2.5 ms`)
- **Public Dataset:** `216` 2-way coupled 3D continuum 6-die SiC MOSFET + Sintered-Ag + Si3N4 AMB + discrete baseplate conduction, 3D PEEC harmonic laminated-busbar stray inductance, Equal-dP pin-fin/bypass cooling, and altitude Paschen PD cases (`train.npz`) + `32` practice cases (`practice.npz`)
- **Entrypoints (`recipe_v3.py`):** `init(key, kit)` and `forward(params, x_cont, x_disc, kit) -> (y_pred, log_sigma)` (`(16,)`, `(16,)`)

## 2. Input Vector (`18` channels: `17` continuous + `1` discrete baseplate class)
| Index | Channel | Kind | Bounds / Domain | Unit |
|---:|---|---|---|---|
| `0` | `dc_bus_voltage_v` | `continuous` | `[550.0, 1050.0]` | `V` |
| `1` | `phase_rms_current_a` | `continuous` | `[160.0, 560.0]` | `A` |
| `2` | `pwm_switching_freq_khz` | `continuous` | `[16.0, 64.0]` | `kHz` |
| `3` | `leg_current_skew` | `continuous` | `[0.0, 0.54]` | `1` |
| `4` | `gate_turnoff_rg_ohm` | `continuous` | `[1.2, 6.8]` | `Ohm` |
| `5` | `busbar_dielectric_gap_mm` | `continuous` | `[0.16, 0.84]` | `mm` |
| `6` | `busbar_width_mm` | `continuous` | `[36.0, 108.0]` | `mm` |
| `7` | `busbar_cu_thick_mm` | `continuous` | `[0.6, 2.6]` | `mm` |
| `8` | `cap_commutation_loop_mm` | `continuous` | `[22.0, 96.0]` | `mm` |
| `9` | `sintered_ag_thick_um` | `continuous` | `[18.0, 86.0]` | `um` |
| `10` | `sintered_ag_void_frac` | `continuous` | `[0.01, 0.28]` | `1` |
| `11` | `si3n4_amb_thick_mm` | `continuous` | `[0.28, 0.82]` | `mm` |
| `12` | `baseplate_thick_mm` | `continuous` | `[2.0, 5.6]` | `mm` |
| `13` | `pinfin_pitch_ratio` | `continuous` | `[1.6, 3.6]` | `1` |
| `14` | `pinfin_tip_clearance_mm` | `continuous` | `[0.05, 0.85]` | `mm` |
| `15` | `coolant_flow_lpm` | `continuous` | `[3.0, 16.0]` | `L_per_min` |
| `16` | `ambient_pressure_kpa` | `continuous` | `[28.0, 102.0]` | `kPa` |
| `17` | `baseplate_class_disc` | `discrete baseplate class {0: Cu, 1: Orthotropic PG-Cu, 2: AlSiC}` | `[0.0, 2.0]` | `1` |

## 3. Output Vector (`16` 3D Electro-Thermal, PEEC Busbar & Thermo-Mechanical Channels)
| Index | Channel | Weight | Unit |
|---:|---|---:|---|
| `0` | `junction_peak_temp_c` | `1.0` | `degC` |
| `1` | `junction_mean_temp_c` | `1.0` | `degC` |
| `2` | `qdeim_pin1_ne_temp_c` | `1.0` | `degC` |
| `3` | `qdeim_pin2_nw_temp_c` | `1.0` | `degC` |
| `4` | `qdeim_pin3_sw_temp_c` | `1.0` | `degC` |
| `5` | `qdeim_pin4_se_temp_c` | `1.0` | `degC` |
| `6` | `qdeim_hotspot_delta_c` | `1.0` | `degC` |
| `7` | `coldplate_total_dp_kpa` | `1.0` | `kPa` |
| `8` | `busbar_stray_inductance_nh` | `1.0` | `nH` |
| `9` | `turnoff_overshoot_v` | `1.0` | `V` |
| `10` | `inverter_total_loss_w` | `1.0` | `W` |
| `11` | `sintered_ag_peel_vonmises_mpa` | `1.0` | `MPa` |
| `12` | `pd_safety_margin_ratio` | `1.0` | `1` |
| `13` | `electrothermal_runaway_index` | `1.0` | `1` |
| `14` | `baseplate_dipole_x_c` | `0.35` | `degC` |
| `15` | `baseplate_quadrupole_c` | `0.35` | `degC` |

## 4. Audited Physical Conservation & Monotonicity Gates (`sic_1_0_v3:check_laws`)
1. **Physical Ordering & Positivity:** `junction_peak_temp_c > junction_mean_temp_c > 24.0`, all four `qdeim_pin*_temp_c > 24.0`, `qdeim_hotspot_delta_c > 0`, `coldplate_total_dp_kpa > 0`, `busbar_stray_inductance_nh > 0`, `turnoff_overshoot_v > 0`, `inverter_total_loss_w > 0`, `sintered_ag_peel_vonmises_mpa > 0`, `pd_safety_margin_ratio > 0`, and `0 < electrothermal_runaway_index < 1`.
2. **Phase-Current Electro-Thermal & Overshoot Law:** Increasing `phase_rms_current_a` (`180 -> 520 A`) strictly increases `junction_peak_temp_c`, `junction_mean_temp_c`, `turnoff_overshoot_v`, `inverter_total_loss_w`, and `electrothermal_runaway_index`.
3. **Coolant Flow Cooling & Hydraulic Law:** Increasing `coolant_flow_lpm` (`4.0 -> 15.0 L/min`) strictly increases `coldplate_total_dp_kpa` and strictly decreases `junction_peak_temp_c`, `junction_mean_temp_c`, and `electrothermal_runaway_index`.
4. **Commutation Loop Inductance & PD Law:** Increasing `cap_commutation_loop_mm` (`28.0 -> 90.0 mm`) strictly increases `busbar_stray_inductance_nh` and `turnoff_overshoot_v`, and strictly decreases `pd_safety_margin_ratio`.
5. **Sintered-Ag Void Impedance & Peel-Stress Law:** Increasing `sintered_ag_void_frac` (`0.02 -> 0.25`) strictly increases `junction_peak_temp_c`, `qdeim_hotspot_delta_c`, and `sintered_ag_peel_vonmises_mpa`.

## 5. Transferable Multi-Physics Couplings & Virtual-Sensing Structure
- **Positive-Feedback SiC Self-Heating & Pin-Fin Bypass Starvation:** High junction temperatures amplify SiC on-state resistance and switching losses while pin-fin tip clearance (`pinfin_tip_clearance_mm`) shunts coolant past the core, driving nonlinear `electrothermal_runaway_index` escalation on skewed phase legs (`leg_current_skew`).
- **3D PEEC Busbar Skin/Proximity Crowding vs. High-Altitude Paschen Breakdown:** Compressing `busbar_dielectric_gap_mm` and `gate_turnoff_rg_ohm` lowers stray commutation inductance or switching loss, but intensifies edge electric fields and $dI/dt$ voltage overshoot against reduced high-altitude ambient pressure (`ambient_pressure_kpa`).
- **CTE-Mismatch Sintered-Ag Corner Stress & 4-Pin Exterior `Q-DEIM` Observability:** Baseplate material selection (`baseplate_class_disc`) trades lateral thermal spreading and eddy image-current shielding against die-attach CTE peel/shear stress (`sintered_ag_peel_vonmises_mpa`) and shifts the four exterior flange virtual-sensor temperatures (`qdeim_pin1..4_*_temp_c`).

## 6. Local Verification
```bash
PYTHONDONTWRITEBYTECODE=1 python -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge sic-power-inverter-electrothermal-busbar --version 1.0 \
  --kit kits/sic-inverter-template-1.0
```
