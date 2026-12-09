"""Motor 1.11 as a POOL-ONLY exam (`20 -> 248`, `+11` Trust), reached through its version-overlay dispatch.

Extends `motor19_pool_only.py`'s pattern for the 1.11 interface:
- 20 continuous inputs (`carbon.motor.motor111_inputs`): `J in [0, 24]`, `angle in [-5, 48]`,
  `speed_rpm in [500, 6000]`, `housing_temp_c in [25, 85]`, `magnet_br_scale_1..8`;
- 248 outputs (`carbon.motor.row111`): `torque_nm[60]`, `phase_flux_linkage_wb_A/B/C[180]`,
  `magnet_min_b_t`, `magnet_b5_t`, `iron_and_magnet_loss_w_per_m`, `winding_temp_c`, `magnet_temp_c`,
  `limit_crossing_j`, `winding_peak_temp_c`, `magnet_peak_temp_c`;
- Registers `EMF_OUTPUTS` (`back_emf_open_circuit`, `ke_ll_loaded`) and all 1.11 companion scalars;
- Physics gates on thermal peak/mean/housing bounds, non-negative iron+magnet loss, non-negative
  limit_crossing_j, torque motoring & sign laws (`PROBE_BOUNDS` for 1.11).

DEVELOPMENT only: no qualification, weight, reward or LIVE authority.
"""

from __future__ import annotations

import dataclasses
import sys

from carbon.motor import domain, motor111_inputs, row111
from carbon.scoring import motor18_dual_pack as m18
from carbon.scoring import motor19_dual_pack as m19
from carbon.scoring import motor_physics
from carbon.scoring import pool_only_pack as common

CHALLENGE = "electric-motor-magnetics"
VERSION = "1.11"
VERSIONS = (VERSION,)
KIND = "motor"
TRAIN = "motor-dev-train-1p11-v1"
METHOD = "motor-1.11-pool-only.v1"
PACK_SUFFIX = "-pool-only"
POOL_VERSIONS: dict = {}
CONFIG_KEYS = frozenset({"pool_versions", "version"})
Refused = common.Refused
REPEAT_GATE = "pool_repeat_agreement"
LAW_GATE = "physics_laws"
LAW_MARGINS = {"linear_in_current": None, "zero_current_torque": None}

EMF_OUTPUTS = ("back_emf_open_circuit", "ke_ll_loaded")
SCALAR_OUTPUTS = row111.SCALARS
COMPANION_OUTPUTS = ("mean_torque_nm", "ripple_pk_pk_nm", *SCALAR_OUTPUTS)
CONDITION_VARIABLES = (
    "current_density_a_mm2",
    "current_angle_deg",
    "speed_rpm",
    "housing_temp_c",
)
DESIGN_VARIABLES = tuple(n for n in motor111_inputs.INPUTS if n not in CONDITION_VARIABLES)

INPUT_BOUNDS = dict(motor111_inputs.KIT_BOUNDS)
PROBE_BOUNDS_DICT = {
    **INPUT_BOUNDS,
    "current_density_a_mm2": (1.0, 16.0),
}
PROBE_BOUNDS = tuple(PROBE_BOUNDS_DICT[name] for name in motor111_inputs.INPUTS)
SIGN_GATES = motor_physics.SIGN_GATES

ROW = row111.ROW
split = row111.split
linkages = row111.linkages

FILES = (
    "motor111_pool.py",
    "pool_only_pack.py",
    "motor19_dual_pack.py",
    "motor18_dual_pack.py",
    "motor_sealed_dual_pack.py",
    "motor_dual_pack.py",
    "motor_physics.py",
    "pool_law_probes.py",
    "probe_design.py",
    "pair_read_bound.py",
    "producer_successor_v2.py",
    "sealed_pack_writer.py",
    "../motor/motor111_inputs.py",
    "../motor/row111.py",
)

_SELF = sys.modules[__name__]
PRACTICE_ONLY = "motor111_dev_bank_is_practice_only"


def input_names():
    return list(motor111_inputs.INPUTS)


def _sl():
    from carbon.scoring import motor_sealed_dual_pack

    return motor_sealed_dual_pack


