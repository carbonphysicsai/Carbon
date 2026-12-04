"""RB 2.0's testnet 567 S1 stand-in OVERRIDE row (v2 ruling on registry-a 17629, door-code 17632, model-eval 17630).

Claims, on the committed files:
1. off an explicitly testnet door (unset, empty, finney, localnet, "Testnet") the override file is never read: the
   real RB 2.0 row reads byte-identical to pool_constants.json and its policies are the same on every such network;
2. on an explicitly testnet door the override row REPLACES the real row, read without its mark: the S1 stand-in pins,
   the stand-in class vocabulary, no decision, the in-range set present, the same 22 gated outputs;
3. the mark, the listing and the shas change together: the file's rows are exactly the listing, every sha it carries
   is listed, no listed sha sits on any real row (refused on every network), RB is in no other testnet source (not a
   path C stand-in row, no path A pin: retired, its old pins still refused on any registered row);
4. the version is never absent: RB 2.0 stays registered on every network;
5. stand-in R (NOT_APPLIED_TESTNET) is accepted for the override's cells on testnet only.
"""

from __future__ import annotations

import json
import shutil

import pytest

from carbon.challenge_kit import standin_rows as standin
from carbon.scoring import pool_version
from carbon.scoring import testnet_fixture_admission as fixture

RB = ("f08-ribbed-bracket", "2.0")
KEY = "f08-ribbed-bracket 2.0"
CONSTANTS = pool_version.CONSTANTS
OVERRIDES = CONSTANTS.with_name(standin.OVERRIDES_FILE)
OFF = [None, "", "finney", "localnet", "Testnet"]


def _network(monkeypatch, value):
    if value is None:
        monkeypatch.delenv(standin.NETWORK_ENVIRONMENT, raising=False)
    else:
        monkeypatch.setenv(standin.NETWORK_ENVIRONMENT, value)


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _real_row():
    return json.loads(CONSTANTS.read_bytes())["versions"][KEY]


def _override_row():
    return json.loads(OVERRIDES.read_bytes())["versions"][KEY]


@pytest.mark.parametrize("network", OFF)
def test_off_testnet_the_real_row_reads_byte_identical(monkeypatch, network):
    _network(monkeypatch, network)
    row = standin.constants_document(CONSTANTS)["versions"][KEY]
    assert _canonical(row) == _canonical(_real_row())
    policies = pool_version.registered_policies(*RB)
    assert policies.physics.cells_sha256 == _real_row()["physics"]["cells_sha256"]
    assert policies.decision is not None
    assert standin.absent(*RB) is False


def test_off_testnet_the_policies_are_the_same_on_every_network(monkeypatch):
    seen = []
    for network in OFF:
        _network(monkeypatch, network)
        seen.append(pool_version.registered_policies(*RB))
    assert all(policies == seen[0] for policies in seen)


def test_on_testnet_the_override_replaces_the_real_row(monkeypatch):
    _network(monkeypatch, "testnet")
    row = standin.constants_document(CONSTANTS)["versions"][KEY]
    override = _override_row()
    assert standin.STANDIN_MARK not in row
    assert row == {k: v for k, v in override.items() if k != standin.STANDIN_MARK}
    listed = standin.STANDIN_OVERRIDES[RB]
    policies = pool_version.registered_policies(*RB)
    assert policies.physics.cells_sha256 == listed["physics.cells_sha256"]
    in_range = listed["physics.in_range_cases_sha256"]
    assert policies.physics.in_range_cases_sha256 == in_range
    assert policies.confirmation["sets_sha256"] == listed["confirmation.sets_sha256"]
    assert policies.decision is None and "decision" not in row
    assert row["optimizer"]["coverage_class_vocabulary"] == [
        "standin_hard",
        "standin_limit",
        "standin_transfer",
    ]
    # the same graded outputs as the real row, every threshold a stand-in value (never a registered one)
    real = _real_row()["physics"]["gate_threshold"]
    assert set(row["physics"]["gate_threshold"]) == set(real)
    assert not set(row["physics"]["gate_threshold"].values()) & set(real.values())
    assert standin.absent(*RB) is False


