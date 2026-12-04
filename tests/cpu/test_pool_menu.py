"""Menu D on the door grade path (Graphite-B design GRAPHITE_B_MENU_DOOR_D_DESIGN_20261107; Validator-2B 7 Nov
rulings (a) menu rows in the bank, (b) draw after the predictions, (c) declared change).

Claims:
1. A version without a ``menu`` block never reaches the menu path (registration absent -> None, no new kwargs).
2. The registration has no default: HUMAN_INPUT, nulls and a malformed block refuse.
3. The sealed tasks load only against the registration (every registered task, no other, each record's sha).
4. The menu rows are plain pool rows of the bank; a record design the bank does not hold refuses (Carbon's code).
5. D is the menu D (draw after the predictions), capped by C; the custody record keeps the full-pool predictions and
   never the drawn ids; nothing of it reaches `public`.
6. The SE basis holds the menu D fixed, so the resample recomposes the graded total exactly.
7. The draw key exists only once installed from K_crown; without it a menu version refuses (Carbon's gap).

Every task, record, key and value here is a SYNTHETIC fixture (the analytic toy of test_menu_score).
"""

from __future__ import annotations

import copy
import dataclasses
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from test_menu_score import _document as menu_document
from test_menu_score import _problem as menu_problem
from test_pool_exam import (
    ARGUMENTS,
    CEILING,
    FAST,
    POLICIES,
    exam_rows,
    sets,
    toy_binding,
)
from test_pool_plugin import U, fake_measure, good_serve, truth

from carbon.scoring import (
    crown_d,
    menu_score,
    pool_exam,
    pool_menu,
    pool_version,
)

KEY = b"k" * 32  # synthetic custody draw key
FIXED = {"cond": 1.0}
PROBLEM_DOC = {
    "target_id": "task-1",
    "outputs": ["f", "g"],
    "objective": "f",
    "sense": "max",
    "limits": [{"output": "g", "kind": "<=", "bound": 0.5}],
    "u": {"f": U, "g": U},
    "box": [[0.0, 1.0], [0.0, 1.0]],
}


def _record_sha(document):
    return menu_score.menu_record(document, menu_problem()).sha256


def _material(document=None):
    document = menu_document() if document is None else document
    return {
        "tasks": [
            {
                "problem": copy.deepcopy(PROBLEM_DOC),
                "duties": [["", dict(FIXED)]],
                "record": document,
            }
        ]
    }


#: SYNTHETIC re-check values (the real ones are the Validator's, registered with no default)
ROWCHECK = (0.0, 1e-12, 8)
EXCEPTION = "fixture-owner-exception"  # a one-task fixture needs an exception id (MIN_TASKS = 3)


def _mk_rule(shas, epoch="fixture-epoch-1", exception=EXCEPTION):
    return pool_menu.MenuRule(
        records_sha256=tuple(shas),
        epoch=epoch,
        aggregate="mean",
        rotation_days=7,
        rowcheck=ROWCHECK,
        min_tasks_exception=exception,
    )


def _rule(document=None, epoch="fixture-epoch-1"):
    document = menu_document() if document is None else document
    return _mk_rule((("task-1", _record_sha(document)),), epoch=epoch)


def _tasks(document=None):
    return pool_menu.load_tasks(
        _material(document),
        _rule(document),
        input_names=("cond", "x", "y"),
        design_names=("x", "y"),
    )


def _truth_predict(rows):
    return [dict(zip(("f", "g"), truth(r), strict=True)) for r in rows]


def _constant_predict(rows):
    return [{"f": 1.0, "g": 0.1} for _ in rows]


# ---------------------------------------------------------------- 1-2. registration


def test_an_absent_block_is_no_menu_and_the_block_has_no_default():
    assert pool_version._menu(pool_version._ABSENT) is None
    good = {
        "records_sha256": {"task-1": "a" * 64},
        "epoch": "e1",
        "aggregate": "mean",
        "rotation_days": 7,
        "rowcheck": {"rel_tol": 0.0, "abs_tol": 1e-12, "subset": 8},
        "min_tasks_exception": EXCEPTION,
    }
    rule = pool_version._menu(good)
    assert rule == _mk_rule((("task-1", "a" * 64),), epoch="e1")
    three = {
        **{k: v for k, v in good.items() if k != "min_tasks_exception"},
        "records_sha256": {f"task-{i}": "a" * 64 for i in range(3)},
    }
    assert pool_version._menu(three).min_tasks_exception is None
    for bad in (
        pool_version.HUMAN_INPUT,
        {**good, "epoch": pool_version.HUMAN_INPUT},
        {**good, "aggregate": pool_version.HUMAN_INPUT},
        {**good, "rotation_days": pool_version.HUMAN_INPUT},
        {**good, "rowcheck": pool_version.HUMAN_INPUT},
        {**good, "rowcheck": {**good["rowcheck"], "abs_tol": pool_version.HUMAN_INPUT}},
        {**good, "min_tasks_exception": pool_version.HUMAN_INPUT},
        {**good, "records_sha256": {"task-1": pool_version.HUMAN_INPUT}},
    ):
        with pytest.raises(
            pool_version.PoolConstantsNotRegistered, match="not_registered"
        ):
            pool_version._menu(bad)
    for bad in (
        None,
        {**good, "epoch": None},
        {**good, "aggregate": "median"},
        {**good, "records_sha256": {}},
        {**good, "records_sha256": {"task-1": "not-a-sha"}},
        {k: v for k, v in good.items() if k != "epoch"},
        {k: v for k, v in good.items() if k != "rotation_days"},
        {k: v for k, v in good.items() if k != "rowcheck"},
        # Carbon Validator-B 7 Nov (4): fewer than 3 tasks needs the owner's exception id
        {k: v for k, v in good.items() if k != "min_tasks_exception"},
        {**good, "rotation_days": 0},
        {**good, "rowcheck": {**good["rowcheck"], "subset": 0}},
        {**good, "extra": 1},
    ):
        with pytest.raises(pool_version.PoolConstantsNotRegistered):
            pool_version._menu(bad)


