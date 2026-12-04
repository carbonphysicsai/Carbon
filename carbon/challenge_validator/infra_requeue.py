"""One-shot operator tools for the REG-UNAVAILABLE incident (TL 4 Nov 03:14-03:44; Validator 03:15, 05:17, 15:38, 15:43,
15:53).

A registration snapshot that went stale under chain 429s failed tasks when the receiver opened the miner's provider
(`direct_receiver.OwnerProviders._open`, ``direct_provider_registration_unavailable``), BEFORE anything was retained,
reserved or graded. `auto_grade._give_back` then raised as well (fixed in A1), so each task kept a FAILED marker
(``...:unrecorded``) and no exam row. Those tasks are Carbon's infrastructure failures: never graded, never charged.

    python -m carbon.challenge_validator.infra_requeue list    --root RECEIVER_STATE [--out IDS.txt]
    python -m carbon.challenge_validator.infra_requeue requeue --root RECEIVER_STATE --ids IDS.txt [--apply]
    python -m carbon.challenge_validator.infra_requeue release --root RECEIVER_STATE --id rtsk_... [--apply]
    python -m carbon.challenge_validator.infra_requeue keep-evaluation --root RECEIVER_STATE --ids IDS.txt [--apply]
    python -m carbon.challenge_validator.infra_requeue reclass --root RECEIVER_STATE --id rtsk_... --ruling ID [--apply]
    python -m carbon.challenge_validator.infra_requeue rearm   --root RECEIVER_STATE --ids IDS.txt --ruling ID [--apply]
    python -m carbon.challenge_validator.infra_requeue restore-allowance --root STATE --ids IDS.txt --ruling ID [--apply]

17 Nov (Lead; owner D11): ``requeue`` also takes ``operator_bank_custody_unavailable`` (Carbon's bank custody write,
uncharged); a given-back task's same-recipe twin that its miner WITHDREW is not a fresh rerun (it never grades);
``rearm`` hands back once more a task whose earlier re-run also FAILED on Carbon's side (see ``REARMS``).

Switch 5 (owner: Carbon's failures re-run automatically): the receiver's own automatic retry (`auto_retry`, bounded per
cause there) hands back a LATER attempt too, on exactly ``rearm``'s criteria (every earlier attempt FAILED on Carbon's
side, the current one too; never a candidate outcome, a delivered grade or a counted row) without a receipt, logged
``auto_rearm`` in ``requeues.jsonl``; ``_RESTORE_LAST_ATTEMPT`` bounds the attempts it scans.

``list`` (read-only) regenerates the task list from the door itself, BY CRITERION, never from a frozen file: every
FAILED task ``requeue`` would accept (with its arrival time, grouped at ``--split``, 3 Nov 00:00Z by default, for
reading only: the criterion has no date), the FAILED tasks it refuses counted by reason, and the cost: the count and
the estimated grade hours (count x this door's own mean wall per counted grade, with its sample size). Grades run one
at a time per door, interleaved with live submissions in task-id order.

``requeue``: a listed task goes back to the receiver's own auto-grader ONCE when ALL hold:
- its marker is FAILED and its private evidence (``auto-grade/failures/<id>.txt``) names the registration cause;
- it arrived at this door, under the contract this door serves (``contract_not_served``);
- its exam row, if any, is neither COUNTED nor RESERVED (a graded task is NEVER re-queued) nor already given back as
  FAILED_INFRA while a task of the same recipe exists (``given_back_rerun_exists``; with none, it is re-queued and
  `ExamCap.mark_requeued` stops the door from also running a resubmit of it fresh; a given-back task with no row is
  ``given_back_resubmit_runs_fresh``), and a task ``release`` gave back (``released_not_regraded``);
- its task row is in its owner's store and that owner is bound to the pack this door serves now (``task_row_missing``,
  ``pack_not_served``: pinned evaluation; otherwise the grader could not resolve it and would skip it silently);
- no other task of the same owner with the SAME recipe is GRADED or CANDIDATE_FAILED here (``same_recipe_already_graded``:
  a resubmit already graded, never a double grade).
Then `ExamCap.mark_requeued` records it (its one grade neither spends nor is refused by the miner's current round or day,
and stays accounted to its ORIGINAL arrival epoch), its marker and failure evidence move to
``auto-grade/requeued/<id>.attempt-1.{marker.json,failure.txt}`` (kept), a line goes to ``requeued/requeues.jsonl``, and
the next tick grades it as attempt 2 over the same retained bytes and task identity, reusing its own row (no new slot).
A first attempt that got as far as its private evaluation files (``auto-grade/artifacts/<id>.evaluation/``: the pack
binding first, all create-only, bound to that attempt's entry and state) has that directory kept beside them as
``<id>.attempt-1.evaluation/`` in the same move, so attempt 2 writes its own (TL 4 Nov 23:34: without it every such
re-run failed ``evaluation_pack_binding_unavailable``).

``keep-evaluation`` (TL 4 Nov 23:34) does that one step for a task ``requeue`` handed back before it did so itself: the
task was re-queued, attempt 2 has not been graded yet (no marker, no RESERVED row), and every file in its evaluation
directory is older than its requeue line (so all of it is attempt 1's). Run it while the door's re-run pickups are
paused: a grade that started in the same instant would fail as before, uncharged. A re-queued task whose attempt 2
already FAILED this way is refused (``failed_again_use_requeue``); ``requeue`` takes it instead, once more:

``requeue`` also takes, ONCE, a task whose A2 re-run (attempt 2) FAILED on attempt 1's binding (Lead 4 Nov 23:5x; the
cause ``evaluation_pack_binding_unavailable`` in attempt 2's own failure evidence): its evaluation directory must hold
attempt 1's files alone (every file older than the attempt-2 requeue line: attempt 2 wrote nothing, so nothing of it is
lost), and every other check above holds (attempt 2's give-back left a RELEASED / FAILED_INFRA row, so a rerun of the
same recipe refuses ``given_back_rerun_exists``). Attempt 2's marker and failure are kept as ``<id>.attempt-2.*``,
attempt 1's directory as ``<id>.attempt-1.evaluation/``, and `ExamCap.mark_requeued` re-arms the task's one limit
bypass for attempt 3. A task re-queued twice is never re-queued again (``already_requeued``).

``requeue`` ARCHIVES instead (Validator 4 Nov 16:38) a task that passes every check up to the contract but whose row
is not in its owner's store on this root (``task_row_missing``: the rs15-only rows): Carbon cannot re-run it, so the
miner must RESUBMIT the same recipe, which recreates the SAME task id; without the archive the old FAILED marker would
make the grader skip that resubmit forever. The archive is the same one-shot move and `ExamCap.mark_requeued` (the
resubmit grades once without spending, or being refused by, the miner's round or day), logged as ``archive``.

``release``: one task whose COUNTED grade never reached the miner (its marker is FAILED, so its feedback shows no grade,
and the miner's Ladder shows nothing from that round) is given back through the receiver's own
`ExamCap.release_undelivered`, keyed on the exam ledger row (it needs no task row): RELEASED / FAILED_INFRA, the prior
state written to ``requeued/releases.jsonl`` with its reason; no regrade, no rescore. REFUSED when the grade was
delivered (a GRADED or CANDIDATE_FAILED marker, or a Ladder document of that round), when the task has no marker yet,
or when the row is not COUNTED. Whether the result was filed in the pool/KOTH store is read by the TL before a release.

``reclass`` (13 Nov; the owner path for a COUNTED candidate wall stop the Validator ruled was not the candidate's): one
task whose marker is CANDIDATE_FAILED / WORKER_WALL_LIMIT_REACHED and whose exam row is exactly one GRADED row COUNTED /
WORKER_WALL_LIMIT_REACHED (or, for a proven non-finite answer ruled wrong, CANDIDATE_FAILED / nonfinite_output with
COUNTED / NONFINITE_OUTPUT: `RECLASSED_OUTCOMES`) is given back through `ExamCap.reclass_counted_wall`: RELEASED /
FAILED_INFRA, so the miner's resubmit of the recipe runs as a FRESH task in their next slot. ``--ruling`` names the
Validator's ruling (a closed id, e.g. ``CVMOTORC-L9753``) and is required; it is written, with the prior state, to
``requeued/reclass.jsonl``. NO regrade, NO rescore, NO re-queue (a re-queue would replay the task's settled FAILED_MINER operation). The miner-facing marker is
REPLACED, so the miner stops seeing "your program hit the wall" once the ledger says RELEASED / FAILED_INFRA (invariant 7;
Validator-2C): the old marker is first copied byte-for-byte to ``requeued/reclass-kept/<id>.json`` (create-only, fsynced; its
sha256 goes into the reclass record), then the new marker (FAILED, ``reclassed_not_the_candidates``, next step
``slot_returned``) is written to a temporary file beside it and ``os.replace``d over the old one, so the task has a marker at
every instant (with none, the grader would pick the task up and replay it). The evaluation files and any Ladder document are
left as they are (the record). REFUSED for any other marker or row state, a task already reclassed, or a task ``release``
gave back. The dry run also shows the task's ``wall-stops.jsonl`` row (counts only) and changes nothing.

``reclass --apply`` is RESUMABLE: a run that gave the ledger row back and then died (before the marker was replaced, or
before its record was written) is FINISHED by running the same command again, never redone. It resumes only when the kept
copy of the old marker exists, the current marker is byte-identical to it, the exam row is exactly one GRADED row RELEASED /
FAILED_INFRA, and the task has no reclass record or only records with ``marker_replaced`` false, under the same ruling id;
it then replaces the marker and appends a record with ``resumed: true`` and ``marker_replaced: true``. Any other state is
refused as before; a dry run shows ``would_resume``. A completed reclass is never resumed (``already_given_back``).

``regrade`` (V2-OWED-NOW, 19 Nov; Lead: one path for Validator-2's class (d), "a free re-grade owed, no later task"):
each listed task, named in V2's ruling, goes back to the grader ONCE more over its own retained bytes and task id
(its original place), uncharged (`ExamCap.mark_requeued`: its next reservation neither spends nor is refused by the
miner's round or day, and reuses its own row). It takes what the other verbs refuse by rule (a twin of the same recipe
that never graded, a ``release`` / ``reclass`` give-back, a first attempt, a GRADED marker of an incomplete grade V2
ruled ours), and keeps only the checks that protect the grade and the miner: a ruling id; once per task
(``regrades.jsonl``, on record before anything moves); a FAILED or GRADED marker (never a candidate outcome, a
withdrawal or an unreadable one); no exam row of its own holding a slot (COUNTED / RESERVED: release it first); arrived
at this door on the served contract, its row in its owner's store bound to the served pack; and no same-recipe twin
that is graded (``same_recipe_already_graded``), holds a slot (``same_recipe_slot_held``) or is already handed back
and waiting (``same_recipe_regrade_pending``), so a recipe is never graded twice. The dry run lists each task's
same-recipe twins (ids and marker states only). The automatic retry never uses it.

Without ``--apply`` nothing changes. Each prints one JSON document: task ids, codes and counts only (no hotkey, path or
score). Runs with the door up: sqlite writes go through the ledger's own transactions, the owner stores are opened
read-only, and the marker move is the single commit point the grader observes.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import hashlib
import json
import os
import re
import sqlite3
import stat
import sys
import time
from pathlib import Path

#: The Carbon-side causes a stuck task may be re-queued for, by its private failure evidence: the stale registration
#: snapshot (REG-UNAVAILABLE) and a construction overlay the door switch did not carry (Deploy 4 Nov 20:29: overlays/
#: was left behind, so the retained source could not be re-read; uncharged, raised before any reservation).
CAUSES = (
    "direct_provider_registration_unavailable",
    "source_overlay_unavailable",
    # the bank custody write of a graded task's retained files failed (Lead 17 Nov: Carbon's side, uncharged; re-queued
    # once in its original place, like the two above)
    "operator_bank_custody_unavailable",
)
CAUSE = CAUSES[0]
SCHEMA = "carbon.challenge-validator.infra-requeue.v2"
DEFAULT_SPLIT = "2026-11-03T00:00:00Z"
_TASK = re.compile(r"rtsk_[0-9a-f]{64}")
_ATTEMPT = 1  # the attempt that failed; a requeue grades attempt 2, once
_DELIVERED = ("GRADED", "CANDIDATE_FAILED")
#: The marker of a task its miner withdrew (`auto_grade`; the withdraw path): it never grades.
WITHDRAWN = "WITHDRAWN_BY_MINER"


def _graded_statuses():
    from .exam_cap import COUNTED

    return frozenset(COUNTED)


_GRADED_STATUSES = _graded_statuses()


#: The last attempt whose failure ``requeue`` may hand back: attempt 2, for the binding cause only.
_LAST_REQUEUED_FAILURE = 2
BINDING_CAUSE = "evaluation_pack_binding_unavailable"


def _paths(root, task, attempt=_ATTEMPT):
    """The task's marker, failure and evaluation paths, and where ``attempt``'s are kept once it is handed back."""
    base = Path(root) / "auto-grade"
    kept = base / "requeued"
    return {
        "marker": base / "markers" / (task + ".json"),
        "failure": base / "failures" / (task + ".txt"),
        "kept_marker": kept / f"{task}.attempt-{attempt}.marker.json",
        "kept_failure": kept / f"{task}.attempt-{attempt}.failure.txt",
        # the private evaluation directory `lean_recipe_retention._private_evaluation_directory` writes (beside the
        # task's artifacts, in the grader's ``auto-grade/artifacts``), and where attempt 1's copy is kept
        "evaluation": base / "artifacts" / (task + ".evaluation"),
        "kept_evaluation": kept / f"{task}.attempt-{_ATTEMPT}.evaluation",
    }


def _evaluation_refusal(paths):
    """None when the evaluation directory is absent or a plain directory, and nothing is kept for it yet."""
    if paths["kept_evaluation"].exists() or paths["kept_evaluation"].is_symlink():
        return "evaluation_already_kept"
    evaluation = paths["evaluation"]
    if evaluation.is_symlink() or (evaluation.exists() and not evaluation.is_dir()):
        return "evaluation_directory_unreadable"
    return None


#: Where an interrupted attempt's private evaluation files go (`set_aside_interrupted`), and its log. The generation k
#: is the first free one, with no upper bound (ops/CAPS.md section 3 item 10, 22 Nov 2026: a bound of 64 raised
#: ValueError before the claim and named no harm; every set-aside is one real interruption, kept, never deleted).
INTERRUPTED = "interrupted.jsonl"
#: Seconds a directory must predate this grader process to be an earlier process's (an interrupted attempt). The kernel
#: stamps files from a coarse clock that can lag `time.time()` by milliseconds, so a file this process wrote just after
#: it started may read as a hair older than the start (Runner g8730, 17 Nov). A real interruption predates the restart
#: by at least the restart itself.
_OWN_PROCESS_MARGIN = 2.0


def set_aside_interrupted(root, task, *, started, clock=time.time_ns):
    """Before the grader takes a PENDING task (no marker): an ``artifacts/<task>.evaluation`` directory there can only be
    an attempt that was stopped mid-grade (a crash, a kill, an unplanned restart). Every hand-back (``requeue``,
    ``restore-platform``, ``rearm``, the automatic retry) moves the directory aside before the grader can see the task,
    and a finished grade writes a marker. Its create-only files (the pack binding first) would make this grade fail
    ``evaluation_pack_binding_unavailable`` on Carbon's side and burn the one automatic retry (switch-2 copy, 17 Nov:
    rtsk_34ff589c, c276992f, ca1df3a8). They are moved, never deleted, to ``requeued/<task>.interrupted-<k>.evaluation``
    and one line goes to ``requeued/interrupted.jsonl``. Returns the kept name, or None when there was nothing to set
    aside (a task with a marker is never touched).

    ``started`` (door-code review): the unix time this grader PROCESS started. Only a directory whose every entry is
    older than that is an interrupted attempt (a crash or a kill always means a new process). One this process wrote
    itself (a tick that ended `_NEXT` or None after the binding, before a marker) is left alone, so the generation
    never climbs tick by tick."""
    if type(task) is not str or not _TASK.fullmatch(task):
        return None
    paths = _paths(root, task)
    if paths["marker"].exists() or paths["marker"].is_symlink():
        return None
    evaluation = paths["evaluation"]
    if evaluation.is_symlink() or not evaluation.is_dir():
        return None
    if type(started) not in (int, float):
        return None
    newest = max(
        [evaluation.stat().st_mtime]
        + [path.stat().st_mtime for path in evaluation.rglob("*")]
    )
    if newest >= started - _OWN_PROCESS_MARGIN:
        return None
    kept = paths["kept_marker"].parent
    kept.mkdir(mode=0o700, parents=True, exist_ok=True)
    k = 1
    target = kept / f"{task}.interrupted-{k}.evaluation"
    while target.exists() or target.is_symlink():
        k += 1
        target = kept / f"{task}.interrupted-{k}.evaluation"
    files = sum(1 for path in evaluation.rglob("*") if path.is_file())
    os.replace(evaluation, target)
    with open(kept / INTERRUPTED, "a", encoding="utf-8") as log:
        log.write(
            json.dumps(
                {
                    "task": task,
                    "kept": target.name,
                    "files": files,
                    "at_ns": int(clock()),
                },
                sort_keys=True,
            )
            + "\n"
        )
    return target.name


def _keep_evaluation(paths):
    """Move attempt 1's private evaluation files aside (one rename, same filesystem); True when there were any."""
    if not paths["evaluation"].is_dir():
        return False
    paths["kept_evaluation"].parent.mkdir(mode=0o700, exist_ok=True)
    os.replace(paths["evaluation"], paths["kept_evaluation"])
    return True


