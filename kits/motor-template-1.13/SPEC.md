# `electric-motor-magnetics` `1.13` — Tensor & Physics Contract

## 1. Dimensions (`ComponentSpec`, `float64`)
- `x_cont` (`26`): `[magnet_mm, embrace, airgap_mm, slot_open_deg, tooth_mm, slot_bottom_mm, current_density_a_mm2, current_angle_deg, br_t, mur_m, magnet_br_scale_1..8, speed_rpm, housing_temp_c, stack_length_mm, strand_height_mm, potting_k_w_mk, pwm_freq_khz, overhang_len_mm, endturn_void_fraction]`
- `y_phys` (`251`): `torque_nm_00..59`, `phase_flux_linkage_wb_a_00..59`, `phase_flux_linkage_wb_b_00..59`, `phase_flux_linkage_wb_c_00..59`, plus `11` coupled EM/eddy/thermal/demag scalars
- `log_sigma` (`14`): derived via `carbon.scoring.motor112_curve_trust`

## 2. `v3.2` Hardening & Speed Budgets
- `max_nodes = 900`, `float_const_bytes_max = 1024`, `forbid_sub32_float_consts = true`, `0` 2D inline float constants
- `oob_nan_margin = 0.15` (`±15%` out-of-box finite value & gradient check with `oob_positivity_floors`)
- `latency_cpu_ms = 2.5` ms (`CEILING_SECONDS = 0.0025 s`, `SOLVER_SECONDS = 2700 s`)
