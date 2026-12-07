"""Private-exam Ladder feedback: the one document a miner sees for a grade.

OWNER-GRADE-FEEDBACK-LADDER-01 (build spec LADDER_AND_CAP_BUILD_SPEC_20261020
section A). From one graded private-exam result per miner, Challenge and exam
version, the miner sees only a closed document:

- ``total``, rounded down to the step (v2, OWNER-FULL-EXAM-BANK-01: the total
  alone; v1 also showed A and D);
- ``status``: IMPROVED, NO_IMPROVEMENT, GATE_FAILED or NOT_SCORED;
- ``gate_names``, drawn only from the closed gate registry (the Challenge's
  registered hard gates);
- ``exam_version``, and the document's ``schema``.

Since SCORE-FEEDBACK-EVERY-GRADE-4-DECIMALS (owner, 3 Dec 2026) every scored
grade shows its own total, and each part, rounded down to 0.0001
(`SHOWN_STEP`), whether or not it beats the miner's best; IMPROVED means its
total shown is above the best shown. (Before: the step max(eta = 0.02, the registered
rebuild noise), and a total shown only when it improved.) The public pages keep
the Ladder step (`step`). A new exam version starts a fresh ladder. Nothing else from the
exam (per-case values, case ids, which cases failed, the picked design,
references, unrounded legs) can appear: the output is built field by field
from an allow-list, never by removing fields.

The ladder's state is the miner's **best** document (its last IMPROVED one),
kept apart from what each submission shows: NO_IMPROVEMENT and GATE_FAILED
repeat the best values; NOT_SCORED (indeterminate evidence, a diagnostic-only
result, infrastructure, an ineligible or invalid outcome) shows no total, A
or D at all, so a result that does not count reveals no grade (Validator,
2026-10-20; the cap releases its slot on that condition). ``next_best`` keeps
the state.

Values are rounded *down* to the step grid with exact decimal arithmetic, so a
shown value never exceeds what was earned and never depends on float error.
v4 (the owner's per-part feedback decision; PART_FEEDBACK_GRANULARITY_20261029
sections 1 and 2) is v3 plus the miner's own per-part feedback: ``parts`` (the A and
D halves and each registered component of those legs, floored to the part step with
hysteresis), ``gates`` (every registered hard gate, pass or fail) and
``minimums_missed`` (leg names only). It is built from the same allow-list; the closed
``NEVER_SHOWN`` list names what can never appear. v1, v2 and v3 documents are never
rewritten.

This module is pure: storing the best document and serving documents to the
miner belong to the serving lane.
"""

from __future__ import annotations

import math
import re
from decimal import ROUND_FLOOR, Decimal

