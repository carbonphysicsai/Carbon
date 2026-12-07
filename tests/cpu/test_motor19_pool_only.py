"""Motor 1.9 as a pool-only exam (owner D-POOL-INVERSE-PER-ROUND), and the pool-only batch end to end.

Claims:
- a pool-only document and its records become an all-pool bank whose accuracy truths are the records' own, by the
  version's own derive; every malformed or drifting batch refuses the whole pack;
- the Motor kit and the grid module's document check delegate on the document's schema alone, and the grid store and
  its producer still read only a full grid;
- the batch goes through the copy code: the canonical form, a validator's copy and its receipt rebuild the same bank,
  for Motor and for Ribbed Bracket 2.0's document with an empty case list, and no record id reaches a bank row;
- the pack pieces hold no sealed row; the module's own gates are today's paired-repeat rule on every pool row and today's
  sign laws on private probes drawn once per pack: the batch's own, plain pool rows, no truth, no score;
- `pool_pack.build` builds a pool-only version with no plain batch, and every other version still takes that path;
- a version is dispatched with the grid or pool-only, never both.

Every design, record, truth and key here is a SYNTHETIC fixture.
"""

from __future__ import annotations

import copy
import dataclasses
import importlib.util
import json
import math
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

import test_f08_20_pool_only as rb_tests
import test_pool_only as pool_only_tests
from test_pool_accuracy_only import _accuracy_sets
from test_pool_multiclass_regions import (  # noqa: F401  (geometric_v1_stand_in is a fixture)
    geometric_v1_stand_in,
)

from carbon.challenge_kit import motor_pool_only_pack as kit
from carbon.challenge_kit import motor_sealed_pack, pool_only_bank
from carbon.challenge_validator import motor_sealed_grid, motor_sealed_source
from carbon.motor import domain, motor19_inputs
from carbon.motor import exam as motor_exam
from carbon.scoring import (
    copy_package,
    f08_sealed_dual_pack,
    motor18_dual_pack,
    motor19_dual_pack,
    motor_physics,
    motor_sealed_dual_pack,
    pool_adapters,
    pool_exam,
    pool_grader,
    pool_law_probes,
    pool_only_pack,
    pool_version,
    probe_design,
)
from carbon.scoring import motor19_pool_only as m
from carbon.scoring import sealed_batch_source as source

MOTOR, RB = "electric-motor-magnetics", "f08-ribbed-bracket"
NAMES = motor19_inputs.all_names(domain.INPUTS)
CONDITIONS = domain.INPUTS[6:]
DESIGNS = tuple(name for name in NAMES if name not in CONDITIONS)
OUTPUTS = ("mean_torque_nm", "ripple_pk_pk_nm", "magnet_min_b_t")


@pytest.fixture(autouse=True)
def roles(monkeypatch):
    """The 1.9 input roles without its registry entry (the entry lands with the registration)."""
    monkeypatch.setattr(
        pool_adapters,
        "_roles",
        lambda kind, version: (None, {}, {}, list(NAMES)),
    )


def _curve(mean, swing):
    return [
        mean + swing * math.sin(2 * math.pi * k / domain.ANGLE_STEPS)
        for k in range(domain.ANGLE_STEPS)
    ]


def _record(n):
    """A solver record in exam-motor's layout (24 Nov 2026), with the job, class and host fields a sealed batch drops."""
    steps = domain.ANGLE_STEPS
    return {
        "case_id": f"job-{n}-class-H1",
        "job_id": f"job-{n}",
        "host": "solver-host",
        "status": "OK",
        "outputs": {"torque_nm": _curve(5.0 + n / 16, 0.25 + n / 64)},
        "record_now": {
            "phase_flux_linkage_wb": {
                phase: [
                    0.02 * math.cos(2 * math.pi * (k / steps - i / 3))
                    for k in range(steps)
                ]
                for i, phase in enumerate("ABC")
            },
            # the 60 rotor-step values; the 1.9 scalar is their minimum
            "magnet_min_b_t": [0.4 + n / 128 + (k % 3) / 1000 for k in range(steps)],
        },
        "thermal": {
            "applied_power_w_per_m": {"q_teeth": 1.0, "q_yoke": 2.0, "q_rotor": 0.5},
            "winding_temp_c": 80.0 + n,
            "magnet_temp_c": 70.0 + n,
        },
        "magnet_field": {
            "magnet_b5_t_min_over_magnets": [0.5 + n / 128] * steps,
        },
    }


def _sealed(n):
    return {"outputs": kit.outputs_of(_record(n))}


#: The twelve inputs 1.9 adds, at the public defaults, for every synthetic design.
_NEW_DEFAULTS = {
    "br_t": 1.2,
    "mur_m": 1.0,
    **dict.fromkeys(motor19_inputs.SCALE_NAMES, 1.0),
    "poles": 8,
    "slots": 24,
}
#: SYNTHETIC hidden boxes (made-up ranges, not the exam's): the pack builder's caller passes the real ones (v2 17801).
_TEST_HIDDEN = {
    "br_t": (0.90, 1.50),
    "mur_m": (0.92, 1.20),
    "scale": (0.70, 1.10),
    "poles": (2, 30),
    "slots": (3, 60),
}
#: A box each of those twelve may sit in (a design range wider than its default).
_NEW_BOUNDS = {
    "br_t": _TEST_HIDDEN["br_t"],
    "mur_m": _TEST_HIDDEN["mur_m"],
    **dict.fromkeys(motor19_inputs.SCALE_NAMES, _TEST_HIDDEN["scale"]),
    "poles": _TEST_HIDDEN["poles"],
    "slots": _TEST_HIDDEN["slots"],
}


def _bounds(name):
    return domain.INPUT_BOUNDS.get(name) or _NEW_BOUNDS[name]


def _design(n):
    values = []
    for name in DESIGNS:
        if name in _NEW_DEFAULTS:
            values.append(_NEW_DEFAULTS[name])
        else:
            lo, hi = domain.INPUT_BOUNDS[name]
            values.append(lo + (hi - lo) * (n + 1) / 16)
    return values


FIXED = {CONDITIONS[0]: 8.0, CONDITIONS[1]: 10.0}


