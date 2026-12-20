"""Dual-Rail Gamma fee: arming file, shared-ledger tables and door chain facts (owner DUAL-RAIL-GAMMA-FEES-12-DOORS-SIGNER).

Rail A pays a submission with one standalone hotkey-signed ``spend_gamma`` of 2.25 Gamma at the subnet's service
(`carbon.chain.gamma_spends`); rail B, the ``add_stake_burn`` TAO burn, is unchanged and stays the fallback.

**Arming lives in its own file**, ``gamma_fee_policy.json`` beside ``submission_fee_policy.json`` in the host fee state
dir. The pre-Gamma FeePolicy loader (every closed door still runs it on the same state dir) refuses a whole policy file
that holds any key it does not know, so Gamma never writes ``submission_fee_policy.json``. This file is read strictly:
absent, unreadable, malformed or disabled means the Gamma rail is OFF; it never affects the TAO rail.

**One claim space with burns.** A Gamma payment is claimed in ``fee_burn_claims`` under the same
``(netuid, extrinsic_id)`` key as a burn (a chain extrinsic is one or the other), so the RESERVED -> SPENT / RELEASED
lifecycle, recovery, settlements and RETRY_CREDIT rules are the burn rail's own code. The tables here only record what
was observed (`observed_gamma_spends`) and which blocks the Gamma sweep has read (its own marker and cursor: a closed
door marks ``fee_indexed_blocks`` after reading burns only). All DDL is ``CREATE ... IF NOT EXISTS``: nothing existing
is altered, so pre-Gamma code reads and writes the same file unchanged.
"""

from __future__ import annotations

import contextlib
import datetime
import json
import os
import re
import sqlite3
import stat
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from carbon.chain.fee_burns import exclusive_file_lock
from carbon.chain.gamma_spends import (
    DEFAULT_GAMMA_FEE_UNITS,
    GAMMA_SERVICE_BY_NETUID,
    ObservedGammaSpend,
)

GAMMA_POLICY_NAME = "gamma_fee_policy.json"
GAMMA_POLICY_SCHEMA = "carbon.exam.gamma-fee-policy.v1"
GAMMA_POLICY_SOURCE = "DUAL-RAIL-GAMMA-FEES-12-DOORS-SIGNER"
GAMMA_RAIL = "carbon.fee.gamma.v1"
_GAMMA_POLICY_KEYS = frozenset(
    {
        "schema",
        "source",
        "netuid",
        "service_hotkey",
        "amount_gamma_units",
        "enabled",
        "scopes",
    }
)
_SCOPE = re.compile(
    r"([0-9]{1,5}):([a-z0-9][a-z0-9-]{0,63}) ([0-9]{1,4}(?:\.[0-9]{1,4}){0,3})\Z",
    re.ASCII,
)
GAMMA_POLICY_MAX_BYTES = 65_536

#: ``gamma_rail_status`` values in a preflight reply.
GAMMA_STATUS_OFF = "OFF"
GAMMA_STATUS_CHAIN_DISABLED = "CHAIN_DISABLED"
GAMMA_STATUS_AVAILABLE = "AVAILABLE"
GAMMA_STATUS_UNREAD = "UNREAD"

#: Typed refusals for a Gamma payment id (the burn rail's codes are unchanged).
GAMMA_SPEND_NOT_FOUND = "gamma_spend_not_found"
GAMMA_SPEND_NOT_FINALIZED = "gamma_spend_not_finalized"
GAMMA_SPEND_WRONG_SERVICE = "gamma_spend_wrong_service"
GAMMA_SPEND_AMOUNT_SHORT = "gamma_spend_amount_short"
GAMMA_SPEND_HOTKEY_MISMATCH = "gamma_spend_hotkey_mismatch"
GAMMA_SPEND_ALREADY_CLAIMED = "gamma_spend_already_claimed"
GAMMA_SPEND_OUTSIDE_LOOKBACK = "gamma_spend_outside_lookback"
GAMMA_RAIL_OFF = "gamma_rail_off"
FEE_ID_AMBIGUOUS = "fee_id_ambiguous"


