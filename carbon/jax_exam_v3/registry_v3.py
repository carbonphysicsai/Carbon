"""Declarative exam_v3.json discovery and dynamic plugin registry (zero hardcoded challenges)."""

from __future__ import annotations

import importlib
import json
from pathlib import Path
from typing import Any

import numpy as np

from . import contract_v3 as _c
from .contract_v3 import KIT_BYTES_MAX, ComponentSpec, ContractV3Refused, V3Spec

_ROOT = Path(__file__).resolve().parents[2]
_SPECS_CACHE: dict[tuple[str, str], V3Spec] | None = None


def _load_symbol(ref: str | None):
    if not ref:
        return None
    mod_name, attr = ref.split(":", 1)
    return getattr(importlib.import_module(mod_name), attr)


def load_spec_file(path: Path) -> V3Spec:
    raw = json.loads(path.read_text(encoding="utf-8"))
    kit_tensors = {
        k: np.asarray(e["data"], dtype=np.dtype(e["dtype"]))
        for k, e in raw.get("kit_tensors", {}).items()
    }
    kit_bytes = sum(int(arr.nbytes) for arr in kit_tensors.values())
    if kit_bytes > KIT_BYTES_MAX:
        raise ContractV3Refused(
            "v3_kit_budget_exceeded", f"{kit_bytes}>{KIT_BYTES_MAX}"
        )
    plugins, status, train_npz, sf = (
        raw.get("plugins", {}),
        str(raw.get("status", "open")),
        raw.get("train_npz"),
        raw.get("sigma_floor"),
    )
    train_path = str((path.parent / train_npz).resolve()) if train_npz else None
    sf_tup = tuple(float(v) for v in sf) if sf is not None else None
    max_n = int(raw["max_nodes"]) if raw.get("max_nodes") is not None else None
    raw_pf = raw.get("oob_positivity_floors", ())
    v32_kw = {
        "float_const_bytes_max": int(
            raw.get("float_const_bytes_max", _c.FLOAT_CONST_BYTES_MAX)
        ),
        "forbid_sub32_float_consts": bool(raw.get("forbid_sub32_float_consts", False)),
        "oob_nan_margin": float(raw.get("oob_nan_margin", 0.0)),
        "oob_positivity_floors": tuple(
            (int(k), float(v))
            for k, v in (raw_pf.items() if isinstance(raw_pf, dict) else raw_pf)
        ),
    }
    ports, kind, bnd = (
        tuple(dict(p) for p in raw.get("ports", ())),
        raw.get("kind", "component"),
        lambda k, d=(): tuple((float(a), float(b)) for a, b in raw.get(k, d)),
    )
    if kind == "policy":
        return _c.PolicySpec(
            raw["challenge_id"],
            raw["version"],
            int(raw["d_theta"]),
            int(raw.get("d_obs", raw.get("d_obs0", 0))),
            int(raw["d_ref"]),
            int(raw["d_u"]),
            int(raw["d_y"]),
            int(raw.get("d_h_max", 64)),
            int(raw.get("horizon", 50)),
            float(raw.get("dt_s", 0.05)),
            str(raw.get("tier", "embedded")),
            bnd("theta_bounds"),
            tuple(int(i) for i in raw.get("theta_disc_indices", ())),
            bnd("obs_0_bounds", raw.get("obs0_bounds", ())),
            bnd("ref_bounds"),
            bnd("u_bounds"),
            (
                tuple(float(v) for v in raw["u_slew_max"])
                if raw.get("u_slew_max") is not None
                else None
            ),
            int(raw.get("delay_steps", 1)),
            (
                tuple(float(v) for v in raw["obs_noise_std"])
                if raw.get("obs_noise_std") is not None
                else None
            ),
            int(raw.get("d_xi", 0)),
            bnd("xi_bounds") if raw.get("xi_bounds") is not None else None,
            int(raw.get("max_nodes", 256)),
            int(raw.get("param_budget_bytes", 65536)),
            float(raw.get("latency_budget_ms", raw.get("latency_cpu_ms", 15.0))),
            str(raw.get("dtype", "float64")),
            kit_tensors,
            sf_tup,
            _load_symbol(plugins.get("plant_step")),
            _load_symbol(plugins.get("law_check")),
            _load_symbol(plugins.get("score")),
            ports,
            status,
            train_path,
            **v32_kw,
        )
    if kind == "state_space":
        return _c.StateSpaceSpec(
            raw["challenge_id"],
            raw["version"],
            raw["tier"],
            raw["dtype"],
            int(raw["d_theta"]),
            int(raw["d_obs0"]),
            int(raw["d_u"]),
            int(raw["d_y"]),
            int(raw.get("d_z_max", 64)),
            int(raw.get("horizon", 50)),
            float(raw.get("dt_s", 0.1)),
            float(raw.get("latency_cpu_ms", 3.1)),
            bnd("theta_bounds"),
            bnd("obs0_bounds"),
            bnd("u_bounds"),
            kit_tensors,
            _load_symbol(plugins.get("law_check")),
            str(raw.get("physics_law_id", "passive_decay")),
            status,
            train_path,
            sf_tup,
            tuple(int(i) for i in raw.get("theta_disc_indices", ())),
            ports,
            max_nodes=max_n,
            score_transform=_load_symbol(plugins.get("score_transform")),
            **v32_kw,
        )
    return ComponentSpec(
        raw["challenge_id"],
        raw["version"],
        raw["tier"],
        raw["dtype"],
        tuple(int(i) for i in raw["cont_indices"]),
        tuple(int(i) for i in raw.get("disc_indices", ())),
        int(raw["n_inputs"]),
        int(raw["n_outputs"]),
        int(raw["n_trust"]),
        bnd("bounds"),
        kit_tensors,
        _load_symbol(plugins.get("trust_derive")),
        _load_symbol(plugins.get("score_transform")),
        _load_symbol(plugins.get("law_check")),
        _load_symbol(plugins.get("record_extractor")),
        tuple(float(v) for v in raw["law_scales"]) if raw.get("law_scales") else None,
        str(raw.get("physics_law_id", "generic")),
        float(raw.get("latency_cpu_ms", 15.0)),
        status,
        train_path,
        sf_tup,
        ports,
        (
            tuple(float(v) for v in raw["output_weights"])
            if raw.get("output_weights")
            else None
        ),
        max_nodes=max_n,
        **v32_kw,
    )


