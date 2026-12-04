"""The gate runner's pure core (carbon/scoring/gate_runner.py) on synthetic gates and models.

Two gates of the shared type: a fresh G2 invariance (swapping two inputs leaves the answer), and the shared G3
smoothness on the graded (scored) designs. Every tol, U and step is a toy value for the toys, never a registered one.
"""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest

from carbon.scoring import gate_laws as gl
from carbon.scoring import gate_runner as gr

BOX = gl.Box(lower=(0.0, 0.0, 1.0), upper=(1.0, 1.0, 2.0))
SEED = bytes(range(32))
#: The graded designs in query order; the last one lies outside the box (a transfer design), so no gate bases on it.
GRADED = np.vstack(
    [BOX.lo + np.random.default_rng(7).random((6, 3)) * BOX.width, [[0.5, 0.5, 3.0]]]
)


def _swap(rows):
    rows[:, [0, 1]] = rows[:, [1, 0]]
    return rows


def _invariance(tol=0.5):
    def residual(inputs, outputs):
        return np.max(np.abs(outputs[:, 1, :] - outputs[:, 0, :]), axis=1)

    return gl.law(
        "zz_swap",
        "G2",
        "fresh",
        gl.copies(_swap),
        residual,
        tol,
        "Swapping the first two inputs leaves the answer.",
        2,
    )


SMOOTH = gl.smoothness(
    "zz_smooth", ("ulp", 1e-3), [1.0], 0.5, "A tiny step never jumps the answer."
)
GATES = (_invariance(), SMOOTH)


def model(rows):
    rows = np.asarray(rows, dtype=float)
    return (rows[:, 0] + rows[:, 1] + rows[:, 2] ** 2)[:, None]


def lopsided(rows):  # not symmetric in the first two inputs, but smooth
    rows = np.asarray(rows, dtype=float)
    return (3.0 * rows[:, 0] + rows[:, 1] + rows[:, 2] ** 2)[:, None]


def _plan(gates=GATES, seed=SEED, count=4):
    return gr.plan(gates, GRADED, BOX, seed, count)


def _grade(plan, answer=model):
    return gr.verdicts(plan, GATES, answer(GRADED), answer(plan.rows))


def test_the_plan_is_keyed_by_the_seed_and_each_gate_owns_one_slice():
    one, two = _plan(), _plan()
    assert np.array_equal(one.rows, two.rows)
    assert gr.plan_digest(one) == gr.plan_digest(two)
    other = _plan(seed=bytes(range(1, 33)))
    assert not np.array_equal(one.rows, other.rows)
    assert gr.plan_digest(one) != gr.plan_digest(other)
    stops = [0]
    for part in one.gates:
        assert part.start == stops[-1]
        stops.append(part.stop)
    assert stops[-1] == one.rows.shape[0]


#: plan_digest(_plan()) on code/main 3b1e57c3, before the anchored half (release, gate-166, 29 Nov 2026 13:22Z): a plan
#: that asks for no anchored half is the same plan as before it.
BEFORE_ANCHORED = (
    "sha256:a6aa8d15de8db9df5fc362efdfabe5f46871027d3aec8ba43b1bda65995531d4"
)


def test_a_plan_without_the_anchored_half_is_unchanged():
    assert gr.plan_digest(_plan()) == BEFORE_ANCHORED


def test_a_scored_gate_bases_on_the_graded_designs_in_the_box_and_appends_no_row_0():
    smooth = {p.gate_id: p for p in _plan().gates}["zz_smooth"]
    assert smooth.base_index == tuple(
        range(6)
    )  # the off-box transfer design is left out
    n, k, _ = smooth.inputs.shape
    assert smooth.stop - smooth.start == n * (k - 1)
    assert np.array_equal(smooth.inputs[:, 0, :], GRADED[:6])


def test_a_fresh_gate_draws_count_bases_independent_of_the_other_gates():
    alone = gr.plan((GATES[0],), GRADED, BOX, SEED, 4)
    both = {p.gate_id: p for p in _plan().gates}
    assert np.array_equal(alone.gates[0].inputs, both["zz_swap"].inputs)
    assert alone.gates[0].inputs.shape[0] == 4


def test_a_good_model_passes_every_gate():
    found = _grade(_plan())
    assert all(r["verdict"] == gl.PASS for r in found.values())
    assert found["zz_swap"]["bases"] == 4 and found["zz_swap"]["failed_bases"] == 0


def test_a_model_that_breaks_one_law_fails_that_gate_alone():
    found = _grade(_plan(), lopsided)
    assert found["zz_swap"]["verdict"] == gl.FAIL
    assert found["zz_swap"]["failed_bases"] >= 1
    assert found["zz_smooth"]["verdict"] == gl.PASS


