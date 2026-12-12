"""Wave 3A C2 (`cowos-pinfin-jet-coldplate 1.0`, v3.2) Carbon-JAX plugin: 18 outputs (10 scalar + 8 DieTop 2D POD modes)."""

from __future__ import annotations

from typing import Any

import numpy as np

from carbon.jax_exam_v3.contract_v3 import ComponentSpec, ContractV3Refused

POD_MODES_2D: tuple[tuple[int, int], ...] = (
    (1, 0),
    (0, 1),
    (2, 0),
    (0, 2),
    (1, 1),
    (3, 0),
    (0, 3),
    (2, 2),
)

INPUT_NAMES: tuple[str, ...] = (
    "logic_power_w",
    "hbm4_total_power_w",
    "flow_lpm",
    "inlet_temp_c",
    "pin_diameter_mm",
    "pin_pitch_mm",
    "pin_height_mm",
    "jet_slot_width_mm",
    "base_thickness_mm",
    "r_tim_k_m2_w",
    "logic_hotspot_skew",
    "hbm_gap_mm",
)

OUTPUT_NAMES: tuple[str, ...] = (
    "t_logic_peak_c",
    "t_logic_mean_c",
    "t_hbm4_max_c",
    "delta_p_kpa",
    "dt_jet_to_perimeter_c",
    "h_eff_pinbank_w_m2k",
    "r_th_logic_k_w",
    "r_bleed_logic_to_hbm_k_w",
    "t_fluid_out_c",
    "q_flux_logic_w_m2",
    "dietop_pod_0_c",
    "dietop_pod_1_c",
    "dietop_pod_2_c",
    "dietop_pod_3_c",
    "dietop_pod_4_c",
    "dietop_pod_5_c",
    "dietop_pod_6_c",
    "dietop_pod_7_c",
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
    rng = np.random.default_rng(3201)
    n = 64
    x = np.column_stack([rng.uniform(lo, hi, size=n) for lo, hi in spec.bounds]).astype(
        spec.np_dtype
    )
    x[:, 5] = np.maximum(x[:, 5], x[:, 4] + 0.22)
    if x_seed is not None and len(x_seed) >= 1:
        k = min(8, len(x_seed))
        x[:k] = np.asarray(x_seed[:k], dtype=spec.np_dtype)
    return x


def check_laws(spec: ComponentSpec, model: Any, x_arr: np.ndarray) -> dict[str, float]:
    base = _synthetic_64(spec, x_arr if len(x_arr) >= 8 else None)
    n = len(base)

    fl_lo, fl_hi = base.copy(), base.copy()
    fl_lo[:, 2] = 1.6
    fl_hi[:, 2] = 5.2

    pw_lo, pw_hi = base.copy(), base.copy()
    pw_lo[:, 0] = 450.0
    pw_hi[:, 0] = 1250.0

    tim_lo, tim_hi = base.copy(), base.copy()
    tim_lo[:, 9] = 2.0e-5
    tim_hi[:, 9] = 8.0e-5

    y_all, _ = model.predict_batched(
        np.concatenate([base, fl_lo, fl_hi, pw_lo, pw_hi, tim_lo, tim_hi], axis=0)
    )
    if y_all.shape[1] != len(OUTPUT_NAMES) or not np.all(np.isfinite(y_all)):
        raise ContractV3Refused("v3_physics_law_cowos_nonfinite")

    yb = y_all[:n]
    y_fl_lo, y_fl_hi = y_all[n : 2 * n], y_all[2 * n : 3 * n]
    y_pw_lo, y_pw_hi = y_all[3 * n : 4 * n], y_all[4 * n : 5 * n]
    y_tm_lo, y_tm_hi = y_all[5 * n : 6 * n], y_all[6 * n : 7 * n]

    t_in_all = np.concatenate(
        [
            base[:, 3],
            fl_lo[:, 3],
            fl_hi[:, 3],
            pw_lo[:, 3],
            pw_hi[:, 3],
            tim_lo[:, 3],
            tim_hi[:, 3],
        ]
    )
    if (
        np.any(y_all[:, 3] <= 0.0)
        or np.any(y_all[:, 5] <= 0.0)
        or np.any(y_all[:, 6] <= 0.0)
        or np.any(y_all[:, 9] <= 0.0)
    ):
        raise ContractV3Refused("v3_physics_law_cowos_positivity")
    if np.any(y_all[:, 0] < y_all[:, 1] - 1e-4):
        raise ContractV3Refused("v3_physics_law_cowos_peak_below_mean")
    if (
        np.any(y_all[:, 1] < t_in_all - 0.25)
        or np.any(y_all[:, 2] < t_in_all - 0.25)
        or np.any(y_all[:, 8] < t_in_all - 0.1)
    ):
        raise ContractV3Refused("v3_physics_law_cowos_below_inlet")

    if (
        np.any(y_fl_hi[:, 3] <= y_fl_lo[:, 3])
        or np.any(y_fl_hi[:, 5] <= y_fl_lo[:, 5])
        or np.any(y_fl_hi[:, 0] >= y_fl_lo[:, 0])
        or np.any(y_fl_hi[:, 2] >= y_fl_lo[:, 2])
        or np.any(y_fl_hi[:, 8] >= y_fl_lo[:, 8])
    ):
        raise ContractV3Refused("v3_physics_law_cowos_flow_monotonicity")

    if np.any(y_pw_hi[:, 0] <= y_pw_lo[:, 0]) or np.any(y_pw_hi[:, 2] <= y_pw_lo[:, 2]):
        raise ContractV3Refused("v3_physics_law_cowos_power_and_bleed_monotonicity")

    if np.any(y_tm_hi[:, 0] <= y_tm_lo[:, 0]) or np.any(y_tm_hi[:, 6] <= y_tm_lo[:, 6]):
        raise ContractV3Refused("v3_physics_law_cowos_tim_resistance_monotonicity")

    if "dietop_pod_1d" in spec.kit_tensors:
        b1d = np.asarray(spec.kit_tensors["dietop_pod_1d"], dtype=np.float64)
        modes_2d = np.vstack(
            [np.outer(b1d[mx], b1d[my]).ravel() for mx, my in POD_MODES_2D]
        )
        t_rec_all = y_all[:, 1:2] + y_all[:, 10:18] @ modes_2d
        if np.any(np.min(t_rec_all, axis=1) < t_in_all - 8.0):
            raise ContractV3Refused("v3_physics_law_cowos_below_inlet")
        if np.any(
            np.max(t_rec_all[4 * n : 5 * n], axis=1)
            <= np.max(t_rec_all[3 * n : 4 * n], axis=1)
        ):
            raise ContractV3Refused("v3_physics_law_cowos_power_and_bleed_monotonicity")

    return {
        "min_dp_kpa": float(np.min(yb[:, 3])),
        "min_flow_cooling_c": float(np.min(y_fl_lo[:, 0] - y_fl_hi[:, 0])),
        "min_bleed_rise_c": float(np.min(y_pw_hi[:, 2] - y_pw_lo[:, 2])),
    }
