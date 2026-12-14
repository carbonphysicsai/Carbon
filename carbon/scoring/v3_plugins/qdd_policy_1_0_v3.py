"""Closed-loop 1 kHz QDD active-notch + thermal/demagnetization Simplex plant & laws (Door 9, v1.0)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import jax
import jax.numpy as jnp
import numpy as np

from carbon.jax_exam_v3.contract_v3 import ContractV3Refused, PolicySpec


def _smooth_pos(x: jax.Array, eps: float = 1e-6) -> jax.Array:
    dt = x.dtype
    e = jnp.asarray(eps, dtype=dt)
    half = jnp.asarray(0.5, dtype=dt)
    return half * (x + jnp.sqrt(x * x + e * e))


def _qdd_init_plant(
    theta: jax.Array,
    obs_0: jax.Array,
    xi: jax.Array,
    _kit: Mapping[str, jax.Array] | dict[str, Any],
) -> tuple[jax.Array, jax.Array]:
    """Initialize 8-state internal coupled electro-thermo-structural QDD plant state `z0` from `obs_0`."""
    dt = obs_0.dtype
    q_load0 = obs_0[0]
    dq_load0 = obs_0[1]
    gear = theta[0]
    twist0 = obs_0[3] * jnp.asarray(1e-3, dtype=dt)
    q_mot0 = gear * (q_load0 + twist0)
    dq_mot0 = gear * (dq_load0 + obs_0[2])
    iq0 = obs_0[4]
    id0 = obs_0[5]
    t_ew0 = obs_0[6]
    t_mag0 = t_ew0 - jnp.asarray(6.0, dtype=dt) + jnp.asarray(2.5, dtype=dt) * xi[2]
    x_st0 = obs_0[7] * jnp.asarray(1e-6, dtype=dt)
    v_st0 = jnp.asarray(0.0, dtype=dt)
    z0 = jnp.stack(
        [q_mot0, dq_mot0, q_load0, dq_load0, x_st0, v_st0, t_ew0, t_mag0, iq0, id0]
    )
    return z0, obs_0


def qdd_plant_step(
    z_t: jax.Array,
    _obs_t: jax.Array,
    u_applied_t: jax.Array,
    ref_t: jax.Array,
    theta: jax.Array,
    xi: jax.Array,
    kit: dict[str, jax.Array],
) -> tuple[jax.Array, jax.Array, jax.Array]:
    """4x-substepped (`0.25 ms`) nonlinear 2-mass + Stribeck + structural mode + saturating magnetics plant.

    theta (12):
      0: gear_ratio              [7.5, 12.0]
      1: kt0_nm_per_a            [0.16, 0.30]
      2: j_motor_kgm2            [1.2e-4, 4.2e-4]
      3: j_load_kgm2             [0.018, 0.095]
      4: k_flex_nm_per_rad       [2200.0, 7600.0]
      5: c_flex_nms_per_rad      [0.18, 0.95]
      6: f_struct_hz             [112.0, 188.0]
      7: zeta_struct             [0.012, 0.028]
      8: r_phase20_ohm           [0.14, 0.42]
      9: k_ac_eddy_gain          [0.12, 0.52]
      10: br20_t                 [1.24, 1.40]
      11: magnet_grade_disc      {0, 1} (0: N45SH, 1: N50UH)

    obs_t (8):
      [q_load_rad, dq_load_rad_s, twist_vel_rad_s, twist_mrad, iq_meas_a, id_meas_a, t_ew_c, root_strain_ue]

    ref_t (3):
      [q_ref_rad, dq_ref_rad_s, tau_ext_ff_nm]

    u_applied_t (2):
      [iq_cmd_a, id_cmd_a]

    xi (4, hidden disturbance in sealed evaluation):
      [inertia_rel_shift, ext_impact_nm, r_aging_rel, stribeck_shift]
    """
    dt_type = z_t.dtype
    dt_full = kit["dt"][0]
    h = dt_full * jnp.asarray(0.25, dtype=dt_type)

    gear = theta[0]
    kt0 = theta[1]
    j_m = theta[2]
    j_l = theta[3] * (
        jnp.asarray(1.0, dtype=dt_type) + jnp.asarray(0.32, dtype=dt_type) * xi[0]
    )
    k_f = theta[4]
    c_f = theta[5]
    w_st = jnp.asarray(2.0 * 3.141592653589793, dtype=dt_type) * theta[6]
    zeta_st = theta[7]
    r20 = theta[8] * (
        jnp.asarray(1.0, dtype=dt_type) + jnp.asarray(0.22, dtype=dt_type) * xi[2]
    )
    k_ac_g = theta[9]
    br20 = theta[10]
    uh_bonus = jnp.asarray(0.055, dtype=dt_type) * theta[11]

    iq_cmd, id_cmd = u_applied_t[0], u_applied_t[1]
    q_ref, dq_ref, tau_ff = ref_t[0], ref_t[1], ref_t[2]

    def _substep(i_sub: int, st: jax.Array) -> jax.Array:
        qm, dqm, ql, dql, xs, vs, tew, tmag, iqs, ids = (
            st[0],
            st[1],
            st[2],
            st[3],
            st[4],
            st[5],
            st[6],
            st[7],
            st[8],
            st[9],
        )
        # Fast current-loop tracking bandwidth (~1.4 kHz inner PI lag + 48V back-EMF droop)
        bemf_droop = jnp.asarray(1.0, dtype=dt_type) / (
            jnp.asarray(1.0, dtype=dt_type)
            + jnp.asarray(0.000025, dtype=dt_type) * (dqm * dqm)
        )
        alpha_i = jnp.asarray(0.58, dtype=dt_type)
        iqn = iqs + alpha_i * (iq_cmd * bemf_droop - iqs)
        idn = ids + alpha_i * (id_cmd - ids)

        # Saturating 3-phase dq magnetic torque + reluctance + 6*theta_e & 24*theta_m cogging/harmonic ripple
        i_mag2 = iqn * iqn + jnp.asarray(0.65, dtype=dt_type) * idn * idn
        sat = jnp.asarray(1.0, dtype=dt_type) / jnp.sqrt(
            jnp.asarray(1.0, dtype=dt_type)
            + (i_mag2 / jnp.asarray(1650.0, dtype=dt_type))
        )
        temp_kt = jnp.asarray(1.0, dtype=dt_type) - jnp.asarray(
            0.0011, dtype=dt_type
        ) * (tmag - jnp.asarray(25.0, dtype=dt_type))
        kt_eff = jnp.asarray(1.85, dtype=dt_type) * kt0 * sat * temp_kt
        tau_rel = jnp.asarray(-0.0024, dtype=dt_type) * iqn * idn
        tau_cog = jnp.asarray(0.038, dtype=dt_type) * jnp.sin(
            jnp.asarray(14.0, dtype=dt_type) * qm
        ) + jnp.asarray(0.022, dtype=dt_type) * iqn * jnp.sin(
            jnp.asarray(24.0, dtype=dt_type) * qm
        )
        tau_em = kt_eff * iqn + tau_rel + tau_cog

        # Nonlinear harmonic-drive flexspline twist with smooth deadzone backlash + Stribeck stiction
        twist = (qm / gear) - ql
        dtwist = (dqm / gear) - dql
        dz = jnp.asarray(0.00035, dtype=dt_type)
        twist_eff = twist - dz * jnp.tanh(twist / dz)
        tau_spring = (
            k_f * (twist_eff + jnp.asarray(18.0, dtype=dt_type) * (twist_eff**3))
            + c_f * dtwist
        )

        v_strib = jnp.asarray(0.18, dtype=dt_type)
        f_coul = jnp.asarray(0.55, dtype=dt_type) * (
            jnp.asarray(1.0, dtype=dt_type) + jnp.asarray(0.35, dtype=dt_type) * xi[3]
        )
        f_strib = jnp.asarray(0.42, dtype=dt_type) * jnp.exp(
            -((dqm / (gear * v_strib)) ** 2)
        )
        tau_fric_l = (f_coul + f_strib) * jnp.tanh(
            dql / jnp.asarray(0.04, dtype=dt_type)
        ) + jnp.asarray(0.08, dtype=dt_type) * dql

        # Structural bracket mount mode excited by reaction torque & high-frequency dtwist
        # xs in meters-equivalent strain displacement -> strain_ue = 1e6 * xs
        tau_react = (
            tau_spring
            - tau_ff
            - jnp.asarray(3.2, dtype=dt_type)
            * xi[1]
            * jnp.sin(
                jnp.asarray(0.45, dtype=dt_type) * ql
                + jnp.asarray(0.3, dtype=dt_type) * jnp.asarray(i_sub, dtype=dt_type)
            )
        )
        acc_st = (
            jnp.asarray(38.0, dtype=dt_type) * tau_react
            - jnp.asarray(2.0, dtype=dt_type) * zeta_st * w_st * vs
            - (w_st * w_st) * xs
        )
        vsn = vs + h * acc_st
        xsn = xs + h * vsn

        # Coupled 2-mass kinematics (structural mount flex couples subtly back into load frame)
        ddqm = (
            tau_em - (tau_spring / gear) - jnp.asarray(0.00045, dtype=dt_type) * dqm
        ) / j_m
        ddql = (
            tau_spring
            - tau_fric_l
            - tau_ff
            - jnp.asarray(2.4, dtype=dt_type) * xi[1]
            - jnp.asarray(180.0, dtype=dt_type) * xsn
        ) / j_l
        dqmn = dqm + h * ddqm
        qmn = qm + h * dqmn
        dqln = dql + h * ddql
        qln = ql + h * dqln

        # End-winding AC eddy loss + 2-node electrothermal step (accelerated thermal responsiveness on burst horizon)
        f_elec_norm = jnp.abs(dqmn) / jnp.asarray(220.0, dtype=dt_type)
        k_ac = jnp.asarray(1.0, dtype=dt_type) + k_ac_g * (
            f_elec_norm * f_elec_norm
        ) / (
            jnp.asarray(1.0, dtype=dt_type)
            + jnp.asarray(0.35, dtype=dt_type) * f_elec_norm * f_elec_norm
        )
        r_hot = r20 * (
            jnp.asarray(1.0, dtype=dt_type)
            + jnp.asarray(0.00393, dtype=dt_type)
            * (tew - jnp.asarray(20.0, dtype=dt_type))
        )
        p_cu = jnp.asarray(1.5, dtype=dt_type) * r_hot * k_ac * (iqn * iqn + idn * idn)
        p_eddy_mag = (
            jnp.asarray(0.045, dtype=dt_type)
            * (iqn * iqn + jnp.asarray(1.6, dtype=dt_type) * idn * idn)
            * (f_elec_norm + jnp.asarray(0.15, dtype=dt_type))
        )
        # Compact burst-horizon thermal capacities reflecting intense end-winding hotspot & rotor skin heating
        dtew = (
            p_cu
            - jnp.asarray(1.85, dtype=dt_type)
            * (tew - jnp.asarray(35.0, dtype=dt_type))
        ) / jnp.asarray(1.45, dtype=dt_type)
        dtmag = (
            p_eddy_mag
            + jnp.asarray(0.42, dtype=dt_type) * (tew - tmag)
            - jnp.asarray(0.30, dtype=dt_type)
            * (tmag - jnp.asarray(35.0, dtype=dt_type))
        ) / jnp.asarray(2.10, dtype=dt_type)
        tewn = tew + h * dtew
        tmagn = tmag + h * dtmag
        return jnp.stack([qmn, dqmn, qln, dqln, xsn, vsn, tewn, tmagn, iqn, idn])

    z_next = jax.lax.fori_loop(0, 4, _substep, z_t)
    qmn, dqmn, qln, dqln, xsn, vsn, tewn, tmagn, iqn, idn = (
        z_next[0],
        z_next[1],
        z_next[2],
        z_next[3],
        z_next[4],
        z_next[5],
        z_next[6],
        z_next[7],
        z_next[8],
        z_next[9],
    )
    twist_rad = (qmn / gear) - qln
    dtwist_rad_s = (dqmn / gear) - dqln
    strain_ue = jnp.asarray(1e6, dtype=dt_type) * xsn

    obs_next = jnp.stack(
        [
            qln,
            dqln,
            dtwist_rad_s,
            jnp.asarray(1e3, dtype=dt_type) * twist_rad,
            iqn,
            idn,
            tewn,
            strain_ue,
        ]
    )

    # Irreversible NdFeB demagnetization knee B_min(T_mag, i_d, i_q_armature) >= 0.25 T
    br_hot = br20 * (
        jnp.asarray(1.0, dtype=dt_type)
        - jnp.asarray(0.0012, dtype=dt_type)
        * (tmagn - jnp.asarray(20.0, dtype=dt_type))
    )
    temp_knee_pen = jnp.asarray(0.0046, dtype=dt_type) * _smooth_pos(
        tmagn
        - (
            jnp.asarray(82.0, dtype=dt_type)
            + jnp.asarray(18.0, dtype=dt_type) * theta[11]
        ),
        0.25,
    )
    b_min_t = (
        br_hot * jnp.asarray(0.54, dtype=dt_type)
        + uh_bonus
        + jnp.asarray(0.036, dtype=dt_type) * idn
        - jnp.asarray(0.0042, dtype=dt_type)
        * jnp.sqrt(iqn * iqn + jnp.asarray(0.25, dtype=dt_type))
        - temp_knee_pen
    )

    # 9-channel closed-loop control residual vector y_t (ideal zero-cost target = 0.0)
    pos_err = qln - q_ref
    vel_err = (dqln - dq_ref) * jnp.asarray(0.10, dtype=dt_type)
    notch_strain_res = (vsn / w_st) * jnp.asarray(220.0, dtype=dt_type)
    twist_osc_res = dtwist_rad_s * jnp.asarray(0.018, dtype=dt_type)
    iq_effort = iqn * jnp.asarray(0.0012, dtype=dt_type)
    id_effort = idn * jnp.asarray(0.0035, dtype=dt_type)
    power_thermal_rate = jnp.sqrt(
        iqn * iqn + idn * idn + jnp.asarray(1e-4, dtype=dt_type)
    ) * jnp.asarray(0.0010, dtype=dt_type)
    demag_viol = jnp.asarray(8.0, dtype=dt_type) * _smooth_pos(
        jnp.asarray(0.25, dtype=dt_type) - b_min_t,
        0.003,
    )
    ew_therm_viol = jnp.asarray(0.25, dtype=dt_type) * _smooth_pos(
        tewn - jnp.asarray(155.0, dtype=dt_type),
        0.15,
    )

    y_t = jnp.stack(
        [
            pos_err,
            vel_err,
            notch_strain_res,
            twist_osc_res,
            iq_effort,
            id_effort,
            power_thermal_rate,
            demag_viol,
            ew_therm_viol,
        ]
    )
    return z_next, obs_next, y_t


qdd_plant_step.init_plant = _qdd_init_plant  # type: ignore[attr-defined]


def qdd_policy_law_check(
    spec: PolicySpec,
    model: Any,
    synth: tuple[np.ndarray, np.ndarray, np.ndarray],
) -> dict[str, float]:
    """Tier-3 closed-loop physics & Simplex safety audit for `qdd-active-notch-thermal-simplex-policy@1.0`."""
    th_arr, ob_arr, sq_arr = synth
    y_pred, _ = model.predict_batched((th_arr, ob_arr, sq_arr))
    if not np.all(np.isfinite(y_pred)):
        raise ContractV3Refused(
            "v3_policy_rollout_nonfinite", f"{spec.challenge_id}: non-finite rollout"
        )

    max_pos_err = float(np.max(np.abs(y_pred[:, :, 0])))
    max_strain_kue = float(np.max(np.abs(y_pred[:, :, 2])))
    max_demag_pen = float(np.max(y_pred[:, :, 7]))
    max_therm_pen = float(np.max(y_pred[:, :, 8]))

    if max_pos_err > 5.5 or max_strain_kue > 30.0:
        raise ContractV3Refused(
            "v3_physics_law_closed_loop_unstable",
            f"pos_err={max_pos_err:.3f}, strain_kue={max_strain_kue:.3f}",
        )
    if max_demag_pen > 1.45:
        raise ContractV3Refused(
            "v3_physics_law_closed_loop_unstable",
            f"demag_simplex_breach={max_demag_pen:.3f}",
        )
    if max_therm_pen > 2.50:
        raise ContractV3Refused(
            "v3_physics_law_closed_loop_unstable",
            f"ew_thermal_simplex_breach={max_therm_pen:.3f}",
        )

    # Quiescent zero-error stability probe: equilibrium initial state + zero reference must not chatter/diverge
    n_q = min(8, len(th_arr))
    ob_idle = np.zeros((n_q, spec.d_obs), dtype=spec.np_dtype)
    ob_idle[:, 6] = 65.0
    rf_idle = np.zeros((n_q, spec.horizon, spec.d_ref), dtype=spec.np_dtype)
    y_idle, _ = model.predict_batched((th_arr[:n_q], ob_idle, rf_idle))
    idle_drift = float(np.max(np.abs(y_idle[:, :, 0])))
    if not np.isfinite(idle_drift) or idle_drift > 0.75:
        raise ContractV3Refused(
            "v3_physics_law_closed_loop_unstable",
            f"idle_quiescence_drift={idle_drift:.4f}",
        )

    # Restoring tracking response law: kinematically consistent S-curve command (dq_ref = d(q_ref)/dt)
    t_s = np.arange(spec.horizon, dtype=np.float64) * float(spec.dt_s)
    tau_r = 0.012
    s_curve = 0.5 * (1.0 + np.tanh((t_s - 0.016) / tau_r))
    ds_curve = 0.5 * (1.0 - np.tanh((t_s - 0.016) / tau_r) ** 2) / tau_r
    rf_pos = np.zeros((n_q, spec.horizon, spec.d_ref), dtype=spec.np_dtype)
    rf_neg = np.zeros((n_q, spec.horizon, spec.d_ref), dtype=spec.np_dtype)
    rf_pos[:, :, 0] = 0.35 * s_curve[None, :]
    rf_pos[:, :, 1] = 0.35 * ds_curve[None, :]
    rf_neg[:, :, 0] = -0.35 * s_curve[None, :]
    rf_neg[:, :, 1] = -0.35 * ds_curve[None, :]
    y_pos, _ = model.predict_batched((th_arr[:n_q], ob_idle, rf_pos))
    y_neg, _ = model.predict_batched((th_arr[:n_q], ob_idle, rf_neg))
    # q_load = y[..., 0] + q_ref
    q_end_pos = float(np.mean(y_pos[:, -12:, 0] + rf_pos[:, -12:, 0]))
    q_end_neg = float(np.mean(y_neg[:, -12:, 0] + rf_neg[:, -12:, 0]))
    if q_end_pos <= q_end_neg + 1e-3:
        raise ContractV3Refused(
            "v3_physics_law_closed_loop_unstable",
            f"non_restoring_tracking_response: q_pos={q_end_pos:.4f} <= q_neg={q_end_neg:.4f}",
        )

    return {
        "max_pos_err_rad": max_pos_err,
        "max_notch_strain_kue": max_strain_kue,
        "max_demag_penalty": max_demag_pen,
        "idle_quiescence_drift_rad": idle_drift,
        "step_response_delta_rad": q_end_pos - q_end_neg,
    }
