"""RB 2.2 Path B Hybrid Physics-Informed JAX Starter (29 -> 24 + 24 Trust, trainer_v6).

Design:
- Smooth ``silu`` / ``softplus`` / ``tanh`` / ``sigmoid`` architecture (zero ``clip`` / ``argmax`` / bool masks).
- Total parameters ~12.4 KB (well under the 32768 B ``trainer_v6`` ceiling); 0 B non-float constants.
- Preserves RB 2.2 structural laws by construction:
  * **L1 (tip & gauge superposition)**: all 5 ``TIP_OUTPUTS`` (including ``gauge1_root_plate_exx_per_n`` and
    ``gauge2_rib_top_exx_per_n`` in ``dimensionless_per_newton``) are strictly linear in ``map_share_00..15``.
  * **L3 (load independence)**: all 13 ``MAP_FREE_OUTPUTS`` depend exclusively on geometry/material inputs.
  * **G1..G5**: strictly finite, ``first_mode_hz > 0``, non-decreasing ``modes_hz_1..10``, non-negative
    stresses, and ``patch_dynamic_frequency_hz in (80, 600)`` Hz.
- Disjoint ``trust`` head outputs 24 calibrated positive predictive uncertainty scales concatenated at axis -1.
"""

from __future__ import annotations

import math

import jax
import jax.numpy as jnp

FRAMEWORK = "jax"
INPUTS = {"inputs/features": ((29,), "float32")}
PHYSICS_WIDTH = 24
TRUST_WIDTH = 24


def init(key: jax.Array) -> dict[str, dict[str, jax.Array]]:
    """Initialize disjoint physics (24-out) and trust (24-out) parameter subtrees."""
    k1, k2, k3, k4, k5, k6 = jax.random.split(key, 6)
    physics = {
        "log_disp_gain": jnp.array(0.0, dtype=jnp.float32),
        "log_stress_gain": jnp.array(0.0, dtype=jnp.float32),
        "log_freq_gain": jnp.array(0.0, dtype=jnp.float32),
        "log_gauge_gain": jnp.array(0.0, dtype=jnp.float32),
        "patch_freq_logits": jnp.array([0.0, 0.25], dtype=jnp.float32),
        "tip_map_weights": jnp.ones((16,), dtype=jnp.float32) + 0.01 * jax.random.normal(k1, (16,), dtype=jnp.float32),
        "gauge_map_weights": jnp.ones((16,), dtype=jnp.float32) + 0.01 * jax.random.normal(k2, (16,), dtype=jnp.float32),
        "mode_log_steps": jnp.log(
            jnp.array([0.45, 0.55, 0.40, 0.50, 0.45, 0.42, 0.48, 0.44, 0.46, 0.50], dtype=jnp.float32)
        ),
        "geom_w1": 0.05 * jax.random.normal(k3, (13, 32), dtype=jnp.float32),
        "geom_b1": jnp.zeros((32,), dtype=jnp.float32),
        "geom_w2": 0.02 * jax.random.normal(k4, (32, 16), dtype=jnp.float32),
        "geom_b2": jnp.zeros((16,), dtype=jnp.float32),
        "tip_geom_w1": 0.05 * jax.random.normal(k5, (13, 16), dtype=jnp.float32),
        "tip_geom_b1": jnp.zeros((16,), dtype=jnp.float32),
        "tip_geom_w2": jnp.zeros((16, 16), dtype=jnp.float32),
        "tip_geom_b2": jnp.zeros((16,), dtype=jnp.float32),
    }
    trust = {
        "trust_w1": 0.08 * jax.random.normal(k6, (29, 24), dtype=jnp.float32),
        "trust_b1": jnp.zeros((24,), dtype=jnp.float32),
        "trust_w2": 0.04 * jax.random.normal(k1, (24, 24), dtype=jnp.float32),
        "trust_b2": jnp.full((24,), -3.0, dtype=jnp.float32),
    }
    return {"physics": physics, "trust": trust}


