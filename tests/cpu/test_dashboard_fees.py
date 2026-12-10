"""End-to-end verification for public submission Buyback & Burn aggregates:
1. Validator door `fees_public` (`GET /carbon/v1/fees/<challenge_id>`) & `FeeLedger.public_burn_totals` / `PublicBurnView`
2. Cloudflare Worker `worker/fees.mjs` + `worker/index.mjs` (`/data/fees.json` and `/data/fees/<slug>.json`)
3. Frontend `web/dashboard.js` top-right Buyback & Burn tables (`All-Time` default, `Since Open` / `Exam` toggle, spot MTM USD, and null-price fallback).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

from carbon.chain.fee_burns import ObservedFeeBurn, fee_remark_hash
from carbon.challenge_validator import fees_public, submission_fee

HERE = Path(__file__).resolve().parent
NODE = shutil.which("node")
MOTOR = "electric-motor-magnetics"
COOLING = "ai-chip-cooling"
RB = "f08-ribbed-bracket"
RECEIVER = "5DDLUnX2yicKLC1T5PN7bkwgU51buJt93XQFV1giqhDsGUTk"
HOTKEY_A = "5GWzoHuJuFtSGKiCXc85WHWefLDNsFYHRjiCFMrs1ojF7HQX"
HOTKEY_B = "5Gy39NAbAYnqhLs5bD4oPwMBVZmqY87KVUGn9tKf2HiUrFie"
HOTKEY_C = "5CNWfyQtWs2azR2xbDtRnq7sqX2PQArSBQ1TP81FeTV5ByE7"


@dataclass(frozen=True)
class _ChallengeKey:
    challenge_id: str
    version: str


class _FakeIntake:
    def __init__(self, challenge_id: str, version: str, receiver: str = RECEIVER):
        self.challenge = _ChallengeKey(challenge_id, version)
        self.receiver = receiver
        self.submission_fee = None
        self.fee_ledger = None
        self.fee_policy_source = None


def _sample_fee_doc(
    challenge_id: str = MOTOR,
    version: str = "1.10",
    *,
    all_burns: int = 92,
    all_miners: int = 56,
    all_tao_rao: int = 2_300_000_000,
    all_alpha_rao: int = 133_881_045_120,
    exam_burns: int = 70,
    exam_miners: int = 49,
    exam_tao_rao: int = 1_750_000_000,
    exam_alpha_rao: int = 97_814_210_944,
    latest_block: int | None = 9_674_391,
    netuid: int = 116,
    as_of: str = "2026-12-08T02:39:36Z",
    **overrides: object,
) -> dict[str, object]:
    doc: dict[str, object] = {
        "schema": "carbon.fees.public.v1",
        "netuid": netuid,
        "challenge_id": challenge_id,
        "challenge_version": version,
        "all_time": {
            "paid_burns": all_burns,
            "unique_miners": all_miners,
            "tao_burned_rao": all_tao_rao,
            "alpha_burned_rao": all_alpha_rao,
        },
        "exam": {
            "paid_burns": exam_burns,
            "unique_miners": exam_miners,
            "tao_burned_rao": exam_tao_rao,
            "alpha_burned_rao": exam_alpha_rao,
        },
        "latest_burn_block": latest_block,
        "as_of": as_of,
    }
    doc.update(overrides)
    return doc


def _run_node(payload: dict[str, object]) -> dict[str, object]:
    assert NODE is not None
    done = subprocess.run(
        [NODE, str(HERE / "dashboard_fees_check.mjs")],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        cwd=HERE,
    )
    return json.loads(done.stdout)


def test_fee_ledger_public_burn_totals_counts_paid_burns_only_and_blocks_dust(
    tmp_path: Path,
):
    ledger = submission_fee.FeeLedger(
        tmp_path / "submission_fee_116.sqlite3",
        expected_netuid=116,
        expected_genesis_hash="0x" + "11" * 32,
        receiver_hotkey=RECEIVER,
    )
    policy = submission_fee.FeePolicy(
        policy_version="tao-burn-v1",
        amount_rao=25_000_000,
        netuid=116,
        min_block=9_669_563,
    )

    def _burn(
        blk: int,
        idx: int,
        hk: str,
        cid: str,
        amt: int = 25_000_000,
        alpha: int = 1_400_000_000,
    ) -> ObservedFeeBurn:
        return ObservedFeeBurn(
            extrinsic_id=f"{blk}-{idx}",
            block=blk,
            extrinsic_idx=idx,
            block_hash="0x" + f"{blk:064x}",
            netuid=116,
            hotkey=hk,
            payer=hk,
            amount_rao=amt,
            alpha_burned_rao=alpha,
            remark_hash=fee_remark_hash(116, cid, RECEIVER, hk),
        )

    # 1 pre-relaunch burn (block 9_655_604 < min_block 9_669_563), 2 current-exam burns,
    # 1 burn for another Challenge (RB), and 1 sub-fee dust burn (100_000 rao < 25_000_000 rao)
    ledger.record_indexed_block(
        9_655_604,
        [_burn(9_655_604, 2, HOTKEY_A, MOTOR, 25_000_000, 1_600_000_000)],
    )
    ledger.record_indexed_block(
        9_670_000,
        [
            _burn(9_670_000, 3, HOTKEY_A, MOTOR, 25_000_000, 1_400_000_000),
            _burn(9_670_000, 4, HOTKEY_B, MOTOR, 25_000_000, 1_390_000_000),
            _burn(9_670_000, 5, HOTKEY_C, RB, 25_000_000, 1_410_000_000),
            _burn(
                9_670_000, 6, HOTKEY_C, MOTOR, 100_000, 5_000_000
            ),  # dust spoof attempt
        ],
    )

    intake = _FakeIntake(MOTOR, "1.10")
    intake.submission_fee = policy
    intake.fee_ledger = ledger
    view = submission_fee.PublicBurnView(intake, netuid=116, cache_s=0.0)

    status, doc = fees_public.serve(view, intake.challenge, now="2026-12-08T02:39:36Z")
    assert status == 200
    assert doc == {
        "schema": "carbon.fees.public.v1",
        "netuid": 116,
        "challenge_id": MOTOR,
        "challenge_version": "1.10",
        "all_time": {
            "paid_burns": 3,
            "unique_miners": 2,
            "tao_burned_rao": 75_000_000,
            "alpha_burned_rao": 4_390_000_000,
        },
        "exam": {
            "paid_burns": 2,
            "unique_miners": 2,
            "tao_burned_rao": 50_000_000,
            "alpha_burned_rao": 2_790_000_000,
        },
        "latest_burn_block": 9_670_000,
        "as_of": "2026-12-08T02:39:36Z",
    }
    # Ensure zero hotkey or extrinsic leakage
    serialized = json.dumps(doc)
    assert HOTKEY_A not in serialized
    assert HOTKEY_B not in serialized
    assert RECEIVER not in serialized


def test_fees_public_fail_closed_states():
    ch = _ChallengeKey(MOTOR, "1.10")
    assert fees_public.serve(None, ch) == (404, {"error": "fees_not_served"})

    unconfigured = _FakeIntake(MOTOR, "1.10")
    view_off = submission_fee.PublicBurnView(unconfigured, netuid=116)
    assert fees_public.serve(view_off, ch) == (404, {"error": "fees_not_served"})

    unreadable = _FakeIntake(MOTOR, "1.10")
    unreadable.submission_fee = submission_fee.FeePolicy(
        submission_fee.UNREADABLE_POLICY, None, None, None
    )
    view_bad = submission_fee.PublicBurnView(unreadable, netuid=116)
    assert fees_public.serve(view_bad, ch) == (503, {"error": "fees_unavailable"})


@pytest.mark.skipif(NODE is None, reason="node is not installed here")
def test_worker_fees_reader_parity_and_refusals():
    good = _sample_fee_doc()
    zero = _sample_fee_doc(
        all_burns=0,
        all_miners=0,
        all_tao_rao=0,
        all_alpha_rao=0,
        exam_burns=0,
        exam_miners=0,
        exam_tao_rao=0,
        exam_alpha_rao=0,
        latest_block=None,
    )
    bad_cases = [
        ("extra_key", {**_sample_fee_doc(), "hotkey": HOTKEY_A}, "fees_fields"),
        ("bad_schema", _sample_fee_doc(schema="wrong"), "fees_fields"),
        ("wrong_challenge", _sample_fee_doc(challenge_id=RB), "fees_challenge"),
        ("bad_netuid", _sample_fee_doc(netuid=0), "fees_netuid"),
        (
            "miners_gt_burns",
            _sample_fee_doc(all_burns=5, all_miners=6, exam_burns=2, exam_miners=2),
            "fees_bucket_values",
        ),
        (
            "exam_gt_all_time",
            _sample_fee_doc(all_burns=10, all_miners=5, exam_burns=11, exam_miners=5),
            "fees_exam_exceeds_all_time",
        ),
        (
            "zero_burns_with_rao",
            _sample_fee_doc(
                all_burns=0,
                all_miners=0,
                all_tao_rao=25_000_000,
                all_alpha_rao=0,
                exam_burns=0,
                exam_miners=0,
                exam_tao_rao=0,
                exam_alpha_rao=0,
                latest_block=None,
            ),
            "fees_zero_burns_nonzero_rao",
        ),
        (
            "zero_burns_with_block",
            _sample_fee_doc(
                all_burns=0,
                all_miners=0,
                all_tao_rao=0,
                all_alpha_rao=0,
                exam_burns=0,
                exam_miners=0,
                exam_tao_rao=0,
                exam_alpha_rao=0,
                latest_block=100,
            ),
            "fees_latest_block",
        ),
        ("bad_time", _sample_fee_doc(as_of="yesterday"), "fees_time"),
    ]

    res = _run_node(
        {
            "cases": [
                {"name": "good", "text": json.dumps(good), "challenge": MOTOR},
                {"name": "zero", "text": json.dumps(zero), "challenge": MOTOR},
                *[
                    {"name": name, "text": json.dumps(doc), "challenge": MOTOR}
                    for name, doc, _ in bad_cases
                ],
            ],
            "tickers": [
                {
                    "name": "coingecko",
                    "text": json.dumps({"bittensor": {"usd": 153.02}}),
                },
                {
                    "name": "kraken",
                    "text": json.dumps(
                        {"error": [], "result": {"TAOUSD": {"c": ["151.5000", "1.2"]}}}
                    ),
                },
                {
                    "name": "coinbase",
                    "text": json.dumps(
                        {"data": {"base": "TAO", "currency": "USD", "amount": "152.25"}}
                    ),
                },
                {"name": "broken", "text": '{"error":["EGeneral:Temporary lockout"]}'},
            ],
            "urls": [
                f"https://motor-door-116.carbonphysics.ai/carbon/v1/feed/{MOTOR}",
                f"http://insecure.example/carbon/v1/feed/{MOTOR}",
            ],
        }
    )

    assert res["checked"]["good"] == {
        "ok": True,
        "value": {k: v for k, v in good.items() if k != "schema"},
    }
    assert res["checked"]["zero"]["ok"] is True
    for name, _, expected_code in bad_cases:
        assert res["checked"][name] == {"ok": False, "code": expected_code}, name

    assert res["tickers"] == {
        "coingecko": 153.02,
        "kraken": 151.5,
        "coinbase": 152.25,
        "broken": None,
    }
    assert res["urls"][
        f"https://motor-door-116.carbonphysics.ai/carbon/v1/feed/{MOTOR}"
    ] == {
        "url": f"https://motor-door-116.carbonphysics.ai/carbon/v1/fees/{MOTOR}",
        "challengeId": MOTOR,
        "host": "motor-door-116.carbonphysics.ai",
    }
    assert res["urls"][f"http://insecure.example/carbon/v1/feed/{MOTOR}"] is None


@pytest.mark.skipif(NODE is None, reason="node is not installed here")
def test_dashboard_ui_renders_all_time_default_exam_toggle_and_null_usd_fallback():
    motor_slug = f"{MOTOR}--gpu--1.10"
    cooling_slug = f"{COOLING}--gpu--1.1"
    rb_slug = f"{RB}--gpu--2.1"

    def _board_stub(
        slug: str, cid: str, ver: str, king_hk: str, score: float, beat: float
    ):
        return {
            "schema": "carbon.dashboard.board.v2",
            "slug": slug,
            "fixture": False,
            "phase": "LIVE",
            "era": "sha256:" + "a" * 64,
            "device_class": "gpu",
            "labels": ["DEVELOPMENT"],
            "challenge": {"id": cid, "version": ver, "rule": None},
            "rules": {"status": "UNAVAILABLE"},
            "ranking_section": {
                "name": "total",
                "display": "total",
                "label": "total (higher is better)",
                "sense": "higher_is_better",
            },
            "sections": [],
            "king": {"hotkey": king_hk, "value": score, "margin": 0.009},
            "launch": {
                "network": "mainnet",
                "exam_version_label": f"Exam {ver}",
                "baseline_total": 0.5,
                "margin": 0.009,
                "to_beat": beat,
                "to_beat_rule": "king_plus_margin",
                "counts": {
                    "graded": 10,
                    "scored": 8,
                    "gate_failed": 2,
                    "not_scored": 0,
                },
                "crown_changes": [],
                "crown_checks": [],
            },
            "eligible_leaderboard": {"entries": [], "coldkeys": []},
            "history": {"points": {}},
            "feed": {"public_key": "11" * 32, "key_id": "k1"},
        }

    boards = {
        cooling_slug: _board_stub(cooling_slug, COOLING, "1.1", HOTKEY_B, 0.959, 0.968),
        motor_slug: _board_stub(motor_slug, MOTOR, "1.10", HOTKEY_A, 0.766, 0.775),
        rb_slug: _board_stub(rb_slug, RB, "2.1", HOTKEY_A, 0.870, 0.880),
    }
    index = {
        "schema": "carbon.dashboard.index.v1",
        "fixture": False,
        "network": False,
        "boards": [
            {
                "slug": cooling_slug,
                "state": "ACCEPTED",
                "device_class": "gpu",
                "labels": ["DEVELOPMENT"],
                "challenge": {"id": COOLING, "version": "1.1"},
            },
            {
                "slug": motor_slug,
                "state": "ACCEPTED",
                "device_class": "gpu",
                "labels": ["DEVELOPMENT"],
                "challenge": {"id": MOTOR, "version": "1.10"},
            },
            {
                "slug": rb_slug,
                "state": "ACCEPTED",
                "device_class": "gpu",
                "labels": ["DEVELOPMENT"],
                "challenge": {"id": RB, "version": "2.1"},
            },
        ],
    }

    motor_fees = {
        k: v
        for k, v in _sample_fee_doc(
            MOTOR,
            "1.10",
            all_burns=92,
            all_miners=56,
            all_tao_rao=2_300_000_000,
            all_alpha_rao=133_881_045_120,
            exam_burns=70,
            exam_miners=49,
            exam_tao_rao=1_750_000_000,
            exam_alpha_rao=97_814_210_944,
            latest_block=9_674_391,
        ).items()
        if k != "schema"
    }
    cooling_fees = {
        k: v
        for k, v in _sample_fee_doc(
            COOLING,
            "1.1",
            all_burns=80,
            all_miners=50,
            all_tao_rao=2_000_000_000,
            all_alpha_rao=113_970_000_000,
            exam_burns=70,
            exam_miners=45,
            exam_tao_rao=1_750_000_000,
            exam_alpha_rao=97_570_000_000,
            latest_block=9_674_337,
        ).items()
        if k != "schema"
    }
    rb_fees = {
        k: v
        for k, v in _sample_fee_doc(
            RB,
            "2.1",
            all_burns=69,
            all_miners=49,
            all_tao_rao=1_725_000_000,
            all_alpha_rao=100_701_554_880,
            exam_burns=55,
            exam_miners=40,
            exam_tao_rao=1_375_000_000,
            exam_alpha_rao=77_730_000_000,
            latest_block=9_674_328,
        ).items()
        if k != "schema"
    }

    fees_doc = {
        "schema": "carbon.dashboard.fees.v1",
        "netuid": 116,
        "tao_usd": 151.5,
        "subnet": {
            "boards_counted": 3,
            "all_time": {
                "paid_burns": 241,
                "tao_burned_rao": 6_025_000_000,
                "alpha_burned_rao": 348_552_600_000,
            },
            "exam": {
                "paid_burns": 195,
                "tao_burned_rao": 4_875_000_000,
                "alpha_burned_rao": 273_114_210_944,
            },
            "latest_burn_block": 9_674_391,
            "as_of": "2026-12-08T02:39:36Z",
        },
        "boards": {
            motor_slug: {"state": "ACCEPTED", "code": None, "fees": motor_fees},
            cooling_slug: {"state": "ACCEPTED", "code": None, "fees": cooling_fees},
            rb_slug: {"state": "ACCEPTED", "code": None, "fees": rb_fees},
        },
    }
    motor_fee_doc = {
        "schema": "carbon.dashboard.fees.v1",
        "tao_usd": 151.5,
        "panel": {"state": "ACCEPTED", "code": None, "fees": motor_fees},
    }

    ui = _run_node(
        {
            "ui": {
                "index": index,
                "boards": boards,
                "feesDoc": fees_doc,
                "motorBoard": boards[motor_slug],
                "motorFeeDoc": motor_fee_doc,
                "now": 1_796_697_588,
            }
        }
    )["ui"]

    # 1. Overview page defaults to All-Time (241 subs, 6.025 τ, $913, per-Challenge rows)
    assert "SN116 Buyback & Burn" in ui["homeAll"]
    assert "241" in ui["homeAll"]
    assert "195 since open · 3 boards" in ui["homeAll"]
    assert "6.025" in ui["homeAll"]
    assert "$913" in ui["homeAll"]
    assert "$348.45" in ui["homeAll"]
    assert "$303.00" in ui["homeAll"]
    assert "$261.34" in ui["homeAll"]

    # 2. Testnet overview omits SN116 Buyback & Burn
    assert "SN116 Buyback & Burn" not in ui["homeTestnet"]

    # 3. Individual Challenge page defaults to All-Time (92 subs, 2.300 τ, $348)
    assert "Motor · Buyback & Burn" in ui["boardAll"]
    assert "92" in ui["boardAll"]
    assert "70 in v1.10 · 56 miners" in ui["boardAll"]
    assert "2.300" in ui["boardAll"]
    assert "$348" in ui["boardAll"]
    assert "block 9,674,391" in ui["boardAll"]

    # 4. Null USD price gracefully falls back to Alpha Destroyed
    assert "Alpha Destroyed" in ui["homeNoUsd"]
    assert "348.55" in ui["homeNoUsd"]
    assert "$NaN" not in ui["homeNoUsd"]

    # 5. Toggling scope to Since Open / Exam 1.10 switches numbers cleanly
    assert "195" in ui["homeExam"]
    assert "4.875" in ui["homeExam"]
    assert "$739" in ui["homeExam"]
    assert "70" in ui["boardExam"]
    assert "1.750" in ui["boardExam"]
    assert "$265" in ui["boardExam"]


@pytest.mark.skipif(NODE is None, reason="node is not installed here")
def test_worker_serves_data_fees_json_and_per_board_fees_route(tmp_path: Path):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from test_dashboard_worker import _fixture, _production, _public

    from carbon.dashboard import build, feed

    key = Ed25519PrivateKey.generate()
    pub = _public(key)
    trust = feed.Trust(keys=frozenset({pub}))

    def _prod(cid: str, ver: str) -> dict[str, object]:
        base = _fixture()
        base["challenge"] = {**base["challenge"], "id": cid, "version": ver}
        return _production(base, key)

    doc_motor = _prod(MOTOR, "1.10")
    doc_rb = _prod(RB, "2.1")
    site = tmp_path / "site"
    build.build(site, [doc_motor, doc_rb], trust)
    motor_slug = feed.board_slug(MOTOR, doc_motor["device_class"], "1.10")
    rb_slug = feed.board_slug(RB, doc_rb["device_class"], "2.1")

    motor_feed_url = f"https://motor-door-116.example/carbon/v1/feed/{MOTOR}"
    rb_feed_url = f"https://rb-door-116.example/carbon/v1/feed/{RB}"
    motor_fees_url = f"https://motor-door-116.example/carbon/v1/fees/{MOTOR}"
    rb_fees_url = f"https://rb-door-116.example/carbon/v1/fees/{RB}"
    ticker_url = "https://price.example/tao_usd"

    spec = {
        "mode": "worker",
        "site": str(site),
        "env": {
            "FEED_URLS": f"{motor_feed_url},{rb_feed_url}",
            "FEED_KEYS": pub,
            "CACHE_SECONDS": "30",
            "TAO_USD_URL": ticker_url,
        },
        "feeds": {
            motor_feed_url: json.dumps(doc_motor),
            rb_feed_url: json.dumps(doc_rb),
            motor_fees_url: json.dumps(
                _sample_fee_doc(
                    MOTOR,
                    doc_motor["challenge"]["version"],
                    all_burns=92,
                    all_miners=56,
                    all_tao_rao=2_300_000_000,
                    all_alpha_rao=133_880_000_000,
                    exam_burns=70,
                    exam_miners=49,
                    exam_tao_rao=1_750_000_000,
                    exam_alpha_rao=97_810_000_000,
                    latest_block=9_674_391,
                )
            ),
            rb_fees_url: json.dumps(
                _sample_fee_doc(
                    RB,
                    doc_rb["challenge"]["version"],
                    all_burns=69,
                    all_miners=49,
                    all_tao_rao=1_725_000_000,
                    all_alpha_rao=100_700_000_000,
                    exam_burns=55,
                    exam_miners=40,
                    exam_tao_rao=1_375_000_000,
                    exam_alpha_rao=77_730_000_000,
                    latest_block=9_674_328,
                )
            ),
            ticker_url: json.dumps({"tao_usd": 151.5}),
        },
        "requests": [
            "/data/fees.json",
            f"/data/fees/{motor_slug}.json",
            "/data/fees/no-such-board.json",
        ],
    }
    spec_path = tmp_path / "worker_spec.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    done = subprocess.run(
        [NODE, str(HERE / "dashboard_worker_check.mjs"), str(spec_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    replies = {r["path"]: r for r in json.loads(done.stdout)}

    assert replies["/data/fees.json"]["status"] == 200
    agg = json.loads(replies["/data/fees.json"]["body"])
    assert agg["schema"] == "carbon.dashboard.fees.v1"
    assert agg["tao_usd"] == 151.5
    assert agg["subnet"]["boards_counted"] == 3
    assert agg["subnet"]["all_time"] == {
        "paid_burns": 284,
        "tao_burned_rao": 7_100_000_000,
        "alpha_burned_rao": 400_395_421_907,
    }
    assert agg["subnet"]["exam"] == {
        "paid_burns": 238,
        "tao_burned_rao": 5_950_000_000,
        "alpha_burned_rao": 324_956_392_479,
    }
    assert agg["subnet"]["latest_burn_block"] == 9_683_132
    assert agg["boards"][rb_slug]["state"] == "ACCEPTED"
    assert agg["boards"]["ai-chip-cooling-1.1--no-class"]["state"] == "ACCEPTED"

    assert replies[f"/data/fees/{motor_slug}.json"]["status"] == 200
    single = json.loads(replies[f"/data/fees/{motor_slug}.json"]["body"])
    assert single["tao_usd"] == 151.5
    assert single["panel"]["state"] == "ACCEPTED"
    assert single["panel"]["fees"]["all_time"]["paid_burns"] == 92

    assert replies["/data/fees/no-such-board.json"]["status"] == 404


def test_direct_recipe_intake_routes_public_fees_document(tmp_path: Path):
    from carbon.challenge_validator.direct_intake import DirectRecipeIntake

    ledger = submission_fee.FeeLedger(
        tmp_path / "submission_fee_116.sqlite3",
        expected_netuid=116,
        expected_genesis_hash="0x" + "22" * 32,
        receiver_hotkey=RECEIVER,
    )
    ledger.record_indexed_block(
        9_671_000,
        [
            ObservedFeeBurn(
                extrinsic_id="9671000-2",
                block=9_671_000,
                extrinsic_idx=2,
                block_hash="0x" + "ab" * 32,
                netuid=116,
                hotkey=HOTKEY_A,
                payer=HOTKEY_A,
                amount_rao=25_000_000,
                alpha_burned_rao=1_400_000_000,
                remark_hash=fee_remark_hash(116, MOTOR, RECEIVER, HOTKEY_A),
            )
        ],
    )
    door = DirectRecipeIntake.__new__(DirectRecipeIntake)
    door.challenge = _ChallengeKey(MOTOR, "1.10")
    door.receiver = RECEIVER
    door.submission_terms = None
    door.submission_fee = submission_fee.FeePolicy(
        policy_version="tao-burn-v1",
        amount_rao=25_000_000,
        netuid=116,
        min_block=9_669_563,
    )
    door.fee_ledger = ledger
    door.fee_policy_source = None
    door.fees_view = submission_fee.PublicBurnView(door, netuid=116, cache_s=30.0)

    key = DirectRecipeIntake._public_key(door, f"/carbon/v1/fees/{MOTOR}")
    assert key == f"/carbon/v1/fees/{MOTOR}"
    ans = DirectRecipeIntake._public_answer(door, key)
    assert ans.status == 200
    assert ans.body["schema"] == "carbon.fees.public.v1"
    assert ans.body["all_time"]["paid_burns"] == 1
    assert ans.body["exam"]["paid_burns"] == 1

    # Unknown challenge id is never cached in _public_key and answers 404
    assert DirectRecipeIntake._public_key(door, f"/carbon/v1/fees/{RB}") is None
    miss = DirectRecipeIntake._fees(door, f"/carbon/v1/fees/{RB}")
    assert miss.status == 404


def test_miner_bonus_and_buyback_burn_coexist_in_web_and_worker():
    """Regression guard: `#/miner-bonus` (`/api/miner-bonus.json`) and Buyback & Burn
    (`/data/fees.json`) must both remain present in the dashboard shell and Worker."""
    root = HERE.parents[1] / "carbon" / "dashboard"
    html = (root / "web" / "index.html").read_text(encoding="utf-8")
    js = (root / "web" / "dashboard.js").read_text(encoding="utf-8")
    css = (root / "web" / "style.css").read_text(encoding="utf-8")
    worker = (root / "worker" / "index.mjs").read_text(encoding="utf-8")

    assert 'href="#/miner-bonus" data-view="miner-bonus">Miner Bonus</a>' in html
    assert "minerBonusPage" in js
    assert "/api/miner-bonus.json" in js
    assert "SN116 Buyback & Burn" in js
    assert "data/fees.json" in js
    assert ".mb-hero" in css
    assert ".burn-panel" in css
    assert "/api/miner-bonus.json" in worker
    assert "/data/loyalty.json" in worker
    assert "/data/fees.json" in worker
    assert "Sn116BurnLedger" in worker


@pytest.mark.skipif(NODE is None, reason="node is not installed here")
def test_durable_object_burn_ledger_persists_across_cold_restarts():
    """Verify Sn116BurnLedger persists state in DO storage across cold isolate evictions
    and refuses stale/lower block writes so totals can never go backwards."""
    script = """
    import assert from "node:assert/strict";
    import {Sn116BurnLedger, sn116ChainState} from "./carbon/dashboard/worker/fees.mjs";

    const disk = new Map();
    let alarmAt = null;
    const makeCtx = () => ({
      storage: {
        get: async (k) => disk.get(k),
        put: async (k, v) => { disk.set(k, structuredClone(v)); },
        setAlarm: async (ts) => { alarmAt = ts; },
      }
    });

    // Instance 1 boots from SN116_SEED (>= 9,682,436 / >= 345 burns) and advances +50 blocks
    const do1 = new Sn116BurnLedger(makeCtx(), {FINNEY_WS_URL: "ws://127.0.0.1:1"});
    const r1 = await do1.fetch(new Request("https://burn-ledger.internal/state"));
    const s1 = await r1.json();
    const seedBlock = s1.last_block;
    assert.ok(seedBlock >= 9682436);

    const advanced = structuredClone(s1);
    advanced.last_block = seedBlock + 50;
    advanced.challenges["electric-motor-magnetics"].all_time.paid_burns += 4;
    advanced.checked_ms = Date.now();
    await do1._save(advanced);

    // Attempt to save a stale backwards state must be ignored
    const stale = structuredClone(s1);
    stale.last_block = seedBlock + 10;
    await do1._save(stale);
    assert.equal(disk.get("sn116_chain_state_v2").last_block, seedBlock + 50);

    // Cold-boot Instance 2 (simulating overnight PoP/isolate eviction) restores seedBlock + 50
    const do2 = new Sn116BurnLedger(makeCtx(), {FINNEY_WS_URL: "ws://127.0.0.1:1"});
    const env = {
      BURN_LEDGER: {
        idFromName: (name) => name,
        get: () => ({ fetch: (url) => do2.fetch(new Request(url)) }),
      },
    };
    const readViaEnv = await sn116ChainState(["ws://127.0.0.1:1"], env);
    assert.equal(readViaEnv.last_block, seedBlock + 50);
    assert.equal(
      readViaEnv.challenges["electric-motor-magnetics"].all_time.paid_burns,
      s1.challenges["electric-motor-magnetics"].all_time.paid_burns + 4,
    );
    """
    proc = subprocess.run(
        [NODE, "--input-type=module", "-e", script],
        cwd=HERE.parents[1],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
