"""Motor curve row trust derive, as one pinned file for the data-family route (exam-motor, 5 Dec 2026).

The same maps as `carbon.development_session.motor19_trust_derive.make_derive("rms", True)`: nine outputs in pool order
from the 246-wide row (torque 60, linkages A, B, C 180, then six scalars). Imports only jax, math and numpy.
"""

import math

OUTPUTS = (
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
STEP_RAD = math.radians(15.0 / 60)
WIDTH = 246


def derive(rows, inputs):
    import jax.numpy as jnp

    del inputs
    rows = jnp.asarray(rows)
    # jax clamps an out-of-range column instead of raising: the width is checked first
    if rows.ndim != 2 or rows.shape[1] != WIDTH:
        raise ValueError(
            f"the Motor row is exactly {WIDTH} wide, got shape {tuple(rows.shape)}"
        )
    torque = rows[:, 0:60]
    y = rows[:, 60:120] - rows[:, 120:180]
    first = (-3.0 * y[:, 0] + 4.0 * y[:, 1] - y[:, 2]) / (2.0 * STEP_RAD)
    last = (3.0 * y[:, -1] - 4.0 * y[:, -2] + y[:, -3]) / (2.0 * STEP_RAD)
    inner = (y[:, 2:] - y[:, :-2]) / (2.0 * STEP_RAD)
    ke = jnp.concatenate([first[:, None], inner, last[:, None]], axis=1)
    emf = jnp.sqrt(jnp.mean(ke * ke, axis=1))
    mean = jnp.mean(torque, axis=1)
    ripple = jnp.max(torque, axis=1) - jnp.min(torque, axis=1)
    tail = [rows[:, column] for column in (241, 242, 243, 244, 245)]
    return jnp.stack([mean, ripple, emf, emf, *tail], axis=1)