@dataclass(frozen=True, slots=True)
class GammaTerms:
    """The Gamma rail terms a door serves for one Challenge version."""

    netuid: int
    service_hotkey: str
    amount_gamma_units: int

    def facts(self) -> dict[str, object]:
        return {
            "gamma_rail": GAMMA_RAIL,
            "amount_gamma_units": self.amount_gamma_units,
            "service_hotkey": self.service_hotkey,
            "gamma_netuid": self.netuid,
        }


def gamma_policy_path(state_dir: Path | str) -> Path:
    return Path(state_dir) / GAMMA_POLICY_NAME


def _read_gamma_doc(target: Path) -> dict | None:
    """The parsed arming document when it is a regular owner-only file of the exact shape; else None."""
    try:
        info = target.lstat()
    except OSError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_size > GAMMA_POLICY_MAX_BYTES:
        return None
    if info.st_mode & 0o077 or (hasattr(os, "getuid") and info.st_uid != os.getuid()):
        return None
    try:
        doc = json.loads(target.read_bytes())
    except (OSError, ValueError):
        return None
    if type(doc) is not dict or set(doc) != _GAMMA_POLICY_KEYS:
        return None
    netuid = doc["netuid"]
    scopes = doc["scopes"]
    if (
        doc["schema"] != GAMMA_POLICY_SCHEMA
        or doc["source"] != GAMMA_POLICY_SOURCE
        or type(netuid) is not int
        or isinstance(netuid, bool)
        or GAMMA_SERVICE_BY_NETUID.get(netuid) is None
        or doc["service_hotkey"] != GAMMA_SERVICE_BY_NETUID[netuid]
        or type(doc["amount_gamma_units"]) is not int
        or isinstance(doc["amount_gamma_units"], bool)
        or doc["amount_gamma_units"] != DEFAULT_GAMMA_FEE_UNITS
        or type(doc["enabled"]) is not bool
        or type(scopes) is not list
        or len(scopes) > 256
        or len(set(scopes)) != len(scopes)
    ):
        return None
    for scope in scopes:
        m = _SCOPE.fullmatch(scope) if type(scope) is str else None
        if m is None or int(m.group(1)) != netuid:
            return None
    return doc


def read_gamma_policy(target: Path | str) -> dict | None:
    """The arming document at ``target`` when valid (owner-only regular file of the exact shape), else None."""
    return _read_gamma_doc(Path(target))


def load_gamma_terms(
    state_dir: Path | str, *, netuid: int, challenge_id: str, version: str
) -> GammaTerms | None:
    """The door's Gamma terms: armed, enabled, this netuid, and the exact ``"<netuid>:<challenge_id> <version>"``
    scope listed; anything else is None (rail OFF)."""
    doc = _read_gamma_doc(gamma_policy_path(state_dir))
    if doc is None or doc["enabled"] is not True or doc["netuid"] != netuid:
        return None
    if f"{netuid}:{challenge_id} {version}" not in doc["scopes"]:
        return None
    return GammaTerms(
        netuid=netuid,
        service_hotkey=doc["service_hotkey"],
        amount_gamma_units=doc["amount_gamma_units"],
    )


class GammaTermsWatcher:
    """Stat-cached `load_gamma_terms` for one door (a change to the arming file is picked up at the next read)."""

    def __init__(
        self, state_dir: Path | str, *, netuid: int, challenge_id: str, version: str
    ) -> None:
        self.path = gamma_policy_path(state_dir)
        self.state_dir = Path(state_dir)
        self.netuid = netuid
        self.challenge_id = challenge_id
        self.version = version
        self._sig: object = ("__init__",)
        self._terms: GammaTerms | None = None
        self._lock = threading.Lock()

    def current(self) -> GammaTerms | None:
        try:
            st = self.path.lstat()
            sig: object = (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size, st.st_mode)
        except OSError:
            sig = ("__absent__",)
        with self._lock:
            if sig != self._sig:
                self._terms = (
                    None
                    if sig == ("__absent__",)
                    else load_gamma_terms(
                        self.state_dir,
                        netuid=self.netuid,
                        challenge_id=self.challenge_id,
                        version=self.version,
                    )
                )
                self._sig = sig
            return self._terms


