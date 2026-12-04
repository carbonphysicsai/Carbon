"""PR 1437 door-side fixes (fee-door seat; re-audit PR1437_REAUDIT_a4e8418a; base 8e780f32).

Every case reads and writes a real `FeeLedger` SQLite file and, where the audit asked for
it, a real `AttemptLedger`: the owner cap of 28 Nov 2026 (0.025 TAO), `C6` (no
classifier, no credit), the bounded build-requeue wait (forever deferral), a crash-recovered
CREDIT settlement bound to its door's version, one door id spelling for the live door and
`version_close`, a reconcile that never turns a submit into a 500, `H6` (a door re-run is
never charged) and the attempt-ledger chain read that takes no write lock.
"""

from __future__ import annotations

import datetime
import logging
import os
import sqlite3
import threading
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from carbon.chain.fee_burns import ObservedFeeBurn, fee_remark_hash
from carbon.challenge_validator import submission_fee as sf
from carbon.challenge_validator import version_close as vc
from carbon.challenge_validator.interface import Submission
from carbon.challenge_validator.ledger import AttemptLedger
from carbon.reconstruction.served_recipe_contract import registered

HOTKEY = "5C4hrfjw9DjXZTzV3MwzrrAr9P1MJhSrvWGWqi1eSuyUpnhM"
COLDKEY = "5FHneW46xGXgs5mUiveU4sbTyGBzmstUspZC92UhjJM694ty"
RECEIVER = "5DAAnrj7VHTznn2AWBemMuyBwZWs6FNFjdyVXUeYum3PTXFy"
CID = "electric-motor-magnetics"
BLOCK = 9_600_100
STAMP = "%Y-%m-%dT%H:%M:%SZ"


def _owner_only_dir(path: Path) -> Path:
    """A door root as the receiver keeps it: present and owner-only (0700)."""
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def _burn(idx: int) -> ObservedFeeBurn:
    return ObservedFeeBurn(
        extrinsic_id=f"{BLOCK}-{idx}",
        block=BLOCK,
        extrinsic_idx=idx,
        block_hash="0x" + "aa" * 32,
        netuid=116,
        hotkey=HOTKEY,
        payer=COLDKEY,
        amount_rao=25_000_000,
        alpha_burned_rao=1_865_000_000,
        remark_hash=fee_remark_hash(116, CID, RECEIVER, HOTKEY),
    )


def _policy() -> sf.FeePolicy:
    return sf.FeePolicy(
        policy_version="tao-burn-v1",
        amount_rao=25_000_000,
        netuid=116,
        min_block=9_600_000,
    )


def _ledger(tmp_path: Path, burns: int = 4) -> sf.FeeLedger:
    ledger = sf.FeeLedger(tmp_path / "fees" / "submission_fees_116.sqlite3")
    ledger.record_indexed_block(BLOCK, [_burn(i) for i in range(1, burns + 1)])
    return ledger


def _admit(ledger: sf.FeeLedger, idx: int, sub_id: str, **extra) -> None:
    with ledger.claim_for_admission(
        policy=_policy(),
        payment={"kind": "burn", "extrinsic_id": f"{BLOCK}-{idx}"},
        hotkey=HOTKEY,
        receiver=RECEIVER,
        challenge_id=CID,
        challenge_version="1.9",
        known_finalized_head=BLOCK + 5,
        **extra,
    ) as commit:
        commit(sub_id)


def _reserve(ledger: sf.FeeLedger, payment: dict, door: str, expected: str) -> None:
    ledger._reserve(
        policy=_policy(),
        payment=payment,
        hotkey=HOTKEY,
        receiver=RECEIVER,
        challenge_id=CID,
        challenge_version="1.9",
        known_finalized_head=BLOCK + 5,
        door_id=door,
        expected_submission_id=expected,
    )


def _settlement(ledger: sf.FeeLedger, sub_id: str):
    with closing(sqlite3.connect(ledger.path)) as db:
        return db.execute(
            """SELECT settlement_id, lifecycle_state, issued_credit_id,
                      challenge_version, policy_version
               FROM fee_settlements WHERE submission_id = ?""",
            (sub_id,),
        ).fetchone()


def _task(n: int) -> str:
    return f"rtsk_{n:064x}"


