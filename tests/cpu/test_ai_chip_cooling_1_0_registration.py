"""ai-chip-cooling 1.0's REAL registration head (registry-a, 2 Dec 2026): the committed pool row is the real one, from
exam-joint JOINT10_REAL_FACTS REV 3 (sha256 f1a00bc2, exam-joint 18975, review-b READ OK 18977), and the testnet
567 door grades the stand-in row as an override (`standin_rows.STANDIN_OVERRIDES`, as RB 2.0).

Claims, on the committed files:
1. the real row carries no stand-in mark and no stand-in sha, and every sha is the facts document's;
2. on every network but an explicitly testnet one the real row registers: classes hard, limit, transfer_w1,
   confirmation classes hard and transfer_w1, margin_to_95_c report only on hard and transfer_w1, parts 32 each;
3. on a testnet door the stand-in override row replaces it, without its mark;
4. the joint is no longer a stand-in-only version: present on every network, and its door passes the start check;
5. its crown row is a real unmarked row on every network: confirmation stated (published_exam refuses a pool whose
   crown row does not state it, custody-ops: official_version_without_pool), floor = owner joint v3 total, margin
   0.0086 placeholder until the 5 A6000 builds measure it;
6. the exam registry lane-hours are the measured mean of 3 A6000 grades (C3, owner
   JOINT-LANE-HOURS-MEASURE-BY-GRADES);
7. the row registers its sealed decision set (owner DECISION-SET-SEALED: joint 32 designs), and only its fingerprint.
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
JOINT = "ai-chip-cooling"
KEY = f"{JOINT} 1.0"
OFF = [None, "", "finney", "localnet"]
GATED = {"end_of_burst_c", "peak_top_c", "margin_to_95_c"}
#: The real documents, from JOINT10_REAL_FACTS REV 3 pool_constants_fields (sha256 f1a00bc2).
REAL = {
    "optimizer.coverage_plan_sha256": "09ec5c0859dff247350937ea56e5e36fc9aacf9eebf0aa7262d9249c67d3327e",
    "optimizer.coverage_plan_sums_sha256": "58f37724a5da17f4ab13abe4e35c2bff6f2b3f780f95811f54bd9903e683a7b1",
    "decision.sets_sha256": "55fbd9cc9a852bb29633bcc8f70c3ccb6c4648e6952d0f97a6156ca453b2d801",
    "physics.cells_sha256": "3c598d0b58eb60eff14a2f6f1b41a959f38b49feaa2d81ccffbebd93ec836768",
    "physics.in_range_cases_sha256": "ad24cc41f778eff0f9f799065fbab24a562e01e290d5fae8bb4b82a7938a49d8",
    "confirmation.sets_sha256": "9fedc52ea9d95aca045febba8b111cb38d0955c83a7fe629cbf421d2e2b322e5",
    "fit_breaker.separation_read_sha256": "cfe0f1da3251bb79a7a9b684f19b732d0bc4f6b0174c5a18bcc1dd1d63c90413",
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
    assert (JOINT, "1.0") not in standin.STANDIN_ROWS
    assert standin.standin_row(KEY, row) is False
    assert standin._hex_leaves(row, set()) == set(REAL.values())
    for dotted, sha in REAL.items():
        assert standin._at(row, dotted) == sha, dotted
    # no tmpfs path, and no reserved blank, anywhere in the row (review-b 18549 F1; release g10755)
    text = json.dumps(row)
    assert "/dev/shm" not in text and pool_version.HUMAN_INPUT not in text


@pytest.mark.parametrize("network", OFF)
def test_off_testnet_the_real_row_registers(monkeypatch, network):
    _network(monkeypatch, network)
    row = standin.constants_document(CONSTANTS)["versions"][KEY]
    assert row == _raw()[KEY]
    policies = pool_version.registered_policies(JOINT, "1.0", path=CONSTANTS)
    assert policies.pool_only is True
    assert policies.confirmation == {
        "sets_sha256": REAL["confirmation.sets_sha256"],
        "classes": ("hard", "transfer_w1"),
    }
    # D19 G6 (Lead): the re-check relaxed to rel 1e-6, abs 0 (a last-bit difference; a batch cheat moves far more)
    assert policies.row_check.rowcheck == (1e-06, 0.0, 48)
    physics = policies.physics
    assert physics.gate_cases == "pool"
    assert physics.in_range_cases_sha256 == REAL["physics.in_range_cases_sha256"]
    assert physics.total_rule == "a_only" and physics.target_kind == "accuracy_only"
    assert dict(physics.parts) == {"hard": 32, "limit": 32, "transfer": 32}
    assert set(row["physics"]["gate_threshold"]) == GATED
    assert row["optimizer"]["coverage_class_vocabulary"] == [
        "hard",
        "limit",
        "transfer_w1",
    ]
    # margin_to_95_c is scored on the limit part only (13710, 13713)
    assert sorted(row["physics"]["report_only_cells"]) == [
        ["hard", "margin_to_95_c"],
        ["transfer_w1", "margin_to_95_c"],
    ]


def test_on_testnet_the_stand_in_override_replaces_the_real_row(monkeypatch):
    _network(monkeypatch, "testnet")
    row = standin.constants_document(CONSTANTS)["versions"][KEY]
    assert standin.STANDIN_MARK not in row
    listed = standin.STANDIN_OVERRIDES[(JOINT, "1.0")]
    assert standin._hex_leaves(row, set()) == set(listed.values())
    assert not set(listed.values()) & set(REAL.values())
    assert _raw(OVERRIDES)[KEY][standin.STANDIN_MARK] == standin.STANDIN_LABEL
    assert row["optimizer"]["coverage_class_vocabulary"] == [
        "hard",
        "limit",
        "transfer",
    ]


@pytest.mark.parametrize("network", [*OFF, "testnet"])
def test_the_joint_is_registered_on_every_network(monkeypatch, network):
    from carbon.challenge_validator import direct_receiver

    _network(monkeypatch, network)
    assert standin.absent(JOINT, "1.0") is False
    direct_receiver._require_standin_on_testnet(JOINT, "1.0")


# ---------------------------------------------------------------- 5. the real crown row (confirmation stated)


@pytest.mark.parametrize("network", [*OFF, "testnet"])
def test_the_crown_row_is_real_and_states_the_confirmation(monkeypatch, network):
    from carbon.challenge_validator import crown_official

    _network(monkeypatch, network)
    raw = json.loads(crown_official.REGISTRY.read_bytes())["versions"]
    assert standin.STANDIN_MARK not in raw[KEY]
    rule = crown_official.registered(JOINT, "1.0")
    assert rule["margin"] == 0.0086 and rule["records"] == "all"
    # the owner joint v3 model floor (model-eval 19393), copied from the custody total file by script
    assert 0.0 <= rule[crown_official.BASELINE_FLOOR] <= 1.0
    assert rule["confirmation"] == {
        "number": "A",
        "first_crown": "open_rule_only",
        # owner D19-OWNER-CHOICES O6 (3 Dec 2026): a confirmation tie with the king holds
        "tie": "confirms",
    }
    assert crown_official.STANDIN_ROW not in rule


def test_the_joint_has_a_published_pool_for_official_submissions():
    """custody-ops: every joint PREVIEW run refused official_version_without_pool while the crown row was the marked
    stand-in (published_exam: confirmation_not_stated_by_the_crown_row). The tables are built at import, on this
    process's network: both runs (unset and testnet) check it."""
    from carbon.challenge_registry import published_exam

    assert published_exam.registered_pool(JOINT, "1.0") is not None


