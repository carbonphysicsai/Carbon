"""Slot 4 (`thermo-elastic-wafer-chuck-and-laser-optics 1.0`) Carbon-JAX v3.2 scoring & law-check plugin."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from carbon.jax_exam_v3.contract_v3 import ComponentSpec, ContractV3Refused

INPUT_NAMES: tuple[str, ...] = (
    "chuck_radius_mm",
    "top_dielectric_plate_mm",
    "spiral_channel_width_mm",
    "spiral_channel_height_mm",
    "total_thermal_load_w",
    "gaussian_beam_peaking_ratio",
    "coolant_flow_lpm",
    "coolant_inlet_temp_c",
    "electrostatic_clamp_voltage_v",
    "he_backside_pressure_torr",
    "k_solid_w_mk",
    "cp_j_kgk",
    "rho_kg_m3",
    "e_modulus_gpa",
    "alpha_cte_ppm_k",
    "mu_pa_s",
    "cp_fluid_j_kgk",
    "k_fluid_w_mk",
)

OUTPUT_NAMES: tuple[str, ...] = (
    "spiral_dean_pressure_drop_kpa",
    "hydraulic_pumping_power_w",
    "knudsen_he_gap_conductance_kw_m2k",
    "local_dechuck_leak_fraction",
    "tau_fast_3d_s",
    "tau_slow_3d_s",
    "boltzmann_wafer_hotspot_delta_t_c",
    "wafer_radial_pod_contrast_c",
    "surface_pv_optical_bow_um",
    "optical_rms_wavefront_nm",
    "boltzmann_rib_vonmises_mpa",
    "nanometer_flatness_safety_margin",
)

_HW_OP_CYCLES: dict[str, int] = {
    "add": 1,
    "sub": 1,
    "mul": 1,
    "neg": 1,
    "abs": 1,
    "max": 1,
    "min": 1,
    "select_n": 1,
    "div": 4,
    "rem": 4,
    "integer_pow": 3,
    "sqrt": 6,
    "rsqrt": 5,
    "exp": 8,
    "expm1": 9,
    "log": 8,
    "log1p": 9,
    "tanh": 8,
    "logistic": 8,
    "sin": 8,
    "cos": 8,
    "sinh": 10,
    "cosh": 10,
    "atan": 10,
    "atan2": 12,
    "pow": 14,
    "reduce_sum": 1,
    "reduce_max": 1,
    "reduce_min": 1,
    "reduce_prod": 2,
    "concatenate": 1,
    "dynamic_slice": 1,
    "dynamic_update_slice": 1,
    "gather": 2,
    "scatter_add": 2,
    "reshape": 0,
    "broadcast_in_dim": 0,
    "transpose": 0,
    "squeeze": 0,
    "slice": 0,
    "stop_gradient": 0,
}

_NAMED_FN_CYCLES: dict[str, int] = {
    "relu": 1,
    "relu6": 2,
    "log1mexp": 12,
    "logaddexp": 12,
    "logaddexp2": 12,
    "logit": 10,
    "xlogy": 10,
    "xlog1py": 10,
    "log_ndtr": 18,
    "i0": 20,
    "exp1": 24,
    "sici": 24,
    "poch": 24,
    "zeta": 28,
}


def _estimate_graph_hw_cycles(model: Any) -> int:
    docs = getattr(model, "graph_docs", None)
    if not docs:
        rec = getattr(model, "recipe", None)
        docs = getattr(rec, "graph_docs", None) if rec is not None else None
    if not isinstance(docs, dict) or not docs:
        return 0

    total_per_member = 0
    fwd_only = docs.get("forward_graph.json")
    doc_list = (fwd_only,) if isinstance(fwd_only, dict) else tuple(docs.values())
    for doc in doc_list:
        graphs = doc.get("graphs", {}) if isinstance(doc, dict) else {}
        for g in graphs.values():
            val_shapes: dict[int, tuple[int, ...]] = {}
            for ent in (*g.get("inputs", ()), *g.get("constants", ())):
                vid = ent.get("value")
                if isinstance(vid, int):
                    val_shapes[vid] = tuple(int(s) for s in ent.get("shape", ()))
            for node in g.get("nodes", ()):
                op = str(node.get("op", "")).replace("-", "_")
                outs = node.get("out", ())
                out_elems = 0
                for o_ent in outs:
                    shp = tuple(int(s) for s in o_ent.get("shape", ()))
                    vid = o_ent.get("value")
                    if isinstance(vid, int):
                        val_shapes[vid] = shp
                    out_elems += max(1, int(math.prod(shp))) if shp else 1
                out_elems = max(1, out_elems)
                in_ids = node.get("in", ())
                if op == "dot_general":
                    k_dim = 1
                    if len(in_ids) >= 2 and in_ids[0] in val_shapes:
                        s0 = val_shapes[in_ids[0]]
                        dims = node.get("params", {}).get("dimension_numbers")
                        if (
                            isinstance(dims, (list, tuple))
                            and len(dims) >= 1
                            and isinstance(dims[0], (list, tuple))
                            and len(dims[0]) >= 1
                            and isinstance(dims[0][0], (list, tuple))
                        ):
                            for ax in dims[0][0]:
                                if isinstance(ax, int) and 0 <= ax < len(s0):
                                    k_dim *= max(1, s0[ax])
                        elif s0:
                            k_dim = max(1, s0[-1])
                    total_per_member += out_elems * max(1, k_dim)
                elif op == "named_function":
                    fn_nm = str(node.get("params", {}).get("name", ""))
                    total_per_member += out_elems * _NAMED_FN_CYCLES.get(fn_nm, 12)
                elif op.startswith("reduce_"):
                    in_elems = (
                        max(1, int(math.prod(val_shapes[in_ids[0]])))
                        if (
                            in_ids and in_ids[0] in val_shapes and val_shapes[in_ids[0]]
                        )
                        else out_elems
                    )
                    total_per_member += in_elems * _HW_OP_CYCLES.get(op, 2)
                else:
                    total_per_member += out_elems * _HW_OP_CYCLES.get(op, 2)

    members = getattr(model, "members", None)
    n_members = (
        len(members) if isinstance(members, (list, tuple)) and len(members) > 0 else 1
    )
    return int(total_per_member * n_members)


def enforce_physics_density_and_c2_laws(
    spec: ComponentSpec,
    model: Any,
    *,
    max_hw_cycles_total: int = 12_000,
    max_c2_kink_ratio: float = 18.0,
    tau_fast_col: int = 4,
    tau_slow_col: int = 5,
) -> dict[str, float]:
    hw_cycles = _estimate_graph_hw_cycles(model)
    if hw_cycles > max_hw_cycles_total:
        raise ContractV3Refused(
            "v3_max_nodes_exceeded",
            f"hw_cycles={hw_cycles}>{max_hw_cycles_total}",
        )

    lo = np.array([b[0] for b in spec.bounds], dtype=np.float64)
    hi = np.array([b[1] for b in spec.bounds], dtype=np.float64)
    mid = 0.5 * (lo + hi)
    span = np.maximum(0.5 * (hi - lo), 1e-9)

    rng = np.random.default_rng(116)
    n_rays = 8
    n_pts = 17
    step_h = 0.02
    t_grid = (np.arange(n_pts, dtype=np.float64) - (n_pts // 2)) * step_h

    rays: list[np.ndarray] = []
    for r_i in range(n_rays):
        c_off = (
            np.zeros_like(mid) if r_i < 2 else rng.uniform(-0.45, 0.45, size=len(mid))
        )
        d_raw = rng.normal(size=len(mid))
        for d_idx in spec.disc_indices:
            c_off[d_idx] = 0.0
            d_raw[d_idx] = 0.0
        d_unit = d_raw / max(float(np.max(np.abs(d_raw))), 1e-9)
        pts = (
            mid[None, :]
            + (c_off[None, :] + t_grid[:, None] * d_unit[None, :]) * span[None, :]
        )
        for d_idx in spec.disc_indices:
            pts[:, d_idx] = round(float(lo[d_idx]))
        rays.append(pts)

    x_probe = np.concatenate(rays, axis=0).astype(spec.np_dtype)
    y_probe, _ = model.predict_batched(x_probe)
    if (
        y_probe.ndim != 2
        or y_probe.shape[1] != spec.n_outputs
        or not np.all(np.isfinite(y_probe))
    ):
        raise ContractV3Refused("law_nonfinite_or_shape", "c2_probe_nonfinite_or_shape")

    if np.any(y_probe[:, tau_fast_col] <= 0.0) or np.any(
        y_probe[:, tau_slow_col] <= y_probe[:, tau_fast_col]
    ):
        raise ContractV3Refused(
            "v3_physics_law_g3_modes_order",
            "tau_fast_3d_s_must_strictly_precede_tau_slow_3d_s",
        )

    c2_kink_max = 1.0
    if hw_cycles > 0 or hasattr(model, "recipe"):
        y_rays = y_probe.reshape(n_rays, n_pts, spec.n_outputs)
        d1 = np.abs(np.diff(y_rays, n=1, axis=1))
        d2 = np.abs(np.diff(y_rays, n=2, axis=1))
        med_d1 = np.median(d1, axis=1)
        med_d2 = np.median(d2, axis=1)
        max_d2 = np.max(d2, axis=1)
        y_scale_est = np.maximum(np.median(np.abs(y_probe), axis=0)[None, :], 1e-6)
        denom = med_d2 + 0.02 * med_d1 + 1e-6 * y_scale_est
        c2_kink_max = float(np.max(max_d2 / np.maximum(denom, 1e-12)))
        if not math.isfinite(c2_kink_max) or c2_kink_max > max_c2_kink_ratio:
            raise ContractV3Refused(
                "v3_c1_taylor_failed",
                f"c2_kink_spike_ratio={c2_kink_max:.3f}>{max_c2_kink_ratio}",
            )

    return {
        "hw_cycles_est": float(hw_cycles),
        "c2_kink_spike_max": float(c2_kink_max),
        "min_tau_mode_gap_s": float(
            np.min(y_probe[:, tau_slow_col] - y_probe[:, tau_fast_col])
        ),
    }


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
    pd_metrics = enforce_physics_density_and_c2_laws(
        spec,
        model,
        max_hw_cycles_total=12_000,
        max_c2_kink_ratio=18.0,
        tau_fast_col=4,
        tau_slow_col=5,
    )
    base = _synthetic_64(spec, x_arr if len(x_arr) >= 8 else None)
    n = len(base)

    # 1. Total thermal load sweep (15% -> 85% of span)
    b4_lo, b4_hi = spec.bounds[4]
    q_lo, q_hi = base.copy(), base.copy()
    q_lo[:, 4] = b4_lo + 0.15 * (b4_hi - b4_lo)
    q_hi[:, 4] = b4_lo + 0.85 * (b4_hi - b4_lo)

    # 2. Coolant volumetric flow sweep (15% -> 85% of span) at active load
    b6_lo, b6_hi = spec.bounds[6]
    f_lo, f_hi = base.copy(), base.copy()
    f_lo[:, 6] = b6_lo + 0.15 * (b6_hi - b6_lo)
    f_hi[:, 6] = b6_lo + 0.85 * (b6_hi - b6_lo)
    q_mid = b4_lo + 0.45 * (b4_hi - b4_lo)
    f_lo[:, 4] = np.maximum(f_lo[:, 4], q_mid)
    f_hi[:, 4] = np.maximum(f_hi[:, 4], q_mid)

    # 3. Backside Helium pressure sweep (15% -> 85% of span) at active load
    b9_lo, b9_hi = spec.bounds[9]
    p_lo, p_hi = base.copy(), base.copy()
    p_lo[:, 9] = b9_lo + 0.15 * (b9_hi - b9_lo)
    p_hi[:, 9] = b9_lo + 0.85 * (b9_hi - b9_lo)
    p_lo[:, 4] = np.maximum(p_lo[:, 4], q_mid)
    p_hi[:, 4] = np.maximum(p_hi[:, 4], q_mid)

    # 4. Electrostatic clamp voltage sweep (15% -> 85% of span)
    b8_lo, b8_hi = spec.bounds[8]
    v_lo, v_hi = base.copy(), base.copy()
    v_lo[:, 8] = b8_lo + 0.15 * (b8_hi - b8_lo)
    v_hi[:, 8] = b8_lo + 0.85 * (b8_hi - b8_lo)

    x_all = np.concatenate(
        [base, q_lo, q_hi, f_lo, f_hi, p_lo, p_hi, v_lo, v_hi],
        axis=0,
    )
    y_all, _ = model.predict_batched(x_all)
    if (
        y_all.ndim != 2
        or y_all.shape[1] != len(OUTPUT_NAMES)
        or not np.all(np.isfinite(y_all))
    ):
        raise ContractV3Refused("law_nonfinite_or_shape", "chuck10_nonfinite_or_shape")

    if np.any(y_all <= 0.0):
        raise ContractV3Refused(
            "v3_physics_law_g4_stress_negative", "chuck10_positivity_bounds"
        )
    if np.any(y_all[:, 4] >= y_all[:, 5]):
        raise ContractV3Refused(
            "v3_physics_law_g3_modes_order", "chuck10_tau_modes_order"
        )
    if np.any(y_all[:, 3] <= 0.0) or np.any(y_all[:, 3] >= 1.0):
        raise ContractV3Refused("law_passivity_violated", "chuck10_dechuck_leak_bounds")

    y_ql, y_qh = y_all[n : 2 * n], y_all[2 * n : 3 * n]
    y_fl, y_fh = y_all[3 * n : 4 * n], y_all[4 * n : 5 * n]
    y_pl, y_ph = y_all[5 * n : 6 * n], y_all[6 * n : 7 * n]
    y_vl, y_vh = y_all[7 * n : 8 * n], y_all[8 * n : 9 * n]

    if (
        np.any(y_qh[:, 6] <= y_ql[:, 6])
        or np.any(y_qh[:, 7] <= y_ql[:, 7])
        or np.any(y_qh[:, 8] <= y_ql[:, 8])
        or np.any(y_qh[:, 9] <= y_ql[:, 9])
        or np.any(y_qh[:, 11] >= y_ql[:, 11])
    ):
        raise ContractV3Refused(
            "law_passivity_violated", "chuck10_thermal_load_bow_law"
        )

    if (
        np.any(y_fh[:, 0] <= y_fl[:, 0])
        or np.any(y_fh[:, 1] <= y_fl[:, 1])
        or np.any(y_fh[:, 5] >= y_fl[:, 5])
        or np.any(y_fh[:, 6] >= y_fl[:, 6])
    ):
        raise ContractV3Refused(
            "law_passivity_violated", "chuck10_coolant_flow_hydraulic_cht_law"
        )

    if (
        np.any(y_ph[:, 2] <= y_pl[:, 2])
        or np.any(y_ph[:, 4] >= y_pl[:, 4])
        or np.any(y_ph[:, 6] >= y_pl[:, 6])
    ):
        raise ContractV3Refused(
            "law_passivity_violated", "chuck10_helium_knudsen_conductance_law"
        )

    if (
        np.any(y_vh[:, 2] <= y_vl[:, 2])
        or np.any(y_vh[:, 3] >= y_vl[:, 3])
        or np.any(y_vh[:, 6] >= y_vl[:, 6])
    ):
        raise ContractV3Refused(
            "law_passivity_violated", "chuck10_electrostatic_clamp_seal_law"
        )

    return {
        **pd_metrics,
        "min_load_bow_gain_um": float(np.min(y_qh[:, 8] - y_ql[:, 8])),
        "min_flow_dp_gain_kpa": float(np.min(y_fh[:, 0] - y_fl[:, 0])),
        "min_he_conductance_gain": float(np.min(y_ph[:, 2] - y_pl[:, 2])),
        "min_clamp_leak_reduction": float(np.min(y_vl[:, 3] - y_vh[:, 3])),
    }