def write_gamma_policy(
    state_dir: Path | str, *, netuid: int, scopes: list[str], enabled: bool
) -> dict:
    """Atomically write the arming file (owner-only) under its own lock; returns the document written. Refuses
    ``ValueError`` for a netuid without a pinned service or a malformed scope."""
    service = GAMMA_SERVICE_BY_NETUID.get(netuid)
    if service is None:
        raise ValueError("no pinned Gamma service for this netuid")
    clean = sorted(set(scopes))
    for scope in clean:
        m = _SCOPE.fullmatch(scope) if type(scope) is str else None
        if m is None or int(m.group(1)) != netuid:
            raise ValueError(f"invalid scope {scope!r}")
    doc = {
        "schema": GAMMA_POLICY_SCHEMA,
        "source": GAMMA_POLICY_SOURCE,
        "netuid": netuid,
        "service_hotkey": service,
        "amount_gamma_units": DEFAULT_GAMMA_FEE_UNITS,
        "enabled": bool(enabled),
        "scopes": clean,
    }
    target = gamma_policy_path(state_dir)
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with exclusive_file_lock(target.with_name(target.name + ".lock")):
        fd, tmp = tempfile.mkstemp(prefix=".gamma_policy.", dir=str(target.parent))
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(
                    json.dumps(doc, indent=1, sort_keys=True).encode("ascii") + b"\n"
                )
                fh.flush()
                os.fsync(fh.fileno())
            os.chmod(tmp, 0o600)
            os.replace(tmp, target)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise
    if _read_gamma_doc(target) != doc:
        raise ValueError("gamma policy write did not read back")
    return doc


# --- shared-ledger tables ---------------------------------------------------------------------------------------

GAMMA_DDL = """
CREATE TABLE IF NOT EXISTS observed_gamma_spends (
    netuid INTEGER NOT NULL,
    extrinsic_id TEXT NOT NULL,
    block INTEGER NOT NULL,
    extrinsic_idx INTEGER NOT NULL,
    block_hash TEXT NOT NULL,
    extrinsic_hash TEXT NOT NULL,
    hotkey TEXT NOT NULL,
    service TEXT NOT NULL,
    amount_units INTEGER NOT NULL,
    observed_utc TEXT NOT NULL,
    PRIMARY KEY (netuid, extrinsic_id)
);
CREATE INDEX IF NOT EXISTS observed_gamma_spends_hotkey
    ON observed_gamma_spends(netuid, hotkey, block);

CREATE TABLE IF NOT EXISTS gamma_indexed_blocks (
    block INTEGER PRIMARY KEY,
    indexed_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS gamma_indexer_state (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    last_indexed_block INTEGER NOT NULL
);
"""


