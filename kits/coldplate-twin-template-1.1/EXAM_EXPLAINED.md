# Cold-Plate 1.1 Exam Overview (`Carbon-JAX v3.1` `StateSpaceSpec`)

## 1. Physical Domain & Modeling Objectives
- **Sparse Perimeter Sensing:** Surface temperature telemetry at `t = 0` (`obs_0`) is measured at the perimeter diode `(16.0, 0.0) mm` on the `35×35 mm` copper baseplate rather than directly on the four `8×8 mm` silicon power rails. Models must infer internal thermal and hydraulic states causally over the `50`-step (`5.0 s`) horizon under time-varying rail powers, coolant flow rates, and inlet temperatures.
- **Coupled Thermal-Hydraulic & Mechanical Effects:** The exam evaluates transient heat spreading, coolant advection and header/channel flow distribution (`split_flow_topology`, `header_area_ratio`, `fouling_skew`), clamping-dependent thermal interface behavior (`tim_thickness_mm`, `bolt_preload_n`, `base_thickness_mm`), and temperature-dependent die leakage power across unseen operating regimes.
- **Smooth Differentiable Surrogates:** Candidate recipes must be smooth ($C^1$/$C^\infty$) across continuous design and drive inputs so predictions and sensitivities remain well-behaved across the operating envelope.

## 2. Starter Kit Baseline (`recipe_v3.py`, `d_z = 6 <= 24`)
`recipe_v3.py` provides a minimal lumped RC + 4-D latent residual baseline using only public `kit` tensors (`unit_scales` and `sensor_and_rail_xy_mm`). It satisfies all 7 off-bank physical laws, self-trust calibration gates, and the `<= 1000` Jaxpr node budget out of the box, serving as a clean starting point for higher-fidelity multi-physics state-space twins.

## 3. Official Admission Gates & Limits
- **`in_range_accuracy`:** `p90(|pred - true| / U) <= 3.0` on every active output (`U` = population std over the `288` public `TRAIN` trajectories in `facts.json`; `floor_u = 0.03 U`).
- **`speed`:** Warm single-case step median `<= 3.1 ms` on the reference CPU (`jax.value_and_grad` median `<= 50.0 ms`, `jax.jit` compile `<= 15.0 s`).
- **`self_trust`:** Positive finite `sigma` with in-range `median(|err|/sigma) in [0.25, 4.0]` (`p90(sigma/U) <= 15.0`) and OOD `median(|err|/sigma) in [0.15, 12.0]` (`p90(sigma/U) <= 25.0`).
- **Crown Rule:** First crown requires `total_score >= 0.050` with all admission gates passed; dethroning an incumbent King requires beating `floor_to_step(king_total, 0.0086) + 0.0086`.
