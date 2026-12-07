"""The registered minimum total to hold a crown (`crown_official.MINIMUM_TOTAL`; relaunch ruling 5 Dec 2026).

Claims:
1. a crown row may carry ``minimum_total`` as a finite number in [0, 1] on a version ranked by its total; anything
   else refuses, and a row without it reads exactly as before;
2. installed, a first crown needs TOTAL > max(minimum, floor + margin): the comparator's floor is never below
   minimum - margin, and a higher registered floor still wins;
3. with no floor at all the first crown still waits (the minimum creates no floor);
4. the decision: below the minimum a first contender is NO_WINNER, above it the first crown.

Synthetic fixtures only.
"""

from __future__ import annotations

import json
import secrets

import pytest
from test_crown_baseline_floor import (  # noqa: F401  (restore is a fixture)
    FLOOR,
    MARGIN,
    _first,
    _registry,
    restore,
)

from carbon.challenge_validator import bank_promotion as bp
from carbon.challenge_validator import crown_official

MINIMUM = crown_official.MINIMUM_TOTAL
PRIVATE = (crown_official.CONFIRMATION_FLOOR, crown_official.FLOOR_MEMBERS)


def floor_file(tmp_path, values, challenge="f08-ribbed-bracket", version="2.0"):
    """The door's private crown floor file (`crown_official.read_private_floor`): owner-only, canonical."""
    folder = tmp_path / "private-floor"
    folder.mkdir(mode=0o700, exist_ok=True)
    folder.chmod(0o700)
    path = folder / "crown_floor.json"
    document = {
        "schema": crown_official.PRIVATE_FLOOR_SCHEMA,
        "challenge": challenge,
        "version": version,
        "salt": secrets.token_hex(32),
        **values,
    }
    path.write_bytes(
        json.dumps(document, sort_keys=True, separators=(",", ":")).encode()
    )
    path.chmod(0o600)
    return str(path)


def _split(tmp_path, entry):
    """A row as written here (floors and members inline) as the door reads it: the public row, and the private floor
    file holding the confirmation floor and members (written only when the row carries both).
    """
    public = {k: v for k, v in entry.items() if k not in PRIVATE}
    private = {k: entry[k] for k in PRIVATE if k in entry}
    found = floor_file(tmp_path, private) if len(private) == len(PRIVATE) else None
    return _registry(tmp_path, public), found


def _install(tmp_path, entry):
    lines = []
    path, found = _split(tmp_path, entry)
    crown_official.install(
        "f08-ribbed-bracket",
        "2.0",
        path=path,
        log=lines.append,
        floor_file=found,
    )
    return lines


def test_the_row_key_is_read_and_a_bad_value_refuses(tmp_path):
    good = crown_official.registered(
        "f08-ribbed-bracket",
        "2.0",
        path=_registry(tmp_path, {"margin": MARGIN, FLOOR: 0.0, MINIMUM: 0.05}),
    )
    assert good[MINIMUM] == 0.05
    plain = crown_official.registered(
        "f08-ribbed-bracket", "2.0", path=_registry(tmp_path, {"margin": MARGIN})
    )
    assert MINIMUM not in plain
    for bad in (True, 1.5, -0.1, "0.05", None, [0.05], float("nan")):
        path = _registry(tmp_path, {"margin": MARGIN, MINIMUM: bad})
        with pytest.raises(crown_official.CrownOfficialInvalid):
            crown_official.registered("f08-ribbed-bracket", "2.0", path=path)
    path = _registry(tmp_path, {"margin": MARGIN, "score": "A", MINIMUM: 0.05})
    with pytest.raises(crown_official.CrownOfficialInvalid):
        crown_official.registered("f08-ribbed-bracket", "2.0", path=path)


def test_the_first_crown_bar_is_the_larger_of_the_minimum_and_floor_plus_margin(
    tmp_path, restore  # noqa: F811
):
    lines = _install(tmp_path, {"margin": MARGIN, FLOOR: 0.0, MINIMUM: 0.05})
    assert f"{MINIMUM}=0.05" in lines[-1]
    ranked = crown_official.comparator({"baseline_total": None})
    assert ranked["baseline_total"] == pytest.approx(0.05 - MARGIN)
    # a registered floor above minimum - margin wins
    _install(tmp_path, {"margin": MARGIN, FLOOR: 0.3, MINIMUM: 0.05})
    assert crown_official.comparator({"baseline_total": None})["baseline_total"] == 0.3
    # a pack or comparator floor still wins when it is the higher one
    assert crown_official.comparator({"baseline_total": 0.4})["baseline_total"] == 0.4


def test_without_any_floor_the_first_crown_still_waits(tmp_path, restore):  # noqa: F811
    _install(tmp_path, {"margin": MARGIN, MINIMUM: 0.05})
    assert crown_official.comparator({"baseline_total": None})["baseline_total"] is None


