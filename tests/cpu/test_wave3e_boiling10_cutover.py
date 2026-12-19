"""Public-safe unit tests for Wave 3E (`Door 10 boiling10`: `two-phase-microchannel-boiling-coldplate@1.0`)."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import jax
import jax.numpy as jnp
import numpy as np

from carbon.challenge_kit import data_family_build, physical_material, version_registry
from carbon.challenge_registry import exam_registry, published_exam, speed_gate
from carbon.development_session.construction_recipe import ConstructionRecipe
from carbon.jax_exam_v3 import (
    ComponentSpec,
    auditor_v3,
    export_portable_graphs,
    load_recipe,
    spec_for,
)
from carbon.jax_exam_v3.contract_v3 import audit_contract_static, enable_x64
from carbon.level4 import allowlist as allowlist_mod
from tests.cpu.test_exam_kit_size_literals import size_literals

ROOT = Path(__file__).resolve().parents[2]


def test_wave3e_boiling10_spec_registries_and_starter_envelope() -> None:
    cid = "two-phase-microchannel-boiling-coldplate"
    ver = "1.0"
    n_in, n_out = 18, 16
    kit_slug = "two-phase-microchannel-boiling-coldplate-1.0"
    tpl_slug = "boiling-template-1.0"
    train_rows = 216

    assert not (ROOT / "scripts/dev/boiling10").exists()

    sp = spec_for(cid, ver)
    assert isinstance(sp, ComponentSpec)
    assert (sp.n_inputs, sp.n_outputs, sp.n_trust) == (n_in, n_out, n_out)
    assert abs(sp.latency_cpu_ms - 2.5) < 1e-12
    assert abs(sp.oob_nan_margin - 0.15) < 1e-12
    assert sp.dtype == "float64"
    assert sp.max_nodes == 800
    assert sp.float_const_bytes_max == 1024
    assert sp.forbid_sub32_float_consts is True

    assert speed_gate.solver_seconds(cid, ver) == 2100
    assert abs(speed_gate.ceiling_seconds(cid, ver) - 0.0025) < 1e-12
    entry = version_registry.entry(cid, ver)
    assert entry.predecessor is None
    pub = published_exam.for_version(cid, ver)
    assert pub is not None
    assert pub["speed_gate"]["ceiling_seconds_per_design"] == 0.0025

    crown_doc = json.loads(
        (ROOT / "scripts/validator_host_classes/crown_official_score.json").read_text(
            encoding="utf-8"
        )
    )
    crown_row = crown_doc["versions"][f"{cid} {ver}"]
    assert crown_row["minimum_total"] == 0.05
    assert crown_row["baseline_floor"] == 0.0
    assert crown_row["margin"] == 0.0086

    facts_pin = exam_registry.require(cid, ver, "build")["facts"]
    checked = data_family_build.read_facts(facts_pin)
    assert len(checked["inputs"]) == n_in
    assert len(checked["outputs"]) == n_out
    assert physical_material.is_registered(cid, ver)
    mat = physical_material.bundle_material(cid, ver)
    assert (
        mat["challenge_key"].challenge_id == cid and mat["challenge_key"].version == ver
    )

    tpl_dir = ROOT / "kits" / tpl_slug
    assert (tpl_dir / "source-envelope.json").is_file()
    assert (tpl_dir / "recipe.json").is_file()
    assert (tpl_dir / "SPEC.md").is_file()
    assert (tpl_dir / "README.md").is_file()
    assert not (tpl_dir / "EXAM_EXPLAINED.md").exists()
    assert (tpl_dir / "dev-fixture.npz").is_file()
    _ = ConstructionRecipe.from_dict(
        json.loads((tpl_dir / "recipe.json").read_text(encoding="utf-8"))
    )

    rec = load_recipe(tpl_dir)
    al = allowlist_mod.Allowlist(allowlist_mod.v8_bytes())
    with enable_x64(True):
        kit_j = {k: jnp.asarray(v) for k, v in sp.kit_tensors.items()}
        p0 = rec.init(jax.random.PRNGKey(0), kit_j)
        docs, _ = export_portable_graphs(sp, rec, p0, allowlist=al)
    assert "forward_graph.json" in docs

    door_stats = audit_contract_static(sp, dataclasses.replace(rec, graph_docs=docs))
    assert int(door_stats["float_const_bytes"]) <= 1024
    assert int(door_stats["n_nodes"]) <= 800

    pf = auditor_v3.preflight_kit(sp, str(tpl_dir / "recipe_v3.json"))
    assert pf["ok"] is True, pf.get("errors")

    train_p = ROOT / "kits" / kit_slug / "train.npz"
    with np.load(train_p, allow_pickle=False) as arc:
        assert set(arc.files) == {"inputs", "targets"}
        assert arc["inputs"].shape == (train_rows, n_in)
        assert arc["targets"].shape == (train_rows, n_out)

    for py_f in sorted(tpl_dir.rglob("*.py")):
        assert size_literals(py_f.read_text(encoding="utf-8")) == (), str(py_f)
