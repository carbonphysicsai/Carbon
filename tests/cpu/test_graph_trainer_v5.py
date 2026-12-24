"""Graph trainer v5: trainer v3 plus the fill-only column rule (5 Dec 2026).

A target column with zero spread over the selected TRAIN rows (Motor 1.9's `limit_crossing_j`, 0.0 on every public TRAIN
row) is scaled by 1 with its constant as the offset and carries no loss weight, so the graph's own value passes through
the decoder and nothing in TRAIN pulls on it. Every other column is v3's, bit for bit. v5 is pinned by its own sha256 and
chosen only by a Spec that names it; v2, v3 and v4 keep their bytes and every served version's limits stay as they were.
"""

from __future__ import annotations

import dataclasses
import hashlib

import numpy as np
import pytest

from carbon.challenge_registry import exam_build
from carbon.development_session import direct_graph_construction_worker as worker
from carbon.development_session import physical_graph_adapter_v2 as adapter
from carbon.development_session import physical_graph_trainer_v3 as v3
from carbon.development_session import physical_graph_trainer_v5 as v5

MOTOR_19 = ("electric-motor-magnetics", "1.9")


def _targets():
    rng = np.random.default_rng(0)
    y = rng.normal(size=(12, 4)) * np.array([1.0, 50.0, 1e-3, 1.0])
    y[:, 3] = 0.0  # a fill-only column
    return y


def test_v5_is_pinned_by_its_own_sha_and_v2_v3_v4_keep_theirs():
    spec = dataclasses.replace(adapter.SPECS[MOTOR_19], trainer="v5")
    raw = adapter.trainer_source(spec)
    assert hashlib.sha256(raw).hexdigest() == adapter.TRAINER_V5_SHA256
    assert adapter.TRAINERS["v5"] == (
        adapter.TRAINER_V5_MODULE,
        adapter.TRAINER_V5_PATH,
        adapter.TRAINER_V5_SHA256,
    )
    for name, sha in (
        ("v2", adapter.TRAINER_SHA256),
        ("v3", adapter.TRAINER_V3_SHA256),
    ):
        assert adapter.TRAINERS[name][2] == sha
    trust = hashlib.sha256(adapter.trust_trainer_source()).hexdigest()
    assert trust == adapter.TRAINER_V4_SHA256


#: The versions whose build row names trainer v5: the relaunch versions (owner relaunch, 5 Dec 2026), each served only
#: where its rows are (`registry_rows.served_version`).
RELAUNCH_V5 = {
    ("f08-ribbed-bracket", "2.1"),
    ("ai-chip-cooling", "1.1"),
    ("electric-motor-magnetics", "1.10"),
}


def test_exactly_the_relaunch_versions_pin_v5():
    import registry_rows

    from carbon.challenge_registry import exam_build

    pinned = {key for key, spec in adapter.SPECS.items() if spec.trainer == "v5"}
    assert pinned == {key for key in RELAUNCH_V5 if registry_rows.served_version(key)}
    for key in pinned:
        assert exam_build.block(*key)["graph_spec"]["trainer"] == "v5"


def test_a_fill_only_column_is_scaled_by_one_with_its_constant_as_offset():
    y = _targets()
    mu, sd = v5.standardisation(y)
    assert sd[3] == 1.0 and mu[3] == 0.0
    old_mu, old_sd = v3.standardisation(y)
    # every other column exactly as v3; v3 scaled the fill column by the 1e-9 floor
    assert np.array_equal(mu, old_mu)
    assert np.array_equal(sd[:3], old_sd[:3])
    assert old_sd[3] == np.float64(v3.SD_FLOOR)
    assert list(v5.fill_only(y)) == [False, False, False, True]


def test_without_a_fill_only_column_v5_standardises_as_v3_bit_for_bit():
    y = _targets()[:, :3]
    assert not v5.fill_only(y).any()
    for ours, theirs in zip(v5.standardisation(y), v3.standardisation(y)):
        assert np.array_equal(ours, theirs) and ours.dtype == theirs.dtype


