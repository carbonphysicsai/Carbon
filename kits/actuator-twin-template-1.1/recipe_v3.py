"""Generic black-box gated state-space starter recipe for coupled-actuator-nextstate-twin 1.1."""

from __future__ import annotations

import jax
import jax.numpy as jnp

CONFIG = {
    "steps": 280,
    "learning_rate": 0.004,
    "polish_lbfgs_steps": 15,
    "train_fraction": 0.85,
    "optimizer": "adamw",
    "weight_decay": 5e-4,
    "min_lr_ratio": 0.02,
    "batch_size": 204,
}

_D_HM = 16
_D_HTH = 16
_H_OUT = 32


def init(key: jax.Array, kit: dict[str, jax.Array]) -> dict[str, dict[str, jax.Array]]:
    keys = jax.random.split(key, 22)
    s = 0.06
    return {
        "physics": {
            # Initial latent states
            "w_init_m_ob": s
            * jax.random.normal(keys[0], (2, _D_HM), dtype=jnp.float64),
            "w_init_th_ob": s
            * jax.random.normal(keys[1], (2, _D_HTH), dtype=jnp.float64),
            "w_init_th_p": s
            * jax.random.normal(keys[2], (10, _D_HTH), dtype=jnp.float64),
            "b_init_th": jnp.zeros((_D_HTH,), dtype=jnp.float64),
            # Mechanical gated branch (bias-free drive/state path for quiescent passivity)
            "w_m_gate": s
            * jax.random.normal(keys[3], (_D_HM + 15, _D_HM), dtype=jnp.float64),
            "b_m_gate": jnp.full((_D_HM,), -1.0, dtype=jnp.float64),
            "w_m_in": s * jax.random.normal(keys[4], (5, _D_HM), dtype=jnp.float64),
            "w_m_rec": s
            * jax.random.normal(keys[5], (_D_HM, _D_HM), dtype=jnp.float64),
            "w_m_th": s * jax.random.normal(keys[6], (10, _D_HM), dtype=jnp.float64),
            "w_dom": s * jax.random.normal(keys[7], (_D_HM, 1), dtype=jnp.float64),
            "w_dom_skip": s * jax.random.normal(keys[8], (5, 1), dtype=jnp.float64),
            "w_tq": s * jax.random.normal(keys[9], (_D_HM, 1), dtype=jnp.float64),
            "w_tq_skip": s * jax.random.normal(keys[10], (5, 1), dtype=jnp.float64),
            # Thermal GRU branch + monotone quadratic heating skip
            "w_th_r": s
            * jax.random.normal(keys[11], (_D_HTH + 17, _D_HTH), dtype=jnp.float64),
            "b_th_r": jnp.zeros((_D_HTH,), dtype=jnp.float64),
            "w_th_z": s
            * jax.random.normal(keys[12], (_D_HTH + 17, _D_HTH), dtype=jnp.float64),
            "b_th_z": jnp.full((_D_HTH,), -1.0, dtype=jnp.float64),
            "w_th_h": s
            * jax.random.normal(keys[13], (_D_HTH + 17, _D_HTH), dtype=jnp.float64),
            "b_th_h": jnp.zeros((_D_HTH,), dtype=jnp.float64),
            "w_dth": s
            * jax.random.normal(keys[14], (_D_HTH + 2, 2), dtype=jnp.float64),
            "w_heat_pos": jnp.full((2, 2), -2.5, dtype=jnp.float64),
            "b_dth": jnp.zeros((2,), dtype=jnp.float64),
            # Auxiliary boundary sensor MLP (channels 4, 5, 7)
            "w_aux1": s
            * jax.random.normal(
                keys[15], (_D_HM + _D_HTH + 15, _H_OUT), dtype=jnp.float64
            ),
            "b_aux1": jnp.zeros((_H_OUT,), dtype=jnp.float64),
            "w_aux2": 0.05
            * jax.random.normal(keys[16], (_H_OUT, 3), dtype=jnp.float64),
            "w_aux_skip": 0.02
            * jax.random.normal(keys[17], (_D_HM + 5, 3), dtype=jnp.float64),
            "b_aux2": jnp.zeros((3,), dtype=jnp.float64),
        },
        "trust": {
            "trust_w": 0.02 * jax.random.normal(keys[18], (14, 8), dtype=jnp.float64),
            "trust_b": jnp.full((8,), -3.0, dtype=jnp.float64),
        },
    }


def _norm_inputs(
    theta: jax.Array, u_t: jax.Array, kit: dict[str, jax.Array]
) -> tuple[jax.Array, jax.Array]:
    th_mid = kit["theta_nominal_mid"]
    th_norm = (theta - th_mid) / (jnp.abs(th_mid) + 1.0)
    u_norm = u_t / (kit["u_nominal_scales"] + 1.0)
    return th_norm, u_norm


def init_state(
    params: dict[str, dict[str, jax.Array]],
    theta: jax.Array,
    obs_0: jax.Array,
    kit: dict[str, jax.Array],
) -> jax.Array:
    p = params["physics"]
    th_mid = kit["theta_nominal_mid"]
    th_norm = (theta - th_mid) / (jnp.abs(th_mid) + 1.0)

    ob_m = jnp.stack([obs_0[1] / 100.0, obs_0[4] / 10.0])
    hm0 = jnp.tanh(ob_m @ p["w_init_m_ob"])

    ob_t = jnp.stack([obs_0[2] / 50.0, obs_0[3] / 50.0])
    hth0 = jnp.tanh(
        th_norm @ p["w_init_th_p"] + ob_t @ p["w_init_th_ob"] + p["b_init_th"]
    )
    return jnp.concatenate([obs_0, hm0, hth0]).astype(jnp.float64)


