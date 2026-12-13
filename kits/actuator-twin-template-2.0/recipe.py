"""Minimal Public Starter Baseline for `coupled-actuator-nextstate-twin` 2.0 (`Carbon-JAX v3.2`).

Textbook lumped electromechanical + 2-node thermal RC + quasi-static mount reaction baseline (`d_z = 9 <= 32`):
- Uses ONLY published `kit_tensors` (`theta_nominal_mid`, `u_nominal_scales`, `channel_nominal_scales`, `unit_scales`)
- Smooth C^inf primitives, `< 1024 B` inline float constants (`0` sub-32-bit, `0` 2D inline float constants), `< 800` nodes
- Intentionally omits 2nd-order nominal `~132.4 Hz` structural modal inertia/state so physics-informed greybox twins have large headroom.
"""

from __future__ import annotations

import jax
import jax.numpy as jnp

CONFIG = {
    "steps": 135,
    "learning_rate": 0.00292,
    "polish_lbfgs_steps": 5,
    "train_fraction": 0.85,
    "optimizer": "adamw",
    "weight_decay": 2.2e-3,
    "min_lr_ratio": 0.05,
    "batch_size": 64,
}

_D_H = 3


def init(key: jax.Array, _kit: dict[str, jax.Array]) -> dict[str, dict[str, jax.Array]]:
    keys = jax.random.split(key, 12)
    s = 0.04
    return {
        "physics": {
            "w_init": s * jax.random.normal(keys[0], (17, _D_H), dtype=jnp.float64),
            "w_gate": s
            * jax.random.normal(keys[1], (_D_H + 17, _D_H), dtype=jnp.float64),
            "b_gate": jnp.full((_D_H,), -1.0, dtype=jnp.float64),
            "w_in": s * jax.random.normal(keys[2], (6, _D_H), dtype=jnp.float64),
            "w_rec": s * jax.random.normal(keys[3], (_D_H, _D_H), dtype=jnp.float64),
            "w_th_mod": s * jax.random.normal(keys[4], (11, _D_H), dtype=jnp.float64),
            "log_kt": jnp.array(-1.2, dtype=jnp.float64),
            "log_j_inv": jnp.array(1.8, dtype=jnp.float64),
            "log_damp": jnp.array(-1.5, dtype=jnp.float64),
            "w_mech": s * jax.random.normal(keys[5], (_D_H, 2), dtype=jnp.float64),
            "w_heat": jnp.full((2, 2), -2.8, dtype=jnp.float64),
            "w_cool": s * jax.random.normal(keys[6], (13, 2), dtype=jnp.float64),
            "b_cool": jnp.zeros((2,), dtype=jnp.float64),
            "w_aux": s * jax.random.normal(keys[7], (_D_H + 17, 6), dtype=jnp.float64),
        },
        "trust": {
            "trust_w": 0.02 * jax.random.normal(keys[8], (15, 11), dtype=jnp.float64),
            "trust_b": jnp.full((11,), -2.2, dtype=jnp.float64),
        },
    }


def _norm_theta(theta: jax.Array, kit: dict[str, jax.Array]) -> jax.Array:
    mid = kit["theta_nominal_mid"]
    return (theta - mid) / (jnp.abs(mid) + 1.0)


def init_state(
    params: dict[str, dict[str, jax.Array]],
    theta: jax.Array,
    obs_0: jax.Array,
    kit: dict[str, jax.Array],
) -> jax.Array:
    p = params["physics"]
    th_n = _norm_theta(theta, kit)
    ch = kit["channel_nominal_scales"]
    ob_n = jnp.stack(
        [
            obs_0[0] / ch[0],
            obs_0[1] / ch[1],
            obs_0[2] / ch[2],
            obs_0[3] / ch[3],
            obs_0[4] / ch[6],
            obs_0[5] / 10.0,
        ]
    )
    # Bias-free wrt dynamic mechanical channels (omega_0, torque_0, tip_0) so quiescent rest stays strictly 0.0!
    ob_m_dyn = jnp.stack([ob_n[1], ob_n[4], ob_n[5]])
    h0 = jnp.tanh(jnp.concatenate([th_n, ob_n]) @ p["w_init"]) * jnp.tanh(
        jnp.sum(ob_m_dyn * ob_m_dyn)
    )
    return jnp.concatenate([obs_0, h0]).astype(jnp.float64)


