"""One-time operator re-bind regrade of paid submissions onto a relaunched version's CLOSED door.

Owner RELAUNCH-REGRADE-ALL-5DEC-PAID-SUBMISSIONS-LEADER-IS-KING: the paid submissions of an exam closed for its grading
code are graded again on the relaunched version, and the true winners on the new code are paid. Nothing here scores:
each carried submission takes the door's normal admission, build, grade and crown path.

Two steps, one file between them:

1. ``prepare`` (operator, on the door host; READ-ONLY on the old door's root). For each submission id on the live-ops
   allow-list (any other id is refused), it reads the ORIGINAL submission: the OUTCOME row (hotkey, signed receipt),
   the kept hotkey-signed request (``submission_terms.sqlite3``; its sha256 is re-checked) and the graph upload the
   old door retained, immutable, when it admitted the task (``direct-task-sources``; its digest is re-checked against
   the task store and the recipe's ``submission_digest``). It writes one owner-only canonical request line per
   submission, oldest original submit first, with its provenance. Never the built package, never the mutable
   workspace.
2. ``apply`` (inside the relaunched door process, only while the door is closed to new submissions). Each request line
   is applied once per attempt: the recipe's ``challenge`` block (id, version, train/interface/limits digests) is the
   ONLY miner field replaced, with this door's (and ``output.interface_digest``, its copy, follows it in the same form,
   only when the two versions' graph interfaces are the same: `interface_compatible`); every other byte of
   the signed ``strategy_json`` is kept. A recipe the new version's limits refuse is turned away with that reason,
   never edited. The original graph bytes are staged into
   the owner's workspace for the admission (and the owner's own manifest put back after); the operator remedy's
   credit guard runs first on the OLD door's own recorded fee ledgers (an unspent credit is withdrawn; a redeemed one,
   or no ledger found, refuses), and once the regrade is admitted the original's settlement is consumed, so it never
   mints again (a credit and a free regrade are never both). It runs only while crowns are paused, so every regrade
   crown is decided by the sweep, oldest first, once the operator lifts the pause; its one limit bypass is the operator requeue's (`ExamCap.mark_requeued`); then the door's own fee-off
   admission (`DirectRecipeIntake._admit`) runs under the ORIGINAL hotkey. The attempt row's receipt carries the
   provenance: ``operator_rebind_of``, the original signed request's sha256, the original submit time and block, and
   the owner line. Outcomes are logged once per submission and attempt beside the request file; a retry (``--attempt``)
   leaves the earlier rows as the audit trail, and an id the door answered is never applied again.
"""

from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import json
import os
import re
import sqlite3
import stat
import sys
import threading
import time
from contextlib import closing
from pathlib import Path

SCHEMA = "carbon.relaunch-rebind-request.v1"
OWNER_LINE = "RELAUNCH-REGRADE-ALL-5DEC-PAID-SUBMISSIONS-LEADER-IS-KING"
APPLIED = "relaunch-rebind-applied.jsonl"
MAX_FILE_BYTES = 256 * 1024 * 1024
ENTRY_KEYS = frozenset(
    {
        "schema",
        "owner_line",
        "challenge_id",
        "operator_rebind_of",
        "hotkey",
        "original_request_sha256",
        "original_submit_utc",
        "original_receipt",
        "strategy_json",
        "graph_envelope",
        "old_root",
    }
)
#: the recipe block this tool re-binds; nothing else of the miner's recipe changes
CHALLENGE_BLOCK = (
    "id",
    "version",
    "train_digest",
    "interface_digest",
    "construction_limits_digest",
)
#: OPTIONAL request-line key: the retry attempt (an int, 2 to `MAX_ATTEMPT`; absent = attempt 1, so the first files read
#: as before). A line applies once per attempt; an id the door already answered with an OUTCOME is never applied again.
ATTEMPT = "attempt"
MAX_ATTEMPT = 99
_TASK_ID = re.compile(r"rtsk_[0-9a-f]{8,64}\Z")


def _attempt_ok(value):
    return type(value) is int and 1 <= value <= MAX_ATTEMPT


