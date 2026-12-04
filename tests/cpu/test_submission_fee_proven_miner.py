"""A paid fee is kept only for an end PROVEN the miner's (owner RB-OPEN-FAIRNESS-4, 29 Nov 2026: L1, L2, L5).

A round or daily limit refusal after the build and the day's first proven non-finite answer release the payment
unspent (terms v1 s.9; Lead, 29 Nov 2026). Any other failed build or grade not proven the miner's mints the retry
credit. Synthetic ids and ledgers only.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest
from test_submission_fee_door_fixes import (
    BLOCK,
    CID,
    HOTKEY,
    RECEIVER,
    _admit,
    _ledger,
    _policy,
    _revocations,
    _settlement,
    _task,
)

from carbon.challenge_validator import auto_grade, auto_retry, lean_recipe
from carbon.challenge_validator import submission_fee as sf


def _grade(code, next_step="slot_returned"):
    return {"state": "FAILED", "code": code, "next_step": next_step}


def test_the_nonfinite_names_are_the_graders():
    assert sf.NONFINITE_GRADE_CODE == auto_retry.NONFINITE_OUTPUT
    assert (
        auto_retry.OWN_NEXT_STEPS[auto_retry.NONFINITE_OUTPUT] in auto_retry.NEXT_STEPS
    )


@pytest.mark.parametrize(
    "code",
    [
        "WorkerFailure",
        "output_contract_differs",
        "speed_outputs_disagree",
        "WORKER_WALL_LIMIT_REACHED",
        "WORKER_MEMORY_LIMIT_REACHED",
        "a_code_nobody_listed",
        # D19 X1 and X2: the relation pass wall stop and the all-collapse refusal are Carbon's
        "relation_gate_wall_stop",
        "relation_gate_refused_rows_collapse_in_dtype",
        "",
    ],
)
def test_an_unproven_grade_failure_is_credited(code):
    assert sf._classify_failed_grade_marker(_grade(code)) == "CREDIT"


@pytest.mark.parametrize("next_step", ["nonfinite_first_returned", "slot_returned"])
def test_a_nonfinite_answer_is_left_to_the_fees_own_daily_count(next_step):
    marker = _grade("nonfinite_output", next_step)
    assert sf._classify_failed_grade_marker(marker) == "RELEASE_NONFINITE"


@pytest.mark.parametrize("next_step", ["retry_scheduled", None])
def test_an_open_retry_or_operator_step_decides_nothing(next_step):
    marker = _grade("a_code_nobody_listed", next_step)
    assert sf._classify_failed_grade_marker(marker) == "PENDING"


def test_a_miner_program_failure_with_no_evidence_to_read_is_credited(tmp_path):
    marker = _grade("MinerProgramFailure")
    assert sf._classify_failed_grade_marker(marker) == "CREDIT"
    missing = tmp_path / "missing.txt"
    assert sf._classify_failed_grade_marker(marker, failure_path=missing) == "CREDIT"


def _refused(code):
    return {"state": "RECONSTRUCTION_FAILED", "failure": {"code": code}}


def test_a_refused_build_is_the_miners_only_with_proof():
    adapter = SimpleNamespace()
    proven = sf._miner_build_proven
    assert proven(adapter, _task(1), _refused("graph_route_nonfinite_state")) is True
    for code in ("graph_route_surface_unserved", "a_code_nobody_listed", "", None):
        assert proven(adapter, _task(1), _refused(code)) is False
    assert proven(adapter, _task(1), {"state": "RECONSTRUCTION_FAILED"}) is False
    # the candidate's own program needs `recipe_spot_code`'s proof, which a door without its task store cannot give
    own = _refused(lean_recipe.RECIPE_FAILED_REFUSAL)
    assert proven(adapter, _task(1), own) is False


def _program_adapter(read):
    from carbon.research import ChallengeKey

    task = SimpleNamespace(task=object())
    provider = SimpleNamespace(get_research_result=lambda _request: read(task))
    return SimpleNamespace(
        owner=lambda _sid: HOTKEY,
        _provider=lambda _owner: provider,
        discovery=SimpleNamespace(
            info=SimpleNamespace(challenge_key=ChallengeKey(CID, "1.9"))
        ),
    )


@pytest.mark.parametrize(
    "spot, expected", [(lean_recipe.RECIPE_SPOT_CODE, True), (None, False)]
)
def test_the_candidates_own_program_is_read_by_recipe_spot_code(
    monkeypatch, spot, expected
):
    monkeypatch.setattr(lean_recipe, "recipe_spot_code", lambda *_a: spot)
    own = _refused(lean_recipe.RECIPE_FAILED_REFUSAL)
    adapter = _program_adapter(lambda task: task)
    assert sf._miner_build_proven(adapter, _task(1), own) is expected


def test_a_task_that_cannot_be_read_decides_nothing_yet():
    def unreadable(_task_view):
        raise OSError("task store unreadable")

    own = _refused(lean_recipe.RECIPE_FAILED_REFUSAL)
    assert sf._miner_build_proven(_program_adapter(unreadable), _task(1), own) is None


def _door(tmp_path, ledger, outcome):
    return SimpleNamespace(
        fee_ledger=ledger,
        challenge=SimpleNamespace(challenge_id=CID, version="1.9"),
        version_closed={},
        grade_marker=lambda _sid: None,
        adapter=SimpleNamespace(
            contract_digest="sha256:" + "c" * 64,
            ledger=SimpleNamespace(
                path=tmp_path / "door" / "attempts.sqlite3",
                requeued_as=lambda *_a: None,
                miner_withdrawal=lambda *_a: None,
            ),
            outcome=lambda _sid: dict(outcome),
        ),
    )


def test_a_proven_refused_build_consumes_the_fee(tmp_path):
    ledger = _ledger(tmp_path)
    _admit(ledger, 1, _task(1))
    door = _door(tmp_path, ledger, _refused("graph_route_nonfinite_state"))
    assert sf.reconcile_hotkey_credits(door, HOTKEY) == []
    assert _settlement(ledger, _task(1))[1:3] == ("CONSUMED_TERMINAL", None)


def test_an_unproven_refused_build_is_credited_until_a_rerun_moves_it(tmp_path):
    ledger = _ledger(tmp_path)
    _admit(ledger, 1, _task(1))
    outcome = _refused("a_code_nobody_listed")
    door = _door(tmp_path, ledger, outcome)
    [credit] = sf.reconcile_hotkey_credits(door, HOTKEY)
    assert _settlement(ledger, _task(1))[1:3] == ("CREDITED_INFRA", credit)
    # still refused: the credit stands
    assert sf.reconcile_hotkey_credits(door, HOTKEY) == []
    assert ledger.credit_state_for_submission(_task(1)) == "AVAILABLE"
    # a free re-run built it: the unredeemed credit is withdrawn
    outcome.clear()
    outcome["state"] = "RECONSTRUCTED"
    assert sf.reconcile_hotkey_credits(door, HOTKEY) == []
    assert _revocations(ledger) == [
        (credit, sf.BUILD_REFUSED_UNPROVEN, "remedy_after_credit")
    ]


@pytest.mark.parametrize(
    "log, credited",
    [
        ([], False),
        (["scheduled"], False),
        (["scheduled", "applied"], False),
        (["scheduled", "refused"], True),
        (["scheduled", "refused", "scheduled"], False),
    ],
)
def test_a_refused_retry_never_leaves_the_fee_waiting(tmp_path, log, credited):
    """FL12: the write-once marker still says a retry is scheduled; the retry log says whether one is coming."""
    ledger = _ledger(tmp_path)
    _admit(ledger, 1, _task(1))
    requeued = tmp_path / "door" / "auto-grade" / "requeued"
    requeued.mkdir(parents=True, mode=0o700)
    (requeued / auto_retry.LOG_NAME).write_text(
        "".join(f'{{"kind": "{kind}", "task": "{_task(1)}"}}\n' for kind in log),
        encoding="utf-8",
    )
    door = _door(tmp_path, ledger, {"state": "RECONSTRUCTED"})
    door.grade_marker = lambda _sid: _grade("grade_hung_carbon", "retry_scheduled")
    assert len(sf.reconcile_hotkey_credits(door, HOTKEY)) == (1 if credited else 0)


def test_a_spent_retry_cap_is_credited_and_a_later_rerun_withdraws_it(tmp_path):
    """FL12 beside C7: the owed list holds nothing back; before an operator re-run, the unspent credit is withdrawn."""
    ledger = _ledger(tmp_path)
    _admit(ledger, 1, _task(1))
    requeued = tmp_path / "door" / "auto-grade" / "requeued"
    requeued.mkdir(parents=True, mode=0o700)
    (requeued / lean_recipe.BUILD_ALERTS).write_text(
        f'{{"event": "auto_retry_cap_spent", "reason": "owed_list", "task": "{_task(1)}"}}\n',
        encoding="utf-8",
    )
    door = _door(tmp_path, ledger, {"state": "RECONSTRUCTED"})
    door.grade_marker = lambda _sid: _grade("single_call_key_unavailable")
    [credit] = sf.reconcile_hotkey_credits(door, HOTKEY)
    assert _settlement(ledger, _task(1))[1:3] == ("CREDITED_INFRA", credit)
    assert sf.fee_remedy_check(ledger.path, _task(1)) is None
    assert ledger.available_credit(HOTKEY, CID) is None
    assert _revocations(ledger) == [(credit, "grade_failed_infra", sf.OPERATOR_REMEDY)]


# -- a post-build limit and the day's first non-finite answer release the payment unspent (terms v1 s.9) --------------

LIMIT = "exam_daily_allowance_reached"


def test_the_limit_codes_are_the_graders_and_release():
    assert sf.LIMIT_GRADE_CODES == auto_grade._CAP_LIMITS
    for code in sorted(sf.LIMIT_GRADE_CODES):
        assert sf._classify_failed_grade_marker(_grade(code)) == "RELEASE"
        kept = {"state": "FAILED", "code": f"{code}:counted"}
        assert sf._classify_failed_grade_marker(kept) == "PENDING"


def _unspent(ledger):
    return ledger.unspent_burns_for_hotkey(
        netuid=_policy().netuid,
        challenge_id=CID,
        receiver=RECEIVER,
        hotkey=HOTKEY,
        min_block=0,
    )


def _graded_door(tmp_path, ledger, markers):
    door = _door(tmp_path, ledger, {"state": "RECONSTRUCTED"})
    door.grade_marker = markers.get
    return door


@pytest.mark.parametrize(
    "marker",
    [
        _grade(LIMIT),
        _grade("nonfinite_output", "nonfinite_first_returned"),
        {"state": "CANDIDATE_FAILED", "code": "nonfinite_output"},
        {"state": "GRADED", "code": LIMIT},
        {"state": "GRADED", "code": "epoch_limit_reached"},
    ],
)
def test_a_released_burn_is_unspent_again_and_nothing_is_minted(tmp_path, marker):
    ledger = _ledger(tmp_path)
    _admit(ledger, 1, _task(1))
    burn = f"{BLOCK}-1"
    assert burn not in _unspent(ledger)
    door = _graded_door(tmp_path, ledger, {_task(1): marker})
    assert sf.reconcile_hotkey_credits(door, HOTKEY) == []
    assert sf.reconcile_hotkey_credits(door, HOTKEY) == []
    assert burn in _unspent(ledger)
    assert ledger.available_credit(HOTKEY, CID) is None
    assert ledger.submission_fee_view(_task(1), HOTKEY)["status"] == "UNCHARGED"
    # no operator credit on top of the released payment
    assert ledger.credit_submission_by_id(_task(1), reason="operator") is None
    assert ledger.credit_version_closed([_task(1)]) == []
    # the burn pays another task; then a free re-run of the first one is refused
    _admit(ledger, 1, _task(2))
    assert _settlement(ledger, _task(2))[1] == "ADMITTED"
    assert sf.fee_remedy_check(ledger.path, _task(1)) == "fee_credit_redeemed"


def test_a_free_rerun_takes_back_a_released_burn_that_is_still_unused(tmp_path):
    ledger = _ledger(tmp_path)
    _admit(ledger, 1, _task(1))
    markers = {_task(1): {"state": "GRADED", "code": LIMIT}}
    door = _graded_door(tmp_path, ledger, markers)
    sf.reconcile_hotkey_credits(door, HOTKEY)
    assert sf.fee_remedy_check(ledger.path, _task(1)) is None
    assert f"{BLOCK}-1" not in _unspent(ledger)
    assert _settlement(ledger, _task(1))[1:3] == ("ADMITTED", None)
    # before the hand-back moves the marker, the limit refusal is not released again
    assert sf.reconcile_hotkey_credits(door, HOTKEY) == []
    assert f"{BLOCK}-1" not in _unspent(ledger)
    # the re-run delivers: the payment is used
    markers[_task(1)] = {"state": "GRADED", "code": None}
    assert sf.reconcile_hotkey_credits(door, HOTKEY) == []
    assert _settlement(ledger, _task(1))[1] == "CONSUMED_TERMINAL"
    assert f"{BLOCK}-1" not in _unspent(ledger)


def test_a_released_credit_is_the_same_credit_again(tmp_path):
    ledger = _ledger(tmp_path)
    _admit(ledger, 1, _task(1))
    markers = {_task(1): _grade("grade_hung_carbon")}
    door = _graded_door(tmp_path, ledger, markers)
    [credit] = sf.reconcile_hotkey_credits(door, HOTKEY)
    receiver_door = sf.door_id_for(CID, "1.9", tmp_path / "door" / "attempts.sqlite3")
    with ledger.claim_for_admission(
        policy=_policy(),
        payment={"kind": "credit", "credit_id": credit},
        hotkey=HOTKEY,
        receiver=RECEIVER,
        challenge_id=CID,
        challenge_version="1.9",
        known_finalized_head=BLOCK + 5,
        door_id=receiver_door,
        expected_submission_id=_task(2),
    ) as commit:
        commit(_task(2))
    markers[_task(2)] = _grade(LIMIT)
    assert sf.reconcile_hotkey_credits(door, HOTKEY) == []
    assert ledger.available_credit(HOTKEY, CID) == credit
    assert ledger.public_stats()["credits_issued"] == 1
    assert ledger.submission_fee_view(_task(2), HOTKEY)["status"] == "UNCHARGED"
    # a free re-run of the second task takes that credit back
    assert sf.fee_remedy_check(ledger.path, _task(2)) is None
    assert ledger.available_credit(HOTKEY, CID) is None


def test_a_remedy_that_starts_before_any_credit_holds_the_decision(tmp_path):
    """A rebuild or an operator tool may start before the reconcile minted: nothing is minted while it starts."""
    ledger = _ledger(tmp_path)
    _admit(ledger, 1, _task(1))
    assert sf.fee_remedy_check(ledger.path, _task(1)) is None
    markers = {}
    door = _graded_door(tmp_path, ledger, markers)
    door.adapter.outcome = lambda _sid: {"state": "RECONSTRUCTION_FAILED"}
    assert sf.reconcile_hotkey_credits(door, HOTKEY) == []
    assert ledger.available_credit(HOTKEY, CID) is None
    markers[_task(1)] = {"state": "GRADED", "code": None}
    assert sf.reconcile_hotkey_credits(door, HOTKEY) == []
    assert _settlement(ledger, _task(1))[1] == "CONSUMED_TERMINAL"


FIRST_NONFINITE = _grade("nonfinite_output", "nonfinite_first_returned")
COUNTED_NONFINITE = {"state": "CANDIDATE_FAILED", "code": "nonfinite_output"}


def _rewrite(ledger, task, column, value):
    with closing(sqlite3.connect(ledger.path)) as db:
        db.execute(
            f"UPDATE fee_settlements SET {column} = ? WHERE submission_id = ?",
            (value, task),
        )
        db.commit()


@pytest.mark.parametrize("second", [FIRST_NONFINITE, COUNTED_NONFINITE])
@pytest.mark.parametrize(
    "column, value, free_again",
    [
        (None, None, False),  # same hotkey, Challenge and UTC day: kept
        ("admitted_utc", "2026-01-01T23:59:59Z", True),  # another UTC day
        ("hotkey", "another-hotkey", True),  # another hotkey used that one
        ("challenge_id", "another-challenge", True),
    ],
)
def test_one_free_nonfinite_per_hotkey_challenge_and_utc_day(
    tmp_path, second, column, value, free_again
):
    """Terms v1 s.9, whatever `exam_cap` counted for the funder group: each marker shape, either order."""
    ledger = _ledger(tmp_path)
    _admit(ledger, 1, _task(1))
    markers = {_task(1): COUNTED_NONFINITE}
    door = _graded_door(tmp_path, ledger, markers)
    assert sf.reconcile_hotkey_credits(door, HOTKEY) == []
    assert f"{BLOCK}-1" in _unspent(ledger)
    if column is not None:
        _rewrite(ledger, _task(1), column, value)  # the earlier free one
    _admit(ledger, 2, _task(2))
    markers[_task(2)] = second
    assert sf.reconcile_hotkey_credits(door, HOTKEY) == []
    assert (f"{BLOCK}-2" in _unspent(ledger)) is free_again
    assert _settlement(ledger, _task(2))[1] == "CONSUMED_TERMINAL"
    assert ledger.submission_fee_view(_task(2), HOTKEY)["status"] == (
        "UNCHARGED" if free_again else "CHARGED_BURN"
    )
    assert ledger.available_credit(HOTKEY, CID) is None


def test_a_taken_back_free_nonfinite_is_not_released_before_the_hand_back(tmp_path):
    ledger = _ledger(tmp_path)
    _admit(ledger, 1, _task(1))
    markers = {_task(1): COUNTED_NONFINITE}
    door = _graded_door(tmp_path, ledger, markers)
    sf.reconcile_hotkey_credits(door, HOTKEY)
    assert sf.fee_remedy_check(ledger.path, _task(1)) is None
    assert sf.reconcile_hotkey_credits(door, HOTKEY) == []
    assert f"{BLOCK}-1" not in _unspent(ledger)
    assert _settlement(ledger, _task(1))[1:3] == ("ADMITTED", None)


# -- the payment-reuse alert (review-c 14926): one log line, nothing capped or changed --------------------------------


def _alerts(caplog):
    return [
        record.getMessage()
        for record in caplog.records
        if record.getMessage().startswith(sf.REUSE_ALERT_EVENT)
    ]


def test_a_burn_released_twice_alerts_on_the_second_return(tmp_path, caplog):
    ledger = _ledger(tmp_path)
    markers = {_task(1): _grade(LIMIT), _task(2): _grade(LIMIT)}
    door = _graded_door(tmp_path, ledger, markers)
    _admit(ledger, 1, _task(1))
    sf.reconcile_hotkey_credits(door, HOTKEY)
    assert _alerts(caplog) == []
    _admit(ledger, 1, _task(2))
    sf.reconcile_hotkey_credits(door, HOTKEY)
    sf.reconcile_hotkey_credits(door, HOTKEY)
    assert _alerts(caplog) == [
        f"fee_payment_reused admissions=2 returned=unused challenge={CID} hotkey={HOTKEY}"
    ]
    assert f"{BLOCK}-1" in _unspent(ledger)  # nothing is capped


def test_a_chain_of_retry_credits_alerts_from_the_second_credit(tmp_path, caplog):
    ledger = _ledger(tmp_path)
    markers = {_task(n): _grade("grade_hung_carbon") for n in (1, 2, 3)}
    door = _graded_door(tmp_path, ledger, markers)
    _admit(ledger, 1, _task(1))
    [credit] = sf.reconcile_hotkey_credits(door, HOTKEY)
    assert _alerts(caplog) == []
    receiver_door = sf.door_id_for(CID, "1.9", tmp_path / "door" / "attempts.sqlite3")
    for n in (2, 3):
        with ledger.claim_for_admission(
            policy=_policy(),
            payment={"kind": "credit", "credit_id": credit},
            hotkey=HOTKEY,
            receiver=RECEIVER,
            challenge_id=CID,
            challenge_version="1.9",
            known_finalized_head=BLOCK + 5,
            door_id=receiver_door,
            expected_submission_id=_task(n),
        ) as commit:
            commit(_task(n))
        [credit] = sf.reconcile_hotkey_credits(door, HOTKEY)
    assert [line.split()[1:3] for line in _alerts(caplog)] == [
        ["admissions=2", "returned=credit"],
        ["admissions=3", "returned=credit"],
    ]
