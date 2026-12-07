"""Two grade lanes per grading host (owner 15 Nov 2026, ledger "Yes"; Lead 10:0x CST; Validator-Motor F1-F4 09:55).

Today one host-wide flock (`receipt_job.GRADING_LOCK`) lets one official round run per host at a time. This module lets
a door whose version a values row allows, on a host whose execution record lists two disjoint core sets, hold ONE of two
lanes instead, so two rounds run at once on separate cores. Nothing else changes order: the host's waiting list
(`direct_intake._WorkLock`) decides who may try, exactly as before.

**Fail closed to one lane.** A door runs in two-lane mode only when ALL of these hold (`door_lanes`); otherwise it holds
EVERY lane for each round, which is today's single host lock, so it never runs next to anyone:

1. `REGISTRY` has the row ``"<challenge> <version>": {"lanes": 2}`` (a values-only path; no file, no row, any other
   value = one lane); a row may also name ``"networks"`` (`ROW_NETWORKS`), and then only a door bound to one of them
   (its ``CARBON_CHAIN_NETWORK``) reads it: any other door, mainnet included, gets one lane (owner
   N-EXAM-PROOF-CONCURRENT-GPUYARD, 29 Nov 2026: two lanes for the testnet N-exam proof only);
2. the host's execution record (`host_execution.HostExecutionRecord`, schema v2) lists at least two lane cpusets,
   pairwise disjoint and of one size;
3. no core shares an SMT sibling with a core of another lane (the kernel's ``thread_siblings_list``; F1). A sibling list
   that cannot be read is not proof, so it fails closed.

**Per-lane cores.** The held lane is bound for the round (`bound`, a ContextVar read by
`host_execution.resolve_cpuset`), so every container the round starts is pinned to that lane's cores and its controls
check compares against them. The lane and its cpuset go into the door's in-flight record.

**Lane core pinning is the timing protection (owner, 17 Nov 2026).** Each lane times its candidate on its own pinned
cores only. There is no host-wide or box-wide timing gate: no lane waits for another lane's container, a speed stage
included, and none is re-run alone. The carrier
identities of the single-design speed calls (`TIMING_IDENTITY_PREFIXES`) and `timing_exclusive` only mark an op as a
timing stage (its grade's session is closed first); they take no gate.

**Not ruled here.** Whether a wall stop counts as the model's result is the grader's rule (`auto_grade._wall_counted`:
judged on the lane's own cores). Two lanes go live only with the owner's values row; this module sets no threshold.
"""

from __future__ import annotations

import json
import os
import threading
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

REGISTRY = (
    Path(__file__).resolve().parents[2]
    / "scripts"
    / "validator_host_classes"
    / "grade_lanes.json"
)
SCHEMA = "carbon.exam.grade-lanes.v1"
#: The most lanes a values row may ask for (the owner's pick: two).
MAX_LANES = 2
#: The chain networks a values row may name in ``"networks"`` (`carbon.chain.models`): a row naming some applies only to
#: a door bound to one of them.
ROW_NETWORKS = ("testnet", "finney", "localnet")
#: The most REMOTE lanes (`carbon.reconstruction.remote_lane`) a values row may ask for, beside the local ones: lane
#: indices ``MAX_LANES`` onwards. A one-lane round holds them too (`ALL_LANES`), so it never runs beside a remote round.
#: Two remote boxes x 4 lanes (owner's FSN1 + HEL1 acceptance, 16 Nov 2026; CV-Motor L12464): operational, not science.
MAX_REMOTE_LANES = 8
ALL_LANES = MAX_LANES + MAX_REMOTE_LANES
#: Lane 0's lock is the host's existing official-grading lock (`receipt_job.GRADING_LOCK`), so every reader of "is the
#: host grading" keeps working; lane k >= 1 has its own file beside it.
LANE_LOCK = "official-grading.lane-{index}.lock"
#: Who holds a lane, and in which mode (one file per held lane, written after the lock is taken).
LANE_HOLDER = "official-grading.lane-{index}.holder"
#: The carrier identities of TIMING stages: the single-design speed calls (`lean_recipe_retention._single_call_raw`
#: names its operation ``single-call-<digest>``). They mark the op as a timing stage (`is_timing_identity`); no gate.
TIMING_IDENTITY_PREFIXES = ("single-call-",)
#: Where the kernel reports CPU topology.
SYS_CPU = Path("/sys/devices/system/cpu")
#: The mode a holder records: a lane-aware door in two-lane mode.
TWO_LANE_MODE = "lanes-2"
ONE_LANE_MODE = "lanes-1"


