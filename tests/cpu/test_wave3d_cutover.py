"""Public-safe unit tests for Wave 3D (`D6 1.1`, `D12 1.2`, `D11 1.2`, `Carbon-JAX v3.2`)."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import jax
import jax.numpy as jnp
import numpy as np
import pytest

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


@pytest.mark.parametrize(
    (
        "cid",
        "ver",
        "prev_ver",
        "n_in",
        "n_out",
        "solver_s",
        "ceil_s",
        "kit_slug",
        "tpl_slug",
        "train_rows",
    ),
    [
        (
            "package-warpage-tim-mechanics",
            "1.1",
            "1.0",
            15,
            14,
            2100,
            0.0025,
            "package-warpage-tim-mechanics-1.1",
            "package-warpage-tim-mechanics-template-1.1",
            216,
        ),
        (
            "cross-roller-bearing-tilt-contact",
            "1.2",
            "1.1",
            19,
            16,
            2400,
            0.0025,
            "cross_roller_bearing_tilt_contact_1_2",
            "bearing-template-1.2",
            216,
        ),
        (
            "rack-cdu-manifold-uqd-maldistribution",
            "1.2",
            "1.1",
            19,
            18,
            2100,
            0.0025,
            "rack_cdu_manifold_uqd_maldistribution_1_2",
            "manifold-template-1.2",
            216,
        ),
    ],
)
def test_wave3d_specs_registries_and_starter_envelopes(
    cid: str,
    ver: str,
    prev_ver: str,
    n_in: int,
    n_out: int,
    solver_s: int,
    ceil_s: float,
    kit_slug: str,
    tpl_slug: str,
    train_rows: int,
) -> None:
    for priv in (
        "scripts/dev/warpage11",
        "scripts/dev/bearing12",
        "scripts/dev/manifold12",
    ):
        assert not (ROOT / priv).exists(), priv

    sp = spec_for(cid, ver)
    assert isinstance(sp, ComponentSpec)
    assert (sp.n_inputs, sp.n_outputs, sp.n_trust) == (n_in, n_out, n_out)
    assert abs(sp.latency_cpu_ms - 2.5) < 1e-12
    assert abs(sp.oob_nan_margin - 0.15) < 1e-12
    assert sp.dtype == "float64"
    assert sp.max_nodes == 800
    assert sp.float_const_bytes_max == 1024
    assert sp.forbid_sub32_float_consts is True

    assert speed_gate.solver_seconds(cid, ver) == solver_s
    assert abs(speed_gate.ceiling_seconds(cid, ver) - ceil_s) < 1e-12
    entry = version_registry.entry(cid, ver)
    assert entry.predecessor == prev_ver
    pub = published_exam.for_version(cid, ver)
    assert pub is not None
    assert pub["speed_gate"]["ceiling_seconds_per_design"] == ceil_s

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

    # Enforce strict door-path graph_docs=docs static budget check (closes PUBLIC-PREFLIGHT-CONST-COUNT-GAP)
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
