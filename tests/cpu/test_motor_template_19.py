"""The Motor 1.9 public starter kit, kits/motor-template-1.9.

Like kits/rb-template-2.0: the folder holds exactly its files at their posted sha256, its ``submission/`` re-stages to
the receipted submission 05fffed6, and its recipe binds that submission to Motor 1.9's served construction kit.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from carbon.challenge_kit import physical_material
from carbon.level4 import staging

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "kits" / "motor-template-1.9"
KEY = ("electric-motor-magnetics", "1.9")
SUBMISSION = "sha256:05fffed624e487f1e24978c154c13a6f07e53b6893f0c38a1cc0603bd35a23fa"
#: Every file and its sha256.
FILES = {
    "README.md": "d4baf0d140030c738affce5cdd045e75a2620f461d23ccc99fabb64b587f4861",
    "EXAM_EXPLAINED.md": "90fad4ac64c68b6f9d8c320beb5fe44a7f2cd17319167e0e89ed02977227112b",
    "check_physics_laws.py": "de085b5989cb8d0119e8d855fa1bbfacce30733799d41b79e642825d237f2e17",
    "motor19_hybrid_starter.py": "80b8c5afd4693f6ae2670332e017be6eef51a35c70b8088ea720bdddb185ab4a",
    "recipe.json": "ea134d9c0be685b63d038a2c881a900eee2679d54f491baf5b88dfc3b4d4627a",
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


def test_the_recipe_binds_that_submission_to_motor_19s_served_kit():
    recipe = json.loads((FOLDER / "recipe.json").read_bytes())
    assert recipe["source"]["submission_digest"] == SUBMISSION
    kit = physical_material.construction_kit(*KEY)
    assert (recipe["challenge"]["id"], recipe["challenge"]["version"]) == KEY
    for field in ("train_digest", "interface_digest", "construction_limits_digest"):
        assert recipe["challenge"][field] == kit[field], field
