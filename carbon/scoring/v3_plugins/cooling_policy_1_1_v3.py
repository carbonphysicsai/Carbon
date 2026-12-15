"""Closed-loop 20 Hz CoWoS 4-pin Q-DEIM + HBM4 + bowed-TIM CDU pump/valve generic stepper (Door 10, v1.1).

All 3D spatial inter-quadrant conduction/advection matrices, 3D Q-DEIM perimeter diode projection matrices,
bowed-TIM quadrant asymmetries, and subcooled-boiling/fouling nonlinearities are supplied via `xi[0..35]`.
Zero hardcoded 2D coupling matrices exist in public code.
"""

from __future__ import annotations

from typing import Any

import jax
import jax.numpy as jnp
import numpy as np

from carbon.jax_exam_v3.contract_v3 import ContractV3Refused, PolicySpec


def _spos(x: jax.Array, eps: float = 1e-5) -> jax.Array:
    dt = x.dtype
    e = jnp.asarray(eps, dtype=dt)
    half = jnp.asarray(0.5, dtype=dt)
    return half * (x + jnp.sqrt(x * x + e * e))


def _cooling11_init_plant(
    theta: jax.Array,
    obs_0: jax.Array,
    xi: jax.Array,
    _kit: dict[str, jax.Array],
) -> tuple[jax.Array, jax.Array]:
    dt = obs_0.dtype
    diodes = obs_0[:4]
    t_in = obs_0[4]
    t_out = obs_0[5]
    q_m = obs_0[7]
    sp_m = obs_0[8]
    r_sc = theta[0] / jnp.asarray(25.0, dtype=dt)
    lift = _spos(theta[1] + xi[32], 1e-4)
    # Quadrant hotspot excess over perimeter pins comes entirely from sealed 3D CHT realization xi[16..19]
    q_skew = (jnp.asarray(1.0, dtype=dt) + xi[16:20]) * (
        jnp.asarray(4.0, dtype=dt)
        + jnp.asarray(2.5, dtype=dt) * r_sc
        + jnp.asarray(25.0, dtype=dt) * lift
    )
    t_l0 = diodes + q_skew
    t_h0 = diodes - jnp.asarray(1.5, dtype=dt) + jnp.asarray(4.0, dtype=dt) * lift
    t_sp0 = jnp.mean(diodes) - jnp.asarray(2.5, dtype=dt)
    t_c0 = jnp.asarray(0.5, dtype=dt) * (t_in + t_out)
    z0 = jnp.concatenate([t_l0, t_h0, jnp.stack([t_sp0, t_c0, q_m, sp_m])])
    return z0, obs_0


