"""`scripts/submit_v3_mainnet.py` stages a graph the door does not hold yet, then checks again.

The door's free preflight (`dry_preflight_submission`) reads the owner's graph from the door workspace with
`graph_envelope_from_workspace` and refuses `construction_recipe_graph_workspace_missing` (nothing staged, or a document
missing) or `construction_recipe_graph_digest_mismatch` (an older graph held). Before this fix the script ran that check
BEFORE it staged, raised, and never staged, so every re-run was refused the same way.
Claims, against the real receiver workspace check and the real client staging (`stage_graph_source`, its
compare-and-swap) with the real Cycloidal 1.0 kit graph:

* an unstaged graph is staged after the first refusal, checked again, and only then submitted (the fee step);
* a miner's second model from the same --state-dir replaces the first by compare-and-swap (the script's own record),
  and so does an older graph named by --expected-manifest-digest; when nothing names it, the stage is refused,
  nothing is paid, and the miner is told the flag and where to get the digest;
* a refusal of the second check stops before any fee step;
* any other first refusal (same recipe, coldkey waiting) and a closed door stop before staging;
* `--preflight-only` stages nothing and pays nothing, and says what a real run does (exit 3);
* a second run on a staged door behaves as before (one check, an identical-bytes stage, the submit).

Only the transport is replaced: the door's HTTP preflight and stage endpoints, the signer and the fee-paying submit.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from carbon.development_session import direct_source_submission as dss
from carbon.development_session import direct_submission as ds
from carbon.development_session.construction_recipe import (
    RecipeRefused,
    graph_envelope_from_workspace,
)
from carbon.development_session.direct_submission import DirectIntakeRefusal
from carbon.development_session.research_ledger import CampaignLedger
from carbon.development_session.research_workspace import ResearchWorkspace
from carbon.level4 import staging, submission
from carbon.reconstruction.served_recipe_contract import registered
from scripts import submit_v3_mainnet as sv

ROOT = Path(__file__).resolve().parents[2]
KIT = ROOT / "kits" / "cycloidal-template-1.0"
HOTKEY = "5C4hrfjw9DjXZTzV3MwzrrAr9P1MJhSrvWGWqi1eSuyUpnhM"
RECEIVER = "5DAAnrj7VHTznn2AWBemMuyBwZWs6FNFjdyVXUeYum3PTXFy"
URL = "http://127.0.0.1:8769"
MISSING = "construction_recipe_graph_workspace_missing"
MISMATCH = "construction_recipe_graph_digest_mismatch"
OK = "ok"


def _kit():
    recipe = json.loads((KIT / "recipe.json").read_bytes())
    _digest, manifest, documents = staging.from_envelope(
        json.loads((KIT / "source-envelope.json").read_bytes())
    )
    return recipe, manifest, documents


def _older_graph():
    """A real older graph of the same shape: one document with other bytes, its manifest naming it."""
    _recipe, manifest, documents = _kit()
    [(name, body)] = documents.items()
    older = body + b" "
    older_name = submission.name(older)
    older_manifest = manifest.replace(name.encode(), older_name.encode())
    older_files = {older_name: older}
    return staging.check(older_manifest, older_files), older_manifest, older_files


def _older_kit_dir(tmp_path):
    """An envelope dir for the older graph: the kit's recipe naming the older submission digest."""
    recipe, _manifest, _documents = _kit()
    digest, manifest, files = _older_graph()
    recipe["source"]["submission_digest"] = digest
    folder = tmp_path / "older-kit"
    folder.mkdir()
    (folder / "recipe.json").write_bytes(json.dumps(recipe).encode())
    envelope = staging.envelope(manifest, files)
    (folder / "source-envelope.json").write_bytes(json.dumps(envelope).encode())
    return folder, digest


