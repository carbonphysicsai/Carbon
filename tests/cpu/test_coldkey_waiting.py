"""One waiting submission per coldkey (owner 14 Nov 2026, 23:36 CST: "1.0 and yes"; `coldkey_waiting`), and per HOTKEY
(owner 15 Nov 2026, 06:52 CST: "those 3 are fine."; a row's ``"per": "hotkey"``, the committed Motor 1.8 value).

At SUBMIT, before any intent or build, a NEW submission is refused while a hotkey of the same coldkey already has one
waiting on the door (queued, building, or built and not yet graded). The guard's own rules are tested on stub task views;
the wiring through the REAL `LeanRecipeAdapter.evaluate` (a real durable task provider and attempt ledger) on the
synthetic fixture Challenge. Synthetic hotkeys, coldkeys and ids only; the production values pinned are the committed
Motor 1.8, Motor 1.9, Ribbed Bracket 2.0 and AI chip cooling 1.0 limits.
"""

from __future__ import annotations

import json
import threading
from types import SimpleNamespace

import pytest

from carbon.challenge_validator import coldkey_waiting as cw

# --- the committed value ------------------------------------------------------------------------------------------


def test_the_committed_registry_sets_one_waiting_submission_per_hotkey_for_motor_1_8_and_rb_2_0():
    from pathlib import Path

    from carbon.development_session.research_campaign import descendant_path_allowed

    committed = json.loads(cw.REGISTRY.read_text())
    assert committed["schema"] == cw.SCHEMA
    standard = {"limit": 1, "per": "hotkey"}
    # the first versions of Motor, RB and Cooling keep the one waiting submission per hotkey they opened with
    for name in (
        "ai-chip-cooling 1.0",
        "ai-chip-cooling 1.1",
        "electric-motor-magnetics 1.10",
        "electric-motor-magnetics 1.8",
        "electric-motor-magnetics 1.9",
        "f08-ribbed-bracket 2.0",
        "f08-ribbed-bracket 2.1",
    ):
        assert committed["rows"][name] == standard, name
    assert cw.rule_for("electric-motor-magnetics", "1.8") == (1, "hotkey")
    assert cw.limit_for("electric-motor-magnetics", "1.8") == 1
    assert cw.rule_for("electric-motor-magnetics", "1.9") == (1, "hotkey")
    assert cw.rule_for("f08-ribbed-bracket", "2.0") == (1, "hotkey")
    assert cw.rule_for("ai-chip-cooling", "1.0") == (1, "hotkey")
    for other in (
        ("electric-motor-magnetics", "1.7"),
        ("chip-cold-plate", "1.8"),
        ("f08-ribbed-bracket", "1.7"),
    ):
        assert cw.rule_for(*other) is None and cw.limit_for(*other) is None
    root = Path(cw.REGISTRY).resolve().parents[2]
    record = json.loads(
        (root / "docs/records/2026-11-15-hotkey-waiting-limit.json").read_text()
    )
    rb20 = json.loads(
        (root / "docs/records/2026-11-29-rb20-hotkey-waiting-limit.json").read_text()
    )
    motor19 = json.loads(
        (root / "docs/records/2026-12-04-motor19-hotkey-waiting-limit.json").read_text()
    )
    cooling_record = "docs/records/2026-12-04-chip-cooling-hotkey-waiting-limit.json"
    cooling = json.loads((root / cooling_record).read_text())
    relaunch_record = "docs/records/2026-12-06-relaunch-hotkey-waiting-limit.json"
    relaunch = json.loads((root / relaunch_record).read_text())
    # a row of the standard value (1 per hotkey) needs no record of its own, so a new Challenge adds none; a row with any
    # other value is one owner record's, and no row is in two records
    records = (record, rb20, motor19, cooling, relaunch)
    names = [name for r in records for name in r["values"]]
    assert len(names) == len(set(names))
    merged = {name: v for r in records for name, v in r["values"].items()}
    rows = committed["rows"]
    assert all(rows[name] == value for name, value in merged.items())
    assert {n: v for n, v in rows.items() if v != standard} == {
        n: v for n, v in merged.items() if v != standard
    }
    assert [w["verbatim"] for w in relaunch["owner_words"]] == [
        "Same as now (Recommended)"
    ]
    assert [w["verbatim"] for w in cooling["owner_words"]] == [
        "Yes, 1 waiting per hotkey"
    ]
    assert [w["verbatim"] for w in motor19["owner_words"]] == [
        "Yes, 1 waiting per hotkey (Recommended)"
    ]
    assert [w["verbatim"] for w in rb20["owner_words"]] == [
        (
            "approved: RB 2.0 opens with one waiting submission per hotkey "
            "(coldkey_waiting_limit row as Motor 1.8's)."
        )
    ]
    assert [w["verbatim"] for w in record["owner_words"]] == ["those 3 are fine."]
    first = json.loads(
        (root / "docs/records/2026-11-14-coldkey-waiting-limit.json").read_text()
    )
    assert [w["verbatim"] for w in first["owner_words"]] == ["1.0 and yes"]
    # a values-only path: the limit can change (or go off) without a code change
    assert descendant_path_allowed(
        Path(cw.REGISTRY).resolve().relative_to(root).as_posix()
    )


