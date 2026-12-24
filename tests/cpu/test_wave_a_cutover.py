"""Shared Wave A cutover invariants across Slot 5 (`flange10`) and Slot 1 (`impeller10`)."""

from __future__ import annotations

import json
from pathlib import Path

from carbon.challenge_kit import version_overlay
from carbon.challenge_registry import exam_registry, published_exam

ROOT = Path(__file__).resolve().parents[2]
FINNEY_RECEIVER = "5DDLUnX2yicKLC1T5PN7bkwgU51buJt93XQFV1giqhDsGUTk"
WAVE_A_EXAMS = (
    ("bolted-flange-contact-fretting-mechanics", "1.0", "flange-1-0", 5, "actuator"),
    (
        "high-speed-centrifugal-refrigerant-impeller",
        "1.0",
        "impeller-1-0",
        1,
        "cooling",
    ),
)
RETIRED_EXAMS = (
    ("cowos-pinfin-jet-coldplate", "1.1", "cowos-1-1"),
    ("ai-coldplate-nextstate-twin", "1.2", "coldplate-1-2"),
)


def test_wave_a_published_endpoints_and_registry_alignment() -> None:
    ep_doc = json.loads(
        (ROOT / "scripts/dev/miner_launchpad/published_endpoints.json").read_text(
            encoding="utf-8"
        )
    )
    finney_map = {
        (row["challenge"], row["version"]): (row["intake_url"], row["receiver_hotkey"])
        for row in ep_doc["endpoints"]
        if row["network"] == "finney" and row["netuid"] == 116
    }
    served = set(published_exam.served())

    for cid, ver, host_prefix, _order, _sys in WAVE_A_EXAMS:
        assert finney_map[(cid, ver)] == (
            f"https://{host_prefix}.carbonphysics.ai",
            FINNEY_RECEIVER,
        )
        assert (cid, ver) in served
        assert (
            exam_registry.require(cid, ver, "build")["module"]
            == "carbon.challenge_kit.data_family_build"
        )

    # Retired doors remain served as prior handover redirect entries in published_endpoints.json
    for cid, ver, host_prefix in RETIRED_EXAMS:
        assert finney_map[(cid, ver)] == (
            f"https://{host_prefix}.carbonphysics.ai",
            FINNEY_RECEIVER,
        )
        assert (cid, ver) in served


def test_wave_a_dashboard_names_and_web_wiring() -> None:
    names_launch = json.loads(
        (ROOT / "carbon/dashboard/names.launch.json").read_text(encoding="utf-8")
    )
    names_static = json.loads(
        (ROOT / "carbon/dashboard/names.static.json").read_text(encoding="utf-8")
    )
    assert len(names_launch) == 12
    assert len(names_static) == 12
    assert set(names_launch) == set(names_static)

    for cid, _ver, _host_prefix in RETIRED_EXAMS:
        assert cid not in names_launch
        assert cid not in names_static

    for cid, ver, host_prefix, order, _sys in WAVE_A_EXAMS:
        for doc in (names_launch, names_static):
            meta = doc[cid]
            assert meta["order"] == order
            assert meta["status"] == "Open: crowns live"
            assert meta["door"] == f"https://{host_prefix}.carbonphysics.ai"
            assert len(meta["about"]) <= 90
            assert "_" not in meta["about"]
            assert "launching soon" not in json.dumps(meta).lower()
        for doc_name in ("README.md",):
            txt = (ROOT / f"kits/{cid}-{ver}/{doc_name}").read_text(encoding="utf-8")
            assert "launching soon" not in txt.lower()

    js_path = ROOT / "carbon/dashboard/web/dashboard.js"
    js_bytes = js_path.read_bytes()
    assert len(js_bytes) <= 312 * 1024
    js = js_bytes.decode("utf-8")
    assert "qualified" not in js.lower()
    for cid, _ver, _host_prefix, _order, _sys in WAVE_A_EXAMS:
        assert f'"{cid}"' in js
    for cid, _ver, _host_prefix in RETIRED_EXAMS:
        assert f'"{cid}"' in js  # preserved in STAGE_CATALOG & retiredIds


def test_wave_a_host_classes_and_zero_koth_rebuild_noise_pollution() -> None:
    vo_doc = json.loads(
        (ROOT / "scripts/validator_host_classes/version_overlay.json").read_text(
            encoding="utf-8"
        )
    )
    gl_doc = json.loads(
        (ROOT / "scripts/validator_host_classes/grade_lanes.json").read_text(
            encoding="utf-8"
        )
    )
    cw_doc = json.loads(
        (ROOT / "scripts/validator_host_classes/coldkey_waiting_limit.json").read_text(
            encoding="utf-8"
        )
    )
    crown_doc = json.loads(
        (ROOT / "scripts/validator_host_classes/crown_official_score.json").read_text(
            encoding="utf-8"
        )
    )
    ex_doc = json.loads(
        (ROOT / "carbon/challenge_registry/exam_registry.json").read_text(
            encoding="utf-8"
        )
    )

    for cid, ver, _host_prefix in RETIRED_EXAMS:
        vk = f"{cid} {ver}"
        assert vk in vo_doc["versions"]
        assert vk in gl_doc["rows"]
        assert vk in cw_doc["rows"]
        assert vk in crown_doc["versions"]

    for cid, ver, _host_prefix, _order, _sys in WAVE_A_EXAMS:
        vk = f"{cid} {ver}"
        vo_row = vo_doc["versions"][vk]
        assert vo_row["predecessor"] is None
        assert vo_row["allowlist"] == "v8"
        assert vo_row["campaign"] == "direct"
        assert vo_row["graph_adapter"] == "v2"
        assert vo_row["step_caps"] is False
        assert vo_row["rebuild_wall_seconds"] == 648
        assert version_overlay.is_overlay(cid, ver)

        assert gl_doc["rows"][vk] == {"lanes": 2, "networks": ["testnet", "finney"]}
        assert cw_doc["rows"][vk] == {"limit": 1, "per": "hotkey"}
        assert crown_doc["versions"][vk] == {
            "baseline_floor": 0.0,
            "margin": 0.0086,
            "minimum_total": 0.05,
            "records": "all",
        }
        ex_row = ex_doc["exams"][vk]
        gs = ex_row["build"]["graph_spec"]
        assert gs["rows"] == 160
        assert gs["inputs"] == 18
        assert gs["outputs"] == 16
        assert gs["discrete_inputs"] == [17]
        assert gs["dtype"] == "float64"
        assert gs["trainer"] == "v6"
        assert "solver_seconds_per_design" not in ex_row

    krn_path = ROOT / "scripts/validator_host_classes/koth_rebuild_noise.json"
    if krn_path.is_file():
        krn_txt = krn_path.read_text(encoding="utf-8")
        for cid, _ver, _host_prefix, _order, _sys in WAVE_A_EXAMS:
            assert cid not in krn_txt
