"""Testnet winner-decay weights (VALIDATOR-14; OWNER-TESTNET-WEIGHTS-01).

The owner's rule, as pure integer arithmetic in Q12 units of one epoch's
emissions:
- **Shares.** Each of the policy's N Challenges gets `Q12 // N`.
- **The winner.** A Challenge's current winner receives all of its share for
  24 hours from its promotion (finalized-chain time). After that the share is
  halved every 24 hours: 1/2 on the second day, 1/4 on the third, and so on.
- **Clock reset.** Being beaten under the Challenge's own promotion rule
  starts a new winner's 24 hours. Deciding who is eligible, including the
  same-miner factor, is the eligibility layer's job, not this module's.
- **Burn.** Anything not paid in an epoch burns to UID 0: the decayed
  remainder, Challenges with no eligible winner, and integer remainders.
  Nothing carries over.

The policy is a registered, digest-pinned document in `weight_policies/`.
Changing it, N included, is a new version, never a code edit. Testnet only:
the policy names its network and netuid, and nothing here signs, publishes or
settles.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from .core import DAY_MS, Q12, RewardFailure, tick

if TYPE_CHECKING:
    from .waterfall import WaterfallConfig

POLICY_DIR = Path(__file__).resolve().parent / "weight_policies"
POLICY_SCHEMA = "carbon.rewards.testnet-winner-policy.v1"
REGISTRY_SCHEMA = "carbon.rewards.weight-policy-registry.v1"
AUTHORITY = "OWNER-TESTNET-WEIGHTS-01"
#: The owner records that may author a registered policy, per network.
#: OWNER-TESTNET-WEIGHTS-01 covers testnet 567 only. OWNER-WEIGHTS-AUTHORITY-01
#: (no authorization-only weight blocks, testnet or mainnet; its hold lifted
#: by OWNER-WEIGHTS-HOLD-LIFT-01) covers both, so the same rule runs on
#: mainnet. A network outside this table has no policy.
MAINNET_AUTHORITY = "OWNER-WEIGHTS-AUTHORITY-01"
NETWORK_AUTHORITIES = {
    "testnet": frozenset({AUTHORITY, MAINNET_AUTHORITY}),
    "finney": frozenset({MAINNET_AUTHORITY}),
}
TESTNET_NETUID = 567


def network_authorized(network, netuid, authority):
    """Whether `authority` may name `network`/`netuid`: a network in
    `NETWORK_AUTHORITIES`, one of its records, a real netuid, and testnet
    567 only under OWNER-TESTNET-WEIGHTS-01."""
    return (
        type(network) is str
        and network in NETWORK_AUTHORITIES
        and type(authority) is str
        and authority in NETWORK_AUTHORITIES[network]
        and type(netuid) is int
        and 0 < netuid <= 65535
        and (authority != AUTHORITY or netuid == TESTNET_NETUID)
    )


_KEYS = frozenset(
    {
        "schema",
        "version",
        "authority",
        "network",
        "netuid",
        "challenges",
        "decay",
        "self_improvement_factor",
        "burn_uid",
        "cadence_blocks",
        "baselines",
        "membership_note",
    }
)
#: OPTIONAL policy field (owner qualification, invariant 5): the Challenges whose SEALED-exam crowns a non-testnet
#: policy may pay, each bound to the owner's qualification record (sha256 of its decision file) and to the exact
#: evaluation pack digest(s) its crowns must come from. A policy without it pays no sealed crown off testnet.
QUALIFIED_SEALED = "qualified_sealed"
#: OPTIONAL prospective policy block configuring the 4-rung settlement waterfall (`WaterfallConfig`).
#: Omitted on legacy policies (`policy.waterfall is None`), preserving immutable historical digests.
WATERFALL_POLICY_KEY = "waterfall"
_WATERFALL_REQUIRED_KEYS = frozenset(
    {
        "hold_window_epochs",
        "hold_cap_q12",
        "window_bonus_rate_bps",
        "zero_bonus_sold_bps",
        "treasury_stake_cap_rao",
        "treasury_sinks",
        "excluded_coldkeys",
        "enforce_king_u16_floor",
    }
)
_WATERFALL_OPTIONAL_KEYS = frozenset(
    {
        "total_slots",
        "loyalty_sinks",
        "treasury_overflow_bps",
        "route_empty_slots_to_overflow",
        "challenge_pool_etao_anchor_bps",
        "min_miner_subnet_bps",
    }
)
_WATERFALL_LOT_VEST_KEYS = frozenset(
    {
        "hold_mode",
        "free_sell_bps",
        "prove_lock_epochs",
        "drip_epochs",
        "reign_gap_epochs",
        "grandfathered_lots",
    }
)
_GRANDFATHERED_LOT_KEYS = frozenset(
    {"coldkey", "hotkey", "clean_hold_start_epoch", "initial_crown_rao"}
)
_WATERFALL_KEYS = _WATERFALL_REQUIRED_KEYS | _WATERFALL_OPTIONAL_KEYS
_SINK_KEYS = frozenset({"hotkey", "coldkey", "registered_at"})
_DECAY = {"full_ms": DAY_MS, "halving_ms": DAY_MS}
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
#: The closed set of self-improvement factors (OWNER-KING-SELF-IMPROVEMENT-RESET-01). ``None``: a same-miner
#: promotion keeps its old clock. ``FULL_RESET``: a repeat-verified same-miner promotion restarts the clock. No
#: other value, and never a number, is a factor.
FULL_RESET = "full_reset"


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


@dataclass(frozen=True)
class WinnerPolicy:
    version: str
    digest: str
    network: str
    netuid: int
    challenges: tuple
    self_improvement_factor: str | None
    burn_uid: int
    cadence_blocks: int
    #: Each Challenge's registered public baseline (a construction digest), or
    #: None while testnet keeps the validator's first-incumbent rule
    #: (OWNER-TESTNET-WEIGHTS-01 §2b). None does NOT let the first eligible
    #: submission take the crown: the validator's promotion rule still makes
    #: the first crown beat Carbon's baseline floor by the registered margin
    #: (OWNER-FIRST-CROWN-BEATS-BASELINE-01). A policy's "first-incumbent rule"
    #: note means only that no baseline construction digest is pinned here.
    baselines: tuple = ()
    #: The owner record the policy names (`NETWORK_AUTHORITIES`).
    authority: str = AUTHORITY
    #: ``((challenge, record_sha256, (evaluation_pack_digest, ...)), ...)``: the sealed-crown qualifications
    #: (`QUALIFIED_SEALED`); empty for every policy that registers none.
    qualified_sealed: tuple = ()
    #: Prospective 4-rung waterfall configuration (`WATERFALL_POLICY_KEY`), or None when omitted.
    waterfall: WaterfallConfig | None = None

    def qualified_packs(self, challenge):
        """The evaluation pack digests a SEALED crown of ``challenge`` must come from to be payable off testnet, or
        None when the policy does not qualify ``challenge``."""
        for name, _record, packs in self.qualified_sealed:
            if name == challenge:
                return frozenset(packs)
        return None

    def baseline(self, challenge):
        return dict(self.baselines)[challenge]

    @property
    def share(self):
        """One Challenge's share of an epoch, in Q12 units."""
        slots = (
            self.waterfall.total_slots
            if self.waterfall is not None and self.waterfall.total_slots is not None
            else len(self.challenges)
        )
        return Q12 // slots


