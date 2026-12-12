"""Wave 3A R5 (`strainwave-flexspline-mechanics 1.0`) Carbon-JAX v3 plugin: Tier-3 N=64 off-bank physical laws."""

from __future__ import annotations

from typing import Any

import numpy as np

from carbon.jax_exam_v3.contract_v3 import ComponentSpec, ContractV3Refused

INPUT_NAMES: tuple[str, ...] = (
    "pitch_radius_mm",
    "cup_length_mm",
    "wall_thickness_mm",
    "rim_thickness_mm",
    "diaphragm_fillet_mm",
    "radial_cam_deflection_mm",
    "transmitted_torque_nm",
    "tilt_moment_nm",
    "bore_ovalization_um",
    "steel_grade_index",
)

OUTPUT_NAMES: tuple[str, ...] = (
    "buckling_load_factor",
    "root_fillet_alt_vm_mpa",
    "rim_tooth_root_vm_mpa",
    "crossland_fatigue_safety_factor",
    "k_torsion_nm_per_rad",
    "torsional_windup_arcmin",
    "wave_gen_radial_load_n",
    "diaphragm_axial_reaction_n",
    "peak_ovalization_strain",
    "friction_hysteresis_loss_w",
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
    rng = np.random.default_rng(4501)
    n = 64
    x = np.column_stack([rng.uniform(lo, hi, size=n) for lo, hi in spec.bounds]).astype(
        spec.np_dtype
    )
    x[:, 9] = np.asarray([i % 3 for i in range(n)], dtype=spec.np_dtype)
    if x_seed is not None and len(x_seed) >= 1:
        k = min(8, len(x_seed))
        x[:k] = np.asarray(x_seed[:k], dtype=spec.np_dtype)
    return x


def check_laws(spec: ComponentSpec, model: Any, x_arr: np.ndarray) -> dict[str, float]:
    base = _synthetic_64(spec, x_arr if len(x_arr) >= 8 else None)
    n = len(base)

    tq_lo, tq_hi = base.copy(), base.copy()
    tq_lo[:, 6] = 15.0
    tq_hi[:, 6] = 120.0

    wt_lo, wt_hi = base.copy(), base.copy()
    wt_lo[:, 2] = 0.28
    wt_hi[:, 2] = 0.62
    wt_lo[:, 3] = np.maximum(wt_lo[:, 3], wt_lo[:, 2] + 0.20)
    wt_hi[:, 3] = np.maximum(wt_hi[:, 3], wt_hi[:, 2] + 0.20)

    cam_lo, cam_hi = base.copy(), base.copy()
    cam_lo[:, 5] = 0.22
    cam_hi[:, 5] = 0.56

    y_all, _ = model.predict_batched(
        np.concatenate([base, tq_lo, tq_hi, wt_lo, wt_hi, cam_lo, cam_hi], axis=0)
    )
    if not np.all(np.isfinite(y_all)):
        raise ContractV3Refused("v3_physics_law_flexspline_nonfinite")
    if np.any(y_all <= 0.0):
        raise ContractV3Refused("v3_physics_law_flexspline_positivity")

    yb = y_all[:n]
    y_tl, y_th = y_all[n : 2 * n], y_all[2 * n : 3 * n]
    y_wl, y_wh = y_all[3 * n : 4 * n], y_all[4 * n : 5 * n]
    y_cl, y_ch = y_all[5 * n : 6 * n], y_all[6 * n : 7 * n]

    if (
        np.any(y_th[:, 0] >= y_tl[:, 0])
        or np.any(y_th[:, 3] >= y_tl[:, 3])
        or np.any(y_th[:, 5] <= y_tl[:, 5])
        or np.any(y_th[:, 2] <= y_tl[:, 2])
    ):
        raise ContractV3Refused("v3_physics_law_flexspline_torque_buckling_windup")

    if (
        np.any(y_wh[:, 4] <= y_wl[:, 4])
        or np.any(y_wh[:, 6] <= y_wl[:, 6])
        or np.any(y_wh[:, 0] <= y_wl[:, 0])
    ):
        raise ContractV3Refused("v3_physics_law_flexspline_wall_stiffness")

    if (
        np.any(y_ch[:, 8] <= y_cl[:, 8])
        or np.any(y_ch[:, 6] <= y_cl[:, 6])
        or np.any(y_ch[:, 1] <= y_cl[:, 1])
    ):
        raise ContractV3Refused("v3_physics_law_flexspline_cam_ovalization")

    return {
        "min_buckling_factor": float(np.min(yb[:, 0])),
        "min_torque_windup_gain": float(np.min(y_th[:, 5] - y_tl[:, 5])),
        "min_wall_stiffness_gain": float(np.min(y_wh[:, 4] - y_wl[:, 4])),
    }
