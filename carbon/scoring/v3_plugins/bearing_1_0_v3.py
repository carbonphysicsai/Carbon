"""Wave 3C-2 Door 12 (`cross-roller-bearing-tilt-contact 1.0`) Carbon-JAX v3 plugin."""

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
    "speed_rpm",
    "operating_temp_c",
    "grease_visc_cst",
    "steel_grade_disc",
)

OUTPUT_NAMES: tuple[str, ...] = (
    "overturning_tilt_arcmin",
    "radial_deflection_um",
    "axial_deflection_um",
    "peak_hertz_subsurface_tau_mpa",
    "edge_truncation_ratio",
    "friction_torque_nm",
    "log10_l10_fatigue_hours",
    "bearing_flange_mass_kg",
    "roller_load_pod_0",
    "roller_load_pod_1",
    "roller_load_pod_2",
    "roller_load_pod_3",
    "roller_load_pod_4",
    "roller_load_pod_5",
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
    rng = np.random.default_rng(1201)
    n = 64
    x = np.column_stack([rng.uniform(lo, hi, size=n) for lo, hi in spec.bounds]).astype(
        spec.np_dtype
    )
    for d in spec.disc_indices:
        lo, hi = spec.bounds[d]
        choices = np.arange(round(lo), round(hi) + 1, dtype=spec.np_dtype)
        x[:, d] = choices[np.arange(n) % len(choices)]
    x[:, 2] = np.minimum(x[:, 2], 0.96 * x[:, 1])
    if x_seed is not None and len(x_seed) >= 1:
        k = min(8, len(x_seed))
        x[:k] = np.asarray(x_seed[:k], dtype=spec.np_dtype)
    return x


def check_laws(spec: ComponentSpec, model: Any, x_arr: np.ndarray) -> dict[str, float]:
    base = _synthetic_64(spec, x_arr if len(x_arr) >= 8 else None)
    n = len(base)

    mo_lo, mo_hi = base.copy(), base.copy()
    mo_lo[:, 10] = 25.0
    mo_hi[:, 10] = 260.0

    pr_lo, pr_hi = base.copy(), base.copy()
    pr_lo[:, 5] = 1.5
    pr_hi[:, 5] = 16.0

    fl_lo, fl_hi = base.copy(), base.copy()
    fl_lo[:, 6] = 4.2
    fl_hi[:, 6] = 13.5

    y_all, _ = model.predict_batched(
        np.concatenate([base, mo_lo, mo_hi, pr_lo, pr_hi, fl_lo, fl_hi], axis=0)
    )
    if y_all.shape[1] != len(OUTPUT_NAMES) or not np.all(np.isfinite(y_all)):
        raise ContractV3Refused("v3_nonfinite_output", "bearing_nonfinite")

    if np.any(y_all[:, [0, 1, 2, 3, 5, 7]] <= 0.0):
        raise ContractV3Refused("v3_refused", "bearing_positivity")

    y_ml, y_mh = y_all[n : 2 * n], y_all[2 * n : 3 * n]
    y_pl, y_ph = y_all[3 * n : 4 * n], y_all[4 * n : 5 * n]
    y_fl, y_fh = y_all[5 * n : 6 * n], y_all[6 * n : 7 * n]

    # Overturning moment monotonicity: increases tilt, peak Hertzian stress, and reduces log10(L10) life
    if (
        np.any(y_mh[:, 0] <= y_ml[:, 0])
        or np.any(y_mh[:, 3] <= y_ml[:, 3])
        or np.any(y_mh[:, 6] >= y_ml[:, 6])
    ):
        raise ContractV3Refused(
            "v3_refused",
            "bearing_overturning_moment_tilt_stress_l10",
        )

    # Preload interference trade-off: stiffer (lower tilt) at cost of higher friction torque
    if np.any(y_ph[:, 0] >= y_pl[:, 0]) or np.any(y_ph[:, 5] <= y_pl[:, 5]):
        raise ContractV3Refused(
            "v3_refused",
            "bearing_preload_stiffness_friction_tradeoff",
        )

    # Flange thickness monotonicity: stiffer housing (lower tilt) and higher mass
    if np.any(y_fh[:, 0] >= y_fl[:, 0]) or np.any(y_fh[:, 7] <= y_fl[:, 7]):
        raise ContractV3Refused(
            "v3_refused",
            "bearing_flange_thickness_tilt_mass",
        )

    return {
        "min_moment_tilt_gain_arcmin": float(np.min(y_mh[:, 0] - y_ml[:, 0])),
        "min_preload_friction_gain_nm": float(np.min(y_ph[:, 5] - y_pl[:, 5])),
        "min_flange_mass_gain_kg": float(np.min(y_fh[:, 7] - y_fl[:, 7])),
    }
