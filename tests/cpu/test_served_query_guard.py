"""The served-query guard (Lead 15790, exam-rb 15795): a threshold or admission query asks only rows the door serves.

Synthetic pool material on Motor's real interface (`test_pool_pack.material`): nothing here is a production value.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from carbon.scoring import pool_version

REPOSITORY = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPOSITORY / "tests" / "cpu"))
sys.path.insert(0, str(REPOSITORY / "scripts" / "dev" / "sealed_exam"))

import served_query_guard as guard
from test_pool_pack import MOTOR, NAMES, material


def _query(source, dtype):
    """The served rows themselves, as a custody query would hold them (inputs by name, with their case ids)."""
    rows = pool_version.rows_from_material(source, dtype=dtype, challenge=MOTOR)
    return [
        {"case_id": case_id, "inputs": dict(zip(NAMES, values, strict=True))}
        for case_id, _record, values in rows
    ]


@pytest.mark.parametrize("dtype", ["<f8", "<f4"])
def test_a_query_of_the_served_rows_passes(dtype):
    source = material(dtype)
    query = _query(source, dtype)
    assert guard.check(source, query, challenge=MOTOR) == len(query) == 200


def test_a_query_row_with_one_input_the_door_never_serves_is_refused():
    """The RB W3 case: one input set to 0 in the query while the door serves the drawn value."""
    source = material()
    query = _query(source, "<f8")
    name = NAMES[-1]
    for row in query[:3]:
        row["inputs"][name] = 0.0 if row["inputs"][name] != 0.0 else 1.0
        del row["case_id"]
    found = guard.refusals(source, query, challenge=MOTOR)
    assert found == [(i, guard.NOT_SERVED) for i in range(3)]
    with pytest.raises(guard.QueryNotServed) as refused:
        guard.check(source, query, challenge=MOTOR)
    assert str(refused.value) == f"{guard.NOT_SERVED}=3"


def test_a_float64_query_of_a_float32_bank_passes_only_where_the_cast_is_served():
    source = material("<f4")
    query = _query(source, "<f4")
    # the same row written at more precision than the bank holds is the row the door serves after its own cast
    query[0]["inputs"] = {k: v + 1e-12 for k, v in query[0]["inputs"].items()}
    assert guard.refusals(source, query, challenge=MOTOR) == []


def test_an_incomplete_row_or_a_wrong_case_id_is_refused():
    source = material()
    query = _query(source, "<f8")
    del query[0]["inputs"][NAMES[0]]
    query[1]["inputs"]["not_an_input"] = 1.0
    query[2]["case_id"] = query[3]["case_id"]
    query[4]["inputs"][NAMES[0]] = "x"
    assert guard.refusals(source, query, challenge=MOTOR) == [
        (0, guard.NOT_A_MODEL_ROW),
        (1, guard.NOT_A_MODEL_ROW),
        (2, guard.CASE_ID_DIFFERS),
        (4, guard.NOT_A_MODEL_ROW),
    ]


def test_the_command_line_prints_counts_only_and_stops_with_3(tmp_path, capsys):
    source = material()
    batch = tmp_path / "sealed-batch.json"
    batch.write_text(json.dumps({"pool": source}), encoding="utf-8")
    query = _query(source, "<f8")
    good = tmp_path / "good.jsonl"
    good.write_text("".join(json.dumps(r) + "\n" for r in query), encoding="utf-8")
    args = ["--batch", str(batch), "--challenge", MOTOR]
    assert guard.main([*args, "--query", str(good)]) == 0
    assert capsys.readouterr().out == "SERVED 200 of 200 rows\n"
    query[0]["inputs"][NAMES[-1]] = 123.0
    bad = tmp_path / "bad.jsonl"
    bad.write_text("".join(json.dumps(r) + "\n" for r in query), encoding="utf-8")
    assert guard.main([*args, "--query", str(bad)]) == 3
    out = capsys.readouterr().out
    assert out.startswith("STOP served-query guard: 1 of 200 refused")
    assert "123" not in out  # never an input value
    assert guard.main([*args, "--query", str(tmp_path / "absent.jsonl")]) == 2
