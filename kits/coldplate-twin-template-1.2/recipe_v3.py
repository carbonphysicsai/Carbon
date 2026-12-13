"""Minimal Public Starter Baseline for `ai-coldplate-nextstate-twin` 1.2 (`Carbon-JAX v3.2`).

Textbook 4-quadrant lumped die-and-plate thermal RC + 1D Poiseuille/header pressure drop + transient TIM flux bow
+ 4-pin Q-DEIM quadrant/center readout (`d_z = 8 <= 24`):
- Uses ONLY published `kit_tensors` (`unit_scales`, `theta_nominal_mid`, `u_nominal_scales`, `channel_nominal_scales`, `qdeim_4pin_xy_mm`)
- Smooth C^inf primitives, `< 1,024 B` Level-4 lowered float constants (`0` sub-32-bit, `0` 2D inline float constants), `< 800` nodes
- Generic radial OOD self-trust term over all 18 normalized inputs (`theta` and `u_t`).
"""

from __future__ import annotations

import jax
import jax.numpy as jnp

CONFIG = {
    "steps": 135,
    "learning_rate": 0.003,
    "polish_lbfgs_steps": 3,
    "train_fraction": 0.85,
    "optimizer": "adamw",
    "weight_decay": 2.5e-3,
    "batch_size": 64,
}


def init(key: jax.Array, _kit: dict[str, jax.Array]) -> dict[str, dict[str, jax.Array]]:
    shapes = (
        ("gains", (10,)),
        ("pin_b", (4,)),
        ("pin_w", (4, 4)),
    )
    ks = jax.random.split(key, len(shapes) + 2)
    return {
        "physics": {
            name: 0.02 * jax.random.normal(ks[i], shp, dtype=jnp.float64)
            for i, (name, shp) in enumerate(shapes)
        },
        "trust": {
            "trust_b": jnp.full((11,), -2.6, dtype=jnp.float64),
            "trust_w": jnp.zeros((18, 11), dtype=jnp.float64),
        },
    }


def init_state(
    params: dict[str, dict[str, jax.Array]],
    theta: jax.Array,
    obs_0: jax.Array,
    _kit: dict[str, jax.Array],
) -> jax.Array:
    _ = params
    c0 = jnp.array([0.5, 0.38, 0.036, 1e-4], dtype=jnp.float64)
    half = c0[0]
    t_cu0 = jnp.sum(
        obs_0[:4] * jnp.array([0.55, 0.15, 0.30, -0.004], dtype=jnp.float64)
    )
    z0 = jnp.stack([theta[4], theta[10]])
    sp0 = half * (z0 + jnp.sqrt(z0 * z0 + c0[3]))
    r_eff0 = c0[1] + jnp.sum(sp0 * jnp.array([4.2, 0.007], dtype=jnp.float64))
    t_q0 = jnp.full((4,), t_cu0 + c0[2] * obs_0[4] * r_eff0, dtype=jnp.float64)
    t_p0 = jnp.full((4,), t_cu0, dtype=jnp.float64)
    return jnp.concatenate([t_q0, t_p0]).astype(jnp.float64)


