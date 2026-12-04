"""Durable campaign accounting; unknown consumption keeps its reservation.

Trusted controller only. Never mounted into a miner worker. Integer units avoid
floating point underspend; timestamps are operational, not scientific evidence.

**Carbon does not cap a miner's own resources.** A miner may set a budget, and
if they do it binds exactly where they set it, because a budget that does not
bind is worse than none - it tells them they are protected when they are not.
A miner who sets no budget has no budget, and that is a supported state rather
than a default ceiling or an error.

So "no cap" is `NO_BUDGET`, a first-class state and deliberately not a very
large number. A large number would read as a limit to the next person and would
be wrong, and it would silently answer a comparison that should never have been
asked. `NO_BUDGET` is not an integer and supports no ordering, so a code path
that forgets to skip the check raises rather than quietly admitting work.

Two things here are not miner spending control and stay:

- `SERVICE_LIMITS` bound Carbon's own shared reference service. They are
  infrastructure capacity, never a cap on the miner's resources, and they are
  reported under their own name so the two cannot be confused.
- The development grant envelope in `research_admission`, which exists so a
  founder can cap Carbon's spend on Carbon's accounts in a bounded experiment.
  It is development machinery (C-MLP-02-D11): reached through the development
  CLI's `--grant-file` and Carbon's internal Workbench service, and from no
  product surface - `tests/invariants/test_product_surfaces_hold_no_grant.py`
  enforces that, allowing only the cleanup-only `RetainedGrant`, which admits
  no new work.
"""

from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import time
from contextlib import contextmanager, suppress
from pathlib import Path

from .profile import canonical, digest

VERSION = "carbon.autoresearch.campaign.v1"
DIRECT_AGENT = "carbon.autoresearch.direct-agent-campaign.v1"

#: A product campaign: launched by a miner through a product surface, admitted
#: by subnet registration alone (C-MLP-02-D11), and controlled - pause, stop,
#: owner binding - exactly as a development grant campaign is, but with no
#: grant, no expiry and no limit the miner did not set.
PRODUCT = "carbon.launchpad.campaign.v1"

#: The admission a product manifest records. Registration is an access fact,
#: never scientific evidence.
PRODUCT_ADMISSION = "SUBNET_REGISTRATION"


class Unbounded:
    """No cap. A state, not a number.

    Supports no ordering and no arithmetic on purpose. `used + want > NO_BUDGET`
    is a `TypeError`, not `False`, so a branch that forgets to skip the headroom
    check fails loudly at the point of the mistake instead of admitting work
    against a limit that was never meant to exist.
    """

    __slots__ = ()

    def __repr__(self):
        return "NO_BUDGET"

    def __bool__(self):
        # Refused rather than answered: neither True nor False is honest about
        # "no cap", and every caller should be branching on identity instead.
        raise TypeError("NO_BUDGET is not a truth value; test `is NO_BUDGET`")


NO_BUDGET = Unbounded()

#: Everything the ledger accounts for. Accounting is not a spending control:
#: a miner can always see what they have spent, capped or not.
DIMENSIONS = (
    "epochs",
    "research_trials",
    "final_replicas",
    "provider_attempts",
    "provider_nanodollars",
    "numerical_milliseconds",
    "reference_trajectories",
    "reference_invocations",
    "retained_bytes",
)

#: Carbon's shared reference service, which runs on Carbon's infrastructure and
#: not on the miner's account. `retained_bytes` is deliberately not here:
#: `check_storage` measures the campaign root on the executing host - the
#: miner's own machine or their rented box - and no retained byte is accounted
#: against Carbon's side anywhere, so the storage is theirs and Carbon sets no
#: cap on it. These are service capacity limits and are named
#: as such wherever they are reported. They are not a miner budget and must
#: never be presented as a cap on the miner's own resources.
SERVICE_LIMITS = {
    "reference_trajectories": 512,
    "reference_invocations": 2048,
}

#: Offered, never imposed. Holding back part of a final phase is useful when a
#: miner wants to be sure the run can finish, but deciding that for them would
#: be Carbon allocating their money. Applied only to dimensions the miner
#: actually capped, and only when they asked for a reserve.
SUGGESTED_FINAL_RESERVE = {
    "final_replicas": 12,
    "provider_attempts": 8,
    "provider_nanodollars": 8 * 20480000,
    "numerical_milliseconds": 12 * 720000,
    "reference_trajectories": 48,
    "reference_invocations": 144,
    "retained_bytes": 2 * 1024**3,
}

#: The development grant envelope. Carbon's owner capping Carbon's spend on
#: Carbon's accounts for a bounded experiment - the provider cap is one dollar
#: and the wall clock is eight hours. These are development fixtures and bound
#: no miner; `research_admission` is the only module that may read them.
DEVELOPMENT_CEILINGS = {
    "epochs": 2,
    "research_trials": 16,
    "final_replicas": 12,
    "provider_attempts": 96,
    "provider_nanodollars": 1000000000,
    "numerical_milliseconds": 21600000,
    "reference_trajectories": 512,
    "reference_invocations": 2048,
    "retained_bytes": 10 * 1024**3,
}
DEVELOPMENT_ELAPSED_SECONDS = 8 * 3600


def _caps(manifest):
    """The miner's budget, as a mapping of dimension to cap or NO_BUDGET.

    `null` on the wire becomes `NO_BUDGET` in memory, and a dimension the miner
    never mentioned is uncapped. Both spellings mean the same thing and neither
    is a number, so nothing downstream can compare against them by accident.
    """
    ceilings = manifest.get("ceilings")
    if ceilings is None:
        return {}
    return {
        key: (NO_BUDGET if value is None else value) for key, value in ceilings.items()
    }