def _batch(count=6):
    # given in reverse: the sealed order is the inputs' own, never the solver's
    document, records = kit.batch(
        [
            ({**dict(zip(DESIGNS, _design(n), strict=True)), **FIXED}, _record(n))
            for n in reversed(range(count))
        ],
        level_rule_sha256=None,
        hidden_boxes=_TEST_HIDDEN,
    )
    truths = [
        kit.truths(document["designs"][n]["inputs"], records[n]) for n in range(count)
    ]
    spec = pool_grader.build_accuracy_target(
        target_id="t-1",
        conditions={"target_id": "t-1", "fixed": dict(FIXED)},
        outputs=OUTPUTS,
        u=dict.fromkeys(OUTPUTS, 0.01),
        box=[_bounds(name) for name in DESIGNS],
        designs=[_design(n) for n in range(count)],
        truths=[{name: t[name] for name in OUTPUTS} for t in truths],
    )
    material = {
        "schema": pool_version.MATERIAL_SCHEMA,
        "kind": "motor",
        "version": "1.9",
        "input_names": list(NAMES),
        "design_names": list(DESIGNS),
        "input_dtype": "<f8",
        "set_digest": "sha256:" + "0" * 64,
        "sets": [[pool_grader.dump_pool(spec)]],
        "law_probes": pool_only_bank.law_probes(kit.kind(), document),
    }
    return document, records, material


#: The private probes of a Motor pack: four base points, each the base, two moves of two inputs and two law rows.
PROBES = 4 * (1 + 4 + 2)


def _bank(document, records, material):
    return kit.sealed_bank(document, records, version="1.9", pool=material)


# -- the bank ---------------------------------------------------------------------------------------------------------------


def test_the_bank_is_all_pool_rows_of_the_246_wide_row_with_no_reference():
    import numpy as np

    document, records, material = _batch()
    bank = _bank(document, records, material)
    assert set(bank["cohorts"]) == {pool_exam.POOL_COHORT}
    rows = 6 + PROBES
    assert bank["inputs"].shape == (rows, 20) and bank["inputs"].dtype.str == "<f8"
    assert bank["references"].shape == (rows, 246)
    assert np.isnan(bank["references"]).all()
    assert bank["reference_present"] == (False,) * rows
    assert m.is_pool_bank(bank)
    # no record or design id reaches a row: the rows are the pool's own content
    rows = json.dumps([list(bank["case_ids"]), bank["reference_records"]])
    assert not any(d["case_id"] in rows for d in document["designs"])
    # and no solver id, class or host reaches the batch at all
    shown = json.dumps([document, records])
    assert not any(word in shown for word in ("job-", "class", "host"))


def test_a_truth_is_the_version_s_own_derive_of_the_record():
    document, records, _material = _batch()
    assert [d["design_id"] for d in document["designs"]] == [
        f"d{n:05d}" for n in range(6)
    ]
    assert document["designs"][2]["inputs"] == {
        **dict(zip(DESIGNS, _design(2), strict=True)),
        **FIXED,
    }
    truths = kit.truths(document["designs"][2]["inputs"], records[2])
    torque = records[2]["outputs"]["torque_nm"]
    assert truths["mean_torque_nm"] == sum(torque) / len(torque)
    assert truths["ripple_pk_pk_nm"] == max(torque) - min(torque)
    assert truths["magnet_min_b_t"] == records[2]["outputs"]["magnet_min_b_t"]
    assert len(truths["ke_ll_loaded"]) == domain.ANGLE_STEPS


def test_the_pool_derive_is_built_once_and_answers_exactly_as_built_per_record(
    monkeypatch,
):
    """Custody-ops USR1 stack (4 Dec 2026): building the adapter per record re-derived the public TRAIN for every pool
    record of a sealed batch, about 28 of a Motor 1.9 grade's 33 minutes. It is built once; every truth is
    exactly (==, value by value) what a freshly built adapter gives for the same record.
    """
    document, records, _material = _batch()
    built = []
    real = motor19_dual_pack.pool_adapter

    def counted(version=kit.VERSION):
        built.append(version)
        return real(version)

    kit._derive.cache_clear()
    monkeypatch.setattr(motor19_dual_pack, "pool_adapter", counted)
    try:
        got = [
            kit.truths(document["designs"][n]["inputs"], records[n])
            for n in range(len(records))
        ]
        assert built == [kit.VERSION]
        for n, truth in enumerate(got):
            fresh = real(kit.VERSION).derive(
                document["designs"][n]["inputs"], kit.row_of(records[n])
            )
            assert truth == fresh
    finally:
        kit._derive.cache_clear()


def test_a_waveform_truth_is_compared_value_by_value():
    wave = [math.sin(k) for k in range(60)]
    assert pool_only_bank._same(list(wave), tuple(wave))
    assert not pool_only_bank._same([*wave[:-1], wave[-1] + 1e-9], wave)
    assert not pool_only_bank._same(wave[:-1], wave)
    assert not pool_only_bank._same(1.0, wave)
    assert not pool_only_bank._same(float("nan"), 1.0)
    assert pool_only_bank._same(1.0 + 1e-13, 1.0)
    assert not pool_only_bank._same(1.0 + 1e-11, 1.0)


def _set(path, value):
    def change(document, records, material):
        where = {"document": document, "records": records, "material": material}
        for part in path[:-1]:
            where = where[part]
        where[path[-1]] = value

    return change