def _log(event, **fields):
    # a log line never stops grading
    with suppress(Exception):
        from carbon.battery.intake import log

        log(event, **fields)


def _bound_network():
    """The chain network this door process is bound to: ``CARBON_CHAIN_NETWORK``, testnet when unset or empty (the
    same rule as `carbon.chain.models.CARBON_NETWORK`, read here so this module imports nothing new).
    """
    return os.environ.get("CARBON_CHAIN_NETWORK") or "testnet"


def _row(challenge_id, version, path):
    """The well-formed values row of ``"<challenge_id> <version>"`` (``{"lanes": n}``, optionally with
    ``"remote_lanes": m`` and ``"networks": [...]``) that applies to this door, or None. A row naming networks applies
    only to a door bound to one of them; a malformed list is no row (one lane)."""
    document = json.loads(Path(REGISTRY if path is None else path).read_bytes())
    if type(document) is not dict or document.get("schema") != SCHEMA:
        return None
    row = (document.get("rows") or {}).get(f"{challenge_id} {version}")
    if type(row) is not dict:
        return None
    if set(row) - {"networks"} not in ({"lanes"}, {"lanes", "remote_lanes"}):
        return None
    if "networks" in row:
        networks = row["networks"]
        if (
            type(networks) is not list
            or not networks
            or len(set(networks)) != len(networks)
            or any(network not in ROW_NETWORKS for network in networks)
            or _bound_network() not in networks
        ):
            return None
    lanes = row["lanes"]
    if type(lanes) is not int or not 1 <= lanes <= MAX_LANES:
        return None
    remote = row.get("remote_lanes", 0)
    if type(remote) is not int or not 0 <= remote <= MAX_REMOTE_LANES:
        return None
    return row


def registered_lanes(challenge_id, version, *, path=None):
    """The lane count the values row of ``"<challenge_id> <version>"`` allows: 2 only for a well-formed row
    ``{"lanes": 2}`` (with or without ``"remote_lanes"``), else 1. Never raises."""
    try:
        row = _row(challenge_id, version, path)
        return 1 if row is None else row["lanes"]
    except Exception:  # noqa: BLE001 - one lane, never a failure
        return 1


def registered_remote_lanes(challenge_id, version, *, path=None):
    """The REMOTE lane count the values row of ``"<challenge_id> <version>"`` allows: ``"remote_lanes"`` of a
    well-formed row, else 0. Never raises."""
    try:
        row = _row(challenge_id, version, path)
        return 0 if row is None else row.get("remote_lanes", 0)
    except Exception:  # noqa: BLE001 - no remote lane, never a failure
        return 0


def lane_lock_name(index):
    """The lock file of lane ``index`` (lane 0 is the host's existing grading lock)."""
    from carbon.backbone_catalog.receipt_job import GRADING_LOCK

    if type(index) is not int or index < 0:
        raise ValueError("grade_lane_index_invalid")
    return GRADING_LOCK if index == 0 else LANE_LOCK.format(index=index)


def _cores(value):
    from carbon.reconstruction.host_execution import parse_cpuset

    return set(parse_cpuset(value))


def siblings_inside(cpusets, *, sys_cpu=None):
    """Whether every core of every lane is online and shares an SMT sibling with no core outside its own lane (F1).
    Anything unreadable is not proof: False."""
    root = SYS_CPU if sys_cpu is None else Path(sys_cpu)
    try:
        lanes = [_cores(value) for value in cpusets]
        for own in lanes:
            for core in sorted(own):
                base = root / f"cpu{core}"
                if not base.is_dir():
                    return False
                online = base / "online"
                if online.exists() and online.read_text().strip() != "1":
                    return False
                siblings = _cores(
                    (base / "topology" / "thread_siblings_list").read_text().strip()
                )
                if not siblings <= own:
                    return False
        return True
    except Exception:  # noqa: BLE001 - not proof
        return False


