"""Closed-loop 20 Hz CoWoS 4-pin Q-DEIM + HBM4 + bowed-TIM CDU pump/valve plant & laws (Door 10, v1.0)."""

from __future__ import annotations

from typing import Any

import jax
import jax.numpy as jnp
import numpy as np

from carbon.jax_exam_v3.contract_v3 import ContractV3Refused, PolicySpec


def _smooth_pos(x: jax.Array, eps: float = 1e-5) -> jax.Array:
    dt = x.dtype
    e = jnp.asarray(eps, dtype=dt)
    half = jnp.asarray(0.5, dtype=dt)
    return half * (x + jnp.sqrt(x * x + e * e))


def _cooling_init_plant(
    theta: jax.Array,
    obs_0: jax.Array,
    xi: jax.Array,
    _kit: dict[str, jax.Array],
) -> tuple[jax.Array, jax.Array]:
    """Initialize 11-state conjugate logic-quadrant + HBM4 + spreader + coolant + valve plant from `obs_0`."""
    dt = obs_0.dtype
    diodes = obs_0[:4]
    t_in = obs_0[4]
    t_out = obs_0[5]
    q_meas = obs_0[7]
    split_meas = obs_0[8]
    # True interior quadrant logic peaks sit above perimeter Q-DEIM pins depending on TIM resistance & liftoff
    r_tim_scale = theta[0] / jnp.asarray(25.0, dtype=dt)
    liftoff = theta[1] * (
        jnp.asarray(1.0, dtype=dt) + jnp.asarray(0.25, dtype=dt) * xi[0]
    )
    skew_vec = jnp.asarray([1.0, 1.18, 0.94, 1.32], dtype=dt) * (
        jnp.asarray(4.2, dtype=dt)
        + jnp.asarray(2.6, dtype=dt) * r_tim_scale
        + jnp.asarray(24.0, dtype=dt) * liftoff
    )
    t_logic0 = diodes + skew_vec
    t_hbm0 = diodes - jnp.asarray(1.6, dtype=dt) + jnp.asarray(4.0, dtype=dt) * liftoff
    t_spread0 = jnp.mean(diodes) - jnp.asarray(2.5, dtype=dt)
    t_cool0 = jnp.asarray(0.5, dtype=dt) * (t_in + t_out)
    z0 = jnp.concatenate(
        [t_logic0, t_hbm0, jnp.stack([t_spread0, t_cool0, q_meas, split_meas])]
    )
    return z0, obs_0