@pytest.mark.parametrize(
    "mutate,code",
    [
        (_set(("document", "schema"), "other"), "document_malformed"),
        (
            _set(("document", "challenge"), {"id": MOTOR, "version": "1.8"}),
            "document_malformed",
        ),
        (_set(("document", "cases"), [{"case_id": "x"}]), "document_malformed"),
        (_set(("document", "cases"), None), "document_malformed"),
        (_set(("document", "extra"), 1), "document_malformed"),
        (_set(("document", "designs"), []), "document_malformed"),
        (_set(("document", "designs", 0, "inputs"), {}), "design_inputs"),
        (_set(("document", "designs", 0, "design_id"), "d00001"), "ids_not_ranks"),
        (_set(("document", "designs", 0, "design_id"), "H-1-7"), "ids_not_ranks"),
        (_set(("document", "designs", 0, "case_id"), "job-7"), "ids_not_ranks"),
        (
            lambda d, r, mat: d["designs"][0].update(
                inputs=dict(d["designs"][1]["inputs"])
            ),
            "designs_not_in_input_order",
        ),
        (_set(("records", 0, "status"), "FAILED_INFRA"), "record_not_ok"),
        (_set(("records", 0, "case_id"), "r00001"), "record_typed_twice"),
        (_set(("records", 0, "case_id"), None), "record_malformed"),
        (_set(("records", 0, "job_id"), "job-7"), "record_fields"),
        (_set(("records", 0, "outputs", "class"), "H-1"), "record_fields"),
        (lambda d, r, mat: r.pop(), "record_missing"),
        (
            lambda d, r, mat: r.append({"case_id": "r00099", "status": "OK"}),
            "record_without_design",
        ),
        (
            lambda d, r, mat: (d["designs"].pop(), r.pop()),
            "design_without_record",
        ),
        (
            _set(("records", 0, "outputs", "torque_nm"), [1.0]),
            "record_unreadable",
        ),
        (
            _set(("records", 0, "outputs", "magnet_min_b_t"), None),
            "record_unreadable",
        ),
        (
            _set(("records", 0, "outputs", "magnet_min_b_t"), 0.7),
            "truth_differs_from_record",
        ),
        (_set(("material", "law_probes"), None), "law_probes_not_the_batchs"),
        (lambda d, r, mat: mat.pop("law_probes"), "law_probes_not_the_batchs"),
        (
            lambda d, r, mat: mat["law_probes"]["rows"][0]["inputs"].update(
                {CONDITIONS[0]: 3.0}
            ),
            "law_probes_not_the_batchs",
        ),
        (_set(("material", "version"), "1.8"), "material_version"),
        (_set(("material", "kind"), "f08"), "material_kind"),
        (_set(("material", "sets"), []), "material_malformed"),
    ],
)
def test_a_malformed_batch_refuses_the_whole_pack(mutate, code):
    document, records, material = copy.deepcopy(_batch())
    mutate(document, records, material)
    with pytest.raises(pool_only_bank.PoolOnlyBankRefused, match=code):
        _bank(document, records, material)


def test_the_bank_refuses_another_version_or_no_material():
    document, records, material = _batch()
    with pytest.raises(pool_only_bank.PoolOnlyBankRefused, match="pool_only_version"):
        kit.sealed_bank(document, records, version="1.8", pool=material)
    with pytest.raises(pool_only_bank.PoolOnlyBankRefused, match="material_missing"):
        kit.sealed_bank(document, records, version="1.9", pool=None)


# -- the delegation ---------------------------------------------------------------------------------------------------------


def test_the_kit_delegates_on_the_document_s_schema_alone(monkeypatch):
    document, records, material = _batch()
    bank = motor_sealed_pack.grid_bank(document, records, version="1.9", pool=material)
    assert m.is_pool_bank(bank)
    # any other document still meets the grid's own checks
    with pytest.raises(motor_sealed_pack.SealedPackRefused, match="document_malformed"):
        motor_sealed_pack.grid_bank(
            {**document, "schema": "other"}, records, version="1.9", pool=material
        )


def test_the_grid_store_and_producer_read_only_a_grid():
    document, _records, _material = _batch()
    assert motor_sealed_grid.check_document(document) == {}
    with pytest.raises(ValueError):
        motor_sealed_grid.check_grid_document(document)
    raw = Path(motor_sealed_source.__file__).read_text(encoding="utf-8")
    assert "grid.check_grid_document" in raw and "grid.check_document" not in raw


# -- the copy code, end to end ------------------------------------------------------------------------------------------------


@pytest.fixture
def pool_graded(monkeypatch):
    """Motor 1.9 and RB 2.0 as pool-graded versions in their sealed modules' tables (their overlay entries do this)."""
    for module, version in (
        (motor_sealed_dual_pack, "1.9"),
        (f08_sealed_dual_pack, "2.0"),
    ):
        monkeypatch.setattr(
            module,
            "POOL_VERSIONS",
            {**module.POOL_VERSIONS, version: ("evaluation", "case")},
        )


def _motor_batch():
    document, records, material = _batch()
    return MOTOR, "1.9", document, records, material


def _rb_batch():
    """RB 2.0's document with the two keys the copy code reads: an empty case list and a case id per record."""
    document, records, material = rb_tests._batch()
    return (
        RB,
        "2.0",
        {**document, "cases": []},
        [{**record, "case_id": record["job_id"]} for record in records],
        material,
    )


@pytest.mark.parametrize("batch", [_motor_batch, _rb_batch])
def test_the_batch_is_canonicalised_copied_and_received(batch, pool_graded, tmp_path):
    challenge, version, document, records, material = batch()
    carried = {**document, "pool": material}
    raw, source_fp, canonical_fp = copy_package.canonical_batch(
        challenge, version, carried, records
    )
    again = json.loads(raw)
    raw_2, _source, canonical_2 = copy_package.canonical_batch(
        challenge, version, again["document"], again["records"]
    )
    assert (raw_2, canonical_2) == (raw, canonical_fp)  # canonical is a fixed point
    # nothing of the batch is renamed or lost: there is no batch case, every row is the pool's
    assert again["document"] == carried
    assert sorted(r["case_id"] for r in again["records"]) == sorted(
        r["case_id"] for r in records
    )
    copied, header = copy_package.make_copy(
        challenge,
        version,
        again["document"],
        again["records"],
        key=bytes(range(32)),
        hotkey="validator",
    )
    (tmp_path / source.SEALED_BATCH_FILE).write_bytes(copied)
    (tmp_path / copy_package.HEADER_FILE).write_bytes(header)
    copy_bank, canonical_bank = copy_package.receive(
        challenge, version, tmp_path, hotkey="validator"
    )
    assert sorted(map(tuple, copy_bank["inputs"].tolist())) == sorted(
        map(tuple, canonical_bank["inputs"].tolist())
    )
    for bank in (copy_bank, canonical_bank):
        assert set(bank["cohorts"]) == {pool_exam.POOL_COHORT}
        shown = json.dumps([list(bank["case_ids"]), list(bank["reference_records"])])
        assert not any(r["case_id"] in shown for r in records)
    assert source_fp.startswith("sha256:")


def test_a_pool_only_document_without_a_case_list_still_refuses_in_the_copy_code(
    pool_graded,
):
    """The finding this shape answers (door-code 6718): the copy code reads ``cases`` and each record's ``case_id``."""
    challenge, version, document, records, material = _rb_batch()
    bare = {k: v for k, v in document.items() if k != "cases"}
    with pytest.raises(KeyError):
        copy_package.canonical_batch(
            challenge, version, {**bare, "pool": material}, records
        )


# -- the pack pieces ----------------------------------------------------------------------------------------------------------


