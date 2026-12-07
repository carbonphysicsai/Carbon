"""A registered cell floor ``floor_u`` (owner, 5 Dec 2026: top-end credit to 0.25 U for the relaunch versions).

A headroom version may register ``floor_u`` F (0 < F <= 1): each case's error in its CELL SCORE is floored at F instead
of 1 U, and the skill is ln(A / E) / ln(A / F) (linear: (A - E) / (A - F)), so S = 1 at E = F. No registration (every
version today) is 1 U and today's skill exactly, bit for bit. The admission and the in-range gate never read it; a
typed output keeps its own 1 U form, so the floor and typed outputs never mix. The published text states the floor.
"""

from __future__ import annotations

import copy
import dataclasses
import json
import math

import pytest
import test_pool_physics_score as physics_tests
from test_accuracy_only_exam import _entry
from test_pool_physics_score import EDGE
from test_pool_typed_outputs import REC

from carbon.challenge_registry import published_exam
from carbon.scoring import pool_physics_score as pps
from carbon.scoring import pool_version


def _rule(floor=None, anchor=8.0, form=None):
    import test_pool_headroom as headroom

    doc = headroom.admission_doc([headroom.cell("fixture-F1", EDGE, "f", anchor)])
    rule = dataclasses.replace(headroom.headroom_rule(doc), floor_u=floor)
    return rule if form is None else dataclasses.replace(rule, skill_form=form)


def test_no_floor_is_today_bit_for_bit():
    rule = _rule()
    assert rule.floor_u is None
    assert [pps.floored(rule, e) for e in (0.1, 0.5, 1.0, 3.0)] == [1.0, 1.0, 1.0, 3.0]
    for error in (1.0, 1.5, 2.0, 7.9, 8.0, 40.0):
        today = math.log(8.0 / error) / math.log(8.0)
        assert pps.skill(rule, 8.0, error) == min(1.0, max(0.0, today))
        linear = dataclasses.replace(rule, skill_form="linear")
        assert pps.skill(linear, 8.0, error) == min(1.0, max(0.0, (8.0 - error) / 7.0))


def test_a_floor_moves_the_top_of_the_cell_score_to_f():
    rule = _rule(0.25)
    assert [pps.floored(rule, e) for e in (0.1, 0.25, 0.5, 3.0)] == [
        0.25,
        0.25,
        0.5,
        3.0,
    ]
    assert pps.skill(rule, 8.0, 0.25) == 1.0
    assert pps.skill(rule, 8.0, 8.0) == 0.0
    assert pps.skill(rule, 8.0, 1.0) == math.log(8.0) / math.log(8.0 / 0.25)
    linear = _rule(0.25, form="linear")
    assert pps.skill(linear, 8.0, 1.0) == (8.0 - 1.0) / (8.0 - 0.25)
    # the reference's own accuracy (E = 1 U) is now 0.6 of the way, not the top: headroom above it
    assert 0.5 < pps.skill(rule, 8.0, 1.0) < 1.0


def test_a_floor_keeps_the_row_cap():
    rule = dataclasses.replace(_rule(0.25), row_cap_u=20.0)
    assert [pps.floored(rule, e) for e in (0.1, 7.0, 1e6)] == [0.25, 7.0, 20.0]


def test_the_rule_accepts_a_registered_floor():
    pps.check_rule(_rule(0.25))
    pps.check_rule(_rule(1.0))
    pps.check_rule(_rule(1))


@pytest.mark.parametrize(
    "floor", [0, 0.0, -0.25, 1.5, True, "0.25", float("inf"), float("nan")]
)
def test_a_malformed_floor_refuses(floor):
    with pytest.raises(pps.PhysicsRefused, match="headroom_floor_invalid"):
        pps.check_rule(_rule(floor))


def test_a_floor_needs_headroom_scoring_and_no_typed_output():
    plain = dataclasses.replace(physics_tests.rule(), floor_u=0.25)
    with pytest.raises(pps.PhysicsRefused, match="headroom_floor_invalid"):
        pps.check_rule(plain)
    with pytest.raises(pps.PhysicsRefused, match="headroom_floor_invalid"):
        pps.check_rule(dataclasses.replace(_rule(0.25), typed_outputs=(REC,)))


@pytest.fixture
def read(tmp_path):
    def run(change=lambda entry: None):
        document = json.loads(pool_version.CONSTANTS.read_bytes())
        entry = _entry()
        change(entry)
        path = tmp_path / "pool_constants.json"
        path.write_text(json.dumps({**document, "versions": {"fixture 9.9": entry}}))
        return path

    return run


def test_the_registration_reads_the_floor(read):
    path = read(lambda e: e["physics"].update(floor_u=0.25))
    policies = pool_version.registered_policies("fixture", "9.9", path=path)
    assert policies.physics.floor_u == 0.25
    plain = pool_version.registered_policies("fixture", "9.9", path=read())
    assert plain.physics.floor_u is None


@pytest.mark.parametrize("floor", [None, 0.0, 2.0, "0.25", "HUMAN_INPUT"])
def test_a_malformed_registered_floor_refuses(read, floor):
    path = read(lambda e: e["physics"].update(floor_u=floor))
    with pytest.raises(pool_version.PoolConstantsNotRegistered):
        pool_version.registered_policies("fixture", "9.9", path=path)


def test_the_published_text_states_the_floor_and_is_unchanged_without_one():
    plain = published_exam.registration(published_exam.ACCURACY_PARTS, _entry())
    assert "floor_u" not in plain["a"]
    text = published_exam._cells_text(plain)
    assert "floored at 1 U" in text and "ln(A_c / E) / ln(A_c)," in text
    assert "1 = the reference's own accuracy." in text
    row = copy.deepcopy(_entry())
    row["physics"]["floor_u"] = 0.25
    floored = published_exam.registration(published_exam.ACCURACY_PARTS, row)
    assert floored["a"]["floor_u"] == 0.25
    text = published_exam._cells_text(floored)
    assert "floored at 0.25 U" in text and "ln(A_c / E) / ln(A_c / 0.25)," in text
    assert "1 = an error of 0.25 U." in text


@pytest.mark.parametrize("floor", [0.0, 1.5, "0.25"])
def test_a_published_row_with_a_bad_floor_refuses(floor):
    row = copy.deepcopy(_entry())
    row["physics"]["floor_u"] = floor
    with pytest.raises(Exception, match="constants_not_accuracy_parts"):
        published_exam.registration(published_exam.ACCURACY_PARTS, row)
