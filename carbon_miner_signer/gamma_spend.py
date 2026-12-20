"""The signer's standalone hotkey-signed Gamma spend extrinsic (`gamma_spend`).

Reconstructs and checks the one top-level call ``SubtensorModule.spend_gamma(
service, netuid, amount)`` from structured fields offline, without importing
``carbon``, opening a network connection, or requiring package-data files
(`B1`: `DEFAULT_RECORD` is embedded in-module so `pyproject.toml` and worker
`build_inputs.txt` hashes never move). It is the Gamma twin of ``fee_burn``;
``fee_burn`` itself is not touched.

Pinned from a live Finney metadata read (spec 600, transaction_version 3;
door-code, 2026-12-20), never from the owner spec's numbers:

- ``spend_gamma`` is pallet 7, call 168 (``0x07a8``); params, in order:
  ``service`` (AccountId32), ``netuid`` (u16 LE), ``amount`` (u64 LE).
- The call is signed by the hotkey that holds the Gamma deposit, and pays no
  fee (``payment_queryInfo`` partialFee 0), so the pinned fee ceiling is 0.
- The service is the SN116 owner hotkey ``5DDLUnX2...`` and nothing else; the
  amount is exactly 2.25 gamma (2_250_000_000 units, 1 gamma = 10^9 units).
  There is no headroom: a fee change is an owner decision and ships with a new
  signer record (fails closed on every older signer).

The signer refuses unless ``unsigned.call_data``, the pinned transaction
version, spec version floor and the signed extension bytes match byte for
byte, the era is mortal and at most 128 blocks, the tip is 0 and the fee is 0.
It also keeps its own discipline (not a chain rule): one spend in flight at a
time, and never two spends prepared in the same block.

This module imports nothing from ``carbon``.
"""

from __future__ import annotations

import copy
import datetime
import json
import os
from dataclasses import dataclass
from enum import Enum
from hashlib import blake2b
from pathlib import Path

from .commitment import (
    FEE_FIELDS,
    STANDARD_EXTENSIONS,
    UNSIGNED_FIELDS,
    _extension_parts,
    _int,
)
from .fee_burn import _HASH, _HEX, decode_ss58_account_id

OP = "gamma_spend"
RECORD_SCHEMA = "carbon.miner-signer.gamma-spend-record.v1"
LEDGER_SCHEMA = "carbon.miner-signer.gamma-spend-ledger.v1"
AUTO_BUDGET_MARK = "DAILY_GAMMA_BUDGET_AUTO_CONFIRMED"
#: 1 gamma = 10^9 base units ($1.00 USD).
UNITS_PER_GAMMA = 10**9
#: The Dual-Rail fee, 2.25 gamma. The signer signs exactly this and nothing else.
FEE_GAMMA_UNITS = 2_250_000_000
#: The SN116 owner hotkey that receives every spend (``SubnetOwnerHotkey(116)``).
SERVICE_HOTKEY = "5DDLUnX2yicKLC1T5PN7bkwgU51buJt93XQFV1giqhDsGUTk"

#: Embedded runtime-600 pinned record (door-code's live Finney metadata read).
DEFAULT_RECORD: dict[str, object] = {
    "schema": RECORD_SCHEMA,
    "authority": (
        "Pinned standalone spend_gamma record (OWNER DUAL-RAIL-GAMMA-FEES-12-DOORS-SIGNER). "
        "Call index, parameter order, signed extensions and the zero fee were read by "
        "door-code from live Finney metadata V14 and payment_queryInfo at ~block 9761534: "
        "spec_version 600, transaction_version 3, SubtensorModule.spend_gamma = pallet 7 "
        "call 168 (service AccountId32, netuid u16, amount u64), partialFee 0 (Pays::No)."
    ),
    "runtime": {"min_spec_version": 600, "transaction_version": 3},
    "calls": {
        "spend_gamma": {
            "pallet": "SubtensorModule",
            "function": "spend_gamma",
            "pallet_index": 7,
            "call_index": 168,
        }
    },
    "extensions": [
        "CheckNonZeroSender",
        "CheckSpecVersion",
        "CheckTxVersion",
        "CheckGenesis",
        "CheckMortality",
        "CheckNonce",
        "CheckWeight",
        "ChargeTransactionPayment",
        "SudoTransactionExtension",
        "CheckShieldedTxValidity",
        "SubtensorTransactionExtension",
        "DrandPriority",
        "CheckPqBinding",
        "CheckMetadataHash",
    ],
    "zero_sized_extensions": [
        "SudoTransactionExtension",
        "CheckShieldedTxValidity",
        "SubtensorTransactionExtension",
        "DrandPriority",
        "CheckPqBinding",
    ],
    # Finney only: testnet 567 has Gamma off and no service (read 2026-12-20).
    "networks": {
        "finney": {
            "name": "finney",
            "genesis_hash": "0x2f0555cc76fc2840a25a6ea3b9637146806f1f44b090c175ffde2a7e5ab36c03",
            "netuid": 116,
            "service": SERVICE_HOTKEY,
        }
    },
    "era": {"max_period": 128},
    "bounds": {
        "amount_units": FEE_GAMMA_UNITS,
        "tx_fee_ceiling_rao": 0,
    },
}

