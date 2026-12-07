"""Owner BUILD-WALL-FULL-648-FROM-PROGRAM-START-REBUILD-3 (6 Dec 2026): a candidate program's published wall counts from
its program start. Carbon's staging, container and box setup (about 87 s on a remote A6000 box, 6 Dec) never shortens
the program's build or inference wall, nor the construction's total wall; a setup beyond Carbon's allowance is
Carbon's own coded class (carbon_program_setup_slow, one rebuild), never carbon_build_wall_busy_host.
Fakes only: no docker, no box.
"""

from __future__ import annotations

import inspect
import time

import pytest
from test_remote_wall_stop import OBSERVED, _Cli

from carbon.challenge_kit import task_wall_overrides, version_registry
from carbon.development_session import infra_diagnosis as d
from carbon.development_session import research_carrier as carrier
from carbon.reconstruction import grade_lanes, remote_gpu_build
from carbon.reconstruction.worker.model import WorkerCode, WorkerFailure

#: The relaunch's three exams, each with its own registered walls.
EXAMS = (
    ("f08-ribbed-bracket", "2.1"),
    ("ai-chip-cooling", "1.1"),
    ("electric-motor-magnetics", "1.10"),
)
#: The measured setup on 6 Dec (op 58ef025a: intent 19:30:30.8, program started 19:31:57.7).
MEASURED_SETUP = 87


#: The published whole-task walls (docs/MINING.md, build time limit): 947 s, Motor 1.8 to 1.10 1,590 s.
PUBLISHED_TOTAL = {"electric-motor-magnetics": 1590}


@pytest.mark.parametrize(("challenge_id", "version"), EXAMS)
def test_each_exam_program_gets_its_whole_published_wall_from_program_start(
    challenge_id, version
):
    wall = version_registry.entry(challenge_id, version).rebuild_wall_seconds
    # the published build and inference wall (648 s each) is the op's own seconds
    assert wall == version_registry.REBUILD_LIMIT_SECONDS == 648
    total = task_wall_overrides.total_wall_seconds(challenge_id, version, wall)
    assert total == PUBLISHED_TOTAL.get(challenge_id, 947)
    for provenance in (
        "DIRECT_GRAPH_PUBLIC_RECONSTRUCTION",
        "DIRECT_GRAPH_PUBLIC_INFERENCE",
    ):
        assert carrier._full_wall(provenance, miner_lane=False)
    envelope = wall + 45 + carrier.PROGRAM_SETUP_ALLOWANCE_SECONDS
    # no setup, the measured setup and a setup at the allowance: the program has its whole wall
    for setup in (0, 1, 30, carrier._PROGRAM_SETUP_BUDGET_SECONDS + 1, MEASURED_SETUP):
        assert carrier._program_timeout(wall, envelope, setup) == wall
    assert (
        carrier._program_timeout(
            wall, envelope, carrier.PROGRAM_SETUP_ALLOWANCE_SECONDS
        )
        == wall
    )
    # beyond the allowance the program has less than its wall: that stop is Carbon's own class (below)
    assert (
        carrier._program_timeout(
            wall, envelope, carrier.PROGRAM_SETUP_ALLOWANCE_SECONDS + 10
        )
        == wall - 10
    )
    # a grade session's op still fits a session's lifetime with its larger envelope
    assert envelope + 90 <= carrier.SESSION_LIFETIME_SECONDS


def test_the_measured_6_dec_setup_no_longer_shortens_the_program():
    """Before: 648 - 45 - 87 = 516 s of program. Now: 648 s."""
    wall = version_registry.REBUILD_LIMIT_SECONDS
    assert max(1, wall - 45 - MEASURED_SETUP) == 516
    envelope = wall + 45 + carrier.PROGRAM_SETUP_ALLOWANCE_SECONDS
    assert carrier._program_timeout(wall, envelope, MEASURED_SETUP) == 648


def test_ops_that_are_not_candidate_programs_keep_their_arithmetic():
    assert not carrier._full_wall("MINER_SELF_REPORTED", miner_lane=True)
    assert not carrier._full_wall(carrier.LIBRARY_PREP_PROVENANCE, miner_lane=False)
    assert not carrier._full_wall(carrier.G5_PROVENANCE, miner_lane=False)
    # envelope == seconds: setup inside the wall, exactly as before
    for setup in (0, 5, 87):
        assert carrier._program_timeout(600, 600, setup) == max(1, 600 - 45 - setup)
    assert carrier._program_timeout(60, 60, 50) == 1