def _record(attempts: AttemptLedger, sub_id: str, code: str | None = None) -> str:
    contract = registered("synthetic-linear-field-2d", "1.3")
    submission = Submission(
        hotkey=HOTKEY,
        receipt={"sequence": 1, "digest": "sha256:" + "1" * 64, "block": BLOCK},
        challenge_id="synthetic-linear-field-2d",
        challenge_version="1.3",
        strategy_json="{}",
        contract_digest=contract.digest,
    )
    attempts.record(
        submission, kind="OUTCOME", code=code, submission_id=sub_id, state="QUEUED"
    )
    return contract.digest


def test_owner_cap_is_25_000_000_rao_and_a_row_above_it_is_refused(tmp_path):
    assert sf.MAX_SUBMISSION_BURN_RAO == 25_000_000  # the owner cap, 28 Nov 2026
    policy_path = tmp_path / "state" / sf.POLICY_FILE_NAME
    scope = f"116:{CID} 1.9"
    with pytest.raises(ValueError):
        sf.update_policy_row(
            path=policy_path, scope=scope, enabled=True, amount_rao=25_000_001
        )
    assert not policy_path.exists()  # nothing written
    dial = ["--path", str(policy_path), "dial", "--min-block", "9600000"]
    # the price at the cap is accepted; one rao over it is not
    assert sf.main([*dial, "--scope", scope, "--tao", "0.025"]) == 0
    with pytest.raises(ValueError):
        sf.main([*dial, "--scope", f"116:{CID} 2.0", "--tao", "0.025000001"])
    # a hand-edited row above the cap fails the door closed (503), never charges it
    raw = policy_path.read_text(encoding="utf-8")
    assert raw.count("25000000") == 1
    policy_path.write_text(raw.replace("25000000", "30000000"), encoding="utf-8")
    pol = sf.for_door(CID, "1.9", expected_netuid=116, path=policy_path)
    assert pol is not None and not pol.ready


def test_l1_no_classifier_is_credited_and_a_raising_classifier_waits(tmp_path):
    ledger = _ledger(tmp_path)
    _admit(ledger, 1, _task(1))

    def adapter(**kw):
        return SimpleNamespace(
            contract_digest="sha256:" + "c" * 64,
            ledger=SimpleNamespace(
                path=tmp_path / "door" / "attempts.sqlite3",
                requeued_as=lambda *_a: None,
                miner_withdrawal=lambda *_a: None,
            ),
            outcome=lambda _sid: {"state": "FAILED_INFRA"},
            **kw,
        )

    def intake(door_adapter):
        return SimpleNamespace(
            fee_ledger=ledger,
            challenge=SimpleNamespace(challenge_id=CID, version="1.9"),
            version_closed={},
            grade_marker=lambda _sid: None,
            adapter=door_adapter,
        )

    def boom(_sid):
        raise OSError("classifier store unreadable")

    # a raising classifier proves nothing yet: the settlement stays ADMITTED
    raising = intake(adapter(failure_class=boom))
    assert sf.reconcile_hotkey_credits(raising, HOTKEY) == []
    assert _settlement(ledger, _task(1))[1] == "ADMITTED"
    # no classifier at all: nothing proves the failure the miner's, so it is credited (L1)
    [credit] = sf.reconcile_hotkey_credits(intake(adapter()), HOTKEY)
    assert _settlement(ledger, _task(1))[1:3] == ("CREDITED_INFRA", credit)


def test_build_requeue_wait_is_bounded_by_the_settlement_admission_time():
    def provider_raises(_hotkey):
        raise OSError("task store unreadable")

    adapter = SimpleNamespace(
        _requeue_failed_build=lambda *_a: None,
        _requeue_settled=set(),
        _provider=provider_raises,
        ledger=SimpleNamespace(path=None),
    )
    now = datetime.datetime.now(datetime.UTC)
    fresh = now.strftime(STAMP)
    old = (now - datetime.timedelta(hours=2)).strftime(STAMP)
    settling = sf._build_requeue_still_settling
    # unreadable task, just admitted: still settling
    assert settling(adapter, HOTKEY, _task(1), admitted_utc=fresh)
    # admitted 2 h ago (> REQUEUE_ASK_SECONDS): settles instead of waiting forever
    assert not settling(adapter, HOTKEY, _task(1), admitted_utc=old)


