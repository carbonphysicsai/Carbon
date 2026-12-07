"""Why a direct task ended FAILED_INFRA: a closed stage and reason code, plus a
bounded, sanitized diagnostic tail (Lead, 2026-10-24: "a FAILED_INFRA with no
evidence is itself a bug").

OPERATOR-ONLY. The record is retained beside the task and read through
`private_infra_diagnosis`; no miner or public surface returns it, and the public
receipt keeps its closed `InfrastructureFailureClass`. The tail carries only
what Carbon's own code or the worker's private diagnostic wrote about the
failed step: printable ASCII, long hex or base64-looking runs masked, the last
`TAIL_CHARS` kept. It is never exam data, but treat it as private anyway.
"""

from __future__ import annotations

import os
import re
import traceback

from carbon.reconstruction.worker.model import WorkerFailure

SCHEMA = "carbon.direct-infra-diagnosis.v1"
TAIL_CHARS = 2048
#: Where in the task the failure arose.
STAGES = frozenset(
    {
        "dependency_check",  # the admitted image or source no longer matches
        "provision",  # staging the library overlay or source
        "prep",
        "build",
        "inference",
        "orchestration",  # the task runner itself, no child blamed
        "restart_reconcile",  # a restart found a running task with dead children
    }
)
#: Why: a worker code (the closed `WorkerCode` values) or one of these.
REASONS = frozenset(
    {
        "dependency_unavailable",
        "host_io_error",
        "custody_or_state_invalid",
        "timeout",
        "child_infrastructure_failed",
        "worker_lost",
        "unclassified_internal",
        "graph_decision",  # a Carbon graph decision, not an exception
    }
)
_MASKS = (
    (re.compile(r"[0-9A-Fa-f]{32,}"), "<hex>"),
    (re.compile(r"[A-Za-z0-9+/_-]{40,}={0,2}"), "<b64>"),
)


def sanitize_tail(raw) -> str:
    """The last `TAIL_CHARS` of ``raw`` (bytes or str) as printable ASCII with
    long hex and base64-looking runs masked."""
    if isinstance(raw, bytes):
        text = raw.decode("ascii", errors="replace")
    else:
        text = str(raw)
    text = "".join(c if 32 <= ord(c) < 127 or c == "\n" else "?" for c in text)
    for pattern, mask in _MASKS:
        text = pattern.sub(mask, text)
    return text[-TAIL_CHARS:]


def reason_for(error) -> str:
    """A closed reason code for ``error`` (never a message)."""
    if isinstance(error, WorkerFailure):
        return error.code.value
    if isinstance(error, TimeoutError):
        return "timeout"
    if isinstance(error, OSError):
        return "host_io_error"
    if isinstance(error, ValueError):
        return "custody_or_state_invalid"
    return "unclassified_internal"


def tail_for(error) -> str:
    """The sanitized tail for ``error``: the worker's private diagnostic, else
    the exception's type and message."""
    if isinstance(error, WorkerFailure) and error.private_diagnostic:
        return sanitize_tail(error.private_diagnostic)
    if error is None:
        return ""
    return sanitize_tail(f"{type(error).__name__}: {error}")


def traceback_for(error) -> str:
    """The sanitized tail of ``error``'s formatted traceback (frames, source
    lines and the final message): the step it was raised in."""
    if error is None or getattr(error, "__traceback__", None) is None:
        return ""
    return sanitize_tail(
        "".join(traceback.format_exception(type(error), error, error.__traceback__))
    )


def raised_at(error) -> str:
    """``file:line:function`` of the innermost frame, or an empty string."""
    frames = traceback.extract_tb(getattr(error, "__traceback__", None))
    if not frames:
        return ""
    last = frames[-1]
    # Carbon's own file and function names, not data: keep them readable
    # (a long snake_case name must not be masked as base64-looking).
    place = f"{os.path.basename(last.filename)}:{last.lineno}:{last.name}"
    return "".join(c if 32 <= ord(c) < 127 else "?" for c in place)[:160]


def diagnosis(
    stage,
    reason,
    tail="",
    child_states=(),
    error=None,
) -> dict:
    """A validated diagnosis, or ValueError: stage and reason are closed.
    ``error`` adds where it was raised and the sanitized traceback tail."""
    states = [s for s in child_states]
    if (
        stage not in STAGES
        or not (reason in REASONS or reason.startswith("reconstruction.worker."))
        or type(tail) is not str
        or len(tail) > TAIL_CHARS
        or any(s is not None and type(s) is not str for s in states)
    ):
        raise ValueError("infrastructure diagnosis malformed")
    return {
        "failed_stage": stage,
        "reason_code": reason,
        "child_states": states,
        "tail": tail,
        "raised_at": raised_at(error),
        "traceback": traceback_for(error),
    }


