"""The speed gate's registered numbers, in one place.

A model must answer each exam design in at most 1/RATIO of the time the reference
solver needs for one design. The solver seconds per design are the recorded
values for each Challenge; a version with its own value carries it in its exam
registry row (`exam_registry`, ``solver_seconds_per_design``), which is read
first. The ceilings are derived here and nowhere else. The published exam block,
`carbon_challenges_v1__scoring_rules` and the grader's speed gate all read this
module, so the page, the tool and the gate cannot drift.
Standard library only; registered values are the owner's, from
codex-queue/reports/EXAM_ADDITIONS_20261025.md.
"""

from __future__ import annotations

from carbon.challenge_registry import exam_registry

RATIO = 500

#: Seconds the reference solver needs for one design at the registered level.
SOLVER_SECONDS_PER_DESIGN = {
    "f02": 190,
    "f08-ribbed-bracket": 1040,
    "chip-cold-plate": 1420,
    "electric-motor-magnetics": 1650,
}

SOURCE = "codex-queue/reports/EXAM_ADDITIONS_20261025.md"


class SpeedGateUnregistered(KeyError):
    """No solver seconds are registered for the Challenge version (Carbon's gap, never the candidate's failure)."""

    code = "speed_gate_unregistered"


class SpeedGateRefused(ValueError):
    """The version's registry row is malformed: no value is read for it, its Challenge's included (Carbon's failure)."""

    code = "speed_gate_row_refused"


SOLVER_SECONDS_BY_VERSION = {
    ("ai-coldplate-nextstate-twin", "1.0"): 1800,
    ("ai-coldplate-nextstate-twin", "1.1"): 1800,
    ("ai-coldplate-nextstate-twin", "1.2"): 2100,
    ("coupled-actuator-nextstate-twin", "1.0"): 2690,
    ("coupled-actuator-nextstate-twin", "1.1"): 2690,
    ("coupled-actuator-nextstate-twin", "2.0"): 2400,
    ("f08-ribbed-bracket", "2.3"): 2400,
    ("electric-motor-magnetics", "1.13"): 2700,
    ("cowos-pinfin-jet-coldplate", "1.0"): 1800,
    ("package-warpage-tim-mechanics", "1.0"): 2100,
    ("strainwave-flexspline-mechanics", "1.0"): 2400,
    ("qdd-3d-endwinding-and-ac-slot-eddy", "1.0"): 2700,
    ("qdd-active-notch-thermal-simplex-policy", "1.0"): 2400,
    ("chiplet-qdeim-thermal-pump-policy", "1.0"): 2100,
    ("rack-cdu-manifold-uqd-maldistribution", "1.0"): 2100,
    ("cross-roller-bearing-tilt-contact", "1.0"): 2400,
    ("cowos-pinfin-jet-coldplate", "1.1"): 1800,
    ("qdd-active-notch-thermal-simplex-policy", "1.1"): 2400,
    ("chiplet-qdeim-thermal-pump-policy", "1.1"): 2100,
    ("chiplet-qdeim-thermal-pump-policy", "2.0"): 2100,
    ("rack-cdu-manifold-uqd-maldistribution", "1.1"): 2100,
    ("cross-roller-bearing-tilt-contact", "1.1"): 2400,
    ("package-warpage-tim-mechanics", "1.1"): 2100,
    ("cross-roller-bearing-tilt-contact", "1.2"): 2400,
    ("rack-cdu-manifold-uqd-maldistribution", "1.2"): 2100,
    ("two-phase-microchannel-boiling-coldplate", "1.0"): 2100,
    ("sic-power-inverter-electrothermal-busbar", "1.0"): 2400,
    ("cycloidal-gear-tooth-elastohydrodynamic-contact", "1.0"): 2400,
    ("bolted-flange-contact-fretting-mechanics", "1.0"): 2400,
    ("high-speed-centrifugal-refrigerant-impeller", "1.0"): 2400,
    ("dripless-quick-disconnect-poppet-cavitation", "1.0"): 2400,
    ("evtol-dclink-film-capacitor-ripple-thermal", "1.0"): 2400,
    ("evtol-dclink-film-capacitor-ripple-thermal", "1.1"): 2400,
    ("sintered-ag-sic-die-attach-delamination", "1.0"): 2400,
    ("thermo-elastic-wafer-chuck-and-laser-optics", "1.0"): 2400,
    ("two-phase-vapor-chamber-wick-spreader", "1.0"): 2400,
}


def solver_seconds(challenge_id: str, version: str | None = None) -> float:
    """The reference solver's seconds per design: the version's own registered value, else its Challenge's value above,
    else `SpeedGateUnregistered`. A version whose registry row is malformed is `SpeedGateRefused`.
    """
    if version is not None:
        if (challenge_id, version) in SOLVER_SECONDS_BY_VERSION:
            return SOLVER_SECONDS_BY_VERSION[(challenge_id, version)]
        try:
            own = exam_registry.require(
                challenge_id, version, "solver_seconds_per_design"
            )
        except exam_registry.ExamRowRefused as refused:
            raise SpeedGateRefused(str(refused)) from None
        if own is not None:
            return own["value"]
    try:
        return SOLVER_SECONDS_PER_DESIGN[challenge_id]
    except KeyError:
        raise SpeedGateUnregistered(challenge_id) from None


