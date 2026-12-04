"""Pool trust collection read from data (case-procs G2 item; model-eval 10131): a version registered by data collects T
from its exam row's build ``trust`` block, the same single source its build trains with.

Claims:
1. A data version with one trust output: `pool_trust.registered` gives its outputs (the pinned derive's ``OUTPUTS``) and
   the row's floors, and the grade hook writes ``trust-record.json`` for it, with no `POOL_TRUST` entry.
2. A derive that names no outputs, or names a different count than the floors, refuses as Carbon's: the hook journals
   and writes nothing (never the grade).
3. An old code-served version keeps its `POOL_TRUST` entry; a version with no trust block reads and writes nothing.
4. Collection only: the record is not amplified (`self_trust.amplifier_for` unchanged).

The exam row, derive and floors are SYNTHETIC fixtures (`test_exam_build_trust`, `test_pool_trust`).
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_exam_build_trust import KEY, _pinned, row  # noqa: F401 (fixture)
from test_pool_trust import SCALES, _accuracy, _content

from carbon.scoring import pool_trust as pt
from carbon.scoring import self_trust as st


@pytest.fixture
def named(row):  # noqa: F811
    row["block"]["trust"]["derive"] = _pinned("zz_synthetic_trust_named")
    return row


class _Adapter:
    challenge_id, challenge_version = KEY


class _Snapshot:
    manifest_digest = "sha256:" + "cd" * 32


def _sigma_one_column():
    content = _content()
    return json.dumps(
        [[math.log(SCALES[content["class_names"][c]])] for c in content["class_index"]]
    ).encode()


def _hook(tmp_path, monkeypatch, sigma):
    from carbon.challenge_validator import lean_recipe_retention as lrr

    journal = []
    monkeypatch.setattr(lrr, "_journal", lambda event, **f: journal.append((event, f)))
    captured = {"case_errors": _content(), "accuracy": _accuracy()}
    artifacts = {} if sigma is None else {"sigma.json": sigma}
    lrr._write_trust_record(
        _Adapter(), "task-1", _Snapshot(), tmp_path, artifacts, captured
    )
    return journal


def test_a_data_version_registers_its_outputs_and_floors_from_its_row(named):
    assert KEY not in pt.POOL_TRUST
    assert pt.registered(*KEY) == pt.PoolTrust(outputs=("f_hz",), sigma_floor=(0.0,))


def test_the_grade_writes_the_trust_record_for_a_data_version(
    named, tmp_path, monkeypatch
):
    journal = _hook(tmp_path, monkeypatch, _sigma_one_column())
    document = json.loads((tmp_path / pt.SIDECAR).read_bytes())
    assert document["schema"] == pt.SCHEMA
    assert (document["challenge_id"], document["version"]) == KEY
    assert document["outputs"] == ["f_hz"]
    assert document["amplified"] is False
    assert st.amplifier_for(*KEY) is None
    assert document["record"]["status"] == st.SCORED
    assert journal[0][0] == "grade_trust"


def test_a_derive_naming_no_outputs_is_carbons_and_writes_nothing(
    row, tmp_path, monkeypatch  # noqa: F811
):
    with pytest.raises(pt.PoolTrustRefused, match="names_no_outputs"):
        pt.registered(*KEY)
    journal = _hook(tmp_path, monkeypatch, _sigma_one_column())
    assert list(tmp_path.iterdir()) == []
    assert journal and journal[0][0] == "grade_sidecar_unwritten"


def test_outputs_and_floors_of_different_counts_refuse(named):
    named["block"]["trust"]["sigma_floor"] = [0.0, 0.0]
    named["block"]["graph_spec"]["trust_outputs"] = 2
    with pytest.raises(pt.PoolTrustRefused, match="differ_from_the_floors"):
        pt.registered(*KEY)


def test_a_code_entry_wins_and_no_trust_block_reads_nothing(named, monkeypatch):
    entry = pt.PoolTrust(outputs=("f_hz", "s_mpa"), sigma_floor=(0.0, 0.01))
    monkeypatch.setitem(pt.POOL_TRUST, KEY, entry)
    assert pt.registered(*KEY) is entry
    monkeypatch.delitem(pt.POOL_TRUST, KEY)
    del named["block"]["trust"]
    named["block"]["graph_spec"]["trust_outputs"] = 0
    assert pt.registered(*KEY) is None