def cooling_plant_step(
    z_t: jax.Array,
    obs_t: jax.Array,
    u_applied_t: jax.Array,
    ref_t: jax.Array,
    theta: jax.Array,
    xi: jax.Array,
    kit: dict[str, jax.Array],
) -> tuple[jax.Array, jax.Array, jax.Array]:
    """2x-substepped (`25 ms`) 21x21-modal CoWoS + HBM4 + bowed-TIM + nonlinear jet Nusselt + cubic pump plant.

    theta (10):
      0: r_tim_eff_mm2_k_w       [8.5, 52.0]
      1: corner_liftoff_ratio    [0.0, 0.08]
      2: k_hyd_plate_kpa_lpm2    [2.4, 7.2]
      3: uqd_cv_factor           [0.58, 1.15]
      4: h_jet_gain_kw_m2k       [18.0, 44.0]
      5: c_silicon_j_per_k       [3.8, 8.6]
      6: glycol_frac             [0.0, 0.35]
      7: t_inlet_nom_c           [22.0, 38.0]
      8: leak_base_w             [14.0, 46.0]
      9: coldplate_arch_disc     {0, 1} (0: microchannel-skived, 1: pinfin-split-jet)

    obs_t (10):
      [diode_ne_c, diode_nw_c, diode_sw_c, diode_se_c, t_in_c, t_out_c, dp_sled_kpa, flow_lpm, split_pos, bow_proxy]
      (NOTE: true interior 4-quadrant logic peaks & 4 HBM4 junction peaks are HIDDEN from `obs_t`!)

    ref_t (5):
      [p_q1_w, p_q2_w, p_q3_w, p_q4_w, t_logic_target_c]

    u_applied_t (2):
      [flow_cmd_lpm, jet_hbm_split_valve]

    xi (4, hidden disturbance in sealed evaluation):
      [tim_pumpout_skew, uqd_clog_delta, glycol_drift, hbm_power_burst_rel]
    """
    dt_type = z_t.dtype
    dt_full = kit["dt"][0]
    h = dt_full * jnp.asarray(0.5, dtype=dt_type)

    r_tim = theta[0] * (
        jnp.asarray(1.0, dtype=dt_type) + jnp.asarray(0.24, dtype=dt_type) * xi[0]
    )
    liftoff = _smooth_pos(theta[1] + jnp.asarray(0.022, dtype=dt_type) * xi[0], 1e-4)
    k_hyd = theta[2]
    uqd_cv = theta[3] * (
        jnp.asarray(1.0, dtype=dt_type)
        - jnp.asarray(0.28, dtype=dt_type) * _smooth_pos(xi[1], 1e-4)
    )
    h_jet0 = theta[4] * (
        jnp.asarray(1.0, dtype=dt_type) + jnp.asarray(0.14, dtype=dt_type) * theta[9]
    )
    c_si = theta[5]
    gly = _smooth_pos(theta[6] + jnp.asarray(0.08, dtype=dt_type) * xi[2], 1e-4)
    t_in = theta[7] + jnp.asarray(0.6, dtype=dt_type) * jnp.sin(
        obs_t[4] * jnp.asarray(0.11, dtype=dt_type)
    )
    leak0 = theta[8]

    p_quads = ref_t[:4]
    t_target = ref_t[4]
    q_cmd, split_cmd = u_applied_t[0], u_applied_t[1]

    # Asymmetric bowed-TIM corner contact resistances across 4 quadrants (Q4 SE corner most vulnerable to liftoff)
    corner_mult = jnp.asarray(
        [1.0, 1.12, 0.96, 1.38], dtype=dt_type
    ) + liftoff * jnp.asarray([2.2, 5.4, 1.8, 11.5], dtype=dt_type)
    # mm^2*K/W over 225 mm^2 per quadrant -> K/W
    r_jc_quad = (r_tim * corner_mult) / jnp.asarray(225.0, dtype=dt_type)

    # Lateral inter-quadrant silicon/interposer coupling matrix
    k_lat = jnp.asarray(
        [
            [-2.4, 0.95, 0.50, 0.95],
            [0.95, -2.4, 0.95, 0.50],
            [0.50, 0.95, -2.4, 0.95],
            [0.95, 0.50, 0.95, -2.4],
        ],
        dtype=dt_type,
    )
    # Modal Q-DEIM perimeter diode observation weights (interior peak attenuated at perimeter pins!)
    w_qdeim_logic = jnp.asarray(
        [
            [0.64, 0.11, 0.03, 0.10],
            [0.10, 0.63, 0.11, 0.03],
            [0.03, 0.11, 0.65, 0.09],
            [0.11, 0.03, 0.10, 0.61],
        ],
        dtype=dt_type,
    )

    def _substep(_i: int, st: jax.Array) -> jax.Array:
        tl = st[:4]
        thbm = st[4:8]
        tsp, tcool, qf, spf = st[8], st[9], st[10], st[11]

        # Actuator hydraulic/valve dynamics (~35 ms time constant)
        qfn = qf + jnp.asarray(0.55, dtype=dt_type) * (q_cmd - qf)
        spfn = spf + jnp.asarray(0.60, dtype=dt_type) * (split_cmd - spf)

        # Glycol property penalty on specific heat & convective Pr/Re heat transfer
        cp_lpm = jnp.asarray(69.7, dtype=dt_type) * (
            jnp.asarray(1.0, dtype=dt_type) - jnp.asarray(0.32, dtype=dt_type) * gly
        )
        gly_htc = (
            jnp.asarray(1.0, dtype=dt_type) - jnp.asarray(0.38, dtype=dt_type) * gly
        )

        # Nonlinear developing-jet Nusselt transition knee around Q_jet ~ 1.45 LPM
        q_logic = qfn * spfn
        q_hbm = qfn * (jnp.asarray(1.0, dtype=dt_type) - spfn)
        jet_knee = jnp.asarray(0.5, dtype=dt_type) * (
            jnp.asarray(1.0, dtype=dt_type)
            + jnp.tanh(
                (q_logic - jnp.asarray(1.35, dtype=dt_type))
                / jnp.asarray(0.42, dtype=dt_type)
            )
        )
        g_conv_logic = (
            (h_jet0 / jnp.asarray(28.0, dtype=dt_type))
            * gly_htc
            * (
                jnp.asarray(1.65, dtype=dt_type)
                * jnp.power(_smooth_pos(q_logic, 0.05), 0.52)
                + jnp.asarray(2.35, dtype=dt_type)
                * jet_knee
                * jnp.power(_smooth_pos(q_logic, 0.05), 0.78)
            )
        )
        g_conv_hbm = (
            (h_jet0 / jnp.asarray(34.0, dtype=dt_type))
            * gly_htc
            * jnp.asarray(2.15, dtype=dt_type)
            * jnp.power(_smooth_pos(q_hbm, 0.05), 0.64)
        )

        # Exponential silicon subthreshold leakage positive feedback P_leak(T)
        p_leak_q = (leak0 * jnp.asarray(0.25, dtype=dt_type)) * jnp.exp(
            jnp.clip(
                (tl - jnp.asarray(65.0, dtype=dt_type))
                * jnp.asarray(0.026, dtype=dt_type),
                -1.2,
                1.6,
            )
        )
        p_tot_q = p_quads + p_leak_q

        # 4 Logic Quadrants -> Spreader/Coldplate
        q_to_sp = (tl - tsp) / r_jc_quad
        dtl = (p_tot_q + (k_lat @ tl) - q_to_sp) / c_si
        tln = tl + h * dtl

        # 4 HBM4 Stacks (each gets ~16% of adjacent quadrant memory-traffic heat + xi[3] burst + lateral bleed from logic)
        p_hbm_q = (
            jnp.asarray(18.0, dtype=dt_type)
            + jnp.asarray(0.135, dtype=dt_type) * p_quads
        ) * (jnp.asarray(1.0, dtype=dt_type) + jnp.asarray(0.28, dtype=dt_type) * xi[3])
        q_bleed = jnp.asarray(0.48, dtype=dt_type) * (tln - thbm)
        q_hbm_cool = g_conv_hbm * (thbm - tcool)
        dthbm = (p_hbm_q + q_bleed - q_hbm_cool) / (
            jnp.asarray(0.72, dtype=dt_type) * c_si
        )
        thbmn = thbm + h * dthbm

        # Copper spreader / baseplate node + bulk coolant residence node
        q_sp_cool = jnp.asarray(4.0, dtype=dt_type) * g_conv_logic * (tsp - tcool)
        dtsp = (jnp.sum(q_to_sp) - q_sp_cool - jnp.sum(q_bleed)) / (
            jnp.asarray(2.4, dtype=dt_type) * c_si
        )
        tspn = tsp + h * dtsp

        q_total_fluid = q_sp_cool + jnp.sum(q_hbm_cool)
        advect = (
            cp_lpm
            * _smooth_pos(qfn, 0.15)
            * jnp.asarray(2.0, dtype=dt_type)
            * (tcool - t_in)
        )
        dtcool = (q_total_fluid - advect) / jnp.asarray(14.0, dtype=dt_type)
        tcooln = tcool + h * dtcool
        return jnp.concatenate([tln, thbmn, jnp.stack([tspn, tcooln, qfn, spfn])])

    z_next = jax.lax.fori_loop(0, 2, _substep, z_t)
    tln = z_next[:4]
    thbmn = z_next[4:8]
    tspn, tcooln, qfn, spfn = z_next[8], z_next[9], z_next[10], z_next[11]

    t_out = t_in + jnp.asarray(2.0, dtype=dt_type) * _smooth_pos(tcooln - t_in, 0.02)
    # Sled pressure drop: plate split channels + blind-mate UQD (`1 / Cv^2`) + glycol viscosity multiplier
    visc_mult = jnp.asarray(1.0, dtype=dt_type) + jnp.asarray(0.85, dtype=dt_type) * gly
    split_pen = jnp.asarray(1.0, dtype=dt_type) + jnp.asarray(1.4, dtype=dt_type) * (
        (spfn - jnp.asarray(0.62, dtype=dt_type)) ** 2
    )
    r_uqd = jnp.asarray(9.5, dtype=dt_type) / (
        uqd_cv * uqd_cv + jnp.asarray(0.04, dtype=dt_type)
    )
    dp_kpa = visc_mult * (k_hyd * split_pen + r_uqd) * (qfn * qfn)
    p_pump_w = (dp_kpa * qfn) / jnp.asarray(60.0 * 0.68, dtype=dt_type)

    # Perimeter 4-pin Q-DEIM diodes (blend of logic quadrants, HBM4, and spreader — true peak is hidden inside!)
    diodes_next = (
        (w_qdeim_logic @ tln)
        + jnp.asarray(0.06, dtype=dt_type) * thbmn
        + jnp.asarray(0.06, dtype=dt_type) * tspn
    )
    bow_proxy = liftoff * (
        jnp.asarray(1.0, dtype=dt_type)
        + jnp.asarray(0.008, dtype=dt_type)
        * (jnp.mean(diodes_next) - jnp.asarray(40.0, dtype=dt_type))
    )

    obs_next = jnp.concatenate(
        [
            diodes_next,
            jnp.stack([t_in, t_out, dp_kpa, qfn, spfn, bow_proxy]),
        ]
    )

    # Smooth max of 4 logic quadrants & 4 HBM4 stacks (C1 differentiable soft-max temperature peak)
    tau_sm = jnp.asarray(0.65, dtype=dt_type)
    tl_anchor = jnp.mean(tln)
    t_logic_peak = tl_anchor + tau_sm * jnp.log(
        jnp.sum(jnp.exp((tln - tl_anchor) / tau_sm))
    )
    th_anchor = jnp.mean(thbmn)
    t_hbm_peak = th_anchor + tau_sm * jnp.log(
        jnp.sum(jnp.exp((thbmn - th_anchor) / tau_sm))
    )

    # 9-channel closed-loop control residual vector y_t (ideal zero-cost target = 0.0)
    # Optimal energy-aware thermal control hugs target headroom without breaching 88 C logic / 82 C HBM4 ceilings
    logic_track_res = (t_logic_peak - t_target) * jnp.asarray(0.12, dtype=dt_type)
    hbm_track_res = (
        t_hbm_peak - (t_target - jnp.asarray(6.0, dtype=dt_type))
    ) * jnp.asarray(0.12, dtype=dt_type)
    quad_skew_res = jnp.sqrt(
        jnp.mean((tln - jnp.mean(tln)) ** 2) + jnp.asarray(1e-4, dtype=dt_type)
    ) * jnp.asarray(0.15, dtype=dt_type)
    pump_work_res = p_pump_w * jnp.asarray(0.085, dtype=dt_type)
    flow_effort_res = (qfn - jnp.asarray(0.80, dtype=dt_type)) * jnp.asarray(
        0.16, dtype=dt_type
    )
    valve_center_res = (spfn - jnp.asarray(0.62, dtype=dt_type)) * jnp.asarray(
        0.45, dtype=dt_type
    )
    logic_ceil_viol = jnp.asarray(0.85, dtype=dt_type) * _smooth_pos(
        t_logic_peak - jnp.asarray(88.0, dtype=dt_type),
        0.12,
    )
    hbm_ceil_viol = jnp.asarray(0.95, dtype=dt_type) * _smooth_pos(
        t_hbm_peak - jnp.asarray(82.0, dtype=dt_type),
        0.12,
    )
    dp_cav_viol = jnp.asarray(0.04, dtype=dt_type) * _smooth_pos(
        dp_kpa - jnp.asarray(240.0, dtype=dt_type),
        0.5,
    )

    y_t = jnp.stack(
        [
            logic_track_res,
            hbm_track_res,
            quad_skew_res,
            pump_work_res,
            flow_effort_res,
            valve_center_res,
            logic_ceil_viol,
            hbm_ceil_viol,
            dp_cav_viol,
        ]
    )
    return z_next, obs_next, y_t


