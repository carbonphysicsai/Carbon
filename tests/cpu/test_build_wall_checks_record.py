"""A build or program wall stop keeps a private record of its wall checks (Lead, 6 Dec 2026: evidence only).

Motor rebuild A (6 Dec, fixed path) ran its whole 648 s from program start and was still labelled
carbon_build_wall_busy_host on a box seen idle: one of `_candidate_resource_stop`'s wall checks failed and nothing
recorded which. Claims:
1. the checks are read in their order up to the first that fails, exactly as the one ``and`` chain did, and the
   answer is the same with or without a record;
2. the record names the failing check, what the box clock read and the wall guard's own sample counts;
3. a stop that is not a wall stop records nothing;
4. the carrier retains it in the op's private files, small enough to keep, and charging is unchanged.
Fakes only: no docker, no box.
"""

from __future__ import annotations

import inspect
import time

from test_remote_wall_stop import OBSERVED, _Cli

from carbon.challenge_validator import host_quiet
from carbon.development_session import research_carrier as carrier
from carbon.reconstruction.worker.model import WorkerCode, WorkerFailure

ORDER = (
    "program_had_its_wall",
    "program_deadline_reached",
    "wall_stop_observable",
    "build_wall_quiet",
    "wall_counts",
)


def _stop(checks=None, *, diagnostic=b"stream command timed out", timeout=648):
    error = WorkerFailure(WorkerCode.RUNTIME, private_diagnostic=diagnostic)
    return carrier._candidate_resource_stop(
        _Cli(b"0.0"),
        error,
        container_name="carbon-d4-" + "1" * 24,
        launch_digest="sha256:" + "1" * 64,
        image_id="sha256:" + "2" * 64,
        program_started=time.monotonic() - timeout - 0.2,
        program_timeout=timeout,
        box_deadline=None,
        setup_seconds=95,
        memory_limit_bytes=16 * 1024**3,
        deadline=time.monotonic() + 1,
        observation=OBSERVED,
        full_wall_seconds=648,
        checks=checks,
    )


def _probe(samples, gpu):
    probe = host_quiet.Probe(
        lock_held=True,
        containers=lambda: 1,
        gpu=lambda: 0,
        seconds=5.0,
        require_samples=True,
    )
    probe.samples, probe.gpu_samples = list(samples), list(gpu)
    return probe


def _guard(probe):
    # the same shape as the build round's remote guard: a callable closing over its sampler
    return lambda: bool(
        probe.samples
        and all(s is not None and s <= 1 for s in probe.samples)
        and all(g == 0 for g in probe.gpu_samples)
    )


def test_a_quiet_observed_full_wall_stop_records_every_check_passed():
    checks = {}
    assert _stop(checks)[1] == carrier.CANDIDATE_WALL_LIMIT
    assert tuple(k for k in checks if k in ORDER) == ORDER
    assert all(checks[name] is True for name in ORDER)
    assert checks["observation_status"] == "OBSERVED"
    assert checks["box_program_read"] is False


def test_a_busy_guard_names_the_failing_check_and_its_samples_and_the_answer_is_unchanged():
    probe = _probe([1, 1, None, 2], [0, 0, 0, 0])
    token = carrier.BUILD_WALL_GUARD.set(_guard(probe))
    try:
        checks = {}
        assert _stop(checks) is None
        assert _stop() is None
    finally:
        carrier.BUILD_WALL_GUARD.reset(token)
    assert [k for k in ORDER if k in checks] == list(ORDER[:4])
    assert checks["build_wall_quiet"] is False
    # not read: the first failure ends the read, as before
    assert "wall_counts" not in checks
    assert checks["quiet_samples"] == {
        "samples": 4,
        "unknown_samples": 1,
        "max_worker_containers": 2,
        "gpu_samples": 4,
        "gpu_unknown_samples": 0,
        "max_foreign_gpu": 0,
        "require_samples": True,
    }


def test_a_program_that_had_less_than_its_wall_stops_at_the_first_check():
    checks = {}
    assert _stop(checks, timeout=600) is None
    assert checks["program_had_its_wall"] is False
    assert "program_deadline_reached" not in checks


def test_a_stop_that_is_not_a_wall_stop_records_nothing():
    checks = {}
    assert _stop(checks, diagnostic=b"exit=1\n") is None
    assert checks == {}


def test_guard_samples_reads_only_a_sampler_it_closes_over():
    assert carrier._guard_samples(None) is None
    assert carrier._guard_samples(lambda: True) is None


def test_the_carrier_retains_the_record_privately_and_small():
    assert carrier.BUILD_WALL_CHECKS_FILE in carrier._PRIVATE_PROGRAM_FILES
    source = "".join(inspect.getsource(carrier._run_locked).split())
    assert "checks=wall_checks," in source
    assert "_retain_fixed_program_evidence(operation,BUILD_WALL_CHECKS_FILE," in source
    # the largest record the carrier can write still fits the private file bound
    probe = _probe([None] * 400, [None] * 400)
    checks = {name: True for name in ORDER}
    checks.update(
        observation_status="OBSERVED",
        box_program_read=True,
        box_program_seconds=647.123456789,
        quiet_samples=carrier._guard_samples(_guard(probe)),
    )
    record = {
        "schema": carrier.BUILD_WALL_CHECKS_SCHEMA,
        "provenance": "DIRECT_GRAPH_PUBLIC_RECONSTRUCTION",
        "setup_seconds": 95.081,
        "program_seconds": 648.012,
        "program_timeout_seconds": 648,
        "published_wall_seconds": 648,
        "checks": checks,
        "outcome": carrier.CANDIDATE_WALL_LIMIT,
        "interpretation": "Observations only; the outcome and charging are unchanged.",
    }
    assert len(carrier.canonical(record)) <= 4096
