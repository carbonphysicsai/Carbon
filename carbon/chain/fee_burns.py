"""Genesis- and finality-pinned reader & indexer (`carbon.chain.fee_burns`) for submission fee burns.

A miner pays an official submission fee directly on-chain in one atomic extrinsic:

    Utility.batch_all([
        SubtensorModule.add_stake_burn(
            hotkey=miner_hotkey_ss58,
            netuid=context.netuid,
            amount=fee_rao,
            limit=limit_price_rao,   # None or fill-or-kill price cap
        ),
        System.remark_with_event(
            remark=b"carbon.fee.v2|<netuid>|<challenge_id>|<receiver_ss58>|<miner_hotkey_ss58>"
        ),
    ])

Subtensor executes ``do_add_stake``/``do_add_stake_limit`` (``allow_partial=False``)
and ``do_burn_alpha`` inside one ``with_transaction`` rollback guard, emitting
``SubtensorModule.AddStakeBurn {netuid, hotkey, amount, alpha}`` while
``frame_system`` emits ``System.Remarked {sender, hash: blake2b_256(remark)}``.
Carbon never holds keys, custodies TAO/Alpha, or runs a buyback keeper.

Security invariants:
- Only **finalized** blocks on the pinned ``ChainContext.genesis_hash`` are read,
  with ``block_hash(0)`` and ``block_hash(block)`` verified before and after reading
  ``System.Events`` so a split RPC provider cannot spoof finality or chain identity.
- ``SubtensorModule.AddStakeBurn`` is decoded from named fields only
  (``{netuid, hotkey, amount, alpha}``) so positional field reordering can never
  swap ``amount`` and ``alpha``.
- Any extrinsic lacking ``System.ExtrinsicSuccess`` or carrying
  ``System.ExtrinsicFailed``, ``Utility.BatchInterrupted``, ``Utility.ItemFailed``,
  or failed ``Proxy.ProxyExecuted`` is rejected unconditionally.
- Exactly one ``SubtensorModule.AddStakeBurn`` on ``context.netuid`` and one
  ``System.Remarked`` must appear in the extrinsic, eliminating multi-call ambiguity.
- Every RPC call is bounded by an explicit ``asyncio.wait_for`` deadline and
  non-blocking executor shutdown so a hung WebSocket never wedges request locks
  or backfill semaphores.
- No scoring, KOTH, Crown, bank, or weight module may import this module
  (enforced by ``tests/invariants/test_submission_fee_unreachable.py``).
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import hashlib
import os
import re
import stat
import threading
import time
from collections.abc import Sequence
from contextlib import aclosing
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from urllib.parse import urlsplit

from .gamma_spends import (
    GAMMA_SERVICE_BY_NETUID,
    GAMMA_TRANSACTION_VERSION,
    MIN_GAMMA_RUNTIME_SPEC_VERSION,
    ObservedGammaSpend,
    extract_block_gamma_spends,
)
from .models import ChainContext, ChainFailure, FailureCode, hash256, identifier, uint
from .sdk import SDK_VERSION

try:
    import fcntl as _fcntl
except ImportError:  # pragma: no cover - native Windows fallback (`N5`)
    _fcntl = None  # type: ignore[assignment]

try:
    import msvcrt as _msvcrt
except ImportError:  # pragma: no cover - POSIX
    _msvcrt = None  # type: ignore[assignment]

REMARK_VERSION = "carbon.fee.v2"
EXTRINSIC_ID = re.compile(r"([0-9]{1,12})-([0-9]{1,6})\Z", re.ASCII)
_CHALLENGE_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}\Z", re.ASCII)
_SS58 = re.compile(r"[1-9A-HJ-NP-Za-km-z]{46,48}\Z", re.ASCII)
_HEX32 = re.compile(r"0x[0-9a-f]{64}\Z", re.ASCII)

#: Default lookback ceiling (~3 days at 12s blocks) for on-demand finalized catch-up.
DEFAULT_MAX_LOOKBACK_BLOCKS = 21_600
#: Maximum concurrent single-block backfill RPC calls across all request threads.
MAX_CONCURRENT_BACKFILLS = 2
#: Per-RPC operation timeout so hung sockets fail closed (503) without wedging locks.
DEFAULT_RPC_TIMEOUT_S = 15.0
#: Minimum Subtensor runtime spec_version carrying `SubtensorModule.add_stake_burn`
#: (aligned with `carbon_miner_signer.fee_burn.DEFAULT_RECORD`, spec >= 497).
MIN_RUNTIME_SPEC_VERSION = 497

DEFAULT_ARCHIVE_ENDPOINTS: dict[str, tuple[str, ...]] = {
    "finney": ("wss://archive.chain.opentensor.ai:443",),
    "testnet": ("wss://test.finney.opentensor.ai:443",),
}
#: An operator's keyed archive endpoints (fee review finding 7, infra 16615): a root-only file on the door host, one
#: ``wss://`` URL a line, named by path in ``receiver.json``; its URLs may carry a provider key, so they are never
#: logged, rowed or journaled (`archive_endpoints_from_file`, `endpoint_host`).
ARCHIVE_FILE_MAX_BYTES = 4096
ARCHIVE_FILE_MAX_ENDPOINTS = 8


def archive_endpoints_from_file(path) -> tuple[str, ...]:
    """The keyed archive endpoints in the operator file at ``path``: an absolute regular file (no symlink) owned by
    this process's user with no group or other access, at most `ARCHIVE_FILE_MAX_BYTES`, ASCII; one ``wss://`` URL a
    line (blank and ``#`` lines skipped), no whitespace inside, at most `ARCHIVE_FILE_MAX_ENDPOINTS`, none repeated.
    Anything else refuses ``ValueError("fee_archive_endpoints_file_invalid")``; the message never holds file text.
    """
    refused = ValueError("fee_archive_endpoints_file_invalid")
    target = Path(path)
    if not target.is_absolute():
        raise refused
    try:
        fd = os.open(target, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        raise refused from None
    try:
        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_mode & 0o077
            or (hasattr(os, "geteuid") and info.st_uid != os.geteuid())
            or info.st_size > ARCHIVE_FILE_MAX_BYTES
        ):
            raise refused
        raw = os.read(fd, ARCHIVE_FILE_MAX_BYTES + 1)
    finally:
        os.close(fd)
    if len(raw) > ARCHIVE_FILE_MAX_BYTES:
        raise refused
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        raise refused from None
    found: list[str] = []
    for line in text.splitlines():
        entry = line.strip()
        if not entry or entry.startswith("#"):
            continue
        if (
            not entry.startswith("wss://")
            or any(ch.isspace() for ch in entry)
            or entry in found
        ):
            raise refused
        found.append(entry)
    if not found or len(found) > ARCHIVE_FILE_MAX_ENDPOINTS:
        raise refused
    return tuple(found)


def door_archive_endpoints(network, configured, file_path) -> tuple[str, ...]:
    """A door's archive endpoints, in order: ``configured`` (``receiver.json`` ``submission_fee_archive_endpoints``),
    else the network's registered `DEFAULT_ARCHIVE_ENDPOINTS`; then each keyed endpoint of the operator file at
    ``file_path`` (`archive_endpoints_from_file`) not already listed. An empty list on finney refuses
    ``fee_archive_endpoints_empty_on_finney``: a mainnet fee door always has an archive to read past
    pruning."""
    listed = (
        list(DEFAULT_ARCHIVE_ENDPOINTS.get(network, ()))
        if configured is None
        else list(configured)
    )
    if file_path is not None:
        for keyed in archive_endpoints_from_file(file_path):
            if keyed not in listed:
                listed.append(keyed)
    if network == "finney" and not listed:
        raise ValueError("fee_archive_endpoints_empty_on_finney")
    return tuple(listed)


def fee_reader_context(context: ChainContext, primary: object) -> ChainContext:
    """The chain context a door's fee reader dials FIRST (owner FEE-READER-PRIMARY-OWN-NODE-ARCHIVE-FALLBACK, 7 Dec
    2026): ``context`` unchanged when ``primary`` is None (``receiver.json`` ``submission_fee_primary_endpoint``
    absent), else the same context on ``primary``, which must be the host's own node (`networks.own_node`: a loopback
    ``ws``/``wss`` URL with a port), else ``ValueError("fee_primary_endpoint_not_own_node")``. Only the endpoint moves:
    the network, genesis (checked at every connect) and netuid stay the door's, and the archive list
    (`door_archive_endpoints`) stays the fallback for state the own node has pruned."""
    if primary is None:
        return context
    from dataclasses import replace

    from .networks import own_node

    if not own_node(primary):
        raise ValueError("fee_primary_endpoint_not_own_node")
    return replace(context, endpoint=primary)


#: A ws/wss URL runs to the next whitespace or quote (review-c 17139 (a): a key holding a comma, bracket or brace
#: must not leave its tail behind; a closing bracket swallowed into the token is lost with it, never shown).
_ENDPOINT_URL = re.compile(r"wss?://[^\s'\"]+", re.IGNORECASE)


def redact_endpoints(text: str) -> str:
    """``text`` with every ``ws``/``wss`` URL in it cut to its scheme and host (`endpoint_host`): an SDK or socket
    error often quotes the URL it dialled, whose path or query may hold a provider key (review-c
    17090)."""
    return _ENDPOINT_URL.sub(
        lambda match: match.group(0).split("://", 1)[0]
        + "://"
        + endpoint_host(match.group(0)),
        text,
    )


def endpoint_host(endpoint: str) -> str:
    """The host name of ``endpoint`` alone, for a log line (never its path or query, where a provider key may sit)."""
    try:
        return urlsplit(endpoint).hostname or "unparsed"
    except ValueError:
        return "unparsed"


_B58_ALPHABET = b"123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_B58_INDEX = {chr(b): idx for idx, b in enumerate(_B58_ALPHABET)}
_VERIFIED_RUNTIME_GUARD = threading.Lock()
_VERIFIED_RUNTIMES: set[tuple[str, int]] = set()


class FeeBurnUnavailable(RuntimeError):
    """Chain RPC or finality read failed: validator-side infrastructure, never a
    candidate refusal or a spent burn."""


class FeeBurnNotFinalized(ValueError):
    """The named block is ahead of the validator's observed finalized head."""


