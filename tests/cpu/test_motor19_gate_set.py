"""`motor_1_9_gate_set.build` on SYNTHETIC facts (no U here): every law at 0.25 in its U; it refuses a missing or null
fact, an unruled box and any law it cannot build, and never builds a smaller set; nothing is registered yet.
"""

from __future__ import annotations

import pytest

from carbon.motor import domain, motor19_inputs
from carbon.scoring import gate_laws as gl
from carbon.scoring import relation_gate_grade
from carbon.scoring.gate_laws import motor_1_9
from carbon.scoring.gate_laws import motor_1_9_gate_set as g

TABLE = {"A": ["B", -1.0], "B": ["C", -1.0], "C": ["A", -1.0]}
FACTS = {
    "u_torque": 0.1,
    "u_linkage": 1e-3,
    "u_b5": 0.01,
    "j0": 1.0,
    "motoring_window": [0.0, 60.0],
    "remanence_scales": [0.9, 1.1],
    "knee_t": 0.1,
    "smooth_steps": ["ulp", 1e-6],
    "m3_skip_cap": 1.0,
    "m7_bound_checked": "toy",
    "winding": TABLE,
    "winding_by_pair": [[8, 24, TABLE]],
    "fresh_count": 8,
}


def _box():
    names = motor19_inputs.all_names(domain.INPUTS)
    return gl.Box(lower=(0.0,) * len(names), upper=(1.0,) * len(names))


def _refuses(loaded, code):
    with pytest.raises(relation_gate_grade.RelationGateRefused) as refused:
        g.build(loaded)
    assert refused.value.code == code


def test_the_facts_become_motor_facts():
    facts = g.facts_from(FACTS)
    assert facts.input_names == motor19_inputs.all_names(domain.INPUTS)
    assert facts.winding_by_pair == {
        (8, 24): {"A": ("B", -1.0), "B": ("C", -1.0), "C": ("A", -1.0)}
    }
    assert facts.remanence_scales == (0.9, 1.1) and facts.u_torque == 0.1


@pytest.mark.parametrize(
    "change,code",
    [
        (lambda d: d.pop("knee_t"), "motor19_gate_facts_keys"),
        (lambda d: d.update(extra=1), "motor19_gate_facts_keys"),
        (lambda d: d.update(knee_t=None), "motor19_gate_facts_unset_knee_t"),
        (
            lambda d: d.update(remanence_scales=0.9),
            "motor19_gate_facts_remanence_scales",
        ),
        (
            lambda d: d.update(winding_by_pair=[[8, 24]]),
            "motor19_gate_facts_winding_by_pair",
        ),
    ],
)
def test_a_missing_null_or_malformed_fact_refuses(change, code):
    loaded = dict(FACTS)
    change(loaded)
    _refuses(loaded, code)


def test_an_unruled_box_refuses():
    assert g.PUBLIC_BOX is None
    _refuses(FACTS, "motor19_gate_box_unruled")


def test_every_law_is_at_a_quarter_u_and_an_unbuilt_law_refuses_the_set(monkeypatch):
    monkeypatch.setattr(g, "PUBLIC_BOX", _box())
    assert g.gap_radius_mm({"airgap_mm": 0.7}) == domain.FIXED["r_ro"] + 0.7
    got = g.build(FACTS)
    assert [x.gate_id for x in got.gates] == list(motor_1_9.GATE_IDS)
    assert {x.tol for x in got.gates} == {g.TOL_IN_U}
    assert got.count == 8
    _refuses({**FACTS, "fresh_count": 0}, "motor19_gate_facts_fresh_count")
    # a law that cannot be built (M5 with no scales) refuses the whole set, naming it
    with pytest.raises(relation_gate_grade.RelationGateRefused) as unbuilt:
        g.build({**FACTS, "remanence_scales": []})
    assert unbuilt.value.code.startswith("motor19_gate_unbuilt_m5_remanence_scaling")


def test_nothing_is_registered_yet():
    assert relation_gate_grade.registered("electric-motor-magnetics", "1.9") is None
