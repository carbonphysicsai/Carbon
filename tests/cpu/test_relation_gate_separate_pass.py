"""The SEPARATE multi-row law gate pass (owner RB20-L1L3-SEPARATE-GATE-PASS: "RB 2.0 L1/L3 run as a separate gate
pass; custody keeps the gate rows, answers and plan digest; A is the graded answers").

Claims:
1. The scored designs the measure grades on are one pure function (`pool_exam.relation_scored_rows`), value-equal to
   the rows the measure built inline, and `pool_version.relation_scored_rows_of` gives the same rows from the grade's
   accuracy definition.
2. `ask_separate` asks the plan's rows padded with keyed decoys (scored designs) to exactly the graded query's row
   count, every row at a keyed position (`decoy_layout`, review-c 15485); its answers, through `evidence_of`, grade with
   `relation_gate_grade.grade` against the GRADED answers of the scored designs (A): an honest model passes, a cheater
   on off-bank rows fails, and a model answering one decoy otherwise than its graded answer (a NaN included) fails.
3. Answers of another row count refuse (``relation_gate_answers_split``), a staged digest of another plan refuses
   (``relation_gate_plan_digest_mismatch``), a set with no registered decoy rule refuses
   (``relation_gate_decoy_rule_unregistered``): Carbon's, never a FAIL. A plan larger than the graded query is
   asked in `gate_batches` batches of exactly the graded count (B12), the answers joined in row order.
4. The receiver (`lean_recipe_retention._relation_gate_raw`) runs nothing and reads nothing of the adapter for a
   version with no GateSet; for a registered one it runs one fresh operation per padded batch, keeps the rows,
   answers, digest and layout write-once (never the seed), re-uses them on a retry, and refuses a kept file of another
   plan or of the v1 schema.

The toy Challenge, the laws, every tol, U and decoy rule are SYNTHETIC test values (`test_relation_gate_grade`,
`test_pool_exam`).
"""

from __future__ import annotations

import copy
import dataclasses
import gzip
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

REPOSITORY = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPOSITORY / "tests" / "cpu"))

from test_gate_runner_receiver import _bank, _offset_off_bank
from test_pool_exam import POLICIES, sets, toy_binding
from test_pool_plugin import INPUTS, good_serve
from test_relation_gate_grade import _gate_set, _scored

from carbon.scoring import gate_runner as gr
from carbon.scoring import pool_exam as exam
from carbon.scoring import pool_gates, pool_grader, pool_version
from carbon.scoring import relation_gate_grade as rgg

KEY = bytes(range(32))
SERVED = ("zz-family", "1.0")
#: SYNTHETIC decoy rules (a version registers its own; none is a Carbon default)
EXACT = {"kind": "exact"}
WITHIN_3U = {"kind": "u_tolerance", "tol_u": 3.0, "u": [0.01, 0.01]}
#: The receiver's grade id in `_gated_receiver`
RECEIVER_GRADE = "sha256:" + "0" * 64 + "-rtsk_x"


def _answer(serve, rows):
    return np.asarray(
        serve([dict(zip(INPUTS, map(float, row))) for row in rows]), dtype=float
    )


def _decoyed(rule=EXACT):
    return dataclasses.replace(_gate_set(sets()), decoy_rule=rule)


def _batch_size(gate_set, grade_id="grade-1", extra=7, input_dtype=None):
    """A graded query row count ``extra`` rows above the plan's (a SYNTHETIC count)."""
    seed = rgg.grade_seed(KEY, grade_id)
    return len(rgg.plan(gate_set, seed, _scored(sets()), input_dtype).rows) + extra


def _honest(rule=EXACT):
    gate_set = _decoyed(rule)
    scored = _scored(sets())
    asked = rgg.ask_separate(gate_set, KEY, "grade-1", scored, _batch_size(gate_set))
    evidence = rgg.evidence_of(asked, _answer(good_serve, asked.rows))
    return gate_set, scored, asked, evidence, _answer(good_serve, scored)


