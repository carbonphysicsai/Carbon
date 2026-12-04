"""Every miner-facing document a pool grade produces carries no hidden-derived field NAME (HARDENING (c), owner-ordered).

One walk (`_hidden_keys`) runs over every key at every depth of each document a miner is served about a grade or an
exam, and fails on a key that names hidden-derived state: a seed, a draw, a case or target id, truth, U, an anchor, an
admission, a row index, a set digest, the cells digest, the in-range split or a reference (exact key name, or one of
those as whole underscore-separated words inside a key). Where the code holds a closed allow-list for a document, the
document's keys are also held within it.

Documents and how each is produced here:

- grade feedback (the Ladder ``best``/``latest`` documents and the v6 ``gate_failures`` list a miner's feedback reply
  serves): the real COUNTED pool grade of `test_graph_pool_counted_e2e` (real custody, score engine, ExamCap, Ladder),
  passing and physics-failed, read back the way `direct_intake._feedback` reads them;
- the miner's task outcome (``check_result``: `LeanRecipeAdapter._project`) for each terminal state, its error rows
  included; the projection is real, the task record it projects is a stand-in (the grade fixture builds no research
  task), and the stand-in's evidence carries planted hidden keys that must not come through;
- the practice summary: `practice.summary` over the registered synthetic campaign of `test_registered_campaign`, with
  and without its published practice gates, and the f08 code campaign's error scale;
- the exam card: `published_exam.for_version` of every version the repository serves, and a registered accuracy-parts
  card carrying a ``parts_summary`` (the registration step of `test_published_exam_parts`);
- error rows: every literal refusal code the miner doors answer, and the closed reason codes of the grade documents.

Not covered (no fixture produces them without a solver, a live door or hidden data): the full signed feedback reply
envelope (`direct_intake._feedback` needs a running intake; its documents are walked above), the public launch board
(`ladder_store.board_rows` serves the same `checked` Ladder documents walked above), the f02 and battery practice
summaries (their error scales read the public TRAIN files of a live campaign) and kit facts files.
"""

# ruff: noqa: F811 (the imported fixtures are received by tests)
from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from test_graph_pool_counted_e2e import OWNER, TASK, _grade, _setup
from test_pool_dual_e2e import MOTOR, VERSION, case  # noqa: F401
from test_published_exam_parts import _file, _row, _summary, publish  # noqa: F401
from test_registered_campaign import KEY as CAMPAIGN_KEY
from test_registered_campaign import _material, rows  # noqa: F401

from carbon.battery import intake as battery_intake
from carbon.challenge_registry import published_exam as pe
from carbon.challenge_validator import gate_failure_feedback, lean_recipe
from carbon.challenge_validator.ladder_store import LadderStore
from carbon.challenge_validator.lean_recipe import LeanRecipeAdapter
from carbon.direct_campaign import practice, registered
from carbon.registry.model import ChallengeKey
from carbon.research import DirectTaskStateV3
from carbon.scoring import grade_feedback

ROOT = Path(__file__).resolve().parents[2]

#: Hidden-derived names: a key equal to one of these, or holding one as a whole underscore-separated word, fails.
FORBIDDEN_WORDS = frozenset(
    {
        "seed",
        "seeds",
        "draw",
        "draws",
        "truth",
        "truths",
        "u",
        "anchor",
        "anchors",
        "admission",
        "admissions",
        "reference",
        "references",
    }
)
#: Hidden-derived names of more than one word: a key holding these words contiguously fails.
FORBIDDEN_PHRASES = (
    ("draw", "id"),
    ("draw", "ids"),
    ("case", "id"),
    ("case", "ids"),
    ("target", "id"),
    ("target", "ids"),
    ("row", "index"),
    ("row", "indices"),
    ("set", "digest"),
    ("cells", "sha256"),
    ("in", "range"),
)
#: Exemptions by name (each a public name, never a hidden one):
#: - "in_range_accuracy": the PUBLISHED gate id (`published_exam` gates, `grade_feedback.GATE_FAIL_CODE`); it names
#:   the published rule, not the hidden in-range split, and its fail code "in_range_accuracy_above_threshold" with it.
EXEMPT_PHRASES = {("in", "range", "accuracy")}
#: Exemptions by (parent key, key), each only while its value is plain text (a dict or list there still fails):
#: - ("design_search", "truth"): the published sentence saying the pick's true outputs are looked up, not solved;
#:   a statement of method with no value in it (`published_exam._DESIGN_SEARCH`).
#: - ("error_scale", "reference"): the published KIND of reference the f08 practice error is taken against
#:   ("POINT_ESTIMATE_DIAGNOSTIC", `practice.error_scale`), never a reference value.
EXEMPT_TEXT_AT = {("design_search", "truth"), ("error_scale", "reference")}