def cooling_plant_step_v11(
    z_t: jax.Array,
    obs_t: jax.Array,
    u_applied_t: jax.Array,
    ref_t: jax.Array,
    theta: jax.Array,
    xi: jax.Array,
    kit: dict[str, jax.Array],
) -> tuple[jax.Array, jax.Array, jax.Array]:
    """2x-substepped (`25 ms`) parameterized 12-state conjugate CoWoS + HBM4 + bowed-TIM + CDU valve plant."""
    dt = z_t.dtype
    h = kit["dt"][0] * jnp.asarray(0.5, dtype=dt)

    # Unpack 3D inter-quadrant lateral+advective coupling matrix (xi[0..15]) and Q-DEIM sensor operator (xi[16..31])
    k_lat_3d = jnp.reshape(xi[0:16], (4, 4))
    w_qdeim_3d = jnp.asarray(0.6, dtype=dt) * jnp.eye(4, dtype=dt) + jnp.reshape(
        xi[16:32], (4, 4)
    )

    r_tim = theta[0] * (
        jnp.asarray(1.0, dtype=dt) + jnp.asarray(0.25, dtype=dt) * xi[32]
    )
    lift = _spos(theta[1] + jnp.asarray(0.02, dtype=dt) * xi[32], 1e-4)
    k_hyd = theta[2]
    uqd_cv = theta[3] * (
        jnp.asarray(1.0, dtype=dt) - jnp.asarray(0.3, dtype=dt) * _spos(xi[33], 1e-4)
    )
    h_jet0 = theta[4] * (
        jnp.asarray(1.0, dtype=dt) + jnp.asarray(0.15, dtype=dt) * theta[9]
    )
    c_si = theta[5]
    gly = _spos(theta[6] + jnp.asarray(0.06, dtype=dt) * xi[34], 1e-4)
    t_in = theta[7] + jnp.asarray(0.5, dtype=dt) * jnp.sin(
        obs_t[4] * jnp.asarray(0.1, dtype=dt)
    )
    leak0 = theta[8]

    p_quads = ref_t[:4]
    t_target = ref_t[4]
    q_cmd, split_cmd = u_applied_t[0], u_applied_t[1]

    # Asymmetric bowed-TIM corner contact resistance driven by sealed 3D Warpage mode diagonal of w_qdeim_3d
    diag_asym = jnp.asarray(1.0, dtype=dt) + jnp.abs(jnp.diag(k_lat_3d)) * jnp.asarray(
        0.15, dtype=dt
    )
    corner_mult = diag_asym + lift * (
        jnp.asarray(3.0, dtype=dt) + jnp.asarray(8.0, dtype=dt) * _spos(xi[0:4], 1e-4)
    )
    r_jc = (r_tim * corner_mult) / jnp.asarray(225.0, dtype=dt)

    def _sub(_i: int, st: jax.Array) -> jax.Array:
        tl, thbm = st[:4], st[4:8]
        tsp, tcool, qf, spf = st[8], st[9], st[10], st[11]

        qfn = qf + jnp.asarray(0.55, dtype=dt) * (q_cmd - qf)
        spfn = spf + jnp.asarray(0.6, dtype=dt) * (split_cmd - spf)

        cp_lpm = jnp.asarray(70.0, dtype=dt) * (
            jnp.asarray(1.0, dtype=dt) - jnp.asarray(0.3, dtype=dt) * gly
        )
        gly_h = jnp.asarray(1.0, dtype=dt) - jnp.asarray(0.35, dtype=dt) * gly

        ql = qfn * spfn
        qh = qfn * (jnp.asarray(1.0, dtype=dt) - spfn)
        jknee = jnp.asarray(0.5, dtype=dt) * (
            jnp.asarray(1.0, dtype=dt)
            + jnp.tanh((ql - jnp.asarray(1.4, dtype=dt)) * jnp.asarray(2.5, dtype=dt))
        )
        # High-temperature subcooled vapor-blanketing / pin-wake dryout degradation in LIMIT & TRANSFER (xi[35])
        boil_deg = jnp.asarray(1.0, dtype=dt) - jnp.asarray(0.35, dtype=dt) * _spos(
            xi[35], 1e-4
        ) * jax.nn.sigmoid(
            (jnp.max(tl) - jnp.asarray(85.0, dtype=dt)) * jnp.asarray(0.2, dtype=dt)
        )
        g_l = (
            (h_jet0 / jnp.asarray(28.0, dtype=dt))
            * gly_h
            * boil_deg
            * (
                jnp.asarray(1.6, dtype=dt) * jnp.power(_spos(ql, 0.05), 0.5)
                + jnp.asarray(2.4, dtype=dt) * jknee * jnp.power(_spos(ql, 0.05), 0.8)
            )
        )
        g_h = (
            (h_jet0 / jnp.asarray(32.0, dtype=dt))
            * gly_h
            * jnp.asarray(2.0, dtype=dt)
            * jnp.power(_spos(qh, 0.05), 0.65)
        )

        p_lk = (leak0 * jnp.asarray(0.25, dtype=dt)) * jnp.exp(
            jnp.clip(
                (tl - jnp.asarray(65.0, dtype=dt)) * jnp.asarray(0.025, dtype=dt),
                -1.0,
                1.5,
            )
        )
        q_sp = (tl - tsp) / r_jc
        dtl = (p_quads + p_lk + (k_lat_3d @ tl) - q_sp) / c_si
        tln = tl + h * dtl

        p_hbm = (
            jnp.asarray(18.0, dtype=dt) + jnp.asarray(0.15, dtype=dt) * p_quads
        ) * (jnp.asarray(1.0, dtype=dt) + jnp.asarray(0.25, dtype=dt) * xi[34])
        q_bl = jnp.asarray(0.5, dtype=dt) * (tln - thbm)
        q_hc = g_h * (thbm - tcool)
        thbmn = thbm + h * (
            (p_hbm + q_bl - q_hc) / (jnp.asarray(0.75, dtype=dt) * c_si)
        )

        q_sc = jnp.asarray(4.0, dtype=dt) * g_l * (tsp - tcool)
        tspn = tsp + h * (
            (jnp.sum(q_sp) - q_sc - jnp.sum(q_bl)) / (jnp.asarray(2.5, dtype=dt) * c_si)
        )

        adv = cp_lpm * _spos(qfn, 0.15) * jnp.asarray(2.0, dtype=dt) * (tcool - t_in)
        tcooln = tcool + h * (
            (q_sc + jnp.sum(q_hc) - adv) / jnp.asarray(14.0, dtype=dt)
        )
        return jnp.concatenate([tln, thbmn, jnp.stack([tspn, tcooln, qfn, spfn])])

    zn = jax.lax.fori_loop(0, 2, _sub, z_t)
    tln, thbmn = zn[:4], zn[4:8]
    tspn, tcooln, qfn, spfn = zn[8], zn[9], zn[10], zn[11]

    t_out = t_in + jnp.asarray(2.0, dtype=dt) * _spos(tcooln - t_in, 0.02)
    visc_m = jnp.asarray(1.0, dtype=dt) + jnp.asarray(0.85, dtype=dt) * gly
    sp_pen = jnp.asarray(1.0, dtype=dt) + jnp.asarray(1.5, dtype=dt) * (
        (spfn - jnp.asarray(0.6, dtype=dt)) ** 2
    )
    r_uqd = jnp.asarray(10.0, dtype=dt) / (
        uqd_cv * uqd_cv + jnp.asarray(0.04, dtype=dt)
    )
    dp_kpa = visc_m * (k_hyd * sp_pen + r_uqd) * (qfn * qfn)

    # Perimeter 4-pin Q-DEIM diode readings projected through sealed 3D CHT operator w_qdeim_3d
    row_w = jnp.sum(w_qdeim_3d, axis=1)
    diodes_next = (w_qdeim_3d @ tln) + (jnp.asarray(1.0, dtype=dt) - row_w) * tspn
    bow_p = lift * (
        jnp.asarray(1.0, dtype=dt)
        + jnp.asarray(0.01, dtype=dt)
        * _spos(jnp.mean(tln) - jnp.asarray(50.0, dtype=dt), 0.1)
    )
    obs_next = jnp.concatenate(
        [diodes_next, jnp.stack([t_in, t_out, dp_kpa, qfn, spfn, bow_p])]
    )

    # Smooth Lp maximum across the 4 hidden logic hotspots and 4 hidden HBM4 stacks
    tl_m = jnp.mean(tln)
    tl_pk = tl_m + jnp.asarray(1.5, dtype=dt) * jnp.log(
        jnp.mean(
            jnp.exp(jnp.clip((tln - tl_m) / jnp.asarray(1.5, dtype=dt), -8.0, 8.0))
        )
    )
    th_m = jnp.mean(thbmn)
    th_pk = th_m + jnp.asarray(1.5, dtype=dt) * jnp.log(
        jnp.mean(
            jnp.exp(jnp.clip((thbmn - th_m) / jnp.asarray(1.5, dtype=dt), -8.0, 8.0))
        )
    )

    y_t = jnp.stack(
        [
            (tl_pk - t_target) * jnp.asarray(0.1, dtype=dt),
            (jnp.max(tln) - jnp.min(tln)) * jnp.asarray(0.08, dtype=dt),
            _spos(th_pk - jnp.asarray(85.0, dtype=dt), 0.1)
            * jnp.asarray(0.15, dtype=dt),
            (dp_kpa * qfn) * jnp.asarray(4e-4, dtype=dt),
            qfn * jnp.asarray(0.05, dtype=dt),
            (spfn - jnp.asarray(0.6, dtype=dt)) * jnp.asarray(0.2, dtype=dt),
            _spos(tl_pk - jnp.asarray(92.0, dtype=dt), 0.1)
            * jnp.asarray(0.4, dtype=dt),
            _spos(th_pk - jnp.asarray(90.0, dtype=dt), 0.1)
            * jnp.asarray(0.4, dtype=dt),
            _spos(dp_kpa - jnp.asarray(180.0, dtype=dt), 0.5)
            * jnp.asarray(0.02, dtype=dt),
        ]
    )
    return zn, obs_next, y_t


