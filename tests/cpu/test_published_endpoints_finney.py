"""The published endpoints list carries all 8 active SN116 Carbon-JAX v3 / v3.2 doors (plus 3 handover redirect doors)
on finney subnet 116 beside the 3 testnet entries on subnet 567.
"""

from __future__ import annotations

import json

import pytest

from carbon.chain import models
from scripts.dev.miner_launchpad import environment_setup as environment

MOTOR = "electric-motor-magnetics"
FINNEY_RECEIVER = "5DDLUnX2yicKLC1T5PN7bkwgU51buJt93XQFV1giqhDsGUTk"
#: (Challenge, version) -> its 116 door (8 active doors + 3 prior-version handover redirect doors)
FINNEY_DOORS = {
    ("ai-coldplate-nextstate-twin", "1.2"): "https://coldplate-1-2.carbonphysics.ai",
    (
        "sic-power-inverter-electrothermal-busbar",
        "1.0",
    ): "https://sic-1-0.carbonphysics.ai",
    ("f08-ribbed-bracket", "2.3"): "https://rb-2-3.carbonphysics.ai",
    (MOTOR, "1.13"): "https://motor-1-13.carbonphysics.ai",
    ("cowos-pinfin-jet-coldplate", "1.1"): "https://cowos-1-1.carbonphysics.ai",
    ("package-warpage-tim-mechanics", "1.1"): "https://warpage-1-1.carbonphysics.ai",
    (
        "strainwave-flexspline-mechanics",
        "1.0",
    ): "https://flexspline-1-0.carbonphysics.ai",
    (
        "qdd-3d-endwinding-and-ac-slot-eddy",
        "1.0",
    ): "https://endwinding-1-0.carbonphysics.ai",
    (
        "qdd-active-notch-thermal-simplex-policy",
        "1.1",
    ): "https://qdd-policy-1-1.carbonphysics.ai",
    (
        "two-phase-microchannel-boiling-coldplate",
        "1.0",
    ): "https://boiling-1-0.carbonphysics.ai",
    (
        "rack-cdu-manifold-uqd-maldistribution",
        "1.2",
    ): "https://manifold-1-2.carbonphysics.ai",
    (
        "cross-roller-bearing-tilt-contact",
        "1.2",
    ): "https://bearing-1-2.carbonphysics.ai",
    (
        "cycloidal-gear-tooth-elastohydrodynamic-contact",
        "1.0",
    ): "https://cycloidal-1-0.carbonphysics.ai",
    (
        "high-speed-centrifugal-refrigerant-impeller",
        "1.0",
    ): "https://impeller-1-0.carbonphysics.ai",
    (
        "bolted-flange-contact-fretting-mechanics",
        "1.0",
    ): "https://flange-1-0.carbonphysics.ai",
    (
        "dripless-quick-disconnect-poppet-cavitation",
        "1.0",
    ): "https://uqd-1-0.carbonphysics.ai",
    (
        "evtol-dclink-film-capacitor-ripple-thermal",
        "1.1",
    ): "https://dclink-1-1.carbonphysics.ai",
    (
        "evtol-dclink-film-capacitor-ripple-thermal",
        "1.0",
    ): "https://dclink-1-0.carbonphysics.ai",
    (
        "sintered-ag-sic-die-attach-delamination",
        "1.0",
    ): "https://agdie-1-0.carbonphysics.ai",
    (
        "thermo-elastic-wafer-chuck-and-laser-optics",
        "1.0",
    ): "https://chuck-1-0.carbonphysics.ai",
    (
        "two-phase-vapor-chamber-wick-spreader",
        "1.0",
    ): "https://vapor-1-0.carbonphysics.ai",
    ("coupled-actuator-nextstate-twin", "2.0"): "https://actuator-2-0.carbonphysics.ai",
    (
        "chiplet-qdeim-thermal-pump-policy",
        "2.0",
    ): "https://cooling-policy-2-0.carbonphysics.ai",
    ("package-warpage-tim-mechanics", "1.0"): "https://warpage-1-0.carbonphysics.ai",
    (
        "rack-cdu-manifold-uqd-maldistribution",
        "1.1",
    ): "https://manifold-1-1.carbonphysics.ai",
    (
        "cross-roller-bearing-tilt-contact",
        "1.1",
    ): "https://bearing-1-1.carbonphysics.ai",
    ("cowos-pinfin-jet-coldplate", "1.0"): "https://cowos-1-0.carbonphysics.ai",
    (
        "qdd-active-notch-thermal-simplex-policy",
        "1.0",
    ): "https://qdd-policy-1-0.carbonphysics.ai",
    (
        "chiplet-qdeim-thermal-pump-policy",
        "1.0",
    ): "https://cooling-policy-1-0.carbonphysics.ai",
    (
        "rack-cdu-manifold-uqd-maldistribution",
        "1.0",
    ): "https://manifold-1-0.carbonphysics.ai",
    (
        "cross-roller-bearing-tilt-contact",
        "1.0",
    ): "https://bearing-1-0.carbonphysics.ai",
    ("ai-coldplate-nextstate-twin", "1.1"): "https://coldplate-1-1.carbonphysics.ai",
    ("coupled-actuator-nextstate-twin", "1.1"): "https://actuator-1-1.carbonphysics.ai",
    ("f08-ribbed-bracket", "2.2"): "https://rb-2-2.carbonphysics.ai",
    (MOTOR, "1.12"): "https://motor-1-12.carbonphysics.ai",
    ("ai-coldplate-nextstate-twin", "1.0"): "https://coldplate-1-0.carbonphysics.ai",
    ("coupled-actuator-nextstate-twin", "1.0"): "https://actuator-1-0.carbonphysics.ai",
    (MOTOR, "1.11"): "https://motor-1-11.carbonphysics.ai",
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


def test_the_list_names_the_eight_active_and_three_redirect_exams_on_finney_116_exactly():
    document = json.loads(environment.PUBLISHED_ENDPOINTS.read_bytes())
    finney = [e for e in document["endpoints"] if e["network"] == "finney"]
    assert finney == [_entry(*key) for key in FINNEY_DOORS]
    shown = {(e["challenge"], e["version"]) for e in finney}
    for old in (
        ("f08-ribbed-bracket", "2.0"),
        ("f08-ribbed-bracket", "2.1"),
        ("ai-chip-cooling", "1.0"),
        ("ai-chip-cooling", "1.1"),
        (MOTOR, "1.9"),
        (MOTOR, "1.10"),
        (MOTOR, "1.8"),
    ):
        assert old not in shown
    testnet = [e for e in document["endpoints"] if e["network"] == "testnet"]
    assert len(testnet) == 3 and {e["netuid"] for e in testnet} == {567}
    assert MOTOR not in {e["challenge"] for e in testnet}


def test_every_entry_of_carbon_s_list_names_an_intake_version_this_checkout_serves():
    """Every entry in published_endpoints.json must resolve to an intake version served by this checkout."""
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
    assert set(published["endpoints"]) == {
        "f08-ribbed-bracket",
        "chip-cold-plate",
        "f02",
    }
