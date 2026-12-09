"""Versioned public workspace tasks behind B-07's existing twelve operations.

The legacy provider does not execute the new task kind. This explicit D4
composition opts in; all files/scripts remain miner-owned and non-authoritative.

A request's values are the requester's to get right, and refusing them is
never an infrastructure failure (LP-PROD-D). `check_workspace_request` is the
one rule: the request path reads it before dispatch, so a bad value starts no
task and charges no trial slot, and the executor reads it again before acting,
so a request that reaches it anyway completes as REQUEST_REFUSED with the same
code, field and fix.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import math
import os
import re
import sqlite3
import sys
import threading
import time
from pathlib import Path

from carbon.authoring.model import EvidenceRole
from carbon.reconstruction.capability_registry import BATTERY_CHALLENGE
from carbon.reconstruction.worker.model import WorkerCode, WorkerFailure
from carbon.research import (
    CancellationDisposition,
    DevelopmentWorkspaceTaskSpecV1,
    DevelopmentWorkspaceTaskSpecV2,
    DirectCancelTaskRequestV3,
    DirectCancelTaskResultV3,
    DirectGetTaskRequestV3,
    DirectGetTaskResultV3,
    DirectPracticeTaskSpecV1,
    DirectStartTaskRequestV3,
    DirectStartTaskResultV3,
    DirectTaskBindingsV3,
    DirectTaskReceiptV3,
    DirectTaskStateV3,
    DirectTaskViewV3,
    PracticeTaskSpec,
    ResearchTaskKind,
    ResearchTaskState,
    StartResearchTaskRequest,
    canonical_bytes,
    load_canonical,
)
from carbon.research.durable import DurableResearchTaskProvider
from carbon.research.errors import ResearchServiceErrorCode
from carbon.research.lifecycle import ResearchTaskProviderError
from carbon.research.model import InfrastructureFailureClass
from carbon.research.records import (
    AuthorizedResearchOutcome,
    EvidenceContext,
    EvidenceQualityMetadata,
    PrivateIdentityRef,
    ResearchCensoringStatus,
    ResearchEvidenceClass,
    ResearchRetentionScope,
    RetentionReuseBinding,
)

from . import infra_diagnosis as infra_diagnosis_module
from .construction_recipe import ConstructionRecipe
from .profile import canonical, digest
from .research_carrier import (
    ACTIVE_TASK,
    MinerProgramFailure,
    record_output_tamper,
    request_cancel,
    run_script,
)
from .research_workspace import (
    ResearchWorkspace,
    WorkspaceConflict,
    request_capability,
)

#: The record kept for a refused graph build's closed detail code (owner G-LEAD-78): the code, bound to its task and receipt.
GRAPH_REFUSAL_SCHEMA = "carbon.direct-graph-refusal.v1"


def closed_refusal_detail(code):
    """``code`` when it is a registered candidate refusal of the closed build table (`build_refusal_v2`), else None: a worker's
    own text, an unregistered code or one of Carbon's gaps is never kept and never shown.
    """
    from . import build_refusal_v2

    return (
        code
        if type(code) is str
        and build_refusal_v2.CODES.get(code) == build_refusal_v2.REFUSED
        else None
    )


class PublicDevelopmentResearchTasks(DurableResearchTaskProvider):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        try:
            # A worker reconciled while no supervisor held this store (the
            # launchpad's cleanup) settled the ledger; end its task now.
            self.settle_reconciled_tasks()
        except BaseException:
            self.close()
            raise

    def _resolve_start(self, request):
        if (
            type(request.task_spec) is DirectPracticeTaskSpecV1
            and getattr(self._executor.executor.practice, "construction_mode", None)
            != "direct"
        ):
            raise ResearchTaskProviderError(
                ResearchServiceErrorCode.REQUEST_TYPE_INVALID
            )
        return super()._resolve_start(request)

    @staticmethod
    def _spec_parts(request):
        if type(request.task_spec) is DevelopmentWorkspaceTaskSpecV1:
            return ResearchTaskKind.DEVELOPMENT_WORKSPACE_V1, (), (), ()
        if type(request.task_spec) is DevelopmentWorkspaceTaskSpecV2:
            return ResearchTaskKind.DEVELOPMENT_WORKSPACE_V2, (), (), ()
        if type(request.task_spec) is DirectPracticeTaskSpecV1:
            recipe = request.task_spec.recipe
            challenge = recipe["challenge"]
            if (
                challenge["id"] != request.challenge_key.challenge_id
                or challenge["version"] != request.challenge_key.version
            ):
                raise ValueError("direct recipe Challenge differs from task")
            return ResearchTaskKind.DIRECT_PRACTICE, (), (), ()
        return DurableResearchTaskProvider._spec_parts(request)

    def cancel_research_task(self, request):
        result = super().cancel_research_task(request)
        if result.task.state is ResearchTaskState.CANCEL_REQUESTED:
            self._executor.executor.cancel(request.task_id.value)
        return result

    def reconcile_task(self, task_id):
        """Reconcile an orphaned task's worker and end the task in one call.

        The ledger settles through ``reconcile_worker`` (observed cleanup, full
        reservation kept); the task then leaves RUNNING for its terminal state
        rather than staying RUNNING over a settled operation.
        """
        from .research_carrier import reconcile_worker

        executor = self._executor.executor
        result = reconcile_worker(
            executor.ledger, owner=executor.owner, identity=task_id.value
        )
        self.settle_reconciled_tasks(only=task_id)
        return result

    def settle_reconciled_tasks(self, *, only=None):
        """End tasks whose worker operation was already reconciled.

        Only a ledger FAILED_INFRA settles a task here: RESERVED still needs
        reconciliation, and an absent operation is not evidence of anything.
        A requested cancellation ends CANCELLED, as the lifecycle ends it.
        Called on load, where the supervisor lock excludes any live execution,
        and after ``reconcile_task``, whose numerical lease excluded it.
        """
        executor = self._executor.executor
        settled = []
        with self._lock:
            for task in self._tasks.values():
                if only is not None and task.task_id != only:
                    continue
                if task.state not in {
                    ResearchTaskState.RUNNING,
                    ResearchTaskState.CANCEL_REQUESTED,
                }:
                    continue
                state = executor.ledger.operation_state(
                    task.task_id.value, owner=executor.owner
                )
                if state != "FAILED_INFRA":
                    continue
                completed_at = self._now(task.updated_at_micros)
                if task.state is ResearchTaskState.CANCEL_REQUESTED:
                    receipt = self._receipt(
                        task, ResearchTaskState.CANCELLED, completed_at
                    )
                    self._transition(task, ResearchTaskState.CANCELLED, receipt=receipt)
                else:
                    receipt = self._receipt(
                        task,
                        ResearchTaskState.FAILED_INFRA,
                        completed_at,
                        failure_class=InfrastructureFailureClass.WORKER_LOST,
                    )
                    self._transition(
                        task, ResearchTaskState.FAILED_INFRA, receipt=receipt
                    )
                settled.append(task.task_id)
        return tuple(settled)

    def request_for_execution(self, task_id):
        """Trusted executor lookup, never a public operation."""
        with self._lock:
            if self._tasks[task_id].state not in {
                ResearchTaskState.RUNNING,
                ResearchTaskState.CANCEL_REQUESTED,
            }:
                raise ValueError("task is not running")
            return load_canonical(self._requests[task_id], StartResearchTaskRequest)


def _campaign_limit_code(exc):
    """`time_limit_reached` or `miner_ceiling_reached` when `exc` is the
    campaign's own limit refusing work (its elapsed time, or a cap it froze),
    else None. Carbon's own service capacity is not the campaign's limit."""
    from .research_control import CampaignDeadlineReached
    from .research_ledger import ELAPSED_DIMENSION, MINER_CEILING_REACHED, LedgerRefusal

    if type(exc) is CampaignDeadlineReached:
        return "time_limit_reached"
    if type(exc) is not LedgerRefusal or exc.code != MINER_CEILING_REACHED:
        return None
    return (
        "time_limit_reached"
        if exc.dimension == ELAPSED_DIMENSION
        else "miner_ceiling_reached"
    )


#: An image id in a provider binding row: the only values a declared door migration may move (with the graph GPU lane).
_IMAGE_ID = re.compile(r"sha256:[0-9a-f]{64}")


def _same_principal(old, new):
    """Whether two provider binding rows differ ONLY in what a declared door migration moves: worker image ids and the
    graph GPU lane (its ``GRAPH_GPU_LANE`` tail, added or changed). Everything else must be equal: requester, owner,
    the row's form and markers (``PER_RECIPE_LIBRARY_IMAGE``, ``CONSTRUCTION_PARENT`` and its runtimes), a fixed
    image's bundle reference, and the evaluation pack."""
    import json as _json

    try:
        a, b = _json.loads(old), _json.loads(new)
    except (TypeError, ValueError):
        return False
    if type(a) is not list or type(b) is not list or len(a) < 2 or len(b) < 2:
        return False

    def shape(items):
        if "GRAPH_GPU_LANE" in items:
            at = items.index("GRAPH_GPU_LANE")
            if len(items) != at + 3:
                return None
            items = items[:at]
        pack = [
            items[i + 1]
            for i, item in enumerate(items[:-1])
            if item == "EVALUATION_PACK"
        ]
        masked = [
            "<image>" if type(item) is str and _IMAGE_ID.fullmatch(item) else item
            for item in items
        ]
        return masked, pack

    left, right = shape(a), shape(b)
    return (
        left is not None
        and right is not None
        and a[:2] == b[:2]
        # a FIXED-image row's own bundle image (position 2) is no door key: only its parent and inference ids move
        and (a[2] == "PER_RECIPE_LIBRARY_IMAGE" or a[2] == b[2])
        and left[1] == right[1]
        and left[0] == right[0]
    )


def _failure_is_carbons(exc, child_states) -> bool:
    """The typed Carbon-side failures that used to end UNRESOLVED (live 116, 18 Nov 2026, V2: all ours): the ledger's
    "one numerical worker" refusal (a stale RESERVED op of this owner, never the candidate's), and the worker's own
    export stream timing out after every child SUCCEEDED (Carbon copying a finished child's output); and a refused exam
    registry row (`exam_build.ExamBuildRefused`: Carbon's own registration fault, met on the host). Anything else keeps
    its class: a SUCCEEDED child whose evidence fails verification stays UNRESOLVED (never a free re-run).
    """
    from carbon.challenge_registry.exam_build import ExamBuildRefused

    from .research_carrier import ONE_NUMERICAL_WORKER

    if type(exc) is ValueError and str(exc) == ONE_NUMERICAL_WORKER:
        return True
    if isinstance(exc, ExamBuildRefused):
        return True
    return (
        isinstance(exc, WorkerFailure)
        and exc.code is WorkerCode.RUNTIME
        and getattr(exc, "private_diagnostic", b"") == b"stream command timed out"
        and bool(child_states)
        and all(state == "SUCCEEDED" for state in child_states)
    )


def _log_build(event, task_id, **fields):
    """One journal line about a build across a door restart (the unit's journal, operator-only): its task id and closed
    codes only. Never raises: a build never fails on its line."""
    try:
        from carbon.battery.intake import log

        log(event, task=getattr(task_id, "value", task_id), **fields)
    except Exception:  # noqa: BLE001, S110 - a line never fails a build
        pass


#: A provider lock hold at least this long is journalled (`_HeldLock`): seconds, operator diagnostics only.
HOLD_LOG_SECONDS = 1.0


def _holding_site(frame):
    """The name of the function that took the lock, past any ``contextlib`` / `step_timing.held` frames."""
    while frame is not None and frame.f_code.co_filename.endswith(
        ("contextlib.py", "step_timing.py")
    ):
        frame = frame.f_back
    return "?" if frame is None else frame.f_code.co_name


class _HeldLock:
    """The provider's reentrant lock, unchanged in behaviour, that journals an OUTERMOST hold of
    `HOLD_LOG_SECONDS` or longer as ``provider_lock_held`` with the holding function's name and the milliseconds
    (no task id, owner or value): every submit's start waits on this lock, so a long hold elsewhere (a result read, a
    run's start, a withdrawal) is the wait a ``st_lock_wait`` in a ``submit_timing`` line names (live 116 21 Nov 2026).
    """

    def __init__(self):
        self._inner = threading.RLock()
        self._local = threading.local()

    def acquire(self, *args, **kwargs):
        return self._inner.acquire(*args, **kwargs)

    def release(self):
        self._inner.release()

    def __enter__(self):
        self._inner.acquire()
        depth = getattr(self._local, "depth", 0)
        if depth == 0:
            self._local.began = time.monotonic()
            self._local.site = _holding_site(sys._getframe(1))
        self._local.depth = depth + 1
        return self

    def __exit__(self, *exc):
        depth = self._local.depth - 1
        self._local.depth = depth
        held = time.monotonic() - self._local.began if depth == 0 else 0.0
        site = self._local.site if depth == 0 else None
        self._inner.release()
        if depth == 0 and held >= HOLD_LOG_SECONDS:
            try:
                from carbon.battery.intake import log

                log("provider_lock_held", site=site, held_ms=round(held * 1000))
            # a diagnostic line never changes a hold
            except Exception:  # noqa: BLE001, S110
                pass
        return False


def _log_unresolved(exc, child_states):
    """One journal line per task ended UNRESOLVED: the exception type and the child states (no message text)."""
    try:
        from carbon.battery.intake import log

        log(
            "direct_task_unresolved",
            type=type(exc).__name__,
            children=list(child_states),
        )
    except Exception:  # noqa: BLE001 - a diagnostic line never changes the outcome
        return


def _gpu_build_failure_is_carbons(exc) -> bool:
    """Whether a failed GPU-lane graph build is Carbon's (FAILED_INFRA, never charged) rather than the candidate's.

    With no per-task GPU repeat check (OWNER, 17 Nov 2026: one GPU build per task) nothing rebuilds a GPU failure on the
    CPU, so a failure the GPU may have caused is Carbon's. Only the outcomes that do not depend on the device stay the
    candidate's: a refused build (`CandidateBuildRefused`: the graph's own validation) and the carrier's OBSERVED
    candidate wall or memory stop (`MinerProgramFailure` with that observation; the remote lane's own wall rules decide
    whether a wall stop counts). Campaign limits, cancellation and graph decisions are decided before this is asked.

    Owner GPU-FAILURE-EVIDENCE-RERUN (30 Nov 2026, replacing the 17 Nov rule for these cases only): any other program
    failure, and a device out-of-memory on a GPU another build shared, took ONE evidence re-run on a healthy box
    (`DirectDevelopmentTasksV3._gpu_evidence_rerun`); when that repeated the same failure (``gpu_failure_repeated``)
    it is the candidate's (REFUSED, fee kept, no credit), otherwise Carbon's as before. A device out-of-memory on an
    unshared GPU is the candidate's memory limit at once.
    """
    from .bundle_construction_worker import CandidateBuildRefused
    from .research_carrier import (
        CANDIDATE_MEMORY_LIMIT,
        CANDIDATE_WALL_LIMIT,
        MinerProgramFailure,
    )

    if isinstance(exc, CandidateBuildRefused):
        return False
    if isinstance(exc, MinerProgramFailure):
        if getattr(exc, "gpu_failure_repeated", False) is True:
            return False
        result = getattr(exc, "result", {})
        if _shared_device_memory(result):
            return True
        return result.get("observation") not in (
            CANDIDATE_WALL_LIMIT,
            CANDIDATE_MEMORY_LIMIT,
        )
    return True


def _shared_device_memory(result) -> bool:
    """Whether a typed failure is a device out-of-memory on a GPU another build shared (`research_carrier`)."""
    limit = result.get("limit") if type(result) is dict else None
    return (
        type(limit) is dict
        and limit.get("kind") == "device_memory"
        and limit.get("shared") is not False
    )


def _evidence_rerun_due(exc) -> bool:
    """Whether a GPU build's typed failure takes the ONE evidence re-run: every program failure but the wall and the
    memory limit, and a device out-of-memory on a shared GPU (owner GPU-FAILURE-EVIDENCE-RERUN).
    """
    from .research_carrier import MinerProgramFailure

    return (
        isinstance(exc, MinerProgramFailure)
        and not exc.replayed
        and _gpu_build_failure_is_carbons(exc)
    )


def _failure_signature(exc):
    """What 'the same failure' means for the evidence re-run: the typed failure's closed code, its closed observation
    and the kind of limit it reached (never any text of the candidate's)."""
    result = getattr(exc, "result", {})
    limit = result.get("limit") if type(result) is dict else None
    return (
        result.get("failure_code"),
        result.get("observation"),
        limit.get("kind") if type(limit) is dict else None,
    )