#: Failure codes whose re-run must not read back the earlier attempt's regrade (its retained graded bytes were made by
#: another inference, `lean_recipe_retention.GRADED_PROGRAM_CHANGED`): the hand-back leaves a ``.regenerate`` mark and
#: the re-run's regrade takes the next generation (`lean_recipe_retention._regrade_generation`), so its graded pass runs
#: afresh under the current program, uncharged on the task's own row.
REGENERATE_CAUSES = frozenset({"graded_program_changed"})


def _mark_regenerate(paths, task, attempt):
    """Before a FAILED attempt's marker is moved aside: when its code is a `REGENERATE_CAUSES` one, leave
    ``requeued/<task>.attempt-<attempt>.regenerate``. True when the mark is there."""
    _state, code = _marker_body(paths["marker"])
    if type(code) is not str or code.split(":", 1)[0] not in REGENERATE_CAUSES:
        return False
    mark = paths["kept_marker"].parent / f"{task}.attempt-{attempt}.regenerate"
    mark.parent.mkdir(mode=0o700, exist_ok=True)
    mark.touch(mode=0o600, exist_ok=True)
    return True


def _marker(path):
    """The marker's state, None when there is none, or UNREADABLE."""
    from .auto_grade import SCHEMA as MARKER_SCHEMA

    if path.is_symlink():
        return "UNREADABLE"
    try:
        body = json.loads(path.read_text())
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return "UNREADABLE"
    if type(body) is not dict or body.get("schema") != MARKER_SCHEMA:
        return "UNREADABLE"
    return str(body.get("state"))


def _cause(paths):
    for name in ("failure", "kept_failure"):
        try:
            text = paths[name].read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        return any(cause in text for cause in CAUSES)
    return False


def _ledger(root):
    from .exam_cap import ExamCap
    from .ledger import AttemptLedger

    ledger = AttemptLedger(Path(root) / "attempts.sqlite3")
    return ledger, ExamCap(ledger)


def _readonly(path):
    return sqlite3.connect("file:" + str(path) + "?mode=ro", uri=True)


class _Door:
    """What this door serves (its door binding, `state_binding.read_door`: the Challenge and pack are fixed for the
    state's life) and read-only access to its owners' stores. Anything unreadable leaves ``served`` None, and every
    requeue then refuses.
    """

    def __init__(self, root):
        self.root = Path(root)
        self.served = None
        self._stores = {}
        try:
            from carbon.challenge_validator.state_binding import read_door

            binding = read_door(self.root)
            from carbon.reconstruction.served_recipe_contract import registered

            challenge = binding["challenge"]
            self.served = {
                "pack": binding["evaluation_pack_digest"],
                "contract": registered(challenge["id"], challenge["version"]).digest,
            }
        except (OSError, ValueError, KeyError, TypeError, LookupError):
            self.served = None

    def owner_dir(self, hotkey):
        return self.root / "owners" / hashlib.sha256(hotkey.encode()).hexdigest()

    def store(self, hotkey):
        """``(owner pack, {task id: canonical recipe bytes})`` of one owner's store; ``(None, {})`` when the owner has
        no store on this root (nothing to resolve); None when a store exists but cannot be read (never archived).
        """
        if hotkey in self._stores:
            return self._stores[hotkey]
        from carbon.research import DirectStartTaskRequestV3, load_canonical

        found = None
        directory = self.owner_dir(hotkey)
        if (
            not (directory / "tasks" / "direct-tasks.sqlite3").exists()
            and not (directory / "ledger" / "campaign.sqlite3").exists()
        ):
            self._stores[hotkey] = (None, {})
            return self._stores[hotkey]
        try:
            with contextlib.closing(
                _readonly(directory / "ledger" / "campaign.sqlite3")
            ) as db:
                manifest = db.execute(
                    "SELECT manifest FROM campaign WHERE id=1"
                ).fetchone()
            pack = json.loads(manifest[0])["receiver_binding"].get(
                "evaluation_pack_digest"
            )
            with contextlib.closing(
                _readonly(directory / "tasks" / "direct-tasks.sqlite3")
            ) as db:
                rows = db.execute("SELECT id, request FROM direct_tasks").fetchall()
            recipes = {}
            for identity, raw in rows:
                request = load_canonical(raw, DirectStartTaskRequestV3)
                # the recipe document as canonical JSON: the same recipe is the same bytes
                recipes[identity] = json.dumps(
                    request.recipe, sort_keys=True, separators=(",", ":")
                ).encode("utf-8")
            found = (pack, recipes)
        except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
            found = None
        self._stores[hotkey] = found
        return found


def _arrival(db, task):
    """``(at_ns, block, hotkey, contract)`` of the task's first signed OUTCOME at this door, or None."""
    row = db.execute(
        "SELECT at_ns, receipt, hotkey, contract_digest FROM attempts WHERE kind='OUTCOME' AND "
        "submission_id=? ORDER BY seq LIMIT 1",
        (task,),
    ).fetchone()
    if row is None:
        return None
    try:
        block = json.loads(row[1]).get("block")
    except (TypeError, ValueError, AttributeError):
        block = None
    return row[0], (block if type(block) is int else None), row[2], row[3]


def _rows(db, task):
    return db.execute(
        "SELECT id, state, status, hotkey, challenge_id, exam_key, epoch, reserved_ns "
        "FROM exam_graded WHERE submission_id=? AND kind='GRADED'",
        (task,),
    ).fetchall()


def _failed_attempt(root, task):
    """The attempt the task's current marker records: 1 + the attempts already kept (None: one ``requeue`` may not
    hand back, or a kept path is not a plain file)."""
    for attempt in range(1, _LAST_REQUEUED_FAILURE + 1):
        kept = _paths(root, task, attempt)["kept_marker"]
        if kept.is_symlink():
            return None
        if not kept.exists():
            return attempt
    return None


def _binding_refusal(root, task, paths):
    """None when attempt 2 failed on attempt 1's binding alone (see the module text), else the refusal code."""
    try:
        text = paths["failure"].read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    if BINDING_CAUSE not in text:
        return "cause_not_requeueable"
    if not paths["evaluation"].is_dir():
        # the binding attempt 2 met is not attempt 1's directory: not this cause
        return "binding_conflict_without_attempt_ones_files"
    at_ns = _requeued_at(root, task)
    if at_ns is None:
        return "requeue_record_missing"
    if _written_since(paths["evaluation"], at_ns):
        return "evaluation_written_since_requeue"
    return None


def _carbon_settled(db, task):
    """Whether ``task``'s exam rows hold no slot: none COUNTED or RESERVED (every row RELEASED: given back, never
    charged). No row at all (a grade cut before its reservation) holds none either."""
    return not db.execute(
        "SELECT 1 FROM exam_graded WHERE submission_id=? AND kind='GRADED' "
        "AND state IN ('COUNTED','RESERVED')",
        (task,),
    ).fetchone()


def _carbon_cut(db, task, paths):
    """A FAILED marker whose exam rows hold no slot (`_carbon_settled`) and whose code is transient
    (`auto_retry.retryable`: never a version-wide one, which a requeue would only meet again).
    """
    from .auto_retry import retryable

    marker = _marker_document(paths["marker"]) or {}
    return retryable(marker.get("code")) and _carbon_settled(db, task)


def _requeue_refusal(root, db, door, task, *, auto=False, seen=frozenset()):
    """None when ``requeue`` accepts the task, else its refusal code (read-only). ``auto`` (the receiver's own
    automatic retry, `auto_retry`): the same criteria without the 4 Nov incident's cause filter; a later attempt's
    automatic retry is `_auto_rearm`'s, never this path.
    """
    if type(task) is not str or not _TASK.fullmatch(task):
        return "not_a_task_id"
    attempt = _failed_attempt(root, task)
    if attempt is None:
        return "already_requeued"
    paths = _paths(root, task, attempt)
    state = _marker(paths["marker"])
    if attempt == _ATTEMPT:
        if state is None:
            return "no_marker"
        if state != "FAILED":
            return "marker_" + state.lower()
        if not auto and not _cause(paths) and not _carbon_cut(db, task, paths):
            # CARBON-CUT REQUEUE (V2, 18 Nov 2026): a FAILED marker (Carbon's by construction) whose exam rows hold
            # no slot is requeueable for any transient code; the 4 Nov cause list still answers for anything else
            return "cause_not_requeueable"
    elif auto:
        return "already_requeued"
    else:
        # handed back once already: only attempt 2's FAILED binding conflict is handed back again
        if state != "FAILED":
            return "already_requeued"
        code = _binding_refusal(root, task, paths)
        if code is not None:
            return "already_requeued" if code == "cause_not_requeueable" else code
    evaluation = _evaluation_refusal(paths)
    if evaluation is not None:
        return evaluation
    return _door_refusal(
        root,
        db,
        door,
        task,
        seen=seen,
        # a given-back twin holds this task back only if THIS path may re-run it (an automatic retry whose twin's
        # retries are spent re-runs this task instead; the recipe still grades once)
        rerun=lambda other, asking: _may_rerun(
            root, db, door, other, auto=auto, seen=asking
        ),
    )


