"""Wave 3A C4 (`package-warpage-tim-mechanics 1.0`, v3.2) Carbon-JAX plugin: 12 outputs (incl. edge bow & quadrant skew)."""

from __future__ import annotations

from typing import Any

import numpy as np

from carbon.jax_exam_v3.contract_v3 import ComponentSpec, ContractV3Refused

INPUT_NAMES: tuple[str, ...] = (
    "package_side_mm",
    "die_thickness_mm",
    "substrate_thickness_mm",
    "coldplate_base_mm",
    "tim_nominal_blt_um",
    "tim_modulus_mpa",
    "tim_k_bulk_w_mk",
    "bolt_preload_n",
    "delta_t_operating_c",
    "void_area_fraction",
    "substrate_cte_ppm_k",
)

OUTPUT_NAMES: tuple[str, ...] = (
    "dome_bow_um",
    "blt_center_um",
    "blt_corner_min_um",
    "contact_pressure_mean_mpa",
    "corner_liftoff_fraction",
    "tim_peak_shear_mpa",
    "tim_peak_peel_mpa",
    "die_max_tensile_mpa",
    "r_tim_eff_k_m2_w",
    "r_tim_hotspot_k_m2_w",
    "bow_edge_mid_um",
    "blt_quadrant_skew_um",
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
    rng = np.random.default_rng(3401)
    n = 64
    x = np.column_stack([rng.uniform(lo, hi, size=n) for lo, hi in spec.bounds]).astype(
        spec.np_dtype
    )
    if x_seed is not None and len(x_seed) >= 1:
        k = min(8, len(x_seed))
        x[:k] = np.asarray(x_seed[:k], dtype=spec.np_dtype)
    return x


def check_laws(spec: ComponentSpec, model: Any, x_arr: np.ndarray) -> dict[str, float]:
    base = _synthetic_64(spec, x_arr if len(x_arr) >= 8 else None)
    n = len(base)

    pre_lo, pre_hi = base.copy(), base.copy()
    pre_lo[:, 7] = 160.0
    pre_hi[:, 7] = 620.0

    dt_lo, dt_hi = base.copy(), base.copy()
    dt_lo[:, 8] = 30.0
    dt_hi[:, 8] = 80.0

    vd_lo, vd_hi = base.copy(), base.copy()
    vd_lo[:, 9] = 0.0
    vd_hi[:, 9] = 0.24

    kt_lo, kt_hi = base.copy(), base.copy()
    kt_lo[:, 6] = 3.0
    kt_hi[:, 6] = 9.0

    y_all, _ = model.predict_batched(
        np.concatenate(
            [base, pre_lo, pre_hi, dt_lo, dt_hi, vd_lo, vd_hi, kt_lo, kt_hi], axis=0
        )
    )
    if y_all.shape[1] != len(OUTPUT_NAMES) or not np.all(np.isfinite(y_all)):
        raise ContractV3Refused("v3_physics_law_warpage_nonfinite")

    yb = y_all[:n]
    y_pl, y_ph = y_all[n : 2 * n], y_all[2 * n : 3 * n]
    y_tl, y_th = y_all[3 * n : 4 * n], y_all[4 * n : 5 * n]
    y_vl, y_vh = y_all[5 * n : 6 * n], y_all[6 * n : 7 * n]
    y_kl, y_kh = y_all[7 * n : 8 * n], y_all[8 * n : 9 * n]

    if (
        np.any(y_all[:, 0] <= 0.0)
        or np.any(y_all[:, 1] <= 0.0)
        or np.any(y_all[:, 2] <= 0.0)
        or np.any(y_all[:, 3] <= 0.0)
        or np.any(y_all[:, 8] <= 0.0)
        or np.any(y_all[:, 10] <= 0.0)
        or np.any(y_all[:, 11] <= 0.0)
    ):
        raise ContractV3Refused("v3_physics_law_warpage_positivity")
    if np.any((y_all[:, 4] < -1e-6) | (y_all[:, 4] > 1.0 + 1e-6)):
        raise ContractV3Refused("v3_physics_law_warpage_liftoff_bounds")
    if np.any(y_all[:, [5, 6, 7]] < -1e-6):
        raise ContractV3Refused("v3_physics_law_warpage_stress_negative")
    if np.any(y_all[:, 9] < y_all[:, 8] - 1e-9):
        raise ContractV3Refused("v3_physics_law_warpage_hotspot_rtim_hierarchy")

    if (
        np.any(y_ph[:, 3] <= y_pl[:, 3])
        or np.any(y_ph[:, 1] >= y_pl[:, 1])
        or np.any(y_ph[:, 8] >= y_pl[:, 8])
    ):
        raise ContractV3Refused("v3_physics_law_warpage_preload_compression")

    if (
        np.any(y_th[:, 0] <= y_tl[:, 0])
        or np.any(y_th[:, 5] <= y_tl[:, 5])
        or np.any(y_th[:, 7] <= y_tl[:, 7])
        or np.any(y_th[:, 10] <= y_tl[:, 10])
    ):
        raise ContractV3Refused("v3_physics_law_warpage_thermal_excursion")

    if (
        np.any(y_vh[:, 8] <= y_vl[:, 8])
        or np.any(y_vh[:, 9] <= y_vl[:, 9])
        or np.any(y_kh[:, 8] >= y_kl[:, 8])
    ):
        raise ContractV3Refused("v3_physics_law_warpage_tim_degradation")

    return {
        "min_blt_corner_um": float(np.min(yb[:, 2])),
        "min_preload_rtim_drop": float(np.min(y_pl[:, 8] - y_ph[:, 8])),
        "min_dt_bow_rise_um": float(np.min(y_th[:, 0] - y_tl[:, 0])),
    }
