"""REG-UNAVAILABLE A2 (TL 4 Nov 03:14-03:44; Validator 03:15, 05:17): the one-shot operator tools of
`challenge_validator.infra_requeue` and the receiver's own `ExamCap.release_undelivered`.

Claims:
- ``list`` regenerates the stuck list from the door's own markers and ledger (never a frozen file), split by arrival.
- ``requeue`` hands only FAILED, registration-caused, never-charged tasks back to the receiver's REAL auto-grader, once
  (attempt 2, same task identity, its own row reused: no new slot); a graded task is NEVER re-queued; a dry run changes
  nothing; a task already given back as FAILED_INFRA is left to the door's fresh-rerun path.
- ``release`` frees one COUNTED slot only through `ExamCap.release_undelivered`, keeps the row and its prior state as
  history, never regrades, and refuses when the grade was delivered (marker or Ladder).
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from types import SimpleNamespace

import pytest

A, B, C, D, E, F = ("rtsk_" + c * 64 for c in "abcdef")
HOTKEY = "5" + "1" * 47
EXAM = "sha256:" + "e" * 64
#: 3 Nov 2026 00:00Z, the default split, in ns.
SPLIT_NS = 1_793_664_000 * 10**9
CAUSE = "direct_provider_registration_unavailable"
CONTRACT = "sha256:" + "c" * 64
PACK = "sha256:" + "a" * 64


@pytest.fixture(autouse=True)
def served(monkeypatch):
    """The door's served contract for its Challenge (the code registry, patched to the fixture's)."""
    from carbon.reconstruction import served_recipe_contract

    monkeypatch.setattr(
        served_recipe_contract,
        "registered",
        lambda cid, version: SimpleNamespace(digest=CONTRACT),
    )


def _root(tmp_path):
    from carbon.challenge_validator.exam_cap import ExamCap
    from carbon.challenge_validator.ledger import AttemptLedger

    root = tmp_path / "receiver"
    root.mkdir(mode=0o700)
    os.chmod(root, 0o700)
    ledger = AttemptLedger(root / "attempts.sqlite3")
    ExamCap(ledger)  # the exam tables
    # As the receiver writes it (data.write_once): canonical bytes, owner-only.
    from carbon.development_session.data import write_once
    from carbon.development_session.profile import canonical

    write_once(
        root / "receiver-binding.json",
        canonical(
            {
                "challenge": {"id": "f02", "version": "2.5"},
                "evaluation_pack_digest": PACK,
            }
        ),
    )
    return root, ledger


def _recipe(name, n=0):
    """A valid graph ConstructionRecipe document; ``name`` picks its graph, ``n`` its configuration."""
    digest = "sha256:" + hashlib.sha256(str(name).encode()).hexdigest()
    zero = "sha256:" + "0" * 64
    return {
        "schema": "carbon.construction-recipe.v1",
        "challenge": {
            "id": "f02",
            "version": "2.5",
            "train_digest": zero,
            "interface_digest": zero,
            "construction_limits_digest": zero,
        },
        "source": {"kind": "graph", "submission_digest": digest},
        "procedure": {
            "entrypoint": None,
            "configuration": {"n": n},
            "train_use": {"cases": "all"},
            "initial_state": None,
        },
        "output": {"format": "carbon.numeric-graph.v1", "interface_digest": zero},
    }


def _store(root, task, recipe, *, pack=PACK, hotkey=HOTKEY):
    """The task's row in its owner's store (a real canonical request), the owner bound to ``pack``."""
    from carbon.registry.model import ChallengeKey
    from carbon.research import DirectStartTaskRequestV3, canonical_bytes

    directory = root / "owners" / hashlib.sha256(hotkey.encode()).hexdigest()
    (directory / "ledger").mkdir(parents=True, exist_ok=True)
    (directory / "tasks").mkdir(parents=True, exist_ok=True)
    campaign = sqlite3.connect(directory / "ledger" / "campaign.sqlite3")
    campaign.execute(
        "CREATE TABLE IF NOT EXISTS campaign(id INTEGER PRIMARY KEY, manifest TEXT)"
    )
    campaign.execute(
        "INSERT OR REPLACE INTO campaign VALUES(1, ?)",
        (json.dumps({"receiver_binding": {"evaluation_pack_digest": pack}}),),
    )
    campaign.commit()
    campaign.close()
    digest = "sha256:" + "0" * 64
    request = DirectStartTaskRequestV3(
        ChallengeKey("f02", "2.5"),
        "lean-recipe-" + task[5:],
        recipe,
        *([digest] * 8),
    )
    tasks = sqlite3.connect(directory / "tasks" / "direct-tasks.sqlite3")
    tasks.execute(
        "CREATE TABLE IF NOT EXISTS direct_tasks(id TEXT PRIMARY KEY, request BLOB)"
    )
    tasks.execute(
        "INSERT INTO direct_tasks VALUES(?,?)", (task, canonical_bytes(request))
    )
    tasks.commit()
    tasks.close()


def _arrived(ledger, task, *, at_ns=SPLIT_NS + 10**9, block=7_200, contract=CONTRACT):
    with ledger._db() as db:
        db.execute(
            "INSERT INTO attempts(at_ns, kind, hotkey, contract_digest, receipt, submission_sha256, "
            "submission_id) VALUES(?, 'OUTCOME', ?, ?, ?, 'sha256:s', ?)",
            (at_ns, HOTKEY, contract, json.dumps({"block": block}), task),
        )


def _row(ledger, task, state, status=None, *, epoch=20):
    with ledger._db() as db:
        return db.execute(
            "INSERT INTO exam_graded(hotkey, challenge_id, challenge_version, exam_key, kind, epoch, "
            "submission_id, state, status, reserved_ns) VALUES(?,'f02','2.5',?,'GRADED',?,?,?,?,1)",
            (HOTKEY, EXAM, epoch, task, state, status),
        ).lastrowid


def _rows(ledger, task):
    with ledger._db() as db:
        return db.execute(
            "SELECT state, status FROM exam_graded WHERE submission_id=?", (task,)
        ).fetchall()


def _failed(
    root,
    ledger,
    task,
    *,
    cause=CAUSE,
    state="FAILED",
    arrived=True,
    stored=True,
    recipe=None,
    pack=PACK,
    **when,
):
    from carbon.challenge_validator.auto_grade import SCHEMA

    markers = root / "auto-grade" / "markers"
    failures = root / "auto-grade" / "failures"
    markers.mkdir(parents=True, exist_ok=True)
    failures.mkdir(parents=True, exist_ok=True)
    (markers / (task + ".json")).write_text(
        json.dumps(
            {
                "schema": SCHEMA,
                "submission_id": task,
                "state": state,
                "code": "Unavailable:unrecorded",
                "entry_id": None,
            }
        )
    )
    (failures / (task + ".txt")).write_text(f"Traceback ...\nUnavailable: {cause}\n")
    if arrived:
        _arrived(ledger, task, **when)
    if stored:
        _store(root, task, recipe or _recipe(task), pack=pack)


def _kept(root, task, suffix):
    return root / "auto-grade" / "requeued" / f"{task}.attempt-1.{suffix}"


# ---------------------------------------------------------------- list: the regenerated task list


def test_list_regenerates_the_stuck_list_from_the_door_split_at_3_nov(tmp_path):
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A)  # since 3 Nov
    _failed(root, ledger, B, at_ns=SPLIT_NS - 10**9)  # before 3 Nov
    _failed(root, ledger, C, state="GRADED")  # not FAILED: not listed at all
    _failed(root, ledger, D, cause="WorkerFailure")
    _failed(root, ledger, E)
    _row(
        ledger, E, "RELEASED", "FAILED_INFRA"
    )  # given back, no fresh rerun of its recipe: re-queueable
    _failed(root, ledger, F)
    _row(ledger, F, "COUNTED", "REQUIRED_LEG_MINIMUM_FAILED")
    out = infra_requeue.scan(root)
    # CARBON-CUT REQUEUE (V2, 18 Nov 2026): D (a FAILED WorkerFailure holding no slot) is Carbon's and listed too
    assert out["eligible"] == {"before_split": [B], "since_split": [A, D, E]}
    assert out["eligible_counts"] == {"before_split": 1, "since_split": 3}
    assert out["failed_markers"] == 5
    assert out["refused_counts"] == {"exam_row_counted_or_reserved": 1}
    assert out["arrived"][A] == "2026-11-03T00:00:01Z"
    # the read changes nothing
    assert (root / "auto-grade" / "markers" / (A + ".json")).exists()
    assert not (root / "auto-grade" / "requeued").exists()


def test_list_prints_the_cost_from_this_doors_own_grades(tmp_path):
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A)
    _failed(root, ledger, B)
    assert infra_requeue.scan(root)["cost"]["estimated_grade_hours"] is None
    with ledger._db() as db:
        for n, wall_s in enumerate((1200, 2400)):
            db.execute(
                "INSERT INTO exam_graded(hotkey, challenge_id, challenge_version, exam_key, kind, "
                "epoch, submission_id, state, status, reserved_ns, settled_ns) VALUES(?,'f02','2.5',?,"
                "'GRADED',1,?,'COUNTED','SCORED_DEVELOPMENT_CANDIDATE',?,?)",
                (HOTKEY, EXAM, "rtsk_" + str(n) * 64, 10**9, 10**9 + wall_s * 10**9),
            )
    cost = infra_requeue.scan(root)["cost"]
    assert cost["requeue_count"] == 2 and cost["grade_wall_samples"] == 2
    assert cost["mean_grade_wall_seconds"] == 1800.0
    assert cost["estimated_grade_hours"] == 1.0


# ---------------------------------------------------------------- requeue


def test_requeue_hands_back_once_and_the_real_auto_grader_takes_it(tmp_path):
    from carbon.challenge_validator import auto_grade, infra_requeue

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A)
    _failed(root, ledger, C, state="GRADED")
    graded = []

    class Intake:
        adapter = SimpleNamespace(
            contract_digest="sha256:c",
            ledger=SimpleNamespace(submitted_outcomes=lambda contract: (A, C)),
            owner=lambda submission_id: HOTKEY,
        )

        def retain_result(self, submission_id, **kwargs):
            graded.append(submission_id)
            return {"entry_id": "sha256:" + "1" * 64}

    grader = auto_grade.AutoGrader(Intake(), root)
    assert grader.pending() == []  # before: both have markers, nothing is graded
    dry = infra_requeue.requeue(root, [A, C])
    assert dry["requeued"] == [A] and dry["refused"] == {C: "marker_graded"}
    assert grader.pending() == []  # a dry run changes nothing
    out = infra_requeue.requeue(root, [A, C], apply=True)
    assert out["requeued"] == [A] and out["refused"] == {C: "marker_graded"}
    assert json.loads(_kept(root, A, "marker.json").read_text())["state"] == "FAILED"
    assert CAUSE in _kept(root, A, "failure.txt").read_text()
    log = (root / "auto-grade" / "requeued" / "requeues.jsonl").read_text().splitlines()
    assert [json.loads(line)["attempt"] for line in log] == [2]
    assert grader.pending() == [A]  # the graded task stays out
    assert grader.run_once() == (A, "GRADED")
    assert graded == [A]
    # one-shot: the same task is never handed back again, graded or not
    again = infra_requeue.requeue(root, [A], apply=True)
    assert again["refused"] == {A: "already_requeued"}


def test_a_graded_program_change_hands_back_with_a_regenerate_mark_and_no_other_code_does(
    tmp_path,
):
    """Switch 5: a `graded_program_changed` grade's re-run must not read back the earlier regrade's graded bytes, so its
    hand-back leaves ``<task>.attempt-1.regenerate`` (the regrade then takes the next generation); any other code does
    not, so its re-run keeps reusing what it may."""
    from carbon.challenge_validator import infra_requeue
    from carbon.challenge_validator import lean_recipe_retention as retention

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A)
    _failed(root, ledger, B)
    marker = root / "auto-grade" / "markers" / (A + ".json")
    body = json.loads(marker.read_text())
    marker.write_text(json.dumps({**body, "code": "graded_program_changed"}))
    out = infra_requeue.requeue(root, [A, B], apply=True)
    assert out["requeued"] == [A, B], out
    kept = root / "auto-grade" / "requeued"
    assert (kept / f"{A}.attempt-1.regenerate").is_file()
    assert not (kept / f"{B}.attempt-1.regenerate").exists()
    base = root / "auto-grade" / "artifacts"
    assert retention._regrade_generation(base, A) == 1
    assert retention._regrade_generation(base, B) == 0


@pytest.mark.parametrize(
    "marker, row, code",
    [
        ("GRADED", None, "marker_graded"),
        ("CANDIDATE_FAILED", None, "marker_candidate_failed"),
        (
            "FAILED",
            ("COUNTED", "REQUIRED_LEG_MINIMUM_FAILED"),
            "exam_row_counted_or_reserved",
        ),
        ("FAILED", ("RESERVED", None), "exam_row_counted_or_reserved"),
    ],
)
def test_a_graded_or_charged_task_is_never_requeued(tmp_path, marker, row, code):
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A, state=marker)
    if row is not None:
        _row(ledger, A, *row)
    out = infra_requeue.requeue(root, [A], apply=True)
    assert out["requeued"] == [] and out["refused"] == {A: code}
    assert (root / "auto-grade" / "markers" / (A + ".json")).exists()
    assert not _kept(root, A, "marker.json").exists()


def test_requeue_refuses_other_causes_strangers_and_given_back_tasks(tmp_path):
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A, cause="WorkerFailure")
    _failed(
        root, ledger, B, arrived=False
    )  # never submitted at this door: the grader would never take it
    _failed(root, ledger, D)
    _row(ledger, D, "RELEASED", "FAILED_INFRA")
    out = infra_requeue.requeue(root, [A, B, D, E, "x"], apply=True)
    # CARBON-CUT REQUEUE (V2, 18 Nov 2026): A (a FAILED WorkerFailure holding no slot) is Carbon's: requeued too
    assert out["requeued"] == [A, D]
    assert out["refused"] == {
        B: "not_submitted_at_this_door",
        E: "no_marker",
        "x": "not_a_task_id",
    }


def test_a_requeued_task_reuses_its_own_row_so_no_new_slot_is_taken(tmp_path):
    from carbon.challenge_validator import infra_requeue
    from carbon.challenge_validator.exam_cap import ExamCap

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A)
    row = _row(ledger, A, "RELEASED", "UNAVAILABLE")
    assert infra_requeue.requeue(root, [A], apply=True)["requeued"] == [A]
    assert _rows(ledger, A) == [("RELEASED", "UNAVAILABLE")]  # untouched by the tool
    cap = ExamCap(
        ledger,
        cadence={
            "capacity_gpu_lane_hours_per_day": 270.0,
            "rebuild_gpu_lane_hours": {"f02": 1.0},
            "lanes": 1,
            "measurement_digest": "sha256:" + "a" * 64,
            "class_record_digest": "sha256:" + "b" * 64,
        },
    )
    again = cap.reserve(
        hotkey=HOTKEY,
        challenge_id="f02",
        challenge_version="2.5",
        exam_key=EXAM,
        submission_id=A,
        block=7_200,
    )
    assert again == row
    with ledger._db() as db:
        assert db.execute("SELECT COUNT(*) FROM exam_graded").fetchone()[0] == 1


# ---------------------------------------------------------------- release


def test_release_frees_an_undelivered_counted_slot_through_exam_cap_and_keeps_history(
    tmp_path,
):
    from carbon.challenge_validator import exam_cap, infra_requeue

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A)
    row = _row(ledger, A, "COUNTED", "REQUIRED_LEG_MINIMUM_FAILED")
    dry = infra_requeue.release(root, A)
    assert dry["released"] == {
        "row": row,
        "prior_state": "COUNTED",
        "prior_status": "REQUIRED_LEG_MINIMUM_FAILED",
    }
    assert _rows(ledger, A) == [
        ("COUNTED", "REQUIRED_LEG_MINIMUM_FAILED")
    ]  # dry: unchanged
    out = infra_requeue.release(root, A, apply=True)
    assert "refused" not in out and out["after"] == {
        "state": "RELEASED",
        "status": "FAILED_INFRA",
    }
    assert _rows(ledger, A) == [
        ("RELEASED", "FAILED_INFRA")
    ]  # the row stays, as history
    assert exam_cap.ExamCap(ledger).released_on_infra(
        hotkey=HOTKEY,
        challenge_id="f02",
        challenge_version="2.5",
        exam_key=EXAM,
        submission_id=A,
    )  # so the door runs the miner's resubmit as a fresh task
    log = (root / "auto-grade" / "requeued" / "releases.jsonl").read_text().splitlines()
    record = json.loads(log[0])
    assert (
        record["prior_state"] == "COUNTED"
        and record["reason"] == "result_not_delivered"
    )
    # no regrade: the marker stays, and the task can never be re-queued afterwards
    assert (root / "auto-grade" / "markers" / (A + ".json")).exists()
    assert infra_requeue.requeue(root, [A], apply=True)["refused"] == {
        A: "released_not_regraded"
    }
    # and a second release finds nothing to release
    assert infra_requeue.release(root, A, apply=True)["refused"] == (
        "release_no_single_counted_row"
    )


@pytest.mark.parametrize(
    "marker, code",
    [
        ("GRADED", "grade_delivered_or_unreadable"),
        ("CANDIDATE_FAILED", "grade_delivered_or_unreadable"),
        (None, "grade_not_finished"),
    ],
)
def test_release_refuses_when_the_grade_was_delivered_or_is_not_finished(
    tmp_path, marker, code
):
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    if marker is not None:
        _failed(root, ledger, A, state=marker)
    _row(ledger, A, "COUNTED", "SCORED_DEVELOPMENT_CANDIDATE")
    out = infra_requeue.release(root, A, apply=True)
    assert out["refused"] == code
    assert _rows(ledger, A) == [("COUNTED", "SCORED_DEVELOPMENT_CANDIDATE")]


@pytest.mark.parametrize(
    "shown_epoch, refused", [(20, True), (19, False), (None, True)]
)
def test_release_refuses_when_the_miners_ladder_shows_that_round(
    tmp_path, shown_epoch, refused
):
    """A Ladder document of the row's round is a delivered grade (the miner reads best/latest); one with no epoch
    written since the slot was reserved cannot be told apart, so it refuses too (fail closed).
    """
    from carbon.challenge_validator import infra_requeue
    from carbon.challenge_validator.ladder_store import LadderStore

    root, ledger = _root(tmp_path)
    LadderStore(ledger)  # its tables
    _failed(root, ledger, A)
    _row(ledger, A, "COUNTED", "REQUIRED_LEG_MINIMUM_FAILED", epoch=20)
    document = {"status": "NOT_SCORED"}
    if shown_epoch is not None:
        document["epoch"] = shown_epoch
    with ledger._db() as db:
        db.execute(
            "INSERT INTO ladder_feedback_v2(hotkey, challenge_id, evaluation_version, exam_key, "
            "challenge_version, best, latest, updated_ns) VALUES(?,'f02','2.5',?,'2.5',NULL,?,5)",
            (HOTKEY, EXAM, json.dumps(document)),
        )
    out = infra_requeue.release(root, A, apply=True)
    if refused:
        assert out["refused"] == "ladder_shows_this_round"
        assert _rows(ledger, A) == [("COUNTED", "REQUIRED_LEG_MINIMUM_FAILED")]
    else:
        assert "refused" not in out
        assert _rows(ledger, A) == [("RELEASED", "FAILED_INFRA")]


def test_exam_cap_release_undelivered_gives_back_only_a_single_counted_row(tmp_path):
    from carbon.challenge_validator.exam_cap import ExamCap, ExamCapRefused

    _root_dir, ledger = _root(tmp_path)
    cap = ExamCap(ledger)
    for state, status in (
        ("RESERVED", None),
        ("RELEASED", "FAILED_INFRA"),
        ("RELEASED", "UNAVAILABLE"),
    ):
        _row(ledger, A, state, status)
        with pytest.raises(ExamCapRefused) as refused:
            cap.release_undelivered(A)
        assert refused.value.code == "release_no_single_counted_row"
        assert _rows(ledger, A) == [(state, status)]
        with ledger._db() as db:
            db.execute("DELETE FROM exam_graded")
    with pytest.raises(ExamCapRefused):
        cap.release_undelivered("")
    row = _row(ledger, A, "COUNTED", "MANDATORY_GATE_FAILED", epoch=9)
    done = cap.release_undelivered(A)
    assert done["row"] == row and done["epoch"] == 9
    assert (done["prior_state"], done["prior_status"]) == (
        "COUNTED",
        "MANDATORY_GATE_FAILED",
    )
    assert _rows(ledger, A) == [("RELEASED", "FAILED_INFRA")]


# ---------------------------------------------------------------- the operator command


def test_the_command_lists_requeues_and_releases(tmp_path, capsys):
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A)
    _failed(root, ledger, B)
    _row(ledger, B, "COUNTED", "REQUIRED_LEG_MINIMUM_FAILED")
    ids = tmp_path / "ids.txt"
    assert infra_requeue.main(["list", "--root", str(root), "--out", str(ids)]) == 0
    assert ids.read_text() == A + "\n"
    assert json.loads(capsys.readouterr().out)["eligible_counts"]["since_split"] == 1
    assert infra_requeue.main(["requeue", "--root", str(root), "--ids", str(ids)]) == 0
    assert json.loads(capsys.readouterr().out)["apply"] is False
    assert (
        infra_requeue.main(
            ["requeue", "--root", str(root), "--ids", str(ids), "--apply"]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["requeued"] == [A]
    assert infra_requeue.main(["release", "--root", str(root), "--id", A]) == 3
    assert json.loads(capsys.readouterr().out)["refused"] == "grade_not_finished"
    assert (
        infra_requeue.main(["release", "--root", str(root), "--id", B, "--apply"]) == 0
    )
    assert json.loads(capsys.readouterr().out)["after"]["status"] == "FAILED_INFRA"


# ---------------------------------------------------------------- Validator 15:53 must-fixes


def test_a_task_off_the_served_contract_or_pack_or_without_its_row_is_refused(tmp_path):
    """Pinned evaluation: only a task the door can still resolve, under what it serves now, is re-queued (else the
    grader would skip it silently as owned_task_unavailable)."""
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A, contract="sha256:" + "9" * 64)
    _failed(
        root, ledger, B, stored=False
    )  # no row in the owner's store (the rs15-only 38)
    out = infra_requeue.requeue(root, [A, B], apply=True)
    # B cannot be re-run here: it is archived for the miner's resubmit, never graded by us (next test)
    assert out["refused"] == {A: "contract_not_served"}
    assert out["requeued"] == [] and out["archived"] == [B]
    other = tmp_path / "other"
    other.mkdir()
    root2, ledger2 = _root(other)
    _failed(
        root2, ledger2, C, pack="sha256:" + "b" * 64
    )  # owner bound to an older pack
    assert infra_requeue.requeue(root2, [C], apply=True)["refused"] == {
        C: "pack_not_served"
    }
    (root2 / "receiver-binding.json").unlink()
    assert infra_requeue.requeue(root2, [C])["refused"] == {
        C: "door_binding_unavailable"
    }


@pytest.mark.parametrize("state", ["GRADED", "CANDIDATE_FAILED"])
def test_a_resubmit_of_the_same_recipe_already_graded_is_not_graded_twice(
    tmp_path, state
):
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    recipe = _recipe("same")
    _failed(root, ledger, A, recipe=recipe)  # stuck
    _failed(root, ledger, B, recipe=recipe, state=state)  # the same recipe, graded
    _failed(root, ledger, C, recipe=_recipe("same", n=2))  # another recipe
    out = infra_requeue.requeue(root, [A, C], apply=True)
    assert out["refused"] == {A: "same_recipe_already_graded"}
    assert out["requeued"] == [C]


def _cap(ledger):
    from carbon.challenge_validator.exam_cap import ExamCap

    return ExamCap(
        ledger,
        cadence={
            "capacity_gpu_lane_hours_per_day": 1.0,  # allowance a = 1 a day
            "rebuild_gpu_lane_hours": {"f02": 1.0},
            "lanes": 1,
            "measurement_digest": "sha256:" + "a" * 64,
            "class_record_digest": "sha256:" + "b" * 64,
        },
    )


def _reserve(cap, task, block):
    return cap.reserve(
        hotkey=HOTKEY,
        challenge_id="f02",
        challenge_version="2.5",
        exam_key=EXAM,
        submission_id=task,
        block=block,
    )


def _admission(cap, task, block):
    refusal = cap.admission_refusal(
        hotkey=HOTKEY,
        challenge_id="f02",
        challenge_version="2.5",
        exam_key=EXAM,
        submission_id=task,
        block=block,
    )
    return None if refusal is None else refusal["code"]


def test_a_requeued_grade_neither_spends_nor_is_refused_by_the_miners_round_or_day(
    tmp_path,
):
    """Validator 15:53 (3): a miner at its cap still gets the re-queued grade (accounted to the task's ORIGINAL
    epoch), its current round and day are unchanged, and the bypass is one-shot."""
    from carbon.challenge_validator import infra_requeue
    from carbon.challenge_validator.exam_cap import ExamCapRefused, epoch_of

    root, ledger = _root(tmp_path)
    original, now = 20 * 360, 25 * 360  # the stuck task's round, and today's (same day)
    _failed(root, ledger, A, block=original)
    cap = _cap(ledger)
    # the miner's own later grade in the stuck task's round: at its cap for that round and the day
    cap.settle(_reserve(cap, B, original + 1), "SCORED_DEVELOPMENT_CANDIDATE")
    with pytest.raises(ExamCapRefused):
        _reserve(cap, A, original)  # without the requeue the slot rules refuse it
    before = _admission(cap, C, now)
    assert before == "exam_daily_allowance_reached"
    assert infra_requeue.requeue(root, [A], apply=True)["requeued"] == [A]
    row = _reserve(cap, A, original)  # the grader's reserve for attempt 2
    cap.settle(row, "SCORED_DEVELOPMENT_CANDIDATE")
    with ledger._db() as db:
        assert db.execute(
            "SELECT epoch, state FROM exam_graded WHERE submission_id=?", (A,)
        ).fetchone() == (epoch_of(original), "COUNTED")
        assert db.execute(
            "SELECT reserved_ns IS NOT NULL FROM exam_requeues WHERE submission_id=?",
            (A,),
        ).fetchone() == (1,)
    assert _admission(cap, C, now) == before  # today: exactly as before
    assert (
        _reserve(cap, A, original) == row
    )  # a COUNTED row is reused, never re-bypassed
    assert cap.mark_requeued(A) is False  # never twice


def test_a_requeued_grade_inside_todays_window_uses_none_of_todays_allowance(tmp_path):
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    original, now = 20 * 360, 21 * 360
    _failed(root, ledger, A, block=original)
    cap = _cap(ledger)
    assert _admission(cap, C, now) is None
    infra_requeue.requeue(root, [A], apply=True)
    cap.settle(_reserve(cap, A, original), "SCORED_DEVELOPMENT_CANDIDATE")
    assert _admission(cap, C, now) is None  # a = 1 a day, still free


def test_a_task_the_door_cannot_resolve_is_archived_so_a_resubmit_grades_once(tmp_path):
    """Validator 16:38: a task_row_missing task is archived (marker + evidence kept, mark_requeued), so the miner's
    resubmit of the same recipe (the SAME task id) is admitted and graded once, even at the miner's cap; a graded id
    is never archived."""
    from carbon.challenge_validator import auto_grade, infra_requeue

    root, ledger = _root(tmp_path)
    original, now = 20 * 360, 25 * 360
    _failed(
        root, ledger, A, stored=False, block=original
    )  # its row is not on this root
    _failed(root, ledger, C, stored=False, state="GRADED")
    cap = _cap(ledger)
    cap.settle(_reserve(cap, B, original + 1), "SCORED_DEVELOPMENT_CANDIDATE")
    assert _admission(cap, A, now) == "exam_daily_allowance_reached"  # before: refused
    listed = infra_requeue.scan(root)
    assert listed["archive_for_resubmit"] == [A] and listed["eligible_counts"] == {
        "before_split": 0,
        "since_split": 0,
    }
    out = infra_requeue.requeue(root, [A, C], apply=True)
    assert out["archived"] == [A] and out["requeued"] == []
    assert out["refused"] == {C: "marker_graded"}
    assert json.loads(_kept(root, A, "marker.json").read_text())["state"] == "FAILED"
    log = (root / "auto-grade" / "requeued" / "requeues.jsonl").read_text()
    assert json.loads(log.splitlines()[0])["kind"] == "archive"
    # the miner resubmits the same recipe: admitted at the cap, its row recreated, graded once
    assert _admission(cap, A, now) is None
    _store(root, A, _recipe(A))
    graded = []

    class Intake:
        adapter = SimpleNamespace(
            contract_digest=CONTRACT,
            ledger=SimpleNamespace(submitted_outcomes=lambda contract: (A, C)),
            owner=lambda submission_id: HOTKEY,
        )

        def retain_result(self, submission_id, **kwargs):
            graded.append(
                _reserve(cap, submission_id, original)
            )  # the real slot rule, bypassed once
            return {"entry_id": "sha256:" + "1" * 64}

    grader = auto_grade.AutoGrader(Intake(), root)
    assert grader.run_once() == (A, "GRADED") and len(graded) == 1
    assert grader.run_once() is None  # C stays graded, nothing else owed
    with ledger._db() as db:  # the bypass is spent: one grade per stuck task
        assert db.execute(
            "SELECT reserved_ns IS NOT NULL FROM exam_requeues WHERE submission_id=?",
            (A,),
        ).fetchone() == (1,)
    assert (
        _admission(cap, A, now) is None
    )  # its own row is held now; never a second bypass
    assert cap.mark_requeued(A) is False


def test_a_release_needs_no_task_row(tmp_path):
    """Validator 15:43: rtsk_61967e83 has NO direct task row; the release keys on the exam ledger row and reads only
    the marker and the ledger."""
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    _failed(
        root, ledger, A, arrived=False, stored=False
    )  # no OUTCOME row, no owner store
    assert not (root / "owners").exists()
    _row(ledger, A, "COUNTED", "SCORED_DEVELOPMENT_CANDIDATE")
    out = infra_requeue.release(root, A, apply=True)
    assert "refused" not in out
    assert _rows(ledger, A) == [("RELEASED", "FAILED_INFRA")]


# ---------------------------------------------------------------- OWNER-RESUBMIT-SLOT-PROMISE-KEEP-01

POSTED, LIVE = "2026-11-04T20:00:00+00:00", "2026-11-05T02:00:00+00:00"
IN_WINDOW_NS = 1_793_829_600 * 10**9  # 4 Nov 22:00Z
AFTER_LIVE_NS = 1_793_862_000 * 10**9  # 5 Nov 07:00Z


def _graded_resubmit(ledger, root, task, *, at_ns=IN_WINDOW_NS, hotkey=HOTKEY):
    """A miner's resubmit that arrived at ``at_ns`` and was graded (COUNTED, marker GRADED)."""
    from carbon.challenge_validator.auto_grade import SCHEMA as MARKER

    with ledger._db() as db:
        db.execute(
            "INSERT INTO attempts(at_ns, kind, hotkey, contract_digest, receipt, submission_sha256, "
            "submission_id) VALUES(?, 'OUTCOME', ?, ?, ?, 'sha256:s', ?)",
            (at_ns, hotkey, CONTRACT, json.dumps({"block": 9_000}), task),
        )
        db.execute(
            "INSERT INTO exam_graded(hotkey, challenge_id, challenge_version, exam_key, kind, epoch, "
            "submission_id, state, status, reserved_ns, settled_ns) "
            "VALUES(?,'f02','2.5',?,'GRADED',25,?,'COUNTED','SCORED_DEVELOPMENT_CANDIDATE',1,2)",
            (hotkey, EXAM, task),
        )
    markers = root / "auto-grade" / "markers"
    markers.mkdir(parents=True, exist_ok=True)
    (markers / (task + ".json")).write_text(
        json.dumps({"schema": MARKER, "submission_id": task, "state": "GRADED"})
    )


