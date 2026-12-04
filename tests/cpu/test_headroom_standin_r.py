"""Stand-in headroom admission R (model-eval 16704 (1), registry-a 16702).

A testnet stand-in admission has no hidden reference to test R against, so its cells read R =
``NOT_APPLIED_TESTNET``, never PASS. `pool_physics_score.headroom_admission` accepts that value ONLY for the listed
stand-in admission of a path C testnet-only version on an EXPLICITLY testnet door, where it counts as admitted for R
alone; the same document refuses on finney, localnet, an unset network, and when it is not the listed one. H, C, O
and V are unchanged. Every class and anchor is a SYNTHETIC fixture.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_pool_headroom import EDGE, PASS, _thresholds, admission_doc, cell

from carbon.challenge_kit import standin_rows
from carbon.scoring import pool_physics_score as pps

STANDIN = {**PASS, "R": standin_rows.R_NOT_APPLIED}
RULE = _thresholds(4.0, 2.5, 1)


def _doc(**tests):
    return admission_doc(
        [
            cell("fixture-F1", EDGE, "f", 8.0, tests={**STANDIN, **tests}),
            cell("fixture-F1", EDGE, "g", 8.0, tests={**STANDIN, "C": "FAIL"}),
        ]
    )


def _sha(document):
    return hashlib.sha256(pps.cell_map_bytes(document)).hexdigest()


def _listed(monkeypatch, document):
    monkeypatch.setattr(
        standin_rows,
        "STANDIN_ROWS",
        {("fixture-challenge", "9.9"): {"physics.cells_sha256": _sha(document)}},
    )


def _network(monkeypatch, value):
    if value is None:
        monkeypatch.delenv(standin_rows.NETWORK_ENVIRONMENT, raising=False)
    else:
        monkeypatch.setenv(standin_rows.NETWORK_ENVIRONMENT, value)


def test_the_listed_standin_admission_on_testnet_admits_with_r_not_applied(
    monkeypatch,
):
    document = _doc()
    _listed(monkeypatch, document)
    _network(monkeypatch, "testnet")
    admission = pps.headroom_admission(document, RULE)
    # R not applied counts as admitted for R alone: the C FAIL cell stays report-only
    assert admission.scored == (("fixture-F1", EDGE, "f"),)
    assert admission.not_admitted == (("fixture-F1", EDGE, "g"),)
    assert admission.sha256 == _sha(document)
    # the thresholds are still re-checked on a stand-in cell
    low = admission_doc([cell("fixture-F1", EDGE, "f", 3.0, tests=STANDIN)])
    _listed(monkeypatch, low)
    with pytest.raises(pps.PhysicsRefused, match="contradicts_the_thresholds"):
        pps.headroom_admission(low, RULE)


@pytest.mark.parametrize("network", ["finney", "localnet", "", None, "Testnet"])
def test_the_same_document_refuses_off_testnet(monkeypatch, network):
    document = _doc()
    _listed(monkeypatch, document)
    _network(monkeypatch, network)
    with pytest.raises(pps.PhysicsRefused, match="cell_malformed"):
        pps.headroom_admission(document, RULE)


def test_an_unlisted_document_refuses_on_testnet(monkeypatch):
    document = _doc()
    _network(monkeypatch, "testnet")
    monkeypatch.setattr(standin_rows, "STANDIN_ROWS", {})
    with pytest.raises(pps.PhysicsRefused, match="cell_malformed"):
        pps.headroom_admission(document, RULE)
    # a listed document's sha on another path, or another document's sha, never stands in
    elsewhere = {"confirmation.sets_sha256": _sha(document)}
    monkeypatch.setattr(
        standin_rows, "STANDIN_ROWS", {("fixture-challenge", "9.9"): elsewhere}
    )
    with pytest.raises(pps.PhysicsRefused, match="cell_malformed"):
        pps.headroom_admission(document, RULE)
    other = json.loads(json.dumps(document))
    other["cells"][0]["anchor_u"] = 9.0
    _listed(monkeypatch, document)
    with pytest.raises(pps.PhysicsRefused, match="cell_malformed"):
        pps.headroom_admission(other, RULE)


@pytest.mark.parametrize("test", ["H", "C", "O", "V"])
def test_only_r_may_read_not_applied(monkeypatch, test):
    document = _doc(**{test: standin_rows.R_NOT_APPLIED})
    _listed(monkeypatch, document)
    _network(monkeypatch, "testnet")
    with pytest.raises(pps.PhysicsRefused, match="cell_malformed"):
        pps.headroom_admission(document, RULE)


def test_a_document_without_the_value_is_read_exactly_as_before(monkeypatch):
    document = json.loads(json.dumps(_doc()))
    for each in document["cells"]:
        each["tests"]["R"] = "PASS"  # no cell carries the stand-in value
    _network(monkeypatch, "finney")
    monkeypatch.setattr(standin_rows, "STANDIN_ROWS", {})
    assert pps.headroom_admission(document, RULE).scored == (("fixture-F1", EDGE, "f"),)
