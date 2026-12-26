"""Public-safe black-box acceptance tests for Slot 3 (`uqd10`: `dripless-quick-disconnect-poppet-cavitation@1.0`)."""

from __future__ import annotations

import base64
import dataclasses
import json
import re
from pathlib import Path

import jax
import jax.numpy as jnp
import numpy as np
import pytest

from carbon.challenge_kit import data_family_build, physical_material, version_registry
from carbon.challenge_registry import exam_registry, published_exam, speed_gate
from carbon.challenge_validator import coldkey_waiting
from carbon.development_session.construction_recipe import ConstructionRecipe
from carbon.direct_campaign.contracts import UNIT_LABELS
from carbon.jax_exam_v3 import (
    ComponentSpec,
    ContractV3Refused,
    audit_model,
    auditor_v3,
    export_portable_graphs,
    load_recipe,
    spec_for,
    train_v3,
)
from carbon.jax_exam_v3.contract_v3 import audit_contract_static, enable_x64
from carbon.level4 import allowlist as allowlist_mod
from carbon.scoring.v3_plugins import uqd_1_0_v3
from tests.cpu.test_exam_kit_size_literals import size_literals

ROOT = Path(__file__).resolve().parents[2]
CID = "dripless-quick-disconnect-poppet-cavitation"
VER = "1.0"
KIT_DIR = ROOT / "kits" / "dripless-quick-disconnect-poppet-cavitation-1.0"
TPL_DIR = ROOT / "kits" / "uqd-template-1.0"
SNAKE_LABEL_RE = re.compile(r"\A[a-z][a-z0-9_]*\Z")