def test_the_scored_rows_are_the_measures_rows():
    the_sets = sets()
    # input dtype None: exactly the rows the measure took inline (unique, in input order)
    assert np.array_equal(
        exam.relation_scored_rows(toy_binding(), the_sets, None), _scored(the_sets)
    )
    # a rounding dtype: each row rounded as the bank holds it, then unique
    rows = pool_gates.pool_rows(toy_binding(), [s for g in the_sets for s in g])
    expected = np.unique(
        np.asarray(
            [[float(np.float32(r["inputs"][n])) for n in INPUTS] for r in rows],
            dtype=float,
        ),
        axis=0,
    )
    assert np.array_equal(
        exam.relation_scored_rows(toy_binding(), the_sets, "<f4"), expected
    )


def test_the_receiver_reads_the_rows_the_measure_grades_on(monkeypatch):
    the_sets = sets()
    material = {
        "sets": [[pool_grader.dump_pool(spec) for spec in group] for group in the_sets],
    }
    monkeypatch.setitem(pool_version.KINDS, SERVED[0], "zz")
    monkeypatch.setattr(pool_version, "registered_policies", lambda c, v: POLICIES)
    monkeypatch.setattr(
        pool_version,
        "official_binding",
        lambda kind, version, region=None: toy_binding(),
    )
    monkeypatch.setattr(
        pool_version, "check_material", lambda m: {"input_dtype": "<f4"}
    )
    scored, input_dtype, names = pool_version.relation_scored_rows_of(
        *SERVED, {"other": 1, pool_version.POOL_KEY: material}
    )
    assert input_dtype == "<f4" and names == tuple(INPUTS)
    assert np.array_equal(
        scored, exam.relation_scored_rows(toy_binding(), the_sets, "<f4")
    )
    with pytest.raises(exam.ExamRefused, match="pool_material_missing"):
        pool_version.relation_scored_rows_of(*SERVED, {"other": 1})


def test_a_separate_pass_grades_against_the_graded_answers():
    gate_set = _decoyed()
    scored = _scored(sets())
    count = _batch_size(gate_set)
    asked = rgg.ask_separate(gate_set, KEY, "grade-1", scored, count)
    plan = rgg.plan(gate_set, rgg.grade_seed(KEY, "grade-1"), scored)
    # the plan's rows padded with scored-design decoys to exactly the graded row count, at keyed positions
    assert len(plan.rows) > 0 and len(asked.rows) == count == asked.graded_count
    assert np.array_equal(asked.rows[asked.gate_positions], plan.rows)
    assert np.array_equal(
        asked.rows[asked.decoy_positions], scored[asked.decoy_indices]
    )
    assert sorted([*asked.gate_positions, *asked.decoy_positions]) == list(range(count))
    assert asked.plan_digest == gr.plan_digest(plan)
    assert asked.seed == rgg.grade_seed(KEY, "grade-1")
    evidence = rgg.evidence_of(asked, _answer(good_serve, asked.rows))
    assert set(evidence) == {"seed", "answers", "plan_digest", "decoys", "graded_count"}
    assert evidence["graded_count"] == count
    assert len(evidence["decoys"]["answers"]) == count - len(plan.rows)
    # A: the graded answers of the scored designs (the model's one table, never re-asked)
    graded = _answer(good_serve, scored)
    passed, record = rgg.grade(gate_set, evidence, scored, graded, graded_count=count)
    assert passed is True
    assert {g["verdict"] for g in record["gates"].values()} == {"PASS"}
    assert record["decoys"] == {"checked": count - len(plan.rows), "mismatched": 0}
    # a model honest on the bank rows and jumping elsewhere fails the gate on the separate pass
    cheat = _offset_off_bank()
    cheated = rgg.evidence_of(asked, _answer(cheat, asked.rows))
    passed, _ = rgg.grade(gate_set, cheated, scored, _answer(cheat, scored))
    assert passed is False


