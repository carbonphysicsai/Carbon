"""scripts/dev/rehearsal_door.py: the pure parts of the landed rehearsal door (G2). Nothing here starts a door, a
chain or a process: the localnet env, the inputs document, the refusal code and a stop with no receiver.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "rehearsal_door", ROOT / "scripts/dev/rehearsal_door.py"
)
rd = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(rd)

GENESIS = "0x" + "4c" * 32


def _env_file(tmp_path, **changes):
    values = {
        "CARBON_CHAIN_NETWORK": "localnet",
        "CARBON_LOCALNET_GENESIS": GENESIS,
        "CARBON_LOCALNET_ENDPOINT": "ws://127.0.0.1:19944",
        "CARBON_REHEARSAL_RECEIVER_HOTKEY": "5" + "A" * 47,
        "CARBON_EXTRA": "ignored",
    }
    values.update(changes)
    lines = ["# k1", *(f"export {k}='{v}'" for k, v in values.items() if v is not None)]
    (tmp_path / "k1-chain.env").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return tmp_path


def test_chain_env_keeps_only_the_four_localnet_keys(tmp_path):
    env = rd.chain_env(_env_file(tmp_path))
    assert set(env) == set(rd.K1_KEYS)
    assert env["CARBON_LOCALNET_GENESIS"] == GENESIS


@pytest.mark.parametrize(
    "changes, code",
    [
        ({"CARBON_CHAIN_NETWORK": "finney"}, "k1_env_not_localnet"),
        ({"CARBON_CHAIN_NETWORK": "testnet"}, "k1_env_not_localnet"),
        ({"CARBON_LOCALNET_GENESIS": None}, "k1_env_incomplete"),
        ({"CARBON_REHEARSAL_RECEIVER_HOTKEY": ""}, "k1_env_incomplete"),
    ],
)
def test_chain_env_refuses_another_chain_or_a_missing_key(tmp_path, changes, code):
    with pytest.raises(rd.RehearsalRefused) as refused:
        rd.chain_env(_env_file(tmp_path, **changes))
    assert refused.value.code == code


def _inputs(tmp_path, **changes):
    body = {
        "challenge": ["some-family", "0.1"],
        "checkout": "/srv/co",
        "installed_state": "/srv/state",
        "k1_run": "/srv/k1",
        "copy_file": "/srv/copy.json",
        "producer_public_key": "ab" * 32,
        "speed_key_file": None,
    }
    body.update(changes)
    path = tmp_path / "inputs.json"
    path.write_text(json.dumps(body), encoding="utf-8")
    return path


def test_read_inputs_takes_a_complete_document(tmp_path):
    assert rd.read_inputs(_inputs(tmp_path))["challenge"] == ["some-family", "0.1"]
    assert (
        rd.read_inputs(_inputs(tmp_path, speed_key_file="/srv/k"))["speed_key_file"]
        == "/srv/k"
    )


@pytest.mark.parametrize(
    "changes, code",
    [
        ({"challenge": ["only-one"]}, "inputs_challenge"),
        ({"challenge": ["x", ""]}, "inputs_challenge"),
        ({"checkout": "relative/co"}, "inputs_path"),
        ({"copy_file": 7}, "inputs_path"),
        ({"speed_key_file": "relative.key"}, "inputs_path"),
        ({"extra": 1}, "inputs_keys"),
    ],
)
def test_read_inputs_refuses_a_bad_document(tmp_path, changes, code):
    with pytest.raises(rd.RehearsalRefused) as refused:
        rd.read_inputs(_inputs(tmp_path, **changes))
    assert refused.value.code == code


def test_typed_reads_the_refused_key_then_a_code_line():
    assert rd.typed(
        'noise\n{"refused": "localnet_requires_staging_root", "next": "x"}\n'
    ) == ("localnet_requires_staging_root")
    assert rd.typed("Traceback\nterms_text_mismatch: absent\n") == "terms_text_mismatch"
    assert rd.typed("") == "no_output"


def test_stop_without_a_receiver_is_recorded_once(tmp_path):
    (tmp_path / "door").mkdir()
    first = rd.stop(tmp_path)
    assert first["stop"] == "no_receiver"
    assert rd.stop(tmp_path)["stopped"] == first["stopped"]


def test_no_owner_valued_door_key_is_ever_written():
    source = (ROOT / "scripts/dev/rehearsal_door.py").read_text(encoding="utf-8")
    assert "--staging" in source
    for key in rd.OWNER_KEYS:
        assert f'cfg["{key}"]' not in source


def test_a_caller_layout_moves_the_dir_and_the_result_file(tmp_path, monkeypatch):
    """case-procs 2b reads out/s6/RESULT_S6.json: the two module names move both, nothing else changes."""
    monkeypatch.setattr(rd, "DOOR_DIR", "s6")
    monkeypatch.setattr(rd, "RESULT_NAME", "RESULT_S6.json")
    (tmp_path / "s6").mkdir()
    rd.stop(tmp_path)
    body = json.loads((tmp_path / "s6" / "RESULT_S6.json").read_text(encoding="utf-8"))
    assert body["stop"] == "no_receiver"
    assert not (tmp_path / "door").exists()


def test_the_menu_draw_key_is_a_scratch_0600_file_checked_by_load_config():
    """C4 run 9: the row-check key comes from receiver.json menu_draw; the rehearsal writes a scratch key, 0600, and the
    child writes the section once and runs the door's load_config on it."""
    source = (ROOT / "scripts/dev/rehearsal_door.py").read_text(encoding="utf-8")
    assert '"scratch-kcrown.key"' in source and "0o600" in source
    compile(rd._MENU_CHILD, "menu_child", "exec")
    assert 'cfg["menu_draw"] = {"key_file": key_file}' in rd._MENU_CHILD
    assert "load_config(Path(path))" in rd._MENU_CHILD
    assert "menu_step_refused" in rd._MENU_CHILD


def test_public_floor_is_optional_and_a_40_hex_commit(tmp_path):
    """Two-repo door rehearsal: public_floor may be absent, null or 40 hex; anything else refuses by name."""
    assert rd.read_inputs(_inputs(tmp_path))["public_floor"] is None
    assert rd.read_inputs(_inputs(tmp_path, public_floor=None))["public_floor"] is None
    floor = "f336a552" + "0" * 32
    assert (
        rd.read_inputs(_inputs(tmp_path, public_floor=floor))["public_floor"] == floor
    )
    for bad in ("f336a552", "F" * 40, 7, "g" * 40):
        with pytest.raises(rd.RehearsalRefused) as refused:
            rd.read_inputs(_inputs(tmp_path, public_floor=bad))
        assert refused.value.code == "inputs_public_floor"


def test_the_floor_child_writes_public_floor_once_and_runs_load_config():
    compile(rd._FLOOR_CHILD, "floor_child", "exec")
    assert 'cfg["public_floor"] = floor' in rd._FLOOR_CHILD
    assert "load_config(Path(path))" in rd._FLOOR_CHILD
    assert "floor_step_refused" in rd._FLOOR_CHILD
