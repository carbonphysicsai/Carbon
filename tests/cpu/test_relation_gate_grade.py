"""The multi-row law gates in a pool grade (carbon/scoring/relation_gate_grade.py; door-code 10070 piece 3, on
registry-a's pure core `gate_runner`).

Claims:
1. A version with no registered gate set calls `measure_pool` unchanged and lists no extra mandatory gate.
2. The per-grade seed is keyed by the host key and the grade id; a short key refuses.
3. An honest model passes every law; a model that keeps a table of the bank rows and answers otherwise elsewhere
   fails the one gate `relation_laws`, so the grade is GATE_FAILED with that gate name only, and the custody record
   holds gate ids and counts, never a row.
4. Missing evidence, answers of another shape, an unset tol and rows the bank dtype cannot hold refuse the grade as
   Carbon's (typed `relation_gate_*`), never a candidate failure.

The toy Challenge, the laws, every tol and U are SYNTHETIC test values (`test_pool_exam`, `test_gate_runner`).
"""

from __future__ import annotations

import dataclasses
import json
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

from carbon.scoring import gate_laws as gl
from carbon.scoring import gate_runner as gr
from carbon.scoring import pool_exam as exam
from carbon.scoring import pool_gates, pool_version
from carbon.scoring import relation_gate_grade as rgg

KEY = bytes(range(32))
KEYS = {
    "verdict",
    "failed_bases",
    "bases",
    "not_applicable",
    "worst_margin",
    "margin_unbounded",
}


def _swap(rows):
    rows[:, [1, 2]] = rows[:, [2, 1]]
    return rows


def _scored(the_sets):
    """The scored designs as the measure takes them: every pool row's inputs, unique, in input order."""
    rows = pool_gates.pool_rows(toy_binding(), [s for g in the_sets for s in g])
    return np.unique(
        np.asarray([[float(r["inputs"][n]) for n in INPUTS] for r in rows]), axis=0
    )


def _gate_set(the_sets, tol=0.5):
    scored = _scored(the_sets)
    low, high = float(scored[:, 1:].min()), float(scored[:, 1:].max())
    box = gl.Box(
        lower=(float(scored[:, 0].min()) - 1.0, low - 0.1, low - 0.1),
        upper=(float(scored[:, 0].max()) + 1.0, high + 0.1, high + 0.1),
    )

    def residual(inputs, outputs):
        return np.max(np.abs(outputs[:, 1, :] - outputs[:, 0, :]), axis=1)

    swap = gl.law(
        "zz_swap",
        "G2",
        "fresh",
        gl.copies(_swap),
        residual,
        tol,
        "Swapping the two design inputs leaves the answer.",
        2,
    )
    smooth = gl.smoothness(
        "zz_smooth", ("ulp",), [1.0, 1.0], 0.5, "A tiny step never jumps the answer."
    )
    return rgg.GateSet(gates=(swap, smooth), box=box, count=4)


def _table_cheat(bank):
    """Honest on the bank rows it was given, a different (asymmetric) answer everywhere else."""
    held = {tuple(r["inputs"][n] for n in INPUTS) for r in bank}

    def serve(rows):
        out = good_serve(rows)
        return [
            o if tuple(r[n] for n in INPUTS) in held else [r["x"] + 30 * r["y"], o[1]]
            for r, o in zip(rows, out)
        ]

    return serve