def door_lanes(challenge_id, version, *, registry=None, host_root=None, sys_cpu=None):
    """The lane cpusets a door of ``"<challenge_id> <version>"`` grades with: a tuple of two or more when two-lane mode
    holds (see the module docstring), else ``()`` (one lane: every round holds every lane, today's behaviour). Says
    which, and why, once. Never raises."""
    reason = None
    lanes = ()
    try:
        if registered_lanes(challenge_id, version, path=registry) < 2:
            reason = "no_values_row"
        else:
            from carbon.reconstruction.host_execution import HostExecutionRecord
            from carbon.reconstruction.worker.accelerator_runtime import HOST_ROOT

            record = HostExecutionRecord.load(
                HOST_ROOT if host_root is None else host_root
            )
            listed = () if record is None else record.lanes
            if len(listed) < 2:
                reason = "no_host_lanes"
            elif not siblings_inside(listed[:MAX_LANES], sys_cpu=sys_cpu):
                reason = "smt_siblings_shared_or_unreadable"
            else:
                lanes = tuple(listed[:MAX_LANES])
    except Exception as failure:  # noqa: BLE001 - one lane, never a failure
        reason = f"unreadable:{type(failure).__name__}"
        lanes = ()
    _log(
        "grade_lanes",
        lanes=max(1, len(lanes)),
        cpusets=list(lanes),
        reason=reason,
    )
    return lanes


def door_remote_lanes(
    challenge_id,
    version,
    *,
    registry=None,
    host_root=None,
    sys_cpu=None,
    state_root=None,
):
    """The REMOTE lanes (`remote_lane.RemoteSpec`) a door of ``"<challenge_id> <version>"`` may also grade on, only in
    two-lane mode (`door_lanes`): the door's OWN record (``remote-grade-lanes.json`` in its state root ``state_root``:
    that door alone, e.g. a scratch door, every lane it lists), else the host's record with ``"remote_lanes"`` in the
    version's values row (the first that many). Else ``()``. Says which, and why, once. Never raises.
    """
    reason = None
    remote = ()
    try:
        from carbon.reconstruction import remote_lane
        from carbon.reconstruction.worker.accelerator_runtime import HOST_ROOT

        own = (
            remote_lane.load(state_root)
            if state_root is not None
            # a door whose state root IS the host root has no record of its own: the host's needs the values row
            and Path(state_root).resolve()
            != Path(HOST_ROOT if host_root is None else host_root).resolve()
            else ()
        )
        wanted = registered_remote_lanes(challenge_id, version, path=registry)
        if not door_lanes(
            challenge_id,
            version,
            registry=registry,
            host_root=host_root,
            sys_cpu=sys_cpu,
        ):
            reason = "not_two_lane_mode"
        elif own:
            remote = own
            reason = "door_record"
        elif wanted < 1:
            reason = "no_values_row"
        else:
            listed = remote_lane.load(host_root)
            if not listed:
                reason = "no_remote_record"
            else:
                remote = tuple(listed[:wanted])
    except Exception as failure:  # noqa: BLE001 - no remote lane, never a failure
        reason = f"unreadable:{type(failure).__name__}"
        remote = ()
    _log(
        "grade_remote_lanes",
        lanes=len(remote),
        hosts=[spec.docker_host for spec in remote],
        reason=reason,
    )
    return remote


def door_remote_only(state_root):
    """Whether the door's OWN remote record (in ``state_root``) asks for its remote lanes alone (``"only": true``)."""
    if state_root is None:
        return False
    try:
        from carbon.reconstruction import remote_lane

        specs, only = remote_lane.load_record(state_root)
        return bool(specs) and only
    except Exception:  # noqa: BLE001 - unreadable: not remote-only
        return False