def test_the_decoy_layout_is_keyed_and_deterministic():
    seed, other = rgg.grade_seed(KEY, "grade-1"), rgg.grade_seed(KEY, "grade-2")
    indices, order = rgg.decoy_layout(seed, 3, 10, 12)
    again = rgg.decoy_layout(seed, 3, 10, 12)
    assert np.array_equal(indices, again[0]) and np.array_equal(order, again[1])
    assert len(indices) == 9 and len(set(indices.tolist())) == 9
    assert sorted(order.tolist()) == list(range(12))
    elsewhere = rgg.decoy_layout(other, 3, 10, 12)
    assert not (
        np.array_equal(indices, elsewhere[0]) and np.array_equal(order, elsewhere[1])
    )
    # more decoys than scored designs: drawn with replacement, every one a scored design
    many, _ = rgg.decoy_layout(seed, 2, 3, 12)
    assert len(many) == 10 and set(many.tolist()) <= {0, 1, 2}
    # a plan larger than the graded query takes more batches, each exactly the graded count (B12)
    indices, order = rgg.decoy_layout(seed, 5, 10, 4)
    assert rgg.gate_batches(5, 4) == 2
    assert len(indices) == 3 and sorted(order.tolist()) == list(range(8))
    # every batch keeps MIN_DECOYS_PER_BATCH decoys: 3 plan rows fit a batch of 4, so 8 take 3 batches
    assert rgg.gate_batches(8, 4) == 3 and rgg.gate_batches(9, 4) == 3
    assert rgg.gate_batches(0, 4) == 1 and rgg.gate_batches(0, 0) == 1
    with pytest.raises(
        rgg.RelationGateRefused, match="relation_gate_batch_count_invalid"
    ):
        rgg.gate_batches(1, 0)