def test_a_graded_resubmit_in_the_window_gets_its_slot_back_and_its_grade_stands(
    tmp_path,
):
    from carbon.challenge_validator import infra_requeue
    from carbon.challenge_validator.exam_cap import ExamCap

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A)  # stuck (arrived 3 Nov)
    _graded_resubmit(ledger, root, B)  # graded resubmit inside the window
    _graded_resubmit(
        ledger, root, C, at_ns=AFTER_LIVE_NS
    )  # after A1 was LIVE: not covered
    _graded_resubmit(ledger, root, D, hotkey="5" + "2" * 47)  # another hotkey
    marker = (root / "auto-grade" / "markers" / (B + ".json")).read_bytes()
    dry = infra_requeue.return_slots(root, [A], window_start=POSTED, window_end=LIVE)
    assert dry["returned"] == {B: A} and _rows(ledger, B) == [
        ("COUNTED", "SCORED_DEVELOPMENT_CANDIDATE")
    ]
    out = infra_requeue.return_slots(
        root, [A], window_start=POSTED, window_end=LIVE, apply=True
    )
    assert out["returned"] == {B: A} and out["unmatched"] == [] and out["refused"] == {}
    assert _rows(ledger, B) == [("RELEASED", "SLOT_RETURNED")]  # slot back
    assert (root / "auto-grade" / "markers" / (B + ".json")).read_bytes() == marker
    assert _rows(ledger, C) == [("COUNTED", "SCORED_DEVELOPMENT_CANDIDATE")]
    assert _rows(ledger, D) == [("COUNTED", "SCORED_DEVELOPMENT_CANDIDATE")]
    ident = {
        "hotkey": HOTKEY,
        "challenge_id": "f02",
        "challenge_version": "2.5",
        "exam_key": EXAM,
        "submission_id": B,
    }
    cap = ExamCap(ledger)
    # NOT an infrastructure give-back: the door never runs the graded recipe again
    assert not cap.released_on_infra(**ident)
    # still graded for the door (same recipe refused, v4 GRADED), while the slot counts toward no limit
    assert cap.holds_slot(**ident)
    with ledger._db() as db:
        assert db.execute(
            "SELECT COUNT(*) FROM exam_graded WHERE hotkey=? AND state IN ('RESERVED','COUNTED')",
            (HOTKEY,),
        ).fetchone() == (
            1,
        )  # only C, outside the window
    record = json.loads(
        (root / "auto-grade" / "requeued" / "slot-returns.jsonl").read_text()
    )
    assert (record["stuck"], record["resubmit"]) == (A, B)
    assert record["reason"] == "OWNER-RESUBMIT-SLOT-PROMISE-KEEP-01"
    # the row's outcome type survives the status overwrite, in the log (Validator 17:24 (1))
    assert (record["prior_state"], record["prior_status"]) == (
        "COUNTED",
        "SCORED_DEVELOPMENT_CANDIDATE",
    )
    # one slot per stuck task, never twice
    again = infra_requeue.return_slots(
        root, [A], window_start=POSTED, window_end=LIVE, apply=True
    )
    assert again["refused"] == {A: "already_returned"} and again["returned"] == {}


