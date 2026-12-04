"""scripts/dev/family_page.py renders a data family's page from its own files only (case-procs G2 queue, miner-ux).

On a synthetic family written here and on the zz published fixture: every name and unit on the page comes from the facts
file, every range from the published file, every rule from the how-tested lines; a missing field, another kind or an
input with no published range refuses by name.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from scripts.dev import family_page

ROOT = Path(__file__).resolve().parents[2]
ZZ_PUBLISHED = ROOT / "tests" / "fixtures" / "exam_registry" / "zz_published_exam.json"
FACTS = {
    "challenge": "zz-family",
    "version": "0.1",
    "inputs": {"names": ["p", "q", "r"], "units": ["unit-p", "unit-q", "unit-r"]},
    "outputs": {"names": ["u", "v"], "units": ["unit-u", "unit-v"]},
    "train_format": "SYNTHETIC-TRAIN-FORMAT",
    "physics_contract": {"definition": {"system": "SYNTHETIC-SYSTEM"}},
}
# r is a fixed input: its published place is the fixed context (miner-ux F1)
PUBLISHED = {
    "kind": "accuracy_parts",
    "version": "zz-family 0.1",
    "sections": {
        "limits": {
            "inputs": {"p": [0.5, 2.5], "q": [10, 40]},
            "fixed_context": {"r": 1.0},
        }
    },
}
LINES = [
    {"id": "score", "title": "The grade", "text": "LINE-ONE from the registered rows."},
    {"id": "speed", "title": "Speed", "text": "LINE-TWO from the speed gate."},
]


def _family():
    return copy.deepcopy(FACTS), copy.deepcopy(PUBLISHED)


def test_the_page_carries_every_name_unit_and_range_from_the_familys_files():
    facts, published = _family()
    page = family_page.render(facts, published, LINES)
    assert page.startswith("# zz-family 0.1: how you're tested")
    assert "- system: SYNTHETIC-SYSTEM" in page
    assert "| `p` | unit-p | 0.5 to 2.5 |" in page
    assert "| `q` | unit-q | 10 to 40 |" in page
    assert "| `r` | unit-r | fixed at 1.0 |" in page
    assert "| `u` | unit-u |" in page and "| `v` | unit-v |" in page
    assert "SYNTHETIC-TRAIN-FORMAT" in page
    assert "## The grade" in page and "LINE-ONE" in page and "LINE-TWO" in page
    assert "0.5 x A + 0.5 x D" not in page and "Motor" not in page


def test_an_input_without_a_published_range_refuses_by_name():
    facts, published = _family()
    del published["sections"]["limits"]["fixed_context"]
    with pytest.raises(family_page.FamilyPageRefused, match="input_without_range: r"):
        family_page.render(facts, published, LINES)


def test_the_zz_fixture_is_another_kind_and_refuses():
    facts, _ = _family()
    zz = json.loads(ZZ_PUBLISHED.read_text(encoding="utf-8"))
    facts = dict(facts, challenge="zz-synthetic", version="0.1")
    with pytest.raises(family_page.FamilyPageRefused, match="published_kind"):
        family_page.render(facts, zz, LINES)


@pytest.mark.parametrize(
    "change, reason",
    [
        (lambda f, p: f.pop("train_format"), "facts_train_format"),
        (lambda f, p: f["outputs"]["units"].pop(), "facts_outputs"),
        (lambda f, p: f.update(physics_contract={}), "facts_physics_contract"),
        (lambda f, p: p.update(version="zz-family 9.9"), "published_version"),
        (lambda f, p: p["sections"].pop("limits"), "published_limits"),
    ],
)
def test_a_missing_or_wrong_field_refuses_by_name(change, reason):
    facts, published = _family()
    change(facts, published)
    with pytest.raises(family_page.FamilyPageRefused, match=reason):
        family_page.render(facts, published, LINES)


def test_no_lines_refuses():
    facts, published = _family()
    with pytest.raises(family_page.FamilyPageRefused, match="how_lines"):
        family_page.render(facts, published, [])


def test_the_command_prints_the_page_or_the_refusal(tmp_path, capsys):
    facts, published = _family()
    paths = []
    for name, document in (("f", facts), ("p", published), ("l", LINES)):
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        paths.append(str(path))
    argv = ["--facts", paths[0], "--published", paths[1], "--lines", paths[2]]
    assert family_page.main(argv) == 0
    assert capsys.readouterr().out.startswith("# zz-family 0.1: how you're tested")
    (tmp_path / "l.json").write_text("[]", encoding="utf-8")
    assert family_page.main(argv) == 1
    assert capsys.readouterr().err == "family_page_refused: how_lines\n"
