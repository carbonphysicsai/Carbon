"""Unified 4-Rung Post-Crown Settlement Waterfall (Track 3).

Routes each 360-block epoch's Q12 (10^12) miner weight across four ordered rungs:
  1. Active Challenge King(s) — full share for 24h, halving every 24h thereafter,
     with an optional u16 >= 1 floor (`MIN_POSITIVE_U16_Q12`) when enabled in policy.
     Excluded coldkeys (`excluded_coldkeys`, `treasury_sinks`, and `owner_coldkey` off
     testnet) and excluded hotkeys (`owner_hotkeys`, `publisher_hotkey`, `canary_hotkeys`,
     `treasury_sinks`) receive 0 King pay and burn their Challenge slot directly to UID 0.
  2. Miner Hold Bonus — first claim ONLY on the decayed portion of Challenge slots that
     have a payable King (`decayed_from_active_kings_q12`), capped at
     `min(hold_cap_q12, decayed_from_active_kings_q12)`. Empty / un-won / excluded
     Challenge slots burn directly to UID 0 and never fund Hold Bonus or Treasury.
     Tracks cumulative Challenge Crown Alpha `C(c,t)`, cumulative Hold Bonus Alpha `H(c,t)`
     (`I(c,t) = C(c,t) + H(c,t)`), and `external_stake_rao` / `last_observed_stake_rao` so
     pre-existing, bought, or transferred-in Alpha never masks selling mined rewards
     (`retained_mined_rao = max(0, B(c,t) - external_stake_rao)`). Evaluates point-in-time
     sold ratio `S_c` and non-compounding principal `(C * min(retained_mined_rao, I)) // I`.
  3. Community Treasury Sink(s) — receives unused active-King decay across identity-pinned
     `(hotkey, coldkey, registered_at)` vault sink UIDs ONLY while observed treasury
     stake is strictly below `treasury_stake_cap_rao` (fail-closed if None or >= cap).
  4. UID 0 Burn — receives 100% of empty/excluded Challenge slots, `Q12 % N`, above-cap
     treasury overflow, unclaimed active-King decay, and integer dust.

Pure policy & journal arithmetic: imports no SDK, scoring, seeding, or signing modules.
Every economic parameter requires explicit configuration (no hardcoded live values).
"""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
from collections.abc import Iterable
from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from carbon.chain.models import MetagraphSnapshot, Participant, identifier, uint

from .core import Q12, RewardFailure, units