SCHEMA = "carbon.private-exam.ladder-feedback.v2"
SCHEMA_V1 = "carbon.private-exam.ladder-feedback.v1"
#: v3 names the submission a document is about (its recipe digest) and the epoch it
#: was graded in, in the owning hotkey's own feedback only, so a page shows a grade
#: only on the submit it belongs to. v2 is unchanged and still emitted when a
#: caller names neither.
SCHEMA_V3 = "carbon.private-exam.ladder-feedback.v3"
ETA = 0.02
#: SCORE-FEEDBACK-EVERY-GRADE-4-DECIMALS (owner, 3 Dec 2026: "Each grade shows its total to 0.0001, whether or not it
#: beats the miner's best."): the miner's OWN document shows every scored grade's total, and each part, floored to this
#: grid, on every grade. It replaces max(`ETA`, rebuild noise) and the part step for the miner's own document only;
#: `step` stays the Ladder step every public page (king page, launch board) and the timing agreement read.
SHOWN_STEP = 0.0001
FIELDS = frozenset({"schema", "exam_version", "status", "total", "gate_names"})
FIELDS_V3 = FIELDS | {"recipe_digest", "epoch"}
#: A v3 NOT_SCORED document also says why, so a miner can tell a leg below its registered
#: minimum from a candidate fault or an infrastructure failure (additive: absent on other
#: statuses and on legacy rows; readers tolerate absence). ``leg`` is the registered leg
#: NAME, only for LEG_MINIMUM_FAILED, never a number.
FIELDS_V3_NOT_SCORED = FIELDS_V3 | {"reason", "leg"}
#: v4 = v3 plus the per-part feedback. ``parts`` is {"A", "D", "components"} (None
#: unless the result counts), ``gates`` maps every registered hard gate to "pass" or
#: "fail" (None for a result that does not count), and ``minimums_missed`` lists leg
#: NAMES below their registered minimum (never a number or a margin).
SCHEMA_V4 = "carbon.private-exam.ladder-feedback.v4"
FIELDS_V4 = FIELDS_V3 | {"parts", "gates", "minimums_missed"}
FIELDS_V4_NOT_SCORED = FIELDS_V4 | {"reason", "leg"}
#: v5 (owner G14, 18 Nov 2026; V2's spec GATE_DISCLOSURE_20261118): v3 plus where the grade stopped (``stage``) and, per
#: registered hard gate, a ``gate_report`` entry: its name, its PUBLISHED rule (`published_exam` ``passes_when``, or
#: "not yet registered"), its result, a closed reason code and the plain-language reason. Never a case, a count, a value,
#: a margin, a threshold that is not published, a timing or a partial score.
SCHEMA_V5 = "carbon.private-exam.ladder-feedback.v5"
V5_ADDED = frozenset({"stage", "gate_report"})
#: v6 (owner BELOW-ZERO-FEEDBACK-RAW-PRIVATE, narrowed by RAW-TOTAL-NOW-PARTS-AFTER-LEAK-TEST, 5-6 Dec 2026; the relaunch
#: versions that score cells below 0): a SCORED v5 document plus ``raw``, in the miner's OWN feedback only: ``total``,
#: the graded total before its floor at 0 rounded down to `SHOWN_STEP`, negatives kept, on every scored grade; and
#: ``parts`` (each scored part's mean) only once the version's custody feedback-leak attack passed
#: (`part_feedback.served`), rounded down to the part step. The official ``total`` stays the floored one; ranking,
#: crown, weights and every public page read only that.
SCHEMA_V6 = "carbon.private-exam.ladder-feedback.v6"
V6_ADDED = frozenset({"raw"})
RAW_FIELDS = frozenset({"total", "parts"})
#: The raw block before the version's leak attack passed: the total alone (RAW-TOTAL-NOW-PARTS-AFTER-LEAK-TEST).
RAW_TOTAL = frozenset({"total"})
GATE_REPORT_FIELDS = frozenset({"name", "rule", "result", "reason_code", "reason"})
GATE_RESULTS = ("pass", "fail", "not_evaluated", "carbon_failure")
#: The closed reason codes of a gate entry, each with its plain-language reason (``{gate}`` = the gate's name).
GATE_REASONS = {
    "native_gate_failed": "{gate}: a cell failed a native motor check of the published rule.",
    "cells_not_all_scored": "{gate}: not every cell of the fixed exam bank was scored.",
    "physics_law_violated": "{gate}: a prediction violates a published physics law.",
    "prediction_not_finite": "{gate}: a prediction is missing or not a finite number.",
    "pool_design_violates_published_constraint": (
        "{gate}: a predicted design violates a published physics constraint."
    ),
    "speed_median_above_ceiling": "{gate}: inference is slower than the published speed ceiling.",
    "in_range_accuracy_above_threshold": (
        "{gate}: in-range accuracy is outside the published threshold."
    ),
    "gate_failed": "{gate}: the published rule was not met.",
    "stopped_at_earlier_gate": "{gate}: not evaluated, because grading stopped at an earlier gate.",
    "carbon_infrastructure": (
        "{gate}: our failure, not yours. This submission is not charged and runs again automatically."
    ),
}
#: The reason code a registered gate's FAIL shows (a gate not listed shows ``gate_failed``).
GATE_FAIL_CODE = {
    "native_motor_valid": "native_gate_failed",
    "complete_fixed_coverage": "cells_not_all_scored",
    "physics_laws": "physics_law_violated",
    "schema_finite": "prediction_not_finite",
    "physics_pool": "pool_design_violates_published_constraint",
    "speed": "speed_median_above_ceiling",
    "in_range_accuracy": "in_range_accuracy_above_threshold",
}
NOT_PUBLISHED = "not yet registered"
#: The part step is p = max(PART_FLOOR, PART_FACTOR * s), with s the total's step.
#: PROVISIONAL disclosure settings, testnet only, not owner-selected (the overnight delegation); the
#: invariant test pins p >= 2 * s so a merge cannot show a part finer than the total.
PART_FLOOR = 0.05
PART_FACTOR = 2
PARTS_FIELDS = frozenset({"A", "D", "components"})
GATE_VERDICTS = ("pass", "fail")
#: What a v4 document can never carry (closed list; the document is built from an
#: allow-list, and the tests plant each of these on a graded result to prove it).
NEVER_SHOWN = (
    "per_case_values",
    "case_ids",
    "target_ids",
    "draw_ids",
    "positions_or_conditions",
    "which_cases_failed",
    "picked_design",
    "reference_values",
    "pool",
    "set_level_split",
    "feasible_target_counts",
    "unrounded_values",
    "another_hotkeys_anything",
)
#: TIMED_OUT and STOPPED_EARLY (Lead 15 Nov, additive): the candidate's own graded pass stopped at the published
#: inference wall, or was not run because it provably could not finish inside it (the registered early stop). Both
#: are COUNTED candidate outcomes (the slot is used), never infrastructure.
REASONS = (
    "LEG_MINIMUM_FAILED",
    "CANDIDATE_INVALID",
    "DECISION_INELIGIBLE",
    "FAILED_INFRA",
    "INDETERMINATE",
    "TIMED_OUT",
    "STOPPED_EARLY",
)
#: The graded statuses of the two wall outcomes (`lean_recipe_retention`: the carrier's wall stop, the early stop).
WALL_STOP_STATUS = "WORKER_WALL_LIMIT_REACHED"
EARLY_STOP_STATUS = "EARLY_WALL_STOP"
_REASON_OF_STATUS = {
    "REQUIRED_LEG_MINIMUM_FAILED": "LEG_MINIMUM_FAILED",
    "CANDIDATE_INVALID": "CANDIDATE_INVALID",
    "DECISION_OUTCOME_INELIGIBLE": "DECISION_INELIGIBLE",
    "FAILED_INFRA": "FAILED_INFRA",
    WALL_STOP_STATUS: "TIMED_OUT",
    EARLY_STOP_STATUS: "STOPPED_EARLY",
}
_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
STATUSES = ("IMPROVED", "NO_IMPROVEMENT", "GATE_FAILED", "NOT_SCORED")
#: Scoring statuses that carry a total (development now; official later).
_SCORED = frozenset({"SCORED_DEVELOPMENT_CANDIDATE"})
_GATE_FAILED = frozenset({"MANDATORY_GATE_FAILED"})