def load_policy(version=None, directory=None):
    """The registered policy (`version`, or the registry's current one).
    Refused when the registry or document is altered or malformed."""
    directory = POLICY_DIR if directory is None else Path(directory)
    try:
        registry = json.loads((directory / "registry.json").read_text())
        version = registry["current"] if version is None else version
        pinned = registry["versions"][version]
        document = json.loads((directory / f"{version}.json").read_text())
    except (OSError, ValueError, KeyError, TypeError):
        raise RewardFailure("WEIGHT_POLICY_UNREADABLE") from None
    if registry.get("schema") != REGISTRY_SCHEMA:
        raise RewardFailure("WEIGHT_POLICY_REGISTRY_MALFORMED")
    found = "sha256:" + hashlib.sha256(_canonical(document)).hexdigest()
    if found != pinned:
        raise RewardFailure("WEIGHT_POLICY_ALTERED")
    challenges = document.get("challenges") if type(document) is dict else None
    qualified = document.get(QUALIFIED_SEALED) if type(document) is dict else None
    factor = document.get("self_improvement_factor") if challenges else None
    baselines = document.get("baselines") if challenges else None
    allowed_keys = _KEYS | {QUALIFIED_SEALED, WATERFALL_POLICY_KEY}
    if (
        type(document) is not dict
        or not (_KEYS <= set(document) <= allowed_keys)
        or (QUALIFIED_SEALED in document and not _qualified_ok(qualified, challenges))
        or document["schema"] != POLICY_SCHEMA
        or document["version"] != version
        or not network_authorized(
            document["network"], document["netuid"], document["authority"]
        )
        or type(challenges) is not list
        or not challenges
        or len(set(challenges)) != len(challenges)
        or not all(type(c) is str and c for c in challenges)
        or document["decay"] != _DECAY
        or not (factor is None or factor == FULL_RESET)
        or document["burn_uid"] != 0
        or document["cadence_blocks"] != 360
        or type(baselines) is not dict
        or set(baselines) != set(challenges)
        or not all(
            b is None or (type(b) is str and DIGEST.fullmatch(b))
            for b in baselines.values()
        )
    ):
        raise RewardFailure("WEIGHT_POLICY_MALFORMED")
    waterfall = (
        _parse_waterfall(document[WATERFALL_POLICY_KEY], len(challenges))
        if WATERFALL_POLICY_KEY in document
        else None
    )
    return WinnerPolicy(
        version=version,
        digest=pinned,
        network=document["network"],
        netuid=document["netuid"],
        challenges=tuple(challenges),
        self_improvement_factor=factor,
        burn_uid=document["burn_uid"],
        cadence_blocks=document["cadence_blocks"],
        baselines=tuple(sorted(baselines.items())),
        authority=document["authority"],
        qualified_sealed=(
            ()
            if qualified is None
            else tuple(
                (c, q["record_sha256"], tuple(q["evaluation_pack_digests"]))
                for c, q in sorted(qualified.items())
            )
        ),
        waterfall=waterfall,
    )


