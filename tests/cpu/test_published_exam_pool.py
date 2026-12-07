"""The pool-graded published block (Validator spec
POOL_GRADER_AND_PROOF_SUITE_SPEC_20261024): it is data-only, Challenge-neutral,
carries only what the spec fixes (every owner constant is "not yet
registered"), reveals nothing the exam-safety ruling withholds, and leaves every
version served today unchanged."""

import json
from pathlib import Path

import pytest
import registry_rows

from carbon.challenge_registry import published_exam as pe

#: Same words the publish ruling withholds (test_published_exam.WITHHELD), plus
#: the pool grader's own private material.
WITHHELD = (
    "seeds",
    "seed_root",
    "derived seed",
    "draw_id",
    "hidden_case",
    "private_metadata",
    "fingerprint",
    "pack_set",
    "manifest",
    "custody",
    "lattice",
    "mesh",
    "refit",
    "yield",
    "start point",
    "starting point",
)
ROOT = Path(__file__).resolve().parents[2]
SERVED = pe.served()
SOME = ("f08-ribbed-bracket", "1.5")
NEW = ("f08-ribbed-bracket", "9.9")  # synthetic: a version the registry does not serve


def _walk(value):
    if isinstance(value, dict):
        for k, v in value.items():
            yield str(k)
            yield from _walk(v)
    elif isinstance(value, list):
        for v in value:
            yield from _walk(v)
    elif isinstance(value, str):
        yield value


def _numbers(value):
    if isinstance(value, dict):
        for v in value.values():
            yield from _numbers(v)
    elif isinstance(value, list):
        for v in value:
            yield from _numbers(v)
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        yield value


@pytest.fixture
def pool_version(monkeypatch):
    """Register a synthetic version as pool-graded, using a served version's facts."""
    own = dict(pe._BY_VERSION[SOME])
    own["score"] = pe.pool_score("accuracy of the model's outputs on the exam's cases")
    monkeypatch.setitem(pe._BY_VERSION, NEW, own)
    monkeypatch.setattr(pe, "_POOL_VERSIONS", frozenset({NEW}))
    return pe.for_version(*NEW)


#: The pool-graded versions (M2/M3; new, pre-publish): the only versions that serve the v2 block.
POOL_KEYS = frozenset(
    {
        ("f08-ribbed-bracket", "1.6"),
        ("f08-ribbed-bracket", "1.7"),
        ("f02", "2.5"),
        ("electric-motor-magnetics", "1.5"),
        # intended effect of registering Motor 1.6 (version overlay, sealed motor-pool-sealed-v2)
        ("electric-motor-magnetics", "1.6"),
        # intended effect of registering Motor 1.8 (version overlay, sealed motor-pool-sealed-v3)
        ("electric-motor-magnetics", "1.8"),
        ("chip-cold-plate", "1.5"),
        ("chip-cold-plate", "1.6"),
        ("chip-cold-plate", "1.7"),
        # intended effect of registering Cooling 1.8 (version overlay, sealed cooling-pool-sealed-v4)
        ("chip-cold-plate", "1.8"),
    }
)


#: Pool-graded code-served versions with no published block yet, by name: Motor 1.9 serves none until its parts file and
#: pool values are registered. On an explicitly testnet door its stand-in exam row publishes it from the registry
#: (kits/motor_1_9/published_exam.json), so there it is not unpublished.
#: Motor 1.10 (relaunch) is pool-graded through its overlay entry and serves no block until its parts file and pool row are registered.
UNPUBLISHED = (
    frozenset(
        {("electric-motor-magnetics", "1.9"), ("electric-motor-magnetics", "1.10")}
    )
    - pe.FROM_REGISTRY
)
#: A row-served path C stand-in-only pool version off an explicitly testnet door: its overlay entry names its pool
#: evaluation, its exam row is absent here (v2 16798), so it publishes nothing.
ABSENT = frozenset(
    key for key in pe._POOL_VERSIONS if not registry_rows.served_version(key)
)


