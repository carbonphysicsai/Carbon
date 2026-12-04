"""A POOL-ONLY version's sealed batch as an all-pool private evaluation bank: the part no Challenge owns.

A pool-only version (`pool_exam.measure_pool`, ``"pool_only": true``) has no sealed grid: its bank is the pool material's
rows, inputs only, in `pool_version.rows_from_material`'s canonical order, and the truths ride inside the material's
per-target pool documents. This module builds that bank from a batch document and the solver records it names, and
CHECKS that every accuracy truth in the material is its own record's, so the material cannot drift from the records.
The Challenge gives a `Kind`: its schemas, its input names, its row width and how one record gives the graded truths.

The batch document::

    {"schema", "challenge": {"id", "version"}, "cases": [], "designs": [{"design_id", "case_id", "inputs"}]}

``cases`` is always the empty list: every bank row is derived from the pool, so a validator's copy has no batch case to
rename or reorder (`copy_package` reads that list). Each record is ``{"case_id", "status": "OK", "outputs"}`` and belongs
to exactly one design.

The batch travels inside every copy, and no copy renames these ids, so they are ranks and nothing else (v2 24 Nov 2026
(c)): designs are listed in the order of their inputs, the n-th is ``d<n>`` with case ``r<n>``, and a record holds only
the outputs its truths are read from. No class, job, campaign or host name is in it. `batch` writes that form; custody
keeps the full solver records and the map.

Optional ``"level_rule_sha256"``: the sha256 of the solve-level rule every record was solved by (custody checks each record
against it before the projection); `pool_pack` builds only when it is the version's registered one.

Whole batch or nothing: a design with no record, a record that is not OK or is typed twice, a pool design with no
record and a truth that differs all refuse the pack (the reference's fault, never a candidate's).

DEVELOPMENT only: no qualification, weight, reward or LIVE authority. The output is private and never public.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass

#: The relative agreement of a material truth with the value its record gives. An identity check between two
#: computations of one number (a sum taken in another order), never a science tolerance.
TRUTH_REL = 1e-12
#: The pool material's input dtype differs from the version's own TRAIN dtype (C4 finding 7: a material quantised to
#: another dtype than the delivered queries keys no design; refused at bank build, never at the grade).
MATERIAL_DTYPE = "pool_only_material_dtype"


_DOCUMENT_KEYS = {"schema", "challenge", "cases", "designs"}
_SHA256 = re.compile(r"[0-9a-f]{64}")


class PoolOnlyBankRefused(ValueError):
    """A typed refusal; the code names the check, never the hidden content."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _require(condition, code):
    if not condition:
        raise PoolOnlyBankRefused(code)


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


@dataclass(frozen=True)
class Kind:
    """What one Challenge version gives this module."""

    challenge: str
    version: str
    #: the practice-grid kind `pool_version.rows_from_material` takes
    kind: str
    document_schema: str
    evidence_schema: str
    population: str
    input_names: tuple
    #: the width of the version's model row (the bank's reference rows are that wide, and hold no value)
    width: int
    #: ``(inputs, record) -> {output: truth}``: the truths a record gives; raises ValueError on a record it cannot read
    truths: Callable
    #: the output names one record holds, all of them and no other
    record_outputs: tuple
    #: ``([inputs]) -> document``: the version's private law probes of one batch (`pool_law_probes`), or None: it has none
    law_probes: Callable | None = None
    #: the version's TRAIN input dtype (``<f4`` / ``<f8``) its pool material must hold, or None: not checked (every Kind
    #: that names none is exactly what it was)
    input_dtype: str | None = None


def law_probes(kind, document):
    """The law-probe document the pool material of this batch must carry (``"law_probes"``), or None: the version has none.
    The draw is the batch's own input content, so any change of the batch changes it."""
    if kind.law_probes is None:
        return None
    return kind.law_probes([dict(design["inputs"]) for design in document["designs"]])


def ranks(n):
    """``(design_id, case_id)`` of the n-th design of a batch."""
    return f"d{n:05d}", f"r{n:05d}"


def _order(kind, inputs):
    return tuple(float(inputs[name]) for name in kind.input_names)