def _parse_sinks_list(sinks_raw):
    from .waterfall import PinnedTreasurySink

    if type(sinks_raw) is not list:
        raise RewardFailure("WEIGHT_POLICY_MALFORMED")
    out = []
    for entry in sinks_raw:
        if (
            type(entry) is not dict
            or set(entry) != _SINK_KEYS
            or type(entry["hotkey"]) is not str
            or type(entry["coldkey"]) is not str
            or type(entry["registered_at"]) is not int
        ):
            raise RewardFailure("WEIGHT_POLICY_MALFORMED")
        out.append(
            PinnedTreasurySink(
                hotkey=entry["hotkey"],
                coldkey=entry["coldkey"],
                registered_at=entry["registered_at"],
            )
        )
    return tuple(out)


def _parse_grandfathered_lots(raw_lots):
    from .waterfall import GrandfatheredCrownLot

    if type(raw_lots) is not list:
        raise RewardFailure("WEIGHT_POLICY_MALFORMED")
    out = []
    for entry in raw_lots:
        if (
            type(entry) is not dict
            or set(entry) != _GRANDFATHERED_LOT_KEYS
            or type(entry["coldkey"]) is not str
            or type(entry["hotkey"]) is not str
            or type(entry["clean_hold_start_epoch"]) is not int
            or type(entry["initial_crown_rao"]) is not int
        ):
            raise RewardFailure("WEIGHT_POLICY_MALFORMED")
        out.append(
            GrandfatheredCrownLot(
                coldkey=entry["coldkey"],
                hotkey=entry["hotkey"],
                clean_hold_start_epoch=entry["clean_hold_start_epoch"],
                initial_crown_rao=entry["initial_crown_rao"],
            )
        )
    return tuple(out)


