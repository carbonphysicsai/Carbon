"""An exam scored by accuracy alone, in registered parts (owner SCORING-3PART-ACCURACY, 24 Nov 2026).

Claims:
- a pool-only version with its own row check and the total ``a_only`` grades with no menu: A is the mean over its parts, D is
  A, and no pack cap on D can touch it;
- the row-independence re-check a menu version runs is kept: the same keyed plan, read as a mandatory gate;
- a part that is not in the sealed document, has no admitted cell or holds too few DISTINCT designs is refused by name, at
  the grade and at the build; a document with an unregistered part refuses too;
- menu and row check exclude each other, and every version that registers neither new block is unchanged;
- the receiver runs the re-check for such a version and holds no crown for it.

Every target, case, key and value here is a SYNTHETIC fixture (the toy targets of test_pool_plugin).
"""

from __future__ import annotations

import dataclasses
import importlib.util
import json
import statistics
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

import test_pool_physics_score as physics_tests
from test_pool_accuracy_only import _accuracy_sets
from test_pool_exam import ARGUMENTS, CEILING, FAST, exam_rows, toy_binding
from test_pool_menu import KEY, _tasks
from test_pool_menu import _rule as menu_rule
from test_pool_multiclass_regions import (  # noqa: F401  (geometric_v1_stand_in is a fixture)
    geometric_v1_stand_in,
)
from test_pool_physics_score import EDGE, STEP, _registered
from test_pool_plugin import good_serve

from carbon.challenge_validator import crown_hold, lean_recipe_retention
from carbon.scoring import (
    dual_score,
    f08_20_dual_pack,
    motor19_pool_only,
    pool_exam,
    pool_menu,
    pool_version,
)
from carbon.scoring import pool_physics_score as pps

ROW = pool_menu.RowCheckRule(rowcheck=(0.0, 1e-12, 3), epoch="E1")
CELLS = {
    "schema": pps.SCORING_CELLS_SCHEMA,
    "families": {"hard": [EDGE], "limit": [STEP]},
    "scored": [
        ["hard", EDGE, "f"],
        ["hard", EDGE, "g"],
        ["limit", STEP, "f"],
    ],
}


def _policies(the_sets, *, cells=CELLS, parts=(), **change):
    policies, material = _registered(the_sets, 2.5)
    rule = dataclasses.replace(
        physics_tests.rule(threshold=2.5, cells=cells, total_rule="a_only"),
        target_kind="accuracy_only",
        parts=parts,
    )
    policies = dataclasses.replace(
        policies, physics=rule, pool_only=True, row_check=ROW, **change
    )
    return policies, {**material, "scoring_cells": cells}


def _rows(the_sets):
    return [r for r in exam_rows(the_sets) if r["cohort"] == pool_exam.POOL_COHORT]


def _grade(the_sets, policies, material, *, again=None, **arguments):
    rows = _rows(the_sets)
    outputs = good_serve([r["inputs"] for r in rows])
    positions = pool_menu.rowcheck_plan(len(rows), 3, KEY, epoch="E1")
    capture = {}
    arguments = {
        "menu_rowcheck": {
            "positions": positions,
            "outputs": (
                [list(outputs[i]) for i in positions]
                if again is None
                else again([list(outputs[i]) for i in positions])
            ),
        },
        "menu_rowcheck_key": KEY,
        **arguments,
    }
    result = pool_exam.measure_pool(
        binding=toy_binding(),
        sets=the_sets,
        policies=policies,
        bank_rows=rows,
        outputs=outputs,
        repeats=[outputs, outputs],
        base_measure=_no_base_measure,
        base_arguments=ARGUMENTS,
        speed_call_seconds=FAST,
        ceiling_seconds=CEILING,
        capture=capture,
        **arguments,
        **material,
    )
    return result, capture


def _no_base_measure(**_kwargs):
    raise AssertionError("a pool-only version must never run a base measure")


# -- the grade --------------------------------------------------------------------------------------------------------------