class DirectDevelopmentTasksV3:
    """Durable public-development direct tasks beside the historical v2 store.

    This provider owns task state and both C-03 child operations. Its public
    binding is Challenge material, while image and effective controls remain
    private execution evidence. There is deliberately no injected runner or
    generic completion callback in this normal task path.
    """

    _LIMITATIONS = (
        "PUBLIC_SYNTHETIC_DEVELOPMENT_ONLY",
        "NOT_OFFICIAL_EVIDENCE",
        "NOT_SCIENTIFICALLY_QUALIFIED",
    )
    _EXPORT_OP = re.compile(
        rb"(?m)^carbon\.level4\.graph\.GraphRefused: "
        rb"aten_op_(?:not_lowered|not_allowlisted) at "
        rb"(aten\.[A-Za-z_][A-Za-z_0-9]{0,63}\."
        rb"[A-Za-z_][A-Za-z_0-9]{0,63})\r?$"
    )
    _SCATTER_INDEX_OP = re.compile(
        rb"(?m)^carbon\.level4\.graph\.GraphRefused: "
        rb"aten_scatter_index_not_static at (aten\.scatter_add\.default)\r?$"
    )

    def __init__(
        self,
        *,
        root: Path,
        requester: str,
        ledger,
        owner: str,
        discovery,
        image=None,
        inference_image,
        image_resolver=None,
        construction_parent=None,
        construction_parents=None,
        evaluation_pack_digest=None,
        graph_gpu_image=None,
        graph_gpu_ops=None,
        binding_migrated=False,
        migrated_image_bindings=frozenset(),
        migrated_graph_gpu_images=None,
        migrated_bundle_images=None,
    ) -> None:
        from .gpu_practice import DirectParents, gpu_image_backend

        # Two CPU construction parents (OWNER-BACKBONE-CATALOG-01): each bundle
        # task builds on its pinned runtime's parent, never a miner's choice.
        if construction_parents is not None and (
            type(construction_parents) is not DirectParents
            or not construction_parents.runtimes()
            or construction_parent is not None
            or image is not None
            or image_resolver is None
        ):
            raise ValueError("per-runtime parents need the per-recipe resolver")
        # The graph route's own GPU lane (OWNER-GPU-REBUILD-RENTED-4090-01): a JAX GPU worker plus the record of ops
        # the hardware class repeats bit for bit; both or neither.
        if (graph_gpu_image is None) != (graph_gpu_ops is None) or (
            graph_gpu_image is not None
            and (
                gpu_image_backend(graph_gpu_image) != "jax"
                or type(graph_gpu_ops) is not frozenset
                or not graph_gpu_ops
                or any(type(op) is not str for op in graph_gpu_ops)
            )
        ):
            raise ValueError(
                "graph GPU lane needs a JAX GPU worker and a GPU ops record"
            )
        if (
            not isinstance(root, Path)
            or not root.is_absolute()
            or root.is_symlink()
            or type(requester) is not str
            or not requester
            or type(owner) is not str
            or not owner
            or evaluation_pack_digest
            != getattr(discovery, "evaluation_pack_digest", None)
            or (
                evaluation_pack_digest is not None
                and (
                    type(evaluation_pack_digest) is not str
                    or re.fullmatch(r"sha256:[0-9a-f]{64}", evaluation_pack_digest)
                    is None
                )
            )
        ):
            raise ValueError("private direct task root and requester required")
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        root.chmod(0o700)
        self._path = root / "direct-tasks.sqlite3"
        if self._path.is_symlink():
            raise ValueError("symlink direct task store rejected")
        import fcntl

        self._lease = (root / "direct-supervisor.lock").open("a+b")
        try:
            fcntl.flock(self._lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self._lease.close()
            raise ValueError("direct research supervisor already active") from None
        self._lock = _HeldLock()
        self.ledger, self.owner = ledger, owner
        #: Graph task image bindings of the EARLIER doors of this state's declared migration chain
        #: (`state_binding.migrated_graph_image_bindings`): a task admitted under one of them takes the current images.
        self.migrated_image_bindings = frozenset(migrated_image_bindings)
        #: The earlier doors' graph GPU worker image ids per graph binding, and their images per bundle construction
        #: parent id (`state_binding.migrated_graph_gpu_images`, `state_binding.migrated_bundle_images`): read only by
        #: the grade of a task BUILT under an earlier door (`lean_recipe_retention`), never by a build or admission.
        self.migrated_graph_gpu_images = dict(migrated_graph_gpu_images or {})
        self.migrated_bundle_images = dict(migrated_bundle_images or {})
        self.discovery = discovery
        self.evaluation_pack_digest = evaluation_pack_digest
        self.image, self.inference_image = image, inference_image
        self.graph_gpu_image, self.graph_gpu_ops = graph_gpu_image, graph_gpu_ops
        self.image_resolver = image_resolver
        self.construction_parents = construction_parents
        self.construction_parent = (
            None
            if construction_parents is not None
            else (
                construction_parent
                if construction_parent is not None
                else image.parent if image is not None else inference_image
            )
        )
        self._requests: dict[str, DirectStartTaskRequestV3] = {}
        self._views: dict[str, DirectTaskViewV3] = {}
        self._task_image_bindings: dict[str, str] = {}
        self._task_overlays: dict[str, object] = {}
        self._measured_tasks: set[str] = set()
        #: HOST-PRIVATE build seeds of validator-derived tasks (the crown's averaging rebuilds,
        #: `crown_average`). Written only by `set_rebuild_seed` on the validator side; no request, schema, status or
        #: receipt field carries a seed, and a task without an entry builds at the official seed 0.
        self._task_seeds: dict[str, int] = {}
        #: Validator-set (never request-reachable): derived ORIGIN REBIND tasks (`set_origin_rebind`), which may carry
        #: their king's retained graph source (``graph_source``). In memory only: a rebind task is cancelled at once.
        self._origin_rebinds: set[str] = set()
        self._idempotency: dict[str, str] = {}
        self._cancellations: dict[str, str | None] = {}
        try:
            self._check_image_identity()
            with self._db() as db:
                db.executescript("""
                    CREATE TABLE IF NOT EXISTS direct_binding (
                        id INTEGER PRIMARY KEY CHECK(id=1), identity TEXT NOT NULL,
                        entropy BLOB NOT NULL);
                    CREATE TABLE IF NOT EXISTS direct_tasks (
                        id TEXT PRIMARY KEY, request BLOB NOT NULL,
                        view BLOB NOT NULL, cancellation TEXT);
                    CREATE TABLE IF NOT EXISTS direct_evidence (
                        id TEXT PRIMARY KEY REFERENCES direct_tasks(id),
                        body BLOB NOT NULL);
                    CREATE TABLE IF NOT EXISTS direct_infra_diagnosis (
                        id TEXT PRIMARY KEY REFERENCES direct_tasks(id),
                        body BLOB NOT NULL);
                    CREATE TABLE IF NOT EXISTS direct_task_images (
                        id TEXT PRIMARY KEY REFERENCES direct_tasks(id),
                        identity TEXT NOT NULL);
                    CREATE TABLE IF NOT EXISTS direct_task_sources (
                        id TEXT PRIMARY KEY REFERENCES direct_tasks(id),
                        body BLOB NOT NULL, digest TEXT NOT NULL);
                    CREATE TABLE IF NOT EXISTS direct_task_measurements (
                        id TEXT PRIMARY KEY REFERENCES direct_tasks(id),
                        profile TEXT NOT NULL);
                    CREATE TABLE IF NOT EXISTS direct_task_seeds (
                        id TEXT PRIMARY KEY REFERENCES direct_tasks(id),
                        seed INTEGER NOT NULL);
                """)
                binding = (
                    json.dumps(
                        [
                            requester,
                            owner,
                            "PER_RECIPE_LIBRARY_IMAGE",
                            inference_image.image_id,
                            *(
                                (
                                    [self.construction_parent.image_id]
                                    if self.construction_parent != inference_image
                                    else []
                                )
                                if construction_parents is None
                                else [
                                    item
                                    for runtime in construction_parents.runtimes()
                                    for item in (
                                        "CONSTRUCTION_PARENT",
                                        runtime,
                                        construction_parents.for_runtime(
                                            runtime
                                        ).image_id,
                                    )
                                ]
                            ),
                            *(
                                ["EVALUATION_PACK", evaluation_pack_digest]
                                if evaluation_pack_digest is not None
                                else []
                            ),
                            *self._graph_gpu_binding(),
                        ],
                        separators=(",", ":"),
                    )
                    if image_resolver is not None
                    else json.dumps(
                        [
                            requester,
                            owner,
                            image.image_id,
                            image.parent.image_id,
                            inference_image.image_id,
                            image.bundle_ref,
                            *(
                                ["EVALUATION_PACK", evaluation_pack_digest]
                                if evaluation_pack_digest is not None
                                else []
                            ),
                            *self._graph_gpu_binding(),
                        ],
                        sort_keys=True,
                        separators=(",", ":"),
                    )
                )
                row = db.execute(
                    "SELECT identity,entropy FROM direct_binding WHERE id=1"
                ).fetchone()
                if row is None:
                    row = (binding, os.urandom(32))
                    db.execute("INSERT INTO direct_binding VALUES(1,?,?)", row)
                if row[0] != binding:
                    if not (
                        binding_migrated is True and _same_principal(row[0], binding)
                    ):
                        raise ValueError("direct requester or image binding changed")
                    # The door's DECLARED migration (`state_binding`, M1) moved its worker images / graph GPU lane:
                    # this owner's provider re-freezes to the door's current ones. The requester, owner and pack
                    # never move; the old row is kept (write-once history) and the entropy stays.
                    db.execute(
                        "CREATE TABLE IF NOT EXISTS direct_binding_history("
                        "seq INTEGER PRIMARY KEY, identity TEXT NOT NULL, replaced_ns INTEGER NOT NULL)"
                    )
                    db.execute(
                        "INSERT INTO direct_binding_history(identity, replaced_ns) VALUES(?,?)",
                        (row[0], time.time_ns()),
                    )
                    db.execute(
                        "UPDATE direct_binding SET identity=? WHERE id=1", (binding,)
                    )
                    row = (binding, row[1])
                self._entropy = row[1]
                retained = db.execute(
                    "SELECT id,request,view,cancellation FROM direct_tasks ORDER BY id"
                ).fetchall()
                retained_images = dict(
                    db.execute("SELECT id,identity FROM direct_task_images").fetchall()
                )
                retained_sources = {
                    row[0] for row in db.execute("SELECT id FROM direct_task_sources")
                }
                retained_measurements = dict(
                    db.execute("SELECT id,profile FROM direct_task_measurements")
                )
                retained_seeds = dict(
                    db.execute("SELECT id,seed FROM direct_task_seeds")
                )
            self._path.chmod(0o600)
            if set(retained_seeds) - {row[0] for row in retained}:
                raise ValueError("retained direct seed task missing")
            self._task_seeds.update(retained_seeds)
            for identity, request_bytes, view_bytes, cancellation in retained:
                request = load_canonical(request_bytes, DirectStartTaskRequestV3)
                view = load_canonical(view_bytes, DirectTaskViewV3)
                if (
                    identity != view.task_id.value
                    or self._task_id(request).value != identity
                    or self._bindings(request) != view.immutable_bindings
                ):
                    raise ValueError("retained direct task binding conflict")
                self._requests[identity] = request
                self._views[identity] = view
                if identity in retained_measurements:
                    if retained_measurements[identity] != "COLD_QUERY_V2":
                        raise ValueError("retained direct measurement profile differs")
                    self._measured_tasks.add(identity)
                source_kind = request.recipe["source"]["kind"]
                if image_resolver is not None or source_kind == "graph":
                    if identity not in retained_images:
                        raise ValueError("retained direct task image binding missing")
                    self._task_image_bindings[identity] = retained_images[identity]
                if source_kind == "graph":
                    self._source_envelope(
                        identity, ConstructionRecipe.from_dict(request.recipe)
                    )
                elif identity in retained_sources:
                    raise ValueError("retained bundle task has graph source bytes")
                self._idempotency[request.idempotency_key] = identity
                self._cancellations[identity] = cancellation
                if view.state is DirectTaskStateV3.SUCCEEDED:
                    self._verified_success_evidence(view)
                elif view.state is DirectTaskStateV3.FAILED_INFRA:
                    self._verified_failure_evidence(view)
            self._reconcile_interrupted()
            expected_image_bindings = {
                identity
                for identity, request in self._requests.items()
                if image_resolver is not None
                or request.recipe["source"]["kind"] == "graph"
            }
            if set(retained_images) != expected_image_bindings or retained_sources != {
                identity
                for identity, request in self._requests.items()
                if request.recipe["source"]["kind"] == "graph"
            }:
                raise ValueError("retained direct task image binding differs")
            if set(retained_measurements) - set(self._requests):
                raise ValueError("retained direct measurement task missing")
            # Retained children are cleaned before a live image doctor can
            # reject new admission after a crash.
            self._verify_images()
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        if not self._lease.closed:
            self._lease.close()

    def _graph_lane(self, source_envelope, image):
        """`(device, call arguments)` for one graph rebuild.

        On the CPU image unless every op of the graph repeats on the GPU class: then the build
        takes the GPU worker and the grade stays on `image`, the CPU inference image (the owner:
        rebuild on the GPU, grade on the CPU)."""
        from .graph_gpu_lane import device_for

        device = device_for(
            source_envelope, gpu_image=self.graph_gpu_image, gpu_ops=self.graph_gpu_ops
        )
        if device is None:
            return None, {"image": image}
        return device, {
            "image": self.graph_gpu_image,
            "accelerator": device,
            "inference_image": image,
            "inference_accelerator": None,
        }

    def _probe_children(self, task_id):
        """The GPU build probe identities of a graph task (none without a lane): the old repeat
        check's two rebuilds and the first-build shadow (`_graph_gpu_shadow`). Their own names: the
        served build and inference keep theirs, whichever box serves.
        """
        if self.graph_gpu_image is None:
            return ()
        # the old repeat probes (a task of an earlier head may hold one) and the first-build shadow
        return (
            *(f"{task_id.value}~gpu{n}" for n in (1, 2)),
            f"{task_id.value}~shadow",
        )

    def _reconcile_probes(self, task_id):
        """Settle a probe a crash or an exception left reserved, so a held reservation never
        outlives its task."""
        from .research_carrier import reconcile_worker

        for child in self._probe_children(task_id):
            if self.ledger.operation_state(child, owner=self.owner) == "RESERVED":
                reconcile_worker(self.ledger, owner=self.owner, identity=child)

    def _graph_gpu_shadow(
        self, task_id, request, recipe, binding, source_envelope, device, new_box
    ):
        """The FIRST-BUILD SHADOW of a GPU build box (`remote_gpu_build`; Validator-2's check (e)): this graph built again,
        with the same recipe, seed and TRAIN, as its own isolated child (``<task>~shadow``) on an already PROVEN box
        other than ``new_box``. Returns the shadow's state digest. It is not a trial of the miner's, and any failure of
        it (the proven box's link or GPU above all) is Carbon's (`RemoteLaneDown`, FAILED_INFRA); the campaign's own
        limits and controls are never swallowed."""
        from carbon.reconstruction import remote_gpu_build
        from carbon.reconstruction.remote_lane import RemoteLaneDown

        from .direct_graph_construction_worker import reconstruct_public_graph
        from .gpu_practice import campaign_limits
        from .research_carrier import PRECHARGED_TRIAL

        material = self.discovery._material
        limits = material["construction_limits_document"]
        # The served task charged its one trial; the shadow is not a trial of the miner's.
        token = PRECHARGED_TRIAL.set("graph-gpu-shadow")
        try:
            with remote_gpu_build.shadowing(new_box):
                built = reconstruct_public_graph(
                    self.ledger,
                    owner=self.owner,
                    identity=task_id.value + remote_gpu_build.SHADOW_SUFFIX,
                    image=self.graph_gpu_image,
                    recipe=recipe,
                    challenge_binding=binding,
                    limits_document=limits,
                    source_envelope=source_envelope,
                    train=material["train"],
                    allowlist_bytes=material["allowlist_bytes"],
                    seed=self._seed_for(task_id.value),
                    seconds=limits["reconstruction_resource_policy"][
                        "build_wall_seconds_max"
                    ],
                    adapter_id=self.discovery.graph_adapter_for(request.challenge_key),
                    accelerator=device,
                )
            return built.state_digest
        except campaign_limits():
            raise
        except RemoteLaneDown:
            self._reconcile_probes(task_id)
            raise
        except Exception as error:
            self._reconcile_probes(task_id)
            raise RemoteLaneDown(b"remote_gpu_build_shadow_failed") from error
        finally:
            PRECHARGED_TRIAL.reset(token)

    def _gpu_evidence_rerun(
        self, task_id, request, recipe, binding, source_envelope, device, failure
    ):
        """The ONE evidence re-run of a GPU build failure (owner GPU-FAILURE-EVIDENCE-RERUN, 30 Nov 2026): this graph
        built again, same recipe, seed and TRAIN, as its own isolated child (``<task>~gpu1``) on a healthy box
        (`remote_gpu_build._healthy_only`). True only when it ends on the SAME typed candidate failure
        (`_failure_signature`), newly observed: then the failure is the candidate's. Anything else (it builds, another
        failure, any failure of Carbon's, a replay) is False: the task stays Carbon's as before. It is not a trial of
        the miner's; the campaign's own limits and controls are never swallowed."""
        from carbon.reconstruction import remote_gpu_build

        from .direct_graph_construction_worker import reconstruct_public_graph
        from .gpu_practice import campaign_limits
        from .research_carrier import PRECHARGED_TRIAL, MinerProgramFailure

        material = self.discovery._material
        limits = material["construction_limits_document"]
        token = PRECHARGED_TRIAL.set("graph-gpu-evidence-rerun")
        try:
            reconstruct_public_graph(
                self.ledger,
                owner=self.owner,
                identity=task_id.value + remote_gpu_build.EVIDENCE_SUFFIX,
                image=self.graph_gpu_image,
                recipe=recipe,
                challenge_binding=binding,
                limits_document=limits,
                source_envelope=source_envelope,
                train=material["train"],
                allowlist_bytes=material["allowlist_bytes"],
                seed=self._seed_for(task_id.value),
                seconds=limits["reconstruction_resource_policy"][
                    "build_wall_seconds_max"
                ],
                adapter_id=self.discovery.graph_adapter_for(request.challenge_key),
                accelerator=device,
            )
        except campaign_limits():
            raise
        except MinerProgramFailure as again:
            same = _failure_signature(again) == _failure_signature(failure)
            # a device out-of-memory repeats as the candidate's only when no other build shared the GPU at the re-run's
            # failure (it holds its box alone, `remote_gpu_build._solo`): a neighbour's twice is never theirs
            if _shared_device_memory(getattr(again, "result", {})):
                same = False
            return same and not again.replayed
        except Exception:  # noqa: BLE001 - a failure of Carbon's: no evidence
            self._reconcile_probes(task_id)
            return False
        finally:
            PRECHARGED_TRIAL.reset(token)
        return False

    def _settled_build_on_gpu(self, task_id):
        """For a graph task whose BUILD op the ledger has settled: whether it built with a GPU accelerator (its durable
        intent's request names one), else None (not settled, or no single readable intent).
        """
        from .bundle_construction_worker import direct_child_identity

        identity = direct_child_identity(task_id.value, "build")
        state = getattr(self.ledger, "operation_state", None)
        if not callable(state) or state(identity, owner=self.owner) in (
            None,
            "RESERVED",
        ):
            return None
        root = getattr(self.ledger, "root", None)
        if root is None:
            return None
        found = []
        for path in Path(root).glob("operation-*/intent.json"):
            try:
                if path.is_symlink() or path.stat().st_size > 1 << 20:
                    continue
                value = json.loads(path.read_bytes())
            except (OSError, ValueError):
                continue
            if (
                type(value) is dict
                and value.get("owner") == self.owner
                and value.get("identity") == identity
                and type(value.get("request")) is dict
            ):
                found.append(value["request"])
        if len(found) != 1:
            return None
        return "accelerator" in found[0]

    def _settle_first_build(
        self, task_id, request, recipe, binding, source_envelope, device, state_digest
    ):
        """After a graph build on a GPU build box: a box's FIRST real build (`remote_gpu_build.first_build_box`) proves
        it. With no other proven box it is the first box, proven by its own class check at once; else its shadow
        (`_graph_gpu_shadow`) must give the same state digest: equal marks it PROVEN, unequal refuses the box (its file
        renamed ``.refused``) and the task is Carbon's (FAILED_INFRA, never charged)."""
        from carbon.reconstruction import remote_gpu_build

        new_box = remote_gpu_build.first_build_box()
        if new_box is None:
            return
        if not remote_gpu_build.proven_elsewhere(new_box):
            remote_gpu_build.mark_proven(new_box, "first_box")
            return
        shadow = self._graph_gpu_shadow(
            task_id, request, recipe, binding, source_envelope, device, new_box
        )
        if shadow != state_digest:
            raise remote_gpu_build.refuse(
                new_box, b"remote_gpu_build_shadow_state_digest_differs"
            )
        remote_gpu_build.mark_proven(new_box, "shadow")

    def _graph_gpu_binding(self) -> list:
        """The graph GPU lane's part of the provider binding: absent without a lane, so every
        existing deployment's binding is what it was."""
        if self.graph_gpu_image is None:
            return []
        ops = hashlib.sha256(",".join(sorted(self.graph_gpu_ops)).encode()).hexdigest()
        return ["GRAPH_GPU_LANE", self.graph_gpu_image.image_id, "sha256:" + ops]

    def _check_image_identity(self) -> None:
        from carbon.reconstruction.worker.model import WorkerImageIdentity

        from .gpu_practice import direct_bundle_accelerators
        from .research_image import LibraryWorkerImage

        parents = (
            [self.construction_parent]
            if self.construction_parents is None
            else [
                self.construction_parents.for_runtime(runtime)
                for runtime in self.construction_parents.runtimes()
            ]
        )
        if type(self.inference_image) is not WorkerImageIdentity or any(
            type(parent) is not WorkerImageIdentity for parent in parents
        ):
            raise ValueError("exact C-03 library child and parent images required")
        if self.image_resolver is not None:
            if self.image is not None or not callable(self.image_resolver):
                raise ValueError("one trusted per-recipe library resolver required")
        elif (
            type(self.image) is not LibraryWorkerImage
            or self.image.parent != self.construction_parent
        ):
            raise ValueError("exact C-03 library child and parent images required")
        accelerators = {
            direct_bundle_accelerators(parent, self.inference_image)
            for parent in parents
        }
        # One inference image grades every task, so its accelerator is one. The BUILD
        # accelerator is the bundle's own parent's: a receiver may hold CPU parents beside
        # GPU ones (the GPU lane for entries with an official-grade GPU twin, the CPU lane
        # for the rest), so it is chosen per bundle (`_build_accelerator_for`).
        if len({inference for _, inference in accelerators}) != 1:
            raise ValueError("construction parents differ in accelerator")
        builds = {build for build, _ in accelerators}
        self.inference_accelerator = next(iter(accelerators))[1]
        #: The one build accelerator of a single-lane provider; None for a mixed one.
        self.build_accelerator = next(iter(builds)) if len(builds) == 1 else None

    def _build_accelerator_for(self, bundle):
        """The GPU a bundle's build runs on: `MINER_GPU` when its runtime's parent is a
        registered GPU worker, else None (its CPU parent)."""
        from .gpu_practice import gpu_image_backend
        from .research_carrier import MINER_GPU

        return MINER_GPU if gpu_image_backend(self._parent_for(bundle)) else None

    def _parent_for(self, bundle):
        """The construction parent for `bundle`: its pinned runtime's alone.

        An unregistered runtime is refused (`construction_runtime_unknown`); a
        registered one whose parent is not installed is `backend_not_served`.
        """
        if self.construction_parents is None:
            return self.construction_parent
        return self.construction_parents.for_bundle(bundle)

    def _verify_images(self) -> None:
        from .research_image import verify_library_worker_image

        self._check_image_identity()
        if self.image_resolver is None:
            verify_library_worker_image(self.image)

    def _migrated_graph_binding(self, admitted, current):
        """Whether ``admitted`` (a task's image binding) is EXACTLY a graph image of an earlier door of this state's
        declared migration chain and ``current`` is a graph binding of the current door (both ``GRAPH_PARENT``).
        """
        try:
            now = json.loads(current)
        except (TypeError, ValueError):
            return False
        return (
            admitted in self.migrated_image_bindings
            and type(now) is list
            and len(now) == 2
            and now[0] == "GRAPH_PARENT"
        )

    def _resolved_image(self, request):
        """Resolve only a recipe ref; runtime verifies the selected child anew."""
        from .construction_recipe import ConstructionRecipe
        from .direct_graph_construction_worker import graph_adapter_ids
        from .library_bundles import LibraryBundleRef
        from .research_image import LibraryWorkerImage, verify_library_worker_image

        recipe = ConstructionRecipe.from_dict(request.recipe)
        source = recipe.to_dict()["source"]
        if source["kind"] == "graph":
            adapter = getattr(self.discovery, "graph_adapter_for", None)
            if not callable(adapter) or (
                adapter(request.challenge_key) not in graph_adapter_ids()
            ):
                raise ValueError("direct graph adapter unavailable for Challenge")
            return self.inference_image
        if source["kind"] != "bundle":
            raise ValueError("direct task source unavailable")
        if self.image_resolver is None:
            return self.image
        bundle = LibraryBundleRef.from_dict(source["bundle_ref"])
        parent = self._parent_for(bundle)
        image = self.image_resolver(bundle)
        if (
            type(image) is not LibraryWorkerImage
            or image.bundle_ref != source["bundle_ref"]
            or image.parent != parent
        ):
            raise ValueError("resolved library worker identity differs")
        verify_library_worker_image(image)
        return image

    def _inspected_source_binding(self, request):
        """Check staged bundle bytes without resolving or building an image."""
        from .library_bundles import LibraryBundleRef

        source = request.recipe["source"]
        bundle = LibraryBundleRef.from_dict(source["bundle_ref"])
        self._parent_for(bundle)
        inspected = self.image_resolver.inspect_source(bundle)
        if inspected != bundle:
            raise ValueError("inspected direct bundle source differs")
        return json.dumps(
            ["BUNDLE_SOURCE", bundle.to_dict()],
            sort_keys=True,
            separators=(",", ":"),
        )

    def _provision_admitted_image(self, request, *, deadline: float):
        """Resolve a child or prepare exact dependencies after durable admission."""
        from carbon.reconstruction.worker.docker_runtime import DockerCLI

        from .bundle_construction_worker import (
            direct_child_identity,
            prepare_library_overlay,
        )
        from .construction_recipe import ConstructionRecipe, RecipeRefused
        from .library_bundles import (
            LibraryBundleRef,
            load_pinned_bundle_directory,
            verify_bundle_parent_environment,
        )
        from .library_environment_cache import (
            cache_verified_overlay,
            inspect_staged_bundle_material,
        )
        from .research_image import LibraryWorkerImage, verify_library_worker_image

        bundle = LibraryBundleRef.from_dict(request.recipe["source"]["bundle_ref"])
        parent = self._parent_for(bundle)
        task = self._task_id(request)

        def check_cancel():
            with self._lock:
                current = self._views.get(task.value)
                if current is None or current.state is not DirectTaskStateV3.RUNNING:
                    raise ValueError(
                        "direct task cancelled during dependency preparation"
                    )
            if time.monotonic() >= deadline:
                raise RecipeRefused("construction_total_deadline_reached")

        check_cancel()
        # Check original staged bytes against the actual registered parent
        # before the resolver can return a cached child. A cache hit must not
        # bypass the source's declared base environment.
        directory = inspect_staged_bundle_material(
            self.image_resolver.cache_root, bundle
        )
        material = load_pinned_bundle_directory(directory)
        verify_bundle_parent_environment(material[0], parent)
        check_cancel()
        # A library child has no registered GPU lock/profile fields. A GPU
        # bundle must use the checked parent plus a verified source overlay,
        # even when a CPU-style child image happens to be cached.
        image = None
        build_accelerator = self._build_accelerator_for(bundle)
        if build_accelerator is None:
            try:
                image = self.image_resolver.provision_admitted(
                    bundle, parent=parent, cli=DockerCLI()
                )
            except FileNotFoundError as error:
                if str(error) != (
                    "bounded automatic dependency build unavailable; verified child missing"
                ):
                    raise
        if image is not None:
            if (
                type(image) is not LibraryWorkerImage
                or image.bundle_ref != bundle.to_dict()
                or image.parent != parent
            ):
                raise ValueError("provisioned direct library image differs")
            verify_library_worker_image(image)
            return image
        capacity = getattr(self.image_resolver, "material_cache_bytes", None)
        if type(capacity) is not int or capacity < 1:
            raise ValueError("trusted overlay cache capacity unavailable")
        check_cancel()
        kit = self.discovery._material["construction_kit"]
        binding = {
            "challenge_id": kit["id"],
            "challenge_version": kit["version"],
            "train_digest": kit["train_digest"],
            "interface_digest": kit["interface_digest"],
            "construction_limits_digest": kit["construction_limits_digest"],
        }
        remaining = int(deadline - time.monotonic())
        if remaining < 40:
            raise RecipeRefused("construction_total_deadline_reached")
        prep = prepare_library_overlay(
            self.ledger,
            owner=self.owner,
            identity=direct_child_identity(task.value, "prep"),
            parent=parent,
            recipe=ConstructionRecipe.from_dict(request.recipe),
            challenge_binding=binding,
            limits_document=self.discovery._material["construction_limits_document"],
            material=material,
            seconds=min(600, remaining),
            deadline=deadline,
            cancel=check_cancel,
            **({} if build_accelerator is None else {"accelerator": build_accelerator}),
        )
        if prep.controls_digest is None:
            raise ValueError("completed C03 preparation controls unavailable")
        overlay = cache_verified_overlay(
            prep.snapshot,
            self.image_resolver.cache_root,
            expected_bundle=bundle,
            expected_parent=parent,
            expected_receipt=prep.receipt,
            material_cache_bytes=capacity,
            deadline=deadline,
            cancel=check_cancel,
        )
        return overlay, prep

    @staticmethod
    def _image_binding(image):
        from dataclasses import asdict

        from carbon.reconstruction.worker.model import WorkerImageIdentity

        from .library_environment_cache import VerifiedLibraryOverlay

        if type(image) is WorkerImageIdentity:
            return json.dumps(
                ["GRAPH_PARENT", asdict(image)],
                sort_keys=True,
                separators=(",", ":"),
            )

        if type(image) is VerifiedLibraryOverlay:
            return json.dumps(
                [
                    "BUNDLE_OVERLAY",
                    {
                        "parent_image_id": image.parent_image_id,
                        "bundle_ref": image.bundle_ref.to_dict(),
                        "tree_digest": image.tree_digest,
                        "archive_digest": image.archive_digest,
                    },
                ],
                sort_keys=True,
                separators=(",", ":"),
            )

        return json.dumps(
            [
                image.image_id,
                asdict(image.parent),
                image.bundle_ref,
                image.provisioned.context_digest,
            ],
            sort_keys=True,
            separators=(",", ":"),
        )

    def _db(self):
        from contextlib import contextmanager

        @contextmanager
        def opened():
            if self._lease.closed:
                raise ValueError("direct supervisor closed")
            db = sqlite3.connect(self._path, timeout=10)
            db.execute("PRAGMA synchronous=FULL")
            try:
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise
            finally:
                db.close()

        return opened()

    def _source_envelope(self, identity: str, recipe: ConstructionRecipe) -> bytes:
        """Read charged immutable source bytes, never mutable workspace names."""
        from .construction_recipe import recipe_graph_bounds
        from .direct_graph_construction_worker import _checked_envelope

        if recipe.to_dict()["source"]["kind"] != "graph":
            raise ValueError("direct task has no graph source")
        bound = recipe_graph_bounds(recipe)["submission_bytes"]
        with self._db() as db:
            row = db.execute(
                "SELECT body,digest FROM direct_task_sources WHERE id=?", (identity,)
            ).fetchone()
        if row is None or row[0] != b"" or type(row[1]) is not str:
            raise ValueError("retained direct graph source differs")
        path = self._source_path(identity)
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 2 * bound:
            raise ValueError("retained direct graph source differs")
        body = path.read_bytes()
        if digest(body) != row[1]:
            raise ValueError("retained direct graph source differs")
        try:
            return _checked_envelope(recipe, body)
        except ValueError:
            raise ValueError("retained direct graph source differs") from None

    def _source_path(self, identity: str) -> Path:
        """Keep frozen graph bytes under the ledger's existing storage meter."""
        folder = self.ledger.root / "direct-task-sources"
        if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
            raise ValueError("retained direct graph source directory differs")
        folder.mkdir(mode=0o700, exist_ok=True)
        folder.chmod(0o700)
        return folder / (hashlib.sha256(identity.encode("utf-8")).hexdigest() + ".json")

    def _retain_source(self, identity: str, source_envelope: bytes) -> None:
        """Admit and atomically retain each new task's bytes inside the ledger."""
        path = self._source_path(identity)
        if path.is_symlink():
            raise ValueError("retained direct graph source differs")
        if path.exists():
            if (
                not path.is_file()
                or path.stat().st_size != len(source_envelope)
                or path.read_bytes() != source_envelope
            ):
                raise ValueError("retained direct graph source differs")
            self.ledger.check_storage_fast(65536)
            return
        from carbon.challenge_validator import step_timing

        # each part named in the submit's timings (st_retain_*: no-ops outside a submit), so the next latency head is
        # sized from what the write actually costs (live 116 21 Nov 2026: st_retain p50 3.2 s after the one-walk head)
        with step_timing.step("st_retain_walk"):
            # no walk of the owner's whole tree on a submit unless the miner capped retained bytes (the door's owners
            # do not): a recorded storage fault still refuses; the receiver's reconcile walks off the request path
            self.ledger.check_storage_fast(len(source_envelope) + 65536)
        staged = path.with_name(path.name + "." + os.urandom(8).hex() + ".staging")
        handle = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(handle, "wb") as out:
                with step_timing.step("st_retain_write"):
                    out.write(source_envelope)
                    out.flush()
                with step_timing.step("st_retain_fsync"):
                    os.fsync(out.fileno())
            with step_timing.step("st_retain_replace"):
                os.replace(staged, path)
        finally:
            staged.unlink(missing_ok=True)
        with step_timing.step("st_retain_verify"):
            if path.is_symlink() or path.read_bytes() != source_envelope:
                raise ValueError("retained direct graph source differs")
        with step_timing.step("st_retain_cap"):
            capped = self.ledger.storage_capped()
        if not capped:
            # No retained-bytes cap: the walk before the write already refused any symlink in the tree, and a second
            # walk could only re-check that; the next storage check anywhere does. One walk, not two, per start
            # (submit latency: st_retain ~2 s on the busiest owners, live 116 21 Nov 2026).
            return
        try:
            self.ledger.check_storage(65536)
        except BaseException:
            # This exact task has no DB row yet; do not leave a newly staged
            # over-budget object available to a later admission attempt.
            path.unlink()
            raise

    def _bindings(self, request: DirectStartTaskRequestV3) -> DirectTaskBindingsV3:
        from carbon.development_session.bundle_construction_worker import (
            verify_direct_resource_policy,
        )
        from carbon.development_session.construction_recipe import (
            ConstructionRecipe,
            bind_recipe,
        )
        from carbon.research import canonical_digest

        from .direct_graph_construction_worker import graph_adapter_ids

        info, manifest = self.discovery._checked(request.challenge_key)
        material = self.discovery._material
        kit = material["construction_kit"]
        policy = material["construction_limits_document"][
            "reconstruction_resource_policy"
        ]
        expected = (
            canonical_digest(info),
            canonical_digest(manifest),
            digest(canonical(kit)),
            info.public_train_digest,
            info.practice_inputs_digest,
            info.interface_digest,
            info.construction_limits_digest,
            digest(canonical(policy)),
        )
        actual = (
            request.challenge_info_digest,
            request.manifest_digest,
            request.construction_kit_digest,
            request.public_train_digest,
            request.practice_inputs_digest,
            request.interface_digest,
            request.construction_limits_digest,
            request.resource_policy_digest,
        )
        if actual != expected:
            raise ResearchTaskProviderError(ResearchServiceErrorCode.REFERENCE_MISMATCH)
        binding = {
            "challenge_id": request.challenge_key.challenge_id,
            "challenge_version": request.challenge_key.version,
            "train_digest": info.public_train_digest,
            "interface_digest": info.interface_digest,
            "construction_limits_digest": info.construction_limits_digest,
        }
        recipe = bind_recipe(request.recipe, **binding)
        source = recipe.to_dict()["source"]
        graph_adapter = getattr(self.discovery, "graph_adapter_for", None)
        if (
            # A catalog recipe runs as the Carbon bundle it names, expanded at
            # the door (`backbone_catalog.served.expand`); never here as itself.
            source["kind"] not in ("graph", "bundle")
            or (
                source["kind"] == "graph"
                and (
                    not callable(graph_adapter)
                    or graph_adapter(request.challenge_key) not in graph_adapter_ids()
                )
            )
            or (
                source["kind"] == "bundle"
                and self.image_resolver is None
                and source["bundle_ref"] != self.image.bundle_ref
            )
            or verify_direct_resource_policy(
                binding, material["construction_limits_document"]
            )
            != info.construction_limits_digest
        ):
            raise ResearchTaskProviderError(ResearchServiceErrorCode.REFERENCE_MISMATCH)
        return DirectTaskBindingsV3(
            request.challenge_key,
            ConstructionRecipe.from_dict(request.recipe).digest,
            *actual,
        )

    def set_rebuild_seed(self, task_value: str, seed: int) -> None:
        """Give the (not yet started) derived task ``task_value`` a validator-chosen build seed. Validator side only:
        it is not reachable from any request. Write-once, never 0 (the official seed) and a positive int32.
        """
        if (
            type(task_value) is not str
            or type(seed) is not int
            or not 0 < seed < 2**31 - 1
        ):
            raise ValueError("rebuild seed invalid")
        if task_value in self._views:
            raise ValueError("rebuild seed must be set before the task starts")
        if self._task_seeds.setdefault(task_value, seed) != seed:
            raise ValueError("rebuild seed already set")

    def set_origin_rebind(self, task_value: str) -> None:
        """Mark the (not yet started) derived task ``task_value`` as a crown ORIGIN REBIND
        (`lean_recipe_retention.rebind_origin`): it may then be admitted with its king's retained graph source. Validator
        side only: it is not reachable from any request."""
        if type(task_value) is not str or not task_value:
            raise ValueError("origin rebind invalid")
        if task_value in self._views:
            raise ValueError("origin rebind must be set before the task starts")
        self._origin_rebinds.add(task_value)

    def _seed_for(self, task_value: str) -> int:
        """The build seed of a task: its derived seed, else the official 0."""
        return self._task_seeds.get(task_value, 0)

    def _task_id(self, request: DirectStartTaskRequestV3):
        from carbon.research.refs import ResearchTaskId

        body = canonical_bytes(request)
        hashed = hashlib.sha256(
            b"CARBON-DIRECT-TASK-V3\0" + self._entropy + body
        ).hexdigest()
        return ResearchTaskId("rtsk_" + hashed)

    def _save(
        self,
        request: DirectStartTaskRequestV3,
        view: DirectTaskViewV3,
        cancellation: str | None = None,
        image_binding: str | None = None,
        failure_evidence: dict | None = None,
        source_envelope: bytes | None = None,
        measure_query: bool = False,
        infra_diagnosis: dict | None = None,
    ) -> None:
        if cancellation is None:
            cancellation = self._cancellations.get(view.task_id.value)
        with self._db() as db:
            db.execute(
                """INSERT INTO direct_tasks VALUES(?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                    request=excluded.request,
                    view=excluded.view,
                    cancellation=excluded.cancellation""",
                (
                    view.task_id.value,
                    canonical_bytes(request),
                    canonical_bytes(view),
                    cancellation,
                ),
            )
            if image_binding is not None:
                db.execute(
                    "INSERT INTO direct_task_images VALUES(?,?)",
                    (view.task_id.value, image_binding),
                )
            if source_envelope is not None:
                db.execute(
                    "INSERT INTO direct_task_sources VALUES(?,?,?)",
                    (view.task_id.value, b"", digest(source_envelope)),
                )
            if measure_query:
                db.execute(
                    "INSERT INTO direct_task_measurements VALUES(?,?)",
                    (view.task_id.value, "COLD_QUERY_V2"),
                )
            if view.task_id.value in self._task_seeds:
                # A derived task's seed is kept with the task, so a restart never builds it at the official seed 0.
                db.execute(
                    "INSERT OR IGNORE INTO direct_task_seeds VALUES(?,?)",
                    (view.task_id.value, self._task_seeds[view.task_id.value]),
                )
            if failure_evidence is not None:
                db.execute(
                    "INSERT INTO direct_evidence VALUES(?,?)",
                    (view.task_id.value, canonical(failure_evidence)),
                )
            if infra_diagnosis is not None:
                db.execute(
                    "INSERT OR REPLACE INTO direct_infra_diagnosis VALUES(?,?)",
                    (view.task_id.value, canonical(infra_diagnosis)),
                )
        self._views[view.task_id.value] = view
        if image_binding is not None:
            self._task_image_bindings[view.task_id.value] = image_binding
        self._cancellations[view.task_id.value] = cancellation
        if measure_query:
            self._measured_tasks.add(view.task_id.value)

    def _derived_rebuild(self, request) -> bool:
        """A crown-average rebuild: the host-owned synthetic owner's task with a validator-set build seed
        (`set_rebuild_seed`, never reachable from a request), so derived and uncounted. Only such a task may carry
        its origin's retained graph source bytes (`start_research_task`'s ``graph_source``). So may a crown ORIGIN
        REBIND task (`set_origin_rebind`, validator-set too): its king's own source, retained on the old root.
        """
        from carbon.challenge_validator.crown_average import HOST_OWNER

        task_value = self._task_id(request).value
        return (
            self.owner == HOST_OWNER and task_value in self._task_seeds
        ) or task_value in self._origin_rebinds

    def _at_task_bound(self) -> bool:
        """The admission bound: 256 tasks per owner. A miner's owner counts every task it holds. The crown average's
        HOST owner (by exact name: never a miner, whose owner is a verified ss58 address) counts only its LIVE tasks
        (queued, running, cancel requested): its finished rebuilds are kept, never pruned, because a re-decision of
        the same challenger asks for the same task again (its seeds and label are fixed) and reuses it, and the bank
        files under that task id are write-once, so a dropped and rebuilt task would conflict with them forever
        (Lead 5 Nov: at ~11 host tasks per averaged decision, 256 would fill after ~23 decisions).
        """
        from carbon.challenge_validator.crown_average import HOST_OWNER

        if self.owner != HOST_OWNER:
            return len(self._views) >= 256
        live = (
            DirectTaskStateV3.QUEUED,
            DirectTaskStateV3.RUNNING,
            DirectTaskStateV3.CANCEL_REQUESTED,
        )
        return sum(view.state in live for view in self._views.values()) >= 256

    def start_research_task(
        self, request, *, measure_query=False, graph_source=None, rebuild_of=None
    ):
        """Admit and queue one task. ``graph_source`` is the ORIGIN task's retained graph source envelope, for a
        crown-average derived rebuild only (`_derived_rebuild`): the host owner has no workspace, so the bytes come
        from the origin and are checked against the recipe's submission digest like any intake. Any other task
        passing it is refused, and a miner's task always reads its own workspace.

        ``rebuild_of`` (the door's re-run of a build that ended on Carbon's side, `LeanRecipeAdapter.
        _requeue_failed_build`; live 116, 18 Nov 2026): a task THIS provider retains with exactly the same recipe. A graph
        task then starts from that task's own retained source bytes (`_source_envelope`: the charged immutable copy,
        checked against the recipe's submission digest like any intake), never the owner's workspace, which the miner
        may have replaced with a newer graph since. Anything else named is refused."""
        from carbon.research.refs import ResearchTaskId

        from .gpu_practice import DirectParentRefused
        from .research_ledger import LedgerRefusal

        if (
            type(request) is not DirectStartTaskRequestV3
            or type(measure_query) is not bool
        ):
            raise ResearchTaskProviderError(
                ResearchServiceErrorCode.REQUEST_TYPE_INVALID
            )
        from carbon.challenge_validator import step_timing

        with step_timing.held(self._lock, "st_lock_wait"):
            if graph_source is not None and (
                type(graph_source) is not bytes
                or request.recipe["source"]["kind"] != "graph"
                or not self._derived_rebuild(request)
            ):
                raise ResearchTaskProviderError(
                    ResearchServiceErrorCode.REQUEST_TYPE_INVALID
                )
            if rebuild_of is not None:
                retained = self._requests.get(rebuild_of)
                if (
                    graph_source is not None
                    or type(rebuild_of) is not str
                    or retained is None
                    or retained.recipe != request.recipe
                ):
                    raise ResearchTaskProviderError(
                        ResearchServiceErrorCode.REQUEST_TYPE_INVALID
                    )
                if request.recipe["source"]["kind"] == "graph":
                    try:
                        graph_source = self._source_envelope(
                            rebuild_of, ConstructionRecipe.from_dict(request.recipe)
                        )
                    except ValueError:
                        raise ResearchTaskProviderError(
                            ResearchServiceErrorCode.REFERENCE_MISMATCH
                        ) from None
            with step_timing.step("st_bindings"):
                bindings = self._bindings(request)
            if measure_query:
                from carbon.challenge_kit.interface_dtype import output_dtype

                try:
                    declared = output_dtype(
                        self.discovery._material.get("interface_document", {})
                    )
                except ValueError:
                    declared = None
                if type(declared) is not str or not declared:
                    raise ResearchTaskProviderError(
                        ResearchServiceErrorCode.REFERENCE_MISMATCH
                    )
            prior = self._idempotency.get(request.idempotency_key)
            if prior is not None:
                if (
                    self._requests[prior] != request
                    or (prior in self._measured_tasks) != measure_query
                ):
                    raise ResearchTaskProviderError(
                        ResearchServiceErrorCode.IDEMPOTENCY_CONFLICT
                    )
                return DirectStartTaskResultV3(False, self._views[prior])
            if self._at_task_bound():
                raise ResearchTaskProviderError(ResearchServiceErrorCode.BOUND_EXCEEDED)
            try:
                with step_timing.step("st_images"):
                    self._verify_images()
                staged_source = (
                    self.image_resolver is not None
                    and callable(getattr(self.image_resolver, "inspect_source", None))
                    and callable(
                        getattr(self.image_resolver, "provision_admitted", None)
                    )
                    and request.recipe["source"]["kind"] == "bundle"
                )
                image_binding = (
                    self._inspected_source_binding(request) if staged_source else None
                )
                with step_timing.step("st_images"):
                    image = None if staged_source else self._resolved_image(request)
                source_envelope = None
                if request.recipe["source"]["kind"] == "graph":
                    from .construction_recipe import graph_envelope_from_workspace
                    from .direct_graph_construction_worker import _checked_envelope

                    recipe = ConstructionRecipe.from_dict(request.recipe)
                    with step_timing.step("st_envelope"):
                        source_envelope = _checked_envelope(
                            recipe,
                            (
                                graph_envelope_from_workspace(
                                    self.ledger, self.owner, recipe
                                )
                                if graph_source is None
                                else graph_source
                            ),
                        )
            except DirectParentRefused as refused:
                # A registered runtime without its parent here is a capability
                # gap; an unregistered runtime is the miner's mismatch.
                raise ResearchTaskProviderError(
                    ResearchServiceErrorCode.CAPABILITY_UNAVAILABLE
                    if refused.code == "backend_not_served"
                    else ResearchServiceErrorCode.REFERENCE_MISMATCH
                ) from None
            except FileNotFoundError:
                raise ResearchTaskProviderError(
                    ResearchServiceErrorCode.REFERENCE_NOT_FOUND
                ) from None
            except ValueError:
                raise ResearchTaskProviderError(
                    ResearchServiceErrorCode.REFERENCE_MISMATCH
                ) from None
            except (OSError, WorkerFailure):
                raise ResearchTaskProviderError(
                    ResearchServiceErrorCode.INFRASTRUCTURE_FAILURE
                ) from None
            task_id: ResearchTaskId = self._task_id(request)
            if source_envelope is not None:
                try:
                    with step_timing.step("st_retain"):
                        self._retain_source(task_id.value, source_envelope)
                except LedgerRefusal:
                    raise ResearchTaskProviderError(
                        ResearchServiceErrorCode.BOUND_EXCEEDED
                    ) from None
                except ValueError:
                    raise ResearchTaskProviderError(
                        ResearchServiceErrorCode.REFERENCE_MISMATCH
                    ) from None
                except OSError:
                    raise ResearchTaskProviderError(
                        ResearchServiceErrorCode.INFRASTRUCTURE_FAILURE
                    ) from None
            now = time.time_ns() // 1000
            view = DirectTaskViewV3(
                task_id,
                request.challenge_key,
                DirectTaskStateV3.QUEUED,
                0,
                now,
                now,
                bindings,
                None,
            )
            with step_timing.step("st_save"):
                self._save(
                    request,
                    view,
                    image_binding=(
                        image_binding
                        if staged_source
                        else (
                            self._image_binding(image)
                            if self.image_resolver is not None
                            or request.recipe["source"]["kind"] == "graph"
                            else None
                        )
                    ),
                    source_envelope=source_envelope,
                    measure_query=measure_query,
                )
            self._requests[task_id.value] = request
            self._idempotency[request.idempotency_key] = task_id.value
            return DirectStartTaskResultV3(True, view)

    def get_research_result(self, request):
        if type(request) is not DirectGetTaskRequestV3:
            raise ResearchTaskProviderError(
                ResearchServiceErrorCode.REQUEST_TYPE_INVALID
            )
        with self._lock:
            view = self._views.get(request.task_id.value)
            if view is None or view.challenge_key != request.challenge_key:
                raise ResearchTaskProviderError(ResearchServiceErrorCode.TASK_NOT_FOUND)
            if view.state is DirectTaskStateV3.SUCCEEDED:
                self._verified_success_evidence(view)
            return DirectGetTaskResultV3(view)

    def queued_tasks(self):
        """Owned queue snapshot for the authenticated supervisor after restart."""
        with self._lock:
            return tuple(
                view.task_id
                for view in self._views.values()
                if view.state is DirectTaskStateV3.QUEUED
            )

    def cancel_observed_task(self, task_id, challenge):
        cancellation = (
            self._cancellations.get(task_id.value) or "mcp-cancel-" + task_id.value
        )
        return self.cancel_research_task(
            DirectCancelTaskRequestV3(challenge, task_id, cancellation)
        )

    def detached_build(self, task_id):
        """Whether a stopping receiver leaves ``task_id`` RUNNING instead of cancelling it (owner, 20 Nov 2026): its
        one RESERVED op is a remote GPU build whose program was started under `DETACHABLE_FRONT`
        (`research_carrier.program_runs_on`), so the program runs on and the next start adopts it. Marked here, so the
        provider's close accepts it (`detached`)."""
        from .research_carrier import program_runs_on

        with self._lock:
            view = self._views.get(task_id.value)
            if view is None or view.state is not DirectTaskStateV3.RUNNING:
                return False
        reserved = [
            child
            for child in (*self._all_children(task_id), *self._probe_children(task_id))
            if self.ledger.operation_state(child, owner=self.owner) == "RESERVED"
        ]
        if len(reserved) != 1 or not program_runs_on(
            self.ledger, owner=self.owner, identity=reserved[0]
        ):
            return False
        left = self.__dict__.setdefault("_detached", set())
        if task_id.value not in left:
            left.add(task_id.value)
            _log_build("build_left_running", task_id)
        return True

    def detached(self, task_id):
        """Whether this stop left ``task_id`` for the next start (`detached_build`); read only."""
        return task_id.value in self.__dict__.get("_detached", ())

    def requires_reconciliation(self, task_id):
        with self._lock:
            view = self._views.get(task_id.value)
            if view is None:
                return False
            if view.state in (
                DirectTaskStateV3.RUNNING,
                DirectTaskStateV3.CANCEL_REQUESTED,
            ):
                return True
        return any(
            self.ledger.operation_state(child, owner=self.owner) == "RESERVED"
            for child in (*self._all_children(task_id), *self._probe_children(task_id))
        )

    def public_result(self, task):
        """Only bounded public predictions or a verified adapter-gap hint."""
        if (
            type(task) is DirectTaskViewV3
            and task.state is DirectTaskStateV3.FAILED_INFRA
        ):
            return self._verified_failure_evidence(task)
        if (
            type(task) is not DirectTaskViewV3
            or task.state is not DirectTaskStateV3.SUCCEEDED
        ):
            return None
        evidence = self._verified_success_evidence(task)
        result = {
            "schema": "carbon.direct-public-practice-result.v3",
            "task_id": task.task_id.value,
            "receipt_digest": digest(canonical_bytes(task.terminal_receipt)),
            "predictions_digest": evidence["predictions_digest"],
            "predictions": evidence["predictions"],
            "official_eligible": False,
        }
        if self.graph_gpu_image is not None and "build_device" in evidence:
            from .graph_gpu_lane import public_lane_facts

            result["gpu_lane"] = public_lane_facts(self.graph_gpu_ops, evidence)
        return result

    def _verified_failure_evidence(self, view):
        """Read only our closed failure projection, never private worker text."""
        if (
            type(view) is not DirectTaskViewV3
            or view.state is not DirectTaskStateV3.FAILED_INFRA
            or view.terminal_receipt is None
            or self._views.get(view.task_id.value) != view
        ):
            raise ValueError("direct failure receipt unavailable")
        with self._db() as db:
            row = db.execute(
                "SELECT body FROM direct_evidence WHERE id=?", (view.task_id.value,)
            ).fetchone()
        if row is None:
            return None  # Historical v3 failures have no structured hint.
        if len(row[0]) > 4096:
            raise ValueError("retained direct failure custody differs")
        try:
            evidence = json.loads(row[0])
        except (TypeError, ValueError, UnicodeError):
            raise ValueError("retained direct failure custody differs") from None
        if (
            type(evidence) is not dict
            or set(evidence)
            != {
                "schema",
                "task_id",
                "receipt_digest",
                "failed_stage",
                "reason_code",
                "diagnostic_provenance",
                "reported_operation",
                "next_step",
                "official_eligible",
            }
            or evidence["schema"] != "carbon.direct-public-construction-failure.v1"
            or evidence["task_id"] != view.task_id.value
            or evidence["receipt_digest"]
            != digest(canonical_bytes(view.terminal_receipt))
            or evidence["failed_stage"] != "BUILD_EXPORT"
            or evidence["reason_code"] != "REPORTED_CARBON_EXPORT_OPERATION_GAP"
            or evidence["diagnostic_provenance"] != "WORKER_DIAGNOSTIC_ADVISORY"
            or evidence["next_step"] != "CHECK_CARBON_ADAPTER_SUPPORT"
            or evidence["official_eligible"] is not False
            or type(evidence["reported_operation"]) is not str
            or not re.fullmatch(
                r"aten\.[A-Za-z_][A-Za-z_0-9]{0,63}\." r"[A-Za-z_][A-Za-z_0-9]{0,63}",
                evidence["reported_operation"],
            )
        ):
            raise ValueError("retained direct failure custody differs")
        return evidence

    def _graded_snapshot_predictions(self, evidence):
        """A v2 graph evidence's graded predictions: its inference operation's snapshot ``predictions.json`` (a regular
        file of at most 16 MiB, never a link); the caller binds the bytes to the receipt's predictions digest.
        """
        operation = evidence.get("inference_operation")
        if (
            type(operation) is not str
            or re.fullmatch(r"operation-[0-9a-f]{64}", operation) is None
        ):
            raise ValueError("retained direct result custody differs")
        from .data import raw_exists, raw_size, read_raw

        path = self.ledger.root / operation / "snapshot" / "predictions.json"
        # raw, or held compressed on the door (`data.compress_raw`): the RAW bytes either way, checked
        if not raw_exists(path) or not 0 < raw_size(path) <= 16 * 1024**2:
            raise ValueError("retained direct result custody differs")
        return read_raw(path, max_bytes=16 * 1024**2)

    def _verified_success_evidence(self, view):
        """Bind retained output bytes and worker receipt to the public terminal."""
        if (
            type(view) is not DirectTaskViewV3
            or view.state is not DirectTaskStateV3.SUCCEEDED
            or view.terminal_receipt is None
            or self._views.get(view.task_id.value) != view
        ):
            raise ValueError("direct success receipt unavailable")
        with self._db() as db:
            row = db.execute(
                "SELECT body FROM direct_evidence WHERE id=?", (view.task_id.value,)
            ).fetchone()
        if row is None or len(row[0]) > 24 * 1024**2:
            raise ValueError("retained direct result custody differs")
        try:
            evidence = json.loads(row[0])
            if type(evidence) is not dict:
                raise ValueError("retained direct result custody differs")
            if evidence.get("schema") == "carbon.direct-private-attempt.graph.v2":
                # v2 (H2): the predictions are the inference op's own snapshot file, never in this row
                if "predictions_raw_base64" in evidence:
                    raise ValueError("retained direct result custody differs")
                raw = self._graded_snapshot_predictions(evidence)
                encoded = None
            else:
                if type(evidence.get("predictions_raw_base64")) is not str:
                    raise ValueError("retained direct result custody differs")
                encoded = evidence["predictions_raw_base64"].encode("ascii")
                raw = base64.b64decode(encoded, validate=True)
            predictions = json.loads(raw)
        except (
            KeyError,
            OSError,
            TypeError,
            ValueError,
            UnicodeError,
            binascii.Error,
        ):
            raise ValueError("retained direct result custody differs") from None
        source = self._requests[view.task_id.value].recipe["source"]
        if view.task_id.value in self._task_image_bindings:
            image_binding = json.loads(self._task_image_bindings[view.task_id.value])
            if source["kind"] == "graph":
                if (
                    image_binding[0] != "GRAPH_PARENT"
                    or evidence.get("schema")
                    not in (
                        "carbon.direct-private-attempt.graph.v1",
                        "carbon.direct-private-attempt.graph.v2",
                    )
                    or any(
                        evidence.get(field) != image_binding[1]["image_id"]
                        for field in (
                            "image_id",
                            "parent_image_id",
                            "inference_image_id",
                        )
                    )
                    or evidence.get("submission_digest") != source["submission_digest"]
                    or "bundle_digest" in evidence
                    or "context_digest" in evidence
                ):
                    raise ValueError("retained direct worker image custody differs")
            elif (
                type(image_binding) is list
                and len(image_binding) == 2
                and image_binding[0] == "BUNDLE_OVERLAY"
            ):
                binding = image_binding[1]
                prep_receipt = evidence.get("prep_receipt")
                if (
                    type(binding) is not dict
                    or set(binding)
                    != {
                        "parent_image_id",
                        "bundle_ref",
                        "tree_digest",
                        "archive_digest",
                    }
                    or binding["bundle_ref"] != source["bundle_ref"]
                    or evidence.get("schema")
                    != "carbon.direct-private-attempt.overlay.v1"
                    or evidence.get("image_id") != binding["parent_image_id"]
                    or evidence.get("parent_image_id") != binding["parent_image_id"]
                    or evidence.get("inference_image_id")
                    != self.inference_image.image_id
                    or evidence.get("bundle_digest")
                    != binding["bundle_ref"]["bundle_digest"]
                    or evidence.get("overlay_tree_digest") != binding["tree_digest"]
                    or evidence.get("overlay_archive_digest")
                    != binding["archive_digest"]
                    or type(prep_receipt) is not dict
                    or prep_receipt.get("bundle_ref") != binding["bundle_ref"]
                    or prep_receipt.get("parent_image_id") != binding["parent_image_id"]
                    or prep_receipt.get("tree_digest") != binding["tree_digest"]
                    or prep_receipt.get("archive_sha256") != binding["archive_digest"]
                    or "context_digest" in evidence
                ):
                    raise ValueError("retained direct overlay custody differs")
            else:
                image_id, parent, bundle_ref, context_digest = image_binding
                if (
                    evidence.get("schema") != "carbon.direct-private-attempt.v3"
                    or evidence.get("image_id") != image_id
                    or evidence.get("parent_image_id") != parent["image_id"]
                    or evidence.get("inference_image_id")
                    != self.inference_image.image_id
                    or evidence.get("bundle_digest") != bundle_ref["bundle_digest"]
                    or evidence.get("context_digest") != context_digest
                ):
                    raise ValueError("retained direct worker image custody differs")
        receipt = view.terminal_receipt
        inference = evidence.get("inference_receipt")
        measured = view.task_id.value in self._measured_tasks
        if (
            not 0 < len(raw) <= 16 * 1024**2
            or (encoded is not None and base64.b64encode(raw) != encoded)
            or type(predictions) is not list
            or digest(raw) != receipt.predictions_digest
            or evidence.get("predictions_digest") != receipt.predictions_digest
            or evidence.get("state_digest") != receipt.state_digest
            or type(inference) is not dict
            # Graph and bundle alike grade one case at a time (v1).
            or inference.get("schema") != "carbon.development.bundle-inference.v1"
            or inference.get("recipe_digest") != view.immutable_bindings.recipe_digest
            or inference.get("state_digest") != receipt.state_digest
            or inference.get("predictions_digest") != receipt.predictions_digest
        ):
            raise ValueError("retained direct result custody differs")
        if measured:
            from .bundle_construction_worker import _per_call_ok
            from .construction_recipe import _pack_inputs_npz

            # The graded query runs one case at a time; the measurement belongs
            # to the separate batched cold query kept only for timing.
            timed = evidence.get("timed_receipt")
            if (
                type(timed) is not dict
                or timed.get("schema") != "carbon.development.bundle-inference.v2"
                or timed.get("recipe_digest") != inference.get("recipe_digest")
                or timed.get("state_digest") != receipt.state_digest
                or type(evidence.get("timed_operation")) is not str
                or re.fullmatch(r"operation-[0-9a-f]{64}", evidence["timed_operation"])
                is None
            ):
                raise ValueError("retained direct timed query differs")
            # A self-trust candidate's timed query runs the same trust split as its graded one (`trust_infer`): its
            # receipt also names the trust columns' digest and their count. Accepted only when the graded receipt names
            # the same count; the timed sigma is timing evidence only and is never kept or scored (walk 1, 28 Nov:
            # every trust candidate failed here as adapter_failure after a finished build).
            timed_keys = {
                "schema",
                "recipe_digest",
                "state_digest",
                "inputs_digest",
                "predictions_digest",
                "measurement",
            }
            if "trust_outputs" in timed or "sigma_digest" in timed:
                trust_k = timed.get("trust_outputs")
                if (
                    type(trust_k) is not int
                    or trust_k <= 0
                    or inference.get("trust_outputs") != trust_k
                    or type(timed.get("sigma_digest")) is not str
                    or re.fullmatch(r"sha256:[0-9a-f]{64}", timed["sigma_digest"])
                    is None
                ):
                    raise ValueError("retained direct timed query differs")
                timed_keys |= {"sigma_digest", "trust_outputs"}
            inference = timed
            measurement = inference.get("measurement")
            material = self.discovery._material
            import numpy as np

            from carbon.challenge_kit.interface_dtype import output_dtype

            # The program reports the canonical name ("float64"); registered
            # interfaces may spell the same dtype "<f8" (F08: "<f4").
            expected_dtype = str(np.dtype(output_dtype(material["interface_document"])))
            practice = material["practice_inputs"]
            is_ss = isinstance(practice, tuple)
            practice_len = len(practice[0]) if is_ss else len(practice)
            # The timed child runs the first `rows` practice rows when the
            # exported graph's declared batch is smaller than the practice query
            # (a static-batch graph refuses a larger one), so its receipt
            # describes that prefix of the practice inputs, bound exactly by the
            # prefix's digest. A full-size query is the `rows == len(practice)`
            # case. The derived timed program also reports `per_call_s`.
            shape = (
                measurement.get("input_shape") if type(measurement) is dict else None
            )
            if is_ss:
                rows = (
                    shape[0][0]
                    if type(shape) is list
                    and shape
                    and type(shape[0]) is list
                    and shape[0]
                    and type(shape[0][0]) is int
                    and 0 < shape[0][0] <= practice_len
                    else practice_len
                )
                prefix = (
                    type(practice)(*(a[:rows] for a in practice))
                    if hasattr(practice, "_fields")
                    else tuple(a[:rows] for a in practice)
                )
                expected_in_shape = [list(a.shape) for a in prefix]
                expected_in_dtype = str(prefix[0].dtype)
            else:
                rows = (
                    shape[0]
                    if type(shape) is list
                    and shape
                    and type(shape[0]) is int
                    and 0 < shape[0] <= practice_len
                    else practice_len
                )
                prefix = practice[:rows]
                expected_in_shape = list(prefix.shape)
                expected_in_dtype = str(prefix.dtype)
            fields = {
                "scope",
                "timing_s",
                "input_shape",
                "input_dtype",
                "output_shape",
                "output_dtype",
            }
            if (
                set(inference) != timed_keys
                or type(measurement) is not dict
                or not fields <= set(measurement) <= fields | {"per_call_s"}
                or not _per_call_ok(measurement.get("per_call_s"), rows)
                or measurement["scope"]
                != "COLD_SINGLE_WORKER_QUERY_INCLUDES_GRAPH_LOAD_AND_JAX_COMPILE"
                or inference["inputs_digest"] != digest(_pack_inputs_npz(prefix))
                or measurement["input_shape"] != expected_in_shape
                or measurement["input_dtype"] != expected_in_dtype
                or measurement["output_shape"]
                != [rows, *list(material["expected_output_shape"])[1:]]
                or measurement["output_dtype"] != expected_dtype
                or type(measurement["timing_s"]) is not dict
                or set(measurement["timing_s"])
                != {"preprocess", "inference", "postprocess", "export"}
                or any(
                    type(value) not in (int, float)
                    or not math.isfinite(value)
                    or value < 0
                    for value in measurement["timing_s"].values()
                )
                or math.fsum(measurement["timing_s"].values()) <= 0
            ):
                raise ValueError("retained direct measurement differs")
        elif "measurement" in inference or "timed_receipt" in evidence:
            raise ValueError("retained direct measurement without profile")
        evidence["predictions"] = predictions
        return evidence

    @classmethod
    def _reported_export_gap(cls, error, child_states):
        """Extract one fixed lowering operation name, never echo diagnostic text.

        This is advice about a public fixture's Carbon exporter, not an
        authority-bearing classification of participant code or evaluation.
        """
        if (
            not isinstance(error, WorkerFailure)
            or error.code is not WorkerCode.RUNTIME
            or child_states[0] != "FAILED_INFRA"
            or child_states[1] is not None
        ):
            return None
        generic = cls._EXPORT_OP.findall(error.private_diagnostic)
        static_index = cls._SCATTER_INDEX_OP.findall(error.private_diagnostic)
        if len(generic) + len(static_index) != 1:
            return None
        if static_index:
            return static_index[0].decode("ascii")
        return generic[0].decode("ascii")

    def _transition(
        self,
        view,
        state,
        *,
        receipt=None,
        cancellation=None,
        export_gap=None,
        build_refusal=None,
        refusal_detail=None,
        infra=None,
    ):
        from dataclasses import replace

        if state in (DirectTaskStateV3.FAILED_INFRA, DirectTaskStateV3.UNRESOLVED):
            # Every infrastructure failure and every task left UNRESOLVED
            # carries its stage, a closed reason code, where it was raised and
            # a sanitized tail (operator-only), or it is not recorded.
            if receipt is None or type(infra) is not dict:
                raise ValueError("infrastructure failure requires a diagnosis")
            infra_diagnosis_module.diagnosis(
                infra.get("failed_stage"),
                infra.get("reason_code"),
                infra.get("tail", ""),
                infra.get("child_states", ()),
            )
        elif infra is not None:
            raise ValueError("a diagnosis belongs to an infrastructure failure")

        now = max(time.time_ns() // 1000, view.updated_at_micros)
        updated = replace(
            view,
            state=state,
            revision=view.revision + 1,
            updated_at_micros=now,
            terminal_receipt=receipt,
        )
        failure_evidence = None
        if export_gap is not None:
            if state is not DirectTaskStateV3.FAILED_INFRA or receipt is None:
                raise ValueError(
                    "export gap requires a terminal infrastructure receipt"
                )
            failure_evidence = {
                "schema": "carbon.direct-public-construction-failure.v1",
                "task_id": view.task_id.value,
                "receipt_digest": digest(canonical_bytes(receipt)),
                "failed_stage": "BUILD_EXPORT",
                "reason_code": "REPORTED_CARBON_EXPORT_OPERATION_GAP",
                "diagnostic_provenance": "WORKER_DIAGNOSTIC_ADVISORY",
                "reported_operation": export_gap,
                "next_step": "CHECK_CARBON_ADAPTER_SUPPORT",
                "official_eligible": False,
            }
        if build_refusal is not None:
            if state is not DirectTaskStateV3.REFUSED or receipt is None:
                raise ValueError("build refusal requires a terminal refusal receipt")
            failure_evidence = {
                "schema": "carbon.direct-build-refusal.v1",
                "task_id": view.task_id.value,
                "receipt_digest": digest(canonical_bytes(receipt)),
                "outcome": build_refusal.outcome,
                "reason_code": build_refusal.code,
                "operation": build_refusal.at,
                "official_eligible": False,
            }
        if refusal_detail is not None:
            if (
                state is not DirectTaskStateV3.REFUSED
                or receipt is None
                or failure_evidence is not None
            ):
                raise ValueError("refusal detail requires a terminal refusal receipt")
            failure_evidence = {
                "schema": GRAPH_REFUSAL_SCHEMA,
                "task_id": view.task_id.value,
                "receipt_digest": digest(canonical_bytes(receipt)),
                "detail_code": refusal_detail,
            }
        self._save(
            self._requests[view.task_id.value],
            updated,
            cancellation,
            failure_evidence=failure_evidence,
            infra_diagnosis=(
                {
                    "schema": infra_diagnosis_module.SCHEMA,
                    "task_id": view.task_id.value,
                    "receipt_digest": digest(canonical_bytes(receipt)),
                    **infra_diagnosis_module.diagnosis(
                        infra["failed_stage"],
                        infra["reason_code"],
                        infra.get("tail", ""),
                        infra.get("child_states", ()),
                    ),
                    "raised_at": infra.get("raised_at", ""),
                    "traceback": infra.get("traceback", ""),
                    "official_eligible": False,
                }
                if infra is not None
                else None
            ),
        )
        return updated

    def _receipt(self, view, state, *, result=None, failure=None, refusal_code=None):
        return DirectTaskReceiptV3(
            view.task_id,
            state,
            view.immutable_bindings,
            result.build.state_digest if result is not None else None,
            result.inference.predictions_digest if result is not None else None,
            failure,
            refusal_code,
            max(time.time_ns() // 1000, view.updated_at_micros),
            self._LIMITATIONS,
        )

    def _children(self, task_id):
        from .bundle_construction_worker import direct_child_identity

        return tuple(
            direct_child_identity(task_id.value, phase)
            for phase in ("build", "inference")
        )

    def _all_children(self, task_id):
        from .bundle_construction_worker import direct_child_identity

        children = self._children(task_id)
        request = self._requests.get(task_id.value)
        retained = self._task_image_bindings.get(task_id.value)
        if request is not None and request.recipe["source"]["kind"] == "bundle":
            binding = json.loads(retained) if retained is not None else None
            if (
                type(binding) is list
                and len(binding) == 2
                and binding[0] in {"BUNDLE_SOURCE", "BUNDLE_OVERLAY"}
            ):
                return (*children, direct_child_identity(task_id.value, "prep"))
        return children

    def cancel_research_task(self, request):
        if type(request) is not DirectCancelTaskRequestV3:
            raise ResearchTaskProviderError(
                ResearchServiceErrorCode.REQUEST_TYPE_INVALID
            )
        with self._lock:
            view = self._views.get(request.task_id.value)
            if view is None or view.challenge_key != request.challenge_key:
                raise ResearchTaskProviderError(ResearchServiceErrorCode.TASK_NOT_FOUND)
            if view.state in (
                DirectTaskStateV3.SUCCEEDED,
                DirectTaskStateV3.REFUSED,
                DirectTaskStateV3.UNRESOLVED,
                DirectTaskStateV3.FAILED_INFRA,
                DirectTaskStateV3.CANCELLED,
            ):
                return DirectCancelTaskResultV3(view, CancellationDisposition.TOO_LATE)
            if view.state is DirectTaskStateV3.CANCEL_REQUESTED:
                if self._cancellations[view.task_id.value] != request.cancellation_id:
                    raise ResearchTaskProviderError(
                        ResearchServiceErrorCode.IDEMPOTENCY_CONFLICT
                    )
                for child in (
                    *self._all_children(view.task_id),
                    *self._probe_children(view.task_id),
                ):
                    request_cancel(self.ledger, owner=self.owner, identity=child)
                return DirectCancelTaskResultV3(
                    view, CancellationDisposition.ALREADY_ACCEPTED
                )
            if view.state is DirectTaskStateV3.QUEUED:
                receipt = self._receipt(view, DirectTaskStateV3.CANCELLED)
                view = self._transition(
                    view,
                    DirectTaskStateV3.CANCELLED,
                    receipt=receipt,
                    cancellation=request.cancellation_id,
                )
            else:
                view = self._transition(
                    view,
                    DirectTaskStateV3.CANCEL_REQUESTED,
                    cancellation=request.cancellation_id,
                )
                for child in (
                    *self._all_children(view.task_id),
                    *self._probe_children(view.task_id),
                ):
                    request_cancel(self.ledger, owner=self.owner, identity=child)
            return DirectCancelTaskResultV3(view, CancellationDisposition.ACCEPTED)

    def _adopt_on_restore(self, task_id):
        """Whether a RUNNING task a start finds is RESUMED instead of settled (owner, 20 Nov 2026: a restart must never
        cancel an in-flight build): exactly one of its ops is RESERVED and that op is adoptable
        (`research_carrier.register_adoptable`: a remote GPU build whose program still runs on its box), and every other
        op of it is SUCCEEDED or not started. It is then left RUNNING and listed for `resume_task`; anything else is
        settled as before."""
        from .research_carrier import register_adoptable

        reserved = []
        why = None
        for child in (*self._all_children(task_id), *self._probe_children(task_id)):
            state = self.ledger.operation_state(child, owner=self.owner)
            if state == "RESERVED":
                reserved.append(child)
            elif state not in (None, "SUCCEEDED"):
                why = "op_settled_" + str(state).lower()
        if why is None and len(reserved) != 1:
            why = "reserved_ops_" + str(min(len(reserved), 2))
        if why is None:
            why = register_adoptable(
                self.ledger, owner=self.owner, identity=reserved[0]
            )
        # one line per RUNNING task a start finds: resumed, or settled and why (live-ops: "the next stop proves it")
        _log_build(
            "build_adoption",
            task_id,
            decision="settle" if why else "resume",
            reason=why,
        )
        if why is not None:
            return False
        self.__dict__.setdefault("_resumable", set()).add(task_id.value)
        return True

    def resumable(self, task_id):
        """Whether ``task_id`` waits to be resumed (`_adopt_on_restore`); read only."""
        return task_id.value in self.__dict__.get("_resumable", ())

    def resume_task(self, task_id):
        """Run again a task this start left RUNNING for adoption (`_adopt_on_restore`), as `run_queued_task` runs a
        QUEUED one: every op it finished replays its recorded result, and its adopted op follows its running program
        (`research_carrier._run_adopted`) instead of launching one. One journal line when it ends (``build_resumed``:
        the task's state, and the failure's type when it raised)."""
        failure = None
        try:
            return self.run_queued_task(task_id, resume=True)
        except BaseException as error:
            failure = type(error).__name__
            raise
        finally:
            with self._lock:
                view = self._views.get(task_id.value)
            state = getattr(getattr(view, "state", None), "value", None)
            _log_build("build_resumed", task_id, state=state, failure=failure)

    def _settle_reserved_children(self, task_id):
        """A resumed task that ends before its adopted op ran here: that op is settled as a restart settles one
        (`reconcile_worker`: its container removed, Carbon's), and never adopted again.
        """
        from .research_carrier import forget_adoption, reconcile_worker

        for child in (*self._all_children(task_id), *self._probe_children(task_id)):
            forget_adoption(self.ledger, child)
            if self.ledger.operation_state(child, owner=self.owner) == "RESERVED":
                reconcile_worker(self.ledger, owner=self.owner, identity=child)

    def _reconcile_interrupted(self):
        from .research_carrier import reconcile_worker

        for view in tuple(self._views.values()):
            if view.state not in (
                DirectTaskStateV3.RUNNING,
                DirectTaskStateV3.CANCEL_REQUESTED,
            ):
                continue
            if view.state is DirectTaskStateV3.RUNNING and self._adopt_on_restore(
                view.task_id
            ):
                # its remote build's program ran on through the restart: resumed, never settled (`resume_task`)
                continue
            if view.state is DirectTaskStateV3.CANCEL_REQUESTED:
                for child in (
                    *self._all_children(view.task_id),
                    *self._probe_children(view.task_id),
                ):
                    request_cancel(self.ledger, owner=self.owner, identity=child)
            self._reconcile_probes(view.task_id)
            child_states = []
            for child in self._all_children(view.task_id):
                state = self.ledger.operation_state(child, owner=self.owner)
                if state == "RESERVED":
                    reconcile_worker(self.ledger, owner=self.owner, identity=child)
                    state = self.ledger.operation_state(child, owner=self.owner)
                if state not in (
                    None,
                    "SUCCEEDED",
                    "FAILED_INFRA",
                    "FAILED_MINER",
                    "CANCELLED",
                ):
                    raise ValueError("direct child cleanup status unresolved")
                child_states.append(state)
            state = (
                DirectTaskStateV3.CANCELLED
                if view.state is DirectTaskStateV3.CANCEL_REQUESTED
                else (
                    DirectTaskStateV3.REFUSED
                    if "FAILED_MINER" in child_states
                    and "FAILED_INFRA" not in child_states
                    else DirectTaskStateV3.FAILED_INFRA
                )
            )
            receipt = self._receipt(
                view,
                state,
                failure=(
                    (
                        InfrastructureFailureClass.INTERNAL
                        if "FAILED_INFRA" in child_states
                        else InfrastructureFailureClass.WORKER_LOST
                    )
                    if state is DirectTaskStateV3.FAILED_INFRA
                    else None
                ),
                refusal_code=(
                    "candidate_program_failed"
                    if state is DirectTaskStateV3.REFUSED
                    else None
                ),
            )
            self._transition(
                view,
                state,
                receipt=receipt,
                infra=(
                    infra_diagnosis_module.diagnosis(
                        "restart_reconcile",
                        (
                            "child_infrastructure_failed"
                            if "FAILED_INFRA" in child_states
                            else "worker_lost"
                        ),
                        "",
                        child_states,
                    )
                    if state is DirectTaskStateV3.FAILED_INFRA
                    else None
                ),
            )

    def run_queued_task(self, task_id, *, resume=False):
        """Run one admitted task (``resume``: one a start left RUNNING, `resume_task`). An overlay it was given stays
        leased against cache eviction until the task ends, whatever the outcome."""
        try:
            return self._run_queued_task(task_id, resume=resume)
        finally:
            self._release_overlay(task_id.value)

    def _hold_overlay(self, task_value, image):
        from .library_environment_cache import VerifiedLibraryOverlay, hold

        if type(image) is VerifiedLibraryOverlay:
            hold(image)
            self._task_overlays[task_value] = image

    def _release_overlay(self, task_value):
        from .library_environment_cache import release

        overlay = self._task_overlays.pop(task_value, None)
        if overlay is not None:
            release(overlay)

    def _run_queued_task(self, task_id, resume=False):
        from .bundle_construction_worker import (
            CandidateBuildRefused,
            DirectReconstructionResult,
            _private_controls_digest,
            reconstruct_and_infer_public,
        )
        from .construction_recipe import ConstructionRecipe
        from .direct_graph_construction_worker import (
            BUILD_PROVENANCE as GRAPH_BUILD_PROVENANCE,
        )
        from .direct_graph_construction_worker import (
            INFERENCE_PROVENANCE as GRAPH_INFERENCE_PROVENANCE,
        )
        from .direct_graph_construction_worker import (
            GraphConstructionDecision,
            reconstruct_and_infer_graph_public,
        )
        from .library_bundles import LibraryBundleRef

        with self._lock:
            view = self._views.get(task_id.value)
            if view is None:
                raise ResearchTaskProviderError(ResearchServiceErrorCode.TASK_NOT_FOUND)
            resumable = self.__dict__.setdefault("_resumable", set())
            if resume:
                # a task a start resumes (`_adopt_on_restore`): RUNNING since before the restart, run again here once
                if (
                    view.state is not DirectTaskStateV3.RUNNING
                    or task_id.value not in resumable
                ):
                    raise ResearchTaskProviderError(
                        ResearchServiceErrorCode.INVALID_TASK_TRANSITION
                    )
                resumable.discard(task_id.value)
            elif view.state is not DirectTaskStateV3.QUEUED:
                raise ResearchTaskProviderError(
                    ResearchServiceErrorCode.INVALID_TASK_TRANSITION
                )
            request = self._requests[task_id.value]
            try:
                recipe = ConstructionRecipe.from_dict(request.recipe)
                source_kind = recipe.to_dict()["source"]["kind"]
                # The graph is graded on the receiver's inference image; a GPU one has no CPU
                # lane for a graph, so it stays unserved. A GPU CONSTRUCTION parent alone is the
                # bundle runtimes' and leaves the graph route on the CPU image (or its own
                # GPU lane: `graph_gpu_image`).
                if source_kind == "graph" and self.inference_accelerator is not None:
                    raise ValueError("direct graph GPU construction is unavailable")
                retained_image = self._task_image_bindings.get(task_id.value)
                retained_binding = (
                    json.loads(retained_image) if retained_image is not None else None
                )
                staged_source = (
                    type(retained_binding) is list
                    and len(retained_binding) == 2
                    and retained_binding[0] == "BUNDLE_SOURCE"
                    and source_kind == "bundle"
                    and self.image_resolver is not None
                    and callable(getattr(self.image_resolver, "inspect_source", None))
                    and callable(
                        getattr(self.image_resolver, "provision_admitted", None)
                    )
                )
                image = None if staged_source else self._resolved_image(request)
                source_envelope = (
                    self._source_envelope(task_id.value, recipe)
                    if source_kind == "graph"
                    else None
                )
                expected_binding = (
                    self._inspected_source_binding(request)
                    if staged_source
                    else self._image_binding(image)
                )
                if task_id.value in self._task_image_bindings and (
                    expected_binding != self._task_image_bindings[task_id.value]
                ):
                    admitted = self._task_image_bindings[task_id.value]
                    if not self._migrated_graph_binding(admitted, expected_binding):
                        raise ValueError("admitted direct library image changed")
                    # a graph task queued under an EARLIER door of the declared migration chain: it builds on the
                    # door's CURRENT images (nothing was built under the old ones); the custody row moves once
                    with self._lock:
                        with self._db() as db:
                            moved = db.execute(
                                "UPDATE direct_task_images SET identity=? WHERE id=? AND identity=?",
                                (expected_binding, task_id.value, admitted),
                            )
                            if moved.rowcount != 1:
                                raise ValueError(
                                    "admitted direct library image changed"
                                )
                            # the admission binding is kept as history (write-once, one transaction with the move)
                            db.execute(
                                "CREATE TABLE IF NOT EXISTS direct_task_images_history("
                                "seq INTEGER PRIMARY KEY, id TEXT NOT NULL, identity TEXT NOT NULL, "
                                "replaced_ns INTEGER NOT NULL)"
                            )
                            db.execute(
                                "INSERT INTO direct_task_images_history(id, identity, replaced_ns) "
                                "VALUES(?,?,?)",
                                (task_id.value, admitted, time.time_ns()),
                            )
                        self._task_image_bindings[task_id.value] = expected_binding
            except (FileNotFoundError, ValueError, OSError, WorkerFailure):
                if resume:
                    # its adopted op never ran here: settled as a restart settles one, before the task ends
                    self._settle_reserved_children(task_id)
                receipt = self._receipt(
                    view,
                    DirectTaskStateV3.FAILED_INFRA,
                    failure=InfrastructureFailureClass.DEPENDENCY_UNAVAILABLE,
                )
                return self._transition(
                    view,
                    DirectTaskStateV3.FAILED_INFRA,
                    receipt=receipt,
                    infra=infra_diagnosis_module.diagnosis(
                        "dependency_check",
                        "dependency_unavailable",
                        infra_diagnosis_module.tail_for(sys.exc_info()[1]),
                        error=sys.exc_info()[1],
                    ),
                )
            if not resume:
                view = self._transition(view, DirectTaskStateV3.RUNNING)
        provisioning = False
        graph_gpu = None
        try:
            total_deadline_started = None
            overlay_prep = None
            if staged_source:
                provisioning = True
                total_deadline_started = time.monotonic()
                policy = self.discovery._material["construction_limits_document"][
                    "reconstruction_resource_policy"
                ]
                provisioned = self._provision_admitted_image(
                    request,
                    deadline=(
                        total_deadline_started
                        + policy["total_reconstruction_wall_seconds_max"]
                    ),
                )
                if type(provisioned) is tuple:
                    image, overlay_prep = provisioned
                else:
                    image = provisioned
                self._hold_overlay(task_id.value, image)
                actual_binding = self._image_binding(image)
                with self._lock:
                    with self._db() as db:
                        changed = db.execute(
                            "UPDATE direct_task_images SET identity=? "
                            "WHERE id=? AND identity=?",
                            (
                                actual_binding,
                                task_id.value,
                                expected_binding,
                            ),
                        )
                        if changed.rowcount != 1:
                            raise ValueError("admitted direct source custody changed")
                    self._task_image_bindings[task_id.value] = actual_binding
                    current = self._views[task_id.value]
                    if current.state is DirectTaskStateV3.CANCEL_REQUESTED:
                        return self._transition(
                            current,
                            DirectTaskStateV3.CANCELLED,
                            receipt=self._receipt(current, DirectTaskStateV3.CANCELLED),
                        )
                provisioning = False
            self._bindings(request)
            from carbon.challenge_kit import physical_material, version_registry
            from carbon.challenge_kit.interface_dtype import output_dtype

            material = self.discovery._material
            kit = material["construction_kit"]
            binding = {
                "challenge_id": kit["id"],
                "challenge_version": kit["version"],
                "train_digest": kit["train_digest"],
                "interface_digest": kit["interface_digest"],
                "construction_limits_digest": kit["construction_limits_digest"],
            }
            # A remote GPU build lane offered to this door's graph GPU builds (`remote_gpu_build`): the graph's GPU
            # build ops (the repeat probes and the build child) run on its machine; inference, timing and every CPU
            # build stay here. No lane: unchanged. A catalog bundle's GPU twin keeps this host's GPU: its device is
            # bound in the door as ``gpu_construction_device``, which no door migration may move yet.
            from contextlib import nullcontext

            from carbon.reconstruction import remote_gpu_build

            with (
                remote_gpu_build.offered_for(
                    # the door's Challenge key, as the receiver pinned its lane (`remote_gpu_build.pin`)
                    request.challenge_key.challenge_id,
                    request.challenge_key.version,
                    # a HOST-PRIVATE seed (the crown's averaging rebuilds) or a derived rebind never leaves the door
                    # until the owner rules it may (`offered_for` ``withhold``)
                    withhold=(
                        task_id.value in self._task_seeds
                        or task_id.value in self._origin_rebinds
                    ),
                    # only boxes admitted with the door's graph GPU image take its ops (`_Offer.serves`)
                    image_id=getattr(self.graph_gpu_image, "image_id", None),
                )
                if source_kind == "graph"
                else nullcontext()
            ):
                graph_gpu, graph_note, graph_cpu_ops = None, None, None
                # the build's wall stop is never the candidate's (`research_carrier.WALL_NEVER_COUNTS`): its version's own
                # owner rule (Motor 1.9, `task_wall_overrides.build_wall_never_counts`), or, below, a CPU build because
                # the door's GPU build lane has no box up (Lead NO-BOX-CPU-WALL-NEVER-COUNTS, review-b L7)
                from carbon.challenge_kit import task_wall_overrides

                wall_never_counts = task_wall_overrides.build_wall_never_counts(
                    request.challenge_key.challenge_id, request.challenge_key.version
                )
                if source_kind == "graph":
                    graph_gpu, graph_lane = self._graph_lane(source_envelope, image)
                    # a build the ledger already settled replays on the device it ran on (its request is that
                    # device's), whatever boxes are up now
                    settled_gpu = (
                        self._settled_build_on_gpu(task_id)
                        if remote_gpu_build.offered_lane() is not None
                        else None
                    )
                    if settled_gpu is False or (
                        settled_gpu is None
                        and graph_gpu is not None
                        and remote_gpu_build.no_machine()
                    ):
                        # a box pool with no box up now (all released, drained or down): this graph builds on the
                        # CPU, as with no lane, and writes no lane fields (Lead + owner, 17 Nov 2026); its wall stop is
                        # Carbon's, never the candidate's: the CPU ran it only because no box was up (review-b L7)
                        graph_gpu, graph_lane = None, {"image": image}
                        wall_never_counts = True
                    if graph_gpu is None and self.graph_gpu_image is not None:
                        from .graph_gpu_lane import OPS_NOTE, cpu_forced_ops

                        graph_cpu_ops = cpu_forced_ops(
                            source_envelope, self.graph_gpu_ops
                        )
                        if graph_cpu_ops is not None:
                            graph_note = OPS_NOTE
                    # OWNER (17 Nov 2026, to TE3): one GPU build per task on the lane - no per-task repeat check; only
                    # a box's first build is shadowed once (`_settle_first_build`). A GPU build that errors is Carbon's
                    # (FAILED_INFRA, `_gpu_build_failure_is_carbons`), never the candidate's.
                    from carbon.reconstruction.remote_lane import RemoteLaneDown

                    from . import research_carrier as carrier

                    wall_token = carrier.WALL_NEVER_COUNTS.set(wall_never_counts)
                    try:
                        result = reconstruct_and_infer_graph_public(
                            self.ledger,
                            owner=self.owner,
                            identity=task_id.value,
                            **graph_lane,
                            recipe=recipe,
                            challenge_binding=binding,
                            limits_document=material["construction_limits_document"],
                            source_envelope=source_envelope,
                            train=material["train"],
                            seed=self._seed_for(task_id.value),
                            inputs=material["practice_inputs"],
                            expected_output_shape=material["expected_output_shape"],
                            allowlist_bytes=material["allowlist_bytes"],
                            measure_query=task_id.value in self._measured_tasks,
                            adapter_id=self.discovery.graph_adapter_for(
                                request.challenge_key
                            ),
                        )
                    except (CandidateBuildRefused, MinerProgramFailure) as error:
                        # a device-independent miner outcome is the miner's only on a box already PROVEN: the first
                        # build on an unproven box is never compared, so its failure is Carbon's (FAILED_INFRA)
                        if (
                            graph_gpu is not None
                            and remote_gpu_build.first_build_box() is not None
                        ):
                            raise RemoteLaneDown(
                                b"remote_gpu_build_unproven_box_build_failed"
                            ) from error
                        if graph_gpu is not None and _evidence_rerun_due(error):
                            # owner GPU-FAILURE-EVIDENCE-RERUN: ONE re-run on a healthy box decides whose it is
                            error.gpu_failure_repeated = self._gpu_evidence_rerun(
                                task_id,
                                request,
                                recipe,
                                binding,
                                source_envelope,
                                graph_lane.get("accelerator"),
                                error,
                            )
                        raise
                    finally:
                        carrier.WALL_NEVER_COUNTS.reset(wall_token)
                    if (
                        graph_gpu is not None
                        and type(result) is not DirectReconstructionResult
                        and remote_gpu_build.first_build_box() is not None
                    ):
                        # a graph decision after a build on an unproven box: the same (never charged)
                        raise RemoteLaneDown(b"remote_gpu_build_unproven_box_decision")
                    # a GPU build box's FIRST real build proves the box (shadowed on a proven box, Validator-2 (e))
                    if (
                        graph_gpu is not None
                        and type(result) is DirectReconstructionResult
                    ):
                        self._settle_first_build(
                            task_id,
                            request,
                            recipe,
                            binding,
                            source_envelope,
                            graph_lane.get("accelerator"),
                            result.build.state_digest,
                        )
                else:
                    bundle_accelerator = self._build_accelerator_for(
                        LibraryBundleRef.from_dict(
                            request.recipe["source"]["bundle_ref"]
                        )
                    )
                    result = reconstruct_and_infer_public(
                        self.ledger,
                        owner=self.owner,
                        identity=task_id.value,
                        image=image,
                        inference_image=self.inference_image,
                        construction_parent=self._parent_for(
                            LibraryBundleRef.from_dict(
                                request.recipe["source"]["bundle_ref"]
                            )
                        ),
                        recipe=recipe,
                        challenge_binding=binding,
                        limits_document=material["construction_limits_document"],
                        train=material["train"],
                        example=material["example"],
                        seed=self._seed_for(task_id.value),
                        inputs=material["practice_inputs"],
                        expected_output_shape=material["expected_output_shape"],
                        allowlist_bytes=material["allowlist_bytes"],
                        expected_output_dtype=(
                            output_dtype(material["interface_document"])
                            if (
                                kit["id"] == BATTERY_CHALLENGE
                                and version_registry.find(kit["id"], kit["version"])
                                is not None
                            )
                            # The synthetic Challenge's 1.3 (its own kit module).
                            or kit["version"] == "1.3"
                            or physical_material.is_registered(
                                kit["id"], kit["version"]
                            )
                            or task_id.value in self._measured_tasks
                            else None
                        ),
                        measure_query=task_id.value in self._measured_tasks,
                        total_deadline_started=total_deadline_started,
                        **(
                            {}
                            if bundle_accelerator is None
                            else {"accelerator": bundle_accelerator}
                        ),
                        **(
                            {}
                            if self.inference_accelerator is None
                            else {"inference_accelerator": self.inference_accelerator}
                        ),
                    )
            if (
                type(result) is not DirectReconstructionResult
                or result.execution_boundary != "C03_DOCKER"
                or result.policy_digest != request.construction_limits_digest
                or result.build.recipe_digest != view.immutable_bindings.recipe_digest
                or result.inference.recipe_digest
                != view.immutable_bindings.recipe_digest
                or result.build.state_digest != result.inference.state_digest
                or result.build_controls_digest is None
                or result.inference_controls_digest is None
                or not result.build.worker_operation
                or not result.inference.worker_operation
                or result.build.worker_operation == result.inference.worker_operation
            ):
                raise ValueError("direct C-03 two-phase evidence incomplete")
            # A replacement callback cannot yield success without both settled
            # real child operations and their retained effective controls.
            from .library_environment_cache import VerifiedLibraryOverlay
            from .research_carrier import (
                LIBRARY_BUILD_PROVENANCE,
                LIBRARY_OVERLAY_BUILD_PROVENANCE,
                LIBRARY_PREP_PROVENANCE,
            )

            overlay_run = type(image) is VerifiedLibraryOverlay

            build_provenance, inference_provenance = (
                (GRAPH_BUILD_PROVENANCE, GRAPH_INFERENCE_PROVENANCE)
                if source_kind == "graph"
                else (
                    (
                        LIBRARY_OVERLAY_BUILD_PROVENANCE
                        if overlay_run
                        else LIBRARY_BUILD_PROVENANCE
                    ),
                    "DIRECT_BUNDLE_PUBLIC_INFERENCE",
                )
            )

            controls = (
                _private_controls_digest(
                    self.ledger,
                    owner=self.owner,
                    identity=self._children(task_id)[0],
                    operation=result.build.worker_operation,
                    provenance=build_provenance,
                ),
                _private_controls_digest(
                    self.ledger,
                    owner=self.owner,
                    identity=self._children(task_id)[1],
                    operation=result.inference.worker_operation,
                    provenance=inference_provenance,
                ),
            )
            if controls != (
                result.build_controls_digest,
                result.inference_controls_digest,
            ):
                raise ValueError("direct worker controls changed")
            if result.timed is not None:
                from .bundle_construction_worker import direct_child_identity

                timed_controls = _private_controls_digest(
                    self.ledger,
                    owner=self.owner,
                    identity=direct_child_identity(task_id.value, "timed"),
                    operation=result.timed.worker_operation,
                    provenance=inference_provenance,
                )
                if (
                    result.timed_controls_digest is None
                    or timed_controls != result.timed_controls_digest
                ):
                    raise ValueError("direct timed controls changed")
            if overlay_run:
                if overlay_prep is None or overlay_prep.controls_digest is None:
                    raise ValueError("direct overlay preparation evidence unavailable")
                prep_controls = _private_controls_digest(
                    self.ledger,
                    owner=self.owner,
                    identity=self._all_children(task_id)[2],
                    operation=overlay_prep.worker_operation,
                    provenance=LIBRARY_PREP_PROVENANCE,
                )
                if prep_controls != overlay_prep.controls_digest:
                    raise ValueError("direct overlay preparation controls changed")
            snapshot = (
                self.ledger.root
                / result.inference.worker_operation
                / "snapshot"
                / "predictions.json"
            )
            from .data import raw_exists, raw_size, read_raw

            # raw, or held compressed on the door (`data.compress_raw`): the RAW bytes either way, checked
            if not raw_exists(snapshot) or not 0 < raw_size(snapshot) <= 16 * 1024**2:
                raise ValueError("direct prediction snapshot unavailable")
            predictions_raw = read_raw(snapshot, max_bytes=16 * 1024**2)
            if (
                digest(predictions_raw) != result.inference.predictions_digest
                or json.loads(predictions_raw) != result.inference.predictions
            ):
                raise ValueError("direct prediction snapshot changed")
            private = {
                "schema": (
                    # v2: the graded predictions are NOT written again (as base64) into this row and the retained
                    # worker-evidence.json; they are the inference op's snapshot predictions.json, bound by
                    # predictions_digest (owner rule #13; V2 20 Nov 2026 H2). Bundles keep their schemas.
                    "carbon.direct-private-attempt.graph.v2"
                    if source_kind == "graph"
                    else (
                        "carbon.direct-private-attempt.overlay.v1"
                        if overlay_run
                        else "carbon.direct-private-attempt.v3"
                    )
                ),
                "image_id": (image.parent_image_id if overlay_run else image.image_id),
                "parent_image_id": (
                    image.image_id
                    if source_kind == "graph"
                    else (
                        image.parent_image_id if overlay_run else image.parent.image_id
                    )
                ),
                "inference_image_id": self.inference_image.image_id,
                "build_operation": result.build.worker_operation,
                "inference_operation": result.inference.worker_operation,
                "build_controls_digest": controls[0],
                "inference_controls_digest": controls[1],
                "state_digest": result.build.state_digest,
                "predictions_digest": result.inference.predictions_digest,
                "build_receipt": result.build.receipt,
                "inference_receipt": result.inference.receipt,
            }
            if source_kind != "graph":
                private["predictions_raw_base64"] = base64.b64encode(
                    predictions_raw
                ).decode("ascii")
            if result.timed is not None:
                private["timed_operation"] = result.timed.worker_operation
                private["timed_receipt"] = result.timed.receipt
                if result.timed_controls_digest is not None:
                    private["timed_controls_digest"] = result.timed_controls_digest
            if source_kind == "bundle" and result.prediction_comparison is not None:
                private["prediction_comparison"] = result.prediction_comparison
            if source_kind == "graph":
                private["submission_digest"] = recipe.to_dict()["source"][
                    "submission_digest"
                ]
                if graph_gpu is not None:
                    # Said only when it happened: a CPU rebuild's evidence is what it was.
                    private["build_device"] = "GPU"
                    private["build_image_id"] = self.graph_gpu_image.image_id
                elif graph_note is not None:
                    private["build_device"] = "CPU"
                    private["gpu_lane_note"] = graph_note
                    if graph_cpu_ops is not None:
                        private["gpu_lane_ops"] = list(graph_cpu_ops)
            elif overlay_run:
                private.update(
                    {
                        "bundle_digest": image.bundle_ref.bundle_digest,
                        "overlay_tree_digest": image.tree_digest,
                        "overlay_archive_digest": image.archive_digest,
                        "prep_operation": overlay_prep.worker_operation,
                        "prep_controls_digest": overlay_prep.controls_digest,
                        "prep_receipt": overlay_prep.receipt,
                    }
                )
            else:
                private["bundle_digest"] = image.provisioned.bundle.bundle_digest
                private["context_digest"] = image.provisioned.context_digest
            with self._lock:
                view = self._views[task_id.value]
                if view.state is DirectTaskStateV3.CANCEL_REQUESTED:
                    receipt = self._receipt(view, DirectTaskStateV3.CANCELLED)
                    return self._transition(
                        view, DirectTaskStateV3.CANCELLED, receipt=receipt
                    )
                if view.state is not DirectTaskStateV3.RUNNING:
                    raise ValueError("direct task state changed")
                from dataclasses import replace

                completed = max(time.time_ns() // 1000, view.updated_at_micros)
                receipt = self._receipt(
                    view, DirectTaskStateV3.SUCCEEDED, result=result
                )
                succeeded = replace(
                    view,
                    state=DirectTaskStateV3.SUCCEEDED,
                    revision=view.revision + 1,
                    updated_at_micros=max(completed, receipt.completed_at_micros),
                    terminal_receipt=receipt,
                )
                with self._db() as db:
                    db.execute(
                        "INSERT INTO direct_evidence VALUES(?,?)",
                        (task_id.value, canonical(private)),
                    )
                    db.execute(
                        "UPDATE direct_tasks SET view=? WHERE id=?",
                        (canonical_bytes(succeeded), task_id.value),
                    )
                self._views[task_id.value] = succeeded
                return succeeded
        except Exception as exc:  # noqa: BLE001 - private worker details stay private.
            # A child can be RESERVED after an exception. Do not mark the
            # parent terminal until every claimed child has observed cleanup.
            from .research_carrier import reconcile_worker

            child_states = []
            self._reconcile_probes(task_id)
            for child in self._all_children(task_id):
                child_state = self.ledger.operation_state(child, owner=self.owner)
                if child_state == "RESERVED":
                    reconcile_worker(self.ledger, owner=self.owner, identity=child)
                    child_state = self.ledger.operation_state(child, owner=self.owner)
                if child_state not in (
                    None,
                    "SUCCEEDED",
                    "FAILED_INFRA",
                    "FAILED_MINER",
                    "CANCELLED",
                ):
                    raise ValueError("direct child cleanup remains unresolved")
                child_states.append(child_state)
            with self._lock:
                view = self._views[task_id.value]
                limit = _campaign_limit_code(exc)
                if limit is not None and view.state is not (
                    DirectTaskStateV3.CANCEL_REQUESTED
                ):
                    # The campaign's own limit refused the work before it ran:
                    # a refusal by its code, never an infrastructure failure
                    # (gate2b: a time-fit refusal read as a backend down).
                    receipt = self._receipt(
                        view, DirectTaskStateV3.REFUSED, refusal_code=limit
                    )
                    return self._transition(
                        view, DirectTaskStateV3.REFUSED, receipt=receipt
                    )
                graph_decision = (
                    exc
                    if source_kind == "graph"
                    and isinstance(exc, GraphConstructionDecision)
                    and child_states == ["SUCCEEDED", None]
                    else None
                )
                state = (
                    DirectTaskStateV3.CANCELLED
                    if view.state is DirectTaskStateV3.CANCEL_REQUESTED
                    else (
                        DirectTaskStateV3(graph_decision.state)
                        if graph_decision is not None
                        else (
                            DirectTaskStateV3.FAILED_INFRA
                            if provisioning
                            or "FAILED_INFRA" in child_states
                            or (
                                graph_gpu is not None
                                and _gpu_build_failure_is_carbons(exc)
                            )
                            or _failure_is_carbons(exc, child_states)
                            else (
                                DirectTaskStateV3.REFUSED
                                if isinstance(
                                    exc, (MinerProgramFailure, CandidateBuildRefused)
                                )
                                or "FAILED_MINER" in child_states
                                else DirectTaskStateV3.UNRESOLVED
                            )
                        )
                    )
                )
                receipt = self._receipt(
                    view,
                    state,
                    failure=(
                        InfrastructureFailureClass.INTERNAL
                        if state is DirectTaskStateV3.FAILED_INFRA
                        else None
                    ),
                    refusal_code=(
                        graph_decision.reason_code
                        if graph_decision is not None
                        and state
                        in (DirectTaskStateV3.REFUSED, DirectTaskStateV3.UNRESOLVED)
                        else (
                            (
                                (
                                    "carbon_capability_gap"
                                    if exc.outcome == "CARBON_CAPABILITY_GAP"
                                    else "candidate_build_refused"
                                )
                                if isinstance(exc, CandidateBuildRefused)
                                else "candidate_program_failed"
                            )
                            if state is DirectTaskStateV3.REFUSED
                            else (
                                "unresolved_execution"
                                if state is DirectTaskStateV3.UNRESOLVED
                                else None
                            )
                        )
                    ),
                )
                if state is DirectTaskStateV3.UNRESOLVED:
                    _log_unresolved(exc, child_states)
                return self._transition(
                    view,
                    state,
                    receipt=receipt,
                    infra=(
                        infra_diagnosis_module.diagnosis(
                            infra_diagnosis_module.stage_of(child_states, provisioning),
                            (
                                "graph_decision"
                                if graph_decision is not None
                                else infra_diagnosis_module.reason_for(exc)
                            ),
                            (
                                infra_diagnosis_module.sanitize_tail(
                                    graph_decision.reason_code
                                )
                                if graph_decision is not None
                                else infra_diagnosis_module.tail_for(exc)
                            ),
                            child_states,
                            error=exc,
                        )
                        if state
                        in (
                            DirectTaskStateV3.FAILED_INFRA,
                            DirectTaskStateV3.UNRESOLVED,
                        )
                        else None
                    ),
                    export_gap=(
                        self._reported_export_gap(exc, child_states)
                        if state is DirectTaskStateV3.FAILED_INFRA
                        else None
                    ),
                    build_refusal=(
                        exc
                        if isinstance(exc, CandidateBuildRefused)
                        and state is DirectTaskStateV3.REFUSED
                        else None
                    ),
                    refusal_detail=(
                        closed_refusal_detail(graph_decision.detail_code)
                        if graph_decision is not None
                        and state is DirectTaskStateV3.REFUSED
                        else None
                    ),
                )

    def private_infra_diagnosis(self, task_id):
        """Trusted inspection only: the stage, closed reason code and sanitized
        tail of a FAILED_INFRA task, or None. The public service never returns
        this record."""
        view = self._views.get(task_id.value)
        if (
            view is None
            or view.state
            not in (DirectTaskStateV3.FAILED_INFRA, DirectTaskStateV3.UNRESOLVED)
            or view.terminal_receipt is None
        ):
            return None
        with self._db() as db:
            row = db.execute(
                "SELECT body FROM direct_infra_diagnosis WHERE id=?",
                (task_id.value,),
            ).fetchone()
        if row is None:
            return None  # a failure recorded before diagnoses existed
        record = json.loads(row[0])
        if (
            type(record) is not dict
            or record.get("schema") != infra_diagnosis_module.SCHEMA
            or record.get("task_id") != task_id.value
            or record.get("receipt_digest")
            != digest(canonical_bytes(view.terminal_receipt))
        ):
            raise ValueError("retained infrastructure diagnosis custody differs")
        return record

    def private_refusal(self, task_id):
        """The classified build refusal of a REFUSED task (outcome, code, operation),
        or None: the record Launchpad's op list reads for capability gaps."""
        view = self._views.get(task_id.value)
        if (
            view is None
            or view.state is not DirectTaskStateV3.REFUSED
            or view.terminal_receipt is None
        ):
            return None
        with self._db() as db:
            row = db.execute(
                "SELECT body FROM direct_evidence WHERE id=?", (task_id.value,)
            ).fetchone()
        if row is None or len(row[0]) > 4096:
            return None
        record = json.loads(row[0])
        if type(record) is dict and record.get("schema") == GRAPH_REFUSAL_SCHEMA:
            return None  # a refused graph build's detail code (`refusal_detail`), never a classified bundle refusal
        if (
            type(record) is not dict
            or record.get("schema") != "carbon.direct-build-refusal.v1"
            or record.get("task_id") != task_id.value
            or record.get("receipt_digest")
            != digest(canonical_bytes(view.terminal_receipt))
        ):
            raise ValueError("retained build refusal custody differs")
        return record

    def refusal_detail(self, task_id):
        """The closed public detail code kept for a REFUSED graph build (owner G-LEAD-78, 24 Nov 2026), or None: a refusal
        recorded before it, or one whose worker named no registered code."""
        view = self._views.get(task_id.value)
        if (
            view is None
            or view.state is not DirectTaskStateV3.REFUSED
            or view.terminal_receipt is None
        ):
            return None
        with self._db() as db:
            row = db.execute(
                "SELECT body FROM direct_evidence WHERE id=?", (task_id.value,)
            ).fetchone()
        if row is None or len(row[0]) > 4096:
            return None
        record = json.loads(row[0])
        if type(record) is not dict or record.get("schema") != GRAPH_REFUSAL_SCHEMA:
            return None  # another refusal's record (`private_refusal`)
        if (
            set(record) != {"schema", "task_id", "receipt_digest", "detail_code"}
            or record["task_id"] != task_id.value
            or record["receipt_digest"]
            != digest(canonical_bytes(view.terminal_receipt))
            or closed_refusal_detail(record["detail_code"]) is None
        ):
            raise ValueError("retained graph refusal custody differs")
        return record["detail_code"]

    def private_attempt(self, task_id):
        """Trusted inspection only; public service never returns this record."""
        view = self._views.get(task_id.value)
        if view is None or view.state is not DirectTaskStateV3.SUCCEEDED:
            return None
        return self._verified_success_evidence(view)


#: The most bytes one `read_file` returns, by the campaign's research tools
#: rule (`research_tools.frozen_tools_rule`; None is the historical rule).
#: Historical: 4 KiB as `content_base64`, exactly as before. Under v2
#: (LP-PROD-D): 8 KiB, returned once - as `content_utf8` when the bytes are
#: UTF-8 text no longer escaped than base64, otherwise as `content_base64`
#: (`read_file_content`). Whatever a read returns stays in the agent's
#: context for the rest of its epoch, and a request is admitted only within
#: max_input_tokens less a reserve (61440 at the default selection). 8 KiB is
#: the most whose worst case - 16 KiB of escaped text, carried in the
#: history as a JSON string - still fits beside the battery agent's first
#: request (about 34 KB) as its first tool result; 12 KiB does not. A test
#: checks that fit against the real request (test_lp_prod_research_tools).
READ_FILE_MAX_BYTES = {None: 4096, "carbon.autoresearch.research-tools.v2": 8192}
#: The notebook kinds a miner (or their agent) may write.
NOTEBOOK_KINDS = ("hypothesis", "decision", "notebook")
#: The actions that run the miner's own program in the miner lane.
RUN_ACTIONS = frozenset({"run_python", "run_julia"})
#: The bound on a run's prospective hypothesis and expected effect.
RUN_TEXT = 2048


def reserved_stage_names(action):
    """The names the carrier stages itself for `action`, which a run's own
    files may not take: every run's `program.py` (the carrier refuses it in
    any stage) and, for run_julia, its program `program.jl` too."""
    return frozenset(
        {"program.py", "program.jl"} if action == "run_julia" else {"program.py"}
    )


def read_file_limit(executor):
    """The most bytes one `read_file` returns for this executor's campaign:
    the limit its frozen research tools rule sets (`READ_FILE_MAX_BYTES`)."""
    from .research_tools import campaign_tools_rule

    return READ_FILE_MAX_BYTES[campaign_tools_rule(getattr(executor, "ledger", None))]


def read_file_content(chunk, rule):
    """One read's bytes as its result carries them, by research tools rule.

    The historical rule returns `content_base64` alone, as it always has. v2
    returns the bytes once, never both encodings: `content_utf8` when they
    decode as UTF-8 and their JSON-escaped text is no longer than their
    base64 (ordinary text always is), otherwise `content_base64`; the other
    is null. Text full of control or non-ASCII characters escapes to up to
    six bytes per byte, so it comes back as base64 rather than cost the
    model's context several times its size.
    """
    encoded = base64.b64encode(chunk).decode("ascii")
    if rule is None:
        return {"content_base64": encoded}
    try:
        text = chunk.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    if text is not None and len(canonical(text)) - 2 > len(encoded):
        text = None
    return {
        "content_utf8": text,
        "content_base64": encoded if text is None else None,
    }


class WorkspaceRequestRefused(ValueError):
    """A workspace request whose values Carbon refuses: the requester's to fix.

    `code` is a closed correction code (`research_tools.TASK_CORRECTIONS`),
    `field` the registered field it is about, and `choices` the Carbon-written
    values the correction may list (material names, environments). The text
    is the historical message, so a caller that only knew ValueError reads
    what it always read. It is never an infrastructure failure: before
    dispatch it becomes REJECTED_BEFORE_DISPATCH, and at execution the task
    completes reporting REQUEST_REFUSED, with nothing run and no trial slot
    charged.
    """

    def __init__(self, code, field, message, choices=()):
        super().__init__(message)
        self.code, self.field, self.choices = code, field, tuple(choices)


#: Battery's published scaffold as a ready direct recipe
#: (`carbon.battery.research.BatteryPublicMaterial`, Validator option A).
SCAFFOLD_RECIPE = "scaffold_recipe"
#: Motor 1.2's backbone catalog and construction kit
#: (`carbon.motor.research.MotorCatalogMaterial`).
CATALOG_MATERIALS = ("catalog", "construction_kit")
#: How a catalog version's scaffold_recipe reads (`ready_recipes`).
READY_RECIPES_USE = (
    "One recipe per source kind this version takes. Practise one as "
    "strategy_json (kind=practice), as it is or edited. catalog: one of "
    "Carbon's tested backbones, ready to run; its settings go in "
    "procedure.configuration and procedure.train_use, each from the entry's "
    "own list (public_material catalog). graph: a template for your own "
    "graph - stage it in your workspace and put its submission_digest in "
    "source; procedure.configuration.training left empty keeps every "
    "registered default."
)


def ready_recipes(challenge_id, version, builders):
    """A catalog version's scaffold_recipe document (M1 G5b): for each source
    kind the version takes (`research_service.recipe_source_kinds`), the
    ready recipe or template `builders[kind]()` returns. A kind it takes
    with no builder here is listed with null, never left out; none taken
    (an empty catalog and no graph adapter) says so."""
    from carbon import research

    from .research_service import recipe_source_kinds

    kinds = recipe_source_kinds(research.ChallengeKey(challenge_id, version))
    if "graph" in kinds and "graph" not in builders:
        # Every graph-served version's template, one builder for all
        # (`graph_adapters.graph_recipe`), with the v2 configuration example.
        from . import graph_adapters

        builders = {
            **builders,
            "graph": lambda: graph_adapters.graph_recipe(
                challenge_id,
                version,
                configuration=graph_adapters.configuration_example(
                    challenge_id, version
                ),
            ),
        }
    return {
        "schema": "carbon.ready-recipes.v1",
        "challenge": {"id": challenge_id, "version": version},
        "source_kinds": list(kinds),
        "recipes": {
            kind: builders[kind]() if kind in builders else None for kind in kinds
        },
        "use": (
            READY_RECIPES_USE
            if kinds
            else "This version takes no source kind yet: no backbone is tested "
            "for it and no graph adapter is registered, so nothing can be "
            "practised."
        ),
    }


#: The material names every bound material service serves.
PUBLIC_MATERIALS = (
    "objective",
    "capabilities",
    "training_data",
    "practice_data",
    "reference_method",
)


def every_public_material_name():
    """Every name `public_material_names` can return, for any material
    service: the closed list a `public_material_unknown` correction lists
    from (`research_tools.correction_choices`)."""
    from .advection_research import MATERIAL as ADVECTION_MATERIAL
    from .julia_envelope import MATERIAL as ENVELOPE
    from .julia_research import MATERIAL

    return (
        *PUBLIC_MATERIALS,
        MATERIAL,
        ADVECTION_MATERIAL,
        ENVELOPE,
        SCAFFOLD_RECIPE,
        *CATALOG_MATERIALS,
    )


def public_material_names(public_material):
    """The material names the bound material service serves, in order.

    The bound material service owns the allowlist. No arbitrary path, case
    coordinate, URL, evaluator query or hidden-role selector.
    """
    from .advection_research import MATERIAL as ADVECTION_MATERIAL
    from .advection_research import PublicAdvectionMaterial
    from .julia_envelope import MATERIAL as ENVELOPE
    from .julia_envelope import JuliaEnvelopeMaterial
    from .julia_research import MATERIAL, JuliaPublicMaterial

    names = list(PUBLIC_MATERIALS)
    if type(public_material) is JuliaPublicMaterial:
        names.append(MATERIAL)
    if type(public_material) is PublicAdvectionMaterial:
        names.append(ADVECTION_MATERIAL)
    if type(public_material) is JuliaEnvelopeMaterial:
        names += [MATERIAL, ENVELOPE]
    # A material service's own declared names, inside the closed list: the
    # names its discovery document lists are the names its door accepts
    # (BUG GRAPHITE_SCAFFOLD_UNREACHABLE_20261020: Battery listed
    # scaffold_recipe and the door refused it).
    every = every_public_material_name()
    declared = getattr(type(public_material), "NAMES", ())
    names += [name for name in declared if type(name) is str and name in every]
    return tuple(dict.fromkeys(names))


def _refuse(code, field, message, choices=()):
    raise WorkspaceRequestRefused(code, field, message, choices)


def _workspace_name(value, field):
    from .research_workspace import is_workspace_name

    if not is_workspace_name(value):
        _refuse(
            "workspace_name_invalid",
            field,
            "workspace names are bounded flat identifiers, never paths",
        )


def _decoded(text):
    try:
        return base64.b64decode(text, validate=True)
    except (ValueError, TypeError):
        return None


def check_workspace_request(executor, action, args, *, state=True):
    """Refuse a workspace request's values before anything acts on them.

    Raises `WorkspaceRequestRefused` naming the first problem: its closed code,
    its registered field and the fix. One function for both callers - the
    request path before dispatch and the executor before it acts - so what is
    refused before dispatch is refused by the rule execution would apply.

    `state=False` skips the checks that read the workspace or the budget (a
    file exists, a write's expected digest, a compute-time budget): the
    request path does so when a task for this operation id already exists,
    so resending a started request returns that task rather than a refusal
    of a request that already ran. Checks only; nothing is written.
    """
    expected, optional = workspace_fields(action)
    if not expected <= set(args):
        missing = sorted(expected - set(args))
        _refuse(
            "workspace_field_missing",
            "arguments_json." + missing[0],
            "workspace fields differ from registered action",
        )
    if not set(args) <= expected | optional:
        _refuse(
            "workspace_field_unexpected",
            "arguments_json",
            "workspace fields differ from registered action",
        )
    workspace = getattr(executor, "workspace", None)
    if action == "public_material":
        names = public_material_names(executor.public_material)
        if args["name"] not in names:
            _refuse(
                "public_material_unknown",
                "arguments_json.name",
                "public material unavailable",
                names,
            )
    elif action == "read_file":
        _workspace_name(args["name"], "arguments_json.name")
        limit = read_file_limit(executor)
        for name, low, high in (
            ("offset", 0, None),
            ("count", 1, limit),
        ):
            value = args[name]
            if (
                type(value) is not int
                or value < low
                or (high is not None and value > high)
            ):
                _refuse(
                    "read_file_range",
                    "arguments_json." + name,
                    "bounded byte range required",
                    (str(limit),),
                )
        if state and workspace.current_digest(args["name"]) is None:
            _refuse(
                "workspace_file_missing",
                "arguments_json.name",
                "workspace artifact unavailable",
            )
    elif action == "write_file":
        _workspace_name(args["name"], "arguments_json.name")
        body = (
            _decoded(args["content_base64"])
            if type(args["content_base64"]) is str
            else None
        )
        if body is None:
            _refuse(
                "write_file_content_invalid",
                "arguments_json.content_base64",
                "base64 file content required",
            )
        expected_digest = args["expected_digest"]
        if expected_digest is not None and type(expected_digest) is not str:
            _refuse(
                "write_file_expected_digest_conflict",
                "arguments_json.expected_digest",
                "workspace compare-and-swap conflict",
            )
        if state:
            current = workspace.current_digest(args["name"])
            # Writing the bytes a file already holds succeeds whatever the
            # guard says, exactly as the workspace's own write does.
            if current != digest(body) and current != expected_digest:
                _refuse(
                    "write_file_expected_digest_conflict",
                    "arguments_json.expected_digest",
                    "workspace compare-and-swap conflict",
                )
    elif action == "notebook":
        if args["kind"] not in NOTEBOOK_KINDS:
            _refuse(
                "notebook_kind_unknown",
                "arguments_json.kind",
                "miner notebook kind unavailable",
                NOTEBOOK_KINDS,
            )
        from .miner_guidance import is_reserved

        if is_reserved(args["body"]):
            # Only the miner's own page writes a miner message (RSURF-D13).
            _refuse(
                "notebook_body_reserved",
                "arguments_json.body",
                "miner message schema is reserved",
            )
    elif action == "capability_request":
        from .research_workspace import capability_request_refusal

        refused = capability_request_refusal(
            args["request"], getattr(executor, "challenge", None)
        )
        if refused is not None:
            _refuse(*refused)
    elif action == "check_design":
        from .design_check import design_refusal

        refused = design_refusal(args["design"])
        if refused is not None:
            _refuse(*refused)
    elif action in RUN_ACTIONS:
        _check_run(executor, action, args, workspace, state=state)


def _check_run(executor, action, args, workspace, *, state):
    """`check_workspace_request` for the miner's own program."""
    for name in ("hypothesis", "expected_effect"):
        value = args[name]
        if type(value) is not str or not 1 <= len(value) <= RUN_TEXT:
            _refuse(
                "run_hypothesis_required",
                "arguments_json." + name,
                "prospective hypothesis and expected effect required",
            )
    if type(args["source"]) is not str or not args["source"]:
        _refuse(
            "run_source_required", "arguments_json.source", "research source required"
        )
    files = args["files"]
    if (
        type(files) is not list
        or any(type(name) is not str for name in files)
        or len(files) != len(set(files))
    ):
        _refuse(
            "run_files_invalid",
            "arguments_json.files",
            "distinct workspace selection required",
        )
    reserved = reserved_stage_names(action)
    for name in files:
        _workspace_name(name, "arguments_json.files")
        if name in reserved:
            _refuse(
                "run_files_invalid",
                "arguments_json.files",
                "closed stage required",
                tuple(sorted(reserved)),
            )
    seconds = args.get("seconds")
    if seconds is not None and (type(seconds) is not int or seconds < 1):
        _refuse(
            "run_seconds_invalid",
            "arguments_json.seconds",
            "a positive wall allowance, or none",
        )
    if action == "run_julia":
        from .julia_analysis import DEFAULT_ENVIRONMENT, ENVIRONMENTS

        if args.get("environment", DEFAULT_ENVIRONMENT) not in ENVIRONMENTS:
            _refuse(
                "julia_environment_unknown",
                "arguments_json.environment",
                "environment must be one of: " + ", ".join(ENVIRONMENTS),
                ENVIRONMENTS,
            )
    from . import gpu_code_cell

    lane = getattr(executor, "gpu", None)
    code = gpu_code_cell.refusal(action, args, lane)
    if code is not None:
        # A device that cannot run (RSURF-D20); the two historical messages
        # are kept, every other is its code, as `gpu_code_cell.run` raises.
        _refuse(
            code,
            (
                "arguments_json.seconds"
                if code == "remote_gpu_seconds_required"
                else "arguments_json.device"
            ),
            {
                "device_choice_invalid": "device is cpu or gpu",
                "gpu_lane_not_configured": "this campaign has no GPU lane",
            }.get(code, code),
        )
    remote = args.get("device") == "gpu" and getattr(lane, "remote", None) is not None
    if remote and gpu_code_cell.WRAPPED in files:
        _refuse(
            "run_files_invalid",
            "arguments_json.files",
            gpu_code_cell.WRAPPED + " is the wrapper's own name",
            (gpu_code_cell.WRAPPED,),
        )
    if not state:
        return
    for name in files:
        if workspace.current_digest(name) is None:
            _refuse(
                "workspace_file_missing",
                "arguments_json.files",
                "workspace artifact unavailable",
            )
    if seconds is None and not remote:
        from .research_carrier import _has_time_budget

        if _has_time_budget(executor.ledger):
            # The miner's own budget still binds where they set one: a run
            # with no allowance could not be reserved against it.
            _refuse(
                "run_seconds_required",
                "arguments_json.seconds",
                "you set a compute-time budget; give this run a wall allowance",
            )


def refused_result(refused):
    """The task result for a workspace request refused at execution.

    The request path refuses these before dispatch; this is the same refusal
    for a request that reached the executor anyway (a raw protocol client, or
    a workspace that changed in between). Carbon examined the request and
    refused it: the task completes with this typed outcome, never as an
    infrastructure failure, and nothing ran or was charged.
    """
    from .research_tools import task_correction

    return {
        "outcome": "REQUEST_REFUSED",
        "correction_code": refused.code,
        "field": refused.field,
        "correction": task_correction(
            refused.code, refused.field, None, choices=refused.choices
        ),
        "nothing_ran": True,
        "trial_charged": False,
        "authority_granted": False,
    }


#: The outcome of a task the campaign's own ceiling refused
#: (RESEARCH-BUDGET-REFUSAL-TYPING-01), beside REQUEST_REFUSED and
#: MINER_PROGRAM_FAILED: Carbon examined the request and completed it with
#: this typed outcome. Results retained before it are read unchanged.
CEILING_OUTCOME = "MINER_CEILING_REACHED"


def ceiling_correction(record):
    """What the requester can do about a ceiling refusal, from its record.

    Registered text over Carbon-written values only: the dimension name, the
    campaign's own counts, and the launch field that sets the limit. A
    product campaign's budget is the miner's own, set at launch and frozen
    with the campaign; a development campaign's is its operator's.
    """
    dimension = record["dimension"]
    elapsed = dimension == "elapsed_seconds"
    field = "budget.elapsed_seconds" if elapsed else "budget.ceilings." + dimension
    counts = ", ".join(
        f"{name} {record[key]}"
        for key, name in (
            ("used", "used"),
            ("requested", "requested"),
            ("ceiling", "ceiling"),
        )
        if record[key] is not None
    )
    counts = f" ({counts})" if counts else ""
    tail = (
        " Nothing of the refused work was reserved."
        if record["refused_at"] == "reservation"
        else ""
    )
    if record["basis"] == "miner_launch_budget" and elapsed:
        # Time, in words: what this work needs and what is left (gate2b: a
        # practice that could not fit read to the agent as a backend down).
        left = (
            max(0, record["ceiling"] - record["used"])
            if record["ceiling"] is not None and record["used"] is not None
            else None
        )
        needs = (
            f"This needs {record['requested']} s"
            if record["requested"]
            else "Nothing more can start"
        )
        has = (
            f", and the campaign has {left} s left of the time limit you set "
            f"yourself ({record['ceiling']} s, {record['used']} s used)"
            if left is not None
            else " within the time limit you set yourself"
        )
        return (
            f"{needs}{has}. It is a time limit, not a failure: Carbon sets no "
            "time limit of its own. To go further, launch a new campaign with a "
            f"larger {field} (or leave it out for no time limit), or leave more "
            f"of the time for practice.{tail}"
        )
    if record["basis"] == "miner_launch_budget":
        return (
            f"This campaign reached a ceiling you set yourself: {dimension}"
            f"{counts}. It is your own budget, set at launch in {field}; Carbon "
            "sets no ceiling of its own on it. A launched campaign's budget is "
            f"frozen with it, so to go further launch a new campaign with a "
            f"larger {field}, or leave it out for no ceiling.{tail}"
        )
    return (
        f"This campaign reached its {dimension} ceiling{counts}, set by its "
        f"development budget when it was created.{tail}"
    )


#: The outcome of a catalog practice this host cannot run at all
#: (`gpu_practice.PracticeUnavailable`), beside REQUEST_REFUSED and the
#: campaign's ceiling.
PRACTICE_UNAVAILABLE_OUTCOME = "PRACTICE_UNAVAILABLE"


def practice_unavailable_result(error):
    """The task result for a catalog practice this host cannot run: its GPU
    build did not run, for the reason its code names, and the entry has no
    CPU build here. Nothing was scored; what to do is said in words."""
    from .catalog_gpu import FALLBACK_WORDS

    reason = FALLBACK_WORDS.get(error.code, "the entry's GPU build did not run")
    return {
        "outcome": PRACTICE_UNAVAILABLE_OUTCOME,
        "code": error.code,
        "correction": (
            "This practice could not run on this machine: "
            + reason
            + ". This catalog entry has no CPU build here to practise instead, "
            "so nothing was scored. Choose an entry with a CPU build, or fix "
            "the GPU cause and practise again."
        ),
        "nothing_scored": True,
        "authority_granted": False,
    }


def miner_failure_correction(failure):
    """What a candidate's own program failure means to the miner, in words: the
    limit it reached (with its value), that it is the recipe's and not an
    infrastructure problem, and that the attempt's reservation is used. Over
    Carbon-written values only (the closed limit kind, its number)."""
    limit = failure.result.get("limit")
    limit = limit if type(limit) is dict else {}
    kind = limit.get("kind")
    if kind == "memory":
        size = limit.get("bytes")
        has = (
            f" of the {size / 1024**3:g} GiB of memory"
            if type(size) is int and size > 0
            else " of the memory"
        )
        reached = (
            f"Your graph or recipe used all{has} the practice worker is given "
            "(for example one array or step asked for more than fits)."
        )
        fix = (
            "Make it use less memory (a smaller batch, width or intermediate "
            "tensor), then practise again."
        )
    elif kind == "wall":
        seconds = limit.get("seconds")
        has = (
            f" the {seconds} s" if type(seconds) is int and seconds > 0 else " the time"
        )
        reached = (
            f"Your graph or recipe ran past{has} the practice worker allows for "
            "this step."
        )
        fix = "Make it cheaper to run (fewer or lighter steps), then practise again."
    else:
        reached = "Your graph or recipe's own program failed while it ran."
        fix = "Fix the program and practise again."
    return (
        f"{reached} This is the recipe's own limit, not an infrastructure "
        "problem: the attempt's reservation is used (the trial counts) and "
        f"nothing was scored. {fix}"
    )


def miner_failure_result(failure):
    """The task result for a practice whose candidate program failed on its own
    account (a limit it reached, or its own error): typed, never an
    infrastructure failure."""
    result = failure.result
    limit = result.get("limit")
    return {
        "outcome": "MINER_PROGRAM_FAILED",
        "failure_code": result.get("failure_code"),
        "observation": result.get("observation"),
        **({"limit": limit} if type(limit) is dict else {}),
        "reservation_used": True,
        "nothing_scored": True,
        "correction": miner_failure_correction(failure),
        "authority_granted": False,
    }


def ceiling_result(refusal):
    """The task result for work the campaign's own ceiling refused.

    Never an infrastructure failure: the ledger refused against a limit the
    campaign froze (before it recorded the refused reservation, when
    `refused_at` is `reservation`). It names the
    dimension, the counts the ledger compared and whose limit it is, and says
    how to raise it. No hidden or official value, and no other owner's state:
    only this campaign's own budget and use."""
    record = refusal.record()
    return {
        "outcome": CEILING_OUTCOME,
        **record,
        "correction": ceiling_correction(record),
        "authority_granted": False,
    }


def workspace_fields(action):
    """The (required, optional) argument fields of one workspace action.

    The one table both the executor and the pre-dispatch check read, so a
    request refused for its fields before dispatch is refused by the same
    rule the executor would apply. Raises KeyError for an unknown action.
    """
    expected = {
        "public_material": {"name"},
        "inventory": set(),
        "read_file": {"name", "offset", "count"},
        "write_file": {"name", "content_base64", "expected_digest"},
        "notebook": {"kind", "body"},
        "capability_request": {"request"},
        "check_design": {"design"},
        "roadmap": set(),
        "run_python": {"source", "files", "hypothesis", "expected_effect"},
        "run_julia": {"source", "files", "hypothesis", "expected_effect"},
    }[action]
    # `environment` is run_julia's one optional field: which pinned package
    # environment to run in. For the miner's own scripts a wall allowance,
    # `seconds`, may be omitted for none at all. Every other field is
    # exactly required.
    optional = {"environment"} if action == "run_julia" else set()
    if action in {"run_python", "run_julia"}:
        # `device`: cpu (the default) or gpu, on the campaign's GPU lane
        # (RSURF-D20). Absent, a request means what it always has.
        optional = optional | {"seconds", "device"}
    return frozenset(expected), frozenset(optional)


def _arguments(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate workspace argument")
            result[key] = value
        return result

    value = json.loads(
        raw,
        object_pairs_hook=unique,
        parse_constant=lambda _: (_ for _ in ()).throw(
            ValueError("nonfinite workspace argument")
        ),
    )
    if type(value) is not dict or canonical(value).decode() != raw:
        raise ValueError("canonical closed workspace arguments required")
    return value


#: A Level 4 graph document a run exports under its OWN name: named by the sha256 of its bytes, as the graph reader
#: (`construction_recipe.graph_envelope_from_workspace`) looks it up.
_LEVEL4_DOC = re.compile(r"level4-doc-([0-9a-f]{64})\.json")


def _level4_export(relative, body, workspace):
    """The exact workspace name of a run's Level 4 graph file, or None (the run's prefixed name, as every export).

    Owner via the Lead, 15 Nov 2026 ("miners enabled, not limited"): a graph document larger than one ``write_file``
    call could reach a direct campaign's workspace by no route (a run's export is renamed ``<task>-<name>``, and a
    renamed document exceeds the 96-character name limit). So a run that lowers its model and writes
    ``level4-doc-<sha256>.json`` and ``level4-manifest.json`` to ../output has them exported under those exact names,
    within the largest Level 4 intake bounds (`level4.intake.CONTAINMENT_BOUNDS`; the recipe's own Challenge bounds
    still apply when it is frozen and staged):

    - a document only when its name IS the sha256 of its bytes (so it can never shadow anything);
    - the manifest only when it names documents and EVERY one of them is already in the workspace (`export` handles
      the manifest after the run's documents), so a run never replaces a usable manifest with one whose documents
      did not arrive. It then replaces the held manifest: the latest lowering run wins, as a later ``write_file`` of it
      would (a frozen candidate keeps its own envelope).
    """
    from carbon.level4 import intake, staging

    if relative == staging.WORKSPACE_MANIFEST:
        if len(body) > intake.CONTAINMENT_BOUNDS["manifest_bytes"]:
            return None
        try:
            names = json.loads(body).get("documents")
        except (ValueError, AttributeError):
            return None
        if type(names) is not dict or not names:
            return None
        for name in names.values():
            if type(name) is not str or not re.fullmatch(r"sha256:[0-9a-f]{64}", name):
                return None
            if (
                workspace.current_digest(staging.WORKSPACE_PREFIX + name[7:] + ".json")
                is None
            ):
                return None
        return relative
    match = _LEVEL4_DOC.fullmatch(relative)
    if (
        match is not None
        and len(body) <= intake.CONTAINMENT_BOUNDS["document_bytes"]
        and hashlib.sha256(body).hexdigest() == match.group(1)
    ):
        return relative
    return None


class PublicResearchExecutor:
    """Trusted owner-bound composition; it receives no wallet or API key."""

    def __init__(
        self,
        *,
        ledger,
        owner,
        image,
        public_material,
        practice,
        julia_image=None,
        cleanup_only=False,
        demand=None,
    ):
        self.ledger, self.owner, self.image = ledger, owner, image
        # This host's capability demand store, or None where it collects none.
        self.demand = demand
        self.workspace = ResearchWorkspace(ledger, owner)
        self.public_material, self.practice = public_material, practice
        self.julia_image = julia_image
        # The campaign's GPU lane for the code cell (RSURF-D20), set by its
        # composition from the frozen runtime; None runs every cell on CPU.
        self.gpu = None
        self.cleanup_only = cleanup_only
        if cleanup_only:
            ledger.retained_owner(owner)
        elif julia_image is not None:
            from .julia_analysis import authorize_julia

            authorize_julia(ledger, owner, julia_image)
        self.request_resolver = None
        with ledger.db() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS research_results(owner TEXT NOT NULL,task TEXT NOT NULL,body BLOB NOT NULL,digest TEXT NOT NULL,PRIMARY KEY(owner,task))"
            )

    #: The Challenge this executor serves, by registry token: its registry
    #: answers capability requests, the roadmap and demand. Burgers' unless
    #: the composition says otherwise (battery's sets its own), as before
    #: Challenges were threaded through.
    challenge = None

    def _workspace_action(self, spec, identity):
        args = _arguments(spec.arguments_json)
        # The one value check the request path also reads before dispatch.
        check_workspace_request(self, spec.action, args)
        if spec.action == "public_material":
            result = self.public_material(args["name"], self.workspace)
            from .gpu_research import PublicGPUPractice

            if type(self.practice) is PublicGPUPractice:
                result = self.practice.projection(args["name"], result, self.workspace)
            return result
        if spec.action == "inventory":
            return {"files": self.workspace.inventory()}
        if spec.action == "read_file":
            return self._read_file(args)
        if spec.action == "write_file":
            from .research_workspace import WorkspaceConflict

            try:
                fingerprint = self.workspace.put(
                    args["name"],
                    base64.b64decode(args["content_base64"], validate=True),
                    expected_digest=args["expected_digest"],
                )
            except WorkspaceConflict:
                # Changed since the check, by another write: the same refusal.
                _refuse(
                    "write_file_expected_digest_conflict",
                    "arguments_json.expected_digest",
                    "workspace compare-and-swap conflict",
                )
            return {"name": args["name"], "digest": fingerprint}
        if spec.action == "notebook":
            self.ledger.note(owner=self.owner, kind=args["kind"], body=args["body"])
            return {"retained": True}
        if spec.action == "check_design":
            from .design_check import check_design

            # Compile-only: no execution and no trial charged. What it records
            # is demand: registry ids only, never the miner's own text.
            result = check_design(args["design"])
            if getattr(self, "demand", None) is not None:
                from .capability_demand import demanded

                ids, unrecognized = demanded(result, self.challenge)
                self.demand.record(
                    self.owner,
                    ids,
                    unrecognized=unrecognized,
                    challenge=self.challenge,
                )
            return result
        if spec.action == "roadmap":
            from .capability_demand import public_roadmap

            return public_roadmap(getattr(self, "demand", None), self.challenge)
        if spec.action == "capability_request":
            record = request_capability(
                self.ledger,
                owner=self.owner,
                request=args["request"],
                challenge=self.challenge,
            )
            if getattr(self, "demand", None) is not None and "capability" in record:
                self.demand.record(
                    self.owner, [record["capability"]], challenge=self.challenge
                )
            return record
        files = self._staged(args["files"])
        self.ledger.note(
            owner=self.owner,
            kind="hypothesis",
            body={
                "task": identity,
                "hypothesis": args["hypothesis"],
                "expected_effect": args["expected_effect"],
            },
        )
        if args.get("device", "cpu") == "gpu":
            from . import gpu_code_cell

            # run_julia on gpu: this machine's GPU, in a CUDA environment
            # (JULIA-GPU-01); gpu_code_cell refuses every other case by name.
            return gpu_code_cell.run(
                self,
                identity=identity,
                args=args,
                files=files,
                action=spec.action,
            )
        runner, image, selection = run_script, self.image, {}
        if spec.action == "run_julia":
            from .julia_analysis import DEFAULT_ENVIRONMENT, run_julia

            runner, image = run_julia, self.julia_image
            selection = {"environment": args.get("environment", DEFAULT_ENVIRONMENT)}
        try:
            result = runner(
                self.ledger,
                owner=self.owner,
                identity=identity,
                source=args["source"],
                files=files,
                image=image,
                seconds=args.get("seconds"),
                **selection,
            )
        except MinerProgramFailure as failure:
            # The miner's program failed, observed, with cleanup observed and
            # the full reservation kept. Carbon executed the request, so the
            # task completes and reports the typed miner-caused outcome; it is
            # never relabelled as an infrastructure failure, and it carries no
            # scientific claim (workspace records stay STRUCTURAL_ONLY).
            return {
                "provenance": "MINER_SELF_REPORTED",
                "outcome": "MINER_PROGRAM_FAILED",
                "worker": failure.result,
                "workspace_exports": [],
                "program_output": self.program_output(failure.result),
            }
        return {
            "provenance": "MINER_SELF_REPORTED",
            "worker": result,
            "workspace_exports": self.export(identity, result),
            "program_output": self.program_output(result),
        }

    def _staged(self, names):
        """The run's own files, read once; a file gone since the check is the
        same refusal, never an infrastructure failure."""
        from .research_workspace import WorkspaceFileMissing

        try:
            return self.workspace.snapshot(names)
        except WorkspaceFileMissing:
            _refuse(
                "workspace_file_missing",
                "arguments_json.files",
                "workspace artifact unavailable",
            )

    def _read_file(self, args):
        """One bounded slice of an own file, encoded as the campaign's
        research tools rule says (`read_file_content`): base64 alone under
        the historical rule, exactly as before; under v2 the bytes once, as
        text when they are text."""
        from .research_tools import campaign_tools_rule
        from .research_workspace import WorkspaceFileMissing

        offset, count = args["offset"], args["count"]
        try:
            body = self.workspace.get(args["name"])
        except WorkspaceFileMissing:
            _refuse(
                "workspace_file_missing",
                "arguments_json.name",
                "workspace artifact unavailable",
            )
        return {
            "name": args["name"],
            "digest": digest(body),
            "bytes": len(body),
            "offset": offset,
            **read_file_content(
                body[offset : offset + count], campaign_tools_rule(self.ledger)
            ),
        }

    def program_output(self, worker):
        """The bounded tails of what the program printed, for its result."""
        from .research_carrier import program_output

        worker = worker if type(worker) is dict else {}
        return program_output(
            self.ledger,
            worker.get("operation"),
            observation=worker.get("observation"),
        )

    def export(self, identity, result, *, skip=frozenset()):
        """Import only the bounded validated export into the owner's scratch
        space. No path from miner output is ever interpreted as a host source
        path. `skip` names files that are the carrier's, not the program's."""
        snapshot = self.ledger.root / result["operation"] / "snapshot"
        exported = []
        from carbon.level4.staging import WORKSPACE_MANIFEST

        # a Level 4 manifest last, after the documents it names (`_level4_export`); every other order is kept
        files = sorted(
            result["files"].items(), key=lambda i: i[0] == WORKSPACE_MANIFEST
        )
        for relative, fingerprint in files:
            if "/" in relative or relative in skip:
                continue  # nested checkpoint bundles remain retained by task
            body = (snapshot / relative).read_bytes()
            if digest(body) != fingerprint:
                record_output_tamper(
                    self.ledger,
                    owner=self.owner,
                    operation=result["operation"],
                    name=relative,
                    expected=fingerprint,
                    observed=digest(body),
                )
            exact = _level4_export(relative, body, self.workspace)
            if exact is not None:
                try:
                    self.workspace.put(
                        exact,
                        body,
                        expected_digest=self.workspace.current_digest(exact),
                    )
                    exported.append(exact)
                    continue
                except WorkspaceConflict:
                    pass  # changed while exporting: exported under the run's prefixed name instead, as before
            name = identity[-20:] + "-" + relative
            if len(body) <= 8 * 1024**2 and len(name) <= 96:
                self.workspace.put(name, body)
                exported.append(name)
        return exported

    def cancel(self, identity):
        request_cancel(self.ledger, owner=self.owner, identity=identity)

    def execute(self, attempt):
        if self.cleanup_only:
            raise ValueError("cleanup-only executor cannot admit research")
        token = ACTIVE_TASK.set(attempt.task_id.value)
        try:
            return self._execute(attempt)
        finally:
            ACTIVE_TASK.reset(token)

    def _execute(self, attempt):
        request = self.request_resolver(attempt.task_id)
        spec = request.task_spec
        identity = attempt.task_id.value
        if type(spec) in (
            DevelopmentWorkspaceTaskSpecV1,
            DevelopmentWorkspaceTaskSpecV2,
        ):
            try:
                result = self._workspace_action(spec, identity)
            except WorkspaceRequestRefused as refused:
                # The requester's values, refused before anything acted on
                # them: a typed outcome, never an infrastructure failure.
                result = refused_result(refused)
            evidence = ResearchEvidenceClass.STRUCTURAL_ONLY
        elif type(spec) is DirectPracticeTaskSpecV1:
            if getattr(self.practice, "construction_mode", None) != "direct":
                raise ValueError("direct practice is unavailable for this campaign")
            # A smoke practice of a graph recipe the campaign's practice path
            # recorded runs the same callback, truncated, and keeps only its
            # smoke result.
            from . import smoke_practice

            smoke = smoke_practice.requested(
                self.ledger, self.owner, request.idempotency_key
            )
            if smoke is None:
                result = self.practice(identity, spec.recipe)
            else:
                result = smoke_practice.run(
                    self.practice,
                    identity,
                    spec.recipe,
                    smoke,
                    workspace=self.workspace,
                )
            evidence = ResearchEvidenceClass.PRACTICE_NON_AUTHORITATIVE
        elif type(spec) is PracticeTaskSpec:
            # The practice adapter supplies trusted labels/randomness and the
            # catalog compiler; the requester supplies only a registered recipe.
            # A smoke practice the campaign's own practice path recorded for
            # this trial runs the same callback, truncated, and keeps only
            # its smoke result (LAUNCHPAD-SMOKE-PRACTICE-01).
            from . import smoke_practice

            smoke = smoke_practice.requested(
                self.ledger, self.owner, request.idempotency_key
            )
            if smoke is None:
                result = self.practice(identity, spec.strategy)
            else:
                result = smoke_practice.run(
                    self.practice,
                    identity,
                    spec.strategy,
                    smoke,
                    workspace=self.workspace,
                )
            evidence = ResearchEvidenceClass.PRACTICE_NON_AUTHORITATIVE
        else:
            raise ValueError("task kind unavailable in real D4 provider")
        return self._complete(identity, result, evidence)

    def refusal_outcome(self, attempt, error):
        """The typed outcome of a ledger refusal raised while executing
        `attempt`, or None for anything else (`durable._typed_refusal`).

        The campaign's own ceiling - a cap in the budget it froze, or its
        elapsed time - completes the task with `ceiling_result`, stored as
        its result like every other outcome: never an infrastructure failure
        (RESEARCH-BUDGET-REFUSAL-TYPING-01). Carbon's own service capacity is
        Carbon's limit, so it stays an infrastructure failure, typed
        RESOURCE_LIMIT rather than INTERNAL. Every other exception is None:
        the caller keeps INTERNAL, exactly as before.
        """
        from carbon.research.records import InfrastructureExecutionFailure

        from .gpu_practice import PracticeUnavailable
        from .research_control import CampaignDeadlineReached
        from .research_ledger import (
            CARBON_SERVICE_CAPACITY,
            MINER_CEILING_REACHED,
            LedgerRefusal,
        )

        if type(error) is PracticeUnavailable:
            # This host cannot run the practice at all: said in words, the
            # task completed with it, never an infrastructure failure.
            return self._complete(
                attempt.task_id.value,
                practice_unavailable_result(error),
                ResearchEvidenceClass.STRUCTURAL_ONLY,
            )
        if type(error) is MinerProgramFailure:
            # The candidate's own graph or recipe stopped at a limit (memory,
            # wall) or failed on its own: observed, cleanup observed, the
            # reservation kept. The task completes with that typed outcome;
            # it is never told to the miner as an infrastructure problem.
            return self._complete(
                attempt.task_id.value,
                miner_failure_result(error),
                ResearchEvidenceClass.STRUCTURAL_ONLY,
            )
        if type(error) is CampaignDeadlineReached:
            # Campaign control's own check of the same time limit, made before
            # the ledger's (`CampaignLedger.reserve` runs it first).
            error = error.refusal
        if type(error) is not LedgerRefusal:
            return None
        if error.code == CARBON_SERVICE_CAPACITY:
            return InfrastructureExecutionFailure(
                InfrastructureFailureClass.RESOURCE_LIMIT, False
            )
        if error.code != MINER_CEILING_REACHED:
            return None
        return self._complete(
            attempt.task_id.value,
            ceiling_result(error),
            ResearchEvidenceClass.STRUCTURAL_ONLY,
        )

    def _complete(self, identity, result, evidence):
        """Retain `result` as this task's public result and return its
        authorized outcome."""
        body = canonical(result)
        if len(body) > 1024**2:
            raise ValueError("bounded public result required")
        fingerprint = digest(body)
        with self.ledger.db() as db:
            prior = db.execute(
                "SELECT body FROM research_results WHERE owner=? AND task=?",
                (self.owner, identity),
            ).fetchone()
            if prior and prior[0] != body:
                raise ValueError("research result replay conflict")
            db.execute(
                "INSERT OR IGNORE INTO research_results VALUES(?,?,?,?)",
                (self.owner, identity, body, fingerprint),
            )
        origin = PrivateIdentityRef("research_evidence_origin", fingerprint)
        return AuthorizedResearchOutcome(
            evidence,
            EvidenceContext(
                EvidenceRole.NUMERICAL,
                origin,
                None,
                None,
                None,
                (),
                None,
                None,
                ResearchCensoringStatus.NOT_APPLICABLE,
                EvidenceQualityMetadata(),
            ),
            RetentionReuseBinding(ResearchRetentionScope.LOCAL_PRIVATE_ONLY),
            (),
            (PrivateIdentityRef("research_result", fingerprint),),
            None,
            (),
        )

    def public_result(self, task):
        # Called only after B-07 confirms an owned terminal task and the
        # authenticated gateway confirms this executor's requester binding.
        if task.state is not ResearchTaskState.SUCCEEDED:
            return None
        with self.ledger.db() as db:
            row = db.execute(
                "SELECT body,digest FROM research_results WHERE owner=? AND task=?",
                (self.owner, task.task_id.value),
            ).fetchone()
        if row is None or digest(row[0]) != row[1]:
            raise ValueError("owned research result unavailable")
        return {
            "schema": "carbon.autoresearch.public-result.v1",
            "task_id": task.task_id.value,
            "receipt_digest": digest(canonical_bytes(task.terminal_receipt)),
            "result_digest": row[1],
            "result": json.loads(row[0]),
            "official_eligible": False,
        }
