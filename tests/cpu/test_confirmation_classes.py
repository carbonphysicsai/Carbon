"""A version's registered confirmation classes (model-eval 11249; door-code 11246).

RB 2.0's limit part landed no confirmation case (model-eval 11228), so its confirmation sets hold only its hard and
transfer classes. The confirmation registration may name those classes (`pool_version._confirmation` ``classes``).

Claims:
1. With a list, every confirmation set holds exactly those classes, and its number is the family value over the parts
   they make (the rule restricted to those classes), the same rule for every model; the open grade is unchanged.
2. Without a list every set still holds every class of the plan; a listed class must be a plan class.
3. The registration takes only a non-empty, sorted list of distinct names.
4. A sealed part is checked as a sealed part: the open exam's headroom admission counts and part minimums are not
   applied to it, and its cells and anchors are those of its classes. Only a registered list makes the confirmation
   sets a sealed part: without one they are held to every open check, never passed by default (model-eval 14:10Z).

Every class, cell and value here is a synthetic fixture.
"""

from __future__ import annotations

import dataclasses
import statistics
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "scripts" / "dev"))

import test_pool_headroom as headroom
from test_crown_confirmation import _confirmation_sets, _grade
from test_pool_multiclass_regions import (  # noqa: F401  (geometric_v1_stand_in is a fixture)
    geometric_v1_stand_in,
)
from test_pool_physics_score import (
    CELLS,
    EDGE,
    IN,
    STEP,
    _registered,
    _sets,
    rule,
    stand_set,
)
from test_pool_plugin import SHELL
from test_pool_plugin import toy_target as exam_target

from carbon.scoring import pool_exam, pool_version
from carbon.scoring import pool_physics_score as pps
from carbon.scoring import pool_proof_suite as suite

DIGEST = "a" * 64
#: the confirmation classes of these fixtures: the in-range class and the F1 class (the F3 class STEP is left out)
CLASSES = tuple(sorted((IN, EDGE)))


def _two_class_sets():
    return tuple(
        (
            exam_target(f"in{s}k7", 730 + s),
            exam_target(f"edge{s}k7", 740 + s, shell=SHELL),
        )
        for s in range(2)
    )


def _policies(confirming, classes=CLASSES):
    open_sets = _sets()
    policies, material = _registered(open_sets + confirming, threshold=2.5)
    block = {"sets_sha256": DIGEST}
    if classes is not None:
        block["classes"] = classes
    plain = policies
    return open_sets, plain, dataclasses.replace(policies, confirmation=block), material


def _families(physics):
    return {family for family, _names in physics.cells.families}


# ---------------------------------------------------------------- 1. the number over the listed classes


@pytest.mark.usefixtures("geometric_v1_stand_in")
def test_a_class_list_measures_each_set_over_the_parts_its_classes_make(monkeypatch):
    confirming = _two_class_sets()
    open_sets, plain, policies, material = _policies(confirming)
    without, _capture = _grade(open_sets, plain, material)
    seen = []
    real = suite._physics_a_gen

    def recording(specs, predict, used):
        value = real(specs, predict, used)
        seen.append(({spec.target_id for spec in specs}, used.physics, value))
        return value

    monkeypatch.setattr(suite, "_physics_a_gen", recording)
    with_set, capture = _grade(open_sets, policies, material, confirming=confirming)
    assert with_set == without
    found = capture["confirmation"]
    assert found["status"] == "MEASURED" and found["sets"] == 2
    ids = [{spec.target_id for spec in group} for group in confirming]
    mine = [(physics, value) for got, physics, value in seen if got in ids]
    assert len(mine) == 2
    for physics, _value in mine:
        # STEP's family F3 is not among the confirmation parts: F1 alone, the cells of EDGE only
        assert _families(physics) == {"fixture-F1"}
        assert {name for _f, name, _o in physics.cells.scored} == {EDGE}
    assert found["value"] == pytest.approx(statistics.fmean(v for _p, v in mine))
    # the open sets are graded under the whole rule, as before
    opened = [physics for got, physics, _v in seen if got not in ids]
    assert opened
    assert all(_families(p) == {"fixture-F1", "fixture-F3"} for p in opened)
    # no drift (model-eval): the sealed sets inherit the OPEN admission, never their own: the confirmation scored cells
    # are exactly the open set's admitted cells of the listed classes, under the same document
    for physics, _value in mine:
        assert physics.cells.scored == tuple(
            cell for cell in opened[0].cells.scored if cell[1] in CLASSES
        )
        assert physics.cells.sha256 == opened[0].cells.sha256


