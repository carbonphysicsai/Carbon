"""Prospective served ConstructionRecipe identity, separate from Strategy 1.0.

Only registered public DEVELOPMENT material can reach this contract. It
identifies what a validator adapter may parse and build; it carries no Score
Pack, exam qualification, promotion or network authority. Historical
family/backbone contracts remain in ``capability_registry.CONTRACTS``.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Literal

from carbon.development_session.construction_recipe import SCHEMA as RECIPE_SCHEMA

SCHEMA = "carbon.served-construction-recipe-contract.v1"
#: The evidence label of every named scope.
_LABELS = {
    "PUBLIC_SYNTHETIC_DEVELOPMENT_ONLY": "DEVELOPMENT_PUBLIC_SYNTHETIC",
    "PUBLIC_BATTERY_DEVELOPMENT_ONLY": "DEVELOPMENT_PUBLIC_BATTERY",
    "PUBLIC_PHYSICAL_DEVELOPMENT_ONLY": "DEVELOPMENT_PUBLIC_PHYSICAL",
    "PUBLIC_F08_DEVELOPMENT_ONLY": "DEVELOPMENT_PUBLIC_PHYSICAL",
    "PUBLIC_F02_DEVELOPMENT_ONLY": "DEVELOPMENT_PUBLIC_PHYSICAL",
}
#: A physics family registered by data names its own public development scope in its facts, in this form (the data
#: family build's own check, `data_family_build`); its evidence is public physical development material, as F08's and
#: F02's (miner-ux 8682 J2; release 9318: a new family's door start refused its scope). Anything else stays refused.
_FAMILY_SCOPE = re.compile(r"PUBLIC_[A-Z0-9_]+_DEVELOPMENT_ONLY")


@dataclass(frozen=True)
class RemoteStageAttachment:
    """Trusted local attachment routing; absent from the public contract."""

    state_name: str
    connection_route: Literal["DIRECT_DEVELOPMENT", "SIGNED_RESEARCH"]


@dataclass(frozen=True)
class ServedRecipeContract:
    challenge_id: str
    version: str
    construction_kit: dict
    allowlist_digest: str
    scope: str = "PUBLIC_SYNTHETIC_DEVELOPMENT_ONLY"
    remote_stage_attachment: RemoteStageAttachment | None = None

    @property
    def evidence_label(self) -> str:
        if self.scope in _LABELS:
            return _LABELS[self.scope]
        if type(self.scope) is str and _FAMILY_SCOPE.fullmatch(self.scope):
            return "DEVELOPMENT_PUBLIC_PHYSICAL"
        raise ValueError("served recipe scope is unregistered")

    @property
    def document(self) -> dict:
        return {
            "schema": SCHEMA,
            "challenge": {"id": self.challenge_id, "version": self.version},
            "recipe_schema": RECIPE_SCHEMA,
            "construction_kit": dict(self.construction_kit),
            "allowlist_digest": self.allowlist_digest,
            "scope": self.scope,
            "score_pack": None,
        }

    @property
    def digest(self) -> str:
        body = json.dumps(
            self.document, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
        return "sha256:" + hashlib.sha256(body).hexdigest()


def registered(challenge_id: str, version: str) -> ServedRecipeContract:
    """Select only exact public material for the two registered Challenges."""
    from carbon.battery import challenge as battery_challenge
    from carbon.battery.construction_bundle_material import (
        bundle_material as battery_bundle_material,
    )
    from carbon.challenge_kit import physical_material
    from carbon.challenge_kit.synthetic_linear_field_2d import bundle_material_v5

    if (challenge_id, version) == ("synthetic-linear-field-2d", "1.3"):
        material = bundle_material_v5()
        attachment = RemoteStageAttachment("remote-stage-v1.3", "DIRECT_DEVELOPMENT")
    elif (challenge_id, version) == (
        battery_challenge.CHALLENGE.challenge_id,
        battery_challenge.CHALLENGE.version,
    ):
        material = battery_bundle_material()
        attachment = RemoteStageAttachment(
            "remote-stage-battery-v1.0", "SIGNED_RESEARCH"
        )
    elif challenge_id == battery_challenge.CHALLENGE.challenge_id and version in (
        "2.0",
        "2.1",
        "2.2",
    ):
        # The step-2 version (STEP2_BATCH_VERSIONS_20261020), 2.1 (allowlist
        # v7) and the catalog version 2.2 (2.1 plus the backbone catalog), each
        # its own served material.
        from carbon.battery.construction_bundle_material import versioned_material

        material = versioned_material(version)
        attachment = RemoteStageAttachment(
            "remote-stage-battery-v" + version, "SIGNED_RESEARCH"
        )
    elif physical_material.is_registered(challenge_id, version):
        material = physical_material.bundle_material(challenge_id, version)
        attachment = RemoteStageAttachment(
            "remote-stage-" + challenge_id + "-v" + version, "SIGNED_RESEARCH"
        )
    else:
        raise LookupError("served_recipe_contract_not_registered")
    kit = material["construction_kit"]
    if (kit["id"], kit["version"]) != (challenge_id, version):
        raise RuntimeError("registered recipe material identity changed")
    return ServedRecipeContract(
        challenge_id,
        version,
        dict(kit),
        material["allowlist_digest"],
        material["disclosure"]["scope"],
        remote_stage_attachment=attachment,
    )