class LadderFeedbackRefused(ValueError):
    """The graded result or the ladder state cannot produce safe feedback."""


def step(rebuild_noise=None):
    """max(eta, the registered rebuild noise); eta when none is registered."""
    if rebuild_noise is None:
        return ETA
    if (
        type(rebuild_noise) not in (int, float)
        or not math.isfinite(rebuild_noise)
        or rebuild_noise < 0
    ):
        raise LadderFeedbackRefused("rebuild_noise")
    return max(ETA, float(rebuild_noise))


def floor_to_step(value, rebuild_noise=None):
    """``value`` rounded down to the Ladder step (``step(rebuild_noise)``), exactly:
    what the Ladder itself shows for a total."""
    return _floor(value, step(rebuild_noise))


def _floor(value, grid):
    """``value`` rounded down to a multiple of ``grid``, exactly."""
    if type(value) not in (int, float) or not math.isfinite(value):
        raise LadderFeedbackRefused("value")
    q = Decimal(repr(float(value))) / Decimal(repr(float(grid)))
    return float(q.to_integral_value(rounding=ROUND_FLOOR) * Decimal(repr(float(grid))))


def shape(document):
    """``SCHEMA`` or ``SCHEMA_V3`` when ``document`` has exactly that version's
    fields, else None."""
    if type(document) is not dict:
        return None
    if document.get("schema") == SCHEMA_V6:
        base = {key: value for key, value in document.items() if key not in V6_ADDED}
        base["schema"] = SCHEMA_V5
        if (
            V6_ADDED <= set(document)
            and document.get("status") in ("IMPROVED", "NO_IMPROVEMENT")
            and _raw_valid(document["raw"])
            and shape(base) == SCHEMA_V5
        ):
            return SCHEMA_V6
        return None
    if document.get("schema") == SCHEMA_V5:
        base = {key: value for key, value in document.items() if key not in V5_ADDED}
        base["schema"] = SCHEMA_V3
        if (
            V5_ADDED <= set(document)
            and document["stage"] == "grading"
            and _gate_report_valid(document["gate_report"])
            and shape(base) == SCHEMA_V3
        ):
            return SCHEMA_V5
        return None
    if set(document) == FIELDS and document.get("schema") == SCHEMA:
        return SCHEMA
    if set(document) == FIELDS_V3 and document.get("schema") == SCHEMA_V3:
        return SCHEMA_V3
    if document.get("schema") == SCHEMA_V4:
        not_scored = document.get("status") == "NOT_SCORED"
        fields = FIELDS_V4_NOT_SCORED if not_scored else FIELDS_V4
        if set(document) == fields and (
            not not_scored
            or (
                document["reason"] in REASONS
                and (
                    document["leg"] is None
                    if document["reason"] != "LEG_MINIMUM_FAILED"
                    else document["leg"] is None or type(document["leg"]) is str
                )
            )
        ):
            return SCHEMA_V4
        return None
    if (
        set(document) == FIELDS_V3_NOT_SCORED
        and document.get("schema") == SCHEMA_V3
        and document.get("status") == "NOT_SCORED"
        and document.get("reason") in REASONS
        and (
            document["leg"] is None
            if document["reason"] != "LEG_MINIMUM_FAILED"
            else document["leg"] is None or type(document["leg"]) is str
        )
    ):
        return SCHEMA_V3
    return None