@pytest.mark.parametrize(
    "row",
    [
        None,
        {},
        {"limit": 0},
        {"limit": True},
        {"limit": 1.0},
        {"limit": 1, "x": 2},
        {"limit": 1, "per": "subnet"},
        {"limit": 1, "per": None},
        {"limit": 1, "per": "hotkey", "x": 2},
    ],
)
def test_a_missing_or_malformed_row_is_off(tmp_path, row):
    path = tmp_path / "limit.json"
    rows = {} if row is None else {"c 1.0": row}
    path.write_text(json.dumps({"schema": cw.SCHEMA, "rows": rows}))
    assert cw.limit_for("c", "1.0", path=path) is None
    path.write_text("{not json")
    assert cw.limit_for("c", "1.0", path=path) is None
    assert cw.limit_for("c", "1.0", path=tmp_path / "absent.json") is None
    assert cw.rule_for("c", "1.0", path=path) is None


@pytest.mark.parametrize(
    ("row", "rule"),
    [
        ({"limit": 1}, (1, "coldkey")),
        ({"limit": 2, "per": "coldkey"}, (2, "coldkey")),
        ({"limit": 1, "per": "hotkey"}, (1, "hotkey")),
    ],
)
def test_a_row_counts_per_coldkey_unless_it_says_per_hotkey(tmp_path, row, rule):
    path = tmp_path / "limit.json"
    path.write_text(json.dumps({"schema": cw.SCHEMA, "rows": {"c 1.0": row}}))
    assert cw.rule_for("c", "1.0", path=path) == rule
    assert cw.limit_for("c", "1.0", path=path) == rule[0]


# --- the guard on stub views --------------------------------------------------------------------------------------


class _View:
    def __init__(self, state):
        self.state = SimpleNamespace(value=state)


class _Snapshot:
    def __init__(self, coldkeys):
        self.coldkeys = coldkeys

    def resolve(self, hotkey):
        coldkey = self.coldkeys.get(hotkey)
        return None if coldkey is None else SimpleNamespace(coldkey=coldkey)


COLDKEYS = {"hk-a1": "ck-a", "hk-a2": "ck-a", "hk-b": "ck-b"}


def _guard(views, *, pending=(), coldkeys=COLDKEYS, snapshot=True):
    opened = {
        hotkey: SimpleNamespace(_views={t: _View(s) for t, s in tasks.items()})
        for hotkey, tasks in views.items()
    }
    return cw.Guard(
        opened=lambda: opened,
        pending=lambda: list(pending),
        snapshot=lambda: _Snapshot(coldkeys) if snapshot else None,
    )


@pytest.mark.parametrize("state", ["QUEUED", "RUNNING", "CANCEL_REQUESTED"])
def test_a_queued_or_building_submission_of_another_hotkey_of_the_coldkey_refuses_the_next(
    state,
):
    guard = _guard({"hk-a1": {"t1": state}})
    code, message = guard.refusal(hotkey="hk-a2", task_id="t2", limit=1)
    assert code == cw.CODE and "coldkey" in message and "Nothing was built" in message
    # the same hotkey too (a hotkey is one of its coldkey's hotkeys)
    assert guard.refusal(hotkey="hk-a1", task_id="t2", limit=1)[0] == cw.CODE