def __getattr__(name):
    if name in ("OUTPUT", "MINIMUM_LEGS"):
        return getattr(_sl(), name)
    raise AttributeError(name)


def physics_contract():
    from carbon.challenge_registry import exam_build

    built = exam_build.module(CHALLENGE, VERSION)
    if built is not None:
        return built.physics_contract(CHALLENGE, VERSION)
    return _sl().physics_contract()


def graded_outputs():
    return (
        "mean_torque_nm",
        "ripple_pk_pk_nm",
        *EMF_OUTPUTS,
        *SCALAR_OUTPUTS,
    )


def valid_geometry(x) -> bool:
    case8 = dict(zip(domain.INPUTS, x[:8], strict=True))
    return not domain.validity(case8)


def ke_ll(raw):
    from carbon.motor import back_emf

    lam = linkages(raw)
    return None if lam is None else tuple(back_emf.ke_line(lam))


def _torque(raw):
    parts = split(raw)
    return None if parts is None else parts["torque_nm"]


# -- the pool-only pack pieces --------------------------------------------------------------------------------------------


def is_pool_bank(bank) -> bool:
    return common.is_pool_bank(bank)


def definition(*, bank, train_raw):
    del train_raw
    return common.definition(bank, method=METHOD, graded_outputs=graded_outputs())


def validate_definition(definition, *, native_summary_rule=None):
    del native_summary_rule
    return common.validate_definition(
        definition, method=METHOD, graded_outputs=graded_outputs()
    )


def applied_pack(*, bank_rows=(), **_):
    applied = common.applied_pack(_sl().applied_pack(), bank_rows)
    return {**applied, "hard_gates": [REPEAT_GATE, LAW_GATE]}


measure = common.measure


# -- pool adapter, physics gates, repeat gate, law gate -------------------------------------------------------------------


def pool_adapter(version=VERSION):
    from carbon.motor import exam
    from carbon.scoring.pool_adapters import PoolAdapter, PoolAdapterRefused

    if version not in VERSIONS:
        raise PoolAdapterRefused("motor111_pool_adapter_is_for_1.11_only")
    names = tuple(motor111_inputs.INPUTS)
    gates = m18.gates18

    def derive(inputs, raw):
        parts = split(raw)
        if parts is None:
            return None
        curve = parts["torque_nm"]
        if exam.FAIL in gates(curve, inputs).values():
            return None
        wave = ke_ll(raw)
        return {
            "mean_torque_nm": sum(curve) / len(curve),
            "ripple_pk_pk_nm": max(curve) - min(curve),
            **dict.fromkeys(EMF_OUTPUTS, wave),
            **{name: parts[name] for name in SCALAR_OUTPUTS},
        }

    return PoolAdapter(
        kind=KIND,
        version=version,
        input_names=names,
        design_names=DESIGN_VARIABLES,
        condition_names=CONDITION_VARIABLES,
        outputs=graded_outputs(),
        objective="ripple_pk_pk_nm",
        sense="min",
        limits=(),
        derive=derive,
        registered_u={},
    )


def physics_gates(version=VERSION):
    """Motor 1.11 per-row physics gates: 1.8 torque gates + thermal/peak/loss/crossing invariants."""
    from carbon.motor import exam
    from carbon.scoring.pool_adapters import PhysicsGates

    base_names = tuple(g.gate_id for g in exam.GATES if g.gate_id != "paired_repeat")
    extra_names = (
        "winding_peak_not_below_mean",
        "magnet_peak_not_below_mean",
        "winding_temp_not_below_housing",
        "magnet_temp_not_below_housing",
        "loss_nonnegative",
        "limit_crossing_j_nonnegative",
    )
    names = (*base_names, *extra_names)
    gates = m18.gates18

    def failed(inputs, raw):
        parts = split(raw)
        if parts is None:
            return ("schema_finite",)
        curve = parts["torque_nm"]
        verdicts = gates(curve, inputs)
        out = [n for n, v in verdicts.items() if v == exam.FAIL]
        if parts["winding_peak_temp_c"] < parts["winding_temp_c"] - 1e-6:
            out.append("winding_peak_not_below_mean")
        if parts["magnet_peak_temp_c"] < parts["magnet_temp_c"] - 1e-6:
            out.append("magnet_peak_not_below_mean")
        housing = None
        if isinstance(inputs, dict):
            housing = inputs.get("housing_temp_c")
        elif isinstance(inputs, (list, tuple)) and len(inputs) == len(motor111_inputs.INPUTS):
            housing = inputs[motor111_inputs.INPUTS.index("housing_temp_c")]
        if type(housing) in (int, float) and not isinstance(housing, bool):
            if parts["winding_temp_c"] < float(housing) - 1.0:
                out.append("winding_temp_not_below_housing")
            if parts["magnet_temp_c"] < float(housing) - 1.0:
                out.append("magnet_temp_not_below_housing")
        if parts["iron_and_magnet_loss_w_per_m"] < 0.0:
            out.append("loss_nonnegative")
        if parts["limit_crossing_j"] < 0.0:
            out.append("limit_crossing_j_nonnegative")
        return tuple(sorted(set(out)))

    return PhysicsGates(KIND, version, names, failed)


