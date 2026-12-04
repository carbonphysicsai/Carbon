"""Motor 1.9 input names and boxes: NEW, ADDITIVE, version-gated (exam-motor, 26 Nov 2026; my P1 design note 8545; model-eval bounds 8315 / 8325 / 8689).
PRIVATE draft in reports (door-code 10967: to be placed in the tree as a NEW file carbon/motor/motor19_inputs.py, never in domain.py), NOT a change of carbon/motor/domain.py (its INPUTS, INPUT_BOUNDS and check_inputs stay byte-identical for 1.8). stdlib only.

Two extra inputs for 1.9: br_t (effective remanence at operating temperature, tesla; the deck has no temperature and no demagnetisation knee, so the card says so) and mur_m (relative
recoil permeability of the magnet, dimensionless). The 8 old inputs and their bounds are READ from the arguments of `boxes()` (the caller passes carbon.motor.domain.INPUT_BOUNDS), never retyped here.
Boxes (model-eval, VALUES-DELEGATED, accepted as effective remanence 8325; source rows 8315, 8316, 8689): the KIT box is public (below). REV 6 (registry-b, 1 Dec 2026; v2 17801,
exam-motor 17813): the hidden W1 box and the transfer-family boxes (magnet_br_scale, poles, slots) are NOT in this module, so it can ship publicly. `which='kit'` checks against the public kit
values; `which='w1'` needs those boxes passed in as `hidden` by its private caller (the pool-only pack build); without them it refuses.
The old 194 TRAIN rows carry br 1.2 and mur_m 1.0 (domain.FIXED, a deck fact, not a value of mine): `fill_old_rows` adds them.
"""

import math

NEW_NAMES = ("br_t", "mur_m")
KIT_BOX = {"br_t": (1.05, 1.40), "mur_m": (1.00, 1.10)}
OLD_FIXED = {"br_t": 1.2, "mur_m": 1.0}
#: REV 2 (model-eval 10117, registry-a 10129): the OPTIONAL per-magnet remanence multipliers on br_t, names magnet_br_scale_1 .. _8 in the deck's magnet order (1 = Magnet_0, tag 101, counter-clockwise from the
#: first pole, mesh.py), default 1.0 (a case without them means all 1.0). All 8 or none; a partial set refuses. A case with any other value is a TRANSFER-family case (not buildable by the starter kit).
SCALE_NAMES = tuple(f"magnet_br_scale_{i}" for i in range(1, 9))
SCALE_DEFAULT = 1.0
#: REV 4 (model-eval 10548 P4 and the 10585 answer; registry-a): the OPTIONAL integer inputs `poles` and `slots` (default 8 and 24 when absent), both or neither; poles an EVEN integer, slots an
#: integer multiple of 3. The public kit and TRAIN carry 8 and 24 and REFUSE everything else (kit_geometry_ok). magnet_br_scale is all 1.0 on every row whose poles is not 8, and a check refuses otherwise.
GEOMETRY_NAMES = ("poles", "slots")
GEOMETRY_DEFAULT = {"poles": 8, "slots": 24}
#: REV 6: the public kit's own values for the transfer inputs, as boxes (the kit and TRAIN carry only these).
KIT_TRANSFER = {
    "scale": (SCALE_DEFAULT, SCALE_DEFAULT),
    "poles": (GEOMETRY_DEFAULT["poles"], GEOMETRY_DEFAULT["poles"]),
    "slots": (GEOMETRY_DEFAULT["slots"], GEOMETRY_DEFAULT["slots"]),
}
#: REV 6: the keys of the `hidden` boxes a private caller passes for `which='w1'`, each a (low, high) pair.
HIDDEN_KEYS = ("br_t", "mur_m", "scale", "poles", "slots")
#: B3 (exam-motor 19238): the hidden boxes may also carry ``old``, the W1 box of the 8 old inputs as
#: ``{name: (low, high)}`` for exactly the names of the caller old bounds (transfer_w1 and pair X designs may leave the
#: kit's range). Absent: the 8 old inputs keep the caller's old bounds, as before. Never read for 'kit'.
OPTIONAL_HIDDEN_KEYS = ("old",)


class InputsRefused(ValueError):
    pass