_SHA256 = re.compile(r"[0-9a-f]{64}\Z")


class RebindRefused(ValueError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


# -- prepare (old door root, read-only) -----------------------------------------------------------------------------


def read_allow_list(path, *, column="task_id") -> frozenset:
    """The live-ops allow-list: a TSV with a header naming ``column``; every value a submission id."""
    with open(path, encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle, delimiter="\t"))
    if not rows or column not in rows[0]:
        raise RebindRefused("rebind_allow_list_invalid")
    ids = [row[column] for row in rows]
    if not all(type(i) is str and _TASK_ID.fullmatch(i) for i in ids):
        raise RebindRefused("rebind_allow_list_invalid")
    return frozenset(ids)


def _read_only(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise RebindRefused("rebind_old_root_unreadable")
    return closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True))


def _owner_dir(old_root, hotkey):
    return Path(old_root) / "owners" / hashlib.sha256(hotkey.encode()).hexdigest()


def _retained_graph(old_root, hotkey, task_id, strategy):
    """The graph bytes the old door retained when it admitted ``task_id`` (`DirectDevelopmentTasksV3._retain_source`),
    checked against the task store's digest and the signed recipe's ``submission_digest``; None for a non-graph recipe.
    """
    from carbon.development_session.profile import digest
    from carbon.level4 import graph, staging

    source = strategy.get("source") if type(strategy) is dict else None
    if type(source) is not dict or source.get("kind") != "graph":
        return None
    owner = _owner_dir(old_root, hotkey)
    with _read_only(owner / "tasks" / "direct-tasks.sqlite3") as db:
        row = db.execute(
            "SELECT body, digest FROM direct_task_sources WHERE id=?", (task_id,)
        ).fetchone()
    if row is None or row[0] != b"" or type(row[1]) is not str:
        raise RebindRefused("rebind_graph_source_missing")
    path = (
        owner
        / "ledger"
        / "direct-task-sources"
        / (hashlib.sha256(task_id.encode("utf-8")).hexdigest() + ".json")
    )
    if path.is_symlink() or not path.is_file():
        raise RebindRefused("rebind_graph_source_missing")
    body = path.read_bytes()
    if digest(body) != row[1]:
        raise RebindRefused("rebind_graph_source_differs")
    try:
        submission, _manifest, _files = staging.from_envelope(json.loads(body))
    except (ValueError, graph.GraphRefused):
        raise RebindRefused("rebind_graph_source_differs") from None
    if submission != source.get("submission_digest"):
        raise RebindRefused("rebind_graph_source_differs")
    return body


def original_submission(old_root, task_id, challenge_id):
    """One request line's facts for ``task_id`` from the old door's root, or `RebindRefused`."""
    from carbon.challenge_validator.direct_intake import SUBMIT_TOOL
    from carbon.challenge_validator.submission_terms import RECORD_NAME
    from carbon.transport.models import parse_message

    with _read_only(Path(old_root) / "attempts.sqlite3") as db:
        row = db.execute(
            "SELECT hotkey, receipt FROM attempts WHERE submission_id=? AND kind='OUTCOME' "
            "ORDER BY seq LIMIT 1",
            (task_id,),
        ).fetchone()
    if row is None or type(row[0]) is not str:
        raise RebindRefused("rebind_no_admission")
    hotkey = row[0]
    try:
        receipt = json.loads(row[1])
        sequence, receipt_digest = receipt["sequence"], receipt["digest"]
        block = receipt["block"]
    except (TypeError, ValueError, KeyError):
        raise RebindRefused("rebind_receipt_unreadable") from None
    with _read_only(Path(old_root) / RECORD_NAME) as db:
        signed = db.execute(
            "SELECT receipt_digest, hotkey, challenge_id, request_sha256, request_body, recorded_utc "
            "FROM acceptance WHERE receipt_sequence=?",
            (sequence,),
        ).fetchone()
    if signed is None or signed[0] != receipt_digest or signed[1] != hotkey:
        raise RebindRefused("rebind_signed_request_missing")
    if signed[2] != challenge_id:
        raise RebindRefused("rebind_other_challenge")
    body = bytes(signed[4])
    if hashlib.sha256(body).hexdigest() != signed[3]:
        raise RebindRefused("rebind_signed_request_differs")
    try:
        message = parse_message(body)
    except Exception:  # noqa: BLE001 - any parse failure is the same refusal
        raise RebindRefused("rebind_signed_request_differs") from None
    fields = message["fields"]
    if message["tool"] != SUBMIT_TOOL or type(fields.get("strategy_json")) is not str:
        raise RebindRefused("rebind_signed_request_differs")
    try:
        strategy = json.loads(fields["strategy_json"])
    except ValueError:
        raise RebindRefused("rebind_signed_request_differs") from None
    graph = _retained_graph(old_root, hotkey, task_id, strategy)
    return {
        "operator_rebind_of": task_id,
        "hotkey": hotkey,
        "original_request_sha256": signed[3],
        "original_submit_utc": signed[5],
        "original_receipt": {
            "sequence": sequence,
            "digest": receipt_digest,
            "block": block,
        },
        "strategy_json": fields["strategy_json"],
        "graph_envelope": (
            None if graph is None else base64.b64encode(graph).decode("ascii")
        ),
    }


