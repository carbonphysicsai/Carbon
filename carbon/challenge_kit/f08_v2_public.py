"""Ribbed Bracket 2.0's public construction material: its build module.

`f08_public` serves F08 1.x only: 6 inputs, 7 outputs, the 1.x TRAIN and the 1.x limits. RB 2.0 is a new interface, and
`f08_v2_train` is its one source: the inputs, the graded outputs, their units, the dtype and the TRAIN are read from
there, so no size, name, unit or value is written here.

A registry row names this module (``build.module``) and every build site asks it by version. Its functions are the build
module contract, each called as ``function(challenge_id, version)``.

**Fail closed.** `f08_v2_train.load_public_train` refuses while a ruling, an artifact sha or an output unit is
HUMAN_INPUT. Everything here that names the TRAIN goes through it, so the kit, the limits and the roles refuse with it.
Nothing is filled in from 1.x (whose mass and compliance limits are its own):

- the ``important_limit_definition`` role states RB 2.0's registered STRUCTURE only: its limits are per sealed menu task
  (`f08_20_dual_pack`: "the limits ride in the sealed menu tasks, never here"), so the public document names no value;
- the ``design_objective`` role states the registered objective: minimise the exact CAD mass (`f08_v2_train`
  ``EXACT_OUTPUTS``; `f08_20_dual_pack` ``OBJECTIVE``), never a model output (C4 finding 1: both roles must be bound);
- the public development bank (`development_bank`) is the TRAIN-219 v3 rows of record themselves, labelled PRACTICE
  (model-eval, 27 Nov 2026): RB 2.0 is pool-only, so it has no development DUAL bank, and new public practice solves are
  off the minimum list. A local score on them checks the plumbing and the interface only, never the hidden grade.
- the PRACTICE MEASUREMENT (`direct_campaign.registered.FUNCTIONS`: ``error_scale``, ``practice_summary``,
  ``train_facts``, ``PRACTICE_COMPONENTS``), so the row-registered version has the shared direct campaign: the error is
  ``abs(prediction - reference) / scale`` per graded output, the scale is that output's spread over the public TRAIN
  rows (F02's registered rule, `practice.SCORE_MEANING`: "a spread taken from the public TRAIN data"), the aggregate is
  the worst over every output and case with the mean beside it. Practice feedback only: never an exam score. The
  version's registered U is NOT the practice scale and never appears here: no U value is in any public file until an
  owner word publishes it (10058; model-eval RULING 11633 on review-c 11629).

DEVELOPMENT only: no held-out reference, no evaluation authority.
"""

from __future__ import annotations

from . import f08_v2_train

SCOPE = "PUBLIC_F08_DEVELOPMENT_ONLY"
LIMITS_SCHEMA = "carbon.f08-ribbed-bracket.bundle-construction-limits.v2"
RESOURCE_SCHEMA = "carbon.f08-ribbed-bracket.reconstruction-resources.v1"
INTERFACE_SCHEMA = "carbon.f08-ribbed-bracket.construction-interface.v2"
#: The practice summary's components, in order (`direct_campaign.registered`).
PRACTICE_COMPONENTS = (("mean", "Mean error"), ("worst", "Worst error"))
#: Every unit the interface names, labelled by itself: `f08_v2_train` spells each unit out in full, and
#: `direct_campaign.contracts.UNIT_LABELS` names only the 1.x short forms.
UNIT_LABELS = {
    unit: unit
    for unit in sorted(
        {*f08_v2_train.INPUT_UNITS}
        | {f08_v2_train.OUTPUT_UNITS[name] for name in f08_v2_train.GRADED_OUTPUTS}
    )
}
PRACTICE_SCALE_RECORD = (
    "RB 2.0 practice scale (model-eval RULING 11633, F02's registered rule): each graded output's population "
    "standard deviation over the public TRAIN-219 rows of record"
)


def _digest(document: object) -> str:
    from carbon.development_session.profile import canonical, digest

    return digest(canonical(document))


