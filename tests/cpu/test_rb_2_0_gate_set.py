"""RB 2.0's gate set builder on synthetic documents: it fails closed, and it builds the graded laws alone.

Every box, map row, U and count here is a toy value, never a registered one.
"""

from __future__ import annotations

import numpy as np
import pytest

from carbon.challenge_kit import f08_v2_train
from carbon.scoring import gate_laws as gl
from carbon.scoring import gate_runner, relation_gate_grade
from carbon.scoring.gate_laws import rb_2_0, rb_2_0_gate_set

INPUTS = len(f08_v2_train.INPUT_NAMES)
OUTPUTS = tuple(f08_v2_train.GRADED_OUTPUTS)
SHARES = [f08_v2_train.INPUT_NAMES.index(f"map_share_{i:02d}") for i in range(16)]
BOX = gl.Box(lower=(0.0,) * INPUTS, upper=(1.0,) * INPUTS)
ROWS = np.random.default_rng(11).dirichlet(np.ones(16), size=80).tolist()


def _sampler(**changes):
    return {"schema": rb_2_0_gate_set.SAMPLER_SCHEMA, "rows": ROWS, **changes}


def _facts(**changes):
    return {
        "lam_range": [0.25, 0.75],
        "tip_outputs": [OUTPUTS[0]],
        "seminorm_outputs": [OUTPUTS[1]],
        "map_free_outputs": [OUTPUTS[2]],
        "u": {name: 1.0 + i for i, name in enumerate(OUTPUTS)},
        "fresh_count": 4,
        **changes,
    }


@pytest.fixture
def ruled(monkeypatch):
    monkeypatch.setattr(rb_2_0_gate_set, "PUBLIC_BOX", BOX)


def _refused(facts, sampler=None):
    with pytest.raises(relation_gate_grade.RelationGateRefused) as refused:
        rb_2_0_gate_set.build(facts, _sampler() if sampler is None else sampler)
    return refused.value.code


def test_the_graded_laws_are_l1_and_l3_and_rb_2_0_and_2_1_are_registered(ruled):
    assert rb_2_0_gate_set.GRADED == (
        "l1_tip_superposition",
        "l3_load_independence",
    )
    assert set(relation_gate_grade.REGISTERED) == {
        (rb_2_0.CHALLENGE, rb_2_0.VERSION),
        (rb_2_0.CHALLENGE, "2.1"),
    }
    # the registered builder is this module's, imported when a grade asks
    build = relation_gate_grade.REGISTERED[(rb_2_0.CHALLENGE, rb_2_0.VERSION)]
    built = build(_facts(), _sampler())
    assert isinstance(built, relation_gate_grade.GateSet)
    assert tuple(g.gate_id for g in built.gates) == rb_2_0.GATE_IDS
    assert built.report_only == frozenset({"l2_seminorm_triangle"})


def test_rb_2_1_records_l2_and_grades_l1_and_l3(ruled):
    # owner RB21-L2-REPORT-ONLY: the same laws, tols, facts form and sampler as 2.0, L2 recorded and never failing
    build = relation_gate_grade.REGISTERED[(rb_2_0.CHALLENGE, "2.1")]
    built = build(_facts(), _sampler())
    before = rb_2_0_gate_set.build(_facts(), _sampler())
    assert built.report_only == frozenset({"l2_seminorm_triangle"})
    graded = {g.gate_id for g in built.gates} - built.report_only
    assert graded == {"l1_tip_superposition", "l3_load_independence"}
    assert tuple(g.gate_id for g in built.gates) == rb_2_0.GATE_IDS
    assert [g.tol for g in built.gates] == [g.tol for g in before.gates]
    assert built.decoy_rule == before.decoy_rule
    assert before.report_only == rb_2_0.REPORT_ONLY_BY_VERSION["2.0"]


def test_the_decoy_rule_is_u_tolerance_on_the_facts_u_then_one_per_trust_column(ruled):
    rule = rb_2_0_gate_set.build(_facts(), _sampler()).decoy_rule
    u = _facts()["u"]
    assert rule == {
        "kind": "u_tolerance",
        "tol_u": 1e-3,
        "u": [u[name] for name in OUTPUTS] + [1.0] * len(OUTPUTS),
    }
    # the grade's own reader takes it
    assert relation_gate_grade._decoy_rule(rule)[0] == "u_tolerance"