def test_one_slot_per_stuck_task_and_only_for_stuck_tasks(tmp_path):
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A)
    _failed(root, ledger, B, at_ns=SPLIT_NS + 2 * 10**9)
    _graded_resubmit(ledger, root, C)  # one resubmit for two stuck tasks
    _graded_resubmit(ledger, root, E, at_ns=IN_WINDOW_NS + 10**9)
    _failed(root, ledger, F, cause="WorkerFailure")  # not an A2 stuck task
    out = infra_requeue.return_slots(
        root, [A, B, F, "x"], window_start=POSTED, window_end=LIVE, apply=True
    )
    assert out["returned"] == {C: A, E: B}  # arrival order, each resubmit once
    assert out["refused"] == {F: "not_a_stuck_task", "x": "not_a_task_id"}
    (tmp_path / "two").mkdir()
    root2, ledger2 = _root(tmp_path / "two")
    _failed(root2, ledger2, A)
    _failed(root2, ledger2, B, at_ns=SPLIT_NS + 2 * 10**9)
    _graded_resubmit(ledger2, root2, C)
    out2 = infra_requeue.return_slots(
        root2, [A, B], window_start=POSTED, window_end=LIVE, apply=True
    )
    assert out2["returned"] == {C: A} and out2["unmatched"] == [B]
    assert infra_requeue.return_slots(root2, [A], window_start=LIVE, window_end=POSTED)[
        "refused"
    ] == {"window": "window_empty_or_reversed"}


