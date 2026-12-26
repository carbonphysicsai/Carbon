"""Starter surrogate for `evtol-dclink-film-capacitor-ripple-thermal@1.0` (1D textbook causal baseline + compact width-2 residual, < 400 B float consts)."""

from __future__ import annotations

import jax
import jax.numpy as jnp

CONFIG = {
    "steps": 162,
    "learning_rate": 0.01,
    "min_lr_ratio": 0.05,
    "polish_lbfgs_steps": 4,
    "train_fraction": 0.8,
    "n_members": 2,
    "optimizer": "adamw",
    "weight_decay": 0.35,
}


def _block_specs() -> tuple[tuple[int, int, int], ...]:
    d_e = 2
    return (
        (d_e, 2, 2),  # 0. y3, y5 (+gap): enc, m=phi_g(2)
        (d_e + 4, 4, 2),  # 1. y4a, y4b (+V, +I): [enc, phi_g, phi_k], m=[phi_v, phi_i]
        (
            d_e + 2,
            6,
            2,
        ),  # 2. y1a, y1b (+V, +I, -k): [enc, phi_g], m=[phi_v, phi_i, -phi_k]
        (
            d_e + 2,
            7,
            1,
        ),  # 3. y11 (-V, -I, +k): [enc, phi_g], m=[-phi_v, -phi_i, +phi_k, th_margin]
        (
            d_e + 11,
            3,
            3,
        ),  # 4. y7, y13_rat, y8 (+I): [enc, phi_g, phi_v, phi_k, l_cap, l_y3, lx8, lx9, clamp_w], m=[phi_i, y0_n]
        (d_e + 6, 2, 1),  # 5. y10 (-V): [enc, phi_g, phi_i, phi_k], m=-phi_v
        (d_e + 15, 0, 7),  # 6. free y[2a,2b, 6, 9, 12_rat, 14, 15]
    )


def init(key: jax.Array, _kit: dict[str, jax.Array]) -> dict[str, list[jax.Array]]:
    f64 = jnp.float64
    d_fuc, d_huc, h_f, h_m = 47, 2, 2, 2
    two_layer = False
    shapes: list[tuple[int, ...]] = []
    if d_huc > 0:
        shapes.extend([(d_fuc, d_huc), (d_huc,)])
        if two_layer:
            shapes.extend([(d_huc, d_huc), (d_huc,)])
    for d_u, d_m, n_out in _block_specs():
        if h_f > 0:
            shapes.extend([(d_u, h_f), (h_f,), (h_f + d_u, n_out), (n_out,)])
        else:
            shapes.extend([(d_u, n_out), (n_out,)])
        if d_m > 0:
            if h_m > 0:
                shapes.extend([(d_u, h_m), (d_m, h_m), (h_m,), (h_m + d_m, n_out)])
            else:
                shapes.extend([(d_m, n_out)])
    keys = jax.random.split(key, len(shapes) + 3)
    return {
        "physics": [
            0.05 * jax.random.normal(keys[j], s, dtype=f64)
            for j, s in enumerate(shapes)
        ],
        "trust": [
            jnp.full((16,), -3.0, dtype=f64),
            jnp.zeros((1, 16), dtype=f64),
        ],
    }