def test_crash_recovered_credit_settlement_is_bound_to_its_door_version(tmp_path):
    ledger = _ledger(tmp_path)
    door = sf.door_id_for(CID, "1.9", tmp_path / "door" / "attempts.sqlite3")
    _admit(ledger, 1, _task(1))
    credit = ledger.issue_infra_credit_for_settlement(
        _settlement(ledger, _task(1))[0],
        leaf_submission_id=_task(1),
        reason="grade_failed_infra",
    )
    # the door reserves the credit for its next admission, then dies before commit
    _reserve(ledger, {"kind": "credit", "credit_id": credit}, door, _task(2))
    assert ledger.recover_door_reservations(door, lambda _sid: True)["committed"] == 1
    assert _settlement(ledger, _task(2))[3:] == ("1.9", "tao-burn-v1")

    # a credit reserved before the version columns existed: its door id's version
    _admit(ledger, 2, _task(3))
    credit2 = ledger.issue_infra_credit_for_settlement(
        _settlement(ledger, _task(3))[0],
        leaf_submission_id=_task(3),
        reason="grade_failed_infra",
    )
    _reserve(ledger, {"kind": "credit", "credit_id": credit2}, door, _task(4))
    with closing(sqlite3.connect(ledger.path)) as db:
        db.execute(
            """UPDATE infra_credits
               SET reserved_challenge_version = NULL, reserved_policy_version = NULL
               WHERE credit_id = ?""",
            (credit2,),
        )
        db.commit()
    assert ledger._finalize_pinned_reservation_if_any(HOTKEY, _task(4))
    assert _settlement(ledger, _task(4))[3] == "1.9"


def test_version_close_recovers_old_door_rows_under_any_root_spelling(
    tmp_path, monkeypatch
):
    ledger = _ledger(tmp_path)
    old_root = tmp_path / "old"
    _owner_only_dir(old_root)
    attempts = AttemptLedger(old_root / "attempts.sqlite3")
    digest = _record(attempts, _task(7))
    # the live door spelled its root absolute, reserved a burn for task 7, crashed
    live_door = sf.door_id_for(CID, "1.9", (old_root / "attempts.sqlite3").resolve())
    burn = {"kind": "burn", "extrinsic_id": f"{BLOCK}-1"}
    _reserve(ledger, burn, live_door, _task(7))
    # the operator closes the version with a RELATIVE root
    monkeypatch.chdir(tmp_path)
    close = {
        "attempt_ledger": attempts,
        "contract_digest": digest,
        "challenge_id": CID,
        "version": "1.9",
        "ledger_path": Path("old") / "attempts.sqlite3",
        "closed": [],
    }
    vc._recover_and_mint_shared_fee_credits(ledgers=[ledger.path], **close)
    assert vc._LAST_FEE_REPORT == {
        "fee_ledgers": 1,
        "fee_reservations_committed": 1,
        "fee_reservations_released": 0,
        "fee_reservations_unknown": 0,
    }
    assert _settlement(ledger, _task(7))[1] == "ADMITTED"
    # no fee state on this host is reported, never silent
    vc._recover_and_mint_shared_fee_credits(ledgers=[], **close)
    assert vc._LAST_FEE_REPORT["fee_ledgers"] == 0


def test_reconcile_failure_never_reaches_the_submit_path(caplog):
    class LockedLedger:
        def open_settlements(self, _hotkey):
            raise sqlite3.OperationalError("database is locked")

    intake = SimpleNamespace(fee_ledger=LockedLedger(), adapter=None)
    with caplog.at_level(logging.WARNING, logger=sf.__name__):
        assert sf.reconcile_hotkey_credits(intake, HOTKEY) == []
    assert "fee_reconcile_failed" in caplog.text