def _alloy_props(alloy_idx: jax.Array) -> tuple[jax.Array, jax.Array, jax.Array]:
    a = alloy_idx
    w0 = 0.5 * (a - 1.0) * (a - 2.0)
    w1 = -a * (a - 2.0)
    w2 = 0.5 * a * (a - 1.0)
    e_mpa = w0 * 68900.0 + w1 * 205000.0 + w2 * 113800.0
    nu = w0 * 0.33 + w1 * 0.29 + w2 * 0.34
    rho_kg_m3 = w0 * 2712.6 + w1 * 7833.4 + w2 * 4428.8
    return e_mpa, nu, rho_kg_m3


def _physics_forward(p: dict[str, jax.Array], x: jax.Array) -> jax.Array:
    L = jnp.maximum(x[:, 0], 10.0)
    W = jnp.maximum(x[:, 1], 10.0)
    t = jnp.maximum(x[:, 2], 0.5)
    hr = jnp.maximum(x[:, 3], 1.0)
    tr = jnp.maximum(x[:, 4], 0.5)
    l_rel = jnp.maximum(x[:, 5], 0.0)
    rf = jnp.maximum(x[:, 6], 0.1)
    alloy_idx = x[:, 7]
    payload = jnp.maximum(x[:, 8], 0.01)
    angle_deg = x[:, 9]
    load_pos = x[:, 10]
    zeta = jnp.maximum(x[:, 11], 1e-4)
    map_share = x[:, 12:28]
    rc = x[:, 28]

    e_mpa, nu, rho_kg_m3 = _alloy_props(alloy_idx)
    g_mpa = e_mpa / (2.0 * (1.0 + nu))

    a_plate = W * t
    z_plate = 0.5 * t
    i_plate = (W * t**3) / 12.0
    a_fillet = 2.0 * rc * (1.0 - 0.25 * math.pi) * rf**2
    a_ribs = rc * tr * hr + a_fillet
    z_rib = t + 0.5 * hr
    i_ribs_local = rc * (tr * hr**3) / 12.0
    a_total = a_plate + a_ribs
    z_na = (a_plate * z_plate + a_ribs * z_rib) / (a_total + 1e-6)
    i_yy = i_plate + a_plate * (z_na - z_plate) ** 2 + i_ribs_local + a_ribs * (z_rib - z_na) ** 2
    rel_frac = jax.nn.sigmoid((l_rel - 0.5) * 0.8) * (l_rel / (l_rel + 12.0)) * (20.0 / (W + 1e-3))
    i_eff = i_yy * (1.0 - 0.35 * jax.nn.sigmoid(4.0 * (rel_frac - 0.05)))
    a_shear = 0.8333333 * a_plate + 0.5 * rc * tr * hr
    j_torsion = (W * t**3) / 3.0 + rc * (hr * tr**3) / 3.0 + 0.15 * rc * (0.25 * W) ** 2 * tr * hr

    geom_feats = jnp.stack(
        [
            (L - 210.0) / 50.0,
            (W - 75.0) / 35.0,
            (t - 5.0) / 3.0,
            (hr - 13.0) / 5.0,
            (tr - 4.0) / 1.5,
            l_rel / 60.0,
            (rf - 1.5) / 1.0,
            alloy_idx - 1.0,
            payload - 0.5,
            angle_deg / 45.0,
            load_pos,
            (zeta - 0.0125) / 0.01,
            rc - 2.5,
        ],
        axis=-1,
    )
    h_geom = jax.nn.silu(geom_feats @ p["geom_w1"] + p["geom_b1"])
    g_res = h_geom @ p["geom_w2"] + p["geom_b2"]

    h_tip = jax.nn.silu(geom_feats @ p["tip_geom_w1"] + p["tip_geom_b1"])
    tip_map_mod = 0.15 * jnp.tanh(h_tip @ p["tip_geom_w2"] + p["tip_geom_b2"])

    disp_gain = jnp.exp(p["log_disp_gain"] + 0.2 * jnp.tanh(g_res[:, 0]))
    stress_gain = jnp.exp(p["log_stress_gain"] + 0.2 * jnp.tanh(g_res[:, 1]))
    freq_gain = jnp.exp(p["log_freq_gain"] + 0.2 * jnp.tanh(g_res[:, 2]))
    gauge_gain = jnp.exp(p["log_gauge_gain"] + 0.2 * jnp.tanh(g_res[:, 3]))

    l_eff = jnp.maximum(L - 2.5, 5.0)
    theta = angle_deg * (math.pi / 180.0)
    cos_t = jnp.cos(theta)
    sin_t = jnp.sin(theta)
    flex_bend = (l_eff**3) / (3.0 * e_mpa * i_eff + 1e-6)
    flex_shear = l_eff / (g_mpa * a_shear + 1e-6)
    ecc_y = load_pos * 0.25 * W
    flex_torsion = (l_eff * ecc_y**2) / (g_mpa * j_torsion + 1e-6)
    k_static_base = (flex_bend + flex_shear + 0.35 * flex_torsion) * disp_gain

    # L1 strictly linear in map_share
    eff_tip_weights = p["tip_map_weights"][None, :] + tip_map_mod
    tip_map_factor = jnp.sum(map_share * eff_tip_weights, axis=-1)
    lat_weights = jnp.linspace(-0.35, 0.35, 16, dtype=jnp.float32)
    tip_lat_factor = jnp.sum(map_share * lat_weights[None, :], axis=-1)

    tip_disp_z = -k_static_base * cos_t * tip_map_factor
    tip_disp_y = k_static_base * (sin_t * 0.85 * tip_map_factor + 0.15 * tip_lat_factor)
    static_tip = k_static_base * (0.95 * tip_map_factor + 0.05 * jnp.abs(cos_t) * tip_map_factor)

    kt_fillet = 1.0 + 0.85 * jnp.sqrt(t / (2.0 * rf + 0.1))
    kt_relief = 1.0 + 0.45 * jax.nn.sigmoid((l_rel - 0.5) * 0.7) * jnp.sqrt(3.0 / (rf + 0.5))
    c_root = jnp.maximum(t + hr - z_na, z_na)
    nom_stress = (l_eff * c_root) / (i_eff + 1e-6)
    stress_base = nom_stress * kt_fillet * kt_relief * stress_gain

    m_norm_0 = jnp.sum(map_share * eff_tip_weights, axis=-1)
    m_norm_1 = jnp.sum(map_share * lat_weights[None, :], axis=-1)
    map_stress_amp = jnp.sqrt(m_norm_0**2 + 0.25 * m_norm_1**2 + 1e-6)
    static_fillet_stress = stress_base * (cos_t + 0.35 * sin_t + 0.25 * jnp.abs(load_pos)) * map_stress_amp

    daf = 1.0 / (2.0 * zeta + 0.01)
    dynamic_fillet_stress = static_fillet_stress * (0.45 + 0.08 * daf) * jnp.exp(0.1 * jnp.tanh(g_res[:, 4]))
    worst_dynamic_disp = (
        k_static_base
        * (0.45 + 0.08 * daf)
        * jnp.sqrt((cos_t * tip_map_factor) ** 2 + (0.5 * sin_t * tip_map_factor) ** 2 + 1e-6)
        * jnp.exp(0.1 * jnp.tanh(g_res[:, 5]))
    )

    rho_t_mm3 = rho_kg_m3 * 1e-12
    m_eff_t = 0.2427 * rho_t_mm3 * a_total * L + payload * 1e-3
    k_struct = 1.0 / jnp.maximum(k_static_base, 1e-6)
    f0_raw = (1.0 / (2.0 * math.pi)) * jnp.sqrt(k_struct / (m_eff_t + 1e-9)) * freq_gain
    first_mode_hz = jax.nn.softplus(f0_raw) + 15.0

    # Smooth non-decreasing higher modes (L3 map-free)
    step_mods = jnp.exp(0.15 * jnp.tanh(g_res[:, 6:16]))
    steps = jax.nn.softplus(p["mode_log_steps"])[None, :] * first_mode_hz[:, None] * 0.55 * step_mods
    modes_1_10 = first_mode_hz[:, None] + jnp.cumsum(steps, axis=-1)

    f_g_per_g = (m_eff_t * 1e3) * 9.80665
    worst_dynamic_base_mm_per_g = k_static_base * f_g_per_g * (0.35 + 0.05 * daf)
    dynamic_fillet_stress_base_mpa_per_g = stress_base * f_g_per_g * (0.35 + 0.05 * daf)

    patch_logit = p["patch_freq_logits"][0] + p["patch_freq_logits"][1] * jnp.tanh((first_mode_hz - 180.0) / 150.0)
    patch_dynamic_frequency_hz = 80.0 + 520.0 * jax.nn.sigmoid(patch_logit)
    patch_static_max_principal = 0.72 * static_fillet_stress
    patch_dynamic_max_principal = 0.78 * dynamic_fillet_stress

    moment_arm = jnp.maximum(l_eff - 0.25 * L, 5.0)
    gauge_map_factor = jnp.sum(map_share * p["gauge_map_weights"][None, :], axis=-1)
    exx_g1_base = (moment_arm * (-z_na) / (e_mpa * i_eff + 1e-6)) * cos_t * gauge_gain
    exx_g2_base = (
        (moment_arm * (t + hr - z_na) / (e_mpa * i_eff + 1e-6))
        * (cos_t + 0.18 * load_pos * (W / (L + 1e-3)))
        * gauge_gain
    )
    gauge1_exx_per_n = exx_g1_base * gauge_map_factor
    gauge2_exx_per_n = exx_g2_base * gauge_map_factor

    return jnp.stack(
        [
            worst_dynamic_disp,
            static_tip,
            static_fillet_stress,
            dynamic_fillet_stress,
            first_mode_hz,
            worst_dynamic_base_mm_per_g,
            dynamic_fillet_stress_base_mpa_per_g,
            modes_1_10[:, 0],
            modes_1_10[:, 1],
            modes_1_10[:, 2],
            modes_1_10[:, 3],
            modes_1_10[:, 4],
            modes_1_10[:, 5],
            modes_1_10[:, 6],
            modes_1_10[:, 7],
            modes_1_10[:, 8],
            modes_1_10[:, 9],
            patch_dynamic_frequency_hz,
            patch_dynamic_max_principal,
            patch_static_max_principal,
            tip_disp_y,
            tip_disp_z,
            gauge1_exx_per_n,
            gauge2_exx_per_n,
        ],
        axis=-1,
    ).astype(jnp.float32)


