"""Owner COOLING11-FIX-ZERO-AND-SCORE-SAME-CELLS (6 Dec 2026), AI Chip Cooling 1.1 only: the registered anchor floor
(`PhysicsRule.anchor_floor_u`).

Claims:
1. under it, a cell is admitted on its registered tests (V) and n >= n_min alone: no headroom re-check (A_c > 1,
   H_min, H_lo), a cell short of n_min is report-only (never a refusal of the whole document), and its anchor is
   max(A_c, floor), so the log skill stays defined against a strong classical zero;
2. without it (every other version) the same document refuses exactly as before;
3. the registered report-only cells stay withdrawn;
4. the floor must exceed the cell floor, needs headroom scoring and no typed outputs;
5. the pool-constants row and the published row read it; the miner text says how the cells are admitted;
6. no other registered version carries it.

Synthetic fixtures only.
"""

from __future__ import annotations

import dataclasses
import json
import math

import pytest
import test_pool_headroom as headroom
import test_pool_physics_score as physics_tests
from test_accuracy_only_exam import _entry
from test_pool_physics_score import EDGE, STEP
from test_pool_typed_outputs import REC

from carbon.challenge_registry import published_exam
from carbon.scoring import pool_physics_score as pps
from carbon.scoring import pool_version

V = {"V": "PASS"}
FAIL_V = {"V": "FAIL"}


def _cell(family, name, output, anchor, *, lo=None, n=20, tests=V):
    return headroom.cell(family, name, output, anchor, lo=lo, n=n, tests=tests)


DOC = headroom.admission_doc(
    [
        # a strong classical zero: A_c below 1 U, its lower bound lower still
        _cell("fixture-F1", EDGE, "f", 0.6, lo=0.4),
        _cell("fixture-F1", EDGE, "g", 6.0, lo=5.0),
        # too few designs: report-only
        _cell("fixture-F3", STEP, "f", 3.0, n=5),
        # no valid reference answers: report-only
        _cell("fixture-F3", STEP, "g", 9.0, tests=FAIL_V),
    ]
)


def _rule(**changes):
    base = headroom.headroom_rule()
    fields = {
        "n_min": 12,
        "admission_tests": ("V",),
        "floor_u": 0.25,
        "anchor_floor_u": 1.0,
        "total_rule": "a_only",
        **changes,
    }
    return dataclasses.replace(base, **fields)


def test_cells_are_admitted_on_v_and_n_with_the_anchor_floored():
    rule = _rule()
    pps.check_rule(rule)
    admission = pps.headroom_admission(DOC, rule)
    assert admission.scored == (
        ("fixture-F1", EDGE, "f"),
        ("fixture-F1", EDGE, "g"),
    )
    assert admission.not_admitted == (
        ("fixture-F3", STEP, "f"),
        ("fixture-F3", STEP, "g"),
    )
    # floored; above the floor, its own
    assert admission.anchor(("fixture-F1", EDGE, "f")) == 1.0
    assert admission.anchor(("fixture-F1", EDGE, "g")) == 6.0


def test_without_the_floor_the_same_document_refuses_as_before():
    with pytest.raises(
        pps.PhysicsRefused, match="headroom_verdict_contradicts_the_thresholds"
    ):
        pps.headroom_admission(DOC, _rule(anchor_floor_u=None))


def test_a_registered_report_only_cell_stays_withdrawn():
    rule = _rule(report_only_cells=((EDGE, "g"),))
    admission = pps.headroom_admission(DOC, rule)
    assert admission.scored == (("fixture-F1", EDGE, "f"),)
    assert ("fixture-F1", EDGE, "g") in admission.not_admitted


def test_the_skill_is_defined_at_the_floored_anchor():
    rule = _rule()
    # the cell floor: full credit; no better than the floored zero: none
    assert pps.skill(rule, 1.0, 0.25) == pytest.approx(1.0)
    assert pps.skill(rule, 1.0, 1.0) == pytest.approx(0.0)
    assert pps.skill(rule, 1.0, 0.5) == pytest.approx(math.log(2) / math.log(4))
    assert pps.skill(rule, 1.0, 4.0) == 0.0  # clipped (no cell_low registered here)
    low = _rule(cell_low=-1)
    assert pps.skill(low, 1.0, 4.0) == -1.0


