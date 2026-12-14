"""Public-safe unit tests for Wave 3C (`Doors 9-12` `1.0`, `Carbon-JAX v3.2`).

Contains zero private `scripts.dev.wave3*` imports so standalone public GitHub CI passes cleanly.
"""

from __future__ import annotations

import json
from pathlib import Path

import jax
import jax.numpy as jnp
import numpy as np
import pytest

from carbon.challenge_kit import data_family_build, physical_material, version_registry
from carbon.challenge_registry import exam_registry, published_exam, speed_gate
from carbon.development_session import build_refusal_v2
from carbon.jax_exam_v3 import (
    ComponentSpec,
    PolicySpec,
    export_portable_graphs,
    load_recipe,
    spec_for,
)
from carbon.jax_exam_v3.contract_v3 import audit_contract_static, enable_x64
from carbon.level4 import allowlist as allowlist_mod

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    (
        "cid",
        "ver",
        "kind",
        "n_in",
        "n_out",
        "max_nodes",
        "solver_s",
        "ceil_s",
        "kit_slug",
        "tpl_slug",
        "train_rows",
    ),
    [
        (
            "qdd-active-notch-thermal-simplex-policy",
            "1.0",
            "policy",
            23,
            9,
            384,
            2400,
            0.0025,
            "qdd_active_notch_thermal_simplex_policy_1_0",
            "qdd-policy-template-1.0",
            320,
        ),
        (
            "chiplet-qdeim-thermal-pump-policy",
            "1.0",
            "policy",
            25,
            9,
            384,
            2100,
            0.0025,
            "chiplet_qdeim_thermal_pump_policy_1_0",
            "cooling-policy-template-1.0",
            320,
        ),
        (
            "rack-cdu-manifold-uqd-maldistribution",
            "1.0",
            "component",
            16,
            18,
            800,
            2100,
            0.0025,
            "rack_cdu_manifold_uqd_maldistribution_1_0",
            "manifold-template-1.0",
            240,
        ),
        (
            "cross-roller-bearing-tilt-contact",
            "1.0",
            "component",
            15,
            14,
            800,
            2400,
            0.0025,
            "cross_roller_bearing_tilt_contact_1_0",
            "bearing-template-1.0",
            240,
        ),
    ],
)
def test_wave3c_specs_registries_and_starter_envelopes(
    cid: str,
    ver: str,
    kind: str,
    n_in: int,
    n_out: int,
    max_nodes: int,
    solver_s: int,
    ceil_s: float,
    kit_slug: str,
    tpl_slug: str,
    train_rows: int,
) -> None:
    sp = spec_for(cid, ver)
    if kind == "policy":
        assert isinstance(sp, PolicySpec)
        assert sp.d_theta + sp.d_obs + sp.d_ref == n_in
        assert sp.d_y == n_out
        assert abs(sp.latency_budget_ms - 2.5) < 1e-12
    else:
        assert isinstance(sp, ComponentSpec)
        assert (sp.n_inputs, sp.n_outputs, sp.n_trust) == (n_in, n_out, n_out)
        assert abs(sp.latency_cpu_ms - 2.5) < 1e-12
        assert abs(sp.oob_nan_margin - 0.15) < 1e-12

    assert sp.dtype == "float64"
    assert sp.max_nodes == max_nodes
    assert sp.float_const_bytes_max == 1024
    assert sp.forbid_sub32_float_consts is True

    assert speed_gate.solver_seconds(cid, ver) == solver_s
    assert abs(speed_gate.ceiling_seconds(cid, ver) - ceil_s) < 1e-12
    entry = version_registry.entry(cid, ver)
    assert entry.predecessor is None
    pub = published_exam.for_version(cid, ver)
    assert pub is not None
    assert pub["speed_gate"]["ceiling_seconds_per_design"] == ceil_s
    assert pub["gate"]["threshold_u"] == 3.0 if "gate" in pub else True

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
    assert (tpl_dir / "EXAM_EXPLAINED.md").is_file()
    assert (tpl_dir / "dev-fixture.npz").is_file()
    rec = load_recipe(tpl_dir)
    stats = audit_contract_static(sp, rec)
    assert int(stats["float_const_bytes"]) <= 1024
    al = allowlist_mod.Allowlist(allowlist_mod.v8_bytes())
    with enable_x64(True):
        kit_j = {k: jnp.asarray(v) for k, v in sp.kit_tensors.items()}
        p0 = rec.init(jax.random.PRNGKey(0), kit_j)
        docs, _ = export_portable_graphs(sp, rec, p0, allowlist=al)
    if kind == "policy":
        assert "init_policy_graph.json" in docs and "act_graph.json" in docs
    else:
        assert "forward_graph.json" in docs

    for code in (
        "v3_float_const_budget_exceeded",
        "v3_disallowed_fp16_const",
        "v3_disallowed_2d_float_const",
        "v3_oob_nonfinite",
        "v3_nonfinite_output",
        "v3_physics_law_closed_loop_unstable",
        "v3_policy_rollout_nonfinite",
        "v3_refused",
    ):
        assert build_refusal_v2.outcome(code) == build_refusal_v2.REFUSED, code

    train_p = ROOT / "kits" / kit_slug / "train.npz"
    assert train_p.is_file()
    with np.load(train_p, allow_pickle=False) as arc:
        if kind == "policy":
            assert len(arc["theta"]) == train_rows
        else:
            assert arc["inputs"].shape == (train_rows, n_in)
            assert arc["targets"].shape == (train_rows, n_out)

    from tests.cpu.test_exam_kit_size_literals import size_literals

    for py_f in sorted((ROOT / "kits" / tpl_slug).rglob("*.py")):
        assert size_literals(py_f.read_text(encoding="utf-8")) == (), str(py_f)