def _hidden_words(name):
    """The forbidden words or phrases ``name`` holds (empty when none)."""
    words = str(name).lower().split("_")
    exempt = set()
    for phrase in EXEMPT_PHRASES:
        for i in range(len(words) - len(phrase) + 1):
            if tuple(words[i : i + len(phrase)]) == phrase:
                exempt.update(range(i, i + len(phrase)))
    found = [
        words[i]
        for i in range(len(words))
        if i not in exempt and words[i] in FORBIDDEN_WORDS
    ]
    for phrase in FORBIDDEN_PHRASES:
        for i in range(len(words) - len(phrase) + 1):
            span = range(i, i + len(phrase))
            if tuple(words[i : i + len(phrase)]) == phrase and not exempt & set(span):
                found.append("_".join(phrase))
    return found


def _hidden_keys(document, path=()):
    """``[(path, key, words)]`` for every key at every depth of ``document`` that names hidden-derived state."""
    hits = []
    if isinstance(document, dict):
        for key, value in document.items():
            parent = path[-1] if path else None
            exempt = (parent, key) in EXEMPT_TEXT_AT and type(value) is str
            words = [] if exempt else _hidden_words(key)
            if words:
                hits.append((path, key, words))
            hits.extend(_hidden_keys(value, (*path, key)))
    elif isinstance(document, (list, tuple)):
        for index, value in enumerate(document):
            hits.extend(_hidden_keys(value, (*path, index)))
    return hits


def _all_keys(document):
    if isinstance(document, dict):
        for key, value in document.items():
            yield key
            yield from _all_keys(value)
    elif isinstance(document, (list, tuple)):
        for value in document:
            yield from _all_keys(value)


# -- the walk itself --------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "planted",
    [
        {"seed": 1},
        {"inner": {"derived_seed": 1}},
        {"rows": [{"draw_id": "x"}]},
        {"case_ids": []},
        {"target_id": "t"},
        {"hidden_truth": 1.0},
        {"truths": []},
        {"u": 0.1},
        {"anchor": 1},
        {"admission": {}},
        {"row_index": 3},
        {"set_digest": "sha256:" + "5" * 64},
        {"cells_sha256": "a" * 64},
        {"in_range": True},
        {"references": []},
        {
            "design_search": {"truth": {"value": 1.0}}
        },  # the exemption holds for text only
        {"error_scale": {"reference": [1.0]}},
    ],
)
def test_the_walk_finds_a_hidden_key_at_any_depth(planted):
    assert _hidden_keys({"schema": "x", "nested": [planted]})


def test_the_walk_passes_public_names():
    public = {
        "out_of_range": 1,
        "per_target_score": 1,
        "set_score": 1,
        "threshold": 1,
        "uncertainty": 1,
        "in_range_accuracy": "pass",
        "design_search": {"truth": "looked up, not solved"},
        "error_scale": {"reference": "POINT_ESTIMATE_DIAGNOSTIC"},
    }
    assert _hidden_keys(public) == []


# -- grade feedback: the real counted pool grade -----------------------------------------------------------------------

#: Every key any served Ladder document version may hold (`grade_feedback` FIELDS* and v5's additions).
LADDER_KEYS = grade_feedback.FIELDS_V4_NOT_SCORED | grade_feedback.V5_ADDED
LADDER_SHAPES = (
    grade_feedback.SCHEMA,
    grade_feedback.SCHEMA_V3,
    grade_feedback.SCHEMA_V4,
    grade_feedback.SCHEMA_V5,
)


def _ladder_document_closed(document):
    assert grade_feedback.shape(document) in LADDER_SHAPES, document
    assert set(document) <= LADDER_KEYS, document
    if type(document.get("parts")) is dict:
        assert set(document["parts"]) <= grade_feedback.PARTS_FIELDS, document
    for entry in document.get("gate_report") or ():
        assert set(entry) == grade_feedback.GATE_REPORT_FIELDS, entry


@pytest.mark.parametrize("candidate_failure", [False, True])
def test_the_counted_pool_grade_serves_no_hidden_field(
    case, tmp_path, monkeypatch, candidate_failure
):
    fixture = _setup(case, tmp_path, monkeypatch, candidate_failure=candidate_failure)
    result = _grade(fixture, counted=True)
    assert result["private_evaluation_state"] == "BOUND_DEVELOPMENT_ONLY", result
    exam_key = case["snapshot"].manifest_digest
    # what `direct_intake._feedback` serves: the caller's own best and latest Ladder documents ...
    served = LadderStore(fixture.adapter.ledger).served(
        OWNER, ChallengeKey(MOTOR, VERSION), exam_key
    )
    if not candidate_failure:
        assert result["ladder_feedback_state"] == "RECORDED"
    # both grades serve a Ladder document, so the walk below always checks one (review-c 14545)
    assert served["latest"] is not None
    documents = [d for d in (served["best"], served["latest"]) if d is not None]
    for document in documents:
        _ladder_document_closed(document)
    # ... and the v6 reply's gate failures (None unless the in-range gate failed)
    failures = gate_failure_feedback.read(fixture.adapter.ledger, TASK, exam_key)
    for entry in failures or ():
        assert set(entry) == set(gate_failure_feedback.KEYS), entry
    assert _hidden_keys({"best": served["best"], "latest": served["latest"]}) == []
    assert _hidden_keys({"gate_failures": failures}) == []