def test_an_unreadable_owner_store_is_refused_never_archived(tmp_path):
    """Review finding 1: a store that exists but cannot be read now is NOT 'row missing': archiving it on a guess
    would skip the pack and same-recipe checks."""
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A)
    store = root / "owners" / hashlib.sha256(HOTKEY.encode()).hexdigest() / "tasks"
    (store / "direct-tasks.sqlite3").write_bytes(b"not a database")
    out = infra_requeue.requeue(root, [A], apply=True)
    assert out["refused"] == {A: "owner_store_unreadable"} and out["archived"] == []
    assert (root / "auto-grade" / "markers" / (A + ".json")).exists()


def test_a_slot_returned_graded_row_is_never_requeued(tmp_path):
    """Review finding 3: a graded resubmit whose slot was returned is still graded: never handed back."""
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A)
    _row(ledger, A, "RELEASED", "SLOT_RETURNED")
    assert infra_requeue.requeue(root, [A], apply=True)["refused"] == {
        A: "exam_row_graded"
    }


def test_a_counted_resubmit_without_a_delivered_grade_gets_no_slot_back(tmp_path):
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A)
    _graded_resubmit(ledger, root, B)
    (
        root / "auto-grade" / "markers" / (B + ".json")
    ).unlink()  # COUNTED but no delivered grade
    out = infra_requeue.return_slots(
        root, [A], window_start=POSTED, window_end=LIVE, apply=True
    )
    assert out["returned"] == {} and out["unmatched"] == [A]


# ---------------------------------------------------------------- source_overlay_unavailable (Deploy 4 Nov 20:29)


def test_an_overlay_the_switch_left_behind_is_requeued_once_and_never_runs_fresh_too(
    tmp_path,
):
    """rtsk_348e4212's shape: FAILED source_overlay_unavailable on A1 code, so the give-back left RELEASED/FAILED_INFRA.
    It is re-queued once (no fresh rerun of its recipe exists), and the row stops reading 'ended on infrastructure',
    so a resubmit while it re-grades returns the same task instead of a second fresh grade.
    """
    from carbon.challenge_validator import infra_requeue
    from carbon.challenge_validator.exam_cap import ExamCap

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A, cause="source_overlay_unavailable")
    _row(ledger, A, "RELEASED", "FAILED_INFRA")
    ident = {
        "hotkey": HOTKEY,
        "challenge_id": "f02",
        "challenge_version": "2.5",
        "exam_key": EXAM,
        "submission_id": A,
    }
    assert ExamCap(ledger).released_on_infra(**ident)
    out = infra_requeue.requeue(root, [A], apply=True)
    assert out["requeued"] == [A] and out["refused"] == {}
    assert _rows(ledger, A) == [("RELEASED", "REQUEUED")]  # still no slot held
    assert not ExamCap(ledger).released_on_infra(**ident)
    assert infra_requeue.requeue(root, [A], apply=True)["refused"] == {
        A: "already_requeued"
    }