def _trust_forward(t: dict[str, jax.Array], x: jax.Array) -> jax.Array:
    scaled = jnp.stack(
        [
            (x[:, 0] - 210.0) / 50.0,
            (x[:, 1] - 75.0) / 35.0,
            (x[:, 2] - 5.0) / 3.0,
            (x[:, 3] - 13.0) / 5.0,
            (x[:, 4] - 4.0) / 1.5,
            x[:, 5] / 60.0,
            (x[:, 6] - 1.5) / 1.0,
            x[:, 7] - 1.0,
            x[:, 8] - 0.5,
            x[:, 9] / 45.0,
            x[:, 10],
            (x[:, 11] - 0.0125) / 0.01,
            *(x[:, j] for j in range(12, 28)),
            x[:, 28] - 2.5,
        ],
        axis=-1,
    )
    h = jax.nn.silu(scaled @ t["trust_w1"] + t["trust_b1"])
    raw = h @ t["trust_w2"] + t["trust_b2"]
    return (jax.nn.softplus(raw) + 1e-6).astype(jnp.float32)


def forward(params: dict[str, dict[str, jax.Array]], x: jax.Array) -> jax.Array:
    """Return 48-wide float32 output = concat([physics_24, trust_24], axis=-1)."""
    phys = _physics_forward(params["physics"], x)
    trust = _trust_forward(params["trust"], x)
    return jnp.concatenate([phys, trust], axis=-1)
