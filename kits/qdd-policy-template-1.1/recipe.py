"""Starter 1 kHz closed-loop policy for `qdd-active-notch-thermal-simplex-policy@1.1`."""

from __future__ import annotations

import jax
import jax.numpy as jnp

CONFIG = {
    "steps": 80,
    "learning_rate": 0.002,
    "polish_lbfgs_steps": 0,
    "train_fraction": 0.85,
    "optimizer": "adamw",
    "weight_decay": 0.01,
}


def init(key: jax.Array, _kit: dict[str, jax.Array]) -> dict[str, list[jax.Array]]:
    keys = jax.random.split(key, 6)
    return {
        "physics": [
            0.04 * jax.random.normal(keys[0], (20, 4), dtype=jnp.float64),
            jnp.zeros((4,), dtype=jnp.float64),
            0.04 * jax.random.normal(keys[1], (27, 4), dtype=jnp.float64),
            0.04 * jax.random.normal(keys[2], (27, 2), dtype=jnp.float64),
            jnp.zeros((2,), dtype=jnp.float64),
        ],
        "trust": [
            jnp.full((9,), -2.5, dtype=jnp.float64),
            jnp.zeros((6, 9), dtype=jnp.float64),
        ],
    }


def init_policy(
    params: dict[str, list[jax.Array]],
    theta: jax.Array,
    obs_0: jax.Array,
    kit: dict[str, jax.Array],
) -> jax.Array:
    w_i, b_i = params["physics"][0], params["physics"][1]
    th_n = (theta - kit["th_mid"]) / kit["th_span"]
    ob_n = (obs_0 - kit["ob_mid"]) / kit["ob_span"]
    return jnp.tanh(jnp.concatenate([th_n, ob_n]) @ w_i + b_i)


def act(
    params: dict[str, list[jax.Array]],
    h_t: jax.Array,
    obs_t: jax.Array,
    ref_t: jax.Array,
    theta: jax.Array,
    kit: dict[str, jax.Array],
) -> tuple[jax.Array, jax.Array, jax.Array]:
    _wi, _bi, w_h, w_u, b_u = params["physics"]
    b_t, w_t = params["trust"]
    c = jnp.asarray(
        [0.8, 0.2, 5.0, 0.4, 2.5, 0.05, 1e-4, 0.5, 0.4, 10.0, 0.05], dtype=jnp.float64
    )

    th_n = (theta - kit["th_mid"]) / kit["th_span"]
    ob_n = (obs_t - kit["ob_mid"]) / kit["ob_span"]
    rf_n = (ref_t - kit["rf_mid"]) / kit["rf_span"]
    feat = jnp.concatenate([h_t, ob_n, rf_n, th_n])

    h_next = c[0] * h_t + c[1] * jnp.tanh(feat @ w_h)
    r2_th = jnp.mean(th_n * th_n)
    dr = r2_th - c[8]
    sp_dr = c[7] * (dr + jnp.sqrt(dr * dr + c[6]))
    pm = c[10] + (c[3] - c[10]) * jnp.exp(-c[9] * sp_dr)

    e_pos = ref_t[0] - obs_t[0]
    e_vel = ref_t[1] - obs_t[1]
    iq_base = (c[7] + c[7] * pm) * (c[2] * e_pos + c[3] * e_vel)
    t_exc = obs_t[6] - kit["ob_mid"][6]
    id_base = c[5] * c[7] * (t_exc + jnp.sqrt(t_exc * t_exc + c[6]))

    u_cmd = jnp.stack([iq_base, id_base]) + pm * c[4] * jnp.tanh(feat @ w_u + b_u)
    r_all = jnp.sqrt(jnp.mean(feat * feat) + c[6])
    t_feat = jnp.concatenate(
        [h_next, jnp.stack([r_all, jnp.sqrt(e_pos * e_pos + c[6])])]
    )
    log_sigma = (
        (b_t + c[3]) + c[4] * jnp.tanh(t_feat @ w_t) + jnp.log(c[3] + c[7] * r2_th)
    )
    return h_next, u_cmd, log_sigma
