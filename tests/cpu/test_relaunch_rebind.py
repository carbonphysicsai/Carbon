"""The one-time operator re-bind regrade (`relaunch_rebind`; the owner's relaunch regrade line).

Claims:
1. only allow-listed submission ids are prepared; a non-listed id refuses;
2. the request line carries the ORIGINAL submission: the signed strategy text, the signed request's sha256 and time,
   and the graph bytes the old door retained, byte-equal; a changed signed request or retained graph refuses;
3. only the recipe's ``challenge`` block is re-bound; every other miner value is unchanged;
4. an open door applies nothing (and refuses to start the applier; the receiver config refuses it without the closed
   flag);
5. on a closed door each line is admitted once, under the original hotkey, fee off, with its provenance in the receipt,
   the original graph bytes staged, its one limit bypass marked before the admission; a redeemed credit refuses; a
   waiting coldkey is tried again next pass;
6. the credit guard reads only the OLD door's own recorded fee ledgers (none found refuses; none is ever created), and
   an admitted regrade consumes the original's settlement so it never mints again;
7. nothing is applied, and the applier does not start, unless crowns are paused.

Synthetic fixtures only. The end-to-end run is on a scratch door on the host.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from carbon.challenge_validator import direct_receiver, submission_fee
from carbon.challenge_validator import relaunch_rebind as rr
from carbon.development_session.profile import digest
from carbon.level4 import staging, submission
from carbon.transport.models import PROTOCOL, canonical

CHALLENGE = "electric-motor-magnetics"
TASK, OTHER = "rtsk_" + "a" * 16, "rtsk_" + "b" * 16
HOTKEY = "5" + "H" * 47
KIT = {
    "id": CHALLENGE,
    "version": "1.10",
    "train_digest": "sha256:" + "1" * 64,
    "interface_digest": "sha256:" + "2" * 64,
    "construction_limits_digest": "sha256:" + "3" * 64,
    "not_a_challenge_key": "x",
}


def _envelope():
    doc = json.dumps({"graphs": {}}, sort_keys=True).encode()
    files = {submission.name(doc): doc}
    manifest = json.dumps({"documents": {"forward": submission.name(doc)}}).encode()
    found = staging.envelope(manifest, files)
    return (
        json.dumps(found, sort_keys=True, separators=(",", ":")).encode(),
        found["submission"],
    )


def _strategy(submission_digest):
    return {
        "challenge": {
            "id": CHALLENGE,
            "version": "1.9",
            "train_digest": "sha256:" + "9" * 64,
            "interface_digest": "sha256:" + "8" * 64,
            "construction_limits_digest": "sha256:" + "7" * 64,
        },
        "source": {"kind": "graph", "submission_digest": submission_digest},
        "training": {"epochs": 7, "learning_rate": 0.00123},
        "seed": 41,
    }


def _old_root(tmp_path, *, challenge=CHALLENGE):
    root = tmp_path / "old-root"
    root.mkdir()
    envelope, found = _envelope()
    strategy_json = json.dumps(_strategy(found), indent=1)
    body = canonical(
        {
            "protocol": PROTOCOL,
            "network": "test",
            "genesis": "genesis",
            "netuid": 7,
            "challenge_id": challenge,
            "challenge_version": "1.9",
            "snapshot": "snap-1",
            "session": "session-1",
            "request": "request-1",
            "tool": "construction_submit",
            "fields": {
                "strategy_json": strategy_json,
                "contract_digest": "sha256:" + "c" * 64,
            },
        }
    )
    with closing(sqlite3.connect(root / "attempts.sqlite3")) as db, db:
        db.execute(
            "CREATE TABLE attempts(seq INTEGER PRIMARY KEY AUTOINCREMENT, at_ns INTEGER NOT NULL, "
            "kind TEXT NOT NULL, code TEXT, hotkey TEXT, contract_digest TEXT, receipt TEXT, "
            "submission_sha256 TEXT NOT NULL, submission_id TEXT, state TEXT)"
        )
        db.execute(
            "INSERT INTO attempts(at_ns, kind, hotkey, receipt, submission_sha256, submission_id) "
            "VALUES(?,?,?,?,?,?)",
            (
                5,
                "OUTCOME",
                HOTKEY,
                json.dumps({"sequence": 11, "digest": "d" * 64, "block": 1000}),
                "s",
                TASK,
            ),
        )
    with closing(sqlite3.connect(root / "submission_terms.sqlite3")) as db, db:
        db.execute(
            "CREATE TABLE acceptance(receipt_sequence INTEGER PRIMARY KEY, receipt_digest TEXT, "
            "hotkey TEXT, challenge_id TEXT, challenge_version TEXT, terms_version TEXT, "
            "terms_sha256 TEXT, finalized_block INTEGER, request_sha256 TEXT, request_body BLOB, "
            "auth_headers TEXT, recorded_utc TEXT)"
        )
        db.execute(
            "INSERT INTO acceptance VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                11,
                "d" * 64,
                HOTKEY,
                challenge,
                "1.9",
                "t1",
                "e" * 64,
                1000,
                hashlib.sha256(body).hexdigest(),
                body,
                "{}",
                "2026-12-05T10:00:00Z",
            ),
        )
    owner = root / "owners" / hashlib.sha256(HOTKEY.encode()).hexdigest()
    (owner / "tasks").mkdir(parents=True)
    with closing(sqlite3.connect(owner / "tasks" / "direct-tasks.sqlite3")) as db, db:
        db.execute(
            "CREATE TABLE direct_task_sources(id TEXT PRIMARY KEY, body BLOB NOT NULL, digest TEXT NOT NULL)"
        )
        db.execute(
            "INSERT INTO direct_task_sources VALUES(?,?,?)",
            (TASK, b"", digest(envelope)),
        )
    sources = owner / "ledger" / "direct-task-sources"
    sources.mkdir(parents=True)
    (sources / (hashlib.sha256(TASK.encode()).hexdigest() + ".json")).write_bytes(
        envelope
    )
    _fee_ledger(tmp_path, root)
    return root, envelope, strategy_json, body


def _fee_ledger(tmp_path, root):
    """The old door's host fee ledger, recorded in its root as the serving receiver records it, with the paid
    original's settlement."""
    fees = tmp_path / "fees"
    fees.mkdir()
    submission_fee.record_ledger_location(
        root, state_dir=fees, netuid=116, policy_path=fees / "policy.json"
    )
    path = fees / submission_fee.ledger_file_name(116)
    submission_fee.FeeLedger(path)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "INSERT INTO fee_settlements(submission_id, current_leaf_submission_id, hotkey, challenge_id, "
            "challenge_version, policy_version, payment_kind, payment_ref, amount_rao, alpha_burned_rao, "
            "lifecycle_state, admitted_utc) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                TASK,
                TASK,
                HOTKEY,
                CHALLENGE,
                "1.9",
                "p1",
                "BURN",
                "burn-1",
                1,
                1,
                "ADMITTED",
                "2026-12-05T10:00:00Z",
            ),
        )
    return path