def refuse(why):
    raise InputsRefused(why)


def _limits(which, hidden):
    """REV 6: ``(material box, transfer boxes)`` of ``which``. 'kit' takes no hidden boxes; 'w1' REQUIRES them."""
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
            "which 'w1' needs the hidden boxes (br_t, mur_m, scale, poles, slots) from its caller"
        )
    out = {}
    for k in HIDDEN_KEYS:
        pair = hidden[k]
        if (
            not isinstance(pair, (tuple, list))
            or len(pair) != 2
            or any(type(v) not in (int, float) or not math.isfinite(v) for v in pair)
            or not pair[0] <= pair[1]
        ):
            refuse(f"hidden box {k} must be a finite (low, high) pair")
        out[k] = (pair[0], pair[1])
    material = {"br_t": out["br_t"], "mur_m": out["mur_m"]}
    transfer = {k: out[k] for k in ("scale", "poles", "slots")}
    return material, transfer


def names(old_inputs):
    """The 10 input names of a 1.9 row: the 8 of 1.8 in their order, then br_t and mur_m."""
    if (
        not isinstance(old_inputs, (tuple, list))
        or len(old_inputs) != 8
        or len(set(old_inputs)) != 8
    ):
        refuse("old_inputs must be the 8 distinct names of carbon.motor.domain.INPUTS")
    return tuple(old_inputs) + NEW_NAMES


def _old_box(old_bounds, which, hidden):
    """The 8 old inputs' box: the caller's old bounds, or for 'w1' with a hidden ``old`` box (`OPTIONAL_HIDDEN_KEYS`)
    that box, for exactly the same 8 names, each a finite (low, high) pair."""
    if not isinstance(old_bounds, dict) or len(old_bounds) != 8:
        refuse("old_bounds must be the 8-name INPUT_BOUNDS dict")
    if which != "w1" or "old" not in hidden:
        return {k: tuple(v) for k, v in old_bounds.items()}
    old = hidden["old"]
    if not isinstance(old, dict) or set(old) != set(old_bounds):
        refuse("hidden box old must name exactly the 8 old inputs")
    out = {}
    for k in old_bounds:
        pair = old[k]
        if (
            not isinstance(pair, (tuple, list))
            or len(pair) != 2
            or any(type(v) not in (int, float) or not math.isfinite(v) for v in pair)
            or not pair[0] <= pair[1]
        ):
            refuse(f"hidden box old {k} must be a finite (low, high) pair")
        out[k] = (pair[0], pair[1])
    return out


def boxes(old_bounds, which="kit", hidden=None):
    """The 10-name box: the old bounds (for 'w1', the hidden ``old`` box when given), plus the br_t / mur_m box of
    `which` ('kit', or 'w1' with `hidden`)."""
    new, _transfer = _limits(which, hidden)
    return {**_old_box(old_bounds, which, hidden), **new}


def check_inputs_for_1p9(case, old_bounds, which="kit", hidden=None):
    """Exactly the 10 names, or the 10 plus ALL 8 magnet_br_scale_i (and/or poles and slots); finite, inside the box of `which` (REV 6: the
    transfer names inside the kit's own values for 'kit', inside the caller's `hidden` boxes for 'w1'); mirrors domain.check_inputs for 1.9 only.
    """
    _new, transfer = _limits(which, hidden)
    box = boxes(old_bounds, which, hidden)
    if isinstance(case, dict) and set(SCALE_NAMES) & set(case):
        if not set(SCALE_NAMES) <= set(case):
            refuse("magnet_br_scale_1 to _8 come all together or not at all")
        box = {**box, **{k: transfer["scale"] for k in SCALE_NAMES}}
    if isinstance(case, dict) and set(GEOMETRY_NAMES) & set(case):
        if not set(GEOMETRY_NAMES) <= set(case):
            refuse("poles and slots come together or not at all")
        box = {**box, "poles": transfer["poles"], "slots": transfer["slots"]}
    if not isinstance(case, dict) or set(case) != set(box):
        refuse("inputs must be exactly " + ", ".join(box))
    if "poles" in case:
        p, s = case["poles"], case["slots"]
        if type(p) is not int or type(s) is not int:
            refuse("poles and slots must be integers")
        if p % 2 or s % 3:
            refuse("poles must be even and slots a multiple of 3")
    scale_list(
        case, transfer["scale"]
    )  # refuses a scale off 1.0 on a row whose poles is not 8, and an out-of-box or partial scale
    for k, (lo, hi) in box.items():
        v = case[k]
        if type(v) not in (int, float) or not math.isfinite(v):
            refuse(f"{k} must be a finite number")
        if not lo <= v <= hi:
            refuse(f"{k} outside its box")


