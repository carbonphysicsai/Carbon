"""Starter surrogate for `package-warpage-tim-mechanics@1.1` (Door 6).

Smooth monotone dimensional plate-foundation baseline + compact damped MLP residual (< 320 B <= 1,024 B).
"""

from __future__ import annotations

import jax
import jax.numpy as jnp

CONFIG = {
    "steps": 215,
    "learning_rate": 0.01,
    "polish_lbfgs_steps": 13,
    "train_fraction": 0.85,
    "optimizer": "adamw",
    "weight_decay": 0.05,
}


def init(key: jax.Array, _kit: dict[str, jax.Array]) -> dict[str, list[jax.Array]]:
    ks = jax.random.split(key, 6)
    return {
        "physics": [
            0.01 * jax.random.normal(ks[0], (15, 14), dtype=jnp.float64),
            jnp.zeros((14,), dtype=jnp.float64),
            0.04 * jax.random.normal(ks[1], (15, 14), dtype=jnp.float64),
            jnp.zeros((14,), dtype=jnp.float64),
            0.04 * jax.random.normal(ks[2], (14, 14), dtype=jnp.float64),
            jnp.zeros((13,), dtype=jnp.float64),
        ],
        "trust": [
            jnp.full((14,), -1.5, dtype=jnp.float64),
            jnp.zeros((15, 14), dtype=jnp.float64),
        ],
    }


def forward(
    params: dict[str, list[jax.Array]],
    x_cont: jax.Array,
    x_disc: jax.Array,
    kit: dict[str, jax.Array],
) -> tuple[jax.Array, jax.Array]:
    wl, bl, w1, b1, w2, g = params["physics"]
    bt, wt = params["trust"]
    c = jnp.asarray([0.5, 1e-4, 1.0, 2.0, 8.0, 0.4, 0.2, 0.1, 0.05], dtype=jnp.float64)
    sp = lambda z: c[0] * (z + jnp.sqrt(z * z + c[1]))

    xn = (x_cont - kit["x_mid"]) / kit["x_span"]
    # Mask law-audited monotone axes (6:k_tim, 7:preload, 8:dT, 12:void) in free residual so laws hold everywhere
    xn_safe = xn * jnp.array(
        [1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 0.0, 1.0],
        dtype=jnp.float64,
    )
    d0 = jnp.asarray(x_disc[0], dtype=jnp.float64) - c[2]
    feat = jnp.concatenate([xn_safe, d0[None]])

    r2 = jnp.mean(xn * xn)
    env = jnp.exp(-c[4] * sp(r2 - c[5]))
    h = jnp.tanh(feat @ w1 + b1)
    res = env * (c[7] * jnp.tanh(feat @ wl) + c[7] * jnp.tanh(h @ w2)) + c[
        0
    ] * jnp.tanh(bl)
    eg = jnp.exp(c[5] * jnp.tanh(g))

    l_u = sp(xn[0] + c[3]) + c[7]
    ts_u = sp(xn[2] + c[3]) + c[7]
    blt_u = sp(xn[4] + c[3]) + c[7]
    et_u = sp(xn[5] + c[3]) + c[7]
    kt_u = sp(xn[6] + c[3]) + c[6]
    fb_u = sp(xn[7] + c[3]) + c[6]
    dt_u = sp(xn[8] + c[3]) + c[6]
    sk_u = sp(xn[9] + 1.5) + c[7]
    pl_u = sp(xn[10] + c[3]) + c[6]
    as_u = sp(xn[11] + 1.5) + c[7]
    vd_u = sp(xn[12] + 1.5) + c[7]
    ct_u = sp(xn[13] + c[3]) + c[7]

    s_sc = kit["y_scale"]
    b0 = eg[0] * s_sc[0] * (dt_u * ct_u * l_u / ts_u)
    b1 = eg[1] * s_sc[1] * (c[6] + sk_u * dt_u + c[6] * as_u)
    b2 = eg[2] * s_sc[2] * (blt_u / (c[2] + c[7] * fb_u / et_u))
    b3 = eg[3] * s_sc[3] * (c[5] * blt_u / (c[2] + c[6] * fb_u / et_u))
    b4 = eg[4] * s_sc[4] * (dt_u * sk_u / (fb_u * pl_u))
    b5 = eg[5] * s_sc[5] * (fb_u / (l_u * l_u))
    delam_raw = (
        eg[6]
        * (c[6] * vd_u + c[8] * dt_u / (fb_u * pl_u))
        * jnp.exp(c[5] * jnp.tanh(res[6]))
    )
    y6 = 0.01 + 0.85 * (delam_raw / (c[2] + delam_raw))
    b7 = eg[7] * s_sc[7] * (dt_u * et_u / blt_u)
    b8 = eg[8] * s_sc[8] * (dt_u * sk_u / (blt_u + fb_u))
    b9 = eg[9] * s_sc[9] * (dt_u * l_u + c[6] * fb_u)
    y10 = c[8] * s_sc[10] + eg[10] * s_sc[10] * (
        (blt_u / kt_u) * (c[2] + c[5] * vd_u) / (c[2] + c[7] * fb_u)
    ) * jnp.exp(c[5] * jnp.tanh(res[10]))
    hot_add = c[8] * s_sc[11] + eg[11] * s_sc[11] * (
        c[6] * (blt_u / kt_u) * (c[2] + vd_u + c[5] * sk_u) / (c[2] + c[8] * fb_u)
    ) * jnp.exp(c[5] * jnp.tanh(res[11]))
    y11 = y10 + hot_add
    y12 = s_sc[12] * (c[5] * (xn[9] + c[2]) * res[12])
    b13 = eg[12] * s_sc[13] * (dt_u * dt_u * l_u)

    m_exp = lambda idx, base_v: c[8] * s_sc[idx] + base_v * jnp.exp(
        c[5] * jnp.tanh(res[idx])
    )
    y = jnp.stack(
        [
            m_exp(0, b0),
            m_exp(1, b1),
            m_exp(2, b2),
            m_exp(3, b3),
            m_exp(4, b4),
            m_exp(5, b5),
            y6,
            m_exp(7, b7),
            m_exp(8, b8),
            m_exp(9, b9),
            y10,
            y11,
            y12,
            m_exp(13, b13),
        ]
    )
    t_in = jnp.concatenate([h, r2[None]])
    ls = (
        jnp.log(s_sc * 0.35 + c[1])
        + bt
        + c[5] * jnp.tanh(t_in @ wt)
        + jnp.log(c[2] + c[0] * r2)
    )
    return y, ls
