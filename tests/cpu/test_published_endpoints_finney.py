"""The published endpoints list carries the three launch exams on finney subnet 116 beside the testnet entries of the
Challenges still on the test network (opened 5 Dec 2026).

RB 2.1, AI Chip Cooling 1.1 and Motor 1.10 each have their own door, all with the one 116 receiver hotkey. The relaunch
(7 Dec 2026) took over the same three doors from RB 2.0, Cooling 1.0 and Motor 1.9, so those have no entry: a receiver
serves exactly one Challenge version.
A miner on finney 116 reads the entries for (finney, 116) only, and a testnet miner never sees them: entries for another
network or subnet are skipped. The real file loads without a problem (a malformed entry would publish nothing at all).
"""

from __future__ import annotations

import json

import pytest

from carbon.chain import models
from scripts.dev.miner_launchpad import environment_setup as environment

MOTOR = "electric-motor-magnetics"
FINNEY_RECEIVER = "5DDLUnX2yicKLC1T5PN7bkwgU51buJt93XQFV1giqhDsGUTk"
#: (Challenge, version) -> its 116 door
FINNEY_DOORS = {
    ("f08-ribbed-bracket", "2.1"): "https://rb-door-116.carbonphysics.ai",
    ("ai-chip-cooling", "1.1"): "https://chip-cooling-door-116.carbonphysics.ai",
    (MOTOR, "1.10"): "https://motor-door-116.carbonphysics.ai",
}


def _entry(challenge, version):
    return {
        "network": "finney",
        "netuid": 116,
        "challenge": challenge,
        "version": version,
        "intake_url": FINNEY_DOORS[(challenge, version)],
        "receiver_hotkey": FINNEY_RECEIVER,
    }


def test_the_list_names_the_three_launch_exams_on_finney_116_exactly():
    document = json.loads(environment.PUBLISHED_ENDPOINTS.read_bytes())
    finney = [e for e in document["endpoints"] if e["network"] == "finney"]
    assert finney == [_entry(*key) for key in FINNEY_DOORS]
    # the old 116 versions are retired: their doors now serve the relaunch versions
    shown = {(e["challenge"], e["version"]) for e in finney}
    for old in (
        ("f08-ribbed-bracket", "2.0"),
        ("ai-chip-cooling", "1.0"),
        (MOTOR, "1.9"),
        (MOTOR, "1.8"),
    ):
        assert old not in shown
    # the testnet entries: Motor's door closed when Motor 1.8 opened on 116 (owner rule, 13 Nov),
    # so three remain, all on netuid 567, and none names Motor
    testnet = [e for e in document["endpoints"] if e["network"] == "testnet"]
    assert len(testnet) == 3 and {e["netuid"] for e in testnet} == {567}
    assert MOTOR not in {e["challenge"] for e in testnet}


def test_every_entry_of_carbon_s_list_names_an_intake_version_this_checkout_serves():
    """A client skips an entry for a version it does not serve (RB launch sheet M2), so a typo in Carbon's own list
    is caught here, where the list is published, not by a miner whose list stops working.
    """
    served = {(c["id"], c["version"]) for c in environment.intake_challenges()}
    document = json.loads(environment.PUBLISHED_ENDPOINTS.read_bytes())
    for published in document["endpoints"]:
        assert (published["challenge"], published["version"]) in served, published


@pytest.fixture
def on(monkeypatch):
    def select(network, netuid):
        monkeypatch.setattr(models, "CARBON_NETWORK", network)
        monkeypatch.setattr(models, "CARBON_NETUID", netuid)
        return environment.published_endpoints()

    return select


def test_a_finney_116_miner_reads_only_the_finney_entries(on):
    published = on("finney", 116)
    assert published["problem"] is None
    expected = {}
    for challenge, version in FINNEY_DOORS:
        expected.setdefault(challenge, {})[version] = _entry(challenge, version)
    assert published["endpoints"] == expected


def test_a_testnet_miner_never_sees_the_finney_entries(on):
    published = on("testnet", 567)
    assert published["problem"] is None
    urls = {
        entry["intake_url"]
        for versions in published["endpoints"].values()
        for entry in versions.values()
    }
    assert not urls & set(FINNEY_DOORS.values())
    # a testnet miner is offered no Motor door: it closed when Motor opened on 116
    assert set(published["endpoints"]) == {
        "f08-ribbed-bracket",
        "chip-cold-plate",
        "f02",
    }
