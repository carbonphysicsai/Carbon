# Electric Motor Magnetics 1.12 Exam Overview (`Carbon-JAX v3.1` `ComponentSpec`)

## 1. Physical Domain & Multi-Physics Coupling
- **Nonlinear Electromagnetic Cross-Saturation:** Models an `8`-pole / `24`-slot permanent-magnet machine across `60` rotor angle samples (`kit["rotor_angles_rad"]`), capturing `(I_d, I_q)` magnetic saturation, flux-weakening behavior, and pole-to-pole magnet remanence variations (`magnet_br_scale_1..8`).
- **High-Frequency AC Copper Loss (`k_ac_slot_eddy_ratio`):** Captures frequency- and geometry-dependent AC slot copper loss amplification across rotor speed (`[500, 12000] RPM`), conductor height (`strand_height_mm`), slot opening, and inverter switching frequency (`pwm_freq_khz`).
- **3D End-Region Fringing & Winding Hotspot Coupling:** Captures finite-stack axial torque fringing (`torque_axial_fringing_factor`, `stack_length_mm`) and end-winding peak hotspot temperatures (`t_endwinding_peak_c`, `potting_k_w_mk`), together with demagnetization and thermal limit margins (`limit_crossing_j`).

## 2. How `recipe_v3.py` Satisfies All Physical Laws by Construction
1. **Cartesian `(J_q, J_d)` current coordinates:** Ensures `J = 0` is invariant to `current_angle_deg` while preserving smooth gradients across all `24` continuous inputs when `J > 0`.
2. **Zero-mean harmonic torque ripple (`torque_60`):** Ensures `J = 0` mean cogging torque vanishes (`== 0.0 <= 0.15 N·m`).
3. **Constructive physical monotonicity:** Uses positive smooth parameterizations so `k_ac_slot_eddy_ratio >= 1.0` increases with `speed_rpm` and `strand_height_mm`, `t_endwinding_peak_c >= winding_temp_c` decreases with `potting_k_w_mk`, and `torque_axial_fringing_factor` (`[0.5, 1.0]`) increases with `stack_length_mm`.
4. **Compact Level-4 graph (`<= 1200` nodes):** Vectorized over public `kit["rotor_angles_rad"]`, `kit["machine_dims"]`, and `kit["unit_scales"]` with zero hidden constants.

## 3. Official Admission Gates & Limits
- **`in_range_accuracy`:** `p90(|pred - true| / U) <= 3.0` on every active output (`U` = population std over the `288` public `TRAIN` designs in `facts.json`; `floor_u = 0.03 U`).
- **`speed`:** Warm single-design `forward` median `<= 15.0 ms` on the reference CPU (`jax.value_and_grad` median `<= 50.0 ms`, `jax.jit` compile `<= 15.0 s`).
- **`self_trust`:** Positive finite `sigma` with in-range `median(|err|/sigma) in [0.25, 4.0]` (`p90(sigma/U) <= 15.0`) and OOD `median(|err|/sigma) in [0.15, 12.0]` (`p90(sigma/U) <= 25.0`).
- **Crown Rule:** First crown requires `total_score >= 0.050` with all admission gates passed; dethroning an incumbent King requires beating `floor_to_step(king_total, 0.0086) + 0.0086`.
