"""Starter surrogate for `two-phase-microchannel-boiling-coldplate@1.0` (Door 10).

Smooth monotone 1D two-phase energy/hydraulic baseline + damped MLP residual (< 360 B <= 1,024 B).
"""

from __future__ import annotations

import jax
import jax.numpy as jnp

CONFIG = {
    "steps": 240,
    "learning_rate": 0.01,
    "polish_lbfgs_steps": 16,
    "train_fraction": 0.85,
    "optimizer": "adamw",
    "weight_decay": 0.04,
}


def init(key: jax.Array, _kit: dict[str, jax.Array]) -> dict[str, list[jax.Array]]:
    ks = jax.random.split(key, 6)
    f_w, h_w, y_w, t_w = 18, 16, 16, 17
    return {
        "physics": [
            0.01 * jax.random.normal(ks[0], (f_w, y_w), dtype=jnp.float64),
            jnp.zeros((y_w,), dtype=jnp.float64),
            0.04 * jax.random.normal(ks[1], (f_w, h_w), dtype=jnp.float64),
            jnp.zeros((h_w,), dtype=jnp.float64),
            0.04 * jax.random.normal(ks[2], (h_w, y_w), dtype=jnp.float64),
            jnp.zeros((y_w,), dtype=jnp.float64),
        ],
        "trust": [
            jnp.full((y_w,), -1.4, dtype=jnp.float64),
            jnp.zeros((t_w, y_w), dtype=jnp.float64),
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
        [0.5, 1e-4, 1.0, 2.0, 8.0, 0.24, 0.09, 32.0, 0.96], dtype=jnp.float64
    )
    sp = lambda z: c[0] * (z + jnp.sqrt(z * z + c[1]))

    xn = (x_cont - kit["x_mid"]) / kit["x_span"]
    mask = jnp.array(
        [
            0.0,
            1.0,
            1.0,
            1.0,
            0.0,
            1.0,
            1.0,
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
        ],
        dtype=jnp.float64,
    )
    d0 = jnp.asarray(x_disc[0], dtype=jnp.float64) - c[2]
    feat = jnp.concatenate([xn * mask, d0[None]])

    r2 = jnp.mean(xn * xn)
    env = jnp.exp(-c[4] * sp(r2 - c[5]))
    h = jnp.tanh(feat @ w1 + b1)
    res = env * (c[6] * jnp.tanh(feat @ wl) + c[5] * jnp.tanh(h @ w2)) + c[
        5
    ] * jnp.tanh(bl)
    eg = jnp.exp(c[5] * jnp.tanh(g))

    u_sh = jnp.array(
        [
            2.0,
            2.0,
            1.5,
            1.5,
            2.0,
            2.0,
            2.0,
            2.0,
            2.0,
            2.0,
            2.0,
            2.0,
            2.0,
            1.5,
            2.0,
            1.5,
            2.0,
        ],
        dtype=jnp.float64,
    )
    uv = sp(xn + u_sh) + c[6]
    q_u, skx_u, sky_u, g_u, sub_u, ps_u, rt_u, bt_u, hd_u = (
        uv[0],
        uv[2],
        uv[3],
        uv[4],
        uv[5],
        uv[6],
        uv[11],
        uv[12],
        uv[13],
    )

    s_sc = kit["y_scale"]
    t_sat_b = c[7] + 12.0 * ps_u
    pin_base = t_sat_b + eg[2] * 7.5 * (q_u / (c[2] + c[5] * g_u)) * jnp.exp(
        c[5] * jnp.tanh(res[2])
    )
    p1 = pin_base + c[3] * skx_u * sky_u
    p2 = pin_base + c[5] * sky_u
    p3 = pin_base
    p4 = pin_base + c[5] * skx_u
    p_top12 = p1 + sp(p2 - p1)
    p_top34 = p3 + sp(p4 - p3)
    p_top = p_top12 + sp(p_top34 - p_top12)

    dt_core = (
        eg[1]
        * 14.0
        * q_u
        * (c[2] + c[5] * rt_u)
        / (c[2] + c[6] * g_u)
        * jnp.exp(c[5] * jnp.tanh(res[1]))
    )
    t_mean = p_top + c[3] + dt_core
    dt_hot = (
        eg[6]
        * 11.0
        * q_u
        * (c[2] + c[5] * rt_u + c[5] * skx_u)
        / (c[2] + c[6] * g_u)
        * jnp.exp(c[5] * jnp.tanh(res[6]))
    )
    t_peak = t_mean + c[3] + dt_hot
    qdeim_d = t_peak - p_top

    dp_kpa = c[6] * s_sc[7] + eg[7] * s_sc[7] * (
        (g_u * g_u / (bt_u * bt_u)) * (c[2] + c[6] * q_u / g_u)
    ) * jnp.exp(c[5] * jnp.tanh(res[7]))

    xe_raw = (
        eg[8]
        * 0.45
        * (q_u / (g_u * (c[2] + c[6] * sub_u)))
        * jnp.exp(c[5] * jnp.tanh(res[8]))
    )
    x_exit = 0.01 + c[8] * (xe_raw / (c[2] + xe_raw))
    vd_raw = eg[9] * 2.4 * xe_raw * jnp.exp(c[5] * jnp.tanh(res[9]))
    void_p90 = 0.02 + c[8] * (vd_raw / (c[2] + vd_raw))
    dr_raw = (
        eg[10]
        * 0.18
        * (q_u * q_u / (g_u * (c[2] + c[6] * sub_u)))
        * jnp.exp(c[5] * jnp.tanh(res[10]))
    )
    dry_frac = 1e-4 + c[8] * (dr_raw / (c[2] + dr_raw))

    chf_m = 0.10 + eg[11] * s_sc[11] * (c[0] + c[5] * g_u / (c[2] + q_u))
    st_raw = (
        eg[12]
        * (c[2] + c[5] * g_u / (c[2] + c[5] * q_u + hd_u))
        * jnp.exp(c[5] * jnp.tanh(res[12]))
    )
    starv = 0.20 + 0.75 * (st_raw / (c[2] + st_raw))
    led_idx = 0.02 + eg[13] * s_sc[13] * (bt_u * bt_u * (c[2] + q_u / g_u)) * jnp.exp(
        c[5] * jnp.tanh(res[13])
    )

    dip_x = s_sc[14] * (c[5] * skx_u * res[14])
    quad_r = s_sc[15] * (c[5] * q_u * (c[2] + c[5] * res[15]))

    y = jnp.stack(
        [
            t_peak,
            t_mean,
            p1,
            p2,
            p3,
            p4,
            qdeim_d,
            dp_kpa,
            x_exit,
            void_p90,
            dry_frac,
            chf_m,
            starv,
            led_idx,
            dip_x,
            quad_r,
        ]
    )
    t_in = jnp.concatenate([h, r2[None]])
    ls = (
        jnp.log(s_sc * 0.35 + c[1])
        + bt
        + c[5] * jnp.tanh(t_in @ wt)
        + jnp.log(c[2] + c[0] * r2)
    )
    return y, ls
