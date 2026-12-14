# `cross-roller-bearing-tilt-contact` (`v1.0`, `Carbon-JAX v3.2`)

3D crossed-roller actuator joint bearing 4-bolt scalloped housing flange & sliced Hertzian overturning contact surrogate exam.

## Quick Local Preflight & Envelope Export

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge cross-roller-bearing-tilt-contact --version 1.0 --kit kits/bearing-template-1.0

PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/dev/export_submission_envelope_v3.py \
  --challenge cross-roller-bearing-tilt-contact --version 1.0 --kit kits/bearing-template-1.0 --out-dir kits/bearing-template-1.0
```

## Inputs (`15`)

`pitch_diameter_mm`, `roller_diameter_mm`, `roller_length_mm`, `roller_count_disc`, `raceway_crown_um`, `preload_interference_um`, `flange_thickness_mm`, `housing_modulus_gpa`, `radial_load_n`, `axial_load_n`, `overturning_moment_nm`, `speed_rpm`, `operating_temp_c`, `grease_visc_cst`, `steel_grade_disc`

## Outputs (`14`)

`overturning_tilt_arcmin`, `radial_deflection_um`, `axial_deflection_um`, `peak_hertz_subsurface_tau_mpa`, `edge_truncation_ratio`, `friction_torque_nm`, `log10_l10_fatigue_hours`, `bearing_flange_mass_kg`, `roller_load_pod_0`, `roller_load_pod_1`, `roller_load_pod_2`, `roller_load_pod_3`, `roller_load_pod_4`, `roller_load_pod_5`
