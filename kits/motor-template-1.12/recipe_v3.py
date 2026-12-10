"""Motor 1.12 Minimal Public Starter Kit (Carbon-JAX v3 ComponentSpec: (24, 0) -> (251, 14)).

Clean 1D magnetic gap + Carter-lite + q-axis saturating torque + lumped AC skin/proximity +
1-node thermal overhang + compact smooth MLP residual (`0` leaked truth constants, `<= 1200` nodes).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import jax
import jax.numpy as jnp

CONFIG: dict[str, Any] = {
    "steps": 400,
    "learning_rate": 0.003,
    "polish_lbfgs_steps": 45,
    "train_fraction": 0.85,
    "optimizer": "adamw",
    "weight_decay": 2e-3,
    "batch_size": 256,
    "n_members": 3,
}

_TRUST_INIT_BIAS = (
    -0.1,
    -0.5,
    0.9,
    0.9,
    -2.5,
    3.2,
    3.4,
    3.4,
    -2.0,
    3.4,
    3.4,
    -1.0,
    3.4,
    -3.5,
)


def init(
    key: jax.Array, _kit: Mapping[str, jax.Array]
) -> dict[str, dict[str, jax.Array]]:
    """Initialize compact Motor 1.12 baseline physics and disjoint trust head in float64."""
    ks = jax.random.split(key, 4)
    physics = {
        "log_tq_gain": jnp.array(0.0, dtype=jnp.float64),
        "log_isat": jnp.array(0.0, dtype=jnp.float64),
        "fw_logit": jnp.array(0.0, dtype=jnp.float64),
        "flux_gain": jnp.array(0.0, dtype=jnp.float64),
        "flux_phase": jnp.array(0.0, dtype=jnp.float64),
        "scalar_biases": jnp.zeros((13,), dtype=jnp.float64),
        "log_th_gains": jnp.zeros((4,), dtype=jnp.float64),
        "res_w1": 0.015 * jax.random.normal(ks[0], (20, 14), jnp.float64),
        "res_b1": jnp.zeros((14,), jnp.float64),
        "res_w2": 0.01 * jax.random.normal(ks[1], (14, 10), jnp.float64),
        "rip_w": 0.01 * jax.random.normal(ks[2], (8, 6), jnp.float64),
    }
    trust = {
        "trust_w": 0.015 * jax.random.normal(ks[3], (10, 14), jnp.float64),
        "trust_b": jnp.full((14,), -3.0, dtype=jnp.float64),
    }
    return {"physics": physics, "trust": trust}


def forward(
    params: Mapping[str, Any],
    x_cont: jax.Array,
    _x_disc: jax.Array,
    kit: Mapping[str, jax.Array],
) -> tuple[jax.Array, jax.Array]:
    """Single-case unbatched forward: (24,), (0,) -> (y_phys_251, log_sigma_14) in float64."""
    p = params["physics"]
    tp = params["trust"]

    ang = kit["rotor_angles_rad"]
    dims = kit["machine_dims"]
    poles, slots, r_ro, tip_h, wedge_h, _len_ref, turns = (dims[i] for i in range(7))
    pairs = 0.5 * poles
    u_sc = kit["unit_scales"]
    mm_to_m, deg_to_rad, _rpm_to_rads, _mu0, t_ref_c = (u_sc[i] for i in range(5))

    h_m, embrace, gap, opening, tooth, r_sb, density, angle = (
        x_cont[i] for i in range(8)
    )
    br_nom, mur = x_cont[8], x_cont[9]
    scales = x_cont[10:18]
    rpm, t_cool, l_stk, h_str, k_pot, pwm_khz = (x_cont[i] for i in range(18, 24))

    br = br_nom * jnp.mean(scales)
    scale_dev = jnp.sqrt(jnp.mean((scales - jnp.mean(scales)) ** 2) + 1e-12)

    gap_s = 0.05 * jax.nn.softplus(20.0 * (gap - 0.05)) + 0.05
    h_m_s = 0.1 * jax.nn.softplus(10.0 * (h_m - 0.1)) + 0.1
    tooth_s = 0.1 * jax.nn.softplus(10.0 * (tooth - 0.2)) + 0.2
    l_stk_s = 1.0 * jax.nn.softplus(l_stk - 5.0) + 5.0
    h_str_s = 0.1 * jax.nn.softplus(10.0 * (h_str - 0.2)) + 0.2
    k_pot_s = 0.02 * jax.nn.softplus(50.0 * (k_pot - 0.02)) + 0.02

    b_g = (br * h_m_s / (h_m_s + mur * gap_s)) * (1.0 - 0.008 * opening)
    b_1 = (4.0 / math.pi) * b_g * jnp.sin(0.5 * math.pi * embrace)
    diam_m = 2.0 * (r_ro + 0.5 * gap_s) * mm_to_m
    fringe = 0.5 + 0.495 * jax.nn.sigmoid(
        0.8
        + jnp.exp(p["scalar_biases"][11]) * ((l_stk_s - 15.0) / 45.0)
        - 0.08 * opening
    )
    psi = (slots / 6.0 * turns) * b_1 * diam_m * (l_stk_s * mm_to_m) * fringe / pairs

    r_body = r_ro + gap_s + tip_h + wedge_h
    slot_w = (
        jax.nn.softplus((r_body + r_sb) * math.sin(math.pi / 24.0) - tooth_s - 0.5)
        + 0.5
    )
    coil_area = slot_w * (jax.nn.softplus(r_sb - r_body - 0.5) + 0.5)

    # Cartesian (J_q, J_d) ensures bit-exact J=0 invariance wrt current_angle_deg
    rad = angle * deg_to_rad
    j_q = density * jnp.cos(rad)
    j_d = -density * jnp.sin(rad)
    j_sq = j_q * j_q + j_d * j_d

    geom_in = jnp.concatenate(
        [
            jnp.stack(
                [
                    (h_m - 2.75) / 1.25,
                    (embrace - 0.75) / 0.2,
                    (gap - 0.65) / 0.35,
                    (opening - 3.5) / 2.5,
                    (tooth - 3.75) / 1.25,
                    (r_sb - 38.0) / 4.0,
                    (br_nom - 1.225) / 0.175,
                    (mur - 1.05) / 0.05,
                    (l_stk - 37.5) / 22.5,
                    (h_str - 1.5) / 0.9,
                    (k_pot - 1.34) / 1.26,
                    (pwm_khz - 20.0) / 12.0,
                ]
            ),
            (scales - 1.0) * 5.0,
        ]
    )
    g_res = jnp.tanh(jax.nn.silu(geom_in @ p["res_w1"] + p["res_b1"]) @ p["res_w2"])

    tq_gain = jnp.exp(1.6 + p["log_tq_gain"] + 0.15 * g_res[0])
    i_sat_j = jax.nn.softplus(2.4 + p["log_isat"] + 0.20 * g_res[1]) + 2.0
    fw_coeff = 0.30 * jax.nn.sigmoid(-0.5 + p["fw_logit"] + 0.2 * g_res[2])
    q_sat = j_q / jnp.sqrt(1.0 + (j_q / i_sat_j) ** 2)
    sin_eff = -j_d / jnp.sqrt(j_sq + 1e-4)
    mean_tq = (
        tq_gain
        * psi
        * (coil_area / 50.0)
        * q_sat
        * (1.0 - fw_coeff * jax.nn.sigmoid((sin_eff - 0.2) * 5.0))
    )

    theta_e = pairs * ang
    theta_s = slots * ang
    rip_in = jnp.stack(
        [
            j_q / 12.0,
            j_d / 12.0,
            b_1,
            opening / 5.0,
            embrace,
            gap_s,
            scale_dev * 10.0,
            g_res[3],
        ]
    )
    rip_c = rip_in @ p["rip_w"]
    raw_b = jnp.stack(
        [
            jnp.cos(2.0 * theta_e),
            jnp.sin(2.0 * theta_e),
            jnp.cos(6.0 * theta_e),
            jnp.sin(6.0 * theta_e),
            jnp.cos(theta_s),
            jnp.sin(theta_s),
        ],
        axis=0,
    )
    zm_b = raw_b - jnp.mean(raw_b, axis=1, keepdims=True)
    torque_60 = mean_tq + 0.35 * (rip_c @ zm_b)

    phi0 = theta_e - math.pi / 6.0 + p["flux_phase"]
    amp = psi * (1.0 + 0.3 * jnp.tanh(p["flux_gain"] + 0.2 * g_res[4]))
    la = -amp * jnp.cos(phi0)
    lb = -amp * jnp.cos(phi0 - 2.0 * math.pi / 3.0)
    lc = -amp * jnp.cos(phi0 + 2.0 * math.pi / 3.0)

    f_slot = slots * rpm / 60.0
    cu_drive = j_sq * (coil_area / 50.0) * (1.0 + 0.00393 * (t_cool - t_ref_c))
    fe_drive = jnp.power(jax.nn.softplus(f_slot) / 1200.0 + 1e-6, 1.5) * (b_1 * b_1)

    # Lumped AC slot eddy ratio (>= 1.0, strictly increasing in rpm and strand_height_mm)
    eddy_drive = (
        ((rpm / 6000.0) ** 1.35)
        * ((h_str_s / (1.0 + 0.25 * h_str_s)) ** 1.8)
        * (0.65 + 0.35 * pwm_khz / 16.0)
    )
    k_ac = 1.0 + jnp.exp(-0.5 + p["log_th_gains"][2] + 0.15 * g_res[8]) * eddy_drive

    sb = p["scalar_biases"]
    mag_min_b = (
        0.65 * b_g + 0.1 * sb[0] + 0.08 * g_res[5] - 0.004 * jax.nn.softplus(-j_d)
    )
    mag_b5 = mag_min_b + jax.nn.softplus(-1.2 + sb[1] + 0.15 * g_res[6])

    loss_w = (
        jax.nn.softplus(5.0 + sb[2] + jnp.exp(sb[3] - 2.0) * cu_drive)
        + jnp.exp(4.2 + sb[4]) * fe_drive
    )
    r_gap = 1.0 + 0.00015 * rpm / (gap_s + 0.2)
    stack_s = 0.5 + 0.5 * (l_stk_s / 35.0)
    tw = (
        t_cool
        + jax.nn.softplus(4.0 + sb[5] + 2.5 * fe_drive)
        + (0.20 * jnp.exp(p["log_th_gains"][0]) * cu_drive * k_ac)
        / (stack_s * (0.6 + 0.4 * r_gap))
    )
    tm = (
        t_cool
        + jax.nn.softplus(3.0 + sb[6] + 4.0 * fe_drive / r_gap)
        + (0.04 * jnp.exp(p["log_th_gains"][1]) * cu_drive) / r_gap
    )

    # Lumped end-winding hotspot (>= tw, strictly decreasing in potting_k_w_mk)
    dt_ew = (
        0.06 * jnp.exp(p["log_th_gains"][3] + 0.2 * g_res[9]) * cu_drive * k_ac
        + jax.nn.softplus(sb[12] + 0.2)
    ) / (0.60 + k_pot_s)
    t_ew_pk = tw + dt_ew + 0.05

    t_margin = 0.5 * ((180.0 - t_cool) / 125.0 + (150.0 - t_cool) / 95.0)
    b_margin = (b_g - 0.25) / 0.75
    r_th_lump = (
        jax.nn.softplus(0.3 + sb[7]) * k_ac / (0.4 + k_pot_s * 0.5 + 0.4 * stack_s)
    )
    j_th_est = 12.0 * jnp.sqrt(
        jax.nn.softplus(180.0 - t_cool - 2.0 * fe_drive) / (r_th_lump + 0.1)
    )
    j_lim = jax.nn.softplus(
        j_th_est * 0.7
        + 1.5 * g_res[7]
        + 2.5 * b_margin
        + 1.5 * t_margin
        - 0.04 * jax.nn.softplus(-j_d)
    )
    tw_pk = (
        tw + jax.nn.softplus(1.0 + sb[8]) + 0.015 * cu_drive * k_ac / (0.6 + k_pot_s)
    )
    tm_pk = tm + jax.nn.softplus(0.5 + sb[9])

    y_phys = jnp.concatenate(
        [
            torque_60,
            la,
            lb,
            lc,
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

    trust_in = jnp.stack(
        [
            j_q / 12.0,
            j_d / 12.0,
            (rpm - 5000.0) / 4000.0,
            (t_cool - t_ref_c) / 30.0,
            b_1,
            gap_s,
            scale_dev * 10.0,
            h_str / 1.5,
            k_pot / 1.5,
            (l_stk - 35.0) / 20.0,
        ]
    )
    trust_offset = jnp.array([v + 3.0 for v in _TRUST_INIT_BIAS], dtype=jnp.float64)
    ood_m = (
        jax.nn.softplus((density - 14.5) * 2.0) * 0.15
        + jax.nn.softplus((scale_dev - 0.03) * 40.0) * 0.25
    )
    log_sigma = (
        10.0
        * jnp.tanh(
            (trust_in @ (0.35 * tp["trust_w"]) + tp["trust_b"] + trust_offset) / 10.0
        )
        + 0.35 * jnp.tanh(ood_m)
    ).astype(jnp.float64)
    return y_phys, log_sigma