def old_fee_ledgers(old_root):
    """The fee ledgers the OLD door recorded in its own root (`submission_fee.record_ledger_location`) that exist as
    regular files. Never a path from a request line: a wrong path would open (and create) an empty ledger.
    """
    from carbon.challenge_validator.submission_fee import read_ledger_location

    recorded = read_ledger_location(old_root)
    if recorded is None:
        return []
    return [
        Path(path)
        for path in recorded["ledgers"]
        if not Path(path).is_symlink() and Path(path).is_file()
    ]


def prepare(old_root, allow_list, challenge_id, out, *, ids=None, attempt=1):
    """Write the request file ``out`` (owner-only, canonical JSON lines, oldest original submit first) for every
    allow-listed id, or only for ``ids`` (each of which must be on the list). Returns ``(written, refused)`` where
    ``refused`` maps an id to its refusal code. Reads the old root only; never overwrites ``out``. A paid door's root
    without a recorded, existing fee ledger refuses (``rebind_fee_ledger_missing``). ``attempt`` above 1 is a retry
    (`ATTEMPT`): its lines apply again beside the earlier attempts' log rows, which stay as the audit trail.
    """
    if not _attempt_ok(attempt):
        raise RebindRefused("rebind_attempt_invalid")
    listed = read_allow_list(allow_list)
    wanted = listed if ids is None else frozenset(ids)
    if not wanted <= listed:
        raise RebindRefused("rebind_not_listed")
    if not Path(old_root).is_absolute():
        raise RebindRefused("rebind_old_root_unreadable")
    if not old_fee_ledgers(old_root):
        raise RebindRefused("rebind_fee_ledger_missing")
    out = Path(out)
    if out.exists() or out.is_symlink():
        raise RebindRefused("rebind_request_file_exists")
    entries, refused = [], {}
    for task_id in sorted(wanted):
        try:
            facts = original_submission(old_root, task_id, challenge_id)
        except RebindRefused as refusal:
            refused[task_id] = refusal.code
            continue
        entries.append(
            {
                "schema": SCHEMA,
                "owner_line": OWNER_LINE,
                "challenge_id": challenge_id,
                "old_root": str(old_root),
                **facts,
                **({} if attempt == 1 else {ATTEMPT: attempt}),
            }
        )
    entries.sort(
        key=lambda e: (
            e["original_submit_utc"],
            e["original_receipt"]["sequence"],
            e["operator_rebind_of"],
        )
    )
    out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        for entry in entries:
            stream.write(_canonical(entry) + "\n")
    return len(entries), refused


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


# -- apply (inside the closed relaunched door) ----------------------------------------------------------------------


