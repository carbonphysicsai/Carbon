"""Harsher scoring of misses (owner, 5 Dec 2026, HARSHER-MISSES-FORM-CONFIRMED; the relaunch versions only).

A headroom version may register ``cell_error: "arithmetic"`` (a cell's error E_c is the arithmetic mean of its floored
case errors, so one big miss counts in proportion) and, on an ``a_only`` version, ``cell_low`` in [-1, 0) (a cell worse
than the best classical fit scores below 0, down to ``cell_low``), with the exam total floored at 0. No registration
(every live version) is the geometric mean, cells clipped at 0 and the total as composed, bit for bit. The published
text states the form.

Synthetic fixtures only.
"""

from __future__ import annotations

import copy
import dataclasses
import json
import math

import pytest
import test_pool_headroom as headroom
from test_accuracy_only_exam import _entry
from test_pool_physics_score import EDGE
from test_pool_typed_outputs import REC

from carbon.challenge_registry import published_exam
from carbon.scoring import pool_physics_score as pps
from carbon.scoring import pool_version


def _rule(cell_error=None, cell_low=None, total_rule="a_only"):
    doc = headroom.admission_doc([headroom.cell("fixture-F1", EDGE, "f", 8.0)])
    return dataclasses.replace(
        headroom.headroom_rule(doc),
        total_rule=total_rule,
        cell_error=cell_error,
        cell_low=cell_low,
    )


def test_no_registration_is_today_bit_for_bit():
    rule = _rule()
    pps.check_rule(rule)
    for ratio in (0.1, 1.0, 3.0, 250.0):
        assert pps._case_atom(rule, ratio) == math.log(max(ratio, 1.0))
    total = sum(pps._case_atom(rule, r) for r in (1.0, 2.0, 100.0))
    assert pps.cell_error(rule, total, 3) == math.exp(total / 3)
    assert pps.skill(rule, 8.0, 64.0) == 0.0
    for value in (-0.3, 0.0, 0.42):
        assert pps.floor_total(rule, value) == value
    assert pps.floor_total(None, -0.3) == -0.3


def test_the_arithmetic_mean_counts_a_big_miss_in_proportion():
    rule = _rule("arithmetic")
    pps.check_rule(rule)
    errors = (1.0, 1.0, 100.0)
    total = sum(pps._case_atom(rule, r) for r in errors)
    assert pps.cell_error(rule, total, 3) == 34.0
    geometric = _rule()
    log_total = sum(pps._case_atom(geometric, r) for r in errors)
    assert pps.cell_error(geometric, log_total, 3) == pytest.approx(100 ** (1 / 3))
    # each case is still floored first
    assert pps._case_atom(rule, 0.1) == 1.0


def test_negative_cells_down_to_the_registered_low_and_a_total_never_below_0():
    rule = _rule("arithmetic", -1)
    pps.check_rule(rule)
    assert pps.skill(rule, 8.0, 8.0) == 0.0
    assert pps.skill(rule, 8.0, 16.0) == pytest.approx(-1 / 3)
    assert pps.skill(rule, 8.0, 64.0) == pytest.approx(-1.0)
    assert pps.skill(rule, 8.0, 1e6) == -1.0
    assert pps.skill(rule, 8.0, 1.0) == 1.0
    assert pps.floor_total(rule, -0.2) == 0.0
    assert pps.floor_total(rule, 0.3) == 0.3
    # a value that is not a number is never floored into a finite 0: it stays as it is for the finite checks
    assert math.isnan(pps.floor_total(rule, float("nan")))
    assert pps.floor_total(rule, float("-inf")) == float("-inf")


def test_the_confirmation_value_stays_raw_so_a_worse_challenger_is_not_confirmed(
    monkeypatch,
):
    # only the exam TOTAL is floored (HARSHER-MISSES-FORM-CONFIRMED): the crown's confirmation number keeps its sign,
    # so a challenger below a king below 0 never ties him at 0 (v2: a floor here would confirm it under tie "confirms")
    from carbon.challenge_validator import crown_official
    from carbon.scoring import pool_exam, pool_grader, pool_plugin

    rule = _rule("arithmetic", -1)
    policies = type("P", (), {"physics": rule})()
    monkeypatch.setattr(pool_plugin, "pool_predictor", lambda *a: None)
    monkeypatch.setattr(pool_grader, "agen_predictions_valid", lambda *a: True)
    monkeypatch.setattr(pps, "answer_check", lambda physics: None)
    values = iter((-0.70, -0.50, -0.06, -0.04))
    monkeypatch.setattr(pool_exam.suite, "_physics_a_gen", lambda *a: next(values))
    sets = {"sets_sha256": "e" * 64}
    groups = [["a"], ["b"]]
    challenger = pool_exam.confirmation_value(groups, None, None, policies, sets)
    king = pool_exam.confirmation_value(groups, None, None, policies, sets)
    assert challenger["value"] == pytest.approx(-0.60)
    assert king["value"] == pytest.approx(-0.05)
    monkeypatch.setattr(
        crown_official,
        "confirmation_rule",
        lambda: {"number": "A", "tie": "confirms", "first_crown": "open_rule_only"},
    )
    monkeypatch.setattr(crown_official, "_confirmation_status", lambda r: r["status"])
    assert crown_official.confirm(False, challenger, king) == (
        "NOT_CONFIRMED",
        crown_official.CROWN_NOT_CONFIRMED,
    )