@pytest.mark.parametrize("cause", ["source_overlay_unavailable", CAUSE])
def test_a_graded_task_of_either_cause_is_never_requeued(tmp_path, cause):
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A, cause=cause, state="GRADED")
    assert infra_requeue.requeue(root, [A], apply=True)["refused"] == {
        A: "marker_graded"
    }


def test_a_given_back_task_with_a_fresh_rerun_or_no_row_is_left_alone(tmp_path):
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    recipe = _recipe("same")
    _failed(root, ledger, A, cause="source_overlay_unavailable", recipe=recipe)
    _row(ledger, A, "RELEASED", "FAILED_INFRA")
    _store(root, B, recipe)  # the door already ran the miner's resubmit fresh
    _failed(root, ledger, C, cause="source_overlay_unavailable", stored=False)
    _row(ledger, C, "RELEASED", "FAILED_INFRA")
    out = infra_requeue.requeue(root, [A, C], apply=True)
    assert out["refused"] == {
        A: "given_back_rerun_exists",
        C: "given_back_resubmit_runs_fresh",
    }
    assert out["requeued"] == [] and out["archived"] == []
    assert _rows(ledger, A) == [("RELEASED", "FAILED_INFRA")]  # untouched


# ---------------------------------------------------------------- TL 4 Nov 23:34: attempt 1's evaluation files

BINDING = "evaluation-pack-binding.json"


def _evaluation(root, task):
    return root / "auto-grade" / "artifacts" / (task + ".evaluation")


def _first_attempt_binding(root, task, entry="sha256:" + "1" * 64):
    """What a first attempt that got as far as its pack binding left: the task's artifacts and its create-only
    binding, written by the receiver's own retention helpers."""
    from carbon.challenge_validator.lean_recipe_retention import (
        _private_evaluation_directory,
    )
    from carbon.development_session.data import write_once

    task_root = root / "auto-grade" / "artifacts" / task
    task_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory = _private_evaluation_directory({"artifact_path": task_root}, task)
    write_once(directory / BINDING, json.dumps({"entry_id": entry}).encode())
    return task_root


def _grader_that_wrote_them(intake, root):
    """A grader whose OWN process wrote the files these tests leave in place (no interruption between): the set-aside
    of an interrupted attempt (`infra_requeue.set_aside_interrupted`, only files older than the process) leaves them,
    so the 517b binding conflict these tests build on still reproduces. A later process sets them aside instead
    (`test_a_517b_leftover_is_set_aside_by_a_later_grader_process_and_the_rerun_binds`).
    """
    from carbon.challenge_validator import auto_grade

    grader = auto_grade.AutoGrader(intake, root)
    grader.process_started = 0.0
    return grader


def test_a_517b_leftover_is_set_aside_by_a_later_grader_process_and_the_rerun_binds(
    tmp_path,
):
    """17 Nov (switch-2 copy): a re-queued task whose attempt-1 evaluation was left in place, picked up by a grader
    process started AFTER those files were written, has them moved aside (kept, never deleted) and binds its own.
    """
    from carbon.challenge_validator import auto_grade, infra_requeue

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A)
    infra_requeue.requeue(root, [A], apply=True, clock=lambda: time.time_ns() + 10**12)
    _first_attempt_binding(root, A)  # as a 517b requeue left it: still in place
    # written by the EARLIER process: well before this grader started (the set-aside needs a 2 s margin)
    then = time.time() - 600
    for path in (*_evaluation(root, A).rglob("*"), _evaluation(root, A)):
        os.utime(path, (then, then))
    intake = _BindingIntake(root, [A], "sha256:" + "2" * 64)
    assert auto_grade.AutoGrader(intake, root).run_once() == (A, "GRADED")
    kept = root / "auto-grade" / "requeued" / f"{A}.interrupted-1.evaluation"
    assert json.loads((kept / BINDING).read_text())["entry_id"] == "sha256:" + "1" * 64
    assert json.loads((_evaluation(root, A) / BINDING).read_text())["entry_id"] == (
        "sha256:" + "2" * 64
    )


class _BindingIntake:
    """The real auto-grader's intake, retaining as the receiver does as far as the pack binding: create-only, bound
    to THIS attempt's entry (a re-run rebuilds a new state, so its entry differs from attempt 1's).
    """

    def __init__(self, root, tasks, entry):
        self.root, self.entry, self.graded = root, entry, []
        self.adapter = SimpleNamespace(
            contract_digest="sha256:c",
            ledger=SimpleNamespace(submitted_outcomes=lambda contract: tuple(tasks)),
            owner=lambda submission_id: HOTKEY,
        )

    def retain_result(self, submission_id, **kwargs):
        from carbon.challenge_validator.lean_recipe_retention import (
            RetentionUnavailable,
            _private_evaluation_directory,
        )
        from carbon.development_session.data import write_once

        task_root = self.root / "auto-grade" / "artifacts" / submission_id
        directory = _private_evaluation_directory(
            {"artifact_path": task_root}, submission_id
        )
        try:
            write_once(
                directory / BINDING, json.dumps({"entry_id": self.entry}).encode()
            )
        except (OSError, ValueError) as exc:
            raise RetentionUnavailable("evaluation_pack_binding_unavailable") from exc
        self.graded.append(submission_id)
        return {"entry_id": self.entry}


def test_a_requeue_keeps_attempt_ones_evaluation_files_so_attempt_two_binds_its_own(
    tmp_path,
):
    from carbon.challenge_validator import auto_grade, infra_requeue

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A)
    _first_attempt_binding(root, A)
    out = infra_requeue.requeue(root, [A], apply=True)
    assert out["requeued"] == [A]
    kept = _kept(root, A, "evaluation")
    assert json.loads((kept / BINDING).read_text())["entry_id"] == "sha256:" + "1" * 64
    assert not _evaluation(root, A).exists()
    log = (root / "auto-grade" / "requeued" / "requeues.jsonl").read_text()
    assert json.loads(log.splitlines()[-1])["evaluation_kept"] is True
    intake = _BindingIntake(root, [A], "sha256:" + "2" * 64)
    assert auto_grade.AutoGrader(intake, root).run_once() == (A, "GRADED")
    assert intake.graded == [A]
    # attempt 2 bound under its own entry; attempt 1's binding is kept, unchanged, as its evidence
    assert json.loads((_evaluation(root, A) / BINDING).read_text())["entry_id"] == (
        "sha256:" + "2" * 64
    )
    assert json.loads((kept / BINDING).read_text())["entry_id"] == "sha256:" + "1" * 64


def test_without_the_kept_directory_a_rerun_fails_on_attempt_ones_binding(tmp_path):
    """The 517b door's failure, reproduced: the re-queued re-run meets attempt 1's create-only binding."""
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A)
    infra_requeue.requeue(root, [A], apply=True, clock=lambda: time.time_ns() + 10**12)
    _first_attempt_binding(root, A)  # as a 517b requeue left it: still in place
    intake = _BindingIntake(root, [A], "sha256:" + "2" * 64)
    assert _grader_that_wrote_them(intake, root).run_once() == (A, "FAILED")
    failure = (root / "auto-grade" / "failures" / (A + ".txt")).read_text()
    assert "evaluation_pack_binding_unavailable" in failure


def test_keep_evaluation_completes_a_517b_requeue_once_and_the_grader_then_binds(
    tmp_path,
):
    from carbon.challenge_validator import auto_grade, infra_requeue

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A)
    later = time.time_ns() + 10**12  # the requeue line is newer than attempt 1's files
    infra_requeue.requeue(root, [A], apply=True, clock=lambda: later)
    _first_attempt_binding(root, A)
    dry = infra_requeue.keep_evaluation(root, [A])
    assert (
        dry["kept"] == [A] and _evaluation(root, A).exists()
    )  # a dry run moves nothing
    out = infra_requeue.keep_evaluation(root, [A], apply=True)
    assert out == {**dry, "apply": True}
    assert not _evaluation(root, A).exists()
    assert (_kept(root, A, "evaluation") / BINDING).exists()
    lines = (root / "auto-grade" / "requeued" / "requeues.jsonl").read_text()
    assert json.loads(lines.splitlines()[-1])["kind"] == "keep_evaluation"
    assert infra_requeue.keep_evaluation(root, [A], apply=True)["refused"] == {
        A: "evaluation_already_kept"
    }
    intake = _BindingIntake(root, [A], "sha256:" + "2" * 64)
    assert auto_grade.AutoGrader(intake, root).run_once() == (A, "GRADED")


def test_keep_evaluation_refuses_what_is_not_attempt_ones_alone(tmp_path, monkeypatch):
    from carbon.challenge_validator import auto_retry, infra_requeue

    # the operator's paths only: the grader's automatic retries (due at the next round since V2-OWED-NOW (b)) are off
    monkeypatch.setattr(auto_retry, "apply_due", lambda *args, **kwargs: [])
    root, ledger = _root(tmp_path)
    later = time.time_ns() + 10**12
    for task in (A, C, D, E, F):
        _failed(root, ledger, task)
    infra_requeue.requeue(root, [C, D, F], apply=True, clock=lambda: later)
    infra_requeue.requeue(root, [E], apply=True, clock=lambda: 1)
    _failed(root, ledger, B)  # FAILED, never re-queued
    for task in (A, B, C, E, F):
        _first_attempt_binding(root, task)
    # C's attempt 2 already failed on attempt 1's binding: `requeue` hands it back, not this step
    intake = _BindingIntake(root, [C], "sha256:" + "2" * 64)
    assert _grader_that_wrote_them(intake, root).run_once() == (C, "FAILED")
    _row(ledger, F, "RESERVED")  # F's attempt 2 is grading now
    out = infra_requeue.keep_evaluation(root, [A, B, C, D, E, F, "rtsk_x"], apply=True)
    assert out["kept"] == []
    assert out["refused"] == {
        A: "not_requeued",
        B: "not_requeued",
        C: "failed_again_use_requeue",
        D: "no_evaluation_directory",
        E: "evaluation_written_since_requeue",
        F: "grade_in_flight",
        "rtsk_x": "not_a_task_id",
    }
    for task in (A, B, C, E, F):
        assert (_evaluation(root, task) / BINDING).exists()  # nothing moved