#: The registered menu-D versions (mc-exam-B slice 3a, 10 Nov): listed by name, never derived.
MENU_VERSIONS = frozenset({"electric-motor-magnetics 1.8", "chip-cold-plate 1.8"})


def test_every_registered_version_has_no_menu_block():
    document = json.loads(Path(pool_version.CONSTANTS).read_bytes())
    for name, entry in document["versions"].items():
        assert ("menu" in entry) is (name in MENU_VERSIONS), name


# ---------------------------------------------------------------- 3. tasks against the registration


def test_tasks_load_only_against_the_registration():
    (task,) = _tasks()
    assert task.problem.target_id == "task-1" and task.duties == (("", FIXED),)
    names = {"input_names": ("cond", "x", "y"), "design_names": ("x", "y")}
    other = menu_document()
    other["s_zero"] = 0.5
    cases = [
        (_material(), _rule(other), "menu_record_sha256_not_registered"),
        (
            _material(),
            _mk_rule((("task-1", _record_sha(menu_document())), ("task-2", "b" * 64))),
            "menu_registered_task_missing",
        ),
        (
            _material(),
            _mk_rule((("task-9", _record_sha(menu_document())),)),
            "menu_task_not_registered",
        ),
        ({"tasks": []}, _rule(), "menu_material_malformed"),
    ]
    for material, rule, code in cases:
        with pytest.raises(pool_exam.ExamRefused) as caught:
            pool_menu.load_tasks(material, rule, **names)
        assert caught.value.code == code
    material = _material()
    material["tasks"][0]["duties"] = [
        ["", {"x": 1.0}]
    ]  # a duty may not fix a design input
    with pytest.raises(pool_exam.ExamRefused) as caught:
        pool_menu.load_tasks(material, _rule(), **names)
    assert caught.value.code == "menu_duty_inputs_do_not_complete_the_model_row"
    material = _material()
    material["tasks"][0]["duties"] = [["a", dict(FIXED)], ["b", {"cond": 2.0}]]
    with pytest.raises(
        pool_exam.ExamRefused
    ) as caught:  # two duties need per-duty output names
        pool_menu.load_tasks(material, _rule(), **names)
    assert caught.value.code == "menu_problem_outputs_not_per_duty"


def test_rows_cover_every_pool_design_times_duty_inputs_only():
    (task,) = _tasks()
    rows = pool_menu.bank_rows((task,), ("x", "y"))
    assert len(rows) == len(task.record.pool)
    assert all(
        set(r) == {"cond", "x", "y"} for r in rows
    )  # no id, stratum, task or truth
    two = dataclasses.replace(task, duties=(("a", FIXED), ("b", {"cond": 2.0})))
    assert len(pool_menu.task_rows(two, ("x", "y"))[0]) == 2 * len(task.record.pool)


# ---------------------------------------------------------------- 5. scoring


def test_a_truthful_model_scores_one_a_constant_zero_and_the_record_keeps_no_drawn_ids():
    tasks = _tasks()
    good = pool_menu.score(
        tasks, _rule(), _truth_predict, key=KEY, design_names=("x", "y")
    )
    flat = pool_menu.score(
        tasks, _rule(), _constant_predict, key=KEY, design_names=("x", "y")
    )
    assert good["D"] == pytest.approx(1.0) and flat["D"] == pytest.approx(0.0)
    record = good["record"]
    assert (
        record["epoch"] == "fixture-epoch-1"
        and record["tasks"][0]["record_sha256"] == tasks[0].record.sha256
    )
    # the FULL pool's predictions (a king re-scores on a later draw without inference), never the drawn menu
    assert set(record["predictions"]["task-1"]) == set(tasks[0].record.pool)
    drawn = set(menu_score.draw_menu(tasks[0].record, KEY, epoch="fixture-epoch-1"))
    assert drawn < set(tasks[0].record.pool)
    assert "menu" not in record["tasks"][0] and "ids" not in json.dumps(record["tasks"])


def test_a_derive_missing_a_task_output_is_carbons_wiring():
    with pytest.raises(pool_exam.ExamRefused) as caught:
        pool_menu.score(
            _tasks(),
            _rule(),
            lambda rows: [{"f": 1.0} for _ in rows],
            key=KEY,
            design_names=("x", "y"),
        )
    assert caught.value.code == "menu_derived_outputs_do_not_cover_the_task"


# ---------------------------------------------------------------- 7. the key


def test_the_draw_key_exists_only_once_installed_from_k_crown():
    pool_menu.install_key(None)
    with pytest.raises(pool_exam.ExamRefused) as caught:
        pool_menu.active_key()
    assert caught.value.code == "menu_draw_unavailable"
    with pytest.raises(pool_exam.ExamRefused):
        pool_menu.install_key(b"short")
    try:
        pool_menu.install_key(b"c" * 32)
        assert pool_menu.active_key() == crown_d.derive_key(b"c" * 32, "d-menu-sample")
    finally:
        pool_menu.install_key(None)


# ---------------------------------------------------------------- 4-6. the official grade


def _rowcheck(rows, outputs, *, key=KEY, change=None):
    positions = pool_menu.rowcheck_plan(
        len(rows), ROWCHECK[2], key, epoch="fixture-epoch-1"
    )
    again = [list(outputs[i]) for i in positions]
    if change is not None:
        again[0][0] += change
    return {"positions": positions, "outputs": again}


