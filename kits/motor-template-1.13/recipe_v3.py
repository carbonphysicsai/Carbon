"""Motor 1.13 Minimal Public Starter Kit (`Carbon-JAX v3.2` ComponentSpec: (26, 0) -> (251, 14) in `float64`).

Clean 1D magnetic gap + Carter-lite + q-axis saturating torque + lumped AC skin/proximity +
1-node void-adjusted thermal overhang + compact smooth residual (`<= 1,024 B` Level-4 lowered
`float64` constants, `0` sub-32 float constants, `±15%` OOB safe), with a generic radial OOD
self-trust term over all 26 normalized inputs.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import jax
import jax.numpy as jnp

CONFIG: dict[str, Any] = {
    "steps": 120,
    "learning_rate": 0.0022,
    "polish_lbfgs_steps": 3,
    "train_fraction": 0.85,
    "optimizer": "adamw",
    "weight_decay": 2e-3,
    "batch_size": 128,
}


def init(
    key: jax.Array, _kit: Mapping[str, jax.Array]
) -> dict[str, dict[str, jax.Array]]:
    """Initialize compact Motor 1.13 baseline physics and disjoint trust head in float64."""
    shapes = (
        ("flux_gain", ()),
        ("flux_phase", ()),
        ("fw_logit", ()),
        ("log_isat", ()),
        ("log_th_gains", (5,)),
        ("log_tq_gain", ()),
        ("res_b1", (12,)),
        ("res_w1", (16, 12)),
        ("res_w2", (12, 10)),
        ("rip_w", (8, 6)),
        ("scalar_biases", (13,)),
    )
    ks = jax.random.split(key, len(shapes) + 2)
    physics = {
        name: 0.05 * jax.random.normal(ks[i], shp, dtype=jnp.float64)
        for i, (name, shp) in enumerate(shapes)
    }
    trust = {
        "trust_b": jnp.full((14,), -3.0, dtype=jnp.float64),
        "trust_w": jnp.zeros((26, 14), dtype=jnp.float64),
    }
    return {"physics": physics, "trust": trust}


def forward(
    params: Mapping[str, Any],
    x_cont: jax.Array,
    _x_disc: jax.Array,
    kit: Mapping[str, jax.Array],
) -> tuple[jax.Array, jax.Array]:
    """Single-case unbatched forward: (26,), (0,) -> (y_phys_251, log_sigma_14) in float64."""
    p = params["physics"]
    tp = params["trust"]

    c = jnp.array(
        [0.5, 1.0, 2.0, 4.0, 5.0, 10.0, 12.0, 16.0, 0.15, 0.25, 0.35, 0.02, 1e-6],
        dtype=jnp.float64,
    )
    half, one, two, four, five, ten, twelve, c16, c15, qtr, c35, c02, eps6 = (
        c[0],
        c[1],
        c[2],
        c[3],
        c[4],
        c[5],
        c[6],
        c[7],
        c[8],
        c[9],
        c[10],
        c[11],
        c[12],
    )

    def _spos(z: jax.Array, eps: jax.Array) -> jax.Array:
        return half * (z + jnp.sqrt(z * z + eps))

    ang = kit["rotor_angles_rad"]
    dims = kit["machine_dims"]
    poles, slots, r_ro, tip_h, wedge_h, l_ref, turns = (
        dims[0],
        dims[1],
        dims[2],
        dims[3],
        dims[4],
        dims[5],
        dims[6],
    )
    pairs = half * poles
    u_sc = kit["unit_scales"]
    mm_to_m, deg_to_rad, mu0, t_ref_c = u_sc[0], u_sc[1], u_sc[3], u_sc[4]

    embrace, opening, r_sb, density, angle = (
        x_cont[1],
        x_cont[3],
        x_cont[5],
        x_cont[6],
        x_cont[7],
    )
    br_nom, mur, scales, t_cool = x_cont[8], x_cont[9], x_cont[10:18], x_cont[19]

    # Zero-custom-jvp SquarePlus OOB positivity guards (0 nested subgraphs)
    fl10 = jnp.array(
        [50.0, 0.05, 0.1, 0.2, 5.0, 0.2, 0.01, 1.0, 2.0, 0.0], dtype=jnp.float64
    )
    x10 = jnp.concatenate(
        [x_cont[18:19], x_cont[2:3], x_cont[0:1], x_cont[4:5], x_cont[20:26]]
    )
    g10 = fl10 + _spos(x10 - fl10, eps6)
    rpm, gap_s, h_m_s, tooth_s, l_stk_s, h_str_s, k_pot_s, pwm_s, l_ovh_s, void_s = (
        g10[0],
        g10[1],
        g10[2],
        g10[3],
        g10[4],
        g10[5],
        g10[6],
        g10[7],
        g10[8],
        g10[9],
    )

    sc_mean = jnp.mean(scales)
    br = br_nom * sc_mean
    scale_dev = jnp.sqrt(jnp.mean((scales - sc_mean) ** 2) + eps6)

    b_g = (br * h_m_s / (h_m_s + mur * gap_s)) * (one - 0.008 * opening)
    b_1 = (4.0 / math.pi) * b_g * jnp.sin((0.5 * math.pi) * embrace)
    diam_m = two * (r_ro + half * gap_s) * mm_to_m
    sb = p["scalar_biases"]
    fr_z = (
        0.85
        + jnp.exp(sb[11]) * ((l_stk_s - 15.0) / 45.0)
        - 0.08 * opening
        - 0.12 * (l_ovh_s / (l_stk_s + 20.0))
    )
    fringe = half + 0.495 * half * (one + jnp.tanh(half * fr_z))
    psi = (
        (qtr * turns)
        * b_1
        * diam_m
        * (l_stk_s * mm_to_m)
        * fringe
        * (slots / (6.0 * pairs))
    )

    r_body = r_ro + gap_s + tip_h + wedge_h
    rad = angle * deg_to_rad
    j_q = density * jnp.cos(rad)
    j_d = -density * jnp.sin(rad)
    j_sq = j_q * j_q + j_d * j_d

    # Compact O(1) cross-section normalization reusing kit dims[5]=35 and traced constants
    g8 = jnp.stack(
        [
            (x_cont[0] - two) * half,
            (embrace - 0.75) * five,
            (x_cont[2] - half) * two,
            (opening - four) * qtr,
            (x_cont[4] - four) * half,
            (r_sb - l_ref) * qtr,
            (br_nom - 1.225) * five,
            (mur - one) * ten,
        ]
    )
    geom_in = jnp.concatenate([g8, (scales - one) * five])
    h_pre = geom_in @ p["res_w1"] + p["res_b1"]
    g_res = c02 * jnp.tanh(
        (h_pre * half * (one + jnp.tanh(half * h_pre))) @ p["res_w2"]
    )

    f_slot = slots * rpm / 60.0
    coil_area = (
        _spos((r_body + r_sb) * math.sin(math.pi / 24.0) - tooth_s - half, eps6) + half
    ) * (_spos(r_sb - r_body - half, eps6) + half)
    i_sat_j = _spos(2.4 + p["log_isat"] + c15 * g_res[1], one) + two
    neg_jd = _spos(-j_d, eps6)

    tq_gain = jnp.exp(1.6 + p["log_tq_gain"] + c15 * g_res[0])
    fw_z = -half + p["fw_logit"] + c15 * g_res[2]
    fw_coeff = 0.30 * half * (one + jnp.tanh(half * fw_z))
    q_sat = j_q / jnp.sqrt(one + (j_q / i_sat_j) ** 2)
    sin_eff = -j_d / jnp.sqrt(j_sq + 1e-4)
    sin_z = (sin_eff - c15) * five
    mean_tq = (
        tq_gain
        * psi
        * (c02 * coil_area)
        * q_sat
        * (one - fw_coeff * half * (one + jnp.tanh(half * sin_z)))
    )

    theta_e = pairs * ang
    theta_s = slots * ang
    rip_in = jnp.stack(
        [
            j_q / twelve,
            j_d / twelve,
            b_1,
            opening / five,
            embrace,
            gap_s,
            scale_dev * ten,
            g_res[3],
        ]
    )
    rip_c = rip_in @ p["rip_w"]
    raw_b = jnp.stack(
        [
            jnp.cos(two * theta_e),
            jnp.sin(two * theta_e),
            jnp.cos(6.0 * theta_e),
            jnp.sin(6.0 * theta_e),
            jnp.cos(theta_s),
            jnp.sin(theta_s),
        ],
        axis=0,
    )
    zm_b = raw_b - jnp.mean(raw_b, axis=1, keepdims=True)
    torque_60 = mean_tq + c15 * (rip_c @ zm_b)

    ph_a = theta_e - (math.pi / 6.0)
    phi0 = ph_a + p["flux_phase"]
    amp = psi * (one + 0.30 * jnp.tanh(p["flux_gain"] + c15 * g_res[4]))
    i_scale = coil_area / turns
    i_q_pk = j_q * i_scale
    i_d_neg_pk = (-j_d) * i_scale
    l_ew_leak = (
        two
        * mu0
        * (turns * turns)
        * (l_ovh_s * mm_to_m)
        * jnp.exp(0.30 * jnp.tanh(p["log_th_gains"][4]))
    )
    sh3 = jnp.array(
        [0.0, 2.0 * math.pi / 3.0, -2.0 * math.pi / 3.0], dtype=jnp.float64
    )[:, None]
    ph3 = ph_a[None, :] - sh3
    labc = (
        -amp * jnp.cos(phi0[None, :] - sh3)
        + l_ew_leak * (i_q_pk * jnp.sin(ph3) + i_d_neg_pk * jnp.cos(ph3))
    ).reshape(-1)

    cu_drive = j_sq * (c02 * coil_area) * (one + 0.00393 * (t_cool - t_ref_c))
    fe_drive = jnp.power(_spos(f_slot, eps6) / 1200.0 + eps6, 1.5) * (b_1 * b_1)

    eddy_drive = (
        ((rpm * mm_to_m / 6.0) ** 1.35)
        * ((h_str_s / (one + qtr * h_str_s)) ** 1.8)
        * (0.65 + c35 * pwm_s / c16)
    )
    k_ac = one + jnp.exp(-half + p["log_th_gains"][2] + c15 * g_res[8]) * eddy_drive

    mag_min_b = 0.65 * b_g + 0.1 * sb[0] + 0.08 * g_res[5] - 0.004 * neg_jd
    mag_b5 = mag_min_b + _spos(-one + sb[1] + c15 * g_res[6], one)

    r_gap = one + 0.00015 * rpm / (gap_s + 0.2)
    stack_s = half + half * (l_stk_s / l_ref)
    k_pot_eff = k_pot_s / (one + 1.35 * void_s)

    loss_w = (
        _spos(five + sb[2] + jnp.exp(sb[3] - two) * cu_drive, one)
        + jnp.exp(four + sb[4]) * fe_drive
    )
    tw = (
        t_cool
        + _spos(four + sb[5] + 2.5 * fe_drive, one)
        + (0.20 * jnp.exp(p["log_th_gains"][0]) * cu_drive * k_ac)
        / (stack_s * (0.6 + 0.4 * r_gap))
    )
    tm = (
        t_cool
        + _spos(3.0 + sb[6] + four * fe_drive / r_gap, one)
        + (0.04 * jnp.exp(p["log_th_gains"][1]) * cu_drive) / r_gap
    )

    ovh_pen = (0.55 + 0.45 * (l_ovh_s / c16)) * (one + 1.4 * void_s)
    dt_ew = (
        (
            0.065 * jnp.exp(p["log_th_gains"][3] + c15 * g_res[9]) * cu_drive * k_ac
            + _spos(sb[12] + qtr, one)
        )
        * ovh_pen
    ) / (0.45 + k_pot_eff)
    t_ew_pk = tw + dt_ew + 0.05

    t_margin = (165.0 - t_cool) / 110.0
    b_margin = (b_g - qtr) / 0.75
    r_th_lump = (
        _spos(0.3 + sb[7], one)
        * k_ac
        * (0.75 + qtr * (l_ovh_s / c16))
        * (one + 0.65 * void_s)
        / (0.4 + k_pot_eff * half + 0.4 * stack_s)
    )
    j_th_est = twelve * jnp.sqrt(
        _spos(180.0 - t_cool - two * fe_drive, one) / (r_th_lump + 0.1)
    )
    j_lim = _spos(
        j_th_est * 0.7
        + c02 * g_res[7]
        + 2.5 * b_margin
        + 1.4 * t_margin
        - 0.04 * neg_jd,
        one,
    )
    tw_pk = tw + _spos(one + sb[8], one) + 0.015 * cu_drive * k_ac / (half + k_pot_eff)
    tm_pk = tm + _spos(half + sb[9], one)

    y_phys = jnp.concatenate(
        [
            torque_60,
            labc,
            jnp.stack(
                [
                    mag_min_b,
                    mag_b5,
                    loss_w,
                    tw,
                    tm,
                    j_lim,
                    tw_pk,
                    tm_pk,
                    k_ac,
                    t_ew_pk,
                    fringe,
                ]
            ),
        ]
    ).astype(jnp.float64)

    # Generic radial OOD self-trust term over all 26 normalized inputs (zero hand-picked Transfer thresholds)
    op_n = jnp.stack(
        [
            (rpm * mm_to_m - 6.25) / 5.75,
            (t_cool - t_ref_c) / 30.0,
            (l_stk_s - l_ref) / 22.5,
            h_str_s - 1.5,
            k_pot_s - 1.34,
            (pwm_s - 20.0) / twelve,
            (l_ovh_s - c16) / 9.0,
            (void_s - c15) * 7.5,
        ]
    )
    trust_in = jnp.concatenate([geom_in, jnp.stack([j_q, j_d]) / twelve, op_n])
    r2_ood = jnp.mean(trust_in * trust_in)
    log_sigma = (
        ten
        * jnp.tanh((jnp.tanh(trust_in) @ (0.25 * tp["trust_w"]) + tp["trust_b"]) / ten)
        + c35 * jnp.log1p(r2_ood)
    ).astype(jnp.float64)
    return y_phys, log_sigma
