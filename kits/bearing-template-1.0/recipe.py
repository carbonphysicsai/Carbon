"""Starter surrogate for `cross-roller-bearing-tilt-contact` 1.0 (Door 12).

First-order crossed-roller overturning + flange thickness compliance + generic radial OOD trust (`< 800 B <= 1,024 B`).
"""

from __future__ import annotations

import jax
import jax.numpy as jnp

CONFIG = {
    "steps": 175,
    "learning_rate": 0.004,
    "polish_lbfgs_steps": 6,
    "train_fraction": 0.85,
    "optimizer": "adamw",
    "weight_decay": 0.02,
}


def init(key: jax.Array, _kit: dict[str, jax.Array]) -> dict[str, list[jax.Array]]:
    keys = jax.random.split(key, 7)
    return {
        "physics": [
            0.04 * jax.random.normal(keys[0], (7,), dtype=jnp.float64),
            0.04 * jax.random.normal(keys[1], (15, 6), dtype=jnp.float64),
            0.04 * jax.random.normal(keys[2], (6,), dtype=jnp.float64),
            0.04 * jax.random.normal(keys[3], (6, 14), dtype=jnp.float64),
            0.04 * jax.random.normal(keys[4], (14,), dtype=jnp.float64),
        ],
        "trust": [
            jnp.full((14,), -2.6, dtype=jnp.float64),
            jnp.zeros((7, 14), dtype=jnp.float64),
        ],
    }


def forward(
    params: dict[str, list[jax.Array]],
    x_cont: jax.Array,
    x_disc: jax.Array,
    kit: dict[str, jax.Array],
) -> tuple[jax.Array, jax.Array]:
    g, w1, b1, w2, b2 = params["physics"]
    bt, wt = params["trust"]
    c = jnp.asarray(
        [0.5, 1e-4, 1.0, 28.0, 100.0, 0.02, 8.0, 0.35, 0.58, 14.0, 0.26],
        dtype=jnp.float64,
    )

    xn = (x_cont - kit["x_mid"]) / kit["x_span"]
    d0 = (jnp.asarray(x_disc[0], dtype=jnp.float64) - c[3]) / c[3]
    d1 = jnp.asarray(x_disc[1], dtype=jnp.float64) - c[2]
    feat = jnp.concatenate([xn, jnp.stack([d0, d1])])
    feat_m = jnp.concatenate([xn[:4], xn[6:9], xn[10:], jnp.stack([d0, d1])])

    h = jnp.tanh(feat_m @ w1[:12] + b1)
    res = h @ w2 + b2
    sp_pre = lambda z: c[0] * (z + jnp.sqrt(z * z + c[1]))
    r2_ood = jnp.mean(xn * xn)
    # Isotropic radial support envelope over normalized inputs (no column picking)
    pm = c[8] * jnp.exp(-c[9] * sp_pre(jnp.mean(feat_m[:10] * feat_m[:10]) - c[10]))
    eg = jnp.exp(0.50 * jnp.tanh(g))
    sp = lambda z: c[0] * (z + jnp.sqrt(z * z + c[1]))

    dp, dr, _lr = sp(x_cont[0]) + c[3], sp(x_cont[1]) + c[2], sp(x_cont[2]) + c[2]
    pre, tfl, eh = sp(x_cont[4]) + c[0], sp(x_cont[5]) + c[2], sp(x_cont[6]) + c[3]
    fr, fa, mov, _rpm = (
        sp(x_cont[7]) + c[2],
        sp(x_cont[8]) + c[2],
        sp(x_cont[9]) + c[2],
        sp(x_cont[10]) + c[2],
    )

    stiff_1d = (dp * dp) * (c[2] + 0.20 * pre) * (c[2] + 0.06 * tfl)
    c_flange = 85.0 / ((eh / c[4]) * ((tfl / c[6]) ** 2.1) * (dp * 0.5))
    tilt = (
        eg[0]
        * mov
        * (160.0 / stiff_1d + pm * 0.014 * c_flange)
        * jnp.exp(0.25 * pm * jnp.tanh(res[0]))
        + 0.05
    )
    r_def = (eg[0] * (1.0 - pm) + pm * eg[1]) * (
        fr * 0.08 / (dp * 0.05) * (1.0 - 0.5 * pm)
        + pm * fr * 0.008 * (1.0 + 4.0 / (eh / c[4]))
    ) * jnp.exp(0.25 * pm * jnp.tanh(res[1])) + (0.48 - 0.18 * pm)
    a_def = (eg[0] * (1.0 - pm) + pm * eg[2]) * (
        fa * 0.12 / (dp * 0.05) * (1.0 - 0.5 * pm)
        + pm * (fa * 0.012 + mov * 0.06) / ((eh / c[4]) * ((tfl / c[6]) ** 1.8))
    ) * jnp.exp(0.25 * pm * jnp.tanh(res[2])) + (0.48 - 0.18 * pm)
    tau_h = eg[1] * (120.0 * jnp.sqrt((mov + 0.3 * fr) / (dp * dr))) * jnp.exp(
        0.25 * pm * jnp.tanh(res[3])
    ) + (39.0 - 9.0 * pm)
    trunc = (0.45 * (1.0 - pm) + pm * eg[4] * 0.46) * jnp.exp(
        0.25 * pm * jnp.tanh(res[4])
    ) + 0.03 * pm
    fric = ((1.0 - pm) + pm * eg[5]) * (
        0.076 - 0.016 * pm + (0.039 - 0.004 * pm) * pre
    ) * (c[2] + (0.002 + 0.002 * pm) * mov) * jnp.exp(
        0.25 * pm * jnp.tanh(res[5])
    ) + 0.01 * pm
    l10 = (
        (5.4 * (1.0 - pm) + pm * 5.4 * eg[6])
        + 0.12 * pm * d1
        - 0.35 * jnp.log(c[2] + mov / c[3] + fr / (c[4] * c[3]))
        + 0.25 * pm * jnp.tanh(res[6])
    )
    mass = (
        (1.0 - pm) * (0.25 + 0.075 * (dp / c[4]) * (dr + tfl))
        + pm
        * (0.18 + 0.065 * (dp / c[4]) * (dr + 1.35 * tfl) * (0.55 + 0.45 * eh / c[4]))
        * jnp.exp(0.20 * pm * jnp.tanh(res[7]))
        + c[5] * pm
    )

    pods = (
        pm
        * (b2[8:14] + 0.5 * kit["y_scale"][8:14] * jnp.tanh((feat @ w1) @ w2[:, 8:14]))
        + 1e-5 * mov
    )
    y = jnp.concatenate(
        [jnp.stack([tilt, r_def, a_def, tau_h, trunc, fric, l10, mass]), pods]
    )
    raw_ls = (
        jnp.log(kit["y_scale"] * (0.40 - 0.12 * pm) + c[1])
        + (bt + 1.65)
        + (0.20 + 0.55 * pm) * jnp.tanh(jnp.concatenate([h, r2_ood[None]]) @ wt)
    )
    log_sig = raw_ls + jnp.log(1.0 + 0.55 * r2_ood)
    return y, log_sig
