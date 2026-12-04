"""Testnet stand-in pool rows: the one way every reader takes ``pool_constants.json`` (path C).

Lives outside `carbon.scoring` so the published data module can read the file through it without importing any exam
code (`test_published_exam_pool`). Standard library only.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

#: The chain layer's network environment variable and its testnet row (netuid 567), restated (as
#: `testnet_fixture_admission` does) so no chain module is imported or named here.
NETWORK_ENVIRONMENT = "CARBON_CHAIN_NETWORK"
TESTNET = "testnet"


class StandinRowRefused(ValueError):
    """A stand-in mark and its listed shas disagree (Carbon's registration fault, never a candidate's)."""


def explicit_testnet() -> bool:
    """True only when ``CARBON_CHAIN_NETWORK`` is exactly ``testnet`` (unset, empty or any other network is not)."""
    return os.environ.get(NETWORK_ENVIRONMENT) == TESTNET


#: TESTNET STAND-IN POOL ROWS (path C: v2 16395, joint 14738 (4); door-code 16396). A committed pool_constants row may
#: carry STAND-IN shas (documents built from PUBLIC rows only, labelled) so a new version's testnet 567 door can grade
#: before its hidden truths exist. Such a row carries `STANDIN_MARK` = `STANDIN_LABEL`, and its version is listed in
#: `STANDIN_ROWS` with exactly the stand-in shas it carries: the mark and the shas change together (a marked row whose
#: shas differ, a listed version without the mark, or a listed stand-in sha on any unmarked row refuses). Every reader
#: of the file goes through `constants_document`: off an EXPLICITLY testnet door the row is absent (the version is not
#: registered there: no door on any other or an unset network lists, describes or grades it); on one, it is the row
#: without its mark. A fit-breaker lock passing on stand-in shas is never mainnet readiness: the registration head
#: replaces them with the real ones and drops the mark.
STANDIN_MARK = "testnet_standin"
STANDIN_LABEL = (
    "TESTNET STAND-IN, REPORT ONLY, NOT THE EXAM: built from public rows for the "
    "testnet 567 door; every reader outside an explicitly testnet door refuses this row"
)
#: ``{(challenge id, version): {dotted row path: sha256}}`` of every stand-in row. Empty: ai-chip-cooling 1.0 (registry-a
#: 2 Dec 2026) and electric-motor-magnetics 1.9 (registry-a 3 Dec 2026) left this listing at their real registration
#: heads; each stand-in row is now a `STANDIN_OVERRIDES` row.
STANDIN_ROWS: dict = {}
_HEX64 = re.compile(r"[0-9a-f]{64}")


def _at(row, dotted):
    value = row
    for part in dotted.split("."):
        value = value.get(part) if type(value) is dict else None
    return value


def _hex_leaves(value, found):
    if type(value) is dict:
        for item in value.values():
            _hex_leaves(item, found)
    elif type(value) is list:
        for item in value:
            _hex_leaves(item, found)
    elif type(value) is str and _HEX64.fullmatch(value):
        found.add(value)
    return found


def standin_row(key, row) -> bool:
    """Whether the pool row ``key`` (``"<id> <version>"``) is a testnet stand-in row; refuses a broken mark/sha pair."""
    name = tuple(key.split(" ", 1)) if type(key) is str else None
    listed = STANDIN_ROWS.get(name)
    marked = type(row) is dict and STANDIN_MARK in row
    if not marked:
        if listed is not None:
            raise StandinRowRefused("testnet_standin_row_unmarked")
        # a stand-in or testnet override sha never sits on a real row, on ANY network (door-code, override (2))
        every = {
            sha
            for shas in (*STANDIN_ROWS.values(), *STANDIN_OVERRIDES.values())
            for sha in shas.values()
        }
        if _hex_leaves(row, set()) & every:
            raise StandinRowRefused("testnet_standin_sha_on_an_unmarked_row")
        return False
    if row[STANDIN_MARK] != STANDIN_LABEL or not listed:
        raise StandinRowRefused("testnet_standin_mark_without_its_listing")
    if any(_at(row, path) != sha for path, sha in listed.items()):
        raise StandinRowRefused("testnet_standin_shas_differ_from_the_listing")
    return True


#: A stand-in headroom admission's R verdict (model-eval 16704 (1)): the R test is not applied on the testnet stand-in
#: (there is no hidden reference to test against), never written PASS. `testnet_standin_cells` says where it is read.
R_NOT_APPLIED = "NOT_APPLIED_TESTNET"


def testnet_standin_cells(cells_sha256) -> bool:
    """Whether a headroom admission whose canonical sha is ``cells_sha256`` may carry `R_NOT_APPLIED`: only on an
    EXPLICITLY testnet door and only for the ``physics.cells_sha256`` a listed stand-in row carries (path C, a
    testnet-only version). Anywhere else (any other network or an unset one, any unlisted document) it may not.
    """
    return explicit_testnet() and any(
        shas.get("physics.cells_sha256") == cells_sha256
        for shas in (*STANDIN_ROWS.values(), *STANDIN_OVERRIDES.values())
    )


def constants_versions(document):
    """``document`` (a parsed pool_constants file) with each stand-in row dropped off an explicitly testnet door and
    stripped of its mark on one; any other document is returned as it is (its own reader refuses it).
    """
    if type(document) is not dict or type(document.get("versions")) is not dict:
        return document
    testnet = explicit_testnet()
    kept = {}
    for key, row in document["versions"].items():
        if standin_row(key, row):
            if not testnet:
                continue
            row = {k: v for k, v in row.items() if k != STANDIN_MARK}
        kept[key] = row
    return {**document, "versions": kept}


def constants_document(path):
    """The pool_constants file at ``path``, read once, through `constants_versions`: every reader's one way in. On an
    explicitly testnet door a version's testnet override row (`OVERRIDES_FILE` beside it) replaces its real row.
    """
    document = constants_versions(json.loads(Path(path).read_bytes()))
    if not explicit_testnet():
        # off testnet the override file is never read: every real row reads exactly as written
        return document
    overrides = Path(path).with_name(OVERRIDES_FILE)
    if not overrides.exists():
        return document
    return with_overrides(document, json.loads(overrides.read_bytes()))


#: TESTNET OVERRIDE ROWS (v2 ruling on registry-a 17629, Lead 17567 / model-eval 17628): a version with a REAL
#: (mainnet) pool row whose testnet 567 door grades a STAND-IN exam (RB 2.0's S1 stand-in). Its override row lives in
#: its own file beside pool_constants.json (`OVERRIDES_FILE`, never a duplicate key in the real file), carries
#: `STANDIN_MARK` = `STANDIN_LABEL`, and is listed in `STANDIN_OVERRIDES` with exactly the stand-in shas it carries;
#: on an explicitly testnet door it REPLACES the real row (read without its mark), and off testnet the file is never
#: read, so the real row is byte-identical on every other network. Unlike `STANDIN_ROWS` it never makes a version
#: absent (`absent`): the real row keeps the version registered everywhere. The override's shas are public stand-in
#: documents and never one the real file names. One testnet source per version: a version is never in both listings.
OVERRIDES_FILE = "pool_constants_testnet_overrides.json"
OVERRIDES_SCHEMA = "carbon.pool-constants.testnet-overrides.v1"
#: ``{(challenge id, version): {dotted row path: sha256}}`` of every testnet override row.
#: RB 2.0 (f08-ribbed-bracket 2.0): exam-rb's S1 stand-in documents from public rows (S1_STANDIN_FACTS_RB dd51e4a6,
#: row 17633; model-eval 16865, 16891), every 64-hex sha its override row carries. ai-chip-cooling 1.0: exam-joint's S1
#: stand-in documents from public rows (S1_STANDIN_FACTS7 487f3a9c, custody-ops 16917; repinned 0635664a, exam-joint
#: 18417), the stand-in row moved unchanged from `STANDIN_ROWS` by the joint's real registration head (registry-a,
#: 2 Dec 2026), with its IN-SAMPLE stand-in confirmation sets and in-range cases. electric-motor-magnetics 1.9:
#: exam-motor's S1 stand-in documents from public TRAIN rows (S1_STANDIN_FACTS 6657ec34, custody-ops 16720; model-eval
#: S5 16064, 16682), moved the same way by its real registration head (registry-a, 3 Dec 2026).
STANDIN_OVERRIDES: dict = {
    ("f08-ribbed-bracket", "2.0"): {
        "optimizer.coverage_plan_sha256": "d0713592f8473c25758a9f906ba32d2bf3f7b51cfc03137db168f16d8612ca0a",
        "optimizer.coverage_plan_sums_sha256": "1e632349ec86d8db62cd8c5563b0cd280bd37e16a64dfc7150c2b9978249eadc",
        "physics.cells_sha256": "54691e52b7d23f8bdb6ec4f3fc277d315503fcfd8f5ef24516d21243e6a13161",
        "physics.in_range_cases_sha256": "aa164d07afc61837f331532adc564114720e1fd4ebb9fb1764e02b8b87f2184c",
        "confirmation.sets_sha256": "e700dd6ce566f453ef63c3cc59e8cfb80dfc62aa4df0c766659b05431f1e0de3",
    },
    ("ai-chip-cooling", "1.0"): {
        "optimizer.coverage_plan_sha256": "c4a326b76645abdb1c12921823e5fc08f9162615096fb38863bc3f909fb331f9",
        "optimizer.coverage_plan_sums_sha256": "4e5443344696f568abf7b2a44844571dc230660646bae4281c19414ac941a8ba",
        "physics.cells_sha256": "5ca10e1b3f5555f8c78b8057ae47d23a421733f52c355c96251dfe60a5807f95",
        "physics.in_range_cases_sha256": "40132865909ee770d9ae79f9ca78c4f6114fe63d46fcc86f658219490f2ef43a",
        "fit_breaker.separation_read_sha256": "7ecd65b6099ec85f67f372390d07d1be116bb3d0250bb7ee3656c5e96ea2e541",
        "confirmation.sets_sha256": "5edc0d9c429df8a9a8b45e11783d4673015dcdc09ab98b8b73984df681fdd821",
    },
    ("electric-motor-magnetics", "1.9"): {
        "optimizer.coverage_plan_sha256": "84ac6af7cf7b0f4328cfb87055890d2a72c5d7b64768ea9cf076837606360529",
        "optimizer.coverage_plan_sums_sha256": "7c91087f3f3ef1339f8c58502c7732076fb129eaa26bc66df97b2212b8636bb2",
        "physics.cells_sha256": "d10038144e2c5b1a1f20b5a848a5704d23e5297c0809db767df21df6c2765898",
        "physics.in_range_cases_sha256": "e241d9aaa38d6210863012cad3978863922cd8cd99105df4bfdb8f2b4ebf6e0f",
        "fit_breaker.separation_read_sha256": "d94752145b4016cf5a9fa9b8f6736e3d5a11fbf32b2e28dce1c4b9adcf4135fd",
        "confirmation.sets_sha256": "3842d859bd1cae58c098fced325a2e31ea7a1a118e0fc72cc5e914bf9822ba17",
    },
}


def with_overrides(document, overrides):
    """``document`` (a parsed pool_constants file, already through `constants_versions`) with each listed override row
    of ``overrides`` (the parsed `OVERRIDES_FILE`) in place of its real row, marks stripped; `StandinRowRefused` when
    the file, a mark, a listing or a sha disagrees."""
    if (
        type(overrides) is not dict
        or overrides.get("schema") != OVERRIDES_SCHEMA
        or type(overrides.get("versions")) is not dict
        or type(document) is not dict
        or type(document.get("versions")) is not dict
    ):
        raise StandinRowRefused("testnet_override_file_malformed")
    rows = overrides["versions"]
    listed = {f"{challenge} {version}" for challenge, version in STANDIN_OVERRIDES}
    if set(rows) != listed:
        raise StandinRowRefused("testnet_override_rows_differ_from_the_listing")
    if set(STANDIN_OVERRIDES) & set(STANDIN_ROWS):
        raise StandinRowRefused("testnet_override_and_standin_row_for_one_version")
    real = document["versions"]
    every = {sha for shas in STANDIN_OVERRIDES.values() for sha in shas.values()}
    if _hex_leaves(real, set()) & every:
        raise StandinRowRefused("testnet_override_sha_on_a_real_row")
    kept = dict(real)
    for key, row in rows.items():
        shas = STANDIN_OVERRIDES[tuple(key.split(" ", 1))]
        if (
            key not in real
            or type(row) is not dict
            or row.get(STANDIN_MARK) != STANDIN_LABEL
            or any(_at(row, dotted) != sha for dotted, sha in shas.items())
            or _hex_leaves(row, set()) != set(shas.values())
        ):
            raise StandinRowRefused("testnet_override_row_refused")
        kept[key] = {k: v for k, v in row.items() if k != STANDIN_MARK}
    return {**document, "versions": kept}


#: STAND-IN-ONLY VERSIONS beyond the pool row (v2 ruling on registry-a 16797, option A): a version listed in
#: `STANDIN_ROWS` is registered for the testnet 567 door alone, so its exam registry row (every miner-facing list,
#: describe and launch reads `exam_entry` rows from it), its subset-repeat overlay declaration and (when every overlay
#: version of its Challenge is listed) its family row are absent off an explicitly testnet door too: no door on any
#: other or an unset network lists, describes, offers or grades it. Its host overlay entry stays: `version_overlay` and
#: `version_registry` are worker-image files, and the entry alone offers nothing (no exam row, no pool row). On a
#: testnet door every row is read as written. The real registration drops the listing, the stand-in shas and the mark
#: in one commit.


def absent(challenge_id, version) -> bool:
    """THE one predicate: whether the version ``challenge_id version`` is absent here (listed and not on testnet)."""
    return (challenge_id, version) in STANDIN_ROWS and not explicit_testnet()


def family_absent(challenge_id, versions) -> bool:
    """Whether the family row of ``challenge_id`` is absent here: off testnet, when ``versions`` (every version of the
    Challenge the host registers) are all `absent` and at least one is listed."""
    versions = tuple(versions)
    return bool(versions) and all(absent(challenge_id, v) for v in versions)


def crown_versions(rows):
    """``rows`` (the ``versions`` of crown_official_score.json) as this door reads them (Lead 16966): a crown row marked
    `STANDIN_MARK` = `STANDIN_LABEL` (a testnet stand-in margin, replaced by the measured one at the real registration)
    is dropped off an explicitly testnet door and read without its mark on one. A marked row must name a version listed
    in `STANDIN_ROWS` or `STANDIN_OVERRIDES` with the exact label, or it refuses (`StandinRowRefused`); an unmarked row
    is read as written.
    """
    if type(rows) is not dict:
        return rows
    testnet = explicit_testnet()
    kept = {}
    for key, row in rows.items():
        if type(row) is dict and STANDIN_MARK in row:
            name = tuple(key.split(" ", 1)) if type(key) is str else None
            # a version registered for real whose crown margin is not yet measured (its testnet stand-in is an override
            # row, `STANDIN_OVERRIDES`) keeps its stand-in crown row the same way: off testnet it has no crown rule
            listed = name in STANDIN_ROWS or name in STANDIN_OVERRIDES
            if row[STANDIN_MARK] != STANDIN_LABEL or not listed:
                raise StandinRowRefused("testnet_standin_crown_row_unlisted")
            if not testnet:
                continue
            row = {k: v for k, v in row.items() if k != STANDIN_MARK}
        kept[key] = row
    return kept
