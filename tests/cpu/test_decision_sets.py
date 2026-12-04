"""The sealed decision set in the grade (owner DECISION-SET-SEALED, 25 Nov 2026: "each new exam gets a sealed decision set
for the trust test ... its own committed key, never scored or shown"; bank 10156 GAP 2, door-code 10225).

Claims:
1. A version whose pool constants register a ``decision`` block carries its sealed decision sets in the material, by
   their registered fingerprint; material without a registration, a registration without material, or other sets refuse.
2. The decision rows are bank pool rows answered in the same inference, and they enter NO part of the grade: the returned
   measure is identical to the grade without them, and no confirmation-style number is kept for them.
3. Their cases join the per-case error file as source 3 (case-errors v3), apart from the open cases, and the trust
   skill T never reads them.
4. A decision target that is an open target, or outside the coverage plan, is the exam's fault (refused before a grade).
5. The pack half (`pool_pack.py build --decision-dir`, like ``--confirmation-dir``): a registered decision needs the
   directory, an unregistered one refuses it, and only sets with the registered fingerprint enter the material.

Every value is a SYNTHETIC fixture (`test_crown_confirmation`).
"""

from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_pool_exam import ARGUMENTS, CEILING, FAST, exam_rows, toy_binding
from test_pool_multiclass_regions import (  # noqa: F401  (geometric_v1_stand_in is a fixture)
    geometric_v1_stand_in,
)
from test_pool_physics_score import _registered, _sets
from test_pool_plugin import SHELL, fake_measure, good_serve
from test_pool_plugin import toy_target as exam_target

from carbon.scoring import case_errors, pool_exam, pool_version

ROOT = Path(__file__).resolve().parents[2]


def _decision_sets():
    # distinct target ids and designs from the open sets; a decision set need not hold every class
    return ((exam_target("in0k9", 830), exam_target("edge0k9", 840, shell=SHELL)),)


def _grade(open_sets, policies, material, *, deciding=None, serve=good_serve):
    groups = () if deciding is None else deciding
    rows = exam_rows(open_sets + groups)
    outputs = serve([r["inputs"] for r in rows])
    capture = {}
    result = pool_exam.measure_pool(
        binding=toy_binding(),
        sets=open_sets,
        policies=policies,
        bank_rows=rows,
        outputs=outputs,
        repeats=[outputs, outputs],
        base_measure=fake_measure,
        base_arguments=ARGUMENTS,
        speed_call_seconds=FAST,
        ceiling_seconds=CEILING,
        capture=capture,
        decision_sets=deciding,
        **material,
    )
    return result, capture


def _deciding_policies():
    open_sets, deciding = _sets(), _decision_sets()
    # the class map holds every target of both (the exam seats build one map for the pack)
    policies, material = _registered(open_sets + deciding, threshold=2.5)
    plain = policies
    policies = dataclasses.replace(policies, decision={"sets_sha256": "b" * 64})
    return open_sets, deciding, plain, policies, material


@pytest.mark.usefixtures("geometric_v1_stand_in")
def test_the_decision_rows_enter_no_part_of_the_grade():
    open_sets, deciding, plain, policies, material = _deciding_policies()
    without, plain_capture = _grade(open_sets, plain, material)
    with_set, capture = _grade(open_sets, policies, material, deciding=deciding)
    assert with_set == without
    # no key of the grade names the decision set (every pool grade already carries "decision_outcome")
    assert not {"decision", "decision_sets"} & set(with_set)
    assert "decision_sets" not in json.dumps(with_set)
    assert "decision" not in capture and "confirmation" not in capture
    # the capture keys are the plain grade's, plus nothing for the decision set
    assert set(capture) == set(plain_capture)


@pytest.mark.usefixtures("geometric_v1_stand_in")
def test_the_decision_cases_join_the_case_errors_as_source_3():
    open_sets, deciding, plain, policies, material = _deciding_policies()
    _result, plain_capture = _grade(open_sets, plain, material)
    _result, capture = _grade(open_sets, policies, material, deciding=deciding)
    assert "decision_case_errors_unavailable" not in capture
    content, before = capture["case_errors"], plain_capture["case_errors"]
    n_open = len(before["source"])
    assert content["source"][:n_open] == before["source"]
    assert set(content["source"][n_open:]) == {case_errors.SOURCE_DECISION}
    assert len(content["source"]) > n_open
    assert all(row >= 0 for row in content["row_index"])
    assert case_errors.SOURCE_DECISION == 3
    trust = (ROOT / "carbon/scoring/pool_trust.py").read_text(encoding="utf-8")
    assert "case_errors.SOURCE_DECISION:" in trust