def test_a_first_crown_needs_more_than_the_minimum(tmp_path, restore):  # noqa: F811
    _install(tmp_path, {"margin": MARGIN, FLOOR: 0.0, MINIMUM: 0.05})
    # clear of the float edge at exactly 0.05 (0.0414 + 0.0086)
    assert _first(0.049)[0] == bp.NO_WINNER
    assert _first(0.02)[0] == bp.NO_WINNER
    assert _first(0.051)[0] == bp.FIRST_INCUMBENT


@pytest.mark.parametrize(
    ("floor", "below", "above"),
    [
        (0.0, (0.0, 0.0086, 0.03, 0.0499), 0.0501),  # the minimum sets the bar
        (
            0.30,
            (0.0, 0.05, 0.30, 0.3086),
            0.3087,
        ),  # a measured floor above it sets the bar
    ],
)
def test_on_a_mainnet_form_row_no_total_below_the_bar_is_ever_a_first_crown(
    tmp_path, restore, floor, below, above  # noqa: F811
):
    # the relaunch crown rows: a measured floor, margin 0.0086 and minimum_total 0.05; the first crown is decided on the
    # graded TOTAL (the confirmation value is not compared for a first crown: first_crown open_rule_only)
    _install(tmp_path, {"margin": MARGIN, FLOOR: floor, MINIMUM: 0.05})
    for total in below:
        assert _first(total)[0] == bp.NO_WINNER, total
    assert _first(above)[0] == bp.FIRST_INCUMBENT


BOTH = {"number": "A", "first_crown": "open_and_confirmation_bar", "tie": "confirms"}
CONF = crown_official.CONFIRMATION_FLOOR
MEMBERS = crown_official.FLOOR_MEMBERS


def _measured(value):
    return {"status": "MEASURED", "value": value}


def _members(owner_open, owner_conf, starter_open=0.0, starter_conf=-0.2, gates="PASS"):
    return {
        "owner_model": {
            "gates": "PASS",
            "open_total": owner_open,
            "confirmation_total": owner_conf,
        },
        "shipped_starter": {
            "gates": gates,
            "open_total": starter_open,
            "confirmation_total": starter_conf,
        },
    }


def _relaunch_row(open_floor, conf_floor, **members):
    # a mainnet-form relaunch row: floors are the larger floor member's numbers (owner OUTSIDE-REVIEW-RULINGS 2)
    return {
        "margin": MARGIN,
        FLOOR: open_floor,
        CONF: conf_floor,
        MINIMUM: 0.05,
        "confirmation": BOTH,
        MEMBERS: _members(open_floor, conf_floor, **members),
    }


@pytest.mark.parametrize(
    ("conf_floor", "under", "over"),
    [
        (-0.1, (-0.0348, -0.6, 0.0, 0.0499, 0.05), 0.0501),  # the minimum sets the bar
        (0.30, (-0.05, 0.05, 0.3086), 0.3087),  # the same-set floor plus the margin
    ],
)
def test_a_first_crown_needs_the_same_set_bar_on_its_confirmation(
    tmp_path, restore, conf_floor, under, over  # noqa: F811
):
    # owner FIRST-CROWN-NEEDS-CONFIRMATION-TOO amended by OUTSIDE-REVIEW-RULINGS 1a: the confirmation number clears
    # max(0.05, confirmation_floor + margin), the floor measured on the SAME confirmation sets; a negative confirmation
    # never first-crowns; the open total keeps its own bar
    _install(tmp_path, _relaunch_row(0.0, conf_floor))
    assert crown_official.first_crown_bar() == pytest.approx(
        max(conf_floor + MARGIN, 0.05)
    )
    for value in under:
        assert crown_official.confirm(True, _measured(value), None) == (
            "NOT_CONFIRMED",
            crown_official.CROWN_NOT_CONFIRMED,
        ), value
    assert crown_official.confirm(True, _measured(over), None) == ("CONFIRMED", None)
    # the open total still decides first, on its own bar: an open total of 0 is never a first crown
    assert _first(0.0)[0] == bp.NO_WINNER


def test_a_challenger_keeps_the_comparison_with_the_king(
    tmp_path, restore  # noqa: F811
):
    _install(tmp_path, _relaunch_row(0.0, -0.1))
    king = _measured(-0.05)
    assert crown_official.confirm(False, _measured(-0.04), king) == ("CONFIRMED", None)
    assert crown_official.confirm(False, _measured(-0.60), king)[0] == "NOT_CONFIRMED"


def _served(tmp_path, entry):
    path, found = _split(tmp_path, entry)
    return crown_official.registered(
        "f08-ribbed-bracket", "2.0", path=path, floor_file=found, served=True
    )


def _refused(tmp_path, entry):
    with pytest.raises(crown_official.CrownOfficialInvalid) as caught:
        _served(tmp_path, entry)
    return caught.value.args[0]