def test_a_non_finite_answer_fails_never_passes():
    p = _plan()
    appended = model(p.rows)
    swap = {q.gate_id: q for q in p.gates}["zz_swap"]
    appended[swap.start] = np.nan
    found = gr.verdicts(p, GATES, model(GRADED), appended)
    assert found["zz_swap"]["verdict"] == gl.FAIL
    assert found["zz_swap"]["worst_margin"] == float("inf")


def test_a_scored_gate_reads_the_graded_answer_as_its_row_0():
    p = _plan()
    graded = model(GRADED)
    graded[0] += 10.0  # a memorised-row jump on one graded design
    found = gr.verdicts(p, GATES, graded, model(p.rows))
    assert found["zz_smooth"]["verdict"] == gl.FAIL


def test_an_unset_tol_refuses_before_any_row_is_asked():
    with pytest.raises(gl.GateRefused) as err:
        _plan(gates=(dataclasses.replace(GATES[0], tol=None), SMOOTH))
    assert err.value.code == "tol_unset"


@pytest.mark.parametrize(
    "call,code",
    [
        (lambda: gr.plan(GATES, GRADED, BOX, b"short", 4), "seed"),
        (
            lambda: gr.plan((GATES[0], GATES[0]), GRADED, BOX, SEED, 4),
            "gate_id_repeated",
        ),
        (lambda: gr.plan(GATES, GRADED, BOX, SEED, 0), "count"),
        (lambda: gr.plan(GATES, GRADED[:, :2], BOX, SEED, 4), "scored_inputs"),
        (lambda: gr.plan((SMOOTH,), GRADED[6:], BOX, SEED, 4), "no_scored_base_in_box"),
        (
            lambda: gr.plan(
                (dataclasses.replace(GATES[0], base="offbox"),), GRADED, BOX, SEED, 4
            ),
            "offbox_region_unregistered",
        ),
    ],
)
def test_a_bad_plan_refuses_by_name(call, code):
    with pytest.raises(gl.GateRefused) as err:
        call()
    assert err.value.code == code


def test_answers_of_another_shape_or_other_gates_refuse():
    p = _plan()
    with pytest.raises(gl.GateRefused, match="answers_shape"):
        gr.verdicts(p, GATES, model(GRADED)[:-1], model(p.rows))
    with pytest.raises(gl.GateRefused, match="answers_shape"):
        gr.verdicts(p, GATES, model(GRADED), model(p.rows)[:-1])
    with pytest.raises(gl.GateRefused, match="gates_differ_from_plan"):
        gr.verdicts(p, GATES[:1], model(GRADED), model(p.rows))


def test_a_float32_bank_is_planned_on_the_rows_the_model_is_asked():
    graded = GRADED.astype(np.float32).astype(float)
    smooth = gl.smoothness("zz_coarse", (1e-3,), [1.0], 0.5, "A step never jumps.")
    plan = gr.plan((_invariance(), smooth), graded, BOX, SEED, 4, input_dtype="float32")
    assert np.array_equal(plan.rows.astype(np.float32).astype(float), plan.rows)
    for part in plan.gates:
        stored = part.inputs.astype(np.float32).astype(float)
        assert np.array_equal(stored, part.inputs), part.gate_id
    # with no dtype the draws stay float64, which a float32 bank cannot hold
    plain = gr.plan((_invariance(),), graded, BOX, SEED, 4)
    assert not np.array_equal(plain.rows.astype(np.float32).astype(float), plain.rows)


def test_a_step_the_bank_dtype_cannot_hold_refuses_never_passes():
    # one float64 spacing is nothing in float32: the partner would be the base and the law would test no step
    graded = GRADED.astype(np.float32).astype(float)
    with pytest.raises(gl.GateRefused) as refused:
        gr.plan((SMOOTH,), graded, BOX, SEED, 4, input_dtype="float32")
    assert refused.value.code == "rows_collapse_in_dtype"


