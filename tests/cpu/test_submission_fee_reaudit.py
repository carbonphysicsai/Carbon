"""The holes the PR 1437 re-audit at 8e780f32 found that the private fee port had too (Lead, 29 Nov 2026): a payment is
settled or freed only on what the attempt ledger shows, `version_close` never runs beside a serving door, and the fee
classifier reads the grader's real marker shapes. Synthetic ids and ledgers only.
"""

from __future__ import annotations

import contextlib
import sqlite3
from contextlib import closing

import pytest
from test_submission_fee_door_fixes import (
    BLOCK,
    CID,
    HOTKEY,
    RECEIVER,
    _ledger,
    _policy,
    _reserve,
    _settlement,
    _task,
)

from carbon.chain import fee_poster
from carbon.chain.fee_burns import exclusive_file_lock
from carbon.challenge_validator import auto_grade
from carbon.challenge_validator import submission_fee as sf
from carbon.challenge_validator import version_close as vc

BURN = {"kind": "burn", "extrinsic_id": f"{BLOCK}-1"}


def _claim(ledger, expected, is_admitted):
    return ledger.claim_for_admission(
        policy=_policy(),
        payment=dict(BURN),
        hotkey=HOTKEY,
        receiver=RECEIVER,
        challenge_id=CID,
        challenge_version="1.9",
        known_finalized_head=BLOCK + 5,
        door_id="door",
        expected_submission_id=expected,
        is_admitted=is_admitted,
    )


def _claims(ledger):
    with closing(sqlite3.connect(ledger.path)) as db:
        return db.execute(
            "SELECT state, expected_submission_id FROM fee_burn_claims"
        ).fetchall()


# -- the lost-202 shortcut ------------------------------------------------------------------------------------------


def test_a_pinned_reservation_that_was_never_admitted_is_not_charged(tmp_path):
    ledger = _ledger(tmp_path)
    _reserve(ledger, dict(BURN), "door", _task(1))
    with _claim(ledger, _task(1), lambda _sid: False):
        pass  # the door turns the miner away: nothing is committed
    assert _settlement(ledger, _task(1)) is None
    assert _claims(ledger) == []


def test_a_pinned_reservation_the_ledger_shows_admitted_is_settled(tmp_path):
    ledger = _ledger(tmp_path)
    _reserve(ledger, dict(BURN), "door", _task(1))
    with _claim(ledger, _task(1), lambda _sid: True) as commit:
        commit(_task(1))
    assert _settlement(ledger, _task(1))[1] == "ADMITTED"


def test_a_pinned_reservation_that_cannot_be_checked_is_refused_untouched(tmp_path):
    ledger = _ledger(tmp_path)
    _reserve(ledger, dict(BURN), "door", _task(1))
    with (
        pytest.raises(sf.FeeRefused) as refused,
        _claim(ledger, _task(1), lambda _sid: None),
    ):
        pass
    assert refused.value.status == 503
    assert _claims(ledger) == [("RESERVED", _task(1))]


# -- an evaluation that raises --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "answers, settled, claims",
    [
        ((False, True), "ADMITTED", "SPENT"),  # this call admitted it: charged
        ((False, False), None, None),  # nothing admitted: freed
        ((False, None), None, "RESERVED"),  # cannot be told: kept, never freed
        ((True, True), None, None),  # admitted before this call: freed
    ],
)
def test_a_raising_evaluation_frees_the_payment_only_when_nothing_was_admitted(
    tmp_path, answers, settled, claims
):
    ledger = _ledger(tmp_path)
    asked = iter(answers)
    with (
        pytest.raises(RuntimeError, match="door fault"),
        _claim(ledger, _task(2), lambda _sid: next(asked)),
    ):
        raise RuntimeError("door fault")
    found = _settlement(ledger, _task(2))
    assert (None if found is None else found[1]) == settled
    assert [row[0] for row in _claims(ledger)] == ([] if claims is None else [claims])


# -- version_close beside a serving door ----------------------------------------------------------------------------


