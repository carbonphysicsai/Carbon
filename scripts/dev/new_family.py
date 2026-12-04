"""One static check of a family registered by data: its five rows, its facts and its family module (case-procs T3).

    python -I -B scripts/dev/new_family.py check --family ID --version V [--repo ROOT]
        [--material SEALED_MATERIAL_JSON]

Static plus import-only: it never builds, solves, grades or touches a network. It reads the rows from their committed
paths under ROOT (`ROWS`), installs them in this process only through each registry's own ``install(path=...)`` and asks
each check of the code that owns it: T1 `data_family_build` reads the facts, `exam_build` the build row,
`dual_score` the applied pack (C4 finding 2), `family_graders` the family module (C4 finding 3), `pool_version` the pool
constants and `crown_official` the margin row. It prints one JSON line
``{ok, checks: {name: true|false}, problems: [...]}`` and exits 0 only when every check passes. It decides nothing:
a pass is no qualification, weight or LIVE authority.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROWS = {
    "overlay": "scripts/validator_host_classes/version_overlay.json",
    "family": "scripts/validator_host_classes/family_registry.json",
    "pool": "scripts/validator_host_classes/pool_constants.json",
    "crown": "scripts/validator_host_classes/crown_official_score.json",
    "exam": "carbon/challenge_registry/exam_registry.json",
}
#: Where each document keeps its rows (a family row is named by the family, every other by "family version").
_TABLE = {
    "overlay": "versions",
    "family": "families",
    "pool": "versions",
    "crown": "versions",
    "exam": "exams",
}
#: The rebuild walls a new version may name (door-code D2): the C-03 default (None) or REBUILD_LIMIT_SECONDS.
WALLS = (None, 648)
ROLES = ("important_limit_definition", "design_objective")
_APPLIED = {
    "schema",
    "scope",
    "challenge",
    "legs",
    "value_weight",
    "combination",
    "decision_policy",
}
_ZERO = "sha256:" + "0" * 64


class _Rows:
    """The five documents of ROOT and the family's row in each (None where it has none)."""

    def __init__(self, root: Path, family: str, version: str, material=None):
        self.root, self.family, self.version = root, family, version
        self.material = None if material is None else Path(material)
        self.rows = {}
        for name, relative in ROWS.items():
            document = json.loads((root / relative).read_bytes())
            key = family if name == "family" else f"{family} {version}"
            self.rows[name] = document[_TABLE[name]].get(key)

    def build(self) -> dict:
        return (self.rows["exam"] or {}).get("build") or {}

    def facts(self) -> dict:
        """The facts file as JSON, read here (not through T1), so a check of its pool block stands alone."""
        return json.loads((self.root / self.build()["facts"]["path"]).read_bytes())


def _install(rows: _Rows) -> None:
    from carbon.challenge_kit import family_registry, version_overlay
    from carbon.challenge_registry import exam_registry

    version_overlay.install(path=rows.root / ROWS["overlay"])
    exam_registry.install(path=rows.root / ROWS["exam"])
    family_registry.install(path=rows.root / ROWS["family"])


def check_rows(rows: _Rows) -> list:
    problems = [f"no {name} row" for name, row in rows.rows.items() if row is None]
    if rows.rows["exam"] is not None and "build" not in rows.rows["exam"]:
        problems.append("the exam_registry row has no build block")
    return problems


def check_build_pin(rows: _Rows) -> list:
    from carbon.challenge_kit import data_family_build
    from carbon.challenge_registry import exam_build

    build = rows.build()
    if build.get("module") != exam_build.DATA_MODULE:
        return [
            f"the build row names {build.get('module')!r}, not {exam_build.DATA_MODULE}"
        ]
    pin = build["facts"]
    raw = (rows.root / pin["path"]).read_bytes()
    problems = (
        []
        if hashlib.sha256(raw).hexdigest() == pin["sha256"]
        else ["the facts file differs from its sha256"]
    )
    if data_family_build._ROOT.resolve() != rows.root.resolve():
        problems.append(
            f"T1 reads facts under {data_family_build._ROOT}, not under ROOT"
        )
    return problems


def check_facts(rows: _Rows) -> list:
    from carbon.challenge_kit import data_family_build

    pin = rows.build()["facts"]
    facts = data_family_build.read_facts(pin)[
        "facts"
    ]  # the public loader (registry-a 9345)
    if (facts["challenge"], facts["version"]) != (rows.family, rows.version):
        return ["the facts name another family or version"]
    return []


def check_public_roles(rows: _Rows) -> list:
    from carbon.challenge_registry import exam_build

    roles = exam_build.module(rows.family, rows.version).public_roles(
        rows.family, rows.version
    )
    problems = []
    for role in ROLES:
        found = json.loads(roles[role]) if role in roles else None
        if type(found) is not dict or not found:
            problems.append(f"the public roles have no {role} (C4 finding 1)")
    return problems


