"""Comprehensive tests for `mainnet-winner-v7` (`lot_vest_v1` Hold Bonus + `GrandfatheredCrownLot`)."""

from __future__ import annotations

import json
import shutil
from fractions import Fraction

import pytest

from carbon.chain.models import ChainContext, MetagraphSnapshot, Participant
from carbon.rewards import winner_decay as wd
from carbon.rewards.core import DAY_MS, Q12, RewardFailure
from carbon.rewards.testnet_winner_publication import (
    _build_cli_waterfall_observer,
)
from carbon.rewards.waterfall import (
    HOLD_MODE_LOT_VEST_V1,
    HOLD_MODE_WINDOW_V1,
    GrandfatheredCrownLot,
    HoldBonusLedger,
    PinnedTreasurySink,
    WaterfallConfig,
    compute_waterfall_targets,
    lot_vest_reign_multiplier,
)
from carbon.rewards.winner_decay import Winner, load_policy

RAO = 10**9
GENESIS = "0x" + "22" * 32
BLOCK_HASH = "0x" + "33" * 32

UID354_COLDKEY = "5GNT77U8rC81CAzJu6r2FzkwYHiBFEAtiBnVdSE6WAejoGCd"
UID354_HOTKEY = "5HKf8RVX7tzCZGf4vmpSFpmetFNxaRcdd3R36rN6UjQ3CLjx"
UID354_CLEAN_START_EPOCH = 26659
UID354_INITIAL_CROWN_RAO = 147_613_555_174
VAULT_COLDKEY = "5HVHGgWc1RvFFCkS678oB4DBjR8ZumAiAFsVXDf3aJCNbY8T"
OWNER_COLDKEY = "5D5RwyMPFaKLwChEcfb5yPA6VENHxJBagcHkP5aztfg8Ynj9"


def _ctx(network: str = "finney", netuid: int = 116) -> ChainContext:
    return ChainContext(
        network=network,
        endpoint="wss://entrypoint-finney.opentensor.ai:443",
        provider="test",
        genesis_hash=GENESIS,
        netuid=netuid,
    )


def _snapshot(now_ms: int, block: int = 10_000_000) -> MetagraphSnapshot:
    participants = [
        Participant(
            uid=0, hotkey="hk_burn_owner", coldkey=OWNER_COLDKEY, registered_at=1
        ),
        Participant(
            uid=1, hotkey="hk_publisher", coldkey="ck_validator", registered_at=1
        ),
        Participant(uid=2, hotkey="hk_king", coldkey="ck_king", registered_at=100),
        Participant(
            uid=3, hotkey="hk_loyal_1", coldkey="ck_loyal_1", registered_at=110
        ),
        Participant(
            uid=4, hotkey="hk_loyal_2", coldkey="ck_loyal_2", registered_at=120
        ),
    ]
    for uid in range(5, 500):
        if uid == 354:
            participants.append(
                Participant(
                    uid=354,
                    hotkey=UID354_HOTKEY,
                    coldkey=UID354_COLDKEY,
                    registered_at=9_579_291,
                )
            )
        elif uid == 498:
            participants.append(
                Participant(
                    uid=498,
                    hotkey="5EJntfeBXpuJB8Jgss89uFyp468Z3xuBRLppgMPf42EwbgoJ",
                    coldkey=VAULT_COLDKEY,
                    registered_at=9_597_339,
                )
            )
        elif uid == 499:
            participants.append(
                Participant(
                    uid=499,
                    hotkey="5CtoE4XJ9g9NHXY6Fb8DZy1uxGj5DdLPqkRksMMH5TqGVTwb",
                    coldkey=VAULT_COLDKEY,
                    registered_at=9_597_340,
                )
            )
        else:
            participants.append(
                Participant(
                    uid=uid,
                    hotkey=f"hk_filler_{uid}",
                    coldkey=f"ck_filler_{uid}",
                    registered_at=1,
                )
            )
    return MetagraphSnapshot(
        context=_ctx(),
        finalized_block=block,
        block_hash=BLOCK_HASH,
        timestamp_ms=now_ms,
        participants=tuple(participants),
    )


def _lot_vest_cfg(**overrides) -> WaterfallConfig:
    base = {
        "hold_window_epochs": 1800,
        "hold_cap_q12": 400_000_000_000,
        "window_bonus_rate_bps": 5000,
        "zero_bonus_sold_bps": 5000,
        "treasury_sinks": (
            PinnedTreasurySink(
                "5EJntfeBXpuJB8Jgss89uFyp468Z3xuBRLppgMPf42EwbgoJ",
                VAULT_COLDKEY,
                9_597_339,
            ),
            PinnedTreasurySink(
                "5CtoE4XJ9g9NHXY6Fb8DZy1uxGj5DdLPqkRksMMH5TqGVTwb",
                VAULT_COLDKEY,
                9_597_340,
            ),
        ),
        "treasury_stake_cap_rao": 50_000 * RAO,
        "excluded_coldkeys": frozenset({OWNER_COLDKEY, VAULT_COLDKEY}),
        "enforce_king_u16_floor": False,
        "hold_mode": HOLD_MODE_LOT_VEST_V1,
        "free_sell_bps": 2000,
        "prove_lock_epochs": 600,
        "drip_epochs": 1200,
        "reign_gap_epochs": 40,
        "grandfathered_lots": (),
    }
    base.update(overrides)
    return WaterfallConfig(**base)


def _assert_waterfall_conserves_q12(targets: dict) -> None:
    total = (
        sum(v for _, v in targets["winners"])
        + sum(v for _, v in targets["hold_bonus"])
        + sum(v for _, v in targets["treasury"])
        + targets["burn"]
    )
    assert total == Q12


# ---------------------------------------------------------------------------
# 1. Backward Compatibility (v5 / v6 Unchanged) + v6 <-> v7 <-> v6 Replay
# ---------------------------------------------------------------------------