def _valid_uqd_model():
    class _ValidModel:
        def predict_batched(self, x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            db, q, ps, ms = x[:, 0], x[:, 6], x[:, 7], x[:, 9]
            dp = 4.0 + 1.8 * q * (18.0 / np.maximum(db, 6.0))
            cv = 0.25 + 0.14 * db
            void_p = np.clip(0.08 + 0.012 * q - 0.00014 * ps, 0.005, 0.92)
            choke = np.maximum(0.12, 3.8 - 0.045 * q + 0.004 * ps)
            lift = 1.5 + 0.04 * q
            incl = 1.0 + 0.35 * ms
            oring = np.clip(0.92 - 0.015 * ms, 0.08, 0.98)
            diss = 0.5 + 0.45 * q * dp * 0.02
            vm_g = 25.0 + 3.2 * ms
            vm_gr = 45.0 + 4.5 * ms
            tilt = 0.2 + 0.28 * ms
            erode = np.maximum(0.15, 4.5 - 0.05 * q + 0.004 * ps)
            p1 = 12.0 + 0.14 * ps
            p2 = 18.0 + 0.25 * ms
            p3 = 22.0 + 3.4 * ms
            p4 = 15.0 + 1.8 * q
            y = np.column_stack(
                [
                    dp,
                    cv,
                    void_p,
                    choke,
                    lift,
                    incl,
                    oring,
                    diss,
                    vm_g,
                    vm_gr,
                    tilt,
                    erode,
                    p1,
                    p2,
                    p3,
                    p4,
                ]
            )
            return y, np.ones_like(y) * 0.1

    return _ValidModel()


def test_uqd_1_0_spec_facts_and_registries() -> None:
    n_in, n_out = 18, 16
    assert not (ROOT / "solvers").exists()
    assert not (ROOT / "scripts/dev/uqd10").exists()
    assert not hasattr(uqd_1_0_v3, "dispatch")

    sp = spec_for(CID, VER)
    assert isinstance(sp, ComponentSpec)
    assert (sp.n_inputs, sp.n_outputs, sp.n_trust) == (n_in, n_out, n_out)
    assert sp.cont_indices == tuple(range(17))
    assert sp.disc_indices == (17,)
    assert sp.dtype == "float64"
    assert sp.max_nodes == 800
    assert sp.float_const_bytes_max == 1024
    assert sp.forbid_sub32_float_consts is True
    assert sp.param_bytes_max == 131_072
    assert abs(sp.latency_cpu_ms - 2.5) < 1e-12
    assert abs(sp.oob_nan_margin - 0.15) < 1e-12
    floors = dict(sp.oob_positivity_floors)
    expected_pos_indices = set(range(17)) - {14}
    assert set(floors) == expected_pos_indices
    assert 14 not in floors
    for idx in expected_pos_indices:
        lo = float(sp.bounds[idx][0])
        fl = float(floors[idx])
        assert 0.0 <= fl <= lo, (idx, fl, lo)
        if lo > 0.0:
            assert fl > 0.0, (idx, fl, lo)
    assert sp.output_weights == (*([1.0] * 14), 0.35, 0.35)
    assert sp.sigma_floor is not None and len(sp.sigma_floor) == n_out
    assert all(s > 0.0 for s in sp.sigma_floor)

    assert set(sp.kit_tensors) >= {"uqd_material_table", "x_mid", "x_span", "y_scale"}
    assert sp.kit_tensors["uqd_material_table"].shape == (3, 6)
    assert sum(arr.nbytes for arr in sp.kit_tensors.values()) <= 4096
    assert {p["name"] for p in sp.ports} == {
        "coolant_stream_in",
        "mechanical_coupling_in",
        "uqd_hydraulic_seal_out",
        "qdeim_strain_out",
    }

    assert speed_gate.solver_seconds(CID, VER) == 2400
    assert abs(speed_gate.ceiling_seconds(CID, VER) - 0.0025) < 1e-12
    ex_doc = json.loads(
        (ROOT / "carbon/challenge_registry/exam_registry.json").read_text(
            encoding="utf-8"
        )
    )
    assert "solver_seconds_per_design" not in ex_doc["exams"][f"{CID} {VER}"]

    entry = version_registry.entry(CID, VER)
    assert entry.predecessor is None
    pub = published_exam.for_version(CID, VER)
    assert pub is not None
    assert pub["speed_gate"]["ceiling_seconds_per_design"] == 0.0025
    assert set(pub) <= published_exam.ALLOWED_FIELDS
    assert "launching soon" not in json.dumps(pub).lower()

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
    unit_labels = checked["facts"].get("unit_labels", {})
    all_units = set(checked["input_units"] + checked["output_units"])
    assert unit_labels and set(unit_labels) <= all_units
    assert set(unit_labels).isdisjoint(UNIT_LABELS)
    assert all_units <= set(UNIT_LABELS) | set(unit_labels)
    assert all(SNAKE_LABEL_RE.fullmatch(lbl) for lbl in unit_labels.values())

    assert physical_material.is_registered(CID, VER)
    mat = physical_material.bundle_material(CID, VER)
    assert (
        mat["challenge_key"].challenge_id == CID and mat["challenge_key"].version == VER
    )


def test_uqd_1_0_plugin_extract_and_laws() -> None:
    sp = spec_for(CID, VER)
    x_arr = np.column_stack(
        [
            np.linspace(lo, hi, 8) if i != 17 else np.array([0, 1, 2, 0, 1, 2, 0, 1])
            for i, (lo, hi) in enumerate(sp.bounds)
        ]
    ).astype(np.float64)
    y_arr = np.ones((8, 16), dtype=np.float64)
    x_rec, y_rec = uqd_1_0_v3.extract_record(
        {
            "inputs": dict(zip(uqd_1_0_v3.INPUT_NAMES, x_arr[0], strict=True)),
            "outputs": dict(zip(uqd_1_0_v3.OUTPUT_NAMES, y_arr[0], strict=True)),
        }
    )
    assert np.allclose(x_rec, x_arr[0]) and np.allclose(y_rec, y_arr[0])

    rep = uqd_1_0_v3.check_laws(
        sp, _valid_uqd_model(), np.zeros((0, 18), dtype=np.float64)
    )
    assert rep["min_flow_dp_gain_kpa"] > 0.0
    assert rep["min_pressure_cav_suppression"] > 0.0
    assert rep["min_moment_tilt_gain_mrad"] > 0.0
    assert rep["min_bore_cv_gain"] > 0.0


@pytest.mark.parametrize(
    ("col", "bad_val"),
    [
        (2, 1.0),
        (6, 0.0),
        (0, 5.0),
        (10, 0.5),
        (1, 2.0),
    ],
)
def test_uqd_1_0_plugin_refuses_law_and_bound_violations(
    col: int, bad_val: float
) -> None:
    sp = spec_for(CID, VER)
    bad = _valid_uqd_model()
    orig_pb = bad.predict_batched

    def _corrupt(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        y, s = orig_pb(x)
        y[:, col] = bad_val
        return y, s

    bad.predict_batched = _corrupt  # type: ignore[method-assign]
    with pytest.raises(ContractV3Refused):
        uqd_1_0_v3.check_laws(sp, bad, np.zeros((0, 18), dtype=np.float64))


def _decode_source_envelope_forward_graph(tpl_dir: Path) -> dict:
    env_doc = json.loads((tpl_dir / "source-envelope.json").read_text(encoding="utf-8"))
    man_doc = json.loads(base64.b64decode(env_doc["manifest"]).decode("utf-8"))
    fwd_dig = man_doc["documents"]["forward"]
    return json.loads(base64.b64decode(env_doc["documents"][fwd_dig]).decode("utf-8"))


def test_uqd_1_0_starter_kit_train_practice_audit_and_export() -> None:
    sp = spec_for(CID, VER)
    assert not (TPL_DIR / "EXAM_EXPLAINED.md").exists()
    assert not (KIT_DIR / "EXAM_EXPLAINED.md").exists()

    for doc_path in [*KIT_DIR.rglob("*"), *TPL_DIR.rglob("*")]:
        if doc_path.is_file() and doc_path.suffix in (".md", ".json"):
            txt = doc_path.read_text(encoding="utf-8", errors="ignore")
            assert "launching soon" not in txt.lower(), str(doc_path)
            assert not re.search(r"30\s*%", txt), str(doc_path)
            assert ("tangent_" + "weight") not in txt, str(doc_path)

    _ = ConstructionRecipe.from_dict(
        json.loads((TPL_DIR / "recipe.json").read_text(encoding="utf-8"))
    )
    rec = load_recipe(TPL_DIR)
    al = allowlist_mod.Allowlist(allowlist_mod.v8_bytes())
    with enable_x64(True):
        kit_j = {k: jnp.asarray(v) for k, v in sp.kit_tensors.items()}
        p0 = rec.init(jax.random.PRNGKey(0), kit_j)
        docs, _ = export_portable_graphs(sp, rec, p0, allowlist=al)
    door_stats = audit_contract_static(sp, dataclasses.replace(rec, graph_docs=docs))
    assert int(door_stats["float_const_bytes"]) <= sp.float_const_bytes_max
    assert int(door_stats["n_nodes"]) <= sp.max_nodes

    pf = auditor_v3.preflight_kit(sp, str(TPL_DIR / "recipe_v3.json"))
    assert pf["ok"] is True, pf.get("errors")

    with np.load(KIT_DIR / "train.npz", allow_pickle=False) as tr:
        x_tr, y_tr = np.asarray(tr["inputs"]), np.asarray(tr["targets"])
    assert x_tr.shape == (160, 18) and y_tr.shape == (160, 16)
    with np.load(KIT_DIR / "practice.npz", allow_pickle=False) as pr:
        x_pr, y_pr = np.asarray(pr["inputs"]), np.asarray(pr["references"])
    assert x_pr.shape == (32, 18) and y_pr.shape == (32, 16)
    assert np.min(np.max(np.abs(x_pr[:, None, :] - x_tr[None, :, :]), axis=-1)) > 1e-4

    fwd_doc = _decode_source_envelope_forward_graph(TPL_DIR)
    rec_l4 = load_recipe({"forward_graph.json": fwd_doc})
    rec_l4.config = dict(rec.config)
    model = train_v3(sp, rec_l4, x_tr, y_tr, seed=0, sigma_floor=sp.sigma_floor)
    assert audit_model(sp, model, x_tr)["physics_laws"] == "PASSED"
    pf_l4 = auditor_v3.preflight_kit(
        sp,
        rec_l4,
        train_inputs=x_tr,
        train_targets=y_tr,
        sigma_floor=sp.sigma_floor,
        seed=0,
    )
    assert pf_l4["ok"] is True and pf_l4["self_trust"]["bucket"] == "CALIBRATED"
    for py_f in sorted(TPL_DIR.rglob("*.py")):
        assert size_literals(py_f.read_text(encoding="utf-8")) == (), str(py_f)