def stage_of(child_states, provisioning=False) -> str:
    """The stage a failure arose in from the children's ledger states
    (build, inference, then prep) and whether provisioning was under way."""
    if provisioning:
        return "provision"
    for index, name in enumerate(("build", "inference", "prep")):
        if index < len(child_states) and child_states[index] == "FAILED_INFRA":
            return name
    return "orchestration"


# --- failure classes (owner P0, 20 Nov 2026: "better failure labels and explanations"; V2 FAILURE_LABELS_RULING_20261120) ---
# A FAILED_INFRA task's closed CLASS, read from its retained diagnosis (stage, reason, where raised, sanitized tail), so
# every record classifies, old ones included, and nothing stored changes. Live 116, 20 Nov: 270 of 343 FAILED_INFRA were
# one catch-all ("build / reconstruction.worker.runtime.failed"): 255 build walls reached on a box shared by other
# builds, 14 lost box links, 1 killed command; none was the recipe's. Every class here is CARBON-SIDE (the ruling's
# section 1): a recipe-side failure is never FAILED_INFRA. It ends through the existing recipe-side paths (the candidate's
# own program failure, FAILED_MINER, and the quiet-box wall stop WORKER_WALL_LIMIT_REACHED), charged and counted as those
# are today, and a NEW recipe-side code needs a closed detector on structured fields with positive and look-alike Runner
# fixtures (never text matching alone). Unknown = Carbon's: one automatic re-run, then the owed path with an alert.

