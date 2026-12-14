"""Wave 3C-2 Door 11 (`rack-cdu-manifold-uqd-maldistribution 1.0`) Carbon-JAX v3 plugin."""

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
    "uqd_clog_sled1_frac",
    "uqd_clog_sled8_frac",
    "sled_power_base_w",
    "sled_power_top_skew",
    "elevation_head_m",
    "return_backpressure_kpa",
    "pump_speed_ratio",
    "manifold_layout_disc",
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
    "delta_p_rack_kpa",
    "pump_hydraulic_power_w",
    "npsha_cavitation_margin_kpa",
    "worst_sled_starvation_dt_c",
    "maldistribution_std_pct",
    "header_pod_0_kpa",
    "header_pod_1_kpa",
    "header_pod_2_kpa",
    "header_pod_3_kpa",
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
    rng = np.random.default_rng(1101)
    n = 64
    x = np.column_stack([rng.uniform(lo, hi, size=n) for lo, hi in spec.bounds]).astype(
        spec.np_dtype
    )
    x[:, 15] = np.asarray([i % 2 for i in range(n)], dtype=spec.np_dtype)
    # Ensure supply_pressure_kpa > return_backpressure_kpa + hydrostatic margin
    x[:, 4] = np.maximum(x[:, 4], x[:, 13] + 45.0)
    if x_seed is not None and len(x_seed) >= 1:
        k = min(8, len(x_seed))
        x[:k] = np.asarray(x_seed[:k], dtype=spec.np_dtype)
    return x


def check_laws(spec: ComponentSpec, model: Any, x_arr: np.ndarray) -> dict[str, float]:
    base = _synthetic_64(spec, x_arr if len(x_arr) >= 8 else None)
    n = len(base)

    pr_lo, pr_hi = base.copy(), base.copy()
    pr_lo[:, 4] = pr_lo[:, 13] + 45.0
    pr_hi[:, 4] = pr_hi[:, 13] + 210.0

    cl_lo, cl_hi = base.copy(), base.copy()
    cl_lo[:, 9] = 0.02
    cl_hi[:, 9] = 0.52

    y_all, _ = model.predict_batched(
        np.concatenate([base, pr_lo, pr_hi, cl_lo, cl_hi], axis=0)
    )
    if y_all.shape[1] != len(OUTPUT_NAMES) or not np.all(np.isfinite(y_all)):
        raise ContractV3Refused("v3_nonfinite_output", "manifold_nonfinite")

    yb = y_all[:n]
    y_pl, y_ph = y_all[n : 2 * n], y_all[2 * n : 3 * n]
    y_cl, y_ch = y_all[3 * n : 4 * n], y_all[4 * n : 5 * n]

    if np.any(y_all[:, :11] <= 0.0):
        raise ContractV3Refused("v3_refused", "manifold_flow_dp_power_positivity")

    # 8-sled mass-flow conservation against total_rack_flow_lpm (within 12% relative tolerance for learned surrogates)
    sum_sleds = np.sum(yb[:, :8], axis=1)
    rel_mass_err = float(
        np.max(np.abs(sum_sleds - yb[:, 8]) / np.maximum(yb[:, 8], 1e-3))
    )
    if rel_mass_err > 0.12:
        raise ContractV3Refused(
            "v3_refused",
            f"manifold_mass_conservation_rel={rel_mass_err:.4f}",
        )

    # Supply pressure monotonicity: higher supply ΔP increases total flow, rack ΔP, and hydraulic power
    if (
        np.any(y_ph[:, 8] <= y_pl[:, 8])
        or np.any(y_ph[:, 9] <= y_pl[:, 9])
        or np.any(y_ph[:, 10] <= y_pl[:, 10])
    ):
        raise ContractV3Refused("v3_refused", "manifold_supply_pressure_monotonicity")

    # UQD partial-clog monotonicity on sled 8: reduces sled 8 flow and increases worst starvation ΔT
    if np.any(y_ch[:, 7] >= y_cl[:, 7]) or np.any(y_ch[:, 12] <= y_cl[:, 12]):
        raise ContractV3Refused(
            "v3_refused", "manifold_uqd_clog_starvation_monotonicity"
        )

    return {
        "max_mass_conservation_rel_err": rel_mass_err,
        "min_supply_flow_gain_lpm": float(np.min(y_ph[:, 8] - y_pl[:, 8])),
        "min_clog_starvation_gain_c": float(np.min(y_ch[:, 12] - y_cl[:, 12])),
    }
