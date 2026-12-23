"""Starter Template for `cycloidal-gear-tooth-elastohydrodynamic-contact@1.0`.

Vectorized 1D Hertzian/Hamrock-Dowson/Blok-flash physical baseline + compact bounded tanh
residual + isotropic r^2 envelope damping + disjoint calibrated self-trust head.
"""

from __future__ import annotations

import jax
import jax.numpy as jnp

CONFIG = {
    "steps": 380,
    "learning_rate": 0.01,
    "min_lr_ratio": 0.1,
    "polish_lbfgs_steps": 64,
    "train_fraction": 0.85,
    "optimizer": "adamw",
    "weight_decay": 0.01,
}


def init(key: jax.Array, _kit: dict[str, jax.Array]) -> dict[str, list[jax.Array]]:
    ks = jax.random.split(key, 6)
    f_w, h_w, y_w, t_w = 21, 20, 16, 21
    return {
        "physics": [
            0.01 * jax.random.normal(ks[0], (f_w, y_w), dtype=jnp.float64),
            jnp.zeros((y_w,), dtype=jnp.float64),
            0.04 * jax.random.normal(ks[1], (f_w, h_w), dtype=jnp.float64),
            jnp.zeros((h_w,), dtype=jnp.float64),
            0.04 * jax.random.normal(ks[2], (h_w, y_w), dtype=jnp.float64),
            jnp.zeros((y_w,), dtype=jnp.float64),
            jnp.zeros((y_w,), dtype=jnp.float64),
        ],
        "trust": [
            jnp.full((y_w,), -1.5, dtype=jnp.float64),
            jnp.zeros((t_w, y_w), dtype=jnp.float64),
        ],
    }


def forward(
    params: dict[str, list[jax.Array]],
    x_cont: jax.Array,
    x_disc: jax.Array,
    kit: dict[str, jax.Array],
) -> tuple[jax.Array, jax.Array]:
    wl, bl, w1, b1, w2, g, b_add = params["physics"]
    bt, wt = params["trust"]
    c = jnp.asarray(
        [
            0.5,
            1e-4,
            1.0,
            2.0,
            3.0,
            0.4,
            0.2,
            0.1,
            0.25,
            20.0,
            0.02,
            0.3,
            200.0,
            1800.0,
            40.0,
            100.0,
            1000.0,
        ],
        dtype=jnp.float64,
    )
    sp = lambda z: c[0] * (z + jnp.sqrt(z * z + c[1]))

    xn = (x_cont - kit["x_mid"]) / kit["x_span"]
    xp = sp(x_cont / kit["x_mid"]) + c[7]
    d = jnp.asarray(x_disc[0], dtype=jnp.float64)
    w0 = c[0] * (c[3] - d) * (c[2] - d)
    w1_d = d * (c[3] - d)
    w2_d = c[0] * d * (d - c[2])
    tbl = kit["cycloid_steel_lube_table"]
    mat = w0 * tbl[0] + w1_d * tbl[1] + w2_d * tbl[2]
    e_n = mat[0] / c[12]
    sig_n = mat[2] / c[13]
    k_n = mat[4] / c[14]
    mu_n = mat[5] / c[7]

    feat = jnp.concatenate(
        [xn, jnp.stack([e_n - c[2], sig_n - c[2], k_n - c[2], mu_n - c[2]])]
    )

    r2 = jnp.mean(xn * xn)
    env = jnp.exp(-c[2] * sp(r2 - c[0]))
    h = jnp.tanh(feat @ w1 + b1)
    res = env * (c[5] * jnp.tanh(feat @ wl) + c[0] * jnp.tanh(h @ w2)) + bl
    eg = jnp.exp(c[3] * jnp.tanh(g))

    w_load = xp[6] * xp[8] / (xp[0] * xp[1] + c[7])
    th_visc = xp[10] * jnp.exp(-c[6] * mat[3] * xp[9])
    h_raw = (
        jnp.sqrt(th_visc * xp[7] * xp[16])
        * (c[2] + c[11] * xp[11])
        * (c[2] + c[6] * xp[2])
        / (c[2] + c[7] * w_load)
    )
    asp_x = (
        eg[3]
        * (xp[12] / (h_raw + c[7]))
        * (c[2] + c[7] * w_load)
        * jnp.exp(c[6] * jnp.tanh(res[3]))
    )
    k_tooth = e_n * xp[0] * xp[0] * xp[1] * (c[2] + c[7] * xp[4])
    t_base = c[9] + sp(x_cont[9] - c[9])

    s_sc = kit["y_scale"]
    raw_basis = jnp.stack(
        [
            jnp.sqrt(w_load * e_n / xp[2]) * (c[2] + c[7] * xp[14]),
            h_raw,
            h_raw / xp[12],
            asp_x,
            w_load * (c[2] + c[6] * asp_x) * mu_n / (k_n * xp[16] + c[7]),
            jnp.sqrt(w_load * e_n) * (c[2] + c[7] * xp[14]) * (c[2] + c[7] * mu_n),
            sig_n / ((w_load + c[6]) * (xp[12] + c[6]) * (xp[7] + c[6])),
            sig_n / (w_load + c[6]),
            (xp[5] + c[6] * xp[13]) / (xp[3] + c[0]),
            (xp[15] * k_tooth) / (c[6] * xp[15] + k_tooth + c[7]),
            xp[6] * xp[7] * mu_n + c[6] * xp[10] * xp[7] * xp[7],
            c[6] * (c[6] * w_load * xp[7] + c[0]),
            c[6] * (c[7] * w_load * xp[7] + c[5]),
            w_load * xp[0] / (xp[15] + c[6]),
            c[7] * xp[5] * xp[7] * xp[7] + c[7],
            c[6] * w_load * xp[7] / (k_n + c[6]),
        ]
    )
    scaled = (
        c[7] * s_sc
        + eg * s_sc * raw_basis * jnp.exp(c[5] * jnp.tanh(res))
        + sp(s_sc * b_add)
    )
    y3 = c[10] + (c[2] - c[6] * c[6]) * (asp_x / (c[2] + asp_x))
    y4 = t_base + c[2] + scaled[4]
    y10 = c[7] * s_sc[10] + sp(scaled[10] + c[6] * s_sc[10] * res[10])
    y11 = t_base + c[0] + scaled[11]
    y12 = t_base + c[0] + scaled[12]
    y15 = scaled[15] + c[5] * s_sc[15] * (res[15] + env * (feat @ wl)[15])

    y = jnp.concatenate(
        [
            scaled[:3],
            y3[None],
            y4[None],
            scaled[5:10],
            y10[None],
            y11[None],
            y12[None],
            scaled[13:15],
            y15[None],
        ]
    )
    t_in = jnp.concatenate([h, r2[None]])
    ls = (
        jnp.log(s_sc * c[7] + c[1])
        + bt
        + c[5] * jnp.tanh(t_in @ wt)
        + jnp.log(c[2] + c[0] * r2)
    )
    return y, ls
