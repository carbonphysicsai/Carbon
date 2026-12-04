"""The one per-case sigma read (bank 10156 GAP 1): `pool_trust.case_sigma` joins each case of the per-case error file to
the candidate's retained ``sigma.json`` by ``row_index`` and gives sigma per trust output and sigma over U beside it.

Claims:
1. Sigma is the trainer's transform (floor + exp(column)) of the case's own bank row, and sigma over U uses that case's U.
2. A case whose U is not above zero, or a trust output the case file does not measure, gives None, never a guess.
3. No sigma file is ABSENT and an unreadable one INVALID, every value None; a case row outside the file refuses.
4. Every case source is kept, with its source code, so the reader keeps hidden and decision cases apart.

Synthetic per-case record and floors only (`test_pool_trust`).
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_pool_trust import TRUST, _content, _sigma_json

from carbon.scoring import pool_trust as pt
from carbon.scoring import self_trust as st


def test_sigma_and_sigma_over_u_per_case():
    content = _content()
    content["u"] = [[2.0, 1.0] for _ in content["row_index"]]
    raw = _sigma_json(lambda s: s)
    got = pt.case_sigma(content, raw, TRUST)
    assert got["status"] == st.PRESENT and got["outputs"] == ["f_hz", "s_mpa"]
    assert got["row_index"] == content["row_index"]
    columns = json.loads(raw)
    for i, row in enumerate(content["row_index"]):
        f_hz = TRUST.sigma_floor[0] + math.exp(columns[row][0])
        assert got["sigma"][i][0] == pytest.approx(f_hz)
        assert got["sigma_over_u"][i][0] == pytest.approx(f_hz / 2.0)


def test_no_u_or_an_unmeasured_output_is_none():
    content = _content()
    content["u"] = [[0.0, 1.0] for _ in content["row_index"]]
    content["output_names"] = ["f_hz", "other"]
    got = pt.case_sigma(content, _sigma_json(lambda s: s), TRUST)
    assert all(r[0] is None for r in got["sigma_over_u"])  # U 0
    assert all(r[1] is None for r in got["sigma_over_u"])  # s_mpa not measured
    assert all(r[1] is not None for r in got["sigma"])  # the stated sigma is still read


def test_absent_and_unreadable_files_and_a_row_outside_refuse():
    content = _content()
    absent = pt.case_sigma(content, None, TRUST)
    assert absent["status"] == st.ABSENT
    assert all(v is None for r in absent["sigma"] for v in r)
    invalid = pt.case_sigma(content, b"not json", TRUST)
    assert invalid["status"] == st.INVALID
    short = json.dumps([[0.0, 0.0]]).encode()
    with pytest.raises(pt.PoolTrustRefused, match="row_not_in_sigma"):
        pt.case_sigma(content, short, TRUST)


def test_every_case_source_is_kept_with_its_code():
    content = _content()
    content["source"] = [i % 3 for i in range(len(content["row_index"]))]
    got = pt.case_sigma(content, _sigma_json(lambda s: s), TRUST)
    assert got["source"] == content["source"]
    assert len(got["sigma"]) == len(content["row_index"])