def _allow_list(tmp_path, *ids):
    path = tmp_path / "paid.tsv"
    path.write_text(
        "exam\ttask_id\thotkey\n"
        + "".join(f"{CHALLENGE} 1.9\t{i}\t{HOTKEY}\n" for i in ids)
    )
    return path


def _prepare(tmp_path, root, **kwargs):
    out = tmp_path / "requests" / "rebind.jsonl"
    found = rr.prepare(root, _allow_list(tmp_path, TASK), CHALLENGE, out, **kwargs)
    return out, found


def test_a_non_listed_id_refuses(tmp_path):
    root, *_ = _old_root(tmp_path)
    with pytest.raises(rr.RebindRefused) as caught:
        _prepare(tmp_path, root, ids=[OTHER])
    assert caught.value.code == "rebind_not_listed"
    bad = tmp_path / "bad.tsv"
    bad.write_text("exam\tid\n" + f"x\t{TASK}\n")
    with pytest.raises(rr.RebindRefused) as caught:
        rr.read_allow_list(bad)
    assert caught.value.code == "rebind_allow_list_invalid"


def test_the_request_line_carries_the_original_submission(tmp_path):
    root, envelope, strategy_json, body = _old_root(tmp_path)
    out, (written, refused) = _prepare(tmp_path, root)
    assert (written, refused) == (1, {})
    (entry,) = [json.loads(line) for line in out.read_text().splitlines()]
    assert set(entry) == rr.ENTRY_KEYS
    # the graph upload byte-equal, the signed strategy text unchanged, the provenance present
    assert base64.b64decode(entry["graph_envelope"]) == envelope
    assert entry["strategy_json"] == strategy_json
    assert entry["original_request_sha256"] == hashlib.sha256(body).hexdigest()
    assert entry["original_submit_utc"] == "2026-12-05T10:00:00Z"
    assert entry["original_receipt"] == {
        "sequence": 11,
        "digest": "d" * 64,
        "block": 1000,
    }
    assert entry["operator_rebind_of"] == TASK and entry["hotkey"] == HOTKEY
    assert entry["owner_line"] == rr.OWNER_LINE
    if os.name == "posix":
        assert oct(out.stat().st_mode & 0o777) == oct(0o600)
        assert rr.read_requests(out) == [entry]
    # never overwritten
    with pytest.raises(rr.RebindRefused):
        _prepare(tmp_path, root)


