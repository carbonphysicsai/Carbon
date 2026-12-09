"""Ribbed Bracket 2.2's pool-only adapter, reached through its version-overlay dispatch (`version_overlay`).

Path B 29 -> 24 (+24 Trust) interface:
- 29 inputs (identical order to RB 2.0/2.1, `rib_count` in {2, 3});
- 24 graded outputs (`f08_v2_train.GRADED_OUTPUTS` + ``gauge1_root_plate_exx_per_n`` and
  ``gauge2_rib_top_exx_per_n`` in ``dimensionless_per_newton``);
- ``cad_mass_kg`` derived from ``f08_22_mass.cad_mass_kg`` (exact CAD boolean union mass);
- G1-G5 validity gates on the 24 finite outputs.
"""

from __future__ import annotations

import hashlib
import math
import sys
from itertools import pairwise

from carbon.scoring import f08_22_mass

CHALLENGE = "f08-ribbed-bracket"
VERSION = "2.2"
VERSIONS = (VERSION,)
KIND = "f08"
METHOD = "f08-2.2-pool-only.v1"
PACK_SUFFIX = "-pool-only"
POOL_VERSIONS: dict = {}
CONFIG_KEYS = frozenset({"pool_versions", "version"})
BAND_HZ = (80.0, 600.0)
ROUNDING_ALLOWANCE = 1e-3
DESIGN_NAMES = (
    "length_mm",
    "width_mm",
    "thickness_mm",
    "rib_height_mm",
    "rib_thickness_mm",
    "relief_length_mm",
    "fillet_radius_mm",
)
OBJECTIVE = "cad_mass_kg"
OUTPUT = {
    "quantity": "f08_2p2_24[deck 7, modes_hz 1-10, patch 3, tip 0-1, gauges 1-2]",
    "unit": "per output (columns24)",
}
MINIMUM_LEGS = ("A", "D")
FILES = ("f08_22_pool.py", "f08_22_mass.py", "sealed_pack_writer.py")

EXTRA_OUTPUTS = (
    "gauge1_root_plate_exx_per_n",
    "gauge2_rib_top_exx_per_n",
)

_VON_MISES = (
    "static_fillet_stress_mpa_per_n",
    "dynamic_fillet_stress_mpa_per_n",
    "dynamic_fillet_stress_base_mpa_per_g",
)
_PRINCIPALS = (
    "patch_dynamic_max_principal_at_vm_frequency",
    "patch_static_max_principal",
)
_MODES = ("first_mode_hz", *(f"modes_hz_{i}" for i in range(1, 11)))
_PATCH_FREQUENCY = "patch_dynamic_frequency_hz"
_FREQUENCIES = (*_MODES, _PATCH_FREQUENCY)
GATES = (
    "g1_finite",
    "g2_frequency_positive",
    "g3_modes_non_decreasing",
    "g4_stress_non_negative",
    "g5_patch_frequency_in_band",
)

DOCUMENT_SCHEMA = "carbon.f08.sealed-batch-2p2.v1"
EVIDENCE_SCHEMA = "carbon.f08.sealed-batch-evidence-2p2.v1"
POPULATION = "SEALED_EXAM_POOL_ONLY_2P2"
DECISION_COVERAGE = "POOL_EXAM_AND_MENUS"
MASS_REL = 1e-9


