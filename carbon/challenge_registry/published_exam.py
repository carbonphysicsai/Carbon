"""What each launch Challenge's exam tests, as structured public fields
(OWNER-PUBLISH-WHAT-IS-TESTED-01; the Validator's exam-safety ruling,
codex-queue/reports/VALIDATOR_PUBLISH_WHAT_IS_TESTED_RULING_20261024.md).

One rule: publish what is measured and what passes; withhold where the exam's
cases are and how they were chosen. Every value below is copied from the
registered constant named in its `source`; `tests/cpu/test_published_exam.py`
re-reads those constants in code and fails when one differs, and its door test
fails when a served section is not on `ALLOWED_FIELDS` or a withheld item
appears. A value that is not registered is the words "not yet registered",
never a blank or a placeholder number.

This module is data only (standard library, no scoring import), so the miner
door carries no exam code. A version with no block here publishes one from the
file its exam registry row names (`exam_registry`, ``published``; see
`_add_registered_blocks`): the same sections, checked the same way.
"""

from __future__ import annotations

import copy
import functools
import hashlib
import json
import logging
from pathlib import Path

from carbon.challenge_kit import version_registry
from carbon.challenge_registry import exam_registry, speed_gate

SCHEMA = "carbon.published-exam.v1"
#: The block of a pool-graded version (design search over solved designs, no
#: solver at grade time). Older versions keep v1 byte for byte.
SCHEMA_POOL = "carbon.published-exam.v2"
NOT_REGISTERED = "not yet registered"

#: A version graded by menu D and headroom A (Motor 1.8; Cooling 1.8 once a cell is admitted) registers this ``kind``
#: in `_REGISTERED_POOL`. Its registered values are the menu, headroom, gate and total blocks of its pool-constants row,
#: and it publishes its own design-value and score text: no query budget, first step, honesty scale, A_gen scale or
#: variant (menu D replaces pick D; owner 11 Nov 19:12, OWNER-VARIANT-RULE-NULL-MENU-D-18-01). An entry without a
#: ``kind`` is a pick-D version and is published exactly as before.
MENU_HEADROOM = "menu_d_headroom_a"
#: A version scored by accuracy ALONE, in registered parts (``physics.total_rule`` "a_only", ``physics.parts``, its own
#: ``row_check``): no design half, so it publishes no ``design_search`` section, and its score, gates and how-tested lines
#: are its own. What each part holds, in plain words, is its file's; every number is its pool-constants row's.
ACCURACY_PARTS = "accuracy_parts"
#: The weights of the five ranked picks of a menu task (`carbon.scoring.menu_score.WEIGHTS`; a test holds them equal).
MENU_PICK_WEIGHTS = (0.4, 0.25, 0.15, 0.12, 0.08)

#: The Validator's allow-list: the only top-level sections the published block
#: may carry. A new section goes to the Validator before it is published
#: (default: withhold). The door test also scans every served value for the
#: withheld items (seeds, draw ids, ids of a particular exam, placement
#: internals).
ALLOWED_FIELDS = frozenset(
    {
        "schema",
        "scope",
        "scoring_version",
        "score",
        "minimums",
        "gates",
        "physics_laws",
        "design_value_scales",
        "limits",
        "uncertainty",
        "exam_shape",
        "population",
        "koth",
        "grade_statuses",
        "practice_vs_exam",
        "rotation",
        "design_search",
        "how_you_are_tested",
        "speed_gate",
    }
)

_SHARED_SOURCE = "carbon/scoring/dual_score.py, physics_half.py, critical_fidelity.py"

_SCORE_LEGS = [
    {
        "id": "A_acc",
        "measures": "accuracy of the model's outputs on the exam's cases",
    },
    {
        "id": "A_robust",
        "measures": "the same accuracy on the worse of two strata: cases nearer "
        "the main limit and cases further from it",
    },
    {
        "id": "A_law",
        "measures": "how far the model's outputs break the measured physics "
        "laws, as an equivalent normalised output error (the units of A_acc)",
    },
    {
        "id": "A_response",
        "measures": "how far the model's sensitivity to each input departs "
        "from the log-log slope fitted on public TRAIN, as an equivalent "
        "normalised output error (the units of A_acc)",
    },
    {
        "id": "V_pair",
        "measures": "share of design pairs ordered correctly, misordered pairs "
        "costing their true objective gap",
    },
    {
        "id": "V_feas",
        "measures": "1 / (1 + mean cost) of wrongly accepting an infeasible "
        "design or rejecting a feasible one",
    },
    {
        "id": "V_var",
        "measures": "how good the model's pick is for the base limit and for "
        "the limit shifted down and up by the nearby-variant shift",
    },
    {
        "id": "C",
        "measures": "how well the model predicts the decision margins of every "
        "candidate design, selected or not (1 / (1 + worst normalised error))",
    },
]


def _score(a_acc, extra=None):
    legs = [dict(leg) for leg in _SCORE_LEGS]
    legs[0] = {"id": "A_acc", "measures": a_acc}
    return {
        "formula": "TOTAL = 0.5 * A + 0.5 * D",
        "weights": {"A": 0.5, "D": 0.5},
        "rule": {
            "A": "A = mean(A_acc, A_robust, A_law, A_response)",
            "D": "D = min(V, C), V = mean(V_pair, V_feas, V_var); V of 0 stays "
            "0, and any critical cell the model leaves unpredicted gives no D",
            "decision": "a pick that is not verified feasible by the references "
            "gets D = 0",
        },
        "legs": legs,
        "nearby_variant_shift": {
            "value": 0.05,
            "unit": "fraction of the main limit (plus and minus 5 %)",
            "source": "carbon/scoring/critical_fidelity.py SHIFT",
        },
        "source": _SHARED_SOURCE + (extra or ""),
    }


_MINIMUMS = {
    "A": None,
    "D": None,
    "note": "No leg minimum is registered in the sealed pack; each batch takes "
    "its minimums from the baseline's own run on that batch, and a submission "
    "below a minimum is not eligible (equality passes).",
    "source": "each *_sealed_dual_pack.py, `minimum`: None",
}

_LAW_MARGIN = {
    "gross_violation_margin": NOT_REGISTERED,
    "note": "Laws marked measured count in A_law but are not yet gate margins.",
}

_KOTH = {
    "rule": "The best total wins. A challenger must beat the king by the "
    "registered margin; a tie keeps the king; the first king must beat "
    "Carbon's baseline by the margin.",
    "margin": NOT_REGISTERED,
    "note": "While no margin is registered, takeovers are paused.",
    "ladder_step": {"value": 0.02, "unit": "total", "source": "grade_feedback.py ETA"},
    "source": "carbon/challenge_validator/koth_public.py, bank_promotion.py, "
    "koth_rebuild_noise.json",
}

_GRADE = {
    "statuses": ["IMPROVED", "NO_IMPROVEMENT", "GATE_FAILED", "NOT_SCORED"],
    "reasons": [
        "LEG_MINIMUM_FAILED",
        "CANDIDATE_INVALID",
        "DECISION_INELIGIBLE",
        "FAILED_INFRA",
        "INDETERMINATE",
        "TIMED_OUT",
        "STOPPED_EARLY",
    ],
    "source": "carbon/scoring/grade_feedback.py STATUSES, REASONS",
}

_PRACTICE = (
    "Practice runs on the public bank, with public-seeded probes; its totals "
    "are not exam totals. The exam uses private cases."
)
_ROTATION = "Exams rotate at most every 90 days, with a weekly overfit check."
_POPULATION = (
    "Cases are drawn near the design limit, inside the published validity "
    "region, so that some designs pass and some fail."
)
#: The pool-graded exam (Validator spec POOL_GRADER_AND_PROOF_SUITE_SPEC_20261024,
#: OWNER-INVERSE-DESIGN-PROOF-01). Challenge-neutral
#: text only. Every constant the spec leaves to the owner (query budget, honesty
#: scale, A_gen scale and how A_gen enters A) is the words "not yet registered"
#: until the owner registers it with the grader module; nothing here is a number
#: the spec does not fix. The target and pool counts are the Validator-registered
#: ones (receipt on 3b2b3fcac).
_POOL_SOURCE = "codex-queue/reports/POOL_GRADER_AND_PROOF_SUITE_SPEC_20261024.md"


def pool_score(a_acc):
    """The score section of a pool-graded version (legs A and D as the spec fixes them)."""
    legs = [dict(leg) for leg in _SCORE_LEGS[:4]]
    legs[0] = {"id": "A_acc", "measures": a_acc}
    legs.append(
        {
            "id": "A_gen",
            "measures": "the same accuracy on a fixed slice of the extended "
            "validity region, with its own scale; the design search is never "
            "allowed to ask your model about those points",
        }
    )
    legs.append(
        {
            "id": "D_opt",
            "measures": "how well Carbon's fixed search designs with your "
            "model on hidden targets: 0 for a target whose pick is not "
            "feasible, otherwise closeness to the best known design times "
            "honesty",
        }
    )
    legs.append(
        {
            "id": "C",
            "measures": "how well the model predicts the decision margins of "
            "every candidate design it is asked about",
        }
    )
    return {
        "formula": "TOTAL = 0.5 * A + 0.5 * D",
        "weights": {"A": 0.5, "D": 0.5},
        "rule": {
            "A": "A = mean(A_acc, A_robust, A_law, A_response); how A_gen "
            "enters A is " + NOT_REGISTERED,
            "D": "D = min(mean of the per-target scores of a set, C); see "
            "design_search",
            "decision": "a pick that is not feasible by the known true "
            "outputs gets 0 for that target",
        },
        "legs": legs,
        "source": _POOL_SOURCE,
    }


_DESIGN_SEARCH = {
    "what": "Design value is inverse design: Carbon's own fixed optimizer "
    "(CMA-ES, deterministic for a given model) uses your model to find a "
    "design that meets each hidden target's limits. A target is one design "
    "problem: an objective to maximise or minimise, the registered limits "
    "and fixed conditions. Some targets are the base problem and some are "
    "variants of it inside the extended validity region.",
    "search": {
        "optimizer": "CMA-ES in the target's normalised design box; you "
        "cannot choose or change the search",
        "query_budget": NOT_REGISTERED,
        "step": "each proposal snaps to the nearest unqueried design of a set "
        "of already-solved designs; your model predicts that design's outputs",
        "internal_objective": "your model's predicted objective, with a "
        "penalty for predicted limit violations",
        "final_pick": "the best predicted-feasible design among those queried",
    },
    "truth": "The pick's true outputs are looked up, not solved: nothing is "
    "solved at grade time. Solved designs whose true margin is within the "
    "registered measurement uncertainty of a limit are left out, so every "
    "remaining design is clearly feasible or clearly infeasible.",
    "per_target_score": {
        "infeasible": 0,
        "feasible": "closeness * honesty",
        "closeness": "(objective of your pick - the median feasible objective) "
        "/ (the best known objective - the median feasible objective), "
        "clipped to 0..1, so a typical feasible design scores 0 and only "
        "near-best designs score well",
        "honesty": "exp(-e / s), where e is your model's uncertainty-normalised "
        "error at its pick; a model that steers the search with optimistic "
        "predictions loses here",
        "honesty_scale": NOT_REGISTERED,
    },
    "set_score": "The design score of a set is the mean over its targets.",
    "targets_and_pools": "6 targets per set, 2 sets; 100 solved designs per target",
    "deterministic": "The same model gives the same score, so the paired "
    "repeat check holds.",
    "disclosure": "You see the rounded total and a closed reason code, as "
    "before. Per-target values, picks and the solved designs stay private.",
    "source": _POOL_SOURCE,
}

