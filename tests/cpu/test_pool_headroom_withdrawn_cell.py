"""A version withdraws a sealed-admitted cell from scoring by registering it report-only (owner
NO-RESEAL-WHEN-VERSIONING, 6 Dec 2026: versioning needs no re-seal).

AI Chip Cooling 1.1 scores 5 cells of its sealed 6-cell admission: the limit / margin_to_95_c cell leaves the scored
cells. Before this, a report-only cell that the admission admitted refused at attach, so the only route was a
re-cut document, which the sealed pack does not hold (its cells digest is the 6-cell one).

Claims:
1. a report-only cell the admission admits is recorded with the not-admitted cells, never scored; its digest is still
   the sealed document's, and its sealed verdicts are still re-checked;
2. it scores exactly as if the sealed admission had not admitted it;
3. a plain cell map (not a headroom admission) still refuses a scored report-only cell, as before;
4. withdrawing every admitted cell refuses (an admission must score something);
5. the registered Cooling 1.1 row names the sealed 6-cell digest and the limit / margin_to_95_c cell report-only.

Synthetic fixtures only, apart from claim 5's read of the registered row.
"""

from __future__ import annotations

import dataclasses

import pytest
import test_pool_headroom as headroom
from test_pool_physics_score import EDGE, STEP, model, stand_set

from carbon.scoring import pool_physics_score as pps
from carbon.scoring import pool_version

# (EDGE, g) PASSES every test here: the sealed admission admits it
SEALED = headroom.admission_doc(
    [
        headroom.cell("fixture-F1", EDGE, "f", 8.0),
        headroom.cell("fixture-F1", EDGE, "g", 8.0),
        headroom.cell("fixture-F3", STEP, "f", 5.0, n=1),
    ]
)
WITHDRAWN = ((EDGE, "g"),)


def _rule(doc=SEALED, report_only_cells=()):
    return dataclasses.replace(
        headroom.headroom_rule(doc), report_only_cells=report_only_cells
    )


def test_a_withdrawn_cell_is_recorded_not_scored_and_the_digest_is_the_sealed_one():
    whole = pps.headroom_admission(SEALED, _rule())
    assert ("fixture-F1", EDGE, "g") in whole.scored
    fewer = pps.headroom_admission(SEALED, _rule(report_only_cells=WITHDRAWN))
    assert (
        fewer.sha256 == whole.sha256 == pps.headroom_admission(SEALED, _rule()).sha256
    )
    assert fewer.scored == tuple(k for k in whole.scored if k[1:] != (EDGE, "g"))
    assert fewer.not_admitted == (("fixture-F1", EDGE, "g"),)
    assert all(key[1:] != (EDGE, "g") for key, _anchor in fewer.anchors)
    # its sealed numbers are still re-checked: a PASS they contradict refuses, withdrawn or not
    bad = headroom.admission_doc(
        [
            headroom.cell("fixture-F1", EDGE, "f", 8.0),
            headroom.cell("fixture-F1", EDGE, "g", 3.0),  # below h_min 4
        ]
    )
    with pytest.raises(
        pps.PhysicsRefused, match="headroom_verdict_contradicts_the_thresholds"
    ):
        pps.headroom_admission(bad, _rule(report_only_cells=WITHDRAWN))


def test_it_scores_as_if_the_admission_had_not_admitted_it():
    specs, plan = stand_set()
    withdrawn = pps.attach_cells(
        _rule(report_only_cells=WITHDRAWN), SEALED, plan, (tuple(specs),)
    )
    # headroom.DOC is the same admission with (EDGE, g) failing test C
    failed = headroom.attached(specs, plan)
    assert pps.family_value(specs, model(specs), {}, plan, withdrawn) == pytest.approx(
        pps.family_value(specs, model(specs), {}, plan, failed), abs=1e-15
    )


def test_a_plain_cell_map_still_refuses_a_scored_report_only_cell():
    import test_pool_report_only_outputs as plain

    plain.test_a_scored_cell_that_is_report_only_refuses()


def test_withdrawing_every_admitted_cell_refuses():
    every = ((EDGE, "f"), (EDGE, "g"), (STEP, "f"))
    with pytest.raises(pps.PhysicsRefused, match="headroom_admission_admits_no_cell"):
        pps.headroom_admission(SEALED, _rule(report_only_cells=every))


def test_the_cooling_row_scores_its_resealed_cells_with_margin_report_only():
    """Owner COOLING11-FIX-ZERO-AND-SCORE-SAME-CELLS (Lead row 22021): the re-anchored cells document (model-eval's
    signature, custody-ops' confirmation), admitted on V and n alone with the anchor floor; margin_to_95_c stays
    report-only in every class."""
    physics = pool_version.registered_policies("ai-chip-cooling", "1.1").physics
    assert physics.cells_sha256.startswith("cf31f685")
    assert physics.admission_tests == ("V",)
    assert physics.anchor_floor_u == 1
    assert physics.n_min == 12
    for name in ("hard", "limit", "transfer_w1"):
        assert (name, "margin_to_95_c") in physics.report_only_cells


def test_the_admission_writers_thresholds_only_rule_withdraws_nothing():
    # scripts/dev/headroom_admission.py passes the thresholds alone (no version): the sealed admission as it is
    from types import SimpleNamespace

    bare = SimpleNamespace(
        h_min=4.0, h_lo=2.5, n_min=1, typed_outputs=None, admission_tests=None
    )
    assert (
        pps.headroom_admission(SEALED, bare).scored
        == pps.headroom_admission(SEALED, _rule()).scored
    )
