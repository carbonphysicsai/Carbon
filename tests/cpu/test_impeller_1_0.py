"""Public-safe black-box acceptance tests for Slot 1 (`impeller10`: `high-speed-centrifugal-refrigerant-impeller@1.0`)."""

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
    trainer_v3,
)
from carbon.jax_exam_v3.contract_v3 import audit_contract_static, enable_x64
from carbon.level4 import allowlist as allowlist_mod
from carbon.scoring.v3_plugins import impeller_1_0_v3
from tests.cpu.test_exam_kit_size_literals import size_literals

ROOT = Path(__file__).resolve().parents[2]
CID = "high-speed-centrifugal-refrigerant-impeller"
VER = "1.0"
KIT_DIR = ROOT / "kits" / "high-speed-centrifugal-refrigerant-impeller-1.0"
TPL_DIR = ROOT / "kits" / "impeller-template-1.0"
SNAKE_LABEL_RE = re.compile(r"\A[a-z][a-z0-9_]*\Z")


def _valid_impeller_model():
    class _ValidModel:
        def predict_batched(self, x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            th, tc, rpm = x[:, 5], x[:, 6], x[:, 7]
            ps, sc, lclr = x[:, 9], x[:, 10], x[:, 13]
            dp = 100.0 + 4.5 * rpm - 120.0 * tc
            eff = np.clip(82.0 - 20.0 * lclr - 15.0 * tc, 5.0, 95.0)
            npsh_a = 2.0 + 0.04 * ps + 0.8 * sc
            npsh_m = np.maximum(0.2, npsh_a - 0.03 * rpm + 2.0)
            void_f = np.clip(0.35 - 0.0002 * ps - 0.01 * sc, 0.01, 0.95)
            vm = 50.0 + 1.8 * rpm - 30.0 * th
            tip_defl = 10.0 + 0.4 * rpm
            leak = 0.5 + 25.0 * lclr
            thrust = 100.0 + 0.8 * dp
            power = 5.0 + 0.9 * rpm
            bpf_m = 1.5 + 0.1 * th
            unbal = 10.0 + 0.2 * rpm
            p1 = 20.0 + 0.2 * ps
            p2 = 40.0 + 0.9 * rpm
            vib = 1.0 + 0.05 * rpm
            p4 = 30.0 + 0.3 * ps
            y = np.column_stack(
                [
                    dp,
                    eff,
                    npsh_a,
                    npsh_m,
                    void_f,
                    vm,
                    tip_defl,
                    leak,
                    thrust,
                    power,
                    bpf_m,
                    unbal,
                    p1,
                    p2,
                    vib,
                    p4,
                ]
            )
            return y, np.ones_like(y) * 0.1

    return _ValidModel()


def test_impeller_1_0_spec_facts_and_registries() -> None:
    n_in, n_out = 18, 16
    assert not (ROOT / "solvers").exists()
    assert not (ROOT / "scripts/dev/impeller10").exists()
    assert not hasattr(impeller_1_0_v3, "dispatch")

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
    assert len(sp.oob_positivity_floors) == 16
    floors = dict(sp.oob_positivity_floors)
    assert set(floors) == set(range(16))
    assert 16 not in floors  # signed inlet_prewhirl_deg remains unclamped
    assert all(val > 0.0 for val in floors.values())
    assert sp.output_weights == (*([1.0] * 14), 0.35, 0.35)
    assert sp.sigma_floor is not None and len(sp.sigma_floor) == n_out
    assert all(s > 0.0 for s in sp.sigma_floor)

    assert set(sp.kit_tensors) >= {
        "impeller_alloy_fluid_table",
        "x_mid",
        "x_span",
        "y_scale",
    }
    assert sp.kit_tensors["impeller_alloy_fluid_table"].shape == (3, 6)
    assert sp.kit_tensors["x_mid"].shape == (17,)
    assert sp.kit_tensors["x_span"].shape == (17,)
    assert sp.kit_tensors["y_scale"].shape == (16,)
    assert sum(arr.nbytes for arr in sp.kit_tensors.values()) <= 4096

    assert len(sp.ports) == 4
    assert {p["name"] for p in sp.ports} == {
        "refrigerant_suction_in",
        "shaft_drive_in",
        "refrigerant_discharge_out",
        "qdeim_casing_out",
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
    assert len(checked["inputs"]) == n_in
    assert len(checked["outputs"]) == n_out
    unit_labels = checked["facts"].get("unit_labels", {})
    all_units = set(checked["input_units"] + checked["output_units"])
    assert unit_labels and set(unit_labels) <= all_units
    assert all_units <= set(UNIT_LABELS) | set(unit_labels)
    assert all(SNAKE_LABEL_RE.fullmatch(lbl) for lbl in unit_labels.values())

    assert physical_material.is_registered(CID, VER)
    mat = physical_material.bundle_material(CID, VER)
    assert (
        mat["challenge_key"].challenge_id == CID and mat["challenge_key"].version == VER
    )


def test_impeller_1_0_plugin_extract_and_laws() -> None:
    sp = spec_for(CID, VER)
    x_arr = np.column_stack(
        [
            np.linspace(lo, hi, 8) if i != 17 else np.array([0, 1, 2, 0, 1, 2, 0, 1])
            for i, (lo, hi) in enumerate(sp.bounds)
        ]
    ).astype(np.float64)
    y_arr = np.ones((8, 16), dtype=np.float64)
    x_rec, y_rec = impeller_1_0_v3.extract_record(
        {
            "inputs": dict(zip(impeller_1_0_v3.INPUT_NAMES, x_arr[0], strict=True)),
            "outputs": dict(zip(impeller_1_0_v3.OUTPUT_NAMES, y_arr[0], strict=True)),
        }
    )
    assert np.allclose(x_rec, x_arr[0]) and np.allclose(y_rec, y_arr[0])

    rep = impeller_1_0_v3.check_laws(
        sp, _valid_impeller_model(), np.zeros((0, 18), dtype=np.float64)
    )
    assert rep["min_rpm_dp_gain_kpa"] > 0.0
    assert rep["min_subcool_npsh_gain_m"] > 0.0
    assert rep["min_lab_clr_leak_gain_gs"] > 0.0
    assert rep["min_tip_clr_dp_drop_kpa"] > 0.0
    assert rep["min_root_thk_vm_drop_mpa"] > 0.0


@pytest.mark.parametrize(
    ("col", "bad_val"),
    [
        (1, 105.0),  # isentropic_efficiency_pct must be in (0, 100)
        (4, 0.0),  # vapor_void_fraction_peak must be in (0, 1)
        (0, 200.0),  # flat pressure_rise_kpa breaks speed & tip clearance laws
        (2, 10.0),  # flat npsh_available_m breaks suction pressure & subcooling laws
        (7, 5.0),  # flat labyrinth leakage breaks labyrinth clearance law
        (5, 100.0),  # flat blade_root_vonmises_mpa breaks speed & blade thickness laws
    ],
)
def test_impeller_1_0_plugin_refuses_law_and_bound_violations(
    col: int, bad_val: float
) -> None:
    sp = spec_for(CID, VER)
    bad = _valid_impeller_model()
    orig_pb = bad.predict_batched

    def _corrupt(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        y, s = orig_pb(x)
        y[:, col] = bad_val
        return y, s

    bad.predict_batched = _corrupt  # type: ignore[method-assign]
    with pytest.raises(ContractV3Refused):
        impeller_1_0_v3.check_laws(sp, bad, np.zeros((0, 18), dtype=np.float64))


def test_impeller_1_0_starter_kit_train_practice_audit_and_export() -> None:
    sp = spec_for(CID, VER)

    assert (TPL_DIR / "SPEC.md").is_file()
    assert (TPL_DIR / "recipe.json").is_file()
    assert (TPL_DIR / "recipe.py").is_file()
    assert (TPL_DIR / "recipe_v3.py").is_file()
    assert (TPL_DIR / "recipe_v3.json").is_file()
    assert (TPL_DIR / "source-envelope.json").is_file()
    assert not (TPL_DIR / "EXAM_EXPLAINED.md").exists()

    assert (KIT_DIR / "README.md").is_file()
    assert (KIT_DIR / "facts.json").is_file()
    assert (KIT_DIR / "exam_v3.json").is_file()
    assert (KIT_DIR / "solver_evidence.json").is_file()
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
    assert "forward_graph.json" in docs

    door_stats = audit_contract_static(sp, dataclasses.replace(rec, graph_docs=docs))
    assert int(door_stats["float_const_bytes"]) <= sp.float_const_bytes_max
    assert int(door_stats["n_nodes"]) <= sp.max_nodes

    pf = auditor_v3.preflight_kit(sp, str(TPL_DIR / "recipe_v3.json"))
    assert pf["ok"] is True, pf.get("errors")
    assert pf["errors"] == []

    with np.load(KIT_DIR / "train.npz", allow_pickle=False) as tr:
        x_tr = np.asarray(tr["inputs"])
        y_tr = np.asarray(tr["targets"])
    assert x_tr.shape == (160, 18) and y_tr.shape == (160, 16)
    assert x_tr.dtype == np.float64 and y_tr.dtype == np.float64
    assert np.all(np.isfinite(x_tr)) and np.all(np.isfinite(y_tr))

    with np.load(KIT_DIR / "practice.npz", allow_pickle=False) as pr:
        x_pr = np.asarray(pr["inputs"])
        y_pr = np.asarray(pr["references"])
    assert x_pr.shape == (32, 18) and y_pr.shape == (32, 16)
    assert x_pr.dtype == np.float64 and y_pr.dtype == np.float64
    assert np.all(np.isfinite(x_pr)) and np.all(np.isfinite(y_pr))
    assert np.min(np.max(np.abs(x_pr[:, None, :] - x_tr[None, :, :]), axis=-1)) > 1e-4

    dev_bank = data_family_build.development_bank(CID, VER)
    assert dev_bank["inputs"].shape == (32, 18)
    assert dev_bank["references"].shape == (32, 16)

    ev = json.loads((KIT_DIR / "solver_evidence.json").read_text(encoding="utf-8"))
    assert ev["train_rows"] == 160 and ev["practice_rows"] == 32

    for py_f in sorted(TPL_DIR.rglob("*.py")):
        assert size_literals(py_f.read_text(encoding="utf-8")) == (), str(py_f)


def _decode_source_envelope_forward_graph(tpl_dir: Path) -> dict:
    env_doc = json.loads((tpl_dir / "source-envelope.json").read_text(encoding="utf-8"))
    man_doc = json.loads(base64.b64decode(env_doc["manifest"]).decode("utf-8"))
    fwd_dig = man_doc["documents"]["forward"]
    return json.loads(base64.b64decode(env_doc["documents"][fwd_dig]).decode("utf-8"))


def _oof_and_trust_metrics(
    model: trainer_v3.V3TrainedModel,
    x_eval: np.ndarray,
    y_eval: np.ndarray,
) -> tuple[float, str, float]:
    yp, sig = model.predict_batched(x_eval)
    assert np.all(np.isfinite(yp)) and np.all(np.isfinite(sig))
    assert np.all(sig > 0.0)
    sd = np.where(model.sd > 0.0, model.sd, 1.0)
    norm_rmse = float(np.sqrt(np.mean(((yp - y_eval) / sd) ** 2)))
    sf = model.sigma_floor + 1e-6
    sig_eff = np.maximum(sig, sf)
    res = np.abs(yp - y_eval)
    mean_z2 = float(np.mean((res / sig_eff) ** 2))
    mean_z2_low = float(np.mean((np.maximum(res, sf) / sig_eff) ** 2))
    bucket = (
        "OVERCONFIDENT"
        if mean_z2 > 2.0
        else ("UNDERCONFIDENT" if mean_z2_low < 0.4 else "CALIBRATED")
    )
    return norm_rmse, bucket, float(model.train_metrics["final_cal_nll"])


def test_impeller_1_0_level4_envelope_multiseed_stability() -> None:
    sp = spec_for(CID, VER)
    rec_py = load_recipe(TPL_DIR)
    fwd_doc = _decode_source_envelope_forward_graph(TPL_DIR)
    rec_l4 = load_recipe({"forward_graph.json": fwd_doc})
    rec_l4.config = dict(rec_py.config)

    with np.load(KIT_DIR / "train.npz", allow_pickle=False) as tr:
        x_tr = np.asarray(tr["inputs"], dtype=np.float64)
        y_tr = np.asarray(tr["targets"], dtype=np.float64)
    with np.load(KIT_DIR / "practice.npz", allow_pickle=False) as pr:
        x_pr = np.asarray(pr["inputs"], dtype=np.float64)
        y_pr = np.asarray(pr["references"], dtype=np.float64)

    frac = min(max(float(rec_py.config.get("train_fraction", 0.8)), 0.01), 0.99)
    py_model = train_v3(sp, rec_py, x_tr, y_tr, seed=0, sigma_floor=sp.sigma_floor)
    assert audit_model(sp, py_model, x_tr)["physics_laws"] == "PASSED"
    py_cal_idx = np.setdiff1d(
        np.arange(len(x_tr)), trainer_v3.selected_rows(len(x_tr), frac, 0)
    )
    py_oof_nrmse, py_bucket, _ = _oof_and_trust_metrics(
        py_model, x_tr[py_cal_idx], y_tr[py_cal_idx]
    )
    py_pr_nrmse, _, _ = _oof_and_trust_metrics(py_model, x_pr, y_pr)
    assert py_bucket == "CALIBRATED"

    for seed in (0, 1, 2, 3, 42, 12345):
        model_s = train_v3(
            sp, rec_l4, x_tr, y_tr, seed=seed, sigma_floor=sp.sigma_floor
        )
        assert audit_model(sp, model_s, x_tr)["physics_laws"] == "PASSED", seed
        cal_idx = np.setdiff1d(
            np.arange(len(x_tr)), trainer_v3.selected_rows(len(x_tr), frac, seed)
        )
        oof_nrmse, bucket, cal_nll = _oof_and_trust_metrics(
            model_s, x_tr[cal_idx], y_tr[cal_idx]
        )
        pr_nrmse, _, _ = _oof_and_trust_metrics(model_s, x_pr, y_pr)
        assert bucket == "CALIBRATED", (seed, bucket, cal_nll)
        assert np.isfinite(cal_nll) and cal_nll < 5.0, (seed, cal_nll)
        assert oof_nrmse <= max(py_oof_nrmse * 1.35, py_oof_nrmse + 0.25), (
            seed,
            oof_nrmse,
            py_oof_nrmse,
        )
        assert pr_nrmse <= max(py_pr_nrmse * 1.35, py_pr_nrmse + 0.25), (
            seed,
            pr_nrmse,
            py_pr_nrmse,
        )