def test_a_graded_output_without_a_u_refuses_the_decoy_rule(ruled):
    u = dict(_facts()["u"])
    u.pop(OUTPUTS[-1])
    assert _refused(_facts(u=u)) == "rb20_gate_facts_u"


def test_ruled_documents_build_every_law_at_its_registered_tolerance_l2_report_only(
    ruled,
):
    built = rb_2_0_gate_set.build(_facts(), _sampler())
    assert tuple(g.gate_id for g in built.gates) == rb_2_0.GATE_IDS
    assert built.report_only == frozenset({"l2_seminorm_triangle"})
    assert [g.tol for g in built.gates] == [
        rb_2_0.TOLERANCES[g] for g in rb_2_0.GATE_IDS
    ]
    assert built.box is BOX and built.count == 4 and built.anchored
    base = np.full((4, INPUTS), 0.5)
    base[:, SHARES] = 1.0 / 16
    rows = built.gates[0].partners(np.random.default_rng(1), base, BOX)
    assert rows.shape == (4, 3, INPUTS) and np.array_equal(rows[:, 0], base)


def test_every_second_map_is_a_sealed_row_and_none_is_taken_twice():
    draw, count = rb_2_0_gate_set.sampler_from(_sampler(), 16)
    assert count == len(ROWS)
    taken = draw(np.random.default_rng(5), count)
    assert sorted(map(tuple, taken.tolist())) == sorted(map(tuple, ROWS))
    # the grade's own generator decides which rows: the same seed takes the same rows
    again = draw(np.random.default_rng(5), 4)
    assert np.array_equal(again, draw(np.random.default_rng(5), 4))


def test_the_pinned_box_file_is_the_ruled_public_box():
    # exam-rb's box file e7a78a20 (model-eval 15346, 15355): every TRAIN input in order, rib_count held at 2
    assert rb_2_0_gate_set.BOX_NAMES == tuple(f08_v2_train.INPUT_NAMES)
    box = rb_2_0_gate_set.PUBLIC_BOX
    assert box is not None and len(box.lower) == INPUTS
    held = f08_v2_train.INPUT_NAMES.index("rib_count")
    assert box.lower[held] == box.upper[held] == 2.0
    assert all(box.lower[i] == 0.0 for i in SHARES)


def test_a_changed_or_missing_box_file_leaves_the_box_unruled(tmp_path, monkeypatch):
    changed = tmp_path / "box.json"
    changed.write_bytes(rb_2_0_gate_set.BOX_FILE.read_bytes() + b" ")
    assert rb_2_0_gate_set._box_from_file(changed) == ((), None)
    assert rb_2_0_gate_set._box_from_file(tmp_path / "missing.json") == ((), None)
    monkeypatch.setattr(rb_2_0_gate_set, "PUBLIC_BOX", None)
    assert _refused(_facts()) == "rb20_gate_box_unruled"


def test_a_box_whose_names_are_not_the_train_inputs_refuses(ruled, monkeypatch):
    names = tuple(reversed(f08_v2_train.INPUT_NAMES))
    monkeypatch.setattr(rb_2_0_gate_set, "BOX_NAMES", names)
    assert _refused(_facts()) == "rb20_gate_box_names"


@pytest.mark.parametrize(
    "sampler",
    [
        {"schema": "other", "rows": ROWS},
        {"rows": ROWS},
        _sampler(rows=[]),
        _sampler(rows=[ROWS[0][:15]]),
        _sampler(rows=[[0.5] * 16]),
        _sampler(rows=[[-1.0, 2.0] + [0.0] * 14]),
        _sampler(rows=[[float("nan")] + [0.0] * 15]),
        _sampler(extra=1),
    ],
)
def test_a_sampler_that_does_not_hold_up_refuses(ruled, sampler):
    assert _refused(_facts(), sampler) == "rb20_gate_sampler_malformed"


