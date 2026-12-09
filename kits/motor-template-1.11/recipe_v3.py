"""Motor 1.11 Minimal Public Starter Kit (Carbon-JAX v3 ComponentSpec: (20, 0) -> (248, 11)).

Minimal 1D magnetic gap + saturating q-axis torque + linear thermal resistance + compact 1-layer residual
(stripped of Carter slotting factor, 4-vertex shoelace polygon, 2D Brauer saturation, and Becker-Kaye formulas).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import jax
import jax.numpy as jnp

CONFIG: dict[str, Any] = {
    "steps": 180,
    "learning_rate": 0.002,
    "polish_lbfgs_steps": 15,
    "train_fraction": 0.85,
    "optimizer": "adamw",
    "weight_decay": 3e-4,
    "batch_size": 64,
}

_TRUST_INIT_BIAS = (-0.1, -0.5, 0.9, 0.9, -2.5, 3.2, 3.4, 3.4, -2.0, 3.4, 3.4)


def init(key: jax.Array, _kit: Mapping[str, jax.Array]) -> dict[str, dict[str, jax.Array]]:
    """Initialize minimal 1D EM-thermal baseline and disjoint trust head in float64."""
    ks = jax.random.split(key, 4)
    physics = {
        "log_tq_gain": jnp.array(0.0, dtype=jnp.float64),
        "log_isat": jnp.array(0.0, dtype=jnp.float64),
        "fw_logit": jnp.array(0.0, dtype=jnp.float64),
        "flux_gain": jnp.array(0.0, dtype=jnp.float64),
        "flux_phase": jnp.array(0.0, dtype=jnp.float64),
        "scalar_biases": jnp.zeros((9,), dtype=jnp.float64),
        "log_th_gains": jnp.zeros((2,), dtype=jnp.float64),
        "res_w1": 0.04 * jax.random.normal(ks[0], (16, 12), jnp.float64),
        "res_b1": jnp.zeros((12,), jnp.float64),
        "res_w2": 0.02 * jax.random.normal(ks[1], (12, 8), jnp.float64),
        "rip_w": 0.02 * jax.random.normal(ks[2], (6, 4), jnp.float64),
    }
    trust = {
        "trust_w": 0.03 * jax.random.normal(ks[3], (8, 11), jnp.float64),
        "trust_b": jnp.full((11,), -3.0, dtype=jnp.float64),
    }
    return {"physics": physics, "trust": trust}


def forward(
    params: Mapping[str, Any],
    x_cont: jax.Array,
    _x_disc: jax.Array,
    kit: Mapping[str, jax.Array],
) -> tuple[jax.Array, jax.Array]:
    """Single-case unbatched forward: (20,), (0,) -> (y_phys_248, log_sigma_11) in float64."""
    p = params["physics"]
    tp = params["trust"]

    ang = kit["rotor_angles_rad"]
    dims = kit["machine_dims"]
    poles, slots, r_ro, tip_h, wedge_h, length_mm, turns = (dims[i] for i in range(7))
    pairs = 0.5 * poles
    tc = kit["thermal_consts"]
    t_ref_c, rho0_cu, alpha_cu, slot_fill, k_air, _nu_air, w_peak_lim, m_peak_lim, b5_knee = (tc[i] for i in range(9))

    h_m, embrace, gap, opening, tooth, r_sb, density, angle = (x_cont[i] for i in range(8))
    br_nom = x_cont[8]
    mur = x_cont[9]
    scales = x_cont[10:18]
    rpm = x_cont[18]
    t_cool = x_cont[19]

    br = br_nom * jnp.mean(scales)
    scale_dev = jnp.sqrt(jnp.mean((scales - jnp.mean(scales)) ** 2) + 1e-12)

    gap_s = 0.05 * jax.nn.softplus(20.0 * (gap - 0.05)) + 0.05
    h_m_s = 0.1 * jax.nn.softplus(10.0 * (h_m - 0.1)) + 0.1
    tooth_s = 0.1 * jax.nn.softplus(10.0 * (tooth - 0.2)) + 0.2
    b_g = (br * h_m_s / (h_m_s + mur * gap_s)) * (1.0 - 0.008 * opening)
    b_1 = (4.0 / math.pi) * b_g * jnp.sin(0.5 * math.pi * embrace)
    diam_m = 2.0 * (r_ro + 0.5 * gap_s) * 1e-3
    psi = (slots / 6.0 * turns) * b_1 * diam_m * (length_mm * 1e-3) / pairs

    r_body = r_ro + gap_s + tip_h + wedge_h
    slot_w = jax.nn.softplus((r_body + r_sb) * math.sin(math.pi / 24.0) - tooth_s - 0.5) + 0.5
    coil_area = slot_w * (jax.nn.softplus(r_sb - r_body - 0.5) + 0.5)

    rad = angle * (math.pi / 180.0)
    j_q = density * jnp.cos(rad)
    j_d = -density * jnp.sin(rad)
    j_sq = j_q * j_q + j_d * j_d

    geom_in = jnp.concatenate([
        jnp.stack([
            (h_m - 2.75) / 1.25, (embrace - 0.75) / 0.2, (gap - 0.65) / 0.35, (opening - 3.5) / 2.5,
            (tooth - 3.75) / 1.25, (r_sb - 38.0) / 4.0, (br_nom - 1.225) / 0.175, (mur - 1.05) / 0.05,
        ]),
        (scales - 1.0) * 5.0,
    ])
    g_res = jnp.tanh(jax.nn.silu(geom_in @ p["res_w1"] + p["res_b1"]) @ p["res_w2"])

    tq_gain = jnp.exp(1.6 + p["log_tq_gain"] + 0.15 * g_res[0])
    i_sat_j = jax.nn.softplus(2.4 + p["log_isat"] + 0.20 * g_res[1]) + 2.0
    fw_coeff = 0.30 * jax.nn.sigmoid(-0.5 + p["fw_logit"] + 0.2 * g_res[2])
    q_sat = j_q / jnp.sqrt(1.0 + (j_q / i_sat_j) ** 2)
    sin_eff = -j_d / jnp.sqrt(j_sq + 1e-4)
    mean_tq = tq_gain * psi * (coil_area / 50.0) * q_sat * (1.0 - fw_coeff * jax.nn.sigmoid((sin_eff - 0.2) * 5.0))

    theta_e = pairs * ang
    theta_s = slots * ang
    rip_in = jnp.stack([j_q / 12.0, j_d / 12.0, b_1, opening / 5.0, scale_dev * 10.0, g_res[3]])
    rip_c = rip_in @ p["rip_w"]
    raw_b = jnp.stack([jnp.cos(6.0 * theta_e), jnp.sin(6.0 * theta_e), jnp.cos(theta_s), jnp.sin(theta_s)], axis=0)
    zm_b = raw_b - jnp.mean(raw_b, axis=1, keepdims=True)
    torque_60 = mean_tq + 0.25 * (rip_c @ zm_b)

    phi0 = theta_e + p["flux_phase"]
    amp = psi * (1.0 + 0.3 * jnp.tanh(p["flux_gain"] + 0.2 * g_res[4]))
    la = amp * jnp.cos(phi0)
    lb = amp * jnp.cos(phi0 - 2.0 * math.pi / 3.0)
    lc = amp * jnp.cos(phi0 + 2.0 * math.pi / 3.0)

    f_slot = slots * rpm / 60.0
    rho_cu_scale = (rho0_cu / 1.724e-8) * (1.0 + alpha_cu * (t_cool - t_ref_c))
    cu_drive = j_sq * (coil_area / 50.0) * rho_cu_scale / (slot_fill / 0.45)
    fe_drive = jnp.power(jax.nn.softplus(f_slot) / 1200.0 + 1e-6, 1.5) * (b_1 * b_1)
    k_gap_lin = k_air * (1.0 + 0.0002 * rpm) / (gap_s + 0.2)

    sb = p["scalar_biases"]
    mag_min_b = 0.60 * b_g + 0.1 * sb[0] + 0.08 * g_res[5] - 0.004 * jax.nn.softplus(-j_d)
    mag_b5 = mag_min_b + jax.nn.softplus(-1.2 + sb[1] + 0.15 * g_res[6])

    loss_w = jax.nn.softplus(10.0 + sb[2] + jnp.exp(sb[3]) * cu_drive) + jnp.exp(5.0 + sb[4]) * fe_drive
    tw = t_cool + jax.nn.softplus(8.0 + sb[5] + 10.0 * fe_drive) + (0.30 * jnp.exp(p["log_th_gains"][0]) * cu_drive) / (1.0 + 2.0 * k_gap_lin)
    tm = t_cool + jax.nn.softplus(8.0 + sb[6] + 15.0 * fe_drive / (1.0 + 2.0 * k_gap_lin)) + (0.25 * jnp.exp(p["log_th_gains"][1]) * cu_drive) / (1.0 + 2.0 * k_gap_lin)

    t_margin = 0.5 * ((w_peak_lim - t_cool) / (w_peak_lim - t_ref_c) + (m_peak_lim - t_cool) / (m_peak_lim - t_ref_c))
    b_margin = (b_g - b5_knee) / (b5_knee + 0.5)
    j_lim = jax.nn.softplus(-4.5 + sb[7] + 1.5 * g_res[7] + 1.8 * b_margin + 1.5 * t_margin)
    tw_pk = tw + jax.nn.softplus(5.0 + sb[8])
    tm_pk = tm + jax.nn.softplus(4.5 + sb[8])

    y_phys = jnp.concatenate([
        torque_60, la, lb, lc, jnp.stack([mag_min_b, mag_b5, loss_w, tw, tm, j_lim, tw_pk, tm_pk])
    ]).astype(jnp.float64)

    trust_in = jnp.stack([
        j_q / 12.0, j_d / 12.0, (rpm - 3250.0) / 2750.0, (t_cool - t_ref_c) / 30.0,
        b_1, gap_s, scale_dev * 10.0, opening / 5.0,
    ])
    trust_offset = jnp.array([v + 3.0 for v in _TRUST_INIT_BIAS], dtype=jnp.float64)
    ood_m = jax.nn.softplus((density - 14.5) * 2.0) * 0.15 + jax.nn.softplus((scale_dev - 0.03) * 40.0) * 0.25
    log_sigma = (10.0 * jnp.tanh((trust_in @ (0.35 * tp["trust_w"]) + tp["trust_b"] + trust_offset) / 10.0) + 0.35 * jnp.tanh(ood_m)).astype(jnp.float64)
    return y_phys, log_sigma
