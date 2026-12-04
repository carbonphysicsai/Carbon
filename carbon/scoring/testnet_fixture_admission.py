"""TESTNET-ONLY FIXTURE headroom admissions (model-eval, 27 Nov 2026; exam-rb row 12150; door-code plan v1).

The RB 2.0 testnet door grades a batch built from PUBLIC rows only. Its scored cells cannot be the hidden admission's
(those were measured on hidden designs), so the testnet door grades under a FIXTURE admission: every testnet cell
admitted, with SYNTHETIC anchors at the registered thresholds. It is a structural stand-in that lets the door, the
grade and the miner walk run end to end; it measures nothing and is never evidence of headroom.

A headroom admission document carries exactly ``schema``, ``families`` and ``cells`` (the grade's headroom admission
reader), so the testnet-only label cannot live inside it. It lives HERE: `fixtures` names each fixture by its sha256,
and `cells_sha256` decides which admission a grade binds:

- a registered row that names a fixture's sha is a MAINNET row naming a testnet fixture and is refused
  (``testnet_fixture_admission_on_a_mainnet_row``): no committed row may ever bind one;
- a door that is EXPLICITLY testnet (``CARBON_CHAIN_NETWORK=testnet`` set; the unset default does NOT count) grades
  a version that has a fixture under the fixture's sha;
- every other door, version and network binds the registered sha, unchanged.

No value here is the owner's or a scientific one; the anchors are the row's own thresholds and the per-cell n is the
testnet exam's open-set count per class (exam-rb 12150). DEVELOPMENT and testnet only: no qualification, weight or
mainnet authority.
"""

from __future__ import annotations

import hashlib
import os

#: RB 2.0 testnet (exam-rb 12150): the hidden admission REV 2's family -> class map, public names only.
RB20 = ("f08-ribbed-bracket", "2.0")
RB20_FAMILIES = {
    "hard": ["hard_w1", "hard_w3"],
    "limit": ["limit_geometry", "limit_map"],
    "transfer": ["transfer_w1", "transfer_w3"],
}
#: The testnet exam's open-set designs per class (18 targets of 1 design each, 108 main rows; exam-rb 12150).
RB20_N = 18
#: The RB 2.0 row's registered thresholds (pool_constants.json physics h_min, h_lo): the synthetic anchors sit on them.
RB20_ANCHOR_U = 4
RB20_ANCHOR_LO_U = 2.5
#: The chain layer's network environment variable and its testnet row (netuid 567), restated so no chain module is
#: imported or named here.
NETWORK_ENVIRONMENT = "CARBON_CHAIN_NETWORK"
TESTNET = "testnet"
#: The grade's headroom admission schema and its five tests, and its canonical document bytes (compact sorted JSON),
#: restated so this module reads nothing of the grade's scoring modules (a test pins each to the grade's own).
HEADROOM_SCHEMA = "carbon.pool.headroom-admission.v1"
ADMISSION_TESTS = ("H", "C", "O", "R", "V")


