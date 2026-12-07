"""Physics scoring for a pool-graded version: the in-range accuracy gate, the full accuracy record, and the family layer.

Basis: the owner's 5 Nov exam-design decisions (EQ's EXAM_DESIGN_PRINCIPLES_20261105.md items 1-3) and EQ's 17:45 record
rule:

1. "Score only classes/outputs where the fit loses. Outside the training data." A version registers, in a sealed
   scoring-cell map, which (family, class, output) cells are SCORED; every other cell is report-only.
2. "In-range accuracy is a gate, threshold from the curves." In-range accuracy is pass/fail, never points. The threshold
   and the statistic it gates (median, p90 or max of |err|/U) are the owner's: registered per version, no default; a
   rule without them refuses to grade (fail closed).
3. The generalization battery: each family is scored only on its registered cells, and the surviving families (those with
   a scored cell) are weighted equally.
4. "As long as we can still get all the data we need through the gates": every grade RECORDS, for every class (in range
   and out of range, scored or report-only) and every output, the median / p90 / max |err|/U over the class's reserved
   cases, the count and (in range) the gate verdict. The record is custody material: it is never scored and never leaves
   custody through `pool_exam.public` (scores-only rule; per-case values never appear in it).

Cases: an out-of-range class's cases are the reserved accuracy slices (`TargetSpec.agen`) of its targets: points the
optimiser never queries. An in-range class's gate cases are the rule's ``gate_cases``: ``"agen"`` (its reserved slices)
or ``"pool"`` (every kept pool point of its targets, whose truths are hidden; record + gate only, never scored; EQ 5 Nov
Q1: R15-disjointness from TRAIN is the pack's, checked where the pack is built). A version may also register a sealed
in-range CASE SET (``in_range_cases_sha256``; `in_range_cases`): hidden in-range truths outside the pool targets (e.g.
in-box non-TRAIN primaries, step-1 in-span records), each case a class, the model's full input row, its truths and U.
Its rows must be exam rows the model answered (the grade reads them from the model's one table); record + gate only. In-range classes are the coverage-plan classes whose targets are all inside the TRAIN range (not EXTENDED);
out-of-range classes have only EXTENDED targets; a class mixing both is refused.

How the family value enters the score is the rule's ``enters``: ``"a"``: A IS the family value (EQ 5 Nov Q2, from the
owner's words: in-range accuracy is a gate, so the in-range A_bank leaves the score). The A/D split ``ad_split`` is
owner-set at 0.5 (owner 17:50, "50/50"), the dual pack's 0.5 A + 0.5 D; any other value refuses until he changes it and
that composition is built. The TOTAL is the rule's ``total_rule``, picked by the owner per version at registration
(no default; unset refuses): ``"half_a_half_d"`` (0.5 A + 0.5 D) or ``"a_only"`` (the physics score alone, for a version
whose D does not separate: the grade reports D := A so the dual pack's 0.5 A + 0.5 D is exactly A).

A cell's score maps |err| to [0, 1] with the version's registered accuracy function (EQ Q3): the A_gen atom
benefit(|err| / agen_scales), or with the registered A multiplier applied (``cell_scale``). Which one is the
Validator's ruling, so ``cell_scale`` has no default and refuses until registered.

TYPED-STATE OUTPUTS (``typed_outputs``; BT 3.2 rule bt32-threshold-recovery-two-part.v1, `typed_state_output`): an
output whose truth can be EMPTY by physics (a state token) is carried beside the outputs (`TargetSpec.typed_truths`,
accuracy-only) and scored in two parts: its admission cell carries the panel's ``m_anchor`` beside A_c; its cell value is
the rule's EVENT / VALUE combination (`typed_state_output.combine`), pooled from sums so the bootstrap recomposes it; the
in-range gate reads it only where truth and prediction both carry a value (S7). A prediction gives every typed output a
number or one of its tokens; a missing or unreadable one is an invalid answer, as for any output. None (the default)
leaves every path bit for bit.

Off by default: `pool_proof_suite.Policies.physics` is None for every registered version, and every path that reads it
is then unchanged, bit for bit. Nothing here names a Challenge.
"""

from __future__ import annotations

import collections
import hashlib
import json
import math
import re
import statistics
from dataclasses import dataclass, replace

from carbon.challenge_kit import standin_rows
from carbon.scoring import pool_grader
from carbon.scoring import typed_state_output as tso
from carbon.scoring.design_fidelity import benefit

SCORING_CELLS_SCHEMA = "carbon.pool.scoring-cells.v1"
RECORD_SCHEMA = "carbon.pool.accuracy-record.v1"
ACCURACY_GATE = "in_range_accuracy"
#: The in-range gate passes a statistic AT its registered threshold on purpose (owner INRANGE-GATE-KEEP-TIES-PASS, 6 Dec
#: 2026): a value within this relative rounding of the threshold is a tie, and a tie passes. The thresholds themselves are
#: unchanged.
GATE_TIE_RTOL = 1e-9
STATISTICS = ("median", "p90", "max")
ENTERS = ("a",)
GATE_CASES = ("agen", "pool")
#: The A/D split: owner-set 0.5 (17:50), the only split the dual pack's total composes (0.5 A + 0.5 D).
AD_SPLIT_BUILT = 0.5
CELL_SCALES = ("agen_scales", "agen_scales_x_a_multiplier")
TOTAL_RULES = ("half_a_half_d", "a_only")
#: A part's name (it is in a refusal code, so it is a plain lower-case word).
_PART = re.compile(r"[a-z][a-z0-9_]{0,31}")
#: How a version scores its battery cells (owner 6 Nov via EQ: headroom scoring adopted, provisional). "cells": the 5 Nov
#: fit-loses scoring-cell map (cell atom benefit(|err| / scale)). "headroom": HEADROOM_SCORING_PLAN rev 2 (f3f47127):
#: per admitted (class, output) the log (or linear) skill against the oracle classical anchor A_c, on the geometric mean
#: of the floored errors |err| / U (floor 1 U).
SCORINGS = ("cells", "headroom")
#: A version's registered target kind (`PhysicsRule.target_kind`): "accuracy_only" (R1: every target carries scored cases
#: only; `pool_grader.build_accuracy_target`). Absent (None) = today's multi-design targets.
TARGET_KINDS = ("accuracy_only",)
SKILL_FORMS = ("log", "linear")
HEADROOM_SCHEMA = "carbon.pool.headroom-admission.v1"
ADMISSION_TESTS = ("H", "C", "O", "R", "V")
VERDICTS = ("PASS", "FAIL")
IN_RANGE_CASES_SCHEMA = "carbon.pool.in-range-cases.v1"
IN_RANGE, OUT_OF_RANGE = "in", "out"


class PhysicsRefused(pool_grader.PoolRefused):
    """The version's physics-scoring material or rule cannot give a sound grade: the Challenge's, never a candidate's."""


def _require(condition, reason):
    if not condition:
        raise PhysicsRefused(reason)


def _is_number(value):
    return type(value) in (int, float) and math.isfinite(value)


@dataclass(frozen=True)
class CellMap:
    """A version's registered scoring cells. Built only by `cell_map` from the custody document whose sha256 the rule
    registers (class names stay in custody)."""

    families: tuple  # ((family, (class, ...)), ...), sorted by family name
    scored: tuple  # ((family, class, output), ...), sorted
    sha256: str

    def family_of(self, name):
        for family, classes in self.families:
            if name in classes:
                return family
        return None


@dataclass(frozen=True)
class HeadroomAdmission(CellMap):
    """A version's sealed headroom admission (`headroom_admission`): the same families / scored-cell interface as
    `CellMap` (``scored`` = the ADMITTED cells: all five tests PASS, the numeric ones re-checked here), plus each admitted
    cell's anchor A_c (the oracle best of the classical panel's geometric-mean floored error, in U) and the closed list
    of cells that were not admitted (report-only)."""

    anchors: tuple = ()  # (((family, class, output), A_c), ...)
    not_admitted: tuple = ()  # ((family, class, output), ...)
    #: typed-state cells only: (((family, class, output), (m_anchor, A_c or None)), ...); A_c is None when the VALUE
    #: part's tests did not pass (the cell is then admitted for its EVENT part alone).
    typed_anchors: tuple = ()

    def typed_anchor(self, key):
        for cell, value in self.typed_anchors:
            if cell == key:
                return value
        raise PhysicsRefused("headroom_typed_anchor_missing")

    def anchor(self, key):
        for cell, value in self.anchors:
            if cell == key:
                return value
        raise PhysicsRefused("headroom_anchor_missing")


