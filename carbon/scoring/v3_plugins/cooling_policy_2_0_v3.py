"""Supervisory rack-CDU cooling policy (4 sleds, pump + 4 simplex valves): public plugin for 2.0.

This is the local miner copy. The plant dynamics are the door plant evaluated at its nominal parameter
centres (xi = 0), with the same slow drift laws. Per-draw parameter variation, observation noise and regime
shifts exist only on the door side: this local plant uses `xi` only times zero.

The door's step objective is not in this file. At the door each step is penalised for pump power, for
junction over-temperature and supply-to-return over-pressure against the per-draw limits, and for valve movement;
its form and weights are door-side. Locally, output channels 0 (step objective) and 1 (limit breach) are a
LOCAL PLACEHOLDER of zeros, so local training and preflight do not reproduce door values on those channels.
Channels 2-5 are local physical quantities: mean junction over-temperature [C], supply-to-return
over-pressure [kPa], pump speed command, valve movement magnitude. Scoring needs door-side material and is refused locally.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import jax
import jax.numpy as jnp
import numpy as np

from carbon.jax_exam_v3.contract_v3 import ContractV3Refused, PolicySpec

ZONES = 4
# Actuators
Q_MIN = 0.18
Q_SLEW = 0.45
V_MIN = 0.045
V_MAX = 0.82
V_SLEW = 0.1
V_LEAK = 0.015
# Hydraulics
MU_GLY_COEFF = 0.85
C_DP = 0.13
# Thermal interface and convection
R_FLAT = 0.0052
P_KNEE_W = 900.0
DP_KNEE_W = 60.0
P_SCALE_W = 700.0
BOW_EXPONENT = 1.35
R_CU = 0.0028
C_CONV = 0.065
GAMMA_CONV = 0.8
Q_FLOOR_LPM = 0.3
# Nominal parameter centres
UA_CDU_C = 1600.0
T_FWS_C = 20.5
R_BOW_C = 0.0085
K_HYD_C = 1.55
C_TH_C = 97.0
C_BUF_C = 14500.0


def _spos(x: jax.Array, eps: float) -> jax.Array:
    dt = x.dtype
    e = jnp.asarray(eps, dtype=dt)
    return jnp.asarray(0.5, dtype=dt) * (x + jnp.sqrt(x * x + e * e))


def _bnd(x: jax.Array, lo: float | jax.Array, hi: float | jax.Array) -> jax.Array:
    dt = x.dtype
    return jnp.minimum(
        jnp.asarray(hi, dtype=dt), jnp.maximum(jnp.asarray(lo, dtype=dt), x)
    )


def _r_tim(p_z: jax.Array, r_bow: jax.Array) -> jax.Array:
    dt = p_z.dtype
    exc = _spos(p_z - jnp.asarray(P_KNEE_W, dtype=dt), DP_KNEE_W)
    return jnp.asarray(R_FLAT, dtype=dt) + r_bow * jnp.power(
        jnp.maximum(
            exc / jnp.asarray(P_SCALE_W, dtype=dt), jnp.asarray(1e-6, dtype=dt)
        ),
        jnp.asarray(BOW_EXPONENT, dtype=dt),
    )


def _project_valves(v_raw: jax.Array) -> jax.Array:
    dt = v_raw.dtype
    v1 = _bnd(v_raw, V_MIN, V_MAX)
    v1 = v1 / jnp.maximum(jnp.sum(v1), jnp.asarray(1e-9, dtype=dt))
    v2 = _bnd(v1, V_MIN, V_MAX)
    return v2 / jnp.maximum(jnp.sum(v2), jnp.asarray(1e-9, dtype=dt))


def _nominal_params(
    xi: jax.Array,
    t_step: jax.Array,
) -> tuple[jax.Array, jax.Array, jax.Array, jax.Array, jax.Array, jax.Array]:
    """Step-t plant parameters at the nominal centres, with the slow drift laws (K_hyd, R_bow, T_fws).

    `xi` enters only times zero: it keeps the centre vectors traced values rather than array constants, so the
    local static audit counts the same constant bytes as the door.
    """
    dt = t_step.dtype
    z = ZONES
    x0 = xi[0] * jnp.asarray(0.0, dtype=dt)
    rb0 = jnp.broadcast_to(jnp.asarray(R_BOW_C, dtype=dt) + x0, (z,))
    kh0 = jnp.broadcast_to(jnp.asarray(K_HYD_C, dtype=dt) + x0, (z,))
    c_th = jnp.broadcast_to(jnp.asarray(C_TH_C, dtype=dt) + x0, (z,))
    c_buf = jnp.asarray(C_BUF_C, dtype=dt) + x0
    phase = jnp.asarray(math.pi, dtype=dt)
    two_pi = jnp.asarray(2.0 * math.pi, dtype=dt)
    kh_t = kh0 * (
        jnp.asarray(1.0, dtype=dt)
        + jnp.asarray(0.050, dtype=dt)
        * jnp.sin(two_pi * t_step / jnp.asarray(84.0, dtype=dt) + phase)
    )
    rb_t = rb0 * (
        jnp.asarray(1.0, dtype=dt)
        + jnp.asarray(0.030, dtype=dt)
        * jnp.cos(two_pi * t_step / jnp.asarray(96.0, dtype=dt) + phase)
    )
    tfws_t = jnp.asarray(T_FWS_C, dtype=dt) + jnp.asarray(1.15, dtype=dt) * jnp.sin(
        two_pi * t_step / jnp.asarray(64.0, dtype=dt) + phase
    )
    ua_t = jnp.asarray(UA_CDU_C, dtype=dt) + x0
    return rb_t, kh_t, ua_t, tfws_t, c_th, c_buf


def _init_plant(
    theta: jax.Array,
    obs_0: jax.Array,
    xi: jax.Array,
    _kit: Mapping[str, jax.Array],
) -> tuple[jax.Array, jax.Array]:
    dt = obs_0.dtype
    z = ZONES
    q_max = jnp.maximum(theta[1], jnp.asarray(5.0, dtype=dt))
    q0 = jnp.clip(
        obs_0[z + 4] / q_max, jnp.asarray(Q_MIN, dtype=dt), jnp.asarray(1.0, dtype=dt)
    )
    v0 = _project_valves(obs_0[z + 5 : 2 * z + 5])
    p_now0 = obs_0[2 * z + 5 : 3 * z + 5]
    rb0 = _nominal_params(xi, jnp.asarray(0.0, dtype=dt))[0]
    tp0 = obs_0[:z] - p_now0 * _r_tim(p_now0, rb0)
    z0 = jnp.concatenate(
        [
            jnp.stack([q0]),
            v0,
            tp0,
            jnp.stack([obs_0[z + 1], jnp.asarray(0.0, dtype=dt)]),
        ]
    )
    return z0, obs_0


def cooling_plant_step_v20(z_t, obs_t, u_applied_t, ref_t, theta, xi, kit):
    """PolicySpec.plant_step_fn (with .init_plant) for 2.0, at the nominal centres (`xi` enters only times zero)."""
    del kit
    dt = z_t.dtype
    z = ZONES
    cp = jnp.maximum(theta[0], jnp.asarray(20.0, dtype=dt))
    q_max = jnp.maximum(theta[1], jnp.asarray(5.0, dtype=dt))
    tj_lim = theta[2]
    dp_lim = theta[3]
    gly = jnp.clip(theta[4], jnp.asarray(0.0, dtype=dt), jnp.asarray(0.45, dtype=dt))
    mu_rel = jnp.asarray(1.0, dtype=dt) + jnp.asarray(MU_GLY_COEFF, dtype=dt) * gly

    q_act = z_t[0]
    v_act = z_t[1 : 1 + z]
    tp_prev = z_t[1 + z : 1 + 2 * z]
    ts_prev = z_t[1 + 2 * z]
    step_idx = z_t[2 + 2 * z]
    u_q_cmd = u_applied_t[0]
    logits_part = u_applied_t[1 : 1 + z - 1]

    p_now = obs_t[2 * z + 5 : 3 * z + 5]
    p_next = ref_t[:z]
    rb_t, kh_t, ua_t, t_fws_t, c_th, c_buf = _nominal_params(xi, step_idx)

    # Actuator slews: VFD pump + simplex valves
    q_hdr = jnp.clip(
        u_q_cmd,
        jnp.maximum(
            jnp.asarray(Q_MIN, dtype=dt), q_act - jnp.asarray(Q_SLEW, dtype=dt)
        ),
        jnp.minimum(jnp.asarray(1.0, dtype=dt), q_act + jnp.asarray(Q_SLEW, dtype=dt)),
    )
    logits_full = jnp.concatenate([logits_part, jnp.zeros((1,), dtype=dt)])
    v_tgt = _project_valves(jax.nn.softmax(logits_full))
    v_hdr = _project_valves(v_act + jnp.clip(v_tgt - v_act, -V_SLEW, V_SLEW))

    q_tot = q_hdr * q_max
    cond = (v_hdr + jnp.asarray(V_LEAK, dtype=dt)) / jnp.sqrt(
        jnp.maximum(mu_rel * kh_t, jnp.asarray(0.05, dtype=dt))
    )
    cond_sum = jnp.sum(cond)
    q_z = q_tot * (cond / jnp.maximum(cond_sum, jnp.asarray(1e-6, dtype=dt)))
    dp_kpa = jnp.asarray(C_DP, dtype=dt) * jnp.square(
        q_tot / jnp.maximum(cond_sum, jnp.asarray(0.10, dtype=dt))
    )
    r_tim = _r_tim(p_now, rb_t)
    r_conv = jnp.asarray(R_CU, dtype=dt) + jnp.asarray(C_CONV, dtype=dt) / jnp.power(
        jnp.maximum(q_z, jnp.asarray(Q_FLOOR_LPM, dtype=dt)),
        jnp.asarray(GAMMA_CONV, dtype=dt),
    )
    cap_z = jnp.maximum(q_z * cp, jnp.asarray(1.0, dtype=dt))
    eff_p = jnp.asarray(1.0, dtype=dt) - jnp.exp(
        -(jnp.asarray(1.0, dtype=dt) / r_conv) / cap_z
    )
    cap_sec = jnp.maximum(q_tot * cp, jnp.asarray(1.0, dtype=dt))
    eff_hx = jnp.asarray(1.0, dtype=dt) - jnp.exp(-ua_t / cap_sec)
    c_hx_eff = cap_sec * eff_hx

    cap_z_eff = cap_z * eff_p
    w_q_ret = cond / jnp.maximum(cond_sum, jnp.asarray(1e-6, dtype=dt))
    inv_c_th = jnp.asarray(1.25, dtype=dt) / c_th
    inv_c_buf = jnp.asarray(1.25, dtype=dt) / c_buf

    def _sub(_i: int, sc: tuple[jax.Array, jax.Array, jax.Array]):
        tp, ts, tj_pk = sc
        q_rem = cap_z_eff * (tp - ts)
        tp_n = tp + inv_c_th * (p_now - q_rem)
        t_out = ts + eff_p * (tp - ts)
        t_ret = jnp.sum(w_q_ret * t_out)
        q_hx = c_hx_eff * (t_ret - t_fws_t)
        ts_n = ts + inv_c_buf * (jnp.sum(q_rem) - q_hx)
        tj_n = tp_n + p_now * r_tim
        return (tp_n, ts_n, jnp.maximum(tj_pk, tj_n))

    sc_sub = (tp_prev, ts_prev, tp_prev + p_now * r_tim)
    tp_f, ts_f, tj_peak = jax.lax.fori_loop(0, 4, _sub, sc_sub)
    t_out_f = ts_f + eff_p * (tp_f - ts_f)
    t_ret_f = jnp.sum(w_q_ret * t_out_f)

    over_t = jax.nn.relu(tj_peak - tj_lim)
    over_dp_kpa = jax.nn.relu(dp_kpa - dp_lim)
    dv2 = jnp.sum(jnp.square(v_hdr - v_act))
    # LOCAL PLACEHOLDER: the door's step objective and breach terms are door-side; zeros here.
    local_placeholder = jnp.zeros((), dtype=dt)

    tj_end = tp_f + p_now * r_tim
    obs_next = jnp.concatenate(
        [tj_end, jnp.stack([t_ret_f, ts_f, t_fws_t, dp_kpa, q_tot]), v_hdr, p_next]
    )
    z_next = jnp.concatenate(
        [
            jnp.stack([q_hdr]),
            v_hdr,
            tp_f,
            jnp.stack([ts_f, step_idx + jnp.asarray(1.0, dtype=dt)]),
        ]
    )
    y_t = jnp.stack(
        [
            local_placeholder,
            local_placeholder,
            jnp.mean(over_t),
            over_dp_kpa,
            q_hdr,
            jnp.sqrt(dv2 + jnp.asarray(1e-12, dtype=dt)),
        ]
    )
    return z_next, obs_next, y_t


cooling_plant_step_v20.init_plant = _init_plant  # type: ignore[attr-defined]


def cooling_policy_law_check_v20(
    spec: PolicySpec,
    model: Any,
    synth: tuple[np.ndarray, np.ndarray, np.ndarray],
) -> dict[str, float]:
    """PolicySpec.law_check_fn for 2.0, local form: finite closed-loop rollouts and monotone burst response.

    The bounded-step-objective check needs the door's objective and runs at the door only.
    """
    z = ZONES
    th_arr, ob_arr, sq_arr = synth
    y_pred, _ = model.predict_batched((th_arr, ob_arr, sq_arr))
    if not np.all(np.isfinite(y_pred)):
        raise ContractV3Refused(
            "v3_policy_rollout_nonfinite", f"{spec.challenge_id}: non-finite rollout"
        )
    max_tj_over = float(np.max(y_pred[:, :, 2]))

    # Raising all zone forecast powers must not lower delivered pump speed
    n_p = min(12, len(th_arr))
    sq_lo = np.full((n_p, spec.horizon, spec.d_ref), 650.0, dtype=spec.np_dtype)
    sq_hi = np.full((n_p, spec.horizon, spec.d_ref), 1560.0, dtype=spec.np_dtype)
    ob_p = ob_arr[:n_p].copy()
    ob_p[:, :z] = 48.0
    ob_p[:, z] = 28.0
    ob_p[:, z + 1] = 23.0
    ob_p[:, z + 2] = 20.0
    ob_p[:, z + 3] = 45.0
    ob_p[:, z + 4] = 16.0
    ob_p[:, z + 5 : 2 * z + 5] = 1.0 / z
    ob_p[:, 2 * z + 5 : 3 * z + 5] = 750.0
    y_lo, _ = model.predict_batched((th_arr[:n_p], ob_p, sq_lo))
    y_hi, _ = model.predict_batched((th_arr[:n_p], ob_p, sq_hi))
    q_lo = float(np.mean(y_lo[:, 6:, 4]))
    q_hi = float(np.mean(y_hi[:, 6:, 4]))
    if q_hi < q_lo - 1e-3:
        raise ContractV3Refused(
            "v3_physics_law_closed_loop_unstable",
            f"non_monotonic_pump_flow: q_hi={q_hi:.4f} < q_lo={q_lo:.4f}",
        )
    return {
        "max_tj_overshoot_c": round(max_tj_over, 4),
        "pump_flow_burst_delta": round(q_hi - q_lo, 4),
    }


def cooling_policy_score_v20(spec, pred_y, true_y, u_scales, x_inputs=None):
    """PolicySpec.score_fn for 2.0: scored at the door only; refused locally."""
    raise ContractV3Refused(
        "v3_score_door_only",
        f"{spec.challenge_id}@{spec.version}: scoring runs at the door; local preflight does not score",
    )
