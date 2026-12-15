"""Starter 20 Hz closed-loop policy for `chiplet-qdeim-thermal-pump-policy@1.1`."""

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
            0.04 * jax.random.normal(keys[1], (29, 4), dtype=jnp.float64),
            0.04 * jax.random.normal(keys[2], (29, 2), dtype=jnp.float64),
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
        [0.8, 0.2, 1.0, 0.02, 0.002, 0.6, 0.75, 1e-4, 0.5, 0.4, 10.0, 5.0, 0.05],
        dtype=jnp.float64,
    )

    th_n = (theta - kit["th_mid"]) / kit["th_span"]
    ob_n = (obs_t - kit["ob_mid"]) / kit["ob_span"]
    rf_n = (ref_t - kit["rf_mid"]) / kit["rf_span"]
    feat = jnp.concatenate([h_t, ob_n, rf_n, th_n])

    h_next = c[0] * h_t + c[1] * jnp.tanh(feat @ w_h)
    r2_th = jnp.mean(th_n * th_n)
    dr = r2_th - c[9]
    sp_dr = c[8] * (dr + jnp.sqrt(dr * dr + c[7]))
    pm = c[12] + (1.0 - c[12]) * jnp.exp(-c[10] * sp_dr)

    t_mean = jnp.mean(obs_t[:4]) + c[1] * (jnp.max(obs_t[:4]) - jnp.min(obs_t[:4]))
    p_tot = jnp.sum(ref_t[:4])
    t_err = (t_mean + c[11]) - ref_t[4]
    flow_base = (
        (c[0] + c[2] - pm * c[9]) + pm * c[3] * t_err + c[4] * (p_tot - kit["p_nom"][0])
    )
    u_res = pm * c[9] * jnp.tanh(feat @ w_u + b_u)
    u_cmd = jnp.stack([flow_base + u_res[0], c[5] + c[1] * u_res[1]])

    r_all = jnp.sqrt(jnp.mean(feat * feat) + c[7])
    t_feat = jnp.concatenate(
        [h_next, jnp.stack([r_all, jnp.sqrt(t_err * t_err + c[7]) * c[3]])]
    )
    log_sigma = (
        (b_t + 1.0) + c[6] * jnp.tanh(t_feat @ w_t) + jnp.log(1.0 + c[8] * r2_th)
    )
    return h_next, u_cmd, log_sigma
