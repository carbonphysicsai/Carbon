"""Starter surrogate for `high-speed-centrifugal-refrigerant-impeller@1.0` (Slot 1).

Smooth 1D textbook turbomachinery/cavitation/centrifugal backbone + damped MLP residual.
"""

from __future__ import annotations

import jax
import jax.numpy as jnp

CONFIG = {
    "steps": 900,
    "learning_rate": 0.0162,
    "min_lr_ratio": 0.03,
    "polish_lbfgs_steps": 16,
    "train_fraction": 0.8,
    "n_members": 3,
    "optimizer": "adamw",
    "weight_decay": 0.06,
}


def init(key: jax.Array, _kit: dict[str, jax.Array]) -> dict[str, list[jax.Array]]:
    ks = jax.random.split(key, 12)
    y_w = 16
    f_safe, h_w = 13, 8
    return {
        "physics": [
            0.05 * jax.random.normal(ks[0], (f_safe, y_w), dtype=jnp.float64),
            0.05 * jax.random.normal(ks[1], (f_safe, h_w), dtype=jnp.float64),
            0.05 * jax.random.normal(ks[2], (h_w,), dtype=jnp.float64),
            0.05 * jax.random.normal(ks[3], (h_w, y_w), dtype=jnp.float64),
            0.05 * jax.random.normal(ks[4], (y_w,), dtype=jnp.float64),
            0.05 * jax.random.normal(ks[5], (y_w + 8,), dtype=jnp.float64),
            0.05 * jax.random.normal(ks[6], (4,), dtype=jnp.float64),
            0.05 * jax.random.normal(ks[7], (5,), dtype=jnp.float64),
            0.05 * jax.random.normal(ks[8], (12,), dtype=jnp.float64),
            0.05 * jax.random.normal(ks[9], (6, 7), dtype=jnp.float64),
        ],
        "trust": [
            jnp.full((y_w,), -3.0, dtype=jnp.float64),
            jnp.zeros((h_w + 1, y_w), dtype=jnp.float64),
        ],
    }