_PRACTICE_POOL = (
    "Practice runs on the public bank and shows what it can of A, the gates "
    "and the minimums. It never touches the exam's hidden targets or its "
    "out-of-range questions, and a practice total is not an exam total."
)

#: "How you are tested": the plain-words page for a pool-graded version (owner,
#: 2026-10-25: "for out of range, robustness, and inverse design we just tell
#: them how it will be tested"). One list feeds the describe tool, the Launchpad
#: page and docs/MINING.md ("How you're tested"); a test holds the three equal.
#: Nothing hidden is named: not the targets, the extended region's bounds, the
#: limit shifts, the optimizer's starting points or seeds, or the solved designs.
#: The speed gate's ceiling per design, per Challenge: one registered module
#: (`speed_gate`), read by the grader, this block and the scoring-rules tool.
_SPEED_CEILING_SECONDS = speed_gate.ceilings()
SPEED_LINE = (
    "Your model must answer each design in at most 1/500 of the time the "
    "reference solver needs for one design. The time is measured on the "
    "validator's machine as the median time of single-design calls, each a "
    "separate call. Carbon first makes one untimed warm-up call on a public "
    "design, so the model's loading and compile are not timed. Failing it is a "
    "failed gate (speed), and no score."
)
HOW_TESTED_LINES = (
    (
        "score",
        "The grade",
        (
            "Your grade is 0.5 x A + 0.5 x D, from 0 to 1, higher is better. A is "
            "accuracy and physics. D is design value."
        ),
    ),
    (
        "inverse_design",
        "Inverse design",
        (
            "Design value is inverse design. Carbon's own fixed optimizer (CMA-ES) "
            "uses your model to search for designs that meet each hidden target's "
            "limits, within a fixed number of model queries, and picks one design "
            "from a set Carbon has already solved. A pick that does not meet the "
            "limits scores 0 for that target; otherwise it scores how close it is "
            "to the best known design, times how honest your model's prediction "
            "was at that pick. You cannot change the search. The query budget is "
            "not yet registered."
        ),
    ),
    (
        "optimizer",
        "The search, to copy",
        (
            "You may copy this search for your own practice; it never enters "
            "the grade. In each target, CMA-ES proposes points in the "
            "normalised design box and each proposal snaps to the nearest "
            "solved design not yet queried; your model predicts that design's "
            "outputs; designs are ranked first by whether they are predicted to "
            "meet the limits and then by the predicted objective. After the "
            "fixed number of queries the pick is the best predicted-feasible "
            "design among those queried, and its true outputs are looked up. A "
            "pick that is not feasible scores 0. Otherwise the target scores "
            "closeness times honesty, where closeness = (objective of the pick "
            "- median feasible objective) / (best known objective - median "
            "feasible objective), clipped to 0..1, and honesty = exp(-e / s), "
            "with e your model's uncertainty-normalised error at the pick. D is "
            "the mean over the targets, limited by C. The query budget, the "
            "step size and s are not yet registered."
        ),
    ),
    (
        "variants",
        "Tighter and looser limits",
        (
            "Some targets are tighter or looser versions of the base problem: the "
            "same design question with its limits moved. A model that only works "
            "for the base limits loses there. How far the limits move is not "
            "published."
        ),
    ),
    (
        "out_of_range",
        "Outside the training range",
        (
            "Some exam questions lie just outside the range your training data "
            "covers. They count: accuracy there, inverse-design picks there, and "
            "the physics gates there. How far that range extends, and where its "
            "questions are, is not published."
        ),
    ),
    (
        "gates",
        "Physics gates",
        (
            "The physics gates that check a single answer run on every answer "
            "your model gives, inside and outside the range. Failing any gate "
            "means no score at all, however good the rest. You are told which "
            "gate failed, never which design. The in-range accuracy gate is checked "
            "per hidden in-range class and per output, and one invalid answer fails "
            "that class. When it fails, the grade names each failing output and why: "
            "over the limit, or an invalid answer. It never shows the error values, "
            "the class or the cases."
        ),
    ),
    ("speed", "Speed", SPEED_LINE),
    (
        "minimums",
        "Minimums",
        (
            "Each score part also has a minimum, set from Carbon's own baseline on "
            "the exam. A part below its minimum makes the submission not eligible, "
            "and the part is named. Until a version's minimums are registered, the "
            "page says minimums are not yet set."
        ),
    ),
    (
        "practice",
        "Practice",
        (
            "Practice runs on the public bank and shows what it can of A, the "
            "gates and the minimums. It never touches the exam's hidden targets or "
            "its out-of-range questions, and a practice total is not an exam total."
        ),
    ),
)


#: The owner constants a pool version has registered, copied from
#: `scripts/validator_host_classes/pool_constants.json` (a test holds the two equal). A version
#: absent here keeps the words "not yet registered". Motor 1.5:
#: OWNER-MOTOR-SHEET-AND-F02-EXPONENT-01 (owner "1 and a", 2026-10-26). The A_gen
#: scales are 0.03 x the TRAIN spread of each output, which is public TRAIN data;
#: no target, pool, region bound or seed is named. Cooling 1.6, F08 1.7 and F02 2.5 take Motor 1.5's row,
#: PROVISIONAL and testnet only (OWNER-POOL-CONSTANTS-PROVISIONAL-01), each with its own A_gen scales (0.03 x its TRAIN spread).
#: F08 1.7's query budget is 80, not 60 (OWNER-F08-17-QUERY-BUDGET-80-01, provisional).
_REGISTERED_POOL = {
    ("electric-motor-magnetics", "1.5"): {
        "query_budget": 60,
        "initial_step": 0.25,
        "honesty_scale": 1.0,
        "honesty_reduction": "max",
        "a_multiplier": 3.0,
        "a_gen_rule": "mean",
        "a_gen_scales": {
            "mean_torque_nm": 0.07433812816092869,
            "ripple_fraction": 0.08677790679238961,
        },
        "c_rule": "min",
        "source": "scripts/validator_host_classes/pool_constants.json (OWNER-MOTOR-SHEET-AND-F02-EXPONENT-01)",
    },
    ("chip-cold-plate", "1.6"): {
        "query_budget": 60,
        "initial_step": 0.25,
        "honesty_scale": 1.0,
        "honesty_reduction": "max",
        "a_multiplier": 3.0,
        "a_gen_rule": "mean",
        "a_gen_scales": {
            "die_peak_c": 0.41420407077591903,
            "hydraulic_w": 0.00608371529422243,
        },
        "c_rule": "min",
        "source": "scripts/validator_host_classes/pool_constants.json (OWNER-POOL-CONSTANTS-PROVISIONAL-01: PROVISIONAL, testnet only)",
    },
    ("f08-ribbed-bracket", "1.7"): {
        "query_budget": 80,
        "initial_step": 0.25,
        "honesty_scale": 1.0,
        "honesty_reduction": "max",
        "a_multiplier": 3.0,
        "a_gen_rule": "mean",
        "a_gen_scales": {
            "static_tip_mm_per_n": 0.00012582924841297258,
            "worst_dynamic_mm_per_n": 0.012185592047152595,
            "cad_mass_kg": 0.0025458163971437196,
        },
        "c_rule": "min",
        "source": "scripts/validator_host_classes/pool_constants.json (OWNER-POOL-CONSTANTS-PROVISIONAL-01: PROVISIONAL, testnet only; query budget 80: OWNER-F08-17-QUERY-BUDGET-80-01)",
    },
    ("f02", "2.5"): {
        "query_budget": 60,
        "initial_step": 0.25,
        "honesty_scale": 1.0,
        "honesty_reduction": "max",
        "a_multiplier": 3.0,
        "a_gen_rule": "mean",
        "a_gen_scales": {
            "peak_top_c": 0.5011239631533212,
            "extra_energy_j": 15.071498436712524,
        },
        "c_rule": "min",
        "source": "scripts/validator_host_classes/pool_constants.json (OWNER-POOL-CONSTANTS-PROVISIONAL-01: PROVISIONAL, testnet only)",
    },
}


#: Motor 1.8's published registration (kind `MENU_HEADROOM`), copied from its pool-constants row (a test holds them
#: equal). It enters `_REGISTERED_POOL`, flipping the version from RESERVED to offered, only in the change that fills
#: the row's last HUMAN_INPUT leaf (`test_only_a_fully_registered_version_publishes_numbers`). Gate thresholds: the
#: measured classical bar, re-registered lower only, never raised (row's provisional.gate_threshold_label).
MOTOR_18_REGISTRATION = {
    "kind": MENU_HEADROOM,
    "d": {
        "rule": "menu",
        "tasks_per_epoch": 3,
        "aggregate": "mean",
        "rotation_days": 7,
    },
    "a": {
        "scoring": "headroom",
        "skill_form": "log",
        "h_min": 4,
        "h_lo": 2.5,
        "n_min": 12,
    },
    "gate": {
        "statistic": "p90",
        "threshold_u": {
            "mean_torque_nm": 26.79,
            "ripple_pk_pk_nm": 11.44,
            "back_emf_open_circuit": 73.01390113743528,
        },
    },
    "total": {"rule": "half_a_half_d", "ad_split": 0.5},
    "c_rule": "min",
    "source": "scripts/validator_host_classes/pool_constants.json (owner sheet rev 10, 10 Nov; menu D, owner 7 Nov; "
    "OWNER-VARIANT-RULE-NULL-MENU-D-18-01; PROVISIONAL, testnet)",
}


#: The flip (commit R, 12 Nov): the Motor 1.8 row has no HUMAN_INPUT left, so it is registered and offered.
_REGISTERED_POOL[("electric-motor-magnetics", "1.8")] = MOTOR_18_REGISTRATION


def registered_pool(challenge_id, version):
    """The registered owner constants of a pool version, or None."""
    own = _REGISTERED_POOL.get((challenge_id, version))
    return None if own is None else copy.deepcopy(own)


def _registered_text(own):
    if _is_menu_headroom(own):
        return " ".join((_gate_text(own), _a_text(own), _d_text(own)))
    scales = ", ".join(
        f"{name} {value:.4f}" for name, value in own["a_gen_scales"].items()
    )
    return (
        f"The search asks the model {own['query_budget']} times per target, from "
        f"a first step of {own['initial_step']:g} of the normalised design box. "
        f"Honesty is exp(-e / s) with s = {own['honesty_scale']:g}, and e is the "
        "largest uncertainty-normalised error over the outputs at the pick. Each "
        "of the four accuracy parts of A is tightened as 1 / (1 + "
        f"{own['a_multiplier']:g} x) of its normalised error x. A_gen is scored "
        "the same way on its own slice with a scale of 0.03 x the training "
        f"spread of each output ({scales}), and the final A is the mean of A and "
        "A_gen. D is limited by C: it is the smaller of the two."
    )


