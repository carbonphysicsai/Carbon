"""Regression tests for SN116 Carbon-JAX v3.1.1 maintenance bundle:
1. Floor-aware self_trust lower bound (fixes Actuator 1.1 sub-floor accuracy paradox with 0.0 score change).
2. Cadence 100/day across all challenges + enforce_epoch_limit=false + coldkey_waiting_limit v3 rows.
3. LadderStore self_trust & strata_floor GATE_FAILED recording (no null latest).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from carbon.challenge_validator import coldkey_waiting, exam_cap
from carbon.challenge_validator.ladder_store import LadderStore
from carbon.challenge_validator.ledger import AttemptLedger
from carbon.development_session import refusal_catalog_v3 as rc
from carbon.jax_exam_v3 import registry_v3, scorer_v3
from carbon.registry.model import ChallengeKey

ROOT = Path(__file__).resolve().parents[2]


def _make_actuator11_pack(tmp_path: Path, spec) -> Path:
    pack = tmp_path / "pack"
    pack.mkdir()
    rng = np.random.default_rng(7)
    n_ir, n_sc, t_len, d_y = 8, 12, int(spec.horizon), int(spec.d_y)
    ir_y = rng.normal(0.0, 1.0, size=(n_ir, t_len, d_y))
    sc_y = rng.normal(0.0, 1.0, size=(n_sc, t_len, d_y))
    ir_theta = np.zeros((n_ir, int(spec.d_theta)), dtype=np.float64)
    ir_obs0 = np.zeros((n_ir, int(spec.d_obs0)), dtype=np.float64)
    ir_u = np.zeros((n_ir, t_len, int(spec.d_u)), dtype=np.float64)
    sc_theta = np.zeros((n_sc, int(spec.d_theta)), dtype=np.float64)
    sc_obs0 = np.zeros((n_sc, int(spec.d_obs0)), dtype=np.float64)
    sc_u = np.zeros((n_sc, t_len, int(spec.d_u)), dtype=np.float64)
    u_scales = np.ones((d_y,), dtype=np.float64) * 10.0
    scored_strata = np.array([i % 3 for i in range(n_sc)], dtype=np.int64)
    scored_classes = np.zeros((n_sc,), dtype=np.int64)
    cell_strata = np.repeat(np.arange(3, dtype=np.int64), d_y)
    cell_classes = np.zeros((3 * d_y,), dtype=np.int64)
    cell_outputs = np.tile(np.arange(d_y, dtype=np.int64), 3)
    zero_anchors = np.full((3 * d_y,), 3.0, dtype=np.float64)
    admitted_mask = np.ones((3 * d_y,), dtype=bool)
    npz_path = pack / "sealed_exam_v3.npz"
    np.savez(
        npz_path,
        in_range_y=ir_y,
        scored_y=sc_y,
        in_range_theta=ir_theta,
        in_range_obs_0=ir_obs0,
        in_range_u_seq=ir_u,
        scored_theta=sc_theta,
        scored_obs_0=sc_obs0,
        scored_u_seq=sc_u,
        scored_strata=scored_strata,
        scored_classes=scored_classes,
        u_scales=u_scales,
        zero_anchors=zero_anchors,
        admitted_mask=admitted_mask,
        cell_strata=cell_strata,
        cell_classes=cell_classes,
        cell_outputs=cell_outputs,
    )
    npz_sha = hashlib.sha256(npz_path.read_bytes()).hexdigest()
    man = {
        "schema": "carbon.jax-v3.sealed-pack.v1",
        "challenge_id": spec.challenge_id,
        "version": spec.version,
        "npz_sha256": npz_sha,
        "in_range_p90_limit": 3.0,
        "floor_u": 0.03,
        "tangent_weight": 0.0,
    }
    (pack / "sealed_manifest_v3.json").write_text(json.dumps(man), encoding="utf-8")
    return pack


def test_actuator11_subfloor_accuracy_passes_while_lazy_and_overconfident_fail(
    tmp_path: Path,
):
    spec = registry_v3.spec_for(
        "coupled-actuator-nextstate-twin", "1.1", spec_dirs=[ROOT / "kits"]
    )
    sf = np.asarray(spec.sigma_floor, dtype=np.float64)
    assert np.all(sf > 0.0)
    pack = _make_actuator11_pack(tmp_path, spec)
    with np.load(pack / "sealed_exam_v3.npz") as arc:
        y_true = np.concatenate([arc["in_range_y"], arc["scored_y"]], axis=0)

    # 1. Near-exact physics twin (residual = 0.05 * sigma_floor << 0.25 * sigma_floor) with tight sigma <= sigma_floor: MUST PASS!
    exact_pred = y_true + 0.05 * sf
    tight_sig = np.broadcast_to(0.5 * sf, y_true.shape).copy()
    rec_exact = scorer_v3.grade_arrays(
        spec, exact_pred, tight_sig, pack, sigma_floor=sf
    )
    assert rec_exact["in_range_passed"] is True
    assert rec_exact["self_trust_valid"] is True
    assert rec_exact["koth_admitted"] is True
    assert rec_exact["total_score"] > 0.9

    # 2. Lazy wide-sigma model (sigma = 10 * sigma_floor on sub-floor error): MUST FAIL underconfidence!
    lazy_sig = np.broadcast_to(10.0 * sf, y_true.shape).copy()
    rec_lazy = scorer_v3.grade_arrays(spec, exact_pred, lazy_sig, pack, sigma_floor=sf)
    assert rec_lazy["self_trust_valid"] is False
    assert rec_lazy["koth_admitted"] is False
    assert rec_lazy["total_score"] == 0.0

    # 3. Overconfident model (residual = 12 * sigma_floor with tiny sigma): MUST FAIL upper bound!
    bad_pred = y_true + 12.0 * sf
    rec_over = scorer_v3.grade_arrays(spec, bad_pred, tight_sig, pack, sigma_floor=sf)
    assert rec_over["self_trust_valid"] is False
    assert rec_over["koth_admitted"] is False

    # 4. Normal above-floor model (residual = 2 * sigma_floor, sigma = 2.5 * sigma_floor): bit-exact score & med_z
    mid_pred = y_true + 2.0 * sf
    mid_sig = np.broadcast_to(2.5 * sf, y_true.shape).copy()
    rec_mid = scorer_v3.grade_arrays(spec, mid_pred, mid_sig, pack, sigma_floor=sf)
    assert rec_mid["self_trust_valid"] is True
    assert rec_mid["koth_admitted"] is True
    assert rec_mid["trust_med_z"] == pytest.approx(
        float(np.median((2.0 * sf) / (2.5 * sf)))
    )


def test_cadence_100_per_day_no_epoch_lock_and_waiting_limits(tmp_path: Path):
    cadence = exam_cap.registered_cadence()
    assert cadence["daily_allowance"] == 100
    assert cadence.get("daily_allowance_by_challenge") is None
    assert cadence["enforce_epoch_limit"] is False

    # Verify back-to-back submissions in the same epoch are admitted under committed cadence
    ldir = tmp_path / "ledger"
    ldir.mkdir(mode=0o700)
    cap = exam_cap.ExamCap(AttemptLedger(ldir / "attempts.sqlite3"), cadence=cadence)
    hk = "5GrwvaEF5zXb26Fz9rcQpDWS57CtERHpNehXCPcNoHGKutQY"
    ek = "sha256:" + "a" * 64
    r1 = cap.reserve(
        hotkey=hk,
        challenge_id="electric-motor-magnetics",
        challenge_version="1.12",
        exam_key=ek,
        submission_id="rtsk_1",
        block=100,
    )
    cap.settle(r1, "SCORED_DEVELOPMENT_CANDIDATE")
    assert (
        cap.admission_refusal(
            hotkey=hk,
            challenge_id="electric-motor-magnetics",
            challenge_version="1.12",
            exam_key=ek,
            submission_id="rtsk_2",
            block=101,
        )
        is None
    )
    r2 = cap.reserve(
        hotkey=hk,
        challenge_id="electric-motor-magnetics",
        challenge_version="1.12",
        exam_key=ek,
        submission_id="rtsk_2",
        block=101,
    )
    cap.settle(r2, "SCORED_DEVELOPMENT_CANDIDATE")

    # Verify 1 in-flight per hotkey on all 8 active v3 / v3.2 doors
    for cid, ver in (
        ("ai-coldplate-nextstate-twin", "1.1"),
        ("coupled-actuator-nextstate-twin", "1.1"),
        ("electric-motor-magnetics", "1.12"),
        ("f08-ribbed-bracket", "2.2"),
        ("cowos-pinfin-jet-coldplate", "1.0"),
        ("package-warpage-tim-mechanics", "1.0"),
        ("strainwave-flexspline-mechanics", "1.0"),
        ("qdd-3d-endwinding-and-ac-slot-eddy", "1.0"),
    ):
        assert coldkey_waiting.rule_for(cid, ver) == (1, "hotkey")


def test_ladder_records_self_trust_gate_failure_and_catalog_explains_it(tmp_path: Path):
    ldir = tmp_path / "lstore"
    ldir.mkdir(mode=0o700)
    store = LadderStore(AttemptLedger(ldir / "attempts.sqlite3"))
    hk = "5GrwvaEF5zXb26Fz9rcQpDWS57CtERHpNehXCPcNoHGKutQY"
    ck = ChallengeKey("coupled-actuator-nextstate-twin", "1.1")
    ek = "sha256:" + "b" * 64
    rd = "sha256:" + "c" * 64
    shown = store.record(
        hk,
        ck,
        ek,
        {
            "status": "MANDATORY_GATE_FAILED",
            "score": 0.0,
            "legs": {"A": 0.0, "D": 0.0},
            "gates": {
                "in_range": "PASS",
                "physics_laws": "PASS",
                "self_trust": "FAIL",
                "strata_floor": "PASS",
            },
        },
        exam_version="1.1",
        gates=["in_range", "physics_laws", "self_trust", "strata_floor"],
        leg_minimums={"A": 0.0, "D": 0.0},
        published_rules={},
        recipe_digest=rd,
        epoch=42,
        rebuild_noise={"value": 0.0086, "measurement_digest": "sha256:" + "d" * 64},
    )
    assert shown["status"] == "GATE_FAILED"
    assert shown["gate_names"] == ["self_trust"]


def test_catalog_explains_self_trust_and_strata_floor():
    assert "self_trust" in rc.CATALOG
    assert "strata_floor" in rc.CATALOG
