"""Motor 1.11's model row: Motor 1.8's 240-wide curves (`carbon.motor.row18`, unchanged) plus EIGHT scalars
at columns 240 to 247:

- 240 ``magnet_min_b_t`` (T): minimum over the 60 rotor steps of magnet |B| (unscored diagnostic);
- 241 ``magnet_b5_t`` (T): minimum over the 60 rotor steps and 8 poles of the area-weighted 5th-percentile B_par;
- 242 ``iron_and_magnet_loss_w_per_m`` (W/m): applied stator teeth + yoke + rotor iron + NdFeB magnet eddy loss;
- 243 ``winding_temp_c`` (degC): area-mean winding temperature;
- 244 ``magnet_temp_c`` (degC): area-mean magnet temperature;
- 245 ``limit_crossing_j`` (A/mm2): limit crossing current density (0.0 fill off limit cases);
- 246 ``winding_peak_temp_c`` (degC): element/nodal maximum temperature over Coils;
- 247 ``magnet_peak_temp_c`` (degC): element/nodal maximum temperature over Magnets.
"""

from __future__ import annotations

import math

from . import row18

SCALARS = (
    "magnet_min_b_t",
    "magnet_b5_t",
    "iron_and_magnet_loss_w_per_m",
    "winding_temp_c",
    "magnet_temp_c",
    "limit_crossing_j",
    "winding_peak_temp_c",
    "magnet_peak_temp_c",
)

SCALAR_UNITS = (
    "tesla",
    "tesla",
    "watt_per_metre",
    "degree_celsius",
    "degree_celsius",
    "ampere_per_square_millimetre",
    "degree_celsius",
    "degree_celsius",
)

ROW = (*row18.ROW, *SCALARS)
WIDTH = row18.WIDTH + len(SCALARS)

OUTPUT_NAMES = (
    *(f"torque_nm_{i:02d}" for i in range(60)),
    *(f"phase_flux_linkage_wb_a_{i:02d}" for i in range(60)),
    *(f"phase_flux_linkage_wb_b_{i:02d}" for i in range(60)),
    *(f"phase_flux_linkage_wb_c_{i:02d}" for i in range(60)),
    *SCALARS,
)
OUTPUT_UNITS = (
    *(("N.m",) * 60),
    *(("weber",) * 180),
    *SCALAR_UNITS,
)


def split(raw):
    """One 1.11 row -> ``{slice/scalar name: values}``, or None for any other width or non-finite value."""
    if isinstance(raw, (str, bytes)):
        return None
    try:
        items = list(raw)
    except TypeError:
        return None
    if len(items) != WIDTH:
        return None
    row = []
    for v in items:
        if isinstance(v, bool):
            return None
        try:
            fv = float(v)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(fv):
            return None
        row.append(fv)
    parts = row18.split(row[: row18.WIDTH])
    if parts is None:
        return None
    for offset, name in enumerate(SCALARS):
        parts[name] = row[row18.WIDTH + offset]
    return parts


def linkages(raw):
    """The phase flux linkages of a 1.11 row in `carbon.motor.back_emf`'s form ``{"a", "b", "c"}``, or None."""
    parts = split(raw)
    if parts is None:
        return None
    return {phase: parts["phase_flux_linkage_wb_" + phase.upper()] for phase in "abc"}
