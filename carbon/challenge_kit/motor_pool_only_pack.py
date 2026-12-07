"""Motor 1.9's POOL-ONLY sealed batch (owner D-POOL-INVERSE-PER-ROUND: no fixed small sealed cap): what Motor gives
`pool_only_bank`, and the document test the Motor grid reader delegates on.

A record's outputs are the 246-wide 1.9 row's own slices (`carbon.motor.row19.ROW`), so a truth is what the version's
pool derive computes from a row holding the record's values: the same code that reads a miner's answer. A record that
misses a slice, or whose torque fails Motor's physics gates, is the reference's fault and refuses the batch.
`outputs_of` reads them from a solver record (exam-motor 24 Nov 2026: the torque in ``outputs``, the linkages and the
magnet scalar in ``record_now`` or ``outputs``); pair X records and carried crossings per exam-motor B3 (3 Dec).

DEVELOPMENT only: no qualification, weight, reward or LIVE authority. The output is private and never public.
"""

from __future__ import annotations

import functools
import math

from carbon.challenge_kit import pool_only_bank
from carbon.motor import domain, motor19_inputs, row18, row19

CHALLENGE = "electric-motor-magnetics"
VERSION = "1.9"
DOCUMENT_SCHEMA = "carbon.motor.sealed-batch-pool-only.v1"
EVIDENCE_SCHEMA = "carbon.motor.sealed-batch-pool-only-evidence.v1"
POPULATION = "SEALED_EXAM_POOL_ONLY_MOTOR"


def _versions():
    """The Motor versions on the 1.9 row (`motor19_dual_pack.VERSIONS`), each pool-only on this batch form."""
    from carbon.scoring import motor19_dual_pack

    return motor19_dual_pack.VERSIONS


def is_document(document) -> bool:
    """Whether a batch document is Motor's pool-only form (its schema alone; `pool_only_bank` checks the rest)."""
    return type(document) is dict and document.get("schema") == DOCUMENT_SCHEMA


def _either(record, name):
    """One value a solver record carries under ``record_now`` or under ``outputs``; both must agree when it is in both."""
    found = [
        record[where][name]
        for where in ("record_now", "outputs")
        if type(record.get(where)) is dict and name in record[where]
    ]
    if not found or any(value != found[0] for value in found):
        raise ValueError(name)
    return found[0]


def _min60(values, name):
    """The minimum of one record field that holds the 60 rotor-step values, or ValueError."""
    if type(values) is not list or len(values) != domain.ANGLE_STEPS:
        raise ValueError(name)
    if not all(type(v) in (int, float) and math.isfinite(v) for v in values):
        raise ValueError(name)
    return float(min(values))


#: The value of a row column a record kind does not carry (exam-motor B3 facts, 3 Dec 2026): never a truth, never a gate
#: (`pool_only_bank` compares only the outputs a pool truth holds; CELLS v2 scores none of them on pair X).
FILL = 0.0


def _crossing(record):
    """limit_crossing_j of one record: the TOP-LEVEL ``limit_crossing_j`` the real batch tool puts on a carrier record
    (a finite number above 0, current density in A/mm2), else the fill. A present value that is not one refuses.
    """
    if "limit_crossing_j" not in record:
        return FILL
    value = record["limit_crossing_j"]
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise ValueError("limit_crossing_j")
    return float(value)


def is_pair_x(record, inputs) -> bool:
    """Whether a record is a pair X (run_sector, joined) record: no ``thermal`` and no ``magnet_field`` section, on a
    design whose poles is not 8. An 8-pole record without them is NOT one (it refuses as a broken 8p24s record).
    """
    return (
        type(record) is dict
        and "thermal" not in record
        and "magnet_field" not in record
        and isinstance(inputs, dict)
        and type(inputs.get("poles")) is int
        and inputs["poles"] != 8
    )


def _pair_x_outputs(record):
    """The row slices of a pair X joined record (exam-motor B3 facts): torque outputs.torque_nm; the linkages
    record_now.phase_flux_linkage_wb A, B, C; magnet_min_b_t and magnet_b5_t the minima of outputs' 60-value
    ``*_per_position`` lists (``outputs.magnet_min_b_t`` and ``outputs.magnet_b5_t`` are scalars, not read); iron loss
    and both temperatures the fill (no thermal stage on pair X); limit_crossing_j as `_crossing`.
    """
    now = record.get("record_now")
    if type(now) is not dict:
        raise ValueError("record_now")
    linkage = now.get("phase_flux_linkage_wb")
    if type(linkage) is not dict or set(linkage) != set("ABC"):
        raise ValueError("phase_flux_linkage_wb")
    found = record["outputs"]
    outputs = {"torque_nm": found.get("torque_nm")}
    outputs.update({f"phase_flux_linkage_wb_{p}": linkage[p] for p in "ABC"})
    outputs["magnet_min_b_t"] = _min60(
        found.get("magnet_min_b_t_per_position"), "magnet_min_b_t_per_position"
    )
    outputs["magnet_b5_t"] = _min60(
        found.get("magnet_b5_t_per_position"), "magnet_b5_t_per_position"
    )
    outputs["iron_loss_w_per_m"] = FILL
    outputs["winding_temp_c"] = FILL
    outputs["magnet_temp_c"] = FILL
    outputs["limit_crossing_j"] = _crossing(record)
    row_of({"outputs": outputs})
    return outputs