@pytest.mark.usefixtures("geometric_v1_stand_in")
def test_the_total_is_the_mean_over_the_parts_and_nothing_else(monkeypatch):
    the_sets = _accuracy_sets(per_class=2)
    seen = []
    real = pps.compose

    def recording(contributions, rule=None):
        value = real(contributions, rule)
        seen.append(value)
        return value

    monkeypatch.setattr(pps, "compose", recording)
    policies, material = _policies(the_sets)
    result, capture = _grade(the_sets, policies, material)
    assert list(result["gates"]) == [
        pool_exam.ROW_GATE,
        pool_exam.PHYSICS_GATE,
        pool_exam.SPEED_GATE,
        pool_exam.ACCURACY_GATE,
    ]
    assert all(result["gates"].values())
    assert result["A"] == pytest.approx(statistics.fmean(seen[: len(the_sets)]))
    assert result["D"] == result["A"]
    assert result["pool"]["total_rule"] == "a_only"
    assert result["pool"]["set_totals"] == pytest.approx(seen[: len(the_sets)])
    assert "menu" not in result["pool"]
    # the standard error recomposes the same total with no d anywhere
    basis = capture["se_basis"]
    assert all(t["d"] is None for group in basis["sets"] for t in group)
    assert pool_exam.total_of_targets(basis, basis["sets"]) == pytest.approx(
        result["A"], abs=1e-12
    )
    spread, _sizes = pool_exam.target_bootstrap_se(basis, "sha256:" + "cd" * 32)
    assert spread >= 0


def _design_basis(classes, *, cases=5):
    """A made-up basis: each class's designs, each design's cases all answering with its one value (the clustering)."""
    units = [
        {"d": None, "region": name, "cells": {(name, name, "f"): (cases * v, cases)}}
        for name, values in classes.items()
        for v in values
    ]
    return {
        "gated": False,
        "physics": True,
        "a_only": True,
        "physics_rule": None,
        "c": None,
        "a_sets": [0.0],
        "classes": list(classes),
        "designs": True,
        "sets": [units],
    }


def test_the_standard_error_of_a_design_clustered_part_is_the_design_level_one():
    """The cases of one design move together, so the number of cases is no evidence: the SE is that of the design means
    (each part's s / sqrt(designs), a third of each in the total), and it does not shrink with more cases a design.
    """
    import random

    rng = random.Random(7)
    classes = {
        name: [rng.gauss(0.6, 0.1) for _ in range(30)] for name in ("a", "b", "c")
    }
    expected = sum(statistics.variance(v) / len(v) for v in classes.values()) ** 0.5 / 3
    key = "sha256:" + "cd" * 32
    for cases in (1, 5, 50):
        spread, sizes = pool_exam.target_bootstrap_se(
            _design_basis(classes, cases=cases), key, resamples=4000
        )
        assert sizes == [90]
        assert spread == pytest.approx(expected, rel=0.06)
    # the crown margin reads it as three spreads: never near 0 for a part held in one target
    assert 3 * spread > 0.01


def test_a_class_of_too_few_designs_refuses_and_never_reads_as_no_spread():
    key = "sha256:" + "cd" * 32
    values = [0.1, 0.5, 0.9, 0.2]
    with pytest.raises(pool_exam.ExamRefused) as caught:
        pool_exam.target_bootstrap_se(
            _design_basis({"a": values, "b": values[:3]}), key
        )
    assert caught.value.code == "too_few_designs:b"
    spread, _sizes = pool_exam.target_bootstrap_se(
        _design_basis({"a": values, "b": values}), key
    )
    assert spread > 0


@pytest.mark.usefixtures("geometric_v1_stand_in")
def test_the_basis_holds_each_classs_distinct_designs_and_the_same_total():
    the_sets = _accuracy_sets(per_class=2)
    policies, material = _policies(the_sets)
    result, capture = _grade(the_sets, policies, material)
    basis = capture["se_basis"]
    assert basis["designs"] is True
    plan = pool_exam.attach_coverage_plan(
        policies,
        material[pool_version.COVERAGE_PLAN],
        material[pool_version.COVERAGE_PLAN_SUMS],
        the_sets,
    ).optimizer.coverage_plan
    for group in basis["sets"]:
        assert {t["region"] for t in group} == {EDGE, STEP}
        assert all(n for t in group for _total, n in t["cells"].values())
    cases = [
        sum(
            len(spec.agen)
            for spec in specs
            if plan.class_of(spec.target_id) in (EDGE, STEP)
        )
        for specs in the_sets
    ]
    held = [
        sum(max(n for _total, n in t["cells"].values()) for t in group)
        for group in basis["sets"]
    ]
    assert held == cases
    assert pool_exam.total_of_targets(basis, basis["sets"]) == pytest.approx(
        result["A"], abs=1e-12
    )