def test_a_sampler_with_too_few_rows_for_the_count_refuses(ruled):
    short = _sampler(rows=ROWS[: 4 * rb_2_0_gate_set.SAMPLER_ROWS_PER_BASE - 1])
    assert _refused(_facts(), short) == "rb20_gate_sampler_too_small"


@pytest.mark.parametrize(
    "change,code",
    [
        ({"u": None}, "rb20_gate_facts_unset_u"),
        ({"extra": 1}, "rb20_gate_facts_keys"),
        ({"lam_range": [0.0, 0.5]}, "rb20_gate_facts_lam_range"),
        ({"lam_range": [0.5]}, "rb20_gate_facts_lam_range"),
        ({"tip_outputs": []}, "rb20_gate_facts_tip_outputs"),
        ({"map_free_outputs": ["no_such"]}, "rb20_gate_facts_map_free_outputs"),
        ({"u": {OUTPUTS[0]: 1.0}}, "rb20_gate_facts_u"),
        ({"u": {name: 0.0 for name in OUTPUTS[:3]}}, "rb20_gate_facts_u"),
        ({"fresh_count": 0}, "rb20_gate_facts_fresh_count"),
    ],
)
def test_a_facts_document_that_does_not_hold_up_refuses_the_whole_set(
    ruled, change, code
):
    assert _refused(_facts(**change)) == code


def test_a_linear_model_passes_l1_and_l3_on_float32_rows(ruled):
    built = rb_2_0_gate_set.build(_facts(), _sampler())
    graded = np.full((4, INPUTS), 0.5, np.float32).astype(float)  # one per fresh base
    plan = relation_gate_grade.plan(built, bytes(range(32)), graded, "float32")
    assert relation_gate_grade.representable(plan, "float32")
    weights = np.linspace(-1.0, 1.0, 16)
    free = [i for i in range(INPUTS) if i not in SHARES]

    def model(rows):
        # the raw answer: the graded outputs, then one trust column each (the decoy rule's U is that wide)
        out = np.zeros((rows.shape[0], 2 * len(OUTPUTS)))
        out[:, 0] = rows[:, SHARES] @ weights  # the tip is linear in the map
        out[:, 2] = rows[:, free].sum(axis=1)  # free of the map
        return out

    # the set registers a decoy rule, so its evidence is the separate pass (review-c 15485): the gate rows padded
    # with decoys of the scored designs to the graded query's row count
    seed = bytes(range(32))
    graded_count = int(plan.rows.shape[0]) + len(graded)
    indices, _order = relation_gate_grade.decoy_layout(
        seed, int(plan.rows.shape[0]), len(graded), graded_count
    )
    graded_answers = model(graded)

    def evidence(decoys):
        return {
            "seed": seed,
            "answers": model(plan.rows).tolist(),
            "plan_digest": gate_runner.plan_digest(plan),
            "decoys": {"answers": decoys.tolist()},
            "graded_count": graded_count,
        }

    decoys = graded_answers[indices]
    passed, record = relation_gate_grade.grade(
        built, evidence(decoys), graded, graded_answers, "float32", graded_count
    )
    assert passed
    assert {one["verdict"] for one in record["gates"].values()} == {"PASS"}
    assert record["decoys"] == {"checked": len(graded), "mismatched": 0}
    # the anchored half: every design, counted per law
    for one in record["gates"].values():
        assert (one["anchored_applicable"], one["anchored_not_applicable"]) == (4, 0)
        assert one["bases"] == 8
    # a decoy answered unlike its graded design fails the set
    moved = decoys.copy()
    moved[0, 0] += 1.0
    passed, record = relation_gate_grade.grade(
        built, evidence(moved), graded, graded_answers, "float32", graded_count
    )
    assert not passed and record["decoys"]["mismatched"] == 1
    # joined evidence (no decoys) to a set with a decoy rule is Carbon's refusal, never the candidate's
    joined = {
        k: v
        for k, v in evidence(decoys).items()
        if k in ("seed", "answers", "plan_digest")
    }
    with pytest.raises(relation_gate_grade.RelationGateRefused) as refused:
        relation_gate_grade.grade(built, joined, graded, graded_answers, "float32")
    assert refused.value.code == "relation_gate_decoy_evidence_unavailable"


