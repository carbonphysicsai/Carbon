"""Closed-loop 1 kHz QDD active-notch + thermal/demagnetization Simplex generic state-space stepper (Door 9, v1.1).

All 3D electro-thermo-structural modal couplings, harmonic torque spectra, flexspline hysteresis parameters,
and transient disturbance realizations are supplied via the 36-channel latent realization vector `xi`.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import jax
import jax.numpy as jnp
import numpy as np

from carbon.jax_exam_v3.contract_v3 import ContractV3Refused, PolicySpec


def _spos(x: jax.Array, eps: float = 1e-6) -> jax.Array:
    dt = x.dtype
    e = jnp.asarray(eps, dtype=dt)
    half = jnp.asarray(0.5, dtype=dt)
    return half * (x + jnp.sqrt(x * x + e * e))


def _qdd11_init_plant(
    theta: jax.Array,
    obs_0: jax.Array,
    xi: jax.Array,
    _kit: Mapping[str, jax.Array] | dict[str, Any],
) -> tuple[jax.Array, jax.Array]:
    dt = obs_0.dtype
    q_l0 = obs_0[0]
    dq_l0 = obs_0[1]
    gear = theta[0]
    tw0 = obs_0[3] * jnp.asarray(1e-3, dtype=dt)
    qm0 = gear * (q_l0 + tw0)
    dqm0 = gear * (dq_l0 + obs_0[2])
    iq0 = obs_0[4]
    id0 = obs_0[5]
    tew0 = obs_0[6]
    tmag0 = tew0 - jnp.asarray(5.0, dtype=dt) * (jnp.asarray(1.0, dtype=dt) + xi[0])
    xs1_0 = obs_0[7] * jnp.asarray(1e-6, dtype=dt)
    vs1_0 = jnp.asarray(0.0, dtype=dt)
    xs2_0 = xs1_0 * xi[1]
    vs2_0 = jnp.asarray(0.0, dtype=dt)
    z0 = jnp.stack(
        [qm0, dqm0, q_l0, dq_l0, xs1_0, vs1_0, xs2_0, vs2_0, tew0, tmag0, iq0, id0]
    )
    return z0, obs_0


def qdd_plant_step_v11(
    z_t: jax.Array,
    _obs_t: jax.Array,
    u_applied_t: jax.Array,
    ref_t: jax.Array,
    theta: jax.Array,
    xi: jax.Array,
    kit: dict[str, jax.Array],
) -> tuple[jax.Array, jax.Array, jax.Array]:
    """4x-substepped (`0.25 ms`) parameterized 12-state coupled 2-mode structural + magnetic + thermal plant."""
    dt = z_t.dtype
    h = kit["dt"][0] * jnp.asarray(0.25, dtype=dt)

    gear = theta[0]
    kt0 = theta[1] * (jnp.asarray(1.0, dtype=dt) + xi[2])
    j_m = theta[2] * (jnp.asarray(1.0, dtype=dt) + xi[3])
    j_l = theta[3] * (jnp.asarray(1.0, dtype=dt) + xi[4])
    k_f = theta[4] * (jnp.asarray(1.0, dtype=dt) + xi[5])
    c_f = theta[5] * (jnp.asarray(1.0, dtype=dt) + xi[6])
    w_s1 = (
        jnp.asarray(2.0, dtype=dt)
        * jnp.pi
        * theta[6]
        * (jnp.asarray(1.0, dtype=dt) + xi[7])
    )
    z_s1 = theta[7] * (jnp.asarray(1.0, dtype=dt) + xi[8])
    w_s2 = w_s1 * (jnp.asarray(1.5, dtype=dt) + xi[9])
    z_s2 = z_s1 * (jnp.asarray(1.0, dtype=dt) + xi[10])
    r20 = theta[8] * (jnp.asarray(1.0, dtype=dt) + xi[11])
    k_ac_g = theta[9] * (jnp.asarray(1.0, dtype=dt) + xi[12])
    br20 = theta[10]
    grade_b = theta[11] * (jnp.asarray(0.05, dtype=dt) + xi[13])

    iq_cmd, id_cmd = u_applied_t[0], u_applied_t[1]
    q_ref, dq_ref, tau_ff = ref_t[0], ref_t[1], ref_t[2]

    def _sub(i_s: int, st: jax.Array) -> jax.Array:
        qm, dqm, ql, dql, x1, v1, x2, v2, tew, tmag, iqs, ids = (
            st[k] for k in range(12)
        )
        droop = jnp.asarray(1.0, dtype=dt) / (
            jnp.asarray(1.0, dtype=dt) + _spos(xi[14], 1e-6) * (dqm * dqm)
        )
        al_i = jnp.asarray(0.5, dtype=dt) + xi[15]
        iqn = iqs + al_i * (iq_cmd * droop - iqs)
        idn = ids + al_i * (id_cmd - ids)

        im2 = iqn * iqn + (jnp.asarray(0.5, dtype=dt) + xi[16]) * (idn * idn)
        sat = jnp.asarray(1.0, dtype=dt) / jnp.sqrt(
            jnp.asarray(1.0, dtype=dt) + im2 * _spos(xi[17], 1e-5)
        )
        t_derate = jnp.asarray(1.0, dtype=dt) - _spos(xi[18], 1e-5) * (
            tmag - jnp.asarray(20.0, dtype=dt)
        )
        kt_eff = (jnp.asarray(1.5, dtype=dt) + xi[19]) * kt0 * sat * t_derate
        tau_rel = xi[20] * iqn * idn
        # Harmonic cogging & slotting ripple parameterized entirely through sealed 3D GetDP realization xi[21..24]
        tau_rip = xi[21] * jnp.sin(jnp.asarray(12.0, dtype=dt) * qm + xi[22]) + xi[
            23
        ] * iqn * jnp.sin(jnp.asarray(24.0, dtype=dt) * qm + xi[24])
        tau_em = kt_eff * iqn + tau_rel + tau_rip

        tw = (qm / gear) - ql
        dtw = (dqm / gear) - dql
        dz = _spos(xi[25], 1e-5)
        tw_e = tw - dz * jnp.tanh(tw / dz)
        tau_sp = k_f * (tw_e + _spos(xi[26], 1e-4) * (tw_e * tw_e * tw_e)) + c_f * dtw

        tau_fr = (
            _spos(xi[27], 1e-4)
            + _spos(xi[28], 1e-4) * jnp.exp(-((dql * jnp.asarray(5.0, dtype=dt)) ** 2))
        ) * jnp.tanh(dql * jnp.asarray(20.0, dtype=dt)) + _spos(xi[29], 1e-4) * dql

        ext_w = xi[30] * jnp.sin(
            jnp.asarray(0.5, dtype=dt) * ql
            + jnp.asarray(0.25, dtype=dt) * jnp.asarray(i_s, dtype=dt)
        )
        tau_rc = tau_sp - tau_ff - ext_w

        # Coupled 2-mode 3D bracket/housing structural dynamics (mode 1 + parasitic torsional-tilt mode 2)
        a1 = (
            (jnp.asarray(30.0, dtype=dt) + xi[31]) * tau_rc
            - jnp.asarray(2.0, dtype=dt) * z_s1 * w_s1 * v1
            - (w_s1 * w_s1) * x1
            + xi[32] * (w_s1 * w_s1) * x2
        )
        a2 = (
            xi[33] * tau_rc
            - jnp.asarray(2.0, dtype=dt) * z_s2 * w_s2 * v2
            - (w_s2 * w_s2) * x2
            + xi[32] * (w_s2 * w_s2) * x1
        )
        v1n = v1 + h * a1
        x1n = x1 + h * v1n
        v2n = v2 + h * a2
        x2n = x2 + h * v2n

        ddqm = (tau_em - (tau_sp / gear) - jnp.asarray(5e-4, dtype=dt) * dqm) / j_m
        ddql = (
            tau_sp
            - tau_fr
            - tau_ff
            - ext_w
            - (jnp.asarray(150.0, dtype=dt) + xi[34])
            * (x1n + jnp.asarray(0.5, dtype=dt) * x2n)
        ) / j_l
        dqmn = dqm + h * ddqm
        qmn = qm + h * dqmn
        dqln = dql + h * ddql
        qln = ql + h * dqln

        fn = jnp.abs(dqmn) / jnp.asarray(200.0, dtype=dt)
        k_ac = jnp.asarray(1.0, dtype=dt) + k_ac_g * (fn * fn) / (
            jnp.asarray(1.0, dtype=dt) + jnp.asarray(0.3, dtype=dt) * fn * fn
        )
        r_hot = r20 * (
            jnp.asarray(1.0, dtype=dt)
            + jnp.asarray(0.004, dtype=dt) * (tew - jnp.asarray(20.0, dtype=dt))
        )
        p_cu = jnp.asarray(1.5, dtype=dt) * r_hot * k_ac * (iqn * iqn + idn * idn)
        p_mag = (
            _spos(xi[35], 1e-4)
            * (iqn * iqn + jnp.asarray(1.5, dtype=dt) * idn * idn)
            * (fn + jnp.asarray(0.15, dtype=dt))
        )

        dtew = (
            p_cu - jnp.asarray(1.5, dtype=dt) * (tew - jnp.asarray(30.0, dtype=dt))
        ) / jnp.asarray(1.5, dtype=dt)
        dtmag = (
            p_mag
            + jnp.asarray(0.4, dtype=dt) * (tew - tmag)
            - jnp.asarray(0.3, dtype=dt) * (tmag - jnp.asarray(30.0, dtype=dt))
        ) / jnp.asarray(2.0, dtype=dt)
        return jnp.stack(
            [
                qmn,
                dqmn,
                qln,
                dqln,
                x1n,
                v1n,
                x2n,
                v2n,
                tew + h * dtew,
                tmag + h * dtmag,
                iqn,
                idn,
            ]
        )

    zn = jax.lax.fori_loop(0, 4, _sub, z_t)
    qmn, dqmn, qln, dqln, x1n, v1n, x2n, v2n, tewn, tmagn, iqn, idn = (
        zn[k] for k in range(12)
    )

    tw_r = (qmn / gear) - qln
    dtw_r = (dqmn / gear) - dqln
    strain_ue = jnp.asarray(1e6, dtype=dt) * (x1n + jnp.asarray(0.6, dtype=dt) * x2n)
    obs_next = jnp.stack(
        [qln, dqln, dtw_r, jnp.asarray(1e3, dtype=dt) * tw_r, iqn, idn, tewn, strain_ue]
    )

    br_hot = br20 * (
        jnp.asarray(1.0, dtype=dt)
        - jnp.asarray(0.001, dtype=dt) * (tmagn - jnp.asarray(20.0, dtype=dt))
    )
    tknee = jnp.asarray(0.004, dtype=dt) * _spos(
        tmagn - (jnp.asarray(85.0, dtype=dt) + jnp.asarray(20.0, dtype=dt) * theta[11]),
        0.25,
    )
    b_min = (
        br_hot * jnp.asarray(0.55, dtype=dt)
        + grade_b
        + jnp.asarray(0.04, dtype=dt) * idn
        - jnp.asarray(0.003, dtype=dt)
        * jnp.sqrt(iqn * iqn + jnp.asarray(0.25, dtype=dt))
        - tknee
    )

    y_t = jnp.stack(
        [
            qln - q_ref,
            (dqln - dq_ref) * jnp.asarray(0.1, dtype=dt),
            ((v1n + jnp.asarray(0.6, dtype=dt) * v2n) / w_s1)
            * jnp.asarray(200.0, dtype=dt),
            dtw_r * jnp.asarray(0.02, dtype=dt),
            iqn * jnp.asarray(1e-3, dtype=dt),
            idn * jnp.asarray(3e-3, dtype=dt),
            jnp.sqrt(iqn * iqn + idn * idn + jnp.asarray(1e-4, dtype=dt))
            * jnp.asarray(1e-3, dtype=dt),
            jnp.asarray(8.0, dtype=dt)
            * _spos(jnp.asarray(0.25, dtype=dt) - b_min, 3e-3),
            jnp.asarray(0.25, dtype=dt)
            * _spos(tewn - jnp.asarray(150.0, dtype=dt), 0.15),
        ]
    )
    return zn, obs_next, y_t


qdd_plant_step_v11.init_plant = _qdd11_init_plant  # type: ignore[attr-defined]


def qdd_policy_law_check_v11(
    spec: PolicySpec,
    model: Any,
    synth: tuple[np.ndarray, np.ndarray, np.ndarray],
) -> dict[str, float]:
    """Closed-loop stability, Simplex barrier & restoring step-response audit for Door 9 v1.1."""
    th_arr, ob_arr, sq_arr = synth
    y_pred, _ = model.predict_batched((th_arr, ob_arr, sq_arr))
    if not np.all(np.isfinite(y_pred)):
        raise ContractV3Refused(
            "v3_policy_rollout_nonfinite", f"{spec.challenge_id}: non-finite rollout"
        )

    max_pos = float(np.max(np.abs(y_pred[:, :, 0])))
    max_str = float(np.max(np.abs(y_pred[:, :, 2])))
    max_dem = float(np.max(y_pred[:, :, 7]))
    max_thm = float(np.max(y_pred[:, :, 8]))
    if max_pos > 6.0 or max_str > 32.0 or max_dem > 1.8 or max_thm > 2.5:
        raise ContractV3Refused(
            "v3_physics_law_closed_loop_unstable",
            f"pos={max_pos:.3f}, strain={max_str:.3f}, demag={max_dem:.3f}, therm={max_thm:.3f}",
        )

    n_q = min(8, len(th_arr))
    ob_idle = np.zeros((n_q, spec.d_obs), dtype=spec.np_dtype)
    ob_idle[:, 6] = 60.0
    rf_idle = np.zeros((n_q, spec.horizon, spec.d_ref), dtype=spec.np_dtype)
    y_idle, _ = model.predict_batched((th_arr[:n_q], ob_idle, rf_idle))
    idle_drift = float(np.max(np.abs(y_idle[:, :, 0])))
    if not np.isfinite(idle_drift) or idle_drift > 0.8:
        raise ContractV3Refused(
            "v3_physics_law_closed_loop_unstable", f"idle_drift={idle_drift:.4f}"
        )

    t_s = np.arange(spec.horizon, dtype=np.float64) * float(spec.dt_s)
    tau_r = 0.01
    sc = 0.5 * (1.0 + np.tanh((t_s - 0.015) / tau_r))
    dsc = 0.5 * (1.0 - np.tanh((t_s - 0.015) / tau_r) ** 2) / tau_r
    rf_p = np.zeros((n_q, spec.horizon, spec.d_ref), dtype=spec.np_dtype)
    rf_n = np.zeros((n_q, spec.horizon, spec.d_ref), dtype=spec.np_dtype)
    rf_p[:, :, 0], rf_p[:, :, 1] = 0.3 * sc[None, :], 0.3 * dsc[None, :]
    rf_n[:, :, 0], rf_n[:, :, 1] = -0.3 * sc[None, :], -0.3 * dsc[None, :]
    yp, _ = model.predict_batched((th_arr[:n_q], ob_idle, rf_p))
    yn, _ = model.predict_batched((th_arr[:n_q], ob_idle, rf_n))
    qp = float(np.mean(yp[:, -12:, 0] + rf_p[:, -12:, 0]))
    qn = float(np.mean(yn[:, -12:, 0] + rf_n[:, -12:, 0]))
    if qp <= qn + 1e-3:
        raise ContractV3Refused(
            "v3_physics_law_closed_loop_unstable",
            f"non_restoring: {qp:.4f} <= {qn:.4f}",
        )
    return {
        "max_pos_err_rad": max_pos,
        "idle_drift_rad": idle_drift,
        "step_delta_rad": qp - qn,
    }
