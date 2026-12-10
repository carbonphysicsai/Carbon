"""The receiver's queue reader for `queue_public` (``GET /carbon/v1/queue/<challenge_id>``): counts only, read from what
this door already keeps. Reads; writes nothing.

- **waiting to build / building now / waiting to grade:** the auto-grader's PENDING tasks (submitted, no verdict marker
  yet: `AutoGrader.pending`), split by the task's own state in the providers ALREADY OPEN on this receiver: QUEUED
  waits to build; RUNNING or CANCEL_REQUESTED is building; SUCCEEDED (built, its grade not run yet) waits to grade.
  NOTHING ELSE is counted (Deploy 6 Nov 18:59, all 4 doors read-only): a miner-CANCELLED task, a build that ended
  REFUSED / FAILED_INFRA / UNRESOLVED, and a task no open store holds (A2 'archived for resubmit') never get a verdict
  marker, so they stay in `pending()` forever; counting them inflated RB's queue by ~270 with none truly waiting.
- **A GET never slows a grade** (Validator-2 12:37): task states come from ONE pass over the open providers' task views
  (dict reads, no lock taken, no provider opened, no `owner()` / `_provider()` call, so no source-identity hashing and no
  registration read). A provider being changed mid-read is skipped for that one snapshot (its tasks drop out of the
  counts until the next read, 30 s later: a brief undercount, never an inflated queue).
- **what actually runs, in the ROWS (Live ops' queue truth audit, 18 Nov 2026):** a RUNNING task is BUILDING only
  while one of its
  own operations (prep, build, practice inference or timing, `direct_child_identity`; or its remote GPU build's
  shadow) is RESERVED in its owner's campaign ledger, which happens only once it holds a build slot;
  a RUNNING task with none is still WAITING TO BUILD (its round waits for a slot). The counts keep RUNNING as building
  (the A100 autoscaler sizes on ``waiting_to_build``, and such a task may wait for a CPU lane, not an A100). The
  ledger is read on a read-only connection (``mode=ro``: no write lock, never blocks a build or a grade); an unreadable
  ledger counts its RUNNING tasks as building, as before. A SUCCEEDED task whose grade is already claimed (in flight,
  `grade_sequencer`) is no longer waiting to grade.
- **v4 (Lead, 19 Nov 2026):** a built task is GRADING only while its grade runs (`grade_sequencer.Sequencer.running`:
  claimed, not inside its commit-turn wait); every other built task WAITS TO GRADE, in the v4 rows and counts alike
  (the live board showed 16 rows "in grading" while nothing ran). A door with no sequencer counts its one grade by the
  in-flight record and lists no row as grading (it does not record which task).
- **grading now:** on a door grading one round per lane, 1 while any claimed grade is in flight; else this door's
  in-flight record (``work-inflight.json``, `direct_intake._WorkLock`) is a GRADE round and the grader is grading a
  submission (not its king's upkeep).
- **door state:** ``draining for an update`` while the operator's per-door DRAINING flag is set; ``paused`` while the
  door's chain read is stale (it grades nothing until the chain answers, H8); ``re-measuring the king`` while the
  grader runs its king's upkeep; otherwise ``grading``.
- **waits:** for every VERDICT marker (GRADED or CANDIDATE_FAILED) written in the last 24 h: its write time minus the
  task's own creation time. Not samples (18 Nov 2026): a FAILED marker (no verdict), a withdrawal, and a task handed
  back and graded again (a kept ``requeued/<id>.attempt-N.marker.json``: its clock runs from its first arrival, through
  our outage, not the wait a submission now meets).

- **held for review (v2):** on a door whose crown hold is on (`crown_hold.holding()`: a menu-D version whose hold the registry does not list off), the
  unresolved filed contenders (`PoolStore.paused_crowns`, all kinds, filing order). Neither that record nor the grade
  marker keeps WHY a contender was filed, and on such a door every crown change is held before anything else is
  decided, so each is waiting for a crown decision. On every other door: None.

The snapshot is cached for `CACHE_S` seconds: a busy page never rescans the markers per request.

PER-SUBMISSION ROWS (v3, owner 14 Nov "show the actual queue"; `snapshot_v3`): one row per pending submission, oldest first, then
one per graded contender waiting for the crown sweep ("crown check"). A row is ``position``, ``hotkey`` (first and last 4 characters
of the OWNING provider's key: the open providers' own keys, never an ``owner()`` / ``_provider()`` call), ``state`` and ``in_queue_s``
(seconds since the task was created, floored to `queue_public.ROWS_QUANTUM_S`). The rows are rebuilt ONLY when the wall clock crosses
a quantum boundary, never per request, so no row's state or disappearance is visible finer than the quantum: the per-submission timing
channel a finer view would open (a model that spends longer on some hidden input would show it in its own row's duration) is cut to
that resolution. Nothing else about a submission is read: no recipe, score, pack, case or duration.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

from . import queue_public as qp

CACHE_S = 30.0
#: The oldest copy a reader is served while another rebuilds it (V2, 19 Nov 2026: N stated, <= 60 s): the counts' copy
#: is at most this old (its ``as_of_unix`` says so); past it a reader waits for the rebuild. The rows are floored to their
#: quantum by design (`queue_public.ROWS_QUANTUM_S`) and are served at most this long past their quantum.
STALE_MAX_S = 60.0
DAY_S = 86400.0
_BUILDING = frozenset({"RUNNING", "CANCEL_REQUESTED"})
#: The verdict markers whose write time ends a submission's wait (`auto_grade`).
_VERDICTS = frozenset({"GRADED", "CANDIDATE_FAILED"})
#: The one state that waits for a grade: built, no verdict yet.
_BUILT = "SUCCEEDED"


def _marker_state(marker):
    """The marker's ``state``, or None when it cannot be read."""
    try:
        body = json.loads(marker.read_bytes())
    except (OSError, ValueError):
        return None
    return body.get("state") if type(body) is dict else None


