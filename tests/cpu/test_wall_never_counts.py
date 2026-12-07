"""A build wall stop that is never the candidate's (`research_carrier.WALL_NEVER_COUNTS`).

- Lead NO-BOX-CPU-WALL-NEVER-COUNTS (29 Nov 2026; review-b LIVE116_FIXES_AND_LIMITS L7): a graph build that runs on
  the CPU because the door's GPU build lane has no box up is Carbon's at its wall (FAILED_INFRA, retried, credited).
- Owner MOTOR19-BUILD-WALL (OWNER_LINES 390; review-b L11): every Motor 1.9 build wall stop is "typed infra failure,
  never a candidate failure", on a box or on this host.
Fakes only: no docker, no box.
"""

from __future__ import annotations

from pathlib import Path

from test_remote_wall_stop import _Cli, _remote, _stop

from carbon.challenge_kit import task_wall_overrides
from carbon.development_session import research_carrier as carrier
from carbon.reconstruction import grade_lanes, remote_lane

ROOT = Path(__file__).resolve().parents[2]


def test_a_wall_stop_under_the_flag_is_never_the_candidates(monkeypatch):
    assert carrier.WALL_NEVER_COUNTS.get() is False
    # this host: a stop the carrier counts today ...
    assert _stop(_Cli(b"0.0"))[1] == carrier.CANDIDATE_WALL_LIMIT
    token = carrier.WALL_NEVER_COUNTS.set(True)
    try:
        # ... is Carbon's under the flag (None: not a candidate resource stop)
        assert _stop(_Cli(b"0.0")) is None
        # and on a remote box too, even when its own clock says the whole wall ran
        monkeypatch.setattr(remote_lane, "link_up", lambda lane=None, **_: True)
        with grade_lanes.bound(_remote()):
            assert _stop(_Cli(b"10.100\n")) is None
    finally:
        carrier.WALL_NEVER_COUNTS.reset(token)
    # restored: unchanged for every other build
    assert _stop(_Cli(b"0.0"))[1] == carrier.CANDIDATE_WALL_LIMIT


def test_an_owner_rule_wall_on_a_gpu_build_box_is_its_own_credited_class(monkeypatch):
    """Owner BUILD-WALL-FREE-NO-REBUILD (5 Dec 2026): under the version's owner rule, a GPU build box's wall stop that
    would otherwise be the candidate's is `OWNER_FREE_WALL` (Carbon's class carbon_build_wall_credited: credited, never
    rebuilt), not carbon_build_wall_busy_host and its rebuild. No GPU build op (a CPU build, no box up): None as before.
    """
    from carbon.development_session import infra_diagnosis as d
    from carbon.reconstruction import remote_gpu_build

    token = carrier.WALL_NEVER_COUNTS.set(True)
    try:
        assert _stop(_Cli(b"0.0")) is None
        monkeypatch.setattr(remote_gpu_build, "current_op", lambda: object())
        assert _stop(_Cli(b"0.0")) is carrier.OWNER_FREE_WALL
    finally:
        carrier.WALL_NEVER_COUNTS.reset(token)
    # without the owner rule the same quiet stop is the candidate's wall, unchanged
    assert _stop(_Cli(b"0.0"))[1] == carrier.CANDIDATE_WALL_LIMIT
    record = {
        "failed_stage": "build",
        "reason_code": "reconstruction.worker.infrastructure.unavailable",
        "tail": d.sanitize_tail(carrier.BUILD_WALL_CREDITED_CODE),
    }
    assert d.classify(record) == d.BUILD_WALL_CREDITED
    assert d.RETRIES[d.BUILD_WALL_CREDITED] == 0
    row = d.public_row(d.BUILD_WALL_CREDITED)
    assert row["side"] == "carbon" and row["charged"] is False
    assert row["next_step"].startswith("Nothing was charged")
    # a busy host's stop keeps its class and its one rebuild
    busy = dict(record, tail="stream command timed out")
    assert d.classify(busy) == "carbon_build_wall_busy_host"
    assert d.RETRIES["carbon_build_wall_busy_host"] == 1


def test_the_owner_rule_names_motor_19_rb_20_and_the_joint_10():
    """MOTOR19-BUILD-WALL, and owner D19-OWNER-CHOICES O2 (3 Dec 2026) for RB 2.0 and the joint 1.0."""
    for key in (
        ("electric-motor-magnetics", "1.9"),
        ("f08-ribbed-bracket", "2.0"),
        ("ai-chip-cooling", "1.0"),
        # owner RELAUNCH-BUILD-WALL-NEVER-COUNTS-CARRY-OVER (6 Dec 2026): the relaunch successors
        ("f08-ribbed-bracket", "2.1"),
        ("ai-chip-cooling", "1.1"),
        ("electric-motor-magnetics", "1.10"),
    ):
        assert task_wall_overrides.build_wall_never_counts(*key), key
    for key in (
        ("electric-motor-magnetics", "1.8"),
        ("chip-cold-plate", "1.8"),
    ):
        assert not task_wall_overrides.build_wall_never_counts(*key), key


def test_the_build_round_sets_the_flag_for_both_cases_and_resets_it():
    source = (ROOT / "carbon/development_session/research_tasks.py").read_text(
        encoding="utf-8"
    )
    # the version's own rule
    assert "wall_never_counts = task_wall_overrides.build_wall_never_counts(" in source
    # a CPU build because the lane has no box up: in the same branch that moves the build to the CPU
    branch = source[source.index('graph_gpu, graph_lane = None, {"image": image}') :][
        :200
    ]
    assert "wall_never_counts = True" in branch
    # set around the build call and always reset
    assert "wall_token = carrier.WALL_NEVER_COUNTS.set(wall_never_counts)" in source
    assert "carrier.WALL_NEVER_COUNTS.reset(wall_token)" in source
