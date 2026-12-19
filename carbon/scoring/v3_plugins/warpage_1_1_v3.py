"""Door 6 (`package-warpage-tim-mechanics 1.1`) Carbon-JAX v3.2 scoring & law-check plugin."""

from __future__ import annotations

from typing import Any

import numpy as np

from carbon.jax_exam_v3.contract_v3 import ComponentSpec, ContractV3Refused

INPUT_NAMES: tuple[str, ...] = (
    "package_side_mm",
    "die_thickness_mm",
    "substrate_thickness_mm",
    "coldplate_base_mm",
    "tim_nominal_blt_um",
    "tim_modulus_mpa",
    "tim_k_bulk_w_mk",
    "bolt_preload_n",
    "delta_t_operating_c",
    "reticle_to_hbm_skew",
    "cohesive_peel_strength_mpa",
    "bolt_frame_asymmetry_frac",
    "void_area_fraction",
    "substrate_cte_ppm_k",
    "stiffener_class_disc",
)

OUTPUT_NAMES: tuple[str, ...] = (
    "dome_bow_um",
    "saddle_twist_um",
    "blt_center_um",
    "blt_corner_min_um",
    "blt_corner_max_gap_um",
    "contact_pressure_p90_mpa",
    "delaminated_tim_area_frac",
    "tim_peak_shear_mpa",
    "tim_peak_peel_mpa",
    "die_max_principal_mpa",
    "r_tim_eff_mm2_k_w",
    "r_tim_hotspot_mm2_k_w",
    "die_temp_dipole_x_c",
    "substrate_strain_energy_mj",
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
    rng = np.random.default_rng(611)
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

    pre_lo, pre_hi = base.copy(), base.copy()
    pre_lo[:, 7] = 120.0
    pre_hi[:, 7] = spec.bounds[7][1]

    dt_lo, dt_hi = base.copy(), base.copy()
    dt_lo[:, 8] = 30.0
    dt_hi[:, 8] = 90.0

    vd_lo, vd_hi = base.copy(), base.copy()
    vd_lo[:, 12] = 0.01
    vd_hi[:, 12] = 0.30

    kt_lo, kt_hi = base.copy(), base.copy()
    kt_lo[:, 6] = 3.0
    kt_hi[:, 6] = 10.0

    y_all, _ = model.predict_batched(
        np.concatenate(
            [base, pre_lo, pre_hi, dt_lo, dt_hi, vd_lo, vd_hi, kt_lo, kt_hi], axis=0
        )
    )
    if y_all.shape[1] != len(OUTPUT_NAMES) or not np.all(np.isfinite(y_all)):
        raise ContractV3Refused("v3_nonfinite_output", "warpage11_nonfinite")

    pos_cols = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 13]
    if np.any(y_all[:, pos_cols] <= 0.0) or np.any(y_all[:, 6] >= 1.0):
        raise ContractV3Refused("v3_refused", "warpage11_positivity_or_fraction_bounds")
    if np.any(y_all[:, 11] < y_all[:, 10]):
        raise ContractV3Refused("v3_refused", "warpage11_hotspot_lt_mean_rtim")

    y_pl, y_ph = y_all[n : 2 * n], y_all[2 * n : 3 * n]
    y_tl, y_th = y_all[3 * n : 4 * n], y_all[4 * n : 5 * n]
    y_vl, y_vh = y_all[5 * n : 6 * n], y_all[6 * n : 7 * n]
    y_kl, y_kh = y_all[7 * n : 8 * n], y_all[8 * n : 9 * n]

    # Higher clamping preload increases contact pressure and lowers effective TIM impedance
    if np.any(y_ph[:, 5] <= y_pl[:, 5]) or np.any(y_ph[:, 10] >= y_pl[:, 10]):
        raise ContractV3Refused("v3_refused", "warpage11_preload_compression_law")

    # Larger thermal excursion increases dome bow, interfacial shear, die tensile stress, and strain energy
    if (
        np.any(y_th[:, 0] <= y_tl[:, 0])
        or np.any(y_th[:, 7] <= y_tl[:, 7])
        or np.any(y_th[:, 9] <= y_tl[:, 9])
        or np.any(y_th[:, 13] <= y_tl[:, 13])
    ):
        raise ContractV3Refused("v3_refused", "warpage11_thermal_excursion_law")

    # Larger void fraction increases delaminated fraction and effective/hotspot TIM impedance
    if (
        np.any(y_vh[:, 6] <= y_vl[:, 6])
        or np.any(y_vh[:, 10] <= y_vl[:, 10])
        or np.any(y_vh[:, 11] <= y_vl[:, 11])
    ):
        raise ContractV3Refused("v3_refused", "warpage11_void_degradation_law")

    # Higher bulk TIM conductivity reduces effective TIM impedance
    if np.any(y_kh[:, 10] >= y_kl[:, 10]):
        raise ContractV3Refused("v3_refused", "warpage11_tim_conductivity_law")

    return {
        "min_preload_cp_gain_mpa": float(np.min(y_ph[:, 5] - y_pl[:, 5])),
        "min_dt_bow_gain_um": float(np.min(y_th[:, 0] - y_tl[:, 0])),
        "min_void_rtim_gain": float(np.min(y_vh[:, 10] - y_vl[:, 10])),
    }
