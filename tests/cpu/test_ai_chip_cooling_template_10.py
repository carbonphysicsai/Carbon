"""The ai-chip-cooling 1.0 public starter kit, kits/ai-chip-cooling-template-1.0 (model-speed joint starter v2:
train_fraction 0.973, the learned correction off; Lead 17024 / 17026, pick 17117; public only at the joint open).

Like kits/rb-template-2.0: the folder holds exactly its files, each at the sha256 model-speed posted, its
``submission/`` re-stages to the built submission 3e4211eb (custody-ops 17133, every build bar PASS, bind_recipe
admitted), and its recipe binds that submission to ai-chip-cooling 1.0's served construction kit. The v1 kit
(train_fraction 0.8, submission 766a3a96) missed the in-range accuracy gate on the testnet stand-in (model-speed
17013, 17023) and is not shipped.

The served-kit binding is checked only in a process started with CARBON_CHAIN_NETWORK=testnet (the testnet door
grades the joint's stand-in override row, tests/cpu/test_ai_chip_cooling_1_0_registration.py); the file pins and the
re-staging are checked in every process.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from carbon.challenge_kit import standin_rows as standin
from carbon.level4 import staging

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "kits" / "ai-chip-cooling-template-1.0"
KEY = ("ai-chip-cooling", "1.0")
SUBMISSION = "sha256:3e4211eb762c0f8f1ddd4d3b68c0b3628b5af592f3734927c63d5e2a40c09bbf"
#: Every file and its sha256, as model-speed's kit file list row names them.
FILES = {
    # the miner guide for this starter (miner-x JOINT README r4, v2 CLEAR 17134, review-c READ OK 17141)
    "README.md": "27741be5f5d427f754772f5b9deb88b2a627c829b38b2589db87d34b559e6a04",
    # the plain exam explainer (Lead row 19830, owner: a page miners use with no questions; exam-joint)
    "EXAM_EXPLAINED.md": "9a00ca968205cc8f0b119c6d2f0f5bf196c00e9bfc3f721e3f9b417c12cee840",
    "cooling_hybrid_starter.py": "837bac2c88e0132aae939f420bda31b0a22559c73d643872993f2d9a2d3a6788",
    "cooling_1d_baseline.py": "7af1b05488174b3f2aa3162256cc1923fc192943e80a677a4a66b1e7633c4877",
    "recipe.json": "c5710dfb8c7da61e55d0d3a06499122d15f36ae6db795a932f62c5e7e836ac46",
    "submission/manifest.json": "3e4211eb762c0f8f1ddd4d3b68c0b3628b5af592f3734927c63d5e2a40c09bbf",
    "submission/28b61c42714c79c719e094af1ab4163cff6a88d35313b60989a3e6b0bcb3f605.json": (
        "28b61c42714c79c719e094af1ab4163cff6a88d35313b60989a3e6b0bcb3f605"
    ),
    "submission/c90135ee0513874ce0731fc43e8600f9e55c1989b84079171afc9adc3e29e5ba.json": (
        "c90135ee0513874ce0731fc43e8600f9e55c1989b84079171afc9adc3e29e5ba"
    ),
}
#: Earlier starter submissions that must never ship (model-speed: 766a3a96, the v1 kit at train_fraction 0.8, missed
#: the in-range accuracy gate on the testnet stand-in).
WITHDRAWN = ("766a3a96",)
TRAIN_FRACTION = 0.973


def test_the_folder_holds_exactly_its_files_at_their_posted_shas():
    held = {
        p.relative_to(FOLDER).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in FOLDER.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    }
    assert held == FILES


def test_the_submission_re_stages_to_the_built_starter_v2():
    digest, raw_manifest, files = staging.read_directory(str(FOLDER / "submission"))
    assert digest == SUBMISSION
    assert not any(digest[len("sha256:") :].startswith(w) for w in WITHDRAWN)
    assert json.loads(raw_manifest)["challenge"] == KEY[0]
    assert len(files) == 2


def test_the_recipe_holds_that_submission_and_a_held_out_row_for_trust():
    recipe = json.loads((FOLDER / "recipe.json").read_bytes())
    assert recipe["source"]["submission_digest"] == SUBMISSION
    assert (recipe["challenge"]["id"], recipe["challenge"]["version"]) == KEY
    # a self-trust recipe must hold TRAIN rows out (bind_recipe refuses 1.0): 0.973 picks 36 of the 37 rows
    assert recipe["procedure"]["train_use"]["train_fraction"] == TRAIN_FRACTION


@pytest.mark.skipif(
    not standin.explicit_testnet(),
    reason="off a testnet door ai-chip-cooling 1.0 is on no reader; the testnet run checks the served kit",
)
def test_the_recipe_binds_that_submission_to_the_served_kit():
    from carbon.challenge_kit import physical_material
    from carbon.development_session.construction_recipe import bind_recipe

    recipe = json.loads((FOLDER / "recipe.json").read_bytes())
    kit = physical_material.construction_kit(*KEY)
    for field in ("train_digest", "interface_digest", "construction_limits_digest"):
        assert recipe["challenge"][field] == kit[field], field
    bind_recipe(
        recipe,
        challenge_id=KEY[0],
        challenge_version=KEY[1],
        train_digest=kit["train_digest"],
        interface_digest=kit["interface_digest"],
        construction_limits_digest=kit["construction_limits_digest"],
    )
