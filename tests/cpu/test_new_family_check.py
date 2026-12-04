"""`scripts/dev/new_family.py check` over a synthetic family registered by data (case-procs T3, plan 9248).

NOT RUN where it was written: that PC runs no Python (compile-only there). Its first run is the gate's.

The facts are T2's synthetic ones (`test_data_family_pool._pin`) in a temporary root, with the five rows written beside
them as temporary copies of the committed files, each holding only this family's row. The family module is written into
``carbon/scoring`` for the test and removed after it: T2's ``own_file`` is a bare file name there
(`data_family_pool.exam`), so the family import rule (`family_graders._bound`) binds no module kept anywhere else. The
construction kit inside ``public_roles`` is stubbed, as T1's own test does: check (d) asks the roles, not the worker
profile. Synthetic values only.
"""

from __future__ import annotations

import copy
import hashlib
import importlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TERMS = {
    "version": "carbon-submission-terms-v0",
    "sha256": "946244f64b9c8580010595822ad997eb22e7184dd4074dfca808868c30232faa",
}
sys.path.insert(0, str(HERE))

from test_data_family_pool import APPLIED, _pin
from test_family_graders import clean  # noqa: F401  (a fixture)
from test_published_exam_parts import WORDS, _row

from carbon.challenge_kit import data_family_build as dfb
from carbon.challenge_kit import (
    family_registry,
    version_overlay,
    version_registry,
)
from carbon.challenge_registry import (
    exam_build,
    exam_registry,
    pinned_module,
    published_exam,
)
from carbon.challenge_validator import crown_official
from carbon.scoring import family_graders, pool_version

FAMILY, VERSION, KIND = "zz-data-family", "0.1", "zzdatafamily"
KEY = f"{FAMILY} {VERSION}"
NAME = "zz_t3_new_family_pool"
MODULE = f"carbon.scoring.{NAME}"
SCORING = family_graders._HERE
_SPEC = importlib.util.spec_from_file_location(
    "new_family", ROOT / "scripts" / "dev" / "new_family.py"
)
new_family = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(new_family)

#: A family module as a new family writes it: its facts by path and sha256, its gates, one call (T2).
_MODULE_TEXT = """from __future__ import annotations
{extra}
from carbon.scoring import data_family_pool, family_pool

FACTS = {{"path": "{path}", "sha256": "{sha256}"}}


def _gates(_inputs, answer):
    return () if answer["d"] >= 0 else ("d_not_negative",)


EXAM = data_family_pool.exam(FACTS, own_file="{own}", gates=_gates)
GRADER = family_pool.Grader(EXAM)
CHALLENGE, VERSION, KIND = GRADER.CHALLENGE, GRADER.VERSION, GRADER.KIND
VERSIONS, POOL_VERSIONS, FILES = GRADER.VERSIONS, GRADER.POOL_VERSIONS, GRADER.FILES
POOL_GRADED = GRADER.POOL_GRADED
batch, sealed_bank, private_roles = GRADER.batch, GRADER.sealed_bank, GRADER.private_roles
adapter_for_bank, write_sealed_pack = GRADER.adapter_for_bank, GRADER.write_sealed_pack
register_pool = GRADER.register_pool
"""


def _published(root, *, sha256=None):
    """The version's published accuracy-parts file (check l), its parts the constants'."""
    document = {
        "schema": published_exam.PUBLISHED_FILE_SCHEMA,
        "version": KEY,
        "kind": published_exam.ACCURACY_PARTS,
        "parts": dict(WORDS),
        "gates": [
            {
                "id": "d_not_negative",
                "passes_when": "the output d is not negative",
                "value": None,
            }
        ],
        "sections": {
            "minimums": {"A": None, "note": "synthetic"},
            "limits": {
                "inputs": {"length": [0.0, 2.0], "load": [0.0, 2.0], "ei": [3.0, 3.0]},
                "source": "synthetic",
            },
        },
    }
    raw = json.dumps(document).encode()
    path = root / "kits" / "zz" / "published_exam.json"
    path.write_bytes(raw)
    own = hashlib.sha256(raw).hexdigest() if sha256 is None else sha256
    return {"path": "kits/zz/published_exam.json", "sha256": own}