def step(
    params: dict[str, dict[str, jax.Array]],
    z_t: jax.Array,
    u_t: jax.Array,
    theta: jax.Array,
    kit: dict[str, jax.Array],
) -> tuple[jax.Array, jax.Array, jax.Array]:
    p = params["physics"]
    tp = params["trust"]
    dt_s = kit["unit_scales"][0]
    ch = kit["channel_nominal_scales"]
    th_n = _norm_theta(theta, kit)
    u_n = u_t / (kit["u_nominal_scales"] + 1.0)

    theta_out, omega_r, t_end, t_hous, torque_out, tip_mm = (
        z_t[0],
        z_t[1],
        z_t[2],
        z_t[3],
        z_t[4],
        z_t[5],
    )
    h_m = z_t[6:]

    # Strictly zero at quiescent rest (i_d = i_q = tau_load = omega_r = torque_out = tip_mm = 0)
    m_drive = jnp.stack(
        [
            u_n[0],
            u_n[1],
            u_n[3],
            omega_r / ch[1],
            torque_out / ch[6],
            tip_mm / 10.0,
        ]
    )
    g_ctx = jnp.concatenate([h_m, th_n, m_drive])
    gate = jax.nn.sigmoid(g_ctx @ p["w_gate"] + p["b_gate"])
    th_mod = 1.0 + 0.35 * jnp.tanh(th_n @ p["w_th_mod"])
    cand = jnp.tanh(m_drive @ p["w_in"] + h_m @ p["w_rec"]) * th_mod
    h_next = (1.0 - gate) * h_m + gate * cand

    gear = 1.0 + jax.nn.softplus(theta[6] - 1.0)
    arm_m = (50.0 + jax.nn.softplus(theta[4] - 50.0)) * dt_s
    k_mount_n_mm = 20.0 + jax.nn.softplus(theta[10] - 20.0)
    pm_scale = theta[9]
    kt_eff = (0.12 + jax.nn.softplus(p["log_kt"])) * (
        0.5 + 0.5 * jax.nn.softplus(pm_scale)
    )
    mech_corr = h_next @ p["w_mech"]

    tau_em = kt_eff * gear * u_t[1] * 0.09 + ch[6] * 0.12 * mech_corr[0]
    torque_next = 0.72 * torque_out + 0.28 * (tau_em - 0.15 * u_t[3])
    j_inv = 65.0 + 30.0 * jax.nn.softplus(p["log_j_inv"])
    damp = 0.05 + jax.nn.softplus(p["log_damp"])
    d_omega = (
        j_inv * (tau_em - 0.12 * u_t[3] - damp * omega_r * 0.02)
        + ch[1] * 4.0 * mech_corr[1]
    )
    omega_next = omega_r + dt_s * d_omega
    theta_next = theta_out + dt_s * 0.5 * (omega_r + omega_next) / gear

    # Quasi-static spring deflection (deliberately lacks 2nd-order 132.4 Hz modal velocity state)
    tip_target_mm = (torque_next / arm_m) / (k_mount_n_mm * 1000.0) * 1000.0
    tip_next_mm = 0.75 * tip_mm + 0.25 * tip_target_mm

    # 2-node thermal step + monotone Joule dissipation
    dt_cool = (u_t[2] - t_hous) / 30.0
    dt_eh = (t_end - t_hous) / 30.0
    cool_in = jnp.concatenate([th_n, jnp.stack([dt_cool, dt_eh])])
    d_cool = dt_s * (cool_in @ p["w_cool"] + p["b_cool"])
    i_sq = jnp.stack([u_n[0] * u_n[0], u_n[1] * u_n[1]])
    q_joule = 0.02 * (i_sq @ jax.nn.softplus(p["w_heat"]))
    t_end_next = t_end + d_cool[0] - 0.002 * dt_eh + q_joule[0]
    t_hous_next = (
        t_hous + d_cool[1] + 0.002 * dt_cool + 0.001 * dt_eh + 0.4 * q_joule[1]
    )

    # Auxiliary boundary sensors + 3-axis mount reaction wrench
    aux = jnp.concatenate([h_next, th_n, m_drive]) @ p["w_aux"]
    strain_ue = (tip_next_mm / (arm_m * 1000.0)) * 1.2e5 + ch[4] * 0.25 * aux[0]
    tip_acc = ((tip_next_mm - tip_mm) * 0.001) / (dt_s + 0.005) + ch[5] * 0.35 * aux[1]
    v_emf = 0.18 * omega_next + ch[7] * 0.25 * aux[2]
    fx_n = 0.10 * (u_t[0] * u_t[0] + 0.35 * u_t[1] * u_t[1]) / (
        0.2 + jax.nn.softplus(theta[1])
    ) + ch[8] * 0.1 * (aux[3] * aux[3])
    fz_n = -(torque_next / arm_m) + ch[9] * 0.20 * aux[4]
    my_nm = torque_next - 0.35 * arm_m * fz_n + ch[10] * 0.15 * aux[5]

    z_next = jnp.concatenate(
        [
            jnp.stack(
                [
                    theta_next,
                    omega_next,
                    t_end_next,
                    t_hous_next,
                    torque_next,
                    tip_next_mm,
                ]
            ),
            h_next,
        ]
    ).astype(jnp.float64)
    y_t = jnp.stack(
        [
            theta_next,
            omega_next,
            t_end_next,
            t_hous_next,
            strain_ue,
            tip_acc,
            torque_next,
            v_emf,
            fx_n,
            fz_n,
            my_nm,
        ]
    ).astype(jnp.float64)

    trust_in = jnp.concatenate([th_n, u_n])
    r2_ood = jnp.mean(th_n * th_n) + jnp.mean(u_n * u_n)
    base_ls = jnp.log(ch * 0.25 + 1e-4) + tp["trust_b"]
    floor_ls = jnp.log(ch * 0.04 + 1e-4)
    log_sigma = (
        jnp.logaddexp(jnp.tanh(trust_in) @ tp["trust_w"] + base_ls, floor_ls)
        + jnp.log1p(1.5 * r2_ood)
    ).astype(jnp.float64)
    return z_next, y_t, log_sigma