def _menu_grade(
    *,
    drop_menu_rows=False,
    policies=None,
    tasks="default",
    key=KEY,
    serve=good_serve,
    rowcheck="default",
    rowcheck_key=KEY,
    change=None,
):
    the_sets = sets()
    tasks = _tasks() if tasks == "default" else tasks
    rows = exam_rows(the_sets)
    if tasks and not drop_menu_rows:
        for row in pool_menu.bank_rows(tasks, ("x", "y")):
            rows.append(
                {
                    "case_id": "menu-row",
                    "inputs": row,
                    "reference": None,
                    "cohort": pool_exam.POOL_COHORT,
                }
            )
    outputs = serve([r["inputs"] for r in rows])
    if rowcheck == "default":
        rowcheck = _rowcheck(rows, outputs, change=change)
    capture = {}
    result = pool_exam.measure_pool(
        binding=toy_binding(),
        sets=the_sets,
        policies=(
            dataclasses.replace(POLICIES, menu=_rule())
            if policies is None
            else policies
        ),
        bank_rows=rows,
        outputs=outputs,
        repeats=[outputs, outputs],
        base_measure=fake_measure,
        base_arguments=ARGUMENTS,
        speed_call_seconds=FAST,
        ceiling_seconds=CEILING,
        capture=capture,
        menu_tasks=tasks,
        menu_key=key,
        menu_rowcheck=rowcheck,
        menu_rowcheck_key=rowcheck_key,
    )
    return result, capture


def test_the_official_grade_scores_the_menu_d_capped_by_c_and_keeps_it_in_custody():
    result, capture = _menu_grade()
    assert all(result["gates"].values())
    menu = result["pool"]["menu"]
    assert menu is capture["menu"]
    expected = pool_menu.score(
        _tasks(),
        _rule(),
        lambda rows: [
            toy_binding().derive(r, out)
            for r, out in zip(rows, good_serve(rows), strict=True)
        ],
        key=KEY,
        design_names=("x", "y"),
    )["D"]
    c = result["design_fidelity"]["C"]
    assert result["D"] == pytest.approx(min(expected, c), abs=1e-15)
    assert result["pool"]["set_totals"] == pytest.approx(
        [0.5 * result["A"] + 0.5 * result["D"]] * result["pool"]["sets"]
    )
    shown = json.dumps(pool_exam.public(result))
    assert (
        "menu" not in shown
        and "predictions" not in shown
        and "fixture-epoch" not in shown
    )
    basis = capture["se_basis"]
    assert basis["menu_d"] == menu_d_of(result)
    assert pool_exam.total_of_targets(basis, basis["sets"]) == pytest.approx(
        0.5 * result["A"] + 0.5 * result["D"], abs=1e-12
    )


def menu_d_of(result):
    return pool_menu.score(
        _tasks(),
        _rule(),
        lambda rows: [
            toy_binding().derive(r, out)
            for r, out in zip(rows, good_serve(rows), strict=True)
        ],
        key=KEY,
        design_names=("x", "y"),
    )["D"]


def test_a_menu_design_the_bank_does_not_hold_refuses_with_carbons_code():
    with pytest.raises(pool_exam.ExamRefused) as caught:
        _menu_grade(drop_menu_rows=True)
    assert caught.value.code == "menu_rows_differ_from_the_bank"


def test_menu_material_must_match_the_registration_exactly():
    for kwargs in (
        {"tasks": None},  # registered, no tasks
        {"key": None},  # registered, no key
        {"policies": POLICIES},  # tasks + key without a registration
        {"policies": POLICIES, "tasks": None, "key": None},  # a re-check without one
    ):
        with pytest.raises(pool_exam.ExamRefused) as caught:
            _menu_grade(**kwargs)
        assert caught.value.code == "menu_material_does_not_match_the_registration"


def test_a_version_without_menu_grades_exactly_as_before():
    the_sets = sets()
    rows = exam_rows(the_sets)
    outputs = good_serve([r["inputs"] for r in rows])
    arguments = {
        "binding": toy_binding(),
        "sets": the_sets,
        "policies": POLICIES,
        "bank_rows": rows,
        "outputs": outputs,
        "repeats": [outputs, outputs],
        "base_measure": fake_measure,
        "base_arguments": ARGUMENTS,
        "speed_call_seconds": FAST,
        "ceiling_seconds": CEILING,
    }
    before, after = {}, {}
    plain = pool_exam.measure_pool(**arguments, capture=before)
    explicit = pool_exam.measure_pool(
        **arguments, capture=after, menu_tasks=None, menu_key=None
    )
    assert plain == explicit and "menu" not in plain["pool"]
    assert "menu_d" not in before["se_basis"] and "menu" not in before


def test_receiver_start_installs_the_menu_key_only_from_its_section(tmp_path):
    import os

    from carbon.challenge_validator import crown_average as ca
    from carbon.challenge_validator import crown_average_host as host

    try:
        host.install({})
        with pytest.raises(pool_exam.ExamRefused):
            pool_menu.active_key()
        for bad in (
            {"menu_draw": []},
            {"menu_draw": {}},
            {"menu_draw": {"key_file": "x", "n": 1}},
        ):
            with pytest.raises(ca.CrownAverageInvalid):
                host.install(bad)
        if os.name != "nt":  # POSIX owner-only modes
            key = tmp_path / "k"
            key.write_bytes(b"c" * 32)
            key.chmod(0o600)
            host.install({"menu_draw": {"key_file": str(key)}})
            assert pool_menu.active_key() == crown_d.derive_key(
                b"c" * 32, "d-menu-sample"
            )
            assert ca.ACTIVE is None  # the menu key does not turn the crown average on
    finally:
        host.install({})


