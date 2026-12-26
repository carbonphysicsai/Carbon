"""Starter surrogate for `dripless-quick-disconnect-poppet-cavitation@1.0` (1D textbook causal baseline + compact width-2 residual, < 400 B float consts)."""

from __future__ import annotations

import jax
import jax.numpy as jnp

CONFIG = {
    "steps": 160,
    "learning_rate": 0.01,
    "min_lr_ratio": 0.05,
    "polish_lbfgs_steps": 4,
    "train_fraction": 0.8,
    "n_members": 2,
    "optimizer": "adamw",
    "weight_decay": 0.45,
}


def _block_specs() -> tuple[tuple[int, int, int], ...]:
    d_e = 2
    return (
        (
            d_e + 6,
            4,
            1,
        ),  # 0. y0 (dP): [enc, phi_m(2), lx1, lx2, lx3, lx12], m=[+phi_q, -phi_d]
        (
            d_e + 4,
            6,
            3,
        ),  # 1. y2, y3, y11 (cav): [enc, phi_d, phi_m], m=[+phi_q, -phi_p, tanh(inv_sig), log(inv_sig)]
        (
            d_e + 6,
            5,
            6,
        ),  # 2. y5,6,8,9,10,14 (mom): [enc, phi_d, phi_q, phi_p], m=[+phi_m(2), +m_bend(3)]
        (
            d_e + 6,
            4,
            1,
        ),  # 3. y12 (hoop): [enc, phi_d, phi_q, phi_m], m=[+phi_p(2), +p_hoop(2)]
        (
            d_e + 6,
            4,
            1,
        ),  # 4. y15 (shear): [enc, phi_d, phi_p, phi_m], m=[+phi_q(2), +y0_n, +log(y0_n)]
        (
            d_e + 11,
            0,
            2,
        ),  # 5. y4, y13 (free): [enc, phi_d, phi_q, phi_p, phi_m, m_bend(3)]
    )


