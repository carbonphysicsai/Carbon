"""The public client reads, and `scripts/submit_v3_mainnet.py` shows, a door's forward-latency server timing.

A v3 door status answer for the signer's own ``v3_forward_latency_exceeded`` refusal can carry
``outcome.failure.server_timing``: the auditor's run medians and the exam's forward limit, nothing else of the
build. The public client's outcome check allowed ``failure`` only ``{code, issues}``, so every public status read of such a refusal
(``submit_and_wait``, used by the submit script, its re-run and the Control Center's door tool) was refused as
``construction_intake_answer_unrecognised`` and the miner never saw the refusal.

Claims, against the real client check (`direct_submission._outcome`, the one every status read uses) and the real
submit script:

* a door answer in exactly that shape is read, its refusal kept, the timing given back closed;
* the script prints the runs, the limit, that the best run decides and the no-fee / next-submit credit line,
  only for a ``v3_forward_latency_exceeded`` refusal (a timing next to any other code prints nothing new);
* a malformed timing is dropped: the refusal is still read and nothing new is printed; no timing prints nothing new;
* forward safety: a key a future door adds to ``failure`` is dropped and the refusal code still shown, instead of the
  whole answer being lost; the timing on another state is dropped the same way;
* every other check still refuses: a failure without its closed code, a failure on RECONSTRUCTED or ADMITTED, and an
  added key in the outcome or the envelope.

All values are synthetic: no miner, model or door data.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from carbon.chain.models import ChainContext
from carbon.challenge_kit.synthetic_linear_field_2d import bundle_material_v5
from carbon.challenge_validator.dispatch import RESULT_SCHEMA
from carbon.challenge_validator.lean_recipe import OUTCOME_SCHEMA
from carbon.development_session import direct_source_submission as dss
from carbon.development_session import direct_submission as ds
from carbon.development_session import refusal_catalog_v3 as rc
from carbon.development_session.construction_recipe import ConstructionRecipe
from carbon.development_session.direct_submission import DirectIntakeRefusal
from carbon.reconstruction.served_recipe_contract import registered
from scripts import submit_v3_mainnet as sv

ROOT = Path(__file__).resolve().parents[2]
KIT = ROOT / "kits" / "cycloidal-template-1.0"
HOTKEY = "5C4hrfjw9DjXZTzV3MwzrrAr9P1MJhSrvWGWqi1eSuyUpnhM"
RECEIVER = "5DAAnrj7VHTznn2AWBemMuyBwZWs6FNFjdyVXUeYum3PTXFy"
URL = "http://127.0.0.1:8769"
TASK = "rtsk_0000000000000000test"
FWD = "v3_forward_latency_exceeded"
RECIPE = json.loads((KIT / "recipe.json").read_bytes())
CHALLENGE = RECIPE["challenge"]
CONTRACT = registered(CHALLENGE["id"], CHALLENGE["version"])


def _door_server_timing(runs, limit):
    """``server_timing`` exactly as a v3 door status answer carries it for ``(runs, limit)``."""
    return {
        "forward_ms_runs": [float(run) for run in runs],
        "limit_ms": float(limit),
        "text": "server forward ms " + "/".join(runs) + " > " + limit,
    }


def _answer(state="RECONSTRUCTION_FAILED", failure=None):
    """A door status answer envelope (`dispatch.Validator.outcome`) for the signer's own task."""
    outcome = {
        "schema": OUTCOME_SCHEMA,
        "submission_id": TASK,
        "task_id": TASK,
        "challenge": {"id": CHALLENGE["id"], "version": CHALLENGE["version"]},
        "state": state,
        "evidence": "DEVELOPMENT_PUBLIC_SYNTHETIC",
        "qualification": False,
        "reward": False,
    }
    if failure is not None:
        outcome["failure"] = failure
    return {
        "schema": RESULT_SCHEMA,
        "kind": "OUTCOME",
        "code": None,
        "pinned": {
            "contract_digest": CONTRACT.digest,
            "rule_digest": "sha256:" + "1" * 64,
            "implementation_digest": "sha256:" + "2" * 64,
            "identities_digest": "sha256:" + "3" * 64,
        },
        "outcome": outcome,
        "evidence": "DEVELOPMENT",
        "qualification": False,
        "reward": False,
    }