cooling_plant_step_v11.init_plant = _cooling11_init_plant  # type: ignore[attr-defined]


def cooling_policy_law_check_v11(
    spec: PolicySpec,
    model: Any,
    synth: tuple[np.ndarray, np.ndarray, np.ndarray],
) -> dict[str, float]:
    """Closed-loop thermal Simplex & monotone heat-load pump response audit for Door 10 v1.1."""
    th_arr, ob_arr, sq_arr = synth
    y_pred, _ = model.predict_batched((th_arr, ob_arr, sq_arr))
    if not np.all(np.isfinite(y_pred)):
        raise ContractV3Refused(
            "v3_policy_rollout_nonfinite", f"{spec.challenge_id}: non-finite rollout"
        )

    max_l_viol = float(np.max(y_pred[:, :, 6]))
    max_h_viol = float(np.max(y_pred[:, :, 7]))
    max_p_viol = float(np.max(y_pred[:, :, 8]))
    if max_l_viol > 6.0 or max_h_viol > 6.0 or max_p_viol > 4.0:
        raise ContractV3Refused(
            "v3_physics_law_closed_loop_unstable",
            f"logic_viol={max_l_viol:.3f}, hbm_viol={max_h_viol:.3f}, dp_viol={max_p_viol:.3f}",
        )

    n_q = min(8, len(th_arr))
    rf_lo = sq_arr[:n_q].copy()
    rf_hi = sq_arr[:n_q].copy()
    rf_lo[:, :, :4] = 60.0
    rf_hi[:, :, :4] = 180.0
    y_lo, _ = model.predict_batched((th_arr[:n_q], ob_arr[:n_q], rf_lo))
    y_hi, _ = model.predict_batched((th_arr[:n_q], ob_arr[:n_q], rf_hi))
    flow_lo = float(np.mean(y_lo[:, -15:, 4]))
    flow_hi = float(np.mean(y_hi[:, -15:, 4]))
    if flow_hi <= flow_lo + 1e-4:
        raise ContractV3Refused(
            "v3_physics_law_closed_loop_unstable",
            f"non_monotone_cooling_flow: flow_hi={flow_hi:.4f} <= flow_lo={flow_lo:.4f}",
        )
    return {"max_logic_viol": max_l_viol, "flow_step_gain": flow_hi - flow_lo}