def test_a_changed_original_refuses(tmp_path):
    root, envelope, *_ = _old_root(tmp_path)
    owner = root / "owners" / hashlib.sha256(HOTKEY.encode()).hexdigest()
    retained = (
        owner
        / "ledger"
        / "direct-task-sources"
        / (hashlib.sha256(TASK.encode()).hexdigest() + ".json")
    )
    retained.write_bytes(envelope + b" ")
    with pytest.raises(rr.RebindRefused) as caught:
        rr.original_submission(root, TASK, CHALLENGE)
    assert caught.value.code == "rebind_graph_source_differs"
    retained.write_bytes(envelope)
    with closing(sqlite3.connect(root / "submission_terms.sqlite3")) as db, db:
        db.execute("UPDATE acceptance SET request_sha256=?", ("0" * 64,))
    with pytest.raises(rr.RebindRefused) as caught:
        rr.original_submission(root, TASK, CHALLENGE)
    assert caught.value.code == "rebind_signed_request_differs"
    with pytest.raises(rr.RebindRefused) as caught:
        rr.original_submission(root, OTHER, CHALLENGE)
    assert caught.value.code == "rebind_no_admission"


def test_the_old_doors_own_fee_ledger_is_required_never_created(tmp_path):
    root, *_ = _old_root(tmp_path)
    location = root / submission_fee.LEDGER_LOCATION_NAME
    record = location.read_bytes()
    location.unlink()
    with pytest.raises(rr.RebindRefused) as caught:
        _prepare(tmp_path, root)
    assert caught.value.code == "rebind_fee_ledger_missing"
    entry = {"old_root": str(root), "operator_rebind_of": TASK}
    assert rr._void_credit(entry) == "rebind_fee_ledger_missing"
    # a recorded ledger that is gone is the same refusal, and no empty ledger is created in its place
    location.write_bytes(record)
    ledger = tmp_path / "fees" / submission_fee.ledger_file_name(116)
    ledger.unlink()
    assert rr._void_credit(entry) == "rebind_fee_ledger_missing"
    assert not ledger.exists()


def test_an_admitted_regrade_consumes_the_original_settlement(tmp_path):
    root, *_ = _old_root(tmp_path)
    entry = {"old_root": str(root), "operator_rebind_of": TASK}
    assert rr._consume_settlement(entry) == 1
    path = tmp_path / "fees" / submission_fee.ledger_file_name(116)
    with closing(sqlite3.connect(path)) as db:
        (state,) = db.execute(
            "SELECT lifecycle_state FROM fee_settlements WHERE submission_id=?",
            (TASK,),
        ).fetchone()
    assert state == "CONSUMED_TERMINAL"


def test_another_challenges_submission_is_not_prepared(tmp_path):
    root, *_ = _old_root(tmp_path, challenge="ai-chip-cooling")
    _out, (written, refused) = _prepare(tmp_path, root)
    assert (written, refused) == (0, {TASK: "rebind_other_challenge"})