def test_h6_a_door_rerun_is_never_charged(tmp_path):
    ledger = _ledger(tmp_path)
    attempts = AttemptLedger(_owner_only_dir(tmp_path / "door") / "attempts.sqlite3")
    # the advance thread re-ran an earlier paid task as task 2 (BUILD_REQUEUED)
    digest = _record(attempts, _task(2), code=AttemptLedger.BUILD_REQUEUED)
    _record(attempts, _task(3))

    def rerun(sub_id):
        return sf.is_door_requeue_in_attempt_ledger(attempts, digest, sub_id)

    assert rerun(_task(2)) is True
    assert rerun(_task(3)) is False
    # a paid resubmission that lands on the door's re-run: nothing charged
    _admit(ledger, 1, _task(2), is_door_rerun=rerun)
    assert _settlement(ledger, _task(2)) is None
    with closing(sqlite3.connect(ledger.path)) as db:
        assert db.execute("SELECT COUNT(*) FROM fee_burn_claims").fetchone() == (0,)
    # the same burn then pays for a genuinely new task, once
    _admit(ledger, 1, _task(3), is_door_rerun=rerun)
    assert _settlement(ledger, _task(3))[1] == "ADMITTED"


def test_requeued_as_reads_without_the_attempt_ledger_write_lock(tmp_path):
    attempts = AttemptLedger(tmp_path / "attempts.sqlite3")
    digest = registered("synthetic-linear-field-2d", "1.3").digest
    writer = sqlite3.connect(attempts.path, isolation_level=None, timeout=1)
    writer.execute("BEGIN IMMEDIATE")  # an admission holds the write lock
    try:
        result: list[object] = []

        def read():
            result.append(attempts.requeued_as(digest, _task(1), HOTKEY))

        reader = threading.Thread(target=read)
        reader.start()
        reader.join(timeout=5)
        assert not reader.is_alive()
        assert result == [None]
    finally:
        writer.execute("ROLLBACK")
        writer.close()


def _grade_intake(tmp_path: Path, ledger: sf.FeeLedger, markers: dict):
    return SimpleNamespace(
        fee_ledger=ledger,
        challenge=SimpleNamespace(challenge_id=CID, version="1.9"),
        version_closed={},
        grade_marker=markers.get,
        adapter=SimpleNamespace(
            contract_digest="sha256:" + "c" * 64,
            ledger=SimpleNamespace(
                path=tmp_path / "door" / "attempts.sqlite3",
                requeued_as=lambda *_a: None,
                miner_withdrawal=lambda *_a: None,
            ),
            outcome=lambda _sid: {"state": "RECONSTRUCTED"},
        ),
    )


def _revocations(ledger: sf.FeeLedger) -> list[tuple]:
    with closing(sqlite3.connect(ledger.path)) as db:
        return db.execute(
            "SELECT credit_id, credit_reason, revoke_reason FROM fee_credit_revocations"
        ).fetchall()


CARBON_FAILED = {
    "state": "FAILED",
    "code": "grade_hung_carbon",
    "next_step": "slot_returned",
}


def test_c7_a_remedy_that_delivers_after_the_credit_withdraws_it(tmp_path):
    ledger = _ledger(tmp_path)
    _admit(ledger, 1, _task(1))
    markers = {_task(1): dict(CARBON_FAILED)}
    intake = _grade_intake(tmp_path, ledger, markers)
    [credit] = sf.reconcile_hotkey_credits(intake, HOTKEY)
    assert _settlement(ledger, _task(1))[1:3] == ("CREDITED_INFRA", credit)
    # nothing changed: the credit stands
    assert sf.reconcile_hotkey_credits(intake, HOTKEY) == []
    assert ledger.credit_state_for_submission(_task(1)) == "AVAILABLE"
    # an operator regrade then delivers a grade: the unredeemed credit is withdrawn
    markers[_task(1)] = {"state": "GRADED", "code": None}
    assert sf.reconcile_hotkey_credits(intake, HOTKEY) == []
    assert ledger.credit_state_for_submission(_task(1)) is None
    assert ledger.available_credit(HOTKEY, CID) is None
    assert _settlement(ledger, _task(1))[1:3] == ("CONSUMED_TERMINAL", None)
    assert _revocations(ledger) == [
        (credit, "grade_failed_infra", "remedy_after_credit")
    ]


