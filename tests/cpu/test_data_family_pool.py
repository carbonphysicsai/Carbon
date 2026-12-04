"""A family's pool-only Exam from its facts file (`carbon.scoring.data_family_pool`; case-procs T2). Synthetic facts only."""

from __future__ import annotations

import hashlib
import io
import json

import numpy as np
import pytest

from carbon.challenge_kit import data_family_build as dfb
from carbon.challenge_kit import physical_public_train
from carbon.scoring import data_family_pool as dfp
from carbon.scoring import family_graders, family_pool

APPLIED = {
    "schema": "carbon.scoring.dual-benchmark-pack.v4",
    "scope": "SYNTHETIC_DEVELOPMENT",
    "challenge": "zz-data-family",
    "legs": {
        leg: {
            "components": [
                {
                    "metric": metric,
                    "unit": "1",
                    "transform": "unit_benefit",
                    "scale": None,
                    "weight": 1.0,
                }
            ],
            "minimum": None,
        }
        for leg, metric in (
            ("A", "robust_fidelity_benefit"),
            ("D", "verified_value_benefit"),
        )
    },
    "value_weight": 0.5,
    "combination": "weighted_arithmetic_mean",
    "decision_policy": {
        "VERIFIED_FEASIBLE": {"eligible": True, "maximum_D": 1.0},
        "MISSED_OPPORTUNITY": {"eligible": False, "maximum_D": 0.0},
        "NONE_FEASIBLE": {"eligible": False, "maximum_D": 0.0},
    },
}
POOL = {
    "kind": "zzdatafamily",
    "evaluation": "zz-data-family-pool-sealed-v1",
    "case_id": "zz-sealed-pool-set",
    "design_names": ["length", "load"],
    "output": {"quantity": "beam[d, M]", "unit": "1"},
    "applied": APPLIED,
    "gate_names": ["d_not_negative"],
    "minimum_legs": ["A", "D"],
}


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _pin(tmp_path, **pool_changes):
    folder = tmp_path / "kits" / "zz"
    folder.mkdir(parents=True, exist_ok=True)
    n = np.arange(8, dtype="<f8")
    x = np.stack([0.6 + 0.05 * n, 0.3 + 0.1 * n, np.full(8, 3.0)], axis=1)
    y = np.stack([x[:, 1] * x[:, 0] ** 3 / 9.0, x[:, 1] * x[:, 0]], axis=1)
    train = physical_public_train._npz(x.astype("<f4"), y.astype("<f4"))
    buffer = io.BytesIO()
    np.savez(buffer, inputs=x.astype("<f4"), references=y.astype("<f4"))
    practice = buffer.getvalue()
    for name, raw in (("train.npz", train), ("practice.npz", practice), ("e", b"{}")):
        (folder / name).write_bytes(raw)
    facts = {
        "schema": dfb.FACTS_SCHEMA,
        "challenge": "zz-data-family",
        "version": "0.1",
        "scope": "PUBLIC_ZZ_DATA_FAMILY_DEVELOPMENT_ONLY",
        "schemas": {"interface": "i", "limits": "l", "resources": "r"},
        "train": {"path": "train.npz", "sha256": _sha(train), "dtype": "<f4"},
        "practice": {"path": "practice.npz", "sha256": _sha(practice)},
        "solver_evidence": {"path": "e", "sha256": _sha(b"{}")},
        "inputs": {"names": ["length", "load", "ei"], "units": ["1", "1", "1"]},
        "outputs": {"names": ["d", "moment"], "units": ["1", "1"]},
        "physics_contract": {"law": "synthetic"},
        "important_limit_definition": {"constraints": {}},
        "design_objective": {"sense": None},
        "error_scale": {"scales": {"d": {"value": 1.0}, "moment": {"value": 1.0}}},
        "train_format": "npz",
        "pool": {**POOL, **pool_changes},
    }
    raw = json.dumps(facts, sort_keys=True).encode()
    (folder / "facts.json").write_bytes(raw)
    return {"path": "kits/zz/facts.json", "sha256": _sha(raw)}


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(dfb, "_ROOT", tmp_path)
    dfb._read.cache_clear()
    yield tmp_path
    dfb._read.cache_clear()