def _may_rerun(root, db, door, task, *, auto, seen):
    """Whether the door's own re-run path for ``task`` accepts it now (read-only): a LATER attempt re-runs by
    ``rearm`` (`_rearm_refusal`; the automatic one with ``auto``), a first attempt by ``requeue`` (`_requeue_refusal`).
    Used by `_twin_blocks`: an earlier given-back twin holds a task back only while this is true.
    """
    later = _restore_attempt(root, task)
    if later is not None and later > _ATTEMPT:
        return _rearm_refusal(root, db, door, task, auto=auto, seen=seen)[2] is None
    return _requeue_refusal(root, db, door, task, auto=auto, seen=seen) is None


#: The door's build re-run log (`lean_recipe.BUILD_RETRIES`, append-only ``{from_task, new_task, chain_root, code, at_ns}``),
#: beside the requeue log.
_BUILD_RETRIES = Path("auto-grade") / "requeued" / "build-retries.jsonl"


def _build_ancestors(root, task):
    """The tasks ``task`` was re-run FROM by the door's own build re-runs (following ``new_task -> from_task`` back to
    the miner's submit), as a set; empty when it is no door re-run or the log is unreadable (nothing is excused then).
    """
    try:
        text = (Path(root) / _BUILD_RETRIES).read_text(encoding="utf-8")
    except OSError:
        return set()
    parent = {}
    for raw in text.splitlines():
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        if (
            type(line) is dict
            and type(line.get("new_task")) is str
            and type(line.get("from_task")) is str
        ):
            parent.setdefault(line["new_task"], line["from_task"])
    found, current = set(), task
    while current in parent and parent[current] not in found | {task}:
        current = parent[current]
        found.add(current)
    return found


def _never_graded(root, db, task):
    """No marker and no exam row: the task never reached a grade (a build re-run's cancelled or failed predecessor)."""
    return _marker(_paths(root, task)["marker"]) is None and not _rows(db, task)


def _given_back_failed(root, db, task):
    """The task was given back on infrastructure and has not run since: its marker is FAILED and every exam row it has
    is FAILED_INFRA (at least one). Such a twin grades only if the door re-runs it."""
    rows = _rows(db, task)
    return (
        _marker(_paths(root, task)["marker"]) == "FAILED"
        and bool(rows)
        and all(status == "FAILED_INFRA" for _id, _state, status, *_rest in rows)
    )


def _twin_blocks(root, db, door, task, other, seen, rerun):
    """Whether same-recipe ``other`` holds the given-back ``task`` back (``given_back_rerun_exists``): any twin that
    can grade or did (a fresh rerun or resubmit) does. A twin given back on infrastructure too (`_given_back_failed`)
    does only when it is the EARLIER one by queue place AND the caller's re-run path may itself re-run it
    (`_may_rerun`), so of several given-back twins of one recipe exactly the earliest re-runnable one runs (the recipe
    still grades once) and none is held
    back by a twin that never runs (live 116, 22 Nov 2026: smiley's rtsk_aec3a4b7 and rtsk_1e40c104, one recipe,
    each refused because of the other, so neither re-ran). An unknown queue place keeps the old answer (blocks).
    """
    if not _given_back_failed(root, db, other):
        return True
    mine, theirs = _arrival_seq(db, task), _arrival_seq(db, other)
    if mine is None or theirs is None:
        return True
    if theirs > mine or other in seen:
        return False
    if rerun is None:
        return _door_refusal(root, db, door, other, seen=seen | {task}) is None
    return rerun(other, seen | {task})


def _door_refusal(root, db, door, task, *, seen=frozenset(), rerun=None):
    """None when the door may grade the task again (never released, no counted / reserved / graded row, its row in
    its owner's store on the served contract and pack, no same-recipe rerun or delivered grade), else the code.
    ``seen``: the later twins already asking (`_twin_blocks`), so a chain of given-back twins is read once.
    ``rerun(other, seen)``: whether the caller's own path (requeue, automatic retry) may re-run a given-back twin;
    None = the door-level answer (this function), for the regrade paths.
    """
    if _released(root, task):
        # its charged-but-undelivered slot was given back by `release`: never re-graded to replace the record
        return "released_not_regraded"
    arrival = _arrival(db, task)
    if arrival is None:
        return "not_submitted_at_this_door"
    given_back = False
    for _id, row_state, status, *_rest in _rows(db, task):
        if row_state in ("COUNTED", "RESERVED"):
            return "exam_row_counted_or_reserved"
        if status == "FAILED_INFRA":
            # given back on infrastructure (A1 and later): the door runs a resubmit of this recipe fresh, so it is
            # re-queued only while no such fresh task exists (checked below), and `mark_requeued` then closes that path
            given_back = True
        if status == "SLOT_RETURNED" or status in _GRADED_STATUSES:
            # a graded outcome, whatever its slot state now: never re-queued (review finding 3)
            return "exam_row_graded"
    if door.served is None:
        return "door_binding_unavailable"
    hotkey, contract = arrival[2], arrival[3]
    if contract != door.served["contract"]:
        return "contract_not_served"
    store = door.store(hotkey) if type(hotkey) is str else None
    if store is None:
        # unreadable now (locked, torn): never archived on a guess (review finding 1)
        return "owner_store_unreadable"
    if task not in store[1]:
        # given back: the miner's resubmit already runs fresh, nothing to archive
        return "given_back_resubmit_runs_fresh" if given_back else "task_row_missing"
    pack, recipes = store
    if pack != door.served["pack"]:
        return "pack_not_served"
    # this task's own build-retry predecessors (the miner's submit and the door's earlier re-runs of it) share its recipe
    # and never grade: they are not a fresh rerun (live 116, 19 Nov 2026: rtsk_bd87af02 and 4 more refused 3 times only
    # because of them). A later re-run, a resubmit, or a predecessor that has a marker or an exam row still counts.
    ancestors = _build_ancestors(root, task) if given_back else set()
    if given_back and any(
        other != task and recipe == recipes[task]
        # a task the miner WITHDREW never grades: it is not a fresh rerun (17 Nov: four custody failures refused only
        # because their withdrawn twin of the same recipe existed)
        and _marker(_paths(root, other)["marker"]) != WITHDRAWN
        and not (other in ancestors and _never_graded(root, db, other))
        and _twin_blocks(root, db, door, task, other, seen, rerun)
        for other, recipe in recipes.items()
    ):
        # a fresh rerun (or another task) of this same recipe exists: it grades, this one never does twice
        return "given_back_rerun_exists"
    for other, recipe in recipes.items():
        if (
            other != task
            and recipe == recipes[task]
            and _marker(_paths(root, other)["marker"]) in _DELIVERED
        ):
            return "same_recipe_already_graded"
    return None


def _decision(root, db, door, task, *, auto=False):
    """``(action, refusal)``: ``("requeue", None)``, ``("archive", None)`` for a task the door cannot resolve that a
    resubmit will recreate, or ``(None, code)``."""
    code = _requeue_refusal(root, db, door, task, auto=auto)
    if code is None:
        return "requeue", None
    if code == "task_row_missing":
        return "archive", None
    return None, code


def _grade_wall(db):
    """``(mean wall seconds, samples)`` of this door's counted grades (reserve to settle), or ``(None, 0)``."""
    row = db.execute(
        "SELECT AVG(settled_ns - reserved_ns), COUNT(*) FROM exam_graded WHERE kind='GRADED' "
        "AND state='COUNTED' AND settled_ns IS NOT NULL AND settled_ns > reserved_ns"
    ).fetchone()
    return (None, 0) if not row[1] else (row[0] / 1e9, row[1])


