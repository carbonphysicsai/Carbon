"""Physical law check plugin for `coupled_actuator_nextstate_twin` v1.1."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from carbon.jax_exam_v3.contract_v3 import ContractV3Refused, StateSpaceSpec

# Output indices in Actuator Twin 1.1:
# 0: theta_out_rad
# 1: omega_r_rad_s
# 2: T_endwinding_rtd_C
# 3: T_housing_ntc_C
# 4: notch_strain_ue
# 5: tip_accel_mps2
# 6: torque_out_nm
# 7: v_emf_bus_V
IDX_THETA_OUT = 0
IDX_OMEGA_R = 1
IDX_T_END = 2
IDX_T_HOUS = 3
IDX_STRAIN = 4
IDX_ACCEL = 5
IDX_TORQUE = 6
IDX_VBUS = 7


def _clip_to_bounds(
    arr: np.ndarray, bounds: tuple[tuple[float, float], ...]
) -> np.ndarray:
    out = np.asarray(arr, dtype=np.float64).copy()
    for j, (lo, hi) in enumerate(bounds):
        out[..., j] = np.clip(out[..., j], lo, hi)
    return out


def _build_law_probes(
    spec: StateSpaceSpec,
    th_arr: np.ndarray | None,
    ob_arr: np.ndarray | None,
    n_base: int = 16,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Build N = 4 * n_base = 64 deterministic physics probe inputs."""
    rng = np.random.Generator(np.random.PCG64(11032026))
    horizon = int(spec.horizon)

    if th_arr is not None and len(th_arr) >= 1:
        idx = np.arange(n_base) % len(th_arr)
        th_base = _clip_to_bounds(
            np.asarray(th_arr[idx], dtype=np.float64), spec.theta_bounds
        )
        # Keep geometric parameters within clean physical interior if auditor passed scaled edge
        for j, (lo, hi) in enumerate(spec.theta_bounds):
            span = hi - lo
            th_base[:, j] = np.clip(th_base[:, j], lo + 0.05 * span, hi - 0.05 * span)
    else:
        th_base = np.empty((n_base, spec.d_theta), dtype=np.float64)
        for j, (lo, hi) in enumerate(spec.theta_bounds):
            span = hi - lo
            th_base[:, j] = rng.uniform(lo + 0.15 * span, hi - 0.15 * span, size=n_base)

    # Controlled quiescent starting obs_0 inside spec.obs0_bounds (and compatible with ob_arr ambient if available)
    t_amb = 35.0
    if ob_arr is not None and len(ob_arr) >= 1:
        t_amb = float(np.clip(np.median(ob_arr[:, 3]), 22.0, 55.0))
    ob_base = np.zeros((n_base, spec.d_obs0), dtype=np.float64)
    ob_base[:, 0] = rng.uniform(-0.2, 0.2, size=n_base)  # theta_out_0
    ob_base[:, 1] = 0.0  # omega_r_0 = 0 for clean polarity/passivity
    ob_base[:, 2] = t_amb  # T_endwinding_rtd_0
    ob_base[:, 3] = t_amb  # T_housing_ntc_0
    ob_base[:, 4] = 0.0  # torque_out_0
    ob_base = _clip_to_bounds(ob_base, spec.obs0_bounds)

    # 4 blocks of n_base=16 -> N = 64 total trajectories:
    # Block 0 [0:16]:   Quiescent / passivity (i_d=0, i_q=0, T_cool=t_amb, tau_load=0)
    # Block 1 [16:32]:  High-|i_q| heating & positive drive (i_d=-8, i_q=+32, T_cool=t_amb, tau_load=0)
    # Block 2 [32:48]:  Positive torque/velocity polarity (i_d=-4, i_q=+22, T_cool=t_amb, tau_load=0)
    # Block 3 [48:64]:  Negative mirror polarity (i_d=-4, i_q=-22, T_cool=t_amb, tau_load=0)
    us_0 = np.zeros((n_base, horizon, spec.d_u), dtype=np.float64)
    us_0[:, :, 2] = t_amb

    us_1 = np.zeros((n_base, horizon, spec.d_u), dtype=np.float64)
    us_1[:, :, 0] = -8.0
    us_1[:, :, 1] = 32.0
    us_1[:, :, 2] = t_amb

    us_2 = np.zeros((n_base, horizon, spec.d_u), dtype=np.float64)
    us_2[:, :, 0] = -4.0
    us_2[:, :, 1] = 22.0
    us_2[:, :, 2] = t_amb

    us_3 = np.zeros((n_base, horizon, spec.d_u), dtype=np.float64)
    us_3[:, :, 0] = -4.0
    us_3[:, :, 1] = -22.0
    us_3[:, :, 2] = t_amb

    th_all = np.concatenate([th_base, th_base, th_base, th_base], axis=0)
    ob_all = np.concatenate([ob_base, ob_base, ob_base, ob_base], axis=0)
    us_all = np.concatenate([us_0, us_1, us_2, us_3], axis=0)
    us_all = _clip_to_bounds(us_all, spec.u_bounds)
    return th_all, ob_all, us_all