def _on_grid(value, grid):
    return (
        type(value) is float
        and math.isfinite(value)
        and -1.0 <= value <= 1.0
        and _floor(value, grid) == value
    )


def _raw_valid(raw):
    """A v6 ``raw`` block as the builder emits it: ``total`` in -1..1 on `SHOWN_STEP`; ``parts``, when present, each in
    -1..1 on the part step `grid_of_parts` (PART_FEEDBACK_GRANULARITY)."""
    if type(raw) is not dict or set(raw) not in (RAW_TOTAL, RAW_FIELDS):
        return False
    if not _on_grid(raw["total"], SHOWN_STEP):
        return False
    if "parts" not in raw:
        return True
    grid = grid_of_parts(SHOWN_STEP)
    return (
        type(raw["parts"]) is dict
        and bool(raw["parts"])
        and all(
            type(name) is str and name and _on_grid(value, grid)
            for name, value in raw["parts"].items()
        )
    )


def _raw_block(raw, parts=False):
    """The v6 ``raw`` block from the grade's custody ``own_raw`` (handed in by the grader): its total rounded down
    to `SHOWN_STEP`, and (``parts``: only once the version's custody feedback-leak attack passed, owner
    RAW-TOTAL-NOW-PARTS-AFTER-LEAK-TEST) each part rounded down to the part step; None when the custody block is absent
    or not as registered (the document then stays v5)."""
    if type(raw) is not dict or set(raw) != RAW_FIELDS:
        return None
    try:
        block = {"total": _floor(raw["total"], SHOWN_STEP)}
        if parts:
            grid = grid_of_parts(SHOWN_STEP)
            block["parts"] = {
                name: _floor(value, grid)
                for name, value in sorted(raw["parts"].items())
            }
    except (LadderFeedbackRefused, AttributeError, TypeError):
        return None
    return block if _raw_valid(block) else None


def part_step(rebuild_noise=None):
    """The part step p = max(0.05, 2 * s), s being the total's step: a part is never
    shown finer than the total (PROVISIONAL disclosure setting, testnet only)."""
    return grid_of_parts(step(rebuild_noise))


def shown_part(value, previous, grid):
    """What the miner sees for one part under the hysteresis (`_shown_part`)."""
    return _shown_part(value, previous, grid)