class Refused(ValueError):
    """A typed refusal of the RB 2.2 pack (never a candidate's failure)."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _require(condition, code):
    if not condition:
        raise Refused(code)


def _train():
    from carbon.challenge_kit import f08_v2_train

    return f08_v2_train


def input_names(version=VERSION):
    _require(version in VERSIONS, "f08_22_is_for_2.2_only")
    return tuple(_train().INPUT_NAMES)


def graded_outputs():
    return (*_train().GRADED_OUTPUTS, *EXTRA_OUTPUTS)


def condition_names():
    return tuple(n for n in input_names() if n not in DESIGN_NAMES)


def physics_contract():
    """No generated physics contract: the pack's own role is the version's registration."""


# -- the 24-wide answer --------------------------------------------------------------------------------------------------


def answer(raw):
    """``{output: value}`` of a whole 24-wide 2.2 answer in `graded_outputs` order, or None."""
    names = graded_outputs()
    try:
        values = [float(v) for v in raw]
    except (TypeError, ValueError):
        return None
    if len(values) != len(names):
        return None
    return dict(zip(names, values, strict=True))


def failed_gates(raw):
    """Sorted names of the G1-G5 gates a raw 24-column answer row fails (empty = passes)."""
    row = answer(raw)
    if row is None or not all(math.isfinite(v) for v in row.values()):
        return ("g1_finite",)
    failed = []
    if not all(row[name] > 0 for name in _FREQUENCIES):
        failed.append("g2_frequency_positive")
    modes = [row[name] for name in _MODES]
    slack = ROUNDING_ALLOWANCE
    if any(
        later < earlier - slack * abs(earlier) for earlier, later in pairwise(modes)
    ):
        failed.append("g3_modes_non_decreasing")
    if not all(row[name] >= 0 for name in (*_VON_MISES, *_PRINCIPALS)):
        failed.append("g4_stress_non_negative")
    low, high = BAND_HZ
    if not low * (1 - slack) <= row[_PATCH_FREQUENCY] <= high * (1 + slack):
        failed.append("g5_patch_frequency_in_band")
    return tuple(sorted(failed))


def derive_answer(inputs, raw):
    """The 24 outputs of a finite 24-wide answer plus ``cad_mass_kg`` from the inputs, or None."""
    row = answer(raw)
    if row is None or not all(math.isfinite(v) for v in row.values()):
        return None
    try:
        mass = f08_22_mass.cad_mass_kg(inputs)
    except f08_22_mass.MassRefused:
        return None
    return {**row, OBJECTIVE: mass}


# -- the pool binding ----------------------------------------------------------------------------------------------------


def pool_adapter(version=VERSION):
    """2.2's `PoolAdapter`: 24 graded outputs plus exact union mass, menu roles, no hardcoded limits."""
    from carbon.scoring.pool_adapters import PoolAdapter, PoolAdapterRefused

    if version not in VERSIONS:
        raise PoolAdapterRefused("f08_22_pool_adapter_is_for_2.2_only")
    return PoolAdapter(
        kind=KIND,
        version=version,
        input_names=input_names(version),
        design_names=DESIGN_NAMES,
        condition_names=condition_names(),
        outputs=(*graded_outputs(), OBJECTIVE),
        objective=OBJECTIVE,
        sense="min",
        limits=(),
        derive=derive_answer,
        registered_u={},
    )


def physics_gates(version=VERSION):
    """G1-G5 on every pool answer of 2.2."""
    from carbon.scoring.pool_adapters import PhysicsGates

    return PhysicsGates(KIND, version, GATES, lambda _inputs, raw: failed_gates(raw))


def official_binding(version=VERSION):
    """2.2's OFFICIAL pool binding; proof-suite controls refuse."""
    from carbon.scoring import pool_adapters, pool_plugin

    chosen = pool_adapter(version)

    def not_official(*_args, **_kwargs):
        raise pool_adapters.PoolAdapterRefused(
            "proof_suite_input_is_not_part_of_the_official_grade"
        )

    return pool_plugin.ChallengeBinding(
        kind=KIND,
        version=version,
        input_names=chosen.input_names,
        design_names=chosen.design_names,
        derive=chosen.derive,
        raw_u=not_official,
        train_mean_row=not_official,
        serve_good=not_official,
        serve_train=not_official,
        serve_default=not_official,
        train_box=not_official,
        to_model_space=None,
        physics_gates=physics_gates(version),
    )


BINDINGS = {VERSION: official_binding}


# -- the pool-only pack pieces & sealed record helper -------------------------------------------------------------------


def _sha(raw: bytes) -> str:
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _no_sealed_rows(rest) -> bool:
    return (
        type(rest) is dict
        and type(rest.get("cohorts")) in (tuple, list)
        and len(rest["cohorts"]) == 0
    )


def is_pool_bank(bank) -> bool:
    from carbon.scoring import pool_version

    return pool_version.is_pool_bank(bank, _no_sealed_rows)


def definition(*, bank, train_raw):
    del train_raw
    evidence = bank.get("solver_evidence") if type(bank) is dict else None
    _require(type(evidence) is bytes and evidence, "f08_22_evidence_unavailable")
    _require(_no_sealed_rows(bank), "f08_22_bank_holds_a_sealed_row")
    return {
        "sealed_method": METHOD,
        "pool_only": True,
        "graded_outputs": list(graded_outputs()),
        "reference_receipt_sha256": _sha(evidence),
    }


def validate_definition(definition, *, native_summary_rule=None):
    del native_summary_rule
    receipt = (
        definition.get("reference_receipt_sha256") if type(definition) is dict else None
    )
    _require(
        type(definition) is dict
        and definition.get("sealed_method") == METHOD
        and definition.get("pool_only") is True
        and definition.get("graded_outputs") == list(graded_outputs())
        and type(receipt) is str
        and receipt.startswith("sha256:")
        and len(receipt) == 71,
        "f08_22_definition",
    )
    return definition


def applied_pack(*, bank_rows=(), **_):
    from carbon.scoring import f08_sealed_dual_pack

    _require(not list(bank_rows), "f08_22_bank_holds_a_sealed_row")
    return {**f08_sealed_dual_pack.applied_pack(), "hard_gates": []}


def measure(**_):
    raise Refused("f08_22_has_no_base_measure")