def test_the_definition_is_over_zero_sealed_rows():
    document, records, material = _batch()
    bank = pool_version.strip_pool(_bank(document, records, material))
    definition = m.definition(bank=bank, train_raw=b"")
    assert definition["pool_only"] is True
    assert definition["graded_outputs"] == list(m.graded_outputs())
    assert m.validate_definition(definition) is definition
    for change in (
        {"pool_only": False},
        {"sealed_method": "x"},
        {"graded_outputs": []},
        {"reference_receipt_sha256": "x"},
    ):
        with pytest.raises(pool_only_pack.Refused, match="pool_only_definition"):
            m.validate_definition({**definition, **change})
    with pytest.raises(pool_only_pack.Refused, match="holds_a_sealed_row"):
        m.definition(bank={**bank, "cohorts": ("decision_sealed_grid",)}, train_raw=b"")


def test_the_applied_pack_is_motors_form_with_the_repeat_and_law_gates():
    applied = m.applied_pack(bank_rows=[])
    registered = motor_sealed_dual_pack.applied_pack()
    assert applied["hard_gates"] == [m.REPEAT_GATE, m.LAW_GATE]
    assert m.LAW_GATE == motor_physics.GATE
    assert {k: v for k, v in applied.items() if k != "hard_gates"} == {
        k: v for k, v in registered.items() if k != "hard_gates"
    }
    with pytest.raises(pool_only_pack.Refused, match="holds_a_sealed_row"):
        m.applied_pack(bank_rows=[{"cohort": "decision_sealed_grid"}])
    with pytest.raises(pool_only_pack.Refused, match="no_base_measure"):
        m.measure()


def test_a_bank_with_a_sealed_row_or_no_pool_row_is_not_a_pool_only_bank():
    document, records, material = _batch()
    bank = _bank(document, records, material)
    mixed = dict(bank, cohorts=("decision_sealed_grid", *bank["cohorts"][1:]))
    assert not m.is_pool_bank(mixed)
    assert not m.is_pool_bank(dict(bank, cohorts=()))
    assert not m.is_pool_bank(None)


def test_the_module_reaches_no_grid_measure_or_bank_test():
    for name in ("is_sealed_bank", "grid_shape", "adapter_for_bank", "GRID", "COHORT"):
        with pytest.raises(AttributeError):
            getattr(m, name)
    assert motor_sealed_dual_pack.OUTPUT == m.OUTPUT
    assert motor_sealed_dual_pack.MINIMUM_LEGS == m.MINIMUM_LEGS
    assert set(m.FILES) >= {"motor19_pool_only.py", "pool_only_pack.py"}
    assert {"motor_physics.py", "probe_design.py", "pool_law_probes.py"} <= set(m.FILES)
    assert m.producer_digest().startswith("sha256:")


# -- the repeat-agreement gate --------------------------------------------------------------------------------------------------


def _row(n=0):
    return kit.row_of(_sealed(n))


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r: r.pop("record_now"),
        lambda r: r["record_now"].pop("magnet_min_b_t"),
        lambda r: r["record_now"]["phase_flux_linkage_wb"].pop("C"),
        lambda r: r["outputs"].pop("torque_nm"),
        lambda r: r["outputs"].update(torque_nm=[1.0]),
        # not the 60 rotor-step values
        lambda r: r["record_now"].update(magnet_min_b_t=0.4),
        lambda r: r["record_now"].update(magnet_min_b_t={"scalar": 0.4}),
        lambda r: r.pop("thermal"),
        lambda r: r["thermal"].pop("applied_power_w_per_m"),
        lambda r: r.pop("magnet_field"),
        lambda r: r["magnet_field"].update(magnet_b5_t_min_over_magnets=[0.5]),
    ],
)
def test_a_solver_record_that_misses_or_doubles_a_field_is_refused(mutate):
    record = copy.deepcopy(_record(0))
    mutate(record)
    with pytest.raises(ValueError):
        kit.outputs_of(record)
    inputs = {**dict(zip(DESIGNS, _design(0), strict=True)), **FIXED}
    with pytest.raises(pool_only_bank.PoolOnlyBankRefused, match="unreadable"):
        kit.batch([(inputs, record)], level_rule_sha256=None, hidden_boxes=_TEST_HIDDEN)


def test_every_record_names_the_level_rule_the_batch_is_built_under():
    rule = "e" * 64
    inputs = {**dict(zip(DESIGNS, _design(0), strict=True)), **FIXED}
    named = {**_record(0), "level_rule_sha256": rule}
    document, _records = kit.batch(
        [(inputs, named)], level_rule_sha256=rule, hidden_boxes=_TEST_HIDDEN
    )
    assert document["level_rule_sha256"] == rule
    for record, given in (
        (_record(0), rule),
        (named, None),
        ({**named, "level_rule_sha256": "f" * 64}, rule),
    ):
        with pytest.raises(pool_only_bank.PoolOnlyBankRefused, match="level_rule"):
            kit.batch(
                [(inputs, record)], level_rule_sha256=given, hidden_boxes=_TEST_HIDDEN
            )
    # the bank takes a document with or without the rule, and no other form of it
    document, records, material = _batch()
    assert m.is_pool_bank(
        _bank({**document, "level_rule_sha256": rule}, records, material)
    )
    for bad in ("x", "e" * 63, "E" * 64):
        with pytest.raises(
            pool_only_bank.PoolOnlyBankRefused, match="document_malformed"
        ):
            _bank({**document, "level_rule_sha256": bad}, records, material)


def test_the_scalars_are_read_as_the_public_train_builds_them():
    record = _record(1)
    got = kit.outputs_of(record)
    assert got["magnet_min_b_t"] == min(record["record_now"]["magnet_min_b_t"])
    assert got["magnet_b5_t"] == 0.5 + 1 / 128
    assert got["iron_loss_w_per_m"] == 3.5
    assert (got["winding_temp_c"], got["magnet_temp_c"]) == (81.0, 71.0)
    assert got["limit_crossing_j"] == 0.0


def test_the_repeat_gate_is_todays_paired_repeat_rule_on_the_torque_slice():
    gate = m.RepeatGate()
    row = _row()
    moved = list(row)
    moved[3] += 1e-3
    assert not gate.failed({}, row, [list(row), list(row)])
    assert gate.failed({}, row, [list(row), moved])
    assert gate.failed({}, row, [moved, list(row)])
    assert gate.failed({}, row, [moved, list(moved)])
    assert gate.failed({}, row, [row[:-1], list(row)])
    # a graded row that is no answer is the physics gate's finding
    assert not gate.failed({}, row[:-1], [list(row), list(row)])
    # exactly the native rule, its constants unchanged
    verdict = motor_exam.gates({"torque_nm": row[:60]}, {"torque_nm": moved[:60]})
    assert verdict["paired_repeat"] == motor_exam.FAIL