def outputs_of(record, inputs=None):
    """The 246-wide row's slices, by name, of one solver record, or ValueError (a missing or ambiguous field).

    An 8p24s thermal-stack record (``outputs``, ``record_now``, ``thermal``, ``magnet_field``): the scalars are read
    exactly as the public TRAIN builds them (exam-motor kit train_build 9b6fd15a `row_of`, exam-motor 10961):
    magnet_min_b_t the minimum of record_now's 60 values, magnet_b5_t the minimum of magnet_field's 60 values,
    iron_loss_w_per_m the thermal section's applied class power q_teeth + q_yoke + q_rotor, the two temperatures the
    thermal means. A pair X record (`is_pair_x`, given the case ``inputs``) is read by `_pair_x_outputs`. Either kind's
    limit_crossing_j is the carrier record's top-level value, else the fill (`_crossing`; exam-motor B3 facts).
    """
    if type(record) is not dict or type(record.get("outputs")) is not dict:
        raise ValueError("record")
    if is_pair_x(record, inputs):
        return _pair_x_outputs(record)
    sections = {
        name: record.get(name) for name in ("record_now", "thermal", "magnet_field")
    }
    if not all(type(section) is dict for section in sections.values()):
        raise ValueError("record_sections")
    now, thermal, field = (
        sections["record_now"],
        sections["thermal"],
        sections["magnet_field"],
    )
    linkage = now.get("phase_flux_linkage_wb")
    if type(linkage) is not dict or set(linkage) != set("ABC"):
        raise ValueError("phase_flux_linkage_wb")
    outputs = {"torque_nm": record["outputs"].get("torque_nm")}
    outputs.update({f"phase_flux_linkage_wb_{p}": linkage[p] for p in "ABC"})
    power = thermal.get("applied_power_w_per_m")
    if type(power) is not dict or not all(
        type(power.get(key)) in (int, float) for key in ("q_teeth", "q_yoke", "q_rotor")
    ):
        raise ValueError("applied_power_w_per_m")
    outputs["magnet_min_b_t"] = _min60(now.get("magnet_min_b_t"), "magnet_min_b_t")
    outputs["magnet_b5_t"] = _min60(
        field.get("magnet_b5_t_min_over_magnets"), "magnet_b5_t_min_over_magnets"
    )
    outputs["iron_loss_w_per_m"] = sum(
        power.get(key) for key in ("q_teeth", "q_yoke", "q_rotor")
    )
    outputs["winding_temp_c"] = thermal.get("winding_temp_c")
    outputs["magnet_temp_c"] = thermal.get("magnet_temp_c")
    outputs["limit_crossing_j"] = _crossing(record)
    row_of({"outputs": outputs})
    return outputs


def row_of(record):
    """The 246-wide 1.9 row of one record, or ValueError."""
    outputs = record.get("outputs") if type(record) is dict else None
    if type(outputs) is not dict:
        raise ValueError("outputs")
    row = []
    for name in row18.ROW:
        values = outputs.get(name)
        if type(values) is not list or len(values) != domain.ANGLE_STEPS:
            raise ValueError(name)
        row.extend(values)
    row.extend(outputs.get(name) for name in row19.SCALARS)
    if not all(type(v) in (int, float) and math.isfinite(v) for v in row):
        raise ValueError("value")
    return [float(v) for v in row]


@functools.lru_cache(maxsize=1)
def _derive():
    """The version's pool derive (`motor19_dual_pack.pool_adapter`), built ONCE per process.

    Building the adapter reads the version's public roles, which re-derives the whole public TRAIN from its JSON
    (`physical_public_train.derive_motor19_p2_public_train`). `pool_only_bank._check_truths` asks a truth of every pool
    record of a sealed batch on every grade, so building it per record took about 28 of a Motor 1.9 grade's 33 minutes
    in one door thread (custody-ops USR1 stack, 4 Dec 2026). The derive itself reads only the record and the pinned gates,
    so the same function answers every record: the truths are the same values, computed by the same code.

    The cache holds what the adapter read at its FIRST call in this process (the public TRAIN and the pinned gates,
    which a testnet override row can change). One door process serves one network and reads its rows once at start,
    so that is the door's own adapter; a process that switched networks or reloaded rows must call
    ``_derive.cache_clear()`` (v2 20291, review-c 20300)."""
    from carbon.scoring import motor19_dual_pack

    return motor19_dual_pack.pool_adapter(VERSION).derive


