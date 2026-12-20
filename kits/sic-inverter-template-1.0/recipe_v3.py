"""Starter surrogate for `sic-power-inverter-electrothermal-busbar@1.0` (Door 2).

Smooth monotone 1D Foster thermal + parallel-plate busbar inductance baseline + damped MLP residual (< 400 B <= 1,024 B).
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
    wl, bl, w1, b1, w2, g = params["physics"]
    bt, wt = params["trust"]
    c = jnp.asarray(
        [0.5, 1e-4, 1.0, 2.0, 8.0, 0.25, 0.1, 40.0, 0.85], dtype=jnp.float64
    )
    sp = lambda z: c[0] * (z + jnp.sqrt(z * z + c[1]))

    xn = (x_cont - kit["x_mid"]) / kit["x_span"]
    mask = jnp.array(
        [
            1.0,
            0.0,
            1.0,
            1.0,
            1.0,
            1.0,
            1.0,
            1.0,
            0.0,
            1.0,
            0.0,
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
    feat = jnp.concatenate([xn * mask, d0[None]])

    r2 = jnp.mean(xn * xn)
    env = jnp.exp(-c[3] * sp(r2 - c[8]))
    h = jnp.tanh(feat @ w1 + b1)
    res = env * (c[6] * jnp.tanh(feat @ wl) + c[5] * jnp.tanh(h @ w2)) + c[
        5
    ] * jnp.tanh(bl)
    eg = jnp.exp(c[5] * jnp.tanh(g))

    u_sh = jnp.array(
        [
            2.0,
            2.0,
            2.0,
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
            2.0,
            2.0,
            2.0,
            2.0,
        ],
        dtype=jnp.float64,
    )
    uv = sp(xn + u_sh) + c[6]
    v_u, i_u, f_u, sk_u, rg_u, dg_u, wb_u, lp_u, vd_u, q_u, pa_u = (
        uv[0],
        uv[1],
        uv[2],
        uv[3],
        uv[4],
        uv[5],
        uv[6],
        uv[8],
        uv[10],
        uv[15],
        uv[16],
    )

    s_sc = kit["y_scale"]
    loss_w = 50.0 + eg[10] * s_sc[10] * (
        c[5] * i_u * i_u + c[5] * v_u * i_u * f_u * (c[0] + c[6] * rg_u)
    ) * jnp.exp(c[5] * jnp.tanh(res[10]))
    pin_term = 6.0 * (i_u * i_u / (c[2] + c[5] * q_u))
    p1 = c[7] + eg[2] * pin_term * jnp.exp(c[5] * jnp.tanh(res[2])) + c[3] * sk_u
    p2 = c[7] + eg[3] * pin_term * jnp.exp(c[5] * jnp.tanh(res[3]))
    p3 = c[7] + eg[4] * pin_term * jnp.exp(c[5] * jnp.tanh(res[4]))
    p4 = c[7] + eg[5] * pin_term * jnp.exp(c[5] * jnp.tanh(res[5])) + c[3] * sk_u
    p_top12 = p1 + sp(p2 - p1)
    p_top34 = p3 + sp(p4 - p3)
    p_top = p_top12 + sp(p_top34 - p_top12)

    dt_core = (
        eg[1]
        * 12.0
        * (i_u * i_u * (c[2] + c[5] * vd_u) / (c[2] + c[5] * q_u))
        * jnp.exp(c[5] * jnp.tanh(res[1]))
    )
    t_mean = p_top + c[3] + dt_core
    dt_hot = (
        eg[6]
        * 10.0
        * (i_u * i_u * (c[2] + c[5] * vd_u + c[5] * sk_u) / (c[2] + c[5] * q_u))
        * jnp.exp(c[5] * jnp.tanh(res[6]))
    )
    t_peak = t_mean + c[3] + dt_hot
    qdeim_d = t_peak - p_top

    dp_kpa = c[6] * s_sc[7] + eg[7] * s_sc[7] * (q_u * q_u) * jnp.exp(
        c[5] * jnp.tanh(res[7])
    )
    l_nh = c[2] + eg[8] * s_sc[8] * ((lp_u * dg_u) / (c[0] + wb_u)) * jnp.exp(
        c[5] * jnp.tanh(res[8])
    )
    ov_v = 10.0 + eg[9] * s_sc[9] * (l_nh * i_u / (c[2] + c[5] * rg_u)) * jnp.exp(
        c[5] * jnp.tanh(res[9])
    )
    vm_mpa = 5.0 + eg[11] * s_sc[11] * ((c[2] + c[5] * i_u) * (c[2] + vd_u)) * jnp.exp(
        c[5] * jnp.tanh(res[11])
    )
    pd_m = 0.05 + eg[12] * s_sc[12] * (
        (pa_u * dg_u) / (c[2] + c[5] * v_u + c[6] * ov_v)
    ) * jnp.exp(c[5] * jnp.tanh(res[12]))

    rw_raw = (
        eg[13]
        * 0.25
        * (i_u * i_u * (c[2] + c[5] * vd_u) / (c[2] + c[5] * q_u))
        * jnp.exp(c[5] * jnp.tanh(res[13]))
    )
    runaway = 0.01 + c[8] * (rw_raw / (c[2] + rw_raw))

    dip_x = s_sc[14] * (c[5] * sk_u * res[14])
    quad_r = s_sc[15] * (c[5] * i_u * (c[2] + c[5] * res[15]))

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
            l_nh,
            ov_v,
            loss_w,
            vm_mpa,
            pd_m,
            runaway,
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