# ---------------------------------------------------------------- Carbon Validator-B 7 Nov (1): the re-check


def test_the_recheck_plan_is_a_keyed_subset_in_a_keyed_order():
    plan = pool_menu.rowcheck_plan(100, 8, KEY, epoch="fixture-epoch-1")
    assert len(plan) == len(set(plan)) == 8 and all(0 <= i < 100 for i in plan)
    assert plan == pool_menu.rowcheck_plan(100, 8, KEY, epoch="fixture-epoch-1")
    assert plan != sorted(plan)  # a permuted order (for this fixed synthetic key)
    assert plan != pool_menu.rowcheck_plan(100, 8, b"j" * 32, epoch="fixture-epoch-1")
    with pytest.raises(pool_exam.ExamRefused):
        pool_menu.rowcheck_plan(5, 8, KEY, epoch="fixture-epoch-1")


def test_a_recheck_that_differs_gives_d_zero_typed_row_dependent():
    same, _ = _menu_grade()
    assert same["pool"]["menu"].get("state") is None and same["D"] > 0
    differ, capture = _menu_grade(change=1e-6)
    assert differ["D"] == 0.0
    assert capture["menu"]["state"] == pool_menu.MODEL_ROW_DEPENDENT
    assert capture["menu"]["predictions"] == {}
    assert all(
        t["state"] == pool_menu.MODEL_ROW_DEPENDENT for t in capture["menu"]["tasks"]
    )


def test_a_missing_or_wrong_recheck_is_carbons_gap():
    for kwargs, code in (
        ({"rowcheck": None}, "menu_rowcheck_unavailable"),
        ({"rowcheck_key": None}, "menu_rowcheck_unavailable"),
        (
            {"rowcheck": {"positions": [0, 1], "outputs": [[0.0, 0.0]] * 2}},
            "menu_rowcheck_positions_not_the_keyed_plan",
        ),
    ):
        with pytest.raises(pool_exam.ExamRefused) as caught:
            _menu_grade(**kwargs)
        assert caught.value.code == code


# ---------------------------------------------------------------- Carbon Validator-B 7 Nov (2): re-score


def test_a_stored_record_rescores_on_other_draws_without_inference():
    tasks = _tasks()
    graded = pool_menu.score(
        tasks, _rule(), _truth_predict, key=KEY, design_names=("x", "y")
    )
    stored = graded["record"]["predictions"]
    one = pool_menu.rescore(tasks, _rule(), stored, key=KEY, epochs=["fixture-epoch-1"])
    assert one == pytest.approx(graded["D"])
    mean3 = pool_menu.rescore(
        tasks, _rule(), stored, key=KEY, epochs=["fixture-epoch-1", "e2", "e3"]
    )
    assert mean3 == pytest.approx(1.0)  # a truthful model is 1 on every draw
    with pytest.raises(pool_exam.ExamRefused) as caught:
        pool_menu.rescore(tasks, _rule(), {"task-1": {}}, key=KEY, epochs=["e2"])
    assert caught.value.code == "menu_stored_predictions_incomplete"


# ---------------------------------------------------------------- Validator-2B a1.2: counts


def test_row_accounting_counts_menu_rows_only_when_a_menu_is_present(monkeypatch):
    material = {
        "schema": pool_version.MATERIAL_SCHEMA,
        "kind": "f02",
        "version": "9.9",
        "input_names": ["cond", "x", "y"],
        "design_names": ["x", "y"],
        "input_dtype": "float64",
        "set_digest": "sha256:" + "0" * 64,
        "sets": [[]],
    }
    monkeypatch.setattr(pool_version, "check_material", lambda m: m)
    plain = pool_version.row_accounting(material, dtype=None)
    assert "menu_rows" not in plain and plain["designs_total"] == 0
    monkeypatch.setattr(pool_version, "registered_menu", lambda c, v: _rule())
    counted = pool_version.row_accounting(
        {**material, "menu": _material()}, dtype=None, challenge="f02"
    )
    (task,) = _tasks()
    assert counted["menu_tasks"] == 1 and counted["menu_rows"] == len(task.record.pool)
    assert counted["designs_total"] == len(task.record.pool)
    assert counted["designs_total"] - counted["unique_rows"] == (
        counted["dup_within_target"] + counted["dup_across_targets"]
    )
    with pytest.raises(pool_exam.ExamRefused):
        pool_version.row_accounting({**material, "menu": _material()}, dtype=None)


# ---------------------------------------------------------------- the receiver's re-check (Validator-2B conditions 1-4)


def test_the_side_file_round_trips_and_a_malformed_one_is_carbons_gap():
    raw = pool_menu.rowcheck_side_file([3, 1], [[1.0, 2.0], [float("nan"), 4.0]])
    read = pool_menu.read_rowcheck_side_file(raw)
    assert read["positions"] == [3, 1] and read["outputs"][0] == [1.0, 2.0]
    for bad in (b"{}", b"not json", raw.replace(b"carbon.menu-rowcheck.v1", b"x")):
        with pytest.raises(pool_exam.ExamRefused) as caught:
            pool_menu.read_rowcheck_side_file(bad)
        assert caught.value.code == "menu_rowcheck_side_file_invalid"


def _receiver_adapter(version):
    from types import SimpleNamespace

    material = {
        "construction_kit": {"id": "electric-motor-magnetics", "version": version}
    }
    return SimpleNamespace(discovery=SimpleNamespace(_material=material))