@pytest.mark.parametrize("trust", [True, False])
def test_the_decoy_rule_reads_answers_with_or_without_trust_columns(ruled, trust):
    """review-c 19103 (B12, decoy_rule_invalid): the registered U is the graded outputs then one trust column
    each; a model answering the graded outputs only (half that wide) is compared on the first half; any other width
    refuses (Carbon's)."""
    built = rb_2_0_gate_set.build(_facts(), _sampler())
    graded = np.full((4, INPUTS), 0.5, np.float32).astype(float)
    seed = bytes(range(32))
    plan = relation_gate_grade.plan(built, seed, graded, "float32")
    width = len(OUTPUTS) * (2 if trust else 1)

    def model(rows, columns=width):
        return np.zeros((rows.shape[0], columns))

    graded_count = int(plan.rows.shape[0]) + len(graded)
    indices, _order = relation_gate_grade.decoy_layout(
        seed, int(plan.rows.shape[0]), len(graded), graded_count
    )
    graded_answers = model(graded)

    def evidence(decoys, columns=width):
        return {
            "seed": seed,
            "answers": model(plan.rows, columns).tolist(),
            "plan_digest": gate_runner.plan_digest(plan),
            "decoys": {"answers": decoys.tolist()},
            "graded_count": graded_count,
        }

    passed, record = relation_gate_grade.grade(
        built,
        evidence(graded_answers[indices]),
        graded,
        graded_answers,
        "float32",
        graded_count,
    )
    assert passed and record["decoys"] == {"checked": len(graded), "mismatched": 0}
    moved = graded_answers[indices].copy()
    moved[0, 0] += 1.0
    passed, record = relation_gate_grade.grade(
        built, evidence(moved), graded, graded_answers, "float32", graded_count
    )
    assert not passed and record["decoys"]["mismatched"] == 1
    # one column off either width is no registered shape: Carbon's refusal
    odd = len(OUTPUTS) + 1
    with pytest.raises(relation_gate_grade.RelationGateRefused) as refused:
        relation_gate_grade.grade(
            built,
            evidence(model(graded, odd)[indices], odd),
            graded,
            model(graded, odd),
            "float32",
            graded_count,
        )
    assert refused.value.code == "relation_gate_decoy_rule_invalid"


# ---- the registration: the constants row pins both sealed documents; a testnet override row grades gate-free -------


def _row_gates():
    import json

    from carbon.scoring import pool_version

    row = json.loads(pool_version.CONSTANTS.read_bytes())["versions"][
        "f08-ribbed-bracket 2.0"
    ]
    return row["gates"]


@pytest.mark.parametrize("network", [None, "finney"])
def test_off_testnet_the_row_registers_both_documents_and_a_grade_needs_them(
    monkeypatch, network
):
    from carbon.scoring import pool_version

    if network is None:
        monkeypatch.delenv("CARBON_CHAIN_NETWORK", raising=False)
    else:
        monkeypatch.setenv("CARBON_CHAIN_NETWORK", network)
    gates = pool_version.registered_gates(rb_2_0.CHALLENGE, rb_2_0.VERSION)
    assert gates == _row_gates() and set(gates) == {"facts_sha256", "sampler_sha256"}
    with pytest.raises(relation_gate_grade.RelationGateRefused) as refused:
        relation_gate_grade.registered(rb_2_0.CHALLENGE, rb_2_0.VERSION, {})
    assert refused.value.code == "gate_facts_missing"


def test_on_testnet_the_override_row_registers_no_gates_and_grades_gate_free(
    monkeypatch,
):
    from carbon.scoring import pool_version

    monkeypatch.setenv("CARBON_CHAIN_NETWORK", "testnet")
    assert pool_version.registered_gates(rb_2_0.CHALLENGE, rb_2_0.VERSION) is None
    assert relation_gate_grade.registered(rb_2_0.CHALLENGE, rb_2_0.VERSION, {}) is None
    # a builder with no block still refuses for any version without a testnet override row
    monkeypatch.setitem(
        relation_gate_grade.REGISTERED, ("zz-family", "1.0"), lambda f, s: None
    )
    monkeypatch.setattr(pool_version, "registered_gates", lambda *a, **k: None)
    with pytest.raises(relation_gate_grade.RelationGateRefused) as refused:
        relation_gate_grade.registered("zz-family", "1.0", {})
    assert refused.value.code == "gate_facts_unregistered"


