"""Miner-side standalone Gamma spend poster (`GammaPoster`): never spends twice.

The Gamma twin of ``carbon.chain.fee_poster.FeePoster`` for the Dual-Rail fee
(owner line DUAL-RAIL-GAMMA-FEES-12-DOORS-SIGNER). The differences are the point:

- **Keyed per (netuid, service, hotkey), not per Challenge.** A ``GammaSpent`` event
  carries no remark and no Challenge: the spend is fungible across the doors that
  share the service hotkey, so one pending or unspent spend is one fact for the
  whole hotkey (state dir ``~/.carbon/gamma-spends``).
- **Reconciled by extrinsic identity.** ``(hotkey, service, amount)`` is not unique
  (the miner may spend through another tool), so the poster computes the blake2_256
  of the exact signed extrinsic bytes before it broadcasts, keeps it in its record,
  and accepts a finalized ``GammaSpent`` only when the finalized extrinsic's own hash
  equals it (``ObservedGammaSpend.extrinsic_hash``).
- **A spend that was or may have been sent is sticky.** ``BROADCAST``, ``AMBIGUOUS`` and
  ``FINALIZED_UNVERIFIED`` never turn into a new spend (nor a TAO burn on any door) by
  themselves; only the miner clears them (``clear --force``). Codes in ``NOTHING_SENT``
  are certain: a fallback to the TAO rail is then safe.
- **The offline bytes are compared with live metadata** before anything is signed
  (``METADATA_MISMATCH``): a later runtime that renumbers the call refuses Gamma with
  nothing sent.
- **The spend is hotkey-signed and pays no fee** (measured partialFee 0): the signer
  checks a fee ceiling of 0.

Never imports ``carbon_miner_signer`` (the product process holds no key).
"""

from __future__ import annotations

import argparse
import asyncio
import concurrent.futures
import contextlib
import datetime
import json
import os
import re
import sys
import threading
from dataclasses import dataclass
from enum import Enum
from hashlib import blake2b
from importlib.metadata import version
from pathlib import Path

from .external_signer import SignerFailure
from .fee_burns import (
    DEFAULT_MAX_LOOKBACK_BLOCKS,
    EXTRINSIC_ID,
    ChainFeeBurnReader,
    _decode_ss58_42,
    exclusive_file_lock,
)
from .models import ChainContext, ChainFailure, FailureCode, hash256, uint
from .sdk import SDK_VERSION

SCHEMA = "carbon.miner.gamma-spend-post.v1"
ERA_PERIOD = 128
PENDING = frozenset({"BROADCAST", "AMBIGUOUS", "FINALIZED_UNVERIFIED"})
DEFAULT_POSTER_DIR_ENV = "CARBON_GAMMA_POSTER_DIR"
FINALITY_SECONDS = 240
PREPARE_TIMEOUT_S = 25.0

#: The door's rail identifier in its fee facts (door-code's wire, `fee.gamma_rail`).
GAMMA_RAIL = "carbon.fee.gamma.v1"
#: Pinned from door-code's live Finney read (spec 600): SubtensorModule = 7, spend_gamma = 168.
SPEND_PALLET_INDEX = 7
SPEND_CALL_INDEX = 168
#: The Dual-Rail fee and the service that receives it (same pins as the signer's record).
FEE_GAMMA_UNITS = 2_250_000_000
SERVICE_HOTKEY = "5DDLUnX2yicKLC1T5PN7bkwgU51buJt93XQFV1giqhDsGUTk"
GAMMA_NETUID = 116


class GammaPostCode(str, Enum):
    SPENT = "gamma_spend_finalized"
    REUSED_UNSPENT = "gamma_spend_reused_unspent"
    # Certain: nothing was sent (a TAO fallback is safe).
    BAD_REQUEST = "gamma_spend_bad_request"
    CHAIN_UNAVAILABLE = "gamma_spend_chain_unavailable"
    METADATA_MISMATCH = "gamma_spend_metadata_mismatch"
    FEE_UNKNOWN = "gamma_spend_tx_fee_unknown"
    FEE_OVER_CEILING = "gamma_spend_tx_fee_over_ceiling"
    CALL_MISMATCH = "gamma_spend_call_mismatch"
    SIGNATURE_INVALID = "gamma_spend_signature_invalid"
    REJECTED = "gamma_spend_rejected"
    FAILED = "gamma_spend_failed"
    NOT_AVAILABLE = "gamma_spend_not_available"
    # A spend is or may be on its way: never fall back to TAO, never sign again.
    IN_FLIGHT = "gamma_spend_in_flight"
    AMBIGUOUS = "gamma_spend_ambiguous"
    NOT_OBSERVED = "gamma_spend_not_observed"
    PENDING = "gamma_spend_pending"


