"""A Motor 1.1 sealed exam batch as a private evaluation bank (Validator,
2026-10-20; the F02/F08 pattern).

The sealed batch document and its terminal records become a bank shaped
exactly as ``physical_pack.development_bank`` returns Motor's (its six keys,
float64 inputs in the interface's order, the 60-angle torque curve laid out by
the interface's slice, and the runner records carried verbatim as the
development bank carries them). Its private roles are written as the
development pack writes them.

Whole batch or nothing: every case must have exactly one `OK` record from the
pinned image with a finite curve of the exam's length; otherwise the pack is
refused (the batch fails QA and the backlog serves another version). The
cohort is `screening`, the family's own kind; how the sealed evaluation
version grades it is the scoring producer's (`motor-dual-sealed-batch-30-v2`).
Limits, straddle and spot-checks are the exam-batch QA's, not this module's.

DEVELOPMENT only: no qualification, weight, reward or LIVE authority. The
output is private; it is never written to a public surface.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np

COHORT = "screening"
EVIDENCE_SCHEMA = "carbon.motor.sealed-batch-evidence.v1"


class SealedPackRefused(ValueError):
    """A typed refusal; the code names the check, never the hidden content."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _canonical(value) -> bytes:
    from carbon.challenge_kit.physical_pack import _canonical as canonical

    return canonical(value)


#: The structural fill of a wider model row's non-truth columns (a constant, so a test can prove no reader scores them).
_ROW_PAD = 0.0


def _model_row_width(version):
    """The width of a version's model row when it is wider than the sealed torque slice, else None (every other
    version: the bank's reference width is the torque slice's)."""
    if version == "1.8":
        from carbon.motor import row18

        return row18.WIDTH
    from carbon.scoring import motor19_dual_pack

    if version in motor19_dual_pack.VERSIONS:
        from carbon.motor import row19

        return row19.WIDTH
    return None


def sealed_bank(document, records, *, version="1.1") -> dict:
    """The sealed batch as a bank in Motor's ``development_bank`` format."""
    from carbon.challenge_kit import physical_public_train
    from carbon.challenge_validator import motor_sealed as sealed

    if version not in sealed.SERVED_VERSIONS:
        raise SealedPackRefused("motor_sealed_version")
    try:
        cases = sealed.check_document(document)
    except ValueError:
        raise SealedPackRefused("motor_sealed_document_malformed") from None
    by_case = {}
    for record in records:
        case_id = record.get("case_id") if type(record) is dict else None
        if case_id not in cases or case_id in by_case:
            raise SealedPackRefused("motor_sealed_records_mismatch")
        by_case[case_id] = record
    if set(by_case) != set(cases):
        raise SealedPackRefused("motor_sealed_case_unresolved")
    interface = physical_public_train.numeric_interface_document(sealed.CHALLENGE_ID)
    names, slices = interface["input_names"], interface["target_slices"]
    width = max(end for _, end in slices.values())
    case_ids, rows, references, out_records = [], [], [], []
    for case_id in sorted(cases):
        inputs, record = cases[case_id], by_case[case_id]
        try:
            sealed.check_reference(record, inputs)
        except ValueError:
            raise SealedPackRefused("motor_sealed_record_malformed") from None
        if record["status"] != "OK":
            raise SealedPackRefused("motor_sealed_case_unresolved")
        target = [0.0] * width
        for name, (start, end) in slices.items():
            value = record["outputs"][name]
            value = value if type(value) is list else [value]
            if len(value) != end - start:
                raise SealedPackRefused("motor_sealed_bank_shape")
            target[start:end] = [float(v) for v in value]
        case_ids.append(case_id)
        rows.append([float(inputs[n]) for n in names])
        references.append(target)
        out_records.append(record)
    inputs_array = np.asarray(rows, dtype="<f8")
    targets = np.asarray(references, dtype="<f8")
    if (
        inputs_array.shape != (sealed.BATCH_CASES, len(names))
        or targets.shape != (sealed.BATCH_CASES, width)
        or not np.isfinite(inputs_array).all()
        or not np.isfinite(targets).all()
    ):
        raise SealedPackRefused("motor_sealed_bank_shape")
    row_width = _model_row_width(version)
    if row_width is not None:
        # The model's answer is wider than the sealed truth's torque slice (Motor 1.8's 240-wide row): the bank's reference
        # rows are that wide too, because the producer reads ONE width from the bank for the registered output shape, the
        # reference rows and the check of every answer. The torque slice is the sealed truth; the other columns are
        # structural padding (zeros) that no measure reads (Motor's measure reads each reference RECORD's torque, and a
        # probe or pool row carries no reference at all).
        padded = np.full((targets.shape[0], row_width), _ROW_PAD, dtype="<f8")
        padded[:, : targets.shape[1]] = targets
        targets = padded
    inputs_array.setflags(write=False)
    targets.setflags(write=False)
    evidence = _canonical(
        {"schema": EVIDENCE_SCHEMA, "document": document, "records": out_records}
    )
    return {
        "case_ids": tuple(case_ids),
        "cohorts": (COHORT,) * len(case_ids),
        "inputs": inputs_array,
        "references": targets,
        "reference_records": out_records,
        "solver_evidence": evidence,
    }


