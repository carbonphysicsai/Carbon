"""The receiver half of the multi-row law gates (carbon/scoring/relation_gate_grade.py `ask`, `split`, `ask_for`,
`host_key`; door-code 10070 piece 3, review-c 11576 B, v2 TERM 11039).

Claims:
1. The plan's rows join the bank rows at keyed positions of the ONE graded query, and the answers split back exactly:
   the bank answers in bank order, the gate answers in plan order.
2. The bank answers split back from a gated query grade exactly as a grade without gates.
3. The staged evidence binds the plan's digest: a receiver that asked another plan (another row order, other scored
   designs) refuses the grade as Carbon's (``relation_gate_plan_digest_mismatch``), never a FAIL of the model.
4. A report-only gate that fails is recorded and never fails the grade (the RB 2.0 L2 id, `rb_2_0.REPORT_ONLY`).
5. A version with no GateSet asks nothing more, needs no key and stages nothing.
6. No host key installed refuses typed (``relation_gate_key_unavailable``), never a default key.

The toy Challenge, the laws, every tol and U are SYNTHETIC test values (`test_relation_gate_grade`, `test_pool_exam`).
"""

from __future__ import annotations

import dataclasses
import json
import os
import sys
from pathlib import Path

import numpy as np
import pytest

REPOSITORY = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPOSITORY / "tests" / "cpu"))

from test_pool_exam import (
    ARGUMENTS,
    CEILING,
    FAST,
    POLICIES,
    exam_rows,
    sets,
    toy_binding,
)
from test_pool_plugin import INPUTS, fake_measure, good_serve
from test_relation_gate_grade import _gate_set, _scored

from carbon.scoring import crown_d, pool_version
from carbon.scoring import gate_runner as gr
from carbon.scoring import pool_exam as exam
from carbon.scoring import relation_gate_grade as rgg
from carbon.scoring.gate_laws import rb_2_0

KEY = bytes(range(32))
#: The RB 2.0 report-only id (L2), carried here by a SYNTHETIC smoothness law of the toy Challenge.
L2 = min(rb_2_0.REPORT_ONLY)


def _bank():
    return np.asarray(
        [[float(r["inputs"][n]) for n in INPUTS] for r in exam_rows(sets())],
        dtype=float,
    )


def _answer(serve, rows):
    """STAND-IN for the receiver's one graded inference: the model's raw answers to every query row, in query order."""
    return np.asarray(
        serve([dict(zip(INPUTS, map(float, row))) for row in rows]), dtype=float
    )


def _offset_off_bank(serve=good_serve):
    """Honest on the bank rows, +5 on the first output everywhere else: symmetric (passes the swap law) but it jumps
    next to every bank row (fails the smoothness law)."""
    held = {tuple(row) for row in _bank()}

    def model(rows):
        out = serve(rows)
        return [
            o if tuple(float(r[n]) for n in INPUTS) in held else [o[0] + 5.0, o[1]]
            for r, o in zip(rows, out)
        ]

    return model


def _measure(outputs, gate_set=None, evidence=None):
    capture = {}
    measured = exam.measure_pool(
        binding=toy_binding(),
        sets=sets(),
        policies=POLICIES,
        bank_rows=exam_rows(sets()),
        outputs=outputs,
        repeats=[outputs, outputs],
        base_measure=fake_measure,
        base_arguments=ARGUMENTS,
        speed_call_seconds=FAST,
        ceiling_seconds=CEILING,
        capture=capture,
        **(
            {}
            if gate_set is None
            else {"relation_gates": gate_set, "relation_evidence": evidence}
        ),
    )
    return measured, capture


def _gated(serve, gate_set, grade_id="grade-1", scored=None):
    """The receiver half end to end: ask, one inference, split, grade with the staged evidence."""
    asked = rgg.ask(
        gate_set, KEY, grade_id, _bank(), _scored(sets()) if scored is None else scored
    )
    bank_answers, evidence = rgg.split(asked, _answer(serve, asked.query))
    with rgg.staged(evidence):
        staged = rgg.take()
    return _measure(bank_answers.tolist(), gate_set, staged)