@dataclass(frozen=True)
class PhysicsRule:
    """A NEW version's physics scoring (all the owner's; None of these has a default).

    ``cells_sha256``: the sha256 of the sealed scoring-cell document. ``gate_statistic``: which of `STATISTICS` gates.
    ``gate_threshold``: the largest passing value of that statistic of |err|/U, one number for every output or
    ``{output: number}`` covering each gated output. Either left None (HUMAN_INPUT) refuses to grade. ``gate_cases``: the
    in-range gate's cases (`GATE_CASES`). ``enters``: how the family value enters the score (`ENTERS`). ``ad_split``: the
    owner's weight of A in the total (owner-set `AD_SPLIT_BUILT`; any other value refuses). ``total_rule``: the version's
    TOTAL (`TOTAL_RULES`; the owner's pick per version, no default).
    ``cell_scale``: the cell atom's scale (`CELL_SCALES`, the Validator's ruling; no default). ``cells``: the attached
    `CellMap` (`attach_cells`); ``a_multiplier``: the registered A multiplier, attached at grade time; both None until.
    """

    cells_sha256: str
    gate_statistic: str | None
    gate_threshold: object
    gate_cases: str | None
    enters: str
    ad_split: object
    total_rule: str | None
    cell_scale: str | None
    cells: object = None
    a_multiplier: object = None
    #: The sha256 of the version's sealed in-range case set, or None (no case set; registered, optional).
    in_range_cases_sha256: str | None = None
    #: The attached `InRangeCases`, or None.
    in_range: object = None
    #: `SCORINGS`. "cells" (the 5 Nov form, ``cells_sha256`` = the scoring-cell map) or "headroom" (``cells_sha256`` = the
    #: sealed headroom admission document; ``cell_scale`` unused and None).
    scoring: str = "cells"
    #: Headroom only, each the owner's (registered per version, no default; None refuses): the skill form
    #: (`SKILL_FORMS`), the headroom thresholds H_min / H_lo (U, > 1) and the resolution floor n_min (cases per class).
    skill_form: str | None = None
    h_min: object = None
    h_lo: object = None
    n_min: object = None
    #: The version's registered target kind (`TARGET_KINDS`, Validator-2B M-1): the registration, never the pack material,
    #: decides it; the grade requires the material's targets to be of exactly this kind. None = today's kind.
    target_kind: str | None = None
    #: The canonical sha256 of the version's SIGNED region document (B5, CV-B W1-W3): the official derive then grades
    #: inputs inside its extended bounds (`cooling_region`). None = the TRAIN box, as before.
    region_sha256: str | None = None
    #: Headroom only: the version's registered typed-state outputs (a tuple of `typed_state_output.TypedOutput`), or None
    #: (every other version: no typed output, every path bit for bit).
    typed_outputs: object = None
    #: The version's registered REPORT-ONLY outputs (a non-empty tuple of output names), or () (every other version:
    #: every path bit for bit). Each is RECORDED for every class like any output (median / p90 / max |err|/U, counts),
    #: but never gated (its in-range verdict is None and never fails the gate, so it needs no threshold) and never
    #: scored (a scoring cell or admitted headroom cell naming it refuses). Its answer must still be a finite number,
    #: as every interface output's (`_valid`). Which outputs, if any, is the owner's per version.
    report_only_outputs: tuple = ()
    #: The version's registered REPORT-ONLY CELLS: (class, output) pairs recorded like any but never gated and never
    #: scored in THAT class only (owner MAGNET CELLS MOTOR, 21 Nov 2026: magnet_min_b_t reported, not gated, in the
    #: TRAIN classes T1 / T2), or () (every other version: every path bit for bit). Every in-range class keeps at
    #: least one gated output (V2 FINAL 741).
    report_only_cells: tuple = ()
    #: The version's registered PARTS (owner SCORING-3PART-ACCURACY, 24 Nov 2026): ((family, minimum designs), ...) in
    #: name order, or () (every other version: every path bit for bit). The parts are exactly the sealed document's
    #: families, each has at least one scored cell, and each holds at least its minimum of DISTINCT hidden designs (a
    #: design at several operating points counts once). A part that does not is refused BY NAME: without this an empty
    #: family is silently absent and the others take its weight. Each minimum is the owner's; there is no default.
    parts: tuple = ()
    #: Headroom only: the largest error, in U, that ONE case adds to its cell (owner value, > 1), or None (every other
    #: version: no cap, every path bit for bit). A cell is the geometric mean of its cases' errors, so without a cap one
    #: case answered absurdly moves the whole cell. It must be at least every admitted cell's anchor: below it, a model
    #: that answers nothing well would keep a part of the skill. The gate and the record's median / p90 / max are the
    #: uncapped errors.
    row_cap_u: object = None
    #: Headroom only: the error, in U, at which a case's error stops earning more in its CELL SCORE (owner, 5 Dec 2026:
    #: "top-end credit to 0.25 U"), a number with 0 < floor_u <= 1; or None (every other version: 1 U, every path bit
    #: for bit). It sets the floor of `floored` and the top of `skill` (S = 1 at E = floor_u). The admission of a cell (its
    #: sealed document, read at 1 U) and the in-range gate (raw errors) never read it.
    floor_u: object = None
    #: Headroom only: the version's registered admission tests (owner, 5 Dec 2026, REMOVE-ONSET-RULE-ALL-CELLS: the
    #: relaunch versions admit on H, C, R, V), a non-empty tuple in `ADMISSION_TESTS` order; or None (every other
    #: version: all five, every path bit for bit). A sealed document's cells carry exactly these tests.
    admission_tests: object = None
    #: Headroom only (owner, 5 Dec 2026, HARSHER-MISSES-FORM-CONFIRMED): ``"arithmetic"``, a cell's error E_c is the
    #: ARITHMETIC mean of its floored case errors (one big miss counts in proportion); or None (every other version:
    #: the geometric mean, every path bit for bit). The sealed anchor A_c is then the same arithmetic mean.
    cell_error: object = None
    #: Headroom, ``a_only`` only (same owner line): the lowest cell score, -1 <= low < 0 (a cell answered worse than
    #: the best classical fit LOSES score), with the exam total floored at 0 (`floor_total`); or None (every other
    #: version: cells clipped at 0, every path bit for bit).
    cell_low: object = None
    #: Headroom only (owner, 6 Dec 2026, COOLING11-FIX-ZERO-AND-SCORE-SAME-CELLS: AI Chip Cooling 1.1): the anchor floor
    #: in U, a number above the cell floor (`floor_u`, 1 U when none); or None (every other version, every path bit for
    #: bit). Under it a cell is admitted on its registered tests and n >= `n_min` alone (n below it: report-only, never
    #: a refusal), the headroom re-checks (A_c > 1, H_min, H_lo) are not applied, and its anchor is max(A_c, this
    #: floor), so the log or linear skill stays defined against a strong classical zero.
    anchor_floor_u: object = None


CELL_ERRORS = ("arithmetic",)


def _case_atom(rule, ratio_u):
    """What one case adds to its cell's sum: its floored error in U (arithmetic), else that error's ln."""
    value = floored(rule, ratio_u)
    if getattr(rule, "cell_error", None) == "arithmetic":
        return value
    return math.log(value)


def cell_error(rule, total, n):
    """E_c from a cell's sum of `_case_atom` over ``n`` cases: the arithmetic or geometric mean."""
    if getattr(rule, "cell_error", None) == "arithmetic":
        return total / n
    return math.exp(total / n)


def floor_total(rule, value):
    """The exam total of a version that registers `cell_low`: never below 0. Every other version: ``value`` as is. A
    value that is not a finite number passes unchanged (max(0, NaN) would read 0 and hide it from every finite check).
    """
    if (
        rule is None
        or getattr(rule, "cell_low", None) is None
        or value is None
        or not math.isfinite(value)
    ):
        return value
    return max(0.0, value)


def own_raw(record, total_raw):
    """The miner's OWN below-zero feedback (owner BELOW-ZERO-FEEDBACK-RAW-PRIVATE, 5 Dec 2026), for a version that
    registers `cell_low`: ``{"total": the graded total before `floor_total`, "parts": {part: mean of its admitted cells'
    skill}}`` from the custody accuracy record (each part's cells as the record pools them), or None when the record holds
    no admitted cell or the total is not a finite number. Custody: the feedback builder floors each value to its grid.
    """
    if type(total_raw) is not float or not math.isfinite(total_raw):
        return None
    parts = {}
    for row in (record or {}).get("rows") or ():
        if (
            type(row) is dict
            and row.get("admitted") is True
            and _is_number(row.get("skill"))
        ):
            parts.setdefault(row["family"], []).append(float(row["skill"]))
    if not parts:
        return None
    return {
        "total": total_raw,
        "parts": {name: statistics.fmean(v) for name, v in sorted(parts.items())},
    }


def admission_tests(rule):
    """The rule's admission tests: its registered list, else `ADMISSION_TESTS`."""
    return getattr(rule, "admission_tests", None) or ADMISSION_TESTS


def check_admission_tests(tests, typed_outputs=None):
    """Refuse (``headroom_admission_tests_invalid``) unless ``tests`` is a non-empty tuple of distinct
    `ADMISSION_TESTS` in that order, keeping V when the version has typed outputs (their event part reads V).
    """
    _require(
        type(tests) is tuple
        and tests
        and all(type(t) is str for t in tests)
        and len(set(tests)) == len(tests)
        and tests == tuple(t for t in ADMISSION_TESTS if t in tests)
        and (not typed_outputs or "V" in tests),
        "headroom_admission_tests_invalid",
    )