@dataclass(frozen=True, slots=True)
class ObservedFeeBurn:
    """One verified atomic buyback-and-burn extrinsic in a finalized block.

    Note: ``payer`` records the ``System.Remarked`` origin account for audit
    visibility only; Carbon never sends on-chain refunds and never uses ``payer``
    as an authorization identity (authorization binds ``hotkey`` + ``remark_hash``).
    """

    extrinsic_id: str
    block: int
    extrinsic_idx: int
    block_hash: str
    netuid: int
    hotkey: str
    payer: str
    amount_rao: int
    alpha_burned_rao: int
    remark_hash: str

    def __post_init__(self) -> None:
        parsed = parse_extrinsic_id(self.extrinsic_id)
        if parsed != (self.block, self.extrinsic_idx):
            raise ValueError("extrinsic_id does not match (block, extrinsic_idx)")
        uint(self.block)
        uint(self.extrinsic_idx)
        hash256(self.block_hash)
        if type(self.netuid) is not int or not 0 <= self.netuid <= 65535:
            raise ValueError("invalid netuid")
        identifier(self.hotkey)
        identifier(self.payer)
        if type(self.amount_rao) is not int or self.amount_rao <= 0:
            raise ValueError("amount_rao must be positive")
        if type(self.alpha_burned_rao) is not int or self.alpha_burned_rao <= 0:
            raise ValueError("alpha_burned_rao must be positive")
        hash256(self.remark_hash)


def _encode_ss58_42(pubkey: bytes) -> str:
    """Pure-stdlib Substrate SS58 (network prefix 42) encoder for a 32-byte AccountId."""
    payload = b"\x2a" + pubkey
    checksum = hashlib.blake2b(b"SS58PRE" + payload, digest_size=64).digest()[:2]
    data = payload + checksum
    num = int.from_bytes(data, "big")
    chars = bytearray()
    while num > 0:
        num, rem = divmod(num, 58)
        chars.append(_B58_ALPHABET[rem])
    chars.reverse()
    leading_zeros = len(data) - len(data.lstrip(b"\x00"))
    return (b"1" * leading_zeros + bytes(chars)).decode("ascii")


