"""Public Starter Baseline for `cowos-pinfin-jet-coldplate@1.1` (`Carbon-JAX v3.2`)."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import jax
import jax.numpy as jnp

CONFIG: dict[str, Any] = {
    "steps": 260,
    "learning_rate": 0.006,
    "polish_lbfgs_steps": 26,
    "train_fraction": 0.85,
    "optimizer": "adamw",
    "weight_decay": 0.03,
}


def _spos(x: jax.Array, floor: jax.Array | float) -> jax.Array:
    d = x - floor
    return x + 0.5 * (jnp.sqrt(d * d + 1e-12) - d)


def init(
    key: jax.Array, _kit: Mapping[str, jax.Array]
) -> dict[str, dict[str, jax.Array]]:
    k1, k2, k3, k4 = jax.random.split(key, 4)
    return {
        "physics": {
            "gain": jnp.zeros((10,), dtype=jnp.float64),
            "w1": 0.04 * jax.random.normal(k1, (9, 14), dtype=jnp.float64),
            "b1": jnp.zeros((14,), dtype=jnp.float64),
            "w2": 0.03 * jax.random.normal(k2, (14, 10), dtype=jnp.float64),
            "b2": jnp.zeros((10,), dtype=jnp.float64),
            "w_pod": 0.04 * jax.random.normal(k4, (14, 8), dtype=jnp.float64),
            "b_pod": jnp.zeros((8,), dtype=jnp.float64),
        },
        "trust": {
            "tw": 0.03 * jax.random.normal(k3, (5, 18), dtype=jnp.float64),
            "tb": jnp.full((18,), -1.2, dtype=jnp.float64),
        },
    }


def forward(
    params: Mapping[str, Any],
    x_cont: jax.Array,
    _x_disc: jax.Array,
    kit: Mapping[str, jax.Array],
) -> tuple[jax.Array, jax.Array]:
    p = params["physics"]
    tp = params["trust"]
    rho, cp, kappa, mu_ref, _b = (kit["pg25_ref_props"][i] for i in range(5))
    lx_mm, ly_mm, hbm_mm2, cp_mm, k_cu, _k_si = (
        kit["cowos_footprint_mm"][i] for i in range(6)
    )

    fl_v = jnp.array(
        [10.0, 5.0, 0.2, -20.0, 0.1, 0.25, 0.4, 0.3, 0.3, 1.0e-6, 1.0, 0.1],
        dtype=jnp.float64,
    )
    xs = _spos(x_cont, fl_v)
    p_l, p_h, fl_s, t_in_c, pd_s, pp_raw, ph_s, jw_s, tb_s, rt_s, sk_s, gap_s = (
        xs[i] for i in range(12)
    )

    b_lo = jnp.array(
        [350.0, 80.0, 1.2, 25.0, 0.3, 0.65, 1.2, 0.8, 0.8, 1.5e-5, 1.0, 0.4],
        dtype=jnp.float64,
    )
    b_hi = jnp.array(
        [1400.0, 360.0, 6.0, 45.0, 0.9, 1.8, 3.8, 2.8, 2.6, 9.0e-5, 2.4, 2.2],
        dtype=jnp.float64,
    )
    zn = (x_cont - 0.5 * (b_lo + b_hi)) / (0.5 * (b_hi - b_lo))
    r2_ood = jnp.mean(zn * zn)

    a_logic = lx_mm * ly_mm * 1e-6
    a_hbm = hbm_mm2 * 1e-6
    d_m = pd_s * 1e-3
    p_m = _spos(pp_raw, pd_s + 0.15) * 1e-3
    h_m = ph_s * 1e-3
    tb_m = tb_s * 1e-3
    q_m3_s = fl_s / 60000.0

    u_duct = q_m3_s / ((cp_mm * 1e-3) * h_m * _spos((p_m - d_m) / p_m, 0.1))
    re_d = _spos(rho * u_duct * d_m / mu_ref, 5.0)
    pr = cp * mu_ref / kappa
    h_base = (
        0.3
        * jnp.sqrt(re_d)
        * (pr**0.35)
        * (kappa / d_m)
        * (1.0 + 0.5 * (math.pi * d_m * h_m) / (p_m * p_m))
        * (1.0 + 0.1 / jw_s)
    )

    geom_in = jnp.stack(
        [zn[1], zn[3], zn[4], zn[5], zn[6], zn[7], zn[8], zn[10], zn[11]]
    )
    dr_s = r2_ood - 0.45
    ood_s = jnp.exp(-5.0 * 0.5 * (dr_s + jnp.sqrt(dr_s * dr_s + 1e-4)))
    hid = jnp.tanh(geom_in @ p["w1"] + p["b1"])
    mlp = ood_s * 0.45 * jnp.tanh(hid @ p["w2"] + p["b2"])
    cm = jnp.exp(1.5 * jnp.tanh((p["gain"] + mlp) / 1.5))

    h_eff = h_base * cm[5]
    u_jet = q_m3_s / ((cp_mm * 1e-3) * (jw_s * 1e-3))
    dp_kpa = (
        0.5 * 1e-3 * rho * ((cp_mm * 1e-3 / p_m) * (u_duct * u_duct) + (u_jet * u_jet))
    ) * cm[3]
    q_flux_logic = p_l / a_logic
    m_cp = rho * q_m3_s * cp
    t_fluid_out = t_in_c + ((p_l + p_h) / m_cp) * cm[8]

    inv_h = 1.0 / (h_eff + 25.0)
    r_1d = inv_h + (tb_m / k_cu) + rt_s
    dt_m_raw = (0.5 * ((p_l + p_h) / m_cp) + q_flux_logic * r_1d) * cm[1]
    dt_pk_raw = (sk_s * q_flux_logic * (0.25 * inv_h + rt_s)) * cm[0]
    dt_hb_raw = (
        ((p_l + p_h) / m_cp)
        + (p_h / a_hbm) * (inv_h + rt_s)
        + (q_flux_logic / (1.0 + gap_s)) * inv_h
    ) * cm[2]
    dts = _spos(
        jnp.stack([dt_m_raw, dt_pk_raw, dt_hb_raw]),
        jnp.array([0.1, 0.02, 0.1], dtype=jnp.float64),
    )
    dt_logic_m, dt_peak, dt_hbm = dts[0], dts[1], dts[2]

    t_logic_mean = t_in_c + dt_logic_m
    t_logic_peak = t_logic_mean + dt_peak
    t_hbm4_max = t_in_c + dt_hbm
    dt_jet_perim = (
        ((0.5 * p_l + p_h) / m_cp) + 0.05 * sk_s * q_flux_logic * inv_h
    ) * cm[4]
    r_th_logic = (t_logic_peak - t_in_c) / p_l
    r_bleed = ((1.0 / m_cp) + (0.25 * inv_h / a_logic)) * cm[7]

    pod_8 = dt_logic_m * (
        1.5 * jnp.tanh((p["b_pod"] + ood_s * (hid @ p["w_pod"])) / 1.5)
    )
    y_head = jnp.stack(
        [
            t_logic_peak,
            t_logic_mean,
            t_hbm4_max,
            dp_kpa,
            dt_jet_perim,
            h_eff,
            r_th_logic,
            r_bleed,
            t_fluid_out,
            q_flux_logic,
        ]
    )
    y_pred = jnp.concatenate([y_head, pod_8]).astype(jnp.float64)

    t_in = jnp.stack([zn[0], zn[2], zn[9], zn[10], jnp.tanh(0.35 * r2_ood)])
    raw_ls = 0.5 * jnp.log(y_pred * y_pred + 1.0e-12)
    log_scale = -1.5 + 8.0 * jnp.tanh((raw_ls + 1.5) / 8.0)
    log_sigma = (
        log_scale + tp["tb"] + jnp.tanh(t_in) @ tp["tw"] + jnp.log(1.0 + 0.5 * r2_ood)
    ).astype(jnp.float64)
    return y_pred, log_sigma