REQUEST_FIELDS = frozenset(
    {"protocol", "op", "netuid", "service", "amount_units", "unsigned", "fee"}
)


class GammaSpendRefusal(str, Enum):
    """Closed refusal vocabulary for ``op == 'gamma_spend'``."""

    MALFORMED_REQUEST = "MALFORMED_REQUEST"
    GAMMA_SPEND_DISABLED = "GAMMA_SPEND_DISABLED"
    NOT_A_GAMMA_SPEND = "NOT_A_GAMMA_SPEND"
    BAD_SERVICE = "BAD_SERVICE"
    BAD_AMOUNT = "BAD_AMOUNT"
    WRONG_NETUID = "WRONG_NETUID"
    WRONG_NETWORK = "WRONG_NETWORK"
    NONZERO_TIP = "NONZERO_TIP"
    IMMORTAL_ERA = "IMMORTAL_ERA"
    ERA_TOO_LONG = "ERA_TOO_LONG"
    PAYLOAD_MISMATCH = "PAYLOAD_MISMATCH"
    FEE_UNKNOWN = "FEE_UNKNOWN"
    FEE_OVER_CEILING = "FEE_OVER_CEILING"
    DAILY_BUDGET_EXCEEDED = "DAILY_BUDGET_EXCEEDED"
    STALE_CHAIN_CONTEXT = "STALE_CHAIN_CONTEXT"
    GAMMA_SPEND_IN_FLIGHT = "GAMMA_SPEND_IN_FLIGHT"
    GAMMA_SPEND_SAME_BLOCK = "GAMMA_SPEND_SAME_BLOCK"
    NOT_CONFIRMED = "NOT_CONFIRMED"
    LEDGER_UNAVAILABLE = "LEDGER_UNAVAILABLE"


class GammaSpendRefused(Exception):
    def __init__(self, refusal: GammaSpendRefusal):
        self.refusal = refusal
        super().__init__(refusal.value)


@dataclass(frozen=True)
class GammaSpendPolicy:
    """Immutable startup configuration for ``gamma_spend`` signing."""

    network: str
    genesis_hash: str
    netuid: int
    service: str
    service_pubkey: bytes
    max_era_period: int
    min_spec_version: int
    transaction_version: int
    spend_pallet_index: int
    spend_call_index: int
    extensions: tuple[str, ...]
    zero_sized_extensions: frozenset[str]
    amount_units: int
    tx_fee_ceiling_rao: int
    daily_budget_units: int | None = None


