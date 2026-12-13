"""RB 2.3 Minimal Public Starter Kit (`Carbon-JAX v3.2` ComponentSpec: (29, 2) -> (24, 24) in `float64`).

Minimal 1D uncoupled cantilever beam + linear hub-wrench superposition + tiny 1-layer residual
(`<= 1,024 B` Level-4 lowered `float64` constants, `0` sub-32 float constants, `±15%` OOB safe)
preserving exact L1 superposition, L2 convexity, L3 modal load/wrench independence, and G1..G5 laws,
with a generic radial OOD self-trust term over all 31 normalized inputs.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import jax
import jax.numpy as jnp

CONFIG: dict[str, Any] = {
    "steps": 120,
    "learning_rate": 0.00198,
    "polish_lbfgs_steps": 3,
    "train_fraction": 0.85,
    "optimizer": "adamw",
    "weight_decay": 2e-3,
    "batch_size": 64,
}


def init(
    key: jax.Array, _kit: Mapping[str, jax.Array]
) -> dict[str, dict[str, jax.Array]]:
    """Initialize minimal 1D beam + linear wrench superposition baseline and disjoint trust head in float64."""
    shapes = (
        ("gauge_map_w", (16,)),
        ("lat_map_w", (16,)),
        ("log_gains", (8,)),
        ("mode_steps", (10,)),
        ("patch_logits", (2,)),
        ("res_b1", (6,)),
        ("res_w1", (9, 6)),
        ("res_w2", (6, 4)),
        ("tip_map_w", (16,)),
    )
    ks = jax.random.split(key, len(shapes) + 2)
    physics = {
        name: 0.05 * jax.random.normal(ks[i], shp, dtype=jnp.float64)
        for i, (name, shp) in enumerate(shapes)
    }
    trust = {
        "trust_b": jnp.full((24,), -3.0, dtype=jnp.float64),
        "trust_w": jnp.zeros((31, 24), dtype=jnp.float64),
    }
    return {"physics": physics, "trust": trust}


def forward(
    params: Mapping[str, Any],
    x_cont: jax.Array,
    x_disc: jax.Array,
    kit: Mapping[str, jax.Array],
) -> tuple[jax.Array, jax.Array]:
    """Single-case unbatched forward: (29,), (2,) -> (y_phys_24, log_sigma_24) in float64."""
    p = params["physics"]
    tp = params["trust"]

    c = jnp.array(
        [0.5, 1.0, 2.0, 12.0, 1e-6, 0.25, 0.35, 0.04, 0.08, 0.45], dtype=jnp.float64
    )
    half, one, two, twelve, eps6, qtr, c35, c04, c08, c45 = (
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
    )

    fl9 = jnp.array(
        [20.0, 10.0, 0.5, 1.0, 0.5, 0.0, 0.1, 0.005, 5e-4], dtype=jnp.float64
    )
    sc9 = jnp.array(
        [0.5, 0.5, 0.1, 0.2, 0.1, 0.1, 0.05, 0.01, 0.001], dtype=jnp.float64
    )
    x9 = jnp.concatenate([x_cont[:8], x_cont[10:11]])
    g9 = fl9 + sc9 * jax.nn.softplus((x9 - fl9) / sc9)
    L, W, t, hr, tr, l_rel, rf, payload, zeta = (
        g9[0],
        g9[1],
        g9[2],
        g9[3],
        g9[4],
        g9[5],
        g9[6],
        g9[7],
        g9[8],
    )
    angle_deg, load_pos = x_cont[8], x_cont[9]
    map_share = x_cont[11:27]
    mount_my, mount_fx = x_cont[27], x_cont[28]

    alloy_idx = jnp.clip(x_disc[0], 0, 2)
    alloy_props = kit["alloy_table"][alloy_idx]
    e_mpa, rho_kg_m3 = alloy_props[0], alloy_props[2]
    alloy_f = x_disc[0].astype(jnp.float64)
    rc = x_disc[1].astype(jnp.float64)

    a_total = W * t + rc * tr * hr
    i_simple = (
        (W * t**3) / twelve
        + rc * (tr * hr**3) / twelve
        + 0.12 * rc * tr * hr * (t * hr)
    )

    # Modal/geometry-only features (strictly independent of map_share, angle, load_pos, zeta, and hub wrench for L3!)
    mu9 = jnp.array(
        [210.0, 75.0, 5.0, 13.0, 4.0, 0.0, 1.5, 0.5, 2.5], dtype=jnp.float64
    )
    inv9 = jnp.array(
        [0.02, 1.0 / 35.0, 1.0 / 3.0, 0.2, 2.0 / 3.0, 1.0 / 60.0, 1.0, 1.0, 1.0],
        dtype=jnp.float64,
    )
    modal_geom = (jnp.concatenate([g9[:8], rc[None]]) - mu9) * inv9
    h_pre = modal_geom @ p["res_w1"] + p["res_b1"]
    g_res = c08 * jnp.tanh(
        (h_pre * half * (one + jnp.tanh(half * h_pre))) @ p["res_w2"]
    )

    gains4 = jnp.exp(2.5 * jnp.tanh((p["log_gains"][:4] + c04 * g_res) / 2.5))
    disp_gain, stress_gain, freq_gain, gauge_gain = (
        gains4[0],
        gains4[1],
        gains4[2],
        gains4[3],
    )
    gains_tail = jnp.exp(2.5 * jnp.tanh(p["log_gains"][4:] / 2.5))

    theta = angle_deg * (math.pi / 180.0)
    cos_t, sin_t = jnp.cos(theta), jnp.sin(theta)
    rel_l = l_rel / (L + 1e-3)
    k_beam = (
        ((L**3) / (3.0 * e_mpa * i_simple + eps6)) * (one + 0.03 * rel_l) * disp_gain
    )
    k_static = k_beam * (one + 0.02 * load_pos * load_pos)

    w_my = (5.0 / 13.0) * mount_my
    w_fx = mount_fx / 180.0
    t_hr = t + hr
    z_ecc = t_hr + 16.0
    m_hub = w_my + 0.65 * z_ecc * w_fx
    wrench_bend = ((1.5 * w_my + 0.32 * z_ecc * w_fx) / (L + one)) * gains_tail[2]

    sp_map_mode = jax.nn.softplus(
        jnp.concatenate([c45 + p["tip_map_w"], -0.3 + p["mode_steps"]])
    )
    tip_map = jnp.sum(map_share * (qtr + sp_map_mode[:16]))
    lat_lin = 0.20 * (two * jax.lax.iota(jnp.float64, 16) / 15.0 - one)
    lat_map = jnp.sum(map_share * (lat_lin + 0.20 * jnp.tanh(p["lat_map_w"])))
    tip_disp_z = -k_static * (cos_t * tip_map + wrench_bend)
    tip_disp_y = k_static * (0.85 * sin_t * tip_map + c04 * lat_map)
    static_tip = -cos_t * tip_disp_z + sin_t * tip_disp_y

    c_half = half * t_hr
    stress_base = (
        ((L * c_half) / (i_simple + eps6))
        * (1.20 + 0.10 / (rf + 0.6) + 0.02 * rel_l)
        * stress_gain
    )
    load_z_eff = cos_t * tip_map + wrench_bend
    load_y_eff = (0.75 * sin_t + c08 * load_pos) * tip_map + 0.20 * lat_map
    load_amp = jnp.sqrt(load_z_eff * load_z_eff + c35 * load_y_eff * load_y_eff + 1e-10)
    static_fillet_stress = stress_base * load_amp

    daf = one / (two * zeta + 0.01)
    dyn_fac = c45 + c08 * daf
    dynamic_fillet_stress = static_fillet_stress * dyn_fac
    worst_dynamic_disp = k_static * dyn_fac * load_amp

    m_eff_t = qtr * (rho_kg_m3 * 1e-12) * a_total * L + payload * 1e-3
    f0_raw = (
        (1.0 / (2.0 * math.pi))
        * jnp.sqrt((one / (k_beam + eps6)) / (m_eff_t + 1e-9))
        * freq_gain
    )
    first_mode_hz = jax.nn.softplus(f0_raw) + 15.0
    modes_1_10 = first_mode_hz + jnp.cumsum(sp_map_mode[16:] * first_mode_hz)

    f_g = m_eff_t * 9806.65
    base_fac = f_g * (c35 + 0.05 * daf)
    worst_dynamic_base = k_beam * base_fac * gains_tail[0]
    dynamic_stress_base = stress_base * base_fac * gains_tail[1]

    pf_z = (
        p["patch_logits"][0]
        + (qtr + p["patch_logits"][1]) * jnp.tanh((first_mode_hz - 180.0) / 150.0)
        + c04 * jnp.tanh(0.05 * m_hub)
    )
    patch_freq = 80.0 + 520.0 * half * (one + jnp.tanh(half * pf_z))
    patch_stat_p = 0.40 * static_fillet_stress
    patch_dyn_p = 0.78 * dynamic_fillet_stress

    g_fac = jnp.sum(map_share * (one + p["gauge_map_w"]))
    m_root_eff = 0.75 * L * cos_t * g_fac + m_hub * gains_tail[2]
    eps_axial = (w_fx * gains_tail[3]) / (e_mpa * a_total + one)
    inv_ei = gauge_gain / (e_mpa * i_simple + eps6)
    gauge1 = m_root_eff * (-half * t) * inv_ei + eps_axial
    gauge2 = m_root_eff * (half * hr) * (one + c08 * load_pos) * inv_ei + eps_axial

    y_phys = jnp.concatenate(
        [
            jnp.stack(
                [
                    worst_dynamic_disp,
                    static_tip,
                    static_fillet_stress,
                    dynamic_fillet_stress,
                    first_mode_hz,
                    worst_dynamic_base,
                    dynamic_stress_base,
                ]
            ),
            modes_1_10,
            jnp.stack(
                [
                    patch_freq,
                    patch_dyn_p,
                    patch_stat_p,
                    tip_disp_y,
                    tip_disp_z,
                    gauge1,
                    gauge2,
                ]
            ),
        ]
    ).astype(jnp.float64)

    # Generic radial OOD self-trust term over all 31 normalized inputs (public bounds midpoints & half-spans)
    other_n = (
        jnp.stack([alloy_f, angle_deg, load_pos, zeta, mount_my, mount_fx])
        - jnp.array([1.0, 22.5, 0.0, 0.0125, 0.0, 0.0], dtype=jnp.float64)
    ) * jnp.array(
        [1.0, 1.0 / 22.5, 1.0, 1.0 / 0.0075, 1.0 / 65.0, 1.0 / 45.0],
        dtype=jnp.float64,
    )
    trust_in = jnp.concatenate([modal_geom, other_n, (map_share - 0.0625) * 4.0])
    r2_ood = jnp.mean(trust_in * trust_in)
    y_scale = jnp.sqrt(y_phys * y_phys + 1e-16)
    raw_ls = (
        jnp.log(y_scale)
        + jnp.tanh(trust_in) @ (0.15 * tp["trust_w"])
        + tp["trust_b"]
        + 1.35
    )
    log_sigma = (twelve * jnp.tanh(raw_ls / twelve) + c35 * jnp.log1p(r2_ood)).astype(
        jnp.float64
    )
    return y_phys, log_sigma
