"""Motor 1.9's development bank (`motor19_dev_grid`). Claims: the bank is the 194 public TRAIN rows of
motor-dev-train-1p9-v2, all cohort practice, 20 inputs and 246-wide references equal to the TRAIN's, in the TRAIN's order
under its own case ids (model-eval ruling 27 Nov 2026); never 1.8's bank; other versions refuse; a TRAIN of another
shape refuses; the 1.9 dispatches register this bank and adapter.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from carbon.challenge_kit import physical_public_train
from carbon.motor import motor19_inputs, row19
from carbon.motor.domain import INPUTS
from carbon.scoring import motor19_dev_grid as m

_SCORING = Path(m.__file__).resolve().parent


def test_the_bank_is_the_public_train_labelled_practice():
    train = physical_public_train.load_public_train(m.CHALLENGE, m.VERSION)
    bank = m.bank()
    assert len(bank["case_ids"]) == 194
    assert bank["case_ids"] == tuple(train["case_ids"])
    assert set(bank["cohorts"]) == {"practice"}
    assert bank["inputs"].shape == (194, len(motor19_inputs.all_names(INPUTS)))
    assert bank["references"].shape == (194, row19.WIDTH)
    assert np.array_equal(bank["inputs"], train["inputs"])
    assert np.array_equal(bank["references"], train["targets"])
    assert bank["reference_present"] == (True,) * 194
    assert [r["case_id"] for r in bank["reference_records"]] == list(bank["case_ids"])
    assert not bank["inputs"].flags.writeable
    assert not bank["references"].flags.writeable
    assert bank["solver_evidence"] == b"motor19-train:" + train["provenance"][
        "train_sha256"
    ].encode("ascii")


def test_the_train_name_is_the_registered_one():
    from carbon.challenge_kit import version_registry

    assert version_registry.entry(m.CHALLENGE, m.VERSION).train == m.TRAIN


def test_another_version_refuses():
    with pytest.raises(m.DevBankUnavailable):
        m.bank("1.8")
    with pytest.raises(m.DevBankUnavailable):
        m.adapter("1.8")


def test_a_train_of_another_width_refuses(monkeypatch):
    train = physical_public_train.load_public_train(m.CHALLENGE, m.VERSION)
    narrow = {**train, "targets": train["targets"][:, :240]}
    monkeypatch.setattr(physical_public_train, "load_public_train", lambda *_a: narrow)
    with pytest.raises(m.DevBankUnavailable):
        m.bank()


def test_the_adapter_refuses_the_practice_only_bank_by_name():
    """door-code (27 Nov): with no grid rows the registered adapter never measures; practice is the summary alone."""
    from carbon.scoring import motor_sealed_dual_pack as sealed

    adapter = m.adapter()
    with pytest.raises(sealed.Refused, match=m.PRACTICE_ONLY):
        adapter.definition(bank=m.bank(), train_raw=b"")
    rows = [{"cohort": "practice"}] * 3
    with pytest.raises(sealed.Refused, match=m.PRACTICE_ONLY):
        adapter.measure(bank_rows=rows, outputs=[[0.0]] * 3, repeats=[])


@pytest.mark.parametrize("module", ["motor19_dual_pack.py", "motor19_pool_only.py"])
def test_the_dispatch_registers_this_bank_and_adapter(module):
    source = (_SCORING / module).read_text(encoding="utf-8")
    assert "bank=motor19_dev_grid.bank" in source
    assert "adapter=motor19_dev_grid.adapter" in source