def test_a_law_some_bases_of_which_collapse_drops_and_counts_them():
    """model-eval 19098 (B12, rb_rbf): a base whose partner rounds back onto it in the input dtype is a step the model
    never saw; its group is dropped from that law and counted, the plan is still made and the rest graded.
    """
    graded = GRADED.astype(np.float32).astype(float)

    def partners(rng, base, box):
        # even bases move by far less than one float32 spacing (they collapse), odd ones by a visible step
        step = np.where(np.arange(len(base)) % 2 == 0, 1e-12, 0.05)
        moved = base.copy()
        up = moved[:, 0] + step
        moved[:, 0] = np.where(up <= box.hi[0], up, moved[:, 0] - step)
        return np.stack([base, moved], axis=1)

    def residual(inputs, outputs):
        return np.zeros(inputs.shape[0])

    gate = gl.law("zz_partly", "G2", "fresh", partners, residual, 0.5, "A step.", 2)
    plan = gr.plan((gate,), graded, BOX, SEED, 4, input_dtype="float32")
    part = plan.gates[0]
    assert part.collapsed_dropped == 2 and part.fresh == 2
    assert part.inputs.shape[0] == 2 and plan.rows.shape[0] == 4
    found = gr.verdicts(plan, (gate,), model(graded), model(plan.rows))
    assert found["zz_partly"]["collapsed_dropped"] == 2
    assert found["zz_partly"]["bases"] == 2
    # a plan with nothing collapsed records no such count
    whole = gr.plan((_invariance(),), graded, BOX, SEED, 4, input_dtype="float32")
    assert whole.gates[0].collapsed_dropped == 0
    assert (
        "collapsed_dropped"
        not in gr.verdicts(whole, (_invariance(),), model(graded), model(whole.rows))[
            "zz_swap"
        ]
    )


# -- the anchored half: every scored design, full inputs, as a base (model-eval 11116, 13157, 13490) ------------------

#: GRADED's last design lies off the box on its third input only.
EVERY = len(GRADED)


def _anchored(gates=GATES, graded=GRADED, count=None):
    return gr.plan(
        gates, graded, BOX, SEED, len(graded) if count is None else count, anchored=True
    )


def test_an_anchored_fresh_gate_takes_equal_halves_and_reuses_the_graded_answers():
    p = _anchored()
    swap, smooth = p.gates
    assert swap.fresh == EVERY and swap.base_index == tuple(range(EVERY))
    assert swap.inputs.shape == (2 * EVERY, 2, 3) and swap.anchored_dropped == 0
    assert np.all(BOX.contains(swap.inputs[:EVERY]))
    assert np.array_equal(swap.inputs[EVERY:, 0], GRADED)
    # fresh bases ask both rows, a scored base only its partner
    assert swap.stop - swap.start == 2 * EVERY + EVERY
    # the swap leaves the off-box input alone, so that design counts; the smoothness law would move it, so not
    assert smooth.fresh == 0 and smooth.base_index == tuple(range(EVERY - 1))
    assert smooth.anchored_dropped == 1
    assert smooth.stop - smooth.start == (EVERY - 1) * (SMOOTH.arity - 1)
    moved = p.rows[smooth.start : smooth.stop]
    assert np.all(BOX.contains(moved))


def test_an_anchored_grade_counts_each_gates_scored_designs():
    p = _anchored()
    found = _grade(p)
    assert {one["verdict"] for one in found.values()} == {gl.PASS}
    assert [
        (found[g]["anchored_applicable"], found[g]["anchored_not_applicable"])
        for g in ("zz_swap", "zz_smooth")
    ] == [(EVERY, 0), (EVERY - 1, 1)]
    assert found["zz_swap"]["bases"] == 2 * EVERY
    assert _grade(p, lopsided)["zz_swap"]["verdict"] == gl.FAIL
    assert "anchored_applicable" not in _grade(_plan())["zz_swap"]


def test_a_model_wrong_only_at_the_scored_designs_fails_the_anchored_half():
    # lopsided exactly at the scored first two inputs, honest elsewhere
    def table(rows):
        rows = np.asarray(rows, dtype=float)
        kept = np.isin(rows[:, 0], GRADED[:, 0])
        return np.where(kept[:, None], lopsided(rows), model(rows))

    assert _grade(_plan(), table)["zz_swap"]["verdict"] == gl.PASS
    assert _grade(_anchored(), table)["zz_swap"]["verdict"] == gl.FAIL


def test_a_design_whose_partner_moves_off_the_box_is_never_asked():
    # the swap would put 2.0 into the second input: not the design's own value there, and off the box
    graded = np.vstack([GRADED[:3], [[2.0, 0.5, 1.5]]])
    swap = _anchored((GATES[0],), graded).gates[0]
    assert swap.base_index == (0, 1, 2) and swap.anchored_dropped == 1
    assert not np.any(swap.inputs == 2.0)


def test_an_anchored_count_that_is_not_the_designs_refuses():
    with pytest.raises(gl.GateRefused) as err:
        _anchored(count=EVERY - 1)
    assert err.value.code == "count_not_anchored_count"
