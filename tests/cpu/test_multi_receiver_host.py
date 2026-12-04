"""N receivers on one door host (multi-exam M11): one shared host grading lock, read-back budgets.

Each door is one receiver per Challenge version (its own state, port and pack). What made N doors on one host unsafe
was the host lock: a door prepared without ``official_gpu_receipts`` held none, so N doors built and graded at once on
the same cores. ``grading_lock_dir`` names the one lock every door on the host takes (`direct_intake._WorkLock` and its
lanes). The Challenges here come from the registry's served versions; no family is named.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from carbon.challenge_validator import direct_receiver, receiver_setup, validator_host
from scripts.dev.miner_launchpad import installed

HOTKEY = "5GrwvaEF5zXb26Fz9rcQpDWS57CtERHpNehXCPcNoHGKutQY"
GIB = 1024**3


def _challenges(count):
    """Up to ``count`` served versions of different Challenges, in registry order."""
    return list(receiver_setup.current())[:count]


def _base(tmp_path):
    return {
        "schema": direct_receiver.SCHEMA,
        "root": str(tmp_path / "receiver"),
        "runner_profile": str(tmp_path / "profile.json"),
        "host": "127.0.0.1",
        "port": 8767,
        "receiver_hotkey": HOTKEY,
        "lifetime_seconds": 30,
        "measure_query": True,
    }


# -- the receiver's configuration ---------------------------------------------------------------------------------------


def test_a_configured_grading_lock_dir_is_the_doors_host_lock(tmp_path, monkeypatch):
    lock = tmp_path.resolve() / "grading"
    cfg = {**_base(tmp_path), "grading_lock_dir": str(lock)}
    monkeypatch.setattr(direct_receiver, "private_json", lambda _: cfg)
    assert direct_receiver.load_config(tmp_path / "config.json") == cfg
    assert direct_receiver.grading_lock_dir(cfg) == lock


def test_without_the_key_the_lock_is_beside_the_receipts_or_none(tmp_path):
    store = tmp_path.resolve() / "grading" / "gpu-receipts"
    cfg = {**_base(tmp_path), "official_gpu_receipts": str(store)}
    assert direct_receiver.grading_lock_dir(cfg) == store.parent
    assert direct_receiver.grading_lock_dir(_base(tmp_path)) is None


def test_a_lock_dir_beside_its_own_receipt_store_is_accepted(tmp_path, monkeypatch):
    lock = tmp_path.resolve() / "grading"
    cfg = {
        **_base(tmp_path),
        "grading_lock_dir": str(lock),
        "official_gpu_receipts": str(lock / "gpu-receipts"),
    }
    monkeypatch.setattr(direct_receiver, "private_json", lambda _: cfg)
    assert direct_receiver.load_config(tmp_path / "config.json") == cfg


@pytest.mark.parametrize("bad", ["relative/grading", None, 7])
def test_the_grading_lock_dir_is_an_exact_absolute_path(tmp_path, monkeypatch, bad):
    cfg = {**_base(tmp_path), "grading_lock_dir": bad}
    monkeypatch.setattr(direct_receiver, "private_json", lambda _: cfg)
    with pytest.raises(ValueError, match="grading lock directory"):
        direct_receiver.load_config(tmp_path / "config.json")


def test_a_lock_dir_apart_from_the_receipt_store_is_refused(tmp_path, monkeypatch):
    # the standing receipt worker yields to the lock beside its store: two lock directories would let it run beside a
    # round
    cfg = {
        **_base(tmp_path),
        "grading_lock_dir": str(tmp_path.resolve() / "grading"),
        "official_gpu_receipts": str(tmp_path.resolve() / "other" / "gpu-receipts"),
    }
    monkeypatch.setattr(direct_receiver, "private_json", lambda _: cfg)
    with pytest.raises(ValueError, match="receipt store"):
        direct_receiver.load_config(tmp_path / "config.json")


# -- prepare -------------------------------------------------------------------------------------------------------------


class _Checks:
    def compute(self, image, analysis):
        return {"implementation": {"revision": "r" * 40}, "images": ["a", "b"]}

    def network(self):
        return {"publisher_hotkey": HOTKEY, "context": {"netuid": 567}}, 4321


@pytest.fixture
def installed_state(tmp_path):
    state = tmp_path / "installed"
    state.mkdir(mode=0o700)
    manifests = []
    for name in ("worker.json", "analysis.json"):
        path = tmp_path / name
        path.write_text("{}")
        manifests.append(path)
    installed.write(
        state, image_manifest=manifests[0], analysis_image_manifest=manifests[1]
    )
    return state


@pytest.fixture
def faked(monkeypatch):
    from scripts.dev.miner_launchpad import runner

    monkeypatch.setattr(receiver_setup, "development_install", lambda *a, **k: True)
    monkeypatch.setattr(runner, "validated_profile", lambda profile: profile)
    monkeypatch.setattr(
        direct_receiver,
        "installed_source",
        lambda path: ({"revision": "r" * 40}, None, None, None),
    )


def _prepare(tmp_path, state, **extra):
    return receiver_setup.prepare(
        installed_state=state,
        receiver_state=tmp_path / "receiver-state",
        challenge=_challenges(1)[0],
        checks=_Checks(),
        hotkey=HOTKEY,
        **extra,
    )


def _written(tmp_path):
    path = tmp_path / "receiver-state" / "receiver" / receiver_setup.CONFIG_NAME
    return json.loads(path.read_bytes())


def test_prepare_records_the_hosts_grading_lock_dir(tmp_path, installed_state, faked):
    lock = tmp_path / "grading"
    lock.mkdir(mode=0o700)
    done = _prepare(tmp_path, installed_state, grading_lock_dir=lock)
    assert done["grading_lock_dir"] == str(lock)
    config = _written(tmp_path)
    assert config["grading_lock_dir"] == str(lock)
    assert direct_receiver.grading_lock_dir(config) == lock


def test_prepare_without_it_writes_no_lock_dir(tmp_path, installed_state, faked):
    done = _prepare(tmp_path, installed_state)
    assert done["grading_lock_dir"] is None
    assert "grading_lock_dir" not in _written(tmp_path)


@pytest.mark.parametrize("kind", ["relative", "missing", "symlink", "file", "open"])
def test_a_grading_lock_dir_is_an_existing_owner_only_directory(
    tmp_path, installed_state, faked, kind
):
    lock = tmp_path / "grading"
    if kind == "relative":
        lock = Path("grading")
    elif kind == "symlink":
        (tmp_path / "real").mkdir(mode=0o700)
        lock.symlink_to(tmp_path / "real")
    elif kind == "file":
        lock.write_text("x")
    elif kind == "open":
        lock.mkdir(mode=0o755)
        lock.chmod(0o755)
    with pytest.raises(receiver_setup.SetupRefused, match="grading_lock_dir_invalid"):
        _prepare(tmp_path, installed_state, grading_lock_dir=lock)
    assert not (tmp_path / "receiver-state").exists()


def test_with_a_receipt_store_the_lock_dir_must_be_its_directory(
    tmp_path, installed_state, faked
):
    lock = tmp_path / "grading"
    lock.mkdir(mode=0o700)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir(mode=0o700)
    with pytest.raises(
        receiver_setup.SetupRefused, match="grading_lock_dir_not_receipts_parent"
    ):
        _prepare(
            tmp_path,
            installed_state,
            grading_lock_dir=lock,
            official_gpu_receipts=elsewhere / "gpu-receipts",
        )
    done = _prepare(
        tmp_path,
        installed_state,
        grading_lock_dir=lock,
        official_gpu_receipts=lock / "gpu-receipts",
    )
    assert done["grading_lock_dir"] == str(lock)


# -- validator_host setup: one lock for every receiver ------------------------------------------------------------------


def test_setup_gives_every_receiver_one_owner_only_host_lock_dir(tmp_path):
    challenges = _challenges(3)
    state = tmp_path / "installed"
    state.mkdir(mode=0o700)
    packs = tmp_path / "packs"
    for challenge in challenges:
        (packs / f"{challenge['id']}-{challenge['version']}").mkdir(parents=True)
    prepared = []

    def prepare(**arguments):
        prepared.append(arguments)
        environment = arguments["receiver_state"] / "environment"
        environment.mkdir(parents=True)
        (environment / "miner-network.json").write_text(
            json.dumps({"context": {"network": "testnet", "netuid": 567}})
        )
        return {"status": "RECEIVER_PROFILE_READY"}

    validator_host.setup(
        installed_state=state,
        hotkey=HOTKEY,
        challenges=challenges,
        packs=packs,
        development=lambda _state: True,
        prepare=prepare,
        service=lambda receiver_state: {"unit": "u"},
    )
    locks = {arguments["grading_lock_dir"] for arguments in prepared}
    assert len(prepared) == len(challenges)
    assert locks == {state / "validator" / validator_host.GRADING_DIRECTORY}
    (lock,) = locks
    assert lock.is_dir() and lock.stat().st_mode & 0o777 == 0o700
    assert len({arguments["port"] for arguments in prepared}) == len(challenges)


# -- host-check --------------------------------------------------------------------------------------------------------


def _door(tmp_path, name, challenge, port, *, lock="shared", root=None):
    """A prepared receiver state with a closed private receiver.json (the receiver's own reader accepts it)."""
    from carbon.development_session.profile import canonical

    state = tmp_path / name
    config = state / "receiver" / receiver_setup.CONFIG_NAME
    config.parent.mkdir(parents=True, mode=0o700)
    value = {
        "schema": direct_receiver.SCHEMA,
        "root": str(root or (state / "receiver" / "state")),
        "runner_profile": str(state / "environment" / "runner-profile.json"),
        "receiver_hotkey": HOTKEY,
        "host": "127.0.0.1",
        "port": port,
        "lifetime_seconds": None,
        "measure_query": True,
        "challenge": challenge,
        "chain_network": {"network": "testnet"},
    }
    if lock is not None:
        value["grading_lock_dir"] = str(tmp_path / lock)
    raw = canonical(value)
    config.write_bytes(raw if isinstance(raw, bytes) else raw.encode())
    config.chmod(0o600)
    direct_receiver.load_config(config)
    return state


def _check(states, **extra):
    return validator_host.host_check(
        states,
        **{
            "memory_bytes": 1024 * GIB,
            "logical_cpus": 64,
            "host_root": Path("/nonexistent-carbon-host-root"),
            "disk_free": lambda path: 10 * GIB,
            **extra,
        },
    )


def _doors(tmp_path, overrides=None):
    """One door per served Challenge (up to 3), each its own port and state; ``overrides`` by door index."""
    challenges = _challenges(3)
    if len(challenges) < 2:
        pytest.skip("the registry serves fewer than two Challenges")
    doors = []
    for index, challenge in enumerate(challenges):
        extra = (overrides or {}).get(index, {})
        doors.append(_door(tmp_path, f"door{index}", challenge, 48780 + index, **extra))
    return doors


def test_n_doors_sharing_one_host_lock_are_ready_and_report_their_budgets(tmp_path):
    states = _doors(tmp_path)
    found = _check(states)
    assert found["status"] == "HOST_READY" and found["problems"] == []
    assert found["host"]["local_lanes"] == 1
    rows = found["receivers"]
    assert [row["receiver_state"] for row in rows] == [str(s) for s in states]
    assert {row["grading_lock_dir"] for row in rows} == {str(tmp_path / "shared")}
    budget = {"cpus", "memory_bytes", "scratch_bytes", "output_bytes"}
    for row in rows:
        assert set(row["worker"]) == budget
        assert row["worker"]["cpus"] >= 1 and row["worker"]["memory_bytes"] > 0
        assert row["disk_free_bytes"] == 10 * GIB
    # one host lock: one round at a time, so the concurrent memory is the largest worker's
    assert found["host"]["concurrent_worker_memory_bytes"] == max(
        row["worker"]["memory_bytes"] for row in rows
    )


def test_a_door_without_a_host_lock_beside_others_is_refused(tmp_path):
    found = _check(_doors(tmp_path, {1: {"lock": None}}))
    assert found["status"] == "HOST_REFUSED"
    assert "receiver_without_host_lock" in found["problems"]


def test_one_door_alone_needs_no_host_lock(tmp_path):
    challenge = _challenges(1)[0]
    found = _check([_door(tmp_path, "door0", challenge, 48780, lock=None)])
    assert found["status"] == "HOST_READY"


def test_doors_naming_different_lock_dirs_are_refused(tmp_path):
    found = _check(_doors(tmp_path, {1: {"lock": "other"}}))
    assert found["problems"] == ["grading_lock_dirs_differ"]


def test_a_shared_port_version_or_door_state_is_refused(tmp_path):
    challenge = _challenges(1)[0]
    shared_root = tmp_path / "one-state"
    states = [
        _door(tmp_path, "door0", challenge, 48780, root=shared_root),
        _door(tmp_path, "door1", challenge, 48780, root=shared_root),
    ]
    found = _check(states)
    assert found["status"] == "HOST_REFUSED"
    assert set(found["problems"]) == {
        "challenge_served_twice",
        "port_shared",
        "door_state_shared",
    }


def test_concurrent_worker_memory_above_the_host_is_refused(tmp_path):
    states = _doors(tmp_path)
    rows = _check(states)["receivers"]
    largest = max(row["worker"]["memory_bytes"] for row in rows)
    assert _check(states, memory_bytes=largest)["status"] == "HOST_READY"
    found = _check(states, memory_bytes=largest - 1)
    assert found["problems"] == ["host_memory_short"]


def test_two_listed_lanes_count_two_concurrent_workers(tmp_path, monkeypatch):
    states = _doors(tmp_path)
    monkeypatch.setattr(validator_host, "_host_lanes", lambda host_root: 2)
    found = _check(states)
    memory = sorted(
        (row["worker"]["memory_bytes"] for row in found["receivers"]), reverse=True
    )
    assert found["host"]["local_lanes"] == 2
    assert found["host"]["concurrent_worker_memory_bytes"] == sum(memory[:2])


def test_a_broken_host_execution_record_is_named(tmp_path, monkeypatch):
    monkeypatch.setattr(validator_host, "_host_lanes", lambda host_root: None)
    found = _check(_doors(tmp_path))
    assert found["problems"] == ["host_execution_record_invalid"]


def test_the_host_check_command_reads_the_named_states(tmp_path, monkeypatch, capsys):
    states = _doors(tmp_path)
    monkeypatch.setattr(validator_host, "_host_memory_bytes", lambda: 1024 * GIB)
    monkeypatch.setattr(validator_host, "_host_lanes", lambda host_root: 1)
    argv = ["host-check"]
    for state in states:
        argv += ["--receiver-state", str(state)]
    assert validator_host.main(argv) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["schema"] == validator_host.HOST_CHECK_SCHEMA
    assert len(shown["receivers"]) == len(states)
