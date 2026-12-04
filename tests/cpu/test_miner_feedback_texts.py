"""Miner feedback: three refusals say what to do next, and the docs say the two
facts miners tripped on (submit is only queued; practice runs on this machine)."""

from __future__ import annotations

from pathlib import Path

from scripts.dev.miner_launchpad import supervisor

MINING = (Path(__file__).resolve().parents[2] / "docs" / "MINING.md").read_text(
    encoding="utf-8"
)


def test_a_graph_not_staged_says_to_stage_it_first():
    text = supervisor.NEXT_ACTIONS["construction_recipe_graph_workspace_missing"]
    assert "stage" in text.lower() and "submit again" in text
    assert "Nothing was submitted" in text
    # The same check refuses a practice whose graph files are not in the local workspace (testnet walk, miner-x
    # 13205 F2): the words say what to do there too, and never that a practice was a submit.
    assert "For practice, put them in your local workspace" in text


def test_the_idempotency_conflict_names_the_field_to_pass():
    text = supervisor.NEXT_ACTIONS["construction_source_idempotency_conflict"]
    assert "expected_manifest_digest" in text and "stage again" in text


def test_a_compare_and_swap_with_no_manifest_held_says_so():
    # Miner feedback: a stage naming expected_manifest_digest read
    # idempotency_conflict when the receiver held no graph at all. The
    # receiver now refuses REFERENCE_NOT_FOUND for that case (Validator:
    # "no manifest held", never another key's manifest or digest).
    text = supervisor.next_action("construction_source_reference_not_found")
    assert text == (
        "The receiver holds no earlier graph for your hotkey: stage it again "
        "without expected_manifest_digest."
    )
    assert "sha256:" not in text
    # A held graph under another digest keeps its own wording.
    held = supervisor.next_action("construction_source_idempotency_conflict")
    assert held != text
    assert "already holds a different graph" in held


def test_the_signer_text_says_to_keep_it_up_until_reconstructed():
    text = supervisor.NEXT_ACTIONS["signer_not_running"]
    assert "Start carbon-miner-signer" in text
    assert "until your result shows reconstructed" in text


def test_the_guide_says_where_practice_runs_and_that_submit_is_queued():
    assert "**Where a practice runs.**" in MINING
    assert "practice_candidate_failed" in MINING
    assert "never on a validator's" in MINING
    assert "RTX 4090-class" in MINING
    assert "shown for each Challenge in its kit document" in MINING
    assert "Keep your signer running until the result shows reconstructed" in MINING
