"""No CPU-fallback builds for the launch versions (model-eval ruling, Lead GO 4 Dec 2026; custody-ops 20450: a CPU and an
A6000 build of one recipe differ).

- `remote_gpu_build.NO_CPU_FALLBACK` names RB 2.0, AI Chip Cooling 1.0 and Motor 1.9; every other version, Motor 1.8
  included, keeps the CPU fallback.
- `direct_intake._WorkLock.build_box_ready`: with no box up, a build round of such a version does not start
  (`WorkDeclined(NO_BUILD_BOX)`): the build waits in Carbon's queue, nothing reserved, no wall running. Grade rounds
  are never held back by it. A pool that cannot be read counts as up.
SYNTHETIC host directories only.
"""

from __future__ import annotations

import pytest

from carbon.challenge_validator import direct_intake
from carbon.challenge_validator.direct_intake import (
    NO_BUILD_BOX,
    WorkDeclined,
    _WorkLock,
)
from carbon.reconstruction import remote_gpu_build

pytest.importorskip("fcntl")


@pytest.mark.parametrize(
    "challenge, version, fallback",
    [
        ("f08-ribbed-bracket", "2.0", False),
        ("ai-chip-cooling", "1.0", False),
        ("electric-motor-magnetics", "1.9", False),
        ("electric-motor-magnetics", "1.8", True),
        ("chip-cold-plate", "1.8", True),
        (None, None, True),
    ],
)
def test_only_the_three_launch_versions_never_build_on_the_cpu(
    challenge, version, fallback
):
    assert remote_gpu_build.cpu_fallback(challenge, version) is fallback


def _work(tmp_path, required):
    host = tmp_path / "host"
    host.mkdir(mode=0o700)
    work = _WorkLock(host, poll_s=0.02)
    work.box_required = required
    return work


def test_a_version_that_may_build_on_the_cpu_always_starts_its_build_rounds(tmp_path):
    work = _work(tmp_path, None)
    assert work.build_box_ready() is True
    with work.taking("advance", has_work=lambda: True):
        pass


def test_with_no_box_up_a_build_round_waits_and_a_grade_round_does_not(
    tmp_path, monkeypatch
):
    events = []
    monkeypatch.setattr(
        direct_intake, "log", lambda event, **f: events.append((event, f))
    )
    up = [False]
    work = _work(tmp_path, lambda: up[0])
    with (
        pytest.raises(WorkDeclined) as declined,
        work.taking("advance", has_work=lambda: True),
    ):
        pass
    assert declined.value.reason == NO_BUILD_BOX
    # a grade round is never held back by the build pool
    with work.taking("grade", has_work=lambda: True):
        pass
    # still down: declined again, logged once
    with pytest.raises(WorkDeclined), work.taking("advance", has_work=lambda: True):
        pass
    assert events == [("direct_build_box", {"up": False})]
    # a box comes up: the round starts, and the change is logged
    up[0] = True
    with work.taking("advance", has_work=lambda: True):
        pass
    assert events[-1] == ("direct_build_box", {"up": True})


def test_an_unreadable_pool_counts_as_up(tmp_path, monkeypatch):
    monkeypatch.setattr(direct_intake, "log", lambda event, **f: None)

    def broken():
        raise OSError("box dir unreadable")

    work = _work(tmp_path, broken)
    assert work.build_box_ready() is True


def test_the_door_reads_the_fallback_rule_of_its_own_version():
    class Challenge:
        def __init__(self, challenge_id, version):
            self.challenge_id, self.version = challenge_id, version

    class Intake:
        def __init__(self, challenge_id, version):
            self.challenge = Challenge(challenge_id, version)

    assert direct_intake._cpu_fallback(Intake("f08-ribbed-bracket", "2.0")) is False
    motor18 = Intake("electric-motor-magnetics", "1.8")
    assert direct_intake._cpu_fallback(motor18) is True


def test_no_box_after_the_round_started_is_the_typed_carbon_class():
    """`remote_gpu_build.no_machine` raises `remote_gpu_build_no_box` for a no-fallback version (the served build path
    calls it before its CPU branch; the raise is tested below), and that code is Carbon's class
    carbon_box_unavailable (FAILED_INFRA, credited, one rebuild on a healthy box)."""
    from carbon.development_session import infra_diagnosis

    record = {
        "failed_stage": "build",
        "reason_code": "x",
        "tail": "remote_gpu_build_no_box",
    }
    assert infra_diagnosis.classify(record) == "carbon_box_unavailable"


def _offer_for(tmp_path, monkeypatch, version):
    import json

    from carbon.reconstruction.worker import accelerator_runtime

    root = tmp_path / "accelerators"
    monkeypatch.setattr(accelerator_runtime, "HOST_ROOT", root)
    monkeypatch.setattr(remote_gpu_build, "_PINNED", {})
    root.mkdir(mode=0o700, parents=True)
    (root / remote_gpu_build.BOXES_DIR).mkdir(mode=0o700)
    values = root / "values.json"
    row = {"device_kind": "NVIDIA RTX A6000", "slots": 2, "memory": "shared"}
    values.write_text(
        json.dumps(
            {
                "schema": remote_gpu_build.VALUES_SCHEMA,
                "rows": {f"electric-motor-magnetics {version}": row},
            }
        )
    )
    return remote_gpu_build.offered_for(
        "electric-motor-magnetics", version, values=values
    )


def test_with_no_box_a_no_fallback_version_raises_and_motor_1_8_still_falls_back(
    tmp_path, monkeypatch
):
    from carbon.reconstruction.remote_lane import RemoteLaneDown

    with (
        _offer_for(tmp_path / "a", monkeypatch, "1.9"),
        pytest.raises(RemoteLaneDown) as raised,
    ):
        remote_gpu_build.no_machine()
    assert raised.value.private_diagnostic == b"remote_gpu_build_no_box"
    with _offer_for(tmp_path / "b", monkeypatch, "1.8"):
        assert remote_gpu_build.no_machine() is True
