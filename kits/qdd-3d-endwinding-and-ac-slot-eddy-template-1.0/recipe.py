r"""Minimal Public Starter Baseline for `qdd-3d-endwinding-and-ac-slot-eddy` 1.0 (`Carbon-JAX v3.2`).

Textbook low-frequency Dowell skin/proximity scaling + 1-node overhang conduction baseline + linear
overhang/slot mode head (`18` outputs), trainable smooth MLP residual, and disjoint `trust` head
(`0` `SLOP_OPS`, smooth $C^\infty$, `< 1024 B` Level-4 float constants, `< 800` nodes, `±15%` OOB-finite).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import jax
import jax.numpy as jnp

CONFIG: dict[str, Any] = {
    "steps": 200,
    "learning_rate": 0.008,
    "polish_lbfgs_steps": 12,
    "train_fraction": 0.75,
    "optimizer": "adamw",
    "weight_decay": 0.08,
    "batch_size": 32,
}


def _spos(x: jax.Array, floor: jax.Array | float) -> jax.Array:
    d = x - floor
    return x + 0.5 * (jnp.sqrt(d * d + 1e-10) - d)


def init(
    key: jax.Array, _kit: Mapping[str, jax.Array]
) -> dict[str, dict[str, jax.Array]]:
    k1, k2, k3, k4 = jax.random.split(key, 4)
    return {
        "physics": {
            "gain": jnp.zeros((10,), dtype=jnp.float64),
            "w1": 0.06 * jax.random.normal(k1, (8, 10), dtype=jnp.float64),
            "b1": jnp.zeros((10,), dtype=jnp.float64),
            "w2": 0.03 * jax.random.normal(k2, (10, 10), dtype=jnp.float64),
            "b2": jnp.zeros((10,), dtype=jnp.float64),
            "w_mod": 0.03 * jax.random.normal(k4, (11, 8), dtype=jnp.float64),
            "b_mod": jnp.zeros((8,), dtype=jnp.float64),
        },
        "trust": {
            "tw": 0.04 * jax.random.normal(k3, (5, 18), dtype=jnp.float64),
            "tb": jnp.full((18,), -1.0, dtype=jnp.float64),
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
    rho20, alpha_cu, mu0, slots, _r_slot, _fill, _cte = (
        kit["cu_potting_consts"][i] for i in range(7)
    )

    fl_v = jnp.array(
        [4.0, 2.5, 0.15, 0.2, 1.5, 0.3, 0.02, 10.0, 0.0, 0.1, -20.0], dtype=jnp.float64
    )
    xs = _spos(x_cont, fl_v)
    ls_s, lo_s, hs_s, ws_s, lay_s, wo_s, kp_s, ff_s, pr_s, jr_s, t_hous = (
        xs[i] for i in range(11)
    )

    # Midpoint/half-span normalization directly from published exam_v3.json bounds
    x_mid = jnp.array(
        [36.0, 17.0, 1.5, 2.0, 9.0, 2.7, 1.34, 860.0, 0.15, 12.5, 57.5],
        dtype=jnp.float64,
    )
    x_spn = jnp.array(
        [24.0, 9.0, 0.9, 1.2, 5.0, 1.5, 1.26, 740.0, 0.13, 11.5, 32.5],
        dtype=jnp.float64,
    )
    zn = (x_cont - x_mid) / x_spn

    az = jnp.sqrt(zn * zn + 1e-8) - 1.0
    ood_v = 0.5 * (az + jnp.sqrt(az * az + 1e-8))

    geom_in = jnp.tanh(
        0.5 * jnp.stack([zn[0], zn[1], zn[2], zn[3], zn[4], zn[5], zn[8], zn[10]])
    )
    hid = jnp.tanh(geom_in @ p["w1"] + p["b1"])
    mlp = 0.02 * jnp.tanh(hid @ p["w2"] + p["b2"])
    cm = jnp.exp(1.5 * jnp.tanh((p["gain"] + mlp) / 1.5))

    # Textbook skin-depth ratio xi = h / delta and end-turn length L_stack + 3 * L_overhang
    rho_cu = rho20 * _spos(1.0 + alpha_cu * (t_hous + 10.0), 0.5)
    xi = (hs_s * 1e-3) * jnp.sqrt(math.pi * ff_s * mu0 / rho_cu)
    lay_m1 = lay_s * lay_s - 1.0
    k_ac_inc = (
        0.05 * lay_m1 * ((xi**2.5) / (1.0 + 0.25 * (xi**1.5))) * (1.0 + 0.25 * wo_s)
        + 0.8 * (pr_s * pr_s) * lay_m1 * jnp.sqrt(hs_s)
        + 1.0e-4
    ) * cm[0]
    k_ac = 1.0 + k_ac_inc

    vol_tot = slots * lay_s * hs_s * ws_s * (ls_s + 3.0 * lo_s) * 1e-9
    p_dc = (vol_tot * rho_cu * ((jr_s * 1e6) ** 2) + 0.02) * cm[1]
    p_ac = p_dc * (1.0 + k_ac_inc * cm[2])

    dt_slot = (
        p_ac
        * (0.15 / ((slots * ((ls_s + 1.25 * lo_s) * 1e-3) + 0.08) * (1.0 + 0.3 * kp_s)))
        + 0.02
    ) * cm[3]
    t_slot = t_hous + dt_slot
    dt_ew_eff = (
        (0.003 * p_ac * (lo_s * lo_s) / ((ls_s + 3.0 * lo_s) * (0.35 + 1.85 * kp_s)))
        + 0.05
    ) * cm[5]
    t_ew = t_slot + dt_ew_eff

    g_ax = ((0.1 + 0.35 * kp_s) * lo_s + 30.0 / ls_s) * cm[6]
    g_rad = 0.75 * ls_s
    ax_frac = 0.03 + 0.90 * (g_ax / (g_ax + g_rad))
    fringe = 0.55 + 0.44 / (1.0 + ((1.1 + 0.25 * wo_s) / ls_s) * cm[7])
    shear = (
        1.0e-2 * (0.25 + 0.35 * kp_s) * _spos(t_ew - 25.0, 2.0) * (lo_s / (lo_s + 15.0))
        + 0.05
    ) * cm[8]
    r_th_ew = (t_ew - t_hous) / (p_ac + 0.05)

    mod_raw = jnp.tanh(p["b_mod"] + jnp.tanh(0.5 * zn) @ p["w_mod"])
    endw_c0 = t_slot + (0.5 + 0.12 * mod_raw[0]) * dt_ew_eff
    harm_modes = dt_ew_eff * (0.03 * mod_raw[1:7])
    slot_crown = dt_slot * (0.03 * mod_raw[7])

    y_head = jnp.stack(
        [
            k_ac,
            p_dc,
            p_ac,
            t_slot,
            t_ew,
            dt_ew_eff,
            ax_frac,
            fringe,
            shear,
            r_th_ew,
            endw_c0,
        ]
    )
    y_pred = jnp.concatenate(
        [y_head, harm_modes, jnp.expand_dims(slot_crown, 0)]
    ).astype(jnp.float64)

    ood_all = jnp.sum(ood_v)
    t_in = jnp.stack([zn[0], zn[6], zn[7], zn[9], jnp.tanh(0.35 * ood_all)])
    scale_ref = jnp.concatenate(
        [
            y_head,
            jnp.broadcast_to(0.2 * dt_ew_eff, (6,)),
            jnp.expand_dims(0.2 * dt_slot, 0),
        ]
    )
    raw_ls = 0.30 * jnp.log(scale_ref * scale_ref + 1.0e-12)
    log_scale = -1.5 + 8.0 * jnp.tanh((raw_ls + 1.5) / 8.0)
    log_sigma = (
        log_scale
        + tp["tb"]
        + 0.75 * jnp.tanh(jnp.tanh(t_in) @ tp["tw"])
        + 0.45 * jnp.log(1.0 + 1.0 * ood_all / (1.0 + 0.2 * ood_all))
    ).astype(jnp.float64)
    return y_pred, log_sigma