def batch(kind, rows, *, level_rule_sha256=None):
    """``(document, records)`` of ``rows`` (``[(inputs, outputs)]``) in the one form `sealed_bank` accepts: the designs in
    the order of their inputs, under rank ids. ``level_rule_sha256``: the rule the records were solved by, or None.
    """
    document = {
        "schema": kind.document_schema,
        "challenge": {"id": kind.challenge, "version": kind.version},
        "cases": [],
        "designs": [],
        **(
            {}
            if level_rule_sha256 is None
            else {"level_rule_sha256": level_rule_sha256}
        ),
    }
    records = []
    ordered = sorted(rows, key=lambda row: _order(kind, row[0]))
    for n, (inputs, outputs) in enumerate(ordered):
        design_id, case_id = ranks(n)
        document["designs"].append(
            {
                "design_id": design_id,
                "case_id": case_id,
                "inputs": {name: float(inputs[name]) for name in kind.input_names},
            }
        )
        records.append(
            {
                "case_id": case_id,
                "status": "OK",
                "outputs": {name: outputs[name] for name in kind.record_outputs},
            }
        )
    return document, records


def _resolved(kind, document, records):
    """``[(inputs, record)]``: each design with its one OK record."""
    _require(
        type(document) is dict
        and set(document) in (_DOCUMENT_KEYS, _DOCUMENT_KEYS | {"level_rule_sha256"})
        and document["schema"] == kind.document_schema
        and _SHA256.fullmatch(document.get("level_rule_sha256", "0" * 64)) is not None
        and document["challenge"] == {"id": kind.challenge, "version": kind.version}
        and document["cases"] == []
        and type(document["cases"]) is list
        and type(document["designs"]) is list
        and document["designs"],
        "pool_only_document_malformed",
    )
    by_case = {}
    for record in records if type(records) in (list, tuple) else ():
        case_id = record.get("case_id") if type(record) is dict else None
        _require(type(case_id) is str and case_id, "pool_only_record_malformed")
        _require(case_id not in by_case, "pool_only_record_typed_twice")
        by_case[case_id] = record
    resolved, cases, last = [], set(), None
    for n, design in enumerate(document["designs"]):
        _require(
            type(design) is dict
            and set(design) == {"design_id", "case_id", "inputs"}
            and all(
                type(design[n]) is str and design[n] for n in ("design_id", "case_id")
            ),
            "pool_only_document_malformed",
        )
        inputs = design["inputs"]
        _require(
            type(inputs) is dict
            and set(inputs) == set(kind.input_names)
            and all(_finite(v) for v in inputs.values()),
            "pool_only_design_inputs",
        )
        _require(
            (design["design_id"], design["case_id"]) == ranks(n),
            "pool_only_ids_not_ranks",
        )
        here = _order(kind, inputs)
        _require(last is None or last < here, "pool_only_designs_not_in_input_order")
        last = here
        cases.add(design["case_id"])
        record = by_case.get(design["case_id"])
        _require(record is not None, "pool_only_record_missing")
        _require(record.get("status") == "OK", "pool_only_record_not_ok")
        _require(
            set(record) == {"case_id", "status", "outputs"}
            and type(record["outputs"]) is dict
            and set(record["outputs"]) == set(kind.record_outputs),
            "pool_only_record_fields",
        )
        resolved.append(
            ({name: float(inputs[name]) for name in kind.input_names}, record)
        )
    _require(set(by_case) == cases, "pool_only_record_without_design")
    return resolved


def _same(value, truth):
    """Whether a material truth is the record's, scalar or waveform, to `TRUTH_REL`."""
    if type(value) in (list, tuple) or type(truth) in (list, tuple):
        if (
            type(value) not in (list, tuple)
            or type(truth) not in (list, tuple)
            or len(value) != len(truth)
        ):
            return False
        if not all(_finite(v) for v in (*value, *truth)):
            return False
        scale = max((abs(v) for v in truth), default=0.0)
        return all(
            abs(a - b) <= TRUTH_REL * scale for a, b in zip(value, truth, strict=True)
        )
    if not (_finite(value) and _finite(truth)):
        return False
    return abs(value - truth) <= TRUTH_REL * abs(truth)


