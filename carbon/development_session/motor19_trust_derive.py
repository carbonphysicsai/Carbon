"""Motor 1.9's trust `derive`, REV 2 (exam-motor, 26 Nov 2026; owner TRUST-REQUIRED-3EXAMS 10149; model-eval 10173 (2); registry-a 10194). DRAFT in reports, NOT in the tree, NOT run (jax needs a pod).

REV 1 (reports/MOTOR_19_TRUST_DERIVE_20261123, in the tree at door-code d436bd7d) maps the W = 241 native columns to 5 outputs. REV 2 maps the W = 246 P2 row to the Motor 1.9 SCORED outputs, one trust value each.

THE P2 ROW LAYOUT, REV 2 (columns 0 to 240 are BYTE-IDENTICAL to carbon.motor.row19, so every 1.8 / 1.9 reader of the first 241 columns still works; five SCALARS are appended, never a waveform):
  0-59 torque_nm (60 rotor steps)        60-119 phase_flux_linkage_wb_A      120-179 ..._B      180-239 ..._C
  240  magnet_min_b_t           T      the pointwise minimum of |b|: WITHDRAWN as scored (10049), RECORDED, report only
  241  magnet_b5_t              T      the area-weighted 5th percentile of b along the magnetisation per magnet, minimum over magnets and over the 60 positions (the REDUCTION OVER POSITIONS is model-eval's to confirm: min is the assumption here)
  242  iron_loss_w_per_m        W/m    total iron loss = applied class power q_teeth + q_yoke + q_rotor of the thermal section's applied_power_w_per_m (per metre of stack)
  243  winding_temp_c           C      the winding MEAN temperature (thermal section), not the peak
  244  magnet_temp_c            C      the magnet MEAN temperature, not the peak
  245  limit_crossing_j         A/mm2  the limit part's crossing J (limit A, owner line 10107); on rows of every OTHER part the column is the FILL VALUE 0.0 and is read REPORT ONLY (model-eval 10173: the column is required on every row)

OUTPUTS. `make_derive(emf_scalar, split_emf)` has NO default for either argument (registration values):
  split_emf True : k = 9, the registered structure of REV 1 kept: mean_torque_nm, ripple_pk_pk_nm, back_emf_open_circuit, ke_ll_loaded, magnet_b5_t, iron_loss_w_per_m, winding_temp_c, magnet_temp_c, limit_crossing_j
  split_emf False: k = 8, the 10153 list (ONE back-EMF output): mean_torque_nm, ripple_pk_pk_nm, ke_ll, magnet_b5_t, iron_loss_w_per_m, winding_temp_c, magnet_temp_c, limit_crossing_j
The 5 REV 1 outputs carry the same maps as REV 1 (mean and ripple of the 60 torque values; the k_e,ll waveform d(lambda_A - lambda_B)/d theta, one scalar per case by emf_scalar rms or pk_pk; the two EMF outputs
are the same number of a row, which condition the row belongs to is the grade's). The new outputs are the row's own columns (no formula, no inputs used).
"""

from __future__ import annotations

import math

ANGLE_STEPS = 60
PERIOD_DEG = 15.0
STEP_RAD = math.radians(PERIOD_DEG / ANGLE_STEPS)
WIDTH = 246
TORQUE = slice(0, 60)
LINKAGE_A = slice(60, 120)
LINKAGE_B = slice(120, 180)
MAGNET_MIN_B_COLUMN = 240
MAGNET_B5_COLUMN = 241
IRON_LOSS_COLUMN = 242
WINDING_TEMP_COLUMN = 243
MAGNET_TEMP_COLUMN = 244
LIMIT_J_COLUMN = 245
OUTPUTS_SPLIT = (
    "mean_torque_nm",
    "ripple_pk_pk_nm",
    "back_emf_open_circuit",
    "ke_ll_loaded",
    "magnet_b5_t",
    "iron_loss_w_per_m",
    "winding_temp_c",
    "magnet_temp_c",
    "limit_crossing_j",
)
OUTPUTS_MERGED = (
    "mean_torque_nm",
    "ripple_pk_pk_nm",
    "ke_ll",
    "magnet_b5_t",
    "iron_loss_w_per_m",
    "winding_temp_c",
    "magnet_temp_c",
    "limit_crossing_j",
)
EMF_SCALARS = ("rms", "pk_pk")
LIMIT_FILL = 0.0


def derivative(y):
    """d y / d theta_mech along the last axis (60 steps) of an (n, 60) array: `back_emf.derivative`'s stencil (REV 1)."""
    import jax.numpy as jnp

    step = STEP_RAD
    first = (-3.0 * y[:, 0] + 4.0 * y[:, 1] - y[:, 2]) / (2.0 * step)
    last = (3.0 * y[:, -1] - 4.0 * y[:, -2] + y[:, -3]) / (2.0 * step)
    inner = (y[:, 2:] - y[:, :-2]) / (2.0 * step)
    return jnp.concatenate([first[:, None], inner, last[:, None]], axis=1)


def outputs(split_emf):
    if split_emf is True:
        return OUTPUTS_SPLIT
    if split_emf is False:
        return OUTPUTS_MERGED
    raise ValueError("split_emf must be True or False")


def make_derive(emf_scalar, split_emf):
    """The derive for a stated EMF scalar ('rms' or 'pk_pk') and a stated output structure (split_emf True = 9 outputs, False = 8); no default for either (registration values)."""
    if emf_scalar not in EMF_SCALARS:
        raise ValueError("emf_scalar must be 'rms' or 'pk_pk'")
    names = outputs(split_emf)

    def derive(rows, inputs):
        import jax.numpy as jnp

        del inputs  # none of the derived outputs depends on the case's inputs
        rows = jnp.asarray(rows)
        # review-b 10352: JAX CLAMPS an out-of-range index instead of raising, so a 241-wide row (row19, any 1.8 or REV 1 row) would silently return column 240 as all five new outputs. The shape is static, so this is safe under jit.
        if rows.ndim != 2 or rows.shape[1] != WIDTH:
            raise ValueError(
                f"the Motor 1.9 P2 row is exactly {WIDTH} wide, got shape {tuple(rows.shape)}"
            )
        torque = rows[:, TORQUE]
        mean = jnp.mean(torque, axis=1)
        ripple = jnp.max(torque, axis=1) - jnp.min(torque, axis=1)
        ke = derivative(rows[:, LINKAGE_A] - rows[:, LINKAGE_B])
        if emf_scalar == "rms":
            emf = jnp.sqrt(jnp.mean(ke * ke, axis=1))
        else:
            emf = jnp.max(ke, axis=1) - jnp.min(ke, axis=1)
        tail = [
            rows[:, MAGNET_B5_COLUMN],
            rows[:, IRON_LOSS_COLUMN],
            rows[:, WINDING_TEMP_COLUMN],
            rows[:, MAGNET_TEMP_COLUMN],
            rows[:, LIMIT_J_COLUMN],
        ]
        head = [mean, ripple, emf, emf] if split_emf else [mean, ripple, emf]
        out = jnp.stack(head + tail, axis=1)
        if out.shape[1] != len(
            names
        ):  # a raise, not an assert (asserts vanish under python -O)
            raise ValueError(
                "the derive built a different number of outputs than its names"
            )
        return out

    return derive


__all__ = [
    "EMF_SCALARS",
    "OUTPUTS_MERGED",
    "OUTPUTS_SPLIT",
    "WIDTH",
    "derivative",
    "make_derive",
    "outputs",
]