def rebound_strategy(strategy_json, kit) -> str:
    """The signed ``strategy_json`` with its ``challenge`` block replaced by ``kit``'s, and ``output.interface_digest``
    (a copy of the challenge interface digest, or its self-trust declaration form: `construction_recipe`) re-derived in
    the SAME form from the new interface digest. Every other key and value is the miner's, unchanged; an output digest
    in neither form is left as signed, so the recipe check refuses it as before."""
    from carbon.development_session.construction_recipe import (
        RecipeRefused,
        trust_declaration_digest,
    )

    try:
        strategy = json.loads(strategy_json)
    except (TypeError, ValueError):
        raise RebindRefused("rebind_strategy_invalid") from None
    if type(strategy) is not dict or type(strategy.get("challenge")) is not dict:
        raise RebindRefused("rebind_strategy_invalid")
    block = {key: kit[key] for key in CHALLENGE_BLOCK}
    rebound = {**strategy, "challenge": block}
    old, output = strategy["challenge"].get("interface_digest"), strategy.get("output")
    if type(output) is dict and type(old) is str:
        signed = output.get("interface_digest")
        try:
            if signed == old:
                rebound["output"] = {
                    **output,
                    "interface_digest": block["interface_digest"],
                }
            elif signed == trust_declaration_digest(old):
                rebound["output"] = {
                    **output,
                    "interface_digest": trust_declaration_digest(
                        block["interface_digest"]
                    ),
                }
        except RecipeRefused:
            pass  # not a digest: left as signed, refused by the recipe check
    return _canonical(rebound)


#: The graph route v2 Spec fields a carried recipe's old and new versions may differ in: the version's own identity and
#: Carbon's trainer (the relaunch's reason). Every other field must be equal: the SAME TRAIN bytes (``train_sha256``, so
#: the same columns in the same order), rows, inputs, outputs, self-trust width, dtype, layout, TRAIN use and adapter.
SPEC_MAY_DIFFER = frozenset({"version", "predecessor", "trainer"})


def _spec_fields(challenge_id, version):
    """The registered graph route v2 Spec of the version as a dict, or None when it has none."""
    import dataclasses

    from carbon.development_session import physical_graph_adapter_v2 as v2

    spec = v2.SPECS.get((challenge_id, version))
    return None if spec is None else dataclasses.asdict(spec)


def interface_compatible(strategy_json, kit):
    """Refuse (`RebindRefused`) a carried recipe whose old version's graph interface is not the new one's: their graph
    route v2 Specs must be equal outside `SPEC_MAY_DIFFER`, so the graph reads the same TRAIN columns in the same order
    and answers the same outputs and trust columns. ``rebind_interface_changed`` when they differ,
    ``rebind_interface_unknown`` when either version has no Spec. Only then may the output interface digest follow the
    new interface (`rebound_strategy`). The two versions' public interface documents are not compared: one exam's
    older version keeps an older document layout for the same TRAIN."""
    try:
        challenge = json.loads(strategy_json)["challenge"]
        old_id, old_version = challenge["id"], challenge["version"]
    except (TypeError, ValueError, KeyError):
        raise RebindRefused("rebind_strategy_invalid") from None
    if old_id != kit["id"]:
        raise RebindRefused("rebind_other_challenge")
    try:
        old = _spec_fields(old_id, old_version)
        new = _spec_fields(kit["id"], kit["version"])
    except Exception:  # noqa: BLE001 - an unreadable interface is never assumed equal
        raise RebindRefused("rebind_interface_unknown") from None
    if type(old) is not dict or type(new) is not dict:
        raise RebindRefused("rebind_interface_unknown")
    if set(old) != set(new) or any(
        old[k] != new[k] for k in old if k not in SPEC_MAY_DIFFER
    ):
        raise RebindRefused("rebind_interface_changed")


