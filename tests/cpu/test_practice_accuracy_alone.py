"""Practice feedback of a version with no design half (owner SCORING-3PART-ACCURACY; v2 24 Nov 2026).

Claims: keyed on the published kind alone, the document shows no design value, no design parts, no design minimum and no
total; the accuracy and the gates stay; only a version whose committed published file says that kind has it.
"""

from __future__ import annotations

import json

import pytest
from test_practice_minimums import KIND, VERSION, _doc, _register

from carbon.challenge_registry import published_exam
from carbon.scoring import practice_dual, practice_grid

CHALLENGE = practice_grid.adapter(KIND, VERSION).CHALLENGE


@pytest.fixture
def accuracy_kind(monkeypatch):
    real = published_exam.registered_pool
    monkeypatch.setattr(
        published_exam,
        "registered_pool",
        lambda challenge, version: (
            {"kind": published_exam.ACCURACY_PARTS}
            if (challenge, version) == (CHALLENGE, VERSION)
            else real(challenge, version)
        ),
    )


def test_only_a_published_accuracy_parts_file_is_scored_by_accuracy_alone():
    import registry_rows

    # a version is scored by accuracy alone exactly when a committed published file says so, or the code publishes it as
    # a Carbon-JAX v3 mainnet exam (an accuracy-parts block of its own)
    named = registry_rows.published_parts_versions() | set(
        published_exam._V3_MAINNET_EXAMS
    )
    assert named <= set(published_exam.served())
    for key in published_exam.served():
        assert practice_dual._scored_by_accuracy_alone(*key) is (key in named)


def test_a_live_document_is_the_one_before(monkeypatch):
    document = _doc()
    monkeypatch.setattr(practice_dual, "_scored_by_accuracy_alone", lambda *key: False)
    assert json.dumps(_doc(), sort_keys=True) == json.dumps(document, sort_keys=True)
    assert type(document["total"]) is float and document["design_parts"]


def test_the_accuracy_kind_shows_no_design_half_and_no_total(accuracy_kind):
    monkey = pytest.MonkeyPatch()
    with monkey.context() as patch:
        patch.setattr(practice_dual, "_scored_by_accuracy_alone", lambda *key: False)
        plain = _doc()
    document = _doc()
    assert set(document) == set(plain)
    for name in ("total", "design_value", "decision_outcome"):
        assert document[name] is None
    assert document["design_parts"] == {}
    changed = {
        "total",
        "design_value",
        "design_parts",
        "decision_outcome",
        "note",
    }
    for name in set(plain) - changed:
        assert document[name] == plain[name], name
    assert type(document["accuracy"]) is float
    assert document["note"] == published_exam.PRACTICE_PARTS
    assert "0.5" not in document["note"] and "design" not in document["note"]


def _without_design(monkeypatch):
    """The version's development measure with no design value at all (a bank with no design legs)."""
    adapter = practice_grid.adapter(KIND, VERSION)
    original = adapter.measure

    def measure(**kwargs):
        measured = {**original(**kwargs), "D": None}
        measured.pop("design_fidelity", None)
        return measured

    monkeypatch.setattr(adapter, "measure", measure)
    real = practice_grid.adapter
    monkeypatch.setattr(
        practice_grid,
        "adapter",
        lambda kind, version: (
            adapter if (kind, version) == (KIND, VERSION) else real(kind, version)
        ),
    )


def test_the_accuracy_never_waits_on_a_design_value(accuracy_kind, monkeypatch):
    expected = _doc()["accuracy"]
    _without_design(monkeypatch)
    document = _doc()
    assert document["accuracy"] == expected and type(expected) is float
    assert document["status"] == "PRACTICE_SCORED"
    assert document["total"] is None and document["design_value"] is None


def test_every_other_version_still_needs_both(monkeypatch):
    _without_design(monkeypatch)
    document = _doc()
    assert document["accuracy"] is None and document["total"] is None


def test_a_design_minimum_never_decides_its_status(accuracy_kind, monkeypatch):
    _register(monkeypatch, A=0.0, D=2.0)
    document = _doc()
    assert list(document["minimums"]["legs"]) == ["A"]
    assert document["status"] == "PRACTICE_SCORED" and document["failed_legs"] == []
    _register(monkeypatch, A=2.0, D=0.0)
    document = _doc()
    assert document["status"] == "PRACTICE_BELOW_MINIMUM"
    assert document["failed_legs"] == ["A"]


def test_a_failed_gate_still_outranks_and_an_unavailable_document_is_unchanged():
    base = {
        "available": True,
        "eligible": False,
        "minimums": {"status": "SET", "legs": {"D": {"met": False}}},
        "total": None,
    }
    document = practice_dual.accuracy_alone(base)
    assert document["status"] == "PRACTICE_GATE_FAILED"
    assert document["failed_legs"] == []
    assert document["minimums"] == {"status": "NOT_YET_SET", "legs": {}}
    refused = practice_dual.unavailable_v2(KIND, VERSION, "x")
    assert practice_dual.accuracy_alone(refused) is refused