@pytest.mark.usefixtures("geometric_v1_stand_in")
@pytest.mark.parametrize("fails", [False, True])
def test_the_pool_only_measure_reads_the_repeat_gate_on_every_row(monkeypatch, fails):
    seen = []

    class Gate:
        name = m.REPEAT_GATE

        @staticmethod
        def failed(inputs, raw, twins):
            seen.append((inputs, raw, len(twins)))
            return fails

    toy = pool_only_tests.toy_binding()
    monkeypatch.setattr(
        pool_only_tests,
        "toy_binding",
        lambda: dataclasses.replace(toy, repeat_gate=Gate()),
    )
    result, _capture = pool_only_tests._grade(_accuracy_sets())
    assert list(result["gates"]) == [
        m.REPEAT_GATE,
        pool_exam.PHYSICS_GATE,
        pool_exam.SPEED_GATE,
        pool_exam.ACCURACY_GATE,
    ]
    assert result["gates"][m.REPEAT_GATE] is not fails
    assert all(twins == 2 for _i, _r, twins in seen) and seen
    if fails:
        assert result["D"] == 0.0 and len(seen) == 1
    else:
        assert result["D"] > 0.0


# -- the law gate -----------------------------------------------------------------------------------------------------------

J, ANGLE = "current_density_a_mm2", "current_angle_deg"


def _probes():
    document, _records, material = _batch()
    del document
    return material["law_probes"]


def _answer(inputs, mean):
    del inputs
    row = _row()
    return [mean + (v - sum(row[:60]) / 60) for v in row[:60]] + row[60:]


def _answers(document, torque):
    return [_answer(r["inputs"], torque(r["inputs"])) for r in document["rows"]]


def _physical(inputs):
    """A torque that rises with the current density and falls with the current angle (the registered signs)."""
    return 0.4 * inputs[J] * math.cos(math.radians(inputs[ANGLE]))


def test_the_probes_are_the_batchs_own_and_the_grids_draw():
    document, _records, material = _batch()
    probes = material["law_probes"]
    assert len(probes["rows"]) == PROBES
    again = [dict(d["inputs"]) for d in reversed(document["designs"])]
    assert (
        kit.law_probes(again) == probes
    )  # by content: the order of the designs is nothing
    other = [dict(row) for row in again]
    other[0][CONDITIONS[0]] += 1.0
    assert kit.law_probes(other) != probes  # another batch, another set
    for row in probes["rows"]:
        for (low, high), name in zip(
            motor_physics.PROBE_BOUNDS, domain.INPUTS, strict=True
        ):
            if row["probe"].get("kind") is None:
                assert low <= row["inputs"][name] <= high
    moved = {r["probe"]["dim"] for r in probes["rows"]} - {None}
    assert {domain.INPUTS[i] for i in moved} == {J, ANGLE}
    indexed = pool_law_probes.indexed(probes)
    assert len(probe_design.groups(indexed)) == 4
    for law in ("j_up", "j_zero"):
        assert len(probe_design.law_pairs(indexed, law)) == 4


@pytest.mark.parametrize(
    "torque,failed",
    [
        (_physical, []),
        (
            lambda x: (20.0 - x[J]) * math.cos(math.radians(x[ANGLE])),
            ["mean_torque_nm~" + J],
        ),
        (
            lambda x: 0.4 * x[J] * (1 + x[ANGLE] / 90),
            ["mean_torque_nm~" + ANGLE],
        ),
        (lambda x: -_physical(x), ["mean_torque_positive"]),
        (lambda x: 5.0, ["mean_torque_nm~" + ANGLE, "mean_torque_nm~" + J]),
    ],
)
def test_the_law_gate_is_todays_sign_laws_and_positive_torque(torque, failed):
    document = _probes()
    assert m.LawGate.failed(document, _answers(document, torque)) == failed


def test_the_law_gate_reads_the_signs_exactly_as_the_grids_response_does():
    """The same numbers through `physics_half.response_benefit` (the grid's own reader) fail the same laws."""
    from carbon.scoring import physics_half

    document = _probes()
    dims = [domain.INPUTS.index(J), domain.INPUTS.index(ANGLE)]
    spec = {
        "inputs": [J, ANGLE],
        "outputs": [motor_physics.OUTPUT],
        "exponent": [[None, None]],
        "band": [[None, None]],
        "span": [1.0, 1.0],
        "delta_range": list(probe_design.DELTA_RANGE),
        "sign_gates": [
            {"output": o, "input": i, "sign": s} for o, i, s in motor_physics.SIGN_GATES
        ],
    }
    for torque in (
        _physical,
        lambda x: 30.0 - x[J],
        lambda x: 5.0 + x[ANGLE] / 10 + x[J],
    ):
        answers = _answers(document, torque)
        means = [sum(a[:60]) / 60 for a in answers]
        groups = [
            {"base": g["base"], "dims": {k: g["dims"][d] for k, d in enumerate(dims)}}
            for g in probe_design.groups(pool_law_probes.indexed(document))
        ]
        _value, record = physics_half.response_benefit(
            groups,
            lambda i: [document["rows"][i]["inputs"][n] for n in (J, ANGLE)],
            lambda i, means=means: [means[i]],
            spec,
            [1.0],
        )
        assert m.LawGate.failed(document, answers) == record["sign_gate_failed"]


def test_an_answer_that_is_no_row_fails_by_its_own_name():
    document = _probes()
    answers = _answers(document, _physical)
    answers[-1] = answers[-1][:-1]
    assert m.LawGate.failed(document, answers) == ["probe_prediction_invalid"]


def test_the_measured_laws_gate_nothing_without_a_registered_margin():
    """`motor_physics` registers them as measured (points), with no margin: none is invented here."""
    measured = {name for name, kind, _o, _m in motor_physics.LAWS if kind == "measured"}
    assert set(m.LAW_MARGINS) == measured
    assert set(m.LAW_MARGINS.values()) == {None}
    assert all(margin is None for *_rest, margin in motor_physics.LAWS)
    document = _probes()
    # a model that breaks both (torque at zero current, a saturating curve) but keeps the signs is not gated
    assert (
        m.LawGate.failed(
            document,
            _answers(
                document,
                lambda x: 2.0 + x[J] ** 0.3 * math.cos(math.radians(x[ANGLE])),
            ),
        )
        == []
    )


