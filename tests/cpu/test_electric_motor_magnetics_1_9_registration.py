"""Motor 1.9's REAL registration head (registry-a, 3 Dec 2026), from exam-motor's MOTOR19_REAL_FACTS (sha256 f7bccf9e,
custody-ops 19028; re-admitted with b5, iron loss and the two temperatures, owner MOTOR19-READMIT-WITH-B5-IRON-TEMPS);
the testnet 567 door grades the stand-in row as an override (`standin_rows.STANDIN_OVERRIDES`, as RB 2.0 and the
joint).

Claims, on the committed files:
1. the real row carries no stand-in mark, no stand-in sha and no HUMAN_INPUT; every sha is the real facts document's;
2. on a testnet door the stand-in override row replaces it, without its mark;
3. Motor 1.9 is no longer a stand-in-only version: present on every network, and its door passes the start check;
4. the live Motor 1.8 row is unchanged and no stand-in;
5. off testnet the real row registers: confirmation classes without limit, the sealed decision set (fingerprint
   only), row-check subset 48, parts 32 each.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from carbon.challenge_kit import standin_rows as standin
from carbon.scoring import pool_version

ROOT = Path(__file__).resolve().parents[2]
CONSTANTS = ROOT / "scripts" / "validator_host_classes" / "pool_constants.json"
OVERRIDES = CONSTANTS.with_name(standin.OVERRIDES_FILE)
MOTOR = "electric-motor-magnetics"
KEY = f"{MOTOR} 1.9"
OFF = [None, "", "finney", "localnet"]
#: The real documents named by MOTOR19_REAL_FACTS (sha256 f7bccf9e).
REAL = {
    "optimizer.coverage_plan_sha256": "4747dc5419ee829fbb91f13c8ed5cf5b3738a53eb661a6b3153e837ec6730949",
    "optimizer.coverage_plan_sums_sha256": "c1b566acb7024882759af2448564faf6f9da1bc6558b5ad7307af8a0fa966ddb",
    "physics.cells_sha256": "f8c2e0eafa8a3fde2ba0b6da2598cb3063f832f07d1ac06dcdbd487235e5ac8b",
    "physics.in_range_cases_sha256": "59197769f9b3462610a1149e7b5aef0725b7e5c52acc4fae65385487694f6953",
    "confirmation.sets_sha256": "0c5f118cc8611c30f02e4a3b9184520408151b890b2efcfa0b02df1e4af05f7f",
    "decision.sets_sha256": "d057e6d9e50c544e61f848f9836674c2998becb2ed7d667fdde445d8e64e0478",
    "fit_breaker.separation_read_sha256": "fb41964f039fed06b7316629cff5d854b3c9a524bbf9e37adc998e8bd2276d4c",
}
CONFIRMATION_CLASSES = (
    "hard_w2",
    "hard_w3",
    "transfer_w1",
    "transfer_w2",
    "transfer_w3",
)
CLASSES = [
    "hard_w2",
    "hard_w3",
    "limit_w2",
    "limit_w3",
    "transfer_symm",
    "transfer_w1",
    "transfer_w2",
    "transfer_w3",
]
GATED = {
    "back_emf_open_circuit",
    "iron_loss_w_per_m",
    "ke_ll_loaded",
    "magnet_b5_t",
    "magnet_temp_c",
    "mean_torque_nm",
    "ripple_pk_pk_nm",
    "winding_temp_c",
}


def _raw(path=CONSTANTS):
    return json.loads(path.read_bytes())["versions"]


def _network(monkeypatch, value):
    if value is None:
        monkeypatch.delenv(standin.NETWORK_ENVIRONMENT, raising=False)
    else:
        monkeypatch.setenv(standin.NETWORK_ENVIRONMENT, value)


def test_the_real_row_is_unmarked_and_carries_exactly_the_real_shas():
    row = _raw()[KEY]
    assert standin.STANDIN_MARK not in row
    assert (MOTOR, "1.9") not in standin.STANDIN_ROWS
    assert standin.standin_row(KEY, row) is False
    assert standin._hex_leaves(row, set()) == set(REAL.values())
    for dotted, sha in REAL.items():
        assert standin._at(row, dotted) == sha, dotted
    assert row["optimizer"]["coverage_class_vocabulary"] == CLASSES
    assert set(row["physics"]["gate_threshold"]) == GATED
    assert dict(row["physics"]["parts"]) == {"hard": 32, "limit": 32, "transfer": 32}
    # a carried cell that is not admitted is never scored: no cell is report only
    assert "report_only_cells" not in row["physics"]
    text = json.dumps(row)
    assert "/dev/shm" not in text and pool_version.HUMAN_INPUT not in text


def test_on_testnet_the_stand_in_override_replaces_the_real_row(monkeypatch):
    _network(monkeypatch, "testnet")
    row = standin.constants_document(CONSTANTS)["versions"][KEY]
    assert standin.STANDIN_MARK not in row
    listed = standin.STANDIN_OVERRIDES[(MOTOR, "1.9")]
    assert standin._hex_leaves(row, set()) == set(listed.values())
    assert not set(listed.values()) & set(REAL.values())
    assert _raw(OVERRIDES)[KEY][standin.STANDIN_MARK] == standin.STANDIN_LABEL


@pytest.mark.parametrize("network", [*OFF, "testnet"])
def test_motor_1_9_is_registered_on_every_network(monkeypatch, network):
    from carbon.challenge_validator import direct_receiver

    _network(monkeypatch, network)
    assert standin.absent(MOTOR, "1.9") is False
    direct_receiver._require_standin_on_testnet(MOTOR, "1.9")


@pytest.mark.parametrize("network", [*OFF, "testnet"])
def test_the_live_1_8_row_is_no_stand_in_and_reads_as_written(monkeypatch, network):
    _network(monkeypatch, network)
    row = standin.constants_document(CONSTANTS)["versions"][f"{MOTOR} 1.8"]
    assert row == _raw()[f"{MOTOR} 1.8"]
    assert (MOTOR, "1.8") not in standin.STANDIN_OVERRIDES


@pytest.mark.parametrize("network", OFF)
def test_off_testnet_the_real_row_registers(monkeypatch, network):
    _network(monkeypatch, network)
    policies = pool_version.registered_policies(MOTOR, "1.9", path=CONSTANTS)
    assert policies.pool_only is True
    assert policies.confirmation == {
        "sets_sha256": REAL["confirmation.sets_sha256"],
        "classes": CONFIRMATION_CLASSES,
    }
    assert policies.decision == {"sets_sha256": REAL["decision.sets_sha256"]}
    # D19 G6 (Lead): the re-check relaxed to rel 1e-6, abs 0 (a last-bit difference; a batch cheat moves far more)
    assert policies.row_check.rowcheck == (1e-06, 0.0, 48)
    physics = policies.physics
    assert physics.gate_cases == "pool"
    assert physics.in_range_cases_sha256 == REAL["physics.in_range_cases_sha256"]
    assert dict(physics.parts) == {"hard": 32, "limit": 32, "transfer": 32}


def test_motor_1_9_has_a_published_pool_for_official_submissions():
    """Its crown row states the confirmation its pool row registers (published_exam refuses a pool whose crown row
    does not: official_version_without_pool on every official grade). Built at import on this process's network.
    """
    from carbon.challenge_registry import published_exam

    assert published_exam.registered_pool(MOTOR, "1.9") is not None