def _shown_part(value, previous, grid):
    """What the miner sees for one part (PART_FEEDBACK_GRANULARITY section 2).

    ``previous`` is the part's last shown value (None before the first). A new value
    is shown only when the true ``value`` has moved a full step from it, up or down;
    otherwise ``previous`` repeats. A shown value is ``value`` floored to the grid.
    Plain rounding would flip a part at a grid edge on a tiny change, which is the
    signal a hill-climbing attacker uses."""
    if type(value) not in (int, float) or not math.isfinite(value):
        raise LadderFeedbackRefused("part_value")
    if previous is None:
        return _floor(value, grid)
    if type(previous) not in (int, float) or not math.isfinite(previous):
        raise LadderFeedbackRefused("part_state")
    if abs(Decimal(repr(float(value))) - Decimal(repr(float(previous)))) >= Decimal(
        repr(float(grid))
    ):
        return _floor(value, grid)
    return float(previous)


def _registry(parts_registry):
    """``{"A": (metric, ...), "D": (metric, ...)}`` as registered by the score
    pack's legs; anything else is refused."""
    if (
        type(parts_registry) is not dict
        or set(parts_registry) != {"A", "D"}
        or not all(
            type(names) in (list, tuple)
            and all(type(name) is str and name for name in names)
            and len(set(names)) == len(names)
            for names in parts_registry.values()
        )
    ):
        raise LadderFeedbackRefused("parts_registry")
    return {leg: tuple(names) for leg, names in parts_registry.items()}


def _parts(graded, registry, state, grid, hold=True):
    """The ``parts`` block of a result that counts, read only from the graded
    result's registered legs and components, each through the hysteresis (``hold``),
    or each floored to ``grid`` on every grade (``hold`` False)."""

    def shown_part(value, previous, grid):
        if hold:
            return _shown_part(value, previous, grid)
        if type(value) not in (int, float) or not math.isfinite(value):
            raise LadderFeedbackRefused("part_value")
        return _floor(value, grid)

    legs = graded.get("legs")
    if type(legs) is not dict or not {"A", "D"} <= set(legs):
        raise LadderFeedbackRefused("parts_legs")
    state = {} if state is None else state
    if type(state) is not dict or not set(state) <= PARTS_FIELDS:
        raise LadderFeedbackRefused("parts_state")
    components = graded.get("components")
    registered = {name for names in registry.values() for name in names}
    if components is not None and type(components) is not dict:
        raise LadderFeedbackRefused("parts_components")
    previous = state.get("components") or {}
    if type(previous) is not dict:
        raise LadderFeedbackRefused("parts_state")
    shown = {}
    for name in sorted(registered):
        value = (components or {}).get(name)
        # A component the result does not carry (a set-level aggregate carries only
        # the halves) is not shown; one that is null is not shown either.
        if type(value) in (int, float) and math.isfinite(value):
            shown[name] = shown_part(value, previous.get(name), grid)
    return {
        "A": shown_part(legs["A"], state.get("A"), grid),
        "D": shown_part(legs["D"], state.get("D"), grid),
        "components": shown,
    }


def _gate_verdicts(gates, registry):
    """Every registered hard gate as "pass" or "fail". An unregistered gate, a
    missing one or any other verdict is refused."""
    if type(gates) is not dict or set(gates) != set(registry):
        raise LadderFeedbackRefused("gate_registry")
    out = {}
    for name in sorted(registry):
        verdict = gates[name]
        if verdict not in ("PASS", "FAIL"):
            raise LadderFeedbackRefused("gate_verdict")
        out[name] = verdict.lower()
    return out


def _minimums_missed(graded, leg_minimums):
    """The registered leg NAMES below their registered minimum, in pack order
    (empty while no minimum is set): names only, never a number or a margin."""
    legs, missed = graded.get("legs"), []
    if type(legs) is dict and type(leg_minimums) is dict:
        for name, value in legs.items():
            minimum = leg_minimums.get(name)
            if (
                type(name) is str
                and type(value) in (int, float)
                and type(minimum) in (int, float)
                and value < minimum
            ):
                missed.append(name)
    return missed


