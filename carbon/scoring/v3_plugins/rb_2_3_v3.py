"""Ribbed Bracket 2.3 (`f08-ribbed-bracket` `2.3`, Carbon-JAX v3.2 float64) pure-additive law & record plugin.

Upgrades RB 2.2 -> 2.3:
- `float64` precision (resolving `10^-6` micro-strain gauge tangents cleanly),
- `31` inputs (`0..28` RB 2.2 geometry/alloy/map/rib_count + `29: mount_moment_my_nm`, `30: mount_shear_fx_n`
  from `Actuator 2.0` `actuator_hub_wrench_in`),
- `<= 1,024 B` inline float constants (`forbid_sub32_float_consts: true`) & `±15%` OOB finiteness floors,
- Enforces full `G1..G5`, `L1` superposition, `L2` convexity, `L3` modal load- & wrench-independence,
  MIL-HDBK-5J alloy stiffness (`4130 < 6061-T6`), damping monotonicity, and off-axis hub wrench gauge authority
  using strictly registered `build_refusal_v2` `REFUSED` codes.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from carbon.jax_exam_v3.contract_v3 import ComponentSpec, ContractV3Refused

INPUT_NAMES_31: tuple[str, ...] = (
    "length_mm",
    "width_mm",
    "thickness_mm",
    "rib_height_mm",
    "rib_thickness_mm",
    "relief_length_mm",
    "fillet_radius_mm",
    "alloy_index",
    "payload_mass_kg",
    "load_angle_deg",
    "load_position_in_gap",
    "damping_ratio",
    *(f"map_share_{i:02d}" for i in range(16)),
    "rib_count",
    "mount_moment_my_nm",
    "mount_shear_fx_n",
)


def extract_record(rec: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    inp = rec["inputs"]
    x = np.asarray(
        [float(inp[k]) for k in INPUT_NAMES_31] if isinstance(inp, dict) else inp,
        dtype=np.float64,
    )
    y = np.asarray(rec["outputs"], dtype=np.float64)
    return x, y


def _synthetic_rb23_64(
    spec: ComponentSpec, x_seed: np.ndarray | None = None
) -> np.ndarray:
    rng = np.random.default_rng(2301)
    n = 64
    x = np.zeros((n, 31), dtype=np.float64)
    for c in (*range(12), 29, 30):
        lo, hi = spec.bounds[c]
        x[:, c] = rng.uniform(lo + 0.08 * (hi - lo), hi - 0.08 * (hi - lo), size=n)
    x[:, 7] = np.asarray([float(i % 3) for i in range(n)], dtype=np.float64)
    x[:, 28] = np.asarray([float(2 + (i % 2)) for i in range(n)], dtype=np.float64)
    x[:, 1] = np.maximum(x[:, 1], 56.0)
    x[:, 5] = np.minimum(x[:, 5], 0.40 * x[:, 0])
    for i in range(n):
        min_junc = min(float(x[i, 2]), float(x[i, 3]), float(x[i, 4]))
        x[i, 6] = min(float(x[i, 6]), 0.85 * min_junc)
        alpha = np.full(16, 0.30 if i % 4 == 0 else 1.0)
        if i % 8 == 0:
            alpha[[0, 1, 14, 15]] = 4.0
        w = rng.dirichlet(alpha)
        x[i, 12:28] = w / np.sum(w)
    if x_seed is not None and len(x_seed) >= 1:
        k = min(8, len(x_seed))
        x[:k] = np.asarray(x_seed[:k], dtype=np.float64)
    return x


def check_laws(spec: ComponentSpec, model: Any, x_arr: np.ndarray) -> dict[str, float]:
    rng = np.random.default_rng(23)
    base = _synthetic_rb23_64(spec, x_arr if len(x_arr) >= 64 else None)
    n = len(base)
    lam = 0.37

    b_rows, c_rows = base.copy(), base.copy()
    for i in range(n):
        mb = rng.dirichlet(np.ones(16))
        mb = mb / np.sum(mb)
        b_rows[i, 12:28] = mb
        c_rows[i, 12:28] = lam * base[i, 12:28] + (1.0 - lam) * mb

    al_rows, st_rows = base.copy(), base.copy()
    al_rows[:, 7] = 0.0  # 6061-T6 Al (E = 68.26 GPa)
    st_rows[:, 7] = 1.0  # 4130 Steel (E = 199.95 GPa)
    # Pure structural compliance comparison at zero external hub wrench
    al_rows[:, 29:31] = 0.0
    st_rows[:, 29:31] = 0.0

    dmp_lo, dmp_hi = base.copy(), base.copy()
    dmp_lo[:, 11] = 0.0055
    dmp_hi[:, 11] = 0.0195

    m_neg, m_pos = base.copy(), base.copy()
    m_neg[:, 29] = -55.0
    m_pos[:, 29] = 55.0

    fx_neg, fx_pos = base.copy(), base.copy()
    fx_neg[:, 30] = -40.0
    fx_pos[:, 30] = 40.0

    batch = np.concatenate(
        [
            base,
            b_rows,
            c_rows,
            al_rows,
            st_rows,
            dmp_lo,
            dmp_hi,
            m_neg,
            m_pos,
            fx_neg,
            fx_pos,
        ],
        axis=0,
    )
    y_all, _ = model.predict_batched(batch)
    y_arr = np.asarray(y_all, dtype=np.float64)
    if not np.all(np.isfinite(y_arr)):
        raise ContractV3Refused("v3_physics_law_g1_nonfinite")

    ya, yb, yc, y_al, y_st, y_dl, y_dh, ym_n, ym_p, yfx_n, yfx_p = [
        y_arr[k * n : (k + 1) * n] for k in range(11)
    ]

    if np.any(y_arr[:, [4, *range(7, 18)]] <= 0.0):
        raise ContractV3Refused("v3_physics_law_g2_freq_nonpositive")

    modes = y_arr[:, [4, *range(7, 17)]]
    if np.any(modes[:, 1:] < modes[:, :-1] - 1e-3 * np.abs(modes[:, :-1])):
        raise ContractV3Refused("v3_physics_law_g3_modes_order")

    if (
        np.any(y_arr[:, [0, 2, 3, 5, 6, 18, 19]] < 0.0)
        or np.any(y_al[:, 1] <= 0.0)
        or np.any(y_st[:, 1] <= 0.0)
    ):
        raise ContractV3Refused("v3_physics_law_g4_stress_negative")

    pf = y_arr[:, 17]
    if np.any((pf < 80.0 * 0.999) | (pf > 600.0 * 1.001)):
        raise ContractV3Refused("v3_physics_law_g5_patch_band")

    u = np.asarray(
        spec.law_scales if spec.law_scales is not None else np.ones(spec.n_outputs),
        dtype=np.float64,
    )
    l1_cols = [1, 20, 21, 22, 23]
    l1_err = float(
        np.max(
            np.abs(yc[:, l1_cols] - lam * ya[:, l1_cols] - (1.0 - lam) * yb[:, l1_cols])
            / u[l1_cols]
        )
    )
    if l1_err > 0.25:
        raise ContractV3Refused("v3_physics_law_l1_superposition", f"{l1_err:.4f}>0.25")

    # Hub bending moment & shear wrench must couple into root strain gauge G1 (`y[:, 22]`)
    g1_moment_shift = float(np.median(np.abs(ym_p[:, 22] - ym_n[:, 22])))
    g1_shear_shift = float(np.median(np.abs(yfx_p[:, 22] - yfx_n[:, 22])))
    if g1_moment_shift <= 1e-8 or g1_shear_shift <= 1e-9:
        raise ContractV3Refused(
            "v3_physics_law_l1_superposition",
            f"wrench_disconnected:g1_my={g1_moment_shift:.2e},g1_fx={g1_shear_shift:.2e}",
        )

    l2_cols = [0, 2, 3, 19]
    l2_over = float(
        np.max(
            (yc[:, l2_cols] - (lam * ya[:, l2_cols] + (1.0 - lam) * yb[:, l2_cols]))
            / u[l2_cols]
        )
    )
    if l2_over > 0.15:
        raise ContractV3Refused("v3_physics_law_l2_triangle", f"{l2_over:.4f}>0.15")

    l3_cols = [4, 5, 6, *range(7, 17)]
    l3_err = max(
        float(np.max(np.abs(yb[:, l3_cols] - ya[:, l3_cols]) / u[l3_cols])),
        float(np.max(np.abs(yc[:, l3_cols] - ya[:, l3_cols]) / u[l3_cols])),
        float(np.max(np.abs(ym_p[:, l3_cols] - ya[:, l3_cols]) / u[l3_cols])),
        float(np.max(np.abs(yfx_p[:, l3_cols] - ya[:, l3_cols]) / u[l3_cols])),
    )
    if l3_err > 0.25:
        raise ContractV3Refused(
            "v3_physics_law_l3_load_independence", f"{l3_err:.4f}>0.25"
        )

    if np.any(y_st[:, 1] >= y_al[:, 1]):
        raise ContractV3Refused("v3_physics_law_alloy_stiffness")

    if np.any(y_dh[:, [0, 3]] > y_dl[:, [0, 3]] + 1e-4):
        raise ContractV3Refused("v3_physics_law_damping_monotonicity")

    return {
        "l1_max_u": round(l1_err, 6),
        "l2_max_u": round(l2_over, 6),
        "l3_max_u": round(l3_err, 6),
        "g1_moment_shift_ue": round(g1_moment_shift * 1e6, 5),
        "g1_shear_shift_ue": round(g1_shear_shift * 1e6, 5),
    }