def _applied_hard_gates():
    """RB 2.0's applied pack hard gates as its pool adapter states them (review-c 18651)."""
    from carbon.scoring import pool_exam, pool_version

    class _Module:
        @staticmethod
        def applied_pack(**_kwargs):
            return {"hard_gates": []}

    variant = object.__new__(pool_version.PoolVariant)
    variant._module = _Module()
    variant._challenge_id = rb_2_0.CHALLENGE
    variant.VERSION = rb_2_0.VERSION
    return pool_exam, variant.applied_pack(bank_rows=[])["hard_gates"]


@pytest.mark.parametrize("network", [None, "finney"])
def test_off_testnet_the_applied_pack_names_the_relation_gate(monkeypatch, network):
    if network is None:
        monkeypatch.delenv("CARBON_CHAIN_NETWORK", raising=False)
    else:
        monkeypatch.setenv("CARBON_CHAIN_NETWORK", network)
    pool_exam, gates = _applied_hard_gates()
    assert pool_exam.RELATION_GATE in gates
    # right after speed, before the in-range accuracy gate
    speed = gates.index(pool_exam.SPEED_GATE)
    assert gates[speed + 1] == pool_exam.RELATION_GATE


def test_on_testnet_the_override_pack_names_no_relation_gate(monkeypatch):
    # the stand-in override row registers no gates, so its grade makes none and its pack must name none
    monkeypatch.setenv("CARBON_CHAIN_NETWORK", "testnet")
    pool_exam, gates = _applied_hard_gates()
    assert pool_exam.RELATION_GATE not in gates
    assert pool_exam.SPEED_GATE in gates


# ---- B12 (custody-ops 18983): a law's second map is drawn only from sealed rows inside the public box ---------------


def _capped_box(cap):
    """The toy box with every load-map share capped at ``cap`` (the real box caps some shares at 0.333 or 0.5)."""
    upper = list(BOX.upper)
    for i in SHARES:
        upper[i] = cap
    return gl.Box(lower=BOX.lower, upper=tuple(upper))


def test_a_sampler_row_above_the_box_is_never_a_second_map(monkeypatch):
    box = _capped_box(0.5)
    monkeypatch.setattr(rb_2_0_gate_set, "PUBLIC_BOX", box)
    spiky = [[1.0] + [0.0] * 15 for _ in range(40)]  # share 1.0 > cap 0.5
    flat = [[1.0 / 16] * 16 for _ in range(80)]  # inside the cap
    built = rb_2_0_gate_set.build(_facts(), _sampler(rows=spiky + flat))
    base = np.full((4, INPUTS), 0.5)
    base[:, SHARES] = 1.0 / 16
    for gate in built.gates:
        made = gl.rows(gate, np.random.default_rng(3), base, box)
        assert np.all(box.contains(made))


def test_too_few_sampler_rows_inside_the_box_refuses(monkeypatch):
    monkeypatch.setattr(rb_2_0_gate_set, "PUBLIC_BOX", _capped_box(0.5))
    spiky = [[1.0] + [0.0] * 15 for _ in range(200)]
    flat = [
        [1.0 / 16] * 16 for _ in range(4 * rb_2_0_gate_set.SAMPLER_ROWS_PER_BASE - 1)
    ]
    assert (
        _refused(_facts(), _sampler(rows=spiky + flat)) == "rb20_gate_sampler_too_small"
    )


def test_sampler_from_keeps_only_rows_inside_the_bounds():
    rows = [[1.0] + [0.0] * 15, [1.0 / 16] * 16]
    draw, count = rb_2_0_gate_set.sampler_from(
        _sampler(rows=rows), 16, [0.0] * 16, [0.5] * 16
    )
    assert count == 1
    assert np.allclose(draw(np.random.default_rng(0), 1), [[1.0 / 16] * 16])
