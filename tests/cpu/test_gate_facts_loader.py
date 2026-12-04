"""The gate facts + sampler loader seam (door-code 13169): a version's multi-row law `GateSet` is built from two SEALED
documents carried in the grade's pool material, each pinned by its canonical sha256 in the version's constants row.

Claims:
1. Both shas match: the registered builder gets exactly the two sealed documents.
2. A missing, mismatched or malformed document refuses with its typed code (Carbon's, never the candidate's), and
   `_relation_arguments_of` turns it into `ExamRefused` with the same code.
3. No ``gates`` block and no builder: None (the grade unchanged). A builder without a block refuses
   ``gate_facts_unregistered`` (never built from defaults); a block without a builder, or gate documents in a version
   that registers none, refuse.
4. `check_material` takes both documents or neither, each well formed.
5. pool_pack requires ``--gate-facts`` / ``--gate-sampler`` when the row registers them and refuses them otherwise.

Every fact, share and sha here is a SYNTHETIC test value; no Challenge's gates are registered.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

REPOSITORY = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPOSITORY / "tests" / "cpu"))

from test_pool_pack_documents import _material, _pool_pack

from carbon.scoring import gate_laws as gl
from carbon.scoring import pool_exam, pool_version
from carbon.scoring import relation_gate_grade as rgg

KEY = ("zz-family", "1.0")
FACTS = {"zz_range": [0.2, 0.8], "zz_outputs": ["y"], "zz_count": 4}
SAMPLER = {
    "schema": pool_version.GATE_SAMPLER_SCHEMA,
    "rows": [[0.25, 0.75], [1.0, 0.0], [0.5, 0.5]],
}
GATE_SET = rgg.GateSet(gates=(), box=gl.Box(lower=(0.0,), upper=(1.0,)), count=1)


def _sha(document):
    return hashlib.sha256(
        json.dumps(
            document, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()


def _row(facts=FACTS, sampler=SAMPLER):
    return {"gates": {"facts_sha256": _sha(facts), "sampler_sha256": _sha(sampler)}}


def _constants(tmp_path, monkeypatch, entry, name="zz-family 1.0"):
    path = tmp_path / "pool_constants.json"
    versions = {} if entry is None else {name: entry}
    path.write_text(json.dumps({"schema": pool_version.SCHEMA, "versions": versions}))
    monkeypatch.setattr(pool_version, "CONSTANTS", path)
    return path


@pytest.fixture
def calls(monkeypatch):
    """A SYNTHETIC registered builder recording what it was given."""
    got = []

    def build(facts, sampler):
        got.append((facts, sampler))
        return GATE_SET

    monkeypatch.setattr(rgg, "REGISTERED", {KEY: build})
    return got


def _material_of(facts=FACTS, sampler=SAMPLER):
    out = {}
    if facts is not None:
        out[pool_version.GATE_FACTS] = facts
    if sampler is not None:
        out[pool_version.GATE_SAMPLER] = sampler
    return out


def test_the_sha_is_the_canonical_json_sha():
    assert pool_version.gate_document_sha256(FACTS) == _sha(FACTS)
    assert pool_version.gate_document_sha256(SAMPLER) == _sha(SAMPLER)


def test_both_shas_match_and_the_builder_gets_the_exact_documents(
    tmp_path, monkeypatch, calls
):
    _constants(tmp_path, monkeypatch, _row())
    material = _material_of()
    assert rgg.registered(*KEY, material) is GATE_SET
    assert len(calls) == 1
    facts, sampler = calls[0]
    assert facts is material[pool_version.GATE_FACTS] and facts == FACTS
    assert sampler is material[pool_version.GATE_SAMPLER] and sampler == SAMPLER


@pytest.mark.parametrize(
    "material, code",
    [
        (_material_of(facts=None), "gate_facts_missing"),
        (_material_of(sampler=None), "gate_sampler_missing"),
        ({}, "gate_facts_missing"),
        (None, "gate_facts_missing"),
        (_material_of(facts={**FACTS, "zz_count": 5}), "gate_facts_sha_mismatch"),
        (
            _material_of(sampler={**SAMPLER, "rows": [[0.5, 0.5]]}),
            "gate_sampler_sha_mismatch",
        ),
        (
            _material_of(sampler={**SAMPLER, "rows": [[float("nan"), 1.0]]}),
            "gate_sampler_sha_mismatch",
        ),
    ],
)
def test_a_missing_or_mismatched_document_refuses(
    tmp_path, monkeypatch, calls, material, code
):
    _constants(tmp_path, monkeypatch, _row())
    with pytest.raises(rgg.RelationGateRefused) as caught:
        rgg.registered(*KEY, material)
    assert caught.value.code == code
    assert calls == []
    with pytest.raises(pool_exam.ExamRefused) as caught:
        pool_version._relation_arguments_of(*KEY, material)
    assert caught.value.code == code


@pytest.mark.parametrize(
    "rows",
    [
        [],
        [[]],
        [[0.5, 0.4]],
        [[-0.5, 1.5]],
        [[0.5, 0.5], [1.0]],
        [[True, False]],
        [["0.5", "0.5"]],
        [[0.5, 0.5 + 1e-8]],
        "rows",
    ],
)
def test_a_malformed_sampler_refuses_even_at_its_registered_sha(
    tmp_path, monkeypatch, calls, rows
):
    sampler = {"schema": pool_version.GATE_SAMPLER_SCHEMA, "rows": rows}
    _constants(tmp_path, monkeypatch, _row(sampler=sampler))
    with pytest.raises(rgg.RelationGateRefused) as caught:
        rgg.registered(*KEY, _material_of(sampler=sampler))
    assert caught.value.code == "gate_sampler_malformed"
    assert calls == []


@pytest.mark.parametrize(
    "sampler",
    [
        {"schema": "carbon.pool.gate-sampler.v0", "rows": [[1.0]]},
        {"rows": [[1.0]]},
        {"schema": pool_version.GATE_SAMPLER_SCHEMA, "rows": [[1.0]], "extra": 1},
    ],
)
def test_a_sampler_of_another_schema_refuses(tmp_path, monkeypatch, calls, sampler):
    _constants(tmp_path, monkeypatch, _row(sampler=sampler))
    with pytest.raises(rgg.RelationGateRefused, match="gate_sampler_malformed"):
        rgg.registered(*KEY, _material_of(sampler=sampler))


def test_facts_that_are_not_an_object_refuse(tmp_path, monkeypatch, calls):
    facts = ["zz"]
    _constants(tmp_path, monkeypatch, _row(facts=facts))
    with pytest.raises(rgg.RelationGateRefused, match="gate_facts_malformed"):
        rgg.registered(*KEY, _material_of(facts=facts))


def test_a_sampler_row_within_1e_9_is_accepted(tmp_path, monkeypatch, calls):
    sampler = {
        "schema": pool_version.GATE_SAMPLER_SCHEMA,
        "rows": [[0.1] * 9 + [0.1 + 5e-10], [0] * 9 + [1]],
    }
    _constants(tmp_path, monkeypatch, _row(sampler=sampler))
    assert rgg.registered(*KEY, _material_of(sampler=sampler)) is GATE_SET


@pytest.mark.parametrize("entry", [None, {"a_multiplier": 1.0}])
def test_no_gates_block_and_no_builder_is_none(tmp_path, monkeypatch, entry):
    monkeypatch.setattr(rgg, "REGISTERED", {})
    _constants(tmp_path, monkeypatch, entry)
    assert rgg.registered(*KEY) is None
    assert rgg.registered(*KEY, {}) is None
    assert pool_version._relation_arguments_of(*KEY, {}) == {}


def test_a_builder_without_a_registered_block_refuses(tmp_path, monkeypatch, calls):
    _constants(tmp_path, monkeypatch, {"a_multiplier": 1.0})
    with pytest.raises(rgg.RelationGateRefused, match="gate_facts_unregistered"):
        rgg.registered(*KEY, _material_of())
    assert calls == []


def test_a_block_without_a_builder_refuses(tmp_path, monkeypatch):
    monkeypatch.setattr(rgg, "REGISTERED", {})
    _constants(tmp_path, monkeypatch, _row())
    with pytest.raises(
        rgg.RelationGateRefused, match="relation_gate_builder_unregistered"
    ):
        rgg.registered(*KEY, _material_of())


def test_gate_documents_in_a_version_registering_none_refuse(tmp_path, monkeypatch):
    monkeypatch.setattr(rgg, "REGISTERED", {})
    _constants(tmp_path, monkeypatch, {"a_multiplier": 1.0})
    with pytest.raises(
        rgg.RelationGateRefused, match="gate_documents_without_a_registration"
    ):
        rgg.registered(*KEY, _material_of())


@pytest.mark.parametrize(
    "gates, code",
    [
        ({"facts_sha256": "HUMAN_INPUT", "sampler_sha256": "0" * 64}, "not_registered"),
        ({"facts_sha256": "0" * 64}, "malformed"),
        ({"facts_sha256": "0" * 64, "sampler_sha256": "XYZ"}, "malformed"),
        (
            {"facts_sha256": "0" * 64, "sampler_sha256": "0" * 64, "other": 1},
            "malformed",
        ),
        (["0" * 64], "malformed"),
    ],
)
def test_a_malformed_block_refuses(tmp_path, monkeypatch, calls, gates, code):
    _constants(tmp_path, monkeypatch, {"gates": gates})
    with pytest.raises(rgg.RelationGateRefused, match="pool_constants_" + code):
        rgg.registered(*KEY, _material_of())


def test_a_builder_returning_another_type_refuses(tmp_path, monkeypatch):
    monkeypatch.setattr(rgg, "REGISTERED", {KEY: lambda facts, sampler: object()})
    _constants(tmp_path, monkeypatch, _row())
    with pytest.raises(rgg.RelationGateRefused, match="relation_gate_set_invalid"):
        rgg.registered(*KEY, _material_of())


def test_an_accuracy_only_row_may_carry_a_gates_block():
    assert "gates" in pool_version._ACCURACY_ONLY_KEYS


def test_check_material_takes_both_documents_or_neither():
    assert pool_version.check_material({**_material(), **_material_of()})
    for one in (_material_of(facts=None), _material_of(sampler=None)):
        with pytest.raises(pool_exam.ExamRefused, match="pool_material_malformed"):
            pool_version.check_material({**_material(), **one})
    for bad in (
        _material_of(facts=["zz"]),
        _material_of(sampler={**SAMPLER, "rows": [[0.5, 0.6]]}),
    ):
        with pytest.raises(pool_exam.ExamRefused, match="pool_material_malformed"):
            pool_version.check_material({**_material(), **bad})


def _pack_constants(tmp_path, entry):
    path = tmp_path / "pack_constants.json"
    path.write_text(
        json.dumps(
            {
                "schema": pool_version.SCHEMA,
                "versions": {"electric-motor-magnetics 9.9": entry},
            }
        )
    )
    return path


def test_the_pack_carries_both_registered_documents(tmp_path):
    pack = _pool_pack()
    out = pack._with_documents(
        "electric-motor-magnetics",
        "9.9",
        _material(),
        _material_of(),
        constants=_pack_constants(tmp_path, _row()),
    )
    assert out[pool_version.GATE_FACTS] == FACTS
    assert out[pool_version.GATE_SAMPLER] == SAMPLER


@pytest.mark.parametrize(
    "missing, flag",
    [
        (pool_version.GATE_FACTS, "gate-facts"),
        (pool_version.GATE_SAMPLER, "gate-sampler"),
    ],
)
def test_the_pack_requires_each_registered_document(tmp_path, missing, flag):
    pack = _pool_pack()
    documents = {k: v for k, v in _material_of().items() if k != missing}
    with pytest.raises(SystemExit, match="give --" + flag):
        pack._with_documents(
            "electric-motor-magnetics",
            "9.9",
            _material(),
            documents,
            constants=_pack_constants(tmp_path, _row()),
        )


@pytest.mark.parametrize(
    "extra, flag",
    [
        (pool_version.GATE_FACTS, "gate-facts"),
        (pool_version.GATE_SAMPLER, "gate-sampler"),
    ],
)
def test_the_pack_refuses_an_unregistered_gate_document(tmp_path, extra, flag):
    pack = _pool_pack()
    with pytest.raises(SystemExit, match="--" + flag + " refused"):
        pack._with_documents(
            "electric-motor-magnetics",
            "9.9",
            _material(),
            {extra: _material_of()[extra]},
            constants=_pack_constants(tmp_path, {"optimizer": {}}),
        )