def _elapsed(manifest):
    """The miner's wall-clock budget, or NO_BUDGET if they set none."""
    value = manifest.get("elapsed_seconds")
    return NO_BUDGET if value is None else value


def _final_reserve(manifest):
    """Hold back a final phase only where the miner asked for it.

    Reserving is useful when someone wants to be sure a run can finish, and it
    is theirs to decline: deciding it for them would be Carbon allocating their
    money. A manifest that says nothing gets no reserve.
    """
    if manifest.get("final_reserve") is True:
        return SUGGESTED_FINAL_RESERVE
    if manifest["schema"] not in (VERSION, PRODUCT, DIRECT_AGENT):
        # The development grant path keeps the reserve it was built with.
        return SUGGESTED_FINAL_RESERVE
    return {}


def _check_budget(manifest):
    """Validate a miner-authored budget without imposing one.

    There is no lower bound and no upper bound. A cap is whatever number the
    miner chose, and the absence of a cap is not an error - so this rejects
    incoherent input (a negative cap, an unknown dimension) and nothing else.
    """
    ceilings = manifest.get("ceilings")
    if ceilings is None:
        pass
    elif type(ceilings) is not dict or set(ceilings) - set(DIMENSIONS):
        raise ValueError("budget names an unknown resource")
    else:
        for key, value in ceilings.items():
            if value is None:
                continue
            if type(value) is not int or value < 0:
                raise ValueError("budget must be a nonnegative whole number: " + key)
    elapsed = manifest.get("elapsed_seconds")
    if elapsed is not None and (type(elapsed) is not int or elapsed < 1):
        raise ValueError("elapsed budget must be a positive whole number")
    if manifest.get("final_reserve") not in (None, True, False):
        raise ValueError("final_reserve is the miner's choice, true or false")


def _check_direct_agent(manifest):
    """A finite synthetic DEVELOPMENT agent campaign has no exam fields."""
    if set(manifest) != {
        "schema",
        "campaign_id",
        "canonical_root",
        "owner",
        "agent",
        "challenge",
        "direct_development_session",
        "profile_digest",
        "implementation",
        "challenge_info_digest",
        "interaction_manifest_digest",
        "provider",
        "ceilings",
        "retained_bytes_scope",
        "elapsed_seconds",
    } or any(
        type(manifest.get(field)) is not str or not manifest[field]
        for field in (
            "campaign_id",
            "canonical_root",
            "owner",
            "profile_digest",
            "implementation",
            "challenge_info_digest",
            "interaction_manifest_digest",
        )
    ):
        raise ValueError("finite direct agent manifest required")
    challenge = manifest["challenge"]
    ceilings = manifest["ceilings"]
    if (
        manifest["agent"] != "graphite-direct"
        or manifest["direct_development_session"] != "direct-development-1.3"
        or type(challenge) is not dict
        or set(challenge) != {"id", "version"}
        or any(
            type(challenge[key]) is not str or not challenge[key] for key in challenge
        )
        or type(manifest["provider"]) is not dict
        or manifest["retained_bytes_scope"] != "agent_provider_journal_reservation"
        or type(ceilings) is not dict
        or set(ceilings)
        != {"provider_attempts", "provider_nanodollars", "retained_bytes"}
        or any(type(value) is not int or value < 1 for value in ceilings.values())
        or type(manifest["elapsed_seconds"]) is not int
        or manifest["elapsed_seconds"] < 1
    ):
        raise ValueError("bounded direct agent manifest required")
    _check_budget(manifest)


def _check_product(manifest):
    """A product manifest records how it was admitted, and nothing else admits it.

    Closed on the admission record so a manifest cannot claim registration in a
    shape nothing produced. The record is what `RegisteredMiner.record()`
    returns; the per-call registration read happens on the connection.
    """
    admission = manifest.get("admission")
    if type(admission) is dict and admission.get("admission") == PRACTICE_ADMISSION:
        _check_practice(manifest, admission)
    elif (
        type(admission) is dict and admission.get("admission") == HOST_REBUILD_ADMISSION
    ):
        _check_host_rebuild(manifest, admission)
    elif (
        type(admission) is not dict
        or admission.get("admission") != PRODUCT_ADMISSION
        or set(admission)
        != {
            "admission",
            "network",
            "netuid",
            "hotkey",
            "uid",
            "registered_at_block",
            "observed_block",
            "snapshot_id",
        }
    ):
        raise ValueError("product campaign must record its registration admission")
    for key in ("principal", "runtime", "owner", "campaign_id"):
        if not manifest.get(key):
            raise ValueError("incomplete product campaign manifest")
    if "grant" in manifest:
        raise ValueError("a product campaign never carries a development grant")


def _check_host_rebuild(manifest, admission):
    """The host-owned campaign of the crown average's derived rebuilds: no miner, no registration.

    A closed record: exactly the admission kind and the Challenge it serves (no hotkey, uid, block or snapshot, which
    would claim a chain registration nothing observed), accepted only for the host owner by exact equality (a miner's
    owner is a verified ss58 address, never this string) as both principal and owner. Produced only by
    `direct_receiver.OwnerProviders._manifest`'s host branch."""
    from carbon.challenge_validator.crown_average import HOST_OWNER

    challenge = manifest.get("challenge")
    if (
        set(admission) != {"admission", "challenge_id"}
        or manifest.get("owner") != HOST_OWNER
        or manifest.get("principal") != HOST_OWNER
        or type(challenge) is not dict
        or type(admission["challenge_id"]) is not str
        or admission["challenge_id"] != challenge.get("id")
    ):
        raise ValueError("host rebuild campaign must record its host admission")


