"""Preflight counts a kit's inline constants the way the door does (v2 B9, Wave 3B).

The door builds the submitted Level-4 graph documents, and its static audit takes the larger of the jaxpr count and the
constants those documents list. A kit recipe loaded from Python carries no documents, so `preflight_kit` exports the
same portable graphs and counts them. These tests hold that export equal to every v3 starter's shipped envelope, and
show preflight refusing the over-budget case the door refuses.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import jax
import pytest

from carbon.jax_exam_v3 import auditor_v3, contract_v3, registry_v3
from carbon.level4 import staging

ROOT = Path(__file__).resolve().parents[2]


def _v3_starters() -> list[Path]:
    out = []
    for kit in sorted((ROOT / "kits").glob("*template*")):
        rec, env = kit / "recipe.json", kit / "source-envelope.json"
        if not (rec.is_file() and env.is_file()):
            continue
        ch = json.loads(rec.read_text(encoding="utf-8"))["challenge"]
        if registry_v3.serves_v3(ch["id"], ch["version"], allow_retired=True):
            out.append(kit)
    return out


STARTERS = _v3_starters()


def _counts(spec, docs) -> tuple[int, int]:
    return contract_v3._l4_docs_const_bytes(
        docs,
        int(spec.np_dtype.itemsize),
        bool(getattr(spec, "forbid_sub32_float_consts", False)),
        [],
    )


def _spec(kit: Path):
    ch = json.loads((kit / "recipe.json").read_text(encoding="utf-8"))["challenge"]
    return registry_v3.spec_for(ch["id"], ch["version"], allow_retired=True)


def test_the_repository_ships_v3_starters():
    assert len(STARTERS) >= 8


@pytest.mark.parametrize("kit", STARTERS, ids=lambda k: k.name)
def test_preflight_export_lists_the_same_constants_as_the_shipped_envelope(kit):
    spec = _spec(kit)
    _digest, _manifest, files = staging.from_envelope(
        json.loads((kit / "source-envelope.json").read_text(encoding="utf-8"))
    )
    shipped = {d: json.loads(b) for d, b in files.items()}
    recipe = contract_v3.load_recipe(kit)
    with contract_v3.enable_x64(spec.dtype == "float64"):
        params = recipe.init(
            jax.random.PRNGKey(0), contract_v3.build_kit_jax(spec.kit_tensors)
        )
        exported, _ = contract_v3.export_portable_graphs(spec, recipe, params)
    assert _counts(spec, exported) == _counts(spec, shipped)


def test_preflight_refuses_listed_constants_over_the_budget(monkeypatch):
    # the smallest starter's own listed constants against a budget one byte under them: preflight must refuse
    # with the door's code, as the door's static audit does
    kit = next(k for k in STARTERS if (k / "recipe.json").is_file())
    spec = _spec(kit)
    recipe = contract_v3.load_recipe(kit)
    with contract_v3.enable_x64(spec.dtype == "float64"):
        params = recipe.init(
            jax.random.PRNGKey(0), contract_v3.build_kit_jax(spec.kit_tensors)
        )
        exported, _ = contract_v3.export_portable_graphs(spec, recipe, params)
    listed, _ = _counts(spec, exported)
    assert listed > 0
    tight = dataclasses.replace(spec, float_const_bytes_max=listed - 1)
    monkeypatch.setattr(auditor_v3._t, "train_v3", _refuse_training)
    rep = auditor_v3.preflight_kit(tight, kit)
    assert "v3_float_const_budget_exceeded" in rep["errors"]
    assert rep["budgets"]["float_const_bytes"] >= listed


def _refuse_training(*_a, **_k):
    raise contract_v3.ContractV3Refused("v3_test_no_training")
