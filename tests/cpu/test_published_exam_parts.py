"""The published block of a version scored by accuracy alone, in registered parts (owner SCORING-3PART-ACCURACY).

Synthetic version, rows and values only: no real version, threshold, minimum or limit is here. Every claim the block makes
about the grade is held against the grader's own rule.
"""

from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace

import pytest

from carbon.challenge_kit import version_registry
from carbon.challenge_registry import exam_registry, speed_gate
from carbon.challenge_registry import published_exam as pe
from carbon.scoring import pool_exam, pool_physics_score, pool_version

KEY = ("zz-synthetic", "0.2")
WORDS = {
    "hard": "cases where the physics is strongly nonlinear",
    "limit": "cases near a registered limit",
    "transfer": "a held-out design family",
}


def _row():
    return {
        "optimizer": {
            "coverage_plan_sha256": "b" * 64,
            "coverage_plan_sums_sha256": "c" * 64,
            "coverage_class_vocabulary": ["one", "two"],
        },
        "physics": {
            "cells_sha256": "a" * 64,
            "gate_statistic": "p90",
            "gate_threshold": {"y": 9.0, "z": 7.5},
            "gate_cases": "agen",
            "enters": "a",
            "ad_split": 0.5,
            "total_rule": "a_only",
            "scoring": "headroom",
            "skill_form": "log",
            "h_min": 4,
            "h_lo": 2.5,
            "n_min": 12,
            "target_kind": "accuracy_only",
            "parts": {"transfer": 5, "hard": 3, "limit": 4},
        },
        "pool_only": True,
        "row_check": {"rel_tol": 0.0, "abs_tol": 1e-9, "subset": 4, "epoch": "E1"},
    }


def _file(**changes):
    document = {
        "schema": pe.PUBLISHED_FILE_SCHEMA,
        "version": " ".join(KEY),
        "kind": pe.ACCURACY_PARTS,
        "parts": dict(WORDS),
        "gates": [
            {
                "id": "finite_outputs",
                "passes_when": "every output is a finite number",
                "value": None,
            }
        ],
        "sections": {
            "minimums": {"A": None, "note": "synthetic"},
            "limits": {"inputs": {"a": [0.0, 1.0]}, "source": "synthetic"},
        },
    }
    document.update(changes)
    return document


@pytest.fixture
def publish(tmp_path, monkeypatch):
    """Run the registration step for one synthetic registry version; returns its block (None when refused)."""
    monkeypatch.setattr(pe, "_ROOT", tmp_path)
    for name in ("_BY_VERSION", "_REGISTERED_POOL", "_PART_WORDS", "REFUSED"):
        monkeypatch.setattr(pe, name, dict(getattr(pe, name)))
    # the synthetic registration starts with no refusal of its own (a committed version still waiting on its crown row
    # is test_exam_registry_published's release gate, not this fixture's)
    monkeypatch.setattr(pe, "REFUSED", {})
    monkeypatch.setattr(pe, "FROM_REGISTRY", set(pe.FROM_REGISTRY))
    monkeypatch.setattr(pe, "_POOL_VERSIONS", pe._POOL_VERSIONS | {KEY})
    monkeypatch.setattr(exam_registry, "keys", lambda name: (KEY,))
    monkeypatch.setattr(speed_gate, "solver_seconds", lambda *key: 100)
    monkeypatch.setattr(speed_gate, "ceiling_seconds", lambda *key: 0.2)
    monkeypatch.setattr(
        version_registry,
        "entry",
        lambda *key: SimpleNamespace(sealed_evaluation="zz-synthetic-pool-sealed-v2"),
    )

    def run(document=None, row=None):
        raw = json.dumps(_file() if document is None else document).encode()
        (tmp_path / "file.json").write_bytes(raw)
        named = {"path": "file.json", "sha256": hashlib.sha256(raw).hexdigest()}
        monkeypatch.setattr(exam_registry, "field", lambda *asked: named)
        rows = {} if row is None else {" ".join(KEY): row}
        monkeypatch.setattr(pe, "_constants_rows", lambda: rows)
        pe._BY_VERSION.pop(KEY, None)
        pe._REGISTERED_POOL.pop(KEY, None)
        pe.REFUSED.pop(KEY, None)
        pe._add_registered_blocks()
        return pe.for_version(*KEY)

    return run


