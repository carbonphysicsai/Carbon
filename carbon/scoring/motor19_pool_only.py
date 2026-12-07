"""Motor 1.9 as a POOL-ONLY exam (owner D-POOL-INVERSE-PER-ROUND: design value has no fixed small sealed cap), reached
only through its version-overlay dispatch (`version_overlay`).

The interface, the derive, the physics gates and the pool binding are Motor 1.9's own (`motor19_dual_pack`, whose bytes do
not move). What changes is the sealed side: no 5 x 6 grid, no probes and no grid measure, so

- **A** comes from the pool exam with its physics block, on the class-drawn hidden designs;
- **D** is the menu D, capped per set by that set's own physics A (`pool_exam`'s pool-only rule). The worst-of-30 margin
  C, which capped D in 1.8, does not exist here;
- **the gates** are the pool's own: Motor's physics gates on every pool row, speed and in-range accuracy, and two of this
  module: `REPEAT_GATE`, today's ``paired_repeat`` rule, its constants unchanged, on every pool row (v2 24 Nov 2026 (3)),
  and ``physics_laws`` (`LawGate`) on private probes drawn once per pack (v2 (5); `pool_law_probes`): today's two sign
  laws and positive torque, exactly as the grid's probes read them. Today's two MEASURED laws (``linear_in_current``,
  ``zero_current_torque``) gave points (A_law), never a gate, and have no registered margin (`motor_physics.LAWS`); an
  accuracy-only exam has no A_law, so their rows are drawn and answered, and they gate nothing until a margin is
  registered (`LAW_MARGINS`, HUMAN_INPUT). What the grid gave and this version does not have, named so nothing is dropped
  in silence: ``complete_fixed_coverage`` (the pool has its own one-answer-per-row check) and the points of A_law and
  A_response.

The pool grade's owner values (`pool_constants.json`: the physics rule, the menu, ``pool_only``) are the version's
registration. Until they are set, `pool_version` refuses (HUMAN_INPUT). The overlay entry names this module instead of
`motor19_dual_pack` when the owner's choice is registered; a version is dispatched by one of them, never both.

DEVELOPMENT only: no qualification, weight, reward or LIVE authority.
"""

from __future__ import annotations

import dataclasses
import sys

from carbon.scoring import motor19_dual_pack as m19
from carbon.scoring import pool_only_pack as common

CHALLENGE = m19.CHALLENGE
VERSION = m19.VERSION
#: Every version this module grades pool-only (`motor19_dual_pack.VERSIONS`: 1.9 and 1.10), each armed by its own
#: overlay entry's dispatch, whose config names the version (absent: 1.9).
VERSIONS = m19.VERSIONS
KIND = m19.KIND
#: The sealed method this module's definition registers (a pool-only version: no grid, no probes).
METHOD = "motor-1.9-pool-only.v1"
#: The receiver pack's name suffix.
PACK_SUFFIX = "-pool-only"
#: ``{VERSION: (sealed evaluation, pool set case)}``, from the overlay entry's dispatch config (`dispatch`); empty until
#: then, so nothing grades 1.9 before its entry is installed.
POOL_VERSIONS: dict = {}
#: A pool-only version repeats no sealed subset, so the config carries no ``subset_repeat`` block; ``version`` is
#: optional (absent: 1.9, so 1.9's overlay entry keeps its bytes).
CONFIG_KEYS = frozenset({"pool_versions", "version"})
Refused = common.Refused
#: The repeat-agreement gate of a pool-only Motor grade.
REPEAT_GATE = "pool_repeat_agreement"
#: The law gate of a pool-only Motor grade: the sealed grid's own gate name (`motor_physics.GATE`).
LAW_GATE = "physics_laws"
#: The measured laws' gate margins. None = no registered margin (HUMAN_INPUT), so the law gates nothing.
LAW_MARGINS = {"linear_in_current": None, "zero_current_torque": None}
#: 1.9's OWN producer identity here: this module, the generic pieces, the 1.9 and 1.8 helpers whose code runs, the two
#: files the applied pack's form comes from, the pack writer and the law probes' draw and registered laws.
FILES = (
    "motor19_pool_only.py",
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
)

_SELF = sys.modules[__name__]


def input_names():
    """1.9's 20 ordered inputs (`motor19_dual_pack.input_names`): the pool variant is built on this module, and without
    this `physical_dual_pack.input_names` would read the family's 8, so every 1.9 bank row would refuse.
    """
    return m19.input_names()


def _sl():
    return m19._sl()


def __getattr__(name):
    # the registered constants of Motor's sealed grader this module does not own (read lazily: importing that module
    # arms the overlay); nothing of its grid, its measure or its bank tests is reachable through here
    if name in ("OUTPUT", "MINIMUM_LEGS"):
        return getattr(_sl(), name)
    raise AttributeError(name)


def physics_contract():
    return _sl().physics_contract()


def graded_outputs():
    return (
        "mean_torque_nm",
        "ripple_pk_pk_nm",
        *m19.EMF_OUTPUTS,
        *m19.SCALAR_OUTPUTS,
    )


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
    """Motor's registered applied pack (legs, value weights, combination, decision policy; no leg minimum) with the
    repeat-agreement gate and the law gate: `PoolVariant` appends the pool's."""
    applied = common.applied_pack(_sl().applied_pack(), bank_rows)
    return {**applied, "hard_gates": [REPEAT_GATE, LAW_GATE]}