def test_another_coldkey_is_never_held_back():
    guard = _guard({"hk-a1": {"t1": "QUEUED"}})
    assert guard.refusal(hotkey="hk-b", task_id="t2", limit=1) is None


def test_built_counts_while_ungraded_and_frees_the_place_once_graded():
    """Only queued / building / built-and-ungraded holds the place. ANY terminal state frees it: the grade round writes a
    marker (it leaves `AutoGrader.pending`) for every grade it settles (GRADED, a limit refusal at grading, the
    candidate's wall stop or early stop = CANDIDATE_FAILED, FAILED incl. an infrastructure give-back), and a build that
    failed, was cancelled or ended on infrastructure is never a waiting state."""
    assert (
        _guard({"hk-a1": {"t1": "SUCCEEDED"}}, pending=["t1"]).refusal(
            hotkey="hk-a2", task_id="t2", limit=1
        )[0]
        == cw.CODE
    )
    # graded (no longer pending), failed or cancelled: nothing waits
    for state, pending in (
        ("SUCCEEDED", []),
        ("FAILED", ["t1"]),
        ("CANCELLED", ["t1"]),
        ("FAILED_INFRA", ["t1"]),
    ):
        guard = _guard({"hk-a1": {"t1": state}}, pending=pending)
        assert guard.refusal(hotkey="hk-a2", task_id="t2", limit=1) is None, state


def test_a_built_task_the_grade_round_cannot_grade_now_never_holds_the_coldkey_for_good():
    """`AutoGrader.stalled` (an owned task or verified attempt it cannot read): pending forever, so it must not hold."""
    guard = cw.Guard(
        opened=lambda: {"hk-a1": SimpleNamespace(_views={"t1": _View("SUCCEEDED")})},
        pending=lambda: ["t1"],
        snapshot=lambda: _Snapshot(COLDKEYS),
        stalled=lambda: {"t1"},
    )
    assert guard.refusal(hotkey="hk-a2", task_id="t2", limit=1) is None


def test_the_grade_round_records_a_not_yet_task_as_stalled_and_a_building_one_not(
    tmp_path,
):
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_auto_grade import A, B, C, _grader

    from carbon.challenge_validator.lean_recipe_retention import RetentionUnavailable

    grader, _intake = _grader(
        tmp_path,
        [A, B, C],
        {
            A: RetentionUnavailable("owned_task_unavailable"),
            B: RetentionUnavailable("task_not_succeeded"),
            C: "sha256:" + "3" * 64,
        },
    )
    assert grader.run_once() == (C, "GRADED")
    assert grader.stalled == {A}


def test_an_unreadable_provider_map_fails_open_and_is_said_once(monkeypatch):
    said = []
    monkeypatch.setattr(
        "carbon.battery.intake.log", lambda event, **fields: said.append(event)
    )
    guard = cw.Guard(
        opened=lambda: None, pending=list, snapshot=lambda: _Snapshot(COLDKEYS)
    )
    for _ in range(3):
        assert guard.refusal(hotkey="hk-a2", task_id="t2", limit=1) is None
    assert said == ["coldkey_waiting_unreadable"]


def test_the_receiver_installs_the_guard_with_every_input():
    """A tripwire on the wiring (a wrong attribute would fail open, said once): serve() builds the guard from the open
    providers, the grader's pending list and stalled set, and the snapshot window."""
    import inspect

    from carbon.challenge_validator import direct_receiver

    source = inspect.getsource(direct_receiver.serve)
    for part in (
        "coldkey_waiting.Guard(",
        '"_providers"',
        "pending=grader.pending",
        "snapshot=window.latest",
        'getattr(grader, "stalled"',
        "pending_one=grader.is_pending",
    ):
        assert part in source, part
    assert "self._providers = {}" in inspect.getsource(direct_receiver.OwnerProviders)


def test_a_resend_of_the_same_submission_is_never_refused():
    guard = _guard({"hk-a1": {"t1": "QUEUED"}})
    assert guard.refusal(hotkey="hk-a1", task_id="t1", limit=1) is None


def test_the_limit_is_the_registered_value():
    guard = _guard({"hk-a1": {"t1": "QUEUED"}})
    assert guard.refusal(hotkey="hk-a2", task_id="t2", limit=2) is None
    guard = _guard({"hk-a1": {"t1": "QUEUED", "t3": "RUNNING"}})
    assert guard.refusal(hotkey="hk-a2", task_id="t2", limit=2)[0] == cw.CODE