@pytest.mark.parametrize(
    "change",
    [
        None,
        {},
        {"schema": "other"},
        {"rows": []},
        {"rows": [{}]},
        {"extra": 1},
        "missing_input",
        "not_finite",
        "half_a_group",
    ],
)
def test_a_malformed_probe_document_is_carbons(change):
    document = copy.deepcopy(_probes())
    if type(change) is dict and change:
        document.update(change)
    elif change == "missing_input":
        document["rows"][0]["inputs"].pop(J)
    elif change == "not_finite":
        document["rows"][0]["inputs"][J] = math.nan
    elif change == "half_a_group":
        document["rows"] = [r for r in document["rows"] if r["probe"]["sign"] != -1]
    else:
        document = change
    with pytest.raises(pool_law_probes.LawProbesRefused):
        pool_law_probes.rows(document, NAMES)


@pytest.mark.usefixtures("geometric_v1_stand_in")
@pytest.mark.parametrize("fails", [False, True])
def test_the_pool_only_measure_asks_the_law_gate_about_the_probe_rows(
    monkeypatch, fails
):
    """The probes are pool rows of no target: answered with the rest, read by the gate alone, never scored."""
    toy = pool_only_tests.toy_binding()
    seen = []
    probes = {"schema": pool_law_probes.SCHEMA, "rows": []}
    the_sets = _accuracy_sets()
    row = pool_only_tests.exam_rows(the_sets)
    inputs = next(r["inputs"] for r in row if r["cohort"] == pool_exam.POOL_COHORT)
    probes["rows"] = [
        {
            "probe": {"base": 0, "dim": None, "sign": 0},
            "inputs": {n: float(inputs[n]) for n in toy.input_names},
        }
    ]

    class Gate:
        name = m.LAW_GATE

        @staticmethod
        def failed(document, answers):
            seen.append((document, answers))
            return ["law"] if fails else []

    monkeypatch.setattr(
        pool_only_tests,
        "toy_binding",
        lambda: dataclasses.replace(toy, law_gate=Gate()),
    )
    real = pool_exam.measure_pool
    monkeypatch.setattr(
        pool_exam,
        "measure_pool",
        lambda **kw: real(**kw, law_probes=probes),
    )
    result, _capture = pool_only_tests._grade(the_sets)
    assert next(iter(result["gates"])) == m.LAW_GATE
    assert result["gates"][m.LAW_GATE] is not fails
    ((document, answers),) = seen
    assert document is probes and len(answers) == 1
    assert (result["D"] > 0.0) is not fails
    # probes without a gate, a gate without probes and a probe that is no exam row: Carbon's
    monkeypatch.setattr(pool_only_tests, "toy_binding", lambda: toy)
    with pytest.raises(pool_exam.ExamRefused, match="law_probes_do_not_match"):
        pool_only_tests._grade(the_sets)
    monkeypatch.setattr(
        pool_only_tests,
        "toy_binding",
        lambda: dataclasses.replace(toy, law_gate=Gate()),
    )
    probes["rows"][0]["inputs"][toy.input_names[0]] += 1234.5
    with pytest.raises(pool_exam.ExamRefused, match="law_probe_not_an_exam_row"):
        pool_only_tests._grade(the_sets)


def test_the_probes_are_counted_and_no_row_says_which_they_are():
    document, records, material = _batch()
    bank = _bank(document, records, material)
    counts = pool_version.row_accounting(material, dtype="<f8", challenge=MOTOR)
    assert counts["law_probes"] == PROBES and counts["unique_rows"] == 6 + PROBES
    shown = json.dumps([list(bank["case_ids"]), list(bank["reference_records"])])
    assert "probe" not in shown and "law" not in shown
    assert len({json.dumps(r, sort_keys=True) for r in bank["reference_records"]}) == 1


# -- the dispatch -----------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "config",
    [
        None,
        {},
        {"pool_versions": ["a"]},
        {"pool_versions": ["a", "b"], "subset_repeat": {}},
    ],
)
def test_a_malformed_dispatch_config_refuses(config):
    with pytest.raises(ValueError):
        m.dispatch(config)


def test_the_dispatch_registers_1_9_pool_only_and_never_beside_the_grid(monkeypatch):
    from carbon.scoring import dev_grid, pair_read_bound

    monkeypatch.setattr(m, "POOL_VERSIONS", {})
    monkeypatch.setattr(motor19_dual_pack, "POOL_VERSIONS", {})
    monkeypatch.setattr(pool_version, "_BINDINGS", {})
    monkeypatch.setattr(pool_grader, "_COMPANIONS", set(), raising=True)
    monkeypatch.setattr(dev_grid, "_REGISTERED", {})
    monkeypatch.setattr(pair_read_bound, "size_produce", lambda *a: None)
    pair = ["motor-pool-sealed-v4", "motor-sealed-pool-set"]
    assert m.sealed_adapter("1.9") is None
    with pytest.raises(ValueError, match="not installed"):
        m._writer(None, None)
    spec = m.dispatch({"pool_versions": pair})
    assert (spec["challenge"], spec["version"]) == (MOTOR, "1.9")
    assert m.POOL_VERSIONS == {"1.9": tuple(pair)}
    assert motor19_dual_pack.POOL_VERSIONS == {}
    adapter = m.sealed_adapter("1.9")
    assert (adapter.VERSION, adapter.EVALUATION_VERSION) == ("1.9", pair[0])
    assert m.sealed_adapter("1.8") is None
    assert pool_version._BINDINGS == {("motor", "1.9"): m.official_binding}
    with pytest.raises(ValueError, match="other pool versions"):
        m.dispatch({"pool_versions": ["other", pair[1]]})
    document, records, material = _batch()
    bank = _bank(document, records, material)
    assert spec["adapter_for_bank"](bank, "1.9").VERSION == "1.9"
    with pytest.raises(pool_only_pack.Refused, match="bank_population"):
        spec["adapter_for_bank"](dict(bank, cohorts=()), "1.9")
    monkeypatch.setattr(m, "POOL_VERSIONS", {})
    monkeypatch.setattr(motor19_dual_pack, "POOL_VERSIONS", {"1.9": tuple(pair)})
    with pytest.raises(ValueError, match="with the sealed grid"):
        m.dispatch({"pool_versions": pair})