def _withdrawn(marker):
    """Whether the marker file is a withdrawal's (`auto_grade.WITHDRAWN_STATE`); read only for a CANCELLED task."""
    from .auto_grade import WITHDRAWN_STATE

    try:
        body = json.loads(marker.read_bytes())
    except (OSError, ValueError):
        return False
    return type(body) is dict and body.get("state") == WITHDRAWN_STATE


class QueueView:
    def __init__(self, intake, grader, state_dir, *, clock=time.time):
        self.intake = intake
        self.grader = grader
        self.state = Path(state_dir)
        self.clock = clock
        #: Guards the cached documents and who is rebuilding them: memory only, never held across a rebuild (live 116,
        #: 19 Nov 2026: 37 of 54 request threads waited here while ONE refresh globbed and stat'ed 1,322 markers).
        self._lock = threading.Lock()
        self._built = threading.Condition(self._lock)
        self._cached = None
        self._rows_cached = None
        self._rebuilding = set()
        #: ``{task id: provider key}`` from the last `_index` pass (the owning provider's own key; read only).
        self._owners = {}

    def _index(self):
        """``{task id: (state name, created unix seconds)}`` over the providers already open on this receiver: a
        read of their task views only (never opens one, never takes a lock, never asks ``owner()`` / ``_provider()``).
        """
        opened = getattr(self.intake.adapter.provider_for, "_providers", None)
        if not isinstance(opened, dict):
            return {}
        for _attempt in range(2):
            try:
                providers = tuple(opened.items())
                break
            except (
                RuntimeError
            ):  # the receiver opened or closed a provider mid-read: read once more
                continue
        else:
            # still changing: the page answers 503 (the contract), never a 500 or a guess (Validator-2 15:11)
            raise qp.QueuePublicRefused("queue_unavailable")
        index, owners = {}, {}
        for key, provider in providers:
            try:
                views = tuple(getattr(provider, "_views", {}).items())
            except (
                RuntimeError
            ):  # changed while read: its tasks drop out of this snapshot only
                continue
            for task, view in views:
                try:
                    index[task] = (view.state.value, view.created_at_micros / 1e6)
                    owners[task] = key
                except (AttributeError, TypeError):
                    # a malformed view is not a count: the page answers 503, never a guess (Validator-2 12:24)
                    raise qp.QueuePublicRefused(
                        "queue_provider_state_invalid"
                    ) from None
        # the lazy owners' tasks (`OwnerProviders.restore`: not opened yet, every one terminal), from the start's scan
        lazy = getattr(self.intake.adapter.provider_for, "lazy_index", None)
        if callable(lazy):
            for task, entry in lazy().items():
                index.setdefault(task, entry)
        self._owners = owners
        return index

    def _reserved_ops(self, provider):
        """The operation ids RESERVED in ``provider``'s campaign ledger, read on a read-only connection (never a write
        lock, never a wait past a second), or None when it cannot be read."""
        path = getattr(getattr(provider, "ledger", None), "path", None)
        if path is None:
            return None
        try:
            db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=1)
            try:
                rows = db.execute(
                    "SELECT id FROM operations WHERE state='RESERVED'"
                ).fetchall()
            finally:
                db.close()
        except sqlite3.Error:
            return None
        return {row[0] for row in rows}

    def _v3_active_slots(self):
        """Count active `v3_build_lane` slots currently held via fcntl flock in the door's build lock directory."""
        import os

        try:
            import fcntl
        except ImportError:
            return 0
        cfg_path = None
        for candidate in (
            self.state / "v3-build-lanes.json",
            self.state.parent / "v3-build-lanes.json",
            self.state.parent.parent / "v3-build-lanes.json",
        ):
            if candidate.is_file():
                cfg_path = candidate
                break
        if cfg_path is None:
            env_cfg = os.environ.get("CARBON_V3_BUILD_LANES_JSON", "").strip()
            if env_cfg and Path(env_cfg).is_file():
                cfg_path = Path(env_cfg)
        if cfg_path is None:
            return 0
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return 0
        if not isinstance(cfg, dict) or not cfg.get("lock_dir"):
            return 0
        lock_dir = Path(str(cfg["lock_dir"]))
        if not lock_dir.is_dir():
            return 0
        active = 0
        for lpath in sorted(lock_dir.glob("*_lane_*.lock")):
            try:
                fd = os.open(str(lpath), os.O_RDONLY)
            except OSError:
                continue
            try:
                try:
                    fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
                except BlockingIOError:
                    active += 1
                else:
                    try:
                        fcntl.flock(fd, fcntl.LOCK_UN)
                    except OSError:
                        pass
            finally:
                try:
                    os.close(fd)
                except OSError:
                    pass
        return active

    def _waiting_for_slot(self, index):
        """The RUNNING tasks no build operation of which is RESERVED: their round is still waiting for a build slot."""
        from carbon.development_session.bundle_construction_worker import (
            direct_child_identity,
        )

        opened = getattr(self.intake.adapter.provider_for, "_providers", None)
        if not isinstance(opened, dict):
            return set()
        from carbon.reconstruction import grade_lanes

        reserved, waiting, v3_candidates = {}, set(), []
        # RESERVED but waiting for a lane re-take or a build machine's slot: not running (Lead, 18 Nov 2026)
        idle = grade_lanes.waiting_ops()
        for task, (state, created) in index.items():
            if state != "RUNNING":
                continue
            key = self._owners.get(task)
            provider = opened.get(key)
            if provider is None:
                continue
            if key not in reserved:
                reserved[key] = self._reserved_ops(provider)
            held = reserved[key]
            if held is None:
                continue  # unreadable: counted as building, as before
            # any of the task's own operations (`direct_child_identity`: prep, build, practice inference, timing, or
            # its remote GPU build shadow) RESERVED: it holds a slot and runs
            own = direct_child_identity(task, "build")[: -len("build")]
            task_ops = [op for op in held if op.startswith((own, task))]
            if not any(op not in idle for op in task_ops):
                waiting.add(task)
                if not task_ops:
                    v3_candidates.append((created, task))
        if v3_candidates:
            v3_slots = self._v3_active_slots()
            if v3_slots > 0:
                v3_candidates.sort()
                for _created, task in v3_candidates[:v3_slots]:
                    waiting.discard(task)
        return waiting

    def _claimed_grades(self):
        sequencer = getattr(self.grader, "sequencer", None)
        return set() if sequencer is None else set(sequencer.in_flight())

    def _running_grades(self):
        """The built tasks whose grade runs now (v4): claimed and not waiting for their commit turn."""
        sequencer = getattr(self.grader, "sequencer", None)
        return set() if sequencer is None else set(sequencer.running())

    def held(self):
        """The held contenders' submission ids, oldest filing first, on a crown-hold door; None on every other door.
        A read of the pool store's filed contenders only (no grade, no lock)."""
        from . import crown_hold

        if not crown_hold.holding():
            return None
        opener = getattr(self.grader, "_pool", None)
        store = opener() if callable(opener) else None
        if store is None:
            return []
        return [record["submission_id"] for record in store.paused_crowns()]

    def _door_state(self):
        if (self.state / "draining").exists():
            return qp.DRAINING
        if self.grader.chain_degraded():
            return qp.PAUSED
        gap = getattr(self.grader, "_gap_waits", None)
        if callable(gap) and gap():
            # a version-wide Carbon gap: the door claims no grade until it answers (`auto_grade.VERSION_GAP_SECONDS`);
            # the public word is "paused", never the operator's code (over-broad rules audit S7 G4, v2 condition (3))
            return qp.PAUSED
        if getattr(self.grader, "activity", None) == "king":
            return qp.KING
        return qp.GRADING

    def _grading_now(self):
        """1 while this door grades, else 0 (the public flag). A door grading one round per lane (`grade_sequencer`)
        grades while any claimed grade is in flight (Lead, 18 Nov 2026: live 116 showed 0 with 5 grades running, because
        its one in-flight record and one activity field are a single-round door's)."""
        sequencer = getattr(self.grader, "sequencer", None)
        if sequencer is not None:
            return int(bool(sequencer.in_flight()))
        try:
            record = json.loads((self.state / "work-inflight.json").read_bytes())
        except (OSError, ValueError):
            return 0
        grading = type(record) is dict and record.get("kind") == "grade"
        return int(grading and getattr(self.grader, "activity", None) == "grade")

    def _waits(self, now, index):
        waits = []
        kept = self.grader.markers.parent / "requeued"
        for marker in self.grader.markers.glob("rtsk_*.json"):
            try:
                written = marker.stat().st_mtime
            except OSError:
                continue
            if now - written > DAY_S:
                continue
            state, created = index.get(marker.stem, (None, None))
            if state == "CANCELLED" and _withdrawn(marker):
                continue  # withdrawn by its owner while queued: no grade was waited for
            if _marker_state(marker) not in _VERDICTS:
                continue  # no verdict (a FAILED marker): not a wait for a grade
            if (kept / (marker.stem + ".attempt-1.marker.json")).exists():
                continue  # handed back and graded again: its clock runs through our outage
            if created is not None and written >= created:
                waits.append(written - created)
        return waits

    def _read(self):
        now = self.clock()
        index = self._index()
        counts = {"waiting_to_build": 0, "building_now": 0, "waiting_to_grade": 0}
        claimed = self._claimed_grades()
        for submission_id in self.grader.pending():
            state, _created = index.get(submission_id, (None, None))
            # the COUNTS keep RUNNING as building (V2, 18 Nov 2026): the A100 autoscaler sizes on `waiting_to_build`,
            # and a RUNNING task waiting for a slot may wait for a CPU lane, not an A100; only the rows tell them apart
            if state == "QUEUED":
                counts["waiting_to_build"] += 1
            elif state in _BUILDING:
                counts["building_now"] += 1
            elif state == _BUILT and submission_id not in claimed:
                counts["waiting_to_grade"] += 1
            # cancelled, a build that ended without success, or a task in no open store: closed, never waiting
        return {
            "door_state": self._door_state(),
            **counts,
            "grading_now": self._grading_now(),
            "waits_s": self._waits(now, index),
            "as_of_unix": now,
            qp.HELD: None if (held := self.held()) is None else len(held),
            qp.RUNNING: self._running(index),
        }

    def _running(self, index):
        """The v4 counts (`queue_public.SCHEMA_V4`, owner Q15): what actually runs. A RUNNING task with no build slot
        (`_waiting_for_slot`) waits to build; a claimed grade is grading (one per round in flight). None when they cannot
        be read: v4 answers 503, v1-v3 never change (the A100 autoscaler reads v1)."""
        try:
            slotless = self._waiting_for_slot(index)
            grading = self._running_grades()
            counts = dict.fromkeys(qp.RUNNING_FIELDS, 0)
            for submission_id in self.grader.pending():
                state, _created = index.get(submission_id, (None, None))
                if state == "QUEUED" or submission_id in slotless:
                    counts["waiting_to_build"] += 1
                elif state in _BUILDING:
                    counts["building_now"] += 1
                elif state == _BUILT and submission_id not in grading:
                    counts["waiting_to_grade"] += 1
            sequencer = getattr(self.grader, "sequencer", None)
            counts["grading_now"] = (
                len(grading) if sequencer is not None else self._grading_now()
            )
        except Exception:  # noqa: BLE001 - any failure: no v4 counts (503)
            return None
        return counts

    def _read_rows(self, boundary):
        """The per-submission rows as of the quantum ``boundary`` (see the module text): pending submissions in the ledger's order
        (oldest first), then the graded contenders waiting for the crown sweep."""
        index = self._index()
        origins = self._place_origins()
        slotless = self._waiting_for_slot(index)
        grading = self._running_grades()
        entries = []
        for submission_id in self.grader.pending():
            state, created = index.get(submission_id, (None, None))
            if state == "QUEUED" or submission_id in slotless:
                label = qp.WAITING_TO_BUILD
            elif state in _BUILDING:
                label = qp.BUILDING
            elif state == _BUILT:
                # v3: built, no verdict yet: waiting or being graded, not told apart per row; v4: whether it runs now
                label = qp.IN_GRADING
            else:
                continue  # cancelled, a build that ended without success, or a task in no open store: never waiting
            if created is not None and submission_id in origins:
                # a granted queue place: the wait runs from the ORIGINAL arrival (the clock only moves earlier, never later)
                created = min(created, origins[submission_id])
            entries.append((submission_id, label, created))
        for submission_id, since in self._crown_checks():
            entries.append((submission_id, qp.CROWN_CHECK, since))
        rows, rows_v4 = [], []
        for position, (submission_id, label, created) in enumerate(entries, 1):
            age = 0 if created is None else boundary - created
            row = {
                "position": position,
                "hotkey": qp.short_hotkey(self._owners.get(submission_id)),
                "state": label,
                "in_queue_s": qp.floor_to_quantum(age),
            }
            rows.append(row)
            if label == qp.IN_GRADING:
                row = {
                    **row,
                    "state": (
                        qp.GRADING_ROW
                        if submission_id in grading
                        else qp.WAITING_TO_GRADE
                    ),
                }
            rows_v4.append(row)
        return rows, rows_v4

    def _place_origins(self):
        """``{task id: original arrival (unix seconds)}`` of every task that holds a queue place (`AttemptLedger.grant_queue_place`: a
        resubmission of a stop-cancelled task takes that task's original arrival PLACE, so its rank is the original's while its task is new).
        Counting its wait from the ORIGINAL arrival makes the clock agree with the rank. A ledger without the read (a stand-in) gives none.
        """
        adapter = self.intake.adapter
        reader = getattr(getattr(adapter, "ledger", None), "queue_place_origins", None)
        if not callable(reader):
            return {}
        try:
            return {
                task: ns / 1e9 for task, ns in reader(adapter.contract_digest).items()
            }
        except (OSError, ValueError, sqlite3.Error) as failure:
            raise qp.QueuePublicRefused("queue_rows_unavailable") from failure

    def _crown_checks(self):
        """``[(submission id, graded-at unix seconds or None)]`` of the graded contenders still waiting for the crown sweep
        (`PoolStore.paused_crowns`, filing order). A read of the pool's filed contenders and the grade markers' write times only.
        """
        opener = getattr(self.grader, "_pool", None)
        try:
            store = opener() if callable(opener) else None
            records = [] if store is None else store.paused_crowns()
        except (OSError, ValueError, KeyError, LookupError) as failure:
            raise qp.QueuePublicRefused("queue_rows_unavailable") from failure
        waiting = []
        for record in records:
            submission_id = record["submission_id"]
            try:
                graded = (self.grader.markers / f"{submission_id}.json").stat().st_mtime
            except OSError:
                graded = None
            waiting.append((submission_id, graded))
        return waiting

    def _single_flight(self, name, stale, build, *, age):
        """The cached document ``name`` (an attribute), rebuilt by ONE caller at a time OUTSIDE the lock: while it
        rebuilds, every other caller gets the last built copy at once (its ``as_of_unix`` says how old it is); only
        before the first build does a caller wait for it. A rebuild that fails leaves the last copy and raises to its
        own caller only. Same documents as before, up to one rebuild older."""
        with self._lock:
            while True:
                cached = getattr(self, name)
                if cached is not None and not stale(cached):
                    return cached
                if name not in self._rebuilding:
                    self._rebuilding.add(name)
                    break
                if cached is not None and age(cached) <= STALE_MAX_S:
                    return cached  # someone else is rebuilding: serve the last copy (at most STALE_MAX_S old)
                self._built.wait()  # nothing built yet, or the last copy too old: wait for the rebuild
        try:
            built = build()
        except BaseException as failure:
            with self._lock:
                self._rebuilding.discard(name)
                self._built.notify_all()
            _log_rebuild_failed(
                name, failure
            )  # the last copy stays; the next reader retries
            raise
        with self._lock:
            setattr(self, name, built)
            self._rebuilding.discard(name)
            self._built.notify_all()
        return built

    def snapshot_v3(self):
        """`snapshot` plus the per-submission rows, rebuilt only when the clock crosses a quantum boundary."""
        base = self.snapshot()

        def boundary():
            return int(self.clock() // qp.ROWS_QUANTUM_S) * qp.ROWS_QUANTUM_S

        def build():
            at = boundary()
            rows, rows_v4 = self._read_rows(at)
            return {"rows": rows, "rows_v4": rows_v4, "as_of_unix": float(at)}

        cached = self._single_flight(
            "_rows_cached",
            lambda c: c["as_of_unix"] != boundary(),
            build,
            age=lambda c: self.clock() - c["as_of_unix"] - qp.ROWS_QUANTUM_S,
        )
        return {
            qp.ROWS: {"rows": cached["rows"], "as_of_unix": cached["as_of_unix"]},
            qp.ROWS_V4: {
                "rows": cached["rows_v4"],
                "as_of_unix": cached["as_of_unix"],
            },
            **base,
        }

    def snapshot(self):
        cached = self._single_flight(
            "_cached",
            lambda c: self.clock() - c["as_of_unix"] >= CACHE_S,
            self._read,
            age=lambda c: self.clock() - c["as_of_unix"],
        )
        return dict(cached)


def _log_rebuild_failed(name, failure):
    """One JSON line on stderr (the journal) for a failed rebuild: the document's name and the failure's type only."""
    import json
    import sys

    try:
        print(
            json.dumps(
                {
                    "event": "queue_view_rebuild_failed",
                    "document": name,
                    "type": type(failure).__name__,
                },
                sort_keys=True,
            ),
            file=sys.stderr,
            flush=True,
        )
    except Exception:  # noqa: BLE001, S110 - a log line never fails a read
        pass