GRID_COHORT = "decision_sealed_grid"
GRID_EVIDENCE_SCHEMA = "carbon.motor.sealed-grid-batch-evidence.v1"


#: Base points of the private probes (physics half v1); each carries the base,
#: two 1% moves per input (8 inputs) and the two current-law rows.
PROBE_BASES = 4


def _with_probes(bank, cases, dtype, challenge="motor", pool=None):
    """``bank`` with the private probes appended as unreferenced rows, seeded by
    the batch input content (never ids or order) inside the buildable region."""
    from carbon.scoring import motor_physics, probe_design

    return probe_design.with_probes(
        bank,
        list(cases.values()),
        challenge=challenge,
        bounds=list(motor_physics.PROBE_BOUNDS),
        valid=motor_physics.valid_geometry,
        bases=PROBE_BASES,
        dtype=dtype,
        pool=pool,
        extra=motor_physics.probe_extra(),
    )


def grid_bank(document, records, *, version="1.1", probes=True, pool=None) -> dict:
    """A sealed grid batch (OWNER-MOTOR-EXAM-GRID-01) as a bank: the placed
    bank's checks and shape, one cohort `decision_sealed_grid` for all 30 cells
    and each record naming its grid cell, `design_id` (`design-0..4`) and
    `condition_id` (`condition-0..5`), in sorted input order, as Cooling's sealed
    grid does (VALIDATOR_RULING_MOTOR_GRID_SPLIT_20261022). The dual adapter's D
    groups by `condition_id`. A pool-only batch (Motor 1.9 with no grid) is
    `motor_pool_only_pack`'s."""
    from carbon.challenge_kit import motor_pool_only_pack

    if motor_pool_only_pack.is_document(document):
        return motor_pool_only_pack.sealed_bank(
            document, records, version=version, pool=pool
        )
    from carbon.challenge_validator import motor_sealed_grid as grid
    from carbon.motor_grid_exam.domain import CONDITION_INPUTS, DESIGN_INPUTS
    from carbon.motor_grid_exam.population import grid_of

    try:
        cases = grid.check_document(document)
    except ValueError:
        raise SealedPackRefused("motor_sealed_document_malformed") from None
    bank = sealed_bank(
        dict(document, schema=grid.motor_sealed.DOCUMENT_SCHEMA),
        records,
        version=version,
    )
    designs, conditions = grid_of(list(cases.values()))
    design_id = {d: f"design-{i}" for i, d in enumerate(designs)}
    condition_id = {c: f"condition-{i}" for i, c in enumerate(conditions)}
    out_records = []
    for case_id, record in zip(
        bank["case_ids"], bank["reference_records"], strict=True
    ):
        inputs = cases[case_id]
        out_records.append(
            {
                **record,
                "design_id": design_id[tuple(inputs[k] for k in DESIGN_INPUTS)],
                "condition_id": condition_id[
                    tuple(inputs[k] for k in CONDITION_INPUTS)
                ],
            }
        )
    evidence = _canonical(
        {"schema": GRID_EVIDENCE_SCHEMA, "document": document, "records": out_records}
    )
    grid = {
        **bank,
        "cohorts": (GRID_COHORT,) * len(bank["case_ids"]),
        "reference_records": out_records,
        "solver_evidence": evidence,
    }
    if pool is not None and not probes:
        raise SealedPackRefused("motor_sealed_pool_needs_probes")
    return _with_probes(grid, cases, "<f8", pool=pool) if probes else grid


def private_roles(bank) -> dict[str, bytes]:
    """The bank's private roles, byte for byte as the development pack's."""
    from carbon.challenge_kit.f02_sealed_pack import private_roles as roles

    return roles(bank)


def write_private_roles(root, bank) -> dict:
    """Write the private roles under a new, empty, owner-only ``root``."""
    root = Path(root)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if any(root.iterdir()):
        raise SealedPackRefused("motor_sealed_pack_not_empty")
    (root / "private").mkdir(mode=0o700)
    entries = {}
    for role, body in private_roles(bank).items():
        name = f"private/{role}.{'npz' if role == 'case_bank' else 'json'}"
        fd = os.open(root / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(body)
        entries[role] = {"path": name}
    return entries


__all__ = ["SealedPackRefused", "private_roles", "sealed_bank", "write_private_roles"]