def _reason(graded, leg_minimums):
    """``(reason, leg)`` for a result that does not count. The leg is the first
    registered leg (in the pack's order) whose value is below its minimum, and only for
    LEG_MINIMUM_FAILED; it is None when the minimums are not supplied."""
    reason = _REASON_OF_STATUS.get(graded["status"], "INDETERMINATE")
    leg = None
    legs = graded.get("legs")
    if (
        reason == "LEG_MINIMUM_FAILED"
        and type(legs) is dict
        and type(leg_minimums) is dict
    ):
        for name, value in legs.items():
            minimum = leg_minimums.get(name)
            if (
                type(name) is str
                and type(value) in (int, float)
                and type(minimum) in (int, float)
                and value < minimum
            ):
                leg = name
                break
    return reason, leg


def _document(exam_version, status, values, gate_names, about=None, why=None):
    document = {
        "schema": SCHEMA,
        "exam_version": exam_version,
        "status": status,
        "total": values.get("total"),
        "gate_names": list(gate_names),
    }
    expected = FIELDS
    if about is not None:
        document.update(schema=SCHEMA_V3, **about)
        expected = FIELDS_V3
        if status == "NOT_SCORED" and why is not None:
            document.update(reason=why[0], leg=why[1])
            expected = FIELDS_V3_NOT_SCORED
    if set(document) != expected or status not in STATUSES:
        raise LadderFeedbackRefused("document_fields")
    return document


def _document_v4(
    exam_version, status, total, failed, about, *, parts, gates, missed, why=None
):
    """A v4 document, field by field from the allow-list (never by removing fields)."""
    document = {
        "schema": SCHEMA_V4,
        "exam_version": exam_version,
        "status": status,
        "total": total,
        "gate_names": list(failed),
        **about,
        "parts": parts,
        "gates": gates,
        "minimums_missed": list(missed),
    }
    expected = FIELDS_V4
    if status == "NOT_SCORED":
        document.update(reason=why[0], leg=why[1])
        expected = FIELDS_V4_NOT_SCORED
    if set(document) != expected or status not in STATUSES:
        raise LadderFeedbackRefused("document_fields")
    return document


def next_best(best, document):
    """The ladder state after ``document``: it replaces ``best`` only when it
    improved, and a document for another exam version starts a fresh state."""
    if document["status"] == "IMPROVED":
        return document
    if best is not None and best["exam_version"] != document["exam_version"]:
        return None
    return best


def _gate_report_valid(report):
    """Whether ``report`` is a closed v5 gate report: entries of exactly `GATE_REPORT_FIELDS`, closed results and
    codes, the reason exactly the code's text."""
    if type(report) is not list:
        return False
    for entry in report:
        if type(entry) is not dict or set(entry) != GATE_REPORT_FIELDS:
            return False
        if type(entry["name"]) is not str or type(entry["rule"]) is not str:
            return False
        if entry["result"] not in GATE_RESULTS:
            return False
        code = entry["reason_code"]
        if code is None:
            if entry["result"] != "pass" or entry["reason"] is not None:
                return False
        elif code not in GATE_REASONS or entry["reason"] != GATE_REASONS[code].format(
            gate=entry["name"].replace("_", " ")
        ):
            return False
    return True


def gate_report(graded, gate_registry, published_rules):
    """The v5 per-gate report of one graded result, in the registry's name order, built field by field from the
    allow-list (owner G14; V2's GATE_DISCLOSURE_20261118): each registered gate's name, its PUBLISHED rule
    (``published_rules[name]``, else `NOT_PUBLISHED`), its result, a closed reason code and its plain-language reason.
    A result that is Carbon's own failure (FAILED_INFRA) reports every gate ``carbon_failure``; a gate the grade did not
    reach is ``not_evaluated``. No value, count, case or margin is read."""
    if type(published_rules) is not dict:
        raise LadderFeedbackRefused("published_rules")
    carbons = _REASON_OF_STATUS.get(graded.get("status")) == "FAILED_INFRA"
    verdicts = graded.get("gates")
    verdicts = verdicts if type(verdicts) is dict else {}
    report = []
    for name in sorted(gate_registry):
        rule = published_rules.get(name)
        rule = rule if type(rule) is str and rule else NOT_PUBLISHED
        verdict = verdicts.get(name)
        if carbons:
            result, code = "carbon_failure", "carbon_infrastructure"
        elif verdict == "PASS":
            result, code = "pass", None
        elif verdict == "FAIL":
            result, code = "fail", GATE_FAIL_CODE.get(name, "gate_failed")
        else:
            result, code = "not_evaluated", "stopped_at_earlier_gate"
        report.append(
            {
                "name": name,
                "rule": rule,
                "result": result,
                "reason_code": code,
                "reason": (
                    None
                    if code is None
                    else GATE_REASONS[code].format(gate=name.replace("_", " "))
                ),
            }
        )
    if not _gate_report_valid(report):
        raise LadderFeedbackRefused("gate_report")
    return report


