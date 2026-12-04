"""Fee review fixes (AntiGravity review via the owner, door-code triage reports/FEE_REVIEW/TRIAGE_door-code.md, Lead 16616).

Finding 2, the two admission gaps that let a group build for free and have its burns released unspent:
- (i) same receipt block: every earlier-arrived group submission counts, so only the first to arrive is admitted;
- (ii) built and waiting for its grade: a SUCCEEDED task of the group with no exam slot yet is pending.
Finding 5, burn replay after a fee-dir move: a door moving to a fee dir with no ledger, while an earlier recorded ledger
of the same netuid still exists, refuses to start (the operator copies the database first).
Fixture doubles only.
"""

from __future__ import annotations

import shutil

import pytest
from test_admit_skips_lazy_mates import (
    BLOCK,
    _door,
    _hotkey,
    _Provider,
    _task,
    _view,
    one_group,  # noqa: F401 - the autouse fixture: every hotkey in one group
)

from carbon.challenge_validator import submission_fee as sf
from carbon.challenge_validator.lean_recipe import LeanRecipeAdapter
from carbon.research import DirectTaskStateV3


def _pending(door, submitter, task):
    return LeanRecipeAdapter._pending_group_blocks(door, submitter, task, BLOCK)


def test_same_block_submissions_of_one_group_admit_only_the_first_to_arrive():
    """door-code: task ids are digests, never an arrival order. Under the admission lock every recorded row arrived
    earlier: the LARGER id arrives first and is admitted, then the smaller one sees it and is refused.
    """
    first, second = _task(9), _task(1)  # the larger id first
    queued = _view(DirectTaskStateV3.QUEUED)
    opened = {_hotkey(1): _Provider({first: queued})}
    door, _asked = _door([(_hotkey(1), first, BLOCK)], opened=opened)
    assert _pending(door, _hotkey(1), first) == ()  # nothing before it: admitted
    rows = [(_hotkey(1), first, BLOCK), (_hotkey(0), second, BLOCK)]
    door, _asked = _door(rows, opened=opened)
    assert _pending(door, _hotkey(0), second) == (BLOCK,)  # sees the first: refused


def test_a_built_task_waiting_for_its_grade_is_pending():
    rows = [(_hotkey(0), _task(0), BLOCK), (_hotkey(1), _task(1), BLOCK - 10)]
    for state, counted in (
        (DirectTaskStateV3.SUCCEEDED, True),
        (DirectTaskStateV3.RUNNING, True),
        (DirectTaskStateV3.FAILED_INFRA, False),
        (DirectTaskStateV3.REFUSED, False),
    ):
        opened = {_hotkey(1): _Provider({_task(1): _view(state)})}
        door, _asked = _door(rows, opened=opened)
        expected = (BLOCK - 10,) if counted else ()
        assert _pending(door, _hotkey(0), _task(0)) == expected, state
        # the same through the provider read (a mate neither open nor lazy)
        door, _asked = _door(rows, closed=opened)
        assert bool(_pending(door, _hotkey(0), _task(0))) is counted, state


def _record(root, state_dir):
    sf.record_ledger_location(
        root,
        state_dir=state_dir,
        netuid=567,
        policy_path=root / sf.POLICY_FILE_NAME,
    )


@pytest.fixture
def first_dir(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    first = tmp_path / "fee-a"
    first.mkdir()
    _record(root, first)
    (first / sf.ledger_file_name(567)).write_bytes(b"claims")
    return root, first


def test_a_move_to_a_fresh_fee_dir_refuses_while_the_old_ledger_exists(
    tmp_path, first_dir
):
    root, _first = first_dir
    fresh = tmp_path / "fee-b"
    fresh.mkdir()
    with pytest.raises(OSError, match="fee_ledger_moved_without_copy"):
        _record(root, fresh)
    assert (
        str(fresh / sf.ledger_file_name(567))
        not in sf.read_ledger_location(root)["ledgers"]
    )


def test_a_move_with_the_database_copied_is_recorded(tmp_path, first_dir):
    root, first = first_dir
    moved = tmp_path / "fee-b"
    moved.mkdir()
    name = sf.ledger_file_name(567)
    shutil.copy2(first / name, moved / name)
    _record(root, moved)
    assert set(sf.read_ledger_location(root)["ledgers"]) == {
        str(first / name),
        str(moved / name),
    }
    # the same dir again, and the first dir back (its ledger exists), stay accepted
    _record(root, moved)
    _record(root, first)


def test_an_old_ledger_that_is_gone_or_of_another_netuid_does_not_refuse(
    tmp_path, first_dir
):
    root, first = first_dir
    other = tmp_path / "fee-other-netuid"
    other.mkdir()
    sf.record_ledger_location(
        root, state_dir=other, netuid=116, policy_path=root / sf.POLICY_FILE_NAME
    )
    (first / sf.ledger_file_name(567)).unlink()
    fresh = tmp_path / "fee-c"
    fresh.mkdir()
    _record(root, fresh)