def _utc_now() -> str:
    return datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def record_gamma_block(
    db: sqlite3.Connection,
    block: int,
    spends: tuple[ObservedGammaSpend, ...] | list[ObservedGammaSpend],
) -> None:
    """Insert ``spends`` and mark ``block`` read, in the caller's open ``BEGIN IMMEDIATE`` transaction."""
    stamp = _utc_now()
    for spend in spends:
        if spend.block != int(block):
            raise ValueError("gamma spend from another block")
        db.execute(
            """INSERT OR IGNORE INTO observed_gamma_spends(
                   netuid, extrinsic_id, block, extrinsic_idx, block_hash, extrinsic_hash,
                   hotkey, service, amount_units, observed_utc
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                spend.netuid,
                spend.extrinsic_id,
                spend.block,
                spend.extrinsic_idx,
                spend.block_hash,
                spend.extrinsic_hash,
                spend.hotkey,
                spend.service,
                spend.amount_units,
                stamp,
            ),
        )
    db.execute(
        "INSERT OR IGNORE INTO gamma_indexed_blocks(block, indexed_utc) VALUES (?, ?)",
        (int(block), stamp),
    )


# --- door chain facts (advisory: never a payment decision) --------------------------------------------------------

#: How long a door keeps its read of ``SubnetGammaEnabled`` / ``Services`` before reading again.
CHAIN_FACTS_TTL_S = 60.0
#: How long a door keeps one hotkey's ``GammaDeposits`` balance read: one block, so a preflight flood for a
#: hotkey is at most one chain read per block (v2 change 7).
DEPOSIT_TTL_S = 12.0


class GammaChainFacts:
    """Per-process cache of the door's advisory Gamma chain reads. ``read_rail`` is a callable returning
    ``(subnet_gamma_enabled, service_registered)`` booleans and ``read_deposit(hotkey)`` one returning the deposit
    balance in units or None; a failed read leaves the status ``UNREAD`` and never raises into a preflight.
    """

    def __init__(self, read_rail, read_deposit, *, clock=time.monotonic) -> None:
        self._read_rail = read_rail
        self._read_deposit = read_deposit
        self._clock = clock
        self._lock = threading.Lock()
        self._rail: tuple[float, str] | None = None
        self._deposits: dict[str, tuple[float, int | None]] = {}

    def rail_status(self) -> str:
        now = self._clock()
        with self._lock:
            if self._rail is not None and now - self._rail[0] < CHAIN_FACTS_TTL_S:
                return self._rail[1]
        try:
            enabled, registered = self._read_rail()
            status = (
                GAMMA_STATUS_AVAILABLE
                if enabled is True and registered is True
                else (
                    GAMMA_STATUS_CHAIN_DISABLED
                    if enabled is not None and registered is not None
                    else GAMMA_STATUS_UNREAD
                )
            )
        except Exception:  # noqa: BLE001 - advisory read: UNREAD, never a refusal
            status = GAMMA_STATUS_UNREAD
        with self._lock:
            self._rail = (now, status)
        return status

    def deposit_units(self, hotkey: str) -> int | None:
        now = self._clock()
        with self._lock:
            hit = self._deposits.get(hotkey)
            if hit is not None and now - hit[0] < DEPOSIT_TTL_S:
                return hit[1]
        try:
            value = self._read_deposit(hotkey)
            units = (
                value
                if type(value) is int and not isinstance(value, bool) and value >= 0
                else None
            )
        except Exception:  # noqa: BLE001 - advisory read
            units = None
        with self._lock:
            if len(self._deposits) > 4096:
                self._deposits.clear()
            self._deposits[hotkey] = (now, units)
        return units


def _main(argv: list[str] | None = None) -> int:
    """``python -m carbon.challenge_validator.gamma_fee {show|arm|disarm} --state-dir DIR [--netuid N] [--scope S]...``"""
    import argparse

    parser = argparse.ArgumentParser(prog="gamma_fee")
    parser.add_argument("action", choices=("show", "arm", "disarm"))
    parser.add_argument("--state-dir", required=True)
    parser.add_argument("--netuid", type=int, default=116)
    parser.add_argument("--scope", action="append", default=[])
    args = parser.parse_args(argv)
    target = gamma_policy_path(args.state_dir)
    if args.action == "show":
        doc = _read_gamma_doc(target)
        print(
            json.dumps(
                {"path": str(target), "valid": doc is not None, "doc": doc},
                sort_keys=True,
            )
        )
        return 0 if doc is not None or not target.exists() else 2
    if args.action == "arm":
        if not args.scope:
            parser.error("arm needs at least one --scope")
        doc = write_gamma_policy(
            args.state_dir, netuid=args.netuid, scopes=args.scope, enabled=True
        )
    else:
        existing = _read_gamma_doc(target)
        scopes = list(existing["scopes"]) if existing is not None else []
        doc = write_gamma_policy(
            args.state_dir, netuid=args.netuid, scopes=scopes, enabled=False
        )
    print(json.dumps({"path": str(target), "doc": doc}, sort_keys=True))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_main())