@pytest.mark.usefixtures("geometric_v1_stand_in")
def test_no_resample_of_the_standard_error_can_lose_a_part(monkeypatch):
    """The score is a mean over parts: a resample that dropped every target of a class would drop a part and reweight the
    others, and the margin a crown is judged by is a multiple of this spread."""
    the_sets = _accuracy_sets(per_class=2)
    policies, material = _policies(the_sets)
    _result, capture = _grade(the_sets, policies, material)
    basis = capture["se_basis"]
    assert len(set(basis["classes"])) == 3
    drawn = []
    real = pool_exam.total_of_targets

    def recording(given, sets):
        drawn.append([{t["region"] for t in group} for group in sets])
        return real(given, sets)

    monkeypatch.setattr(pool_exam, "total_of_targets", recording)
    pool_exam.target_bootstrap_se(basis, "sha256:" + "ab" * 32, resamples=50)
    assert len(drawn) == 50
    # every class that scores, in every draw (the third class of the fixture holds no scored cell)
    assert all(group == {EDGE, STEP} for sets in drawn for group in sets)


@pytest.mark.usefixtures("geometric_v1_stand_in")
def test_a_part_of_one_cell_weighs_as_much_as_a_part_of_two():
    """Equal parts, whatever the number of cells in each: the value is the mean over the parts' own means."""
    the_sets = _accuracy_sets()
    policies, material = _policies(the_sets)
    attached = pool_exam.attach_physics(
        pool_exam.attach_coverage_plan(
            policies,
            material["coverage_plan"],
            material["coverage_plan_sums"],
            the_sets,
        ),
        CELLS,
        the_sets,
    )
    rule = attached.physics
    contributions = [
        {("hard", EDGE, "f"): (1.0, 1), ("hard", EDGE, "g"): (0.0, 1)},
        {("limit", STEP, "f"): (0.0, 1)},
    ]
    assert pps.compose(contributions, rule) == pytest.approx(0.25)


@pytest.mark.usefixtures("geometric_v1_stand_in")
def test_a_row_dependent_model_fails_its_gate_and_scores_nothing():
    the_sets = _accuracy_sets()
    policies, material = _policies(the_sets)

    def moved(answers):
        answers[0][0] += 1.0
        return answers

    result, capture = _grade(the_sets, policies, material, again=moved)
    assert result["gates"][pool_exam.ROW_GATE] is False
    assert all(v for k, v in result["gates"].items() if k != pool_exam.ROW_GATE)
    assert result["D"] == 0.0 and capture["se_basis"] == {"gated": True}


@pytest.mark.usefixtures("geometric_v1_stand_in")
@pytest.mark.parametrize(
    "change,code",
    [
        ({"menu_rowcheck": None}, "menu_rowcheck_unavailable"),
        ({"menu_rowcheck_key": None}, "menu_rowcheck_unavailable"),
        (
            {"menu_rowcheck": {"positions": [0, 1, 2], "outputs": [[0], [0], [0]]}},
            "menu_rowcheck_positions_not_the_keyed_plan",
        ),
        (
            {"menu_tasks": _tasks(), "menu_key": KEY},
            "menu_material_does_not_match_the_registration",
        ),
    ],
)
def test_a_missing_or_wrong_re_check_is_carbons(change, code):
    the_sets = _accuracy_sets()
    policies, material = _policies(the_sets)
    with pytest.raises(pool_exam.ExamRefused) as caught:
        _grade(the_sets, policies, material, **change)
    assert caught.value.code == code


@pytest.mark.usefixtures("geometric_v1_stand_in")
def test_a_menu_and_a_row_check_exclude_each_other():
    the_sets = _accuracy_sets()
    policies, material = _policies(the_sets, menu=menu_rule())
    with pytest.raises(pool_exam.ExamRefused) as caught:
        _grade(the_sets, policies, material, menu_tasks=_tasks(), menu_key=KEY)
    assert caught.value.code == "menu_material_does_not_match_the_registration"


@pytest.mark.usefixtures("geometric_v1_stand_in")
@pytest.mark.parametrize(
    "spoil,code",
    [
        (
            lambda p: dataclasses.replace(
                p, physics=dataclasses.replace(p.physics, total_rule="half_a_half_d")
            ),
            "row_check_needs_a_pool_only_accuracy_total",
        ),
        (
            # the set has no sealed rows, so a version that is not pool-only refuses it first
            lambda p: dataclasses.replace(p, pool_only=False),
            "exam_bank_needs_sealed_rows_and_pool_rows",
        ),
    ],
)
def test_the_row_check_belongs_to_a_pool_only_accuracy_total(spoil, code):
    the_sets = _accuracy_sets()
    policies, material = _policies(the_sets)
    with pytest.raises(pool_exam.ExamRefused) as caught:
        _grade(the_sets, spoil(policies), material)
    assert caught.value.code == code