def load_gamma_spend_policy(
    network_name: str,
    *,
    record: dict | None = None,
    daily_budget_units: int | None = None,
) -> GammaSpendPolicy:
    """Load the pinned ``GammaSpendPolicy`` for ``network_name`` ('finney' only)."""
    if record is None:
        record = copy.deepcopy(DEFAULT_RECORD)
    if type(record) is not dict or record.get("schema") != RECORD_SCHEMA:
        raise ValueError("unknown gamma spend record schema")
    networks = record.get("networks") or {}
    if network_name not in networks:
        raise ValueError(f"gamma spends are not pinned for network {network_name!r}")
    net = networks[network_name]
    runtime = record.get("runtime") or {}
    min_spec = runtime.get("min_spec_version")
    tx_ver = runtime.get("transaction_version")
    if not _int(min_spec, 1, 2**32 - 1) or not _int(tx_ver, 1, 2**32 - 1):
        raise ValueError("invalid runtime version pins")
    call = record["calls"]["spend_gamma"]
    era = record["era"]
    bounds = record["bounds"]
    extensions = tuple(record["extensions"])
    zero = frozenset(record["zero_sized_extensions"])
    unknown = [
        name
        for name in extensions
        if name not in STANDARD_EXTENSIONS and name not in zero
    ]
    if unknown:
        raise ValueError("unrecorded signed extensions: " + ", ".join(unknown))
    if not _HASH.fullmatch(net["genesis_hash"]):
        raise ValueError("pinned genesis hash is malformed")
    try:
        service_pubkey = decode_ss58_account_id(net["service"])
    except ValueError:
        raise ValueError("pinned service hotkey is malformed") from None
    if not _int(net["netuid"], 1, 2**16 - 1):
        raise ValueError("pinned netuid is malformed")
    period = era["max_period"]
    if not _int(period, 4, 65536) or period & (period - 1):
        raise ValueError("max_period must be a power of two")
    amount = bounds["amount_units"]
    if not _int(amount, 1, 2**64 - 1):
        raise ValueError("invalid pinned amount")
    if not _int(bounds["tx_fee_ceiling_rao"], 0, 2**64 - 1):
        raise ValueError("invalid fee ceiling")
    if daily_budget_units is not None and not _int(
        daily_budget_units, amount, 10_000 * UNITS_PER_GAMMA
    ):
        raise ValueError("daily_budget_units out of range")
    return GammaSpendPolicy(
        network=net["name"],
        genesis_hash=net["genesis_hash"],
        netuid=net["netuid"],
        service=net["service"],
        service_pubkey=service_pubkey,
        max_era_period=period,
        min_spec_version=min_spec,
        transaction_version=tx_ver,
        spend_pallet_index=call["pallet_index"],
        spend_call_index=call["call_index"],
        extensions=extensions,
        zero_sized_extensions=zero,
        amount_units=amount,
        tx_fee_ceiling_rao=bounds["tx_fee_ceiling_rao"],
        daily_budget_units=daily_budget_units,
    )


def gamma_spend_call(
    policy: GammaSpendPolicy, *, service: str, amount_units: int
) -> bytes:
    """Reconstruct ``SubtensorModule.spend_gamma`` bytes: ``07 a8 | service | netuid | amount``."""
    if service != policy.service:
        raise GammaSpendRefused(GammaSpendRefusal.BAD_SERVICE)
    if type(amount_units) is not int or amount_units != policy.amount_units:
        raise GammaSpendRefused(GammaSpendRefusal.BAD_AMOUNT)
    return (
        bytes([policy.spend_pallet_index, policy.spend_call_index])
        + policy.service_pubkey
        + policy.netuid.to_bytes(2, "little")
        + amount_units.to_bytes(8, "little")
    )


def _hex(
    value: object, refusal: GammaSpendRefusal = GammaSpendRefusal.MALFORMED_REQUEST
) -> bytes:
    if type(value) is not str or _HEX.fullmatch(value) is None:
        raise GammaSpendRefused(refusal)
    return bytes.fromhex(value[2:])


