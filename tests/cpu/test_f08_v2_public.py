"""RB 2.0's build module (`carbon.challenge_kit.f08_v2_public`).

Claims:
1. Everything that names the TRAIN refuses while `f08_v2_train` has an open ruling (as on main today): nothing is filled.
2. With a ruled SYNTHETIC TRAIN, the interface, limits, kit, trusted material and roles follow `f08_v2_train` alone, agree
   with each other, and carry 2.0's inputs and outputs, never 1.x's.
3. It serves only RB 2.0, and what 2.0 has no registered material for (the limit and objective roles' values) is
   refused or absent, never 1.x's; its development bank is its own TRAIN rows, labelled practice (model-eval ruling).
4. It offers every function of the build contract.
5. It states the practice measurement a row-registered version's direct campaign needs (`direct_campaign.registered`):
   the TRAIN facts from its limits, a positive scale per graded output (its spread over the public TRAIN), and an
   aggregate error that is 0 on the references, scores only the 22 graded columns, and refuses any other shape.

Every row and every "ruling" here is a synthetic fixture, never a value of record.
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_f08_v2_train import _source

from carbon.challenge_kit import (
    f08_train,
    f08_v2_public,
    served_versions,
    version_registry,
)
from carbon.challenge_kit import f08_v2_train as rb
from carbon.development_session.profile import canonical, digest

KEY = (rb.CHALLENGE_ID, rb.CHALLENGE_VERSION)
#: The build contract (`exam_build.FUNCTIONS`, restated so this module's test does not need that one).
FUNCTIONS = (
    "construction_kit",
    "interface_document",
    "construction_limits_document",
    "trusted_material",
    "load_public_train",
    "development_bank",
    "physics_contract",
    "public_roles",
)
NEEDS_THE_TRAIN = tuple(name for name in FUNCTIONS if name != "physics_contract")


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


@pytest.fixture
def ruled(tmp_path, monkeypatch):
    """RB 2.0 with a synthetic TRAIN, synthetic rulings and a registry entry of its own."""
    monkeypatch.setattr(rb, "RULINGS", dict.fromkeys(rb.RULINGS, "synthetic fixture"))
    monkeypatch.setattr(rb, "UPSTREAM", dict.fromkeys(rb.UPSTREAM, "0" * 64))
    monkeypatch.setattr(
        rb,
        "OUTPUT_UNITS",
        {name: unit or "synthetic_unit" for name, unit in rb.OUTPUT_UNITS.items()},
    )
    source = _source()
    train, provenance = rb.derive_public_train(source)
    provenance_raw = rb.provenance_bytes(provenance)
    for suffix, raw, pin in (
        ("source.jsonl", source, "SOURCE_SHA256"),
        ("npz", train, "TRAIN_SHA256"),
        ("provenance.json", provenance_raw, "PROVENANCE_SHA256"),
    ):
        (tmp_path / f"{rb.TRAIN_NAME}.{suffix}").write_bytes(raw)
        monkeypatch.setattr(rb, pin, _sha(raw))
    monkeypatch.setattr(rb, "_DATA", tmp_path)
    monkeypatch.setitem(
        version_registry.VERSIONS,
        KEY,
        version_registry.Version(
            challenge_id=KEY[0],
            version=KEY[1],
            train=rb.TRAIN_NAME,
            allowlist="v8",
            step_caps=False,
            pack_version="synthetic-pack-1",
            development_evaluation=None,
            sealed_evaluation=None,
            campaign=None,
            # the registered RB 2.0 build row names a graph spec (registry-a rows), so the stand-in entry serves v2 too
            graph_adapter="v2",
            rebuild_wall_seconds=version_registry.REBUILD_LIMIT_SECONDS,
        ),
    )
    monkeypatch.setattr(served_versions, "worker_resources", lambda *_: None)
    monkeypatch.setattr(served_versions, "step_caps", lambda *_: False)
    monkeypatch.setattr(served_versions, "serves_catalog", lambda *_: False)
    return train


def test_it_offers_every_function_of_the_build_contract_and_a_scope():
    assert all(callable(getattr(f08_v2_public, name)) for name in FUNCTIONS)
    assert type(f08_v2_public.SCOPE) is str


@pytest.mark.parametrize("name", NEEDS_THE_TRAIN)
def test_an_unruled_train_refuses_everything_that_names_it(name, monkeypatch):
    monkeypatch.setattr(rb, "RULINGS", {**rb.RULINGS, "mesh_statement": None})
    with pytest.raises(ValueError, match="HUMAN_INPUT"):
        getattr(f08_v2_public, name)(*KEY)


@pytest.mark.parametrize("name", FUNCTIONS)
@pytest.mark.parametrize(
    "key",
    # RB 2.1 is served too (its build row names this module, f08_v2_public.SERVED_VERSIONS): 2.2 is not
    [(KEY[0], "1.7"), (KEY[0], "2.2"), ("electric-motor-magnetics", KEY[1])],
)
def test_it_serves_only_rb_2_0(name, key, ruled):
    with pytest.raises(ValueError, match="unknown public RB 2.0 Challenge identity"):
        getattr(f08_v2_public, name)(*key)


def test_the_interface_is_the_train_module_s_never_1x(ruled):
    document = f08_v2_public.interface_document(*KEY)
    assert document["input"]["names"] == list(rb.INPUT_NAMES)
    assert document["input"]["units"] == list(rb.INPUT_UNITS)
    assert document["input"]["shape"] == [len(rb.INPUT_NAMES)]
    assert document["output"]["names"] == list(rb.GRADED_OUTPUTS)
    assert document["output"]["units"] == [
        rb.OUTPUT_UNITS[name] for name in rb.GRADED_OUTPUTS
    ]
    assert document["output"]["shape"] == [len(rb.GRADED_OUTPUTS)]
    slices = document["output"]["named_slices"]
    assert list(slices) == list(rb.GRADED_OUTPUTS)
    assert list(slices.values()) == [[i, i + 1] for i in range(len(rb.GRADED_OUTPUTS))]
    assert document["train_dtype"] == rb.interface_document()["dtype"]
    assert not set(rb.EXACT_OUTPUTS) & set(document["output"]["names"])
    assert document["input"]["names"] != list(f08_train.FIELDS)


def test_the_limits_bind_the_train_and_the_version_s_own_wall(ruled):
    document = f08_v2_public.construction_limits_document(*KEY)
    assert document["train_cases"] == rb.ROWS
    assert document["train_provenance_sha256"] == "sha256:" + rb.PROVENANCE_SHA256
    assert document["train_mesh"] == rb.RULINGS["mesh_statement"]
    policy = document["reconstruction_resource_policy"]
    wall = version_registry.REBUILD_LIMIT_SECONDS
    assert policy["build_wall_seconds_max"] == wall
    assert policy["inference_wall_seconds_max"] == wall
    assert policy["total_reconstruction_wall_seconds_max"] == (
        version_registry.task_wall_seconds(wall)
    )
    assert document["training_step_cap"] is None
    assert document["training_limit"] == "build_wall_seconds_max"
    assert "backbone_catalog" not in document
    # the registered RB 2.0 entry serves graph route v2 (registry-a rows), so its limits name the graph adapter
    assert "graph_training_adapter" in document
    assert document["live_eligible"] is False


def test_the_kit_the_trusted_material_and_the_roles_agree(ruled):
    kit = f08_v2_public.construction_kit(*KEY)
    interface = f08_v2_public.interface_document(*KEY)
    limits = f08_v2_public.construction_limits_document(*KEY)
    assert kit == {
        "id": KEY[0],
        "version": KEY[1],
        "train_digest": "sha256:" + _sha(ruled),
        "interface_digest": digest(canonical(interface)),
        "construction_limits_digest": digest(canonical(limits)),
    }
    trusted = f08_v2_public.trusted_material(*KEY)
    assert trusted["limits_document"] == limits
    assert trusted["limits_schema"] == limits["schema"]
    assert trusted["scope"] == limits["scope"] == f08_v2_public.SCOPE
    assert trusted["resource_schema"] == (
        limits["reconstruction_resource_policy"]["schema"]
    )
    roles = f08_v2_public.public_roles(*KEY)
    assert {k: roles[k] for k in ("construction_kit", "interface", "train")} == {
        "construction_kit": canonical(kit),
        "interface": canonical(interface),
        "train": ruled,
    }


def test_what_2_0_has_no_material_for_is_refused_or_absent_never_1x(ruled):
    # the physics role is 2.0's own summary envelope (sealed_pack_writer needs {version, definition}), never 1.x's
    from carbon.scoring import f08_dual_pack

    contract = f08_v2_public.physics_contract(*KEY)
    assert set(contract) == {"version", "definition"}
    assert contract["version"] != f08_dual_pack.PHYSICS_VERSION
    assert contract != f08_dual_pack.physics_contract()


def test_the_physics_envelope_restates_registered_public_facts_only():
    from carbon.scoring import f08_20_dual_pack

    contract = f08_v2_public.physics_contract(*KEY)
    definition = contract["definition"]
    assert tuple(f08_v2_public.PHYSICS_GATES) == f08_20_dual_pack.GATES
    assert tuple(f08_v2_public.PHYSICS_BAND_HZ) == f08_20_dual_pack.BAND_HZ
    assert definition["graded_outputs"] == list(rb.GRADED_OUTPUTS)
    assert definition["output_units"] == [
        rb.OUTPUT_UNITS[name] for name in rb.GRADED_OUTPUTS
    ]
    assert definition["limits"] == "per_sealed_menu_task"
    # exactly these keys: no limit value, threshold, U or scale rides in the public physics role
    assert set(definition) == {
        "challenge",
        "graded_outputs",
        "output_units",
        "mass",
        "gates",
        "band_hz",
        "limits",
    }


def test_the_development_bank_is_the_train_rows_labelled_practice(ruled):
    # model-eval ruling (27 Nov 2026): pool-only RB 2.0's practice bank is its TRAIN rows of record, no new solves
    import numpy as np

    train = f08_v2_public.load_public_train(*KEY)
    bank = f08_v2_public.development_bank(*KEY)
    rows = len(train["case_ids"])
    assert bank["case_ids"] == tuple(train["case_ids"])
    assert bank["cohorts"] == ("practice",) * rows
    assert np.array_equal(bank["inputs"], train["inputs"])
    assert np.array_equal(bank["references"], train["targets"])
    assert bank["inputs"].dtype == train["inputs"].dtype == np.dtype(rb.DTYPE)
    assert bank["inputs"].shape == (rows, len(rb.INPUT_NAMES))
    assert bank["references"].shape == (rows, len(rb.GRADED_OUTPUTS))
    assert all(record["status"] == "OK" for record in bank["reference_records"])
    assert digest(bank["solver_evidence"]) == "sha256:" + rb.PROVENANCE_SHA256
    # a fresh copy: the caller may not write the TRAIN through it
    bank["inputs"][0, 0] += 1.0
    assert not np.array_equal(bank["inputs"], train["inputs"])


def test_the_limit_and_objective_roles_state_the_registered_structure_only(ruled):
    # C4 finding 1: both roles are bound; RB 2.0's limits ride per sealed menu task, so no value is public, and the
    # objective is the exact CAD mass, minimised (f08_20_dual_pack OBJECTIVE), never a model output
    import json

    from carbon.scoring import f08_20_dual_pack

    roles = f08_v2_public.public_roles(*KEY)
    limits = json.loads(roles["important_limit_definition"])
    assert (
        limits["limits"] == "per_sealed_menu_task" and limits["public_values"] is None
    )
    assert limits["challenge"] == {"id": KEY[0], "version": KEY[1]}
    assert "0.45" not in roles["important_limit_definition"].decode()  # no 1.x limit
    objective = json.loads(roles["design_objective"])
    assert objective["objective"] == {
        "output": f08_20_dual_pack.OBJECTIVE,
        "direction": "minimize",
    }
    assert objective["model_output"] is False
    assert f08_20_dual_pack.OBJECTIVE not in rb.GRADED_OUTPUTS


def test_it_states_the_practice_measurement_of_a_registered_campaign():
    from carbon.direct_campaign import registered

    assert all(callable(getattr(f08_v2_public, name)) for name in registered.FUNCTIONS)
    assert f08_v2_public.PRACTICE_COMPONENTS == (
        ("mean", "Mean error"),
        ("worst", "Worst error"),
    )
    units = {*rb.INPUT_UNITS, *(rb.OUTPUT_UNITS[name] for name in rb.GRADED_OUTPUTS)}
    assert set(f08_v2_public.UNIT_LABELS) == units
    assert all(
        type(label) is str and label for label in f08_v2_public.UNIT_LABELS.values()
    )


def test_the_train_facts_are_the_limits_document_s(ruled):
    facts = f08_v2_public.train_facts(*KEY)
    limits = f08_v2_public.construction_limits_document(*KEY)
    assert facts["train_cases"] == rb.ROWS == limits["train_cases"]
    assert facts["train_dtype"] == "<f4" == limits["train_dtype"]
    assert facts["train_provenance_sha256"] == "sha256:" + rb.PROVENANCE_SHA256
    assert facts["file"] == "train.npz"
    assert facts["train_dtype"] == f08_v2_public.interface_document(*KEY)["train_dtype"]


def test_the_practice_scale_is_each_output_s_spread_over_the_public_train(ruled):
    import numpy as np

    targets = np.asarray(f08_v2_public.load_public_train(*KEY)["targets"], np.float64)
    scale = f08_v2_public.error_scale(*KEY)
    assert list(scale["scales"]) == list(rb.GRADED_OUTPUTS)
    for j, name in enumerate(rb.GRADED_OUTPUTS):
        column = float(targets[:, j].std())
        assert abs(scale["scales"][name]["value"] - column) <= 1e-12 * column
        assert scale["scales"][name]["unit"] == rb.OUTPUT_UNITS[name]
    # the synthetic outputs are 10 (k + 1) + 0.5 i over i = 0..218: one spread, 0.5 * sqrt((219^2 - 1) / 12)
    expected = 0.5 * ((rb.ROWS**2 - 1) / 12) ** 0.5
    assert all(
        abs(item["value"] - expected) < 1e-9 * expected
        for item in scale["scales"].values()
    )
    assert scale["reference"] == "POINT_ESTIMATE_DIAGNOSTIC"
    assert scale["direction"] == "lower_is_better"


def test_no_registered_u_reaches_the_public_build_module(ruled):
    # 10058 and model-eval RULING 11633 (review-c 11629): RB 2.0's U is private until an owner word publishes it, so the
    # public build module and the practice feedback it serves carry no U value, no U table and no U-derived flag. This
    # test names no U value itself (it is a public file too): it checks that every scale is the TRAIN spread, and that
    # nothing U-shaped is present.
    import inspect
    import json

    import numpy as np

    for name in ("PRACTICE_U", "PRACTICE_U_FLAGS", "REGISTERED_U", "U"):
        assert not hasattr(f08_v2_public, name)
    source = inspect.getsource(f08_v2_public)
    targets = np.asarray(f08_v2_public.load_public_train(*KEY)["targets"], np.float64)
    scale = f08_v2_public.error_scale(*KEY)
    served = json.dumps(scale, sort_keys=True)
    for marker in ("b4811dd9", "GATE_FACTS", "U_rec", "U-smoke", "inflated", "loose"):
        assert marker not in source and marker not in served
    for j, name in enumerate(rb.GRADED_OUTPUTS):
        item = scale["scales"][name]
        assert set(item) == {"value", "unit"}  # no flag or other U-derived field
        column = float(targets[:, j].std())
        assert abs(item["value"] - column) <= 1e-12 * column


def test_the_practice_summary_scores_the_22_graded_columns_only(ruled):
    import numpy as np

    bank = f08_v2_public.development_bank(*KEY)
    material = {"practice_reference": bank["references"]}
    reference = np.asarray(bank["references"], np.float64)
    rows = len(reference)
    exact = f08_v2_public.practice_summary(*KEY, reference.tolist(), material)
    assert exact == {
        "cases": rows,
        "n_scored": rows,
        "aggregate_error": 0.0,
        "components": {"mean": 0.0, "worst": 0.0},
    }
    # one cell off by exactly one scale: worst 1, mean 1 / (rows x 22)
    scale = f08_v2_public.error_scale(*KEY)["scales"][rb.GRADED_OUTPUTS[3]]["value"]
    shifted = reference.copy()
    shifted[5, 3] += scale
    one = f08_v2_public.practice_summary(*KEY, shifted, material)
    assert abs(one["aggregate_error"] - 1.0) < 1e-12
    assert abs(one["components"]["mean"] - 1.0 / (rows * 22)) < 1e-12
    # a trust-declaring model's 22 trust columns follow the outputs and are never scored
    trusted = np.hstack([reference, np.full_like(reference, 1e6)])
    assert f08_v2_public.practice_summary(*KEY, trusted, material) == exact
    for width in (21, 23, 43):
        with pytest.raises(ValueError, match="f08_20_practice_rows_shape"):
            f08_v2_public.practice_summary(*KEY, np.zeros((rows, width)), material)
    with pytest.raises(ValueError, match="f08_20_practice_rows_shape"):
        f08_v2_public.practice_summary(*KEY, reference[:-1], material)


def test_a_constant_train_output_has_no_practice_scale(ruled, monkeypatch):
    import numpy as np

    train = f08_v2_public.load_public_train(*KEY)
    targets = np.array(train["targets"], copy=True)
    targets[:, 0] = 1.0
    monkeypatch.setattr(
        f08_v2_public, "load_public_train", lambda *_: {**train, "targets": targets}
    )
    with pytest.raises(ValueError, match="f08_20_practice_scale_unavailable"):
        f08_v2_public.error_scale(*KEY)


def test_every_public_role_but_the_writers_accuracy_definition_is_bound(ruled):
    # live-ops 00:28Z: a signed RB 2.0 pack carried physics_contract HUMAN_INPUT and the door refused it
    # (evaluation_pack.role_unavailable); accuracy_definition is the sealed pack writer's own (sealed_pack_writer)
    from carbon.challenge_kit import physical_pack

    roles = f08_v2_public.public_roles(*KEY)
    assert set(physical_pack.PUBLIC_ROLES) - set(roles) == {"accuracy_definition"}
    assert set(roles) <= set(physical_pack.PUBLIC_ROLES)
    assert roles["physics_contract"] == canonical(f08_v2_public.physics_contract(*KEY))
    assert physical_pack.public_roles(*KEY) == roles


def test_the_practice_gates_are_the_graders_published_gates_on_the_answer_alone(ruled):
    """Walk 1 (28 Nov 2026): the RB starter failed g3 in its paid grade and practice had not said. Practice now runs
    the PUBLISHED gates on the public practice answers; the names, the outputs each reads and the rule are the
    grader's (`f08_20_dual_pack`), restated so a miner's practice imports no scoring module.
    """
    import numpy as np

    from carbon.scoring import f08_20_dual_pack as grader

    assert f08_v2_public.PHYSICS_GATES == grader.GATES
    assert f08_v2_public.GATE_MODES == grader._MODES
    assert f08_v2_public.GATE_PATCH_FREQUENCY == grader._PATCH_FREQUENCY
    assert f08_v2_public.GATE_ROUNDING_ALLOWANCE == grader.ROUNDING_ALLOWANCE
    assert f08_v2_public.GATE_STRESSES == (*grader._VON_MISES, *grader._PRINCIPALS)
    bank = f08_v2_public.development_bank(*KEY)
    reference = np.asarray(bank["references"], np.float64)
    names = list(rb.GRADED_OUTPUTS)
    patch = names.index(grader._PATCH_FREQUENCY)
    first, second = names.index(grader._MODES[0]), names.index(grader._MODES[1])
    stress = names.index(grader._VON_MISES[0])
    probes = []
    for row in reference[:8]:
        good = row.copy()
        good[patch] = 200.0  # inside the published band
        for j, name in enumerate(grader._MODES):
            good[names.index(name)] = 100.0 + j  # non-decreasing modes
        probes.append(good)
        swapped = good.copy()
        swapped[first], swapped[second] = good[second], good[first]  # g3
        probes.append(swapped)
        negative = good.copy()
        negative[stress] = -1.0  # g4
        probes.append(negative)
        band = good.copy()
        band[patch] = 900.0  # g5
        probes.append(band)
        zero = good.copy()
        zero[first] = 0.0  # g2 (and g3 stays as the order allows)
        probes.append(zero)
        for edge in (
            600.000061,
            600.5,
            601.0,
            79.95,
            79.9,
        ):  # the allowance, both sides of it (g5)
            near = good.copy()
            near[patch] = edge
            probes.append(near)
        slipped = good.copy()
        slipped[second] = good[first] * (1 - 5e-4)  # inside the allowance (g3)
        probes.append(slipped)
        bad = good.copy()
        bad[0] = float("nan")  # g1 only
        probes.append(bad)
    for probe in probes:
        assert f08_v2_public.failed_physics_gates(probe) == grader.failed_gates(
            probe
        ), probe
    # trust columns after the 22 are not read
    trusted = np.hstack([probes[0], np.full(22, -1.0)])
    assert f08_v2_public.failed_physics_gates(trusted) == ()
    counts = f08_v2_public.practice_gates(*KEY, probes, {"practice_reference": None})
    assert list(counts) == list(grader.GATES)
    assert counts == {
        name: sum(name in grader.failed_gates(p) for p in probes)
        for name in grader.GATES
    }
    assert counts["g3_modes_non_decreasing"] >= 8
