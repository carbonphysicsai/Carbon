"""Operator-only custody of a served recipe's actual DEVELOPMENT bytes.

The signed validator path never calls this helper. It indexes an already
terminal, owner-bound task in the existing create-only ScoreLab bank; it does
not replay a worker, grade predictions, or grant receiver/official authority.
"""

from __future__ import annotations

import functools
import gzip
import hashlib
import inspect
import io
import json
import math
import os
import re
import stat
import subprocess
import threading
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from carbon.challenge_kit.interface_dtype import output_dtype
from carbon.challenge_validator import crown_average as crown_average_step
from carbon.challenge_validator import pair_read_gate as _pair_read_gate
from carbon.development_session.graph_gpu_lane import OPS_NOTE as _OPS_NOTE
from carbon.scoring import family_graders

# Owner LO-3: grades that read the repeat pair under the same ceiling read together; `pair_read_bound.py` (a Motor 1.8
# producer file) keeps its bytes, the gate replaces its lock at runtime (`pair_read_gate`).
_pair_read_gate.install()
# A family registered by data (no code names it) is graded by its own pinned modules; with no row nothing is done.
family_graders.install()


class RetentionUnavailable(ValueError):
    """The named original-byte or custody dependency is unavailable."""

    @property
    def code(self):
        """The typed code: the message itself (callers read ``error.code`` as for the store's typed errors)."""
        return str(self.args[0]) if self.args else ""


#: The closed status of a candidate that hit the inference wall twice in the official
#: grade's inference pair: a typed candidate failure, not scored, the slot kept
#: (`exam_cap.COUNTED`), never FAILED_INFRA.
CANDIDATE_WALL_LIMIT_REACHED = "WORKER_WALL_LIMIT_REACHED"
#: D19 X1 (Lead, review-b audit): a wall stop in the relation-gate pass (`_relation_gate_raw`) is Carbon's, not the
#: candidate's: the grade fails under this Carbon code, its slot is given back and its fee credited.
RELATION_GATE_WALL_STOP = "relation_gate_wall_stop"
#: The Ladder's graded statuses of the two counted wall outcomes (`grade_feedback`: reasons TIMED_OUT / STOPPED_EARLY).
WALL_STOP_STATUS = CANDIDATE_WALL_LIMIT_REACHED
EARLY_STOP_STATUS = "EARLY_WALL_STOP"


class CandidateWallLimitReached(RetentionUnavailable):
    """The candidate's own graph ended the pair's inference at the wall, twice."""


#: Which pass of a counted grade a candidate wall stop ended (exam_feedback v8, Lead 15 Nov: "which phase/pass"): closed names.
WALL_STOP_PASSES = ("graded_pass", "inference_pair", "menu_rowcheck", "early_stop")


def _settle_candidate_wall_hit(cap, reservation, result, pass_name=None) -> dict:
    """The candidate's own wall hit, twice: typed, unscored, the slot kept (COUNTED). ``pass_name`` (one of
    `WALL_STOP_PASSES`, else not kept) names the pass it ended, for the miner's own feedback.
    """
    if reservation is not None:
        cap.settle(reservation, CANDIDATE_WALL_LIMIT_REACHED)
    return {
        **result,
        "private_evaluation_state": "CANDIDATE_FAILED",
        "private_evaluation_reason": CANDIDATE_WALL_LIMIT_REACHED,
        **(
            {"private_evaluation_pass": pass_name}
            if pass_name in WALL_STOP_PASSES
            else {}
        ),
    }


class EarlyWallStop(RetentionUnavailable):
    """The counted bank grade's graded pass provably cannot finish inside the published inference wall (a STRICT LOWER
    BOUND from the origin's own measured op A, see `early_wall_stop_decision`): the grade is not run. Carries ``record``
    (counts and seconds only, for the private evaluation directory)."""

    def __init__(self, record):
        super().__init__("early_wall_stop")
        self.record = record
        #: The stopped submission's recipe digest (set where the stop is raised), for its Ladder row.
        self.recipe_digest = None


#: The host registry of the early wall stop (`early_wall_stop_rule`): empty = OFF, for every version, until the owner and the
#: Validator register a row. Host-side values, never part of the pack.
EARLY_WALL_STOP_REGISTRY = (
    Path(__file__).resolve().parents[2]
    / "scripts"
    / "validator_host_classes"
    / "early_wall_stop.json"
)
EARLY_WALL_STOP_SCHEMA = "carbon.exam.early-wall-stop.v1"
_EARLY_ROW_KEYS = {"enabled", "s_max_seconds", "margin", "evidence_sha256"}


def _served_source_checked(adapter):
    """At a grade's start, right before its work runs (V2's ruling, 18 Nov 2026): the served sources this door was
    started with are still byte-for-byte the ones installed (`LeanRecipeAdapter.check_served_source`, refused
    ``served_recipe_source_changed``). Lookups never hash. An adapter without the check (a test double): nothing.
    """
    check = getattr(adapter, "check_served_source", None)
    if callable(check):
        check()


def early_wall_stop_rule(challenge_id, version, *, path=None):
    """The registered ``{"s_max_seconds", "margin"}`` of ``"<challenge> <version>"``, or None when the early stop is OFF for it:
    the registry is absent, malformed, has no row, or the row is not enabled. NEVER raises (fail open: the published wall
    kills the pass as before). A row is ``{"enabled": true, "s_max_seconds": >= 0, "margin": >= 1, "evidence_sha256":
    "sha256:<64 hex>"}``; anything else in it makes the whole row OFF."""
    try:
        document = json.loads(
            Path(EARLY_WALL_STOP_REGISTRY if path is None else path).read_bytes()
        )
        if (
            type(document) is not dict
            or document.get("schema") != EARLY_WALL_STOP_SCHEMA
        ):
            return None
        row = (document.get("rows") or {}).get(f"{challenge_id} {version}")
        if (
            type(row) is not dict
            or set(row) != _EARLY_ROW_KEYS
            or row["enabled"] is not True
        ):
            return None
        s_max, margin = row["s_max_seconds"], row["margin"]
        if (
            type(s_max) not in (int, float)
            or type(margin) not in (int, float)
            or isinstance(s_max, bool)
            or isinstance(margin, bool)
            or not math.isfinite(s_max)
            or not math.isfinite(margin)
            or s_max < 0
            or margin < 1.0
            or re.fullmatch(r"sha256:[0-9a-f]{64}", str(row["evidence_sha256"])) is None
        ):
            return None
        return {"s_max_seconds": float(s_max), "margin": float(margin)}
    except Exception:  # noqa: BLE001 - OFF, never a failure of a grade
        return None


def early_wall_stop_decision(a_seconds, a_rows, rows, wall_seconds, rule):
    """``(stop, lower_bound_seconds)``. The whole-bank per-case pass costs ``start-up + rows x c``; the origin's practice pass
    cost ``start-up + a_rows x c`` = ``a_seconds``, with the start-up at most ``s_max_seconds``, so ``c >= (a_seconds - s_max) /
    a_rows`` and the whole-bank pass takes AT LEAST ``rows x (a_seconds - s_max) / a_rows``. Stop only when that lower bound
    exceeds ``wall_seconds x margin`` (margin >= 1): the pass could not have finished inside the wall, so the outcome equals
    waiting out the kill. A missing or non-positive measurement, ``a_seconds <= s_max`` or an unregistered rule never stops.
    """
    if rule is None:
        return False, None
    try:
        if not (a_seconds > 0 and a_rows > 0 and rows > 0 and wall_seconds > 0):
            return False, None
        per_call = (a_seconds - rule["s_max_seconds"]) / a_rows
        if not per_call > 0:
            return False, None
        lower = rows * per_call
        return lower > wall_seconds * rule["margin"], lower
    except (TypeError, ValueError, ZeroDivisionError, OverflowError):
        return False, None


def _origin_inference_seconds(provider, owner, origin):
    """The measured wall seconds of the ORIGIN task's own graded practice pass (its ``inference`` child operation, ``actual``
    elapsed milliseconds, SUCCEEDED), or None. Read-only; None on anything else (fail open).
    """
    from carbon.development_session.bundle_construction_worker import (
        direct_child_identity,
    )

    try:
        identity = direct_child_identity(origin, "inference")
        with provider.ledger.db() as db:
            row = db.execute(
                "SELECT state, actual FROM operations WHERE id=? AND owner=?",
                (identity, owner),
            ).fetchone()
        if row is None or row[0] != "SUCCEEDED" or row[1] is None:
            return None
        milliseconds = json.loads(row[1]).get("numerical_milliseconds")
        if type(milliseconds) is not int or milliseconds <= 0:
            return None
        return milliseconds / 1000.0
    except Exception:  # noqa: BLE001 - fail open
        return None


def _check_early_wall_stop(
    adapter, provider, owner, origin, material, rows, wall_seconds
):
    """Raise `EarlyWallStop` when the registered rule says the counted graded pass cannot finish inside the wall; return None
    otherwise (and on every doubt). OFF unless a row is registered."""
    rule = early_wall_stop_rule(adapter.challenge_id, adapter.challenge_version)
    if rule is None:
        return
    a_seconds = _origin_inference_seconds(provider, owner, origin)
    if a_seconds is None:
        return
    try:
        raw_pi = material["practice_inputs"]
        a_rows = len(raw_pi[0]) if isinstance(raw_pi, tuple) else len(raw_pi)
    except Exception:  # noqa: BLE001 - fail open
        return
    stop, lower = early_wall_stop_decision(a_seconds, a_rows, rows, wall_seconds, rule)
    if stop:
        raise EarlyWallStop(
            {
                "schema": "carbon.exam.early-wall-stop-record.v1",
                "origin_op_a_seconds": a_seconds,
                "origin_op_a_rows": a_rows,
                "bank_rows": rows,
                "inference_wall_seconds": wall_seconds,
                "s_max_seconds": rule["s_max_seconds"],
                "margin": rule["margin"],
                "lower_bound_seconds": lower,
            }
        )


def _is_candidate_wall_hit(error) -> bool:
    """Whether `error` is the carrier's observed candidate wall stop (never a host fault)."""
    from carbon.development_session import research_carrier as carrier
    from carbon.reconstruction.worker.model import WorkerCode

    return (
        isinstance(error, carrier.MinerProgramFailure)
        and error.code is WorkerCode.DEADLINE
        and error.result.get("observation") == carrier.CANDIDATE_WALL_LIMIT
    )


#: The suffix of a repeat-pair, subset-repeat or row-check run that stopped for a reason that is NOT the candidate's
#: observed program failure (owner FIX-CARBON-SIDE-HARD-STOPS, door-code 20063: an outside kill, a lane drop, a daemon
#: error). The code is then outside `_KEPT_UNAVAILABLE`, so the grade is Carbon's FAILED_INFRA: credited, auto-retried.
INCOMPLETE_INFRA_SUFFIX = "_infra"


def _incomplete(code, failure) -> RetentionUnavailable:
    """The refusal for an incomplete measurement run ``code`` (inference_pair, subset_repeat, menu_rowcheck): the kept
    MIXED code only when its cause chain holds the candidate's own observed program failure (`_candidate_outcome`: the
    carrier names the miner only on observed evidence, never for an outside kill, `research_carrier
    ._observed_miner_failure`), else ``code + INCOMPLETE_INFRA_SUFFIX``, Carbon's."""
    if _candidate_outcome(getattr(failure, "cause", None)):
        return RetentionUnavailable(code)
    return RetentionUnavailable(code + INCOMPLETE_INFRA_SUFFIX)


def _custody_limit(allowlist_bytes) -> int:
    """The bound on a state's custody read: the worker output envelope of the
    allowlist version the build ran under (`worker_resources_for`), what that
    build could have written and never a model-size rule of its own. Today's
    versions keep 128 MiB; only a version whose profile is applied
    (OWNER-WORKER-RESOURCES-LARGE-MODELS-01) reads more. An allowlist that does
    not parse gets today's envelope."""
    from carbon.level4.allowlist import Allowlist
    from carbon.reconstruction.worker.model import worker_resources_for

    try:
        version = Allowlist(allowlist_bytes).version
    except (ValueError, KeyError, TypeError):
        version = None
    return worker_resources_for(version)["output_bytes"]


def _served_custody_limit(challenge_id, version) -> int:
    """`_custody_limit` for the allowlist a registered Challenge version serves;
    an unregistered version gets today's envelope."""
    from carbon.challenge_kit import served_versions

    try:
        raw = served_versions.material_allowlist_bytes(challenge_id, version)
    except served_versions.UnregisteredVersion:
        raw = None
    return _custody_limit(raw)


#: The private record of which code graded a submission: the installed checkout's commit. Written once, beside the
#: private evaluation binding, so a grade still says what graded it when host-side scoring no longer moves the image id.
INSTALLED_COMMIT_SIDECAR = "grade-installed-commit.json"
INSTALLED_COMMIT_SCHEMA = "carbon.scoring.grade-installed-commit.v1"


def read_installed_commit(repo) -> dict:
    """The commit and tree of the checkout at ``repo``, the worker build-inputs digest of that commit, and whether a
    tracked file differs from it (``git status --porcelain --untracked-files=no``): a modified tracked file must not look
    like the clean commit.

    A path that is not a readable git checkout records ``commit: null`` with the reason, never a guess; the record is
    private and is never a score input."""
    from carbon.reconstruction.worker import build_inputs

    repo = Path(repo)
    try:
        commit, tree = (
            subprocess.check_output(
                ["git", "-C", str(repo), "rev-parse", "HEAD", "HEAD^{tree}"],
                stderr=subprocess.DEVNULL,
                timeout=30,
            )
            .decode("ascii")
            .split()
        )
        dirty = bool(
            subprocess.check_output(
                [
                    "git",
                    "-C",
                    str(repo),
                    "status",
                    "--porcelain",
                    "--untracked-files=no",
                ],
                stderr=subprocess.DEVNULL,
                timeout=60,
            ).strip()
        )
        digest = build_inputs.digest(repo)
    except (OSError, subprocess.SubprocessError, ValueError):
        return {
            "schema": INSTALLED_COMMIT_SCHEMA,
            "commit": None,
            "tree": None,
            "dirty": None,
            "build_inputs_digest": None,
            "reason": "the installed code is not a readable git checkout",
        }
    return {
        "schema": INSTALLED_COMMIT_SCHEMA,
        "commit": commit,
        "tree": tree,
        "dirty": dirty,
        "build_inputs_digest": digest,
    }


#: Read ONCE, when this module loads (the receiver's start), never at the first grade: a checkout moved after the
#: process started would otherwise record the NEW commit while the OLD code is the code that is loaded.
_INSTALLED_COMMIT = read_installed_commit(Path(__file__).resolve().parents[2])


def _installed_commit() -> dict:
    return _INSTALLED_COMMIT


def _sha(raw: bytes) -> str:
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _json(value) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def _owner_directory(value, label: str) -> Path:
    path = Path(value)
    if (
        not path.is_absolute()
        or path.is_symlink()
        or not path.is_dir()
        or path.resolve(strict=True) != path
    ):
        raise RetentionUnavailable(label + "_unavailable")
    if os.name == "posix":
        info = path.stat()
        if info.st_uid != os.getuid():
            raise RetentionUnavailable(label + "_not_owner_only")
        if stat.S_IMODE(info.st_mode) & 0o077:
            _make_owner_only(path, label)
    return path


def _make_owner_only(path: Path, label: str) -> None:
    """A directory THIS user owns that has group/other bits: made 0700 and kept (over-broad rules audit S7 L3 190), so
    it ends owner-only exactly as the check requires. Through a no-follow descriptor, re-checked on that descriptor: a
    directory of another owner, a link or a non-directory still refuses, and so does one that is not owner-only after.
    """
    try:
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        raise RetentionUnavailable(label + "_not_owner_only") from None
    try:
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or not stat.S_ISDIR(info.st_mode):
            raise RetentionUnavailable(label + "_not_owner_only")
        os.fchmod(fd, 0o700)
        if stat.S_IMODE(os.fstat(fd).st_mode) & 0o077:
            raise RetentionUnavailable(label + "_not_owner_only")
    except OSError:
        raise RetentionUnavailable(label + "_not_owner_only") from None
    finally:
        os.close(fd)


def _snapshot(path: Path, *, limit: int, digest: str, label: str) -> bytes:
    """A snapshot file's RAW bytes: the file, or (an inference snapshot's predictions.json on a door that compresses
    them, `data.compress_raw`) its compressed pair read back and checked against its note; bound to ``digest``.
    """
    from carbon.development_session.data import raw_exists, raw_size, read_raw

    try:
        if not raw_exists(path):
            raise RetentionUnavailable(label + "_unavailable")
        size = raw_size(path)
        if not 0 < size <= limit:
            raise RetentionUnavailable(label + "_size")
        raw = read_raw(path, max_bytes=limit)
    except RetentionUnavailable:
        raise
    except (OSError, ValueError):
        raise RetentionUnavailable(label + "_changed") from None
    if len(raw) != size or _sha(raw) != digest:
        raise RetentionUnavailable(label + "_changed")
    return raw


def _sigma_snapshot(inference: Path, receipt: dict) -> bytes | None:
    """A self-trust candidate's ``sigma.json`` (SELF_TRUST H3g R2), the trust columns the inference container split off: its RAW
    bytes from the graded inference snapshot, bound to the ``sigma_digest`` the inference receipt names; None when the
    receipt names none (every other candidate), so nothing else changes. A missing, resized or different file refuses
    (`RetentionUnavailable`, never a candidate failure) and is never replaced by another.
    """
    digest = receipt.get("sigma_digest") if type(receipt) is dict else None
    if digest is None:
        return None
    return _snapshot(
        inference / "sigma.json",
        limit=16 * 1024**2,
        digest=digest,
        label="sigma_snapshot",
    )


def _regrade_sigma(receipt_raw: bytes, sigma: bytes | None) -> bytes | None:
    """A regrade's own sigma.json (H3g R2 follow-up, door-code 02:55:34Z): a regraded trust candidate's inference names a
    ``sigma_digest`` in its receipt, and the sigma kept beside it must be exactly those bytes; a receipt that names none keeps
    none. Anything else is Carbon's refusal (`RetentionUnavailable`), never the candidate's. Returns ``sigma`` unchanged.
    """
    try:
        named = json.loads(receipt_raw).get("sigma_digest")
    except (UnicodeError, ValueError, AttributeError) as exc:
        raise RetentionUnavailable("regrade_inference_receipt_malformed") from exc
    if (named is None) != (sigma is None) or (
        sigma is not None and _sha(sigma) != named
    ):
        raise RetentionUnavailable("regrade_sigma_changed")
    return sigma


def _receipt_written_last(artifacts: dict) -> dict:
    """``artifacts`` with its ``inference-receipt.json`` moved to the END (`_write_retained` writes in insertion order). A retried
    regrade keys on that file's existence, so its presence must mean every other file of the grade is already down: a crash
    before the last write otherwise leaves a receipt naming a sigma that is not there, and every retry refuses forever
    (door-code 03:35:48Z)."""
    ordered = dict(artifacts)
    if "inference-receipt.json" in ordered:
        ordered["inference-receipt.json"] = ordered.pop("inference-receipt.json")
    return ordered


def _receipt_snapshot(path: Path, expected: dict, label: str) -> bytes:
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= 65536:
        raise RetentionUnavailable(label + "_unavailable")
    raw = path.read_bytes()
    try:
        observed = json.loads(raw)
    except (UnicodeError, ValueError) as exc:
        raise RetentionUnavailable(label + "_malformed") from exc
    if len(raw) != path.stat().st_size or observed != expected:
        raise RetentionUnavailable(label + "_changed")
    return raw


def _construction_parent(provider, bundle):
    """The parent `provider` builds `bundle` on: its pinned runtime's when the
    supervisor serves per-runtime parents, else its one parent."""
    parents = getattr(provider, "construction_parents", None)
    if parents is None:
        return provider.construction_parent
    return parents.for_bundle(bundle)


def _fixture_tensors(material) -> bytes:
    """The public fixture: the practice inputs and their reference targets.

    A development-grid version's practice query interleaves public-seeded probe rows that carry no reference
    (their reference rows are all NaN); the fixture keeps only the rows that have one, so it holds finite
    numbers only. A version whose references are all present gets exactly the bytes it always had. A row that
    is only partly finite is a broken reference, never silently dropped."""
    import numpy as np

    from carbon.development_session.bundle_construction_worker import _tensors

    inputs, targets = material["practice_inputs"], material["practice_reference"]
    if isinstance(inputs, tuple) and len(inputs) == 3:
        theta, obs_0, seq_arr = inputs
        seq_key = (
            "ref_seq"
            if getattr(inputs, "_fields", None) == ("theta", "obs_0", "ref_seq")
            else "u_seq"
        )
        if (
            type(targets) is not np.ndarray
            or targets.ndim != 3
            or len(targets) != len(theta)
        ):
            return _tensors(
                theta=theta, obs_0=obs_0, **{seq_key: seq_arr}, targets=targets
            )
        finite = np.isfinite(targets)
        if finite.all():
            return _tensors(
                theta=theta, obs_0=obs_0, **{seq_key: seq_arr}, targets=targets
            )
        present = finite.all(axis=(1, 2))
        if (finite.any(axis=(1, 2)) != present).any() or not present.any():
            raise RetentionUnavailable("practice_reference_partly_missing")
        return _tensors(
            theta=theta[present],
            obs_0=obs_0[present],
            **{seq_key: seq_arr[present]},
            targets=targets[present],
        )
    if (
        type(inputs) is not np.ndarray
        or type(targets) is not np.ndarray
        or targets.ndim != 2
        or len(targets) != len(inputs)
    ):
        return _tensors(inputs=inputs, targets=targets)
    finite = np.isfinite(targets)
    if finite.all():
        return _tensors(inputs=inputs, targets=targets)
    present = finite.all(axis=1)
    if (finite.any(axis=1) != present).any() or not present.any():
        raise RetentionUnavailable("practice_reference_partly_missing")
    return _tensors(inputs=inputs[present], targets=targets[present])


#: Why a configured graph GPU lane rebuilt a graph on the CPU (`research_tasks`).
GRAPH_LANE_NOTES = frozenset(
    {"graph_gpu_rebuild_not_repeatable", "graph_gpu_attempt_failed", _OPS_NOTE}
)


def _graph_lane_evidence_ok(provider, evidence, earlier_gpu_images=None) -> bool:
    """The graph lane's evidence fields, when present, are exactly what this receiver's lane
    writes: a GPU build names the receiver's own GPU worker and no note; a CPU build names a
    registered reason. No lane fields: a receiver without a lane.

    ``earlier_gpu_images`` (a task built under an EARLIER door of the declared migration chain,
    `_migrated_gpu_images`): a GPU build names that earlier door's graph GPU worker instead.
    """
    if type(evidence) is not dict or "build_device" not in evidence:
        return (
            "build_image_id" not in evidence
            and "gpu_lane_note" not in evidence
            and "gpu_lane_ops" not in evidence
        )
    ops = evidence.get("gpu_lane_ops")
    if (evidence.get("gpu_lane_note") == _OPS_NOTE) != ("gpu_lane_ops" in evidence) or (
        ops is not None
        and (
            type(ops) is not list
            or not ops
            or any(type(op) is not str for op in ops)
            or ops != sorted(set(ops))
        )
    ):
        return False
    if evidence["build_device"] == "GPU":
        if earlier_gpu_images is not None:
            return (
                evidence.get("build_image_id") in earlier_gpu_images
                and "gpu_lane_note" not in evidence
            )
        gpu_image = getattr(provider, "graph_gpu_image", None)
        return (
            gpu_image is not None
            and evidence.get("build_image_id") == gpu_image.image_id
            and "gpu_lane_note" not in evidence
        )
    return (
        evidence["build_device"] == "CPU"
        and "build_image_id" not in evidence
        and evidence.get("gpu_lane_note") in GRAPH_LANE_NOTES
    )


#: A graph task built under an EARLIER door of the declared migration chain is graded with its ADMITTED image (Lead's
#: pick B + Validator-2, 17 Nov: the JAX stacks differ, so the current image would not run the graded program). That image
#: absent or ineligible on the grading host: Carbon's failure (FAILED_INFRA, the slot given back), never the candidate's.
MIGRATED_IMAGE_UNAVAILABLE = "migrated_admitted_image_unavailable"
#: The admitted image infers on another accelerator than the door's current inference image: this head grades it on
#: none (Carbon's failure, FAILED_INFRA).
MIGRATED_ACCELERATOR_DIFFERS = "migrated_admitted_accelerator_differs"


def _migrated_admitted_image(provider, admitted_binding):
    """The full `WorkerImageIdentity` of ``admitted_binding`` when it is EXACTLY a graph image of an EARLIER door of
    the provider's declared, checked migration chain (`research_tasks.DirectDevelopmentTasksV3.migrated_image_bindings`,
    from `state_binding.migrated_graph_image_bindings`: ``["GRAPH_PARENT", <the door's image identity>]``), else None.

    The binding IS that door's image identity (``asdict``), so the identity is rebuilt from it and must bind back to
    exactly the same string: anything that does not (a partial or malformed identity) is None, and the ordinary check
    then refuses it (``admitted_image_changed``)."""
    from carbon.reconstruction.worker.model import WorkerImageIdentity

    if admitted_binding not in getattr(
        provider, "migrated_image_bindings", frozenset()
    ):
        return None
    try:
        kind, image = json.loads(admitted_binding)
        if kind != "GRAPH_PARENT" or type(image) is not dict:
            return None
        identity = WorkerImageIdentity(**image)
    except Exception:  # noqa: BLE001 - malformed: not an earlier door's exact image
        return None
    rebound = json.dumps(
        ["GRAPH_PARENT", asdict(identity)], sort_keys=True, separators=(",", ":")
    )
    return identity if rebound == admitted_binding else None


def _migrated_bundle_images(provider, parent_image_id):
    """``(parent, inference image)`` of the EARLIER door of the checked migration chain whose construction parent is
    ``parent_image_id`` (`state_binding.migrated_bundle_images`, threaded by the receiver; never an image the current
    door still binds), rebuilt as full `WorkerImageIdentity` values, else None (absent, ambiguous or malformed: the
    task refuses as before)."""
    from carbon.reconstruction.worker.model import WorkerImageIdentity

    found = getattr(provider, "migrated_bundle_images", None)
    entry = found.get(parent_image_id) if type(found) is dict else None
    if type(entry) is not dict:
        return None
    try:
        parent = WorkerImageIdentity(**entry["parent"])
        inference = WorkerImageIdentity(**entry["inference_image"])
    except Exception:  # noqa: BLE001 - malformed: no admitted images
        return None
    return (parent, inference) if parent.image_id == parent_image_id else None


def _bundle_overlay_images(provider, parent, binding):
    """``(parent, inference image)`` an overlay bundle task is checked and graded with: the door's current ``parent``
    for the bundle's runtime and its inference image; for a task BUILT under an EARLIER door of the declared migration
    chain (its overlay binding names that door's construction parent, one the current door no longer binds) that door's
    parent and inference image (Lead's pick B + Validator-2, 17 Nov), exactly as a graph task. Anything else keeps the
    current ones, so the overlay identity check refuses it as before."""
    if (
        type(binding) is list
        and len(binding) == 2
        and binding[0] == "BUNDLE_OVERLAY"
        and type(binding[1]) is dict
        and binding[1].get("parent_image_id") != parent.image_id
    ):
        migrated = _migrated_bundle_images(provider, binding[1].get("parent_image_id"))
        if migrated is not None:
            return migrated
    return parent, provider.inference_image


def _task_admitted_images(provider, submission_id):
    """``(parent, inference image)`` a task BUILT under an EARLIER door of the declared migration chain is graded with:
    a graph task's admitted graph image (`_migrated_admitted_image`, both), a bundle overlay task's earlier door's
    construction parent and inference image (`_migrated_bundle_images`). None for every other task (graded with the
    provider's current images, as before), including any image the current door still binds.
    """
    bindings = getattr(provider, "_task_image_bindings", None)
    if type(bindings) is not dict or type(submission_id) is not str:
        return None
    admitted = bindings.get(submission_id)
    try:
        kind, image = json.loads(admitted)
    except (TypeError, ValueError):
        return None
    if type(image) is not dict:
        return None
    if kind == "GRAPH_PARENT":
        from carbon.reconstruction.worker.model import WorkerImageIdentity

        current = getattr(provider, "inference_image", None)
        if type(current) is WorkerImageIdentity and admitted == provider._image_binding(
            current
        ):
            return None
        identity = _migrated_admitted_image(provider, admitted)
        return None if identity is None else (identity, identity)
    if kind == "BUNDLE_OVERLAY":
        return _migrated_bundle_images(provider, image.get("parent_image_id"))
    return None


def _retained_admitted_images(kind, files, provider):
    """``(parent, inference image)`` a RETAINED model built under an EARLIER door of the declared migration chain is
    regraded with, read from its own sha-checked retained ``image.json`` (never from the task's provider row, which a
    task admitted under an earlier contract does not have): a graph's record is that door's exact graph image identity
    (`_migrated_admitted_image` of its binding, never one the current door binds); a bundle's names that door's
    construction parent (`_migrated_bundle_images`). None for every other model, and for an unreadable record.
    """
    from carbon.reconstruction.worker.model import WorkerImageIdentity

    try:
        record = json.loads(files["image.json"])
        if type(record) is not dict:
            return None
        if kind == "bundle":
            return _migrated_bundle_images(provider, record.get("parent_image_id"))
        if kind != "graph":
            return None
        identity = WorkerImageIdentity(**record)
    except Exception:  # noqa: BLE001 - unreadable: not an earlier door's exact image
        return None
    binding = json.dumps(
        ["GRAPH_PARENT", asdict(identity)], sort_keys=True, separators=(",", ":")
    )
    current = getattr(provider, "inference_image", None)
    if type(current) is WorkerImageIdentity and asdict(current) == record:
        return None
    return (
        (identity, identity)
        if _migrated_admitted_image(provider, binding) == identity
        else None
    )


def _migrated_gpu_images(provider, admitted_binding):
    """The graph GPU worker image ids of the EARLIER doors of the checked migration chain that bound
    ``admitted_binding`` (`state_binding.migrated_graph_gpu_images`, threaded by the receiver): what a task GPU-built
    under such a door names as its ``build_image_id``. Empty: none of those doors had a graph GPU lane.
    """
    found = getattr(provider, "migrated_graph_gpu_images", None)
    images = found.get(admitted_binding) if type(found) is dict else None
    return images if type(images) is frozenset else frozenset()


def _verify_admitted_image(provider, identity):
    """The admitted image must infer on the door's own inference accelerator (`gpu_practice.direct_bundle_accelerators`:
    a CPU image for a CPU door; the remote GPU build lane is never involved), else Carbon's `MIGRATED_ACCELERATOR_DIFFERS`
    (FAILED_INFRA).

    No `docker_runtime.doctor` here (V2 ruling, switch 2, 17 Nov 2026: no distinct harm). Called unsized, it resolved the
    default worker cpuset against the round's lane (2 CPUs on a 4-core Ryzen lane: WorkerCode.POLICY), so every migrated
    task failed `MIGRATED_IMAGE_UNAVAILABLE` before any image lookup (switch-2 copy: 14 of 14). Each op the grade runs
    still meets the carrier's own SIZED doctor on its lane's daemon (`research_carrier`, HOST_READINESS), as every op does.
    """
    from carbon.development_session.research_carrier import MINER_GPU, _gpu_pins
    from carbon.reconstruction import torch_profile

    # the backend test of `gpu_practice.gpu_image_backend`, from the two grading-path profiles it reads: the JAX GPU
    # worker's lock through the carrier's own pins (no accelerator: the JAX profile), so this module never imports the
    # accelerator profile (protected-material boundary, `test_protected_material_isolation`)
    lock = getattr(identity, "lock_digest", None)
    jax_gpu = lock == _gpu_pins(None, None)[2]
    torch_gpu = lock == torch_profile.GPU_LOCK_DIGEST
    accelerator = MINER_GPU if jax_gpu else None
    if torch_gpu or accelerator != getattr(provider, "inference_accelerator", None):
        raise RetentionUnavailable(MIGRATED_ACCELERATOR_DIFFERS)
    return identity


#: A graph's private worker evidence schemas (`bundle_benchmark_core.GRAPH_WORKER_V1` / ``_V2``): a task's v2 ROW has
#: no base64 predictions (H2); in memory a graph's ``worker-evidence.json`` is always v1 (`_v1_worker`), and on disk it
#: is kept packed (`_kept_files`), so the producer's bytes never change (owner LO-6, V2 15:51:55Z).
_GRAPH_WORKER_V1 = "carbon.direct-private-attempt.graph.v1"
_GRAPH_WORKER_V2 = "carbon.direct-private-attempt.graph.v2"
WORKER_EVIDENCE = "worker-evidence.json"


def _graph_originals(artifacts):
    """A graph's graded originals from its (in-memory, v1) retained files: the inference receipt and the worker evidence."""
    return {
        "inference_receipt_raw": artifacts["inference-receipt.json"],
        "worker_evidence_raw": artifacts[WORKER_EVIDENCE],
    }


def _v1_worker(raw, predictions):
    """The v1 bytes of a graph worker evidence ``raw`` (a v2 one gets its base64 back from ``predictions``, which must be
    its predictions_digest); a v1 one unchanged. `RetentionUnavailable` (``worker_evidence_unpack``) otherwise.
    """
    from carbon.scoring import bundle_benchmark_core as bundle

    try:
        return bundle.unpack_graph_worker(raw, predictions)
    except bundle.BundleBenchmarkRefused as exc:
        raise RetentionUnavailable("worker_evidence_unpack") from exc


def _kept_files(artifacts, task_root=None):
    """The bytes each retained file is KEPT as on disk (and named by in a role manifest): its own, except a graph's v1
    worker evidence whose base64 is exactly the retained predictions.json, kept packed (H2: without the base64, schema
    v2; `bundle_benchmark_core.pack_graph_worker`). Every reader of a kept task folder unpacks it (`_v1_worker`).

    ``task_root`` (a task folder that may already exist): a task kept BEFORE H2 holds its worker evidence as the v1
    bytes; those are kept exactly (write-once), never repacked, so a later re-retention of the same task (an owed
    regrade, a hand-back) meets its own files again instead of an ``immutable session artifact conflict`` (live 116,
    20 Nov 23:01Z: rtsk_fe9da399's owed regrade). Readers take either form.
    """
    from carbon.scoring import bundle_benchmark_core as bundle

    kept = dict(artifacts)
    raw = artifacts.get(WORKER_EVIDENCE)
    if raw is not None and task_root is not None and _holds(task_root, raw):
        return kept
    if raw is not None and "predictions.json" in artifacts:
        packed = bundle.pack_graph_worker(raw, artifacts["predictions.json"])
        if packed is not None:
            kept[WORKER_EVIDENCE] = packed
    return kept


def _holds(task_root, raw):
    """Whether ``task_root`` already keeps ``raw`` as its worker evidence (a regular file, these exact bytes)."""
    path = Path(task_root) / WORKER_EVIDENCE
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size != len(raw):
            return False
        return path.read_bytes() == raw
    except OSError:
        return False


def _collect_graph_artifacts(provider, submission_id, task, evidence, recipe, material):
    """Gather only the graph task's original, verified DEVELOPMENT bytes."""
    from carbon.reconstruction.worker.model import WorkerImageIdentity
    from carbon.research import canonical_bytes

    worker_fields = {
        "schema",
        "image_id",
        "parent_image_id",
        "inference_image_id",
        "build_operation",
        "inference_operation",
        "build_controls_digest",
        "inference_controls_digest",
        "state_digest",
        "predictions_digest",
        "build_receipt",
        "inference_receipt",
        "submission_digest",
    }
    # v1 carries the graded predictions again as base64; v2 (H2, owner rule #13) does not: they are the retained
    # predictions.json, bound by predictions_digest
    if type(evidence) is dict and evidence.get("schema") != _GRAPH_WORKER_V2:
        worker_fields.add("predictions_raw_base64")
    # A measured graph keeps its batched cold query as a separate timed receipt.
    timed_fields = (
        {"timed_operation", "timed_receipt"}
        | ({"timed_controls_digest"} if "timed_controls_digest" in evidence else set())
        if type(evidence) is dict and "timed_receipt" in evidence
        else set()
    )
    # A receiver with a graph GPU lane says which device built the graph (and why the CPU did,
    # when a configured lane fell back); a receiver without one writes none of it.
    lane_fields = set()
    if type(evidence) is dict and "build_device" in evidence:
        lane_fields = {"build_device"}
        if evidence["build_device"] == "GPU":
            lane_fields.add("build_image_id")
        if "gpu_lane_note" in evidence:
            lane_fields.add("gpu_lane_note")
        if "gpu_lane_ops" in evidence:
            lane_fields.add("gpu_lane_ops")
    # The migrated-task decision comes FIRST (it needs only the admitted binding and the current image; a graph source
    # resolves to the provider's inference image), so its lane evidence is read against the EARLIER door's GPU lane.
    # A task BUILT under an EARLIER door of this state's declared migration chain (its admitted binding is exactly that
    # door's image, and not one the CURRENT door still binds: TE3 + Validator-2, 1764a6f1) is graded with that ADMITTED
    # image (Lead's pick B + Validator-2, 17 Nov), checked on this host first; its retained image.json names it, and
    # every inference of its grade runs on it (`_inference_image_of`, `_regrade_inference_image`). Every other task:
    # the provider's current inference image, as before.
    # (read without raising here: a malformed evidence record still refuses first, exactly as before)
    requests = getattr(provider, "_requests", None)
    request = requests.get(submission_id) if type(requests) is dict else None
    image = unresolved = None
    if request is not None:
        try:
            image = provider._resolved_image(request)
        except (FileNotFoundError, ValueError) as exc:
            unresolved = exc
    bindings = getattr(provider, "_task_image_bindings", None)
    admitted_binding = bindings.get(submission_id) if type(bindings) is dict else None
    admitted = (
        _migrated_admitted_image(provider, admitted_binding)
        if type(image) is WorkerImageIdentity
        and admitted_binding is not None
        and admitted_binding != provider._image_binding(image)
        else None
    )
    if (
        type(evidence) is not dict
        or set(evidence) != worker_fields | timed_fields | lane_fields | {"predictions"}
        or not _graph_lane_evidence_ok(
            provider,
            evidence,
            (
                None
                if admitted is None
                else _migrated_gpu_images(provider, admitted_binding)
            ),
        )
        or type(evidence["build_receipt"]) is not dict
        or type(evidence["inference_receipt"]) is not dict
        or any(
            type(evidence[field]) is not str
            or re.fullmatch(r"sha256:[0-9a-f]{64}", evidence[field]) is None
            for field in ("build_controls_digest", "inference_controls_digest")
        )
    ):
        raise RetentionUnavailable("graph_worker_evidence_unavailable")
    if request is None:
        request = provider._requests[
            submission_id
        ]  # an unknown task fails here, as before
    if image is None:
        raise RetentionUnavailable("source_image_unavailable") from unresolved
    admitted_binding = provider._task_image_bindings.get(submission_id)
    if admitted_binding is None:
        raise RetentionUnavailable("admitted_image_binding_unavailable")
    graded = image if admitted is None else admitted
    if (
        type(image) is not WorkerImageIdentity
        or image != provider.inference_image
        or provider._image_binding(graded) != admitted_binding
        or evidence.get("schema") not in (_GRAPH_WORKER_V1, _GRAPH_WORKER_V2)
        or any(
            evidence.get(field) != graded.image_id
            for field in ("image_id", "parent_image_id", "inference_image_id")
        )
    ):
        raise RetentionUnavailable("admitted_image_changed")
    if admitted is not None:
        _verify_admitted_image(provider, admitted)
    image = graded
    source_digest = recipe.to_dict()["source"]["submission_digest"]
    if evidence.get("submission_digest") != source_digest:
        raise RetentionUnavailable("admitted_graph_source_changed")
    challenge = recipe.to_dict()["challenge"]
    build_evidence = evidence["build_receipt"]
    if (
        set(build_evidence)
        != {
            "schema",
            "recipe_digest",
            "submission_digest",
            "train_digest",
            "state_digest",
            "allowlist_digest",
            "framework",
            "fit",
        }
        or build_evidence["schema"] != "carbon.development.graph-build.v1"
        or build_evidence["recipe_digest"] != recipe.digest
        or build_evidence["submission_digest"] != source_digest
        or build_evidence["train_digest"] != challenge["train_digest"]
        or build_evidence["state_digest"] != task.terminal_receipt.state_digest
        or build_evidence["allowlist_digest"] != _sha(material["allowlist_bytes"])
        or build_evidence["framework"] != "jax"
        or type(build_evidence["fit"]) is not dict
    ):
        raise RetentionUnavailable("graph_build_receipt_changed")
    try:
        source = provider._source_envelope(submission_id, recipe)
    except (OSError, ValueError) as exc:
        raise RetentionUnavailable("admitted_graph_source_unavailable") from exc

    root = provider.ledger.root
    if any(
        type(evidence.get(name)) is not str
        or re.fullmatch(r"operation-[0-9a-f]{64}", evidence[name]) is None
        for name in ("build_operation", "inference_operation")
    ):
        raise RetentionUnavailable("worker_operation_invalid")
    build = root / evidence["build_operation"] / "snapshot"
    inference = root / evidence["inference_operation"] / "snapshot"
    state = _snapshot(
        build / "state.npz",
        limit=_custody_limit(material["allowlist_bytes"]),
        digest=task.terminal_receipt.state_digest,
        label="state_snapshot",
    )
    predictions = _snapshot(
        inference / "predictions.json",
        limit=16 * 1024**2,
        digest=task.terminal_receipt.predictions_digest,
        label="prediction_snapshot",
    )
    build_receipt = _receipt_snapshot(
        build / "receipt.json", evidence["build_receipt"], "build_receipt"
    )
    inference_receipt = _receipt_snapshot(
        inference / "receipt.json", evidence["inference_receipt"], "inference_receipt"
    )
    sigma = _sigma_snapshot(inference, evidence["inference_receipt"])
    timed_receipt = None
    if timed_fields:
        if (
            type(evidence["timed_operation"]) is not str
            or re.fullmatch(r"operation-[0-9a-f]{64}", evidence["timed_operation"])
            is None
        ):
            raise RetentionUnavailable("timed_operation_invalid")
        if "timed_controls_digest" in evidence and (
            type(evidence["timed_controls_digest"]) is not str
            or re.fullmatch(r"sha256:[0-9a-f]{64}", evidence["timed_controls_digest"])
            is None
        ):
            raise RetentionUnavailable("timed_controls_invalid")
        timed_receipt = _receipt_snapshot(
            root / evidence["timed_operation"] / "snapshot" / "receipt.json",
            evidence["timed_receipt"],
            "timed_receipt",
        )
        # The timed run's own outputs, for the producer's agreement check.
        timed_predictions = _snapshot(
            root / evidence["timed_operation"] / "snapshot" / "predictions.json",
            limit=16 * 1024**2,
            digest=evidence["timed_receipt"].get("predictions_digest"),
            label="timed_prediction_snapshot",
        )
    train = material["train"]
    if _sha(train) != recipe.to_dict()["challenge"]["train_digest"]:
        raise RetentionUnavailable("public_train_changed")
    if "practice_inputs" not in material or "practice_reference" not in material:
        raise RetentionUnavailable("public_input_target_unavailable")
    from carbon.development_session.construction_recipe import _pack_inputs_npz

    inputs = _pack_inputs_npz(material["practice_inputs"])
    fixture = _fixture_tensors(material)
    if evidence["inference_receipt"].get("inputs_digest") != _sha(inputs):
        raise RetentionUnavailable("practice_inputs_changed")
    worker = dict(evidence)
    worker.pop("predictions", None)
    artifacts = {
        "recipe.json": recipe.canonical_bytes,
        "construction-kit.json": _json(material["construction_kit"]),
        "train.npz": train,
        "fixture.npz": fixture,
        "inputs.npz": inputs,
        "state.npz": state,
        "predictions.json": predictions,
        "source-envelope.json": source,
        "image.json": _json(asdict(image)),
        "allowlist.json": material["allowlist_bytes"],
        "build-receipt.json": build_receipt,
        "inference-receipt.json": inference_receipt,
        # a self-trust candidate only (H3g R2): its sigma, kept with the evidence it was graded beside
        **({} if sigma is None else {"sigma.json": sigma}),
        # a v2 row (H2) is v1 again in memory: its base64 from the verified predictions snapshot
        WORKER_EVIDENCE: _v1_worker(_json(worker), predictions),
        "task-receipt.json": canonical_bytes(task.terminal_receipt),
        **(
            {}
            if timed_receipt is None
            else {
                "timed-query-receipt.json": timed_receipt,
                "timed-query-predictions.json": timed_predictions,
            }
        ),
    }
    return artifacts


#: The retained files whose bytes are an operation output's own file, by the evidence field naming the operation.
_OPERATION_FILES = (
    ("build_operation", "state.npz", "state.npz"),
    ("inference_operation", "predictions.json", "predictions.json"),
    ("inference_operation", "sigma.json", "sigma.json"),
    ("timed_operation", "predictions.json", "timed-query-predictions.json"),
)


def _operation_sources(provider, evidence):
    """``{retained file name: the operation snapshot file it was read from}`` for a served task's retention: the build's
    state, the graded predictions and the timed query's predictions are each byte-for-byte that operation's output
    (`_snapshot` read and checked them), so the retained file is stored as a hard link to it (`data.link_once`, which
    re-checks the bytes; owner rule #13: the predictions are on disk once). Anything unreadable names no source.
    """
    try:
        root = Path(provider.ledger.root)
    except (AttributeError, TypeError):
        return {}
    sources = {}
    for field, name, retained in _OPERATION_FILES:
        operation = evidence.get(field) if type(evidence) is dict else None
        if type(operation) is str and re.fullmatch(
            r"operation-[0-9a-f]{64}", operation
        ):
            sources[retained] = root / operation / "snapshot" / name
    return sources


def _write_retained(task_root, artifacts, sources=None):
    """Write each retained file once (`write_once`); a file whose source is known is a hard link to it when the bytes
    are identical (`link_once`): the same names, bytes and digests for every reader and custody check, stored once.
    """
    from carbon.development_session.data import (
        link_once,
        retained_objects,
        store_once,
    )

    sources = sources or {}
    # every other retained file of a receiver's grade is stored once door-wide by its bytes (`data.store_once`, mode
    # 0600 as `write_once` writes it): the public train, fixture, allowlist, kit and image of every grade of one
    # version are the same bytes (sre 20 Nov 2026); same names, bytes and digests for every reader
    objects = retained_objects(task_root)
    for name, raw in _kept_files(artifacts, task_root).items():
        source = sources.get(name)
        if source is None:
            # an existing name must hold exactly these bytes (`write_once`'s check, in `store_once`'s fallback)
            store_once(objects, task_root / name, raw, 0o600)
        else:
            link_once(source, task_root / name, raw)


def _retain_graph_artifacts(
    artifacts, submission_id, *, artifact_directory, entry_directory, sources=None
):
    from carbon.development_session.data import write_once

    try:
        from scripts.dev.score_lab.public_unbound_custody import (
            GRAPH_ROLE_SCHEMA_V5,
            graph_state_schema,
            prepare_custody_v5,
        )
        from scripts.dev.score_lab.public_unbound_entry import create_entry_v5
    except ImportError as exc:
        raise RetentionUnavailable("graph_bank_role_contract_unavailable") from exc
    if GRAPH_ROLE_SCHEMA_V5 != "carbon.scorelab.public-model-artifact-roles.v5":
        raise RetentionUnavailable("graph_bank_role_contract_unavailable")
    # Graded one case at a time, as a bundle is; timing is the timed query's.
    if json.loads(artifacts["inference-receipt.json"]).get("schema") != (
        "carbon.development.bundle-inference.v1"
    ):
        raise RetentionUnavailable("graph_per_case_receipt_unavailable")
    roles = {
        "recipe": ("recipe.json", "json"),
        "construction_kit": ("construction-kit.json", "json"),
        "train": ("train.npz", "numeric_npz"),
        "fixture": ("fixture.npz", "numeric_npz"),
        "inputs": ("inputs.npz", "numeric_npz"),
        "state": ("state.npz", "bundle_graph_npz"),
        "predictions": ("predictions.json", "json"),
        "source": ("source-envelope.json", "json"),
        "image": ("image.json", "json"),
        "allowlist": ("allowlist.json", "json"),
        "build_receipt": ("build-receipt.json", "json"),
        "inference_receipt": ("inference-receipt.json", "json"),
        "worker_evidence": ("worker-evidence.json", "json"),
        "task_receipt": ("task-receipt.json", "raw_bytes"),
        **(
            {"timed_receipt": ("timed-query-receipt.json", "json")}
            if "timed-query-receipt.json" in artifacts
            else {}
        ),
        # a self-trust candidate's trust columns (H3g R2); custody binds them to the receipt's sigma_digest
        **({"sigma": ("sigma.json", "json")} if "sigma.json" in artifacts else {}),
    }
    try:
        state_schema = graph_state_schema(
            artifacts["state.npz"],
            artifacts["recipe.json"],
            artifacts["allowlist.json"],
        )
    except ValueError as exc:
        raise RetentionUnavailable("operator_bank_custody_unavailable") from exc
    role_manifest = {
        "schema": GRAPH_ROLE_SCHEMA_V5,
        "scope": "PUBLIC_DEVELOPMENT_BUNDLE_MODEL",
        "source_schema": state_schema,
        "roles": {
            role: {"file": name, "codec": codec}
            for role, (name, codec) in sorted(roles.items())
        },
        "retained_files": {
            name: _sha(raw)
            for name, raw in sorted(
                # a task kept before H2 is named by its own v1 bytes (`_kept_files`)
                _kept_files(artifacts, Path(artifact_directory) / submission_id).items()
            )
        },
        "physics_contract": None,
    }
    base = _owner_directory(artifact_directory, "artifact_directory")
    entries = _owner_directory(entry_directory, "entry_directory")
    task_root = base / submission_id
    task_root.mkdir(mode=0o700, exist_ok=True)
    _owner_directory(task_root, "task_artifacts")
    try:
        _write_retained(task_root, artifacts, sources)
        manifest_path = base / (submission_id + ".roles.json")
        write_once(manifest_path, _json(role_manifest))
        custody = prepare_custody_v5(task_root, manifest_path)
        custody_path = base / (submission_id + ".custody.json")
        write_once(custody_path, _json(custody))
        saved = create_entry_v5(task_root, manifest_path, custody_path, entries)
    except (OSError, ValueError) as exc:
        raise RetentionUnavailable("operator_bank_custody_unavailable") from exc
    return {
        "status": saved["status"],
        "entry_id": saved["entry"]["entry_id"],
        "entry_path": entries / saved["path"],
        "artifact_path": task_root,
        "score_state": saved["entry"]["score_state"],
        "official_eligible": False,
    }


def _learning_reference(adapter):
    """The version's registered learning-gain reference record (`grade_breakdown.REFERENCE_SCHEMA`: one per exam,
    written by custody from the reference model's own grade at open), or None: none is registered yet, and the
    breakdown then records learning gain UNAVAILABLE (learning_reference_unregistered), never a stand-in. The registry
    field that pins it (registry-a, model-eval 10222) is read here once it exists."""
    return


def _keep_grade_breakdown(
    keep, directory, adapter, submission_id, snapshot, benchmark, measurement_sha256
):
    """Write the grade's private breakdown (`grade_breakdown`) once beside its dual measurement, from the values the
    pool grade offered inside ``keep`` and the official benchmark's own A, D and gate verdicts (so a producer's later
    gate, e.g. Motor 1.8's subset repeat, is what ``halves`` and ``rule_flags`` say). No pool grade inside: nothing.
    Any failure logs ``grade_breakdown_unwritten`` with its closed code and never changes or stops the grade (Carbon's
    gap, not the candidate's). The sets, tasks, outputs and speed are the measure's values before a producer gate.
    """
    from carbon.scoring import grade_breakdown
    from carbon.scoring.physical_dual_pack import METRICS

    try:
        values = grade_breakdown.kept(keep)
        if values is None:
            return
        model = benchmark["models"][0]
        legs = model["measurements"]
        # learning gain (model-eval 10222): only a grade whose pool grade offered its part accuracies writes v2
        parts = values.get("accuracy_parts")
        gain = (
            None
            if parts is None
            else grade_breakdown.learning_gain(
                parts, _learning_reference(adapter), snapshot.manifest_digest
            )
        )
        document = grade_breakdown.breakdown(
            challenge_id=adapter.challenge_id,
            challenge_version=adapter.challenge_version,
            submission_id=submission_id,
            exam_key=snapshot.manifest_digest,
            contract_ids={
                "physics_contract": benchmark["physics_contract_digest"],
                "measurement_contract": benchmark["measurement_contract_digest"],
                "dual_measurement": measurement_sha256,
            },
            sets=values.get("sets", {}),
            tasks=values.get("tasks", []),
            rule_flags={
                name: verdict == "PASS" for name, verdict in model["gates"].items()
            },
            halves={
                "A": legs[METRICS["A"]]["value"],
                "D": legs[METRICS["D"]]["value"],
            },
            outputs=values.get("outputs"),
            speed=(
                None
                if values.get("speed") is None
                else {**values["speed"], "lane": _speed_lane()}
            ),
            accuracy_parts=parts,
            learning_gain_value=gain,
        )
        grade_breakdown.write(directory, document)
    # a breakdown never changes or stops a grade
    except Exception as failure:  # noqa: BLE001
        import sys

        code = getattr(failure, "code", None)
        try:
            print(
                json.dumps(
                    {
                        "event": "grade_breakdown_unwritten",
                        "task": submission_id,
                        "code": code if type(code) is str else type(failure).__name__,
                    },
                    sort_keys=True,
                ),
                file=sys.stderr,
                flush=True,
            )
        # a log line never stops a grade (V2 on 46560738)
        except Exception:  # noqa: BLE001, S110
            pass


def _speed_lane():
    """The grade lane this thread holds (its single calls were timed on it): ``"local"`` or the lane's docker host;
    None when no lane is held (an unlaned grade)."""
    from carbon.reconstruction import grade_lanes

    lane = grade_lanes.current()
    return None if lane is None else (lane.docker_host or "local")


def _private_evaluation_directory(result, submission_id):
    if (
        type(submission_id) is not str
        or re.fullmatch(r"rtsk_[0-9a-f]{64}", submission_id) is None
    ):
        raise RetentionUnavailable("task_identity_invalid")
    task_root = _owner_directory(result["artifact_path"], "task_artifacts")
    directory = task_root.parent / (submission_id + ".evaluation")
    directory.mkdir(mode=0o700, exist_ok=True)
    return _owner_directory(directory, "private_evaluation_directory")


def _retain_private_pack_binding(adapter, provider, submission_id, task, result):
    """Keep the selected pack identity beside one trusted retained task."""
    digest = provider.evaluation_pack_digest
    if digest is None:
        if adapter.discovery.evaluation_pack_digest is not None:
            raise RetentionUnavailable("evaluation_pack_task_binding_changed")
        return result
    if digest != adapter.discovery.evaluation_pack_digest:
        raise RetentionUnavailable("evaluation_pack_task_binding_changed")
    adapter.discovery._checked(adapter.discovery.info.challenge_key)
    with provider.ledger.db() as db:
        row = db.execute("SELECT manifest FROM campaign WHERE id=1").fetchone()
    if row is None:
        raise RetentionUnavailable("evaluation_pack_campaign_unavailable")
    try:
        campaign = json.loads(row[0])
        binding = campaign["receiver_binding"]
        if binding["evaluation_pack_digest"] != digest:
            raise ValueError("pack differs")
        campaign_id = campaign["campaign_id"]
    except (KeyError, TypeError, ValueError) as exc:
        raise RetentionUnavailable("evaluation_pack_campaign_changed") from exc
    from carbon.development_session.data import write_once

    directory = _private_evaluation_directory(result, submission_id)
    sidecar = directory / "evaluation-pack-binding.json"
    document = {
        "schema": "carbon.lean-recipe.private-evaluation-pack-binding.v1",
        "task_id": submission_id,
        "challenge": {
            "id": adapter.challenge_id,
            "version": adapter.challenge_version,
        },
        "campaign_id": campaign_id,
        "evaluation_pack_digest": digest,
        "entry_id": result["entry_id"],
        "state_digest": task.terminal_receipt.state_digest,
        "predictions_digest": task.terminal_receipt.predictions_digest,
    }
    try:
        write_once(sidecar, _json(document))
    except (OSError, ValueError) as exc:
        raise RetentionUnavailable("evaluation_pack_binding_unavailable") from exc
    return {
        **result,
        "evaluation_pack_digest": digest,
        "evaluation_pack_binding_path": sidecar,
    }


def _private_measurement_bytes(path, limit):
    if not path.is_symlink() and not path.is_file():
        # a retained predictions file held COMPRESSED (its pair linked from the snapshot, `data.link_once`): RAW bytes
        from carbon.development_session.data import raw_exists, raw_size, read_raw

        try:
            if raw_exists(path) and 0 < raw_size(path) <= limit:
                return read_raw(path, max_bytes=limit)
        except (OSError, ValueError):
            pass
        raise RetentionUnavailable("public_measurement_bytes_unavailable")
    if path.is_symlink() or not 0 < path.stat().st_size <= limit:
        raise RetentionUnavailable("public_measurement_bytes_unavailable")
    return path.read_bytes()


# --- H3a (owner rule #13; Lead pick 20 Nov 2026): the grade's evaluation SIDE FILES stored gzipped ------------------------
# A subset-repeat and a menu row-check side file are written as ``<name>.json.gz``: gzip at a fixed level with mtime 0
# (the same bytes for the same content on any host) of exactly the bytes the measure reads. Every digest that names
# them (the row check's basis ``side_file_sha256``, the measure's own use) is of the UNCOMPRESSED bytes, which
# `_side_bytes` returns; a side file written before stays ``<name>.json`` and is read as before. Nothing is rewritten.
SIDE_GZ = ".gz"


def _side_gz(path):
    return Path(str(path) + SIDE_GZ)


def _side_exists(path):
    """Whether the side file ``path`` (``<name>.json``) is kept, gzipped or as written before."""
    packed = _side_gz(path)
    return any(p.exists() or p.is_symlink() for p in (path, packed))


def _side_bytes(path, limit):
    """The side file's own (uncompressed) bytes: its ``.json.gz`` decompressed, else its ``.json``; at most ``limit``
    bytes either way, else `RetentionUnavailable` (as `_private_measurement_bytes`)."""
    packed = _side_gz(path)
    if not (packed.exists() or packed.is_symlink()):
        return _private_measurement_bytes(path, limit)
    data = _private_measurement_bytes(packed, limit)
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
            raw = stream.read(limit + 1)
    except (OSError, EOFError) as exc:
        raise RetentionUnavailable("public_measurement_bytes_unavailable") from exc
    if not 0 < len(raw) <= limit:
        raise RetentionUnavailable("public_measurement_bytes_unavailable")
    return raw


def _write_side(path, raw):
    """Write the side file ``path``'s bytes ``raw`` once as ``<name>.json.gz`` (`SIDE_GZ`, deterministic gzip)."""
    from carbon.development_session.data import write_once

    write_once(_side_gz(path), gzip.compress(raw, compresslevel=6, mtime=0))


def _retain_public_synthetic_measurement(result, artifacts, submission_id, evidence):
    """Keep a separate private, descriptive v1.3 measurement beside the bank.

    Bank custody succeeds independently. A missing or invalid measurement is
    explicit and cannot change the immutable entry or its NOT_COMPUTED score.
    """
    try:
        task_root = _owner_directory(result["artifact_path"], "task_artifacts")
        entry = json.loads(_private_measurement_bytes(result["entry_path"], 1024**2))
        graph = "worker-evidence.json" in artifacts
        kit = (
            json.loads(artifacts["construction-kit.json"])
            if graph
            else json.loads(artifacts["recipe.json"])["challenge"]
        )
        if (kit["id"], kit["version"]) != ("synthetic-linear-field-2d", "1.3"):
            return result
        if result.get("evaluation_pack_digest") is not None:
            return result
        from scripts.dev.score_lab.synthetic_linear_field_reference import (
            prepare_public_measurement,
            reduce_public_measurement,
        )

        from carbon.development_session.data import write_once

        sidecar_root = task_root.parent / (submission_id + ".public-measurement")
        sidecar_root.mkdir(mode=0o700, exist_ok=True)
        _owner_directory(sidecar_root, "public_measurement_directory")
        source_path = sidecar_root / "source-registration.json"
        receipt_path = sidecar_root / "source-receipt.json"
        reference_path = sidecar_root / "reference-row.json"
        result_path = sidecar_root / "result.json"
        if source_path.exists() or receipt_path.exists() or reference_path.exists():
            if not all(
                path.is_file() and not path.is_symlink()
                for path in (source_path, receipt_path, reference_path)
            ):
                raise ValueError("incomplete public source")
            source_raw = _private_measurement_bytes(source_path, 1024**2)
            receipt_raw = _private_measurement_bytes(receipt_path, 1024**2)
            reference_raw = _private_measurement_bytes(reference_path, 1024**2)
        else:
            if (
                type(evidence) is not dict
                or type(evidence.get("inference_image_id")) is not str
                or re.fullmatch(r"sha256:[0-9a-f]{64}", evidence["inference_image_id"])
                is None
            ):
                raise ValueError("inference image identity unavailable")
            prepared = prepare_public_measurement(
                query_bytes=artifacts["inputs.npz"],
                model_device="C03_DOCKER_IMAGE_" + evidence["inference_image_id"],
                reference_device="IN_PROCESS_NUMPY_CPU",
            )
            source_raw = prepared["source_registration_raw"]
            receipt_raw = prepared["source_receipt_raw"]
            reference_raw = prepared["reference_row_raw"]
            write_once(source_path, source_raw)
            write_once(receipt_path, receipt_raw)
            write_once(reference_path, reference_raw)
        worker = json.loads(artifacts["worker-evidence.json"]) if graph else evidence
        # The measurement belongs to the batched cold query kept for timing; a
        # graph binds its graded receipt and passes that query separately.
        timed_query = (
            {
                "receipt_raw": artifacts["timed-query-receipt.json"],
                "registered_sha256": _sha(artifacts["timed-query-receipt.json"]),
            }
            if graph and "timed-query-receipt.json" in artifacts
            else None
        )
        inference_receipt = json.loads(
            artifacts["inference-receipt.json"]
            if graph
            else artifacts.get(
                "timed-query-receipt.json", artifacts["inference-receipt.json"]
            )
        )
        inference = {
            "recipe_digest": entry["recipe_digest"],
            "state_digest": entry["state_digest"],
            "predictions_digest": entry["prediction_digest"],
            "predictions": json.loads(artifacts["predictions.json"]),
            "worker_operation": worker["inference_operation"],
            "receipt": inference_receipt,
        }
        if graph:
            inference["inference_receipt_raw"] = artifacts["inference-receipt.json"]
            inference["worker_evidence_raw"] = artifacts["worker-evidence.json"]
        custody_path = task_root.parent / (submission_id + ".custody.json")
        reduced = reduce_public_measurement(
            entry=entry,
            custody_receipt_raw=_private_measurement_bytes(custody_path, 1024**2),
            source_registration_raw=source_raw,
            source_receipt_raw=receipt_raw,
            reference_row_raw=reference_raw,
            query_bytes=artifacts["inputs.npz"],
            inference=inference,
            graph_originals=(
                {
                    **_graph_originals(artifacts),
                    **({} if timed_query is None else {"timed_query": timed_query}),
                }
                if graph
                else None
            ),
            timed_query=timed_query,
        )
        document = {
            "schema": "carbon.lean-recipe.public-development-measurement.v1",
            "task_id": submission_id,
            "entry_id": result["entry_id"],
            **reduced,
        }
        write_once(result_path, _json(document))
    except (ImportError, OSError, ValueError, KeyError, TypeError) as exc:
        return {
            **result,
            "measurement_state": "UNAVAILABLE",
            "measurement_reason": type(exc).__name__,
        }
    return {
        **result,
        "measurement_state": "DEVELOPMENT_UNRANKED",
        "measurement_path": result_path,
    }


#: The most a retained inference pair is read back at on a retry. The pair holds both phases' full predictions
#: (base64), about 1.9 MB for the 646-row Motor 1.5 bank: a 1 MiB read cap refused every retry with the generic
#: `public_measurement_bytes_unavailable` and hid the first attempt's reason (valV3 2026-10-28). The scoring
#: reader holds its own ceiling (`inference_pair_evidence._MAX_BYTES`), typed.
PAIR_READ_BYTES = 8 * 1024**2


def _pair_read_limit(adapter, artifacts):
    """The read-back cap of a retained pair or re-check file: `PAIR_READ_BYTES`, or the byte bound of the graded query's
    own shape where that is larger (`pair_read_bound.pair_bytes`: Motor 1.8's 2564 x 240 pair is ~30 MB; CV-Motor-C,
    Thu 12 Nov 17:24). Every live version's bound is below `PAIR_READ_BYTES`, so its cap is unchanged; a shape that
    cannot be read keeps `PAIR_READ_BYTES`."""
    from carbon.scoring import pair_read_bound

    try:
        inputs, output_shape = _graded_query(adapter.discovery._material, artifacts)
        width = 1
        for n in output_shape[1:]:
            width *= int(n)
        return max(PAIR_READ_BYTES, pair_read_bound.pair_bytes(len(inputs), width))
    except (RetentionUnavailable, AttributeError, KeyError, TypeError, ValueError):
        return PAIR_READ_BYTES


def _sized_pair_ceiling(adapter, artifacts):
    """The repeat-pair / graded-original ceiling (`inference_pair_evidence._MAX_BYTES`, read by
    `bundle_benchmark_core._original_limit`) raised to this graded query's own bound (`_pair_read_limit`) for a block that
    runs outside `physical_dual_pack.produce`, whose own wrapper (`pair_read_bound.size_produce`) raises it only inside.
    A no-op for every version whose bound is within `PAIR_READ_BYTES` (all but Motor 1.8).
    """
    import contextlib

    from carbon.scoring import pair_read_bound

    limit = _pair_read_limit(adapter, artifacts)
    if limit <= PAIR_READ_BYTES:
        return contextlib.nullcontext()
    _pair_read_gate.install()  # (idempotent; a no-op once the import installed it)
    return pair_read_bound.raised(limit)


#: The standing read cap of a regrade's retained predictions and worker evidence.
REGRADE_RETAINED_BYTES = 16 * 1024**2
#: The per-file read cap when a regrade (or a counted bank grade, which regrades its own retained entry) reads a task's
#: retained files back: the custody inventory's retained graph file bound (`public_unbound_custody.MAX_GRAPH_FILE_BYTES`,
#: 512 MiB), the bound every one of those files already passed when it was retained, so a file retention accepted is
#: never refused on the way back. Each file is still checked against its manifest digest. Was a fixed 128 MiB (live 116,
#: 23 Nov 2026: smiley's regrade rtsk_aec3a4b7, state.npz 183,830,989 bytes, refused public_measurement_bytes_unavailable
#: after head 0dbf587a let retention take it).
REGRADE_ORIGIN_FILE_BYTES = 512 * 1024**2


def _regrade_bank_bound(bank_rows, expected_output_shape):
    """The byte bound of one retained file of a regrade over ``bank_rows`` rows of ``expected_output_shape``, sized from the
    bank like the repeat pair (`pair_read_bound.pair_bytes`, an upper bound of BOTH phases' predictions as base64 plus the
    envelope; the worker evidence is the predictions as base64 plus the origin's evidence, so it fits). None when the shape
    cannot be read: the standing caps then apply, unchanged. It is a resource cap, never a scientific value.
    """
    from carbon.scoring import pair_read_bound

    try:
        width = math.prod(int(n) for n in tuple(expected_output_shape)[1:])
        return pair_read_bound.pair_bytes(int(bank_rows), width)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def _custody_json_ceiling(bank_bound):
    """The custody inventory's ``.json`` ceiling for a bank of ``bank_bound`` bytes (`_regrade_bank_bound`): raised only
    where the bound is larger than `PAIR_READ_BYTES` (as `_pair_read_limit`: every live version's bound is below it), so
    every other version's custody keeps its standing 4 MiB; else a no-op."""
    import contextlib

    if bank_bound is None or bank_bound <= PAIR_READ_BYTES:
        return contextlib.nullcontext()
    from scripts.dev.score_lab.public_unbound_custody import raised_json_bytes

    return raised_json_bytes(bank_bound)


def _graded_query(material, artifacts):
    """``(inputs, expected output shape)`` of the query the graded inference ACTUALLY ran: the retained
    ``inputs.npz``. Everything that repeats or times that inference (the repeat pair, the single-call
    stage) must run on these rows and no others. On a task's own grade they are its practice query; on a
    counted grade of a sealed/pool pack they are the pack's bank (646 rows against a 154-row practice
    query, valV3 2026-10-27: ``single_call_row_not_in_the_delivered_query``)."""
    import numpy as np

    from carbon.development_session.construction_recipe import _unpack_inputs_arc

    raw = artifacts.get("inputs.npz")
    if type(raw) is not bytes:
        raise RetentionUnavailable("graded_query_unavailable")
    try:
        with np.load(io.BytesIO(raw), allow_pickle=False) as loaded:
            inputs = _unpack_inputs_arc(loaded)
    except (OSError, ValueError, KeyError) as exc:
        raise RetentionUnavailable("graded_query_unreadable") from exc
    practice = material["practice_inputs"]
    if isinstance(practice, tuple):
        if (
            not isinstance(inputs, tuple)
            or getattr(inputs, "_fields", None) != getattr(practice, "_fields", None)
            or len(inputs) != 3
            or not len(inputs[0])
            or len({len(a) for a in inputs}) != 1
            or any(
                a.dtype != p.dtype or a.ndim != p.ndim or a.shape[1:] != p.shape[1:]
                for a, p in zip(inputs, practice)
            )
        ):
            raise RetentionUnavailable("graded_query_contract_changed")
        return inputs, (len(inputs[0]), *tuple(material["expected_output_shape"])[1:])
    if (
        type(inputs) is not np.ndarray
        or inputs.dtype != practice.dtype
        or inputs.ndim != practice.ndim
        or inputs.shape[1:] != practice.shape[1:]
        or not len(inputs)
    ):
        raise RetentionUnavailable("graded_query_contract_changed")
    return inputs, (len(inputs), *tuple(material["expected_output_shape"])[1:])


def _inference_pair_raw(adapter, submission_id, result, artifacts, entry, regrade=None):
    """The two fresh repeat queries of the retained model, kept write-once beside
    the dual measurement. Two new carrier operations with new identities; a
    retry reads the retained bytes and never replays an identity."""
    from carbon.development_session.construction_recipe import ConstructionRecipe
    from carbon.development_session.data import write_once
    from carbon.development_session.paired_inference import (
        InferencePairFailure,
        infer_frozen_pair,
    )

    path = _private_evaluation_directory(result, submission_id) / "inference-pair.json"
    # (a retry reads it back: it holds both phases' predictions, ~1.9 MB at 646 rows)
    if path.exists() or path.is_symlink():
        return _private_measurement_bytes(path, _pair_read_limit(adapter, artifacts))
    owner = adapter.owner(submission_id) if regrade is None else regrade.owner
    provider = adapter._provider(owner)
    material = adapter.discovery._material
    kit = material["construction_kit"]
    limits = material["construction_limits_document"]
    policy = limits["reconstruction_resource_policy"]
    interface = material["interface_document"]
    # The selected pack's public accuracy definition registers the repeat form.
    accuracy = adapter.discovery.evaluation_pack_snapshot.read_json_role(
        adapter.discovery.evaluation_pack_public_root,
        "public",
        "accuracy_definition",
        max_bytes=65536,
    )
    if type(accuracy) is not dict:
        raise RetentionUnavailable("inference_pair_procedure_unreadable")
    inputs, output_shape = _graded_query(material, artifacts)

    def attempt(suffix):
        return infer_frozen_pair(
            provider.ledger,
            owner=owner,
            identity="pair-"
            + adapter.discovery.evaluation_pack_snapshot.manifest_digest
            + "-"
            + submission_id
            + suffix,
            inference_image=_inference_image_of(provider, regrade, submission_id),
            recipe=(
                ConstructionRecipe.from_dict(provider._requests[submission_id].recipe)
                if regrade is None
                else regrade.recipe
            ),
            challenge_binding={
                "challenge_id": kit["id"],
                "challenge_version": kit["version"],
                "train_digest": kit["train_digest"],
                "interface_digest": kit["interface_digest"],
                "construction_limits_digest": kit["construction_limits_digest"],
            },
            limits_document=limits,
            state_bytes=artifacts["state.npz"],
            expected_state_digest=entry["state_digest"],
            inputs=inputs,
            expected_output_shape=output_shape,
            expected_output_dtype=output_dtype(interface),
            allowlist_bytes=material["allowlist_bytes"],
            seconds=policy["inference_wall_seconds_max"],
            total_seconds=policy["total_reconstruction_wall_seconds_max"],
            accelerator=getattr(provider, "inference_accelerator", None),
            procedure=accuracy.get("paired_repeat_procedure", "batched_measured"),
        )

    # Validator ruling (TEAM_BOARD 2026-11-01 22:10): a candidate wall hit in the pair is
    # retried once, under fresh identities; a second is the candidate's typed failure.
    # Any other fault: the candidate's own observed program failure keeps `inference_pair_incomplete`, anything else is
    # Carbon's `inference_pair_incomplete_infra` (`_incomplete`, owner FIX-CARBON-SIDE-HARD-STOPS).
    walls = 0
    while True:
        try:
            pair = attempt("" if walls == 0 else "-wall-retry")
            break
        except InferencePairFailure as failure:
            if not _is_candidate_wall_hit(failure.cause):
                raise _incomplete("inference_pair_incomplete", failure) from failure
            walls += 1
            if walls == 2:
                stopped = CandidateWallLimitReached(CANDIDATE_WALL_LIMIT_REACHED)
                stopped.carbon_pass = "inference_pair"
                raise stopped from failure
    raw = _json(pair.evidence)
    write_once(path, raw)
    return raw


def _subset_repeat_version(adapter) -> bool:
    """Whether this receiver's version is graded with the keyed subset repeat (`subset_repeat_evidence`)."""
    from carbon.scoring import subset_repeat_evidence

    return subset_repeat_evidence.is_subset_version(
        getattr(adapter, "challenge_id", None),
        getattr(adapter, "challenge_version", None),
    )


def _rowcheck_repeat_version(adapter) -> bool:
    """Whether this receiver's version takes its repeat from its row check, with no pair (`pool_subset_repeat`)."""
    from carbon.scoring import pool_subset_repeat

    return pool_subset_repeat.is_routed_version(
        getattr(adapter, "challenge_id", None),
        getattr(adapter, "challenge_version", None),
    )


def subset_repeat_serve_check(
    challenge_id,
    version,
    *,
    pack_snapshot=None,
    public_root=None,
    private_root=None,
    copy_hotkey=None,
    speed_key=None,
):
    """The receiver's start-up check of a subset version (Validator-2B R-5): None for every other version. For a subset
    version the owner's promise must be registered, its strata named (else `subset_repeat_promise_unregistered` /
    `subset_repeat_strata_unregistered`: the door does not serve), the grading host's K_speed (``speed_key``) must be
    present (else `subset_repeat_key_unavailable`), and, with the served sealed pack, its carried bank must split into
    exactly the version's strata, each row in at least one (`subset_repeat_evidence.bank_strata`), and its pinned producer must bind the producer recomputed
    now, exactly or through the version's ONE successor row (else `producer_successor_mismatch`). Returns the successor row it names (or the exact
    binding), so the start-up log says which row the door grades under."""
    from carbon.scoring import (
        physical_dual_pack,
        pool_subset_repeat,
        producer_successor,
    )
    from carbon.scoring import subset_repeat_evidence as subset

    if pool_subset_repeat.is_routed_version(challenge_id, version):
        # a row-check-repeat version runs no pair (no promise, no key of its own): the start-up line names the module
        # that grades its repeat, which no producer digest covers
        return {
            "challenge": challenge_id,
            "version": version,
            "rowcheck_repeat": True,
            "repeat_module_sha256": physical_dual_pack.sha(
                Path(pool_subset_repeat.__file__).read_bytes().replace(b"\r\n", b"\n")
            ),
        }
    if not subset.is_subset_version(challenge_id, version):
        return None
    try:
        promise = subset.registered_promise(challenge_id, version)
        # the grading host's K_speed draws every grade's keyed rows: a subset door without it never serves (M4)
        subset.grade_key(speed_key, "serve-check", "serve-check")
    except subset.SubsetRepeatRefused as refused:
        raise RetentionUnavailable(refused.code) from refused
    named = {
        "challenge": challenge_id,
        "version": version,
        "repeat_fail_fraction": promise[0],
        "repeat_detect_prob": promise[1],
        "strata": promise[2],
        "successor_row": producer_successor.row(challenge_id, version),
    }
    if pack_snapshot is None:
        return named
    from carbon.scoring import sealed_batch_source

    try:
        sealed = sealed_batch_source.resolve(
            challenge=challenge_id,
            version=version,
            selected_pack=pack_snapshot,
            private_root=private_root,
            development_adapter=None,
            copy_hotkey=copy_hotkey,
        )
        if sealed is None:
            raise RetentionUnavailable("subset_repeat_bank_unavailable")
        strata = subset.bank_strata(challenge_id, version, sealed[0])
        named["counts"] = subset.registered_counts(challenge_id, version, strata)
    except subset.SubsetRepeatRefused as refused:
        raise RetentionUnavailable(refused.code) from refused
    except (sealed_batch_source.SealedBankRefused, ValueError, KeyError) as exc:
        if isinstance(exc, RetentionUnavailable):
            raise
        raise RetentionUnavailable("subset_repeat_bank_unavailable") from exc
    try:
        accuracy = pack_snapshot.read_json_role(
            public_root, "public", "accuracy_definition", max_bytes=1024 * 1024
        )
        from carbon.scoring import motor18_dual_pack

        # (static imports only: every subset version's producer module, by its registered name)
        modules = {motor18_dual_pack.__name__: motor18_dual_pack}
        module = modules[subset.PRODUCERS[(challenge_id, version)]]
        identity = physical_dual_pack.producer_digest(module)
    except (ImportError, KeyError, OSError, ValueError) as exc:
        raise RetentionUnavailable("producer_successor_mismatch") from exc
    pinned = accuracy.get("producer_digest") if type(accuracy) is dict else None
    if not producer_successor.binds(challenge_id, version, pinned, identity):
        raise RetentionUnavailable("producer_successor_mismatch")
    return {**named, "pack_producer_digest": pinned, "producer_digest": identity}


def _subset_bank(adapter, inputs):
    """The sealed bank this grade's delivered query IS (row for row), from the served pack's carried batch (as the
    single-call stage resolves it). A query that is not that bank is Carbon's gap.
    """
    import numpy as np

    from carbon.scoring import sealed_batch_source

    try:
        sealed = sealed_batch_source.resolve(
            challenge=adapter.challenge_id,
            version=adapter.challenge_version,
            selected_pack=adapter.discovery.evaluation_pack_snapshot,
            private_root=adapter.discovery.evaluation_pack_private_root,
            development_adapter=None,
            copy_hotkey=getattr(adapter, "copy_hotkey", None),
        )
    except (sealed_batch_source.SealedBankRefused, ValueError, KeyError) as exc:
        raise RetentionUnavailable("subset_repeat_bank_unavailable") from exc
    if sealed is None:
        raise RetentionUnavailable("subset_repeat_bank_unavailable")
    bank = sealed[0]
    if len(bank["cohorts"]) != len(inputs) or not np.array_equal(
        np.asarray(bank["inputs"], dtype=inputs.dtype), inputs
    ):
        raise RetentionUnavailable("subset_repeat_query_is_not_the_bank")
    return bank


def _subset_repeat_raw(adapter, submission_id, result, artifacts, entry, regrade=None):
    """A subset version's repeat (owner, Sun 15 Nov 2026 08:19 + 08:38 CST; CV-Motor-B's rulings; Validator-2B R-1..R-5),
    in place of the two full-bank pair passes: after the graded predictions are retained, ONE fresh worker process
    re-predicts ALL the bank's sealed cells plus, inside each registered stratum (owner ~09:5x: "Yes for 66 per
    stratum"), ``k`` rows drawn by a per-grade, per-stratum key (HMAC of the grading host's K_speed under the subset
    repeat's own domain tag, the submission id and the stratum) (same image, state and inputs; the pack's per-case
    procedure). ``k`` comes from the version's registered promise
    (`subset_repeat_evidence.plan`): none registered is Carbon's typed gap, never "no repeat". Kept write-once beside the
    dual measurement as a host-private side file naming the evaluation pack and the submission (one file per promise; a
    retry or regrade reads it back after checking it is this grade's plan), never a public byte.

    A candidate wall hit is retried once under a fresh identity; a second is the candidate's typed failure, counted as
    the closed public pass ``inference_pair``. Any other fault is Carbon's (`subset_repeat_incomplete`).
    """
    import numpy as np

    from carbon.development_session.construction_recipe import ConstructionRecipe
    from carbon.development_session.direct_graph_construction_worker import (
        VMAP64_INFERENCE_VERSIONS as vmap64_versions,
    )
    from carbon.development_session.direct_graph_construction_worker import (
        vmap64_rerun_rows,
        vmap64_state_lanes,
    )
    from carbon.development_session.paired_inference import (
        InferencePairFailure,
        infer_frozen_once,
    )
    from carbon.scoring import subset_repeat_evidence as subset

    material = adapter.discovery._material
    kit = material["construction_kit"]
    pack = adapter.discovery.evaluation_pack_snapshot.manifest_digest
    inputs, output_shape = _graded_query(material, artifacts)
    try:
        # (the promise and the key first: neither missing ever reaches the pack)
        promise = subset.registered_promise(kit["id"], kit["version"])
        speed_key = getattr(adapter, "speed_sample_key", None)
        subset.grade_key(speed_key, submission_id, "key-check")
        strata = subset.bank_strata(
            kit["id"], kit["version"], _subset_bank(adapter, inputs)
        )
        sealed, keyed = subset.plan(
            speed_key,
            submission_id,
            challenge=kit["id"],
            version=kit["version"],
            strata=strata,
        )
    except subset.SubsetRepeatRefused as refused:
        raise RetentionUnavailable(refused.code) from refused
    positions = subset.positions_of(sealed, keyed)
    # one write-once file per registered promise (a changed promise re-plans; the old file stays as history)
    tag = hashlib.sha256(_json(list(promise))).hexdigest()[:16]
    path = _private_evaluation_directory(result, submission_id) / (
        f"subset-repeat-{tag}.json"
    )
    if _side_exists(path):
        cached = _side_bytes(path, _pair_read_limit(adapter, artifacts))
        try:
            document = json.loads(cached)
            same = (
                document.get("sealed_positions") == sealed
                and document.get("keyed_positions") == keyed
                and document.get("submission_id") == submission_id
                and document.get("evaluation_pack_digest") == pack
            )
        except (ValueError, AttributeError):
            same = False
        if not same:
            raise RetentionUnavailable("subset_repeat_cache_not_this_draw")
        return cached
    owner = adapter.owner(submission_id) if regrade is None else regrade.owner
    provider = adapter._provider(owner)
    limits = material["construction_limits_document"]
    policy = limits["reconstruction_resource_policy"]
    interface = material["interface_document"]
    accuracy = adapter.discovery.evaluation_pack_snapshot.read_json_role(
        adapter.discovery.evaluation_pack_public_root,
        "public",
        "accuracy_definition",
        max_bytes=65536,
    )
    if (
        type(accuracy) is not dict
        or accuracy.get("paired_repeat_procedure") != "per_case"
    ):
        raise RetentionUnavailable("subset_repeat_procedure_unregistered")
    recipe = (
        ConstructionRecipe.from_dict(_served_recipe(adapter, submission_id))
        if regrade is None
        else regrade.recipe
    )
    # A vmap-64 version (`direct_graph_construction_worker.VMAP64_INFERENCE_VERSIONS`) graded each row in an isolated lane
    # of a chunk of the model's own L lanes, bit for bit only beside the same companions and padding: the fresh process
    # re-runs the ORIGINAL chunks that hold every drawn row (`vmap64_rerun_rows` at the model's L), never single rows,
    # and the side file names L so the scorer picks each drawn row's answer from that run. Every other version queries
    # the drawn rows themselves.
    lanes, queried = None, positions
    if (kit["id"], kit["version"]) in vmap64_versions:
        try:
            lanes = vmap64_state_lanes(
                kit["id"],
                kit["version"],
                artifacts["state.npz"],
                recipe,
                material["allowlist_bytes"],
            )
        except (KeyError, TypeError, ValueError, RuntimeError) as exc:
            raise RetentionUnavailable("subset_repeat_lanes_unavailable") from exc
        queried, _where = vmap64_rerun_rows(positions, len(inputs), lanes)
    rows = np.ascontiguousarray(inputs[queried])
    rows_shape = (len(queried), *tuple(output_shape)[1:])
    image = _inference_image_of(provider, regrade, submission_id)

    def attempt(retry):
        return infer_frozen_once(
            provider.ledger,
            owner=owner,
            identity=subset.run_identity(pack, submission_id, retry=retry),
            inference_image=image,
            recipe=recipe,
            challenge_binding={
                "challenge_id": kit["id"],
                "challenge_version": kit["version"],
                "train_digest": kit["train_digest"],
                "interface_digest": kit["interface_digest"],
                "construction_limits_digest": kit["construction_limits_digest"],
            },
            limits_document=limits,
            state_bytes=artifacts["state.npz"],
            expected_state_digest=entry["state_digest"],
            inputs=rows,
            expected_output_shape=rows_shape,
            expected_output_dtype=output_dtype(interface),
            allowlist_bytes=material["allowlist_bytes"],
            seconds=policy["inference_wall_seconds_max"],
            total_seconds=policy["total_reconstruction_wall_seconds_max"],
            accelerator=getattr(provider, "inference_accelerator", None),
            procedure="per_case",
        )

    walls = 0
    while True:
        try:
            run = attempt(walls > 0)
            break
        except InferencePairFailure as failure:
            if not _is_candidate_wall_hit(failure.cause):
                raise _incomplete("subset_repeat_incomplete", failure) from failure
            walls += 1
            if walls == 2:
                stopped = CandidateWallLimitReached(CANDIDATE_WALL_LIMIT_REACHED)
                # the closed public pass name of the repeat (exam feedback v8), unchanged by the subset form
                stopped.carbon_pass = "inference_pair"
                raise stopped from failure
    raw = subset.side_file(
        challenge=kit["id"],
        version=kit["version"],
        evaluation_pack_digest=pack,
        submission_id=submission_id,
        n_rows=len(inputs),
        sealed=sealed,
        keyed=keyed,
        lanes=lanes,
        run=run.evidence,
    )
    _write_side(path, raw)
    return raw


def _unblock_timing():
    """A door grading in parallel (`grade_sequencer`): give up this grade's session container BEFORE taking the
    process-wide pair-read lock (`pair_read_bound`), so the idle container never sits on the lane's cores while this
    grade waits. No-op for an unsequenced grade.
    """
    from . import grade_sequencer

    if grade_sequencer.current() is not None:
        from carbon.development_session.research_carrier import yield_grade_session

        yield_grade_session()


def _menu_rowcheck_outputs(
    evidence, entry, subset, subset_shape, out_dtype, procedure, identities
):
    """The fresh instance's flat raw answers of a re-check run: ONE fresh operation (`paired_inference.infer_frozen_once`;
    V2's R1 (a), 18 Nov 2026: the answers are compared with the graded pass's, the second instance only repeated the
    pair's repeatability, which the subset repeat covers). Read under the pair reader's own phase checks
    (`inference_pair_evidence._phase`: operation, controls, originals, receipt and accounting bound), with the run's
    ledger identity one of ``identities``' children and the state bound to the graded entry's. Unreadable = Carbon's gap.
    """
    import numpy as np

    from carbon.development_session.bundle_construction_worker import (
        _digest,
        _tensors,
    )
    from carbon.development_session.paired_inference import (
        ONCE_SCHEMA,
        repeat_identity,
    )
    from carbon.scoring import inference_pair_evidence as pair_reader
    from carbon.scoring import pair_read_bound

    try:
        width = 1
        for n in tuple(subset_shape)[1:]:
            width *= int(n)
        ledgers = {repeat_identity(identity) for identity in identities}
        # read under a ceiling sized from the subset's own shape (a menu version's re-check: Motor / Cooling 1.8 only)
        _unblock_timing()
        with pair_read_bound.raised(pair_read_bound.pair_bytes(len(subset), width)):
            value = pair_reader._parse(_json(evidence), pair_reader._MAX_BYTES, "pair")
            phase = value["repeat"]
            ledger = phase["accounting"]["ledger_identity"]
            if not (
                value["schema"] == ONCE_SCHEMA
                and value["execution_boundary"] == "C03_DOCKER"
                and value["scientific_qualification"] is False
                and value["official_eligible"] is False
                and value["state_digest"] == entry["state_digest"]
                and value["inputs_digest"] == _digest(_tensors(inputs=subset))
                and value["logical_prediction_rows"] == len(subset)
                and ledger in ledgers
            ):
                raise RetentionUnavailable("menu_rowcheck_evidence_unreadable")
            outputs = pair_reader._phase(
                phase,
                {
                    "recipe_digest": value["recipe_digest"],
                    "state_digest": entry["state_digest"],
                    "inputs_digest": value["inputs_digest"],
                    "operation_ids": [phase["worker_operation"]],
                    "ledger_identities": [ledger],
                    "controls_digests": [phase["controls_digest"]],
                    "input_shape": list(subset.shape),
                    "output_shape": list(subset_shape),
                    "input_dtype": str(subset.dtype),
                    "output_dtype": str(np.dtype(out_dtype)),
                },
                0,
                procedure,
            )[0]
    except (pair_reader.PairEvidenceRefused, KeyError, TypeError, ValueError) as exc:
        raise RetentionUnavailable("menu_rowcheck_evidence_unreadable") from exc
    return list(outputs)


def _served_recipe(adapter, submission_id):
    """The admitted recipe dict of a served task (its provider's own request)."""
    return (
        adapter._provider(adapter.owner(submission_id))._requests[submission_id].recipe
    )


#: The basis record of a vmap-64 version's structural row check: its side file holds the RETAINED GRADED rows, never a
#: fresh re-run, and this host-private record (beside it) says so (`pool_menu.read_rowcheck_side_file` is strict).
ROWCHECK_BASIS_SCHEMA = "carbon.lean-recipe.menu-rowcheck-basis.v1"
ROWCHECK_BASIS = "STRUCTURAL_ISOLATED_VMAP64"
#: The tests that prove a vmap-64 graded row is a function of that row alone (R1 code path + the planted cross-row model).
ROWCHECK_PROOF_TESTS = (
    "tests/cpu/test_motor18_vmap64_row_isolation.py::test_every_bank_prediction_of_motor_1_8_is_an_isolated_lane",
    "tests/cpu/test_motor18_vmap64_row_isolation.py::test_the_planted_model_really_depends_on_its_batch_rows",
    (
        "tests/cpu/test_motor18_vmap64_row_isolation.py::"
        "test_under_isolated_lanes_a_rows_answer_ignores_its_companion_lanes"
    ),
)


#: The structural row check could not be proven to read rows of the isolated vmap-64 pass: Carbon's, typed. Refused
#: rather than run as a real re-check, which would compare the graded rows against another program's.
ROWCHECK_STRUCTURAL_UNPROVEN = "menu_rowcheck_structural_unproven"


def _structural_rowcheck(
    adapter, result, submission_id, artifacts, regrade, positions, path, tag, material
):
    """A vmap-64 version's menu row check with NO inference operation (owner "Yes and yes", Lead ledger ~09:xx: "record
    row independence as STRUCTURAL under the 64-row mode ... IN PLACE OF re-predicting rows"; Lead trim change 3, V-Motor
    and V2B to sign). Every graded row was answered in its own isolated lane (the R1 code path and the planted cross-row
    test, `ROWCHECK_PROOF_TESTS`), so the side file holds the RETAINED GRADED rows at the keyed positions (unchanged,
    `pool_menu.rowcheck_plan`) and the measure reads D = 0 by construction. The graded rows must come from the vmap
    program (CV-Motor-B, condition 1, FAIL CLOSED): the retained graded-inference digest must equal this version's vmap
    program's digest recomputed now, the program the regrade query names must BE that vmap program (every lane one real
    case: row i in lane i % L of chunk i // L, the other batch rows zero), and the model's lane count must be a
    registered vmap one (1..64, `vmap64_lanes`). Anything unproven is `ROWCHECK_STRUCTURAL_UNPROVEN` (a real re-check
    would compare different programs); a grade with no recorded graded inference is `VMAP64_NEEDS_SEALED_PACK`. A
    write-once host-private basis record beside the side file says the rows are the graded ones, never a fresh run,
    and the row check is never repeatability evidence."""
    from carbon.development_session.data import write_once
    from carbon.development_session.direct_graph_construction_worker import (
        VMAP64_LANES,
        vmap64_infer_program,
        vmap64_state_lanes,
    )
    from carbon.scoring import pool_menu

    recorded = getattr(regrade, "graded_inference_sha256", None)
    if regrade is None or recorded is None:
        raise RetentionUnavailable(VMAP64_NEEDS_SEALED_PACK)
    kit = material["construction_kit"]
    try:
        image = _inference_image_of(adapter._provider(regrade.owner), regrade)
        current = _graded_inference_digest(adapter, material, regrade.recipe, image)
        program = _graph_regrade_query(
            adapter.discovery, material, recipe=regrade.recipe
        ).get("program")
        vmap_program = vmap64_infer_program(kit["id"], kit["version"])
        lanes = vmap64_state_lanes(
            kit["id"],
            kit["version"],
            artifacts["state.npz"],
            regrade.recipe,
            material["allowlist_bytes"],
        )
    except (AttributeError, KeyError, TypeError, ValueError, RuntimeError) as exc:
        raise RetentionUnavailable(ROWCHECK_STRUCTURAL_UNPROVEN) from exc
    if (
        recorded != current
        or program != vmap_program
        or type(lanes) is not int
        or not 1 <= lanes <= VMAP64_LANES
    ):
        raise RetentionUnavailable(ROWCHECK_STRUCTURAL_UNPROVEN)
    try:
        graded = json.loads(artifacts["predictions.json"])
        rows = [[float(v) for v in graded[p]] for p in positions]
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        raise RetentionUnavailable("menu_rowcheck_graded_rows_unreadable") from exc
    side = pool_menu.rowcheck_side_file(positions, rows)
    directory = _private_evaluation_directory(result, submission_id)
    write_once(
        directory / f"menu-rowcheck-basis-{tag}.json",
        _json(
            {
                "schema": ROWCHECK_BASIS_SCHEMA,
                "basis": ROWCHECK_BASIS,
                "side_file_sha256": _sha(side),
                "positions_sha256": _sha(_json(positions)),
                "graded_predictions_sha256": _sha(artifacts["predictions.json"]),
                "graded_inference_sha256": recorded,
                "program_sha256": _sha(vmap_program.encode()),
                "lanes": lanes,
                "repeatability_evidence": False,
                "proof_tests": list(ROWCHECK_PROOF_TESTS),
            }
        ),
    )
    _write_side(path, side)
    return side


def _menu_rowcheck_raw(adapter, submission_id, result, artifacts, entry, regrade=None):
    """A menu-D version's row-independence re-check (Carbon Validator-B 7 Nov (1); Validator-2B 7 Nov conditions 1-4):
    a FRESH instance of the retained model answers a keyed subset of the graded query in a keyed order
    (`pool_menu.rowcheck_plan`, key derive_key(K_crown, 'd-menu-rowcheck')), kept write-once beside the dual
    measurement as a host-private side file (`pool_menu.rowcheck_side_file`). None for every version whose registration
    has no ``menu`` block: nothing runs and nothing changes for it.

    The query runs as ONE fresh operation with a new identity, under the pair's own carrier, checks, budget and wall caps
    (`infer_frozen_once`; V2's R1 (a), 18 Nov 2026: was two, `infer_frozen_pair`). Any fault of Carbon's is
    `RetentionUnavailable` (FAILED_INFRA, the slot given back); a candidate wall hit is retried once and a second is the
    candidate's typed failure, exactly as before.
    """
    import numpy as np

    from carbon.challenge_validator import crown_hold
    from carbon.development_session.construction_recipe import ConstructionRecipe
    from carbon.development_session.direct_graph_construction_worker import (
        VMAP64_INFERENCE_VERSIONS as vmap64_versions,
    )
    from carbon.development_session.paired_inference import (
        InferencePairFailure,
        infer_frozen_once,
    )
    from carbon.scoring import pool_exam, pool_menu, pool_version

    # Nothing of the adapter is read unless the version this receiver serves is a menu version (`crown_hold.install`
    # in serve(), from its material's challenge key): every other version, and every grade outside a menu receiver,
    # is untouched (gate422: reading the kit first broke adapters with no construction kit). A menu grade with no
    # re-check refuses in the measure (menu_rowcheck_unavailable), fail closed.
    # A version with no menu that registers its own row check (`pool_menu.RowCheckRule`) runs the same re-check.
    if not (crown_hold.ACTIVE or crown_hold.ROW_CHECK):
        return None
    try:
        material = adapter.discovery._material
        kit = material["construction_kit"]
        served = (kit["id"], kit["version"])
    except (AttributeError, KeyError, TypeError) as exc:
        raise RetentionUnavailable("menu_rowcheck_unavailable") from exc
    if not (
        crown_hold.menu_registered(*served) or crown_hold.row_check_registered(*served)
    ):
        return None
    try:
        rule = pool_version.registered_row_rule(kit["id"], kit["version"])
    except (pool_version.PoolConstantsNotRegistered, pool_exam.ExamRefused) as exc:
        raise RetentionUnavailable("menu_rowcheck_unavailable") from exc
    if rule is None:
        raise RetentionUnavailable("menu_rowcheck_unavailable")
    inputs, output_shape = _graded_query(material, artifacts)
    try:
        positions = pool_menu.rowcheck_plan(
            len(inputs), rule.rowcheck[2], pool_menu.rowcheck_key(), epoch=rule.epoch
        )
    except pool_exam.ExamRefused as exc:
        raise RetentionUnavailable(exc.code) from exc
    if not positions:  # (rowcheck_plan never yields none today; TE-B should-fix 2)
        raise RetentionUnavailable("menu_rowcheck_evidence_unreadable")
    # One write-once file per registered epoch (TE-B should-fix 1): a regrade after a menu rotation computes the new
    # epoch's re-check instead of re-using the old subset (which the measure would refuse: a grade stall). A cached file
    # whose positions are not this epoch's plan is Carbon's fault, never re-used.
    tag = hashlib.sha256(rule.epoch.encode()).hexdigest()[:16]
    path = _private_evaluation_directory(result, submission_id) / (
        f"menu-rowcheck-{tag}.json"
    )
    if _side_exists(path):
        cached = _side_bytes(path, _pair_read_limit(adapter, artifacts))
        try:
            same = pool_menu.read_rowcheck_side_file(cached)["positions"] == positions
        except pool_exam.ExamRefused:
            same = False
        if not same:
            raise RetentionUnavailable("menu_rowcheck_cache_not_this_epoch")
        return cached
    if (kit["id"], kit["version"]) in vmap64_versions:
        # vmap-64: row independence is STRUCTURAL, so no inference runs (owner "Yes and yes"; Lead, trim change 3)
        return _structural_rowcheck(
            adapter,
            result,
            submission_id,
            artifacts,
            regrade,
            positions,
            path,
            tag,
            material,
        )
    recipe = (
        ConstructionRecipe.from_dict(_served_recipe(adapter, submission_id))
        if regrade is None
        else regrade.recipe
    )
    # (A vmap-64 version never reaches here: its row check is structural, `_structural_rowcheck`, above.) Every other
    # version's fresh instance queries the keyed subset in the keyed order.
    queried = positions
    subset = np.ascontiguousarray(inputs[queried])
    subset_shape = (len(queried), *tuple(output_shape)[1:])
    owner = adapter.owner(submission_id) if regrade is None else regrade.owner
    provider = adapter._provider(owner)
    limits = material["construction_limits_document"]
    policy = limits["reconstruction_resource_policy"]
    interface = material["interface_document"]
    accuracy = adapter.discovery.evaluation_pack_snapshot.read_json_role(
        adapter.discovery.evaluation_pack_public_root,
        "public",
        "accuracy_definition",
        max_bytes=65536,
    )
    if type(accuracy) is not dict:
        raise RetentionUnavailable("inference_pair_procedure_unreadable")
    procedure = accuracy.get("paired_repeat_procedure", "batched_measured")
    image = _inference_image_of(provider, regrade, submission_id)

    # a NEW identity form (one operation, never an earlier pair's): the run and its one wall retry
    base = (
        "menu-rowcheck-once-"
        + adapter.discovery.evaluation_pack_snapshot.manifest_digest
        + "-"
        + submission_id
    )
    identities = (base, base + "-wall-retry")

    def attempt(suffix):
        return infer_frozen_once(
            provider.ledger,
            owner=owner,
            identity=base + suffix,
            inference_image=image,
            recipe=recipe,
            challenge_binding={
                "challenge_id": kit["id"],
                "challenge_version": kit["version"],
                "train_digest": kit["train_digest"],
                "interface_digest": kit["interface_digest"],
                "construction_limits_digest": kit["construction_limits_digest"],
            },
            limits_document=limits,
            state_bytes=artifacts["state.npz"],
            expected_state_digest=entry["state_digest"],
            inputs=subset,
            expected_output_shape=subset_shape,
            expected_output_dtype=output_dtype(interface),
            allowlist_bytes=material["allowlist_bytes"],
            seconds=policy["inference_wall_seconds_max"],
            total_seconds=policy["total_reconstruction_wall_seconds_max"],
            accelerator=getattr(provider, "inference_accelerator", None),
            procedure=procedure,
        )

    walls = 0
    while True:
        try:
            pair = attempt("" if walls == 0 else "-wall-retry")
            break
        except InferencePairFailure as failure:
            if not _is_candidate_wall_hit(failure.cause):
                raise _incomplete("menu_rowcheck_incomplete", failure) from failure
            walls += 1
            if walls == 2:
                stopped = CandidateWallLimitReached(CANDIDATE_WALL_LIMIT_REACHED)
                stopped.carbon_pass = "menu_rowcheck"
                raise stopped from failure
    flat = _menu_rowcheck_outputs(
        pair.evidence,
        entry,
        subset,
        subset_shape,
        output_dtype(interface),
        procedure,
        identities,
    )
    width = len(flat) // len(queried)
    if not width or width * len(queried) != len(flat):
        raise RetentionUnavailable("menu_rowcheck_evidence_unreadable")
    rows = [flat[i * width : (i + 1) * width] for i in range(len(queried))]
    side = pool_menu.rowcheck_side_file(positions, rows)
    _write_side(path, side)
    return side


#: The custody side file of one grade's SEPARATE relation-gate pass (owner RB20-L1L3-SEPARATE-GATE-PASS): the padded
#: batch asked (gate rows and keyed decoys, review-c 15485), the fresh instance's answers in batch order, the plan's
#: digest, the gate and decoy batch positions, the decoys' scored-design indices and the graded query's row count. The
#: seed is never written (re-derived from the host key and the grade id). v1 files (no decoys) are refused.
RELATION_GATE_PASS_SCHEMA = "carbon.exam.relation-gate-pass.v2"
_RELATION_GATE_PASS_KEYS = frozenset(
    {
        "schema",
        "rows",
        "answers",
        "plan_digest",
        "gate_positions",
        "decoy_positions",
        "decoy_indices",
        "graded_count",
    }
)


def _relation_gate_side_file(rows, answers, asked):
    return json.dumps(
        {
            "schema": RELATION_GATE_PASS_SCHEMA,
            "rows": [[float(v) for v in row] for row in rows],
            "answers": [[float(v) for v in row] for row in answers],
            "plan_digest": asked.plan_digest,
            "gate_positions": [int(p) for p in asked.gate_positions],
            "decoy_positions": [int(p) for p in asked.decoy_positions],
            "decoy_indices": [int(i) for i in asked.decoy_indices],
            "graded_count": int(asked.graded_count),
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()


def _read_relation_gate_side_file(raw):
    """The body of a kept gate-pass side file (`_RELATION_GATE_PASS_KEYS`), or `RetentionUnavailable` (Carbon's)."""
    try:
        body = json.loads(raw)
        ok = (
            type(body) is dict
            and set(body) == _RELATION_GATE_PASS_KEYS
            and body["schema"] == RELATION_GATE_PASS_SCHEMA
            and type(body["plan_digest"]) is str
            and type(body["rows"]) is list
            and type(body["answers"]) is list
            and len(body["rows"]) == len(body["answers"])
            and all(type(row) is list for row in (*body["rows"], *body["answers"]))
            and type(body["graded_count"]) is int
            and all(
                type(body[key]) is list and all(type(v) is int for v in body[key])
                for key in ("gate_positions", "decoy_positions", "decoy_indices")
            )
        )
    except (TypeError, ValueError):
        ok = False
    if not ok:
        raise RetentionUnavailable("relation_gate_evidence_unreadable")
    return body


def _relation_gate_raw(adapter, submission_id, result, artifacts, entry, regrade=None):
    """A version's SEPARATE multi-row law gate pass (owner RB20-L1L3-SEPARATE-GATE-PASS): the staged evidence
    ``{"seed", "answers", "plan_digest", "decoys", "graded_count"}`` for `relation_gate_grade.staged`, or None for every
    version that registers no GateSet (nothing is run or staged for it). The plan's rows are padded with keyed decoys
    (scored designs) to exactly the graded query's row count, every row at a keyed batch position (review-c 15485).

    The graded query is untouched. The plan is made from the per-grade custody seed (host key, grade id = the pack's
    manifest digest and the submission id) and the scored designs the measure grades on, read from the same accuracy
    definition the producer measures with (the public role plus the carried bank's pool material,
    `pool_version.relation_scored_rows_of`). ONE fresh instance of the retained model answers the padded batch
    (`infer_frozen_once`, as the menu re-check: same carrier, checks, budget and wall caps, a new identity); A is the
    graded answers of the scored designs (`relation_gate_grade.grade`), and each decoy answer must equal its graded
    answer. The rows, answers, plan digest and layout are kept write-once beside the dual measurement (custody only).
    Any fault of Carbon's is `RetentionUnavailable` (FAILED_INFRA, the slot given back); a candidate wall hit is retried
    once and a second is the candidate's typed failure, exactly as the re-check.
    """
    import numpy as np

    from carbon.development_session.construction_recipe import ConstructionRecipe
    from carbon.development_session.paired_inference import (
        InferencePairFailure,
        infer_frozen_once,
    )
    from carbon.scoring import (
        pool_exam,
        pool_version,
        relation_gate_grade,
        sealed_batch_source,
    )

    # Nothing of the adapter is read unless some version registers a GateSet, and nothing runs unless the served kit
    # is one (a gated version with nothing staged refuses in the measure: relation_gate_evidence_unavailable).
    if not relation_gate_grade.REGISTERED:
        return None
    try:
        material = adapter.discovery._material
        kit = material["construction_kit"]
        served = (kit["id"], kit["version"])
    except (AttributeError, KeyError, TypeError):
        return None
    if served not in relation_gate_grade.REGISTERED:
        return None
    snapshot = adapter.discovery.evaluation_pack_snapshot
    try:
        sealed = sealed_batch_source.resolve(
            challenge=adapter.challenge_id,
            version=adapter.challenge_version,
            selected_pack=snapshot,
            private_root=adapter.discovery.evaluation_pack_private_root,
            development_adapter=None,
            copy_hotkey=getattr(adapter, "copy_hotkey", None),
        )
    except (sealed_batch_source.SealedBankRefused, ValueError, KeyError) as exc:
        raise RetentionUnavailable("relation_gate_bank_unavailable") from exc
    if sealed is None or not getattr(sealed[1], "POOL_GRADED", False):
        raise RetentionUnavailable("relation_gate_pack_is_not_pool_graded")
    pool = sealed[0].get("pool") if type(sealed[0]) is dict else None
    if type(pool) is not dict:
        raise RetentionUnavailable("relation_gate_bank_unavailable")
    try:
        # the producer's own read of the role (`physical_dual_pack`), its pool material from the carried bank
        accuracy = snapshot.read_json_role(
            adapter.discovery.evaluation_pack_public_root,
            "public",
            "accuracy_definition",
            max_bytes=1024 * 1024,
        )
    except ValueError as exc:
        raise RetentionUnavailable("relation_gate_definition_unreadable") from exc
    if type(accuracy) is not dict:
        raise RetentionUnavailable("relation_gate_definition_unreadable")
    definition = {**accuracy, pool_version.POOL_KEY: pool}
    try:
        scored, input_dtype, names = pool_version.relation_scored_rows_of(
            kit["id"], kit["version"], definition
        )
    except pool_exam.ExamRefused as exc:
        raise RetentionUnavailable(exc.code) from exc
    grade_id = snapshot.manifest_digest + "-" + submission_id
    # the gate batch is padded with keyed decoys to exactly the graded query's row count (review-c 15485)
    inputs, output_shape = _graded_query(material, artifacts)
    try:
        asked = relation_gate_grade.separate_for(
            kit["id"], kit["version"], pool, grade_id, scored, len(inputs), input_dtype
        )
    except relation_gate_grade.RelationGateRefused as exc:
        raise RetentionUnavailable(exc.code) from exc
    if asked is None:
        return None
    # the gate rows are model input rows in the delivered query's own column order and dtype
    if (
        list(names) != list(pool.get("input_names") or ())
        or asked.rows.ndim != 2
        or asked.rows.shape[1] != inputs.shape[1]
        or inputs.dtype != np.dtype(input_dtype)
    ):
        raise RetentionUnavailable("relation_gate_query_contract_changed")

    def evidence(answers):
        try:
            return relation_gate_grade.evidence_of(asked, answers)
        except relation_gate_grade.RelationGateRefused as exc:
            raise RetentionUnavailable(exc.code) from exc

    # One write-once file per pack: a retry or regrade of this grade re-makes the same plan and re-uses its answers; a
    # cached file of another plan is Carbon's fault, never re-used.
    tag = hashlib.sha256(snapshot.manifest_digest.encode()).hexdigest()[:16]
    path = _private_evaluation_directory(result, submission_id) / (
        f"relation-gates-{tag}.json"
    )
    if _side_exists(path):
        cached = _read_relation_gate_side_file(
            _side_bytes(path, _pair_read_limit(adapter, artifacts))
        )
        try:
            kept = np.asarray(cached["rows"], dtype=float).reshape(
                -1, asked.rows.shape[1]
            )
        except (TypeError, ValueError) as exc:
            raise RetentionUnavailable("relation_gate_evidence_unreadable") from exc
        layout = all(
            cached[key] == [int(v) for v in getattr(asked, key)]
            for key in ("gate_positions", "decoy_positions", "decoy_indices")
        )
        if (
            cached["plan_digest"] != asked.plan_digest
            or cached["graded_count"] != asked.graded_count
            or not layout
            or not np.array_equal(kept, asked.rows.astype(float))
        ):
            raise RetentionUnavailable("relation_gate_cache_not_this_plan")
        return evidence(cached["answers"])
    if not len(asked.rows):
        _write_side(path, _relation_gate_side_file([], [], asked))
        return evidence([])
    recipe = (
        ConstructionRecipe.from_dict(_served_recipe(adapter, submission_id))
        if regrade is None
        else regrade.recipe
    )
    subset = np.ascontiguousarray(asked.rows)
    owner = adapter.owner(submission_id) if regrade is None else regrade.owner
    provider = adapter._provider(owner)
    limits = material["construction_limits_document"]
    policy = limits["reconstruction_resource_policy"]
    interface = material["interface_document"]
    procedure = accuracy.get("paired_repeat_procedure", "batched_measured")
    image = _inference_image_of(provider, regrade, submission_id)

    # a NEW identity form (one operation, never an earlier pass's): each batch's run and its one wall retry. The pass is
    # `asked.batches` batches of exactly the graded query's row count, each asked of its own fresh instance (B12, Lead
    # 19082); one batch keeps the identities it always had.
    root = "relation-gate-once-" + snapshot.manifest_digest + "-" + submission_id

    def batch_base(index):
        return root if asked.batches == 1 else f"{root}-b{index}"

    def attempt(base, rows, rows_shape, suffix):
        return infer_frozen_once(
            provider.ledger,
            owner=owner,
            identity=base + suffix,
            inference_image=image,
            recipe=recipe,
            challenge_binding={
                "challenge_id": kit["id"],
                "challenge_version": kit["version"],
                "train_digest": kit["train_digest"],
                "interface_digest": kit["interface_digest"],
                "construction_limits_digest": kit["construction_limits_digest"],
            },
            limits_document=limits,
            state_bytes=artifacts["state.npz"],
            expected_state_digest=entry["state_digest"],
            inputs=rows,
            expected_output_shape=rows_shape,
            expected_output_dtype=output_dtype(interface),
            allowlist_bytes=material["allowlist_bytes"],
            seconds=policy["inference_wall_seconds_max"],
            total_seconds=policy["total_reconstruction_wall_seconds_max"],
            accelerator=getattr(provider, "inference_accelerator", None),
            procedure=procedure,
        )

    answers = []
    for index in range(asked.batches):
        rows = np.ascontiguousarray(asked.batch(index))
        rows_shape = (len(rows), *tuple(output_shape)[1:])
        base = batch_base(index)
        walls = 0
        while True:
            try:
                once = attempt(
                    base, rows, rows_shape, "" if walls == 0 else "-wall-retry"
                )
                break
            except InferencePairFailure as failure:
                if not _is_candidate_wall_hit(failure.cause):
                    raise RetentionUnavailable("relation_gate_incomplete") from failure
                walls += 1
                if walls == 2:
                    # D19 X1 (Lead, review-b audit, model-eval 19224): the separate pass is Carbon's own extra
                    # inference (about 12 batches on RB), so a wall stop in it is Carbon's: never the candidate's, the
                    # grade FAILED under this Carbon code, its slot given back and its fee credited
                    raise RetentionUnavailable(RELATION_GATE_WALL_STOP) from failure
        try:
            flat = _menu_rowcheck_outputs(
                once.evidence,
                entry,
                rows,
                rows_shape,
                output_dtype(interface),
                procedure,
                (base, base + "-wall-retry"),
            )
        except RetentionUnavailable as exc:
            raise RetentionUnavailable("relation_gate_evidence_unreadable") from exc
        width = len(flat) // len(rows)
        if not width or width * len(rows) != len(flat):
            raise RetentionUnavailable("relation_gate_evidence_unreadable")
        answers.extend(flat[i * width : (i + 1) * width] for i in range(len(rows)))
    _write_side(path, _relation_gate_side_file(subset, answers, asked))
    return evidence(answers)


def _single_call_raw(
    adapter, submission_id, result, artifacts, entry, regrade=None, runner=None
):
    """The pool versions' speed evidence (M4 Layer B; GPU_REBUILD_RULINGS section 8), kept write-once beside the
    dual measurement as a host-private side file (never a ScoreLab role, never a public byte).

    After the graded inference, the same inference container runs Carbon's derived single-call program over
    `SAMPLE` pool rows, one call each after one public warm-up call. The rows are drawn from the canonical bank's
    pool rows by HMAC-SHA256 under the receiver's K_speed (derived per pool set on the custody host; never the
    copy key) over the domain tag and the submission id (`single_call_timing.sample_seed`): only the indices cross into the container, as host-private
    control. The 20 outputs must equal the graded run's on the same rows (a graph that answers differently when
    timed is the candidate's, recorded in the file); anything that stops the stage leaves the grade UNAVAILABLE
    with a typed reason (Carbon's gap), never a pass and never a candidate failure. A retry reads the retained
    bytes and never replays an identity."""
    import numpy as np

    from carbon.challenge_validator import speed_match
    from carbon.development_session import single_call_timing
    from carbon.development_session.bundle_construction_worker import (
        INFER_PROGRAM,
        _infer_state,
        rebuild_wall_kwargs,
    )
    from carbon.development_session.construction_recipe import (
        ConstructionRecipe,
        RecipeRefused,
    )
    from carbon.development_session.data import write_once

    path = _private_evaluation_directory(result, submission_id) / "single-call.json"
    if path.exists() or path.is_symlink():
        return _private_measurement_bytes(path, 1024**2)
    key = getattr(adapter, "speed_sample_key", None)
    if type(key) is not bytes or len(key) < 32:
        raise RetentionUnavailable("single_call_key_unavailable")
    owner = adapter.owner(submission_id) if regrade is None else regrade.owner
    provider = adapter._provider(owner)
    if getattr(provider, "inference_accelerator", None) is not None:
        # The official grade, its repeat pair and its speed all run on the grading CPU (GPU_REBUILD_RULINGS 1-3:
        # rebuild on the GPU, grade on the CPU; the speed ceiling is the grading CPU's). A receiver whose
        # inference image is a GPU worker is a practice host: its pool grade is unavailable, never a GPU timing.
        raise RetentionUnavailable("single_call_needs_the_cpu_grading_image")
    material = adapter.discovery._material
    kit = material["construction_kit"]
    # None (exact, as before) for every version but a vmap-64 one, whose registered tolerance must be set: unset or
    # malformed is a version-wide Carbon gap, typed, never exact and never a guess (checked before anything runs)
    try:
        tolerance = speed_match.tolerance(kit["id"], kit["version"])
    except speed_match.SpeedMatchUnregistered as gap:
        raise RetentionUnavailable(gap.code) from gap
    limits = material["construction_limits_document"]
    policy = limits["reconstruction_resource_policy"]
    interface = material["interface_document"]
    snapshot = adapter.discovery.evaluation_pack_snapshot
    try:
        from carbon.challenge_kit import physical_pack
        from carbon.scoring import sealed_batch_source

        sealed = sealed_batch_source.resolve(
            challenge=adapter.challenge_id,
            version=adapter.challenge_version,
            selected_pack=snapshot,
            private_root=adapter.discovery.evaluation_pack_private_root,
            development_adapter=None,
            copy_hotkey=getattr(adapter, "copy_hotkey", None),
        )
        if sealed is None or not getattr(sealed[1], "POOL_GRADED", False):
            raise RetentionUnavailable("single_call_pack_is_not_pool_graded")
        bank = sealed[0]
        delivered, _shape = _graded_query(material, artifacts)
        seed = single_call_timing.sample_seed(key, submission_id)
        indices = single_call_timing.delivered_indices(bank, delivered, seed)
        # The warm-up row is PUBLIC: the first row of the version's public development bank.
        public = np.asarray(
            physical_pack.development_bank(
                adapter.challenge_id, adapter.challenge_version
            )["inputs"]
        )[0:1].astype(delivered.dtype)
        graded = json.loads(artifacts["predictions.json"])
        graph_query = (
            _graph_regrade_query(
                adapter.discovery,
                material,
                recipe=(
                    ConstructionRecipe.from_dict(
                        provider._requests[submission_id].recipe
                    )
                    if regrade is None
                    else regrade.recipe
                ),
            )
            if "worker-evidence.json" in artifacts
            else {}
        )
        derived = single_call_timing.program(graph_query.get("program", INFER_PROGRAM))
        # A vmap-64 grade re-queued after `speed_outputs_disagree` (its ONE automatic retry, review of 15 Nov finding 2)
        # times AGAIN, warm-up and calls, under its own identity: the same identity would hand back the earlier
        # operation's answers. The graded bytes are reused. Every other version keeps its identity, as before.
        attempt = (
            None
            if tolerance is None
            else _requeue_attempt(
                getattr(adapter, "ledger", None),
                (
                    regrade.origin_task_id
                    if regrade is not None and regrade.counted
                    else submission_id
                ),
            )
        )
        name = hashlib.sha256(
            (snapshot.manifest_digest + "|" + submission_id).encode()
        ).hexdigest() + ("" if attempt is None else f"-attempt{attempt}")
        ceiling = _speed_ceiling(adapter)

        def timed(identity):
            return _infer_state(
                provider.ledger,
                owner=owner,
                identity=identity,
                inference_image=_inference_image_of(provider, regrade, submission_id),
                recipe=(
                    ConstructionRecipe.from_dict(
                        provider._requests[submission_id].recipe
                    )
                    if regrade is None
                    else regrade.recipe
                ),
                binding={
                    "challenge_id": kit["id"],
                    "challenge_version": kit["version"],
                    "train_digest": kit["train_digest"],
                    "interface_digest": kit["interface_digest"],
                    "construction_limits_digest": kit["construction_limits_digest"],
                },
                state=artifacts["state.npz"],
                state_digest=entry["state_digest"],
                inputs=delivered,
                expected_output_shape=(
                    single_call_timing.SAMPLE,
                    *tuple(material["expected_output_shape"])[1:],
                ),
                expected_output_dtype=output_dtype(interface),
                allowlist_bytes=material["allowlist_bytes"],
                seconds=policy["inference_wall_seconds_max"],
                accelerator=getattr(provider, "inference_accelerator", None),
                runner=runner,
                single_call={"indices": indices, "warmup": public},
                # The version's registered rebuild wall (a graph-route-v2 / pool version's is
                # longer than the carrier's default 600 s): without it the carrier refuses the
                # allowance ('bounded worker wall allowance required', valV3 2026-10-27).
                **rebuild_wall_kwargs(limits),
                **{**graph_query, "program": derived},
            )

        # SPEED IN-LANE (owner, 17 Nov 2026): the timed calls run ONCE in the grade's own lane, on its pinned cores,
        # beside the other lanes; that verdict is final (no timing gate, no solo rerun).
        def outputs_match(stage):
            """The timed answers against the graded run on the same rows: False is the candidate's; a vmap-64
            disagreement beyond the tolerance is CARBON's (two programs of ours), typed unavailable, FAILED_INFRA.
            """
            if tolerance is None:
                return single_call_timing.outputs_match_graded(
                    stage.predictions, graded, indices
                )
            if speed_match.outputs_agree(stage.predictions, graded, indices, tolerance):
                return True
            raise RetentionUnavailable(speed_match.DISAGREE)

        stage, match = _speed_stage(
            timed,
            name,
            ceiling,
            outputs_match=outputs_match,
            runs_dir=_private_evaluation_directory(result, submission_id)
            / "single-call-runs",
        )
        call_s = stage.receipt["single_call"]["call_s"]
        document = single_call_timing.side_file(
            indices=indices,
            warmup_digest=stage.receipt["single_call"]["warmup_digest"],
            call_s=call_s,
            outputs_match=match,
            operation=stage.worker_operation,
        )
        single_call_timing.read_side_file(_json(document))  # the reader's own check
    except RetentionUnavailable:
        raise
    except single_call_timing.SingleCallRefused as refused:
        raise RetentionUnavailable(refused.code) from refused
    except (RecipeRefused, ValueError, KeyError, TypeError) as failure:
        raise RetentionUnavailable("single_call_stage_incomplete") from failure
    raw = _json(document)
    write_once(path, raw)
    return raw


#: The in-lane speed stage's identity prefix (a run on the grade's own lane cores, owner 17 Nov 2026).
SPEED_LANE_PREFIX = "speed-lane-"
#: HISTORICAL (no solo rerun since 17 Nov 2026, never raised now): a speed stage that failed under contention and whose
#: solo rerun could not get a quiet host, Carbon's (FAILED_INFRA). Kept so earlier records read the same.
SPEED_ALONE_NOT_QUIET = "single_call_alone_host_not_quiet"


def _speed_ceiling(adapter):
    """The registered speed ceiling (seconds per design) of the adapter's Challenge, or None when none is registered. A
    version whose registered row cannot be read is Carbon's failure, never a stage with no ceiling.
    """
    from carbon.challenge_registry import speed_gate

    try:
        return speed_gate.ceiling_seconds(
            adapter.challenge_id, getattr(adapter, "challenge_version", None)
        )
    except speed_gate.SpeedGateRefused as refused:
        raise RetentionUnavailable(refused.code) from refused
    except (KeyError, AttributeError, TypeError, ZeroDivisionError):
        return None


def _speed_stage(timed, name, ceiling, *, outputs_match, runs_dir):
    """The speed stage. ``timed(identity)`` runs the 20 timed calls; ``outputs_match(stage)`` is the timed-vs-graded
    answers check. Returns ``(stage, outputs match)``.

    Owner, 17 Nov 2026: ONE run, in the grade's own lane on its pinned cores (the timing protection), beside the other
    lanes. No timing gate and no solo rerun: its verdict against the registered ceiling is final, either way. An outputs
    mismatch is the candidate's. The run has a FRESH identity (numbered from the runs this grade already recorded) and is
    recorded write-once in ``runs_dir`` the moment it ends, so a retry never replays it. Without a registered ceiling
    (None) the stage runs once under its timing identity, unrecorded, as before.
    """
    if ceiling is None:
        stage = timed("single-call-" + name)
        return stage, outputs_match(stage)
    k = len(_recorded_runs(runs_dir))
    identity = f"{SPEED_LANE_PREFIX}{name}-r{k}"
    stage = timed(identity)
    run = _speed_run("in_lane", stage, ceiling, identity)
    run["outputs_match"] = outputs_match(stage)
    _write_run(runs_dir, k, run)
    return stage, run["outputs_match"]


def _recorded_runs(runs_dir):
    """The speed runs this grade already recorded (``NN.json``), in order."""
    if not runs_dir.is_dir():
        return []
    return sorted(
        path.name
        for path in runs_dir.iterdir()
        if path.name.endswith(".json") and not path.name.startswith(".")
    )


def _write_run(runs_dir, index, run):
    """One speed run's record (host-private, write-once; CV-Motor L12433 (1): both medians kept in the speed evidence)."""
    from carbon.development_session.data import write_once

    runs_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    write_once(
        runs_dir / f"{index:02d}.json",
        _json({"schema": "carbon.lean-recipe.speed-run.v2", **run}),
    )


def _speed_run(kind, stage, ceiling, identity):
    """One speed run's record: its median against the registered ceiling."""
    from carbon.scoring import pool_exam

    call_s = stage.receipt["single_call"]["call_s"]
    verdict = pool_exam.single_call_speed_gate(call_s, ceiling_seconds=ceiling)
    return {
        "run": kind,
        "identity": identity,
        "operation": stage.worker_operation,
        "median_seconds": verdict["median_seconds"],
        "ceiling_seconds": ceiling,
        "passed": verdict["passed"],
    }


#: The retained graded predictions were produced by a different inference (program text, staged modules or worker
#: image) than the one a comparison against them would run now (review of 15 Nov, findings 1 and 1b): Carbon's, never
#: the candidate's (FAILED_INFRA, slot released). Retried automatically (`auto_retry`), uncharged on the task's own row:
#: the hand-back leaves a ``.regenerate`` mark (`infra_requeue.REGENERATE_CAUSES`), so the retry's regrade takes a fresh
#: generation and its graded pass runs again under the current program (a switch needs no drain to idle for it).
GRADED_PROGRAM_CHANGED = "graded_program_changed"
#: A vmap-64 version graded without a regrade's record: the task's own inference on a NON-SEALED pack (regrade None).
#: Motor 1.8 is only ever graded on its sealed pool pack (`_counted_bank_grade`), so this is never its path; typed,
#: version-wide and not retried (`auto_retry`), never a comparison against unrecorded bytes.
VMAP64_NEEDS_SEALED_PACK = "vmap64_grade_needs_sealed_pack"


def _graded_inference_digest(adapter, material, recipe, image):
    """ONE digest of everything that decides a graph's graded bytes besides its state and query: the inference
    program text, every staged module the worker gets (names and bytes, sorted) and the worker image id. Recorded beside
    a vmap-64 regrade's graded pass and recomputed, the same way, before any comparison against it.
    """
    from carbon.development_session.bundle_construction_worker import (
        _checked_binding,
        _stage_bundle_modules,
    )

    kit = material["construction_kit"]
    binding = _checked_binding(
        recipe,
        {
            "challenge_id": kit["id"],
            "challenge_version": kit["version"],
            "train_digest": kit["train_digest"],
            "interface_digest": kit["interface_digest"],
            "construction_limits_digest": kit["construction_limits_digest"],
        },
    )
    query = _graph_regrade_query(adapter.discovery, material, recipe=recipe)
    files, _codec = _stage_bundle_modules(binding, training=False)
    files.update(query.get("staged_files") or {})
    return _sha(
        _json(
            {
                "schema": "carbon.lean-recipe.graded-inference.v1",
                "program_sha256": _sha(query["program"].encode()),
                "staged_files": {name: _sha(files[name]) for name in sorted(files)},
                "inference_image_id": image.image_id,
            }
        )
    )


def _check_graded_program(adapter, material, artifacts, regrade):
    """Refuse a comparison against retained graded bytes made by another inference.

    For a vmap-64 version (`direct_graph_construction_worker.VMAP64_INFERENCE_VERSIONS`) the repeat pair, the single
    calls, the menu row check and the subset repeat must run the SAME inference as the retained graded pass, or a
    bit-exact comparison would charge a switch to the candidate (MODEL_ROW_DEPENDENT, a failed paired repeat). The
    regrade records `_graded_inference_digest` beside its graded pass (its operations file); a different or missing
    record is `GRADED_PROGRAM_CHANGED`, and a vmap-64 grade with no regrade at all is `VMAP64_NEEDS_SEALED_PACK`.
    Every other version is unchecked, as before.
    """
    from carbon.development_session.direct_graph_construction_worker import (
        VMAP64_INFERENCE_VERSIONS,
    )

    if "worker-evidence.json" not in artifacts:
        return
    try:
        kit = material["construction_kit"]
        key = (kit["id"], kit["version"])
    except (KeyError, TypeError):
        return
    if key not in VMAP64_INFERENCE_VERSIONS:
        return
    if regrade is None:
        raise RetentionUnavailable(VMAP64_NEEDS_SEALED_PACK)
    recorded = getattr(regrade, "graded_inference_sha256", None)
    image = _inference_image_of(adapter._provider(regrade.owner), regrade)
    if recorded is None or recorded != _graded_inference_digest(
        adapter, material, regrade.recipe, image
    ):
        raise RetentionUnavailable(GRADED_PROGRAM_CHANGED)


def _requeue_attempt(ledger, submission_id):
    """The attempt number of this task's re-queue (`ExamCap.mark_requeued`: 2 for its one automatic retry), or None
    when it was never re-queued."""
    try:
        with ledger._db() as db:
            row = db.execute(
                "SELECT attempt FROM exam_requeues WHERE submission_id=?",
                (submission_id,),
            ).fetchone()
    except Exception:  # noqa: BLE001 - no ledger or no requeue table: never re-queued
        return None
    return row[0] if row is not None and type(row[0]) is int else None


def _propagated_carbon_failures():
    """Carbon's own failures that leave a grade FAILED_INFRA through the grader's give-back (`auto_grade._fail`: slot
    released, one automatic retry where transient), never an UNAVAILABLE evaluation filed as graded.
    """
    from carbon.challenge_validator import speed_match

    return frozenset(
        {
            GRADED_PROGRAM_CHANGED,
            VMAP64_NEEDS_SEALED_PACK,
            speed_match.DISAGREE,
            speed_match.UNREGISTERED,
            SPEED_ALONE_NOT_QUIET,
        }
    )


#: The reasons a miner's grade still ends as an UNAVAILABLE evaluation (filed as graded: terminal, its slot returned) when
#: the retention catch-all meets them; every other reason there is Carbon's (`_carbon_failure`). V2-L2-RETENTION-20261120:
#: (a) the candidate's own: a timed query that scores differently from its graded run; (b) the miner's quota (with its
#: plain message, `_limit_message`); (c) MIXED codes that also wrap the miner's own program failure (OOM, exit, refused
#: output); the three incomplete-run codes are now kept ONLY for that cause (`_incomplete`); (d) bytes a bundle's
#: Python can write in the same container (the single-call receipt, the producer's authentication of retained receipts), until a read shows they are
#: out of the miner's reach; plus the early wall stop, the candidate's typed outcome.
_KEPT_UNAVAILABLE = frozenset(
    {
        "timed_query_disagrees",
        "epoch_limit_reached",
        "exam_daily_allowance_reached",
        "inference_pair_incomplete",
        "subset_repeat_incomplete",
        "menu_rowcheck_incomplete",
        "single_call_receipt_differs",
        "dual_native_inference_binding",
        "early_wall_stop",
    }
)
#: A closed code (the grader's marker vocabulary, `auto_grade._code`): never a value.
_CLOSED_CODE = re.compile(r"[a-z0-9_.:-]{1,96}")


def _reason_code(exc):
    """The closed code of a reason the catch-all met: a typed refusal's own code (``.code``, or the first argument of the
    scoring refusals that carry it there), else ``retention_<class name>``. Fixed strings only, never a value.
    """
    code = (
        exc.code
        if isinstance(exc, RetentionUnavailable)
        else getattr(exc, "code", None)
    )
    if type(code) is not str and type(exc).__name__ in (
        "PrivateEvaluationEvidenceRefused",
        "DualScoreRefused",
    ):
        code = exc.args[0] if exc.args else None
    if type(code) is str and _CLOSED_CODE.fullmatch(code):
        return code
    return "retention_" + type(exc).__name__.lower()


def _carbon_failure(exc, *, miner_grade, filing):
    """The code to give a reason back as Carbon's (the grader's FAILED_INFRA: uncharged, re-run by `auto_retry`'s rules and
    caps), or None to end the grade UNAVAILABLE as before. The five `_propagated_carbon_failures` always go back; any other
    reason goes back only for a miner's own grade (an uncounted regrade's UNAVAILABLE is already retried by its caller),
    never once the pool filing has started (from there the grade may be a crown input, V2 18 Nov 2026), and never for a
    `_KEPT_UNAVAILABLE` reason (V2-L2-RETENTION-20261120)."""
    code = _reason_code(exc)
    if code in _propagated_carbon_failures():
        return code
    if not miner_grade or filing or code.split(":", 1)[0] in _KEPT_UNAVAILABLE:
        return None
    return code


def _retain_selected_pack_evaluation(
    adapter,
    submission_id,
    result,
    artifacts,
    evidence=None,
    regrade=None,
    pool_store=None,
    repeat=None,
):
    """Apply only trusted, versioned measurement evidence after bank custody.

    ``repeat`` is the crown decision's second grade of an ordinary retention (a regrade carries its own).
    """
    if result.get("evaluation_pack_digest") is None:
        return result
    cap = reservation = None
    #: the reservation this grade settled COUNTED, until its result reaches the miner (the Ladder write, after the try)
    counted = None
    #: a miner's own grade (not an uncounted operator/rehearsal regrade), and whether its pool filing has started
    miner_grade = regrade is None or getattr(regrade, "counted", False) is True
    filing = False
    try:
        from carbon.development_session.data import write_once
        from carbon.scoring import dual_score
        from carbon.scoring.engine import ScoreEngine
        from carbon.scoring.private_evaluation_evidence import (
            bind_private_evaluation_evidence,
        )

        discovery = adapter.discovery
        snapshot = discovery.evaluation_pack_snapshot
        private_root = discovery.evaluation_pack_private_root
        score_document = snapshot.read_json_role(
            private_root, "private", "score_pack", max_bytes=65536
        )
        if (
            type(score_document) is not dict
            or score_document.get("schema") != dual_score.PACK_SCHEMA
        ):
            return result
        graph = "worker-evidence.json" in artifacts
        if not graph and (
            type(evidence) is not dict
            or type(evidence.get("inference_operation")) is not str
            or type(evidence.get("inference_image_id")) is not str
        ):
            raise RetentionUnavailable("dual_model_originals_unavailable")
        from carbon.scoring import battery_dual_pack, physical_adapters
        from carbon.scoring.private_evaluation_source import (
            produce_registered_dual_measurement,
        )

        # Validator-only: Battery's adapter is never imported by the shared
        # dispatch, which miner surfaces reach (physical_adapters).
        physical_adapters.register(battery_dual_pack)
        from carbon.scoring import battery_sealed_dual_pack, sealed_batch_source

        sealed_batch_source.register(battery_sealed_dual_pack)

        source = snapshot.read_source_registration(private_root)
        # The daily allowance, the epoch limit and the exam key's age refuse here, before
        # any grading (and so before any exam wear); the slot is settled once the
        # outcome is known.
        from carbon.challenge_validator import exam_cap

        # Recovery of crashed reservations runs at receiver start-up, never here.
        cap = exam_cap.ExamCap(
            adapter.ledger, cadence=getattr(adapter, "exam_cadence", None)
        )
        # An uncounted REGRADE (operator, rehearsal) bypasses the cap; a COUNTED bank grade and an
        # ordinary retention take a GRADED slot for the miner's own submission id.
        uncounted = regrade is not None and not regrade.counted
        record_id = (
            regrade.origin_task_id
            if regrade is not None and regrade.counted
            else submission_id
        )
        hotkey = adapter.owner(submission_id) if regrade is None else regrade.owner
        # design A: reservations in claim order (the owner's open above runs before, outside the turn)
        from . import grade_sequencer

        grade_sequencer.reserve_turn()
        reservation = cap.reserve(
            hotkey=hotkey,
            challenge_id=adapter.challenge_id,
            challenge_version=adapter.challenge_version,
            # The sealed exam's identity: the pack digest binds the case bank, so a
            # rotation that changes the bank starts new counts.
            exam_key=snapshot.manifest_digest,
            submission_id=record_id,
            block=(
                exam_cap.submission_block(
                    adapter.ledger, adapter.contract_digest, record_id
                )
                if not uncounted
                else None
            ),
            regrade=uncounted,
        )
        # the order-dependent reservation is made: later grades may reserve now, as the counted bank grade does
        # (`_counted_bank_grade`), not after this grade's whole pass (Lead, 19 Nov 2026)
        grade_sequencer.claimed()
        queries = [artifacts["inputs.npz"]]
        registered = _register_retained_pack_source(
            adapter,
            submission_id,
            result,
            trusted_job=source["trusted_job"],
            registration=source["benchmark_registration"],
            ordered_query_bytes=queries,
            evaluation_version=source["evaluation_version"],
        )
        if graph:
            originals = _graph_originals(artifacts)
        else:
            # A bundle has no worker-evidence.json: its originals are the inference
            # receipt, the predictions and the trusted task evidence's identities.
            originals = {
                "inference_receipt_raw": artifacts["inference-receipt.json"],
                "predictions_raw": artifacts["predictions.json"],
                "bundle_evidence_raw": _json(
                    {
                        "schema": "carbon.lean-recipe.bundle-inference-evidence.v1",
                        "inference_operation": evidence["inference_operation"],
                        "inference_image_id": evidence["inference_image_id"],
                        "state_digest": registered["entry"]["state_digest"],
                        "predictions_digest": registered["entry"]["prediction_digest"],
                    }
                )
                + b"\n",
            }
        # A per-case graded query (graph or bundle) carries its pinned timed query.
        if "timed-query-receipt.json" in artifacts:
            originals["timed_query"] = {
                "receipt_raw": artifacts["timed-query-receipt.json"],
                "registered_sha256": _sha(artifacts["timed-query-receipt.json"]),
                **(
                    {"predictions_raw": artifacts["timed-query-predictions.json"]}
                    if "timed-query-predictions.json" in artifacts
                    else {}
                ),
            }
        # Before any comparison against the retained graded bytes (the pair or the subset repeat, the single calls, the
        # menu row check, whose vmap-64 form reads them under the basis STRUCTURAL_ISOLATED_VMAP64):
        # they were made by the program those comparisons run.
        _check_graded_program(
            adapter, getattr(discovery, "_material", None), artifacts, regrade
        )
        # Graph and bundle alike: the paired repeat is what the KOTH comparison
        # binds (v4). Never gates retention: this runs after bank custody, and a
        # missing or failed pair leaves the evaluation UNAVAILABLE with a typed reason.
        # A subset version (Motor 1.8) runs ONE keyed subset repeat instead of the pair: its side file rides in the same
        # repeat-evidence slot, read only by that version's own producer (`subset_repeat_produce`).
        # A ROW-CHECK-REPEAT version (owner hot fixes, 7 Dec 2026: Motor 1.10, Ribbed Bracket 2.1, AI Chip Cooling 1.1)
        # runs no pair at all: its repeat is its row check's fresh keyed re-check (below), read by `pool_subset_repeat`.
        rowcheck_repeat = _rowcheck_repeat_version(adapter)
        subset_repeat = _subset_repeat_version(adapter)
        if not rowcheck_repeat:
            pair_raw = (_subset_repeat_raw if subset_repeat else _inference_pair_raw)(
                adapter,
                submission_id,
                result,
                artifacts,
                registered["entry"],
                regrade,
            )
            originals["inference_pair_raw"] = pair_raw
            originals["inference_pair_sha256"] = _sha(pair_raw)
        # A pool-graded pack also grades the SPEED of single-design calls: its evidence is the receiver's own
        # side file, kept beside the dual measurement and read by the producer only (a missing one leaves the
        # evaluation UNAVAILABLE, typed).
        from carbon.scoring import pool_exam

        single_call = (
            _single_call_raw(
                adapter, submission_id, result, artifacts, registered["entry"], regrade
            )
            if pool_exam.SPEED_GATE in score_document.get("hard_gates", ())
            else None
        )
        if single_call is not None:
            if "timed_query" in originals:
                raise RetentionUnavailable("pool_has_no_timed_query")
            # The binding re-derives the model's speed (the single-call median) from the same bytes.
            originals["single_call_raw"] = single_call
        # A menu-D version's fresh keyed re-check (None, and nothing run, for every other version).
        menu_rowcheck = _menu_rowcheck_raw(
            adapter, submission_id, result, artifacts, registered["entry"], regrade
        )
        # A version registering multi-row law gates: its separate gate pass (None, and nothing run, for every other)
        relation_gates = _relation_gate_raw(
            adapter, submission_id, result, artifacts, registered["entry"], regrade
        )
        from carbon.scoring import pool_menu, relation_gate_grade

        # (a menu-D version's re-check is staged for the measure, never passed through a producer file: None stages
        # nothing for every other version)
        if rowcheck_repeat:
            if menu_rowcheck is None:
                # the row check IS this version's repeat: none ran, so nothing can be graded (Carbon's gap)
                raise RetentionUnavailable("rowcheck_repeat_unavailable")
            from carbon.scoring.pool_subset_repeat import (
                produce_registered_dual_measurement,
            )
        elif subset_repeat:
            from carbon.scoring.subset_repeat_produce import (
                produce_registered_dual_measurement,
            )
        from carbon.scoring import grade_breakdown

        _unblock_timing()  # the produce takes the process-wide pair-read lock
        # A pool-graded version's measure also hands back THIS grade's custody accuracy record and SE basis (`captured`,
        # empty for every other version), never through a producer file: the sidecars below come from the official grade
        # itself, not from a second measure (door-code item 5, 19 Nov 2026). The grade's own values are kept for the king
        # statistics too (`grade_breakdown.staged`): what a pool grade offers is written below, beside its measurement,
        # and nothing is remeasured
        with (
            pool_menu.staged_rowcheck(menu_rowcheck),
            relation_gate_grade.staged(relation_gates),
            pool_exam.staged_capture() as captured,
            grade_breakdown.staged() as keep,
        ):
            prepared = produce_registered_dual_measurement(
                selected_pack=snapshot,
                public_root=discovery.evaluation_pack_public_root,
                private_root=private_root,
                entry=registered["entry"],
                trusted_job=source["trusted_job"],
                registration=source["benchmark_registration"],
                references=registered["references"],
                graph_originals=originals,
                evaluation_source_receipt_raw=registered[
                    "evaluation_source_receipt_raw"
                ],
                timing_step=_timing_step(adapter),
                copy_hotkey=getattr(adapter, "copy_hotkey", None),
                single_call_raw=single_call,
            )
        directory = _private_evaluation_directory(result, submission_id)
        measurement_path = directory / "dual-measurement.json"
        pin_path = directory / "dual-measurement-registration.json"
        write_once(measurement_path, prepared.raw)
        write_once(
            pin_path,
            _json(
                {
                    "schema": "carbon.lean-recipe.private-dual-registration.v1",
                    "task_id": submission_id,
                    "entry_id": result["entry_id"],
                    "evaluation_pack_digest": snapshot.manifest_digest,
                    "dual_measurement_sha256": prepared.sha256,
                }
            ),
        )
        raw = _private_measurement_bytes(measurement_path, 1024**2)
        pin = json.loads(_private_measurement_bytes(pin_path, 65536))
        expected_pin = {
            "schema": "carbon.lean-recipe.private-dual-registration.v1",
            "task_id": submission_id,
            "entry_id": result["entry_id"],
            "evaluation_pack_digest": snapshot.manifest_digest,
            "dual_measurement_sha256": prepared.sha256,
        }
        if pin != expected_pin or _sha(raw) != pin["dual_measurement_sha256"]:
            raise RetentionUnavailable("dual_measurement_registration_changed")
        benchmark = json.loads(raw)["benchmark"]
        _keep_grade_breakdown(
            keep,
            directory,
            adapter,
            submission_id,
            snapshot,
            benchmark,
            prepared.sha256,
        )
        scoring = ScoreEngine.score_dual_benchmark_v4(
            benchmark, registered["score_pack"]
        )
        # The exam was applied: a graded outcome keeps the slot, anything else gives it back.
        settled_state = cap.settle(
            reservation,
            scoring["models"][0]["status"],
            lane_seconds=(
                None
                if uncounted
                else _rebuild_lane_seconds(
                    adapter, record_id, evidence, snapshot.manifest_digest
                )
            ),
        )
        counted = reservation if settled_state == "COUNTED" else None
        reservation = None
        expected_result = _sha(
            (
                json.dumps(
                    scoring, sort_keys=True, separators=(",", ":"), allow_nan=False
                )
                + "\n"
            ).encode("utf-8")
        )
        task_root = _owner_directory(result["artifact_path"], "task_artifacts")
        bind_inputs = {
            "entry": registered["entry"],
            "custody_receipt_raw": _private_measurement_bytes(
                task_root.parent / (submission_id + ".custody.json"), 1024**2
            ),
            "trusted_job": source["trusted_job"],
            "registration": source["benchmark_registration"],
            "references": registered["references"],
            "measured_model": prepared.measured_model,
            "score_pack": registered["score_pack"],
            "graph_originals": originals,
            "expected_result_digest": expected_result,
            "ordered_query_bytes": queries,
            "evaluation_source_receipt_raw": registered[
                "evaluation_source_receipt_raw"
            ],
            "expected_evaluation_pack_digest": snapshot.manifest_digest,
            "dual_measurement_receipt_raw": raw,
            "registered_dual_measurement_sha256": pin["dual_measurement_sha256"],
            "selected_evaluation_pack": snapshot,
        }
        source_pin = registered["registered_source_receipt_sha256"]
        # The binding re-authenticates the retained originals (the worker evidence carries the predictions as base64: 16.8 MB at
        # Motor 1.8's 2564 x 240) OUTSIDE the producer's own sized ceiling, so it reads under this bank's bound too.
        with _sized_pair_ceiling(adapter, artifacts):
            binding = bind_private_evaluation_evidence(
                registered_source_receipt_sha256=source_pin, **bind_inputs
            )
        binding_path = directory / "private-evaluation-binding.json"
        write_once(binding_path, _json(binding))
        write_once(directory / INSTALLED_COMMIT_SIDECAR, _json(_installed_commit()))
        # CROWN-CONFIRMATION-SET: this grade's number on the hidden confirmation rows (None for a version with none),
        # bound to this grade's dual measurement; filed beside its evaluation, read only by the crown decision
        from carbon.challenge_validator import crown_official

        confirmation = crown_official.confirmation_record(
            captured, snapshot.manifest_digest, pin["dual_measurement_sha256"]
        )
        if uncounted and regrade.promotion is not None:
            # The regrade record re-binds the same evidence (`retain_private`), so it reads under the bank's bound too:
            # outside it, Motor 1.9's worker evidence (about 1000 x 246 as base64) passed the default 4 MiB and every
            # real 1.9 regrade refused regrade_record_benchmark_reduction_refused (custody-ops, 3 Dec 2026).
            with _sized_pair_ceiling(adapter, artifacts):
                regraded = _record_regraded_evidence(regrade, bind_inputs, source_pin)
            _file_confirmation(
                regrade.promotion,
                regrade.file_as or regrade.origin_task_id,
                regraded,
                confirmation,
            )
        accuracy_record = None
        if captured:
            # A pool-graded version (Motor 1.8 on 116 among them, whose development adapter `_pool_graded` reads is not
            # the sealed pool adapter, so it kept neither sidecar nor any gate failure): both from this grade's measure.
            # Operator evidence after the binding exists: whatever goes wrong here, the grade goes on (V2 on d31ca579).
            try:
                accuracy_record = _write_captured_exam_se(
                    submission_id,
                    snapshot,
                    directory,
                    scoring,
                    benchmark,
                    captured,
                )
            except Exception as failure:  # noqa: BLE001 - never the grade
                accuracy_record = None
                _journal(
                    "grade_exam_se_failed",
                    task=submission_id,
                    error=type(failure).__name__,
                )
            # R3 (owner TRUST-AMPLIFIER): a trust version's T over the admitted cells, custody only (None and nothing
            # read for every version that registers no trust, `pool_trust.registered`)
            _write_trust_record(
                adapter, submission_id, snapshot, directory, artifacts, captured
            )
        elif (regrade is not None and regrade.exam_se) or _pool_graded(adapter):
            # The SE bootstrap re-validates the retained originals (`physical_dual_pack._inputs`), so it reads under the
            # bank's bound too: outside it a pool grade's SE and accuracy sidecars went UNAVAILABLE on the 4 MiB default.
            with _sized_pair_ceiling(adapter, artifacts):
                accuracy_record = _write_exam_se(
                    adapter,
                    snapshot,
                    directory,
                    registered,
                    source,
                    originals,
                    scoring,
                )
        koth = None
        if pool_store is not None and not uncounted:
            # The pool filing re-binds the same evidence (`PoolStore.record_private_evaluation` -> the binding), so it
            # reads under the bank's bound too: at Motor 1.8's 2611 x 240 the worker evidence is 16.8 MB and the default
            # 4 MiB refused it as benchmark_reduction_refused, which `_contend` turned into koth_comparison {"error"}
            # (nothing filed in the pool, no contention), with the grade itself bound (13 Nov, found by the whole-chain read).
            # V2 (18 Nov 2026): from here the grade may become a crown input, so the slot is never given back after this
            # point (a free grade that could crown), nor is any failure from here given back as Carbon's (`_carbon_failure`)
            counted = None
            filing = True
            with _sized_pair_ceiling(adapter, artifacts):
                koth = _contend(
                    adapter,
                    pool_store,
                    record_id,
                    artifacts,
                    bind_inputs,
                    source_pin,
                    regrade.repeat if regrade is not None else repeat,
                    confirmation=confirmation,
                )
    except (
        ImportError,
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
    ) as exc:
        if isinstance(exc, CandidateWallLimitReached):
            settled = _settle_candidate_wall_hit(
                cap, reservation, result, getattr(exc, "carbon_pass", None)
            )
            if not uncounted:
                # A counted wall stop is the miner's graded outcome: it reaches the Ladder (and so the board) as
                # NOT_SCORED / TIMED_OUT (Lead 15 Nov), never as nothing.
                settled["ladder_feedback_state"] = _record_stop_ladder(
                    adapter,
                    record_id,
                    WALL_STOP_STATUS,
                    lambda: registered["entry"]["recipe_digest"],
                )
            return settled
        if reservation is not None:
            # Grading did not complete (infrastructure or evidence), so the slot is returned.
            cap.settle(reservation, "UNAVAILABLE")
        if counted is not None:
            # V2 (18 Nov 2026, funds): the slot was settled COUNTED and a later step failed before the result reached the
            # miner (the Ladder is written only after this block): the charge is ours, the slot goes back
            cap.give_back_unfinished(counted)
        carbon_code = _carbon_failure(exc, miner_grade=miner_grade, filing=filing)
        if carbon_code is not None:
            # Carbon's own failure (review of 15 Nov, finding 2; over-broad rules audit, V2-L2-RETENTION-20261120): the
            # grader gives it back as FAILED_INFRA (the slot is already back above, once), under its own closed code
            _journal("retention_carbon_failure", task=submission_id, code=carbon_code)
            if isinstance(exc, RetentionUnavailable) and exc.code == carbon_code:
                raise
            raise RetentionUnavailable(carbon_code) from exc
        reason = (
            str(exc)
            if isinstance(exc, RetentionUnavailable)
            else getattr(exc, "code", type(exc).__name__)
        )
        return {
            **result,
            "private_evaluation_state": "UNAVAILABLE",
            "private_evaluation_reason": reason,
            **_limit_message(adapter, submission_id, reason),
        }
    except BaseException:
        # any other ending after the COUNTED settle (a receiver stop: `Unavailable("direct_receiver_stopping")`, live 116
        # 18 Nov 2026 21:53Z) also never reached the miner: the slot goes back, then the ending goes on as before
        if counted is not None:
            cap.give_back_unfinished(counted)
        raise
    return {
        **result,
        "private_evaluation_state": "BOUND_DEVELOPMENT_ONLY",
        "private_evaluation_path": binding_path,
        # A regrade's graded row (operator-only): the set-level grade of a pack set
        # reads it for each batch.
        **(
            {
                "graded_row": scoring["models"][0],
                # The pin this evaluation registered in owner custody (the set
                # grade files its KOTH evaluation under the same one).
                "registered_source_receipt_sha256": source_pin,
            }
            if uncounted
            else {}
        ),
        # An uncounted regrade is not a graded submission of the miner: it never feeds the Ladder.
        **(
            {}
            if uncounted
            else {
                "ladder_feedback_state": _record_ladder(
                    adapter,
                    record_id,
                    exam_key=snapshot.manifest_digest,
                    exam_version=source["evaluation_version"],
                    gates=registered["score_pack"]["hard_gates"],
                    graded=scoring["models"][0],
                    recipe_digest=registered["entry"]["recipe_digest"],
                    leg_minimums={
                        name: leg["minimum"]
                        for name, leg in registered["score_pack"]["legs"].items()
                    },
                    score_pack=registered["score_pack"],
                    accuracy=accuracy_record,
                )
            }
        ),
        **({} if koth is None else {"koth_comparison": koth}),
    }


def _limit_message(adapter, submission_id, reason):
    """``{"private_evaluation_message": sentence}`` for the two limit refusals (one graded exam per Challenge per
    round), with the next round's block and time when the signed block is known; ``{}`` for any other reason.
    """
    from carbon.challenge_validator import exam_cap

    block = exam_cap.submission_block(
        adapter.ledger, adapter.contract_digest, submission_id
    )
    retry = (
        exam_cap.next_round(block)
        if reason == "epoch_limit_reached" and block is not None
        else None
    )
    message = exam_cap.plain_text(reason, retry)
    return {} if message is None else {"private_evaluation_message": message}


def _pool_graded(adapter) -> bool:
    """Whether the version is pool graded: its grade writes the exam-total SE sidecar every time, so the weekly
    fresh-draw check is never UNAVAILABLE for want of one (exam-refresh audit, gap 2).
    """
    from carbon.scoring import private_evaluation_source

    try:
        module = private_evaluation_source._physical_adapter(
            adapter.challenge_id, adapter.challenge_version
        )
    except Exception:  # noqa: BLE001
        return False
    return getattr(module, "POOL_GRADED", False) is True


#: The resamples of a pool grade's exam-total SE (as `_write_exam_se`).
_SE_RESAMPLES = 200


def _journal(event, **fields):
    """One JSON line on stderr (the receiver's journal): the event, its UTC time and closed fields only (a task id, a
    status, a refusal code, an exception type name), never a value. Guarded: a log line never stops a grade (V2 on
    46560738 / d31ca579)."""
    try:
        import sys
        import time

        print(
            json.dumps(
                {
                    "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "event": event,
                    **fields,
                },
                sort_keys=True,
            ),
            file=sys.stderr,
            flush=True,
        )
    except Exception:  # noqa: BLE001, S110 - a log line never stops a grade
        pass


def _official_basis(captured, benchmark):
    """The captured SE basis, checked to be the OFFICIAL grade's: its total must be the benchmark's own
    0.5 A + 0.5 D (the dual measurement the grade was scored from), else ``capture_not_official`` (V2 on d31ca579,
    evidence A). A grade with any failed mandatory gate has no total: ``gated``."""
    from carbon.scoring import physical_dual_pack as physical
    from carbon.scoring import pool_exam

    model = benchmark["models"][0]
    gates = model["gates"]
    if type(gates) is not dict or any(v != "PASS" for v in gates.values()):
        return {"gated": True}
    if "se_basis" in captured:
        return captured["se_basis"]  # the measure's own gated basis (no total)
    basis = captured["se_basis_of"]()
    legs = model["measurements"]
    a_value = legs[physical.METRICS["A"]]["value"]
    d_value = legs[physical.METRICS["D"]]["value"]
    official = 0.5 * a_value + 0.5 * d_value
    total = basis.get("total") if type(basis) is dict else None
    bound = 1e-12 * max(1.0, abs(official))
    if type(total) is not float or abs(total - official) > bound:
        raise pool_exam.ExamRefused("capture_not_official")
    return basis


def _write_captured_exam_se(
    submission_id, snapshot, directory, scoring, benchmark, captured
):
    """A pool grade's two custody sidecars from THIS grade's own measure (`pool_exam.staged_capture`), write-once beside
    the binding, and its accuracy record (None when the version has none, or on any failure here) for the gate-failure
    feedback.

    - `exam_rotation.SE_SIDECAR`: the target-cluster SE of the exam total (`pool_exam.target_bootstrap_se`, the same
      computation as `pool_exam_se`), or UNAVAILABLE with the reason: ``gated`` when any mandatory gate failed (the
      subset repeat's own gates included, which the pool measure never sees), ``capture_not_official`` when the
      captured basis is not the scored measure's (`_official_basis`), the measure's refusal code, or
      ``bootstrap_failed:<type>``. The scored basis is derived here (``se_basis_of``), after the producer call, never
      under its lock.
    - `exam_rotation.ACCURACY_SIDECAR`: the custody accuracy record, gate-failed grades included.

    Never raises: these are operator evidence, never the grade, and never on the crown's path (lesson 5). A write that
    fails is one journal line (``grade_sidecar_unwritten``); each grade logs ``grade_exam_se`` (status, reason and
    its seconds); anything else is ``grade_exam_se_failed`` with the exception type and returns None.
    """
    try:
        import time

        from carbon.challenge_validator import exam_rotation
        from carbon.development_session.data import write_once
        from carbon.scoring import pool_exam

        started = time.monotonic()
        accuracy = captured.get("accuracy")
        exam_key = snapshot.manifest_digest
        document = {
            "schema": exam_rotation.SE_SCHEMA,
            "exam_key": exam_key,
            "resamples": _SE_RESAMPLES,
        }
        try:
            document["total"] = scoring["models"][0].get("score")
            spread, sizes = pool_exam.target_bootstrap_se(
                _official_basis(captured, benchmark),
                exam_key,
                resamples=_SE_RESAMPLES,
            )
            document.update(standard_error=spread, status="MEASURED", n_targets=sizes)
        except pool_exam.ExamRefused as refused:
            document.update(status="UNAVAILABLE", reason=refused.code)
        except Exception as failure:  # noqa: BLE001
            document.pop("standard_error", None)
            document.update(
                status="UNAVAILABLE",
                reason="bootstrap_failed:" + type(failure).__name__,
            )
        sidecars = [(exam_rotation.SE_SIDECAR, document)]
        if accuracy is not None:
            sidecars.append(
                (
                    exam_rotation.ACCURACY_SIDECAR,
                    {
                        "schema": exam_rotation.ACCURACY_SIDECAR_SCHEMA,
                        "exam_key": exam_key,
                        "record": accuracy,
                    },
                )
            )
        verdicts = _gate_verdict_sidecar(exam_key, captured.get("gate_verdicts"))
        if verdicts is not None:
            sidecars.append((exam_rotation.GATE_VERDICTS_SIDECAR, verdicts))
        relation = captured.get("relation_gates")
        if relation is not None:
            # custody only (B12): counts, ids and digests of the relation-gate grade, never a row or an answer
            sidecars.append(
                (
                    exam_rotation.RELATION_SIDECAR,
                    {
                        "schema": exam_rotation.RELATION_SIDECAR_SCHEMA,
                        "exam_key": exam_key,
                        "record": relation,
                    },
                )
            )
        for name, body in sidecars:
            try:
                write_once(directory / name, _json(body))
            except Exception as failure:  # noqa: BLE001
                _journal(
                    "grade_sidecar_unwritten",
                    task=submission_id,
                    sidecar=name,
                    error=type(failure).__name__,
                )
        if accuracy is not None:
            _write_case_errors(
                submission_id,
                directory,
                exam_key,
                captured.get("case_errors"),
                captured.get("case_errors_unavailable"),
            )
        _journal(
            "grade_exam_se",
            task=submission_id,
            status=document["status"],
            reason=document.get("reason"),
            accuracy=accuracy is not None,
            # what this adds to the grade (basis + bootstrap + writes), measured on the grade class (V2 evidence B)
            seconds=round(time.monotonic() - started, 3),
        )
        return accuracy
    except Exception as failure:  # noqa: BLE001 - operator evidence, never the grade
        _journal(
            "grade_exam_se_failed", task=submission_id, error=type(failure).__name__
        )
        return None


def _write_exam_se(
    adapter, snapshot, directory, registered, source, originals, scoring
):
    """The exam-total standard error of this evaluation, write-once beside the binding: a case
    bootstrap, or for a pool-graded version a cluster bootstrap over its targets
    (`pool_exam_se`, graded on the sealed bank with the pool material). An adapter that cannot
    measure a resample leaves UNAVAILABLE with the reason. Read only by the operator's weekly
    fresh-draw check (``exam_rotation``)."""
    from carbon.challenge_kit import physical_pack
    from carbon.challenge_validator import exam_rotation
    from carbon.development_session.data import write_once
    from carbon.scoring import (
        physical_dual_pack,
        pool_exam_se,
        private_evaluation_source,
        sealed_batch_source,
    )

    # Returned: the grade's custody accuracy record (None for a version with no physics scoring), for the gate-failure feedback.
    document = {
        "schema": exam_rotation.SE_SCHEMA,
        "exam_key": snapshot.manifest_digest,
        "resamples": 200,
        "total": scoring["models"][0].get("score"),
    }
    report = {}
    pooled = _pool_graded(adapter)
    try:
        module = private_evaluation_source._physical_adapter(
            adapter.challenge_id, adapter.challenge_version
        )
        if module is None:
            raise private_evaluation_source.PrivateEvaluationSourceRefused(
                "bootstrap_adapter_unavailable"
            )
        discovery = adapter.discovery
        measure = physical_dual_pack.bootstrap_total_se
        bank = None
        if pooled:
            # The pool exam is graded on the sealed bank that carries the pool material.
            sealed = sealed_batch_source.resolve(
                challenge=adapter.challenge_id,
                version=adapter.challenge_version,
                selected_pack=snapshot,
                private_root=discovery.evaluation_pack_private_root,
                development_adapter=None,
                copy_hotkey=getattr(adapter, "copy_hotkey", None),
            )
            if sealed is None:
                raise private_evaluation_source.PrivateEvaluationSourceRefused(
                    "bootstrap_sealed_bank_unavailable"
                )
            bank, module = sealed[0], sealed[1]
            measure = pool_exam_se.bootstrap_total_se
            if _rowcheck_repeat_version(adapter):
                from carbon.scoring import pool_subset_repeat

                measure = pool_subset_repeat.bootstrap_total_se
            elif _subset_repeat_version(adapter):
                from carbon.scoring import subset_repeat_produce

                measure = subset_repeat_produce.bootstrap_total_se
        else:
            bank = physical_pack.development_bank(
                adapter.challenge_id, adapter.challenge_version
            )
        document["standard_error"] = measure(
            module,
            selected=snapshot,
            public_root=discovery.evaluation_pack_public_root,
            private_root=discovery.evaluation_pack_private_root,
            entry=registered["entry"],
            job=source["trusted_job"],
            registration=source["benchmark_registration"],
            references=registered["references"],
            originals=originals,
            source_raw=registered["evaluation_source_receipt_raw"],
            bank=bank,
            interface_names=physical_dual_pack.input_names(module),
            exam_key=snapshot.manifest_digest,
            resamples=document["resamples"],
            **({"report": report} if pooled else {}),
        )
        document["status"] = "MEASURED"
        if "n_targets" in report:
            document["n_targets"] = report["n_targets"]
    except private_evaluation_source.PrivateEvaluationSourceRefused as refused:
        document["status"] = "UNAVAILABLE"
        document["reason"] = refused.code
    except Exception as failure:
        # A pool grade's sidecar is written on every grade: its failure is recorded, never raised.
        if not pooled:
            raise
        document.pop("standard_error", None)
        document["status"] = "UNAVAILABLE"
        document["reason"] = "bootstrap_failed:" + type(failure).__name__
    write_once(directory / exam_rotation.SE_SIDECAR, _json(document))
    if report.get("accuracy") is not None:
        # A version with physics scoring only: the grade's accuracy record (custody; every other version writes none).
        write_once(
            directory / exam_rotation.ACCURACY_SIDECAR,
            _json(
                {
                    "schema": exam_rotation.ACCURACY_SIDECAR_SCHEMA,
                    "exam_key": snapshot.manifest_digest,
                    "record": report["accuracy"],
                }
            ),
        )
        _write_case_errors(
            directory.name,
            directory,
            snapshot.manifest_digest,
            report.get("case_errors"),
            None,
        )
    verdicts = _gate_verdict_sidecar(
        snapshot.manifest_digest, report.get("gate_verdicts")
    )
    if verdicts is not None:
        try:
            write_once(directory / exam_rotation.GATE_VERDICTS_SIDECAR, _json(verdicts))
        except Exception as failure:  # noqa: BLE001 - custody evidence, never the grade
            _journal(
                "grade_sidecar_unwritten",
                task=directory.name,
                sidecar=exam_rotation.GATE_VERDICTS_SIDECAR,
                error=type(failure).__name__,
            )
    return report.get("accuracy")


def _gate_verdict_sidecar(exam_key, verdicts):
    """S4 (bank 8319; owner retained-records line, 25 Nov 2026): the gate-verdicts sidecar body of one grade, or None for a
    version whose row does not keep every record (`crown_official.records_all`) or a measure that kept none. Custody only;
    never raises."""
    try:
        from carbon.challenge_validator import crown_official, exam_rotation

        if verdicts is None or not crown_official.records_all():
            return None
        return {
            "schema": exam_rotation.GATE_VERDICTS_SIDECAR_SCHEMA,
            "exam_key": exam_key,
            "record": verdicts,
        }
    except Exception:  # noqa: BLE001 - custody evidence, never the grade
        return None


def _write_case_errors(submission_id, directory, exam_key, arrays, unavailable):
    """LL2 (owner LL-A, 23 Nov 2026): the per-case error file beside a grade's accuracy record (`case_errors`), write-once.
    Custody evidence only: never raises, never the grade, never on the crown's path. A grade whose measure kept no
    per-case errors, or whose file cannot be written, is one journal line."""
    from carbon.challenge_validator import exam_rotation

    try:
        if arrays is None:
            _journal(
                "grade_case_errors_unavailable",
                task=submission_id,
                reason=unavailable or "not_collected",
            )
            return
        from carbon.development_session.data import write_once
        from carbon.scoring import case_errors

        write_once(
            directory / exam_rotation.CASE_ERRORS_SIDECAR,
            case_errors.encode(arrays, exam_key),
        )
    except Exception as failure:  # noqa: BLE001 - custody evidence, never the grade
        _journal(
            "grade_sidecar_unwritten",
            task=submission_id,
            sidecar=exam_rotation.CASE_ERRORS_SIDECAR,
            error=type(failure).__name__,
        )


def _write_trust_record(
    adapter, submission_id, snapshot, directory, artifacts, captured
):
    """R3 (owner TRUST-AMPLIFIER, model-eval 5685): a trust version's custody trust record (`pool_trust.grade_record`) from
    THIS grade's per-case errors, its accuracy record (the admitted cells) and the candidate's ``sigma.json``, write-once
    beside the binding. Every other version: nothing read, nothing written. Never raises, never the grade, never on the
    crown's path; a failure is one journal line."""
    try:
        from carbon.scoring import pool_trust

        key = (adapter.challenge_id, adapter.challenge_version)
        if pool_trust.registered(*key) is None:
            return
        content, accuracy = captured.get("case_errors"), captured.get("accuracy")
        if content is None or accuracy is None:
            _journal(
                "grade_trust_unavailable",
                task=submission_id,
                reason="case_errors" if content is None else "accuracy",
            )
            return
        from carbon.development_session.data import write_once

        document = pool_trust.grade_record(
            *key,
            sigma_raw=artifacts.get("sigma.json"),
            case_content=content,
            accuracy=accuracy,
        )
        document["exam_key"] = snapshot.manifest_digest
        write_once(directory / pool_trust.SIDECAR, _json(document))
        _journal(
            "grade_trust",
            task=submission_id,
            status=document["record"]["status"],
            cells=document["record"]["n_cells"],
        )
    except Exception as failure:  # noqa: BLE001 - custody evidence, never the grade
        _journal(
            "grade_sidecar_unwritten",
            task=submission_id,
            sidecar="trust-record.json",
            error=type(failure).__name__,
        )


def _rebuild_lane_seconds(adapter, submission_id, evidence, exam_key):
    """GPU-lane seconds of one graded submission's rebuild, from the ledger's receipts: the metered compute time
    of its worker operations (build, graded inference, timed query, repeat pair), one official lane. None when the
    receipts carry none, so the registered measured value keeps standing in for it."""
    try:
        from carbon.development_session.paired_inference import (
            pair_identities,
            repeat_identity,
        )

        provider = adapter._provider(adapter.owner(submission_id))
        operations = [
            evidence.get(name)
            for name in ("build_operation", "inference_operation", "timed_operation")
        ]
        operations += list(pair_identities("pair-" + exam_key + "-" + submission_id))
        # (a subset version's one keyed repeat; no such operation exists for any other version)
        operations.append(
            repeat_identity("subset-repeat-" + exam_key + "-" + submission_id)
        )
        milliseconds = 0
        with provider.ledger.db() as db:
            for operation in operations:
                if type(operation) is not str:
                    continue
                row = db.execute(
                    "SELECT actual FROM operations WHERE id=?", (operation,)
                ).fetchone()
                if row is not None and row[0]:
                    milliseconds += json.loads(row[0]).get("numerical_milliseconds", 0)
        if milliseconds <= 0:
            return None
        return milliseconds / 1000.0
    # A missing receipt only leaves the registered measured value in force.
    except Exception:  # noqa: BLE001
        return None


def _pool_admit(store, adapter, submission_id, entry, artifacts):
    """Admit the retained, already-reconstructed model into the pool store once, so its
    private evaluation can be filed and contend. Replays keep the first rows."""
    from carbon.battery.pool_store import StateError

    try:
        store.submission(submission_id)
        return
    except StateError as missing:
        if missing.code != "unknown_submission":
            raise
    hotkey = adapter.owner(submission_id)
    if hotkey is None:
        raise RetentionUnavailable("pool_owner_unknown")
    with adapter.ledger._db() as db:
        row = db.execute(
            "SELECT request_sha256 FROM recipe_task_intents "
            "WHERE contract_digest=? AND submission_id=?",
            (adapter.contract_digest, submission_id),
        ).fetchone()
    if row is None:
        # No made-up digest: it would misstate the submission's provenance in the pool.
        raise RetentionUnavailable("pool_admit_request_digest_unavailable")
    request_digest = row[0]
    recipe = json.loads(artifacts["recipe.json"])
    store.admit(
        submission_id,
        request_digest=request_digest,
        hotkey=hotkey,
        challenge=entry["challenge"],
        strategy=recipe,
        binding={
            "challenge": {
                "id": entry["challenge"],
                "version": entry["challenge_version"],
            },
            "recipe_digest": entry["recipe_digest"],
        },
    )
    store.retain_model(
        submission_id,
        recipe_digest=entry["recipe_digest"],
        seed=0,
        state=artifacts["state.npz"],
        reconstruction={
            "scope": "LEAN_RECIPE_RETAINED_DEVELOPMENT",
            "seed": "unrecorded",
        },
    )
    store.mark(submission_id, "RECONSTRUCTED")


def _file_confirmation(target, submission_id, filed, record):
    """CROWN-CONFIRMATION-SET: file one grade's confirmation record (`crown_official.confirmation_record`) under the
    evaluation key its evaluation was just filed with (``filed``), in ``target``'s store (a BankPromotion or a PoolStore).
    None files nothing. Never raises: a record that cannot be filed leaves the crown it would decide waiting
    (`crown_official.CROWN_CONFIRMATION_UNAVAILABLE`, Carbon's), and is one journal line.
    """
    if record is None:
        return
    try:
        store = getattr(target, "store", target)
        store.record_confirmation(submission_id, filed["evaluation_key"], record)
    except Exception as failure:  # noqa: BLE001 - the crown waits, never the grade
        _journal(
            "grade_confirmation_unfiled",
            task=submission_id,
            error=getattr(failure, "code", type(failure).__name__),
        )


def _contend(
    adapter,
    pool_store,
    submission_id,
    artifacts,
    bind_inputs,
    pin,
    repeat=None,
    *,
    confirmation=None,
):
    """File the bound evaluation in the pool store and let it meet the incumbent
    (DEVELOPMENT king of the hill). Its own failure never unbinds the evaluation: the
    result names the outcome and reason, or the refusal."""
    try:
        from carbon.battery.pool_store import PoolStore
        from carbon.challenge_validator import koth_registry
        from carbon.challenge_validator.bank_promotion import BankPromotion

        promotion = (
            BankPromotion(pool_store, registered_source_receipt_sha256=pin)
            if type(pool_store) is PoolStore
            else pool_store
        )
        _pool_admit(
            promotion.store, adapter, submission_id, bind_inputs["entry"], artifacts
        )
        filed = promotion.retain_private(submission_id, **bind_inputs)
        # before the decision below reads it (CROWN-CONFIRMATION-SET); None for every version without a confirmation set
        _file_confirmation(promotion, submission_id, filed, confirmation)
        discovery = adapter.discovery
        accuracy = discovery.evaluation_pack_snapshot.read_json_role(
            discovery.evaluation_pack_public_root,
            "public",
            "accuracy_definition",
            max_bytes=65536,
        )
        comparator = koth_registry.comparator(
            adapter.challenge_id,
            bind_inputs["score_pack"],
            accuracy,
            exam=_floor_exam(adapter),
            version=_registry_version(adapter),
        )
        control = _control_check(
            repeat,
            koth_registry.control(
                adapter.challenge_id, version=_registry_version(adapter)
            ),
            comparator,
        )
        from carbon.challenge_validator import grade_sequencer, koth_journal

        def decide():
            # V2 (18 Nov 2026): the king is read and the crown written under the crown lock (no incumbent step and no
            # other grade's crown commit meanwhile); the store's compare-and-set (`PoolStore._set_incumbent`, expected
            # king checked in one BEGIN IMMEDIATE transaction) still refuses a king that moved (`incumbent_moved`).
            # Fix 1b (V2's verdict, 18 Nov 2026): applied in CLAIM order by the crown queue
            # (`grade_sequencer.crown_decision`), which holds the crown lock around this call.
            decided = None
            try:
                # V2 C5 (2): behind a re-filed decision of the last run still undecided, this one is filed after it
                behind = _queue_behind_refiled(journal, promotion.store)
                if behind is not None:
                    return behind
                # no king value is passed in (no ``average``: the installed rule; ``repeat``: the contender's own repeat): the king's
                # evidence and crown mean are read inside, under the lock (`PoolStore.private_evaluation_pair`, `crown_average.screening`)
                reader = getattr(promotion.store, "incumbent", None)
                met = ((reader() if reader is not None else None) or {}).get("model_id")
                outcome = promotion.consider_private(
                    submission_id,
                    filed["evaluation_key"],
                    comparator,
                    # Delivery provenance, never the pack's shape: only a pack that
                    # arrived through the answer-key route into the sealed store.
                    sealed=getattr(discovery, "evaluation_pack_sealed", False) is True,
                    repeat=repeat,
                    # Only a registered control is passed: a promotion that takes none is called as before.
                    **({} if control is None else {"control": control}),
                )
                decided = outcome
                koth_journal.contention(
                    "live", submission_id, outcome, met, store=promotion.store
                )
                _watch_repeat_miss(promotion.store, adapter, submission_id, outcome)
                _file_if_paused(
                    promotion.store,
                    outcome,
                    "pack",
                    submission_id,
                    lambda: discovery.evaluation_pack_digest,
                    repeat,
                    pin,
                )
            except Exception as exc:  # noqa: BLE001
                if decided is None:
                    # the filed evaluation never met the king (the decision itself raised): kept for the crown sweep's
                    # retry instead of dropped (over-broad rules audit S7 L3 196); a decision that WAS made is never
                    # filed again (re-making it later could meet another king)
                    _file_unmade_decision(
                        promotion.store,
                        submission_id,
                        filed["evaluation_key"],
                        lambda: discovery.evaluation_pack_digest,
                        repeat,
                        pin,
                    )
                return _contention_refused(submission_id, exc)
            return {
                "outcome": outcome["outcome"],
                "reason": outcome["reason"],
                "evaluation_key": outcome["evaluation_key"],
            }

        journal = crown_journal(
            adapter,
            submission_id=submission_id,
            evaluation_key=filed["evaluation_key"],
            kind="pack",
            exam=getattr(discovery, "evaluation_pack_digest", None),
            entry_id=getattr(repeat, "entry_id", None),
            pin=pin,
        )
        return grade_sequencer.crown_decision(decide, journal)
    # A pool refusal, whatever its type, never unbinds the evaluation.
    except Exception as exc:  # noqa: BLE001
        return _contention_refused(submission_id, exc)


#: V2 C5 (19 Nov 2026): the crown queue's durable record, beside the receiver's grade markers (`CrownJournal`).
CROWN_QUEUE_JOURNAL = "crown-queue.jsonl"


class CrownJournal:
    """The durable record of one sequenced crown decision (fix 1b; V2 C5, 19 Nov 2026). The crown queue is in memory: a
    decision handed over behind an earlier grade, whose own grade then ends (its marker GRADED), would be lost at a
    stop. So ``queued`` is appended (and synced) before the hand-over, ``applied`` once the decision returned (whatever
    its outcome), ``failed`` when it raised (V2 C5 (1): it stays open) and ``dropped`` when an abandoned grade's
    decision is dropped. At the next start, before the first grade, `refile_queued_crowns` files every decision queued
    and neither applied nor dropped for the crown pause sweep (``refiled``); until the sweep has decided them, each new
    decision is filed behind them (`_queue_behind_refiled`, ``behind``). Custody only: task ids, keys, digests; no
    score.
    """

    def __init__(self, directory, **record):
        """``directory``: the receiver's ``auto-grade`` directory (beside its grade markers)."""
        self.path = Path(directory) / CROWN_QUEUE_JOURNAL
        self.record = record

    def _append(self, event):
        line = json.dumps({"event": event, **self.record}, sort_keys=True) + "\n"
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as out:
            out.write(line)
            out.flush()
            os.fsync(out.fileno())

    def queued(self):
        self._append("queued")

    def applied(self):
        self._append("applied")

    def failed(self):
        self._append("failed")

    def dropped(self):
        self._append("dropped")


def crown_journal(adapter, **record):
    """The `CrownJournal` of one decision of ``adapter``'s door: in its receiver's ``auto-grade`` directory, the one the
    grader and `refile_queued_crowns` use (beside the door's attempt ledger, ``<root>/attempts.sqlite3``). None when
    the door names no ledger file (a tool, a test double): the decision is then made as before, with no record (never
    a reason to fail it: Runner, 19 Nov 2026, 7b14ee37 rooted it at the grade's artifact map and every contend failed).
    """
    path = getattr(getattr(adapter, "ledger", None), "path", None)
    if not isinstance(path, (str, os.PathLike)):
        return None
    return CrownJournal(Path(path).parent / "auto-grade", **record)


#: What a crown decision returns when it was filed behind the last run's re-filed decisions (`_queue_behind_refiled`).
QUEUED_BEHIND_REFILED = "QUEUED_BEHIND_REFILED"


_REFILED_LOCK = threading.Lock()
_REFILED_CACHE: dict[str, tuple[int, int, frozenset[tuple]]] = {}


def _refiled_pending(path, store, kind):
    """The ``(submission_id, evaluation_key)`` of every decision this receiver re-filed at a start (``refiled``) or
    filed behind one (``behind``) whose crown pause record is still unresolved now (read only).
    """
    key = os.fspath(path)
    try:
        st = os.stat(key)
    except OSError:
        with _REFILED_LOCK:
            _REFILED_CACHE.pop(key, None)
        return set()
    with _REFILED_LOCK:
        cached = _REFILED_CACHE.get(key)
        if (
            cached is not None
            and cached[0] == st.st_mtime_ns
            and cached[1] == st.st_size
        ):
            filed = cached[2]
        else:
            filed = None
    if filed is None:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            return set()
        parsed = set()
        for line in text.splitlines():
            try:
                body = json.loads(line)
            except ValueError:
                continue
            if type(body) is dict and body.get("event") in ("refiled", "behind"):
                parsed.add((body.get("submission_id"), body.get("evaluation_key")))
        filed = frozenset(parsed)
        with _REFILED_LOCK:
            if len(_REFILED_CACHE) > 32:
                _REFILED_CACHE.clear()
            _REFILED_CACHE[key] = (st.st_mtime_ns, st.st_size, filed)
    if not filed:
        return set()
    unresolved = {
        (record["submission_id"], record["evaluation_key"])
        for record in store.paused_crowns(kind)
    }
    return filed & unresolved


def _queue_behind_refiled(journal, store):
    """V2 C5 (2), 19 Nov 2026: across a restart, claim order holds for the crown too. While a decision the last run
    queued (re-filed at this start, `refile_queued_crowns`) or one already filed behind it is still undecided in the
    crown pause sweep, a NEW grade's decision is not made live: it is filed PAUSED after them (the sweep decides in
    filing order, oldest first, each against the king of its moment) and journaled ``behind``, so every later new
    decision queues behind it too, until the sweep has decided them all. None when nothing re-filed is pending (the
    decision is made now). Durable on both sides (the journal and the pool), so a second restart keeps the order.
    """
    from carbon.battery.pool_store import CROWN_PAUSED

    if journal is None:
        return None
    record = journal.record
    if not _refiled_pending(journal.path, store, record["kind"]):
        return None
    if record.get("entry_id") is None:
        # nothing retained to contend from later: never decided out of order either (the caller's refusal path)
        raise RetentionUnavailable("crown_paused_entry_unavailable")
    store.record_crown_paused(
        record["submission_id"],
        record["evaluation_key"],
        kind=record["kind"],
        exam=record["exam"],
        entry_id=record["entry_id"],
        pin=record["pin"],
        state=CROWN_PAUSED,
    )
    journal._append("behind")
    return {
        "outcome": QUEUED_BEHIND_REFILED,
        "reason": "refiled_crown_pending",
        "evaluation_key": record["evaluation_key"],
    }


def _queued_crowns(path):
    """The records of every decision in ``path`` queued and not applied, dropped or re-filed after, in queue order."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    open_ = {}
    for line in text.splitlines():
        try:
            body = json.loads(line)
        except ValueError:
            continue
        if type(body) is not dict:
            continue
        key = (body.get("submission_id"), body.get("evaluation_key"))
        # 'failed' (the decision raised) keeps it open: it is re-filed like one never applied (V2 C5 (1))
        if body.get("event") == "queued":
            open_.setdefault(key, body)
        elif body.get("event") in ("applied", "dropped", "refiled"):
            open_.pop(key, None)
    return list(open_.values())


def refile_queued_crowns(root, pool_store):
    """V2 C5 (19 Nov 2026): at a start, before the first grade (`king_upkeep.file_stranded`), file every crown decision
    the last run queued and never applied or dropped (`CrownJournal`) for the crown pause sweep, in queue (= claim)
    order, as PAUSED: the sweep decides it from its filed evaluation through the receiver's own consider path
    (`reconsider_paused_pack`), uncharged, against the king of its moment. A record without a retained entry or pin
    cannot be contended from: it is journaled (``crown_queue_unrefiled``) for the operator. Returns
    ``(filed, unrefiled)`` counts. ``pool_store``: a store, or the path of one.
    """
    from carbon.battery.pool_store import CROWN_PAUSED, PoolStore
    from carbon.challenge_validator import koth_journal

    path = Path(root) / "auto-grade" / CROWN_QUEUE_JOURNAL
    queued = _queued_crowns(path)
    if not queued:
        return 0, 0
    store = (
        pool_store
        if hasattr(pool_store, "record_crown_paused")
        else PoolStore(Path(pool_store))
    )
    filed = unrefiled = 0
    for record in queued:
        fields = {name: record.get(name) for name in CROWN_JOURNAL_FIELDS}
        try:
            store.record_crown_paused(
                fields["submission_id"],
                fields["evaluation_key"],
                kind=fields["kind"],
                exam=fields["exam"],
                entry_id=fields["entry_id"],
                pin=fields["pin"],
                state=CROWN_PAUSED,
            )
        # one record never stops the start's filing
        except Exception as error:  # noqa: BLE001
            unrefiled += 1
            koth_journal.note(
                "crown_queue_unrefiled",
                submission_id=fields["submission_id"],
                code=str(getattr(error, "code", None) or type(error).__name__),
            )
            continue
        CrownJournal(path.parent, **fields)._append("refiled")
        filed += 1
    koth_journal.note("crown_queue_refiled", filed=filed, unrefiled=unrefiled)
    return filed, unrefiled


#: The fields of a crown decision's durable record (`CrownJournal`), as `PoolStore.record_crown_paused` files them.
CROWN_JOURNAL_FIELDS = (
    "submission_id",
    "evaluation_key",
    "kind",
    "exam",
    "entry_id",
    "pin",
)


def _file_unmade_decision(store, submission_id, key, exam, repeat, pin):
    """File a contender whose crown decision raised before it was made (`_contend`) for the crown sweep (PAUSED, as
    `_file_if_paused` files a decision the host could not make), so it is decided later in admission order instead of
    never. Write-once (`PoolStore.record_crown_paused`); nothing retained to decide from (no entry) files nothing; a
    filing that fails never changes the refusal the caller returns."""
    entry_id = getattr(repeat, "entry_id", None)
    if entry_id is None:
        return False
    try:
        store.record_crown_paused(
            submission_id,
            key,
            kind="pack",
            exam=exam() if callable(exam) else exam,
            entry_id=entry_id,
            pin=pin,
        )
    # the refusal stands; the journal line is the record
    except Exception:  # noqa: BLE001
        return False
    return True


def _contention_refused(submission_id, exc):
    """The KOTH result of a pool refusal (journaled): the evaluation stays bound."""
    refused = {
        "error": (
            str(exc)
            if isinstance(exc, RetentionUnavailable)
            else str(getattr(exc, "code", type(exc).__name__))
        )
    }
    from carbon.challenge_validator import koth_journal

    koth_journal.contention("live", submission_id, refused)
    return refused


def _control_check(repeat, control, comparator):
    """``control()`` for `repeat_gate`: rebuild the Challenge's registered control (`koth_registry.control`, picked by
    the recal) on this host through the same uncounted `repeat_grade`, and say whether it reproduced: its exact grade
    fingerprint (`bit_identical`), or its total within the registered noise (`within_noise`). None when no control
    is registered, this repeat has no custody to rebuild with, or the receiver's selected pack is not the one the
    control was measured on (a rotation changes its fingerprint and total, so running it would only raise false host
    alerts): then a miss stays FAILED_INFRA, as with no control.
    """
    if control is None or getattr(repeat, "custody", None) is None:
        return None
    discovery = getattr(repeat.adapter, "discovery", None)
    if (
        getattr(discovery, "evaluation_pack_digest", None)
        != control["evaluation_pack_digest"]
    ):
        return None

    def check():

        evidence = repeat_grade(repeat.adapter, control["entry_id"], **repeat.custody)
        return _control_reproduced(control, evidence, comparator)

    return check


def _control_reproduced(control, evidence, comparator):
    from carbon.challenge_validator.bank_promotion import grade_fingerprint

    if control["control_basis"] == "bit_identical":
        return (
            grade_fingerprint({"evidence": evidence})
            == control["reference_fingerprint"]
        )
    noise = (comparator.get("rebuild_noise") or {}).get("value")
    total = (evidence.get("model_p") or {}).get("total_score")
    return (
        noise is not None
        and type(total) in (int, float)
        and abs(total - control["reference_total"]) <= noise
    )


def _watch_repeat_miss(store, adapter, submission_id, outcome):
    """File a crown repeat miss against its hotkey and alert the operator on a pattern (`repeat_miss_watch`)."""
    from carbon.challenge_validator import repeat_miss_watch

    repeat_miss_watch.watch(store, adapter, submission_id, outcome)


def _file_if_paused(store, outcome, kind, submission_id, exam, repeat, pin):
    """A crown decision the operator paused is filed, so it is made again once the flag is gone
    (`crown_pause_sweep`). A contender that never met the king (he has no evaluation on its key) is filed
    PENDING_CONTENTION and logged, so it is contended after his regrade. Anything else files nothing.
    """
    from carbon.battery.pool_store import PENDING_CONTENTION
    from carbon.challenge_validator import bank_promotion as bp
    from carbon.challenge_validator import crown_common

    if (
        outcome.get("outcome") == bp.UNAVAILABLE
        and outcome.get("reason") == bp.INCUMBENT_REGRADE_REQUIRED
    ):
        # Never dropped (Lead 5 Nov): a journal line per contender, one operator alert per king and key, and the record
        # the sweep contends from once the king is regraded there. Without a retained entry there is nothing to contend
        # from: the journal line says so (filed false) and the alert names it.
        entry_id = getattr(repeat, "entry_id", None)
        if entry_id is not None:
            store.record_crown_paused(
                submission_id,
                outcome["evaluation_key"],
                kind=kind,
                exam=exam() if callable(exam) else exam,
                entry_id=entry_id,
                pin=pin,
                state=PENDING_CONTENTION,
            )
        _report_pending_contention(
            store, kind, submission_id, outcome, filed=entry_id is not None
        )
        return
    from carbon.challenge_validator.crown_official import (
        CROWN_CONFIRMATION_UNAVAILABLE,
        CROWN_CONFIRMATION_UNSET,
        CROWN_MARGIN_UNSET,
    )

    paused = outcome.get("reason") in (
        bp.CROWNS_PAUSED,
        bp.CROWN_QUEUED,
        bp.CROWN_HELD,
        CROWN_MARGIN_UNSET,
        # CROWN-CONFIRMATION-SET: a value model-eval has not ruled, or a confirmation record not filed yet
        CROWN_CONFIRMATION_UNSET,
        CROWN_CONFIRMATION_UNAVAILABLE,
    )
    # A decision the host could not make (UNAVAILABLE or FAILED_INFRA on a rebuild, a repeat, or a margin or king mean not
    # yet measured) is kept for retry the same way (`crown_pause_sweep`), never lost with the screening grade.
    retry = outcome.get("reason") in (
        bp.REPEAT_UNAVAILABLE,
        bp.REPEAT_MISMATCH,
        crown_common.REBUILD_UNAVAILABLE,
        crown_common.REBUILD_IN_PROGRESS,
        crown_common.MARGIN_UNREGISTERED,
        crown_common.KING_UNMEASURED,
    ) and outcome.get("outcome") in (bp.UNAVAILABLE, bp.FAILED_INFRA)
    if not (paused or retry):
        return
    # ``exam`` may be a callable, read only now: a grade that is not paused needs no exam digest.
    exam = exam() if callable(exam) else exam
    entry_id = getattr(repeat, "entry_id", None)
    if entry_id is None:
        if retry and not paused:
            return  # nothing retained to retry from: the outcome stands as the typed answer it is
        raise RetentionUnavailable("crown_paused_entry_unavailable")
    store.record_crown_paused(
        submission_id,
        outcome["evaluation_key"],
        kind=kind,
        exam=exam,
        entry_id=entry_id,
        pin=pin,
    )
    if (
        retry
        and not paused
        and outcome.get("reason") != crown_common.REBUILD_IN_PROGRESS
    ):
        # The live trigger's own failure is the first failed attempt: the sweep's retry waits for its epoch. A stepwise decision
        # that ran one rebuild and stopped (REBUILD_IN_PROGRESS) is no failure: it counts no attempt and the sweep resumes it.
        store.note_crown_pause_attempt(
            submission_id,
            outcome["evaluation_key"],
            f"{outcome['outcome']}:{outcome['reason']}",
        )


def _report_pending_contention(store, kind, submission_id, outcome, *, filed):
    """The journal line of a contender that could not meet the king, and the operator alert once per king and key (task
    ids and the key digest only: no hotkey, path or score). Never raises: the record above is what keeps it.
    """
    from carbon.challenge_validator import bank_promotion as bp
    from carbon.challenge_validator.koth_journal import note as log

    try:
        incumbent, key = outcome.get("incumbent"), outcome.get("evaluation_key")
        log(
            "crown_contention_pending",
            kind=kind,
            candidate=submission_id,
            incumbent=incumbent,
            evaluation_key=key,
            filed=filed,
        )
        note = getattr(store, "record_contention_alert", None)
        if not filed or (note is not None and note(incumbent, key)):
            log(
                "operator_alert",
                code=(
                    bp.INCUMBENT_REGRADE_REQUIRED
                    if filed
                    else "crown_contention_unfiled"
                ),
                action="regrade_incumbent_on_evaluation_key",
                kind=kind,
                incumbent=incumbent,
                evaluation_key=key,
                **({} if filed else {"candidate": submission_id}),
            )
    except Exception:  # noqa: BLE001, S110 - a log line never changes the outcome
        pass


def _registry_version(adapter):
    """The Challenge version a host registry (noise, control, margin_N) is read for: this adapter's own, else None (the
    registries then read the version this receiver serves, else the Challenge id: `registry_version`).
    """
    return getattr(adapter, "challenge_version", None)


def _floor_exam(adapter):
    """The exam a registered crown floor is keyed by (`koth_registry.registered_floor`): this version, its registered menu
    epoch and the digest of the exact sealed evaluation pack. None for a version with no menu block (read from the raw
    registration alone, as `crown_hold` does, so no other constant of a live non-menu version is ever parsed here), and
    None when anything else cannot be read: the comparator then finds no registered floor (UNAVAILABLE downstream, never a
    guess), exactly as before. The lookup is an optional extra of the crown decision, so no failure of it may break a grade.
    """
    from carbon.challenge_validator import crown_hold
    from carbon.scoring import pool_version

    try:
        key = (adapter.challenge_id, adapter.challenge_version)
        if not (
            crown_hold.menu_registered(*key) or crown_hold.row_check_registered(*key)
        ):
            return None
        digest = adapter.discovery.evaluation_pack_digest
        rule = pool_version.registered_row_rule(*key)
        epoch = None if rule is None else rule.epoch
    except Exception:  # noqa: BLE001 - no registered floor, never a broken grade
        return None
    if type(digest) is not str or type(epoch) is not str:
        return None
    return {
        "version": adapter.challenge_version,
        "epoch": epoch,
        "evaluation_pack_digest": digest,
    }


def reconsider_paused_pack(
    adapter, pool_store, record, *, artifact_directory, entry_directory, runner=None
):
    """Make a paused contender's crown decision again from its filed evaluation: no regrade, no exam-cap slot and
    no Ladder document. Its repeat grade is the only extra grade, uncounted, as in `repeat_grade`.
    """
    _served_source_checked(adapter)  # a grade starts here (V2, 18 Nov 2026)
    from carbon.challenge_validator.bank_promotion import BankPromotion

    discovery = adapter.discovery
    score_pack = discovery.evaluation_pack_snapshot.read_json_role(
        discovery.evaluation_pack_private_root, "private", "score_pack", max_bytes=65536
    )
    accuracy = discovery.evaluation_pack_snapshot.read_json_role(
        discovery.evaluation_pack_public_root,
        "public",
        "accuracy_definition",
        max_bytes=65536,
    )
    promotion = BankPromotion(
        pool_store, registered_source_receipt_sha256=record["pin"]
    )
    watched = SpendWatch(
        _repeat_of(
            adapter,
            record["submission_id"],
            record["entry_id"],
            pool_store=pool_store,
            artifact_directory=artifact_directory,
            entry_directory=entry_directory,
            runner=runner,
        )
    )
    from carbon.challenge_validator.grade_sequencer import CROWN_LOCK

    with (
        CROWN_LOCK
    ):  # the crown's read and write, as every crown commit (V2, 18 Nov 2026)
        return _consider_watched(
            watched, promotion, record, adapter, score_pack, accuracy, discovery
        )


def _consider_watched(
    watched, promotion, record, adapter, score_pack, accuracy, discovery
):
    from carbon.challenge_validator import koth_registry

    # no king value is passed in (no ``average``: the installed rule; ``repeat``: the contender's own repeat): the king's
    # evidence and crown mean are read inside, under the lock (`PoolStore.private_evaluation_pair`, `crown_average.screening`)
    return watched.mark(
        promotion.consider_private(
            record["submission_id"],
            record["evaluation_key"],
            koth_registry.comparator(
                adapter.challenge_id,
                score_pack,
                accuracy,
                exam=_floor_exam(adapter),
                version=_registry_version(adapter),
            ),
            sealed=getattr(discovery, "evaluation_pack_sealed", False) is True,
            repeat=watched,
        )
    )


class SpendWatch:
    """A crown decision's ``repeat``, unchanged, that notes whether the decision ran any GPU work (its repeat grade, or an
    averaging rebuild). The sweep stops after such a decision so live grades run between them (Validator 5 Nov).
    """

    def __init__(self, repeat):
        self._repeat, self.spent = repeat, False

    def __call__(self, submission_id):
        self.spent = True
        return self._repeat(submission_id)

    def __getattr__(self, name):
        value = getattr(self._repeat, name)
        if name in ("rebuild_at", "rebuild_again_at") and callable(value):

            def run(*args, **kwargs):
                self.spent = True
                return value(*args, **kwargs)

            return run
        return value

    def mark(self, outcome):
        """``outcome`` with ``spent: True`` when the decision ran GPU work (a key the sweep reads, never published)."""
        if self.spent and type(outcome) is dict:
            return {**outcome, "spent": True}
        return outcome


def remeasure_incumbent_pack(
    adapter,
    pool_store,
    *,
    submission_id,
    evaluation_key,
    entry_id,
    artifact_directory,
    entry_directory,
    runner=None,
    stepwise=False,
):
    """Re-measure the SITTING king's N-rebuild mean under the installed crown-average rule
    (`crown_average.Active.measure_incumbent`), so switching the rule on pauses no crown. Operator-only. The king is
    rebuilt from its own recipe at the rule's seeds as host-owned, uncounted derived tasks (`_repeat_of` ->
    `rebuild_at_seed`; a graph king through its retained source), graded on this receiver's selected pack; only the
    private mean is filed. ``submission_id`` must be the pool store's incumbent, ``entry_id`` its retained entry and
    ``evaluation_key`` its key on this pack. Returns the outcome and reason only."""
    _served_source_checked(adapter)  # a grade starts here (V2, 18 Nov 2026)
    from carbon.challenge_validator import crown_average, koth_registry

    active = crown_average.ACTIVE
    if active is None:
        raise RetentionUnavailable("crown_average_not_installed")
    if pool_store is None:
        raise RetentionUnavailable("remeasure_pool_store_required")
    discovery = adapter.discovery
    score_pack = discovery.evaluation_pack_snapshot.read_json_role(
        discovery.evaluation_pack_private_root, "private", "score_pack", max_bytes=65536
    )
    accuracy = discovery.evaluation_pack_snapshot.read_json_role(
        discovery.evaluation_pack_public_root,
        "public",
        "accuracy_definition",
        max_bytes=65536,
    )
    import contextlib

    origin, hold, source = submission_id, contextlib.nullcontext(), None
    rebound = (
        pool_store.origin_rebind(submission_id)
        if hasattr(pool_store, "origin_rebind")
        else None
    )
    if rebound is not None:
        # The king's origin task stayed on the old root: its rebind under the host-owned owner (`rebind_origin`) is the
        # origin, held for the span of this re-measure so the rebuild finds its owner.
        try:
            origin = _rebound_origin(adapter, pool_store, submission_id, rebound)
            hold = adapter.deriving(origin, rebound["hotkey"])
        except RetentionUnavailable as differs:
            if differs.code != "remeasure_rebind_differs":
                raise
            # a rebind filed under an EARLIER pack (write-once, so it can never match this one again): he is then an
            # old-contract king like any other, rebuilt from custody below (audit #3)
            rebound = None
    if (
        rebound is None
        and adapter.owner(submission_id) is None
        and _regrade_incumbent(pool_store) == submission_id
    ):
        # The king was admitted under an EARLIER contract (his pack has changed since, Deploy 5 Nov 06:15): his owner is
        # the one that contract records, held for the span of this re-measure so the rebuild finds it, as for a rebind.
        admitted = adapter.ledger.admitted_owner(submission_id)
        if admitted is not None:
            hold = adapter.deriving(submission_id, admitted[1])
        # ... and his request is not in the current provider's memory: his rebuilds build from his retained recipe
        source = retained_king_source(
            adapter,
            pool_store,
            submission_id,
            entry_id,
            artifact_directory=artifact_directory,
            entry_directory=entry_directory,
        )
    repeat = _repeat_of(
        adapter,
        origin,
        entry_id,
        source=source,
        artifact_directory=artifact_directory,
        entry_directory=entry_directory,
        runner=runner,
    )
    if stepwise:
        # The receiver's own upkeep (`king_upkeep`): at most ONE new rebuild per call, each kept in the pool store, so
        # live grades run between them and the next call resumes; the mean is filed by the call that finds all done.
        _one_rebuild_per_call(repeat, pool_store, submission_id, evaluation_key)
    try:
        with hold:
            return active.measure_incumbent(
                pool_store,
                submission_id,
                evaluation_key,
                koth_registry.comparator(
                    adapter.challenge_id,
                    score_pack,
                    accuracy,
                    exam=_floor_exam(adapter),
                    version=_registry_version(adapter),
                ),
                repeat,
            )
    except RebuildStep:
        return {"outcome": REMEASURE_IN_PROGRESS, "reason": "one_rebuild_done"}
    except crown_average.CrownAverageUnavailable as refused:
        raise RetentionUnavailable(refused.code) from refused


#: `remeasure_incumbent_pack(stepwise=True)` ran one rebuild and stopped: call it again for the next.
REMEASURE_IN_PROGRESS = "REMEASURE_IN_PROGRESS"


#: The stepwise stop (a BaseException, so the averaging loop's retries never take it for a failed build): defined in
#: `crown_average`, shared by the king's re-measure here and a contender's stepwise decision (`Active.decide`).
RebuildStep = crown_average_step.RebuildStep


def _one_rebuild_per_call(repeat, store, submission_id, key):
    """Wrap ``repeat``'s rebuilds: a rebuild already kept is returned from the store; the first new one runs and is
    kept; any further new one raises `RebuildStep`. A grade that is not a measurement (infrastructure) is not kept.
    """
    repeat.rebuild_at, repeat.rebuild_again_at = (
        crown_average_step.one_new_rebuild_per_call(
            store, submission_id, key, repeat.rebuild_at, repeat.rebuild_again_at
        )
    )


#: The label of a crown origin rebind's derived request (`LeanRecipeAdapter._request`'s ``rebuild``): its own task
#: identity, a pure function of the king's submission id, under the HOST-OWNED owner (`crown_common.HOST_OWNER`).
ORIGIN_REBIND = "ORIGIN_REBIND"


def _rebind_request(adapter, provider, hotkey, recipe, submission_id):
    return adapter._request(
        hotkey,
        recipe,
        evaluation_pack_digest=provider.evaluation_pack_digest,
        rebuild=f"{ORIGIN_REBIND}\0{submission_id}",
    )


def rebind_origin(adapter, pool_store, *, submission_id, source_envelope=None):
    """REBIND the SITTING king's origin on this receiver (an image move left its task on the old root): one derived request
    under the HOST-OWNED owner (`crown_common.HOST_OWNER`: never a submitter, in no miner's task list, status or
    ledger), the king's exact admitted recipe, bound to this receiver's pack, admitted through that provider's own
    `start_research_task` and CANCELLED at once, so it is never built, graded, filed in the Ladder or charged an
    exam-cap slot. A graph king's source is its retained envelope (``source_envelope``, from the old root),
    checked against the recipe's submission digest by the graph worker's own check, never the miner's workspace. Then
    the pool store files the rebind (`PoolStore.record_origin_rebind`), which `remeasure_incumbent_pack` reads.
    Operator-only and idempotent: a second run finds the same task and the same record.
    """
    import hashlib

    from carbon.battery.pool_store import StateError
    from carbon.development_session.construction_recipe import ConstructionRecipe
    from carbon.development_session.direct_graph_construction_worker import (
        _checked_envelope,
    )
    from carbon.research import DirectCancelTaskRequestV3, DirectTaskStateV3

    try:
        king = pool_store.submission(submission_id)
    except StateError as missing:
        raise RetentionUnavailable("rebind_king_not_admitted") from missing
    incumbent = pool_store.incumbent()
    if incumbent is None or incumbent.get("model_id") != submission_id:
        raise RetentionUnavailable("rebind_not_the_sitting_king")
    from carbon.challenge_validator.crown_common import HOST_OWNER

    # The HOST-OWNED owner (Validator (c)): never a submitter, in no miner's task list, status or ledger. The miner's
    # own provider and ledger are only read (the pool store's admitted recipe), never written.
    hotkey = HOST_OWNER
    recipe = ConstructionRecipe.from_dict(king["strategy"])
    graph = {}
    if recipe.to_dict()["source"]["kind"] == "graph":
        if type(source_envelope) is not bytes:
            raise RetentionUnavailable("rebind_graph_source_required")
        try:
            _checked_envelope(recipe, source_envelope)
        except ValueError as differs:
            raise RetentionUnavailable("rebind_graph_source_differs") from differs
        graph["graph_source"] = source_envelope
    provider = adapter._provider(hotkey)
    request = _rebind_request(adapter, provider, hotkey, recipe, submission_id)
    task_id = provider._task_id(request)
    if task_id.value not in provider._views:
        provider.set_origin_rebind(task_id.value)
        provider.start_research_task(
            request, measure_query=adapter._measure_query, **graph
        )
    if provider._views[task_id.value].state is not DirectTaskStateV3.CANCELLED:
        provider.cancel_research_task(
            DirectCancelTaskRequestV3(
                adapter.discovery.info.challenge_key,
                task_id,
                "origin-rebind-"
                + hashlib.sha256(task_id.value.encode()).hexdigest()[:32],
            )
        )
    pool_store.record_origin_rebind(submission_id, task_id.value, hotkey)
    return {"state": "ORIGIN_REBOUND", "origin": task_id.value}


def _rebound_origin(adapter, pool_store, submission_id, rebound):
    """The filed rebind's task, once it is shown to be the king's own: the record's owner is the host-owned one, and its
    provider holds exactly the rebind request for the king's admitted recipe on this pack.
    """
    from carbon.challenge_validator.crown_common import HOST_OWNER
    from carbon.development_session.construction_recipe import ConstructionRecipe

    king = pool_store.submission(submission_id)
    if rebound["hotkey"] != HOST_OWNER:
        raise RetentionUnavailable("remeasure_rebind_owner_not_host")
    provider = adapter._provider(rebound["hotkey"])
    recipe = ConstructionRecipe.from_dict(king["strategy"])
    expected = _rebind_request(
        adapter, provider, rebound["hotkey"], recipe, submission_id
    )
    if (
        provider._task_id(expected).value != rebound["origin"]
        or provider._requests.get(rebound["origin"]) != expected
    ):
        raise RetentionUnavailable("remeasure_rebind_differs")
    return rebound["origin"]


def _timing_step(adapter):
    """The Ladder step for this Challenge, max(eta, its registered rebuild
    noise): the precision a timed query must agree with the graded run to."""
    from carbon.challenge_validator import koth_registry
    from carbon.scoring import grade_feedback

    noise = koth_registry.rebuild_noise(
        adapter.discovery.info.challenge_key.challenge_id,
        version=_registry_version(adapter),
    )
    return grade_feedback.step(None if noise is None else noise["value"])


def _epoch_of_submission(adapter, submission_id, recipe_digest):
    """The epoch the submission's signed receipt arrived in, for a v3 Ladder
    document; None (a v2 document) when no recipe digest is named or the receipt's
    block is unavailable."""
    if recipe_digest is None:
        return None
    from carbon.challenge_validator import exam_cap

    block = exam_cap.submission_block(
        adapter.ledger, adapter.contract_digest, submission_id
    )
    return None if block is None else exam_cap.epoch_of(block)


def _ladder_owner(adapter, submission_id):
    """The hotkey of ``submission_id`` for its Ladder, read WITHOUT opening a provider first (an open is refused while
    the receiver stops, and opens a lazy owner): the receiver's own keys (`OwnerProviders.hotkey_of`), then the
    ledger's admission of it under this contract, `adapter.owner` only last (as `auto_grade.AutoGrader._task_owner`).
    """
    lookup = getattr(getattr(adapter, "provider_for", None), "hotkey_of", None)
    if callable(lookup):
        try:
            owner = lookup(submission_id)
        except Exception:  # noqa: BLE001 - fall back to the ledger
            owner = None
        if type(owner) is str:
            return owner
    owned = getattr(getattr(adapter, "ledger", None), "owned_outcome", None)
    if callable(owned):
        try:
            owner = owned(adapter.contract_digest, submission_id)
        except Exception:  # noqa: BLE001 - fall back to the adapter
            owner = None
        if type(owner) is str:
            return owner
    return adapter.owner(submission_id)


def _record_ladder(
    adapter,
    submission_id,
    *,
    exam_key,
    exam_version,
    gates,
    graded,
    recipe_digest=None,
    leg_minimums=None,
    score_pack=None,
    accuracy=None,
):
    """Apply the bound result to the miner's private-exam Ladder
    (`ladder_store`), stepped by the Challenge's registered rebuild noise from
    the one source the KOTH comparator also reads (`koth_registry`). Its own
    failure never unbinds the evaluation: the state says RECORDED or names the
    refusal."""
    try:
        from carbon.challenge_validator import koth_registry, part_feedback
        from carbon.challenge_validator.ladder_store import LadderStore

        hotkey = _ladder_owner(adapter, submission_id)
        if hotkey is None:
            return "UNAVAILABLE: ladder_owner_unknown"
        epoch = _epoch_of_submission(adapter, submission_id, recipe_digest)
        about = (
            {} if epoch is None else {"recipe_digest": recipe_digest, "epoch": epoch}
        )
        challenge_key = adapter.discovery.info.challenge_key
        from carbon.challenge_validator import crown_official

        # the number this version is ranked by (`crown_official`): its total, or its recorded accuracy half
        graded = crown_official.ranked_row(
            graded, challenge_key.challenge_id, _registry_version(adapter)
        )
        # Per-part feedback (schema v4) is served only on a Challenge whose custody
        # feedback-leak attack passed (part_feedback_attacks.json); otherwise v3.
        parts_passed = epoch is not None and part_feedback.served(
            challenge_key.challenge_id, exam_version
        )
        # owner BELOW-ZERO-FEEDBACK-RAW-PRIVATE narrowed by RAW-TOTAL-NOW-PARTS-AFTER-LEAK-TEST: a version scoring cells
        # below 0 (its custody record holds `own_raw`) shows the raw total on the v5 document (v6) on every scored grade,
        # and its raw parts only once that same leak attack passed, at the part step
        raw = accuracy.get("own_raw") if type(accuracy) is dict else None
        serves_parts = score_pack is not None and parts_passed and raw is None
        shown = LadderStore(adapter.ledger).record(
            hotkey,
            challenge_key,
            exam_key,
            graded,
            exam_version=exam_version,
            gates=gates,
            leg_minimums=leg_minimums,
            parts_registry=(
                part_feedback.parts_registry(score_pack) if serves_parts else None
            ),
            # owner G14: the gate report (v5) on a v3 document, with each gate's PUBLISHED rule
            published_rules=(
                None if serves_parts or epoch is None else _published_rules(adapter)
            ),
            raw=raw,
            raw_parts=parts_passed,
            **about,
            rebuild_noise=koth_registry.rebuild_noise(
                adapter.discovery.info.challenge_key.challenge_id,
                version=_registry_version(adapter),
            ),
        )
    except (ImportError, OSError, ValueError, KeyError, TypeError) as exc:
        return "UNAVAILABLE: " + str(getattr(exc, "code", type(exc).__name__))
    except RuntimeError as exc:
        # the door's typed refusals (`interface.Unavailable` and kin carry a str ``code``): live 116, 20 Nov 2026
        # 14:09:50Z, an owner open refused while the receiver stopped escaped here and failed a grade that had already
        # COUNTED; the Ladder's own failure only names itself. Any other RuntimeError is raised as before.
        code = getattr(exc, "code", None)
        if type(code) is not str:
            raise
        return "UNAVAILABLE: " + code
    return "RECORDED" + _record_gate_failures(
        adapter, submission_id, exam_key, shown, accuracy
    )


def _published_rules(adapter):
    """``{gate id: passes_when}`` of the version's published exam block (`published_exam.for_version`: the public
    registration, checked against the registered constants by its own tests), or None when none is published (the
    document then stays v3)."""
    try:
        from carbon.challenge_registry import published_exam

        block = published_exam.for_version(
            adapter.challenge_id, adapter.challenge_version
        )
    except Exception:  # noqa: BLE001 - no published block: v3, as before
        return None
    gates = (block or {}).get("gates")
    if type(gates) is not list:
        return None
    return {
        gate["id"]: gate["passes_when"]
        for gate in gates
        if type(gate) is dict
        and type(gate.get("id")) is str
        and type(gate.get("passes_when")) is str
    }


def _record_stop_ladder(adapter, submission_id, status, recipe_of):
    """File a COUNTED wall stop (``status``: `WALL_STOP_STATUS` or `EARLY_STOP_STATUS`) on the miner's Ladder as a
    NOT_SCORED document with its reason (TIMED_OUT / STOPPED_EARLY, `grade_feedback`), read against the served pack's
    own registration (evaluation version, registered score pack's gates and legs) as a graded result is. ``recipe_of``
    returns the submission's recipe digest (the v3/v4 document names its submission). Its own failure never changes the
    settled outcome: the state then names the refusal."""
    try:
        from carbon.scoring import dual_score
        from carbon.scoring.solver_benchmark_v3 import register_pack

        snapshot = adapter.discovery.evaluation_pack_snapshot
        private_root = adapter.discovery.evaluation_pack_private_root
        source = snapshot.read_source_registration(private_root)
        document = snapshot.read_json_role(
            private_root, "private", "score_pack", max_bytes=65536
        )
        body = {key: value for key, value in document.items() if key != "pack_digest"}
        score_pack = (
            dual_score.register_pack(body)
            if document.get("schema") == dual_score.PACK_SCHEMA
            else register_pack(body)
        )
        recipe_digest = recipe_of()
    except Exception as failure:  # noqa: BLE001 - never changes the settled outcome
        return "UNAVAILABLE: ladder_stop_" + type(failure).__name__
    return _record_ladder(
        adapter,
        submission_id,
        exam_key=snapshot.manifest_digest,
        exam_version=source["evaluation_version"],
        gates=score_pack["hard_gates"],
        graded={"status": status},
        recipe_digest=recipe_digest,
        leg_minimums={name: leg["minimum"] for name, leg in score_pack["legs"].items()},
        score_pack=score_pack,
    )


def _record_gate_failures(adapter, submission_id, exam_key, shown, accuracy):
    """A gate-failed grade's failing OUTPUTS and their closed REASON (`gate_failure_feedback`), kept per submission beside the Ladder,
    for the v6 feedback reply. Its own failure never touches the grade or the Ladder: the state then says so. ``""`` when there is
    nothing to record (any other status, or no identifiable failing output)."""
    if type(shown) is not dict or shown.get("status") != "GATE_FAILED":
        return ""
    try:
        from carbon.challenge_validator import gate_failure_feedback

        failures = gate_failure_feedback.derive(accuracy)
        if failures is None:
            return ""
        gate_failure_feedback.record(adapter.ledger, submission_id, exam_key, failures)
    except Exception as failure:  # noqa: BLE001 - never changes the grade
        return " (gate_failures unavailable: " + type(failure).__name__ + ")"
    return ""


def _pool_graded_version(adapter) -> bool:
    """Whether the receiver serves a POOL-GRADED version (the registry's pool kind, never a
    caller flag): Motor 1.5, Cooling 1.5, F08 1.6, F02 2.5."""
    from carbon.challenge_registry import published_exam

    return (adapter.challenge_id, adapter.challenge_version) in (
        published_exam._POOL_VERSIONS
    )


def _pack_is_sealed_bank(adapter) -> bool:
    """Whether the receiver's selected pack is a SEALED/POOL pack, from its manifest."""
    from carbon.scoring import sealed_batch_source

    snapshot = adapter.discovery.evaluation_pack_snapshot
    if snapshot is None:
        return False
    try:
        return sealed_batch_source.is_sealed(
            challenge=adapter.challenge_id,
            version=adapter.challenge_version,
            selected_pack=snapshot,
        )
    except sealed_batch_source.SealedBankRefused as refused:
        raise RetentionUnavailable(refused.code) from refused


def _pool_only_version(adapter):
    """Whether the served version is registered ``pool_only`` (`pool_version`); False for any version without such an
    entry (every live door's version)."""
    from carbon.scoring import pool_exam, pool_version

    try:
        return (
            pool_version.registered_policies(
                getattr(adapter, "challenge_id", None),
                getattr(adapter, "challenge_version", None),
            ).pool_only
            is True
        )
    except (pool_version.PoolConstantsNotRegistered, pool_exam.ExamRefused):
        return False


def _grade_selected_pack(adapter, submission_id, bound, artifacts, evidence, **kwargs):
    """`_grade_selected_pack_of`, with a self-trust candidate's repeat-pair receipts read under its graded trust count
    (`trust_pair_receipt`; walk 1, 28 Nov 2026) and, for a pool-only version, a failed gate as its verdict
    (`dual_score.gate_verdict_first`; model-eval ruling, 28 Nov 2026). Any other grade runs exactly as before.
    """
    from carbon.scoring import dual_score, trust_pair_receipt

    with (
        trust_pair_receipt.accepting(
            trust_pair_receipt.graded_trust_outputs(artifacts)
        ),
        dual_score.gate_verdict_first(_pool_only_version(adapter)),
    ):
        return _grade_selected_pack_of(
            adapter, submission_id, bound, artifacts, evidence, **kwargs
        )


def _is_v3_state_bytes(state_bytes) -> bool:
    if type(state_bytes) is not bytes or not state_bytes:
        return False
    try:
        with np.load(io.BytesIO(state_bytes), allow_pickle=False) as arc:
            if "__manifest__" not in arc.files:
                return False
            man = json.loads(arc["__manifest__"].tobytes().decode("utf-8"))
            return type(man) is dict and man.get("schema") == "carbon.jax-v3.state.v1"
    except (OSError, ValueError, UnicodeDecodeError):
        return False


@functools.lru_cache(maxsize=32)
def _cached_case_bank_bytes(
    private_root_str: str,
    manifest_digest: str,
    bank_path: str,
    bank_sha256: str,
):
    from carbon.development_session.construction_recipe import (
        _pack_inputs_npz,
        _unpack_inputs_arc,
    )
    from carbon.registry.digest import ArtifactAccessError, read_verified_artifact_bytes

    try:
        bank_raw = read_verified_artifact_bytes(
            Path(private_root_str), bank_path, bank_sha256, max_bytes=16 * 1024 * 1024
        )
        with np.load(io.BytesIO(bank_raw), allow_pickle=False) as loaded:
            bank = _unpack_inputs_arc(loaded)
    except (OSError, ValueError, KeyError, ArtifactAccessError) as exc:
        raise RetentionUnavailable("regrade_case_bank_unavailable") from exc
    n_rows = len(bank[0]) if isinstance(bank, tuple) else len(bank)
    if not n_rows or _pack_inputs_npz(bank) != bank_raw:
        raise RetentionUnavailable("regrade_case_bank_contract_changed")
    if isinstance(bank, tuple):
        for arr in bank:
            arr.flags.writeable = False
    else:
        bank.flags.writeable = False
    return bank, bank_raw


def _load_verified_case_bank(snapshot, private_root, practice):
    entry = snapshot.private.get("case_bank") if hasattr(snapshot, "private") else None
    if type(entry) is dict and "path" in entry and "sha256" in entry:
        bank, bank_raw = _cached_case_bank_bytes(
            str(private_root), snapshot.manifest_digest, entry["path"], entry["sha256"]
        )
    else:
        from carbon.development_session.construction_recipe import (
            _pack_inputs_npz,
            _unpack_inputs_arc,
        )

        try:
            bank_raw = snapshot.read_role(
                private_root, "private", "case_bank", max_bytes=16 * 1024 * 1024
            )
            with np.load(io.BytesIO(bank_raw), allow_pickle=False) as loaded:
                bank = _unpack_inputs_arc(loaded)
        except (OSError, ValueError, KeyError) as exc:
            raise RetentionUnavailable("regrade_case_bank_unavailable") from exc
        n_rows = len(bank[0]) if isinstance(bank, tuple) else len(bank)
        if not n_rows or _pack_inputs_npz(bank) != bank_raw:
            raise RetentionUnavailable("regrade_case_bank_contract_changed")
        if isinstance(bank, tuple):
            for arr in bank:
                arr.flags.writeable = False
        else:
            bank.flags.writeable = False
    if isinstance(practice, tuple):
        if (
            not isinstance(bank, tuple)
            or getattr(bank, "_fields", None) != getattr(practice, "_fields", None)
            or len(bank) != 3
            or len({len(a) for a in bank}) != 1
            or not len(bank[0])
            or any(
                a.dtype != p.dtype or a.ndim != p.ndim or a.shape[1:] != p.shape[1:]
                for a, p in zip(bank, practice)
            )
        ):
            raise RetentionUnavailable("regrade_case_bank_contract_changed")
    elif (
        not isinstance(bank, np.ndarray)
        or bank.dtype != practice.dtype
        or bank.ndim != practice.ndim
        or bank.shape[1:] != practice.shape[1:]
    ):
        raise RetentionUnavailable("regrade_case_bank_contract_changed")
    return bank, bank_raw


def _bootstrap_total_se_v3(
    spec, all_pred: np.ndarray, pack_dir: Path, *, resamples: int = 200
) -> float:
    from carbon.jax_exam_v3 import scorer_v3

    with np.load(pack_dir / "sealed_exam_v3.npz", allow_pickle=False) as arc:
        if "in_range_x" in arc.files:
            n_ir = len(arc["in_range_x"])
            sc_x = arc["scored_x"]
            n_sc = len(sc_x)
        elif "scored_ref_seq" in arc.files:
            n_ir = len(arc["in_range_theta"])
            base_sc = (arc["scored_theta"], arc["scored_obs_0"], arc["scored_ref_seq"])
            sc_x = (*base_sc, arc["scored_xi"]) if "scored_xi" in arc.files else base_sc
            n_sc = len(sc_x[0])
        else:
            n_ir = len(arc["in_range_theta"])
            sc_x = (arc["scored_theta"], arc["scored_obs_0"], arc["scored_u_seq"])
            n_sc = len(sc_x[0])
        sc_y = arc["scored_y"]
        sc_st = arc["scored_strata"]
        sc_cls = arc["scored_classes"]
        u_arr = arc["u_scales"]
        anchors = arc["zero_anchors"]
        admitted = arc["admitted_mask"]
        c_st = arc["cell_strata"]
        c_cls = arc["cell_classes"]
        c_out = arc["cell_outputs"]
    sc_pred = all_pred[n_ir:]
    sc_err, sc_valid = scorer_v3._compute_error_u(spec, sc_pred, sc_y, u_arr, sc_x)
    sc_err_clipped = np.maximum(sc_err, scorer_v3.F1_FLOOR_U)
    if n_sc <= 1:
        return 0.0
    rng = np.random.default_rng(0)
    idx = rng.integers(0, n_sc, size=(resamples, n_sc))
    strata_vals: dict[int, list[np.ndarray]] = {}
    for ci in np.flatnonzero(admitted):
        st, cl, j = int(c_st[ci]), int(c_cls[ci]), int(c_out[ci])
        m = (sc_st == st) & (sc_cls == cl) & sc_valid[:, j]
        if not np.any(m):
            continue
        anc = float(anchors[ci])
        denom = math.log(anc / scorer_v3.F1_FLOOR_U)
        mask_idx = m[idx]  # (R, n_sc)
        vals = sc_err_clipped[:, j][idx]  # (R, n_sc)
        cnt = np.sum(mask_idx, axis=1)
        safe_cnt = np.maximum(cnt, 1)
        ce = np.sum(np.where(mask_idx, vals, 0.0), axis=1) / safe_cnt
        cell_scores = np.where(
            cnt > 0,
            np.clip(
                np.log(anc / np.maximum(ce, scorer_v3.F1_FLOOR_U)) / denom,
                scorer_v3.F1_CELL_LOW,
                1.0,
            ),
            np.nan,
        )
        strata_vals.setdefault(st, []).append(cell_scores)
    if not strata_vals:
        return 0.0
    s_arrays = []
    for lst in strata_vals.values():
        stack = np.stack(lst, axis=1)
        finite = np.isfinite(stack)
        s_cnt = np.maximum(np.sum(finite, axis=1), 1)
        s_arrays.append(np.sum(np.where(finite, stack, 0.0), axis=1) / s_cnt)
    totals = np.maximum(0.0, np.mean(np.stack(s_arrays, axis=1), axis=1))
    return float(np.std(totals, ddof=1))


def _resolve_v3_pack_dir(private_root: Path, challenge_id: str, version: str) -> Path:
    for cand in (private_root, private_root / "private"):
        npz_p = cand / "sealed_exam_v3.npz"
        man_p = cand / "sealed_manifest_v3.json"
        if npz_p.is_file() and man_p.is_file():
            man = json.loads(man_p.read_text("utf-8"))
            if (
                man.get("schema") == "carbon.jax-v3.sealed-pack.v1"
                and man.get("challenge_id") == challenge_id
                and man.get("version") == version
                and man.get("sealed_npz_sha256") == _sha(npz_p.read_bytes())
            ):
                return cand
            raise RetentionUnavailable("v3_sealed_npz_digest_mismatch")
    for ref_p in (
        private_root / "private" / "reference_rows.json",
        private_root / "reference_rows.json",
    ):
        if not ref_p.is_file():
            continue
        rows = json.loads(ref_p.read_text("utf-8"))
        if (
            isinstance(rows, list)
            and rows
            and isinstance(rows[0], dict)
            and "v3_sealed_npz_b64" in rows[0]
        ):
            import base64
            import tempfile

            man = rows[0].get("v3_sealed_manifest") or {}
            npz_raw = base64.b64decode(
                rows[0]["v3_sealed_npz_b64"].encode("ascii"), validate=True
            )
            npz_dig = _sha(npz_raw)
            if (
                man.get("schema") != "carbon.jax-v3.sealed-pack.v1"
                or man.get("challenge_id") != challenge_id
                or man.get("version") != version
                or man.get("sealed_npz_sha256") != npz_dig
            ):
                raise RetentionUnavailable("v3_sealed_npz_digest_mismatch")
            cache_dir = (
                Path(tempfile.gettempdir())
                / "carbon_v3_pack_cache"
                / npz_dig.removeprefix("sha256:")
            )
            cache_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            if not (cache_dir / "sealed_exam_v3.npz").is_file():
                (cache_dir / "sealed_exam_v3.npz").write_bytes(npz_raw)
            if not (cache_dir / "sealed_manifest_v3.json").is_file():
                (cache_dir / "sealed_manifest_v3.json").write_bytes(_json(man))
            return cache_dir
    raise RetentionUnavailable("v3_sealed_pack_unavailable")


def _retain_v3_selected_pack_evaluation(
    adapter,
    submission_id,
    result,
    artifacts,
    evidence=None,
    regrade=None,
    pool_store=None,
    repeat=None,
):
    import io

    import jax
    import jax.numpy as jnp

    from carbon.challenge_validator import crown_official, exam_cap, exam_rotation
    from carbon.challenge_validator.bank_promotion import PAIRED_BINDING
    from carbon.development_session.data import write_once
    from carbon.jax_exam_v3 import (
        auditor_v3,
        contract_v3,
        scorer_v3,
        seam_adapter_v3,
        trainer_v3,
    )
    from carbon.scoring import dual_score

    if result.get("evaluation_pack_digest") is None:
        return result
    cap = reservation = None
    counted = None
    uncounted = regrade is not None and not regrade.counted
    record_id = (
        regrade.origin_task_id
        if regrade is not None and regrade.counted
        else submission_id
    )
    hotkey = adapter.owner(submission_id) if regrade is None else regrade.owner
    discovery = adapter.discovery
    snapshot = discovery.evaluation_pack_snapshot
    private_root = discovery.evaluation_pack_private_root
    material = discovery._material
    score_document = snapshot.read_json_role(
        private_root, "private", "score_pack", max_bytes=65536
    )
    if (
        type(score_document) is not dict
        or score_document.get("schema") != dual_score.PACK_SCHEMA
    ):
        return result
    source = snapshot.read_source_registration(private_root)
    try:
        cap = exam_cap.ExamCap(
            adapter.ledger, cadence=getattr(adapter, "exam_cadence", None)
        )
        from . import grade_sequencer

        grade_sequencer.reserve_turn()
        reservation = cap.reserve(
            hotkey=hotkey,
            challenge_id=adapter.challenge_id,
            challenge_version=adapter.challenge_version,
            exam_key=snapshot.manifest_digest,
            submission_id=record_id,
            block=(
                exam_cap.submission_block(
                    adapter.ledger, adapter.contract_digest, record_id
                )
                if not uncounted
                else None
            ),
            regrade=uncounted,
        )
    except exam_cap.ExamCapRefused as refused:
        return {
            **result,
            "private_evaluation_state": "UNAVAILABLE",
            "private_evaluation_reason": getattr(refused, "code", str(refused)),
            **_limit_message(
                adapter, record_id, getattr(refused, "code", str(refused))
            ),
        }
    finally:
        grade_sequencer.claimed()

    try:
        bank, bank_raw = _load_verified_case_bank(
            snapshot, private_root, material["practice_inputs"]
        )
        registered = _register_retained_pack_source(
            adapter,
            submission_id,
            result,
            trusted_job=source["trusted_job"],
            registration=source["benchmark_registration"],
            ordered_query_bytes=[bank_raw],
            evaluation_version=source["evaluation_version"],
        )
        entry = registered["entry"]
        v3_pack_dir = _resolve_v3_pack_dir(
            private_root, adapter.challenge_id, adapter.challenge_version
        )
        spec = seam_adapter_v3.spec_for(adapter.challenge_id, adapter.challenge_version)
        state_bytes = artifacts["state.npz"]
        eval_bank = bank
        if isinstance(spec, contract_v3.PolicySpec):
            with np.load(
                v3_pack_dir / "sealed_exam_v3.npz", allow_pickle=False
            ) as sc_arc:
                if "in_range_xi" in sc_arc.files and "scored_xi" in sc_arc.files:
                    eval_bank = (
                        *bank,
                        np.concatenate([sc_arc["in_range_xi"], sc_arc["scored_xi"]], 0),
                    )
        all_pred, all_sig, state_man = seam_adapter_v3.predict_v3_state(
            state_bytes, eval_bank, state_digest=entry["state_digest"]
        )
        # Fast pure-XLA deterministic repeat verification without duplicate containers
        rep_pred, rep_sig, _ = seam_adapter_v3.predict_v3_state(
            state_bytes, eval_bank, state_digest=entry["state_digest"]
        )
        if not np.allclose(
            all_pred, rep_pred, atol=1e-12, rtol=1e-12
        ) or not np.allclose(all_sig, rep_sig, atol=1e-12, rtol=1e-12):
            raise RetentionUnavailable("v3_repeat_nondeterministic")
        sf = np.asarray(
            (
                spec.sigma_floor
                if hasattr(spec, "sigma_floor") and spec.sigma_floor is not None
                else 0.0
            ),
            np.float64,
        )
        auditor_ok = True
        auditor_err: str | None = None
        auditor_summary: dict = {
            "door_source_identity": state_man.get("v3_door_source_identity")
        }
        expected_door_id = seam_adapter_v3.v3_door_source_identity(
            adapter.challenge_id, adapter.challenge_version
        )
        trusted_build_audit_verified = False
        build_raw = artifacts.get("build-receipt.json")
        if build_raw is not None:
            try:
                build_doc = json.loads(build_raw.decode("utf-8"))
                fit_doc = build_doc.get("fit") if isinstance(build_doc, dict) else None
                if isinstance(fit_doc, dict):
                    if fit_doc.get("audit_ok") is False:
                        auditor_ok = False
                        auditor_err = "v3_build_audit_failed"
                    elif (
                        isinstance(build_doc, dict)
                        and build_doc.get("state_digest") == entry["state_digest"]
                        and fit_doc.get("audit_ok") is True
                        and fit_doc.get("audit_physics_laws_ok") is True
                        and fit_doc.get("door_source_identity") == expected_door_id
                        and state_man.get("v3_door_source_identity") == expected_door_id
                    ):
                        trusted_build_audit_verified = True
                    for ak, av in fit_doc.items():
                        if ak.startswith("audit_"):
                            auditor_summary[ak] = av
            except (ValueError, UnicodeDecodeError):
                auditor_ok = False
                auditor_err = "v3_build_receipt_invalid"
        try:
            with np.load(io.BytesIO(material["train"]), allow_pickle=False) as tr_arc:
                if "inputs" in tr_arc.files:
                    tr_x = tr_arc["inputs"].copy()
                elif "ref_seq" in tr_arc.files:
                    base_tr = contract_v3.PolicyInputs(
                        tr_arc["theta"].copy(),
                        tr_arc["obs_0"].copy(),
                        tr_arc["ref_seq"].copy(),
                    )
                    tr_x = (
                        (*base_tr, tr_arc["xi"].copy())
                        if "xi" in tr_arc.files
                        else base_tr
                    )
                else:
                    tr_x = (
                        tr_arc["theta"].copy(),
                        tr_arc["obs_0"].copy(),
                        tr_arc["u_seq"].copy(),
                    )
            with jax.enable_x64(spec.dtype == "float64"):
                with np.load(io.BytesIO(state_bytes), allow_pickle=False) as st_arc:
                    graph_docs = {
                        fn: json.loads(st_arc[Path(fn).stem].tobytes().decode("utf-8"))
                        for fn in state_man["graph_files"]
                    }
                    members = [
                        {
                            "physics": [
                                jnp.asarray(st_arc[f"member{mi:06d}_{pk}"])
                                for pk in state_man["param_phys_keys"]
                            ],
                            "trust": [
                                jnp.asarray(st_arc[f"member{mi:06d}_{tk}"])
                                for tk in state_man["param_trust_keys"]
                            ],
                        }
                        for mi in range(int(state_man["n_members"]))
                    ]
                    state_model = trainer_v3.V3TrainedModel(
                        spec=spec,
                        recipe=contract_v3.load_recipe(graph_docs),
                        members=members,
                        combine=st_arc["combine"].copy(),
                        mu=st_arc["mu"].copy(),
                        sd=st_arc["sd"].copy(),
                        sigma_floor=sf,
                        audit_info={},
                        train_metrics={},
                        graph_docs=graph_docs,
                        input_meta={},
                    )
                live_audit = (
                    auditor_v3.audit_laws_only(spec, state_model, tr_x)
                    if trusted_build_audit_verified
                    else auditor_v3.audit_model(spec, state_model, tr_x)
                )
            if auditor_ok:
                auditor_summary = {
                    **auditor_summary,
                    **{
                        k: v
                        for k, v in live_audit.items()
                        if isinstance(v, (int, float, bool, str))
                        and not (isinstance(v, float) and not math.isfinite(v))
                    },
                }
        except contract_v3.ContractV3Refused as exc:
            auditor_ok = False
            auditor_err = exc.code
            auditor_summary["physics_laws"] = f"FAILED:{exc.code}"
        v3_receipt = scorer_v3.grade_arrays(
            spec,
            all_pred,
            all_sig,
            v3_pack_dir,
            sigma_floor=sf,
            auditor_ok=auditor_ok,
            auditor_err=auditor_err,
            auditor_summary=auditor_summary,
        )
        total_score = float(v3_receipt["total_score"])
        koth_admitted = bool(v3_receipt["koth_admitted"])
        in_range_passed = bool(v3_receipt["in_range_passed"])
        self_trust_valid = bool(v3_receipt.get("self_trust_valid", True))
        strata_floor_passed = bool(v3_receipt.get("strata_floor_passed", True))
        auditor_passed = bool(auditor_ok)
        finite_ok = bool(np.all(np.isfinite(all_pred)) and np.all(np.isfinite(all_sig)))

        def _v3_gate_verdict(gate_name: str) -> str:
            g = gate_name.lower()
            if "in_range" in g:
                return "PASS" if in_range_passed else "FAIL"
            if "trust" in g or "sigma" in g:
                return "PASS" if self_trust_valid else "FAIL"
            if "strata" in g or "floor" in g:
                return "PASS" if strata_floor_passed else "FAIL"
            if (
                "physics" in g
                or "law" in g
                or "grad" in g
                or "audit" in g
                or "c1" in g
                or "taylor" in g
            ):
                return "PASS" if auditor_passed else "FAIL"
            return "PASS" if koth_admitted else "FAIL"

        gate_verdicts = {
            gate: _v3_gate_verdict(gate)
            for gate in source["benchmark_registration"]["mandatory_gates"]
        }
        if (
            not finite_ok
            or v3_receipt.get("schema") != "carbon.jax-v3.public-receipt.v1"
        ):
            score_status = "CANDIDATE_INVALID"
        elif koth_admitted:
            score_status = "SCORED_DEVELOPMENT_CANDIDATE"
        else:
            score_status = "MANDATORY_GATE_FAILED"
        directory = _private_evaluation_directory(result, submission_id)
        preds_npz_path = directory / "predictions.npz"
        np.savez(preds_npz_path, predictions=all_pred, sigma=all_sig)
        preds_npz_sha = _sha(preds_npz_path.read_bytes())
        compact_receipt = {
            "schema": "carbon.jax-v3.grade-receipt.v1",
            "challenge_id": spec.challenge_id,
            "version": spec.version,
            "entry_id": entry["entry_id"],
            "state_digest": entry["state_digest"],
            "evaluation_pack_digest": snapshot.manifest_digest,
            "predictions_npz_sha256": preds_npz_sha,
            "total_score": total_score,
            "total_raw": float(v3_receipt["total_raw"]),
            "strata_means": v3_receipt["strata_means"],
            "in_range_passed": in_range_passed,
            "self_trust_valid": self_trust_valid,
            "strata_floor_passed": strata_floor_passed,
            "auditor_ok": auditor_passed,
            "auditor_error": auditor_err,
            "koth_admitted": koth_admitted,
            "nll_report": float(v3_receipt["nll_report"]),
            "door_source_identity": state_man.get("v3_door_source_identity"),
        }
        compact_bytes = _json(compact_receipt)
        receipt_path = directory / "v3-grade-receipt.json"
        write_once(receipt_path, compact_bytes)
        dual_sha = _sha(compact_bytes)
        se_val = _bootstrap_total_se_v3(
            spec, all_pred, v3_pack_dir, resamples=_SE_RESAMPLES
        )
        se_doc = {
            "schema": exam_rotation.SE_SCHEMA,
            "exam_key": snapshot.manifest_digest,
            "resamples": _SE_RESAMPLES,
            "total": total_score,
            "standard_error": se_val,
            "status": "MEASURED",
        }
        write_once(directory / exam_rotation.SE_SIDECAR, _json(se_doc))

        source_raw = registered["evaluation_source_receipt_raw"]
        source_obj = json.loads(source_raw.decode("utf-8"))
        refs = registered["references"]
        coverage = {
            st: sum(r.get("status") == st for r in refs)
            for st in ("RESOLVED", "UNRESOLVED", "FAILED_INFRA")
        }
        model_row = {
            "artifact_digest": entry["entry_id"],
            "score": total_score,
            "legs": {"A": total_score, "D": total_score},
            "status": score_status,
            "gates": gate_verdicts,
            "decision_outcome": "PASS" if koth_admitted else "FAIL",
        }
        scoring = {
            "schema": "carbon.scoring.dual-benchmark-result.v4",
            "models": [model_row],
        }
        score_digest = _sha(_json(scoring))
        score_pack = registered["score_pack"]
        v3_evidence = {
            "schema": PAIRED_BINDING,
            "scope": "PRIVATE_OPERATOR_DEVELOPMENT",
            "status": "BOUND_DEVELOPMENT_ONLY",
            "official_score": False,
            "official_eligible": False,
            "challenge": adapter.challenge_id,
            "challenge_version": adapter.challenge_version,
            "evaluation_version": source_obj["evaluation_version"],
            "registration_digest": source_obj["registration_digest"],
            "evaluation_pack_digest": snapshot.manifest_digest,
            "source_receipt_sha256": registered["registered_source_receipt_sha256"],
            "dual_measurement_receipt_sha256": dual_sha,
            "inference_pair_sha256": preds_npz_sha,
            "evaluation_version_digest": _sha(_json(source_obj)),
            "entry_id": entry["entry_id"],
            "state_digest": entry["state_digest"],
            "measurement_contract_digest": score_pack["measurement_contract_digest"],
            "producer_digest": state_man.get("v3_door_source_identity")
            or _sha(b"carbon.jax-v3"),
            "common_mask_digest": _sha(_json(source_obj["cases"])),
            "ordered_query_material_digest": _sha(_json([_sha(bank_raw)])),
            "reference_rows_digest": _sha(_json(refs)),
            "reference_coverage": coverage,
            "reference_coverage_digest": _sha(
                _json([{"id": r.get("id"), "status": r.get("status")} for r in refs])
            ),
            "score_compatibility": {
                "score_pack_digest": score_pack["pack_digest"],
                "scoring_version": score_document["schema"],
                "execution_profile_digest": _sha(
                    _json(source["benchmark_registration"]["timing_profile"])
                ),
            },
            "score_result_digest": score_digest,
            "model_result_digest": _sha(
                _json(
                    {
                        "source": source_obj,
                        "entry_id": entry["entry_id"],
                        "state_digest": entry["state_digest"],
                        "measurement_receipt": compact_receipt,
                        "scoring": scoring,
                    }
                )
            ),
            "scoring": scoring,
            "model_p": {
                "measurement_status": "MEASURED",
                "gate_outcomes": gate_verdicts,
                "score_status": score_status,
                "physics_benefit": total_score,
                "design_benefit": total_score,
                "total_score": total_score,
                "decision_outcome": "PASS" if koth_admitted else "FAIL",
            },
        }
        binding_path = directory / "private-evaluation-binding.json"
        write_once(binding_path, _json(v3_evidence))
        confirmation = (
            {
                "schema": crown_official.CONFIRMATION_SCHEMA,
                "exam_key": snapshot.manifest_digest,
                "dual_measurement_sha256": dual_sha,
                "status": "MEASURED",
                "value": total_score,
                "sets_sha256": _sha(_json(v3_receipt["strata_means"])),
            }
            if (crown_official.ACTIVE or {}).get("confirmation") is not None
            else None
        )
        cap.settle(reservation, score_status)
        counted = reservation if not uncounted else None
        reservation = None
        bind_inputs = {
            "entry": entry,
            "score_pack": score_pack,
            "evaluation_source_receipt_raw": source_raw,
            "expected_evaluation_pack_digest": snapshot.manifest_digest,
            "selected_evaluation_pack": snapshot,
            "v3_evidence": v3_evidence,
        }
        koth = None
        if pool_store is not None and not uncounted:
            counted = None
            koth = _contend(
                adapter,
                pool_store,
                record_id,
                artifacts,
                bind_inputs,
                registered["registered_source_receipt_sha256"],
                repeat=lambda sid: {
                    "submission_id": sid,
                    "owner": hotkey,
                    "recipe_digest": entry["recipe_digest"],
                    "evaluation_key": snapshot.manifest_digest,
                    "evidence": v3_evidence,
                },
                confirmation=confirmation,
            )
    except Exception:
        if reservation is not None:
            cap.settle(reservation, "UNAVAILABLE")
        if counted is not None:
            cap.give_back_unfinished(counted)
        raise

    accuracy_record = {
        "total": total_score,
        "strata_means": v3_receipt["strata_means"],
        "in_range_passed": in_range_passed,
    }
    ladder_gates = list(
        dict.fromkeys([*score_pack["hard_gates"], "self_trust", "strata_floor"])
    )
    ladder_graded = {
        **model_row,
        "gates": {
            **gate_verdicts,
            "self_trust": _v3_gate_verdict("self_trust"),
            "strata_floor": _v3_gate_verdict("strata_floor"),
        },
    }
    return {
        **result,
        "private_evaluation_state": "BOUND_DEVELOPMENT_ONLY",
        "private_evaluation_path": binding_path,
        "v3_grade_receipt_path": receipt_path,
        "v3_predictions_npz_path": preds_npz_path,
        **(
            {
                "graded_row": model_row,
                "registered_source_receipt_sha256": registered[
                    "registered_source_receipt_sha256"
                ],
            }
            if uncounted
            else {
                "ladder_feedback_state": _record_ladder(
                    adapter,
                    record_id,
                    exam_key=snapshot.manifest_digest,
                    exam_version=source["evaluation_version"],
                    gates=ladder_gates,
                    graded=ladder_graded,
                    recipe_digest=entry["recipe_digest"],
                    leg_minimums={
                        name: leg["minimum"] for name, leg in score_pack["legs"].items()
                    },
                    score_pack=score_pack,
                    accuracy=accuracy_record,
                )
            }
        ),
        **({} if koth is None else {"koth_comparison": koth}),
    }


def _grade_selected_pack_of(
    adapter,
    submission_id,
    bound,
    artifacts,
    evidence,
    *,
    pool_store,
    artifact_directory,
    entry_directory,
):
    """The selected pack's private evaluation of one retained task.

    A development pack is graded on the task's own (practice) query, as always. A SEALED/POOL
    pack's case bank is its own canonical bank, not the task's practice query, so its counted
    grade is `_counted_bank_grade` (GPU_REBUILD_RULINGS section 11). The branch is chosen by the
    pack's manifest, never by a caller flag.
    """
    if bound.get("evaluation_pack_digest") is not None and _is_v3_state_bytes(
        artifacts.get("state.npz")
    ):
        return _retain_v3_selected_pack_evaluation(
            adapter,
            submission_id,
            bound,
            artifacts,
            evidence,
            pool_store=pool_store,
        )
    if bound.get("evaluation_pack_digest") is None or not _pack_is_sealed_bank(adapter):
        return _retain_selected_pack_evaluation(
            adapter,
            submission_id,
            bound,
            artifacts,
            evidence,
            pool_store=pool_store,
            repeat=(
                _repeat_of(
                    adapter,
                    submission_id,
                    bound.get("entry_id"),
                    pool_store=pool_store,
                    artifact_directory=artifact_directory,
                    entry_directory=entry_directory,
                )
                if pool_store is not None
                else None
            ),
        )
    return _counted_bank_grade(
        adapter,
        submission_id,
        bound,
        pool_store=pool_store,
        artifact_directory=artifact_directory,
        entry_directory=entry_directory,
    )


def _counted_bank_grade(
    adapter,
    submission_id,
    bound,
    *,
    pool_store,
    artifact_directory,
    entry_directory,
    runner=None,
):
    """Retain, then grade the retained state over the pack's canonical bank, COUNTED.

    The retain step has bound the trained state (and checked the practice inputs). Here the
    exam-cap slot is reserved first (refused before any inference, so nothing is spent on a
    refused attempt), then the same bank inference, single-call stage, dual measurement, pool
    grade and KOTH as a regrade run, with the slot consumed by the grade: a typed
    infrastructure failure gives it back, a candidate outcome keeps it.
    """
    from carbon.challenge_validator import exam_cap

    snapshot = adapter.discovery.evaluation_pack_snapshot
    owner = adapter.owner(submission_id)
    if owner is None:
        raise RetentionUnavailable("owned_task_unavailable")
    cap = exam_cap.ExamCap(
        adapter.ledger, cadence=getattr(adapter, "exam_cadence", None)
    )
    from . import grade_sequencer

    # design A: reservations in claim order (the owner's open above runs before, outside the turn)
    grade_sequencer.reserve_turn()
    try:
        reservation = cap.reserve(
            hotkey=owner,
            challenge_id=adapter.challenge_id,
            challenge_version=adapter.challenge_version,
            exam_key=snapshot.manifest_digest,
            submission_id=submission_id,
            block=exam_cap.submission_block(
                adapter.ledger, adapter.contract_digest, submission_id
            ),
        )
    except exam_cap.ExamCapRefused as refused:
        code = getattr(refused, "code", str(refused))
        return {
            **bound,
            "private_evaluation_state": "UNAVAILABLE",
            "private_evaluation_reason": code,
            **_limit_message(adapter, submission_id, code),
        }
    finally:
        # the order-dependent reservation is made (or refused): later grades may reserve (design A)
        grade_sequencer.claimed()
    from carbon.development_session.research_carrier import grade_session

    try:
        # Item 4: the grade's fixed inference ops (graded pass, pair / repeat, menu re-check) share ONE worker container,
        # each its own process; the speed stage keeps its own. Removed when the grade ends, however it ends.
        with grade_session():
            graded = regrade_retained_entry(
                adapter,
                bound["entry_id"],
                artifact_directory=artifact_directory,
                entry_directory=entry_directory,
                pool_store=pool_store,
                counted=True,
                runner=runner,
            )
    except EarlyWallStop as stopped:
        # The registered strict lower bound: the pass could not have finished inside the wall. The candidate's wall stop,
        # typed and settled exactly as a stop at the wall (COUNTED, never FAILED_INFRA, no retry); the projection is kept
        # privately beside the evaluation (counts and seconds only, best effort).
        try:
            from carbon.development_session.data import write_once

            directory = _private_evaluation_directory(bound, submission_id)
            write_once(directory / "early-wall-stop.json", _json(stopped.record))
        except Exception:  # noqa: BLE001, S110 - evidence is best effort
            pass
        settled = _settle_candidate_wall_hit(cap, reservation, bound, "early_stop")
        # The miner's graded outcome: NOT_SCORED / STOPPED_EARLY on the Ladder (and so the board), Lead 15 Nov.
        recipe_digest = stopped.recipe_digest
        settled["ladder_feedback_state"] = _record_stop_ladder(
            adapter, submission_id, EARLY_STOP_STATUS, lambda: recipe_digest
        )
        return settled
    except Exception:
        # The grading did not complete: the slot goes back (it is not the miner's result).
        try:
            cap.settle(reservation, "UNAVAILABLE")
        except ValueError:
            pass
        raise
    kept = {
        key: value
        for key, value in graded.items()
        if key.startswith(("private_evaluation", "ladder_feedback", "koth_"))
    }
    return {**bound, **kept, "bank_grade_entry_id": graded["entry_id"]}


def _retain_served_artifacts(
    adapter,
    submission_id: str,
    *,
    artifact_directory: Path,
    entry_directory: Path,
) -> tuple:
    """Retain a served task's artifacts into the create-only bank (the shared first half of
    `retain_served_result` and `retain_rebuild_evidence`) and return ``(provider, task, result, artifacts,
    evidence)``. It grades nothing and files nothing in any pool, Ladder or exam cap."""
    from carbon.challenge_validator.lean_recipe import LeanRecipeAdapter
    from carbon.development_session.construction_recipe import ConstructionRecipe
    from carbon.development_session.data import write_once
    from carbon.development_session.library_bundles import (
        _context_digest,
        bundle_ref,
        load_cached_bundle_material,
    )
    from carbon.research import (
        DirectGetTaskRequestV3,
        DirectTaskStateV3,
        ResearchTaskId,
        canonical_bytes,
    )

    if type(adapter) is not LeanRecipeAdapter or type(submission_id) is not str:
        raise TypeError("trusted served adapter and task identity required")
    if re.fullmatch(r"rtsk_[0-9a-f]{64}", submission_id) is None:
        raise RetentionUnavailable("task_identity_invalid")
    owner = adapter.owner(submission_id)
    if owner is None:
        raise RetentionUnavailable("owned_task_unavailable")
    provider = adapter._provider(owner)
    task_id = ResearchTaskId(submission_id)
    task = provider.get_research_result(
        DirectGetTaskRequestV3(adapter.discovery.info.challenge_key, task_id)
    ).task
    if task.state is not DirectTaskStateV3.SUCCEEDED:
        raise RetentionUnavailable("task_not_succeeded")
    try:
        evidence = provider.private_attempt(task_id)
    except ValueError as exc:
        raise RetentionUnavailable("verified_attempt_unavailable") from exc
    if evidence is None:
        raise RetentionUnavailable("verified_attempt_unavailable")
    recipe = ConstructionRecipe.from_dict(provider._requests[submission_id].recipe)
    if recipe.to_dict()["source"]["kind"] == "graph":
        artifacts = _collect_graph_artifacts(
            provider, submission_id, task, evidence, recipe, adapter.discovery._material
        )
        result = _retain_graph_artifacts(
            artifacts,
            submission_id,
            artifact_directory=artifact_directory,
            entry_directory=entry_directory,
            sources=_operation_sources(provider, evidence),
        )
        return provider, task, result, artifacts, evidence
    if recipe.to_dict()["source"]["kind"] != "bundle":
        raise RetentionUnavailable("source_kind_unavailable")
    admitted_binding = provider._task_image_bindings.get(submission_id)
    if provider.image_resolver is not None and admitted_binding is None:
        raise RetentionUnavailable("admitted_image_binding_unavailable")
    overlay = evidence.get("schema") == "carbon.direct-private-attempt.overlay.v1"
    if overlay:
        from carbon.development_session.library_bundles import (
            LibraryBundleRef,
            load_pinned_bundle_directory,
            verify_bundle_parent_environment,
        )
        from carbon.development_session.library_environment_cache import (
            _verified_overlay_tree,
            inspect_staged_bundle_material,
        )

        try:
            selected = LibraryBundleRef.from_dict(
                recipe.to_dict()["source"]["bundle_ref"]
            )
            # Each bundle's parent is its pinned runtime's (two CPU parents); the door still serves it. A task built
            # under an EARLIER door: that door's parent and inference image (`_bundle_overlay_images`).
            binding = json.loads(admitted_binding)
            parent, inference = _bundle_overlay_images(
                provider, _construction_parent(provider, selected), binding
            )
            receipt = evidence["prep_receipt"]
            if (
                type(binding) is not list
                or len(binding) != 2
                or binding[0] != "BUNDLE_OVERLAY"
                or type(binding[1]) is not dict
                or binding[1]
                != {
                    "parent_image_id": parent.image_id,
                    "bundle_ref": selected.to_dict(),
                    "tree_digest": evidence["overlay_tree_digest"],
                    "archive_digest": evidence["overlay_archive_digest"],
                }
                or receipt.get("bundle_ref") != selected.to_dict()
                or receipt.get("parent_image_id") != parent.image_id
                or receipt.get("tree_digest") != evidence["overlay_tree_digest"]
                or receipt.get("archive_sha256") != evidence["overlay_archive_digest"]
                or evidence.get("image_id") != parent.image_id
                or evidence.get("parent_image_id") != parent.image_id
                or evidence.get("inference_image_id") != inference.image_id
                or any(
                    type(evidence.get(name)) is not str
                    or re.fullmatch(r"sha256:[0-9a-f]{64}", evidence[name]) is None
                    for name in ("overlay_tree_digest", "overlay_archive_digest")
                )
                or re.fullmatch(r"operation-[0-9a-f]{64}", evidence["prep_operation"])
                is None
            ):
                raise ValueError("admitted overlay identity changed")
            cache_root = provider.image_resolver.cache_root
            directory = inspect_staged_bundle_material(cache_root, selected)
            manifest, source, wheels, lock, license_text = load_pinned_bundle_directory(
                directory
            )
            verify_bundle_parent_environment(manifest, parent)
            if bundle_ref(manifest, source, wheels, lock, license_text) != selected:
                raise ValueError("staged bundle identity changed")
            manifest_raw = (directory / "bundle.json").read_bytes()
            prep = provider.ledger.root / evidence["prep_operation"] / "snapshot"
            _receipt_snapshot(prep / "overlay.json", receipt, "prep_receipt")
            _snapshot(
                prep / "overlay.tar",
                limit=128 * 1024**2,
                digest=evidence["overlay_archive_digest"],
                label="prep_archive",
            )
            target = cache_root / "overlays"
            for identity in (
                selected.bundle_digest,
                parent.image_id,
                evidence["overlay_archive_digest"],
                evidence["overlay_tree_digest"],
            ):
                target = target / identity[7:]
            if target.is_symlink() or not target.is_dir():
                raise ValueError("cached overlay unavailable")
            _verified_overlay_tree(target, receipt)
            image_record = {
                "parent_image_id": parent.image_id,
                "bundle_digest": selected.bundle_digest,
                "overlay_tree_digest": evidence["overlay_tree_digest"],
                "overlay_archive_digest": evidence["overlay_archive_digest"],
            }
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise RetentionUnavailable("source_overlay_unavailable") from exc
        if inference != provider.inference_image:
            # the migrated bundle task's admitted inference image, checked on this host before any grade
            _verify_admitted_image(provider, inference)
    else:
        try:
            image = provider._resolved_image(provider._requests[submission_id])
        except (FileNotFoundError, ValueError) as exc:
            raise RetentionUnavailable("source_image_unavailable") from exc
        if (
            admitted_binding is not None
            and provider._image_binding(image) != admitted_binding
        ) or any(
            evidence.get(field) != value
            for field, value in (
                ("image_id", image.image_id),
                ("parent_image_id", image.parent.image_id),
                ("inference_image_id", provider.inference_image.image_id),
                ("context_digest", image.provisioned.context_digest),
                ("bundle_digest", image.provisioned.bundle.bundle_digest),
            )
        ):
            raise RetentionUnavailable("admitted_image_changed")
        context = image.provisioned.context
        try:
            if context.is_symlink() or not context.is_dir():
                raise ValueError("context unavailable")
            if _context_digest(context) != image.provisioned.context_digest:
                raise ValueError("context changed")
            manifest_raw = (context / "bundle.json").read_bytes()
            manifest = json.loads(manifest_raw)
            source, wheels, lock, license_text = load_cached_bundle_material(
                context, manifest
            )
            if (
                bundle_ref(manifest, source, wheels, lock, license_text)
                != image.provisioned.bundle
                or image.provisioned.bundle.to_dict()
                != recipe.to_dict()["source"]["bundle_ref"]
            ):
                raise ValueError("bundle ref changed")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise RetentionUnavailable("source_context_unavailable") from exc
        image_record = {
            "image_id": image.image_id,
            "parent_image_id": image.parent.image_id,
            "context_digest": image.provisioned.context_digest,
        }

    root = provider.ledger.root
    if any(
        re.fullmatch(r"operation-[0-9a-f]{64}", evidence[name]) is None
        for name in ("build_operation", "inference_operation")
    ):
        raise RetentionUnavailable("worker_operation_invalid")
    build = root / evidence["build_operation"] / "snapshot"
    inference = root / evidence["inference_operation"] / "snapshot"
    state = _snapshot(
        build / "state.npz",
        limit=_served_custody_limit(
            recipe.to_dict()["challenge"]["id"],
            recipe.to_dict()["challenge"]["version"],
        ),
        digest=task.terminal_receipt.state_digest,
        label="state_snapshot",
    )
    predictions = _snapshot(
        inference / "predictions.json",
        limit=16 * 1024**2,
        digest=task.terminal_receipt.predictions_digest,
        label="prediction_snapshot",
    )
    build_receipt = _receipt_snapshot(
        build / "receipt.json", evidence["build_receipt"], "build_receipt"
    )
    inference_receipt = _receipt_snapshot(
        inference / "receipt.json",
        evidence["inference_receipt"],
        "inference_receipt",
    )
    timed_receipt = None
    if "timed_receipt" in evidence:
        # The batched cold query kept only for timing, retained as an original.
        if (
            type(evidence.get("timed_operation")) is not str
            or re.fullmatch(r"operation-[0-9a-f]{64}", evidence["timed_operation"])
            is None
        ):
            raise RetentionUnavailable("timed_operation_invalid")
        timed_receipt = _receipt_snapshot(
            root / evidence["timed_operation"] / "snapshot" / "receipt.json",
            evidence["timed_receipt"],
            "timed_receipt",
        )
        # The timed run's own outputs, for the producer's agreement check.
        timed_predictions = _snapshot(
            root / evidence["timed_operation"] / "snapshot" / "predictions.json",
            limit=16 * 1024**2,
            digest=evidence["timed_receipt"].get("predictions_digest"),
            label="timed_prediction_snapshot",
        )
    material = adapter.discovery._material
    train = material["train"]
    if _sha(train) != recipe.to_dict()["challenge"]["train_digest"]:
        raise RetentionUnavailable("public_train_changed")
    from carbon.battery import challenge as battery_challenge

    battery = adapter.discovery.info.challenge_key == battery_challenge.CHALLENGE
    if battery and _sha(train) != "sha256:" + battery_challenge.TRAIN_V1_SHA256:
        raise RetentionUnavailable("public_battery_train_changed")
    train_name = "train-v1.jsonl.gz" if battery else "train.npz"
    train_codec = "raw_bytes" if battery else "numeric_npz"
    public_scope = (
        "PUBLIC_BATTERY_DEVELOPMENT_ONLY"
        if battery
        else material["disclosure"]["scope"]
    )
    if "practice_inputs" not in material or "practice_reference" not in material:
        raise RetentionUnavailable("public_input_target_unavailable")
    from carbon.development_session.construction_recipe import _pack_inputs_npz

    inputs = _pack_inputs_npz(material["practice_inputs"])
    fixture = _fixture_tensors(material)
    if evidence["inference_receipt"]["inputs_digest"] != _sha(inputs):
        raise RetentionUnavailable("practice_inputs_changed")

    # A catalog submission keeps the miner's own recipe beside the bundle it
    # ran as (Validator): its identity, re-expanded here to the exact bundle.
    catalog = adapter.ledger.catalog_submission(adapter.contract_digest, submission_id)
    if catalog is not None:
        from carbon.backbone_catalog.served import check_reexpansion

        try:
            check_reexpansion(catalog, recipe.digest, recipe.to_dict())
        except ValueError:
            raise RetentionUnavailable("catalog_reexpansion_differs") from None
    artifacts = {
        "recipe.json": recipe.canonical_bytes,
        **({} if catalog is None else {"catalog-submission.json": catalog}),
        train_name: train,
        "fixture.npz": fixture,
        "inputs.npz": inputs,
        "state.npz": state,
        "predictions.json": predictions,
        "source.tar.gz": source,
        "environment.json": manifest_raw,
        "image.json": _json(image_record),
        "build-receipt.json": build_receipt,
        "inference-receipt.json": inference_receipt,
        "task-receipt.json": canonical_bytes(task.terminal_receipt),
        **(
            {}
            if timed_receipt is None
            else {
                "timed-query-receipt.json": timed_receipt,
                "timed-query-predictions.json": timed_predictions,
            }
        ),
        "lineage.json": _json(
            {
                "schema": "carbon.lean-recipe-bank-lineage.v1",
                "scope": public_scope,
                "task_id": submission_id,
                "recipe_digest": recipe.digest,
                "state_digest": task.terminal_receipt.state_digest,
                "prediction_digest": task.terminal_receipt.predictions_digest,
                "build_operation": evidence["build_operation"],
                "inference_operation": evidence["inference_operation"],
                "official_eligible": False,
            }
        ),
    }
    roles = {
        "recipe": ("recipe.json", "json"),
        "train": (train_name, train_codec),
        "fixture": ("fixture.npz", "numeric_npz"),
        "inputs": ("inputs.npz", "numeric_npz"),
        "state": ("state.npz", "bundle_graph_npz"),
        "predictions": ("predictions.json", "json"),
        "source": ("source.tar.gz", "raw_bytes"),
        "environment": ("environment.json", "raw_bytes"),
        "image": ("image.json", "json"),
        "build_receipt": ("build-receipt.json", "json"),
    }
    if evidence["build_receipt"].get("schema") == "carbon.development.bundle-build.v2":
        from carbon.development_session.bundle_construction_worker import (
            BundleBuildResult,
            BundleInferenceResult,
            compare_build_inference_predictions,
        )

        native = _snapshot(
            build / "native-predictions.json",
            limit=16 * 1024**2,
            digest=evidence["build_receipt"]["native_predictions_digest"],
            label="native_prediction_snapshot",
        )
        example_path = root / evidence["build_operation"] / "input" / "example.npz"
        if example_path.exists() or example_path.is_symlink():
            example = _snapshot(
                example_path,
                limit=16 * 1024**2,
                digest=evidence["build_receipt"]["example_digest"],
                label="build_example_snapshot",
            )
        else:
            # Legacy local runners retain only the output snapshot. Their
            # trusted example may stand in only at the exact worker receipt
            # digest; a distinct or changed probe remains unavailable.
            from carbon.development_session.construction_recipe import _pack_inputs_npz

            example = _pack_inputs_npz(material["example"])
            if _sha(example) != evidence["build_receipt"]["example_digest"]:
                raise RetentionUnavailable("build_example_snapshot_unavailable")
        artifacts["native-predictions.json"] = native
        artifacts["example.npz"] = example
        roles["native_predictions"] = ("native-predictions.json", "json")
        try:
            comparison = compare_build_inference_predictions(
                BundleBuildResult(
                    recipe.digest,
                    task.terminal_receipt.state_digest,
                    build / "state.npz",
                    evidence["build_operation"],
                    evidence["build_receipt"],
                ),
                BundleInferenceResult(
                    recipe.digest,
                    task.terminal_receipt.state_digest,
                    task.terminal_receipt.predictions_digest,
                    json.loads(predictions),
                    evidence["inference_operation"],
                    evidence["inference_receipt"],
                ),
                expected_output_dtype=output_dtype(material["interface_document"]),
            )
        except (ValueError, TypeError, KeyError) as exc:
            raise RetentionUnavailable("native_comparison_unavailable") from exc
        if comparison is None or (
            "prediction_comparison" in evidence
            and evidence["prediction_comparison"] != comparison
        ):
            raise RetentionUnavailable("native_comparison_changed")
        artifacts["prediction-comparison.json"] = _json(comparison)
    # Measured v2 is kept verbatim, never relabeled as the bank's v1 role.
    if (
        evidence["inference_receipt"]["schema"]
        == "carbon.development.bundle-inference.v1"
    ):
        roles["inference_receipt"] = ("inference-receipt.json", "json")
    role_manifest = {
        "schema": "carbon.scorelab.public-model-artifact-roles.v2",
        "scope": "PUBLIC_DEVELOPMENT_BUNDLE_MODEL",
        "source_schema": "carbon.development.bundle-graph-state.v1",
        "roles": {
            role: {"file": name, "codec": codec}
            for role, (name, codec) in sorted(roles.items())
        },
        "retained_files": {
            name: _sha(raw) for name, raw in sorted(_kept_files(artifacts).items())
        },
        "physics_contract": material.get("physics_contract"),
    }

    # Workbench imports occur only after a trusted operator invokes retention.
    from scripts.dev.score_lab.public_unbound_custody import prepare_custody_v5
    from scripts.dev.score_lab.public_unbound_entry import create_entry_v5

    base = _owner_directory(artifact_directory, "artifact_directory")
    entries = _owner_directory(entry_directory, "entry_directory")
    task_root = base / submission_id
    task_root.mkdir(mode=0o700, exist_ok=True)
    _owner_directory(task_root, "task_artifacts")
    # stored once on disk: the operation outputs it retains are hard links to them (owner rule #13)
    sources = _operation_sources(provider, evidence)
    try:
        _write_retained(task_root, artifacts, sources)
        manifest_path = base / (submission_id + ".roles.json")
        write_once(manifest_path, _json(role_manifest))
        custody = prepare_custody_v5(task_root, manifest_path)
        custody_path = base / (submission_id + ".custody.json")
        write_once(custody_path, _json(custody))
        saved = create_entry_v5(task_root, manifest_path, custody_path, entries)
    except (OSError, ValueError) as exc:
        raise RetentionUnavailable("operator_bank_custody_unavailable") from exc
    result = {
        "status": saved["status"],
        "entry_id": saved["entry"]["entry_id"],
        "entry_path": entries / saved["path"],
        "artifact_path": task_root,
        "score_state": saved["entry"]["score_state"],
        "official_eligible": False,
    }
    return provider, task, result, artifacts, evidence


def retain_served_result(
    adapter,
    submission_id: str,
    *,
    artifact_directory: Path,
    entry_directory: Path,
    pool_store=None,
) -> dict:
    """Create one pending bank entry from trusted, already-successful task bytes.

    Directory arguments are selected by the operator, never from a submitted
    recipe or signed client request. Original files and manifests are create-only;
    an identical retry returns the existing entry. The bundle and graph source
    variants use the same create-only v5 bank; missing graph roles fail closed.
    """
    _served_source_checked(adapter)  # a grade starts here (V2, 18 Nov 2026)
    provider, task, result, artifacts, evidence = _retain_served_artifacts(
        adapter,
        submission_id,
        artifact_directory=artifact_directory,
        entry_directory=entry_directory,
    )
    bound = _retain_private_pack_binding(adapter, provider, submission_id, task, result)
    bound = _grade_selected_pack(
        adapter,
        submission_id,
        bound,
        artifacts,
        evidence,
        pool_store=pool_store,
        artifact_directory=artifact_directory,
        entry_directory=entry_directory,
    )
    return _retain_public_synthetic_measurement(
        bound, artifacts, submission_id, evidence
    )


def retain_served_bundle_result(
    adapter,
    submission_id: str,
    *,
    artifact_directory: Path,
    entry_directory: Path,
    pool_store=None,
) -> dict:
    """Compatibility name for the original bundle-only operator call site."""
    return retain_served_result(
        adapter,
        submission_id,
        artifact_directory=artifact_directory,
        entry_directory=entry_directory,
        pool_store=pool_store,
    )


@dataclass(frozen=True)
class _Regrade:
    """The incumbent's identity for one regrade, copied from its own retained task."""

    owner: str
    recipe: object
    origin_task_id: str
    origin_entry_id: str
    #: A BankPromotion: the regraded evidence is recorded under the origin task's own
    #: submission id on the new evaluation key, so KOTH finds it for the incumbent.
    promotion: object = None
    #: Also compute the exam-total standard error (case bootstrap) into a sidecar.
    exam_se: bool = False
    #: The COUNTED grade of a miner's own submission on a sealed/pool pack (GPU_REBUILD_RULINGS
    #: section 11): the state runs over the pack's canonical bank like a regrade, but the exam-cap
    #: slot is a GRADED one taken for the origin submission (its signed block), and the Ladder,
    #: the pool admission and KOTH are filed under the origin submission id.
    counted: bool = False
    #: ``repeat(submission_id)``: a second, independent grade of the same state for the crown decision
    #: (OWNER-CROWN-GRADE-REPEAT-01); None gives none, so no crown moves.
    repeat: object = None
    #: The image every inference step of this regrade runs on (`_regrade_inference_image`): the receiver's own, or a
    #: sitting king's retained parent (route (a)). None = the provider's inference image.
    inference_image: object = None
    #: The pool submission id the regraded evidence is filed under, when it is not the origin task's own: a king's
    #: rebuild (route (b)) is filed under its DERIVED row (`king_rebuild_id`), never under the host task.
    file_as: object = None
    #: The digest of the inference that made the retained graded bytes (`_graded_inference_digest`); None unrecorded.
    graded_inference_sha256: object = None


def _vmap64_served(material):
    """Whether the served version is a vmap-64 one (`direct_graph_construction_worker.VMAP64_INFERENCE_VERSIONS`)."""
    from carbon.development_session.direct_graph_construction_worker import (
        VMAP64_INFERENCE_VERSIONS,
    )

    try:
        kit = material["construction_kit"]
        return (kit["id"], kit["version"]) in VMAP64_INFERENCE_VERSIONS
    except (KeyError, TypeError):
        return False


def _case_procs_served(material):
    """Whether the served version grades with per-case processes (`direct_graph_construction_worker.
    CASE_PROCS_INFERENCE_VERSIONS`)."""
    from carbon.development_session.direct_graph_construction_worker import (
        CASE_PROCS_INFERENCE_VERSIONS,
    )

    try:
        kit = material["construction_kit"]
        return (kit["id"], kit["version"]) in CASE_PROCS_INFERENCE_VERSIONS
    except (KeyError, TypeError):
        return False


def _ran_program_digest(ledger, operation):
    """The ``sha256:`` digest of the program text an op ran: its intent's request source digest, or None when the op
    wrote no readable intent (a test runner)."""
    try:
        path = ledger.root / operation / "intent.json"
        if path.is_symlink() or path.stat().st_size > 65536:
            return None
        source = json.loads(path.read_bytes())["request"]["source"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    if type(source) is not str or re.fullmatch(r"sha256:[0-9a-f]{64}", source) is None:
        return None
    return source


def _inference_image_of(provider, regrade, submission_id=None):
    """The image an evaluation step infers on: the regrade's chosen image, else (a grade with no regrade, of the task
    ``submission_id``) the ADMITTED inference image of a task built under an earlier door of the declared migration
    chain (`_task_admitted_images`, checked on the host at retention), else the provider's.
    """
    chosen = None if regrade is None else getattr(regrade, "inference_image", None)
    if chosen is None and regrade is None and submission_id is not None:
        admitted = _task_admitted_images(provider, submission_id)
        chosen = None if admitted is None else admitted[1]
    return provider.inference_image if chosen is None else chosen


def _record_regraded_evidence(regrade, bind_inputs, pin=None):
    """Record the regrade's evaluation for the incumbent's submission id (new key).

    ``promotion`` is a BankPromotion with its own registered pin, or a bare PoolStore, which
    gets the pin this evaluation registered in owner custody (the operator's own).
    """
    from carbon.battery.pool_store import PoolStore, StateError
    from carbon.challenge_validator.bank_promotion import BankPromotion

    promotion = regrade.promotion
    if type(promotion) is PoolStore:
        promotion = BankPromotion(promotion, registered_source_receipt_sha256=pin)
    try:
        return promotion.retain_private(
            regrade.file_as or regrade.origin_task_id, **bind_inputs
        )
    except StateError as refused:
        raise RetentionUnavailable("regrade_record_" + refused.code) from refused


#: The receiver configuration's ``king_retained_parents`` (`install_king_retained_parents`): image id -> the
#: WorkerImageIdentity of an image a sitting king was built on before this receiver's parent moved. Empty: none.
KING_RETAINED_PARENTS = {}


def install_king_retained_parents(identities):
    """Set `KING_RETAINED_PARENTS` from loaded identities (the receiver does this at start; the list may be empty)."""
    KING_RETAINED_PARENTS.clear()
    KING_RETAINED_PARENTS.update(
        {identity.image_id: identity for identity in identities}
    )


#: The receiver configuration's ``graded_inference_image`` (`install_graded_inference_image`): the WorkerImageIdentity
#: every regrade / counted GRAPH inference runs on (Lead + Validator 17 Nov), or None: the regrade chooses as before.
GRADED_INFERENCE_IMAGE = None
#: The retained file (custody role ``inference_image``) of a graph regrade graded on another image than its build.
GRADED_INFERENCE_IMAGE_FILE = "inference-image.json"


def install_graded_inference_image(identity):
    """Set `GRADED_INFERENCE_IMAGE` (the receiver does this at start; None when it configures none)."""
    global GRADED_INFERENCE_IMAGE
    GRADED_INFERENCE_IMAGE = identity


def _docker_image_id(image_id):
    """The local image store's own ``.Id`` for ``image_id`` when it answers to that id DIRECTLY (never through a
    recorded alias), else None. Read-only."""
    from carbon.reconstruction.worker.docker_runtime import DockerCLI, inspect_image

    try:
        document, by_alias = inspect_image(DockerCLI(), image_id)
    except Exception:  # noqa: BLE001 - absent or unreadable: no such image here
        return None
    if by_alias or type(document) is not dict:
        return None
    found = document.get("Id")
    return found if type(found) is str else None


def _parents(kind, files, provider, recipe, *, unserved=None):
    """``(retained parent, current parent)``: the image the retained model was built on (a graph: inferred on) and the
    one this receiver serves for it now, from the retained image.json; reads only, runs nothing.
    """
    from carbon.development_session.library_bundles import LibraryBundleRef

    try:
        if kind == "graph":
            return (
                json.loads(files["image.json"])["image_id"],
                provider.inference_image.image_id,
            )
        retained = json.loads(files["image.json"])["parent_image_id"]
        bundle = LibraryBundleRef.from_dict(recipe.to_dict()["source"]["bundle_ref"])
        try:
            current = _construction_parent(provider, bundle).image_id
        except ValueError:
            # the provider names no parent for this (parsed) bundle (`DirectParentRefused`, a ValueError; caught by
            # its base so the grade's import closure does not grow): this receiver serves none for it any more.
            # ``unserved`` names it apart for the king's upkeep (a moved parent, audit #2a); a regrade keeps its
            # refusal unchanged
            raise RetentionUnavailable(
                unserved or "regrade_construction_parent_unavailable"
            ) from None
        return retained, current
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        if isinstance(error, RetentionUnavailable):
            raise
        raise RetentionUnavailable("regrade_construction_parent_unavailable") from None


#: `_parents`: the current receiver serves no construction parent for the retained bundle.
PARENT_UNSERVED = "regrade_construction_parent_unserved"


#: Route (b) (Carbon Validator 5 Nov 10:53 + 10:57): a king who predates this receiver's judge image is REBUILT from his
#: admitted recipe on it, at the official seed, host-owned and uncounted, retained under a DERIVED pool id with this
#: prefix (never an ``rtsk_`` task: never a challenger, never crowned, counted, charged or a board row of its own).
KING_REBUILD_PREFIX = "krb_"
KING_REBUILD_SEED = 0
#: The derived build's refusal that is a CAPABILITY GAP (the recipe cannot build on the current image), not
#: infrastructure: the king's contention stops and the owner decides keep / vacate (ruling (5)).
KING_REBUILD_GAP = "rebuild_task_refused"


def king_rebuild_id(king, judge_image, evaluation_key):
    """The deterministic derived pool id of the king's rebuild for (judge image, evaluation key)."""
    raw = f"KING_REBUILD\0{king}\0{judge_image}\0{evaluation_key}".encode()
    return KING_REBUILD_PREFIX + hashlib.sha256(raw).hexdigest()


def king_parent_moved(
    adapter, pool_store, entry_id, *, artifact_directory, entry_directory
):
    """Whether the SITTING king's retained model was built on an image this receiver no longer serves for it (its
    retained image.json vs the current parent), read BEFORE any inference, so a king who must be rebuilt never spends
    a regrade to be refused. Reads only.

    The current parent is read from the HOST-OWNED provider (the one his rebuild runs on), never his own hotkey's: a
    king whose hotkey left the chain has no provider here, which raised every tick (audit #6). A parent this receiver no
    longer serves for his bundle is a moved parent (audit #2a): his rebuild then finds the gap at admission and files
    it, instead of an upkeep retried forever."""
    from carbon.challenge_validator.crown_common import HOST_OWNER

    base = _owner_directory(artifact_directory, "artifact_directory")
    entries = _owner_directory(entry_directory, "entry_directory")
    _entry, _origin, _owner, _manifest, files, recipe = _regrade_origin(
        adapter,
        base,
        entries,
        entry_id,
        incumbent=_regrade_incumbent(pool_store),
        rebuild=True,  # the king's REBUILD's parent check
    )
    kind = recipe.to_dict()["source"]["kind"]
    host = adapter._provider(HOST_OWNER)
    try:
        retained, current = _parents(
            kind, files, host, recipe, unserved=PARENT_UNSERVED
        )
    except RetentionUnavailable as unavailable:
        if unavailable.code == PARENT_UNSERVED:
            return True
        raise
    if retained != current and _retained_admitted_images(kind, files, host) is not None:
        # a king BUILT under an EARLIER door of the declared migration chain is regraded with his admitted images
        # (`_regrade_inference_image`: the same program as before the switch), never rebuilt on the current one
        return False
    return retained != current


def rebuild_king(
    adapter,
    pool_store,
    *,
    king,
    evaluation_key,
    king_entry,
    artifact_directory,
    entry_directory,
    runner=None,
):
    """ROUTE (b): rebuild the sitting ``king`` from his ADMITTED recipe on this receiver's judge image and file the
    grade as his evaluation on ``evaluation_key`` (the challengers' key), exactly as a challenger's entry is built and
    graded (Carbon Validator 5 Nov 10:53 terms (1)-(6) and 10:57 form):

    1. build: `_derived_build` of the king's own admitted recipe at the official seed 0, as a HOST-OWNED derived task
       (`crown_common.HOST_OWNER`: no miner ledger, no exam-cap slot, no fee, no Ladder), on the current
       construction parent; a graph king's source is his retained envelope;
    2. retain: the derived task's artifacts into the create-only bank (`_retain_served_artifacts`);
    3. the DERIVED pool row ``king_rebuild_id(...)``: the king's hotkey, his admitted recipe digest and challenge
       binding, the rebuilt state, RECONSTRUCTED; the king's own models row and old evaluations are never touched;
    4. grade: the UNCOUNTED regrade of that entry on the active pack (unchanged leg minimums), filed under the derived
       row, so `record_private_evaluation` / `_private_model` run unchanged;
    5. link: the write-once ``king_rebuild.v1`` (king -> derived for this key), through which contention resolves the
       king's evaluation; his submission id stays the crown, board and contention identity.

    The recipe and, for a graph king, its source envelope are his own sha-checked RETAINED files (``king_entry``: his
    origin bank entry, read by `_regrade_origin`), the recipe's digest equal to his ADMITTED recipe digest (so it is
    his admitted recipe, by content identity). The origin task's provider is never read: a king admitted under an
    earlier contract or pack is not in its in-memory requests (Deploy 5 Nov: ``king_upkeep_failed`` with a bare
    KeyError on the king's task id).

    Returns the regrade's result. A build the image refuses raises `RetentionUnavailable` with `KING_REBUILD_GAP`;
    any other failure raises its own typed code (infrastructure: retried by the caller).
    """
    _served_source_checked(adapter)  # a grade starts here (V2, 18 Nov 2026)
    from carbon.challenge_validator import crown_common

    incumbent = (pool_store.incumbent() or {}).get("model_id")
    if incumbent != king:
        raise RetentionUnavailable("king_rebuild_not_the_sitting_king")
    linked = filed_king_rebuild(pool_store, king, evaluation_key)
    if linked is not None:
        # IDEMPOTENT (Deploy 5 Nov Run A): his rebuild on this key is already filed and linked, so it is REUSED, never
        # rebuilt: a second build and regrade would re-enter the same evaluation directory (regrade_id = rebuilt task +
        # pack), whose write-once pack binding holds the campaign of the first run (a migration moves it).
        return linked
    admitted = pool_store.submission(king)
    hotkey = admitted["hotkey"]
    binding = admitted["binding"]
    recipe_digest = binding.get("recipe_digest")
    source = retained_king_source(
        adapter,
        pool_store,
        king,
        king_entry,
        artifact_directory=artifact_directory,
        entry_directory=entry_directory,
    )
    host_owner = crown_common.HOST_OWNER
    task_id = _derived_build(
        adapter,
        king,
        KING_REBUILD_SEED,
        rebuild=f"KING_REBUILD\0{king}\0{evaluation_key}",
        host_owner=host_owner,
        **source,
    )
    judge_image = adapter._provider(host_owner).inference_image.image_id
    derived = king_rebuild_id(king, judge_image, evaluation_key)
    with adapter.deriving(task_id, host_owner):
        _provider, _task, result, artifacts, _evidence = _retain_served_artifacts(
            adapter,
            task_id,
            artifact_directory=artifact_directory,
            entry_directory=entry_directory,
        )
        entry = json.loads(
            _private_measurement_bytes(Path(result["entry_path"]), 1024**2)
        )
        if entry.get("recipe_digest") != recipe_digest:
            raise RetentionUnavailable("king_rebuild_recipe_differs")
        _admit_king_rebuild(
            pool_store, derived, admitted, artifacts, task_id, judge_image, entry
        )
        graded = regrade_retained_entry(
            adapter,
            result["entry_id"],
            artifact_directory=artifact_directory,
            entry_directory=entry_directory,
            runner=runner,
            promotion=pool_store,
            file_as=derived,
        )
    if graded.get("private_evaluation_state") == "BOUND_DEVELOPMENT_ONLY":
        pool_store.record_king_rebuild(
            king,
            derived,
            judge_image=judge_image,
            evaluation_key=evaluation_key,
            recipe_digest=recipe_digest,
            hotkey=hotkey,
        )
    return {**graded, "king_rebuild_id": derived, "king_rebuild_task": task_id}


def filed_king_rebuild(pool_store, king, evaluation_key):
    """The king's FILED rebuild on ``evaluation_key``, or None: his ``king_rebuild.v1`` link and the derived row's own
    filed evaluation on that key, shaped as `rebuild_king`'s result with ``reused`` True. A link whose derived row has
    no evaluation on the key raises (the link is only filed once that grade bound: never silently rebuilt over).
    """
    link = getattr(pool_store, "king_rebuild_of", lambda *a: None)(king, evaluation_key)
    if link is None:
        return None
    derived = link["derived_submission_id"]
    filed = [
        body
        for body in pool_store.private_evaluation_bodies()
        if body.get("submission_id") == derived
        and body.get("evaluation_key") == evaluation_key
    ]
    if not filed:
        raise RetentionUnavailable("king_rebuild_link_without_evaluation")
    return {
        "private_evaluation_state": "BOUND_DEVELOPMENT_ONLY",
        "evaluation_key": evaluation_key,
        "king_rebuild_id": derived,
        "reused": True,
    }


def retained_origin_source(
    adapter,
    pool_store,
    origin,
    entry_id,
    *,
    artifact_directory,
    entry_directory,
    codes="rebuild",
):
    """``{"recipe", "graph_source"}`` to BUILD ``origin`` (a king or a challenger) from custody: its own sha-checked
    retained recipe (its digest equal to its ADMITTED recipe digest in the pool) and, for a graph, its retained source
    envelope, read through its bank entry ``entry_id`` under its admitted owner (`_regrade_origin` ``admitted``). For a
    task admitted under an earlier contract or pack, whose owner and request the current contract and provider do not
    hold (Deploy 5 Nov: the king's KeyError; the winning challenger's average, rebuild_origin_unavailable).
    """
    base = _owner_directory(artifact_directory, "artifact_directory")
    entries = _owner_directory(entry_directory, "entry_directory")
    _entry, found, _owner, _manifest, files, recipe = _regrade_origin(
        adapter,
        base,
        entries,
        entry_id,
        incumbent=origin,
        admitted=True,
        rebuild=True,  # BUILDS the origin from its retained recipe
    )
    if found != origin:
        raise RetentionUnavailable(codes + "_origin_differs")
    if recipe.digest != pool_store.submission(origin)["binding"].get("recipe_digest"):
        raise RetentionUnavailable(codes + "_recipe_differs")
    graph_source = None
    if recipe.to_dict()["source"]["kind"] == "graph":
        graph_source = files.get("source-envelope.json")
        if type(graph_source) is not bytes:
            raise RetentionUnavailable("rebuild_graph_source_unavailable")
    return {"recipe": recipe, "graph_source": graph_source}


def retained_king_source(
    adapter, pool_store, king, entry_id, *, artifact_directory, entry_directory
):
    """`retained_origin_source` for the sitting ``king`` (`rebuild_king`, his re-measure): its codes name the king."""
    return retained_origin_source(
        adapter,
        pool_store,
        king,
        entry_id,
        artifact_directory=artifact_directory,
        entry_directory=entry_directory,
        codes="king_rebuild",
    )


def _admit_king_rebuild(
    pool_store, derived, admitted, artifacts, task_id, judge_image, entry=None
):
    """The derived pool row of a king's rebuild, once: his hotkey, request and ADMITTED recipe digest (what
    `record_king_rebuild` checks against his admission), the rebuilt state, RECONSTRUCTED. Its construction binding is
    the REBUILT task's own (Validator-2 5 Nov 13:05 ruling on audit #7): the challenge id and version of ``entry``, the
    rebuilt task's bank entry, so `_private_model` binds a king carried across a Challenge version (every live king
    was, on route D), whose admission still names the old one. Without ``entry`` the admission's binding is kept. A
    replay keeps the first rows (admit / retain_model are first-wins).
    """
    from carbon.battery.pool_store import StateError

    challenge, binding = admitted["challenge"], admitted["binding"]
    if entry is not None:
        challenge = entry["challenge"]
        binding = {
            **binding,
            "challenge": {
                "id": entry["challenge"],
                "version": entry["challenge_version"],
            },
        }
    try:
        pool_store.submission(derived)
    except StateError as missing:
        if missing.code != "unknown_submission":
            raise
        pool_store.admit(
            derived,
            request_digest=admitted["request_digest"],
            hotkey=admitted["hotkey"],
            challenge=challenge,
            strategy=admitted["strategy"],
            binding=binding,
        )
    pool_store.retain_model(
        derived,
        recipe_digest=admitted["binding"].get("recipe_digest"),
        seed=KING_REBUILD_SEED,
        state=artifacts["state.npz"],
        reconstruction={
            "scope": "KING_REBUILD_ON_JUDGE_IMAGE",
            "seed": KING_REBUILD_SEED,
            "king_submission_id": admitted["submission_id"],
            "derived_task_id": task_id,
            "judge_image": judge_image,
        },
    )
    pool_store.mark(derived, "RECONSTRUCTED")


def _regrade_inference_image(kind, files, provider, recipe, origin, incumbent):
    """The image a regrade infers on. The retained model was built on the parent its retention recorded; a regrade runs
    only while this receiver serves that runtime on the same parent image (Validator, OWNER-BACKBONE-CATALOG-01). A graph
    runs on the receiver's inference image itself, which must be the retained one.

    KING-ONLY FALLBACK (Validator 5 Nov, route (a)): when the parent moved since the SITTING king was built (every king
    predates the door's current image), his regrade infers on HIS OWN retained parent, iff (1) the receiver configures
    that image's identity (`KING_RETAINED_PARENTS`, from ``king_retained_parents``), (2) the local image store answers to
    that id directly with exactly that ``.Id``, and (3) this receiver infers on its construction parent (a separate
    inference image says nothing about the image the king was inferred on). Journal ``king_regrade_on_retained_parent``.
    Anything else, and any other task, refuses ``regrade_construction_parent_differs`` as before (the reason journaled).

    CONFIGURED GRADED INFERENCE IMAGE (Lead + Validator 17 Nov, ``graded_inference_image``): after a declared door
    migration moved the worker images, builds may stay on the new image but the GRADED inference runs on the image the
    sealed pack's leg minimums are pinned to. While configured, every graph regrade infers on it, iff the local image
    store answers to that id directly with exactly that ``.Id`` (else ``graded_inference_image_not_in_the_image_store``);
    a bundle regrade refuses ``graded_inference_image_graph_only`` (never silently graded elsewhere). Journaled.
    """
    configured = GRADED_INFERENCE_IMAGE
    if configured is not None and kind != "graph":
        raise RetentionUnavailable("graded_inference_image_graph_only")
    retained_parent, current_parent = _parents(kind, files, provider, recipe)
    # only a model built on this receiver's image or on the configured one itself (a sitting king retained before the
    # migration): any other retained image keeps the rules below unchanged
    if configured is not None and retained_parent in (
        current_parent,
        configured.image_id,
    ):
        from carbon.challenge_validator import koth_journal

        if _docker_image_id(configured.image_id) != configured.image_id:
            koth_journal.note(
                "graded_inference_image_refused",
                origin=origin,
                kind=kind,
                reason="graded_inference_image_not_in_the_image_store",
            )
            raise RetentionUnavailable("graded_inference_image_not_in_the_image_store")
        koth_journal.note(
            "graded_on_configured_inference_image",
            origin=origin,
            kind=kind,
            retained_image=retained_parent,
            receiver_image=current_parent,
            graded_image=configured.image_id,
        )
        return configured
    if retained_parent == current_parent:
        return provider.inference_image
    # A model BUILT under an EARLIER door of the declared migration chain (Lead's pick B + Validator-2, 17 Nov), read
    # from its own sha-checked retained image record (every caller: the counted grade, the operator and uncounted
    # regrades, the king's upkeep, crown repeats, rebuild evidence): its admitted images, checked on this host.
    admitted = _retained_admitted_images(kind, files, provider)
    if admitted is not None and admitted[0].image_id == retained_parent:
        return _verify_admitted_image(provider, admitted[1])
    if incumbent is None or origin != incumbent:
        raise RetentionUnavailable("regrade_construction_parent_differs")
    from carbon.challenge_validator import koth_journal

    identity = KING_RETAINED_PARENTS.get(retained_parent)
    if identity is None:
        reason = "retained_parent_not_configured"
    elif kind != "graph" and provider.inference_image.image_id != current_parent:
        reason = "separate_inference_image"
    elif _docker_image_id(retained_parent) != retained_parent:
        reason = "retained_parent_not_in_the_image_store"
    else:
        koth_journal.note(
            "king_regrade_on_retained_parent",
            incumbent=origin,
            kind=kind,
            retained_parent=retained_parent,
            current_parent=current_parent,
        )
        return identity
    koth_journal.note(
        "king_regrade_parent_refused", incumbent=origin, kind=kind, reason=reason
    )
    raise RetentionUnavailable("regrade_construction_parent_differs")


def _regrade_incumbent(promotion):
    """The sitting king's model id in the pool store a plain regrade records into (a BankPromotion or a PoolStore),
    or None: only he may be regraded under the contract his task was admitted under."""
    store = getattr(promotion, "store", promotion)
    reader = getattr(store, "incumbent", None)
    if reader is None:
        return None
    row = reader()
    return None if row is None else row.get("model_id")


def _regrade_origin(
    adapter,
    base,
    entries,
    entry_id,
    *,
    incumbent=None,
    admitted=False,
    rebuild=False,
):
    """The retained task behind one bank entry, with its owner from the receiver's ledger.

    The owner is the one the ledger records under the CURRENT contract, else the one it records under the contract the
    task was ADMITTED under (`AttemptLedger.admitted_owner`: one contract and one owner, else None), when the pack has
    changed since (Deploy 5 Nov 06:15: every king predates its door's current pack, so his regrade on the current pack
    refused ``regrade_owner_unavailable``). Over-broad rules audit S7 L3 225: that fallback is the ledger's own record of
    who admitted the task, so it now holds for every origin, not only the king and averaged rebuilds (``incumbent`` and
    ``admitted`` are kept for their callers).

    ``rebuild``: the caller BUILDS the origin again from its retained recipe; only then must a catalog recipe still
    re-expand to exactly the retained bundle (`check_reexpansion`, Validator). A regrade of the retained STATE (bound by
    its state and recipe digests, its image checked on its own) does not rebuild, so it does not re-expand
    (over-broad rules audit S7 L3 226).
    """
    from carbon.development_session.construction_recipe import ConstructionRecipe

    if (
        type(entry_id) is not str
        or re.fullmatch(r"sha256:[0-9a-f]{64}", entry_id) is None
    ):
        raise RetentionUnavailable("regrade_entry_identity_invalid")
    entry_path = entries / (entry_id.removeprefix("sha256:") + ".json")
    entry = json.loads(_private_measurement_bytes(entry_path, 1024**2))
    if type(entry) is not dict or entry.get("entry_id") != entry_id:
        raise RetentionUnavailable("regrade_entry_changed")
    receipt_name = (entry.get("custody_receipt") or {}).get("file")
    match = re.fullmatch(r"(rtsk_[0-9a-f]{64})\.custody\.json", str(receipt_name))
    if match is None:
        raise RetentionUnavailable("regrade_origin_task_unavailable")
    origin = match.group(1)
    # A validator-derived averaging rebuild is held in memory by `adapter.deriving`; every other task is the ledger's.
    owner = getattr(adapter, "_derived_owners", {}).get(
        origin
    ) or adapter.ledger.owned_outcome(adapter.contract_digest, origin)
    # the ledger's record of the contract it was admitted under (an averaged rebuild of ANY origin, Validator-2 / Lead
    # 5 Nov; the king; and since S7 L3 225 every origin): one contract, one owner, else None (fail closed)
    if owner is None:
        admitted = adapter.ledger.admitted_owner(origin)
        owner = None if admitted is None else admitted[1]
    if owner is None:
        raise RetentionUnavailable("regrade_owner_unavailable")
    task_root = _owner_directory(base / origin, "task_artifacts")
    try:
        # an origin an operator archived (`grade_archive`): its files back, bytes checked, before any is read
        from carbon.challenge_validator.grade_archive import restore_if_archived

        restore_if_archived(task_root)
    except (OSError, ValueError, RuntimeError) as exc:
        raise RetentionUnavailable("regrade_origin_archived") from exc
    manifest = json.loads(
        _private_measurement_bytes(base / (origin + ".roles.json"), 1024**2)
    )
    files = {}
    for name, digest in sorted(manifest["retained_files"].items()):
        raw = _private_measurement_bytes(task_root / name, REGRADE_ORIGIN_FILE_BYTES)
        if _sha(raw) != digest:
            raise RetentionUnavailable("regrade_origin_file_changed")
        files[name] = raw
    if WORKER_EVIDENCE in files:
        # kept packed (H2): v1 again in memory
        files[WORKER_EVIDENCE] = _v1_worker(
            files[WORKER_EVIDENCE], files.get("predictions.json")
        )
    # The state is the entry's own: never a stand-in.
    if _sha(files["state.npz"]) != entry["state_digest"]:
        raise RetentionUnavailable("regrade_state_digest_changed")
    recipe = ConstructionRecipe.from_dict(json.loads(files["recipe.json"]))
    if recipe.digest != entry["recipe_digest"]:
        raise RetentionUnavailable("regrade_recipe_changed")
    if rebuild and "catalog-submission.json" in files:
        # The retained bundle is rebuilt only while the miner's catalog recipe
        # still expands to exactly it (Validator).
        from carbon.backbone_catalog.served import check_reexpansion

        try:
            check_reexpansion(
                files["catalog-submission.json"], recipe.digest, recipe.to_dict()
            )
        except ValueError:
            raise RetentionUnavailable("regrade_catalog_reexpansion_differs") from None
    return entry, origin, owner, manifest, files, recipe


def repeat_grade(
    adapter,
    entry_id,
    *,
    artifact_directory,
    entry_directory,
    runner=None,
    index=1,
):
    """A second, independent grade of a retained state, as the evidence a crown decision compares:
    the same regrade on the same pack and class, under its own task (`repeat_index`), uncounted and filed
    nowhere. Returns that regrade's bound private evaluation evidence, or raises `RetentionUnavailable`.
    """
    _served_source_checked(adapter)  # a grade starts here (V2, 18 Nov 2026)
    again = regrade_retained_entry(
        adapter,
        entry_id,
        artifact_directory=artifact_directory,
        entry_directory=entry_directory,
        runner=runner,
        repeat_index=index,
    )
    if again.get("private_evaluation_state") != "BOUND_DEVELOPMENT_ONLY":
        raise RetentionUnavailable(
            "repeat_grade_" + str(again.get("private_evaluation_reason", "unbound"))
        )
    try:
        return json.loads(Path(again["private_evaluation_path"]).read_bytes())
    except (OSError, ValueError, KeyError) as error:
        raise RetentionUnavailable("repeat_grade_evidence_unavailable") from error


def retain_rebuild_evidence(
    adapter, derived_task_id, *, artifact_directory, entry_directory, runner=None
):
    """The bound evaluation evidence of a validator-derived averaging rebuild, and nothing else.

    The derived task's artifacts are retained into the create-only bank exactly as a served result's are
    (`_retain_served_artifacts`), then graded on the ACTIVE pack by the existing UNCOUNTED regrade
    (`regrade_retained_entry` with ``repeat_index`` 1): no exam-cap slot, no Ladder document, no pool admission, no KOTH
    filing, and no counted grade (`_grade_selected_pack` is not called). Returns ``{"submission_id", "evidence"}``
    shaped like `repeat`'s answer, for `crown_average`. The caller holds the task with `adapter.deriving`.
    """
    _provider, _task, result, _artifacts, _evidence = _retain_served_artifacts(
        adapter,
        derived_task_id,
        artifact_directory=artifact_directory,
        entry_directory=entry_directory,
    )
    again = regrade_retained_entry(
        adapter,
        result["entry_id"],
        artifact_directory=artifact_directory,
        entry_directory=entry_directory,
        runner=runner,
        repeat_index=1,
    )
    if again.get("private_evaluation_state") != "BOUND_DEVELOPMENT_ONLY":
        raise RetentionUnavailable(
            "rebuild_grade_" + str(again.get("private_evaluation_reason", "unbound"))
        )
    try:
        evidence = json.loads(Path(again["private_evaluation_path"]).read_bytes())
    except (OSError, ValueError, KeyError) as error:
        raise RetentionUnavailable("rebuild_grade_evidence_unavailable") from error
    return {"submission_id": derived_task_id, "evidence": evidence}


def _derived_build(
    adapter,
    origin,
    seed,
    *,
    rebuild,
    host_owner,
    recipe=None,
    graph_source=None,
    contended=None,
):
    """BUILD ``origin``'s admitted recipe as a derived task under ``host_owner`` at ``seed`` (the shared build half of
    `rebuild_at_seed` and `rebuild_king`): the same admission, build and FAILED_INFRA rerun rule as any task, its identity
    bound to ``rebuild`` (a label of the caller's). Returns the SUCCEEDED derived task's id, or raises
    `RetentionUnavailable` (``rebuild_task_<state>`` for a task that did not succeed).

    ``recipe`` (a ConstructionRecipe) and, for a graph, ``graph_source`` (its envelope bytes) come from a caller that
    holds them from custody (`rebuild_king`: the pool's admitted recipe and the king's retained envelope); without
    them both are read from the ORIGIN task's provider, as the crown re-measure always has.

    ``contended(task_id)`` (`host_quiet.is_contended`): a derived task that failed while the host was NOT quiet is,
    like one that ended on infrastructure, never read again: the next try is its next fresh generation. A task that
    did not succeed raises with its id on the error (``task_id``), so the caller can mark it.
    """
    from carbon.development_session.construction_recipe import ConstructionRecipe
    from carbon.research import DirectTaskStateV3

    # A graph recipe's source is the ORIGIN task's retained envelope (the host owner has no workspace); the host
    # task checks it against the recipe's submission digest at admission.
    graph = {}
    if recipe is None:
        origin_owner = adapter.owner(origin)
        if origin_owner is None:
            raise RetentionUnavailable("rebuild_origin_unavailable")
        origin_provider = adapter._provider(origin_owner)
        origin_recipe = origin_provider._requests[origin].recipe
        recipe = ConstructionRecipe.from_dict(origin_recipe)
        if origin_recipe["source"]["kind"] == "graph":
            try:
                graph["graph_source"] = origin_provider._source_envelope(origin, recipe)
            except (OSError, ValueError) as exc:
                raise RetentionUnavailable("rebuild_graph_source_unavailable") from exc
    elif recipe.to_dict()["source"]["kind"] == "graph":
        if type(graph_source) is not bytes:
            raise RetentionUnavailable("rebuild_graph_source_unavailable")
        graph["graph_source"] = graph_source
    provider = adapter._provider(host_owner)
    # Invariant 7: a derived task that ended on OUR infrastructure (FAILED_INFRA, unresolved, cancelled) is never the
    # model's result and is never read again: the next try is the next fresh generation (`rerun`, the miner path's own
    # counter), with the SAME seed and an unchanged generation 0. The failed task's records stay for audit; a task
    # that is queued, running or succeeded is the one this try reuses. No input of the miner reaches the generation.
    generation = 0
    while True:
        request = adapter._request(
            host_owner,
            recipe,
            evaluation_pack_digest=provider.evaluation_pack_digest,
            rebuild=rebuild,
            rerun=generation,
        )
        task_id = provider._task_id(request)
        if task_id.value not in provider._views or not (
            adapter._ended_on_infra(host_owner, task_id, provider)
            or (contended is not None and contended(task_id.value))
        ):
            break
        generation += 1
    from carbon.research import ResearchServiceErrorCode, ResearchTaskProviderError

    reread = task_id.value in provider._views
    try:
        if reread:
            # A retry: the task exists, and must be the very seed asked for (`_seed_for` is the official 0 exactly
            # when no derived seed was set, so seed 0 vs a derived seed differs either way). It is never admitted
            # again (as `rebind_origin`): its source was checked at its own admission, and a seed-0 task's validator
            # mark is not kept across a restart.
            if provider._seed_for(task_id.value) != seed:
                raise RetentionUnavailable("rebuild_seed_changed")
            from carbon.research import DirectGetTaskRequestV3

            task = provider.get_research_result(
                DirectGetTaskRequestV3(adapter.discovery.info.challenge_key, task_id)
            ).task
        else:
            if seed == KING_REBUILD_SEED:
                # The OFFICIAL seed (a king's rebuild, route (b)): the provider's normal seed, never a derived one
                # (`set_rebuild_seed` refuses 0 by design, and research_tasks.py is in the served source identity, so
                # it is not changed here: a change there moves every door's contract). The validator-set mark that
                # lets this host-owned task carry the king's retained graph source is the one `rebind_origin` uses
                # (Deploy 5 Nov 12:41; audit #1).
                provider.set_origin_rebind(task_id.value)
            else:
                provider.set_rebuild_seed(task_id.value, seed)
            task = provider.start_research_task(
                request, measure_query=adapter._measure_query, **graph
            ).task
    except ResearchTaskProviderError as refused:
        # Admission refused. A capability this receiver does not serve for the recipe is a CAPABILITY GAP (the
        # king's route (b): `KING_REBUILD_GAP`, audit #2b); any other refusal is typed by its code (the task-view
        # bound included, audit #8), never an untyped escape.
        if refused.code in (
            ResearchServiceErrorCode.CAPABILITY_UNAVAILABLE,
            ResearchServiceErrorCode.REFERENCE_NOT_FOUND,
        ):
            raise RetentionUnavailable(KING_REBUILD_GAP) from refused
        raise RetentionUnavailable(
            "rebuild_admission_" + str(refused.code.value).lower()
        ) from refused
    if task.state is DirectTaskStateV3.QUEUED:
        provider.run_queued_task(task_id)
    from carbon.research import DirectGetTaskRequestV3

    task = provider.get_research_result(
        DirectGetTaskRequestV3(adapter.discovery.info.challenge_key, task_id)
    ).task
    if task.state is not DirectTaskStateV3.SUCCEEDED:
        failed = RetentionUnavailable("rebuild_task_" + task.state.value.lower())
        failed.task_id = task_id.value
        # whether THIS call built it (a re-read task's failure happened in an earlier call's window)
        failed.built_here = not reread
        raise failed
    return task_id.value


def rebuild_at_seed(
    adapter,
    origin,
    seed,
    *,
    repeat=0,
    host_owner,
    artifact_directory,
    entry_directory,
    runner=None,
    source=None,
):
    """The crown's averaging rebuild: build ``origin``'s recipe AGAIN at the validator-chosen ``seed`` and grade it.

    ``source`` (`retained_king_source`) gives the recipe and envelope from custody for a king the current provider
    does not hold in memory; without it they are read from the origin's provider, as before.

    A derived task under the HOST-OWNED synthetic ``host_owner`` (never a chain hotkey, never the miner), through the
    same admission, build, inference, retention and custody code as any task: only its build seed differs (the
    provider's host-private seed map). Its identity binds the origin, the seed and ``repeat`` (0 the averaging build,
    1 the host-fault second build). It appears in no miner's task list or status, takes no exam-cap slot, writes no
    Ladder document and is never a pool submission, crown contender or weights source: its only output is the
    bound evaluation evidence returned to `crown_average`. A retry finds the same task and reuses it.

    QUIET HOST (owner 5 Nov 21:3x; Validator-2 21:28; `host_quiet`): inside the grading loop the host is probed for the
    whole build and grade. A build or grade that fails while the host was NOT provably quiet is a busy host's failure,
    never the model's: the task is marked host-contended (its next try is a fresh generation, the same seed) and this
    raises `crown_common.RebuildInfra` (`host_quiet.REBUILD_HOST_CONTENDED`). On a quiet host, and outside the loop,
    a failure is exactly as before.
    """
    _served_source_checked(adapter)  # a grade starts here (V2, 18 Nov 2026)
    from carbon.challenge_validator import crown_common, host_quiet

    probe = host_quiet.start()
    # outside the grading loop (no probe) the call is exactly as before: no marks, no extra argument
    marks = (
        Path(artifact_directory).parent / host_quiet.MARKS_DIR
        if probe is not None and artifact_directory is not None
        else None
    )
    extra = (
        {"contended": lambda tid: host_quiet.is_contended(marks, tid)}
        if marks is not None
        else {}
    )
    task_id = None
    try:
        task_id = _derived_build(
            adapter,
            origin,
            seed,
            rebuild=f"{origin}\0{seed}\0{repeat}",
            host_owner=host_owner,
            **extra,
            **(source or {}),
        )
        with adapter.deriving(task_id, host_owner):
            return _retained_rebuild(
                adapter, task_id, artifact_directory, entry_directory, runner
            )
    except RetentionUnavailable as failed:
        failed_task = getattr(failed, "task_id", None) or task_id
        verdict = host_quiet.finish(probe)
        code = failed.code
        # only a failure inside THIS probe window: a build this call started (never a re-read of an earlier
        # failure, which happened on whatever host it met then), or this call's grade of the derived task
        # ONE rule with the counted grade (Validator-2 10:54 (A)): only a candidate WALL STOP inside THIS probe window
        # can be a busy host's; any other failure is exactly as before
        ran = (
            code.startswith("rebuild_task_")
            and getattr(failed, "built_here", False)
            and _wall_stopped_build(adapter, failed_task, host_owner)
        ) or code == "rebuild_grade_" + CANDIDATE_WALL_LIMIT_REACHED
        if (
            marks is not None
            and verdict is not None
            and not verdict.quiet
            and ran
            and failed_task
        ):
            try:
                host_quiet.mark_contended(
                    marks, failed_task, verdict, reason=code, path="crown_rebuild"
                )
            except OSError:
                raise failed from None  # no mark: as before (the task is read again)
            raise crown_common.RebuildInfra(
                host_quiet.REBUILD_HOST_CONTENDED
            ) from failed
        raise
    finally:
        host_quiet.finish(probe)


def _wall_stopped_build(adapter, task_id, host_owner):
    """Whether the derived task's own BUILD child ended at the wall (`LeanRecipeAdapter.failed_child`, the same record the
    miner-visible failure reads); False when it cannot be read (a failure then stays exactly as before).
    """
    reader = getattr(adapter, "failed_child", None)
    if reader is None:
        return False
    try:
        with adapter.deriving(task_id, host_owner):
            child, observation = reader(task_id)
    except Exception:  # noqa: BLE001 - unreadable: not a wall stop, as before
        return False
    return child == "build" and observation == CANDIDATE_WALL_LIMIT_REACHED


def _retained_rebuild(adapter, task_id, artifact_directory, entry_directory, runner):
    return retain_rebuild_evidence(
        adapter,
        task_id,
        artifact_directory=artifact_directory,
        entry_directory=entry_directory,
        runner=runner,
    )


def _repeat_of(adapter, origin, entry_id, *, source=None, pool_store=None, **custody):
    """`repeat` for `BankPromotion.consider_private`: the second grade of the one state this task retains. Another
    state (an incumbent without a repeat mark) is not retained here, so it gives none and no crown moves, EXCEPT the
    sitting king whose grade on this decision's key is his route-(b) rebuild: his repeat is a second grade of that
    rebuilt state (`_rebuilt_king_repeat`; Validator-2 5 Nov 13:05 ruling on audit #5: the gate stays, the code finds
    the state). ``pool_store`` gives the decision's pool; without it only ``origin`` repeats, as before.
    """

    def repeat(submission_id):
        if submission_id != origin:
            rebuilt = _rebuilt_king_repeat(
                adapter, pool_store, origin, submission_id, custody
            )
            if rebuilt is None:
                raise RetentionUnavailable("repeat_state_not_retained_here")
            return rebuilt
        return {
            "submission_id": origin,
            "evidence": repeat_grade(adapter, entry_id, **custody),
        }

    # The retained entry this repeat runs from: what a paused crown decision files to be made again.
    repeat.entry_id = entry_id

    held = {"source": source}

    def origin_source():
        """The build source of ``origin``'s averaging rebuilds: the given one; else, when the CURRENT contract does not
        hold ``origin`` (admitted under an earlier one: no owner or no request in its provider), its own retained
        recipe and envelope from custody (`retained_origin_source`), read once; else None (the provider's request, as
        before). Without the decision's pool the strict path stands."""
        if (
            held["source"] is None
            and pool_store is not None
            and adapter.owner(origin) is None
        ):
            held["source"] = retained_origin_source(
                adapter,
                pool_store,
                origin,
                entry_id,
                artifact_directory=custody["artifact_directory"],
                entry_directory=custody["entry_directory"],
            )
        return held["source"]

    def rebuild_at(seed, repeat_index=0):
        """The crown's averaging rebuild (`crown_average`): REBUILD the model from its recipe at a validator-chosen
        ``seed`` and grade it, uncounted (`rebuild_at_seed`). Never a regrade of the retained state, which would
        repeat one build and average nothing."""
        from carbon.challenge_validator import crown_common

        return rebuild_at_seed(
            adapter,
            origin,
            seed,
            repeat=repeat_index,
            host_owner=crown_common.HOST_OWNER,
            source=origin_source(),
            **custody,
        )

    repeat.rebuild_at = rebuild_at
    # The host-fault pair's second build of the same seed: a different derived task, so a real second build.
    repeat.rebuild_again_at = lambda seed: rebuild_at(seed, 1)
    # What a control rebuild on this host needs: the same adapter and custody (`_control_check`).
    repeat.adapter, repeat.custody = adapter, custody
    return repeat


def _rebuilt_king_repeat(adapter, pool_store, origin, king, custody):
    """The repeat of the SITTING ``king`` when his grade on the decision's key is his route-(b) rebuild, or None.

    The key is the challenger ``origin``'s latest one that carries a ``king_rebuild.v1`` link for him (the pair the gate
    reads was built on it). The state repeated is the linked krb_ row's retained entry (the rebuilt state the grade
    was made from, as `_rebuilt_evaluation` resolves it), regraded through its host-owned task like any derived grade:
    GPU only when a crown change needs it, never an eager repeat in the rebuild itself.
    """
    from carbon.challenge_validator.crown_common import HOST_OWNER

    linked = getattr(pool_store, "king_rebuild_of", None)
    if linked is None or (pool_store.incumbent() or {}).get("model_id") != king:
        return None
    by_submission = getattr(pool_store, "private_evaluation_bodies_for", None)
    if callable(by_submission):
        origin_bodies = list(by_submission(origin))
        bodies = None
    else:
        bodies = list(pool_store.private_evaluation_bodies())
        origin_bodies = [b for b in bodies if b.get("submission_id") == origin]
    for key in reversed([b.get("evaluation_key") for b in origin_bodies]):
        link = linked(king, key)
        if link is None:
            continue
        derived = link["derived_submission_id"]
        derived_bodies = (
            list(by_submission(derived))
            if callable(by_submission)
            else [b for b in bodies if b.get("submission_id") == derived]
        )
        rows = [b for b in derived_bodies if b.get("evaluation_key") == key]
        if not rows:
            return None
        rebuilt_entry = (rows[-1].get("evidence") or {}).get("entry_id")
        task = _entry_origin_task(custody["entry_directory"], rebuilt_entry)
        with adapter.deriving(task, HOST_OWNER):
            return {
                "submission_id": king,
                "evidence": repeat_grade(adapter, rebuilt_entry, **custody),
            }
    return None


def _entry_origin_task(entry_directory, entry_id):
    """The retained task behind bank entry ``entry_id`` (its custody receipt names it), read only."""
    if (
        type(entry_id) is not str
        or re.fullmatch(r"sha256:[0-9a-f]{64}", entry_id) is None
    ):
        raise RetentionUnavailable("regrade_entry_identity_invalid")
    entries = _owner_directory(entry_directory, "entry_directory")
    entry = json.loads(
        _private_measurement_bytes(
            entries / (entry_id.removeprefix("sha256:") + ".json"), 1024**2
        )
    )
    receipt = ((entry or {}).get("custody_receipt") or {}).get("file")
    match = re.fullmatch(r"(rtsk_[0-9a-f]{64})\.custody\.json", str(receipt))
    if match is None:
        raise RetentionUnavailable("regrade_origin_task_unavailable")
    return match.group(1)


#: A bound on the generations an uncounted regrade walks past (a scan bound, not a retry policy).
_REGRADE_GENERATIONS = 64


def _uncounted_marks(base, regrade_id):
    """An uncounted regrade's own start and finish marks, beside its retained files."""
    return (
        Path(base) / (regrade_id + ".regrade-attempt.json"),
        Path(base) / (regrade_id + ".regrade-done.json"),
    )


def _uncounted_generation(base, regrade_id_at):
    """The first generation of an uncounted regrade that never started, or that started and finished (see
    `_uncounted_marks`); 0 for a first regrade."""
    generation = 0
    while generation < _REGRADE_GENERATIONS:
        started, finished = _uncounted_marks(base, regrade_id_at(generation))
        if not started.exists() or finished.exists():
            return generation
        generation += 1
    return generation


def _regrade_generation(base, origin):
    """How many earlier attempts of ``origin``'s grade left an evaluation directory: kept by a hand-back
    (``<origin>.attempt-<n>.evaluation``) or set aside after an interruption (``<origin>.interrupted-<k>.evaluation``),
    both in the grader's ``auto-grade/requeued`` beside ``artifacts`` (`infra_requeue`), plus each hand-back of a
    ``graded_program_changed`` failure (``<origin>.attempt-<n>.regenerate``, `infra_requeue.REGENERATE_CAUSES`: its
    regrade's graded bytes are another inference's, so the re-run never reads them back). 0 for a first attempt.
    """
    try:
        names = [path.name for path in (Path(base).parent / "requeued").iterdir()]
    except OSError:
        return 0
    prefix = origin + "."
    return sum(
        1
        for name in names
        if name.startswith(prefix)
        and (
            (
                name.endswith(".evaluation")
                and (".attempt-" in name or ".interrupted-" in name)
            )
            or (name.endswith(".regenerate") and ".attempt-" in name)
        )
    )


def _candidate_outcome(error) -> bool:
    """Whether ``error`` (or the error it was raised from) is the CANDIDATE's own observed failure, not a replay."""
    from carbon.development_session import research_carrier as carrier

    seen = 0
    while error is not None and seen < 8:
        if isinstance(error, carrier.MinerProgramFailure):
            return getattr(error, "replayed", False) is not True
        error, seen = error.__cause__, seen + 1
    return False


def _finish_uncounted(marks, outcome):
    """Write an uncounted regrade's finish mark (see `_uncounted_marks`); a mark already there stays (first wins)."""
    from carbon.development_session.data import write_once

    if not marks:
        return
    try:
        write_once(
            marks["finished"],
            _json({"regrade_task_id": marks["regrade_id"], "outcome": outcome}),
        )
    except (
        OSError,
        ValueError,
    ):  # a finish already written with another outcome: the first stays
        pass


def regrade_retained_entry(*args, **kwargs) -> dict:
    """`_regrade_retained_entry` with an uncounted regrade's finish mark (door-code review, 17 Nov): a regrade that
    returns, or ends in the CANDIDATE's own failure, is FINISHED, so the next call reuses its id and replays that settled
    outcome (a failed king is never re-rolled fresh until it passes: no bias toward the incumbent). Only a Carbon-side
    ending (a WorkerFailure, a RetentionUnavailable, a FAILED_INFRA replay, an interruption) leaves it unfinished, so the
    next call takes a fresh generation."""
    marks = {}
    try:
        result = _regrade_retained_entry(*args, _marks=marks, **kwargs)
    except Exception as error:
        if _candidate_outcome(error):
            _finish_uncounted(marks, "candidate")
        raise
    _finish_uncounted(marks, "returned")
    return result


def _regrade_retained_entry(
    adapter,
    entry_id: str,
    *,
    artifact_directory: Path,
    entry_directory: Path,
    runner=None,
    promotion=None,
    exam_se: bool = False,
    counted: bool = False,
    pool_store=None,
    repeat_index: int = 0,
    file_as=None,
    _marks=None,
) -> dict:
    """Regrade a retained model on the receiver's selected (rotated) evaluation pack.

    ``repeat_index`` > 0 is an independent repeat of the same grade for a crown decision (`repeat_grade`): its own
    task, custody and entry, uncounted, and filed nowhere (no Ladder, no KOTH, no pool evaluation).

    ``counted`` is the COUNTED grade of a miner's own submission on a sealed/pool pack
    (GPU_REBUILD_RULINGS section 11; `retain_served_result` calls it, never an operator
    flag): the same inference over the pack's canonical bank, but the cap slot is a GRADED one
    for the origin submission and the Ladder, the pool admission and KOTH are filed under the
    origin submission id (``pool_store``). A plain regrade stays uncounted.

    Operator-only, like retention. The retained frozen state runs again on the pack's own
    case bank, becoming a new bank entry (the same state, new inputs and predictions), and
    that entry is graded through the standard private evaluation, so the result carries the
    v4 receipts on the new evaluation key. The owner is the retained task's own, the cap
    slot is a REGRADE (never counted, no epoch limit), and provenance is recorded beside
    the result. With ``promotion`` (a BankPromotion or a PoolStore), the evaluation is also recorded under
    the origin task's submission id on the new evaluation key, which is where the incumbent
    comparison looks it up. Bundle and graph recipes are supported; any other source
    kind is typed unavailable.
    """
    _served_source_checked(adapter)  # a grade starts here (V2, 18 Nov 2026)
    from types import SimpleNamespace

    from carbon.challenge_validator.lean_recipe import LeanRecipeAdapter
    from carbon.development_session.bundle_construction_worker import (
        _checked_binding,
        _infer_state,
        rebuild_wall_kwargs,
        verify_direct_resource_policy,
    )
    from carbon.development_session.construction_recipe import RecipeRefused
    from carbon.development_session.data import write_once

    if type(adapter) is not LeanRecipeAdapter:
        raise TypeError("trusted served adapter required")
    discovery = adapter.discovery
    snapshot = discovery.evaluation_pack_snapshot
    if snapshot is None or discovery.evaluation_pack_digest != snapshot.manifest_digest:
        raise RetentionUnavailable("evaluation_pack_not_selected")
    # A vmap-64 version's speed-match tolerance is read FIRST, before any exam read or inference (review of 15 Nov,
    # finding 5): unset or malformed is Carbon's version-wide gap. Every other version reads nothing here.
    from carbon.challenge_validator import speed_match

    try:
        served_kit = discovery._material["construction_kit"]
        speed_match.tolerance(served_kit["id"], served_kit["version"])
    except speed_match.SpeedMatchUnregistered as gap:
        raise RetentionUnavailable(gap.code) from gap
    except (AttributeError, KeyError, TypeError):
        pass
    base = _owner_directory(artifact_directory, "artifact_directory")
    entries = _owner_directory(entry_directory, "entry_directory")
    entry, origin, owner, manifest, files, recipe = _regrade_origin(
        adapter, base, entries, entry_id, incumbent=_regrade_incumbent(promotion)
    )
    kind = recipe.to_dict()["source"]["kind"]
    if kind not in ("bundle", "graph"):
        raise RetentionUnavailable("regrade_source_kind_unavailable")
    if (entry["challenge"], entry["challenge_version"]) != (
        adapter.challenge_id,
        adapter.challenge_version,
    ):
        raise RetentionUnavailable("regrade_challenge_changed")
    material = discovery._material
    provider = adapter._provider(owner)
    inference_image = _regrade_inference_image(
        kind, files, provider, recipe, origin, _regrade_incumbent(promotion)
    )
    # A graph graded on the configured image while it was built on another (a migrated build, `GRADED_INFERENCE_IMAGE`):
    # its own regrade id, so the graded pass runs under fresh identities and an earlier attempt's bytes, inferred on the
    # build image, are never read back as this grade's. Unconfigured, and for a model built on that image: unchanged.
    moved = (
        GRADED_INFERENCE_IMAGE is not None
        and kind == "graph"
        and inference_image.image_id != _parents(kind, files, provider, recipe)[0]
    )
    # A RE-RUN of a miner's counted grade (an earlier attempt of it was interrupted mid-grade or handed back, so its
    # evaluation directory was set aside or kept: `infra_requeue`): a fresh generation, so this attempt's inference ops
    # never meet an earlier attempt's identities (one left RESERVED raised "research operation ambiguous"; one settled
    # FAILED_INFRA replayed as Carbon's failure for ever; switch-2 copy, 17 Nov). A first attempt keeps its id byte for
    # byte.

    def regrade_id_at(generation):
        return (
            "rtsk_"
            + hashlib.sha256(
                (
                    origin
                    + "\0REGRADE\0"
                    + snapshot.manifest_digest
                    + (f"\0REPEAT\0{repeat_index}" if repeat_index else "")
                    + (f"\0IMAGE\0{inference_image.image_id}" if moved else "")
                    + (f"\0ATTEMPT\0{generation}" if generation else "")
                ).encode()
            ).hexdigest()
        )

    if counted and not repeat_index:
        generation = _regrade_generation(base, origin)
    else:
        # An UNCOUNTED regrade (a crown repeat, an averaging rebuild, king/incumbent upkeep; Validator-2, 17 Nov: one
        # infra blip must never fail the king's upkeep for ever) keeps no evaluation to count. It marks its own start
        # and, when it returns, its finish (`_uncounted_marks`); a generation that started and never finished (any of
        # its ops failed or was interrupted, whatever that op's id) is passed for the next. A finished regrade stays
        # where it is (its retained bytes are read back); a first one is generation 0, byte for byte.
        generation = _uncounted_generation(base, regrade_id_at)
    regrade_id = regrade_id_at(generation)
    uncounted = not (counted and not repeat_index)
    if uncounted:
        started, finished = _uncounted_marks(base, regrade_id)
        if _marks is not None:
            _marks["finished"], _marks["regrade_id"] = finished, regrade_id
        if not started.exists():
            write_once(
                started,
                _json({"regrade_task_id": regrade_id, "generation": generation}),
            )
    bank, bank_raw = _load_verified_case_bank(
        snapshot, discovery.evaluation_pack_private_root, material["practice_inputs"]
    )
    bank_rows = len(bank[0]) if isinstance(bank, tuple) else len(bank)
    # Every retained file of this regrade is read under the standing caps, or the bound of THIS bank where that is larger
    # (Motor 1.8's 2564 x 240 bank: predictions.json 12.3 MB, worker-evidence.json 16.5 MB, already 98% of 16 MiB).
    bank_bound = _regrade_bank_bound(bank_rows, material["expected_output_shape"])
    # A shape that cannot be read: the worker output envelope of the served version (what its build could have written,
    # `_served_custody_limit`), never a fixed 16 MiB that refuses a larger bank's retained files (over-broad rules audit
    # S7 L3 191); still a bound.
    retained_limit = max(
        REGRADE_RETAINED_BYTES,
        (
            bank_bound
            if bank_bound is not None
            else _served_custody_limit(adapter.challenge_id, adapter.challenge_version)
        ),
    )

    task_root = base / regrade_id
    operations_path = base / (regrade_id + ".regrade-operation.json")
    # Like the origin: the graded query runs one case at a time (v1 receipt, a bank role);
    # a task that kept the batched cold query for timing gets the same on the new bank,
    # EXCEPT on a pool-graded version (GPU_REBUILD_RULINGS section 13): its bank is larger
    # than any exported graph's declared batch, a batched query over it is refused, and its
    # speed is the single-call median alone, so no batched timed query is run or kept.
    pool = _pool_graded_version(adapter)
    timed = "timed-query-receipt.json" in files and not pool
    if (task_root / "inference-receipt.json").exists():
        # A retry reads the retained bytes and never replays an identity.
        task_root = _owner_directory(task_root, "task_artifacts")
        predictions = _private_measurement_bytes(
            task_root / "predictions.json", retained_limit
        )
        receipt_raw = _private_measurement_bytes(
            task_root / "inference-receipt.json", 65536
        )
        # a retried trust regrade: its own retained sigma.json, when its receipt names one
        sigma = (
            _private_measurement_bytes(task_root / "sigma.json", retained_limit)
            if (task_root / "sigma.json").exists()
            else None
        )
        timed_raw = (
            _private_measurement_bytes(task_root / "timed-query-receipt.json", 65536)
            if timed
            else None
        )
        timed_predictions = (
            _private_measurement_bytes(
                task_root / "timed-query-predictions.json", retained_limit
            )
            if timed
            else None
        )
        operations = json.loads(_private_measurement_bytes(operations_path, 65536))
        worker_evidence = (
            _v1_worker(
                _private_measurement_bytes(task_root / WORKER_EVIDENCE, retained_limit),
                predictions,
            )
            if kind == "graph"
            else None
        )
    else:
        kit = material["construction_kit"]
        limits = material["construction_limits_document"]
        policy = limits["reconstruction_resource_policy"]
        interface = material["interface_document"]
        output_shape = (
            len(bank[0]) if isinstance(bank, tuple) else len(bank),
            *tuple(material["expected_output_shape"])[1:],
        )
        try:
            binding = _checked_binding(
                recipe,
                {
                    "challenge_id": kit["id"],
                    "challenge_version": kit["version"],
                    "train_digest": kit["train_digest"],
                    "interface_digest": kit["interface_digest"],
                    "construction_limits_digest": kit["construction_limits_digest"],
                },
            )
            verify_direct_resource_policy(binding, limits)

            graph_query = (
                _graph_regrade_query(discovery, material, recipe=recipe)
                if kind == "graph"
                else {}
            )

            def infer_identity(label):
                return (
                    "regrade-"
                    + label
                    + "-"
                    + hashlib.sha256(regrade_id.encode()).hexdigest()
                )

            def infer(label, measure):
                return _infer_state(
                    provider.ledger,
                    owner=owner,
                    identity=infer_identity(label),
                    inference_image=inference_image,
                    recipe=recipe,
                    binding=binding,
                    state=files["state.npz"],
                    state_digest=entry["state_digest"],
                    inputs=bank,
                    expected_output_shape=output_shape,
                    expected_output_dtype=output_dtype(interface),
                    allowlist_bytes=material["allowlist_bytes"],
                    measure_query=measure,
                    seconds=policy["inference_wall_seconds_max"],
                    accelerator=getattr(provider, "inference_accelerator", None),
                    runner=runner,
                    # The registered rebuild wall, as the ordinary path threads it.
                    **rebuild_wall_kwargs(limits),
                    **graph_query,
                )

            if counted and pool:
                # Bundle A (dark until registered): a graded pass that provably cannot finish inside the published wall is not
                # run; `_counted_bank_grade` settles it as the candidate's wall stop (`early_wall_stop_decision`).
                try:
                    _check_early_wall_stop(
                        adapter,
                        provider,
                        owner,
                        origin,
                        material,
                        len(bank),
                        policy["inference_wall_seconds_max"],
                    )
                except EarlyWallStop as stopped:
                    stopped.recipe_digest = entry.get("recipe_digest")
                    raise
            try:
                graded = infer("graded", False)
            except Exception as failure:
                # which pass a counted wall stop ended, for the miner's own feedback (exam_feedback v8); nothing else
                try:
                    failure.carbon_pass = "graded_pass"
                except (
                    AttributeError
                ):  # an exception that takes no attribute: re-raised unchanged
                    pass
                raise
            timed_result = infer("timed", True) if timed else None
        except RecipeRefused as refused:
            raise RetentionUnavailable("regrade_inference_" + refused.code) from refused

        def kept(result, label):
            output = provider.ledger.root / result.worker_operation / "snapshot"
            return _snapshot(
                output / "predictions.json",
                limit=retained_limit,
                digest=result.predictions_digest,
                label=label + "_prediction_snapshot",
            ), _receipt_snapshot(
                output / "receipt.json", result.receipt, label + "_inference_receipt"
            )

        predictions, receipt_raw = kept(graded, "regrade")
        # a trust candidate's regrade: the trust columns its own graded inference split off (None for every other)
        sigma = _sigma_snapshot(
            provider.ledger.root / graded.worker_operation / "snapshot", graded.receipt
        )
        timed_predictions, timed_raw = (
            kept(timed_result, "regrade_timed") if timed else (None, None)
        )
        operations = {
            "inference_operation": graded.worker_operation,
            "timed_operation": (
                timed_result.worker_operation if timed_result is not None else None
            ),
        }
        if kind == "graph" and _vmap64_served(material):
            # Which inference made these graded bytes (program, staged modules, image): every later comparison
            # against them checks it (`_check_graded_program`). Only a vmap-64 version records it; every other
            # version's operations file keeps its bytes.
            operations["graded_inference_sha256"] = _graded_inference_digest(
                adapter, material, recipe, inference_image
            )
        if kind == "graph" and _case_procs_served(material):
            # Which inference program text made these graded bytes (Validator-2 F3): the per-case processes program,
            # or its one-process program on a run after a recorded fallback (`case_procs.pass_program`). Read from the
            # graded op's own intent (its request's source digest); None when no intent was written (a test runner).
            operations["graded_program_sha256"] = _ran_program_digest(
                provider.ledger, graded.worker_operation
            )
        worker_evidence = (
            _graph_regrade_worker_evidence(
                files["worker-evidence.json"],
                provider=provider,
                owner=owner,
                identity=infer_identity("graded"),
                runner=runner,
                graded=graded,
                receipt_raw=receipt_raw,
                predictions=predictions,
                timed_result=timed_result,
                timed_raw=timed_raw,
                timed_identity=infer_identity("timed"),
                inference_image_id=inference_image.image_id,
            )
            if kind == "graph"
            else None
        )
    operation = operations["inference_operation"]
    graded_inference = operations.get("graded_inference_sha256")

    artifacts = dict(files)
    if pool:
        # The origin task's practice timed query is not a measurement of this bank.
        artifacts.pop("timed-query-receipt.json", None)
        artifacts.pop("timed-query-predictions.json", None)
    # The origin's sigma belongs to the origin's bank (H3g R2): never carried into a grade on another bank; a trust
    # candidate's regrade keeps the one its own graded inference produced, bound to its receipt.
    artifacts.pop("sigma.json", None)
    if _regrade_sigma(receipt_raw, sigma) is not None:
        artifacts["sigma.json"] = sigma
    artifacts["inputs.npz"] = bank_raw
    artifacts["predictions.json"] = predictions
    artifacts["inference-receipt.json"] = receipt_raw
    if worker_evidence is not None:
        artifacts["worker-evidence.json"] = worker_evidence
        # A graph graded on another image than its build (a configured ``graded_inference_image``): that image's full
        # identity is retained as its own custody role, which binds the worker evidence's inference_image_id.
        # Bound to the evidence actually kept (a retry reads back an earlier attempt's): the role is present only when
        # that evidence names the chosen image and it is not the build's. A retry whose retained bytes were made under
        # another inference keeps no role, so its own check (`_check_graded_program`) refuses it, never custody.
        artifacts.pop(GRADED_INFERENCE_IMAGE_FILE, None)
        kept_inference = json.loads(worker_evidence)["inference_image_id"]
        if (
            kept_inference == inference_image.image_id
            and kept_inference != json.loads(files["image.json"])["image_id"]
        ):
            artifacts[GRADED_INFERENCE_IMAGE_FILE] = _json(asdict(inference_image))
    if timed:
        artifacts["timed-query-receipt.json"] = timed_raw
        artifacts["timed-query-predictions.json"] = timed_predictions
    if kind == "bundle":
        # Bundle lineage belongs to its source archive. Graph custody instead
        # authenticates the source envelope and worker evidence above, and has
        # no lineage.json role. Its regrade provenance is recorded below.
        lineage = json.loads(artifacts["lineage.json"])
        lineage.update(
            task_id=regrade_id,
            prediction_digest=_sha(predictions),
            inference_operation=operation,
        )
        artifacts["lineage.json"] = _json(lineage)
    artifacts = _receipt_written_last(artifacts)
    new_manifest = dict(manifest)
    roles = dict(manifest["roles"])
    if GRADED_INFERENCE_IMAGE_FILE in artifacts:
        roles["inference_image"] = {
            "file": GRADED_INFERENCE_IMAGE_FILE,
            "codec": "json",
        }
    new_manifest["roles"] = {
        role: spec for role, spec in roles.items() if spec["file"] in artifacts
    }
    new_manifest["retained_files"] = {
        name: _sha(raw) for name, raw in sorted(_kept_files(artifacts).items())
    }

    from scripts.dev.score_lab.public_unbound_custody import prepare_custody_v5
    from scripts.dev.score_lab.public_unbound_entry import create_entry_v5

    task_root.mkdir(mode=0o700, exist_ok=True)
    _owner_directory(task_root, "task_artifacts")
    # Stored once on disk (owner rule #13): every retained file whose bytes equal the origin's retained file of the
    # same name is a hard link to it (kept unchanged, or re-made byte for byte), and this grade's predictions, when
    # new, to its inference operation's output (`link_once` tries each candidate in order, links identical bytes only)
    sources = {name: (base / origin / name,) for name in artifacts}
    for retained, field, snapshot_name in (
        ("predictions.json", "inference_operation", "predictions.json"),
        ("sigma.json", "inference_operation", "sigma.json"),
        ("timed-query-predictions.json", "timed_operation", "predictions.json"),
    ):
        operation = operations.get(field) if type(operations) is dict else None
        if (
            type(operation) is str
            and re.fullmatch(r"operation-[0-9a-f]{64}", operation)
            and retained in artifacts
        ):
            sources[retained] = (
                base / origin / retained,
                provider.ledger.root / operation / "snapshot" / snapshot_name,
            )
    try:
        _write_retained(task_root, artifacts, sources)
        # Beside the task (not in it): the custody inventory is exactly the declared files.
        write_once(
            base / (regrade_id + ".regrade-operation.json"),
            _json(operations),
        )
        manifest_path = base / (regrade_id + ".roles.json")
        write_once(manifest_path, _json(new_manifest))
        # The custody inventory reads every retained .json under its 4 MiB cap, or this bank's bound where that is larger
        # (`create_entry_v5` re-runs the same custody check, so it reads under the same ceiling).
        with _custody_json_ceiling(bank_bound):
            custody = prepare_custody_v5(task_root, manifest_path)
            custody_path = base / (regrade_id + ".custody.json")
            write_once(custody_path, _json(custody))
            saved = create_entry_v5(task_root, manifest_path, custody_path, entries)
    except (OSError, ValueError) as exc:
        raise RetentionUnavailable("operator_bank_custody_unavailable") from exc
    if saved["entry"]["state_digest"] != entry["state_digest"]:
        raise RetentionUnavailable("regrade_state_digest_changed")
    result = {
        "status": saved["status"],
        "entry_id": saved["entry"]["entry_id"],
        "entry_path": entries / saved["path"],
        "artifact_path": task_root,
        "score_state": saved["entry"]["score_state"],
        "official_eligible": False,
    }
    stand_in = SimpleNamespace(
        terminal_receipt=SimpleNamespace(
            state_digest=entry["state_digest"], predictions_digest=_sha(predictions)
        )
    )
    bound = _retain_private_pack_binding(
        adapter, provider, regrade_id, stand_in, result
    )
    directory = _private_evaluation_directory(bound, regrade_id)
    write_once(
        directory / "regrade-provenance.json",
        _json(
            {
                "schema": "carbon.lean-recipe.regrade-provenance.v1",
                "kind": "COUNTED_GRADE" if counted else "REGRADE",
                "regrade_task_id": regrade_id,
                "origin_task_id": origin,
                "origin_entry_id": entry_id,
                "entry_id": result["entry_id"],
                "hotkey": owner,
                "state_digest": entry["state_digest"],
                "evaluation_pack_digest": snapshot.manifest_digest,
            }
        ),
    )
    evidence = {
        "inference_operation": operation,
        "inference_image_id": inference_image.image_id,
    }
    from carbon.scoring import dual_score, trust_pair_receipt

    # a self-trust candidate's repeat-pair receipts are read under its graded trust count (walk 1, 28 Nov 2026); a
    # pool-only version's failed gate is its verdict (model-eval ruling, 28 Nov 2026)
    with (
        trust_pair_receipt.accepting(
            trust_pair_receipt.graded_trust_outputs(artifacts)
        ),
        dual_score.gate_verdict_first(_pool_only_version(adapter)),
    ):
        regraded = _retain_selected_pack_evaluation(
            adapter,
            regrade_id,
            bound,
            artifacts,
            evidence,
            _Regrade(
                owner,
                recipe,
                origin,
                entry_id,
                promotion,
                exam_se,
                counted,
                (
                    _repeat_of(
                        adapter,
                        origin,
                        entry_id,
                        pool_store=pool_store,
                        artifact_directory=artifact_directory,
                        entry_directory=entry_directory,
                        runner=runner,
                    )
                    if counted and pool_store is not None
                    else None
                ),
                inference_image,
                file_as,
                graded_inference if type(graded_inference) is str else None,
            ),
            **({"pool_store": pool_store} if counted else {}),
        )
    return {**regraded, "regrade_of": entry_id, "regrade_task_id": regrade_id}


# the wrapper's signature is the regrade's own (the grade-entry checks read each entry's parameters: test_grade_claim_scan)
regrade_retained_entry.__signature__ = inspect.signature(_regrade_retained_entry)


def _graph_regrade_query(discovery, material, *, recipe=None):
    """The extra `_infer_state` arguments of a graph's source-free inference, the
    same as `reconstruct_and_infer_graph_public` builds them for the version's
    registered graph adapter (a test pins the two together)."""
    from carbon.development_session import direct_graph_construction_worker as worker
    from carbon.development_session.bundle_construction_worker import (
        _exact_numeric_dtype,
    )

    adapter_id = discovery.graph_adapter_for(discovery.info.challenge_key)
    if adapter_id is None:
        raise RetentionUnavailable("regrade_graph_adapter_unavailable")
    kit = material["construction_kit"]
    binding = {
        "challenge_id": kit["id"],
        "challenge_version": kit["version"],
        **{
            field: kit[field]
            for field in (
                "train_digest",
                "interface_digest",
                "construction_limits_digest",
            )
        },
    }
    limits = material["construction_limits_document"]
    block = limits.get("graph_training_adapter")
    if type(block) is not dict or block.get("id") != adapter_id:
        raise RetentionUnavailable("regrade_graph_adapter_unavailable")
    try:
        _loader, query, dtype = worker.registered_inference_contract(
            binding, limits, recipe=recipe
        )
    except ValueError as exc:
        raise RetentionUnavailable("regrade_graph_adapter_unavailable") from exc
    try:
        declared_dtype = output_dtype(material["interface_document"])
    except ValueError as exc:
        raise RetentionUnavailable("regrade_graph_adapter_unavailable") from exc
    if type(dtype) is not str or not _exact_numeric_dtype(dtype, declared_dtype):
        raise RetentionUnavailable("regrade_graph_adapter_unavailable")
    return query


def _graph_regrade_worker_evidence(
    origin_raw,
    *,
    provider,
    owner,
    identity,
    runner,
    graded,
    receipt_raw,
    predictions,
    timed_result,
    timed_raw,
    timed_identity,
    inference_image_id,
):
    """The regrade's own graph worker evidence: the origin's, with the inference
    this regrade ran (operation, receipt, predictions, the image it ran on and, for a
    real runner, its effective controls). The build (image_id / parent_image_id),
    state and submission are the origin's."""
    import base64

    from carbon.development_session import direct_graph_construction_worker as worker
    from carbon.development_session.bundle_construction_worker import (
        _private_controls_digest,
    )

    evidence = json.loads(origin_raw)
    evidence.update(
        inference_operation=graded.worker_operation,
        inference_image_id=inference_image_id,
        inference_receipt=json.loads(receipt_raw),
        predictions_digest=graded.predictions_digest,
        predictions_raw_base64=base64.b64encode(predictions).decode("ascii"),
    )
    if runner is None:
        evidence["inference_controls_digest"] = _private_controls_digest(
            provider.ledger,
            owner=owner,
            identity=identity,
            operation=graded.worker_operation,
            provenance=worker.INFERENCE_PROVENANCE,
        )
    if "timed_receipt" in evidence:
        if timed_result is None:
            # No batched timed query on this bank (a pool-graded version): none is claimed.
            del evidence["timed_receipt"]
            evidence.pop("timed_operation", None)
            evidence.pop("timed_controls_digest", None)
        else:
            evidence.update(
                timed_operation=timed_result.worker_operation,
                timed_receipt=json.loads(timed_raw),
            )
            # Controls belong to this new query, never the origin's operation.
            evidence.pop("timed_controls_digest", None)
            if runner is None:
                evidence["timed_controls_digest"] = _private_controls_digest(
                    provider.ledger,
                    owner=owner,
                    identity=timed_identity,
                    operation=timed_result.worker_operation,
                    provenance=worker.INFERENCE_PROVENANCE,
                )
    return _json(evidence)


def register_served_pack_source(
    adapter,
    submission_id: str,
    *,
    artifact_directory: Path,
    entry_directory: Path,
    trusted_job: dict,
    registration: dict,
    ordered_query_bytes: list[bytes],
    evaluation_version: str,
    hidden_store=None,
    fingerprint=None,
    expected_references_digest=None,
) -> dict:
    """Register source for an operator-selected already successful task."""
    from carbon.challenge_validator.lean_recipe import LeanRecipeAdapter

    if type(adapter) is not LeanRecipeAdapter or type(submission_id) is not str:
        raise TypeError("trusted served adapter and task identity required")
    snapshot = adapter.discovery.evaluation_pack_snapshot
    if (
        snapshot is None
        or adapter.discovery.evaluation_pack_digest != snapshot.manifest_digest
    ):
        raise RetentionUnavailable("evaluation_pack_not_selected")
    retained = retain_served_result(
        adapter,
        submission_id,
        artifact_directory=artifact_directory,
        entry_directory=entry_directory,
    )
    return _register_retained_pack_source(
        adapter,
        submission_id,
        retained,
        trusted_job=trusted_job,
        registration=registration,
        ordered_query_bytes=ordered_query_bytes,
        evaluation_version=evaluation_version,
        hidden_store=hidden_store,
        fingerprint=fingerprint,
        expected_references_digest=expected_references_digest,
    )


def _register_retained_pack_source(
    adapter,
    submission_id,
    retained,
    *,
    trusted_job,
    registration,
    ordered_query_bytes,
    evaluation_version,
    hidden_store=None,
    fingerprint=None,
    expected_references_digest=None,
):
    """Register actual v2 source bytes under an already retained private task.

    The selected pack comes from receiver admission, and reference rows and
    ScorePack are read again from its verified private roles. The returned
    source pin is read back from owner-only write-once custody; callers pass
    that registered value to the existing private ScoreLab binder.
    """
    from carbon.challenge_validator.evaluation_pack import PRIVATE_ROLES
    from carbon.challenge_validator.lean_recipe import LeanRecipeAdapter
    from carbon.development_session.data import write_once
    from carbon.scoring import dual_score
    from carbon.scoring.benchmark_evidence import physics_contract_identity
    from carbon.scoring.engine import ScoreEngine
    from carbon.scoring.private_evaluation_source import (
        PrivateEvaluationSourceRefused,
        build_pack_source_receipt,
    )
    from carbon.scoring.solver_benchmark_v3 import (
        BenchmarkScoreRefused,
        register_pack,
    )

    if type(adapter) is not LeanRecipeAdapter or type(submission_id) is not str:
        raise TypeError("trusted served adapter and task identity required")
    discovery = adapter.discovery
    snapshot = discovery.evaluation_pack_snapshot
    if snapshot is None or discovery.evaluation_pack_digest != snapshot.manifest_digest:
        raise RetentionUnavailable("evaluation_pack_not_selected")
    if retained.get("evaluation_pack_digest") != snapshot.manifest_digest:
        raise RetentionUnavailable("evaluation_pack_retention_changed")
    public_root = discovery.evaluation_pack_public_root
    private_root = discovery.evaluation_pack_private_root
    try:
        missing = snapshot.verify_available(
            public_root, private_root, hidden_store=hidden_store
        )
        if (
            set(missing["public"])
            & {"construction_kit", "interface", "train", "physics_contract"}
            or set(missing["private"]) & PRIVATE_ROLES
        ):
            raise RetentionUnavailable("evaluation_pack_roles_unavailable")
        # This caller only has the registered single-query, static-bank
        # contract. A dynamic bank needs its own Challenge-specific adapter.
        if (
            snapshot.run_bindings_required()
            or snapshot.private["case_bank"].get("kind") == "hidden_batch_store"
        ):
            raise RetentionUnavailable("evaluation_pack_bank_adapter_unavailable")
        train = snapshot.read_role(
            public_root, "public", "train", max_bytes=16 * 1024 * 1024
        )
        interface = snapshot.read_role(
            public_root, "public", "interface", max_bytes=65536
        )
        physics = snapshot.read_json_role(
            public_root, "public", "physics_contract", max_bytes=65536
        )
        case_bank = snapshot.read_role(
            private_root, "private", "case_bank", max_bytes=16 * 1024 * 1024
        )
        solver = snapshot.read_json_role(
            private_root, "private", "solver_evidence", max_bytes=65536
        )
        references = snapshot.read_json_role(
            private_root, "private", "reference_rows", max_bytes=16 * 1024 * 1024
        )
        score_document = snapshot.read_json_role(
            private_root, "private", "score_pack", max_bytes=65536
        )
    except RetentionUnavailable:
        raise
    except ValueError as exc:
        raise RetentionUnavailable("evaluation_pack_material_unavailable") from exc
    if type(references) is not list or type(registration) is not dict:
        raise RetentionUnavailable("evaluation_pack_reference_rows_invalid")
    reference_identity = registration.get("reference")
    if (
        type(trusted_job) is not dict
        or _sha(train) != trusted_job.get("train_digest")
        or _sha(interface) != trusted_job.get("interface_digest")
        or physics != trusted_job.get("physics_contract")
        or type(ordered_query_bytes) is not list
        or len(ordered_query_bytes) != 1
        or type(ordered_query_bytes[0]) is not bytes
        or case_bank != ordered_query_bytes[0]
        or type(reference_identity) is not dict
        or type(solver) is not dict
        or solver != reference_identity
    ):
        raise RetentionUnavailable("evaluation_pack_registered_material_mismatch")
    if type(score_document) is not dict:
        raise RetentionUnavailable("evaluation_pack_score_pack_invalid")
    declared_pack_digest = score_document.get("pack_digest")
    body = {key: value for key, value in score_document.items() if key != "pack_digest"}
    dual = score_document.get("schema") == dual_score.PACK_SCHEMA
    try:
        score_pack = dual_score.register_pack(body) if dual else register_pack(body)
    except (BenchmarkScoreRefused, dual_score.DualScoreRefused) as exc:
        raise RetentionUnavailable("evaluation_pack_score_pack_invalid") from exc
    if (
        declared_pack_digest is not None
        and declared_pack_digest != score_pack["pack_digest"]
    ):
        raise RetentionUnavailable("evaluation_pack_score_pack_invalid")
    if (
        score_pack["challenge"] != snapshot.challenge_id
        or (
            dual
            and score_pack["physics_contract_digest"]
            != physics_contract_identity(physics)["definition_digest"]
        )
        or (
            not dual
            and (
                score_pack["benchmark_registration_digest"]
                != registration.get("registration_digest")
                or score_pack["accuracy_ceiling"] is None
            )
        )
    ):
        raise RetentionUnavailable("evaluation_pack_score_pack_unready")
    entry_path = Path(retained["entry_path"])
    if (
        entry_path.is_symlink()
        or not entry_path.is_file()
        or entry_path.stat().st_size > 1024 * 1024
    ):
        raise RetentionUnavailable("evaluation_pack_entry_unavailable")
    try:
        entry = json.loads(entry_path.read_bytes())
    except (UnicodeError, ValueError) as exc:
        raise RetentionUnavailable("evaluation_pack_entry_unavailable") from exc
    if type(entry) is not dict or entry.get("entry_id") != retained["entry_id"]:
        raise RetentionUnavailable("evaluation_pack_entry_changed")
    try:
        prepared = build_pack_source_receipt(
            selected_pack=snapshot,
            entry=entry,
            trusted_job=trusted_job,
            registration=registration,
            references=references,
            ordered_query_bytes=ordered_query_bytes,
            evaluation_version=evaluation_version,
        )
    except PrivateEvaluationSourceRefused as exc:
        raise RetentionUnavailable("evaluation_pack_source_" + exc.code) from exc
    public_rule = None
    if not dual:
        try:
            public_rule = ScoreEngine.public_solver_benchmark_rule_v3(
                registration, score_pack
            )
        except BenchmarkScoreRefused as exc:
            raise RetentionUnavailable("evaluation_pack_public_rule_invalid") from exc
    directory = _private_evaluation_directory(retained, submission_id)
    source_path = directory / "evaluation-source-receipt.json"
    registration_path = directory / "evaluation-source-registration.json"
    try:
        write_once(source_path, prepared.raw)
        if source_path.is_symlink():
            raise ValueError("source receipt link")
        registered_sha256 = _sha(source_path.read_bytes())
        if registered_sha256 != prepared.sha256:
            raise ValueError("source receipt changed")
        write_once(
            registration_path,
            _json(
                {
                    "schema": "carbon.lean-recipe.private-source-registration.v2",
                    "task_id": submission_id,
                    "entry_id": retained["entry_id"],
                    "evaluation_pack_digest": snapshot.manifest_digest,
                    "source_receipt_sha256": registered_sha256,
                    "registration_digest": registration["registration_digest"],
                }
            ),
        )
    except (OSError, ValueError) as exc:
        raise RetentionUnavailable(
            "evaluation_pack_source_registration_unavailable"
        ) from exc
    return {
        "entry": entry,
        "retained": retained,
        "references": references,
        "score_pack": score_pack,
        "public_rule_definition": public_rule,
        "evaluation_source_receipt_raw": source_path.read_bytes(),
        "registered_source_receipt_sha256": registered_sha256,
        "expected_evaluation_pack_digest": snapshot.manifest_digest,
        "source_registration_path": registration_path,
    }