#: Carbon's side, re-run automatically within owner D16's caps (`lean_recipe.BUILD_CODE_RETRIES`), owed after the cap.
CARBON_CLASSES = frozenset(
    {
        "carbon_build_wall_busy_host",
        "carbon_inference_wall_busy_host",
        "carbon_box_link_lost",
        "carbon_worker_killed",
        "carbon_docker_command_timeout",
        "carbon_box_unavailable",
        "carbon_dependency_unavailable",
        "carbon_construction_deadline",
        "carbon_restart_lost",
        "carbon_state_conflict",
        "carbon_cleanup_uncertain",
        # a build refused only because its build-pipeline inference hit the door's CPU worker wall (`lean_recipe`)
        "carbon_cpu_worker_wall",
        # owner BUILD-WALL-FULL-648-FROM-PROGRAM-START-REBUILD-3: Carbon's setup outran its allowance, so a candidate
        # program stopped before its whole published wall (`research_carrier.PROGRAM_SETUP_SLOW_CODE`)
        "carbon_program_setup_slow",
    }
)
#: Recipe-side classes of a FAILED_INFRA record: none (see above; a detector head adds one with its fixtures).
RECIPE_CLASSES = frozenset()
#: Carbon's side, NEVER rebuilt automatically (Lead 20669, option A): a graph build whose first attempt Carbon's GPU
#: compiler (XLA:GPU) refused, so it was rebuilt once with Carbon's compiler setting
#: (`remote_gpu_build.BUILD_PRELUDE`), reached its time limit during that rebuild. The refused attempt was Carbon's,
#: so the wall stop is too: credited, no spot used. A rebuild would refuse and run out of time the same way.
GPU_COMPILE_RETRY_WALL = "carbon_gpu_compile_retry_wall"
#: Owner BUILD-WALL-FREE-NO-REBUILD (5 Dec 2026): a build on Carbon's GPU build machine stopped at its time limit on a
#: version whose wall is never the candidate's (Motor 1.9, RB 2.0, AI Chip Cooling 1.0: MOTOR19-BUILD-WALL, D19 O2), on a
#: box that was quiet and observed (`research_carrier.OWNER_FREE_WALL`): credited, slot back, never rebuilt. A busy or
#: contended box keeps carbon_build_wall_busy_host and its one rebuild.
BUILD_WALL_CREDITED = "carbon_build_wall_credited"
NO_REBUILD_CLASSES = frozenset({GPU_COMPILE_RETRY_WALL, BUILD_WALL_CREDITED})
#: The carrier's code for a candidate program stopped early by Carbon's slow setup (one rebuild, in `CARBON_CLASSES`).
PROGRAM_SETUP_SLOW = "carbon_program_setup_slow"
#: Anything else: Carbon's (invariant 7) but not proven, so never rebuilt automatically (owner G-LEAD-10).
UNCLASSIFIED = "carbon_unclassified"
CLASSES = CARBON_CLASSES | NO_REBUILD_CLASSES | RECIPE_CLASSES | {UNCLASSIFIED}
#: OWNER G-LEAD-10 (20 Nov 2026, "Go with the table"), replacing the 3x requeue + D16 cap for builds: automatic rebuilds a
#: class gets in one task's chain. A proven Carbon-side failure: exactly ONE, on a healthy box, skipped if the miner
#: submitted since; unknown: none (the miner may resubmit, its spot returned); recipe-side: none (its spot used).
RETRIES = {**{name: 1 for name in CARBON_CLASSES}, UNCLASSIFIED: 0}
RETRIES.update({name: 0 for name in RECIPE_CLASSES})
RETRIES.update({name: 0 for name in NO_REBUILD_CLASSES})
_OURS_NEXT = "Nothing to do: Carbon rebuilds it once. This attempt used none of your daily allowance."
_AUTO = "rebuilt once automatically on a Carbon machine that is not busy, unless you submit again first"
#: The miner's table (the ruling's section 4), one row per class: what happened (one sentence, a public cause class:
#: never a host, path, id or log text), whose side, charged or not, what to do next, retried or owed.
FAILURE_TABLE = {
    "carbon_build_wall_busy_host": (
        "Your build reached its time limit because Carbon's build machine was busy with other builds.",
        _AUTO,
    ),
    "carbon_inference_wall_busy_host": (
        "Your model's inference reached its time limit because Carbon's machine was busy.",
        _AUTO,
    ),
    "carbon_box_link_lost": (
        "Carbon lost its connection to the build machine during your build.",
        _AUTO,
    ),
    "carbon_worker_killed": (
        "Carbon stopped the worker running your build (a restart or maintenance).",
        _AUTO,
    ),
    "carbon_docker_command_timeout": (
        "A Carbon container command did not answer in time during your build.",
        _AUTO,
    ),
    "carbon_box_unavailable": (
        "No Carbon build machine was available to run your build.",
        _AUTO,
    ),
    "carbon_dependency_unavailable": (
        "A Carbon image or file your build needs was not available.",
        _AUTO,
    ),
    "carbon_construction_deadline": (
        "Your build and inference ran out of their combined time on a busy Carbon machine.",
        _AUTO,
    ),
    "carbon_restart_lost": (
        "Carbon restarted while your build ran and could not recover it.",
        _AUTO,
    ),
    "carbon_state_conflict": (
        "Carbon's own records for your build did not agree, so Carbon stopped it.",
        _AUTO,
    ),
    "carbon_cleanup_uncertain": (
        "Carbon could not confirm the cleanup after your build.",
        _AUTO,
    ),
    "carbon_cpu_worker_wall": (
        "Your model's check inference reached its time limit on Carbon's CPU worker, which is too slow for it.",
        _AUTO,
    ),
    PROGRAM_SETUP_SLOW: (
        "Carbon's machine took too long to set up your build or inference, so it stopped before your full time limit.",
        _AUTO,
    ),
    # owner's words, approved verbatim (owner line GPU-COMPILE-RETRY-WALL-MINER-WORDS)
    GPU_COMPILE_RETRY_WALL: (
        (
            "Carbon's GPU build machine could not compile one of Carbon's own training steps for your graph, "
            "so Carbon rebuilt it with a safer compiler setting, and that rebuild ran out of time. This is Carbon's failure."
        ),
        "Not rebuilt automatically: a rebuild would run out of time the same way.",
    ),
    # owner's words, approved verbatim (owner line BUILD-WALL-CREDITED-MINER-WORDS)
    BUILD_WALL_CREDITED: (
        (
            "Your build reached its time limit on Carbon's GPU build machine while the machine was not busy. "
            "For this exam a build stopped at its time limit is never counted against you."
        ),
        "Not rebuilt automatically: a rebuild would most likely run out of time the same way.",
    ),
    UNCLASSIFIED: (
        "Your build failed and Carbon could not tell why, so it is treated as Carbon's failure.",
        "not rebuilt automatically",
    ),
}
#: The next step of a class whose miner resubmits (unknown): its own words.
_RESUBMIT_NEXT = "Resubmit your recipe when you are ready. This attempt used none of your daily allowance."
#: The next step of a class whose rebuild would end the same way (owner line GPU-COMPILE-RETRY-WALL-MINER-WORDS).
_RETRY_WALL_NEXT = (
    "Nothing was charged and this used none of your daily allowance. A smaller graph that trains faster fits the "
    "time limit with Carbon's rebuild."
)
#: The next step of `BUILD_WALL_CREDITED` (owner line BUILD-WALL-CREDITED-MINER-WORDS).
_WALL_CREDITED_NEXT = (
    "Nothing was charged and this used none of your daily allowance. Make the build train faster "
    "(fewer steps or a smaller graph) so it fits the time limit."
)
#: The next step of each class whose rebuild would end the same way.
_NO_REBUILD_NEXT = {
    GPU_COMPILE_RETRY_WALL: _RETRY_WALL_NEXT,
    BUILD_WALL_CREDITED: _WALL_CREDITED_NEXT,
}
#: The one plain-English line per class.
EXPLANATIONS = {name: row[0] for name, row in FAILURE_TABLE.items()}
#: The closed keys of a public failure row (the ruling's section 4 columns): nothing else is ever served.
PUBLIC_ROW_KEYS = (
    "code",
    "what_happened",
    "side",
    "charged",
    "next_step",
    "retried_or_owed",
)