@dataclass(frozen=True)
class Lane:
    """The lane a round holds: its index, its cores, and the host lock directory its gates live in. A REMOTE lane
    (`carbon.reconstruction.remote_lane`) also names its daemon (``docker_host``, ssh) and the path under which inputs
    may be mirrored there (``stage_root``); its cores are the remote machine's."""

    index: int
    cpuset: str
    lock_dir: str
    docker_host: str | None = None
    stage_root: str | None = None


_BOUND: ContextVar[Lane | None] = ContextVar("carbon_grade_lane", default=None)
_EXCLUSIVE: ContextVar[bool] = ContextVar(
    "carbon_grade_lane_timing_exclusive", default=False
)


def current():
    """The lane the running round holds, or None (one-lane mode, or outside a round)."""
    return _BOUND.get()


def bind(lane):
    """Bind ``lane`` for the calling context; returns the token for `unbind`."""
    if lane is not None and type(lane) is not Lane:
        raise TypeError("grade_lane_invalid")
    return _BOUND.set(lane)


def unbind(token):
    _BOUND.reset(token)


@contextmanager
def bound(lane):
    token = bind(lane)
    try:
        yield lane
    finally:
        unbind(token)


#: The running round's lane releaser (`direct_intake._Taking`), or None: offered by a BUILD round of a door whose
#: rounds of both kinds overlap, while it holds a LOCAL lane (`released`), and by every GRADE round of a parallel door
#: (`given_back`: its commit-turn wait).
_RELEASER: ContextVar = ContextVar("carbon_grade_lane_releaser", default=None)
#: What must happen just before a round gives its lane back for its commit-turn wait (`before_give_back`): the grade's
#: own sampler takes its stop sample on the lane it ran on.
_GIVE_BACK: ContextVar = ContextVar("carbon_grade_lane_give_back", default=())
#: Per thread: the seconds it has spent waiting for a lane re-take or a build machine's slot (`timed_wait`), ever
#: increasing. A construction's total deadline adds back the part spent since it started (`waited_seconds`): Carbon's
#: queue, never the miner's time (live 116, 18 Nov 2026: 18 builds SUCCEEDED, then construction_total_deadline_reached
#: after a 51 min lane re-take).
_WAITED = threading.local()


def waited_seconds():
    """The calling thread's seconds spent waiting for a lane or a slot so far (`timed_wait`)."""
    return getattr(_WAITED, "total", 0.0)


@contextmanager
def timed_wait():
    """Around a wait for a lane or a build machine's slot: its seconds go into `waited_seconds`."""
    import time

    began = time.monotonic()
    try:
        yield
    finally:
        _WAITED.total = waited_seconds() + (time.monotonic() - began)


def credit_wait(seconds):
    """Carbon's own ``seconds`` the calling thread spent before a candidate program started (its staging, container
    and box setup), into `waited_seconds`: a construction's total deadline adds them back, as it adds a lane or slot
    wait (owner BUILD-WALL-FULL-648-FROM-PROGRAM-START-REBUILD-3: setup never eats the miner's wall).
    """
    if type(seconds) in (int, float) and seconds > 0:
        _WAITED.total = waited_seconds() + seconds


#: The ledger operation the calling context runs (`running_op`), or None.
_OP_IDENTITY: ContextVar = ContextVar("carbon_grade_lane_op", default=None)
#: This process's operations waiting for a lane re-take or a build machine's slot, with how many waits each
#: (`waiting_for`): RESERVED in the ledger, but not running (Lead, 18 Nov 2026: the board counted them as building).
#: V2 (18 Nov 2026): only box-SLOT waits mark an op waiting (a lane re-take does not; it only stops its deadline clock).
_WAITING_OPS: dict = {}
_WAITING_LOCK = threading.Lock()


@contextmanager
def running_op(identity):
    """Name the ledger operation the calling context runs, for `waiting_for` (research_carrier's op)."""
    token = _OP_IDENTITY.set(identity if type(identity) is str else None)
    try:
        yield
    finally:
        _OP_IDENTITY.reset(token)