def _iso(at_ns):
    return (
        datetime.datetime.fromtimestamp(at_ns / 1e9, tz=datetime.UTC)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def scan(root, *, split=DEFAULT_SPLIT):
    """Read-only: the tasks ``requeue`` accepts now, the refusal counts, and the cost (see the module text)."""
    edge_ns = int(datetime.datetime.fromisoformat(split).timestamp()) * 1_000_000_000
    markers = Path(root) / "auto-grade" / "markers"
    failed = sorted(
        path.stem
        for path in markers.glob("rtsk_*.json")
        if _TASK.fullmatch(path.stem) and _marker(path) == "FAILED"
    )
    ledger, _cap = _ledger(root)
    door = _Door(root)
    out = {
        "schema": SCHEMA,
        "action": "list",
        "split": split,
        "failed_markers": len(failed),
        "eligible": {"before_split": [], "since_split": []},
        "archive_for_resubmit": [],
        "arrived": {},
        "refused_counts": {},
    }
    with ledger._db() as db:
        for task in failed:
            action, code = _decision(root, db, door, task)
            if action is None:
                out["refused_counts"][code] = out["refused_counts"].get(code, 0) + 1
                continue
            if action == "archive":
                out["archive_for_resubmit"].append(task)
                continue
            at_ns = _arrival(db, task)[0]
            group = "since_split" if at_ns >= edge_ns else "before_split"
            out["eligible"][group].append(task)
            out["arrived"][task] = _iso(at_ns)
        wall, samples = _grade_wall(db)
    count = sum(len(v) for v in out["eligible"].values())
    out["eligible_counts"] = {k: len(v) for k, v in out["eligible"].items()}
    out["cost"] = {
        "requeue_count": count,
        "mean_grade_wall_seconds": None if wall is None else round(wall, 1),
        "grade_wall_samples": samples,
        "estimated_grade_hours": (
            None if wall is None else round(count * wall / 3600, 2)
        ),
        "order": "one grade at a time per door, interleaved with live submissions in task-id order",
    }
    return out


def _fee_refusal(root, task, *, apply):
    """PR 1437 `C7` (owner fee values, 28 Nov 2026): a paid task gets a retry credit OR a free re-run, never
    both. Applied only: an unredeemed credit is withdrawn before the remedy runs; a credit the miner already holds
    or spent refuses it (``fee_credit_redeemed``). With no fee ledger on this host, or no fee record for the task,
    None: the remedy runs exactly as before. A dry run never touches the fee ledger."""
    if not apply:
        return None
    from .submission_fee import remedy_refusal_for_root

    return remedy_refusal_for_root(root, task)


def requeue(root, tasks, *, apply=False, clock=time.time_ns, auto=False):
    """``{"requeued": [...], "refused": {task: code}}`` for each task (see the module text). ``auto``: the receiver's
    own one automatic retry (`auto_retry`), logged as such."""
    out = {
        "schema": SCHEMA,
        "action": "requeue",
        "apply": apply,
        "requeued": [],
        "archived": [],
        "refused": {},
    }
    ledger, cap = _ledger(root)
    door = _Door(root)
    for task in tasks:
        if auto and type(task) is str and _TASK.fullmatch(task):
            later = _restore_attempt(root, task)
            if later is None:
                out["refused"][task] = "attempts_unreadable_or_exhausted"
                continue
            if later > _ATTEMPT:
                refusal = _auto_rearm(
                    root, ledger, cap, door, task, apply=apply, clock=clock
                )
                if refusal is not None:
                    out["refused"][task] = refusal
                else:
                    out["requeued"].append(task)
                continue
        with ledger._db() as db:
            action, code = _decision(root, db, door, task, auto=auto)
        if action is None:
            out["refused"][task] = code
            continue
        fee_refusal = _fee_refusal(root, task, apply=apply)
        if fee_refusal is not None:
            out["refused"][task] = fee_refusal
            continue
        if apply:
            attempt = _failed_attempt(root, task)
            paths = _paths(root, task, attempt)
            paths["kept_marker"].parent.mkdir(mode=0o700, exist_ok=True)
            # Its one bypass of the round/day limits is on record before the grader can see the task.
            cap.mark_requeued(task, attempt=attempt + 1)
            if paths["failure"].exists():
                # Evidence first, so attempt 2 can write its own (create-only) failure file.
                os.replace(paths["failure"], paths["kept_failure"])
            # Attempt 1's create-only evaluation files too, so attempt 2 binds and grades under its own entry.
            kept_evaluation = _keep_evaluation(paths)
            _mark_regenerate(paths, task, attempt)
            # The commit point: with no marker, the grader's next tick takes the task.
            os.replace(paths["marker"], paths["kept_marker"])
            with open(
                paths["kept_marker"].parent / "requeues.jsonl", "a", encoding="utf-8"
            ) as log:
                log.write(
                    json.dumps(
                        {
                            "task": task,
                            "attempt": attempt + 1,
                            "kind": action,
                            "evaluation_kept": kept_evaluation,
                            "at_ns": int(clock()),
                            **({"auto": True} if auto else {}),
                        },
                        sort_keys=True,
                    )
                    + "\n"
                )
        out["requeued" if action == "requeue" else "archived"].append(task)
    return out


def _requeued_at(root, task):
    """The ``at_ns`` of the task's attempt-2 line in ``requeued/requeues.jsonl``, or None."""
    log = Path(root) / "auto-grade" / "requeued" / "requeues.jsonl"
    try:
        lines = log.read_text().splitlines()
    except OSError:
        return None
    found = None
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if (
            type(record) is dict
            and record.get("task") == task
            and record.get("attempt") == _ATTEMPT + 1
            and record.get("kind") in ("requeue", "archive")
            and type(record.get("at_ns")) is int
        ):
            found = record["at_ns"]
    return found


def _written_since(directory, at_ns):
    """Whether anything in ``directory`` (itself included) was written at or after ``at_ns``, or cannot be read."""
    try:
        if os.lstat(directory).st_mtime_ns >= at_ns:
            return True
        for parent, names, files in os.walk(directory):
            for name in (*names, *files):
                info = os.lstat(Path(parent) / name)
                if stat.S_ISLNK(info.st_mode) or info.st_mtime_ns >= at_ns:
                    return True
    except OSError:
        return True
    return False


def _keep_evaluation_refusal(root, db, task):
    """None when ``keep_evaluation`` accepts the task, else its refusal code (read-only)."""
    if type(task) is not str or not _TASK.fullmatch(task):
        return "not_a_task_id"
    paths = _paths(root, task)
    if not paths["kept_marker"].exists():
        return "not_requeued"
    code = _evaluation_refusal(paths)
    if code is not None:
        return code
    if not paths["evaluation"].exists():
        return "no_evaluation_directory"
    state = _marker(paths["marker"])
    if state == "FAILED":
        try:
            text = paths["failure"].read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        return "failed_again_use_requeue" if BINDING_CAUSE in text else "marker_failed"
    if state is not None:
        return "marker_" + state.lower()
    if any(row[1] == "RESERVED" for row in _rows(db, task)):
        return "grade_in_flight"
    at_ns = _requeued_at(root, task)
    if at_ns is None:
        return "requeue_record_missing"
    if _written_since(paths["evaluation"], at_ns):
        # attempt 2 has written there already: not attempt 1's alone, never moved on a guess
        return "evaluation_written_since_requeue"
    return None


def keep_evaluation(root, tasks, *, apply=False, clock=time.time_ns):
    """``{"kept": [...], "refused": {task: code}}``: keep attempt 1's evaluation directory of tasks re-queued before
    ``requeue`` did so itself (see the module text)."""
    out = {
        "schema": SCHEMA,
        "action": "keep_evaluation",
        "apply": apply,
        "kept": [],
        "refused": {},
    }
    ledger, _cap = _ledger(root)
    for task in tasks:
        with ledger._db() as db:
            code = _keep_evaluation_refusal(root, db, task)
        if code is not None:
            out["refused"][task] = code
            continue
        if apply:
            paths = _paths(root, task)
            _keep_evaluation(paths)
            with open(
                paths["kept_marker"].parent / "requeues.jsonl", "a", encoding="utf-8"
            ) as log:
                log.write(
                    json.dumps(
                        {
                            "task": task,
                            "attempt": _ATTEMPT + 1,
                            "kind": "keep_evaluation",
                            "at_ns": int(clock()),
                        },
                        sort_keys=True,
                    )
                    + "\n"
                )
        out["kept"].append(task)
    return out


def _ladder_shows_round(db, row):
    """Whether the miner's Ladder may show a grade from this row's round: a document of that epoch, or one written
    since the slot was reserved that names no epoch (fail closed)."""
    _id, _state, _status, hotkey, challenge_id, exam_key, epoch, reserved_ns = row
    for table in ("ladder_feedback_v2", "ladder_feedback"):
        try:
            found = db.execute(
                f"SELECT best, latest, updated_ns FROM {table} WHERE hotkey=? AND "
                "challenge_id=? AND exam_key=?",
                (hotkey, challenge_id, exam_key),
            ).fetchall()
        except sqlite3.OperationalError:  # no Ladder table: nothing was shown
            continue
        for best, latest, updated_ns in found:
            for raw in (best, latest):
                if raw is None:
                    continue
                try:
                    document = json.loads(raw)
                except ValueError:
                    return True
                shown = document.get("epoch") if type(document) is dict else None
                if shown == epoch:
                    return True
                if shown is None and updated_ns >= reserved_ns:
                    return True
    return False


def release(root, task, *, apply=False, clock=time.time_ns):
    """Give back one COUNTED slot whose grade was never delivered (see the module text)."""
    out = {"schema": SCHEMA, "action": "release", "apply": apply, "task": task}
    if type(task) is not str or not _TASK.fullmatch(task):
        return {**out, "refused": "not_a_task_id"}
    state = _marker(_paths(root, task)["marker"])
    if state != "FAILED":
        return {
            **out,
            "refused": (
                "grade_not_finished"
                if state is None
                else "grade_delivered_or_unreadable"
            ),
        }
    ledger, cap = _ledger(root)
    with ledger._db() as db:
        counted = [row for row in _rows(db, task) if row[1] == "COUNTED"]
        if len(counted) != 1:
            return {**out, "refused": "release_no_single_counted_row"}
        if _ladder_shows_round(db, counted[0]):
            return {**out, "refused": "ladder_shows_this_round"}
    row = counted[0]
    before = {"row": row[0], "prior_state": row[1], "prior_status": row[2]}
    if not apply:
        return {**out, "released": before}
    from .exam_cap import ExamCapRefused

    try:
        done = cap.release_undelivered(task)
    except ExamCapRefused as refused:
        return {**out, "refused": refused.code}
    record = {
        "task": task,
        "row": done["row"],
        "prior_state": done["prior_state"],
        "prior_status": done["prior_status"],
        "state": "RELEASED",
        "status": "FAILED_INFRA",
        "reason": "result_not_delivered",
        "at_ns": int(clock()),
    }
    directory = _paths(root, task)["kept_marker"].parent
    directory.mkdir(mode=0o700, exist_ok=True)
    with open(directory / "releases.jsonl", "a", encoding="utf-8") as log:
        log.write(json.dumps(record, sort_keys=True) + "\n")
    return {
        **out,
        "released": before,
        "after": {"state": "RELEASED", "status": "FAILED_INFRA"},
    }


_RULING = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{2,95}")
#: The marker code and next step a re-classed task shows (`auto_retry.NEXT_STEPS`: "slot_returned").
RECLASSED_CODE = "reclassed_not_the_candidates"
#: The counted candidate outcomes ``reclass`` may give back: ``{marker code: (the exam row's status, the record's reason)}``.
RECLASSED_OUTCOMES = {
    "WORKER_WALL_LIMIT_REACHED": (
        "WORKER_WALL_LIMIT_REACHED",
        "counted_wall_stop_ruled_not_the_candidates",
    ),
    "nonfinite_output": (
        "NONFINITE_OUTPUT",
        "counted_nonfinite_output_ruled_not_the_candidates",
    ),
}


def _marker_body(path):
    """The marker's ``(state, code)``, or ``(None, None)`` when it is absent, a link, unreadable or not a marker."""
    body = _marker_document(path)
    return (None, None) if body is None else (body.get("state"), body.get("code"))


def _marker_document(path):
    """The marker's parsed document, or None when it is absent, a link, unreadable or not a marker."""
    from .auto_grade import SCHEMA as MARKER_SCHEMA

    if path.is_symlink():
        return None
    try:
        body = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    if type(body) is not dict or body.get("schema") != MARKER_SCHEMA:
        return None
    return body


def _replace_marker_keep(paths, task, old_bytes):
    """Keep the old marker byte-for-byte (create-only, fsynced) and return the kept copy's sha256."""
    kept_directory = paths["kept_marker"].parent / "reclass-kept"
    kept_directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    kept = kept_directory / (task + ".json")
    digest = hashlib.sha256(old_bytes).hexdigest()
    try:
        fd = os.open(kept, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        # a run that stopped after keeping: the same bytes are fine, anything else is a conflict
        if hashlib.sha256(kept.read_bytes()).hexdigest() != digest:
            raise
    else:
        with os.fdopen(fd, "wb") as handle:
            handle.write(old_bytes)
            handle.flush()
            os.fsync(handle.fileno())
    return digest


def _write_reclassed_marker(paths, task, entry_id):
    """The re-classed marker: a temporary file in ``markers/`` (never named ``*.json``), fsynced, then ``os.replace``d over
    the old marker (atomic: the task is never without one)."""
    from .auto_grade import SCHEMA as MARKER_SCHEMA

    body = {
        "schema": MARKER_SCHEMA,
        "submission_id": task,
        "state": "FAILED",
        "code": RECLASSED_CODE,
        "entry_id": entry_id,
        "next_step": "slot_returned",
    }
    temporary = paths["marker"].parent / (task + ".json.reclass-tmp")
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as handle:
            json.dump(body, handle, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, paths["marker"])
    except OSError:
        with contextlib.suppress(OSError):
            temporary.unlink()
        raise


def _wall_stop_row(root, task):
    """The task's LAST ``wall-stops.jsonl`` row (counts and booleans only), or None."""
    path = Path(root) / "auto-grade" / "wall-stops.jsonl"
    found = None
    try:
        for line in path.read_text().splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if type(row) is dict and row.get("task") == task:
                found = {k: v for k, v in row.items() if k != "task"}
    except OSError:
        return None
    return found


def _log_lines(root, name, task):
    """The task's lines of ``requeued/<name>`` (parsed objects), oldest first."""
    log = Path(root) / "auto-grade" / "requeued" / name
    found = []
    try:
        for line in log.read_text().splitlines():
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if type(record) is dict and record.get("task") == task:
                found.append(record)
    except OSError:
        pass
    return found


def _reclass_records(root, task):
    return _log_lines(root, "reclass.jsonl", task)


def _release_logged(root, task):
    return bool(_log_lines(root, "releases.jsonl", task))


def _resumable(root, task, paths, records):
    """The state of an interrupted ``reclass`` that ``--apply`` may FINISH, or None. All must hold: the kept copy of the
    old marker exists, the current marker is byte-identical to it (so it was never replaced) and is a counted wall stop,
    the exam row is exactly one GRADED row RELEASED / FAILED_INFRA (the give-back happened), and the task has either no
    reclass record (the process died before writing it) or only records saying the marker was not replaced.
    """
    kept = paths["kept_marker"].parent / "reclass-kept" / (task + ".json")
    try:
        kept_bytes = kept.read_bytes()
        current = paths["marker"].read_bytes()
    except OSError:
        return None
    if kept_bytes != current or paths["marker"].is_symlink():
        return None
    document = _marker_document(paths["marker"])
    if (
        document is None
        or document.get("state") != "CANDIDATE_FAILED"
        or document.get("code") not in RECLASSED_OUTCOMES
    ):
        return None
    if any(record.get("marker_replaced") is not False for record in records):
        return None
    ledger, _cap = _ledger(root)
    with ledger._db() as db:
        rows = _rows(db, task)
    if len(rows) != 1 or (rows[0][1], rows[0][2]) != ("RELEASED", "FAILED_INFRA"):
        return None
    return {
        "row": rows[0][0],
        "kept_sha256": hashlib.sha256(kept_bytes).hexdigest(),
        "entry_id": document.get("entry_id"),
        "code": document["code"],
    }


def _resume(root, task, paths, resumable, records, out, *, ruling, clock):
    """Finish an interrupted reclass: the marker (and the record, when none exists). Nothing else is touched."""
    if records and records[-1].get("ruling") != ruling:
        return {**out, "refused": "ruling_differs_from_the_interrupted_run"}
    wall_stop = _wall_stop_row(root, task)
    shown = {
        "row": resumable["row"],
        "marker_kept_sha256": resumable["kept_sha256"],
        "after": {"state": "RELEASED", "status": "FAILED_INFRA"},
    }
    if not out["apply"]:
        return {**out, "would_resume": shown, "wall_stop": wall_stop}
    try:
        _write_reclassed_marker(paths, task, resumable["entry_id"])
    except OSError:
        return {**out, "refused": "reclass_marker_replace_failed"}
    earlier = records[-1] if records else {}
    record = {
        "task": task,
        "row": resumable["row"],
        # the give-back itself is the interrupted run's: its prior state is in its record, or unknown when it left none
        "prior_state": earlier.get("prior_state"),
        "prior_status": earlier.get("prior_status"),
        "marker_state": "CANDIDATE_FAILED",
        "marker_code": resumable["code"],
        "marker_kept_sha256": resumable["kept_sha256"],
        "marker_replaced": True,
        "resumed": True,
        "state": "RELEASED",
        "status": "FAILED_INFRA",
        "reason": RECLASSED_OUTCOMES[resumable["code"]][1],
        "ruling": ruling,
        "wall_stop": wall_stop,
        "at_ns": int(clock()),
    }
    directory = paths["kept_marker"].parent
    directory.mkdir(mode=0o700, exist_ok=True)
    with open(directory / "reclass.jsonl", "a", encoding="utf-8") as log:
        log.write(json.dumps(record, sort_keys=True) + "\n")
    return {
        **out,
        "resumed": shown,
        "marker": {"replaced": True, "kept_sha256": resumable["kept_sha256"]},
        "wall_stop": wall_stop,
    }


def reclass(root, task, *, ruling, apply=False, clock=time.time_ns):
    """Give back one COUNTED candidate wall stop the Validator ruled was not the candidate's (see the module text)."""
    out = {
        "schema": SCHEMA,
        "action": "reclass",
        "apply": apply,
        "task": task,
        "ruling": ruling,
    }
    if type(task) is not str or not _TASK.fullmatch(task):
        return {**out, "refused": "not_a_task_id"}
    if type(ruling) is not str or not _RULING.fullmatch(ruling):
        return {**out, "refused": "ruling_id_required"}
    records = _reclass_records(root, task)
    if _release_logged(root, task) or any(
        record.get("marker_replaced") is True for record in records
    ):
        return {**out, "refused": "already_given_back"}
    paths = _paths(root, task)
    resumable = _resumable(root, task, paths, records)
    if resumable is not None:
        return _resume(
            root, task, paths, resumable, records, out, ruling=ruling, clock=clock
        )
    if records:
        # an incomplete earlier run whose state is no longer what it left: nothing to finish, nothing to redo
        return {**out, "refused": "already_given_back"}
    state, code = _marker_body(paths["marker"])
    if state != "CANDIDATE_FAILED" or code not in RECLASSED_OUTCOMES:
        return {**out, "refused": "marker_is_not_a_counted_wall_stop"}
    status, reason = RECLASSED_OUTCOMES[code]
    ledger, cap = _ledger(root)
    with ledger._db() as db:
        counted = [
            row for row in _rows(db, task) if row[1] == "COUNTED" and row[2] == status
        ]
        if len(counted) != 1 or len(_rows(db, task)) != 1:
            return {**out, "refused": "reclass_no_single_counted_wall_row"}
    row = counted[0]
    before = {"row": row[0], "prior_state": row[1], "prior_status": row[2]}
    wall_stop = _wall_stop_row(root, task)
    if not apply:
        return {**out, "reclassed": before, "wall_stop": wall_stop}
    from .exam_cap import ExamCapRefused

    try:
        old_bytes = paths["marker"].read_bytes()
    except OSError:
        return {**out, "refused": "marker_is_not_a_counted_wall_stop"}
    document = _marker_document(paths["marker"]) or {}
    try:
        kept_sha256 = _replace_marker_keep(paths, task, old_bytes)
    except OSError:
        return {**out, "refused": "reclass_kept_copy_unavailable"}
    try:
        done = cap.reclass_counted_wall(task, status=status)
    except ExamCapRefused as refused:
        return {**out, "refused": refused.code}
    marker_replaced = True
    try:
        _write_reclassed_marker(paths, task, document.get("entry_id"))
    except OSError:
        marker_replaced = False  # the ledger row is given back; the record below says the marker still needs replacing
    record = {
        "task": task,
        "row": done["row"],
        "prior_state": done["prior_state"],
        "prior_status": done["prior_status"],
        "marker_state": state,
        "marker_code": code,
        "marker_kept_sha256": kept_sha256,
        "marker_replaced": marker_replaced,
        "state": "RELEASED",
        "status": "FAILED_INFRA",
        "reason": reason,
        "ruling": ruling,
        "wall_stop": wall_stop,
        "at_ns": int(clock()),
    }
    directory = paths["kept_marker"].parent
    directory.mkdir(mode=0o700, exist_ok=True)
    with open(directory / "reclass.jsonl", "a", encoding="utf-8") as log:
        log.write(json.dumps(record, sort_keys=True) + "\n")
    return {
        **out,
        "reclassed": before,
        "after": {"state": "RELEASED", "status": "FAILED_INFRA"},
        "marker": {"replaced": marker_replaced, "kept_sha256": kept_sha256},
        "wall_stop": wall_stop,
    }


def _stuck(root, task):
    """Whether ``task`` is one of this door's A2 stuck tasks: handed back or archived by ``requeue``, released by
    ``release``, or still FAILED for the registration cause."""
    paths = _paths(root, task)
    if paths["kept_marker"].exists():
        return True
    released = paths["kept_marker"].parent / "releases.jsonl"
    try:
        if any(
            json.loads(line).get("task") == task
            for line in released.read_text().splitlines()
            if line.strip()
        ):
            return True
    except (OSError, ValueError, AttributeError):
        pass
    return _marker(paths["marker"]) == "FAILED" and _cause(paths)


def _released(root, task):
    """Whether ``release`` (or ``reclass``) gave this task's slot back (its line in ``requeued/releases.jsonl`` or
    ``requeued/reclass.jsonl``)."""
    for name in ("releases.jsonl", "reclass.jsonl"):
        log = Path(root) / "auto-grade" / "requeued" / name
        try:
            if any(
                json.loads(line).get("task") == task
                for line in log.read_text().splitlines()
                if line.strip()
            ):
                return True
        except (OSError, ValueError, AttributeError):
            continue
    return False


def _ns(text):
    return int(datetime.datetime.fromisoformat(text).timestamp() * 1_000_000_000)


def return_slots(
    root, stuck, *, window_start, window_end, apply=False, clock=time.time_ns
):
    """OWNER-RESUBMIT-SLOT-PROMISE-KEEP-01 (owner 4 Nov, option A): ONE released slot per A2-listed stuck task, for a
    GRADED resubmit (a COUNTED row) by the SAME hotkey at THIS door that arrived inside ``[window_start, window_end]``
    (the miner note's post time to this door's A1 LIVE + checked time, UTC). The resubmit's grade stands, never
    rescored; only its slot goes back, through `ExamCap.return_promised_slot`. Pairs are made in arrival order, each
    resubmit used once, and logged to ``requeued/slot-returns.jsonl`` (a re-run skips what is logged).
    """
    start, end = _ns(window_start), _ns(window_end)
    out = {
        "schema": SCHEMA,
        "action": "return_slots",
        "apply": apply,
        "window": [window_start, window_end],
        "returned": {},
        "unmatched": [],
        "refused": {},
    }
    if not start < end:
        return {**out, "refused": {"window": "window_empty_or_reversed"}}
    log_path = Path(root) / "auto-grade" / "requeued" / "slot-returns.jsonl"
    done = []
    try:
        done = [
            json.loads(line)
            for line in log_path.read_text().splitlines()
            if line.strip()
        ]
    except (OSError, ValueError):
        done = []
    used = {record.get("resubmit") for record in done}
    paired = {record.get("stuck") for record in done}
    ledger, cap = _ledger(root)
    tasks = []
    for task in stuck:
        if type(task) is not str or not _TASK.fullmatch(task):
            out["refused"][str(task)] = "not_a_task_id"
        elif task in paired:
            out["refused"][task] = "already_returned"
        elif not _stuck(root, task):
            out["refused"][task] = "not_a_stuck_task"
        else:
            tasks.append(task)
    stuck_set = set(stuck)
    plan = []
    with ledger._db() as db:
        arrivals = []
        for task in tasks:
            arrival = _arrival(db, task)
            if arrival is None or type(arrival[2]) is not str:
                out["refused"][task] = "stuck_not_at_this_door"
            else:
                arrivals.append((arrival[0], task, arrival[2]))
        for _at, task, hotkey in sorted(arrivals):
            found = None
            for resubmit, _first in db.execute(
                "SELECT submission_id, MIN(at_ns) AS first_ns FROM attempts WHERE kind='OUTCOME' "
                "AND hotkey=? AND submission_id IS NOT NULL GROUP BY submission_id "
                "HAVING first_ns>=? AND first_ns<=? ORDER BY first_ns, submission_id",
                (hotkey, start, end),
            ).fetchall():
                if resubmit in stuck_set or resubmit in used:
                    continue
                counted = db.execute(
                    "SELECT COUNT(*) FROM exam_graded WHERE submission_id=? AND hotkey=? "
                    "AND kind='GRADED' AND state='COUNTED'",
                    (resubmit, hotkey),
                ).fetchone()[0]
                delivered = _marker(_paths(root, resubmit)["marker"]) in _DELIVERED
                if counted == 1 and delivered:
                    found = resubmit
                    break
            if found is None:
                out["unmatched"].append(task)
            else:
                used.add(found)
                plan.append((task, found))
    for task, resubmit in plan:
        if apply:
            from .exam_cap import ExamCapRefused

            try:
                before = cap.return_promised_slot(resubmit)
            except ExamCapRefused as refused:
                out["refused"][task] = refused.code
                continue
            log_path.parent.mkdir(mode=0o700, exist_ok=True)
            with open(log_path, "a", encoding="utf-8") as log:
                log.write(
                    json.dumps(
                        {
                            "stuck": task,
                            "resubmit": resubmit,
                            "row": before["row"],
                            "prior_state": before["prior_state"],
                            "prior_status": before["prior_status"],
                            "state": "RELEASED",
                            "status": "SLOT_RETURNED",
                            "reason": "OWNER-RESUBMIT-SLOT-PROMISE-KEEP-01",
                            "at_ns": int(clock()),
                        },
                        sort_keys=True,
                    )
                    + "\n"
                )
        out["returned"][resubmit] = task
    return out


#: ``restore-platform`` (Lead 17 Nov, 116 after the img21 migration): every grade met ``leg_minimum_platform_mismatch``
#: (the pack's leg minimums bound to the pre-migration judge image, `physical_dual_pack.leg_minimum_platform`): a Carbon
#: gap, never the candidate's, nothing charged. Once the gap is closed (the pack, or a ruled image binding), such a task
#: is handed back ONCE more whatever attempt it reached (the one-automatic-retry and ``requeue`` limits do not apply to
#: a version-wide gap they could never fix), with every ``requeue`` door check, under a recorded ruling id. The grader
#: records such a grade as a GRADED marker keeping the code (its exam row RELEASED / UNAVAILABLE), a FAILED one when
#: given back on infrastructure: both are taken, only on the platform code.
PLATFORM_CAUSE = "leg_minimum_platform_mismatch"
RESTORES = "restores.jsonl"
#: The last attempt a restore may hand back (a bound on the kept-file scan, not a policy number).
_RESTORE_LAST_ATTEMPT = 8


def _restore_attempt(root, task):
    """The attempt the task's current marker records (1 + the attempts already kept), or None."""
    for attempt in range(1, _RESTORE_LAST_ATTEMPT + 1):
        kept = _paths(root, task, attempt)["kept_marker"]
        if kept.is_symlink():
            return None
        if not kept.exists():
            return attempt
    return None


def _restore_paths(root, task, attempt):
    paths = _paths(root, task, attempt)
    paths["kept_evaluation"] = (
        paths["kept_marker"].parent / f"{task}.attempt-{attempt}.evaluation"
    )
    return paths


def _platform_cause(paths):
    """Whether the current FAILED attempt failed on the leg-minimum platform binding (its marker code, else its private
    failure evidence)."""
    _state, code = _marker_body(paths["marker"])
    if type(code) is str and PLATFORM_CAUSE in code:
        return True
    try:
        text = paths["failure"].read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return PLATFORM_CAUSE in text


def _restore_refusal(root, db, door, task):
    """``(attempt, None)`` when ``restore_platform`` accepts the task, else ``(None, code)`` (read-only)."""
    if type(task) is not str or not _TASK.fullmatch(task):
        return None, "not_a_task_id"
    if _log_lines(root, RESTORES, task) or any(
        record.get("kind") == "restore"
        for record in _log_lines(root, "requeues.jsonl", task)
    ):
        return None, "already_restored"
    attempt = _restore_attempt(root, task)
    if attempt is None:
        return None, "attempts_unreadable_or_exhausted"
    paths = _restore_paths(root, task, attempt)
    state = _marker(paths["marker"])
    if state is None:
        return None, "no_marker"
    if state == "GRADED":
        # the grader's record of a grade that could not be computed (`auto_grade`: a GRADED marker keeping its typed
        # reason, the exam row RELEASED / UNAVAILABLE): only one whose OWN marker code names the platform cause
        _state, reason = _marker_body(paths["marker"])
        if type(reason) is not str or PLATFORM_CAUSE not in reason:
            return None, "cause_not_platform"
    elif state != "FAILED":
        return None, "marker_" + state.lower()
    elif not _platform_cause(paths):
        return None, "cause_not_platform"
    code = _evaluation_refusal(paths) or _door_refusal(root, db, door, task)
    return (attempt, None) if code is None else (None, code)


def restore_platform(root, tasks, *, ruling, apply=False, clock=time.time_ns):
    """``{"restored": [...], "refused": {task: code}}``: each task that failed on ``leg_minimum_platform_mismatch``
    is handed back to the grader once (see ``PLATFORM_CAUSE``): its next grade spends nothing of the miner's round or
    day and stays on its original arrival epoch (`ExamCap.mark_requeued`, the same reuse of its own row as
    ``requeue``). Dry run unless ``apply``. Run it only after the gap is closed on this door, else it fails again.
    """
    out = {
        "schema": SCHEMA,
        "action": "restore-platform",
        "apply": apply,
        "ruling": ruling,
        "restored": [],
        "refused": {},
    }
    if type(ruling) is not str or not _RULING.fullmatch(ruling):
        return {**out, "refused": {"*": "ruling_id_required"}}
    ledger, cap = _ledger(root)
    door = _Door(root)
    for task in tasks:
        with ledger._db() as db:
            attempt, code = _restore_refusal(root, db, door, task)
        if code is not None:
            out["refused"][task] = code
            continue
        fee_refusal = _fee_refusal(root, task, apply=apply)
        if fee_refusal is not None:
            out["refused"][task] = fee_refusal
            continue
        if apply:
            paths = _restore_paths(root, task, attempt)
            _hand_back_once(
                paths,
                task,
                attempt,
                cap,
                log_name=RESTORES,
                kind="restore",
                cause=PLATFORM_CAUSE,
                ruling=ruling,
                clock=clock,
            )
        out["restored"].append(task)
    return out


def _hand_back_once(paths, task, attempt, cap, *, log_name, kind, cause, ruling, clock):
    """Hand a task back to the grader once (``restore-platform``, ``restore-allowance``): the line is on record
    first, then its one round/day bypass, then the old attempt's files are kept and the marker moved last.
    """
    paths["kept_marker"].parent.mkdir(mode=0o700, exist_ok=True)
    line = {
        "task": task,
        "attempt": attempt + 1,
        "kind": kind,
        "cause": cause,
        "ruling": ruling,
        "evaluation_kept": paths["evaluation"].is_dir(),
        "at_ns": int(clock()),
    }
    # once per task, fail closed: the hand-back is on record before anything moves (a crash below leaves the
    # task refused ``already_restored`` for the operator, never handed back twice)
    with open(paths["kept_marker"].parent / log_name, "a", encoding="utf-8") as log:
        log.write(json.dumps(line, sort_keys=True) + "\n")
    # the one bypass of the round/day limits is on record before the grader can see the task
    cap.mark_requeued(task, attempt=attempt + 1)
    if paths["failure"].exists():
        os.replace(paths["failure"], paths["kept_failure"])
    _keep_evaluation(paths)
    _mark_regenerate(paths, task, attempt)
    # the commit point: with no marker, the grader's next tick takes the task
    os.replace(paths["marker"], paths["kept_marker"])
    with open(
        paths["kept_marker"].parent / "requeues.jsonl", "a", encoding="utf-8"
    ) as log:
        log.write(json.dumps(line, sort_keys=True) + "\n")


#: ``restore-allowance`` (Validator-2's ruling, 18 Nov 2026, V2_RULING.md in A100_INFER_STREAM_TIMEOUT_20261117): a
#: task that waited in OUR queue and was then refused ``exam_daily_allowance_reached`` at its reservation is Carbon's
#: (the wait spent the miner's day, not the miner). The grader records it as a GRADED marker keeping that code. Its exam
#: rows (`_allowance_rows_refusal`, V2's ruling (a), 18 Nov): none (nothing was ever reserved), or only rows RELEASED /
#: FAILED_INFRA (given back on Carbon's infrastructure, never charged) with at most its one earlier bypass, SPENT on that
#: FAILED_INFRA attempt (rtsk_c177bae9: requeued, its re-grade given back at 02:28Z, then refused on the day). Such a task
#: is handed back ONCE, under a recorded ruling id and an explicit id list, with every ``requeue`` door check: its one
#: round/day bypass is armed (re-armed when spent: `ExamCap.mark_requeued`), so its next grade spends nothing of the
#: miner's round or day and stays on its ORIGINAL arrival epoch; its first signed OUTCOME (its queue place) is never
#: touched. The root fix (the allowance binds at admission; a spent bypass re-arms) is a separate change.
ALLOWANCE_CAUSE = "exam_daily_allowance_reached"
ALLOWANCE_RESTORES = "allowance_restores.jsonl"


def _arrival_seq(db, task):
    """The ledger seq of the task's first signed OUTCOME (its queue place), or None."""
    row = db.execute(
        "SELECT seq FROM attempts WHERE kind='OUTCOME' AND submission_id=? ORDER BY seq LIMIT 1",
        (task,),
    ).fetchone()
    return None if row is None else row[0]


def _allowance_rows_refusal(db, task, attempt):
    """None when the task's exam rows are the shape ``restore_allowance`` takes (see ``ALLOWANCE_CAUSE``), else the
    code. ``attempt``: the attempt its current marker records (its bypass is armed for ``attempt + 1``).
    """
    rows = _rows(db, task)
    if any(
        (row_state, status) != ("RELEASED", "FAILED_INFRA")
        for _id, row_state, status, *_rest in rows
    ):
        # a COUNTED / RESERVED row, or a RELEASED one that was charged or graded: not this case
        return "exam_row_present"
    requeue = db.execute(
        "SELECT attempt, reserved_ns FROM exam_requeues WHERE submission_id=?", (task,)
    ).fetchone()
    if requeue is None:
        return None
    if not rows:
        return "exam_row_present"  # a bypass with no row it was spent on: not this case
    if requeue[1] is None:
        # unspent: its next grade already draws no allowance
        return "bypass_still_armed"
    if requeue[0] >= attempt + 1:
        return "bypass_attempt_ahead"  # `mark_requeued` could not re-arm it
    return None


def _allowance_refusal(root, db, door, task):
    """``(attempt, None)`` when ``restore_allowance`` accepts the task, else ``(None, code)`` (read-only)."""
    if type(task) is not str or not _TASK.fullmatch(task):
        return None, "not_a_task_id"
    if _log_lines(root, ALLOWANCE_RESTORES, task) or any(
        record.get("kind") == "restore-allowance"
        for record in _log_lines(root, "requeues.jsonl", task)
    ):
        return None, "already_restored"
    attempt = _restore_attempt(root, task)
    if attempt is None:
        return None, "attempts_unreadable_or_exhausted"
    paths = _restore_paths(root, task, attempt)
    state, code = _marker_body(paths["marker"])
    if state is None:
        return None, "no_marker"
    if state != "GRADED":
        return None, "marker_" + str(state).lower()
    if code != ALLOWANCE_CAUSE:
        return None, "cause_not_allowance"
    refusal = (
        _allowance_rows_refusal(db, task, attempt)
        or _evaluation_refusal(paths)
        or _door_refusal(root, db, door, task)
    )
    return (attempt, None) if refusal is None else (None, refusal)


def restore_allowance(root, tasks, *, ruling, apply=False, clock=time.time_ns):
    """``{"restored": [...], "plan": {task: ...}, "refused": {task: code}}``: each listed task refused
    ``exam_daily_allowance_reached`` after waiting in Carbon's queue, with no exam row, is handed back to the grader
    once (see ``ALLOWANCE_CAUSE``). Dry run unless ``apply``; a second apply changes nothing (``already_restored``).
    """
    out = {
        "schema": SCHEMA,
        "action": "restore-allowance",
        "apply": apply,
        "ruling": ruling,
        "restored": [],
        "plan": {},
        "refused": {},
    }
    if type(ruling) is not str or not _RULING.fullmatch(ruling):
        return {**out, "refused": {"*": "ruling_id_required"}}
    ledger, cap = _ledger(root)
    door = _Door(root)
    for task in tasks:
        with ledger._db() as db:
            attempt, code = _allowance_refusal(root, db, door, task)
            arrival = None if code is not None else _arrival(db, task)
            seq = None if code is not None else _arrival_seq(db, task)
            rearm = (
                code is None
                and db.execute(
                    "SELECT 1 FROM exam_requeues WHERE submission_id=?", (task,)
                ).fetchone()
                is not None
            )
            given_back_rows = 0 if code is not None else len(_rows(db, task))
        if code is None:
            code = _fee_refusal(root, task, apply=apply)
        if code is not None:
            out["refused"][task] = code
            continue
        out["plan"][task] = {
            "marker_before": "GRADED:" + ALLOWANCE_CAUSE,
            "marker_after": f"kept as {task}.attempt-{attempt}.marker.json; none (the grader takes it)",
            "charged": False,
            "original_arrival": _iso(arrival[0]),
            "original_outcome_seq": seq,
            "bypass_attempt": attempt + 1,
            # V2 (a): its earlier bypass was spent on a FAILED_INFRA attempt, re-armed here
            "bypass": "re-armed" if rearm else "new",
            "given_back_rows": given_back_rows,
        }
        if apply:
            _hand_back_once(
                _restore_paths(root, task, attempt),
                task,
                attempt,
                cap,
                log_name=ALLOWANCE_RESTORES,
                kind="restore-allowance",
                cause=ALLOWANCE_CAUSE,
                ruling=ruling,
                clock=clock,
            )
        out["restored"].append(task)
    return out


#: ``rearm`` (owner, 17 Nov, D11: "re-arm again, uncharged, in original order, any task whose earlier re-run also failed
#: on our side, on Validator-2's receipt"): a task whose CURRENT marker is FAILED on Carbon's side and which was already
#: handed back at least once, every earlier attempt Carbon's too. FAILED is not Carbon's by itself: the grader also writes
#: FAILED ``MinerProgramFailure`` for the candidate's own crash, OOM, refused output or scratch cap. Such an attempt
#: counts as Carbon's only when its failure evidence is a wall stop the grader did not count against the candidate
#: (``WORKER_WALL_LIMIT_REACHED`` written FAILED: a contended pass); any other is refused (``candidate_program_failure``).
#: An earlier GRADED attempt counts only for ``restore-platform``'s cause. The dry run shows each accepted task's causes.
#: A task already handed back at least once
#: (a kept ``attempt-N.marker.json``: its earlier re-run happened and failed too), handed back ONCE more by this mode,
#: under a recorded receipt id, with every ``requeue`` door check. Its next grade spends nothing of the miner's round or
#: day and stays on its original arrival epoch (`ExamCap.mark_requeued`, reusing its own row), like every hand-back.
REARMS = "rearms.jsonl"


#: The grader's class name for a failure of the candidate's own program (`research_carrier.MinerProgramFailure`), and
#: the one kind of it written FAILED that is Carbon's: a wall stop the grader did not count (a contended pass).
MINER_PROGRAM_FAILURE = "MinerProgramFailure"
CONTENDED_WALL_STOP = "WORKER_WALL_LIMIT_REACHED"
#: The traceback's last line for it (the exception's qualified class) and the worker code line the grader writes after
#: it (`WorkerCode.DEADLINE`), then the header before the candidate's own output (`AutoGrader._keep`).
MINER_PROGRAM_FAILURE_CLASS = (
    "carbon.development_session.research_carrier." + MINER_PROGRAM_FAILURE
)
DEADLINE_CODE = "reconstruction.worker.deadline.exceeded"
DIAGNOSTIC_HEADER = "private diagnostic (worker output, truncated):"


def _carbons_failure(code, failure_path):
    """Whether a FAILED attempt is Carbon's: any Carbon code, or a MinerProgramFailure whose evidence is a wall stop."""
    if type(code) is not str or not code:
        return False
    if code.split(":", 1)[0] != MINER_PROGRAM_FAILURE:
        return True
    try:
        text = Path(failure_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    # Validator-2 (17 Nov, must-fix): `AutoGrader._keep` writes the traceback, then ONE closed ``code:`` line, then
    # (optionally) a header and up to 16 KiB of the CANDIDATE's own output. Only the grader's part before the first
    # header is read, and it must END exactly with the wall-stop exception line and the deadline code line as `_keep`
    # joins them (the traceback's own newline, then "\n", then "code: ..."): a program that prints those words is never
    # read as Carbon's.
    grader = text.split("\n" + DIAGNOSTIC_HEADER + "\n", 1)[0]
    return ("\n" + grader.rstrip("\n")).endswith(
        "\n"
        + MINER_PROGRAM_FAILURE_CLASS
        + ": "
        + CONTENDED_WALL_STOP
        + "\n\ncode: "
        + DEADLINE_CODE
    )


def _rearm_causes(root, task, attempt):
    """Each attempt's marker code, oldest first (what the receipt covers; shown by the dry run and logged)."""
    return [
        _marker_body(_paths(root, task, n)["kept_marker"])[1] for n in range(1, attempt)
    ] + [_marker_body(_paths(root, task, attempt)["marker"])[1]]


def _rearm_refusal(root, db, door, task, *, auto=False, seen=frozenset()):
    """``(attempt, code, None)`` when ``rearm`` accepts the task, else ``(None, None, refusal)`` (read-only). ``auto``
    (the receiver's automatic retry of a later attempt, `requeue(auto=True)`): the same criteria, not once per task
    (`auto_retry` bounds it per cause)."""
    if type(task) is not str or not _TASK.fullmatch(task):
        return None, None, "not_a_task_id"
    if not auto and _log_lines(root, REARMS, task):
        return None, None, "already_rearmed"
    attempt = _restore_attempt(root, task)
    if attempt is None:
        return None, None, "attempts_unreadable_or_exhausted"
    if attempt == _ATTEMPT:
        # never handed back: the one automatic retry or ``requeue`` is its path, not a second re-arm
        return None, None, "not_rearmed_before"
    paths = _restore_paths(root, task, attempt)
    state, code = _marker_body(paths["marker"])
    if state is None:
        return None, None, "no_marker"
    if state != "FAILED":
        # a delivered grade or a candidate outcome is never re-armed (a contested wall stop is ``reclass``'s)
        return None, None, "marker_" + str(state).lower()
    if not _carbons_failure(code, paths["failure"]):
        return None, None, "candidate_program_failure"
    for earlier in range(1, attempt):
        kept = _paths(root, task, earlier)
        kept_state, kept_code = _marker_body(kept["kept_marker"])
        if kept_state == "GRADED":
            # only the platform gap `restore_platform` hands back (a grade that could not be computed)
            carbons = type(kept_code) is str and PLATFORM_CAUSE in kept_code
        else:
            carbons = kept_state == "FAILED" and _carbons_failure(
                kept_code, kept["kept_failure"]
            )
        if not carbons:
            # an earlier attempt that was the candidate's own outcome: not "failed on our side"
            return None, None, "earlier_attempt_not_carbons"
    refusal = _evaluation_refusal(paths) or _door_refusal(
        root,
        db,
        door,
        task,
        seen=seen,
        rerun=lambda other, asking: _may_rerun(
            root, db, door, other, auto=auto, seen=asking
        ),
    )
    if refusal is not None:
        return None, None, refusal
    return attempt, code if type(code) is str else None, None


def _hand_back_again(cap, task, attempt, paths, line):
    """Hand a later FAILED attempt back to the grader (``rearm`` and the automatic retry of a later attempt): its own
    limit bypass, its failure, evaluation and marker kept as ``attempt-<n>``, then a ``requeues.jsonl`` line.
    """
    cap.mark_requeued(task, attempt=attempt + 1)
    if paths["failure"].exists():
        os.replace(paths["failure"], paths["kept_failure"])
    _keep_evaluation(paths)
    _mark_regenerate(paths, task, attempt)
    # the commit point: with no marker, the grader's next tick takes the task
    os.replace(paths["marker"], paths["kept_marker"])
    with open(
        paths["kept_marker"].parent / "requeues.jsonl", "a", encoding="utf-8"
    ) as log:
        log.write(json.dumps(line, sort_keys=True) + "\n")


def _auto_rearm(root, ledger, cap, door, task, *, apply, clock):
    """The automatic retry of a LATER attempt (switch 5): ``rearm``'s criteria (`_rearm_refusal(auto=True)`), no
    receipt. None when handed back (or, dry, when it would be), else the refusal code.
    """
    with ledger._db() as db:
        attempt, code, refusal = _rearm_refusal(root, db, door, task, auto=True)
    if refusal is not None:
        return refusal
    fee_refusal = _fee_refusal(root, task, apply=apply)
    if fee_refusal is not None:
        return fee_refusal
    if apply:
        paths = _restore_paths(root, task, attempt)
        paths["kept_marker"].parent.mkdir(mode=0o700, exist_ok=True)
        line = {
            "task": task,
            "attempt": attempt + 1,
            "kind": "auto_rearm",
            "cause": code,
            "causes": _rearm_causes(root, task, attempt),
            "evaluation_kept": paths["evaluation"].is_dir(),
            "auto": True,
            "at_ns": int(clock()),
        }
        _hand_back_again(cap, task, attempt, paths, line)
    return None


def rearm(root, tasks, *, ruling, apply=False, clock=time.time_ns):
    """``{"rearmed": [...], "refused": {task: code}}``: each task whose earlier re-run also FAILED on Carbon's side is
    handed back to the grader once more (see ``REARMS``). Dry run unless ``apply``; ``ruling`` is Validator-2's receipt
    id. Run it after the cause is fixed on this door, else the task fails again."""
    out = {
        "schema": SCHEMA,
        "action": "rearm",
        "apply": apply,
        "ruling": ruling,
        "rearmed": [],
        "causes": {},
        "refused": {},
    }
    if type(ruling) is not str or not _RULING.fullmatch(ruling):
        return {**out, "refused": {"*": "ruling_id_required"}}
    ledger, cap = _ledger(root)
    door = _Door(root)
    for task in tasks:
        with ledger._db() as db:
            attempt, code, refusal = _rearm_refusal(root, db, door, task)
        if refusal is not None:
            out["refused"][task] = refusal
            continue
        fee_refusal = _fee_refusal(root, task, apply=apply)
        if fee_refusal is not None:
            out["refused"][task] = fee_refusal
            continue
        causes = _rearm_causes(root, task, attempt)
        if apply:
            paths = _restore_paths(root, task, attempt)
            paths["kept_marker"].parent.mkdir(mode=0o700, exist_ok=True)
            line = {
                "task": task,
                "attempt": attempt + 1,
                "kind": "rearm",
                "cause": code,
                "causes": causes,
                "ruling": ruling,
                "evaluation_kept": paths["evaluation"].is_dir(),
                "at_ns": int(clock()),
            }
            # once per task, fail closed: on record before anything moves (a crash below leaves it ``already_rearmed``)
            with open(
                paths["kept_marker"].parent / REARMS, "a", encoding="utf-8"
            ) as log:
                log.write(json.dumps(line, sort_keys=True) + "\n")
            _hand_back_again(cap, task, attempt, paths, line)
        out["rearmed"].append(task)
        out["causes"][task] = causes
    return out


REGRADES = "regrades.jsonl"
_REGRADE_MARKERS = ("FAILED", "GRADED")


def _regrade_refusal(root, db, door, task, ruling=None):
    """``(attempt, code, twins, None)`` when ``regrade`` accepts the task, else ``(None, None, twins, refusal)``
    (read-only; see the module text). ``twins``: ``[{"task", "marker"}]`` of its same-recipe tasks.

    Once per (task, ruling), as ``rebuild`` (live 116, 23 Nov 2026: smiley's owed rtsk_aec3a4b7 was regraded under one
    ruling and FAILED on Carbon's side again, a second fixed size cap, so the owed grade could never be delivered): a
    task already regraded is regraded again only under a NEW ruling id AND only while its current marker is a FAILED that
    is Carbon's (`_carbons_failure`), never a delivered grade or the candidate's own outcome. Without a ruling (a
    read-only check) an earlier regrade still refuses, as before.
    """
    twins = []
    if type(task) is not str or not _TASK.fullmatch(task):
        return None, None, twins, "not_a_task_id"
    previous = _log_lines(root, REGRADES, task)
    if previous and (
        ruling is None or ruling in {line.get("ruling") for line in previous}
    ):
        return None, None, twins, "already_regraded"
    attempt = _restore_attempt(root, task)
    if attempt is None:
        return None, None, twins, "attempts_unreadable_or_exhausted"
    paths = _restore_paths(root, task, attempt)
    state, code = _marker_body(paths["marker"])
    if state is None:
        return None, None, twins, "no_marker"
    if state not in _REGRADE_MARKERS:
        return None, None, twins, "marker_" + str(state).lower()
    if previous and (state != "FAILED" or not _carbons_failure(code, paths["failure"])):
        # a NEW ruling re-runs only a regrade that failed on Carbon's side
        return None, None, twins, "already_regraded"
    refusal = _evaluation_refusal(paths)
    if refusal is not None:
        return None, None, twins, refusal
    if not _carbon_settled(db, task):
        return None, None, twins, "exam_row_counted_or_reserved"
    arrival = _arrival(db, task)
    if arrival is None:
        return None, None, twins, "not_submitted_at_this_door"
    if door.served is None:
        return None, None, twins, "door_binding_unavailable"
    hotkey, contract = arrival[2], arrival[3]
    if contract != door.served["contract"]:
        return None, None, twins, "contract_not_served"
    store = door.store(hotkey) if type(hotkey) is str else None
    if store is None:
        return None, None, twins, "owner_store_unreadable"
    pack, recipes = store
    if task not in recipes:
        return None, None, twins, "task_row_missing"
    if pack != door.served["pack"]:
        return None, None, twins, "pack_not_served"
    refusal = None
    for other in sorted(recipes):
        if other == task or recipes[other] != recipes[task]:
            continue
        other_state = _marker(_paths(root, other)["marker"])
        twins.append({"task": other, "marker": other_state})
        if refusal is not None:
            continue
        if other_state in _DELIVERED:
            refusal = "same_recipe_already_graded"
        elif not _carbon_settled(db, other):
            refusal = "same_recipe_slot_held"
        elif other_state is None and (
            _log_lines(root, "requeues.jsonl", other)
            or _log_lines(root, REGRADES, other)
        ):
            refusal = "same_recipe_regrade_pending"
    if refusal is not None:
        return None, None, twins, refusal
    return attempt, code if type(code) is str else None, twins, None


def regrade(root, tasks, *, ruling, apply=False, clock=time.time_ns):
    """``{"regraded": [...], "refused": {task: code}, "twins": {task: [...]}}``: each task V2 ruled owed a free re-grade
    is handed back to the grader once more, uncharged, same task id (see the module text). Dry run unless ``apply``.
    """
    out = {
        "schema": SCHEMA,
        "action": "regrade",
        "apply": apply,
        "ruling": ruling,
        "regraded": [],
        "causes": {},
        "refused": {},
        "twins": {},
    }
    if type(ruling) is not str or not _RULING.fullmatch(ruling):
        return {**out, "refused": {"*": "ruling_id_required"}}
    ledger, cap = _ledger(root)
    door = _Door(root)
    for task in tasks:
        with ledger._db() as db:
            attempt, code, twins, refusal = _regrade_refusal(
                root, db, door, task, ruling
            )
        if twins:
            out["twins"][task] = twins
        if refusal is not None:
            out["refused"][task] = refusal
            continue
        fee_refusal = _fee_refusal(root, task, apply=apply)
        if fee_refusal is not None:
            out["refused"][task] = fee_refusal
            continue
        if apply:
            paths = _restore_paths(root, task, attempt)
            paths["kept_marker"].parent.mkdir(mode=0o700, exist_ok=True)
            line = {
                "task": task,
                "attempt": attempt + 1,
                "kind": "regrade",
                "cause": code,
                "ruling": ruling,
                "evaluation_kept": paths["evaluation"].is_dir(),
                "at_ns": int(clock()),
            }
            # once per task, fail closed: on record before anything moves
            with open(
                paths["kept_marker"].parent / REGRADES, "a", encoding="utf-8"
            ) as log:
                log.write(json.dumps(line, sort_keys=True) + "\n")
            _hand_back_again(cap, task, attempt, paths, line)
        out["regraded"].append(task)
        out["causes"][task] = code if type(code) is str else None
    return out


def rebuild(root, tasks, *, ruling, apply=False, clock=time.time_ns):
    """``{"requested": [...], "refused": {task: code}}``: the operator's BUILD re-arm (Lead 17 Nov, on Validator-2's
    receipt) for builds that never reached a grade: a FAILED_INFRA build, or one refused only for the CPU worker wall of
    its build-pipeline inference. The live door applies each request ONCE on its next advance round
    (`LeanRecipeAdapter._apply_rebuild_requests`): the build's next generation (fresh task id, fresh ops; no settled op
    is cleared) at the failed task's original place and epoch, uncharged, even when it was itself the door's requeue.
    The door re-checks the task's state there and logs the outcome in ``requeued/rebuild-applied.jsonl``. Dry run
    unless ``apply``."""
    from .lean_recipe import REBUILD_APPLIED, REBUILD_REQUESTS, STOP_CANCEL_RULING

    out = {
        "schema": SCHEMA,
        "action": "rebuild",
        "apply": apply,
        "ruling": ruling,
        "requested": [],
        "refused": {},
    }
    if type(ruling) is not str or not _RULING.fullmatch(ruling):
        return {**out, "refused": {"*": "ruling_id_required"}}
    ledger, _cap = _ledger(root)
    # A task may be requested again only under a NEW ruling id, and only when every earlier request of it was applied and
    # the door rebuilt nothing (``not_rebuilt``, no new task: e.g. refused cap_spent before owed runs skipped the caps;
    # live 116, 20 Nov 2026: rtsk_68452288 / rtsk_b1d3a797, V2-OWED-CAP). Refused (``already_requested``): a request
    # still pending, the same ruling again, or a task the door already rebuilt (any line with a new task). The door's
    # own refused stop-cancel re-run counts as an applied not_rebuilt line (rtsk_9d6de7ea, V2-OWED-9D6D).
    requests = _log_lines_all(root, REBUILD_REQUESTS)
    applied = _log_lines_all(root, REBUILD_APPLIED)
    rebuilt = {line["task"] for line in applied if line.get("new_task")}
    done = {(line["task"], line.get("ruling")) for line in applied}
    pending = {
        line["task"]
        for line in requests
        if (line["task"], line.get("ruling")) not in done
    }
    same = {(line["task"], line.get("ruling")) for line in requests} | {
        (line["task"], line.get("ruling"))
        for line in applied
        if line.get("ruling") != STOP_CANCEL_RULING
    }
    asked = rebuilt | pending | {task for task, used in same if used == ruling}
    for task in tasks:
        if type(task) is not str or not _TASK.fullmatch(task):
            out["refused"][task] = "not_a_task_id"
            continue
        if task in asked:
            out["refused"][task] = "already_requested"
            continue
        with ledger._db() as db:
            if _arrival(db, task) is None:
                out["refused"][task] = "not_submitted_at_this_door"
                continue
            if any(row[1] in ("COUNTED", "RESERVED") for row in _rows(db, task)):
                out["refused"][task] = "exam_row_counted_or_reserved"
                continue
        if _marker(_paths(root, task)["marker"]) in _DELIVERED:
            out["refused"][task] = "graded"
            continue
        fee_refusal = _fee_refusal(root, task, apply=apply)
        if fee_refusal is not None:
            out["refused"][task] = fee_refusal
            continue
        if apply:
            directory = Path(root) / "auto-grade" / "requeued"
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            with open(directory / REBUILD_REQUESTS, "a", encoding="utf-8") as log:
                log.write(
                    json.dumps(
                        {"task": task, "ruling": ruling, "at_ns": int(clock())},
                        sort_keys=True,
                    )
                    + "\n"
                )
        asked.add(task)
        out["requested"].append(task)
    return out


def _log_lines_all(root, name):
    """Every line of ``requeued/<name>`` with a task id (parsed objects)."""
    log = Path(root) / "auto-grade" / "requeued" / name
    found = []
    try:
        for line in log.read_text().splitlines():
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if type(record) is dict and type(record.get("task")) is str:
                found.append(record)
    except OSError:
        pass
    return found


#: ``return-slot`` (owner D14, 17 Nov, via Validator-2: "approved: return the exam slot for the 18 counted wall-stop tasks
#: and the 4 build failures in V2_RULING.md; their resubmits run uncharged"): the record of each slot returned.
SLOT_RETURNS = "slot-returns.jsonl"


def _log_lines_any(root, name):
    """Every parsed line of ``requeued/<name>`` (any task)."""
    log = Path(root) / "auto-grade" / "requeued" / name
    found = []
    try:
        for line in log.read_text().splitlines():
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if type(record) is dict:
                found.append(record)
    except OSError:
        pass
    return found


def _owed_resubmits(root, db, door, failed_task):
    """The resubmits owed a returned slot for a build that never graded: every LATER task of the same hotkey with the
    SAME recipe in its owner's store (a miner's resubmit, or the door's own next generation of it), oldest first.
    """
    arrival = _arrival(db, failed_task)
    if arrival is None or type(arrival[2]) is not str:
        return []
    store = door.store(arrival[2])
    if store is None or failed_task not in store[1]:
        return []
    recipe = store[1][failed_task]
    later = []
    for other, other_recipe in store[1].items():
        if other == failed_task or other_recipe != recipe:
            continue
        other_arrival = _arrival(db, other)
        if other_arrival is not None and other_arrival[0] > arrival[0]:
            later.append((other_arrival[0], other))
    return [task for _at, task in sorted(later)]


def return_slot(
    root, tasks, *, ruling, apply=False, resubmits_of=False, clock=time.time_ns
):
    """``{"returned": [...], "rows": {task: [[state, status], ...]}, "refused": {task: code}}``: each listed task's ONE
    COUNTED graded row is given back through `ExamCap.return_promised_slot` (RELEASED / ``SLOT_RETURNED``: its grade
    stands, never rescored, no limit counts it), once per task, logged in ``requeued/slot-returns.jsonl`` with the
    receipt id and the row as it was. ``resubmits_of``: the ids are builds that never graded (owner D14's 4 build
    failures); each one's owed resubmits (`_owed_resubmits`: same hotkey, same recipe, arrived later) are taken instead,
    once each one has graded COUNTED (a resubmit not graded yet is listed under ``waiting``; run again after it grades).
    Dry run unless ``apply``: it lists every task's current exam rows."""
    out = {
        "schema": SCHEMA,
        "action": "return-slot",
        "apply": apply,
        "ruling": ruling,
        "returned": [],
        "rows": {},
        "waiting": {},
        "refused": {},
    }
    if type(ruling) is not str or not _RULING.fullmatch(ruling):
        return {**out, "refused": {"*": "ruling_id_required"}}
    ledger, cap = _ledger(root)
    door = _Door(root)
    done = set()
    targets = []
    for task in tasks:
        if type(task) is not str or not _TASK.fullmatch(task):
            out["refused"][task] = "not_a_task_id"
            continue
        if not resubmits_of:
            targets.append((task, None))
            continue
        # D14 owes each failed build ONE uncharged resubmit (Validator-2, 17 Nov): its OLDEST later same-recipe task only,
        # and a failed build whose slot was already returned is never returned again
        if any(
            line.get("resubmit_of") == task
            for line in _log_lines_any(root, SLOT_RETURNS)
        ):
            out["refused"][task] = "already_returned_for_this_build"
            continue
        with ledger._db() as db:
            owed = _owed_resubmits(root, db, door, task)[:1]
        if not owed:
            out["waiting"][task] = []
        for resubmit in owed:
            targets.append((resubmit, task))
    for task, failed in targets:
        with ledger._db() as db:
            rows = [[state, status] for _id, state, status, *_rest in _rows(db, task)]
        out["rows"][task] = rows
        if task in done or _log_lines(root, SLOT_RETURNS, task):
            out["refused"][task] = "already_returned"
            continue
        counted = [row for row in rows if row[0] == "COUNTED"]
        if len(counted) != 1:
            if failed is not None and not rows:
                out["waiting"].setdefault(failed, []).append(task)
                continue
            out["refused"][task] = "no_single_counted_row"
            continue
        if apply:
            prior = cap.return_promised_slot(task)
            directory = Path(root) / "auto-grade" / "requeued"
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            line = {
                "task": task,
                "ruling": ruling,
                "prior_state": prior["prior_state"],
                "prior_status": prior["prior_status"],
                "at_ns": int(clock()),
                **({"resubmit_of": failed} if failed is not None else {}),
            }
            with open(directory / SLOT_RETURNS, "a", encoding="utf-8") as log:
                log.write(json.dumps(line, sort_keys=True) + "\n")
        done.add(task)
        out["returned"].append(task)
    return out


#: G-LEAD-10 row 1 (V2 part (1) (c)): build spots given back by a later Carbon-side ruling, one line per task.
BUILD_SPOT_RETURNS = "build-spot-returns.jsonl"


def return_build_spot(root, tasks, *, ruling, apply=False, clock=time.time_ns):
    """``{"returned": [...], "refused": {task: code}}``: each listed task's recipe-side build spot
    (`ExamCap.file_build_spent`, a build its own program was ruled to have failed) is given back when V2 rules the failure
    Carbon-side after all (`ExamCap.return_build_spot`): the row stays as history, no limit counts it again, once per
    task, logged in ``requeued/build-spot-returns.jsonl`` with the ruling id. No rebuild here (that is ``rebuild``'s,
    under its own ruling). Dry run unless ``apply``."""
    out = {
        "schema": SCHEMA,
        "action": "return-build-spot",
        "apply": apply,
        "ruling": ruling,
        "returned": [],
        "refused": {},
    }
    if type(ruling) is not str or not _RULING.fullmatch(ruling):
        return {**out, "refused": {"*": "ruling_id_required"}}
    _ledger_unused, cap = _ledger(root)
    for task in tasks:
        if type(task) is not str or not _TASK.fullmatch(task):
            out["refused"][task] = "not_a_task_id"
            continue
        spent = cap.build_spent(task)
        if spent is None:
            out["refused"][task] = "no_build_spot"
            continue
        if spent["returned"]:
            out["refused"][task] = "already_returned"
            continue
        if apply:
            from .exam_cap import ExamCapRefused

            try:
                prior = cap.return_build_spot(task)
            except ExamCapRefused as refused:
                out["refused"][task] = refused.code
                continue
            directory = Path(root) / "auto-grade" / "requeued"
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            with open(directory / BUILD_SPOT_RETURNS, "a", encoding="utf-8") as log:
                log.write(
                    json.dumps(
                        {
                            "task": task,
                            "ruling": ruling,
                            "code": prior["code"],
                            "epoch": prior["epoch"],
                            "at_ns": int(clock()),
                        },
                        sort_keys=True,
                    )
                    + "\n"
                )
        out["returned"].append(task)
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    listing = sub.add_parser("list")
    listing.add_argument("--root", type=Path, required=True)
    listing.add_argument("--split", default=DEFAULT_SPLIT)
    listing.add_argument(
        "--out", type=Path, help="write every accepted id, one per line"
    )
    one = sub.add_parser("requeue")
    one.add_argument("--root", type=Path, required=True)
    one.add_argument("--ids", type=Path, required=True)
    one.add_argument("--apply", action="store_true")
    two = sub.add_parser("release")
    two.add_argument("--root", type=Path, required=True)
    two.add_argument("--id", required=True)
    two.add_argument("--apply", action="store_true")
    three = sub.add_parser("return-slots")
    three.add_argument("--root", type=Path, required=True)
    three.add_argument("--ids", type=Path, required=True, help="the A2 stuck task ids")
    three.add_argument(
        "--from",
        dest="window_start",
        required=True,
        help="the note's post time, UTC ISO",
    )
    three.add_argument(
        "--to",
        dest="window_end",
        required=True,
        help="this door's A1 LIVE + checked time, UTC ISO",
    )
    three.add_argument("--apply", action="store_true")
    four = sub.add_parser("keep-evaluation")
    four.add_argument("--root", type=Path, required=True)
    four.add_argument("--ids", type=Path, required=True, help="the re-queued task ids")
    four.add_argument("--apply", action="store_true")
    five = sub.add_parser("reclass")
    five.add_argument("--root", type=Path, required=True)
    five.add_argument("--id", required=True)
    five.add_argument(
        "--ruling", required=True, help="the Validator ruling id (a closed id)"
    )
    five.add_argument("--apply", action="store_true")
    six = sub.add_parser("restore-platform")
    six.add_argument("--root", type=Path, required=True)
    six.add_argument(
        "--ids",
        type=Path,
        help="the task ids; omitted: a dry run over every FAILED marker",
    )
    six.add_argument(
        "--ruling", required=True, help="the receipt / ruling id (a closed id)"
    )
    six.add_argument("--apply", action="store_true")
    seven = sub.add_parser("rearm")
    seven.add_argument("--root", type=Path, required=True)
    seven.add_argument("--ids", type=Path, required=True, help="the task ids")
    seven.add_argument(
        "--ruling", required=True, help="Validator-2's receipt id (a closed id)"
    )
    seven.add_argument("--apply", action="store_true")
    regrade_parser = sub.add_parser("regrade")
    regrade_parser.add_argument("--root", type=Path, required=True)
    regrade_parser.add_argument("--ids", type=Path, required=True, help="the task ids")
    regrade_parser.add_argument(
        "--ruling", required=True, help="Validator-2's ruling id (a closed id)"
    )
    regrade_parser.add_argument("--apply", action="store_true")
    eight = sub.add_parser("restore-allowance")
    eight.add_argument("--root", type=Path, required=True)
    eight.add_argument("--ids", type=Path, required=True, help="the task ids")
    eight.add_argument(
        "--ruling", required=True, help="Validator-2's ruling id (a closed id)"
    )
    eight.add_argument("--apply", action="store_true")
    rebuild_parser = sub.add_parser("rebuild")
    rebuild_parser.add_argument("--root", type=Path, required=True)
    rebuild_parser.add_argument(
        "--ids", type=Path, required=True, help="the build task ids"
    )
    rebuild_parser.add_argument(
        "--ruling", required=True, help="Validator-2's receipt id (a closed id)"
    )
    rebuild_parser.add_argument("--apply", action="store_true")
    nine = sub.add_parser("return-slot")
    nine.add_argument("--root", type=Path, required=True)
    nine.add_argument("--ids", type=Path, required=True, help="the task ids")
    nine.add_argument(
        "--ruling", required=True, help="Validator-2's receipt id (a closed id)"
    )
    nine.add_argument(
        "--resubmits-of",
        action="store_true",
        help="the ids are builds that never graded: return their owed resubmits' slots",
    )
    nine.add_argument("--apply", action="store_true")
    spot_parser = sub.add_parser("return-build-spot")
    spot_parser.add_argument("--root", type=Path, required=True)
    spot_parser.add_argument("--ids", type=Path, required=True, help="the task ids")
    spot_parser.add_argument(
        "--ruling", required=True, help="Validator-2's receipt id (a closed id)"
    )
    spot_parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    if args.cmd == "list":
        out = scan(args.root, split=args.split)
        if args.out is not None:
            args.out.write_text(
                "".join(
                    task + "\n"
                    for task in (
                        *out["eligible"]["before_split"],
                        *out["eligible"]["since_split"],
                        *out["archive_for_resubmit"],
                    )
                )
            )
    elif args.cmd == "requeue":
        tasks = [
            line.strip() for line in args.ids.read_text().splitlines() if line.strip()
        ]
        out = requeue(args.root, tasks, apply=args.apply)
    elif args.cmd == "keep-evaluation":
        tasks = [
            line.strip() for line in args.ids.read_text().splitlines() if line.strip()
        ]
        out = keep_evaluation(args.root, tasks, apply=args.apply)
    elif args.cmd == "return-slots":
        tasks = [
            line.strip() for line in args.ids.read_text().splitlines() if line.strip()
        ]
        out = return_slots(
            args.root,
            tasks,
            window_start=args.window_start,
            window_end=args.window_end,
            apply=args.apply,
        )
    elif args.cmd == "restore-platform":
        if args.ids is None:
            if args.apply:
                parser.error("restore-platform --apply needs --ids")
            markers = args.root / "auto-grade" / "markers"
            tasks = sorted(
                path.stem
                for path in markers.glob("rtsk_*.json")
                if _TASK.fullmatch(path.stem)
                and (
                    _marker(path) == "FAILED"
                    or (
                        _marker_body(path)[0] == "GRADED"
                        and PLATFORM_CAUSE in str(_marker_body(path)[1])
                    )
                )
            )
        else:
            tasks = [
                line.strip()
                for line in args.ids.read_text().splitlines()
                if line.strip()
            ]
        out = restore_platform(args.root, tasks, ruling=args.ruling, apply=args.apply)
    elif args.cmd == "restore-allowance":
        tasks = [
            line.strip() for line in args.ids.read_text().splitlines() if line.strip()
        ]
        out = restore_allowance(args.root, tasks, ruling=args.ruling, apply=args.apply)
    elif args.cmd == "rearm":
        tasks = [
            line.strip() for line in args.ids.read_text().splitlines() if line.strip()
        ]
        out = rearm(args.root, tasks, ruling=args.ruling, apply=args.apply)
    elif args.cmd == "regrade":
        tasks = [
            line.strip() for line in args.ids.read_text().splitlines() if line.strip()
        ]
        out = regrade(args.root, tasks, ruling=args.ruling, apply=args.apply)
    elif args.cmd == "return-slot":
        tasks = [
            line.strip() for line in args.ids.read_text().splitlines() if line.strip()
        ]
        out = return_slot(
            args.root,
            tasks,
            ruling=args.ruling,
            apply=args.apply,
            resubmits_of=args.resubmits_of,
        )
    elif args.cmd == "return-build-spot":
        tasks = [
            line.strip() for line in args.ids.read_text().splitlines() if line.strip()
        ]
        out = return_build_spot(args.root, tasks, ruling=args.ruling, apply=args.apply)
    elif args.cmd == "rebuild":
        tasks = [
            line.strip() for line in args.ids.read_text().splitlines() if line.strip()
        ]
        out = rebuild(args.root, tasks, ruling=args.ruling, apply=args.apply)
    elif args.cmd == "reclass":
        out = reclass(args.root, args.id, ruling=args.ruling, apply=args.apply)
    else:
        out = release(args.root, args.id, apply=args.apply)
    print(json.dumps(out, sort_keys=True))
    return 3 if args.cmd in ("release", "reclass") and out.get("refused") else 0


if __name__ == "__main__":
    sys.exit(main())