measure = common.measure


# -- the repeat-agreement gate and the binding ----------------------------------------------------------------------------


class RepeatGate:
    """Motor's ``paired_repeat`` rule (`carbon.motor.exam.gates`, one ulp per torque value) on the torque slice of a 1.9
    row: the graded answer against each repeat, and the repeats against each other, as the grid's native gate reads them.
    A graded row that is no 1.9 answer is the physics gate's finding, not this one's."""

    name = REPEAT_GATE

    @staticmethod
    def failed(inputs, raw, twins):
        del inputs
        from carbon.motor import exam

        curve = m19._torque(raw)
        if curve is None:
            return False
        others = [m19._torque(twin) for twin in twins]
        if any(other is None for other in others):
            return True
        pairs = [(curve, other) for other in others]
        pairs += [(others[i], others[i + 1]) for i in range(len(others) - 1)]
        return any(
            exam.gates({"torque_nm": a}, {"torque_nm": b})["paired_repeat"] != exam.PASS
            for a, b in pairs
        )


class LawGate:
    """Today's law gate (`motor_physics.apply`) on the pool-only probes, the mean torque of each answer: positive at every
    base point (current density above 1 A/mm2 by the draw), and the mean sensitivity over the base points has the
    registered sign for each pair of `motor_physics.SIGN_GATES`. An answer that is no 1.9 row, or a base point with no
    positive mean, leaves the sensitivities unreadable and fails by its own name, as the grid's probes do.
    """

    name = LAW_GATE

    @staticmethod
    def failed(document, answers):
        from statistics import fmean

        from carbon.motor import domain
        from carbon.scoring import motor_physics, pool_law_probes, probe_design

        curves = [m19._torque(raw) for raw in answers]
        if any(curve is None for curve in curves):
            return ["probe_prediction_invalid"]
        means = [motor_physics.mean_torque(curve) for curve in curves]
        groups = probe_design.groups(pool_law_probes.indexed(document))
        if any(means[group["base"]] <= 0 for group in groups):
            return ["mean_torque_positive"]
        failed = []
        for output, name, sign in motor_physics.SIGN_GATES:
            dim = domain.INPUTS.index(name)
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
    """1.9's official pool binding with the repeat-agreement gate and the law gate."""
    return dataclasses.replace(
        m19.official_binding(version), repeat_gate=RepeatGate(), law_gate=LawGate()
    )


def _official_binding_1_10():
    """1.10's official pool binding (`official_binding`); ONE function, so a repeated dispatch registers the same one."""
    return official_binding("1.10")


#: Each version's binding factory, made once (`pool_version.register_binding` is add-only by factory).
BINDINGS = {VERSION: official_binding, "1.10": _official_binding_1_10}


# -- the overlay dispatch -------------------------------------------------------------------------------------------------


def sealed_adapter(version):
    """The pool-graded adapter of Motor 1.9; None for any other version (or before its entry is installed)."""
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
    """Motor 1.9's receiver pack: the pool rows only, under this adapter."""
    from carbon.challenge_kit import motor_sealed_pack
    from carbon.scoring import sealed_pack_writer

    if version not in VERSIONS:
        raise ValueError("motor19_pool_only writes Motor 1.9 packs only")
    adapter = sealed_adapter(version)
    if adapter is None:
        raise ValueError("Motor 1.9's overlay entry is not installed")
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
    """The overlay dispatch: Motor 1.9's companions, waveform outputs, pair bound and development bank exactly as
    `motor19_dual_pack` registers them, under this module's binding, adapter, bank test and writer.
    """
    if (
        type(config) is not dict
        or "pool_versions" not in config
        or set(config) - CONFIG_KEYS
    ):
        raise ValueError("Motor 1.9's pool-only dispatch config is malformed")
    version = config.get("version", VERSION)
    if version not in VERSIONS:
        raise ValueError(
            "Motor 1.9's pool-only dispatch config names an unknown version"
        )
    pair = m19._pool_versions({"pool_versions": config["pool_versions"]})
    known = POOL_VERSIONS.get(version)
    if known is not None and known != pair:
        raise ValueError("Motor 1.9 is already dispatched with other pool versions")
    if version in m19.POOL_VERSIONS:
        raise ValueError("Motor 1.9 is already dispatched with the sealed grid")
    from carbon.scoring import (
        dev_grid,
        motor19_dev_grid,
        pair_read_bound,
        pool_grader,
        pool_version,
    )

    POOL_VERSIONS[version] = pair
    for name in m19.EMF_OUTPUTS:
        pool_grader.register_waveform_output(name, m19._m18()._waveform_output())
    for name in ("mean_torque_nm", "ripple_pk_pk_nm", *m19.SCALAR_OUTPUTS):
        pool_grader.register_companion_output(name)
    pair_read_bound.size_produce(CHALLENGE, version)
    pool_version.register_binding(KIND, version, BINDINGS[version])
    dev_grid.register(
        CHALLENGE,
        version,
        bank=motor19_dev_grid.bank,
        adapter=motor19_dev_grid.adapter,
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
