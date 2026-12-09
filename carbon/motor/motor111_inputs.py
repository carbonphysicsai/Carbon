"""Motor 1.11 input names, bounds, and row validation (20 continuous float64 inputs; poles=8, slots=24 fixed).

Compared to Motor 1.9/1.10 (`carbon.motor.motor19_inputs`, untouched):
- Widens `current_density_a_mm2` to `[0.0, 24.0]` and `current_angle_deg` to `[-5.0, 48.0]`;
- Replaces discrete `poles` and `slots` (columns 18..19) with continuous `speed_rpm` (`[500.0, 6000.0]`) and
  `housing_temp_c` (`[25.0, 85.0]`), keeping `poles=8, slots=24` as fixed frame constants;
- Keeps `magnet_mm..slot_bottom_mm` (0..5), `br_t`, `mur_m` (8..9), and `magnet_br_scale_1..8` (10..17).

Stdlib only.
"""

from __future__ import annotations

import math

OLD_GEOMETRY_NAMES = (
    "magnet_mm",
    "embrace",
    "airgap_mm",
    "slot_open_deg",
    "tooth_mm",
    "slot_bottom_mm",
)
OPERATING_NAMES = ("current_density_a_mm2", "current_angle_deg")
MATERIAL_NAMES = ("br_t", "mur_m")
SCALE_NAMES = tuple(f"magnet_br_scale_{i}" for i in range(1, 9))
THERMAL_SPEED_NAMES = ("speed_rpm", "housing_temp_c")
NEW_NAMES = MATERIAL_NAMES

#: Ordered 20 continuous inputs of Motor 1.11.
INPUTS = (
    *OLD_GEOMETRY_NAMES,
    *OPERATING_NAMES,
    *MATERIAL_NAMES,
    *SCALE_NAMES,
    *THERMAL_SPEED_NAMES,
)

UNITS = (
    "millimetre",
    "dimensionless",
    "millimetre",
    "degree",
    "millimetre",
    "millimetre",
    "ampere_per_square_millimetre",
    "degree",
    "tesla",
    "dimensionless",
    *(("dimensionless",) * 8),
    "revolution_per_minute",
    "degree_celsius",
)

FIXED_GEOMETRY = {"poles": 8, "slots": 24}
SCALE_DEFAULT = 1.0
KIT_SCALE_BOUNDS = (0.95, 1.03)
OLD_FIXED = {"br_t": 1.2, "mur_m": 1.0, "speed_rpm": 3000.0, "housing_temp_c": 40.0}

KIT_GEOMETRY_BOUNDS = {
    "magnet_mm": (1.5, 4.0),
    "embrace": (0.55, 0.95),
    "airgap_mm": (0.3, 1.0),
    "slot_open_deg": (1.0, 6.0),
    "tooth_mm": (2.5, 5.0),
    "slot_bottom_mm": (34.0, 42.0),
}
KIT_OPERATING_BOUNDS = {
    "current_density_a_mm2": (0.0, 24.0),
    "current_angle_deg": (-5.0, 48.0),
}
KIT_BOX = {
    "br_t": (1.05, 1.40),
    "mur_m": (1.00, 1.10),
    "speed_rpm": (500.0, 6000.0),
    "housing_temp_c": (25.0, 85.0),
}
KIT_BOUNDS = {
    **KIT_GEOMETRY_BOUNDS,
    **KIT_OPERATING_BOUNDS,
    **{k: KIT_BOX[k] for k in MATERIAL_NAMES},
    **dict.fromkeys(SCALE_NAMES, KIT_SCALE_BOUNDS),
    **{k: KIT_BOX[k] for k in THERMAL_SPEED_NAMES},
}
KIT_TRANSFER = {"scale": KIT_SCALE_BOUNDS}
HIDDEN_KEYS = ("br_t", "mur_m", "scale", "speed_rpm", "housing_temp_c")
OPTIONAL_HIDDEN_KEYS = ("old",)


class InputsRefused(ValueError):
    pass


def refuse(why: str) -> None:
    raise InputsRefused(why)


def _valid_pair(pair, label: str) -> tuple[float, float]:
    if (
        not isinstance(pair, (tuple, list))
        or len(pair) != 2
        or any(type(v) not in (int, float) or not math.isfinite(v) for v in pair)
        or not pair[0] <= pair[1]
    ):
        refuse(f"{label} must be a finite (low, high) pair")
    return (float(pair[0]), float(pair[1]))


def _limits(which: str, hidden: dict | None):
    if which == "kit":
        if hidden is not None:
            refuse("the kit box takes no hidden boxes")
        return dict(KIT_BOX), dict(KIT_TRANSFER)
    if which != "w1":
        refuse("which must be 'kit' or 'w1'")
    if not isinstance(hidden, dict) or not (
        set(HIDDEN_KEYS) <= set(hidden) <= set(HIDDEN_KEYS) | set(OPTIONAL_HIDDEN_KEYS)
    ):
        refuse(
            "which 'w1' needs the hidden boxes (br_t, mur_m, scale, speed_rpm, housing_temp_c)"
        )
    out = {k: _valid_pair(hidden[k], f"hidden box {k}") for k in HIDDEN_KEYS}
    new_box = {k: out[k] for k in ("br_t", "mur_m", "speed_rpm", "housing_temp_c")}
    transfer = {"scale": out["scale"]}
    return new_box, transfer


def names(old_inputs=None) -> tuple[str, ...]:
    """The 10 base names (8 of 1.8 in order + br_t, mur_m)."""
    if old_inputs is None:
        return (*OLD_GEOMETRY_NAMES, *OPERATING_NAMES, *MATERIAL_NAMES)
    if (
        not isinstance(old_inputs, (tuple, list))
        or len(old_inputs) != 8
        or len(set(old_inputs)) != 8
        or tuple(old_inputs) != (*OLD_GEOMETRY_NAMES, *OPERATING_NAMES)
    ):
        refuse("old_inputs must be the 8 distinct names of carbon.motor.domain.INPUTS")
    return tuple(old_inputs) + MATERIAL_NAMES