def _parse_waterfall(raw, challenge_count=1):
    """Validate a policy's `"waterfall"` object strictly and return a frozen `WaterfallConfig`."""
    from .waterfall import HOLD_MODE_LOT_VEST_V1, HOLD_MODE_WINDOW_V1, WaterfallConfig

    if type(raw) is not dict:
        raise RewardFailure("WEIGHT_POLICY_MALFORMED")
    raw_keys = set(raw)
    hold_mode = raw.get("hold_mode", HOLD_MODE_WINDOW_V1)
    if hold_mode == HOLD_MODE_WINDOW_V1:
        allowed_keys = _WATERFALL_KEYS | {"hold_mode"}
        if not (_WATERFALL_REQUIRED_KEYS <= raw_keys <= allowed_keys):
            raise RewardFailure("WEIGHT_POLICY_MALFORMED")
    elif hold_mode == HOLD_MODE_LOT_VEST_V1:
        req_keys = _WATERFALL_REQUIRED_KEYS | _WATERFALL_LOT_VEST_KEYS
        if not (req_keys <= raw_keys <= (req_keys | _WATERFALL_OPTIONAL_KEYS)):
            raise RewardFailure("WEIGHT_POLICY_MALFORMED")
    else:
        raise RewardFailure("WEIGHT_POLICY_MALFORMED")
    excluded_raw = raw["excluded_coldkeys"]
    if (
        type(excluded_raw) is not list
        or not all(type(ck) is str for ck in excluded_raw)
        or len(set(excluded_raw)) != len(excluded_raw)
    ):
        raise RewardFailure("WEIGHT_POLICY_MALFORMED")
    try:
        treasury_sinks = _parse_sinks_list(raw["treasury_sinks"])
        loyalty_sinks = (
            _parse_sinks_list(raw["loyalty_sinks"]) if "loyalty_sinks" in raw else ()
        )
        total_slots = raw.get("total_slots")
        if total_slots is not None and (
            type(total_slots) is not int or total_slots < challenge_count
        ):
            raise RewardFailure("WEIGHT_POLICY_MALFORMED")
        if hold_mode == HOLD_MODE_LOT_VEST_V1:
            gf_lots = _parse_grandfathered_lots(raw["grandfathered_lots"])
            return WaterfallConfig(
                hold_window_epochs=raw["hold_window_epochs"],
                hold_cap_q12=raw["hold_cap_q12"],
                window_bonus_rate_bps=raw["window_bonus_rate_bps"],
                zero_bonus_sold_bps=raw["zero_bonus_sold_bps"],
                treasury_sinks=treasury_sinks,
                treasury_stake_cap_rao=raw["treasury_stake_cap_rao"],
                excluded_coldkeys=frozenset(excluded_raw),
                enforce_king_u16_floor=raw["enforce_king_u16_floor"],
                total_slots=total_slots,
                loyalty_sinks=loyalty_sinks,
                treasury_overflow_bps=raw.get("treasury_overflow_bps", 10_000),
                route_empty_slots_to_overflow=raw.get(
                    "route_empty_slots_to_overflow", False
                ),
                challenge_pool_etao_anchor_bps=raw.get(
                    "challenge_pool_etao_anchor_bps"
                ),
                min_miner_subnet_bps=raw.get("min_miner_subnet_bps"),
                hold_mode=HOLD_MODE_LOT_VEST_V1,
                free_sell_bps=raw["free_sell_bps"],
                prove_lock_epochs=raw["prove_lock_epochs"],
                drip_epochs=raw["drip_epochs"],
                reign_gap_epochs=raw["reign_gap_epochs"],
                grandfathered_lots=gf_lots,
            )
        return WaterfallConfig(
            hold_window_epochs=raw["hold_window_epochs"],
            hold_cap_q12=raw["hold_cap_q12"],
            window_bonus_rate_bps=raw["window_bonus_rate_bps"],
            zero_bonus_sold_bps=raw["zero_bonus_sold_bps"],
            treasury_sinks=treasury_sinks,
            treasury_stake_cap_rao=raw["treasury_stake_cap_rao"],
            excluded_coldkeys=frozenset(excluded_raw),
            enforce_king_u16_floor=raw["enforce_king_u16_floor"],
            total_slots=total_slots,
            loyalty_sinks=loyalty_sinks,
            treasury_overflow_bps=raw.get("treasury_overflow_bps", 10_000),
            route_empty_slots_to_overflow=raw.get(
                "route_empty_slots_to_overflow", False
            ),
            challenge_pool_etao_anchor_bps=raw.get("challenge_pool_etao_anchor_bps"),
            min_miner_subnet_bps=raw.get("min_miner_subnet_bps"),
        )
    except Exception:  # noqa: BLE001 - closed policy validation error
        raise RewardFailure("WEIGHT_POLICY_MALFORMED") from None