def forward(
    params: dict[str, list[jax.Array]],
    x_cont: jax.Array,
    x_disc: jax.Array,
    kit: dict[str, jax.Array],
) -> tuple[jax.Array, jax.Array]:
    f64 = jnp.float64
    p = params["physics"]
    bt, wt = params["trust"]
    d_huc, h_f, h_m = 2, 2, 2
    two_layer, rich_cross, rich_trust = False, False, False

    c = jnp.asarray(
        [0.5, 1e-4, 1.0, 6.0, 1e-5, 2.0, 1e-2, 4.0, 0.04, 100.0, 20.0, 0.01],
        dtype=f64,
    )
    c_half, c_e4, c_one, c_six, c_e5, c_two, c_e2, c_four, c_p04, c_100, c_20, c_p01 = c
    c_1m2e5 = c_one - c_two * c_e5
    m_mask = jnp.asarray(
        [
            0.0,
            0.0,
            0.0,
            0.0,
            0.0,
            1.0,
            1.0,
            1.0,
            0.0,
            0.0,
            0.0,
            1.0,
            0.0,
            0.0,
            0.0,
            0.0,
            0.0,
        ],
        dtype=f64,
    )
    one1 = jnp.ones((1,), dtype=f64)
    one2 = jnp.ones((2,), dtype=f64)
    one3 = jnp.ones((3,), dtype=f64)

    sp_pos = lambda z: c_half * (z + jnp.sqrt(z * z + c_e4))
    sp_w = lambda z: c_half * (z + jnp.sqrt(z * z + c_e2))
    exp_b = lambda z: jnp.exp(c_six * jnp.tanh(z / c_six))
    pos_lin = lambda z: c_half * (z + jnp.sqrt(z * z + c_p04))

    x_mid = kit["x_mid"]
    xn = (x_cont - x_mid) / kit["x_span"]
    x_safe = c_half * (x_cont + jnp.sqrt(x_cont * x_cont + c_e2))
    lx = jnp.log(x_safe / x_mid)

    d0 = jnp.asarray(x_disc[0], dtype=f64) - c_one
    w_cls = jnp.stack(
        [c_half * d0 * (d0 - c_one), c_one - d0 * d0, c_half * d0 * (d0 + c_one)]
    )
    mt = kit["dclink_dielectric_table"]
    props = w_cls @ mt
    mt_mean = jnp.mean(mt, axis=0)
    l_props = jnp.log(sp_pos(props) / mt_mean)
    p_norm = (props - mt_mean) / mt_mean

    uc_mask = c_one - m_mask
    l_cap = lx[3] + l_props[0] + lx[0] + lx[1] - c_two * lx[2]
    l_esr_d = l_props[1] - lx[8] - l_cap
    l_esr_m = lx[13] + lx[1] - lx[0] - lx[3] + c_half * lx[8]
    l_esr_s = lx[12] - lx[3]
    clamp_w = (x_safe[16] / x_mid[16]) / (x_safe[0] / x_mid[0])
    base_peec = jnp.stack([l_cap, l_esr_d, l_esr_m, l_esr_s, clamp_w])
    if rich_cross:
        extra_peec = jnp.stack(
            [
                jnp.log(clamp_w),
                lx[4] + c_half * lx[8],
                lx[1] - lx[0],
                lx[9],
                jnp.tanh(c_half * (xn[14] + xn[15])),
            ]
        )
        f_uc = jnp.concatenate(
            [
                xn * uc_mask,
                lx * uc_mask,
                l_props,
                jnp.stack([d0, d0 * d0]),
                base_peec,
                extra_peec,
            ]
        )
    else:
        f_uc = jnp.concatenate(
            [xn * uc_mask, lx * uc_mask, l_props, jnp.stack([d0, d0 * d0]), base_peec]
        )

    idx = 0
    if d_huc > 0:
        w_e1, b_e1 = p[idx : idx + 2]
        idx += 2
        enc = jnp.tanh(f_uc @ w_e1 + c_two * b_e1)
        if two_layer:
            w_e2, b_e2 = p[idx : idx + 2]
            idx += 2
            enc = enc + jnp.tanh(enc @ w_e2 + c_two * b_e2)
    else:
        enc = f_uc

    phi_g = jnp.stack([xn[5], lx[5]])
    phi_v = jnp.stack([xn[6], lx[6]])
    phi_i = jnp.stack([xn[7], lx[7]])
    phi_k = jnp.stack([xn[11], lx[11]])

    def run_blk(
        u_vec: jax.Array,
        m_vec: jax.Array | None,
        tau: jax.Array | None,
        pos: int,
    ) -> tuple[jax.Array, int]:
        if h_f > 0:
            wf1, bf1, wf_out, bfo = p[pos : pos + 4]
            pos += 4
            hf = jnp.tanh(u_vec @ wf1 + c_two * bf1)
            out = jnp.concatenate([hf, u_vec]) @ wf_out + c_two * bfo
        else:
            wf_out, bfo = p[pos : pos + 2]
            pos += 2
            out = u_vec @ wf_out + c_two * bfo
        if m_vec is not None and tau is not None:
            if h_m > 0:
                wmc, wmm, bm, vm_out = p[pos : pos + 4]
                pos += 4
                hm = jnp.tanh(u_vec @ wmc + m_vec @ sp_w(wmm) + c_two * bm)
                mono = jnp.concatenate([hm, m_vec]) @ (sp_w(vm_out) + c_p01)
            else:
                vm_out = p[pos]
                pos += 1
                mono = m_vec @ (sp_w(vm_out) + c_p01)
            out = out + tau * mono
        return out, pos

    s_sc = kit["y_scale"]
    t_base = sp_pos(x_cont[10])

    # 0. Pure geometry-frequency +gap channels: y[3] (ESL), y[5] (skew)
    z_g, idx = run_blk(enc, phi_g, one2, idx)

    # 1. (+V, +I) dual power loss: y[4]
    u_no_vi = jnp.concatenate([enc, phi_g, phi_k])
    z_vi, idx = run_blk(u_no_vi, jnp.concatenate([phi_v, phi_i]), one2, idx)

    # 2. (+V, +I, -k) dual core-to-base delta-T: y[1] -> exact y[0] = T_base + y[1]
    u_no_vik = jnp.concatenate([enc, phi_g])
    m_vik = jnp.concatenate([phi_v, phi_i, -phi_k])
    z_th1, idx = run_blk(u_no_vik, m_vik, one2, idx)

    exp_up = exp_b(jnp.stack([z_g[0], z_g[1], z_vi[0], z_vi[1], z_th1[0], z_th1[1]]))
    y3 = c_e5 + s_sc[3] * exp_up[0]
    y5 = c_one + c_e5 + s_sc[5] * exp_up[1]
    y4 = c_e5 + c_half * s_sc[4] * (exp_up[2] + exp_up[3])
    y1 = c_e5 + c_half * s_sc[1] * (exp_up[4] + exp_up[5])
    y0 = t_base + y1

    # 3. Safety margin y[11] (-V, -I, +k) anchored to (T_max - y0) / T_max
    tmax_safe = sp_pos(props[2])
    th_margin = (tmax_safe - y0) / tmax_safe
    m_sm = jnp.concatenate([-phi_v, -phi_i, phi_k, jnp.stack([th_margin])])
    z_sm, idx = run_blk(u_no_vik, m_sm, one1, idx)

    # 4. +I channels: y[7] (ripple Vpp), y[13] (bus tab temp), y[8] (schoopage VM)
    u_no_i = jnp.concatenate([enc, phi_g, phi_v, phi_k])
    l_y3 = jnp.log(y3 / s_sc[3])
    u_i_ext = jnp.concatenate([u_no_i, jnp.stack([l_cap, l_y3, lx[8], lx[9], clamp_w])])
    y0_n = y0 / c_100
    z_i3, idx = run_blk(u_i_ext, jnp.concatenate([phi_i, jnp.stack([y0_n])]), one3, idx)

    # 5. -V capacitance retention y[10]
    u_no_v = jnp.concatenate([enc, phi_g, phi_i, phi_k])
    z_v, idx = run_blk(u_no_v, -phi_v, one1, idx)

    # 6. Free downstream channels y[2, 6, 9, 12, 14, 15]
    u_down = jnp.concatenate(
        [
            u_no_i,
            phi_i,
            jnp.stack(
                [
                    y0_n,
                    y1 / c_20,
                    jnp.log(y4 / s_sc[4]),
                    xn[0] * y0_n,
                    xn[1] * y0_n,
                    p_norm[4] * y0_n,
                    xn[16] * y0_n,
                ]
            ),
        ]
    )
    z_free, idx = run_blk(u_down, None, None, idx)

    exp_dn = exp_b(jnp.stack([z_i3[0], z_free[0], z_free[1]]))
    y7 = c_e5 + s_sc[7] * exp_dn[0]
    y2 = c_e5 + c_half * s_sc[2] * (exp_dn[1] + exp_dn[2])
    y6 = c_e5 + c_1m2e5 * jax.nn.sigmoid(z_free[2])
    y10 = c_e5 + c_1m2e5 * jax.nn.sigmoid(c_four * jnp.tanh(z_v[0] / c_four) + c_four)

    y12 = t_base + y1 * jnp.exp(jnp.tanh(z_free[4]))
    y13 = t_base + y1 * jnp.exp(jnp.tanh(z_i3[1]))

    lin_dn = pos_lin(
        jnp.stack([z_i3[2], z_free[3], z_sm[0], z_free[5], z_free[6]]) + c_two
    )
    y8 = c_e4 + s_sc[8] * lin_dn[0]
    y9 = c_e4 + s_sc[9] * lin_dn[1]
    y11 = c_e4 + s_sc[11] * lin_dn[2]
    y14 = c_e4 + s_sc[14] * lin_dn[3]
    y15 = c_e4 + s_sc[15] * lin_dn[4]

    y = jnp.stack(
        [y0, y1, y2, y3, y4, y5, y6, y7, y8, y9, y10, y11, y12, y13, y14, y15]
    )

    r2 = jnp.mean(xn * xn)
    if rich_trust:
        r4 = jnp.mean(xn * xn * xn * xn)
        t_in = jnp.stack([r2, r4, d0, d0 * d0])
    else:
        t_in = jnp.stack([r2])
    ls = (
        jnp.log(s_sc + c_e4)
        + (bt + c_two)
        + c_half * jnp.tanh(t_in @ wt)
        + jnp.log(c_one + c_half * r2)
    )
    return y, ls