def test_c7_operator_remedy_check_withdraws_or_refuses(tmp_path):
    ledger = _ledger(tmp_path)
    assert sf.fee_remedy_check(tmp_path / "no-ledger.sqlite3", _task(1)) is None
    assert sf.fee_remedy_check(ledger.path, _task(1)) is None  # no credit for it
    _admit(ledger, 1, _task(1))
    markers = {_task(1): dict(CARBON_FAILED)}
    intake = _grade_intake(tmp_path, ledger, markers)
    [credit] = sf.reconcile_hotkey_credits(intake, HOTKEY)
    # unredeemed: the remedy may run, the credit is withdrawn first
    assert sf.fee_remedy_check(ledger.path, _task(1)) is None
    assert ledger.credit_state_for_submission(_task(1)) is None
    assert [row[0] for row in _revocations(ledger)] == [credit]
    # a submit before the tool hands the task back (marker still the old FAILED): held,
    # nothing minted, so the credit cannot be spent while the remedy runs
    assert sf.reconcile_hotkey_credits(intake, HOTKEY) == []
    assert ledger.credit_state_for_submission(_task(1)) is None
    # the hand-back (marker gone) ends the hold; nothing to mint while it grades
    del markers[_task(1)]
    assert sf.reconcile_hotkey_credits(intake, HOTKEY) == []
    assert ledger.remedy_hold(_settlement(ledger, _task(1))[0]) is None
    # the remedy failed on Carbon's side again: one credit, minted again
    markers[_task(1)] = dict(CARBON_FAILED)
    [credit2] = sf.reconcile_hotkey_credits(intake, HOTKEY)
    assert credit2 != credit
    # the miner reserves it for a new submission: a second remedy is refused
    door = sf.door_id_for(CID, "1.9", tmp_path / "door" / "attempts.sqlite3")
    _reserve(ledger, {"kind": "credit", "credit_id": credit2}, door, _task(2))
    assert sf.fee_remedy_check(ledger.path, _task(1)) == "fee_credit_redeemed"
    assert ledger.credit_state_for_submission(_task(1)) == "RESERVED"


def test_c7_a_remedy_hold_that_never_sees_the_hand_back_expires(tmp_path):
    ledger = _ledger(tmp_path)
    _admit(ledger, 1, _task(1))
    markers = {_task(1): dict(CARBON_FAILED)}
    intake = _grade_intake(tmp_path, ledger, markers)
    [credit] = sf.reconcile_hotkey_credits(intake, HOTKEY)
    assert sf.fee_remedy_check(ledger.path, _task(1)) is None
    assert sf.reconcile_hotkey_credits(intake, HOTKEY) == []  # held
    # the tool crashed before its hand-back: after REMEDY_HOLD_SECONDS the credit returns
    past = sf.REMEDY_HOLD_SECONDS + 60
    then = datetime.datetime.now(datetime.UTC) - datetime.timedelta(seconds=past)
    with closing(sqlite3.connect(ledger.path)) as db:
        db.execute(
            "UPDATE fee_credit_revocations SET revoked_utc = ?",
            (then.strftime(STAMP),),
        )
        db.commit()
    [again] = sf.reconcile_hotkey_credits(intake, HOTKEY)
    assert again != credit


def test_h3_moving_the_whole_fee_state_dir_fails_the_door_closed(tmp_path):
    state = tmp_path / "state"
    policy_path = state / sf.POLICY_FILE_NAME
    door_root = tmp_path / "door"
    door_root.mkdir()
    sf.update_policy_row(
        path=policy_path,
        scope=f"116:{CID} 1.8",
        enabled=True,
        amount_rao=25_000_000,
        min_block=9_600_000,
    )

    def watcher():
        intake = SimpleNamespace(
            submission_fee=None,
            fee_ledger=None,
            fee_indexer=None,
            receiver=RECEIVER,
            challenge=SimpleNamespace(challenge_id=CID, version="1.8"),
            adapter=SimpleNamespace(
                contract_digest="sha256:" + "c" * 64,
                ledger=SimpleNamespace(path=door_root / "attempts.sqlite3"),
            ),
        )
        return sf.LiveFeePolicySource(
            intake,
            challenge_id=CID,
            version="1.8",
            expected_netuid=116,
            ledger_path=state / sf.ledger_file_name(116),
            path=policy_path,
            refresh_interval_s=0.0,
        )

    first = watcher()
    assert first.current().ready
    first.close()
    assert (door_root / sf.ARMED_FLAG_NAME).is_file()
    # the whole host state dir is moved away; a restarted door is not a free door
    state.rename(tmp_path / "state-moved")
    restarted = watcher()
    pol = restarted.current(force=True)
    assert pol is not None and not pol.ready
    # an explicit disable (a present policy file with no row for this door) goes dark
    sf.update_policy_row(path=policy_path, scope=f"116:{CID} 1.8", enabled=False)
    assert restarted.current(force=True) is None
    assert not (door_root / sf.ARMED_FLAG_NAME).exists()
    restarted.close()