@pytest.mark.usefixtures("geometric_v1_stand_in")
def test_a_set_holding_a_class_off_the_list_refuses():
    confirming = _confirmation_sets()  # in, edge and step targets
    open_sets, _plain, policies, material = _policies(confirming)
    with pytest.raises(pool_exam.ExamRefused) as refused:
        _grade(open_sets, policies, material, confirming=confirming)
    assert refused.value.code == "confirmation_set_missing_a_registered_class"


# ---------------------------------------------------------------- 2. no list: every class


@pytest.mark.usefixtures("geometric_v1_stand_in")
def test_without_a_list_every_set_still_holds_every_class(monkeypatch):
    confirming = _two_class_sets()
    open_sets, _plain, policies, material = _policies(confirming, classes=None)
    with pytest.raises(pool_exam.ExamRefused) as refused:
        _grade(open_sets, policies, material, confirming=confirming)
    assert refused.value.code == "confirmation_set_missing_a_registered_class"
    full = _confirmation_sets()
    open_sets, _plain, policies, material = _policies(full, classes=None)
    seen = []
    real = suite._physics_a_gen

    def recording(specs, predict, used):
        seen.append(used.physics)
        return real(specs, predict, used)

    monkeypatch.setattr(suite, "_physics_a_gen", recording)
    _result, capture = _grade(open_sets, policies, material, confirming=full)
    assert capture["confirmation"]["status"] == "MEASURED"
    # no list: the confirmation sets are scored under the open sets' admitted cells, all of them
    assert seen and all(physics.cells == seen[0].cells for physics in seen)


@pytest.mark.usefixtures("geometric_v1_stand_in")
def test_without_a_list_the_sets_are_held_to_every_open_check(monkeypatch):
    # model-eval 14:10Z (v2 11483): a sealed set with no registered list never passes its structure check by default;
    # an open check that fails on the confirmation sets refuses the exam (Carbon's), with a list it is not applied
    full = _confirmation_sets()
    ids = {spec.target_id for group in full for spec in group}
    real = pps.attach_cells
    calls = []

    def strict(physics, document, plan, sets, *rest, sealed_part=None, **kwargs):
        named = {spec.target_id for group in sets for spec in group}
        confirming = bool(named) and named <= ids
        calls.append((confirming, sealed_part))
        if confirming and sealed_part is None:
            from carbon.scoring import pool_grader

            raise pool_grader.PoolRefused("open_check_fixture")
        return real(
            physics, document, plan, sets, *rest, sealed_part=sealed_part, **kwargs
        )

    monkeypatch.setattr(pps, "attach_cells", strict)
    open_sets, _plain, policies, material = _policies(full, classes=None)
    with pytest.raises(pool_exam.ExamRefused) as refused:
        _grade(open_sets, policies, material, confirming=full)
    assert refused.value.code == "confirmation_structure_refused:open_check_fixture"
    assert (True, None) in calls
    # with the list the same sets are a sealed part: the open-only checks are not theirs
    calls.clear()
    listed = _two_class_sets()
    ids.clear()
    ids.update(spec.target_id for group in listed for spec in group)
    open_sets, _plain, policies, material = _policies(listed)
    _result, capture = _grade(open_sets, policies, material, confirming=listed)
    assert capture["confirmation"]["status"] == "MEASURED"
    assert (True, frozenset(CLASSES)) in calls


@pytest.mark.usefixtures("geometric_v1_stand_in")
def test_a_listed_class_must_be_a_class_of_the_plan():
    confirming = _two_class_sets()
    open_sets, _plain, policies, material = _policies(
        confirming, classes=(EDGE, "fixture:nowhere")
    )
    with pytest.raises(pool_exam.ExamRefused) as refused:
        _grade(open_sets, policies, material, confirming=confirming)
    assert refused.value.code == "confirmation_class_not_in_the_coverage_plan"