#: G-LEAD-10 row 1, RECIPE CRASHED at the build (V2 REV 2 s5: the closed code, the plain line, "your spot was used"): the
#: one recipe-side public row, served for a REFUSED build whose daily spot was filed (`lean_recipe.RECIPE_SPOT_CODE`).
#: Not a FAILED_INFRA class (never in `CLASSES` or the miner error table's Carbon rows): the build's own failure code,
#: observation and public limit stay in the reply's ``failure`` as today.
RECIPE_SPOT_ROW = {
    "code": "recipe_build_failed",
    "what_happened": "Your recipe's own program failed during its build (its failure code and observation are above).",
    "side": "yours",
    "charged": True,
    "next_step": "Fix the recipe and resubmit. Your spot was used: this attempt counts as one of your daily graded exams.",
    "retried_or_owed": "not rebuilt",
}


def recipe_spot_row():
    """A copy of `RECIPE_SPOT_ROW` (the closed `PUBLIC_ROW_KEYS`, in order)."""
    return {key: RECIPE_SPOT_ROW[key] for key in PUBLIC_ROW_KEYS}


def public_row(failure_class):
    """The closed public row of ``failure_class`` (`PUBLIC_ROW_KEYS`), or None for a name not in `CLASSES`."""
    if failure_class not in FAILURE_TABLE:
        return None
    what, retried = FAILURE_TABLE[failure_class]
    return {
        "code": failure_class,
        "what_happened": what,
        "side": "carbon",
        "charged": False,
        "next_step": (
            _RESUBMIT_NEXT
            if failure_class == UNCLASSIFIED
            else _NO_REBUILD_NEXT.get(failure_class, _OURS_NEXT)
        ),
        "retried_or_owed": retried,
    }


_LINK_LOST = (
    "dial-stdio",
    "Broken pipe",
    "BrokenPipeError",
    "Connection reset",
    "remote_gpu_build_unhealthy",
)
_BOX_UNAVAILABLE = (
    "remote_gpu_build_no_box",
    "remote_gpu_build_no_proven_box",
    "remote_gpu_build_slots_busy",
)
_EXIT = re.compile(r"(?:^|\n)exit=([0-9]{1,3})\n")


def classify(record) -> str:
    """The closed class (`CLASSES`) of a retained diagnosis record, `UNCLASSIFIED` for anything not recognised (or not a
    record). Deterministic from the record alone. Every class is Carbon's: this only names WHICH Carbon failure.
    """
    if type(record) is not dict:
        return UNCLASSIFIED
    stage = record.get("failed_stage")
    reason = record.get("reason_code")
    tail = record.get("tail") if type(record.get("tail")) is str else ""
    if GPU_COMPILE_RETRY_WALL in tail:
        # the carrier's own code for a wall stop after Carbon's flagged rebuild (`remote_gpu_build.RETRY_WALL_CODE`)
        return GPU_COMPILE_RETRY_WALL
    if BUILD_WALL_CREDITED in tail:
        # the carrier's code for an owner-rule wall stop on a quiet GPU box (`research_carrier.OWNER_FREE_WALL`)
        return BUILD_WALL_CREDITED
    if PROGRAM_SETUP_SLOW in tail:
        # the carrier's code for a program stopped before its whole wall by Carbon's slow setup (`PROGRAM_SETUP_SLOW_CODE`)
        return PROGRAM_SETUP_SLOW
    if any(marker in tail for marker in _LINK_LOST):
        return "carbon_box_link_lost"
    if "stream command timed out" in tail:
        if stage == "build":
            return "carbon_build_wall_busy_host"
        if stage == "inference":
            return "carbon_inference_wall_busy_host"
    if "bounded command timed out" in tail:
        return "carbon_docker_command_timeout"
    if any(marker in tail for marker in _BOX_UNAVAILABLE):
        return "carbon_box_unavailable"
    if "construction_total_deadline_reached" in tail:
        return "carbon_construction_deadline"
    exited = _EXIT.search(tail)
    if exited is not None and int(exited.group(1)) in (137, 143):
        return "carbon_worker_killed"
    if stage == "dependency_check" or reason == "dependency_unavailable":
        return "carbon_dependency_unavailable"
    if stage == "restart_reconcile":
        return "carbon_restart_lost"
    if reason == "reconstruction.worker.cleanup.uncertain":
        return "carbon_cleanup_uncertain"
    if reason == "reconstruction.worker.infrastructure.unavailable":
        return "carbon_box_unavailable"
    if reason == "custody_or_state_invalid":
        return "carbon_state_conflict"
    return UNCLASSIFIED