class Door:
    """The receiver: its real workspace check over a real receiver workspace, and its staging rule (identical bytes
    are a no-op; another graph replaces the held one only by compare-and-swap; nothing held is staged afresh).
    """

    def __init__(self, tmp, *, held=None, first=None, after_stage=None):
        self.ledger = CampaignLedger(tmp / "door-ledger", generation=0)
        self.events, self.held = [], None
        self.first, self.after_stage, self.staged = first, after_stage, False
        if held is not None:
            self._put(*held)

    def _put(self, digest, manifest, documents):
        ws = ResearchWorkspace(self.ledger, HOTKEY)
        inv = {e["name"]: e["digest"] for e in ws.inventory()}
        files = staging.workspace(manifest, documents)
        for name in sorted(files):
            if name != staging.WORKSPACE_MANIFEST:
                ws.put(name, files[name], expected_digest=inv.get(name))
        ws.put(
            staging.WORKSPACE_MANIFEST,
            files[staging.WORKSPACE_MANIFEST],
            expected_digest=inv.get(staging.WORKSPACE_MANIFEST),
        )
        self.held = digest

    def preflight(self, door_url, intake_facts, signer, recipe, contract, rcv, ctx):
        if self.first is not None and not self.events:
            self.events.append(("preflight", self.first))
            raise DirectIntakeRefusal(self.first)
        try:
            graph_envelope_from_workspace(self.ledger, HOTKEY, recipe)
        except RecipeRefused as refused:
            self.events.append(("preflight", refused.code))
            raise DirectIntakeRefusal(refused.code) from None
        if self.staged and self.after_stage is not None:
            self.events.append(("preflight", self.after_stage))
            raise DirectIntakeRefusal(self.after_stage)
        self.events.append(("preflight", OK))
        return {
            "fee_required": True,
            "admissible": True,
            "fee_status": "BURN_REQUIRED",
            "credit_id": None,
            "unspent_extrinsics": [],
            "amount_rao": 12_500_000,
            "amount_tao": 0.0125,
            "gamma_offered": False,
            "gamma_rail_status": None,
            "unspent_gamma_spends": [],
        }

    def stage(
        self, url, signer, *, ledger, owner, recipe, expected_manifest_digest, **kw
    ):
        # the client's own staged bytes, read exactly as `stage_graph` reads them
        raw = graph_envelope_from_workspace(ledger, owner, recipe)
        digest, manifest, documents = staging.from_envelope(json.loads(raw))
        self.events.append(("stage", expected_manifest_digest))
        if self.held != digest:
            if self.held != expected_manifest_digest:
                raise DirectIntakeRefusal(
                    dss._NOT_FOUND if self.held is None else dss._CONFLICT
                )
            self._put(digest, manifest, documents)
            self.staged = True
        return {"manifest_digest": digest, "complete": True}


@pytest.fixture
def run(tmp_path, monkeypatch):
    recipe, _manifest, _documents = _kit()
    challenge = recipe["challenge"]
    contract = registered(challenge["id"], challenge["version"])
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    state = {"closed": False}

    def submit_and_wait(url, signer, **kw):
        state["door"].events.append(("submit",))
        return {"state": "RECONSTRUCTED", "task_id": "rtsk_test"}

    monkeypatch.setattr(
        ds,
        "read_intake",
        lambda url: {
            "fee": {"amount_rao": 12_500_000},
            "served_contracts": [{"digest": contract.digest}],
            "closed_to_new_submissions": state["closed"],
        },
    )
    monkeypatch.setattr(ds, "submit_and_wait", submit_and_wait)
    monkeypatch.setattr(ds, "read_exam_feedback", lambda *a, **k: {"status": "SCORED"})
    monkeypatch.setattr(
        "carbon.chain.external_signer.connect_signer",
        lambda hotkey, socket_path=None: object(),
    )

    def go(door, *extra, closed=False, env=KIT):
        state["door"], state["closed"] = door, closed
        monkeypatch.setattr(sv, "_query_fee_preflight", door.preflight)
        monkeypatch.setattr(dss, "stage_graph", door.stage)
        return sv.main(
            [
                "--network",
                "finney",
                "--hotkey",
                HOTKEY,
                "--challenge",
                challenge["id"],
                "--version",
                challenge["version"],
                "--envelope-dir",
                str(env),
                "--door",
                URL,
                "--receiver",
                RECEIVER,
                "--state-dir",
                str(tmp_path / "state"),
                "--rail",
                "tao",
                *extra,
            ]
        )

    return go


def _paid_only_after_a_passed_check(events):
    if ("submit",) not in events:
        return True
    return ("preflight", OK) in events[: events.index(("submit",))]


def test_an_unstaged_graph_is_staged_checked_again_then_submitted(tmp_path, run):
    door = Door(tmp_path)
    assert run(door) == 0
    assert door.events == [
        ("preflight", MISSING),
        ("stage", None),
        ("preflight", OK),
        ("submit",),
    ]
    assert door.held == _kit()[0]["source"]["submission_digest"]
    assert _paid_only_after_a_passed_check(door.events)