# ---------------------------------------------------------------- 3. the registration


def test_the_pool_constants_take_an_optional_sorted_list_of_distinct_classes():
    rb20 = ["hard_w1", "hard_w3", "transfer_w1", "transfer_w3"]
    assert pool_version._confirmation({"sets_sha256": DIGEST, "classes": rb20}) == {
        "sets_sha256": DIGEST,
        "classes": tuple(rb20),
    }
    assert pool_version._confirmation({"sets_sha256": DIGEST}) == {
        "sets_sha256": DIGEST
    }
    for bad in ([], ["b", "a"], ["a", "a"], ["a", ""], "a", ["a", 1], None):
        with pytest.raises(pool_version.PoolConstantsNotRegistered):
            pool_version._confirmation({"sets_sha256": DIGEST, "classes": bad})
    for bad in (
        {"sets_sha256": DIGEST, "classes": ["a"], "other": 1},
        {"sets_sha256": DIGEST, "classes": pool_version.HUMAN_INPUT},
        {"classes": ["a"]},
    ):
        with pytest.raises(pool_version.PoolConstantsNotRegistered):
            pool_version._confirmation(bad)


# ---------------------------------------------------------------- 4. a sealed part's structure


def test_a_sealed_part_is_not_held_to_the_open_exams_admission_counts():
    specs, plan = stand_set()
    wrong_n = headroom.admission_doc([headroom.cell("fixture-F1", EDGE, "f", 8.0, n=5)])
    physics = headroom.headroom_rule(wrong_n)
    with pytest.raises(pps.PhysicsRefused, match="n_is_not_the_exams_case_count"):
        pps.attach_cells(physics, wrong_n, plan, (tuple(specs),))
    sealed = pps.attach_cells(
        physics, wrong_n, plan, (tuple(specs),), sealed_part=frozenset(plan.classes)
    )
    assert sealed.cells.scored == (("fixture-F1", EDGE, "f"),)


def test_a_sealed_part_keeps_its_parts_but_not_their_minimums():
    plan = SimpleNamespace(class_of=lambda target_id: EDGE)
    cells = SimpleNamespace(
        families=(("hard", (EDGE,)),), scored=(("hard", EDGE, "f"),)
    )
    one = SimpleNamespace(
        target_id="a", outputs=("f",), designs=((0.1,),), agen=(0,), conditions={}
    )
    rule_parts = SimpleNamespace(parts=(("hard", 3),), typed_outputs=None)
    with pytest.raises(pps.PhysicsRefused, match="too_few_designs:hard"):
        pps.check_parts(rule_parts, cells, plan, ((one,),))
    pps.check_parts(rule_parts, cells, plan, ((one,),), minimums=False)
    empty = SimpleNamespace(families=(("hard", (EDGE,)),), scored=())
    with pytest.raises(pps.PhysicsRefused, match="part_has_no_admitted_cell:hard"):
        pps.check_parts(rule_parts, empty, plan, ((one,),), minimums=False)


def test_the_sealed_part_rule_keeps_only_its_classes_cells_and_anchors():
    attached = dataclasses.replace(rule(), cells=pps.cell_map(CELLS))
    restricted = pps.sealed_part_rule(attached, {EDGE, IN})
    assert _families(restricted) == {"fixture-F1"}
    assert {name for _f, name, _o in restricted.cells.scored} == {EDGE}
    assert restricted.cells.sha256 == attached.cells.sha256
    every = pps.sealed_part_rule(attached, {IN, EDGE, STEP})
    assert every.cells == attached.cells
    admission = pps.headroom_admission(headroom.DOC, headroom.headroom_rule())
    kept = pps.sealed_part_rule(
        dataclasses.replace(headroom.headroom_rule(), cells=admission), {STEP}
    )
    # the admitted cells and their anchors are the open admission's, unchanged, for the kept classes
    assert kept.cells.anchors == tuple(
        item for item in admission.anchors if item[0][1] == STEP
    )
    assert kept.cells.anchors and kept.cells.scored == tuple(
        cell for cell in admission.scored if cell[1] == STEP
    )
    assert all(cell[1] == STEP for cell in kept.cells.not_admitted)