@pytest.mark.parametrize("network", [*OFF, "testnet"])
def test_a_marked_crown_row_of_an_unlisted_version_or_wrong_label_refuses(
    monkeypatch, network
):
    _network(monkeypatch, network)
    marked = {"margin": 0.01, standin.STANDIN_MARK: standin.STANDIN_LABEL}
    with pytest.raises(standin.StandinRowRefused):
        standin.crown_versions({"x-unlisted 1.0": marked})
    wrong = {**marked, standin.STANDIN_MARK: "stand-in"}
    with pytest.raises(standin.StandinRowRefused):
        standin.crown_versions({KEY: wrong})


# ---------------------------------------------------------------- 6. LAND BLOCKERS (red until filled)


def test_the_joint_lane_hours_are_the_measured_mean_of_3_a6000_grades():
    """C3 (owner JOINT-LANE-HOURS-MEASURE-BY-GRADES): the real row's exam cap is the 3 A6000 grades' mean, pinned by
    its evidence file's digest; the 0.18 stand-in label is retired."""
    import hashlib

    registry = ROOT / "carbon/challenge_registry/exam_registry.json"
    own = json.loads(registry.read_bytes())["exams"][KEY]["rebuild_gpu_lane_hours"]
    evidence = ROOT / (
        "docs/development/evidence/joint-lane-hours-a6000-20261203/lane_hours.json"
    )
    raw = evidence.read_bytes()
    assert own["measurement_digest"] == "sha256:" + hashlib.sha256(raw).hexdigest()
    stated = json.loads(raw)
    assert stated["label"] == "MEASURED" and len(stated["grades"]) == 3
    mean = sum(g["seconds"] for g in stated["grades"]) / 3
    assert own["value"] == stated["value"] == round(mean / 3600, 4)
    old = ROOT / "docs/development/evidence/joint-lane-hours-testnet-standin-20261202"
    assert not old.exists()


def test_the_real_row_registers_its_sealed_decision_set(monkeypatch):
    """owner DECISION-SET-SEALED (25 Nov 2026): each new exam gets a sealed decision set, joint 32 designs; the row
    names only its fingerprint (a decision set's classes are never registered, `pool_version._decision`).
    """
    assert _raw()[KEY]["decision"] == {"sets_sha256": REAL["decision.sets_sha256"]}
    _network(monkeypatch, None)
    policies = pool_version.registered_policies(JOINT, "1.0", path=CONSTANTS)
    assert policies.decision == {"sets_sha256": REAL["decision.sets_sha256"]}