class RepeatGate:
    name = REPEAT_GATE

    @staticmethod
    def failed(inputs, raw, twins):
        del inputs
        from carbon.motor import exam

        curve = _torque(raw)
        if curve is None:
            return False
        others = [_torque(twin) for twin in twins]
        if any(other is None for other in others):
            return True
        pairs = [(curve, other) for other in others]
        pairs += [(others[i], others[i + 1]) for i in range(len(others) - 1)]
        return any(
            exam.gates({"torque_nm": a}, {"torque_nm": b})["paired_repeat"] != exam.PASS
            for a, b in pairs
        )


class LawGate:
    """Sign laws and positive torque on private probes over 1.11's 20-input space."""

    name = LAW_GATE

    @staticmethod
    def failed(document, answers):
        from statistics import fmean

        from carbon.scoring import pool_law_probes, probe_design

        curves = [_torque(raw) for raw in answers]
        if any(curve is None for curve in curves):
            return ["probe_prediction_invalid"]
        means = [motor_physics.mean_torque(curve) for curve in curves]
        groups = probe_design.groups(pool_law_probes.indexed(document))
        if any(means[group["base"]] <= 0 for group in groups):
            return ["mean_torque_positive"]
        failed = []
        for output, name, sign in SIGN_GATES:
            dim = motor111_inputs.INPUTS.index(name)
            slopes = []
            for group in groups:
                base, (plus, minus) = group["base"], group["dims"][dim]
                x = [document["rows"][i]["inputs"][name] for i in (plus, minus, base)]
                slopes.append(
                    ((means[plus] - means[minus]) / means[base])
                    / ((x[0] - x[1]) / x[2])
                )
            if fmean(slopes) * sign <= 0:
                failed.append(f"{output}~{name}")
        return sorted(failed)


def official_binding(version=VERSION):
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
        repeat_gate=RepeatGate(),
        law_gate=LawGate(),
    )


def _official_binding_1_11():
    return official_binding(VERSION)


BINDINGS = {VERSION: _official_binding_1_11}


# -- development bank & adapter ------------------------------------------------------------------------------------------


def _dev_bank(version=VERSION):
    from carbon.challenge_kit import physical_public_train
    from carbon.scoring import motor_dev_grid

    if version not in VERSIONS:
        raise ValueError("motor111_dev_bank_is_for_1.11_only")
    train = physical_public_train.load_public_train(CHALLENGE, version)
    case_ids = tuple(train["case_ids"])
    inputs = train["inputs"].copy()
    references = train["targets"].copy()
    if (
        not case_ids
        or len(set(case_ids)) != len(case_ids)
        or inputs.shape != (len(case_ids), len(motor111_inputs.INPUTS))
        or references.shape != (len(case_ids), row111.WIDTH)
    ):
        raise ValueError("motor111_dev_bank_train_shape")
    inputs.setflags(write=False)
    references.setflags(write=False)
    provenance = train["provenance"]
    return {
        "case_ids": case_ids,
        "cohorts": (motor_dev_grid.PRACTICE,) * len(case_ids),
        "inputs": inputs,
        "references": references,
        "reference_records": [{"status": "OK", "case_id": case} for case in case_ids],
        "reference_present": (True,) * len(case_ids),
        "solver_evidence": b"motor111-train:"
        + str(provenance.get("train_sha256", "")).encode("ascii"),
    }