def test_only_the_challenge_block_is_rebound(tmp_path):
    _root, _envelope_bytes, strategy_json, _body = _old_root(tmp_path)
    rebound = json.loads(rr.rebound_strategy(strategy_json, KIT))
    original = json.loads(strategy_json)
    assert rebound["challenge"] == {k: KIT[k] for k in rr.CHALLENGE_BLOCK}
    kept = {k: v for k, v in rebound.items() if k != "challenge"}
    assert kept == {k: v for k, v in original.items() if k != "challenge"}
    for bad in ("[]", "{}", "not json", json.dumps({"challenge": 3})):
        with pytest.raises(rr.RebindRefused):
            rr.rebound_strategy(bad, KIT)


def test_the_output_interface_digest_follows_the_new_interface_in_the_same_form():
    # the output digest is a copy of the challenge interface digest or its self-trust declaration form; a rebound
    # challenge block would leave it naming the OLD interface (construction_recipe_output_invalid on every regrade)
    from carbon.development_session.construction_recipe import trust_declaration_digest

    old = _strategy("sha256:" + "a" * 64)
    new = KIT["interface_digest"]
    for signed, expected in (
        (old["challenge"]["interface_digest"], new),
        (
            trust_declaration_digest(old["challenge"]["interface_digest"]),
            trust_declaration_digest(new),
        ),
        ("sha256:" + "c" * 64, "sha256:" + "c" * 64),  # neither form: left as signed
    ):
        strategy = {**old, "output": {"format": "graph", "interface_digest": signed}}
        rebound = json.loads(rr.rebound_strategy(json.dumps(strategy), KIT))
        assert rebound["output"] == {"format": "graph", "interface_digest": expected}
        assert {
            k: v for k, v in rebound.items() if k not in ("challenge", "output")
        } == {k: v for k, v in strategy.items() if k not in ("challenge", "output")}


class FakeIntake:
    def __init__(self, closed, results=()):
        self.closed_to_new_submissions = closed
        self.challenge = SimpleNamespace(challenge_id=CHALLENGE, version="1.10")
        self.adapter = SimpleNamespace(
            _kit=KIT, contract_digest="sha256:" + "f" * 64, ledger=None
        )
        self.window = SimpleNamespace(
            latest=lambda: SimpleNamespace(finalized_block=5000)
        )
        self.results = list(results)
        self.admitted = []
        self.order = []

    def _admit(self, submitted):
        self.order.append("admit")
        self.admitted.append(submitted)
        return self.results.pop(0)


def _outcome(task):
    return {"kind": "OUTCOME", "code": None, "outcome": {"submission_id": task}}


@pytest.fixture
def hooks(monkeypatch):
    seen = {"staged": [], "requeued": [], "consumed": [], "credit": None}
    monkeypatch.setattr(rr, "_validate", lambda adapter, text: None)
    monkeypatch.setattr(rr, "interface_compatible", lambda text, kit: None)
    monkeypatch.setattr(rr, "_predict", lambda intake, submitted: "rtsk_" + "e" * 16)
    monkeypatch.setattr(rr, "_void_credit", lambda entry: seen["credit"])
    monkeypatch.setattr(
        rr, "_consume_settlement", lambda e: seen["consumed"].append(e["hotkey"])
    )

    def stage(intake, hotkey, envelope):
        seen["staged"].append((hotkey, envelope))
        return None, None

    def requeue(adapter, task):
        seen["requeued"].append(task)
        seen["order"].order.append("requeue")

    monkeypatch.setattr(rr, "_stage_graph", stage)
    monkeypatch.setattr(rr, "_mark_requeued", requeue)
    monkeypatch.setattr(rr, "read_requests", _plain_read)
    return seen


def _plain_read(path):
    # the shape checks without the POSIX mode check (the mode is claim 2's, on POSIX)
    return [json.loads(line) for line in path.read_text().splitlines()]


def _applied(out):
    return [json.loads(x) for x in (out.parent / rr.APPLIED).read_text().splitlines()]


def _requests(tmp_path):
    root, envelope, _strategy_json, _body = _old_root(tmp_path)
    out, _ = _prepare(tmp_path, root)
    return out, envelope