def _check_truths(kind, material, resolved):
    """Every accuracy truth of ``material`` is its own record's; the record is found by the design's model row, quantised
    to the bank's dtype exactly as the delivered query holds it."""
    import numpy as np

    from carbon.scoring import pool_grader

    dtype = np.dtype(material["input_dtype"])
    if kind.input_dtype is not None:
        _require(dtype == np.dtype(kind.input_dtype), MATERIAL_DTYPE)
    names = list(kind.input_names)
    _require(material["input_names"] == names, "pool_only_material_interface")

    def key(row):
        return tuple(float(dtype.type(row[n])) for n in names)

    by_row = {}
    for inputs, record in resolved:
        row = key(inputs)
        _require(row not in by_row, "pool_only_duplicate_design")
        by_row[row] = (inputs, record)
    read = {}
    for group in material["sets"]:
        for document in group:
            spec = pool_grader.load_pool(document)
            fixed = spec.conditions["fixed"]
            for design, truth in zip(spec.designs, spec.truths, strict=True):
                row = {
                    **fixed,
                    **dict(zip(material["design_names"], design, strict=True)),
                }
                _require(set(row) == set(names), "pool_only_material_interface")
                where = key(row)
                _require(where in by_row, "pool_only_design_without_record")
                if where not in read:
                    inputs, record = by_row[where]
                    try:
                        read[where] = kind.truths(inputs, record)
                    except (ValueError, KeyError, TypeError):
                        raise PoolOnlyBankRefused(
                            "pool_only_record_unreadable"
                        ) from None
                _require(type(truth) is dict and truth, "pool_only_truth_malformed")
                for output, value in truth.items():
                    _require(output in read[where], "pool_only_truth_not_in_the_record")
                    _require(
                        _same(value, read[where][output]),
                        "pool_only_truth_differs_from_record",
                    )


def sealed_bank(kind, document, records, *, pool):
    """The batch as an all-pool bank (the development bank's format, every row a pool row), with the material as
    ``bank["pool"]`` and the records as the solver evidence."""
    import numpy as np

    from carbon.challenge_kit.physical_pack import _canonical
    from carbon.scoring import pool_exam, pool_version

    _require(isinstance(kind, Kind), "pool_only_kind_required")
    _require(pool is not None, "pool_only_material_missing")
    try:
        pool_version.check_material(pool)
    except pool_exam.ExamRefused:
        raise PoolOnlyBankRefused("pool_only_material_malformed") from None
    _require(pool["version"] == kind.version, "pool_only_material_version")
    _require(pool["kind"] == kind.kind, "pool_only_material_kind")
    resolved = _resolved(kind, document, records)
    _check_truths(kind, pool, resolved)
    _require(
        pool.get("law_probes") == law_probes(kind, document),
        "pool_only_law_probes_not_the_batchs",
    )
    dtype = pool["input_dtype"]
    rows = pool_version.rows_from_material(pool, dtype=dtype, challenge=kind.kind)
    _require(rows, "pool_only_rows_missing")
    inputs = np.asarray([x for _, _, x in rows], dtype=dtype).reshape(
        (len(rows), len(kind.input_names))
    )
    references = np.full((len(rows), kind.width), np.nan, dtype=dtype)
    inputs.setflags(write=False)
    references.setflags(write=False)
    return {
        "case_ids": tuple(case_id for case_id, _, _ in rows),
        "cohorts": (pool_exam.POOL_COHORT,) * len(rows),
        "inputs": inputs,
        "references": references,
        "reference_records": [record for _, record, _ in rows],
        "reference_present": (False,) * len(rows),
        "solver_evidence": _canonical(
            {
                "schema": kind.evidence_schema,
                "document": document,
                "records": [record for _, record in resolved],
            }
        ),
        "decision_coverage": "POOL_EXAM_AND_MENUS",
        "population": kind.population,
        "pool": pool,
    }


__all__ = [
    "TRUTH_REL",
    "Kind",
    "PoolOnlyBankRefused",
    "batch",
    "law_probes",
    "ranks",
    "sealed_bank",
]
