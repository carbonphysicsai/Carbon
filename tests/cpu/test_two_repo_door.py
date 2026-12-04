"""The two-repo door (owner G-LEAD-120, SHARED-CODE-PRIVATE-UNTIL-OPEN; v2 9126 rule (a) with its timing clause; review-b
9097 C1 to C3; door-code 9094, 9638).

A door may run a carbon-internal commit (a superset of public Carbon). Given ``public_floor`` (the public commit it must
contain), it serves only what public code grades alike.

Claims:
1. CONFIG: ``public_floor`` is optional and only a 40-hex commit is accepted; absent, the config is as before.
2. START DECISION (`public_floor_refusal`): None when HEAD is the floor, or the floor is an ancestor of HEAD, the worker
   build inputs are equal (C2), the served Challenge's rows of the host overlay file equal the floor's (v2 9858: the
   file is no grading path, yet those rows pick the grader) and every differing grading path is cleared for the served
   pair by `grading_scope.not_served` (rule (a), C3); otherwise a typed reason, and any doubt refuses.
3. START WIRING: the receiver checks it before serving and fails the start on a reason.
4. REGISTRY ROWS OF ANOTHER CHALLENGE: a family row of a Challenge the door does not serve is ``keyed-other`` for that
   door; a row of the served Challenge or any other field stays GLOBAL. (The version overlay file is not a grading
   path, so it is never scoped.)

Every value is a SYNTHETIC fixture.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from carbon.challenge_validator import direct_receiver as dr
from carbon.challenge_validator import grading_scope as gs
from tests.cpu.test_grading_scope import repo  # noqa: F401  (a fixture)

ROOT = Path(dr.__file__).resolve().parents[2]
FAMILIES = "scripts/validator_host_classes/family_registry.json"
SERVED = "electric-motor-magnetics 1.8"
FLOOR = "f" * 40
HEAD = "e" * 40


# ---------------------------------------------------------------- 1. config


def _config(tmp_path):
    return {
        "schema": dr.SCHEMA,
        "root": str(tmp_path / "receiver"),
        "runner_profile": str(tmp_path / "profile.json"),
        "host": "127.0.0.1",
        "port": 8767,
        "receiver_hotkey": "5" + "3" * 47,
        "lifetime_seconds": 30,
        "measure_query": True,
    }


def test_the_floor_is_optional_and_a_40_hex_commit_is_accepted(tmp_path, monkeypatch):
    for cfg in (_config(tmp_path), {**_config(tmp_path), "public_floor": FLOOR}):
        monkeypatch.setattr(dr, "private_json", lambda _, cfg=cfg: cfg)
        assert dr.load_config(tmp_path / "config.json") == cfg


@pytest.mark.parametrize(
    "value", ["f" * 39, "F" * 40, "g" * 40, None, 1, True, ["f" * 40]]
)
def test_any_other_floor_refuses_the_start(tmp_path, monkeypatch, value):
    cfg = {**_config(tmp_path), "public_floor": value}
    monkeypatch.setattr(dr, "private_json", lambda _: cfg)
    with pytest.raises(ValueError, match="public_floor"):
        dr.load_config(tmp_path / "config.json")


# ---------------------------------------------------------------- 2. the start decision


@pytest.fixture
def git(monkeypatch):
    """Stand-ins for the four git reads the decision makes; each test sets what git answers."""
    state = {
        "head": HEAD,
        "ancestor": True,
        "touched": ("carbon/scoring/zz_new_family_pool.py",),
        "cleared": {"carbon/scoring/zz_new_family_pool.py": gs.PURE_ADDITION},
        "asked": [],
        "overlay_differs": False,
    }
    monkeypatch.setattr(dr, "_head_revision", lambda root=None: state["head"])
    monkeypatch.setattr(
        dr,
        "_overlay_rows_differ",
        lambda floor, head, challenge_id, root=None: state["overlay_differs"],
    )
    monkeypatch.setattr(
        dr, "_is_ancestor", lambda old, new, root=None: state["ancestor"]
    )
    monkeypatch.setattr(
        dr, "_grading_change", lambda old, new, root=None: state["touched"]
    )

    def not_served(old, new, touched, challenge, root=None):
        state["asked"].append((old, new, touched, challenge))
        return state["cleared"]

    monkeypatch.setattr(dr, "_grading_change_not_served", not_served)
    return state


def _decide():
    return dr.public_floor_refusal(FLOOR, "electric-motor-magnetics", "1.8")


def test_a_cleared_superset_serves_and_asks_for_the_served_pair(git):
    assert _decide() is None
    assert git["asked"] == [
        (
            FLOOR,
            HEAD,
            git["touched"],
            {"id": "electric-motor-magnetics", "version": "1.8"},
        )
    ]


def test_the_floor_itself_and_a_superset_with_no_grading_change_serve(git):
    git["head"] = FLOOR
    assert _decide() is None
    git["head"], git["touched"] = HEAD, ()
    assert _decide() is None
    assert git["asked"] == []


@pytest.mark.parametrize(
    "change, reason",
    [
        ({"head": None}, "public_floor_head_unreadable"),
        ({"ancestor": False}, "public_floor_not_an_ancestor"),
        ({"touched": None}, "public_floor_diff_unreadable"),
        (
            {"touched": (dr.BUILD_INPUTS_CHANGED, "carbon/scoring/engine.py")},
            "public_floor_build_inputs_differ",
        ),
        ({"cleared": None}, "public_floor_grading_differs:1"),
        # v2 9858: a served Challenge overlay row (it picks the grader) that differs from the floor
        ({"overlay_differs": True}, "public_floor_overlay_row_differs"),
        ({"overlay_differs": True, "touched": ()}, "public_floor_overlay_row_differs"),
    ],
)
def test_every_other_case_refuses_typed(git, change, reason):
    git.update(change)
    assert _decide() == reason


# ---------------------------------------------------------------- 3. the start wiring


def test_the_receiver_checks_the_floor_before_serving():
    source = (ROOT / "carbon/challenge_validator/direct_receiver.py").read_text(
        encoding="utf-8"
    )
    at = source.index('if cfg.get("public_floor") is not None:')
    block = source[at : at + 700]
    assert "public_floor_refusal(" in block
    assert "raise ValueError(refused)" in block
    # before the door's close state and every later start step
    assert at < source.index("intake.closed_to_new_submissions = (")


# ---------------------------------------------------------------- 4. rows of another Challenge


def _body(path, table, rows=None, **fields):
    doc = json.loads((ROOT / path).read_bytes())
    doc[table].update(rows or {})
    doc.update(fields)
    return (json.dumps(doc, indent=2) + "\n").encode()


def _scope(repo, files, served=(SERVED,)):  # noqa: F811
    clone, base, commit = repo
    new = commit(files)
    return gs.scope(clone, base, new, sorted(files), frozenset(served), dr.grading_path)


def test_the_other_challenge_registries_are_grading_paths_keyed_as_declared():
    assert set(gs.KEYED_BY_CHALLENGE) == {FAMILIES}
    assert not set(gs.KEYED_BY_CHALLENGE) & set(gs.KEYED_JSON)
    for path in gs.KEYED_BY_CHALLENGE:
        assert dr.grading_path(path)


def test_a_family_row_of_another_challenge_is_not_served(repo):  # noqa: F811
    body = _body(FAMILIES, "families", {"zz-other-family": {"synthetic": True}})
    assert _scope(repo, {FAMILIES: body}) == {FAMILIES: gs.KEYED_OTHER}


@pytest.mark.parametrize(
    "path, body, reason",
    [
        # a family row of the served Challenge
        (
            FAMILIES,
            _body(FAMILIES, "families", {"electric-motor-magnetics": {"x": 1}}),
            "global:served_challenge_row_changed",
        ),
        # any other field of the document
        (
            FAMILIES,
            _body(FAMILIES, "families", source="changed"),
            "global:other_field_changed",
        ),
        # a key in the wrong form
        (
            FAMILIES,
            _body(FAMILIES, "families", {"Not A Challenge": {"x": 1}}),
            "global:entry_keyed_otherwise",
        ),
    ],
)
def test_every_other_row_change_is_global(repo, path, body, reason):  # noqa: F811
    assert _scope(repo, {path: body}) == {path: reason}


# ---------------------------------------------------------------- 5. the served Challenge overlay rows (v2 9858)

OVERLAY = dr.VERSION_OVERLAY_FILE


def _overlay(rows=None):
    doc = json.loads((ROOT / OVERLAY).read_bytes())
    doc["versions"].update(rows or {})
    return (json.dumps(doc, indent=2) + "\n").encode()


def _differs(repo, rows):  # noqa: F811
    clone, base, commit = repo
    new = commit({OVERLAY: _overlay(rows)})
    return dr._overlay_rows_differ(base, new, "electric-motor-magnetics", root=clone)


def test_a_served_challenge_overlay_row_that_differs_refuses(repo):  # noqa: F811
    # a row added for ANOTHER version of the served Challenge picks a dispatch of its family
    assert _differs(repo, {"electric-motor-magnetics 9.9": {"x": 1}}) is True


def test_another_challenge_overlay_row_or_no_change_is_no_difference(
    repo,  # noqa: F811
):
    assert _differs(repo, {"zz-other-family 1.0": {"x": 1}}) is False
    assert _differs(repo, {}) is False


def test_an_unknown_revision_is_doubt_and_refuses(repo):  # noqa: F811
    clone, base, _commit = repo
    assert dr._overlay_rows_differ(
        base, "0" * 40, "electric-motor-magnetics", root=clone
    )
