"""Motor 1.12 Carbon-JAX v3 plugin: Tier 3 N=64 off-bank EM, AC slot eddy, 3D end-winding, fringing & demag laws."""

from __future__ import annotations

import math
from typing import Any

import jax
import numpy as np
from carbon.jax_exam_v3.contract_v3 import ComponentSpec, ContractV3Refused
from carbon.motor import domain
from carbon.scoring import motor112_curve_trust

INPUT_NAMES: tuple[str, ...] = (
    "magnet_mm",
    "embrace",
    "airgap_mm",
    "slot_open_deg",
    "tooth_mm",
    "slot_bottom_mm",
    "current_density_a_mm2",
    "current_angle_deg",
    "br_t",
    "mur_m",
    *(f"magnet_br_scale_{i}" for i in range(1, 9)),
    "speed_rpm",
    "housing_temp_c",
    "stack_length_mm",
    "strand_height_mm",
    "potting_k_w_mk",
    "pwm_freq_khz",
)


def trust_derive(row: jax.Array) -> jax.Array:
    return motor112_curve_trust.derive(row[None, :], None)[0]


def score_transform(y_251: np.ndarray) -> dict[str, Any]:
    arr = np.asarray(y_251, dtype=np.float64)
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
    tail = [arr[:, idx] for idx in (241, 242, 243, 244, 245, 246, 247, 248, 249, 250)]
    return {
        "names": motor112_curve_trust.OUTPUTS,
        "scalars": np.stack([mean_t, ripple, emf, emf, *tail], axis=-1),
        "ke_wave": ke,
    }


