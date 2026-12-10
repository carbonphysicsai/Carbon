# Electric Motor Magnetics 1.11 Exam Explained (`Carbon-JAX v3`)

## 1. Key Physics Upgrades in Motor 1.11 (Path B)
- **2D `(i_d, i_q)` Brauer saturation & deep field weakening**: `current_density_a_mm2` widens to `[0, 24] A/mm²` and `current_angle_deg` to `[-5, 48] deg`, exposing cross-saturation and field-weakening torque drop that 1D `tanh(I)` baselines miss.
- **Variable `speed_rpm` `[500, 6000]` & `housing_temp_c` `[25, 85] °C`**:
  - Airgap convection follows **Becker-Kaye** Taylor-vortex Nusselt correlation (`k_air`, `nu_air` from `kit["thermal_consts"]`).
  - High-speed slot harmonics induce **NdFeB magnet eddy loss** (`~ f_slot^2`), driving `iron_and_magnet_loss_w_per_m` and magnet heating.
- **2D Spatial Hotspots & Demag Knee (`245..247`)**: `winding_peak_temp_c`, `magnet_peak_temp_c`, and thermal/demag `limit_crossing_j` (`180 °C` winding peak, `150 °C` magnet peak, `0.25 T` B5 demag knee from `kit["thermal_consts"]`).
- **Per-pole magnet remanence scales (`10..17`)**: `magnet_br_scale_1..8 in [0.75, 1.05]` capture asymmetric demagnetization/remanence regimes in transfer strata.

## 2. How `motor111_v3_starter.py` Passes All 5 Tiers by Construction
1. **Cartesian `(J_q, J_d)` current coordinates**:
   Transforming `(density, angle)` into `j_q = density * cos(rad)`, `j_d = -density * sin(rad)` before any neural layer makes `J=0` **bit-invariant to `current_angle_deg`** (`max_zero_j_angle_delta == 0.0 <= 1e-5`) and guarantees non-zero sensitivity across all 20 continuous inputs (including all 8 `magnet_br_scale_1..8`) when `J > 0`.
2. **Zero-mean harmonic torque ripple (`torque_60`)**:
   Harmonic basis functions over `kit["rotor_angles_rad"]` are mean-centered (`b - mean(b)`), so `mean(torque_60) == mean_tq` identically:
   - `J=0`: `mean_tq == 0.0 <= 0.15 Nm`.
   - `J > 0`: `q_sat = j_q / sqrt(1 + (j_q / i_sat)^2)` strictly increases in `J` and decreases in `angle` (`[0, 48] deg`), multiplied by strictly decreasing field-weakening factor `1 - fw_coeff * sigmoid(...)`.
3. **Physical ordering & thermal monotonicity**:
   - `magnet_b5_t = magnet_min_b_t + softplus(...)` (`b5 >= min_b`).
   - `loss_w` separates RPM-increasing iron/eddy term `fe_coeff * fe_drive` (`4500 > 1000 rpm`).
   - `tw`, `tm` add positive `cu_drive` (`J^2`) onto `t_cool + softplus(...)` (`T >= housing_temp_c`, `J=16 > J=2`), and `tw_pk >= tw`, `tm_pk >= tm`.
   - `j_lim` applies positive slope on `(w_peak_lim - t_cool)` and `(m_peak_lim - t_cool)` from `kit["thermal_consts"]`, guaranteeing `limit_crossing_j(85 °C) <= limit_crossing_j(25 °C)` and `>= 0`.
4. **Disjoint Self-Trust**:
   `params["trust"]` feeds strictly `log_sigma_11` (aligned to `motor111_curve_trust.OUTPUTS`), calibrated via Phase-2 NLL to `mean_z2 ~ 1.01` (`CALIBRATED`).

## 3. Official Admission Gates & Limits
- **`in_range_accuracy`:** `p90(|pred - true| / U) <= 3.0` on every active output (`U` = population std over the `240` public `TRAIN` designs in `facts.json`; `floor_u = 0.03 U`).
- **`speed`:** Warm single-design `forward` median `<= 15.0 ms` on the reference CPU (`jax.value_and_grad` median `<= 50.0 ms`, `jax.jit` compile `<= 15.0 s`).