@pytest.mark.parametrize(
    "changes",
    [
        {"anchor_floor_u": 0.25},  # not above the cell floor: ln(A / F) would be 0
        {"anchor_floor_u": 1.0, "floor_u": None},  # the cell floor is then 1 U
        {"anchor_floor_u": float("nan")},
        {"anchor_floor_u": "1"},
        {"anchor_floor_u": True},
        {"anchor_floor_u": 2.0, "floor_u": None, "typed_outputs": (REC,)},
    ],
)
def test_the_floor_is_guarded(changes):
    with pytest.raises(pps.PhysicsRefused, match="headroom_anchor_floor_invalid"):
        pps.check_rule(_rule(**changes))


def test_the_floor_needs_headroom_scoring():
    plain = dataclasses.replace(physics_tests.rule(), anchor_floor_u=1.0)
    with pytest.raises(pps.PhysicsRefused, match="headroom_anchor_floor_invalid"):
        pps.check_rule(plain)


@pytest.fixture
def read(tmp_path):
    def run(change=lambda entry: None):
        document = json.loads(pool_version.CONSTANTS.read_bytes())
        entry = _entry()
        change(entry)
        path = tmp_path / "pool_constants.json"
        path.write_text(json.dumps({**document, "versions": {"fixture 9.9": entry}}))
        return path, entry

    return run


def test_the_registration_reads_the_floor(read):
    def floored(entry):
        entry["physics"].update(anchor_floor_u=1, floor_u=0.25, admission_tests=["V"])

    path, entry = read(floored)
    policies = pool_version.registered_policies("fixture", "9.9", path=path)
    assert policies.physics.anchor_floor_u == 1
    plain_path, _ = read()
    plain = pool_version.registered_policies("fixture", "9.9", path=plain_path)
    assert plain.physics.anchor_floor_u is None
    own = published_exam.registration(published_exam.ACCURACY_PARTS, entry)
    assert own["a"]["anchor_floor_u"] == 1
    text = published_exam._cells_text(own)
    assert "whose reference answers are valid, on at least 12 cases" in text
    assert (
        "the zero line's error there (the best of the registered baselines), "
        "counted as at least 1 U" in text
    )
    assert "measurably weak" not in text


@pytest.mark.parametrize("value", [0.25, 0.1, "HUMAN_INPUT", None])
def test_a_bad_registered_floor_refuses(read, value):
    def floored(entry):
        entry["physics"].update(anchor_floor_u=value, floor_u=0.25)
        del entry["physics"]["row_cap_u"]

    path, _ = read(floored)
    with pytest.raises(pool_version.PoolConstantsNotRegistered):
        pool_version.registered_policies("fixture", "9.9", path=path)


def test_no_other_registered_version_carries_the_floor():
    document = json.loads(pool_version.CONSTANTS.read_bytes())
    carrying = sorted(
        name
        for name, row in document["versions"].items()
        if "anchor_floor_u" in (row.get("physics") or {})
    )
    assert carrying in ([], ["ai-chip-cooling 1.1"])


#: The RB 2.1 and Motor 1.10 pool-constants rows (canonical JSON sha256) at the relaunch tip before the Cooling 1.1
#: re-seal: the Cooling row's edit leaves them, and so their registered rules, unchanged.
UNCHANGED_ROWS = {
    "f08-ribbed-bracket 2.1": "69c623290e9b90ccf8e38094c814c2d15e13ab87b16eefd40fbb1ac665219457",
    "electric-motor-magnetics 1.10": "bf267708b768c671ad286cefbcfea83eb1fd5b2a727bc077a7bf9cecae0f2e6f",
}


@pytest.mark.parametrize("name", sorted(UNCHANGED_ROWS))
def test_the_cooling_reseal_leaves_rb_and_motor_unchanged(name):
    import hashlib

    row = json.loads(pool_version.CONSTANTS.read_bytes())["versions"][name]
    canonical = json.dumps(row, sort_keys=True, separators=(",", ":")).encode()
    assert hashlib.sha256(canonical).hexdigest() == UNCHANGED_ROWS[name]
    challenge_id, version = name.rsplit(" ", 1)
    policies = pool_version.registered_policies(challenge_id, version)
    assert policies.physics.anchor_floor_u is None
