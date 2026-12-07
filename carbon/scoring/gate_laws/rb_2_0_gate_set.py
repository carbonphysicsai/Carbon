"""RB 2.0's `relation_gate_grade.GateSet` from the two sealed gate documents: ``build(facts, sampler) -> GateSet``.

No U is in repo code (model-eval 12415) and no map rule is either (model-eval 13157: the second-map sampler stays
custody). Both are data in the sealed pool material, each checked against its sha in the version's pool row by
door-code's loader (door-code 13169): ``facts`` the gate facts, ``sampler`` the second load maps,
``{"schema": "carbon.pool.gate-sampler.v1", "rows": [[16 shares]]}``. A law's second map is a row of the sampler, taken
by the grade's own random generator, no row twice in one gate. This module holds only the law code's wiring. The input
and output names and the load-map columns are the version's public TRAIN names; the tolerances are
`rb_2_0.TOLERANCES`. The set holds every law; one in `rb_2_0.REPORT_ONLY` (L2) is named in the set's
``report_only``, so it is asked and recorded and never fails a grade.

Registered in `relation_gate_grade.REGISTERED` (model-eval 18189 (2); the version's constants row pins the facts v10
and the sampler, exam-rb 18208 and 18280). The separate pass's decoys are checked by `DECOY_RULE_KIND` within
`DECOY_TOL_U` of their graded answers in units of U: the facts U of each graded output in `GRADED_OUTPUTS` order, then
1.0 for each trust column (model-eval 16049). It fails closed: a document that does not hold up, an unruled public box
(`PUBLIC_BOX`), a graded output with no U, or any law that cannot be built refuses the whole set with its code (never
a smaller set).
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import numpy as np

from carbon.scoring import gate_laws as gl
from carbon.scoring import relation_gate_grade

from . import rb_2_0

#: The facts document's keys: `rb_2_0.RbFacts` fields by name, and ``fresh_count`` (the fresh bases a gate draws: the
#: number of scored designs, in equal halves with them; model-eval 13157, `gate_runner.plan`).
FACT_KEYS = ("lam_range", "tip_outputs", "seminorm_outputs", "map_free_outputs", "u")
SET_KEYS = ("fresh_count",)

#: The public input box of the 29 inputs, as a `gl.Box`: exam-rb's box file (model-eval ruling 15346 and 15355, v2
#: 15357), each bound from the public TRAIN tables, ``rib_count`` held at its one public value 2 (equal lower and upper
#: bounds; model-eval 13157). The file is pinned by its sha256: a file that is missing, changed or malformed leaves the
#: box unruled (None), so `build` refuses the whole set.
BOX_FILE = (
    Path(__file__).resolve().parents[2]
    / "challenge_kit"
    / "data"
    / "rb20_gate_box.json"
)
BOX_SHA256 = "e7a78a20fbaac35ad005cad3844b8186b4d160e31c92dec3917d447d1ab2d063"
BOX_SCHEMA = "carbon.rb20.gate-box.v1"


def _box_from_file(path=BOX_FILE, sha256=BOX_SHA256):
    """``(names, Box)`` from the pinned box file, or ``((), None)`` when it does not hold up."""
    try:
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != sha256:
            return (), None
        document = json.loads(raw)
        if type(document) is not dict or document.get("schema") != BOX_SCHEMA:
            return (), None
        inputs = document["inputs"]
        names = tuple(one["name"] for one in inputs)
        lower = tuple(float(one["lower"]) for one in inputs)
        upper = tuple(float(one["upper"]) for one in inputs)
        return names, gl.Box(lower=lower, upper=upper)
    except Exception:  # noqa: BLE001 - unreadable box = unruled (fail closed)
        return (), None


#: The box file's input names, in its order: `build` refuses unless they are the version's TRAIN input names in order.
BOX_NAMES, PUBLIC_BOX = _box_from_file()

#: The sampler document's schema, and the least sampler rows per fresh base (door-code 13169).
SAMPLER_SCHEMA = "carbon.pool.gate-sampler.v1"
SAMPLER_ROWS_PER_BASE = 20
#: How far a sampler row's shares may sum from 1.
SHARE_SUM_TOL = 1e-6

#: The graded laws, in `rb_2_0.GATE_IDS` order.
GRADED = tuple(g for g in rb_2_0.GATE_IDS if g not in rb_2_0.REPORT_ONLY)

#: The separate pass's decoy rule (model-eval 16049): every decoy output within ``DECOY_TOL_U`` of its graded answer in
#: units of that output's U; a trust column's unit is 1.0. The raw answer is the graded outputs then one trust column
#: each, so the U vector is twice their number wide.
DECOY_RULE_KIND = "u_tolerance"
DECOY_TOL_U = 1e-3
TRUST_UNIT = 1.0


def decoy_rule(facts):
    """The registered decoy rule from the facts' U, or `RelationGateRefused`: every graded output needs a finite U above
    zero (the code names no output: which one is missing stays with the custody file).
    """
    u = []
    for name in facts.output_names:
        value = facts.u.get(name)
        if type(value) not in (int, float) or not 0 < value < float("inf"):
            _refuse("rb20_gate_facts_u")
        u.append(float(value))
    return {
        "kind": DECOY_RULE_KIND,
        "tol_u": DECOY_TOL_U,
        "u": [*u, *(TRUST_UNIT for _ in facts.output_names)],
    }


def _refuse(code):
    raise relation_gate_grade.RelationGateRefused(code)


def _share_row(row, width):
    return (
        type(row) is list
        and len(row) == width
        and all(type(v) in (int, float) and math.isfinite(v) and v >= 0 for v in row)
        and abs(math.fsum(row) - 1.0) <= SHARE_SUM_TOL
    )


def sampler_from(document, width, lower=None, upper=None):
    """``(rng, n) -> (n, width)`` maps drawn from the sealed rows without repeating one, and the number of rows it
    draws from. The refusals name no row and no value.

    ``lower`` and ``upper`` (the public box's bounds of the load-map columns, in map order): only the sealed rows
    inside them are drawn (custody-ops 18983, B12). A law's second map B replaces the base's map whole, so a row with
    a share above the box (the public TRAIN maxima, some below 1) would put partner B, and so the grade, off the box
    (`gate_laws.rows` partners_off_box) before any answer; a blend of two in-box maps stays in the box. The returned
    count is of the rows kept, so `build` refuses a sampler with too few of them (``rb20_gate_sampler_too_small``).
    """
    if (
        type(document) is not dict
        or set(document) != {"schema", "rows"}
        or document["schema"] != SAMPLER_SCHEMA
        or type(document["rows"]) is not list
        or not document["rows"]
        or not all(_share_row(row, width) for row in document["rows"])
    ):
        _refuse("rb20_gate_sampler_malformed")
    rows = np.array(document["rows"], dtype=float)
    if lower is not None or upper is not None:
        low = np.asarray(lower, dtype=float)
        high = np.asarray(upper, dtype=float)
        if low.shape != (width,) or high.shape != (width,):
            _refuse("rb20_gate_box_names")
        rows = rows[np.all((rows >= low) & (rows <= high), axis=1)]

    def draw(rng, n):
        return rows[rng.choice(len(rows), size=n, replace=False)]

    return draw, len(rows)


def _map_columns():
    from carbon.challenge_kit import f08_v2_train

    return tuple(n for n in f08_v2_train.INPUT_NAMES if n.startswith("map_share_"))


def facts_from(loaded, draw_map):
    """`rb_2_0.RbFacts` from the facts document: exactly `FACT_KEYS` and `SET_KEYS`, none missing or null."""
    from carbon.challenge_kit import f08_v2_train

    if type(loaded) is not dict or set(loaded) != {*FACT_KEYS, *SET_KEYS}:
        _refuse("rb20_gate_facts_keys")
    missing = sorted(k for k, v in loaded.items() if v is None)
    if missing:
        _refuse("rb20_gate_facts_unset_" + missing[0])
    values = {}
    for key in ("lam_range", "tip_outputs", "seminorm_outputs", "map_free_outputs"):
        if type(loaded[key]) is not list:
            _refuse("rb20_gate_facts_" + key)
        values[key] = tuple(loaded[key])
    if len(values["lam_range"]) != 2:
        _refuse("rb20_gate_facts_lam_range")
    if type(loaded["u"]) is not dict:
        _refuse("rb20_gate_facts_u")
    return rb_2_0.RbFacts(
        input_names=tuple(f08_v2_train.INPUT_NAMES),
        map_columns=_map_columns(),
        draw_map=draw_map,
        output_names=tuple(f08_v2_train.GRADED_OUTPUTS),
        u=dict(loaded["u"]),
        **values,
    )


def _check_values(facts):
    """The laws read their facts only when they grade, so a value they would refuse is refused here instead, never at a
    grade's first row.
    """
    low, high = facts.lam_range
    numbers = all(type(v) in (int, float) for v in (low, high))
    if not (numbers and 0 < low <= high < 1):
        _refuse("rb20_gate_facts_lam_range")
    for key in ("tip_outputs", "seminorm_outputs", "map_free_outputs"):
        chosen = getattr(facts, key)
        if not chosen or any(name not in facts.output_names for name in chosen):
            _refuse("rb20_gate_facts_" + key)
        for name in chosen:
            u = facts.u.get(name)
            if type(u) not in (int, float) or not 0 < u < float("inf"):
                # the code names no output: which U is missing stays with the custody file
                _refuse("rb20_gate_facts_u")


def build(loaded, sampler, version="2.0"):
    """The version's `GateSet` from the two loaded documents, or `RelationGateRefused` (Carbon's). Its report-only
    laws are the version's (`rb_2_0.REPORT_ONLY_BY_VERSION`): the same laws, facts form and sampler otherwise.
    """
    from carbon.challenge_kit import f08_v2_train

    if PUBLIC_BOX is None:
        _refuse("rb20_gate_box_unruled")
    names = tuple(f08_v2_train.INPUT_NAMES)
    if BOX_NAMES != names or len(PUBLIC_BOX.lower) != len(BOX_NAMES):
        _refuse("rb20_gate_box_names")
    at = [names.index(c) for c in _map_columns()]
    draw_map, rows = sampler_from(
        sampler,
        len(at),
        [PUBLIC_BOX.lower[i] for i in at],
        [PUBLIC_BOX.upper[i] for i in at],
    )
    facts = facts_from(loaded, draw_map)
    count = loaded["fresh_count"]
    if type(count) is not int or count < 1:
        _refuse("rb20_gate_facts_fresh_count")
    if rows < SAMPLER_ROWS_PER_BASE * count:
        _refuse("rb20_gate_sampler_too_small")
    _check_values(facts)
    rule = decoy_rule(facts)
    built, unbuilt = rb_2_0.gates(facts, rb_2_0.TOLERANCES)
    if tuple(g.gate_id for g in built) != rb_2_0.GATE_IDS:
        gid = min(unbuilt) if unbuilt else "missing"
        _refuse(f"rb20_gate_unbuilt_{gid}")
    return relation_gate_grade.GateSet(
        gates=built,
        box=PUBLIC_BOX,
        count=count,
        report_only=frozenset(rb_2_0.REPORT_ONLY_BY_VERSION[version]),
        # half of every law's bases are the scored designs with all their inputs (model-eval 13157 (3))
        anchored=True,
        decoy_rule=rule,
    )
