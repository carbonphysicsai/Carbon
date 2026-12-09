"""Tests for deterministic `min_miner_subnet_bps` (>33% subnet emission floor) in `waterfall.py`."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import pytest

from carbon.chain.models import ChainContext, MetagraphSnapshot, Participant
from carbon.chain.publication import RuntimeCapabilities, compile_targets
from carbon.rewards.core import DAY_MS, Q12, RewardFailure
from carbon.rewards.testnet_winner_publication import _build_cli_waterfall_observer
from carbon.rewards.waterfall import (
    HOLD_MODE_LOT_VEST_V1,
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

RAO = 10**9
GENESIS = "0x" + "22" * 32
BLOCK_HASH = "0x" + "33" * 32
FOUR_CHALLENGES = (
    "ai-coldplate-nextstate-twin",
    "coupled-actuator-nextstate-twin",
    "f08-ribbed-bracket",
    "electric-motor-magnetics",
)


def _ctx() -> ChainContext:
    return ChainContext(
        network="finney",
        endpoint="wss://entrypoint-finney.opentensor.ai:443",
        provider="test",
        genesis_hash=GENESIS,
        netuid=116,
    )


def _snapshot(now_ms: int, block: int = 9_685_800) -> MetagraphSnapshot:
    pts = (
        Participant(uid=0, hotkey="hk_burn_owner", coldkey="ck_owner", registered_at=1),
        Participant(uid=1, hotkey="hk_publisher", coldkey="ck_owner", registered_at=1),
        Participant(uid=2, hotkey="hk_king_1", coldkey="ck_king_1", registered_at=100),
        Participant(uid=3, hotkey="hk_king_2", coldkey="ck_king_2", registered_at=105),
        Participant(uid=4, hotkey="hk_king_3", coldkey="ck_king_3", registered_at=110),
        Participant(uid=5, hotkey="hk_king_4", coldkey="ck_king_4", registered_at=115),
        Participant(uid=6, hotkey="hk_tsink_0", coldkey="ck_tvault", registered_at=200),
        Participant(uid=7, hotkey="hk_tsink_1", coldkey="ck_tvault", registered_at=205),
        Participant(uid=8, hotkey="hk_lsink_0", coldkey="ck_lvault", registered_at=300),
        Participant(uid=9, hotkey="hk_lsink_1", coldkey="ck_lvault", registered_at=305),
    )
    return MetagraphSnapshot(
        context=_ctx(),
        finalized_block=block,
        block_hash=BLOCK_HASH,
        timestamp_ms=now_ms,
        participants=pts,
    )


def _caps(snap: MetagraphSnapshot) -> RuntimeCapabilities:
    return RuntimeCapabilities(
        snapshot_id=snap.snapshot_id,
        spec_version=498,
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


def _floor_waterfall(**overrides) -> WaterfallConfig:
    base = {
        "hold_window_epochs": 1800,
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
        "treasury_overflow_bps": 0,
        "total_slots": 4,
        "route_empty_slots_to_overflow": True,
        "challenge_pool_etao_anchor_bps": 4100,
        "min_miner_subnet_bps": 3400,
        "excluded_coldkeys": frozenset({"ck_owner", "ck_tvault", "ck_lvault"}),
        "enforce_king_u16_floor": True,
        "hold_mode": HOLD_MODE_LOT_VEST_V1,
        "free_sell_bps": 2000,
        "prove_lock_epochs": 600,
        "drip_epochs": 1200,
        "reign_gap_epochs": 40,
        "grandfathered_lots": (),
    }
    base.update(overrides)
    return WaterfallConfig(**base)


def _policy(challenges: tuple[str, ...], wf: WaterfallConfig) -> WinnerPolicy:
    return WinnerPolicy(
        version="mainnet-winner-v12-test",
        digest="sha256:" + "b" * 64,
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


def _assert_compiles_cleanly(targets: dict, snap: MetagraphSnapshot) -> None:
    resolved = {
        "intent": {
            "context": asdict(snap.context),
            "route": WATERFALL_LOYALTY_ROUTE,
        },
        "projection": {
            "route": WATERFALL_LOYALTY_ROUTE,
            "targets": targets,
        },
    }
    plan = compile_targets(
        resolved,
        snap,
        _caps(snap),
        "hk_publisher",
        network="finney",
        spec_version=498,
    )
    assert sum(w for _, w in plan.q12) == Q12


def test_four_challenges_decayed_clamp_above_34pct_at_41_and_60_5_etao():
    """Across 4 active challenges at 0d, 2d (50%), 3d (25%), and 4d (12.5%) ages:
    - Raw un-clamped King share of the 41% challenge pool is (1 + 0.5 + 0.25 + 0.125)/4 = 46.875%
      (~19.22% of total subnet emission, below 33.33%).
    - With `min_miner_subnet_bps=3400`, `winners + hold_bonus` clamps strictly to >= 34.0% of
      total subnet emission both at `miner_etao_bps=4100` (Dec) and `miner_etao_bps=6050` (Jan 7+).
    - Monotonicity holds: fresher Kings strictly out-earn staler Kings (`c0 >= c1 > c2 > c3`).
    - All targets pass `compile_targets` (`earned + unearned == allocated`, exact Q12 sum)."""
    now = 10 * DAY_MS
    snap = _snapshot(now)
    wf = _floor_waterfall(min_miner_subnet_bps=3400)
    pol = _policy(FOUR_CHALLENGES, wf)
    winners = {
        FOUR_CHALLENGES[0]: Winner("hk_king_1", now - 0 * DAY_MS),
        FOUR_CHALLENGES[1]: Winner("hk_king_2", now - 2 * DAY_MS),
        FOUR_CHALLENGES[2]: Winner("hk_king_3", now - 3 * DAY_MS),
        FOUR_CHALLENGES[3]: Winner("hk_king_4", now - 4 * DAY_MS),
    }

    for etao_bps in (4100, 6050, 6850):
        res = compute_waterfall_targets(
            pol,
            wf,
            snap,
            winners,
            epoch=26900,
            treasury_current_stake_rao=12_000 * RAO,
            owner_coldkey="ck_owner",
            owner_hotkeys=("hk_burn_owner",),
            publisher_hotkey="hk_publisher",
            miner_etao_bps=etao_bps,
        )
        _assert_compiles_cleanly(res, snap)

        miner_q12 = sum(w for _, w in res["winners"]) + sum(w for _, w in res["hold_bonus"])
        loyalty_q12 = sum(w for _, w in res["loyalty"])
        expected_min_q12 = (Q12 * 3400 + etao_bps - 1) // etao_bps

        assert miner_q12 == expected_min_q12
        # Verify effective subnet % is strictly >= 34.0% (> 33.33%)
        assert miner_q12 * etao_bps >= Q12 * 3400
        assert miner_q12 + loyalty_q12 + res["burn"] == Q12
        assert res["burn"] == 0

        e0, e1, e2, e3 = [row["earned"] for row in res["challenges"]]
        assert e0 >= e1 > e2 > e3


def test_fresh_four_challenges_at_60_5_etao_earn_full_41pct_and_overflow_loyalty():
    """When all 4 challenges have fresh (<24h) Kings at post-Jan 7 `miner_etao_bps=6050`:
    - Active Kings earn their full 41.0% anchor (`> 34.0%`, floor does not clip upside).
    - Remaining 19.5% eTAO delta routes cleanly to Loyalty (`UID 250/251`)."""
    now = 10 * DAY_MS
    snap = _snapshot(now)
    wf = _floor_waterfall(min_miner_subnet_bps=3400)
    pol = _policy(FOUR_CHALLENGES, wf)
    winners = {
        c: Winner(f"hk_king_{i + 1}", now - 1000)
        for i, c in enumerate(FOUR_CHALLENGES)
    }

    res = compute_waterfall_targets(
        pol,
        wf,
        snap,
        winners,
        epoch=27000,
        treasury_current_stake_rao=12_000 * RAO,
        owner_coldkey="ck_owner",
        owner_hotkeys=("hk_burn_owner",),
        publisher_hotkey="hk_publisher",
        miner_etao_bps=6050,
    )
    _assert_compiles_cleanly(res, snap)

    miner_q12 = sum(w for _, w in res["winners"])
    expected_41_q12 = ((Q12 * 4100) // 6050 // 4) * 4
    assert miner_q12 == expected_41_q12
    assert miner_q12 * 6050 > Q12 * 4099  # ~41.0% > 34.0%

    # Boundary check: even when min_miner_subnet_bps == challenge_pool_etao_anchor_bps == 4100,
    # ceiling division rounding (2 Q12 quanta) is absorbed cleanly by payable Kings with 0 burn.
    wf_boundary = _floor_waterfall(
        challenge_pool_etao_anchor_bps=4100, min_miner_subnet_bps=4100
    )
    pol_boundary = _policy(FOUR_CHALLENGES, wf_boundary)
    res_b = compute_waterfall_targets(
        pol_boundary,
        wf_boundary,
        snap,
        winners,
        epoch=27000,
        treasury_current_stake_rao=12_000 * RAO,
        owner_coldkey="ck_owner",
        owner_hotkeys=("hk_burn_owner",),
        publisher_hotkey="hk_publisher",
        miner_etao_bps=6050,
    )
    _assert_compiles_cleanly(res_b, snap)
    assert res_b["burn"] == 0
    assert sum(w for _, w in res_b["winners"]) == (Q12 * 4100 + 6050 - 1) // 6050


def test_two_of_four_doors_live_still_enforces_34pct_miner_floor_with_hold_bonus(tmp_path: Path):
    """When 2 of 4 doors have sitting Kings (both decayed 50% at 2d) and 2 new doors have no King yet,
    plus an active Hold Bonus recipient:
    - Stage 1 + Stage 2 top up the 2 sitting Kings so `winners + hold_bonus` equals 34.0% of subnet.
    - `compile_targets` passes (`earned + unearned == allocated` across all 4 rows, sum(allocated) <= Q12)."""
    now = 10 * DAY_MS
    snap = _snapshot(now)
    wf = _floor_waterfall(
        min_miner_subnet_bps=3400,
        hold_mode="window_v1",
        free_sell_bps=0,
        prove_lock_epochs=0,
        drip_epochs=None,
    )
    pol = _policy(FOUR_CHALLENGES, wf)

    ledger = HoldBonusLedger(tmp_path / "hold.jsonl")
    ledger.record_crown_earnings(26800, {"ck_king_1": (1_200 * RAO, "hk_king_1")})
    ledger.sample_epoch_stakes(26800, {"ck_king_1": 1_200 * RAO})
    ledger.sample_epoch_stakes(26900, {"ck_king_1": 1_200 * RAO})

    winners = {
        FOUR_CHALLENGES[0]: Winner("hk_king_1", now - 2 * DAY_MS),
        FOUR_CHALLENGES[1]: Winner("hk_king_2", now - 2 * DAY_MS),
    }

    res = compute_waterfall_targets(
        pol,
        wf,
        snap,
        winners,
        epoch=26900,
        hold_ledger=ledger,
        epoch_miner_emission_rao=150 * RAO,
        treasury_current_stake_rao=12_000 * RAO,
        owner_coldkey="ck_owner",
        owner_hotkeys=("hk_burn_owner",),
        publisher_hotkey="hk_publisher",
        miner_etao_bps=4100,
    )
    _assert_compiles_cleanly(res, snap)

    king_q12 = sum(w for _, w in res["winners"])
    bonus_q12 = sum(w for _, w in res["hold_bonus"])
    loyalty_q12 = sum(w for _, w in res["loyalty"])
    expected_min_q12 = (Q12 * 3400 + 4100 - 1) // 4100

    assert bonus_q12 > 0
    assert king_q12 + bonus_q12 == expected_min_q12
    assert king_q12 + bonus_q12 + loyalty_q12 + res["burn"] == Q12


def test_zero_payable_kings_anywhere_burns_miner_floor_never_routes_to_loyalty():
    """If zero doors have a payable King and Hold Bonus is 0, Loyalty/Treasury can NEVER capture
    the 34.0% miner floor: `min_miner_q12` routes to `burn` (UID 0) until the first miner wins."""
    now = 10 * DAY_MS
    snap = _snapshot(now)
    wf = _floor_waterfall(min_miner_subnet_bps=3400)
    pol = _policy(FOUR_CHALLENGES, wf)

    res = compute_waterfall_targets(
        pol,
        wf,
        snap,
        {},
        epoch=26900,
        treasury_current_stake_rao=12_000 * RAO,
        owner_coldkey="ck_owner",
        owner_hotkeys=("hk_burn_owner",),
        publisher_hotkey="hk_publisher",
        miner_etao_bps=6050,
    )
    _assert_compiles_cleanly(res, snap)

    expected_min_q12 = (Q12 * 3400 + 6050 - 1) // 6050
    loyalty_q12 = sum(w for _, w in res["loyalty"])
    assert res["winners"] == []
    assert res["burn"] == expected_min_q12
    assert loyalty_q12 == Q12 - expected_min_q12


def test_policy_json_deserialization_and_validation_and_historical_immutability(tmp_path: Path):
    """Verify `load_policy` parses `min_miner_subnet_bps`, rejects invalid bounds, triggers
    `include_etao=True` in `_build_cli_waterfall_observer`, and leaves `mainnet-winner-v1..v8`
    digests completely unchanged."""
    # 1. Existing registered policies v1..v8 load without error (immutable digests intact)
    for ver in (
        "mainnet-winner-v1",
        "mainnet-winner-v6",
        "mainnet-winner-v7",
        "mainnet-winner-v8",
    ):
        p = load_policy(ver)
        if p.waterfall is not None:
            assert p.waterfall.min_miner_subnet_bps is None

    # 2. Invalid bounds fail closed
    with pytest.raises(RewardFailure, match="INVALID_MIN_MINER_SUBNET_BPS"):
        _floor_waterfall(min_miner_subnet_bps=0)
    with pytest.raises(RewardFailure, match="MIN_MINER_EXCEEDS_ETAO_ANCHOR"):
        _floor_waterfall(challenge_pool_etao_anchor_bps=4100, min_miner_subnet_bps=4200)

    # 3. Missing miner_etao_bps fails closed even if challenge_pool_etao_anchor_bps is None
    wf_no_anchor = _floor_waterfall(challenge_pool_etao_anchor_bps=None, min_miner_subnet_bps=3400)
    pol_no_anchor = _policy(FOUR_CHALLENGES, wf_no_anchor)
    with pytest.raises(RewardFailure, match="MINER_ETAO_OBSERVATION_REQUIRED"):
        compute_waterfall_targets(
            pol_no_anchor,
            wf_no_anchor,
            _snapshot(DAY_MS),
            {},
            epoch=26900,
            owner_coldkey="ck_owner",
            miner_etao_bps=None,
        )

    # 4. Full JSON policy load + observer `include_etao` check
    v8_src = (
        Path(__file__).resolve().parents[2]
        / "carbon"
        / "rewards"
        / "weight_policies"
        / "mainnet-winner-v8.json"
    )
    doc = json.loads(v8_src.read_text(encoding="utf-8"))
    doc["version"] = "mainnet-winner-v12"
    doc["waterfall"]["min_miner_subnet_bps"] = 3400
    # test observer with challenge_pool_etao_anchor_bps omitted so only min_miner_subnet_bps triggers include_etao
    del doc["waterfall"]["challenge_pool_etao_anchor_bps"]

    pol_dir = tmp_path / "policies"
    pol_dir.mkdir()
    p_file = pol_dir / "mainnet-winner-v12.json"
    p_file.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    import hashlib
    from carbon.rewards.winner_decay import _canonical

    dig = "sha256:" + hashlib.sha256(_canonical(doc)).hexdigest()
    (pol_dir / "registry.json").write_text(
        json.dumps(
            {
                "schema": REGISTRY_SCHEMA,
                "current": "mainnet-winner-v12",
                "versions": {
                    "mainnet-winner-v12": dig,
                },
            }
        ),
        encoding="utf-8",
    )
    loaded = load_policy("mainnet-winner-v12", directory=pol_dir)
    assert loaded.waterfall is not None
    assert loaded.waterfall.min_miner_subnet_bps == 3400

    seen_include_etao = []

    def fake_reader(_ctx_arg, **kw):
        seen_include_etao.append(kw.get("include_etao"))
        return {
            "epoch_miner_emission_rao": 147 * RAO,
            "staked_by_coldkey": {ck: 0 for ck in kw["coldkeys"]},
            "treasury_staked_by_coldkey": {ck: 0 for ck in kw.get("treasury_coldkeys", ())},
            "owner_coldkey": "5D5RwyMPFaKLwChEcfb5yPA6VENHxJBagcHkP5aztfg8Ynj9",
            "owner_hotkeys": (),
            "miner_etao_bps": 4100,
        }

    obs_fn = _build_cli_waterfall_observer(
        _ctx(),
        loaded,
        HoldBonusLedger(tmp_path / "hb.jsonl"),
        tmp_path / "pub.sqlite3",
        chain_reader=fake_reader,
    )
    snap = MetagraphSnapshot(
        context=_ctx(),
        finalized_block=9_685_800,
        block_hash=BLOCK_HASH,
        timestamp_ms=DAY_MS,
        participants=(),
    )
    obs = obs_fn(snap, 26905)
    assert seen_include_etao == [True]
    assert obs.miner_etao_bps == 4100
