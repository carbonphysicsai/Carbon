# Rack CDU Manifold and UQD Maldistribution 1.0 (ComponentSpec v3.2, allowlist v8) — Exam & Scoring Guide (`rack-cdu-manifold-uqd-maldistribution@1.0`)

## 1. Official Blind Evaluation Structure
- **Contract:** `ComponentSpec` (`float64`, Level-4 `allowlist v8`, `Carbon-JAX v3.2`)
- **Anti-Smuggling & Latency Caps:** `float_const_bytes_max = 1,024 B`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `CEILING_SECONDS = 0.0025 s` (`2.5 ms` CPU gate)
- **Three Blind Physical Strata:**
  1. `hard` — challenging interior operating points inside the public training parameter box;
  2. `limit` — physical boundary, resonance, fouling, preload liftoff, or thermal/demagnetization Simplex stress points;
  3. `transfer` — out-of-distribution parameter regimes strictly outside the public training parameter box.

## 2. Mandatory Admission Gates (`koth_admitted`)
Every graded candidate must pass all admission checks before its score can enter the King-of-the-Hill ladder:
1. **Static & Dynamic Smooth-Jaxpr Audit:** $C^1$ differentiable primitives only (`0` piecewise `where`/`clip`/`round`/`abs` kinks, non-zero input sensitivity, `±15%` OOB finiteness, domain physics laws).
2. **`in_range` Fidelity Gate:** `p90` normalized error on interior `in_range` cases `<= 3.0 u`.
3. **Self-Trust Uncertainty Calibration (`self_trust_valid`):** `params["trust"]` must stay strictly disconnected from physics predictions and calibrate `log_sigma` on held-out regimes.

## 3. Zero-Panel Log-Headroom Score & Crown Rules
- Admitted `(stratum, class, output)` cells are scored on `[0.000, 1.000]` by bounded log-headroom improvement over trivial baseline zero-panel anchors (`floor_u = 0.03`).
- **First-Crown Bar (`crown_official_score.json`):** `minimum_total = 0.050` (`baseline_floor = 0.0`). The unedited public starter kit scores below `0.050` by design so a real modeling upgrade is required to claim the first crown.
- **Takeover Margin:** `+0.0086` above the sitting King's official score (`100` tries/day, `0.0125 TAO` fee, `1` waiting submission per hotkey).