def test_rows_are_placed_in_the_one_query_and_split_back_exactly():
    gate_set = _gate_set(sets())
    bank = _bank()
    asked = rgg.ask(gate_set, KEY, "grade-1", bank, _scored(sets()))
    plan = rgg.plan(gate_set, rgg.grade_seed(KEY, "grade-1"), _scored(sets()))
    n, m = len(bank), len(plan.rows)
    assert m > 0 and asked.query.shape == (n + m, bank.shape[1])
    # every query position holds exactly one bank row or one gate row
    positions = np.concatenate([asked.bank_positions, asked.gate_positions])
    assert sorted(positions.tolist()) == list(range(n + m))
    assert np.array_equal(asked.query[asked.bank_positions], bank)
    assert np.array_equal(asked.query[asked.gate_positions], plan.rows)
    # keyed placement: not simply appended, the same for the same grade, another for another grade
    assert asked.gate_positions.tolist() != list(range(n, n + m))
    again = rgg.ask(gate_set, KEY, "grade-1", bank, _scored(sets()))
    assert np.array_equal(again.query, asked.query)
    other = rgg.ask(gate_set, KEY, "grade-2", bank, _scored(sets()))
    assert other.gate_positions.tolist() != asked.gate_positions.tolist()
    # the split: bank answers in bank order, gate answers in plan order, the plan's digest bound
    answers = _answer(good_serve, asked.query)
    bank_answers, evidence = rgg.split(asked, answers)
    assert np.array_equal(bank_answers, _answer(good_serve, bank))
    assert set(evidence) == {"seed", "answers", "plan_digest"}
    assert evidence["seed"] == rgg.grade_seed(KEY, "grade-1")
    assert evidence["answers"] == _answer(good_serve, plan.rows).tolist()
    assert evidence["plan_digest"] == gr.plan_digest(plan)


def test_the_bank_answers_grade_as_a_grade_without_gates():
    plain, _ = _measure(_answer(good_serve, _bank()).tolist())
    gated, capture = _gated(good_serve, _gate_set(sets()))
    assert gated["gates"].pop(exam.RELATION_GATE) is True
    assert gated["gates"] == plain["gates"]
    assert (gated["A"], gated["D"]) == (plain["A"], plain["D"])
    assert {g["verdict"] for g in capture["relation_gates"]["gates"].values()} == {
        "PASS"
    }


def test_a_plan_the_grade_does_not_remake_refuses_typed():
    gate_set = _gate_set(sets())
    # the receiver asked on other scored designs (another plan): Carbon's refusal, never a FAIL of the honest model
    with pytest.raises(exam.ExamRefused, match="relation_gate_plan_digest_mismatch"):
        _gated(good_serve, gate_set, scored=_scored(sets())[:-1])
    # answers in another row order under the right seed: the digest of another grade's plan is refused the same way
    asked = rgg.ask(gate_set, KEY, "grade-1", _bank(), _scored(sets()))
    bank_answers, evidence = rgg.split(asked, _answer(good_serve, asked.query))
    other = rgg.ask(gate_set, KEY, "grade-2", _bank(), _scored(sets()))
    with pytest.raises(exam.ExamRefused, match="relation_gate_plan_digest_mismatch"):
        _measure(
            bank_answers.tolist(),
            gate_set,
            {**evidence, "plan_digest": other.plan_digest},
        )
    # answers of another length cannot be split: Carbon's refusal
    with pytest.raises(rgg.RelationGateRefused, match="relation_gate_answers_split"):
        rgg.split(asked, _answer(good_serve, asked.query)[:-1])


def _with_l2(report_only):
    """The toy set with its smoothness law carried under the RB 2.0 L2 id (SYNTHETIC), report-only as given."""
    gate_set = _gate_set(sets())
    swap, smooth = gate_set.gates
    return dataclasses.replace(
        gate_set,
        gates=(swap, dataclasses.replace(smooth, gate_id=L2)),
        report_only=frozenset(report_only),
    )


def test_a_report_only_gate_that_fails_never_fails_the_grade():
    cheat = _offset_off_bank()
    # graded: the jump fails the gate, so the grade
    measured, capture = _gated(cheat, _with_l2(()))
    assert measured["gates"][exam.RELATION_GATE] is False
    assert capture["relation_gates"]["gates"][L2]["verdict"] == "FAIL"
    assert "report_only" not in capture["relation_gates"]
    # report-only (L2, v2 TERM 11039): the same FAIL is recorded and the grade passes the gate
    measured, capture = _gated(cheat, _with_l2(rb_2_0.REPORT_ONLY))
    assert measured["gates"][exam.RELATION_GATE] is True
    record = capture["relation_gates"]
    assert record["gates"][L2]["verdict"] == "FAIL"
    assert record["gates"]["zz_swap"]["verdict"] == "PASS"
    assert record["report_only"] == [L2]
    assert all(measured["gates"].values())
    # a graded gate that fails still fails the grade beside a report-only one
    measured, _ = _gated(
        cheat, dataclasses.replace(_with_l2(()), report_only=frozenset({"zz_swap"}))
    )
    assert measured["gates"][exam.RELATION_GATE] is False


