"""The pack pieces of a POOL-ONLY version that no Challenge owns: the all-pool bank test, the definition over zero sealed
rows and its check, and the applied pack with no gate of its own.

`pool_exam.measure_pool` (a version registering ``"pool_only": true``) has no base measure: its gates are the pool's own
(physics, speed, in-range accuracy; `pool_version.PoolVariant` appends them) and its cap is each set's physics A. A
Challenge's own module calls these with its method name and the applied pack whose legs and value weights it keeps.
Ribbed Bracket 2.0 (`f08_20_dual_pack`) keeps its own copies: its bytes are in its producer identity.

DEVELOPMENT only: no qualification, weight, reward or LIVE authority.
"""

from __future__ import annotations

import hashlib


class Refused(ValueError):
    """A typed refusal of the Challenge's pack (never a candidate's failure); the code names the check, never a value."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _require(condition, code):
    if not condition:
        raise Refused(code)


def _sha(raw: bytes) -> str:
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def no_sealed_rows(rest) -> bool:
    """The Challenge's own bank once the pool rows are set aside: it holds NO row."""
    return (
        type(rest) is dict
        and type(rest.get("cohorts")) in (tuple, list)
        and len(rest["cohorts"]) == 0
    )


def is_pool_bank(bank) -> bool:
    """Whether ``bank`` is a pool-only bank: at least one pool row and nothing else (no sealed cell, no probe)."""
    from carbon.scoring import pool_version

    return pool_version.is_pool_bank(bank, no_sealed_rows)


def definition(bank, *, method, graded_outputs):
    """The definition over zero sealed rows: the method, the graded outputs and the receipt of the batch's records. The
    shared module adds the producer, TRAIN and bank pins; `PoolVariant` passes the bank without its pool rows.
    """
    evidence = bank.get("solver_evidence") if type(bank) is dict else None
    _require(type(evidence) is bytes and evidence, "pool_only_evidence_unavailable")
    _require(no_sealed_rows(bank), "pool_only_bank_holds_a_sealed_row")
    return {
        "sealed_method": method,
        "pool_only": True,
        "graded_outputs": list(graded_outputs),
        "reference_receipt_sha256": _sha(evidence),
    }


def validate_definition(document, *, method, graded_outputs):
    """The definition, checked for every field this module writes."""
    receipt = (
        document.get("reference_receipt_sha256") if type(document) is dict else None
    )
    _require(
        type(document) is dict
        and document.get("sealed_method") == method
        and document.get("pool_only") is True
        and document.get("graded_outputs") == list(graded_outputs)
        and type(receipt) is str
        and receipt.startswith("sha256:")
        and len(receipt) == 71,
        "pool_only_definition",
    )
    return document


def applied_pack(registered, bank_rows):
    """The Challenge's registered applied pack (its legs, value weights, combination and decision policy) with NO gate of
    its own."""
    _require(not list(bank_rows), "pool_only_bank_holds_a_sealed_row")
    return {**registered, "hard_gates": []}


def measure(**_):
    """A pool-only version runs no base measure: a call here is a wiring fault."""
    raise Refused("pool_only_has_no_base_measure")