def _write(root, *, applied=APPLIED, extra="", wall=648, published_sha256=None):
    """The facts, the family module and the five rows of one family version under ``root``."""
    pin = _pin(root, applied=applied)
    source = SCORING / f"{NAME}.py"
    source.write_bytes(
        _MODULE_TEXT.format(extra=extra, own=f"{NAME}.py", **pin).encode()
    )
    importlib.invalidate_caches()
    block = {
        "module": MODULE,
        "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
    }
    entry = {
        "challenge_id": FAMILY,
        "version": VERSION,
        "train": "train.npz",
        "allowlist": "v8",
        "step_caps": False,
        "pack_version": "zz-development-1",
        "development_evaluation": None,
        "sealed_evaluation": "zz-data-family-pool-sealed-v1",
        "campaign": None,
        "rebuild_wall_seconds": wall,
    }
    # an accuracy-parts row (the synthetic one of test_published_exam_parts): check l
    # publishes only such a row, and check h reads it as pool_version does
    constants = copy.deepcopy(_row())
    build = {
        "module": exam_build.DATA_MODULE,
        "sha256": pinned_module.file_sha256(exam_build.DATA_MODULE),
        "graph_spec": None,
        "inference_program": None,
        "facts": pin,
    }
    modules = {"sealed_kit": block, "sealed_grader": block}
    row = {"kind": KIND, "opacity": ["case_id"], "baseline": None, "modules": modules}
    documents = {
        "overlay": {"schema": version_overlay.SCHEMA, "versions": {KEY: entry}},
        "family": {"schema": family_registry.SCHEMA, "families": {FAMILY: row}},
        "pool": {"schema": pool_version.SCHEMA, "versions": {KEY: constants}},
        "crown": {
            "schema": crown_official.SCHEMA,
            "versions": {KEY: {"margin": 0.0086}},
        },
        "exam": {
            "schema": exam_registry.SCHEMA,
            "source": "synthetic",
            "exams": {
                KEY: {
                    "build": build,
                    "terms": TERMS,
                    "published": _published(root, sha256=published_sha256),
                    "solver_seconds_per_design": {
                        "value": 100,
                        "source": "synthetic",
                    },
                }
            },
        },
    }
    terms_text = root / "docs" / "terms" / "carbon-submission-terms-v0.md"
    terms_text.parent.mkdir(parents=True, exist_ok=True)
    terms_text.write_bytes(
        (ROOT / "docs" / "terms" / "carbon-submission-terms-v0.md").read_bytes()
    )
    for name, document in documents.items():
        path = root / new_family.ROWS[name]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(document))


@pytest.fixture
def family(clean, monkeypatch, tmp_path):  # noqa: F811
    """Every table a check installs into starts as the code's own and is given back after."""
    monkeypatch.setattr(version_registry, "VERSIONS", dict(version_registry.VERSIONS))
    monkeypatch.setattr(version_overlay, "_INSTALLED", dict(version_overlay._INSTALLED))
    monkeypatch.setattr(exam_registry, "_ROWS", dict(exam_registry._ROWS))
    monkeypatch.setattr(exam_registry, "_REFUSED", dict(exam_registry._REFUSED))
    monkeypatch.setattr(exam_build, "_REFUSED", {})
    monkeypatch.setattr(pool_version, "_BINDINGS", dict(pool_version._BINDINGS))
    monkeypatch.setattr(dfb, "_ROOT", tmp_path)
    monkeypatch.setattr(dfb, "construction_kit", lambda *key: {"kit": 1})
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    # check l re-runs published_exam's registration step under the temporary root
    monkeypatch.setattr(published_exam, "_ROOT", tmp_path)
    monkeypatch.setattr(
        published_exam, "_POOL_CONSTANTS", tmp_path / new_family.ROWS["pool"]
    )
    monkeypatch.setattr(published_exam, "_POOL_VERSIONS", published_exam._POOL_VERSIONS)
    for name in new_family._PUBLISHED_TABLES:
        monkeypatch.setattr(published_exam, name, dict(getattr(published_exam, name)))
    monkeypatch.setattr(
        published_exam, "FROM_REGISTRY", set(published_exam.FROM_REGISTRY)
    )
    dfb._read.cache_clear()
    yield tmp_path
    dfb._read.cache_clear()
    (SCORING / f"{NAME}.py").unlink(missing_ok=True)
    sys.modules.pop(MODULE, None)