def test_the_receiver_runs_no_recheck_for_a_version_without_a_menu(monkeypatch):
    """gate422: off a menu receiver nothing of the adapter is read (an adapter with no construction kit, as the
    retention fixtures have, must grade exactly as before)."""
    from carbon.challenge_validator import crown_hold
    from carbon.challenge_validator import lean_recipe_retention as lrr

    class Untouchable:
        def __getattr__(self, name):
            raise AssertionError(
                "a non-menu grade reads nothing of the adapter: " + name
            )

    monkeypatch.setattr(crown_hold, "ACTIVE", False)
    assert lrr._menu_rowcheck_raw(Untouchable(), "rtsk_x", {}, {}, {}) is None
    # on a menu receiver, a served version whose registration has no menu block runs nothing either
    monkeypatch.setattr(crown_hold, "ACTIVE", True)
    monkeypatch.setattr(crown_hold, "menu_registered", lambda c, v: False)
    assert (
        lrr._menu_rowcheck_raw(_receiver_adapter("1.5"), "rtsk_x", {}, {}, {}) is None
    )


def test_on_a_menu_receiver_an_adapter_with_no_kit_is_carbons_gap(monkeypatch):
    from types import SimpleNamespace

    from carbon.challenge_validator import crown_hold
    from carbon.challenge_validator import lean_recipe_retention as lrr

    monkeypatch.setattr(crown_hold, "ACTIVE", True)
    adapter = SimpleNamespace(discovery=SimpleNamespace(_material={}))
    with pytest.raises(lrr.RetentionUnavailable, match="menu_rowcheck_unavailable"):
        lrr._menu_rowcheck_raw(adapter, "rtsk_x", {}, {}, {})