def test_only_the_pool_versions_are_pool_graded():
    # a version published from its exam registry row is pool-graded with no edit here
    # (RB 2.0 is one: published from its parts file and pool row)
    assert pe._POOL_VERSIONS - pe.FROM_REGISTRY == POOL_KEYS | UNPUBLISHED | ABSENT
    for key in UNPUBLISHED | ABSENT:
        assert pe.for_version(*key) is None, key
    assert ("f08-ribbed-bracket", "2.0") in pe.FROM_REGISTRY
    for key in SERVED:
        block = pe.for_version(*key)
        if key in pe._POOL_VERSIONS:
            assert block["schema"] == pe.SCHEMA_POOL
            if pe._is_accuracy_parts(pe.registered_pool(*key)):
                # no design half; only a registry file publishes this kind
                assert "design_search" not in block and key in pe.FROM_REGISTRY
            elif pe.ranked_by_accuracy(*key):
                assert "design_search" not in block
            elif key in pe._REGISTERED_POOL:
                assert block["design_search"] != pe._DESIGN_SEARCH
            else:
                assert block["design_search"] is pe._DESIGN_SEARCH
            continue
        assert block["schema"] == pe.SCHEMA
        assert "design_search" not in block
        assert block["practice_vs_exam"] == pe._PRACTICE


def test_a_pool_version_serves_the_v2_schema_and_the_design_search(pool_version):
    assert pool_version["schema"] == pe.SCHEMA_POOL
    assert pool_version["design_search"] is pe._DESIGN_SEARCH
    assert pool_version["practice_vs_exam"] == pe._PRACTICE_POOL


def test_every_pool_section_is_on_the_allow_list(pool_version):
    assert set(pool_version) <= pe.ALLOWED_FIELDS


def test_the_pool_block_reveals_nothing_the_ruling_withholds(pool_version):
    words = " ".join(_walk(pool_version)).lower()
    for word in WITHHELD:
        assert word not in words, word


def test_the_pool_block_survives_json_and_is_small(pool_version):
    assert len(json.dumps(pool_version, sort_keys=True)) < 16000


def test_owner_constants_are_not_yet_registered_and_the_registered_ones_are_exact(
    pool_version,
):
    search = pool_version["design_search"]
    assert search["search"]["query_budget"] == pe.NOT_REGISTERED
    assert search["per_target_score"]["honesty_scale"] == pe.NOT_REGISTERED
    assert search["targets_and_pools"] == (
        "6 targets per set, 2 sets; 100 solved designs per target"
    )
    rule = pool_version["score"]["rule"]
    assert pe.NOT_REGISTERED in rule["A"]
    assert rule["D"] == (
        "D = min(mean of the per-target scores of a set, C); see design_search"
    )
    assert pe.NOT_REGISTERED not in rule["D"]


def test_the_design_search_publishes_no_number_the_spec_does_not_fix(pool_version):
    # The only number is the infeasible target's 0; budgets, scales and counts
    # are owner-set (or withheld) and appear as the words "not yet registered".
    assert list(_numbers(pool_version["design_search"])) == [0]


def test_the_pool_score_keeps_the_formula_and_drops_the_old_design_legs():
    score = pe.pool_score("accuracy")
    assert score["formula"] == "TOTAL = 0.5 * A + 0.5 * D"
    assert score["weights"] == {"A": 0.5, "D": 0.5}
    ids = [leg["id"] for leg in score["legs"]]
    assert ids == [
        "A_acc",
        "A_robust",
        "A_law",
        "A_response",
        "A_gen",
        "D_opt",
        "C",
    ]
    assert not {"V_pair", "V_feas", "V_var"} & set(ids)


def test_the_practice_text_says_practice_never_touches_the_exam_s_hidden_questions():
    assert "public bank" in pe._PRACTICE_POOL
    assert "never touches the exam's hidden targets" in pe._PRACTICE_POOL
    assert "not an exam total" in pe._PRACTICE_POOL


def test_the_grader_is_not_imported_by_the_published_data_module():
    # Data only: the miner door carries no exam code.
    source = Path(pe.__file__).read_text(encoding="utf-8")
    assert "import carbon.scoring" not in source
    assert "from carbon.scoring" not in source


# --- "How you're tested" (owner, 2026-10-25) ---------------------------------

MINING = ROOT / "docs" / "MINING.md"
HIDDEN_IN_HOW = (
    "seed",
    "start point",
    "starting point",
    "pool",
    "cma-es seed",
    "extended region",
    "25 %",
)


def _how_section():
    text = MINING.read_text(encoding="utf-8")
    start = text.index("## How you're tested")
    return text[start : text.index("\n## ", start + 5)]


def test_a_pool_version_serves_the_how_you_are_tested_lines(pool_version):
    lines = pool_version["how_you_are_tested"]
    assert [line["id"] for line in lines] == [
        "score",
        "inverse_design",
        "optimizer",
        "variants",
        "out_of_range",
        "gates",
        "speed",
        "minimums",
        "practice",
    ]
    assert all(set(line) == {"id", "title", "text"} for line in lines)


