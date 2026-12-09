"""Coupled Actuator Next-State Twin 1.0 Carbon-JAX v3 plugin: Tier 3 N=64 off-bank dynamic laws."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from carbon.jax_exam_v3.contract_v3 import ContractV3Refused, StateSpaceSpec

_ALLOY_E_MPA = (68260.0, 199950.0, 110320.0)


def _probe_obs0(theta: np.ndarray, omega_rpm_0: float, u0: np.ndarray) -> np.ndarray:
    """Self-contained kinematic/thermal t=0 sensor probe (zero truth-solver import)."""
    length_mm, width_mm, t_mm, hr_mm, tr_mm = (float(theta[k]) for k in (7, 8, 9, 10, 11))
    alloy_idx = int(np.clip(round(float(theta[14])), 0, 2))
    rc = 2.0 if round(float(theta[15])) <= 2 else 3.0
    e_mpa = _ALLOY_E_MPA[alloy_idx]
    a_p, a_r = width_mm * t_mm, rc * tr_mm * hr_mm
    z_na = (a_p * (0.5 * t_mm) + a_r * (t_mm + 0.5 * hr_mm)) / max(a_p + a_r, 1e-6)
    i_yy = (width_mm * t_mm**3) / 12.0 + a_p * (z_na - 0.5 * t_mm) ** 2 + rc * (tr_mm * hr_mm**3) / 12.0 + a_r * (t_mm + 0.5 * hr_mm - z_na) ** 2
    t_h_0, j_0, tau_ext_0, load_ang_0 = float(u0[4]), float(u0[0]), float(u0[2]), math.radians(float(u0[3]))
    t_w_0 = t_h_0 + 0.04 * (j_0**2) + 0.001 * abs(omega_rpm_0)
    t_ntc_0 = 0.68 * t_w_0 + 0.32 * t_h_0
    f_stat = (tau_ext_0 / 0.12) * (math.cos(load_ang_0) + 0.35 * math.sin(load_ang_0))
    arm = 0.72 * length_mm
    g1_0 = (arm * (-z_na) / max(e_mpa * i_yy, 1e-6)) * f_stat
    g2_0 = (arm * (t_mm + hr_mm - z_na) / max(e_mpa * i_yy, 1e-6)) * f_stat
    return np.array([omega_rpm_0, t_ntc_0, t_h_0, g1_0, g2_0], dtype=np.float64)


def _synthetic_actuator_64(spec: StateSpaceSpec) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Generate 64 off-bank valid (theta, obs_0, u_seq) probes deterministically."""
    rng = np.random.default_rng(10101)
    n = 64
    h = spec.horizon
    th_arr = np.zeros((n, spec.d_theta), dtype=spec.np_dtype)
    for j in range(spec.d_theta):
        lo, hi = spec.theta_bounds[j]
        pad = 0.08 * (hi - lo)
        th_arr[:, j] = rng.uniform(lo + pad, hi - pad, size=n).astype(spec.np_dtype)
    for i in range(n):
        th_arr[i, 12] = min(float(th_arr[i, 12]), 0.30 * float(th_arr[i, 7]))
        th_arr[i, 13] = min(float(th_arr[i, 13]), 0.45 * float(th_arr[i, 9]))
        th_arr[i, 14] = float(i % 3)
        th_arr[i, 15] = float(2 + (i % 2))

    us_arr = np.zeros((n, h, spec.d_u), dtype=spec.np_dtype)
    ob_arr = np.zeros((n, spec.d_obs0), dtype=spec.np_dtype)
    t_grid = np.linspace(0.0, 1.0, h)
    for i in range(n):
        us_arr[i, :, 0] = rng.uniform(3.0, 12.0) + 1.0 * np.sin(2.0 * np.pi * t_grid)
        us_arr[i, :, 1] = rng.uniform(0.0, 30.0)
        us_arr[i, :, 2] = rng.uniform(-5.0, 5.0)
        us_arr[i, :, 3] = rng.uniform(5.0, 35.0)
        us_arr[i, :, 4] = rng.uniform(30.0, 60.0)
        omega_0 = float(rng.uniform(500.0, 3500.0))
        ob_arr[i] = _probe_obs0(th_arr[i], omega_0, us_arr[i, 0])
    return th_arr, ob_arr, us_arr