def all_names(old_inputs):
    """The 20 input names of a 1.9 row in MODEL ORDER (REV 4): the 8 of 1.8, br_t, mur_m, magnet_br_scale_1 .. _8, poles, slots (appended: the first 18 keep their columns, registry-a)."""
    return names(old_inputs) + SCALE_NAMES + GEOMETRY_NAMES


def geometry_of(case):
    """(poles, slots) of a case; (8, 24) when it carries neither."""
    present = [k for k in GEOMETRY_NAMES if k in case]
    if not present:
        return GEOMETRY_DEFAULT["poles"], GEOMETRY_DEFAULT["slots"]
    if len(present) != 2:
        refuse("poles and slots come together or not at all")
    return case["poles"], case["slots"]


def kit_geometry_ok(case):
    """The PUBLIC kit and TRAIN rows carry poles 8 and slots 24 (absent means that): everything else refuses (model-eval 10548 P4)."""
    if geometry_of(case) != (GEOMETRY_DEFAULT["poles"], GEOMETRY_DEFAULT["slots"]):
        refuse("the public kit and TRAIN rows carry poles 8 and slots 24")
    return True


def kit_scale_ok(case):
    """The PUBLIC kit and TRAIN rows carry all 1.0 (model-eval 10117, door-code): any other multiplier refuses; absent means all 1.0."""
    if any(v != SCALE_DEFAULT for v in scale_list(case)):
        refuse("the public kit and TRAIN rows carry magnet_br_scale all 1.0")
    return True


def scale_list(case, scale_box=None):
    """The 8 multipliers of a case in the deck's magnet order (index 0 = Magnet_0); all 1.0 when the case carries none. Refuses a partial set or a value outside
    ``scale_box`` (REV 6: a (low, high) pair the caller gives; None = the public kit's own value, 1.0).
    """
    lo, hi = KIT_TRANSFER["scale"] if scale_box is None else scale_box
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
    if geometry_of(case)[0] != GEOMETRY_DEFAULT["poles"] and any(
        v != SCALE_DEFAULT for v in out
    ):
        refuse("magnet_br_scale is all 1.0 on a row whose poles is not 8")
    return out


def row_from_case(case, old_inputs, old_bounds, which="kit", hidden=None):
    """REV 5 (registry-a 10962, for the pool-only pack, the bank and the TRAIN loader): the 20-value input row of a case in all_names MODEL ORDER, with the defaults filled (magnet_br_scale_1..8 = 1.0, poles 8, slots 24 when
    absent), after check_inputs_for_1p9 (so a partial group, an out-of-box value or a scale off 1.0 on a row whose poles is not 8 REFUSES). `old_inputs` = carbon.motor.domain.INPUTS and `old_bounds` = domain.INPUT_BOUNDS, passed
    by the caller (never retyped here); `which` = 'kit', or 'w1' with the caller's `hidden` boxes (REV 6). br_t and mur_m are REQUIRED (no default: a 1.8 row goes through fill_old_rows first).
    """
    check_inputs_for_1p9(case, old_bounds, which, hidden)
    scale = scale_list(case, _limits(which, hidden)[1]["scale"])
    poles, slots = geometry_of(case)
    return (
        [float(case[k]) for k in names(old_inputs)]
        + [float(v) for v in scale]
        + [float(poles), float(slots)]
    )


def fill_old_rows(case8):
    """A 1.8 row as a 1.9 row: br_t and mur_m = the deck's FIXED values (domain.FIXED br 1.2, mur_m 1.0)."""
    if "br_t" in case8 or "mur_m" in case8:
        refuse("the row already carries material inputs")
    return {**case8, **OLD_FIXED}
