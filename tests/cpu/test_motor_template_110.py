"""The Motor 1.10 public starter kit, kits/motor-template-1.10.

Like kits/motor-template-1.9: the folder holds exactly its files at their posted sha256, its ``submission/`` re-stages to
the receipted submission 05fffed6, and its recipe binds that submission to Motor 1.10's served construction kit.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from carbon.challenge_kit import physical_material
from carbon.level4 import staging

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "kits" / "motor-template-1.10"
KEY = ("electric-motor-magnetics", "1.10")
SUBMISSION = "sha256:05fffed624e487f1e24978c154c13a6f07e53b6893f0c38a1cc0603bd35a23fa"
#: Every file and its sha256.
FILES = {
    "README.md": "09b5d8531b304b67b224b9c7602af811ca01a3808b9615d68f7ec89e8db50044",
    "EXAM_EXPLAINED.md": "2d90a94f88c1907faa099ed69871e6f46830287620ecc537036965d2a5fcee9a",
    "check_physics_laws.py": "b11e6a21dd83619dd242cab6b98943f176e887c5527c0bc00e434ed97b2e9d5d",
    "motor19_hybrid_starter.py": "dd41b920fac169d294a7fca523d809ae7e6e61294a49838aabb9943915edd68a",
    "recipe.json": "d956ef03fa841765a25f6cf5caccd8938cb76158616bf949fcfaba18f19a19f6",
    "submission/manifest.json": "05fffed624e487f1e24978c154c13a6f07e53b6893f0c38a1cc0603bd35a23fa",
    "submission/66399a3bb770924267acc2313a0e2f63fc959d0af1a3cb10737bea8f0eb43aba.json": (
        "66399a3bb770924267acc2313a0e2f63fc959d0af1a3cb10737bea8f0eb43aba"
    ),
    "submission/9f3a2e6ace749c03b5b428308baef2d22117b3d408ad5708c8bfedf5cc6d295a.json": (
        "9f3a2e6ace749c03b5b428308baef2d22117b3d408ad5708c8bfedf5cc6d295a"
    ),
}


def test_the_folder_holds_exactly_its_files_at_their_posted_shas():
    held = {
        p.relative_to(FOLDER).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in FOLDER.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    }
    assert held == FILES


def test_the_submission_re_stages_to_the_receipted_starter():
    digest, raw_manifest, files = staging.read_directory(str(FOLDER / "submission"))
    assert digest == SUBMISSION
    assert json.loads(raw_manifest)["challenge"] == KEY[0]
    assert len(files) == 2


def test_the_recipe_binds_that_submission_to_motor_110s_served_kit():
    recipe = json.loads((FOLDER / "recipe.json").read_bytes())
    assert recipe["source"]["submission_digest"] == SUBMISSION
    kit = physical_material.construction_kit(*KEY)
    assert (recipe["challenge"]["id"], recipe["challenge"]["version"]) == KEY
    for field in ("train_digest", "interface_digest", "construction_limits_digest"):
        assert recipe["challenge"][field] == kit[field], field