def read_requests(path):
    """The request file's lines, each checked for shape; the file must be owner-only and not a link."""
    path = Path(path)
    if not path.is_absolute() or path.is_symlink() or not path.is_file():
        raise RebindRefused("rebind_request_file_invalid")
    mode = path.stat().st_mode
    if os.name == "posix" and stat.S_IMODE(mode) & 0o077:
        raise RebindRefused("rebind_request_file_invalid")
    raw = path.read_bytes()
    if len(raw) > MAX_FILE_BYTES:
        raise RebindRefused("rebind_request_file_invalid")
    entries = []
    for line in raw.decode("utf-8").splitlines():
        entry = json.loads(line)
        if (
            type(entry) is not dict
            or set(entry) - {ATTEMPT} != ENTRY_KEYS
            or (
                ATTEMPT in entry
                and not (_attempt_ok(entry[ATTEMPT]) and entry[ATTEMPT] > 1)
            )
            or entry["schema"] != SCHEMA
            or entry["owner_line"] != OWNER_LINE
            or not _TASK_ID.fullmatch(str(entry["operator_rebind_of"]))
            or not _SHA256.fullmatch(str(entry["original_request_sha256"]))
            or type(entry["hotkey"]) is not str
            or type(entry["strategy_json"]) is not str
        ):
            raise RebindRefused("rebind_request_file_invalid")
        entries.append(entry)
    return entries


#: refusals that are the door's moment, not the submission's: the line stays pending and is tried again next pass
RETRY_CODES = frozenset(
    {
        "coldkey_submission_waiting",
        "hotkey_submission_waiting",
        "direct_receiver_stopping",
        "direct_provider_unavailable",
        "rebind_chain_unavailable",
    }
)


def _receipt(entry, block):
    original = entry["original_receipt"]
    return {
        "sequence": original["sequence"],
        "digest": original["digest"],
        # this door's finalized head: an old block would set a new exam key's first block in the past
        "block": block,
        "original_block": original["block"],
        "operator_rebind_of": entry["operator_rebind_of"],
        "original_request_sha256": entry["original_request_sha256"],
        "original_submit_utc": entry["original_submit_utc"],
        "owner_line": entry["owner_line"],
    }


def _validate(adapter, strategy_json):
    from carbon.challenge_validator.strict_json import parse_strategy
    from carbon.development_session.construction_recipe import RecipeRefused

    try:
        adapter.validate_strategy(
            parse_strategy(strategy_json, max_bytes=adapter.max_strategy_bytes)
        )
    except RecipeRefused as refused:
        raise RebindRefused(refused.code) from None
    except Exception:  # noqa: BLE001 - any other strategy refusal is the recipe's
        raise RebindRefused("rebind_recipe_refused") from None


def _predict(intake, submitted):
    from carbon.challenge_validator.submission_fee import predict_submission_id

    return predict_submission_id(intake, submitted)


def _void_credit(entry):
    """The operator remedy's credit guard (`submission_fee.remedy_refusal_for_root`, C7) on the OLD door's root: None
    when the regrade may run (an unspent credit was just withdrawn), else its refusal code. A root with no recorded,
    existing fee ledger refuses: a paid submission's ledger must be found, never created.
    """
    from carbon.challenge_validator.submission_fee import remedy_refusal_for_root

    if not old_fee_ledgers(entry["old_root"]):
        return "rebind_fee_ledger_missing"
    return remedy_refusal_for_root(entry["old_root"], entry["operator_rebind_of"])


def _consume_settlement(entry):
    """Once the regrade is admitted: the original's fee settlement is CONSUMED_TERMINAL in every old fee ledger (its
    remedy hold cleared), so no reconcile mints a credit for it again; the regrade is the remedy. Returns how many
    settlements were consumed."""
    from carbon.challenge_validator.submission_fee import FeeLedger

    task, consumed = entry["operator_rebind_of"], 0
    for path in old_fee_ledgers(entry["old_root"]):
        with _read_only(path) as db:
            ids = [
                row[0]
                for row in db.execute(
                    "SELECT settlement_id FROM fee_settlements "
                    "WHERE submission_id=? OR current_leaf_submission_id=?",
                    (task, task),
                )
            ]
        ledger = FeeLedger(path)
        for settlement in ids:
            ledger.mark_settlement_consumed(settlement)
            ledger.clear_remedy_hold(settlement)
            consumed += 1
    return consumed