@contextmanager
def waiting_for(identity=None):
    """Around a wait of operation ``identity`` (default: the calling context's `running_op`) for a lane or a slot:
    it is in `waiting_ops` meanwhile. Nothing outside a named operation."""
    identity = _OP_IDENTITY.get() if identity is None else identity
    if type(identity) is not str:
        yield
        return
    with _WAITING_LOCK:
        _WAITING_OPS[identity] = _WAITING_OPS.get(identity, 0) + 1
    try:
        yield
    finally:
        with _WAITING_LOCK:
            left = _WAITING_OPS.pop(identity, 1) - 1
            if left > 0:
                _WAITING_OPS[identity] = left


def waiting_ops():
    """The operations of this process now waiting for a lane re-take or a build machine's slot (`waiting_for`)."""
    with _WAITING_LOCK:
        return frozenset(_WAITING_OPS)


def _retake(releaser):
    with timed_wait():
        return releaser.retake()


def offer_releaser(releaser):
    """Offer ``releaser`` (``release()``: give the round's lane and round slot back; ``retake()``: hold a local lane
    again, never returning without one, and return it) to the calling context's ops; returns the token for
    `withdraw_releaser`."""
    return _RELEASER.set(releaser)


def withdraw_releaser(token):
    _RELEASER.reset(token)


@contextmanager
def released():
    """Option A (Lead 17 Nov 2026): around one op that runs on a REMOTE GPU build box (its slot wait included), the
    round gives its LOCAL lane back so the door's other rounds grade on it, and holds a local lane again once the op
    has ended, on every exit path (a failed build included), before the op's error leaves and before the round's next
    op: its local inference and timing containers stay laned. Meanwhile the round's binding is KEPT: the op's
    containers run on its slot's machine and cores (`remote_gpu_build.cpuset` comes first). Nothing changes outside a
    round that offers a releaser, or on a REMOTE grade lane."""
    releaser = _RELEASER.get()
    lane = _BOUND.get()
    # a build round that started LANELESS (`direct_intake._Taking._enter_laneless`): no lane to give back; it holds a
    # local lane after the op (its local part), exactly as a round that gave one back
    laneless = _laneless(releaser, lane)
    if not laneless and (
        releaser is None
        or lane is None
        or lane.docker_host is not None
        # a GRADE round's releaser serves its commit-turn wait only (`given_back`), never an op
        or getattr(releaser, "any_lane", False)
    ):
        yield
        return
    try:
        # inside the try: a release that fails part way still ends with a lane held again (`retake` takes both states)
        releaser.release()
        yield
    finally:
        # `retake` never returns without a lane held (V2 B1): the round never goes on bound to the lane it gave back
        _BOUND.set(_retake(releaser))


def _laneless(releaser, lane):
    """Whether the calling round is a BUILD round holding no lane now (started laneless, or its lane out)."""
    return (
        releaser is not None
        and lane is None
        and getattr(releaser, "_released", False) is True
        and not getattr(releaser, "any_lane", False)
    )


def take_lane_if_laneless():
    """A build round holding no lane now (`_laneless`) holds a LOCAL lane (`retake`: the builds' reserved lane first,
    never on without one) and keeps it for the rest of the round; returns the bound lane (None outside such a round).
    Called wherever this host's cores are chosen (`host_execution.resolve_cpuset`, `laned`), so no container of a
    laneless build round ever lands on cores a grade lane holds."""
    releaser = _RELEASER.get()
    if _laneless(releaser, _BOUND.get()):
        _BOUND.set(_retake(releaser))
    return _BOUND.get()


@contextmanager
def laned():
    """Around an op that runs on THIS host (owner, 17 Nov 2026): a build round holding no lane holds a LOCAL lane first
    (`take_lane_if_laneless`). Every other round: nothing."""
    take_lane_if_laneless()
    yield


@contextmanager
def before_give_back(callback):
    """Call ``callback()`` just before the calling context gives its lane back for a commit-turn wait (`given_back`)."""
    token = _GIVE_BACK.set((*_GIVE_BACK.get(), callback))
    try:
        yield
    finally:
        _GIVE_BACK.reset(token)