@pytest.mark.usefixtures("geometric_v1_stand_in")
def test_the_material_must_match_the_registration():
    open_sets, deciding, plain, policies, material = _deciding_policies()
    with pytest.raises(pool_exam.ExamRefused) as refused:
        _grade(open_sets, policies, material)
    assert refused.value.code == "decision_sets_do_not_match_the_registration"
    with pytest.raises(pool_exam.ExamRefused) as refused:
        _grade(open_sets, plain, material, deciding=deciding)
    assert refused.value.code == "decision_sets_do_not_match_the_registration"
    with pytest.raises(pool_exam.ExamRefused) as refused:
        _grade(open_sets, policies, material, deciding=(open_sets[0],))
    assert refused.value.code == "decision_target_is_an_exam_target"


def test_the_pool_constants_register_the_fingerprint_and_the_material_must_carry_it():
    assert pool_version._decision({"sets_sha256": "a" * 64}) == {
        "sets_sha256": "a" * 64
    }
    assert pool_version._decision(pool_version._ABSENT) is None
    with pytest.raises(pool_version.PoolConstantsNotRegistered):
        pool_version._decision({"sets_sha256": "A" * 64})
    groups = [[{"stand-in": 1}]]
    digest = pool_version.decision_sets_sha256(groups)
    material = {pool_version.DECISION_SETS: groups}
    assert pool_version.decision_sets({}, None) is None
    for args, code in (
        ((material, None), "decision_sets_without_a_registration"),
        (({}, {"sets_sha256": digest}), "decision_sets_missing_from_the_sealed_pack"),
        ((material, {"sets_sha256": "0" * 64}), "decision_sets_sha256_mismatch"),
    ):
        with pytest.raises(pool_exam.ExamRefused) as refused:
            pool_version.decision_sets(*args)
        assert refused.value.code == code


def _accuracy_only_entry(document):
    from test_accuracy_only_exam import _entry

    return _entry()


def _older_shape_entry(document):
    # a registered row of the older shape that loads in full (no row_check, no HUMAN_INPUT pin): live Motor 1.8
    # (Cooling 1.8 still holds HUMAN_INPUT coverage pins and refuses before the decision block; release g10622)
    return json.loads(json.dumps(document["versions"]["electric-motor-magnetics 1.8"]))


@pytest.mark.parametrize(
    "key, entry_of",
    [
        ("fixture 9.9", _accuracy_only_entry),
        ("electric-motor-magnetics 1.8", _older_shape_entry),
    ],
)
def test_both_row_shapes_register_a_decision_block(tmp_path, key, entry_of):
    """Restacked on ca2370ea: an accuracy-only row (RB 2.0 / Motor 1.9's shape, closed key set `_ACCURACY_ONLY_KEYS`) and
    an older-shape row both register the ``decision`` block; absent is None; a malformed block refuses, and so does a
    ``classes`` list (the confirmation block's, which no grade of a decision set reads).
    """
    document = json.loads(pool_version.CONSTANTS.read_bytes())
    challenge, version = key.rsplit(" ", 1)
    digest = "d" * 64

    def policies(decision=None):
        entry = entry_of(document)
        assert "decision" not in entry
        if decision is not None:
            entry["decision"] = decision
        path = tmp_path / "pool_constants.json"
        path.write_text(json.dumps({**document, "versions": {key: entry}}))
        return pool_version.registered_policies(challenge, version, path=path)

    assert policies().decision is None
    assert policies({"sets_sha256": digest}).decision == {"sets_sha256": digest}
    for bad in (
        {"sets_sha256": "x"},
        {"sets_sha256": digest, "extra": 1},
        {"sets_sha256": digest, "classes": ["a"]},
        pool_version.HUMAN_INPUT,
    ):
        with pytest.raises(pool_version.PoolConstantsNotRegistered):
            policies(bad)


def test_the_decision_designs_are_plain_bank_rows():
    source = (ROOT / "carbon/scoring/pool_version.py").read_text(encoding="utf-8")
    body = source[source.index("def rows_from_material") :]
    body = body[: body.index("\ndef ")]
    assert "DECISION_SETS" in body
    assert "decision" not in pool_version.POOL_RECORD


# -- the pack half: pool_pack.py build --decision-dir (mirrors test_pool_pack_confirmation) -----------------------------

PACK_GROUPS = [[{"stand_in": "decision-document"}]]
PACK_MATERIAL = {"input_dtype": "<f8", "sets": [[{"stand_in": "open-document"}]]}