#: The versions this module serves: RB 2.0 and the relaunch version 2.1, on the same public TRAIN and interface.
SERVED_VERSIONS = (f08_v2_train.CHALLENGE_VERSION, "2.1")


def _check_identity(challenge_id: str, version: str) -> None:
    if challenge_id != f08_v2_train.CHALLENGE_ID or version not in SERVED_VERSIONS:
        raise ValueError("unknown public RB 2.0 Challenge identity")


def load_public_train(challenge_id: str, version: str) -> dict:
    """`f08_v2_train.load_public_train`: refuses while anything it needs is HUMAN_INPUT. Every served version reads the
    one public TRAIN (2.0's)."""
    _check_identity(challenge_id, version)
    return f08_v2_train.load_public_train(f08_v2_train.CHALLENGE_VERSION)


def interface_document(challenge_id: str, version: str) -> dict:
    """One row per case: the inputs and the graded outputs in `f08_v2_train`'s order, under its names and units."""
    load_public_train(challenge_id, version)
    numeric = f08_v2_train.interface_document()
    inputs, outputs = numeric["input_names"], numeric["target_names"]
    return {
        "schema": INTERFACE_SCHEMA,
        "challenge": {"id": challenge_id, "version": version},
        "train_dtype": numeric["dtype"],
        "input": {
            "names": inputs,
            "units": numeric["input_units"],
            "shape": [len(inputs)],
        },
        "output": {
            "names": outputs,
            "units": numeric["target_units"],
            "shape": [len(outputs)],
            "named_slices": {
                name: [index, index + 1] for index, name in enumerate(outputs)
            },
        },
        "alloy_ids": numeric["alloy_ids"],
        "exact_outputs": numeric["exact_outputs"],
        "one_row_per_case": True,
        "learned_targets_only": True,
    }


def construction_limits_document(challenge_id: str, version: str) -> dict:
    """The TRAIN's identity and the C-03 envelope the version's builds and inferences run under."""
    from carbon.development_session.research_carrier import (
        LIBRARY_BUILD_PROVENANCE,
        _worker_profile,
    )

    from . import served_versions, version_registry
    from .task_wall_overrides import total_wall_seconds

    provenance = load_public_train(challenge_id, version)["provenance"]
    entry = version_registry.entry(challenge_id, version)
    profile = _worker_profile(
        None,
        LIBRARY_BUILD_PROVENANCE,
        served_versions.worker_resources(challenge_id, version),
        rebuild_wall_seconds=entry.rebuild_wall_seconds,
    ).body
    document = {
        "schema": LIMITS_SCHEMA,
        "scope": SCOPE,
        "challenge": {"id": challenge_id, "version": version},
        "train_cases": len(provenance["case_ids"]),
        "train_dtype": f08_v2_train.interface_document()["dtype"],
        "train_case_ids_sha256": _digest(provenance["case_ids"]),
        "train_provenance_sha256": "sha256:" + f08_v2_train.PROVENANCE_SHA256,
        "train_mesh": f08_v2_train.RULINGS["mesh_statement"],
        "reconstruction_resource_policy": {
            "schema": RESOURCE_SCHEMA,
            "cpu_count_max": profile["cpu"]["count"],
            "memory_bytes_max": profile["memory"]["bytes"],
            "swap_bytes_max": profile["memory"]["swap_bytes"],
            "pids_max": profile["pids"],
            "nofile_max": profile["nofile_per_process"],
            "scratch_bytes_max": profile["scratch"]["bytes"],
            "scratch_inodes_max": profile["scratch"]["inodes"],
            "build_wall_seconds_max": profile["deadline_seconds"],
            "inference_wall_seconds_max": profile["deadline_seconds"],
            "total_reconstruction_wall_seconds_max": total_wall_seconds(
                challenge_id, version, entry.rebuild_wall_seconds
            ),
            "network": profile["security"]["network"],
            "cleanup_required": True,
        },
        "accuracy_gate": None,
        "live_eligible": False,
    }
    if not served_versions.step_caps(challenge_id, version):
        # OWNER-REBUILD-TIME-LIMIT-01: the build wall above is the only training limit (as f08_public)
        document["training_step_cap"] = None
        document["training_limit"] = "build_wall_seconds_max"
    if served_versions.serves_catalog(challenge_id, version):
        from carbon.backbone_catalog import served

        document["backbone_catalog"] = {
            "schema": served.SCHEMA,
            "digest": served.digest(challenge_id, version),
        }
    if entry.graph_adapter == "v2":
        from carbon.development_session import graph_adapters

        document["graph_training_adapter"] = graph_adapters.adapter_block(
            challenge_id, version
        )
    return document