def canonical_bytes(document: dict) -> bytes:
    import json

    return json.dumps(
        document, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


class FixtureAdmissionRefused(ValueError):
    """A registered row names a testnet fixture admission (Carbon's registration fault, never a candidate's)."""


def rb20_document() -> dict:
    """The RB 2.0 testnet FIXTURE admission: every (family, class, graded output) cell admitted, all five tests PASS,
    anchors at the row's thresholds, n the testnet open-set count."""
    from carbon.challenge_kit import f08_v2_train

    cells = [
        {
            "family": family,
            "class": name,
            "output": output,
            "anchor_u": RB20_ANCHOR_U,
            "anchor_lo_u": RB20_ANCHOR_LO_U,
            "n": RB20_N,
            "tests": dict.fromkeys(ADMISSION_TESTS, "PASS"),
        }
        for family, classes in sorted(RB20_FAMILIES.items())
        for name in classes
        for output in f08_v2_train.GRADED_OUTPUTS
    ]
    return {
        "schema": HEADROOM_SCHEMA,
        "families": {
            family: list(classes) for family, classes in RB20_FAMILIES.items()
        },
        "cells": cells,
    }


def document_sha256(document: dict) -> str:
    """The sha256 a grade binds for an admission document (its canonical bytes, as the grade computes them)."""
    return hashlib.sha256(canonical_bytes(document)).hexdigest()


def fixtures() -> dict:
    """``{(challenge id, version): fixture sha256}`` of every testnet-only fixture admission: none since RB 2.0's
    testnet door reads its S1 stand-in override row (`RETIRED`)."""
    return {}


def retired_rb20_pins() -> dict:
    """RB 2.0's RETIRED path A testnet pins (1 Dec 2026, v2 ruling on registry-a 17629 condition (5): one testnet
    source per version; its testnet door now reads its S1 stand-in override row, `standin_rows.STANDIN_OVERRIDES`).
    Kept as history and so a registered row naming any of them is still refused (door-code override condition (2)).
    """
    pins = {"cells_sha256": document_sha256(rb20_document()), **RB20_TESTNET_PINS}
    pins["in_range_cases_sha256"] = RB20_TESTNET_IN_RANGE_SHA256
    return pins


def retired() -> frozenset:
    """Every retired testnet pin sha: refused on any registered row, on every network."""
    return frozenset(retired_rb20_pins().values())


def explicit_testnet() -> bool:
    """True only on a door bound EXPLICITLY to testnet: ``CARBON_CHAIN_NETWORK`` is exactly ``testnet`` (the chain row
    of netuid 567 in the chain layer's network table). Unset, empty, ``finney`` or ``localnet`` is not, though the chain
    module defaults an unset value to testnet: grading never trusts that default. Read from the environment only, so this
    scoring module imports nothing of the chain layer."""
    return os.environ.get(NETWORK_ENVIRONMENT) == TESTNET


def cells_sha256(challenge_id: str, version: str, registered: str) -> str:
    """The admission sha a grade of the version binds: the registered one, or on an explicitly testnet door the
    version's fixture; a registered row naming a fixture refuses."""
    known = fixtures()
    if registered in known.values() or registered in retired():
        raise FixtureAdmissionRefused("testnet_fixture_admission_on_a_mainnet_row")
    key = (challenge_id, version)
    if key in known and explicit_testnet():
        return known[key]
    return registered


#: The testnet pack's OTHER pinned material, by the registered field it replaces (exam-rb, 27 Nov 2026 18:1xZ; review-c
#: 12294, door-code T2b): the public testnet coverage plan document (`pool_grader.coverage_plan` sha), its SUMS text, and
#: `pool_version.confirmation_sets_sha256` of the testnet confirmation sets (1 group, 24 rows of hard_w1, hard_w3,
#: transfer_w1, transfer_w3: the hidden row's classes, unchanged). Public files only; no hidden value. The confirmation
#: sets are the STAND-IN rebuild (exam-rb 12378, v2 12375 and 12380: every pool-source u = 1.0, never the U of record);
#: the first build's 7983ecd0 carried the private U and is never pinned.
RB20_TESTNET_PINS = {
    "coverage_plan_sha256": (
        "141a59092ac1ca8ebd8ee65d38314397901999e632441b98a0fdea4977e3ae1b"
    ),
    "coverage_plan_sums_sha256": (
        "f83470d3721744f9d726f2a1578d1949a4b0539bb62d84b8bd68723dc624a2ee"
    ),
    "confirmation_sets_sha256": (
        "ebe3d9db006abca9f1884242b267e2957913b97a1ed714f0f1e0c99fc8417833"
    ),
}
#: Every registered pin field a testnet pin set may replace.
PIN_FIELDS = (
    "cells_sha256",
    "coverage_plan_sha256",
    "coverage_plan_sums_sha256",
    "confirmation_sets_sha256",
    "in_range_cases_sha256",
)
#: The testnet pack's PUBLIC in-range case set (model-eval YES, testnet only, 27 Nov 2026 18:4xZ, on door-code T5a: 24
#: kit-range public rows from exam-rb, disjoint from the 168 fill rows): its `in_range_cases` sha256, or None until
#: exam-rb measures it (then no in-range set is added and the testnet grade refuses as before, fail closed). Every RB
#: class is extended, so without it the registered accuracy gate has no case (``accuracy_gate_without_in_range_cases``).
#: The STAND-IN rebuild's doc (exam-rb 12378: same 24 public rows, file f4842953; v2 12380), never the first build's
#: c5635117 (it carried the private U).
RB20_TESTNET_IN_RANGE_SHA256 = (
    "e842756a1d1a5ab02a84719803adb64819289fbfee34f9c5c3f188b612a07d01"
)
#: The pins a testnet pin set ADDS even where the row registers none (model-eval's one exception: mainnet RB keeps its
#: hidden in-range set, registered by row; until then the testnet door supplies the public one).
ADDED_FIELDS = ("in_range_cases_sha256",)


def testnet_pins() -> dict:
    """``{(challenge id, version): {field: sha256}}``: each version's testnet pack pins, its fixture admission included
    (a pin still None is left out). None since RB 2.0's path A pins retired (`retired_rb20_pins`): a version with a real
    row and a testnet stand-in exam now has a testnet override row instead (`standin_rows.STANDIN_OVERRIDES`).
    """
    return {}


def bound_pins(challenge_id: str, version: str, registered: dict) -> dict:
    """The pins a grade binds, from the registered ones (``{field: sha256 or None}``, `PIN_FIELDS` only): a registered
    pin equal to ANY testnet pin refuses (``testnet_fixture_admission_on_a_mainnet_row``: no committed row may bind
    testnet material); on an EXPLICITLY testnet door a version with a testnet pin set binds its testnet pin for every
    field the row registers (a field the row leaves None stays None), and ALSO each `ADDED_FIELDS` pin it holds (the
    public in-range set, model-eval's testnet-only exception); everywhere else the registered pins, unchanged.
    """
    every = {sha for pins in testnet_pins().values() for sha in pins.values()}
    every |= retired()
    if any(value in every for value in registered.values() if value is not None):
        raise FixtureAdmissionRefused("testnet_fixture_admission_on_a_mainnet_row")
    pins = testnet_pins().get((challenge_id, version))
    if pins is None or not explicit_testnet():
        return dict(registered)
    return {
        field: (
            pins[field]
            if field in pins and (value is not None or field in ADDED_FIELDS)
            else value
        )
        for field, value in registered.items()
    }
