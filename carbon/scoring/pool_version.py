"""A pool-graded version's adapter: the Challenge's sealed v2 adapter with the pool measure (M2).

`PoolVariant` is a `physical_dual_pack.Variant` of the Challenge's sealed adapter whose `measure` is
`pool_exam.measure_pool` around the Challenge's own sealed `measure`, so `physical_dual_pack.produce` and the dual
`score` are unchanged. Its registered mandatory gates are the sealed grader's native ones plus `physics_pool` and
`speed`.

Exam material (M3, built in custody from the signed Phase-1 set): the sealed pack's bank carries the pool rows as
cohort `pool_design` (inputs only), and its `definition` carries the pools' truths under the key `pool`:
`{"sets": [[<carbon.pool.v1 document>, ...], ...]}`. The definition is private to the grading host.

The owner's constants (B, s_h, the honesty reduction, the A and A_gen scales, how A_gen enters A) are read from
`scripts/validator_host_classes/pool_constants.json`, where each is HUMAN_INPUT until the owner picks it from the per-Challenge owner sheet. A
version with any HUMAN_INPUT refuses to grade: no default, never a guess.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

from carbon.challenge_kit import standin_rows
from carbon.scoring import physical_dual_pack as physical
from carbon.scoring import pool_adapters, pool_exam, pool_grader
from carbon.scoring import pool_proof_suite as suite
from carbon.scoring.probe_design import POOL_COHORT

#: Outside `carbon/` (beside the host-class records): the worker image's source digest is the git listing of the build
#: inputs, `carbon/` among them, so an owner-constant write inside it would move the image id and every pack bound to it.
#: Only the host reads it (registered_policies / registered_a_multiplier at grade time); no worker module does.
CONSTANTS = (
    Path(__file__).resolve().parents[2]
    / "scripts"
    / "validator_host_classes"
    / "pool_constants.json"
)
SCHEMA = "carbon.pool.constants.v1"
HUMAN_INPUT = "HUMAN_INPUT"
POOL_KEY = "pool"
#: Optional material field: per-probe-group reference slopes a version anchors one response input on (F02 2.5).
RESPONSE_REFERENCE = "response_reference"
#: Optional material fields, NEW versions only, both or neither: the coverage-plan class map (`pool_grader.coverage_plan`
#: document) whose sha256 the version's constants register as ``coverage_plan_sha256``, and the coverage plan package's
#: SHA256SUMS text (registered as ``coverage_plan_sums_sha256``) that must list it. Custody: the map names targets.
COVERAGE_PLAN = "coverage_plan"
COVERAGE_PLAN_SUMS = "coverage_plan_sums"
#: Optional material field, NEW versions with a ``variant_rule`` only: ``{target_id: [{"start": [...], "seed": int}, ...]}``,
#: one private start and seed per `pool_grader.variant_slots` slot of each target, derived in custody like the targets'
#: own. Custody: it names targets.
VARIANT_STARTS = "variant_starts"
#: Optional material field, NEW versions with a registered ``physics`` rule only: the scoring-cell document
#: (`pool_physics_score.cell_map`) whose sha256 the rule registers. Custody: it names classes.
SCORING_CELLS = "scoring_cells"
#: Optional material field, NEW versions whose physics rule registers ``in_range_cases_sha256`` only: the sealed in-range
#: case set (`pool_physics_score.in_range_cases`). Custody: hidden truths.
IN_RANGE_CASES = "in_range_cases"
#: Optional material field, NEW versions with a registered ``menu`` block only: the sealed menu tasks
#: (`pool_menu.load_tasks`: per task its problem, duties and carbon.d-menu.v1 record). Custody: hidden truths.
MENU = "menu"
#: Optional material field, NEW versions whose physics rule registers ``region_sha256`` only: the SIGNED region document
#: (``extended`` bounds per input) whose canonical sha256 it registers; the official derive grades inside it
#: (`cooling_region`, B5). Custody: hidden bounds.
REGION = "region"
#: Optional material field, NEW versions whose constants register a ``confirmation`` only (owner CROWN-CONFIRMATION-SET):
#: the sealed confirmation sets, shaped exactly as ``sets`` (groups of `pool_grader` pool documents), whose canonical
#: sha256 (`confirmation_sets_sha256`) the constants register. Their designs are plain pool rows of the bank (nothing
#: marks them), answered in the same inference; their number is private, for the crown only. Custody: hidden truths.
CONFIRMATION_SETS = "confirmation_sets"
#: Optional material field, NEW versions whose constants register a ``decision`` only (owner DECISION-SET-SEALED): the
#: sealed decision sets of the trust test, shaped exactly as ``sets``, whose canonical sha256 (`decision_sets_sha256`) the
#: constants register. Plain pool rows of the bank (nothing marks them), answered in the same inference; kept only as
#: per-case errors (`case_errors` source 3), never scored or shown. Custody: hidden truths.
DECISION_SETS = "decision_sets"
#: Optional material field, pool-only versions whose binding carries a ``law_gate`` only: the private law probes
#: (`pool_law_probes`). Custody: which rows are probes.
LAW_PROBES = "law_probes"
#: Optional material fields, NEW versions whose constants register a ``gates`` block only (door-code 13169), both or
#: neither: the sealed gate facts (a JSON object) and the gate sampler (`GATE_SAMPLER_SCHEMA`: rows of non-negative shares
#: summing to 1), each pinned by its canonical sha256 (`gate_document_sha256`) at ``gates.facts_sha256`` and
#: ``gates.sampler_sha256``; `relation_gate_grade.registered` loads both. Data only: no code runs from the pack. Custody.
GATE_FACTS = "gate_facts"
GATE_SAMPLER = "gate_sampler"
GATE_SAMPLER_SCHEMA = "carbon.pool.gate-sampler.v1"
#: The leaves of a registered ``gates`` block.
GATE_LEAVES = ("facts_sha256", "sampler_sha256")
_OPTIONAL_MATERIAL_KEYS = {
    GATE_FACTS,
    GATE_SAMPLER,
    CONFIRMATION_SETS,
    DECISION_SETS,
    MENU,
    REGION,
    RESPONSE_REFERENCE,
    COVERAGE_PLAN,
    COVERAGE_PLAN_SUMS,
    VARIANT_STARTS,
    SCORING_CELLS,
    IN_RANGE_CASES,
    LAW_PROBES,
}
MATERIAL_SCHEMA = "carbon.pool.sealed-material.v1"
_MATERIAL_KEYS = {
    "schema",
    "kind",
    "version",
    "input_names",
    "design_names",
    "input_dtype",
    "set_digest",
    "sets",
}
#: The native record of every pool row: nothing names its target (grouping stays in the pool documents).
POOL_RECORD = {"kind": "pool_design"}
#: Challenge id -> the practice-grid kind `pool_adapters` dispatches on.
KINDS = {
    "f08-ribbed-bracket": "f08",
    "f02": "f02",
    "electric-motor-magnetics": "motor",
    "chip-cold-plate": "cooling",
}


class PoolConstantsNotRegistered(pool_exam.ExamRefused):
    """A constant the owner has not picked: the version refuses to grade (Carbon's gap, never a candidate's)."""


def _picked(value):
    if value == HUMAN_INPUT:
        raise PoolConstantsNotRegistered("pool_constants_not_registered")
    return value


def registered_a_multiplier(challenge_id, version, *, path=CONSTANTS):
    """The owner's A-leg tightening m of the version (1 = the sealed grader's registered scale; the sheet's
    ``A multiplier``), or `PoolConstantsNotRegistered`. A positive finite number, never defaulted.
    """
    try:
        document = standin_rows.constants_document(path)
        if document["schema"] != SCHEMA:
            raise ValueError
        value = _picked(
            document["versions"][f"{challenge_id} {version}"]["a_multiplier"]
        )
    except pool_exam.ExamRefused:
        raise
    except (OSError, ValueError, KeyError, TypeError):
        raise PoolConstantsNotRegistered(
            "pool_constants_unregistered_version"
        ) from None
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise PoolConstantsNotRegistered("pool_constants_malformed")
    return float(value)


def _pick_rule(value):
    """The registered design rule ``{"kind": "top_k", "k": k}`` (k picked by the owner, never defaulted) or None."""
    if value is None:
        return None
    if type(value) is not dict or set(value) != {"kind", "k"}:
        raise PoolConstantsNotRegistered("pool_constants_malformed")
    return {"kind": _picked(value["kind"]), "k": _picked(value["k"])}


def _d_aggregate(value):
    """The registered D aggregation of a new version (``balanced_region_mean``) or None; never defaulted when present."""
    return None if value is None else _picked(value)


#: Absent from a registration (every registered version): its field is None.
_ABSENT = object()


def _a_gen_aggregate(value):
    """The registered A_gen aggregation of a new version, or None when the key is absent (every registered version). When
    present it has no default: HUMAN_INPUT refuses, and so does a null (only an absent key is the plain mean).
    """
    if value is _ABSENT:
        return None
    if value is None:
        raise PoolConstantsNotRegistered("pool_constants_malformed")
    return _picked(value)


def _min_class_cases(value):
    """The registered N of a new version's out-of-range A_gen (``a_gen_min_class_cases``, OWNER-ACCURACY-OOD-MIN-01 item
    1, set in the version plan), or None when the key is absent (every registered version). Present, it has no default:
    a null or HUMAN_INPUT refuses, and anything but an int >= 1 refuses."""
    if value is _ABSENT:
        return None
    value = _picked(value)
    if type(value) is not int or value < 1:
        raise PoolConstantsNotRegistered("pool_constants_malformed")
    return value


def _coverage_plan_sha256(value):
    """A registered sha256 (64 hex) of a new version's coverage plan (its class map, or its package's SHA256SUMS), or None
    when the key is absent."""
    if value is _ABSENT:
        return None
    if value is None:
        raise PoolConstantsNotRegistered("pool_constants_malformed")
    return _picked(value)


def _coverage_class_vocabulary(value):
    """A new version's registered admission class vocabulary (X-1: a list of unique non-empty class names) as a tuple,
    or None when the key is absent (every other version: the geometric-v1 check, unchanged). Present, it has no default:
    a null, HUMAN_INPUT or anything but a non-empty list of unique non-empty strings refuses.
    """
    if value is _ABSENT:
        return None
    value = _picked(value)
    if (
        type(value) is not list
        or not value
        or not all(type(c) is str and c for c in value)
        or len(set(value)) != len(value)
    ):
        raise PoolConstantsNotRegistered("pool_constants_malformed")
    return tuple(value)


def _variant_rule(value):
    """The registered neighbour-task rule of a new version (`pool_grader.OptimizerPolicy.variant_rule`), or None when the
    key is absent (every registered version). Present, it has no default: a null refuses, and so does HUMAN_INPUT
    anywhere in it (the limits per Challenge, the minimum of valid variants, the shifts beyond the record's starting
    value are the owner's)."""
    if value is _ABSENT:
        return None
    if value is None:
        raise PoolConstantsNotRegistered("pool_constants_malformed")
    value = _picked(value)
    if type(value) is dict:
        for item in value.values():
            _picked(item)
            if type(item) in (list, tuple):
                for element in item:
                    _picked(element)
    return value


def _physics(value):
    """A new version's registered physics rule (`pool_physics_score.PhysicsRule`), or None when the key is absent (every
    registered version). Present, it has no default: ``{"cells_sha256", "gate_statistic", "gate_threshold", "gate_cases",
    "enters", "ad_split", "total_rule"}`` plus, for the 5 Nov cell scoring, ``"cell_scale"``, or, with ``"scoring":
    "headroom"`` (owner 6 Nov), ``"skill_form", "h_min", "h_lo", "n_min"`` and no cell scale (``cells_sha256`` then names
    the sealed headroom admission document). Optional: ``"in_range_cases_sha256"``, ``"target_kind"`` (R1:
    ``"accuracy_only"``, `pool_physics_score.TARGET_KINDS`; absent = today's targets) and ``"region_sha256"`` (B5: the
    signed region the derive grades inside; absent = the TRAIN box). A null or HUMAN_INPUT anywhere in it refuses (the
    values are the owner's).
    A headroom rule may also register ``"typed_outputs"``: a non-empty list of typed-state outputs (BT 3.2, rule
    bt32-threshold-recovery-two-part.v1), each exactly ``{"output", "kind", "rule", "threshold_c", "band_output",
    "band_u", "value_u", "event_weight"}`` (`typed_state_output.TypedOutput`); absent = none (every other version).
    ``"report_only_cells"`` (either scoring): a non-empty list of ``[class, output]`` pairs recorded but never gated or
    scored in that class (`pool_physics_score.PhysicsRule.report_only_cells`); absent = none.
    Either scoring may register ``"report_only_outputs"``: a non-empty list of output names that are recorded but never
    gated or scored (`pool_physics_score.PhysicsRule.report_only_outputs`); absent = none (every other version).
    ``"parts"`` (either scoring): ``{family: minimum designs}``, every scored family the version has and no other, each with
    its least number of distinct hidden designs (`pool_physics_score.PhysicsRule.parts`); absent = none (every other
    version: an empty family is then simply absent). A headroom rule may register ``"row_cap_u"``: the largest error, in
    U, one case adds to its cell (`pool_physics_score.PhysicsRule.row_cap_u`); absent = no cap (every other version).
    A headroom rule may register ``"floor_u"``: the cell score's floor in U, 0 < floor_u <= 1
    (`pool_physics_score.PhysicsRule.floor_u`); absent = 1 U (every other version). A headroom rule may register
    ``"admission_tests"``: a non-empty list of admission tests in H, C, O, R, V order
    (`pool_physics_score.PhysicsRule.admission_tests`); absent = all five (every other version). A headroom rule may
    register ``"cell_error": "arithmetic"`` and (``a_only``) ``"cell_low"`` in [-1, 0) (`PhysicsRule.cell_error`,
    `PhysicsRule.cell_low`); absent = the geometric mean and cells clipped at 0 (every other version).
    """
    from carbon.scoring import pool_physics_score, typed_state_output

    if value is _ABSENT:
        return None
    value = _picked(value)
    required = {
        "cells_sha256",
        "gate_statistic",
        "gate_threshold",
        "gate_cases",
        "enters",
        "ad_split",
        "total_rule",
    }
    if type(value) is not dict:
        raise PoolConstantsNotRegistered("pool_constants_malformed")
    headroom = value.get("scoring") == "headroom"
    if headroom:
        required = required | {"scoring", "skill_form", "h_min", "h_lo", "n_min"}
    else:
        required = required | {"cell_scale"}
    # optional: a registered in-range case set (absent = none) and target kind (absent = today's multi-design targets;
    # Validator-2B M-1); headroom registers no cell scale
    allowed = (
        required
        | {
            "in_range_cases_sha256",
            "target_kind",
            "region_sha256",
            "report_only_outputs",
            "report_only_cells",
            "parts",
        }
        | (
            {
                "typed_outputs",
                "row_cap_u",
                "floor_u",
                "admission_tests",
                "cell_error",
                "cell_low",
                "anchor_floor_u",
            }
            if headroom
            else {"scoring"}
        )
    )
    if not required <= set(value) <= allowed:
        raise PoolConstantsNotRegistered("pool_constants_malformed")
    for item in value.values():
        if item is None:
            raise PoolConstantsNotRegistered("pool_constants_not_registered")
        _picked(item)
        if type(item) is dict:
            for inner in item.values():
                _picked(inner)
    if "typed_outputs" in value:
        value = dict(
            value,
            typed_outputs=_typed_outputs(value["typed_outputs"], typed_state_output),
        )
    if "report_only_outputs" in value:
        names = value["report_only_outputs"]
        if type(names) is not list or not names:
            raise PoolConstantsNotRegistered("pool_constants_malformed")
        for name in names:
            _picked(name)
        value = dict(value, report_only_outputs=tuple(names))
    if "report_only_cells" in value:
        pairs = value["report_only_cells"]
        if type(pairs) is not list or not pairs:
            raise PoolConstantsNotRegistered("pool_constants_malformed")
        for pair in pairs:
            if type(pair) is not list or len(pair) != 2:
                raise PoolConstantsNotRegistered("pool_constants_malformed")
            for part in pair:
                _picked(part)
        value = dict(value, report_only_cells=tuple(tuple(pair) for pair in pairs))
    if "admission_tests" in value:
        tests = value["admission_tests"]
        if type(tests) is not list or not tests:
            raise PoolConstantsNotRegistered("pool_constants_malformed")
        for name in tests:
            _picked(name)
        value = dict(value, admission_tests=tuple(tests))
    if "parts" in value:
        if type(value["parts"]) is not dict or not value["parts"]:
            raise PoolConstantsNotRegistered("pool_constants_malformed")
        value = dict(value, parts=tuple(sorted(value["parts"].items())))
    rule = pool_physics_score.PhysicsRule(
        **value, **({"cell_scale": None} if headroom else {})
    )
    try:
        pool_physics_score.check_rule(rule)
    except pool_physics_score.PhysicsRefused:
        raise PoolConstantsNotRegistered("pool_constants_malformed") from None
    return rule


def _typed_outputs(value, typed_state_output):
    """The registered typed-state outputs as a tuple of `typed_state_output.TypedOutput`; a null or HUMAN_INPUT in any
    field refuses (a U not yet receipted stays HUMAN_INPUT: the version cannot be graded).
    """
    fields = {f for f in typed_state_output.TypedOutput.__dataclass_fields__}
    if type(value) is not list or not value:
        raise PoolConstantsNotRegistered("pool_constants_malformed")
    out = []
    for entry in value:
        if type(entry) is not dict or set(entry) != fields:
            raise PoolConstantsNotRegistered("pool_constants_malformed")
        for item in entry.values():
            if item is None:
                raise PoolConstantsNotRegistered("pool_constants_not_registered")
            _picked(item)
        out.append(typed_state_output.TypedOutput(**entry))
    return tuple(out)


def _near_limit(value):
    """A new version's registered near-limit rule (`pool_grader.OptimizerPolicy.near_limit`), or None when the key is
    absent (every registered version: within-U points dropped). Present, it has no default: a null or HUMAN_INPUT
    anywhere in it refuses (the ramp shape is the owner's)."""
    if value is _ABSENT:
        return None
    if value is None:
        raise PoolConstantsNotRegistered("pool_constants_malformed")
    value = _picked(value)
    if type(value) is dict:
        for item in value.values():
            _picked(item)
    return value


def _d_zero(value):
    """A new version's registered engineer's-shortcut zero ``{"kind": "engineer_shortcut", "budget": B}`` (B the owner's, per
    version: HUMAN_INPUT refuses), or None when the key is absent (every registered version: the median zero).
    """
    if value is _ABSENT:
        return None
    value = _picked(
        value
    )  # a whole-value HUMAN_INPUT is "not registered", as for the neighbouring keys
    if type(value) is not dict or set(value) != {"kind", "budget"}:
        raise PoolConstantsNotRegistered("pool_constants_malformed")
    return {"kind": _picked(value["kind"]), "budget": _picked(value["budget"])}


def _menu(value):
    """A new version's registered menu D (`pool_menu.MenuRule`), or None when the key is absent (every registered
    version: D is the per-target pick, unchanged). Present, it has no default:
    ``{"records_sha256": {task_id: sha256}, "epoch": id, "aggregate": "mean", "rotation_days": n,
    "rowcheck": {"rel_tol", "abs_tol", "subset"}}`` plus an optional ``"min_tasks_exception"`` (an owner decision id,
    for fewer than `pool_menu.MIN_TASKS` tasks) and an optional ``"tasks_per_epoch"`` (the owner's k of the tasks
    scored per epoch, `pool_menu.draw_tasks`; absent = every task) and an optional ``"ranking"`` (``backoff_u`` =
    menu_top5_v1, the default; ``original_limits`` = menu_top5_v2, back-off 0) and an optional ``"d_form"``
    (``share``, the default; ``regret_u`` = menu_top5_v3 with ``original_limits``, which needs the owner's ``"k"``) and
    an optional ``"limit_band"`` (``none``, the default; ``borderline_1u`` = menu_top5_v4 with ``original_limits`` and
    ``regret_u``: owner MOTOR19-MENUS-TO-LIMIT, menus go to the limit); a null or HUMAN_INPUT refuses.
    """
    from carbon.scoring import pool_menu

    if value is _ABSENT:
        return None
    value = _picked(value)
    required = {"records_sha256", "epoch", "aggregate", "rotation_days", "rowcheck"}
    if type(value) is not dict or not (
        required
        <= set(value)
        <= required
        | {
            "min_tasks_exception",
            "tasks_per_epoch",
            "ranking",
            "d_form",
            "k",
            "limit_band",
        }
    ):
        raise PoolConstantsNotRegistered("pool_constants_malformed")
    if "tasks_per_epoch" in value and _picked(value["tasks_per_epoch"]) is None:
        raise PoolConstantsNotRegistered("pool_constants_malformed")
    rowcheck = _picked(value["rowcheck"])
    if type(rowcheck) is not dict or set(rowcheck) != {"rel_tol", "abs_tol", "subset"}:
        raise PoolConstantsNotRegistered("pool_constants_malformed")
    shas = _picked(value["records_sha256"])
    if type(shas) is not dict or not shas:
        raise PoolConstantsNotRegistered("pool_constants_malformed")
    for item in shas.values():
        _picked(item)
    rule = pool_menu.MenuRule(
        records_sha256=tuple(sorted(shas.items())),
        epoch=_picked(value["epoch"]),
        aggregate=_picked(value["aggregate"]),
        rotation_days=_picked(value["rotation_days"]),
        rowcheck=tuple(
            _picked(rowcheck[name]) for name in ("rel_tol", "abs_tol", "subset")
        ),
        min_tasks_exception=(
            _picked(value["min_tasks_exception"])
            if "min_tasks_exception" in value
            else None
        ),
        tasks_per_epoch=(
            _picked(value["tasks_per_epoch"]) if "tasks_per_epoch" in value else None
        ),
        ranking=(
            _picked(value["ranking"])
            if "ranking" in value
            else pool_menu.menu_score.RANKING_BACKOFF_U
        ),
        # an optional registered d form (``regret_u`` = menu_top5_v3 needs the owner's ``k``; absent = ``share``)
        d_form=(
            _picked(value["d_form"])
            if "d_form" in value
            else pool_menu.menu_score.D_SHARE
        ),
        k=_picked(value["k"]) if "k" in value else None,
        # an optional registered limit band (``borderline_1u`` = menu_top5_v4; absent = ``none``)
        limit_band=(
            _picked(value["limit_band"])
            if "limit_band" in value
            else pool_menu.menu_score.LIMIT_BAND_NONE
        ),
    )
    try:
        pool_menu.check_rule(rule)
    except pool_exam.ExamRefused:
        raise PoolConstantsNotRegistered("pool_constants_malformed") from None
    return rule


def registered_menu(challenge_id, version, *, path=CONSTANTS):
    """The version's registered menu rule, or None (no ``menu`` block)."""
    return registered_policies(challenge_id, version, path=path).menu


def _row_check(value):
    """A NEW accuracy-only version's ``"row_check"``: ``{"rel_tol", "abs_tol", "subset", "epoch"}`` as a
    `pool_menu.RowCheckRule`; None when the key is absent (every registered version). A null or HUMAN_INPUT refuses.
    """
    from carbon.scoring import pool_menu

    if value is _ABSENT:
        return None
    value = _picked(value)
    if type(value) is not dict or set(value) != {
        "rel_tol",
        "abs_tol",
        "subset",
        "epoch",
    }:
        raise PoolConstantsNotRegistered("pool_constants_malformed")
    rule = pool_menu.RowCheckRule(
        rowcheck=tuple(_picked(value[n]) for n in ("rel_tol", "abs_tol", "subset")),
        epoch=_picked(value["epoch"]),
    )
    try:
        return pool_menu.check_row_rule(rule)
    except pool_exam.ExamRefused:
        raise PoolConstantsNotRegistered("pool_constants_malformed") from None


def registered_row_rule(challenge_id, version, *, path=None):
    """The rule that carries the version's row-independence re-check (``rowcheck``, ``epoch``): its menu rule, or its
    `pool_menu.RowCheckRule` when it has no menu; None when it has neither."""
    where = {} if path is None else {"path": path}
    menu = registered_menu(challenge_id, version, **where)
    if menu is not None:
        return menu
    return registered_policies(challenge_id, version, **where).row_check


def _pool_only(value):
    """A NEW version's ``"pool_only": true`` (`pool_proof_suite.Policies.pool_only`); absent = False (every registered
    version). Only the JSON literal true registers it; anything else refuses."""
    if value is _ABSENT:
        return False
    if _picked(value) is not True:
        raise PoolConstantsNotRegistered("pool_constants_malformed")
    return True


def _confirmation(value):
    """A NEW version's confirmation set (owner CROWN-CONFIRMATION-SET, 25 Nov 2026): ``{"sets_sha256": <64 hex>}``, the
    fingerprint at open of its sealed confirmation sets (`confirmation_sets_sha256`); absent = None (every registered
    version, unchanged). HUMAN_INPUT refuses; so does any other shape.

    Optional ``"classes"``: the coverage-plan classes the confirmation sets hold, a non-empty list of distinct names in
    sorted order (model-eval 11249: RB 2.0's confirmation sets hold its hard and transfer classes, its limit part landed
    no case). Then every confirmation set holds exactly those classes and its number is the family value over the parts
    they make (`pool_exam._check_confirmation_sets`); absent = every class of the plan, as before.
    """
    if value is _ABSENT:
        return None
    value = _picked(value)
    digest = value.get("sets_sha256") if type(value) is dict else None
    if (
        not {"sets_sha256"} <= set(value) <= {"sets_sha256", "classes"}
        or type(digest) is not str
        or re.fullmatch(r"[0-9a-f]{64}", _picked(digest)) is None
    ):
        raise PoolConstantsNotRegistered("pool_constants_malformed")
    if "classes" not in value:
        return {"sets_sha256": digest}
    classes = _picked(value["classes"])
    if (
        type(classes) is not list
        or not classes
        or not all(type(name) is str and name for name in classes)
        or classes != sorted(set(classes))
    ):
        raise PoolConstantsNotRegistered("pool_constants_malformed")
    return {"sets_sha256": digest, "classes": tuple(classes)}


def _decision(value):
    """A NEW version's sealed decision set (owner DECISION-SET-SEALED, 25 Nov 2026): ``{"sets_sha256": <64 hex>}``, the
    fingerprint of its sealed decision sets (`decision_sets_sha256`); absent = None (every registered version,
    unchanged). Same form and refusals as `_confirmation`, without its ``"classes"`` (no grade reads a decision set's
    classes, so one registered refuses: nothing dead is registered)."""
    decision = _confirmation(value)
    if decision is not None and "classes" in decision:
        raise PoolConstantsNotRegistered("pool_constants_malformed")
    return decision


def confirmation_sets_sha256(groups):
    """The fingerprint of a version's sealed confirmation sets: the sha256 of their canonical JSON (the list of groups of
    pool documents exactly as the sealed material holds them). Registered at open (`_confirmation`); the full sets are
    published at close with the open set's publication."""
    return hashlib.sha256(_canonical(groups).encode()).hexdigest()


def decision_sets_sha256(groups):
    """The fingerprint of a version's sealed decision sets: the same canonical form as `confirmation_sets_sha256`."""
    return confirmation_sets_sha256(groups)


#: The only blocks an accuracy-only version registers, and the only optimizer leaves: what its grade reads. Every other key
#: (an optimizer budget, the honesty scale, A / C rules, A scales and multiplier, a menu) is a value no grade of it reads, so
#: one present is refused (v2 24 Nov 2026: nothing dead is registered). ``provisional`` and ``fit_breaker`` hold text and
#: conformance pointers, as in every version's row. ``confirmation`` is the crown's confirmation set (owner
#: CROWN-CONFIRMATION-SET, 25 Nov 2026), which a crown of an accuracy-only version reads.
_ACCURACY_ONLY_KEYS = frozenset(
    {
        "optimizer",
        "physics",
        "pool_only",
        "row_check",
        "confirmation",
        "decision",
        "provisional",
        "fit_breaker",
        # the multi-row law gates' sealed document pins (`registered_gates`), read by `relation_gate_grade.registered`
        "gates",
    }
)
_ACCURACY_ONLY_OPTIMIZER_KEYS = frozenset(
    {
        "coverage_plan_sha256",
        "coverage_plan_sums_sha256",
        "coverage_class_vocabulary",
    }
)


def _accuracy_only_policies(entry):
    """The policies of a version scored by accuracy alone (it registers ``row_check``): its physics block with
    ``total_rule`` a_only, headroom scoring and accuracy-only targets, its coverage plan, ``pool_only`` and its row check.
    Every policy its grade never reads is None, so a read of one fails instead of finding a number.
    """
    required = {"optimizer", "physics", "pool_only", "row_check"}
    if not required <= set(entry) <= _ACCURACY_ONLY_KEYS:
        raise PoolConstantsNotRegistered("pool_constants_malformed")
    optimizer = _picked(entry["optimizer"])
    if (
        type(optimizer) is not dict
        or not {
            "coverage_plan_sha256",
            "coverage_plan_sums_sha256",
        }
        <= set(optimizer)
        <= _ACCURACY_ONLY_OPTIMIZER_KEYS
    ):
        raise PoolConstantsNotRegistered("pool_constants_malformed")
    try:
        policies = suite.Policies(
            optimizer=pool_grader.OptimizerPolicy(
                budget=None,
                sigma0=None,
                population=None,
                coverage_plan_sha256=_coverage_plan_sha256(
                    optimizer["coverage_plan_sha256"]
                ),
                coverage_plan_sums_sha256=_coverage_plan_sha256(
                    optimizer["coverage_plan_sums_sha256"]
                ),
                coverage_class_vocabulary=_coverage_class_vocabulary(
                    optimizer.get("coverage_class_vocabulary", _ABSENT)
                ),
            ),
            honesty=None,
            agen_scales={},
            a_rule=None,
            c_rule=None,
            physics=_physics(entry["physics"]),
            pool_only=_pool_only(entry["pool_only"]),
            row_check=_row_check(entry["row_check"]),
            confirmation=_confirmation(entry.get("confirmation", _ABSENT)),
            decision=_decision(entry.get("decision", _ABSENT)),
        )
    except pool_exam.ExamRefused:
        raise
    except (KeyError, TypeError, ValueError):
        raise PoolConstantsNotRegistered("pool_constants_malformed") from None
    rule = policies.physics
    if (
        rule.total_rule != "a_only"
        or rule.scoring != "headroom"
        or rule.target_kind != "accuracy_only"
    ):
        raise PoolConstantsNotRegistered("pool_constants_malformed")
    return policies


def registered_policies(challenge_id, version, *, path=CONSTANTS):
    """The version's `pool_proof_suite.Policies` from the registered file, or `PoolConstantsNotRegistered`."""
    try:
        document = standin_rows.constants_document(path)
        if document["schema"] != SCHEMA:
            raise ValueError
        entry = document["versions"][f"{challenge_id} {version}"]
        if "row_check" in entry:
            return _network_cells(_accuracy_only_policies(entry), challenge_id, version)
        optimizer, honesty = entry["optimizer"], entry["honesty"]
    except PoolConstantsNotRegistered:
        raise
    except (OSError, ValueError, KeyError, TypeError):
        raise PoolConstantsNotRegistered(
            "pool_constants_unregistered_version"
        ) from None
    try:
        policies = suite.Policies(
            optimizer=pool_grader.OptimizerPolicy(
                budget=_picked(optimizer["budget"]),
                sigma0=_picked(optimizer["sigma0"]),
                population=_picked(optimizer["population"]),
                # optional: a registered version without a design rule keeps the single pick, unchanged
                pick_rule=_pick_rule(optimizer.get("pick_rule")),
                d_aggregate=_d_aggregate(optimizer.get("d_aggregate")),
                # optional, NEW versions only: absent is today's plain A_gen and no class map, unchanged
                a_gen_aggregate=_a_gen_aggregate(
                    optimizer.get("a_gen_aggregate", _ABSENT)
                ),
                # optional, NEW versions only (with "ood_class_mean"): the version plan's N, no default
                a_gen_min_class_cases=_min_class_cases(
                    optimizer.get("a_gen_min_class_cases", _ABSENT)
                ),
                coverage_plan_sha256=_coverage_plan_sha256(
                    optimizer.get("coverage_plan_sha256", _ABSENT)
                ),
                coverage_plan_sums_sha256=_coverage_plan_sha256(
                    optimizer.get("coverage_plan_sums_sha256", _ABSENT)
                ),
                # optional, NEW versions only (X-1): absent is the geometric-v1 class check, unchanged
                coverage_class_vocabulary=_coverage_class_vocabulary(
                    optimizer.get("coverage_class_vocabulary", _ABSENT)
                ),
                # optional, NEW versions only: absent is today's D, bit for bit
                variant_rule=_variant_rule(optimizer.get("variant_rule", _ABSENT)),
                # optional, NEW versions only: absent is today's median zero, unchanged
                d_zero=_d_zero(optimizer.get("d_zero", _ABSENT)),
                # optional, NEW versions only: absent is today's within-U drop, unchanged
                near_limit=_near_limit(optimizer.get("near_limit", _ABSENT)),
            ),
            honesty=pool_grader.HonestyPolicy(
                scale=_picked(honesty["scale"]), reduction=_picked(honesty["reduction"])
            ),
            agen_scales=dict(_picked(entry["agen_scales"])),
            a_rule=dict(_picked(entry["a_rule"])),
            c_rule=dict(_picked(entry["c_rule"])),
            # optional, NEW versions only: absent is no physics scoring (no accuracy gate, no record), unchanged
            physics=_physics(entry.get("physics", _ABSENT)),
            # optional, NEW versions only: absent is today's per-target pick D, unchanged
            menu=_menu(entry.get("menu", _ABSENT)),
            # optional, NEW versions only: absent is a version with a sealed grid (a base measure), unchanged
            pool_only=_pool_only(entry.get("pool_only", _ABSENT)),
            # optional, NEW versions only: absent is no confirmation set, unchanged
            confirmation=_confirmation(entry.get("confirmation", _ABSENT)),
            # optional, NEW versions only: absent is no decision set, unchanged
            decision=_decision(entry.get("decision", _ABSENT)),
        )
        if policies.decision is not None and policies.physics is None:
            # the decision cases' errors are measured by the physics rule: a version without one has none
            raise PoolConstantsNotRegistered("pool_constants_malformed")
        if policies.confirmation is not None and policies.physics is None:
            # the confirmation number is the physics family value on its rows: a version without one has none
            raise PoolConstantsNotRegistered("pool_constants_malformed")
        if (
            policies.menu is not None
            and policies.physics is not None
            and policies.physics.total_rule == "a_only"
        ):
            # an A-only total has no D for a menu to score
            raise PoolConstantsNotRegistered("pool_constants_malformed")
        if policies.pool_only and (policies.physics is None or policies.menu is None):
            # a pool-only version's A is its physics A and its D its menu D: without either it has no total (an
            # accuracy-only version has no D: `_accuracy_only_policies`)
            raise PoolConstantsNotRegistered("pool_constants_malformed")
        pool_grader._check_policies(policies.optimizer, policies.honesty)
    except pool_exam.ExamRefused:
        raise
    except (KeyError, TypeError, ValueError):
        raise PoolConstantsNotRegistered("pool_constants_malformed") from None
    return _network_cells(policies, challenge_id, version)


def _network_cells(policies, challenge_id, version):
    """``policies`` with the pack pins this door binds (`testnet_fixture_admission.bound_pins`): the registered ones, or
    on an EXPLICITLY testnet door a version's testnet pack pins (its fixture admission, coverage plan, plan SUMS and
    confirmation sets); a registered row naming any testnet pin refuses typed. Unchanged for every other version.
    """
    from dataclasses import replace

    from carbon.scoring import testnet_fixture_admission as fixture

    physics = getattr(policies, "physics", None)
    optimizer = policies.optimizer
    confirmation = getattr(policies, "confirmation", None)
    registered = {
        "cells_sha256": None if physics is None else physics.cells_sha256,
        "coverage_plan_sha256": optimizer.coverage_plan_sha256,
        "coverage_plan_sums_sha256": optimizer.coverage_plan_sums_sha256,
        "confirmation_sets_sha256": (
            None if confirmation is None else confirmation["sets_sha256"]
        ),
        "in_range_cases_sha256": (
            None if physics is None else physics.in_range_cases_sha256
        ),
    }
    try:
        bound = fixture.bound_pins(challenge_id, version, registered)
    except fixture.FixtureAdmissionRefused as refused:
        raise PoolConstantsNotRegistered(str(refused)) from None
    if bound == registered:
        return policies
    changes = {
        "optimizer": replace(
            optimizer,
            coverage_plan_sha256=bound["coverage_plan_sha256"],
            coverage_plan_sums_sha256=bound["coverage_plan_sums_sha256"],
        )
    }
    if physics is not None:
        changes["physics"] = replace(
            physics,
            cells_sha256=bound["cells_sha256"],
            in_range_cases_sha256=bound["in_range_cases_sha256"],
        )
    if confirmation is not None:
        changes["confirmation"] = {
            **confirmation,
            "sets_sha256": bound["confirmation_sets_sha256"],
        }
    if getattr(policies, "decision", None) is not None:
        # a testnet pack is public rows only: it never carries the SEALED decision sets (owner DECISION-SET-SEALED;
        # never scored, never shown), so on an explicitly testnet door the testnet-pinned version has no decision
        changes["decision"] = None
    return replace(policies, **changes)


class PoolVariant(physical.Variant):
    """The sealed adapter of one pool-graded version (see the module docstring)."""

    POOL_GRADED = True

    def __init__(
        self, module, version, evaluation_version, case_id, *, kind, challenge_id
    ):
        super().__init__(module, version, evaluation_version, case_id)
        self._kind = kind
        self._challenge_id = challenge_id

    @staticmethod
    def _without_pool(definition):
        return {k: v for k, v in definition.items() if k != POOL_KEY}

    def validate_definition(self, definition):
        return self._module.validate_definition(self._without_pool(definition))

    def definition(self, *, bank, train_raw):
        return self._module.definition(bank=strip_pool(bank), train_raw=train_raw)

    def applied_pack(self, *, bank_rows, **kwargs):
        sealed_rows = [r for r in bank_rows if r.get("cohort") != POOL_COHORT]
        applied = self._module.applied_pack(bank_rows=sealed_rows, **kwargs)
        return {
            **applied,
            "hard_gates": [
                *applied["hard_gates"],
                # an accuracy-only version with its own row check: `measure_pool` adds its gate after the version's own
                *self._row_gate(),
                pool_exam.PHYSICS_GATE,
                pool_exam.SPEED_GATE,
                # a version registering multi-row law gates: `measure_pool` adds its one gate right after speed
                *self._relation_gate(),
                # a version registering a physics rule: `measure_pool` adds the in-range accuracy gate LAST, so the
                # pack's mandatory gates (the score pack's hard gates and the registration's) must name it, in order
                # (canary 4, 13 Nov: dual_native_gate_contract). A version without one is unchanged.
                *self._accuracy_gate(),
            ],
        }

    def _row_gate(self):
        try:
            policies = registered_policies(self._challenge_id, self.VERSION)
        except PoolConstantsNotRegistered:
            return ()  # a version with no registered constants grades nothing (`measure` refuses first)
        return (
            (pool_exam.ROW_GATE,)
            if getattr(policies, "row_check", None) is not None
            else ()
        )

    def _relation_gate(self):
        from carbon.scoring import relation_gate_grade

        key = (self._challenge_id, self.VERSION)
        # a testnet override row registers no gates and its stand-in grade is gate-free (`registered` returns None
        # there, so `measure_pool` makes no relation gate): the pack must not name one either (review-c 18651)
        if key not in relation_gate_grade.REGISTERED or (
            relation_gate_grade._override_without_gates(*key)
        ):
            return ()
        return (pool_exam.RELATION_GATE,)

    def _relation_arguments(self, material):
        return _relation_arguments_of(self._challenge_id, self.VERSION, material)

    def _accuracy_gate(self):
        try:
            policies = registered_policies(self._challenge_id, self.VERSION)
        except PoolConstantsNotRegistered:
            return ()  # a version with no registered constants grades nothing (`measure` refuses first)
        return (
            (pool_exam.ACCURACY_GATE,)
            if getattr(policies, "physics", None) is not None
            else ()
        )

    def measure(
        self,
        *,
        bank_rows,
        outputs,
        repeats,
        definition,
        limits,
        objective,
        train_raw,
        names,
        speed_call_seconds=None,
        speed_outputs_match=True,
        capture=None,
    ):
        from carbon.challenge_registry import speed_gate

        material = definition.get(POOL_KEY)
        if type(material) is not dict or type(material.get("sets")) is not list:
            raise pool_exam.ExamRefused("pool_material_missing_from_the_sealed_pack")
        # The owner's constants first: a version without them grades nothing.
        policies = registered_policies(self._challenge_id, self.VERSION)
        sets = pool_sets(material)
        # A NEW version's sealed class map and SUMS, checked and attached by `pool_exam.attach_coverage_plan` against the
        # registered digests; a registered version's material carries neither, so its call is unchanged. Likewise a NEW
        # version's per-target variant starts (`pool_exam.attach_variant_starts`, against its registered variant rule).
        plan_material = {
            key: material[key]
            for key in (
                COVERAGE_PLAN,
                COVERAGE_PLAN_SUMS,
                VARIANT_STARTS,
                SCORING_CELLS,
                IN_RANGE_CASES,
                LAW_PROBES,
            )
            if key in material
        }
        # A NEW version's menu D: its sealed tasks and the validator host's draw key; nothing for any other version.
        menu_arguments = {}
        tasks = menu_tasks(material, getattr(policies, "menu", None))
        if tasks is not None:
            from carbon.scoring import pool_menu

            rowcheck_key = pool_menu.rowcheck_key()
            menu_arguments = {
                "menu_tasks": tasks,
                "menu_key": pool_menu.active_key(),
                # the receiver's fresh keyed re-check, staged around its producer call (`pool_menu.staged_rowcheck`);
                # none staged refuses (Carbon's gap)
                "menu_rowcheck": pool_menu.take_rowcheck(
                    bank_rows, policies.menu, rowcheck_key, names=names
                ),
                "menu_rowcheck_key": rowcheck_key,
            }
        elif getattr(policies, "row_check", None) is not None:
            from carbon.scoring import pool_menu

            rowcheck_key = pool_menu.rowcheck_key()
            menu_arguments = {
                "menu_rowcheck": pool_menu.take_rowcheck(
                    bank_rows, policies.row_check, rowcheck_key, names=names
                ),
                "menu_rowcheck_key": rowcheck_key,
            }
        return pool_exam.measure_pool(
            # a version registering a signed region derives inside it (B5); every other version: the binding as before
            binding=grade_binding(self._kind, self.VERSION, policies, material),
            sets=sets,
            policies=policies,
            bank_rows=bank_rows,
            outputs=outputs,
            repeats=repeats,
            base_measure=self._module.measure,
            base_arguments={
                "definition": {
                    **self._without_pool(definition),
                    **(
                        {"group_response_reference": material[RESPONSE_REFERENCE]}
                        if material.get(RESPONSE_REFERENCE) is not None
                        else {}
                    ),
                },
                "limits": limits,
                "objective": objective,
                "train_raw": train_raw,
                "names": names,
            },
            speed_call_seconds=speed_call_seconds,
            # the version's own registered value, else its Challenge's (every code-served version's, unchanged)
            ceiling_seconds=speed_gate.ceiling_seconds(
                self._challenge_id, self.VERSION
            ),
            input_dtype=check_material(material)["input_dtype"],
            # an accuracy-only version registers no A multiplier (its A is the physics value, never a tightened leg)
            a_multiplier=(
                None
                if getattr(policies, "row_check", None) is not None
                else registered_a_multiplier(self._challenge_id, self.VERSION)
            ),
            speed_outputs_match=speed_outputs_match,
            capture=capture,
            # a NEW version's sealed confirmation sets (None, and the call unchanged, for every other version)
            confirmation_sets=confirmation_sets(
                material, getattr(policies, "confirmation", None)
            ),
            # a NEW version's sealed decision sets (None, and the call unchanged, for every other version)
            decision_sets=decision_sets(material, getattr(policies, "decision", None)),
            **self._relation_arguments(material),
            **plan_material,
            **menu_arguments,
        )


def pool_sets(material):
    """The grade's target sets: `pool_grader.load_pool` of every document of every group of ``material["sets"]``."""
    return tuple(
        tuple(pool_grader.load_pool(document) for document in group)
        for group in material["sets"]
    )


def grade_binding(kind, version, policies, material):
    """The binding a pool grade measures with: `official_binding` in the grade's sealed region (`sealed_region`)."""
    return official_binding(kind, version, region=sealed_region(policies, material))


def relation_scored_rows_of(challenge_id, version, definition):
    """``(scored rows, input dtype, input names)`` the version's measure grades its multi-row law gates on, from the
    grade's accuracy ``definition`` (the document `PoolVariant.measure` is given, its pool material under `POOL_KEY`):
    the same sets (`pool_sets`), binding (`grade_binding` with the registered policies) and input dtype
    (`check_material`), through `pool_exam.relation_scored_rows`. The input names are the binding's (the rows' column
    order). Every refusal is `pool_exam.ExamRefused` (Carbon's)."""
    material = definition.get(POOL_KEY) if type(definition) is dict else None
    if type(material) is not dict or type(material.get("sets")) is not list:
        raise pool_exam.ExamRefused("pool_material_missing_from_the_sealed_pack")
    if challenge_id not in KINDS:
        raise pool_exam.ExamRefused("pool_challenge_unknown")
    policies = registered_policies(challenge_id, version)
    sets = pool_sets(material)
    binding = grade_binding(KINDS[challenge_id], version, policies, material)
    input_dtype = check_material(material)["input_dtype"]
    return (
        pool_exam.relation_scored_rows(binding, sets, input_dtype),
        input_dtype,
        tuple(binding.input_names),
    )


def _relation_arguments_of(challenge_id, version, material=None):
    """A version's registered multi-row law gates (built from the grade's sealed ``material``: its gate facts and
    sampler, `relation_gate_grade.registered`) and this grade's staged evidence (`relation_gate_grade.staged`), or
    nothing: every version that registers none calls `measure_pool` unchanged. A registered set with nothing staged is
    passed as such, and the measure refuses (Carbon's gap)."""
    from carbon.scoring import relation_gate_grade

    try:
        gate_set = relation_gate_grade.registered(challenge_id, version, material)
    except relation_gate_grade.RelationGateRefused as refused:
        raise pool_exam.ExamRefused(refused.code) from None
    if gate_set is None:
        return {}
    return {
        "relation_gates": gate_set,
        "relation_evidence": relation_gate_grade.take(),
    }


def _canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def case_id_of(values) -> str:
    """The pool row's id: a hash of its input content only (never its target, its position or a seed)."""
    return (
        "pool-"
        + hashlib.sha256(
            b"carbon.exam-pool-row/1\n"
            + _canonical([float(v) for v in values]).encode()
        ).hexdigest()[:16]
    )


def _reference_ok(value):
    return value is None or (
        type(value) is dict
        and set(value) == {"input", "by_base"}
        and type(value["input"]) is str
        and type(value["by_base"]) is dict
        and bool(value["by_base"])
        and all(
            type(k) is str and type(v) in (int, float) and math.isfinite(v)
            for k, v in value["by_base"].items()
        )
    )


def _coverage_plan_ok(material):
    """Both plan fields or neither; the class map well formed and the SUMS a text (their digests are checked against the
    registration at grade time, `pool_exam.attach_coverage_plan`)."""
    present = [key in material for key in (COVERAGE_PLAN, COVERAGE_PLAN_SUMS)]
    if not any(present):
        return True
    if not all(present) or type(material[COVERAGE_PLAN_SUMS]) is not str:
        return False
    try:
        pool_grader.coverage_plan(material[COVERAGE_PLAN])
    except pool_grader.PoolRefused:
        return False
    return True


def gate_document_sha256(document):
    """The fingerprint of one sealed gate document (``gates.facts_sha256`` / ``gates.sampler_sha256``): the sha256 of
    its canonical JSON (sorted keys, compact, no NaN). A document JSON cannot hold raises ValueError or TypeError.
    """
    return hashlib.sha256(_canonical(document).encode()).hexdigest()


def gate_facts_ok(document):
    """A gate facts document: any JSON object canonical JSON can hold (its builder reads its keys)."""
    if type(document) is not dict:
        return False
    try:
        gate_document_sha256(document)
    except (TypeError, ValueError):
        return False
    return True


def gate_sampler_ok(document):
    """A gate sampler document: ``{"schema": GATE_SAMPLER_SCHEMA, "rows": [[share, ...], ...]}``, at least one row, every
    row the same length (at least 1), every share a finite non-negative number, every row summing to 1 within 1e-9.
    """
    if (
        type(document) is not dict
        or set(document) != {"schema", "rows"}
        or document["schema"] != GATE_SAMPLER_SCHEMA
        or type(document["rows"]) is not list
        or not document["rows"]
        or type(document["rows"][0]) is not list
    ):
        return False
    width = len(document["rows"][0])
    if width < 1:
        return False
    for row in document["rows"]:
        if type(row) is not list or len(row) != width:
            return False
        if any(
            type(share) not in (int, float) or not math.isfinite(share) or share < 0
            for share in row
        ):
            return False
        if abs(math.fsum(row) - 1.0) > 1e-9:
            return False
    return True


def _gate_documents_ok(material):
    """Both gate documents or neither, each well formed (their digests are checked against the registration at grade
    time, `relation_gate_grade.registered`)."""
    present = [key in material for key in (GATE_FACTS, GATE_SAMPLER)]
    if not any(present):
        return True
    return (
        all(present)
        and gate_facts_ok(material[GATE_FACTS])
        and gate_sampler_ok(material[GATE_SAMPLER])
    )


def registered_gates(challenge_id, version, *, path=None):
    """The version's RAW registered ``gates`` block ``{"facts_sha256": hex, "sampler_sha256": hex}`` (read like
    `checked_region`, so other HUMAN_INPUT constants do not block it), or None when its row has none or it has no row.
    A block with other keys, a missing leaf or a value that is not a sha256 refuses; a HUMAN_INPUT leaf refuses
    (not registered yet). The path is read at call time (``CONSTANTS`` unless given)."""
    try:
        raw = standin_rows.constants_document(CONSTANTS if path is None else path)
        entry = raw["versions"].get(f"{challenge_id} {version}")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise PoolConstantsNotRegistered("pool_constants_unreadable") from None
    gates = entry.get("gates") if type(entry) is dict else None
    if gates is None:
        return None
    if type(gates) is not dict or set(gates) != set(GATE_LEAVES):
        raise PoolConstantsNotRegistered("pool_constants_malformed")
    for leaf in GATE_LEAVES:
        value = _picked(gates[leaf])
        if type(value) is not str or not re.fullmatch(r"[0-9a-f]{64}", value):
            raise PoolConstantsNotRegistered("pool_constants_malformed")
    return dict(gates)


def check_material(material):
    if (
        type(material) is not dict
        or set(material) - _OPTIONAL_MATERIAL_KEYS != _MATERIAL_KEYS
        or not _reference_ok(material.get(RESPONSE_REFERENCE))
        or not _coverage_plan_ok(material)
        or not _gate_documents_ok(material)
        or material["schema"] != MATERIAL_SCHEMA
        or type(material["input_names"]) is not list
        or type(material["design_names"]) is not list
        or not set(material["design_names"]) <= set(material["input_names"])
        or type(material["input_dtype"]) is not str
        or type(material["set_digest"]) is not str
        or type(material["sets"]) is not list
        or not material["sets"]
        or any(type(group) is not list or not group for group in material["sets"])
        or any(
            key in material
            and (
                type(material[key]) is not list
                or not material[key]
                or any(type(group) is not list or not group for group in material[key])
            )
            for key in (CONFIRMATION_SETS, DECISION_SETS)
        )
    ):
        raise pool_exam.ExamRefused("pool_material_malformed")
    return material


def confirmation_sets(material, rule):
    """The sealed confirmation sets (`pool_grader.load_pool` per document) of a version whose registered confirmation is
    ``rule``, or None when it has none. Material without a registration, a registration without material, or material
    whose fingerprint is not the registered one, refuses (Carbon's material, never a candidate's).
    """
    if rule is None:
        if CONFIRMATION_SETS in material:
            raise pool_exam.ExamRefused("confirmation_sets_without_a_registration")
        return None
    if CONFIRMATION_SETS not in material:
        raise pool_exam.ExamRefused("confirmation_sets_missing_from_the_sealed_pack")
    groups = material[CONFIRMATION_SETS]
    if confirmation_sets_sha256(groups) != rule["sets_sha256"]:
        raise pool_exam.ExamRefused("confirmation_sets_sha256_mismatch")
    return tuple(
        tuple(pool_grader.load_pool(document) for document in group) for group in groups
    )


def decision_sets(material, rule):
    """The sealed decision sets (`pool_grader.load_pool` per document) of a version whose registered decision is ``rule``,
    or None when it has none. Material without a registration, a registration without material, or material whose
    fingerprint is not the registered one, refuses (Carbon's material, never a candidate's).
    """
    if rule is None:
        if DECISION_SETS in material:
            raise pool_exam.ExamRefused("decision_sets_without_a_registration")
        return None
    if DECISION_SETS not in material:
        raise pool_exam.ExamRefused("decision_sets_missing_from_the_sealed_pack")
    groups = material[DECISION_SETS]
    if decision_sets_sha256(groups) != rule["sets_sha256"]:
        raise pool_exam.ExamRefused("decision_sets_sha256_mismatch")
    return tuple(
        tuple(pool_grader.load_pool(document) for document in group) for group in groups
    )


def menu_tasks(material, rule):
    """The sealed menu tasks (`pool_menu.load_tasks`) of a version whose registered menu rule is ``rule``, or None when
    it has none. A menu in the material without a registration, or a registration without one, refuses (Carbon's
    material)."""
    from carbon.scoring import pool_menu

    if rule is None:
        if MENU in material:
            raise pool_exam.ExamRefused("menu_material_without_a_registration")
        return None
    if MENU not in material:
        raise pool_exam.ExamRefused("menu_material_missing_from_the_sealed_pack")
    return pool_menu.load_tasks(
        material[MENU],
        rule,
        input_names=material["input_names"],
        design_names=material["design_names"],
    )


def _challenge_id(material, challenge):
    """The Challenge id of ``material`` (from its own ``kind``), checked against the caller's ``challenge``, which may be
    the id (custody tools) or the practice-grid kind (the sealed packs' `probe_design.with_probes` path passes
    ``"motor"`` / ``"cooling"`` / ``"f02"`` / ``"f08"``). The pool-constants registration is keyed by the id, so a
    menu's rule must be read under it, never under the kind (12 Nov: a Motor 1.8 menu bank refused
    pool_constants_unregistered_version)."""
    by_kind = {kind: challenge_id for challenge_id, kind in KINDS.items()}
    if material["kind"] not in by_kind:
        raise pool_exam.ExamRefused("pool_material_kind_unregistered")
    challenge_id = by_kind[material["kind"]]
    if challenge not in (challenge_id, material["kind"]):
        raise pool_exam.ExamRefused("pool_material_kind_mismatch")
    return challenge_id


def _menu_rows(material, challenge):
    """The menu's model input rows of a version's material (none without a ``menu`` field)."""
    from carbon.scoring import pool_menu

    if MENU not in material:
        return []
    tasks = menu_tasks(material, registered_menu(challenge, material["version"]))
    return pool_menu.bank_rows(tasks, material["design_names"])


def _in_range_rows(material):
    """The model input rows of a version's registered in-range case set (none without an ``in_range_cases`` field).

    The model answers only the bank's rows, so a case's row must be a bank row for the grade to read its answer from
    the model's one table (`pool_exam.measure_pool`): the case set's inputs are pool rows, like the menu's (inputs only;
    the truths stay in custody). A case that does not name the model's whole row is the pack's fault, refused here.
    """
    document = material.get(IN_RANGE_CASES)
    if document is None:
        return []
    cases = document.get("cases") if type(document) is dict else None
    if type(cases) is not list or not all(
        type(case) is dict and type(case.get("inputs")) is dict for case in cases
    ):
        raise pool_exam.ExamRefused("in_range_cases_malformed")
    return [case["inputs"] for case in cases]


def _law_probe_rows(material):
    """The model input rows of a pool-only version's private law probes (none without a ``law_probes`` field): plain pool
    rows, like the in-range case set's, so nothing in the query says which they are."""
    from carbon.scoring import pool_law_probes

    document = material.get(LAW_PROBES)
    if document is None:
        return []
    try:
        return pool_law_probes.rows(document, material["input_names"])
    except pool_law_probes.LawProbesRefused as refused:
        raise pool_exam.ExamRefused(refused.code) from None


def rows_from_material(material, *, dtype, challenge):
    """``[(case_id, record, input row)]`` of a pool-graded exam's design-search rows, in the canonical order
    (the order `copy_derivation.canonicalize` gives derived rows: by content, or by id for a Challenge whose ids
    carry meaning). Every pool design of every target as the model's input row (the target's fixed conditions
    plus the design, in the interface order), quantised to the bank's ``dtype`` exactly as the delivered query
    holds it; identical queries are one row; no row names its target."""
    import numpy as np

    from carbon.scoring import copy_derivation as cd

    check_material(material)
    names, design_names = material["input_names"], material["design_names"]
    kind = np.dtype(dtype)
    seen = {}
    # the confirmation and decision sets' designs are plain pool rows too (nothing marks them), in the same canonical
    # content order
    for group in (
        *material["sets"],
        *material.get(CONFIRMATION_SETS, ()),
        *material.get(DECISION_SETS, ()),
    ):
        for document in group:
            spec = pool_grader.load_pool(
                document
            )  # refuses a pool whose digest differs
            fixed = spec.conditions["fixed"]
            for design in spec.designs:
                row = {**fixed, **dict(zip(design_names, design, strict=True))}
                if set(row) != set(names):
                    raise pool_exam.ExamRefused(
                        "pool_inputs_do_not_complete_the_model_row"
                    )
                values = tuple(float(kind.type(row[name])) for name in names)
                seen.setdefault(values, None)
    for row in _menu_rows(material, _challenge_id(material, challenge)):
        # menu rows are plain pool rows: same quantisation, dedup and canonical content order (Validator-2B a1)
        values = tuple(float(kind.type(row[name])) for name in names)
        seen.setdefault(values, None)
    for row in _in_range_rows(material):
        # the in-range case set's rows are plain pool rows too: the model answers them with every other bank row
        if set(row) != set(names):
            raise pool_exam.ExamRefused(
                "in_range_case_inputs_do_not_complete_the_model_row"
            )
        values = tuple(float(kind.type(row[name])) for name in names)
        seen.setdefault(values, None)
    for row in _law_probe_rows(material):
        values = tuple(float(kind.type(row[name])) for name in names)
        seen.setdefault(values, None)
    by_kind = {kind: challenge_id for challenge_id, kind in KINDS.items()}
    if material["kind"] not in by_kind:
        raise pool_exam.ExamRefused("pool_material_kind_unregistered")
    opaque = cd.opaque_for(by_kind[material["kind"]])
    rows = [(case_id_of(values), dict(POOL_RECORD), list(values)) for values in seen]

    def key(row):
        case_id, record, values = row
        if "case_id" in opaque:
            return _canonical(
                {
                    "cohort": POOL_COHORT,
                    "inputs": values,
                    "record": {k: v for k, v in record.items() if k not in opaque},
                    "reference": [None],
                }
            )
        return case_id

    return sorted(rows, key=key)


def row_accounting(material, *, dtype, challenge=None):
    """Counts only: how the pool's designs become the exam's pool rows (no input, truth or id leaves).

    ``designs_total`` is every design of every target; ``unique_rows`` the distinct model queries after quantising to the
    bank's ``dtype`` (what `rows_from_material` returns); the difference is the duplicates, split into those inside
    one target and those across targets (a Challenge whose model input is the design alone, such as F02, has no
    condition to tell two targets' equal designs apart), and into those that were distinct designs before the
    quantisation made them equal. ``designs_total - unique_rows == dup_within_target + dup_across_targets``.

    A material with a ``menu`` (``challenge`` then required, for its registration) counts every (menu design x duty)
    row the same way, each task one target, and adds ``menu_tasks`` / ``menu_rows`` (Validator-2B a1.2); a material
    without one returns exactly the counts above.
    """
    import numpy as np

    check_material(material)
    names, design_names = material["input_names"], material["design_names"]
    kind = np.dtype(material["input_dtype"] if dtype is None else dtype)
    first = {}  # quantised row -> (target index, raw row)
    counts = {
        "designs_total": 0,
        "unique_rows": 0,
        "dup_within_target": 0,
        "dup_across_targets": 0,
        "dup_created_by_quantisation": 0,
        "targets": 0,
    }

    def targets():
        for group in material["sets"]:
            for document in group:
                spec = pool_grader.load_pool(document)
                fixed = spec.conditions["fixed"]
                yield [
                    {**fixed, **dict(zip(design_names, design, strict=True))}
                    for design in spec.designs
                ]
        if MENU in material:
            from carbon.scoring import pool_menu

            if challenge is None:
                raise pool_exam.ExamRefused("menu_accounting_needs_the_challenge")
            tasks = menu_tasks(
                material,
                registered_menu(
                    _challenge_id(material, challenge), material["version"]
                ),
            )
            counts["menu_tasks"] = len(tasks)
            counts["menu_rows"] = 0
            for task in tasks:
                rows = pool_menu.task_rows(task, design_names)[0]
                counts["menu_rows"] += len(rows)
                yield rows
        in_range = _in_range_rows(material)
        if in_range:
            # one more target, like the menu's tasks: its rows are pool rows (`rows_from_material`)
            counts["in_range_cases"] = len(in_range)
            yield in_range
        probes = _law_probe_rows(material)
        if probes:
            counts["law_probes"] = len(probes)
            yield probes

    for rows in targets():
        target = counts["targets"]
        counts["targets"] += 1
        for row in rows:
            raw = tuple(float(row[name]) for name in names)
            values = tuple(float(kind.type(row[name])) for name in names)
            counts["designs_total"] += 1
            if values not in first:
                first[values] = (target, raw)
                counts["unique_rows"] += 1
                continue
            seen_target, seen_raw = first[values]
            counts[
                ("dup_within_target" if seen_target == target else "dup_across_targets")
            ] += 1
            counts["dup_created_by_quantisation"] += raw != seen_raw
    return counts


def strip_pool(bank):
    """The bank without its pool rows and material: the Challenge's own sealed bank."""
    import numpy as np

    from carbon.scoring import copy_derivation as cd

    size = len(bank["case_ids"])
    keep = [i for i, c in enumerate(bank["cohorts"]) if c != POOL_COHORT]
    out = {}
    for name, value in bank.items():
        if name == POOL_KEY:
            continue
        if name in cd.PER_ROW and len(value) == size:
            value = (
                np.asarray(value)[keep]
                if isinstance(value, np.ndarray)
                else type(value)(value[i] for i in keep)
            )
        out[name] = value
    return out


#: Pool bindings a version registers itself (its overlay dispatch, e.g. `motor18_dual_pack`), by (kind, version):
#: a version whose decision `pool_adapters` cannot express reaches the pool exam without an edit to `pool_adapters.py`,
#: a live producer FILE (Validator-2B 7 Nov 13:27). Add-only; every other version keeps `pool_adapters.official_binding`.
_BINDINGS: dict = {}


def register_binding(kind, version, factory):
    """Register ``factory() -> ChallengeBinding`` for one (kind, version). Add-only: a different factory for a version
    already registered is refused; registering the same one again is a no-op."""
    key = (kind, version)
    if _BINDINGS.get(key, factory) is not factory:
        raise ValueError(f"{key!r} already has a different pool binding")
    _BINDINGS[key] = factory


#: Region bounds a version registers itself, by (kind, version): ``bound(binding, region) -> ChallengeBinding``, used
#: in place of `cooling_region.bounded_binding` when that version is graded WITH a region (Cooling 1.8's 34-slot
#: derive, exam-cooling 19 Nov; `cooling_region.py` stays byte-untouched). Add-only; every other version keeps
#: `cooling_region.bounded_binding`, and a grade without a region never reads this.
_REGION_BOUNDS: dict = {}


def register_region_bound(kind, version, bound):
    """Register ``bound(binding, region) -> ChallengeBinding`` for one (kind, version). Add-only: a different bound for
    a version already registered is refused; registering the same one again is a no-op. ``bound`` refuses with
    `cooling_region.RegionRefused` (mapped to `pool_exam.ExamRefused` with its code) or `pool_exam.ExamRefused`.
    """
    key = (kind, version)
    if _REGION_BOUNDS.get(key, bound) is not bound:
        raise ValueError(f"{key!r} already has a different region bound")
    _REGION_BOUNDS[key] = bound


def official_binding(kind, version, region=None):
    """The OFFICIAL pool binding of one Challenge version: its own registered one (`register_binding`), else
    `pool_adapters.official_binding` (every version before this hook, unchanged). ``region`` (a checked signed region
    document, `sealed_region` / `checked_region`; Cooling only) bounds its derive by the region's extended bounds:
    the version's registered bound (`register_region_bound`), else `cooling_region.bounded_binding` (B5); None leaves
    the binding exactly as before.
    """
    factory = _BINDINGS.get((kind, version))
    binding = (
        pool_adapters.official_binding(kind, version) if factory is None else factory()
    )
    if region is None:
        return binding
    from carbon.scoring import cooling_region

    bound = _REGION_BOUNDS.get((kind, version), cooling_region.bounded_binding)
    try:
        return bound(binding, region)
    except cooling_region.RegionRefused as refused:
        raise pool_exam.ExamRefused(refused.code) from None


def _region_document(registered, document):
    """``document`` when the registration names a region and its canonical sha256 is that one; None when neither is
    present; else `ExamRefused` (a region with none registered, a registered one missing, or another document).
    """
    from carbon.scoring import cooling_region

    if registered is None:
        if document is not None:
            raise pool_exam.ExamRefused("region_not_registered")
        return None
    if document is None:
        raise pool_exam.ExamRefused("region_missing_from_the_sealed_pack")
    try:
        sha = cooling_region.canonical_sha256(document)
    except cooling_region.RegionRefused as refused:
        raise pool_exam.ExamRefused(refused.code) from None
    if sha != registered:
        raise pool_exam.ExamRefused("region_sha256_mismatch")
    return document


def sealed_region(policies, material):
    """The grade's region: the sealed material's ``region`` document checked against the parsed registration's
    ``physics.region_sha256`` (`_region_document`). None for every version that registers none (its material carries
    none)."""
    physics = getattr(policies, "physics", None)
    return _region_document(
        None if physics is None else physics.region_sha256, material.get(REGION)
    )


def checked_region(challenge_id, version, document, *, path=CONSTANTS):
    """For a custody builder (truths derived the same way as the grade): ``document`` checked against the RAW
    registration's ``physics.region_sha256`` (read like `menu_registered`, so other HUMAN_INPUT constants do not block
    it). A registered HUMAN_INPUT or null refuses (not registered yet)."""
    try:
        raw = standin_rows.constants_document(path)
        entry = raw["versions"].get(f"{challenge_id} {version}")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise PoolConstantsNotRegistered("pool_constants_unreadable") from None
    physics = entry.get("physics") if type(entry) is dict else None
    registered = None
    if type(physics) is dict and "region_sha256" in physics:
        registered = _picked(physics["region_sha256"])
        if registered is None:
            raise PoolConstantsNotRegistered("pool_constants_not_registered")
    return _region_document(registered, document)


def material_from_set_dir(
    set_dir, *, kind, version, input_dtype, set_digest=None, sets_file="sets.json"
):
    """The pool material of a custody Phase-1 set directory (`pool-source-<tid>.json` per target and the sets
    file), for the pool version's exam. Custody-side: the documents carry the pool's truths and never leave
    custody; they ride only inside the signed sealed batch."""
    from carbon.scoring import pool_plugin

    root = Path(set_dir)
    binding = official_binding(kind, version)
    sets = json.loads((root / sets_file).read_text(encoding="utf-8"))
    groups = []
    for targets in sets.values():
        group = []
        for target_id in targets:
            source = json.loads(
                (root / f"pool-source-{target_id}.json").read_text(encoding="utf-8")
            )
            group.append(
                pool_grader.dump_pool(pool_plugin.spec_from_source(source, binding))
            )
        groups.append(group)
    digest = set_digest or (
        "sha256:"
        + hashlib.sha256(
            _canonical([[d["digest"] for d in g] for g in groups]).encode()
        ).hexdigest()
    )
    return check_material(
        {
            "schema": MATERIAL_SCHEMA,
            "kind": kind,
            "version": version,
            "input_names": list(binding.input_names),
            "design_names": list(binding.design_names),
            "input_dtype": input_dtype,
            "set_digest": digest,
            "sets": groups,
        }
    )


def is_pool_bank(bank, is_sealed_bank) -> bool:
    """Whether a bank is a pool version's: the Challenge's own sealed bank (``is_sealed_bank`` says so once the pool
    rows are set aside) plus at least one pool row (cohort `pool_design`, inputs only), nothing else.
    """
    if type(bank) is not dict or type(bank.get("cohorts")) not in (tuple, list):
        return False
    size = len(bank["cohorts"])
    keep = [i for i, c in enumerate(bank["cohorts"]) if c != pool_exam.POOL_COHORT]
    if len(keep) == size:
        return False
    rest = {
        key: (
            [value[i] for i in keep]
            if type(value) in (tuple, list) and len(value) == size
            else value
        )
        for key, value in bank.items()
    }
    return is_sealed_bank(rest)


def variant(module, version, evaluation_version, case_id, *, challenge_id):
    """A pool-graded adapter for ``version`` of ``module``'s Challenge."""
    return PoolVariant(
        module,
        version,
        evaluation_version,
        case_id,
        kind=KINDS[challenge_id],
        challenge_id=challenge_id,
    )


__all__ = [
    "COVERAGE_PLAN",
    "COVERAGE_PLAN_SUMS",
    "HUMAN_INPUT",
    "KINDS",
    "MATERIAL_SCHEMA",
    "POOL_COHORT",
    "POOL_KEY",
    "PoolConstantsNotRegistered",
    "PoolVariant",
    "case_id_of",
    "check_material",
    "is_pool_bank",
    "material_from_set_dir",
    "registered_policies",
    "row_accounting",
    "rows_from_material",
    "strip_pool",
    "variant",
]

# A family registered by data joins `KINDS` here (add-only; `family_registry._extend`). Imported LAST, after every name
# above exists: installing a family's rows imports the version registry, whose overlay applies dispatches that call back
# into this module (e.g. `register_binding`); imported mid-file, they met a half-defined module (release 12799).
from carbon.challenge_kit import family_registry  # noqa: F401