def _check_practice(manifest, admission):
    """A practice-only manifest (`practice_identity.PracticeMiner.record`):
    typed PRACTICE_ONLY, local-practice, its principal the identity's."""
    from .practice_identity import LOCAL_PRACTICE

    identity = admission.get("identity")
    if (
        set(admission) != {"admission", "network", "identity"}
        or admission["network"] != LOCAL_PRACTICE
        or type(identity) is not str
        or re.fullmatch(r"[0-9a-f]{64}", identity) is None
        or manifest.get("principal") != "practice:" + identity
    ):
        raise ValueError("practice campaign must record its practice identity")


#: A practice-only campaign's admission (Setup's "Practise without
#: registering"): research and reports only, every other phase refused.
PRACTICE_ADMISSION = "PRACTICE_ONLY"
PRACTICE_PHASES = frozenset({"research", "report"})

#: The admission of the receiver's own derived rebuilds of the crown average: owned by the host, not a miner. Never
#: scientific evidence and never a registration.
HOST_REBUILD_ADMISSION = "HOST_REBUILD"


class RegistrationRequired(ValueError):
    """A practice-only campaign asked for work that needs a registration: a
    final, a selection, anything that reaches a validator or the chain."""

    code = "registration_required"

    def __init__(self):
        super().__init__("registration required")


#: The code of a refusal by one of the campaign's own ceilings: a cap in its
#: frozen budget (`ceilings`), or its elapsed time (`elapsed_seconds`). The
#: same code the research loop and Graphite's miner edition stop with
#: (`research_loop.MINER_CEILING_REACHED`).
MINER_CEILING_REACHED = "miner_ceiling_reached"
#: The code of a refusal by Carbon's own shared service capacity
#: (`SERVICE_LIMITS`): never the miner's budget, and never reported as one.
CARBON_SERVICE_CAPACITY = "carbon_service_capacity"
#: The pseudo-dimension a refusal by the campaign's elapsed time names.
ELAPSED_DIMENSION = "elapsed_seconds"


class LedgerRefusal(ValueError):
    """The ledger's own typed refusal to admit work against a limit
    (RESEARCH-BUDGET-REFUSAL-TYPING-01).

    The text is exactly the historical message, so every caller that matched
    a plain ValueError's text reads what it always read; callers that checked
    the exact type accept this one beside ValueError (`PLAIN_REFUSALS`).

    `code` is `MINER_CEILING_REACHED` (the campaign's own ceiling, or its
    elapsed time) or `CARBON_SERVICE_CAPACITY`. `dimension` names the ledger
    dimension that bound (`elapsed_seconds` for time). `used`, `requested` and
    `ceiling` are whole numbers in that dimension's unit where the ledger knew
    them (seconds for time), else None; `requested` includes any final-phase
    reserve the campaign asked to hold back. `basis` says whose limit it is:
    `miner_launch_budget` for a product campaign (the budget its miner set at
    launch), `development_grant`, `development_campaign`, or `carbon_service`
    for Carbon's own capacity. `refused_at` is `reservation` - a reservation
    refused before the ledger recorded anything of it - or `storage_check`.
    Nothing here is another owner's state or hidden data: it is this
    campaign's own budget and use, which `status` already reports to its owner.
    """

    def __init__(
        self,
        message,
        *,
        code,
        dimension,
        basis=None,
        used=None,
        requested=None,
        ceiling=None,
        refused_at="reservation",
    ):
        if refused_at not in ("reservation", "storage_check"):
            raise TypeError("closed refusal site required")
        if code not in (MINER_CEILING_REACHED, CARBON_SERVICE_CAPACITY):
            raise TypeError("closed ledger refusal code required")
        if dimension not in (*DIMENSIONS, ELAPSED_DIMENSION):
            raise TypeError("ledger dimension required")
        for value in (used, requested, ceiling):
            if value is not None and type(value) is not int:
                raise TypeError("whole-number refusal values required")
        super().__init__(message)
        self.code, self.dimension, self.basis = code, dimension, basis
        self.used, self.requested, self.ceiling = used, requested, ceiling
        self.refused_at = refused_at

    def record(self):
        """The refusal as a miner-safe record of this campaign's own limit."""
        return {
            "code": self.code,
            "dimension": self.dimension,
            "basis": self.basis,
            "used": self.used,
            "requested": self.requested,
            "ceiling": self.ceiling,
            "refused_at": self.refused_at,
        }


#: The exception types a caller that reads the ledger's refusal text may
#: accept: the historical plain ValueError and the ledger's typed refusal.
#: Every other subclass (a run's own typed cap, an operation refusal) is not
#: the ledger's plain refusal and stays excluded, exactly as before.
PLAIN_REFUSALS = (ValueError, LedgerRefusal)


def manifest_basis(manifest):
    """Whose limits a frozen manifest's budget is (`LedgerRefusal.basis`)."""
    schema = manifest.get("schema") if type(manifest) is dict else None
    if schema == PRODUCT:
        return "miner_launch_budget"
    if schema in (VERSION, DIRECT_AGENT):
        return "development_campaign"
    return "development_grant"


def _whole_seconds(value):
    return math.ceil(value) if math.isfinite(value) else None


class ReconcileFenced(ValueError):
    """A booking reserved for the campaign's reconcile action, attempted by a
    caller that is not it: another owner, a stale control generation, or a
    campaign that is running rather than reconciling (LP-PROD-A)."""


def _vector(value):
    if type(value) is not dict or set(value) - set(DIMENSIONS):
        raise ValueError("unknown resource dimension")
    if any(type(v) is not int or v < 0 for v in value.values()):
        raise ValueError("nonnegative integer accounting required")
    return dict(value)


