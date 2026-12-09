"""Motor 1.11 Carbon-JAX v3 plugin: Tier 3 N=64 off-bank EM, cogging, demag & thermal laws."""

from __future__ import annotations

import math
from typing import Any

import jax
import numpy as np

from carbon.jax_exam_v3.contract_v3 import ComponentSpec, ContractV3Refused
from carbon.motor import domain
from carbon.scoring import motor111_curve_trust


def trust_derive(row: jax.Array) -> jax.Array:
    return motor111_curve_trust.derive(row[None, :], None)[0]


def score_transform(y_248: np.ndarray) -> dict[str, Any]:
    arr = np.asarray(y_248, dtype=np.float64)
    torque = arr[:, :60]
    y = arr[:, 60:120] - arr[:, 120:180]
    step = math.radians(15.0 / 60.0)
    first = (-3.0 * y[:, 0] + 4.0 * y[:, 1] - y[:, 2]) / (2.0 * step)
    last = (3.0 * y[:, -1] - 4.0 * y[:, -2] + y[:, -3]) / (2.0 * step)
    inner = (y[:, 2:] - y[:, :-2]) / (2.0 * step)
    ke = np.concatenate([first[:, None], inner, last[:, None]], axis=-1)
    emf = np.sqrt(np.mean(ke * ke, axis=-1))
    mean_t = np.mean(torque, axis=-1)
    ripple = np.max(torque, axis=-1) - np.min(torque, axis=-1)
    tail = [arr[:, idx] for idx in (241, 242, 243, 244, 245, 246, 247)]
    return {"names": motor111_curve_trust.OUTPUTS, "scalars": np.stack([mean_t, ripple, emf, emf, *tail], axis=-1), "ke_wave": ke}


def extract_record(rec: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    from scripts.dev.motor111 import train_build_111

    inp = rec["inputs"]
    x = np.asarray(inp if isinstance(inp, list) else train_build_111.input_vector_of(inp), dtype=np.float64)
    y = np.asarray(rec["outputs"] if isinstance(rec.get("outputs"), list) else train_build_111.row_of(rec), dtype=np.float64)
    return x, y


def _synthetic_motor_64(spec: ComponentSpec) -> np.ndarray:
    rng = np.random.default_rng(11101)
    rows = []
    while len(rows) < 64:
        r = [float(rng.uniform(*spec.bounds[i])) for i in range(20)]
        case8 = dict(zip(domain.INPUTS, r[:8], strict=True))
        case8["current_density_a_mm2"] = domain.NOMINAL["current_density_a_mm2"]
        case8["current_angle_deg"] = domain.NOMINAL["current_angle_deg"]
        if not domain.validity(case8):
            rows.append(r)
    return np.asarray(rows, dtype=spec.np_dtype)


def check_laws(spec: ComponentSpec, model, _x_arr: np.ndarray) -> dict[str, float]:
    base = _synthetic_motor_64(spec)
    n = len(base)
    base[:, 6] = np.clip(base[:, 6], 1.5, 15.0)
    base[:, 7] = np.clip(base[:, 7], 0.0, 40.0)

    j_up = base.copy(); j_up[:, 6] = np.minimum(1.5 * base[:, 6], 24.0)
    a_up = base.copy(); a_up[:, 7] = np.minimum(base[:, 7] + 5.0, 48.0)

    j0_a0 = base.copy(); j0_a0[:, 6] = 0.0; j0_a0[:, 7] = 0.0
    j0_a35 = base.copy(); j0_a35[:, 6] = 0.0; j0_a35[:, 7] = 35.0

    r_lo, r_hi = base.copy(), base.copy(); r_lo[:, 18] = 1000.0; r_hi[:, 18] = 4500.0
    j_lo, j_hi = base.copy(), base.copy(); j_lo[:, 6] = 2.0; j_hi[:, 6] = 16.0
    t_lo, t_hi = base.copy(), base.copy(); t_lo[:, 19] = 25.0; t_hi[:, 19] = 85.0

    batch = np.concatenate([base, j_up, a_up, j0_a0, j0_a35, r_lo, r_hi, j_lo, j_hi, t_lo, t_hi], axis=0)
    y_all, _ = model.predict_batched(batch)
    if not np.all(np.isfinite(y_all)):
        raise ContractV3Refused("v3_physics_law_motor_nonfinite")

    sl = [y_all[k * n : (k + 1) * n] for k in range(11)]
    yb, yju, yau, y0a0, y0a35, yr1, yr4, yj2, yj16, yt25, yt85 = sl
    means = np.mean(yb[:, :60], axis=1)
    if np.any(means <= 0.0):
        raise ContractV3Refused("v3_physics_law_motor_torque_nonpositive")
    if np.any(np.mean(yju[:, :60], axis=1) < means - 1e-6):
        raise ContractV3Refused("v3_physics_law_motor_j_monotonicity")
    if np.any(np.mean(yau[:, :60], axis=1) > means + 1e-6):
        raise ContractV3Refused("v3_physics_law_motor_angle_field_weakening")

    cog = float(np.max(np.abs(np.mean(y0a0[:, :60], axis=1))))
    if cog > 0.15:
        raise ContractV3Refused("v3_physics_law_motor_zero_j_torque", f"{cog:.4f}>0.15")
    ang_inv = float(np.max(np.abs(y0a0 - y0a35)))
    if ang_inv > 1e-5:
        raise ContractV3Refused("v3_physics_law_motor_zero_j_angle_invariance", f"{ang_inv:.2e}>1e-5")

    if np.any(y_all[:, 241] < y_all[:, 240] - 1e-4):
        raise ContractV3Refused("v3_physics_law_motor_demag_order")
    if np.any(yr4[:, 242] <= yr1[:, 242]):
        raise ContractV3Refused("v3_physics_law_motor_rpm_loss_monotonicity")
    if np.any(yj16[:, 243] <= yj2[:, 243]):
        raise ContractV3Refused("v3_physics_law_motor_copper_heating")

    if np.any(y_all[:, 242] < 0.0) or np.any(y_all[:, 245] < 0.0):
        raise ContractV3Refused("v3_physics_law_motor_negative_loss_or_crossing")
    housing = batch[:, 19]
    if np.any(y_all[:, 243] < housing - 1e-4) or np.any(y_all[:, 244] < housing - 1e-4):
        raise ContractV3Refused("v3_physics_law_motor_temp_below_housing")
    if np.any(y_all[:, 246] < y_all[:, 243] - 1e-6) or np.any(y_all[:, 247] < y_all[:, 244] - 1e-6):
        raise ContractV3Refused("v3_physics_law_motor_peak_below_mean")
    if np.any(yt85[:, 245] > yt25[:, 245] + 1e-4):
        raise ContractV3Refused("v3_physics_law_motor_thermal_limit_monotonicity")

    return {
        "min_mean_torque_nm": float(np.min(means)), "max_zero_j_cogging_nm": cog,
        "max_zero_j_angle_delta": ang_inv, "min_demag_margin_t": float(np.min(y_all[:, 241] - y_all[:, 240])),
        "min_rpm_loss_delta": float(np.min(yr4[:, 242] - yr1[:, 242])),
        "min_tw_minus_housing_c": float(np.min(y_all[:, 243] - housing)),
    }
