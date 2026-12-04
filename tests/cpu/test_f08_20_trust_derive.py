"""RB 2.0's trust derive (carbon/challenge_kit/f08_20_trust_derive.py; owner TRUST-REQUIRED-FLOOR0-3EXAMS, door-code 10793).

Claims:
1. Its ``OUTPUTS`` are exactly `f08_v2_train.GRADED_OUTPUTS`, in order (one trust output per scored output).
2. The build row's derive check accepts its bytes (``derive`` defined, no import beyond `exam_build.TRUST_IMPORTS`), and
   the grade's trust read takes the same OUTPUTS from those bytes without importing them.
3. ``derive`` returns the 22 native graded columns unchanged.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from carbon.challenge_kit import f08_20_trust_derive as derive_module
from carbon.challenge_kit import f08_v2_train
from carbon.challenge_registry import exam_build
from carbon.scoring import pool_trust

SOURCE = Path(derive_module.__file__).read_bytes().replace(b"\r\n", b"\n")


def test_one_trust_output_per_scored_output_in_order():
    assert derive_module.OUTPUTS == f08_v2_train.GRADED_OUTPUTS
    assert len(derive_module.OUTPUTS) == 22


def test_the_build_check_and_the_trust_read_accept_the_bytes():
    exam_build._check_derive(SOURCE)
    assert pool_trust.derive_outputs(SOURCE) == f08_v2_train.GRADED_OUTPUTS


def test_the_derive_is_the_identity_on_the_graded_columns():
    rows = np.arange(3 * 22, dtype=np.float32).reshape(3, 22)
    assert np.array_equal(derive_module.derive(rows, None), rows)