@pytest.mark.parametrize("stated", [True, False])
def test_a_confirmation_set_is_published_only_when_the_crown_row_states_it(
    publish, tmp_path, monkeypatch, stated
):
    # RB 2.0's pool row carries a confirmation block; the block itself is never published, the crown rule says it
    row = {**_row(), "confirmation": {"sets_sha256": "e" * 64, "classes": ["one"]}}
    own = {"margin": 0.25, **({"confirmation": {"tie": "x"}} if stated else {})}
    crown = tmp_path / f"crown_{stated}.json"
    crown.write_text(json.dumps({"versions": {" ".join(KEY): own}}), encoding="utf-8")
    monkeypatch.setattr(pe, "_CROWN_ROWS", crown)
    block = publish(row=row)
    if stated:
        assert pe.REFUSED == {} and block["koth"]["note"] == pe._KOTH_CONFIRMED_NOTE
        assert "e" * 64 not in json.dumps(block)
    else:
        assert block is None
        assert "confirmation_not_stated_by_the_crown_row" in pe.REFUSED[KEY]


def test_a_crown_row_with_a_floor_and_a_minimum_total_still_states_the_set(
    publish, tmp_path, monkeypatch
):
    # the relaunch crown rows carry baseline_floor and minimum_total (crown_official.MINIMUM_TOTAL): neither changes
    # which number ranks, so the confirmation stays stated and the version publishes
    row = {**_row(), "confirmation": {"sets_sha256": "e" * 64, "classes": ["one"]}}
    own = {
        "margin": 0.0086,
        "confirmation": {"tie": "x"},
        "baseline_floor": 0.0,
        "minimum_total": 0.05,
    }
    crown = tmp_path / "crown_minimum.json"
    crown.write_text(json.dumps({"versions": {" ".join(KEY): own}}), encoding="utf-8")
    monkeypatch.setattr(pe, "_CROWN_ROWS", crown)
    block = publish(row=row)
    assert pe.REFUSED == {} and block["koth"]["note"] == pe._KOTH_CONFIRMED_NOTE


def test_the_block_is_accuracy_alone_in_equal_parts(publish):
    block = publish(row=_row())
    assert pe.REFUSED == {}
    assert set(block) <= pe.ALLOWED_FIELDS
    assert block["schema"] == pe.SCHEMA_POOL
    assert "design_search" not in block and "design_value_scales" not in block
    score = block["score"]
    assert score["formula"] == "TOTAL = A" and score["weights"] == {"A": 1.0}
    assert [leg["id"] for leg in score["legs"]] == ["hard", "limit", "transfer"]
    assert {leg["weight"] for leg in score["legs"]} == {"1/3"}
    assert [leg["measures"] for leg in score["legs"]] == [
        WORDS["hard"],
        WORDS["limit"],
        WORDS["transfer"],
    ]
    for part, words in WORDS.items():
        assert f"{part}: {words}" in score["rule"]["A"]
    assert "refused by name" in score["rule"]["A"]
    assert "never scored" in score["rule"]["A"]
    assert "y 9 U, z 7.5 U" in score["rule"]["gate"]
    assert block["limits"] == {"inputs": {"a": [0.0, 1.0]}, "source": "synthetic"}
    assert not {"exam_shape", "physics_laws", "design_value_scales"} & set(block)
    assert block["practice_vs_exam"] == pe._PRACTICE_PARTS
    assert block["population"] == pe._POPULATION_PARTS
    assert len(json.dumps(block)) < 16384


def test_the_gates_are_the_grader_s_own_and_in_its_order(publish):
    block = publish(row=_row())
    assert [gate["id"] for gate in block["gates"]] == [
        "finite_outputs",
        pool_exam.ROW_GATE,
        pool_exam.PHYSICS_GATE,
        pool_exam.SPEED_GATE,
        pool_exam.ACCURACY_GATE,
    ]


def test_no_line_mentions_a_design_half(publish):
    block = publish(row=_row())
    lines = {line["id"]: line["text"] for line in block["how_you_are_tested"]}
    assert set(lines) == {
        "score",
        "optimizer",
        "out_of_range",
        "gates",
        "speed",
        "practice",
    }
    text = json.dumps(block).lower()
    for words in ("0.5 * d", "0.5 x d", "inverse design", "menu", "query budget"):
        assert words not in text
    for words in pe._WITHHELD_WORDS:
        assert words not in text
    assert "0.2 s per design" in lines["speed"]
    # what a failed in-range gate tells a miner today (v2 7005; miner-ux 7019 read the code)
    disclosed = "the grade names each failing output and why"
    assert disclosed in lines["gates"]
    assert "never shows the error values, the class or the cases" in lines["gates"]


