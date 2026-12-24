"""Every version a committed build row registers passes the same route, whatever family it is (MULTI-EXAM M8).

No family is named here: the versions come from the committed exam registry file, so a family added by rows and its family
module is held to this with no edit to this file or any other shared file. That the head adding a family touches nothing
else is a rule on its diff, checked in the family's gate row, not by a test. Static and public material only: nothing is
built, solved or graded.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
import registry_rows

from carbon.challenge_kit import (
    family_registry,
    physical_material,
    physical_public_train,
    version_overlay,
    version_registry,
)
from carbon.challenge_registry import campaigns, exam_build, pinned_module, registry
from carbon.development_session import physical_graph_adapter_v2
from carbon.direct_campaign import registered
from carbon.jax_exam_v3 import registry_v3
from carbon.scoring import pool_version

ROOT = Path(__file__).resolve().parents[2]
#: The rows as this process serves them: a stand-in-listed version is absent off an explicitly testnet door (path C).
EXAMS = registry_rows.served_exams()
ALL_ROW_VERSIONS = sorted(name for name, row in EXAMS.items() if "build" in row)
#: Carbon-JAX v3 versions (a kit `exam_v3.json` spec): built, graded and crowned by `carbon.jax_exam_v3` and the v3 crown
#: rows, never by the v2 overlay dispatch, pool constants or data-family module. They take the v3 route checks below.
V3_ROW_VERSIONS = [
    name
    for name in ALL_ROW_VERSIONS
    if registry_v3.serves_v3(*name.split(), allow_retired=True)
]
#: The versions the v2 route serves: overlay, pool row and (for a data family) the static family check.
ROW_VERSIONS = [name for name in ALL_ROW_VERSIONS if name not in V3_ROW_VERSIONS]
#: Every COMMITTED build row, served here or not (registry_rows.row_versions is the served set).
COMMITTED_ROW_VERSIONS = sorted(
    name for name, row in registry_rows.committed_exams().items() if "build" in row
)
#: The rows whose build is the one shared data module, of a family registered by rows: families of rows, facts and one
#: family module only. A family the code serves (`family_registry.BUILTIN`, which refuses a family row for it) may
#: register a version by data (Motor 1.10); its grader is the code's, named by its overlay dispatch, so it is checked in
#: `test_a_data_version_of_a_code_family_is_graded_by_its_overlay_dispatch`, not by the family check.
DATA_VERSIONS = [
    name
    for name in ROW_VERSIONS
    if EXAMS[name]["build"]["module"] == exam_build.DATA_MODULE
    and name.split()[0] not in family_registry.BUILTIN
]
CODE_FAMILY_DATA_VERSIONS = [
    name
    for name in ROW_VERSIONS
    if EXAMS[name]["build"]["module"] == exam_build.DATA_MODULE
    and name.split()[0] in family_registry.BUILTIN
]
#: The versions whose entry row offers them (a retired one is listed and has no campaign).
OFFERED = [
    name
    for name in ALL_ROW_VERSIONS
    if EXAMS[name].get("entry", {}).get("status", "retired") != "retired"
]


def _key(name):
    return tuple(name.split())


def _pins(value):
    """Every ``{path, sha256}`` and ``{module, sha256}`` a row holds, at any depth."""
    if type(value) is dict:
        if "sha256" in value and ({"path", "module"} & set(value)):
            yield value
        for item in value.values():
            yield from _pins(item)
    elif type(value) is list:
        for item in value:
            yield from _pins(item)


def test_the_committed_registry_registers_at_least_one_version_by_rows():
    assert ALL_ROW_VERSIONS and OFFERED


@pytest.mark.parametrize("name", V3_ROW_VERSIONS)
def test_a_v3_row_version_is_served_by_its_v3_spec_and_train(name):
    # the build row's TRAIN digest and shape are the v3 spec's own TRAIN file (the file the door trains on)
    key = _key(name)
    spec = registry_v3.spec_for(*key, allow_retired=True)
    assert (spec.challenge_id, spec.version) == key
    declared = EXAMS[name]["build"]["graph_spec"]
    assert hashlib.sha256(Path(spec.train_npz_path).read_bytes()).hexdigest() == (
        declared["train_sha256"]
    )
    inputs, targets, _ = registry_v3.default_train_data(spec)
    first = inputs[0] if isinstance(inputs, tuple) else inputs
    assert len(first) == declared["rows"] == len(targets)


#: Versions the owner retired without keeping a crown row (a retired version has no king to crown): Cooling Policy 2.0,
#: closed 19 Dec 2026 with no carry-over. Nothing else is exempt: every other v3 row version has its crown row.
NO_CROWN_ROW_AFTER_RETIREMENT = frozenset({"chiplet-qdeim-thermal-pump-policy 2.0"})


@pytest.mark.parametrize("name", V3_ROW_VERSIONS)
def test_a_v3_row_version_has_its_crown_row_and_one_speed_ceiling(name):
    from carbon.challenge_registry import speed_gate

    key = _key(name)
    crown = json.loads(
        (ROOT / "scripts/validator_host_classes/crown_official_score.json").read_bytes()
    )
    if name not in NO_CROWN_ROW_AFTER_RETIREMENT:
        assert "minimum_total" in crown["versions"][name]
    assert speed_gate.ceiling_seconds(*key) > 0


@pytest.mark.parametrize("name", COMMITTED_ROW_VERSIONS)
def test_every_pin_a_row_holds_is_the_file_s_own_digest(name):
    # every COMMITTED row, served here or not: a stand-in-listed row's pins hold on every network
    rows = [registry_rows.committed_exams()[name]]
    family = registry_rows.committed_families().get(_key(name)[0])
    if family is not None:
        rows.append(family)
    pins = [pin for row in rows for pin in _pins(row)]
    assert pins
    for pin in pins:
        found = (
            pinned_module.file_sha256(pin["module"])
            if "module" in pin
            else hashlib.sha256((ROOT / pin["path"]).read_bytes()).hexdigest()
        )
        assert found == pin["sha256"], pin.get("module") or pin.get("path")


@pytest.mark.parametrize("name", ROW_VERSIONS)
def test_the_overlay_the_build_row_and_the_adapter_agree(name):
    key = _key(name)
    assert version_registry.find(*key) is not None
    assert version_overlay.is_overlay(*key)
    assert exam_build.block(*key) is not None
    assert key not in exam_build.refused()
    assert key[0] in version_overlay.SEALED_TARGET
    declared = EXAMS[name]["build"]["graph_spec"]
    spec = physical_graph_adapter_v2.spec_for(*key)
    for field in ("train_sha256", "rows", "inputs", "outputs"):
        assert getattr(spec, field) == declared[field], field


@pytest.mark.parametrize("name", ROW_VERSIONS)
def test_public_train_loads_as_the_graph_spec_says(name):
    key = _key(name)
    declared = EXAMS[name]["build"]["graph_spec"]
    loaded = physical_public_train.load_public_train(*key)
    assert loaded["inputs"].shape == (declared["rows"], declared["inputs"])
    assert loaded["targets"].shape == (declared["rows"], declared["outputs"])
    kit = physical_material.construction_kit(*key)
    assert (kit["id"], kit["version"]) == key
    assert kit["train_digest"] == "sha256:" + declared["train_sha256"]


@pytest.mark.parametrize("name", OFFERED)
def test_an_offered_row_version_has_its_entry_and_its_campaign(name):
    key = _key(name)
    (entry,) = [e for e in registry.entries() if (e.challenge_id, e.version) == key]
    assert entry.status in (registry.IMPLEMENTED, registry.RESERVED)
    served = registered.keys()
    assert key in served, registered.REFUSED.get(key)
    built = campaigns._versioned_campaigns()[key]()
    assert (built.key.challenge_id, built.key.version) == key
    assert (built.construction_kit()["id"], built.construction_kit()["version"]) == key


@pytest.mark.parametrize("name", ROW_VERSIONS)
def test_the_pool_row_parses_or_waits_on_a_human_input(name):
    key = _key(name)
    document = json.loads(pool_version.CONSTANTS.read_bytes())
    row = document["versions"][name]
    try:
        assert pool_version.registered_policies(*key) is not None
    except pool_version.PoolConstantsNotRegistered:
        # the only refusal a committed row may have is a value not yet picked, written as such
        assert pool_version.HUMAN_INPUT in json.dumps(row)


@pytest.mark.parametrize("name", ALL_ROW_VERSIONS)
def test_every_row_version_has_an_entry_row(name):
    # without one it would skip the entry and campaign test as if it were retired
    assert EXAMS[name].get("entry", {}).get("status"), name


def test_a_synthetic_family_is_never_launched():
    launched = {_key(name) for name, row in EXAMS.items() if "launch" in row}
    synthetic = registry_rows.synthetic_versions()
    assert not synthetic & launched
    # nor listed in the launch portfolio, which the entry schema allows apart from the pay path
    listed = {
        _key(name)
        for name, row in EXAMS.items()
        if row.get("entry", {}).get("portfolio") == "launch"
    }
    assert not synthetic & listed


def test_synthetic_families_take_terms_v1_and_no_fee_or_mainnet():
    from carbon.challenge_validator import fee_required, submission_terms

    # every committed synthetic family (the public tree commits none; the rule itself bites on a planted entry in
    # test_a_synthetic_test_entry_is_never_listed_whatever_its_status)
    synthetic = registry_rows.synthetic_versions()
    path = ROOT / "scripts" / "dev" / "miner_launchpad" / "published_endpoints.json"
    mainnet = {
        (entry["challenge"], entry["version"])
        for entry in json.loads(path.read_bytes())["endpoints"]
        if entry["network"] == "finney"
    }
    assert not synthetic & mainnet
    assert not synthetic & fee_required.REQUIRED_VERSIONS
    for key in synthetic:
        assert submission_terms.required_version(*key) == "carbon-submission-terms-v1"
        assert not fee_required.required(fee_required.REQUIRED_NETUID, *key), key


# -- a synthetic family is on no miner-facing list (the owner's synthetic families line, Lead 14054) ----------------


def test_the_entry_portfolios_are_the_offered_ones_and_synthetic_test():
    from carbon.challenge_registry import exam_registry

    assert set(exam_registry.ENTRY_PORTFOLIOS) == set(registry.OFFERED_PORTFOLIOS) | {
        registry.SYNTHETIC_TEST
    }
    assert registry.SYNTHETIC_TEST not in registry.OFFERED_PORTFOLIOS


def test_a_synthetic_family_s_entry_and_only_its_is_synthetic_test():
    synthetic = registry_rows.synthetic_versions()
    for name, row in EXAMS.items():
        if "entry" in row:
            portfolio = row["entry"]["portfolio"]
            assert (portfolio == registry.SYNTHETIC_TEST) == (
                _key(name) in synthetic
            ), name


def _listed(host):
    return {
        "catalog": {
            (c["challenge_id"], c["version"])
            for c in registry.catalog(host)["challenges"]
        },
        "offered": {
            (c["challenge_id"], c["version"])
            for c in registry.offered_catalog(host)["challenges"]
        },
    }


def test_no_committed_synthetic_family_is_on_a_miner_facing_list():
    host = registry.HostFacts()
    listed = _listed(host)
    for key in registry_rows.synthetic_versions():
        assert key not in listed["catalog"] and key not in listed["offered"], key


@pytest.mark.parametrize("status", [registry.IMPLEMENTED, registry.RESERVED])
def test_a_synthetic_test_entry_is_never_listed_whatever_its_status(
    monkeypatch, status
):
    """The rule itself, with a planted entry (no committed synthetic family is needed for it to bite): in `entries`
    for Carbon's own use, never in the catalog every miner-facing list reads, never offered; an offered planted entry
    with the same status is listed, so the check can fail."""
    real = registry._entries()
    hidden = registry.Entry(
        "zz-synthetic", "0.1", "Synthetic", status, registry.SYNTHETIC_TEST, None
    )
    shown = registry.Entry(
        "zz-shown", "0.1", "Shown", status, registry.LAUNCH_PENDING_READINESS, None
    )
    monkeypatch.setattr(registry, "_entries", lambda: (*real, hidden, shown))
    host = registry.HostFacts()
    listed = _listed(host)
    assert ("zz-synthetic", "0.1") not in listed["catalog"] | listed["offered"]
    assert ("zz-shown", "0.1") in listed["catalog"] and ("zz-shown", "0.1") in listed[
        "offered"
    ]
    assert not registry.is_offered(hidden.summary(host))
    assert hidden in registry.entries()
    # named by its exact id, it is refused exactly as an id no one registered (v2 14069): same type, same words
    from carbon.challenge_registry import campaigns

    for describe in (
        lambda name: registry.describe(name, "0.1", host=host),
        lambda name: registry.published_description(name, "0.1"),
        # every miner launch path (miner-ux 14085)
        lambda name: campaigns.campaign_for({"id": name, "version": "0.1"}),
    ):
        words = []
        for name in ("zz-synthetic", "zz-never-registered"):
            with pytest.raises(registry.UnknownChallenge) as refused:
                describe(name)
            words.append(str(refused.value).replace(name, "<id>"))
        assert words[0] == words[1]


def test_a_synthetic_test_entry_has_no_launchpad_campaign(monkeypatch):
    from carbon.challenge_registry import campaigns

    real = registry._entries()
    hidden = registry.Entry(
        "zz-synthetic",
        "0.1",
        "Synthetic",
        registry.IMPLEMENTED,
        registry.SYNTHETIC_TEST,
        None,
    )
    seen = []
    composed = campaigns._composed_for
    monkeypatch.setattr(
        campaigns, "_composed_for", lambda entry: seen.append(entry) or composed(entry)
    )
    monkeypatch.setattr(registry, "_entries", lambda: (*real, hidden))
    listed = campaigns.implemented_campaigns()
    assert hidden not in seen and all(entry is not hidden for entry, _ in listed)
    assert (
        seen  # the code entries were still composed, so the filter is the only reason
    )


@pytest.mark.parametrize("name", DATA_VERSIONS)
def test_a_data_family_passes_the_static_family_check(name):
    family, version = _key(name)
    done = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            str(ROOT / "scripts" / "dev" / "new_family.py"),
            "check",
            "--family",
            family,
            "--version",
            version,
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=600,
    )
    result = json.loads(done.stdout.strip().splitlines()[-1])
    assert result["problems"] == [] and result["ok"] is True


@pytest.mark.parametrize("name", CODE_FAMILY_DATA_VERSIONS)
def test_a_data_version_of_a_code_family_is_graded_by_its_overlay_dispatch(name):
    # Motor 1.10: TRAIN and interface by data rows, graded by the code family's pool grader named in its overlay
    # entry (a family the code serves takes no family row: `family_registry.BUILTIN`)
    family, version = _key(name)
    assert family in family_registry.BUILTIN
    assert (family, version) in version_overlay.load()
    dispatch = version_overlay._DISPATCH[(family, version)]
    # the dispatch module file hashes to the pin the overlay entry states (the checked dispatch keeps only the module
    # and its config: `version_overlay._check_dispatch`), and its config names this version
    overlay = json.loads(Path(version_overlay.OVERLAY_PATH).read_bytes())
    block = overlay["versions"][name]["dispatch"]
    pinned_module.check({"module": block["module"], "sha256": block["sha256"]})
    assert dispatch["module"] == block["module"]
    assert dispatch["config"].get("version") == version


def test_a_committed_row_is_served_here_unless_the_stand_in_table_lists_it():
    from carbon.challenge_kit import standin_rows

    committed = registry_rows.committed_exams()
    gone = set(committed) - set(registry_rows.served_exams())
    assert gone == {name for name in committed if standin_rows.absent(*name.split())}
    assert all(_key(name) in standin_rows.STANDIN_ROWS for name in gone)


def test_a_listed_version_is_absent_off_testnet_and_served_on_an_explicit_testnet(
    monkeypatch,
):
    # planted: list one committed row version in the stand-in table, then read it off and on an explicit testnet
    from carbon.challenge_kit import standin_rows

    name = min(registry_rows.row_versions())
    monkeypatch.setitem(standin_rows.STANDIN_ROWS, _key(name), {})
    for network in (None, "", "finney", "localnet"):
        if network is None:
            monkeypatch.delenv(standin_rows.NETWORK_ENVIRONMENT, raising=False)
        else:
            monkeypatch.setenv(standin_rows.NETWORK_ENVIRONMENT, network)
        assert name not in registry_rows.served_exams(), network
    monkeypatch.setenv(standin_rows.NETWORK_ENVIRONMENT, standin_rows.TESTNET)
    assert name in registry_rows.served_exams()