def step(
    params: dict[str, dict[str, jax.Array]],
    z_t: jax.Array,
    u_t: jax.Array,
    theta: jax.Array,
    kit: dict[str, jax.Array],
) -> tuple[jax.Array, jax.Array, jax.Array]:
    p = params["physics"]
    tp = params["trust"]
    us = kit["unit_scales"]
    ch = kit["channel_nominal_scales"]
    pin_xy = kit["qdeim_4pin_xy_mm"]
    dt_s = us[4]

    c = jnp.array(
        [
            0.5,
            1.0,
            2.0,
            0.035,
            0.25,
            4.0,
            1e-4,
            0.35,
            0.05,
            2.8e-8,
            0.12,
            0.008,
            0.012,
            0.62,
            1.4,
        ],
        dtype=jnp.float64,
    )
    (
        half,
        one,
        two,
        side_cu,
        qtr,
        four,
        eps4,
        c35,
        c05,
        k_rc_tim,
        k_bow_pk,
        k_tb,
        q_alpha,
        w_bi,
        k_mb,
    ) = (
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
        c[13],
        c[14],
    )

    def _spos(z: jax.Array, eps: jax.Array) -> jax.Array:
        return half * (z + jnp.sqrt(z * z + eps))

    th_n = (theta - kit["theta_nominal_mid"]) / (
        jnp.abs(kit["theta_nominal_mid"]) + one
    )
    u_n = u_t / (kit["u_nominal_scales"] + one)
    t_q, t_p = z_t[:4], z_t[4:8]
    gains = jnp.exp(0.95 * jnp.tanh(p["gains"]))

    fl10 = jnp.array(
        [0.08, 0.08, 0.3, 0.3, 0.008, 0.4, 30.0, 0.5, 0.0, 0.25], dtype=jnp.float64
    )
    raw10 = jnp.concatenate([theta[:6], theta[8:9], theta[10:12], u_t[0:1]])
    g10 = fl10 + _spos(raw10 - fl10, eps4)
    w_c, w_f, h_c, t_b, t_tim = (
        g10[0] * us[0],
        g10[1] * us[0],
        g10[2] * us[0],
        g10[3] * us[0],
        g10[4] * us[0],
    )
    har, f_bolt, r_contact, liftoff, flow_lpm = g10[5], g10[6], g10[7], g10[8], g10[9]
    t_amb, skew, inlet_c = theta[6], theta[9], u_t[1]
    w_split = half * (one + jnp.tanh(four * (theta[7] - half)))
    p_rails = _spos(u_t[2:6], eps4)

    p_total = jnp.sum(p_rails)
    p_mean = qtr * p_total
    p_q_eff = (one - q_alpha) * p_mean + q_alpha * p_rails
    p_skew = jnp.sqrt(jnp.mean((p_rails - p_mean) ** 2) + one)

    mu = 0.00145 * jnp.exp(-0.45 * jnp.tanh((inlet_c - 32.0) / 30.0))
    period = w_c + w_f
    n_ch = side_cu / period
    d_h = two * w_c * h_c / (w_c + h_c)
    q_m3_s = flow_lpm * us[1]
    u_full = q_m3_s / (n_ch * w_c * h_c)
    u_ch = u_full / (one + w_split)
    l_eff = side_cu * (one - half * w_split)

    dp_poiseuille = 56.0 * mu * u_ch * l_eff / (d_h * d_h)
    dp_hdr = (636.25 / (har * har)) * u_full * u_full

    rc_ex = _spos(r_contact - four, qtr)
    f_den = c35 + f_bolt / 240.0
    tb_mm = g10[3]
    stiff_f = one / (one + k_tb * tb_mm * tb_mm * tb_mm)
    r_tim_eff = (
        t_tim + k_rc_tim * r_contact * (one + 0.15 * liftoff) + 4.0e-6 * stiff_f / f_den
    ) / four

    g_stack_q = gains[3] * (1.0e-4 / (3.0e-6 + r_tim_eff + t_b / 770.0))
    h_conv = (
        gains[1]
        * (4.6 + 0.95 * jnp.sqrt(flow_lpm))
        * (0.485 / d_h)
        * ((w_c + 0.85 * h_c) / period)
    )
    g_cool_q = (
        h_conv
        * 3.0625e-4
        * (
            one
            + (q_alpha * skew)
            * jnp.array([-0.22, -0.08, 0.08, 0.22], dtype=jnp.float64)
        )
    )
    g_amb_q = 6.125e-4
    c_die_q = gains[4] * 0.13543125
    c_cu_q = gains[5] * (1070.16 * t_b)

    p_leak_q = gains[6] * 0.55 * jnp.exp(two * jnp.tanh((t_q + us[2] - 305.0) / 24.0))
    t_q_avg = jnp.mean(t_q)
    t_p_avg = jnp.mean(t_p)
    q_lat_die = 0.25 * (t_q_avg - t_q)
    q_lat_cu = 0.65 * (t_p_avg - t_p)

    t_p_next = (
        (c_cu_q / dt_s) * t_p
        + g_stack_q * t_q
        + g_cool_q * inlet_c
        + g_amb_q * t_amb
        + q_lat_cu
    ) / (c_cu_q / dt_s + g_stack_q + g_cool_q + g_amb_q)
    t_q_next = (
        (c_die_q / dt_s) * t_q + g_stack_q * t_p_next + p_q_eff + p_leak_q + q_lat_die
    ) / (c_die_q / dt_s + g_stack_q)

    feat18 = jnp.concatenate([th_n, u_n])
    t_mean = jnp.mean(t_q_next)
    tp_mean = jnp.mean(t_p_next)
    q_spread = jnp.sqrt(jnp.mean((t_q_next - t_mean) ** 2) + 0.04)
    q_tim_w = jnp.sum(g_stack_q * _spos(t_q_next - t_p_next, eps4))
    dt_asm = _spos(half * (t_mean + tp_mean) - 25.0, eps4)
    dt_grad = _spos(t_mean - tp_mean, eps4)
    curv_t = (w_bi * (dt_asm + 0.85 * dt_grad) + (one - w_bi) * 26.0) / (
        w_bi * tb_mm + (one - w_bi) * two + 0.775
    )
    r_bow = 3.54e-4 * curv_t * stiff_f / f_den
    r_cnt = 1.45e-4 * rc_ex * (one + w_bi * liftoff * liftoff) / f_den
    dt_bow = gains[2] * (q_tim_w + two) * (r_bow + r_cnt)

    delta_p_kpa = (
        gains[0] * (one + 0.12 * skew * skew) * (dp_poiseuille + dp_hdr) * us[3]
        + 0.55 * flow_lpm * flow_lpm
    )
    p_leak_w = jnp.sum(p_leak_q)
    t_outlet = inlet_c + jnp.sum(g_cool_q * _spos(t_p_next - inlet_c, eps4)) / (
        3990560.0 * q_m3_s + 1e-6
    )

    hot_raw = (
        gains[7] * ((1.20 * q_alpha) * q_spread + 0.024 * p_total + 0.10 * p_skew)
        + k_bow_pk * dt_bow
    )
    t_peak = t_mean + _spos(hot_raw, eps4) + qtr
    foul_pen = 3.2 * jnp.sqrt(skew * skew + eps4)
    t_margin = 95.0 - (tp_mean + gains[8] * 0.034 * p_total + foul_pen + k_mb * dt_bow)

    r_sh = p_rails / (p_total + four) - qtr
    t_edge = 0.65 * tp_mean + c35 * t_outlet + eps4 * jnp.sum(pin_xy)
    w_tm = jnp.array([0.58, 0.64, 0.88, 0.60], dtype=jnp.float64)
    r_sel = jnp.stack([r_sh[0], r_sh[3], 0.0 * r_sh[0], r_sh[2]])
    pins_q4 = (
        w_tm * t_mean
        + (one - w_tm) * jnp.stack([t_edge, t_edge, t_peak, t_edge])
        + gains[9] * 6.0 * r_sel
    )
    pins_1d = t_peak - (
        0.15 + _spos(0.42 * (t_peak - tp_mean) + r_sh @ p["pin_w"] + p["pin_b"], eps4)
    )
    raw_pins = (one - q_alpha) * pins_1d + q_alpha * (
        pins_q4 + 0.35 * (r_sh @ p["pin_w"] + p["pin_b"])
    )
    t_pins = t_peak - c05 - _spos(t_peak - c05 - raw_pins, eps4)

    z_next = jnp.concatenate([t_q_next, t_p_next]).astype(jnp.float64)
    y_t = jnp.concatenate(
        [
            jnp.stack(
                [t_peak, t_mean, t_margin, t_outlet, delta_p_kpa, p_leak_w, dt_bow]
            ),
            t_pins,
        ]
    ).astype(jnp.float64)

    r2_ood = jnp.mean(th_n * th_n) + jnp.mean(u_n * u_n)
    base_ls = jnp.log(ch * 0.55 + eps4) + tp["trust_b"]
    floor_ls = jnp.log(ch * 0.03 + eps4)
    raw_tr = jnp.tanh(feat18) @ tp["trust_w"] + base_ls - floor_ls
    log_sigma = (floor_ls + _spos(raw_tr, qtr) + jnp.log1p(1.5 * r2_ood)).astype(
        jnp.float64
    )
    return z_next, y_t, log_sigma
