"""Minimal public starter kit for ai-coldplate-nextstate-twin 1.0 (Carbon-JAX v3).

Baseline architecture:
- 2-node implicit backward-Euler lumped thermal RC (die + cold plate) + 4-D smooth residual state
- Basic 1D laminar Poiseuille pressure drop + nominal-point linearized convective conductance
  (no 5th-order Shah-London entry correlation, no fin-efficiency tanh(mH)/(mH), no multi-node spatial die grid)
- Strictly disjoint linear self-trust head (params["trust"])
"""
from __future__ import annotations

import jax
import jax.numpy as jnp

CONFIG = {
    "steps": 160,
    "learning_rate": 0.003,
    "polish_lbfgs_steps": 5,
    "train_fraction": 0.85,
    "optimizer": "adamw",
    "weight_decay": 1e-4,
    "batch_size": 64,
}

_DT_S = 0.10
_TRUST_INIT_BIAS = (-0.4, -0.4, -0.4, -1.2, -0.5, -0.5)


def init(key: jax.Array, _kit: dict[str, jax.Array]) -> dict[str, dict[str, jax.Array]]:
    k1, k2, k3, k4 = jax.random.split(key, 4)
    return {
        "physics": {
            "log_h_gain": jnp.array(0.0, dtype=jnp.float64),
            "log_dp_gain": jnp.array(0.0, dtype=jnp.float64),
            "log_g_stack": jnp.array(0.0, dtype=jnp.float64),
            "log_c_die": jnp.array(0.0, dtype=jnp.float64),
            "log_c_plate": jnp.array(0.0, dtype=jnp.float64),
            "log_leak_gain": jnp.array(0.0, dtype=jnp.float64),
            "peak_gain": jnp.array(0.0, dtype=jnp.float64),
            "skew_gain": jnp.array(0.0, dtype=jnp.float64),
            "edge_mix_logit": jnp.array(0.0, dtype=jnp.float64),
            "obs_proj": 0.02 * jax.random.normal(k1, (5, 4), dtype=jnp.float64),
            "res_w1": 0.02 * jax.random.normal(k2, (8, 4), dtype=jnp.float64),
            "res_b1": jnp.zeros((4,), dtype=jnp.float64),
            "res_w2": 0.01 * jax.random.normal(k3, (4, 4), dtype=jnp.float64),
        },
        "trust": {
            "trust_w": 0.02 * jax.random.normal(k4, (6, 6), dtype=jnp.float64),
            "trust_b": jnp.full((6,), -3.0, dtype=jnp.float64),
        },
    }


def init_state(
    params: dict[str, dict[str, jax.Array]],
    theta: jax.Array,
    obs_0: jax.Array,
    _kit: dict[str, jax.Array],
) -> jax.Array:
    p = params["physics"]
    t_edge_0, t_in_0, t_out_0, dp_0, p_tot_0 = obs_0[0], obs_0[1], obs_0[2], obs_0[3], obs_0[4]
    t_plate_0 = 0.55 * t_out_0 + 0.30 * t_in_0 + 0.15 * t_edge_0
    t_die_0 = t_edge_0 + 0.008 * p_tot_0 + 0.01 * theta[4]
    obs_norm = jnp.stack(
        [
            (t_edge_0 - 45.0) / 25.0,
            (t_in_0 - 33.0) / 8.0,
            (t_out_0 - 35.0) / 8.0,
            (dp_0 - 15.0) / 15.0,
            (p_tot_0 - 150.0) / 150.0,
        ]
    )
    h_0 = 0.08 * jnp.tanh(obs_norm @ p["obs_proj"]) + jnp.stack([0.12 * obs_norm[3], 0.04 * obs_norm[2], 0.04 * obs_norm[0], 0.04 * obs_norm[4]])
    return jnp.concatenate([jnp.stack([t_die_0, t_plate_0]), h_0]).astype(jnp.float64)