def typed_map(rule):
    """``{output: TypedOutput}`` of the rule's registered typed-state outputs (empty when none)."""
    return {t.output: t for t in (getattr(rule, "typed_outputs", None) or ())}


def check_rule(rule):
    """`PhysicsRefused` unless the rule is complete. HUMAN_INPUT (None) in the gate is never defaulted."""
    _require(isinstance(rule, PhysicsRule), "physics_rule_malformed")
    _require(
        rule.target_kind is None or rule.target_kind in TARGET_KINDS,
        "physics_target_kind_unknown",
    )
    _require(
        rule.region_sha256 is None or pool_grader._is_sha256(rule.region_sha256),
        "region_sha256_must_be_64_hex",
    )
    _require(pool_grader._is_sha256(rule.cells_sha256), "cells_sha256_must_be_64_hex")
    _require(rule.gate_statistic is not None, "accuracy_gate_statistic_is_human_input")
    _require(
        rule.gate_statistic in STATISTICS,
        "accuracy_gate_statistic_must_be_median_p90_or_max",
    )
    threshold = rule.gate_threshold
    _require(threshold is not None, "accuracy_gate_threshold_is_human_input")
    _require(
        (_is_number(threshold) and threshold >= 0)
        or (
            type(threshold) is dict
            and threshold
            and all(type(k) is str and k for k in threshold)
            and all(_is_number(v) and v >= 0 for v in threshold.values())
        ),
        "accuracy_gate_threshold_must_be_a_non_negative_number_or_one_per_output",
    )
    _require(rule.gate_cases is not None, "accuracy_gate_cases_not_registered")
    _require(rule.gate_cases in GATE_CASES, "accuracy_gate_cases_must_be_agen_or_pool")
    _require(rule.enters in ENTERS, "physics_enters_must_be_a")
    _require(
        _is_number(rule.ad_split) and rule.ad_split == AD_SPLIT_BUILT,
        "ad_split_must_be_the_owner_set_half",
    )
    _require(rule.total_rule is not None, "physics_total_rule_not_registered")
    _require(
        rule.total_rule in TOTAL_RULES,
        "physics_total_rule_must_be_half_a_half_d_or_a_only",
    )
    _require(rule.scoring in SCORINGS, "physics_scoring_must_be_cells_or_headroom")
    if rule.scoring == "headroom":
        _require(rule.cell_scale is None, "headroom_has_no_cell_scale")
        _require(rule.skill_form is not None, "headroom_skill_form_is_human_input")
        _require(
            rule.skill_form in SKILL_FORMS, "headroom_skill_form_must_be_log_or_linear"
        )
        for name in ("h_min", "h_lo"):
            value = getattr(rule, name)
            _require(value is not None, f"headroom_{name}_is_human_input")
            _require(_is_number(value) and value > 1, f"headroom_{name}_must_exceed_1")
        _require(rule.h_lo <= rule.h_min, "headroom_h_lo_must_not_exceed_h_min")
        _require(rule.n_min is not None, "headroom_n_min_is_human_input")
        _require(
            type(rule.n_min) is int and rule.n_min >= 1,
            "headroom_n_min_must_be_a_positive_int",
        )
        _require(
            rule.cells is None
            or (
                isinstance(rule.cells, HeadroomAdmission)
                and rule.cells.sha256 == rule.cells_sha256
            ),
            "headroom_admission_is_not_the_registered_one",
        )
    else:
        _require(
            all(
                getattr(rule, n) is None
                for n in ("skill_form", "h_min", "h_lo", "n_min")
            ),
            "headroom_values_need_headroom_scoring",
        )
        _require(rule.cell_scale is not None, "cell_scale_not_registered")
        _require(
            rule.cell_scale in CELL_SCALES,
            "cell_scale_must_be_agen_scales_or_x_a_multiplier",
        )
        _require(
            rule.cells is None
            or (type(rule.cells) is CellMap and rule.cells.sha256 == rule.cells_sha256),
            "scoring_cells_are_not_the_registered_ones",
        )
    _require(
        rule.in_range_cases_sha256 is None
        or pool_grader._is_sha256(rule.in_range_cases_sha256),
        "in_range_cases_sha256_must_be_64_hex",
    )
    _require(
        rule.in_range is None
        or (
            isinstance(rule.in_range, InRangeCases)
            and rule.in_range.sha256 == rule.in_range_cases_sha256
        ),
        "in_range_cases_are_not_the_registered_ones",
    )
    _require(
        rule.row_cap_u is None or rule.typed_outputs is None,
        "row_cap_with_typed_outputs_is_not_built",
    )
    if rule.typed_outputs is not None:
        _require(rule.scoring == "headroom", "typed_outputs_need_headroom_scoring")
        _require(
            type(rule.typed_outputs) is tuple and rule.typed_outputs,
            "typed_outputs_malformed",
        )
        for typed in rule.typed_outputs:
            try:
                tso.check(typed)
            except tso.TypedOutputRefused as refused:
                raise PhysicsRefused(refused.code) from None
        names = [t.output for t in rule.typed_outputs]
        _require(len(set(names)) == len(names), "typed_outputs_duplicate_output")
    report_only = rule.report_only_outputs
    _require(
        type(report_only) is tuple
        and all(type(o) is str and o for o in report_only)
        and len(set(report_only)) == len(report_only),
        "report_only_outputs_malformed",
    )
    _require(
        not set(report_only) & set(typed_map(rule)),
        "report_only_output_is_a_typed_output",
    )
    cells_only = rule.report_only_cells
    _require(
        type(cells_only) is tuple
        and all(
            type(cell) is tuple
            and len(cell) == 2
            and all(type(part) is str and part for part in cell)
            for cell in cells_only
        )
        and len(set(cells_only)) == len(cells_only),
        "report_only_cells_malformed",
    )
    _require(
        not {o for _c, o in cells_only} & set(typed_map(rule)),
        "report_only_cell_is_a_typed_output",
    )
    if rule.row_cap_u is not None:
        _require(rule.scoring == "headroom", "row_cap_needs_headroom_scoring")
        _require(
            _is_number(rule.row_cap_u) and rule.row_cap_u > 1, "row_cap_must_exceed_1"
        )
    if rule.floor_u is not None:
        # a typed output's two-part value keeps its own 1 U form (`typed_state_output`), so the two never mix
        _require(
            rule.scoring == "headroom"
            and rule.typed_outputs is None
            and _is_number(rule.floor_u)
            and 0 < rule.floor_u <= 1,
            "headroom_floor_invalid",
        )
    if rule.cell_error is not None:
        _require(
            rule.scoring == "headroom"
            and rule.typed_outputs is None
            and rule.cell_error in CELL_ERRORS,
            "headroom_cell_error_invalid",
        )
    if rule.cell_low is not None:
        _require(
            rule.scoring == "headroom"
            and rule.typed_outputs is None
            and rule.total_rule == "a_only"
            and _is_number(rule.cell_low)
            and -1 <= rule.cell_low < 0,
            "headroom_cell_low_invalid",
        )
    if rule.admission_tests is not None:
        _require(rule.scoring == "headroom", "headroom_admission_tests_invalid")
        check_admission_tests(rule.admission_tests, rule.typed_outputs)
    if rule.anchor_floor_u is not None:
        # above the cell floor, so ln(A / F) (or A - F) is never 0 or negative
        _require(
            rule.scoring == "headroom"
            and rule.typed_outputs is None
            and _is_number(rule.anchor_floor_u)
            and rule.anchor_floor_u > _floor(rule),
            "headroom_anchor_floor_invalid",
        )
    _require(
        type(rule.parts) is tuple
        and all(
            type(part) is tuple
            and len(part) == 2
            and type(part[0]) is str
            and _PART.fullmatch(part[0]) is not None
            and type(part[1]) is int
            and part[1] >= 1
            for part in rule.parts
        )
        and [name for name, _n in rule.parts]
        == sorted({name for name, _n in rule.parts}),
        "parts_malformed",
    )


def check_parts(rule, cells, plan, sets, *, minimums=True):
    """The version's registered parts against its sealed cells and targets, or `PhysicsRefused` naming the part (the exam's
    structure, checked before any submission is graded). Nothing for a version that registers none. ``minimums`` False
    (a sealed part's sets, `attach_cells` ``sealed_part``): each part still needs a scored cell, but its minimum of
    designs is the open exam's and is not applied to the sealed sets.
    """
    if not rule.parts:
        return
    found = {family for family, _classes in cells.families}
    for part, _minimum in rule.parts:
        _require(part in found, f"part_missing_from_the_sealed_document:{part}")
    registered = {part for part, _minimum in rule.parts}
    for family in sorted(found):
        _require(family in registered, f"part_not_registered:{family}")
    for part, minimum in rule.parts:
        scored = {(c, o) for f, c, o in cells.scored if f == part}
        _require(scored, f"part_has_no_admitted_cell:{part}")
        if not minimums:
            continue
        designs = set()
        for group in sets:
            for spec in group:
                name = plan.class_of(spec.target_id)
                outputs = {o for c, o in scored if c == name}
                if outputs & (set(spec.outputs) | set(_typed_names(spec))):
                    designs.update(tuple(spec.designs[i]) for i in spec.agen or ())
        _require(len(designs) >= minimum, f"part_has_too_few_designs:{part}")