DONE = frozenset({GammaPostCode.SPENT.value, GammaPostCode.REUSED_UNSPENT.value})
#: Closed codes after which no spend can have been sent, so the TAO rail may be used.
NOTHING_SENT = frozenset(
    {
        GammaPostCode.BAD_REQUEST.value,
        GammaPostCode.CHAIN_UNAVAILABLE.value,
        GammaPostCode.METADATA_MISMATCH.value,
        GammaPostCode.FEE_UNKNOWN.value,
        GammaPostCode.FEE_OVER_CEILING.value,
        GammaPostCode.CALL_MISMATCH.value,
        GammaPostCode.SIGNATURE_INVALID.value,
        GammaPostCode.REJECTED.value,
        GammaPostCode.FAILED.value,
        GammaPostCode.NOT_AVAILABLE.value,
    }
)


def default_gamma_poster_dir() -> Path:
    env = os.environ.get(DEFAULT_POSTER_DIR_ENV)
    if env:
        return Path(env).expanduser()
    return Path.home() / ".carbon" / "gamma-spends"


def _verify(payload: bytes, signature: bytes, hotkey: str) -> bool:
    from bittensor.sp_core import verify

    return bool(verify(payload, signature, hotkey, 1))


def _compact(value: int) -> bytes:
    if value < 1 << 6:
        return bytes([value << 2])
    if value < 1 << 14:
        return ((value << 2) | 1).to_bytes(2, "little")
    if value < 1 << 30:
        return ((value << 2) | 2).to_bytes(4, "little")
    raise ValueError("extrinsic too long")


def spend_call_bytes(*, service: str, netuid: int, amount_units: int) -> bytes:
    """``07 a8 | service(32) | netuid u16 LE | amount u64 LE``: what the signer must also rebuild."""
    pubkey = _decode_ss58_42(service)
    if pubkey is None or type(netuid) is not int or type(amount_units) is not int:
        raise ValueError("bad spend_gamma parameters")
    return (
        bytes([SPEND_PALLET_INDEX, SPEND_CALL_INDEX])
        + pubkey
        + netuid.to_bytes(2, "little")
        + amount_units.to_bytes(8, "little")
    )


def signed_extrinsic_hash(unsigned: dict, signature: bytes, public_key: bytes) -> str:
    """blake2_256 of the exact signed extrinsic bytes: ``compact(len) | 0x84 | Id(pubkey) | sr25519 sig | extra | call``.

    The SDK's own assembly is compared with this in the tests, so a runtime that changes the
    extrinsic format is caught rather than trusted.
    """
    if len(public_key) != 32 or len(signature) != 64:
        raise ValueError("an sr25519 signature is 64 bytes and a public key 32")
    extra = bytes.fromhex(str(unsigned["included_in_extrinsic"]).removeprefix("0x"))
    call = bytes.fromhex(str(unsigned["call_data"]).removeprefix("0x"))
    body = b"\x84" + b"\x00" + public_key + b"\x01" + signature + extra + call
    return "0x" + blake2b(_compact(len(body)) + body, digest_size=32).hexdigest()


@dataclass(frozen=True)
class GammaFacts:
    """What the miner's own chain read says about the Gamma rail (advisory where noted)."""

    read_ok: bool
    enabled: bool | None = None
    service_set: bool | None = None
    deposit_units: int | None = None
    #: The deposit's daily cap, if one is set (advisory: the window rule is unverified).
    cap_units: int | None = None
    #: False when the hotkey account has no providers and no sufficients (cannot sign).
    can_sign: bool | None = None


def gamma_rail_allowed(
    facts: GammaFacts | None, amount_units: int = FEE_GAMMA_UNITS
) -> tuple[bool, str]:
    """(allowed, reason): only a clean read that says yes lets the Gamma rail run; anything else is TAO.

    A hotkey with no providers and no sufficients is NOT a reason to refuse: Finney validates a spend_gamma from
    such a signer (tested with TaggedTransactionQueue_validate_transaction: CheckNonce and ChargeTransactionPayment
    accept it for this Pays::No call), which is what makes the spend free for a hotkey that holds no TAO.
    ``can_sign`` is read for the record only."""
    if facts is None or not facts.read_ok:
        return False, "chain_unread"
    if facts.enabled is not True:
        return False, "subnet_gamma_disabled"
    if facts.service_set is not True:
        return False, "service_not_set"
    if facts.deposit_units is None or facts.deposit_units < amount_units:
        return False, "deposit_short"
    if facts.cap_units is not None and facts.cap_units < amount_units:
        return False, "cap_short"
    return True, "available"


def _plain(value):
    """The python value of an SDK query result."""
    inner = getattr(value, "value", value)
    return inner


def _field(mapping, name):
    inner = _plain(mapping)
    if isinstance(inner, dict):
        return _plain(inner.get(name))
    return _plain(getattr(inner, name, None))


