"""Public-safe unit tests for Wave 3B-1 (`Cold-Plate 1.2` & `Actuator 2.0`, `Carbon-JAX v3.2`).

Contains zero private `scripts.dev.wave3*` imports so standalone public GitHub CI passes cleanly.
"""

from __future__ import annotations

import json
from pathlib import Path

import jax
import jax.numpy as jnp
import numpy as np
import pytest

from carbon.challenge_kit import data_family_build, version_registry
from carbon.challenge_registry import exam_registry, published_exam, speed_gate
from carbon.development_session import build_refusal_v2
from carbon.jax_exam_v3 import (
    StateSpaceSpec,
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
        "d_th",
        "d_ob",
        "d_u",
        "d_y",
        "horizon",
        "dt_s",
        "solver_s",
        "ceil_s",
        "kit_slug",
        "tpl_slug",
    ),
    [
        (
            "ai-coldplate-nextstate-twin",
            "1.2",
            12,
            5,
            6,
            11,
            50,
            0.05,
            2100,
            0.125,
            "ai_coldplate_nextstate_twin_1_2",
            "coldplate-twin-template-1.2",
        ),
        (
            "coupled-actuator-nextstate-twin",
            "2.0",
            11,
            6,
            4,
            11,
            64,
            0.001,
            2400,
            0.160,
            "coupled_actuator_nextstate_twin_2_0",
            "actuator-twin-template-2.0",
        ),
    ],
)
def test_wave3b1_specs_registries_and_starter_envelopes(
    cid: str,
    ver: str,
    d_th: int,
    d_ob: int,
    d_u: int,
    d_y: int,
    horizon: int,
    dt_s: float,
    solver_s: int,
    ceil_s: float,
    kit_slug: str,
    tpl_slug: str,
) -> None:
    sp = spec_for(cid, ver)
    assert isinstance(sp, StateSpaceSpec)
    assert (sp.d_theta, sp.d_obs0, sp.d_u, sp.d_y, sp.horizon) == (
        d_th,
        d_ob,
        d_u,
        d_y,
        horizon,
    )
    assert abs(sp.dt_s - dt_s) < 1e-12
    assert sp.dtype == "float64"
    assert sp.float_const_bytes_max == 1024
    assert sp.forbid_sub32_float_consts is True
    assert abs(sp.oob_nan_margin - 0.15) < 1e-12
    assert abs(sp.latency_cpu_ms - 2.5) < 1e-12

    # Speed gate & published_exam registration
    assert speed_gate.solver_seconds(cid, ver) == solver_s
    assert abs(speed_gate.ceiling_seconds(cid, ver) - ceil_s) < 1e-12
    entry = version_registry.entry(cid, ver)
    assert entry.predecessor == "1.1"
    pub = published_exam.for_version(cid, ver)
    assert pub is not None
    assert pub["speed_gate"]["ceiling_seconds_per_design"] == ceil_s

    # Crown official 0.05 minimum_total ruling
    crown_doc = json.loads(
        (ROOT / "scripts/validator_host_classes/crown_official_score.json").read_text(
            encoding="utf-8"
        )
    )
    crown_row = crown_doc["versions"][f"{cid} {ver}"]
    assert crown_row["minimum_total"] == 0.05
    assert crown_row["baseline_floor"] == 0.0
    assert crown_row["margin"] == 0.0086

    # Data family facts.json + train.npz + practice.npz + physical_material.bundle_material verification
    from carbon.challenge_kit import physical_material

    facts_pin = exam_registry.require(cid, ver, "build")["facts"]
    checked = data_family_build.read_facts(facts_pin)
    assert len(checked["inputs"]) == d_th + d_ob + d_u
    assert len(checked["outputs"]) == d_y
    assert physical_material.is_registered(cid, ver)
    mat = physical_material.bundle_material(cid, ver)
    assert (
        mat["challenge_key"].challenge_id == cid and mat["challenge_key"].version == ver
    )

    # Starter template Level-4 static graph & v3.2 float_const_bytes <= 1024 verification
    tpl_dir = ROOT / "kits" / tpl_slug
    assert (tpl_dir / "source-envelope.json").is_file()
    assert (tpl_dir / "recipe.json").is_file()
    rec = load_recipe(tpl_dir)
    stats = audit_contract_static(sp, rec)
    assert int(stats["float_const_bytes"]) <= 1024
    al = allowlist_mod.Allowlist(allowlist_mod.v8_bytes())
    with enable_x64(True):
        kit_j = {k: jnp.asarray(v) for k, v in sp.kit_tensors.items()}
        p0 = rec.init(jax.random.PRNGKey(0), kit_j)
        docs, _ = export_portable_graphs(sp, rec, p0, allowlist=al)
    assert "init_state_graph.json" in docs and "step_graph.json" in docs

    ports_by_name = {p["name"]: p for p in sp.ports}
    if cid == "ai-coldplate-nextstate-twin":
        wp = ports_by_name["warpage_tim_contact_in"]
        assert wp["slot"] == "theta" and wp["indices"] == [10, 11]
        assert wp["channels"] == ["r_contact_mm2_k_w", "corner_liftoff_fraction"]
        assert wp["units"] == ["K*mm^2/W", "1"]
    else:
        mw = ports_by_name["mount_reaction_wrench_out"]
        assert mw["slot"] == "y" and mw["indices"] == [8, 9, 10]
        assert mw["channels"] == ["f_mount_x_n", "f_mount_z_n", "m_mount_y_nm"]
        assert mw["units"] == ["N", "N", "N*m"]
        facts_raw = json.loads(
            (ROOT / "kits" / kit_slug / "facts.json").read_text(encoding="utf-8")
        )
        assert (
            "structural_mount_resonance_causality"
            not in facts_raw["physics_contract"]["laws"]
        )

    # Verify all physics-law refusal codes used by Wave 3B-1 plugins classify as REFUSED (never GAP)
    for code in (
        "v3_float_const_budget_exceeded",
        "v3_disallowed_fp16_const",
        "v3_disallowed_2d_float_const",
        "v3_oob_nonfinite",
        "law_nonfinite_or_shape",
        "law_passivity_violated",
        "law_thermal_monotonicity",
        "law_velocity_polarity",
        "law_torque_polarity",
        "v3_physics_law_coldplate_nonfinite",
        "v3_physics_law_coldplate_negative_delta_p",
        "v3_physics_law_coldplate_negative_leakage",
        "v3_physics_law_coldplate_negative_bow_penalty",
        "v3_physics_law_coldplate_flow_junction_cooling",
        "v3_physics_law_coldplate_flow_delta_p_monotonicity",
        "v3_physics_law_coldplate_flow_margin_monotonicity",
        "v3_physics_law_coldplate_power_heating_monotonicity",
        "v3_physics_law_coldplate_power_margin_monotonicity",
        "v3_physics_law_coldplate_preload_bow_penalty",
        "v3_physics_law_coldplate_qdeim_pin_above_peak",
    ):
        assert build_refusal_v2.outcome(code) == build_refusal_v2.REFUSED, code
    assert (ROOT / "kits" / kit_slug / "train.npz").is_file()
    with np.load(ROOT / "kits" / kit_slug / "train.npz", allow_pickle=False) as arc:
        assert len(arc["theta"]) == 288
