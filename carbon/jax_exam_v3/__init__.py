"""Carbon-JAX v3: unbatched In<>Out contracts, XLA trainer, grad/law auditor, and F1 scorer."""
from __future__ import annotations

from . import adapter_v3 as _a
from . import contract_v3 as _c
from .auditor_v3 import audit_model, preflight_kit
from .registry_v3 import discover_specs, load_spec_dir, register_spec
from .scorer_v3 import grade_submission, seal_pack
from .trainer_v3 import V3TrainedModel, load_v3_state, save_v3_state, train_v3

SPECS_V3, build_and_audit_v3, register_statespace_spec, serves_v3, spec_for = _a.SPECS_V3, _a.build_and_audit_v3, _a.register_statespace_spec, _a.serves_v3, _a.spec_for
ComponentSpec, ContractV3Refused, PolicyInputs, PolicySpec, StateSpaceSpec, V3Recipe = _c.ComponentSpec, _c.ContractV3Refused, _c.PolicyInputs, _c.PolicySpec, _c.StateSpaceSpec, _c.V3Recipe
audit_contract_static, export_portable_graphs, inspect_legacy_king_v3, load_recipe, rollout_policy_closed_loop = _c.audit_contract_static, _c.export_portable_graphs, _c.inspect_legacy_king_v3, _c.load_recipe, _c.rollout_policy_closed_loop
__all__ = ["SPECS_V3", "ComponentSpec", "ContractV3Refused", "PolicyInputs", "PolicySpec", "StateSpaceSpec", "V3Recipe", "V3TrainedModel", "audit_contract_static", "audit_model", "build_and_audit_v3", "discover_specs", "export_portable_graphs", "grade_submission", "inspect_legacy_king_v3", "load_recipe", "load_spec_dir", "load_v3_state", "preflight_kit", "register_spec", "register_statespace_spec", "rollout_policy_closed_loop", "save_v3_state", "seal_pack", "serves_v3", "spec_for", "train_v3"]
