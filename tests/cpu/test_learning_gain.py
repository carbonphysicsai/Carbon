"""Learning gain in the grade breakdown (model-eval 10222, bank 10156 GAP 3): a grade's accuracy per registered part and
overall, minus ONE registered reference model's on the same hidden cases; custody only, never a score input.

Claims:
1. `pool_physics_score.family_means` gives exactly the per-part values `compose` averages: compose is their mean, bit
   for bit, for every synthetic contribution set.
2. A breakdown with no part accuracies is v1 byte for byte (every grade today); one with them is v2 and carries
   ``accuracy_parts`` and ``learning_gain``; the king card reads both versions.
3. `learning_gain`: no reference registered, a malformed one or another exam's gives UNAVAILABLE with its reason (never
   a stand-in); a reference on the same exam gives grade minus reference per part and overall, None where either side
   has no value, with the reference's sha256 and failed-case count.

Every value is a SYNTHETIC fixture (`test_king_card`).
"""

from __future__ import annotations

import statistics
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_king_card import EXAM, _document, _render

from carbon.scoring import grade_breakdown as gb
from carbon.scoring import pool_physics_score as ps

REF = "sha256:" + "9" * 64
PARTS = {"parts": {"hard": 0.6, "limit": 0.3, "transfer": None}, "overall": 0.45}


def _contributions():
    return [
        {("hard", "K1", "f"): (1.2, 2), ("limit", "K2", "f"): (0.9, 3)},
        {("hard", "K1", "f"): (0.4, 1), ("hard", "K3", "g"): (2.0, 4)},
        {("transfer", "K4", "f"): (0.0, 0)},  # a cell with no case never enters
    ]


def _reference(**change):
    return {
        "schema": gb.REFERENCE_SCHEMA,
        "challenge_id": "electric-motor-magnetics",
        "challenge_version": "1.8",
        "exam_key": EXAM,
        "reference_sha256": REF,
        "hidden": {
            "parts": {"hard": 0.5, "limit": 0.4, "transfer": 0.2},
            "overall": 0.35,
        },
        "decision": None,
        "failed_cases": 2,
        **change,
    }


def test_the_part_values_are_the_ones_compose_averages():
    contributions = _contributions()
    means = ps.family_means(contributions)
    assert set(means) == {"hard", "limit"}
    assert means["hard"] == statistics.fmean([(0.0 + 1.2 + 0.4) / 3, 2.0 / 4])
    assert ps.compose(contributions) == statistics.fmean(means.values())
    assert ps.family_means([{("hard", "K1", "f"): (0.0, 0)}]) == {}
    assert ps.compose([{("hard", "K1", "f"): (0.0, 0)}]) is None


def test_no_part_accuracies_keep_the_breakdown_v1():
    document = _document()
    assert document["schema"] == gb.SCHEMA and set(document) == gb.FIELDS


def test_part_accuracies_make_it_v2_and_the_card_still_reads_it():
    gain = gb.learning_gain(PARTS, _reference(), EXAM)
    document = _document(accuracy_parts=PARTS, learning_gain_value=gain)
    assert document["schema"] == gb.SCHEMA_V2 and set(document) == gb.FIELDS_V2
    assert document["accuracy_parts"]["parts"]["transfer"] is None
    assert document["learning_gain"]["status"] == gb.GAIN_MEASURED
    # the card renders the same public values from a v1 and a v2 breakdown of the same grade
    assert _render(document) == _render(_document())


def test_learning_gain_is_grade_minus_reference_on_the_same_exam():
    gain = gb.learning_gain(PARTS, _reference(), EXAM)
    assert gain["reference_sha256"] == REF and gain["failed_reference_cases"] == 2
    assert gain["hidden"]["parts"]["hard"] == pytest.approx(0.1)
    assert gain["hidden"]["parts"]["limit"] == pytest.approx(-0.1)
    assert (
        gain["hidden"]["parts"]["transfer"] is None
    )  # the grade has no transfer value
    assert gain["hidden"]["overall"] == pytest.approx(0.1)
    assert (
        gain["decision"] is None
    )  # recorded apart once the grade measures the decision set


@pytest.mark.parametrize(
    "reference, reason",
    [
        (None, "learning_reference_unregistered"),
        ({"schema": "other"}, "learning_reference_malformed"),
        (_reference(exam_key="sha256:" + "1" * 64), "learning_reference_exam_differs"),
        (_reference(reference_sha256="not-a-digest"), "learning_reference_malformed"),
        (
            _reference(hidden={"parts": {"hard": "x"}, "overall": 0.1}),
            "learning_reference_malformed",
        ),
    ],
)
def test_no_sound_reference_is_unavailable_never_a_stand_in(reference, reason):
    gain = gb.learning_gain(PARTS, reference, EXAM)
    assert gain["status"] == gb.GAIN_UNAVAILABLE and gain["reason"] == reason
    assert gain["hidden"] is None
    # an unavailable gain still writes a valid v2 breakdown
    document = _document(accuracy_parts=PARTS, learning_gain_value=gain)
    assert document["learning_gain"]["reason"] == reason


def test_a_v2_breakdown_is_written_once_and_read_back(tmp_path):
    """RB C1b (case-procs 17398): write refused every v2 document as grade_breakdown_document_invalid, so a
    grade that offered its part accuracies kept no breakdown. It is now re-checked whole and written once, like
    v1."""
    import json

    directory = tmp_path / "custody"
    directory.mkdir(mode=0o700)
    gain = gb.learning_gain(PARTS, _reference(), EXAM)
    document = _document(accuracy_parts=PARTS, learning_gain_value=gain)
    assert document["schema"] == gb.SCHEMA_V2
    path = gb.write(directory, document)
    assert json.loads(path.read_bytes()) == document
    # the same bytes again: nothing changes
    assert gb.write(directory, document) == path
    # a v2 document whose v2 fields do not re-check still refuses
    broken = {**document, "learning_gain": {"status": "MEASURED"}}
    with pytest.raises(gb.GradeBreakdownRefused):
        gb.write(tmp_path / "custody", broken)
    # and a v1 document still writes as before
    other = tmp_path / "v1"
    other.mkdir(mode=0o700)
    assert json.loads(gb.write(other, _document()).read_bytes()) == _document()