def _with_server_timing(answer, timing):
    """A v3 door status answer with the timing added: ``failure`` gains exactly the one key."""
    outcome = answer["outcome"]
    return {
        **answer,
        "outcome": {
            **outcome,
            "failure": {**outcome["failure"], "server_timing": timing},
        },
    }


def _read(answer):
    """The real client check every status read runs (`submit_and_wait`'s status loop)."""
    outcome, _identities = ds._outcome(
        answer,
        contract_digest=CONTRACT.digest,
        challenge=SimpleNamespace(
            challenge_id=CHALLENGE["id"], version=CHALLENGE["version"]
        ),
        task_id=TASK,
        evidence_label="DEVELOPMENT_PUBLIC_SYNTHETIC",
    )
    return outcome


REFUSED = {"code": "graph_submission_invalid"}
TIMED = _with_server_timing(
    _answer(failure=REFUSED), _door_server_timing(("2.61", "2.63", "2.62"), "2.5")
)


def test_a_door_answer_with_the_server_timing_is_read_and_keeps_it():
    # before this fix: DirectIntakeRefusal("construction_intake_answer_unrecognised")
    outcome = _read(TIMED)
    assert outcome["state"] == "RECONSTRUCTION_FAILED"
    assert outcome["failure"] == {
        "code": "graph_submission_invalid",
        "server_timing": {
            "forward_ms_runs": [2.61, 2.63, 2.62],
            "limit_ms": 2.5,
            "text": "server forward ms 2.61/2.63/2.62 > 2.5",
        },
    }
    # the door's answer itself is not changed by the read
    assert "server_timing" in TIMED["outcome"]["failure"]


def test_one_run_from_a_build_timed_before_best_of_3_is_read():
    outcome = _read(
        _with_server_timing(
            _answer(failure=REFUSED), _door_server_timing(("3.40",), "3.1")
        )
    )
    assert outcome["failure"]["server_timing"]["forward_ms_runs"] == [3.4]


def test_the_lines_name_runs_limit_best_run_and_the_credit():
    lines = ds.server_timing_lines(_read(TIMED))
    text = "\n".join(lines)
    assert "2.61 / 2.63 / 2.62 ms" in text
    assert "limit 2.5 ms" in text
    assert "best run decides" in text
    assert "no fee" in text and "retry credit" in text and "CREDIT_AVAILABLE" in text
    for word in ("GPU", "CPU", "A6000", "a6000", "device", "slot", "host"):
        assert word not in text


@pytest.mark.parametrize(
    "timing",
    [
        None,
        "server forward ms 2.61 > 2.5",
        {},
        {"forward_ms_runs": [2.61], "limit_ms": 2.5},
        {"forward_ms_runs": [2.61], "limit_ms": 2.5, "text": "t", "device": "x"},
        {"forward_ms_runs": [], "limit_ms": 2.5, "text": "t"},
        {"forward_ms_runs": [2.6, 2.7, 2.8, 2.9], "limit_ms": 2.5, "text": "t"},
        {"forward_ms_runs": [2.4], "limit_ms": 2.5, "text": "t"},
        {"forward_ms_runs": [2.5], "limit_ms": 2.5, "text": "t"},
        {"forward_ms_runs": ["2.61"], "limit_ms": 2.5, "text": "t"},
        {"forward_ms_runs": [True], "limit_ms": 0.5, "text": "t"},
        {"forward_ms_runs": [float("nan")], "limit_ms": 2.5, "text": "t"},
        {"forward_ms_runs": [float("inf")], "limit_ms": 2.5, "text": "t"},
        {"forward_ms_runs": [2.61], "limit_ms": 0, "text": "t"},
        {"forward_ms_runs": [2.61], "limit_ms": -1.0, "text": "t"},
        {"forward_ms_runs": [2.61], "limit_ms": 2.5, "text": ""},
        {"forward_ms_runs": [2.61], "limit_ms": 2.5, "text": "x" * 161},
        {"forward_ms_runs": [2.61], "limit_ms": 2.5, "text": "line\nbreak"},
    ],
)
def test_a_malformed_timing_is_dropped_and_the_refusal_still_read(timing):
    outcome = _read(_with_server_timing(_answer(failure=REFUSED), timing))
    assert outcome["state"] == "RECONSTRUCTION_FAILED"
    assert outcome["failure"] == REFUSED
    assert ds.server_timing_lines(outcome) == []