def check_request(
    policy: GammaSpendPolicy | None, hotkey: str, request: object
) -> dict[str, object]:
    """Pure validation & SCALE reconstruction of a ``gamma_spend`` request."""
    if type(request) is not dict or set(request) != REQUEST_FIELDS:
        raise GammaSpendRefused(GammaSpendRefusal.MALFORMED_REQUEST)
    unsigned, fee = request["unsigned"], request["fee"]
    if type(unsigned) is not dict or set(unsigned) != UNSIGNED_FIELDS:
        raise GammaSpendRefused(GammaSpendRefusal.MALFORMED_REQUEST)
    if type(fee) is not dict or set(fee) != FEE_FIELDS:
        raise GammaSpendRefused(GammaSpendRefusal.MALFORMED_REQUEST)
    if policy is None:
        raise GammaSpendRefused(GammaSpendRefusal.GAMMA_SPEND_DISABLED)
    if type(request["netuid"]) is not int or request["netuid"] != policy.netuid:
        raise GammaSpendRefused(GammaSpendRefusal.WRONG_NETUID)
    if unsigned["genesis_hash"] != policy.genesis_hash:
        raise GammaSpendRefused(GammaSpendRefusal.WRONG_NETWORK)
    if type(unsigned["tip"]) is not int or unsigned["tip"] != 0:
        raise GammaSpendRefused(GammaSpendRefusal.NONZERO_TIP)

    era = unsigned["era"]
    if type(era) is not dict:
        raise GammaSpendRefused(GammaSpendRefusal.IMMORTAL_ERA)
    if set(era) != {"period", "current"}:
        raise GammaSpendRefused(GammaSpendRefusal.MALFORMED_REQUEST)
    period = era["period"]
    if not _int(period, 4, 65536) or period & (period - 1):
        raise GammaSpendRefused(GammaSpendRefusal.MALFORMED_REQUEST)
    if period > policy.max_era_period:
        raise GammaSpendRefused(GammaSpendRefusal.ERA_TOO_LONG)
    if (
        not _int(era["current"], 0, 2**32 - 1)
        or not _int(unsigned["nonce"], 0, 2**32 - 1)
        or not _int(unsigned["spec_version"], 0, 2**32 - 1)
        or not _int(unsigned["transaction_version"], 0, 2**32 - 1)
        or type(unsigned["era_block_hash"]) is not str
        or _HASH.fullmatch(unsigned["era_block_hash"]) is None
        or unsigned["metadata_hash"] is not None
    ):
        raise GammaSpendRefused(GammaSpendRefusal.MALFORMED_REQUEST)
    if (
        unsigned["transaction_version"] != policy.transaction_version
        or unsigned["spec_version"] < policy.min_spec_version
    ):
        raise GammaSpendRefused(GammaSpendRefusal.PAYLOAD_MISMATCH)

    call = gamma_spend_call(
        policy, service=request["service"], amount_units=request["amount_units"]
    )
    if _hex(unsigned["call_data"], GammaSpendRefusal.NOT_A_GAMMA_SPEND) != call:
        raise GammaSpendRefused(GammaSpendRefusal.NOT_A_GAMMA_SPEND)

    extra, additional = _extension_parts(policy, unsigned)
    if (
        _hex(unsigned["included_in_extrinsic"]) != extra
        or _hex(unsigned["included_in_signed_data"]) != additional
    ):
        raise GammaSpendRefused(GammaSpendRefusal.PAYLOAD_MISMATCH)

    partial, deposit = fee["partial_fee_rao"], fee["deposit_rao"]
    if not _int(partial, 0, 2**128 - 1) or not _int(deposit, 0, 2**128 - 1):
        raise GammaSpendRefused(GammaSpendRefusal.FEE_UNKNOWN)
    if partial + deposit > policy.tx_fee_ceiling_rao:
        raise GammaSpendRefused(GammaSpendRefusal.FEE_OVER_CEILING)

    preimage = call + extra + additional
    confirm_code = blake2b(preimage, digest_size=32).hexdigest()[-8:]
    payload = (
        blake2b(preimage, digest_size=32).digest() if len(preimage) > 256 else preimage
    )
    return {
        "service": request["service"],
        "amount_units": request["amount_units"],
        "confirm_code": confirm_code,
        "call": call,
        "payload": payload,
        "era_period": period,
        "era_current": era["current"],
        "nonce": unsigned["nonce"],
        "tx_fee_rao": partial + deposit,
    }