def _pool_pack():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "pool_pack_decision_under_test",
        ROOT / "scripts/dev/sealed_exam/pool_pack.py",
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def pack_registry(monkeypatch):
    from types import SimpleNamespace

    state = {"rule": None, "asked": []}
    monkeypatch.setattr(
        pool_version,
        "registered_policies",
        lambda challenge, version: SimpleNamespace(
            confirmation=None, decision=state["rule"]
        ),
    )
    monkeypatch.setitem(pool_version.KINDS, "zz-family", "synthetic")

    def from_dir(path, **kwargs):
        state["asked"].append((path, kwargs))
        return {"sets": PACK_GROUPS}

    monkeypatch.setattr(pool_version, "material_from_set_dir", from_dir)
    monkeypatch.setattr(pool_version, "check_material", lambda material: material)
    monkeypatch.setattr(pool_version, "decision_sets", lambda material, rule: ())
    return state


def _pack_call(decision_dir):
    return _pool_pack()._with_decision(
        "zz-family", "1.0", dict(PACK_MATERIAL), decision_dir
    )


def test_a_version_with_no_decision_builds_as_before_and_refuses_a_directory(
    pack_registry,
):
    assert _pack_call(None) == PACK_MATERIAL
    with pytest.raises(SystemExit, match="registers no decision"):
        _pack_call(Path("/custody/decision"))


def test_a_version_with_a_decision_needs_the_directory(pack_registry):
    pack_registry["rule"] = {
        "sets_sha256": pool_version.decision_sets_sha256(PACK_GROUPS)
    }
    with pytest.raises(SystemExit, match="give --decision-dir"):
        _pack_call(None)


def test_the_registered_decision_sets_enter_the_material(pack_registry):
    pack_registry["rule"] = {
        "sets_sha256": pool_version.decision_sets_sha256(PACK_GROUPS)
    }
    material = _pack_call(Path("/custody/decision"))
    assert material[pool_version.DECISION_SETS] == PACK_GROUPS
    assert pool_version.CONFIRMATION_SETS not in material
    assert material["sets"] == PACK_MATERIAL["sets"]
    ((path, kwargs),) = pack_registry["asked"]
    assert path == Path("/custody/decision")
    assert kwargs["input_dtype"] == "<f8" and kwargs["kind"] == "synthetic"


def test_other_decision_sets_refuse(pack_registry):
    pack_registry["rule"] = {"sets_sha256": "0" * 64}
    with pytest.raises(SystemExit, match="not the registered ones"):
        _pack_call(Path("/custody/decision"))


def test_the_pack_cli_and_the_record_name_the_decision_sets():
    source = (ROOT / "scripts/dev/sealed_exam/pool_pack.py").read_text(encoding="utf-8")
    assert '"--decision-dir"' in source
    assert "decision_dir=args.decision_dir" in source
    assert '"decision_sets_sha256": (' in source
    wired = "material = _with_decision(challenge, version, material, decision_dir)"
    assert wired in source
    # never shown (owner DECISION-SET-SEALED; v2 RULING 29 Nov option a): the published hidden-set fingerprint, and so
    # the close release it is checked against, leaves the decision sets out
    assert "if key != pool_version.DECISION_SETS" in source


def test_the_published_fingerprint_never_names_the_decision_sets():
    from carbon.challenge_kit import hidden_set_fingerprint as hsf

    material = {**PACK_MATERIAL, pool_version.DECISION_SETS: PACK_GROUPS}
    published = hsf.fingerprint(
        "synthetic",
        "0.1",
        {k: v for k, v in material.items() if k != pool_version.DECISION_SETS},
    )
    assert pool_version.DECISION_SETS not in published["documents"]
    # the open set's close check is complete without them
    released = {k: v for k, v in material.items() if k != pool_version.DECISION_SETS}
    assert hsf.verify_release(published, released)["complete"] is True


def test_a_rows_decision_block_never_changes_or_enters_what_is_published():
    from carbon.challenge_registry import published_exam

    constants = (
        Path(__file__).resolve().parents[2]
        / "scripts/validator_host_classes/pool_constants.json"
    )
    text = constants.read_text(encoding="utf-8")

    def rows(node):
        for key, value in node.items():
            if key == "f08-ribbed-bracket 2.0":
                yield value
            elif isinstance(value, dict):
                yield from rows(value)

    [row] = rows(json.loads(text))
    sha = row["decision"]["sets_sha256"]
    kind = published_exam.ACCURACY_PARTS
    published = published_exam.registration(kind, row)
    without = {key: value for key, value in row.items() if key != "decision"}
    assert published is not None
    assert published == published_exam.registration(kind, without)
    assert sha[:8] not in json.dumps(published)