def test_no_timing_reads_as_before_and_prints_nothing_new():
    outcome = _read(_answer(failure=REFUSED))
    assert outcome["failure"] == REFUSED
    assert ds.server_timing_lines(outcome) == []
    assert ds.server_timing_lines({"state": "RECONSTRUCTED"}) == []
    assert ds.server_timing_lines(None) == []


def test_the_timing_on_another_state_is_dropped_and_the_refusal_read():
    answer = _with_server_timing(
        _answer(state="FAILED_INFRA", failure={"code": "x"}),
        _door_server_timing(("2.61",), "2.5"),
    )
    outcome = _read(answer)
    assert outcome["state"] == "FAILED_INFRA"
    assert outcome["failure"] == {"code": "x"}
    assert ds.server_timing_lines(outcome) == []


def test_a_future_extra_failure_key_is_dropped_and_the_code_still_shown():
    # before this fix: the whole answer was refused (answer_unrecognised)
    outcome = _read(_answer(failure={**REFUSED, "future_hint": {"a": 1}}))
    assert outcome["failure"] == REFUSED
    outcome = _read(
        _with_server_timing(
            _answer(failure={**REFUSED, "future_hint": "x"}),
            _door_server_timing(("2.61",), "2.5"),
        )
    )
    assert set(outcome["failure"]) == {"code", "server_timing"}
    issues = [{"code": "c", "path": ["p"]}]
    outcome = _read(_answer(failure={**REFUSED, "issues": issues, "z": 1}))
    assert outcome["failure"] == {**REFUSED, "issues": issues}


