"""A full-wall program's launch allowance (owner BUSY-HOST-MISLABEL-FIX-BEFORE-OPEN, 6 Dec 2026).

The controller's program clock starts when it issues the exec; on a remote box the program starts about 6.3 s later
(measured on an idle A6000 box: a fresh ssh and the exec's create and start). A stream stopped at the wall on the
controller's clock left the program 641.7 s on the box against the 647 s the stop needs, so every remote full-wall stop
read as busy-host. The stream now runs `PROGRAM_LAUNCH_ALLOWANCE_SECONDS` longer and the box's age is read to its actual
stop: the program gets its whole wall on the box's own clock. Fakes only: no ssh, no docker.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from carbon.development_session import research_carrier as carrier
from carbon.reconstruction import grade_lanes, remote_lane
from carbon.reconstruction.worker.model import WorkerCode, WorkerFailure

OBSERVED = {
    "status": "OBSERVED",
    "state": {"running": True, "oom_killed": False, "exit_code": 0},
    "memory": None,
}
WALL = 648
LATE = (
    6.3  # the box starts the program this long after the controller's clock (measured)
)


class _Box:
    """A box whose program-age read answers the age of a program started ``LATE`` after the controller's exec."""

    def __init__(self, program_started):
        self.program_started, self.calls = program_started, []

    def run(self, argv, timeout=30):
        self.calls.append(list(argv))
        age = time.monotonic() - self.program_started - LATE
        return SimpleNamespace(stdout=f"{age:.3f}\n".encode())


def _wall_stop(*, allowance):
    """A full-wall program on a quiet remote box, its stream stopped at ``WALL + allowance`` on the controller's clock."""
    started = time.monotonic() - (WALL + allowance + 0.1)
    return carrier._candidate_resource_stop(
        _Box(started),
        WorkerFailure(
            WorkerCode.RUNTIME, private_diagnostic=b"stream command timed out"
        ),
        container_name="carbon-d4-" + "1" * 24,
        launch_digest="sha256:" + "1" * 64,
        image_id="sha256:" + "2" * 64,
        program_started=started,
        program_timeout=WALL,
        launch_allowance=allowance,
        box_deadline=time.monotonic() + 30,
        setup_seconds=90,
        memory_limit_bytes=16 * 1024**3,
        deadline=time.monotonic() + 1,
        observation=OBSERVED,
        full_wall_seconds=WALL,
    )


@pytest.fixture
def remote_quiet_box(monkeypatch):
    monkeypatch.setattr(remote_lane, "link_up", lambda lane=None, **_: True)
    monkeypatch.setattr(carrier, "_build_wall_quiet", lambda: True)
    monkeypatch.setattr(carrier.remote_gpu_build, "wall_counts", lambda: True)
    lane = grade_lanes.Lane(
        2, "0-3", "/var/lib/carbon/locks", "ssh://carbon-grade@box.example:22", "/d"
    )
    with grade_lanes.bound(lane):
        yield


def test_the_measured_launch_delay_without_an_allowance_left_the_program_short_on_the_box(
    remote_quiet_box,
):
    # the over-wall rehearsal: box age 641.7 s at a 648 s controller stop, 647 needed: not the candidate's wall
    checks = {}
    started = time.monotonic() - (WALL + 0.1)
    stop = carrier._candidate_resource_stop(
        _Box(started),
        WorkerFailure(
            WorkerCode.RUNTIME, private_diagnostic=b"stream command timed out"
        ),
        container_name="carbon-d4-" + "1" * 24,
        launch_digest="sha256:" + "1" * 64,
        image_id="sha256:" + "2" * 64,
        program_started=started,
        program_timeout=WALL,
        box_deadline=time.monotonic() + 30,
        setup_seconds=90,
        memory_limit_bytes=16 * 1024**3,
        deadline=time.monotonic() + 1,
        observation=OBSERVED,
        full_wall_seconds=WALL,
        checks=checks,
    )
    assert stop is None
    assert checks["wall_stop_observable"] is False
    assert 641 < checks["box_program_seconds"] < 642


def test_with_the_allowance_the_program_has_its_whole_wall_on_the_box_and_the_wall_is_the_candidates(
    remote_quiet_box,
):
    stop = _wall_stop(allowance=carrier.PROGRAM_LAUNCH_ALLOWANCE_SECONDS)
    assert stop is not None and stop[1] == carrier.CANDIDATE_WALL_LIMIT


def test_a_launch_slower_than_the_allowance_stays_carbons(
    remote_quiet_box, monkeypatch
):
    monkeypatch.setattr(
        sys.modules[__name__], "LATE", carrier.PROGRAM_LAUNCH_ALLOWANCE_SECONDS + 2.0
    )
    assert _wall_stop(allowance=carrier.PROGRAM_LAUNCH_ALLOWANCE_SECONDS) is None


@pytest.mark.parametrize(
    "setup, expected",
    [
        (
            90,
            carrier.PROGRAM_LAUNCH_ALLOWANCE_SECONDS,
        ),  # the measured setup: the whole allowance
        (230, 10),  # a slow setup: only what the envelope has left after the wall
        (
            300,
            0,
        ),  # setup past its allowance: the program wall is already short (PROGRAM_SETUP_SLOW_CODE's case)
    ],
)
def test_the_allowance_fits_inside_the_ops_envelope(setup, expected):
    envelope = WALL + 45 + carrier.PROGRAM_SETUP_ALLOWANCE_SECONDS
    timeout = carrier._program_timeout(WALL, envelope, setup)
    allowance = carrier._launch_allowance(WALL, envelope, setup, timeout)
    assert allowance == expected
    assert setup + timeout + allowance <= envelope - 45


def test_an_op_that_is_not_full_wall_has_no_allowance():
    assert carrier._launch_allowance(600, 600, 5, 550) == 0


def test_the_carrier_streams_the_allowance_and_reads_the_box_to_the_actual_stop():
    source = " ".join(Path(carrier.__file__).read_text(encoding="utf-8").split())
    assert "timeout=program_timeout + launch_allowance," in source
    assert (
        "launch_allowance=launch_allowance, box_deadline=started + envelope - 30"
        in source
    )
    assert (
        "program_deadline=program_started + program_timeout + launch_allowance"
        in source
    )