def _paused(tmp_path):
    """The operator's crown pause in the pool store's directory (`operator_pause`)."""
    folder = tmp_path / "state"
    folder.mkdir(exist_ok=True)
    flag = folder / "operator-pause.json"
    flag.write_text(json.dumps({"crowns_paused": True, "weights_paused": False}))
    flag.chmod(0o600)
    return folder


def test_an_open_door_applies_nothing(tmp_path, hooks):
    out, _ = _requests(tmp_path)
    intake = FakeIntake(closed=False, results=[_outcome("rtsk_new")])
    notes = []
    paused = _paused(tmp_path)
    found = rr.apply_pending(
        intake, out, pause_dir=paused, log=lambda e, **f: notes.append((e, f))
    )
    assert found == 0
    assert intake.admitted == [] and hooks["staged"] == []
    assert notes == [("relaunch_rebind_refused", {"code": "rebind_door_open"})]
    assert not (out.parent / rr.APPLIED).exists()
    with pytest.raises(rr.RebindRefused) as caught:
        rr.start(intake, out, pause_dir=paused)
    assert caught.value.code == "rebind_door_open"
    assert rr.apply_one(intake, json.loads(out.read_text()))[1] == "rebind_door_open"


def test_nothing_is_applied_while_crowns_are_not_paused(tmp_path, hooks):
    out, _ = _requests(tmp_path)
    intake = FakeIntake(closed=True, results=[_outcome("rtsk_" + "e" * 16)])
    running = tmp_path / "running"
    running.mkdir()
    for pause_dir in (None, running):
        assert rr.apply_pending(intake, out, pause_dir=pause_dir) == 1
        with pytest.raises(rr.RebindRefused) as caught:
            rr.start(intake, out, pause_dir=pause_dir)
        assert caught.value.code == "rebind_crowns_not_paused"
    assert intake.admitted == []
    assert not (out.parent / rr.APPLIED).exists()


def test_the_receiver_config_needs_the_closed_door(tmp_path, monkeypatch):
    from test_direct_receiver import _config

    path = str(tmp_path / "requests" / "rebind.jsonl")
    for extra, ok in (
        ({"relaunch_rebind_requests": path}, False),
        (
            {
                "relaunch_rebind_requests": "rebind.jsonl",
                "closed_to_new_submissions": True,
            },
            False,
        ),
        (
            {
                "relaunch_rebind_requests": path,
                "closed_to_new_submissions": True,
            },
            True,
        ),
    ):
        cfg = {**_config(tmp_path), **extra}
        monkeypatch.setattr(direct_receiver, "private_json", lambda _, c=cfg: c)
        if ok:
            assert direct_receiver.load_config(tmp_path / "config.json") == cfg
        else:
            with pytest.raises(ValueError):
                direct_receiver.load_config(tmp_path / "config.json")


def test_a_closed_door_admits_once_under_the_original_hotkey_with_provenance(
    tmp_path, hooks
):
    out, envelope = _requests(tmp_path)
    signed = json.loads(out.read_text())["original_request_sha256"]
    intake = FakeIntake(closed=True, results=[_outcome("rtsk_" + "e" * 16)])
    hooks["order"] = intake
    paused = _paused(tmp_path)
    assert rr.apply_pending(intake, out, pause_dir=paused) == 0
    (submitted,) = intake.admitted
    assert submitted.hotkey == HOTKEY
    assert submitted.challenge_version == "1.10"
    assert submitted.contract_digest == intake.adapter.contract_digest
    assert json.loads(submitted.strategy_json)["challenge"]["version"] == "1.10"
    assert submitted.receipt == {
        "sequence": 11,
        "digest": "d" * 64,
        "block": 5000,
        "original_block": 1000,
        "operator_rebind_of": TASK,
        "original_request_sha256": signed,
        "original_submit_utc": "2026-12-05T10:00:00Z",
        "owner_line": rr.OWNER_LINE,
    }
    # the original graph bytes are what is staged; the limit bypass is marked before the admission
    assert hooks["staged"] == [(HOTKEY, envelope)]
    assert hooks["requeued"] == ["rtsk_" + "e" * 16]
    assert intake.order == ["requeue", "admit"]
    # the admitted regrade consumes the original's settlement
    assert hooks["consumed"] == [HOTKEY]
    (line,) = _applied(out)
    assert line["final"] is True and line["new_task"] == "rtsk_" + "e" * 16
    assert line["operator_rebind_of"] == TASK and line["owner_line"] == rr.OWNER_LINE
    # once only
    assert rr.apply_pending(intake, out, pause_dir=paused) == 0
    assert len(intake.admitted) == 1


