"""Motor 1.13 (`electric-motor-magnetics` `1.13`, Carbon-JAX v3.2 float64) pure-additive law & transform plugin.

Upgrades Motor 1.12 -> 1.13:
- `26` inputs (`0..23` Motor 1.12 inputs + `24: overhang_len_mm [8.0, 26.0]`,
  `25: endturn_void_fraction [0.02, 0.28]` aligned with Door 8 `QDD End-Winding & Eddy 1.0`),
- `<= 1,024 B` inline float constants (`forbid_sub32_float_consts: true`) & `±15%` OOB positivity floors,
- Enforces full Motor 1.12 off-bank physics laws plus 3D overhang length and epoxy potting void-fraction
  end-winding hotspot & thermal-limit monotonicity using strictly registered `build_refusal_v2` `REFUSED` codes.
"""

from __future__ import annotations

import math
from typing import Any

import jax
import numpy as np

from carbon.jax_exam_v3.contract_v3 import ComponentSpec, ContractV3Refused
from carbon.motor import domain
from carbon.scoring import motor112_curve_trust

INPUT_NAMES_26: tuple[str, ...] = (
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
    "overhang_len_mm",
    "endturn_void_fraction",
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
    x = np.asarray(
        inp if isinstance(inp, list) else [float(inp[k]) for k in INPUT_NAMES_26],
        dtype=np.float64,
    )
    out = rec["outputs"]
    y = np.asarray(
        out if isinstance(out, list) else [float(v) for v in out.values()],
        dtype=np.float64,
    )
    return x, y


def _synthetic_motor113_64(spec: ComponentSpec) -> np.ndarray:
    rng = np.random.default_rng(11301)
    rows: list[list[float]] = []
    while len(rows) < 64:
        r = [
            float(rng.uniform(lo + 0.04 * (hi - lo), hi - 0.04 * (hi - lo)))
            for lo, hi in spec.bounds
        ]
        case8 = dict(zip(domain.INPUTS, r[:8], strict=True))
        case8["current_density_a_mm2"] = domain.NOMINAL["current_density_a_mm2"]
        case8["current_angle_deg"] = domain.NOMINAL["current_angle_deg"]
        if not domain.validity(case8):
            rows.append(r)
    return np.asarray(rows, dtype=np.float64)


def check_laws(spec: ComponentSpec, model: Any, _x_arr: np.ndarray) -> dict[str, float]:
    base = _synthetic_motor113_64(spec)
    n = len(base)
    base[:, 6] = np.clip(base[:, 6], 2.0, 15.0)
    base[:, 7] = np.clip(base[:, 7], 8.0, 40.0)

    j_up = base.copy()
    j_up[:, 6] = np.minimum(1.5 * base[:, 6], 24.0)
    a_up = base.copy()
    a_up[:, 7] = np.minimum(base[:, 7] + 6.0, 48.0)

    j0_a0 = base.copy()
    j0_a0[:, 6] = 0.0
    j0_a0[:, 7] = 0.0
    j0_a35 = base.copy()
    j0_a35[:, 6] = 0.0
    j0_a35[:, 7] = 35.0

    r_lo, r_hi = base.copy(), base.copy()
    r_lo[:, 18] = 1000.0
    r_hi[:, 18] = 8500.0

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

    ov_lo, ov_hi = base.copy(), base.copy()
    ov_lo[:, 24] = 9.0
    ov_hi[:, 24] = 25.0

    vd_lo, vd_hi = base.copy(), base.copy()
    vd_lo[:, 25] = 0.03
    vd_hi[:, 25] = 0.26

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
            ov_lo,
            ov_hi,
            vd_lo,
            vd_hi,
        ],
        axis=0,
    )
    y_all, _ = model.predict_batched(batch)
    y_arr = np.asarray(y_all, dtype=np.float64)
    if not np.all(np.isfinite(y_arr)):
        raise ContractV3Refused("v3_physics_law_motor_nonfinite")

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
        yov_lo,
        yov_hi,
        yvd_lo,
        yvd_hi,
    ) = [y_arr[k * n : (k + 1) * n] for k in range(21)]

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

    if np.any(y_arr[:, 241] < y_arr[:, 240] - 1e-4):
        raise ContractV3Refused("v3_physics_law_motor_demag_order")
    if np.any(yr8[:, 242] <= yr1[:, 242]):
        raise ContractV3Refused("v3_physics_law_motor_rpm_loss_monotonicity")
    if np.any(yj16[:, 243] <= yj2[:, 243]):
        raise ContractV3Refused("v3_physics_law_motor_copper_heating")

    if np.any(y_arr[:, 242] < 0.0) or np.any(y_arr[:, 245] < 0.0):
        raise ContractV3Refused("v3_physics_law_motor_negative_loss_or_crossing")
    housing = batch[:, 19]
    if np.any(y_arr[:, 243] < housing - 1e-4) or np.any(y_arr[:, 244] < housing - 1e-4):
        raise ContractV3Refused("v3_physics_law_motor_temp_below_housing")
    if np.any(y_arr[:, 246] < y_arr[:, 243] - 1e-6) or np.any(
        y_arr[:, 247] < y_arr[:, 244] - 1e-6
    ):
        raise ContractV3Refused("v3_physics_law_motor_peak_below_mean")
    if np.any(yt85[:, 245] > yt25[:, 245] + 1e-4):
        raise ContractV3Refused("v3_physics_law_motor_thermal_limit_monotonicity")

    if np.any(y_arr[:, 248] < 1.0 - 1e-5):
        raise ContractV3Refused("v3_physics_law_motor_ac_eddy_below_unity")
    if np.any(yr8[:, 248] <= yr1[:, 248]):
        raise ContractV3Refused("v3_physics_law_motor_ac_eddy_rpm_monotonicity")
    if np.any(ysh_hi[:, 248] <= ysh_lo[:, 248]):
        raise ContractV3Refused("v3_physics_law_motor_ac_eddy_strand_monotonicity")

    if np.any(y_arr[:, 249] < y_arr[:, 243] - 1e-4):
        raise ContractV3Refused("v3_physics_law_motor_endwinding_below_slot_mean")
    if (
        np.any(ypot_hi[:, 249] >= ypot_lo[:, 249])
        or np.any(yov_hi[:, 249] <= yov_lo[:, 249] + 1e-4)
        or np.any(yvd_hi[:, 249] <= yvd_lo[:, 249] + 1e-4)
    ):
        raise ContractV3Refused("v3_physics_law_motor_endwinding_potting_conduction")
    if np.any(yov_hi[:, 245] > yov_lo[:, 245] + 1e-4) or np.any(
        yvd_hi[:, 245] > yvd_lo[:, 245] + 1e-4
    ):
        raise ContractV3Refused("v3_physics_law_motor_thermal_limit_monotonicity")

    if np.any(y_arr[:, 250] < 0.5 - 1e-6) or np.any(y_arr[:, 250] > 1.0 + 1e-6):
        raise ContractV3Refused("v3_physics_law_motor_fringing_bounds")
    if np.any(ystk_hi[:, 250] <= ystk_lo[:, 250]):
        raise ContractV3Refused("v3_physics_law_motor_fringing_stack_monotonicity")

    return {
        "min_mean_torque_nm": round(float(np.min(means)), 5),
        "max_zero_j_cogging_nm": round(cog, 6),
        "max_zero_j_angle_delta": round(ang_inv, 8),
        "min_ew_potting_cooling_c": round(
            float(np.min(ypot_lo[:, 249] - ypot_hi[:, 249])), 5
        ),
        "min_overhang_temp_rise_c": round(
            float(np.min(yov_hi[:, 249] - yov_lo[:, 249])), 5
        ),
        "min_void_temp_rise_c": round(
            float(np.min(yvd_hi[:, 249] - yvd_lo[:, 249])), 5
        ),
    }