def init(key: jax.Array, _kit: dict[str, jax.Array]) -> dict[str, list[jax.Array]]:
    f64 = jnp.float64
    d_fuc, d_huc, h_f, h_m = 29, 2, 2, 2
    two_layer = False
    shapes: list[tuple[int, ...]] = []
    if d_huc > 0:
        shapes.extend([(d_fuc, d_huc), (d_huc,)])
        if two_layer:
            shapes.extend([(d_huc, d_huc), (d_huc,)])
    d_e = d_huc if d_huc > 0 else d_fuc
    shapes.extend(
        [
            (d_e + 6, 3),  # w_bend
            (d_e + 6, 2),  # w_hoop
            (1,),  # w_erode
            (d_e + 6,),  # w_cv_u
            (2,),  # w_cv_d
            (1,),  # b_cv
        ]
    )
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
        [0.5, 1e-4, 1.0, 6.0, 1e-5, 2.0, 1e-2, 60.0, 0.04, 10.0, 0.01, 0.35],
        dtype=f64,
    )
    c_half, c_e4, c_one, c_six, c_e5, c_two, c_e2, c_60, c_p04, c_10, c_p01, c_p35 = c
    c_1m2e5 = c_one - c_two * c_e5
    m_mask = jnp.asarray(
        [
            1.0,
            0.0,
            0.0,
            0.0,
            0.0,
            0.0,
            1.0,
            1.0,
            0.0,
            1.0,
            0.0,
            0.0,
            0.0,
            0.0,
            0.0,
            0.0,
            0.0,
        ],
        dtype=f64,
    )
    tau_cav = jnp.asarray([1.0, -1.0, -1.0], dtype=f64)
    tau_mom = jnp.asarray([1.0, -1.0, 1.0, 1.0, 1.0, 1.0], dtype=f64)
    one1 = jnp.ones((1,), dtype=f64)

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
    mt = kit["uqd_material_table"]
    props = w_cls @ mt
    mt_mean = jnp.mean(mt, axis=0)
    p_rel = sp_pos(props) / mt_mean
    l_props = jnp.log(p_rel)
    p_norm = p_rel - c_one

    uc_mask = c_one - m_mask
    base_thermo = jnp.stack(
        [
            p_norm[1] * xn[14],
            p_norm[1] * xn[8],
            lx[1],
            lx[3],
        ]
    )
    if rich_cross:
        extra_cross = jnp.stack(
            [
                p_norm[0] * p_norm[1] * xn[14],
                jnp.sqrt(xn[14] * xn[14] + c_e2),
                xn[4] * xn[15],
                xn[10] * xn[8],
                lx[4] - lx[5] - lx[1],
                lx[11] - lx[12],
            ]
        )
        f_uc = jnp.concatenate(
            [xn * uc_mask, l_props, jnp.stack([d0, d0 * d0]), base_thermo, extra_cross]
        )
    else:
        f_uc = jnp.concatenate(
            [xn * uc_mask, l_props, jnp.stack([d0, d0 * d0]), base_thermo]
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

    w_bend, w_hoop, w_erode, w_cv_u, w_cv_d, b_cv = p[idx : idx + 6]
    idx += 6

    phi_d = jnp.stack([xn[0], lx[0]])
    phi_q = jnp.stack([xn[6], lx[6]])
    phi_p = jnp.stack([xn[7], lx[7]])
    phi_m = jnp.stack([xn[9], lx[9]])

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
    q_safe = sp_pos(x_cont[6])
    q_rel = q_safe / x_mid[6]

    # 0. Stage-1 Pressure drop y[0]: independent of P_sup
    u_no_dqp = jnp.concatenate([enc, phi_m, jnp.stack([lx[1], lx[2], lx[3], lx[12]])])
    z_dp, idx = run_blk(u_no_dqp, jnp.concatenate([phi_q, -phi_d]), one1, idx)
    y0 = c_e5 + s_sc[0] * exp_b(z_dp[0])
    y0_n = y0 / s_sc[0]

    # 1D Textbook Cv scaling + monotone (+D) residual
    u_no_d = jnp.concatenate([enc, phi_q, phi_p, phi_m])
    z_cv = jnp.dot(u_no_d, w_cv_u) + jnp.dot(phi_d, sp_w(w_cv_d) + c_p01) + b_cv[0]
    cv_1d = s_sc[1] * (q_rel / jnp.sqrt(y0_n / p_rel[2]))
    y1 = c_e5 + cv_1d * jnp.exp(c_p35 * jnp.tanh(z_cv))

    # 1. Cavitation cascade: y[2], y[3], y[11]
    dp_avail = sp_pos(x_cont[7] - props[4])
    inv_sig = y0 / dp_avail
    u_no_qp = jnp.concatenate([enc, phi_d, phi_m])
    m_cav = jnp.concatenate(
        [phi_q, -phi_p, jnp.stack([jnp.tanh(inv_sig), jnp.log(inv_sig)])]
    )
    z_cav, idx = run_blk(u_no_qp, m_cav, tau_cav, idx)
    y2 = c_e5 + c_1m2e5 * jax.nn.sigmoid(z_cav[0])

    # 2. Moment & thermo-elastic stress/strain group: y[5, 6, 8, 9, 10, 14]
    u_no_m = jnp.concatenate([enc, phi_d, phi_q, phi_p])
    m_bend = (sp_pos(x_cont[9]) / x_mid[9]) * jnp.exp(c_two * jnp.tanh(u_no_m @ w_bend))
    z_mom, idx = run_blk(u_no_m, jnp.concatenate([phi_m, m_bend]), tau_mom, idx)

    # 3. Pin1 throat hoop strain y[12] (+P)
    u_no_p = jnp.concatenate([enc, phi_d, phi_q, phi_m])
    p_hoop = (sp_pos(x_cont[7]) / x_mid[7]) * jnp.exp(c_two * jnp.tanh(u_no_p @ w_hoop))
    z_p12, idx = run_blk(u_no_p, jnp.concatenate([phi_p, p_hoop]), one1, idx)

    # 4. Pin4 outlet shear strain y[15] (+Q, coupled to y0)
    u_no_q = jnp.concatenate([enc, phi_d, phi_p, phi_m])
    z_q15, idx = run_blk(
        u_no_q, jnp.concatenate([phi_q, jnp.stack([y0_n, jnp.log(y0_n)])]), one1, idx
    )

    # 5. Free channels y[4] (lift) & y[13] (pin2 gland axial strain)
    z_free, idx = run_blk(jnp.concatenate([u_no_m, phi_m, m_bend]), None, None, idx)

    exp_outs = exp_b(
        jnp.stack(
            [
                z_cav[1],
                -c_10 * sp_w(w_erode[0]) * y2 + z_cav[2],
                z_free[0],
                z_mom[0],
                z_mom[4],
            ]
        )
    )
    lin_outs = pos_lin(
        jnp.stack([z_mom[2], z_mom[3], z_p12[0], z_free[1], z_mom[5], z_q15[0]]) + c_two
    )

    y3 = c_e5 + (dp_avail / y0) * exp_outs[0]
    y11 = c_e5 + s_sc[11] * p_rel[5] * exp_outs[1]
    y4 = c_e5 + s_sc[4] * exp_outs[2]
    y5 = c_e5 + s_sc[5] * exp_outs[3]
    y6 = c_e5 + c_1m2e5 * jax.nn.sigmoid(z_mom[1] + c_two)
    y7 = q_safe * y0 / c_60
    y8 = c_e4 + s_sc[8] * lin_outs[0]
    y9 = c_e4 + s_sc[9] * lin_outs[1]
    y10 = c_e5 + s_sc[10] * exp_outs[4]
    y12 = c_e4 + s_sc[12] * lin_outs[2]
    y13 = c_e4 + s_sc[13] * lin_outs[3]
    y14 = c_e4 + s_sc[14] * lin_outs[4]
    y15 = c_e4 + s_sc[15] * lin_outs[5]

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