def construction_kit(challenge_id: str, version: str) -> dict:
    """The five-field kit: the version's TRAIN, interface and limits, by digest."""
    train = load_public_train(challenge_id, version)
    return {
        "id": challenge_id,
        "version": version,
        "train_digest": train["provenance"]["train_sha256"],
        "interface_digest": _digest(interface_document(challenge_id, version)),
        "construction_limits_digest": _digest(
            construction_limits_document(challenge_id, version)
        ),
    }


def trusted_material(challenge_id: str, version: str) -> dict:
    """Fresh source-owned selector content for the separate worker guard."""
    return {
        "limits_document": construction_limits_document(challenge_id, version),
        "limits_schema": LIMITS_SCHEMA,
        "scope": SCOPE,
        "resource_schema": RESOURCE_SCHEMA,
    }


def development_bank(challenge_id: str, version: str) -> dict:
    """RB 2.0's public PRACTICE bank: the TRAIN-219 v3 rows of record (`f08_v2_train.load_public_train`, source
    0d21600e, npz 118a30e3), every row in the TRAIN's order under its own case id, cohort ``practice``, inputs and
    references in the interface's order and dtype (model-eval ruling, 27 Nov 2026; RB 2.0 is pool-only: no development
    dual bank, no new solves). The labels are public already; a score on these rows is a plumbing and interface check,
    in-sample, never a predictor of the hidden grade. Refuses with the TRAIN (an open ruling is HUMAN_INPUT); never
    1.x's bank.
    """
    train = load_public_train(challenge_id, version)
    case_ids = tuple(train["case_ids"])
    return {
        "case_ids": case_ids,
        "cohorts": ("practice",) * len(case_ids),
        "inputs": train["inputs"].copy(),
        "references": train["targets"].copy(),
        "reference_records": [{"status": "OK", "case_id": case} for case in case_ids],
        "solver_evidence": f08_v2_train.provenance_bytes(train["provenance"]),
    }


#: RB 2.0's physics summary envelope version (the pack's physics role, as F08 1.x's
#: `f08_dual_pack.PHYSICS_VERSION`). The definition restates registered public facts only; a test pins each to its source.
PHYSICS_VERSION = "f08-2p0-pool-physics-summary-v1"
#: `f08_20_dual_pack.GATES` and `BAND_HZ` (= `f08_proof.BAND_HZ`), restated so this build module imports no scoring module.
PHYSICS_GATES = (
    "g1_finite",
    "g2_frequency_positive",
    "g3_modes_non_decreasing",
    "g4_stress_non_negative",
    "g5_patch_frequency_in_band",
)
PHYSICS_BAND_HZ = (80.0, 600.0)
#: The grader's relative rounding allowance on g3 and g5 (`f08_20_dual_pack.ROUNDING_ALLOWANCE`), restated: an answer
#: decoded a float32 step past a band edge or a mode order passes the grade, so it passes here too.
GATE_ROUNDING_ALLOWANCE = 1e-3
#: The graded outputs each published gate reads (`f08_20_dual_pack._MODES`, ``_PATCH_FREQUENCY``, ``_VON_MISES``,
#: ``_PRINCIPALS``), restated with the gate rule itself (`practice_gates`) so a miner's practice imports no scoring
#: module; a test pins every name and the rule to the grader's (`f08_20_dual_pack.failed_gates`).
GATE_MODES = ("first_mode_hz", *(f"modes_hz_{i}" for i in range(1, 11)))
GATE_PATCH_FREQUENCY = "patch_dynamic_frequency_hz"
GATE_STRESSES = (
    "static_fillet_stress_mpa_per_n",
    "dynamic_fillet_stress_mpa_per_n",
    "dynamic_fillet_stress_base_mpa_per_g",
    "patch_dynamic_max_principal_at_vm_frequency",
    "patch_static_max_principal",
)


