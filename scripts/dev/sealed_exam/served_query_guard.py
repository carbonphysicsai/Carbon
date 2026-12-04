#!/usr/bin/env python3
"""Guard: a custody threshold or admission query asks only rows the door SERVES (Lead 15790; exam-rb 15795).

Root cause it guards (RB 2.0, 29 Nov 2026): the headroom query took its W3 case inputs from the solve cases, where a
rebuild had set one input to 0, while the pool export (what the door serves) kept the drawn value. Thresholds, the
per-part tail values and admission anchors were then measured on rows no miner model is ever asked.

The served rows are `pool_version.rows_from_material`: every pool design of the material (open, confirmation and
decision sets), as the model's input row in interface order, cast to the bank's input dtype, keyed by
`pool_version.case_id_of` (the same call `sealed_bank` builds the served inputs and case ids from). A query row is
refused when it is not a complete model row, when its cast inputs are not a served row, or when it carries a case id
that is not its own. Exam-agnostic: any pool material (RB 2.0, Motor 1.9, ai-chip-cooling 1.0).

Command line (custody, prints counts only, never an input value): ``served_query_guard.py --batch sealed-batch.json
--challenge ID --query rows.jsonl``; each query line is ``{"inputs": {name: value}, "case_id"?: str}``. Exit 0 when
every row is served, 3 when any is not (a STOP line names the counts per reason), 2 on unreadable input.
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

NOT_A_MODEL_ROW = "query_row_not_the_model_row"
NOT_SERVED = "query_row_not_served"
CASE_ID_DIFFERS = "query_case_id_differs"


class QueryNotServed(ValueError):
    """A query row the door does not serve; ``refusals`` is ``[(row index, reason), ...]``."""

    def __init__(self, refusals):
        self.refusals = list(refusals)
        counts = collections.Counter(reason for _i, reason in self.refusals)
        super().__init__(", ".join(f"{k}={v}" for k, v in sorted(counts.items())))


def served_rows(material, *, challenge) -> dict:
    """``{case_id: cast input tuple}`` of every row the door serves from ``material``."""
    from carbon.scoring import pool_version

    rows = pool_version.rows_from_material(
        material, dtype=material["input_dtype"], challenge=challenge
    )
    return {case_id: tuple(values) for case_id, _record, values in rows}


def refusals(material, query, *, challenge) -> list:
    """``[(row index, reason), ...]`` for every query row the door does not serve (empty: all served)."""
    import numpy as np

    from carbon.scoring import pool_version

    names = list(material["input_names"])
    kind = np.dtype(material["input_dtype"])
    served = served_rows(material, challenge=challenge)
    found = []
    for index, row in enumerate(query):
        inputs = row.get("inputs") if type(row) is dict else None
        if type(inputs) is not dict or set(inputs) != set(names):
            found.append((index, NOT_A_MODEL_ROW))
            continue
        try:
            values = tuple(float(kind.type(inputs[name])) for name in names)
        except (TypeError, ValueError):
            found.append((index, NOT_A_MODEL_ROW))
            continue
        key = pool_version.case_id_of(values)
        if served.get(key) != values:
            found.append((index, NOT_SERVED))
        elif "case_id" in row and row["case_id"] != key:
            found.append((index, CASE_ID_DIFFERS))
    return found


def check(material, query, *, challenge) -> int:
    """The number of query rows, all served; else `QueryNotServed` naming every refused row."""
    rows = list(query)
    found = refusals(material, rows, challenge=challenge)
    if found:
        raise QueryNotServed(found)
    return len(rows)


def _material(batch_path):
    document = json.loads(Path(batch_path).read_bytes())
    material = document.get("pool") if type(document) is dict else None
    if type(material) is not dict:
        raise ValueError("the batch carries no pool material")
    return material


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--batch", required=True, help="the sealed batch JSON")
    parser.add_argument("--challenge", required=True)
    parser.add_argument("--query", required=True, help="JSONL, one row per line")
    args = parser.parse_args(argv)
    try:
        material = _material(args.batch)
        with open(args.query, encoding="utf-8") as handle:
            query = [json.loads(line) for line in handle if line.strip()]
    except (OSError, ValueError) as exc:
        print(f"UNREADABLE {type(exc).__name__}", file=sys.stderr)
        return 2
    found = refusals(material, query, challenge=args.challenge)
    if found:
        counts = collections.Counter(reason for _i, reason in found)
        detail = " ".join(f"{k}={v}" for k, v in sorted(counts.items()))
        print(f"STOP served-query guard: {len(found)} of {len(query)} refused {detail}")
        return 3
    print(f"SERVED {len(query)} of {len(query)} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
