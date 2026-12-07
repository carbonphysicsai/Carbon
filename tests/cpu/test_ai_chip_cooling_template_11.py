"""The ai-chip-cooling 1.1 public starter kit, kits/ai-chip-cooling-template-1.1 (the physics starter: the 1D network
with 5 trainable scale factors, 256 steps, learning rate 0.01, weight decay 0, train fraction 0.973).

Like kits/ai-chip-cooling-template-1.0: the folder holds exactly its files, each at its pinned sha256, its
``submission/`` re-stages to the built submission 47ed76e9 (the registered 1.1 starter, the same bytes the 1.1 quality
test grades), and its recipe binds that submission to ai-chip-cooling 1.1's served construction kit. The submission
manifest names no version, so the 1.1 starter submission is the same bytes built at either version; only the recipe's
challenge block is 1.1's.

The served-kit binding is checked only in a process started with CARBON_CHAIN_NETWORK=testnet or finney (the readers
that serve ai-chip-cooling 1.1); the file pins and the re-staging are checked in every process.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

from carbon.level4 import staging

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "kits" / "ai-chip-cooling-template-1.1"
KEY = ("ai-chip-cooling", "1.1")
SUBMISSION = "sha256:47ed76e92ad3db71892c62d0ed0194d189d6d78609875fda7a95ae66779d43a6"
#: Every file and its sha256.
FILES = {
    "EXAM_EXPLAINED.md": "4e45d97645f84418fa85a2f011b7b901cc9c9f9db8371aeac724f8fb050c1b44",
    "README.md": "0de60f6630af736d73c76bcc648ad32b311b9019f4a99a23628884119dd54c42",
    "cooling_1d_baseline.py": "7af1b05488174b3f2aa3162256cc1923fc192943e80a677a4a66b1e7633c4877",
    "cooling_hybrid_starter.py": "837bac2c88e0132aae939f420bda31b0a22559c73d643872993f2d9a2d3a6788",
    "cooling_physics_starter.py": "f7d6e9f899df18192463eb1ca33f24a8b27bb1d15f33c1b2ae288609ab28538a",
    "recipe.json": "390bf1f617f3a645ef396ed8e3cc00de133cea02cd450ea9ac0fc3cf7c19b646",
    "submission/0c93c3f689681d664a6c450d339fd8a966b36642bbde26d20feb090b0971b159.json": (
        "0c93c3f689681d664a6c450d339fd8a966b36642bbde26d20feb090b0971b159"
    ),
    "submission/e87865dc585bca6cb6432d05cfdcdddbd59c5c7e20a133cfb266f8f1212cfa27.json": (
        "e87865dc585bca6cb6432d05cfdcdddbd59c5c7e20a133cfb266f8f1212cfa27"
    ),
    "submission/manifest.json": "47ed76e92ad3db71892c62d0ed0194d189d6d78609875fda7a95ae66779d43a6",
}
#: The 1.0 starter submissions; the 1.1 folder ships the physics starter instead.
NOT_THIS_VERSION = ("3e4211eb", "766a3a96")
TRAIN_FRACTION = 0.973
TRAINING = {
    "batch_size": 8,
    "clip_norm": 1.0,
    "learning_rate": 0.01,
    "learning_rate_curve": "cosine",
    "min_learning_rate_ratio": 0.0,
    "optimizer_family": "adamw",
    "steps": 256,
    "weight_decay": 0.0,
}


def test_the_folder_holds_exactly_its_files_at_their_pinned_shas():
    found = {
        p.relative_to(FOLDER).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(FOLDER.rglob("*"))
        if p.is_file()
    }
    assert found == FILES


def test_no_miner_file_names_the_internal_exam_word():
    for p in FOLDER.rglob("*"):
        if p.is_file():
            assert "joint" not in p.name.lower()
            if p.suffix in (".py", ".md"):
                assert "joint" not in p.read_text(encoding="utf-8").lower(), p.name


def test_the_submission_re_stages_to_the_built_physics_starter():
    digest, raw_manifest, files = staging.read_directory(str(FOLDER / "submission"))
    assert digest == SUBMISSION
    assert not any(digest[len("sha256:") :].startswith(w) for w in NOT_THIS_VERSION)
    assert json.loads(raw_manifest)["challenge"] == KEY[0]
    assert len(files) == 2


def test_the_recipe_holds_that_submission_and_its_registered_training():
    recipe = json.loads((FOLDER / "recipe.json").read_bytes())
    assert recipe["source"]["submission_digest"] == SUBMISSION
    assert (recipe["challenge"]["id"], recipe["challenge"]["version"]) == KEY
    assert recipe["procedure"]["configuration"]["training"] == TRAINING
    # a self-trust recipe must hold TRAIN rows out: 0.973 picks 36 of the 37 rows
    assert recipe["procedure"]["train_use"]["train_fraction"] == TRAIN_FRACTION


@pytest.mark.skipif(
    os.environ.get("CARBON_CHAIN_NETWORK") not in ("testnet", "finney"),
    reason="ai-chip-cooling 1.1 is served on the testnet and finney readers; those runs check the served kit",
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
