r"""Minimal Public Starter Baseline for `strainwave-flexspline-mechanics` 1.0 (`Carbon-JAX v3.2`).

Textbook thin-walled cylinder torsion ($K = 2\pi G R^3 t / L$, $\tau = T / (2\pi R^2 t)$) and circular ring
bending ($\epsilon \sim t \delta / R^2$) baseline (`10` outputs), trainable smooth MLP residual, and disjoint
`trust` head (`0` `SLOP_OPS`, smooth $C^\infty$, `< 1024 B` Level-4 float constants, `< 800` nodes, `±15%` OOB-finite).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import jax
import jax.numpy as jnp

CONFIG: dict[str, Any] = {
    "steps": 600,
    "learning_rate": 0.008,
    "polish_lbfgs_steps": 80,
    "train_fraction": 0.72,
    "optimizer": "adamw",
    "weight_decay": 5.0e-4,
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
            "gain": jnp.zeros((10,), dtype=jnp.float64),
            "w1": 0.05 * jax.random.normal(k1, (6, 12), dtype=jnp.float64),
            "b1": jnp.zeros((12,), dtype=jnp.float64),
            "w2": 0.03 * jax.random.normal(k2, (12, 10), dtype=jnp.float64),
            "b2": jnp.zeros((10,), dtype=jnp.float64),
        },
        "trust": {
            "tw": 0.04 * jax.random.normal(k3, (5, 10), dtype=jnp.float64),
            "tb": jnp.full((10,), -1.0, dtype=jnp.float64),
        },
    }


def forward(
    params: Mapping[str, Any],
    x_cont: jax.Array,
    x_disc: jax.Array,
    kit: Mapping[str, jax.Array],
) -> tuple[jax.Array, jax.Array]:
    p = params["physics"]
    tp = params["trust"]

    g_idx = jnp.clip(x_disc[0], 0, 2)
    steel = kit["flex_steel_table"][g_idx]
    grade = g_idx.astype(jnp.float64)
    e_mpa, nu, s_end = steel[0], steel[1], steel[2]
    g_mpa = e_mpa / (2.0 * (1.0 + nu))

    fl_v = jnp.array(
        [8.0, 6.0, 0.08, 0.2, 0.12, 0.05, 0.5, 0.0, 0.0], dtype=jnp.float64
    )
    xs = _spos(x_cont, fl_v)
    rp_s, lc_s, tw_s, tr_raw, rf_s, dc_s, tq_s, mt_s, bo_s = (xs[i] for i in range(9))
    tr_s = _spos(tr_raw, tw_s + 0.15)

    # Midpoint/half-span normalization directly from published exam_v3.json bounds
    x_mid = jnp.array(
        [38.5, 35.0, 0.465, 0.975, 1.325, 0.4, 72.5, 22.5, 12.0], dtype=jnp.float64
    )
    x_spn = jnp.array(
        [16.5, 17.0, 0.215, 0.425, 0.875, 0.22, 67.5, 22.5, 12.0], dtype=jnp.float64
    )
    zn = (x_cont - x_mid) / x_spn

    az = jnp.sqrt(zn * zn + 1e-8) - 0.5
    ood_v = 0.5 * (az + jnp.sqrt(az * az + 1e-8))
    mlp_in = jnp.stack([zn[0], zn[1], zn[4], zn[7], zn[8], grade - 1.0])

    mlp = 0.75 * jnp.tanh(jnp.tanh(mlp_in @ p["w1"] + p["b1"]) @ p["w2"] + p["b2"])
    cm = jnp.exp(2.2 * jnp.tanh((p["gain"] + mlp) / 2.2))

    # Textbook short-cylinder torsional buckling scaling ~ E * (t/R)^1.5 * t * R^2 * sqrt(R/L)
    d_eff = dc_s + bo_s * 1e-3
    rp2 = rp_s * rp_s
    tau_crit = (
        0.75
        * e_mpa
        * ((tw_s / rp_s) ** 1.5)
        * (tw_s * rp2)
        * 1e-3
        * jnp.sqrt(rp_s / lc_s)
        / (1.0 + 0.5 * d_eff / tw_s + 0.01 * mt_s)
    )
    bf = (tau_crit / tq_s + 0.05) * cm[0]

    # Textbook cylinder torsion + bending stresses and ring ovalization strain ~ t * d / R^2
    tau_wall = (tq_s * 1e3) / (2.0 * math.pi * rp2 * tw_s)
    s_cone = e_mpa * (tw_s / lc_s) * (d_eff / rp_s) * (1.0 + 0.25 / (rf_s + 0.25))
    s_tilt = (mt_s * 1e3) / (math.pi * rp2 * tw_s)
    root_vm = jnp.sqrt((s_cone + s_tilt) ** 2 + 3.0 * tau_wall * tau_wall + 1.0) * cm[1]

    eps_ring = 0.5 * tr_s * d_eff / rp2
    s_ring = 1.5 * e_mpa * eps_ring * (1.0 + 0.25 * tw_s / rf_s)
    tau_rim = 2.5 * (tq_s * 1e3) / (2.0 * math.pi * rp2 * tr_s) * (1.0 + 0.02 * bo_s)
    rim_vm = (
        jnp.sqrt(s_ring * s_ring + 3.0 * tau_rim * tau_rim + 1.0) + 0.1 * s_tilt
    ) * cm[2]

    d_vm = root_vm - rim_vm
    eq_vm = 0.5 * (root_vm + rim_vm + jnp.sqrt(d_vm * d_vm + 16.0))
    sf = (s_end / (eq_vm + 2.0)) * cm[3]

    # Series shell torsional compliance L / (2*pi*G*R^3*t) + rim mesh compliance
    c_shell = (lc_s * 1e-3) / (
        2.0 * math.pi * (g_mpa * 1e6) * ((rp_s * 1e-3) ** 3) * (tw_s * 1e-3)
    )
    c_mesh = (1.0 / (2.0e-5 * e_mpa * rp2 * tr_s)) * (1.0 + 0.02 * bo_s + 0.5 * d_eff)
    c_tot = c_shell + c_mesh
    k_tor = (1.0 / c_tot) * cm[4]
    windup_rad = tq_s * c_tot
    windup_arcmin = (windup_rad * (10800.0 / math.pi)) * cm[5]

    rad_n_base = (
        4.0 * e_mpa * lc_s * ((tw_s / rp_s) ** 3) * d_eff
        + 0.2 * (tq_s * 1e3 / rp_s)
        + 10.0
    )
    rad_n = rad_n_base * cm[6]
    ax_n = (6.0 * rad_n_base * (d_eff / lc_s) + (mt_s * 1e3 / rp_s) + 2.0) * cm[7]
    strain = (2.0 * eps_ring + 1e-5) * cm[8]
    loss_w = (1.0e-3 * rad_n_base * d_eff + 0.5 * tq_s * windup_rad + 0.02) * cm[9]

    y_pred = jnp.stack(
        [bf, root_vm, rim_vm, sf, k_tor, windup_arcmin, rad_n, ax_n, strain, loss_w]
    ).astype(jnp.float64)

    ood_all = jnp.sum(ood_v)
    t_in = jnp.stack([zn[2], zn[5], zn[6], zn[8], jnp.tanh(0.35 * ood_all)])
    raw_ls = 0.5 * jnp.log(y_pred * y_pred + 1.0e-12)
    log_scale = -1.5 + 8.0 * jnp.tanh((raw_ls + 1.5) / 8.0)
    log_sigma = (
        log_scale
        + tp["tb"]
        + jnp.tanh(t_in) @ tp["tw"]
        + jnp.log(1.0 + ood_all / (1.0 + 0.25 * ood_all))
    ).astype(jnp.float64)
    return y_pred, log_sigma