def test_v5_v6_unchanged_v7_registered_and_seamless_v6_v7_v6_replay(tmp_path):
    v5 = load_policy("mainnet-winner-v5")
    v6 = load_policy("mainnet-winner-v6")
    v7 = load_policy("mainnet-winner-v7")

    assert (
        v5.digest
        == "sha256:6e0c72a46f4bc8f7d3dcee359ba053e4ad469345d4c7da30a442d19dc0892836"
    )
    assert (
        v6.digest
        == "sha256:e98a48db7be3be36136ed6ae3e9fe862695a1b8b3bb76efdce90c6411811592f"
    )
    assert (
        v7.digest
        == "sha256:7496653bd034371f1ed247eb3f4ef2938b6276d0f899c3d855c81e37240421cb"
    )
    assert v5.waterfall is not None and v5.waterfall.hold_mode == HOLD_MODE_WINDOW_V1
    assert v6.waterfall is not None and v6.waterfall.hold_mode == HOLD_MODE_WINDOW_V1
    assert v7.waterfall is not None and v7.waterfall.hold_mode == HOLD_MODE_LOT_VEST_V1
    assert v7.waterfall.prove_lock_epochs == 600
    assert v7.waterfall.effective_drip_epochs == 1200
    assert v7.waterfall.hold_window_epochs == 1800
    assert v7.waterfall.free_sell_bps == 2000
    assert v7.waterfall.zero_bonus_sold_bps == 5000
    assert v7.waterfall.window_bonus_rate_bps == 5000
    assert v7.waterfall.reign_gap_epochs == 40
    assert v7.waterfall.hold_cap_q12 == 400_000_000_000
    assert v7.waterfall.treasury_stake_cap_rao == 50_000 * RAO
    assert v7.waterfall.grandfathered_lots == (
        GrandfatheredCrownLot(
            coldkey=UID354_COLDKEY,
            hotkey=UID354_HOTKEY,
            clean_hold_start_epoch=UID354_CLEAN_START_EPOCH,
            initial_crown_rao=UID354_INITIAL_CROWN_RAO,
        ),
    )

    # Seamless v6 -> v7 -> v6 replay over the exact same hold_bonus_ledger.jsonl without schema changes
    ledger_path = tmp_path / "hold_bonus_ledger.jsonl"
    ledger = HoldBonusLedger(ledger_path)
    try:
        ledger.record_crown_earnings(10, {"ck_loyal_1": (1_200 * RAO, "hk_loyal_1")})
        ledger.sample_epoch_stakes(10, {"ck_loyal_1": 1_200 * RAO})
        ledger.record_epoch_emission(10, 100 * RAO)
        ledger.record_settled_intents((9,))
    finally:
        ledger.close()

    allowed_kinds = {
        "crown_credit.v1",
        "bonus_credit.v1",
        "stake_sample.v1",
        "epoch_emission.v1",
        "settled_intent.v1",
    }
    kinds_written = {
        json.loads(line)["kind"] for line in ledger_path.read_text().splitlines()
    }
    assert kinds_written <= allowed_kinds

    t0 = 1_700_000_000_000
    snap = _snapshot(t0 + DAY_MS)
    reloaded = HoldBonusLedger(ledger_path)
    try:
        # v6 works cleanly before switch
        t_v6_before = compute_waterfall_targets(
            v6,
            v6.waterfall,
            snap,
            {"electric-motor-magnetics": Winner("hk_king", t0)},
            epoch=10,
            hold_ledger=reloaded,
            epoch_miner_emission_rao=100 * RAO,
            treasury_current_stake_rao=1_000 * RAO,
            owner_coldkey=OWNER_COLDKEY,
            owner_hotkeys=("hk_burn_owner",),
            publisher_hotkey="hk_publisher",
        )
        assert len(t_v6_before["hold_bonus"]) == 1
        _assert_waterfall_conserves_q12(t_v6_before)

        # Switch to v7 on the exact same ledger (epoch 10 is inside prove lock -> 0 drip)
        t_v7 = compute_waterfall_targets(
            v7,
            v7.waterfall,
            snap,
            {"electric-motor-magnetics": Winner("hk_king", t0)},
            epoch=10,
            hold_ledger=reloaded,
            epoch_miner_emission_rao=100 * RAO,
            treasury_current_stake_rao=1_000 * RAO,
            owner_coldkey=OWNER_COLDKEY,
            owner_hotkeys=("hk_burn_owner",),
            publisher_hotkey="hk_publisher",
        )
        assert t_v7["hold_bonus"] == []
        _assert_waterfall_conserves_q12(t_v7)

        # Emergency rollback back to v6 produces identical v6 output!
        t_v6_after = compute_waterfall_targets(
            v6,
            v6.waterfall,
            snap,
            {"electric-motor-magnetics": Winner("hk_king", t0)},
            epoch=10,
            hold_ledger=reloaded,
            epoch_miner_emission_rao=100 * RAO,
            treasury_current_stake_rao=1_000 * RAO,
            owner_coldkey=OWNER_COLDKEY,
            owner_hotkeys=("hk_burn_owner",),
            publisher_hotkey="hk_publisher",
        )
        assert t_v6_after == t_v6_before
    finally:
        reloaded.close()


def test_malformed_lot_vest_configs_and_policy_json_fail_closed(tmp_path):
    with pytest.raises(RewardFailure, match="INVALID_HOLD_MODE"):
        _lot_vest_cfg(hold_mode="bad_mode")
    with pytest.raises(RewardFailure, match="INVALID_HOLD_MODE"):
        WaterfallConfig(
            hold_window_epochs=600,
            hold_cap_q12=400_000_000_000,
            window_bonus_rate_bps=5000,
            zero_bonus_sold_bps=5000,
            treasury_sinks=(),
            treasury_stake_cap_rao=0,
            hold_mode=HOLD_MODE_WINDOW_V1,
            free_sell_bps=2000,
        )
    with pytest.raises(RewardFailure, match="INVALID_FREE_SELL_BPS"):
        _lot_vest_cfg(free_sell_bps=5000)
    with pytest.raises(RewardFailure, match="INVALID_GRANDFATHERED_LOT"):
        _lot_vest_cfg(
            grandfathered_lots=(
                GrandfatheredCrownLot(UID354_COLDKEY, UID354_HOTKEY, 10, 100),
                GrandfatheredCrownLot(UID354_COLDKEY, UID354_HOTKEY, 11, 200),
            )
        )

    # Policy JSON missing a lot_vest_v1 field or mixing extra field raises WEIGHT_POLICY_MALFORMED
    import hashlib

    copy = tmp_path / "policies"
    shutil.copytree(wd.POLICY_DIR, copy)
    doc_path = copy / "mainnet-winner-v7.json"
    doc = json.loads(doc_path.read_text())
    del doc["waterfall"]["free_sell_bps"]
    doc_path.write_text(json.dumps(doc))
    reg = json.loads((copy / "registry.json").read_text())
    reg["versions"]["mainnet-winner-v7"] = (
        "sha256:" + hashlib.sha256(wd._canonical(doc)).hexdigest()
    )
    (copy / "registry.json").write_text(json.dumps(reg))
    with pytest.raises(RewardFailure, match="WEIGHT_POLICY_MALFORMED"):
        load_policy("mainnet-winner-v7", directory=copy)


# ---------------------------------------------------------------------------
# 2. Lifecycle: Prove 30 -> Drip 60 -> Graduate at 90
# ---------------------------------------------------------------------------