def test_a_recorded_gate_failure_list_serves_outputs_and_reasons_only(
    case, tmp_path, monkeypatch
):
    """The v6 reply's gate failures, NON-empty (review-c 14545: the counted grades above may record none): derived from
    a synthetic failing custody accuracy record that carries hidden fields (class, case id, threshold, the statistic's
    value), recorded on the grade's own ledger and read back as the reply reads it."""
    fixture = _setup(case, tmp_path, monkeypatch)
    exam_key = case["snapshot"].manifest_digest
    accuracy = {
        "gate": {"statistic": "p90", "threshold": 0.125},
        "rows": [
            {
                "verdict": "FAIL",
                "output": "mean_torque_nm",
                "class": "hard_w2",
                "case_id": "c9",
                "n_invalid": 0,
                "n_exact": 0,
                "p90": 0.5,
            },
            {
                "verdict": "FAIL",
                "output": "torque_ripple_nm",
                "class": "easy_w1",
                "case_id": "c3",
                "n_invalid": 2,
                "n_exact": 0,
                "p90": 0.25,
            },
            {"verdict": "PASS", "output": "emf_rms_v", "class": "easy_w1", "p90": 0.01},
        ],
    }
    failures = gate_failure_feedback.derive(accuracy)
    assert failures, "the synthetic record must yield gate failures"
    gate_failure_feedback.record(fixture.adapter.ledger, TASK, exam_key, failures)
    served = gate_failure_feedback.read(fixture.adapter.ledger, TASK, exam_key)
    assert served == failures and len(served) == 2
    for entry in served:
        assert set(entry) == set(gate_failure_feedback.KEYS), entry
        assert entry["reason"] in gate_failure_feedback.REASONS
    assert _hidden_keys({"gate_failures": served}) == []
    text = repr(served)
    for hidden in ("hard_w2", "easy_w1", "c9", "c3", "0.5", "0.125"):
        assert hidden not in text


# -- the miner's task outcome and its error rows ----------------------------------------------------------------------

#: The outcome keys `LeanRecipeAdapter._project` builds (its closed field-by-field projection).
OUTCOME_KEYS = {
    "schema",
    "submission_id",
    "challenge",
    "state",
    "evidence",
    "qualification",
    "reward",
    "task_id",
    "state_digest",
    "predictions_digest",
    "failure",
}
ISSUE_KEYS = {
    "reason_code",
    "failed_stage",
    "diagnostic_provenance",
    "reported_operation",
    "next_step",
}
#: Hidden keys planted on the stand-in provider's evidence: the projection must never carry one through.
PLANTED = {
    "case_ids": ["c0"],
    "draw_id": "d0",
    "set_digest": "sha256:" + "5" * 64,
    "truth": [1.0],
    "row_index": 0,
}


@pytest.mark.parametrize(
    "state",
    [
        DirectTaskStateV3.SUCCEEDED,
        DirectTaskStateV3.REFUSED,
        DirectTaskStateV3.FAILED_INFRA,
        DirectTaskStateV3.UNRESOLVED,
        DirectTaskStateV3.CANCELLED,
    ],
)
def test_the_task_outcome_and_its_error_rows_carry_no_hidden_field(state):
    adapter = object.__new__(LeanRecipeAdapter)
    adapter.challenge_id, adapter.challenge_version = MOTOR, VERSION
    adapter._evidence_label = "SYNTHETIC_FIXTURE"
    digest = "sha256:" + "e" * 64
    task = SimpleNamespace(
        task_id=SimpleNamespace(value=TASK),
        state=state,
        terminal_receipt=SimpleNamespace(
            state_digest="sha256:" + "d" * 64,
            predictions_digest=digest,
            refusal_code="synthetic_refusal",
        ),
    )
    evidence = {
        "official_eligible": False,
        "predictions_digest": digest,
        "reason_code": "synthetic",
        "failed_stage": "synthetic",
        "diagnostic_provenance": "synthetic",
        "reported_operation": None,
        "next_step": "synthetic",
        **PLANTED,
    }
    provider = SimpleNamespace(
        evaluation_pack_digest=None, public_result=lambda _task: evidence
    )
    outcome = LeanRecipeAdapter._project(adapter, task, provider)
    assert set(outcome) <= OUTCOME_KEYS, outcome
    assert set(outcome["challenge"]) == {"id", "version"}
    if "failure" in outcome:
        assert set(outcome["failure"]) <= {"code", "issues"}
        for issue in outcome["failure"].get("issues", ()):
            assert set(issue) == ISSUE_KEYS
    assert _hidden_keys(outcome) == []