def test_only_the_pool_versions_carry_them():
    for key in SERVED:
        pool = key in pe._POOL_VERSIONS
        assert ("how_you_are_tested" in pe.for_version(*key)) == pool


def test_nothing_hidden_is_on_the_how_you_are_tested_lines():
    for challenge_id in pe._SPEED_CEILING_SECONDS:
        text = " ".join(
            line["title"] + " " + line["text"]
            for line in pe.how_you_are_tested(challenge_id)
        ).lower()
        for word in HIDDEN_IN_HOW:
            assert word not in text, (challenge_id, word)


def test_mining_md_says_exactly_what_the_block_says():
    section = _how_section()
    for _id, _title, text in pe.HOW_TESTED_LINES:
        assert text in section, _id
    for challenge_id, ceiling in pe._SPEED_CEILING_SECONDS.items():
        assert f"{ceiling} s" in section, challenge_id
        speed = next(
            line
            for line in pe.how_you_are_tested(challenge_id)
            if line["id"] == "speed"
        )
        assert speed["text"].startswith(pe.SPEED_LINE)
        assert f"{ceiling} s per design" in speed["text"]


def test_the_ceilings_are_the_solver_time_over_500():
    solver_seconds = {
        "f02": 190,
        "f08-ribbed-bracket": 1040,
        "chip-cold-plate": 1420,
        "electric-motor-magnetics": 1650,
    }
    for challenge_id, seconds in solver_seconds.items():
        assert pe._SPEED_CEILING_SECONDS[challenge_id] == round(seconds / 500, 2)


def test_the_launchpad_page_shows_the_lines_from_the_challenge_s_own_block():
    source = (ROOT / "scripts" / "dev" / "miner_launchpad" / "app.js").read_text(
        encoding="utf-8"
    )
    assert "published_exam?.how_you_are_tested" in source
    assert "How you're tested" in source


# --- Motor 1.5: the owner's registered values are published (Validator 00:26Z) ----------------------------

MOTOR_15 = ("electric-motor-magnetics", "1.5")


def test_the_registered_values_equal_the_constants_file():
    document = json.loads(
        (ROOT / "scripts/validator_host_classes/pool_constants.json").read_bytes()
    )
    row = document["versions"]["electric-motor-magnetics 1.5"]
    own = pe.registered_pool(*MOTOR_15)
    assert own["query_budget"] == row["optimizer"]["budget"]
    assert own["initial_step"] == row["optimizer"]["sigma0"]
    assert own["honesty_scale"] == row["honesty"]["scale"]
    assert own["honesty_reduction"] == row["honesty"]["reduction"]
    assert own["a_multiplier"] == row["a_multiplier"]
    assert own["a_gen_rule"] == row["a_rule"]["kind"]
    assert own["a_gen_scales"] == row["agen_scales"]
    assert own["c_rule"] == row["c_rule"]["kind"]


def test_only_a_fully_registered_version_publishes_numbers():
    document = json.loads(
        (ROOT / "scripts/validator_host_classes/pool_constants.json").read_bytes()
    )
    for key in POOL_KEYS:
        # a pool version with no constants row yet (Motor / Cooling 1.8 before their slice 3) is NOT registered
        row = document["versions"].get(f"{key[0]} {key[1]}")
        registered = row is not None and "HUMAN_INPUT" not in json.dumps(row)
        assert (key in pe._REGISTERED_POOL) == registered, key


def test_motor_15_publishes_its_registered_rules():
    block = pe.for_version(*MOTOR_15)
    search = block["design_search"]
    assert search["search"]["query_budget"] == 60
    assert search["search"]["initial_step"] == 0.25
    assert search["per_target_score"]["honesty_scale"] == 1.0
    rule = block["score"]["rule"]
    assert "1 / (1 + 3 x)" in rule["A"] and "A_gen" in rule["A"]
    assert pe.NOT_REGISTERED not in rule["A"]
    assert pe.NOT_REGISTERED not in json.dumps(search)
    lines = {line["id"]: line["text"] for line in block["how_you_are_tested"]}
    assert "registered_values" in lines
    assert "The query budget is 60." in lines["inverse_design"]
    assert "not yet registered" not in lines["inverse_design"] + lines["optimizer"]
    text = lines["registered_values"]
    for needle in ("60 times", "0.25", "s = 1", "3 x", "0.0743", "0.0868", "smaller"):
        assert needle in text, needle