def _restricted_cells(cells, classes):
    """``cells`` with only the families, scored cells and anchors of ``classes`` (a family with none of them goes)."""
    keep = frozenset(classes)
    fields = {
        "families": tuple(
            (family, tuple(name for name in names if name in keep))
            for family, names in cells.families
            if any(name in keep for name in names)
        ),
        "scored": tuple(key for key in cells.scored if key[1] in keep),
    }
    if isinstance(cells, HeadroomAdmission):
        fields["anchors"] = tuple(item for item in cells.anchors if item[0][1] in keep)
        fields["not_admitted"] = tuple(k for k in cells.not_admitted if k[1] in keep)
        fields["typed_anchors"] = tuple(
            item for item in cells.typed_anchors if item[0][1] in keep
        )
    return replace(cells, **fields)


def sealed_part_rule(rule, classes):
    """An attached ``rule`` restricted to the coverage classes ``classes`` of a sealed part (a version's confirmation
    sets with a registered class list, model-eval 11249): its scored cells, anchors and families of those classes only,
    and its parts the families they leave. A set's family value under it (`family_value`) is the equal-weight mean over
    those parts, the same number for every model graded on the same sets. Anchors stay the open exam's.
    """
    cells = _restricted_cells(rule.cells, classes)
    present = {family for family, _names in cells.families}
    return replace(
        rule,
        cells=cells,
        parts=tuple(item for item in rule.parts if item[0] in present),
    )


def _report_only(rule, name, output):
    """Whether ``output`` of class ``name`` is recorded only (never gated, never scored): a report-only output, or a
    report-only (class, output) cell."""
    return output in rule.report_only_outputs or (name, output) in set(
        rule.report_only_cells
    )


