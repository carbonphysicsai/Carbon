"""Starter surrogate for `cross-roller-bearing-tilt-contact@1.1` (Door 12).

Generic normalized smooth monotone dimensional baseline + compact MLP residual (< 256 B <= 1,024 B).
"""

from __future__ import annotations

import jax
import jax.numpy as jnp

CONFIG = {
    "steps": 240,
    "learning_rate": 0.005,
    "polish_lbfgs_steps": 16,
    "train_fraction": 0.85,
    "optimizer": "adamw",
    "weight_decay": 0.04,
}


def init(key: jax.Array, _kit: dict[str, jax.Array]) -> dict[str, list[jax.Array]]:
    ks = jax.random.split(key, 6)
    return {
        "physics": [
            0.01 * jax.random.normal(ks[0], (17, 15), dtype=jnp.float64),
            jnp.zeros((15,), dtype=jnp.float64),
            0.04 * jax.random.normal(ks[1], (17, 14), dtype=jnp.float64),
            jnp.zeros((14,), dtype=jnp.float64),
            0.04 * jax.random.normal(ks[2], (14, 15), dtype=jnp.float64),
            jnp.zeros((10,), dtype=jnp.float64),
        ],
        "trust": [
            jnp.full((15,), -1.5, dtype=jnp.float64),
            jnp.zeros((15, 15), dtype=jnp.float64),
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
    c = jnp.asarray(
        [0.5, 1e-4, 1.0, 28.0, 8.0, 0.4, 8.0, 0.2, 0.1, 100.0], dtype=jnp.float64
    )
    sp = lambda z: c[0] * (z + jnp.sqrt(z * z + c[1]))

    xn = (x_cont - kit["x_mid"]) / kit["x_span"]
    xn_safe = xn * jnp.array(
        [1.0, 1.0, 1.0, 1.0, 1.0, 0.0, 1.0, 1.0, 1.0, 0.0, 1.0, 1.0, 1.0, 1.0, 0.0],
        dtype=jnp.float64,
    )
    d0 = (jnp.asarray(x_disc[0], dtype=jnp.float64) - c[3]) / c[4]
    d1 = jnp.asarray(x_disc[1], dtype=jnp.float64) - c[2]
    feat = jnp.concatenate([xn_safe, jnp.stack([d0, d1])])

    r2 = jnp.mean(xn * xn)
    env = jnp.exp(-c[6] * sp(r2 - c[5]))
    h = jnp.tanh(feat @ w1 + b1)
    res = env * (c[7] * jnp.tanh(feat @ wl) + c[5] * jnp.tanh(h @ w2)) + c[
        0
    ] * jnp.tanh(bl)
    eg = jnp.exp(c[5] * jnp.tanh(g))

    # Normalized positive monotone coordinates (strictly in [0.1, 3.0], zero magic physics constants)
    dp_u = sp(xn[0] + 2.0) + c[8]
    dr_u = sp(xn[1] + 2.0) + c[8]
    lr_u = sp(xn[2] + 2.0) + c[8]
    tfl_u = sp(xn[5] + 1.5) + c[7]
    eh_u = sp(xn[6] + 2.0) + c[8]
    fr_u = sp(xn[7] + 1.5) + c[8]
    fa_u = sp(xn[8] + 1.5) + c[8]
    mo_u = sp(xn[9] + 1.5) + c[8]
    bk_u = sp(xn[11] + 1.5) + c[7]
    wv_u = sp(xn[14] + 1.5) + c[8]

    s_sc = kit["y_scale"]
    b0 = eg[0] * s_sc[0] * (mo_u / (dp_u * lr_u * eh_u * tfl_u))
    b1_w = eg[1] * s_sc[1] * (c[7] + c[7] * mo_u / (eh_u * tfl_u))
    b2_o = eg[2] * s_sc[2] * (c[5] * wv_u + c[7] * fr_u / eh_u)
    b3_t = eg[3] * s_sc[3] * (c[7] + c[5] * mo_u / (eh_u * tfl_u))
    b4_g = eg[4] * s_sc[4] * (mo_u / (bk_u * tfl_u))
    b5_v = eg[5] * s_sc[5] * ((mo_u + c[7] * fa_u) / (tfl_u * tfl_u * dp_u))
    b6_p = eg[6] * s_sc[6] * ((mo_u + c[7] * fr_u + c[7] * wv_u) / (tfl_u * dp_u))
    b7_s = eg[7] * s_sc[7] * ((mo_u + c[5] * fr_u) / (dp_u * lr_u))
    b8_e = eg[8] * s_sc[8] * ((mo_u * mo_u + c[7] * fr_u * fr_u) / (eh_u * tfl_u))
    b9_h = eg[9] * s_sc[9] * jnp.sqrt((mo_u + c[5] * fr_u) / (dp_u * dr_u * lr_u))

    pos_b = jnp.stack([b0, b1_w, b2_o, b3_t, b4_g, b5_v, b6_p, b7_s, b8_e, b9_h])
    pos_y = c[8] * s_sc[:10] + pos_b * jnp.exp(c[5] * jnp.tanh(res[:10]))

    m3_y = c[8] * s_sc[12] + sp(s_sc[12] * (c[5] + c[5] * res[12]))
    signed_y = s_sc[jnp.array([10, 11, 13, 14])] * res[jnp.array([10, 11, 13, 14])]

    y = jnp.concatenate([pos_y, signed_y[:2], m3_y[None], signed_y[2:]])
    t_in = jnp.concatenate([h, r2[None]])
    ls = (
        jnp.log(s_sc * 0.35 + c[1])
        + bt
        + c[5] * jnp.tanh(t_in @ wt)
        + jnp.log(c[2] + c[0] * r2)
    )
    return y, ls
