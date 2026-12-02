"""Tests for Mainnet-v7 4x25% Waterfall + Rung 4 Holder Loyalty Routing & 05:30Z Preview Bug Fix."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict

import pytest

from carbon.chain.models import ChainContext, MetagraphSnapshot, Participant
from carbon.chain.publication import RuntimeCapabilities, compile_targets
from carbon.rewards.core import DAY_MS, Q12, RewardFailure
from carbon.rewards.ledger import encode
from carbon.rewards.testnet_winner_publication import _build_cli_waterfall_observer
from carbon.rewards.waterfall import (
    WATERFALL_LOYALTY_ROUTE,
    HoldBonusLedger,
    PinnedTreasurySink,
    WaterfallConfig,
    compute_waterfall_targets,
)
from carbon.rewards.winner_decay import (
    MAINNET_AUTHORITY,
    POLICY_SCHEMA,
    REGISTRY_SCHEMA,
    Winner,
    WinnerPolicy,
    load_policy,
)
from carbon.transport.models import digest

RAO = 10**9
GENESIS = "0x" + "22" * 32
BLOCK_HASH = "0x" + "33" * 32


def _ctx() -> ChainContext:
    return ChainContext(
        network="finney",
        endpoint="wss://entrypoint-finney.opentensor.ai:443",
        provider="test",
        genesis_hash=GENESIS,
        netuid=116,
    )


def _snapshot(now_ms: int, block: int = 9_625_000, *, drop_loyalty_0: bool = False) -> MetagraphSnapshot:
    uid7 = (
        Participant(uid=7, hotkey="hk_replaced_miner", coldkey="ck_stranger", registered_at=400)
        if drop_loyalty_0
        else Participant(uid=7, hotkey="hk_lsink_0", coldkey="ck_lvault", registered_at=300)
    )
    pts = [
        Participant(uid=0, hotkey="hk_burn_owner", coldkey="ck_owner", registered_at=1),
        Participant(uid=1, hotkey="hk_publisher", coldkey="ck_owner", registered_at=1),
        Participant(uid=2, hotkey="hk_king_1", coldkey="ck_king_1", registered_at=100),
        Participant(uid=3, hotkey="hk_king_2", coldkey="ck_king_2", registered_at=105),
        Participant(uid=4, hotkey="hk_king_3", coldkey="ck_king_3", registered_at=110),
        Participant(uid=5, hotkey="hk_tsink_0", coldkey="ck_tvault", registered_at=200),
        Participant(uid=6, hotkey="hk_tsink_1", coldkey="ck_tvault", registered_at=205),
        uid7,
        Participant(uid=8, hotkey="hk_lsink_1", coldkey="ck_lvault", registered_at=305),
    ]
    return MetagraphSnapshot(
        context=_ctx(),
        finalized_block=block,
        block_hash=BLOCK_HASH,
        timestamp_ms=now_ms,
        participants=tuple(pts),
    )


def _caps(snap: MetagraphSnapshot) -> RuntimeCapabilities:
    return RuntimeCapabilities(
        snapshot_id=snap.snapshot_id,
        spec_version=497,
        mechanism_count=1,
        maximum_mechanisms=8,
        burn_mode="Burn",
        owner_coldkey="ck_owner",
        owner_hotkey="hk_burn_owner",
        owner_hotkeys=("hk_burn_owner",),
        min_weights=1,
        max_weight=65535,
        version_key=1,
        rate_limit=100,
        last_update=1,
        commit_reveal=True,
        validator_permit=True,
        sufficient_stake=True,
        pending_commits=0,
    )


def _v7_waterfall(**overrides) -> WaterfallConfig:
    base = {
        "hold_window_epochs": 600,
        "hold_cap_q12": 400_000_000_000,
        "window_bonus_rate_bps": 5000,
        "zero_bonus_sold_bps": 5000,
        "treasury_sinks": (
            PinnedTreasurySink("hk_tsink_0", "ck_tvault", 200),
            PinnedTreasurySink("hk_tsink_1", "ck_tvault", 205),
        ),
        "loyalty_sinks": (
            PinnedTreasurySink("hk_lsink_0", "ck_lvault", 300),
            PinnedTreasurySink("hk_lsink_1", "ck_lvault", 305),
        ),
        "treasury_stake_cap_rao": 50_000 * RAO,
        "treasury_overflow_bps": 5000,
        "total_slots": 4,
        "route_empty_slots_to_overflow": True,
        "challenge_pool_etao_anchor_bps": 4100,
        "excluded_coldkeys": frozenset({"ck_owner", "ck_tvault", "ck_lvault"}),
        "enforce_king_u16_floor": False,
    }
    base.update(overrides)
    return WaterfallConfig(**base)


def _v7_policy(challenges: tuple[str, ...], wf: WaterfallConfig) -> WinnerPolicy:
    return WinnerPolicy(
        version="mainnet-winner-v7-test",
        digest="sha256:" + "a" * 64,
        network="finney",
        netuid=116,
        challenges=challenges,
        self_improvement_factor="full_reset",
        burn_uid=0,
        cadence_blocks=360,
        baselines=tuple((c, None) for c in challenges),
        authority=MAINNET_AUTHORITY,
        waterfall=wf,
    )


def test_v7_four_slots_50_50_split_and_zero_uid0_burn():
    """With 3 registered Challenges and `total_slots=4` (Paid Pilot slot reserved):
    - Each Challenge receives 25% (`250_000_000_000` Q12).
    - Unopened Challenge slots + the 4th Paid Pilot slot flow to Overflow (`50/50` Treasury & Loyalty).
    - `burn == 0` so UID 0 is completely absent from compiled u16 weights (`MinerBurned == 0%`)."""
    wf = _v7_waterfall()
    policy = _v7_policy(("motor-1.9", "rb-2.0", "ai-cooling-1.0"), wf)
    assert policy.share == 250_000_000_000

    snap = _snapshot(now_ms=10 * DAY_MS)
    # Only Motor has a fresh Day-1 winner (25%); RB & Cooling un-won (50%) + Paid Pilot slot (25%) = 75% overflow!
    targets = compute_waterfall_targets(
        policy,
        wf,
        snap,
        {"motor-1.9": Winner("hk_king_1", 10 * DAY_MS)},
        epoch=50,
        epoch_miner_emission_rao=150 * RAO,
        treasury_current_stake_rao=8_452 * RAO,
        owner_coldkey="ck_owner",
        owner_hotkeys=("hk_burn_owner",),
        publisher_hotkey="hk_publisher",
        miner_etao_bps=4100,
    )

    assert targets["burn"] == 0
    king_sum = sum(v for _, v in targets["winners"])
    treas_sum = sum(v for _, v in targets["treasury"])
    loyal_sum = sum(v for _, v in targets["loyalty"])
    assert king_sum == 250_000_000_000
    assert treas_sum == 375_000_000_000
    assert loyal_sum == 375_000_000_000
    assert king_sum + treas_sum + loyal_sum == Q12

    # Compile to final u16 chain weights and verify UID 0 (burn) is NOT present!
    body = {
        "context": asdict(snap.context),
        "route": WATERFALL_LOYALTY_ROUTE,
        "targets": targets,
    }
    plan = compile_targets(
        {"intent": body, "projection": body},
        snap,
        _caps(snap),
        "hk_publisher",
        network="finney",
        spec_version=497,
    )
    uids_in_plan = {uid for uid, _ in plan.integers}
    assert 0 not in uids_in_plan
    assert uids_in_plan == {2, 5, 6, 7, 8}


def test_v7_treasury_headroom_clamp_and_full_cap_100pct_loyalty():
    """Near or at the 50,000 alpha Council Treasury cap, Treasury never overshoots mid-epoch and
    100% of remaining overflow routes to `loyalty_sinks`."""
    wf = _v7_waterfall()
    policy = _v7_policy(("motor-1.9", "rb-2.0", "ai-cooling-1.0"), wf)
    snap = _snapshot(now_ms=10 * DAY_MS)

    # Epoch emits 200 alpha; Treasury sits at 49,950 / 50,000 alpha (only 50 alpha = 25% of epoch headroom!)
    near_cap = compute_waterfall_targets(
        policy,
        wf,
        snap,
        {"motor-1.9": Winner("hk_king_1", 10 * DAY_MS)},
        epoch=51,
        epoch_miner_emission_rao=200 * RAO,
        treasury_current_stake_rao=49_950 * RAO,
        owner_coldkey="ck_owner",
        owner_hotkeys=("hk_burn_owner",),
        publisher_hotkey="hk_publisher",
        miner_etao_bps=4100,
    )
    treas_sum = sum(v for _, v in near_cap["treasury"])
    loyal_sum = sum(v for _, v in near_cap["loyalty"])
    # 50 alpha / 200 alpha = 0.25 of Q12 = 250_000_000_000 (clamped down from 375B!)
    assert treas_sum == 250_000_000_000
    assert loyal_sum == 500_000_000_000
    assert near_cap["burn"] == 0

    # At cap (50,000 alpha): 0% to Treasury, 100% of 75% overflow to Loyalty!
    at_cap = compute_waterfall_targets(
        policy,
        wf,
        snap,
        {"motor-1.9": Winner("hk_king_1", 10 * DAY_MS)},
        epoch=52,
        epoch_miner_emission_rao=200 * RAO,
        treasury_current_stake_rao=50_000 * RAO,
        owner_coldkey="ck_owner",
        owner_hotkeys=("hk_burn_owner",),
        publisher_hotkey="hk_publisher",
        miner_etao_bps=4100,
    )
    assert at_cap["treasury"] == []
    assert sum(v for _, v in at_cap["loyalty"]) == 750_000_000_000
    assert at_cap["burn"] == 0


def test_v7_etao_jan3_shift_keeps_challenges_constant_and_routes_delta_to_loyalty():
    """When `miner_etao_bps` shifts from 4100 (41%) to 5000 (50%) on Jan 3:
    - Challenge pool scales to `4100 / 5000 = 82%` of Miner bucket (same 2,952 alpha/d).
    - All 3 fresh Kings + Paid Pilot slot operate inside that 82%, and the full 18% eTAO delta
      routes straight to `loyalty_sinks` (bypassing Treasury)."""
    wf = _v7_waterfall()
    policy = _v7_policy(("motor-1.9", "rb-2.0", "ai-cooling-1.0"), wf)
    snap = _snapshot(now_ms=10 * DAY_MS)

    targets = compute_waterfall_targets(
        policy,
        wf,
        snap,
        {
            "motor-1.9": Winner("hk_king_1", 10 * DAY_MS),
            "rb-2.0": Winner("hk_king_2", 10 * DAY_MS),
            "ai-cooling-1.0": Winner("hk_king_3", 10 * DAY_MS),
        },
        epoch=60,
        epoch_miner_emission_rao=198 * RAO,
        treasury_current_stake_rao=10_000 * RAO,
        owner_coldkey="ck_owner",
        owner_hotkeys=("hk_burn_owner",),
        publisher_hotkey="hk_publisher",
        miner_etao_bps=5000,
    )
    # 82% challenge pool = 820B -> 4 slots of 205B each -> 3 fresh kings = 615B; Paid Pilot slot = 205B
    # Paid Pilot 205B splits 50/50: 102.5B Treasury + 102.5B Loyalty, PLUS 180B eTAO delta -> 282.5B Loyalty!
    assert sum(v for _, v in targets["winners"]) == 615_000_000_000
    assert sum(v for _, v in targets["treasury"]) == 102_500_000_000
    assert sum(v for _, v in targets["loyalty"]) == 282_500_000_000
    assert targets["burn"] == 0


def test_v7_single_loyalty_sink_failover_absorbs_odd_q12_remainder():
    """If one loyalty sink UID deregisters, 100% of loyalty weight routes to the healthy sibling with 0 burn."""
    wf = _v7_waterfall()
    policy = _v7_policy(("motor-1.9",), wf)
    snap = _snapshot(now_ms=10 * DAY_MS + DAY_MS, block=9_626_000, drop_loyalty_0=True)

    targets = compute_waterfall_targets(
        policy,
        wf,
        snap,
        {"motor-1.9": Winner("hk_king_1", 10 * DAY_MS)},
        epoch=61,
        epoch_miner_emission_rao=150 * RAO,
        treasury_current_stake_rao=50_000 * RAO,
        owner_coldkey="ck_owner",
        owner_hotkeys=("hk_burn_owner",),
        publisher_hotkey="hk_publisher",
        miner_etao_bps=4100,
    )
    assert len(targets["loyalty"]) == 1
    assert targets["loyalty"][0][0]["hotkey"] == "hk_lsink_1"
    assert targets["burn"] == 0


def test_policy_loader_parses_v7_optional_waterfall_fields(tmp_path):
    """`load_policy` strictly validates v7 optional waterfall fields while keeping v6 schema intact."""
    doc = {
        "schema": POLICY_SCHEMA,
        "version": "mainnet-winner-v7-candidate",
        "authority": MAINNET_AUTHORITY,
        "network": "finney",
        "netuid": 116,
        "challenges": ["motor-1.9", "rb-2.0", "ai-cooling-1.0"],
        "decay": {"full_ms": DAY_MS, "halving_ms": DAY_MS},
        "self_improvement_factor": "full_reset",
        "burn_uid": 0,
        "cadence_blocks": 360,
        "baselines": {"motor-1.9": None, "rb-2.0": None, "ai-cooling-1.0": None},
        "membership_note": "v7 candidate test",
        "waterfall": {
            "hold_window_epochs": 600,
            "hold_cap_q12": 400_000_000_000,
            "window_bonus_rate_bps": 5000,
            "zero_bonus_sold_bps": 5000,
            "treasury_stake_cap_rao": 50_000 * RAO,
            "treasury_sinks": [
                {"hotkey": "hk_tsink_0", "coldkey": "ck_tvault", "registered_at": 200}
            ],
            "loyalty_sinks": [
                {"hotkey": "hk_lsink_0", "coldkey": "ck_lvault", "registered_at": 300}
            ],
            "treasury_overflow_bps": 5000,
            "total_slots": 4,
            "route_empty_slots_to_overflow": True,
            "challenge_pool_etao_anchor_bps": 4100,
            "excluded_coldkeys": ["ck_owner", "ck_tvault", "ck_lvault"],
            "enforce_king_u16_floor": False,
        },
    }
    canonical = json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()
    pinned = "sha256:" + hashlib.sha256(canonical).hexdigest()
    (tmp_path / "mainnet-winner-v7-candidate.json").write_bytes(canonical)
    (tmp_path / "registry.json").write_text(
        json.dumps(
            {
                "schema": REGISTRY_SCHEMA,
                "current": "mainnet-winner-v7-candidate",
                "versions": {"mainnet-winner-v7-candidate": pinned},
            }
        )
    )
    loaded = load_policy("mainnet-winner-v7-candidate", directory=tmp_path)
    assert loaded.share == 250_000_000_000
    assert loaded.waterfall is not None
    assert loaded.waterfall.has_loyalty_rung is True
    assert loaded.waterfall.treasury_overflow_bps == 5000


def test_mid_epoch_tempo_step_0530z_does_not_raise_conflicting_epoch_credit(tmp_path):
    """Regression test for the live daily ~05:30Z `CONFLICTING_EPOCH_CREDIT` failure:
    1. Early in `epoch = 100`, `issue()` settles intent `98` (`100 alpha`) into `hold_ledger` at `epoch = 100`.
    2. Later inside `epoch = 100`, Subtensor's tempo advances `last_epoch_block`, making intent `99` (`50 alpha`,
       post-halving!) mature while `epoch` is still `100`.
    3. A fresh CLI `preview` observer at `epoch = 100` must reuse committed `epoch = 100` credits instead of
       colliding with `CONFLICTING_EPOCH_CREDIT`, and intent `99` then settles cleanly at `epoch = 101`."""
    import sqlite3

    wf = _v7_waterfall()
    policy = _v7_policy(("motor-1.9",), wf)
    ledger = HoldBonusLedger(tmp_path / "hold_bonus_ledger.jsonl")
    journal_path = tmp_path / "dispatch.sqlite"

    db = sqlite3.connect(journal_path)
    db.execute("CREATE TABLE testnet_winner_intent_v1 (digest TEXT, body TEXT)")
    db.execute(
        "CREATE TABLE publication_v1 (identity TEXT, state TEXT, document TEXT, digest TEXT, tracking TEXT, tracking_digest TEXT)"
    )

    def _insert_intent(ep: int, king_q12: int, reveal_block: int) -> None:
        ident = f"id-{ep}"
        body = {
            "identity": ident,
            "context": asdict(_ctx()),
            "epoch": ep,
            "route": WATERFALL_LOYALTY_ROUTE,
            "targets": {
                "challenges": [],
                "winners": [
                    [{"hotkey": "hk_king_1", "coldkey": "ck_king_1", "registered_at": 100}, king_q12]
                ],
                "hold_bonus": [],
                "treasury": [],
                "loyalty": [],
                "burn": Q12 - king_q12,
            },
        }
        body_str = encode(body)
        intent_digest = digest(body_str.encode())
        doc = {
            "intent": {"digest": intent_digest, "identity": ident},
            "plan": {"commit_reveal": True},
        }
        doc_str = encode(doc)
        doc_digest = digest(doc_str.encode())
        tracking = {"revealed": True, "reveal_block": reveal_block}
        tracking_str = encode(tracking)
        tracking_digest = digest(tracking_str.encode())
        db.execute(
            "INSERT INTO testnet_winner_intent_v1 VALUES (?, ?)",
            (intent_digest, body_str),
        )
        db.execute(
            "INSERT INTO publication_v1 VALUES (?, 'ROW_VERIFIED', ?, ?, ?, ?)",
            (intent_digest, doc_str, doc_digest, tracking_str, tracking_digest),
        )

    # Intent 98 earned 100% of slot (250B Q12), revealed at block 35_500;
    # Intent 99 halved at 05:30Z to 50% of slot (125B Q12), revealed at block 36_100!
    _insert_intent(98, 250_000_000_000, 35_500)
    _insert_intent(99, 125_000_000_000, 36_100)
    db.commit()
    db.close()

    # Step 1: Early in epoch 100 (block 36_050, last_epoch_block = 35_800 -> only ep 98 is mature)
    snap_early = _snapshot(now_ms=11 * DAY_MS, block=36_050)

    def reader_early(ctx, **kw):
        assert kw.get("include_etao") is True
        return {
            "epoch_miner_emission_rao": 100 * RAO,
            "treasury_current_stake_rao": 10_000 * RAO,
            "staked_by_coldkey": {ck: 500 * RAO for ck in kw["coldkeys"]},
            "owner_coldkey": "ck_owner",
            "owner_hotkeys": ("hk_burn_owner",),
            "last_epoch_block": 35_800,
            "miner_etao_bps": 4100,
        }

    obs_fn_1 = _build_cli_waterfall_observer(_ctx(), policy, ledger, journal_path, chain_reader=reader_early)
    obs_early = obs_fn_1(snap_early, 100)
    assert obs_early.settled_intent_epochs == (98,)

    # Simulate `issue()` committing epoch 100 (including full epoch context for CRIT-03 / M04!)
    with ledger.batch():
        ledger.record_crown_earnings(100, obs_early.crown_credits_by_coldkey)
        ledger.sample_epoch_stakes(100, obs_early.staked_by_coldkey)
        ledger.record_epoch_emission(100, obs_early.epoch_miner_emission_rao)
        ledger.record_epoch_context(
            100, obs_early.treasury_current_stake_rao or 0, obs_early.miner_etao_bps
        )
        ledger.record_settled_intents(obs_early.settled_intent_epochs)

    # Step 2: Later in SAME epoch 100 (block 36_200, last_epoch_block stepped to 36_160 -> ep 99 is now mature,
    # AND live chain emission, treasury stake, eTAO split, and miner stake ALL shifted mid-epoch — CRIT-03 / M04!)
    snap_late = _snapshot(now_ms=11 * DAY_MS + 60_000, block=36_200)

    def reader_late(ctx, **kw):
        return {
            "epoch_miner_emission_rao": 180 * RAO,
            "treasury_current_stake_rao": 49_999 * RAO,
            "staked_by_coldkey": {ck: 999 * RAO for ck in kw["coldkeys"]},
            "owner_coldkey": "ck_owner",
            "owner_hotkeys": ("hk_burn_owner",),
            "last_epoch_block": 36_160,
            "miner_etao_bps": 5000,
        }

    # Re-load ledger from disk (process restart!) and run fresh CLI observer at block 36_200 (still epoch 100!)
    ledger_restarted = HoldBonusLedger(tmp_path / "hold_bonus_ledger.jsonl")
    obs_fn_preview = _build_cli_waterfall_observer(
        _ctx(), policy, ledger_restarted, journal_path, chain_reader=reader_late
    )
    obs_preview = obs_fn_preview(snap_late, 100)
    assert obs_preview.settled_intent_epochs == ()
    assert obs_preview.epoch_miner_emission_rao == 100 * RAO
    assert obs_preview.treasury_current_stake_rao == 10_000 * RAO
    assert obs_preview.miner_etao_bps == 4100
    assert obs_preview.staked_by_coldkey["ck_king_1"] == 500 * RAO

    # Must NOT raise CONFLICTING_EPOCH_CREDIT and MUST match issue()-time inputs!
    preview_targets = compute_waterfall_targets(
        policy,
        wf,
        snap_late,
        {"motor-1.9": Winner("hk_king_1", 10 * DAY_MS)},
        epoch=100,
        hold_ledger=ledger_restarted,
        epoch_miner_emission_rao=obs_preview.epoch_miner_emission_rao,
        treasury_current_stake_rao=obs_preview.treasury_current_stake_rao,
        staked_by_coldkey=obs_preview.staked_by_coldkey,
        crown_credits_by_coldkey=obs_preview.crown_credits_by_coldkey,
        bonus_credits_by_coldkey=obs_preview.bonus_credits_by_coldkey,
        owner_coldkey="ck_owner",
        owner_hotkeys=("hk_burn_owner",),
        publisher_hotkey="hk_publisher",
        miner_etao_bps=obs_preview.miner_etao_bps,
    )
    assert preview_targets["burn"] == 0

    # Step 3: Next epoch 101 -> intent 99 settles cleanly and uses epoch 101's live chain state!
    snap_101 = _snapshot(now_ms=11 * DAY_MS + 5_000_000, block=36_400)
    obs_101 = obs_fn_preview(snap_101, 101)
    assert obs_101.settled_intent_epochs == (99,)
    assert obs_101.miner_etao_bps == 5000


def test_CRIT02_and_H05_sub_quantum_sink_floor_and_required_etao():
    """CRIT-02: Sub-quantum Treasury headroom (`< MIN_POSITIVE_U16_Q12`) never emits a `u16 == 0` sink target;
    instead it flows cleanly into `loyalty_sinks` and compiles without refusal.
    H05: Missing `miner_etao_bps` when `challenge_pool_etao_anchor_bps` is set fails closed."""
    wf = _v7_waterfall()
    policy = _v7_policy(("motor-1.9", "rb-2.0", "ai-cooling-1.0"), wf)
    snap = _snapshot(now_ms=10 * DAY_MS)

    # H05: Omitting miner_etao_bps when anchor is set MUST raise MINER_ETAO_OBSERVATION_REQUIRED
    with pytest.raises(RewardFailure, match="MINER_ETAO_OBSERVATION_REQUIRED"):
        compute_waterfall_targets(
            policy,
            wf,
            snap,
            {"motor-1.9": Winner("hk_king_1", 10 * DAY_MS)},
            epoch=70,
            epoch_miner_emission_rao=200 * RAO,
            treasury_current_stake_rao=10_000 * RAO,
            owner_coldkey="ck_owner",
            owner_hotkeys=("hk_burn_owner",),
            publisher_hotkey="hk_publisher",
            miner_etao_bps=None,
        )

    # CRIT-02: Treasury at 49,999.999999 alpha (only 1,000 rao headroom -> headroom_q12 = 5_000 < MIN_POSITIVE_U16_Q12!)
    targets = compute_waterfall_targets(
        policy,
        wf,
        snap,
        {"motor-1.9": Winner("hk_king_1", 10 * DAY_MS)},
        epoch=71,
        epoch_miner_emission_rao=200 * RAO,
        treasury_current_stake_rao=50_000 * RAO - 1_000,
        owner_coldkey="ck_owner",
        owner_hotkeys=("hk_burn_owner",),
        publisher_hotkey="hk_publisher",
        miner_etao_bps=4100,
    )
    assert targets["treasury"] == []
    assert sum(v for _, v in targets["loyalty"]) == 750_000_000_000
    assert targets["burn"] == 0

    body = {
        "context": asdict(snap.context),
        "route": WATERFALL_LOYALTY_ROUTE,
        "targets": targets,
    }
    plan = compile_targets(
        {"intent": body, "projection": body},
        snap,
        _caps(snap),
        "hk_publisher",
        network="finney",
        spec_version=497,
    )
    assert all(val > 0 for _, val in plan.integers)


def test_sdk_weights_reads_v480_subnet_emission_weights_u64_max(monkeypatch):
    """Subtensor v480+/v497 `SubnetEmissionWeights[netuid]` (`[burn, recycle, owner, validator, miner]`
    summing to `u64::MAX`) yields exact `4100` bps (`18/41/41`) and `5000` bps (`18/32/50`) without
    `u64::MAX` floor-division off-by-one drift."""
    import asyncio
    import bittensor as bt
    from carbon.chain import sdk_weights

    monkeypatch.setattr(sdk_weights, "require_sdk", lambda: None)

    u64_max = (1 << 64) - 1
    current_vec: list[int] = []
    pending_server_holder: list[int] = [0]

    class FakeView:
        async def read(self, kind, *, netuid):
            assert kind == "metagraph" and netuid == 116
            return {"netuid": 116, "alpha_out_emission": 1_000_000_000}

    class FakeClient:
        def __init__(self, endpoint, *, substrate):
            self.endpoint = endpoint

        async def at(self, block):
            return FakeView()

        async def close(self):
            return None

    class FakeSub:
        def __init__(self, *args, **kwargs):
            pass

        async def connect(self):
            return None

        async def close(self):
            return None

        async def block_hash(self, block):
            return GENESIS if block == 0 else BLOCK_HASH

        async def query(self, module, storage_fn, params=None, *, block_hash=None):
            assert module == "SubtensorModule"
            if storage_fn == "SubnetOwner":
                return "ck_owner"
            if storage_fn == "SubnetOwnerHotkey":
                return "hk_burn_owner"
            if storage_fn == "SubnetOwnerCut":
                return 11796  # ~18%
            if storage_fn == "LastEpochBlock":
                return 9_624_900
            if storage_fn == "OwnedHotkeys":
                return ["hk_burn_owner"]
            if storage_fn == "SubnetEmissionWeights":
                assert params == [116]
                return list(current_vec)
            if storage_fn == "PendingServerEmission":
                assert params == [116]
                return pending_server_holder[0]
            raise AssertionError(f"unexpected query {storage_fn}")

        async def runtime_call(self, api, method, params, *, block_hash=None):
            return []

    monkeypatch.setattr(bt, "RpcSubstrate", FakeSub)
    monkeypatch.setattr(bt, "Client", FakeClient)

    # 1. Default 18 / 41 / 41 split in u64::MAX parts (100 elapsed blocks accrued in PendingServerEmission)
    owner_18 = (u64_max * 18) // 100
    val_41 = (u64_max * 41) // 100
    miner_41 = u64_max - owner_18 - val_41
    per_blk_41 = (1_000_000_000 * miner_41) // u64_max
    pending_server_holder[0] = per_blk_41 * 100
    current_vec[:] = [0, 0, owner_18, val_41, miner_41]
    res_41 = asyncio.run(
        sdk_weights.read_waterfall_chain_state(
            _ctx(), block=9_625_000, block_hash=BLOCK_HASH, include_etao=True
        )
    )
    assert res_41["miner_etao_bps"] == 4100
    assert res_41["epoch_miner_emission_rao"] == per_blk_41 * 360

    # 2. Shifted 18 / 32 / 50 eTAO split WITH non-zero gamma share (`sum(slots) < u64::MAX`) ->
    #    denominator remains `EMISSION_WEIGHT_ONE = u64::MAX` (`run_coinbase.rs:331`), never `sum(slots)`!
    gamma_10 = (u64_max * 10) // 100
    owner_18_g = (u64_max * 18) // 100
    val_22_g = (u64_max * 22) // 100
    miner_50 = (u64_max * 50) // 100  # 9_223_372_036_854_775_807
    assert owner_18_g + val_22_g + miner_50 + gamma_10 <= u64_max
    per_blk_50 = (1_000_000_000 * miner_50) // u64_max
    pending_server_holder[0] = per_blk_41 * 100  # First 100 blocks accrued at 41%, remaining 260 at 50%!
    current_vec[:] = [0, 0, owner_18_g, val_22_g, miner_50]
    res_50 = asyncio.run(
        sdk_weights.read_waterfall_chain_state(
            _ctx(), block=9_625_000, block_hash=BLOCK_HASH, include_etao=True
        )
    )
    assert res_50["miner_etao_bps"] == 5000
    assert res_50["epoch_miner_emission_rao"] == per_blk_41 * 100 + per_blk_50 * 260


def test_R3_L4_king_unchallenged_17_days_compiles_cleanly_with_enforce_king_u16_floor():
    """R3-L4: After 17 days unchallenged (16 daily halvings after the 24h full window), a 25% slot's raw Q12
    share (`250_000_000_000 >> 16 = 3_814_697`) drops below `MIN_POSITIVE_U16_Q12` (`7_629_511`).
    With `enforce_king_u16_floor=True` (pinned in `mainnet-winner-v7`), `compile_targets` succeeds with `u16 >= 1`."""
    wf = _v7_waterfall(enforce_king_u16_floor=True)
    policy = _v7_policy(("motor-1.9", "rb-2.0", "ai-cooling-1.0"), wf)
    snap = _snapshot(now_ms=27 * DAY_MS)  # 17 days after clock_ms = 10 * DAY_MS

    targets = compute_waterfall_targets(
        policy,
        wf,
        snap,
        {"motor-1.9": Winner("hk_king_1", 10 * DAY_MS)},
        epoch=120,
        epoch_miner_emission_rao=150 * RAO,
        treasury_current_stake_rao=10_000 * RAO,
        owner_coldkey="ck_owner",
        owner_hotkeys=("hk_burn_owner",),
        publisher_hotkey="hk_publisher",
        miner_etao_bps=4100,
    )
    assert targets["burn"] == 0
    body = {"context": asdict(snap.context), "route": WATERFALL_LOYALTY_ROUTE, "targets": targets}
    plan = compile_targets(
        {"intent": body, "projection": body},
        snap,
        _caps(snap),
        "hk_publisher",
        network="finney",
        spec_version=497,
    )
    assert all(val >= 1 for _, val in plan.integers)


def test_registered_mainnet_winner_v7_policy_invariants_and_live_sn116_sinks():
    """Verify registered `mainnet-winner-v7` loads cleanly from `registry.json`, inherits `mainnet-winner-v6`
    qualification, pins live SN116 Loyalty sinks (`UID 250` @ `9632836` & `UID 251` @ `9632837`), and routes
    100% (`treasury_overflow_bps=0`) of post-bonus overflow to Loyalty with `0%` burn."""
    v6 = load_policy("mainnet-winner-v6")
    v7 = load_policy("mainnet-winner-v7")
    assert v7.digest == "sha256:617031ac7f4afc8b81f96f30239e84c3539cc2e6b68eccabd58f2d67d05c463a"
    assert v7.network == "finney" and v7.netuid == 116
    assert v7.authority == MAINNET_AUTHORITY
    assert v7.challenges == v6.challenges == ("electric-motor-magnetics",)
    assert v7.qualified_sealed == v6.qualified_sealed
    assert v7.share == 250_000_000_000  # 4 x 25% slots

    wf = v7.waterfall
    assert wf is not None
    assert wf.total_slots == 4
    assert wf.route_empty_slots_to_overflow is True
    assert wf.treasury_overflow_bps == 0
    assert wf.challenge_pool_etao_anchor_bps == 4100
    assert wf.enforce_king_u16_floor is True
    assert wf.treasury_sinks == v6.waterfall.treasury_sinks
    assert wf.loyalty_sinks == (
        PinnedTreasurySink(
            hotkey="5E5xnxik8hQE18WS75V8V4Mc2bu8pUGwSq1YekXVwpeBMcfW",
            coldkey="5GL7zk9X9896u8ybV3qUtsVRMhBtTUChKyUtNJYfzsnqeXYz",
            registered_at=9632836,
        ),
        PinnedTreasurySink(
            hotkey="5H3zAmQY7ZKCr32Tvm6fskK4VWQ3MLspJXj31rjFHZ9oDkX8",
            coldkey="5GL7zk9X9896u8ybV3qUtsVRMhBtTUChKyUtNJYfzsnqeXYz",
            registered_at=9632837,
        ),
    )
    assert "5GL7zk9X9896u8ybV3qUtsVRMhBtTUChKyUtNJYfzsnqeXYz" in wf.excluded_coldkeys

    pts = [
        Participant(uid=i, hotkey=f"hk_filler_{i}", coldkey=f"ck_filler_{i}", registered_at=9211242)
        for i in range(500)
    ]
    pts[0] = Participant(uid=0, hotkey="hk_burn_owner", coldkey="5D5RwyMPFaKLwChEcfb5yPA6VENHxJBagcHkP5aztfg8Ynj9", registered_at=9211242)
    pts[1] = Participant(uid=1, hotkey="hk_publisher", coldkey="5D5RwyMPFaKLwChEcfb5yPA6VENHxJBagcHkP5aztfg8Ynj9", registered_at=9211242)
    pts[250] = Participant(uid=250, hotkey="5E5xnxik8hQE18WS75V8V4Mc2bu8pUGwSq1YekXVwpeBMcfW", coldkey="5GL7zk9X9896u8ybV3qUtsVRMhBtTUChKyUtNJYfzsnqeXYz", registered_at=9632836)
    pts[251] = Participant(uid=251, hotkey="5H3zAmQY7ZKCr32Tvm6fskK4VWQ3MLspJXj31rjFHZ9oDkX8", coldkey="5GL7zk9X9896u8ybV3qUtsVRMhBtTUChKyUtNJYfzsnqeXYz", registered_at=9632837)
    pts[354] = Participant(uid=354, hotkey="hk_motor_king", coldkey="5GNT77U8rC81CAzJu6r2FzkwYHiBFEAtiBnVdSE6WAejoGCd", registered_at=9600000)
    pts[498] = Participant(uid=498, hotkey="5EJntfeBXpuJB8Jgss89uFyp468Z3xuBRLppgMPf42EwbgoJ", coldkey="5HVHGgWc1RvFFCkS678oB4DBjR8ZumAiAFsVXDf3aJCNbY8T", registered_at=9597339)
    pts[499] = Participant(uid=499, hotkey="5CtoE4XJ9g9NHXY6Fb8DZy1uxGj5DdLPqkRksMMH5TqGVTwb", coldkey="5HVHGgWc1RvFFCkS678oB4DBjR8ZumAiAFsVXDf3aJCNbY8T", registered_at=9597340)

    live_snap = MetagraphSnapshot(
        context=_ctx(),
        finalized_block=9_632_900,
        block_hash=BLOCK_HASH,
        timestamp_ms=10 * DAY_MS + 3600_000,
        participants=tuple(pts),
    )
    targets = compute_waterfall_targets(
        v7,
        wf,
        live_snap,
        {"electric-motor-magnetics": Winner("hk_motor_king", 10 * DAY_MS)},
        epoch=26758,
        epoch_miner_emission_rao=148 * RAO,
        treasury_current_stake_rao=11_748 * RAO,
        owner_coldkey="5D5RwyMPFaKLwChEcfb5yPA6VENHxJBagcHkP5aztfg8Ynj9",
        owner_hotkeys=("hk_burn_owner",),
        publisher_hotkey="hk_publisher",
        miner_etao_bps=4100,
    )
    assert targets["burn"] == 0
    assert sum(q for _, q in targets["winners"]) == 250_000_000_000
    assert targets["treasury"] == []
    assert sum(q for _, q in targets["loyalty"]) == 750_000_000_000
    assert {pin["hotkey"] for pin, _ in targets["loyalty"]} == {
        "5E5xnxik8hQE18WS75V8V4Mc2bu8pUGwSq1YekXVwpeBMcfW",
        "5H3zAmQY7ZKCr32Tvm6fskK4VWQ3MLspJXj31rjFHZ9oDkX8",
    }