def test_fail_closed_a_floor_member_failing_a_gate_refuses_the_row(tmp_path):
    # owner OUTSIDE-REVIEW-RULINGS 2: never silently drop a floor member; the row is refused until it is fixed
    entry = _relaunch_row(0.0, -0.1, gates="FAIL")
    assert _refused(tmp_path, entry) == "crown_official_floor_member_failed_gate"


def test_fail_closed_missing_members_or_floors_that_are_not_theirs_refuse(tmp_path):
    good = _relaunch_row(0.2, -0.1)
    assert _served(tmp_path, good)[CONF] == pytest.approx(-0.1)
    no_members = {k: v for k, v in good.items() if k != MEMBERS}
    assert _refused(tmp_path, no_members) == "crown_official_floor_members_missing"
    one_member = {**good, MEMBERS: {"owner_model": good[MEMBERS]["owner_model"]}}
    assert _refused(tmp_path, one_member) == "crown_official_floor_members_missing"
    no_conf = {k: v for k, v in good.items() if k != CONF}
    assert _refused(tmp_path, no_conf) == "crown_official_floor_members_missing"
    lowered = {**good, FLOOR: 0.0}  # the open floor below the owner model's 0.2
    assert _refused(tmp_path, lowered) == "crown_official_floor_not_the_members"
    lowered = {
        **good,
        CONF: -0.2,
    }  # the confirmation floor below the owner model's -0.1
    assert _refused(tmp_path, lowered) == "crown_official_floor_not_the_members"


RULED_OUT = crown_official.FLOOR_MEMBERS_RULED_OUT
LINE = "MOTOR110-FLOOR-IS-5DEC-REGRADE-WINNER"


def _starter_only(starter_open=0.0, starter_conf=-0.2, **extra):
    # owner MOTOR110-FLOOR-IS-5DEC-REGRADE-WINNER: the gate-failing owner model is ruled out by name in the public row
    members = _members(0.9, 0.9, starter_open, starter_conf)
    return {
        "margin": MARGIN,
        FLOOR: starter_open,
        CONF: starter_conf,
        MINIMUM: 0.05,
        "confirmation": BOTH,
        RULED_OUT: {"owner_model": LINE},
        MEMBERS: {"shipped_starter": members["shipped_starter"]},
        **extra,
    }


def test_an_owner_ruled_out_member_leaves_the_kept_members_floors(tmp_path):
    served = _served(tmp_path, _starter_only(0.0, -0.2))
    assert served[CONF] == pytest.approx(-0.2)
    # the exclusion is public and names its owner line; the floors are the starter's
    assert _refused(tmp_path, _starter_only(0.0, -0.2, **{FLOOR: 0.1})) == (
        "crown_official_floor_not_the_members"
    )


def test_a_ruled_out_member_is_never_silent_and_never_both(tmp_path):
    starter = _starter_only()
    silent = {k: v for k, v in starter.items() if k != RULED_OUT}
    assert _refused(tmp_path, silent) == "crown_official_floor_members_missing"
    # ruled out yet still carried: refuses, the private file must hold exactly the kept roles
    carried = {**starter, MEMBERS: _members(0.0, -0.2)}
    assert _refused(tmp_path, carried) == "crown_official_floor_members_missing"
    for bad in (
        {},
        {"owner_model": LINE, "shipped_starter": LINE},
        {"shipped_starter": LINE},  # a floor without the shipped starter refuses
        {"owner_model": ""},
        {"owner_model": "not an owner line"},
        {"another_role": LINE},
        ["owner_model"],
    ):
        assert _refused(tmp_path, {**starter, RULED_OUT: bad}) == (
            "crown_official_entry_malformed"
        ), bad


def test_the_ruled_out_key_is_public_and_allowed_by_the_published_exam():
    assert RULED_OUT in crown_official.ROW_EXTRAS
    assert RULED_OUT not in crown_official.PRIVATE_FLOOR_KEYS


def test_a_starter_only_floor_still_refuses_a_failed_gate_starter(tmp_path):
    failed = _starter_only()
    failed[MEMBERS] = {
        "shipped_starter": {**failed[MEMBERS]["shipped_starter"], "gates": "FAIL"}
    }
    assert _refused(tmp_path, failed) == "crown_official_floor_member_failed_gate"


def test_only_motor_110_rules_a_member_out_the_other_relaunch_rows_keep_both():
    rows = json.loads(crown_official.REGISTRY.read_bytes())["versions"]
    ruling = {name for name, row in rows.items() if RULED_OUT in row}
    assert ruling == {"electric-motor-magnetics 1.10"}
    assert rows["electric-motor-magnetics 1.10"][RULED_OUT] == {"owner_model": LINE}
    for name in ("f08-ribbed-bracket 2.1", "ai-chip-cooling 1.1"):
        assert rows[name]["confirmation"]["first_crown"] == "open_and_confirmation_bar"
