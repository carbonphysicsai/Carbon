# `f08-ribbed-bracket` `2.3` — Tensor & Physics Contract

## 1. Dimensions (`ComponentSpec`, `float64`)
- `x_cont` (`29`): indices `[0..6, 8..27, 29, 30]` (`length_mm`, `width_mm`, `thickness_mm`, `rib_height_mm`, `rib_thickness_mm`, `relief_length_mm`, `fillet_radius_mm`, `payload_mass_kg`, `load_angle_deg`, `load_position_in_gap`, `damping_ratio`, `map_share_00..15`, `mount_moment_my_nm`, `mount_shear_fx_n`)
- `x_disc` (`2`): indices `[7, 28]` (`alloy_index in {0, 1, 2}`, `rib_count in {2, 3}`)
- `y_phys` (`24`, `float64`) & `log_sigma` (`24`, `float64`): exact `columns24.json` ordering

## 2. `v3.2` Hardening & Speed Budgets
- `max_nodes = 800`, `float_const_bytes_max = 1024`, `forbid_sub32_float_consts = true`, `0` 2D inline float constants
- `oob_nan_margin = 0.15` (`±15%` out-of-box finite value & gradient check with `oob_positivity_floors`)
- `latency_cpu_ms = 2.5` ms (`CEILING_SECONDS = 0.0025 s`, `SOLVER_SECONDS = 2400 s`)
