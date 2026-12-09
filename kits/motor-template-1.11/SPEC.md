# `electric-motor-magnetics` `1.11` — Public Challenge Specification (`ComponentSpec`)

- **What Changed from `1.10 -> 1.11`:** Frame topology is fixed at `poles = 8, slots = 24`. All **`20` inputs are continuous (`float64`)**, replacing discrete `poles/slots` at indices `18..19` with:
  - `[0..5]` geometry (`magnet_mm`, `embrace`, `airgap_mm`, `slot_open_deg`, `tooth_mm`, `slot_bottom_mm`), `[6..7]` operating (`current_density_a_mm2 [0, 24]`, `current_angle_deg [-5, 48]`), `[8..9]` material (`br_t`, `mur_m`), `[10..17]` per-pole `magnet_br_scale_1..8`, **`[18] speed_rpm [500, 6000]`**, **`[19] housing_temp_c [25, 85]`**.
- **Outputs (`248` raw `float64` columns + `11` derived `log_sigma` trust channels):**
  - `[0..59] torque_nm` (60-angle waveform over $15^\circ$), `[60..119] phase_flux_A`, `[120..179] phase_flux_B`, `[180..239] phase_flux_C`, `[240] magnet_min_b_t`, `[241] magnet_b5_t`, `[242] iron_and_magnet_loss_w_per_m`, `[243] winding_temp_c`, `[244] magnet_temp_c`, `[245] limit_crossing_j`, `[246] winding_peak_temp_c`, `[247] magnet_peak_temp_c`.
  - `log_sigma` `(11,)` calibrates the 11 derived physical quantities (`mean_torque_nm`, `ripple_pk_pk_nm`, `back_emf_open_circuit`, `ke_ll_loaded`, `magnet_b5_t`, `iron_and_magnet_loss_w_per_m`, `winding_temp_c`, `magnet_temp_c`, `limit_crossing_j`, `winding_peak_temp_c`, `magnet_peak_temp_c`).
- **Budgets:** `params <= 128 KiB`, `kit <= 4 KiB`, warm `forward` CPU latency `<= 15.0 ms`.
- **Audited Off-Bank Physical Laws (`motor_1_11_v3:check_laws`):**
  1. Positive mean torque for `J > 0`, increasing with `current_density_a_mm2` and decreasing under deeper `+current_angle_deg` field weakening.
  2. Zero-current physics: at `J = 0`, mean cogging torque over an electrical period satisfies `|mean(torque)| <= 0.15 N·m`, and all `248` outputs are invariant to `current_angle_deg` (`<= 1e-5`).
  3. Demagnetization quantile ordering: `magnet_b5_t >= magnet_min_b_t`.
  4. Eddy/iron loss & Joule heating monotonicity: `iron_and_magnet_loss_w_per_m >= 0` strictly increases with `speed_rpm` (`4500 vs 1000 RPM`); `winding_temp_c` strictly increases with `J` (`16 vs 2 A/mm²`).
  5. Thermal hierarchy & headroom: mean temperatures `>= housing_temp_c`, peak temperatures `>=` mean temperatures (`cols 246 >= 243`, `247 >= 244`), and `limit_crossing_j >= 0` decreases as `housing_temp_c` rises (`85 vs 25 °C`).
- **Local Verification:**
  ```bash
  PYTHONDONTWRITEBYTECODE=1 python -B -m carbon.jax_exam_v3.cli preflight \
    --spec-dir kits --challenge electric-motor-magnetics --version 1.11 \
    --kit kits/motor-template-1.11
  ```
