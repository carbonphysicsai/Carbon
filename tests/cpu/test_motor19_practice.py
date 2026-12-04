"""Motor 1.9's public practice measurement (`carbon.motor.practice19`, model-eval ruling 27 Nov, answer to registry-a
11610). Claims: each scored output is its error over its own TRAIN pstdev; magnet_min_b_t is not scored; iron loss is
report only; limit_crossing_j is scored only when TRAIN varies it; a scale of 0 refuses; any other row width refuses;
the summary has the 1.x practice summary's keys; the real practice bank scores itself at 0. Synthetic rows otherwise.
"""

from __future__ import annotations

import math

import pytest

from carbon.motor import practice19 as p
from carbon.motor import row18, row19
from carbon.motor.domain import ANGLE_STEPS


def _row(k, *, limit_j=0.0):
    torque = [
        5.0 + k + 0.1 * (k + 1) * math.sin(2 * math.pi * i / 60) for i in range(60)
    ]
    links = [
        [0.01 * (1 + k / 10) * math.cos(2 * math.pi * i / 60 - s) for i in range(60)]
        for s in (0.0, 2 * math.pi / 3, 4 * math.pi / 3)
    ]
    scalars = [0.5 + k / 100, 0.4 + k / 50, 10.0 + k, 80.0 + 2 * k, 70.0 + k, limit_j]
    return [*torque, *links[0], *links[1], *links[2], *scalars]


TRAIN = [_row(k) for k in range(5)]


def test_the_scales_are_the_train_spread_of_each_scored_output():
    scales = p.scales(TRAIN)
    # limit_crossing_j is constant in TRAIN: not scored
    assert set(scales) == {*p.SCORED, *p.REPORT_ONLY}
    assert "magnet_min_b_t" not in scales
    means = [sum(r[:ANGLE_STEPS]) / ANGLE_STEPS for r in TRAIN]
    mu = sum(means) / len(means)
    spread = math.sqrt(sum((m - mu) ** 2 for m in means) / len(means))
    assert scales["mean_torque_nm"] == pytest.approx(spread)


def test_limit_crossing_j_is_scored_only_when_train_varies_it():
    varied = [_row(k, limit_j=float(k)) for k in range(5)]
    assert p.LIMIT_J in p.scales(varied)
    assert p.LIMIT_J not in p.scales(TRAIN)


def test_a_zero_scale_or_a_tiny_train_refuses():
    flat = [_row(0)] * 3
    with pytest.raises(p.PracticeRefused, match="scale_zero"):
        p.scales(flat)
    with pytest.raises(p.PracticeRefused, match="too_small"):
        p.scales(TRAIN[:1])


@pytest.mark.parametrize(
    "row", [TRAIN[0][: row18.WIDTH], TRAIN[0][:241], [*TRAIN[0], 0.0]]
)
def test_any_other_row_width_refuses(row):
    with pytest.raises(p.PracticeRefused, match="not_1p9"):
        p.scalars(row)


def test_the_summary_scores_each_output_over_its_scale_with_iron_loss_beside():
    shifted = [list(r) for r in TRAIN]
    for r in shifted:
        r[row19.WIDTH - 3] += 3.0  # winding temperature (column 243)
        r[row19.WIDTH - 4] += 100.0  # iron loss (column 242): report only
        r[row19.WIDTH - 6] += 50.0  # magnet_min_b_t (column 240): not scored
    got = p.summary(shifted, TRAIN, TRAIN)
    s = p.scales(TRAIN)
    winding = 3.0 / s["winding_temp_c"]
    assert got["components"]["winding_temp_c"] == pytest.approx(winding)
    assert got["components"]["mean_torque_nm"] == pytest.approx(0.0)
    assert "iron_loss_w_per_m" not in got["components"]
    assert got["report_only"]["iron_loss_w_per_m"]["worst"] == pytest.approx(
        100.0 / s["iron_loss_w_per_m"]
    )
    assert got["worst"] == pytest.approx(3.0 / s["winding_temp_c"])
    assert got["score"] == pytest.approx(
        3.0 / s["winding_temp_c"] / len(got["scored_outputs"])
    )
    assert {"n_cases", "n_scored", "eligible", "score", "components"} <= set(got)
    # no gate runs in practice: never an eligible or a no-failure reading (miner-x 11657)
    assert got["eligible"] is None and got["n_gate_failed"] is None
    assert got["gate_failures"] is None and got["gates"] == p.GATES_NOT_EVALUATED
    with pytest.raises(p.PracticeRefused, match="rows_differ"):
        p.summary(shifted[:2], TRAIN, TRAIN)


def test_the_real_practice_bank_scores_itself_at_zero():
    from carbon.scoring import motor19_dev_grid

    refs = [list(r) for r in motor19_dev_grid.bank()["references"]]
    got = p.summary(refs, refs, refs)
    assert got["n_cases"] == 194 and got["score"] == 0.0 and got["worst"] == 0.0


def test_the_1_9_research_objective_states_its_own_interface_and_practice():
    """miner-x 11657: 1.9 never shows 1.x's eight inputs and torque-only score."""
    from carbon.motor import research
    from carbon.motor.contracts import key_for, keyed

    with keyed(key_for("1.9")):
        got = research.objective()
    assert len(got["inputs"]) == 20 and "poles" in got["inputs"]
    assert max(o["slice"][1] for o in got["outputs"].values()) == row19.WIDTH
    assert got["gates"] == [] and got["gates_in_practice"] == p.GATES_NOT_EVALUATED
    assert "magnet_min_b_t" not in got["score"]["components"]
    assert "eight" not in got["task"]
    with keyed(key_for("1.8")):
        assert "eight scalar inputs" in research.objective()["task"]
