# `rack-cdu-manifold-uqd-maldistribution` (`v1.0`, `Carbon-JAX v3.2`)

3D AI-rack liquid-cooling manifold header & 8-sled blind-mate UQD maldistribution surrogate exam.

## Quick Local Preflight & Envelope Export

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge rack-cdu-manifold-uqd-maldistribution --version 1.0 --kit kits/manifold-template-1.0

PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/dev/export_submission_envelope_v3.py \
  --challenge rack-cdu-manifold-uqd-maldistribution --version 1.0 --kit kits/manifold-template-1.0 --out-dir kits/manifold-template-1.0
```

## Inputs (`16`)

`header_inlet_id_mm`, `header_taper_ratio`, `branch_id_mm`, `branch_pitch_mm`, `supply_pressure_kpa`, `inlet_temp_c`, `glycol_frac`, `uqd_cv_nom`, `uqd_clog_sled1_frac`, `uqd_clog_sled8_frac`, `sled_power_base_w`, `sled_power_top_skew`, `elevation_head_m`, `return_backpressure_kpa`, `pump_speed_ratio`, `manifold_layout_disc`

## Outputs (`18`)

`sled1_flow_lpm`, `sled2_flow_lpm`, `sled3_flow_lpm`, `sled4_flow_lpm`, `sled5_flow_lpm`, `sled6_flow_lpm`, `sled7_flow_lpm`, `sled8_flow_lpm`, `total_rack_flow_lpm`, `delta_p_rack_kpa`, `pump_hydraulic_power_w`, `npsha_cavitation_margin_kpa`, `worst_sled_starvation_dt_c`, `maldistribution_std_pct`, `header_pod_0_kpa`, `header_pod_1_kpa`, `header_pod_2_kpa`, `header_pod_3_kpa`
