"""A pool-only exam of a family registered by data, from facts alone (`family_pool`; owner G-LEAD-97).

Claims: the family's pinned module gives a sealed bank, a copy, a pool binding, an adapter and a pack with no code naming the
family; the bank's truths are its records' own and a drifting batch refuses; the official binding reads its derive and its
gates; its producer digest holds its own file and every shared file it lists, and no live one; the pack builder finds its writer;
the grade's call carries every piece (the scoring itself is stubbed: a whole graded score is not proved here). Synthetic values only.
"""

from __future__ import annotations

import copy
import hashlib
import importlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

from test_family_graders import PRODUCERS, _install, clean  # noqa: F401  (a fixture)

import carbon
from carbon.challenge_kit import pool_only_bank
from carbon.scoring import (
    copy_package,
    family_graders,
    family_pool,
    physical_dual_pack,
    pool_exam,
    pool_grader,
    pool_only_pack,
    pool_version,
)
from carbon.scoring import sealed_batch_source as source

FAMILY, VERSION, KIND = "zz-synthetic", "0.1", "zzsynthetic"
FIXTURES = ROOT / "tests" / "fixtures" / "exam_registry"
NAME = "carbon.zz_synthetic_pool"
FIXED = {"speed": 3.0}


@pytest.fixture
def family(clean, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(pool_version, "_BINDINGS", dict(pool_version._BINDINGS))
    carbon.__path__.append(str(FIXTURES))
    importlib.invalidate_caches()
    raw = (FIXTURES / "zz_synthetic_pool.py").read_bytes().replace(b"\r\n", b"\n")
    block = {"module": NAME, "sha256": hashlib.sha256(raw).hexdigest()}
    row = {
        "kind": KIND,
        "opacity": ["case_id"],
        "baseline": None,
        "modules": {"sealed_kit": dict(block), "sealed_grader": dict(block)},
    }
    assert _install(tmp_path, {FAMILY: row}) == (FAMILY,), family_graders.refused()
    return sys.modules[NAME]


def _design(n):
    return [0.25 + n / 8, 0.5 + n / 16]


def _outputs(design, sign=1.0):
    a, b = design
    return {"total": sign * (a + b), "gap": a - b}


def _truth(design, sign=1.0):
    """What the family's derive gives of a design's outputs."""
    found = _outputs(design, sign)
    return {**found, "product": design[0] * found["total"]}


def _batch(module, count=4, outputs=("total", "gap", "product"), sign=1.0):
    rows = [
        (
            dict(zip(("a", "b"), _design(n), strict=True), **FIXED),
            _outputs(_design(n), sign),
        )
        for n in reversed(range(count))
    ]
    document, records = module.batch(rows, version=VERSION)
    spec = pool_grader.build_accuracy_target(
        target_id="t-1",
        conditions={"target_id": "t-1", "fixed": dict(FIXED)},
        outputs=outputs,
        u=dict.fromkeys(outputs, 0.01),
        box=[(0.0, 2.0), (0.0, 2.0)],
        designs=[_design(n) for n in range(count)],
        truths=[
            {k: _truth(_design(n), sign)[k] for k in outputs} for n in range(count)
        ],
    )
    material = {
        "schema": pool_version.MATERIAL_SCHEMA,
        "kind": KIND,
        "version": VERSION,
        "input_names": ["a", "b", "speed"],
        "design_names": ["a", "b"],
        "input_dtype": "<f8",
        "set_digest": "sha256:" + "0" * 64,
        "sets": [[pool_grader.dump_pool(spec)]],
    }
    return document, records, material


def _bank(module, count=4):
    document, records, material = _batch(module, count)
    return source._build(
        FAMILY, source._kit(FAMILY), {**document, "pool": material}, records, VERSION
    )


def test_the_bank_is_all_pool_rows_and_its_truths_are_the_records(family):
    import numpy as np

    bank = _bank(family)
    assert set(bank["cohorts"]) == {"pool_design"} and bank["inputs"].shape == (4, 3)
    assert np.isnan(bank["references"]).all() and bank["references"].shape == (4, 2)
    assert sorted(map(tuple, bank["inputs"].tolist())) == sorted(
        (*_design(n), 3.0) for n in range(4)
    )
    document, records, material = _batch(family)
    drifted = copy.deepcopy(records)
    drifted[0]["outputs"]["total"] += 0.5
    for bad, code in (
        ((document, drifted, material), "truth_differs_from_record"),
        ((document, records[1:], material), "record_missing"),
        (({**document, "schema": "other"}, records, material), "document_malformed"),
        ((document, records, {**material, "kind": "motor"}), "material_kind"),
        ((document, records, {**material, "version": "0.2"}), "material_version"),
    ):
        with pytest.raises(pool_only_bank.PoolOnlyBankRefused, match=code):
            family.sealed_bank(bad[0], bad[1], version=VERSION, pool=bad[2])
    with pytest.raises(pool_only_bank.PoolOnlyBankRefused, match="pool_only_version"):
        family.sealed_bank(document, records, version="0.2", pool=material)
    with pytest.raises(pool_only_bank.PoolOnlyBankRefused, match="material_missing"):
        family.sealed_bank(document, records, version=VERSION)


@pytest.mark.parametrize("outputs", [("total", "gap"), ("total",), ("gap", "product")])
def test_a_target_that_leaves_out_a_derived_output_refuses_the_exam(family, outputs):
    """Such an exam refuses every answer at the validity gate, a right one too (case-procs 7883): it is Carbon's, and met
    when the bank is built, never as a candidate's zero."""
    document, records, material = _batch(family, outputs=outputs)
    right = family.GRADER._of(VERSION).truths(
        {"a": 0.25, "b": 0.5, "speed": 3.0}, {"outputs": _outputs([0.25, 0.5])}
    )
    spec = pool_grader.load_pool(material["sets"][0][0])
    assert not pool_grader.agen_predictions_valid(
        [spec], lambda _conditions, designs: [right] * len(designs)
    )
    with pytest.raises(
        pool_only_bank.PoolOnlyBankRefused, match=family_pool.TARGET_OUTPUTS
    ):
        family.sealed_bank(document, records, version=VERSION, pool=material)


def test_a_record_that_fails_its_own_family_s_physics_gate_refuses_the_exam(family):
    """A reference fault is Carbon's and is met when the bank is built: graded, its right answer would fail the gate."""
    document, records, material = _batch(family, sign=-1.0)
    gates = pool_version.official_binding(KIND, VERSION).physics_gates
    inputs = {"a": 0.25, "b": 0.5, "speed": 3.0}
    answer = [_outputs([0.25, 0.5], -1.0)[k] for k in ("total", "gap")]
    assert gates.failed(inputs, answer) == ("total_not_negative",)
    with pytest.raises(
        pool_only_bank.PoolOnlyBankRefused, match=family_pool.TRUTH_GATE
    ):
        family.sealed_bank(document, records, version=VERSION, pool=material)


def _menu(monkeypatch, designs, duties=(("", FIXED),), prefix="", **drift):
    """One menu task of ``designs``, the first one's truth drifted (its rule and record are stand-ins: the record's sha
    binding is `test_pool_menu`'s)."""
    pool = {}
    for n, design in enumerate(designs):
        truth = {**_truth(design), **(drift if n == 0 else {})}
        pool[f"d{n}"] = {
            "design": tuple(design),
            "truth": {prefix + k: v for k, v in truth.items()},
        }
    task = SimpleNamespace(
        problem=SimpleNamespace(target_id="t1"),
        duties=duties,
        record=SimpleNamespace(pool=pool),
    )
    monkeypatch.setattr(pool_version, "registered_menu", lambda *_a, **_k: "rule")
    monkeypatch.setattr(pool_version, "menu_tasks", lambda *_a: (task,))


def _menu_evidence(family):
    document, records, material = _batch(family)
    material = {**material, pool_version.MENU: {"tasks": []}}
    bank = family.sealed_bank(document, records, version=VERSION, pool=material)
    return json.loads(bank["solver_evidence"])


def test_a_menu_design_the_batch_solved_carries_that_record_s_truth(
    family, monkeypatch
):
    solved, unsolved = [_design(0), _design(1)], [[1.5, 1.5], [1.25, 1.5]]
    _menu(monkeypatch, [*solved, *unsolved])
    # no record checks the last two: said, not refused
    assert _menu_evidence(family)["menu_designs_without_record"] == 2
    _menu(monkeypatch, solved)
    assert _menu_evidence(family)["menu_designs_without_record"] == 0
    # a truth that is not the record's, or a name the derive does not give
    for drift in ({"product": 9.0}, {"gap": 0.0}, {"other": 1.0}):
        _menu(monkeypatch, solved, **drift)
        with pytest.raises(
            pool_only_bank.PoolOnlyBankRefused, match=family_pool.MENU_TRUTH
        ):
            _menu_evidence(family)
    _menu(monkeypatch, unsolved, product=9.0)
    assert _menu_evidence(family)["menu_designs_without_record"] == 2


def test_a_menu_of_several_duties_is_read_by_its_duty(family, monkeypatch):
    duties = (("x", FIXED), ("y", {"speed": 4.0}))
    _menu(monkeypatch, [_design(0)], duties=duties, prefix="x/")
    # (duty y has no record)
    assert _menu_evidence(family)["menu_designs_without_record"] == 1
    # duty x's record says nothing of duty y's truth
    _menu(monkeypatch, [_design(0)], duties=duties, prefix="y/", product=9.0)
    assert _menu_evidence(family)["menu_designs_without_record"] == 1
    _menu(monkeypatch, [_design(0)], duties=duties, prefix="x/", product=9.0)
    with pytest.raises(
        pool_only_bank.PoolOnlyBankRefused, match=family_pool.MENU_TRUTH
    ):
        _menu_evidence(family)


def test_a_version_with_no_menu_has_the_evidence_it_had(family):
    evidence = json.loads(_bank(family)["solver_evidence"])
    assert set(evidence) == {"schema", "document", "records"}


def test_a_target_that_grades_what_the_derive_gives_takes_the_right_answer(family):
    document, records, material = _batch(family)
    assert family.sealed_bank(document, records, version=VERSION, pool=material)
    spec = pool_grader.load_pool(material["sets"][0][0])
    assert pool_grader.agen_predictions_valid(
        [spec], lambda _conditions, designs: [_truth(d) for d in designs]
    )


def test_the_batch_is_canonicalised_copied_and_received(family, tmp_path):
    document, records, material = _batch(family)
    raw, _source, canonical = copy_package.canonical_batch(
        FAMILY, VERSION, {**document, "pool": material}, records
    )
    again = json.loads(raw)
    copied, header = copy_package.make_copy(
        FAMILY,
        VERSION,
        again["document"],
        again["records"],
        key=bytes(range(32)),
        hotkey="validator",
    )
    (tmp_path / source.SEALED_BATCH_FILE).write_bytes(copied)
    (tmp_path / copy_package.HEADER_FILE).write_bytes(header)
    copy_bank, canonical_bank = copy_package.receive(
        FAMILY, VERSION, tmp_path, hotkey="validator"
    )
    assert json.loads(header)["canonical_digest"] == canonical
    for bank in (copy_bank, canonical_bank):
        assert pool_only_pack.is_pool_bank(bank)
        adapter = source._adapter(FAMILY, bank, VERSION, None)
        assert adapter.POOL_GRADED is True and adapter.CHALLENGE == FAMILY


def test_the_adapter_is_the_pool_variant_of_the_family_s_own_facts(family):
    bank = _bank(family)
    adapter = source._adapter(FAMILY, bank, VERSION, None)
    assert isinstance(adapter, pool_version.PoolVariant)
    assert (adapter.EVALUATION_VERSION, adapter.CASE_ID) == family.VERSIONS[VERSION]
    assert physical_dual_pack.input_names(adapter) == ["a", "b", "speed"]
    definition = adapter.definition(bank=bank, train_raw=b"")
    assert definition["graded_outputs"] == ["total", "gap"]
    assert adapter.validate_definition(definition) == definition
    with pytest.raises(pool_only_pack.Refused):
        adapter.validate_definition({**definition, "pool_only": False})
    applied = adapter.applied_pack(bank_rows=[{"cohort": "pool_design"}])
    assert applied["value_weight"] == 0.5
    # (no registered constants: the two gates every pool version has)
    assert applied["hard_gates"] == [pool_exam.PHYSICS_GATE, pool_exam.SPEED_GATE]
    with pytest.raises(pool_only_pack.Refused, match="holds_a_sealed_row"):
        adapter.applied_pack(bank_rows=[{"cohort": "decision_sealed_grid"}])
    # another population, or a mixed bank, has no grader
    mixed = dict(bank, cohorts=("decision_sealed_grid", *bank["cohorts"][1:]))
    assert source._adapter(FAMILY, mixed, VERSION, None) is None
    assert source._adapter(FAMILY, bank, "0.2", None) is None


def test_the_official_binding_reads_the_family_s_derive_and_gates(family):
    binding = pool_version.official_binding(KIND, VERSION)
    inputs = {"a": 2.0, "b": 1.0, "speed": 3.0}
    assert binding.derive(inputs, [3.0, 1.0]) == {
        "total": 3.0,
        "gap": 1.0,
        "product": 6.0,
    }
    gates = binding.physics_gates
    assert gates.gate_names == (family_pool.FINITE_GATE, "total_not_negative")
    assert gates.failed(inputs, [3.0, 1.0]) == ()
    assert gates.failed(inputs, [-1.0, 1.0]) == ("total_not_negative",)
    for bad in ([1.0], [1.0, 2.0, 3.0], [1.0, float("nan")], [1.0, "x"], None):
        assert gates.failed(inputs, bad) == (family_pool.FINITE_GATE,)
        assert binding.derive(inputs, bad) is None
    with pytest.raises(Exception, match="proof_suite"):
        binding.train_box(None)
    # registering it again is a no-op; no companion output was added to the shared table
    family.register_pool()
    assert "product" not in pool_grader._COMPANIONS


def test_its_digest_moves_with_every_file_it_lists_and_no_live_one_moves(family):
    adapter = source._adapter(FAMILY, _bank(family), VERSION, None)
    assert set(family_pool.FILES) <= set(adapter.FILES)
    assert physical_dual_pack.producer_digest(
        adapter
    ) == physical_dual_pack.producer_digest(family)
    for live in PRODUCERS:
        assert "family_pool.py" not in live.FILES, live
    here = ROOT / "carbon" / "scoring"
    assert all((here / name).is_file() for name in family.FILES)


def test_the_pack_builder_finds_its_writer_and_hands_it_the_platform(
    family, monkeypatch, tmp_path
):
    from carbon.scoring import sealed_pack_writer
    from scripts.dev.sealed_exam import pool_pack

    assert pool_pack._writer(FAMILY) is family
    seen = {}

    def write(chosen, kit, root, bank, **rest):
        seen.update(rest, chosen=chosen, kit=kit, bank=bank)
        return root / "manifest"

    monkeypatch.setattr(sealed_pack_writer, "write", write)
    bank = _bank(family)
    family.write_sealed_pack(tmp_path, bank, version=VERSION, inference_image_id="i")
    assert (seen["challenge"], seen["version"]) == (FAMILY, VERSION)
    assert seen["inference_image_id"] == "i" and seen["kit"] is family.GRADER
    assert isinstance(seen["chosen"], pool_version.PoolVariant)
    assert seen["is_sealed_bank"](bank)
    roles = family.private_roles(bank)
    assert set(roles) == {"case_bank", "reference_rows", "solver_evidence"}
    with pytest.raises(SystemExit):
        pool_pack._writer("no-such-family")


def test_the_grade_s_own_call_carries_every_piece_of_the_family(family, monkeypatch):
    """`PoolVariant.measure` hands `pool_exam.measure_pool` (a stand-in here: no score is computed) the family's binding, sets,
    rows and answers, and no base measure."""
    from carbon.challenge_registry import speed_gate

    bank = _bank(family)
    adapter = source._adapter(FAMILY, bank, VERSION, None)
    seen = {}

    def measure_pool(**arguments):
        seen.update(arguments)
        return {"gates": {}}

    monkeypatch.setattr(pool_exam, "measure_pool", measure_pool)
    monkeypatch.setattr(
        pool_version, "registered_policies", lambda *_a, **_k: "policies"
    )
    monkeypatch.setattr(pool_version, "registered_a_multiplier", lambda *_a, **_k: 1.0)
    monkeypatch.setattr(pool_version, "sealed_region", lambda *_a: None)
    monkeypatch.setattr(pool_version, "menu_tasks", lambda *_a: None)
    monkeypatch.setattr(pool_version, "registered_row_rule", lambda *_a, **_k: None)
    monkeypatch.setattr(speed_gate, "ceiling_seconds", lambda *_a: 1.0)
    definition = {
        **adapter.definition(bank=bank, train_raw=b""),
        "pool": bank["pool"],
    }
    rows = [
        {"case_id": c, "cohort": "pool_design", "inputs": row}
        for c, row in zip(bank["case_ids"], bank["inputs"].tolist(), strict=True)
    ]
    adapter.measure(
        bank_rows=rows,
        outputs=[[1.0, 2.0]] * len(rows),
        repeats=[],
        definition=definition,
        limits={},
        objective={},
        train_raw=b"",
        names=["a", "b", "speed"],
    )
    assert seen["binding"].kind == KIND and seen["binding"].version == VERSION
    assert [t.target_id for group in seen["sets"] for t in group] == ["t-1"]
    assert seen["bank_rows"] is rows and seen["input_dtype"] == "<f8"
    with pytest.raises(pool_only_pack.Refused, match="no_base_measure"):
        seen["base_measure"]()


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"files": ("x.py",)}, "FILES whole"),
        ({"design_names": ("other",)}, "names"),
        ({"outputs": ("total", "total")}, "names"),
        ({"gate_names": (family_pool.FINITE_GATE,)}, "names"),
    ],
)
def test_an_exam_that_does_not_hold_up_makes_no_grader(family, change, reason):
    import dataclasses

    with pytest.raises(ValueError, match=reason):
        family_pool.Grader(dataclasses.replace(family.EXAM, **change))
    with pytest.raises(ValueError, match="one Exam per version"):
        family_pool.Grader(family.EXAM, family.EXAM)


def test_a_grader_of_another_kind_than_its_row_is_refused(
    clean, monkeypatch, tmp_path  # noqa: F811
):
    monkeypatch.setattr(pool_version, "_BINDINGS", dict(pool_version._BINDINGS))
    carbon.__path__.append(str(FIXTURES))
    importlib.invalidate_caches()
    raw = (FIXTURES / "zz_synthetic_pool.py").read_bytes().replace(b"\r\n", b"\n")
    block = {"module": NAME, "sha256": hashlib.sha256(raw).hexdigest()}
    row = {
        "kind": "zzother",
        "opacity": [],
        "baseline": None,
        "modules": {"sealed_kit": dict(block), "sealed_grader": dict(block)},
    }
    assert _install(tmp_path, {FAMILY: row}) == ()
    assert "kind is not its row" in family_graders.refused()[FAMILY]
    assert source._kit(FAMILY) is None and family_graders.grader(FAMILY) is None
