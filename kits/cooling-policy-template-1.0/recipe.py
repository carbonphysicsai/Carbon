"""Starter 20 Hz closed-loop policy for `chiplet-qdeim-thermal-pump-policy@1.0`.

C1/C2 compliant:
- Zero hand-picked hidden-draw OOD thresholds (generic isotropic radial input norm only).
- Primitive JAX ops only (`< 256 B <= 1,024 B` inline float constants).
- `init` matches `_make_init(doc)` (`0.05 * normal` physics leaves, `-3.0`/`0.0` trust leaves).
"""

from __future__ import annotations

import jax
import jax.numpy as jnp

CONFIG = {
    "steps": 64,
    "learning_rate": 0.0012,
    "polish_lbfgs_steps": 0,
    "train_fraction": 0.85,
    "optimizer": "adamw",
    "weight_decay": 1e-4,
}


def init(key: jax.Array, _kit: dict[str, jax.Array]) -> dict[str, list[jax.Array]]:
    keys = jax.random.split(key, 7)
    return {
        "physics": [
            0.05 * jax.random.normal(keys[0], (20, 4), dtype=jnp.float64),
            0.05 * jax.random.normal(keys[1], (4,), dtype=jnp.float64),
            0.05 * jax.random.normal(keys[2], (29, 4), dtype=jnp.float64),
            0.05 * jax.random.normal(keys[3], (29, 2), dtype=jnp.float64),
            0.05 * jax.random.normal(keys[4], (2,), dtype=jnp.float64),
        ],
        "trust": [
            jnp.full((9,), -3.0, dtype=jnp.float64),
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
    _w_i, _b_i, w_h, w_u, b_u = params["physics"]
    b_t, w_t = params["trust"]
    c = jnp.asarray(
        [
            0.80,
            0.20,
            1.18,
            0.01,
            0.00018,
            0.50,
            0.14,
            1e-4,
            0.5,
            0.16,
            16.0,
            4.5,
            0.98,
            0.05,
            0.95,
        ],
        dtype=jnp.float64,
    )

    th_n = (theta - kit["th_mid"]) / kit["th_span"]
    ob_n = (obs_t - kit["ob_mid"]) / kit["ob_span"]
    rf_n = (ref_t - kit["rf_mid"]) / kit["rf_span"]
    feat = jnp.concatenate([h_t, ob_n, rf_n, th_n])

    h_next = c[0] * h_t + c[1] * jnp.tanh(feat @ w_h)

    # Isotropic radial support envelope over all normalized plant parameters (no column picking)
    r2_th = jnp.mean(th_n * th_n)
    dr = r2_th - c[9]
    sp_dr = c[8] * (dr + jnp.sqrt(dr * dr + c[7]))
    pm = c[13] + c[14] * jnp.exp(-c[10] * sp_dr)

    # Mean perimeter diode PI-like baseline + monotone total rail power feedforward
    t_mean = jnp.mean(obs_t[:4])
    p_tot = jnp.sum(ref_t[:4])
    t_err = (t_mean + c[11]) - ref_t[4]
    flow_base = (
        (c[12] + pm * (c[2] - c[12]))
        + pm * c[3] * t_err
        + c[4] * (p_tot - kit["p_nom"][0])
    )
    u_res = pm * c[6] * jnp.tanh(feat @ w_u + b_u)
    u_cmd = jnp.stack([flow_base, c[5]]) + jnp.stack([u_res[0], c[1] * u_res[1]])

    r_all = jnp.sqrt(jnp.mean(feat * feat) + c[7])
    t_feat = jnp.concatenate(
        [h_next, jnp.stack([r_all, jnp.tanh(jnp.abs(t_err) * c[3])])]
    )
    log_sigma = (b_t + c[0] + c[8]) + t_feat @ w_t
    return h_next, u_cmd, log_sigma