def test_a_requeue_refuses_an_evaluation_path_it_cannot_keep(tmp_path):
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A)
    _failed(root, ledger, B)
    _evaluation(root, A).parent.mkdir(parents=True, exist_ok=True)
    _evaluation(root, A).write_text("not a directory")
    _kept(root, B, "evaluation").mkdir(parents=True)
    out = infra_requeue.requeue(root, [A, B], apply=True)
    assert out["requeued"] == [] and out["refused"] == {
        A: "evaluation_directory_unreadable",
        B: "evaluation_already_kept",
    }
    assert (root / "auto-grade" / "markers" / (A + ".json")).exists()


def test_the_command_keeps_evaluation_directories(tmp_path, capsys):
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A)
    infra_requeue.requeue(root, [A], apply=True, clock=lambda: time.time_ns() + 10**12)
    _first_attempt_binding(root, A)
    ids = tmp_path / "ids.txt"
    ids.write_text(A + "\n")
    command = ["keep-evaluation", "--root", str(root), "--ids", str(ids)]
    assert infra_requeue.main(command) == 0
    assert json.loads(capsys.readouterr().out)["apply"] is False
    assert infra_requeue.main([*command, "--apply"]) == 0
    assert json.loads(capsys.readouterr().out)["kept"] == [A]
    assert (_kept(root, A, "evaluation") / BINDING).exists()


def test_an_archived_task_keeps_attempt_ones_evaluation_files_for_its_resubmit(
    tmp_path,
):
    """The archive route (no task row here): the miner's resubmit recreates the SAME task id, so it too must find no
    create-only evaluation file of attempt 1 in its way."""
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A, stored=False)
    _first_attempt_binding(root, A)
    out = infra_requeue.requeue(root, [A], apply=True)
    assert out["archived"] == [A]
    assert (_kept(root, A, "evaluation") / BINDING).exists()
    assert not _evaluation(root, A).exists()


# ---------------------------------------------------------------- Lead 4 Nov: attempt 2 failed on attempt 1's binding


class _DoorIntake(_BindingIntake):
    """`_BindingIntake` on the door's own ledger, so a failure gives the slot back through the real `ExamCap`
    (RELEASED / FAILED_INFRA, as on rs18)."""

    def __init__(self, root, ledger, entry):
        super().__init__(root, (), entry)
        self.adapter = SimpleNamespace(
            contract_digest=CONTRACT,
            ledger=ledger,
            owner=lambda submission_id: HOTKEY,
            discovery=SimpleNamespace(evaluation_pack_digest=EXAM),
            challenge_id="f02",
            challenge_version="2.5",
        )


def _rs18_failed_rerun(root, ledger, task):
    """A task as rs18 left it: re-queued by the 517b tool (attempt 1's evaluation directory left in place), then its
    attempt 2 FAILED on attempt 1's binding and was given back. Returns the attempt-2 intake.
    """
    from carbon.challenge_validator import infra_requeue

    _failed(root, ledger, task)
    infra_requeue.requeue(
        root, [task], apply=True, clock=lambda: time.time_ns() + 10**12
    )
    _first_attempt_binding(root, task)
    intake = _DoorIntake(root, ledger, "sha256:" + "2" * 64)
    assert _grader_that_wrote_them(intake, root).run_once() == (task, "FAILED")
    assert _rows(ledger, task) == [("RELEASED", "FAILED_INFRA")]
    return intake


def test_a_rerun_that_failed_on_attempt_ones_binding_is_requeued_once_more_and_grades(
    tmp_path,
):
    from carbon.challenge_validator import auto_grade, infra_requeue

    root, ledger = _root(tmp_path)
    _rs18_failed_rerun(root, ledger, A)
    assert infra_requeue.scan(root)["eligible"]["since_split"] == [A]
    out = infra_requeue.requeue(root, [A], apply=True)
    assert out["requeued"] == [A]
    kept = root / "auto-grade" / "requeued"
    assert (
        "evaluation_pack_binding_unavailable"
        in (kept / f"{A}.attempt-2.failure.txt").read_text()
    )
    assert json.loads((kept / f"{A}.attempt-2.marker.json").read_text())["state"] == (
        "FAILED"
    )
    assert json.loads((_kept(root, A, "evaluation") / BINDING).read_text()) == {
        "entry_id": "sha256:" + "1" * 64
    }
    log = [json.loads(x) for x in (kept / "requeues.jsonl").read_text().splitlines()]
    assert [(x["attempt"], x["evaluation_kept"]) for x in log] == [
        (2, False),
        (3, True),
    ]
    # the door does not also run a fresh resubmit of it, and its one limit bypass is armed again for attempt 3
    assert _rows(ledger, A) == [("RELEASED", "REQUEUED")]
    with ledger._db() as db:
        assert db.execute(
            "SELECT attempt, reserved_ns FROM exam_requeues WHERE submission_id=?", (A,)
        ).fetchall() == [(3, None)]
    intake = _DoorIntake(root, ledger, "sha256:" + "3" * 64)
    assert auto_grade.AutoGrader(intake, root).run_once() == (A, "GRADED")
    assert json.loads((_evaluation(root, A) / BINDING).read_text())["entry_id"] == (
        "sha256:" + "3" * 64
    )
    # once: never handed back a third time, whatever happens to attempt 3
    assert infra_requeue.requeue(root, [A], apply=True)["refused"] == {
        A: "already_requeued"
    }


def test_a_second_requeue_takes_only_attempt_twos_binding_conflict_on_attempt_ones_files(
    tmp_path, monkeypatch
):
    from carbon.challenge_validator import auto_retry, infra_requeue

    # the operator's paths only: the grader's automatic retries (due at the next round since V2-OWED-NOW (b)) are off
    monkeypatch.setattr(auto_retry, "apply_due", lambda *args, **kwargs: [])
    root, ledger = _root(tmp_path)
    for task in (A, B, C):
        _rs18_failed_rerun(root, ledger, task)
    # B: attempt 2 failed for another reason; C: attempt 2 had written in the directory after its requeue
    (root / "auto-grade" / "failures" / (B + ".txt")).write_text("WorkerFailure\n")
    written = _evaluation(root, C) / "inference-pair.json"
    written.write_text("{}")
    after = time.time_ns() + 2 * 10**12  # after C's requeue line
    os.utime(written, ns=(after, after))
    _failed(root, ledger, D)  # attempt 1, ordinary cause: the one-shot path as before
    # E: re-queued with this fix (directory kept), then attempt 2 failed on infrastructure: not a binding conflict
    _failed(root, ledger, E)
    _first_attempt_binding(root, E)
    infra_requeue.requeue(root, [E], apply=True)
    e_intake = _DoorIntake(root, ledger, "sha256:" + "2" * 64)
    e_intake.retain_result = lambda submission_id, **kwargs: (_ for _ in ()).throw(
        RuntimeError("worker down")
    )
    assert _grader_that_wrote_them(e_intake, root).run_once() == (E, "FAILED")
    out = infra_requeue.requeue(root, [A, B, C, D, E])
    assert out["requeued"] == [A, D]
    assert out["refused"] == {
        B: "already_requeued",
        C: "evaluation_written_since_requeue",
        E: "already_requeued",
    }


def test_a_rerun_of_the_same_recipe_stops_the_second_requeue(tmp_path):
    """Attempt 2's give-back lets the door run the miner's resubmit fresh; once one exists, this task never grades."""
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    recipe = _recipe("shared")
    _failed(root, ledger, A, recipe=recipe)
    infra_requeue.requeue(root, [A], apply=True, clock=lambda: time.time_ns() + 10**12)
    _first_attempt_binding(root, A)

    assert _grader_that_wrote_them(
        _DoorIntake(root, ledger, "sha256:" + "2" * 64), root
    ).run_once() == (A, "FAILED")
    _store(root, B, recipe)  # the fresh resubmit
    assert infra_requeue.requeue(root, [A], apply=True)["refused"] == {
        A: "given_back_rerun_exists"
    }


def _chain(root, *links):
    """The door's build re-run log: one ``from_task -> new_task`` line per link."""
    path = root / "auto-grade" / "requeued" / "build-retries.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(
            json.dumps(
                {
                    "from_task": old,
                    "new_task": new,
                    "chain_root": links[0][0],
                    "code": "direct_task_cancelled",
                    "at_ns": 1,
                }
            )
            + "\n"
            for old, new in links
        )
    )


def test_a_build_retry_predecessor_of_the_same_recipe_is_not_a_fresh_rerun(tmp_path):
    """Live 116, 19 Nov 2026 (rtsk_bd87af02): a door build re-run's own predecessors (the miner's submit B, an earlier
    re-run C) share its recipe and never graded; they are not a fresh rerun, so the given-back task is re-queued. A
    LATER re-run of it, or a predecessor with a marker, still refuses."""
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    recipe = _recipe("shared")
    _failed(root, ledger, A, recipe=recipe)
    infra_requeue.requeue(root, [A], apply=True, clock=lambda: time.time_ns() + 10**12)
    _first_attempt_binding(root, A)
    assert _grader_that_wrote_them(
        _DoorIntake(root, ledger, "sha256:" + "2" * 64), root
    ).run_once() == (A, "FAILED")
    _store(root, B, recipe)  # the miner's submit
    _store(root, C, recipe)  # the door's first build re-run of it
    _chain(root, (B, C), (C, A))
    out = infra_requeue.requeue(root, [A])  # dry run
    assert out["requeued"] == [A] and out["refused"] == {}
    assert infra_requeue._build_ancestors(root, A) == {B, C}
    assert infra_requeue._build_ancestors(root, B) == set()
    # A re-run AFTER this task (A -> D) is a real rerun
    _store(root, D, recipe)
    _chain(root, (B, C), (C, A), (A, D))
    assert infra_requeue.requeue(root, [A])["refused"] == {A: "given_back_rerun_exists"}
    # a predecessor that has its own marker is not excused
    _chain(root, (B, C), (C, A))
    marker = infra_requeue._paths(root, C)["marker"]
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps({"schema": "carbon.auto-grade.marker.v0"}))
    assert infra_requeue.requeue(root, [A])["refused"] == {A: "given_back_rerun_exists"}
    # a cycle or a torn log never loops and excuses nothing it cannot read
    (root / "auto-grade" / "requeued" / "build-retries.jsonl").write_text("{torn\n")
    assert infra_requeue._build_ancestors(root, A) == set()
    _chain(root, (A, C), (C, A))
    assert infra_requeue._build_ancestors(root, A) == {C}