@pytest.mark.usefixtures("geometric_v1_stand_in")
def test_a_pool_only_version_with_neither_still_refuses():
    the_sets = _accuracy_sets()
    policies, material = _policies(the_sets)
    with pytest.raises(pool_exam.ExamRefused) as caught:
        _grade(
            the_sets,
            dataclasses.replace(policies, row_check=None),
            material,
            menu_rowcheck=None,
            menu_rowcheck_key=None,
        )
    assert caught.value.code == "pool_only_needs_a_physics_rule_and_a_menu"


@pytest.mark.parametrize("module", [motor19_pool_only, f08_20_dual_pack])
def test_no_pack_policy_caps_the_accuracy_total(module):
    """`dual_score` caps the D leg by the pack's policy for the grade's outcome. The pool outcome has no policy entry, so D
    (which is A) is never capped and never ineligible, and 0.5 A + 0.5 D is A."""
    applied = module.applied_pack(bank_rows=[])
    assert pool_exam.OUTCOME_POOL not in applied["decision_policy"]
    assert applied["combination"] == "weighted_arithmetic_mean"
    assert applied["value_weight"] == 0.5
    source = Path(dual_score.__file__).read_text(encoding="utf-8")
    assert 'policy = pack["decision_policy"].get(model["decision_outcome"])' in source
    assert 'if policy is not None and legs["D"] is not None:' in source


# -- the parts ----------------------------------------------------------------------------------------------------------------


def _attach(the_sets, cells, parts):
    policies, material = _policies(the_sets, cells=cells, parts=parts)
    policies = pool_exam.attach_coverage_plan(
        policies, material["coverage_plan"], material["coverage_plan_sums"], the_sets
    )
    return pool_exam.attach_physics(policies, cells, the_sets)


def _designs(the_sets, name):
    prefix = {"hard": "edge", "limit": "step"}[name]
    return {
        tuple(spec.designs[i])
        for group in the_sets
        for spec in group
        if spec.target_id.startswith(prefix)
        for i in spec.agen
    }


@pytest.mark.usefixtures("geometric_v1_stand_in")
def test_every_registered_part_with_enough_designs_is_accepted():
    the_sets = _accuracy_sets(per_class=2)
    parts = tuple((p, len(_designs(the_sets, p))) for p in ("hard", "limit"))
    assert _attach(the_sets, CELLS, parts).physics.parts == parts


@pytest.mark.usefixtures("geometric_v1_stand_in")
@pytest.mark.parametrize("part", ["hard", "limit"])
def test_a_part_with_too_few_designs_is_refused_by_name(part):
    the_sets = _accuracy_sets(per_class=2)
    counts = {p: len(_designs(the_sets, p)) for p in ("hard", "limit")}
    counts[part] += 1
    with pytest.raises(pool_exam.ExamRefused, match=f"part_has_too_few_designs:{part}"):
        _attach(the_sets, CELLS, tuple(sorted(counts.items())))


@pytest.mark.usefixtures("geometric_v1_stand_in")
def test_an_empty_or_missing_or_extra_part_is_refused_by_name():
    the_sets = _accuracy_sets()
    two = (("hard", 1), ("limit", 1))
    with pytest.raises(
        pool_exam.ExamRefused, match="part_missing_from_the_sealed_document:transfer"
    ):
        _attach(the_sets, CELLS, (*two, ("transfer", 1)))
    with pytest.raises(pool_exam.ExamRefused, match="part_not_registered:limit"):
        _attach(the_sets, CELLS, (("hard", 1),))
    # a family whose cells were all refused is in the document and has no scored cell: today it is silently absent
    empty = {**CELLS, "scored": [c for c in CELLS["scored"] if c[0] == "hard"]}
    assert _attach(the_sets, empty, ()).physics.parts == ()
    with pytest.raises(pool_exam.ExamRefused, match="part_has_no_admitted_cell:limit"):
        _attach(the_sets, empty, two)


def test_a_design_at_several_operating_points_counts_once():
    plan = SimpleNamespace(class_of=lambda target_id: EDGE)
    cells = SimpleNamespace(
        families=(("hard", (EDGE,)),), scored=(("hard", EDGE, "f"),)
    )

    def spec(target_id, designs, outputs=("f",), agen=None):
        return SimpleNamespace(
            target_id=target_id,
            outputs=outputs,
            designs=designs,
            agen=range(len(designs)) if agen is None else agen,
            conditions={},
        )

    two = ((0.1, 0.2), (0.3, 0.4))

    def check(minimum, *specs):
        rule = SimpleNamespace(parts=(("hard", minimum),), typed_outputs=None)
        pps.check_parts(rule, cells, plan, (tuple(specs),))

    check(2, spec("a", two), spec("b", two))
    for specs in (
        (spec("a", two), spec("b", two)),  # the same two designs at another duty
        (spec("a", two), spec("b", ((0.5, 0.6),), outputs=("g",))),  # not its output
        (spec("a", (*two, (0.5, 0.6)), agen=(0, 1)),),  # not a scored case
    ):
        with pytest.raises(pps.PhysicsRefused, match="too_few_designs:hard"):
            check(3, *specs)


