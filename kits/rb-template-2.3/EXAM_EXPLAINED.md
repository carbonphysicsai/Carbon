# What `f08-ribbed-bracket` `2.3` Upgrades Over `2.2`

1. **`float64` Precision:** Runs the exam in double precision, which resolves the `10^-7..10^-6` root strain-gauge (`G1`) sensitivities that the hub-wrench law checks.
2. **Multi-Axis Actuator Hub Wrench (`x[29..30]`):** Adds `mount_moment_my_nm` (`[-65, 65] N*m`) and `mount_shear_fx_n` (`[-45, 45] N`) via `actuator_hub_wrench_in` (aligned with `Actuator 2.0`'s `m_mount_y_nm` and `f_mount_x_n`) and breaks symmetric neutral-axis strain-gauge cancellation.
3. **`Carbon-JAX v3.2` Anti-Lookup Hardening:** Enforces `<= 1,024 B` 1D `float64` inline constants, `max_nodes <= 800`, `2.5 ms` CPU ceiling, and `±15%` OOB finiteness.
- **Crown Rule (netuid 116):** Passing all 4 technical gates (`koth_admitted == True`) and clearing the `0.05` first-crown floor (`baseline_floor = 0.0`, `minimum_total = 0.05`, challenger `margin = 0.0086`) is required to claim or dethrone the SN116 King.
