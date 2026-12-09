"""RB 2.2 Carbon-JAX v3 plugin: Tier 3 N=64 off-bank G1-G5, L1, L2, L3, alloy & damping laws."""

from __future__ import annotations

from typing import Any

import numpy as np

from carbon.jax_exam_v3.contract_v3 import ComponentSpec, ContractV3Refused
from carbon.scoring import f08_22_pool


def extract_record(rec: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    inp = rec["inputs"]
    x = np.asarray([float(inp[k]) for k in f08_22_pool.input_names()] if isinstance(inp, dict) else inp, dtype=np.float32)
    if "outputs" in rec and isinstance(rec["outputs"], list):
        y = np.asarray(rec["outputs"], dtype=np.float32)
    else:
        truths = f08_22_pool.truths_from_record(rec)
        y = np.asarray([truths[k] for k in f08_22_pool.graded_outputs()], dtype=np.float32)
    return x, y


def _synthetic_rb_64(spec: ComponentSpec, x_seed: np.ndarray | None = None) -> np.ndarray:
    rng = np.random.default_rng(2201)
    n = 64
    x = np.zeros((n, 29), dtype=spec.np_dtype)
    for c in range(12):
        lo, hi = spec.bounds[c]
        x[:, c] = rng.uniform(lo, hi, size=n).astype(spec.np_dtype)
    x[:, 7] = np.asarray([i % 3 for i in range(n)], dtype=spec.np_dtype)
    x[:, 28] = np.asarray([2 + (i % 2) for i in range(n)], dtype=spec.np_dtype)
    for i in range(n):
        alpha = np.full(16, 0.25 if i % 4 == 0 else 1.0)
        if i % 8 == 0:
            alpha[[0, 1, 14, 15]] = 4.0
        w = rng.dirichlet(alpha)
        x[i, 12:28] = (w / np.sum(w)).astype(spec.np_dtype)
    if x_seed is not None and len(x_seed) >= 1:
        x[: min(8, len(x_seed))] = np.asarray(x_seed[: min(8, len(x_seed))], dtype=spec.np_dtype)
    return x


def check_laws(spec: ComponentSpec, model, x_arr: np.ndarray) -> dict[str, float]:
    rng = np.random.default_rng(22)
    base = _synthetic_rb_64(spec, x_arr if len(x_arr) >= 64 else None)
    n = len(base)
    lam = 0.37
    b_rows, c_rows = base.copy(), base.copy()
    for i in range(n):
        mb = rng.dirichlet(np.ones(16)).astype(spec.np_dtype)
        b_rows[i, 12:28] = mb
        c_rows[i, 12:28] = lam * base[i, 12:28] + (1.0 - lam) * mb

    al_rows, st_rows = base.copy(), base.copy()
    al_rows[:, 7] = 0.0  # 6061-T6 Al
    st_rows[:, 7] = 1.0  # 4130 normalized steel

    dmp_lo, dmp_hi = base.copy(), base.copy()
    dmp_lo[:, 11] = 0.005
    dmp_hi[:, 11] = 0.020

    y_all, _ = model.predict_batched(np.concatenate([base, b_rows, c_rows, al_rows, st_rows, dmp_lo, dmp_hi], axis=0))
    if not np.all(np.isfinite(y_all)):
        raise ContractV3Refused("v3_physics_law_g1_nonfinite")
    ya, yb, yc = y_all[:n], y_all[n : 2 * n], y_all[2 * n : 3 * n]
    y_al, y_st = y_all[3 * n : 4 * n], y_all[4 * n : 5 * n]
    y_dl, y_dh = y_all[5 * n : 6 * n], y_all[6 * n : 7 * n]

    if np.any(y_all[:, [4, *range(7, 18)]] <= 0.0):
        raise ContractV3Refused("v3_physics_law_g2_freq_nonpositive")
    modes = y_all[:, [4, *range(7, 17)]]
    if np.any(modes[:, 1:] < modes[:, :-1] - 1e-3 * np.abs(modes[:, :-1])):
        raise ContractV3Refused("v3_physics_law_g3_modes_order")
    if np.any(y_all[:, [2, 3, 6, 18, 19]] < 0.0):
        raise ContractV3Refused("v3_physics_law_g4_stress_negative")
    pf = y_all[:, 17]
    if np.any((pf < 80.0 * 0.999) | (pf > 600.0 * 1.001)):
        raise ContractV3Refused("v3_physics_law_g5_patch_band")

    u = np.asarray(spec.law_scales if spec.law_scales is not None else np.ones(spec.n_outputs), dtype=np.float64)
    l1_cols = [1, 20, 21, 22, 23]
    l1_err = float(np.max(np.abs(yc[:, l1_cols] - lam * ya[:, l1_cols] - (1.0 - lam) * yb[:, l1_cols]) / u[l1_cols]))
    if l1_err > 0.25:
        raise ContractV3Refused("v3_physics_law_l1_superposition", f"{l1_err:.4f}>0.25")

    l2_cols = [0, 2, 3, 19]
    l2_over = float(np.max((yc[:, l2_cols] - (lam * ya[:, l2_cols] + (1.0 - lam) * yb[:, l2_cols])) / u[l2_cols]))
    if l2_over > 0.15:
        raise ContractV3Refused("v3_physics_law_l2_triangle", f"{l2_over:.4f}>0.15")

    l3_cols = [4, 5, 6, *range(7, 17)]
    l3_err = max(
        float(np.max(np.abs(yb[:, l3_cols] - ya[:, l3_cols]) / u[l3_cols])),
        float(np.max(np.abs(yc[:, l3_cols] - ya[:, l3_cols]) / u[l3_cols])),
    )
    if l3_err > 0.25:
        raise ContractV3Refused("v3_physics_law_l3_load_independence", f"{l3_err:.4f}>0.25")

    if np.any(y_st[:, 1] >= y_al[:, 1]):
        raise ContractV3Refused("v3_physics_law_alloy_stiffness")
    if np.any(y_dh[:, [0, 3]] > y_dl[:, [0, 3]] + 1e-4):
        raise ContractV3Refused("v3_physics_law_damping_monotonicity")

    return {"l1_max_u": l1_err, "l2_max_u": l2_over, "l3_max_u": l3_err, "g5_patch_hz_min": float(np.min(pf)), "g5_patch_hz_max": float(np.max(pf))}
