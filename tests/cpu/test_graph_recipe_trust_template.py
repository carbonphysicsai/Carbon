"""The graph recipe template of a trust version declares self-trust (review-c 11576 A, 11630; owner TRUST-REQUIRED-3EXAMS).

Claims:
1. A version whose adapter block offers a trust interface gets a template that DECLARES it: the output binds
   `trust_declaration_digest` of the kit's interface and the TRAIN use holds rows back (`TRUST_TEMPLATE_TRAIN_FRACTION`
   in (0, 1)), and that recipe binds where trust is offered and is refused where it is not.
2. Every other version keeps the base form, byte for byte as before: its own interface digest at train_fraction 1.0.
3. Every served graph route v2 version's template, filled with a graph digest, BINDS against its own registered kit
   with the registry's own trust decision (the template a miner is shown is one the door accepts).

The kits and blocks of claims 1 and 2 are synthetic fixtures; claim 3 reads the real registry.
"""

from __future__ import annotations

import pytest
import registry_rows

from carbon.challenge_kit import physical_material, version_registry
from carbon.development_session import construction_recipe as cr
from carbon.development_session import graph_adapters

GRAPH = "sha256:" + "0" * 64
KIT = {
    "id": "synthetic-challenge",
    "version": "9.9",
    "train_digest": "sha256:" + "1" * 64,
    "interface_digest": "sha256:" + "2" * 64,
    "construction_limits_digest": "sha256:" + "3" * 64,
}
BLOCK = {"train_use_dataset": "synthetic-train", "output_format": "synthetic-format"}


def _template(monkeypatch, block):
    monkeypatch.setattr(graph_adapters, "adapter_block", lambda *_: dict(block))
    monkeypatch.setattr(physical_material, "construction_kit", lambda *_: dict(KIT))
    return graph_adapters.graph_recipe(KIT["id"], KIT["version"], GRAPH)


def _bind(value, offers):
    return cr.bind_recipe(
        value,
        challenge_id=KIT["id"],
        challenge_version=KIT["version"],
        train_digest=KIT["train_digest"],
        interface_digest=KIT["interface_digest"],
        construction_limits_digest=KIT["construction_limits_digest"],
        offers_self_trust=offers,
    )


def test_a_trust_version_s_template_declares_self_trust_and_binds(monkeypatch):
    value = _template(monkeypatch, {**BLOCK, "trust": {"outputs": 3}})
    assert value["output"]["interface_digest"] == cr.trust_declaration_digest(
        KIT["interface_digest"]
    )
    fraction = value["procedure"]["train_use"]["train_fraction"]
    assert fraction == graph_adapters.TRUST_TEMPLATE_TRAIN_FRACTION
    assert 0.0 < fraction < 1.0
    recipe = _bind(value, True)
    assert recipe.declares_self_trust
    with pytest.raises(cr.RecipeRefused, match="construction_recipe_output_invalid"):
        _bind(value, False)


def test_every_other_version_keeps_the_base_form(monkeypatch):
    value = _template(monkeypatch, BLOCK)
    assert value["output"]["interface_digest"] == KIT["interface_digest"]
    assert value["procedure"]["train_use"]["train_fraction"] == 1.0
    assert not _bind(value, False).declares_self_trust


@pytest.mark.parametrize(
    "key",
    sorted(
        k
        for k in version_registry.keys(graph_adapter="v2")
        if registry_rows.served_version(k)
    ),
)
def test_every_served_v2_template_binds_against_its_own_kit(key):
    cid, version = key
    kit = physical_material.construction_kit(cid, version)
    value = graph_adapters.graph_recipe(cid, version, GRAPH)
    recipe = cr.bind_recipe(
        value,
        challenge_id=cid,
        challenge_version=version,
        train_digest=kit["train_digest"],
        interface_digest=kit["interface_digest"],
        construction_limits_digest=kit["construction_limits_digest"],
    )
    assert recipe.declares_self_trust == (
        "trust" in graph_adapters.adapter_block(cid, version)
    )
