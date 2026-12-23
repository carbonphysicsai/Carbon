"""Public-safe unit tests for Slot 8 (`cycloidal10`: `cycloidal-gear-tooth-elastohydrodynamic-contact@1.0`)."""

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
from carbon.challenge_validator import coldkey_waiting
from carbon.development_session.construction_recipe import ConstructionRecipe
from carbon.jax_exam_v3 import (
    ComponentSpec,
    ContractV3Refused,
    auditor_v3,
    export_portable_graphs,
    load_recipe,
    spec_for,
)
from carbon.jax_exam_v3.contract_v3 import audit_contract_static, enable_x64
from carbon.level4 import allowlist as allowlist_mod
from carbon.scoring.v3_plugins import cycloidal_1_0_v3
from tests.cpu.test_exam_kit_size_literals import size_literals

ROOT = Path(__file__).resolve().parents[2]
CID = "cycloidal-gear-tooth-elastohydrodynamic-contact"
VER = "1.0"


def test_cycloidal_1_0_spec_registries_and_plugin() -> None:
    n_in, n_out = 18, 16
    assert not (ROOT / "scripts/dev/cycloidal10").exists()
    assert not hasattr(cycloidal_1_0_v3, "dispatch")

    sp = spec_for(CID, VER)
    assert isinstance(sp, ComponentSpec)
    assert (sp.n_inputs, sp.n_outputs, sp.n_trust) == (n_in, n_out, n_out)
    assert sp.cont_indices == tuple(range(17))
    assert sp.disc_indices == (17,)
    assert abs(sp.latency_cpu_ms - 2.5) < 1e-12
    assert abs(sp.oob_nan_margin - 0.15) < 1e-12
    assert len(sp.oob_positivity_floors) == 17
    assert sp.dtype == "float64"
    assert sp.max_nodes == 800
    assert sp.float_const_bytes_max == 1024
    assert sp.forbid_sub32_float_consts is True
    assert "cycloid_steel_lube_table" in sp.kit_tensors
    assert sp.kit_tensors["cycloid_steel_lube_table"].shape == (3, 6)
    assert sum(arr.nbytes for arr in sp.kit_tensors.values()) <= 4096
    assert len(sp.ports) == 4
    assert {p["name"] for p in sp.ports} == {
        "em_drive_wrench_in",
        "bearing_tilt_thermal_in",
        "reducer_joint_sensor_out",
        "housing_thermal_out",
    }

    assert speed_gate.solver_seconds(CID, VER) == 2400
    assert abs(speed_gate.ceiling_seconds(CID, VER) - 0.0025) < 1e-12
    entry = version_registry.entry(CID, VER)
    assert entry.predecessor is None
    pub = published_exam.for_version(CID, VER)
    assert pub is not None
    assert pub["speed_gate"]["ceiling_seconds_per_design"] == 0.0025

    crown_doc = json.loads(
        (ROOT / "scripts/validator_host_classes/crown_official_score.json").read_text(
            encoding="utf-8"
        )
    )
    crown_row = crown_doc["versions"][f"{CID} {VER}"]
    assert crown_row["minimum_total"] == 0.05
    assert crown_row["baseline_floor"] == 0.0
    assert crown_row["margin"] == 0.0086
    assert crown_row["records"] == "all"
    assert coldkey_waiting.rule_for(CID, VER) == (1, "hotkey")

    facts_pin = exam_registry.require(CID, VER, "build")["facts"]
    checked = data_family_build.read_facts(facts_pin)
    assert len(checked["inputs"]) == n_in
    assert len(checked["outputs"]) == n_out
    assert checked["facts"]["unit_labels"]["pct"] == "percent"
    assert physical_material.is_registered(CID, VER)
    mat = physical_material.bundle_material(CID, VER)
    assert (
        mat["challenge_key"].challenge_id == CID and mat["challenge_key"].version == VER
    )

    class _ValidModel:
        def predict_batched(self, x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            tq, sp_rpm, sk = x[:, 6], x[:, 7], x[:, 8]
            tb, vi, rq = x[:, 9], x[:, 10], x[:, 12]
            pe, tl, kh, mn = x[:, 5], x[:, 14], x[:, 15], x[:, 16]
            load = tq * sk
            p_ehd = 0.8 + 0.002 * load + 0.1 * tl
            h_min = 0.2 + 0.0004 * sp_rpm + 0.003 * vi + 0.6 * mn - 0.001 * tb
            h_min = np.maximum(h_min, 0.05)
            lam = h_min / np.maximum(rq, 0.05)
            asp = 1.0 / (1.0 + np.exp(lam - 1.5))
            t_flash = tb + 12.0 + 0.08 * load + 20.0 * (1.0 - mn)
            tau_oct = 180.0 + 0.4 * load + 25.0 * tl
            l10 = np.maximum(1.0, 40.0 - 0.02 * load - 15.0 * rq)
            margin = np.maximum(0.2, 4.0 - 0.002 * load)
            ripple = 0.3 + 0.15 * pe
            k_tor = 8.0 + 4.0 * kh
            loss = 15.0 + 0.05 * load + 0.01 * sp_rpm
            p1 = tb + 4.0 + 0.01 * load
            p2 = tb + 2.0 + 0.008 * load
            strain = 50.0 + 0.6 * load
            accel = 1.2 + 0.05 * pe
            dipole = 0.05 * (p1 - p2)
            y = np.column_stack(
                [
                    p_ehd,
                    h_min,
                    lam,
                    asp,
                    t_flash,
                    tau_oct,
                    l10,
                    margin,
                    ripple,
                    k_tor,
                    loss,
                    p1,
                    p2,
                    strain,
                    accel,
                    dipole,
                ]
            )
            return y, np.ones_like(y) * 0.1

    rep = cycloidal_1_0_v3.check_laws(
        sp, _ValidModel(), np.zeros((0, n_in), dtype=np.float64)
    )
    assert rep["min_torque_pressure_gain_gpa"] > 0.0
    assert rep["min_speed_film_gain_um"] > 0.0

    class _BadModel:
        def predict_batched(self, x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            y = np.ones((len(x), n_out), dtype=np.float64)
            return y, y

    with pytest.raises(ContractV3Refused):
        cycloidal_1_0_v3.check_laws(
            sp, _BadModel(), np.zeros((0, n_in), dtype=np.float64)
        )


def test_cycloidal_1_0_starter_envelope_and_train() -> None:
    n_in, n_out = 18, 16
    kit_slug = "cycloidal-gear-tooth-elastohydrodynamic-contact-1.0"
    tpl_slug = "cycloidal-template-1.0"
    train_rows = 216

    sp = spec_for(CID, VER)
    kit_dir = ROOT / "kits" / kit_slug
    assert (kit_dir / "SPEC.md").is_file()
    assert (kit_dir / "README.md").is_file()
    assert not (kit_dir / "EXAM_EXPLAINED.md").exists()
    tpl_dir = ROOT / "kits" / tpl_slug
    assert (tpl_dir / "source-envelope.json").is_file()
    assert (tpl_dir / "recipe.json").is_file()
    assert (tpl_dir / "recipe_v3.json").is_file()
    assert (tpl_dir / "recipe_v3.py").is_file()
    assert (tpl_dir / "README.md").is_file()
    assert not (tpl_dir / "EXAM_EXPLAINED.md").exists()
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