def test_a_version_launched_with_the_fee_on_is_never_free(tmp_path):
    from carbon.challenge_validator.fee_required import required

    policy_path = tmp_path / "state" / sf.POLICY_FILE_NAME

    def watcher(netuid, version):
        intake = SimpleNamespace(submission_fee=None, fee_ledger=None, fee_indexer=None)
        return sf.LiveFeePolicySource(
            intake,
            challenge_id=CID,
            version=version,
            expected_netuid=netuid,
            ledger_path=tmp_path / "state" / sf.ledger_file_name(netuid),
            path=policy_path,
            refresh_interval_s=0.0,
        )

    assert required(116, CID, "1.9") and not required(567, CID, "1.9")
    assert not required(116, CID, "1.8")
    # never armed, no policy file at all: Motor 1.9 on Mainnet refuses (503)
    motor19 = watcher(116, "1.9")
    pol = motor19.current(force=True)
    assert pol is not None and not pol.ready
    # the same version on testnet, and a version not launched with the fee: dark
    assert watcher(567, "1.9").current(force=True) is None
    assert watcher(116, "1.8").current(force=True) is None
    # a policy file with a row for another version only: still refused, never free
    sf.update_policy_row(
        path=policy_path,
        scope=f"116:{CID} 1.8",
        enabled=True,
        amount_rao=25_000_000,
        min_block=9_600_000,
    )
    pol = motor19.current(force=True)
    assert pol is not None and not pol.ready
    motor19.close()


def test_a_required_door_keeps_its_charging_marker_when_its_row_is_disabled(tmp_path):
    policy_path = tmp_path / "state" / sf.POLICY_FILE_NAME
    door_root = _owner_only_dir(tmp_path / "door")
    scope = f"116:{CID} 1.9"
    sf.update_policy_row(
        path=policy_path,
        scope=scope,
        enabled=True,
        amount_rao=25_000_000,
        min_block=9_600_000,
    )
    intake = SimpleNamespace(
        submission_fee=None,
        fee_ledger=None,
        fee_indexer=None,
        receiver=RECEIVER,
        challenge=SimpleNamespace(challenge_id=CID, version="1.9"),
        adapter=SimpleNamespace(
            contract_digest="sha256:" + "c" * 64,
            ledger=SimpleNamespace(path=door_root / "attempts.sqlite3"),
        ),
    )
    watcher = sf.LiveFeePolicySource(
        intake,
        challenge_id=CID,
        version="1.9",
        expected_netuid=116,
        ledger_path=tmp_path / "state" / sf.ledger_file_name(116),
        path=policy_path,
        refresh_interval_s=0.0,
    )
    assert watcher.current().ready
    sf.update_policy_row(path=policy_path, scope=scope, enabled=False)
    pol = watcher.current(force=True)
    assert pol is not None and not pol.ready  # never free
    # remedies at this door keep checking the fee ledger
    assert (door_root / sf.ARMED_FLAG_NAME).is_file()
    watcher.close()


def test_a_ledger_from_before_the_remedy_hold_gains_its_column(tmp_path):
    path = tmp_path / "fees" / "submission_fees_116.sqlite3"
    sf.FeeLedger(path)
    with closing(sqlite3.connect(path)) as db:
        db.execute("DROP TABLE fee_credit_revocations")
        db.execute("""CREATE TABLE fee_credit_revocations (
                   credit_id TEXT PRIMARY KEY, settlement_id INTEGER NOT NULL,
                   source_submission_id TEXT NOT NULL, hotkey TEXT NOT NULL,
                   credit_reason TEXT NOT NULL, revoke_reason TEXT NOT NULL,
                   issued_utc TEXT NOT NULL, revoked_utc TEXT NOT NULL)""")
        db.commit()
    ledger = sf.FeeLedger(path)
    with closing(sqlite3.connect(path)) as db:
        cols = {
            row[1] for row in db.execute("PRAGMA table_info(fee_credit_revocations)")
        }
    assert "remedy_hold_open" in cols
    assert ledger.remedy_hold(1) is None