@pytest.mark.parametrize(
    "parts",
    [
        [("hard", 1)],
        (("hard", 0),),
        (("hard", True),),
        (("hard", 1.0),),
        (("Hard", 1),),
        (("hard-x", 1),),
        (("limit", 1), ("hard", 1)),
        (("hard", 1), ("hard", 2)),
        (("hard",),),
    ],
)
def test_malformed_parts_refuse(parts):
    rule = dataclasses.replace(physics_tests.rule(), parts=parts)
    with pytest.raises(pps.PhysicsRefused, match="parts_malformed"):
        pps.check_rule(rule)


# -- the cap on one case's error ------------------------------------------------------------------------------------------------


def _headroom(cap, anchor=8.0):
    import test_pool_headroom as headroom

    doc = headroom.admission_doc([headroom.cell("fixture-F1", EDGE, "f", anchor)])
    return (
        headroom,
        doc,
        dataclasses.replace(headroom.headroom_rule(doc), row_cap_u=cap),
    )


def test_one_absurd_case_moves_a_cell_only_as_far_as_the_cap():
    _module, _doc, rule = _headroom(20.0)
    assert [pps.floored(rule, e) for e in (0.5, 1.0, 7.0, 20.0, 1e6)] == [
        1.0,
        1.0,
        7.0,
        20.0,
        20.0,
    ]
    free = dataclasses.replace(rule, row_cap_u=None)
    assert [pps.floored(free, e) for e in (0.5, 7.0, 1e6)] == [1.0, 7.0, 1e6]


@pytest.mark.parametrize("cap", [1.0, 0.5, True, "20", float("inf")])
def test_a_malformed_cap_refuses(cap):
    _module, _doc, rule = _headroom(cap)
    with pytest.raises(pps.PhysicsRefused, match="row_cap_must_exceed_1"):
        pps.check_rule(rule)


def test_a_cap_needs_headroom_scoring_and_no_typed_output():
    plain = dataclasses.replace(physics_tests.rule(), row_cap_u=20.0)
    with pytest.raises(pps.PhysicsRefused, match="row_cap_needs_headroom_scoring"):
        pps.check_rule(plain)
    _module, _doc, rule = _headroom(20.0)
    with pytest.raises(pps.PhysicsRefused, match="row_cap_with_typed_outputs"):
        pps.check_rule(dataclasses.replace(rule, typed_outputs=(object(),)))


@pytest.mark.usefixtures("geometric_v1_stand_in")
@pytest.mark.parametrize("anchor,refused", [(8.0, True), (5.0, False), (4.5, False)])
def test_a_cap_below_an_admitted_anchor_refuses(anchor, refused):
    """Below the anchor the worst possible answer would still keep a part of the skill: ln(anchor / cap) / ln(anchor)."""
    headroom, doc, rule = _headroom(5.0, anchor)
    specs, plan = headroom.stand_set()
    if refused:
        with pytest.raises(
            pps.PhysicsRefused, match="row_cap_below_an_admitted_anchor"
        ):
            pps.attach_cells(rule, doc, plan, (tuple(specs),))
    else:
        assert pps.attach_cells(rule, doc, plan, (tuple(specs),)).row_cap_u == 5.0


# -- the registration ---------------------------------------------------------------------------------------------------------


def _entry():
    """An accuracy-only row: what its grade reads and nothing else."""
    return {
        "optimizer": {
            "coverage_plan_sha256": "b" * 64,
            "coverage_plan_sums_sha256": "c" * 64,
            "coverage_class_vocabulary": ["one", "two"],
        },
        "physics": {
            "cells_sha256": "a" * 64,
            "gate_statistic": "p90",
            "gate_threshold": 1.0,
            "gate_cases": "agen",
            "enters": "a",
            "ad_split": 0.5,
            "total_rule": "a_only",
            "scoring": "headroom",
            "skill_form": "log",
            "h_min": 4.0,
            "h_lo": 2.5,
            "n_min": 12,
            "target_kind": "accuracy_only",
            "row_cap_u": 20.0,
            "parts": {"hard": 3, "limit": 2, "transfer": 4},
        },
        "pool_only": True,
        "row_check": {"rel_tol": 0.0, "abs_tol": 1e-9, "subset": 4, "epoch": "E1"},
    }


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


