"""A registered admission-tests list (owner, 5 Dec 2026, REMOVE-ONSET-RULE-ALL-CELLS: the relaunch versions admit on
H, C, R, V; test O is removed).

Claims:
1. no registration (every version today) reads all five tests, bit for bit: a document without O refuses;
2. a version that registers H, C, R, V admits its cells on exactly those: a cell carries exactly the listed tests (a
   stray O refuses, as a missing one does), and a FAIL in any listed test leaves the cell report-only;
3. the list is a non-empty subset of H, C, O, R, V in that order, no repeat, headroom only, and keeps V when the
   version has typed outputs (their event part reads V);
4. the pool-constants row reads ``admission_tests`` as a list; a malformed one refuses; the published row accepts it.

Synthetic fixtures only.
"""

from __future__ import annotations

import dataclasses
import json

import pytest
import test_pool_headroom as headroom
import test_pool_physics_score as physics_tests
from test_accuracy_only_exam import _entry
from test_pool_physics_score import EDGE
from test_pool_typed_outputs import REC

from carbon.scoring import pool_physics_score as pps
from carbon.scoring import pool_version

FOUR = ("H", "C", "R", "V")
PASS4 = {t: "PASS" for t in FOUR}


def _doc(tests):
    return headroom.admission_doc(
        [headroom.cell("fixture-F1", EDGE, "f", 8.0, tests=tests)]
    )


def _rule(listed=None):
    rule = headroom.headroom_rule(_doc(headroom.PASS))
    return dataclasses.replace(rule, admission_tests=listed)


def test_no_registration_reads_all_five():
    rule = _rule()
    assert pps.admission_tests(rule) == pps.ADMISSION_TESTS
    assert pps.headroom_admission(_doc(headroom.PASS), rule).scored
    with pytest.raises(pps.PhysicsRefused, match="headroom_admission_cell_malformed"):
        pps.headroom_admission(_doc(PASS4), rule)


def test_a_registered_list_admits_on_exactly_its_tests():
    rule = _rule(FOUR)
    pps.check_rule(rule)
    assert pps.headroom_admission(_doc(PASS4), rule).scored
    with pytest.raises(pps.PhysicsRefused, match="headroom_admission_cell_malformed"):
        pps.headroom_admission(_doc(headroom.PASS), rule)  # a stray O
    with pytest.raises(pps.PhysicsRefused, match="headroom_admission_cell_malformed"):
        pps.headroom_admission(_doc({"H": "PASS", "C": "PASS", "V": "PASS"}), rule)
    for test in FOUR:
        document = headroom.admission_doc(
            [
                headroom.cell("fixture-F1", EDGE, "f", 8.0, tests=PASS4),
                headroom.cell(
                    "fixture-F1", EDGE, "g", 8.0, tests={**PASS4, test: "FAIL"}
                ),
            ]
        )
        admission = pps.headroom_admission(document, rule)
        assert admission.scored == (("fixture-F1", EDGE, "f"),)
        assert admission.not_admitted == (("fixture-F1", EDGE, "g"),)


@pytest.mark.parametrize(
    "listed",
    [(), ["H", "C", "R", "V"], ("V", "H"), ("H", "H"), ("H", "X"), ("H", 1)],
)
def test_a_malformed_list_refuses(listed):
    with pytest.raises(pps.PhysicsRefused, match="headroom_admission_tests_invalid"):
        pps.check_rule(_rule(listed))


def test_the_list_needs_headroom_and_keeps_v_with_typed_outputs():
    plain = dataclasses.replace(physics_tests.rule(), admission_tests=FOUR)
    with pytest.raises(pps.PhysicsRefused, match="headroom_admission_tests_invalid"):
        pps.check_rule(plain)
    typed = dataclasses.replace(_rule(("H", "C", "R")), typed_outputs=(REC,))
    with pytest.raises(pps.PhysicsRefused, match="headroom_admission_tests_invalid"):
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


def test_the_registration_reads_the_list(read):
    path = read(lambda e: e["physics"].update(admission_tests=list(FOUR)))
    policies = pool_version.registered_policies("fixture", "9.9", path=path)
    assert policies.physics.admission_tests == FOUR
    plain = pool_version.registered_policies("fixture", "9.9", path=read())
    assert plain.physics.admission_tests is None


@pytest.mark.parametrize(
    "listed", [None, [], "HCRV", ["V", "H"], ["H", "HUMAN_INPUT"], "HUMAN_INPUT"]
)
def test_a_malformed_registered_list_refuses(read, listed):
    path = read(lambda e: e["physics"].update(admission_tests=listed))
    with pytest.raises(pool_version.PoolConstantsNotRegistered):
        pool_version.registered_policies("fixture", "9.9", path=path)


def test_the_writer_reads_a_registered_list(tmp_path, capsys):
    import headroom_admission as writer

    draft = tmp_path / "draft.json"
    draft.write_text(
        json.dumps({k: v for k, v in _doc(PASS4).items() if k != "schema"})
    )
    out = tmp_path / "admission.json"
    args = ["--h-min", "4", "--h-lo", "2.5", "--n-min", "1"]
    write = ["write", "--draft", str(draft), "--out", str(out), *args]
    assert writer.main(write) == 1  # all five by default: the cell lacks O
    assert "headroom_admission_cell_malformed" in capsys.readouterr().out
    assert writer.main([*write, "--admission-tests", "H,C,R,V"]) == 0
    assert json.loads(capsys.readouterr().out)["admitted"] == 1
    assert writer.main(["check", str(out), *args, "--admission-tests", "H,C,R,V"]) == 0
    capsys.readouterr()
    assert writer.main(["check", str(out), *args, "--admission-tests", "H,R,C,V"]) == 1
    assert "headroom_admission_tests_invalid" in capsys.readouterr().out
