"""Door 11 (`rack-cdu-manifold-uqd-maldistribution 1.2`) Carbon-JAX v3.2 scoring & law-check plugin."""

from __future__ import annotations

from typing import Any

import numpy as np

from carbon.jax_exam_v3.contract_v3 import ComponentSpec, ContractV3Refused

INPUT_NAMES: tuple[str, ...] = (
    "header_inlet_id_mm",
    "header_taper_ratio",
    "branch_id_mm",
    "branch_pitch_mm",
    "supply_pressure_kpa",
    "inlet_temp_c",
    "glycol_frac",
    "uqd_cv_nom",
    "uqd_skew_sled1_frac",
    "uqd_skew_sled8_frac",
    "hot_unplug_surge_frac",
    "inlet_elbow_swirl_num",
    "baffle_rib_blockage_frac",
    "elevation_head_m",
    "return_backpressure_kpa",
    "pump_speed_ratio",
    "mid_rack_uqd_fouling_frac",
    "rack_heat_buoyancy_kw",
    "manifold_feed_disc",
)

OUTPUT_NAMES: tuple[str, ...] = (
    "sled1_flow_lpm",
    "sled2_flow_lpm",
    "sled3_flow_lpm",
    "sled4_flow_lpm",
    "sled5_flow_lpm",
    "sled6_flow_lpm",
    "sled7_flow_lpm",
    "sled8_flow_lpm",
    "total_rack_flow_lpm",
    "header_total_dp_kpa",
    "collar_vena_contracta_suction_kpa",
    "maldistribution_std_pct",
    "worst_branch_starvation_ratio",
    "tee_core_vorticity_p90_s_inv",
    "branch_velocity_distortion_idx",
    "header_p_mode1_kpa",
    "header_p_mode2_kpa",
    "header_swirl_mode1_s_inv",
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
    rng = np.random.default_rng(1112)
    n = 64
    x = np.column_stack([rng.uniform(lo, hi, size=n) for lo, hi in spec.bounds]).astype(
        spec.np_dtype
    )
    for d in spec.disc_indices:
        lo, hi = spec.bounds[d]
        choices = np.arange(round(lo), round(hi) + 1, dtype=spec.np_dtype)
        x[:, d] = choices[np.arange(n) % len(choices)]
    x[:, 4] = np.maximum(x[:, 4], x[:, 14] + 55.0)
    if x_seed is not None and len(x_seed) >= 1:
        k = min(8, len(x_seed))
        x[:k] = np.asarray(x_seed[:k], dtype=spec.np_dtype)
    return x


def check_laws(spec: ComponentSpec, model: Any, x_arr: np.ndarray) -> dict[str, float]:
    base = _synthetic_64(spec, x_arr if len(x_arr) >= 8 else None)
    n = len(base)

    pr_lo, pr_hi = base.copy(), base.copy()
    pr_lo[:, 4] = pr_lo[:, 14] + 60.0
    pr_hi[:, 4] = pr_hi[:, 14] + 200.0

    sk_lo, sk_hi = base.copy(), base.copy()
    sk_lo[:, 9] = 0.02
    sk_hi[:, 9] = 0.50

    mf_lo, mf_hi = base.copy(), base.copy()
    mf_lo[:, 16] = 0.02
    mf_hi[:, 16] = 0.50

    sg_lo, sg_hi = base.copy(), base.copy()
    sg_lo[:, 10] = 0.02
    sg_hi[:, 10] = 0.60

    y_all, _ = model.predict_batched(
        np.concatenate(
            [base, pr_lo, pr_hi, sk_lo, sk_hi, mf_lo, mf_hi, sg_lo, sg_hi], axis=0
        )
    )
    if y_all.shape[1] != len(OUTPUT_NAMES) or not np.all(np.isfinite(y_all)):
        raise ContractV3Refused("v3_nonfinite_output", "manifold12_nonfinite")

    if np.any(y_all[:, :15] <= 0.0):
        raise ContractV3Refused("v3_refused", "manifold12_positivity")

    yb = y_all[:n]
    y_pl, y_ph = y_all[n : 2 * n], y_all[2 * n : 3 * n]
    y_sl, y_sh = y_all[3 * n : 4 * n], y_all[4 * n : 5 * n]
    y_ml, y_mh = y_all[5 * n : 6 * n], y_all[6 * n : 7 * n]
    y_gl, y_gh = y_all[7 * n : 8 * n], y_all[8 * n : 9 * n]

    rel_mass = float(
        np.max(
            np.abs(np.sum(yb[:, :8], axis=1) - yb[:, 8]) / np.maximum(yb[:, 8], 1e-3)
        )
    )
    if rel_mass > 0.12:
        raise ContractV3Refused(
            "v3_refused", f"manifold12_mass_conservation={rel_mass:.4f}"
        )

    if (
        np.any(y_ph[:, 8] <= y_pl[:, 8])
        or np.any(y_ph[:, 9] <= y_pl[:, 9])
        or np.any(y_ph[:, 10] <= y_pl[:, 10])
        or np.any(y_ph[:, 13] <= y_pl[:, 13])
    ):
        raise ContractV3Refused("v3_refused", "manifold12_supply_pressure_monotonicity")

    if np.any(y_sh[:, 7] >= y_sl[:, 7]) or np.any(y_sh[:, 12] <= y_sl[:, 12]):
        raise ContractV3Refused("v3_refused", "manifold12_end_uqd_starvation_law")

    # Mid-rack interior UQD fouling reduces interior sled #4/#5 flow and increases worst-branch starvation ratio
    if np.any((y_mh[:, 3] + y_mh[:, 4]) >= (y_ml[:, 3] + y_ml[:, 4])) or np.any(
        y_mh[:, 12] <= y_ml[:, 12]
    ):
        raise ContractV3Refused("v3_refused", "manifold12_mid_rack_uqd_fouling_law")

    if np.any(y_gh[:, 8] >= y_gl[:, 8]):
        raise ContractV3Refused("v3_refused", "manifold12_hot_unplug_surge_law")

    return {
        "max_mass_conservation_rel_err": rel_mass,
        "min_supply_flow_gain_lpm": float(np.min(y_ph[:, 8] - y_pl[:, 8])),
        "min_mid_foul_starvation_gain": float(np.min(y_mh[:, 12] - y_ml[:, 12])),
    }
