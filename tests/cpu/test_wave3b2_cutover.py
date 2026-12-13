"""Public-safe unit tests for Wave 3B-2 (`f08-ribbed-bracket@2.3` & `electric-motor-magnetics@1.13`, `Carbon-JAX v3.2`).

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
        "pred_ver",
        "n_in",
        "disc_idx",
        "n_out",
        "n_tr",
        "max_nodes",
        "solver_s",
        "ceil_s",
        "kit_slug",
        "tpl_slug",
    ),
    [
        (
            "f08-ribbed-bracket",
            "2.3",
            "2.2",
            31,
            (7, 28),
            24,
            24,
            800,
            2400,
            0.0025,
            "f08_ribbed_bracket_2_3",
            "rb-template-2.3",
        ),
        (
            "electric-motor-magnetics",
            "1.13",
            "1.12",
            26,
            (),
            251,
            14,
            900,
            2700,
            0.0025,
            "motor_1_13",
            "motor-template-1.13",
        ),
    ],
)
def test_wave3b2_specs_registries_and_starter_envelopes(
    cid: str,
    ver: str,
    pred_ver: str,
    n_in: int,
    disc_idx: tuple[int, ...],
    n_out: int,
    n_tr: int,
    max_nodes: int,
    solver_s: int,
    ceil_s: float,
    kit_slug: str,
    tpl_slug: str,
) -> None:
    sp = spec_for(cid, ver)
    assert isinstance(sp, ComponentSpec)
    assert (sp.n_inputs, sp.disc_indices, sp.n_outputs, sp.n_trust) == (
        n_in,
        disc_idx,
        n_out,
        n_tr,
    )
    assert sp.dtype == "float64"
    assert sp.max_nodes == max_nodes
    assert sp.float_const_bytes_max == 1024
    assert sp.forbid_sub32_float_consts is True
    assert abs(sp.oob_nan_margin - 0.15) < 1e-12
    assert abs(sp.latency_cpu_ms - 2.5) < 1e-12

    ports_by_name = {p["name"]: p for p in sp.ports}
    if cid == "f08-ribbed-bracket":
        assert ports_by_name["actuator_hub_wrench_in"]["indices"] == [30, 29]
        assert ports_by_name["actuator_hub_wrench_in"]["channels"] == [
            "mount_shear_fx_n",
            "mount_moment_my_nm",
        ]
        assert ports_by_name["actuator_hub_wrench_in"]["units"] == ["N", "N*m"]
        assert ports_by_name["bracket_structural_wrench_out"]["indices"] == [
            0,
            1,
            2,
            3,
            4,
            22,
            23,
        ]
    else:
        assert ports_by_name["em_drive_in"]["indices"] == [6, 7, 18, 23]
        assert ports_by_name["thermal_boundary_in"]["indices"] == [19, 22, 24, 25]
        assert ports_by_name["thermal_boundary_in"]["channels"] == [
            "housing_temp_c",
            "potting_k_w_mk",
            "overhang_len_mm",
            "endturn_void_fraction",
        ]

    # Speed gate & published_exam registration
    assert speed_gate.solver_seconds(cid, ver) == solver_s
    assert abs(speed_gate.ceiling_seconds(cid, ver) - ceil_s) < 1e-12
    entry = version_registry.entry(cid, ver)
    assert entry.predecessor == pred_ver
    pub = published_exam.for_version(cid, ver)
    assert pub is not None
    assert pub["speed_gate"]["ceiling_seconds_per_design"] == ceil_s
    assert pub["gate"]["threshold_u"] == 3.0 if "gate" in pub else True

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
    facts_pin = exam_registry.require(cid, ver, "build")["facts"]
    checked = data_family_build.read_facts(facts_pin)
    assert len(checked["inputs"]) == n_in
    assert len(checked["outputs"]) == n_out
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
    assert "forward_graph.json" in docs

    # Verify all physics-law refusal codes used by Wave 3B-2 plugins classify as REFUSED (never GAP)
    for code in (
        "v3_float_const_budget_exceeded",
        "v3_disallowed_fp16_const",
        "v3_disallowed_2d_float_const",
        "v3_oob_nonfinite",
        "v3_physics_law_g1_nonfinite",
        "v3_physics_law_g2_freq_nonpositive",
        "v3_physics_law_g3_modes_order",
        "v3_physics_law_g4_stress_negative",
        "v3_physics_law_g5_patch_band",
        "v3_physics_law_l1_superposition",
        "v3_physics_law_l2_triangle",
        "v3_physics_law_l3_load_independence",
        "v3_physics_law_alloy_stiffness",
        "v3_physics_law_damping_monotonicity",
        "v3_physics_law_motor_nonfinite",
        "v3_physics_law_motor_torque_nonpositive",
        "v3_physics_law_motor_j_monotonicity",
        "v3_physics_law_motor_angle_field_weakening",
        "v3_physics_law_motor_zero_j_torque",
        "v3_physics_law_motor_zero_j_angle_invariance",
        "v3_physics_law_motor_demag_order",
        "v3_physics_law_motor_rpm_loss_monotonicity",
        "v3_physics_law_motor_copper_heating",
        "v3_physics_law_motor_negative_loss_or_crossing",
        "v3_physics_law_motor_temp_below_housing",
        "v3_physics_law_motor_peak_below_mean",
        "v3_physics_law_motor_thermal_limit_monotonicity",
        "v3_physics_law_motor_ac_eddy_below_unity",
        "v3_physics_law_motor_ac_eddy_rpm_monotonicity",
        "v3_physics_law_motor_ac_eddy_strand_monotonicity",
        "v3_physics_law_motor_endwinding_below_slot_mean",
        "v3_physics_law_motor_endwinding_potting_conduction",
        "v3_physics_law_motor_fringing_bounds",
        "v3_physics_law_motor_fringing_stack_monotonicity",
    ):
        assert build_refusal_v2.outcome(code) == build_refusal_v2.REFUSED, code

    assert (ROOT / "kits" / kit_slug / "train.npz").is_file()
    with np.load(ROOT / "kits" / kit_slug / "train.npz", allow_pickle=False) as arc:
        assert arc["inputs"].shape == (288, n_in)
        assert arc["targets"].shape == (288, n_out)
        assert arc["inputs"].dtype == np.float64 and arc["targets"].dtype == np.float64
