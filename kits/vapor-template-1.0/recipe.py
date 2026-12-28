"""Starter surrogate for `two-phase-vapor-chamber-wick-spreader@1.0` (1D textbook causal baseline + compact width-3 smooth residual)."""

from __future__ import annotations

import jax
import jax.numpy as jnp

CONFIG = {
    "steps": 220,
    "learning_rate": 0.01,
    "min_lr_ratio": 0.05,
    "polish_lbfgs_steps": 12,
    "train_fraction": 0.8,
    "n_members": 2,
    "optimizer": "adamw",
    "weight_decay": 0.25,
}


def init(key: jax.Array, _kit: dict[str, jax.Array]) -> dict[str, list[jax.Array]]:
    f64 = jnp.float64
    shapes = (
        (36, 3),
        (3,),
        (36, 12),
        (3, 12),
        (12,),
        (4, 2, 12),
        (3, 4, 12),
        (4, 2, 12),
    )
    keys = jax.random.split(key, len(shapes) + 2)
    return {
        "physics": [
            0.05 * jax.random.normal(keys[i], s, dtype=f64)
            for i, s in enumerate(shapes)
        ],
        "trust": [
            jnp.full((12,), -3.0, dtype=f64),
            jnp.zeros((1, 12), dtype=f64),
        ],
    }


def forward(
    params: dict[str, list[jax.Array]],
    x_cont: jax.Array,
    _x_disc: jax.Array,
    _kit: dict[str, jax.Array],
) -> tuple[jax.Array, jax.Array]:
    p = params["physics"]
    bt, wt = params["trust"]
    f64 = jnp.float64
    c = jnp.asarray([0.5, 1e-4, 1.0, 4.0, 12.0, 1e-3, 1e-2, 0.35, 2.0], dtype=f64)
    sp = lambda z: c[0] * (z + jnp.sqrt(z * z + c[1]))

    x_lo = jnp.asarray(
        [
            52.0,
            0.35,
            1.2,
            28.0,
            6.5,
            600.0,
            0.06,
            10.0,
            2.0,
            2.5,
            160.0,
            340.0,
            7800.0,
            105.0,
            7.2,
            420.0,
            18.0,
            0.00018,
        ],
        dtype=f64,
    )
    x_hi = jnp.asarray(
        [
            118.0,
            1.45,
            4.6,
            135.0,
            20.0,
            2600.0,
            0.34,
            45.0,
            95.0,
            15.0,
            405.0,
            520.0,
            9200.0,
            210.0,
            18.2,
            2420.0,
            72.0,
            0.00065,
        ],
        dtype=f64,
    )
    x_mid = c[0] * (x_lo + x_hi)
    x_span = c[0] * (x_hi - x_lo)
    xn = (x_cont - x_mid) / x_span
    lu = jnp.log(sp(x_cont / x_mid) + c[5])

    uc_m18 = jnp.asarray(
        [1, 1, 1, 1, 0, 0, 0, 0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1], dtype=jnp.int8
    ).astype(f64)
    xn_uc = xn * uc_m18
    r2_uc = jnp.mean(xn_uc * xn_uc)
    damp = c[2] / (c[2] + c[8] * r2_uc * r2_uc)
    f_uc = jnp.concatenate([xn_uc, lu * uc_m18])

    h_uc = jnp.tanh(f_uc @ p[0] + c[8] * p[1])
    z = f_uc @ p[2] + c[8] * p[4] + c[7] * damp * (h_uc @ p[3])

    signs = jnp.asarray(
        [
            [0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 0],
            [0, 1, 1, -1, 0, 0, 1, 0, -1, 1, 0, -1],
            [-1, 0, -1, 0, 0, 0, -1, 0, 1, 0, 0, 1],
            [0, 0, 0, 0, -1, -1, -1, 0, 0, 0, 0, 1],
        ],
        dtype=jnp.int8,
    ).astype(f64)
    m_idx = jnp.asarray([4, 5, 6, 7], dtype=jnp.int32)
    m_feat = jnp.stack([xn[m_idx], lu[m_idx]], axis=1)

    wm = sp(p[5]) + c[6]
    gate = c[2] + c[7] * damp * (
        jax.nn.sigmoid(jnp.einsum("h,hkj->kj", h_uc, p[6])) - c[0]
    )
    m_lin = jnp.einsum("ki,kij->kj", m_feat, wm) * gate
    m_free = jnp.einsum("ki,kij->kj", m_feat, p[7])
    z = z + jnp.sum(signs * m_lin + (c[2] - signs * signs) * m_free, axis=0)

    y_exp = jnp.exp(c[4] * jnp.tanh(z / c[4]))
    off = jnp.asarray(
        [0.05, 0.01, 0.01, 0.0, 1e-4, 1e-4, 0.05, 0.01, 0.05, 0.1, 0.05, 0.01],
        dtype=f64,
    )
    y_raw = off + y_exp
    y_tau = y_raw.at[5].set(y_raw[4] + y_raw[5])
    wet = c[5] + (c[2] - c[8] * c[5]) * jax.nn.sigmoid(z[3])
    y = y_tau.at[3].set(wet)

    r2 = jnp.mean(xn * xn)
    ls = (
        bt + c[0] * jnp.tanh(jnp.stack([r2]) @ wt) + jnp.log(c[2] + r2 + c[0] * r2 * r2)
    )
    return y, ls