def _failed(result) -> set:
    return {name for name, passed in result["checks"].items() if not passed}


def test_a_good_family_passes_every_check(family):
    _write(family)
    result = new_family.check(FAMILY, VERSION, family)
    assert set(result["checks"]) == {name for name, _ in new_family.CHECKS}
    assert result["ok"] and _failed(result) == set(), result["problems"]


def test_public_roles_without_the_objective_fail_d_alone(family, monkeypatch):
    """C4 finding 1. T1 refuses facts without either document (check c), so only the served roles can lack one."""
    _write(family)
    served = dfb.public_roles
    monkeypatch.setattr(
        dfb,
        "public_roles",
        lambda *key: {k: v for k, v in served(*key).items() if k != "design_objective"},
    )
    result = new_family.check(FAMILY, VERSION, family)
    assert _failed(result) == {"d_public_roles"}, result["problems"]


def test_an_applied_pack_dual_score_refuses_fails_e_alone(family):
    """C4 finding 2: T2 checks only the applied pack's keys; `dual_score.register_pack` refuses a weight above 1."""
    _write(family, applied={**APPLIED, "value_weight": 2.0})
    result = new_family.check(FAMILY, VERSION, family)
    assert _failed(result) == {"e_applied_pack"}, result["problems"]


def test_a_family_module_reaching_outside_its_files_fails_f_alone(family):
    """C4 finding 3: the module imports a Carbon module its producer files do not hold."""
    _write(
        family,
        extra="from carbon.challenge_registry import exam_registry  # noqa: F401\n",
    )
    result = new_family.check(FAMILY, VERSION, family)
    assert _failed(result) == {"f_family_module"}, result["problems"]
    assert FAMILY in family_graders.refused()


@pytest.mark.parametrize("wall", [600, 1200])
def test_another_rebuild_wall_fails_j_and_the_build_checks(family, wall):
    """Door-code D2: a new version's wall is None or 648; with D2 in the base, exam_build._check refuses the row too, so
    block raises and the served module (public roles) cannot be read (review-c 9361)."""
    _write(family, wall=wall)
    result = new_family.check(FAMILY, VERSION, family)
    assert _failed(result) == {
        "j_rebuild_wall",
        "g_exam_build",
        "d_public_roles",
    }, result["problems"]


def test_a_published_file_off_its_digest_fails_l_alone(family):
    """C4 run 7 (case-procs 9415): a refused published file leaves the version with
    no registered pool, so the door refuses every official submit."""
    _write(family, published_sha256="0" * 64)
    result = new_family.check(FAMILY, VERSION, family)
    assert _failed(result) == {"l_published"}, result["problems"]
    assert (FAMILY, VERSION) not in published_exam.REFUSED  # put back as it was


def test_a_material_of_another_dtype_fails_m_alone(family):
    """C4 finding 7 (run 8b, release 9577): the pack's material dtype is the facts
    TRAIN dtype, or the case bank and the practice inputs differ."""
    _write(family)
    material = family / "material.json"
    material.write_text(json.dumps({"input_dtype": "<f8"}))
    result = new_family.check(FAMILY, VERSION, family, material=material)
    assert _failed(result) == {"m_dtype"}, result["problems"]
    material.write_text(json.dumps({"input_dtype": "<f4"}))
    result = new_family.check(FAMILY, VERSION, family, material=material)
    assert result["ok"], result["problems"]
