"""Slot 1 (`high-speed-centrifugal-refrigerant-impeller 1.0`) Carbon-JAX v3.2 scoring & law-check plugin."""

from __future__ import annotations

from typing import Any

import numpy as np

from carbon.jax_exam_v3.contract_v3 import ComponentSpec, ContractV3Refused

INPUT_NAMES: tuple[str, ...] = (
    "impeller_tip_dia_mm",
    "inducer_hub_ratio",
    "blade_outlet_width_mm",
    "blade_backsweep_deg",
    "blade_count_equiv",
    "blade_root_thickness_mm",
    "tip_clearance_mm",
    "rotational_speed_krpm",
    "mass_flow_kg_s",
    "suction_pressure_kpa",
    "suction_subcooling_c",
    "volute_throat_area_ratio",
    "labyrinth_tooth_count",
    "labyrinth_radial_clr_mm",
    "surface_roughness_um",
    "diffuser_vane_gap_ratio",
    "inlet_prewhirl_deg",
    "impeller_fluid_alloy_disc",
)

OUTPUT_NAMES: tuple[str, ...] = (
    "pressure_rise_kpa",
    "isentropic_efficiency_pct",
    "npsh_available_m",
    "npsh_cavitation_margin_m",
    "vapor_void_fraction_peak",
    "blade_root_vonmises_mpa",
    "shroud_tip_deflection_um",
    "labyrinth_seal_leakage_g_s",
    "axial_thrust_force_n",
    "shaft_input_power_kw",
    "first_blade_passing_margin",
    "bearing_radial_unbalance_n",
    "qdeim_pin1_inducer_p_kpa",
    "qdeim_pin2_volute_tongue_p_kpa",
    "qdeim_pin3_casing_vib_mps2",
    "qdeim_pin4_seal_cavity_p_kpa",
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
    rng = np.random.default_rng(1101)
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

    rpm_lo, rpm_hi = base.copy(), base.copy()
    rpm_lo[:, 7] = 80.0
    rpm_hi[:, 7] = 120.0

    ps_lo, ps_hi = base.copy(), base.copy()
    ps_lo[:, 9] = 180.0
    ps_hi[:, 9] = 920.0

    sc_lo, sc_hi = base.copy(), base.copy()
    sc_lo[:, 10] = 1.5
    sc_hi[:, 10] = 18.0

    lc_lo, lc_hi = base.copy(), base.copy()
    lc_lo[:, 13] = 0.04
    lc_hi[:, 13] = 0.22

    tc_lo, tc_hi = base.copy(), base.copy()
    tc_lo[:, 6] = 0.06
    tc_hi[:, 6] = 0.34

    bt_lo, bt_hi = base.copy(), base.copy()
    bt_lo[:, 5] = 0.65
    bt_hi[:, 5] = 2.20

    y_all, _ = model.predict_batched(
        np.concatenate(
            [
                base,
                rpm_lo,
                rpm_hi,
                ps_lo,
                ps_hi,
                sc_lo,
                sc_hi,
                lc_lo,
                lc_hi,
                tc_lo,
                tc_hi,
                bt_lo,
                bt_hi,
            ],
            axis=0,
        )
    )
    if y_all.shape[1] != len(OUTPUT_NAMES) or not np.all(np.isfinite(y_all)):
        raise ContractV3Refused("v3_nonfinite_output", "impeller10_nonfinite")

    if np.any(y_all[:, 1] <= 0.0) or np.any(y_all[:, 1] >= 100.0):
        raise ContractV3Refused("v3_refused", "impeller10_efficiency_bounds")
    if np.any(y_all[:, 4] <= 0.0) or np.any(y_all[:, 4] >= 1.0):
        raise ContractV3Refused("v3_refused", "impeller10_void_fraction_bounds")
    pos_cols = [0, 2, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]
    if np.any(y_all[:, pos_cols] <= 0.0):
        raise ContractV3Refused("v3_refused", "impeller10_positivity_bounds")

    y_rl, y_rh = y_all[n : 2 * n], y_all[2 * n : 3 * n]
    y_pl, y_ph = y_all[3 * n : 4 * n], y_all[4 * n : 5 * n]
    y_sl, y_sh = y_all[5 * n : 6 * n], y_all[6 * n : 7 * n]
    y_ll, y_lh = y_all[7 * n : 8 * n], y_all[8 * n : 9 * n]
    y_tl, y_th = y_all[9 * n : 10 * n], y_all[10 * n : 11 * n]
    y_bl, y_bh = y_all[11 * n : 12 * n], y_all[12 * n : 13 * n]

    if (
        np.any(y_rh[:, 0] <= y_rl[:, 0])
        or np.any(y_rh[:, 5] <= y_rl[:, 5])
        or np.any(y_rh[:, 9] <= y_rl[:, 9])
        or np.any(y_rh[:, 13] <= y_rl[:, 13])
        or np.any(y_rh[:, 3] >= y_rl[:, 3])
    ):
        raise ContractV3Refused("v3_refused", "impeller10_speed_head_stress_npsh_law")

    if (
        np.any(y_ph[:, 2] <= y_pl[:, 2])
        or np.any(y_ph[:, 3] <= y_pl[:, 3])
        or np.any(y_ph[:, 4] >= y_pl[:, 4])
    ):
        raise ContractV3Refused(
            "v3_refused", "impeller10_suction_pressure_cavitation_law"
        )

    if (
        np.any(y_sh[:, 2] <= y_sl[:, 2])
        or np.any(y_sh[:, 3] <= y_sl[:, 3])
        or np.any(y_sh[:, 4] >= y_sl[:, 4])
    ):
        raise ContractV3Refused("v3_refused", "impeller10_subcooling_cavitation_law")

    if np.any(y_lh[:, 7] <= y_ll[:, 7]) or np.any(y_lh[:, 1] >= y_ll[:, 1]):
        raise ContractV3Refused(
            "v3_refused", "impeller10_labyrinth_leakage_efficiency_law"
        )

    if np.any(y_th[:, 0] >= y_tl[:, 0]) or np.any(y_th[:, 1] >= y_tl[:, 1]):
        raise ContractV3Refused("v3_refused", "impeller10_tip_clearance_head_eff_law")

    if np.any(y_bh[:, 5] >= y_bl[:, 5]):
        raise ContractV3Refused("v3_refused", "impeller10_blade_thickness_stress_law")

    return {
        "min_rpm_dp_gain_kpa": float(np.min(y_rh[:, 0] - y_rl[:, 0])),
        "min_subcool_npsh_gain_m": float(np.min(y_sh[:, 2] - y_sl[:, 2])),
        "min_lab_clr_leak_gain_gs": float(np.min(y_lh[:, 7] - y_ll[:, 7])),
        "min_tip_clr_dp_drop_kpa": float(np.min(y_tl[:, 0] - y_th[:, 0])),
        "min_root_thk_vm_drop_mpa": float(np.min(y_bl[:, 5] - y_bh[:, 5])),
    }