def test_the_binding_is_1_9s_with_the_repeat_gate(monkeypatch):
    monkeypatch.setattr(pool_adapters, "_to_model_space", lambda kind, version: None)
    monkeypatch.setattr(motor18_dual_pack, "gates18", lambda curve, inputs: {})
    mine, grid = m.official_binding(), motor19_dual_pack.official_binding()
    assert mine.repeat_gate.name == m.REPEAT_GATE and grid.repeat_gate is None
    assert mine.law_gate.name == m.LAW_GATE and grid.law_gate is None
    assert mine.input_names == grid.input_names
    assert mine.physics_gates.gate_names == grid.physics_gates.gate_names
    assert mine.derive({}, _row()) == grid.derive({}, _row())


# -- the builder ------------------------------------------------------------------------------------------------------------


_SPEC = importlib.util.spec_from_file_location(
    "pool_pack_pool_only", ROOT / "scripts/dev/sealed_exam/pool_pack.py"
)
pool_pack = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(pool_pack)


@pytest.fixture
def constants(tmp_path, monkeypatch):
    """A registration file whose only rows say the two versions are pool-only (no menu, no sealed document)."""

    def write(value=True):
        path = tmp_path / "constants.json"
        path.write_text(
            json.dumps(
                {
                    "schema": pool_version.SCHEMA,
                    "versions": {
                        f"{MOTOR} 1.9": {"pool_only": value},
                        f"{RB} 2.0": {"pool_only": value},
                        f"{MOTOR} 1.8": {},
                    },
                }
            ),
            encoding="utf-8",
        )
        monkeypatch.setattr(pool_version, "CONSTANTS", path)
        # `registered_policies` binds its default path when defined, so it is pointed at this file too: the builder
        # reads these rows, never the committed registration (whose RB 2.0 row now registers a confirmation set)
        monkeypatch.setattr(
            pool_version,
            "registered_policies",
            lambda challenge, version, *, path=path: real(
                challenge, version, path=path
            ),
        )

    real = pool_version.registered_policies
    # these synthetic rows are not the committed testnet stand-in row: no stand-in listing applies to them
    from carbon.challenge_kit import standin_rows

    monkeypatch.setattr(standin_rows, "STANDIN_ROWS", {})
    # nor any committed testnet pin set (RB 2.0's adds an in-range document on an explicitly testnet process, v2 16918
    # testnet-env run): the builder reads these synthetic rows alone on every network
    from carbon.scoring import testnet_fixture_admission

    monkeypatch.setattr(testnet_fixture_admission, "testnet_pins", dict)
    write()
    return write


@pytest.mark.parametrize("batch", [_motor_batch, _rb_batch])
def test_a_pool_only_pack_builds_with_no_plain_batch(
    batch, pool_graded, constants, tmp_path, monkeypatch
):
    """Everything but the Challenge's own pack writer, which needs the version's registry entry."""
    from carbon.challenge_kit import version_registry

    challenge, version, document, records, material = batch()
    monkeypatch.setattr(
        version_registry,
        "find",
        lambda *a: pytest.fail("a pool-only build reads no predecessor"),
    )
    written = {}

    def writer(root, bank, *, version, **platform):
        written.update(bank=bank, version=version, platform=platform)
        Path(root).mkdir(parents=True)
        manifest = Path(root) / "manifest.json"
        manifest.write_text("{}", encoding="utf-8")
        return manifest

    monkeypatch.setattr(pool_pack._writer(challenge), "write_sealed_pack", writer)
    batch_dir = tmp_path / "batch"
    batch_dir.mkdir()
    (batch_dir / source.SEALED_BATCH_FILE).write_bytes(
        source.batch_bytes(document, records)
    )
    record = pool_pack.build(
        challenge=challenge,
        version=version,
        batch_dir=batch_dir,
        out_dir=tmp_path / "out",
        inference_image_id="sha256:" + "1" * 64,
        material=material,
    )
    assert record["rows"]["total"] == record["rows"]["pool"]
    assert record["rows"]["cells"] == record["rows"]["probes"] == 0
    assert set(written["bank"]["cohorts"]) == {pool_exam.POOL_COHORT}
    carried = source.read_batch(tmp_path / "out" / "pack")
    bank = source._build(
        challenge, source._kit(challenge), carried[0], carried[1], version
    )
    assert bank["case_ids"] == written["bank"]["case_ids"]
    shown = json.dumps(record)
    assert '"truths"' not in shown and not any(r["case_id"] in shown for r in records)


def test_a_motor_1_9_build_attaches_the_batch_s_law_probes_itself(
    pool_graded, constants, tmp_path, monkeypatch
):
    """exam-motor 17536: `pool_pack.build` never attached law_probes, so a Motor 1.9 pool-only build from a set dir
    refused pool_only_law_probes_not_the_batchs (testnet was bridged by a wrapper). The builder now attaches the batch's
    own law probes when the material has none, and the bank check passes without the
    wrapper."""
    challenge, version, document, records, material = _motor_batch()
    material = {k: v for k, v in material.items() if k != "law_probes"}
    attached = pool_pack._with_law_probes(challenge, version, material, document)
    assert attached["law_probes"] == pool_only_bank.law_probes(kit.kind(), document)
    # a material that already carries them is returned unchanged; another version's is untouched
    kept = pool_pack._with_law_probes(challenge, version, attached, document)
    assert kept is attached
    assert pool_pack._with_law_probes(challenge, "1.8", material, document) is material
    # Motor 1.10 is versioned on the same sealed batch form: it attaches its own version's law probes too
    newer = pool_pack._with_law_probes(challenge, "1.10", material, document)
    assert newer["law_probes"] == pool_only_bank.law_probes(kit.kind("1.10"), document)
    assert pool_pack._pool_only_kind(challenge, "1.10").version == "1.10"
    assert pool_pack._pool_only_kind(challenge, "1.11") is None

    def writer(root, bank, *, version, **platform):
        Path(root).mkdir(parents=True)
        manifest = Path(root) / "manifest.json"
        manifest.write_text("{}", encoding="utf-8")
        return manifest

    monkeypatch.setattr(pool_pack._writer(challenge), "write_sealed_pack", writer)
    batch_dir = tmp_path / "batch"
    batch_dir.mkdir()
    (batch_dir / source.SEALED_BATCH_FILE).write_bytes(
        source.batch_bytes(document, records)
    )
    record = pool_pack.build(
        challenge=challenge,
        version=version,
        batch_dir=batch_dir,
        out_dir=tmp_path / "out",
        inference_image_id="sha256:" + "1" * 64,
        material=material,
    )
    assert record["rows"]["total"] == record["rows"]["pool"]


