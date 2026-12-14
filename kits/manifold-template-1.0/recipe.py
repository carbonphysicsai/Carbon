"""Starter surrogate for `rack-cdu-manifold-uqd-maldistribution` 1.0 (Door 11).

First-order 8-branch rack hydraulic network + generic radial OOD trust (`< 600 B <= 1,024 B` float constants).
"""

from __future__ import annotations

import jax
import jax.numpy as jnp

CONFIG = {
    "steps": 160,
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
            0.04 * jax.random.normal(keys[0], (5,), dtype=jnp.float64),
            0.04 * jax.random.normal(keys[1], (16, 6), dtype=jnp.float64),
            0.04 * jax.random.normal(keys[2], (6,), dtype=jnp.float64),
            0.04 * jax.random.normal(keys[3], (6, 18), dtype=jnp.float64),
            0.04 * jax.random.normal(keys[4], (18,), dtype=jnp.float64),
        ],
        "trust": [
            jnp.full((18,), -2.6, dtype=jnp.float64),
            jnp.zeros((7, 18), dtype=jnp.float64),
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
        [0.5, 1e-4, 60.0, 2.5, 0.23, 95.0, 15.5, 4.3, 9.81, 0.21, 32.0, 0.24],
        dtype=jnp.float64,
    )

    xn = (x_cont - kit["x_mid"]) / kit["x_span"]
    disc_f = jnp.asarray(x_disc[0], dtype=jnp.float64) - c[0]
    feat = jnp.concatenate([xn, disc_f[None]])

    h = jnp.tanh(feat @ w1 + b1)
    res = h @ w2 + b2
    sp = lambda z: c[0] * (z + jnp.sqrt(z * z + c[1]))
    r2_ood = jnp.mean(xn * xn)
    xm_rad = jnp.concatenate([xn[:4], xn[5:9], xn[10:]])
    # Isotropic radial support envelope over normalized inputs (no column picking)
    pm = c[9] * jnp.exp(-c[10] * sp(jnp.mean(xm_rad * xm_rad) - c[11]))
    eg = jnp.exp(0.45 * jnp.tanh(g))

    dp_av = sp(
        x_cont[4] * ((1.0 - 0.35 * pm) + 0.35 * pm * x_cont[14] * x_cont[14])
        - x_cont[13]
    ) + (5.0 - 2.5 * pm)
    cv_n = sp(x_cont[7]) + c[4]
    z_f = jnp.linspace(0.0, 1.0, 8, dtype=jnp.float64)
    c1, c8 = x_cont[8], x_cont[9]
    clogs = jnp.concatenate(
        [
            (pm * c1)[None],
            0.08 * pm * (c1 * (1.0 - z_f[1:7]) + c8 * z_f[1:7]),
            ((0.21 + 0.39 * pm) * c8)[None],
        ]
    )
    cv_e = sp(cv_n * (1.0 - clogs)) + c[4]
    a_br = 0.7854 * (sp(x_cont[2]) + c[3]) ** 2
    r_br = eg[0] * (pm * 180.0 / (a_br * a_br + c[2]) + (c[6] / (cv_e * cv_e) + c[7]))
    dp_net = sp(dp_av - pm * c[8] * sp(x_cont[12]) * z_f) + c[3]
    q_s = jnp.sqrt(dp_net / r_br) * jnp.exp(0.25 * pm * jnp.tanh(res[:8]))
    q_tot = jnp.sum(q_s)
    dp_rk = eg[1] * dp_av * (1.0 + 0.25 * pm * jnp.tanh(res[9])) + 2.0
    p_hyd = (dp_rk * q_tot) / c[2]
    npsha = sp(
        (1.0 - pm + pm * eg[2]) * (c[5] + 0.50 * x_cont[13])
        + 10.0 * pm * jnp.tanh(res[11])
    ) + (5.0 - 3.0 * pm)
    dt_each = (sp(x_cont[10]) + 50.0) * (0.012 + 0.020 / (q_s + 0.45))
    dt_m = jnp.mean(dt_each)
    dt_st = (
        ((1.0 - pm) + pm * eg[3])
        * (
            dt_m
            + pm
            * c[0]
            * jnp.log(jnp.mean(jnp.exp(2.0 * jnp.tanh((dt_each - dt_m) / 20.0) * 20.0)))
            + (1.0 - pm) * 8.0 * c8
        )
        * jnp.exp(0.25 * pm * jnp.tanh(res[12]))
    )
    qm = jnp.mean(q_s)
    mald = (
        ((1.0 - pm) + pm * eg[4])
        * (100.0 * jnp.sqrt(jnp.mean((q_s - qm) ** 2) + c[1]) / (qm + 0.45))
        * jnp.exp(0.25 * pm * jnp.tanh(res[13]))
    )
    pods = (
        pm * (b2[14:18] + 0.5 * kit["y_scale"][14:18] * jnp.tanh(res[14:18]))
        + 1e-5 * dp_av
    )

    y = jnp.concatenate(
        [q_s, jnp.stack([q_tot, dp_rk, p_hyd, npsha, dt_st, mald]), pods]
    )
    raw_ls = (
        jnp.log(kit["y_scale"] * (0.40 - 0.12 * pm) + c[1])
        + (bt + 1.65)
        + (0.20 + 0.55 * pm) * jnp.tanh(jnp.concatenate([h, r2_ood[None]]) @ wt)
    )
    log_sig = raw_ls + jnp.log(1.0 + 0.55 * r2_ood)
    return y, log_sig
