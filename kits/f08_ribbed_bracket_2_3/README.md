# `f08-ribbed-bracket` `2.3` — Public Spec & 3D Continuum Training Bank

- **Live Door:** `https://rb-2-3.carbonphysics.ai`
- **Contract:** `ComponentSpec` (`Carbon-JAX v3.2`, `float64`, `31` inputs -> `24` outputs, `24` trust channels)
- **Discrete Indices:** `[7, 28]` (`alloy_index in {0, 1, 2}`, `rib_count in {2, 3}`)
- **New Multi-Axis Wrench Port (`actuator_hub_wrench_in`):** `29: mount_moment_my_nm [-65, 65] N*m`, `30: mount_shear_fx_n [-45, 45] N` (aligned with `Actuator 2.0`'s hub reaction wrench)
- **Budgets:** `max_nodes = 800`, `float_const_bytes_max = 1024`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `latency_cpu_ms = 2.5`
- **Starter Template:** `kits/rb-template-2.3/`
