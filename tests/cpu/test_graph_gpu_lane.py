"""The validator's graph-route GPU lane (OWNER-GPU-REBUILD-RENTED-4090-01; GPU_REBUILD_RULINGS_20261026).

Claims: a graph rebuilds on the GPU only when the deployment holds a JAX GPU worker and a record of
ops the hardware class repeats bit for bit, and every op of THAT graph is in it - otherwise it
rebuilds on the CPU exactly as before; the record is checked for shape and for the allowlist it was
measured against; the grade stays on the CPU inference image while the build takes the GPU worker;
nothing about a deployment without a lane changes (its binding and its evidence are what they
were); a graph this module cannot read is a CPU rebuild, never a GPU one.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_battery_gpu_practice import gpu_image
from test_f08_f02_graph_adapters import (
    SERVED,
    _binding,
    _case,
    _image,
    _local_runner,
    _train,
    adapter,
    posix,
)

from carbon.development_session import (
    direct_graph_construction_worker as graph_worker,
)
from carbon.development_session import graph_gpu_lane as lane
from carbon.development_session.construction_recipe import RecipeRefused
from carbon.development_session.profile import canonical
from carbon.development_session.research_carrier import MINER_GPU
from carbon.development_session.research_tasks import DirectDevelopmentTasksV3
from carbon.level4 import allowlist as allowlist_module
from carbon.reconstruction import torch_profile

JAX = gpu_image("9")
TORCH = gpu_image("8", lock=torch_profile.GPU_LOCK_DIGEST)
KEY = SERVED[0]


def _envelope():
    _recipe, raw_manifest, files, staging = _case(KEY, {"steps": 4})
    return canonical(staging.envelope(raw_manifest, files))


def _record(**changes):
    value = {
        "schema": lane.SCHEMA,
        "allowlist_digest": "sha256:" + "1" * 64,
        "class_record_digest": "sha256:" + "2" * 64,
        "ops": ["dot_general", "tanh"],
    }
    value.update(changes)
    return json.dumps(value).encode()


# ---- the record ---------------------------------------------------------------------


def test_a_record_admits_exactly_its_ops_for_its_allowlist():
    assert lane.load_record(_record(), allowlist_digest="sha256:" + "1" * 64) == {
        "dot_general",
        "tanh",
    }


@pytest.mark.parametrize(
    "raw",
    [
        b"not json",
        _record(schema="other"),
        _record(ops=["tanh", "tanh"]),
        _record(ops=[1]),
        _record(ops="tanh"),
        _record(class_record_digest=5),
        _record(allowlist_digest="sha256:" + "9" * 64),
        json.dumps({"schema": lane.SCHEMA}).encode(),
    ],
)
def test_a_malformed_or_other_allowlist_record_admits_nothing(raw):
    with pytest.raises(lane.GpuOpsRecordInvalid):
        lane.load_record(raw, allowlist_digest="sha256:" + "1" * 64)


# ---- the choice of device -------------------------------------------------------------


def test_a_graph_whose_every_op_repeats_rebuilds_on_the_gpu():
    envelope = _envelope()
    ops = lane.submission_ops(envelope)
    assert ops and "dot_general" in ops
    assert lane.device_for(envelope, gpu_image=JAX, gpu_ops=ops) == MINER_GPU
    assert lane.device_for(envelope, gpu_image=JAX, gpu_ops=ops | {"extra"}) == (
        MINER_GPU
    )


def test_a_graph_s_own_ops_no_longer_gate_the_gpu():
    """OWNER-GPU-LANE-NO-OP-GATE-01 (17 Nov 2026): on a lane with a JAX GPU worker and its class's record, every
    readable graph rebuilds on the GPU, whatever ops it uses (was: one op missing from the record sent it to the CPU).
    """
    envelope = _envelope()
    ops = lane.submission_ops(envelope)
    for left_out in sorted(ops):
        assert (
            lane.device_for(envelope, gpu_image=JAX, gpu_ops=ops - {left_out})
            == MINER_GPU
        )
    assert (
        lane.device_for(envelope, gpu_image=JAX, gpu_ops=frozenset({"unrelated"}))
        == MINER_GPU
    )


@pytest.mark.parametrize(
    "image, ops",
    [(None, frozenset({"tanh"})), (JAX, frozenset()), (JAX, None), (TORCH, None)],
)
def test_without_a_jax_worker_and_a_record_it_is_the_cpu(image, ops):
    assert lane.device_for(_envelope(), gpu_image=image, gpu_ops=ops) is None


def test_a_pytorch_worker_is_not_a_graph_lane():
    ops = lane.submission_ops(_envelope())
    assert lane.device_for(_envelope(), gpu_image=TORCH, gpu_ops=ops) is None


@pytest.mark.parametrize(
    "envelope", [b"", b"{}", b"[1]", json.dumps({"schema": "x"}).encode()]
)
def test_a_graph_it_cannot_read_is_a_cpu_rebuild(envelope):
    assert lane.submission_ops(envelope) is None
    assert lane.device_for(envelope, gpu_image=JAX, gpu_ops=frozenset({"tanh"})) is None


# ---- the provider -------------------------------------------------------------------


def _provider(**changes):
    values = {
        "graph_gpu_image": JAX,
        "graph_gpu_ops": lane.submission_ops(_envelope()),
    }
    values.update(changes)
    return SimpleNamespace(**values)


def test_the_build_takes_the_gpu_worker_and_the_grade_stays_on_the_cpu_image():
    cpu = _image()
    device, arguments = DirectDevelopmentTasksV3._graph_lane(
        _provider(), _envelope(), cpu
    )
    assert device == MINER_GPU
    assert arguments == {
        "image": JAX,
        "accelerator": MINER_GPU,
        "inference_image": cpu,
        "inference_accelerator": None,
    }


def test_a_deployment_without_a_lane_calls_as_before():
    cpu = _image()
    provider = _provider(graph_gpu_image=None, graph_gpu_ops=None)
    assert DirectDevelopmentTasksV3._graph_lane(provider, _envelope(), cpu) == (
        None,
        {"image": cpu},
    )
    # a lane whose record lists none of the graph's ops: the GPU all the same (OWNER-GPU-LANE-NO-OP-GATE-01)
    device, _arguments = DirectDevelopmentTasksV3._graph_lane(
        _provider(graph_gpu_ops=frozenset({"tanh"})), _envelope(), cpu
    )
    assert device == MINER_GPU


def test_the_binding_names_the_lane_only_when_there_is_one():
    bound = DirectDevelopmentTasksV3._graph_gpu_binding(_provider())
    assert bound[:2] == ["GRAPH_GPU_LANE", JAX.image_id]
    assert bound[2].startswith("sha256:")
    other = DirectDevelopmentTasksV3._graph_gpu_binding(
        _provider(graph_gpu_ops=frozenset({"tanh"}))
    )
    assert other[2] != bound[2]
    assert (
        DirectDevelopmentTasksV3._graph_gpu_binding(
            _provider(graph_gpu_image=None, graph_gpu_ops=None)
        )
        == []
    )


@pytest.mark.parametrize(
    "extra",
    [
        {"graph_gpu_image": JAX},
        {"graph_gpu_ops": frozenset({"tanh"})},
        {"graph_gpu_image": TORCH, "graph_gpu_ops": frozenset({"tanh"})},
        {"graph_gpu_image": JAX, "graph_gpu_ops": frozenset()},
        {"graph_gpu_image": JAX, "graph_gpu_ops": {"tanh"}},
        {"graph_gpu_image": JAX, "graph_gpu_ops": frozenset({1})},
    ],
)
def test_a_half_or_wrong_lane_is_refused_before_anything_is_created(extra, tmp_path):
    with pytest.raises(ValueError, match="graph GPU lane"):
        DirectDevelopmentTasksV3(
            root=tmp_path / "t",
            requester="miner",
            ledger=None,
            owner="miner",
            discovery=None,
            inference_image=_image(),
            **extra,
        )
    assert not (tmp_path / "t").exists()


# ---- the worker: build and grade on different workers --------------------------------


def _run(tmp_path, **extra):
    import numpy as np

    recipe, raw_manifest, files, staging = _case(KEY, {"steps": 16})
    raw_train, inputs, _targets = _train(KEY)
    query = np.ascontiguousarray(inputs[:3])
    spec = adapter.SPECS[KEY]
    local = _local_runner()
    seen = []

    def runner(ledger, *, identity, **kwargs):
        seen.append(
            (
                kwargs["provenance"],
                kwargs["image"].image_id,
                kwargs.pop("accelerator", None),
            )
        )
        return local(ledger, identity=identity, **kwargs)

    from test_f08_f02_graph_adapters import PUBLIC

    graph_worker.reconstruct_and_infer_graph_public(
        SimpleNamespace(root=tmp_path),
        owner="test",
        identity="test",
        recipe=recipe,
        challenge_binding=_binding(KEY),
        limits_document=PUBLIC[KEY[0]].construction_limits_document(*KEY),
        source_envelope=canonical(staging.envelope(raw_manifest, files)),
        train=raw_train,
        inputs=query,
        expected_output_shape=(3, spec.outputs),
        allowlist_bytes=adapter.served_allowlist_bytes(*KEY),
        seed=0,
        runner=runner,
        adapter_id=spec.adapter_id,
        **extra,
    )
    return seen


@posix
def test_the_build_runs_on_the_gpu_worker_and_the_inference_on_the_cpu_image(tmp_path):
    cpu = _image()
    seen = _run(
        tmp_path,
        image=JAX,
        accelerator=MINER_GPU,
        inference_image=cpu,
        inference_accelerator=None,
    )
    assert seen == [
        (graph_worker.BUILD_PROVENANCE, JAX.image_id, MINER_GPU),
        (graph_worker.INFERENCE_PROVENANCE, cpu.image_id, None),
    ]


@posix
def test_a_call_without_a_split_is_what_it_was(tmp_path):
    cpu = _image()
    assert _run(tmp_path, image=cpu) == [
        (graph_worker.BUILD_PROVENANCE, cpu.image_id, None),
        (graph_worker.INFERENCE_PROVENANCE, cpu.image_id, None),
    ]


def test_an_inference_accelerator_without_its_image_is_refused(tmp_path):
    with pytest.raises(RecipeRefused):
        _run(
            tmp_path, image=JAX, accelerator=MINER_GPU, inference_accelerator=MINER_GPU
        )


# ---- the receiver's configuration ----------------------------------------------------


def _config(tmp_path, **extra):
    from test_direct_receiver import _config as base

    return {**base(tmp_path), **extra}


def test_the_lane_is_configured_with_both_its_worker_and_its_ops_or_neither(
    tmp_path, monkeypatch
):
    from carbon.challenge_validator import direct_receiver as receiver

    worker, ops = tmp_path / "jax-gpu.json", tmp_path / "ops.json"
    worker.write_text("{}")
    ops.write_text("{}")
    both = _config(
        tmp_path, graph_gpu_image_manifest=str(worker), graph_gpu_ops=str(ops)
    )
    monkeypatch.setattr(receiver, "private_json", lambda _: both)
    assert receiver.load_config(tmp_path / "c.json") == both
    for only in ("graph_gpu_image_manifest", "graph_gpu_ops"):
        half = {k: v for k, v in both.items() if k != only}
        monkeypatch.setattr(receiver, "private_json", lambda _, half=half: half)
        with pytest.raises(ValueError, match="needs both"):
            receiver.load_config(tmp_path / "c.json")
    missing = {**both, "graph_gpu_ops": str(tmp_path / "missing.json")}
    monkeypatch.setattr(receiver, "private_json", lambda _: missing)
    with pytest.raises(ValueError, match="graph gpu ops"):
        receiver.load_config(tmp_path / "c.json")


def _other_allowlist():
    # Whichever of v7/v8 the served version is NOT.
    served = adapter.served_allowlist_bytes(*KEY)
    for name in ("allowlist_v7.json", "allowlist_v8.json"):
        raw = Path(allowlist_module.__file__).with_name(name).read_bytes()
        if raw != served:
            return raw
    raise AssertionError("no other allowlist")


def _lane_setup(
    monkeypatch,
    tmp_path,
    *,
    image=JAX,
    eligible=True,
    allowlist=None,
    device_kind="NVIDIA GeForce RTX 4090",
    ops=("dot_general", "tanh"),
):
    from carbon.challenge_validator import direct_receiver as receiver
    from carbon.development_session import research_campaign
    from carbon.level4.allowlist import Allowlist
    from carbon.reconstruction.worker import docker_runtime

    allowlist_bytes = adapter.served_allowlist_bytes(*KEY)
    record = {
        "schema": lane.SCHEMA,
        "allowlist_digest": Allowlist(allowlist or allowlist_bytes).digest,
        "class_record_digest": "sha256:" + "2" * 64,
        "ops": list(ops),
    }
    monkeypatch.setattr(receiver, "private_json", lambda _: record)
    from carbon.development_session import research_carrier

    monkeypatch.setattr(
        research_carrier,
        "_gpu_device",
        lambda: SimpleNamespace(device_kind=device_kind, digest="sha256:" + "4" * 64),
    )
    monkeypatch.setattr(docker_runtime, "load_image_identity", lambda _path: image)
    monkeypatch.setattr(
        docker_runtime, "doctor", lambda **_: SimpleNamespace(eligible=eligible)
    )
    monkeypatch.setattr(research_campaign, "verify_current_worker", lambda *_: None)
    monkeypatch.setattr(
        research_campaign, "verify_direct_v13_worker", lambda *_a, **_k: None
    )
    cfg = {
        "graph_gpu_image_manifest": str(tmp_path / "w.json"),
        "graph_gpu_ops": str(tmp_path / "o.json"),
    }
    return receiver, cfg, allowlist_bytes


def test_a_configured_lane_yields_its_worker_ops_and_record_digest(
    tmp_path, monkeypatch
):
    receiver, cfg, allowlist_bytes = _lane_setup(monkeypatch, tmp_path)
    image, ops, record_digest, device = receiver.graph_gpu_lane(
        cfg, {}, allowlist_bytes, "testnet"
    )
    assert device.device_kind == "NVIDIA GeForce RTX 4090"
    assert image == JAX and ops == {"dot_general", "tanh"}
    assert record_digest.startswith("sha256:")


def test_no_lane_configured_is_no_lane(tmp_path, monkeypatch):
    receiver, _cfg, allowlist_bytes = _lane_setup(monkeypatch, tmp_path)
    assert receiver.graph_gpu_lane({}, {}, allowlist_bytes, "testnet") == (
        None,
        None,
        None,
        None,
    )


def test_a_wrong_worker_record_or_host_is_refused(tmp_path, monkeypatch):
    from carbon.challenge_validator.direct_receiver import ReceiverUnavailable

    receiver, cfg, allowlist_bytes = _lane_setup(monkeypatch, tmp_path, image=TORCH)
    with pytest.raises(ValueError, match="JAX GPU worker"):
        receiver.graph_gpu_lane(cfg, {}, allowlist_bytes, "testnet")
    receiver, cfg, allowlist_bytes = _lane_setup(monkeypatch, tmp_path, eligible=False)
    with pytest.raises(ReceiverUnavailable):
        receiver.graph_gpu_lane(cfg, {}, allowlist_bytes, "testnet")
    receiver, cfg, allowlist_bytes = _lane_setup(
        monkeypatch, tmp_path, allowlist=_other_allowlist()
    )
    with pytest.raises(lane.GpuOpsRecordInvalid):
        receiver.graph_gpu_lane(cfg, {}, allowlist_bytes, "testnet")
    receiver, cfg, _ = _lane_setup(monkeypatch, tmp_path)
    with pytest.raises(ValueError, match="graph-route version"):
        receiver.graph_gpu_lane(cfg, {}, None, "testnet")


def test_an_empty_ops_record_never_starts_the_lane(tmp_path, monkeypatch):
    """review-b D9 G8: an empty record would rebuild every graph on the CPU worker, whose wall stop is charged to the
    miner; the lane refuses at start instead."""
    receiver, cfg, allowlist_bytes = _lane_setup(monkeypatch, tmp_path, ops=())
    with pytest.raises(lane.GpuOpsRecordInvalid, match="graph_gpu_ops_empty"):
        receiver.graph_gpu_lane(cfg, {}, allowlist_bytes, "testnet")


# ---- the first-build shadow of a new GPU build box (Validator-2 (e)) ------------------------


class _Ledger:
    def __init__(self, states=None):
        self.states = states or {}
        self.root = Path("/nonexistent")

    def operation_state(self, identity, *, owner):
        return self.states.get(identity)


def _repeat_provider(ledger=None):
    provider = SimpleNamespace(
        graph_gpu_image=JAX,
        graph_gpu_ops=frozenset({"tanh"}),
        ledger=ledger or _Ledger(),
        owner="miner",
        _seed_for=lambda _task_value: 0,  # the official seed: a stand-in has no derived seed table
        discovery=SimpleNamespace(
            _material={
                "construction_limits_document": {
                    "reconstruction_resource_policy": {"build_wall_seconds_max": 321}
                },
                "train": b"train",
                "allowlist_bytes": b"allow",
            },
            graph_adapter_for=lambda _key: "adapter",
        ),
    )
    provider._probe_children = lambda task: DirectDevelopmentTasksV3._probe_children(
        provider, task
    )
    provider._reconcile_probes = (
        lambda task: DirectDevelopmentTasksV3._reconcile_probes(provider, task)
    )
    return provider


_NEW_BOX = SimpleNamespace(spec=SimpleNamespace(name="a100-new"))


def _check(provider, monkeypatch, builds):
    from carbon.development_session.research_carrier import PRECHARGED_TRIAL
    from carbon.reconstruction import remote_gpu_build

    calls = []

    def fake(ledger, **kwargs):
        calls.append((kwargs["identity"], kwargs["image"], kwargs["accelerator"]))
        assert PRECHARGED_TRIAL.get() is not None  # not a trial of the miner's
        # the shadow runs only on a proven box OTHER than the new one
        assert remote_gpu_build._SHADOW_OF.get() == "a100-new"
        outcome = builds[len(calls) - 1]
        if isinstance(outcome, BaseException):
            raise outcome
        return SimpleNamespace(state_digest=outcome)

    monkeypatch.setattr(graph_worker, "reconstruct_public_graph", fake)
    task = SimpleNamespace(value="direct-task")
    try:
        return (
            DirectDevelopmentTasksV3._graph_gpu_shadow(
                provider,
                task,
                SimpleNamespace(challenge_key="k"),
                object(),
                {"challenge_id": "c"},
                b"envelope",
                MINER_GPU,
                _NEW_BOX,
            ),
            calls,
        )
    finally:
        assert PRECHARGED_TRIAL.get() is None
        assert remote_gpu_build._SHADOW_OF.get() is None


def test_the_first_build_shadow_is_one_more_build_of_the_same_graph(monkeypatch):
    digest, calls = _check(_repeat_provider(), monkeypatch, ["sha256:a"])
    assert digest == "sha256:a"
    assert calls == [("direct-task~shadow", JAX, MINER_GPU)]


def test_a_shadow_that_fails_is_carbons_and_settles_what_it_held(monkeypatch):
    from carbon.development_session import research_carrier
    from carbon.reconstruction.remote_lane import RemoteLaneDown

    settled = []
    monkeypatch.setattr(
        research_carrier,
        "reconcile_worker",
        lambda ledger, *, owner, identity: settled.append(identity),
    )
    ledger = _Ledger({"direct-task~shadow": "RESERVED"})
    with pytest.raises(RemoteLaneDown) as raised:
        _check(_repeat_provider(ledger), monkeypatch, [RuntimeError("no device")])
    assert raised.value.private_diagnostic == b"remote_gpu_build_shadow_failed"
    assert settled == ["direct-task~shadow"]
    with pytest.raises(RemoteLaneDown) as raised:
        _check(_repeat_provider(), monkeypatch, [RemoteLaneDown(b"link")])
    assert raised.value.private_diagnostic == b"link"


def test_the_campaigns_own_limits_are_never_swallowed(monkeypatch):
    from carbon.development_session.research_ledger import (
        MINER_CEILING_REACHED,
        LedgerRefusal,
    )

    refusal = LedgerRefusal(
        "budget", code=MINER_CEILING_REACHED, dimension="elapsed_seconds"
    )
    with pytest.raises(LedgerRefusal):
        _check(_repeat_provider(), monkeypatch, [refusal])


def test_the_probe_identities_include_the_shadow():
    assert DirectDevelopmentTasksV3._probe_children(
        _repeat_provider(), SimpleNamespace(value="direct-task")
    ) == ("direct-task~gpu1", "direct-task~gpu2", "direct-task~shadow")


def test_there_are_no_probes_without_a_lane():
    provider = SimpleNamespace(graph_gpu_image=None)
    assert (
        DirectDevelopmentTasksV3._probe_children(
            provider, SimpleNamespace(value="direct-task")
        )
        == ()
    )


def test_a_device_class_without_the_owners_acceptance_never_starts_the_lane(
    tmp_path, monkeypatch
):
    from carbon.reconstruction.hardware_acceptance import DeviceClassNotAccepted

    receiver, cfg, allowlist_bytes = _lane_setup(
        monkeypatch, tmp_path, device_kind="NVIDIA H100 PCIe"
    )
    with pytest.raises(DeviceClassNotAccepted):
        receiver.graph_gpu_lane(cfg, {}, allowlist_bytes, "testnet")
    # An acceptance names its network: the testnet record admits no other.
    receiver, cfg, allowlist_bytes = _lane_setup(monkeypatch, tmp_path)
    with pytest.raises(DeviceClassNotAccepted):
        receiver.graph_gpu_lane(cfg, {}, allowlist_bytes, "mainnet")
    with pytest.raises(DeviceClassNotAccepted):
        receiver.graph_gpu_lane(cfg, {}, allowlist_bytes, None)


def test_a_box_pool_binds_its_class_and_the_receiver_starts_with_no_box(
    tmp_path, monkeypatch
):
    """On-demand boxes (owner, 17 Nov): the receiver binds the GPU build CLASS of the values row, needs no box (and no
    host GPU record) at start, and pins only the class."""
    from carbon.development_session import research_carrier
    from carbon.reconstruction import remote_gpu_build
    from carbon.reconstruction.worker import accelerator_runtime, docker_runtime

    receiver, cfg, allowlist_bytes = _lane_setup(monkeypatch, tmp_path)
    root = tmp_path / "host"
    (root / remote_gpu_build.BOXES_DIR).mkdir(mode=0o700, parents=True)
    monkeypatch.setattr(accelerator_runtime, "HOST_ROOT", root)
    monkeypatch.setattr(remote_gpu_build, "_PINNED", {})
    monkeypatch.setattr(
        research_carrier, "_gpu_device", lambda: pytest.fail("no box record needed")
    )
    monkeypatch.setattr(
        docker_runtime, "doctor", lambda **_: pytest.fail("no box is needed at start")
    )
    challenge = SimpleNamespace(challenge_id="electric-motor-magnetics", version="1.8")
    image, ops, _digest, device = receiver.graph_gpu_lane(
        cfg, {}, allowlist_bytes, "finney", challenge
    )
    assert image == JAX and ops == {"dot_general", "tanh"}
    assert device.door_binding() == {"kind": "NVIDIA A100-SXM4-40GB", "class": True}
    # the pinned class carries the values row's slot count (whatever the checked-in row says: 4 since 20 Nov 2026)
    slots = remote_gpu_build.values_row(challenge.challenge_id, challenge.version)[
        "slots"
    ]
    assert remote_gpu_build._PINNED[(challenge.challenge_id, challenge.version)] == (
        "NVIDIA A100-SXM4-40GB",
        slots,
        "shared",
        False,
    )
    # the class still needs the owner's hardware acceptance on the chain network
    from carbon.reconstruction.hardware_acceptance import DeviceClassNotAccepted

    with pytest.raises(DeviceClassNotAccepted):
        receiver.graph_gpu_lane(cfg, {}, allowlist_bytes, "nowhere", challenge)
    # no boxes directory: the door's own GPU, bound by its record as before
    (root / remote_gpu_build.BOXES_DIR).rmdir()
    monkeypatch.setattr(
        research_carrier,
        "_gpu_device",
        lambda: SimpleNamespace(
            device_kind="NVIDIA A100-SXM4-40GB", digest="sha256:" + "4" * 64
        ),
    )
    monkeypatch.setattr(
        docker_runtime, "doctor", lambda **_: SimpleNamespace(eligible=True)
    )
    *_, device = receiver.graph_gpu_lane(cfg, {}, allowlist_bytes, "finney", challenge)
    assert device.digest == "sha256:" + "4" * 64


def test_a_host_without_a_gpu_record_refuses_the_lane(tmp_path, monkeypatch):
    from carbon.development_session import research_carrier

    receiver, cfg, allowlist_bytes = _lane_setup(monkeypatch, tmp_path)

    def absent():
        raise ValueError("no GPU device record is installed on this host")

    monkeypatch.setattr(research_carrier, "_gpu_device", absent)
    with pytest.raises(ValueError, match="no GPU device record"):
        receiver.graph_gpu_lane(cfg, {}, allowlist_bytes, "testnet")


# ---- retention: the lane's evidence fields are known to the bank ------------------------


def test_the_banks_graph_evidence_check_knows_the_lane_fields():
    from carbon.challenge_validator import lean_recipe_retention as retention

    lane = SimpleNamespace(graph_gpu_image=JAX)
    plain = SimpleNamespace()
    ok = retention._graph_lane_evidence_ok
    # a receiver without a lane writes none of it
    assert ok(plain, {})
    assert not ok(plain, {"build_image_id": "x"}) and not ok(
        plain, {"gpu_lane_note": "x"}
    )
    # the GPU served: its own worker, no note
    gpu = {"build_device": "GPU", "build_image_id": JAX.image_id}
    assert ok(lane, gpu)
    assert not ok(plain, gpu)  # a receiver with no lane never wrote this
    assert not ok(lane, {**gpu, "build_image_id": "sha256:" + "0" * 64})
    assert not ok(lane, {**gpu, "gpu_lane_note": "graph_gpu_attempt_failed"})
    # the CPU served under a configured lane: a registered reason
    for note in retention.GRAPH_LANE_NOTES:
        named = (
            {"gpu_lane_ops": ["fft"]} if note == "graph_op_not_gpu_repeatable" else {}
        )
        assert ok(lane, {"build_device": "CPU", "gpu_lane_note": note, **named})
    assert not ok(lane, {"build_device": "CPU"})
    assert not ok(lane, {"build_device": "CPU", "gpu_lane_note": "anything"})
    assert not ok(
        lane, {"build_device": "TPU", "gpu_lane_note": "graph_gpu_attempt_failed"}
    )
    assert not ok(
        lane,
        {
            "build_device": "CPU",
            "build_image_id": JAX.image_id,
            "gpu_lane_note": "graph_gpu_attempt_failed",
        },
    )


def test_an_unknown_evidence_field_still_stops_the_bank():
    from carbon.challenge_validator import lean_recipe_retention as retention

    evidence = {"build_device": "GPU", "build_image_id": JAX.image_id, "surprise": 1}
    with pytest.raises(retention.RetentionUnavailable) as stopped:
        retention._collect_graph_artifacts(
            SimpleNamespace(graph_gpu_image=JAX), "task", None, evidence, None, None
        )
    assert "graph_worker_evidence_unavailable" in str(stopped.value)


# ---- the miner is told which ops forced the CPU --------------------------------------


def test_a_graph_s_ops_never_force_the_cpu_any_more():
    """OWNER-GPU-LANE-NO-OP-GATE-01: no new evidence names ops that forced the CPU."""
    envelope = _envelope()
    ops = lane.submission_ops(envelope)
    assert len(ops) >= 2
    for gpu_ops in (
        ops,
        ops | {"extra"},
        frozenset({"unrelated"}),
        ops - {min(ops)},
        frozenset(),
    ):
        assert lane.cpu_forced_ops(envelope, gpu_ops) is None
    assert lane.cpu_forced_ops(b"{}", ops) is None


def test_the_public_lane_facts_are_a_closed_allow_list():
    evidence = {
        "build_device": "CPU",
        "gpu_lane_note": lane.OPS_NOTE,
        "gpu_lane_ops": ["fft", "sort"],
        "build_receipt": {"secret": 1},
        "submission_digest": "sha256:" + "3" * 64,
        "build_image_id": "sha256:" + "4" * 64,
    }
    facts = lane.public_lane_facts(frozenset({"tanh", "dot_general"}), evidence)
    assert facts == {
        "gpu_ops": ["dot_general", "tanh"],
        "build_device": "CPU",
        "cpu_forced_ops": ["fft", "sort"],
        "notice": lane.FALLBACK_NOTICE,
    }
    assert "secret" not in json.dumps(facts) and "sha256" not in json.dumps(facts)
    # a GPU build, or a CPU fallback for another reason, names no ops and gives no notice
    for other in (
        {"build_device": "GPU", "build_image_id": "x"},
        {"build_device": "CPU", "gpu_lane_note": "graph_gpu_attempt_failed"},
    ):
        assert set(lane.public_lane_facts(frozenset({"tanh"}), other)) == {
            "gpu_ops",
            "build_device",
        }


def test_the_bank_accepts_the_ops_note_only_with_sorted_op_names():
    from carbon.challenge_validator import lean_recipe_retention as retention

    lane_provider = SimpleNamespace(graph_gpu_image=JAX)
    ok = retention._graph_lane_evidence_ok
    cpu = {"build_device": "CPU", "gpu_lane_note": lane.OPS_NOTE}
    assert ok(lane_provider, {**cpu, "gpu_lane_ops": ["fft", "sort"]})
    for bad in (
        cpu,
        {**cpu, "gpu_lane_ops": []},
        {**cpu, "gpu_lane_ops": ["sort", "fft"]},
        {**cpu, "gpu_lane_ops": ["fft", "fft"]},
        {**cpu, "gpu_lane_ops": [1]},
        {**cpu, "gpu_lane_ops": "fft"},
        {
            "build_device": "CPU",
            "gpu_lane_note": "graph_gpu_attempt_failed",
            "gpu_lane_ops": ["fft"],
        },
        {"gpu_lane_ops": ["fft"]},
    ):
        assert not ok(lane_provider, bad)


def _public_result(monkeypatch, lane_image, evidence):
    from carbon.development_session import research_tasks as tasks

    class View:
        state = tasks.DirectTaskStateV3.SUCCEEDED
        terminal_receipt = object()
        task_id = SimpleNamespace(value="t")

    monkeypatch.setattr(tasks, "DirectTaskViewV3", View)
    monkeypatch.setattr(tasks, "canonical_bytes", lambda value: b"r")
    provider = SimpleNamespace(
        graph_gpu_image=lane_image,
        graph_gpu_ops=frozenset({"tanh", "dot_general"}),
        _verified_success_evidence=lambda view: {
            "predictions_digest": "sha256:" + "5" * 64,
            "predictions": [[1.0]],
            **evidence,
        },
    )
    return DirectDevelopmentTasksV3.public_result(provider, View())


def test_a_graph_practice_result_names_the_ops_that_forced_the_cpu(monkeypatch):
    forced = {
        "build_device": "CPU",
        "gpu_lane_note": lane.OPS_NOTE,
        "gpu_lane_ops": ["fft"],
        "build_receipt": {"private": True},
    }
    result = _public_result(monkeypatch, JAX, forced)
    assert result["gpu_lane"] == {
        "gpu_ops": ["dot_general", "tanh"],
        "build_device": "CPU",
        "cpu_forced_ops": ["fft"],
        "notice": lane.FALLBACK_NOTICE,
    }
    assert "private" not in json.dumps(result)
    assert set(result) == {
        "schema",
        "task_id",
        "receipt_digest",
        "predictions_digest",
        "predictions",
        "official_eligible",
        "gpu_lane",
    }


def test_a_result_without_a_lane_or_lane_evidence_is_what_it_was(monkeypatch):
    for image, evidence in ((None, {"build_device": "CPU"}), (JAX, {})):
        assert "gpu_lane" not in _public_result(monkeypatch, image, evidence)


def test_custody_reads_the_lane_fields_exactly_as_retention_does():
    """116, 17 Nov: every grade failed because custody (public_unbound_custody) refused the CPU note
    'graph_op_not_gpu_repeatable' and its gpu_lane_ops, which research_tasks writes and retention accepts. Custody now
    accepts and refuses exactly what retention does."""
    import importlib.util
    from pathlib import Path

    from carbon.challenge_validator import lean_recipe_retention as retention

    path = (
        Path(__file__).resolve().parents[2]
        / "scripts"
        / "dev"
        / "score_lab"
        / "public_unbound_custody.py"
    )
    spec = importlib.util.spec_from_file_location("public_unbound_custody_t", path)
    custody = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(custody)

    def custody_ok(worker):
        try:
            custody._graph_worker_lane_fields(worker)
        except custody.CustodyRefused:
            return False
        return True

    provider = SimpleNamespace(graph_gpu_image=JAX)
    cpu_ops = {"build_device": "CPU", "gpu_lane_note": lane.OPS_NOTE}
    cases = [
        {},
        {"build_device": "GPU", "build_image_id": JAX.image_id},
        {"build_device": "CPU", "gpu_lane_note": "graph_gpu_rebuild_not_repeatable"},
        {"build_device": "CPU", "gpu_lane_note": "graph_gpu_attempt_failed"},
        {
            **cpu_ops,
            "gpu_lane_ops": ["dot_general", "fft"],
        },  # what research_tasks writes (the live failure)
        cpu_ops,  # the ops note without its ops
        {**cpu_ops, "gpu_lane_ops": []},
        {**cpu_ops, "gpu_lane_ops": ["fft", "dot_general"]},
        {**cpu_ops, "gpu_lane_ops": ["fft", "fft"]},
        {**cpu_ops, "gpu_lane_ops": [1]},
        {
            "build_device": "CPU",
            "gpu_lane_note": "graph_gpu_attempt_failed",
            "gpu_lane_ops": ["fft"],
        },  # a stray gpu_lane_ops
        {"gpu_lane_ops": ["fft"]},
        {"build_device": "CPU"},
        {"build_device": "CPU", "gpu_lane_note": "anything"},
        {"build_device": "TPU", "gpu_lane_note": "graph_gpu_attempt_failed"},
        {
            "build_device": "GPU",
            "build_image_id": JAX.image_id,
            "gpu_lane_note": "graph_gpu_attempt_failed",
        },
        {
            "build_device": "CPU",
            "build_image_id": JAX.image_id,
            "gpu_lane_note": "graph_gpu_attempt_failed",
        },
    ]
    for case in cases:
        assert custody_ok(case) == retention._graph_lane_evidence_ok(
            provider, case
        ), case
    # and the fields custody binds for the live case are exactly the ones present
    live = {**cpu_ops, "gpu_lane_ops": ["dot_general", "fft"]}
    assert custody._graph_worker_lane_fields(live) == set(live)


# ---- OWNER (17 Nov 2026): one GPU build per task, no per-task repeat check -----------------------------------------


def test_the_served_task_no_longer_runs_the_gpu_repeat_check():
    """The served path calls `_graph_gpu_repeats` nowhere: one GPU build per task on the lane."""
    import inspect

    source = inspect.getsource(DirectDevelopmentTasksV3._run_queued_task)
    assert "_graph_gpu_repeats(" not in source
    assert "_gpu_build_failure_is_carbons(exc)" in source


def test_a_pool_with_no_box_up_sends_the_graph_to_the_cpu():
    """Zero boxes: the served path drops the GPU device before the build (`remote_gpu_build.no_machine`), so the
    graph builds on the CPU image with no lane fields, exactly as a door with no lane.
    """
    import inspect

    source = inspect.getsource(DirectDevelopmentTasksV3._run_queued_task)
    choose = source.index("self._graph_lane(source_envelope, image)")
    fallback = source.index("remote_gpu_build.no_machine()")
    build = source.index("reconstruct_and_infer_graph_public(")
    assert choose < fallback < build
    assert 'graph_gpu, graph_lane = None, {"image": image}' in source


def test_a_settled_build_replays_on_its_device_and_an_unproven_box_s_failure_is_carbons():
    """A build the ledger settled keeps the device it ran on (no CPU fallback flip), and a miner-looking failure or a
    graph decision after a build on a never-proven box is Carbon's (`RemoteLaneDown`), never charged.
    """
    import inspect

    source = inspect.getsource(DirectDevelopmentTasksV3._run_queued_task)
    assert "self._settled_build_on_gpu(task_id)" in source
    assert "settled_gpu is False or (" in source
    assert "except (CandidateBuildRefused, MinerProgramFailure) as error:" in source
    assert b"remote_gpu_build_unproven_box_build_failed".decode() in source
    assert b"remote_gpu_build_unproven_box_decision".decode() in source


def test_the_settled_device_is_read_from_the_build_intent(tmp_path):
    from types import SimpleNamespace

    from carbon.development_session.bundle_construction_worker import (
        direct_child_identity,
    )

    build = direct_child_identity("task-1", "build")
    states = {}

    class _Ledger:
        root = tmp_path

        def operation_state(self, identity, *, owner):
            return states.get(identity)

    provider = SimpleNamespace(ledger=_Ledger(), owner="o")
    task = SimpleNamespace(value="task-1")
    call = DirectDevelopmentTasksV3._settled_build_on_gpu
    assert call(provider, task) is None  # not settled
    states[build] = "SUCCEEDED"
    assert call(provider, task) is None  # no intent
    (tmp_path / "operation-a").mkdir()
    intent = {"owner": "o", "identity": build, "request": {"image": "sha256:x"}}
    (tmp_path / "operation-a" / "intent.json").write_text(json.dumps(intent))
    assert call(provider, task) is False
    intent["request"]["accelerator"] = {"kind": "VALIDATOR_OWN_GPU"}
    (tmp_path / "operation-a" / "intent.json").write_text(json.dumps(intent))
    assert call(provider, task) is True


def _miner_failure(observation, code="RUNTIME"):
    from carbon.development_session.research_carrier import (
        MINER_FAILURE_SCHEMA,
        MinerProgramFailure,
    )
    from carbon.reconstruction.worker.model import WorkerCode

    return MinerProgramFailure(
        {
            "schema": MINER_FAILURE_SCHEMA,
            "failure_code": WorkerCode[code].value,
            "observation": observation,
        }
    )


def test_a_gpu_build_failure_is_carbons_unless_it_is_device_independent():
    from carbon.development_session.build_refusal import CandidateBuildRefused
    from carbon.development_session.research_carrier import (
        CANDIDATE_MEMORY_LIMIT,
        CANDIDATE_WALL_LIMIT,
    )
    from carbon.development_session.research_tasks import _gpu_build_failure_is_carbons

    # the GPU may have caused these: Carbon's (FAILED_INFRA, never charged)
    assert _gpu_build_failure_is_carbons(RuntimeError("xla compile failed"))
    assert _gpu_build_failure_is_carbons(_miner_failure("CONTAINER_EXITED_NONZERO"))
    assert _gpu_build_failure_is_carbons(ValueError("non-finite"))
    # device-independent outcomes stay the candidate's
    assert not _gpu_build_failure_is_carbons(CandidateBuildRefused("x", None))
    assert not _gpu_build_failure_is_carbons(
        _miner_failure(CANDIDATE_WALL_LIMIT, "DEADLINE")
    )
    assert not _gpu_build_failure_is_carbons(_miner_failure(CANDIDATE_MEMORY_LIMIT))