def check_actuator_laws_v3(
    spec: StateSpaceSpec,
    model: Any,
    th_arr: np.ndarray | None = None,
    ob_arr: np.ndarray | None = None,
) -> dict[str, float]:
    """Verify physical invariants across N=64 continuum actuator probes."""
    n_base = 16
    th_all, ob_all, us_all = _build_law_probes(spec, th_arr, ob_arr, n_base=n_base)

    y_pred, _ = model.predict_batched((th_all, ob_all, us_all))
    y_arr = np.asarray(y_pred, dtype=np.float64)
    expected_shape = (4 * n_base, int(spec.horizon), int(spec.d_y))
    if y_arr.shape != expected_shape or not np.all(np.isfinite(y_arr)):
        raise ContractV3Refused(
            "law_nonfinite_or_shape", f"shape={y_arr.shape} expected={expected_shape}"
        )

    y_quies = y_arr[0:n_base]
    y_heat = y_arr[n_base : 2 * n_base]
    y_pos = y_arr[2 * n_base : 3 * n_base]
    y_neg = y_arr[3 * n_base : 4 * n_base]

    # 1. Passivity / Quiescent Stability (zero current & zero load from rest stays quiescent)
    quies_max_omega = float(np.max(np.abs(y_quies[:, :, IDX_OMEGA_R])))
    quies_max_torque = float(np.max(np.abs(y_quies[:, :, IDX_TORQUE])))
    quies_max_dtheta = float(
        np.max(np.abs(y_quies[:, -1, IDX_THETA_OUT] - ob_all[0:n_base, 0]))
    )
    if quies_max_omega > 25.0 or quies_max_torque > 12.0 or quies_max_dtheta > 2.5:
        raise ContractV3Refused(
            "law_passivity_violated",
            f"quies_omega={quies_max_omega:.3f} quies_tq={quies_max_torque:.3f} quies_dth={quies_max_dtheta:.3f}",
        )

    # 2. Monotonic thermal rise under sustained |i_q| relative to zero-drive baseline
    d_t_end_diff = float(np.mean(y_heat[:, -1, IDX_T_END] - y_quies[:, -1, IDX_T_END]))
    d_t_end_self = float(np.mean(y_heat[:, -1, IDX_T_END] - y_heat[:, 0, IDX_T_END]))
    d_t_hous_diff = float(
        np.mean(y_heat[:, -1, IDX_T_HOUS] - y_quies[:, -1, IDX_T_HOUS])
    )
    if d_t_end_diff < 0.50 or d_t_end_self < 0.25 or d_t_hous_diff < 0.02:
        raise ContractV3Refused(
            "law_thermal_monotonicity",
            f"dT_end_diff={d_t_end_diff:.3f} dT_end_self={d_t_end_self:.3f} dT_hous_diff={d_t_hous_diff:.3f}",
        )

    # 3. Torque and velocity sign consistency under +i_q vs -i_q
    mean_tq_pos = float(np.mean(y_pos[:, :, IDX_TORQUE]))
    mean_tq_neg = float(np.mean(y_neg[:, :, IDX_TORQUE]))
    tq_polarity_gap = mean_tq_pos - mean_tq_neg

    mean_om_pos = float(np.mean(y_pos[:, -10:, IDX_OMEGA_R]))
    mean_om_neg = float(np.mean(y_neg[:, -10:, IDX_OMEGA_R]))
    om_polarity_gap = mean_om_pos - mean_om_neg

    if mean_tq_pos <= 0.5 or mean_tq_neg >= -0.5 or tq_polarity_gap <= 2.0:
        raise ContractV3Refused(
            "law_torque_polarity",
            f"tq_pos={mean_tq_pos:.3f} tq_neg={mean_tq_neg:.3f}",
        )
    if mean_om_pos <= 2.0 or mean_om_neg >= -2.0 or om_polarity_gap <= 10.0:
        raise ContractV3Refused(
            "law_velocity_polarity",
            f"om_pos={mean_om_pos:.3f} om_neg={mean_om_neg:.3f}",
        )

    # 4. Strain, EMF & bounded kinematic consistency (dtheta_out/dt vs omega_r / qdd_gear_ratio)
    strain_active = float(np.mean(np.abs(y_heat[:, :, IDX_STRAIN])))
    strain_quies = float(np.mean(np.abs(y_quies[:, :, IDX_STRAIN])))
    vbus_active = float(np.mean(np.abs(y_heat[:, :, IDX_VBUS])))
    if strain_active <= strain_quies + 1.0 or vbus_active <= 1.0:
        raise ContractV3Refused(
            "law_mechanical_emf_response",
            f"strain_act={strain_active:.3f} strain_q={strain_quies:.3f} vbus={vbus_active:.3f}",
        )

    dt_frame = float(getattr(spec, "dt_s", 0.1))
    n_g = th_all[:, 6:7]  # (64, 1)
    dtheta_dt = (y_arr[:, 1:, IDX_THETA_OUT] - y_arr[:, :-1, IDX_THETA_OUT]) / dt_frame
    omega_out_mid = 0.5 * (y_arr[:, 1:, IDX_OMEGA_R] + y_arr[:, :-1, IDX_OMEGA_R]) / n_g
    kin_rms_err = float(np.sqrt(np.mean((dtheta_dt - omega_out_mid) ** 2)))
    if not math.isfinite(kin_rms_err) or kin_rms_err > 12.0:
        raise ContractV3Refused(
            "law_kinematic_inconsistency",
            f"kin_rms_err={kin_rms_err:.3f} rad/s",
        )

    return {
        "n_probes": float(4 * n_base),
        "quies_max_omega": quies_max_omega,
        "dT_end_diff": d_t_end_diff,
        "dT_hous_diff": d_t_hous_diff,
        "tq_polarity_gap": tq_polarity_gap,
        "om_polarity_gap": om_polarity_gap,
        "strain_ratio": strain_active / max(strain_quies, 1e-6),
        "vbus_active": vbus_active,
        "kin_rms_err": kin_rms_err,
    }
