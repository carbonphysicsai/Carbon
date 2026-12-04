"""The RB 2.0 public starter kit, kits/rb-template-2.0 (model-speed starter v3 with the learned correction ON for every
output, picked by model-eval 15506 over the correction-off v3 eb310623; public only at the RB open).

Like kits/cooling-default-1.8-e1: the folder holds exactly its files, each at the sha256 model-speed posted, its
``submission/`` re-stages to the receipted submission 8494fffd, and its recipe binds that submission to RB 2.0's served
construction kit. The earlier starters ab6cb65c (failed g3 on the walk), 2bc25daa, eb310623 (correction off, failed the
in-range gate) and 835f789e (correction on without the patch band, failed g5) are not shipped.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from carbon.challenge_kit import physical_material
from carbon.level4 import staging

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "kits" / "rb-template-2.0"
KEY = ("f08-ribbed-bracket", "2.0")
SUBMISSION = "sha256:8494fffdcf2a8c6d933c703667181a84e4e73916d8d4440b9d58fa8be3ed031e"
#: Every file and its sha256, as model-speed's file list row names them.
FILES = {
    # the miner guide for this starter (miner-x RB GUIDE FINAL for the ON v3b starter, row 15775)
    "README.md": "42a78eeb51c902d3a67e28b3ef81a7888a32815cd365a593c44a72cc3c96acdd",
    "EXAM_EXPLAINED.md": "49423d57fed9ad8f21a0c97539f549b324facccc5188f7780df75cb4e6607809",
    "rb20_hybrid_starter.py": "e4b3157e8b65e750447a446a3487469785ac3d980094f7fd45e6128766319af6",
    "rb20_beam_baseline.py": "8a29bf54c7f6b2c0052a5d203f931337c5725e8754b490e17e90ffbccb5083b8",
    "recipe.json": "6df7dfee1f3dbdb17d5ab031152a182637e978d985b2303b7bd797c5e07881fe",
    "submission/manifest.json": "8494fffdcf2a8c6d933c703667181a84e4e73916d8d4440b9d58fa8be3ed031e",
    "submission/8e84eaf7cdae44a17512e10f3de922ad1b0a6f515cc18f9b7dc591fca2106370.json": (
        "8e84eaf7cdae44a17512e10f3de922ad1b0a6f515cc18f9b7dc591fca2106370"
    ),
    "submission/b78d15b54b109324c356a6486c2de0d8ec8440d7d2225b546f0153315930658e.json": (
        "b78d15b54b109324c356a6486c2de0d8ec8440d7d2225b546f0153315930658e"
    ),
}
#: Earlier starters that must never ship (model-speed: ab6cb65c failed g3 on walk 1; eb310623, the correction-off
#: v3, failed the mainnet in-range gate, and 835f789e, correction on without the patch band, failed g5).
WITHDRAWN = ("ab6cb65c", "2bc25daa", "eb310623", "835f789e")


def test_the_folder_holds_exactly_its_files_at_their_posted_shas():
    held = {
        p.relative_to(FOLDER).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in FOLDER.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    }
    assert held == FILES


def test_the_submission_re_stages_to_the_receipted_starter_v3():
    digest, raw_manifest, files = staging.read_directory(str(FOLDER / "submission"))
    assert digest == SUBMISSION
    assert not any(digest[len("sha256:") :].startswith(w) for w in WITHDRAWN)
    assert json.loads(raw_manifest)["challenge"] == KEY[0]
    assert len(files) == 2


def test_the_recipe_binds_that_submission_to_rb_20s_served_kit():
    recipe = json.loads((FOLDER / "recipe.json").read_bytes())
    assert recipe["source"]["submission_digest"] == SUBMISSION
    kit = physical_material.construction_kit(*KEY)
    assert (recipe["challenge"]["id"], recipe["challenge"]["version"]) == KEY
    for field in ("train_digest", "interface_digest", "construction_limits_digest"):
        assert recipe["challenge"][field] == kit[field], field
