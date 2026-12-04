"""The private law probes of a POOL-ONLY version (v2 24 Nov 2026: the pair laws stay on seeded unreferenced probes, seeded
once per pack, no truth and no score, one gate by name).

A pool-only bank holds no sealed grid, so it has no probe rows of its own. A version whose pool binding carries a ``law_gate``
keeps them as plain pool rows: the model answers them with every other row, and no row says which it is. The document travels
in the sealed pool material (`pool_version.LAW_PROBES`, custody); the draw is the grid's own (`probe_design`): seeded by the
batch's input content, so one pack has one set, every copy of it has the same, and a new pack draws a new one. No solver run is
needed: the laws compare the model's own answers with each other.

The document::

    {"schema", "rows": [{"probe": {"base", "dim", "sign"[, "kind"]}, "inputs": {...}}]}

in `probe_design.row_key` order: per base point the base, the two moves of each input a law reads, then the law rows.

DEVELOPMENT only: no qualification, weight, reward or LIVE authority. The document is private and never public.
"""

from __future__ import annotations

import math

from carbon.scoring import probe_design

SCHEMA = "carbon.pool-law-probes.v1"


class LawProbesRefused(ValueError):
    """The sealed document is malformed (Carbon's fault, never a candidate's)."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _require(condition, code):
    if not condition:
        raise LawProbesRefused(code)


def build(cases, *, challenge, names, bounds, valid, bases, dims, extra):
    """The document of one pack. ``cases``: the batch's input dicts (the seed, in any order); ``bounds`` / ``valid``: where
    the base points are drawn; ``dims``: the inputs a law moves; ``extra``: ``[(name, transform)]`` law rows.
    """
    seed = probe_design.seed(probe_design.content_bytes(cases), challenge)
    step_range = probe_design.DELTA_RANGE
    points = probe_design.draw_valid(seed, bounds, valid, bases, delta=step_range[1])
    rows = probe_design.response_rows(
        points,
        bounds,
        steps=probe_design.draw_steps(seed, bases, step_range=step_range),
        extra=extra,
    )
    kept = sorted(
        (
            (record["probe"], values)
            for _id, record, values in rows
            if record["probe"]["dim"] is None or record["probe"]["dim"] in dims
        ),
        key=lambda row: probe_design.row_key(row[0]),
    )
    return {
        "schema": SCHEMA,
        "rows": [
            {
                "probe": dict(probe),
                "inputs": {
                    name: float(v) for name, v in zip(names, values, strict=True)
                },
            }
            for probe, values in kept
        ],
    }


def rows(document, names):
    """The model input rows of a document, in its order, or `LawProbesRefused`."""
    _require(
        type(document) is dict
        and set(document) == {"schema", "rows"}
        and document["schema"] == SCHEMA
        and type(document["rows"]) is list
        and document["rows"],
        "law_probes_malformed",
    )
    for row in document["rows"]:
        _require(
            type(row) is dict
            and set(row) == {"probe", "inputs"}
            and type(row["probe"]) is dict
            and {"base", "dim", "sign"}
            <= set(row["probe"])
            <= {"base", "dim", "sign", "kind"}
            and type(row["inputs"]) is dict
            and set(row["inputs"]) == set(names)
            and all(
                type(v) in (int, float) and math.isfinite(v)
                for v in row["inputs"].values()
            ),
            "law_probes_malformed",
        )
    try:
        probe_design.groups(indexed(document))
    except probe_design.ProbeRefused as refused:
        raise LawProbesRefused(refused.code) from None
    return [dict(row["inputs"]) for row in document["rows"]]


def indexed(document):
    """``[(row index, probe record)]``, as `probe_design.groups` and `law_pairs` read them."""
    return [(i, row["probe"]) for i, row in enumerate(document["rows"])]


__all__ = ["SCHEMA", "LawProbesRefused", "build", "indexed", "rows"]