def _grade(serve=good_serve, *, gate_set=None, evidence="answer", input_dtype=None):
    the_sets = sets()
    rows = exam_rows(the_sets)
    gate_set = gate_set or _gate_set(the_sets)
    if evidence == "answer":
        # STAND-IN for the receiver: the plan rows appended to the one inference, answered by the same model
        seed = rgg.grade_seed(KEY, "grade-1")
        plan = rgg.plan(gate_set, seed, _scored(the_sets))
        asked = [dict(zip(INPUTS, map(float, row))) for row in plan.rows]
        evidence = {
            "seed": seed,
            "answers": serve(asked),
            "plan_digest": gr.plan_digest(plan),
        }
    outputs = serve([r["inputs"] for r in rows])
    capture = {}
    measured = exam.measure_pool(
        binding=toy_binding(),
        sets=the_sets,
        policies=POLICIES,
        bank_rows=rows,
        outputs=outputs,
        repeats=[outputs, outputs],
        base_measure=fake_measure,
        base_arguments=ARGUMENTS,
        speed_call_seconds=FAST,
        ceiling_seconds=CEILING,
        input_dtype=input_dtype,
        capture=capture,
        relation_gates=gate_set,
        relation_evidence=evidence,
    )
    return measured, capture


def test_a_version_with_no_gate_set_is_unchanged(monkeypatch):
    monkeypatch.setattr(rgg, "REGISTERED", {})
    assert pool_version._relation_arguments_of("zz-family", "1.0") == {}
    with rgg.staged({"seed": b"x" * 32, "answers": []}):
        assert pool_version._relation_arguments_of("zz-family", "1.0") == {}


def test_a_registered_version_passes_its_set_and_the_staged_evidence(
    monkeypatch, tmp_path
):
    gate_set = _gate_set(sets())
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
    material = {pool_version.GATE_FACTS: facts, pool_version.GATE_SAMPLER: sampler}
    evidence = {"seed": b"x" * 32, "answers": []}
    with rgg.staged(evidence):
        got = pool_version._relation_arguments_of("zz-family", "1.0", material)
    assert got == {"relation_gates": gate_set, "relation_evidence": evidence}
    # nothing staged: passed as None, and the measure refuses (Carbon's gap)
    assert (
        pool_version._relation_arguments_of("zz-family", "1.0", material)[
            "relation_evidence"
        ]
        is None
    )


def test_the_seed_is_keyed_by_the_host_key_and_the_grade():
    one = rgg.grade_seed(KEY, "grade-1")
    assert one == rgg.grade_seed(KEY, "grade-1")
    assert one != rgg.grade_seed(KEY, "grade-2")
    assert one != rgg.grade_seed(bytes(32), "grade-1")
    assert len(one) >= 16
    with pytest.raises(rgg.RelationGateRefused, match="key_unavailable"):
        rgg.grade_seed(b"short", "grade-1")


def test_an_honest_model_passes_every_law():
    measured, capture = _grade()
    assert measured["gates"][exam.RELATION_GATE] is True
    record = capture["relation_gates"]
    assert record["schema"] == rgg.RECORD_SCHEMA
    assert set(record["gates"]) == {"zz_swap", "zz_smooth"}
    assert all(
        g["verdict"] == "PASS" and g["failed_bases"] == 0
        for g in record["gates"].values()
    )
    # the S4 sidecar lists the gate with the others
    assert capture["gate_verdicts"]["measure"][exam.RELATION_GATE] == exam.PASS


def test_a_table_of_the_bank_fails_the_gate_and_names_only_it():
    bank = exam_rows(sets())
    measured, capture = _grade(_table_cheat(bank))
    assert measured["gates"][exam.RELATION_GATE] is False
    assert measured["D"] == 0.0
    assert exam.public(measured) == {
        "status": "GATE_FAILED",
        "gates": [exam.RELATION_GATE],
        "reasons": [],
    }
    record = capture["relation_gates"]
    assert record["gates"]["zz_swap"]["verdict"] == "FAIL"
    assert record["gates"]["zz_smooth"]["verdict"] == "FAIL"
    # custody holds ids, counts and the plan digest: never a row or an answer
    text = repr(record)
    assert set(record) == {"schema", "plan_sha256", "rows", "gates"}
    assert all(set(g) == KEYS for g in record["gates"].values())
    assert "inputs" not in text and "answers" not in text


