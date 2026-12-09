# Coldplate 1.0 Exam Explained (`Carbon-JAX v3` `StateSpaceSpec`)

## 1. Exact Physics & Hardest Regime Shifts
- **3D spreading lag & edge-diode blindness (`hard`)**: Four 8x8 mm die power rails at `(+-4.5, +-4.5)` mm heat a 20x20x0.775 mm silicon die over TIM on a 35x35 mm copper cold plate. Because the sole perimeter sensor sits at `(8.0, 0.0)` mm, rapid rail switching and left-skewed hotspots create strong transient lag between `t_junction_peak_c` and `t_edge_diode_c`.
- **Warm-water `W35-W42` thermal-runaway knee & OCP pressure limit (`limit`)**: `35-42 C` coolant inlets with `380-520 W` bursts push silicon toward `95 C` where BT3.1 exponential leakage rises steeply alongside `35-48 kPa` microchannel pressure drops.
- **Dual-diagonal rail skew & CDU flow-droop / inlet-surge (`transfer`)**: `PUBLIC_TRAIN` caps dual-diagonal rail power share `(r0+r3)` vs `(r1+r2)` at `<= 0.65`, while `transfer` probes `>= 0.78` skew combined with sharp pump flow-droop and coolant inlet surges.

## 2. How `recipe_v3.py` Passes All 5 Tiers by Construction
1. **Smooth $C^\infty$ discrete topology interpolation**:
   `split_flow_topology` (`theta[7] in {0, 1}`) enters via `w_split = jax.nn.sigmoid((theta[7] - 0.5) * 10.0)` — zero `round`/`floor`/`where` ops so `auditor_v3` `1.01 * theta` sensitivity and Taylor $C^1$ checks pass cleanly.
2. **Unconditionally stable Backward-Euler 5-node thermal RC (`d_z = 16`)**:
   Models 4 quadrant silicon nodes (`z[0..3]`), copper spreader (`z[4]`), edge diode (`z[5]`), and a 10-D dissipative spreading/developing-flow lag state (`z[6:16]`), ensuring zero-power dissipative passivity and `t_junction_peak_c >= t_die_mean_c`.
3. **Shah-London developing microchannel hydraulics**:
   Uses `kit["pg25_poly_coeffs"]` and `kit["stack_nom_props"]` to enforce `delta_p_kpa >= 0`, flow monotonicity, and `split_flow=1 < split_flow=0` pressure-drop ordering.
4. **Disjoint Self-Trust**:
   `params["trust"]` feeds strictly `log_sigma_t`, calibrated via Phase-2 held-out Gaussian NLL.