def _derive(inputs, answer):
    return {**answer, "slope": 1.5 * answer["d"] / inputs["length"]}


def _gates(_inputs, answer):
    return () if answer["d"] >= 0 else ("d_not_negative",)


def test_the_exam_holds_the_facts_and_the_family_physics(root):
    exam = dfp.exam(_pin(root), own_file="zz_pool.py", derive=_derive, gates=_gates)
    assert (exam.challenge, exam.version, exam.kind) == (
        "zz-data-family",
        "0.1",
        "zzdatafamily",
    )
    assert exam.input_names == ("length", "load", "ei")
    assert exam.design_names == ("length", "load")
    assert exam.outputs == ("d", "moment") and exam.gate_names == ("d_not_negative",)
    assert exam.applied == APPLIED and exam.applied is not APPLIED
    assert exam.derive is _derive and exam.gates is _gates
    assert exam.files[0] == "zz_pool.py"
    assert set(dfp.FILES) | set(family_pool.FILES) <= set(exam.files)
    grader = family_pool.Grader(exam)
    assert grader.CHALLENGE == "zz-data-family" and grader.KIND == "zzdatafamily"


def test_a_family_without_derived_outputs_or_gates_writes_no_physics(root):
    exam = dfp.exam(_pin(root, gate_names=[]), own_file="zz_pool.py")
    assert exam.gate_names == ()
    assert exam.derive({}, {"d": 1.0, "moment": 2.0}) == {"d": 1.0, "moment": 2.0}
    family_pool.Grader(exam)


@pytest.mark.parametrize(
    "changes,code",
    [
        ({"design_names": ["length", "q"]}, "facts_pool_design_names"),
        ({"output": {"quantity": "q"}}, "facts_pool_output"),
        ({"applied": {**APPLIED, "challenge": "other"}}, "facts_pool_applied"),
        (
            {"applied": {k: v for k, v in APPLIED.items() if k != "value_weight"}},
            "facts_pool_applied",
        ),
        ({"kind": ""}, "facts_pool_ids"),
        ({"gate_names": ["g", "g"]}, "facts_pool_gate_names"),
    ],
)
def test_a_malformed_pool_fact_refuses_by_name(root, changes, code):
    with pytest.raises(dfb.DataFamilyRefused) as err:
        dfp.exam(_pin(root, **changes), own_file="zz_pool.py", gates=_gates)
    assert str(err.value) == code


def test_gate_names_and_gate_code_must_agree(root):
    with pytest.raises(
        dfb.DataFamilyRefused, match="facts_pool_gates_differ_from_code"
    ):
        dfp.exam(_pin(root), own_file="zz_pool.py")
    with pytest.raises(
        dfb.DataFamilyRefused, match="facts_pool_gates_differ_from_code"
    ):
        dfp.exam(_pin(root, gate_names=[]), own_file="zz_pool.py", gates=_gates)


def test_facts_without_a_pool_block_refuse(root, tmp_path):
    pin = _pin(root)
    facts = json.loads((tmp_path / "kits/zz/facts.json").read_bytes())
    del facts["pool"]
    raw = json.dumps(facts).encode()
    (tmp_path / "kits/zz/facts.json").write_bytes(raw)
    with pytest.raises(dfb.DataFamilyRefused, match="facts_pool_fields"):
        dfp.exam({**pin, "sha256": _sha(raw)}, own_file="zz_pool.py")