cooling_plant_step.init_plant = _cooling_init_plant  # type: ignore[attr-defined]


def cooling_policy_law_check(
    spec: PolicySpec,
    model: Any,
    synth: tuple[np.ndarray, np.ndarray, np.ndarray],
) -> dict[str, float]:
    """Tier-3 closed-loop thermal Simplex & monotonic cooling response audit (Door 10, v1.0)."""
    th_arr, ob_arr, sq_arr = synth
    y_pred, _ = model.predict_batched((th_arr, ob_arr, sq_arr))
    if not np.all(np.isfinite(y_pred)):
        raise ContractV3Refused(
            "v3_policy_rollout_nonfinite", f"{spec.challenge_id}: non-finite rollout"
        )

    max_logic_viol = float(np.max(y_pred[:, :, 6]))
    max_hbm_viol = float(np.max(y_pred[:, :, 7]))
    max_track = float(np.max(np.abs(y_pred[:, :, 0])))
    if max_track > 6.5 or max_logic_viol > 14.0 or max_hbm_viol > 14.0:
        raise ContractV3Refused(
            "v3_physics_law_closed_loop_unstable",
            f"track={max_track:.3f}, logic_viol={max_logic_viol:.3f}, hbm_viol={max_hbm_viol:.3f}",
        )

    # Monotonic demand response law: raising all 4 quadrant powers +85 W must increase mean delivered flow effort
    n_p = min(16, len(th_arr))
    sq_lo = sq_arr[:n_p].copy()
    sq_hi = sq_arr[:n_p].copy()
    sq_lo[:, :, :4] = np.clip(sq_lo[:, :, :4] * 0.55, 48.0, 95.0)
    sq_hi[:, :, :4] = np.clip(sq_lo[:, :, :4] + 85.0, 133.0, 192.0)
    y_lo, _ = model.predict_batched((th_arr[:n_p], ob_arr[:n_p], sq_lo))
    y_hi, _ = model.predict_batched((th_arr[:n_p], ob_arr[:n_p], sq_hi))
    flow_res_lo = float(np.mean(y_lo[:, 6:, 4]))
    flow_res_hi = float(np.mean(y_hi[:, 6:, 4]))
    if flow_res_hi < flow_res_lo - 1e-3:
        raise ContractV3Refused(
            "v3_physics_law_closed_loop_unstable",
            f"non_monotonic_cooling_flow: hi={flow_res_hi:.4f} < lo={flow_res_lo:.4f}",
        )

    return {
        "max_logic_ceiling_penalty": max_logic_viol,
        "max_hbm4_ceiling_penalty": max_hbm_viol,
        "mean_flow_res_delta_burst": flow_res_hi - flow_res_lo,
    }
