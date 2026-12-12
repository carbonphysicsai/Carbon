r"""Minimal Public Starter Baseline for `package-warpage-tim-mechanics` 1.0 (`Carbon-JAX v3.2`).

Textbook 1D Stoney/Timoshenko bimetallic curvature + uniform Hookean bondline compression baseline
(`12` outputs), trainable smooth MLP residual, and disjoint `trust` head (`0` `SLOP_OPS`, smooth $C^\infty$,
`< 1024 B` Level-4 float constants, `< 800` nodes, `±15%` OOB-finite).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import jax
import jax.numpy as jnp

CONFIG: dict[str, Any] = {
    "steps": 380,
    "learning_rate": 0.005,
    "polish_lbfgs_steps": 40,
    "train_fraction": 0.5,
    "optimizer": "adamw",
    "weight_decay": 1.0e-3,
    "batch_size": 32,
}


def _spos(x: jax.Array, floor: jax.Array | float) -> jax.Array:
    d = x - floor
    return x + 0.5 * (jnp.sqrt(d * d + 1e-10) - d)


def init(
    key: jax.Array, _kit: Mapping[str, jax.Array]
) -> dict[str, dict[str, jax.Array]]:
    k1, k2, k3 = jax.random.split(key, 3)
    return {
        "physics": {
            "gain": jnp.zeros((12,), dtype=jnp.float64),
            "w1": 0.05 * jax.random.normal(k1, (7, 10), dtype=jnp.float64),
            "b1": jnp.zeros((10,), dtype=jnp.float64),
            "w2": 0.03 * jax.random.normal(k2, (10, 12), dtype=jnp.float64),
            "b2": jnp.zeros((12,), dtype=jnp.float64),
        },
        "trust": {
            "tw": 0.04 * jax.random.normal(k3, (5, 12), dtype=jnp.float64),
            "tb": jnp.full((12,), -1.0, dtype=jnp.float64),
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
    si_props = kit["stack_elastic_cte"][0]
    e_si, cte_si = si_props[0], si_props[2]

    fl_v = jnp.array(
        [20.0, 0.1, 0.1, 0.15, 5.0, 0.05, 0.2, 5.0, 2.0, 0.0, 4.0], dtype=jnp.float64
    )
    xs = _spos(x_cont, fl_v)
    L_s, td_s, ts_s, tcp_s, blt_s, et_s, kt_s, fb_s, dt_s, vf_s, cte_s = (
        xs[i] for i in range(11)
    )

    # Midpoint/half-span normalization directly from published exam_v3.json bounds
    x_mid = jnp.array(
        [65.0, 0.75, 1.55, 2.25, 90.0, 6.4, 6.25, 400.0, 55.0, 0.14, 14.75],
        dtype=jnp.float64,
    )
    x_spn = jnp.array(
        [20.0, 0.2, 0.65, 1.25, 60.0, 5.6, 3.75, 280.0, 30.0, 0.14, 3.75],
        dtype=jnp.float64,
    )
    zn = (x_cont - x_mid) / x_spn

    az = jnp.sqrt(zn * zn + 1e-8) - 0.5
    ood_v = 0.5 * (az + jnp.sqrt(az * az + 1e-8))

    geom_in = jnp.stack([zn[0], zn[1], zn[2], zn[3], zn[4], zn[5], zn[10]])
    mlp = 0.5 * jnp.tanh(jnp.tanh(geom_in @ p["w1"] + p["b1"]) @ p["w2"] + p["b2"])
    cm = jnp.exp(2.5 * jnp.tanh((p["gain"] + mlp) / 2.5))

    # Textbook bimetallic strip curvature kappa ~ 6*(delta_CTE * delta_T)*h / (h^2 + ...) and plate deflection
    dcte = _spos(cte_s - cte_si, 1.0) * 1e-6
    h_tot = td_s + ts_s
    kappa_b = (6.0 * dcte * dt_s * h_tot) / (h_tot * h_tot + 0.5 + 0.2 * tcp_s)
    clamp = 1.0 / (1.0 + 1.0e-3 * fb_s * (0.5 * tcp_s) * (60.0 / L_s))
    bow_raw = (16.0 * kappa_b * (L_s * L_s) * clamp) + 0.5

    # Uniform normal clamp pressure F / A and saturating Hookean TIM compression
    a_pkg = 0.5 * L_s * L_s
    p_mean_raw = (4.0 * fb_s / (a_pkg + 1.0)) * _spos(1.0 - 0.25 * vf_s, 0.25)
    comp_um = 0.5 * blt_s * (p_mean_raw / (et_s + 1.5 * p_mean_raw))
    bow_delta = 0.25 * bow_raw / (1.0 + 0.1 * et_s)
    blt_v = _spos(
        jnp.stack(
            [blt_s - comp_um + 0.5 * bow_delta, blt_s - comp_um - 0.5 * bow_delta]
        ),
        jnp.array([4.0, 3.0], dtype=jnp.float64),
    )
    blt_c_base, blt_k_base = blt_v[0], blt_v[1]

    bow_um = bow_raw * cm[0]
    bow_edge_mid = (0.75 * bow_raw) * cm[10]
    p_mean = p_mean_raw
    blt_center = blt_c_base * cm[1]
    blt_corner = blt_k_base * cm[2]
    blt_qskew = (0.1 * blt_s * vf_s + 0.003 * bow_raw + 0.1) * cm[11]

    liftoff_raw = (0.45 * vf_s * (bow_raw / (bow_raw + 50.0)) + 1.0e-4) * jnp.exp(
        1.2 * jnp.tanh(p["gain"][4])
    )
    liftoff = 0.9 * (liftoff_raw / jnp.sqrt(1.0 + liftoff_raw * liftoff_raw))
    shear_raw = 0.1 * et_s * dcte * dt_s * L_s / (blt_s * 1e-3 + 0.015) + 0.01
    shear_mpa = shear_raw * cm[5]
    peel_mpa = (0.25 * shear_raw * jnp.sqrt(et_s) * (1.0 + 0.45 * liftoff)) * cm[6]
    tensile_mpa = (
        0.3 * e_si * kappa_b * td_s + 1.0e-3 * fb_s * L_s / (tcp_s * tcp_s + 0.4) + 1.5
    ) * cm[7]

    # Textbook 1D series conduction BLT / k_bulk + pressure-dependent contact resistance
    blt_mean_um = 0.6 * blt_c_base + 0.4 * blt_k_base
    r_cont = 5.0e-6 / (1.0 + 1.5 * p_mean_raw)
    r_eff = ((blt_mean_um * 1e-6 / kt_s + r_cont) * (1.0 + 1.35 * vf_s)) * cm[8]
    r_hot = r_eff * (1.05 + (0.05 + 1.75 * vf_s) * cm[9])

    y_pred = jnp.stack(
        [
            bow_um,
            blt_center,
            blt_corner,
            p_mean,
            liftoff,
            shear_mpa,
            peel_mpa,
            tensile_mpa,
            r_eff,
            r_hot,
            bow_edge_mid,
            blt_qskew,
        ]
    ).astype(jnp.float64)

    ood_all = jnp.sum(ood_v)
    t_in = jnp.stack([zn[0], zn[3], zn[8], zn[9], jnp.tanh(0.35 * ood_all)])
    raw_ls = 0.5 * jnp.log(y_pred * y_pred + 1.0e-12)
    log_scale = -1.5 + 8.0 * jnp.tanh((raw_ls + 1.5) / 8.0)
    log_sigma = (
        log_scale
        + tp["tb"]
        + 0.75 * jnp.tanh(jnp.tanh(t_in) @ tp["tw"])
        + 0.55 * jnp.log(1.0 + 0.65 * ood_all / (1.0 + 0.3 * ood_all))
    ).astype(jnp.float64)
    return y_pred, log_sigma