def private_roles(bank) -> dict[str, bytes]:
    from carbon.challenge_kit.f08_sealed_pack import private_roles as roles

    return roles(bank)


def _finite(value) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _record_value(record, name: str):
    outputs = record.get("outputs")
    auxiliary = record.get("auxiliary")
    if name in ("gauge1_root_plate_exx_per_n", "gauge2_rib_top_exx_per_n"):
        if type(outputs) is dict and name in outputs:
            return outputs[name]
        gauges = auxiliary.get("gauges") if type(auxiliary) is dict else None
        gkey = "G1" if name.startswith("gauge1_") else "G2"
        gblock = gauges.get(gkey) if type(gauges) is dict else None
        if type(gblock) is dict:
            return gblock.get("exx_per_n")
        return None
    if name.startswith("modes_hz_"):
        index = int(name[len("modes_hz_") :])
        modes = auxiliary.get("modes_hz") if type(auxiliary) is dict else None
        return modes[index] if type(modes) is list and len(modes) > index else None
    if name.startswith("tip_static_displacement_mm_per_n_"):
        index = int(name[len("tip_static_displacement_mm_per_n_") :])
        tip = (
            auxiliary.get("tip_static_displacement_mm_per_n")
            if type(auxiliary) is dict
            else None
        )
        return tip[index] if type(tip) is list and len(tip) > index else None
    if name.startswith("patch_"):
        patch = auxiliary.get("patch") if type(auxiliary) is dict else None
        block = (
            (patch.get("2.2") or patch.get("2.0"))
            if type(patch) is dict
            else None
        )
        subkey = name[len("patch_") :]
        if type(block) is dict and subkey in block:
            return block.get(subkey)
    return outputs.get(name) if type(outputs) is dict else None


def truths_from_record(record) -> dict:
    """Extract the 24 graded truths from an OK RESULTS record."""
    _require(type(record) is dict, "f08_22_record_malformed")
    _require(record.get("status") == "OK", "f08_22_record_not_ok")
    truths = {}
    for name in graded_outputs():
        value = _record_value(record, name)
        _require(_finite(value), "f08_22_record_value_missing")
        truths[name] = float(value)
    return truths


# -- the overlay dispatch ------------------------------------------------------------------------------------------------


def sealed_adapter(version):
    if version not in VERSIONS or version not in POOL_VERSIONS:
        return None
    from carbon.scoring import pool_version

    evaluation, case_id = POOL_VERSIONS[version]
    return pool_version.variant(
        _SELF, version, evaluation, case_id, challenge_id=CHALLENGE
    )


def _adapter_for_bank(bank, version):
    _require(is_pool_bank(bank), "f08_22_bank_population")
    return sealed_adapter(version)


def _writer(root, bank, *, version=VERSION, **platform):
    from carbon.scoring import sealed_pack_writer

    if version not in VERSIONS:
        raise ValueError("f08_22_pool writes RB 2.2 packs only")
    adapter = sealed_adapter(version)
    if adapter is None:
        raise ValueError("RB 2.2's overlay entry is not installed")
    return sealed_pack_writer.write(
        adapter,
        _SELF,
        root,
        bank,
        challenge=CHALLENGE,
        version=version,
        is_sealed_bank=is_pool_bank,
        refusal=Refused("f08_22_bank_population"),
        pack_suffix=PACK_SUFFIX,
        **platform,
    )


def _pool_versions(config):
    if type(config) is not dict or not config or set(config) - CONFIG_KEYS:
        raise ValueError("RB 2.2's dispatch config is malformed")
    pair = config.get("pool_versions")
    if (
        type(pair) not in (list, tuple)
        or len(pair) != 2
        or not all(type(part) is str and part for part in pair)
    ):
        raise ValueError("RB 2.2's dispatch config needs pool_versions")
    version = config.get("version", VERSION)
    if version not in VERSIONS:
        raise ValueError("RB 2.2's dispatch config names an unknown version")
    return version, tuple(pair)


def dispatch(config):
    """Overlay dispatch registering RB 2.2 in ``f08_sealed_dual_pack`` and ``pool_version``."""
    version, pair = _pool_versions(config)
    known = POOL_VERSIONS.get(version)
    if known is not None and known != pair:
        raise ValueError("RB 2.2 is already dispatched with other pool versions")
    POOL_VERSIONS[version] = pair
    from carbon.scoring import pool_grader, pool_version

    pool_grader.register_companion_output(OBJECTIVE)
    pool_version.register_binding(KIND, version, BINDINGS[version])
    return {
        "challenge": CHALLENGE,
        "version": version,
        "pool_versions": pair,
        "adapter": sealed_adapter,
        "adapter_for_bank": _adapter_for_bank,
        "writer": _writer,
    }


def producer_digest():
    from carbon.scoring import physical_dual_pack as physical

    return physical.producer_digest(_SELF)


_SELF = sys.modules[__name__]
