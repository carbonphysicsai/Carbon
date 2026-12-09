"""Minimal public starter kit for coupled-actuator-nextstate-twin 1.0 (Carbon-JAX v3).

Baseline architecture:
- 4-state lumped physical core (rotor speed, winding/magnet temperature rises, quasi-static beam deflection) + 4-D smooth residual
- Nominal symmetric-rotor airgap permeance & uniform beam compliance (no Carter factor, no Becker-Kaye Taylor-vortex correlation, no modal oscillator)
- Strictly disjoint linear self-trust head (params["trust"])
"""
from __future__ import annotations

import math

import jax
import jax.numpy as jnp

CONFIG = {
    "steps": 64,
    "learning_rate": 0.00005,
    "polish_lbfgs_steps": 0,
    "train_fraction": 0.85,
    "optimizer": "adamw",
    "weight_decay": 1e-2,
    "batch_size": 64,
}

_TRUST_INIT_BIAS = (1.1, 6.1, 3.1, 3.1, -0.9, -2.2, 1.7, -8.8)


def init(key: jax.Array, _kit: dict[str, jax.Array]) -> dict[str, dict[str, jax.Array]]:
    k1, k2, k3 = jax.random.split(key, 3)
    return {
        "physics": {
            "log_tq_gain": jnp.array(0.0, dtype=jnp.float64),
            "log_isat": jnp.array(0.0, dtype=jnp.float64),
            "log_j_eff": jnp.array(0.0, dtype=jnp.float64),
            "log_b_visc": jnp.array(0.0, dtype=jnp.float64),
            "log_th_rates": jnp.zeros((4,), dtype=jnp.float64),
            "log_cu_scale": jnp.array(0.0, dtype=jnp.float64),
            "log_eddy_scale": jnp.array(0.0, dtype=jnp.float64),
            "log_disp_scale": jnp.array(0.0, dtype=jnp.float64),
            "log_vm_scale": jnp.array(0.0, dtype=jnp.float64),
            "log_g1_scale": jnp.array(0.0, dtype=jnp.float64),
            "res_decay": jnp.zeros((4,), dtype=jnp.float64),
            "res_w1": 0.015 * jax.random.normal(k1, (18, 4), dtype=jnp.float64),
            "res_b1": jnp.zeros((4,), dtype=jnp.float64),
            "res_w2": 0.01 * jax.random.normal(k2, (4, 4), dtype=jnp.float64),
        },
        "trust": {
            "trust_w": 0.02 * jax.random.normal(k3, (5, 8), dtype=jnp.float64),
            "trust_b": jnp.full((8,), -3.0, dtype=jnp.float64),
        },
    }


def _spos(x: jax.Array, floor: float, eps: float = 1e-4) -> jax.Array:
    d = x - floor
    return floor + 0.5 * (d + jnp.sqrt(d * d + eps))


def init_state(
    _params: dict[str, dict[str, jax.Array]],
    theta: jax.Array,
    obs_0: jax.Array,
    kit: dict[str, jax.Array],
) -> jax.Array:
    t_ref = kit["thermal_tcr_consts"][0]
    omega_r0 = obs_0[0] * (2.0 * math.pi / 60.0)
    t_h0 = obs_0[2]
    t_w0 = (obs_0[1] - 0.32 * t_h0) / 0.68
    dtw0 = 0.1 * jax.nn.softplus(10.0 * (t_w0 - t_ref))
    dtm0 = 0.1 * jax.nn.softplus(10.0 * (0.5 * (t_w0 + t_h0) - t_ref))
    q0 = jnp.sqrt((8.0 * obs_0[3] + 4.0 * obs_0[4]) ** 2 + 1e-12)
    h0 = jnp.stack(
        [
            0.01 * (theta[5] - 1.2) + 0.02 * (obs_0[0] / 3000.0),
            5.0 * obs_0[3],
            5.0 * obs_0[4],
            0.01 * (t_h0 - t_ref),
        ]
    )
    return jnp.concatenate([jnp.stack([omega_r0, dtw0, dtm0, q0]), h0]).astype(jnp.float64)