@pytest.mark.parametrize(
    "answer",
    [
        # a failure without its closed code, even with an added key
        _answer(failure={"server_timing": _door_server_timing(("2.61",), "2.5")}),
        _answer(failure={"code": "", "future_hint": 1}),
        _answer(failure={"code": 7, "future_hint": 1}),
        _answer(failure="graph_submission_invalid"),
        # a failure on a state that never carries one
        _answer(state="RECONSTRUCTED", failure={"code": "x", "future_hint": 1}),
        _answer(state="ADMITTED", failure={"code": "x", "future_hint": 1}),
        # an added key outside failure, in the outcome or the envelope
        {**TIMED, "outcome": {**TIMED["outcome"], "build_device": "x"}},
        {**TIMED, "build_device": "x"},
    ],
)
def test_every_other_check_still_refuses(answer):
    with pytest.raises(DirectIntakeRefusal) as refused:
        _read(answer)
    assert refused.value.code == "construction_intake_answer_unrecognised"


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    """`sv.main` on a door that holds the graph; only the transport is replaced. ``submit_and_wait`` returns what
    the real client check reads from ``answer``."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(
        ds,
        "read_intake",
        lambda url: {
            "fee": {"amount_rao": 12_500_000},
            "served_contracts": [{"digest": CONTRACT.digest}],
            "closed_to_new_submissions": False,
        },
    )
    detail = {"code": FWD}
    monkeypatch.setattr(
        ds,
        "read_exam_feedback",
        lambda *a, **k: {"submission": {"refusal_detail": detail["code"]}},
    )
    monkeypatch.setattr(
        "carbon.chain.external_signer.connect_signer",
        lambda hotkey, socket_path=None: object(),
    )
    monkeypatch.setattr(
        sv,
        "_query_fee_preflight",
        lambda *a, **k: {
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
        },
    )
    monkeypatch.setattr(
        dss,
        "stage_graph",
        lambda *a, **k: {
            "manifest_digest": RECIPE["source"]["submission_digest"],
            "complete": True,
        },
    )

    def go(answer, refusal_detail=FWD):
        detail["code"] = refusal_detail
        monkeypatch.setattr(ds, "submit_and_wait", lambda *a, **k: _read(answer))
        code = sv.main(
            [
                "--network",
                "finney",
                "--hotkey",
                HOTKEY,
                "--challenge",
                CHALLENGE["id"],
                "--version",
                CHALLENGE["version"],
                "--envelope-dir",
                str(KIT),
                "--door",
                URL,
                "--receiver",
                RECEIVER,
                "--state-dir",
                str(tmp_path / "state"),
                "--rail",
                "tao",
            ]
        )
        return code, capsys.readouterr().err

    return go


def test_the_submit_script_prints_the_server_timing(run):
    code, err = run(TIMED)
    assert code == 2
    assert FWD in err
    assert "Server forward timing: run medians 2.61 / 2.63 / 2.62 ms;" in err
    assert "limit 2.5 ms." in err
    assert "best run decides" in err
    assert "charged no fee" in err


def test_the_submit_script_prints_the_timing_only_for_the_forward_refusal(run):
    # a timing next to any other refusal code never makes the script claim no fee
    code, err = run(TIMED, refusal_detail="v3_grad_latency_exceeded")
    assert code == 2
    assert "v3_grad_latency_exceeded" in err
    assert "Server forward timing" not in err
    assert "charged no fee" not in err


def test_the_submit_script_prints_nothing_new_without_a_timing(run):
    code, err = run(_answer(failure=REFUSED))
    assert code == 2
    assert FWD in err
    assert "Server forward timing" not in err
    code, err = run(
        _with_server_timing(_answer(failure=REFUSED), {"forward_ms_runs": "x"})
    )
    assert code == 2
    assert "Server forward timing" not in err


# The real status loop (`submit_and_wait`): only the signer and the HTTP transport are replaced, as in
# `test_direct_submission.py`; the synthetic registered contract stands in for an exam.
_SYN = ("synthetic-linear-field-2d", "1.3")
_SYN_CONTRACT = registered(*_SYN).digest
_SYN_RECEIVER = "validator-pinned"
_SYN_CONTEXT = ChainContext(
    "testnet", "wss://chain.example", "fixture", "0x" + "1" * 64, 567
)


def _syn_recipe():
    kit = bundle_material_v5()["construction_kit"]
    return ConstructionRecipe.from_dict(
        {
            "schema": "carbon.construction-recipe.v1",
            "challenge": kit,
            "source": {"kind": "graph", "submission_digest": "sha256:" + "a" * 64},
            "procedure": {
                "entrypoint": None,
                "configuration": {},
                "train_use": {"cases": "all"},
                "initial_state": None,
            },
            "output": {
                "format": "carbon.numeric-graph.v1",
                "interface_digest": kit["interface_digest"],
            },
        }
    )


def _syn_facts():
    return {
        "schema": ds.PUBLIC_SCHEMA,
        "network": _SYN_CONTEXT.network,
        "genesis": _SYN_CONTEXT.genesis_hash,
        "netuid": _SYN_CONTEXT.netuid,
        "challenge": {"id": _SYN[0], "version": _SYN[1]},
        "receiver": _SYN_RECEIVER,
        "snapshot": {"id": "snapshot-1"},
        "discovery_path": ds.INFO_PATH,
        "path": ds.SUBMIT_PATH,
        "tools": [ds.SUBMIT_TOOL, ds.STATUS_TOOL],
        "served_contracts": [{"level": 0, "digest": _SYN_CONTRACT}],
        "score_pack": None,
        "qualification": False,
        "reward": False,
    }


def _syn_answer(state, failure=None):
    answer = _answer(state=state, failure=failure)
    answer["pinned"]["contract_digest"] = _SYN_CONTRACT
    answer["outcome"] = {
        **answer["outcome"],
        "challenge": {"id": _SYN[0], "version": _SYN[1]},
        "submission_id": "task-1",
        "task_id": "task-1",
    }
    return answer


def _status_loop(tmp_path, monkeypatch, status_answer):
    class Signer:
        def __init__(self, signer):
            pass

        def sign(self, body, *, receiver, nonce_ns):
            return {"signed": "fixture"}

    monkeypatch.setattr(ds, "BittensorMessageSigner", Signer)
    sent = []

    def send(url, body, headers):
        tool = json.loads(body)["tool"]
        sent.append(tool)
        if tool == ds.SUBMIT_TOOL:
            return 202, _syn_answer("ADMITTED")
        return 200, status_answer

    result = ds.submit_and_wait(
        "http://127.0.0.1:9080",
        "external-signer",
        root=tmp_path,
        epoch=1,
        recipe=_syn_recipe(),
        contract_digest=_SYN_CONTRACT,
        receiver=_SYN_RECEIVER,
        context=_SYN_CONTEXT,
        read=lambda url: _syn_facts(),
        send=send,
    )
    assert sent == [ds.SUBMIT_TOOL, ds.STATUS_TOOL]
    return result


def test_the_real_status_loop_reads_the_doors_timing_answer(tmp_path, monkeypatch):
    # a v3 door status answer carrying the timing, in exactly its shape
    door = _with_server_timing(
        _syn_answer("RECONSTRUCTION_FAILED", REFUSED),
        _door_server_timing(("2.61", "2.63", "2.62"), "2.5"),
    )
    # before this fix: DirectIntakeRefusal("construction_intake_answer_unrecognised")
    result = _status_loop(tmp_path, monkeypatch, door)
    assert result["state"] == "RECONSTRUCTION_FAILED"
    assert result["failure"]["code"] == "graph_submission_invalid"
    assert result["failure"]["server_timing"]["forward_ms_runs"] == [2.61, 2.63, 2.62]
    assert result["failure"]["server_timing"]["limit_ms"] == 2.5


def test_the_real_status_loop_reads_a_future_failure_key(tmp_path, monkeypatch):
    door = _syn_answer("RECONSTRUCTION_FAILED", {**REFUSED, "future_hint": 1})
    result = _status_loop(tmp_path, monkeypatch, door)
    assert result["failure"] == REFUSED


def test_the_forward_refusal_entry_names_the_exam_limit_not_old_numbers():
    """The refusal box prints this entry right above the door's limit line."""
    entry = rc.CATALOG["v3_forward_latency_exceeded"]
    text = entry.what_failed + " " + entry.how_to_fix
    for old in ("3.1 ms", "15.0 ms", "StateSpaceSpec", "ComponentSpec"):
        assert old not in text
    for named in (
        "latency_cpu_ms",
        "latency_budget_ms",
        "exam_v3.json",
        "2.5 ms",
        "5.0 ms",
    ):
        assert named in text
    assert "up to 3 runs" in text and "headroom" in text
    guide = (ROOT / "REFUSAL_CODES_V3.md").read_text(encoding="utf-8")
    row = [
        ln
        for ln in guide.splitlines()
        if ln.startswith("| `v3_forward_latency_exceeded` |")
    ]
    assert len(row) == 1 and entry.what_failed in row[0] and "15.0 ms" not in row[0]