class SdkGammaChain:
    """Chain adapter over SDK 11.1.0: reads, one prepare/estimate, one broadcast, finalized spend reads."""

    def __init__(self, context: ChainContext) -> None:
        if type(context) is not ChainContext:
            raise TypeError("a ChainContext is required")
        self.context = context
        self.reader = ChainFeeBurnReader(context)

    def finalized_block(self) -> int:
        return self.reader.finalized_head()

    def read_gamma_spends(self, block: int):
        """The finalized ``ObservedGammaSpend`` rows of ``block`` (door-code's reader)."""
        return self.reader.read_gamma_block(block)[1]

    # -- facts -------------------------------------------------------------

    def read_facts(self, *, hotkey: str, service: str, netuid: int) -> GammaFacts:
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        try:
            fut = pool.submit(
                asyncio.run,
                asyncio.wait_for(
                    self._facts_async(hotkey, service, netuid),
                    timeout=PREPARE_TIMEOUT_S,
                ),
            )
            return fut.result(timeout=PREPARE_TIMEOUT_S + 5.0)
        except Exception:  # noqa: BLE001 - any failed read is "unread", never a guess
            return GammaFacts(read_ok=False)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    async def _facts_async(self, hotkey: str, service: str, netuid: int) -> GammaFacts:
        import bittensor as bt

        substrate = bt.RpcSubstrate(
            self.context.endpoint,
            fallback_endpoints=[],
            archive_endpoints=[],
            retry_forever=False,
        )
        try:
            await substrate.connect()
            if hash256(await substrate.block_hash(0)) != self.context.genesis_hash:
                raise ChainFailure(FailureCode.IDENTITY)
            enabled = _plain(
                await substrate.query("SubtensorModule", "SubnetGammaEnabled", [netuid])
            )
            svc = _plain(
                await substrate.query("SubtensorModule", "Services", [netuid, service])
            )
            deposit = _plain(
                await substrate.query(
                    "SubtensorModule", "GammaDeposits", [netuid, hotkey]
                )
            )
            account = _plain(await substrate.query("System", "Account", [hotkey]))
            balance = None if deposit is None else _field(deposit, "balance")
            cap = None
            if deposit is not None:
                cap_struct = _field(deposit, "daily_spend_cap")
                if cap_struct is not None:
                    cap_value = _field(cap_struct, "cap")
                    cap = int(cap_value) if cap_value is not None else None
            providers = _field(account, "providers") if account is not None else 0
            sufficients = _field(account, "sufficients") if account is not None else 0
            can_sign = bool((providers or 0) > 0 or (sufficients or 0) > 0)
            return GammaFacts(
                read_ok=True,
                enabled=bool(enabled),
                service_set=svc is not None,
                deposit_units=None if balance is None else int(balance),
                cap_units=cap,
                can_sign=can_sign,
            )
        finally:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(substrate.close(), timeout=3.0)

    # -- prepare / broadcast ------------------------------------------------

    def prepare_and_estimate(
        self,
        *,
        hotkey: str,
        service: str,
        netuid: int,
        amount_units: int,
        era_period: int = ERA_PERIOD,
    ) -> tuple[dict, dict]:
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        try:
            fut = pool.submit(
                asyncio.run,
                asyncio.wait_for(
                    self._prepare_async(
                        hotkey=hotkey,
                        service=service,
                        netuid=netuid,
                        amount_units=amount_units,
                        era_period=era_period,
                    ),
                    timeout=PREPARE_TIMEOUT_S,
                ),
            )
            return fut.result(timeout=PREPARE_TIMEOUT_S + 5.0)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    async def _prepare_async(
        self, *, hotkey, service, netuid, amount_units, era_period
    ) -> tuple[dict, dict]:
        if version("bittensor") != SDK_VERSION:
            raise ChainFailure(FailureCode.UNSUPPORTED)
        import bittensor as bt

        from .fee_poster import _PublicAccount

        substrate = bt.RpcSubstrate(
            self.context.endpoint,
            fallback_endpoints=[],
            archive_endpoints=[],
            retry_forever=False,
        )
        try:
            await substrate.connect()
            if hash256(await substrate.block_hash(0)) != self.context.genesis_hash:
                raise ChainFailure(FailureCode.IDENTITY)
            # Composed from LIVE metadata (the SDK has no generated spend_gamma call).
            call = await substrate.compose(
                (
                    "SubtensorModule",
                    "spend_gamma",
                    {"service": service, "netuid": netuid, "amount": amount_units},
                )
            )
            if bytes(call.data) != spend_call_bytes(
                service=service, netuid=netuid, amount_units=amount_units
            ):
                # Before prepare, before any signature: the live metadata disagrees with the pins.
                raise MetadataMismatch
            unsigned = await substrate.prepare(
                call, address=hotkey, crypto_type=1, period=era_period, tip=0
            )
            fee = await substrate.estimate_fee(call, _PublicAccount(hotkey))
            data = unsigned.to_dict()
            return (
                {"unsigned": data, "payload": data["payload"]},
                {"partial_fee_rao": uint(int(fee.rao)), "deposit_rao": 0},
            )
        finally:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(substrate.close(), timeout=3.0)

    def broadcast(self, prepared: dict, signature: bytes) -> dict:
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        try:
            fut = pool.submit(
                asyncio.run,
                asyncio.wait_for(
                    self._broadcast_async(prepared, signature),
                    timeout=FINALITY_SECONDS + 10.0,
                ),
            )
            return fut.result(timeout=FINALITY_SECONDS + 15.0)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    async def _broadcast_async(self, prepared: dict, signature: bytes) -> dict:
        if version("bittensor") != SDK_VERSION:
            raise ChainFailure(FailureCode.UNSUPPORTED)
        import bittensor as bt
        from bittensor._transport.contract import UnsignedExtrinsic

        unsigned = UnsignedExtrinsic.from_dict(prepared["unsigned"])
        substrate = bt.RpcSubstrate(
            self.context.endpoint,
            fallback_endpoints=[],
            archive_endpoints=[],
            retry_forever=False,
        )
        try:
            await substrate.connect()
            if hash256(await substrate.block_hash(0)) != self.context.genesis_hash:
                raise ChainFailure(FailureCode.IDENTITY)
            result = await asyncio.wait_for(
                substrate.submit_signature(
                    unsigned,
                    signature,
                    wait_for_inclusion=True,
                    wait_for_finalization=True,
                ),
                timeout=FINALITY_SECONDS,
            )
            return outcome_from_result(result)
        finally:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(substrate.close(), timeout=3.0)


