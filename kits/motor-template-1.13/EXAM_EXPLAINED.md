# What `electric-motor-magnetics` `1.13` Upgrades Over `1.12`

1. **Explicit 3D Overhang & Epoxy Void Inputs (`x[24..25]`):** Adds `overhang_len_mm` (`[8.0, 26.0] mm`) and `endturn_void_fraction` (`[0.02, 0.28]`), aligned with Door 8 (`qdd-3d-endwinding-and-ac-slot-eddy@1.0`) across `t_endwinding_peak_c`, `limit_crossing_j`, loaded phase flux linkage, and short-stack fringing.
2. **2D `(r, z)` Continuum Potted Overhang Thermal PDE:** Resolves radial-axial heat flow, Maxwell-Garnett void constriction, and air-void percolation choking across the laminated core and potted end-winding bundle.
3. **`Carbon-JAX v3.2` Hardening:** Enforces `<= 1,024 B` 1D `float64` inline constants, `max_nodes <= 900`, `2.5 ms` CPU ceiling, and `±15%` OOB finiteness.
- **Crown Rule (netuid 116):** Passing all 4 technical gates (`koth_admitted == True`) and clearing the `0.05` first-crown floor (`baseline_floor = 0.0`, `minimum_total = 0.05`, challenger `margin = 0.0086`) is required to claim or dethrone the SN116 King.