def test_prove_30_drip_60_graduate_at_90(tmp_path):
    cfg = _lot_vest_cfg()
    ledger = HoldBonusLedger(tmp_path / "hold.jsonl")
    try:
        # 1,200 alpha Crown -> +50% target = 600 alpha over 1,200 epochs = 0.5 alpha/epoch
        ledger.record_crown_earnings(10, {"ck_loyal_1": (1_200 * RAO, "hk_loyal_1")})
        ledger.sample_epoch_stakes(10, {"ck_loyal_1": 1_200 * RAO})

        # Age 0 (epoch 10) and Age 599 (epoch 609): strict 0 drip
        s10 = ledger.lot_vest_status("ck_loyal_1", 10, cfg)
        assert s10 is not None
        assert s10.eligible_principal_rao == 1_200 * RAO
        assert s10.dripping_principal_rao == 0
        assert s10.desired_bonus_exact == Fraction(0)
        assert s10.unpaid_bonus_rao == 0

        ledger.sample_epoch_stakes(609, {"ck_loyal_1": 1_200 * RAO})
        s609 = ledger.lot_vest_status("ck_loyal_1", 609, cfg)
        assert s609 is not None and s609.desired_bonus_exact == Fraction(0)

        # Replay 1,200 epochs cleanly: 610..1809 (age 600..1799) -> exact 0.5 alpha each epoch
        total_paid = 0
        with ledger.batch():
            for ep in range(610, 1810):
                ledger.sample_epoch_stakes(ep, {"ck_loyal_1": 1_200 * RAO + total_paid})
                st = ledger.lot_vest_status("ck_loyal_1", ep, cfg)
                assert st is not None
                assert st.desired_bonus_exact == Fraction(RAO // 2)
                assert st.unpaid_bonus_rao == (600 * RAO) - total_paid
                ledger.record_bonus_earnings(
                    ep, {"ck_loyal_1": (RAO // 2, "hk_loyal_1")}
                )
                total_paid += RAO // 2

        assert total_paid == 600 * RAO

        # Epoch 1810 (age 1800 = graduation): 0 drip forever!
        ledger.sample_epoch_stakes(1810, {"ck_loyal_1": 1_800 * RAO})
        s1810 = ledger.lot_vest_status("ck_loyal_1", 1810, cfg)
        assert s1810 is not None
        assert s1810.desired_bonus_exact == Fraction(0)
        assert s1810.unpaid_bonus_rao == 0
        assert s1810.graduated_reigns_count == 1
        assert s1810.active_reigns_count == 0
    finally:
        ledger.close()


# ---------------------------------------------------------------------------
# 3. Target Carry-Over on Pro-Rata Cap Throttling (Single & Multi-Lot)
# ---------------------------------------------------------------------------


def test_target_carry_over_across_throttled_cap_never_exceeds_target(tmp_path):
    cfg = _lot_vest_cfg(
        prove_lock_epochs=5,
        drip_epochs=10,
        hold_window_epochs=15,
        hold_cap_q12=50_000_000_000,  # 5% of Q12 cap -> throttles!
    )
    policy = load_policy("mainnet-winner-v7")
    t0 = 1_700_000_000_000
    snap = _snapshot(t0 + DAY_MS)  # 50% decayed = 5e11, so hold_cap_q12 (5%) binds!
    ledger = HoldBonusLedger(tmp_path / "hold.jsonl")
    try:
        # 2,000 alpha Crown -> target = 1,000 alpha -> uncapped drip = 100 alpha/epoch.
        # At emission = 100 alpha, hold_cap_q12 (5%) allows only 5 alpha/epoch settled!
        ledger.record_crown_earnings(0, {"ck_loyal_1": (2_000 * RAO, "hk_loyal_1")})
        ledger.sample_epoch_stakes(0, {"ck_loyal_1": 2_000 * RAO})

        paid = 0
        # Run 205 epochs starting at ep=5 (long past born + 5 + 10 = 15!)
        for ep in range(5, 220):
            ledger.sample_epoch_stakes(ep, {"ck_loyal_1": 2_000 * RAO + paid})
            targets = compute_waterfall_targets(
                policy,
                cfg,
                snap,
                {"electric-motor-magnetics": Winner("hk_king", t0)},
                epoch=ep,
                hold_ledger=ledger,
                epoch_miner_emission_rao=100 * RAO,
                treasury_current_stake_rao=1_000 * RAO,
                owner_coldkey=OWNER_COLDKEY,
                owner_hotkeys=("hk_burn_owner",),
                publisher_hotkey="hk_publisher",
            )
            _assert_waterfall_conserves_q12(targets)
            if not targets["hold_bonus"]:
                assert paid == 1_000 * RAO
                break
            w_q12 = targets["hold_bonus"][0][1]
            assert w_q12 <= 50_000_000_000
            settled_rao = (100 * RAO * w_q12) // Q12
            ledger.record_bonus_earnings(
                ep, {"ck_loyal_1": (settled_rao, "hk_loyal_1")}
            )
            paid += settled_rao
        else:
            pytest.fail("Carry-over never completed")

        assert paid == 1_000 * RAO
        # Next epoch remains permanently 0
        ledger.sample_epoch_stakes(ep + 1, {"ck_loyal_1": 2_000 * RAO + paid})
        after = ledger.lot_vest_status("ck_loyal_1", ep + 1, cfg)
        assert after is not None and after.desired_bonus_exact == Fraction(0)
        assert after.unpaid_bonus_rao == 0
    finally:
        ledger.close()


def test_parallel_halving_lots_distribute_settled_bonus_evenly_oldest_first(tmp_path):
    """Multi-day halving Reign (Day 1 = 1,200 α, Day 2 = 600 α) pays both lots evenly so
    neither lot steals the other's drip schedule."""
    cfg = _lot_vest_cfg(prove_lock_epochs=10, drip_epochs=10, hold_window_epochs=20)
    ledger = HoldBonusLedger(tmp_path / "hold.jsonl")
    try:
        ledger.record_crown_earnings(0, {"ck_loyal_1": (1_200 * RAO, "hk_loyal_1")})
        ledger.sample_epoch_stakes(0, {"ck_loyal_1": 1_200 * RAO})
        ledger.record_crown_earnings(1, {"ck_loyal_1": (600 * RAO, "hk_loyal_1")})
        ledger.sample_epoch_stakes(1, {"ck_loyal_1": 1_800 * RAO})

        # At ep=10: only Lot 0 (born=0) drips 60 α (600 / 10). Credit it at ep=10.
        ledger.sample_epoch_stakes(10, {"ck_loyal_1": 1_800 * RAO})
        s10 = ledger.lot_vest_status("ck_loyal_1", 10, cfg)
        assert s10 is not None and s10.desired_bonus_rao == 60 * RAO
        ledger.record_bonus_earnings(10, {"ck_loyal_1": (60 * RAO, "hk_loyal_1")})

        # Epochs 11..19: BOTH Lot 0 (60 α) and Lot 1 (30 α) drip 90 α/ep total
        bal = 1_860 * RAO
        for ep in range(11, 20):
            ledger.sample_epoch_stakes(ep, {"ck_loyal_1": bal})
            st = ledger.lot_vest_status("ck_loyal_1", ep, cfg)
            assert st is not None and st.desired_bonus_rao == 90 * RAO
            ledger.record_bonus_earnings(ep, {"ck_loyal_1": (90 * RAO, "hk_loyal_1")})
            bal += 90 * RAO

        # Epoch 20: Lot 0 graduated (10*60 = 600 α paid), ONLY Lot 1 drips final 30 α!
        ledger.sample_epoch_stakes(20, {"ck_loyal_1": bal})
        s20 = ledger.lot_vest_status("ck_loyal_1", 20, cfg)
        assert s20 is not None and s20.desired_bonus_rao == 30 * RAO
        ledger.record_bonus_earnings(20, {"ck_loyal_1": (30 * RAO, "hk_loyal_1")})
        bal += 30 * RAO

        # Epoch 21: both graduated -> 0!
        ledger.sample_epoch_stakes(21, {"ck_loyal_1": bal})
        s21 = ledger.lot_vest_status("ck_loyal_1", 21, cfg)
        assert s21 is not None and s21.desired_bonus_rao == 0
        assert s21.graduated_reigns_count == 1
    finally:
        ledger.close()


# ---------------------------------------------------------------------------
# 4. Multi-Day Halving Reign + 20% GPU Allowance + 20%->50% Taper + >=50% Latch
# ---------------------------------------------------------------------------


def test_reign_gpu_cost_allowance_taper_and_forfeit_latch(tmp_path):
    assert lot_vest_reign_multiplier(Fraction(0), 2000, 5000) == Fraction(1)
    assert lot_vest_reign_multiplier(Fraction(20, 100), 2000, 5000) == Fraction(1)
    assert lot_vest_reign_multiplier(Fraction(35, 100), 2000, 5000) == Fraction(1, 2)
    assert lot_vest_reign_multiplier(Fraction(50, 100), 2000, 5000) == Fraction(0)

    cfg = _lot_vest_cfg(prove_lock_epochs=5, drip_epochs=10, hold_window_epochs=15)
    ledger = HoldBonusLedger(tmp_path / "hold.jsonl")
    try:
        # Multi-day halving Reign across ep 0, 1, 2: 1,000 + 500 + 250 = 1,750 alpha
        ledger.record_crown_earnings(0, {"ck_loyal_1": (1_000 * RAO, "hk_loyal_1")})
        ledger.sample_epoch_stakes(0, {"ck_loyal_1": 1_000 * RAO})
        ledger.record_crown_earnings(1, {"ck_loyal_1": (500 * RAO, "hk_loyal_1")})
        # Sells 350 alpha (exact 20% of 1,750 or selling 200 of Day 1, held inside 20% Reign!)
        ledger.sample_epoch_stakes(
            1, {"ck_loyal_1": 1_300 * RAO}
        )  # 200/1500 = 13.33% <= 20%
        ledger.record_crown_earnings(2, {"ck_loyal_1": (250 * RAO, "hk_loyal_1")})
        # Sells another 150 -> total sold = 350 / 1,750 = exact 20%! Retained = 1,400 alpha
        ledger.sample_epoch_stakes(2, {"ck_loyal_1": 1_400 * RAO})

        # Once all lots unlock at ep=7: 0% penalty -> full +50% on retained 1,400 = 700 alpha / 10 = 70 alpha/ep
        ledger.sample_epoch_stakes(7, {"ck_loyal_1": 1_400 * RAO})
        st_free = ledger.lot_vest_status("ck_loyal_1", 7, cfg)
        assert st_free is not None
        assert st_free.worst_sold_ratio == Fraction(1, 5)
        assert st_free.eligible_principal_rao == 1_400 * RAO
        assert st_free.unpaid_bonus_rao == 700 * RAO
        assert st_free.desired_bonus_rao == 70 * RAO

        # Sell more to hit 35% (612.5 alpha sold out of 1,750 -> 1,137.5 retained):
        # Taper = (0.50 - 0.35)/0.30 = 0.50 -> target = 1,137.5 * 0.50 * 0.50 = 284.375 alpha!
        ledger.sample_epoch_stakes(8, {"ck_loyal_1": 1_137_500_000_000})
        st_taper = ledger.lot_vest_status("ck_loyal_1", 8, cfg)
        assert st_taper is not None
        assert st_taper.worst_sold_ratio == Fraction(35, 100)
        assert st_taper.unpaid_bonus_rao == 284_375_000_000
        assert st_taper.desired_bonus_rao == 28_437_500_000

        # Credit 200 alpha bonus at ep=9 (held with 1,137.5 alpha -> stake = 1,337.5 alpha),
        # then at ep=10 sell 357.5 alpha (exhausting 200 alpha harvestable bonus + 157.5 alpha Crown ->
        # 980 retained, 44% sold, target = 980 * 0.5 * 0.2 = 98 alpha < 200 paid):
        # verify NO clawback and unpaid clamps to 0!
        ledger.record_bonus_earnings(9, {"ck_loyal_1": (200 * RAO, "hk_loyal_1")})
        ledger.sample_epoch_stakes(9, {"ck_loyal_1": 1_137_500_000_000 + 200 * RAO})
        ledger.sample_epoch_stakes(10, {"ck_loyal_1": 980 * RAO})
        st_clamp = ledger.lot_vest_status("ck_loyal_1", 10, cfg)
        assert st_clamp is not None
        assert st_clamp.worst_sold_ratio == Fraction(770, 1750)
        assert st_clamp.unpaid_bonus_rao == 0
        assert st_clamp.desired_bonus_exact == Fraction(0)

        # Selling >= 50% permanently latches Reign forfeited
        ledger.sample_epoch_stakes(11, {"ck_loyal_1": 875 * RAO})
        st_forfeit = ledger.lot_vest_status("ck_loyal_1", 11, cfg)
        assert st_forfeit is not None
        assert st_forfeit.forfeited_reigns_count == 1
        assert st_forfeit.desired_bonus_exact == Fraction(0)
    finally:
        ledger.close()


# ---------------------------------------------------------------------------
# 5. Option A Bonus-Harvest + Staking Dividend Harvest
# ---------------------------------------------------------------------------


def test_option_a_bonus_harvest_and_staking_dividend_harvest(tmp_path):
    cfg = _lot_vest_cfg(prove_lock_epochs=2, drip_epochs=10, hold_window_epochs=12)
    ledger = HoldBonusLedger(tmp_path / "hold.jsonl")
    try:
        ledger.record_crown_earnings(0, {"ck_loyal_1": (1_000 * RAO, "hk_loyal_1")})
        ledger.sample_epoch_stakes(0, {"ck_loyal_1": 1_000 * RAO})

        # Epoch 1: Post-Crown validator staking yield +100 alpha -> stake = 1,100 alpha
        ledger.sample_epoch_stakes(1, {"ck_loyal_1": 1_100 * RAO})

        # Epoch 2: Dripping starts (+50 alpha/ep settled) AND stake rises to 1,150 alpha
        ledger.record_bonus_earnings(2, {"ck_loyal_1": (50 * RAO, "hk_loyal_1")})
        ledger.sample_epoch_stakes(2, {"ck_loyal_1": 1_150 * RAO})

        # Epoch 3: Miner sells ALL 50 alpha dripped bonus + ALL 100 alpha staking yield (150 alpha sold -> stake = 1,000 alpha)!
        ledger.sample_epoch_stakes(3, {"ck_loyal_1": 1_000 * RAO})
        st = ledger.lot_vest_status("ck_loyal_1", 3, cfg)
        assert st is not None
        assert st.worst_sold_ratio == Fraction(
            0
        )  # Crown principal completely untouched!
        assert st.eligible_principal_rao == 1_000 * RAO
        assert st.unpaid_bonus_rao == 450 * RAO
        assert st.desired_bonus_rao == 50 * RAO
    finally:
        ledger.close()


# ---------------------------------------------------------------------------
# 6 & 7. Adversarial Defenses: Whale Pre-Crown LIFO & Sell-Then-Buyback Wash
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("same_epoch_first_obs", [False, True])
def test_whale_pre_crown_stake_attack_blocked_by_chronological_lifo(
    tmp_path, same_epoch_first_obs
):
    cfg = _lot_vest_cfg(prove_lock_epochs=2, drip_epochs=10, hold_window_epochs=12)
    ledger = HoldBonusLedger(tmp_path / f"whale_{same_epoch_first_obs}.jsonl")
    try:
        if not same_epoch_first_obs:
            # Observed holding 10,000 alpha pre-Crown at ep=0
            ledger.sample_epoch_stakes(0, {"ck_whale": 10_000 * RAO})
        # Wins 1,000 alpha Crown at ep=1 while holding 11,000 alpha total
        ledger.record_crown_earnings(1, {"ck_whale": (1_000 * RAO, "hk_whale")})
        ledger.sample_epoch_stakes(1, {"ck_whale": 11_000 * RAO})
        # Sells 1,000 alpha at ep=2 -> LIFO pops newer CrownLot(1), NOT old 10,000 alpha ExternalLot!
        ledger.sample_epoch_stakes(2, {"ck_whale": 10_000 * RAO})

        ledger.sample_epoch_stakes(5, {"ck_whale": 10_000 * RAO})
        st = ledger.lot_vest_status("ck_whale", 5, cfg)
        assert st is not None
        assert st.worst_sold_ratio == Fraction(1)
        assert st.forfeited_reigns_count == 1
        assert st.eligible_principal_rao == 0
        assert st.desired_bonus_exact == Fraction(0)
    finally:
        ledger.close()


def test_sell_then_buyback_wash_attack_permanently_forfeits_reign(tmp_path):
    cfg = _lot_vest_cfg(prove_lock_epochs=2, drip_epochs=10, hold_window_epochs=12)
    ledger = HoldBonusLedger(tmp_path / "wash.jsonl")
    try:
        ledger.record_crown_earnings(1, {"ck_wash": (1_000 * RAO, "hk_wash")})
        ledger.sample_epoch_stakes(1, {"ck_wash": 1_000 * RAO})
        # Sells 600 alpha -> 60% sold -> permanently latches Reign forfeited
        ledger.sample_epoch_stakes(2, {"ck_wash": 400 * RAO})
        # Rebuys 600 alpha on AMM at ep=3 -> creates ExternalLot(3, 600), never repairs CrownLot(1)
        ledger.sample_epoch_stakes(3, {"ck_wash": 1_000 * RAO})
        ledger.sample_epoch_stakes(5, {"ck_wash": 1_000 * RAO})

        st = ledger.lot_vest_status("ck_wash", 5, cfg)
        assert st is not None
        assert st.forfeited_reigns_count == 1
        assert st.worst_sold_ratio == Fraction(60, 100)
        assert st.eligible_principal_rao == 400 * RAO
        assert st.desired_bonus_exact == Fraction(0)
    finally:
        ledger.close()


# ---------------------------------------------------------------------------
# 8. Multi-Challenge Simultaneous Wins + Fresh Reign After Forfeit/Graduation
# ---------------------------------------------------------------------------


def test_fresh_reign_after_forfeit_no_scar_and_lifo_prevents_hiding_sells(tmp_path):
    cfg = _lot_vest_cfg(
        prove_lock_epochs=2,
        drip_epochs=4,
        hold_window_epochs=6,
        reign_gap_epochs=40,
    )
    ledger = HoldBonusLedger(tmp_path / "reigns.jsonl")
    try:
        # Reign 1: wins 1,000 alpha at ep=0 and forfeits at ep=1 by dumping 500 alpha
        ledger.record_crown_earnings(0, {"ck_miner": (1_000 * RAO, "hk_miner")})
        ledger.sample_epoch_stakes(0, {"ck_miner": 1_000 * RAO})
        ledger.sample_epoch_stakes(1, {"ck_miner": 500 * RAO})

        # Reign 2: wins 500 alpha on a new challenge at ep=3 (does NOT inherit Reign 1's scar!)
        ledger.record_crown_earnings(3, {"ck_miner": (500 * RAO, "hk_miner")})
        ledger.sample_epoch_stakes(3, {"ck_miner": 1_000 * RAO})
        # Small 50 alpha GPU sell (10% of Reign 2's 500 alpha <= 20%) at ep=5 -> full bonus on Reign 2's 450 alpha!
        ledger.sample_epoch_stakes(5, {"ck_miner": 950 * RAO})
        st5 = ledger.lot_vest_status("ck_miner", 5, cfg)
        assert st5 is not None
        assert st5.forfeited_reigns_count == 1
        assert st5.active_reigns_count == 1
        assert st5.worst_sold_ratio == Fraction(1, 10)
        assert st5.unpaid_bonus_rao == 225 * RAO  # 50% of 450 alpha

        # Anti-cheat check: if miner dumps another 200 alpha at ep=6 (250/500 = 50% of Reign 2),
        # LIFO deducts from NEWEST open Reign 2 first — CANNOT hide behind dead Reign 1!
        ledger.sample_epoch_stakes(6, {"ck_miner": 750 * RAO})
        st6 = ledger.lot_vest_status("ck_miner", 6, cfg)
        assert st6 is not None
        assert st6.forfeited_reigns_count == 2
        assert st6.desired_bonus_exact == Fraction(0)

        # Fresh Reign 3 after Reign 2 forfeits; holds cleanly through graduation at ep=13 -> opens Reign 4 on gap/graduation
        ledger.record_crown_earnings(8, {"ck_miner": (200 * RAO, "hk_miner")})
        ledger.sample_epoch_stakes(8, {"ck_miner": 950 * RAO})
        bal = 950 * RAO
        for ep in range(10, 14):
            ledger.sample_epoch_stakes(ep, {"ck_miner": bal})
            s = ledger.lot_vest_status("ck_miner", ep, cfg)
            assert s is not None and s.desired_bonus_rao == 25 * RAO
            ledger.record_bonus_earnings(ep, {"ck_miner": (25 * RAO, "hk_miner")})
            bal += 25 * RAO
        # Reign 3 graduated at ep=14 -> ep=14 earns 0 and subsequent credit within gap opens fresh Reign 4!
        ledger.record_crown_earnings(14, {"ck_miner": (400 * RAO, "hk_miner")})
        ledger.sample_epoch_stakes(14, {"ck_miner": bal + 400 * RAO})
        s14 = ledger.lot_vest_status("ck_miner", 14, cfg)
        assert s14 is not None
        assert s14.graduated_reigns_count == 1
        assert s14.active_reigns_count == 1
    finally:
        ledger.close()


# ---------------------------------------------------------------------------
# 9. UID 354 Grandfathered Opening Lot + Preview Immutability + CLI Observer
# ---------------------------------------------------------------------------


def test_uid354_grandfathered_opening_lot_and_preview_immutability(tmp_path):
    v7 = load_policy("mainnet-winner-v7")
    assert v7.waterfall is not None
    t0 = 1_796_300_000_000
    snap = _snapshot(t0 + DAY_MS, block=9_641_649)

    # Part A: Replay WITH pre-26659 poisoned sells & post-26659 honest holds in hold_bonus_ledger.jsonl
    ledger_a = HoldBonusLedger(tmp_path / "uid354_history.jsonl")
    try:
        # Poisoned pre-26659 history (sold 100% in 26657 -> observed drop in 26658)
        ledger_a.record_crown_earnings(
            26623, {UID354_COLDKEY: (147_600_823_680, UID354_HOTKEY)}
        )
        ledger_a.sample_epoch_stakes(26623, {UID354_COLDKEY: 147_600_823_680})
        ledger_a.sample_epoch_stakes(26658, {UID354_COLDKEY: 73_800_411_840})
        # Epoch 26659 (clean hold start) + 26660..26661 credits
        ledger_a.record_crown_earnings(
            26659, {UID354_COLDKEY: (73_808_786_297, UID354_HOTKEY)}
        )
        ledger_a.sample_epoch_stakes(26659, {UID354_COLDKEY: UID354_INITIAL_CROWN_RAO})
        ledger_a.record_crown_earnings(
            26660, {UID354_COLDKEY: (73_817_162_244, UID354_HOTKEY)}
        )
        ledger_a.sample_epoch_stakes(26660, {UID354_COLDKEY: 221_439_442_174})

        # At ep=26782 (123 epochs clean hold): still inside 600-epoch proving lock -> 0 drip, 0% sold!
        st_now = ledger_a.lot_vest_status_preview(
            UID354_COLDKEY,
            26782,
            v7.waterfall,
            pending_stake_rao=2_786_337_019_015,
        )
        assert st_now is not None
        assert st_now.worst_sold_ratio == Fraction(0)
        assert st_now.forfeited_reigns_count == 0
        assert st_now.desired_bonus_exact == Fraction(0)

        # At ep=27258 (age 599): still locked -> 0 drip
        st_599 = ledger_a.lot_vest_status_preview(
            UID354_COLDKEY,
            26659 + 599,
            v7.waterfall,
            pending_stake_rao=2_786_337_019_015,
        )
        assert st_599 is not None and st_599.desired_bonus_exact == Fraction(0)

        # At ep=27259 (age 600): Opening Lot unlocks exact +50% / 1200 drip!
        st_600 = ledger_a.lot_vest_status_preview(
            UID354_COLDKEY,
            26659 + 600,
            v7.waterfall,
            pending_stake_rao=2_786_337_019_015,
        )
        expected_opening_drip = Fraction(
            (UID354_INITIAL_CROWN_RAO * 5000) // 10_000, 1200
        )
        assert (
            st_600 is not None and st_600.desired_bonus_exact == expected_opening_drip
        )
    finally:
        ledger_a.close()

    # Part B: Brand-new .jsonl path (does NOT exist on disk) + read-only preview leaves disk untouched!
    jsonl_b = tmp_path / "fresh_preview.jsonl"
    ledger_b = HoldBonusLedger(jsonl_b)
    try:
        targets_unlock = compute_waterfall_targets(
            v7,
            v7.waterfall,
            snap,
            {"electric-motor-magnetics": Winner("hk_king", t0)},
            epoch=UID354_CLEAN_START_EPOCH + 600,
            hold_ledger=ledger_b,
            epoch_miner_emission_rao=100 * RAO,
            treasury_current_stake_rao=12_474_484_465_253,
            staked_by_coldkey={UID354_COLDKEY: 2_786_337_019_015},
            owner_coldkey=OWNER_COLDKEY,
            owner_hotkeys=("hk_burn_owner",),
            publisher_hotkey="hk_publisher",
        )
        _assert_waterfall_conserves_q12(targets_unlock)
        assert len(targets_unlock["hold_bonus"]) == 1
        holder, weight_q12 = targets_unlock["hold_bonus"][0]
        assert holder == {
            "hotkey": UID354_HOTKEY,
            "coldkey": UID354_COLDKEY,
            "registered_at": 9_579_291,
        }
        expected_opening_target = (UID354_INITIAL_CROWN_RAO * 5000) // 10_000
        expected_q12 = int(
            (Fraction(expected_opening_target, 1200) * Q12) // (100 * RAO)
        )
        assert weight_q12 == expected_q12
        # Preview MUST NOT create or mutate hold_bonus_ledger.jsonl on disk!
        assert not jsonl_b.exists()

        # Verify CLI observer automatically queries grandfathered coldkey even on empty ledger!
        seen_coldkeys = []

        def _fake_reader(_context, **kwargs):
            seen_coldkeys.append(kwargs["coldkeys"])
            return {
                "epoch_miner_emission_rao": 100 * RAO,
                "staked_by_coldkey": dict.fromkeys(kwargs["coldkeys"], 0),
                "owner_coldkey": OWNER_COLDKEY,
                "owner_hotkeys": ("hk_burn_owner",),
                "last_epoch_block": 9_641_436,
            }

        observer = _build_cli_waterfall_observer(
            _ctx(),
            v7,
            ledger_b,
            tmp_path / "nonexistent_pub.sqlite3",
            chain_reader=_fake_reader,
        )
        obs = observer(snap, UID354_CLEAN_START_EPOCH + 600)
        assert UID354_COLDKEY in seen_coldkeys[0]
        assert UID354_COLDKEY in (obs.staked_by_coldkey or {})

        # Verify selling >=50% AFTER clean_hold_start_epoch forfeits UID 354's Opening Lot cleanly,
        # and extra_coldkeys records a 0-stake dump even when ledger started empty!
        targets_sold = compute_waterfall_targets(
            v7,
            v7.waterfall,
            snap,
            {"electric-motor-magnetics": Winner("hk_king", t0)},
            epoch=UID354_CLEAN_START_EPOCH + 600,
            hold_ledger=ledger_b,
            epoch_miner_emission_rao=100 * RAO,
            treasury_current_stake_rao=12_474_484_465_253,
            staked_by_coldkey={UID354_COLDKEY: 0},
            owner_coldkey=OWNER_COLDKEY,
            owner_hotkeys=("hk_burn_owner",),
            publisher_hotkey="hk_publisher",
        )
        assert targets_sold["hold_bonus"] == []
        _assert_waterfall_conserves_q12(targets_sold)

        ledger_b.sample_epoch_stakes(
            UID354_CLEAN_START_EPOCH + 1,
            {UID354_COLDKEY: 0},
            extra_coldkeys=(UID354_COLDKEY,),
        )
        ledger_b.sample_epoch_stakes(
            UID354_CLEAN_START_EPOCH + 600,
            {UID354_COLDKEY: UID354_INITIAL_CROWN_RAO},
        )
        st_forfeited = ledger_b.lot_vest_status(
            UID354_COLDKEY, UID354_CLEAN_START_EPOCH + 600, v7.waterfall
        )
        assert st_forfeited is not None
        assert st_forfeited.forfeited_reigns_count == 1
        assert st_forfeited.desired_bonus_exact == Fraction(0)
    finally:
        ledger_b.close()


def test_multi_challenge_simultaneous_wins_and_reign_gap_split(tmp_path):
    """Multi-Challenge wins within `reign_gap_epochs` share one unified Reign & 20% GPU
    allowance, while a quiet gap > `reign_gap_epochs` starts a brand-new independent Reign.
    """
    cfg = _lot_vest_cfg(
        prove_lock_epochs=4,
        drip_epochs=10,
        hold_window_epochs=14,
        reign_gap_epochs=10,
    )
    ledger = HoldBonusLedger(tmp_path / "multi_gap.jsonl")
    try:
        # Epoch 0: wins Challenge A (1,000 alpha), Epoch 2: wins Challenge B (500 alpha) -> unified Reign (1,500 alpha)
        ledger.record_crown_earnings(0, {"ck_multi": (1_000 * RAO, "hk_loyal_1")})
        ledger.sample_epoch_stakes(0, {"ck_multi": 1_000 * RAO})
        ledger.record_crown_earnings(2, {"ck_multi": (500 * RAO, "hk_loyal_1")})
        # Sells 300 alpha (exact 20% of unified 1,500 alpha Reign) -> 0% penalty!
        ledger.sample_epoch_stakes(2, {"ck_multi": 1_200 * RAO})

        # Quiet gap of 12 epochs > reign_gap_epochs (10): Epoch 14 opens Reign #2 (400 alpha)
        ledger.record_crown_earnings(14, {"ck_multi": (400 * RAO, "hk_loyal_1")})
        ledger.sample_epoch_stakes(14, {"ck_multi": 1_600 * RAO})
        st14 = ledger.lot_vest_status("ck_multi", 14, cfg)
        assert st14 is not None
        assert st14.active_reigns_count == 2
        assert st14.worst_sold_ratio == Fraction(1, 5)
        # At ep=14, Reign #1's lots (born 0 and 2, ages 14 and 12 >= 4) both drip full 50% / 10 on 1,200 = 60 alpha/ep
        assert st14.unpaid_bonus_rao == 600 * RAO
        assert st14.desired_bonus_rao == 60 * RAO
    finally:
        ledger.close()


def test_uid354_live_v4_lump_sum_backfill_all_three_cutover_histories(tmp_path):
    """Regression suite for all 3 live SN116 ledger histories with pre-clean v4 backfill:
    1) E_first = 26656 (v5 cutover before clean_hold_start_epoch=26659),
    2) E_first = 26661 (v6 cutover after 26659 with lump-sum 5,400 alpha credit at 26661),
    3) Direct v4 -> v7 cutover at E_first = 26783 (preview & issue + .jsonl reload),
    plus negative check verifying genuine post-26659 sell below initial_crown_rao still forfeits.
    """
    import asyncio
    import dataclasses
    from types import SimpleNamespace

    from carbon.chain.publication import RuntimeCapabilities
    from carbon.chain.publisher import TransactionObservation
    from carbon.rewards import testnet_winner_publication as twp
    from carbon.rewards import winner_eligibility as we
    from carbon.transport.store import ReceiptJournal

    v7 = load_policy("mainnet-winner-v7")
    v4 = load_policy("mainnet-winner-v4")
    assert v7.waterfall is not None

    # --- Case 1: E_first = 26656 (v5 cutover BEFORE clean_hold_start_epoch=26659) ---
    j1 = tmp_path / "case1_v5_pre26659.jsonl"
    l1 = HoldBonusLedger(j1)
    try:
        with l1.batch():
            l1.record_settled_intents(range(26623, 26655))
            l1.record_crown_earnings(
                26656, {UID354_COLDKEY: (3_472 * RAO, UID354_HOTKEY)}
            )
            l1.sample_epoch_stakes(26656, {UID354_COLDKEY: 73_800_411_840})
            l1.record_crown_earnings(
                26657, {UID354_COLDKEY: (73_808_787_887, UID354_HOTKEY)}
            )
            l1.sample_epoch_stakes(26657, {UID354_COLDKEY: 147_613_553_855})
            l1.record_crown_earnings(
                26658, {UID354_COLDKEY: (73_800_411_840, UID354_HOTKEY)}
            )
            l1.sample_epoch_stakes(26658, {UID354_COLDKEY: 73_800_411_840})
            l1.record_crown_earnings(
                26659, {UID354_COLDKEY: (73_808_786_297, UID354_HOTKEY)}
            )
            l1.sample_epoch_stakes(26659, {UID354_COLDKEY: UID354_INITIAL_CROWN_RAO})
            l1.record_crown_earnings(
                26660, {UID354_COLDKEY: (73_817_162_244, UID354_HOTKEY)}
            )
            l1.sample_epoch_stakes(26660, {UID354_COLDKEY: 221_439_442_174})
            l1.record_crown_earnings(
                26782, {UID354_COLDKEY: (2_548_313_336_628, UID354_HOTKEY)}
            )
            l1.sample_epoch_stakes(26782, {UID354_COLDKEY: 2_786_337_019_015})
    finally:
        l1.close()

    r1 = HoldBonusLedger(j1)
    try:
        st1 = r1.lot_vest_status(UID354_COLDKEY, 26782, v7.waterfall)
        assert st1 is not None
        assert st1.worst_sold_ratio == Fraction(0)
        assert st1.forfeited_reigns_count == 0
        assert (
            st1.eligible_principal_rao
            == UID354_INITIAL_CROWN_RAO + 73_817_162_244 + 2_548_313_336_628
        )
        assert st1.desired_bonus_exact == Fraction(0)
        st1_unlock = r1.lot_vest_status_preview(
            UID354_COLDKEY,
            UID354_CLEAN_START_EPOCH + 600,
            v7.waterfall,
            pending_stake_rao=2_786_337_019_015,
        )
        assert st1_unlock is not None and st1_unlock.desired_bonus_exact > 0
    finally:
        r1.close()

    # --- Case 2: E_first = 26661 (v6 cutover AFTER 26659 with lump-sum 5,400 alpha credit) ---
    j2 = tmp_path / "case2_v6_post26659.jsonl"
    l2 = HoldBonusLedger(j2)
    try:
        with l2.batch():
            l2.record_settled_intents(range(26623, 26660))
            l2.record_crown_earnings(
                26661, {UID354_COLDKEY: (5_400 * RAO, UID354_HOTKEY)}
            )
            l2.sample_epoch_stakes(26661, {UID354_COLDKEY: 295_250_000_000})
            l2.record_crown_earnings(
                26782, {UID354_COLDKEY: (2_491_087_019_015, UID354_HOTKEY)}
            )
            l2.sample_epoch_stakes(26782, {UID354_COLDKEY: 2_786_337_019_015})
    finally:
        l2.close()

    r2 = HoldBonusLedger(j2)
    try:
        st2 = r2.lot_vest_status(UID354_COLDKEY, 26782, v7.waterfall)
        assert st2 is not None
        assert st2.worst_sold_ratio == Fraction(0)
        assert st2.forfeited_reigns_count == 0
        assert st2.eligible_principal_rao == 2_786_337_019_015
        # Verify strict un-clamped LIFO STILL catches any sell at epoch > E_first!
        r2.sample_epoch_stakes(26783, {UID354_COLDKEY: 100 * RAO})
        st2_dump = r2.lot_vest_status(UID354_COLDKEY, 26783, v7.waterfall)
        assert st2_dump is not None
        assert st2_dump.forfeited_reigns_count >= 1
    finally:
        r2.close()

    # --- Case 3: Direct v4 -> v7 cutover at E_first = 26783 (real publication.sqlite3 + preview + issue) ---
    journal_path = tmp_path / "publication.sqlite3"
    winner_ledger_path = tmp_path / "winners.jsonl"
    j3_path = tmp_path / "case3_v4_to_v7.jsonl"

    snap_base_v7 = _snapshot(1_796_308_284_000, block=26783 * 360)
    snap_start = dataclasses.replace(
        snap_base_v7,
        finalized_block=26623 * 360,
        timestamp_ms=1_795_615_428_000,
        participants=snap_base_v7.participants[:355],
    )
    ctx = snap_start.context
    coldkeys_map = {p.hotkey: p.coldkey for p in snap_start.participants}
    motor_promotion = {
        "model_id": "m354-v4",
        "hotkey": UID354_HOTKEY,
        "previous": None,
        "previous_hotkey": None,
        "recipe_digest": "sha256:" + "a" * 64,
        "contract_digest": "sha256:" + "b" * 64,
        "incumbent_reason": we.SEALED_TESTNET_REASON,
        "kind": we.FIRST,
        "evaluation_pack_digests": [
            "sha256:ee2348b1738fb13984601473b5624bfefc2f65d8c7c7e91471c2d4c419a5742c"
        ],
    }

    class _V4Backend:
        def __init__(self, state: MetagraphSnapshot, tx_hash: str) -> None:
            self.context = state.context
            self.publisher = "hk_publisher"
            self.state = state
            self.tx_hash = tx_hash
            self.tx_block: int | None = None
            self.row: list[list[int]] = []

        async def observe(self):
            return self.state, RuntimeCapabilities(
                snapshot_id=self.state.snapshot_id,
                spec_version=497,
                mechanism_count=1,
                maximum_mechanisms=8,
                burn_mode="Burn",
                owner_coldkey=OWNER_COLDKEY,
                owner_hotkey="hk_burn_owner",
                owner_hotkeys=("hk_burn_owner",),
                min_weights=1,
                max_weight=65535,
                version_key=1,
                rate_limit=0,
                last_update=0,
                commit_reveal=False,
                validator_permit=True,
                sufficient_stake=True,
            )

        async def execute(
            self, plan, integer_guard, call_checked, before_sign, dispatch
        ):
            uids = [u for u, _ in plan.integers]
            vals = [v for _, v in plan.integers]
            await integer_guard(
                uids,
                vals,
                SimpleNamespace(
                    uid=plan.publisher_uid,
                    min_allowed_weights=1,
                    max_weight_limit=65535,
                    commit_reveal=False,
                ),
            )
            call = SimpleNamespace(data=b"v4-weights", spec_version=497)
            await call_checked(call, {})
            await before_sign(call, self.publisher)
            await dispatch(self.tx_hash)
            nb = self.state.finalized_block + 1
            self.state = dataclasses.replace(
                self.state, finalized_block=nb, block_hash="0x" + f"{nb:064x}"
            )
            self.tx_block = nb
            self.row = [list(x) for x in plan.integers]

        async def transaction(self, tx_hash, block):
            if tx_hash == self.tx_hash and block == self.tx_block:
                return TransactionObservation(True, block, self.state.block_hash)
            return None

        async def revealed(self, publisher, block):
            return False

        async def weight_row(self, state, uid):
            return self.row, self.tx_block

    receipts = ReceiptJournal(journal_path, ctx)
    w_ledger = we.WinnerLedger(winner_ledger_path)
    w_ledger.observe(
        v4, "electric-motor-magnetics", motor_promotion, coldkeys_map, 1_795_615_428_000
    )

    # Record two ROW_VERIFIED v4 intents: one pre-26659 (26623) and one post-26659 (26665)
    for ep_v4 in (26623, 26665):
        snap_v4 = (
            snap_start
            if ep_v4 == 26623
            else _snapshot(1_795_615_428_000 + 5 * 60_000, block=ep_v4 * 360)
        )
        auth_v4 = twp.StandingAuthorization(
            authority_record_digest="a" * 64,
            policy_digest=v4.digest,
            context=ctx,
            publisher_hotkey="hk_publisher",
            expected_runtime_spec=497,
            valid_from_block=9_500_000,
            valid_through_block=10_500_000,
            authority="OWNER-WEIGHTS-AUTHORITY-01",
        )
        issuer_v4 = twp.TestnetWinnerIntentIssuer(
            receipts,
            auth_v4,
            v4,
            w_ledger,
            {"electric-motor-magnetics": lambda: motor_promotion},
        )
        backend_v4 = _V4Backend(snap_v4, f"0x{ep_v4:064x}")
        pub_v4 = twp.TestnetWinnerPublisher(issuer_v4, backend_v4)
        ref_v4 = issuer_v4.issue(snap_v4)
        res_v4 = asyncio.run(pub_v4.publish(ref_v4))
        assert res_v4["state"] == "ROW_VERIFIED", res_v4["tracking"].get("reason")

    snap_26783 = _snapshot(1_796_308_284_000, block=26783 * 360)
    auth_v7 = twp.StandingAuthorization(
        authority_record_digest="a" * 64,
        policy_digest=v7.digest,
        context=ctx,
        publisher_hotkey="hk_publisher",
        expected_runtime_spec=497,
        valid_from_block=9_500_000,
        valid_through_block=10_500_000,
        authority="OWNER-WEIGHTS-AUTHORITY-01",
    )

    def _chain_reader(_context, **kwargs):
        return {
            "epoch_miner_emission_rao": 3_156_245_345_816,  # 2 * 3_156.25 = 6,312.49 alpha across 2 intents
            "staked_by_coldkey": {
                **dict.fromkeys(kwargs["coldkeys"], 0),
                UID354_COLDKEY: 2_786_337_019_015,
                VAULT_COLDKEY: 12_474_484_465_253,
            },
            "owner_coldkey": OWNER_COLDKEY,
            "owner_hotkeys": ("hk_burn_owner",),
            "last_epoch_block": snap_26783.finalized_block - 1,
        }

    # Preview at E_first = 26783 MUST leave j3_path absent and show 0% sold across full 2,786.34 alpha!
    l3_preview = HoldBonusLedger(j3_path)
    try:
        obs_fn = _build_cli_waterfall_observer(
            ctx, v7, l3_preview, journal_path, chain_reader=_chain_reader
        )
        issuer_v7_prev = twp.TestnetWinnerIntentIssuer(
            receipts,
            auth_v7,
            v7,
            w_ledger,
            {"electric-motor-magnetics": lambda: motor_promotion},
            hold_ledger=l3_preview,
            waterfall_observer=obs_fn,
        )
        prev_out = twp.preview(issuer_v7_prev, snap_26783)
        assert not j3_path.exists()
        _assert_waterfall_conserves_q12(prev_out["targets"])
        obs_26783 = obs_fn(snap_26783, 26783)
        assert obs_26783.settled_intent_epochs == (26623, 26665)
        st3_prev = l3_preview.lot_vest_status_preview(
            UID354_COLDKEY,
            26783,
            v7.waterfall,
            pending_credit_rao=obs_26783.crown_credits_by_coldkey[UID354_COLDKEY][0],
            pending_credit_hotkey=UID354_HOTKEY,
            pending_stake_rao=2_786_337_019_015,
            pending_settled_intent_epochs=obs_26783.settled_intent_epochs,
        )
        assert st3_prev is not None
        assert st3_prev.worst_sold_ratio == Fraction(0)
        assert st3_prev.forfeited_reigns_count == 0
        assert st3_prev.eligible_principal_rao == 2_786_337_019_015

        # First real issue() at E_first = 26783 persists JSONL atomically -> reload matches!
        ref_26783 = issuer_v7_prev.issue(snap_26783)
        resolved_26783 = issuer_v7_prev.resolve(ref_26783, snap_26783)
        assert resolved_26783["intent"]["targets"]["burn"] >= 0
        _assert_waterfall_conserves_q12(resolved_26783["intent"]["targets"])
        assert j3_path.is_file()
    finally:
        l3_preview.close()

    l3_reload = HoldBonusLedger(j3_path)
    try:
        assert l3_reload.settled_intent_epochs() == frozenset({26623, 26665})
        st3_reloaded = l3_reload.lot_vest_status(UID354_COLDKEY, 26783, v7.waterfall)
        assert st3_reloaded is not None
        assert st3_reloaded.worst_sold_ratio == Fraction(0)
        assert st3_reloaded.forfeited_reigns_count == 0
        assert st3_reloaded.eligible_principal_rao == 2_786_337_019_015

        # Advance to ep = 27259 (UID 354 Opening Lot unlocks!) and verify non-zero Rung 2 drip!
        unlock_targets = compute_waterfall_targets(
            v7,
            v7.waterfall,
            _snapshot(1_796_308_284_000 + DAY_MS, block=27259 * 360),
            {"electric-motor-magnetics": Winner(UID354_HOTKEY, 1_795_615_428_000)},
            epoch=UID354_CLEAN_START_EPOCH + 600,
            hold_ledger=l3_reload,
            epoch_miner_emission_rao=100 * RAO,
            treasury_current_stake_rao=12_474_484_465_253,
            staked_by_coldkey={UID354_COLDKEY: 2_786_337_019_015},
            owner_coldkey=OWNER_COLDKEY,
            owner_hotkeys=("hk_burn_owner",),
            publisher_hotkey="hk_publisher",
        )
        assert len(unlock_targets["hold_bonus"]) == 1
        assert unlock_targets["hold_bonus"][0][0]["hotkey"] == UID354_HOTKEY
        assert unlock_targets["hold_bonus"][0][1] > 0
        _assert_waterfall_conserves_q12(unlock_targets)
    finally:
        l3_reload.close()

    # --- Negative Check: real sell below initial_crown_rao between 26659 and E_first=26661 STILL forfeits ---
    j_neg = tmp_path / "case_neg_real_sell.jsonl"
    l_neg = HoldBonusLedger(j_neg)
    try:
        with l_neg.batch():
            l_neg.record_settled_intents(range(26623, 26660))
            l_neg.record_crown_earnings(
                26661, {UID354_COLDKEY: (5_400 * RAO, UID354_HOTKEY)}
            )
            l_neg.sample_epoch_stakes(
                26661, {UID354_COLDKEY: 50 * RAO}
            )  # < 147.61 alpha!
    finally:
        l_neg.close()

    r_neg = HoldBonusLedger(j_neg)
    try:
        st_neg = r_neg.lot_vest_status(UID354_COLDKEY, 26661, v7.waterfall)
        assert st_neg is not None
        assert st_neg.forfeited_reigns_count == 1
        assert st_neg.desired_bonus_exact == Fraction(0)
    finally:
        r_neg.close()
