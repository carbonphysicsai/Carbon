"""Starter surrogate for `cross-roller-bearing-tilt-contact@1.2` (Door 12).

Generic normalized smooth monotone dimensional baseline + compact MLP residual (< 320 B <= 1,024 B).
"""

from __future__ import annotations

import jax
import jax.numpy as jnp

CONFIG = {
    "steps": 300,
    "learning_rate": 0.01,
    "min_lr_ratio": 0.1,
    "polish_lbfgs_steps": 36,
    "train_fraction": 0.85,
    "optimizer": "adamw",
    "weight_decay": 0.02,
}


def init(key: jax.Array, _kit: dict[str, jax.Array]) -> dict[str, list[jax.Array]]:
    ks = jax.random.split(key, 6)
    f_w, h_w, t_w = 23, 20, 21
    return {
        "physics": [
            0.01 * jax.random.normal(ks[0], (f_w, 16), dtype=jnp.float64),
            jnp.zeros((16,), dtype=jnp.float64),
            0.04 * jax.random.normal(ks[1], (f_w, h_w), dtype=jnp.float64),
            jnp.zeros((h_w,), dtype=jnp.float64),
            0.04 * jax.random.normal(ks[2], (h_w, 16), dtype=jnp.float64),
            jnp.zeros((11,), dtype=jnp.float64),
        ],
        "trust": [
            jnp.full((16,), -1.5, dtype=jnp.float64),
            jnp.zeros((t_w, 16), dtype=jnp.float64),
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
        [0.5, 1e-4, 1.0, 28.0, 8.0, 0.4, 0.2, 0.1, 2.0, 45.0], dtype=jnp.float64
    )
    sp = lambda z: c[0] * (z + jnp.sqrt(z * z + c[1]))

    xn = (x_cont - kit["x_mid"]) / kit["x_span"]
    # x_cont indices: 5=flange, 9=moment, 14=shaft_to_housing_dT, 16=waviness
    xn_safe = xn * jnp.array(
        [
            1.0,
            1.0,
            1.0,
            1.0,
            1.0,
            0.0,
            1.0,
            1.0,
            1.0,
            0.0,
            1.0,
            1.0,
            1.0,
            1.0,
            0.0,
            1.0,
            0.0,
        ],
        dtype=jnp.float64,
    )
    d0 = (jnp.asarray(x_disc[0], dtype=jnp.float64) - c[3]) / c[4]
    d1 = jnp.asarray(x_disc[1], dtype=jnp.float64) - c[2]
    az_r = (x_cont[10] / c[9]) * (0.25 * jnp.pi)
    s2, c2_f = jnp.sin(2.0 * az_r), jnp.cos(2.0 * az_r)
    s4, c4_f = jnp.sin(4.0 * az_r), jnp.cos(4.0 * az_r)
    feat = jnp.concatenate([xn_safe, jnp.stack([d0, d1, s2, c2_f, s4, c4_f])])

    r2 = jnp.mean(xn * xn)
    env = jnp.exp(-c[4] * sp(r2 - c[5]))
    h = jnp.tanh(feat @ w1 + b1)
    res = env * (c[6] * jnp.tanh(feat @ wl) + c[5] * jnp.tanh(h @ w2)) + c[
        0
    ] * jnp.tanh(bl)
    eg = jnp.exp(c[5] * jnp.tanh(g))

    dp_u = sp(xn[0] + c[8]) + c[7]
    dr_u = sp(xn[1] + c[8]) + c[7]
    lr_u = sp(xn[2] + c[8]) + c[7]
    pr_u = sp(xn[4] + c[8]) + c[7]
    tfl_u = sp(xn[5] + 1.5) + c[6]
    eh_u = sp(xn[6] + c[8]) + c[7]
    fr_u = sp(xn[7] + 1.5) + c[7]
    fa_u = sp(xn[8] + 1.5) + c[7]
    mo_u = sp(xn[9] + 1.5) + c[7]
    bk_u = sp(xn[11] + 1.5) + c[6]
    dtr_u = sp(xn[14] + c[8]) + c[7]
    ba_u = sp(xn[15] + 1.5) + c[7]
    wv_u = sp(xn[16] + 1.5) + c[7]

    s_sc = kit["y_scale"]
    b0 = eg[0] * s_sc[0] * (mo_u / (dp_u * lr_u * eh_u * tfl_u))
    b1_w = (
        eg[1] * s_sc[1] * (c[6] + c[6] * (mo_u * (c[2] + c[6] * ba_u)) / (eh_u * tfl_u))
    )
    b2_o = eg[2] * s_sc[2] * (c[5] * wv_u + c[6] * fr_u / eh_u)
    b3_t = eg[3] * s_sc[3] * (c[6] + c[5] * mo_u / (eh_u * tfl_u))
    b4_g = eg[4] * s_sc[4] * ((mo_u * (c[2] + c[5] * ba_u)) / (bk_u * tfl_u))
    b5_v = eg[5] * s_sc[5] * ((mo_u + c[6] * fa_u) / (tfl_u * tfl_u * dp_u))
    b6_p = eg[6] * s_sc[6] * ((mo_u + c[6] * fr_u + c[6] * wv_u) / (tfl_u * dp_u))
    b7_s = eg[7] * s_sc[7] * ((mo_u + c[5] * fr_u) / (dp_u * lr_u))
    b8_e = eg[8] * s_sc[8] * ((mo_u * mo_u + c[6] * fr_u * fr_u) / (eh_u * tfl_u))
    b9_h = (
        eg[9]
        * s_sc[9]
        * jnp.sqrt((mo_u + c[5] * fr_u + c[5] * dtr_u) / (dp_u * dr_u * lr_u))
    )

    pos_b = jnp.stack([b0, b1_w, b2_o, b3_t, b4_g, b5_v, b6_p, b7_s, b8_e, b9_h])
    pos_y = c[7] * s_sc[:10] + pos_b * jnp.exp(c[5] * jnp.tanh(res[:10]))

    act_raw = (
        eg[10]
        * (c[5] * pr_u + c[5] * dtr_u + c[6] * mo_u)
        * jnp.exp(c[5] * jnp.tanh(res[10]))
    )
    y10_act = 0.05 + 0.85 * (act_raw / (c[2] + act_raw))

    m3_y = c[7] * s_sc[13] + sp(s_sc[13] * (c[5] + c[5] * res[13]))
    signed_y = (
        c[8] * s_sc[jnp.array([11, 12, 14, 15])] * res[jnp.array([11, 12, 14, 15])]
    )

    y = jnp.concatenate([pos_y, y10_act[None], signed_y[:2], m3_y[None], signed_y[2:]])
    t_in = jnp.concatenate([h, r2[None]])
    ls = (
        jnp.log(s_sc * 0.35 + c[1])
        + bt
        + c[5] * jnp.tanh(t_in @ wt)
        + jnp.log(c[2] + c[0] * r2)
    )
    return y, ls
