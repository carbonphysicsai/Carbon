"""Starter supervisory policy for `chiplet-qdeim-thermal-pump-policy@2.0` (rack CDU, 4 sleds).

A deliberately simple, valid starting point (it is scored, and it is meant to be beaten):

- pump speed = a proportional rule on forecast sled power, the hottest sled's margin to `T_j_lim`, the pressure
  margin to `dP_lim` and the header temperature rise, plus a small learned residual;
- valve logits = a proportional rule on each sled's temperature and forecast power relative to the others, plus a
  small learned residual;
- a learned trust head (per-output log sigma), as the contract requires.
"""

from __future__ import annotations

import jax
import jax.numpy as jnp

CONFIG = {
    "steps": 64,
    "learning_rate": 0.002,
    "polish_lbfgs_steps": 0,
    "train_fraction": 0.85,
    "optimizer": "adamw",
    "weight_decay": 0.01,
}

Z = 4  # sleds
D_U = 4  # [u_q, l_0, l_1, l_2]
D_Y = 6  # outputs
D_THETA = 5
Q_MIN = 0.18  # pump speed floor (u_bounds)


def _spos(x: jax.Array, eps: float) -> jax.Array:
    return 0.5 * (x + jnp.sqrt(x * x + eps * eps))


def init(key: jax.Array, _kit: dict[str, jax.Array]) -> dict[str, list[jax.Array]]:
    k1, k2 = jax.random.split(key, 2)
    return {
        "physics": [
            0.01 * jax.random.normal(k1, (2 * Z + D_THETA, D_U), dtype=jnp.float64),
            0.01 * jax.random.normal(k2, (D_U,), dtype=jnp.float64),
        ],
        "trust": [
            jnp.full((D_Y,), -1.8, dtype=jnp.float64),
            jnp.zeros((3, D_Y), dtype=jnp.float64),
        ],
    }


def init_policy(
    _params: dict[str, list[jax.Array]],
    theta: jax.Array,
    obs_0: jax.Array,
    _kit: dict[str, jax.Array],
) -> jax.Array:
    return jnp.stack([jnp.mean(obs_0[:Z]), jnp.mean(theta)])


def act(
    params: dict[str, list[jax.Array]],
    _h_t: jax.Array,
    obs_t: jax.Array,
    ref_t: jax.Array,
    theta: jax.Array,
    kit: dict[str, jax.Array],
) -> tuple[jax.Array, jax.Array, jax.Array]:
    tj_o = obs_t[:Z]
    tret_o = obs_t[Z]
    tsup_o = obs_t[Z + 1]
    fcast_2d = ref_t.reshape((7, Z))
    p_mean = jnp.mean(fcast_2d, axis=0)
    q_base = (
        0.38
        + 0.00018 * (jnp.sum(p_mean) - 3600.0)
        + 0.012 * _spos(jnp.max(tj_o) - (theta[2] - 12.0), 1.5)
        - 0.0005 * _spos(obs_t[Z + 3] - (theta[3] - 20.0), 2.0)
        + 0.001 * (tret_o - tsup_o)
    )
    lg = 0.08 * (tj_o - jnp.mean(tj_o)) + 0.001 * (p_mean - jnp.mean(p_mean))

    th_n = (theta - kit["th_mid"]) / kit["th_span"]
    ob_all_n = (obs_t - kit["ob_mid"]) / kit["ob_span"]
    rf_all_n = (ref_t - kit["rf_mid"]) / kit["rf_span"]
    ob_n = (obs_t[:Z] - 55.0) / 25.0
    rf_n = (p_mean - kit["rf_mid"][:Z]) / kit["rf_span"][:Z]
    feat = jnp.concatenate([ob_n, rf_n, th_n])
    u_res = 0.02 * jnp.tanh(feat @ params["physics"][0] + params["physics"][1])

    q_raw = (
        q_base
        + 5e-3 * (jnp.sum(ob_all_n) + jnp.sum(rf_all_n) + jnp.sum(th_n))
        + u_res[0]
    )
    u_q = Q_MIN + (1.0 - Q_MIN) * (0.5 + 0.5 * jnp.tanh((q_raw - 0.62) / 0.36))
    logits_out = 10.0 * jnp.tanh(
        (
            lg[: Z - 1]
            - lg[Z - 1]
            + 5e-3 * (jnp.sum(ob_all_n) + jnp.sum(rf_all_n))
            + u_res[D_U - (Z - 1) :]
        )
        / 10.0
    )
    u_cmd = jnp.concatenate([jnp.stack([u_q]), logits_out])

    b_t, w_t = params["trust"][0], params["trust"][1]
    r_all = jnp.sqrt(jnp.mean(jnp.square(feat)) + 1e-4)
    t_feat = jnp.stack([r_all, u_q, jnp.mean(th_n)])
    log_sigma = b_t + jnp.tanh(jnp.sum(t_feat[:, None] * w_t, axis=0))
    h_next = jnp.stack([jnp.mean(tj_o), jnp.mean(p_mean)])
    return h_next, u_cmd, log_sigma