def test_a_redeemed_credit_refuses_and_a_waiting_coldkey_is_tried_again(
    tmp_path, hooks
):
    out, _ = _requests(tmp_path)
    paused = _paused(tmp_path)
    hooks["credit"] = "fee_credit_redeemed"
    intake = FakeIntake(closed=True)
    hooks["order"] = intake
    assert rr.apply_pending(intake, out, pause_dir=paused) == 0
    assert intake.admitted == [] and hooks["consumed"] == []
    (line,) = _applied(out)
    assert (line["code"], line["final"]) == ("fee_credit_redeemed", True)

    (out.parent / rr.APPLIED).unlink()
    hooks["credit"] = None
    waiting = {
        "kind": "UNAVAILABLE",
        "code": "coldkey_submission_waiting",
        "outcome": None,
    }
    intake = FakeIntake(closed=True, results=[waiting, _outcome("rtsk_" + "e" * 16)])
    hooks["order"] = intake
    assert rr.apply_pending(intake, out, pause_dir=paused) == 1
    # a refused admission consumes nothing: the settlement may still credit the miner
    assert hooks["consumed"] == []
    assert rr.apply_pending(intake, out, pause_dir=paused) == 0
    assert len(intake.admitted) == 2 and hooks["consumed"] == [HOTKEY]
    assert [x["final"] for x in _applied(out)] == [False, True]


# -- the three relaunched exams' carried recipes (owner RELAUNCH-REGRADE-ALL-5DEC-PAID-SUBMISSIONS-LEADER-IS-KING) -----

ROOT = Path(__file__).resolve().parents[2]
CARRIED = (
    ("f08-ribbed-bracket", "rb-template-2.0", "2.1"),
    ("ai-chip-cooling", "ai-chip-cooling-template-1.0", "1.1"),
    ("electric-motor-magnetics", "motor-template-1.9", "1.10"),
)


@pytest.mark.parametrize(("challenge", "template", "version"), CARRIED)
def test_a_carried_recipe_of_each_exam_binds_on_its_relaunched_version(
    challenge, template, version
):
    # the shipped recipe of the old version stands in for a carried miner recipe: same interface apart from the version
    # binding, so its output digest follows in its own form and the new version's recipe check binds it
    from carbon.challenge_kit import physical_material
    from carbon.development_session import construction_recipe as cr

    signed = (ROOT / "kits" / template / "recipe.json").read_text(encoding="utf-8")
    kit = physical_material.construction_kit(challenge, version)
    old = json.loads(signed)
    assert old["challenge"]["version"] != version
    rr.interface_compatible(signed, kit)
    rebound = json.loads(rr.rebound_strategy(signed, kit))
    trust = old["output"]["interface_digest"] != old["challenge"]["interface_digest"]
    assert rebound["output"]["interface_digest"] == (
        cr.trust_declaration_digest(kit["interface_digest"])
        if trust
        else kit["interface_digest"]
    )
    cr.bind_recipe(
        rebound,
        challenge_id=challenge,
        challenge_version=version,
        train_digest=kit["train_digest"],
        interface_digest=kit["interface_digest"],
        construction_limits_digest=kit["construction_limits_digest"],
    )
    # without the output rebind the same recipe is refused, as on the door (construction_recipe_output_invalid)
    with pytest.raises(cr.RecipeRefused) as caught:
        cr.bind_recipe(
            {**old, "challenge": rebound["challenge"]},
            challenge_id=challenge,
            challenge_version=version,
            train_digest=kit["train_digest"],
            interface_digest=kit["interface_digest"],
            construction_limits_digest=kit["construction_limits_digest"],
        )
    assert caught.value.code == "construction_recipe_output_invalid"