def test_the_registration_reads_both_blocks(read):
    path = read()
    policies = pool_version.registered_policies("fixture", "9.9", path=path)
    assert policies.pool_only is True and policies.menu is None
    assert policies.row_check == pool_menu.RowCheckRule((0.0, 1e-9, 4), "E1")
    assert policies.physics.parts == (("hard", 3), ("limit", 2), ("transfer", 4))
    assert policies.physics.row_cap_u == 20.0
    # every policy its grade never reads is absent, so reading one fails
    assert (policies.honesty, policies.a_rule, policies.c_rule) == (None, None, None)
    assert policies.agen_scales == {} and policies.optimizer.budget is None
    assert (
        pool_version.registered_row_rule("fixture", "9.9", path=path)
        == policies.row_check
    )


def test_an_accuracy_only_row_registers_its_confirmation_set(read, monkeypatch):
    """review-b 9040: an accuracy-only row may register the crown's confirmation set (owner CROWN-CONFIRMATION-SET), read
    by the general path's own reader; its sealed sets pass through to the measure; an unknown key still refuses.
    """
    groups = [[{"stand_in": 1}]]
    digest = pool_version.confirmation_sets_sha256(groups)
    path = read(lambda e: e.update(confirmation={"sets_sha256": digest}))
    policies = pool_version.registered_policies("fixture", "9.9", path=path)
    assert policies.confirmation == {"sets_sha256": digest}
    assert policies.row_check == pool_menu.RowCheckRule((0.0, 1e-9, 4), "E1")
    plain = pool_version.registered_policies("fixture", "9.9", path=read())
    assert plain.confirmation is None
    monkeypatch.setattr(
        pool_version.pool_grader, "load_pool", lambda d: ("loaded", d["stand_in"])
    )
    material = {pool_version.CONFIRMATION_SETS: groups}
    assert pool_version.confirmation_sets(material, policies.confirmation) == (
        (("loaded", 1),),
    )
    for change in (
        lambda e: e.update(confirmation={"sets_sha256": digest}, unknown=1),
        lambda e: e.update(confirmation={"sets_sha256": "x"}),
        lambda e: e.update(confirmation={"sets_sha256": digest, "extra": 1}),
    ):
        with pytest.raises(pool_version.PoolConstantsNotRegistered):
            pool_version.registered_policies("fixture", "9.9", path=read(change))


@pytest.mark.parametrize(
    "change",
    [
        lambda e: e.pop("row_check"),
        lambda e: e.pop("pool_only"),
        lambda e: e["physics"].update(total_rule="half_a_half_d"),
        lambda e: e["physics"].pop("target_kind"),
        lambda e: e["physics"].update(row_cap_u=1.0),
        lambda e: e["physics"].update(row_cap_u=None),
        lambda e: e["physics"].update(row_cap_u="20"),
        # a value no grade of the version reads is refused, whatever it says
        lambda e: e.update(honesty={"scale": 1.0, "reduction": "mean"}),
        lambda e: e.update(a_rule={"kind": "mean"}),
        lambda e: e.update(c_rule={"kind": "min"}),
        lambda e: e.update(agen_scales={"f": 1.0}),
        lambda e: e.update(a_multiplier=1.0),
        lambda e: e.update(menu={}),
        lambda e: e["optimizer"].update(budget=3000),
        lambda e: e["optimizer"].update(d_aggregate="balanced_region_mean"),
        lambda e: e["optimizer"].pop("coverage_plan_sha256"),
        lambda e: e.update(optimizer=None),
        lambda e: e["row_check"].update(subset=0),
        lambda e: e["row_check"].update(abs_tol=-1.0),
        lambda e: e["row_check"].update(epoch=""),
        lambda e: e["row_check"].update(extra=1),
        lambda e: e["row_check"].pop("epoch"),
        lambda e: e.update(row_check=None),
        lambda e: e["physics"].update(parts={}),
        lambda e: e["physics"].update(parts=[["hard", 1]]),
        lambda e: e["physics"].update(parts={"hard": 0}),
        lambda e: e["physics"].update(parts={"hard": None}),
        lambda e: e["physics"].update(parts=None),
    ],
)
def test_a_malformed_registration_refuses(read, change):
    with pytest.raises(pool_version.PoolConstantsNotRegistered):
        pool_version.registered_policies("fixture", "9.9", path=read(change))