def ladder_feedback(
    graded,
    *,
    best,
    exam_version,
    gate_registry,
    rebuild_noise,
    recipe_digest=None,
    epoch=None,
    leg_minimums=None,
    parts_registry=None,
    parts_state=None,
    published_rules=None,
    raw=None,
    raw_parts=False,
):
    """The miner's feedback document for one graded result.

    ``graded`` is the ScoreEngine's row for the miner's model (``status``,
    ``score``, ``legs``, ``gates``); ``best`` the miner's best document for
    this Challenge (its last IMPROVED one, see ``next_best``), or None;
    ``gate_registry`` the Challenge's closed set of registered gate names;
    ``rebuild_noise`` its registered value, or None when none is registered.
    It has no default, so a caller that forgets it fails instead of silently
    showing values finer than the registered noise allows.

    With ``recipe_digest`` and ``epoch`` (both or neither) the document is v3 and
    names the submission it is about; without them it is v2, unchanged. A
    ``best`` of either version is accepted: the best carries a total, never a
    submission's identity.

    With ``parts_registry`` (the score pack's registered component names per leg,
    ``{"A": [...], "D": [...]}``) the document is v4: v3 plus the per-part feedback.
    ``parts_state`` is the miner's last shown ``parts`` for this exam (None before the
    first), the hysteresis state; a v4 document names its submission, so ``recipe_digest``
    and ``epoch`` are required with it.
    """
    if (recipe_digest is None) != (epoch is None):
        raise LadderFeedbackRefused("about")
    registry4 = None if parts_registry is None else _registry(parts_registry)
    if registry4 is not None and recipe_digest is None:
        raise LadderFeedbackRefused("about")
    about = None
    if recipe_digest is not None:
        if (
            type(recipe_digest) is not str
            or _DIGEST.fullmatch(recipe_digest) is None
            or type(epoch) is not int
            or epoch < 0
        ):
            raise LadderFeedbackRefused("about")
        about = {"recipe_digest": recipe_digest, "epoch": epoch}
    if type(exam_version) is not str or not exam_version:
        raise LadderFeedbackRefused("exam_version")
    registry = frozenset(gate_registry)
    if not registry or not all(type(name) is str and name for name in registry):
        raise LadderFeedbackRefused("gate_registry")
    if best is not None and (shape(best) is None or best["status"] != "IMPROVED"):
        raise LadderFeedbackRefused("best")
    step(rebuild_noise)  # still checked: a malformed registration is refused as before
    grid = SHOWN_STEP
    # A new exam version starts a fresh ladder.
    if best is not None and best["exam_version"] != exam_version:
        best = None
    none = {"total": None}
    shown = {"total": best["total"]} if best is not None else none
    if type(graded) is not dict or type(graded.get("status")) is not str:
        raise LadderFeedbackRefused("graded")
    status = graded["status"]
    if published_rules is not None and registry4 is None:
        # v5 (owner G14): the v3 document of this result, plus its stage and gate report
        if about is None:
            raise LadderFeedbackRefused("about")
        document = ladder_feedback(
            graded,
            best=best,
            exam_version=exam_version,
            gate_registry=gate_registry,
            rebuild_noise=rebuild_noise,
            recipe_digest=recipe_digest,
            epoch=epoch,
            leg_minimums=leg_minimums,
        )
        document = {
            **document,
            "schema": SCHEMA_V5,
            "stage": "grading",
            "gate_report": gate_report(graded, registry, published_rules),
        }
        if shape(document) != SCHEMA_V5:
            raise LadderFeedbackRefused("document_fields")
        block = _raw_block(raw, raw_parts)
        if block is not None and document["status"] in ("IMPROVED", "NO_IMPROVEMENT"):
            # owner BELOW-ZERO-FEEDBACK-RAW-PRIVATE: the raw total and parts, in this miner's own document only
            document = {**document, "schema": SCHEMA_V6, "raw": block}
            if shape(document) != SCHEMA_V6:
                raise LadderFeedbackRefused("document_fields")
        return document
    if registry4 is not None:
        return _feedback_v4(
            graded,
            status,
            best=best,
            shown=shown,
            exam_version=exam_version,
            gate_registry=registry,
            registry=registry4,
            grid=grid,
            about=about,
            leg_minimums=leg_minimums,
            parts_state=parts_state,
        )
    if status in _GATE_FAILED:
        gates = graded.get("gates")
        if type(gates) is not dict or not set(gates) <= registry:
            raise LadderFeedbackRefused("gate_registry")
        failed = sorted(name for name, verdict in gates.items() if verdict == "FAIL")
        if not failed:
            raise LadderFeedbackRefused("gate_failed_without_gate")
        return _document(exam_version, "GATE_FAILED", shown, failed, about)
    if status not in _SCORED:
        # A result that does not count reveals no grade.
        return _document(
            exam_version, "NOT_SCORED", none, (), about, _reason(graded, leg_minimums)
        )
    total = graded.get("score")
    # every scored grade shows its own total (owner SCORE-FEEDBACK-EVERY-GRADE-4-DECIMALS), improved or not
    rounded = {"total": _floor(total, grid)}
    if shown["total"] is not None and not _floor(total, grid) > shown["total"]:
        return _document(exam_version, "NO_IMPROVEMENT", rounded, (), about)
    return _document(exam_version, "IMPROVED", rounded, (), about)


