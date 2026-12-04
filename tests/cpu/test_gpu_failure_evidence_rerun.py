"""Owner GPU-FAILURE-EVIDENCE-RERUN (30 Nov 2026; fee review finding 1, door-code triage, Lead 16621).

A GPU build failure other than the wall or the memory limit gets ONE re-run on a healthy box; the same failure again is
the candidate's (REFUSED, fee kept, no credit: the build child is FAILED_MINER and the task REFUSED with
candidate_program_failed, so the fee's proof holds), anything else stays Carbon's (FAILED_INFRA) as before. A device
out-of-memory from the worker's own error is the candidate's memory limit; on a GPU another build shares it takes the
re-run first (registry-a 16629). Fixture doubles; nothing runs a build.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from carbon.development_session import direct_graph_construction_worker as dgcw
from carbon.development_session import research_carrier as carrier
from carbon.development_session import research_tasks as rt
from carbon.reconstruction import remote_gpu_build
from carbon.reconstruction.remote_lane import RemoteLaneDown
from carbon.reconstruction.worker.model import WorkerCode, WorkerFailure

NONZERO = "WORKER_PROGRAM_EXITED_NONZERO"


def _failure(observation=NONZERO, code=WorkerCode.RUNTIME, limit=None, replayed=False):
    failure = carrier.MinerProgramFailure(
        {
            "schema": carrier.MINER_FAILURE_SCHEMA,
            "failure_code": code.value,
            "observation": observation,
            **({} if limit is None else {"limit": limit}),
        }
    )
    failure.replayed = replayed
    return failure


DEVICE_SHARED = {"kind": "device_memory", "shared": True}
DEVICE_ALONE = {"kind": "device_memory", "shared": False}


def test_whose_failure_before_and_after_the_rerun():
    carbons = rt._gpu_build_failure_is_carbons
    memory, wall = carrier.CANDIDATE_MEMORY_LIMIT, carrier.CANDIDATE_WALL_LIMIT
    assert carbons(_failure()) is True
    assert carbons(_failure(wall)) is False
    assert carbons(_failure(memory)) is False
    # a device out-of-memory: the candidate's on an unshared GPU, Carbon's on a shared one until the re-run repeats it
    assert carbons(_failure(memory, limit=DEVICE_ALONE)) is False
    shared = _failure(memory, limit=DEVICE_SHARED)
    assert carbons(shared) is True
    repeated = _failure()
    repeated.gpu_failure_repeated = True
    assert carbons(repeated) is False
    shared.gpu_failure_repeated = True
    assert carbons(shared) is False


def test_which_failures_take_the_rerun():
    due = rt._evidence_rerun_due
    memory, wall = carrier.CANDIDATE_MEMORY_LIMIT, carrier.CANDIDATE_WALL_LIMIT
    assert due(_failure()) is True
    assert due(_failure(memory, limit=DEVICE_SHARED)) is True
    assert not due(_failure(wall))
    assert not due(_failure(memory, limit=DEVICE_ALONE))
    assert not due(_failure(replayed=True))  # a replay is no new observation
    assert not due(RemoteLaneDown(b"down"))


def _tasks():
    material = {
        "construction_limits_document": {
            "reconstruction_resource_policy": {"build_wall_seconds_max": 648}
        },
        "train": object(),
        "allowlist_bytes": b"",
    }
    probes = []
    return SimpleNamespace(
        ledger=object(),
        owner="5Owner",
        graph_gpu_image="sha256:" + "1" * 64,
        discovery=SimpleNamespace(
            _material=material, graph_adapter_for=lambda key: "v2"
        ),
        _seed_for=lambda task: 7,
        _reconcile_probes=probes.append,
        probes=probes,
    )


def _rerun(monkeypatch, outcome, first=None):
    seen = {}

    def build(ledger, **kwargs):
        seen.update(kwargs)
        if isinstance(outcome, BaseException):
            raise outcome
        return SimpleNamespace(state_digest="sha256:" + "2" * 64)

    monkeypatch.setattr(dgcw, "reconstruct_public_graph", build)
    tasks = _tasks()
    repeated = rt.DirectDevelopmentTasksV3._gpu_evidence_rerun(
        tasks,
        SimpleNamespace(value="rtsk_x"),
        SimpleNamespace(challenge_key="key"),
        recipe={},
        binding={},
        source_envelope={},
        device="cuda:0",
        failure=_failure() if first is None else first,
    )
    return repeated, seen, tasks


def test_the_same_failure_again_is_the_candidates(monkeypatch):
    repeated, seen, _ = _rerun(monkeypatch, _failure())
    assert repeated is True
    # its own isolated child, always asked of a healthy box
    assert seen["identity"] == "rtsk_x" + remote_gpu_build.EVIDENCE_SUFFIX
    assert remote_gpu_build._healthy_only(seen["identity"]) is True
    # a shared GPU's out-of-memory, again on the re-run that holds its box alone: the candidate's
    shared = _failure(carrier.CANDIDATE_MEMORY_LIMIT, limit=DEVICE_SHARED)
    alone = _failure(carrier.CANDIDATE_MEMORY_LIMIT, limit=DEVICE_ALONE)
    assert _rerun(monkeypatch, alone, shared)[0] is True


def test_a_shared_oom_repeated_beside_a_neighbour_stays_carbons(monkeypatch):
    """door-code 16642: a neighbour's out-of-memory twice is never the candidate's."""
    shared = _failure(carrier.CANDIDATE_MEMORY_LIMIT, limit=DEVICE_SHARED)
    again = _failure(carrier.CANDIDATE_MEMORY_LIMIT, limit=DEVICE_SHARED)
    assert _rerun(monkeypatch, again, shared)[0] is False


def test_the_rerun_holds_an_idle_box_alone_and_reads_shared_from_the_live_count(
    tmp_path, monkeypatch
):
    from contextlib import ExitStack

    lane = SimpleNamespace(lane_dir=str(tmp_path / "box"), slots=2)
    monkeypatch.setattr(remote_gpu_build, "_admit", lambda offer, lane: True)
    monkeypatch.setattr(remote_gpu_build, "_ensure_box_files", lambda lane: None)
    assert remote_gpu_build._solo("rtsk_x" + remote_gpu_build.EVIDENCE_SUFFIX)
    assert not remote_gpu_build._solo("rtsk_x" + remote_gpu_build.SHADOW_SUFFIX)
    with ExitStack() as held:
        binding = remote_gpu_build._try_lane_solo(None, lane, held=held)
        assert binding is not None
        # every slot is taken: no neighbour can start beside it
        assert remote_gpu_build._try_slot(lane) is None
        assert remote_gpu_build._live_count(lane) == 2
        # the solo op shares nothing; an ordinary op on the same box would read the live count
        token = remote_gpu_build._SOLO.set(True)
        try:
            assert remote_gpu_build.shared_now(binding) is False
        finally:
            remote_gpu_build._SOLO.reset(token)
        assert remote_gpu_build.shared_now(binding) is True
    # a box with one slot busy is never taken alone
    with ExitStack() as other, ExitStack() as held:
        _slot, fd = remote_gpu_build._try_slot(lane)
        other.callback(remote_gpu_build._unlock, fd)
        assert remote_gpu_build._try_lane_solo(None, lane, held=held) is None
        # one build alone on the box: not shared
        assert remote_gpu_build.shared_now(SimpleNamespace(lane=lane)) is False


def test_the_rerun_waits_one_bound_for_a_box_that_never_idles(tmp_path, monkeypatch):
    """door-code 16647: live builds never extend the evidence re-run's wait; expiry is no evidence (Carbon's)."""
    import time
    from contextlib import ExitStack

    lane = SimpleNamespace(
        lane_dir=str(tmp_path / "box"), slots=2, spec=SimpleNamespace(name="box")
    )
    monkeypatch.setattr(remote_gpu_build, "_candidates", lambda offer, shadow: [lane])
    monkeypatch.setattr(remote_gpu_build, "_admit", lambda offer, lane: True)
    monkeypatch.setattr(remote_gpu_build, "_ensure_box_files", lambda lane: None)
    waits = []

    def pause(seconds):
        waits.append(seconds)
        assert len(waits) < 200, "the solo wait was extended"
        time.sleep(0.005)

    with ExitStack() as busy, ExitStack() as held:
        _slot, fd = remote_gpu_build._try_slot(lane)  # a build that never ends
        busy.callback(remote_gpu_build._unlock, fd)
        with pytest.raises(RemoteLaneDown) as caught:
            remote_gpu_build._take(
                SimpleNamespace(fixed=None),
                "rtsk_x" + remote_gpu_build.EVIDENCE_SUFFIX,
                held=held,
                check=None,
                pause=pause,
                poll=0.005,
                deadline=time.monotonic() + 0.05,
            )
    # Carbon's (UNAVAILABLE), its reason in the private diagnostic (the message is the generic worker failure)
    assert caught.value.private_diagnostic == b"remote_gpu_build_no_idle_box"
    assert waits  # it waited, then gave up


@pytest.mark.parametrize(
    "outcome",
    [
        None,  # it builds
        "other",  # another typed failure
        RemoteLaneDown(b"remote_gpu_build_unhealthy_after_failure"),  # Carbon's
        "replay",
    ],
)
def test_anything_else_stays_carbons(monkeypatch, outcome):
    if outcome == "other":
        outcome = _failure(code=WorkerCode.OUTPUT, observation="OUTPUT_REFUSED")
    elif outcome == "replay":
        outcome = _failure(replayed=True)
    repeated, _seen, tasks = _rerun(monkeypatch, outcome)
    assert repeated is False
    # a failure of Carbon's settles the re-run's reservation (`_reconcile_probes`)
    assert len(tasks.probes) == (1 if isinstance(outcome, RemoteLaneDown) else 0)


def _stop(diagnostic, *, accelerated):
    return carrier._candidate_resource_stop(
        None,
        WorkerFailure(WorkerCode.RUNTIME, private_diagnostic=diagnostic),
        container_name="c",
        launch_digest="d",
        image_id="i",
        program_started=0.0,
        program_timeout=648,
        setup_seconds=1,
        memory_limit_bytes=1 << 30,
        deadline=0.0,
        observation={"status": "UNAVAILABLE"},
        accelerated=accelerated,
    )


def test_a_device_out_of_memory_is_the_candidates_memory_limit():
    error = b"jaxlib.xla_extension.XlaRuntimeError: RESOURCE_EXHAUSTED: Out of memory"
    code, observation, limit = _stop(error, accelerated=True)
    assert (code, observation) == (WorkerCode.RUNTIME, carrier.CANDIDATE_MEMORY_LIMIT)
    assert limit == DEVICE_ALONE  # no shared GPU binding in this process
    # not on a CPU run, and not without the device's own error
    assert _stop(error, accelerated=False) is None
    assert _stop(b"Segmentation fault", accelerated=True) is None


@pytest.mark.parametrize(
    "text",
    [
        b"torch.OutOfMemoryError: CUDA Out of memory",
        b"MemoryError",
        b"Cannot allocate memory",
    ],
)
def test_any_memory_text_beside_a_live_neighbour_takes_the_one_solo_rerun(
    monkeypatch, text
):
    """External fee review v2 B (door-code 17579): a GPU run's memory text other than XLA's own, on a GPU another build
    runs on NOW, is the typed shared device_memory stop: it takes the ONE solo evidence re-run (same failure alone =
    the candidate's), never Carbon's evidence at once. With no neighbour live it is as before (no typed stop here).
    """
    monkeypatch.setattr(remote_gpu_build, "shared_now", lambda binding=None: True)
    code, observation, limit = _stop(text, accelerated=True)
    assert (code, observation, limit) == (
        WorkerCode.RUNTIME,
        carrier.CANDIDATE_MEMORY_LIMIT,
        DEVICE_SHARED,
    )
    assert rt._evidence_rerun_due(_failure(carrier.CANDIDATE_MEMORY_LIMIT, limit=limit))
    assert rt._gpu_build_failure_is_carbons(
        _failure(carrier.CANDIDATE_MEMORY_LIMIT, limit=limit)
    )
    monkeypatch.setattr(remote_gpu_build, "shared_now", lambda binding=None: False)
    assert _stop(text, accelerated=True) is None
    assert _stop(text, accelerated=False) is None


def test_the_shared_rerun_repeating_alone_is_refused_with_no_credit(monkeypatch):
    """The solo re-run of a shared non-XLA memory failure that fails the same way alone: the candidate's."""
    shared = _failure(carrier.CANDIDATE_MEMORY_LIMIT, limit=DEVICE_SHARED)
    alone = _failure(carrier.CANDIDATE_MEMORY_LIMIT, limit=DEVICE_ALONE)
    repeated, _seen, _tasks = _rerun(monkeypatch, alone, shared)
    assert repeated is True
    shared.gpu_failure_repeated = repeated
    assert rt._gpu_build_failure_is_carbons(shared) is False