def check_applied_pack(rows: _Rows) -> list:
    from carbon.scoring import dual_score

    pool = rows.facts().get("pool")
    if pool is None:
        if (rows.rows["pool"] or {}).get("pool_only") is True:
            return [
                "pool_constants says pool_only but the facts have no pool block (C4 finding 2)"
            ]
        return []  # no pool-only exam, so no pool pack to declare
    applied = pool.get("applied")
    if type(applied) is not dict or set(applied) != _APPLIED:
        return [
            f"the pool block's applied is not exactly {sorted(_APPLIED)} (C4 finding 2)"
        ]
    body = {
        **applied,
        "hard_gates": ["x"],
        "physics_contract_digest": _ZERO,
        "measurement_contract_digest": _ZERO,
    }
    try:
        dual_score.register_pack(body)
    except dual_score.DualScoreRefused as error:
        return [
            f"dual_score.register_pack refuses the applied pack: {error} (C4 finding 2)"
        ]
    return []


def check_family_module(rows: _Rows) -> list:
    from carbon.challenge_kit import family_registry
    from carbon.scoring import family_graders

    if rows.family in family_registry.refused():
        return [
            f"family_registry refuses the row: {family_registry.refused()[rows.family]}"
        ]
    served = family_graders.install()
    refused = family_graders.refused()
    if rows.family in refused:
        return [
            f"family_graders refuses the family module: {refused[rows.family]} (C4 finding 3)"
        ]
    return [] if rows.family in served else ["family_graders does not serve the family"]


def check_exam_build(rows: _Rows) -> list:
    from carbon.challenge_registry import exam_build

    if exam_build.block(rows.family, rows.version) is None:
        return ["exam_build serves no build row for this version"]
    exam_build.module(rows.family, rows.version)
    return []


def check_pool_constants(rows: _Rows) -> list:
    from carbon.scoring import pool_version

    entry = rows.rows["pool"] or {}
    problems = []
    if "pool" in rows.facts() and entry.get("pool_only") is not True:
        problems.append('a pool-only family needs the literal "pool_only": true')
    if type(entry.get("physics")) is not dict:
        problems.append("the pool_constants row has no physics block")
    try:
        pool_version.registered_policies(
            rows.family, rows.version, path=rows.root / ROWS["pool"]
        )
    except pool_version.PoolConstantsNotRegistered as error:
        problems.append(f"pool_version refuses the row: {error}")
    return problems


def check_crown(rows: _Rows) -> list:
    from carbon.challenge_validator import crown_official

    try:
        found = crown_official.registered(
            rows.family, rows.version, path=rows.root / ROWS["crown"]
        )
    except crown_official.CrownOfficialInvalid as error:
        return [f"crown_official refuses the margin row: {error.code}"]
    return [] if found is not None else ["no crown margin row"]


def check_rebuild_wall(rows: _Rows) -> list:
    # the version's wall is its version_overlay entry's (`version_registry.Version`); the build row carries none
    wall = (rows.rows["overlay"] or {}).get("rebuild_wall_seconds")
    return (
        []
        if wall in WALLS
        else [f"rebuild_wall_seconds {wall!r} is neither None nor 648 (door-code D2)"]
    )


def check_terms(rows: _Rows) -> list:
    """C4 run 6 (release 9343): a version with an exam row is a terms door; its row must name terms the MINER
    CLIENT accepts (carbon-submission-terms-vN), a sha the door pins for that version, and a text in ROOT docs/terms.
    """
    import hashlib

    from carbon.challenge_validator import submission_terms as door
    from carbon.development_session import submission_terms as client

    terms = (rows.rows["exam"] or {}).get("terms")
    if type(terms) is not dict or set(terms) != {"version", "sha256"}:
        return [
            "the exam row has no terms {version, sha256}: a row version is a terms door (refuses all submissions)"
        ]
    problems = []
    if client.VERSION.fullmatch(str(terms["version"])) is None:
        problems.append(
            f"terms version {terms['version']!r} fails the miner client rule carbon-submission-terms-vN"
        )
    if door.PINNED_SHA256.get(terms["version"], terms["sha256"]) != terms["sha256"]:
        problems.append(
            "the terms sha is not the one the door pins for that terms version"
        )
    text = rows.root / "docs" / "terms" / f"{terms['version']}.md"
    if (
        not text.is_file()
        or hashlib.sha256(text.read_bytes()).hexdigest() != terms["sha256"]
    ):
        problems.append(
            f"docs/terms/{terms['version']}.md is missing or not the row sha (the door serves that file)"
        )
    return problems


#: The published_exam tables its registration step writes, one entry per version.
_PUBLISHED_TABLES = ("_BY_VERSION", "_REGISTERED_POOL", "_PART_WORDS", "REFUSED")


