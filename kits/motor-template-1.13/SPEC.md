# `electric-motor-magnetics` `1.13` — Tensor & Physics Contract

## 1. Dimensions (`ComponentSpec`, `float64`)
- `x_cont` (`26`): `[magnet_mm, embrace, airgap_mm, slot_open_deg, tooth_mm, slot_bottom_mm, current_density_a_mm2, current_angle_deg, br_t, mur_m, magnet_br_scale_1..8, speed_rpm, housing_temp_c, stack_length_mm, strand_height_mm, potting_k_w_mk, pwm_freq_khz, overhang_len_mm, endturn_void_fraction]`
- `y_phys` (`251`): `torque_nm_00..59`, `phase_flux_linkage_wb_a_00..59`, `phase_flux_linkage_wb_b_00..59`, `phase_flux_linkage_wb_c_00..59`, plus `11` coupled EM/eddy/thermal/demag scalars
- `log_sigma` (`14`): derived via `carbon.scoring.motor112_curve_trust`

## 2. `v3.2` Hardening & Speed Budgets
- `max_nodes = 900`, `float_const_bytes_max = 1024`, `forbid_sub32_float_consts = true`, `0` 2D inline float constants
- `oob_nan_margin = 0.15` (`±15%` out-of-box finite value & gradient check with `oob_positivity_floors`)
- `latency_cpu_ms = 2.5` ms (`CEILING_SECONDS = 0.0025 s`, `SOLVER_SECONDS = 2700 s`)

## 2b. Parameter Bounds & Output Channels (from `exam_v3.json` & `facts.json`)
| Index | Channel | Unit | Kind | Bounds |
|---:|---|---|---|---|
| `0` | `magnet_mm` | `millimetre` | `continuous` | `[1.5, 4.0]` |
| `1` | `embrace` | `dimensionless` | `continuous` | `[0.55, 0.95]` |
| `2` | `airgap_mm` | `millimetre` | `continuous` | `[0.3, 1.0]` |
| `3` | `slot_open_deg` | `degree` | `continuous` | `[1.0, 6.0]` |
| `4` | `tooth_mm` | `millimetre` | `continuous` | `[2.5, 5.0]` |
| `5` | `slot_bottom_mm` | `millimetre` | `continuous` | `[34.0, 42.0]` |
| `6` | `current_density_a_mm2` | `ampere_per_square_millimetre` | `continuous` | `[0.0, 24.0]` |
| `7` | `current_angle_deg` | `degree` | `continuous` | `[-5.0, 48.0]` |
| `8` | `br_t` | `tesla` | `continuous` | `[1.05, 1.4]` |
| `9` | `mur_m` | `dimensionless` | `continuous` | `[1.0, 1.1]` |
| `10` | `magnet_br_scale_1` | `dimensionless` | `continuous` | `[0.75, 1.05]` |
| `11` | `magnet_br_scale_2` | `dimensionless` | `continuous` | `[0.75, 1.05]` |
| `12` | `magnet_br_scale_3` | `dimensionless` | `continuous` | `[0.75, 1.05]` |
| `13` | `magnet_br_scale_4` | `dimensionless` | `continuous` | `[0.75, 1.05]` |
| `14` | `magnet_br_scale_5` | `dimensionless` | `continuous` | `[0.75, 1.05]` |
| `15` | `magnet_br_scale_6` | `dimensionless` | `continuous` | `[0.75, 1.05]` |
| `16` | `magnet_br_scale_7` | `dimensionless` | `continuous` | `[0.75, 1.05]` |
| `17` | `magnet_br_scale_8` | `dimensionless` | `continuous` | `[0.75, 1.05]` |
| `18` | `speed_rpm` | `revolution_per_minute` | `continuous` | `[500.0, 12000.0]` |
| `19` | `housing_temp_c` | `degree_celsius` | `continuous` | `[25.0, 85.0]` |
| `20` | `stack_length_mm` | `millimetre` | `continuous` | `[15.0, 60.0]` |
| `21` | `strand_height_mm` | `millimetre` | `continuous` | `[0.6, 2.4]` |
| `22` | `potting_k_w_mk` | `watt_per_metre_kelvin` | `continuous` | `[0.08, 2.6]` |
| `23` | `pwm_freq_khz` | `kilohertz` | `continuous` | `[8.0, 32.0]` |
| `24` | `overhang_len_mm` | `millimetre` | `continuous` | `[8.0, 26.0]` |
| `25` | `endturn_void_fraction` | `dimensionless` | `continuous` | `[0.02, 0.28]` |

- **Scalar Coupled Output Tail (`y_phys[240..250]`):** `240: magnet_min_b_t`, `241: magnet_b5_t`, `242: iron_and_magnet_loss_w_per_m`, `243: winding_temp_c`, `244: magnet_temp_c`, `245: limit_crossing_j`, `246: winding_peak_temp_c`, `247: magnet_peak_temp_c`, `248: k_ac_slot_eddy_ratio`, `249: t_endwinding_peak_c`, `250: torque_axial_fringing_factor`

- **Read-Only Reference Tensors (`kit_tensors`, `0 B` against `float_const_bytes_max`):** `kit['rotor_angles_rad']`, `kit['machine_dims']`, `kit['unit_scales']`

## 3. Transferable Electromagnetic-Thermal Continuum Physics & Invariants

### A. Scale-Invariant Magnetic Reluctance, Saturation & Harmonic Structure
- **Nonlinear Airgap Permeance & Ferromagnetic Saturation:** Angular electromagnetic torque (`torque_nm_00..59`) and three-phase flux-linkage waveforms (`phase_flux_linkage_wb_{a,b,c}_00..59` across `kit["rotor_angles_rad"]`, normalized against `kit["machine_dims"]`) are governed by dimensionless magnet-to-airgap permeance (`magnet_mm`, `airgap_mm`, `mur_m`), pole-arc coverage (`embrace`), stator slot-opening permeance modulation (`slot_open_deg`, `tooth_mm`, `slot_bottom_mm`), nonlinear core B-H saturation under current-vector phase advance (`current_density_a_mm2`, `current_angle_deg`), and pole-to-pole remanence asymmetry (`br_t`, `magnet_br_scale_1..8`).
- **Electromechanical Energy & Induction Consistency:** Angular phase flux-linkage waveforms, rotational back-EMF, and electromagnetic torque production are physically coupled through Faraday induction and magnetic co-energy conservation across rotor electrical angle.

### B. High-Frequency Eddy Dissipation & 3D Overhang Thermal Coupling
- **AC Conductor & Core Loss Coupling:** Rotational fundamental frequency and inverter switching harmonics (`speed_rpm`, `pwm_freq_khz`, `strand_height_mm`) drive frequency-dependent skin/proximity copper losses and iron/magnet losses, feeding directly into 3D axial heat conduction between the cooled stator stack (`stack_length_mm`, `housing_temp_c`) and the encapsulated end-winding overhang (`overhang_len_mm`, `potting_k_w_mk`, `endturn_void_fraction`).
- **Physical Monotonicity & Demagnetization Invariants:** Solutions preserve positive motoring-quadrant torque, saturating monotonicity with current loading, field-weakening phase consistency, irreversible thermal-armature demagnetization ordering (`magnet_min_b_t`, `magnet_b5_t`, `limit_crossing_j`), and monotonic end-winding hotspot elevation with overhang length and encapsulant voiding.
