"""Motor 1.9's `relation_gate_grade.GateSet` from the loaded custody gate facts: ``build(facts) -> GateSet``.

model-eval (27 Nov 2026): no U is in repo code. The facts are a custody file read from the sealed pack at grade time,
checked against the registered sha by door-code's ``load_facts``; this module holds only the law code's wiring and the
tolerance rule. Every law's residual is already in its own quantity's U, so each law's tolerance is `TOL_IN_U` (0.25 of
that U), valid only with the law's fail-ability check.

Nothing here is registered yet: `relation_gate_grade.REGISTERED` takes door-code's ``(facts) -> GateSet`` builders once
its loader seam lands. It fails closed: a facts file that lacks a key, an unruled public box (`PUBLIC_BOX`), or any law
that cannot be built from the facts refuses the whole set with its code (never a smaller set).
"""

from __future__ import annotations

from carbon.scoring import gate_laws as gl
from carbon.scoring import relation_gate_grade

from . import motor_1_9

#: Every law's tolerance, in its own quantity's U (model-eval).
TOL_IN_U = 0.25

#: The facts file's keys: `motor_1_9.MotorFacts` fields by name, and ``fresh_count`` (the fresh bases a gate draws).
FACT_KEYS = (
    "u_torque",
    "u_linkage",
    "u_b5",
    "j0",
    "motoring_window",
    "remanence_scales",
    "knee_t",
    "smooth_steps",
    "m3_skip_cap",
    "m7_bound_checked",
    "winding",
    "winding_by_pair",
)
SET_KEYS = ("fresh_count",)

#: The public input box of the 20 inputs, as a `gl.Box` (HUMAN_INPUT): the fresh half stays at the public defaults for
#: the pole, slot and magnet scale inputs (model-eval 11116), which a Box with lower < upper cannot state yet.
PUBLIC_BOX: gl.Box | None = None


def gap_radius_mm(case):
    """M7's gap radius rule (exam-motor, both families): the rotor outer radius plus the row's air gap, mm. Read
    from `domain.FIXED`, never through `domain.geometry`, whose input check holds the 8p24s kit bounds.
    """
    from carbon.motor import domain

    return domain.FIXED["r_ro"] + case["airgap_mm"]


def _refuse(code):
    raise relation_gate_grade.RelationGateRefused(code)


def _pairs(value):
    """The facts file writes pole and slot pairs as ``[[poles, slots, table], ...]`` (JSON has no tuple keys)."""
    try:
        return {(int(p), int(s)): _table(table) for p, s, table in value}
    except (TypeError, ValueError):
        _refuse("motor19_gate_facts_winding_by_pair")


def _table(value):
    try:
        return {str(k): (str(into), float(sign)) for k, (into, sign) in value.items()}
    except (AttributeError, TypeError, ValueError):
        _refuse("motor19_gate_facts_winding")


def facts_from(loaded):
    """`motor_1_9.MotorFacts` from the loaded facts dict: exactly `FACT_KEYS` and `SET_KEYS`, none missing or null."""
    from carbon.motor import domain, motor19_inputs

    if type(loaded) is not dict or set(loaded) != {*FACT_KEYS, *SET_KEYS}:
        _refuse("motor19_gate_facts_keys")
    missing = sorted(k for k, v in loaded.items() if v is None)
    if missing:
        _refuse("motor19_gate_facts_unset_" + missing[0])
    values = {k: loaded[k] for k in FACT_KEYS}
    for key in ("motoring_window", "remanence_scales", "smooth_steps"):
        if type(values[key]) is not list:
            _refuse("motor19_gate_facts_" + key)
        values[key] = tuple(values[key])
    values["winding"] = _table(values["winding"])
    values["winding_by_pair"] = _pairs(values["winding_by_pair"])
    return motor_1_9.MotorFacts(
        input_names=motor19_inputs.all_names(domain.INPUTS),
        gap_radius_mm=gap_radius_mm,
        **values,
    )


def build(loaded):
    """The version's `GateSet` from the loaded facts, or `RelationGateRefused` (Carbon's)."""
    facts = facts_from(loaded)
    if PUBLIC_BOX is None:
        _refuse("motor19_gate_box_unruled")
    count = loaded["fresh_count"]
    if type(count) is not int or count < 1:
        _refuse("motor19_gate_facts_fresh_count")
    built, unbuilt = motor_1_9.gates(facts, dict.fromkeys(motor_1_9.GATE_IDS, TOL_IN_U))
    if unbuilt:
        gid = min(unbuilt)
        _refuse(f"motor19_gate_unbuilt_{gid}_{unbuilt[gid]}")
    return relation_gate_grade.GateSet(gates=built, box=PUBLIC_BOX, count=count)