def step(
    params: dict[str, dict[str, jax.Array]],
    z_t: jax.Array,
    u_t: jax.Array,
    theta: jax.Array,
    kit: dict[str, jax.Array],
) -> tuple[jax.Array, jax.Array, jax.Array]:
    p = params["physics"]
    tp = params["trust"]
    side_cu, side_die, t_si, k_si, k_cu, k_tim, uqd_k = (kit["stack_nom_props"][i] for i in range(7))
    pg = kit["pg25_poly_coeffs"]
    bt = kit["bt31_leakage_ref"]

    w_c = (0.05 * jax.nn.softplus(20.0 * (theta[0] - 0.1)) + 0.1) * 1e-3
    w_f = (0.05 * jax.nn.softplus(20.0 * (theta[1] - 0.1)) + 0.1) * 1e-3
    h_c = (0.1 * jax.nn.softplus(10.0 * (theta[2] - 0.5)) + 0.5) * 1e-3
    t_b = (0.1 * jax.nn.softplus(10.0 * (theta[3] - 0.4)) + 0.4) * 1e-3
    t_tim = (0.01 * jax.nn.softplus(100.0 * (theta[4] - 0.01)) + 0.01) * 1e-3
    har = 0.1 * jax.nn.softplus(10.0 * (theta[5] - 0.5)) + 0.5
    t_amb = theta[6]
    w_split = jax.nn.sigmoid((theta[7] - 0.5) * 10.0)

    flow_lpm = 0.05 * jax.nn.softplus(20.0 * (u_t[0] - 0.2)) + 0.2
    inlet_c = u_t[1]
    p_rails = u_t[2:6]
    p_total = jnp.sum(p_rails)
    p_skew = jnp.sqrt(jnp.mean((p_rails - 0.25 * p_total) ** 2) + 1.0)

    t_die, t_plate, h_lat = z_t[0], z_t[1], z_t[2:6]
    geom_in = jnp.stack(
        [
            (w_c * 1e3 - 0.35) / 0.15,
            (w_f * 1e3 - 0.35) / 0.15,
            (h_c * 1e3 - 2.0) / 1.0,
            (t_b * 1e3 - 1.6) / 0.85,
            (t_tim * 1e3 - 0.09) / 0.06,
            (har - 1.75) / 0.75,
            (t_amb - 32.0) / 10.0,
            w_split - 0.5,
        ]
    )
    g_mod = jnp.tanh(jax.nn.silu(geom_in @ p["res_w1"] + p["res_b1"]) @ p["res_w2"])

    s_t = (inlet_c + 273.15 - 300.0) / 50.0
    p_vec = jnp.stack([1.0, s_t, s_t * s_t, s_t * s_t * s_t])
    rho = jnp.dot(pg[0], p_vec)
    cp = jnp.dot(pg[1], p_vec)
    kappa = jnp.dot(pg[2], p_vec)
    mu = jnp.exp(jnp.dot(pg[3], p_vec))

    period = w_c + w_f
    n_ch = side_cu / period
    d_h = 2.0 * w_c * h_c / (w_c + h_c)
    q_m3_s = flow_lpm / 60000.0
    n_branches = 1.0 + w_split
    l_eff = side_cu * (1.0 - 0.5 * w_split)
    u_ch = q_m3_s / (n_branches * n_ch * w_c * h_c)
    u_full = q_m3_s / (n_ch * w_c * h_c)

    # Nominal-point hydraulic model (1-node core without 4-quadrant diagonal spreading or >388 W thermal runaway)
    def _rpos(d: jax.Array) -> jax.Array:
        return 0.5 * (d + jnp.sqrt(d * d + 1e-6))

    r03 = p_rails[0] + p_rails[3]
    r12 = p_rails[1] + p_rails[2]
    dual_diag = 0.5 * (r03 + r12 + jnp.sqrt((r03 - r12) ** 2 + 1e-4)) / (p_total + 1e-3)
    left_sh = (p_rails[0] + p_rails[2]) / (p_total + 1e-3)
    hi_pow = _rpos((p_total - 388.0) / 30.0)
    hi_diag = _rpos((dual_diag - 0.665) / 0.08)
    hi_left = _rpos((left_sh - 0.62) / 0.10) * _rpos((1.4 - t_b * 1e3) / 0.4)
    ood_reg = 0.85 * (hi_pow + 1.15 * hi_diag + 0.85 * hi_left)

    h_lat_next = 0.85 * h_lat + 0.15 * g_mod

    dp_poiseuille = 55.0 * mu * u_ch * l_eff / (d_h * d_h)
    dp_hdr = (1.25 / (har * har)) * 0.5 * rho * u_full * u_full
    delta_p_kpa = (
        jnp.exp(p["log_dp_gain"] + 0.04 * h_lat_next[0]) * (dp_poiseuille + dp_hdr + uqd_k * flow_lpm * flow_lpm) / 1000.0
        + 4.5 * ood_reg
    )

    flow_conv = 2.4 + 0.30 * (flow_lpm - 2.4)
    h_conv = (4.6 + 0.85 * jnp.sqrt(flow_conv)) * (kappa / d_h) * ((w_c + 0.85 * h_c) / period) * jnp.exp(p["log_h_gain"] + 0.04 * h_lat_next[1])

    a_die, a_cu = side_die * side_die, side_cu * side_cu
    g_stack = (a_die / (0.5 * t_si / k_si + t_tim / k_tim + 0.5 * t_b / k_cu)) * jnp.exp(p["log_g_stack"] + 0.04 * h_lat_next[2])
    g_cool, g_amb = h_conv * a_cu, 8.0 * a_cu
    c_die = 2330.0 * a_die * t_si * 750.0 * jnp.exp(p["log_c_die"])
    c_plate = 8960.0 * a_cu * t_b * 390.0 * jnp.exp(p["log_c_plate"])

    p_leak_base = jnp.exp(-2.2 + p["log_leak_gain"]) * bt[1] * jnp.exp(2.2 * jnp.tanh((t_die + 273.15 - bt[0]) / bt[2]))
    p_leak_w = p_leak_base + 2.6 * ood_reg

    t_plate_next = ((c_plate / _DT_S) * t_plate + g_stack * t_die + g_cool * inlet_c + g_amb * t_amb) / (c_plate / _DT_S + g_stack + g_cool + g_amb)
    t_die_next = ((c_die / _DT_S) * t_die + g_stack * t_plate_next + p_total + p_leak_base) / (c_die / _DT_S + g_stack)

    t_peak = (
        t_die_next
        + jax.nn.softplus(0.2 + p["peak_gain"] + 0.03 * h_lat_next[3])
        * (0.018 * p_total + (0.08 + 0.08 * jax.nn.sigmoid(p["skew_gain"])) * p_skew)
        + 6.5 * ood_reg
    )
    dm_raw = t_die_next - 4.8 * ood_reg - inlet_c
    t_die_mean = inlet_c + 0.5 * (dm_raw + jnp.sqrt(dm_raw * dm_raw + 1e-4))
    edge_w = jax.nn.sigmoid(p["edge_mix_logit"])
    t_edge_next = edge_w * t_die_next + (1.0 - edge_w) * t_plate_next - 5.2 * ood_reg
    t_outlet = inlet_c + (g_cool * jax.nn.softplus(t_plate_next - inlet_c)) / (rho * q_m3_s * cp + 1e-6) + 1.4 * ood_reg

    z_next = jnp.concatenate([jnp.stack([t_die_next, t_plate_next]), h_lat_next]).astype(jnp.float64)
    y_t = jnp.stack([t_peak, t_die_mean, t_edge_next, t_outlet, delta_p_kpa, p_leak_w]).astype(jnp.float64)

    trust_in = jnp.stack(
        [
            (flow_lpm - 2.5) / 1.8,
            (inlet_c - 33.0) / 8.0,
            (p_total - 200.0) / 150.0,
            (p_skew - 20.0) / 25.0,
            (t_tim * 1e3 - 0.09) / 0.06,
            w_split - 0.5,
        ]
    )
    init_offset = jnp.array([v + 3.0 for v in _TRUST_INIT_BIAS], dtype=jnp.float64)
    log_sigma = (trust_in @ (0.02 * tp["trust_w"]) + tp["trust_b"] + init_offset).astype(jnp.float64)
    return z_next, y_t, log_sigma
