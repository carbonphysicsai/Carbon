"""A reference row with no measured reference at all (an all-pool bank: every ``reference_present`` False) in the
descriptive benchmark reducer (C4 run 11, door-code 9965).

Claims:
1. Such a row's elapsed time is exactly 0, and the reduction goes through: the role's descriptive mean error, solver
   seconds, solver latency and paired speedup are UNMEASURED (None), never 0 and never a pass; the model's own times
   are measured as before, and the role is not ranked on an error it does not have.
2. Any other elapsed value on such a row refuses ``measurement_out_of_range`` (no number is invented).
3. A role with one such case and measured ones is unmeasured as a whole; another role keeps its numbers.
4. A row with references keeps today's rule exactly: a positive measured time and every number.

Every value is a SYNTHETIC fixture.
"""

from __future__ import annotations

import pytest

from carbon.scoring import benchmark_evidence as core
from tests.cpu.test_score_lab_solver_benchmark import fixture


def _unmeasured(row, elapsed=0.0):
    return {
        **row,
        "outputs": [None, None],
        "reference_present": [False],
        "elapsed_s": elapsed,
    }


def _roles(registration, references, model):
    result = core.compare(registration, references, [model("m", [1.0, 3.0], 2.0)])
    return result["models"][0]


def test_an_all_pool_reference_reduces_with_every_reference_output_unmeasured():
    registration, references, model = fixture()
    references = [_unmeasured(row) for row in references]
    row = _roles(registration, references, model)
    for role in ("P", "Q"):
        measured = row["by_role"][role]
        assert measured["counts"]["resolved"] == measured["attempted"]
        for name in (
            "mean_absolute_error",
            "solver_seconds",
            "solver_query_latency",
            "paired_speedup",
        ):
            assert measured[name] is None, (role, name)
        assert measured["model_seconds"] > 0
    assert row["pareto_p"] is None


@pytest.mark.parametrize("elapsed", [10.0, 1e-9, -1.0, None, "0"])
def test_any_other_elapsed_on_an_unmeasured_row_refuses(elapsed):
    registration, references, model = fixture()
    references = [_unmeasured(row, elapsed) for row in references]
    with pytest.raises(core.BenchmarkRefused, match="measurement_out_of_range"):
        _roles(registration, references, model)


def test_one_unmeasured_case_makes_its_role_unmeasured_and_leaves_another_role():
    registration, references, model = fixture()
    references = [_unmeasured(row) if row["id"] == "p1" else row for row in references]
    row = _roles(registration, references, model)
    assert row["by_role"]["P"]["mean_absolute_error"] is None
    assert row["by_role"]["P"]["paired_speedup"] is None
    assert row["by_role"]["Q"]["mean_absolute_error"] == 0.0
    assert row["by_role"]["Q"]["solver_seconds"] == 10.0


def test_a_measured_reference_keeps_todays_rule():
    registration, references, model = fixture()
    row = _roles(registration, references, model)
    measured = row["by_role"]["P"]
    assert measured["mean_absolute_error"] == 0.0
    assert measured["solver_seconds"] == 20.0
    assert measured["paired_speedup"] > 0
    with pytest.raises(core.BenchmarkRefused, match="measurement_out_of_range"):
        _roles(registration, [{**r, "elapsed_s": 0.0} for r in references], model)