def test_an_unresolved_submitter_is_refused_on_the_existing_retry_code_never_a_new_coldkey():
    guard = _guard({})
    code, message = guard.refusal(hotkey="hk-unknown", task_id="t2", limit=1)
    assert code == "allowance_group_unresolved" and "Try again later" in message


def test_a_waiting_task_whose_owner_cannot_be_resolved_counts_for_no_coldkey():
    guard = _guard({"hk-gone": {"t1": "QUEUED"}})
    assert guard.refusal(hotkey="hk-a1", task_id="t2", limit=1) is None


def test_a_read_that_cannot_be_made_never_refuses():
    assert (
        _guard({"hk-a1": {"t1": "QUEUED"}}, snapshot=False).refusal(
            hotkey="hk-a2", task_id="t2", limit=1
        )
        is None
    )

    def broken():
        raise RuntimeError("store busy")

    guard = cw.Guard(
        opened=lambda: {"hk-a1": SimpleNamespace(_views={"t1": _View("SUCCEEDED")})},
        pending=broken,
        snapshot=lambda: _Snapshot(COLDKEYS),
    )
    assert guard.refusal(hotkey="hk-a2", task_id="t2", limit=1) is None
    assert (
        cw.Guard(
            opened=lambda: None, pending=list, snapshot=lambda: _Snapshot(COLDKEYS)
        ).refusal(hotkey="hk-a2", task_id="t2", limit=1)
        is None
    )


# --- per hotkey ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("state", ["QUEUED", "RUNNING", "CANCEL_REQUESTED"])
def test_per_hotkey_only_the_same_hotkeys_waiting_submission_refuses_the_next(state):
    guard = _guard({"hk-a1": {"t1": state}})
    code, message = guard.refusal(hotkey="hk-a1", task_id="t2", limit=1, per="hotkey")
    assert code == cw.HOTKEY_CODE and message == cw.HOTKEY_MESSAGE
    assert "per hotkey" in message and "Nothing was built" in message
    # a miner may withdraw its own queued submission (owner GO 15 Nov 2026): the refusal says so
    assert (
        "withdraw it while it is still queued, if this validator offers withdrawal"
        in message
    )
    # another hotkey of the SAME coldkey is not held back any more, nor one of another coldkey
    assert guard.refusal(hotkey="hk-a2", task_id="t2", limit=1, per="hotkey") is None
    assert guard.refusal(hotkey="hk-b", task_id="t2", limit=1, per="hotkey") is None


def test_per_hotkey_needs_no_chain_snapshot_and_never_refuses_an_unresolved_coldkey():
    queued = {"hk-new": {"t1": "QUEUED"}}
    for guard in (_guard(queued, snapshot=False), _guard(queued, coldkeys={})):
        refused = guard.refusal(hotkey="hk-new", task_id="t2", limit=1, per="hotkey")
        assert refused[0] == cw.HOTKEY_CODE
        other = guard.refusal(hotkey="hk-other", task_id="t2", limit=1, per="hotkey")
        assert other is None


def test_per_hotkey_keeps_the_resend_built_and_limit_rules():
    guard = _guard({"hk-a1": {"t1": "QUEUED"}})
    assert guard.refusal(hotkey="hk-a1", task_id="t1", limit=1, per="hotkey") is None
    assert guard.refusal(hotkey="hk-a1", task_id="t2", limit=2, per="hotkey") is None
    built = _guard({"hk-a1": {"t1": "SUCCEEDED"}}, pending=["t1"])
    refused = built.refusal(hotkey="hk-a1", task_id="t2", limit=1, per="hotkey")
    assert refused[0] == cw.HOTKEY_CODE
    graded = _guard({"hk-a1": {"t1": "SUCCEEDED"}}, pending=[])
    assert graded.refusal(hotkey="hk-a1", task_id="t2", limit=1, per="hotkey") is None
    for ended in ("FAILED", "CANCELLED"):
        done = _guard({"hk-a1": {"t1": ended}})
        assert done.refusal(hotkey="hk-a1", task_id="t2", limit=1, per="hotkey") is None


# --- the wiring through the REAL adapter --------------------------------------------------------------------------