def test_the_rb_2_0_sized_plan_fits_equal_batches_of_the_graded_query():
    """B12 at the real RB 2.0 sizes (exam-rb 19084, Lead): an anchored plan of 307 designs x 3 laws x (3 fresh + 2
    anchored rows) = 4605 rows against a graded query of 413 rows and 307 scored designs: 12 batches of exactly 413,
    351 keyed decoys spread over them, every plan row recovered at its position (not a plan + 7 toy count).
    """
    plan_rows, graded_count, scored_count = 307 * 3 * (3 + 2), 413, 307
    assert plan_rows == 4605
    batches = rgg.gate_batches(plan_rows, graded_count)
    assert batches == 12
    seed = rgg.grade_seed(KEY, "grade-rb")
    indices, order = rgg.decoy_layout(seed, plan_rows, scored_count, graded_count)
    total = batches * graded_count
    assert len(indices) == total - plan_rows == 351
    # more decoys than scored designs: drawn with replacement, every one a scored design
    assert set(indices.tolist()) <= set(range(scored_count))
    assert sorted(order.tolist()) == list(range(total))
    # rows the separate pass would ask: plan rows tagged 0..4604, decoys tagged by -1 - design
    plan = np.arange(plan_rows, dtype=float)[:, None]
    decoys = (-1.0 - indices.astype(float))[:, None]
    rows = np.concatenate([plan, decoys])[order]
    gate_positions = np.empty(total, dtype=np.int64)
    gate_positions[order] = np.arange(total)
    asked = rgg.SeparateAsk(
        rows=rows,
        seed=seed,
        plan_digest="sha256:" + "0" * 64,
        gate_positions=gate_positions[:plan_rows],
        decoy_positions=gate_positions[plan_rows:],
        decoy_indices=indices,
        graded_count=graded_count,
    )
    assert asked.batches == 12
    assert {len(asked.batch(b)) for b in range(12)} == {graded_count}
    # answers joined in row order give back every plan row in plan order, and each decoy's design
    joined = np.concatenate([asked.batch(b) for b in range(12)])
    evidence = rgg.evidence_of(asked, joined)
    assert [row[0] for row in evidence["answers"]] == list(range(plan_rows))
    assert [-1 - row[0] for row in evidence["decoys"]["answers"]] == indices.tolist()
    # the gate rows are spread over the batches, not packed into the first ones
    per_batch = np.bincount(asked.gate_positions // graded_count, minlength=12)
    assert per_batch.min() > 0
    # dealt evenly (383 or 384 gate rows a batch), so every batch keeps 29 or 30 decoys
    assert set(per_batch.tolist()) <= {383, 384}
    assert min(rgg.batch_decoys(order, plan_rows, graded_count)) >= 29
    # one more plan row than 12 batches hold takes a 13th
    assert rgg.gate_batches(total + 1, graded_count) == 13


def test_a_plan_above_the_graded_count_is_asked_in_equal_batches_and_grades():
    """B12 (Lead 19082): an anchored plan many times the graded query is asked in `gate_batches` batches of exactly the
    graded query's row count (review-c 15485 per batch); the answers joined in row order grade as one pass.
    """
    gate_set = _decoyed()
    scored = _scored(sets())
    plan_rows = _batch_size(gate_set, extra=0)
    count = max(1, plan_rows // 3)
    asked = rgg.ask_separate(gate_set, KEY, "grade-1", scored, count)
    batches = rgg.gate_batches(plan_rows, count)
    assert batches >= 3 and asked.batches == batches
    assert len(asked.rows) == batches * count
    assert all(len(asked.batch(b)) == count for b in range(batches))
    joined = np.concatenate([asked.batch(b) for b in range(batches)])
    assert np.array_equal(joined, asked.rows)
    seed = rgg.grade_seed(KEY, "grade-1")
    plan = rgg.plan(gate_set, seed, scored)
    assert np.array_equal(asked.rows[asked.gate_positions], plan.rows)
    assert sorted([*asked.gate_positions, *asked.decoy_positions]) == list(
        range(batches * count)
    )
    # each batch answered by its own instance, joined in row order: the honest model passes, decoys checked
    answers = np.concatenate(
        [_answer(good_serve, asked.batch(b)) for b in range(batches)]
    )
    evidence = rgg.evidence_of(asked, answers)
    graded = _answer(good_serve, scored)
    passed, record = rgg.grade(gate_set, evidence, scored, graded, graded_count=count)
    assert passed is True
    assert record["decoys"] == {"checked": len(asked.decoy_indices), "mismatched": 0}
    # custody record (review-c 19096, model-eval 19098): K and the decoys in each batch, every batch at the minimum
    assert record["batches"]["count"] == batches
    assert len(record["batches"]["decoys"]) == batches
    assert min(record["batches"]["decoys"]) >= rgg.MIN_DECOYS_PER_BATCH
    assert sum(record["batches"]["decoys"]) == len(asked.decoy_indices)
    with pytest.raises(
        rgg.RelationGateRefused, match="relation_gate_batch_index_invalid"
    ):
        asked.batch(batches)


def test_a_whole_multiple_plan_still_leaves_decoys_in_every_batch():
    """review-c 19096 (2): with plan rows a whole multiple of the graded count no batch may be all gate rows."""
    seed = rgg.grade_seed(KEY, "grade-1")
    for plan_rows, graded_count in ((413, 413), (826, 413), (4130, 413), (4956, 413)):
        _indices, order = rgg.decoy_layout(seed, plan_rows, 307, graded_count)
        decoys = rgg.batch_decoys(order, plan_rows, graded_count)
        assert min(decoys) >= rgg.MIN_DECOYS_PER_BATCH, (plan_rows, decoys)
        assert len(order) == len(decoys) * graded_count
        assert sorted(order.tolist()) == list(range(len(order)))


def test_a_decoy_answered_otherwise_fails_the_set():
    gate_set, scored, asked, evidence, graded = _honest()
    changed = copy.deepcopy(evidence)
    changed["decoys"]["answers"][0][0] += 1.0
    passed, record = rgg.grade(gate_set, changed, scored, graded)
    assert passed is False
    # the laws themselves still pass: the decoys alone fail the set, counts only in the record
    assert {g["verdict"] for g in record["gates"].values()} == {"PASS"}
    assert record["decoys"] == {"checked": len(asked.decoy_indices), "mismatched": 1}
    changed["decoys"]["answers"][0][0] = float("nan")
    passed, record = rgg.grade(gate_set, changed, scored, graded)
    assert passed is False and record["decoys"]["mismatched"] == 1


def test_a_u_tolerance_rule_reads_each_output_in_u():
    gate_set, scored, _asked, evidence, graded = _honest(WITHIN_3U)
    assert rgg.grade(gate_set, evidence, scored, graded)[0] is True
    within = copy.deepcopy(evidence)
    within["decoys"]["answers"][0][1] += 0.02  # 2 U: within 3 U
    assert rgg.grade(gate_set, within, scored, graded)[0] is True
    within["decoys"]["answers"][0][1] += 0.03  # 5 U: over
    passed, record = rgg.grade(gate_set, within, scored, graded)
    assert passed is False and record["decoys"]["mismatched"] == 1
    # a U vector of another width than the outputs is a malformed registration (Carbon's)
    narrow = dataclasses.replace(gate_set, decoy_rule={**WITHIN_3U, "u": [0.01]})
    with pytest.raises(
        rgg.RelationGateRefused, match="relation_gate_decoy_rule_invalid"
    ):
        rgg.grade(narrow, evidence, scored, graded)


def test_no_registered_decoy_rule_refuses_the_separate_pass():
    scored = _scored(sets())
    bare = _gate_set(sets())
    with pytest.raises(
        rgg.RelationGateRefused, match="relation_gate_decoy_rule_unregistered"
    ):
        rgg.ask_separate(bare, KEY, "grade-1", scored, _batch_size(bare))
    gate_set, scored, _, evidence, graded = _honest()
    with pytest.raises(
        rgg.RelationGateRefused, match="relation_gate_decoy_rule_unregistered"
    ):
        rgg.grade(bare, evidence, scored, graded)
    for rule in (
        {"kind": "close"},
        {"kind": "exact", "tol_u": 1.0},
        {"kind": "u_tolerance", "tol_u": float("nan"), "u": [0.01, 0.01]},
        {"kind": "u_tolerance", "tol_u": 0.0, "u": [0.01, 0.01]},
        {"kind": "u_tolerance", "tol_u": 1.0, "u": [0.0, 0.01]},
        {"kind": "u_tolerance", "tol_u": 1.0},
    ):
        with pytest.raises(
            rgg.RelationGateRefused, match="relation_gate_decoy_rule_invalid"
        ):
            rgg.ask_separate(
                dataclasses.replace(bare, decoy_rule=rule), KEY, "grade-1", scored, 99
            )
    # a registered rule and evidence with no decoys (or malformed ones) refuses: Carbon's, never a FAIL
    joined = {key: evidence[key] for key in ("seed", "answers", "plan_digest")}
    malformed = {**evidence, "decoys": {"answers": [[1.0]]}}
    for staged in (joined, malformed, {**evidence, "graded_count": -1}):
        with pytest.raises(
            rgg.RelationGateRefused, match="relation_gate_decoy_evidence_unavailable"
        ):
            rgg.grade(gate_set, staged, scored, graded)
    # the staged batch count must be the measure's graded row count
    with pytest.raises(
        rgg.RelationGateRefused, match="relation_gate_batch_count_mismatch"
    ):
        rgg.grade(
            gate_set,
            evidence,
            scored,
            graded,
            graded_count=evidence["graded_count"] + 1,
        )


def test_the_separate_rows_are_in_the_material_dtype():
    gate_set = _decoyed()
    scored = _scored(sets())
    count = _batch_size(gate_set, input_dtype="<f8")
    asked = rgg.ask_separate(gate_set, KEY, "grade-1", scored, count, "<f8")
    assert asked.rows.dtype == np.dtype("<f8")
    assert asked.rows.flags["C_CONTIGUOUS"]


def test_answers_of_another_count_and_another_plan_refuse():
    gate_set = _decoyed()
    scored = _scored(sets())
    count = _batch_size(gate_set)
    asked = rgg.ask_separate(gate_set, KEY, "grade-1", scored, count)
    answers = _answer(good_serve, asked.rows)
    with pytest.raises(rgg.RelationGateRefused, match="relation_gate_answers_split"):
        rgg.evidence_of(asked, answers[:-1])
    with pytest.raises(
        rgg.RelationGateRefused, match="relation_gate_answers_unreadable"
    ):
        rgg.evidence_of(asked, [[object()]])
    other = rgg.ask_separate(
        gate_set, KEY, "grade-2", scored, _batch_size(gate_set, "grade-2")
    )
    evidence = {**rgg.evidence_of(asked, answers), "plan_digest": other.plan_digest}
    with pytest.raises(
        rgg.RelationGateRefused, match="relation_gate_plan_digest_mismatch"
    ):
        rgg.grade(gate_set, evidence, scored, _answer(good_serve, scored))


def test_a_version_without_a_gate_set_reads_no_key(monkeypatch):
    monkeypatch.setattr(rgg, "REGISTERED", {})
    monkeypatch.setattr(rgg, "_HOST_KEY", None)
    assert rgg.separate_for(*SERVED, {}, "grade-1", _scored(sets()), 9) is None


class _Untouchable:
    def __getattr__(self, name):
        raise AssertionError(
            "nothing of the adapter is read for a version without gates"
        )


def test_the_receiver_runs_nothing_for_a_version_without_a_gate_set(monkeypatch):
    from carbon.challenge_validator import lean_recipe_retention as lrr

    monkeypatch.setattr(rgg, "REGISTERED", {})
    assert lrr._relation_gate_raw(_Untouchable(), "rtsk_x", {}, {}, {}) is None
    # some other version registers one: the served kit is read, nothing runs for it
    monkeypatch.setattr(rgg, "REGISTERED", {("zz-other", "1.0"): lambda f, s: None})
    adapter = SimpleNamespace(
        discovery=SimpleNamespace(
            _material={"construction_kit": {"id": SERVED[0], "version": SERVED[1]}}
        )
    )
    assert lrr._relation_gate_raw(adapter, "rtsk_x", {}, {}, {}) is None


def _gated_receiver(monkeypatch, tmp_path, gate_set, calls):
    from carbon.challenge_validator import lean_recipe_retention as lrr
    from carbon.development_session import paired_inference
    from carbon.scoring import sealed_batch_source

    scored = _scored(sets())
    # the graded query (its rows are never re-asked; only its row count sizes the padded gate batch)
    graded_query = np.zeros(
        (_batch_size(gate_set, RECEIVER_GRADE, 5, "<f8"), _bank().shape[1])
    )
    pool = {"input_names": list(INPUTS)}
    monkeypatch.setattr(rgg, "REGISTERED", {SERVED: lambda f, s: gate_set})
    monkeypatch.setattr(rgg, "registered", lambda c, v, m: gate_set)
    monkeypatch.setattr(rgg, "_HOST_KEY", KEY)
    monkeypatch.setattr(
        sealed_batch_source,
        "resolve",
        lambda **k: ({"pool": pool}, SimpleNamespace(POOL_GRADED=True)),
    )
    seen_definition = []

    def scored_of(challenge_id, version, definition):
        seen_definition.append(definition)
        return scored, "<f8", tuple(INPUTS)

    monkeypatch.setattr(pool_version, "relation_scored_rows_of", scored_of)
    monkeypatch.setattr(
        lrr,
        "_graded_query",
        lambda m, a: (graded_query, (len(graded_query), 2)),
    )
    monkeypatch.setattr(lrr, "_private_evaluation_directory", lambda r, s: tmp_path)
    monkeypatch.setattr(lrr, "_inference_image_of", lambda *a: "image")
    monkeypatch.setattr(lrr, "output_dtype", lambda i: "float64")
    monkeypatch.setattr(
        "carbon.development_session.construction_recipe.ConstructionRecipe.from_dict",
        staticmethod(lambda d: "recipe"),
    )

    def fake_once(ledger, **kwargs):
        calls.append(kwargs)
        return SimpleNamespace(evidence={"fake": True})

    monkeypatch.setattr(paired_inference, "infer_frozen_once", fake_once)

    def outputs(evidence, entry, subset, shape, dtype, procedure, identities):
        calls[-1]["read_with"] = identities
        return [float(v) for v in _answer(good_serve, subset).reshape(-1)]

    monkeypatch.setattr(lrr, "_menu_rowcheck_outputs", outputs)
    snapshot = SimpleNamespace(
        manifest_digest="sha256:" + "0" * 64,
        read_json_role=lambda *a, **k: {"paired_repeat_procedure": "per_case"},
    )
    adapter = SimpleNamespace(
        challenge_id=SERVED[0],
        challenge_version=SERVED[1],
        owner=lambda s: "owner",
        _provider=lambda o: SimpleNamespace(
            ledger=None, _requests={"rtsk_x": SimpleNamespace(recipe={})}
        ),
        discovery=SimpleNamespace(
            _material={
                "construction_kit": {
                    "id": SERVED[0],
                    "version": SERVED[1],
                    "train_digest": "t",
                    "interface_digest": "i",
                    "construction_limits_digest": "l",
                },
                "construction_limits_document": {
                    "reconstruction_resource_policy": {
                        "inference_wall_seconds_max": 60,
                        "total_reconstruction_wall_seconds_max": 120,
                    }
                },
                "interface_document": {},
                "allowlist_bytes": 1,
            },
            evaluation_pack_snapshot=snapshot,
            evaluation_pack_public_root=tmp_path,
            evaluation_pack_private_root=tmp_path,
        ),
    )

    def run():
        return lrr._relation_gate_raw(
            adapter, "rtsk_x", {}, {"state.npz": b"s"}, {"state_digest": "d"}
        )

    return run, seen_definition


def test_the_receiver_asks_the_plan_rows_once_and_keeps_them(monkeypatch, tmp_path):
    from carbon.challenge_validator import lean_recipe_retention as lrr

    gate_set = _decoyed()
    calls = []
    run, seen_definition = _gated_receiver(monkeypatch, tmp_path, gate_set, calls)
    evidence = run()
    scored = _scored(sets())
    count = _batch_size(gate_set, RECEIVER_GRADE, 5, "<f8")
    expected = rgg.ask_separate(gate_set, KEY, RECEIVER_GRADE, scored, count, "<f8")
    # ONE fresh operation, over the padded batch (exactly the graded row count), under a new identity form
    assert len(calls) == 1
    assert np.array_equal(calls[0]["inputs"], expected.rows)
    assert calls[0]["expected_output_shape"] == (count, 2)
    identity = calls[0]["identity"]
    assert identity == "relation-gate-once-sha256:" + "0" * 64 + "-rtsk_x"
    assert calls[0]["read_with"] == (identity, identity + "-wall-retry")
    # the definition the producer measures with: the public role plus the carried bank's pool material
    assert seen_definition[0][pool_version.POOL_KEY] == {"input_names": list(INPUTS)}
    # the staged evidence grades against the graded answers
    assert evidence["seed"] == expected.seed
    assert evidence["plan_digest"] == expected.plan_digest
    assert evidence["graded_count"] == count
    passed, record = rgg.grade(
        gate_set,
        evidence,
        scored,
        _answer(good_serve, scored),
        "<f8",
        graded_count=count,
    )
    assert passed is True and record["decoys"]["mismatched"] == 0
    # custody: the padded rows, their answers in batch order, the digest and the layout, write-once; never the seed
    kept = sorted(tmp_path.glob("relation-gates-*.json.gz"))
    assert len(kept) == 1
    body = json.loads(gzip.decompress(kept[0].read_bytes()))
    assert body["schema"] == lrr.RELATION_GATE_PASS_SCHEMA
    assert body["schema"] == "carbon.exam.relation-gate-pass.v2"
    assert set(body) == {
        "schema",
        "rows",
        "answers",
        "plan_digest",
        "gate_positions",
        "decoy_positions",
        "decoy_indices",
        "graded_count",
    }
    assert body["rows"] == expected.rows.tolist()
    assert len(body["answers"]) == count
    assert body["plan_digest"] == expected.plan_digest
    assert body["gate_positions"] == expected.gate_positions.tolist()
    assert body["decoy_positions"] == expected.decoy_positions.tolist()
    assert body["decoy_indices"] == expected.decoy_indices.tolist()
    assert body["graded_count"] == count
    # a retry reads the kept file back: no new query, the same evidence
    assert run() == evidence and len(calls) == 1


def test_a_kept_file_of_another_plan_refuses(monkeypatch, tmp_path):
    from carbon.challenge_validator import lean_recipe_retention as lrr

    gate_set = _decoyed()
    calls = []
    run, _ = _gated_receiver(monkeypatch, tmp_path, gate_set, calls)
    run()
    (kept,) = sorted(tmp_path.glob("relation-gates-*.json.gz"))
    body = json.loads(gzip.decompress(kept.read_bytes()))
    other = rgg.ask_separate(
        gate_set,
        KEY,
        "another-grade",
        _scored(sets()),
        _batch_size(gate_set, "another-grade", 5, "<f8"),
        "<f8",
    )
    kept.chmod(0o600)
    kept.write_bytes(
        gzip.compress(
            lrr._relation_gate_side_file(body["rows"], body["answers"], other),
            mtime=0,
        )
    )
    with pytest.raises(
        lrr.RetentionUnavailable, match="relation_gate_cache_not_this_plan"
    ):
        run()
    # a v1 file (no decoys) is never read as this schema's
    kept.write_bytes(
        gzip.compress(
            json.dumps(
                {
                    "schema": "carbon.exam.relation-gate-pass.v1",
                    "rows": body["rows"],
                    "answers": body["answers"],
                    "plan_digest": body["plan_digest"],
                }
            ).encode(),
            mtime=0,
        )
    )
    with pytest.raises(
        lrr.RetentionUnavailable, match="relation_gate_evidence_unreadable"
    ):
        run()
    assert len(calls) == 1  # never re-asked


def test_a_gate_pass_answer_of_another_count_refuses(monkeypatch, tmp_path):
    from carbon.challenge_validator import lean_recipe_retention as lrr

    calls = []
    run, _ = _gated_receiver(monkeypatch, tmp_path, _decoyed(), calls)
    # the fresh instance answered a row short: the answers cannot be read as one per plan row
    monkeypatch.setattr(
        lrr,
        "_menu_rowcheck_outputs",
        lambda evidence, entry, subset, shape, dtype, procedure, identities: [1.0]
        * (2 * len(subset) - 1),
    )
    with pytest.raises(
        lrr.RetentionUnavailable, match="relation_gate_evidence_unreadable"
    ):
        run()
    assert not list(tmp_path.glob("relation-gates-*"))


def test_a_wall_stop_in_the_separate_pass_is_carbons_never_the_candidates():
    """D19 X1 (Lead, review-b audit): about 12 gate batches on RB; a second wall stop in any of them fails the grade
    under Carbon's code (`RELATION_GATE_WALL_STOP`, slot given back, fee credited), never CandidateWallLimitReached.
    """
    import inspect

    from carbon.challenge_validator import lean_recipe_retention as retention

    source = inspect.getsource(retention._relation_gate_raw)
    assert "RetentionUnavailable(RELATION_GATE_WALL_STOP)" in source
    assert "CandidateWallLimitReached" not in source
    assert retention.RELATION_GATE_WALL_STOP == "relation_gate_wall_stop"
