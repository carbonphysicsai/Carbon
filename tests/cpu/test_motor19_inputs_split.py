"""Motor 1.9 inputs REV 6 (v2 17801, exam-motor 17813): the public module holds no hidden box.

Claims:
- `carbon.motor.motor19_inputs` defines no W1 or transfer-family box (only names, the public KIT box and the kit's own
  transfer values), so it can ship publicly;
- `which='kit'` checks a case against the public kit values: magnet_br_scale all 1.0, poles 8 and slots 24;
- `which='w1'` REFUSES without the hidden boxes, or with a partial or malformed set, and checks a case against the
  boxes its private caller gives;
- the pool-only pack's batch refuses without hidden boxes before reading a case.

Every box here is a SYNTHETIC made-up range, not the exam's.
"""

from __future__ import annotations

import pytest

from carbon.challenge_kit import motor_pool_only_pack, pool_only_bank
from carbon.motor import domain, motor19_inputs

#: SYNTHETIC hidden boxes (made-up ranges, not the exam's).
HIDDEN = {
    "br_t": (0.90, 1.50),
    "mur_m": (0.92, 1.20),
    "scale": (0.70, 1.10),
    "poles": (2, 30),
    "slots": (3, 60),
}


def _case(**extra):
    # the 8 old inputs mid-box, br_t and mur_m at the TRAIN defaults
    base = {k: (lo + hi) / 2 for k, (lo, hi) in domain.INPUT_BOUNDS.items()}
    return {**base, "br_t": 1.2, "mur_m": 1.0, **extra}


def _scales(value):
    return dict.fromkeys(motor19_inputs.SCALE_NAMES, value)


def test_the_public_module_holds_no_hidden_box():
    for name in ("W1_BOX", "SCALE_BOX", "POLES_BOX", "SLOTS_BOX"):
        assert not hasattr(motor19_inputs, name)
    assert motor19_inputs.HIDDEN_KEYS == ("br_t", "mur_m", "scale", "poles", "slots")
    assert motor19_inputs.KIT_TRANSFER == {
        "scale": (1.0, 1.0),
        "poles": (8, 8),
        "slots": (24, 24),
    }


def test_the_kit_check_takes_only_the_kit_values():
    bounds = domain.INPUT_BOUNDS
    motor19_inputs.check_inputs_for_1p9(_case(), bounds)
    motor19_inputs.check_inputs_for_1p9(
        _case(**_scales(1.0), poles=8, slots=24), bounds
    )
    for extra in (_scales(0.9), {"poles": 10, "slots": 24}, {"poles": 8, "slots": 30}):
        with pytest.raises(motor19_inputs.InputsRefused):
            motor19_inputs.check_inputs_for_1p9(_case(**extra), bounds)
    with pytest.raises(motor19_inputs.InputsRefused, match="no hidden boxes"):
        motor19_inputs.check_inputs_for_1p9(_case(), bounds, "kit", HIDDEN)


def test_w1_refuses_without_the_callers_boxes():
    bounds = domain.INPUT_BOUNDS
    partial = {k: v for k, v in HIDDEN.items() if k != "slots"}
    bad = [
        None,
        {},
        partial,
        {**HIDDEN, "poles": (30, 2)},
        {**HIDDEN, "scale": (0.7,)},
    ]
    for hidden in bad:
        with pytest.raises(motor19_inputs.InputsRefused):
            motor19_inputs.check_inputs_for_1p9(_case(), bounds, "w1", hidden)
    with pytest.raises(motor19_inputs.InputsRefused, match="which must be"):
        motor19_inputs.boxes(bounds, "other")


def test_w1_checks_against_the_given_boxes():
    bounds = domain.INPUT_BOUNDS
    # a scale off 1.0 only on an 8-pole row (the module's own rule); another pole and slot pair at scale 1.0
    for inside in (
        _case(br_t=1.48, **_scales(0.75), poles=8, slots=24),
        _case(mur_m=1.15, poles=10, slots=27),
    ):
        motor19_inputs.check_inputs_for_1p9(inside, bounds, "w1", HIDDEN)
        row = motor19_inputs.row_from_case(inside, domain.INPUTS, bounds, "w1", HIDDEN)
        assert len(row) == len(motor19_inputs.all_names(domain.INPUTS))
    for outside in (
        _case(br_t=1.6),
        _case(**_scales(0.6)),
        _case(poles=40, slots=24),
    ):
        with pytest.raises(motor19_inputs.InputsRefused):
            motor19_inputs.check_inputs_for_1p9(outside, bounds, "w1", HIDDEN)


def test_the_pool_only_batch_refuses_without_hidden_boxes():
    for hidden in (None, {k: v for k, v in HIDDEN.items() if k != "br_t"}):
        with pytest.raises(
            pool_only_bank.PoolOnlyBankRefused, match="pool_only_hidden_boxes"
        ):
            motor_pool_only_pack.batch([], level_rule_sha256=None, hidden_boxes=hidden)


def test_w1_takes_an_optional_hidden_box_for_the_8_old_inputs():
    """B3 (exam-motor 19238): hidden ``old`` = {each of the 8 old names: (low, high)}, read only for 'w1'."""
    assert motor19_inputs.OPTIONAL_HIDDEN_KEYS == ("old",)
    bounds = domain.INPUT_BOUNDS
    name = domain.INPUTS[0]
    lo, hi = bounds[name]
    outside_kit = _case(**{name: hi + (hi - lo) / 2})
    with pytest.raises(motor19_inputs.InputsRefused):
        motor19_inputs.check_inputs_for_1p9(outside_kit, bounds, "w1", HIDDEN)
    old = {k: (a - (b - a), b + (b - a)) for k, (a, b) in bounds.items()}
    motor19_inputs.check_inputs_for_1p9(
        outside_kit, bounds, "w1", {**HIDDEN, "old": old}
    )
    for bad in (
        {**old, "extra": (0.0, 1.0)},
        {k: v for k, v in old.items() if k != name},
        {**old, name: (2.0, 1.0)},
        {**old, name: (0.0, float("inf"))},
    ):
        with pytest.raises(motor19_inputs.InputsRefused):
            motor19_inputs.check_inputs_for_1p9(
                _case(), bounds, "w1", {**HIDDEN, "old": bad}
            )
    with pytest.raises(motor19_inputs.InputsRefused, match="no hidden boxes"):
        motor19_inputs.check_inputs_for_1p9(
            _case(), bounds, "kit", {**HIDDEN, "old": old}
        )
