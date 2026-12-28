"""Starter baseline for `evtol-dclink-film-capacitor-ripple-thermal@1.1` (1D textbook analytical + log-linear ridge)."""

from __future__ import annotations

import jax
import jax.numpy as jnp

CONFIG = {
    "steps": 200,
    "learning_rate": 0.01,
    "min_lr_ratio": 0.05,
    "polish_lbfgs_steps": 12,
    "train_fraction": 0.8,
    "n_members": 3,
    "optimizer": "adamw",
    "weight_decay": 0.40,
    "seed": 0,
}

_FREE_IDX = (0, 1, 2, 3, 4, 6, 7, 9, 10, 11, 13, 14, 16, 17)
_BOUNDS_LO = (
    32.0,
    28.0,
    2.4,
    1.4,
    0.8,
    0.15,
    0.16,
    550.0,
    30.0,
    16.0,
    1.25,
    25.0,
    0.42,
    0.12,
    2.15,
    1.8,
    1.90,
    2.20,
)
_BOUNDS_HI = (
    96.0,
    82.0,
    7.2,
    4.2,
    3.6,
    1.40,
    0.52,
    1150.0,
    260.0,
    72.0,
    2.95,
    80.0,
    3.10,
    1.95,
    3.25,
    16.5,
    4.60,
    6.40,
)


def init(key: jax.Array, _kit: dict[str, jax.Array]) -> dict[str, list[jax.Array]]:
    ks = jax.random.split(key, 5)
    return {
        "physics": [
            0.05 * jax.random.normal(ks[0], (28, 12), dtype=jnp.float64),
            0.05 * jax.random.normal(ks[1], (12,), dtype=jnp.float64),
            0.05 * jax.random.normal(ks[2], (12,), dtype=jnp.float64),
        ],
        "trust": [
            jnp.full((12,), -3.0, dtype=jnp.float64),
            jnp.zeros((1, 12), dtype=jnp.float64),
        ],
    }


def forward(
    params: dict[str, list[jax.Array]],
    x_cont: jax.Array,
    _x_disc: jax.Array,
    _kit: dict[str, jax.Array],
) -> tuple[jax.Array, jax.Array]:
    phys, trust = params["physics"], params["trust"]
    x_lo = jnp.asarray(_BOUNDS_LO, dtype=jnp.float64)
    x_hi = jnp.asarray(_BOUNDS_HI, dtype=jnp.float64)
    x_mid = 0.5 * (x_lo + x_hi)
    xn = (x_cont - x_mid) / (0.5 * (x_hi - x_lo))
    ratio = x_cont / x_mid
    log_r = jnp.log(0.5 * (ratio + jnp.sqrt(ratio * ratio + 1e-4)) + 1e-3)

    idx = jnp.asarray(_FREE_IDX, dtype=jnp.int32)
    feat = jnp.concatenate([xn[idx], log_r[idx]])
    u = 0.5 * (xn + log_r)
    d_1d = jnp.stack(
        [
            -u[12],
            u[5],
            u[15],
            0.25 * u[5],
            -0.5 * u[12],
            -0.5 * u[12],
            u[8] + 0.4 * u[15] - 0.5 * u[12],
            u[8],
            u[8],
            u[8],
            u[8],
            -u[8] - 0.4 * u[15] + 0.5 * u[12],
        ]
    )
    gain = 0.5 * (phys[2] + jnp.sqrt(phys[2] * phys[2] + 1e-4)) + 0.05
    z = jnp.dot(feat, phys[0]) + 2.5 * phys[1] + gain * d_1d
    mag = jnp.exp(10.0 * jnp.tanh(0.1 * z))
    y_pred = mag.at[3].set(1.0 + 1e-2 + mag[3]).at[5].set(mag[4] + mag[5])
    r2 = jnp.mean(jnp.square(xn))
    log_sigma = (
        trust[0]
        + 0.5 * jnp.tanh(jnp.dot(jnp.stack([r2]), trust[1]))
        + jnp.log(1.0 + 0.5 * r2)
    )
    return y_pred, log_sigma