def _with_registered_design_search(base, own):
    search = copy.deepcopy(base)
    search["search"]["query_budget"] = own["query_budget"]
    search["search"]["initial_step"] = own["initial_step"]
    per_target = search["per_target_score"]
    per_target["honesty_scale"] = own["honesty_scale"]
    per_target["honesty"] += " (e is the largest of the per-output errors at the pick)"
    search["source"] = own["source"]
    return search


def _with_registered_score(score, own):
    score = copy.deepcopy(score)
    score["rule"]["A"] = (
        "A = mean(A_acc, A_robust, A_law, A_response), each tightened as "
        f"1 / (1 + {own['a_multiplier']:g} x); the final A is the mean of that A "
        "and A_gen"
    )
    return score


_MENU_HEADROOM_SOURCE = (
    "carbon/scoring/pool_menu.py, menu_score.py, pool_exam.py and its headroom scorer; "
    "scripts/validator_host_classes/pool_constants.json"
)


def _is_menu_headroom(own):
    return own is not None and own.get("kind") == MENU_HEADROOM


def _gate_text(own):
    gate = own["gate"]
    limit = gate["threshold_u"]
    limits = (
        ", ".join(f"{name} {value:.4g} U" for name, value in limit.items())
        if type(limit) is dict
        else f"{limit:.4g} U"
    )
    return (
        f"In-range accuracy is a gate, never points: on Carbon's hidden in-range cases, the {gate['statistic']} of your "
        "model's error in units of the reference's uncertainty U must be at most the registered threshold for every "
        f"output ({limits}). Failing it, or any other mandatory gate, gives no score."
    )


def _a_text(own):
    a = own["a"]
    return (
        "A is accuracy beyond the training data, scored only in the admitted cells: (class of hidden out-of-range "
        "cases, output) pairs where Carbon's own classical fits are measurably weak: the best classical method's "
        f"error A_c there is at least {a['h_min']:g} U (and at least {a['h_lo']:g} U at its lower confidence bound), on "
        f"at least {a['n_min']} cases. In each cell E is the geometric mean of "
        "your model's |err| / U, each case floored at 1 U, and A_c the best classical method's E. The cell scores "
        "ln(A_c / E) / ln(A_c), clipped to 0..1: 0 = no better than the best classical fit, 1 = the reference's own "
        "accuracy. A is the mean over the cells, each family weighted equally."
    )


#: The menu keys `_d_text` is true for. A key outside them (``ranking``, ``d_form``, ``k``, ``limit_band``) changes how D is
#: scored, so its row is refused until the same change writes its sentence.
_DESCRIBED_MENU = frozenset(
    {
        "records_sha256",
        "epoch",
        "aggregate",
        "rotation_days",
        "rowcheck",
        "min_tasks_exception",
        "tasks_per_epoch",
    }
)
#: The physics keys `_a_text`, `_gate_text` and the score section are true for, the same way: a row with typed outputs or
#: report-only outputs or cells is refused until the same change writes its sentence.
_DESCRIBED_PHYSICS = frozenset(
    {
        "cells_sha256",
        "gate_statistic",
        "gate_threshold",
        "gate_cases",
        "enters",
        "ad_split",
        "total_rule",
        "scoring",
        "skill_form",
        "h_min",
        "h_lo",
        "n_min",
        "target_kind",
        "in_range_cases_sha256",
        "region_sha256",
    }
)


def _d_text(own):
    d = own["d"]
    weights = ", ".join(f"{w:g}" for w in MENU_PICK_WEIGHTS)
    tasks = (
        "Every one of Carbon's registered design tasks is scored"
        if d["tasks_per_epoch"] is None
        else f"Carbon draws, in secret, {d['tasks_per_epoch']} of its registered design tasks"
    )
    return (
        f"D is design value on a menu of solved designs. {tasks}; "
        "each task is a large set of designs whose true outputs Carbon has solved. Your "
        "model predicts every design once, never knowing which ones count, and must answer each the same way "
        "whatever else is in the batch (otherwise D = 0). The designs are ranked by your predictions against the "
        "task's limits, and your top five picks are looked up in the truths: a pick that is truly infeasible scores "
        f"0, and the five are weighted {weights}. A task scores 0 at the better of Carbon's classical methods and a "
        "random pick, and 1 at the best five any model could pick from that sample. D is the "
        f"{d['aggregate']} over those tasks, capped by C: D = min(menu D, C). Every grade uses the same draw."
    )


def _menu_headroom_design_search(own):
    menu = {
        "tasks_per_epoch": own["d"]["tasks_per_epoch"],
        "aggregate": own["d"]["aggregate"],
        "pick_weights": list(MENU_PICK_WEIGHTS),
    }
    if menu["tasks_per_epoch"] is None:
        del menu["tasks_per_epoch"]  # every task, as the grader's own record states it
    return {
        "what": _d_text(own),
        "menu": menu,
        "deterministic": "The same model gives the same score within an epoch, so the paired repeat check holds.",
        "disclosure": "You see the rounded total and a closed reason code. The tasks, their limits and optima, the "
        "drawn menu, your picks and the solved designs stay private.",
        "source": own["source"],
    }


def _menu_headroom_score(score, own):
    score = copy.deepcopy(score)
    total = own["total"]
    score["formula"] = (
        f"TOTAL = {total['ad_split']:g} * A + {1 - total['ad_split']:g} * D"
    )
    score["weights"] = {"A": total["ad_split"], "D": 1 - total["ad_split"]}
    score["rule"] = {
        "A": _a_text(own),
        "D": "D = min(menu D, C); see design_search",
        "gate": _gate_text(own),
    }
    score["legs"] = [
        {
            "id": "A_headroom",
            "measures": "accuracy in the admitted out-of-range cells, against the best classical fit",
        },
        {
            "id": "D_menu",
            "measures": "the value of your model's top five picks on the secret design tasks",
        },
        next(dict(leg) for leg in _SCORE_LEGS if leg["id"] == "C"),
    ]
    score["source"] = _MENU_HEADROOM_SOURCE
    return score


#: The crown rows (`challenge_validator.crown_official`): a version whose row says ``"score": "A"`` is ranked by its accuracy
#: alone, and its published text says so. Read here as data, so the miner door carries no validator code.
_CROWN_ROWS = (
    Path(__file__).resolve().parents[2]
    / "scripts"
    / "validator_host_classes"
    / "crown_official_score.json"
)
#: The crown row keys that never change which number ranks: a confirmation block (CROWN-CONFIRMATION-SET), a records
#: key (owner retained-records line), the registered first-crown floor (`crown_official.BASELINE_FLOOR`) and the
#: registered minimum total to hold a crown (`crown_official.MINIMUM_TOTAL`), the confirmation floor and its floor members,
#: and a testnet stand-in floor: exactly `crown_official.ROW_EXTRAS` (a test holds the two equal).
_ROW_EXTRAS = frozenset(
    {
        "confirmation",
        "records",
        "baseline_floor",
        "minimum_total",
        "confirmation_floor",
        "floor_members",
        "floor_members_ruled_out",
        "testnet_standin_floor",
    }
)


def _crown_versions(rows):
    """The crown rows as this door reads them: a testnet stand-in row only on an explicitly testnet door
    (`standin_rows.crown_versions`, Lead 16966); a refused one states nothing here.
    """
    from carbon.challenge_kit import standin_rows

    return standin_rows.crown_versions(rows)