def test_the_builder_s_pool_only_reading_is_exact(constants):
    assert pool_pack.pool_only_registered(MOTOR, "1.9") is True
    assert pool_pack.pool_only_registered(MOTOR, "1.8") is False
    assert pool_pack.pool_only_registered(MOTOR, "1.5") is False
    for value in (False, "HUMAN_INPUT", 1, "true"):
        constants(value)
        with pytest.raises(SystemExit, match="pool_only is not registered"):
            pool_pack.pool_only_registered(MOTOR, "1.9")


def test_the_input_dtype_is_the_pool_only_callers_alone(
    pool_graded, constants, tmp_path
):
    challenge, version, document, records, _material = _motor_batch()
    batch_dir = tmp_path / "batch"
    batch_dir.mkdir()
    (batch_dir / source.SEALED_BATCH_FILE).write_bytes(
        source.batch_bytes(document, records)
    )
    arguments = {
        "challenge": challenge,
        "batch_dir": batch_dir,
        "out_dir": tmp_path / "out",
        "inference_image_id": "sha256:" + "1" * 64,
    }
    with pytest.raises(SystemExit, match="give --input-dtype"):
        pool_pack.build(version=version, set_dir=tmp_path, **arguments)
    with pytest.raises(SystemExit, match="the A batch has it"):
        pool_pack.build(version="1.5", set_dir=tmp_path, input_dtype="<f8", **arguments)


# -- B3 (exam-motor 19238 facts): pair X records, the real crossing, the W1 box of the 8 old inputs --------------------


def _pair_x_record(n, crossing=None):
    """A pair X JOINED record in exam-motor's layout (run_sector + motor_pairx_join, 3 Dec 2026): no thermal, no
    magnet_field; the 60-value magnet lists under outputs ``*_per_position`` beside SCALAR ``magnet_min_b_t`` and
    ``magnet_b5_t``; record_now holds only the linkages. SYNTHETIC values."""
    steps = domain.ANGLE_STEPS
    base = _record(n)
    linkage = base["record_now"]["phase_flux_linkage_wb"]
    record = {
        "case_id": f"pairx-{n}",
        "status": "OK",
        "outputs": {
            "torque_nm": base["outputs"]["torque_nm"],
            "phase_flux_linkage_wb": linkage,
            "magnet_min_b_t": 9.0,  # a scalar on pair X: never read
            "magnet_min_b_t_per_position": [0.3 + (k % 5) / 1000 for k in range(steps)],
            "magnet_b5_t": 9.0,  # a scalar on pair X: never read
            "magnet_b5_t_per_position": [0.45 + (k % 7) / 1000 for k in range(steps)],
        },
        "record_now": {"phase_flux_linkage_wb": linkage},
    }
    if crossing is not None:
        record["limit_crossing_j"] = crossing
    return record


#: A pair X geometry (not 8 poles), inside the synthetic transfer boxes.
_PAIR_X = {"poles": 10, "slots": 12}


def test_a_pair_x_record_is_read_with_unscored_fills_and_its_crossing():
    out = kit.outputs_of(_pair_x_record(0), _PAIR_X)
    assert out["magnet_min_b_t"] == 0.3 and out["magnet_b5_t"] == 0.45
    assert [out[name] for name in ("iron_loss_w_per_m", "winding_temp_c")] == [
        kit.FILL
    ] * 2
    assert out["magnet_temp_c"] == kit.FILL and out["limit_crossing_j"] == kit.FILL
    assert kit.outputs_of(_pair_x_record(0, 3.5), _PAIR_X)["limit_crossing_j"] == 3.5
    assert len(kit.row_of({"outputs": out})) == 246
    # no thermal and no magnet_field on an 8-pole design, or with no inputs: never pair X, refused
    for inputs in ({"poles": 8, "slots": 24}, None):
        with pytest.raises(ValueError):
            kit.outputs_of(_pair_x_record(0), inputs)
    # a carried crossing that is not a finite number above 0 is the reference's fault
    for bad in (0.0, -1.0, float("nan"), "3"):
        with pytest.raises(ValueError, match="limit_crossing_j"):
            kit.outputs_of(_pair_x_record(0, bad), _PAIR_X)
    broken = _pair_x_record(0)
    broken["outputs"].pop("magnet_b5_t_per_position")
    with pytest.raises(ValueError):
        kit.outputs_of(broken, _PAIR_X)


def test_an_8p24s_carrier_record_keeps_its_real_crossing():
    carrier = {**_record(1), "limit_crossing_j": 4.25}
    assert kit.outputs_of(carrier)["limit_crossing_j"] == 4.25
    assert kit.outputs_of(_record(1))["limit_crossing_j"] == kit.FILL


def test_a_real_shaped_batch_takes_pair_x_crossings_and_w1_old_inputs():
    name = DESIGNS[0]
    lo, hi = domain.INPUT_BOUNDS[name]
    w1 = {
        **dict(zip(DESIGNS, _design(0), strict=True)),
        **FIXED,
        name: hi + (hi - lo) / 2,
    }
    pair_x = {**dict(zip(DESIGNS, _design(1), strict=True)), **FIXED, **_PAIR_X}
    cases = [
        (w1, {**_record(0), "limit_crossing_j": 2.0}),
        (pair_x, _pair_x_record(1, 3.0)),
    ]
    # SYNTHETIC old box: each of the 8 old inputs' kit range widened by its width on both sides
    old = {k: (a - (b - a), b + (b - a)) for k, (a, b) in domain.INPUT_BOUNDS.items()}
    _document, records = kit.batch(
        cases, level_rule_sha256=None, hidden_boxes={**_TEST_HIDDEN, "old": old}
    )
    assert sorted(r["outputs"]["limit_crossing_j"] for r in records) == [2.0, 3.0]
    # without the old box the out-of-kit W1 design refuses, as before
    with pytest.raises(pool_only_bank.PoolOnlyBankRefused, match="unreadable"):
        kit.batch(cases, level_rule_sha256=None, hidden_boxes=_TEST_HIDDEN)
