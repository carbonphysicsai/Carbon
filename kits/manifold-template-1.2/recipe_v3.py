"""Starter surrogate for `rack-cdu-manifold-uqd-maldistribution@1.2` (Door 11).

Generic normalized smooth 8-branch hydraulic network baseline + compact MLP residual (< 320 B <= 1,024 B).
"""

from __future__ import annotations

import jax
import jax.numpy as jnp

CONFIG = {
    "steps": 250,
    "learning_rate": 0.01,
    "polish_lbfgs_steps": 18,
    "train_fraction": 0.85,
    "optimizer": "adamw",
    "weight_decay": 0.04,
}


def init(key: jax.Array, _kit: dict[str, jax.Array]) -> dict[str, list[jax.Array]]:
    ks = jax.random.split(key, 6)
    return {
        "physics": [
            0.01 * jax.random.normal(ks[0], (19, 18), dtype=jnp.float64),
            jnp.zeros((18,), dtype=jnp.float64),
            0.04 * jax.random.normal(ks[1], (19, 16), dtype=jnp.float64),
            jnp.zeros((16,), dtype=jnp.float64),
            0.04 * jax.random.normal(ks[2], (16, 18), dtype=jnp.float64),
            jnp.zeros((7,), dtype=jnp.float64),
        ],
        "trust": [
            jnp.full((18,), -1.5, dtype=jnp.float64),
            jnp.zeros((17, 18), dtype=jnp.float64),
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
        [0.5, 1e-4, 1.0, 0.4, 8.0, 0.2, 0.1, 100.0, 0.05], dtype=jnp.float64
    )
    sp = lambda z: c[0] * (z + jnp.sqrt(z * z + c[1]))

    xn = (x_cont - kit["x_mid"]) / kit["x_span"]
    # Mask law-audited monotone axes (4:supply_p, 9:skew8, 10:surge, 16:mid_foul) in free residual
    xn_safe = xn * jnp.array(
        [
            1.0,
            1.0,
            1.0,
            1.0,
            0.0,
            1.0,
            1.0,
            1.0,
            1.0,
            0.0,
            0.0,
            1.0,
            1.0,
            1.0,
            1.0,
            1.0,
            0.0,
            1.0,
        ],
        dtype=jnp.float64,
    )
    d0 = jnp.asarray(x_disc[0], dtype=jnp.float64) - c[2]
    feat = jnp.concatenate([xn_safe, d0[None]])

    r2 = jnp.mean(xn * xn)
    env = jnp.exp(-c[4] * sp(r2 - c[3]))
    h = jnp.tanh(feat @ w1 + b1)
    res = env * (c[5] * jnp.tanh(feat @ wl) + c[3] * jnp.tanh(h @ w2)) + c[
        0
    ] * jnp.tanh(bl)
    eg = jnp.exp(c[3] * jnp.tanh(g))

    dp_u = sp((x_cont[4] - x_cont[14]) / c[7] + c[0] * (xn[15] + c[2])) + c[5]
    dbr_u = sp(xn[2] + 1.5) + c[5]
    cv_u = sp(xn[7] + 1.5) + c[5]
    sk1_u = sp(xn[8] + c[2])
    sk8_u = sp(xn[9] + c[2])
    srg_u = sp(xn[10] + c[2])
    sw_u = sp(xn[11] + 1.5) + c[6]
    el_u = sp(xn[13] + 1.5)
    mf_u = sp(xn[16] + c[2])
    qb_u = sp(xn[17] + 1.5)

    zf = jnp.linspace(0.0, 1.0, 8, dtype=jnp.float64)
    mid_prof = jnp.exp(-16.0 * ((zf - c[0]) ** 2))
    sk_vec = (
        c[0] * sk1_u * jnp.exp(-4.0 * zf)
        + c[0] * sk8_u * jnp.exp(-4.0 * (c[2] - zf))
        + c[0] * mf_u * mid_prof
    )
    cond_vec = (dbr_u * cv_u * (c[2] + c[8] * qb_u * mid_prof)) / (
        c[2] + c[3] * sk_vec + c[5] * srg_u + c[6] * el_u * zf
    )

    s_sc = kit["y_scale"]
    q_s = c[8] + eg[0] * jnp.sqrt(dp_u) * cond_vec * jnp.exp(c[5] * res[:8])
    q_tot = jnp.sum(q_s)

    dp_hdr = c[0] + eg[1] * s_sc[9] * dp_u * jnp.exp(c[5] * res[9])
    suct = c[5] + eg[2] * s_sc[10] * (dp_u * (c[2] + c[5] * sw_u)) * jnp.exp(
        c[5] * res[10]
    )
    qm = jnp.mean(q_s)
    mald = c[5] + eg[3] * (
        c[7] * jnp.sqrt(jnp.mean((q_s - qm) ** 2) + c[1]) / (qm + c[6])
    ) * jnp.exp(c[5] * res[11])
    q_ideal = eg[0] * jnp.sqrt(dp_u) * dbr_u * cv_u * (c[2] + c[8] * qb_u)
    starv_l4 = jnp.sqrt(jnp.sqrt(jnp.mean((q_ideal / (q_s + c[8])) ** 4) + c[1]))
    starv = c[5] + eg[4] * starv_l4 * jnp.exp(c[5] * jnp.tanh(res[12]))
    vort = c[2] + eg[5] * s_sc[13] * (jnp.sqrt(dp_u) * (c[2] + c[3] * sw_u)) * jnp.exp(
        c[5] * res[13]
    )
    dist = c[8] + eg[6] * s_sc[14] * (c[3] + c[3] * sw_u) * jnp.exp(c[5] * res[14])
    modes = s_sc[15:18] * res[15:18]

    y = jnp.concatenate(
        [q_s, jnp.stack([q_tot, dp_hdr, suct, mald, starv, vort, dist]), modes]
    )
    t_in = jnp.concatenate([h, r2[None]])
    ls = (
        jnp.log(s_sc * 0.35 + c[1])
        + bt
        + c[3] * jnp.tanh(t_in @ wt)
        + jnp.log(c[2] + c[0] * r2)
    )
    return y, ls
