"""Door 10 (`two-phase-microchannel-boiling-coldplate 1.0`) Carbon-JAX v3.2 scoring & law-check plugin."""

from __future__ import annotations

from typing import Any

import numpy as np

from carbon.jax_exam_v3.contract_v3 import ComponentSpec, ContractV3Refused

INPUT_NAMES: tuple[str, ...] = (
    "total_chiplet_power_w",
    "logic_power_fraction",
    "hotspot_skew_x",
    "hotspot_skew_y",
    "mass_flux_kg_m2s",
    "inlet_subcooling_c",
    "saturation_pressure_kpa",
    "channel_width_mm",
    "channel_aspect_ratio",
    "fin_wall_mm",
    "baseplate_thickness_mm",
    "tim_resistance_mm2_kw",
    "inlet_orifice_beta",
    "header_maldist_skew",
    "nucleation_roughness_um",
    "fluid_blend_index",
    "dissolved_gas_ppm",
    "spreader_class_disc",
)

OUTPUT_NAMES: tuple[str, ...] = (
    "junction_peak_temp_c",
    "junction_mean_temp_c",
    "qdeim_pin1_ne_temp_c",
    "qdeim_pin2_nw_temp_c",
    "qdeim_pin3_sw_temp_c",
    "qdeim_pin4_se_temp_c",
    "qdeim_hotspot_delta_c",
    "two_phase_total_dp_kpa",
    "exit_vapor_quality_hot_ch",
    "exit_void_fraction_p90",
    "dryout_area_fraction",
    "chf_safety_margin_ratio",
    "flow_starvation_ratio",
    "ledinegg_instability_index",
    "baseplate_dipole_x_c",
    "baseplate_quadrupole_c",
)


def extract_record(rec: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    inp = rec["inputs"]
    x = np.asarray(
        [float(inp[k]) for k in INPUT_NAMES] if isinstance(inp, dict) else inp,
        dtype=np.float64,
    )
    out = rec["outputs"]
    y = np.asarray(
        [float(out[k]) for k in OUTPUT_NAMES] if isinstance(out, dict) else out,
        dtype=np.float64,
    )
    return x, y


def _synthetic_64(spec: ComponentSpec, x_seed: np.ndarray | None = None) -> np.ndarray:
    rng = np.random.default_rng(1010)
    n = 64
    x = np.column_stack([rng.uniform(lo, hi, size=n) for lo, hi in spec.bounds]).astype(
        spec.np_dtype
    )
    for d in spec.disc_indices:
        lo, hi = spec.bounds[d]
        choices = np.arange(round(lo), round(hi) + 1, dtype=spec.np_dtype)
        x[:, d] = choices[np.arange(n) % len(choices)]
    if x_seed is not None and len(x_seed) >= 1:
        k = min(8, len(x_seed))
        x[:k] = np.asarray(x_seed[:k], dtype=spec.np_dtype)
    return x


def check_laws(spec: ComponentSpec, model: Any, x_arr: np.ndarray) -> dict[str, float]:
    base = _synthetic_64(spec, x_arr if len(x_arr) >= 8 else None)
    n = len(base)

    pw_lo, pw_hi = base.copy(), base.copy()
    pw_lo[:, 0] = 760.0
    pw_hi[:, 0] = 2140.0

    gf_lo, gf_hi = base.copy(), base.copy()
    gf_lo[:, 4] = 200.0
    gf_hi[:, 4] = 660.0

    rt_lo, rt_hi = base.copy(), base.copy()
    rt_lo[:, 11] = 5.0
    rt_hi[:, 11] = 19.5

    bt_lo, bt_hi = base.copy(), base.copy()
    bt_lo[:, 12] = 0.40
    bt_hi[:, 12] = 0.85

    y_all, _ = model.predict_batched(
        np.concatenate(
            [base, pw_lo, pw_hi, gf_lo, gf_hi, rt_lo, rt_hi, bt_lo, bt_hi], axis=0
        )
    )
    if y_all.shape[1] != len(OUTPUT_NAMES) or not np.all(np.isfinite(y_all)):
        raise ContractV3Refused("v3_nonfinite_output", "boiling10_nonfinite")

    if np.any(y_all[:, :6] <= 20.0) or np.any(y_all[:, 0] <= y_all[:, 1]):
        raise ContractV3Refused("v3_refused", "boiling10_temperature_ordering_bounds")
    if np.any(y_all[:, [6, 7, 11, 13]] <= 0.0):
        raise ContractV3Refused("v3_refused", "boiling10_positivity_bounds")
    if np.any(y_all[:, [8, 9, 10]] <= 0.0) or np.any(y_all[:, [8, 9, 10]] >= 1.0):
        raise ContractV3Refused("v3_refused", "boiling10_phase_fraction_bounds")
    if np.any(y_all[:, 12] <= 0.0) or np.any(y_all[:, 12] >= 1.08):
        raise ContractV3Refused("v3_refused", "boiling10_starvation_ratio_bounds")

    y_pl, y_ph = y_all[n : 2 * n], y_all[2 * n : 3 * n]
    y_gl, y_gh = y_all[3 * n : 4 * n], y_all[4 * n : 5 * n]
    y_rl, y_rh = y_all[5 * n : 6 * n], y_all[6 * n : 7 * n]
    y_bl, y_bh = y_all[7 * n : 8 * n], y_all[8 * n : 9 * n]

    if (
        np.any(y_ph[:, 0] <= y_pl[:, 0])
        or np.any(y_ph[:, 1] <= y_pl[:, 1])
        or np.any(y_ph[:, 8] <= y_pl[:, 8])
        or np.any(y_ph[:, 10] <= y_pl[:, 10])
        or np.any(y_ph[:, 11] >= y_pl[:, 11])
    ):
        raise ContractV3Refused("v3_refused", "boiling10_power_vaporization_chf_law")

    if (
        np.any(y_gh[:, 7] <= y_gl[:, 7])
        or np.any(y_gh[:, 11] <= y_gl[:, 11])
        or np.any(y_gh[:, 8] >= y_gl[:, 8])
    ):
        raise ContractV3Refused("v3_refused", "boiling10_mass_flux_cooling_law")

    if (
        np.any(y_rh[:, 0] <= y_rl[:, 0])
        or np.any(y_rh[:, 1] <= y_rl[:, 1])
        or np.any(y_rh[:, 6] <= y_rl[:, 6])
    ):
        raise ContractV3Refused("v3_refused", "boiling10_tim_impedance_law")

    if np.any(y_bl[:, 7] <= y_bh[:, 7]) or np.any(y_bl[:, 13] >= y_bh[:, 13]):
        raise ContractV3Refused("v3_refused", "boiling10_inlet_orifice_ledinegg_law")

    return {
        "min_power_tj_gain_c": float(np.min(y_ph[:, 0] - y_pl[:, 0])),
        "min_g_dp_gain_kpa": float(np.min(y_gh[:, 7] - y_gl[:, 7])),
        "min_orifice_ledinegg_damping": float(np.min(y_bh[:, 13] - y_bl[:, 13])),
    }
