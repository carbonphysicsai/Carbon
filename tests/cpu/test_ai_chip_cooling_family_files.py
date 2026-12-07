"""ai-chip-cooling 1.0 family files (no registry rows yet; they land with the Wed 2 registration head).

Claims: the pool module builds its exam from the pinned facts (TRAIN, practice and solver evidence pinned by sha256,
50 inputs, 3 outputs); the two one-answer gates hold an honest answer and fail each broken law by name; the public
practice scale is finite and over 0 for every output, margin_to_95_c taking peak_top_c's (model-eval 15930). No U and
no hidden value is in any of these files.
"""

from __future__ import annotations

import json
from pathlib import Path

from carbon.scoring import ai_chip_cooling_pool as pool

ROOT = Path(__file__).resolve().parents[2]
FACTS = json.loads((ROOT / "kits" / "ai_chip_cooling" / "facts.json").read_bytes())


def test_the_exam_is_built_from_the_pinned_facts():
    assert (pool.CHALLENGE, pool.VERSION) == ("ai-chip-cooling", "1.1")
    # 1.0 and the relaunch 1.1: one grader, each version its own facts, the same evaluation ids
    assert set(pool.VERSIONS) == set(pool.POOL_VERSIONS) == {"1.0", "1.1"}
    assert pool.EXAM.version == "1.0" and pool.EXAM_1_1.version == "1.1"
    assert pool.EXAM_1_1.input_names == pool.EXAM.input_names
    assert pool.EXAM_1_1.outputs == pool.EXAM.outputs
    assert pool.POOL_GRADED is True
    assert len(pool.EXAM.input_names) == 50
    outputs = ("end_of_burst_c", "peak_top_c", "margin_to_95_c")
    assert tuple(pool.EXAM.outputs) == outputs
    for name in ("train", "practice", "solver_evidence"):
        assert len(FACTS[name]["sha256"]) == 64


def test_the_gates_hold_an_honest_answer_and_fail_each_broken_law():
    inputs = {"inlet_c": 30.0}
    honest = {"end_of_burst_c": 70.0, "peak_top_c": 80.0, "margin_to_95_c": 15.0}
    assert pool._gates(inputs, honest) == ()
    low_peak = {**honest, "peak_top_c": 60.0}
    assert pool._gates(inputs, low_peak) == ("peak_not_below_end_of_burst",)
    cold = {**honest, "end_of_burst_c": 20.0, "peak_top_c": 25.0}
    assert pool._gates(inputs, cold) == ("die_not_below_coolant",)


def test_the_public_practice_scale_is_finite_and_over_zero():
    scales = FACTS["error_scale"]["scales"]
    assert set(scales) == {"end_of_burst_c", "peak_top_c", "margin_to_95_c"}
    assert all(0 < s["value"] < float("inf") for s in scales.values())
    assert scales["margin_to_95_c"]["value"] == scales["peak_top_c"]["value"]
    assert [scales[o]["unit"] for o in ("end_of_burst_c", "margin_to_95_c")] == [
        "degC",
        "K",
    ]


def test_a_peak_equal_to_the_end_of_burst_passes_within_the_rounding_allowance():
    """D19 G5 (Lead; model-eval VALUES): the peak rule allows 1e-3 of the end of burst's rise above the coolant (a
    truth with peak = end of burst through float32 rounding); die_not_below_coolant stays exact.
    """
    assert pool.ROUNDING_ALLOWANCE == 1e-3
    inputs = {"inlet_c": 30.0}
    end = {"end_of_burst_c": 70.0, "margin_to_95_c": 15.0}
    # rise 40: 0.04 C of slack
    assert pool._gates(inputs, {**end, "peak_top_c": 70.0 - 0.03}) == ()
    assert pool._gates(inputs, {**end, "peak_top_c": 70.0 - 0.05}) == (
        "peak_not_below_end_of_burst",
    )
    # the coolant rule keeps no slack
    cold = {"end_of_burst_c": 30.0 - 1e-9, "peak_top_c": 31.0, "margin_to_95_c": 1.0}
    assert pool._gates(inputs, cold) == ("die_not_below_coolant",)