def check_published(rows: _Rows) -> list:
    """C4 run 7 (case-procs 9415): a version whose published file is refused has no
    registered pool, so the door refuses every official submit. `published_exam`
    publishes the registry files once, at its import, which may come before
    `_install`: its own step runs again here, and only this version's outcome is
    kept (every other version's entries are put back as they were)."""
    from carbon.challenge_kit import version_registry
    from carbon.challenge_registry import published_exam as pe

    key = (rows.family, rows.version)
    if type((rows.rows["exam"] or {}).get("published")) is not dict:
        return ["the exam row names no published file: no registered pool (C4 run 7)"]
    kept = {name: dict(getattr(pe, name)) for name in _PUBLISHED_TABLES}
    kept_from = set(pe.FROM_REGISTRY)
    for name in _PUBLISHED_TABLES:
        getattr(pe, name).pop(key, None)
    pe.FROM_REGISTRY.discard(key)
    kept_pool_versions = pe._POOL_VERSIONS  # put back in the finally (review-c 9829)
    entry = version_registry.VERSIONS.get(key)
    if entry is not None and "-pool-sealed-" in (entry.sealed_evaluation or ""):
        # the same reading published_exam makes of the overlay at its import
        pe._POOL_VERSIONS = pe._POOL_VERSIONS | {key}
    try:
        pe._add_registered_blocks()
        refused = pe.REFUSED.get(key)
        pool = pe.registered_pool(*key)
    finally:
        # a static check leaves published_exam exactly as it found it, this version
        # included (release g10310: no REFUSED entry may outlive the check)
        for name in _PUBLISHED_TABLES:
            table = getattr(pe, name)
            table.clear()
            table.update(kept[name])
        pe.FROM_REGISTRY.clear()
        pe.FROM_REGISTRY.update(kept_from)
        pe._POOL_VERSIONS = kept_pool_versions
    if refused is not None:
        return [f"published_exam refuses the published file: {refused} (C4 run 7)"]
    if pool is None:
        return ["published_exam registers no pool for this version"]
    return []


def check_dtype(rows: _Rows) -> list:
    """C4 finding 7 (run 8b, release 9577): one input dtype end to end. The facts
    TRAIN dtype is the dtype of the TRAIN and practice inputs, and of the pool
    material's ``input_dtype`` when ``--material`` names one (the pack is built
    with it; without it only the two public files are read)."""
    import numpy as np

    facts = rows.facts()
    named = (facts.get("train") or {}).get("dtype")
    if type(named) is not str:
        return ["the facts train block names no dtype (C4 finding 7)"]
    try:
        dtype = np.dtype(named).str
    except TypeError:
        return [f"the facts train dtype {named!r} is not a dtype (C4 finding 7)"]
    here = rows.root / Path(rows.build()["facts"]["path"]).parent
    problems = []
    for name in ("train", "practice"):
        with np.load(here / facts[name]["path"], allow_pickle=False) as data:
            found = data["inputs"].dtype.str
        if found != dtype:
            problems.append(
                f"the {name} inputs are {found}, not the facts train dtype {dtype}"
                " (C4 finding 7)"
            )
    if rows.material is not None:
        found = json.loads(rows.material.read_bytes()).get("input_dtype")
        try:
            found = np.dtype(found).str  # normal form (review-c 9829)
        except TypeError:
            pass
        if found != dtype:
            problems.append(
                f"the pool material input_dtype {found!r} is not the facts train"
                f" dtype {dtype} (C4 finding 7)"
            )
    return problems


CHECKS = (
    ("a_rows", check_rows),
    ("b_build_pin", check_build_pin),
    ("c_facts", check_facts),
    ("d_public_roles", check_public_roles),
    ("e_applied_pack", check_applied_pack),
    ("f_family_module", check_family_module),
    ("g_exam_build", check_exam_build),
    ("h_pool_constants", check_pool_constants),
    ("i_crown", check_crown),
    ("j_rebuild_wall", check_rebuild_wall),
    ("k_terms", check_terms),
    ("l_published", check_published),
    ("m_dtype", check_dtype),
)


def check(family: str, version: str, root, material=None) -> dict:
    """``{ok, checks, problems}`` of one family version under ``root``. Each check runs alone: an exception is its own
    failure, named, and never stops another check."""
    checks, problems = {}, []
    try:
        rows = _Rows(Path(root), family, version, material)
        _install(rows)
    except Exception as error:  # noqa: BLE001 - unloadable rows fail every check
        problems.append(f"rows: {type(error).__name__}: {error}")
        return {
            "ok": False,
            "checks": {name: False for name, _ in CHECKS},
            "problems": problems,
        }
    for name, function in CHECKS:
        try:
            found = function(rows)
        except Exception as error:  # noqa: BLE001
            found = [f"{type(error).__name__}: {error}"]
        checks[name] = not found
        problems.extend(f"{name}: {problem}" for problem in found)
    return {"ok": all(checks.values()), "checks": checks, "problems": problems}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("check")
    one.add_argument("--family", required=True)
    one.add_argument("--version", required=True)
    one.add_argument("--repo", default=str(Path(__file__).resolve().parents[2]))
    one.add_argument("--material", default=None)
    arguments = parser.parse_args(argv)
    root = Path(arguments.repo).resolve()
    # ROOT's own carbon package is imported, so every registry's default path is ROOT's as well
    sys.path.insert(0, str(root))
    result = check(arguments.family, arguments.version, root, arguments.material)
    print(json.dumps(result, sort_keys=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
