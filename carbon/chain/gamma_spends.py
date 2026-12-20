"""Finalized ``SubtensorModule.spend_gamma`` payments (Dual-Rail fee rail A, owner DUAL-RAIL-GAMMA-FEES-12-DOORS-SIGNER).

A Gamma fee is one standalone, hotkey-signed ``SubtensorModule.spend_gamma(service, netuid, amount)`` extrinsic
(pallet 7, call 168, ``Pays::No``) whose block holds exactly one ``SubtensorModule.GammaSpent`` (event 165) for it.
Layouts were read from live Finney metadata V14 at runtime spec 600 / transaction version 3 (door-code,
``CHAIN_FACTS_door-code.md``, 20 Dec 2026), not from the owner spec's text, which swapped two fields:

- call ``0x07 0xa8 | service: AccountId32 | netuid: u16 LE | amount: u64 LE`` (44 bytes);
- event ``GammaSpent {netuid: u16, hotkey: AccountId32, service: AccountId32, amount: u64}``.

Acceptance (every rule, or the extrinsic is not a payment):

1. the extrinsic is signed (v4, ``MultiAddress::Id``) and its TOP-LEVEL call is exactly ``spend_gamma``: a spend
   inside ``Utility.batch*``, ``Proxy.proxy``, a multisig or any other wrapper is never a payment;
2. ``System.ExtrinsicSuccess`` for that index and no failure event;
3. exactly one ``GammaSpent`` in phase ``ApplyExtrinsic(index)``;
4. its netuid, service and amount equal the call's, the netuid is the door's, the service is the pinned one and the
   amount is at least the minimum;
5. its hotkey is the extrinsic's signer.

The hotkey == authenticated sender check is the door's (``submission_fee``), at claim time. A Gamma spend carries no
challenge: the shared host ledger's ``(netuid, extrinsic_id)`` claim is what stops one spend paying twice.

Pure stdlib: this module never imports ``bittensor``; the reader in ``fee_burns`` hands it decoded event records and the
raw extrinsic hex of ``chain_getBlock``.
"""

from __future__ import annotations

import hashlib
import re
import struct
from dataclasses import dataclass

from .models import hash256, identifier, uint

#: ``SubtensorModule`` pallet index and ``spend_gamma`` call index (live Finney metadata, spec 600).
SUBTENSOR_PALLET_INDEX = 7
SPEND_GAMMA_CALL_INDEX = 168
SPEND_GAMMA_CALL_PREFIX = bytes((SUBTENSOR_PALLET_INDEX, SPEND_GAMMA_CALL_INDEX))
#: ``2 + 32 + 2 + 8``: prefix, service, netuid, amount.
SPEND_GAMMA_CALL_LEN = 44
#: The runtime that first carries ``spend_gamma`` with these indices, and the signed-extension layout this parser
#: reads (transaction version 3: era, nonce, tip, metadata-hash mode; every other extension has no extra bytes).
MIN_GAMMA_RUNTIME_SPEC_VERSION = 600
GAMMA_TRANSACTION_VERSION = 3
#: Gamma base units per Gamma (``10**9`` units = 1 Gamma = $1.00).
GAMMA_UNITS_PER_GAMMA = 1_000_000_000
#: The door's Gamma fee: 2.25 Gamma.
DEFAULT_GAMMA_FEE_UNITS = 2_250_000_000
#: The service each netuid's Gamma fees are paid at: ``SubnetOwnerHotkey(netuid)`` as read on chain. Testnet has none
#: (``SubnetGammaEnabled(567)`` and ``Services(567, ...)`` unset on 20 Dec 2026), so no testnet rail.
GAMMA_SERVICE_BY_NETUID: dict[int, str] = {
    116: "5DDLUnX2yicKLC1T5PN7bkwgU51buJt93XQFV1giqhDsGUTk",
}

_HEX = re.compile(r"0x(?:[0-9a-fA-F]{2})+\Z", re.ASCII)
#: MultiSignature: Ed25519 (0) and Sr25519 (1) are 64 bytes, Ecdsa (2) is 65.
_SIGNATURE_LEN = {0: 64, 1: 64, 2: 65}