def check_actuator_laws_v3(
    spec: StateSpaceSpec,
    model: Any,
    _th_arr: np.ndarray | None = None,
    _ob_arr: np.ndarray | None = None,
) -> dict[str, float]:
    """Enforce Tier-3 N=64 off-bank physical laws for `coupled-actuator-nextstate-twin` 1.0."""
    th_b, ob_b, us_b = _synthetic_actuator_64(spec)
    n = len(th_b)

    # 1. Zero-drive passive decay
    us_zero = us_b.copy()
    us_zero[:, :, 0] = 0.0
    us_zero[:, :, 2] = 0.0
    us_zero[:, :, 4] = 35.0
    ob_zero = ob_b.copy()
    ob_zero[:, 1] = 35.0
    ob_zero[:, 2] = 35.0

    # 2. j_cmd = 0, gamma = 0 vs gamma = 35 invariance
    us_j0_g0 = us_b.copy()
    us_j0_g0[:, :, 0] = 0.0
    us_j0_g0[:, :, 1] = 0.0
    us_j0_g35 = us_j0_g0.copy()
    us_j0_g35[:, :, 1] = 35.0

    # 3. Current-to-torque & copper heating monotonicity (gamma = 0)
    us_j2 = us_b.copy()
    us_j2[:, :, 0] = 2.0
    us_j2[:, :, 1] = 0.0
    us_j16 = us_b.copy()
    us_j16[:, :, 0] = 16.0
    us_j16[:, :, 1] = 0.0

    # 4. Thermal + field-weakening demag monotonicity (cool + gamma=0 vs hot + gamma=40)
    us_cool_q = us_b.copy()
    us_cool_q[:, :, 0] = 10.0
    us_cool_q[:, :, 1] = 0.0
    us_cool_q[:, :, 4] = 25.0
    ob_cool = ob_b.copy()
    ob_cool[:, 1] = 26.0
    ob_cool[:, 2] = 25.0

    us_hot_fw = us_b.copy()
    us_hot_fw[:, :, 0] = 10.0
    us_hot_fw[:, :, 1] = 40.0
    us_hot_fw[:, :, 4] = 85.0
    ob_hot = ob_b.copy()
    ob_hot[:, 1] = 88.0
    ob_hot[:, 2] = 85.0

    # 5. Alloy stiffness compliance ordering (6061 Al vs 4130 Steel on identical geometry & drive)
    th_al = th_b.copy()
    th_al[:, 14] = 0.0
    th_st = th_b.copy()
    th_st[:, 14] = 1.0
    us_load = us_b.copy()
    us_load[:, :, 0] = 10.0
    us_load[:, :, 2] = 6.0

    th_all = np.concatenate([th_b, th_b, th_b, th_b, th_b, th_b, th_b, th_b, th_al, th_st], axis=0)
    ob_all = np.concatenate([ob_b, ob_zero, ob_b, ob_b, ob_b, ob_b, ob_cool, ob_hot, ob_b, ob_b], axis=0)
    us_all = np.concatenate([us_b, us_zero, us_j0_g0, us_j0_g35, us_j2, us_j16, us_cool_q, us_hot_fw, us_load, us_load], axis=0)

    y_all, _ = model.predict_batched((th_all, ob_all, us_all))
    if not np.all(np.isfinite(y_all)):
        raise ContractV3Refused("v3_physics_law_actuator_nonfinite")

    sl = [y_all[k * n : (k + 1) * n] for k in range(10)]
    _yb, yz, y_j0g0, y_j0g35, y_j2, y_j16, y_cool, y_hot, y_al, y_st = sl

    # Non-negative dynamic tip displacement & fillet VM stress
    min_disp = float(np.min(y_all[:, :, 5]))
    min_vm = float(np.min(y_all[:, :, 6]))
    if min_disp < -1e-6:
        raise ContractV3Refused("v3_physics_law_actuator_negative_disp", f"{min_disp:.3e}")
    if min_vm < -1e-6:
        raise ContractV3Refused("v3_physics_law_actuator_negative_stress", f"{min_vm:.3e}")

    # Thermal hierarchy: peak winding & magnet temps >= min(housing_temp_c) - 0.5
    h_min = np.min(us_all[:, :, 4], axis=1, keepdims=True)
    min_tw_margin = float(np.min(y_all[:, :, 2] - h_min))
    min_tm_margin = float(np.min(y_all[:, :, 3] - h_min))
    if min_tw_margin < -0.5:
        raise ContractV3Refused("v3_physics_law_actuator_winding_below_housing", f"{min_tw_margin:.3f}")
    if min_tm_margin < -0.5:
        raise ContractV3Refused("v3_physics_law_actuator_magnet_below_housing", f"{min_tm_margin:.3f}")

    # Zero-drive dissipative passivity
    omega_end = np.abs(yz[:, -1, 1])
    omega_init = np.abs(ob_zero[:, 0])
    if np.any(omega_end > omega_init + 50.0) or np.any(omega_end > 7000.0):
        raise ContractV3Refused("v3_physics_law_actuator_zero_drive_passivity", "omega_unbounded")
    if np.any(yz[:, -1, 2] > np.maximum(ob_zero[:, 1], 35.0) + 15.0):
        raise ContractV3Refused("v3_physics_law_actuator_zero_drive_passivity", "thermal_unbounded")
    if np.any(np.mean(yz[:, -10:, 5], axis=1) > np.mean(yz[:, :10, 5], axis=1) + 0.05):
        raise ContractV3Refused("v3_physics_law_actuator_zero_drive_passivity", "disp_not_dissipative")

    # j_cmd = 0 exact gamma_deg invariance on torque_mean_nm (0) & t_winding_peak_c (2)
    inv_tq = float(np.max(np.abs(y_j0g0[:, :, 0] - y_j0g35[:, :, 0])))
    inv_tw = float(np.max(np.abs(y_j0g0[:, :, 2] - y_j0g35[:, :, 2])))
    if inv_tq > 1e-5 or inv_tw > 1e-5:
        raise ContractV3Refused(
            "v3_physics_law_actuator_zero_j_gamma_invariance",
            f"tq={inv_tq:.2e},tw={inv_tw:.2e}",
        )

    # Current-to-torque & copper-heating monotonicity
    tq_diff = y_j16[:, :, 0].mean(axis=1) - y_j2[:, :, 0].mean(axis=1)
    if np.any(tq_diff <= 0.0):
        raise ContractV3Refused("v3_physics_law_actuator_j_torque_monotonicity", f"min={float(np.min(tq_diff)):.3e}")
    tw_diff = y_j16[:, -10:, 2].mean(axis=1) - y_j2[:, -10:, 2].mean(axis=1)
    if np.any(tw_diff <= 0.0):
        raise ContractV3Refused("v3_physics_law_actuator_copper_heating", f"min={float(np.min(tw_diff)):.3e}")

    # Thermal + field-weakening demag monotonicity (hot + fw strictly lowers B5)
    b5_delta = y_cool[:, -1, 4] - y_hot[:, -1, 4]
    if np.any(b5_delta <= 0.0):
        raise ContractV3Refused("v3_physics_law_actuator_demag_monotonicity", f"min={float(np.min(b5_delta)):.3e}")

    # Alloy stiffness compliance ordering: 4130 steel < 6061 aluminum tip_dynamic_disp_mm
    disp_al = np.mean(y_al[:, :, 5], axis=1)
    disp_st = np.mean(y_st[:, :, 5], axis=1)
    if np.any(disp_st >= disp_al):
        raise ContractV3Refused(
            "v3_physics_law_actuator_alloy_stiffness",
            f"max(st-al)={float(np.max(disp_st - disp_al)):.3e}",
        )

    return {
        "max_zero_j_gamma_torque_delta": inv_tq,
        "max_zero_j_gamma_tw_delta": inv_tw,
        "min_j_torque_gain_nm": float(np.min(tq_diff)),
        "min_j_copper_heat_c": float(np.min(tw_diff)),
        "min_demag_b5_drop_t": float(np.min(b5_delta)),
        "min_al_minus_steel_disp_mm": float(np.min(disp_al - disp_st)),
        "min_disp_mm": min_disp,
        "min_vm_mpa": min_vm,
    }
