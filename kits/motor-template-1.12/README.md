# Electric Motor Magnetics 1.12 Starter Kit (`Carbon-JAX v3.1`)

Native **Carbon-JAX v3.1** starter kit for **`electric-motor-magnetics` `1.12`**:
- Entrypoint: `kits/motor-template-1.12/recipe_v3.py`
- Config: `kits/motor-template-1.12/recipe_v3.json`
- Descriptor: `kits/motor_1_12/exam_v3.json`

## 1. Unbatched Interface (`float64`)

```python
init(key, kit) -> {"physics": ..., "trust": ...}
forward(params, x_cont, x_disc, kit) -> (y_phys_251, log_sigma_14)
```

- `x_cont`: `(24,)` continuous `float64`, `x_disc`: `(0,)`.
- `kit` (`576 B <= 4,096 B`):
  - `kit["rotor_angles_rad"]`: `(60,)` `float64`
  - `kit["machine_dims"]`: `(7,)` `float64` (`[poles=8, slots=24, r_ro=25.6, tip_h=0.6, wedge_h=0.34, stack_ref=35.0, turns=104.0]`)
  - `kit["unit_scales"]`: `(5,)` `float64` (`[mm_to_m, deg_to_rad, rpm_to_rads, mu0, t_ref_c]`)
- `y_phys_251`: `(251,)` `float64` (`torque_nm[60]`, `phase_flux_A/B/C[180]`, `magnet_min_b_t`, `magnet_b5_t`, `iron_and_magnet_loss_w_per_m`, `winding_temp_c`, `magnet_temp_c`, `limit_crossing_j`, `winding_peak_temp_c`, `magnet_peak_temp_c`, `k_ac_slot_eddy_ratio`, `t_endwinding_peak_c`, `torque_axial_fringing_factor`).
- `log_sigma_14`: `(14,)` `float64` aligned with `carbon.scoring.motor112_curve_trust.OUTPUTS`.

## 2. Quick Verification

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge electric-motor-magnetics --version 1.12 \
  --kit kits/motor-template-1.12 --json

PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli build-and-verify-kit \
  --spec-dir kits --challenge electric-motor-magnetics --version 1.12 \
  --kit kits/motor-template-1.12 --out-dir /tmp/motor112_v3_out
```

> **Dataset Note (`dev-fixture.npz` vs `train.npz`):** Always pass `--spec-dir kits` when running `carbon.jax_exam_v3.cli preflight` or `build-and-verify-kit` so your model trains and calibrates on the full official public solver dataset (`kits/<exam_dir>/train.npz`), matching the validator build lane. The small `dev-fixture.npz` inside the template folder is only a lightweight unit-test smoke fixture.