def cell_map_bytes(document):
    """The canonical bytes of a scoring-cell document (its sha256 is `CellMap.sha256`)."""
    return json.dumps(
        document, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def cell_map(document):
    """The `CellMap` of ``{"schema": SCORING_CELLS_SCHEMA, "families": {family: [class, ...]}, "scored": [[family, class,
    output], ...]}``, or `PhysicsRefused`. A class sits in at most one family; every scored cell names a family and one of
    its classes; at least one cell is scored; no duplicates."""
    _require(
        type(document) is dict
        and set(document) == {"schema", "families", "scored"}
        and document["schema"] == SCORING_CELLS_SCHEMA,
        "scoring_cells_malformed",
    )
    families, scored = document["families"], document["scored"]
    _require(
        type(families) is dict
        and families
        and all(type(f) is str and f for f in families)
        and all(
            type(classes) is list
            and classes
            and all(type(c) is str and c for c in classes)
            for classes in families.values()
        ),
        "scoring_cells_families_must_name_classes",
    )
    every = [c for classes in families.values() for c in classes]
    _require(len(set(every)) == len(every), "scoring_cells_class_in_two_families")
    _require(
        type(scored) is list
        and scored
        and all(
            type(cell) is list
            and len(cell) == 3
            and all(type(x) is str and x for x in cell)
            and cell[0] in families
            and cell[1] in families[cell[0]]
            for cell in scored
        ),
        "scoring_cells_scored_cell_invalid",
    )
    cells = sorted(tuple(cell) for cell in scored)
    _require(len(set(cells)) == len(cells), "scoring_cells_duplicate_cell")
    return CellMap(
        families=tuple(sorted((f, tuple(c)) for f, c in families.items())),
        scored=tuple(cells),
        sha256=hashlib.sha256(cell_map_bytes(document)).hexdigest(),
    )


@dataclass(frozen=True)
class InRangeCases:
    """A version's sealed in-range case set (custody: hidden truths). Built only by `in_range_cases`."""

    cases: tuple  # ((class, {input: value}, {output: truth}, {output: U}), ...), in document order
    sha256: str

    def classes(self):
        return sorted({case[0] for case in self.cases})


def _truth_ok(name, value):
    """A case truth: a number, or for an output registered as a waveform (`pool_grader.register_waveform_output`, B6) a
    list of numbers. Whether a waveform truth has a SHAPE is checked separately (`_reference_has_shape`).
    """
    if name in pool_grader._WAVEFORMS:
        return type(value) is list and bool(value) and all(_is_number(v) for v in value)
    return _is_number(value)


def _reference_has_shape(name, value):
    return name not in pool_grader._WAVEFORMS or pool_grader._value_ok(name, value)


def in_range_cases(document):
    """The `InRangeCases` of ``{"schema": IN_RANGE_CASES_SCHEMA, "cases": [{"class", "inputs": {input: number},
    "truths": {output: number}, "u": {output: number > 0}}]}``, or `PhysicsRefused`. Truths and U name the same outputs.
    A truth of an output registered as a WAVEFORM (B6: Motor 1.8's open-circuit back-EMF, k_e,ll) is its reference
    waveform (a list of numbers) with an absolute U > 0; a reference waveform with no shape is the exam's typed reference
    fault (``in_range_case_reference_has_no_shape``), never a candidate's failure.
    """
    _require(
        type(document) is dict
        and set(document) == {"schema", "cases"}
        and document["schema"] == IN_RANGE_CASES_SCHEMA
        and type(document["cases"]) is list
        and document["cases"],
        "in_range_cases_malformed",
    )
    cases = []
    for case in document["cases"]:
        _require(
            type(case) is dict
            and set(case) == {"class", "inputs", "truths", "u"}
            and type(case["class"]) is str
            and case["class"]
            and all(
                type(case[k]) is dict
                and case[k]
                and all(type(n) is str and _is_number(v) for n, v in case[k].items())
                for k in ("inputs", "u")
            )
            and type(case["truths"]) is dict
            and case["truths"]
            and all(
                type(n) is str and _truth_ok(n, v) for n, v in case["truths"].items()
            )
            and set(case["truths"]) == set(case["u"])
            and all(v > 0 for v in case["u"].values()),
            "in_range_case_malformed",
        )
        _require(
            all(_reference_has_shape(n, v) for n, v in case["truths"].items()),
            "in_range_case_reference_has_no_shape",
        )
        cases.append(
            (
                case["class"],
                dict(case["inputs"]),
                # a scalar truth exactly as given (as before); a waveform truth as its tuple of floats
                {
                    n: (pool_grader._keep(n, v) if n in pool_grader._WAVEFORMS else v)
                    for n, v in case["truths"].items()
                },
                dict(case["u"]),
            )
        )
    return InRangeCases(
        cases=tuple(cases),
        sha256=hashlib.sha256(cell_map_bytes(document)).hexdigest(),
    )


def headroom_admission(document, rule):
    """The `HeadroomAdmission` of ``{"schema": HEADROOM_SCHEMA, "families": {family: [class, ...]}, "cells": [{"family",
    "class", "output", "anchor_u", "anchor_lo_u", "n", "tests": {H, C, O, R, V: "PASS" | "FAIL"}}, ...]}`` under the
    rule's registered thresholds, or `PhysicsRefused`.

    A cell is ADMITTED when every test reads PASS (the five, or the version's registered `admission_tests`, which are
    then exactly the cell's tests); then the numbers the grader can check are re-checked here: A_c ≥
    H_min, its 90 % lower bound ≥ H_lo, n ≥ n_min, A_c > 1. A PASS that these numbers contradict refuses
    (``headroom_verdict_contradicts_the_thresholds``): a structural fault, never a candidate's. FAIL cells are
    report-only. (C), (O) and (V) are the Validator's verdicts and are taken as written.

    Testnet stand-in (model-eval 16704 (1)): R may read `standin_rows.R_NOT_APPLIED` only in the listed stand-in
    admission of a path C testnet-only version on an explicitly testnet door (`standin_rows.testnet_standin_cells`);
    there it counts as admitted for R alone. Anywhere else that value is malformed, as before.
    """
    _require(
        type(document) is dict
        and set(document) == {"schema", "families", "cells"}
        and document["schema"] == HEADROOM_SCHEMA,
        "headroom_admission_malformed",
    )
    standin = []
    tests = admission_tests(rule)

    def r_not_applied(value):
        # read only when a cell carries the stand-in value, so every other document is checked exactly as before
        if value != standin_rows.R_NOT_APPLIED:
            return False
        if not standin:
            try:
                sha = hashlib.sha256(cell_map_bytes(document)).hexdigest()
            except (TypeError, ValueError):
                sha = None  # not a canonical document: never a listed one
            standin.append(standin_rows.testnet_standin_cells(sha))
        return standin[0]

    families = document["families"]
    _require(
        type(families) is dict
        and families
        and all(type(f) is str and f for f in families)
        and all(
            type(c) is list and c and all(type(x) is str and x for x in c)
            for c in families.values()
        ),
        "headroom_admission_families_must_name_classes",
    )
    every = [c for classes in families.values() for c in classes]
    _require(len(set(every)) == len(every), "headroom_admission_class_in_two_families")
    cells = document["cells"]
    _require(type(cells) is list and cells, "headroom_admission_has_no_cell")
    fields = {"family", "class", "output", "anchor_u", "anchor_lo_u", "n", "tests"}
    typed = typed_map(rule)
    admitted, anchors, refused, seen, typed_anchors = [], [], [], set(), []
    withdrawn = {tuple(pair) for pair in getattr(rule, "report_only_cells", ())}
    withdrawn_outputs = set(getattr(rule, "report_only_outputs", ()))
    for cell in cells:
        is_typed = type(cell) is dict and cell.get("output") in typed
        _require(
            type(cell) is dict
            and set(cell) == (fields | {"m_anchor"} if is_typed else fields)
            and (
                not is_typed
                or (type(cell["m_anchor"]) is int and cell["m_anchor"] >= 0)
            )
            and cell["family"] in families
            and cell["class"] in families[cell["family"]]
            and type(cell["output"]) is str
            and cell["output"]
            and _is_number(cell["anchor_u"])
            and _is_number(cell["anchor_lo_u"])
            and cell["anchor_lo_u"] <= cell["anchor_u"]
            and type(cell["n"]) is int
            and cell["n"] >= 1
            and type(cell["tests"]) is dict
            and set(cell["tests"]) == set(tests)
            and all(
                v in VERDICTS or (t == "R" and r_not_applied(v))
                for t, v in cell["tests"].items()
            ),
            "headroom_admission_cell_malformed",
        )
        key = (cell["family"], cell["class"], cell["output"])
        _require(key not in seen, "headroom_admission_duplicate_cell")
        seen.add(key)
        value_ok = all(
            cell["tests"][t] == "PASS" or (t == "R" and r_not_applied(cell["tests"][t]))
            for t in tests
        )
        anchor_floor = getattr(rule, "anchor_floor_u", None)
        if value_ok and anchor_floor is not None:
            # the version's anchor floor (Cooling 1.1): no headroom re-check; a cell short of n_min is report-only
            value_ok = cell["n"] >= rule.n_min
        elif value_ok:
            _require(
                cell["anchor_u"] > 1
                and cell["anchor_u"] >= rule.h_min
                and cell["anchor_lo_u"] >= rule.h_lo
                and cell["n"] >= rule.n_min,
                "headroom_verdict_contradicts_the_thresholds",
            )
        # A cell the version registers report-only is withdrawn from scoring: recorded with the not-admitted cells,
        # never scored, its sealed verdicts still checked above. A new version thereby scores fewer cells of the same
        # sealed admission without a re-seal (owner NO-RESEAL-WHEN-VERSIONING, 6 Dec 2026); the digest stays the
        # sealed document's. The admission writer (`scripts/dev/headroom_admission.py`) passes thresholds only, no
        # version: it withdraws nothing.
        if key[1:] in withdrawn or key[2] in withdrawn_outputs:
            refused.append(key)
        elif is_typed:
            # S3 / S4: the EVENT part needs the panel to miscall >= 1 resolvable case, a valid reference (V) and
            # n >= n_min (spec rev 3: an invalid reference makes the true states as untrustworthy as the values);
            # the VALUE part needs the five tests
            event_ok = (
                cell["m_anchor"] >= 1
                and cell["tests"]["V"] == "PASS"
                and cell["n"] >= rule.n_min
            )
            if value_ok or event_ok:
                admitted.append(key)
                typed_anchors.append(
                    (
                        key,
                        (
                            cell["m_anchor"],
                            float(cell["anchor_u"]) if value_ok else None,
                        ),
                    )
                )
            else:
                refused.append(key)
        elif value_ok:
            admitted.append(key)
            anchors.append(
                (
                    key,
                    float(
                        cell["anchor_u"]
                        if anchor_floor is None
                        else max(cell["anchor_u"], anchor_floor)
                    ),
                )
            )
        else:
            refused.append(key)
    _require(admitted, "headroom_admission_admits_no_cell")
    return HeadroomAdmission(
        families=tuple(sorted((f, tuple(c)) for f, c in families.items())),
        scored=tuple(sorted(admitted)),
        sha256=hashlib.sha256(cell_map_bytes(document)).hexdigest(),
        anchors=tuple(sorted(anchors)),
        not_admitted=tuple(sorted(refused)),
        typed_anchors=tuple(sorted(typed_anchors)),
    )


def floored(rule, error_u):
    """One case's error in U as its cell reads it: floored at the version's `floor_u` (1 U when none is registered), and
    at most its registered `row_cap_u`."""
    value = max(error_u, _floor(rule))
    return value if rule.row_cap_u is None else min(value, rule.row_cap_u)


def _floor(rule):
    """The cell score's floor in U: the version's registered `floor_u`, else 1.0."""
    floor = getattr(rule, "floor_u", None)
    return 1.0 if floor is None else floor


def skill(rule, anchor, error):
    """S_c of a class error ``error`` (the geometric mean of the floored |err| / U) against its anchor A_c, in [0, 1]:
    log: ln(A / E) / ln(A / F); linear: (A − E) / (A − F), F the floor (`floor_u`, 1 U when none is registered, which is
    ln(A / E) / ln(A) and (A − E) / (A − 1) exactly). 0 = the best classical method, 1 = an error of F (E = F).
    """
    floor = _floor(rule)
    if rule.skill_form == "log":
        value = math.log(anchor / error) / math.log(anchor / floor)
    else:
        value = (anchor - error) / (anchor - floor)
    low = getattr(rule, "cell_low", None)
    return min(1.0, max(0.0 if low is None else float(low), value))


def class_ranges(specs, plan):
    """``{class: IN_RANGE | OUT_OF_RANGE}`` over the plan's classes present in `specs`; a class mixing in-range and
    EXTENDED targets is refused (the record and the gate never compare a mix)."""
    kinds = {}
    for spec in specs:
        kinds.setdefault(plan.class_of(spec.target_id), set()).add(spec.extended)
    _require(
        all(len(k) == 1 for k in kinds.values()),
        "physics_class_mixes_in_range_and_out_of_range_targets",
    )
    return {
        name: (OUT_OF_RANGE if kind == {True} else IN_RANGE)
        for name, kind in kinds.items()
    }


def _cases(spec, in_range, rule):
    """The case indices of a target: its reserved slice, or (in range, ``gate_cases == "pool"``) every kept pool point."""
    if in_range and rule.gate_cases == "pool":
        return tuple(range(len(spec.designs)))
    return tuple(spec.agen)


def _gate_threshold(rule, output):
    threshold = rule.gate_threshold
    return threshold if _is_number(threshold) else threshold.get(output)


def _typed_names(spec):
    """The typed-state output names a target carries (sorted), () for a target without any (or a stand-in without the
    field)."""
    typed = getattr(spec, "typed_truths", ())
    return tuple(sorted(typed[0])) if typed else ()


def _valid(prediction, spec, rule):
    """A valid answer for this target: its outputs finite (as today) and, for each typed-state output it carries, a number
    or one of that output's tokens (S1). Unchanged for a target without typed outputs.
    """
    if not _typed_names(spec):
        return pool_grader._valid_prediction(prediction, spec.outputs)
    typed = typed_map(rule)
    names = _typed_names(spec)
    return (
        type(prediction) is dict
        and set(prediction) == set(spec.outputs) | set(names)
        and pool_grader._valid_prediction(
            pool_grader.core_prediction(prediction, spec), spec.outputs
        )
        and all(tso.state(typed[n].kind, prediction[n]) is not None for n in names)
    )


def answer_check(rule):
    """The A_gen validity check of a version registering typed outputs (`_valid`), for `pool_grader.agen_predictions_valid`;
    None for every other version (the outputs-only check, unchanged)."""
    if rule is None or not typed_map(rule):
        return None
    return lambda prediction, spec: _valid(prediction, spec, rule)


def _typed_case(spec, index, prediction, typed):
    """``(truth, prediction, peak_truth)`` of one case of typed output ``typed`` (`typed_state_output.case_sums`)."""
    return (
        spec.typed_truths[index][typed.output],
        prediction[typed.output],
        spec.truths[index][typed.band_output],
    )


def attach_cells(
    rule, document, plan, sets, in_range_document=None, *, sealed_part=None
):
    """``rule`` with its sealed scoring cells attached, or `PhysicsRefused`: the EXAM's structure, checked once before any
    submission is graded, so a structural fault is never a candidate's result.

    Refused: a document that is not the registered one; a report-only output that no target carries, or a report-only
    cell whose class's targets do not carry its output (a misspelt name would leave it gated); a family class that is not an out-of-range plan class (in-range
    accuracy is a gate, never points); a scored output that is not an output of its class's targets; a scored cell with
    no reserved case in some set; an in-range class with no reserved case in some set (the gate would have nothing to
    judge); an in-range gated output whose U is zero on a case (|err|/U undefined); a threshold that does not cover an
    in-range output; an in-range case set that is not the registered one, or whose case names an out-of-range plan
    class or an output the threshold does not cover; and a version with no in-range gate case at all (the gate would
    pass on nothing).

    ``sealed_part`` (a frozenset of coverage classes) checks a SEALED part of the exam (its confirmation sets) instead
    of the open sets: the cells and parts are restricted to those classes (`sealed_part_rule`), and what belongs to the
    open exam alone is not applied: the parts' minimum designs, the in-range gate cases (no gate reads a sealed part)
    and the headroom admission's case counts (those are the open exam's). Its result is a structure check only.
    """
    check_rule(rule)
    _require(
        isinstance(plan, pool_grader.CoveragePlan),
        "physics_rule_needs_a_registered_coverage_plan",
    )
    _require(document is not None, "scoring_cells_missing_from_the_sealed_pack")
    headroom = rule.scoring == "headroom"
    cells = headroom_admission(document, rule) if headroom else cell_map(document)
    # a report-only output is recorded, never scored: no scoring cell and no admitted headroom cell may name it
    _require(
        not any(_report_only(rule, c, o) for _f, c, o in cells.scored),
        "scoring_cell_output_is_report_only",
    )
    _require(cells.sha256 == rule.cells_sha256, "scoring_cells_sha256_mismatch")
    if sealed_part is not None:
        cells = _restricted_cells(cells, sealed_part)
        present = {family for family, _names in cells.families}
        rule = replace(
            rule, parts=tuple(item for item in rule.parts if item[0] in present)
        )
    check_parts(rule, cells, plan, sets, minimums=sealed_part is None)
    _require(
        rule.row_cap_u is None
        or all(anchor <= rule.row_cap_u for _cell, anchor in cells.anchors),
        "row_cap_below_an_admitted_anchor",
    )
    all_specs = [spec for group in sets for spec in group]
    ranges = class_ranges(all_specs, plan)
    # a report-only name must be a real output of the exam's targets, and a report-only cell a real class of the plan
    # whose targets carry that output: a name that matches nothing (a card label such as 'ke_ll_loaded_shape' for the
    # pool output 'ke_ll_loaded') would leave the output gated and scored with no error (fail closed, 22 Nov 2026)
    carried = {}
    for spec in all_specs:
        carried.setdefault(plan.class_of(spec.target_id), set()).update(spec.outputs)
    _require(
        sealed_part
        is not None  # the open sets check the names; a sealed part may hold fewer classes
        or set(rule.report_only_outputs) <= set().union(*carried.values()),
        "report_only_output_not_an_output",
    )
    _require(
        all(
            output in carried.get(name, ())
            for name, output in rule.report_only_cells
            if sealed_part is None or name in sealed_part
        ),
        "report_only_cell_not_an_output_of_its_class",
    )
    for _family, classes in cells.families:
        _require(
            all(ranges.get(name) == OUT_OF_RANGE for name in classes),
            "scoring_cells_family_class_must_be_out_of_range",
        )
    for group in sets:
        cases = {}
        for spec in group:
            cases.setdefault(plan.class_of(spec.target_id), []).append(spec)
        for spec in group:
            _require(
                set(_typed_names(spec)) == set(typed_map(rule)),
                "typed_outputs_must_be_exactly_the_registered_ones_on_every_target",
            )
            _check_typed_truths(spec, rule)
            for typed_name in _typed_names(spec):
                _require(
                    typed_map(rule)[typed_name].band_output in spec.outputs,
                    "typed_output_band_output_not_an_output",
                )
        for _family, name, output in cells.scored:
            members = cases.get(name, [])
            # A cell is graded over the class's targets that CARRY its output: a class may also hold a target that does
            # not (a sibling holding only some outputs of the same rows, e.g. rows with no reference for one output;
            # Carbon Validator-Motor R1 cond 5). Every set still needs a carrier with cases: none = refused.
            carriers = [
                spec
                for spec in members
                if output in spec.outputs
                or (output in typed_map(rule) and output in _typed_names(spec))
            ]
            _require(
                not members or carriers,
                "scoring_cells_output_not_an_output_of_its_class",
            )
            _require(
                any(spec.agen for spec in carriers),
                "scoring_cell_without_cases_in_a_set",
            )
            if headroom and output not in typed_map(rule):
                # the log skill divides by U: every admitted case needs one (a typed output carries its registered U)
                _require(
                    all(
                        spec.u_at(i, output) > 0 for spec in carriers for i in spec.agen
                    ),
                    "headroom_output_with_zero_u",
                )
        for name, kind in ranges.items():
            if kind != IN_RANGE or sealed_part is not None:
                continue
            members = cases.get(name, [])
            _require(
                any(_cases(spec, True, rule) for spec in members),
                "in_range_class_without_gate_cases_in_a_set",
            )
            # every in-range class keeps at least one gated output (V2 FINAL 741): a report-only cell never empties a gate
            _require(
                any(
                    not _report_only(rule, name, output)
                    for spec in members
                    for output in spec.outputs
                ),
                "in_range_class_without_a_gated_output",
            )
            for spec in members:
                for output in _typed_names(spec):
                    # S7: a typed output in range is gated too, on its both-value cases
                    _require(
                        _is_number(_gate_threshold(rule, output)),
                        "accuracy_gate_threshold_missing_for_an_output",
                    )
                for output in spec.outputs:
                    if _report_only(rule, name, output):
                        continue  # recorded, never gated: no threshold, and |err|/U only summarised
                    threshold = _gate_threshold(rule, output)
                    _require(
                        _is_number(threshold),
                        "accuracy_gate_threshold_missing_for_an_output",
                    )
                    _require(
                        all(spec.u_at(i, output) > 0 for i in _cases(spec, True, rule)),
                        "accuracy_gate_output_with_zero_u",
                    )
    extra = None
    if sealed_part is not None:
        return replace(rule, cells=cells)
    if rule.in_range_cases_sha256 is None:
        _require(in_range_document is None, "in_range_cases_not_registered")
    else:
        _require(
            in_range_document is not None, "in_range_cases_missing_from_the_sealed_pack"
        )
        extra = in_range_cases(in_range_document)
        _require(
            extra.sha256 == rule.in_range_cases_sha256, "in_range_cases_sha256_mismatch"
        )
        for name, _inputs, truths, _u in extra.cases:
            _require(
                ranges.get(name) != OUT_OF_RANGE, "in_range_case_class_is_out_of_range"
            )
            _require(
                all(
                    _is_number(_gate_threshold(rule, o))
                    for o in truths
                    if not _report_only(rule, name, o)
                ),
                "accuracy_gate_threshold_missing_for_an_output",
            )
    _require(
        IN_RANGE in ranges.values() or extra is not None,
        "accuracy_gate_without_in_range_cases",
    )
    if extra is not None:
        _require(
            not any(
                set(truths) & set(typed_map(rule)) for _n, _i, truths, _u in extra.cases
            ),
            "in_range_cases_cannot_hold_a_typed_output",
        )
    if headroom:
        # the admission's n is the cell's reserved case count over the whole exam, over the class's targets that carry
        # the cell's output, a typed-state output included (a mismatch is a different exam)
        counts = collections.Counter()
        for spec in all_specs:
            for output in set(spec.outputs) | set(_typed_names(spec)):
                counts[(plan.class_of(spec.target_id), output)] += len(spec.agen)
        for cell in document["cells"]:
            if (cell["family"], cell["class"], cell["output"]) in cells.scored:
                _require(
                    counts[(cell["class"], cell["output"])] == cell["n"],
                    "headroom_admission_n_is_not_the_exams_case_count",
                )
    if headroom and cells.typed_anchors:
        # the EVENT part's anchor count is over the class's resolvable cases of the WHOLE exam (R); a set compares rates
        resolvable = collections.Counter()
        for spec in all_specs:
            name = plan.class_of(spec.target_id)
            for output in _typed_names(spec):
                typed = typed_map(rule)[output]
                for i in spec.agen:
                    if not _band(typed, spec.truths[i][typed.band_output]):
                        resolvable[(name, output)] += 1
        cells = replace(
            cells,
            typed_anchors=tuple(
                (key, (m, a, resolvable[(key[1], key[2])]))
                for key, (m, a) in cells.typed_anchors
            ),
        )
    return replace(rule, cells=cells, in_range=extra)


def _band(typed, peak):
    try:
        return tso.in_band(typed, peak)
    except tso.TypedOutputRefused as refused:
        raise PhysicsRefused(refused.code) from None


def _check_typed_truths(spec, rule):
    """Every typed truth is a state of its output's kind and every band truth is finite: the reference's structure, checked
    before any submission is graded (a fault is the Challenge's, never a candidate's).
    """
    typed = typed_map(rule)
    if not typed:
        return
    for index, row in enumerate(spec.typed_truths):
        for output, value in row.items():
            _require(
                tso.state(typed[output].kind, value) is not None,
                "typed_output_truth_unreadable",
            )
            _require(
                _is_number(spec.truths[index][typed[output].band_output]),
                "typed_output_band_truth_not_finite",
            )


def _quantile(values, q):
    """The linear-interpolation quantile (the inclusive method) of a non-empty list."""
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    low = math.floor(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def _summary(values):
    if not values:
        return {"n": 0, "median": None, "p90": None, "max": None}
    return {
        "n": len(values),
        "median": statistics.median(values),
        "p90": _quantile(values, 0.9),
        "max": max(values),
    }


def _ratios(specs, predict, ranges, rule, sink=None):
    """``{(class, output): [|err|/U, ...]}`` over every reserved case; also ``{(class, output): [|err|, ...]}`` for cases
    whose U is zero (an exact output: reported raw, never divided).

    ``sink`` (LL2, default None: nothing else changes) receives one `case_errors` case per ANSWERED case, in the order the
    cases were asked (one served row each), an invalid answer included."""
    ratios, raw, invalid = {}, {}, {}
    for spec_index, (spec, name) in enumerate(specs):
        indices = _cases(spec, ranges[name] == IN_RANGE, rule)
        if not indices:
            continue
        batch = predict(spec.conditions, [list(spec.designs[i]) for i in indices])
        _require(
            type(batch) is list and len(batch) == len(indices),
            "accuracy_prediction_invalid",
        )
        for index, prediction in zip(indices, batch):
            case = None if sink is None else sink.case(0, spec_index, index, name)
            if not _valid(prediction, spec, rule):
                # the candidate's invalid answer: counted, and an in-range class holding one fails the gate
                invalid[name] = invalid.get(name, 0) + 1
                if case is not None:
                    case.invalid()
                continue
            for output in _typed_names(spec):
                # S7: |err| / U only where truth and prediction both carry a value (a state mismatch never enters)
                typed = typed_map(rule)[output]
                found = tso.gate_ratios(
                    typed, [_typed_case(spec, index, prediction, typed)]
                )
                ratios.setdefault((name, output), []).extend(found)
                if case is not None:
                    case.typed(output, found[0] if found else None)
            for output in spec.outputs:
                truth = spec.truths[index][output]
                error = pool_grader.difference(output, prediction[output], truth)
                u = spec.u_at(index, output)
                if u > 0:
                    ratios.setdefault((name, output), []).append(error / u)
                else:
                    raw.setdefault((name, output), []).append(error)
                if case is not None:
                    case.output(output, error, u, truth, prediction[output])
    return ratios, raw, invalid


def _case_ratios(extra, case_predict, ratios, invalid, outputs, rule=None, sink=None):
    # Adds the in-range case set's |err|/U into ``ratios`` (by its class), counting invalid answers. ``sink``: as `_ratios`
    # (source 1, case index = the case's position in the set).
    rows = [dict(inputs) for _name, inputs, _t, _u in extra.cases]
    answers = case_predict(rows)
    _require(
        type(answers) is list and len(answers) == len(rows),
        "accuracy_prediction_invalid",
    )
    typed = set(typed_map(rule)) if rule is not None else set()
    for position, ((name, _inputs, truths, u), answer) in enumerate(
        zip(extra.cases, answers)
    ):
        case = None if sink is None else sink.case(1, -1, position, name)
        outputs.setdefault(name, set()).update(truths)
        if typed and type(answer) is dict:
            # the case set holds numeric truths only: a typed output's answer is not graded here
            answer = {k: v for k, v in answer.items() if k not in typed}
        if not _case_answer_valid(answer, truths):
            invalid[name] = invalid.get(name, 0) + 1
            if case is not None:
                case.invalid()
            continue
        for output, truth in truths.items():
            # a scalar: |a - t| / U exactly as before; a registered waveform: its registered error (shape_error) / U (B6)
            error = pool_grader.difference(output, answer[output], truth)
            ratios.setdefault((name, output), []).append(error / u[output])
            if case is not None:
                case.output(output, error, u[output], truth, answer[output])


def _case_answer_valid(answer, truths):
    """Whether a model's answer can be graded on a case. A case with only scalar truths: exactly the target check
    (`pool_grader._valid_prediction`). A case naming a registered WAVEFORM output (B6): each truth output is present and
    valid (a waveform with a shape), and the derive's other keys are not graded here, so an OC case is not refused for the
    torque scalars the same derive also returns."""
    if not any(output in pool_grader._WAVEFORMS for output in truths):
        return pool_grader._valid_prediction(answer, tuple(truths))
    return type(answer) is dict and all(
        output in answer and pool_grader._value_ok(output, answer[output])
        for output in truths
    )


def _headroom_row(rule, name, output, values):
    """A headroom version's record columns for one (class, output): admitted or not, and for an admitted cell its class
    error E_c (geometric mean of the floored |err| / U over every case of the exam) and skill S_c. Custody only.
    """
    if rule.scoring != "headroom":
        return {}
    family = rule.cells.family_of(name)
    key = (family, name, output)
    if key not in rule.cells.scored:
        return {"admitted": False, "class_error_u": None, "skill": None}
    if output in typed_map(rule):
        # a typed output's class error here is over B only (the gate's view, S7); its score is the two-part cell value
        error = (
            math.exp(statistics.fmean(math.log(max(v, 1.0)) for v in values))
            if values
            else None
        )
        return {
            "admitted": True,
            "class_error_u": error,
            "skill": None,
            "typed": tso.RULE_ID,
        }
    if not values:
        return {"admitted": True, "class_error_u": None, "skill": None}
    if getattr(rule, "cell_error", None) == "arithmetic":
        error = statistics.fmean(floored(rule, v) for v in values)
    else:
        error = math.exp(statistics.fmean(math.log(floored(rule, v)) for v in values))
    return {
        "admitted": True,
        "class_error_u": error,
        "skill": skill(rule, rule.cells.anchor(key), error),
    }


def accuracy_record(specs, predict, plan, rule, case_predict=None, case_sink=None):
    """The custody accuracy record of one graded model (see the module docstring) and the gate verdict.

    ``{"schema", "rows": [{"class", "range", "family", "output", "scored", "n", "median", "p90", "max", "n_exact",
    "max_abs_exact", "verdict"}], "gate": {"statistic", "passed"}}`` in the plan's class order, then output name order.
    ``verdict`` is "PASS" / "FAIL" for in-range rows and None otherwise; the gate passes only when every in-range row
    passes (a row without a number, or a class holding an invalid answer, fails: fail closed). ``n_invalid`` counts a
    class's invalid answers. The thresholds themselves are the rule's, not repeated here.

    ``case_predict(rows)`` answers the registered in-range case set's input rows (derived outputs per row, or None for an
    invalid answer); its classes follow the plan's, in name order (a class the plan also holds merges with it).

    ``case_sink`` (LL2, owner LL-A 23 Nov 2026; default None) is a `case_errors.Sink` that receives every answered case's
    per-output error as it is measured, for the per-case custody file. Write-only: the record and the gate are the same
    with or without it.
    """
    check_rule(rule)
    _require(rule.cells is not None, "scoring_cells_not_attached")
    ranges = class_ranges(specs, plan)
    ratios, raw, invalid = _ratios(
        [(spec, plan.class_of(spec.target_id)) for spec in specs],
        predict,
        ranges,
        rule,
        case_sink,
    )
    scored = {(c, o) for _f, c, o in rule.cells.scored}
    outputs = {}
    for spec in specs:
        outputs.setdefault(plan.class_of(spec.target_id), set()).update(
            spec.outputs + _typed_names(spec)
        )
    order = [name for name in plan.classes if name in ranges]
    if rule.in_range is not None:
        _require(case_predict is not None, "in_range_cases_need_the_exam_table")
        _case_ratios(
            rule.in_range, case_predict, ratios, invalid, outputs, rule, case_sink
        )
        for name in rule.in_range.classes():
            ranges.setdefault(name, IN_RANGE)
            if name not in order:
                order.append(name)
    rows, passed = [], True
    for name in order:
        for output in sorted(outputs[name]):
            summary = _summary(ratios.get((name, output), []))
            exact = raw.get((name, output), [])
            verdict = None
            if ranges[name] == IN_RANGE and not _report_only(rule, name, output):
                value, threshold = summary[rule.gate_statistic], _gate_threshold(
                    rule, output
                )
                ok = (
                    not exact
                    and not invalid.get(name)
                    and value is not None
                    and _is_number(threshold)
                    and value <= threshold * (1 + GATE_TIE_RTOL)
                )
                if output in typed_map(rule) and value is None:
                    # S7: an empty B adds nothing to the gate (a state mismatch is charged in the EVENT part)
                    ok = not invalid.get(name) and _is_number(threshold)
                verdict = "PASS" if ok else "FAIL"
                passed = passed and ok
            rows.append(
                {
                    "class": name,
                    "range": ranges[name],
                    "family": rule.cells.family_of(name),
                    "output": output,
                    "scored": (name, output) in scored,
                    **summary,
                    "n_exact": len(exact),
                    "max_abs_exact": max(exact) if exact else None,
                    "n_invalid": invalid.get(name, 0),
                    "verdict": verdict,
                    **_headroom_row(rule, name, output, ratios.get((name, output), [])),
                }
            )
    return {
        "schema": RECORD_SCHEMA,
        "rows": rows,
        "gate": {"statistic": rule.gate_statistic, "passed": passed},
    }


def _atom(rule, error, scale):
    """A cell's case score: the registered A_gen atom benefit(|err| / scale), with the scale tightened by the registered
    A multiplier when ``cell_scale`` says so (`pool_proof_grid.tighten`: 1 / (1 + m x)).
    """
    if rule.cell_scale == "agen_scales_x_a_multiplier":
        return benefit(rule.a_multiplier * error / scale)
    return benefit(error / scale)


def target_cells(spec, predict, scales, plan, rule):
    """One target's contribution to its set's scored cells: ``{(family, class, output): (sum of case atoms, cases)}``
    over its reserved slice (empty when its class holds no scored cell). Sums, so a set's cell mean is the pooled mean
    over its targets' cases, and a target bootstrap recomposes it exactly (`compose`).
    """
    check_rule(rule)
    _require(rule.cells is not None, "scoring_cells_not_attached")
    headroom = rule.scoring == "headroom"
    _require(
        headroom
        or rule.cell_scale != "agen_scales_x_a_multiplier"
        or (_is_number(rule.a_multiplier) and rule.a_multiplier > 0),
        "cell_scale_needs_the_registered_a_multiplier",
    )
    name = plan.class_of(spec.target_id)
    # only the cells whose output this target carries, a typed-state output included (`attach_cells`: a cell is graded
    # over its carriers)
    carried = set(spec.outputs) | (set(_typed_names(spec)) & set(typed_map(rule)))
    cells = [(f, o) for f, c, o in rule.cells.scored if c == name and o in carried]
    if not cells or not spec.agen:
        return {}
    for _family, output in cells:
        _require(
            headroom or (_is_number(scales.get(output)) and scales[output] > 0),
            "agen_scales_must_cover_the_scored_outputs",
        )
    batch = predict(spec.conditions, [list(spec.designs[i]) for i in spec.agen])
    _require(
        type(batch) is list and len(batch) == len(spec.agen),
        "agen_prediction_invalid",
    )
    typed = typed_map(rule)
    sums = {
        (family, name, output): ([tso.ZERO, 0] if output in typed else [0.0, 0])
        for family, output in cells
    }
    for index, prediction in zip(spec.agen, batch):
        _require(
            _valid(prediction, spec, rule),
            "agen_prediction_invalid",
        )
        for family, output in cells:
            if output in typed:
                entry = sums[(family, name, output)]
                entry[0] = tso.add(
                    entry[0],
                    tso.case_sums(
                        typed[output],
                        *_typed_case(spec, index, prediction, typed[output]),
                    ),
                )
                entry[1] += 1
                continue
            error = pool_grader.difference(
                output, prediction[output], spec.truths[index][output]
            )
            entry = sums[(family, name, output)]
            if headroom:
                # ln of the error in U, floored at 1 U (the reference resolves nothing finer), capped where registered
                entry[0] += _case_atom(rule, error / spec.u_at(index, output))
            else:
                entry[0] += _atom(rule, error, scales[output])
            entry[1] += 1
    return {key: (total, n) for key, (total, n) in sums.items()}


def design_cells(specs, predict, scales, plan, rule):
    """A set's `target_cells` split by DESIGN: ``[(class, sums), ...]``, one per distinct design of a class (the design
    vector, as `check_parts` counts designs), in the targets' own order. A design asked at several conditions, in one
    target or in several, is one unit, and several designs of one target are several. The sums add up to the targets'
    own, so the composed value is the same; only what a resample draws changes.
    """
    units, typed = {}, typed_map(rule)
    for spec in specs:
        name = plan.class_of(spec.target_id)
        by_design = {}
        for index in spec.agen or ():
            by_design.setdefault(tuple(spec.designs[index]), []).append(index)
        for design, indices in by_design.items():
            cells = target_cells(
                replace(spec, agen=tuple(indices)),
                predict,
                scales,
                plan,
                rule,
            )
            if not cells:
                continue
            held = units.setdefault((name, design), {})
            for cell, (total, n) in cells.items():
                if cell in held:
                    before, count = held[cell]
                    total = (
                        tso.add(before, total) if cell[2] in typed else before + total
                    )
                    n += count
                held[cell] = (total, n)
    return [(name, sums) for (name, _design), sums in units.items()]


def _family_cells(contributions, rule):
    """``{family: [cell value, ...]}`` of `compose`: each cell the pooled mean of its case atoms (headroom: the skill
    S_c of the geometric mean exp(mean ln e) against the cell's anchor), kept under its family when it has a case.
    """
    headroom = rule is not None and rule.scoring == "headroom"
    typed = typed_map(rule) if rule is not None else {}
    pooled = {}
    for contribution in contributions:
        for key, (total, n) in contribution.items():
            entry = pooled.setdefault(key, [tso.ZERO if key[2] in typed else 0.0, 0])
            entry[0] = tso.add(entry[0], total) if key[2] in typed else entry[0] + total
            entry[1] += n
    families = {}
    for key, (total, n) in sorted(pooled.items()):
        if n and key[2] in typed:
            # S3-S5: the two-part value; None (neither part admitted for this answer) leaves the cell unscored
            m_anchor, value_anchor, r_anchor = rule.cells.typed_anchor(key)
            value = tso.combine(
                typed[key[2]],
                total,
                m_anchor=m_anchor,
                value_anchor=value_anchor,
                r_anchor=r_anchor,
            )
            if value is not None:
                families.setdefault(key[0], []).append(value)
        elif n:
            value = (
                skill(rule, rule.cells.anchor(key), cell_error(rule, total, n))
                if headroom
                else total / n
            )
            families.setdefault(key[0], []).append(value)
    return families


def family_means(contributions, rule=None):
    """``{family: value}``: each family (a registered PART under SCORING-3PART-ACCURACY) the mean of its cells with a
    case, exactly the per-family means `compose` averages; ``{}`` when no cell has a case. Custody reads (learning gain,
    model-eval 10222) take the parts from here, so a part value is the number the score composes.
    """
    return {
        family: statistics.fmean(cells)
        for family, cells in sorted(_family_cells(contributions, rule).items())
    }


def compose(contributions, rule=None):
    """A set's family value from its targets' `target_cells`: each cell the pooled mean of its case atoms (headroom: the
    skill S_c of the geometric mean exp(mean ln e) against the cell's anchor), each family the mean of its cells with a
    case, the value the equal-weight mean over the families with a cell. None when no cell has a case (only a resample
    can draw that; the grade's structure check refuses it for a set).
    """
    means = family_means(contributions, rule)
    if not means:
        return None
    return statistics.fmean(means.values())


def family_value(specs, predict, scales, plan, rule):
    """One set's physics accuracy value, which IS its A (``enters == "a"``): for each scored (family, class, output)
    cell, the mean over the class's reserved cases in `specs` of the cell atom (`_atom`); each family the mean of its
    scored cells; the value the equal-weight mean over the surviving families (a family with a scored cell). Report-only
    cells never enter."""
    contributions = [target_cells(spec, predict, scales, plan, rule) for spec in specs]
    present = {key for c in contributions for key, (_t, n) in c.items() if n}
    _require(present == set(rule.cells.scored), "scoring_cell_without_cases_in_a_set")
    value = compose(contributions, rule)
    # only a typed cell can leave a graded set with no scored cell (neither part admitted for this answer)
    _require(value is not None, "physics_value_has_no_scored_cell_in_a_set")
    return value


__all__ = [
    "ACCURACY_GATE",
    "AD_SPLIT_BUILT",
    "CELL_SCALES",
    "ENTERS",
    "GATE_CASES",
    "HEADROOM_SCHEMA",
    "IN_RANGE_CASES_SCHEMA",
    "RECORD_SCHEMA",
    "SCORINGS",
    "SCORING_CELLS_SCHEMA",
    "SKILL_FORMS",
    "STATISTICS",
    "TOTAL_RULES",
    "CellMap",
    "HeadroomAdmission",
    "InRangeCases",
    "PhysicsRefused",
    "PhysicsRule",
    "accuracy_record",
    "attach_cells",
    "cell_map",
    "cell_map_bytes",
    "check_rule",
    "class_ranges",
    "compose",
    "family_means",
    "family_value",
    "headroom_admission",
    "in_range_cases",
    "skill",
    "target_cells",
]