def test_the_family_import_rule_allows_the_shared_data_files(tmp_path):
    """C4 finding 3: a family module may import the shared producer files it lists; data_family_pool and its T1 module
    are two of them, so a module that uses them passes the rule, and one that imports anything else does not.
    """
    here = family_graders._HERE
    files = {(here / name).resolve() for name in (*dfp.FILES, *family_pool.FILES)}
    module = tmp_path / "zz_pool.py"
    module.write_text(
        "from carbon.scoring import data_family_pool, family_pool\n"
        "EXAM = data_family_pool.exam({}, own_file='zz_pool.py')\n"
    )
    files.add(module.resolve())
    assert family_graders._outside(module, files) is None
    module.write_text("from carbon.challenge_registry import exam_registry\n")
    assert (
        family_graders._outside(module, files)
        == "carbon.challenge_registry.exam_registry"
    )


@pytest.mark.parametrize(
    "own_file,ok",
    [
        ("zz_pool.py", True),
        ("../families/zz/zz_pool.py", True),
        ("../challenge_kit/zz_pool.py", True),
        ("../../zz_pool.py", False),
        ("families/zz_pool.py", False),
        ("../Families/zz_pool.py", False),
        ("zz_pool.txt", False),
        ("/abs/zz_pool.py", False),
    ],
)
def test_the_family_module_may_sit_outside_carbon_scoring(root, own_file, ok):
    """case-procs G2 item 3: the module file is named relative to carbon/scoring, so a family module elsewhere under
    carbon is ../<package>/<name>.py; nothing above carbon and no other shape is taken.
    """
    pin = _pin(root, gate_names=[])
    if ok:
        assert dfp.exam(pin, own_file=own_file).files[0] == own_file
    else:
        with pytest.raises(dfb.DataFamilyRefused, match="facts_pool_own_file"):
            dfp.exam(pin, own_file=own_file)


def test_a_module_outside_carbon_scoring_resolves_inside_carbon():
    here = family_graders._HERE
    resolved = (here / "../families/zz/zz_pool.py").resolve()
    assert resolved.is_relative_to(here.parent)


# --- C4 finding 7: the pool material holds the TRAIN dtype (pool_only_bank.Kind.input_dtype)


def test_the_exam_carries_the_facts_train_dtype(root):
    exam = dfp.exam(_pin(root), own_file="zz_pool.py", gates=_gates)
    assert exam.input_dtype == "<f4"
    assert family_pool.Grader(exam)._of("0.1").bank_kind().input_dtype == "<f4"


def test_a_material_of_another_dtype_refuses_at_bank_build(root):
    from carbon.challenge_kit import pool_only_bank

    kind = (
        family_pool.Grader(dfp.exam(_pin(root), own_file="zz_pool.py", gates=_gates))
        ._of("0.1")
        .bank_kind()
    )
    material = {"input_dtype": "<f8", "input_names": list(kind.input_names), "sets": []}
    with pytest.raises(pool_only_bank.PoolOnlyBankRefused) as err:
        pool_only_bank._check_truths(kind, material, [])
    assert err.value.code == pool_only_bank.MATERIAL_DTYPE == "pool_only_material_dtype"
    # the same dtype spelled another way passes the check (the next one runs)
    pool_only_bank._check_truths(kind, {**material, "input_dtype": "float32"}, [])


def test_a_kind_without_input_dtype_is_unchecked_and_unchanged():
    """door-code condition: an absent input_dtype leaves every Exam and Kind as before; Motor 1.9's pool-only Kind names
    none, so its material of either dtype reaches the next check as today."""
    import dataclasses

    from carbon.challenge_kit import motor_pool_only_pack, pool_only_bank

    assert dataclasses.fields(family_pool.Exam)[-1].default is None
    kind = motor_pool_only_pack.kind()
    assert kind.input_dtype is None
    for dtype in ("<f4", "<f8"):
        material = {
            "input_dtype": dtype,
            "input_names": ["not", "the", "names"],
            "sets": [],
        }
        with pytest.raises(pool_only_bank.PoolOnlyBankRefused) as err:
            pool_only_bank._check_truths(kind, material, [])
        assert err.value.code == "pool_only_material_interface"
