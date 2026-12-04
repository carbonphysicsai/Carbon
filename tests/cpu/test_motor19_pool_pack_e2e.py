"""END TO END for Motor 1.9 as a pool-only exam: a full `pool_pack.build` of a SYNTHETIC batch on the path the custody build
runs, with the version's own registry entry, binding, kit and WRITER, so a seam that refuses 1.9 refuses here first.

Only the registration FILE is redirected (``"pool_only": true`` and nothing else: the build reads no constant). No value here is
a 1.9 value, and nothing on the build path is stubbed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_motor19_pool_only as pool_only_tests

from carbon.challenge_kit import version_registry
from carbon.scoring import motor19_pool_only, pool_exam, pool_version
from carbon.scoring import sealed_batch_source as source

MOTOR, VERSION = pool_only_tests.MOTOR, "1.9"
pool_pack = pool_only_tests.pool_pack


@pytest.fixture
def registered(tmp_path, monkeypatch):
    path = tmp_path / "constants.json"
    path.write_text(
        json.dumps(
            {
                "schema": pool_version.SCHEMA,
                "versions": {f"{MOTOR} {VERSION}": {"pool_only": True}},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(pool_version, "CONSTANTS", path)
    # `registered_policies` binds ``path=CONSTANTS`` at import, so the redirect above never reached it: since the REAL
    # Motor 1.9 row registers a confirmation (and a decision) the build asked this synthetic pack for
    # --confirmation-dir (release D11 triage item 7). Read the redirected file there too; the synthetic row is not a
    # whole registration, so it registers no confirmation or decision, as before.
    real = pool_version.registered_policies
    monkeypatch.setattr(
        pool_version,
        "registered_policies",
        lambda challenge_id, version, **_kw: real(challenge_id, version, path=path),
    )
    # the synthetic row is not the committed testnet stand-in row: no stand-in listing applies to it
    from carbon.challenge_kit import standin_rows

    monkeypatch.setattr(standin_rows, "STANDIN_ROWS", {})
    return path


def test_motor_1_9_is_registered_pool_only_with_its_dispatch_and_kit():
    entry = version_registry.entry(MOTOR, VERSION)
    assert (entry.predecessor, entry.sealed_evaluation) == (
        "1.8",
        "motor-pool-sealed-v4",
    )
    assert source._pool_graded(MOTOR, VERSION)
    assert VERSION in motor19_pool_only.POOL_VERSIONS
    assert VERSION not in motor19_pool_only.m19.POOL_VERSIONS
    binding = pool_version.official_binding("motor", VERSION)
    assert binding.version == VERSION
    assert binding.repeat_gate.name == motor19_pool_only.REPEAT_GATE
    assert binding.law_gate.name == motor19_pool_only.LAW_GATE


def test_a_full_motor_1_9_pack_builds_end_to_end_by_its_own_writer(
    tmp_path, registered
):
    document, records, material = pool_only_tests._batch()
    batch = tmp_path / "batch"
    batch.mkdir()
    (batch / source.SEALED_BATCH_FILE).write_bytes(
        source.batch_bytes(document, records)
    )
    out = tmp_path / "out"
    record = pool_pack.build(
        challenge=MOTOR,
        version=VERSION,
        batch_dir=batch,
        out_dir=out,
        inference_image_id="sha256:" + "1" * 64,
        material=material,
    )
    rows = record["rows"]
    assert rows["cells"] == rows["probes"] == 0
    assert rows["total"] == rows["pool"] == len(records) + pool_only_tests.PROBES
    carried = source.read_batch(out / "pack")
    assert carried is not None and carried[0]["pool"]["version"] == VERSION
    # the door's side: the written pack's bank rebuilds and finds Motor 1.9's own grader
    bank = source._build(MOTOR, source._kit(MOTOR), carried[0], carried[1], VERSION)
    assert len(bank["case_ids"]) == rows["total"]
    adapter = source._adapter(MOTOR, bank, VERSION, None)
    assert adapter is not None and adapter.VERSION == VERSION
    gates = json.loads((out / "pack" / "private" / "score_pack.json").read_bytes())[
        "hard_gates"
    ]
    assert gates == [
        motor19_pool_only.REPEAT_GATE,
        motor19_pool_only.LAW_GATE,
        pool_exam.PHYSICS_GATE,
        pool_exam.SPEED_GATE,
    ]
    text = json.dumps(record)
    assert '"truths"' not in text and '"design"' not in text