@pytest.mark.parametrize(
    "where",
    [
        ("row_check",),
        *(("row_check", n) for n in ("rel_tol", "abs_tol", "subset", "epoch")),
        ("physics", "parts"),
        ("physics", "row_cap_u"),
        ("optimizer", "coverage_plan_sha256"),
        ("optimizer",),
        ("pool_only",),
        *(("physics", "parts", n) for n in ("hard", "limit", "transfer")),
    ],
)
def test_a_value_the_owner_has_not_set_never_passes(read, where):
    def change(entry):
        for part in where[:-1]:
            entry = entry[part]
        entry[where[-1]] = "HUMAN_INPUT"

    with pytest.raises(pool_version.PoolConstantsNotRegistered):
        pool_version.registered_policies("fixture", "9.9", path=read(change))


#: The CODE-SERVED versions scored in parts under their own row check, listed by name, never derived: Motor 1.9 (owner
#: PARTS-SCORED-SEAT-RULES-REPORT-ONLY, 32 per part in every exam).
_CODE_SERVED_IN_PARTS = ("electric-motor-magnetics 1.9",)


def test_only_row_registered_versions_register_either_block():
    """Parts under a row check are the row-registered exams' own form (accuracy only, pool only); RB 2.0 keeps the
    owner's 32 per part (RB20-PARTS-MIN-32), as does each named code-served version in parts; every other code-served
    version has neither block.
    """
    import registry_rows

    document = json.loads(pool_version.CONSTANTS.read_bytes())
    rows = registry_rows.committed_row_versions()
    rb = "f08-ribbed-bracket 2.0"
    assert rb in rows and document["versions"][rb]["physics"]["parts"] == {
        "hard": 32,
        "limit": 32,
        "transfer": 32,
    }
    assert "row_check" in document["versions"][rb]
    for key in _CODE_SERVED_IN_PARTS:
        found = document["versions"][key]
        assert key not in rows and "row_check" in found, key
        assert found["physics"]["parts"] == {"hard": 32, "limit": 32, "transfer": 32}
        assert found["pool_only"] is True, key
    for key, entry in document["versions"].items():
        physics = entry.get("physics") or {}
        if key not in rows and key not in _CODE_SERVED_IN_PARTS:
            assert "row_check" not in entry, key
            assert "parts" not in physics, key
        elif "row_check" in entry or "parts" in physics:
            assert "row_check" in entry and physics.get("parts"), key
            assert entry.get("pool_only") is True, key
            assert physics.get("target_kind") == "accuracy_only", key
            assert physics.get("total_rule") == "a_only", key


def test_the_pack_names_the_row_gate_where_the_measure_puts_it(monkeypatch, read):
    path = read()
    original = pool_version.registered_policies
    monkeypatch.setattr(
        pool_version,
        "registered_policies",
        lambda challenge, version: original("fixture", "9.9", path=path),
    )
    module = SimpleNamespace(applied_pack=lambda **_k: {"hard_gates": ["own"]})
    variant = pool_version.PoolVariant(
        module, "9.9", "e", "c", kind="cooling", challenge_id="fixture"
    )
    assert variant.applied_pack(bank_rows=[])["hard_gates"] == [
        "own",
        pool_exam.ROW_GATE,
        pool_exam.PHYSICS_GATE,
        pool_exam.SPEED_GATE,
        pool_exam.ACCURACY_GATE,
    ]


# -- the build ----------------------------------------------------------------------------------------------------------------


_SPEC = importlib.util.spec_from_file_location(
    "pool_pack_accuracy_only", ROOT / "scripts/dev/sealed_exam/pool_pack.py"
)
pool_pack = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(pool_pack)


@pytest.mark.usefixtures("geometric_v1_stand_in")
@pytest.mark.parametrize("enough", [True, False])
def test_the_build_refuses_a_thin_part_by_name(monkeypatch, read, enough):
    from carbon.scoring import pool_grader

    the_sets = _accuracy_sets(per_class=2)
    count = len(_designs(the_sets, "limit"))
    policies, material = _policies(
        the_sets, parts=(("hard", 1), ("limit", count if enough else count + 1))
    )
    monkeypatch.setattr(pool_version, "CONSTANTS", read())
    monkeypatch.setattr(pool_version, "registered_policies", lambda *a: policies)
    monkeypatch.setattr(
        pool_version,
        "registered_a_multiplier",
        lambda *a: pytest.fail("an accuracy-only version registers none"),
    )
    built = {
        **material,
        "sets": [[pool_grader.dump_pool(t) for t in group] for group in the_sets],
    }
    if enough:
        assert pool_pack._check_parts("fixture", "9.9", built) is None
    else:
        with pytest.raises(SystemExit, match="part_has_too_few_designs:limit"):
            pool_pack._check_parts("fixture", "9.9", built)