def physics_contract(challenge_id: str, version: str) -> dict:
    """The pack's physics role in the ``{version, definition}`` envelope every sealed pack carries
    (`sealed_pack_writer.write`; exam-rb on 3b9e9a95: None was refused). The generated contract stays None
    (`f08_20_dual_pack.physics_contract`): this registration IS the role. Its definition is the summary basis: the
    graded outputs and their units, the exact mass as objective only, the per-answer physics gates and the patch band.
    No limit, threshold, U or hidden value."""
    _check_identity(challenge_id, version)
    return {
        "version": PHYSICS_VERSION,
        "definition": {
            "challenge": f08_v2_train.CHALLENGE_ID,
            "graded_outputs": list(f08_v2_train.GRADED_OUTPUTS),
            "output_units": [
                f08_v2_train.OUTPUT_UNITS[name] for name in f08_v2_train.GRADED_OUTPUTS
            ],
            "mass": "exact closed-form CAD mass; the menus' objective, never a model output",
            "gates": list(PHYSICS_GATES),
            "band_hz": list(PHYSICS_BAND_HZ),
            "limits": "per_sealed_menu_task",
        },
    }


def public_roles(challenge_id: str, version: str) -> dict[str, bytes]:
    """The bound public roles' exact bytes; a role with no registered material is absent, never defaulted."""
    from carbon.development_session.profile import canonical

    identity = {"id": challenge_id, "version": version}
    return {
        "construction_kit": canonical(construction_kit(challenge_id, version)),
        "interface": canonical(interface_document(challenge_id, version)),
        "train": load_public_train(challenge_id, version)["train"],
        # the pack's physics role (live-ops 00:28Z: a signed pack left it HUMAN_INPUT and the door refused
        # evaluation_pack.role_unavailable); the same envelope the material serves (`physics_contract`)
        "physics_contract": canonical(physics_contract(challenge_id, version)),
        "important_limit_definition": canonical(
            {
                "schema": "carbon.f08.important-limit-definition.v2",
                "challenge": identity,
                "limits": "per_sealed_menu_task",
                "public_values": None,
                "note": "each sealed menu task carries its own registered limits; none is public here",
            }
        ),
        "design_objective": canonical(
            {
                "schema": "carbon.f08.design-objective.v2",
                "challenge": identity,
                "objective": {
                    "output": f08_v2_train.EXACT_OUTPUTS[0],
                    "direction": "minimize",
                },
                "exact": True,
                "model_output": False,
            }
        ),
    }


# -- the practice measurement (`direct_campaign.registered.FUNCTIONS`) ----------------------------------------------------


def train_facts(challenge_id: str, version: str) -> dict:
    """Public TRAIN's registered facts, read from the limits document (as `direct_campaign.contracts.train_facts`)."""
    limits = construction_limits_document(challenge_id, version)
    return {
        **{
            name: limits[name]
            for name in ("train_cases", "train_dtype", "train_provenance_sha256")
        },
        "file": "train.npz",
        "format": "npz: inputs and targets, float32",
    }


def _practice_scales(challenge_id: str, version: str):
    """Each graded output's population standard deviation over the public TRAIN rows, in the interface's order; a
    scale that is not a finite number above zero refuses (no output is left unscaled or divided by zero).
    """
    import numpy as np

    targets = np.asarray(
        load_public_train(challenge_id, version)["targets"], dtype=np.float64
    )
    scales = targets.std(axis=0)
    if scales.shape != (len(f08_v2_train.GRADED_OUTPUTS),) or not all(
        np.isfinite(scales) & (scales > 0.0)
    ):
        raise ValueError("f08_20_practice_scale_unavailable")
    return scales


