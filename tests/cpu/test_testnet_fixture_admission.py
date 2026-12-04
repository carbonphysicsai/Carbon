"""The RB 2.0 testnet-only FIXTURE admission (model-eval, 27 Nov 2026; `carbon.scoring.testnet_fixture_admission`).

Claims:
1. The fixture parses as a headroom admission under RB 2.0's registered rule and admits every testnet cell (6 classes x
   22 graded outputs), anchors on the row's own thresholds.
2. No committed registry row names a fixture, and a row that does is refused typed, on any network.
3. Only an EXPLICITLY testnet door binds the fixture; unset (the chain default), empty, finney and localnet bind the
   registered admission, unchanged.

RETIRED 1 Dec 2026 (v2 ruling on registry-a 17629 (5)): RB 2.0's testnet door now reads its S1 stand-in OVERRIDE row
(`standin_rows.STANDIN_OVERRIDES`), so the live path A registry is empty (test_rb567_testnet_override). This file keeps
the path A mechanism tested on RB 2.0's retired pins (`fixture.retired_rb20_pins`), the override file out of the way.
"""

from __future__ import annotations

import json

import pytest

from carbon.challenge_kit import f08_v2_train, standin_rows
from carbon.scoring import pool_physics_score as pps
from carbon.scoring import pool_version
from carbon.scoring import testnet_fixture_admission as fixture

RB20 = fixture.RB20
ENV = fixture.NETWORK_ENVIRONMENT


@pytest.fixture(autouse=True)
def path_a(monkeypatch):
    """The path A mechanism on RB 2.0's RETIRED pins, with no testnet override file in the way."""
    monkeypatch.setattr(standin_rows, "OVERRIDES_FILE", "no-testnet-override.json")
    monkeypatch.setattr(
        fixture,
        "fixtures",
        lambda: {RB20: fixture.retired_rb20_pins()["cells_sha256"]},
    )
    monkeypatch.setattr(
        fixture, "testnet_pins", lambda: {RB20: fixture.retired_rb20_pins()}
    )


def _registered_sha():
    document = json.loads(pool_version.CONSTANTS.read_bytes())
    return document["versions"]["f08-ribbed-bracket 2.0"]["physics"]["cells_sha256"]


def _policies(monkeypatch, network):
    if network is None:
        monkeypatch.delenv(ENV, raising=False)
    else:
        monkeypatch.setenv(ENV, network)
    return pool_version.registered_policies(*RB20)


def test_the_fixture_is_a_headroom_admission_that_admits_every_testnet_cell(
    monkeypatch,
):
    rule = _policies(monkeypatch, None).physics
    assert (fixture.RB20_ANCHOR_U, fixture.RB20_ANCHOR_LO_U) == (rule.h_min, rule.h_lo)
    assert fixture.RB20_N >= rule.n_min
    document = fixture.rb20_document()
    admitted = pps.headroom_admission(document, rule)
    classes = [name for names in fixture.RB20_FAMILIES.values() for name in names]
    assert len(classes) == 6
    assert len(admitted.scored) == 6 * len(f08_v2_train.GRADED_OUTPUTS)
    assert admitted.not_admitted == ()
    assert admitted.sha256 == fixture.fixtures()[RB20]


def test_no_committed_row_names_a_fixture():
    document = json.loads(pool_version.CONSTANTS.read_bytes())
    shas = set(fixture.fixtures().values())
    for key, entry in document["versions"].items():
        physics = entry.get("physics") if type(entry) is dict else None
        if type(physics) is dict:
            assert physics.get("cells_sha256") not in shas, key


