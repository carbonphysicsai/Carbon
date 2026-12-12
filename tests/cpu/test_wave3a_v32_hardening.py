"""Comprehensive CPU Verification Suite for Wave 3A (`Doors 5-8`) `v3.2` Hardening & Spatial Upgrades.

Verifies:
1. Backward compatibility (`0.0` ULP / defaults): `ComponentSpec`, `StateSpaceSpec`, `PolicySpec` default
   to `v3.1.1` limits (`float_const_bytes_max=8192`, `forbid_sub32_float_consts=False`, `oob_nan_margin=0.0`).
2. Per-exam `v3.2` hardening gates in `contract_v3.py`, `registry_v3.py`, `auditor_v3.py`, and `refusal_catalog_v3.py`:
   - `float_const_bytes_max = 1024` refusal (`v3_float_const_budget_exceeded`) in Python Jaxpr & Level-4 `graph_docs`
   - `forbid_sub32_float_consts = True` refusals:
     - `v3_disallowed_fp16_const` on `float16` and `bfloat16` inline literals/constants & Level-4 `graph_docs`
     - `v3_disallowed_2d_float_const` on `ndim >= 2` inline float arrays & Level-4 `graph_docs`
       (while permitting 2D `kit_tensors` and 2D trainable `params["physics"]`)
   - `oob_nan_margin = 0.15` + `oob_positivity_floors` refusal (`v3_oob_nonfinite`) on `y_pred`, `log_sigma`,
     and `vg_fn` gradients at `±15%` outside `bounds`
   - `max_nodes = 800` enforced on all 4 `Doors 5-8`
3. Spatial field & port-matched upgrades across all 4 `Doors 5-8`:
   - Door 5 (`cowos-pinfin-jet-coldplate@1.0`): `18` outputs (`8` `21x21` `DieTop` 2D POD modes),
     `kit_tensors["dietop_pod_1d"]` (`shape (4, 21)`, `float64`, `672 B`), orthonormal 2D tensor-product basis
   - Door 6 (`package-warpage-tim-mechanics@1.0`): `12` outputs (`bow_edge_mid_um`, `blt_quadrant_skew_um`)
     and unit-matched `tim_contact_out -> Door 5 die_thermal_in` (`r_contact_k_m2_w -> x[9]`)
   - Door 7 (`strainwave-flexspline-mechanics@1.0`): `10` outputs, `float64`, 6-channel `mechanical_wrench` ports
   - Door 8 (`qdd-3d-endwinding-and-ac-slot-eddy@1.0`): `18` outputs (`8` polar/axial overhang & slot-crown modes)
   - `PortContract.from_dict` validation on every port in all 4 `exam_v3.json` specs
4. All 4 starter kits (`recipe_v3.py`, `recipe.py`, `source-envelope.json`, `recipe.json`, `submission/`)
   pass `staging.read_directory` (zero colons), `bind_recipe` against `physical_material.bundle_material`,
   `preflight_kit` (`CALIBRATED`), and Level-4 `build_audit_and_infer_v3`, with clean public documentation.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import jax
import jax.numpy as jnp
import numpy as np
import pytest

from carbon.challenge_kit import physical_material
from carbon.development_session import build_refusal_v2, refusal_catalog_v3
from carbon.development_session.construction_recipe import bind_recipe
from carbon.jax_exam_v3 import (
    auditor_v3,
    contract_v3,
    registry_v3,
    seam_adapter_v3,
    trainer_v3,
)
from carbon.jax_exam_v3.contract_v3 import (
    ComponentSpec,
    ContractV3Refused,
    PolicySpec,
    StateSpaceSpec,
    load_recipe,
)
from carbon.level4 import staging

REPO_ROOT = Path(__file__).resolve().parents[2]
KITS_ROOT = REPO_ROOT / "kits"

WAVE3A_DOORS: tuple[tuple[str, str, int, int], ...] = (
    ("cowos", "cowos-pinfin-jet-coldplate", 12, 18),
    ("warpage", "package-warpage-tim-mechanics", 11, 12),
    ("flexspline", "strainwave-flexspline-mechanics", 10, 10),
    ("endwinding", "qdd-3d-endwinding-and-ac-slot-eddy", 11, 18),
)

DIETOP_MODE_PAIRS: tuple[tuple[int, int], ...] = (
    (1, 0),
    (0, 1),
    (2, 0),
    (0, 2),
    (1, 1),
    (3, 0),
    (0, 3),
    (2, 2),
)


class _LocalPortContract:
    def __init__(self, raw: dict[str, Any]) -> None:
        self.name = str(raw["name"]).strip()
        self.direction = str(raw["direction"])
        self.kind = str(raw["kind"]).strip()
        self.channels = tuple(str(c).strip() for c in raw["channels"])
        self.units = tuple(str(u).strip() for u in raw["units"])
        self.indices = (
            tuple(int(i) for i in raw["indices"])
            if raw.get("indices") is not None
            else None
        )
        self.slot = str(raw.get("slot", "default"))
        assert self.name and self.direction in ("in", "out") and self.kind
        assert len(self.channels) > 0 and len(self.channels) == len(self.units)
        if self.indices is not None:
            assert len(self.indices) == len(self.channels)
            assert len(set(self.indices)) == len(self.indices)
            assert all(i >= 0 for i in self.indices)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> _LocalPortContract:
        return cls(raw)

    def validate_compatible_target(self, dst: _LocalPortContract) -> None:
        assert self.direction == "out" and dst.direction == "in"
        assert self.kind == dst.kind
        assert len(self.channels) == len(dst.channels)
        assert self.units == dst.units


def _toy_v32_spec(
    *,
    float_const_bytes_max: int = 1024,
    forbid_sub32: bool = True,
    oob_margin: float = 0.15,
    oob_floors: tuple[tuple[int, float], ...] = ((0, 1e-4),),
) -> ComponentSpec:
    return ComponentSpec(
        challenge_id="toy-wave3a-v32",
        version="1.0",
        tier="component",
        dtype="float64",
        cont_indices=(0, 1, 2),
        disc_indices=(),
        n_inputs=3,
        n_outputs=2,
        n_trust=2,
        bounds=((0.5, 5.0), (-2.0, 2.0), (1.0, 10.0)),
        kit_tensors={"basis_2d": np.eye(3, dtype=np.float64)},
        sigma_floor=(0.01, 0.01),
        max_nodes=800,
        float_const_bytes_max=float_const_bytes_max,
        forbid_sub32_float_consts=forbid_sub32,
        oob_nan_margin=oob_margin,
        oob_positivity_floors=oob_floors,
    )


def test_v32_refusal_codes_registered_and_doors1_4_defaults_preserved() -> None:
    """New v3.2 refusal codes are registered and _BaseSpec defaults preserve 0.0 ULP Doors 1-4 behavior."""
    for code in (
        "v3_disallowed_fp16_const",
        "v3_disallowed_2d_float_const",
        "v3_oob_nonfinite",
    ):
        assert code in build_refusal_v2.CODES
        assert code in refusal_catalog_v3.CATALOG
    assert "self_trust" in refusal_catalog_v3.CATALOG
    assert "strata_floor" in refusal_catalog_v3.CATALOG
    assert len(refusal_catalog_v3.CATALOG) == 275
    assert (
        sum(
            1
            for e in refusal_catalog_v3.CATALOG.values()
            if e.layer != "validator_internal"
        )
        == 269
    )
    assert len(build_refusal_v2.CODES) == 303
    for doc_rel in (
        "README.md",
        "docs/MINING.md",
        "kits/README.md",
        "SN116_CARBON_JAX_V3_UPGRADE.md",
        "REFUSAL_CODES_V3.md",
    ):
        doc_txt = (REPO_ROOT / doc_rel).read_text(encoding="utf-8")
        assert "269" in doc_txt, f"Missing 269 refusal code count in {doc_rel}"

    default_comp = ComponentSpec(
        challenge_id="legacy-v31",
        version="1.0",
        tier="component",
        dtype="float64",
        cont_indices=(0, 1),
        disc_indices=(),
        n_inputs=2,
        n_outputs=1,
        n_trust=1,
        bounds=((0.0, 1.0), (0.0, 1.0)),
    )
    assert default_comp.float_const_bytes_max == 8192
    assert default_comp.forbid_sub32_float_consts is False
    assert default_comp.oob_nan_margin == 0.0
    assert default_comp.oob_positivity_floors == ()
    assert default_comp.max_nodes is None

    default_ss = StateSpaceSpec(
        challenge_id="legacy-ss",
        version="1.0",
        tier="embedded",
        dtype="float64",
        d_theta=2,
        d_obs0=2,
        d_u=1,
        d_y=2,
        d_z_max=8,
        horizon=10,
        dt_s=0.1,
        latency_cpu_ms=3.0,
        theta_bounds=((0.0, 1.0), (0.0, 1.0)),
        obs0_bounds=((0.0, 1.0), (0.0, 1.0)),
        u_bounds=((0.0, 1.0),),
    )
    assert default_ss.float_const_bytes_max == 8192
    assert default_ss.forbid_sub32_float_consts is False
    assert default_ss.oob_nan_margin == 0.0

    default_pol = PolicySpec(
        challenge_id="legacy-pol",
        version="1.0",
        d_theta=2,
        d_obs=2,
        d_ref=1,
        d_u=1,
        d_y=1,
    )
    assert default_pol.float_const_bytes_max == 8192
    assert default_pol.forbid_sub32_float_consts is False
    assert default_pol.oob_nan_margin == 0.0

    # Verify all 4 live Doors 1-4 specs & starter kits still pass static contract audit with 0 regressions
    registry_v3._SPECS_CACHE = None
    for cid, ver, tname in (
        ("ai-coldplate-nextstate-twin", "1.1", "coldplate-twin-template-1.1"),
        ("coupled-actuator-nextstate-twin", "1.1", "actuator-twin-template-1.1"),
        ("f08-ribbed-bracket", "2.2", "rb-template-2.2"),
        ("electric-motor-magnetics", "1.12", "motor-template-1.12"),
    ):
        sp14 = registry_v3.spec_for(cid, ver, spec_dirs=[KITS_ROOT])
        assert sp14.float_const_bytes_max == 8192
        assert sp14.forbid_sub32_float_consts is False
        assert sp14.oob_nan_margin == 0.0
        rec14 = contract_v3.load_recipe(KITS_ROOT / tname)
        rep14 = contract_v3.audit_contract_static(sp14, rec14)
        assert rep14["param_bytes"] <= sp14.param_bytes_max


def test_v32_float_const_bytes_1024_gate_python_and_l4() -> None:
    """`float_const_bytes_max=1024` refuses >1024 B inline 1D float vectors while default 8192 allows them."""
    const_150 = np.sin(np.arange(1, 151, dtype=np.float64))
    rec_1200b = load_recipe(
        {
            "config": {"steps": 64, "learning_rate": 0.005, "train_fraction": 0.5},
            "init": lambda k, _kit: {
                "physics": {"w": 0.1 * jax.random.normal(k, (3, 2), dtype=jnp.float64)},
                "trust": {"tb": jnp.zeros((2,), dtype=jnp.float64)},
            },
            "forward": lambda p, xc, _xd, _kit: (
                (xc @ p["physics"]["w"])
                + jnp.sum(jnp.sin(xc[0] + jnp.asarray(const_150, dtype=jnp.float64)))
                * 1e-4,
                p["trust"]["tb"],
            ),
        }
    )
    spec_8k = _toy_v32_spec(float_const_bytes_max=8192, forbid_sub32=False)
    rep_ok = contract_v3.audit_contract_static(spec_8k, rec_1200b)
    assert rep_ok["float_const_bytes"] >= 1200

    spec_1k = _toy_v32_spec(float_const_bytes_max=1024, forbid_sub32=True)
    with pytest.raises(ContractV3Refused) as exc_info:
        contract_v3.audit_contract_static(spec_1k, rec_1200b)
    assert exc_info.value.code == "v3_float_const_budget_exceeded"


@pytest.mark.parametrize("bad_dtype", [jnp.float16, jnp.bfloat16])
def test_v32_forbid_sub32_fp16_and_bf16_inline_and_l4(bad_dtype: Any) -> None:
    """`forbid_sub32_float_consts=True` refuses float16 & bfloat16 inline constants and Level-4 graph_docs."""
    spec = _toy_v32_spec(forbid_sub32=True)
    bad_vec = np.array([0.25, -0.5, 0.75], dtype=np.float32)

    rec_sub32 = load_recipe(
        {
            "config": {"steps": 64, "learning_rate": 0.005, "train_fraction": 0.5},
            "init": lambda k, _kit: {
                "physics": {"w": 0.1 * jax.random.normal(k, (3, 2), dtype=jnp.float64)},
                "trust": {"tb": jnp.zeros((2,), dtype=jnp.float64)},
            },
            "forward": lambda p, xc, _xd, _kit: (
                xc @ p["physics"]["w"]
                + jnp.sum(jnp.array(bad_vec, dtype=bad_dtype).astype(jnp.float64)),
                p["trust"]["tb"],
            ),
        }
    )
    with pytest.raises(ContractV3Refused) as exc_py:
        contract_v3.audit_contract_static(spec, rec_sub32)
    assert exc_py.value.code == "v3_disallowed_fp16_const"

    clean_rec = load_recipe(
        {
            "config": {"steps": 64, "learning_rate": 0.005, "train_fraction": 0.5},
            "init": lambda k, _kit: {
                "physics": {"w": 0.1 * jax.random.normal(k, (3, 2), dtype=jnp.float64)},
                "trust": {"tb": jnp.zeros((2,), dtype=jnp.float64)},
            },
            "forward": lambda p, xc, _xd, _kit: (
                xc @ p["physics"]["w"] + 0.5,
                p["trust"]["tb"],
            ),
        }
    )
    with contract_v3.enable_x64(True):
        p0 = clean_rec.init(
            jax.random.PRNGKey(0), contract_v3.build_kit_jax(spec.kit_tensors)
        )
        docs, _ = contract_v3.export_portable_graphs(spec, clean_rec, p0)
    tampered = copy.deepcopy(docs)
    tampered["forward_graph.json"]["graphs"]["main"]["constants"][0]["dtype"] = (
        "float16" if bad_dtype == jnp.float16 else "bfloat16"
    )
    with pytest.raises(ContractV3Refused) as exc_l4:
        contract_v3._l4_docs_const_bytes(tampered, 8, forbid_sub32=True)
    assert exc_l4.value.code == "v3_disallowed_fp16_const"


def test_v32_forbid_2d_inline_float_const_while_allowing_2d_kit_and_params() -> None:
    """`forbid_sub32_float_consts=True` refuses ndim>=2 inline float arrays while allowing 2D kit_tensors & params."""
    spec = _toy_v32_spec(forbid_sub32=True)

    rec_valid = load_recipe(
        {
            "config": {"steps": 64, "learning_rate": 0.005, "train_fraction": 0.5},
            "init": lambda k, _kit: {
                "physics": {"w": 0.1 * jax.random.normal(k, (3, 2), dtype=jnp.float64)},
                "trust": {"tb": jnp.zeros((2,), dtype=jnp.float64)},
            },
            "forward": lambda p, xc, _xd, kit: (
                (xc @ kit["basis_2d"]) @ p["physics"]["w"],
                p["trust"]["tb"],
            ),
        }
    )
    rep = contract_v3.audit_contract_static(spec, rec_valid)
    assert rep["float_const_bytes"] == 0

    rec_2d_inline = load_recipe(
        {
            "config": {"steps": 64, "learning_rate": 0.005, "train_fraction": 0.5},
            "init": lambda k, _kit: {
                "physics": {"w": 0.1 * jax.random.normal(k, (3, 2), dtype=jnp.float64)},
                "trust": {"tb": jnp.zeros((2,), dtype=jnp.float64)},
            },
            "forward": lambda p, xc, _xd, _kit: (
                (
                    xc
                    @ jnp.array(
                        [[1.0, 0.2, 0.0], [0.0, 1.0, 0.1], [0.1, 0.0, 1.0]],
                        dtype=jnp.float64,
                    )
                )
                @ p["physics"]["w"],
                p["trust"]["tb"],
            ),
        }
    )
    with pytest.raises(ContractV3Refused) as exc_py:
        contract_v3.audit_contract_static(spec, rec_2d_inline)
    assert exc_py.value.code == "v3_disallowed_2d_float_const"

    tampered_docs = {
        "forward_graph.json": {
            "graphs": {
                "main": {
                    "constants": [{"dtype": "float64", "shape": [2, 2], "bytes": 32}],
                }
            }
        }
    }
    with pytest.raises(ContractV3Refused) as exc_l4:
        contract_v3._l4_docs_const_bytes(tampered_docs, 8, forbid_sub32=True)
    assert exc_l4.value.code == "v3_disallowed_2d_float_const"


def test_v32_oob_nan_margin_refuses_minus_15pct_sqrt_crash_and_respects_positivity_floors() -> (
    None
):
    """`oob_nan_margin=0.15` catches `-15%` OOB NaN crashes while respecting `oob_positivity_floors`."""
    spec = _toy_v32_spec(oob_margin=0.15, oob_floors=((0, 1e-4),))
    rng = np.random.default_rng(42)
    x_tr = np.column_stack(
        [
            rng.uniform(0.5, 5.0, size=64),
            rng.uniform(-2.0, 2.0, size=64),
            rng.uniform(1.0, 10.0, size=64),
        ]
    )
    y_tr = np.column_stack(
        [
            0.5 * x_tr[:, 0] + 0.2 * x_tr[:, 1] + 0.1 * x_tr[:, 2],
            x_tr[:, 2] - x_tr[:, 1],
        ]
    )

    rec_oob_crash = load_recipe(
        {
            "config": {"steps": 64, "learning_rate": 0.005, "train_fraction": 0.5},
            "init": lambda k, _kit: {
                "physics": {"w": 0.1 * jax.random.normal(k, (3, 2), dtype=jnp.float64)},
                "trust": {
                    "tw": 0.01 * jax.random.normal(k, (3, 2), dtype=jnp.float64),
                    "tb": jnp.zeros((2,), dtype=jnp.float64),
                },
            },
            "forward": lambda p, xc, _xd, _kit: (
                xc @ p["physics"]["w"] + jnp.sqrt(xc[2] - 0.80) + jnp.sqrt(xc[0]),
                p["trust"]["tb"] + jnp.tanh(xc) @ p["trust"]["tw"],
            ),
        }
    )
    model_crash = trainer_v3.train_v3(
        spec, rec_oob_crash, x_tr, y_tr, seed=0, sigma_floor=np.array([0.01, 0.01])
    )
    with pytest.raises(ContractV3Refused) as exc_oob:
        auditor_v3.audit_model(spec, model_crash, x_tr)
    assert exc_oob.value.code == "v3_oob_nonfinite"

    rec_oob_safe = load_recipe(
        {
            "config": {"steps": 64, "learning_rate": 0.005, "train_fraction": 0.5},
            "init": lambda k, _kit: {
                "physics": {"w": 0.1 * jax.random.normal(k, (3, 2), dtype=jnp.float64)},
                "trust": {
                    "tw": 0.01 * jax.random.normal(k, (3, 2), dtype=jnp.float64),
                    "tb": jnp.zeros((2,), dtype=jnp.float64),
                },
            },
            "forward": lambda p, xc, _xd, _kit: (
                xc @ p["physics"]["w"]
                + jnp.sqrt(
                    0.5 * ((xc[2] - 0.80) + jnp.sqrt((xc[2] - 0.80) ** 2 + 1e-6)) + 1e-6
                )
                + jnp.sqrt(xc[0]),
                p["trust"]["tb"] + jnp.tanh(xc) @ p["trust"]["tw"],
            ),
        }
    )
    model_safe = trainer_v3.train_v3(
        spec, rec_oob_safe, x_tr, y_tr, seed=0, sigma_floor=np.array([0.01, 0.01])
    )
    rep_safe = auditor_v3.audit_model(spec, model_safe, x_tr)
    assert rep_safe["physics_laws"] == "PASSED"


def test_wave3a_specs_spatial_pod_and_port_contracts() -> None:
    """Verify all 4 Doors 5-8 exam_v3.json specs, spatial POD basis, positive sigma_floor, and typed MoE ports."""
    registry_v3._SPECS_CACHE = None

    loaded_ports: dict[str, dict[str, _LocalPortContract]] = {}
    for dom, cid, exp_in, exp_out in WAVE3A_DOORS:
        sp = registry_v3.spec_for(cid, "1.0", spec_dirs=[KITS_ROOT])
        assert isinstance(sp, ComponentSpec)
        assert sp.dtype == "float64"
        assert sp.n_inputs == exp_in
        assert sp.n_outputs == exp_out
        assert sp.n_trust == exp_out
        assert sp.max_nodes == 800
        assert sp.float_const_bytes_max == 1024
        assert sp.forbid_sub32_float_consts is True
        assert abs(sp.oob_nan_margin - 0.15) < 1e-12
        assert len(sp.oob_positivity_floors) >= 7
        assert sp.sigma_floor is not None and len(sp.sigma_floor) == exp_out
        assert all(v > 0.0 for v in sp.sigma_floor)

        assert len(sp.ports) >= 3
        by_name: dict[str, _LocalPortContract] = {}
        for raw_p in sp.ports:
            pc = _LocalPortContract.from_dict(raw_p)
            lim = sp.n_inputs if pc.slot == "x" else sp.n_outputs
            assert pc.indices is not None
            assert all(
                0 <= idx < lim for idx in pc.indices
            ), f"{cid}:{pc.name} index out of range"
            by_name[pc.name] = pc
        loaded_ports[dom] = by_name

        x_tr, y_tr, sf = registry_v3.default_train_data(sp)
        assert x_tr.shape[1] == exp_in and x_tr.dtype == np.float64
        assert y_tr.shape[1] == exp_out and y_tr.dtype == np.float64
        assert x_tr.shape[0] == y_tr.shape[0] and x_tr.shape[0] >= 64
        assert np.all(np.isfinite(x_tr)) and np.all(np.isfinite(y_tr))
        assert sf.shape == (exp_out,) and np.all(sf > 0.0)

    sp_cowos = registry_v3.spec_for(
        "cowos-pinfin-jet-coldplate", "1.0", spec_dirs=[KITS_ROOT]
    )
    assert "dietop_pod_1d" in sp_cowos.kit_tensors
    pod_1d = sp_cowos.kit_tensors["dietop_pod_1d"]
    assert (
        pod_1d.shape == (4, 21) and pod_1d.dtype == np.float64 and pod_1d.nbytes == 672
    )
    assert sum(arr.nbytes for arr in sp_cowos.kit_tensors.values()) <= 4096
    assert np.allclose(pod_1d @ pod_1d.T, np.eye(4), atol=1e-12)
    pod_2d_flat = np.stack(
        [np.outer(pod_1d[i], pod_1d[j]).ravel() for i, j in DIETOP_MODE_PAIRS], axis=0
    )
    assert pod_2d_flat.shape == (8, 441)
    assert np.allclose(pod_2d_flat @ pod_2d_flat.T, np.eye(8), atol=1e-12)

    p_warp_out = loaded_ports["warpage"]["tim_contact_out"]
    p_cowos_in = loaded_ports["cowos"]["die_thermal_in"]
    p_warp_out.validate_compatible_target(p_cowos_in)
    assert p_warp_out.channels[2] == "r_contact_k_m2_w" and p_warp_out.indices[2] == 8
    assert p_cowos_in.channels[2] == "r_contact_k_m2_w" and p_cowos_in.indices[2] == 9

    p_flex_in = loaded_ports["flexspline"]["wavegen_wrench_in"]
    p_flex_out = loaded_ports["flexspline"]["flexspline_wrench_out"]
    p_flex_out.validate_compatible_target(p_flex_in)
    assert len(p_flex_in.channels) == 6 and p_flex_in.units == (
        "N",
        "N",
        "N",
        "N*m",
        "N*m",
        "N*m",
    )

    p_ew_in = loaded_ports["endwinding"]["phase_drive_in"]
    p_ew_out = loaded_ports["endwinding"]["slot_ac_em_out"]
    p_ew_out.validate_compatible_target(p_ew_in)
    assert len(p_ew_in.channels) == 7
    p_ew_th = loaded_ports["endwinding"]["endwinding_thermal_out"]
    p_ew_th.validate_compatible_target(p_cowos_in)


@pytest.mark.parametrize(("dom", "cid", "exp_in", "exp_out"), WAVE3A_DOORS)
def test_wave3a_starter_kits_preflight_staging_binding_and_l4_build(
    dom: str, cid: str, exp_in: int, exp_out: int
) -> None:
    """All 4 starter kits pass staging.read_directory (0 colons), bind_recipe, preflight, L4 build, and doc hygiene."""
    registry_v3._SPECS_CACHE = None
    sp = registry_v3.spec_for(cid, "1.0", spec_dirs=[KITS_ROOT])
    tdir = KITS_ROOT / f"{cid}-template-1.0"
    for fname in (
        "recipe_v3.py",
        "recipe.py",
        "source-envelope.json",
        "recipe.json",
        "README.md",
        "SPEC.md",
        "EXAM_EXPLAINED.md",
    ):
        assert (tdir / fname).is_file(), f"Missing {tdir / fname}"

    # 1. Zero colons in submission/ filenames and valid staging.read_directory()
    sub_dir = tdir / "submission"
    assert all(":" not in p.name for p in sub_dir.iterdir())
    sub_digest, man_bytes, sub_files = staging.read_directory(sub_dir)
    assert sub_digest == staging.check(man_bytes, sub_files)

    # 2. Exact ConstructionRecipe binding against registered exam_registry.json / physical_material
    material = physical_material.bundle_material(cid, "1.0")
    kit_meta = material["construction_kit"]
    rec_json = json.loads((tdir / "recipe.json").read_text(encoding="utf-8"))
    bound = bind_recipe(
        rec_json,
        challenge_id=cid,
        challenge_version="1.0",
        train_digest=kit_meta["train_digest"],
        interface_digest=kit_meta["interface_digest"],
        construction_limits_digest=kit_meta["construction_limits_digest"],
    )
    assert bound.to_dict()["source"]["submission_digest"] == sub_digest

    # 3. Doc hygiene: public kit docs state in_range_accuracy, speed, and v3.2 1,024 B rules cleanly
    for md_name in ("README.md", "SPEC.md", "EXAM_EXPLAINED.md"):
        md_text = (tdir / md_name).read_text(encoding="utf-8")
        assert len(md_text.strip()) > 100, f"Empty doc {cid}/{md_name}"
    explained_text = (tdir / "EXAM_EXPLAINED.md").read_text(encoding="utf-8")
    assert "in_range_accuracy" in explained_text
    assert "speed" in explained_text
    assert "1,024 B" in explained_text

    # 4. Preflight (`CALIBRATED`, `errors=[]`) & Level-4 build_audit_and_infer_v3
    rec_py = contract_v3.load_recipe(tdir / "recipe.py")
    assert rec_py.kind == "component"

    pf = auditor_v3.preflight_kit(sp, tdir)
    assert pf["ok"] is True and pf["errors"] == [], f"{dom} preflight failed: {pf}"
    assert pf["laws"]["passed"] is True
    assert pf["self_trust"]["bucket"] == "CALIBRATED"
    assert pf["budgets"]["float_const_bytes"] <= 1024

    man_doc = json.loads(man_bytes.decode("utf-8"))
    fwd_dig = man_doc["documents"]["forward"]
    fwd_bytes = sub_files[fwd_dig]
    fwd_doc = json.loads(fwd_bytes.decode("utf-8"))
    l4_fb, _ = contract_v3._l4_docs_const_bytes(
        {"forward_graph.json": fwd_doc}, 8, forbid_sub32=True
    )
    assert l4_fb <= 1024
    assert len(fwd_doc["graphs"]["main"]["nodes"]) <= 800

    x_tr, y_tr, _ = registry_v3.default_train_data(sp)
    res_l4 = seam_adapter_v3.build_audit_and_infer_v3(
        cid,
        "1.0",
        rec_py.config,
        {fwd_dig: fwd_bytes},
        man_bytes,
        train_inputs=x_tr,
        train_targets=y_tr,
        infer_inputs=x_tr[:8],
    )
    assert res_l4["predictions"].shape == (8, exp_out)
    assert np.all(np.isfinite(res_l4["predictions"])) and np.all(
        np.isfinite(res_l4["sigma"])
    )