def test_the_disclosure_is_the_shared_line_s_own():
    shared = {line_id: text for line_id, _title, text in pe.HOW_TESTED_LINES}["gates"]
    for words in (
        "the grade names each failing output and why: over the limit, or an invalid answer.",
        "It never shows the error values, the class or the cases.",
    ):
        assert words in shared


def test_nothing_of_custody_is_published(publish):
    """The row check's tolerance, size and epoch, the sealed document's digest, a class name and a part's least number of
    designs stay out of the block and out of the registered constants."""
    row = _row()
    row["physics"]["parts"] = {"hard": 7001, "limit": 7002, "transfer": 7003}
    row["physics"]["report_only_cells"] = [["zz-secret-class", "y"]]
    row["row_check"] = {
        "rel_tol": 0.001234,
        "abs_tol": 0.005678,
        "subset": 4321,
        "epoch": "zz-epoch",
    }
    text = json.dumps([publish(row=row), pe.registered_pool(*KEY)])
    secrets = ("0.001234", "0.005678", "4321", "zz-epoch", "a" * 64)
    for secret in (*secrets, "7001", "7002", "7003", "zz-secret-class"):
        assert secret not in text


def test_a_cap_on_one_case_is_stated_without_its_value(publish):
    sentence = "counted as at most a registered cap"
    assert sentence not in publish(row=_row())["score"]["rule"]["A"]
    row = _row()
    row["physics"]["row_cap_u"] = 8765.0
    block = publish(row=row)
    assert sentence in block["score"]["rule"]["A"]
    assert "8765" not in json.dumps([block, pe.registered_pool(*KEY)])


def test_typed_and_report_only_outputs_are_named(publish):
    row = _row()
    row["physics"]["report_only_outputs"] = ["extra_y"]
    row["physics"]["typed_outputs"] = [{"output": "time_to_x"}]
    text = publish(row=row)["score"]["rule"]["A"]
    assert "Recorded, never scored or gated: extra_y." in text
    assert "can be a state instead of a number: time_to_x." in text


def test_the_words_are_held_against_the_grader_s_rule():
    assert set(pe._SKILL_TEXT) == set(pool_physics_score.SKILL_FORMS)
    assert "a_only" in pool_physics_score.TOTAL_RULES
    assert "headroom" in pool_physics_score.SCORINGS
    # the skill the text states is the skill the grader computes (A_c = 4, E = 2)
    for form, stated in (("log", 0.5), ("linear", 2.0 / 3.0)):
        rule = SimpleNamespace(skill_form=form)
        assert pool_physics_score.skill(rule, 4.0, 2.0) == pytest.approx(stated)


def test_the_grader_s_own_parser_reads_the_same_row(tmp_path):
    row = _row()
    path = tmp_path / "pool_constants.json"
    document = json.loads(pool_version.CONSTANTS.read_bytes())
    path.write_text(json.dumps({**document, "versions": {" ".join(KEY): row}}))
    policies = pool_version.registered_policies(*KEY, path=path)
    read = pe.registration(pe.ACCURACY_PARTS, row)
    assert read["parts"] == [name for name, _least in policies.physics.parts]
    assert read["gate"]["threshold_u"] == policies.physics.gate_threshold
    assert read["row_cap"] is (policies.physics.row_cap_u is not None)
    assert read["a"]["n_min"] == policies.physics.n_min
    assert policies.menu is None and policies.pool_only is True
    assert read["total"] == {"rule": policies.physics.total_rule}