def extract_record(rec: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    inp = rec["inputs"]
    if isinstance(inp, list):
        x = np.asarray(inp, dtype=np.float64)
    else:
        x = np.asarray([float(inp[k]) for k in INPUT_NAMES], dtype=np.float64)
    out = rec["outputs"]
    if isinstance(out, list):
        y = np.asarray(out, dtype=np.float64)
    else:
        y = np.asarray([float(v) for v in out.values()], dtype=np.float64)
    return x, y


def _synthetic_motor_64(spec: ComponentSpec) -> np.ndarray:
    rng = np.random.default_rng(11201)
    rows = []
    while len(rows) < 64:
        r = [float(rng.uniform(*spec.bounds[i])) for i in range(spec.n_inputs)]
        case8 = dict(zip(domain.INPUTS, r[:8], strict=True))
        case8["current_density_a_mm2"] = domain.NOMINAL["current_density_a_mm2"]
        case8["current_angle_deg"] = domain.NOMINAL["current_angle_deg"]
        if not domain.validity(case8):
            rows.append(r)
    return np.asarray(rows, dtype=spec.np_dtype)


def check_laws(spec: ComponentSpec, model: Any, _x_arr: np.ndarray) -> dict[str, float]:
    base = _synthetic_motor_64(spec)
    n = len(base)
    base[:, 6] = np.clip(base[:, 6], 1.5, 15.0)
    base[:, 7] = np.clip(base[:, 7], 0.0, 40.0)

    j_up = base.copy()
    j_up[:, 6] = np.minimum(1.5 * base[:, 6], 24.0)
    a_up = base.copy()
    a_up[:, 7] = np.minimum(base[:, 7] + 5.0, 48.0)

    j0_a0 = base.copy()
    j0_a0[:, 6] = 0.0
    j0_a0[:, 7] = 0.0
    j0_a35 = base.copy()
    j0_a35[:, 6] = 0.0
    j0_a35[:, 7] = 35.0

    r_lo, r_hi = base.copy(), base.copy()
    r_lo[:, 18] = 1000.0
    r_hi[:, 18] = 8000.0

    j_lo, j_hi = base.copy(), base.copy()
    j_lo[:, 6] = 2.0
    j_hi[:, 6] = 16.0

    t_lo, t_hi = base.copy(), base.copy()
    t_lo[:, 19] = 25.0
    t_hi[:, 19] = 85.0

    sh_lo, sh_hi = base.copy(), base.copy()
    sh_lo[:, 21] = 0.7
    sh_hi[:, 21] = 2.2

    pot_lo, pot_hi = base.copy(), base.copy()
    pot_lo[:, 22] = 0.12
    pot_hi[:, 22] = 2.2

    stk_lo, stk_hi = base.copy(), base.copy()
    stk_lo[:, 20] = 18.0
    stk_hi[:, 20] = 55.0

    batch = np.concatenate(
        [
            base,
            j_up,
            a_up,
            j0_a0,
            j0_a35,
            r_lo,
            r_hi,
            j_lo,
            j_hi,
            t_lo,
            t_hi,
            sh_lo,
            sh_hi,
            pot_lo,
            pot_hi,
            stk_lo,
            stk_hi,
        ],
        axis=0,
    )
    y_all, _ = model.predict_batched(batch)
    if not np.all(np.isfinite(y_all)):
        raise ContractV3Refused("v3_physics_law_motor_nonfinite")

    sl = [y_all[k * n : (k + 1) * n] for k in range(17)]
    (
        yb,
        yju,
        yau,
        y0a0,
        y0a35,
        yr1,
        yr8,
        yj2,
        yj16,
        yt25,
        yt85,
        ysh_lo,
        ysh_hi,
        ypot_lo,
        ypot_hi,
        ystk_lo,
        ystk_hi,
    ) = sl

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
        raise ContractV3Refused(
            "v3_physics_law_motor_zero_j_angle_invariance", f"{ang_inv:.2e}>1e-5"
        )

    if np.any(y_all[:, 241] < y_all[:, 240] - 1e-4):
        raise ContractV3Refused("v3_physics_law_motor_demag_order")
    if np.any(yr8[:, 242] <= yr1[:, 242]):
        raise ContractV3Refused("v3_physics_law_motor_rpm_loss_monotonicity")
    if np.any(yj16[:, 243] <= yj2[:, 243]):
        raise ContractV3Refused("v3_physics_law_motor_copper_heating")

    if np.any(y_all[:, 242] < 0.0) or np.any(y_all[:, 245] < 0.0):
        raise ContractV3Refused("v3_physics_law_motor_negative_loss_or_crossing")
    housing = batch[:, 19]
    if np.any(y_all[:, 243] < housing - 1e-4) or np.any(y_all[:, 244] < housing - 1e-4):
        raise ContractV3Refused("v3_physics_law_motor_temp_below_housing")
    if np.any(y_all[:, 246] < y_all[:, 243] - 1e-6) or np.any(
        y_all[:, 247] < y_all[:, 244] - 1e-6
    ):
        raise ContractV3Refused("v3_physics_law_motor_peak_below_mean")
    if np.any(yt85[:, 245] > yt25[:, 245] + 1e-4):
        raise ContractV3Refused("v3_physics_law_motor_thermal_limit_monotonicity")

    # Motor 1.12 new physics laws:
    if np.any(y_all[:, 248] < 1.0 - 1e-5):
        raise ContractV3Refused("v3_physics_law_motor_ac_eddy_below_unity")
    if np.any(yr8[:, 248] <= yr1[:, 248]):
        raise ContractV3Refused("v3_physics_law_motor_ac_eddy_rpm_monotonicity")
    if np.any(ysh_hi[:, 248] <= ysh_lo[:, 248]):
        raise ContractV3Refused("v3_physics_law_motor_ac_eddy_strand_monotonicity")

    if np.any(y_all[:, 249] < y_all[:, 243] - 1e-4):
        raise ContractV3Refused("v3_physics_law_motor_endwinding_below_slot_mean")
    if np.any(ypot_hi[:, 249] >= ypot_lo[:, 249]):
        raise ContractV3Refused("v3_physics_law_motor_endwinding_potting_conduction")

    if np.any(y_all[:, 250] < 0.5 - 1e-6) or np.any(y_all[:, 250] > 1.0 + 1e-6):
        raise ContractV3Refused("v3_physics_law_motor_fringing_bounds")
    if np.any(ystk_hi[:, 250] <= ystk_lo[:, 250]):
        raise ContractV3Refused("v3_physics_law_motor_fringing_stack_monotonicity")

    return {
        "min_mean_torque_nm": float(np.min(means)),
        "max_zero_j_cogging_nm": cog,
        "max_zero_j_angle_delta": ang_inv,
        "min_demag_margin_t": float(np.min(y_all[:, 241] - y_all[:, 240])),
        "min_rpm_loss_delta": float(np.min(yr8[:, 242] - yr1[:, 242])),
        "min_tw_minus_housing_c": float(np.min(y_all[:, 243] - housing)),
        "min_k_ac_eddy_ratio": float(np.min(y_all[:, 248])),
        "min_ac_eddy_rpm_gain": float(np.min(yr8[:, 248] - yr1[:, 248])),
        "min_ac_eddy_strand_gain": float(np.min(ysh_hi[:, 248] - ysh_lo[:, 248])),
        "min_ew_potting_cooling_c": float(np.min(ypot_lo[:, 249] - ypot_hi[:, 249])),
        "min_fringing_stack_gain": float(np.min(ystk_hi[:, 250] - ystk_lo[:, 250])),
    }