@pytest.mark.parametrize("lanes", [False], ids=["per-case"])
def test_the_receiver_recheck_queries_the_keyed_subset_in_the_keyed_order(
    monkeypatch, tmp_path, lanes
):
    """Off vmap-64 the fresh instance answers the keyed subset in the keyed order. (Motor 1.8 under vmap-64 runs no
    re-check operation: its row check is STRUCTURAL, tests/cpu/test_motor18_structural_rowcheck.py.)
    """
    from types import SimpleNamespace

    import numpy as np

    from carbon.challenge_validator import crown_hold
    from carbon.challenge_validator import lean_recipe_retention as lrr
    from carbon.development_session import (
        direct_graph_construction_worker,
        paired_inference,
    )

    # Motor 1.8 is not a vmap-64 version since the 116 rollback (owner, 15 Nov); the lane form is exercised opted in
    monkeypatch.setattr(
        direct_graph_construction_worker,
        "VMAP64_INFERENCE_VERSIONS",
        frozenset({("electric-motor-magnetics", "1.8")}),
    )
    if not lanes:
        monkeypatch.setattr(
            direct_graph_construction_worker, "VMAP64_INFERENCE_VERSIONS", frozenset()
        )
    # the model's own lane count, read from its state (a stand-in state here: L = 64)
    monkeypatch.setattr(
        direct_graph_construction_worker,
        "vmap64_state_lanes",
        lambda challenge_id, version, state, recipe, allowlist: 64,
    )
    rows_total = 150 if lanes else 20  # three chunks under vmap-64, the last short
    inputs = np.arange(rows_total * 2.0).reshape(rows_total, 2)
    rule = dataclasses.replace(_rule(), rowcheck=(0.0, 0.0, 5))
    monkeypatch.setattr(crown_hold, "menu_registered", lambda c, v: True)
    monkeypatch.setattr(crown_hold, "ACTIVE", True)
    monkeypatch.setattr(pool_version, "registered_menu", lambda c, v: rule)
    monkeypatch.setattr(lrr, "_graded_query", lambda m, a: (inputs, (rows_total, 1)))
    monkeypatch.setattr(lrr, "_private_evaluation_directory", lambda r, s: tmp_path)
    monkeypatch.setattr(lrr, "_inference_image_of", lambda *a: "image")
    seen = {}

    calls = []

    def fake_once(ledger, **kwargs):
        seen.update(kwargs)
        calls.append(kwargs["identity"])
        return SimpleNamespace(evidence={"fake": True})

    def no_pair(*_a, **_k):
        raise AssertionError(
            "the re-check runs ONE fresh operation (V2 R1 (a)), never a pair"
        )

    monkeypatch.setattr(paired_inference, "infer_frozen_once", fake_once)
    monkeypatch.setattr(paired_inference, "infer_frozen_pair", no_pair)
    read_with = []

    def outputs(evidence, entry, subset, shape, dtype, procedure, identities):
        read_with.append(identities)
        return [float(v) for v in subset[:, 0]]

    monkeypatch.setattr(lrr, "_menu_rowcheck_outputs", outputs)
    snapshot = SimpleNamespace(
        manifest_digest="sha256:" + "0" * 64,
        read_json_role=lambda *a, **k: {"paired_repeat_procedure": "per_case"},
    )
    adapter = _receiver_adapter("1.8")
    adapter.discovery._material.update(
        {
            "construction_limits_document": {
                "reconstruction_resource_policy": {
                    "inference_wall_seconds_max": 60,
                    "total_reconstruction_wall_seconds_max": 120,
                }
            },
            "interface_document": {},
            "allowlist_bytes": 1,
        }
    )
    adapter.discovery._material["construction_kit"].update(
        {
            "train_digest": "t",
            "interface_digest": "i",
            "construction_limits_digest": "l",
        }
    )
    adapter.discovery.evaluation_pack_snapshot = snapshot
    adapter.discovery.evaluation_pack_public_root = tmp_path
    adapter.owner = lambda s: "owner"
    adapter._provider = lambda o: SimpleNamespace(
        ledger=None, _requests={"rtsk_x": SimpleNamespace(recipe={})}
    )
    monkeypatch.setattr(lrr, "output_dtype", lambda i: "float32")
    monkeypatch.setattr(
        "carbon.development_session.construction_recipe.ConstructionRecipe.from_dict",
        staticmethod(lambda d: "recipe"),
    )

    def run():
        return lrr._menu_rowcheck_raw(
            adapter, "rtsk_x", {}, {"state.npz": b"s"}, {"state_digest": "d"}
        )

    try:
        pool_menu.install_key(b"c" * 32)
        raw = run()
        first = dict(seen)
        key = pool_menu.rowcheck_key()
        assert (
            run() == raw and len(calls) == 1
        )  # a retry reads the epoch's file back, no new query
        # TE-B should-fix 1: after a rotation the new epoch's re-check is computed, never the old subset re-used
        rotated = dataclasses.replace(rule, epoch="fixture-epoch-2")
        monkeypatch.setattr(pool_version, "registered_menu", lambda c, v: rotated)
        raw2 = run()
        assert len(calls) == 2 and pool_menu.read_rowcheck_side_file(raw2)[
            "positions"
        ] == pool_menu.rowcheck_plan(rows_total, 5, key, epoch="fixture-epoch-2")
        # a cached file that is not this epoch's plan is Carbon's fault, never re-used
        # (kept gzipped since H3a: the cached file of each epoch is <name>.json.gz)
        epoch2 = sorted(tmp_path.glob("menu-rowcheck-*.json.gz"))
        assert len(epoch2) == 2
        import gzip

        for f in epoch2:
            f.chmod(0o600)
            f.write_bytes(
                gzip.compress(pool_menu.rowcheck_side_file([0], [[0.0]]), mtime=0)
            )
        with pytest.raises(lrr.RetentionUnavailable, match="cache_not_this_epoch"):
            run()
        monkeypatch.setattr(pool_version, "registered_menu", lambda c, v: rule)
    finally:
        pool_menu.install_key(None)
    plan = pool_menu.rowcheck_plan(rows_total, 5, key, epoch=rule.epoch)
    if lanes:
        # the original chunks, whole, ascending: every planned row in its original lane
        chunks = sorted({p // 64 for p in plan})
        queried = [
            r for c in chunks for r in range(c * 64, min(c * 64 + 64, rows_total))
        ]
        assert first["inputs"].tolist() == inputs[queried].tolist()
        assert first["expected_output_shape"] == (len(queried), 1)
        assert all(queried.index(p) % 64 == p % 64 for p in plan)
    else:
        assert (
            first["inputs"].tolist() == inputs[plan].tolist()
        )  # the keyed subset, in the keyed order
        assert first["expected_output_shape"] == (5, 1)
    assert first["identity"].startswith(
        "menu-rowcheck-once-"
    )  # never the pair's identity, nor an earlier pair's
    # the reader accepts the run and its one wall retry only
    assert read_with[0] == (first["identity"], first["identity"] + "-wall-retry")
    read = pool_menu.read_rowcheck_side_file(raw)
    assert read["positions"] == plan
    assert read["outputs"] == [[float(inputs[i, 0])] for i in plan]
    assert not (
        tmp_path / "menu-rowcheck.json"
    ).exists()  # one file per epoch, named by its hash


def test_the_staged_recheck_is_read_only_inside_its_block():
    rows4, rows10 = [{"inputs": {}}] * 4, [{"inputs": {"i": i}} for i in range(10)]
    raw = pool_menu.rowcheck_side_file([1], [[2.0]])
    assert pool_menu.take_rowcheck(rows4, _rule(), KEY) is None
    with pool_menu.staged_rowcheck(raw):
        assert pool_menu.take_rowcheck(rows4, _rule(), KEY) == {
            "positions": [1],
            "outputs": [[2.0]],
        }
    assert pool_menu.take_rowcheck(rows4, _rule(), KEY) is None
    rule = dataclasses.replace(_rule(), rowcheck=(0.0, 0.0, 3))
    seen = {}

    def fresh(positions, bank_rows, names):
        seen["names"] = names
        return [[float(bank_rows[i]["inputs"]["i"])] for i in positions]

    with pool_menu.staged_rowcheck(fresh):
        staged = pool_menu.take_rowcheck(rows10, rule, KEY, names=("a",))
    assert staged["positions"] == pool_menu.rowcheck_plan(10, 3, KEY, epoch=rule.epoch)
    assert staged["outputs"] == [[float(i)] for i in staged["positions"]]
    assert seen["names"] == ("a",)
    with pool_menu.staged_rowcheck(None):
        assert pool_menu.take_rowcheck(rows4, _rule(), KEY) is None


# ---------------------------------------------------------------- G1: design-optimum naming -> the door's


def _do_pair_two_duties():
    """A SYNTHETIC 2-duty task in design-optimum's own naming: f, g at duty 'over'; g at duty 'rated'."""
    document = menu_document()

    def at(truth):
        return {"f@over": truth["f"], "g@over": truth["g"], "g@rated": truth["g"]}

    record = {
        **document,
        "pool": [{**row, "truth": at(row["truth"])} for row in document["pool"]],
        "arms": {
            arm: {pid: (None if o is None else at(o)) for pid, o in preds.items()}
            for arm, preds in document["arms"].items()
        },
    }
    problem = {
        "target_id": "task-1",
        "outputs": ["f@over", "g@over", "g@rated"],
        "objective": "f@over",
        "sense": "max",
        "limits": [["g@over", "<=", 0.5], ["g@rated", "<=", 0.5]],
        "u": {"f@over": U, "g@over": U, "g@rated": U},
        "box": [[0.0, 1.0], [0.0, 1.0]],
        "duties": {"over": {"cond": 1.0}, "rated": {"cond": 2.0}},
    }
    return problem, record


def test_design_optimum_names_become_the_doors_and_the_task_loads():
    problem, record = _do_pair_two_duties()
    material, shas = pool_menu.menu_material(
        [(problem, record)], input_names=("cond", "x", "y"), design_names=("x", "y")
    )
    (task,) = material["tasks"]
    assert task["problem"]["outputs"] == ["over/f", "over/g", "rated/g"]
    assert task["problem"]["objective"] == "over/f"
    assert task["duties"] == [["over", {"cond": 1.0}], ["rated", {"cond": 2.0}]]
    assert set(task["record"]["pool"][0]["truth"]) == {"over/f", "over/g", "rated/g"}
    # the sha to register is the sha of the RENAMED record, and the door loads it under that sha
    (loaded,) = pool_menu.load_tasks(
        material,
        _mk_rule(tuple(sorted(shas.items()))),
        input_names=("cond", "x", "y"),
        design_names=("x", "y"),
    )
    assert loaded.record.sha256 == shas["task-1"]
    # the door's merge of per-duty predictions reaches every task output (no menu_derived_outputs refusal)
    graded = pool_menu.score(
        (loaded,),
        _mk_rule(tuple(sorted(shas.items()))),
        _truth_predict,
        key=KEY,
        design_names=("x", "y"),
    )
    assert graded["D"] == pytest.approx(1.0)


def test_a_one_duty_task_keeps_bare_names_and_bad_names_refuse():
    problem, record = _do_pair_two_duties()
    one = {
        **problem,
        "outputs": ["f@over", "g@over"],
        "limits": [["g@over", "<=", 0.5]],
        "u": {"f@over": U, "g@over": U},
        "duties": {"over": {"cond": 1.0}},
    }
    one_record = {
        **record,
        "pool": [
            {**r, "truth": {k: v for k, v in r["truth"].items() if k != "g@rated"}}
            for r in record["pool"]
        ],
        "arms": {
            a: {
                pid: (
                    None
                    if o is None
                    else {k: v for k, v in o.items() if k != "g@rated"}
                )
                for pid, o in p.items()
            }
            for a, p in record["arms"].items()
        },
    }
    material, _shas = pool_menu.menu_material(
        [(one, one_record)], input_names=("cond", "x", "y"), design_names=("x", "y")
    )
    assert material["tasks"][0]["problem"]["outputs"] == ["f", "g"]
    assert material["tasks"][0]["duties"] == [["", {"cond": 1.0}]]
    for bad in ({**problem, "objective": "f"}, {**problem, "objective": "f@nowhere"}):
        with pytest.raises(pool_exam.ExamRefused) as caught:
            pool_menu.menu_material(
                [(bad, record)], input_names=("cond", "x", "y"), design_names=("x", "y")
            )
        assert caught.value.code == "menu_custody_name_not_output_at_duty"


# ---------------------------------------------------------------- Validator-2B must-fix 1: producer bytes never move

#: producer_digest() of every dual-pack producer on main 3f7b80f8 (computed there, 7 Nov). A menu head that moved any
#: producer file would refuse every live pack ('dual_native_producer_or_train_binding'), so these must not change here.
PRODUCERS_ON_3F7B80F8 = {
    "battery_dual_pack": "sha256:852fb21427ba7fec8c635fc588834455f1d55e91f3b4dfa5b925bea2b7924e22",
    "battery_sealed_dual_pack": "sha256:e8d450a427d5c7572c9e1d41d070719bdc9ee10830e4eb41f09c5f8cabdaf45c",
    "cooling_dual_pack": "sha256:c29704e900c345d1fc81653f78afc796ed91861370a584d7660a7f3dbeb5b0d0",
    "cooling_encoded_dual_pack": "sha256:a468a5110c8245fa1c7e1ffb812cf9c78ecacc7b4ef1a245e02832da53ea3699",
    "cooling_hotspot_dual_pack": "sha256:df9e5d27d3959d017b9aae7243a5846c74234a3825c376d9183f9d6e60451dca",
    "cooling_pool_baseline_dual_pack": "sha256:8b33a0ee4098b7a92e81adb6cebc12600599893a88d1f9c8f683a753a1e2b0a2",
    "f02_dual_pack": "sha256:60861496cb77682c25e338d75744a99161cc830ac94ded9c75d54890d7a00c9b",
    "f02_sealed_dual_pack": "sha256:4c49041bb04d0971d25f896899f83f122082a24fc252210733c1f5d67d909263",
    "f08_dual_pack": "sha256:1d244cf56dd30de4a7b6e3961cd4f6c4e9c007487941ae0dcd2de46e4cf0e29e",
    "f08_sanity_dual_pack": "sha256:7315f94ab223cd28a4dd6641c0cd9e1afa649e8926ba154992d937be5ecff540",
    "f08_sealed_dual_pack": "sha256:43847f922bb63e7f72136c67c2c3da74600c71485452e5f19f19228c36baaefb",
    "motor_dual_pack": "sha256:3089b982651cd1b158affd8e145ad544a80d6be26d1e6ba01e9323bc502762b9",
    "motor_pool_baseline_dual_pack": "sha256:cf89ca1e3a6ab3e035f0e56cb9dbc94238c1640a875e5f63b39755d870dcd913",
    "motor_sealed_dual_pack": "sha256:3d45a99670763e003a6fa43393730ab7518e004c2a32a5ae80ef1b91e7b678f4",
}


def test_no_producer_digest_moves():
    """Every producer's digest, computed in a FRESH interpreter (import order cannot matter), equals main 3f7b80f8's."""
    import subprocess

    code = (
        "import importlib, json, sys; names = json.loads(sys.argv[1]); "
        "print(json.dumps({n: importlib.import_module('carbon.scoring.' + n)"
        ".producer_digest() for n in names}))"
    )
    done = subprocess.run(
        [sys.executable, "-c", code, json.dumps(sorted(PRODUCERS_ON_3F7B80F8))],
        cwd=HERE.parents[1],
        capture_output=True,
        text=True,
        timeout=600,
        check=True,
    )
    assert json.loads(done.stdout.strip().splitlines()[-1]) == PRODUCERS_ON_3F7B80F8


def test_no_menu_file_is_a_producer_file():
    from carbon.scoring import physical_dual_pack

    assert not {
        "pool_menu.py",
        "pool_exam.py",
        "pool_version.py",
        "menu_score.py",
    } & set(physical_dual_pack._SHARED_FILES)


def test_the_one_op_recheck_reader_binds_the_run_to_its_identity_state_and_inputs(
    monkeypatch,
):
    """V2 R1 (a), 18 Nov 2026: the re-check is ONE fresh operation. Its reader takes the pair reader's own phase checks
    (operation, controls, originals, receipt, accounting) on that one phase, and refuses (Carbon's gap) a run whose
    ledger identity is not this re-check's (or its wall retry's), whose state is not the graded entry's, or whose
    inputs are not the keyed subset."""
    import numpy as np

    from carbon.challenge_validator import lean_recipe_retention as lrr
    from carbon.development_session import paired_inference
    from carbon.development_session.bundle_construction_worker import _digest, _tensors
    from carbon.scoring import inference_pair_evidence as pair_reader

    subset = np.arange(6.0).reshape(3, 2)
    identities = (
        "menu-rowcheck-once-p-rtsk_x",
        "menu-rowcheck-once-p-rtsk_x-wall-retry",
    )
    seen = {}

    def phase(value, expected, index, procedure):
        seen.update(expected=expected, index=index, procedure=procedure, value=value)
        return ((1.0, 2.0, 3.0), None, b"", b"")

    monkeypatch.setattr(pair_reader, "_phase", phase)
    monkeypatch.setattr(lrr, "_unblock_timing", lambda: None)

    def evidence(**change):
        body = {
            "schema": paired_inference.ONCE_SCHEMA,
            "execution_boundary": "C03_DOCKER",
            "recipe_digest": "sha256:" + "1" * 64,
            "state_digest": "sha256:" + "2" * 64,
            "inputs_digest": _digest(_tensors(inputs=subset)),
            "inference_image_id": "sha256:" + "3" * 64,
            "logical_prediction_rows": 3,
            "elapsed_seconds": 1.0,
            "repeat": {
                "worker_operation": "operation-" + "4" * 64,
                "controls_digest": "sha256:" + "5" * 64,
                "originals": {},
                "accounting": {
                    "ledger_identity": paired_inference.repeat_identity(identities[1])
                },
            },
            "scientific_qualification": False,
            "official_eligible": False,
        }
        body.update(change)
        return body

    entry = {"state_digest": "sha256:" + "2" * 64}

    def read(ev, at=entry):
        return lrr._menu_rowcheck_outputs(
            ev, at, subset, (3, 1), "float64", "per_case", identities
        )

    assert read(evidence()) == [1.0, 2.0, 3.0]
    assert seen["index"] == 0 and seen["procedure"] == "per_case"
    assert seen["expected"]["ledger_identities"] == [
        paired_inference.repeat_identity(identities[1])
    ]
    assert seen["expected"]["operation_ids"] == ["operation-" + "4" * 64]
    assert seen["expected"]["output_shape"] == [3, 1]
    other = evidence()
    other["repeat"] = {
        **other["repeat"],
        "accounting": {"ledger_identity": paired_inference.repeat_identity("x")},
    }
    for bad in (
        other,
        evidence(schema="carbon.source-free-inference-pair.v1"),
        evidence(inputs_digest=_digest(_tensors(inputs=subset[::-1].copy()))),
        evidence(logical_prediction_rows=2),
        evidence(execution_boundary="TEST_ONLY_LOCAL_RUNNER"),
    ):
        with pytest.raises(
            lrr.RetentionUnavailable, match="menu_rowcheck_evidence_unreadable"
        ):
            read(bad)
    with pytest.raises(
        lrr.RetentionUnavailable, match="menu_rowcheck_evidence_unreadable"
    ):
        read(evidence(), at={"state_digest": "sha256:" + "9" * 64})

    def refused(*_a):
        raise pair_reader.PairEvidenceRefused("receipt_binding")

    monkeypatch.setattr(pair_reader, "_phase", refused)
    with pytest.raises(
        lrr.RetentionUnavailable, match="menu_rowcheck_evidence_unreadable"
    ):
        read(evidence())


def test_one_huge_answer_on_another_row_never_widens_the_row_check_at_the_real_motor_1_9_shape():
    """review-c 3 Dec 2026: |a - b| > abs_tol + rel_tol max(|a|, |b|) per value, never scaled by another answer, so a
    1e12 answer elsewhere in the 1059 x 246 graded query cannot let a 1e-3 relative move pass the row check.
    """
    import random

    rows, width = 1059, 246
    rng = random.Random(19)
    graded = [[rng.uniform(1.0, 50.0) for _ in range(width)] for _ in range(rows)]
    graded[900][7] = 1e12
    positions = [5, 400, 1058]
    rule = pool_menu.RowCheckRule(rowcheck=(1e-6, 0.0, 3), epoch="E1")
    recheck = [list(graded[p]) for p in positions]
    assert not pool_menu.rowcheck_differs(graded, recheck, positions, rule)
    recheck[0][7] = graded[5][7] * (1 + 5e-7)
    assert not pool_menu.rowcheck_differs(graded, recheck, positions, rule)
    recheck[0][7] = graded[5][7] * (1 + 1e-3)
    assert pool_menu.rowcheck_differs(graded, recheck, positions, rule)
