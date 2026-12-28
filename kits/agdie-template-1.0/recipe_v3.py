"""Starter surrogate for `sintered-ag-sic-die-attach-delamination@1.0` (1D textbook causal baseline + OOD-shrunk width-3 smooth residual)."""

from __future__ import annotations

import jax
import jax.numpy as jnp

CONFIG = {
    "steps": 250,
    "learning_rate": 0.01,
    "min_lr_ratio": 0.05,
    "polish_lbfgs_steps": 8,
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
    c = jnp.asarray(
        [0.5, 1e-4, 1.0, 4.0, 12.0, 1e-3, 1e-2, 0.35, 2.0, 3.0, 0.35], dtype=f64
    )
    sp = lambda z: c[0] * (z + jnp.sqrt(z * z + c[1]))

    x_lo = jnp.asarray(
        [
            5.5,
            18.0,
            0.04,
            0.28,
            0.8,
            120.0,
            18.0,
            30.0,
            8.0,
            0.12,
            2.0,
            140.0,
            22.0,
            20.0,
            28.0,
            2.6,
            680.0,
            2900.0,
        ],
        dtype=f64,
    )
    x_hi = jnp.asarray(
        [
            11.5,
            75.0,
            0.24,
            0.72,
            9.5,
            680.0,
            85.0,
            85.0,
            34.0,
            1.85,
            16.0,
            310.0,
            68.0,
            68.0,
            210.0,
            7.2,
            980.0,
            3950.0,
        ],
        dtype=f64,
    )
    x_mid = c[0] * (x_lo + x_hi)
    x_span = c[0] * (x_hi - x_lo)
    xn = (x_cont - x_mid) / x_span
    lu = jnp.log(sp(x_cont / x_mid) + c[5])

    uc_m18 = jnp.asarray(
        [1, 1, 1, 1, 0, 0, 1, 1, 0, 0, 1, 1, 1, 1, 1, 1, 1, 1], dtype=jnp.int8
    ).astype(f64)
    xn_uc = xn * uc_m18
    r2_uc = jnp.mean(xn_uc * xn_uc)
    damp = c[2] / (c[2] + c[9] * r2_uc * r2_uc)
    f_uc = jnp.concatenate([xn_uc, lu * uc_m18])

    h_uc = jnp.tanh(f_uc @ p[0] + c[8] * p[1])
    z_slope = f_uc @ p[2] + h_uc @ p[3]
    z = c[3] * p[4] + damp * z_slope

    signs = jnp.asarray(
        [
            [0, 1, 1, 0, 0, 0, 1, 0, 0, 0, 0, 0],
            [0, 0, 1, 0, 0, 0, 1, 1, 1, 1, 0, -1],
            [-1, 0, 0, 0, -1, -1, -1, 0, -1, 0, 0, 1],
            [1, 0, 0, 1, 0, 0, 1, 1, 0, 0, 0, -1],
        ],
        dtype=jnp.int8,
    ).astype(f64)
    m_idx = jnp.asarray([4, 5, 8, 9], dtype=jnp.int32)
    m_feat = jnp.stack([xn[m_idx], lu[m_idx]], axis=1)

    wm = c[10] * sp(p[5]) + c[6]
    gate = c[2] + c[7] * damp * jax.nn.sigmoid(jnp.einsum("h,hkj->kj", h_uc, p[6]))
    m_lin = jnp.einsum("ki,kij->kj", m_feat, wm) * gate
    m_free = damp * jnp.einsum("ki,kij->kj", m_feat, p[7])
    z = z + jnp.sum(signs * m_lin + (c[2] - signs * signs) * m_free, axis=0)

    y_exp = jnp.exp(c[4] * jnp.tanh(z / c[4]))
    off = jnp.asarray(
        [0.1, 1.0, 0.1, 0.01, 0.0001, 0.0001, 0.05, 0.1, 0.001, 0.05, 1.0, 0.01],
        dtype=f64,
    )
    y_raw = off + y_exp
    y_tau = y_raw.at[5].set(y_raw[4] + y_raw[5])
    y = y_tau.at[1].set(c[2] + c[6] + y_exp[1])

    r2 = jnp.mean(xn * xn)
    ls = (
        bt + c[0] * jnp.tanh(jnp.stack([r2]) @ wt) + jnp.log(c[2] + r2 + c[0] * r2 * r2)
    )
    return y, ls
