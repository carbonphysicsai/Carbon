"""RB 2.2's `relation_gate_grade.GateSet` from the two sealed gate documents: ``build(facts, sampler) -> GateSet``.

Extends RB 2.0/2.1 to the 24-output RB 2.2 interface (adding ``gauge1_root_plate_exx_per_n`` and
``gauge2_rib_top_exx_per_n`` to L1 tip superposition, widened ``width_mm``/``thickness_mm``/``relief_length_mm`` box,
and ``rib_count`` in ``[2.0, 3.0]``). L1 and L3 are graded; ``l2_seminorm_triangle`` is ``report_only``.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import numpy as np

from carbon.scoring import gate_laws as gl
from carbon.scoring import relation_gate_grade

from . import rb_2_2

FACT_KEYS = ("lam_range", "tip_outputs", "seminorm_outputs", "map_free_outputs", "u")
SET_KEYS = ("fresh_count",)

BOX_FILE = (
    Path(__file__).resolve().parents[2]
    / "challenge_kit"
    / "data"
    / "rb22_gate_box.json"
)
BOX_SHA256 = "c55752cff151a129b257bfdd2254b40849c7e090307dfefed0a105c62cb2ac96"
BOX_SCHEMA = "carbon.rb22.gate-box.v1"

EXTRA_OUTPUTS = (
    "gauge1_root_plate_exx_per_n",
    "gauge2_rib_top_exx_per_n",
)


def _output_names():
    from carbon.challenge_kit import f08_v2_train

    return (*f08_v2_train.GRADED_OUTPUTS, *EXTRA_OUTPUTS)


def _box_from_file(path=BOX_FILE, sha256=BOX_SHA256):
    """``(names, Box)`` from the pinned box file, or ``((), None)`` when it does not hold up."""
    try:
        raw = path.read_bytes().replace(b"\r\n", b"\n")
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


BOX_NAMES, PUBLIC_BOX = _box_from_file()

SAMPLER_SCHEMA = "carbon.pool.gate-sampler.v1"
SAMPLER_ROWS_PER_BASE = 20
SHARE_SUM_TOL = 1e-6

GRADED = tuple(g for g in rb_2_2.GATE_IDS if g not in rb_2_2.REPORT_ONLY)

DECOY_RULE_KIND = "u_tolerance"
DECOY_TOL_U = 1e-3
TRUST_UNIT = 1.0


def _refuse(code):
    raise relation_gate_grade.RelationGateRefused(code)


def decoy_rule(facts):
    """Registered decoy rule over the 24 graded outputs + 24 trust columns (48-wide U vector)."""
    u = []
    for name in facts.output_names:
        value = facts.u.get(name)
        if type(value) not in (int, float) or not 0 < value < float("inf"):
            _refuse("rb22_gate_facts_u")
        u.append(float(value))
    return {
        "kind": DECOY_RULE_KIND,
        "tol_u": DECOY_TOL_U,
        "u": [*u, *(TRUST_UNIT for _ in facts.output_names)],
    }


def _share_row(row, width):
    return (
        type(row) is list
        and len(row) == width
        and all(type(v) in (int, float) and math.isfinite(v) and v >= 0 for v in row)
        and abs(math.fsum(row) - 1.0) <= SHARE_SUM_TOL
    )


def sampler_from(document, width, lower=None, upper=None):
    """``(rng, n) -> (n, width)`` maps drawn from the sealed rows without repeating one."""
    if (
        type(document) is not dict
        or set(document) != {"schema", "rows"}
        or document["schema"] != SAMPLER_SCHEMA
        or type(document["rows"]) is not list
        or not document["rows"]
        or not all(_share_row(row, width) for row in document["rows"])
    ):
        _refuse("rb22_gate_sampler_malformed")
    rows = np.array(document["rows"], dtype=float)
    if lower is not None or upper is not None:
        low = np.asarray(lower, dtype=float)
        high = np.asarray(upper, dtype=float)
        if low.shape != (width,) or high.shape != (width,):
            _refuse("rb22_gate_box_names")
        rows = rows[np.all((rows >= low) & (rows <= high), axis=1)]

    def draw(rng, n):
        return rows[rng.choice(len(rows), size=n, replace=False)]

    return draw, len(rows)


def _map_columns():
    from carbon.challenge_kit import f08_v2_train

    return tuple(n for n in f08_v2_train.INPUT_NAMES if n.startswith("map_share_"))


def facts_from(loaded, draw_map):
    """`rb_2_2.RbFacts` from the facts document: exactly `FACT_KEYS` and `SET_KEYS`, none missing or null."""
    from carbon.challenge_kit import f08_v2_train

    if type(loaded) is not dict or set(loaded) != {*FACT_KEYS, *SET_KEYS}:
        _refuse("rb22_gate_facts_keys")
    missing = sorted(k for k, v in loaded.items() if v is None)
    if missing:
        _refuse("rb22_gate_facts_unset_" + missing[0])
    values = {}
    for key in ("lam_range", "tip_outputs", "seminorm_outputs", "map_free_outputs"):
        if type(loaded[key]) is not list:
            _refuse("rb22_gate_facts_" + key)
        values[key] = tuple(loaded[key])
    if len(values["lam_range"]) != 2:
        _refuse("rb22_gate_facts_lam_range")
    if type(loaded["u"]) is not dict:
        _refuse("rb22_gate_facts_u")
    return rb_2_2.RbFacts(
        input_names=tuple(f08_v2_train.INPUT_NAMES),
        map_columns=_map_columns(),
        draw_map=draw_map,
        output_names=_output_names(),
        u=dict(loaded["u"]),
        **values,
    )


def _check_values(facts):
    low, high = facts.lam_range
    numbers = all(type(v) in (int, float) for v in (low, high))
    if not (numbers and 0 < low <= high < 1):
        _refuse("rb22_gate_facts_lam_range")
    for key in ("tip_outputs", "seminorm_outputs", "map_free_outputs"):
        chosen = getattr(facts, key)
        if not chosen or any(name not in facts.output_names for name in chosen):
            _refuse("rb22_gate_facts_" + key)
        for name in chosen:
            u = facts.u.get(name)
            if type(u) not in (int, float) or not 0 < u < float("inf"):
                _refuse("rb22_gate_facts_u")


def build(loaded, sampler, version="2.2"):
    """Build RB 2.2's `GateSet` from the two sealed documents."""
    from carbon.challenge_kit import f08_v2_train

    if version not in rb_2_2.REPORT_ONLY_BY_VERSION:
        _refuse("rb22_gate_version_unknown")
    if PUBLIC_BOX is None:
        _refuse("rb22_gate_box_unruled")
    names = tuple(f08_v2_train.INPUT_NAMES)
    if BOX_NAMES != names or len(PUBLIC_BOX.lower) != len(BOX_NAMES):
        _refuse("rb22_gate_box_names")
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
        _refuse("rb22_gate_facts_fresh_count")
    if rows < SAMPLER_ROWS_PER_BASE * count:
        _refuse("rb22_gate_sampler_too_small")
    _check_values(facts)
    rule = decoy_rule(facts)
    built, unbuilt = rb_2_2.gates(facts, rb_2_2.TOLERANCES)
    if tuple(g.gate_id for g in built) != rb_2_2.GATE_IDS:
        gid = min(unbuilt) if unbuilt else "missing"
        _refuse(f"rb22_gate_unbuilt_{gid}")
    return relation_gate_grade.GateSet(
        gates=built,
        box=PUBLIC_BOX,
        count=count,
        report_only=frozenset(rb_2_2.REPORT_ONLY_BY_VERSION[version]),
        anchored=True,
        decoy_rule=rule,
    )
