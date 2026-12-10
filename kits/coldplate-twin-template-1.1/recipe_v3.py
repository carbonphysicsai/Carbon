"""Minimal public starter kit for ai-coldplate-nextstate-twin 1.1 (Carbon-JAX v3.1).

Baseline architecture:
- 2-node implicit backward-Euler lumped thermal RC (die + copper plate) + 4-D smooth residual state (d_z = 6 <= 24)
- Basic 1D Poiseuille pressure drop + nominal convective conductance + bulk preload bow & fouling margin terms
- Uses ONLY public kit_tensors (unit_scales, sensor_and_rail_xy_mm) with zero leaked solver constants
- Strictly disjoint linear self-trust head (params["trust"])
"""

from __future__ import annotations

import jax
import jax.numpy as jnp

CONFIG = {
    "steps": 320,
    "learning_rate": 0.012,
    "polish_lbfgs_steps": 25,
    "train_fraction": 0.85,
    "optimizer": "adamw",
    "weight_decay": 1e-4,
    "batch_size": 244,
}

_TRUST_INIT_BIAS = (-0.4, -0.4, -0.4, -0.4, -1.2, -0.5, -0.5, -0.5)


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
            "peak_gain": jnp.array(0.85, dtype=jnp.float64),
            "skew_gain": jnp.array(0.0, dtype=jnp.float64),
            "bow_gain": jnp.array(0.0, dtype=jnp.float64),
            "bow_f_scale": jnp.array(0.6, dtype=jnp.float64),
            "bow_geom_w0": jnp.array(0.3, dtype=jnp.float64),
            "bow_geom_w1": jnp.array(0.0, dtype=jnp.float64),
            "bow_dt_gain": jnp.array(0.0, dtype=jnp.float64),
            "foul_gain": jnp.array(0.0, dtype=jnp.float64),
            "margin_bias": jnp.array(0.0, dtype=jnp.float64),
            "margin_load_gain": jnp.array(0.0, dtype=jnp.float64),
            "edge_mix_logit": jnp.array(-0.5, dtype=jnp.float64),
            "edge_out_logit": jnp.array(0.0, dtype=jnp.float64),
            "obs_proj": 0.02 * jax.random.normal(k1, (5, 4), dtype=jnp.float64),
            "res_w1": 0.02 * jax.random.normal(k2, (8, 6), dtype=jnp.float64),
            "res_b1": jnp.zeros((6,), dtype=jnp.float64),
            "res_w2": 0.01 * jax.random.normal(k3, (6, 4), dtype=jnp.float64),
        },
        "trust": {
            "trust_w": 0.02 * jax.random.normal(k4, (6, 8), dtype=jnp.float64),
            "trust_b": jnp.full((8,), -3.0, dtype=jnp.float64),
        },
    }