def _decode_ss58_42(address: object) -> bytes | None:
    """Decode and verify a Substrate SS58 (prefix 42) address, or return None."""
    if type(address) is not str or _SS58.fullmatch(address) is None:
        return None
    num = 0
    for ch in address:
        idx = _B58_INDEX.get(ch)
        if idx is None:
            return None
        num = num * 58 + idx
    leading_zeros = len(address) - len(address.lstrip("1"))
    body = num.to_bytes((num.bit_length() + 7) // 8, "big") if num else b""
    raw = b"\x00" * leading_zeros + body
    if len(raw) != 35 or raw[0] != 42:
        return None
    pubkey, checksum = raw[1:33], raw[33:35]
    expected = hashlib.blake2b(b"SS58PRE" + raw[:33], digest_size=64).digest()[:2]
    if checksum != expected:
        return None
    return pubkey


def parse_extrinsic_id(value: object) -> tuple[int, int] | None:
    """Parse ``"<block>-<extrinsic_idx>"`` into ``(block, extrinsic_idx)``, or None."""
    if type(value) is not str:
        return None
    match = EXTRINSIC_ID.fullmatch(value)
    if match is None:
        return None
    block_s, idx_s = match.groups()
    if (len(block_s) > 1 and block_s.startswith("0")) or (
        len(idx_s) > 1 and idx_s.startswith("0")
    ):
        return None
    return int(block_s), int(idx_s)


def fee_remark(netuid: int, challenge_id: str, receiver: str, hotkey: str) -> bytes:
    """Canonical ASCII v2 remark bytes bound inside ``Utility.batch_all``.

    Binds ``(netuid, challenge_id, receiver, hotkey)`` while keeping Challenge
    ``version`` out of the remark so an unspent burn carries cleanly across a
    version flip on the same validator receiver while remaining unreplayable
    across different validator hosts.
    """
    if type(netuid) is not int or isinstance(netuid, bool) or not 0 <= netuid <= 65535:
        raise ValueError("invalid netuid")
    if type(challenge_id) is not str or _CHALLENGE_ID.fullmatch(challenge_id) is None:
        raise ValueError("invalid challenge_id")
    if _decode_ss58_42(receiver) is None:
        raise ValueError("invalid receiver ss58")
    if _decode_ss58_42(hotkey) is None:
        raise ValueError("invalid hotkey ss58")
    return f"{REMARK_VERSION}|{netuid}|{challenge_id}|{receiver}|{hotkey}".encode(
        "ascii"
    )


def fee_remark_hash(netuid: int, challenge_id: str, receiver: str, hotkey: str) -> str:
    """Substrate ``System.Remarked`` 32-byte BLAKE2b-256 digest (``0x<64 hex>``)."""
    raw = fee_remark(netuid, challenge_id, receiver, hotkey)
    return "0x" + hashlib.blake2b(raw, digest_size=32).hexdigest()


def parse_fee_remark(raw: object) -> dict[str, object] | None:
    """Parse canonical ``carbon.fee.v2|<netuid>|<challenge_id>|<receiver>|<hotkey>``."""
    if isinstance(raw, (bytes, bytearray)):
        try:
            text = bytes(raw).decode("ascii")
        except UnicodeDecodeError:
            return None
    elif type(raw) is str:
        if raw.startswith("0x"):
            try:
                text = bytes.fromhex(raw[2:]).decode("ascii")
            except (ValueError, UnicodeDecodeError):
                return None
        else:
            text = raw
    else:
        return None
    parts = text.split("|")
    if len(parts) != 5 or parts[0] != REMARK_VERSION:
        return None
    netuid_s, challenge_id, receiver, hotkey = parts[1], parts[2], parts[3], parts[4]
    if not netuid_s.isdigit() or (len(netuid_s) > 1 and netuid_s.startswith("0")):
        return None
    netuid = int(netuid_s)
    if (
        not 0 <= netuid <= 65535
        or _CHALLENGE_ID.fullmatch(challenge_id) is None
        or _decode_ss58_42(receiver) is None
        or _decode_ss58_42(hotkey) is None
    ):
        return None
    return {
        "netuid": netuid,
        "challenge_id": challenge_id,
        "receiver": receiver,
        "hotkey": hotkey,
    }


def _get(mapping: object, *keys: str) -> object:
    if isinstance(mapping, dict):
        for key in keys:
            if key in mapping:
                return mapping[key]
    return None


def _rao_int(value: object) -> int | None:
    if type(value) is int and not isinstance(value, bool) and value >= 0:
        return value
    if not isinstance(value, bool) and hasattr(value, "rao"):
        rao = getattr(value, "rao", None)
        if type(rao) is int and not isinstance(rao, bool) and rao >= 0:
            return rao
    return None


def _account_ss58(raw: object) -> str | None:
    if isinstance(raw, (list, tuple)) and len(raw) == 1:
        raw = raw[0]
    if type(raw) is str:
        if _decode_ss58_42(raw) is not None:
            return raw
        if _HEX32.fullmatch(raw.lower()) is not None:
            encoded = _encode_ss58_42(bytes.fromhex(raw[2:]))
            return encoded if _decode_ss58_42(encoded) is not None else None
    elif (isinstance(raw, (bytes, bytearray)) and len(raw) == 32) or (
        isinstance(raw, (list, tuple))
        and len(raw) == 32
        and all(
            type(b) is int and not isinstance(b, bool) and 0 <= b <= 255 for b in raw
        )
    ):
        encoded = _encode_ss58_42(bytes(raw))
        return encoded if _decode_ss58_42(encoded) is not None else None
    return None


def _hash_hex(raw: object) -> str | None:
    if isinstance(raw, (list, tuple)) and len(raw) == 1:
        raw = raw[0]
    if type(raw) is str:
        candidate = raw.lower() if raw.startswith("0x") else "0x" + raw.lower()
        return candidate if _HEX32.fullmatch(candidate) is not None else None
    if isinstance(raw, (bytes, bytearray)) and len(raw) == 32:
        return "0x" + bytes(raw).hex()
    if (
        isinstance(raw, (list, tuple))
        and len(raw) == 32
        and all(
            type(b) is int and not isinstance(b, bool) and 0 <= b <= 255 for b in raw
        )
    ):
        return "0x" + bytes(raw).hex()
    return None


def _extrinsic_index(record: object) -> int | None:
    if not isinstance(record, dict):
        return None
    idx = record.get("extrinsic_idx")
    if idx is None:
        phase = record.get("phase")
        if isinstance(phase, dict):
            idx = phase.get("ApplyExtrinsic")
    return idx if type(idx) is int and not isinstance(idx, bool) and idx >= 0 else None


def _decode_add_stake_burn(attrs: object) -> tuple[int, str, int, int] | None:
    """Decode ``SubtensorModule.AddStakeBurn`` from named dict attributes ONLY.

    Verified against live Subtensor runtime 497 (Testnet #8,536,949-6):
    ``{"netuid": u16, "hotkey": AccountId32, "amount": u64, "alpha": u64}``.
    Positional list/tuple decoding is intentionally forbidden so a future field
    reordering can never swap ``amount`` and ``alpha`` fail-open.
    """
    if not isinstance(attrs, dict):
        return None
    netuid = attrs.get("netuid")
    hotkey = _account_ss58(attrs.get("hotkey"))
    amount = _rao_int(attrs.get("amount"))
    alpha = _rao_int(attrs.get("alpha"))
    if (
        type(netuid) is not int
        or isinstance(netuid, bool)
        or not 0 <= netuid <= 65535
        or hotkey is None
        or amount is None
        or amount <= 0
        or alpha is None
        or alpha <= 0
    ):
        return None
    return netuid, hotkey, amount, alpha


def _decode_remarked(attrs: object) -> tuple[str, str] | None:
    if isinstance(attrs, dict):
        sender = _account_ss58(_get(attrs, "sender", "who", "account"))
        digest = _hash_hex(_get(attrs, "hash", "remark_hash"))
    elif isinstance(attrs, (list, tuple)) and len(attrs) == 2:
        sender = _account_ss58(attrs[0])
        digest = _hash_hex(attrs[1])
    else:
        return None
    if sender is None or digest is None:
        return None
    return sender, digest


def _proxy_failed(attrs: object) -> bool:
    if isinstance(attrs, dict):
        result = _get(attrs, "result")
    elif isinstance(attrs, (list, tuple)) and len(attrs) == 1:
        result = attrs[0]
    else:
        return True
    if isinstance(result, dict):
        return (
            "Err" in result
            or "err" in result
            or ("Ok" not in result and "ok" not in result)
        )
    if type(result) is str:
        return result.lower() != "ok"
    return False


def extract_block_fee_burns(
    records: object,
    *,
    block: int,
    block_hash: str,
    netuid: int,
) -> tuple[ObservedFeeBurn, ...]:
    """Extract all valid atomic ``AddStakeBurn`` + ``Remarked`` extrinsics in ``block``."""
    uint(block)
    normalized_bhash = hash256(block_hash)
    if type(netuid) is not int or isinstance(netuid, bool) or not 0 <= netuid <= 65535:
        raise ValueError("invalid netuid")
    if not isinstance(records, list):
        raise FeeBurnUnavailable("fee_events_malformed")

    grouped: dict[int, list[dict]] = {}
    for record in records:
        idx = _extrinsic_index(record)
        if idx is not None:
            grouped.setdefault(idx, []).append(record)

    found: list[ObservedFeeBurn] = []
    for idx in sorted(grouped):
        succeeded = False
        aborted = False
        burns: list[tuple[int, str, int, int]] = []
        remarks: list[tuple[str, str]] = []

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
            elif module == "SubtensorModule" and name == "AddStakeBurn":
                decoded_burn = _decode_add_stake_burn(attrs)
                if decoded_burn is None:
                    aborted = True
                elif decoded_burn[0] == netuid:
                    burns.append(decoded_burn)
                else:
                    aborted = True
            elif module == "System" and name == "Remarked":
                decoded_remark = _decode_remarked(attrs)
                if decoded_remark is None:
                    aborted = True
                else:
                    remarks.append(decoded_remark)

        if not succeeded or aborted or len(burns) != 1 or len(remarks) != 1:
            continue

        burn_netuid, hotkey, amount_rao, alpha_rao = burns[0]
        payer, remark_digest = remarks[0]
        found.append(
            ObservedFeeBurn(
                extrinsic_id=f"{block}-{idx}",
                block=block,
                extrinsic_idx=idx,
                block_hash=normalized_bhash,
                netuid=burn_netuid,
                hotkey=hotkey,
                payer=payer,
                amount_rao=amount_rao,
                alpha_burned_rao=alpha_rao,
                remark_hash=remark_digest,
            )
        )
    return tuple(found)


@contextlib.contextmanager
def exclusive_file_lock(lock_path: Path, *, blocking: bool = True):
    """Cross-process exclusive file lock (`fcntl.flock` on POSIX, `msvcrt` on Windows)."""
    lock_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
    locked = False
    try:
        if _fcntl is not None:
            flags = _fcntl.LOCK_EX | (0 if blocking else _fcntl.LOCK_NB)
            _fcntl.flock(fd, flags)
            locked = True
        elif _msvcrt is not None:  # pragma: no cover - Windows fallback
            os.lseek(fd, 0, os.SEEK_SET)
            if os.fstat(fd).st_size == 0:
                os.write(fd, b"\0")
                os.lseek(fd, 0, os.SEEK_SET)
            mode = _msvcrt.LK_LOCK if blocking else _msvcrt.LK_NBLCK
            try:
                _msvcrt.locking(fd, mode, 1)
            except OSError as exc:
                raise BlockingIOError("file lock busy") from exc
            locked = True
        yield fd
    finally:
        if locked:
            with contextlib.suppress(OSError):
                if _fcntl is not None:
                    _fcntl.flock(fd, _fcntl.LOCK_UN)
                elif _msvcrt is not None:  # pragma: no cover
                    os.lseek(fd, 0, os.SEEK_SET)
                    _msvcrt.locking(fd, _msvcrt.LK_UNLCK, 1)
        os.close(fd)


async def _verify_runtime_once(substrate, endpoint: str) -> None:
    """Verify runtime spec_version and SDK call descriptors once per (endpoint, substrate_cls)."""
    from bittensor._generated import calls

    if not hasattr(calls, "SubtensorModule") or not hasattr(
        calls.SubtensorModule, "add_stake_burn"
    ):
        raise ChainFailure(FailureCode.UNSUPPORTED)
    spec_attr = getattr(substrate, "spec_version", None)
    if type(spec_attr) is int:
        if spec_attr < MIN_RUNTIME_SPEC_VERSION:
            raise ChainFailure(FailureCode.UNSUPPORTED)
        with _VERIFIED_RUNTIME_GUARD:
            _VERIFIED_RUNTIMES.add((endpoint, spec_attr))
        return
    with _VERIFIED_RUNTIME_GUARD:
        if any(
            ep == endpoint and sp >= MIN_RUNTIME_SPEC_VERSION
            for ep, sp in _VERIFIED_RUNTIMES
        ):
            return
    spec_val = None
    if callable(spec_attr):
        maybe = spec_attr()
        spec_val = await maybe if asyncio.iscoroutine(maybe) else maybe
    if spec_val is not None:
        if type(spec_val) is not int or spec_val < MIN_RUNTIME_SPEC_VERSION:
            raise ChainFailure(FailureCode.UNSUPPORTED)
        with _VERIFIED_RUNTIME_GUARD:
            _VERIFIED_RUNTIMES.add((endpoint, spec_val))


def _resolve_archive_endpoints(
    context: ChainContext, archive_endpoints: Sequence[str] | None
) -> list[str]:
    if archive_endpoints is None:
        return list(DEFAULT_ARCHIVE_ENDPOINTS.get(context.network, ()))
    if isinstance(archive_endpoints, (str, bytes, bytearray)) or not isinstance(
        archive_endpoints, (list, tuple)
    ):
        raise TypeError(
            "archive_endpoints must be a list or tuple of ws/wss URLs, not a scalar/string"
        )
    resolved: list[str] = []
    for ep in archive_endpoints:
        if type(ep) is not str or not ep.strip():
            raise ValueError("archive_endpoints entries must be non-empty strings")
        cleaned = ep.strip()
        if not cleaned.startswith(("wss://", "ws://")):
            raise ValueError(
                f"archive endpoint must start with ws:// or wss://: {ep!r}"
            )
        resolved.append(cleaned)
    return resolved


def _substrate(bt, context: ChainContext, archive_endpoints):
    """The one RPC client of every fee read: the bound endpoint first, then the archive list IN ORDER as its fallback
    (fee review finding 7: a public entrypoint outage or a stall past its pruning reads on, never a 409 loop), and the
    same list for pruned state. The genesis check after connect binds whichever endpoint
    answered."""
    archive = _resolve_archive_endpoints(context, archive_endpoints)
    return bt.RpcSubstrate(
        context.endpoint,
        fallback_endpoints=list(archive),
        archive_endpoints=archive,
        retry_forever=False,
    )


async def _close_quietly(obj) -> None:
    with contextlib.suppress(Exception):
        await asyncio.wait_for(obj.close(), timeout=3.0)


async def _fetch_finalized_head(
    context: ChainContext,
    *,
    archive_endpoints: tuple[str, ...] = (),
) -> int:
    if version("bittensor") != SDK_VERSION:
        raise ChainFailure(FailureCode.UNSUPPORTED)
    import bittensor as bt

    substrate = _substrate(bt, context, archive_endpoints)
    client = bt.Client(context.endpoint, substrate=substrate)
    try:
        await substrate.connect()
        if hash256(await substrate.block_hash(0)) != context.genesis_hash:
            raise ChainFailure(FailureCode.IDENTITY)
        await _verify_runtime_once(substrate, context.endpoint)
        async with aclosing(client.blocks(finalized=True)) as headers:
            header = await anext(headers)
        return uint(header.number)
    finally:
        await _close_quietly(client)


async def _fetch_finalized_block_events(
    context: ChainContext,
    block: int,
    *,
    archive_endpoints: tuple[str, ...] = (),
) -> tuple[int, str, list]:
    """Return ``(finalized_head, block_hash, events)`` at finalized ``block``."""
    uint(block)
    if version("bittensor") != SDK_VERSION:
        raise ChainFailure(FailureCode.UNSUPPORTED)
    import bittensor as bt

    substrate = _substrate(bt, context, archive_endpoints)
    client = bt.Client(context.endpoint, substrate=substrate)
    try:
        await substrate.connect()
        genesis = hash256(await substrate.block_hash(0))
        if genesis != context.genesis_hash:
            raise ChainFailure(FailureCode.IDENTITY)
        await _verify_runtime_once(substrate, context.endpoint)
        async with aclosing(client.blocks(finalized=True)) as headers:
            header = await anext(headers)
        finalized_head = uint(header.number)
        if block > finalized_head:
            raise FeeBurnNotFinalized(f"block {block} > finalized {finalized_head}")
        raw_bhash = await substrate.block_hash(block)
        if raw_bhash is None:
            raise ChainFailure(FailureCode.UNAVAILABLE)
        bhash = hash256(raw_bhash)
        events = await substrate.events(bhash)
        if events is None:
            # Pruned non-archive state must fail closed (503), never look empty.
            raise ChainFailure(FailureCode.UNAVAILABLE)
        if (
            hash256(await substrate.block_hash(block)) != bhash
            or hash256(await substrate.block_hash(0)) != genesis
        ):
            raise ChainFailure(FailureCode.IDENTITY)
        if not isinstance(events, list):
            raise ChainFailure(FailureCode.MALFORMED)
        return finalized_head, bhash, events
    finally:
        await _close_quietly(client)


async def _fetch_finalized_range_events(
    context: ChainContext,
    start_block: int,
    end_block: int,
    *,
    archive_endpoints: tuple[str, ...] = (),
) -> tuple[int, dict[int, tuple[str, list]]]:
    """Fetch finalized ``(block_hash, events)`` across ``[start_block, min(end_block, head)]``
    over a single WebSocket session so mortal-era reconciliation never opens 128 sockets.
    """
    uint(start_block)
    uint(end_block)
    if version("bittensor") != SDK_VERSION:
        raise ChainFailure(FailureCode.UNSUPPORTED)
    import bittensor as bt

    substrate = _substrate(bt, context, archive_endpoints)
    client = bt.Client(context.endpoint, substrate=substrate)
    try:
        await substrate.connect()
        genesis = hash256(await substrate.block_hash(0))
        if genesis != context.genesis_hash:
            raise ChainFailure(FailureCode.IDENTITY)
        await _verify_runtime_once(substrate, context.endpoint)
        async with aclosing(client.blocks(finalized=True)) as headers:
            header = await anext(headers)
        finalized_head = uint(header.number)
        upper = min(end_block, finalized_head)
        results: dict[int, tuple[str, list]] = {}
        for blk in range(start_block, upper + 1):
            raw_bhash = await substrate.block_hash(blk)
            if raw_bhash is None:
                raise ChainFailure(FailureCode.UNAVAILABLE)
            bhash = hash256(raw_bhash)
            events = await substrate.events(bhash)
            if events is None:
                raise ChainFailure(FailureCode.UNAVAILABLE)
            if not isinstance(events, list):
                raise ChainFailure(FailureCode.MALFORMED)
            results[blk] = (bhash, events)
        if hash256(await substrate.block_hash(0)) != genesis:
            raise ChainFailure(FailureCode.IDENTITY)
        if upper >= start_block:
            last_bhash = results[upper][0]
            if hash256(await substrate.block_hash(upper)) != last_bhash:
                raise ChainFailure(FailureCode.IDENTITY)
        return finalized_head, results
    finally:
        await _close_quietly(client)


async def _verify_gamma_runtime(substrate) -> None:
    """The Gamma reader parses signed extrinsics by the extension layout of transaction version 3 and reads
    ``spend_gamma`` at call 168 from spec 600 (`gamma_spends`): any other runtime fails closed (``UNSUPPORTED``),
    never a guessed parse."""
    version_info = await substrate.raw.rpc_request("state_getRuntimeVersion", [])
    if (
        not isinstance(version_info, dict)
        or type(version_info.get("specVersion")) is not int
        or version_info["specVersion"] < MIN_GAMMA_RUNTIME_SPEC_VERSION
        or version_info.get("transactionVersion") != GAMMA_TRANSACTION_VERSION
    ):
        raise ChainFailure(FailureCode.UNSUPPORTED)


async def _fetch_finalized_gamma_range(
    context: ChainContext,
    start_block: int,
    end_block: int,
    *,
    archive_endpoints: tuple[str, ...] = (),
) -> tuple[int, dict[int, tuple[str, list, list]]]:
    """Finalized ``(block_hash, events, raw extrinsic hex list)`` across ``[start_block, min(end_block, head)]``
    over one connection, with the same genesis and block-hash re-read checks as `_fetch_finalized_range_events`.
    """
    uint(start_block)
    uint(end_block)
    if version("bittensor") != SDK_VERSION:
        raise ChainFailure(FailureCode.UNSUPPORTED)
    import bittensor as bt

    substrate = _substrate(bt, context, archive_endpoints)
    client = bt.Client(context.endpoint, substrate=substrate)
    try:
        await substrate.connect()
        genesis = hash256(await substrate.block_hash(0))
        if genesis != context.genesis_hash:
            raise ChainFailure(FailureCode.IDENTITY)
        await _verify_gamma_runtime(substrate)
        async with aclosing(client.blocks(finalized=True)) as headers:
            header = await anext(headers)
        finalized_head = uint(header.number)
        upper = min(end_block, finalized_head)
        results: dict[int, tuple[str, list, list]] = {}
        for blk in range(start_block, upper + 1):
            raw_bhash = await substrate.block_hash(blk)
            if raw_bhash is None:
                raise ChainFailure(FailureCode.UNAVAILABLE)
            bhash = hash256(raw_bhash)
            events = await substrate.events(bhash)
            body = await substrate.raw.rpc_request("chain_getBlock", [bhash])
            if events is None or body is None:
                raise ChainFailure(FailureCode.UNAVAILABLE)
            extrinsics = (
                body.get("block", {}).get("extrinsics")
                if isinstance(body, dict) and isinstance(body.get("block"), dict)
                else None
            )
            if not isinstance(events, list) or not isinstance(extrinsics, list):
                raise ChainFailure(FailureCode.MALFORMED)
            results[blk] = (bhash, events, extrinsics)
        if hash256(await substrate.block_hash(0)) != genesis:
            raise ChainFailure(FailureCode.IDENTITY)
        for blk, (bhash, _events, _xts) in results.items():
            if hash256(await substrate.block_hash(blk)) != bhash:
                raise ChainFailure(FailureCode.IDENTITY)
        return finalized_head, results
    finally:
        await _close_quietly(client)


def _storage_value(raw: object) -> object:
    """A storage read's plain value (an SDK wrapper's ``.value`` when it has one)."""
    return getattr(raw, "value", raw)


async def _fetch_gamma_chain_facts(
    context: ChainContext,
    *,
    hotkey: str | None,
    archive_endpoints: tuple[str, ...] = (),
) -> dict[str, object]:
    """Advisory Gamma reads at the finalized head: ``SubnetGammaEnabled(netuid)``, ``Services(netuid, service)`` and,
    for ``hotkey``, ``GammaDeposits(netuid, hotkey).balance`` (the spendable deposit; ``GammaBalances`` is keyed by
    COLDKEY and is not spendable by ``spend_gamma``). Never a payment decision."""
    if version("bittensor") != SDK_VERSION:
        raise ChainFailure(FailureCode.UNSUPPORTED)
    service = GAMMA_SERVICE_BY_NETUID.get(context.netuid)
    if service is None:
        raise ChainFailure(FailureCode.UNSUPPORTED)
    import bittensor as bt

    substrate = _substrate(bt, context, archive_endpoints)
    try:
        await substrate.connect()
        if hash256(await substrate.block_hash(0)) != context.genesis_hash:
            raise ChainFailure(FailureCode.IDENTITY)
        head = await substrate.raw.rpc_request("chain_getFinalizedHead", [])
        bhash = hash256(head)
        enabled = _storage_value(
            await substrate.query(
                "SubtensorModule", "SubnetGammaEnabled", [context.netuid], bhash
            )
        )
        svc = _storage_value(
            await substrate.query(
                "SubtensorModule", "Services", [context.netuid, service], bhash
            )
        )
        out: dict[str, object] = {
            "subnet_gamma_enabled": enabled if type(enabled) is bool else None,
            "service_registered": svc is not None and svc != {} and svc != b"",
            "deposit_units": None,
        }
        if hotkey is not None and _decode_ss58_42(hotkey) is not None:
            dep = _storage_value(
                await substrate.query(
                    "SubtensorModule", "GammaDeposits", [context.netuid, hotkey], bhash
                )
            )
            balance = _rao_int(dep.get("balance")) if isinstance(dep, dict) else None
            out["deposit_units"] = 0 if dep is None else balance
        return out
    finally:
        await _close_quietly(substrate)


def read_gamma_chain_facts(
    context: ChainContext,
    *,
    hotkey: str | None = None,
    archive_endpoints: tuple[str, ...] = (),
    timeout_s: float = 5.0,
) -> dict[str, object]:
    """Synchronous bounded `_fetch_gamma_chain_facts`; any failure raises `FeeBurnUnavailable` (the caller treats
    it as UNREAD)."""
    try:
        return _run_coro_bounded(
            _fetch_gamma_chain_facts(
                context, hotkey=hotkey, archive_endpoints=archive_endpoints
            ),
            timeout_s=timeout_s,
        )
    except ChainFailure as failure:
        raise FeeBurnUnavailable(str(failure)) from None
    except Exception as exc:  # noqa: BLE001 - closed code: the exception TYPE only
        raise FeeBurnUnavailable(
            f"fee_gamma_chain_facts_failed:{type(exc).__name__}"
        ) from None


def _run_coro_bounded(coro, *, timeout_s: float):
    """Run ``coro`` with an ``asyncio.wait_for`` deadline and non-blocking pool exit."""

    async def _wrapped():
        return await asyncio.wait_for(coro, timeout=timeout_s)

    pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    try:
        fut = pool.submit(asyncio.run, _wrapped())
        return fut.result(timeout=timeout_s + 5.0)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


class ChainFeeBurnReader:
    """Synchronous/worker-isolated finalized block reader for submission fee burns."""

    def __init__(
        self,
        context: ChainContext,
        *,
        fetch_block=None,
        fetch_head=None,
        fetch_range=None,
        archive_endpoints: tuple[str, ...] | list[str] | None = None,
        rpc_timeout_s: float = DEFAULT_RPC_TIMEOUT_S,
        fetch_gamma_range=None,
    ) -> None:
        if type(context) is not ChainContext:
            raise TypeError("a ChainContext is required")
        self.context = context
        self.archive_endpoints = tuple(
            _resolve_archive_endpoints(context, archive_endpoints)
        )
        self.rpc_timeout_s = max(1.0, float(rpc_timeout_s))
        self._custom_fetch_block = fetch_block
        self._custom_fetch_head = fetch_head
        self._custom_fetch_range = fetch_range
        self._custom_fetch_gamma_range = fetch_gamma_range

    @property
    def gamma_service(self) -> str | None:
        """The pinned Gamma service of this reader's netuid (`GAMMA_SERVICE_BY_NETUID`), or None: no Gamma rail."""
        return GAMMA_SERVICE_BY_NETUID.get(self.context.netuid)

    @property
    def gamma_readable(self) -> bool:
        """True when this reader can read the Gamma rail: a pinned service, and either the live SDK path (no custom
        fetchers) or an injected Gamma fetcher. A reader built with only custom burn fetchers (a test double) never
        dials the chain for Gamma behind them."""
        if self.gamma_service is None:
            return False
        if self._custom_fetch_gamma_range is not None:
            return True
        return (
            self._custom_fetch_block is None
            and self._custom_fetch_head is None
            and self._custom_fetch_range is None
        )

    def read_gamma_range(
        self, start_block: int, end_block: int
    ) -> tuple[int, dict[int, tuple[ObservedGammaSpend, ...]]]:
        """``(finalized_head, {block: gamma payments})`` across ``[start_block, min(end_block, head)]``: every
        standalone ``spend_gamma`` at the pinned service (`gamma_spends.extract_block_gamma_spends`, any positive
        amount; the door applies its policy amount at claim). No service for this netuid refuses
        ``fee_gamma_rail_unsupported``."""
        service = self.gamma_service
        if service is None:
            raise FeeBurnUnavailable("fee_gamma_rail_unsupported")
        if (
            type(start_block) is not int
            or isinstance(start_block, bool)
            or start_block < 0
            or type(end_block) is not int
            or isinstance(end_block, bool)
            or end_block < start_block
        ):
            raise ValueError("invalid block range")
        span = end_block - start_block + 1
        range_timeout = min(60.0, max(self.rpc_timeout_s, 5.0 + 0.5 * span))
        try:
            coro = (
                self._custom_fetch_gamma_range(self.context, start_block, end_block)
                if self._custom_fetch_gamma_range is not None
                else _fetch_finalized_gamma_range(
                    self.context,
                    start_block,
                    end_block,
                    archive_endpoints=self.archive_endpoints,
                )
            )
            finalized_head, raw_map = _run_coro_bounded(coro, timeout_s=range_timeout)
        except FeeBurnNotFinalized:
            raise
        except ChainFailure as failure:
            raise FeeBurnUnavailable(str(failure)) from None
        except Exception as exc:  # noqa: BLE001 - closed code: the exception TYPE only
            raise FeeBurnUnavailable(
                f"fee_gamma_range_failed:{type(exc).__name__}"
            ) from None
        if type(finalized_head) is not int or isinstance(finalized_head, bool):
            raise FeeBurnUnavailable("fee_gamma_head_malformed")
        decoded: dict[int, tuple[ObservedGammaSpend, ...]] = {}
        for blk, (bhash, events, extrinsics) in raw_map.items():
            if int(blk) > finalized_head:
                raise FeeBurnNotFinalized(f"block {blk} > finalized {finalized_head}")
            decoded[int(blk)] = extract_block_gamma_spends(
                events,
                extrinsics,
                block=int(blk),
                block_hash=bhash,
                netuid=self.context.netuid,
                service=service,
                min_amount_units=1,
            )
        return int(finalized_head), decoded

    def read_gamma_block(
        self, block: int
    ) -> tuple[int, tuple[ObservedGammaSpend, ...]]:
        """``(finalized_head, gamma payments in block)`` for finalized ``block``; an unfinalized block raises
        `FeeBurnNotFinalized`."""
        if type(block) is not int or isinstance(block, bool) or block < 0:
            raise ValueError("block must be a non-negative int")
        head, found = self.read_gamma_range(block, block)
        if block > head or block not in found:
            raise FeeBurnNotFinalized(f"block {block} > finalized {head}")
        return head, found[block]

    def finalized_head(self) -> int:
        try:
            coro = (
                self._custom_fetch_head(self.context)
                if self._custom_fetch_head is not None
                else _fetch_finalized_head(
                    self.context, archive_endpoints=self.archive_endpoints
                )
            )
            head = _run_coro_bounded(coro, timeout_s=self.rpc_timeout_s)
        except ChainFailure as failure:
            raise FeeBurnUnavailable(str(failure)) from None
        except Exception as exc:  # noqa: BLE001 - closed code: the exception TYPE only
            raise FeeBurnUnavailable(
                f"fee_finalized_head_failed:{type(exc).__name__}"
            ) from None
        if type(head) is not int or isinstance(head, bool) or head < 0:
            raise FeeBurnUnavailable("fee_finalized_head_malformed")
        return head

    def read_block(self, block: int) -> tuple[int, tuple[ObservedFeeBurn, ...]]:
        """Return ``(finalized_head, burns_in_block)`` for finalized ``block``."""
        if type(block) is not int or isinstance(block, bool) or block < 0:
            raise ValueError("block must be a non-negative int")
        try:
            coro = (
                self._custom_fetch_block(self.context, block)
                if self._custom_fetch_block is not None
                else _fetch_finalized_block_events(
                    self.context, block, archive_endpoints=self.archive_endpoints
                )
            )
            finalized_head, bhash, events = _run_coro_bounded(
                coro, timeout_s=self.rpc_timeout_s
            )
        except FeeBurnNotFinalized:
            raise
        except ChainFailure as failure:
            raise FeeBurnUnavailable(str(failure)) from None
        except Exception as exc:  # noqa: BLE001 - closed code: the exception TYPE only
            raise FeeBurnUnavailable(
                f"fee_block_events_failed:{type(exc).__name__}"
            ) from None
        if type(finalized_head) is not int or block > finalized_head:
            raise FeeBurnNotFinalized(f"block {block} > finalized {finalized_head}")
        burns = extract_block_fee_burns(
            events,
            block=block,
            block_hash=bhash,
            netuid=self.context.netuid,
        )
        return finalized_head, burns

    def read_blocks_range(
        self, start_block: int, end_block: int
    ) -> tuple[int, dict[int, tuple[ObservedFeeBurn, ...]]]:
        """Return ``(finalized_head, {block: burns})`` across ``[start_block, min(end_block, head)]``."""
        if (
            type(start_block) is not int
            or isinstance(start_block, bool)
            or start_block < 0
            or type(end_block) is not int
            or isinstance(end_block, bool)
            or end_block < start_block
        ):
            raise ValueError("invalid block range")
        if self._custom_fetch_range is None and self._custom_fetch_block is not None:
            head = self.finalized_head()
            upper = min(end_block, head)
            out: dict[int, tuple[ObservedFeeBurn, ...]] = {}
            for blk in range(start_block, upper + 1):
                _, burns = self.read_block(blk)
                out[blk] = burns
            return head, out

        span = end_block - start_block + 1
        range_timeout = min(60.0, max(self.rpc_timeout_s, 5.0 + 0.35 * span))
        try:
            coro = (
                self._custom_fetch_range(self.context, start_block, end_block)
                if self._custom_fetch_range is not None
                else _fetch_finalized_range_events(
                    self.context,
                    start_block,
                    end_block,
                    archive_endpoints=self.archive_endpoints,
                )
            )
            finalized_head, raw_map = _run_coro_bounded(coro, timeout_s=range_timeout)
        except ChainFailure as failure:
            raise FeeBurnUnavailable(str(failure)) from None
        except Exception as exc:  # noqa: BLE001 - closed code: the exception TYPE only
            raise FeeBurnUnavailable(
                f"fee_range_events_failed:{type(exc).__name__}"
            ) from None
        decoded: dict[int, tuple[ObservedFeeBurn, ...]] = {}
        for blk, (bhash, events) in raw_map.items():
            decoded[int(blk)] = extract_block_fee_burns(
                events,
                block=int(blk),
                block_hash=bhash,
                netuid=self.context.netuid,
            )
        return int(finalized_head), decoded


class FinalizedBurnIndexer:
    """Background finalized-block tailer + bounded semaphore-guarded catch-up."""

    def __init__(
        self,
        reader: ChainFeeBurnReader,
        ledger,
        *,
        max_lookback_blocks: int = DEFAULT_MAX_LOOKBACK_BLOCKS,
        max_batch_blocks: int = 32,
        poll_interval_s: float = 12.0,
        log_fn=None,
    ) -> None:
        if type(reader) is not ChainFeeBurnReader:
            raise TypeError("a ChainFeeBurnReader is required")
        if type(max_lookback_blocks) is not int or max_lookback_blocks < 1:
            raise ValueError("max_lookback_blocks must be >= 1")
        self.reader = reader
        self.ledger = ledger
        self.max_lookback_blocks = max_lookback_blocks
        self.max_batch_blocks = max_batch_blocks
        self.poll_interval_s = poll_interval_s
        self._log_fn = log_fn
        self._backfill_slots = threading.BoundedSemaphore(MAX_CONCURRENT_BACKFILLS)
        self._poll_lock = threading.Lock()
        self._lifecycle_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.last_ok_monotonic: float | None = None
        self.consecutive_failures: int = 0
        self.last_error: str | None = None
        #: The Gamma rail's sweep (Dual-Rail): its own cursor, block marker and lease beside the ledger, because a
        #: door on pre-Gamma code shares the ledger and marks blocks indexed for burns only. On when the reader's
        #: netuid has a pinned service and the ledger has the Gamma tables.
        ledger_path = getattr(ledger, "path", None)
        self.gamma_enabled: bool = bool(
            reader.gamma_readable
            and callable(getattr(ledger, "record_gamma_indexed_block", None))
        )
        self._gamma_lease_path: Path | None = (
            None
            if ledger_path is None
            else Path(str(ledger_path)).with_name(
                Path(str(ledger_path)).name + ".gamma-sweep.lock"
            )
        )
        self._gamma_lease_cm = None
        self._gamma_armed_sig: object = ("__init__",)
        self._gamma_armed_cached = False
        self.gamma_sweeping: bool = self._gamma_lease_path is None
        self._gamma_poll_lock = threading.Lock()
        self.gamma_last_error: str | None = None
        self.gamma_consecutive_failures: int = 0

    def update_lookback(self, max_lookback_blocks: int) -> None:
        if type(max_lookback_blocks) is int and max_lookback_blocks >= 1:
            self.max_lookback_blocks = max_lookback_blocks

    def _emit_log(self, event: str, **fields: object) -> None:
        # the one way out of this indexer: every text field is redacted (`redact_endpoints`), so no provider key in
        # an endpoint URL reaches the journal through an exception's text (review-c 17090)
        if callable(self._log_fn):
            with contextlib.suppress(Exception):
                self._log_fn(
                    event,
                    **{
                        key: redact_endpoints(value) if type(value) is str else value
                        for key, value in fields.items()
                    },
                )

    def poll_once(self, *, known_finalized_head: int | None = None) -> int:
        """Advance sequential finalized indexing by up to ``max_batch_blocks``."""
        if not self._poll_lock.acquire(blocking=False):
            return 0
        try:
            head = (
                self.reader.finalized_head()
                if known_finalized_head is None
                else known_finalized_head
            )
            cursor = self.ledger.indexer_cursor()
            if cursor is None:
                self.ledger.advance_indexer_cursor(head)
                self.last_ok_monotonic = time.monotonic()
                self.consecutive_failures = 0
                self.last_error = None
                return 0
            start = max(cursor + 1, head - self.max_lookback_blocks)
            end = min(head, start + self.max_batch_blocks - 1)
            todo = [
                b for b in range(start, end + 1) if not self.ledger.is_block_indexed(b)
            ]
            found, error = self._read_batch(todo) if todo else ({}, None)
            indexed = 0
            for block in range(start, end + 1):
                if not self.ledger.is_block_indexed(block):
                    if block not in found:
                        break  # the first block not read: the blocks before it are kept, as the per-block path did
                    self.ledger.record_indexed_block(block, found[block])
                self.ledger.advance_indexer_cursor(block)
                indexed += 1
            if error is not None:
                raise error
            prune_fn = getattr(self.ledger, "prune_indexed_blocks", None)
            eff_fn = getattr(self.ledger, "effective_prune_lookback", None)
            prune_span = (
                eff_fn(self.max_lookback_blocks)
                if callable(eff_fn)
                else self.max_lookback_blocks
            )
            if callable(prune_fn) and head > 2 * prune_span:
                prune_fn(head - 2 * prune_span)
            self.last_ok_monotonic = time.monotonic()
            self.consecutive_failures = 0
            self.last_error = None
            return indexed
        finally:
            self._poll_lock.release()

    def _read_batch(self, blocks: list[int]):
        """``({block: burns}, error)`` for ``blocks`` (ascending), read over ONE connection (`read_blocks_range`, e2a
        29 Nov: one fresh connection per block, up to a batch a poll, failed against the public endpoint while catching
        up). A range that fails or comes back short falls back to one read per missing block, in order, as before; the
        first block that still cannot be read stops it; ``error`` is that failure (the caller keeps the blocks before
        it and raises it, so a poll is never worse than the per-block path).
        """
        found: dict[int, tuple[ObservedFeeBurn, ...]] = {}
        try:
            _, ranged = self.reader.read_blocks_range(blocks[0], blocks[-1])
            found = {b: ranged[b] for b in blocks if b in ranged}
        except FeeBurnUnavailable as exc:
            self._emit_log("fee_indexer_range_fallback", error=str(exc))
        for block in blocks:
            if block in found:
                continue
            try:
                _, found[block] = self.reader.read_block(block)
            except Exception as exc:  # noqa: BLE001 - the caller raises it
                return found, exc
        return found, None

    def ensure_block(
        self,
        block: int,
        *,
        known_finalized_head: int | None = None,
        min_allowed_block: int = 0,
        max_lookback_blocks: int | None = None,
    ) -> None:
        """Ensure finalized ``block`` has been indexed into ``self.ledger``."""
        if type(block) is not int or isinstance(block, bool) or block < 0:
            raise ValueError("invalid block")
        self.ensure_running()
        effective_lookback = (
            self.max_lookback_blocks
            if max_lookback_blocks is None
            else max(1, int(max_lookback_blocks))
        )
        if block < min_allowed_block:
            return
        if self.ledger.is_block_indexed(block):
            return
        if known_finalized_head is not None and block > known_finalized_head:
            raise FeeBurnNotFinalized(
                f"block {block} > finalized {known_finalized_head}"
            )
        if (
            known_finalized_head is not None
            and known_finalized_head - block > effective_lookback
        ):
            return
        acquired = self._backfill_slots.acquire(timeout=5.0)
        if not acquired:
            raise FeeBurnUnavailable("fee_backfill_busy")
        try:
            if self.ledger.is_block_indexed(block):
                return
            finalized_head, burns = self.reader.read_block(block)
            if finalized_head - block > effective_lookback:
                return
            self.ledger.record_indexed_block(block, burns)
        finally:
            self._backfill_slots.release()

    def poll_gamma_once(self, *, known_finalized_head: int | None = None) -> int:
        """Advance the Gamma rail's own finalized cursor by up to one batch (`read_gamma_range`); the blocks read
        are marked in the Gamma marker only, never in the burn marker."""
        if not self.gamma_enabled or not self._gamma_poll_lock.acquire(blocking=False):
            return 0
        try:
            head = (
                self.reader.finalized_head()
                if known_finalized_head is None
                else known_finalized_head
            )
            cursor = self.ledger.gamma_indexer_cursor()
            if cursor is None:
                self.ledger.advance_gamma_indexer_cursor(head)
                return 0
            start = max(cursor + 1, head - self.max_lookback_blocks)
            end = min(head, start + self.max_batch_blocks - 1)
            if end < start:
                return 0
            _, found = self.reader.read_gamma_range(start, end)
            indexed = 0
            for block in range(start, end + 1):
                if not self.ledger.is_gamma_block_indexed(block):
                    if block not in found:
                        break
                    self.ledger.record_gamma_indexed_block(block, found[block])
                self.ledger.advance_gamma_indexer_cursor(block)
                indexed += 1
            prune_fn = getattr(self.ledger, "prune_gamma_indexed_blocks", None)
            if callable(prune_fn) and head > 2 * self.max_lookback_blocks:
                prune_fn(head - 2 * self.max_lookback_blocks)
            self.gamma_consecutive_failures = 0
            self.gamma_last_error = None
            return indexed
        finally:
            self._gamma_poll_lock.release()

    def ensure_gamma_block(
        self,
        block: int,
        *,
        known_finalized_head: int | None = None,
        min_allowed_block: int = 0,
        max_lookback_blocks: int | None = None,
    ) -> None:
        """Ensure finalized ``block`` is in the Gamma marker (`ensure_block`'s rules, Gamma reader and marker)."""
        if type(block) is not int or isinstance(block, bool) or block < 0:
            raise ValueError("invalid block")
        if not self.gamma_enabled:
            raise FeeBurnUnavailable("fee_gamma_rail_unsupported")
        self.ensure_running()
        effective_lookback = (
            self.max_lookback_blocks
            if max_lookback_blocks is None
            else max(1, int(max_lookback_blocks))
        )
        if block < min_allowed_block or self.ledger.is_gamma_block_indexed(block):
            return
        if known_finalized_head is not None and block > known_finalized_head:
            raise FeeBurnNotFinalized(
                f"block {block} > finalized {known_finalized_head}"
            )
        if (
            known_finalized_head is not None
            and known_finalized_head - block > effective_lookback
        ):
            return
        acquired = self._backfill_slots.acquire(timeout=5.0)
        if not acquired:
            raise FeeBurnUnavailable("fee_backfill_busy")
        try:
            if self.ledger.is_gamma_block_indexed(block):
                return
            finalized_head, spends = self.reader.read_gamma_block(block)
            if finalized_head - block > effective_lookback:
                return
            self.ledger.record_gamma_indexed_block(block, spends)
        finally:
            self._backfill_slots.release()

    def _hold_gamma_sweep_lease(self) -> bool:
        if self._gamma_lease_path is None or self._gamma_lease_cm is not None:
            return True
        cm = exclusive_file_lock(self._gamma_lease_path, blocking=False)
        try:
            cm.__enter__()
        except (BlockingIOError, PermissionError):
            return False
        self._gamma_lease_cm = cm
        self.gamma_sweeping = True
        return True

    def _release_gamma_sweep_lease(self) -> None:
        cm, self._gamma_lease_cm = self._gamma_lease_cm, None
        if cm is not None:
            with contextlib.suppress(Exception):
                cm.__exit__(None, None, None)
        self.gamma_sweeping = self._gamma_lease_path is None

    def _gamma_armed(self) -> bool:
        """True while ``gamma_fee_policy.json`` beside the shared ledger is valid and enabled: the Gamma sweep reads
        the chain only once some door scope is armed (stat-cached; `gamma_fee` owns the file's rules).
        """
        ledger_path = getattr(self.ledger, "path", None)
        if ledger_path is None:
            return False
        from carbon.challenge_validator.gamma_fee import (
            gamma_policy_path,
            read_gamma_policy,
        )

        target = gamma_policy_path(Path(str(ledger_path)).parent)
        try:
            st = target.lstat()
            sig: object = (st.st_ino, st.st_mtime_ns, st.st_size, st.st_mode)
        except OSError:
            sig = None
        if sig != self._gamma_armed_sig:
            doc = None if sig is None else read_gamma_policy(target)
            self._gamma_armed_cached = doc is not None and doc["enabled"] is True
            self._gamma_armed_sig = sig
        return self._gamma_armed_cached

    def _gamma_tick(self) -> None:
        """One Gamma sweep step when this indexer holds the Gamma lease; a failure is logged, never raised: the
        burn rail never waits on the Gamma rail."""
        if (
            not self.gamma_enabled
            or self._stop.is_set()
            or not self._gamma_armed()
            or not self._hold_gamma_sweep_lease()
        ):
            return
        try:
            self.poll_gamma_once()
        except Exception as exc:  # noqa: BLE001 - logged & retried next tick
            self.gamma_consecutive_failures += 1
            self.gamma_last_error = redact_endpoints(f"{type(exc).__name__}:{exc}")
            self._emit_log(
                "fee_gamma_indexer_poll_error",
                consecutive_failures=self.gamma_consecutive_failures,
                error=self.gamma_last_error,
            )

    def health(self) -> dict[str, object]:
        """Return live indexer health snapshot (`H4`)."""
        thread = self._thread
        alive = bool(thread is not None and thread.is_alive())
        now = time.monotonic()
        age_s = (
            None
            if self.last_ok_monotonic is None
            else round(max(0.0, now - self.last_ok_monotonic), 3)
        )
        stale_limit = max(60.0, 5.0 * self.poll_interval_s)
        degraded = (
            self.consecutive_failures >= 3
            or (not alive and not self._stop.is_set() and thread is not None)
            or (age_s is not None and age_s > stale_limit)
        )
        return {
            "alive": alive,
            "degraded": degraded,
            "consecutive_failures": self.consecutive_failures,
            "last_ok_age_s": age_s,
            "last_error": self.last_error,
            "gamma": {
                "enabled": self.gamma_enabled,
                "sweeping": self.gamma_sweeping,
                "consecutive_failures": self.gamma_consecutive_failures,
                "last_error": self.gamma_last_error,
            },
        }

    def ensure_running(self) -> dict[str, object]:
        """Watchdog: restart a dead daemon thread and emit degraded health alerts (`H4`)."""
        with self._lifecycle_lock:
            if (
                self._thread is not None
                and not self._thread.is_alive()
                and not self._stop.is_set()
            ):
                self._emit_log("fee_indexer_watchdog_restart")
                thread = threading.Thread(
                    target=self._loop, name="carbon-fee-burn-indexer", daemon=True
                )
                self._thread = thread
                thread.start()
        snap = self.health()
        if snap["degraded"]:
            self._emit_log(
                "fee_indexer_degraded",
                consecutive_failures=snap["consecutive_failures"],
                last_ok_age_s=snap["last_ok_age_s"],
                last_error=snap["last_error"],
            )
        return snap

    def start(self) -> FinalizedBurnIndexer:
        with self._lifecycle_lock:
            if self._thread is not None and self._thread.is_alive():
                return self
            self._stop.clear()
            thread = threading.Thread(
                target=self._loop, name="carbon-fee-burn-indexer", daemon=True
            )
            self._thread = thread
            thread.start()
            return self

    def stop(self, timeout: float = 5.0) -> None:
        with self._lifecycle_lock:
            self._stop.set()
            thread, self._thread = self._thread, None
        if thread is not None:
            thread.join(timeout=timeout)

    def _loop(self) -> None:
        try:
            while not self._stop.is_set():
                try:
                    self.poll_once()
                except Exception as exc:  # noqa: BLE001 - logged & retried next tick
                    self.consecutive_failures += 1
                    # kept redacted: `health` hands it on (a status read, the degraded line)
                    self.last_error = redact_endpoints(f"{type(exc).__name__}:{exc}")
                    self._emit_log(
                        "fee_indexer_poll_error",
                        consecutive_failures=self.consecutive_failures,
                        error=self.last_error,
                    )
                # after the burn poll: the Gamma rail never delays or reorders the TAO rail
                self._gamma_tick()
                self._stop.wait(self.poll_interval_s)
        finally:
            self._release_gamma_sweep_lease()


__all__ = [
    "DEFAULT_ARCHIVE_ENDPOINTS",
    "DEFAULT_MAX_LOOKBACK_BLOCKS",
    "DEFAULT_RPC_TIMEOUT_S",
    "EXTRINSIC_ID",
    "MAX_CONCURRENT_BACKFILLS",
    "MIN_RUNTIME_SPEC_VERSION",
    "REMARK_VERSION",
    "ChainFeeBurnReader",
    "FeeBurnNotFinalized",
    "FeeBurnUnavailable",
    "FinalizedBurnIndexer",
    "ObservedFeeBurn",
    "ObservedGammaSpend",
    "exclusive_file_lock",
    "extract_block_fee_burns",
    "extract_block_gamma_spends",
    "fee_remark",
    "fee_remark_hash",
    "parse_extrinsic_id",
    "parse_fee_remark",
    "read_gamma_chain_facts",
]
