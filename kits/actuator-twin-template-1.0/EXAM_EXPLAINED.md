# Coupled Actuator Next-State Twin 1.0 Exam Explained (`Carbon-JAX v3`)

## 1. Coupled Multi-Physics in `coupled-actuator-nextstate-twin` `1.0`
- **Substepped Truth Physics (`dt_sub = 0.25 ms`, 200 substeps per 50 ms frame):**
  - **EM + Thermal (`Motor 1.11`):** 2D Brauer `(i_d, i_q)` saturation & field-weakening, `RPM^2` magnet eddy heating, Becker-Kaye Taylor-vortex airgap convection, bolted-mount alloy conduction (`k_th`), copper TCR (`+0.00393 /C`), and `-0.11%/C` $B_r(T)$ derating.
  - **QDD + Modal Bracket (`RB 2.2`):** `9:1` QDD gearbox reaction torque (`eta_g = 0.94`) + oblique payload disturbance (`tau_ext_nm`, `load_angle_deg`) + slot/pole ripple resonance crossing bracket `first_mode_hz`, integrated with symplectic Newmark-beta (`gamma=0.5, beta=0.25`) + trapezoidal rotor/thermal balance (`< 1e-4` conservation error).
- **Hidden Stratum Regimes (`432` cases):**
  - `hard` (144): Slot/pole torque-ripple frequency sweeps crossing bracket `first_mode_hz` resonance + thin-web oblique torsion.
  - `limit` (144): High current (`16–24 A/mm²`), hot housing (`65–85 °C`), high-RPM field-weakening right on the `180 °C` winding, `150 °C` magnet demag knee, and alloy `yield_mpa` boundary.
  - `transfer` (144): Strictly held-out partial-demag pole faults (`min_pole_br_scale in [0.75, 0.85]`, vs `[0.95, 1.03]` in `PUBLIC_TRAIN`) + sudden payload impact steps (`|Delta tau_ext| >= 8.0 N·m/step`, vs `<= 3.0 N·m/step` in `PUBLIC_TRAIN`).

## 2. How `recipe_v3.py` Passes All 5 Tiers by Construction
1. **Smooth $C^\infty$ Discrete Coordinates:**
   Uses Gaussian RBF softmax over `alloy_index in {0, 1, 2}` contracting with `kit["alloy_table"]` and continuous `softplus` on `rib_count`, avoiding all `round`/`floor`/`==` ops so `auditor_v3` `1.01 * theta` C1 Taylor probes pass cleanly.
2. **Bit-Exact `j_cmd = 0` `gamma_deg` Invariance:**
   Converts `(j_cmd, gamma_deg)` immediately to Cartesian `(j_q, j_d)` and `j_sq` before any thermal, torque, or residual layer, ensuring `max |y(j=0, gamma=0) - y(j=0, gamma=35)| == 0.0` on `torque_mean_nm` and `t_winding_peak_c`.
3. **Dissipative Passivity & Physical Ordering:**
   Implicit Euler rotor-inertia relaxation, 2-node thermal relaxation above `housing_temp_c`, smooth `4130` steel `< 6061` aluminum compliance scaling, and a compact `14->10->8` residual MLP (`d_z = 16`, `2,432 B <= 128 KiB`, `~0.14 ms/step <= 0.31 ms`).
4. **Disjoint Self-Trust:**
   `params["trust"]` feeds strictly `log_sigma_t` (`8,`), calibrated to `CALIBRATED` `mean_z2 ~ 0.81` for downstream `Carbon-RT` conformal Simplex shielding (`y_hat + k * sigma <= y_limit`).