def init_state(
    params: dict[str, dict[str, jax.Array]],
    theta: jax.Array,
    obs_0: jax.Array,
    _kit: dict[str, jax.Array],
) -> jax.Array:
    p = params["physics"]
    t_edge_0, t_in_0, t_out_0, dp_0, p_tot_0 = (
        obs_0[0],
        obs_0[1],
        obs_0[2],
        obs_0[3],
        obs_0[4],
    )
    t_plate_0 = 0.55 * t_edge_0 + 0.30 * t_out_0 + 0.15 * t_in_0
    t_die_0 = t_plate_0 + 0.045 * p_tot_0 * (0.4 + theta[4] * 5.0)
    obs_norm = jnp.stack(
        [
            (t_edge_0 - 40.0) / 20.0,
            (t_in_0 - 33.0) / 8.0,
            (t_out_0 - 35.0) / 8.0,
            (dp_0 - 15.0) / 15.0,
            (p_tot_0 - 150.0) / 150.0,
        ]
    )
    h_0 = 0.08 * jnp.tanh(obs_norm @ p["obs_proj"]) + jnp.stack(
        [
            0.10 * obs_norm[3],
            0.04 * obs_norm[2],
            0.04 * obs_norm[0],
            0.04 * obs_norm[4],
        ]
    )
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
    us = kit["unit_scales"]  # [mm_to_m, lpm_to_m3s, c_to_k, pa_to_kpa, dt_s]
    xy = kit["sensor_and_rail_xy_mm"]
    side_cu = xy[5, 0] * us[0]
    side_die = xy[5, 1] * us[0]
    dt_s = us[4]

    w_c = (0.05 * jax.nn.softplus(20.0 * (theta[0] - 0.1)) + 0.1) * us[0]
    w_f = (0.05 * jax.nn.softplus(20.0 * (theta[1] - 0.1)) + 0.1) * us[0]
    h_c = (0.1 * jax.nn.softplus(10.0 * (theta[2] - 0.5)) + 0.5) * us[0]
    t_b = (0.1 * jax.nn.softplus(10.0 * (theta[3] - 0.4)) + 0.4) * us[0]
    t_tim = (0.01 * jax.nn.softplus(100.0 * (theta[4] - 0.01)) + 0.01) * us[0]
    har = 0.1 * jax.nn.softplus(10.0 * (theta[5] - 0.5)) + 0.5
    t_amb = theta[6]
    w_split = jax.nn.sigmoid((theta[7] - 0.5) * 10.0)
    f_bolt = 10.0 * jax.nn.softplus(0.1 * (theta[8] - 20.0)) + 20.0
    skew = theta[9]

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
            skew / 0.3,
        ]
    )
    g_mod = jnp.tanh(jax.nn.silu(geom_in @ p["res_w1"] + p["res_b1"]) @ p["res_w2"])
    h_lat_next = 0.85 * h_lat + 0.15 * g_mod

    rho, cp, kappa, mu = (
        1018.0,
        3920.0,
        0.485,
        0.00145 * jnp.exp(-0.015 * (inlet_c - 32.0)),
    )
    period = w_c + w_f
    n_ch = side_cu / period
    d_h = 2.0 * w_c * h_c / (w_c + h_c)
    q_m3_s = flow_lpm * us[1]
    n_branches = 1.0 + w_split
    l_eff = side_cu * (1.0 - 0.5 * w_split)
    u_ch = q_m3_s / (n_branches * n_ch * w_c * h_c)
    u_full = q_m3_s / (n_ch * w_c * h_c)

    skew_fac = 1.0 + 0.12 * skew * skew + 0.03 * jnp.tanh(p["foul_gain"]) * skew
    dp_poiseuille = 56.0 * mu * u_ch * l_eff / (d_h * d_h)
    dp_hdr = (1.25 / (har * har)) * 0.5 * rho * u_full * u_full
    delta_p_kpa = (
        jnp.exp(p["log_dp_gain"] + 0.05 * h_lat_next[0])
        * skew_fac
        * (dp_poiseuille + dp_hdr)
        * us[3]
        + 0.65 * flow_lpm * flow_lpm
    )

    h_conv = (
        (4.6 + 0.90 * jnp.sqrt(flow_lpm))
        * (kappa / d_h)
        * ((w_c + 0.85 * h_c) / period)
        * jnp.exp(p["log_h_gain"] + 0.06 * h_lat_next[1])
    )
    f_bolt_denom = 0.25 + (0.2 + jax.nn.softplus(p["bow_f_scale"])) * (f_bolt / 240.0)
    bow_geom = 0.05 + jax.nn.softplus(
        0.5
        + p["bow_geom_w0"] * ((1.6e-3 - t_b) * 1e3)
        + p["bow_geom_w1"] * ((t_tim * 1e3 - 0.09) / 0.06)
    )
    bow_scale = jax.nn.softplus(p["bow_gain"]) * bow_geom / f_bolt_denom
    delta_bow_m = 4.0e-6 * bow_scale
    r_tim_eff = (t_tim + delta_bow_m) / 4.0

    a_die, a_cu = side_die * side_die, side_cu * side_cu
    g_stack = (a_die / (0.0003875 / 130.0 + r_tim_eff + 0.5 * t_b / 385.0)) * jnp.exp(
        p["log_g_stack"] + 0.05 * h_lat_next[2]
    )
    g_cool, g_amb = h_conv * a_cu, 8.0 * a_cu
    c_die = 2330.0 * a_die * 0.000775 * 750.0 * jnp.exp(p["log_c_die"])
    c_plate = 8960.0 * a_cu * t_b * 390.0 * jnp.exp(p["log_c_plate"])

    p_leak_w = (
        jnp.exp(-2.1 + p["log_leak_gain"])
        * 18.0
        * jnp.exp(2.2 * jnp.tanh((t_die + us[2] - 305.0) / 22.0))
    )

    t_plate_next = (
        (c_plate / dt_s) * t_plate + g_stack * t_die + g_cool * inlet_c + g_amb * t_amb
    ) / (c_plate / dt_s + g_stack + g_cool + g_amb)
    t_die_next = (
        (c_die / dt_s) * t_die + g_stack * t_plate_next + p_total + p_leak_w
    ) / (c_die / dt_s + g_stack)

    dt_bow = bow_scale * (
        0.0025 * p_total
        + 0.008
        * jax.nn.softplus(p["bow_dt_gain"])
        * jax.nn.softplus(t_die_next - t_plate_next)
    )
    t_die_mean = t_die_next
    t_peak = (
        t_die_mean
        + jax.nn.softplus(0.3 + p["peak_gain"] + 0.05 * h_lat_next[3])
        * (0.024 * p_total + (0.09 + 0.09 * jax.nn.sigmoid(p["skew_gain"])) * p_skew)
        + 0.35 * dt_bow
    )
    foul_pen = 3.5 * jnp.sqrt(skew * skew + 1e-4) + 0.5 * skew
    t_margin = (
        95.0
        - (
            t_plate_next
            + jax.nn.softplus(p["margin_load_gain"]) * 0.035 * p_total
            + foul_pen
        )
        + 4.0 * jnp.tanh(p["margin_bias"])
    )
    t_outlet = inlet_c + (g_cool * jax.nn.softplus(t_plate_next - inlet_c)) / (
        rho * q_m3_s * cp + 1e-6
    )
    edge_w = jax.nn.sigmoid(p["edge_mix_logit"])
    out_w = jax.nn.sigmoid(p["edge_out_logit"])
    t_edge_next = edge_w * t_die_next + (1.0 - edge_w) * (
        out_w * t_plate_next + (1.0 - out_w) * t_outlet
    )

    z_next = jnp.concatenate(
        [jnp.stack([t_die_next, t_plate_next]), h_lat_next]
    ).astype(jnp.float64)
    y_t = jnp.stack(
        [
            t_peak,
            t_die_mean,
            t_margin,
            t_outlet,
            delta_p_kpa,
            p_leak_w,
            dt_bow,
            t_edge_next,
        ]
    ).astype(jnp.float64)

    trust_in = jnp.stack(
        [
            (flow_lpm - 2.5) / 1.8,
            (inlet_c - 33.0) / 8.0,
            (p_total - 200.0) / 150.0,
            (p_skew - 20.0) / 25.0,
            (t_tim * 1e3 - 0.09) / 0.06,
            (f_bolt - 390.0) / 230.0,
        ]
    )
    init_offset = jnp.array([v + 3.0 for v in _TRUST_INIT_BIAS], dtype=jnp.float64)
    log_sigma = (
        trust_in @ (0.02 * tp["trust_w"]) + tp["trust_b"] + init_offset
    ).astype(jnp.float64)
    return z_next, y_t, log_sigma
