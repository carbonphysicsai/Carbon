"""The launch set run together on one door host, as it opens on Mainnet (MULTI-EXAM: the real Challenges, not only rows).

The launch set is the code's own table of versions that open with the submission fee on (`fee_required`), so no
Challenge is named here. Every launch version is held to the same door-host facts together: its terms text is pinned, its
GPU builds use the one class and box shape every launch door shares (one host's boxes are one pool, read by every door),
that class has the owner's acceptance on Mainnet and testnet, and once the registry serves it, it is an offered,
non-synthetic, non-retired entry. A launch version the registry does not serve yet is skipped by name until its
registration head lands; it is then checked with no edit here. Static reads only: nothing is built, solved or graded.
"""

from __future__ import annotations

import json
import re

import pytest
import registry_rows

from carbon.challenge_registry import registry
from carbon.challenge_validator import fee_required, submission_terms
from carbon.reconstruction import hardware_acceptance, remote_gpu_build

LAUNCH = sorted(fee_required.REQUIRED_VERSIONS)
#: The networks a launch door runs on: Mainnet at the open, testnet for the rehearsals before it.
NETWORKS = ("finney", "testnet")


def _name(key):
    return " ".join(key)


def _rows():
    return {key: remote_gpu_build.values_row(*key) for key in LAUNCH}


def test_the_launch_set_has_more_than_one_version():
    # a conformance check over the launch set must see a set; one version alone says nothing about running together
    assert len(LAUNCH) >= 2


def test_the_launch_set_is_on_mainnet_only():
    assert fee_required.REQUIRED_NETUID == 116
    for key in LAUNCH:
        assert fee_required.required(116, *key)
        assert not fee_required.required(567, *key)


@pytest.mark.parametrize("key", LAUNCH, ids=_name)
def test_every_launch_version_takes_published_pinned_terms(key):
    exam = registry_rows.committed_exams().get(_name(key), {})
    terms = submission_terms.TERMS_BY_VERSION.get(key) or exam.get("terms", {}).get(
        "version"
    )
    assert type(terms) is str, f"{_name(key)} names no submission terms"
    pinned = submission_terms.PINNED_SHA256.get(terms)
    assert type(pinned) is str, f"{terms} is not published and pinned"
    assert re.fullmatch("[0-9a-f]{64}", pinned)


@pytest.mark.parametrize("key", LAUNCH, ids=_name)
def test_every_launch_version_has_a_well_formed_gpu_build_row(key):
    assert _rows()[key] is not None, f"{_name(key)} has no usable remote GPU build row"


def test_the_launch_doors_share_one_gpu_class_and_one_box_shape():
    rows = _rows()
    assert None not in rows.values()
    shapes = {
        (row["device_kind"], row["slots"], row["memory"]) for row in rows.values()
    }
    assert len(shapes) == 1, (
        "the launch doors on one host read one box pool, so their build rows must agree: "
        + json.dumps({_name(k): v for k, v in rows.items()}, sort_keys=True)
    )


@pytest.mark.parametrize("network", NETWORKS)
def test_the_launch_gpu_class_is_accepted_for_jax_builds_on(network):
    kinds = {row["device_kind"] for row in _rows().values() if row}
    assert kinds
    for kind in kinds:
        hardware_acceptance.require_accepted(kind, hardware_acceptance.JAX_GPU, network)


def test_no_synthetic_family_is_in_the_launch_set():
    synthetic = {
        tuple(name.split())
        for name, row in registry_rows.committed_exams().items()
        if row.get("entry", {}).get("portfolio") == registry.SYNTHETIC_TEST
    }
    assert synthetic.isdisjoint(LAUNCH)


@pytest.mark.parametrize("key", LAUNCH, ids=_name)
def test_a_registered_launch_version_is_offered_and_never_synthetic_or_retired(
    key, monkeypatch
):
    # path C (v2 16798): a stand-in-listed version is hidden off an explicitly testnet door by the one predicate
    # `standin_rows.absent`, and is checked here as an explicitly testnet door serves it
    from carbon.challenge_kit import standin_rows

    listed = standin_rows.absent(*key)
    if listed:
        assert registry.hidden_from_miners(*key, "launch")
        monkeypatch.setenv(standin_rows.NETWORK_ENVIRONMENT, standin_rows.TESTNET)
    found = [
        entry
        for entry in registry.entries()
        if (entry.challenge_id, entry.version) == key
    ]
    if not found:
        why = "stand-in listed" if listed else "no registry entry yet"
        pytest.skip(f"{_name(key)}: {why} (its registration head)")
    assert len(found) == 1, f"{_name(key)} has {len(found)} registry entries"
    entry = found[0]
    assert entry.portfolio != registry.SYNTHETIC_TEST
    assert entry.portfolio in registry.OFFERED_PORTFOLIOS
    assert entry.status != registry.RETIRED
    assert not registry.retired(*key)
    assert not registry.hidden_from_miners(
        entry.challenge_id, entry.version, entry.portfolio
    )
