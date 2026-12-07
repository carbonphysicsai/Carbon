"""The miner's own below-zero feedback (owner BELOW-ZERO-FEEDBACK-RAW-PRIVATE, 5 Dec 2026; RB 2.1, AI Chip Cooling 1.1,
Motor 1.10).

Claims:
1. `pool_physics_score.own_raw` takes the graded total before its floor and each part's mean of its admitted cells'
   skill from the custody accuracy record; a record with no admitted cell, or a total that is not a number, gives None;
2. a SCORED v5 document with that block becomes v6: ``total`` stays the official floored one, ``raw`` holds the raw
   total rounded DOWN to 0.0001, negatives kept; the parts only once the version's custody feedback-leak attack passed,
   rounded DOWN to the part step 0.05 (owner RAW-TOTAL-NOW-PARTS-AFTER-LEAK-TEST);
3. a gate-failed or unscored document never carries ``raw``, and a malformed block leaves the document v5;
4. the Ladder store keeps the v6 document whole for the miner, and every PUBLIC read (board rows) drops ``raw``.

Synthetic fixtures only.
"""

from __future__ import annotations

import json

import pytest
import test_gate_disclosure as disclosure

from carbon.challenge_validator import ladder_store
from carbon.scoring import grade_feedback as gf
from carbon.scoring import pool_physics_score as pps

RAW = {
    "total": -0.061234,
    "parts": {"hard": -0.21, "limit": 0.0915, "transfer": 0.0141},
}


def _scored(score=0.0):
    graded = disclosure._graded(
        status="SCORED_DEVELOPMENT_CANDIDATE",
        gates={name: "PASS" for name in disclosure.GATES},
    )
    return {**graded, "score": score}


def _document(graded, raw=RAW, parts=False):
    return gf.ladder_feedback(
        graded,
        best=None,
        exam_version="ai-chip-cooling 1.1",
        gate_registry=disclosure.GATES,
        rebuild_noise=None,
        recipe_digest=disclosure.DIGEST,
        epoch=26431,
        published_rules=disclosure.RULES,
        raw=raw,
        raw_parts=parts,
    )


def test_own_raw_is_the_unfloored_total_and_each_parts_admitted_cells():
    record = {
        "rows": [
            {"family": "hard", "admitted": True, "skill": -0.5},
            {"family": "hard", "admitted": True, "skill": -0.1},
            {"family": "limit", "admitted": True, "skill": 0.2},
            # report-only: never a part value
            {"family": "limit", "admitted": False, "skill": None},
            # an admitted cell with no case
            {"family": "transfer", "admitted": True, "skill": None},
        ]
    }
    own = pps.own_raw(record, -0.1)
    assert own == {"total": -0.1, "parts": {"hard": pytest.approx(-0.3), "limit": 0.2}}
    assert pps.own_raw({"rows": []}, -0.1) is None
    assert pps.own_raw(record, float("nan")) is None


def test_a_scored_document_shows_the_floored_total_and_the_raw_total_only():
    # RAW-TOTAL-NOW-PARTS-AFTER-LEAK-TEST: no leak-attack entry, no parts
    document = _document(_scored(0.0))
    assert document["schema"] == gf.SCHEMA_V6
    assert document["total"] == 0.0  # the official total, floored at 0
    # rounded DOWN to 0.0001: never better than earned
    assert document["raw"] == {"total": -0.0613}
    assert gf.shape(document) == gf.SCHEMA_V6


def test_with_a_passed_leak_attack_the_parts_show_on_the_part_step():
    document = _document(_scored(0.0), parts=True)
    assert gf.grid_of_parts(gf.SHOWN_STEP) == 0.05
    # each part rounded DOWN to 0.05, negatives kept; the total stays at 0.0001
    assert document["raw"] == {
        "total": -0.0613,
        "parts": {"hard": -0.25, "limit": 0.05, "transfer": 0.0},
    }
    assert gf.shape(document) == gf.SCHEMA_V6
    # a document carrying 4 dp parts is not one the builder emits
    fine = {**document, "raw": {"total": -0.0613, "parts": {"hard": -0.21}}}
    assert gf.shape(fine) is None
    # nothing else of the grade appears (the v5 closed list still holds)
    text = json.dumps(document)
    for planted in disclosure.SENTINELS.values():
        assert str(planted) not in text


def test_no_raw_on_a_gate_failure_an_unscored_grade_or_a_malformed_block():
    # a failed gate shows gates only
    assert "raw" not in _document(disclosure._graded())
    unscored = {**_scored(), "status": "FAILED_INFRA"}
    assert "raw" not in _document(unscored)
    for bad, parts in (
        (None, False),
        ({"total": -0.1}, False),
        ({"total": "x", "parts": {}}, False),
        ({"total": -0.1, "parts": {}}, True),
    ):
        document = _document(_scored(0.2), raw=bad, parts=parts)
        assert document["schema"] == gf.SCHEMA_V5 and "raw" not in document


def test_the_store_keeps_raw_for_the_miner_and_public_rows_drop_it():
    document = _document(_scored(0.0))
    assert ladder_store.checked(document, latest=True) == document
    public = ladder_store._public(ladder_store.checked(document, latest=True))
    assert "raw" not in public and public["schema"] == gf.SCHEMA_V5
    assert gf.shape(public) == gf.SCHEMA_V5


def test_raw_reaches_the_miners_own_reply_and_never_the_public_or_launch_board(
    tmp_path,
):
    import test_launch_board as boards

    from carbon.challenge_validator.ladder_store import LadderStore, board_rows
    from carbon.challenge_validator.ledger import AttemptLedger

    root = tmp_path / "receiver"
    root.mkdir(mode=0o700)
    path = root / "attempts.sqlite3"
    store = LadderStore(AttemptLedger(path))
    graded = {**boards._scored(0.0), "gates": {g: "PASS" for g in boards.GATES}}
    store.record(
        boards.KING,
        boards.CHALLENGE,
        boards.EXAM,
        graded,
        exam_version="motor-exam-1",
        gates=boards.GATES,
        rebuild_noise=None,
        recipe_digest=disclosure.DIGEST,
        epoch=26431,
        published_rules={},
        raw=RAW,
    )
    own = store.served(boards.KING, boards.CHALLENGE, boards.EXAM)
    assert own["latest"]["raw"]["total"] == -0.0613  # the miner's own reply carries it
    rows = board_rows(path, boards.CHALLENGE, boards.EXAM)
    shown = [doc for _hotkey, best, latest in rows for doc in (best, latest) if doc]
    assert shown and all("raw" not in doc for doc in shown)
    board, _trust = boards._board(rows)
    text = json.dumps(board)
    assert "-0.0613" not in text and '"raw"' not in text
    for value in RAW["parts"].values():
        assert str(value) not in text


def test_the_committed_leak_registry_serves_no_parts_yet():
    # no custody leak-attack entry is registered, so a relaunch door shows the raw total alone
    from carbon.challenge_validator import part_feedback

    assert json.loads(part_feedback.REGISTRY.read_bytes())["challenges"] == {}
    relaunch = ("f08-ribbed-bracket", "ai-chip-cooling", "electric-motor-magnetics")
    for challenge in relaunch:
        assert not part_feedback.served(challenge, "any-exam-version")