@pytest.mark.parametrize(
    "change",
    [
        lambda row: row["physics"].update(total_rule="half_a_half_d"),
        lambda row: row["physics"].update(scoring="cells"),
        lambda row: row["physics"].update(skill_form="other"),
        lambda row: row["physics"].update(parts={}),
        lambda row: row["physics"].update(parts={"hard": 0, "limit": 1, "transfer": 1}),
        lambda row: row["physics"].update(
            parts={"hard": None, "limit": 1, "transfer": 1}
        ),
        lambda row: row["physics"].update(
            parts={"hard": True, "limit": 1, "transfer": 1}
        ),
        lambda row: row["physics"].update(h_min=None),
        lambda row: row["physics"].update(gate_threshold=None),
        lambda row: row.update(pool_only=False),
        lambda row: row.update(menu={}),
        lambda row: row.update(row_check=None),
        lambda row: row.pop("row_check"),
        lambda row: row["physics"].pop("parts"),
        lambda row: row["physics"].update(parts={"hard": 1, "limit": 1}),
        lambda row: row["physics"]["parts"].update(hard="HUMAN_INPUT"),
        # a rule the text does not describe is never published as if it were not there
        lambda row: row["physics"].update(another_rule=20),
        lambda row: row["physics"].update(row_cap_u=1),
        lambda row: row["physics"].update(
            row_cap_u=20, typed_outputs=[{"output": "x"}]
        ),
        lambda row: row["physics"].update(target_kind="other"),
        lambda row: row["physics"].pop("target_kind"),
        lambda row: row.update(honesty={"scale": 1.0}),
        lambda row: row["physics"].update(part_weights={"hard": 2}),
        lambda row: row["physics"].update(enters="other"),
    ],
)
def test_a_row_that_is_not_accuracy_parts_publishes_nothing(publish, change):
    row = _row()
    change(row)
    assert publish(row=row) is None
    assert KEY in pe.REFUSED and pe.registered_pool(*KEY) is None


def test_without_its_constants_nothing_is_published(publish):
    assert publish() is None
    assert "constants_not_registered" in pe.REFUSED[KEY]


@pytest.mark.parametrize(
    "change",
    [
        {"parts": {}},
        {"parts": {"hard": "x"}},
        {"parts": {**WORDS, "fourth": "x"}},
        {"parts": {**WORDS, "transfer": " "}},
        {"parts": {**WORDS, "transfer": "designs Outside the training range"}},
        {"a_acc": "x"},
        {"extra": 1},
        {"gates": []},
        {"gates": [{"id": "row_independence", "passes_when": "x", "value": None}]},
        {"gates": [{"id": "in_range_accuracy", "passes_when": "x", "value": None}]},
        {"gates": [{"id": "speed", "passes_when": "x", "value": None}]},
        {"sections": {"minimums": {"A": None}, "design_value_scales": {"y": 1}}},
        {"sections": {}},
        # where the limit part's cases sit, and how a class is laid out, is never published (v2 6953, review-b 6995)
        {"limit_values": [{"output": "y", "values": [1.0]}]},
        *(
            {"sections": {"minimums": {"A": None}, "limits": limits}}
            for limits in (
                {"inputs": {"a": [0.0, 1.0]}, "source": "x", "y_max": 100.0},
                {"inputs": {"a": [0.0, 1.0]}},
                {"inputs": {}, "source": "x"},
                {"inputs": {"a": [0.0]}, "source": "x"},
                {"inputs": {"a": ["low", "high"]}, "source": "x"},
                {"source": "x"},
                [],
            )
        ),
        {"sections": {"minimums": {"A": None}, "exam_shape": {"cells": 3}}},
        {"sections": {"minimums": {"A": None}, "physics_laws": {"gated": []}}},
    ],
)
def test_a_file_that_does_not_hold_up_publishes_nothing(publish, change):
    assert publish(_file(**change), _row()) is None
    assert KEY in pe.REFUSED


def test_one_threshold_for_every_output_reads_as_one(publish):
    row = _row()
    row["physics"]["gate_threshold"] = 6.0
    assert "for every output (6 U)" in publish(row=row)["score"]["rule"]["gate"]


def test_no_code_version_is_of_this_kind_but_the_v3_mainnet_ones():
    import registry_rows

    # the accuracy-parts versions are exactly the committed published files that say so, and the Carbon-JAX v3 mainnet
    # versions the code publishes as accuracy-parts exams (`_V3_MAINNET_EXAMS`)
    named = registry_rows.published_parts_versions()
    expected = named | set(pe._V3_MAINNET_EXAMS)
    assert {
        key for key, own in pe._REGISTERED_POOL.items() if pe._is_accuracy_parts(own)
    } == expected
    assert named <= pe.FROM_REGISTRY
    assert set(pe._PART_WORDS) == expected


# -- the per-part card lists (model-eval Q5, v2 12509) ---------------------------------------------------------------------