def _campaign_bytes(root):
    """Bytes of every regular file under ``root`` (0 when it is absent); any symlink in it refuses.

    The same answer as the former ``rglob`` walk (every entry, hidden ones too; a symlinked directory is refused,
    never followed) with ONE ``stat`` per regular file: scandir's own entry type answers file / directory / symlink,
    where the rglob walk made three calls per entry (``is_symlink``, ``is_file``, ``stat``). It runs on every task
    start, workspace write and source chunk, under the provider's lock, over the owner's whole campaign tree
    (submit latency, live 116 21 Nov 2026).

    A folder this user cannot list is skipped, as the rglob walk skipped it: a miner research run leaves the worker
    uid's own home, tmp and cache folders (mode 700) in its scratch, which a miner who is not root cannot list on
    native Linux Docker (miner-x P2, 4 Dec 2026: every practice stopped with PermissionError).
    """
    if not os.path.isdir(root):
        return 0
    size, pending = 0, [os.fspath(root)]
    while pending:
        try:
            listing = os.scandir(pending.pop())
        except PermissionError:
            continue
        with listing:
            for entry in listing:
                if entry.is_symlink():
                    raise ValueError("campaign symlink rejected")
                if entry.is_dir(follow_symlinks=False):
                    pending.append(entry.path)
                elif entry.is_file(follow_symlinks=False):
                    size += entry.stat(follow_symlinks=False).st_size
    return size