#: Registered PROVISIONAL, testnet (OWNER-POOL-CONSTANTS-PROVISIONAL-01): Motor 1.5's row, own A_gen scales.
PROVISIONAL = {
    ("chip-cold-plate", "1.6"),
    ("f08-ribbed-bracket", "1.7"),
    ("f02", "2.5"),
}


def test_the_provisional_versions_publish_motor_1_5_s_row_with_their_own_scales():
    motor = pe.registered_pool(*MOTOR_15)
    skip = ("a_gen_scales", "source")
    for key in PROVISIONAL:
        own = pe.registered_pool(*key)
        assert own is not None, key
        assert "PROVISIONAL" in own["source"]
        # F08 1.7 asks 80 times, not 60 (OWNER-F08-17-QUERY-BUDGET-80-01)
        budget = 80 if key == ("f08-ribbed-bracket", "1.7") else motor["query_budget"]
        assert {k: v for k, v in own.items() if k not in skip} == {
            k: v for k, v in motor.items() if k not in skip
        } | {"query_budget": budget}
        assert own["a_gen_scales"] != motor["a_gen_scales"]
        assert pe.for_version(*key)["design_search"] is not pe._DESIGN_SEARCH


#: Registered by commit R (12 Nov): its own menu-D row (MOTOR_18_REGISTRATION), not Motor 1.5's
MOTOR_18 = ("electric-motor-magnetics", "1.8")


def test_motor_1_8_publishes_its_own_registered_block():
    own = pe.registered_pool(*MOTOR_18)
    assert own is not None and own == pe.MOTOR_18_REGISTRATION
    block = pe.for_version(*MOTOR_18)
    if pe.ranked_by_accuracy(*MOTOR_18):
        assert "design_search" not in block
    else:
        assert block["design_search"] is not pe._DESIGN_SEARCH
    assert set(block) <= pe.ALLOWED_FIELDS
    words = " ".join(_walk(block)).lower()
    for word in WITHHELD:
        assert word not in words, word


def test_every_other_pool_version_still_says_not_yet_registered():
    for key in POOL_KEYS - {MOTOR_15, MOTOR_18} - PROVISIONAL:
        block = pe.for_version(*key)
        assert block["design_search"] is pe._DESIGN_SEARCH
        assert block["design_search"]["search"]["query_budget"] == pe.NOT_REGISTERED
        assert "registered_values" not in [
            line["id"] for line in block["how_you_are_tested"]
        ]


def test_motor_15_s_published_block_names_nothing_the_ruling_withholds():
    block = pe.for_version(*MOTOR_15)
    words = " ".join(_walk(block)).lower()
    for word in WITHHELD:
        assert word not in words, word
    assert set(block) <= pe.ALLOWED_FIELDS
    assert len(json.dumps(block, sort_keys=True)) < 16000


def test_mining_md_carries_motor_15_s_registered_values():
    section = _how_section()
    own = pe.registered_pool(*MOTOR_15)
    assert pe._registered_text(own) in section


def test_f08_17_publishes_its_owner_set_query_budget_of_80():
    """OWNER-F08-17-QUERY-BUDGET-80-01: F08 1.7 asks 80 times per target; the constants file agrees."""
    key = ("f08-ribbed-bracket", "1.7")
    document = json.loads(
        (ROOT / "scripts/validator_host_classes/pool_constants.json").read_bytes()
    )
    row = document["versions"]["f08-ribbed-bracket 1.7"]
    assert pe.registered_pool(*key)["query_budget"] == row["optimizer"]["budget"] == 80
    lines = {
        line["id"]: line["text"] for line in pe.for_version(*key)["how_you_are_tested"]
    }
    assert "The query budget is 80." in lines["inverse_design"]
    assert "80 times" in lines["registered_values"]


def test_motor_1_8_opens_with_its_graph_example_and_no_catalog_one():
    """Miner X-C 12 Nov 17:47: once registered, describe(Motor, 1.8) raised TypeError (no catalog entry carries to
    1.8's TRAIN), so the Control Center could not open it. It opens, and its only example is the graph route's.
    """
    from carbon.challenge_registry import registry

    described = registry.describe(*MOTOR_18)
    assert [e["recipe"]["source"]["kind"] for e in described["examples"]] == ["graph"]