def test_a_report_only_name_that_is_no_gate_refuses():
    gate_set = dataclasses.replace(
        _gate_set(sets()), report_only=frozenset({"zz_none"})
    )
    with pytest.raises(exam.ExamRefused, match="relation_gate_report_only_unknown"):
        _gated(good_serve, gate_set)


def test_a_version_without_a_gate_set_asks_nothing_more(monkeypatch):
    monkeypatch.setattr(rgg, "REGISTERED", {})
    monkeypatch.setattr(rgg, "_HOST_KEY", None)  # no key is read for it
    bank = _bank()
    assert rgg.ask_for("zz-family", "1.0", {}, "grade-1", bank, _scored(sets())) is None
    assert rgg.take() is None
    assert pool_version._relation_arguments_of("zz-family", "1.0") == {}


def _registered(monkeypatch, tmp_path, gate_set):
    # SYNTHETIC sealed gate documents, pinned in a temporary constants row (`test_gate_facts_loader` covers the loader)
    facts = {"zz_fact": 1}
    sampler = {"schema": pool_version.GATE_SAMPLER_SCHEMA, "rows": [[0.5, 0.5]]}
    constants = tmp_path / "pool_constants.json"
    constants.write_text(
        json.dumps(
            {
                "schema": pool_version.SCHEMA,
                "versions": {
                    "zz-family 1.0": {
                        "gates": {
                            "facts_sha256": pool_version.gate_document_sha256(facts),
                            "sampler_sha256": pool_version.gate_document_sha256(
                                sampler
                            ),
                        }
                    }
                },
            }
        )
    )
    monkeypatch.setattr(pool_version, "CONSTANTS", constants)
    monkeypatch.setattr(
        rgg, "REGISTERED", {("zz-family", "1.0"): lambda f, s: gate_set}
    )
    return {pool_version.GATE_FACTS: facts, pool_version.GATE_SAMPLER: sampler}


def test_a_registered_version_asks_with_the_installed_host_key(monkeypatch, tmp_path):
    gate_set = _gate_set(sets())
    material = _registered(monkeypatch, tmp_path, gate_set)
    bank = _bank()
    monkeypatch.setattr(rgg, "_HOST_KEY", None)
    with pytest.raises(rgg.RelationGateRefused, match="relation_gate_key_unavailable"):
        rgg.ask_for("zz-family", "1.0", material, "grade-1", bank, _scored(sets()))
    k_crown = b"c" * 32
    rgg.install_key(k_crown)
    try:
        assert rgg.host_key() == crown_d.derive_key(k_crown, rgg.KEY_LABEL)
        asked = rgg.ask_for(
            "zz-family", "1.0", material, "grade-1", bank, _scored(sets())
        )
        expected = rgg.ask(gate_set, rgg.host_key(), "grade-1", bank, _scored(sets()))
        assert np.array_equal(asked.query, expected.query)
        assert asked.plan_digest == expected.plan_digest
    finally:
        rgg.install_key(None)
    with pytest.raises(rgg.RelationGateRefused, match="relation_gate_key_unavailable"):
        rgg.host_key()


def test_a_query_of_another_contract_refuses():
    gate_set = _gate_set(sets())
    bank = _bank()
    with pytest.raises(rgg.RelationGateRefused, match="query_contract_changed"):
        rgg.ask(gate_set, KEY, "grade-1", bank[:, :2], _scored(sets()))
    # a bank of another dtype than the material's input dtype
    with pytest.raises(rgg.RelationGateRefused, match="query_contract_changed"):
        rgg.ask(gate_set, KEY, "grade-1", bank.astype("<f4"), _scored(sets()), "<f8")
    # no material dtype given, and the bank's own dtype cannot hold the rows
    with pytest.raises(rgg.RelationGateRefused, match="rows_not_representable"):
        rgg.ask(gate_set, KEY, "grade-1", bank.astype("<f4"), _scored(sets()))
    with pytest.raises(rgg.RelationGateRefused, match="query_unreadable"):
        rgg.ask(gate_set, KEY, "grade-1", bank.tolist(), _scored(sets()))


@pytest.mark.skipif(os.name == "nt", reason="POSIX owner-only key file modes")
def test_receiver_start_installs_the_host_key_from_the_menu_key_file(tmp_path):
    from carbon.challenge_validator import crown_average_host as host

    try:
        host.install({})
        with pytest.raises(rgg.RelationGateRefused, match="key_unavailable"):
            rgg.host_key()
        key = tmp_path / "k"
        key.write_bytes(b"c" * 32)
        key.chmod(0o600)
        host.install({"menu_draw": {"key_file": str(key)}})
        assert rgg.host_key() == crown_d.derive_key(b"c" * 32, rgg.KEY_LABEL)
    finally:
        host.install({})
