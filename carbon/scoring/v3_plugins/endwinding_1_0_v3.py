"""Wave 3A R4 (`qdd-3d-endwinding-and-ac-slot-eddy 1.0`, v3.2) Carbon-JAX plugin: 18 outputs (10 scalar + 8 overhang/slot modes)."""

from __future__ import annotations

from typing import Any

import numpy as np

from carbon.jax_exam_v3.contract_v3 import ComponentSpec, ContractV3Refused

INPUT_NAMES: tuple[str, ...] = (
    "stack_length_mm",
    "overhang_length_mm",
    "strand_height_mm",
    "strand_width_mm",
    "layers_per_slot",
    "slot_opening_mm",
    "potting_k_w_mk",
    "fundamental_freq_hz",
    "pwm_ripple_ratio",
    "current_density_a_mm2",
    "housing_temp_c",
)

OUTPUT_NAMES: tuple[str, ...] = (
    "k_ac_loss_ratio",
    "p_cu_dc_w",
    "p_cu_ac_total_w",
    "t_active_slot_mean_c",
    "t_endwinding_peak_c",
    "dt_endturn_over_stack_c",
    "axial_housing_heat_fraction",
    "torque_axial_fringing_factor",
    "potting_peak_shear_mpa",
    "r_th_endwinding_k_w",
    "endw_harm_c0_c",
    "endw_harm_c1_c",
    "endw_harm_s1_c",
    "endw_harm_c2_c",
    "endw_harm_s2_c",
    "endw_harm_c4_c",
    "endw_axial_skew_c",
    "slot_crown_dt_c",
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
    rng = np.random.default_rng(4401)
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

    fr_lo, fr_hi = base.copy(), base.copy()
    fr_lo[:, 7] = 200.0
    fr_hi[:, 7] = 1400.0

    pot_lo, pot_hi = base.copy(), base.copy()
    pot_lo[:, 6] = 0.12
    pot_hi[:, 6] = 2.20

    j_lo, j_hi = base.copy(), base.copy()
    j_lo[:, 9] = 3.0
    j_hi[:, 9] = 20.0

    y_all, _ = model.predict_batched(
        np.concatenate([base, fr_lo, fr_hi, pot_lo, pot_hi, j_lo, j_hi], axis=0)
    )
    if y_all.shape[1] != len(OUTPUT_NAMES) or not np.all(np.isfinite(y_all)):
        raise ContractV3Refused("v3_physics_law_endwinding_nonfinite")

    yb = y_all[:n]
    y_fl, y_fh = y_all[n : 2 * n], y_all[2 * n : 3 * n]
    y_pl, y_ph = y_all[3 * n : 4 * n], y_all[4 * n : 5 * n]
    y_jl, y_jh = y_all[5 * n : 6 * n], y_all[6 * n : 7 * n]

    t_h_all = np.concatenate(
        [
            base[:, 10],
            fr_lo[:, 10],
            fr_hi[:, 10],
            pot_lo[:, 10],
            pot_hi[:, 10],
            j_lo[:, 10],
            j_hi[:, 10],
        ]
    )
    if (
        np.any(y_all[:, 0] < 1.0 - 1e-5)
        or np.any(y_all[:, 1] <= 0.0)
        or np.any(y_all[:, 2] < y_all[:, 1] - 1e-4)
    ):
        raise ContractV3Refused("v3_physics_law_endwinding_ac_dc_hierarchy")
    if (
        np.any(y_all[:, 3] < t_h_all - 0.25)
        or np.any(y_all[:, 4] < y_all[:, 3] - 1e-4)
        or np.any(y_all[:, 10] < t_h_all - 0.25)
        or np.any(y_all[:, 4] < y_all[:, 10] - 0.5)
        or np.any(y_all[:, 8] < -1e-6)
        or np.any(y_all[:, 9] <= 0.0)
    ):
        raise ContractV3Refused("v3_physics_law_endwinding_thermal_hierarchy")
    if np.any((y_all[:, 6] <= 0.0) | (y_all[:, 6] >= 1.0)) or np.any(
        (y_all[:, 7] < 0.5) | (y_all[:, 7] > 1.0 + 1e-6)
    ):
        raise ContractV3Refused("v3_physics_law_endwinding_fraction_bounds")

    if (
        np.any(y_fh[:, 0] <= y_fl[:, 0])
        or np.any(y_fh[:, 2] <= y_fl[:, 2])
        or np.any(y_fh[:, 4] <= y_fl[:, 4])
    ):
        raise ContractV3Refused("v3_physics_law_endwinding_freq_eddy_monotonicity")

    if (
        np.any(y_ph[:, 4] >= y_pl[:, 4])
        or np.any(y_ph[:, 5] >= y_pl[:, 5])
        or np.any(y_ph[:, 9] >= y_pl[:, 9])
        or np.any(y_ph[:, 6] <= y_pl[:, 6])
    ):
        raise ContractV3Refused("v3_physics_law_endwinding_potting_conduction")

    if (
        np.any(y_jh[:, 1] <= y_jl[:, 1])
        or np.any(y_jh[:, 2] <= y_jl[:, 2])
        or np.any(y_jh[:, 4] <= y_jl[:, 4])
        or np.any(y_jh[:, 10] <= y_jl[:, 10])
    ):
        raise ContractV3Refused("v3_physics_law_endwinding_joule_monotonicity")

    return {
        "min_k_ac": float(np.min(yb[:, 0])),
        "min_freq_k_ac_gain": float(np.min(y_fh[:, 0] - y_fl[:, 0])),
        "min_potting_cooling_c": float(np.min(y_pl[:, 4] - y_ph[:, 4])),
    }