@pytest.mark.parametrize("network", [None, "testnet", "finney"])
def test_a_row_naming_a_fixture_is_refused_on_any_network(
    network, monkeypatch, tmp_path
):
    document = json.loads(pool_version.CONSTANTS.read_bytes())
    row = document["versions"]["f08-ribbed-bracket 2.0"]
    row["physics"]["cells_sha256"] = fixture.fixtures()[RB20]
    path = tmp_path / "pool_constants.json"
    path.write_text(json.dumps(document))
    if network is None:
        monkeypatch.delenv(ENV, raising=False)
    else:
        monkeypatch.setenv(ENV, network)
    with pytest.raises(pool_version.PoolConstantsNotRegistered) as refused:
        pool_version.registered_policies(*RB20, path=path)
    assert refused.value.code == "testnet_fixture_admission_on_a_mainnet_row"


@pytest.mark.parametrize("network", [None, "", "finney", "localnet", "Testnet"])
def test_only_an_explicitly_testnet_door_binds_the_fixture(network, monkeypatch):
    if network is None:
        monkeypatch.delenv(ENV, raising=False)
    else:
        monkeypatch.setenv(ENV, network)
    assert not fixture.explicit_testnet()
    assert fixture.cells_sha256(*RB20, _registered_sha()) == _registered_sha()


def test_an_explicitly_testnet_door_grades_rb_2_0_under_the_fixture(monkeypatch):
    registered = _registered_sha()
    testnet = _policies(monkeypatch, "testnet")
    assert testnet.physics.cells_sha256 == fixture.fixtures()[RB20] != registered
    plain = _policies(monkeypatch, None)
    assert plain.physics.cells_sha256 == registered
    # only the pack pins move: put the registered ones back and the policies are the plain door's
    from dataclasses import replace

    # the physics moves by its two testnet pins only: the fixture admission and the added public in-range set
    assert (
        replace(
            testnet.physics,
            cells_sha256=registered,
            in_range_cases_sha256=plain.physics.in_range_cases_sha256,
        )
        == plain.physics
    )
    # and the testnet pack carries no sealed decision sets, so the testnet door binds no decision (case-procs 16540)
    assert testnet.decision is None and plain.decision is not None
    restored = replace(
        testnet,
        physics=plain.physics,
        optimizer=plain.optimizer,
        confirmation=plain.confirmation,
        decision=plain.decision,
    )
    assert restored == plain


def _pins(policies):
    return {
        "cells_sha256": policies.physics.cells_sha256,
        "coverage_plan_sha256": policies.optimizer.coverage_plan_sha256,
        "coverage_plan_sums_sha256": policies.optimizer.coverage_plan_sums_sha256,
        "confirmation_sets_sha256": (
            None
            if policies.confirmation is None
            else policies.confirmation["sets_sha256"]
        ),
        "in_range_cases_sha256": policies.physics.in_range_cases_sha256,
    }


def test_an_explicitly_testnet_door_binds_every_testnet_pin_the_row_registers(
    monkeypatch,
):
    # review-c 12294 / door-code T2b: the testnet pack has its own coverage plan, plan SUMS and confirmation sets
    plain = _pins(_policies(monkeypatch, None))
    testnet = _pins(_policies(monkeypatch, "testnet"))
    pins = fixture.testnet_pins()[RB20]
    assert set(fixture.PIN_FIELDS) - set(fixture.ADDED_FIELDS) <= set(pins)
    assert set(pins) <= set(fixture.PIN_FIELDS)
    for field in fixture.PIN_FIELDS:
        if field in fixture.ADDED_FIELDS and field in pins:
            assert testnet[field] == pins[field], field  # the testnet-only exception
        elif plain[field] is None:
            assert (
                testnet[field] is None
            ), field  # a pin the row does not register is never added
        else:
            assert testnet[field] == pins[field] != plain[field], field
    for network in (None, "", "finney"):
        assert _pins(_policies(monkeypatch, network)) == plain