def error_scale(challenge_id: str, version: str) -> dict:
    """The registered practice error scale (`practice.error_scale` serves it as a registered version's own)."""
    scales = _practice_scales(challenge_id, version)
    return {
        "record": PRACTICE_SCALE_RECORD,
        "scales": {
            name: {"value": float(value), "unit": f08_v2_train.OUTPUT_UNITS[name]}
            for name, value in zip(f08_v2_train.GRADED_OUTPUTS, scales, strict=True)
        },
        "error": "abs(prediction - point reference) / scale",
        "aggregation": "max over graded output and case; the mean is recorded beside the worst",
        "reference": "POINT_ESTIMATE_DIAGNOSTIC",
        "direction": "lower_is_better",
    }


def practice_summary(challenge_id: str, version: str, rows, material: dict) -> dict:
    """The aggregate practice error over the practice bank (the TRAIN rows, so in-sample: a plumbing check). A row is
    the 22 graded outputs, or those followed by their 22 trust columns (a trust-declaring model), which are not scored.
    """
    import numpy as np

    width = len(f08_v2_train.GRADED_OUTPUTS)
    values = np.asarray(rows, dtype=np.float64)
    reference = np.asarray(material["practice_reference"], dtype=np.float64)
    if (
        values.ndim != 2
        or values.shape[1] not in (width, 2 * width)
        or reference.shape != (len(values), width)
    ):
        raise ValueError("f08_20_practice_rows_shape")
    errors = np.abs(values[:, :width] - reference) / _practice_scales(
        challenge_id, version
    )
    components = {"mean": float(errors.mean()), "worst": float(errors.max())}
    return {
        "cases": len(values),
        "n_scored": len(values),
        "aggregate_error": components["worst"],
        "components": components,
    }


def failed_physics_gates(answer) -> tuple:
    """The sorted names of the PUBLISHED physics gates (`PHYSICS_GATES`) one answer fails: the grader's rule
    (`f08_20_dual_pack.failed_gates`) on the 22 graded outputs, read from the answer alone. Not 22 finite numbers fails
    g1 only. Trust columns after the 22 are not read."""
    import math
    from itertools import pairwise

    names = f08_v2_train.GRADED_OUTPUTS
    try:
        values = [float(v) for v in list(answer)[: len(names)]]
    except (TypeError, ValueError):
        return ("g1_finite",)
    if len(values) != len(names) or not all(math.isfinite(v) for v in values):
        return ("g1_finite",)
    row = dict(zip(names, values, strict=True))
    failed = []
    if not all(row[name] > 0 for name in (*GATE_MODES, GATE_PATCH_FREQUENCY)):
        failed.append("g2_frequency_positive")
    modes = [row[name] for name in GATE_MODES]
    slack = GATE_ROUNDING_ALLOWANCE
    if any(
        later < earlier - slack * abs(earlier) for earlier, later in pairwise(modes)
    ):
        failed.append("g3_modes_non_decreasing")
    if not all(row[name] >= 0 for name in GATE_STRESSES):
        failed.append("g4_stress_non_negative")
    low, high = PHYSICS_BAND_HZ
    if not low * (1 - slack) <= row[GATE_PATCH_FREQUENCY] <= high * (1 + slack):
        failed.append("g5_patch_frequency_in_band")
    return tuple(sorted(failed))


def practice_gates(challenge_id: str, version: str, rows, material: dict) -> dict:
    """``{gate: number of practice answers failing it}`` over the public practice answers, every published gate in
    `PHYSICS_GATES` order (`direct_campaign.registered`). The grade fails a whole submission on ANY failing answer, so
    a non-zero count here means the same model would fail that gate in the exam. Public answers only: no reference,
    no U, no hidden or custody value (``material`` is not read)."""
    _check_identity(challenge_id, version)
    counts = dict.fromkeys(PHYSICS_GATES, 0)
    for answer in rows:
        for name in failed_physics_gates(answer):
            counts[name] += 1
    return counts
