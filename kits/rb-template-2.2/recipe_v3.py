"""RB 2.2 Minimal Public Starter Kit (Carbon-JAX v3 ComponentSpec: (27, 2) -> (24, 24)).

Minimal 1D uncoupled beam baseline + tiny single-layer residual
(stripped of Steiner composite neutral-axis shift, Vlasov torsion, Peterson Kt, and deep MLPs)
while preserving exact L1 superposition, L2 convexity, L3 load-independence, and G1..G5 laws.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import jax
import jax.numpy as jnp

CONFIG: dict[str, Any] = {
    "steps": 256,
    "learning_rate": 0.002,
    "polish_lbfgs_steps": 30,
    "train_fraction": 0.85,
    "optimizer": "adamw",
    "weight_decay": 2e-3,
    "batch_size": 64,
}

_TRUST_INIT_BIAS = (
    -5.8, -5.8, -1.8, -0.8, 0.2, -4.3, -0.3,
    0.3, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3,
    -0.8, -1.3, -1.8, -5.8, -5.8, -11.3, -11.3,
)


def init(key: jax.Array, _kit: Mapping[str, jax.Array]) -> dict[str, dict[str, jax.Array]]:
    """Initialize minimal 1D beam + tiny 1-layer residual physics and disjoint trust head."""
    ks = jax.random.split(key, 6)
    physics = {
        "log_gains": jnp.zeros((6,), dtype=jnp.float32),
        "patch_logits": jnp.zeros((2,), dtype=jnp.float32),
        "tip_map_w": 0.01 * jax.random.normal(ks[0], (16,), jnp.float32),
        "lat_map_w": 0.01 * jax.random.normal(ks[1], (16,), jnp.float32),
        "gauge_map_w": 0.01 * jax.random.normal(ks[2], (16,), jnp.float32),
        "mode_steps": jnp.zeros((10,), dtype=jnp.float32),
        "res_w1": 0.02 * jax.random.normal(ks[3], (11, 6), jnp.float32),
        "res_b1": jnp.zeros((6,), jnp.float32),
        "res_w2": 0.01 * jax.random.normal(ks[4], (6, 4), jnp.float32),
    }
    trust = {
        "trust_w": 0.03 * jax.random.normal(ks[5], (29, 24), jnp.float32),
        "trust_b": jnp.full((24,), -3.0, jnp.float32),
    }
    return {"physics": physics, "trust": trust}


def forward(
    params: Mapping[str, Any],
    x_cont: jax.Array,
    x_disc: jax.Array,
    kit: Mapping[str, jax.Array],
) -> tuple[jax.Array, jax.Array]:
    """Single-case unbatched forward: (27,), (2,) -> (y_phys_24, log_sigma_24) in float32."""
    p = params["physics"]
    tp = params["trust"]

    L = 0.5 * jax.nn.softplus(2.0 * (x_cont[0] - 10.0)) + 10.0
    W = 0.5 * jax.nn.softplus(2.0 * (x_cont[1] - 10.0)) + 10.0
    t = 0.1 * jax.nn.softplus(10.0 * (x_cont[2] - 0.5)) + 0.5
    hr = 0.2 * jax.nn.softplus(5.0 * (x_cont[3] - 1.0)) + 1.0
    tr = 0.1 * jax.nn.softplus(10.0 * (x_cont[4] - 0.5)) + 0.5
    l_rel = 0.1 * jax.nn.softplus(10.0 * x_cont[5])
    rf = 0.05 * jax.nn.softplus(20.0 * (x_cont[6] - 0.1)) + 0.1
    payload = 0.01 * jax.nn.softplus(100.0 * (x_cont[7] - 0.01)) + 0.01
    angle_deg = x_cont[8]
    load_pos = x_cont[9]
    zeta = 0.001 * jax.nn.softplus(1000.0 * (x_cont[10] - 1e-4)) + 1e-4
    map_share = x_cont[11:27]

    alloy_idx = jnp.clip(x_disc[0], 0, 2)
    alloy_props = kit["alloy_table"][alloy_idx]
    e_mpa, _nu, rho_kg_m3 = alloy_props[0], alloy_props[1], alloy_props[2]
    alloy_f = x_disc[0].astype(jnp.float32)
    rc = x_disc[1].astype(jnp.float32)

    a_total = W * t + rc * tr * hr
    i_simple = (W * t**3) / 12.0 + rc * (tr * hr**3) / 12.0 + 0.12 * rc * tr * hr * (t * hr)

    pure_geom = jnp.stack([
        (L - 210.0) / 50.0, (W - 75.0) / 35.0, (t - 5.0) / 3.0, (hr - 13.0) / 5.0,
        (tr - 4.0) / 1.5, l_rel / 60.0, (rf - 1.5) / 1.0, payload - 0.5,
        angle_deg / 45.0, load_pos, rc - 2.5,
    ])
    g_res = jnp.tanh(jax.nn.silu(pure_geom @ p["res_w1"] + p["res_b1"]) @ p["res_w2"])

    disp_gain = jnp.exp(p["log_gains"][0] + 0.04 * g_res[0])
    stress_gain = jnp.exp(p["log_gains"][1] + 0.04 * g_res[1])
    freq_gain = jnp.exp(p["log_gains"][2] + 0.04 * g_res[2])
    gauge_gain = jnp.exp(p["log_gains"][3] + 0.04 * g_res[3])

    theta = angle_deg * (math.pi / 180.0)
    cos_t, sin_t = jnp.cos(theta), jnp.sin(theta)
    k_static = ((L**3) / (3.0 * e_mpa * i_simple + 1e-6)) * (1.0 + 0.03 * (l_rel / (L + 1e-3)) + 0.02 * load_pos * load_pos) * disp_gain

    tip_map = jnp.sum(map_share * jax.nn.softplus(0.55 + p["tip_map_w"]))
    lat_map = jnp.sum(map_share * (jnp.linspace(-0.25, 0.25, 16, dtype=jnp.float32) + p["lat_map_w"]))
    tip_disp_z = -k_static * cos_t * tip_map
    tip_disp_y = k_static * (0.85 * sin_t * tip_map + 0.15 * lat_map)
    static_tip = k_static * (0.95 + 0.05 * jnp.sqrt(cos_t * cos_t + 1e-6)) * tip_map

    c_half = 0.5 * (t + hr)
    stress_base = ((L * c_half) / (i_simple + 1e-6)) * (1.20 + 0.10 / (rf + 0.6) + 0.02 * (l_rel / (L + 1e-3))) * stress_gain
    map_amp = jnp.sqrt(tip_map * tip_map + 0.25 * lat_map * lat_map + 1e-6)
    static_fillet_stress = stress_base * (cos_t + 0.20 * sin_t + 0.10 * jnp.sqrt(load_pos * load_pos + 1e-4)) * map_amp

    daf = 1.0 / (2.0 * zeta + 0.01)
    dynamic_fillet_stress = static_fillet_stress * (0.45 + 0.08 * daf)
    worst_dynamic_disp = k_static * (0.45 + 0.08 * daf) * jnp.sqrt((cos_t * tip_map) ** 2 + (0.5 * sin_t * tip_map) ** 2 + 1e-6)

    m_eff_t = 0.25 * (rho_kg_m3 * 1e-12) * a_total * L + payload * 1e-3
    f0_raw = (1.0 / (2.0 * math.pi)) * jnp.sqrt((1.0 / (k_static + 1e-6)) / (m_eff_t + 1e-9)) * freq_gain
    first_mode_hz = jax.nn.softplus(f0_raw) + 15.0
    modes_1_10 = first_mode_hz + jnp.cumsum(jax.nn.softplus(-0.3 + p["mode_steps"]) * first_mode_hz)

    f_g = (m_eff_t * 1e3) * 9.80665
    worst_dynamic_base = k_static * f_g * (0.35 + 0.05 * daf) * jnp.exp(p["log_gains"][4])
    dynamic_stress_base = stress_base * f_g * (0.35 + 0.05 * daf) * jnp.exp(p["log_gains"][5])

    patch_freq = 80.0 + 520.0 * jax.nn.sigmoid(p["patch_logits"][0] + (0.25 + p["patch_logits"][1]) * jnp.tanh((first_mode_hz - 180.0) / 150.0))
    patch_stat_p = 0.72 * static_fillet_stress
    patch_dyn_p = 0.78 * dynamic_fillet_stress

    arm = 0.75 * L
    g_fac = jnp.sum(map_share * (1.0 + p["gauge_map_w"]))
    gauge1 = ((arm * (-0.5 * t) / (e_mpa * i_simple + 1e-6)) * cos_t * gauge_gain) * g_fac
    gauge2 = ((arm * (0.5 * hr) / (e_mpa * i_simple + 1e-6)) * (cos_t + 0.10 * load_pos) * gauge_gain) * g_fac

    y_phys = jnp.concatenate([
        jnp.stack([worst_dynamic_disp, static_tip, static_fillet_stress, dynamic_fillet_stress, first_mode_hz, worst_dynamic_base, dynamic_stress_base]),
        modes_1_10,
        jnp.stack([patch_freq, patch_dyn_p, patch_stat_p, tip_disp_y, tip_disp_z, gauge1, gauge2]),
    ]).astype(jnp.float32)

    trust_in = jnp.concatenate([pure_geom, jnp.stack([alloy_f - 1.0, (zeta - 0.012) / 0.01]), map_share])
    trust_offset = jnp.array([v + 3.0 for v in _TRUST_INIT_BIAS], dtype=jnp.float32)
    ood_rb = (
        jax.nn.softplus((2.55 - t) * 3.0) * 0.35
        + jax.nn.softplus((l_rel - 44.0) * 0.25) * 0.25
        + jax.nn.softplus((0.75 - rf) * 6.0) * 0.35
        + jax.nn.softplus((angle_deg - 33.0) * 0.25) * 0.25
    )
    sig_ir = jnp.exp(12.0 * jnp.tanh((trust_in @ (0.02 * tp["trust_w"]) + tp["trust_b"] + trust_offset) / 12.0))
    log_sigma = jnp.log(sig_ir + 0.025 * jnp.tanh(0.8 * ood_rb) * jnp.sqrt(y_phys * y_phys + 1e-16)).astype(jnp.float32)
    return y_phys, log_sigma