def test_the_mark_the_listing_and_the_shas_agree():
    override = _override_row()
    listed = standin.STANDIN_OVERRIDES[RB]
    assert override[standin.STANDIN_MARK] == standin.STANDIN_LABEL
    # RB 2.0 first; the joint 1.0 and Motor 1.9 stand-ins joined at their real registration heads (registry-a)
    rows = set(json.loads(OVERRIDES.read_bytes())["versions"])
    assert set(standin.STANDIN_OVERRIDES) == {
        RB,
        ("ai-chip-cooling", "1.0"),
        ("electric-motor-magnetics", "1.9"),
    }
    assert rows == {" ".join(key) for key in standin.STANDIN_OVERRIDES}
    assert KEY in rows
    assert standin._hex_leaves(override, set()) == set(listed.values())
    for dotted, sha in listed.items():
        assert standin._at(override, dotted) == sha, dotted
    # never on a real row, and one testnet source only
    real = standin._hex_leaves(json.loads(CONSTANTS.read_bytes()), set())
    assert not real & set(listed.values())
    assert RB not in standin.STANDIN_ROWS
    assert fixture.testnet_pins() == {} and fixture.fixtures() == {}


def _copies(tmp_path):
    constants = tmp_path / CONSTANTS.name
    shutil.copy2(CONSTANTS, constants)
    shutil.copy2(OVERRIDES, tmp_path / standin.OVERRIDES_FILE)
    return constants, tmp_path / standin.OVERRIDES_FILE


def _rewrite(path, change):
    document = json.loads(path.read_bytes())
    change(document)
    path.write_text(json.dumps(document), encoding="utf-8")


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["versions"][KEY].update({standin.STANDIN_MARK: "stand-in"}),
        lambda d: d["versions"][KEY]["physics"].update(cells_sha256="ab" * 32),
        lambda d: d["versions"].update({"f08-ribbed-bracket 9.9": {}}),
        lambda d: d.update(schema="x"),
    ],
)
def test_a_broken_override_refuses_on_testnet(monkeypatch, tmp_path, change):
    constants, overrides = _copies(tmp_path)
    _rewrite(overrides, change)
    _network(monkeypatch, "testnet")
    with pytest.raises(standin.StandinRowRefused):
        standin.constants_document(constants)
    # off testnet it is never read
    _network(monkeypatch, "finney")
    row = standin.constants_document(constants)["versions"][KEY]
    assert _canonical(row) == _canonical(_real_row())


@pytest.mark.parametrize("network", [*OFF, "testnet"])
def test_a_listed_override_sha_on_a_real_row_refuses_on_every_network(
    monkeypatch, tmp_path, network
):
    constants, _overrides = _copies(tmp_path)
    cells = standin.STANDIN_OVERRIDES[RB]["physics.cells_sha256"]
    _rewrite(
        constants, lambda d: d["versions"][KEY]["physics"].update(cells_sha256=cells)
    )
    _network(monkeypatch, network)
    with pytest.raises(standin.StandinRowRefused):
        standin.constants_document(constants)


@pytest.mark.parametrize("network", [*OFF, "testnet"])
def test_the_retired_path_a_pins_stay_refused_on_any_registered_row(
    monkeypatch, network
):
    _network(monkeypatch, network)
    registered = dict.fromkeys(fixture.PIN_FIELDS, "b" * 64)
    for field, sha in fixture.retired_rb20_pins().items():
        with pytest.raises(fixture.FixtureAdmissionRefused):
            fixture.bound_pins(*RB, {**registered, field: sha})


@pytest.mark.parametrize("network", [*OFF, "testnet"])
def test_stand_in_r_is_accepted_for_the_override_cells_on_testnet_only(
    monkeypatch, network
):
    _network(monkeypatch, network)
    cells = standin.STANDIN_OVERRIDES[RB]["physics.cells_sha256"]
    assert standin.testnet_standin_cells(cells) is (network == "testnet")
    real = _real_row()["physics"]["cells_sha256"]
    assert standin.testnet_standin_cells(real) is False
