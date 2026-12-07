"""The registered first-crown baseline floor (model-eval on RB sheet R9, 1 Dec 2026; `crown_official.BASELINE_FLOOR`).

Claims:
1. sourced to the headroom anchor: every committed crown row carrying ``baseline_floor`` is a headroom exam (its pool
   row says ``scoring: headroom``) and its floor is exactly what `pool_physics_score.skill` gives the best classical
   panel (E = A_c), 0.0, in its own skill form;
2. a row may carry it as a finite number in [0, 1] on a version ranked by its total; anything else refuses;
3. installed, it fills the comparator's baseline where none is registered; a pack or comparator floor wins over it, and
   it wins over the synthetic testnet stand-in floor;
4. the decision: a first contender whose total equals the floor plus the margin is NO_WINNER (within the floor), one
   above it takes the first crown.

Synthetic fixtures except the committed rows read in claim 1.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from carbon.challenge_validator import bank_promotion as bp
from carbon.challenge_validator import crown_official
from carbon.challenge_validator.interface import digest
from carbon.scoring import pool_physics_score, pool_version

FLOOR = crown_official.BASELINE_FLOOR
KEY = "f08-ribbed-bracket 2.0"
MARGIN = 0.0086
PACK = digest("score pack")


def _registry(tmp_path, entry, key=KEY):
    path = tmp_path / "crown_official_score.json"
    path.write_text(
        json.dumps({"schema": crown_official.SCHEMA, "versions": {key: entry}}),
        encoding="utf-8",
    )
    return path


@pytest.fixture
def restore(monkeypatch):
    monkeypatch.setattr(crown_official, "ACTIVE", crown_official.ACTIVE)


def test_every_committed_floor_is_the_headroom_anchor_of_its_exam():
    crowns = json.loads(crown_official.REGISTRY.read_bytes())["versions"]
    pools = json.loads(pool_version.CONSTANTS.read_bytes())["versions"]
    carrying = {name for name, row in crowns.items() if FLOOR in row}
    assert carrying == {
        "f08-ribbed-bracket 2.0",
        "electric-motor-magnetics 1.9",
        "ai-chip-cooling 1.0",
        "ai-chip-cooling 1.1",
        "f08-ribbed-bracket 2.1",
        "electric-motor-magnetics 1.10",
    }
    for name in carrying:
        physics = pools[name]["physics"]
        assert physics["scoring"] == "headroom", name
        rule = SimpleNamespace(skill_form=physics["skill_form"])
        for anchor in (physics["h_min"], 10.0, 1000.0):
            # the best classical panel's error IS the anchor: its skill, so the starting king's total, is 0
            assert pool_physics_score.skill(rule, anchor, anchor) == 0.0
        # owner OWNER-MODELS-AS-REGISTERED-FLOOR: each of the 3 floors is its owner model's official total on the real
        # pack (model-eval rulings; copied from the custody total files by script), a value in 0 to 1
        assert 0.0 <= crowns[name][FLOOR] <= 1.0, name
        assert "score" not in crowns[name], name


def test_the_row_key_is_read_and_a_bad_value_refuses(tmp_path):
    good = crown_official.registered(
        "f08-ribbed-bracket",
        "2.0",
        path=_registry(tmp_path, {"margin": MARGIN, FLOOR: 0.0}),
    )
    assert good[FLOOR] == 0.0 and good["margin"] == MARGIN
    for bad in (True, 1.5, -0.1, "0.0", None, [0.0], float("nan")):
        path = _registry(tmp_path, {"margin": MARGIN, FLOOR: bad})
        with pytest.raises(crown_official.CrownOfficialInvalid):
            crown_official.registered("f08-ribbed-bracket", "2.0", path=path)
    # the floor is a total: never on a row ranked by accuracy
    path = _registry(tmp_path, {"margin": MARGIN, "score": "A", FLOOR: 0.0})
    with pytest.raises(crown_official.CrownOfficialInvalid):
        crown_official.registered("f08-ribbed-bracket", "2.0", path=path)


def _install(tmp_path, entry, testnet_synthetic=False):
    lines = []
    crown_official.install(
        "f08-ribbed-bracket",
        "2.0",
        path=_registry(tmp_path, entry),
        log=lines.append,
        testnet_synthetic=testnet_synthetic,
    )
    return lines


def test_it_fills_only_a_missing_baseline_and_wins_over_the_stand_in(tmp_path, restore):
    lines = _install(tmp_path, {"margin": MARGIN, FLOOR: 0.0})
    assert f"{FLOOR}=0.0" in lines[-1]
    ranked = crown_official.comparator({"baseline_total": None})
    assert ranked["baseline_total"] == 0.0
    assert ranked["rebuild_noise"]["value"] == pytest.approx(MARGIN)
    # a pack or comparator floor still wins
    assert crown_official.comparator({"baseline_total": 0.4})["baseline_total"] == 0.4
    # over the synthetic stand-in floor, the registered one wins
    both = {"margin": MARGIN, FLOOR: 0.0, crown_official.STANDIN_FLOOR: 0.3}
    _install(tmp_path, both, testnet_synthetic=True)
    assert crown_official.comparator({"baseline_total": None})["baseline_total"] == 0.0


def _body(total):
    return {
        "submission_id": "c",
        "evidence": {
            "schema": bp.PAIRED_BINDING,
            "challenge": "f08-ribbed-bracket",
            "score_compatibility": {"score_pack_digest": PACK},
            "entry_id": digest(["entry", "c"]),
            "model_p": {"score_status": bp.SCORED, "total_score": total},
        },
    }


def _first(total):
    pair = {
        "scope": "PRIVATE_OPERATOR_DEVELOPMENT",
        "evaluation_key": digest("evaluation context"),
        "expected_incumbent": None,
        "candidate": _body(total),
        "incumbent": None,
    }
    registered = {
        "schema": bp.COMPARATOR_SCHEMA,
        "scope": "DEVELOPMENT",
        "challenge": "f08-ribbed-bracket",
        "score_pack_digest": PACK,
        "rebuild_noise": None,
        "ties": "incumbent_keeps",
        "minimum_source_entry_ids": [digest("baseline run")],
        "baseline_total": None,
    }
    outcome = bp.compare_private_pair(pair, crown_official.comparator(registered))
    return outcome["outcome"], outcome["reason"]


def test_a_first_crown_needs_more_than_the_floor_plus_the_margin(tmp_path, restore):
    _install(tmp_path, {"margin": MARGIN, FLOOR: 0.0})
    assert _first(MARGIN) == (bp.NO_WINNER, "within_baseline_floor")
    assert _first(0.0) == (bp.NO_WINNER, "within_baseline_floor")
    outcome, _reason = _first(MARGIN + 1e-6)
    assert outcome == bp.FIRST_INCUMBENT


# ---------------------------------------------------------------- PRECEDENCE (model-eval 17414)


def _standin_registry(tmp_path, entry):
    from carbon.challenge_kit import standin_rows

    marked = {**entry, standin_rows.STANDIN_MARK: standin_rows.STANDIN_LABEL}
    return _registry(tmp_path, marked, key="ai-chip-cooling 1.0")


def test_on_a_stand_in_row_the_s2_floor_wins_over_the_baseline_floor(
    tmp_path, restore, monkeypatch
):
    from carbon.challenge_kit import standin_rows

    monkeypatch.setenv(standin_rows.NETWORK_ENVIRONMENT, "testnet")
    s2 = 0.3
    entry = {"margin": MARGIN, FLOOR: 0.0, crown_official.STANDIN_FLOOR: s2}
    crown_official.install(
        "ai-chip-cooling",
        "1.0",
        path=_standin_registry(tmp_path, entry),
        log=lambda line: None,
        testnet_synthetic=False,
    )
    # kept although the version is no synthetic_test entry: its row is a STAND-IN TESTNET row
    assert crown_official.ACTIVE[crown_official.STANDIN_ROW] is True
    assert crown_official.comparator({"baseline_total": None})["baseline_total"] == s2
    # a pack or comparator floor still wins over both
    assert crown_official.comparator({"baseline_total": 0.4})["baseline_total"] == 0.4


def test_on_a_real_row_the_baseline_floor_wins_and_the_stand_in_floor_is_dropped(
    tmp_path, restore
):
    entry = {"margin": MARGIN, FLOOR: 0.0, crown_official.STANDIN_FLOOR: 0.3}
    _install(tmp_path, entry)
    assert crown_official.STANDIN_ROW not in crown_official.ACTIVE
    assert crown_official.STANDIN_FLOOR not in crown_official.ACTIVE
    assert crown_official.comparator({"baseline_total": None})["baseline_total"] == 0.0
    # a total at or below 0.0 + the margin never crowns on a real row
    assert _first(MARGIN / 2) == (bp.NO_WINNER, "within_baseline_floor")
