"""X1 (miner-ux, Option A, v2 9858, door-code 9868): a version scored by accuracy alone shows A alone to the miner.

Its grade stores D equal to A (``pool_exam``: total_rule a_only), so the Launchpad projection drops D and the leg
components for that version only; the stored Ladder document is not changed, and every other version shows exactly
what it showed before.
"""

from __future__ import annotations

import json

from carbon.scoring import pool_version
from scripts.dev.miner_launchpad import projection

DIGEST = "sha256:" + "a" * 64


def _ladder():
    document = {
        "schema": "carbon.private-exam.ladder-feedback.v4",
        "status": "IMPROVED",
        "total": 0.61,
        "A": 0.61,
        "D": 0.61,
        "recipe_digest": DIGEST,
        "parts": {
            "A": 0.6,
            "D": 0.6,
            "components": {"robust_fidelity_benefit": 0.6},
        },
        "gates": {"finite_outputs": "pass"},
    }
    return {"latest": document, "best": dict(document)}


def test_an_accuracy_alone_version_shows_a_and_no_d():
    shown = projection._grade(_ladder(), submission=DIGEST, accuracy_alone=True)
    for grade in (shown["latest"], shown["best"]):
        assert grade["total"] == 0.61 and grade["A"] == 0.61
        assert "D" not in grade
        assert grade["parts"] == {"A": 0.6, "components": {}}
        assert grade["gates"] == {"finite_outputs": "pass"}


def test_every_other_version_shows_what_it_showed_before():
    before = projection._grade(_ladder(), submission=DIGEST)
    assert before == projection._grade(
        _ladder(), submission=DIGEST, accuracy_alone=False
    )
    assert before["latest"]["D"] == 0.61
    assert before["latest"]["parts"] == {
        "A": 0.6,
        "D": 0.6,
        "components": {"robust_fidelity_benefit": 0.6},
    }


def _selected(tmp_path, challenge, version):
    (tmp_path / "selected-recipe.json").write_text(
        json.dumps({"strategy": {"challenge": {"id": challenge, "version": version}}}),
        encoding="utf-8",
    )
    return tmp_path / "result.json"


def _constants(tmp_path, monkeypatch, rows):
    path = tmp_path / "pool_constants.json"
    path.write_text(json.dumps({"versions": rows}), encoding="utf-8")
    monkeypatch.setattr(pool_version, "CONSTANTS", str(path))


def test_accuracy_alone_reads_the_public_pool_row_of_the_selected_version(
    tmp_path, monkeypatch
):
    rows = {"fam 0.1": {"physics": {"total_rule": "a_only"}}}
    _constants(tmp_path, monkeypatch, rows)
    assert projection._accuracy_alone(_selected(tmp_path, "fam", "0.1")) is True


def test_another_rule_no_row_or_no_file_is_not_accuracy_alone(tmp_path, monkeypatch):
    _constants(
        tmp_path,
        monkeypatch,
        {
            "fam 0.2": {"physics": {"total_rule": "half_a_half_d"}},
            "fam 0.3": {"optimizer": {}},
        },
    )
    assert projection._accuracy_alone(_selected(tmp_path, "fam", "0.2")) is False
    assert projection._accuracy_alone(_selected(tmp_path, "fam", "0.3")) is False
    assert projection._accuracy_alone(_selected(tmp_path, "fam", "9.9")) is False
    assert projection._accuracy_alone(tmp_path / "nothing" / "result.json") is False