def _door(tmp_path, monkeypatch, *, limit=1, per=None):
    from test_direct_v3_durable_tasks import _fixture

    from carbon.challenge_kit.synthetic_linear_field_2d import bundle_material_v5
    from carbon.challenge_validator import Adapters, AttemptLedger, Validator
    from carbon.challenge_validator.lean_recipe import LeanRecipeAdapter

    request, provider_factory, discovery = _fixture(
        tmp_path, monkeypatch, material=bundle_material_v5()
    )
    provider = provider_factory()
    root = tmp_path / "attempts"
    root.mkdir(mode=0o700)
    root.chmod(0o700)
    ledger = AttemptLedger(root / "ledger.sqlite3")
    adapter = LeanRecipeAdapter(
        discovery, lambda owner: provider if owner == "miner" else None, ledger
    )
    registry = tmp_path / "limit.json"
    rows = (
        {}
        if limit is None
        else {
            f"{adapter.challenge_id} {adapter.challenge_version}": {
                "limit": limit,
                **({} if per is None else {"per": per}),
            }
        }
    )
    registry.write_text(json.dumps({"schema": cw.SCHEMA, "rows": rows}))
    monkeypatch.setattr(cw, "REGISTRY", registry)
    adapter.coldkey_waiting = cw.Guard(
        opened=lambda: {"miner": provider},
        pending=list,
        snapshot=lambda: _Snapshot({"miner": "ck-miner"}),
    )
    return request, adapter, ledger, Validator(Adapters([adapter]), ledger), provider


def _submit(door, adapter, recipe, sequence):
    from carbon.challenge_validator import Submission

    return door.evaluate(
        Submission(
            "miner",
            {"sequence": sequence, "digest": f"{sequence:064x}"},
            adapter.challenge_id,
            adapter.challenge_version,
            json.dumps(recipe, sort_keys=True),
            adapter.contract_digest,
        )
    )


def _other(recipe):
    changed = json.loads(json.dumps(recipe))
    changed["procedure"]["configuration"] = {"variant": 2}
    return changed


def _intents(ledger):
    with ledger._db() as db:
        return db.execute("SELECT COUNT(*) FROM recipe_task_intents").fetchone()[0]


def test_through_the_real_adapter_a_second_waiting_submission_is_refused_before_any_intent(
    tmp_path, monkeypatch
):
    request, adapter, ledger, door, provider = _door(tmp_path, monkeypatch)
    first = _submit(door, adapter, request.recipe, 1)
    assert first["kind"] == "OUTCOME"
    sid = first["outcome"]["submission_id"]
    assert provider._views[sid].state.value == "QUEUED"
    intents = _intents(ledger)
    refused = _submit(door, adapter, _other(request.recipe), 2)
    assert (refused["kind"], refused["code"]) == ("UNAVAILABLE", cw.CODE)
    assert refused["retry"]["message"] == cw.MESSAGE
    assert _intents(ledger) == intents  # nothing written, nothing started
    assert list(provider._views) == [sid]
    # the SAME recipe again (a resend of the waiting submission) is not refused by this rule
    again = _submit(door, adapter, request.recipe, 3)
    assert again["kind"] == "OUTCOME"
    assert again["outcome"]["submission_id"] == sid


def test_through_the_real_adapter_per_hotkey_a_second_waiting_submission_is_refused(
    tmp_path, monkeypatch
):
    request, adapter, ledger, door, provider = _door(
        tmp_path, monkeypatch, per="hotkey"
    )
    sid = _submit(door, adapter, request.recipe, 1)["outcome"]["submission_id"]
    intents = _intents(ledger)
    refused = _submit(door, adapter, _other(request.recipe), 2)
    assert (refused["kind"], refused["code"]) == ("UNAVAILABLE", cw.HOTKEY_CODE)
    assert refused["retry"]["message"] == cw.HOTKEY_MESSAGE
    assert _intents(ledger) == intents and list(provider._views) == [sid]


def test_through_the_real_adapter_with_no_registered_limit_nothing_changes(
    tmp_path, monkeypatch
):
    request, adapter, _ledger, door, provider = _door(tmp_path, monkeypatch, limit=None)
    assert _submit(door, adapter, request.recipe, 1)["kind"] == "OUTCOME"
    second = _submit(door, adapter, _other(request.recipe), 2)
    assert second["kind"] == "OUTCOME" and len(provider._views) == 2


