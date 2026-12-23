"""Slot 8 (`cycloidal-gear-tooth-elastohydrodynamic-contact 1.0`) Carbon-JAX v3.2 scoring & law-check plugin."""

from __future__ import annotations

from typing import Any

import numpy as np

from carbon.jax_exam_v3.contract_v3 import ComponentSpec, ContractV3Refused

INPUT_NAMES: tuple[str, ...] = (
    "cycloid_pitch_radius_mm",
    "disc_face_width_mm",
    "pin_roller_radius_mm",
    "profile_modification_um",
    "eccentricity_ratio",
    "pin_pitch_error_um",
    "transmitted_torque_nm",
    "input_speed_rpm",
    "shock_overload_factor",
    "housing_bulk_temp_c",
    "lube_base_viscosity_cst",
    "pressure_viscosity_gpa_inv",
    "composite_roughness_um",
    "eccentric_bearing_clearance_um",
    "overturning_tilt_arcmin",
    "housing_radial_stiffness_gn_m",
    "inlet_meniscus_fill_frac",
    "steel_lube_class_disc",
)

OUTPUT_NAMES: tuple[str, ...] = (
    "peak_ehd_pressure_gpa",
    "min_film_thickness_um",
    "lambda_lubrication_ratio",
    "asperity_load_share_frac",
    "flash_contact_peak_temp_c",
    "subsurface_octahedral_shear_mpa",
    "l10_contact_fatigue_khours",
    "shock_impact_survival_margin",
    "zero_backlash_torque_ripple_pct",
    "torsional_stiffness_knm_per_rad",
    "ehd_churning_power_loss_w",
    "qdeim_pin1_drive_flange_temp_c",
    "qdeim_pin2_nondrive_flange_temp_c",
    "qdeim_pin3_ring_strain_ue",
    "qdeim_pin4_mesh_accel_mps2",
    "housing_thermal_dipole_c",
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
    rng = np.random.default_rng(1313)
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

    tq_lo, tq_hi = base.copy(), base.copy()
    tq_lo[:, 6] = 60.0
    tq_hi[:, 6] = 440.0

    sk_lo, sk_hi = base.copy(), base.copy()
    sk_lo[:, 8] = 1.5
    sk_hi[:, 8] = 3.6

    sp_lo, sp_hi = base.copy(), base.copy()
    sp_lo[:, 7] = 500.0
    sp_hi[:, 7] = 3800.0

    vi_lo, vi_hi = base.copy(), base.copy()
    vi_lo[:, 10] = 24.0
    vi_hi[:, 10] = 160.0

    rq_lo, rq_hi = base.copy(), base.copy()
    rq_lo[:, 12] = 0.10
    rq_hi[:, 12] = 0.50

    mn_lo, mn_hi = base.copy(), base.copy()
    mn_lo[:, 16] = 0.35
    mn_hi[:, 16] = 0.92

    tb_lo, tb_hi = base.copy(), base.copy()
    tb_lo[:, 9] = 30.0
    tb_hi[:, 9] = 88.0

    tl_lo, tl_hi = base.copy(), base.copy()
    tl_lo[:, 14] = 0.2
    tl_hi[:, 14] = 4.0

    pe_lo, pe_hi = base.copy(), base.copy()
    pe_lo[:, 5] = 2.0
    pe_hi[:, 5] = 16.0

    kh_lo, kh_hi = base.copy(), base.copy()
    kh_lo[:, 15] = 0.55
    kh_hi[:, 15] = 2.5

    x_all = np.concatenate(
        [
            base,
            tq_lo,
            tq_hi,
            sk_lo,
            sk_hi,
            sp_lo,
            sp_hi,
            vi_lo,
            vi_hi,
            rq_lo,
            rq_hi,
            mn_lo,
            mn_hi,
            tb_lo,
            tb_hi,
            tl_lo,
            tl_hi,
            pe_lo,
            pe_hi,
            kh_lo,
            kh_hi,
        ],
        axis=0,
    )
    y_all, _ = model.predict_batched(x_all)
    if y_all.shape[1] != len(OUTPUT_NAMES) or not np.all(np.isfinite(y_all)):
        raise ContractV3Refused("v3_nonfinite_output", "cycloidal10_nonfinite")

    if np.any(y_all[:, [0, 1, 2, 5, 6, 7, 8, 9, 10, 13, 14]] <= 0.0):
        raise ContractV3Refused("v3_refused", "cycloidal10_positivity_bounds")
    if np.any(y_all[:, 3] <= 0.0) or np.any(y_all[:, 3] >= 1.0):
        raise ContractV3Refused("v3_refused", "cycloidal10_asperity_fraction_bounds")
    if (
        np.any(y_all[:, 4] <= x_all[:, 9])
        or np.any(y_all[:, 4] <= 20.0)
        or np.any(y_all[:, 11] <= 20.0)
        or np.any(y_all[:, 12] <= 20.0)
    ):
        raise ContractV3Refused("v3_refused", "cycloidal10_temperature_bounds")

    y_tql, y_tqh = y_all[n : 2 * n], y_all[2 * n : 3 * n]
    y_skl, y_skh = y_all[3 * n : 4 * n], y_all[4 * n : 5 * n]
    y_spl, y_sph = y_all[5 * n : 6 * n], y_all[6 * n : 7 * n]
    y_vil, y_vih = y_all[7 * n : 8 * n], y_all[8 * n : 9 * n]
    y_rql, y_rqh = y_all[9 * n : 10 * n], y_all[10 * n : 11 * n]
    y_mnl, y_mnh = y_all[11 * n : 12 * n], y_all[12 * n : 13 * n]
    y_tbl, y_tbh = y_all[13 * n : 14 * n], y_all[14 * n : 15 * n]
    y_tll, y_tlh = y_all[15 * n : 16 * n], y_all[16 * n : 17 * n]
    y_pel, y_peh = y_all[17 * n : 18 * n], y_all[18 * n : 19 * n]
    y_khl, y_khh = y_all[19 * n : 20 * n], y_all[20 * n : 21 * n]

    if (
        np.any(y_tqh[:, 0] <= y_tql[:, 0])
        or np.any(y_tqh[:, 5] <= y_tql[:, 5])
        or np.any(y_tqh[:, 4] <= y_tql[:, 4])
        or np.any(y_tqh[:, 13] <= y_tql[:, 13])
        or np.any(y_tqh[:, 6] >= y_tql[:, 6])
        or np.any(y_tqh[:, 7] >= y_tql[:, 7])
    ):
        raise ContractV3Refused("v3_refused", "cycloidal10_torque_fatigue_shock_law")

    if (
        np.any(y_skh[:, 0] <= y_skl[:, 0])
        or np.any(y_skh[:, 5] <= y_skl[:, 5])
        or np.any(y_skh[:, 4] <= y_skl[:, 4])
        or np.any(y_skh[:, 13] <= y_skl[:, 13])
        or np.any(y_skh[:, 6] >= y_skl[:, 6])
        or np.any(y_skh[:, 7] >= y_skl[:, 7])
    ):
        raise ContractV3Refused("v3_refused", "cycloidal10_shock_overload_law")

    if (
        np.any(y_sph[:, 1] <= y_spl[:, 1])
        or np.any(y_sph[:, 2] <= y_spl[:, 2])
        or np.any(y_sph[:, 3] >= y_spl[:, 3])
    ):
        raise ContractV3Refused("v3_refused", "cycloidal10_speed_entrainment_ehd_law")

    if (
        np.any(y_vih[:, 1] <= y_vil[:, 1])
        or np.any(y_vih[:, 2] <= y_vil[:, 2])
        or np.any(y_vih[:, 3] >= y_vil[:, 3])
    ):
        raise ContractV3Refused("v3_refused", "cycloidal10_viscosity_film_ehd_law")

    if (
        np.any(y_rqh[:, 2] >= y_rql[:, 2])
        or np.any(y_rqh[:, 6] >= y_rql[:, 6])
        or np.any(y_rqh[:, 3] <= y_rql[:, 3])
    ):
        raise ContractV3Refused(
            "v3_refused", "cycloidal10_roughness_mixed_lubrication_law"
        )

    if (
        np.any(y_mnh[:, 1] <= y_mnl[:, 1])
        or np.any(y_mnh[:, 2] <= y_mnl[:, 2])
        or np.any(y_mnl[:, 3] <= y_mnh[:, 3])
        or np.any(y_mnl[:, 4] <= y_mnh[:, 4])
    ):
        raise ContractV3Refused("v3_refused", "cycloidal10_meniscus_starvation_law")

    if (
        np.any(y_tbh[:, 11] <= y_tbl[:, 11])
        or np.any(y_tbh[:, 12] <= y_tbl[:, 12])
        or np.any(y_tbh[:, 4] <= y_tbl[:, 4])
        or np.any(y_tbh[:, 1] >= y_tbl[:, 1])
    ):
        raise ContractV3Refused("v3_refused", "cycloidal10_housing_bulk_thermal_law")

    if np.any(y_tlh[:, 0] <= y_tll[:, 0]) or np.any(y_tlh[:, 5] <= y_tll[:, 5]):
        raise ContractV3Refused("v3_refused", "cycloidal10_overturning_tilt_edge_law")

    if np.any(y_peh[:, 8] <= y_pel[:, 8]):
        raise ContractV3Refused("v3_refused", "cycloidal10_pin_pitch_error_ripple_law")

    if np.any(y_khh[:, 9] <= y_khl[:, 9]):
        raise ContractV3Refused(
            "v3_refused", "cycloidal10_housing_stiffness_torsion_law"
        )

    return {
        "min_torque_pressure_gain_gpa": float(np.min(y_tqh[:, 0] - y_tql[:, 0])),
        "min_speed_film_gain_um": float(np.min(y_sph[:, 1] - y_spl[:, 1])),
        "min_starvation_temp_rise_c": float(np.min(y_mnl[:, 4] - y_mnh[:, 4])),
        "min_stiffness_torsion_gain_knm_rad": float(np.min(y_khh[:, 9] - y_khl[:, 9])),
    }