@pytest.mark.usefixtures("geometric_v1_stand_in")
def test_the_build_refuses_a_class_its_standard_error_would_refuse(monkeypatch):
    the_sets = _accuracy_sets(per_class=2)
    policies, _material = _policies(the_sets)
    rule = policies.physics
    plan = SimpleNamespace(class_of=lambda target_id: "only")
    cells = SimpleNamespace(scored=(("hard", "only", "f"),))
    policies = SimpleNamespace(
        row_check=ROW,
        physics=SimpleNamespace(cells=cells),
        optimizer=SimpleNamespace(coverage_plan=plan),
    )
    assert rule is not None

    def specs(count):
        return [
            [
                SimpleNamespace(
                    target_id="t",
                    agen=range(count),
                    designs=[[i] for i in range(count)],
                )
            ]
        ]

    pool_exam.check_class_designs(policies, specs(pool_exam.SE_MIN_TARGETS))
    with pytest.raises(pool_exam.ExamRefused) as caught:
        pool_exam.check_class_designs(policies, specs(pool_exam.SE_MIN_TARGETS - 1))
    assert caught.value.code == "too_few_designs:only"
    policies.row_check = None  # every other version: nothing is read
    pool_exam.check_class_designs(policies, specs(1))


def test_the_build_check_reads_nothing_of_a_version_without_parts(monkeypatch):
    monkeypatch.setattr(
        pool_version,
        "registered_policies",
        lambda *a: pytest.fail("a version with no parts is not checked here"),
    )
    assert pool_pack._check_parts("chip-cold-plate", "1.6", {}) is None


def test_the_build_takes_only_a_batch_solved_by_the_registered_level_rule(
    monkeypatch, read
):
    rule = "e" * 64
    monkeypatch.setattr(
        pool_version,
        "CONSTANTS",
        read(lambda e: e.update(provisional={"level_rule_sha256": rule})),
    )
    check = pool_pack._check_level_rule
    assert check("fixture", "9.9", {"level_rule_sha256": rule}) is None
    for document in ({}, {"level_rule_sha256": "f" * 64}):
        with pytest.raises(SystemExit, match="level rule is not the registered one"):
            check("fixture", "9.9", document)
    monkeypatch.setattr(pool_version, "CONSTANTS", read())
    assert check("fixture", "9.9", {}) is None
    with pytest.raises(SystemExit, match="level rule is not the registered one"):
        check("fixture", "9.9", {"level_rule_sha256": rule})


# -- the receiver -------------------------------------------------------------------------------------------------------------


@pytest.fixture
def installed(monkeypatch):
    for name in ("ACTIVE", "ROW_CHECK", "SERVED", "OFF", "PACK", "EPOCH"):
        monkeypatch.setattr(crown_hold, name, getattr(crown_hold, name))


def test_the_receiver_re_checks_such_a_version_and_holds_no_crown(
    monkeypatch, read, installed
):
    monkeypatch.setattr(pool_version, "CONSTANTS", read())
    assert crown_hold.row_check_registered("fixture", "9.9") is True
    assert crown_hold.menu_registered("fixture", "9.9") is False
    lines = []
    assert crown_hold.install("fixture", "9.9", log=lines.append) is False
    assert (crown_hold.ACTIVE, crown_hold.ROW_CHECK) == (False, True)
    assert lines[-1] == "crown_hold_active=false reason=off"
    # an unreadable registration holds (a menu cannot be ruled out), as before
    monkeypatch.setattr(pool_version, "CONSTANTS", Path("no-such-file"))
    crown_hold.install("fixture", "9.9", log=lines.append)
    assert (crown_hold.ACTIVE, crown_hold.ROW_CHECK) == (True, False)


def test_the_re_check_runs_for_it_and_for_no_other_version(
    monkeypatch, read, installed
):
    """The seam in the receiver: nothing is read of the adapter unless the served version re-checks its rows."""

    def call(adapter):
        return lean_recipe_retention._menu_rowcheck_raw(
            adapter, "rtsk_x", None, {}, None
        )

    monkeypatch.setattr(crown_hold, "ACTIVE", False)
    monkeypatch.setattr(crown_hold, "ROW_CHECK", False)
    assert call(object()) is None
    monkeypatch.setattr(crown_hold, "ROW_CHECK", True)
    with pytest.raises(lean_recipe_retention.RetentionUnavailable) as caught:
        call(object())
    assert caught.value.code == "menu_rowcheck_unavailable"
    monkeypatch.setattr(pool_version, "CONSTANTS", read())
    other = SimpleNamespace(
        discovery=SimpleNamespace(
            _material={"construction_kit": {"id": "other", "version": "1"}}
        )
    )
    assert call(other) is None
