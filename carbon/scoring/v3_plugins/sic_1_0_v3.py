"""Door 2 (`sic-power-inverter-electrothermal-busbar 1.0`) Carbon-JAX v3.2 scoring & law-check plugin."""

from __future__ import annotations

from typing import Any

import numpy as np

from carbon.jax_exam_v3.contract_v3 import ComponentSpec, ContractV3Refused

INPUT_NAMES: tuple[str, ...] = (
    "dc_bus_voltage_v",
    "phase_rms_current_a",
    "pwm_switching_freq_khz",
    "leg_current_skew",
    "gate_turnoff_rg_ohm",
    "busbar_dielectric_gap_mm",
    "busbar_width_mm",
    "busbar_cu_thick_mm",
    "cap_commutation_loop_mm",
    "sintered_ag_thick_um",
    "sintered_ag_void_frac",
    "si3n4_amb_thick_mm",
    "baseplate_thick_mm",
    "pinfin_pitch_ratio",
    "pinfin_tip_clearance_mm",
    "coolant_flow_lpm",
    "ambient_pressure_kpa",
    "baseplate_class_disc",
)

OUTPUT_NAMES: tuple[str, ...] = (
    "junction_peak_temp_c",
    "junction_mean_temp_c",
    "qdeim_pin1_ne_temp_c",
    "qdeim_pin2_nw_temp_c",
    "qdeim_pin3_sw_temp_c",
    "qdeim_pin4_se_temp_c",
    "qdeim_hotspot_delta_c",
    "coldplate_total_dp_kpa",
    "busbar_stray_inductance_nh",
    "turnoff_overshoot_v",
    "inverter_total_loss_w",
    "sintered_ag_peel_vonmises_mpa",
    "pd_safety_margin_ratio",
    "electrothermal_runaway_index",
    "baseplate_dipole_x_c",
    "baseplate_quadrupole_c",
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
    rng = np.random.default_rng(2020)
    n = 64
    x = np.column_stack([rng.uniform(lo, hi, size=n) for lo, hi in spec.bounds]).astype(
        spec.np_dtype
    )
    for d in spec.disc_indices:
        lo, hi = spec.bounds[d]
        choices = np.arange(round(lo), round(hi) + 1, dtype=spec.np_dtype)
        x[:, d] = choices[np.arange(n) % len(choices)]
    if x_seed is not None and len(x_seed) >= 1:
        k = min(8, len(x_seed))
        x[:k] = np.asarray(x_seed[:k], dtype=spec.np_dtype)
    return x


def check_laws(spec: ComponentSpec, model: Any, x_arr: np.ndarray) -> dict[str, float]:
    base = _synthetic_64(spec, x_arr if len(x_arr) >= 8 else None)
    n = len(base)

    ia_lo, ia_hi = base.copy(), base.copy()
    ia_lo[:, 1] = 180.0
    ia_hi[:, 1] = 520.0

    qf_lo, qf_hi = base.copy(), base.copy()
    qf_lo[:, 15] = 4.0
    qf_hi[:, 15] = 15.0

    lp_lo, lp_hi = base.copy(), base.copy()
    lp_lo[:, 8] = 28.0
    lp_hi[:, 8] = 90.0

    vd_lo, vd_hi = base.copy(), base.copy()
    vd_lo[:, 10] = 0.02
    vd_hi[:, 10] = 0.25

    y_all, _ = model.predict_batched(
        np.concatenate(
            [base, ia_lo, ia_hi, qf_lo, qf_hi, lp_lo, lp_hi, vd_lo, vd_hi], axis=0
        )
    )
    if y_all.shape[1] != len(OUTPUT_NAMES) or not np.all(np.isfinite(y_all)):
        raise ContractV3Refused("v3_nonfinite_output", "sic10_nonfinite")

    if np.any(y_all[:, :6] <= 24.0) or np.any(y_all[:, 0] <= y_all[:, 1]):
        raise ContractV3Refused("v3_refused", "sic10_temperature_ordering_bounds")
    if np.any(y_all[:, [6, 7, 8, 9, 10, 11, 12]] <= 0.0):
        raise ContractV3Refused("v3_refused", "sic10_positivity_bounds")
    if np.any(y_all[:, 13] <= 0.0) or np.any(y_all[:, 13] >= 1.0):
        raise ContractV3Refused("v3_refused", "sic10_runaway_index_bounds")

    y_il, y_ih = y_all[n : 2 * n], y_all[2 * n : 3 * n]
    y_ql, y_qh = y_all[3 * n : 4 * n], y_all[4 * n : 5 * n]
    y_ll, y_lh = y_all[5 * n : 6 * n], y_all[6 * n : 7 * n]
    y_vl, y_vh = y_all[7 * n : 8 * n], y_all[8 * n : 9 * n]

    if (
        np.any(y_ih[:, 0] <= y_il[:, 0])
        or np.any(y_ih[:, 1] <= y_il[:, 1])
        or np.any(y_ih[:, 9] <= y_il[:, 9])
        or np.any(y_ih[:, 10] <= y_il[:, 10])
        or np.any(y_ih[:, 13] <= y_il[:, 13])
    ):
        raise ContractV3Refused("v3_refused", "sic10_phase_current_electrothermal_law")

    if (
        np.any(y_qh[:, 7] <= y_ql[:, 7])
        or np.any(y_qh[:, 0] >= y_ql[:, 0])
        or np.any(y_qh[:, 1] >= y_ql[:, 1])
        or np.any(y_qh[:, 13] >= y_ql[:, 13])
    ):
        raise ContractV3Refused(
            "v3_refused", "sic10_coolant_flow_hydraulic_cooling_law"
        )

    if (
        np.any(y_lh[:, 8] <= y_ll[:, 8])
        or np.any(y_lh[:, 9] <= y_ll[:, 9])
        or np.any(y_lh[:, 12] >= y_ll[:, 12])
    ):
        raise ContractV3Refused(
            "v3_refused", "sic10_commutation_loop_inductance_pd_law"
        )

    if (
        np.any(y_vh[:, 0] <= y_vl[:, 0])
        or np.any(y_vh[:, 6] <= y_vl[:, 6])
        or np.any(y_vh[:, 11] <= y_vl[:, 11])
    ):
        raise ContractV3Refused("v3_refused", "sic10_sintered_ag_void_stress_law")

    return {
        "min_current_tj_gain_c": float(np.min(y_ih[:, 0] - y_il[:, 0])),
        "min_flow_dp_gain_kpa": float(np.min(y_qh[:, 7] - y_ql[:, 7])),
        "min_loop_inductance_gain_nh": float(np.min(y_lh[:, 8] - y_ll[:, 8])),
    }