class CampaignLedger:
    def __init__(self, root: Path, *, clock=time.time, admission=None, generation=None):
        if not root.is_absolute() or root.is_symlink():
            raise ValueError("private absolute campaign root required")
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        root.chmod(0o700)
        self.root, self.clock = root, clock
        self.admission, self.generation = admission, generation
        self.path = root / "campaign.sqlite3"
        if self.path.is_symlink():
            raise ValueError("symlink ledger rejected")
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS campaign (id INTEGER PRIMARY KEY CHECK(id=1), manifest BLOB NOT NULL, digest TEXT NOT NULL, started REAL);
                CREATE TABLE IF NOT EXISTS operations (id TEXT PRIMARY KEY, owner TEXT NOT NULL, phase TEXT NOT NULL, request_digest TEXT NOT NULL, state TEXT NOT NULL, reservation BLOB NOT NULL, actual BLOB, result BLOB, created REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS notes (sequence INTEGER PRIMARY KEY, owner TEXT NOT NULL, kind TEXT NOT NULL, body BLOB NOT NULL, created REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS operation_sequences (parent TEXT PRIMARY KEY, owner TEXT NOT NULL, document BLOB NOT NULL);
                CREATE TABLE IF NOT EXISTS operation_sequence_claims (child TEXT PRIMARY KEY, generation INTEGER NOT NULL, claimed REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS operation_finished (id TEXT PRIMARY KEY, finished REAL NOT NULL);
            """)
            existing = db.execute("SELECT manifest FROM campaign WHERE id=1").fetchone()
            if existing:
                self._check_admission_mode(json.loads(existing[0]))
        self.path.chmod(0o600)

    def _check_admission_mode(self, manifest):
        from .research_admission import MANIFEST

        if self.admission is not None and manifest.get("schema") != MANIFEST:
            raise ValueError("legacy campaign cannot consume a Launchpad grant")

    @staticmethod
    def controlled(manifest) -> bool:
        """Owner-bound and fenced by campaign control: pause, stop, generation.

        Both a development grant campaign and a product campaign are. The
        development CLI's own campaign (VERSION) is not - it has no control
        surface and runs to completion under the operator's hand.
        """
        from .research_admission import MANIFEST

        return manifest.get("schema") in (MANIFEST, PRODUCT)

    def authority(self, manifest) -> dict:
        """What admits this controlled campaign to dispatch, re-read now.

        A development grant campaign is admitted by its grant, re-verified on
        every call, and carries the grant's expiry. A product campaign is
        admitted by the registration its manifest records; it has no expiry,
        and the only limits on it are the ones its miner set. Registration
        itself is re-read per call by the connection, not here: this is the
        campaign's own authority, and a product campaign's is its manifest.
        """
        from .research_admission import MANIFEST

        schema = manifest.get("schema")
        if schema == MANIFEST:
            return {"kind": "DEVELOPMENT_GRANT", **self._grant(manifest)}
        if schema == PRODUCT:
            _check_product(manifest)
            if self.admission is not None:
                raise ValueError(
                    "a product campaign never consumes a development grant"
                )
            if manifest["admission"]["admission"] == PRACTICE_ADMISSION:
                return {"kind": PRACTICE_ADMISSION, "expires_unix": None}
            if manifest["admission"]["admission"] == HOST_REBUILD_ADMISSION:
                return {"kind": HOST_REBUILD_ADMISSION, "expires_unix": None}
            return {"kind": PRODUCT_ADMISSION, "expires_unix": None}
        raise ValueError("controlled campaign authority required")

    def practice_only(self) -> bool:
        """Whether this campaign was admitted as a practice-only one (Setup's "Practise without
        registering"): it may reserve research and report work and nothing else. Read only.
        """
        with self.db() as db:
            frozen = db.execute("SELECT manifest FROM campaign WHERE id=1").fetchone()
        if frozen is None:
            return False
        manifest = json.loads(frozen[0])
        return (
            manifest.get("schema") == PRODUCT
            and type(manifest.get("admission")) is dict
            and manifest["admission"].get("admission") == PRACTICE_ADMISSION
        )

    def retained_owner(self, owner, *, db=None):
        """Prove retained ownership for cleanup, admitting no further work.

        Expiry or revocation ends the right to spend, never the duty to clean
        up what was already started. For a grant campaign this is the grant's
        own proof; for a product campaign it is the frozen manifest's owner and
        the live control generation.
        """
        from .research_admission import MANIFEST, verify_cleanup_owner

        if db is None:
            with self.db() as connection:
                return self.retained_owner(owner, db=connection)
        row = db.execute("SELECT manifest FROM campaign WHERE id=1").fetchone()
        if row is None:
            raise ValueError("frozen campaign required for cleanup")
        manifest = json.loads(row[0])
        if manifest.get("schema") == MANIFEST:
            return verify_cleanup_owner(self, owner, db=db)
        control = db.execute(
            "SELECT generation FROM launchpad_control WHERE id=1"
        ).fetchone()
        if (
            manifest.get("schema") != PRODUCT
            or manifest.get("owner") != owner
            or self.admission is not None
            or self.root.resolve() != self.root
            or self.generation is None
            or control is None
            or control[0] != self.generation
        ):
            raise ValueError("retained campaign ownership changed")
        _check_product(manifest)
        return manifest

    def assert_reconciling(self, owner, *, db=None):
        """Prove the caller is this campaign's reconcile action; admits no work.

        For a controlled campaign: the retained owner under the live control
        generation (`retained_owner`), with the campaign observed
        `RECONCILING`. `CampaignControl.acquire` sets that, and the reconcile
        action calls it under the campaign's owner lock; a run's first
        dispatch checkpoint leaves it. So a stale or second holder, another
        owner, and a campaign that is running are all refused
        (`ReconcileFenced`). The development CLI's own campaign (VERSION) has
        no control to prove, and nothing is checked.

        Settling a model call whose outcome is unknown
        (`research_agent.settle_uncertain_call`) calls this, and `finish` with
        `reconciling=True` repeats it in the same transaction as the booking,
        as `_reserve` asserts dispatch control in its own (LP-PROD-A).
        """
        if db is None:
            with self.db() as connection:
                return self.assert_reconciling(owner, db=connection)
        row = db.execute("SELECT manifest FROM campaign WHERE id=1").fetchone()
        if row is None:
            raise ReconcileFenced("frozen campaign required")
        if not self.controlled(json.loads(row[0])):
            return
        try:
            self.retained_owner(owner, db=db)
            control = db.execute(
                "SELECT observed FROM launchpad_control WHERE id=1"
            ).fetchone()
        except (ValueError, OSError, sqlite3.Error):
            raise ReconcileFenced("not the campaign's reconcile action") from None
        if control is None or control[0] != "RECONCILING":
            raise ReconcileFenced("not the campaign's reconcile action")

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("PRAGMA synchronous=FULL")
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def _retained_cap(self):
        """`(frozen manifest, retained_bytes cap or NO_BUDGET)`: one small DB read, no walk."""
        with self.db() as db:
            row = db.execute("SELECT manifest FROM campaign WHERE id=1").fetchone()
        # The default matters: a budget that never mentions storage has no
        # storage cap, and `.get` without it would hand a None to the
        # comparison below.
        frozen = json.loads(row[0]) if row else {}
        caps = _caps(frozen) if row else {}
        return frozen, caps.get("retained_bytes", NO_BUDGET)

    def storage_capped(self):
        """Whether the miner capped retained bytes (False: NO_BUDGET). Reads the frozen budget only, never the
        tree: a caller whose only reason to walk again is the cap asks this first (submit latency, 21 Nov 2026).
        """
        return self._retained_cap()[1] is not NO_BUDGET

    #: A storage FAULT this ledger's reconcile walk found (`reconcile_storage`): while it exists, every fast storage
    #: check refuses (`check_storage_fast`), so the symlink tripwire still fails closed without a per-request walk.
    STORAGE_FAULT = "storage-fault.json"

    def reconcile_storage(self):
        """The full walk OFF the request path (the receiver's periodic reconcile): the tree's byte count, or, when the
        walk finds a symlink anywhere in it, a recorded `STORAGE_FAULT` (kept until an operator clears it) and
        ValueError "campaign symlink rejected", exactly as `check_storage` refuses."""
        try:
            return _campaign_bytes(self.root)
        except ValueError:
            fault = self.root / self.STORAGE_FAULT
            if not os.path.lexists(fault):
                with suppress(FileExistsError):
                    descriptor = os.open(
                        fault, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600
                    )
                    with os.fdopen(descriptor, "wb") as stream:
                        stream.write(
                            json.dumps(
                                {
                                    "schema": "carbon.ledger-storage-fault.v1",
                                    "reason": "campaign symlink rejected",
                                },
                                sort_keys=True,
                            ).encode()
                        )
                        stream.flush()
                        os.fsync(stream.fileno())
            raise

    def check_storage_fast(self, additional=0):
        """`check_storage` without walking the tree when the miner set NO retained-bytes cap (the door's owners): a
        recorded storage fault (`reconcile_storage`) refuses as the walk would ("campaign symlink rejected"); a CAPPED
        ledger walks exactly as before (its limit stays exact). Returns the walked size, or None when nothing walked
        (live 116 21 Nov 2026: the per-submit walk was 4.5 s typical, 40 s worst, the whole submit's bulk).
        """
        if type(additional) is not int or additional < 0:
            raise ValueError("nonnegative storage admission required")
        if os.path.lexists(self.root / self.STORAGE_FAULT):
            raise ValueError("campaign symlink rejected")
        if self.storage_capped():
            return self.check_storage(additional)
        return None

    def check_storage(self, additional=0):
        if type(additional) is not int or additional < 0:
            raise ValueError("nonnegative storage admission required")
        size = _campaign_bytes(self.root)
        # Leave one MiB for SQLite pages and cancellation/status metadata.
        frozen, cap = self._retained_cap()
        if cap is not NO_BUDGET and size + additional + 1024**2 > cap:
            raise LedgerRefusal(
                "miner budget: retained_bytes",
                code=MINER_CEILING_REACHED,
                dimension="retained_bytes",
                basis=manifest_basis(frozen),
                used=size,
                requested=additional + 1024**2,
                ceiling=cap,
                refused_at="storage_check",
            )
        return size

    def freeze(self, manifest):
        from .research_admission import MANIFEST

        if type(manifest) is not dict or manifest.get("schema") not in {
            VERSION,
            DIRECT_AGENT,
            MANIFEST,
            PRODUCT,
        }:
            raise ValueError("versioned campaign manifest required")
        self._check_admission_mode(manifest)
        if manifest["schema"] == MANIFEST:
            self._grant(manifest)
        else:
            _check_budget(manifest)
        if manifest["schema"] == PRODUCT:
            if self.admission is not None:
                raise ValueError(
                    "a product campaign never consumes a development grant"
                )
            _check_product(manifest)
        if manifest["schema"] == DIRECT_AGENT:
            _check_direct_agent(manifest)
        else:
            for key in (
                "campaign_id",
                "implementation",
                "objective",
                "sampling",
                "control",
                "selection",
                "replica_policy",
                "provider",
                "owner",
            ):
                if not manifest.get(key):
                    raise ValueError("incomplete prospective campaign manifest")
        payload = canonical(manifest)
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT manifest FROM campaign WHERE id=1").fetchone()
            if old:
                if old[0] != payload:
                    raise ValueError("campaign freeze conflict")
            else:
                db.execute(
                    "INSERT INTO campaign VALUES(1,?,?,NULL)",
                    (payload, digest(payload)),
                )
        return digest(payload)

    def _grant(self, manifest):
        if self.admission is None:
            raise ValueError("trusted Launchpad admission required")
        doc = self.admission.verify(
            root=self.root,
            principal=manifest["principal"],
            runtime=manifest["runtime"],
            now=self.clock(),
        )
        if (
            manifest.get("grant") != self.admission.binding()
            or manifest["campaign_id"] != doc["campaign_id"]
            or manifest["authority"] != doc["authority"]
            or manifest["ceilings"] != doc["ceilings"]
            or manifest["elapsed_seconds"] != doc["elapsed_seconds"]
        ):
            raise ValueError("campaign differs from grant")
        return doc

    def checkpoint(self):
        with self.db() as db:
            row = db.execute("SELECT manifest FROM campaign WHERE id=1").fetchone()
        if row:
            self._check_admission_mode(json.loads(row[0]))
        if row and self.controlled(json.loads(row[0])):
            from .research_control import CampaignControl

            self.authority(json.loads(row[0]))
            CampaignControl(self).checkpoint(self.generation)

    def _usage(self, db):
        used = dict.fromkeys(DIMENSIONS, 0)
        for reserved, actual in db.execute("SELECT reservation,actual FROM operations"):
            # A reconciled final actual vector replaces, never adds to, reservation.
            for key, value in json.loads(
                actual if actual is not None else reserved
            ).items():
                used[key] += value
        return used

    def room(self, key, *, phase="research"):
        """What the miner's own cap on `key` still admits for one reservation
        in `phase`: the cap less what is used (a settled actual, else its
        reservation) and the final-phase reserve a research reservation keeps
        back, as `reserve` counts it; None when the miner set no cap on it.
        Read only; it refuses nothing (G1, `research_agent.REQUEST_HOLD_FIT_V1`)."""
        with self.db() as db:
            frozen = db.execute("SELECT manifest FROM campaign WHERE id=1").fetchone()
            if frozen is None:
                return None
            manifest = json.loads(frozen[0])
            cap = _caps(manifest).get(key, NO_BUDGET)
            if cap is NO_BUDGET:
                return None
            headroom = (
                _final_reserve(manifest).get(key, 0) if phase == "research" else 0
            )
            return max(0, cap - self._usage(db)[key] - headroom)

    def reserve(self, identity, *, owner, phase, request, resources):
        from .research_control import DispatchPaused

        while True:
            self.checkpoint()
            try:
                return self._reserve(
                    identity,
                    owner=owner,
                    phase=phase,
                    request=request,
                    resources=resources,
                )
            except DispatchPaused:
                continue

    def _reserve(self, identity, *, owner, phase, request, resources):
        if phase not in {"research", "final", "selection", "report"}:
            raise ValueError("invalid campaign phase")
        for value in (identity, owner):
            if (
                type(value) is not str
                or not 1 <= len(value) <= 128
                or not value.isascii()
            ):
                raise ValueError("bounded identity required")
        resources = _vector(resources)
        fingerprint = digest(canonical(request))
        now = self.clock()
        if not math.isfinite(now):
            raise ValueError("invalid clock")
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            frozen = db.execute(
                "SELECT manifest,started FROM campaign WHERE id=1"
            ).fetchone()
            if frozen is None:
                raise ValueError("freeze before dispatch")
            manifest = json.loads(frozen[0])
            self._check_admission_mode(manifest)
            if manifest.get("schema") == DIRECT_AGENT and owner != manifest["owner"]:
                raise ValueError("direct agent campaign owner differs")
            caps, elapsed = _caps(manifest), _elapsed(manifest)
            expiry = None
            controlled = self.controlled(manifest)
            if controlled:
                from .research_control import CampaignControl

                grant = self.authority(manifest)
                if grant["kind"] == PRACTICE_ADMISSION and phase not in PRACTICE_PHASES:
                    # Practice-only: research and reports, nothing else.
                    raise RegistrationRequired()
                if owner != manifest["owner"]:
                    raise ValueError("authenticated campaign owner differs")
                # Same transaction as the dispatch reservation: a concurrent
                # pause/stop is ordered before or after this admission.
                CampaignControl.assert_dispatch(db, self.generation)
                expiry = grant["expires_unix"]
            old = db.execute(
                "SELECT owner,phase,request_digest,state,reservation,result FROM operations WHERE id=?",
                (identity,),
            ).fetchone()
            if old:
                if old[:3] != (owner, phase, fingerprint) or old[4] != canonical(
                    resources
                ):
                    raise ValueError("operation replay conflict")
                return {
                    "dispatch": False,
                    "state": old[3],
                    "result": json.loads(old[5]) if old[5] else None,
                }
            started = frozen[1]
            if started is None:
                started = now
            if elapsed is NO_BUDGET:
                # An uncapped campaign has no wall clock of its own; a
                # development grant's expiry, where one exists, still applies.
                deadline = expiry
            else:
                deadline = (
                    min(started + elapsed, expiry) if expiry else started + elapsed
                )
            basis = manifest_basis(manifest)

            def out_of_time(message, requested):
                # The campaign's own time: its elapsed budget, or the
                # development grant's expiry where that is sooner.
                return LedgerRefusal(
                    message,
                    code=MINER_CEILING_REACHED,
                    dimension=ELAPSED_DIMENSION,
                    basis=basis,
                    used=math.floor(now - started),
                    requested=requested,
                    ceiling=None if elapsed is NO_BUDGET else elapsed,
                )

            if now < started:
                # A clock that ran backwards is not a limit; the text is the
                # historical one, the type the plain ValueError it was.
                raise ValueError("campaign elapsed-time exhausted or clock regressed")
            if deadline is not None and now >= deadline:
                raise out_of_time(
                    "campaign elapsed-time exhausted or clock regressed", 0
                )
            if controlled and resources.get("provider_attempts", 0):
                if deadline is not None and now + 120 > deadline:
                    raise out_of_time(
                        "provider timeout cannot fit remaining grant", 120
                    )
                pending = db.execute(
                    "SELECT reservation FROM operations WHERE state='RESERVED'"
                ).fetchall()
                if any(
                    json.loads(row[0]).get("provider_attempts", 0) for row in pending
                ):
                    raise ValueError(
                        "unknown provider metering; reconcile before dispatch"
                    )
            # Carbon's own evaluation work keeps its per-worker ceiling. The
            # miner's research has none (owner direction): its only bounds are
            # the ones the miner set, applied below.
            if (
                phase != "research"
                and resources.get("numerical_milliseconds", 0) > 720000
            ):
                raise ValueError(
                    "per-worker productive plus validation/cleanup ceiling"
                )
            if resources.get("numerical_milliseconds", 0) > 0:
                # No deadline is a supported state: a miner who set no elapsed
                # budget has no wall clock for a worker to fit inside.
                if (
                    deadline is not None
                    and now + resources["numerical_milliseconds"] / 1000 > deadline
                ):
                    raise out_of_time(
                        "worker cannot fit remaining elapsed time",
                        _whole_seconds(resources["numerical_milliseconds"] / 1000),
                    )
                active = db.execute(
                    "SELECT reservation FROM operations WHERE state='RESERVED'"
                ).fetchall()
                if any(
                    json.loads(row[0]).get("numerical_milliseconds", 0) > 0
                    for row in active
                ):
                    raise ValueError("one numerical worker; reconcile active operation")
            used = self._usage(db)
            reserve = _final_reserve(manifest)
            for key in DIMENSIONS:
                want = resources.get(key, 0)
                # Carbon's own shared reference service. Always applied, because
                # it protects Carbon's infrastructure rather than the miner's
                # money, and reported under its own name so the two are never
                # confused for one another.
                service = SERVICE_LIMITS.get(key)
                if service is not None and used[key] + want > service:
                    raise LedgerRefusal(
                        "carbon service capacity: " + key,
                        code=CARBON_SERVICE_CAPACITY,
                        dimension=key,
                        basis="carbon_service",
                        used=used[key],
                        requested=want,
                        ceiling=service,
                    )
                cap = caps.get(key, NO_BUDGET)
                if cap is NO_BUDGET:
                    # No budget is a supported state, so the check is skipped
                    # rather than satisfied against a stand-in number.
                    continue
                headroom = reserve.get(key, 0) if phase == "research" else 0
                if controlled and key == "final_replicas":
                    # Preserve unspent final slots; consumed slots are already in
                    # used. Numerical and monetary reserves remain conservative.
                    headroom = max(0, headroom - used[key])
                if used[key] + want + headroom > cap:
                    raise LedgerRefusal(
                        "miner budget: " + key,
                        code=MINER_CEILING_REACHED,
                        dimension=key,
                        basis=basis,
                        used=used[key],
                        requested=want + headroom,
                        ceiling=cap,
                    )
            db.execute("UPDATE campaign SET started=? WHERE id=1", (started,))
            db.execute(
                "INSERT INTO operations VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    identity,
                    owner,
                    phase,
                    fingerprint,
                    "RESERVED",
                    canonical(resources),
                    None,
                    None,
                    now,
                ),
            )
        return {"dispatch": True, "state": "RESERVED", "result": None}

    def reserve_sequence(self, parent, *, owner, scope, children):
        from .research_sequences import reserve_sequence

        return reserve_sequence(
            self, parent, owner=owner, scope=scope, children=children
        )

    def claim_sequence_child(self, parent, *, owner, ordinal):
        from .research_sequences import claim_sequence_child

        return claim_sequence_child(self, parent, owner=owner, ordinal=ordinal)

    def cancel_sequence_held(self, parent, *, owner):
        from .research_sequences import cancel_sequence_held

        return cancel_sequence_held(self, parent, owner=owner)

    def sequence_status(self, parent, *, owner):
        from .research_sequences import sequence_status

        return sequence_status(self, parent, owner=owner)

    def settle_sequence(self, parent, *, owner):
        from .research_sequences import settle_sequence

        return settle_sequence(self, parent, owner=owner)

    def finish(self, identity, *, owner, state, actual, result, reconciling=False):
        # FAILED_MINER: the miner's own program was observed to fail (its
        # allowance elapsed, OOM kill, nonzero exit, refused output). Distinct
        # from FAILED_INFRA, which is Carbon's or the host's; both keep the
        # full reservation. `reconciling`: only the campaign's reconcile
        # action may book this (`assert_reconciling`, same transaction).
        if state not in {"SUCCEEDED", "FAILED_INFRA", "FAILED_MINER", "CANCELLED"}:
            raise ValueError("terminal state required")
        actual = _vector(actual)
        body = canonical(result)
        if len(body) > 1024**2:
            raise ValueError("bounded result required")
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if reconciling:
                self.assert_reconciling(owner, db=db)
            if db.execute(
                "SELECT 1 FROM operation_sequences WHERE parent=?", (identity,)
            ).fetchone():
                raise ValueError("sequence parent requires child-derived settlement")
            old = db.execute(
                "SELECT owner,state,reservation,actual,result,phase FROM operations WHERE id=?",
                (identity,),
            ).fetchone()
            if old is None or old[0] != owner:
                raise ValueError("operation unavailable")
            if old[1] != "RESERVED":
                if (old[1], old[3], old[4]) == (state, canonical(actual), body):
                    return
                raise ValueError("terminal conflict")
            reserved = json.loads(old[2])
            if set(actual) != set(reserved):
                raise ValueError(
                    "reconcile every reserved dimension; unknown is not zero"
                )
            # The miner's own research is metered, not capped (owner
            # direction): its time and retained bytes are recorded as used,
            # however large. Everything else - Carbon's evaluation work, and
            # every attempt counter - still may not exceed its reservation.
            metered = (
                {"numerical_milliseconds", "retained_bytes"}
                if old[5] == "research"
                else set()
            )
            if any(actual[k] > reserved[k] for k in actual if k not in metered):
                raise ValueError(
                    "reservation exceeded; retain unresolved charge and stop"
                )
            # Attempts/trials count even if execution failed or was cancelled.
            for key in (
                "provider_attempts",
                "research_trials",
                "final_replicas",
                "epochs",
            ):
                if actual.get(key, 0) != reserved.get(key, 0):
                    raise ValueError("attempt counters cannot be refunded")
            db.execute(
                "UPDATE operations SET state=?,actual=?,result=? WHERE id=?",
                (state, canonical(actual), body, identity),
            )
            # When it settled, beside the operation: what a run took from its
            # reservation, for the miner's own view (M1 E2E U45). Kept apart
            # so the operations table's columns stay as they were.
            db.execute(
                "INSERT OR IGNORE INTO operation_finished VALUES(?,?)",
                (identity, self.clock()),
            )

    def operation_times(self, *, owner):
        """{operation id: (created, finished or None)} for this owner's
        operations, in the ledger's own clock; finished is None while one
        is reserved, or for one settled before finishing was recorded."""
        with self.db() as db:
            return {
                row[0]: (row[1], row[2])
                for row in db.execute(
                    "SELECT o.id,o.created,f.finished FROM operations o "
                    "LEFT JOIN operation_finished f ON f.id=o.id WHERE o.owner=?",
                    (owner,),
                )
            }

    def operation_state(self, identity, *, owner):
        """This owner's operation state, or None when it has no such operation."""
        with self.db() as db:
            row = db.execute(
                "SELECT state FROM operations WHERE id=? AND owner=?",
                (identity, owner),
            ).fetchone()
        return None if row is None else row[0]

    def note(self, *, owner, kind, body):
        if kind not in {
            "hypothesis",
            "decision",
            "capability_request",
            "refusal",
            "operational_error",
            "security_incident",
            "notebook",
        }:
            raise ValueError("unknown note kind")
        payload = canonical(body)
        self.check_storage(2 * len(payload) + 65536)
        if (
            type(owner) is not str
            or len(owner) > 128
            or not owner
            or len(payload) > 65536
        ):
            raise ValueError("bounded note required")
        with self.db() as db:
            db.execute(
                "INSERT INTO notes(owner,kind,body,created) VALUES(?,?,?,?)",
                (owner, kind, payload, self.clock()),
            )

    def status(self, *, owner):
        with self.db() as db:
            campaign = db.execute(
                "SELECT digest,started,manifest FROM campaign WHERE id=1"
            ).fetchone()
            operations = [
                {
                    "id": row[0],
                    "phase": row[1],
                    "state": row[2],
                    "reservation": json.loads(row[3]),
                    "actual": json.loads(row[4]) if row[4] else None,
                    "result": json.loads(row[5]) if row[5] else None,
                }
                for row in db.execute(
                    "SELECT id,phase,state,reservation,actual,result FROM operations WHERE owner=? ORDER BY created,id",
                    (owner,),
                )
            ]
            notes = [
                {"sequence": row[0], "kind": row[1], "body": json.loads(row[2])}
                for row in db.execute(
                    "SELECT sequence,kind,body FROM notes WHERE owner=? ORDER BY sequence",
                    (owner,),
                )
            ]
            return {
                "campaign_digest": campaign[0] if campaign else None,
                "started_unix": campaign[1] if campaign else None,
                # The miner's own budget, reported as they set it. `None` means
                # they set none, which is a state rather than a missing value.
                "budget": (
                    json.loads(campaign[2]).get("ceilings") if campaign else None
                ),
                "elapsed_limit_seconds": (
                    json.loads(campaign[2]).get("elapsed_seconds") if campaign else None
                ),
                # Carbon's infrastructure capacity, named separately so it can
                # never read as a cap on the miner's own resources.
                "carbon_service_limits": dict(SERVICE_LIMITS),
                "used": self._usage(db),
                "operations": operations,
                "notes": notes,
            }