def _qualified_ok(qualified, challenges):
    """A well-formed `QUALIFIED_SEALED` value: a non-empty map from the policy's own Challenges to exactly
    ``{"record_sha256": digest, "evaluation_pack_digests": [distinct digests, at least one]}``.
    """
    if type(qualified) is not dict or not qualified or type(challenges) is not list:
        return False
    for challenge, entry in qualified.items():
        packs = entry.get("evaluation_pack_digests") if type(entry) is dict else None
        if (
            challenge not in challenges
            or type(entry) is not dict
            or set(entry) != {"record_sha256", "evaluation_pack_digests"}
            or type(entry["record_sha256"]) is not str
            or not DIGEST.fullmatch(entry["record_sha256"])
            or type(packs) is not list
            or not packs
            or len(set(packs)) != len(packs)
            or not all(type(d) is str and DIGEST.fullmatch(d) for d in packs)
        ):
            return False
    return True


def winner_fraction(clock_ms, now_ms):
    """The winner's fraction of its Challenge's share, in Q12 units: all of it
    for the first 24 hours from `clock_ms` (its promotion), then halved at
    each further 24 hours."""
    tick(clock_ms)
    tick(now_ms)
    if now_ms < clock_ms:
        raise RewardFailure("CLOCK_BEFORE_PROMOTION")
    days = (now_ms - clock_ms) // DAY_MS
    return Q12 >> days if days < 64 else 0


@dataclass(frozen=True)
class Winner:
    """A Challenge's weight-eligible winner: its hotkey and the finalized-chain
    time its 24 hours started (the last eligible promotion)."""

    hotkey: str
    clock_ms: int

    def __post_init__(self):
        if type(self.hotkey) is not str or not 1 <= len(self.hotkey) <= 128:
            raise RewardFailure("INVALID_HOLDER")
        tick(self.clock_ms)


def epoch_targets(policy, winners, now_ms):
    """One epoch's targets, `{"winners": {hotkey: q12}, "burn": q12}`, summing
    exactly to Q12. `winners` maps a Challenge id to its `Winner`, or omits
    it when the Challenge has none. A Challenge outside the policy is
    refused."""
    if type(policy) is not WinnerPolicy:
        raise TypeError("a WinnerPolicy is required")
    unknown = set(winners) - set(policy.challenges)
    if unknown:
        raise RewardFailure("CHALLENGE_NOT_IN_POLICY")
    paid = {}
    for challenge in policy.challenges:
        winner = winners.get(challenge)
        if winner is None:
            continue
        if type(winner) is not Winner:
            raise TypeError("a Winner is required")
        amount = policy.share * winner_fraction(winner.clock_ms, now_ms) // Q12
        if amount:
            paid[winner.hotkey] = paid.get(winner.hotkey, 0) + amount
    burn = Q12 - sum(paid.values())
    if burn < 0:
        raise RewardFailure("OVER_ALLOCATED")
    return {"winners": dict(sorted(paid.items())), "burn": burn}