@dataclass(frozen=True, slots=True)
class ObservedGammaSpend:
    """One verified finalized standalone ``spend_gamma`` payment."""

    extrinsic_id: str
    block: int
    extrinsic_idx: int
    block_hash: str
    #: ``0x`` BLAKE2b-256 of the exact encoded extrinsic (length prefix included), the chain's extrinsic hash.
    extrinsic_hash: str
    netuid: int
    hotkey: str
    service: str
    amount_units: int

    def __post_init__(self) -> None:
        from .fee_burns import parse_extrinsic_id

        if parse_extrinsic_id(self.extrinsic_id) != (self.block, self.extrinsic_idx):
            raise ValueError("extrinsic_id does not match (block, extrinsic_idx)")
        uint(self.block)
        uint(self.extrinsic_idx)
        hash256(self.block_hash)
        hash256(self.extrinsic_hash)
        if (
            type(self.netuid) is not int
            or isinstance(self.netuid, bool)
            or not 0 <= self.netuid <= 65535
        ):
            raise ValueError("invalid netuid")
        identifier(self.hotkey)
        identifier(self.service)
        if (
            type(self.amount_units) is not int
            or isinstance(self.amount_units, bool)
            or self.amount_units <= 0
        ):
            raise ValueError("amount_units must be positive")


@dataclass(frozen=True, slots=True)
class SignedSpendGamma:
    """The parts of a standalone signed ``spend_gamma`` extrinsic a payment check reads."""

    signer: bytes
    service: bytes
    netuid: int
    amount: int
    extrinsic_hash: str


def _compact(data: bytes, pos: int) -> tuple[int, int]:
    """SCALE ``Compact<u*>`` at ``pos``: ``(value, next position)``; ``IndexError``/``ValueError`` when short."""
    first = data[pos]
    mode = first & 3
    if mode == 0:
        return first >> 2, pos + 1
    if mode == 1:
        if pos + 2 > len(data):
            raise IndexError("short compact")
        return struct.unpack_from("<H", data, pos)[0] >> 2, pos + 2
    if mode == 2:
        if pos + 4 > len(data):
            raise IndexError("short compact")
        return struct.unpack_from("<I", data, pos)[0] >> 2, pos + 4
    size = (first >> 2) + 4
    if pos + 1 + size > len(data):
        raise IndexError("short compact")
    return int.from_bytes(data[pos + 1 : pos + 1 + size], "little"), pos + 1 + size


def parse_signed_spend_gamma(extrinsic: object) -> SignedSpendGamma | None:
    """``extrinsic`` (``0x`` hex as ``chain_getBlock`` serves it, or bytes) when it is a v4 signed extrinsic whose
    top-level call is exactly ``spend_gamma``; else None. Anything unexpected (another call, a wrapper, an unsigned or
    unknown version, another address kind, trailing bytes) is None: never a guess.
    """
    if isinstance(extrinsic, str):
        if _HEX.fullmatch(extrinsic) is None:
            return None
        raw = bytes.fromhex(extrinsic[2:])
    elif isinstance(extrinsic, (bytes, bytearray)):
        raw = bytes(extrinsic)
    else:
        return None
    try:
        length, pos = _compact(raw, 0)
        if length != len(raw) - pos:
            return None
        if raw[pos] != 0x84:  # version 4, signed
            return None
        pos += 1
        if raw[pos] != 0x00:  # MultiAddress::Id
            return None
        signer = raw[pos + 1 : pos + 33]
        pos += 33
        sig_len = _SIGNATURE_LEN.get(raw[pos])
        if sig_len is None:
            return None
        pos += 1 + sig_len
        pos += (
            1 if raw[pos] == 0x00 else 2
        )  # CheckMortality: immortal (1 byte) or mortal (2 bytes)
        _, pos = _compact(raw, pos)  # CheckNonce
        _, pos = _compact(raw, pos)  # ChargeTransactionPayment tip
        if raw[pos] not in (0, 1):  # CheckMetadataHash mode
            return None
        pos += 1
    except (IndexError, ValueError):
        return None
    call = raw[pos:]
    if (
        len(signer) != 32
        or len(call) != SPEND_GAMMA_CALL_LEN
        or call[:2] != SPEND_GAMMA_CALL_PREFIX
    ):
        return None
    return SignedSpendGamma(
        signer=signer,
        service=call[2:34],
        netuid=struct.unpack_from("<H", call, 34)[0],
        amount=struct.unpack_from("<Q", call, 36)[0],
        extrinsic_hash="0x" + hashlib.blake2b(raw, digest_size=32).hexdigest(),
    )


def _decode_gamma_spent(attrs: object) -> tuple[int, str, str, int] | None:
    """``GammaSpent`` from NAMED attributes only (``netuid``, ``hotkey``, ``service``, ``amount``): a positional
    decode could swap ``hotkey`` and ``service`` (both AccountId32) fail-open, as the owner spec's text did.
    """
    from .fee_burns import _account_ss58, _rao_int

    if not isinstance(attrs, dict):
        return None
    netuid = attrs.get("netuid")
    hotkey = _account_ss58(attrs.get("hotkey"))
    service = _account_ss58(attrs.get("service"))
    amount = _rao_int(attrs.get("amount"))
    if (
        type(netuid) is not int
        or isinstance(netuid, bool)
        or not 0 <= netuid <= 65535
        or hotkey is None
        or service is None
        or amount is None
        or amount <= 0
    ):
        return None
    return netuid, hotkey, service, amount