def load_spec_dir(spec_dir: Path | str) -> dict[tuple[str, str], V3Spec]:
    base, loaded = Path(spec_dir), {}
    for p in (
        [base / "exam_v3.json"]
        if (base / "exam_v3.json").is_file()
        else sorted(base.glob("*/exam_v3.json"))
    ):
        sp = load_spec_file(p)
        loaded[(sp.challenge_id, sp.version)] = sp
    return loaded


def discover_specs(
    extra_dirs: list[Path | str] | None = None,
) -> dict[tuple[str, str], V3Spec]:
    global _SPECS_CACHE
    if _SPECS_CACHE is None:
        _SPECS_CACHE = load_spec_dir(_ROOT / "kits")
    if extra_dirs:
        merged = dict(_SPECS_CACHE)
        for d in extra_dirs:
            merged.update(load_spec_dir(d))
        return merged
    return _SPECS_CACHE


def register_spec(spec: V3Spec) -> V3Spec:
    kit_bytes = sum(int(np.asarray(v).nbytes) for v in spec.kit_tensors.values())
    if kit_bytes > KIT_BYTES_MAX:
        raise ContractV3Refused(
            "v3_kit_budget_exceeded", f"{kit_bytes}>{KIT_BYTES_MAX}"
        )
    discover_specs()[(spec.challenge_id, spec.version)] = spec
    return spec


def serves_v3(
    challenge_id: str,
    version: str,
    *,
    spec_dirs: list[Path | str] | None = None,
    allow_retired: bool = False,
) -> bool:
    sp = discover_specs(spec_dirs).get((challenge_id, version))
    return sp is not None and (allow_retired or getattr(sp, "status", "open") == "open")


def spec_for(
    challenge_id: str,
    version: str,
    *,
    spec_dirs: list[Path | str] | None = None,
    allow_retired: bool = False,
) -> V3Spec:
    sp = discover_specs(spec_dirs).get((challenge_id, version))
    if sp is None:
        raise ContractV3Refused("v3_unknown_exam", f"{challenge_id}@{version}")
    if not allow_retired and getattr(sp, "status", "open") != "open":
        raise ContractV3Refused("v3_exam_retired", f"{challenge_id}@{version}")
    return sp


def default_train_data(spec: V3Spec) -> tuple[Any, np.ndarray, np.ndarray]:
    if not spec.train_npz_path or not Path(spec.train_npz_path).is_file():
        raise ContractV3Refused(
            "v3_train_npz_missing", f"{spec.challenge_id}@{spec.version}"
        )
    with np.load(spec.train_npz_path, allow_pickle=False) as arc:
        if isinstance(spec, _c.PolicySpec):
            base = _c.PolicyInputs(
                arc["theta"].copy(), arc["obs_0"].copy(), arc["ref_seq"].copy()
            )
            inputs: Any = (*base, arc["xi"].copy()) if "xi" in arc else base
            targets = (arc["targets"] if "targets" in arc else arc["y_seq"]).copy()
        elif isinstance(spec, _c.StateSpaceSpec):
            inputs = (arc["theta"].copy(), arc["obs_0"].copy(), arc["u_seq"].copy())
            targets = (arc["targets"] if "targets" in arc else arc["y_seq"]).copy()
        else:
            inputs, targets = arc["inputs"].copy(), arc["targets"].copy()
    return (
        inputs,
        targets,
        np.asarray(
            spec.sigma_floor if spec.sigma_floor is not None else 0.0, dtype=np.float64
        ),
    )