U16_MAX = 65535
#: Smallest Q12 weight guaranteed to round to >= 1 in `round(Fraction(q12 * 65535, top))`
#: for every `top <= Q12` (`7_629_511 * 65535 = 500_000_003_385 > Q12 / 2`).
MIN_POSITIVE_U16_Q12 = (Q12 // (2 * U16_MAX)) + 1
WATERFALL_ROUTE = "WATERFALL_KING_BONUS_TREASURY_BURN"
WATERFALL_LOYALTY_ROUTE = "WATERFALL_KING_BONUS_TREASURY_LOYALTY_BURN"
HOLD_MODE_WINDOW_V1 = "window_v1"
HOLD_MODE_LOT_VEST_V1 = "lot_vest_v1"


@dataclass(frozen=True)
class PinnedTreasurySink:
    """Identity-pinned Vault sink UID (`hotkey`, `coldkey`, `registered_at`).
    If a sink UID deregisters and another miner registers on that UID or hotkey,
    the tuple fails to match `MetagraphSnapshot` and receives zero weight."""

    hotkey: str
    coldkey: str
    registered_at: int

    def __post_init__(self) -> None:
        identifier(self.hotkey)
        identifier(self.coldkey)
        uint(self.registered_at)


@dataclass(frozen=True)
class GrandfatheredCrownLot:
    """Verified on-chain clean-hold Opening Crown Lot carried across policy cutover.

    Under `hold_mode == "lot_vest_v1"`, when `current_epoch >= clean_hold_start_epoch`,
    pre-`clean_hold_start_epoch` ledger rows and credits `<= clean_hold_start_epoch` for
    `coldkey` are superseded by a clean 0%-sold Opening Lot `(born_epoch=clean_hold_start_epoch,
    initial_rao=initial_crown_rao)`. Any extra on-chain stake above `initial_crown_rao` at
    `clean_hold_start_epoch` becomes pre-existing external stake (`ExternalLot`), and all
    samples/credits/sells at `epoch > clean_hold_start_epoch` replay normally on top."""

    coldkey: str
    hotkey: str
    clean_hold_start_epoch: int
    initial_crown_rao: int

    def __post_init__(self) -> None:
        identifier(self.coldkey)
        identifier(self.hotkey)
        if (
            type(self.clean_hold_start_epoch) is not int
            or self.clean_hold_start_epoch < 0
        ):
            raise RewardFailure("INVALID_GRANDFATHERED_LOT")
        if type(self.initial_crown_rao) is not int or self.initial_crown_rao <= 0:
            raise RewardFailure("INVALID_GRANDFATHERED_LOT")


@dataclass(frozen=True)
class WaterfallConfig:
    """Explicit owner-configured parameters for the settlement waterfall.
    Setting `hold_cap_q12 = 0` or `window_bonus_rate_bps = 0` disables Rung 2;
    setting `treasury_stake_cap_rao = 0` or `treasury_sinks = ()` disables Rung 3;
    setting `loyalty_sinks` / `total_slots` activates Rung 4 Holder Loyalty routing (v7+).
    """

    hold_window_epochs: int
    hold_cap_q12: int
    window_bonus_rate_bps: int
    zero_bonus_sold_bps: int
    treasury_sinks: tuple[PinnedTreasurySink, ...]
    treasury_stake_cap_rao: int
    excluded_coldkeys: frozenset[str] = frozenset()
    enforce_king_u16_floor: bool = True
    total_slots: int | None = None
    loyalty_sinks: tuple[PinnedTreasurySink, ...] = ()
    treasury_overflow_bps: int = 10_000
    route_empty_slots_to_overflow: bool = False
    challenge_pool_etao_anchor_bps: int | None = None
    min_miner_subnet_bps: int | None = None
    hold_mode: str = HOLD_MODE_WINDOW_V1
    free_sell_bps: int = 0
    prove_lock_epochs: int = 0
    drip_epochs: int | None = None
    reign_gap_epochs: int = 40
    grandfathered_lots: tuple[GrandfatheredCrownLot, ...] = ()

    @property
    def has_loyalty_rung(self) -> bool:
        return bool(self.loyalty_sinks) or self.route_empty_slots_to_overflow

    @property
    def effective_drip_epochs(self) -> int:
        return (
            self.drip_epochs
            if self.drip_epochs is not None
            else self.hold_window_epochs
        )

    def grandfathered_for(self, coldkey: str) -> GrandfatheredCrownLot | None:
        for gf in self.grandfathered_lots:
            if gf.coldkey == coldkey:
                return gf
        return None

    def __post_init__(self) -> None:
        if (
            type(self.hold_window_epochs) is not int
            or not 1 <= self.hold_window_epochs <= 100_000
        ):
            raise RewardFailure("INVALID_HOLD_WINDOW_EPOCHS")
        units(self.hold_cap_q12)
        if (
            type(self.window_bonus_rate_bps) is not int
            or not 0 <= self.window_bonus_rate_bps <= 100_000
        ):
            raise RewardFailure("INVALID_BONUS_RATE_BPS")
        if (
            type(self.zero_bonus_sold_bps) is not int
            or not 1 <= self.zero_bonus_sold_bps <= 10_000
        ):
            raise RewardFailure("INVALID_ZERO_BONUS_SOLD_BPS")
        if type(self.treasury_sinks) is not tuple or len(self.treasury_sinks) > 16:
            raise RewardFailure("INVALID_TREASURY_SINKS")
        seen_hk = set()
        for s in self.treasury_sinks:
            if type(s) is not PinnedTreasurySink or s.hotkey in seen_hk:
                raise RewardFailure("INVALID_TREASURY_SINKS")
            seen_hk.add(s.hotkey)
        if type(self.loyalty_sinks) is not tuple or len(self.loyalty_sinks) > 16:
            raise RewardFailure("INVALID_LOYALTY_SINKS")
        seen_loyalty_hk = set()
        for s in self.loyalty_sinks:
            if (
                type(s) is not PinnedTreasurySink
                or s.hotkey in seen_loyalty_hk
                or s.hotkey in seen_hk
            ):
                raise RewardFailure("INVALID_LOYALTY_SINKS")
            seen_loyalty_hk.add(s.hotkey)
        if (
            type(self.treasury_stake_cap_rao) is not int
            or self.treasury_stake_cap_rao < 0
        ):
            raise RewardFailure("INVALID_TREASURY_STAKE_CAP")
        if (
            type(self.treasury_overflow_bps) is not int
            or not 0 <= self.treasury_overflow_bps <= 10_000
        ):
            raise RewardFailure("INVALID_TREASURY_OVERFLOW_BPS")
        if self.total_slots is not None and (
            type(self.total_slots) is not int or not 1 <= self.total_slots <= 64
        ):
            raise RewardFailure("INVALID_TOTAL_SLOTS")
        if type(self.route_empty_slots_to_overflow) is not bool:
            raise RewardFailure("INVALID_EMPTY_SLOT_ROUTE_FLAG")
        if self.challenge_pool_etao_anchor_bps is not None and (
            type(self.challenge_pool_etao_anchor_bps) is not int
            or not 1 <= self.challenge_pool_etao_anchor_bps <= 10_000
        ):
            raise RewardFailure("INVALID_ETAO_ANCHOR_BPS")
        if self.min_miner_subnet_bps is not None and (
            type(self.min_miner_subnet_bps) is not int
            or not 1 <= self.min_miner_subnet_bps <= 10_000
        ):
            raise RewardFailure("INVALID_MIN_MINER_SUBNET_BPS")
        if (
            self.min_miner_subnet_bps is not None
            and self.challenge_pool_etao_anchor_bps is not None
            and self.min_miner_subnet_bps > self.challenge_pool_etao_anchor_bps
        ):
            raise RewardFailure("MIN_MINER_EXCEEDS_ETAO_ANCHOR")
        if type(self.excluded_coldkeys) is not frozenset:
            raise RewardFailure("INVALID_EXCLUDED_COLDKEYS")
        for ck in self.excluded_coldkeys:
            identifier(ck)
        if type(self.enforce_king_u16_floor) is not bool:
            raise RewardFailure("INVALID_KING_FLOOR_FLAG")
        if self.hold_mode not in (HOLD_MODE_WINDOW_V1, HOLD_MODE_LOT_VEST_V1):
            raise RewardFailure("INVALID_HOLD_MODE")
        if type(self.free_sell_bps) is not int or not (
            0 <= self.free_sell_bps < self.zero_bonus_sold_bps
        ):
            raise RewardFailure("INVALID_FREE_SELL_BPS")
        if type(self.prove_lock_epochs) is not int or not (
            0 <= self.prove_lock_epochs <= 100_000
        ):
            raise RewardFailure("INVALID_PROVE_LOCK_EPOCHS")
        if self.drip_epochs is not None and (
            type(self.drip_epochs) is not int or not (1 <= self.drip_epochs <= 100_000)
        ):
            raise RewardFailure("INVALID_DRIP_EPOCHS")
        if type(self.reign_gap_epochs) is not int or not (
            0 <= self.reign_gap_epochs <= 100_000
        ):
            raise RewardFailure("INVALID_REIGN_GAP_EPOCHS")
        if (
            type(self.grandfathered_lots) is not tuple
            or len(self.grandfathered_lots) > 64
        ):
            raise RewardFailure("INVALID_GRANDFATHERED_LOT")
        seen_gf_ck = set()
        for gf in self.grandfathered_lots:
            if type(gf) is not GrandfatheredCrownLot or gf.coldkey in seen_gf_ck:
                raise RewardFailure("INVALID_GRANDFATHERED_LOT")
            seen_gf_ck.add(gf.coldkey)
        if self.hold_mode == HOLD_MODE_WINDOW_V1 and (
            self.free_sell_bps != 0
            or self.prove_lock_epochs != 0
            or self.drip_epochs is not None
            or self.reign_gap_epochs != 40
            or self.grandfathered_lots
        ):
            raise RewardFailure("INVALID_HOLD_MODE")


@dataclass(frozen=True)
class WaterfallEpochObservation:
    """Per-epoch chain and emission observations for the settlement waterfall."""

    epoch_miner_emission_rao: int | None = None
    treasury_current_stake_rao: int | None = None
    staked_by_coldkey: dict[str, int] | None = None
    crown_credits_by_coldkey: dict[str, tuple[int, str]] | None = None
    bonus_credits_by_coldkey: dict[str, tuple[int, str]] | None = None
    owner_coldkey: str | None = None
    owner_hotkeys: tuple[str, ...] = ()
    last_epoch_block: int | None = None
    settled_intent_epochs: tuple[int, ...] = ()
    miner_etao_bps: int | None = None

    def __post_init__(self) -> None:
        if self.epoch_miner_emission_rao is not None and (
            type(self.epoch_miner_emission_rao) is not int
            or self.epoch_miner_emission_rao < 0
        ):
            raise RewardFailure("INVALID_EMISSION_RAO")
        if self.treasury_current_stake_rao is not None and (
            type(self.treasury_current_stake_rao) is not int
            or self.treasury_current_stake_rao < 0
        ):
            raise RewardFailure("INVALID_TREASURY_STAKE_RAO")
        if (
            self.staked_by_coldkey is not None
            and type(self.staked_by_coldkey) is not dict
        ):
            raise RewardFailure("INVALID_STAKE_OBSERVATION")
        if (
            self.crown_credits_by_coldkey is not None
            and type(self.crown_credits_by_coldkey) is not dict
        ):
            raise RewardFailure("INVALID_CREDIT_OBSERVATION")
        if (
            self.bonus_credits_by_coldkey is not None
            and type(self.bonus_credits_by_coldkey) is not dict
        ):
            raise RewardFailure("INVALID_BONUS_CREDIT_OBSERVATION")
        if self.owner_coldkey is not None:
            identifier(self.owner_coldkey)
        if type(self.owner_hotkeys) is not tuple:
            raise RewardFailure("INVALID_OWNER_HOTKEYS")
        for hk in self.owner_hotkeys:
            identifier(hk)
        if self.last_epoch_block is not None and (
            type(self.last_epoch_block) is not int or self.last_epoch_block < 0
        ):
            raise RewardFailure("INVALID_LAST_EPOCH_BLOCK")
        if type(self.settled_intent_epochs) is not tuple or any(
            type(ep) is not int or ep < 0 for ep in self.settled_intent_epochs
        ):
            raise RewardFailure("INVALID_SETTLED_INTENT_EPOCHS")
        if self.miner_etao_bps is not None and (
            type(self.miner_etao_bps) is not int
            or not 1 <= self.miner_etao_bps <= 10_000
        ):
            raise RewardFailure("INVALID_MINER_ETAO_BPS")


from .winner_decay import Winner, WinnerPolicy, winner_fraction


def epoch_bonus_rate(
    worst_sold_ratio: Fraction,
    window_bonus_rate_bps: int,
    zero_bonus_sold_bps: int,
    hold_window_epochs: int,
) -> Fraction:
    """Exact per-epoch bonus rate `r_epoch(S_c)`:
    - At `S_c == 0`: `window_bonus_rate_bps / (10_000 * hold_window_epochs)`
    - Linearly decays to `0` at `S_c >= zero_bonus_sold_bps / 10_000`."""
    if window_bonus_rate_bps == 0 or worst_sold_ratio < 0:
        return Fraction(0)
    cutoff = Fraction(zero_bonus_sold_bps, 10_000)
    if worst_sold_ratio >= cutoff:
        return Fraction(0)
    full_per_epoch = Fraction(window_bonus_rate_bps, 10_000 * hold_window_epochs)
    retention_factor = Fraction(1) - (worst_sold_ratio / cutoff)
    return full_per_epoch * retention_factor


def lot_vest_reign_multiplier(
    worst_sold_ratio: Fraction,
    free_sell_bps: int,
    zero_bonus_sold_bps: int,
) -> Fraction:
    """Retention multiplier for a `lot_vest_v1` Crown Reign given worst sold ratio `S`:
    - `S <= free_sell_bps / 10_000`: `1` (full penalty-free GPU cost allowance)
    - `free < S < cutoff`: linear taper `(cutoff - S) / (cutoff - free)`
    - `S >= cutoff`: `0` (forfeited)."""
    if worst_sold_ratio < 0:
        return Fraction(0)
    cutoff = Fraction(zero_bonus_sold_bps, 10_000)
    if worst_sold_ratio >= cutoff:
        return Fraction(0)
    free = Fraction(free_sell_bps, 10_000)
    if worst_sold_ratio <= free:
        return Fraction(1)
    return (cutoff - worst_sold_ratio) / (cutoff - free)


@dataclass(frozen=True)
class LotVestStatus:
    """Coldkey `lot_vest_v1` Hold Bonus evaluation at `current_epoch`."""

    eligible_principal_rao: int
    dripping_principal_rao: int
    desired_bonus_exact: Fraction
    desired_bonus_rao: int
    worst_sold_ratio: Fraction
    active_reigns_count: int
    forfeited_reigns_count: int
    graduated_reigns_count: int
    unpaid_bonus_rao: int


@dataclass
class _LotVestCrownLot:
    born_epoch: int
    initial_rao: int
    remaining_rao: int
    reign: _LotVestReign
    paid_bonus_rao: int = 0


@dataclass
class _LotVestReign:
    lots: list[_LotVestCrownLot]
    last_credit_epoch: int
    initial_rao: int = 0
    remaining_rao: int = 0
    worst_sold_ratio: Fraction = Fraction(0)
    forfeited: bool = False


@dataclass
class _LotVestStackEntry:
    kind: str  # "crown" or "external"
    born_epoch: int
    remaining_rao: int
    crown_lot: _LotVestCrownLot | None = None


def _lot_target_bonus_rao(
    lot: _LotVestCrownLot,
    window_bonus_rate_bps: int,
    free_sell_bps: int,
    zero_bonus_sold_bps: int,
) -> int:
    if lot.remaining_rao <= 0 or window_bonus_rate_bps == 0 or lot.reign.forfeited:
        return 0
    mult = lot_vest_reign_multiplier(
        lot.reign.worst_sold_ratio, free_sell_bps, zero_bonus_sold_bps
    )
    if mult <= 0:
        return 0
    if mult == 1:
        return (lot.remaining_rao * window_bonus_rate_bps) // 10_000
    return int(Fraction(lot.remaining_rao * window_bonus_rate_bps, 10_000) * mult)


def _reign_is_graduated_at(
    reign: _LotVestReign,
    epoch: int,
    *,
    prove_lock_epochs: int,
    drip_epochs: int,
    window_bonus_rate_bps: int,
    free_sell_bps: int,
    zero_bonus_sold_bps: int,
) -> bool:
    if reign.forfeited or not reign.lots:
        return False
    full_window = prove_lock_epochs + drip_epochs
    for lot in reign.lots:
        if epoch - lot.born_epoch < full_window:
            return False
        target = _lot_target_bonus_rao(
            lot, window_bonus_rate_bps, free_sell_bps, zero_bonus_sold_bps
        )
        if lot.paid_bonus_rao < target:
            return False
    return True


def _reign_is_open_at(
    reign: _LotVestReign,
    epoch: int,
    *,
    prove_lock_epochs: int,
    drip_epochs: int,
    reign_gap_epochs: int,
    window_bonus_rate_bps: int,
    free_sell_bps: int,
    zero_bonus_sold_bps: int,
) -> bool:
    if reign.forfeited or (epoch - reign.last_credit_epoch > reign_gap_epochs):
        return False
    return not _reign_is_graduated_at(
        reign,
        epoch,
        prove_lock_epochs=prove_lock_epochs,
        drip_epochs=drip_epochs,
        window_bonus_rate_bps=window_bonus_rate_bps,
        free_sell_bps=free_sell_bps,
        zero_bonus_sold_bps=zero_bonus_sold_bps,
    )


def _attribute_settled_bonus(
    crown_lots: list[_LotVestCrownLot],
    epoch: int,
    bonus_delta_rao: int,
    *,
    prove_lock_epochs: int,
    drip_epochs: int,
    window_bonus_rate_bps: int,
    free_sell_bps: int,
    zero_bonus_sold_bps: int,
) -> None:
    if bonus_delta_rao <= 0:
        return
    rem = bonus_delta_rao
    dripping: list[tuple[_LotVestCrownLot, int]] = []
    for lot in crown_lots:
        if epoch - lot.born_epoch < prove_lock_epochs:
            continue
        target = _lot_target_bonus_rao(
            lot, window_bonus_rate_bps, free_sell_bps, zero_bonus_sold_bps
        )
        if target > lot.paid_bonus_rao:
            dripping.append((lot, target))
    # Pass 1: single-epoch floor slice oldest-lot-first so parallel halving lots finish evenly.
    given: dict[int, int] = {}
    for idx, (lot, target) in enumerate(dripping):
        if rem <= 0:
            break
        unpaid = target - lot.paid_bonus_rao
        cap = min(unpaid, target // drip_epochs)
        take = min(rem, cap)
        if take > 0:
            lot.paid_bonus_rao += take
            given[idx] = take
            rem -= take
    # Pass 1b: ceil +1 rao dust per dripping lot oldest-first.
    if rem > 0:
        for idx, (lot, target) in enumerate(dripping):
            if rem <= 0:
                break
            unpaid = target - lot.paid_bonus_rao
            per_ep_ceil = (target + drip_epochs - 1) // drip_epochs
            cap = min(unpaid, max(0, per_ep_ceil - given.get(idx, 0)))
            take = min(rem, cap)
            if take > 0:
                lot.paid_bonus_rao += take
                rem -= take
    # Pass 2: batched/late settled bonus absorbed oldest-lot-first up to unpaid target.
    if rem > 0:
        for lot, target in dripping:
            if rem <= 0:
                break
            take = min(rem, max(0, target - lot.paid_bonus_rao))
            if take > 0:
                lot.paid_bonus_rao += take
                rem -= take


def _ratchet_reigns(reigns: list[_LotVestReign], cutoff: Fraction) -> None:
    for r in reigns:
        if not r.forfeited and r.initial_rao > 0:
            sold_r = r.initial_rao - r.remaining_rao
            r.worst_sold_ratio = max(
                r.worst_sold_ratio, Fraction(sold_r, r.initial_rao)
            )
            if r.worst_sold_ratio >= cutoff:
                r.forfeited = True


def _apply_lifo_drop(
    drop_rao: int,
    harvestable_bonus_rao: int,
    stack: list[_LotVestStackEntry],
    reigns: list[_LotVestReign],
    cutoff: Fraction,
) -> int:
    if drop_rao <= 0:
        return harvestable_bonus_rao
    rem = drop_rao
    from_bonus = min(rem, harvestable_bonus_rao)
    harvestable_bonus_rao -= from_bonus
    rem -= from_bonus
    while rem > 0 and stack:
        top = stack[-1]
        take = min(rem, top.remaining_rao)
        top.remaining_rao -= take
        if top.crown_lot is not None:
            top.crown_lot.remaining_rao = top.remaining_rao
            top.crown_lot.reign.remaining_rao -= take
        rem -= take
        if top.remaining_rao == 0:
            stack.pop()
    _ratchet_reigns(reigns, cutoff)
    return harvestable_bonus_rao


def _parse_rao_str(value: object) -> int:
    if type(value) is not str or not value or not value.isdigit():
        raise RewardFailure("HOLD_LEDGER_CORRUPTED")
    return int(value)


class HoldBonusLedger:
    """Per-epoch ledger of cumulative Challenge crown earnings `C(c, e)`,
    cumulative Hold Bonus earnings `H(c, e)`, and live Subnet-116 staked balances `B(c, e)`
    for point-in-time sold ratio and non-compounding principal evaluation.

    Anti-masking & 360-block snapshot cadence (intentional design choice):
    - Stake is sampled once per `360`-block epoch at the finalized snapshot block, tracking
      `external_stake_rao` and `last_observed_stake_rao` so pre-existing, bought, or
      transferred-in Alpha never masks selling mined rewards (`retained_mined_rao =
      max(0, B(c, e) - external_stake_rao)`).
    - Intra-epoch sell-and-rebuy within a single 360-block epoch intentionally requires
      buying back into the SN116 AMM pool before the epoch snapshot block — paying round-trip
      SN116 AMM swap fees and slippage while restoring full Alpha liquidity to the pool.

    Supports both direct SQLite files (`*.sqlite3`) and atomic JSONL files (`*.jsonl`,
    loaded into an in-memory SQLite engine and persisted atomically only on writes so
    `preview` and refused cycles never create or touch disk files)."""

    def __init__(self, path: Path | str):
        raw_path = str(path)
        self.path = Path(raw_path)
        self._jsonl_mode = raw_path != ":memory:" and raw_path.endswith(".jsonl")
        self._suppress_flush = False
        self._batch_mutated = False
        if self._jsonl_mode and self.path.is_symlink():
            raise RewardFailure("HOLD_LEDGER_SYMLINK_REFUSED")
        self._conn = sqlite3.connect(":memory:" if self._jsonl_mode else str(self.path))
        if not self._jsonl_mode:
            self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        with self._conn:
            self._conn.execute("""CREATE TABLE IF NOT EXISTS hold_coldkey_totals_v1 (
                    coldkey TEXT PRIMARY KEY,
                    cumulative_earned_rao TEXT NOT NULL,
                    cumulative_bonus_rao TEXT NOT NULL DEFAULT '0',
                    external_stake_rao TEXT NOT NULL DEFAULT '0',
                    last_observed_stake_rao TEXT DEFAULT NULL,
                    preferred_hotkey TEXT NOT NULL,
                    updated_epoch INTEGER NOT NULL
                )""")
            totals_cols = {
                r[1]
                for r in self._conn.execute(
                    "PRAGMA table_info(hold_coldkey_totals_v1)"
                ).fetchall()
            }
            if "cumulative_bonus_rao" not in totals_cols:
                self._conn.execute(
                    "ALTER TABLE hold_coldkey_totals_v1 ADD COLUMN cumulative_bonus_rao TEXT NOT NULL DEFAULT '0'"
                )
            if "external_stake_rao" not in totals_cols:
                self._conn.execute(
                    "ALTER TABLE hold_coldkey_totals_v1 ADD COLUMN external_stake_rao TEXT NOT NULL DEFAULT '0'"
                )
            if "last_observed_stake_rao" not in totals_cols:
                self._conn.execute(
                    "ALTER TABLE hold_coldkey_totals_v1 ADD COLUMN last_observed_stake_rao TEXT DEFAULT NULL"
                )
            self._conn.execute("""CREATE TABLE IF NOT EXISTS hold_epoch_credits_v1 (
                    epoch INTEGER NOT NULL,
                    coldkey TEXT NOT NULL,
                    earned_delta_rao TEXT NOT NULL,
                    hotkey TEXT NOT NULL,
                    PRIMARY KEY(epoch, coldkey)
                )""")
            self._conn.execute(
                """CREATE TABLE IF NOT EXISTS hold_epoch_bonus_credits_v1 (
                    epoch INTEGER NOT NULL,
                    coldkey TEXT NOT NULL,
                    bonus_delta_rao TEXT NOT NULL,
                    hotkey TEXT NOT NULL,
                    PRIMARY KEY(epoch, coldkey)
                )"""
            )
            self._conn.execute("""CREATE TABLE IF NOT EXISTS hold_epoch_samples_v1 (
                    epoch INTEGER NOT NULL,
                    coldkey TEXT NOT NULL,
                    staked_rao TEXT NOT NULL,
                    external_stake_rao TEXT NOT NULL DEFAULT '0',
                    cumulative_earned_rao TEXT NOT NULL,
                    cumulative_bonus_rao TEXT NOT NULL DEFAULT '0',
                    sold_rao TEXT NOT NULL,
                    PRIMARY KEY(epoch, coldkey)
                )""")
            samples_cols = {
                r[1]
                for r in self._conn.execute(
                    "PRAGMA table_info(hold_epoch_samples_v1)"
                ).fetchall()
            }
            if "cumulative_bonus_rao" not in samples_cols:
                self._conn.execute(
                    "ALTER TABLE hold_epoch_samples_v1 ADD COLUMN cumulative_bonus_rao TEXT NOT NULL DEFAULT '0'"
                )
            if "external_stake_rao" not in samples_cols:
                self._conn.execute(
                    "ALTER TABLE hold_epoch_samples_v1 ADD COLUMN external_stake_rao TEXT NOT NULL DEFAULT '0'"
                )
            for (ck,) in self._conn.execute(
                "SELECT coldkey FROM hold_coldkey_totals_v1 WHERE last_observed_stake_rao IS NULL"
            ).fetchall():
                latest_sample = self._conn.execute(
                    """SELECT staked_rao, external_stake_rao
                       FROM hold_epoch_samples_v1
                       WHERE coldkey=?
                       ORDER BY epoch DESC LIMIT 1""",
                    (ck,),
                ).fetchone()
                if latest_sample is not None:
                    self._conn.execute(
                        """UPDATE hold_coldkey_totals_v1
                           SET last_observed_stake_rao=?, external_stake_rao=?
                           WHERE coldkey=?""",
                        (latest_sample[0], latest_sample[1], ck),
                    )
            self._conn.execute("""CREATE TABLE IF NOT EXISTS hold_epoch_emissions_v1 (
                    epoch INTEGER PRIMARY KEY,
                    emission_rao TEXT NOT NULL
                )""")
            self._conn.execute("""CREATE TABLE IF NOT EXISTS hold_settled_intents_v1 (
                    intent_epoch INTEGER PRIMARY KEY
                )""")
            self._conn.execute("""CREATE TABLE IF NOT EXISTS hold_epoch_context_v1 (
                    epoch INTEGER PRIMARY KEY,
                    treasury_stake_rao TEXT NOT NULL,
                    miner_etao_bps INTEGER
                )""")
        if self._jsonl_mode and self.path.exists():
            self._load_jsonl()

    def _compute_external_stake_at(
        self,
        coldkey: str,
        epoch: int,
        staked_rao: int,
        cur_issued_rao: int,
    ) -> int:
        """Compute `external_stake_rao` for `coldkey` at `epoch` given current on-chain
        stake `staked_rao` and cumulative protocol-issued rewards `cur_issued_rao`."""
        if cur_issued_rao <= 0:
            return staked_rao
        prev_row = self._conn.execute(
            """SELECT staked_rao, external_stake_rao, cumulative_earned_rao, cumulative_bonus_rao
               FROM hold_epoch_samples_v1
               WHERE coldkey=? AND epoch < ?
               ORDER BY epoch DESC LIMIT 1""",
            (coldkey, epoch),
        ).fetchone()
        if prev_row is None:
            return max(0, staked_rao - cur_issued_rao)
        prev_staked = int(prev_row[0])
        prev_external = int(prev_row[1])
        prev_issued = int(prev_row[2]) + int(prev_row[3])
        delta_issued_rao = max(0, cur_issued_rao - prev_issued)
        if staked_rao > prev_staked + delta_issued_rao:
            return prev_external + (staked_rao - (prev_staked + delta_issued_rao))
        return prev_external

    def coldkey_stake_tracking(self, coldkey: str) -> tuple[int, int | None]:
        """Return `(external_stake_rao, last_observed_stake_rao)` for `coldkey`."""
        row = self._conn.execute(
            "SELECT external_stake_rao, last_observed_stake_rao FROM hold_coldkey_totals_v1 WHERE coldkey=?",
            (coldkey,),
        ).fetchone()
        if row is None:
            return 0, None
        return int(row[0]), (None if row[1] is None else int(row[1]))

    def _load_jsonl(self) -> None:
        if self.path.is_symlink() or not self.path.is_file():
            raise RewardFailure("HOLD_LEDGER_CORRUPTED")
        self._suppress_flush = True
        try:
            text = self.path.read_text(encoding="utf-8")
            req_sample_keys = {
                "kind",
                "epoch",
                "coldkey",
                "staked_rao",
                "cumulative_earned_rao",
                "cumulative_bonus_rao",
                "sold_rao",
            }
            opt_sample_keys = {"external_stake_rao", "last_observed_stake_rao"}
            for raw_line in text.splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                entry = json.loads(line)
                if type(entry) is not dict:
                    raise RewardFailure("HOLD_LEDGER_CORRUPTED")
                kind = entry.get("kind")
                if kind == "crown_credit.v1":
                    if set(entry) != {
                        "kind",
                        "epoch",
                        "coldkey",
                        "earned_delta_rao",
                        "hotkey",
                    }:
                        raise RewardFailure("HOLD_LEDGER_CORRUPTED")
                    self.record_crown_earnings(
                        entry["epoch"],
                        {
                            entry["coldkey"]: (
                                _parse_rao_str(entry["earned_delta_rao"]),
                                entry["hotkey"],
                            )
                        },
                    )
                elif kind == "bonus_credit.v1":
                    if set(entry) != {
                        "kind",
                        "epoch",
                        "coldkey",
                        "bonus_delta_rao",
                        "hotkey",
                    }:
                        raise RewardFailure("HOLD_LEDGER_CORRUPTED")
                    self.record_bonus_earnings(
                        entry["epoch"],
                        {
                            entry["coldkey"]: (
                                _parse_rao_str(entry["bonus_delta_rao"]),
                                entry["hotkey"],
                            )
                        },
                    )
                elif kind == "stake_sample.v1":
                    entry_keys = set(entry)
                    if not (
                        req_sample_keys
                        <= entry_keys
                        <= (req_sample_keys | opt_sample_keys)
                    ):
                        raise RewardFailure("HOLD_LEDGER_CORRUPTED")
                    ep = entry["epoch"]
                    ck = entry["coldkey"]
                    if type(ep) is not int or ep < 0:
                        raise RewardFailure("HOLD_LEDGER_CORRUPTED")
                    identifier(ck)
                    staked = _parse_rao_str(entry["staked_rao"])
                    earned = _parse_rao_str(entry["cumulative_earned_rao"])
                    bonus = _parse_rao_str(entry["cumulative_bonus_rao"])
                    sold = _parse_rao_str(entry["sold_rao"])
                    if "last_observed_stake_rao" in entry and (
                        _parse_rao_str(entry["last_observed_stake_rao"]) != staked
                    ):
                        raise RewardFailure("HOLD_LEDGER_CORRUPTED")
                    total_issued = earned + bonus
                    if earned == 0 and bonus > 0:
                        raise RewardFailure("HOLD_LEDGER_CORRUPTED")
                    cur = self._conn.execute(
                        "SELECT cumulative_earned_rao, cumulative_bonus_rao FROM hold_coldkey_totals_v1 WHERE coldkey=?",
                        (ck,),
                    ).fetchone()
                    cur_earned = int(cur[0]) if cur is not None else 0
                    cur_bonus = int(cur[1]) if cur is not None else 0
                    if cur_earned != earned or cur_bonus != bonus:
                        raise RewardFailure("HOLD_LEDGER_CORRUPTED")
                    expected_ext = self._compute_external_stake_at(
                        ck, ep, staked, total_issued
                    )
                    if "external_stake_rao" in entry:
                        external = _parse_rao_str(entry["external_stake_rao"])
                        if external != expected_ext:
                            raise RewardFailure("HOLD_LEDGER_CORRUPTED")
                    else:
                        # Backward-compatible load for legacy JSONL rows without external_stake_rao
                        expected_retained = max(0, staked - expected_ext)
                        if sold == total_issued - min(expected_retained, total_issued):
                            external = expected_ext
                        elif sold == total_issued - min(staked, total_issued):
                            external = 0
                        else:
                            raise RewardFailure("HOLD_LEDGER_CORRUPTED")
                    retained = max(0, staked - external)
                    if sold != total_issued - min(retained, total_issued):
                        raise RewardFailure("HOLD_LEDGER_CORRUPTED")
                    with self._conn:
                        self._conn.execute(
                            """INSERT INTO hold_epoch_samples_v1
                               (epoch, coldkey, staked_rao, external_stake_rao,
                                cumulative_earned_rao, cumulative_bonus_rao, sold_rao)
                               VALUES (?,?,?,?,?,?,?)""",
                            (
                                ep,
                                ck,
                                str(staked),
                                str(external),
                                str(earned),
                                str(bonus),
                                str(sold),
                            ),
                        )
                        self._conn.execute(
                            """INSERT INTO hold_coldkey_totals_v1
                               (coldkey, cumulative_earned_rao, cumulative_bonus_rao,
                                external_stake_rao, last_observed_stake_rao, preferred_hotkey, updated_epoch)
                               VALUES (?, ?, ?, ?, ?, '', ?)
                               ON CONFLICT(coldkey) DO UPDATE SET
                                 external_stake_rao=excluded.external_stake_rao,
                                 last_observed_stake_rao=excluded.last_observed_stake_rao,
                                 updated_epoch=MAX(hold_coldkey_totals_v1.updated_epoch, excluded.updated_epoch)""",
                            (
                                ck,
                                str(earned),
                                str(bonus),
                                str(external),
                                str(staked),
                                ep,
                            ),
                        )
                elif kind == "epoch_emission.v1":
                    if set(entry) != {"kind", "epoch", "epoch_miner_emission_rao"}:
                        raise RewardFailure("HOLD_LEDGER_CORRUPTED")
                    self.record_epoch_emission(
                        entry["epoch"],
                        _parse_rao_str(entry["epoch_miner_emission_rao"]),
                    )
                elif kind == "settled_intent.v1":
                    if set(entry) != {"kind", "intent_epoch"}:
                        raise RewardFailure("HOLD_LEDGER_CORRUPTED")
                    si_epoch = entry["intent_epoch"]
                    if type(si_epoch) is not int or si_epoch < 0:
                        raise RewardFailure("HOLD_LEDGER_CORRUPTED")
                    self.record_settled_intents((si_epoch,))
                elif kind == "epoch_context.v1":
                    if set(entry) != {
                        "kind",
                        "epoch",
                        "treasury_stake_rao",
                        "miner_etao_bps",
                    }:
                        raise RewardFailure("HOLD_LEDGER_CORRUPTED")
                    etao_val = entry["miner_etao_bps"]
                    if etao_val is not None and (
                        type(etao_val) is not int or not 1 <= etao_val <= 10_000
                    ):
                        raise RewardFailure("HOLD_LEDGER_CORRUPTED")
                    self.record_epoch_context(
                        entry["epoch"],
                        _parse_rao_str(entry["treasury_stake_rao"]),
                        etao_val,
                    )
                else:
                    raise RewardFailure("HOLD_LEDGER_CORRUPTED")
        except RewardFailure:
            self._conn.close()
            raise
        except Exception:  # noqa: BLE001 - closed JSONL validation error
            self._conn.close()
            raise RewardFailure("HOLD_LEDGER_CORRUPTED") from None
        finally:
            self._suppress_flush = False
            self._batch_mutated = False

    def _flush_jsonl(self) -> None:
        if not self._jsonl_mode:
            return
        if self._suppress_flush:
            self._batch_mutated = True
            return
        if self.path.is_symlink():
            raise RewardFailure("HOLD_LEDGER_SYMLINK_REFUSED")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        epoch_rows = self._conn.execute("""SELECT epoch FROM hold_epoch_credits_v1
               UNION SELECT epoch FROM hold_epoch_bonus_credits_v1
               UNION SELECT epoch FROM hold_epoch_samples_v1
               UNION SELECT epoch FROM hold_epoch_emissions_v1
               UNION SELECT epoch FROM hold_epoch_context_v1
               UNION SELECT intent_epoch AS epoch FROM hold_settled_intents_v1
               ORDER BY epoch ASC""").fetchall()
        lines: list[str] = []
        for (ep,) in epoch_rows:
            for ck, delta_s, hk in self._conn.execute(
                "SELECT coldkey, earned_delta_rao, hotkey FROM hold_epoch_credits_v1 WHERE epoch=? ORDER BY coldkey",
                (ep,),
            ).fetchall():
                lines.append(
                    json.dumps(
                        {
                            "kind": "crown_credit.v1",
                            "epoch": ep,
                            "coldkey": ck,
                            "earned_delta_rao": delta_s,
                            "hotkey": hk,
                        },
                        sort_keys=True,
                        separators=(",", ":"),
                    )
                )
            for ck, delta_s, hk in self._conn.execute(
                "SELECT coldkey, bonus_delta_rao, hotkey FROM hold_epoch_bonus_credits_v1 WHERE epoch=? ORDER BY coldkey",
                (ep,),
            ).fetchall():
                lines.append(
                    json.dumps(
                        {
                            "kind": "bonus_credit.v1",
                            "epoch": ep,
                            "coldkey": ck,
                            "bonus_delta_rao": delta_s,
                            "hotkey": hk,
                        },
                        sort_keys=True,
                        separators=(",", ":"),
                    )
                )
            for (
                ck,
                staked_s,
                external_s,
                earned_s,
                bonus_s,
                sold_s,
            ) in self._conn.execute(
                """SELECT coldkey, staked_rao, external_stake_rao,
                          cumulative_earned_rao, cumulative_bonus_rao, sold_rao
                   FROM hold_epoch_samples_v1 WHERE epoch=? ORDER BY coldkey""",
                (ep,),
            ).fetchall():
                lines.append(
                    json.dumps(
                        {
                            "kind": "stake_sample.v1",
                            "epoch": ep,
                            "coldkey": ck,
                            "staked_rao": staked_s,
                            "external_stake_rao": external_s,
                            "last_observed_stake_rao": staked_s,
                            "cumulative_earned_rao": earned_s,
                            "cumulative_bonus_rao": bonus_s,
                            "sold_rao": sold_s,
                        },
                        sort_keys=True,
                        separators=(",", ":"),
                    )
                )
            em_row = self._conn.execute(
                "SELECT emission_rao FROM hold_epoch_emissions_v1 WHERE epoch=?",
                (ep,),
            ).fetchone()
            if em_row is not None:
                lines.append(
                    json.dumps(
                        {
                            "kind": "epoch_emission.v1",
                            "epoch": ep,
                            "epoch_miner_emission_rao": em_row[0],
                        },
                        sort_keys=True,
                        separators=(",", ":"),
                    )
                )
            ctx_row = self._conn.execute(
                "SELECT treasury_stake_rao, miner_etao_bps FROM hold_epoch_context_v1 WHERE epoch=?",
                (ep,),
            ).fetchone()
            if ctx_row is not None:
                lines.append(
                    json.dumps(
                        {
                            "kind": "epoch_context.v1",
                            "epoch": ep,
                            "treasury_stake_rao": ctx_row[0],
                            "miner_etao_bps": (
                                None if ctx_row[1] is None else int(ctx_row[1])
                            ),
                        },
                        sort_keys=True,
                        separators=(",", ":"),
                    )
                )
            si_row = self._conn.execute(
                "SELECT intent_epoch FROM hold_settled_intents_v1 WHERE intent_epoch=?",
                (ep,),
            ).fetchone()
            if si_row is not None:
                lines.append(
                    json.dumps(
                        {
                            "kind": "settled_intent.v1",
                            "intent_epoch": int(si_row[0]),
                        },
                        sort_keys=True,
                        separators=(",", ":"),
                    )
                )
        payload = ("\n".join(lines) + ("\n" if lines else "")).encode("utf-8")
        fd, tmp_name = tempfile.mkstemp(
            prefix=".hold_bonus_ledger.", dir=str(self.path.parent)
        )
        try:
            os.fchmod(fd, 0o600)
            os.write(fd, payload)
            os.fsync(fd)
            os.close(fd)
            fd = -1
            os.replace(tmp_name, self.path)
        except BaseException:
            if fd != -1:
                os.close(fd)
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def close(self) -> None:
        self._conn.close()

    @contextmanager
    def batch(self):
        """Coalesce multiple ledger mutations into a single atomic JSONL flush."""
        prev_suppress = self._suppress_flush
        prev_mutated = self._batch_mutated
        self._suppress_flush = True
        self._batch_mutated = False
        succeeded = False
        try:
            yield
            succeeded = True
        finally:
            mutated = self._batch_mutated
            self._suppress_flush = prev_suppress
            if succeeded:
                if not prev_suppress and mutated:
                    self._flush_jsonl()
                    self._batch_mutated = False
                else:
                    self._batch_mutated = prev_mutated or mutated
            else:
                self._batch_mutated = prev_mutated

    def settled_intent_epochs(self) -> frozenset[int]:
        """Return all `intent_epoch` values already credited into this ledger."""
        rows = self._conn.execute(
            "SELECT intent_epoch FROM hold_settled_intents_v1 ORDER BY intent_epoch ASC"
        ).fetchall()
        return frozenset(int(r[0]) for r in rows)

    def record_settled_intents(self, intent_epochs: Iterable[int]) -> None:
        """Idempotently record `intent_epoch`s whose settled payouts were credited."""
        cleaned: list[int] = []
        for ep in intent_epochs:
            if type(ep) is not int or ep < 0:
                raise RewardFailure("INVALID_EPOCH")
            cleaned.append(ep)
        if not cleaned:
            return
        mutated = False
        with self._conn:
            for ep in sorted(set(cleaned)):
                existing = self._conn.execute(
                    "SELECT 1 FROM hold_settled_intents_v1 WHERE intent_epoch=?",
                    (ep,),
                ).fetchone()
                if existing is not None:
                    continue
                self._conn.execute(
                    "INSERT INTO hold_settled_intents_v1(intent_epoch) VALUES (?)",
                    (ep,),
                )
                mutated = True
        if mutated:
            self._flush_jsonl()

    def record_epoch_emission(self, epoch: int, emission_rao: int) -> None:
        """Idempotently record observed `epoch_miner_emission_rao` for `epoch`."""
        if type(epoch) is not int or epoch < 0:
            raise RewardFailure("INVALID_EPOCH")
        if type(emission_rao) is not int or emission_rao < 0:
            raise RewardFailure("INVALID_EMISSION_RAO")
        mutated = False
        with self._conn:
            prev = self._conn.execute(
                "SELECT emission_rao FROM hold_epoch_emissions_v1 WHERE epoch=?",
                (epoch,),
            ).fetchone()
            if prev is not None:
                if int(prev[0]) != emission_rao:
                    raise RewardFailure("CONFLICTING_EPOCH_EMISSION")
                return
            self._conn.execute(
                "INSERT INTO hold_epoch_emissions_v1(epoch, emission_rao) VALUES (?,?)",
                (epoch, str(emission_rao)),
            )
            mutated = True
        if mutated:
            self._flush_jsonl()

    def epoch_emission(self, epoch: int) -> int | None:
        row = self._conn.execute(
            "SELECT emission_rao FROM hold_epoch_emissions_v1 WHERE epoch=?",
            (epoch,),
        ).fetchone()
        return None if row is None else int(row[0])

    def record_epoch_context(
        self,
        epoch: int,
        treasury_current_stake_rao: int,
        miner_etao_bps: int | None = None,
    ) -> None:
        """Idempotently record `treasury_current_stake_rao` and `miner_etao_bps` observed at `epoch`."""
        if type(epoch) is not int or epoch < 0:
            raise RewardFailure("INVALID_EPOCH")
        if (
            type(treasury_current_stake_rao) is not int
            or treasury_current_stake_rao < 0
        ):
            raise RewardFailure("INVALID_STAKE_RAO")
        if miner_etao_bps is not None and (
            type(miner_etao_bps) is not int or not 1 <= miner_etao_bps <= 10_000
        ):
            raise RewardFailure("INVALID_MINER_ETAO_BPS")
        mutated = False
        with self._conn:
            prev = self._conn.execute(
                "SELECT treasury_stake_rao, miner_etao_bps FROM hold_epoch_context_v1 WHERE epoch=?",
                (epoch,),
            ).fetchone()
            if prev is not None:
                prev_etao = None if prev[1] is None else int(prev[1])
                if (
                    int(prev[0]) != treasury_current_stake_rao
                    or prev_etao != miner_etao_bps
                ):
                    raise RewardFailure("CONFLICTING_EPOCH_CONTEXT")
                return
            self._conn.execute(
                "INSERT INTO hold_epoch_context_v1(epoch, treasury_stake_rao, miner_etao_bps) VALUES (?,?,?)",
                (epoch, str(treasury_current_stake_rao), miner_etao_bps),
            )
            mutated = True
        if mutated:
            self._flush_jsonl()

    def epoch_context(self, epoch: int) -> tuple[int, int | None] | None:
        """Return `(treasury_current_stake_rao, miner_etao_bps)` recorded at `epoch`, or `None`."""
        row = self._conn.execute(
            "SELECT treasury_stake_rao, miner_etao_bps FROM hold_epoch_context_v1 WHERE epoch=?",
            (epoch,),
        ).fetchone()
        if row is None:
            return None
        return int(row[0]), (None if row[1] is None else int(row[1]))

    def epoch_stakes(self, epoch: int) -> dict[str, int]:
        """Return `coldkey -> staked_rao` sampled at `epoch`."""
        rows = self._conn.execute(
            "SELECT coldkey, staked_rao FROM hold_epoch_samples_v1 WHERE epoch=?",
            (epoch,),
        ).fetchall()
        return {r[0]: int(r[1]) for r in rows}

    def latest_recorded_epoch_before(self, epoch: int) -> int | None:
        """Return the highest epoch `< epoch` recorded in this ledger, or None."""
        row = self._conn.execute(
            """SELECT MAX(ep) FROM (
                   SELECT MAX(epoch) AS ep FROM hold_epoch_emissions_v1 WHERE epoch < ?
                   UNION ALL
                   SELECT MAX(epoch) AS ep FROM hold_epoch_credits_v1 WHERE epoch < ?
                   UNION ALL
                   SELECT MAX(epoch) AS ep FROM hold_epoch_bonus_credits_v1 WHERE epoch < ?
                   UNION ALL
                   SELECT MAX(epoch) AS ep FROM hold_epoch_samples_v1 WHERE epoch < ?
               )""",
            (epoch, epoch, epoch, epoch),
        ).fetchone()
        return None if row is None or row[0] is None else int(row[0])

    def record_crown_earnings(
        self,
        epoch: int,
        credits: dict[str, tuple[int, str]],
    ) -> None:
        """Idempotently record Challenge crown Alpha earned in `epoch`.
        `credits` maps `coldkey -> (earned_delta_rao, king_hotkey)`."""
        if type(epoch) is not int or epoch < 0:
            raise RewardFailure("INVALID_EPOCH")
        mutated = False
        with self._conn:
            for coldkey, (delta_rao, hotkey) in sorted(credits.items()):
                identifier(coldkey)
                identifier(hotkey)
                if type(delta_rao) is not int or delta_rao < 0:
                    raise RewardFailure("INVALID_EARNED_RAO")
                if delta_rao == 0:
                    continue
                existing = self._conn.execute(
                    "SELECT earned_delta_rao, hotkey FROM hold_epoch_credits_v1 WHERE epoch=? AND coldkey=?",
                    (epoch, coldkey),
                ).fetchone()
                if existing is not None:
                    if int(existing[0]) != delta_rao or existing[1] != hotkey:
                        raise RewardFailure("CONFLICTING_EPOCH_CREDIT")
                    continue
                cur = self._conn.execute(
                    "SELECT cumulative_earned_rao FROM hold_coldkey_totals_v1 WHERE coldkey=?",
                    (coldkey,),
                ).fetchone()
                prev_total = int(cur[0]) if cur is not None else 0
                new_total = prev_total + delta_rao
                self._conn.execute(
                    "INSERT INTO hold_epoch_credits_v1(epoch, coldkey, earned_delta_rao, hotkey) VALUES (?,?,?,?)",
                    (epoch, coldkey, str(delta_rao), hotkey),
                )
                self._conn.execute(
                    """INSERT INTO hold_coldkey_totals_v1(coldkey, cumulative_earned_rao, preferred_hotkey, updated_epoch)
                       VALUES (?,?,?,?)
                       ON CONFLICT(coldkey) DO UPDATE SET
                         cumulative_earned_rao=excluded.cumulative_earned_rao,
                         preferred_hotkey=excluded.preferred_hotkey,
                         updated_epoch=MAX(hold_coldkey_totals_v1.updated_epoch, excluded.updated_epoch)""",
                    (coldkey, str(new_total), hotkey, epoch),
                )
                mutated = True
        if mutated:
            self._flush_jsonl()

    def record_bonus_earnings(
        self,
        epoch: int,
        credits: dict[str, tuple[int, str]],
    ) -> None:
        """Idempotently record Miner Hold Bonus Alpha earned in `epoch`.
        `credits` maps `coldkey -> (bonus_delta_rao, recipient_hotkey)`."""
        if type(epoch) is not int or epoch < 0:
            raise RewardFailure("INVALID_EPOCH")
        mutated = False
        with self._conn:
            for coldkey, (delta_rao, hotkey) in sorted(credits.items()):
                identifier(coldkey)
                identifier(hotkey)
                if type(delta_rao) is not int or delta_rao < 0:
                    raise RewardFailure("INVALID_EARNED_RAO")
                if delta_rao == 0:
                    continue
                existing = self._conn.execute(
                    "SELECT bonus_delta_rao, hotkey FROM hold_epoch_bonus_credits_v1 WHERE epoch=? AND coldkey=?",
                    (epoch, coldkey),
                ).fetchone()
                if existing is not None:
                    if int(existing[0]) != delta_rao or existing[1] != hotkey:
                        raise RewardFailure("CONFLICTING_EPOCH_BONUS_CREDIT")
                    continue
                cur = self._conn.execute(
                    "SELECT cumulative_bonus_rao FROM hold_coldkey_totals_v1 WHERE coldkey=?",
                    (coldkey,),
                ).fetchone()
                prev_bonus = int(cur[0]) if cur is not None else 0
                new_bonus = prev_bonus + delta_rao
                self._conn.execute(
                    "INSERT INTO hold_epoch_bonus_credits_v1(epoch, coldkey, bonus_delta_rao, hotkey) VALUES (?,?,?,?)",
                    (epoch, coldkey, str(delta_rao), hotkey),
                )
                self._conn.execute(
                    """INSERT INTO hold_coldkey_totals_v1
                       (coldkey, cumulative_earned_rao, cumulative_bonus_rao, preferred_hotkey, updated_epoch)
                       VALUES (?, '0', ?, ?, ?)
                       ON CONFLICT(coldkey) DO UPDATE SET
                         cumulative_bonus_rao=excluded.cumulative_bonus_rao,
                         preferred_hotkey=excluded.preferred_hotkey,
                         updated_epoch=MAX(hold_coldkey_totals_v1.updated_epoch, excluded.updated_epoch)""",
                    (coldkey, str(new_bonus), hotkey, epoch),
                )
                mutated = True
        if mutated:
            self._flush_jsonl()

    def sample_epoch_stakes(
        self,
        epoch: int,
        staked_by_coldkey: dict[str, int],
        *,
        extra_coldkeys: Iterable[str] = (),
    ) -> None:
        """Sample live Subnet-116 stake `B(c, epoch)` once per 360-block epoch.
        Tracks `external_stake_rao` and `last_observed_stake_rao` per coldkey so pre-existing,
        bought, or transferred-in Alpha never masks selling mined rewards (`retained_mined_rao =
        max(0, B - external_stake_rao)`)."""
        if type(epoch) is not int or epoch < 0:
            raise RewardFailure("INVALID_EPOCH")
        if type(staked_by_coldkey) is not dict:
            raise RewardFailure("INVALID_STAKE_OBSERVATION")
        extra_ck_set = {identifier(ck) for ck in extra_coldkeys}
        for ck, staked_val in staked_by_coldkey.items():
            identifier(ck)
            if type(staked_val) is not int or staked_val < 0:
                raise RewardFailure("INVALID_STAKE_RAO")
        mutated = False
        with self._conn:
            totals_map = {
                ck: (int(earned_s), int(bonus_s), last_obs_s)
                for ck, earned_s, bonus_s, last_obs_s in self._conn.execute(
                    """SELECT coldkey, cumulative_earned_rao, cumulative_bonus_rao, last_observed_stake_rao
                       FROM hold_coldkey_totals_v1"""
                ).fetchall()
            }
            for ck, (earned_rao, _bonus_rao, _last_obs_s) in sorted(totals_map.items()):
                if earned_rao > 0 and ck not in staked_by_coldkey:
                    raise RewardFailure("MISSING_COLDKEY_STAKE_OBSERVATION")
            for ck in sorted(extra_ck_set):
                if ck not in staked_by_coldkey:
                    raise RewardFailure("MISSING_COLDKEY_STAKE_OBSERVATION")

            candidate_cks = sorted(
                {
                    ck
                    for ck, (earned_rao, _b, last_obs_s) in totals_map.items()
                    if earned_rao > 0
                    or (last_obs_s is not None and ck in staked_by_coldkey)
                }
                | {ck for ck, val in staked_by_coldkey.items() if val > 0}
                | extra_ck_set
            )
            for coldkey in candidate_cks:
                staked_rao = staked_by_coldkey[coldkey]
                earned_rao, bonus_rao, _last_obs_s = totals_map.get(
                    coldkey, (0, 0, None)
                )
                total_issued_rao = earned_rao + bonus_rao
                prev = self._conn.execute(
                    """SELECT staked_rao, external_stake_rao, cumulative_earned_rao, cumulative_bonus_rao
                       FROM hold_epoch_samples_v1 WHERE epoch=? AND coldkey=?""",
                    (epoch, coldkey),
                ).fetchone()
                external_rao = self._compute_external_stake_at(
                    coldkey, epoch, staked_rao, total_issued_rao
                )
                if prev is not None:
                    if (
                        int(prev[0]) != staked_rao
                        or int(prev[1]) != external_rao
                        or int(prev[2]) != earned_rao
                        or int(prev[3]) != bonus_rao
                    ):
                        raise RewardFailure("CONFLICTING_EPOCH_STAKE_SAMPLE")
                    continue
                retained_mined_rao = max(0, staked_rao - external_rao)
                held_total = min(retained_mined_rao, total_issued_rao)
                sold_rao = total_issued_rao - held_total
                self._conn.execute(
                    """INSERT INTO hold_epoch_samples_v1
                       (epoch, coldkey, staked_rao, external_stake_rao,
                        cumulative_earned_rao, cumulative_bonus_rao, sold_rao)
                       VALUES (?,?,?,?,?,?,?)""",
                    (
                        epoch,
                        coldkey,
                        str(staked_rao),
                        str(external_rao),
                        str(earned_rao),
                        str(bonus_rao),
                        str(sold_rao),
                    ),
                )
                self._conn.execute(
                    """INSERT INTO hold_coldkey_totals_v1
                       (coldkey, cumulative_earned_rao, cumulative_bonus_rao,
                        external_stake_rao, last_observed_stake_rao, preferred_hotkey, updated_epoch)
                       VALUES (?, ?, ?, ?, ?, '', ?)
                       ON CONFLICT(coldkey) DO UPDATE SET
                         external_stake_rao=excluded.external_stake_rao,
                         last_observed_stake_rao=excluded.last_observed_stake_rao,
                         updated_epoch=MAX(hold_coldkey_totals_v1.updated_epoch, excluded.updated_epoch)""",
                    (
                        coldkey,
                        str(earned_rao),
                        str(bonus_rao),
                        str(external_rao),
                        str(staked_rao),
                        epoch,
                    ),
                )
                mutated = True
        if mutated:
            self._flush_jsonl()

    def tracked_coldkeys(self) -> list[tuple[str, int, str]]:
        """Return `(coldkey, cumulative_earned_rao, preferred_hotkey)` for all tracked winners."""
        rows = self._conn.execute(
            "SELECT coldkey, cumulative_earned_rao, preferred_hotkey FROM hold_coldkey_totals_v1 ORDER BY coldkey"
        ).fetchall()
        return [(r[0], int(r[1]), r[2]) for r in rows if int(r[1]) > 0]

    def has_epoch_observation(self, epoch: int) -> bool:
        """Whether `epoch` has already been committed via `record_epoch_emission`, `record_epoch_context`, or `sample_epoch_stakes`."""
        if type(epoch) is not int or epoch < 0:
            raise RewardFailure("INVALID_EPOCH")
        if (
            self.epoch_emission(epoch) is not None
            or self.epoch_context(epoch) is not None
        ):
            return True
        row = self._conn.execute(
            "SELECT 1 FROM hold_epoch_samples_v1 WHERE epoch=? LIMIT 1", (epoch,)
        ).fetchone()
        return row is not None

    def epoch_crown_credits(self, epoch: int) -> dict[str, tuple[int, str]]:
        """Return committed `coldkey -> (earned_delta_rao, hotkey)` recorded at `epoch`."""
        rows = self._conn.execute(
            "SELECT coldkey, earned_delta_rao, hotkey FROM hold_epoch_credits_v1 WHERE epoch=?",
            (epoch,),
        ).fetchall()
        return {r[0]: (int(r[1]), r[2]) for r in rows}

    def epoch_bonus_credits(self, epoch: int) -> dict[str, tuple[int, str]]:
        """Return committed `coldkey -> (bonus_delta_rao, hotkey)` recorded at `epoch`."""
        rows = self._conn.execute(
            "SELECT coldkey, bonus_delta_rao, hotkey FROM hold_epoch_bonus_credits_v1 WHERE epoch=?",
            (epoch,),
        ).fetchall()
        return {r[0]: (int(r[1]), r[2]) for r in rows}

    def tracked_coldkeys_preview(
        self,
        current_epoch: int,
        crown_credits_by_coldkey: dict[str, tuple[int, str]] | None = None,
        bonus_credits_by_coldkey: dict[str, tuple[int, str]] | None = None,
    ) -> list[tuple[str, int, str]]:
        """Read-only preview of `(coldkey, cumulative_earned_rao, preferred_hotkey)` at `current_epoch`,
        overlaying `crown_credits_by_coldkey` and `bonus_credits_by_coldkey` without mutating SQLite tables.
        """
        if type(current_epoch) is not int or current_epoch < 0:
            raise RewardFailure("INVALID_EPOCH")
        totals: dict[str, tuple[int, str]] = {}
        rows = self._conn.execute(
            "SELECT coldkey, cumulative_earned_rao, preferred_hotkey, updated_epoch FROM hold_coldkey_totals_v1"
        ).fetchall()
        for coldkey, earned_s, pref_hk, updated_epoch in rows:
            earned = int(earned_s)
            if int(updated_epoch) > current_epoch:
                later = self._conn.execute(
                    "SELECT earned_delta_rao FROM hold_epoch_credits_v1 WHERE coldkey=? AND epoch>?",
                    (coldkey, current_epoch),
                ).fetchall()
                earned -= sum(int(r[0]) for r in later)
            totals[coldkey] = (earned, pref_hk)
        if crown_credits_by_coldkey:
            for coldkey, (delta_rao, hotkey) in sorted(
                crown_credits_by_coldkey.items()
            ):
                identifier(coldkey)
                identifier(hotkey)
                if type(delta_rao) is not int or delta_rao < 0:
                    raise RewardFailure("INVALID_EARNED_RAO")
                if delta_rao == 0:
                    continue
                existing = self._conn.execute(
                    "SELECT earned_delta_rao, hotkey FROM hold_epoch_credits_v1 WHERE epoch=? AND coldkey=?",
                    (current_epoch, coldkey),
                ).fetchone()
                if existing is not None:
                    if int(existing[0]) != delta_rao or existing[1] != hotkey:
                        raise RewardFailure("CONFLICTING_EPOCH_CREDIT")
                    continue
                prev_earned = totals[coldkey][0] if coldkey in totals else 0
                totals[coldkey] = (prev_earned + delta_rao, hotkey)
        if bonus_credits_by_coldkey:
            for coldkey, (delta_rao, hotkey) in sorted(
                bonus_credits_by_coldkey.items()
            ):
                identifier(coldkey)
                identifier(hotkey)
                if type(delta_rao) is not int or delta_rao < 0:
                    raise RewardFailure("INVALID_EARNED_RAO")
                if delta_rao == 0:
                    continue
                existing_bonus = self._conn.execute(
                    "SELECT bonus_delta_rao, hotkey FROM hold_epoch_bonus_credits_v1 WHERE epoch=? AND coldkey=?",
                    (current_epoch, coldkey),
                ).fetchone()
                if existing_bonus is not None:
                    if (
                        int(existing_bonus[0]) != delta_rao
                        or existing_bonus[1] != hotkey
                    ):
                        raise RewardFailure("CONFLICTING_EPOCH_BONUS_CREDIT")
                    continue
                prev_earned = totals[coldkey][0] if coldkey in totals else 0
                totals[coldkey] = (prev_earned, hotkey)
        return [
            (ck, earned, hk)
            for ck, (earned, hk) in sorted(totals.items())
            if earned > 0
        ]

    def window_status(
        self,
        coldkey: str,
        current_epoch: int,
        window_epochs: int,
    ) -> tuple[int, Fraction] | None:
        """Return `(eligible_held_now_rao, worst_sold_ratio)` over `[current_epoch - window_epochs + 1, current_epoch]`.
        Requires a current-epoch sample (`epoch == current_epoch`) with `cumulative_earned_rao > 0`.
        """
        start_epoch = max(0, current_epoch - window_epochs + 1)
        rows = self._conn.execute(
            """SELECT epoch, staked_rao, external_stake_rao,
                      cumulative_earned_rao, cumulative_bonus_rao, sold_rao
               FROM hold_epoch_samples_v1
               WHERE coldkey=? AND epoch BETWEEN ? AND ?
               ORDER BY epoch ASC""",
            (coldkey, start_epoch, current_epoch),
        ).fetchall()
        if not rows or rows[-1][0] != current_epoch:
            return None
        cur_crown = int(rows[-1][3])
        if cur_crown <= 0:
            return None
        worst = Fraction(0)
        for _ep, _staked_s, _ext_s, earned_s, bonus_s, sold_s in rows:
            total_issued = int(earned_s) + int(bonus_s)
            sold = int(sold_s)
            if total_issued > 0:
                ratio = Fraction(sold, total_issued)
                worst = max(worst, ratio)
        cur_staked = int(rows[-1][1])
        cur_external = int(rows[-1][2])
        cur_bonus = int(rows[-1][4])
        cur_total_issued = cur_crown + cur_bonus
        retained_mined_now = max(0, cur_staked - cur_external)
        eligible_held_now = (
            (cur_crown * min(retained_mined_now, cur_total_issued)) // cur_total_issued
            if cur_total_issued > 0
            else 0
        )
        return eligible_held_now, worst

    def window_status_preview(
        self,
        coldkey: str,
        current_epoch: int,
        window_epochs: int,
        *,
        pending_credit_rao: int = 0,
        pending_credit_hotkey: str | None = None,
        pending_bonus_rao: int = 0,
        pending_bonus_hotkey: str | None = None,
        pending_stake_rao: int | None = None,
    ) -> tuple[int, Fraction] | None:
        """Read-only preview of `(eligible_held_now_rao, worst_sold_ratio)` at `current_epoch`,
        overlaying any pending current-epoch crown/bonus credits and stake sample in memory without mutating SQLite.
        """
        if type(current_epoch) is not int or current_epoch < 0:
            raise RewardFailure("INVALID_EPOCH")
        if type(pending_credit_rao) is not int or pending_credit_rao < 0:
            raise RewardFailure("INVALID_EARNED_RAO")
        if pending_credit_hotkey is not None:
            identifier(pending_credit_hotkey)
        if type(pending_bonus_rao) is not int or pending_bonus_rao < 0:
            raise RewardFailure("INVALID_EARNED_RAO")
        if pending_bonus_hotkey is not None:
            identifier(pending_bonus_hotkey)
        cur_row = self._conn.execute(
            "SELECT cumulative_earned_rao, cumulative_bonus_rao, updated_epoch FROM hold_coldkey_totals_v1 WHERE coldkey=?",
            (coldkey,),
        ).fetchone()
        cur_earned_total = int(cur_row[0]) if cur_row is not None else 0
        cur_bonus_total = int(cur_row[1]) if cur_row is not None else 0
        if cur_row is not None and int(cur_row[2]) > current_epoch:
            later = self._conn.execute(
                "SELECT earned_delta_rao FROM hold_epoch_credits_v1 WHERE coldkey=? AND epoch>?",
                (coldkey, current_epoch),
            ).fetchall()
            cur_earned_total -= sum(int(r[0]) for r in later)
            later_bonus = self._conn.execute(
                "SELECT bonus_delta_rao FROM hold_epoch_bonus_credits_v1 WHERE coldkey=? AND epoch>?",
                (coldkey, current_epoch),
            ).fetchall()
            cur_bonus_total -= sum(int(r[0]) for r in later_bonus)
        if pending_credit_rao > 0:
            existing = self._conn.execute(
                "SELECT earned_delta_rao, hotkey FROM hold_epoch_credits_v1 WHERE epoch=? AND coldkey=?",
                (current_epoch, coldkey),
            ).fetchone()
            if existing is not None:
                if int(existing[0]) != pending_credit_rao or (
                    pending_credit_hotkey is not None
                    and existing[1] != pending_credit_hotkey
                ):
                    raise RewardFailure("CONFLICTING_EPOCH_CREDIT")
            else:
                cur_earned_total += pending_credit_rao
        if pending_bonus_rao > 0:
            existing_bonus = self._conn.execute(
                "SELECT bonus_delta_rao, hotkey FROM hold_epoch_bonus_credits_v1 WHERE epoch=? AND coldkey=?",
                (current_epoch, coldkey),
            ).fetchone()
            if existing_bonus is not None:
                if int(existing_bonus[0]) != pending_bonus_rao or (
                    pending_bonus_hotkey is not None
                    and existing_bonus[1] != pending_bonus_hotkey
                ):
                    raise RewardFailure("CONFLICTING_EPOCH_BONUS_CREDIT")
            else:
                cur_bonus_total += pending_bonus_rao
        start_epoch = max(0, current_epoch - window_epochs + 1)
        rows = self._conn.execute(
            """SELECT epoch, staked_rao, external_stake_rao,
                      cumulative_earned_rao, cumulative_bonus_rao, sold_rao
               FROM hold_epoch_samples_v1
               WHERE coldkey=? AND epoch BETWEEN ? AND ?
               ORDER BY epoch ASC""",
            (coldkey, start_epoch, current_epoch),
        ).fetchall()
        effective_stake_rao = pending_stake_rao
        if (
            effective_stake_rao is None
            and (pending_credit_rao > 0 or pending_bonus_rao > 0)
            and rows
            and rows[-1][0] == current_epoch
        ):
            effective_stake_rao = int(rows[-1][1])
        if effective_stake_rao is not None:
            if type(effective_stake_rao) is not int or effective_stake_rao < 0:
                raise RewardFailure("INVALID_STAKE_RAO")
            if cur_earned_total <= 0:
                return None
            cur_total_issued = cur_earned_total + cur_bonus_total
            ext_now = self._compute_external_stake_at(
                coldkey, current_epoch, effective_stake_rao, cur_total_issued
            )
            retained_now = max(0, effective_stake_rao - ext_now)
            held_now = min(retained_now, cur_total_issued)
            sold_now = cur_total_issued - held_now
            cur_sample = (
                current_epoch,
                str(effective_stake_rao),
                str(ext_now),
                str(cur_earned_total),
                str(cur_bonus_total),
                str(sold_now),
            )
            effective_rows = [r for r in rows if r[0] < current_epoch] + [cur_sample]
        else:
            effective_rows = rows
        if not effective_rows or effective_rows[-1][0] != current_epoch:
            return None
        cur_crown = int(effective_rows[-1][3])
        if cur_crown <= 0:
            return None
        worst = Fraction(0)
        for _ep, _staked_s, _ext_s, earned_s, bonus_s, sold_s in effective_rows:
            total_issued = int(earned_s) + int(bonus_s)
            sold = int(sold_s)
            if total_issued > 0:
                ratio = Fraction(sold, total_issued)
                worst = max(worst, ratio)
        cur_staked = int(effective_rows[-1][1])
        cur_external = int(effective_rows[-1][2])
        cur_bonus = int(effective_rows[-1][4])
        cur_total_issued = cur_crown + cur_bonus
        retained_mined_now = max(0, cur_staked - cur_external)
        eligible_held_now = (
            (cur_crown * min(retained_mined_now, cur_total_issued)) // cur_total_issued
            if cur_total_issued > 0
            else 0
        )
        return eligible_held_now, worst

    def preferred_hotkey_since(
        self,
        coldkey: str,
        min_epoch_exclusive: int,
        max_epoch: int,
    ) -> str | None:
        """Return most recent Crown credit hotkey strictly after `min_epoch_exclusive` up to `max_epoch`."""
        row = self._conn.execute(
            """SELECT hotkey FROM hold_epoch_credits_v1
               WHERE coldkey=? AND epoch>? AND epoch<=?
               ORDER BY epoch DESC LIMIT 1""",
            (coldkey, min_epoch_exclusive, max_epoch),
        ).fetchone()
        return None if row is None else str(row[0])

    def lot_vest_status(
        self,
        coldkey: str,
        current_epoch: int,
        waterfall: WaterfallConfig,
    ) -> LotVestStatus | None:
        """Return `lot_vest_v1` status for `coldkey` at `current_epoch` from committed ledger rows."""
        return self.lot_vest_status_preview(coldkey, current_epoch, waterfall)

    def lot_vest_status_preview(
        self,
        coldkey: str,
        current_epoch: int,
        waterfall: WaterfallConfig,
        *,
        pending_credit_rao: int = 0,
        pending_credit_hotkey: str | None = None,
        pending_bonus_rao: int = 0,
        pending_bonus_hotkey: str | None = None,
        pending_stake_rao: int | None = None,
        pending_settled_intent_epochs: Iterable[int] = (),
    ) -> LotVestStatus | None:
        """Read-only chronological LIFO + Reign replay of `lot_vest_v1` at `current_epoch`,
        overlaying any pending current-epoch crown/bonus credits, stake observation, and
        matured settled-intent epochs in memory.
        """
        if type(current_epoch) is not int or current_epoch < 0:
            raise RewardFailure("INVALID_EPOCH")
        if type(waterfall) is not WaterfallConfig:
            raise TypeError("a WaterfallConfig is required")
        if type(pending_credit_rao) is not int or pending_credit_rao < 0:
            raise RewardFailure("INVALID_EARNED_RAO")
        if pending_credit_hotkey is not None:
            identifier(pending_credit_hotkey)
        if type(pending_bonus_rao) is not int or pending_bonus_rao < 0:
            raise RewardFailure("INVALID_EARNED_RAO")
        if pending_bonus_hotkey is not None:
            identifier(pending_bonus_hotkey)
        if pending_stake_rao is not None and (
            type(pending_stake_rao) is not int or pending_stake_rao < 0
        ):
            raise RewardFailure("INVALID_STAKE_RAO")
        pending_settled_set: set[int] = set()
        for ie in pending_settled_intent_epochs:
            if type(ie) is not int or ie < 0:
                raise RewardFailure("INVALID_SETTLED_INTENT_EPOCHS")
            pending_settled_set.add(ie)

        crown_by_ep = {
            int(ep): int(delta_s)
            for ep, delta_s in self._conn.execute(
                """SELECT epoch, earned_delta_rao FROM hold_epoch_credits_v1
                   WHERE coldkey=? AND epoch<=? ORDER BY epoch ASC""",
                (coldkey, current_epoch),
            ).fetchall()
            if int(delta_s) > 0
        }
        if pending_credit_rao > 0:
            existing = self._conn.execute(
                "SELECT earned_delta_rao, hotkey FROM hold_epoch_credits_v1 WHERE epoch=? AND coldkey=?",
                (current_epoch, coldkey),
            ).fetchone()
            if existing is not None:
                if int(existing[0]) != pending_credit_rao or (
                    pending_credit_hotkey is not None
                    and existing[1] != pending_credit_hotkey
                ):
                    raise RewardFailure("CONFLICTING_EPOCH_CREDIT")
            else:
                crown_by_ep[current_epoch] = pending_credit_rao

        bonus_by_ep = {
            int(ep): int(delta_s)
            for ep, delta_s in self._conn.execute(
                """SELECT epoch, bonus_delta_rao FROM hold_epoch_bonus_credits_v1
                   WHERE coldkey=? AND epoch<=? ORDER BY epoch ASC""",
                (coldkey, current_epoch),
            ).fetchall()
            if int(delta_s) > 0
        }
        if pending_bonus_rao > 0:
            existing_bonus = self._conn.execute(
                "SELECT bonus_delta_rao, hotkey FROM hold_epoch_bonus_credits_v1 WHERE epoch=? AND coldkey=?",
                (current_epoch, coldkey),
            ).fetchone()
            if existing_bonus is not None:
                if int(existing_bonus[0]) != pending_bonus_rao or (
                    pending_bonus_hotkey is not None
                    and existing_bonus[1] != pending_bonus_hotkey
                ):
                    raise RewardFailure("CONFLICTING_EPOCH_BONUS_CREDIT")
            else:
                bonus_by_ep[current_epoch] = pending_bonus_rao

        stake_by_ep = {
            int(ep): int(staked_s)
            for ep, staked_s in self._conn.execute(
                """SELECT epoch, staked_rao FROM hold_epoch_samples_v1
                   WHERE coldkey=? AND epoch<=? ORDER BY epoch ASC""",
                (coldkey, current_epoch),
            ).fetchall()
        }
        if pending_stake_rao is not None:
            stake_by_ep[current_epoch] = pending_stake_rao
        if current_epoch not in stake_by_ep:
            return None

        gf = waterfall.grandfathered_for(coldkey)
        gf_active = gf is not None and current_epoch >= gf.clean_hold_start_epoch

        prove_lock = waterfall.prove_lock_epochs
        drip_epochs = waterfall.effective_drip_epochs
        rate_bps = waterfall.window_bonus_rate_bps
        free_bps = waterfall.free_sell_bps
        zero_bps = waterfall.zero_bonus_sold_bps
        gap_epochs = waterfall.reign_gap_epochs
        cutoff = Fraction(zero_bps, 10_000)

        reigns: list[_LotVestReign] = []
        crown_lots: list[_LotVestCrownLot] = []
        stack: list[_LotVestStackEntry] = []
        harvestable_bonus_rao = 0

        backfill_clamp_ep: int | None = None
        if gf_active:
            assert gf is not None
            clean_ep = gf.clean_hold_start_epoch
            min_all_credit_ep = min(crown_by_ep) if crown_by_ep else None
            if min_all_credit_ep is not None and min_all_credit_ep > clean_ep:
                has_pre_clean_settled = any(
                    ie < clean_ep for ie in pending_settled_set
                ) or (
                    self._conn.execute(
                        "SELECT 1 FROM hold_settled_intents_v1 WHERE intent_epoch < ? LIMIT 1",
                        (clean_ep,),
                    ).fetchone()
                    is not None
                )
                if has_pre_clean_settled:
                    backfill_clamp_ep = min_all_credit_ep
            crown_by_ep = {e: v for e, v in crown_by_ep.items() if e > clean_ep}
            bonus_by_ep = {e: v for e, v in bonus_by_ep.items() if e > clean_ep}
            stake_by_ep = {e: v for e, v in stake_by_ep.items() if e >= clean_ep}
            if current_epoch not in stake_by_ep:
                return None
            if clean_ep in stake_by_ep and stake_by_ep[clean_ep] > gf.initial_crown_rao:
                stack.append(
                    _LotVestStackEntry(
                        "external",
                        clean_ep,
                        stake_by_ep[clean_ep] - gf.initial_crown_rao,
                    )
                )
            reign0 = _LotVestReign(
                lots=[],
                last_credit_epoch=clean_ep,
                initial_rao=gf.initial_crown_rao,
                remaining_rao=gf.initial_crown_rao,
            )
            lot0 = _LotVestCrownLot(
                born_epoch=clean_ep,
                initial_rao=gf.initial_crown_rao,
                remaining_rao=gf.initial_crown_rao,
                reign=reign0,
            )
            reign0.lots.append(lot0)
            reigns.append(reign0)
            crown_lots.append(lot0)
            stack.append(
                _LotVestStackEntry("crown", clean_ep, gf.initial_crown_rao, lot0)
            )
            if clean_ep in stake_by_ep and stake_by_ep[clean_ep] < gf.initial_crown_rao:
                harvestable_bonus_rao = _apply_lifo_drop(
                    gf.initial_crown_rao - stake_by_ep[clean_ep],
                    harvestable_bonus_rao,
                    stack,
                    reigns,
                    cutoff,
                )
            event_epochs = sorted(
                (set(crown_by_ep) | set(bonus_by_ep) | set(stake_by_ep)) - {clean_ep}
            )
        else:
            event_epochs = sorted(
                set(crown_by_ep) | set(bonus_by_ep) | set(stake_by_ep)
            )

        for ep in event_epochs:
            prev_tracked = harvestable_bonus_rao + sum(e.remaining_rao for e in stack)
            bonus_delta = bonus_by_ep.get(ep, 0)
            if bonus_delta > 0:
                harvestable_bonus_rao += bonus_delta
                _attribute_settled_bonus(
                    crown_lots,
                    ep,
                    bonus_delta,
                    prove_lock_epochs=prove_lock,
                    drip_epochs=drip_epochs,
                    window_bonus_rate_bps=rate_bps,
                    free_sell_bps=free_bps,
                    zero_bonus_sold_bps=zero_bps,
                )

            crown_delta = crown_by_ep.get(ep, 0)
            staked_ep = stake_by_ep.get(ep)
            if (
                backfill_clamp_ep is not None
                and ep == backfill_clamp_ep
                and staked_ep is not None
                and gf is not None
            ):
                # First waterfall epoch > clean_ep absorbed historical v4 lump-sum backfill
                # (`settled_intent` < clean_ep): strip only pre-clean_ep excess above
                # Opening Lot / prior tracked stake while keeping real post-clean_ep sells!
                clamp_base = max(gf.initial_crown_rao, prev_tracked + bonus_delta)
                crown_delta = min(crown_delta, max(0, staked_ep - clamp_base))
            expected_after_credits = prev_tracked + bonus_delta + crown_delta
            # Push any net external/pre-existing inflow before same-epoch Crown lot so
            # pre-existing stake or same-epoch buys can never mask selling the new Crown.
            if staked_ep is not None and staked_ep > expected_after_credits:
                stack.append(
                    _LotVestStackEntry(
                        "external", ep, staked_ep - expected_after_credits
                    )
                )

            if crown_delta > 0:
                if reigns and _reign_is_open_at(
                    reigns[-1],
                    ep,
                    prove_lock_epochs=prove_lock,
                    drip_epochs=drip_epochs,
                    reign_gap_epochs=gap_epochs,
                    window_bonus_rate_bps=rate_bps,
                    free_sell_bps=free_bps,
                    zero_bonus_sold_bps=zero_bps,
                ):
                    reign = reigns[-1]
                else:
                    reign = _LotVestReign(lots=[], last_credit_epoch=ep)
                    reigns.append(reign)
                lot = _LotVestCrownLot(
                    born_epoch=ep,
                    initial_rao=crown_delta,
                    remaining_rao=crown_delta,
                    reign=reign,
                )
                reign.lots.append(lot)
                reign.initial_rao += crown_delta
                reign.remaining_rao += crown_delta
                reign.last_credit_epoch = ep
                crown_lots.append(lot)
                stack.append(_LotVestStackEntry("crown", ep, crown_delta, lot))

            if staked_ep is not None and staked_ep < expected_after_credits:
                harvestable_bonus_rao = _apply_lifo_drop(
                    expected_after_credits - staked_ep,
                    harvestable_bonus_rao,
                    stack,
                    reigns,
                    cutoff,
                )

        if not crown_lots:
            return None

        desired_alpha = Fraction(0)
        eligible_principal = 0
        dripping_principal = 0
        unpaid_total = 0
        for r in reigns:
            for lot in r.lots:
                if lot.remaining_rao <= 0:
                    continue
                eligible_principal += lot.remaining_rao
                if current_epoch - lot.born_epoch < prove_lock:
                    continue
                target = _lot_target_bonus_rao(lot, rate_bps, free_bps, zero_bps)
                unpaid = max(0, target - lot.paid_bonus_rao)
                if unpaid <= 0:
                    continue
                dripping_principal += lot.remaining_rao
                unpaid_total += unpaid
                desired_alpha += min(Fraction(unpaid), Fraction(target, drip_epochs))

        forfeited_count = sum(1 for r in reigns if r.forfeited)
        graduated_count = sum(
            1
            for r in reigns
            if _reign_is_graduated_at(
                r,
                current_epoch,
                prove_lock_epochs=prove_lock,
                drip_epochs=drip_epochs,
                window_bonus_rate_bps=rate_bps,
                free_sell_bps=free_bps,
                zero_bonus_sold_bps=zero_bps,
            )
        )
        active_count = sum(
            1
            for r in reigns
            if not r.forfeited
            and not _reign_is_graduated_at(
                r,
                current_epoch,
                prove_lock_epochs=prove_lock,
                drip_epochs=drip_epochs,
                window_bonus_rate_bps=rate_bps,
                free_sell_bps=free_bps,
                zero_bonus_sold_bps=zero_bps,
            )
        )
        non_forfeited = [r for r in reigns if not r.forfeited]
        worst_ratio = (
            max(r.worst_sold_ratio for r in non_forfeited)
            if non_forfeited
            else reigns[-1].worst_sold_ratio
        )
        return LotVestStatus(
            eligible_principal_rao=eligible_principal,
            dripping_principal_rao=dripping_principal,
            desired_bonus_exact=desired_alpha,
            desired_bonus_rao=int(desired_alpha),
            worst_sold_ratio=worst_ratio,
            active_reigns_count=active_count,
            forfeited_reigns_count=forfeited_count,
            graduated_reigns_count=graduated_count,
            unpaid_bonus_rao=unpaid_total,
        )


def _context_id(challenge_name: str) -> str:
    import hashlib

    return hashlib.sha256(
        f"carbon.testnet.winner.v1:{challenge_name}".encode()
    ).hexdigest()


def _holder_dict(p: Participant) -> dict:
    return {
        "hotkey": p.hotkey,
        "coldkey": p.coldkey,
        "registered_at": p.registered_at,
    }


def _resolve_coldkey_recipient(
    coldkey: str,
    preferred_hotkey: str,
    snapshot: MetagraphSnapshot,
    forbidden_hotkeys: set[str],
) -> Participant | None:
    """Resolve an active registered UID for `coldkey` on `snapshot`, preferring `preferred_hotkey`."""
    pref = snapshot.resolve(preferred_hotkey)
    if (
        pref is not None
        and pref.coldkey == coldkey
        and pref.hotkey not in forbidden_hotkeys
    ):
        return pref
    candidates = [
        p
        for p in snapshot.participants
        if p.coldkey == coldkey and p.hotkey not in forbidden_hotkeys
    ]
    if not candidates:
        return None
    # Deterministic lowest-UID tie-break if preferred_hotkey deregistered
    return min(candidates, key=lambda p: p.uid)


def _distribute_sinks(
    budget_q12: int,
    pins: tuple[PinnedTreasurySink, ...],
    registered: dict[str, Participant],
    publisher_hotkey: str | None,
    owner_hotkeys: tuple[str, ...],
    *,
    absorb_remainder: bool = False,
) -> dict[tuple[str, str, int], int]:
    """Distribute `budget_q12` across healthy identity-pinned sink UIDs.
    Enforces `MIN_POSITIVE_U16_Q12` (`CRIT-02`) so no sink allocation ever quantizes to `u16 = 0`
    during publication; if splitting across all sinks would drop `per_sink` below the u16 quantum,
    fan-out narrows to `budget_q12 // MIN_POSITIVE_U16_Q12` sinks."""
    out: dict[tuple[str, str, int], int] = {}
    if budget_q12 < MIN_POSITIVE_U16_Q12 or not pins:
        return out
    active: list[Participant] = []
    for pin in pins:
        p = registered.get(pin.hotkey)
        if (
            p is not None
            and (p.coldkey, p.registered_at) == (pin.coldkey, pin.registered_at)
            and p.hotkey != publisher_hotkey
            and p.hotkey not in owner_hotkeys
        ):
            active.append(p)
    if not active:
        return out
    max_playable = min(len(active), budget_q12 // MIN_POSITIVE_U16_Q12)
    if max_playable <= 0:
        return out
    active = active[:max_playable]
    per_sink, rem = divmod(budget_q12, len(active))
    for idx, p in enumerate(active):
        amt = per_sink + (1 if absorb_remainder and idx < rem else 0)
        if amt > 0:
            skey = (p.hotkey, p.coldkey, p.registered_at)
            out[skey] = out.get(skey, 0) + amt
    return out


def _waterfill_distribute(
    budget: int, items: list[tuple[int, int, int]]
) -> dict[int, int]:
    """Deterministically distribute `budget` across `(idx, weight, cap)` items
    proportionally to `max(1, weight)`, never exceeding each item's `cap`.
    Pure integer arithmetic; requires `0 <= budget <= sum(cap for _, _, cap in items)`."""
    alloc = {idx: 0 for idx, _, _ in items}
    rem_budget = budget
    active = [(idx, max(1, w), cap) for idx, w, cap in items if cap > 0]
    while rem_budget > 0 and active:
        total_w = sum(w for _, w, _ in active)
        progressed = False
        next_active = []
        grants: list[tuple[int, int, int, int]] = []
        for idx, w, cap in active:
            grant = min(cap, (rem_budget * w) // total_w)
            grants.append((idx, w, cap, grant))
        granted_sum = sum(g for _, _, _, g in grants)
        if granted_sum > 0:
            progressed = True
            rem_budget -= granted_sum
            for idx, w, cap, g in grants:
                alloc[idx] += g
                if cap - g > 0:
                    next_active.append((idx, w, cap - g))
        else:
            for idx, w, cap in sorted(active, key=lambda t: (-t[1], t[0])):
                if rem_budget <= 0:
                    if cap > 0:
                        next_active.append((idx, w, cap))
                    continue
                alloc[idx] += 1
                rem_budget -= 1
                progressed = True
                if cap - 1 > 0:
                    next_active.append((idx, w, cap - 1))
        if not progressed:
            break
        active = next_active
    return alloc


def compute_waterfall_targets(
    policy: WinnerPolicy,
    waterfall: WaterfallConfig,
    snapshot: MetagraphSnapshot,
    winners: dict[str, Winner],
    *,
    epoch: int,
    hold_ledger: HoldBonusLedger | None = None,
    epoch_miner_emission_rao: int | None = None,
    treasury_current_stake_rao: int | None = None,
    staked_by_coldkey: dict[str, int] | None = None,
    crown_credits_by_coldkey: dict[str, tuple[int, str]] | None = None,
    bonus_credits_by_coldkey: dict[str, tuple[int, str]] | None = None,
    owner_coldkey: str | None = None,
    owner_hotkeys: tuple[str, ...] = (),
    publisher_hotkey: str | None = None,
    canary_hotkeys: frozenset[str] = frozenset(),
    miner_etao_bps: int | None = None,
    settled_intent_epochs: tuple[int, ...] = (),
) -> dict:
    """Compute one 360-block epoch's complete settlement waterfall in exact Q12 units:
      Rung 1: Active Challenge King(s) (`winners`)
      Rung 2: Miner Hold Bonus (`hold_bonus`, capped at `min(hold_cap_q12, decayed_from_active_kings_q12)`)
      Rung 3: Community Treasury Sink(s) (`treasury`, capped by `treasury_stake_cap_rao` headroom)
      Rung 4: Holder Loyalty Sink(s) (`loyalty`, when `waterfall.has_loyalty_rung`) + UID 0 Burn fallback (`burn`)
    Total across all output buckets equals `Q12` always."""
    if type(policy) is not WinnerPolicy:
        raise TypeError("a WinnerPolicy is required")
    if type(waterfall) is not WaterfallConfig:
        raise TypeError("a WaterfallConfig is required")
    if type(snapshot) is not MetagraphSnapshot:
        raise TypeError("a MetagraphSnapshot is required")
    unknown = set(winners) - set(policy.challenges)
    if unknown:
        raise RewardFailure("CHALLENGE_NOT_IN_POLICY")
    if type(settled_intent_epochs) is not tuple or any(
        type(ep) is not int or ep < 0 for ep in settled_intent_epochs
    ):
        raise RewardFailure("INVALID_SETTLED_INTENT_EPOCHS")
    if waterfall.total_slots is not None and waterfall.total_slots < len(
        policy.challenges
    ):
        raise RewardFailure("INVALID_TOTAL_SLOTS")
    if policy.network == "finney" and owner_coldkey is None:
        raise RewardFailure("OWNER_COLDKEY_REQUIRED")
    if (
        hold_ledger is not None
        and waterfall.hold_cap_q12 > 0
        and waterfall.window_bonus_rate_bps > 0
        and epoch_miner_emission_rao is None
    ):
        raise RewardFailure("EMISSION_OBSERVATION_REQUIRED")

    registered = {p.hotkey: p for p in snapshot.participants}
    all_sinks = waterfall.treasury_sinks + waterfall.loyalty_sinks
    sink_hotkeys = {s.hotkey for s in all_sinks}
    sink_coldkeys = {s.coldkey for s in all_sinks}
    forbidden_hotkeys = set(owner_hotkeys) | set(canary_hotkeys) | sink_hotkeys
    if publisher_hotkey is not None:
        forbidden_hotkeys.add(publisher_hotkey)

    king_excluded_coldkeys = set(waterfall.excluded_coldkeys) | sink_coldkeys
    if owner_coldkey is not None and policy.network != "testnet":
        king_excluded_coldkeys.add(owner_coldkey)

    excluded_coldkeys = set(king_excluded_coldkeys)
    if owner_coldkey is not None:
        excluded_coldkeys.add(owner_coldkey)

    use_overlay = (
        crown_credits_by_coldkey is not None
        or bonus_credits_by_coldkey is not None
        or staked_by_coldkey is not None
    )
    tracked_overlay: list[tuple[str, int, str]] | None = None
    base_tracked: list[tuple[str, int, str]] = []
    if hold_ledger is not None:
        if use_overlay:
            base_tracked = hold_ledger.tracked_coldkeys_preview(
                epoch, crown_credits_by_coldkey, bonus_credits_by_coldkey
            )
        else:
            base_tracked = hold_ledger.tracked_coldkeys()
        if (
            waterfall.hold_mode == HOLD_MODE_LOT_VEST_V1
            and waterfall.grandfathered_lots
        ):
            by_ck = {ck: (earned, hk) for ck, earned, hk in base_tracked}
            for gf in waterfall.grandfathered_lots:
                if epoch < gf.clean_hold_start_epoch:
                    continue
                overlay_hk = (
                    crown_credits_by_coldkey[gf.coldkey][1]
                    if crown_credits_by_coldkey
                    and gf.coldkey in crown_credits_by_coldkey
                    and crown_credits_by_coldkey[gf.coldkey][0] > 0
                    and epoch > gf.clean_hold_start_epoch
                    else None
                )
                newer_hk = overlay_hk or hold_ledger.preferred_hotkey_since(
                    gf.coldkey, gf.clean_hold_start_epoch, epoch
                )
                prev_earned = by_ck[gf.coldkey][0] if gf.coldkey in by_ck else 0
                by_ck[gf.coldkey] = (
                    max(prev_earned, gf.initial_crown_rao),
                    newer_hk or gf.hotkey,
                )
            base_tracked = [
                (ck, earned, hk)
                for ck, (earned, hk) in sorted(by_ck.items())
                if earned > 0
            ]
        if use_overlay:
            tracked_overlay = base_tracked
            if staked_by_coldkey is not None:
                for coldkey, cum_earned, _pref_hk in tracked_overlay:
                    if cum_earned <= 0:
                        continue
                    if coldkey not in staked_by_coldkey:
                        raise RewardFailure("MISSING_COLDKEY_STAKE_OBSERVATION")
                    staked_rao = staked_by_coldkey[coldkey]
                    if type(staked_rao) is not int or staked_rao < 0:
                        raise RewardFailure("INVALID_STAKE_RAO")

    # ---------------- Challenge Budget & eTAO Loyalty Delta ----------------
    min_miner_q12 = 0
    if waterfall.min_miner_subnet_bps is not None:
        if miner_etao_bps is None:
            raise RewardFailure("MINER_ETAO_OBSERVATION_REQUIRED")
        min_miner_q12 = min(
            Q12,
            (Q12 * waterfall.min_miner_subnet_bps + miner_etao_bps - 1)
            // miner_etao_bps,
        )

    challenge_pool_q12 = Q12
    if waterfall.challenge_pool_etao_anchor_bps is not None:
        if miner_etao_bps is None:
            raise RewardFailure("MINER_ETAO_OBSERVATION_REQUIRED")
        if miner_etao_bps > waterfall.challenge_pool_etao_anchor_bps:
            challenge_pool_q12 = (
                Q12 * waterfall.challenge_pool_etao_anchor_bps
            ) // miner_etao_bps
    if min_miner_q12 > challenge_pool_q12:
        challenge_pool_q12 = min_miner_q12
    etao_loyalty_delta_q12 = Q12 - challenge_pool_q12

    effective_slots = (
        waterfall.total_slots
        if waterfall.total_slots is not None
        else len(policy.challenges)
    )
    slot_share_q12 = challenge_pool_q12 // effective_slots
    reserved_slots_q12 = challenge_pool_q12 - (slot_share_q12 * len(policy.challenges))

    # ---------------- Rung 1: Active Challenge Kings ----------------
    raw_rows = []
    payable_members: list[Participant | None] = []
    empty_challenge_slots_q12 = 0
    for challenge in policy.challenges:
        w = winners.get(challenge)
        member = registered.get(w.hotkey) if w is not None else None
        if (
            w is None
            or member is None
            or w.hotkey in forbidden_hotkeys
            or member.coldkey in king_excluded_coldkeys
        ):
            raw_rows.append((challenge, 0, None, False))
            payable_members.append(None)
            empty_challenge_slots_q12 += slot_share_q12
            continue
        amt = slot_share_q12 * winner_fraction(w.clock_ms, snapshot.timestamp_ms) // Q12
        if amt > 0 and waterfall.enforce_king_u16_floor and amt < MIN_POSITIVE_U16_Q12:
            amt = min(slot_share_q12, MIN_POSITIVE_U16_Q12)
        raw_rows.append((challenge, amt, member if amt > 0 else None, True))
        payable_members.append(member)

    challenge_rows = []
    king_aggregate: dict[tuple[str, str, int], int] = {}
    king_total_q12 = 0
    decayed_from_active_kings_q12 = 0
    for challenge, earned, member, has_payable_king in raw_rows:
        holder = _holder_dict(member) if member is not None else None
        challenge_rows.append(
            {
                "context_id": _context_id(challenge),
                "allocated": slot_share_q12,
                "earned": earned,
                "unearned": slot_share_q12 - earned,
                "holder": holder,
            }
        )
        if has_payable_king:
            decayed_from_active_kings_q12 += slot_share_q12 - earned
        if earned and member is not None:
            key = (member.hotkey, member.coldkey, member.registered_at)
            king_aggregate[key] = king_aggregate.get(key, 0) + earned
            king_total_q12 += earned

    if king_total_q12 + decayed_from_active_kings_q12 > challenge_pool_q12:
        raise RewardFailure("OVER_ALLOCATED")

    # ---------------- Rung 2: Miner Hold Bonus (Active-King Decay Only) ----------------
    bonus_aggregate: dict[tuple[str, str, int], int] = {}
    scaled_hold_cap_q12 = (waterfall.hold_cap_q12 * challenge_pool_q12) // Q12
    bonus_cap_q12 = min(scaled_hold_cap_q12, decayed_from_active_kings_q12)
    if (
        bonus_cap_q12 > 0
        and waterfall.window_bonus_rate_bps > 0
        and hold_ledger is not None
        and epoch_miner_emission_rao is not None
        and epoch_miner_emission_rao > 0
    ):
        desired_by_key: dict[tuple[str, str, int], int] = {}
        tracked = tracked_overlay if tracked_overlay is not None else base_tracked
        for coldkey, _cum_earned, pref_hk in tracked:
            if coldkey in excluded_coldkeys:
                continue
            credit_entry = (
                (crown_credits_by_coldkey or {}).get(coldkey) if use_overlay else None
            )
            bonus_entry = (
                (bonus_credits_by_coldkey or {}).get(coldkey) if use_overlay else None
            )
            pending_stake = (
                staked_by_coldkey[coldkey]
                if use_overlay and staked_by_coldkey is not None
                else None
            )
            if waterfall.hold_mode == HOLD_MODE_LOT_VEST_V1:
                if use_overlay:
                    lot_status = hold_ledger.lot_vest_status_preview(
                        coldkey,
                        epoch,
                        waterfall,
                        pending_credit_rao=(
                            credit_entry[0] if credit_entry is not None else 0
                        ),
                        pending_credit_hotkey=(
                            credit_entry[1] if credit_entry is not None else None
                        ),
                        pending_bonus_rao=(
                            bonus_entry[0] if bonus_entry is not None else 0
                        ),
                        pending_bonus_hotkey=(
                            bonus_entry[1] if bonus_entry is not None else None
                        ),
                        pending_stake_rao=pending_stake,
                        pending_settled_intent_epochs=settled_intent_epochs,
                    )
                else:
                    lot_status = hold_ledger.lot_vest_status(coldkey, epoch, waterfall)
                if lot_status is None or lot_status.desired_bonus_exact <= 0:
                    continue
                target_alpha_rao = lot_status.desired_bonus_exact
            else:
                if use_overlay:
                    status = hold_ledger.window_status_preview(
                        coldkey,
                        epoch,
                        waterfall.hold_window_epochs,
                        pending_credit_rao=(
                            credit_entry[0] if credit_entry is not None else 0
                        ),
                        pending_credit_hotkey=(
                            credit_entry[1] if credit_entry is not None else None
                        ),
                        pending_bonus_rao=(
                            bonus_entry[0] if bonus_entry is not None else 0
                        ),
                        pending_bonus_hotkey=(
                            bonus_entry[1] if bonus_entry is not None else None
                        ),
                        pending_stake_rao=pending_stake,
                    )
                else:
                    status = hold_ledger.window_status(
                        coldkey, epoch, waterfall.hold_window_epochs
                    )
                if status is None:
                    continue
                eligible_held_rao, worst_sold = status
                if eligible_held_rao <= 0:
                    continue
                rate = epoch_bonus_rate(
                    worst_sold,
                    waterfall.window_bonus_rate_bps,
                    waterfall.zero_bonus_sold_bps,
                    waterfall.hold_window_epochs,
                )
                if rate <= 0:
                    continue
                target_alpha_rao = Fraction(eligible_held_rao) * rate
            recipient = _resolve_coldkey_recipient(
                coldkey, pref_hk, snapshot, forbidden_hotkeys
            )
            if recipient is None:
                continue
            desired_q12 = int((target_alpha_rao * Q12) // epoch_miner_emission_rao)
            if desired_q12 > 0:
                rkey = (recipient.hotkey, recipient.coldkey, recipient.registered_at)
                desired_by_key[rkey] = desired_by_key.get(rkey, 0) + desired_q12

        total_desired = sum(desired_by_key.values())
        if 0 < total_desired <= bonus_cap_q12:
            bonus_aggregate = dict(desired_by_key)
        elif total_desired > bonus_cap_q12:
            for rkey, w_q12 in sorted(desired_by_key.items()):
                scaled = (w_q12 * bonus_cap_q12) // total_desired
                if scaled > 0:
                    bonus_aggregate[rkey] = scaled

    bonus_total_q12 = sum(bonus_aggregate.values())
    residual_after_bonus_q12 = decayed_from_active_kings_q12 - bonus_total_q12

    # ---------------- Permissionless Miner Floor Guard (`min_miner_subnet_bps`) ----------------
    unmet_miner_floor_q12 = 0
    if min_miner_q12 > 0 and (king_total_q12 + bonus_total_q12) < min_miner_q12:
        shortfall_q12 = min_miner_q12 - (king_total_q12 + bonus_total_q12)
        payable_indices = [
            idx
            for idx, member in enumerate(payable_members)
            if member is not None
        ]
        if payable_indices:
            # Stage 1: Restore post-bonus decayed headroom on active payable Kings first
            # (preserving `earned + unearned == allocated` on every challenge row).
            stage1_budget = min(shortfall_q12, residual_after_bonus_q12)
            if stage1_budget > 0:
                s1_items = [
                    (
                        idx,
                        challenge_rows[idx]["earned"],
                        challenge_rows[idx]["unearned"],
                    )
                    for idx in payable_indices
                    if challenge_rows[idx]["unearned"] > 0
                ]
                s1_grants = _waterfill_distribute(stage1_budget, s1_items)
                s1_applied = sum(s1_grants.values())
                for idx, add_q12 in s1_grants.items():
                    if add_q12 > 0:
                        challenge_rows[idx]["earned"] += add_q12
                        challenge_rows[idx]["unearned"] -= add_q12
                residual_after_bonus_q12 -= s1_applied
                shortfall_q12 -= s1_applied

            # Stage 2: If un-won/reserved slots exist and payable Kings + Hold Bonus are still
            # below `min_miner_q12`, shift only the remaining shortfall from reserved/empty
            # challenge capacity onto the payable Kings' `allocated` and `earned`.
            if shortfall_q12 > 0:
                empty_indices = [
                    idx
                    for idx in range(len(challenge_rows))
                    if idx not in payable_indices
                    and challenge_rows[idx]["allocated"] > 0
                ]
                empty_capacity = reserved_slots_q12 + sum(
                    challenge_rows[idx]["allocated"] for idx in empty_indices
                )
                stage2_budget = min(shortfall_q12, empty_capacity)
                if stage2_budget > 0:
                    from_reserved = min(stage2_budget, reserved_slots_q12)
                    reserved_slots_q12 -= from_reserved
                    from_empty_rows = stage2_budget - from_reserved
                    if from_empty_rows > 0:
                        ded_items = [
                            (idx, 1, challenge_rows[idx]["allocated"])
                            for idx in empty_indices
                        ]
                        ded_grants = _waterfill_distribute(from_empty_rows, ded_items)
                        for idx, sub_q12 in ded_grants.items():
                            if sub_q12 > 0:
                                challenge_rows[idx]["allocated"] -= sub_q12
                                challenge_rows[idx]["unearned"] -= sub_q12
                        empty_challenge_slots_q12 -= sum(ded_grants.values())
                    s2_items = [
                        (idx, challenge_rows[idx]["earned"], stage2_budget)
                        for idx in payable_indices
                    ]
                    s2_grants = _waterfill_distribute(stage2_budget, s2_items)
                    for idx, add_q12 in s2_grants.items():
                        if add_q12 > 0:
                            challenge_rows[idx]["allocated"] += add_q12
                            challenge_rows[idx]["earned"] += add_q12
                    shortfall_q12 -= sum(s2_grants.values())

                if shortfall_q12 > 0 and etao_loyalty_delta_q12 > 0:
                    from_etao = min(shortfall_q12, etao_loyalty_delta_q12)
                    etao_loyalty_delta_q12 -= from_etao
                    s2b_items = [
                        (idx, challenge_rows[idx]["earned"], from_etao)
                        for idx in payable_indices
                    ]
                    s2b_grants = _waterfill_distribute(from_etao, s2b_items)
                    for idx, add_q12 in s2b_grants.items():
                        if add_q12 > 0:
                            challenge_rows[idx]["allocated"] += add_q12
                            challenge_rows[idx]["earned"] += add_q12
                    shortfall_q12 -= sum(s2b_grants.values())

            # Rebuild `king_aggregate` & `king_total_q12` so `targets["winners"]` matches
            # `sum(row["earned"])` identically (`CONFLICTING_WINNER_AGGREGATION` invariant).
            king_aggregate = {}
            king_total_q12 = 0
            for idx, row in enumerate(challenge_rows):
                e_val = row["earned"]
                if e_val > 0:
                    member = payable_members[idx]
                    assert member is not None
                    if row["holder"] is None:
                        row["holder"] = _holder_dict(member)
                    key = (member.hotkey, member.coldkey, member.registered_at)
                    king_aggregate[key] = king_aggregate.get(key, 0) + e_val
                    king_total_q12 += e_val

        # Stage 3: If zero payable Kings exist anywhere (or integer bounds leave any residual
        # shortfall), withhold `shortfall_q12` from Treasury/Loyalty so it burns on UID 0.
        if shortfall_q12 > 0:
            unmet_miner_floor_q12 = shortfall_q12

    # In v6 (`has_loyalty_rung == False`), empty slots burn to UID 0 and never enter Rung 3.
    # In v7 (`route_empty_slots_to_overflow == True`), reserved Paid-Pilot slots + unopened Challenge slots
    # join post-bonus overflow so they split cleanly across Treasury (up to 50k cap) and Loyalty.
    shared_overflow_q12 = residual_after_bonus_q12
    if waterfall.route_empty_slots_to_overflow:
        shared_overflow_q12 += reserved_slots_q12 + empty_challenge_slots_q12
    if unmet_miner_floor_q12 > 0:
        cut_shared = min(shared_overflow_q12, unmet_miner_floor_q12)
        shared_overflow_q12 -= cut_shared
        rem_unmet = unmet_miner_floor_q12 - cut_shared
        if rem_unmet > 0:
            etao_loyalty_delta_q12 = max(0, etao_loyalty_delta_q12 - rem_unmet)

    # ---------------- Rung 3: Community Treasury Sink(s) ----------------
    treasury_budget_q12 = 0
    if (
        shared_overflow_q12 > 0
        and waterfall.treasury_sinks
        and waterfall.treasury_stake_cap_rao > 0
        and treasury_current_stake_rao is not None
        and 0 <= treasury_current_stake_rao < waterfall.treasury_stake_cap_rao
    ):
        treasury_budget_q12 = (
            shared_overflow_q12 * waterfall.treasury_overflow_bps
        ) // 10_000
        if (
            waterfall.has_loyalty_rung
            and epoch_miner_emission_rao is not None
            and epoch_miner_emission_rao > 0
        ):
            headroom_rao = waterfall.treasury_stake_cap_rao - treasury_current_stake_rao
            headroom_q12 = (headroom_rao * Q12) // epoch_miner_emission_rao
            treasury_budget_q12 = min(treasury_budget_q12, headroom_q12)

    treasury_aggregate = _distribute_sinks(
        treasury_budget_q12,
        waterfall.treasury_sinks,
        registered,
        publisher_hotkey,
        owner_hotkeys,
        absorb_remainder=False,
    )
    treasury_total_q12 = sum(treasury_aggregate.values())

    # ---------------- Rung 4: Holder Loyalty Sink(s) + UID 0 Burn Fallback ----------------
    loyalty_aggregate: dict[tuple[str, str, int], int] = {}
    if waterfall.has_loyalty_rung and waterfall.loyalty_sinks:
        loyalty_budget_q12 = (
            shared_overflow_q12 - treasury_total_q12
        ) + etao_loyalty_delta_q12
        loyalty_aggregate = _distribute_sinks(
            loyalty_budget_q12,
            waterfall.loyalty_sinks,
            registered,
            publisher_hotkey,
            owner_hotkeys,
            absorb_remainder=True,
        )
    loyalty_total_q12 = sum(loyalty_aggregate.values())

    burn_q12 = (
        Q12 - king_total_q12 - bonus_total_q12 - treasury_total_q12 - loyalty_total_q12
    )
    if burn_q12 < 0:
        raise RewardFailure("OVER_ALLOCATED")

    def _fmt(agg: dict[tuple[str, str, int], int]) -> list:
        return [
            [dict(zip(("hotkey", "coldkey", "registered_at"), k)), v]
            for k, v in sorted(agg.items())
        ]

    result = {
        "challenges": challenge_rows,
        "winners": _fmt(king_aggregate),
        "hold_bonus": _fmt(bonus_aggregate),
        "treasury": _fmt(treasury_aggregate),
        "burn": burn_q12,
    }
    if waterfall.has_loyalty_rung:
        result["loyalty"] = _fmt(loyalty_aggregate)
    return result