def test_a_changed_or_unknown_interface_is_refused_never_forced(monkeypatch):
    signed = json.dumps(_strategy("sha256:" + "a" * 64))
    spec = {
        "challenge_id": CHALLENGE,
        "train_sha256": "t" * 64,
        "rows": 194,
        "inputs": 20,
        "outputs": 246,
        "trust_outputs": 9,
        "dtype": "float64",
        "layout": None,
        "trainer": "v3",
        "predecessor": "1.8",
        "version": "1.9",
    }

    def specs(new):
        return lambda cid, version: spec if version == "1.9" else new

    # the version's identity and Carbon's trainer may differ
    relaunched = {**spec, "version": "1.10", "predecessor": "1.9", "trainer": "v5"}
    monkeypatch.setattr(rr, "_spec_fields", specs(relaunched))
    rr.interface_compatible(signed, KIT)
    for changed in (
        {**relaunched, "train_sha256": "u" * 64},  # other TRAIN columns
        {**relaunched, "outputs": 247},
        {**relaunched, "inputs": 19},
        {**relaunched, "trust_outputs": 8},
        {**relaunched, "dtype": "float32"},
        {**relaunched, "extra": 1},
    ):
        monkeypatch.setattr(rr, "_spec_fields", specs(changed))
        with pytest.raises(rr.RebindRefused) as caught:
            rr.interface_compatible(signed, KIT)
        assert caught.value.code == "rebind_interface_changed", changed
    monkeypatch.setattr(rr, "_spec_fields", specs(None))
    with pytest.raises(rr.RebindRefused) as caught:
        rr.interface_compatible(signed, KIT)
    assert caught.value.code == "rebind_interface_unknown"
    with pytest.raises(rr.RebindRefused) as caught:
        rr.interface_compatible(signed, {**KIT, "id": "another"})
    assert caught.value.code == "rebind_other_challenge"


def test_a_retry_is_a_new_attempt_beside_the_old_rows_and_an_answered_id_never_reapplies(
    tmp_path, hooks
):
    root, *_ = _old_root(tmp_path)
    first, _ = _prepare(tmp_path, root)
    paused = _paused(tmp_path)
    hooks["credit"] = "fee_credit_redeemed"
    intake = FakeIntake(closed=True)
    hooks["order"] = intake
    assert rr.apply_pending(intake, first, pause_dir=paused) == 0
    # the same file again: attempt 1 is final, nothing is applied
    assert rr.apply_pending(intake, first, pause_dir=paused) == 0
    assert len(_applied(first)) == 1

    # attempt 2, a new request file beside the first (same applied log): applied again, the old row kept
    hooks["credit"] = None
    second = first.parent / "rebind-2.jsonl"
    rr.prepare(root, _allow_list(tmp_path, TASK), CHALLENGE, second, attempt=2)
    assert all(json.loads(x)[rr.ATTEMPT] == 2 for x in second.read_text().splitlines())
    intake = FakeIntake(closed=True, results=[_outcome("rtsk_" + "e" * 16)])
    hooks["order"] = intake
    assert rr.apply_pending(intake, second, pause_dir=paused) == 0
    rows = _applied(first)
    assert [(r[rr.ATTEMPT], r["kind"], r["code"]) for r in rows] == [
        (1, "REFUSED", "fee_credit_redeemed"),
        (2, "OUTCOME", None),
    ]

    # an answered id is never applied again, at any later attempt
    third = first.parent / "rebind-3.jsonl"
    rr.prepare(root, _allow_list(tmp_path, TASK), CHALLENGE, third, attempt=3)
    intake = FakeIntake(closed=True, results=[_outcome("rtsk_" + "f" * 16)])
    hooks["order"] = intake
    assert rr.apply_pending(intake, third, pause_dir=paused) == 0
    assert intake.admitted == [] and len(_applied(first)) == 2
    for bad in (0, 100, "2", True):
        with pytest.raises(rr.RebindRefused) as caught:
            rr.prepare(
                root,
                _allow_list(tmp_path, TASK),
                CHALLENGE,
                tmp_path / "x",
                attempt=bad,
            )
        assert caught.value.code == "rebind_attempt_invalid"