def _dev_adapter(version=VERSION):
    from carbon.challenge_kit import version_registry
    from carbon.scoring import motor_dev_grid
    from carbon.scoring import physical_dual_pack as physical

    if version not in VERSIONS:
        raise ValueError("motor111_dev_adapter_is_for_1.11_only")
    dev_eval = version_registry.entry(CHALLENGE, version).development_evaluation
    if dev_eval is None:
        return sealed_adapter(version)
    evaluation, case_id = dev_eval

    class _Adapter(physical.Variant):
        FILES = (*_SELF.FILES, "motor_dev_grid.py")

        def definition(self, *, bank, train_raw):
            grid = motor_dev_grid.grid_bank(bank)
            if not len(grid["case_ids"]):
                raise _sl().Refused(PRACTICE_ONLY)
            return definition(bank=grid, train_raw=train_raw)

        def measure(self, *, bank_rows, outputs, repeats, **rest):
            keep = [
                i
                for i, r in enumerate(bank_rows)
                if r["cohort"] != motor_dev_grid.PRACTICE
            ]
            if not keep:
                raise _sl().Refused(PRACTICE_ONLY)
            return common.measure(
                bank_rows=[bank_rows[i] for i in keep],
                outputs=[outputs[i] for i in keep],
                repeats=[[row[i] for i in keep] for row in repeats],
                **rest,
            )

    return _Adapter(_SELF, version, evaluation, case_id)


# -- the overlay dispatch -------------------------------------------------------------------------------------------------


def sealed_adapter(version):
    if version not in VERSIONS or version not in POOL_VERSIONS:
        return None
    from carbon.scoring import pool_version

    evaluation, case_id = POOL_VERSIONS[version]
    return pool_version.variant(
        _SELF, version, evaluation, case_id, challenge_id=CHALLENGE
    )


def _adapter_for_bank(bank, version):
    if not is_pool_bank(bank):
        raise Refused("motor_pool_only_bank_population")
    return sealed_adapter(version)


def _writer(root, bank, *, version=VERSION, **platform):
    from carbon.challenge_kit import motor_sealed_pack
    from carbon.scoring import sealed_pack_writer

    if version not in VERSIONS:
        raise ValueError("motor111_pool writes Motor 1.11 packs only")
    adapter = sealed_adapter(version)
    if adapter is None:
        raise ValueError("Motor 1.11's overlay entry is not installed")
    return sealed_pack_writer.write(
        adapter,
        motor_sealed_pack,
        root,
        bank,
        challenge=CHALLENGE,
        version=version,
        is_sealed_bank=is_pool_bank,
        refusal=Refused("motor_pool_only_bank_population"),
        pack_suffix=PACK_SUFFIX,
        **platform,
    )


def dispatch(config):
    """The overlay dispatch: registers Motor 1.11 EMF waveforms, all 1.11 companions, pair bound,
    pool binding, and dev bank."""
    if (
        type(config) is not dict
        or "pool_versions" not in config
        or set(config) - CONFIG_KEYS
    ):
        raise ValueError("Motor 1.11's pool-only dispatch config is malformed")
    version = config.get("version", VERSION)
    if version not in VERSIONS:
        raise ValueError("Motor 1.11's pool-only dispatch config names an unknown version")
    pair = m19._pool_versions({"pool_versions": config["pool_versions"]})
    known = POOL_VERSIONS.get(version)
    if known is not None and known != pair:
        raise ValueError("Motor 1.11 is already dispatched with other pool versions")
    from carbon.scoring import dev_grid, pair_read_bound, pool_grader, pool_version

    POOL_VERSIONS[version] = pair
    for name in EMF_OUTPUTS:
        pool_grader.register_waveform_output(name, m18._waveform_output())
    for name in COMPANION_OUTPUTS:
        pool_grader.register_companion_output(name)
    pair_read_bound.size_produce(CHALLENGE, version)
    pool_version.register_binding(KIND, version, BINDINGS[version])
    dev_grid.register(
        CHALLENGE,
        version,
        bank=_dev_bank,
        adapter=_dev_adapter,
    )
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