def _summary(**changes):
    entries = {
        part: {"report_only_outputs": [], "report_only_in_some_cases": []}
        for part in WORDS
    }
    entries["limit"] = {
        "report_only_outputs": ["y"],
        "report_only_in_some_cases": ["z"],
    }
    entries.update(changes)
    return entries


def test_the_per_part_lists_reach_the_registered_constants(publish):
    publish(_file(parts_summary=_summary()), _row())
    assert pe.REFUSED == {}
    assert pe._REGISTERED_POOL[KEY][pe.PARTS_SUMMARY] == _summary()


def test_a_file_without_the_lists_publishes_as_before(publish):
    publish(row=_row())
    assert pe.PARTS_SUMMARY not in pe._REGISTERED_POOL[KEY]


@pytest.mark.parametrize(
    "summary",
    [
        {k: v for k, v in _summary().items() if k != "hard"},
        _summary(extra={"report_only_outputs": [], "report_only_in_some_cases": []}),
        _summary(hard={"report_only_outputs": []}),
        _summary(
            hard={
                "report_only_outputs": [],
                "report_only_in_some_cases": [],
                "admitted_cells": 3,
            }
        ),
        # a class name is not an output
        _summary(
            hard={"report_only_outputs": ["one"], "report_only_in_some_cases": []}
        ),
        _summary(
            hard={"report_only_outputs": ["y"], "report_only_in_some_cases": ["y"]}
        ),
        _summary(hard={"report_only_outputs": "y", "report_only_in_some_cases": []}),
    ],
)
def test_a_malformed_or_class_naming_list_refuses_the_file(publish, summary):
    assert publish(_file(parts_summary=summary), _row()) is None
    assert "parts_summary" in pe.REFUSED[KEY]


def test_the_card_states_each_parts_lists_in_the_words_v2_allowed(publish):
    block = publish(_file(parts_summary=_summary()), _row())
    text = block["score"]["rule"]["A"]
    lines = (
        " Limit part. Recorded, never scored in this part: y."
        " Recorded, not scored in some cases of this part: z."
    )
    assert text.endswith(lines)
    # a part whose lists are empty says nothing
    assert "Hard part." not in text and "Transfer part." not in text
    # the How you're tested page carries the same lines
    assert lines in json.dumps(block["how_you_are_tested"])
    # no count and no share word (v2 12509)
    for word in ("most", "few", "half", "admitted_cells"):
        assert word not in text.split("A part's score is the mean")[1]


def test_without_the_lists_the_card_is_unchanged(publish):
    plain = publish(row=_row())["score"]["rule"]["A"]
    empty = {
        part: {"report_only_outputs": [], "report_only_in_some_cases": []}
        for part in WORDS
    }
    assert publish(_file(parts_summary=empty), _row())["score"]["rule"]["A"] == plain


def test_every_crown_row_key_beside_margin_and_score_is_allowed_here():
    # one rule for every crown row key crown_official accepts: the published exam allows each, so a new row key can
    # never make a version silently refused here (minimum_total, then confirmation_floor and floor_members, each did)
    from carbon.challenge_validator import crown_official

    assert pe._ROW_EXTRAS == crown_official.ROW_EXTRAS


def test_a_relaunch_crown_row_with_its_confirmation_floor_and_members_states_the_set(
    publish, tmp_path, monkeypatch
):
    # owner OUTSIDE-REVIEW-RULINGS 1a and 2: the relaunch crown rows carry confirmation_floor and floor_members
    row = {**_row(), "confirmation": {"sets_sha256": "e" * 64, "classes": ["one"]}}
    member = {"gates": "PASS", "open_total": 0.0, "confirmation_total": -0.1}
    own = {
        "margin": 0.0086,
        "confirmation": {"tie": "x"},
        "baseline_floor": 0.0,
        "minimum_total": 0.05,
        "confirmation_floor": -0.1,
        "floor_members": {"owner_model": member, "shipped_starter": member},
    }
    crown = tmp_path / "crown_relaunch.json"
    crown.write_text(json.dumps({"versions": {" ".join(KEY): own}}), encoding="utf-8")
    monkeypatch.setattr(pe, "_CROWN_ROWS", crown)
    block = publish(row=row)
    assert pe.REFUSED == {} and block["koth"]["note"] == pe._KOTH_CONFIRMED_NOTE