def _feedback_v4(
    graded,
    status,
    *,
    best,
    shown,
    exam_version,
    gate_registry,
    registry,
    grid,
    about,
    leg_minimums,
    parts_state,
):
    """The v4 document for one graded result, by status (PART_FEEDBACK_GRANULARITY
    section 1): IMPROVED and NO_IMPROVEMENT show the total (the ladder rule as in v3),
    the parts and the gates; GATE_FAILED shows the gates only, no numbers; NOT_SCORED
    shows its reason (and the leg's name) only."""
    if status in _GATE_FAILED:
        verdicts = _gate_verdicts(graded.get("gates"), gate_registry)
        failed = sorted(name for name, verdict in verdicts.items() if verdict == "fail")
        if not failed:
            raise LadderFeedbackRefused("gate_failed_without_gate")
        return _document_v4(
            exam_version, "GATE_FAILED", None, failed, about,
            parts=None, gates=verdicts, missed=[],
        )  # fmt: skip
    if status not in _SCORED:
        reason, leg = _reason(graded, leg_minimums)
        return _document_v4(
            exam_version, "NOT_SCORED", None, (), about,
            parts=None, gates=None, missed=[] if leg is None else [leg], why=(reason, leg),
        )  # fmt: skip
    verdicts = _gate_verdicts(graded.get("gates"), gate_registry)
    if any(verdict != "pass" for verdict in verdicts.values()):
        raise LadderFeedbackRefused("scored_with_failed_gate")
    # each part on every grade, floored to the same grid as the total (no part step, no hysteresis: owner
    # SCORE-FEEDBACK-EVERY-GRADE-4-DECIMALS); ``parts_state`` is still checked, never used to hold a value back
    parts = _parts(graded, registry, parts_state, grid, hold=False)
    missed = _minimums_missed(graded, leg_minimums)
    total = graded.get("score")
    if shown["total"] is not None and not _floor(total, grid) > shown["total"]:
        return _document_v4(
            exam_version, "NO_IMPROVEMENT", _floor(total, grid), (), about,
            parts=parts, gates=verdicts, missed=missed,
        )  # fmt: skip
    return _document_v4(
        exam_version, "IMPROVED", _floor(total, grid), (), about,
        parts=parts, gates=verdicts, missed=missed,
    )  # fmt: skip


def grid_of_parts(total_step):
    """The part step for a total step ``s``: max(0.05, 2 * s)."""
    return max(PART_FLOOR, PART_FACTOR * total_step)