def all_names(old_inputs=None) -> tuple[str, ...]:
    """The 20 continuous input names of Motor 1.11 in MODEL ORDER."""
    return names(old_inputs) + SCALE_NAMES + THERMAL_SPEED_NAMES


def _old_box(old_bounds: dict | None, which: str, hidden: dict | None) -> dict[str, tuple[float, float]]:
    if old_bounds is None:
        base = {**KIT_GEOMETRY_BOUNDS, **KIT_OPERATING_BOUNDS}
    else:
        if not isinstance(old_bounds, dict) or len(old_bounds) != 8:
            refuse("old_bounds must be the 8-name INPUT_BOUNDS dict")
        base = {
            **{k: _valid_pair(old_bounds[k], f"old_bounds[{k}]") for k in OLD_GEOMETRY_NAMES},
            **KIT_OPERATING_BOUNDS,
        }
    if which != "w1" or not hidden or "old" not in hidden:
        return base
    old = hidden["old"]
    if not isinstance(old, dict) or set(old) != set(base):
        refuse("hidden box old must name exactly the 8 old inputs")
    return {k: _valid_pair(old[k], f"hidden box old {k}") for k in base}


def boxes(old_bounds=None, which: str = "kit", hidden: dict | None = None) -> dict[str, tuple[float, float]]:
    """The 12 required non-scale input boxes (8 base + br_t, mur_m, speed_rpm, housing_temp_c)."""
    new_box, _transfer = _limits(which, hidden)
    return {**_old_box(old_bounds, which, hidden), **new_box}


def geometry_of(case=None) -> tuple[int, int]:
    """Always fixed frame (8, 24); refuses if poles or slots are supplied with any other value."""
    if isinstance(case, dict):
        if "poles" in case and case["poles"] != FIXED_GEOMETRY["poles"]:
            refuse("Motor 1.11 fixes poles=8")
        if "slots" in case and case["slots"] != FIXED_GEOMETRY["slots"]:
            refuse("Motor 1.11 fixes slots=24")
    return FIXED_GEOMETRY["poles"], FIXED_GEOMETRY["slots"]


def scale_list(case: dict, scale_box: tuple[float, float] | None = None) -> list[float]:
    """The 8 per-magnet remanence multipliers; defaults to all 1.0 when absent."""
    lo, hi = KIT_TRANSFER["scale"] if scale_box is None else _valid_pair(scale_box, "scale_box")
    present = [k for k in SCALE_NAMES if k in case]
    if not present:
        return [SCALE_DEFAULT] * 8
    if len(present) != 8:
        refuse("magnet_br_scale_1 to _8 come all together or not at all")
    out = []
    for k in SCALE_NAMES:
        v = case[k]
        if type(v) not in (int, float) or not math.isfinite(v) or not lo <= v <= hi:
            refuse(f"{k} must be a finite number inside its box")
        out.append(float(v))
    return out


def kit_scale_ok(case: dict) -> bool:
    lo, hi = KIT_SCALE_BOUNDS
    if any(not (lo <= v <= hi) for v in scale_list(case, KIT_SCALE_BOUNDS)):
        refuse("the public kit and TRAIN rows carry magnet_br_scale inside [0.95, 1.03]")
    return True


def check_inputs_for_1p11(
    case: dict,
    old_bounds: dict | None = None,
    which: str = "kit",
    hidden: dict | None = None,
) -> None:
    """Validate one 1.11 input dict (12 required inputs + optional all-8 magnet_br_scale_1..8)."""
    _new_box, transfer = _limits(which, hidden)
    box = boxes(old_bounds, which, hidden)
    if isinstance(case, dict) and (set(case) & {"poles", "slots"}):
        refuse("Motor 1.11 replaces poles and slots with speed_rpm and housing_temp_c")
    if isinstance(case, dict) and set(SCALE_NAMES) & set(case):
        if not set(SCALE_NAMES) <= set(case):
            refuse("magnet_br_scale_1 to _8 come all together or not at all")
        box = {**box, **{k: transfer["scale"] for k in SCALE_NAMES}}
    if not isinstance(case, dict) or set(case) != set(box):
        refuse("inputs must be exactly " + ", ".join(box))
    scale_list(case, transfer["scale"])
    for k, (lo, hi) in box.items():
        v = case[k]
        if type(v) not in (int, float) or not math.isfinite(v):
            refuse(f"{k} must be a finite number")
        if not lo <= v <= hi:
            refuse(f"{k} outside its box [{lo}, {hi}]")


def row_from_case(
    case: dict,
    old_inputs=None,
    old_bounds=None,
    which: str = "kit",
    hidden: dict | None = None,
) -> list[float]:
    """The 20-float64 input row in MODEL ORDER (`INPUTS`), filling magnet_br_scale_1..8 = 1.0 when absent."""
    check_inputs_for_1p11(case, old_bounds, which, hidden)
    scale = scale_list(case, _limits(which, hidden)[1]["scale"])
    base = [float(case[k]) for k in names(old_inputs)]
    tail = [float(case[k]) for k in THERMAL_SPEED_NAMES]
    return base + scale + tail


def fill_old_rows(case8: dict) -> dict:
    """Promote an 8-input case dict with Motor 1.11 default material/speed/housing values."""
    if any(k in case8 for k in OLD_FIXED):
        refuse("the row already carries 1.11 material/speed/housing inputs")
    return {**case8, **OLD_FIXED}