#: SubtensorModule errors the chain answers with BEFORE the spend enters a block (call docs: no fee, nothing
#: spent): GammaDisabled, InsufficientGammaBalance, GammaDepositDailySpendCapExceeded, ServiceDoesNotExist.
PRE_BLOCK_REFUSAL_CODES = frozenset({192, 199, 200, 207})
#: The InvalidTransaction answers (SDK 11.1.0 names) that mean THIS extrinsic was refused and never entered the
#: pool. An allow-list on purpose: AlreadyImported, Stale (outdated), Future, PriorityTooLow, the watch statuses
#: (Dropped, Usurped, Retracted, FinalityTimeout, Invalid) and every unknown name can also mean our own spend is
#: already in the pool or in a block (a lost submit answer and a resend), so they are NOT a refusal.
REFUSED_BEFORE_POOL_NAMES = frozenset(
    {
        "Payment",
        "BadProof",
        "Call",
        "AncientBirthBlock",
        "ExhaustsResources",
        "BadMandatory",
        "MandatoryValidation",
        "BadSigner",
        "IndeterminateImplicit",
        "UnknownOrigin",
        "CannotLookup",
        "NoUnsignedValidator",
    }
)
_CUSTOM_CODE = re.compile(
    r"(?:custom error:\s*|['\"]custom['\"]\s*:\s*)(\d+)", re.IGNORECASE
)


def _custom_transaction_names() -> frozenset[str]:
    """The SDK's names for the Subtensor ``InvalidTransaction::Custom(N)`` refusals (validation-time only)."""
    try:
        from bittensor.error_map import CUSTOM_TRANSACTION_ERRORS
    except ImportError:  # without the map only the literal allow-list applies
        return frozenset()
    return frozenset(CUSTOM_TRANSACTION_ERRORS.values())


def is_typed_pool_refusal(error) -> bool:
    """True only when the chain itself typed a refusal of THIS extrinsic before it entered the pool: an allow-listed
    ``InvalidTransaction`` name, a Subtensor custom transaction error, or one of the SN116 Gamma pre-block errors.
    Everything else (a dropped connection, a timeout, an unnamed or unreadable RPC answer, 1012/1013, Stale,
    AlreadyImported, a watch status) may still have been sent and is NOT a refusal."""
    if error is None:
        return False
    name = getattr(error, "name", None)
    if type(name) is str and name:
        return name in REFUSED_BEFORE_POOL_NAMES or name in _custom_transaction_names()
    match = _CUSTOM_CODE.search(str(getattr(error, "message", "") or ""))
    return bool(match) and int(match.group(1)) in PRE_BLOCK_REFUSAL_CODES


def outcome_from_result(result) -> dict:
    """The poster's view of the SDK's ``ExtrinsicResult``.

    ``REJECTED`` (nothing sent, TAO fallback allowed) only for a typed pool refusal; ``FAILED`` only for an included
    extrinsic with an EXPLICIT dispatch error (a named module or dispatch error, no Gamma spent); ``FINALIZED`` for
    a success, and also for an included extrinsic whose outcome events did not decode (the poster then verifies it
    by its extrinsic hash at that block and never calls it failed); everything else ``UNKNOWN``.
    """
    block = None
    extrinsic_id = getattr(result, "extrinsic_id", None)
    if type(extrinsic_id) is str and "-" in extrinsic_id:
        with contextlib.suppress(ValueError):
            block = int(extrinsic_id.split("-", 1)[0])
    if getattr(result, "success", False) is True:
        return {"outcome": "FINALIZED", "block": block}
    error = getattr(result, "error", None)
    message = getattr(error, "message", None) or getattr(result, "message", None)
    if getattr(result, "block_hash", None) is not None:
        name = getattr(error, "name", None)
        if type(name) is str and name:
            return {"outcome": "FAILED", "block": block, "error": message}
        return {"outcome": "FINALIZED", "block": block}
    if is_typed_pool_refusal(error):
        return {"outcome": "REJECTED", "error": message}
    return {"outcome": "UNKNOWN"}


class MetadataMismatch(Exception):
    """The live runtime composes something other than the pinned spend bytes (nothing signed)."""