def _mark_requeued(adapter, task_id):
    from carbon.challenge_validator.exam_cap import ExamCap

    ExamCap(adapter.ledger).mark_requeued(task_id)


def _stage_graph(intake, hotkey, envelope):
    """Put the original graph bytes into the owner's workspace; return the owner's earlier manifest (or None)."""
    from carbon.development_session.research_workspace import ResearchWorkspace
    from carbon.level4 import staging

    _digest, raw_manifest, files = staging.from_envelope(json.loads(envelope))
    intake._open_owner(hotkey)
    provider = intake.adapter._provider(hotkey)
    workspace = ResearchWorkspace(provider.ledger, hotkey)
    with intake._owner_lock(hotkey):
        earlier = None
        if workspace.current_digest(staging.WORKSPACE_MANIFEST) is not None:
            earlier = workspace.get(staging.WORKSPACE_MANIFEST)
        for name, body in staging.workspace(raw_manifest, files).items():
            workspace.put(name, body, expected_digest=workspace.current_digest(name))
    return workspace, earlier


def _restore_manifest(intake, hotkey, workspace, earlier):
    from carbon.level4 import staging

    if earlier is None:
        return
    with intake._owner_lock(hotkey):
        name = staging.WORKSPACE_MANIFEST
        workspace.put(name, earlier, expected_digest=workspace.current_digest(name))


def apply_one(intake, entry):
    """Admit one request line on this closed door: ``(kind, code, new_task_id)``. Never edits a miner choice."""
    from carbon.challenge_validator.interface import Submission

    if not getattr(intake, "closed_to_new_submissions", False):
        return "REFUSED", "rebind_door_open", None
    if entry["challenge_id"] != intake.challenge.challenge_id:
        return "REFUSED", "rebind_other_challenge", None
    adapter = intake.adapter
    try:
        interface_compatible(entry["strategy_json"], adapter._kit)
        strategy_json = rebound_strategy(entry["strategy_json"], adapter._kit)
        _validate(adapter, strategy_json)
    except RebindRefused as refused:
        return "REFUSED", refused.code, None
    snapshot = intake.window.latest()
    if snapshot is None:
        return "UNAVAILABLE", "rebind_chain_unavailable", None
    submitted = Submission(
        hotkey=entry["hotkey"],
        receipt=_receipt(entry, snapshot.finalized_block),
        challenge_id=intake.challenge.challenge_id,
        challenge_version=intake.challenge.version,
        strategy_json=strategy_json,
        contract_digest=adapter.contract_digest,
    )
    predicted = _predict(intake, submitted)
    if predicted is None:
        return "REFUSED", "rebind_recipe_refused", None
    refused = _void_credit(entry)
    if refused is not None:
        return "REFUSED", refused, None
    staged = None
    if entry["graph_envelope"] is not None:
        envelope = base64.b64decode(entry["graph_envelope"], validate=True)
        staged = _stage_graph(intake, entry["hotkey"], envelope)
    try:
        _mark_requeued(adapter, predicted)
        result = intake._admit(submitted)
    finally:
        if staged is not None:
            _restore_manifest(intake, entry["hotkey"], *staged)
    outcome = result.get("outcome") if type(result) is dict else None
    new_task = outcome.get("submission_id") if type(outcome) is dict else None
    if result.get("kind") == "OUTCOME" and new_task is not None:
        # the regrade is admitted: the original's settlement never mints again (a credit and a regrade, never both)
        try:
            _consume_settlement(entry)
        except Exception:  # noqa: BLE001
            # the admission stands; the operator sees it in the applied log
            return "OUTCOME", "rebind_settlement_not_consumed", new_task
    return result.get("kind"), result.get("code"), new_task


def crowns_paused(pause_dir) -> bool:
    """The operator's crown pause (`operator_pause`) in the pool store's directory: the regrade's grades are filed as
    paused crowns and decided by the sweep, oldest first, once the operator lifts it."""
    from carbon.challenge_validator import operator_pause

    if pause_dir is None:
        return False
    return operator_pause.read(pause_dir)[operator_pause.CROWNS_PAUSED] is True


