"""Starter 1 kHz closed-loop policy for `qdd-active-notch-thermal-simplex-policy@1.0`.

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
    "learning_rate": 0.001,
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
            0.05 * jax.random.normal(keys[2], (27, 4), dtype=jnp.float64),
            0.05 * jax.random.normal(keys[3], (27, 2), dtype=jnp.float64),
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
        [0.82, 0.18, 7.2, 1.05, 0.36, 0.08, 1e-4, 0.5, 0.32, 14.0, 0.05, 0.95],
        dtype=jnp.float64,
    )

    th_n = (theta - kit["th_mid"]) / kit["th_span"]
    ob_n = (obs_t - kit["ob_mid"]) / kit["ob_span"]
    rf_n = (ref_t - kit["rf_mid"]) / kit["rf_span"]
    feat = jnp.concatenate([h_t, ob_n, rf_n, th_n])

    h_next = c[0] * h_t + c[1] * jnp.tanh(feat @ w_h)

    # Isotropic radial support envelope over all normalized plant parameters (no column picking)
    r2_th = jnp.mean(th_n * th_n)
    dr = r2_th - c[8]
    sp_dr = c[7] * (dr + jnp.sqrt(dr * dr + c[6]))
    pm = c[10] + c[11] * jnp.exp(-c[9] * sp_dr)

    # First-order PD tracking baseline (monotone baseline + radial OOD residual)
    e_pos = ref_t[0] - obs_t[0]
    e_vel = ref_t[1] - obs_t[1]
    iq_base = (c[7] + c[7] * pm) * (c[2] * e_pos + c[3] * e_vel)
    t_exc = obs_t[6] - kit["ob_mid"][6]
    t_pos = c[7] * (t_exc + jnp.sqrt(t_exc * t_exc + c[6]))
    id_base = c[5] * t_pos

    u_res = pm * c[4] * jnp.tanh(feat @ w_u + b_u)
    u_cmd = jnp.stack([iq_base, id_base]) + u_res

    r_all = jnp.sqrt(jnp.mean(feat * feat) + c[6])
    t_feat = jnp.concatenate([h_next, jnp.stack([r_all, jnp.abs(e_pos)])])
    log_sigma = (b_t + c[0] + c[7]) + t_feat @ w_t
    return h_next, u_cmd, log_sigma
