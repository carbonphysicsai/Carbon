"""Thin adapter facade delegating lazily to registry_v3 (zero eager plugin imports)."""

from __future__ import annotations

import collections.abc
from pathlib import Path
from typing import Any

import numpy as np

from .auditor_v3 import audit_model
from .contract_v3 import StateSpaceSpec
from .registry_v3 import default_train_data as _registry_train_data, discover_specs, register_spec, serves_v3, spec_for
from .trainer_v3 import V3TrainedModel, save_v3_state, train_v3


class _LazySpecs(collections.abc.MutableMapping):
    def __getitem__(self, k): return discover_specs()[k]
    def __setitem__(self, k, v): discover_specs()[k] = v
    def __delitem__(self, k): del discover_specs()[k]
    def __iter__(self): return iter(discover_specs())
    def __len__(self): return len(discover_specs())


SPECS_V3 = _LazySpecs()


def register_statespace_spec(spec: StateSpaceSpec) -> StateSpaceSpec:
    return register_spec(spec)  # type: ignore[return-value]


def default_train_data(challenge_id: str, version: str, *, spec_dirs: list[Path | str] | None = None) -> tuple[Any, np.ndarray, np.ndarray]:
    return _registry_train_data(spec_for(challenge_id, version, spec_dirs=spec_dirs))


def build_and_audit_v3(
    challenge_id: str, version: str, recipe_source: Any, *, train_inputs: Any = None,
    train_targets: np.ndarray | None = None, seed: int = 0, out_dir: Path | str | None = None,
    spec_dirs: list[Path | str] | None = None,
) -> tuple[V3TrainedModel, dict[str, Any]]:
    sp = spec_for(challenge_id, version, spec_dirs=spec_dirs)
    sf: Any = 0.0
    if train_inputs is None or train_targets is None:
        train_inputs, train_targets, sf = _registry_train_data(sp)
    model = train_v3(sp, recipe_source, train_inputs, train_targets, seed=seed, sigma_floor=sf)
    audit = audit_model(sp, model, train_inputs)
    if out_dir is not None:
        save_v3_state(model, out_dir)
    return model, audit
