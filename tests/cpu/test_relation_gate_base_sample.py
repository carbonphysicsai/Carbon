"""The keyed per-grade base sample of the multi-row law gates (`relation_gate_grade.BASE_SAMPLE`, `sampled_bases`; owner
hot fix REMOVE-REPEAT-PASSES-HOTFIX-NOW, 7 Dec 2026, Lead: no full extra pass, about 66 designs per grade).

Claims:
1. The sample is keyed by the per-grade custody seed: distinct, ascending, the same on a retry, another on another grade,
   capped at the scored designs; a malformed size or seed refuses (Carbon's).
2. An anchored set with a ``base_sample`` plans on the sampled designs only (fewer rows), its base indices mapped back to
   the full scored list, and ``graded`` is the full count; with none the plan is exactly `gate_runner.plan`'s.
3. The receiver's separate pass and the grade make the same plan (same digest): an honest model passes, a model honest
   on the bank and jumping elsewhere still fails, and decoys are still drawn from every scored design.
4. Only Ribbed Bracket 2.1 registers a sample (66); a non-anchored set with one refuses.

The toy Challenge, laws, tols and decoy rule are SYNTHETIC test values (`test_relation_gate_grade`).
"""

from __future__ import annotations

import dataclasses
import sys
from pathlib import Path

import numpy as np
import pytest

REPOSITORY = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPOSITORY / "tests" / "cpu"))

from test_gate_runner_receiver import _offset_off_bank
from test_pool_exam import sets
from test_pool_plugin import INPUTS, good_serve
from test_relation_gate_grade import _gate_set, _scored

from carbon.scoring import gate_runner as gr
from carbon.scoring import relation_gate_grade as rgg

KEY = bytes(range(32))
EXACT = {"kind": "exact"}  # SYNTHETIC decoy rule


def _answer(serve, rows):
    return np.asarray(
        serve([dict(zip(INPUTS, map(float, row))) for row in rows]), dtype=float
    )


def _anchored(sample=None):
    scored = _scored(sets())
    return dataclasses.replace(
        _gate_set(sets()),
        anchored=True,
        count=len(scored),
        decoy_rule=EXACT,
        base_sample=sample,
    )


def _half():
    return max(1, len(_scored(sets())) // 2)


def test_the_sample_is_keyed_per_grade_and_capped():
    seed, other = rgg.grade_seed(KEY, "grade-1"), rgg.grade_seed(KEY, "grade-2")
    drawn = rgg.sampled_bases(seed, 400, 66)
    assert len(drawn) == 66 and len(set(drawn.tolist())) == 66
    assert drawn.tolist() == sorted(drawn.tolist()) and int(drawn.max()) < 400
    assert np.array_equal(drawn, rgg.sampled_bases(seed, 400, 66))
    assert not np.array_equal(drawn, rgg.sampled_bases(other, 400, 66))
    assert rgg.sampled_bases(seed, 10, 66).tolist() == list(range(10))
    for bad in ((seed, 400, 0), (seed, 400, True), (seed, -1, 5), (b"short", 400, 5)):
        with pytest.raises(rgg.RelationGateRefused):
            rgg.sampled_bases(*bad)


def test_a_sampled_plan_bases_on_the_sample_mapped_to_the_full_list():
    scored = _scored(sets())
    seed = rgg.grade_seed(KEY, "grade-1")
    full = rgg.plan(_anchored(), seed, scored)
    sampled = rgg.plan(_anchored(_half()), seed, scored)
    chosen = set(rgg.sampled_bases(seed, len(scored), _half()).tolist())
    assert sampled.graded == full.graded == len(scored)
    assert len(sampled.rows) < len(full.rows)
    for part in sampled.gates:
        assert part.base_index is not None and set(part.base_index) <= chosen
    # no sample: exactly the runner's plan
    gate_set = _anchored()
    direct = gr.plan(
        gate_set.gates, scored, gate_set.box, seed, len(scored), anchored=True
    )
    assert gr.plan_digest(full) == gr.plan_digest(direct)


def test_the_receiver_and_the_grade_make_the_same_sampled_plan():
    gate_set = _anchored(_half())
    scored = _scored(sets())
    seed = rgg.grade_seed(KEY, "grade-1")
    count = len(rgg.plan(gate_set, seed, scored).rows) + 7
    asked = rgg.ask_separate(gate_set, KEY, "grade-1", scored, count)
    assert asked.plan_digest == gr.plan_digest(rgg.plan(gate_set, seed, scored))
    graded = _answer(good_serve, scored)
    evidence = rgg.evidence_of(asked, _answer(good_serve, asked.rows))
    passed, record = rgg.grade(gate_set, evidence, scored, graded, graded_count=count)
    assert passed is True
    assert {g["verdict"] for g in record["gates"].values()} == {"PASS"}
    # decoys are still drawn from every scored design
    assert int(np.max(asked.decoy_indices)) < len(scored)
    cheat = _offset_off_bank()
    cheated = rgg.evidence_of(asked, _answer(cheat, asked.rows))
    passed, _ = rgg.grade(
        gate_set, cheated, scored, _answer(cheat, scored), graded_count=count
    )
    assert passed is False


def test_only_ribbed_bracket_2_1_samples_and_only_an_anchored_set_may():
    assert rgg.BASE_SAMPLE == {("f08-ribbed-bracket", "2.1"): 66}
    loose = dataclasses.replace(_gate_set(sets()), base_sample=3)
    with pytest.raises(
        rgg.RelationGateRefused, match="relation_gate_base_sample_needs_anchored"
    ):
        rgg.plan(loose, rgg.grade_seed(KEY, "grade-1"), _scored(sets()))