def test_a_fill_only_column_carries_no_loss_weight():
    fill = v5.fill_only(_targets())
    weights = v5.member_weights([1.0, 2.0, 1.0, 4.0], [0, 1, 2, 3], 4, fill)
    assert list(weights) == [0.25, 0.5, 0.25, 0.0]
    # no fill mask: v3's weights exactly
    assert np.array_equal(
        v5.member_weights([1.0, 2.0, 1.0, 4.0], [0, 1, 3], 4),
        v3.member_weights([1.0, 2.0, 1.0, 4.0], [0, 1, 3], 4),
    )
    # a member of fill-only outputs only: all-zero weights, its outputs pass through (no build failure)
    assert not v5.member_weights([1.0, 1.0, 1.0, 1.0], [3], 4, fill).any()
    with pytest.raises(ValueError, match="no loss weight"):
        v5.member_weights([1.0, 1.0, 0.0, 1.0], [2], 4, fill)


def test_a_constant_stored_in_float32_counts_as_fill_only():
    y = np.full((40, 2), 0.1, dtype=np.float32)
    y[:, 1] = np.linspace(0.0, 1.0, 40, dtype=np.float32)
    assert list(v5.fill_only(y)) == [True, False]
    _mu, sd = v5.standardisation(y)
    assert sd[0] == 1.0 and sd.dtype == np.float32


def test_v5_limits_say_all_train_rows_and_v2_v3_keep_their_text():
    assert adapter.TARGET_STANDARDISATION == {
        "v2": "per_column_selected_train_rows",
        "v3": "per_column_selected_train_rows",
        "v5": "per_column_all_train_rows",
    }
    source = adapter.trainer_source(
        dataclasses.replace(adapter.SPECS[MOTOR_19], trainer="v5")
    ).decode()
    assert "mu, sd = standardisation(every)" in source
    assert "fill = fill_only(every)" in source


def test_v5_offers_v3_s_surfaces_and_layout():
    spec = dataclasses.replace(adapter.SPECS[MOTOR_19], trainer="v5")
    assert adapter.surfaces_for(spec) is adapter.TRAIN_SURFACES_V3
    assert "v5" in adapter.V3_TRAINERS and "v2" not in adapter.V3_TRAINERS


def _spec_row(**change):
    row = {
        "train_sha256": "a" * 64,
        "rows": 10,
        "inputs": 3,
        "outputs": 2,
        "dtype": "float64",
        "trainer": "v2",
        "layout": None,
        "trust_outputs": 0,
    }
    row.update(change)
    return row


@pytest.mark.parametrize(
    "change",
    [{"trainer": "v5"}, {"trainer": "v5", "layout": {"steps": 60}}, {"trainer": "v3"}],
)
def test_a_registry_row_may_name_trainer_v5(change):
    exam_build._check_spec(_spec_row(**change))


@pytest.mark.parametrize(
    "change",
    [{"trainer": "v4"}, {"trainer": "v99"}, {"trainer": "v2", "layout": {"steps": 60}}],
)
def test_a_registry_row_names_only_a_known_trainer(change):
    with pytest.raises(exam_build.ExamBuildRefused, match="build_graph_spec_value"):
        exam_build._check_spec(_spec_row(**change))


@pytest.mark.parametrize(
    "program",
    [
        worker.PHYSICAL_V2_BUILD_PROGRAM,
        worker.PHYSICAL_V2_TRUST_BUILD_PROGRAM,
        worker.PHYSICAL_V2_REGISTERED_TRUST_BUILD_PROGRAM,
    ],
)
def test_a_v5_build_program_stages_the_trainer_and_moves_nothing_else(program):
    staged = worker._with_trainer_v5(program)
    assert staged.count(repr(worker.TRAINER_V5_STAGED)) == 1
    assert program.count(repr(worker.TRAINER_V5_STAGED)) == 0
    # one anchored insertion: the rest of the program is byte for byte
    assert len(staged) == len(program) + len(", " + repr(worker.TRAINER_V5_STAGED))


def test_a_moved_program_refuses():
    with pytest.raises(RuntimeError, match="trainer v5 anchor moved"):
        worker._with_trainer_v5("print('no staged list here')")
