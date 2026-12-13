"""Cold-Plate Twin 1.2 (`ai-coldplate-nextstate-twin` `1.2`, v3.2) pure-additive law plugin.

Enforces N=64 off-bank physical invariants across `d_theta = 12` (including bowed-TIM contact inputs
`theta[10] = r_contact_mm2_k_w` and `theta[11] = corner_liftoff_fraction`, matching the TIM contact quantities
from `package-warpage-tim-mechanics` `1.0`) and `d_y = 11` (`7` core thermal-hydraulic channels + `4` `Q-DEIM`
virtual sensor pins `t_qdeim_pin0_c`..`t_qdeim_pin3_c` at `y[7..10]`):
1. Positivity (`delta_p_kpa >= 0`, `p_leakage_w >= 0`, `dt_tim_bow_penalty_c >= 0`).
2. Flow cooling, pressure-drop & channel-margin monotonicity (`1.0 -> 4.5 LPM`).
3. 4-Rail power heating & channel-margin monotonicity (`8 -> 150 W/rail`).
4. Warpage TIM contact port monotonicity (`theta[10]` `8 -> 80 K*mm^2/W`, `theta[11]` `0.01 -> 0.30` raises `t_junction_peak_c` & `dt_tim_bow_penalty_c`).
5. `4`-pin `Q-DEIM` peak bound (`y[7..10] <= t_junction_peak_c + 1.0`).
"""

from __future__ import annotations

from typing import Any

import numpy as np

from carbon.jax_exam_v3.contract_v3 import ContractV3Refused, StateSpaceSpec


