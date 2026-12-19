"""Door 12 (`cross-roller-bearing-tilt-contact 1.2`) Carbon-JAX v3.2 scoring & law-check plugin."""

from __future__ import annotations

from typing import Any

import numpy as np

from carbon.jax_exam_v3.contract_v3 import ComponentSpec, ContractV3Refused

INPUT_NAMES: tuple[str, ...] = (
    "pitch_diameter_mm",
    "roller_diameter_mm",
    "roller_length_mm",
    "roller_count_disc",
    "raceway_crown_um",
    "preload_interference_um",
    "flange_thickness_mm",
    "housing_modulus_gpa",
    "radial_load_n",
    "axial_load_n",
    "overturning_moment_nm",
    "load_azimuth_deg",
    "bolt_clamp_preload_kn",
    "speed_rpm",
    "operating_temp_c",
    "shaft_to_housing_delta_t_c",
    "bolt_torque_asymmetry_frac",
    "bulkhead_saddle_waviness_um",
    "steel_grade_disc",
)

OUTPUT_NAMES: tuple[str, ...] = (
    "overturning_tilt_arcmin",
    "cross_axis_wobble_arcmin",
    "bore_radial_ovalization_rms_um",
    "raceway_conical_twist_arcmin",
    "flange_liftoff_gap_p95_um",
    "bolt_fillet_vm_p95_mpa",
    "interbolt_web_max_principal_mpa",
    "raceway_octahedral_shear_mpa",
    "housing_strain_energy_mj",
    "coupled_peak_hertz_tau_mpa",
    "active_loaded_roller_fraction",
    "bore_warp_cos2_um",
    "bore_warp_sin2_um",
    "bore_warp_mode3_amp_um",
    "bore_warp_cos4_um",
    "bore_warp_sin4_um",
)


def extract_record(rec: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    inp = rec["inputs"]
    x = np.asarray(
        [float(inp[k]) for k in INPUT_NAMES] if isinstance(inp, dict) else inp,
        dtype=np.float64,
    )
    out = rec["outputs"]
    y = np.asarray(
        [float(out[k]) for k in OUTPUT_NAMES] if isinstance(out, dict) else out,
        dtype=np.float64,
    )
    return x, y


def _synthetic_64(spec: ComponentSpec, x_seed: np.ndarray | None = None) -> np.ndarray:
    rng = np.random.default_rng(1212)
    n = 64
    x = np.column_stack([rng.uniform(lo, hi, size=n) for lo, hi in spec.bounds]).astype(
        spec.np_dtype
    )
    even_r = np.arange(20, 38, 2, dtype=spec.np_dtype)
    x[:, 3] = even_r[np.arange(n) % len(even_r)]
    x[:, 18] = (np.arange(n) % 3).astype(spec.np_dtype)
    x[:, 2] = np.minimum(x[:, 2], 0.85 * x[:, 1])
    if x_seed is not None and len(x_seed) >= 1:
        k = min(8, len(x_seed))
        x[:k] = np.asarray(x_seed[:k], dtype=spec.np_dtype)
    return x


def check_laws(spec: ComponentSpec, model: Any, x_arr: np.ndarray) -> dict[str, float]:
    base = _synthetic_64(spec, x_arr if len(x_arr) >= 8 else None)
    n = len(base)

    mo_lo, mo_hi = base.copy(), base.copy()
    mo_lo[:, 10] = 30.0
    mo_hi[:, 10] = 300.0

    fl_lo, fl_hi = base.copy(), base.copy()
    fl_lo[:, 6] = 4.0
    fl_hi[:, 6] = 14.0

    wv_lo, wv_hi = base.copy(), base.copy()
    wv_lo[:, 17] = 1.0
    wv_hi[:, 17] = 24.0

    dt_lo, dt_hi = base.copy(), base.copy()
    dt_lo[:, 15] = -8.0
    dt_hi[:, 15] = 40.0

    y_all, _ = model.predict_batched(
        np.concatenate(
            [base, mo_lo, mo_hi, fl_lo, fl_hi, wv_lo, wv_hi, dt_lo, dt_hi], axis=0
        )
    )
    if y_all.shape[1] != len(OUTPUT_NAMES) or not np.all(np.isfinite(y_all)):
        raise ContractV3Refused("v3_nonfinite_output", "bearing12_nonfinite")

    if np.any(y_all[:, [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 13]] <= 0.0) or np.any(
        y_all[:, 10] >= 1.0
    ):
        raise ContractV3Refused("v3_refused", "bearing12_positivity_or_fraction")

    y_ml, y_mh = y_all[n : 2 * n], y_all[2 * n : 3 * n]
    y_fl, y_fh = y_all[3 * n : 4 * n], y_all[4 * n : 5 * n]
    y_wl, y_wh = y_all[5 * n : 6 * n], y_all[6 * n : 7 * n]
    y_dl, y_dh = y_all[7 * n : 8 * n], y_all[8 * n : 9 * n]

    if (
        np.any(y_mh[:, 0] <= y_ml[:, 0])
        or np.any(y_mh[:, 4] <= y_ml[:, 4])
        or np.any(y_mh[:, 5] <= y_ml[:, 5])
        or np.any(y_mh[:, 8] <= y_ml[:, 8])
        or np.any(y_mh[:, 9] <= y_ml[:, 9])
    ):
        raise ContractV3Refused(
            "v3_refused", "bearing12_overturning_moment_monotonicity"
        )

    if np.any(y_fh[:, 0] >= y_fl[:, 0]) or np.any(y_fh[:, 5] >= y_fl[:, 5]):
        raise ContractV3Refused("v3_refused", "bearing12_flange_thickness_stiffness")

    if np.any(y_wh[:, 2] <= y_wl[:, 2]):
        raise ContractV3Refused("v3_refused", "bearing12_saddle_waviness_ovalization")

    # Radial shaft-to-housing thermal expansion increases active loaded roller fraction and peak Hertzian subsurface shear
    if np.any(y_dh[:, 9] <= y_dl[:, 9]) or np.any(y_dh[:, 10] <= y_dl[:, 10]):
        raise ContractV3Refused(
            "v3_refused", "bearing12_radial_thermal_interference_law"
        )

    return {
        "min_moment_tilt_gain_arcmin": float(np.min(y_mh[:, 0] - y_ml[:, 0])),
        "min_flange_vm_drop_mpa": float(np.min(y_fl[:, 5] - y_fh[:, 5])),
        "min_radial_dt_hertz_gain_mpa": float(np.min(y_dh[:, 9] - y_dl[:, 9])),
    }