def test_a_second_run_on_the_staged_door_behaves_as_before(tmp_path, run):
    door = Door(tmp_path)
    assert run(door) == 0
    held = door.held
    door.events.clear()
    assert run(door) == 0
    assert door.events == [("preflight", OK), ("stage", held), ("submit",)]


def test_an_older_graph_named_by_the_state_dir_is_replaced_then_submitted(
    tmp_path, run
):
    old = _older_graph()
    door = Door(tmp_path, held=old)
    assert run(door, "--expected-manifest-digest", old[0]) == 0
    assert door.events == [
        ("preflight", MISMATCH),
        ("stage", old[0]),
        ("preflight", OK),
        ("submit",),
    ]
    assert door.held == _kit()[0]["source"]["submission_digest"]


def test_a_second_model_from_the_same_state_dir_replaces_the_first_then_submits(
    tmp_path, run
):
    older_dir, old = _older_kit_dir(tmp_path)
    door = Door(tmp_path)
    assert run(door, env=older_dir) == 0
    assert door.held == old
    door.events.clear()
    # no --expected-manifest-digest: the script's own state dir recorded the first graph
    assert run(door) == 0
    assert door.events == [
        ("preflight", MISMATCH),
        ("stage", old),
        ("preflight", OK),
        ("submit",),
    ]
    assert door.held == _kit()[0]["source"]["submission_digest"]


def test_an_older_graph_nobody_names_refuses_the_stage_and_pays_nothing(
    tmp_path, run, capsys
):
    old = _older_graph()
    door = Door(tmp_path, held=old)
    with pytest.raises(DirectIntakeRefusal, match=dss._CONFLICT):
        run(door)
    assert door.events == [("preflight", MISMATCH), ("stage", None)]
    assert door.held == old[0]
    said = capsys.readouterr().err
    assert sv.CAS_CONFLICT_NEXT in said
    assert "--expected-manifest-digest sha256:" in said and "submission_digest" in said


def test_a_refusal_of_the_second_check_stops_before_any_fee_step(tmp_path, run):
    door = Door(tmp_path, after_stage="coldkey_submission_waiting")
    with pytest.raises(DirectIntakeRefusal, match="coldkey_submission_waiting"):
        run(door)
    assert door.events == [
        ("preflight", MISSING),
        ("stage", None),
        ("preflight", "coldkey_submission_waiting"),
    ]


@pytest.mark.parametrize(
    "code", ["same_recipe_already_submitted", "coldkey_submission_waiting"]
)
def test_any_other_first_refusal_stops_before_staging(tmp_path, run, code):
    door = Door(tmp_path, first=code)
    with pytest.raises(DirectIntakeRefusal, match=code):
        run(door)
    assert door.events == [("preflight", code)]
    assert door.held is None


def test_a_closed_door_stops_before_any_check(tmp_path, run):
    door = Door(tmp_path)
    with pytest.raises(SystemExit, match="closed to new submissions"):
        run(door, closed=True)
    assert door.events == []


def test_preflight_only_stages_nothing_pays_nothing_and_says_what_a_run_does(
    tmp_path, run, capsys
):
    door = Door(tmp_path)
    assert run(door, "--preflight-only") == 3
    assert door.events == [("preflight", MISSING)]
    assert door.held is None
    report = json.loads(capsys.readouterr().out)
    assert report["fee_preflight"] == {"refused": MISSING, "graph_staged": False}
    assert "stages it" in report["next"]


def test_preflight_only_on_a_staged_door_is_unchanged(tmp_path, run, capsys):
    door = Door(tmp_path)
    assert run(door) == 0
    capsys.readouterr()
    door.events.clear()
    assert run(door, "--preflight-only") == 0
    assert door.events == [("preflight", OK)]
    report = json.loads(capsys.readouterr().out)
    assert report["fee_preflight"]["fee_status"] == "BURN_REQUIRED"


def test_the_older_graph_fixture_is_a_real_distinct_graph():
    old_digest, old_manifest, old_documents = _older_graph()
    new_digest = _kit()[0]["source"]["submission_digest"]
    assert old_digest != new_digest
    assert json.loads(old_manifest)["documents"]["forward"] in old_documents