def test_given_back_twins_of_one_recipe_rerun_the_earliest_and_never_hold_each_other(
    tmp_path,
):
    """Live 116, 22 Nov 2026 (smiley, rtsk_aec3a4b7 + rtsk_1e40c104): two given-back tasks of ONE recipe each refused
    given_back_rerun_exists because of the other, so neither re-ran. Now the earliest one the path may re-run goes and
    the other waits (the recipe still grades once); a later twin never holds the earlier back, a twin this path cannot
    re-run holds nothing, and a fresh resubmit still holds both."""
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    recipe = _recipe("shared")
    _failed(root, ledger, A, recipe=recipe)
    _row(ledger, A, "RELEASED", "FAILED_INFRA")
    _failed(root, ledger, B, recipe=recipe)
    _row(ledger, B, "RELEASED", "FAILED_INFRA")
    out = infra_requeue.requeue(root, [A, B])  # dry run
    assert out["requeued"] == [A] and out["refused"] == {B: "given_back_rerun_exists"}
    # the automatic retry: the earlier twin is at a later attempt that its own re-arm path refuses (its kept attempt
    # is no Carbon failure), so the later one re-runs
    kept = _kept(root, A, "marker.json")
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_text(json.dumps({"state": "FAILED"}))
    out = infra_requeue.requeue(root, [A, B], auto=True)
    assert out["requeued"] == [B] and out["refused"] == {
        A: "earlier_attempt_not_carbons"
    }
    kept.unlink()
    # the earlier twin's slot was released (never re-graded): the later one re-runs instead
    releases = root / "auto-grade" / "requeued" / "releases.jsonl"
    releases.write_text(json.dumps({"task": A}) + "\n")
    out = infra_requeue.requeue(root, [A, B])
    assert out["requeued"] == [B] and out["refused"] == {A: "released_not_regraded"}
    releases.unlink()
    # a fresh resubmit of the recipe holds both back, as before
    _store(root, C, recipe)
    out = infra_requeue.requeue(root, [A, B])
    assert out["requeued"] == [] and out["refused"] == {
        A: "given_back_rerun_exists",
        B: "given_back_rerun_exists",
    }


def test_a_given_back_twin_that_graded_holds_the_other_back(tmp_path):
    """The recipe grades once: a twin that ran and graded (marker GRADED) is no given-back twin, so it holds the other."""
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    recipe = _recipe("shared")
    _failed(root, ledger, A, recipe=recipe, state="GRADED")
    _failed(root, ledger, B, recipe=recipe)
    _row(ledger, B, "RELEASED", "FAILED_INFRA")
    with ledger._db() as db:
        assert infra_requeue._given_back_failed(root, db, A) is False
        assert infra_requeue._given_back_failed(root, db, B) is True
    assert infra_requeue.requeue(root, [B])["refused"] == {B: "given_back_rerun_exists"}


def test_exam_cap_rearms_the_bypass_once_per_later_attempt(tmp_path):
    _root_dir, ledger = _root(tmp_path)
    cap = _cap(ledger)
    assert cap.mark_requeued(A, attempt=2) is True
    with ledger._db() as db:
        db.execute("UPDATE exam_requeues SET reserved_ns=5 WHERE submission_id=?", (A,))
    assert cap.mark_requeued(A, attempt=2) is False  # the same attempt twice: nothing
    assert cap.mark_requeued(A, attempt=3) is True
    assert cap.mark_requeued(A, attempt=3) is False
    assert cap.mark_requeued(A, attempt=2) is False  # never back to an earlier attempt
    with ledger._db() as db:
        assert db.execute(
            "SELECT attempt, reserved_ns FROM exam_requeues WHERE submission_id=?", (A,)
        ).fetchall() == [(3, None)]


# ---------------------------------------------------------------- PR 1437 C7: a credit OR a free re-run


#: Real ss58 keys: the fee ledger decodes them (the door's own HOTKEY above is a stand-in string).
FEE_HOTKEY = "5C4hrfjw9DjXZTzV3MwzrrAr9P1MJhSrvWGWqi1eSuyUpnhM"
FEE_RECEIVER = "5DAAnrj7VHTznn2AWBemMuyBwZWs6FNFjdyVXUeYum3PTXFy"


@pytest.fixture
def fee_host(tmp_path, monkeypatch):
    """Host fee state for the C7 cases: no fixed /var/lib/carbon, no inherited env."""
    from carbon.challenge_validator import submission_fee

    monkeypatch.setattr(
        submission_fee, "FIXED_HOST_STATE_ROOT", tmp_path / "no-fixed-root"
    )
    monkeypatch.delenv("CARBON_SUBMISSION_FEE_STATE_DIR", raising=False)
    return tmp_path / "fee-state"


def _credited(state_dir, task):
    """A real host FeeLedger where ``task`` was paid by burn and then credited."""
    ledger, policy, receiver, cid = _paid(state_dir, task)
    settlement = ledger.open_settlements(FEE_HOTKEY)[0]["settlement_id"]
    credit = ledger.issue_infra_credit_for_settlement(
        settlement, leaf_submission_id=task, reason="grade_failed_infra"
    )
    return ledger, policy, credit, receiver, cid


def _paid(state_dir, task):
    """A real host FeeLedger where ``task`` was paid by burn (admitted, nothing credited yet)."""
    from carbon.chain.fee_burns import ObservedFeeBurn, fee_remark_hash
    from carbon.challenge_validator import submission_fee as sf

    receiver = FEE_RECEIVER
    cid = "electric-motor-magnetics"
    ledger = sf.FeeLedger(state_dir / sf.ledger_file_name(116))
    burn = ObservedFeeBurn(
        extrinsic_id="9600100-1",
        block=9_600_100,
        extrinsic_idx=1,
        block_hash="0x" + "aa" * 32,
        netuid=116,
        hotkey=FEE_HOTKEY,
        payer="5FHneW46xGXgs5mUiveU4sbTyGBzmstUspZC92UhjJM694ty",
        amount_rao=25_000_000,
        alpha_burned_rao=1_865_000_000,
        remark_hash=fee_remark_hash(116, cid, receiver, FEE_HOTKEY),
    )
    ledger.record_indexed_block(9_600_100, [burn])
    policy = sf.FeePolicy(
        policy_version="tao-burn-v1",
        amount_rao=25_000_000,
        netuid=116,
        min_block=9_600_000,
    )
    with ledger.claim_for_admission(
        policy=policy,
        payment={"kind": "burn", "extrinsic_id": "9600100-1"},
        hotkey=FEE_HOTKEY,
        receiver=receiver,
        challenge_id=cid,
        challenge_version="2.5",
        known_finalized_head=9_600_105,
    ) as commit:
        commit(task)
    return ledger, policy, receiver, cid


def _state_dir_door(tmp_path, fee_host):
    """A door prepared with ``receiver_setup prepare --state-dir`` (live 567 e2a, the 116 sheet): its state root holds
    no ``receiver.json`` (that stays in receiver-state/receiver/), no fee env, no fixed /var/lib/carbon, and its policy
    and armed marker in the root."""
    from carbon.challenge_validator import submission_fee as sf

    root, ledger = _root(tmp_path)
    assert not (root / "receiver.json").exists()
    assert not (root.parent / "receiver.json").exists()
    (root / sf.ARMED_FLAG_NAME).write_text("armed\n", encoding="ascii")
    return root, ledger


def test_c7_state_dir_layout_a_paid_failed_infra_grade_gets_its_retry_and_then_its_credit(
    tmp_path, fee_host, monkeypatch
):
    """live-ops 16122/16125 (testnet 567, 30 Nov 2026): a paid submit's grade failed FAILED_INFRA, its automatic retry
    was refused fee_ledger_unreadable because the remedy looked for receiver.json beside the state root, so the miner
    got neither the retry nor the credit terms s.9 promise. The serving receiver now
    records its ledger in the root."""
    from carbon.challenge_validator import auto_retry, infra_requeue
    from carbon.challenge_validator import submission_fee as sf

    root, ledger = _state_dir_door(tmp_path, fee_host)
    _failed(root, ledger, A, cause="inference_pair_incomplete")
    fees, _policy, _receiver, cid = _paid(fee_host, A)
    # the defect as seen live: the root alone finds no ledger and the door charged, so it fails closed
    assert infra_requeue._fee_refusal(root, A, apply=True) == "fee_ledger_unreadable"

    sf.record_ledger_location(
        root, state_dir=fee_host, netuid=116, policy_path=root / sf.POLICY_FILE_NAME
    )
    assert sf.read_ledger_location(root)["submission_fee_state_dir"] == str(fee_host)
    assert (root / sf.LEDGER_LOCATION_NAME).stat().st_mode & 0o077 == 0
    # the automatic retry now runs: scheduled, applied, the grade handed back to the grader
    t0 = 1_000 * 10**9
    assert auto_retry.schedule(
        root, A, "inference_pair_incomplete", ledger=ledger, clock=lambda: t0
    )
    assert dict(auto_retry.apply_due(root, clock=lambda: t0)) == {A: None}
    assert not (root / "auto-grade" / "markers" / (A + ".json")).exists()
    # the re-run is the remedy, nothing minted yet
    assert fees.credit_state_for_submission(A) is None

    # the retried grade fails on Carbon's side again with no retry left: the next reconcile of this hotkey credits it
    # the remedy hold's hour has passed
    monkeypatch.setattr(sf, "REMEDY_HOLD_SECONDS", 0)
    door = SimpleNamespace(
        fee_ledger=fees,
        challenge=SimpleNamespace(challenge_id=cid, version="2.5"),
        version_closed={},
        grade_marker=lambda _sid: {
            "state": "FAILED",
            "code": "single_call_key_unavailable",
            "next_step": "slot_returned",
        },
        adapter=SimpleNamespace(
            contract_digest=CONTRACT,
            ledger=SimpleNamespace(
                path=root / "attempts.sqlite3",
                requeued_as=lambda *_a: None,
                miner_withdrawal=lambda *_a: None,
            ),
            outcome=lambda _sid: {"state": "RECONSTRUCTED"},
        ),
    )
    [credit] = sf.reconcile_hotkey_credits(door, FEE_HOTKEY)
    assert credit is not None
    assert fees.credit_state_for_submission(A) == "AVAILABLE"
    assert sf.reconcile_hotkey_credits(door, FEE_HOTKEY) == []  # once


