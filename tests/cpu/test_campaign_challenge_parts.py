"""Every implemented campaign's research composition builds (BUG
MOTOR_COOLING_EMPTY_STRATA_20261020).

Motor and Cooling passed `()` as their measurement contract's stratum
applicability, which the measurement layer refuses (it requires at least one
binding), so a Graphite launch on either stopped at `run` before any model
call, on every base. No test built their `challenge_parts()`; this one builds
every implemented campaign's, from the registry, so a new campaign cannot be
missed, and composes its research service as a launch does.
"""

from __future__ import annotations

import importlib
import inspect
from types import SimpleNamespace

import pytest
from test_lp_prod_research_tools import ledger

from carbon.challenge_registry.campaigns import implemented_campaigns
from carbon.development_session import research_service
from carbon.direct_campaign import registered
from carbon.measurement import model as m

CAMPAIGNS = implemented_campaigns()


def _research(campaign):
    return importlib.import_module(
        campaign.compose.__module__.rsplit(".", 1)[0] + ".research"
    )


def _parts(campaign):
    key = (campaign.key.challenge_id, campaign.key.version)
    served = registered.keys()
    if key in served:
        # a version registered by rows runs the shared direct campaign on its own spec: no module of its own
        from carbon.direct_campaign import research as shared

        return shared.challenge_parts(registered.spec_for(*key), key[1])
    research = _research(campaign)
    # Motor builds each registered version's parts (1.0, and 1.2 the catalog).
    takes_version = "version" in inspect.signature(research.challenge_parts).parameters
    return (
        research.challenge_parts(campaign.key.version)
        if takes_version
        else research.challenge_parts()
    )


def test_the_registry_lists_battery_motor_and_cooling():
    ids = {campaign.key.challenge_id for _, campaign in CAMPAIGNS}
    assert {
        "battery-fastcharge-ageing-development-v1",
        "electric-motor-magnetics",
        "chip-cold-plate",
    } <= ids


@pytest.mark.parametrize(
    "campaign", [c for _, c in CAMPAIGNS], ids=lambda c: c.key.challenge_id
)
def test_each_campaign_builds_its_parts_and_composes(campaign, tmp_path):
    parts = _parts(campaign)
    assert parts.key == campaign.key
    contract = parts.measurements
    assert type(contract) is m.MeasurementContract
    assert len(contract.stratum_applicability) >= 1
    for binding in contract.stratum_applicability:
        assert binding.stratum_ref.challenge_key == campaign.key
    composition = research_service.compose_research_service(
        parts,
        root=tmp_path / "tasks",
        ledger=ledger(tmp_path / "ledger"),
        owner="alice",
        image=SimpleNamespace(),
        public_material=lambda *a: None,
        practice=SimpleNamespace(),
    )
    composition.tasks.close()