def test_version_close_refuses_while_the_old_door_holds_its_fee_lease(tmp_path):
    ledger = _ledger(tmp_path)
    attempts = tmp_path / "old" / "attempts.sqlite3"
    attempts.parent.mkdir(mode=0o700)
    door = sf.door_id_for(CID, "1.9", attempts)
    hold = (ledger.path, CID, "1.9", attempts)
    with (
        exclusive_file_lock(sf.door_lease_path(ledger.path, door), blocking=False),
        contextlib.ExitStack() as held,
        pytest.raises(vc.VersionCloseRefused, match="door_still_running"),
    ):
        vc._hold_door_leases(held, [hold[0]], *hold[1:])
    # the door stopped: the close takes the same lease and keeps it
    with contextlib.ExitStack() as held:
        vc._hold_door_leases(held, [ledger.path], CID, "1.9", attempts)
        with pytest.raises(BlockingIOError):
            exclusive_file_lock(
                sf.door_lease_path(ledger.path, door), blocking=False
            ).__enter__()


# -- the grader's real marker shapes and the rebuild guard's logs ---------------------------------------------------


@pytest.mark.parametrize("slot", sorted(sf.UNRETURNED_SLOT_SUFFIXES))
def test_a_slot_the_grader_kept_is_held_for_the_operator(slot):
    # AutoGrader leaves next_step off (never null) when the charged slot was not given back
    marker = {"state": "FAILED", "code": f"graded_query_unavailable:{slot}"}
    assert sf._classify_failed_grade_marker(marker) == "PENDING"
    released = {**marker, "next_step": "slot_returned"}
    assert sf._classify_failed_grade_marker(released) == "CREDIT"


def test_a_failure_with_no_next_step_and_a_returned_slot_is_credited():
    marker = {"state": "FAILED", "code": "grade_hung_carbon"}
    assert sf._classify_failed_grade_marker(marker) == "CREDIT"


def test_a_replayed_failure_is_credited():
    # the same code marks a replay of Carbon's own settled FAILED_INFRA operation, and the grader never counts a
    # replay: nothing in the marker proves the end the miner's (review-c 15041; owner RB-OPEN-FAIRNESS-4 L1)
    marker = {
        "state": "FAILED",
        "code": auto_grade.REPLAYED_NOT_RERUN,
        "next_step": "slot_returned",
    }
    assert sf._classify_failed_grade_marker(marker) == "CREDIT"


def test_one_torn_line_never_hides_the_rest_of_a_rebuild_log(tmp_path):
    log = tmp_path / "rebuild-requests.jsonl"
    log.write_text('{"task": "a"}\n{torn\n[1]\n{"task": "b"}\n', encoding="utf-8")
    assert [row["task"] for row in sf._log_records(log)] == ["a", "b"]
    assert sf._log_records(tmp_path / "missing.jsonl") == []


@pytest.mark.parametrize(
    "refusal, retried_out",
    [("attempts_unreadable_or_exhausted", True)]
    + [(code, False) for code in sorted(sf.DELIVERED_RETRY_REFUSALS)],
)
def test_a_retry_refused_because_a_result_may_be_out_stays_held(
    tmp_path, refusal, retried_out
):
    log = tmp_path / "auto-retry.jsonl"
    log.write_text(
        f'{{"kind": "scheduled", "task": "t"}}\n'
        f'{{"kind": "refused", "refusal": "{refusal}", "task": "t"}}\n',
        encoding="utf-8",
    )
    assert sf._retry_was_refused(tmp_path, "t") is retried_out


# -- the miner's way out of an unreadable burn record -----------------------------------------------------------------


@pytest.mark.parametrize("raw", [b"{torn", b"[1, 2]\n"])
def test_clear_force_sets_an_unreadable_burn_record_aside_and_keeps_it(
    tmp_path, capsys, raw
):
    record = tmp_path / "fee-burn-116-x-r-h.json"
    record.write_bytes(raw)
    with pytest.raises(SystemExit, match="cannot be read"):
        fee_poster.main(["--dir", str(tmp_path), "clear"])
    assert record.read_bytes() == raw
    assert fee_poster.main(["--dir", str(tmp_path), "status"]) == 0
    assert "UNREADABLE" in capsys.readouterr().out
    assert fee_poster.main(["--dir", str(tmp_path), "clear", "--force"]) == 0
    capsys.readouterr()
    assert not record.exists()
    [kept] = tmp_path.glob(f"{record.name}{fee_poster.SET_ASIDE}*")
    assert kept.read_bytes() == raw
    assert fee_poster.main(["--dir", str(tmp_path), "status"]) == 0
    assert kept.name in capsys.readouterr().out