def step(
    params: dict[str, dict[str, jax.Array]],
    z_t: jax.Array,
    u_t: jax.Array,
    theta: jax.Array,
    kit: dict[str, jax.Array],
) -> tuple[jax.Array, jax.Array, jax.Array]:
    p = params["physics"]
    tp = params["trust"]
    dt = 0.05

    h_m = _spos(theta[0], 0.5)
    embrace = _spos(theta[1], 0.2)
    gap = _spos(theta[2], 0.1)
    tooth = _spos(theta[3], 0.5)
    slot_bot = _spos(theta[4], 28.0)
    br, min_pole = theta[5], theta[6]

    L = _spos(theta[7], 50.0)
    W = _spos(theta[8], 20.0)
    t = _spos(theta[9], 0.5)
    hr = _spos(theta[10], 1.0)
    tr = _spos(theta[11], 0.5)
    l_rel = _spos(theta[12], 0.0)
    rf = _spos(theta[13], 0.1)
    w_alloy = jax.nn.softmax(-6.0 * (theta[14] - jnp.array([0.0, 1.0, 2.0], dtype=jnp.float64)) ** 2)
    alloy = w_alloy @ kit["alloy_table"]
    e_mpa, k_th = alloy[0], alloy[3]
    rc = _spos(theta[15], 1.0)

    md = kit["motor_dims"]
    poles, slots, r_ro, tip_h, wedge_h, stk_len, turns = (md[i] for i in range(7))
    pairs = 0.5 * poles
    t_ref, alpha_cu, br_derate = (kit["thermal_tcr_consts"][i] for i in range(3))
    qc = kit["qdd_inertia_consts"]
    n_g, eta_g, k_fill, k_eddy = qc[0], qc[1], qc[4], qc[5]

    r_si = r_ro + gap
    r_body = r_si + tip_h + wedge_h
    slot_w = _spos((r_body + slot_bot) * math.sin(math.pi / 24.0) - tooth, 1.0)
    coil_area = slot_w * _spos(slot_bot - r_body, 1.0)
    b_gap = h_m / (h_m + gap)
    br_mean = br * (0.88 + 0.12 * min_pole)
    psi_nom = (slots / 6.0 * turns) * (4.0 / math.pi) * jnp.sin(0.5 * math.pi * embrace) * b_gap * (2.0 * r_ro * 1e-3) * (stk_len * 1e-3) / pairs

    j_cmd, gamma_deg, tau_ext, load_deg, t_hous = u_t[0], u_t[1], u_t[2], u_t[3], u_t[4]
    gamma_rad = gamma_deg * (math.pi / 180.0)
    j_q = j_cmd * jnp.cos(gamma_rad)
    j_d = -j_cmd * jnp.sin(gamma_rad)
    j_sq = j_q * j_q + j_d * j_d
    i_q = j_q * coil_area / turns
    i_d = j_d * coil_area / turns

    omega_r, dtw, dtm, q_m, h_z = z_t[0], z_t[1], z_t[2], z_t[3], z_t[4:]
    t_w, t_m = t_ref + dtw, t_ref + dtm

    feat = jnp.stack(
        [
            (h_m - 2.5) / 1.5, (embrace - 0.75) / 0.15, (gap - 0.6) / 0.35, (tooth - 3.6) / 1.2,
            (slot_bot - 39.0) / 4.0, (br - 1.2) / 0.2, min_pole - 0.95, (L - 210.0) / 50.0,
            (W - 75.0) / 35.0, (t - 5.0) / 3.0, (hr - 13.0) / 5.0, (tr - 4.0) / 1.5,
            l_rel / 50.0, (rf - 1.5) / 1.0, omega_r / 300.0, j_q / 12.0, j_d / 12.0, tau_ext / 10.0,
        ]
    )
    dec = 0.80 * jax.nn.sigmoid(0.3 + p["res_decay"])
    h_next = dec * h_z + (1.0 - dec) * jnp.tanh(feat @ p["res_w1"] + p["res_b1"])
    res4 = h_next @ p["res_w2"]

    i_sat = (22.0 + 8.0 * jax.nn.sigmoid(p["log_isat"])) * (tooth / 3.5)
    br_der = _spos(1.0 + br_derate * (t_m - t_ref), 0.2)
    sat = 1.0 / jnp.sqrt(1.0 + (i_q * i_q + i_d * i_d) / (i_sat * i_sat + 1e-6))
    tau_em = jnp.exp(-0.14 + p["log_tq_gain"]) * 1.5 * pairs * (psi_nom * br_mean * br_der) * sat * i_q * (1.0 + 0.06 * jnp.tanh(res4[0]))

    j_eff = jnp.exp(-4.90 + p["log_j_eff"])
    b_visc = jnp.exp(-4.25 + p["log_b_visc"])
    omega_next = (omega_r + (dt / j_eff) * (tau_em - tau_ext / (n_g * eta_g))) / (1.0 + (dt / j_eff) * b_visc)
    omega_rpm = omega_next * (60.0 / (2.0 * math.pi))

    f_slot = slots * jnp.sqrt(omega_next * omega_next + 1e-4) / (2.0 * math.pi)
    b_g = br_mean * br_der * b_gap
    v_cu = slots * coil_area * 1e-6 * (stk_len * 1e-3 + 0.028) * k_fill
    r_cu_factor = 1.724e-8 * v_cu * 1e12 / (k_fill * k_fill) * 0.28
    p_cu = jnp.exp(-0.10 + p["log_cu_scale"]) * r_cu_factor * j_sq * (1.0 + alpha_cu * (t_w - t_ref))
    p_fe_w = 0.0055 * (f_slot + 1.0) * jnp.sqrt(f_slot + 1.0) * (b_g * b_g)
    p_eddy = jnp.exp(-0.10 + p["log_eddy_scale"]) * 0.00011 * (k_eddy / 0.056) * (f_slot * f_slot) * (b_g * b_g)

    r_th = 0.5 * jax.nn.sigmoid(jnp.array([-2.95, -4.95, -4.25, -4.45], dtype=jnp.float64) + p["log_th_rates"])
    k_wh = r_th[0] * (1.0 + 0.4 * (k_th / 100.0) * (W * t / L))
    k_wm = r_th[1]
    k_mh = r_th[2] * (1.0 + 0.08 / gap)
    dh = t_hous - t_ref
    dtw_next = (dtw + dt * (k_wh * dh + k_wm * dtm + r_th[3] * (p_cu + p_fe_w))) / (1.0 + dt * (k_wh + k_wm))
    dtm_next = (dtm + dt * (k_mh * dh + k_wm * dtw_next + 2.2 * r_th[3] * p_eddy)) / (1.0 + dt * (k_mh + k_wm))
    tw_peak = _spos(t_ref + dtw_next, t_hous) + 0.045 * (p_cu + p_fe_w) * (1.0 + 0.06 * jnp.tanh(res4[1]))
    tm_peak = _spos(t_ref + dtm_next, t_hous) + 0.055 * p_eddy

    br_der_m = _spos(1.0 + br_derate * (tm_peak - t_ref), 0.2)
    b5 = br * min_pole * br_der_m * b_gap * 0.92 - 0.0022 * (_spos(-i_d, 0.0) + 0.04 * jnp.sqrt(i_q * i_q + i_d * i_d + 1e-12)) / (h_m + gap)

    a_p, a_r = W * t, rc * tr * hr
    z_na = (a_p * 0.5 * t + a_r * (t + 0.5 * hr)) / (a_p + a_r + 1e-6)
    i_yy = (W * t**3) / 12.0 + a_p * (z_na - 0.5 * t) ** 2 + rc * (tr * hr**3) / 12.0 + a_r * (t + 0.5 * hr - z_na) ** 2
    k_beam = (3.0 * e_mpa * i_yy / (L**3)) / (1.0 + 0.35 * (l_rel / L))
    c_stat = jnp.exp(-0.22 + p["log_disp_scale"]) / (k_beam + 1e-6)
    load_rad = load_deg * (math.pi / 180.0)
    f_eq = ((0.35 * n_g * eta_g * tau_em + tau_ext) / 0.16) * (jnp.cos(load_rad) + 0.35 * jnp.sin(load_rad))
    q_next = 0.70 * q_m + 0.30 * c_stat * jnp.sqrt(f_eq * f_eq + 1e-6)
    tip_disp = q_next * (1.0 + 0.05 * jax.nn.sigmoid(res4[2]))

    c_fiber = 0.5 * (t + hr) + 0.5 * jnp.sqrt((t + hr - 2.0 * z_na) ** 2 + 1e-4)
    nom_stress = (k_beam * L * c_fiber / (i_yy + 1e-6)) * (1.1 + 0.7 * jnp.sqrt(t / (2.0 * rf + 0.1))) * (1.0 + 0.08 * (l_rel / L))
    fillet_vm = jnp.exp(-0.25 + p["log_vm_scale"]) * nom_stress * tip_disp * (1.0 + 0.05 * jax.nn.sigmoid(res4[3]))
    g1_exx = -jnp.exp(-1.10 + p["log_g1_scale"]) * (0.75 * L * z_na / (e_mpa * i_yy + 1e-6)) * f_eq

    z_next = jnp.concatenate([jnp.stack([omega_next, dtw_next, dtm_next, q_next]), h_next]).astype(jnp.float64)
    y_t = jnp.stack([tau_em, omega_rpm, tw_peak, tm_peak, b5, tip_disp, fillet_vm, g1_exx]).astype(jnp.float64)

    trust_in = jnp.stack([j_q / 12.0, j_d / 12.0, tau_ext / 10.0, omega_rpm / 3000.0, (t_hous - 50.0) / 30.0])
    init_offset = jnp.array([v + 3.0 for v in _TRUST_INIT_BIAS], dtype=jnp.float64)
    log_sigma = (trust_in @ (0.02 * tp["trust_w"]) + tp["trust_b"] + init_offset).astype(jnp.float64)
    return z_next, y_t, log_sigma
