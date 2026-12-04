"""A testnet pack never carries the SEALED decision sets (case-procs 16540, live-ops 16539; owner DECISION-SET-SEALED).

RB 2.0's row registers ``decision.sets_sha256`` (the sealed decision sets, never scored or shown). The public testnet
pack cannot carry them, so on an EXPLICITLY testnet door the testnet-pinned version binds no decision (the custody
builder then asks no ``--decision-dir`` and the grade asks no decision sets); every other door keeps the registered
decision unchanged. Reads the repository's own RB 2.0 row.
"""

from __future__ import annotations

import pytest

from carbon.challenge_kit import standin_rows
from carbon.scoring import pool_version
from carbon.scoring import testnet_fixture_admission as fixture

RB20 = ("f08-ribbed-bracket", "2.0")


def test_on_an_explicitly_testnet_door_the_testnet_pinned_version_binds_no_decision(
    monkeypatch,
):
    monkeypatch.setenv(fixture.NETWORK_ENVIRONMENT, fixture.TESTNET)
    # its one testnet source: the S1 stand-in override row (path A retired), which registers no decision
    assert RB20 in standin_rows.STANDIN_OVERRIDES and RB20 not in fixture.testnet_pins()
    assert pool_version.registered_policies(*RB20).decision is None


@pytest.mark.parametrize("network", [None, "", "finney"])
def test_every_other_door_keeps_the_registered_decision(monkeypatch, network):
    if network is None:
        monkeypatch.delenv(fixture.NETWORK_ENVIRONMENT, raising=False)
    else:
        monkeypatch.setenv(fixture.NETWORK_ENVIRONMENT, network)
    decision = pool_version.registered_policies(*RB20).decision
    assert decision is not None and len(decision["sets_sha256"]) == 64


def _pool_pack():
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "scripts" / "dev" / "sealed_exam"))
    import pool_pack

    return pool_pack


def test_a_testnet_build_needs_no_decision_dir_and_refuses_one(monkeypatch):
    monkeypatch.setenv(fixture.NETWORK_ENVIRONMENT, fixture.TESTNET)
    pool_pack = _pool_pack()
    material = {"marker": True}
    assert pool_pack._with_decision(*RB20, material, None) is material
    with pytest.raises(SystemExit, match="registers no decision"):
        pool_pack._with_decision(*RB20, material, "any-dir")


@pytest.mark.parametrize("network", [None, "finney"])
def test_a_mainnet_build_still_demands_the_sealed_decision_sets(monkeypatch, network):
    if network is None:
        monkeypatch.delenv(fixture.NETWORK_ENVIRONMENT, raising=False)
    else:
        monkeypatch.setenv(fixture.NETWORK_ENVIRONMENT, network)
    with pytest.raises(SystemExit, match="registers a decision: give --decision-dir"):
        _pool_pack()._with_decision(*RB20, {}, None)
    decision = pool_version.registered_policies(*RB20).decision
    assert decision["sets_sha256"].startswith("e62fa1aa")
