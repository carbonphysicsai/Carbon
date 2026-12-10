# RB 2.2 Exam Explained (`Carbon-JAX v3`)

## 1. Exact Physics & Hardest Regime Shifts vs RB 2.0/2.1
- **Thin-web & 3-rib plate/shell dynamics**: `thickness_mm` reaches `2.0 mm`, `width_mm` spans `[40, 110] mm`, and `rib_count in {2, 3}` introduces coupled plate-saddle and rib-flapping modes that 1D Euler-Bernoulli beam formulas miss.
- **Root relief slot & overlapping fillets**: `relief_length_mm in [0.0, 60.0]` cuts a rounded `20 mm` slot across the root (`N1/N2` notched-rib interactions when `relief_length_mm` intersects ribs/fillets). Exact CAD boolean mass `cad_mass_kg` (`f08_22_mass.py`) handles overlapping fillets without double-counting.
- **Asymmetric Vlasov warping + virtual strain gauges (`22`, `23`)**: `gauge1_root_plate_exx_per_n` at `(0.25*L, 0, 0)` and `gauge2_rib_top_exx_per_n` at `(0.25*L, +W/4, t+hr)` in raw strain per Newton (`dimensionless_per_newton`) capture bending + torsional warping sensitivity under off-center `load_position_in_gap`.

## 2. How `rb22_v3_starter.py` Passes All 5 Tiers by Construction
1. **Material lookup via `kit["alloy_table"]` (`(3, 4)` float32)**:
   Indexes `[E_mpa, nu, rho_kg_m3, yield_mpa]` with integer `x_disc[0]` (zero inline material tables). Keeps displacement gain variation bounded so `alloy_stiffness` (`y_steel[1] < y_al[1]`) always holds.
2. **Smooth $C^\infty$ primitives everywhere**:
   Uses `jax.nn.softplus`, `silu`, `tanh`, `sigmoid`, and `jnp.sqrt(cos_t**2 + 1e-6)` (never `jnp.abs`, `jnp.clip`, `jnp.maximum`, or `jnp.where`) so directional Taylor $C^1$ (`jax.jvp` vs central FD) passes cleanly and `L-BFGS` polish converges tightly.
3. **Exact structural laws (`L1`, `L2`, `L3`, `G1..G5`, damping monotonicity)**:
   - **L1**: Outputs `[1, 20, 21, 22, 23]` are exact linear dot products with `map_share = x_cont[11:27]` whose weights depend only on map-free geometry.
   - **L2**: Stress/dynamic norms use `sqrt(a^2 + b^2 + eps)` over linear map projections, satisfying the convex triangle inequality.
   - **L3**: Modal frequencies `[4, 7..16]` and base excitation `[5, 6]` never touch `map_share`.
   - **Damping monotonicity**: Damping `zeta = x_cont[10]` enters strictly via `daf = 1 / (2*zeta + 0.01)` so `y(zeta=0.020) < y(zeta=0.005)` on `[0, 3]` holds unconditionally.
4. **Disjoint Self-Trust**:
   `params["trust"]` feeds strictly `log_sigma_24`, initialized near native output log-scales (`[-12, +4]`) so 128-step Phase-2 calibration achieves `mean_z2 ~ 0.95` (`CALIBRATED`).

## 3. Official Admission Gates & Limits
- **`in_range_accuracy`:** `p90(|pred - true| / U) <= 3.0` on every active output (`U` = population std over the `240` public `TRAIN` designs in `facts.json`; `floor_u = 0.03 U`).
- **`speed`:** Warm single-design `forward` median `<= 15.0 ms` on the reference CPU (`jax.value_and_grad` median `<= 50.0 ms`, `jax.jit` compile `<= 15.0 s`).
- **`self_trust`:** Positive finite `sigma` with in-range `median(|err|/sigma) in [0.25, 4.0]` (`p90(sigma/U) <= 15.0`) and OOD `median(|err|/sigma) in [0.15, 12.0]` (`p90(sigma/U) <= 25.0`).