def test_the_carrier_runs_every_op_clock_on_the_envelope_and_keeps_the_published_identity():
    source = inspect.getsource(carrier._run_locked)
    assert "envelope = seconds + 45 + PROGRAM_SETUP_ALLOWANCE_SECONDS" in source
    assert "program_timeout = _program_timeout(" in source
    # no op clock reads the published seconds any more; the request still names them (its identity unchanged)
    for old in (
        "started + seconds - ",
        "started_unix + seconds - ",
        "max(1, seconds - ",
    ):
        assert old not in source, old
    assert '"seconds": seconds,' in source
    assert "deadline_unix=float(started_unix + envelope - 30)" in source
    assert "full_wall_seconds=seconds if envelope != seconds else None" in source
    assert (
        "raiseremote_lane.RemoteLaneDown(PROGRAM_SETUP_SLOW_CODE)fromerror"
        in "".join(source.split())
    )
    assert "grade_lanes.credit_wait(program_started - started)" in source


def _stop(*, timeout, full, setup, cli=None):
    error = WorkerFailure(
        WorkerCode.RUNTIME, private_diagnostic=b"stream command timed out"
    )
    return carrier._candidate_resource_stop(
        cli or _Cli(b"0.0"),
        error,
        container_name="carbon-d4-" + "1" * 24,
        launch_digest="sha256:" + "1" * 64,
        image_id="sha256:" + "2" * 64,
        program_started=time.monotonic() - timeout - 0.2,
        program_timeout=timeout,
        box_deadline=None,
        setup_seconds=setup,
        memory_limit_bytes=16 * 1024**3,
        deadline=time.monotonic() + 1,
        observation=OBSERVED,
        full_wall_seconds=full,
    )


def test_a_full_wall_stop_is_judged_by_the_programs_whole_wall_not_its_setup(
    monkeypatch,
):
    # a slow setup that still left the program its whole wall: the wall stop is judged as any quiet stop
    assert _stop(timeout=648, full=648, setup=200)[1] == carrier.CANDIDATE_WALL_LIMIT
    # the program had less than its whole wall: never the candidate's
    assert _stop(timeout=600, full=648, setup=290) is None
    # an op that is not full-wall keeps the 60 s setup budget, unchanged
    assert _stop(timeout=10, full=None, setup=1)[1] == carrier.CANDIDATE_WALL_LIMIT
    assert _stop(timeout=10, full=None, setup=61) is None
    # under the relaunch versions' owner rule (BUILD_WALL_NEVER_COUNTS) a GPU box's stop after the whole wall stays
    # Carbon's credited class (owner BUILD-WALL-FREE-NO-REBUILD), whatever the setup took
    token = carrier.WALL_NEVER_COUNTS.set(True)
    try:
        monkeypatch.setattr(remote_gpu_build, "current_op", lambda: object())
        assert _stop(timeout=648, full=648, setup=200) is carrier.OWNER_FREE_WALL
        assert _stop(timeout=600, full=648, setup=290) is None
    finally:
        carrier.WALL_NEVER_COUNTS.reset(token)


@pytest.mark.parametrize(("challenge_id", "version"), EXAMS)
def test_the_relaunch_exams_keep_their_owner_wall_rule(challenge_id, version):
    assert task_wall_overrides.build_wall_never_counts(challenge_id, version)


@pytest.mark.parametrize("stage", ["build", "inference"])
def test_a_slow_setup_is_its_own_carbon_class_with_one_rebuild(stage):
    record = {
        "failed_stage": stage,
        "reason_code": "reconstruction.worker.infrastructure.unavailable",
        "tail": d.sanitize_tail(
            carrier.PROGRAM_SETUP_SLOW_CODE + b"\nstream command timed out"
        ),
    }
    assert carrier.PROGRAM_SETUP_SLOW_CODE.decode() == d.PROGRAM_SETUP_SLOW
    assert d.classify(record) == d.PROGRAM_SETUP_SLOW
    assert d.PROGRAM_SETUP_SLOW in d.CARBON_CLASSES
    assert d.RETRIES[d.PROGRAM_SETUP_SLOW] == 1
    row = d.public_row(d.PROGRAM_SETUP_SLOW)
    assert row["side"] == "carbon" and row["charged"] is False
    # the stream timeout alone keeps the busy-host class
    busy = dict(record, tail="stream command timed out")
    assert d.classify(busy) == f"carbon_{stage}_wall_busy_host"


def test_setup_seconds_are_added_back_to_the_total_wall_clock():
    """The pinned worker's total deadline adds back `grade_lanes.waited_seconds` since it started (a lane or slot
    wait): a candidate program's setup is credited there too, so it never eats the construction's total wall.
    """
    before = grade_lanes.waited_seconds()
    grade_lanes.credit_wait(MEASURED_SETUP)
    assert grade_lanes.waited_seconds() == pytest.approx(before + MEASURED_SETUP)
    for nothing in (0, -5, None, "87", float("nan")):
        grade_lanes.credit_wait(nothing)
    assert grade_lanes.waited_seconds() == pytest.approx(before + MEASURED_SETUP)