def extract_block_gamma_spends(
    records: object,
    extrinsics: object,
    *,
    block: int,
    block_hash: str,
    netuid: int,
    service: str,
    min_amount_units: int,
) -> tuple[ObservedGammaSpend, ...]:
    """Every payment in ``block`` by the module rules: ``records`` are the decoded ``System.Events`` records,
    ``extrinsics`` the block's raw extrinsic hex list (``chain_getBlock``)."""
    from .fee_burns import (
        FeeBurnUnavailable,
        _decode_ss58_42,
        _encode_ss58_42,
        _extrinsic_index,
        _get,
        _proxy_failed,
    )

    uint(block)
    normalized_bhash = hash256(block_hash)
    if type(netuid) is not int or isinstance(netuid, bool) or not 0 <= netuid <= 65535:
        raise ValueError("invalid netuid")
    service_key = _decode_ss58_42(service)
    if service_key is None:
        raise ValueError("invalid service ss58")
    if (
        type(min_amount_units) is not int
        or isinstance(min_amount_units, bool)
        or min_amount_units <= 0
    ):
        raise ValueError("min_amount_units must be positive")
    if not isinstance(records, list) or not isinstance(extrinsics, list):
        raise FeeBurnUnavailable("fee_gamma_block_malformed")

    grouped: dict[int, list] = {}
    for record in records:
        idx = _extrinsic_index(record)
        if idx is not None:
            grouped.setdefault(idx, []).append(record)

    found: list[ObservedGammaSpend] = []
    for idx in sorted(grouped):
        succeeded = False
        aborted = False
        spends: list[tuple[int, str, str, int]] = []
        for record in grouped[idx]:
            inner = _get(record, "event")
            ev = inner if isinstance(inner, dict) else record
            module = _get(ev, "module_id", "pallet", "module")
            name = _get(ev, "event_id", "event", "name")
            attrs = _get(ev, "attributes", "params", "data")
            if module == "System" and name == "ExtrinsicSuccess":
                succeeded = True
            elif (
                (module == "System" and name == "ExtrinsicFailed")
                or (module == "Utility" and name in ("BatchInterrupted", "ItemFailed"))
                or (
                    module == "Proxy"
                    and name == "ProxyExecuted"
                    and _proxy_failed(attrs)
                )
            ):
                aborted = True
            elif module == "SubtensorModule" and name == "GammaSpent":
                decoded = _decode_gamma_spent(attrs)
                if decoded is None:
                    # never mark the block read with a payment we could not decode: the caller leaves the
                    # block unmarked and the claim answers fee_verifier_unavailable (retry), not not-found
                    raise FeeBurnUnavailable("fee_gamma_event_undecodable")
                spends.append(decoded)
        if not succeeded or aborted or len(spends) != 1:
            continue
        ev_netuid, ev_hotkey, ev_service, ev_amount = spends[0]
        if ev_netuid != netuid or ev_service != service or ev_amount < min_amount_units:
            continue
        if not 0 <= idx < len(extrinsics):
            continue
        signed = parse_signed_spend_gamma(extrinsics[idx])
        if (
            signed is None
            or signed.netuid != ev_netuid
            or signed.amount != ev_amount
            or signed.service != service_key
            or _encode_ss58_42(signed.signer) != ev_hotkey
        ):
            continue
        found.append(
            ObservedGammaSpend(
                extrinsic_id=f"{block}-{idx}",
                block=block,
                extrinsic_idx=idx,
                block_hash=normalized_bhash,
                extrinsic_hash=signed.extrinsic_hash,
                netuid=ev_netuid,
                hotkey=ev_hotkey,
                service=ev_service,
                amount_units=ev_amount,
            )
        )
    return tuple(found)


__all__ = [
    "DEFAULT_GAMMA_FEE_UNITS",
    "GAMMA_SERVICE_BY_NETUID",
    "GAMMA_TRANSACTION_VERSION",
    "GAMMA_UNITS_PER_GAMMA",
    "MIN_GAMMA_RUNTIME_SPEC_VERSION",
    "SPEND_GAMMA_CALL_PREFIX",
    "ObservedGammaSpend",
    "SignedSpendGamma",
    "extract_block_gamma_spends",
    "parse_signed_spend_gamma",
]