@pytest.mark.parametrize("field", ["coverage_plan_sha256", "coverage_plan_sums_sha256"])
def test_a_row_naming_a_testnet_coverage_pin_is_refused(field, monkeypatch, tmp_path):
    document = json.loads(pool_version.CONSTANTS.read_bytes())
    row = document["versions"]["f08-ribbed-bracket 2.0"]
    row["optimizer"][field] = fixture.RB20_TESTNET_PINS[field]
    path = tmp_path / "pool_constants.json"
    path.write_text(json.dumps(document))
    monkeypatch.delenv(ENV, raising=False)
    with pytest.raises(pool_version.PoolConstantsNotRegistered) as refused:
        pool_version.registered_policies(*RB20, path=path)
    assert refused.value.code == "testnet_fixture_admission_on_a_mainnet_row"


def test_bound_pins_refuses_any_testnet_pin_and_keeps_none(monkeypatch):
    monkeypatch.setenv(ENV, "testnet")
    registered = dict.fromkeys(fixture.PIN_FIELDS, "b" * 64)
    for field, sha in fixture.testnet_pins()[RB20].items():
        bad = {**registered, field: sha}
        with pytest.raises(fixture.FixtureAdmissionRefused):
            fixture.bound_pins(*RB20, bad)
    sparse = {**registered, "confirmation_sets_sha256": None}
    assert fixture.bound_pins(*RB20, sparse)["confirmation_sets_sha256"] is None
    assert fixture.bound_pins("chip-cold-plate", "9.9", registered) == registered


def test_the_public_in_range_set_is_added_on_testnet_only_and_refused_on_a_row(
    monkeypatch,
):
    # model-eval YES (testnet only, T5a): the testnet pin set ADDS the public in-range set where the row registers none
    synthetic = "c" * 64
    monkeypatch.setattr(fixture, "RB20_TESTNET_IN_RANGE_SHA256", synthetic)
    registered = {**dict.fromkeys(fixture.PIN_FIELDS, "b" * 64)}
    registered["in_range_cases_sha256"] = None
    monkeypatch.setenv(ENV, "testnet")
    assert fixture.bound_pins(*RB20, registered)["in_range_cases_sha256"] == synthetic
    for network in (None, "", "finney"):
        if network is None:
            monkeypatch.delenv(ENV, raising=False)
        else:
            monkeypatch.setenv(ENV, network)
        assert fixture.bound_pins(*RB20, registered)["in_range_cases_sha256"] is None
        # a (mainnet) row naming the public set refuses on every network
        with pytest.raises(fixture.FixtureAdmissionRefused):
            fixture.bound_pins(
                *RB20, {**registered, "in_range_cases_sha256": synthetic}
            )
    # never added for a version without a testnet pin set
    monkeypatch.setenv(ENV, "testnet")
    assert fixture.bound_pins("chip-cold-plate", "9.9", registered) == registered


def test_until_measured_no_in_range_set_is_added(monkeypatch):
    # fail closed: with no public in-range sha the testnet grade refuses as before (accuracy_gate_without_in_range_cases)
    if fixture.RB20_TESTNET_IN_RANGE_SHA256 is None:
        assert "in_range_cases_sha256" not in fixture.testnet_pins()[RB20]
    else:
        assert len(fixture.RB20_TESTNET_IN_RANGE_SHA256) == 64


def test_a_version_without_a_fixture_binds_its_registered_admission_on_testnet(
    monkeypatch,
):
    monkeypatch.setenv(ENV, "testnet")
    other = ("chip-cold-plate", "9.9")
    assert fixture.cells_sha256(*other, "a" * 64) == "a" * 64


def test_the_restated_admission_constants_are_the_grade_s_own():
    # the module restates these so it reads nothing of the grade's scoring modules (the accuracy-record reader scan)
    assert fixture.HEADROOM_SCHEMA == pps.HEADROOM_SCHEMA
    assert fixture.ADMISSION_TESTS == pps.ADMISSION_TESTS
    document = fixture.rb20_document()
    assert fixture.canonical_bytes(document) == pps.cell_map_bytes(document)
    assert fixture.NETWORK_ENVIRONMENT == "CARBON_CHAIN_NETWORK"
