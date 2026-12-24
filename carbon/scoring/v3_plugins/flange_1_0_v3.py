"""Slot 5 (`bolted-flange-contact-fretting-mechanics 1.0`) Carbon-JAX v3.2 scoring & law-check plugin."""

from __future__ import annotations

from typing import Any

import numpy as np

from carbon.jax_exam_v3.contract_v3 import ComponentSpec, ContractV3Refused

INPUT_NAMES: tuple[str, ...] = (
    "flange_od_mm",
    "flange_thickness_mm",
    "bolt_circle_dia_mm",
    "bolt_shank_dia_mm",
    "bolt_count_equiv",
    "initial_bolt_preload_kn",
    "external_axial_load_kn",
    "external_bending_moment_knm",
    "cyclic_transverse_shear_kn",
    "surface_friction_coeff",
    "interface_roughness_um",
    "gasket_compliance_gpa_inv",
    "bolt_edge_distance_ratio",
    "flange_flatness_crown_um",
    "operating_delta_t_c",
    "cyclic_load_cycles_log10",
    "bolt_preload_scatter_frac",
    "flange_alloy_gasket_disc",
)

OUTPUT_NAMES: tuple[str, ...] = (
    "prying_force_ratio",
    "flange_max_liftoff_gap_um",
    "contact_area_retained_frac",
    "microslip_annulus_radius_mm",
    "fretting_damping_loss_factor",
    "fretting_energy_per_cycle_mj",
    "bolt_preload_loss_pct",
    "bolt_peak_bending_stress_mpa",
    "flange_fillet_vonmises_mpa",
    "joint_axial_stiffness_gn_m",
    "joint_bending_stiffness_mnm_rad",
    "fretting_fatigue_margin",
    "qdeim_pin1_heel_strain_ue",
    "qdeim_pin2_toe_strain_ue",
    "qdeim_pin3_bolt_shank_strain_ue",
    "qdeim_pin4_saddle_shear_strain_ue",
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

    # Evaluate active prying / micro-slip / bending regimes so strict inequalities never hit flat plateaus
    bm_lo, bm_hi = base.copy(), base.copy()
    bm_lo[:, 7] = 1.5
    bm_hi[:, 7] = 11.0

    ax_lo, ax_hi = base.copy(), base.copy()
    ax_lo[:, 6] = 10.0
    ax_hi[:, 6] = 125.0

    pr_lo, pr_hi = base.copy(), base.copy()
    pr_lo[:, 5] = 15.0
    pr_hi[:, 5] = 78.0

    sh_lo, sh_hi = base.copy(), base.copy()
    sh_lo[:, 8] = 2.0
    sh_hi[:, 8] = 40.0

    th_lo, th_hi = base.copy(), base.copy()
    th_lo[:, 1] = 12.0
    th_hi[:, 1] = 32.0
    # Ensure active bending moment when testing flange thickness prying reduction
    th_lo[:, 7] = np.maximum(th_lo[:, 7], 3.0)
    th_hi[:, 7] = np.maximum(th_hi[:, 7], 3.0)

    x_all = np.concatenate(
        [base, bm_lo, bm_hi, ax_lo, ax_hi, pr_lo, pr_hi, sh_lo, sh_hi, th_lo, th_hi],
        axis=0,
    )
    y_all, _ = model.predict_batched(x_all)
    if y_all.shape[1] != len(OUTPUT_NAMES) or not np.all(np.isfinite(y_all)):
        raise ContractV3Refused("v3_nonfinite_output", "flange10_nonfinite")

    if np.any(y_all[:, 0] <= 1.0):
        raise ContractV3Refused("v3_refused", "flange10_prying_ratio_bounds")
    if np.any(y_all[:, 2] <= 0.0) or np.any(y_all[:, 2] > 1.0):
        raise ContractV3Refused("v3_refused", "flange10_contact_area_bounds")
    if np.any(y_all[:, [1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]] <= 0.0):
        raise ContractV3Refused("v3_refused", "flange10_positivity_bounds")

    y_bml, y_bmh = y_all[n : 2 * n], y_all[2 * n : 3 * n]
    y_axl, y_axh = y_all[3 * n : 4 * n], y_all[4 * n : 5 * n]
    y_prl, y_prh = y_all[5 * n : 6 * n], y_all[6 * n : 7 * n]
    y_shl, y_shh = y_all[7 * n : 8 * n], y_all[8 * n : 9 * n]
    y_thl, y_thh = y_all[9 * n : 10 * n], y_all[10 * n : 11 * n]

    if (
        np.any(y_bmh[:, 1] <= y_bml[:, 1])
        or np.any(y_bmh[:, 7] <= y_bml[:, 7])
        or np.any(y_bmh[:, 8] <= y_bml[:, 8])
        or np.any(y_bmh[:, 13] <= y_bml[:, 13])
        or np.any(y_bmh[:, 2] >= y_bml[:, 2])
        or np.any(y_bmh[:, 11] >= y_bml[:, 11])
    ):
        raise ContractV3Refused("v3_refused", "flange10_bending_moment_prying_law")

    if (
        np.any(y_axh[:, 1] <= y_axl[:, 1])
        or np.any(y_axh[:, 7] <= y_axl[:, 7])
        or np.any(y_axh[:, 8] <= y_axl[:, 8])
        or np.any(y_axh[:, 13] <= y_axl[:, 13])
        or np.any(y_axh[:, 2] >= y_axl[:, 2])
        or np.any(y_axh[:, 11] >= y_axl[:, 11])
    ):
        raise ContractV3Refused("v3_refused", "flange10_axial_load_liftoff_law")

    if np.any(y_prh[:, 2] <= y_prl[:, 2]) or np.any(y_prh[:, 1] >= y_prl[:, 1]):
        raise ContractV3Refused("v3_refused", "flange10_bolt_preload_clamping_law")

    if (
        np.any(y_shh[:, 5] <= y_shl[:, 5])
        or np.any(y_shh[:, 6] <= y_shl[:, 6])
        or np.any(y_shh[:, 15] <= y_shl[:, 15])
    ):
        raise ContractV3Refused("v3_refused", "flange10_cyclic_shear_fretting_law")

    if np.any(y_thh[:, 10] <= y_thl[:, 10]) or np.any(y_thh[:, 0] >= y_thl[:, 0]):
        raise ContractV3Refused("v3_refused", "flange10_flange_thickness_stiffness_law")

    return {
        "min_moment_liftoff_gain_um": float(np.min(y_bmh[:, 1] - y_bml[:, 1])),
        "min_preload_contact_gain": float(np.min(y_prh[:, 2] - y_prl[:, 2])),
        "min_shear_fretting_gain_mj": float(np.min(y_shh[:, 5] - y_shl[:, 5])),
        "min_thickness_stiffness_gain": float(np.min(y_thh[:, 10] - y_thl[:, 10])),
    }
