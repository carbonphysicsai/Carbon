"""Slot 7 (`evtol-dclink-film-capacitor-ripple-thermal 1.0`) Carbon-JAX v3.2 scoring & law-check plugin."""

from __future__ import annotations

from typing import Any

import numpy as np

from carbon.jax_exam_v3.contract_v3 import ComponentSpec, ContractV3Refused

INPUT_NAMES: tuple[str, ...] = (
    "bobbin_width_mm",
    "bobbin_height_mm",
    "film_thickness_um",
    "parallel_bobbin_count",
    "busbar_cu_thickness_mm",
    "busbar_dielectric_gap_mm",
    "dc_bus_voltage_v",
    "rms_ripple_current_a",
    "switching_freq_khz",
    "harmonic_crest_factor",
    "baseplate_coolant_temp_c",
    "potting_conductivity_w_mk",
    "schoopage_contact_res_mohm",
    "metallization_sheet_ohm_sq",
    "ambient_air_delta_t_c",
    "mission_hours_log10",
    "clamp_preload_kn",
    "dclink_dielectric_bus_disc",
)

OUTPUT_NAMES: tuple[str, ...] = (
    "core_hotspot_temp_c",
    "core_to_base_delta_t_c",
    "equivalent_esr_mohm",
    "loop_esl_nh",
    "total_power_loss_w",
    "current_sharing_skew_ratio",
    "dielectric_loss_fraction",
    "peak_ripple_voltage_vpp",
    "schoopage_end_vonmises_mpa",
    "potting_interface_shear_mpa",
    "capacitance_retention_frac",
    "electrothermal_safety_margin",
    "qdeim_pin1_top_case_temp_c",
    "qdeim_pin2_bus_tab_temp_c",
    "qdeim_pin3_endcap_strain_ue",
    "qdeim_pin4_sidewall_strain_ue",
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
    rng = np.random.default_rng(2026)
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

    # 1. RMS ripple current sweep (40.0 -> 200.0 A)
    i_lo, i_hi = base.copy(), base.copy()
    i_lo[:, 7] = 40.0
    i_hi[:, 7] = 200.0

    # 2. DC bus voltage sweep (600.0 -> 1000.0 V)
    v_lo, v_hi = base.copy(), base.copy()
    v_lo[:, 6] = 600.0
    v_hi[:, 6] = 1000.0

    # 3. Busbar dielectric gap sweep (0.25 -> 1.25 mm)
    g_lo, g_hi = base.copy(), base.copy()
    g_lo[:, 5] = 0.25
    g_hi[:, 5] = 1.25

    # 4. Potting thermal conductivity sweep (0.60 -> 2.50 W/(m*K)) at active ripple
    k_lo, k_hi = base.copy(), base.copy()
    k_lo[:, 11] = 0.60
    k_hi[:, 11] = 2.50
    k_lo[:, 7] = np.maximum(k_lo[:, 7], 80.0)
    k_hi[:, 7] = np.maximum(k_hi[:, 7], 80.0)

    x_all = np.concatenate(
        [base, i_lo, i_hi, v_lo, v_hi, g_lo, g_hi, k_lo, k_hi],
        axis=0,
    )
    y_all, _ = model.predict_batched(x_all)
    if y_all.shape[1] != len(OUTPUT_NAMES) or not np.all(np.isfinite(y_all)):
        raise ContractV3Refused("v3_nonfinite_output", "dclink10_nonfinite")

    if np.any(y_all[:, 5] <= 1.0):
        raise ContractV3Refused("v3_refused", "dclink10_skew_ratio_bounds")
    if np.any(y_all[:, 6] <= 0.0) or np.any(y_all[:, 6] >= 1.0):
        raise ContractV3Refused("v3_refused", "dclink10_dielectric_frac_bounds")
    if np.any(y_all[:, 10] <= 0.0) or np.any(y_all[:, 10] > 1.0):
        raise ContractV3Refused("v3_refused", "dclink10_cap_retention_bounds")
    if np.any(y_all[:, [0, 1, 2, 3, 4, 7, 8, 9, 11, 12, 13, 14, 15]] <= 0.0):
        raise ContractV3Refused("v3_refused", "dclink10_positivity_bounds")

    y_il, y_ih = y_all[n : 2 * n], y_all[2 * n : 3 * n]
    y_vl, y_vh = y_all[3 * n : 4 * n], y_all[4 * n : 5 * n]
    y_gl, y_gh = y_all[5 * n : 6 * n], y_all[6 * n : 7 * n]
    y_kl, y_kh = y_all[7 * n : 8 * n], y_all[8 * n : 9 * n]

    if (
        np.any(y_ih[:, 0] <= y_il[:, 0])
        or np.any(y_ih[:, 1] <= y_il[:, 1])
        or np.any(y_ih[:, 4] <= y_il[:, 4])
        or np.any(y_ih[:, 7] <= y_il[:, 7])
        or np.any(y_ih[:, 8] <= y_il[:, 8])
        or np.any(y_ih[:, 13] <= y_il[:, 13])
        or np.any(y_ih[:, 11] >= y_il[:, 11])
    ):
        raise ContractV3Refused("v3_refused", "dclink10_ripple_current_heating_law")

    if (
        np.any(y_vh[:, 0] <= y_vl[:, 0])
        or np.any(y_vh[:, 4] <= y_vl[:, 4])
        or np.any(y_vh[:, 10] >= y_vl[:, 10])
        or np.any(y_vh[:, 11] >= y_vl[:, 11])
    ):
        raise ContractV3Refused("v3_refused", "dclink10_dc_voltage_dielectric_law")

    if np.any(y_gh[:, 3] <= y_gl[:, 3]) or np.any(y_gh[:, 5] <= y_gl[:, 5]):
        raise ContractV3Refused("v3_refused", "dclink10_busbar_gap_inductance_law")

    if (
        np.any(y_kh[:, 0] >= y_kl[:, 0])
        or np.any(y_kh[:, 1] >= y_kl[:, 1])
        or np.any(y_kh[:, 11] <= y_kl[:, 11])
    ):
        raise ContractV3Refused(
            "v3_refused", "dclink10_potting_conductivity_cooling_law"
        )

    return {
        "min_ripple_loss_gain_w": float(np.min(y_ih[:, 4] - y_il[:, 4])),
        "min_voltage_loss_gain_w": float(np.min(y_vh[:, 4] - y_vl[:, 4])),
        "min_gap_esl_gain_nh": float(np.min(y_gh[:, 3] - y_gl[:, 3])),
        "min_potting_cooling_gain_c": float(np.min(y_kl[:, 1] - y_kh[:, 1])),
    }