@functools.lru_cache(maxsize=4)
def _accuracy_ranked(path):
    """The ``"<id> <version>"`` names ranked by accuracy. Read once: a row lands with a restart, as the crown rule itself."""
    try:
        rows = _crown_versions(json.loads(Path(path).read_bytes())["versions"])
        # exactly the rule's own shape: a row the receiver refuses states nothing new here
        return frozenset(
            name
            for name, row in rows.items()
            # a confirmation block (CROWN-CONFIRMATION-SET) changes which crowns hold, and a records key what custody
            # keeps beside a grade (owner retained-records line), never which number ranks
            if set(row) - _ROW_EXTRAS == {"margin", "score"} and row["score"] == "A"
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return frozenset()


@functools.lru_cache(maxsize=4)
def _confirmed_rows(path):
    """``{"<id> <version>": margin}`` of the crown rows under the owner's confirmation line (CROWN-CONFIRMATION-SET): a
    row the receiver itself would refuse states nothing here. Read once, as `_accuracy_ranked`.
    """
    shapes = ({"margin"}, {"margin", "score"})
    try:
        rows = _crown_versions(json.loads(Path(path).read_bytes())["versions"])
        return {
            name: float(row["margin"])
            for name, row in rows.items()
            if "confirmation" in row
            and set(row) - _ROW_EXTRAS in shapes
            and type(row["margin"]) in (int, float)
            and not isinstance(row["margin"], bool)
            and 0 <= row["margin"] < 1
        }
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


_KOTH_CONFIRMED_NOTE = (
    "A challenger takes the crown on its official grade only if it beats the king by this margin; the crown then holds "
    "only once Carbon's hidden confirmation set confirms it, and a tie there does not confirm."
)


def koth(challenge_id, version):
    """The version's king-of-the-hill section: its registered crown margin and the confirmation rule when its crown row
    is under the owner's confirmation line (miner-ux 8683 X3), else the shared text, byte for byte.
    """
    margin = _confirmed_rows(_CROWN_ROWS).get(f"{challenge_id} {version}")
    if margin is None:
        return _KOTH
    return {
        **_KOTH,
        "margin": margin,
        "note": _KOTH_CONFIRMED_NOTE,
        "source": _KOTH["source"] + ", crown_official.py, crown_official_score.json",
    }


def ranked_by_accuracy(challenge_id, version):
    """Whether the version's crown row names its accuracy as the number that ranks it."""
    return f"{challenge_id} {version}" in _accuracy_ranked(_CROWN_ROWS)


_RANKED_TOTAL = (
    "The score is A alone: design value is not counted. A grade is ranked only when its result shows that your model answers "
    "each design the same way whatever else is in the batch."
)
_RANKED_PRACTICE = " The practice total still holds a design value part, which the exam does not count."


def _ranked_score(score, own):
    """A menu-headroom version's score section while its crown row ranks it by accuracy."""
    return {
        "formula": "TOTAL = A",
        "weights": {"A": 1.0},
        "rule": {"A": _a_text(own), "gate": _gate_text(own), "total": _RANKED_TOTAL},
        "legs": [dict(leg) for leg in score["legs"] if leg["id"] == "A_headroom"],
        "source": "carbon/scoring/; scripts/validator_host_classes/pool_constants.json, crown_official_score.json",
    }


def _ranked_lines(own):
    """Its how-tested lines in place of the shared ones (None: the line is not its)."""
    return {
        "score": (
            "The grade",
            "Your grade is A, accuracy and physics, from 0 to 1, higher is better. "
            + _RANKED_TOTAL,
        ),
        "inverse_design": None,
        "optimizer": (
            "Accuracy beyond the training data",
            _a_text(own) + " " + _gate_text(own),
        ),
        "variants": None,
        "out_of_range": (
            "Outside the training range",
            (
                "Some exam questions lie just outside the range your training data covers. They count: accuracy there, and "
                "the physics gates there. How far that range extends, and where its questions are, is not published."
            ),
        ),
        "practice": ("Practice", _PRACTICE_POOL + _RANKED_PRACTICE),
    }


#: The how-tested lines a menu-D + headroom version states in place of the pick-D ones (none of its tasks has a
#: variant limit: no variant rule is registered).
def _menu_headroom_lines(own):
    return {
        "inverse_design": ("Design value", _d_text(own)),
        "optimizer": (
            "Accuracy beyond the training data",
            _a_text(own) + " " + _gate_text(own),
        ),
        "variants": None,
    }


_ROW_INDEPENDENCE = (
    "your model answers each case the same way whatever else is in the batch: part of the answers is asked for again in a "
    "fresh run, and a difference beyond the registered tolerance fails the whole submission"
)


_IN_RANGE_ACCURACY = (
    "on Carbon's hidden in-range cases your model's error stays within the registered threshold for every output, class by "
    "class; it is a gate, never points"
)
#: The gates the grader adds for this kind, under its own names: a version's file may not name them.
_PARTS_GATES = frozenset({"row_independence", "in_range_accuracy"})
#: The blocks and the physics keys this text describes (the blocks are the only ones the grader's parser takes for such a
#: version). A row with any other key is refused: a rule that changes the score (unequal weights, say) is never published as
#: if it were not there. Whoever adds the key adds its sentence.
#: A row's ``confirmation`` (its hidden confirmation sets) is published only as the crown rule, never itself.
#: Its ``decision`` (the sealed decision sets, owner DECISION-SET-SEALED) is never scored, shown or published.
_PARTS_ROW = frozenset(
    {
        "optimizer",
        "physics",
        "pool_only",
        "row_check",
        "provisional",
        "fit_breaker",
        "confirmation",
        "decision",
        # the sealed multi-row law gate documents' pins (`pool_version.registered_gates`): never published themselves;
        # the laws they grade are the parts file's ``gates`` entries
        "gates",
    }
)
_PARTS_PHYSICS = frozenset(
    {
        "cells_sha256",
        "gate_statistic",
        "gate_threshold",
        "gate_cases",
        "enters",
        "ad_split",
        "total_rule",
        "scoring",
        "skill_form",
        "h_min",
        "h_lo",
        "n_min",
        "parts",
        "target_kind",
    }
)
_PARTS_PHYSICS_OPTIONAL = frozenset(
    {
        "in_range_cases_sha256",
        "region_sha256",
        "report_only_outputs",
        "report_only_cells",
        "row_cap_u",
        "typed_outputs",
        "floor_u",
        "admission_tests",
        "cell_error",
        "cell_low",
        "anchor_floor_u",
    }
)


def _is_accuracy_parts(own):
    return own is not None and own.get("kind") == ACCURACY_PARTS


def _parts_text(own, words):
    named = "; ".join(f"{part}: {words[part]}" for part in own["parts"])
    return (
        f"Your grade is accuracy alone: TOTAL = A, from 0 to 1, higher is better. A is the mean of {len(own['parts'])} "
        f"parts with equal weight, each on its own hidden cases, and a case counts in only one part. {named}. A part with "
        "too few admitted designs is refused by name: the exam does not run without it. There is no design half. Learning "
        "gain and stated error ranges are never scored."
    )


def _cells_text(own):
    a = own["a"]
    admitted = (
        "A part is scored only in its admitted cells: (class of hidden cases, output) pairs where Carbon's own classical "
        "fits are measurably weak: the best classical method's error A_c there is at least "
        f"{a['h_min']:g} U (and at least {a['h_lo']:g} U at its lower confidence bound), on at least {a['n_min']} cases."
        if "anchor_floor_u" not in a
        # owner COOLING11-FIX-ZERO-AND-SCORE-SAME-CELLS: every cell with valid reference answers and enough cases
        else "A part is scored in its admitted cells: every (class of hidden cases, output) pair whose reference "
        f"answers are valid, on at least {a['n_min']} cases. A_c is the zero line's error there (the best of the "
        f"registered baselines), counted as at least {a['anchor_floor_u']:g} U."
    )
    text = (
        admitted
        + " U is the reference's own uncertainty. In each cell E is the "
        + ("arithmetic" if a.get("cell_error") == "arithmetic" else "geometric")
        + " mean of your model's |err| / U, each case "
        f"floored at {a.get('floor_u', 1):g} U"
        + (" and counted as at most a registered cap" if own["row_cap"] else "")
        + f". The cell scores {_skill_text(a)}, clipped to {a.get('cell_low', 0):g}..1: 0 = no better than the best "
        "classical fit, "
        + (
            f"1 = an error of {a['floor_u']:g} U."
            if "floor_u" in a
            else "1 = the reference's own accuracy."
        )
        + (
            " A cell below 0 is worse than the best classical fit and lowers its part."
            if "cell_low" in a
            else ""
        )
        + " A part's score is the mean of its admitted cells."
        + (" The exam TOTAL is never below 0." if "cell_low" in a else "")
    )
    if own["typed_outputs"]:
        text += (
            f" These outputs can be a state instead of a number: {', '.join(own['typed_outputs'])}. Each is scored in two "
            "ways, whether the state is right and the value where there is one."
        )
    if own["report_only_outputs"]:
        text += f" Recorded, never scored or gated: {', '.join(own['report_only_outputs'])}."
    summary = own.get(PARTS_SUMMARY, {})
    for part in own["parts"]:
        lines = [
            f"{words}: {', '.join(summary[part][key])}."
            for key, words in _SUMMARY_WORDS
            if summary.get(part, {}).get(key)
        ]
        if lines:
            text += f" {part[:1].upper() + part[1:]} part. " + " ".join(lines)
    return text


#: The card lines of the per-part lists (model-eval Q5), worded exactly as v2 12509 allowed them: no count, no share word
#: (most, few, half) and never which cases.
_SUMMARY_WORDS = (
    ("report_only_outputs", "Recorded, never scored in this part"),
    ("report_only_in_some_cases", "Recorded, not scored in some cases of this part"),
)

_SKILL_TEXT = {
    "log": "ln(A_c / E) / ln(A_c)",
    "linear": "(A_c - E) / (A_c - 1)",
}
#: The same forms with a registered cell floor F (the physics rule's `floor_u`).
_FLOOR_SKILL_TEXT = {
    "log": "ln(A_c / E) / ln(A_c / {floor:g})",
    "linear": "(A_c - E) / (A_c - {floor:g})",
}


def _skill_text(a):
    """The cell score's formula: `_SKILL_TEXT` as before, or with the registered floor."""
    if "floor_u" not in a:
        return _SKILL_TEXT[a["skill_form"]]
    return _FLOOR_SKILL_TEXT[a["skill_form"]].format(floor=a["floor_u"])


def _accuracy_parts_score(own, words):
    parts = own["parts"]
    return {
        "formula": "TOTAL = A",
        "weights": {"A": 1.0},
        "rule": {
            "A": _parts_text(own, words) + " " + _cells_text(own),
            "gate": _gate_text(own),
        },
        "legs": [
            {"id": part, "weight": f"1/{len(parts)}", "measures": words[part]}
            for part in parts
        ],
        # the grader's own files, by folder: no module that reads the grade's custody record is named outside it
        "source": "carbon/scoring/; scripts/validator_host_classes/pool_constants.json",
    }


def _accuracy_parts_lines(own, words):
    """The how-tested lines of an accuracy-parts version in place of the shared ones (None: the line is not its)."""
    return {
        "score": ("The grade", _parts_text(own, words)),
        "inverse_design": None,
        "optimizer": ("How a part is scored", _cells_text(own)),
        "variants": None,
        "out_of_range": (
            "Hidden cases",
            (
                "Where the hidden cases are and how they were chosen is not published. The classes, the cases and your "
                "answers to them stay private."
            ),
        ),
        "gates": (
            "Gates",
            _gate_text(own)
            + " The physics gates run on every answer your model gives. Row independence: "
            + _ROW_INDEPENDENCE
            + ". Failing any gate means no score at all, however good the rest. You are told which gate failed, never which "
            "case. When the in-range accuracy gate fails, the grade names each failing output and why: over the limit, or an "
            "invalid answer. It never shows the error values, the class or the cases.",
        ),
        "minimums": None,
        "practice": (
            "Practice",
            _PRACTICE_PARTS,
        ),
    }


_PRACTICE_PARTS = (
    "Practice runs on the public bank and shows what it can of accuracy and the gates. It never touches the exam's hidden "
    "cases, and a practice total is not an exam total."
)
#: The same words for the practice document itself (`practice_dual.accuracy_alone`).
PRACTICE_PARTS = _PRACTICE_PARTS
_POPULATION_PARTS = (
    "The hidden cases are drawn privately, in the parts named under score, inside the registered validity region of each "
    "part. Where they are and how they were chosen is not published."
)


def how_you_are_tested(challenge_id, version=None):
    """The "How you are tested" lines of a pool-graded version of
    ``challenge_id``: id, title and text each; the speed line also names this
    Challenge's ceiling per design."""
    ceiling = speed_gate.ceiling_seconds(challenge_id, version)
    registered = registered_pool(challenge_id, version)
    menu_lines, ranked = {}, False
    if _is_accuracy_parts(registered):
        menu_lines = _accuracy_parts_lines(
            registered, _PART_WORDS[(challenge_id, version)]
        )
    elif _is_menu_headroom(registered):
        ranked = ranked_by_accuracy(challenge_id, version)
        menu_lines = (_ranked_lines if ranked else _menu_headroom_lines)(registered)
    lines = []
    for line_id, title, text in HOW_TESTED_LINES:
        if line_id in menu_lines:
            if menu_lines[line_id] is None:
                continue
            title, text = menu_lines[line_id]
            lines.append({"id": line_id, "title": title, "text": text})
            continue
        if line_id == "speed" and speed_gate.registered_ceiling(challenge_id, version):
            # a ceiling registered directly (owner JOINT-SPEED-CAP-3S3) is not 1/500 of the solver time: say the value
            text = (
                f"Your model must answer each design in at most {ceiling} s, "
                "the ceiling registered for this "
                "version." + text[text.index(". ") + 1 :]
            )
        elif line_id == "speed":
            text = text + f" The ceiling for this Challenge is {ceiling} s per design."
        if registered is not None and line_id == "inverse_design":
            text = text.replace(
                "The query budget is not yet registered.",
                f"The query budget is {registered['query_budget']}.",
            )
        if registered is not None and line_id == "optimizer":
            text = text.replace(
                "The query budget, the step size and s are not yet registered.",
                f"The query budget is {registered['query_budget']}, the first step "
                f"{registered['initial_step']:g} and s {registered['honesty_scale']:g}.",
            )
        lines.append({"id": line_id, "title": title, "text": text})
    if registered is not None and not _is_accuracy_parts(registered):
        lines.append(
            {
                "id": "registered_values",
                "title": "This version's registered values",
                "text": (
                    _a_text(registered) + " " + _gate_text(registered)
                    if ranked
                    else _registered_text(registered)
                ),
            }
        )
    return lines


_SPAN_STEP = {
    "step": {
        "value": "0.005 to 0.015",
        "unit": "fraction of each input's span",
        "source": "carbon/scoring/probe_design.py DELTA_RANGE",
    },
    "base_points": {"value": 4, "source": "each *_sealed_pack.py PROBE_BASES"},
    "note": "Probes are extra rows the model also predicts; they are random "
    "points inside the published validity region.",
}


def _probes(rows, rows_source):
    return {**_SPAN_STEP, "rows": {"value": rows, "source": rows_source}}


def _gate(gate_id, passes_when, value=None):
    return {"id": gate_id, "passes_when": passes_when, "value": value}


_F08 = {
    "scope": "f08-ribbed-bracket 1.5",
    "scoring_version": "f08-dual-sealed-grid-8x1-v2",
    "score": _score(
        "1 / (1 + loss) with loss the worst of the seven targets' mean "
        "normalised error over the 8 geometries and the worst geometry's mean "
        "error (normalised by the TRAIN population spread)",
        ", f08_dual_measurement.py",
    ),
    "minimums": _MINIMUMS,
    "gates": [
        _gate(
            "finite_native_summary",
            "the graded rows and both repeats are finite and non-negative, and "
            "the three peak frequencies lie in the band",
            {"frequency_band_hz": [80, 600]},
        ),
        _gate(
            "paired_repeat",
            "the graded run and the two fresh repeats are identical, per case",
            {"rule": "exact_equality"},
        ),
        _gate(
            "complete_accepted_reference",
            "the exam's references are complete and accepted",
        ),
        _gate(
            "verified_pick_feasible",
            "the model's pick is feasible by the references; otherwise D = 0",
            {
                "mass_kg_max": 0.45,
                "static_tip_mm_per_n_max": 0.03,
                "dynamic_tip_mm_per_n_max": 0.15,
            },
        ),
        _gate(
            "physics_laws",
            "no gated law is violated, no sign law fails, and the probe "
            "predictions are usable",
        ),
    ],
    "physics_laws": {
        "gated": [
            _gate(
                "peak_not_below_static",
                "the peak dynamic compliance is at least the static compliance "
                "at every damping level",
                {"unit": "mm/N"},
            ),
            _gate(
                "peaks_ordered_by_damping",
                "the peak at zeta 0.005 is at least the peak at 0.01, which is "
                "at least the peak at 0.02",
                {"unit": "mm/N"},
            ),
        ],
        "measured": [
            (
                "damping_scaling_005_010 (peak at 0.005 = 2 x peak at 0.01, the "
                "1/zeta peak scaling)"
            ),
            "damping_scaling_010_020 (peak at 0.01 = 2 x peak at 0.02)",
            "frequency_independence_005_010 (peak frequency at 0.005 = at 0.01)",
            "frequency_independence_010_020 (peak frequency at 0.01 = at 0.02)",
        ],
        "sign_laws": [
            (
                "static tip compliance rises with length and falls with width, "
                "thickness, rib height and rib thickness"
            ),
            "peak frequency falls with length and rises with rib height",
        ],
        **_LAW_MARGIN,
        "source": "carbon/scoring/f08_physics.py",
    },
    "design_value_scales": {
        "static_margin": {"value": 0.003, "unit": "mm/N"},
        "dynamic_margin": {"value": 0.015, "unit": "mm/N"},
        "resonance": {"value": 10.0, "unit": "Hz"},
        "objective_D_scale": {"value": 0.01, "unit": "mm/N"},
        "source": "carbon/scoring/f08_critical.py, f08_dual_pack.py",
    },
    "limits": {
        "mass_kg_max": 0.45,
        "static_tip_mm_per_n_max": 0.03,
        "dynamic_tip_mm_per_n_max": 0.15,
        "inputs_mm": {
            "length": [180, 260],
            "width": [60, 100],
            "thickness": [4, 8],
            "rib_height": [8, 16],
            "rib_thickness": [3, 5],
            "relief_length": [20, 60],
        },
        "damping_ratios": [0.005, 0.01, 0.02],
        "source": "carbon/challenge_kit/physical_pack.py, "
        "carbon/challenge_pipeline/structures_readiness.py",
    },
    "uncertainty": {
        "static_tip_mm_per_n": 6.7e-07,
        "worst_dynamic_mm_per_n": 3.9e-05,
        "mass": NOT_REGISTERED,
        "source": "f08-reference-uncertainty.json (physical_pack.py)",
    },
    "exam_shape": {
        "cells": 8,
        "designs": 8,
        "conditions": 1,
        "probes": _probes(52, "f08_sealed_pack.py"),
    },
}

_F02 = {
    "scope": "f02 2.4",
    "scoring_version": "f02-dual-sealed-grid-8x1-v2",
    "score": _score(
        "1 / (1 + loss) with loss the worst of the mean peak-temperature error "
        "over the 8 cases, the near-limit block's mean error and the maximum "
        "error (each error is |prediction - reference| / TRAIN peak spread, "
        "6.701 degC)",
        ", private_evaluation_source.py, f02_train.py",
    ),
    "minimums": _MINIMUMS,
    "gates": [
        _gate("finite_peak", "every predicted peak is a finite number"),
        _gate(
            "paired_repeat",
            "both fresh repeats equal the graded outputs exactly, per case",
            {"tolerance_ulp": 0},
        ),
        _gate(
            "reference_acceptance",
            "the exam holds only accepted references that were compared "
            "across solver rungs",
        ),
        _gate(
            "verified_pick",
            "the model's pick is feasible by the references",
            {"peak_top_c_max": 95.0},
        ),
        _gate(
            "physics_laws",
            "no gated law is violated, no sign law fails, and the probe "
            "predictions are usable",
        ),
    ],
    "physics_laws": {
        "gated": [
            _gate(
                "peak_not_below_initial",
                "every predicted peak is at least the initial temperature",
                {"initial_c": 40.0, "unit": "degC"},
            )
        ],
        "measured": ["affine_in_power (the peak is affine in power at fixed on-time)"],
        "sign_laws": [
            (
                "the temperature rise over the initial rises with peak power and "
                "with on-time"
            ),
        ],
        **_LAW_MARGIN,
        "source": "carbon/scoring/f02_physics.py",
    },
    "design_value_scales": {
        "value_scale": {"value": 100.0, "unit": "J"},
        "margin_scale": {"value": 1.0, "unit": "degC"},
        "source": "carbon/scoring/f02_dual_pack.py S_VALUE_J, MARGIN_SCALE_C",
    },
    "limits": {
        "peak_top_c_max": 95.0,
        "inputs": {"peak_w": [70.0, 100.0], "on_time_s": [4.0, 6.0]},
        "fixed_context": {
            "coolant_c": 30.0,
            "h_w_m2_k": 2500.0,
            "initial_c": 40.0,
            "left_source_fraction": 0.5,
            "waveform": "rectangular",
        },
        "source": "carbon/challenge_kit/f02_train.py, carbon/f02/domain.py",
    },
    "uncertainty": {
        "peak_top_c": 0.012,
        "source": "f02-reference-uncertainty.json (carbon/f02/decision_check.py)",
    },
    "exam_shape": {
        "cells": 8,
        "designs": 8,
        "conditions": 1,
        "probes": _probes(28, "f02_sealed_pack.py (7 rows per base point)"),
    },
}

_MOTOR = {
    "scope": "electric-motor-magnetics 1.4",
    "scoring_version": "motor-dual-sealed-batch-30-v2",
    "score": _score(
        "the smallest of three 1 / (1 + loss / scale) benefits: the mean "
        "torque-curve error over all 30 cells, the worst design's mean error, "
        "and the median signed margin error",
        ", motor_sealed_dual_pack.py",
    ),
    "minimums": _MINIMUMS,
    "gates": [
        _gate(
            "native_motor_valid",
            "no cell fails a native gate against either fresh repeat or "
            "between the repeats, and every cell is scorable",
        ),
        _gate("complete_fixed_coverage", "all 30 cells are scored", {"cells": 30}),
        _gate(
            "physics_laws",
            "no gated law is violated, no sign law fails, and the probe "
            "predictions are usable",
        ),
        _gate(
            "schema_finite",
            "the torque curve is present with 60 finite values",
            {"angle_steps": 60},
        ),
        _gate(
            "motoring_mean_nonnegative",
            "mean(torque) is at least -(1e-3 x max|torque| + 1e-3 N.m)",
            {"relative": 1e-3, "floor_nm": 1e-3},
        ),
        _gate(
            "paired_repeat",
            "a duplicate's prediction equals the original's within 32 float32 ulp",
            {"ulp": 32},
        ),
    ],
    "physics_laws": {
        "gated": [
            _gate(
                "mean_torque_positive",
                "the mean torque of the predicted curve is positive wherever "
                "the current density exceeds 1 A/mm^2",
                {"unit": "N.m"},
            )
        ],
        "measured": [
            "linear_in_current (mean torque scales with current density, K = 1.5)",
            (
                "zero_current_torque (mean torque tends to 0 as current density "
                "tends to 0)"
            ),
        ],
        "sign_laws": [
            "mean torque rises with current density and falls with current angle"
        ],
        **_LAW_MARGIN,
        "source": "carbon/scoring/motor_physics.py, carbon/motor/exam.py",
    },
    "design_value_scales": {
        "torque_margin": {"value": 0.10, "unit": "N.m"},
        "ripple_margin": {"value": 0.01, "unit": "ripple fraction"},
        "objective_D_scale": {"value": 0.01, "unit": "ripple fraction"},
        "source": "carbon/scoring/motor_sealed_dual_pack.py, "
        "motor-applied-score-definition-20261018.json",
    },
    "limits": {
        "min_mean_torque_nm": 4.0,
        "max_ripple_fraction": 0.3,
        "ripple_fraction": "(max torque - min torque) / mean torque",
        "inputs": {
            "magnet_mm": [1.5, 4.0],
            "embrace": [0.55, 0.95],
            "airgap_mm": [0.3, 1.0],
            "slot_open_deg": [1.0, 6.0],
            "tooth_mm": [2.5, 5.0],
            "slot_bottom_mm": [34.0, 42.0],
            "current_density_a_mm2": [0.0, 15.0],
            "current_angle_deg": [0.0, 60.0],
        },
        "source": "carbon/challenge_kit/data/motor-important-limit-definition-"
        "20261018.json, carbon/motor/domain.py",
    },
    "uncertainty": {
        "mean_torque_nm": 0.0052,
        "ripple_fraction": 0.026,
        "source": "motor-reference-uncertainty.json "
        "(carbon/motor_grid_exam/decision_check.py)",
    },
    "exam_shape": {
        "cells": 30,
        "designs": 5,
        "conditions": 6,
        "probes": _probes(76, "motor_sealed_pack.py (19 rows per base point)"),
    },
}

_COOLING = {
    "scope": "chip-cold-plate 1.4",
    "scoring_version": "cooling-dual-sealed-batch-16-v2",
    "score": _score(
        "the smallest of the peak, profile and pressure benefits "
        "1 / (1 + error / scale), each over all 16 cells and over the worst "
        "design (scales from public TRAIN)",
        ", cooling_dual_measurement.py",
    ),
    "minimums": _MINIMUMS,
    "gates": [
        _gate(
            "native_cold_plate",
            "every cell is scorable against both fresh repeats and the two "
            "repeats agree",
        ),
        _gate("complete_grid_common_mask", "the grid is a complete 4 x 4 cross"),
        _gate(
            "selected_design_verified_feasible",
            "the model's pick is feasible by the references at every condition",
            {"die_peak_c_max": 100.0, "hydraulic_power_w_max": 0.25},
        ),
        _gate(
            "physics_laws",
            "no gated law is violated, no sign law fails, and the probe "
            "predictions are usable",
        ),
        _gate(
            "schema_finite",
            "peak, the 30-value profile and the pressure drop are present and finite",
            {"profile_values": 30},
        ),
        _gate("face_above_inlet", "the lowest profile value is above the inlet"),
        _gate(
            "peak_bounds_profile",
            "the peak is at least the highest profile value less 32 float32 ulp",
            {"ulp": 32},
        ),
        _gate("pressure_drop_positive", "the pressure drop is above zero"),
        _gate(
            "paired_repeat",
            "a duplicate's prediction equals the original's within 32 float32 ulp",
            {"ulp": 32},
        ),
    ],
    "physics_laws": {
        "gated": [
            _gate(
                "peak_above_profile",
                "the peak is at least the highest profile value",
                {"unit": "degC"},
            ),
            _gate(
                "profile_above_inlet",
                "the lowest profile value is at least the inlet",
                {"unit": "degC"},
            ),
            _gate(
                "pressure_positive", "the pressure drop is above zero", {"unit": "Pa"}
            ),
        ],
        "measured": [
            (
                "inlet_shift_temperatures (moving only the inlet by 5 degC moves "
                "the peak and every profile segment by the same amount)"
            ),
            (
                "pressure_ignores_hotspot (mirroring only the hotspot inputs "
                "leaves the pressure drop unchanged)"
            ),
        ],
        "sign_laws": [
            (
                "the temperature rise falls with flow and rises with heat load and "
                "hotspot ratio"
            ),
            "the pressure drop rises with flow and falls with channel width and depth",
        ],
        **_LAW_MARGIN,
        "source": "carbon/scoring/cooling_physics.py, carbon/cold_plate/exam.py",
    },
    "design_value_scales": {
        "die_margin": {"value": 1.0, "unit": "degC"},
        "hydraulic_margin": {"value": 0.025, "unit": "W"},
        "objective_D_scale": {"value": 0.025, "unit": "W"},
        "source": "carbon/scoring/cooling_dual_measurement.py, cooling_dual_pack.py",
    },
    "limits": {
        "die_peak_c_max": 100.0,
        "hydraulic_power_w_max": 0.25,
        "inputs": {
            "channel_width_mm": [0.2, 0.5],
            "fin_width_mm": [0.2, 0.5],
            "channel_depth_mm": [1.0, 3.0],
            "flow_lpm_per_kw": [1.25, 2.0],
            "inlet_c": [30.0, 45.0],
            "heat_load_w": [500.0, 1500.0],
            "hotspot_ratio": [1.0, 3.0],
            "hotspot_center_mm": [3.0, 27.0],
            "hotspot_width_mm": [1.5, 3.5],
        },
        "source": "carbon/challenge_kit/data/cooling-important-limit-definition-"
        "20261018.json, carbon/cold_plate/domain.py",
    },
    "uncertainty": {
        "die_peak_c": 0.037,
        "hydraulic_w": {"relative": 0.03},
        "source": "cooling-reference-uncertainty.json "
        "(carbon/cold_plate_exam/decision_check.py)",
    },
    "exam_shape": {
        "cells": 16,
        "designs": 4,
        "conditions": 4,
        "probes": _probes(84, "cooling_sealed_pack.py (21 rows per base point)"),
    },
}

_POOL_GATES = [
    _gate(
        "physics_pool",
        "the Challenge's physics gates hold on every design your model answers in the "
        "exam, in range and out of range; a violation fails the whole submission and "
        "names only the gate",
    ),
    _gate(
        "speed",
        "the median seconds of single-design calls on 20 sealed designs is at most "
        "the ceiling",
    ),
]


def _pool_block(own, scope, scoring_version):
    """The pool-graded successor of a launch version: the same material and gates, the pool score and its gates."""
    return {
        **own,
        "scope": scope,
        "scoring_version": scoring_version,
        "score": pool_score(own["score"]["legs"][0]["measures"]),
        "gates": [*own["gates"], *_POOL_GATES],
    }


_F08_POOL = _pool_block(_F08, "f08-ribbed-bracket 1.6", "f08-pool-sealed-v1")
_F08_POOL_SANITY = {
    **_pool_block(_F08, "f08-ribbed-bracket 1.7", "f08-pool-sealed-v2"),
    "gates": [
        _gate(
            "finite_native_summary",
            "the graded rows and both repeats have the correct width and finite "
            "numbers, non-negative compliance and strictly positive peak frequencies; "
            "frequency error, including outside 80–600 Hz, is scored in A",
        ),
        *_F08["gates"][1:],
        *_POOL_GATES,
    ],
}
_F02_POOL = _pool_block(_F02, "f02 2.5", "f02-pool-sealed-v1")
_MOTOR_POOL = _pool_block(
    _MOTOR, "electric-motor-magnetics 1.5", "motor-pool-sealed-v1"
)
_MOTOR_POOL_16 = _pool_block(
    _MOTOR, "electric-motor-magnetics 1.6", "motor-pool-sealed-v2"
)
#: Motor 1.8: 1.6's published block under its own sealed evaluation (its own frozen 240-wide TRAIN; the headroom physics,
#: back-EMF cells and menu D blocks are published from its pool constants once registered, slice 3). Reserved until then.
#: F-1 (Carbon Validator-Motor-C, Thu 12 Nov 10:37): four sections inherited from 1.6 are not true for 1.8 and are CUT, not
#: reworded: 'uncertainty' (1.6's output set), the pick-D 'limits' keys (1.8 D is the menu, which carries its own task limits)
#: and 'design_value_scales' (1.6 pick-D scales), and 'exam_shape' (the 1.4 batch shape; 1.8 is a pool). The public input box
#: stays: it equals carbon/motor/domain.py INPUT_BOUNDS, and the frozen 1.8 TRAIN lies inside it.
_MOTOR_POOL_18 = {
    key: value
    for key, value in _pool_block(
        _MOTOR, "electric-motor-magnetics 1.8", "motor-pool-sealed-v3"
    ).items()
    if key not in ("uncertainty", "design_value_scales", "exam_shape")
}
_MOTOR_POOL_18["limits"] = {
    "inputs": _MOTOR["limits"]["inputs"],
    "source": "carbon/motor/domain.py INPUT_BOUNDS",
}
_COOLING_POOL = _pool_block(_COOLING, "chip-cold-plate 1.5", "cooling-pool-sealed-v1")
# OWNER-COOLING-HOTSPOT-GATE-DROP-01: a new version, never a rewrite of _COOLING.
_COOLING_POOL_16 = {
    **_pool_block(_COOLING, "chip-cold-plate 1.6", "cooling-pool-sealed-v2"),
    "physics_laws": {
        **_COOLING["physics_laws"],
        "sign_laws": [
            "the temperature rise falls with flow and rises with heat load",
            "the pressure drop rises with flow and falls with channel width and depth",
        ],
        "source": "carbon/scoring/cooling_hotspot_dual_pack.py, carbon/scoring/cooling_physics.py, carbon/cold_plate/exam.py",
    },
    "score": pool_score(
        _COOLING["score"]["legs"][0]["measures"]
        + "; the hotspot-ratio sensitivity has no registered response exponent"
    ),
}

#: Validator ruling E6: Cooling 1.7's version record states what its A_gen slice is. The slice holds only in-range cases until 1.8.
_COOLING_17_A_GEN = (
    "A_gen is measured in-range only (no out-of-range cases until 1.8): the same accuracy on a fixed slice of the registered "
    "validity region, with its own scale; the design search is never allowed to ask your model about those points"
)
_COOLING_POOL_17 = {
    **_COOLING_POOL_16,
    **_pool_block(_COOLING, "chip-cold-plate 1.7", "cooling-pool-sealed-v3"),
    "physics_laws": _COOLING_POOL_16["physics_laws"],
    "score": {
        **_COOLING_POOL_16["score"],
        "legs": [
            {**leg, "measures": _COOLING_17_A_GEN} if leg["id"] == "A_gen" else leg
            for leg in _COOLING_POOL_16["score"]["legs"]
        ],
    },
}

#: Cooling 1.8: 1.7's published block under its own sealed evaluation (its own frozen TRAIN; the headroom physics and
#: menu D blocks are published from its pool constants once registered, slice 3). Reserved until then.
_COOLING_POOL_18 = {
    **_COOLING_POOL_17,
    **_pool_block(_COOLING, "chip-cold-plate 1.8", "cooling-pool-sealed-v4"),
    "physics_laws": _COOLING_POOL_17["physics_laws"],
    "score": _COOLING_POOL_17["score"],
}

#: Versions graded by the pool grader (their `_BY_VERSION` entry must carry a
#: `pool_score(...)` score); the block of every other version is unchanged.
_POOL_VERSIONS = frozenset(
    {
        ("f08-ribbed-bracket", "1.6"),
        ("f08-ribbed-bracket", "1.7"),
        ("f02", "2.5"),
        ("electric-motor-magnetics", "1.5"),
        ("electric-motor-magnetics", "1.6"),
        ("electric-motor-magnetics", "1.8"),
        ("chip-cold-plate", "1.5"),
        ("chip-cold-plate", "1.6"),
        ("chip-cold-plate", "1.7"),
        ("chip-cold-plate", "1.8"),
    }
)

_BY_VERSION = {
    ("f08-ribbed-bracket", "1.5"): _F08,
    ("f08-ribbed-bracket", "1.6"): _F08_POOL,
    ("f08-ribbed-bracket", "1.7"): _F08_POOL_SANITY,
    ("f02", "2.5"): _F02_POOL,
    ("electric-motor-magnetics", "1.5"): _MOTOR_POOL,
    ("electric-motor-magnetics", "1.6"): _MOTOR_POOL_16,
    ("electric-motor-magnetics", "1.8"): _MOTOR_POOL_18,
    ("chip-cold-plate", "1.5"): _COOLING_POOL,
    ("chip-cold-plate", "1.6"): _COOLING_POOL_16,
    ("chip-cold-plate", "1.7"): _COOLING_POOL_17,
    ("chip-cold-plate", "1.8"): _COOLING_POOL_18,
    ("f02", "2.4"): _F02,
    ("electric-motor-magnetics", "1.4"): _MOTOR,
    ("chip-cold-plate", "1.4"): _COOLING,
}


#: Versions the host overlay registers under a pool evaluation are pool-graded whether or not their block is published
#: yet (an unpublished one has no registered pool, so it is offered to nobody and grades nothing).
_POOL_VERSIONS |= {
    key
    for key, entry in version_registry.VERSIONS.items()
    if "-pool-sealed-" in (entry.sealed_evaluation or "")
}

#: A registry version's published file (`exam_registry`, ``published``).
PUBLISHED_FILE_SCHEMA = "carbon.published-exam.file.v1"
#: What the file itself may state; every other section of the block is written here, the same for every version.
_FILE_SECTIONS = frozenset(
    {
        "minimums",
        "physics_laws",
        "design_value_scales",
        "limits",
        "uncertainty",
        "exam_shape",
    }
)
#: The kinds of registered constants a file may name: the three this module publishes.
PICK_D = "pick_d"
_KINDS = (PICK_D, MENU_HEADROOM, ACCURACY_PARTS)
#: An accuracy-parts file says what each part holds (``parts``: {part: plain words}) in place of ``a_acc``. It never states
#: where a part's cases sit: no limit value, class, predicate, duty or band (v2 6953).
_PARTS_FIELDS = {"schema", "version", "kind", "parts", "gates", "sections"}
#: Words a part's text may not use (v2 6907 (4)): a held-out family inside the training box is a "held-out design family".
_WITHHELD_WORDS = ("outside the training", "out of the training", "beyond the training")
_ROOT = Path(__file__).resolve().parents[2]
_POOL_CONSTANTS = _ROOT / "scripts" / "validator_host_classes" / "pool_constants.json"
_CONSTANTS_SOURCE = "scripts/validator_host_classes/pool_constants.json"
#: The versions whose block came from a registry file, and why a named file was not published.
FROM_REGISTRY = set()
REFUSED = {}
#: What each part of a published accuracy-parts version holds, in its file's words.
_PART_WORDS = {}


class _FileRefused(ValueError):
    pass


def _need(condition, reason):
    if not condition:
        raise _FileRefused(reason)


def _text(value):
    return type(value) is str and bool(value.strip())


def _parts_shape(own):
    """An accuracy-parts file's own fields: plain words per part, and its sections."""
    words, sections = own["parts"], own["sections"]
    return (
        type(words) is dict
        and bool(words)
        and all(
            _text(text) and not any(word in text.lower() for word in _WITHHELD_WORDS)
            for text in words.values()
        )
        and type(sections) is dict
        and set(sections) <= _PARTS_SECTIONS
        and ("limits" not in sections or _input_box(sections["limits"]))
    )


#: The sections an accuracy-parts file may state. Not the class layout (``exam_shape``), not design scales, and not
#: ``physics_laws``, whose shared words are about a law leg such a version does not have (v2 6953, review-b 6995).
_PARTS_SECTIONS = frozenset({"minimums", "limits"})
_PARTS_LIMITS = frozenset({"inputs", "fixed_context", "source"})
#: The optional per-part card facts (model-eval Q5, v2 12509): for each part, the outputs never scored in it and the
#: outputs not scored in some of its cases. Output names only: no count, class name, share or which cases (v2 refused
#: per-part cell counts). Fixed at the open (a change is a new version or an announced revision). That the lists equal the
#: sealed cell document is checked in custody at registration, before launch: this public module never reads it.
PARTS_SUMMARY = "parts_summary"
_SUMMARY_LISTS = ("report_only_outputs", "report_only_in_some_cases")


def _parts_summary(summary, parts, outputs):
    """Whether ``summary`` states, for exactly the file's parts, the two lists of distinct names, each one of the exam's
    own outputs (``outputs``: never a class or case name) and in at most one of the two lists.
    """
    if type(summary) is not dict or set(summary) != set(parts):
        return False
    for entry in summary.values():
        if type(entry) is not dict or set(entry) != set(_SUMMARY_LISTS):
            return False
        names = []
        for key in _SUMMARY_LISTS:
            if type(entry[key]) is not list:
                return False
            names.extend(entry[key])
        if not all(type(n) is str and n in outputs for n in names):
            return False
        if len(set(names)) != len(names):
            return False
    return True


def _input_box(limits):
    """Whether a ``limits`` section is the public input box alone: each input's two bounds, the fixed context and where it is
    recorded. A limit on an output is where a limit part's cases sit, which is never published.
    """
    return (
        type(limits) is dict
        and {"inputs", "source"} <= set(limits) <= _PARTS_LIMITS
        and _text(limits["source"])
        and type(limits["inputs"]) is dict
        and bool(limits["inputs"])
        and all(
            type(bounds) is list and len(bounds) == 2 and all(map(_number, bounds))
            for bounds in limits["inputs"].values()
        )
        and type(limits.get("fixed_context", {})) is dict
    )


def _published_file(key, named):
    """The version's published file at its registered digest, shape-checked."""
    try:
        raw = (_ROOT / named["path"]).read_bytes()
    except OSError:
        raise _FileRefused("file_missing") from None
    _need(hashlib.sha256(raw).hexdigest() == named["sha256"], "file_digest")
    try:
        own = json.loads(raw)
    except (ValueError, RecursionError):
        raise _FileRefused("file_not_json") from None
    # no NaN or infinity reaches the served JSON
    _need(exam_registry.plain(own), "file_values")
    parts_file = type(own) is dict and own.get("kind") == ACCURACY_PARTS
    _need(
        type(own) is dict
        and (
            _PARTS_FIELDS <= set(own) <= _PARTS_FIELDS | {PARTS_SUMMARY}
            if parts_file
            else set(own) == {"schema", "version", "kind", "a_acc", "gates", "sections"}
        )
        and own["schema"] == PUBLISHED_FILE_SCHEMA
        and own["version"] == " ".join(key)
        and own["kind"] in _KINDS
        and (_parts_shape(own) if parts_file else _text(own["a_acc"]))
        and type(own["sections"]) is dict
        and set(own["sections"]) <= _FILE_SECTIONS
        and bool(own["sections"].get("minimums"))
        and type(own["gates"]) is list
        and bool(own["gates"]),
        "file_shape",
    )
    shared = {gate["id"] for gate in _POOL_GATES}
    ids = set()
    for gate in own["gates"]:
        _need(
            type(gate) is dict
            and set(gate) == {"id", "passes_when", "value"}
            and _text(gate["id"])
            and _text(gate["passes_when"])
            and gate["id"] not in ids | shared,
            "file_gates",
        )
        ids.add(gate["id"])
    return own


def _number(value):
    return type(value) in (int, float)


def _threshold(value):
    return _number(value) or (
        type(value) is dict and bool(value) and all(map(_number, value.values()))
    )


def registration(kind, row):
    """What a pool-constants row publishes under ``kind``, or None while the row is absent or holds a HUMAN_INPUT. The
    code registrations above are the same reading of their own rows (a test holds them equal).
    """
    if row is None or "HUMAN_INPUT" in json.dumps(row):
        return None
    if kind == ACCURACY_PARTS:
        physics = row["physics"]
        _need(
            set(row) <= _PARTS_ROW
            and _PARTS_PHYSICS
            <= set(physics)
            <= _PARTS_PHYSICS | _PARTS_PHYSICS_OPTIONAL
            and physics["total_rule"] == "a_only"
            and physics["target_kind"] == "accuracy_only"
            and physics["enters"] == "a"
            and physics["scoring"] == "headroom"
            and physics["skill_form"] in _SKILL_TEXT
            and row["pool_only"] is True
            and type(row["row_check"]) is dict
            and (
                "row_cap_u" not in physics
                or (
                    _number(physics["row_cap_u"])
                    and physics["row_cap_u"] > 1
                    and "typed_outputs" not in physics
                )
            )
            and (
                "floor_u" not in physics
                or (
                    _number(physics["floor_u"])
                    and 0 < physics["floor_u"] <= 1
                    and "typed_outputs" not in physics
                )
            )
            and (
                "anchor_floor_u" not in physics
                or (
                    _number(physics["anchor_floor_u"])
                    and physics["anchor_floor_u"] > physics.get("floor_u", 1)
                    and "typed_outputs" not in physics
                )
            )
            and physics.get("cell_error", "arithmetic") == "arithmetic"
            and (
                "cell_low" not in physics
                or (_number(physics["cell_low"]) and -1 <= physics["cell_low"] < 0)
            )
            and type(physics["parts"]) is dict
            and bool(physics["parts"])
            and all(type(n) is int and n >= 1 for n in physics["parts"].values())
            and all(_number(physics[name]) for name in ("h_min", "h_lo", "n_min"))
            and _threshold(physics["gate_threshold"]),
            "constants_not_accuracy_parts",
        )
        return {
            "kind": ACCURACY_PARTS,
            # the cell floor is public, as the formula is; absent, the registration keeps its bytes
            "a": {
                name: physics[name]
                for name in (
                    "scoring",
                    "skill_form",
                    "h_min",
                    "h_lo",
                    "n_min",
                    "floor_u",
                    "cell_error",
                    "cell_low",
                    "anchor_floor_u",
                )
                if name in physics
            },
            # the part names alone: a part's least number of designs is Carbon's own check of its exam
            "parts": sorted(physics["parts"]),
            "report_only_outputs": list(physics.get("report_only_outputs", ())),
            # whether the version caps one case's error; its value is not published (v2 6953's list does not name it)
            "row_cap": "row_cap_u" in physics,
            "typed_outputs": [
                one["output"] for one in physics.get("typed_outputs", ())
            ],
            "gate": {
                "statistic": physics["gate_statistic"],
                "threshold_u": physics["gate_threshold"],
            },
            "total": {"rule": physics["total_rule"]},
            "source": _CONSTANTS_SOURCE,
        }
    if kind == MENU_HEADROOM:
        menu, physics = row["menu"], row["physics"]
        _need(set(menu) <= _DESCRIBED_MENU, "menu_not_described")
        _need(
            set(physics) <= _DESCRIBED_PHYSICS
            and physics["total_rule"] == "half_a_half_d"
            and physics["skill_form"] == "log"
            # the gate's sentence names a limit per output
            and type(physics["gate_threshold"]) is dict,
            "physics_not_described",
        )
        # absent is every task, as the grader reads it (`pool_version._menu`); a null is the grader's refusal, never absent
        if "tasks_per_epoch" in menu:
            _need(type(menu["tasks_per_epoch"]) is int, "menu_tasks_per_epoch")
        return {
            "kind": MENU_HEADROOM,
            "d": {
                "rule": "menu",
                "tasks_per_epoch": menu.get("tasks_per_epoch"),
                "aggregate": menu["aggregate"],
                "rotation_days": menu["rotation_days"],
            },
            "a": {
                name: physics[name]
                for name in ("scoring", "skill_form", "h_min", "h_lo", "n_min")
            },
            "gate": {
                "statistic": physics["gate_statistic"],
                "threshold_u": physics["gate_threshold"],
            },
            "total": {"rule": physics["total_rule"], "ad_split": physics["ad_split"]},
            "c_rule": row["c_rule"]["kind"],
            "source": _CONSTANTS_SOURCE,
        }
    return {
        "query_budget": row["optimizer"]["budget"],
        "initial_step": row["optimizer"]["sigma0"],
        "honesty_scale": row["honesty"]["scale"],
        "honesty_reduction": row["honesty"]["reduction"],
        "a_multiplier": row["a_multiplier"],
        "a_gen_rule": row["a_rule"]["kind"],
        "a_gen_scales": row["agen_scales"],
        "c_rule": row["c_rule"]["kind"],
        "source": _CONSTANTS_SOURCE,
    }


def _constants_rows():
    try:
        from carbon.challenge_kit import standin_rows

        return standin_rows.constants_document(_POOL_CONSTANTS)["versions"]
    except FileNotFoundError:
        return {}


def _registry_block(key, own):
    """A registry version's block: its file's sections under its own sealed evaluation, the pool score and pool gates."""
    if own["kind"] == ACCURACY_PARTS:
        return {
            **own["sections"],
            "scope": " ".join(key),
            "scoring_version": version_registry.entry(*key).sealed_evaluation,
            "gates": [
                *(dict(gate) for gate in own["gates"]),
                _gate("row_independence", _ROW_INDEPENDENCE),
                *_POOL_GATES,
                _gate("in_range_accuracy", _IN_RANGE_ACCURACY),
            ],
        }
    return _pool_block(
        {
            **own["sections"],
            "score": {"legs": [{"measures": own["a_acc"]}]},
            "gates": [dict(gate) for gate in own["gates"]],
        },
        " ".join(key),
        version_registry.entry(*key).sealed_evaluation,
    )


def _add_registered_blocks(only=None):
    """Publish every registry version's file; a version with a block above keeps it. A file that does not hold up is not
    published (`REFUSED`): its version has no block and no registered pool, so it grades nothing.
    """
    for key in exam_registry.keys("published"):
        if (
            only is not None and key not in only
        ):  # `install_constants`: the refused ones only
            continue
        try:
            _need(key not in _BY_VERSION, "version_published_in_code")
            _need(key in _POOL_VERSIONS, "not_a_pool_version")
            own = _published_file(key, exam_registry.field(*key, "published"))
            speed_gate.solver_seconds(*key)
            constants = registration(own["kind"], _constants_rows().get(" ".join(key)))
            if own["kind"] == ACCURACY_PARTS:
                # its score text is its constants': without them nothing true can be said of it, so nothing is published
                _need(constants is not None, "constants_not_registered")
                # a confirmation set is stated by the crown rule alone (`koth`): never publish a version whose set the
                # text would leave unsaid
                _need(
                    "confirmation" not in _constants_rows()[" ".join(key)]
                    or " ".join(key) in _confirmed_rows(_CROWN_ROWS),
                    "confirmation_not_stated_by_the_crown_row",
                )
                _need(
                    set(own["parts"]) == set(constants["parts"]),
                    "parts_differ_from_the_constants",
                )
                _need(
                    not _PARTS_GATES & {gate["id"] for gate in own["gates"]},
                    "file_gates",
                )
                if PARTS_SUMMARY in own:
                    # the exam's outputs: the per-output gate limits and the globally report-only ones
                    threshold = constants["gate"]["threshold_u"]
                    outputs = set(constants["report_only_outputs"]) | set(
                        threshold if type(threshold) is dict else ()
                    )
                    _need(
                        _parts_summary(own[PARTS_SUMMARY], own["parts"], outputs),
                        "parts_summary",
                    )
                    constants = {**constants, PARTS_SUMMARY: own[PARTS_SUMMARY]}
            block = _registry_block(key, own)
        except (_FileRefused, KeyError, TypeError, ValueError, OSError) as refused:
            REFUSED[key] = f"{type(refused).__name__}: {refused}"
            logging.getLogger(__name__).warning(
                "published exam of %s refused: %s", " ".join(key), REFUSED[key]
            )
            continue
        _BY_VERSION[key] = block
        if own["kind"] == ACCURACY_PARTS:
            _PART_WORDS[key] = own["parts"]
        if constants is not None:
            _REGISTERED_POOL[key] = constants
        FROM_REGISTRY.add(key)
        REFUSED.pop(key, None)


_V3_MAINNET_EXAMS = {
    ("ai-coldplate-nextstate-twin", "1.0"): 3.0,
    ("ai-coldplate-nextstate-twin", "1.1"): 3.0,
    ("ai-coldplate-nextstate-twin", "1.2"): 3.0,
    ("coupled-actuator-nextstate-twin", "1.0"): 3.0,
    ("coupled-actuator-nextstate-twin", "1.1"): 3.0,
    ("coupled-actuator-nextstate-twin", "2.0"): 3.0,
    ("f08-ribbed-bracket", "2.2"): 3.5,
    ("f08-ribbed-bracket", "2.3"): 3.0,
    ("electric-motor-magnetics", "1.11"): 3.5,
    ("electric-motor-magnetics", "1.12"): 3.5,
    ("electric-motor-magnetics", "1.13"): 3.0,
    ("cowos-pinfin-jet-coldplate", "1.0"): 3.0,
    ("package-warpage-tim-mechanics", "1.0"): 3.0,
    ("strainwave-flexspline-mechanics", "1.0"): 3.0,
    ("qdd-3d-endwinding-and-ac-slot-eddy", "1.0"): 3.0,
    ("qdd-active-notch-thermal-simplex-policy", "1.0"): 3.0,
    ("chiplet-qdeim-thermal-pump-policy", "1.0"): 3.0,
    ("rack-cdu-manifold-uqd-maldistribution", "1.0"): 3.0,
    ("cross-roller-bearing-tilt-contact", "1.0"): 3.0,
    ("cowos-pinfin-jet-coldplate", "1.1"): 3.0,
    ("qdd-active-notch-thermal-simplex-policy", "1.1"): 3.0,
    ("chiplet-qdeim-thermal-pump-policy", "1.1"): 3.0,
    ("chiplet-qdeim-thermal-pump-policy", "2.0"): 3.0,
    ("rack-cdu-manifold-uqd-maldistribution", "1.1"): 3.0,
    ("cross-roller-bearing-tilt-contact", "1.1"): 3.0,
    ("package-warpage-tim-mechanics", "1.1"): 3.0,
    ("cross-roller-bearing-tilt-contact", "1.2"): 3.0,
    ("rack-cdu-manifold-uqd-maldistribution", "1.2"): 3.0,
    ("two-phase-microchannel-boiling-coldplate", "1.0"): 3.0,
    ("sic-power-inverter-electrothermal-busbar", "1.0"): 3.0,
    ("cycloidal-gear-tooth-elastohydrodynamic-contact", "1.0"): 3.0,
    ("bolted-flange-contact-fretting-mechanics", "1.0"): 3.0,
    ("high-speed-centrifugal-refrigerant-impeller", "1.0"): 3.0,
    ("dripless-quick-disconnect-poppet-cavitation", "1.0"): 3.0,
    ("evtol-dclink-film-capacitor-ripple-thermal", "1.0"): 3.0,
    ("evtol-dclink-film-capacitor-ripple-thermal", "1.1"): 3.0,
    ("sintered-ag-sic-die-attach-delamination", "1.0"): 3.0,
    ("thermo-elastic-wafer-chuck-and-laser-optics", "1.0"): 3.0,
    ("two-phase-vapor-chamber-wick-spreader", "1.0"): 3.0,
}


def _add_v3_registered_blocks():
    """Publish the four active SN116 Carbon-JAX v3 mainnet versions as accuracy-parts exams."""
    part_words = {
        "hard": "hard designs inside the public ranges",
        "limit": "designs near the physical operating limits",
        "transfer": "transfer designs across held-out operating regimes",
    }
    gates = [
        {
            "id": "finite_outputs",
            "passes_when": "every predicted output and self-trust log-sigma is a finite number",
            "value": None,
        },
        {
            "id": "differentiability_and_laws",
            "passes_when": (
                "the smooth Level-4 JAX graph passes static Smooth-Jaxpr audit, C1 Taylor gradient check, "
                "latency ceiling, physical conservation and monotonicity laws, and self-trust validity"
            ),
            "value": None,
        },
    ]
    for key, in_range_u in _V3_MAINNET_EXAMS.items():
        if key not in _POOL_VERSIONS or key in _BY_VERSION:
            continue
        _PART_WORDS[key] = dict(part_words)
        _REGISTERED_POOL[key] = {
            "kind": ACCURACY_PARTS,
            "parts": ("hard", "limit", "transfer"),
            "a": {
                "scoring": "headroom",
                "skill_form": "log",
                "h_min": 2.25,
                "h_lo": 2.0,
                "n_min": 12,
                "floor_u": 0.03,
                "cell_low": -1.0,
            },
            "gate": {"statistic": "p90", "threshold_u": in_range_u},
            "row_cap": False,
            "typed_outputs": (),
            "report_only_outputs": (),
            "source": "carbon/jax_exam_v3/scorer_v3.py",
        }
        _BY_VERSION[key] = _registry_block(
            key,
            {
                "kind": ACCURACY_PARTS,
                "sections": {
                    "minimums": {
                        "rule": "every gate above must pass; failing any gate gives no score, however good the rest of the answer is"
                    }
                },
                "gates": gates,
            },
        )
        FROM_REGISTRY.add(key)
        REFUSED.pop(key, None)


_add_registered_blocks()
_add_v3_registered_blocks()


def install_constants(path):
    """Read the pool constants from ``path`` from now on, as `exam_registry.install` reads its rows from a path: a
    host-side rehearsal or test registers a version's constants without writing the repository file. Every registry
    version not yet published is tried again (an accuracy-parts file waits on its row); one already published keeps its
    block. Add-only, like every registry read here."""
    global _POOL_CONSTANTS
    _POOL_CONSTANTS = Path(path)
    _add_registered_blocks(only=frozenset(REFUSED))


def for_version(challenge_id, version):
    """The published exam block for a launch Challenge version, or None."""
    own = _BY_VERSION.get((challenge_id, version))
    if own is None:
        return None
    pool = (challenge_id, version) in _POOL_VERSIONS
    block = {
        "schema": SCHEMA_POOL if pool else SCHEMA,
        **own,
        "population": _POPULATION,
        "koth": koth(challenge_id, version),
        "grade_statuses": _GRADE,
        "practice_vs_exam": _PRACTICE_POOL if pool else _PRACTICE,
        "rotation": _ROTATION,
    }
    if pool:
        block["design_search"] = _DESIGN_SEARCH
        block["how_you_are_tested"] = how_you_are_tested(challenge_id, version)
        registered = registered_pool(challenge_id, version)
        if _is_accuracy_parts(registered):
            # no design half: no design search is published, and the practice and population words are its own
            del block["design_search"]
            block["score"] = _accuracy_parts_score(
                registered, _PART_WORDS[(challenge_id, version)]
            )
            block["practice_vs_exam"] = _PRACTICE_PARTS
            block["population"] = _POPULATION_PARTS
        elif _is_menu_headroom(registered):
            block["design_search"] = _menu_headroom_design_search(registered)
            block["score"] = _menu_headroom_score(block["score"], registered)
            if ranked_by_accuracy(challenge_id, version):
                del block["design_search"]  # nothing of it ranks
                block["score"] = _ranked_score(block["score"], registered)
                block["practice_vs_exam"] = _ranked_lines(registered)["practice"][1]
        elif registered is not None:
            block["design_search"] = _with_registered_design_search(
                _DESIGN_SEARCH, registered
            )
            block["score"] = _with_registered_score(block["score"], registered)
        block["speed_gate"] = {
            "ratio": speed_gate.RATIO,
            "rule": (
                "seconds per design <= the ceiling registered for this version"
                if speed_gate.registered_ceiling(challenge_id, version) is not None
                else "seconds per design <= the reference solver's seconds "
                "per design / ratio"
            ),
            "solver_seconds_per_design": speed_gate.solver_seconds(
                challenge_id, version
            ),
            "ceiling_seconds_per_design": speed_gate.ceiling_seconds(
                challenge_id, version
            ),
            "failure": "GATE_FAILED (speed)",
            "source": "carbon/challenge_registry/speed_gate.py",
        }
    return block


def served():
    """The (challenge id, version) pairs that carry a block."""
    return sorted(_BY_VERSION)