def step(
    params: dict[str, dict[str, jax.Array]],
    z_t: jax.Array,
    u_t: jax.Array,
    theta: jax.Array,
    kit: dict[str, jax.Array],
) -> tuple[jax.Array, jax.Array, jax.Array]:
    p = params["physics"]
    tp = params["trust"]
    th_norm, u_norm = _norm_inputs(theta, u_t, kit)

    theta_out, omega_r, t_end, t_hous, torque_out = (
        z_t[0],
        z_t[1],
        z_t[2],
        z_t[3],
        z_t[4],
    )
    h_m = z_t[5 : 5 + _D_HM]
    h_th = z_t[5 + _D_HM :]

    # Mechanical / drive feature vector (strictly zero at quiescent rest)
    m_drive = jnp.stack(
        [
            u_t[0] / 30.0,
            u_t[1] / 30.0,
            u_t[3] / 20.0,
            omega_r / 100.0,
            torque_out / 10.0,
        ]
    )
    m_ctx = jnp.concatenate([h_m, th_norm, m_drive])
    g_m = jax.nn.sigmoid(m_ctx @ p["w_m_gate"] + p["b_m_gate"])
    th_mod = 1.0 + 0.5 * jnp.tanh(th_norm @ p["w_m_th"])
    cand_m = jnp.tanh(m_drive @ p["w_m_in"] + h_m @ p["w_m_rec"]) * th_mod
    h_m_next = (1.0 - g_m) * h_m + g_m * cand_m

    d_omega = ((h_m_next @ p["w_dom"] + m_drive @ p["w_dom_skip"])[0]) * 50.0
    omega_next = omega_r + 0.1 * d_omega
    torque_next = ((h_m_next @ p["w_tq"] + m_drive @ p["w_tq_skip"])[0]) * 10.0
    theta_next = theta_out + 0.1 * 0.5 * (omega_r + omega_next) / theta[6]

    # Thermal GRU update + monotone quadratic drive dissipation
    m_sq_bounded = jnp.tanh(m_drive * m_drive)
    dt_cool = (u_t[2] - t_hous) / 30.0
    dt_eh = (t_end - t_hous) / 30.0
    th_inp = jnp.concatenate([th_norm, m_sq_bounded, jnp.stack([dt_cool, dt_eh])])
    x_th = jnp.concatenate([h_th, th_inp])
    r_th = jax.nn.sigmoid(x_th @ p["w_th_r"] + p["b_th_r"])
    z_th = jax.nn.sigmoid(x_th @ p["w_th_z"] + p["b_th_z"])
    c_th = jnp.tanh(jnp.concatenate([r_th * h_th, th_inp]) @ p["w_th_h"] + p["b_th_h"])
    h_th_next = (1.0 - z_th) * h_th + z_th * c_th

    d_t = (
        jnp.concatenate([h_th_next, jnp.stack([dt_cool, dt_eh])]) @ p["w_dth"]
        + p["b_dth"]
    )
    i_sq = jnp.stack([(u_t[0] / 30.0) ** 2, (u_t[1] / 30.0) ** 2])
    q_heat = i_sq @ jax.nn.softplus(p["w_heat_pos"])
    t_end_next = t_end + d_t[0] + q_heat[0]
    t_hous_next = t_hous + d_t[1] + q_heat[1]

    # Auxiliary boundary channels (notch_strain_ue, tip_accel_mps2, v_emf_bus_v)
    aux_in = jnp.concatenate([h_m_next, h_th_next, th_norm, m_drive])
    h_aux = jax.nn.silu(aux_in @ p["w_aux1"] + p["b_aux1"])
    aux_skip = jnp.concatenate([h_m_next, m_drive]) @ p["w_aux_skip"]
    aux_raw = h_aux @ p["w_aux2"] + aux_skip + p["b_aux2"]
    ch_sc = kit["channel_nominal_scales"]
    y_aux = aux_raw * jnp.stack([ch_sc[4], ch_sc[5], ch_sc[7]])

    z_next = jnp.concatenate(
        [
            jnp.stack([theta_next, omega_next, t_end_next, t_hous_next, torque_next]),
            h_m_next,
            h_th_next,
        ]
    ).astype(jnp.float64)
    y_t = jnp.stack(
        [
            theta_next,
            omega_next,
            t_end_next,
            t_hous_next,
            y_aux[0],
            y_aux[1],
            torque_next,
            y_aux[2],
        ]
    ).astype(jnp.float64)

    trust_inp = jnp.concatenate([th_norm, u_norm])
    r2_ood = jnp.mean(jnp.square(th_norm)) + jnp.mean(jnp.square(u_norm))
    trust_base = jnp.log(jnp.maximum(kit["channel_nominal_scales"] * 0.25, 1e-4)) + (
        tp["trust_b"] + 3.0
    )
    sigma_floor_log = jnp.log(jnp.maximum(kit["channel_nominal_scales"] * 0.07, 1e-4))
    log_sigma = (
        jnp.logaddexp(trust_inp @ tp["trust_w"] + trust_base, sigma_floor_log)
        + jnp.log1p(2.5 * r2_ood)
    ).astype(jnp.float64)
    return z_next, y_t, log_sigma