def _synthetic_coldplate12_64(
    spec: StateSpaceSpec,
    theta_seed: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(20112)
    n = 64
    h = int(spec.horizon)
    th = np.zeros((n, spec.d_theta), dtype=spec.np_dtype)
    for j in range(spec.d_theta):
        if j in spec.theta_disc_indices:
            th[:, j] = np.asarray([float(i % 2) for i in range(n)], dtype=spec.np_dtype)
        else:
            lo, hi = spec.theta_bounds[j]
            th[:, j] = rng.uniform(
                lo + 0.08 * (hi - lo), hi - 0.08 * (hi - lo), size=n
            ).astype(spec.np_dtype)

    if theta_seed is not None and len(theta_seed) >= 1:
        k = min(8, len(theta_seed))
        th[:k] = np.asarray(theta_seed[:k], dtype=spec.np_dtype)

    u = np.zeros((n, h, spec.d_u), dtype=spec.np_dtype)
    u[:, :, 0] = rng.uniform(1.1, 4.6, size=(n, 1)).astype(spec.np_dtype)
    u[:, :, 1] = rng.uniform(26.0, 40.0, size=(n, 1)).astype(spec.np_dtype)
    for r in range(4):
        u[:, :, 2 + r] = rng.uniform(18.0, 145.0, size=(n, 1)).astype(spec.np_dtype)

    ob = np.zeros((n, spec.d_obs0), dtype=spec.np_dtype)
    p_tot = np.sum(u[:, 0, 2:6], axis=1)
    ob[:, 0] = u[:, 0, 1] + 0.04 * p_tot
    ob[:, 1] = u[:, 0, 1]
    ob[:, 2] = u[:, 0, 1] + 0.015 * p_tot / np.maximum(u[:, 0, 0], 0.5)
    ob[:, 3] = 5.0 * (u[:, 0, 0] ** 1.5)
    ob[:, 4] = p_tot
    return th, ob, u


def _check_statespace_oob_margin(
    spec: StateSpaceSpec,
    model: Any,
    ob_ref: np.ndarray,
    u_ref: np.ndarray,
) -> None:
    margin = float(getattr(spec, "oob_nan_margin", 0.0) or 0.0)
    if margin <= 0.0:
        return
    floors = dict(getattr(spec, "oob_positivity_floors", ()) or ())
    disc = set(spec.theta_disc_indices)
    n_oob = 16
    rng = np.random.default_rng(201125)
    th_oob = np.zeros((n_oob, spec.d_theta), dtype=np.float64)
    cont_cols = [c for c in range(spec.d_theta) if c not in disc]
    nc = max(1, len(cont_cols))
    for d in disc:
        lo, hi = spec.theta_bounds[d]
        ch = np.arange(round(lo), round(hi) + 1, dtype=np.float64)
        for k in range(n_oob):
            th_oob[k, d] = ch[k % len(ch)] if len(ch) else float(lo)
    for j, c in enumerate(cont_cols):
        lo, hi = spec.theta_bounds[c]
        sp = max(hi - lo, 0.0)
        olo, ohi = lo - margin * sp, hi + margin * sp
        for k in range(n_oob):
            if (
                k == 0
                or (k == 2 and j % 2 == 0)
                or (k == 3 and j % 2 == 1)
                or (k >= 4 and (k - 4) % nc == j and ((k - 4) // nc) % 2 == 0)
            ):
                v = olo
            elif k in (1, 2, 3) or (k >= 4 and (k - 4) % nc == j):
                v = ohi
            else:
                v = float(
                    rng.uniform(olo, lo - 0.35 * margin * sp)
                    if rng.random() < 0.5
                    else rng.uniform(hi + 0.35 * margin * sp, ohi)
                )
            th_oob[k, c] = max(v, float(floors[c])) if c in floors else v
    ob_oob = np.broadcast_to(ob_ref[:1], (n_oob, spec.d_obs0)).copy()
    u_oob = np.broadcast_to(u_ref[:1], (n_oob, int(spec.horizon), spec.d_u)).copy()
    y_oob, s_oob = model.predict_batched((th_oob, ob_oob, u_oob))
    if not (
        np.all(np.isfinite(np.asarray(y_oob)))
        and np.all(np.isfinite(np.asarray(s_oob)))
    ):
        raise ContractV3Refused("v3_oob_nonfinite", "statespace_theta_oob_15pct")


def check_coldplate12_laws_v3(
    spec: StateSpaceSpec,
    model: Any,
    theta_arr: np.ndarray | None = None,
    _obs0_arr: np.ndarray | None = None,
) -> dict[str, float]:
    """Enforce Tier-3 N=64 off-bank physical laws for `ai-coldplate-nextstate-twin` 1.2."""
    th_base, ob_base, u_base = _synthetic_coldplate12_64(spec, theta_arr)
    _check_statespace_oob_margin(spec, model, ob_base, u_base)
    n = len(th_base)

    u_flo, u_fhi = u_base.copy(), u_base.copy()
    u_flo[:, :, 0] = 1.0
    u_fhi[:, :, 0] = 4.5
    u_flo[:, :, 1] = u_fhi[:, :, 1] = 32.0
    u_flo[:, :, 2:6] = u_fhi[:, :, 2:6] = 75.0
    ob_f = ob_base.copy()
    ob_f[:, 0] = 44.0
    ob_f[:, 1] = 32.0
    ob_f[:, 4] = 300.0

    u_plo, u_phi = u_base.copy(), u_base.copy()
    u_plo[:, :, 0] = u_phi[:, :, 0] = 2.6
    u_plo[:, :, 1] = u_phi[:, :, 1] = 32.0
    u_plo[:, :, 2:6] = 8.0
    u_phi[:, :, 2:6] = 150.0

    # Warpage TIM contact resistance port probe (theta[10]: 8 vs 80 K*mm^2/W, theta[11]: 0.01 vs 0.30 liftoff)
    th_wlo, th_whi = th_base.copy(), th_base.copy()
    th_wlo[:, 10], th_wlo[:, 11] = 8.0, 0.01
    th_whi[:, 10], th_whi[:, 11] = 80.0, 0.30

    th_cat = np.concatenate(
        [th_base, th_base, th_base, th_base, th_base, th_wlo, th_whi], axis=0
    )
    ob_cat = np.concatenate([ob_base, ob_f, ob_f, ob_f, ob_f, ob_f, ob_f], axis=0)
    u_cat = np.concatenate([u_base, u_flo, u_fhi, u_plo, u_phi, u_phi, u_phi], axis=0)

    y_all, _ = model.predict_batched((th_cat, ob_cat, u_cat))
    y_arr = np.asarray(y_all, dtype=np.float64)
    if not np.all(np.isfinite(y_arr)):
        raise ContractV3Refused("v3_physics_law_coldplate_nonfinite")

    if np.any(y_arr[:, :, 4] < 0.0):
        raise ContractV3Refused("v3_physics_law_coldplate_negative_delta_p")
    if np.any(y_arr[:, :, 5] < 0.0):
        raise ContractV3Refused("v3_physics_law_coldplate_negative_leakage")
    if np.any(y_arr[:, :, 6] < 0.0):
        raise ContractV3Refused("v3_physics_law_coldplate_negative_bow_penalty")

    yb, y_flo, y_fhi, y_plo, y_phi, y_wlo, y_whi = [
        y_arr[k * n : (k + 1) * n] for k in range(7)
    ]

    # Flow monotonicity
    dt_flow = float(np.median(y_flo[:, -1, 0] - y_fhi[:, -1, 0]))
    dm_flow = float(np.median(y_fhi[:, -1, 2] - y_flo[:, -1, 2]))
    dp_flow = float(np.median(y_fhi[:, -1, 4] - y_flo[:, -1, 4]))
    if dt_flow <= 0.1:
        raise ContractV3Refused("v3_physics_law_coldplate_flow_junction_cooling")
    if dp_flow <= 0.2:
        raise ContractV3Refused("v3_physics_law_coldplate_flow_delta_p_monotonicity")
    if dm_flow <= 0.05:
        raise ContractV3Refused("v3_physics_law_coldplate_flow_margin_monotonicity")

    # Power monotonicity
    dt_pow = float(np.median(y_phi[:, -1, 0] - y_plo[:, -1, 0]))
    dm_pow = float(np.median(y_plo[:, -1, 2] - y_phi[:, -1, 2]))
    if dt_pow <= 1.0:
        raise ContractV3Refused("v3_physics_law_coldplate_power_heating_monotonicity")
    if dm_pow <= 0.5:
        raise ContractV3Refused("v3_physics_law_coldplate_power_margin_monotonicity")

    # Warpage TIM port monotonicity
    dt_warp = float(np.median(y_whi[:, -1, 0] - y_wlo[:, -1, 0]))
    db_warp = float(np.median(y_whi[:, -1, 6] - y_wlo[:, -1, 6]))
    if dt_warp <= 0.2 or db_warp <= 0.05:
        raise ContractV3Refused("v3_physics_law_coldplate_preload_bow_penalty")

    # 4-pin Q-DEIM virtual sensor physical bound (`y[7..10] <= t_junction_peak_c + 1.0`)
    qdeim_overshoot = float(np.max(yb[:, :, 7:11] - yb[:, :, 0:1]))
    if qdeim_overshoot > 1.0:
        raise ContractV3Refused(
            "v3_physics_law_coldplate_qdeim_pin_above_peak",
            f"qdeim_overshoot={qdeim_overshoot:.4f}",
        )

    return {
        "flow_cooling_c": round(dt_flow, 4),
        "power_heating_c": round(dt_pow, 4),
        "warpage_port_penalty_c": round(dt_warp, 4),
        "qdeim_peak_headroom_c": round(1.0 - qdeim_overshoot, 4),
    }