#: Every file a miner door answers a refusal from.
DOOR_SOURCES = (
    "carbon/battery/intake.py",
    "carbon/challenge_validator/direct_intake.py",
)
_REFUSAL = re.compile(r'_refused\(\s*\d+\s*,\s*"([A-Za-z0-9_]+)"')


def test_every_error_row_a_miner_reads_names_no_hidden_state():
    # a refusal is the closed body {"refused": code}
    assert set(battery_intake._refused(404, "not_found").body) == {"refused"}
    codes = set()
    for name in DOOR_SOURCES:
        codes |= set(_REFUSAL.findall((ROOT / name).read_text(encoding="utf-8")))
    assert "feedback_submission_unknown" in codes  # the scan reads the door's literals
    # the closed reason codes the grade documents and the outcome show
    codes |= set(grade_feedback.REASONS)
    codes |= set(grade_feedback.STATUSES)
    codes |= set(grade_feedback.GATE_REASONS)
    codes |= set(grade_feedback.GATE_FAIL_CODE.values())
    codes |= set(grade_feedback.GATE_RESULTS)
    codes |= set(gate_failure_feedback.REASONS)
    codes.add(lean_recipe.WITHDRAWN_CODE)
    assert [
        (code, _hidden_words(code)) for code in sorted(codes) if _hidden_words(code)
    ] == []


# -- the practice summary ----------------------------------------------------------------------------------------------

#: The served practice summary's keys (`registered.RegisteredSpec.practice_summary`, built field by field), with the
#: optional published practice gates (`_practice_gates`).
PRACTICE_KEYS = {
    "cases",
    "outputs",
    "dtype",
    "n_cases",
    "n_scored",
    "score",
    "score_meaning",
    "aggregate_error",
    "components",
    "error_scale",
    "status",
    "gate_failures",
    "eligible",
}


@pytest.mark.parametrize("gated", [False, True])
def test_the_practice_summary_serves_no_hidden_field(rows, monkeypatch, gated):
    if gated:
        monkeypatch.setattr(
            rows.module,
            "practice_gates",
            lambda *a: {"g_a": 0, "g_b": 4},
            raising=False,
        )
    spec = registered.spec_for(*CAMPAIGN_KEY)
    material = _material()
    value = practice.summary(
        spec,
        CAMPAIGN_KEY[1],
        material["interface_document"],
        np.full((4, 1), 0.25),
        material,
    )
    assert set(value) <= PRACTICE_KEYS, value
    assert registered._SUMMARY <= set(value)
    assert list(value["components"]) == [name for name, _ in practice.components(spec)]
    assert ("gate_failures" in value) is gated
    assert _hidden_keys(value) == []


def test_the_f08_practice_error_scale_serves_no_hidden_field():
    scale = practice.error_scale(SimpleNamespace(prefix="f08"), "1.5")
    assert scale["reference"] == "POINT_ESTIMATE_DIAGNOSTIC"  # the one exempted text
    assert _hidden_keys({"error_scale": scale}) == []


# -- the exam card (published_exam block) ------------------------------------------------------------------------------


def _card_closed(block):
    assert set(block) <= pe.ALLOWED_FIELDS, set(block) - pe.ALLOWED_FIELDS
    for gate in block.get("gates") or ():
        assert set(gate) <= {"id", "passes_when", "value"}, gate


@pytest.mark.parametrize("key", pe.served())
def test_every_served_exam_card_names_no_hidden_field(key):
    block = pe.for_version(*key)
    assert block is not None
    _card_closed(block)
    assert _hidden_keys(block) == [], key


def test_an_accuracy_parts_card_with_its_parts_summary_names_no_hidden_field(publish):
    block = publish(_file(parts_summary=_summary()), _row())
    assert block is not None, pe.REFUSED
    _card_closed(block)
    assert _hidden_keys(block) == []
    # the registered row's custody digest and class vocabulary stay off the card
    keys = set(_all_keys(block))
    assert "cells_sha256" not in keys and "coverage_class_vocabulary" not in keys
    # the per-part lists reach the card as text, never as a section of their own
    assert pe.PARTS_SUMMARY not in keys