def forward(
    params: dict[str, list[jax.Array]],
    x_cont: jax.Array,
    x_disc: jax.Array,
    kit: dict[str, jax.Array],
) -> tuple[jax.Array, jax.Array]:
    w_safe, w1, b1, w2, b_pod, mono_raw, w_npsha, w_void, coup_raw, w_unc = params[
        "physics"
    ]
    bt, wt = params["trust"]
    c = jnp.asarray(
        [
            0.5,
            1e-6,
            1.0,
            2.0,
            4.0,
            0.25,
            0.15,
            0.05,
            10.0,
            80.0,
            0.04,
            0.1,
            0.3,
            2.0,
            1.8,
            0.85,
            0.0154,
            0.243,
            0.45,
            0.553,
            0.388,
        ],
        dtype=jnp.float64,
    )
    coup_k = c[17] * coup_raw

    def sp(z: jax.Array) -> jax.Array:
        return c[0] * (z + jnp.sqrt(z * z + c[1]))

    sigm = jax.nn.sigmoid

    xn = (x_cont - kit["x_mid"]) / kit["x_span"]
    xp = sp(x_cont[:16] / kit["x_mid"][:16]) + c[1]
    lxp = jnp.log(xp)

    d = jnp.asarray(x_disc[0], dtype=jnp.float64)
    w0 = c[0] * (c[3] - d) * (c[2] - d)
    w1_d = d * (c[3] - d)
    w2_d = c[0] * d * (d - c[2])
    w_d = jnp.stack([w0, w1_d, w2_d])
    tbl = kit["impeller_alloy_fluid_table"]
    mat = w_d @ tbl
    mat_r = mat / tbl[0]
    ln_mat4 = jnp.log(mat_r[4:5])

    lxp_safe = jnp.concatenate([lxp[:5], lxp[8:9], lxp[11:13], lxp[14:16]])
    ln_phi_safe = lxp[8:9] - c[3] * lxp[0:1] - lxp[2:3]
    feat = jnp.concatenate([lxp_safe, xn[16:17], ln_phi_safe, ln_mat4])
    r2 = jnp.mean(lxp_safe * lxp_safe)
    env = jnp.exp(-c[3] * sp(r2 - c[15]))
    h = jnp.tanh(feat @ w1 + b1)
    ridge = b_pod + c[14] * jnp.tanh(
        (c[19] * (feat @ w_safe) + env * c[16] * (h @ w2)) / c[14]
    )
    mk = c[7] + sp(mono_raw)
    s_sc = kit["y_scale"]

    lx5, lx6, lx7, lx9, lx13 = lxp[5], lxp[6], lxp[7], lxp[9], lxp[13]
    f_suc = jnp.stack([lx5, lx6, lx7, lx13])
    npsha_suc = jnp.dot(f_suc, w_npsha)
    void_suc = jnp.dot(f_suc, w_void[:4])

    u_tip = xp[0] * xp[7]
    x0_2 = xp[0] * xp[0]
    x7_2 = xp[7] * xp[7]
    slip = c[2] - c[6] / (xp[4] + c[2])
    dp_1d = u_tip * u_tip * slip
    sig_cent = mat_r[1] * x7_2 * xp[0]

    z0 = ridge[0] + coup_k[0] * lx5 + mk[0] * lx7 - mk[1] * lx6
    dp = s_sc[0] * dp_1d * jnp.exp(c[4] * jnp.tanh(z0 / c[4]))

    z1 = (
        ridge[1]
        + coup_k[1] * lx5
        + c[6] * jnp.tanh(coup_k[2]) * jnp.tanh(lx7)
        - mk[2] * lx6
        - mk[3] * lx13
    )
    eta_pct = c[8] + c[9] * sigm(z1)

    z2 = (
        ridge[2]
        + npsha_suc
        + (mk[4] + mk[20] * mat_r[2]) * lx9
        + (mk[5] + mk[21] * mat_r[5]) * lxp[10]
    )
    npsha = c[0] + s_sc[2] * jnp.exp(c[4] * jnp.tanh(z2 / c[4]))
    z3 = ridge[3] + coup_k[3] * lx6 + mk[6] * lx7
    npsh_req = s_sc[3] * (u_tip * u_tip) * jnp.exp(c[4] * jnp.tanh(z3 / c[4]))
    npsh_m = npsha - npsh_req

    m_norm = npsh_m / s_sc[3]
    cav_r = jnp.log(npsha / npsh_req)
    z4 = (
        ridge[4]
        + void_suc
        - mk[7] * m_norm
        - mk[8] * cav_r
        - mk[22] * jnp.tanh(mk[23] * m_norm + w_void[4])
        - mk[9] * jnp.tanh(lx9)
        - mk[10] * jnp.tanh(lxp[10])
    )
    void_pk = c[10] * (c[0] + sigm(coup_k[4])) + (
        c[15] + c[7] * sigm(coup_k[5])
    ) * sigm(c[0] * z4)

    z5 = ridge[5] + coup_k[6] * lx6 + mk[11] * lx7 - mk[12] * lx5
    vm_mpa = s_sc[5] * sig_cent * jnp.exp(c[4] * jnp.tanh(z5 / c[4]))

    leak_1d = xp[13] * jnp.sqrt(xp[9] + c[0] * dp / s_sc[0]) / jnp.sqrt(xp[12] + c[0])
    z7 = (
        c[18] * ridge[7]
        + coup_k[7] * lx5
        + mk[13] * lx13
        + c[20] * jnp.tanh(w_unc[2, 0]) * lx7
    )
    lab_gs = s_sc[7] * leak_1d * jnp.exp(c[4] * jnp.tanh(z7 / c[4]))

    z9 = c[0] * ridge[9] + mk[14] * lx7
    pow_kw = (
        c[13]
        * xp[8]
        * kit["x_mid"][8]
        * dp
        / (mat_r[5] * eta_pct)
        * jnp.exp(c[4] * jnp.tanh(z9 / c[4]))
    )

    ps_kpa = xp[9] * kit["x_mid"][9]
    z13 = ridge[13] + mk[15] * lx7
    pin2 = sp(ps_kpa + (c[0] + mk[16]) * dp + s_sc[13] * jnp.tanh(z13 / c[4])) + c[2]

    unc = c[1] * (jnp.stack([lx5, lx6, lx7, lx9, lxp[10], lx13]) @ w_unc)
    tip_um = (
        s_sc[6]
        * (vm_mpa * x0_2 / (s_sc[5] * mat_r[0] * (c[5] + xp[5])))
        * jnp.exp(c[4] * jnp.tanh((ridge[6] + mk[17] * lx7 + unc[0]) / c[4]))
    )
    ax_n = (
        s_sc[8]
        * (dp * x0_2 / s_sc[0])
        * jnp.exp(
            c[4]
            * jnp.tanh(
                (ridge[8] + coup_k[10] * lx9 + coup_k[11] * lx13 + unc[1]) / c[4]
            )
        )
    )
    bpf_m = (
        s_sc[10]
        * (jnp.sqrt(mat_r[0] / mat_r[1]) * xp[5] / (x0_2 * xp[4] * xp[7]))
        * jnp.exp(c[4] * jnp.tanh((ridge[10] + unc[2]) / c[4]))
    )
    unbal_n = (
        s_sc[11]
        * (xp[8] * x7_2 * xp[0])
        * jnp.exp(c[4] * jnp.tanh((ridge[11] + mk[18] * lx7 + unc[3]) / c[4]))
    )
    pin1 = (
        sp(
            (c[2] + coup_k[8]) * ps_kpa
            + coup_k[9] * c[11] * dp
            + s_sc[12] * (ridge[12] + unc[4])
        )
        + c[2]
    )
    pin3 = (
        s_sc[14]
        * (x7_2 * xp[2])
        * jnp.exp(c[4] * jnp.tanh((ridge[14] + mk[19] * lx7 + unc[5]) / c[4]))
    )
    pin4 = sp(ps_kpa + c[0] * dp + s_sc[15] * (ridge[15] + unc[6])) + c[2]

    y = jnp.stack(
        [
            dp,
            eta_pct,
            npsha,
            npsh_m,
            void_pk,
            vm_mpa,
            tip_um,
            lab_gs,
            ax_n,
            pow_kw,
            bpf_m,
            unbal_n,
            pin1,
            pin2,
            pin3,
            pin4,
        ]
    )
    t_in = jnp.concatenate([h, r2[None]])
    ls = (
        jnp.log(s_sc * c[12] + c[1])
        + (bt + c[2] + c[3])
        + c[5] * jnp.tanh(t_in @ wt)
        + jnp.log(c[2] + c[0] * r2)
    )
    return y, ls