#: Ceilings the owner registered DIRECTLY for one version, ahead of the solver / RATIO rule. Here, not in the version's
#: exam registry row, so the row (and its digest, the version's registered identity) stays as it is.
#: ai-chip-cooling 1.0: owner JOINT-SPEED-CAP-3S3 (4 Dec 2026, chosen in the Lead seat): 3.3 s per design (was the
#: solver rule's 184.32 s); model-eval measured the template and the owner joint v4 floor far under it.
#: ai-chip-cooling 1.1: the same owner intent, registered for the relaunch version (Lead, 6 Dec 2026; the kit text says
#: 3.3 s); model-eval measured every graded 1.1 submission under it.
CEILING_SECONDS_BY_VERSION = {
    ("ai-chip-cooling", "1.0"): 3.3,
    ("ai-chip-cooling", "1.1"): 3.3,
    ("ai-coldplate-nextstate-twin", "1.0"): 0.155,
    ("ai-coldplate-nextstate-twin", "1.1"): 0.155,
    ("ai-coldplate-nextstate-twin", "1.2"): 0.125,
    ("coupled-actuator-nextstate-twin", "1.0"): 0.155,
    ("coupled-actuator-nextstate-twin", "1.1"): 0.155,
    ("coupled-actuator-nextstate-twin", "2.0"): 0.160,
    ("f08-ribbed-bracket", "2.2"): 0.015,
    ("f08-ribbed-bracket", "2.3"): 0.0025,
    ("electric-motor-magnetics", "1.11"): 0.015,
    ("electric-motor-magnetics", "1.12"): 0.015,
    ("electric-motor-magnetics", "1.13"): 0.0025,
    ("cowos-pinfin-jet-coldplate", "1.0"): 0.0025,
    ("package-warpage-tim-mechanics", "1.0"): 0.0025,
    ("strainwave-flexspline-mechanics", "1.0"): 0.0025,
    ("qdd-3d-endwinding-and-ac-slot-eddy", "1.0"): 0.0025,
    ("qdd-active-notch-thermal-simplex-policy", "1.0"): 0.0025,
    ("chiplet-qdeim-thermal-pump-policy", "1.0"): 0.0025,
    ("rack-cdu-manifold-uqd-maldistribution", "1.0"): 0.0025,
    ("cross-roller-bearing-tilt-contact", "1.0"): 0.0025,
    ("cowos-pinfin-jet-coldplate", "1.1"): 0.0025,
    # QDD policy 1.1: owner QDD11-LATENCY-BUDGET-5MS (22 Dec 2026): 5 ms CPU forward, prospective only.
    ("qdd-active-notch-thermal-simplex-policy", "1.1"): 0.005,
    ("chiplet-qdeim-thermal-pump-policy", "1.1"): 0.0025,
    ("chiplet-qdeim-thermal-pump-policy", "2.0"): 0.0025,
    ("rack-cdu-manifold-uqd-maldistribution", "1.1"): 0.0025,
    ("cross-roller-bearing-tilt-contact", "1.1"): 0.0025,
    ("package-warpage-tim-mechanics", "1.1"): 0.0025,
    ("cross-roller-bearing-tilt-contact", "1.2"): 0.0025,
    ("rack-cdu-manifold-uqd-maldistribution", "1.2"): 0.0025,
    ("two-phase-microchannel-boiling-coldplate", "1.0"): 0.0025,
    ("sic-power-inverter-electrothermal-busbar", "1.0"): 0.0025,
    ("cycloidal-gear-tooth-elastohydrodynamic-contact", "1.0"): 0.0025,
    ("bolted-flange-contact-fretting-mechanics", "1.0"): 0.0025,
    ("high-speed-centrifugal-refrigerant-impeller", "1.0"): 0.0025,
    ("dripless-quick-disconnect-poppet-cavitation", "1.0"): 0.0025,
    ("evtol-dclink-film-capacitor-ripple-thermal", "1.0"): 0.0025,
    ("evtol-dclink-film-capacitor-ripple-thermal", "1.1"): 0.0025,
    ("sintered-ag-sic-die-attach-delamination", "1.0"): 0.0025,
    ("thermo-elastic-wafer-chuck-and-laser-optics", "1.0"): 0.0025,
    ("two-phase-vapor-chamber-wick-spreader", "1.0"): 0.0025,
}


def registered_ceiling(challenge_id: str, version: str | None) -> float | None:
    """The version's directly registered ceiling (`CEILING_SECONDS_BY_VERSION`), or None when it has none."""
    return CEILING_SECONDS_BY_VERSION.get((challenge_id, version))


def ceiling_seconds(challenge_id: str, version: str | None = None) -> float:
    """The most seconds per design the speed gate allows for ``challenge_id`` (at ``version``): the version's directly
    registered ceiling when it has one, else its solver seconds / RATIO."""
    direct = registered_ceiling(challenge_id, version)
    if direct is not None:
        return direct
    return round(solver_seconds(challenge_id, version) / RATIO, 2)


def ceilings() -> dict[str, float]:
    return {
        challenge_id: ceiling_seconds(challenge_id)
        for challenge_id in SOLVER_SECONDS_PER_DESIGN
    }
