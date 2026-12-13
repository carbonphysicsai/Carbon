"""Actuator Twin 2.0 (`coupled-actuator-nextstate-twin` `2.0`, v3.2) pure-additive law plugin.

Enforces N=64 off-bank physical invariants at `dt_s = 0.001 s` (`1,000 Hz`, `horizon = 64`):
1. Finite `(64, 64, 11)` rollout shape and values (`law_nonfinite_or_shape`) plus `±15%` OOB finiteness (`v3_oob_nonfinite`).
2. Quiescent passivity (`i_d = i_q = tau_load = 0` from rest keeps `|omega_r_rad_s| <= 20.0` and `|torque_out_nm| <= 10.0`).
3. Fast-window Joule heating monotonicity (`i_d = -10 A`, `i_q = +38 A` raises `t_endwinding_rtd_c` above quiescent at step `64`).
4. Bilateral rotor-velocity, output-torque, and mount-moment (`m_mount_y_nm`) polarity under `i_q = +26 A` vs `-26 A` over steps `8..63`.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from carbon.jax_exam_v3.contract_v3 import ContractV3Refused, StateSpaceSpec

# Output channels (d_y = 11):
#  0: theta_out_rad
#  1: omega_r_rad_s
#  2: t_endwinding_rtd_c
#  3: t_housing_ntc_c
#  4: notch_strain_ue
#  5: tip_accel_mps2
#  6: torque_out_nm
#  7: v_emf_bus_v
#  8: f_mount_x_n
#  9: f_mount_z_n
# 10: m_mount_y_nm


def _clip_bounds(
    arr: np.ndarray, bounds: tuple[tuple[float, float], ...]
) -> np.ndarray:
    out = np.asarray(arr, dtype=np.float64).copy()
    for j, (lo, hi) in enumerate(bounds):
        out[..., j] = np.clip(out[..., j], lo, hi)
    return out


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
    rng = np.random.default_rng(202015)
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


def check_actuator20_laws_v3(
    spec: StateSpaceSpec,
    model: Any,
    th_arr: np.ndarray | None = None,
    ob_arr: np.ndarray | None = None,
) -> dict[str, float]:
    """Enforce Tier-3 N=64 off-bank physical laws for `coupled-actuator-nextstate-twin` 2.0."""
    rng = np.random.default_rng(202001)
    n_base = 16
    h = int(spec.horizon)

    if th_arr is not None and len(th_arr) >= 1:
        idx = np.arange(n_base) % len(th_arr)
        th_base = _clip_bounds(
            np.asarray(th_arr[idx], dtype=np.float64), spec.theta_bounds
        )
        for j, (lo, hi) in enumerate(spec.theta_bounds):
            sp = hi - lo
            th_base[:, j] = np.clip(th_base[:, j], lo + 0.05 * sp, hi - 0.05 * sp)
    else:
        th_base = np.zeros((n_base, spec.d_theta), dtype=np.float64)
        for j, (lo, hi) in enumerate(spec.theta_bounds):
            sp = hi - lo
            th_base[:, j] = rng.uniform(lo + 0.15 * sp, hi - 0.15 * sp, size=n_base)

    t_amb = 35.0
    if ob_arr is not None and len(ob_arr) >= 1:
        t_amb = float(np.clip(np.median(ob_arr[:, 3]), 22.0, 55.0))

    ob_base = np.zeros((n_base, spec.d_obs0), dtype=np.float64)
    ob_base[:, 0] = rng.uniform(-0.15, 0.15, size=n_base)
    ob_base[:, 1] = 0.0
    ob_base[:, 2] = t_amb
    ob_base[:, 3] = t_amb
    ob_base[:, 4] = 0.0
    ob_base[:, 5] = 0.0
    ob_base = _clip_bounds(ob_base, spec.obs0_bounds)

    # 4 blocks x 16 = 64 trajectories over 64 x 1 ms steps (64 ms fast dynamic window):
    u0 = np.zeros((n_base, h, spec.d_u), dtype=np.float64)
    u0[:, :, 2] = t_amb

    u_heat = np.zeros((n_base, h, spec.d_u), dtype=np.float64)
    u_heat[:, :, 0] = -10.0
    u_heat[:, :, 1] = 38.0
    u_heat[:, :, 2] = t_amb

    u_pos = np.zeros((n_base, h, spec.d_u), dtype=np.float64)
    u_pos[:, :, 0] = -4.0
    u_pos[:, :, 1] = 26.0
    u_pos[:, :, 2] = t_amb

    u_neg = np.zeros((n_base, h, spec.d_u), dtype=np.float64)
    u_neg[:, :, 0] = -4.0
    u_neg[:, :, 1] = -26.0
    u_neg[:, :, 2] = t_amb

    th_all = np.concatenate([th_base, th_base, th_base, th_base], axis=0)
    ob_all = np.concatenate([ob_base, ob_base, ob_base, ob_base], axis=0)
    u_all = _clip_bounds(
        np.concatenate([u0, u_heat, u_pos, u_neg], axis=0), spec.u_bounds
    )

    _check_statespace_oob_margin(spec, model, ob_base, u_pos)

    y_pred, _ = model.predict_batched((th_all, ob_all, u_all))
    y_arr = np.asarray(y_pred, dtype=np.float64)
    exp_shape = (4 * n_base, h, int(spec.d_y))
    if y_arr.shape != exp_shape or not np.all(np.isfinite(y_arr)):
        raise ContractV3Refused(
            "law_nonfinite_or_shape", f"shape={y_arr.shape} expected={exp_shape}"
        )

    y_q = y_arr[0:n_base]
    y_h = y_arr[n_base : 2 * n_base]
    y_p = y_arr[2 * n_base : 3 * n_base]
    y_n = y_arr[3 * n_base : 4 * n_base]

    # 1. Quiescent passivity
    q_omega = float(np.max(np.abs(y_q[:, :, 1])))
    q_tq = float(np.max(np.abs(y_q[:, :, 6])))
    if q_omega > 20.0 or q_tq > 10.0:
        raise ContractV3Refused(
            "law_passivity_violated", f"omega={q_omega:.3f} tq={q_tq:.3f}"
        )

    # 2. Fast-window Joule heating monotonicity over 64 ms burst (`i_q = 38 A` -> positive end-winding rise vs quiescent)
    dt_end = float(np.median(y_h[:, -1, 2] - y_q[:, -1, 2]))
    if dt_end <= 1e-3:
        raise ContractV3Refused(
            "law_thermal_monotonicity", f"dt_endwinding_64ms={dt_end:.5f}"
        )

    # 3. Torque, rotor speed, and mount bending-moment polarity (`+i_q` vs `-i_q`)
    tq_diff = float(np.median(np.mean(y_p[:, 8:, 6] - y_n[:, 8:, 6], axis=1)))
    om_diff = float(np.median(np.mean(y_p[:, 8:, 1] - y_n[:, 8:, 1], axis=1)))
    my_diff = float(np.median(np.mean(y_p[:, 8:, 10] - y_n[:, 8:, 10], axis=1)))
    if om_diff <= 1.0:
        raise ContractV3Refused("law_velocity_polarity", f"om_diff={om_diff:.3f}")
    if tq_diff <= 1.0 or abs(my_diff) <= 0.5:
        raise ContractV3Refused(
            "law_torque_polarity",
            f"tq_diff={tq_diff:.3f} my_diff={my_diff:.3f}",
        )

    return {
        "quiescent_omega_margin": round(20.0 - q_omega, 4),
        "joule_64ms_dt_c": round(dt_end, 5),
        "torque_polarity_nm": round(tq_diff, 4),
        "mount_moment_polarity_nm": round(abs(my_diff), 4),
    }