def test_a_report_only_law_failing_alone_is_scored_and_a_graded_one_still_refuses():
    # owner RB21-L2-REPORT-ONLY: a law named report-only is recorded and never fails the grade; any other still refuses
    import dataclasses

    bank = exam_rows(sets())
    the_sets = sets()
    both = _gate_set(the_sets)
    ids = frozenset(g.gate_id for g in both.gates)
    recorded = dataclasses.replace(both, report_only=ids)
    measured, capture = _grade(_table_cheat(bank), gate_set=recorded)
    assert measured["gates"][exam.RELATION_GATE] is True
    assert capture["relation_gates"]["gates"]["zz_swap"]["verdict"] == "FAIL"
    assert capture["relation_gates"]["report_only"] == sorted(ids)
    one = dataclasses.replace(both, report_only=frozenset({"zz_swap"}))
    measured, _capture = _grade(_table_cheat(bank), gate_set=one)
    assert measured["gates"][exam.RELATION_GATE] is False


def test_an_unbounded_margin_is_kept_json_safe():
    bank = exam_rows(sets())
    cheat = _table_cheat(bank)

    def nan_off_bank(rows):
        return [
            [float("nan"), o[1]] if o != g else o
            for o, g in zip(cheat(rows), good_serve(rows))
        ]

    measured, capture = _grade(nan_off_bank)
    assert measured["gates"][exam.RELATION_GATE] is False
    for one in capture["relation_gates"]["gates"].values():
        assert one["worst_margin"] is None or np.isfinite(one["worst_margin"])


@pytest.mark.parametrize(
    "evidence, code",
    [
        (None, "relation_gate_evidence_unavailable"),
        ({"seed": "not-bytes", "answers": []}, "relation_gate_evidence_unavailable"),
        # no plan digest bound (review-c 11576 B): refused, never graded
        ({"seed": bytes(32), "answers": []}, "relation_gate_evidence_unavailable"),
        (
            {"seed": bytes(32), "answers": [[1.0, 2.0]], "plan_digest": "PLAN"},
            "relation_gate_refused_answers_shape",
        ),
        (
            {"seed": bytes(32), "answers": [], "plan_digest": "sha256:" + "0" * 64},
            "relation_gate_plan_digest_mismatch",
        ),
    ],
)
def test_missing_or_malformed_evidence_is_carbons_refusal(evidence, code):
    if type(evidence) is dict and evidence.get("plan_digest") == "PLAN":
        # the digest of the plan the grade re-makes: only the answers are wrong
        plan = rgg.plan(_gate_set(sets()), evidence["seed"], _scored(sets()))
        evidence = {**evidence, "plan_digest": gr.plan_digest(plan)}
    with pytest.raises(exam.ExamRefused, match=code):
        _grade(evidence=evidence)


def test_an_unset_tol_refuses_before_any_verdict():
    gate_set = _gate_set(sets())
    unset = dataclasses.replace(gate_set.gates[0], tol=None)
    gate_set = dataclasses.replace(gate_set, gates=(unset, gate_set.gates[1]))
    with pytest.raises(rgg.RelationGateRefused, match="refused_tol_unset"):
        rgg.plan(gate_set, bytes(32), _scored(sets()))


def test_rows_the_bank_dtype_cannot_hold_refuse():
    gate_set = _gate_set(sets())
    plan = rgg.plan(gate_set, rgg.grade_seed(KEY, "grade-1"), _scored(sets()))
    assert rgg.representable(plan, None) and rgg.representable(plan, "<f8")
    assert not rgg.representable(plan, "<f4")


def test_the_plan_digest_binds_the_rows_and_the_gate_ids():
    gate_set = _gate_set(sets())
    scored = _scored(sets())
    one = rgg.plan(gate_set, rgg.grade_seed(KEY, "grade-1"), scored)
    assert gr.plan_digest(one) == gr.plan_digest(
        rgg.plan(gate_set, rgg.grade_seed(KEY, "grade-1"), scored)
    )
    assert gr.plan_digest(one) != gr.plan_digest(
        rgg.plan(gate_set, rgg.grade_seed(KEY, "grade-2"), scored)
    )