class GammaSpendLedger:
    """Append-only local record of signed ``gamma_spend`` extrinsics (`0600`)."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def entries(self) -> list[dict]:
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return []
        except OSError:
            raise GammaSpendRefused(GammaSpendRefusal.LEDGER_UNAVAILABLE) from None
        try:
            rows = [json.loads(line) for line in text.splitlines() if line.strip()]
        except ValueError:
            raise GammaSpendRefused(GammaSpendRefusal.LEDGER_UNAVAILABLE) from None
        if any(
            type(row) is not dict or row.get("schema") != LEDGER_SCHEMA for row in rows
        ):
            raise GammaSpendRefused(GammaSpendRefusal.LEDGER_UNAVAILABLE)
        return rows

    def check_context_and_budget(
        self,
        policy: GammaSpendPolicy,
        *,
        era_current: int,
        amount_units: int,
        now: datetime.datetime,
    ) -> tuple[int, int]:
        """Monotonic block context, one spend per block, and the rolling 24h budget."""
        cutoff = now.astimezone(datetime.UTC) - datetime.timedelta(hours=24)
        spent_24h = 0
        count_24h = 0
        for row in self.entries():
            if row.get("genesis_hash") != policy.genesis_hash:
                continue
            if row.get("netuid") != policy.netuid:
                continue
            row_era = row.get("era_current")
            if type(row_era) is int:
                if row_era > era_current:
                    raise GammaSpendRefused(GammaSpendRefusal.STALE_CHAIN_CONTEXT)
                if row_era == era_current:
                    raise GammaSpendRefused(GammaSpendRefusal.GAMMA_SPEND_SAME_BLOCK)
            signed_at_s = row.get("signed_at")
            if type(signed_at_s) is str:
                try:
                    ts = datetime.datetime.fromisoformat(signed_at_s)
                    if ts.astimezone(datetime.UTC) >= cutoff:
                        count_24h += 1
                        spent_24h += int(row.get("amount_units", 0))
                except ValueError:
                    raise GammaSpendRefused(
                        GammaSpendRefusal.LEDGER_UNAVAILABLE
                    ) from None
        if (
            policy.daily_budget_units is not None
            and spent_24h + amount_units > policy.daily_budget_units
        ):
            raise GammaSpendRefused(GammaSpendRefusal.DAILY_BUDGET_EXCEEDED)
        return count_24h, spent_24h

    def append(self, row: dict) -> None:
        line = json.dumps({"schema": LEDGER_SCHEMA, **row}, sort_keys=True) + "\n"
        try:
            descriptor = os.open(
                self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600
            )
            try:
                os.write(descriptor, line.encode("utf-8"))
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        except OSError:
            raise GammaSpendRefused(GammaSpendRefusal.LEDGER_UNAVAILABLE) from None


def prompt_lines(
    policy: GammaSpendPolicy,
    hotkey: str,
    checked: dict[str, object],
    count_24h: int,
    spent_24h_units: int,
) -> str:
    genesis = policy.genesis_hash
    return (
        f"  network    {policy.network} (genesis {genesis[:6]}...{genesis[-4:]})\n"
        f"  netuid     {policy.netuid}\n"
        f"  service    {checked['service']}\n"
        f"  spend      {int(checked['amount_units']) / UNITS_PER_GAMMA:.9f} gamma (burned; no TAO, no gas)\n"
        f"  last 24h   {count_24h} signed ({spent_24h_units / UNITS_PER_GAMMA:.9f} gamma)\n"
        f"  hotkey     {hotkey}\n"
    )


def prompt_text(
    policy: GammaSpendPolicy,
    hotkey: str,
    checked: dict[str, object],
    count_24h: int,
    spent_24h_units: int,
) -> str:
    code8 = str(checked["confirm_code"])
    return (
        f"\nCarbon asks to sign a Gamma spend with hotkey {hotkey}\n"
        + prompt_lines(policy, hotkey, checked, count_24h, spent_24h_units)
        + f"Type {code8} (payload confirmation code) to spend, anything else to refuse: "
    )


__all__ = [
    "AUTO_BUDGET_MARK",
    "DEFAULT_RECORD",
    "FEE_GAMMA_UNITS",
    "LEDGER_SCHEMA",
    "OP",
    "RECORD_SCHEMA",
    "SERVICE_HOTKEY",
    "UNITS_PER_GAMMA",
    "GammaSpendLedger",
    "GammaSpendPolicy",
    "GammaSpendRefusal",
    "GammaSpendRefused",
    "check_request",
    "gamma_spend_call",
    "load_gamma_spend_policy",
    "prompt_lines",
    "prompt_text",
]