@contextmanager
def given_back():
    """(a) (Lead 17 Nov 2026): around a GRADE round's commit-turn wait (`grade_sequencer._Task.turn`) the round gives its
    lane (local OR remote) and round slot back, so the door grades on it meanwhile (a finished grade used to sit on its
    lane behind every earlier grade's long run), and holds a lane again before the wait returns (`retake`: the same
    lane, else one of the same machine, never another class, so a crown repeat after the turn runs where the grade
    ran; never on without one, V2 B1). The grade's own work on its lane has ended before this: its
    session container is removed first (the caller), and each `before_give_back` callback (the grade sampler's stop
    sample) runs first. Nothing changes outside a round that offers a releaser able to take any lane, or when a
    callback fails (the round then keeps its lane: never a lane given back mid-observation).
    """
    releaser = _RELEASER.get()
    lane = _BOUND.get()
    if releaser is None or lane is None or not getattr(releaser, "any_lane", False):
        yield
        return
    try:
        for callback in _GIVE_BACK.get():
            callback()
    except Exception as failure:  # noqa: BLE001 - keep the lane, never a stop
        _log("grade_lane_give_back_skipped", type=type(failure).__name__)
        yield
        return
    try:
        releaser.release()
        yield
    finally:
        _BOUND.set(releaser.retake())


def timing_requested():
    """Whether the calling context is inside `timing_exclusive`."""
    return _EXCLUSIVE.get()


@contextmanager
def timing_exclusive():
    """Mark the ops started inside as a TIMING stage (`timing_requested`). It takes no gate: each lane times on its own
    pinned cores (owner, 17 Nov 2026)."""
    token = _EXCLUSIVE.set(True)
    try:
        yield
    finally:
        _EXCLUSIVE.reset(token)


def process_start(pid):
    """The kernel's start time of ``pid`` (clock ticks since boot), or None."""
    try:
        with open(f"/proc/{pid}/stat", "rb") as handle:
            return int(handle.read().rsplit(b")", 1)[1].split()[19])
    except (OSError, ValueError, IndexError):
        return None


def _live(name):
    """Whether a ``<pid>-<start>[-...]`` entry names a live process (`remote_gpu_build`'s ALONE wish list)."""
    parts = name.split("-")
    if len(parts) < 2 or not (parts[0].isdigit() and parts[1].isdigit()):
        return False
    return process_start(int(parts[0])) == int(parts[1])


def is_timing_identity(identity):
    """Whether a carrier operation ``identity`` is a timing stage (`TIMING_IDENTITY_PREFIXES`)."""
    return type(identity) is str and identity.startswith(TIMING_IDENTITY_PREFIXES)


def write_holder(lock_dir, index, mode):
    """Record this process as the holder of lane ``index`` (written after its lock is taken)."""
    path = Path(lock_dir) / LANE_HOLDER.format(index=index)
    staged = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}")
    staged.write_text(f"{os.getpid()}-{process_start(os.getpid())}-{mode}")
    os.chmod(staged, 0o600)
    os.replace(staged, path)


def clear_holder(lock_dir, index):
    """Remove this process's holder record of lane ``index`` (before its lock is released); another's is left."""
    path = Path(lock_dir) / LANE_HOLDER.format(index=index)
    try:
        if path.read_text().startswith(f"{os.getpid()}-"):
            path.unlink(missing_ok=True)
    except OSError:
        pass


def held_in_two_lane_mode(lock_dir, index):
    """Whether lane ``index``'s recorded holder is a live process in two-lane mode. A lane held by a door that wrote no
    such record (an older build, or one in the gap before it writes) is not: a two-lane round must not run beside it.
    """
    try:
        text = (Path(lock_dir) / LANE_HOLDER.format(index=index)).read_text().strip()
    except OSError:
        return False
    pid, _, rest = text.partition("-")
    started, _, mode = rest.partition("-")
    return (
        mode == TWO_LANE_MODE
        and pid.isdigit()
        and started.isdigit()
        and process_start(int(pid)) == int(started)
    )