class PosterRecordUnreadable(OSError):
    """The poster's own record exists and cannot be read (an `OSError`, so best-effort pruning stays quiet)."""


class GammaPoster:
    """One hotkey's Gamma spend poster for one (netuid, service); never spends twice."""

    def __init__(
        self,
        *,
        hotkey: str,
        service: str,
        netuid: int,
        chain,
        sign,
        state_dir: Path | str | None = None,
        verify=_verify,
        clock=None,
    ) -> None:
        self.hotkey = hotkey
        self.service = service
        self.netuid = netuid
        self.chain = chain
        self._sign = sign
        self._verify = verify
        base_dir = default_gamma_poster_dir() if state_dir is None else Path(state_dir)
        stem = f"gamma-spend-{netuid}-{service}-{hotkey}"
        self.path = base_dir / f"{stem}.json"
        self._lock_path = base_dir / f".{stem}.lock"
        self._clock = clock or (lambda: datetime.datetime.now(datetime.UTC))
        self._lock = threading.Lock()

    @contextlib.contextmanager
    def _exclusive_guard(self, *, blocking: bool):
        if not self._lock.acquire(blocking=blocking):
            raise BlockingIOError("in-process gamma poster lock busy")
        try:
            with exclusive_file_lock(self._lock_path, blocking=blocking):
                yield
        finally:
            self._lock.release()

    # -- record ------------------------------------------------------------

    def record(self) -> dict | None:
        """The poster's state, or None when it has none yet. A record that exists and cannot be read is
        never "none": it may hold a pending spend, so it raises and nothing is spent."""
        try:
            if self.path.is_symlink():
                raise PosterRecordUnreadable("the gamma spend record is a symlink")
            found = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except PosterRecordUnreadable:
            raise
        except (ValueError, OSError) as error:
            raise PosterRecordUnreadable(
                "the gamma spend record cannot be read"
            ) from error
        if type(found) is not dict:
            raise PosterRecordUnreadable("the gamma spend record is not a record")
        return found

    def has_pending(self) -> bool:
        """True when a spend was or may have been sent and is not settled, or the record cannot be read.

        The caller checks this before ANY TAO burn on any door (the spend is fungible across doors).
        """
        try:
            row = self.record()
        except PosterRecordUnreadable:
            return True
        return row is not None and row.get("state") in PENDING

    def _write(self, **fields: object) -> dict:
        prev = self.record() or {}
        unspent = list(fields.pop("unspent", prev.get("unspent", [])))
        seen_list = [x for x in prev.get("seen_extrinsic_ids", []) if type(x) is str]
        seen_set = set(seen_list)
        for item in unspent:
            if isinstance(item, dict) and type(item.get("extrinsic_id")) is str:
                eid = item["extrinsic_id"]
                if eid not in seen_set:
                    seen_list.append(eid)
                    seen_set.add(eid)
        extra_seen = fields.pop("add_seen_extrinsic_id", None)
        if type(extra_seen) is str and extra_seen not in seen_set:
            seen_list.append(extra_seen)
        row = {
            "schema": SCHEMA,
            "hotkey": self.hotkey,
            "service": self.service,
            "netuid": self.netuid,
            "unspent": unspent,
            "seen_extrinsic_ids": seen_list[-128:],
            **fields,
            "updated_at": self._clock().isoformat(),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(row, handle, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, self.path)
        return row

    def note_spent(self, extrinsic_id: str) -> None:
        with contextlib.suppress(BlockingIOError, OSError):
            self.prune_unspent(extrinsic_id, blocking=False)

    def prune_unspent(self, extrinsic_id: str, *, blocking: bool = True) -> None:
        """Remove a spent, expired, or chain-confirmed missing ``extrinsic_id`` from local `unspent`."""
        with self._exclusive_guard(blocking=blocking):
            row = self.record()
            if row is None:
                return
            remaining = [
                item
                for item in row.get("unspent", [])
                if isinstance(item, dict) and item.get("extrinsic_id") != extrinsic_id
            ]
            self._write(
                state=row.get("state", "IDLE"),
                unspent=remaining,
                add_seen_extrinsic_id=extrinsic_id,
                **{k: row[k] for k in _KEEP if k in row},
            )

    def confirm_extrinsic_missing_on_chain(self, extrinsic_id: str) -> bool:
        """True only when this reader finalized the block and finds no matching spend there (never on doubt)."""
        match = (
            EXTRINSIC_ID.fullmatch(extrinsic_id) if type(extrinsic_id) is str else None
        )
        if match is None:
            return True
        block = int(match.group(1))
        try:
            if block > int(self.chain.finalized_block()):
                return False
            spends = self.chain.read_gamma_spends(block)
        except Exception:  # noqa: BLE001
            return False
        return not any(
            s.extrinsic_id == extrinsic_id
            and s.hotkey == self.hotkey
            and s.service == self.service
            for s in spends
        )

    # -- obtain --------------------------------------------------------------

    def obtain_extrinsic(
        self,
        *,
        amount_units: int = FEE_GAMMA_UNITS,
        min_block: int = 0,
        max_lookback_blocks: int = DEFAULT_MAX_LOOKBACK_BLOCKS,
        server_unspent: list[str] | tuple[str, ...] = (),
    ) -> dict[str, object]:
        """Return an unspent finalized ``extrinsic_id`` or broadcast exactly one new spend."""
        if type(amount_units) is not int or amount_units <= 0:
            return {"schema": SCHEMA, "code": GammaPostCode.BAD_REQUEST.value}
        try:
            with self._exclusive_guard(blocking=False):
                return self._obtain_locked(
                    amount_units=amount_units,
                    min_block=min_block,
                    max_lookback_blocks=max_lookback_blocks,
                    server_unspent=server_unspent,
                )
        except BlockingIOError:
            return {
                "schema": SCHEMA,
                "code": GammaPostCode.IN_FLIGHT.value,
                "retry_after_s": 12,
            }

    def _obtain_locked(
        self,
        *,
        amount_units: int,
        min_block: int,
        max_lookback_blocks: int,
        server_unspent,
    ) -> dict[str, object]:
        # 1. Settle any earlier spend first; the door's own unspent list may still be reused.
        reconcile_outcome: dict[str, object] | None = None
        try:
            reconcile_outcome = self._reconcile_locked(
                amount_units=amount_units, min_block=min_block
            )
        except PosterRecordUnreadable:
            reconcile_outcome = {
                "schema": SCHEMA,
                "code": GammaPostCode.NOT_OBSERVED.value,
                "retry_after_s": 12,
            }
        except Exception:  # noqa: BLE001
            reconcile_outcome = {
                "schema": SCHEMA,
                "code": (
                    GammaPostCode.CHAIN_UNAVAILABLE.value
                    if not self.has_pending()
                    else GammaPostCode.AMBIGUOUS.value
                ),
                "retry_after_s": 12,
            }
        if reconcile_outcome is not None and reconcile_outcome.get("code") in DONE:
            return reconcile_outcome

        # 2. A spend the door already reports as unspent for this hotkey.
        for ext_id in server_unspent:
            if (
                type(ext_id) is str
                and EXTRINSIC_ID.fullmatch(ext_id)
                and int(ext_id.split("-", 1)[0]) >= min_block
            ):
                return {
                    "schema": SCHEMA,
                    "code": GammaPostCode.REUSED_UNSPENT.value,
                    "extrinsic_id": ext_id,
                }

        if reconcile_outcome is not None:
            return reconcile_outcome

        # 3. A local unspent spend (newest first, lookback-pruned).
        row = self.record() or {}
        local_items = [
            it
            for it in row.get("unspent", [])
            if isinstance(it, dict) and type(it.get("extrinsic_id")) is str
        ]
        if local_items:
            head_now: int | None = None
            with contextlib.suppress(Exception):
                head_now = int(self.chain.finalized_block())
            floor = min_block
            if head_now is not None and max_lookback_blocks > 0:
                floor = max(floor, head_now - max_lookback_blocks)
            valid = [it for it in local_items if int(it.get("block", 0)) >= floor]
            if len(valid) != len(local_items):
                self._write(
                    state=row.get("state", "IDLE"),
                    unspent=valid,
                    **{k: row[k] for k in _KEEP if k in row},
                )
            valid.sort(key=lambda it: int(it.get("block", 0)), reverse=True)
            for item in valid:
                if int(item.get("amount_units", 0)) >= amount_units:
                    return {
                        "schema": SCHEMA,
                        "code": GammaPostCode.REUSED_UNSPENT.value,
                        "extrinsic_id": item["extrinsic_id"],
                    }

        # 4. Prepare, check against live metadata, sign, verify, record BROADCAST, send once.
        expected_call = spend_call_bytes(
            service=self.service, netuid=self.netuid, amount_units=amount_units
        )
        try:
            prepared, tx_fee = self.chain.prepare_and_estimate(
                hotkey=self.hotkey,
                service=self.service,
                netuid=self.netuid,
                amount_units=amount_units,
                era_period=ERA_PERIOD,
            )
        except MetadataMismatch:
            return {"schema": SCHEMA, "code": GammaPostCode.METADATA_MISMATCH.value}
        except Exception:  # noqa: BLE001
            return {
                "schema": SCHEMA,
                "code": GammaPostCode.CHAIN_UNAVAILABLE.value,
                "retry_after_s": 12,
            }
        if tx_fee is None:
            return {"schema": SCHEMA, "code": GammaPostCode.FEE_UNKNOWN.value}
        unsigned = prepared["unsigned"]
        if (
            bytes.fromhex(str(unsigned["call_data"]).removeprefix("0x"))
            != expected_call
        ):
            # The live runtime composes something other than the pinned bytes: refuse Gamma, nothing signed.
            return {"schema": SCHEMA, "code": GammaPostCode.METADATA_MISMATCH.value}
        era = unsigned.get("era")
        if (
            not isinstance(era, dict)
            or type(era.get("current")) is not int
            or type(era.get("period")) is not int
            or era["period"] <= 0
        ):
            return {"schema": SCHEMA, "code": GammaPostCode.BAD_REQUEST.value}

        request = {
            "netuid": self.netuid,
            "service": self.service,
            "amount_units": amount_units,
            "unsigned": {
                key: unsigned[key]
                for key in (
                    "call_data",
                    "era",
                    "nonce",
                    "tip",
                    "genesis_hash",
                    "era_block_hash",
                    "spec_version",
                    "transaction_version",
                    "metadata_hash",
                    "included_in_extrinsic",
                    "included_in_signed_data",
                )
            },
            "fee": tx_fee,
        }
        try:
            answer = self._sign(request)
        except SignerFailure as failure:
            # No signature reached this process, so nothing can have been broadcast (whatever the signer did).
            return {
                "schema": SCHEMA,
                "code": failure.closed_code,
                "nothing_sent": True,
            }

        payload = bytes.fromhex(str(prepared["payload"]).removeprefix("0x"))
        call = bytes.fromhex(str(unsigned["call_data"]).removeprefix("0x"))
        if answer["call"] != call:
            return {"schema": SCHEMA, "code": GammaPostCode.CALL_MISMATCH.value}
        if not self._verify(payload, answer["signature"], self.hotkey):
            return {"schema": SCHEMA, "code": GammaPostCode.SIGNATURE_INVALID.value}
        if (
            tx_fee["partial_fee_rao"] + tx_fee["deposit_rao"]
            > answer["tx_fee_ceiling_rao"]
        ):
            return {"schema": SCHEMA, "code": GammaPostCode.FEE_OVER_CEILING.value}

        public_key = _decode_ss58_42(self.hotkey)
        ext_hash = signed_extrinsic_hash(unsigned, answer["signature"], public_key)
        # BROADCAST is written BEFORE the network send, so a crash mid-send reconciles across the era.
        self._write(
            state="BROADCAST",
            **self._pending_fields(unsigned, era, amount_units, ext_hash),
        )
        try:
            outcome = self.chain.broadcast(prepared, answer["signature"])
        except Exception:  # noqa: BLE001 - after a send, a drop is reconciled
            outcome = {"outcome": "UNKNOWN"}
        return self._settle_broadcast_locked(amount_units, ext_hash, outcome, era)

    @staticmethod
    def _pending_fields(unsigned, era, amount_units, ext_hash) -> dict:
        return {
            "amount_units": amount_units,
            "nonce": unsigned["nonce"],
            "era_current": era["current"],
            "era_period": era["period"],
            "extrinsic_hash": ext_hash,
        }

    def _find_spend(
        self, start_block: int, end_block: int, ext_hash: str | None, min_amount: int
    ):
        """The finalized spend whose extrinsic hash is ours (never by event fields alone)."""
        if ext_hash is None:
            return None
        rec = self.record() or {}
        existing = {
            item.get("extrinsic_id")
            for item in rec.get("unspent", [])
            if isinstance(item, dict)
        } | {x for x in rec.get("seen_extrinsic_ids", []) if type(x) is str}
        for blk in range(start_block, end_block + 1):
            for spend in self.chain.read_gamma_spends(blk):
                if (
                    spend.extrinsic_hash == ext_hash
                    and spend.hotkey == self.hotkey
                    and spend.service == self.service
                    and spend.netuid == self.netuid
                    and spend.amount_units >= min_amount
                    and spend.extrinsic_id not in existing
                    and EXTRINSIC_ID.fullmatch(spend.extrinsic_id)
                ):
                    return {
                        "extrinsic_id": spend.extrinsic_id,
                        "block": spend.block,
                        "amount_units": spend.amount_units,
                    }
        return None

    def _record_spent(self, matched: dict) -> None:
        prev = list((self.record() or {}).get("unspent", []))
        prev.append(matched)
        self._write(
            state="SPENT",
            block=matched["block"],
            extrinsic_id=matched["extrinsic_id"],
            unspent=prev,
        )

    def _settle_broadcast_locked(
        self, amount_units, ext_hash, outcome, era
    ) -> dict[str, object]:
        kind = outcome.get("outcome")
        keep = {
            "amount_units": amount_units,
            "era_current": era["current"],
            "era_period": era["period"],
            "extrinsic_hash": ext_hash,
        }
        if kind == "REJECTED":
            self._write(state="REJECTED", error=outcome.get("error"))
            return {
                "schema": SCHEMA,
                "code": GammaPostCode.REJECTED.value,
                "error": outcome.get("error"),
            }
        if kind == "FAILED":
            self._write(state="FAILED", error=outcome.get("error"))
            return {
                "schema": SCHEMA,
                "code": GammaPostCode.FAILED.value,
                "error": outcome.get("error"),
            }
        if kind != "FINALIZED":
            self._write(state="AMBIGUOUS", **keep)
            return {
                "schema": SCHEMA,
                "code": GammaPostCode.AMBIGUOUS.value,
                "retry_after_s": 12,
            }
        block = outcome.get("block")
        if type(block) is not int:
            self._write(state="FINALIZED_UNVERIFIED", **keep)
            return {
                "schema": SCHEMA,
                "code": GammaPostCode.NOT_OBSERVED.value,
                "retry_after_s": 12,
            }
        try:
            matched = self._find_spend(block, block, ext_hash, amount_units)
        except Exception:  # noqa: BLE001
            self._write(state="FINALIZED_UNVERIFIED", finalized_block=block, **keep)
            return {
                "schema": SCHEMA,
                "code": GammaPostCode.AMBIGUOUS.value,
                "retry_after_s": 12,
            }
        if matched is None:
            self._write(state="FINALIZED_UNVERIFIED", finalized_block=block, **keep)
            return {
                "schema": SCHEMA,
                "code": GammaPostCode.NOT_OBSERVED.value,
                "retry_after_s": 12,
            }
        self._record_spent(matched)
        return {
            "schema": SCHEMA,
            "code": GammaPostCode.SPENT.value,
            "extrinsic_id": matched["extrinsic_id"],
            "block": matched["block"],
        }

    def _reconcile_locked(self, *, amount_units: int, min_block: int) -> dict | None:
        row = self.record()
        if row is None or row.get("state") not in PENDING:
            return None
        start, period = row.get("era_current"), row.get("era_period")
        ext_hash = row.get("extrinsic_hash")
        recorded = int(row.get("amount_units", amount_units))
        unseen = {
            "schema": SCHEMA,
            "code": GammaPostCode.NOT_OBSERVED.value,
            "retry_after_s": 12,
        }
        if (
            type(ext_hash) is not str
            or type(start) is not int
            or type(period) is not int
            or period <= 0
        ):
            return unseen
        head = self.chain.finalized_block()
        f_blk = row.get("finalized_block")
        if (
            row.get("state") == "FINALIZED_UNVERIFIED"
            and type(f_blk) is int
            and f_blk <= head
        ):
            scan = (f_blk, f_blk)
        elif head >= start:
            scan = (start, min(head, start + period))
        else:
            return {
                "schema": SCHEMA,
                "code": GammaPostCode.AMBIGUOUS.value,
                "retry_after_s": 12,
            }
        matched = self._find_spend(scan[0], scan[1], ext_hash, recorded)
        if matched is None:
            # Sticky (even past the era): a spend that landed can be missed by a reader, so only the miner clears it.
            return unseen
        self._record_spent(matched)
        if matched["amount_units"] >= amount_units and matched["block"] >= min_block:
            return {
                "schema": SCHEMA,
                "code": GammaPostCode.SPENT.value,
                "extrinsic_id": matched["extrinsic_id"],
                "block": matched["block"],
            }
        return None


#: Record keys that survive an unspent-list rewrite.
_KEEP = (
    "amount_units",
    "nonce",
    "era_current",
    "era_period",
    "extrinsic_hash",
    "finalized_block",
    "block",
    "extrinsic_id",
)

SET_ASIDE = ".unreadable-"


def _cli_status(poster_dir: Path) -> int:
    rows = []
    for path in sorted(poster_dir.glob("gamma-spend-*.json")):
        try:
            found = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            rows.append({"file": path.name, "state": "UNREADABLE"})
            continue
        if type(found) is dict:
            rows.append(
                {
                    "file": path.name,
                    "state": found.get("state"),
                    "unspent": [
                        i.get("extrinsic_id")
                        for i in found.get("unspent", [])
                        if isinstance(i, dict)
                    ],
                    "extrinsic_hash": found.get("extrinsic_hash"),
                }
            )
    print(json.dumps(rows, indent=2, sort_keys=True))
    return 0


def _cli_clear(poster_dir: Path, *, target_file: Path | None, force: bool) -> int:
    """Forget a pending spend record: only after the miner checked on chain that it never landed."""
    if not force:
        print(
            "refusing: pass --force after checking GammaDeposits on chain",
            file=sys.stderr,
        )
        return 2
    paths = (
        [target_file]
        if target_file is not None
        else sorted(poster_dir.glob("gamma-spend-*.json"))
    )
    for path in paths:
        if path is None or not path.is_file() or path.is_symlink():
            continue
        path.rename(
            path.with_name(
                path.name
                + SET_ASIDE
                + datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%SZ")
            )
        )
        print(f"set aside {path.name}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="carbon.chain.gamma_poster")
    parser.add_argument("command", choices=("status", "clear"))
    parser.add_argument("--dir", type=Path, default=None)
    parser.add_argument("--file", type=Path, default=None)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    poster_dir = args.dir if args.dir is not None else default_gamma_poster_dir()
    if args.command == "status":
        return _cli_status(poster_dir)
    return _cli_clear(poster_dir, target_file=args.file, force=args.force)


__all__ = [
    "DONE",
    "FEE_GAMMA_UNITS",
    "GAMMA_NETUID",
    "GAMMA_RAIL",
    "NOTHING_SENT",
    "PENDING",
    "SERVICE_HOTKEY",
    "GammaFacts",
    "GammaPostCode",
    "GammaPoster",
    "SdkGammaChain",
    "gamma_rail_allowed",
    "signed_extrinsic_hash",
    "spend_call_bytes",
]


if __name__ == "__main__":
    raise SystemExit(main())