def test_c7_state_dir_layout_the_recorded_policy_decides_whether_the_door_charged(
    tmp_path, fee_host
):
    """The armed marker sits beside the door's policy file: where the receiver recorded it, not only in the root. A
    recorded ledger that is gone while that policy is armed still fails closed; unarmed,
    nothing changes."""
    from carbon.challenge_validator import infra_requeue
    from carbon.challenge_validator import submission_fee as sf

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A)
    policy_dir = tmp_path / "fee-policy"
    policy_dir.mkdir(mode=0o700)
    sf.record_ledger_location(
        root,
        state_dir=fee_host,
        netuid=116,
        policy_path=policy_dir / sf.POLICY_FILE_NAME,
    )
    assert infra_requeue._fee_refusal(root, A, apply=True) is None  # never charged
    (policy_dir / sf.ARMED_FLAG_NAME).write_text("armed\n", encoding="ascii")
    assert infra_requeue._fee_refusal(root, A, apply=True) == "fee_ledger_unreadable"
    # a record that exists but is not exactly of its schema: its ledger history is lost, so every remedy refuses and
    # the receiver will not overwrite it
    (policy_dir / sf.ARMED_FLAG_NAME).unlink()
    (root / sf.LEDGER_LOCATION_NAME).write_text(
        '{"schema": "other"}\n', encoding="ascii"
    )
    assert sf.read_ledger_location(root) is None
    assert infra_requeue._fee_refusal(root, A, apply=True) == "fee_ledger_unreadable"
    with pytest.raises(OSError, match="fee_ledger_location_unreadable"):
        sf.record_ledger_location(
            root,
            state_dir=fee_host,
            netuid=116,
            policy_path=policy_dir / sf.POLICY_FILE_NAME,
        )


def _disabled_and_restarted(tmp_path, fee_host, root, *, new_dir):
    """live-ops 16179 (testnet 567, 30 Nov 2026 03:07Z): the door's fee row is disabled, which clears its armed
    marker, and the door restarts (in the same fee dir, or a NEW one for a later fee
    test)."""
    from carbon.challenge_validator import submission_fee as sf

    policy = root / sf.POLICY_FILE_NAME
    sf.record_ledger_location(root, state_dir=fee_host, netuid=116, policy_path=policy)
    (root / sf.ARMED_FLAG_NAME).unlink()
    restarted_dir = tmp_path / "fee-state-fresh" if new_dir else fee_host
    if new_dir:
        # fee review finding 5: a new fee dir starts only with the database copied in (never fresh)
        import shutil

        restarted_dir.mkdir(mode=0o700)
        name = sf.ledger_file_name(116)
        shutil.copy2(fee_host / name, restarted_dir / name)
    sf.record_ledger_location(
        root, state_dir=restarted_dir, netuid=116, policy_path=policy
    )
    assert not (root / sf.ARMED_FLAG_NAME).exists()
    kept = sf.read_ledger_location(root)["ledgers"]
    assert str(fee_host / sf.ledger_file_name(116)) in kept


@pytest.mark.parametrize("new_dir", [False, True])
def test_c7_after_a_fee_row_disable_and_restart_the_retry_still_voids_the_credit_first(
    tmp_path, fee_host, new_dir
):
    """Lead 16183 / live-ops 16179: the paid task's scheduled retry was APPLIED while its credit stayed AVAILABLE
    (re-run AND credit), because the guard skipped the ledger once the armed marker was gone. The guard reads every
    ledger the door ever recorded: the credit is withdrawn before the re-run, never
    both."""
    from carbon.challenge_validator import auto_retry
    from carbon.challenge_validator import submission_fee as sf

    root, ledger = _state_dir_door(tmp_path, fee_host)
    _failed(root, ledger, A, cause="inference_pair_incomplete")
    fees, _policy, _credit, _receiver, _cid = _credited(fee_host, A)
    assert fees.credit_state_for_submission(A) == "AVAILABLE"
    _disabled_and_restarted(tmp_path, fee_host, root, new_dir=new_dir)
    t0 = 1_000 * 10**9
    assert auto_retry.schedule(
        root, A, "inference_pair_incomplete", ledger=ledger, clock=lambda: t0
    )
    assert dict(auto_retry.apply_due(root, clock=lambda: t0)) == {A: None}
    # voided: the re-run is the remedy
    assert fees.credit_state_for_submission(A) is None
    assert sf.LEDGER_LOCATION_NAME in {p.name for p in root.iterdir()}


@pytest.mark.parametrize("new_dir", [False, True])
def test_c7_after_a_fee_row_disable_and_restart_a_held_credit_still_refuses_the_rerun(
    tmp_path, fee_host, new_dir
):
    from carbon.challenge_validator import infra_requeue

    root, ledger = _state_dir_door(tmp_path, fee_host)
    _failed(root, ledger, A)
    fees, policy, credit, receiver, cid = _credited(fee_host, A)
    fees._reserve(
        policy=policy,
        payment={"kind": "credit", "credit_id": credit},
        hotkey=FEE_HOTKEY,
        receiver=receiver,
        challenge_id=cid,
        challenge_version="2.5",
        known_finalized_head=9_600_105,
        door_id=cid + ":2.5:" + str(root / "attempts.sqlite3"),
        expected_submission_id=B,
    )
    _disabled_and_restarted(tmp_path, fee_host, root, new_dir=new_dir)
    out = infra_requeue.requeue(root, [A], apply=True)
    assert out["requeued"] == [] and out["refused"] == {A: "fee_credit_redeemed"}
    assert fees.credit_state_for_submission(A) == "RESERVED"


def test_c7_with_fees_off_a_requeue_is_unchanged(tmp_path, fee_host):
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A)
    assert infra_requeue._fee_refusal(root, A, apply=True) is None  # no fee ledger
    out = infra_requeue.requeue(root, [A], apply=True)
    assert out["requeued"] == [A] and out["refused"] == {}


def test_c7_a_configured_but_unarmed_fee_dir_changes_nothing(
    tmp_path, fee_host, monkeypatch
):
    from carbon.challenge_validator import infra_requeue
    from carbon.challenge_validator import submission_fee as sf

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A)
    fee_host.mkdir(mode=0o700)
    monkeypatch.setenv("CARBON_SUBMISSION_FEE_STATE_DIR", str(fee_host))
    # a state dir is configured but holds no ledger, and this door never charged a fee
    assert infra_requeue._fee_refusal(root, A, apply=True) is None
    # once this door has charged (its armed marker), a missing ledger refuses (fail closed)
    (root / sf.ARMED_FLAG_NAME).write_text("armed\n", encoding="ascii")
    assert infra_requeue._fee_refusal(root, A, apply=True) == "fee_ledger_unreadable"
    (root / sf.ARMED_FLAG_NAME).unlink()
    out = infra_requeue.requeue(root, [A], apply=True)
    assert out["requeued"] == [A] and out["refused"] == {}


def test_c7_a_requeue_withdraws_an_unredeemed_credit_first(
    tmp_path, fee_host, monkeypatch
):
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A)
    monkeypatch.setenv("CARBON_SUBMISSION_FEE_STATE_DIR", str(fee_host))
    fees, _policy, _credit, _receiver, _cid = _credited(fee_host, A)
    assert fees.credit_state_for_submission(A) == "AVAILABLE"
    out = infra_requeue.requeue(root, [A], apply=True)
    assert out["requeued"] == [A] and out["refused"] == {}
    assert fees.credit_state_for_submission(A) is None  # the re-run is the remedy now


def test_c7_a_requeue_is_refused_once_the_miner_holds_the_credit(
    tmp_path, fee_host, monkeypatch
):
    from carbon.challenge_validator import infra_requeue

    root, ledger = _root(tmp_path)
    _failed(root, ledger, A)
    monkeypatch.setenv("CARBON_SUBMISSION_FEE_STATE_DIR", str(fee_host))
    fees, policy, credit, receiver, cid = _credited(fee_host, A)
    fees._reserve(
        policy=policy,
        payment={"kind": "credit", "credit_id": credit},
        hotkey=FEE_HOTKEY,
        receiver=receiver,
        challenge_id=cid,
        challenge_version="2.5",
        known_finalized_head=9_600_105,
        door_id=cid + ":2.5:" + str(root / "attempts.sqlite3"),
        expected_submission_id=B,
    )
    dry = infra_requeue.requeue(root, [A])  # a dry run never reads the fee ledger
    assert dry["requeued"] == [A]
    out = infra_requeue.requeue(root, [A], apply=True)
    assert out["requeued"] == [] and out["refused"] == {A: "fee_credit_redeemed"}
    assert fees.credit_state_for_submission(A) == "RESERVED"
    assert not _kept(root, A, "marker.json").exists()  # nothing handed back
