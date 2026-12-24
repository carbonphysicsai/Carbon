"""Starter surrogate for `bolted-flange-contact-fretting-mechanics@1.0` (Slot 5).

Clean 1D log-space monotone + linear baseline (< 300 B <= 1,024 B).
"""

from __future__ import annotations

import jax
import jax.numpy as jnp

CONFIG = {
    "steps": 176,
    "learning_rate": 0.01,
    "min_lr_ratio": 0.08,
    "polish_lbfgs_steps": 13,
    "train_fraction": 0.8,
    "n_members": 3,
    "optimizer": "adamw",
    "weight_decay": 0.161,
}


def init(key: jax.Array, _kit: dict[str, jax.Array]) -> dict[str, list[jax.Array]]:
    ks = jax.random.split(key, 4)
    f_w, y_w, t_w = 19, 16, 3
    f64 = jnp.float64
    return {
        "physics": [
            0.05 * jax.random.normal(ks[0], (f_w, y_w), dtype=f64),
            0.05 * jax.random.normal(ks[1], (y_w,), dtype=f64),
            0.05 * jax.random.normal(ks[2], (5, y_w), dtype=f64),
            0.05 * jax.random.normal(ks[3], (5, y_w), dtype=f64),
        ],
        "trust": [
            jnp.full((y_w,), -3.0, dtype=f64),
            jnp.zeros((t_w, y_w), dtype=f64),
        ],
    }


def forward(
    params: dict[str, list[jax.Array]],
    x_cont: jax.Array,
    x_disc: jax.Array,
    kit: dict[str, jax.Array],
) -> tuple[jax.Array, jax.Array]:
    wl, bl, w_free, w_mono_raw = params["physics"]
    bt, wt = params["trust"]
    f64 = jnp.float64
    c = jnp.asarray(
        [0.5, 1e-4, 1.0, 3.47, 1e-2, 3.99e-3, 5.1e-4, 0.837, 0.157, 1.85, 0.0],
        dtype=f64,
    )
    sp = lambda z: c[0] * (z + jnp.sqrt(z * z + c[1]))

    xn = (x_cont - kit["x_mid"]) / kit["x_span"]
    d0 = jnp.asarray(x_disc[0], dtype=f64) - c[2]
    mask_uc = jnp.ones((17,), dtype=f64).at[1].set(0.0).at[5:9].set(0.0)
    feat_uc = jnp.concatenate([xn * mask_uc, jnp.stack([d0, d0 * d0])])

    m_vec = jnp.stack([xn[1], xn[5], xn[6], xn[7], xn[8]])
    w_pos = sp(w_mono_raw - c[10])
    z16 = jnp.zeros((16,), dtype=f64)
    o16 = jnp.ones((16,), dtype=f64)
    s_tf = z16.at[0].set(-c[2]).at[10].set(c[2])
    s_fp = z16.at[1].set(-c[2]).at[2].set(c[2])
    s_ld = (
        z16.at[1]
        .set(c[2])
        .at[2]
        .set(-c[2])
        .at[7]
        .set(c[2])
        .at[8]
        .set(c[2])
        .at[11]
        .set(-c[2])
        .at[13]
        .set(c[2])
    )
    s_vs = z16.at[5].set(c[2]).at[6].set(c[2]).at[15].set(c[2])

    mono_term = c[8] * (
        s_tf * (m_vec[0:1] @ w_pos[0:1])
        + s_fp * (m_vec[1:2] @ w_pos[1:2])
        + s_ld * (m_vec[2:4] @ w_pos[2:4])
        + s_vs * (m_vec[4:5] @ w_pos[4:5])
    )
    free_term = (
        (o16 - s_tf * s_tf) * (m_vec[0:1] @ w_free[0:1])
        + (o16 - s_fp * s_fp) * (m_vec[1:2] @ w_free[1:2])
        + (o16 - s_ld * s_ld) * (m_vec[2:4] @ w_free[2:4])
        + (o16 - s_vs * s_vs) * (m_vec[4:5] @ w_free[4:5])
    )

    z = c[7] * jnp.tanh(feat_uc @ wl) + bl + mono_term + free_term
    s_sc = kit["y_scale"]
    y_exp = jnp.exp(c[3] * jnp.tanh(z / c[3])) * s_sc
    off = jnp.asarray(
        [
            1.0,
            0.05,
            0.0,
            1.0,
            0.0,
            0.05,
            0.05,
            10.0,
            1.0,
            1e-3,
            1e-3,
            0.01,
            10.0,
            10.0,
            10.0,
            10.0,
        ],
        dtype=f64,
    )
    y_raw = off + y_exp
    ca = c[4] + (c[2] - c[4]) * jax.nn.sigmoid(z[2])
    eta = c[5] + c[6] * jax.nn.sigmoid(z[4])
    y = y_raw.at[2].set(ca).at[4].set(eta)

    r2 = jnp.mean(xn * xn)
    t_in = jnp.stack([r2, d0, d0 * d0])
    ls = (
        jnp.log(s_sc + c[1])
        + (bt + c[9])
        + c[0] * jnp.tanh(t_in @ wt)
        + jnp.log(c[2] + c[0] * r2)
    )
    return y, ls
