"""Cold-Plate 1.1 Carbon-JAX v3 plugin: Tier-3 N=64 off-bank 3D thermal-hydraulic, passivity & preload bow laws."""

from __future__ import annotations

from typing import Any

import numpy as np
from carbon.jax_exam_v3.contract_v3 import ContractV3Refused, StateSpaceSpec


def _synthetic_coldplate11_64(
    spec: StateSpaceSpec,
    theta_seed: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Generate N=64 box-covering dynamic probes (theta, obs_0, u_seq) for Cold-Plate 1.1."""
    rng = np.random.default_rng(20111)
    n = 64
    h = spec.horizon
    th = np.zeros((n, spec.d_theta), dtype=spec.np_dtype)
    for j in range(spec.d_theta):
        if j == 7:
            th[:, j] = np.asarray([float(i % 2) for i in range(n)], dtype=spec.np_dtype)
        else:
            lo, hi = spec.theta_bounds[j]
            th[:, j] = rng.uniform(lo, hi, size=n).astype(spec.np_dtype)

    if theta_seed is not None and len(theta_seed) >= 1:
        k = min(8, len(theta_seed))
        th[:k] = np.asarray(theta_seed[:k], dtype=spec.np_dtype)

    u = np.zeros((n, h, spec.d_u), dtype=spec.np_dtype)
    u[:, :, 0] = rng.uniform(1.0, 4.2, size=(n, 1)).astype(spec.np_dtype)
    u[:, :, 1] = rng.uniform(26.0, 40.0, size=(n, 1)).astype(spec.np_dtype)
    for r in range(4):
        u[:, :, 2 + r] = rng.uniform(15.0, 120.0, size=(n, 1)).astype(spec.np_dtype)

    ob = np.zeros((n, spec.d_obs0), dtype=spec.np_dtype)
    p_tot = np.sum(u[:, 0, 2:6], axis=1)
    ob[:, 0] = u[:, 0, 1] + 0.04 * p_tot
    ob[:, 1] = u[:, 0, 1]
    ob[:, 2] = u[:, 0, 1] + 0.015 * p_tot / np.maximum(u[:, 0, 0], 0.5)
    ob[:, 3] = 5.0 * (u[:, 0, 0] ** 1.5)
    ob[:, 4] = p_tot
    return th, ob, u


def check_coldplate11_laws_v3(
    spec: StateSpaceSpec,
    model: Any,
    theta_arr: np.ndarray,
    _obs0_arr: np.ndarray,
) -> dict[str, float]:
    """Enforce Tier-3 off-bank Cold-Plate 1.1 physical laws over N=64 dynamic trajectories."""
    th_base, ob_base, u_base = _synthetic_coldplate11_64(spec, theta_arr)
    n = len(th_base)

    # 1. Idle / zero-power dissipative relaxation probe (85 C hot start -> 2 W/rail, 30 C inlet)
    ob_idle = ob_base.copy()
    ob_idle[:, 0] = 85.0
    ob_idle[:, 1] = 30.0
    ob_idle[:, 2] = 32.0
    ob_idle[:, 4] = 8.0
    u_idle = u_base.copy()
    u_idle[:, :, 0] = 2.5
    u_idle[:, :, 1] = 30.0
    u_idle[:, :, 2:6] = 2.0

    # 2. Flow monotonicity probes (1.0 LPM vs 4.0 LPM at fixed 60 W/rail)
    u_flo, u_fhi = u_base.copy(), u_base.copy()
    u_flo[:, :, 0] = 1.0
    u_fhi[:, :, 0] = 4.0
    u_flo[:, :, 1] = u_fhi[:, :, 1] = 32.0
    u_flo[:, :, 2:6] = u_fhi[:, :, 2:6] = 60.0
    ob_f = ob_base.copy()
    ob_f[:, 0] = 42.0
    ob_f[:, 1] = 32.0
    ob_f[:, 4] = 240.0

    # 3. Rail-power heating monotonicity probes (5 W/rail vs 120 W/rail)
    u_plo, u_phi = u_base.copy(), u_base.copy()
    u_plo[:, :, 0] = u_phi[:, :, 0] = 2.5
    u_plo[:, :, 1] = u_phi[:, :, 1] = 32.0
    u_plo[:, :, 2:6] = 5.0
    u_phi[:, :, 2:6] = 120.0

    # 4. Split-flow topology hydraulic drop probes (split=0 vs split=1 on identical geometry/flow)
    th_s0, th_s1 = th_base.copy(), th_base.copy()
    th_s0[:, 7] = 0.0
    th_s1[:, 7] = 1.0

    # 5. Bolt-preload TIM bow law (preload = 170 N vs 600 N at high heat flux 110 W/rail)
    th_plo, th_phi = th_base.copy(), th_base.copy()
    th_plo[:, 8] = 170.0
    th_phi[:, 8] = 600.0
    u_bow = u_base.copy()
    u_bow[:, :, 0] = 2.5
    u_bow[:, :, 1] = 34.0
    u_bow[:, :, 2:6] = 110.0
    ob_bow = ob_base.copy()
    ob_bow[:, 0] = 45.0
    ob_bow[:, 1] = 34.0
    ob_bow[:, 4] = 440.0

    th_cat = np.concatenate(
        [
            th_base,
            th_base,
            th_base,
            th_base,
            th_base,
            th_base,
            th_s0,
            th_s1,
            th_plo,
            th_phi,
        ],
        axis=0,
    )
    ob_cat = np.concatenate(
        [ob_base, ob_idle, ob_f, ob_f, ob_f, ob_f, ob_base, ob_base, ob_bow, ob_bow],
        axis=0,
    )
    u_cat = np.concatenate(
        [u_base, u_idle, u_flo, u_fhi, u_plo, u_phi, u_base, u_base, u_bow, u_bow],
        axis=0,
    )

    y_all, _ = model.predict_batched((th_cat, ob_cat, u_cat))
    if not np.all(np.isfinite(y_all)):
        raise ContractV3Refused("v3_physics_law_coldplate_nonfinite")

    sl = [y_all[k * n : (k + 1) * n] for k in range(10)]
    yb, y_idle, y_flo, y_fhi, y_plo, y_phi, y_s0, y_s1, y_b_lo, y_b_hi = sl

    # 1. Non-negativity: delta_p_kpa >= 0, p_leakage_w >= 0, dt_tim_bow_penalty_c >= 0
    if np.any(y_all[:, :, 4] < 0.0):
        raise ContractV3Refused("v3_physics_law_coldplate_negative_delta_p")
    if np.any(y_all[:, :, 5] < 0.0):
        raise ContractV3Refused("v3_physics_law_coldplate_negative_leakage")
    if np.any(y_all[:, :, 6] < 0.0):
        raise ContractV3Refused("v3_physics_law_coldplate_negative_bow_penalty")

    # 2. Thermal hierarchy: t_junction_peak_c >= t_die_mean_c - 1e-4 and >= min(inlet_c) - 0.5
    if np.any(y_all[:, :, 0] < y_all[:, :, 1] - 1e-4):
        raise ContractV3Refused("v3_physics_law_coldplate_peak_below_mean")
    min_inlet = np.min(u_cat[:, :, 1], axis=1, keepdims=True)
    if np.any(y_all[:, :, 0] < min_inlet - 0.5):
        raise ContractV3Refused("v3_physics_law_coldplate_peak_below_inlet")

    # 3. Zero-power idle passivity: bounded <= 165 C and strictly relaxes downward
    if np.any(np.max(y_idle[:, :, 0], axis=1) > 165.0):
        raise ContractV3Refused("v3_physics_law_coldplate_passivity_unbounded")
    if np.any(y_idle[:, -1, 0] >= y_idle[:, 0, 0] - 1.0):
        raise ContractV3Refused("v3_physics_law_coldplate_passivity_no_relaxation")

    # 4. Flow monotonicity: 4.0 vs 1.0 LPM increases delta_p, increases channel margin, lowers late t_outlet & t_peak
    if np.any(y_fhi[:, -1, 4] <= y_flo[:, -1, 4]):
        raise ContractV3Refused("v3_physics_law_coldplate_flow_delta_p_monotonicity")
    if np.any(y_fhi[:, -1, 2] <= y_flo[:, -1, 2]):
        raise ContractV3Refused("v3_physics_law_coldplate_flow_margin_monotonicity")
    if np.any(y_fhi[:, -1, 3] >= y_flo[:, -1, 3]):
        raise ContractV3Refused("v3_physics_law_coldplate_flow_outlet_cooling")
    if np.any(y_fhi[:, -1, 0] >= y_flo[:, -1, 0]):
        raise ContractV3Refused("v3_physics_law_coldplate_flow_junction_cooling")

    # 5. Power heating monotonicity: 120 vs 5 W/rail increases t_peak, t_outlet and lowers t_channel_margin_min_c
    if np.any(y_phi[:, -1, 0] <= y_plo[:, -1, 0]) or np.any(
        y_phi[:, -1, 3] <= y_plo[:, -1, 3]
    ):
        raise ContractV3Refused("v3_physics_law_coldplate_power_heating_monotonicity")
    if np.any(y_phi[:, -1, 2] >= y_plo[:, -1, 2]):
        raise ContractV3Refused("v3_physics_law_coldplate_power_margin_monotonicity")

    # 6. Split-flow hydraulic drop: split=1 < split=0 on delta_p_kpa
    if np.any(y_s1[:, -1, 4] >= y_s0[:, -1, 4]):
        raise ContractV3Refused("v3_physics_law_coldplate_split_flow_delta_p")

    # 7. Bolt-preload TIM bow law: 600 N yields strictly lower dt_tim_bow_penalty_c and t_junction_peak_c than 170 N
    if np.any(y_b_hi[:, -1, 6] >= y_b_lo[:, -1, 6]):
        raise ContractV3Refused("v3_physics_law_coldplate_preload_bow_penalty")
    if np.any(y_b_hi[:, -1, 0] >= y_b_lo[:, -1, 0]):
        raise ContractV3Refused("v3_physics_law_coldplate_preload_junction_cooling")

    return {
        "min_peak_minus_mean_c": float(np.min(yb[:, :, 0] - yb[:, :, 1])),
        "min_idle_decay_c": float(np.min(y_idle[:, 0, 0] - y_idle[:, -1, 0])),
        "min_flow_dp_gain_kpa": float(np.min(y_fhi[:, -1, 4] - y_flo[:, -1, 4])),
        "min_flow_margin_gain_c": float(np.min(y_fhi[:, -1, 2] - y_flo[:, -1, 2])),
        "min_flow_cooling_c": float(np.min(y_flo[:, -1, 0] - y_fhi[:, -1, 0])),
        "min_split_dp_saving_kpa": float(np.min(y_s0[:, -1, 4] - y_s1[:, -1, 4])),
        "min_preload_bow_saving_c": float(np.min(y_b_lo[:, -1, 6] - y_b_hi[:, -1, 6])),
        "min_preload_peak_saving_c": float(np.min(y_b_lo[:, -1, 0] - y_b_hi[:, -1, 0])),
    }