def test_the_lock_is_held_until_the_task_has_started(tmp_path, monkeypatch):
    """Two hotkeys of one coldkey can never both pass: the guard's lock FOR THAT COLDKEY is held from the check to the
    task's start; it is that coldkey's lock only, never one for the whole door (LOCK + CACHE AUDIT #14).
    """
    request, adapter, _ledger, door, provider = _door(tmp_path, monkeypatch)
    guard = adapter.coldkey_waiting
    seen = []
    real_start = provider.start_research_task

    def start(*args, **kwargs):
        seen.append(sorted(key for key, lock in guard._locks.items() if lock.locked()))
        return real_start(*args, **kwargs)

    monkeypatch.setattr(provider, "start_research_task", start)
    assert _submit(door, adapter, request.recipe, 1)["kind"] == "OUTCOME"
    assert len(seen) == 1 and len(seen[0]) == 1 and seen[0][0].startswith("c:")
    assert not any(lock.locked() for lock in guard._locks.values())
    assert all(
        isinstance(lock, type(threading.Lock())) for lock in guard._locks.values()
    )


def _race(monkeypatch, *, locked):
    """Two hotkeys of ONE coldkey released at the same instant through `LeanRecipeAdapter._coldkey_place`; each, once
    past the check, starts its task (a QUEUED view) a moment later, as the real start does.
    """
    import contextlib
    import time

    from carbon.challenge_validator.interface import Unavailable
    from carbon.challenge_validator.lean_recipe import LeanRecipeAdapter

    providers = {
        "hk-a1": SimpleNamespace(_views={}),
        "hk-a2": SimpleNamespace(_views={}),
    }
    guard = cw.Guard(
        opened=lambda: providers,
        pending=list,
        snapshot=lambda: _Snapshot(COLDKEYS),
    )
    if not locked:
        # the control: the same check with no lock
        guard.lock_for = lambda key: contextlib.nullcontext()
    monkeypatch.setattr(cw, "rule_for", lambda challenge, version: (1, "coldkey"))
    adapter = SimpleNamespace(
        coldkey_waiting=guard, challenge_id="c", challenge_version="1.0"
    )
    start = threading.Barrier(2)
    results = []

    def submit(hotkey, task_id):
        start.wait()
        try:
            with LeanRecipeAdapter._coldkey_place(adapter, hotkey, task_id):
                time.sleep(0.05)
                providers[hotkey]._views[task_id] = _View("QUEUED")
            results.append("admitted")
        except Unavailable as refused:
            results.append(refused.code)

    threads = [
        threading.Thread(target=submit, args=("hk-a1", "t1")),
        threading.Thread(target=submit, args=("hk-a2", "t2")),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    return sorted(results)


def test_two_hotkeys_of_one_coldkey_at_the_same_instant_only_one_is_admitted(
    monkeypatch,
):
    assert _race(monkeypatch, locked=True) == sorted(["admitted", cw.CODE])
    # the control proves the test sees the race: without the lock both would pass
    assert _race(monkeypatch, locked=False) == ["admitted", "admitted"]


@pytest.mark.parametrize(
    ("state", "pending"),
    [
        ("SUCCEEDED", ["t1"]),
        ("SUCCEEDED", []),
        ("FAILED", ["t1"]),
        ("QUEUED", []),
    ],
)
def test_the_per_task_pending_read_decides_exactly_as_the_list(state, pending):
    """Submit latency (live 116 21 Nov 2026): the guard asks ``pending_one(task)`` per BUILT task instead of reading the
    grader's whole ungraded list under the coldkey's lock; the same answer every time, and the list is never read.
    """
    views = {"hk-a1": {"t1": state}}
    by_list = _guard(views, pending=pending).refusal(
        hotkey="hk-a2", task_id="t2", limit=1
    )
    asked = []
    one = _guard(views, pending=pending)
    one._pending = lambda: (_ for _ in ()).throw(
        AssertionError("the whole list was read")
    )
    one._pending_one = lambda task: asked.append(task) or task in pending
    assert one.refusal(hotkey="hk-a2", task_id="t2", limit=1) == by_list
    assert asked == (["t1"] if state == "SUCCEEDED" else [])
