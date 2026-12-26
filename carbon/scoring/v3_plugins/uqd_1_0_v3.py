"""Slot 3 (`dripless-quick-disconnect-poppet-cavitation 1.0`) Carbon-JAX v3.2 scoring & law-check plugin."""

from __future__ import annotations

from typing import Any

import numpy as np

from carbon.jax_exam_v3.contract_v3 import ComponentSpec, ContractV3Refused

INPUT_NAMES: tuple[str, ...] = (
    "nominal_bore_dia_mm",
    "poppet_stroke_max_mm",
    "poppet_cone_half_angle_deg",
    "annular_gap_ratio",
    "spring_preload_n",
    "spring_rate_n_per_mm",
    "volumetric_flow_lpm",
    "supply_static_pressure_kpa",
    "coolant_inlet_temp_c",
    "hose_side_moment_nm",
    "oring_initial_squeeze_pct",
    "seat_edge_radius_mm",
    "surface_roughness_um",
    "fouling_particulate_index",
    "ambient_delta_t_c",
    "mate_cycles_log10",
    "dissolved_gas_ppm",
    "uqd_seal_fluid_disc",
)

OUTPUT_NAMES: tuple[str, ...] = (
    "pressure_drop_kpa",
    "flow_coefficient_cv",
    "cavitation_vapor_void_peak",
    "choked_flow_margin",
    "poppet_effective_lift_mm",
    "disconnect_inclusion_ul",
    "oring_retained_contact_frac",
    "hydraulic_dissipation_w",
    "poppet_guide_vonmises_mpa",
    "locking_groove_stress_mpa",
    "poppet_cocking_tilt_mrad",
    "cavitation_erosion_margin",
    "qdeim_pin1_throat_hoop_strain_ue",
    "qdeim_pin2_gland_axial_strain_ue",
    "qdeim_pin3_collar_bending_strain_ue",
    "qdeim_pin4_outlet_shear_strain_ue",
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
    rng = np.random.default_rng(2026)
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

    # 1. Volumetric flow rate sweep (6.0 -> 38.0 L/min)
    q_lo, q_hi = base.copy(), base.copy()
    q_lo[:, 6] = 6.0
    q_hi[:, 6] = 38.0

    # 2. Supply static pressure sweep (120.0 -> 480.0 kPa) at active flow
    p_lo, p_hi = base.copy(), base.copy()
    p_lo[:, 7] = 120.0
    p_hi[:, 7] = 480.0
    p_lo[:, 6] = np.maximum(p_lo[:, 6], 15.0)
    p_hi[:, 6] = np.maximum(p_hi[:, 6], 15.0)

    # 3. Off-axis hose bending moment sweep (2.0 -> 20.0 N*m)
    m_lo, m_hi = base.copy(), base.copy()
    m_lo[:, 9] = 2.0
    m_hi[:, 9] = 20.0

    # 4. Nominal bore diameter sweep (10.0 -> 24.0 mm) at active flow
    d_lo, d_hi = base.copy(), base.copy()
    d_lo[:, 0] = 10.0
    d_hi[:, 0] = 24.0
    d_lo[:, 6] = np.maximum(d_lo[:, 6], 12.0)
    d_hi[:, 6] = np.maximum(d_hi[:, 6], 12.0)

    x_all = np.concatenate(
        [base, q_lo, q_hi, p_lo, p_hi, m_lo, m_hi, d_lo, d_hi],
        axis=0,
    )
    y_all, _ = model.predict_batched(x_all)
    if y_all.shape[1] != len(OUTPUT_NAMES) or not np.all(np.isfinite(y_all)):
        raise ContractV3Refused("v3_nonfinite_output", "uqd10_nonfinite")

    if np.any(y_all[:, 2] <= 0.0) or np.any(y_all[:, 2] >= 1.0):
        raise ContractV3Refused("v3_refused", "uqd10_vapor_void_bounds")
    if np.any(y_all[:, 6] <= 0.0) or np.any(y_all[:, 6] > 1.0):
        raise ContractV3Refused("v3_refused", "uqd10_oring_contact_bounds")
    if np.any(y_all[:, [0, 1, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15]] <= 0.0):
        raise ContractV3Refused("v3_refused", "uqd10_positivity_bounds")

    y_ql, y_qh = y_all[n : 2 * n], y_all[2 * n : 3 * n]
    y_pl, y_ph = y_all[3 * n : 4 * n], y_all[4 * n : 5 * n]
    y_ml, y_mh = y_all[5 * n : 6 * n], y_all[6 * n : 7 * n]
    y_dl, y_dh = y_all[7 * n : 8 * n], y_all[8 * n : 9 * n]

    if (
        np.any(y_qh[:, 0] <= y_ql[:, 0])
        or np.any(y_qh[:, 2] <= y_ql[:, 2])
        or np.any(y_qh[:, 7] <= y_ql[:, 7])
        or np.any(y_qh[:, 15] <= y_ql[:, 15])
        or np.any(y_qh[:, 3] >= y_ql[:, 3])
        or np.any(y_qh[:, 11] >= y_ql[:, 11])
    ):
        raise ContractV3Refused("v3_refused", "uqd10_flow_rate_cavitation_law")

    if (
        np.any(y_ph[:, 2] >= y_pl[:, 2])
        or np.any(y_ph[:, 3] <= y_pl[:, 3])
        or np.any(y_ph[:, 11] <= y_pl[:, 11])
        or np.any(y_ph[:, 12] <= y_pl[:, 12])
    ):
        raise ContractV3Refused("v3_refused", "uqd10_supply_pressure_suppression_law")

    if (
        np.any(y_mh[:, 5] <= y_ml[:, 5])
        or np.any(y_mh[:, 8] <= y_ml[:, 8])
        or np.any(y_mh[:, 9] <= y_ml[:, 9])
        or np.any(y_mh[:, 10] <= y_ml[:, 10])
        or np.any(y_mh[:, 14] <= y_ml[:, 14])
        or np.any(y_mh[:, 6] >= y_ml[:, 6])
    ):
        raise ContractV3Refused("v3_refused", "uqd10_side_moment_cocking_seal_law")

    if np.any(y_dh[:, 1] <= y_dl[:, 1]) or np.any(y_dh[:, 0] >= y_dl[:, 0]):
        raise ContractV3Refused("v3_refused", "uqd10_bore_diameter_capacity_law")

    return {
        "min_flow_dp_gain_kpa": float(np.min(y_qh[:, 0] - y_ql[:, 0])),
        "min_pressure_cav_suppression": float(np.min(y_pl[:, 2] - y_ph[:, 2])),
        "min_moment_tilt_gain_mrad": float(np.min(y_mh[:, 10] - y_ml[:, 10])),
        "min_bore_cv_gain": float(np.min(y_dh[:, 1] - y_dl[:, 1])),
    }
