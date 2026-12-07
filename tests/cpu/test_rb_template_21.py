"""The RB 2.1 public starter kit, kits/rb-template-2.1 (hybrid starter v5: decode with the all-TRAIN mean and spread,
float32, the straight-through band hold; the starter model-eval's zero panel holds as shipped and at step 0).

Like kits/rb-template-2.0: the folder holds exactly its files at their pinned sha256, its ``submission/`` re-stages to
the starter's submission, and its recipe binds that submission to RB 2.1's served construction kit.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from carbon.challenge_kit import physical_material
from carbon.level4 import staging

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "kits" / "rb-template-2.1"
KEY = ("f08-ribbed-bracket", "2.1")
SUBMISSION = "sha256:782b938325157718a6cc1bc1637d718c8778098a563d22d12ff2a6f3df209b8e"
RECIPE = "809d736b3c11692035fade4e1dc627a981e7fe5e173146e5c524248eab597a10"
#: Every file and its sha256.
FILES = {
    "EXAM_EXPLAINED.md": "fbb34b2f7e510d670947e642ea6ce74efcdcd9134653ca921de15d7797625f7f",
    "README.md": "33dbb1e83d025a755aab85bb233330aabbd9d6a317460f3607a794881a612f82",
    "rb20_beam_baseline.py": "8a29bf54c7f6b2c0052a5d203f931337c5725e8754b490e17e90ffbccb5083b8",
    "rb20_hybrid_starter.py": "23d68c1d2609d6b9fb7c4cd12393127ddcfc145efb69d82b3d8c31f5ae9e62c8",
    "recipe.json": "809d736b3c11692035fade4e1dc627a981e7fe5e173146e5c524248eab597a10",
    "submission/318255bc8f7ef5adc6c6d4be66f7eecf61df9def9cd01f98bdf0a93a96443a81.json": (
        "318255bc8f7ef5adc6c6d4be66f7eecf61df9def9cd01f98bdf0a93a96443a81"
    ),
    "submission/8e84eaf7cdae44a17512e10f3de922ad1b0a6f515cc18f9b7dc591fca2106370.json": (
        "8e84eaf7cdae44a17512e10f3de922ad1b0a6f515cc18f9b7dc591fca2106370"
    ),
    "submission/manifest.json": "782b938325157718a6cc1bc1637d718c8778098a563d22d12ff2a6f3df209b8e",
}


def test_the_folder_holds_exactly_its_files_at_their_pinned_shas():
    held = {
        p.relative_to(FOLDER).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in FOLDER.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    }
    assert held == FILES
    assert FILES["recipe.json"] == RECIPE


def test_the_submission_re_stages_to_the_starter():
    digest, raw_manifest, files = staging.read_directory(str(FOLDER / "submission"))
    assert digest == SUBMISSION
    assert json.loads(raw_manifest)["challenge"] == KEY[0]
    assert len(files) == len(FILES) - 6


def test_the_recipe_binds_that_submission_to_rb_21s_served_kit():
    recipe = json.loads((FOLDER / "recipe.json").read_bytes())
    assert recipe["source"]["submission_digest"] == SUBMISSION
    kit = physical_material.construction_kit(*KEY)
    assert (recipe["challenge"]["id"], recipe["challenge"]["version"]) == KEY
    for field in ("train_digest", "interface_digest", "construction_limits_digest"):
        assert recipe["challenge"][field] == kit[field], field
