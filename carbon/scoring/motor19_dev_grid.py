"""Motor 1.9's development bank and adapter.

The bank is Motor 1.9's public PRACTICE bank: the 194 rows of its own public TRAIN (``motor-dev-train-1p9-v2``,
`physical_public_train.load_public_train`, npz ca21e447), every row in the TRAIN's order under its own case id, cohort
``practice``, the 20 inputs and the 246-wide references (`carbon.motor.row19`) in the interface's order (model-eval
ruling 27 Nov 2026, the RB 2.0 rule: no new solves). The labels are public already; a score on these rows is a plumbing
and interface check, in-sample, never a predictor of the hidden grade. The practice scale is the 1.9 registered
measurement's own (no new normalisation); iron loss is report-only in practice as on W3. The 1.8 development bank and
the 1.9 magnet file (``motor-dev-bank-1p9-magnet-v1.json``) are no longer read for 1.9. The bank refuses with the TRAIN
(an unfrozen TRAIN is HUMAN_INPUT); never 1.8's bank.

The development adapter is Motor 1.9's own module (`motor19_dual_pack`) selecting the PRACTICE rows out by cohort name
as `motor_dev_grid` does; with the practice-only bank there are no grid rows, so it refuses by name (door-code, 27
Nov) and practice feedback is the practice summary alone. Registered by the 1.9 dispatch (`dev_grid.register`).
"""

from __future__ import annotations

CHALLENGE = "electric-motor-magnetics"
VERSION = "1.9"
#: The 1.9 TRAIN the practice bank is, by its registered name (the version registry's ``train``).
TRAIN = "motor-dev-train-1p9-v2"
#: The development adapter's refusal on the practice-only bank (no grid rows to measure).
PRACTICE_ONLY = "motor19_dev_bank_is_practice_only"


class DevBankUnavailable(ValueError):
    """The 1.9 development bank cannot be served (the Challenge's material, never a candidate's)."""


def _versions():
    """The Motor versions on the 1.9 row (`motor19_dual_pack.VERSIONS`), each with this development bank and adapter."""
    from carbon.scoring import motor19_dual_pack as m19

    return m19.VERSIONS


def bank(version=VERSION):
    """Motor 1.9's development bank (see the module docstring)."""
    from carbon.challenge_kit import physical_public_train
    from carbon.motor import row19
    from carbon.scoring import motor_dev_grid

    if version not in _versions():
        raise DevBankUnavailable("motor19_dev_bank_is_for_1.9_only")
    train = physical_public_train.load_public_train(CHALLENGE, version)
    case_ids = tuple(train["case_ids"])
    inputs = train["inputs"].copy()
    references = train["targets"].copy()
    if (
        not case_ids
        or len(set(case_ids)) != len(case_ids)
        or inputs.shape[0] != len(case_ids)
        or references.shape != (len(case_ids), row19.WIDTH)
    ):
        raise DevBankUnavailable("motor19_dev_bank_train_shape")
    inputs.setflags(write=False)
    references.setflags(write=False)
    provenance = train["provenance"]
    return {
        "case_ids": case_ids,
        "cohorts": (motor_dev_grid.PRACTICE,) * len(case_ids),
        "inputs": inputs,
        "references": references,
        "reference_records": [{"status": "OK", "case_id": case} for case in case_ids],
        "reference_present": (True,) * len(case_ids),
        # the TRAIN's own provenance identity joins the bank's identity: the definition's receipt binds it
        "solver_evidence": b"motor19-train:"
        + str(provenance.get("train_sha256", "")).encode("ascii"),
    }


def adapter(version=VERSION):
    """Motor 1.9's development adapter: `motor19_dual_pack` (the torque slice to Motor's sealed grader) under the 1.9
    entry's development evaluation, the PRACTICE rows selected out by cohort name (`motor_dev_grid`'s rule). With the
    practice-only bank it refuses by name (`PRACTICE_ONLY`): it is registered, but it never measures an empty grid.
    """
    from carbon.challenge_kit import version_registry
    from carbon.scoring import motor19_dual_pack as m19
    from carbon.scoring import motor_dev_grid
    from carbon.scoring import motor_sealed_dual_pack as sealed
    from carbon.scoring import physical_dual_pack as physical

    if version not in _versions():
        raise DevBankUnavailable("motor19_dev_adapter_is_for_1.9_only")
    evaluation, case_id = version_registry.entry(
        CHALLENGE, version
    ).development_evaluation

    class _Adapter(physical.Variant):
        FILES = (
            *m19.FILES,
            "motor_dev_grid.py",
            "motor18_dev_grid.py",
            "motor19_dev_grid.py",
        )

        def definition(self, *, bank, train_raw):
            grid = motor_dev_grid.grid_bank(bank)
            if not len(grid["case_ids"]):
                # the 1.9 bank is the PRACTICE cohort alone (door-code's pick (b), 27 Nov): there is no grid to
                # measure, so the adapter refuses by name; practice feedback is the practice summary alone
                raise sealed.Refused(PRACTICE_ONLY)
            return m19.definition(bank=grid, train_raw=train_raw)

        def measure(self, *, bank_rows, outputs, repeats, **rest):
            keep = [
                i
                for i, r in enumerate(bank_rows)
                if r["cohort"] != motor_dev_grid.PRACTICE
            ]
            if not keep:
                raise sealed.Refused(PRACTICE_ONLY)
            if len(keep) == len(bank_rows) or len(outputs) != len(bank_rows):
                raise sealed.Refused("motor_dev_grid_practice_rows")
            return m19.measure(
                bank_rows=[bank_rows[i] for i in keep],
                outputs=[outputs[i] for i in keep],
                repeats=[[row[i] for i in keep] for row in repeats],
                **rest,
            )

    return _Adapter(m19, version, evaluation, case_id)