def truths(inputs, record):
    """``{output: truth}`` of one record, by the version's own pool derive."""
    derived = _derive()(inputs, row_of(record))
    if derived is None:
        raise ValueError("derive")
    return derived


def law_probes(cases, version=VERSION):
    """Motor's private law probes of one batch (`pool_law_probes`): the grid's own base points, region and law rows
    (`motor_sealed_pack`, `motor_physics`), with the moves of the two inputs a sign law reads.
    """
    from carbon.challenge_kit import motor_sealed_pack
    from carbon.scoring import motor_physics, pool_law_probes

    document = pool_law_probes.build(
        cases,
        challenge=f"{CHALLENGE} {version}",
        names=domain.INPUTS,
        bounds=list(motor_physics.PROBE_BOUNDS),
        valid=motor_physics.valid_geometry,
        bases=motor_sealed_pack.PROBE_BASES,
        dims={domain.INPUTS.index(name) for _o, name, _s in motor_physics.SIGN_GATES},
        extra=motor_physics.probe_extra(),
    )
    # P2: the probes move only 1.8's 8 inputs (the sign laws read those); each probe row carries the 12 new inputs at the
    # public TRAIN defaults (br 1.2, mur_m 1.0, magnet_br_scale 1.0, poles 8, slots 24) so it is a whole 20-input row
    for row in document["rows"]:
        row["inputs"] = _row20(motor19_inputs.fill_old_rows(row["inputs"]), "kit")
    return document


def _row20(inputs, which, hidden=None):
    """The 20-name input dict of one case (`motor19_inputs.row_from_case`, its checks and defaults), in model order."""
    names = motor19_inputs.all_names(domain.INPUTS)
    values = motor19_inputs.row_from_case(
        inputs, domain.INPUTS, domain.INPUT_BOUNDS, which, hidden
    )
    return dict(zip(names, values, strict=True))


def kind(version=VERSION):
    INPUTS = motor19_inputs.all_names(domain.INPUTS)

    return pool_only_bank.Kind(
        challenge=CHALLENGE,
        version=version,
        kind="motor",
        document_schema=DOCUMENT_SCHEMA,
        evidence_schema=EVIDENCE_SCHEMA,
        population=POPULATION,
        input_names=tuple(INPUTS),
        width=row19.WIDTH,
        truths=truths,
        record_outputs=row19.ROW,
        law_probes=functools.partial(law_probes, version=version),
    )


def batch(cases, *, level_rule_sha256, hidden_boxes, version=VERSION):
    """``(document, records)`` of ``cases`` (``[(inputs, solver record)]``, each record OK), in the sealed form. With a
    ``level_rule_sha256`` every record must name it (exam-motor's record field, B10); None is a batch under no rule.
    ``hidden_boxes`` (registry-b, 1 Dec 2026; v2 17801): the hidden W1 and transfer boxes
    (`motor19_inputs.HIDDEN_KEYS`), given by the private caller that builds the pack (a custody input); this public
    tree holds no hidden box value. Missing or malformed refuses the batch before any case is read.
    """
    try:
        motor19_inputs.boxes(domain.INPUT_BOUNDS, "w1", hidden_boxes)
    except ValueError:
        raise pool_only_bank.PoolOnlyBankRefused("pool_only_hidden_boxes") from None
    rows = []
    for inputs, record in cases:
        if type(record) is not dict or record.get("status") != "OK":
            raise pool_only_bank.PoolOnlyBankRefused("pool_only_record_not_ok")
        if record.get("level_rule_sha256") != level_rule_sha256:
            raise pool_only_bank.PoolOnlyBankRefused("pool_only_record_level_rule")
        try:
            # a hidden case may sit in the W1 box beyond the kit's (model-eval 10548), so it is checked against W1
            rows.append(
                (_row20(inputs, "w1", hidden_boxes), outputs_of(record, inputs))
            )
        except ValueError:  # motor19_inputs.InputsRefused is a ValueError
            raise pool_only_bank.PoolOnlyBankRefused(
                "pool_only_record_unreadable"
            ) from None
    return pool_only_bank.batch(
        kind(version), rows, level_rule_sha256=level_rule_sha256
    )


def sealed_bank(document, records, *, version, pool):
    """Motor 1.9's all-pool bank. Any other version refuses: no other Motor version is pool-only."""
    if version not in _versions():
        raise pool_only_bank.PoolOnlyBankRefused("pool_only_version")
    return pool_only_bank.sealed_bank(kind(version), document, records, pool=pool)


__all__ = [
    "DOCUMENT_SCHEMA",
    "FILL",
    "batch",
    "is_document",
    "is_pair_x",
    "kind",
    "law_probes",
    "outputs_of",
    "row_of",
    "sealed_bank",
    "truths",
]