@pytest.mark.parametrize("cell_error", ["geometric", "mean", True, 1])
def test_a_malformed_cell_error_refuses(cell_error):
    with pytest.raises(pps.PhysicsRefused, match="headroom_cell_error_invalid"):
        pps.check_rule(_rule(cell_error))


@pytest.mark.parametrize("low", [0, 0.0, -1.5, 0.5, True, "-1", float("nan")])
def test_a_malformed_cell_low_refuses(low):
    with pytest.raises(pps.PhysicsRefused, match="headroom_cell_low_invalid"):
        pps.check_rule(_rule("arithmetic", low))


def test_negative_cells_need_an_a_only_headroom_version_without_typed_outputs():
    with pytest.raises(pps.PhysicsRefused, match="headroom_cell_low_invalid"):
        pps.check_rule(_rule("arithmetic", -1, total_rule="half_a_half_d"))
    typed = dataclasses.replace(_rule(None, -1), typed_outputs=(REC,))
    with pytest.raises(pps.PhysicsRefused, match="headroom_cell_low_invalid"):
        pps.check_rule(typed)
    typed = dataclasses.replace(_rule("arithmetic"), typed_outputs=(REC,))
    with pytest.raises(pps.PhysicsRefused, match="headroom_cell_error_invalid"):
        pps.check_rule(typed)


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


def test_the_registration_reads_the_form(read):
    path = read(lambda e: e["physics"].update(cell_error="arithmetic", cell_low=-1))
    physics = pool_version.registered_policies("fixture", "9.9", path=path).physics
    assert (physics.cell_error, physics.cell_low) == ("arithmetic", -1)
    plain = pool_version.registered_policies("fixture", "9.9", path=read()).physics
    assert (plain.cell_error, plain.cell_low) == (None, None)


@pytest.mark.parametrize(
    "change",
    [
        {"cell_error": "geometric"},
        {"cell_error": None},
        {"cell_error": "HUMAN_INPUT"},
        {"cell_low": 0},
        {"cell_low": -2},
        {"cell_low": None},
    ],
)
def test_a_malformed_registered_form_refuses(read, change):
    path = read(lambda e: e["physics"].update(change))
    with pytest.raises(pool_version.PoolConstantsNotRegistered):
        pool_version.registered_policies("fixture", "9.9", path=path)


def test_the_published_text_states_the_form_and_is_unchanged_without_it():
    plain = published_exam.registration(published_exam.ACCURACY_PARTS, _entry())
    assert "cell_error" not in plain["a"] and "cell_low" not in plain["a"]
    text = published_exam._cells_text(plain)
    assert "E is the geometric mean of your model's |err| / U" in text
    assert "clipped to 0..1: 0 = no better than the best classical fit, " in text
    assert "below 0" not in text
    row = copy.deepcopy(_entry())
    row["physics"].update(cell_error="arithmetic", cell_low=-1)
    harsh = published_exam.registration(published_exam.ACCURACY_PARTS, row)
    assert harsh["a"]["cell_error"] == "arithmetic" and harsh["a"]["cell_low"] == -1
    text = published_exam._cells_text(harsh)
    assert "E is the arithmetic mean of your model's |err| / U" in text
    assert "clipped to -1..1" in text
    assert "The exam TOTAL is never below 0." in text


@pytest.mark.parametrize("change", [{"cell_error": "geometric"}, {"cell_low": 0}])
def test_a_published_row_with_a_bad_form_refuses(change):
    row = copy.deepcopy(_entry())
    row["physics"].update(change)
    with pytest.raises(Exception, match="constants_not_accuracy_parts"):
        published_exam.registration(published_exam.ACCURACY_PARTS, row)