def apply_pending(intake, path, *, pause_dir, log=None) -> int:
    """Apply every request line not yet applied (each once); returns how many are still pending (a `RETRY_CODES`
    refusal, or every line while crowns are not paused). On a door open to new submissions nothing is applied and 0
    is returned. Never raises."""
    try:
        if not getattr(intake, "closed_to_new_submissions", False):
            raise RebindRefused("rebind_door_open")
        entries = read_requests(path)
    except Exception as failure:  # noqa: BLE001 - the door goes on
        _note(log, "relaunch_rebind_refused", code=getattr(failure, "code", "invalid"))
        return 0
    if not crowns_paused(pause_dir):
        _note(log, "relaunch_rebind_waiting", code="rebind_crowns_not_paused")
        return len(entries)
    applied = Path(path).parent / APPLIED
    # final rows by (id, attempt): a row without an attempt is attempt 1. The log is only appended: an earlier
    # attempt's refusals stay as the audit trail, and an id the door answered (OUTCOME) is never applied again
    done, answered = set(), set()
    if applied.is_file():
        for line in applied.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row.get("final"):
                done.add((row.get("operator_rebind_of"), row.get(ATTEMPT, 1)))
            if row.get("kind") == "OUTCOME":
                answered.add(row.get("operator_rebind_of"))
    pending = 0
    for entry in entries:
        attempt = entry.get(ATTEMPT, 1)
        if (
            entry["operator_rebind_of"] in answered
            or (entry["operator_rebind_of"], attempt) in done
        ):
            continue
        try:
            kind, code, new_task = apply_one(intake, entry)
        except Exception as failure:  # noqa: BLE001 - one line only
            kind, code, new_task = "FAILED_INFRA", type(failure).__name__, None
        final = code not in RETRY_CODES and kind != "FAILED_INFRA"
        pending += 0 if final else 1
        with open(applied, "a", encoding="utf-8") as out:
            out.write(
                _canonical(
                    {
                        "operator_rebind_of": entry["operator_rebind_of"],
                        ATTEMPT: attempt,
                        "hotkey": entry["hotkey"],
                        "original_request_sha256": entry["original_request_sha256"],
                        "original_submit_utc": entry["original_submit_utc"],
                        "owner_line": entry["owner_line"],
                        "kind": kind,
                        "code": code,
                        "new_task": new_task,
                        "final": final,
                        "at_ns": time.time_ns(),
                    }
                )
                + "\n"
            )
        if final:
            done.add((entry["operator_rebind_of"], attempt))
        if kind == "OUTCOME":
            answered.add(entry["operator_rebind_of"])
    _note(log, "relaunch_rebind_pass", pending=pending)
    return pending


def _note(log, event, **fields):
    if log is not None:
        log(event, **fields)


def start(intake, path, *, pause_dir, interval=60.0, sleep=time.sleep, log=None):
    """At door start: refuse unless the door is closed to new submissions and crowns are paused, then ONE daemon
    thread applies the request file until nothing is pending (`apply_pending`)."""
    if not getattr(intake, "closed_to_new_submissions", False):
        raise RebindRefused("rebind_door_open")
    if not crowns_paused(pause_dir):
        raise RebindRefused("rebind_crowns_not_paused")
    read_requests(path)

    def run():
        while apply_pending(intake, path, pause_dir=pause_dir, log=log):
            sleep(interval)

    thread = threading.Thread(target=run, name="relaunch-rebind", daemon=True)
    thread.start()
    return thread


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--old-root", required=True)
    parser.add_argument("--allow-list", required=True)
    parser.add_argument("--challenge-id", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--id", action="append", dest="ids")
    parser.add_argument("--attempt", type=int, default=1)
    args = parser.parse_args(argv)
    written, refused = prepare(
        args.old_root,
        args.allow_list,
        args.challenge_id,
        args.out,
        ids=args.ids,
        attempt=args.attempt,
    )
    print(_canonical({"written": written, "refused": refused}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
