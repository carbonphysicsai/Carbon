"""Graded feedback detail (owner GRADED-FEEDBACK-IMPROVEMENT-GO, 15 Dec 2026): a gate-failed Carbon-JAX v3 grade names WHICH public
self_trust condition failed and WHICH stratum is weakest on a failed strata_floor gate. Names only, never a number.

- `grade_detail_feedback.derive` on a SYNTHETIC sealed pack against the real scorer (`scorer_v3.grade_arrays`): the names it gives are
  exactly the conditions the scorer failed, and it claims nothing when it cannot reproduce the scorer's receipt;
- the scorer's bars are read back from its source, so the two cannot drift apart unseen;
- the closed shape, the per-submission store, the after-grade recording from the retained files (never the grading code), the signed v15 read and its client, and a leak test: no number of
  any kind reaches the miner's reply.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from carbon.challenge_validator import direct_intake
from carbon.challenge_validator import grade_detail_feedback as gdf
from carbon.challenge_validator.ledger import AttemptLedger
from carbon.development_session import direct_submission as client

HOTKEY = "5" + "M" * 47
SID = "rtsk_" + "1" * 64
OTHER_SID = "rtsk_" + "2" * 64
EXAM = "sha256:" + "e" * 64
STRATA = ("hard", "limit", "transfer")


def _d(**parts):
    """A detail in the closed four-key shape, every part None unless given."""
    return {
        "trust_failed": None,
        "weakest_stratum": None,
        "strata_bands": None,
        "weakest_outputs": None,
        **parts,
    }


def _numbers(value):
    """Every int/float anywhere in a JSON-like value (bools are not numbers here)."""
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return []
    if isinstance(value, (int, float)):
        return [value]
    if isinstance(value, dict):
        return [n for k, v in value.items() for n in (*_numbers(k), *_numbers(v))]
    if isinstance(value, (list, tuple)):
        return [n for v in value for n in _numbers(v)]
    return [value]


# --- the scorer's own bars ---------------------------------------------------------------------------------------------


def test_the_bars_are_the_scorers_own():
    from carbon.jax_exam_v3 import scorer_v3

    text = Path(scorer_v3.__file__).read_text(encoding="utf-8")
    body = text.split("self_trust_valid = bool(", 1)[1].split("strata_floor_passed", 1)[
        0
    ]
    for name, (key, side, bar) in gdf._BARS.items():
        op = "<=" if side == "max" else ">="
        assert f"({key} {op} {bar})" in body, name
    assert "np.all(np.isfinite(all_sig))" in body and "np.all(all_sig > 0.0)" in body
    # six bars and the sigma check: nothing else decides the gate
    assert body.count(" <= ") + body.count(" >= ") == len(gdf._BARS)
    assert set(gdf.TRUST_CONDITIONS) == {"sigma_invalid", *gdf._BARS}
    assert gdf._strata_names() == STRATA == tuple(scorer_v3.STRATA_NAMES)


@pytest.mark.parametrize("name", list(gdf._BARS))
def test_each_condition_is_named_alone_when_only_its_statistic_is_outside_its_bar(name):
    good = {
        "med_z": 1.0,
        "med_z_low": 1.0,
        "p90_su": 1.0,
        "med_z_ood": 1.0,
        "med_z_ood_low": 1.0,
        "p90_su_ood": 1.0,
    }
    assert gdf.trust_failed(good, True) == []
    key, side, bar = gdf._BARS[name]
    assert (
        gdf.trust_failed({**good, key: bar}, True) == []
    )  # on the bar holds, as in the scorer
    outside = bar * 2 + 1 if side == "max" else bar / 2
    assert gdf.trust_failed({**good, key: outside}, True) == [name]
    assert gdf.trust_failed({**good, key: float("nan")}, True) == [name]


def test_an_invalid_sigma_is_named_alone():
    nan = float("nan")
    stats = dict.fromkeys(
        ("med_z", "med_z_low", "p90_su", "med_z_ood", "med_z_ood_low", "p90_su_ood"),
        nan,
    )
    assert gdf.trust_failed(stats, False) == ["sigma_invalid"]


def test_the_weakest_stratum_is_the_lowest_finite_mean_first_on_a_tie():
    assert gdf.weakest_stratum({"hard": 0.2, "limit": -0.5, "transfer": 0.1}) == "limit"
    assert gdf.weakest_stratum({"hard": -0.4, "limit": -0.4, "transfer": 0.1}) == "hard"
    assert gdf.weakest_stratum({"hard": float("nan"), "transfer": -0.9}) == "transfer"
    for nothing in ({}, None, {"other": -1.0}, {"hard": "x"}, {"hard": True}):
        assert gdf.weakest_stratum(nothing) is None


# --- derive against the real scorer, on a synthetic sealed pack -------------------------------------------------------


@pytest.fixture(scope="module")
def pack(tmp_path_factory):
    jax = pytest.importorskip("jax")
    jnp = pytest.importorskip("jax.numpy")
    pytest.importorskip("optax")
    from carbon.jax_exam_v3 import ComponentSpec, seal_pack

    root = tmp_path_factory.mktemp("gdf_pack")
    rng = np.random.default_rng(11)
    x_tr = rng.uniform(0.5, 2.0, size=(240, 3)).astype(np.float32)
    y_tr = np.stack(
        [2.0 * x_tr[:, 0] + 0.5 * x_tr[:, 1], x_tr[:, 2] ** 2], axis=-1
    ).astype(np.float32)
    np.savez(root / "train.npz", inputs=x_tr, targets=y_tr)
    spec = ComponentSpec(
        challenge_id="f1-synthetic",
        version="1.0",
        tier="component",
        dtype="float32",
        cont_indices=(0, 1, 2),
        disc_indices=(),
        n_inputs=3,
        n_outputs=2,
        n_trust=2,
        bounds=((0.5, 2.0),) * 3,
    )
    with (root / "records.jsonl").open("w", encoding="utf-8") as fh:
        for st in STRATA:
            for _ in range(18):
                xv = rng.uniform(1.8, 3.0, size=(3,)).astype(float)
                yv = [float(2.0 * xv[0] + 0.5 * xv[1]), float(xv[2] ** 2)]
                fh.write(
                    json.dumps(
                        {
                            "inputs": xv.tolist(),
                            "outputs": yv,
                            "stratum": st,
                            "class": st,
                        }
                    )
                    + "\n"
                )
    with (root / "in_range.jsonl").open("w", encoding="utf-8") as fh:
        for _ in range(20):
            xv = rng.uniform(0.6, 1.9, size=(3,)).astype(float)
            yv = [float(2.0 * xv[0] + 0.5 * xv[1]), float(xv[2] ** 2)]
            fh.write(
                json.dumps(
                    {
                        "inputs": xv.tolist(),
                        "outputs": yv,
                        "stratum": "hard",
                        "class": "ir",
                    }
                )
                + "\n"
            )
    weak = {
        "init": lambda k, kit: {
            "physics": {
                "w": jnp.zeros((3, 2), jnp.float32),
                "b": jnp.zeros((2,), jnp.float32),
            },
            "trust": {"s": jnp.full((2,), -2.0, jnp.float32)},
        },
        "forward": lambda p, xc, xd, kit: (
            xc @ (0.05 * p["physics"]["w"]) + p["physics"]["b"],
            p["trust"]["s"],
        ),
        "config": {"steps": 64, "learning_rate": 0.005, "train_fraction": 0.85},
    }
    del jax
    seal_pack(
        spec,
        records_jsonl=root / "records.jsonl",
        public_train_npz=root / "train.npz",
        u_scales=[0.2, 0.2],
        zero_panel_recipes=[weak],
        out_dir=root / "sealed",
        in_range_jsonl=root / "in_range.jsonl",
        n_min=12,
        h_min=2.25,
        in_range_p90_limit=2.0,
    )
    with np.load(root / "sealed" / "sealed_exam_v3.npz", allow_pickle=False) as arc:
        all_y = np.concatenate([arc["in_range_y"], arc["scored_y"]], axis=0).astype(
            np.float64
        )
        n_ir = len(arc["in_range_y"])
        sc_st = arc["scored_strata"]
        adm_st = int(arc["cell_strata"][np.flatnonzero(arc["admitted_mask"])[0]])
    return SimpleNamespace(
        spec=spec,
        dir=root / "sealed",
        all_y=all_y,
        n_ir=n_ir,
        sc_st=sc_st,
        adm_st=adm_st,
    )


def _grade(pack, pred, sig, sigma_floor=0.0):
    from carbon.jax_exam_v3.scorer_v3 import grade_arrays

    receipt = grade_arrays(pack.spec, pred, sig, pack.dir, sigma_floor=sigma_floor)
    detail = gdf.derive(
        pack.spec, pred, sig, pack.dir, sigma_floor=sigma_floor, receipt=receipt
    )
    return receipt, detail


def test_giant_sigma_names_the_too_wide_and_underconfident_conditions(pack):
    n = len(pack.all_y)
    receipt, detail = _grade(pack, pack.all_y.copy(), np.full((n, 2), 100.0))
    assert receipt["self_trust_valid"] is False
    assert detail["trust_failed"] == [
        "underconfident_in_range",
        "sigma_too_wide_in_range",
        "underconfident_out_of_range",
        "sigma_too_wide_out_of_range",
    ]


def test_a_tiny_sigma_on_wrong_answers_is_overconfident(pack):
    n = len(pack.all_y)
    receipt, detail = _grade(pack, pack.all_y + 1.0, np.full((n, 2), 0.01))
    assert receipt["self_trust_valid"] is False
    assert detail["trust_failed"] == [
        "overconfident_in_range",
        "overconfident_out_of_range",
    ]


@pytest.mark.parametrize("bad", [0.0, -1.0, float("nan"), float("inf")])
def test_a_missing_or_non_positive_sigma_is_sigma_invalid_alone(pack, bad):
    n = len(pack.all_y)
    sig = np.full((n, 2), 0.1)
    sig[3, 1] = bad
    receipt, detail = _grade(pack, pack.all_y + 0.1, sig)
    assert receipt["self_trust_valid"] is False
    assert detail["trust_failed"] == ["sigma_invalid"]


def test_a_collapsed_stratum_is_named_and_a_passing_trust_says_nothing(pack):
    from carbon.jax_exam_v3.scorer_v3 import STRATA_NAMES

    n = len(pack.all_y)
    pred = pack.all_y + 0.1
    pred[pack.n_ir + np.flatnonzero(pack.sc_st == pack.adm_st)] += 5000.0
    receipt, detail = _grade(pack, pred, np.full((n, 2), 0.1))
    assert (
        receipt["self_trust_valid"] is True and receipt["strata_floor_passed"] is False
    )
    assert detail == _d(weakest_stratum=STRATA_NAMES[pack.adm_st])


def test_a_passing_grade_has_no_detail(pack):
    n = len(pack.all_y)
    receipt, detail = _grade(pack, pack.all_y + 0.1, np.full((n, 2), 0.1))
    assert (
        receipt["self_trust_valid"] is True and receipt["strata_floor_passed"] is True
    )
    assert detail is None


def test_derive_reproduces_the_scorers_verdict_on_random_draws(pack):
    """The drift guard: on every draw, a condition is named exactly when the scorer failed self_trust, and never otherwise."""
    rng = np.random.default_rng(5)
    n = len(pack.all_y)
    for _ in range(40):
        pred = pack.all_y + rng.normal(
            0.0, 10 ** rng.uniform(-3, 1), size=pack.all_y.shape
        )
        sig = np.abs(rng.normal(0.0, 10 ** rng.uniform(-3, 2), size=(n, 2))) + 1e-9
        floor = float(10 ** rng.uniform(-4, -1)) if rng.random() < 0.3 else 0.0
        receipt, detail = _grade(pack, pred, sig, sigma_floor=floor)
        failed = None if detail is None else detail["trust_failed"]
        assert (failed is not None) == (receipt["self_trust_valid"] is False)
        if detail is not None:
            assert _numbers(detail) == []


def test_nothing_is_claimed_when_the_receipt_is_not_reproduced(pack):
    from carbon.jax_exam_v3.scorer_v3 import grade_arrays

    n = len(pack.all_y)
    pred, sig = pack.all_y.copy(), np.full((n, 2), 100.0)
    receipt = grade_arrays(pack.spec, pred, sig, pack.dir)
    for key in ("trust_med_z", "trust_p90_u", "trust_med_z_ood", "trust_p90_u_ood"):
        moved = {**receipt, key: receipt[key] * 1.001 + 1e-6}
        assert (
            gdf.derive(pack.spec, pred, sig, pack.dir, sigma_floor=0.0, receipt=moved)
            is None
        ), key
    # other arrays than the receipt's: nothing either
    assert (
        gdf.derive(
            pack.spec, pred + 1.0, sig, pack.dir, sigma_floor=0.0, receipt=receipt
        )
        is None
    )
    assert (
        gdf.derive(pack.spec, pred, sig, pack.dir, sigma_floor=0.0, receipt=None)
        is None
    )


# --- the closed shape --------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        _d(),
        _d(trust_failed=[]),
        {"trust_failed": ["overconfident_in_range"], "weakest_stratum": None},
        {**_d(trust_failed=["overconfident_in_range"]), "med_z": 5.1},
        _d(trust_failed=["not_a_condition"]),
        _d(trust_failed=["overconfident_out_of_range", "overconfident_in_range"]),
        _d(trust_failed=["overconfident_in_range", "overconfident_in_range"]),
        _d(trust_failed=["sigma_invalid", "overconfident_in_range"]),
        _d(trust_failed="overconfident_in_range"),
        _d(weakest_stratum="middle"),
        _d(weakest_stratum=0),
        _d(weakest_stratum=-0.41),
        _d(trust_failed=[4.0]),
        _d(strata_bands={}),
        _d(strata_bands={"hard": "TOP"}),
        _d(strata_bands={"hard": 0.42}),
        _d(strata_bands={"middle": "NEAR_KING"}),
        _d(strata_bands={"hard": "ABOVE_ZERO", "limit": "NEAR_KING"}),
        _d(strata_bands={"hard": "BELOW_STARTER"}),
        _d(strata_bands=["hard", "NEAR_KING"]),
        _d(weakest_outputs=[]),
        _d(weakest_outputs=["a", "b", "c"]),
        _d(weakest_outputs=["a", "a"]),
        _d(weakest_outputs=[3]),
        _d(weakest_outputs=["0.31"]),
        _d(weakest_outputs="core_loss"),
    ],
)
def test_valid_refuses_anything_but_the_closed_shape(bad):
    assert gdf.valid(bad) is False


def test_valid_accepts_exactly_the_closed_shape():
    assert gdf.valid(_d(trust_failed=["sigma_invalid"]))
    assert gdf.valid(_d(weakest_stratum="transfer"))
    assert gdf.valid(
        _d(trust_failed=list(gdf.TRUST_CONDITIONS[1:]), weakest_stratum="hard")
    )
    assert gdf.valid(_d(strata_bands={"hard": "BELOW_ZERO", "limit": "ABOVE_ZERO"}))
    assert gdf.valid(
        _d(
            strata_bands={
                "hard": "ZERO_TO_HALF_KING",
                "limit": "NEAR_KING",
                "transfer": "ABOVE_KING",
            }
        )
    )
    assert gdf.valid(_d(weakest_outputs=["core_loss", "torque_mean"]))


# --- (b) stratum bands and (c) weakest outputs ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "mean, king, margin, expected",
    [
        (-0.01, None, None, "BELOW_ZERO"),
        (0.0, None, None, "ABOVE_ZERO"),
        (0.35, None, 0.01, "ABOVE_ZERO"),
        (0.35, 0.0, 0.01, "ABOVE_ZERO"),  # a king at or below zero: the zero line only
        (-0.70, 0.50, 0.01, "BELOW_ZERO"),
        (0.0, 0.50, 0.01, "ZERO_TO_HALF_KING"),
        (0.249, 0.50, 0.01, "ZERO_TO_HALF_KING"),
        (0.25, 0.50, 0.01, "HALF_KING_TO_KING"),
        (0.489, 0.50, 0.01, "HALF_KING_TO_KING"),
        (0.49, 0.50, 0.01, "NEAR_KING"),
        (0.51, 0.50, 0.01, "NEAR_KING"),
        (0.511, 0.50, 0.01, "ABOVE_KING"),
        (0.50, 0.50, None, "NEAR_KING"),
        (0.5001, 0.50, None, "ABOVE_KING"),
    ],
)
def test_a_stratum_mean_is_banded_against_zero_and_the_public_king(
    mean, king, margin, expected
):
    assert gdf.band(mean, king, margin) == expected


def test_bands_need_no_starter_and_skip_a_non_finite_mean():
    means = {"hard": 0.3, "limit": -0.1, "transfer": float("nan")}
    assert gdf.strata_bands(means, None) is None
    assert gdf.strata_bands(means, {"king": None, "margin": None}) == {
        "hard": "ABOVE_ZERO",
        "limit": "BELOW_ZERO",
    }
    assert gdf.strata_bands(means, {"king": 0.5, "margin": 0.01}) == {
        "hard": "HALF_KING_TO_KING",
        "limit": "BELOW_ZERO",
    }
    text = Path(gdf.__file__).read_text(encoding="utf-8")
    assert (
        "STARTER" not in text and "crown_floor" not in text
    )  # no starter value is used (owner ZERO-AND-KING)


def test_the_anchors_are_the_public_king_view_values():
    def view(king, noise):
        return SimpleNamespace(rebuild_noise=noise, king=lambda: king)

    noise = {"value": 0.03, "measurement_digest": "x"}
    assert gdf.band_anchors(
        view({"hotkey": "h", "total": 0.4567, "since_epoch": 1}, noise)
    ) == {
        "king": 0.45,
        "margin": 0.03,
    }  # floored to the Ladder step, as the public king document shows it
    assert gdf.band_anchors(view(None, noise)) == {"king": None, "margin": 0.03}
    assert gdf.band_anchors(view(None, None)) == {"king": None, "margin": None}
    assert (
        gdf.band_anchors(None) is None
    )  # no king view: no bands, never a "no king" claim


def test_the_weakest_outputs_are_the_two_lowest_names_never_all():
    names = ["a", "b", "c", "d"]
    assert gdf.weakest_outputs({0: 0.5, 1: -0.2, 2: 0.1, 3: 0.9}, names) == ["b", "c"]
    assert gdf.weakest_outputs({0: 0.5, 1: 0.5, 2: 0.9}, names) == [
        "a",
        "b",
    ]  # a tie: lower index first
    assert gdf.weakest_outputs({0: 0.5, 1: 0.1}, names) == [
        "b"
    ]  # never every scored output
    assert gdf.weakest_outputs({0: 0.5}, names) is None
    assert gdf.weakest_outputs({0: float("nan"), 1: 0.2, 2: 0.3}, names) == ["b"]
    for bad_names in (None, ["a", "a", "c"], ["a", 3, "c"], ["0.5", "b"]):
        assert gdf.weakest_outputs({0: 0.1, 1: 0.2, 2: 0.3}, bad_names) is None


def test_derive_names_the_weakest_output_and_bands_only_from_the_reproduced_receipt(
    pack,
):
    n = len(pack.all_y)
    pred = pack.all_y.copy()
    pred[:, 1] += 3.0  # output 1 much worse than output 0
    pred[:, 0] += 0.01
    from carbon.jax_exam_v3.scorer_v3 import grade_arrays

    sig = np.full((n, 2), 0.1)
    receipt = grade_arrays(pack.spec, pred, sig, pack.dir)
    names = ["heat_rate", "dp_total"]
    anchors = {"king": 0.5, "margin": 0.01}
    detail = gdf.derive(
        pack.spec,
        pred,
        sig,
        pack.dir,
        sigma_floor=0.0,
        receipt=receipt,
        anchors=anchors,
        output_names=names,
    )
    assert detail["weakest_outputs"] == ["dp_total"]
    assert set(detail["strata_bands"]) == set(receipt["strata_means"])
    for stratum, named in detail["strata_bands"].items():
        assert named == gdf.band(receipt["strata_means"][stratum], 0.5, 0.01)
    assert _numbers(detail) == []
    # a receipt whose stratum means differ from the re-derived ones: no output named
    moved = {
        **receipt,
        "strata_means": {k: v + 0.01 for k, v in receipt["strata_means"].items()},
    }
    again = gdf.derive(
        pack.spec,
        pred,
        sig,
        pack.dir,
        sigma_floor=0.0,
        receipt=moved,
        anchors=None,
        output_names=names,
    )
    assert again is None or again["weakest_outputs"] is None
    # names that do not match the outputs: none named
    short = gdf.derive(
        pack.spec,
        pred,
        sig,
        pack.dir,
        sigma_floor=0.0,
        receipt=receipt,
        output_names=["only_one"],
    )
    assert short is None or short["weakest_outputs"] is None


def test_derive_reproduces_the_scorers_stratum_means_on_random_draws(pack):
    rng = np.random.default_rng(9)
    n = len(pack.all_y)
    from carbon.jax_exam_v3.scorer_v3 import grade_arrays

    for _ in range(20):
        pred = pack.all_y + rng.normal(
            0.0, 10 ** rng.uniform(-3, 1), size=pack.all_y.shape
        )
        receipt = grade_arrays(pack.spec, pred, np.full((n, 2), 0.1), pack.dir)
        _means, s_means = gdf.output_means(pack.spec, pred, pack.dir)
        assert set(s_means) == set(receipt["strata_means"])
        for k, v in s_means.items():
            assert gdf._same(v, receipt["strata_means"][k]), k


# --- the store and the grade-time recording ----------------------------------------------------------------------------


@pytest.fixture
def ledger(tmp_path):
    directory = tmp_path / "state"
    directory.mkdir(mode=0o700)
    return AttemptLedger(directory / "attempts.sqlite3")


DETAIL = _d(
    trust_failed=["overconfident_in_range"],
    weakest_stratum="limit",
    strata_bands={
        "hard": "HALF_KING_TO_KING",
        "limit": "BELOW_ZERO",
        "transfer": "NEAR_KING",
    },
    weakest_outputs=["t_junction_max", "dp_total"],
)


def test_the_store_keeps_one_detail_per_submission_and_exam_and_never_rewrites_it(
    ledger,
):
    assert gdf.read(ledger, SID, EXAM) is None  # no table yet: nothing, not an error
    gdf.record(ledger, SID, EXAM, DETAIL)
    gdf.record(ledger, SID, EXAM, DETAIL)  # idempotent
    assert gdf.read(ledger, SID, EXAM) == DETAIL
    assert gdf.read(ledger, OTHER_SID, EXAM) is None
    assert gdf.read(ledger, SID, "sha256:" + "f" * 64) is None
    with pytest.raises(ValueError, match="grade_detail_changed"):
        gdf.record(ledger, SID, EXAM, _d(weakest_stratum="hard"))
    for bad in (_d(), {**DETAIL, "p90": 3.2}):
        with pytest.raises(ValueError, match="grade_detail_invalid"):
            gdf.record(ledger, OTHER_SID, EXAM, bad)
    with pytest.raises(ValueError, match="grade_detail_invalid"):
        gdf.record(ledger, "task-1", EXAM, DETAIL)


def test_a_stored_detail_that_is_not_the_closed_shape_is_not_served(ledger):
    gdf.ensure(ledger)
    with ledger._db() as db:
        db.execute(
            "INSERT INTO grade_detail_v1(submission_id, exam_key, detail) VALUES(?,?,?)",
            (SID, EXAM, json.dumps({**DETAIL, "med_z": 5.0})),
        )
    assert gdf.read(ledger, SID, EXAM) is None


def _retain(pack, directory, pred, sig, *, exam_key=EXAM):
    """The files a v3 grade keeps (`lean_recipe_retention`): predictions, the compact receipt, the SE sidecar."""
    from carbon.jax_exam_v3.scorer_v3 import grade_arrays

    full = grade_arrays(pack.spec, pred, sig, pack.dir, sigma_floor=0.0)
    directory.mkdir(parents=True)
    np.savez(directory / gdf.PREDICTIONS_FILE, predictions=pred, sigma=sig)
    compact = {
        k: full[k]
        for k in (
            "total_score",
            "strata_means",
            "in_range_passed",
            "self_trust_valid",
            "strata_floor_passed",
        )
    }
    compact.update(auditor_ok=True, auditor_error=None)
    (directory / gdf.RECEIPT_FILE).write_text(json.dumps(compact))
    (directory / "exam-total-se.json").write_text(json.dumps({"exam_key": exam_key}))
    return full


def test_derive_retained_claims_only_what_reproduces_the_retained_receipt(
    pack, tmp_path
):
    n = len(pack.all_y)
    sig = np.full((n, 2), 100.0)
    full = _retain(pack, tmp_path / "a.evaluation", pack.all_y.copy(), sig)
    got = gdf.derive_retained(tmp_path / "a.evaluation", pack.spec, pack.dir)
    assert got == gdf.derive(
        pack.spec, pack.all_y.copy(), sig, pack.dir, sigma_floor=0.0, receipt=full
    )
    assert got["trust_failed"]
    receipt = tmp_path / "a.evaluation" / gdf.RECEIPT_FILE
    kept = json.loads(receipt.read_text())
    for change in (
        {"total_score": kept["total_score"] + 0.01},
        {"self_trust_valid": True},
        {"strata_means": {**kept["strata_means"], "hard": -9.0}},
    ):
        receipt.write_text(json.dumps({**kept, **change}))
        assert (
            gdf.derive_retained(tmp_path / "a.evaluation", pack.spec, pack.dir) is None
        )


def _round_grader(tmp_path, ledger, pack, monkeypatch):
    from carbon.challenge_validator import auto_grade

    grader = object.__new__(auto_grade.AutoGrader)
    base = tmp_path / "auto-grade"
    grader.root, grader.artifacts, grader.markers = (
        tmp_path,
        base / "artifacts",
        base / "markers",
    )
    for directory in (grader.artifacts, grader.markers):
        directory.mkdir(parents=True, exist_ok=True)
    grader.pool_store = None
    grader.intake = SimpleNamespace(
        adapter=SimpleNamespace(
            ledger=ledger,
            challenge_id="f1-synthetic",
            challenge_version="1.0",
            discovery=SimpleNamespace(
                evaluation_pack_snapshot=SimpleNamespace(manifest_digest=EXAM)
            ),
        )
    )
    grader._grade_detail_since = 0.0
    monkeypatch.setattr(
        grader,
        "_grade_detail_context",
        lambda adapter, discovery, snapshot: {
            "spec": pack.spec,
            "pack_dir": pack.dir,
            "output_names": None,
        },
    )
    grader.intake.koth_view = SimpleNamespace(rebuild_noise=None, king=lambda: None)
    return grader


def test_the_round_records_each_new_graded_grade_once_from_its_retained_files(
    pack, ledger, tmp_path, monkeypatch
):
    grader = _round_grader(tmp_path, ledger, pack, monkeypatch)
    n = len(pack.all_y)
    sig = np.full((n, 2), 100.0)
    third, fourth = "rtsk_" + "3" * 64, "rtsk_" + "4" * 64
    _retain(pack, grader.artifacts / (SID + ".evaluation"), pack.all_y.copy(), sig)
    _retain(
        pack, grader.artifacts / (OTHER_SID + ".evaluation"), pack.all_y.copy(), sig
    )
    _retain(
        pack,
        grader.artifacts / (third + ".evaluation"),
        pack.all_y.copy(),
        sig,
        exam_key="sha256:" + "f" * 64,
    )
    _retain(pack, grader.artifacts / (fourth + ".evaluation"), pack.all_y.copy(), sig)
    grader._write(SID, "GRADED")
    grader._write(OTHER_SID, "FAILED")
    grader._write(third, "GRADED")
    # `fourth` has no marker yet: still being graded
    grader._record_grade_details()
    assert gdf.read(ledger, SID, EXAM)["trust_failed"]
    assert gdf.read(ledger, OTHER_SID, EXAM) is None  # not GRADED
    assert gdf.read(ledger, third, EXAM) is None  # another exam
    assert gdf.read(ledger, fourth, EXAM) is None
    grader._write(fourth, "GRADED")
    grader._record_grade_details()
    assert gdf.read(ledger, fourth, EXAM) == gdf.read(ledger, SID, EXAM)


def test_the_round_skips_grades_retained_before_it_started_and_never_fails_the_round(
    pack, ledger, tmp_path, monkeypatch
):
    import time

    grader = _round_grader(tmp_path, ledger, pack, monkeypatch)
    n = len(pack.all_y)
    _retain(
        pack,
        grader.artifacts / (SID + ".evaluation"),
        pack.all_y.copy(),
        np.full((n, 2), 100.0),
    )
    grader._write(SID, "GRADED")
    grader._grade_detail_since = time.time() + 60.0
    grader._record_grade_details()
    assert gdf.read(ledger, SID, EXAM) is None  # the backlog is never walked
    grader._grade_detail_since = 0.0
    grader._grade_detail_done = set()
    monkeypatch.setattr(
        gdf, "derive_retained", lambda *a, **k: (_ for _ in ()).throw(OSError("x"))
    )
    for _ in range(4):
        grader._record_grade_details()  # deferred, logged, never raised
    assert SID in grader._grade_detail_done and grader._grade_detail_tries[SID] == 3


def test_no_changed_file_is_a_grading_path_and_both_rounds_record():
    import inspect

    from carbon.challenge_validator import auto_grade
    from carbon.challenge_validator import direct_receiver as dr

    for path in (
        "carbon/challenge_validator/grade_detail_feedback.py",
        "carbon/challenge_validator/auto_grade.py",
        "carbon/challenge_validator/direct_intake.py",
        "carbon/development_session/direct_submission.py",
    ):
        assert not dr.grading_path(path), path
    assert dr.grading_path("carbon/challenge_validator/lean_recipe_retention.py")
    assert "self._record_grade_details()" in inspect.getsource(
        auto_grade.AutoGrader._run_once_parallel
    )
    assert "self._record_grade_details()" in inspect.getsource(
        auto_grade.AutoGrader._run_once
    )
    # and after the round that graded (an idle door runs no next round)
    assert "self._record_grade_details()" in inspect.getsource(
        auto_grade.AutoGrader.run_once
    )


# --- the signed v15 read and its client --------------------------------------------------------------------------------


def _intake(ledger, owners, state="GRADED"):
    intake = SimpleNamespace(
        challenge=SimpleNamespace(
            challenge_id="cowos-pinfin-jet-coldplate", version="1.1"
        ),
        grade_marker=lambda sid: {"state": state},
        adapter=SimpleNamespace(
            owner=lambda sid: owners.get(sid),
            ledger=ledger,
            discovery=SimpleNamespace(
                evaluation_pack_snapshot=SimpleNamespace(manifest_digest=EXAM)
            ),
            refusal_detail=lambda sid: None,
            contract_digest="sha256:" + "c" * 64,
        ),
        queue_view=SimpleNamespace(held=lambda: None),
        fee_ledger=None,
    )
    intake._grade_state_v4 = lambda hotkey, sid: (state, None)
    intake._grade_state = lambda hotkey, sid: state
    intake._held = lambda: None
    intake._set_aside_answer = lambda hotkey: None
    intake.grade_worker = lambda: None
    intake._refusal_detail = lambda sid: None
    intake._failure_class_row = lambda sid: None
    intake._recipe_spot_row = lambda sid: None
    intake._active_fee_policy = lambda: None
    intake._rerun_task_id = lambda hotkey, sid: None
    return intake


ALL = {f"v{n}": True for n in range(4, 16)}


def _read(intake, **kw):
    return direct_intake.DirectRecipeIntake._feedback(
        intake, HOTKEY, submission_id=SID, **kw
    )


def test_v15_names_the_conditions_of_the_callers_own_gate_failed_grade_and_no_number(
    ledger,
):
    gdf.record(ledger, SID, EXAM, DETAIL)
    reply = _read(_intake(ledger, {SID: HOTKEY}), **ALL)
    assert reply.status == 200, reply.body
    assert reply.body["schema"] == direct_intake.FEEDBACK_REPLY_SCHEMA_V15
    submission = reply.body["submission"]
    assert submission["grade_detail"] == DETAIL
    assert (
        submission["fee"] is None
    )  # a door without fees: v15 says None where v14 refuses
    assert _numbers(submission["grade_detail"]) == []


def test_v15_says_none_for_a_grade_without_detail_and_for_a_state_that_is_not_graded(
    ledger,
):
    assert (
        _read(_intake(ledger, {SID: HOTKEY}), **ALL).body["submission"]["grade_detail"]
        is None
    )
    gdf.record(ledger, SID, EXAM, DETAIL)
    reply = _read(_intake(ledger, {SID: HOTKEY}, state="QUEUED"), **ALL)
    assert reply.body["submission"]["grade_detail"] is None


def test_v2_to_v14_replies_never_carry_the_field(ledger):
    gdf.record(ledger, SID, EXAM, DETAIL)
    intake = _intake(ledger, {SID: HOTKEY})
    for top in range(3, 14):
        kw = {f"v{n}": True for n in range(4, top + 1)} if top >= 4 else {"v3": True}
        reply = _read(intake, **kw)
        assert "grade_detail" not in reply.body["submission"], top
        assert reply.body["schema"] != direct_intake.FEEDBACK_REPLY_SCHEMA_V15
    # v14 alone on a door without fees still refuses, as before
    v14 = {f"v{n}": True for n in range(4, 15)}
    assert _read(intake, **v14).status == 400


def test_v15_never_answers_for_another_hotkeys_submission(ledger):
    gdf.record(ledger, SID, EXAM, DETAIL)
    reply = _read(_intake(ledger, {SID: "5" + "N" * 47}), **ALL)
    assert reply.status == 404 and "grade_detail" not in repr(reply.body)


def test_v15_is_a_recognised_reply_and_advertised_and_implies_every_older_field():
    assert direct_intake.feedback_reply({"reply": "v15", "submission_id": SID}) == "v15"
    assert direct_intake.feedback_reply({"reply": "v16", "submission_id": SID}) is None
    text = Path(direct_intake.__file__).read_text(encoding="utf-8")
    assert '"exam_feedback_v15"' in text
    assert 'v15=reply == "v15"' in text
    assert '**({"grade_detail": grade_detail} if v15 else {})' in text


def _client_submission(**extra):
    base = {
        "submission_id": SID,
        "grade_state": "GRADED",
        "failure": None,
        "held_position": None,
        "gate_failures": None,
        "grade_worker": {
            k: (False if k == "gpu" else None) for k in client.GRADE_WORKER_KEYS
        },
        "failure_class": None,
        "rerun_task_id": None,
        "refusal_detail": None,
    }
    return {**base, **extra}


def test_the_client_asks_for_v15_where_advertised_and_checks_its_closed_shape():
    assert client.FEEDBACK_REPLIES[0][0] == 15
    assert (
        client.FEEDBACK_V15_FACTS["reply_schema"]
        == direct_intake.FEEDBACK_REPLY_SCHEMA_V15
    )
    states = client.GRADE_STATES_V12
    ok = _client_submission(fee=None, grade_detail=DETAIL)
    assert client._submission_valid(15, ok, SID, states)
    assert client._submission_valid(
        15, {**ok, "fee": {"status": "CHARGED_BURN", "credit_id": None}}, SID, states
    )
    assert client._submission_valid(15, {**ok, "grade_detail": None}, SID, states)
    for bad in (
        {**ok, "grade_detail": {**DETAIL, "med_z": 5.0}},
        {**ok, "grade_detail": _d(trust_failed=[3.9])},
        {**ok, "grade_detail": _d(weakest_outputs=[0.12])},
        {**ok, "grade_detail": _d(strata_bands={"hard": 0.5})},
        {**ok, "grade_state": "QUEUED"},
        {**ok, "fee": {"status": "PAID", "credit_id": None}},
        {**ok, "fee": {"status": "CHARGED_BURN", "credit_id": "c1"}},
        {k: v for k, v in ok.items() if k != "grade_detail"},
        {k: v for k, v in ok.items() if k != "fee"},
    ):
        assert not client._submission_valid(15, bad, SID, states), bad
    # a v13 reply is unchanged: no fee, no grade_detail
    assert client._submission_valid(13, _client_submission(), SID, states)
    assert not client._submission_valid(13, ok, SID, states)


def test_the_conditions_and_strata_are_names_never_numbers():
    for name in (*gdf.TRUST_CONDITIONS, *gdf._strata_names()):
        assert type(name) is str and not any(ch.isdigit() for ch in name)
    source = Path(gdf.__file__).read_text(encoding="utf-8")
    assert "json.dumps(detail" in source and "valid(detail)" in source


def test_a_part_not_started_by_the_deadline_is_skipped_never_guessed(pack):
    import time

    n = len(pack.all_y)
    sig = np.full((n, 2), 100.0)
    from carbon.jax_exam_v3.scorer_v3 import grade_arrays

    receipt = grade_arrays(pack.spec, pack.all_y.copy(), sig, pack.dir, sigma_floor=0.0)
    assert receipt["self_trust_valid"] is False
    late = gdf.derive(
        pack.spec,
        pack.all_y.copy(),
        sig,
        pack.dir,
        sigma_floor=0.0,
        receipt=receipt,
        output_names=["a", "b"],
        deadline=time.monotonic() - 1.0,
    )
    assert late is None or (
        late["trust_failed"] is None and late["weakest_outputs"] is None
    )
    on_time = gdf.derive(
        pack.spec,
        pack.all_y.copy(),
        sig,
        pack.dir,
        sigma_floor=0.0,
        receipt=receipt,
        deadline=time.monotonic() + 60.0,
    )
    assert on_time["trust_failed"]


def test_the_budget_is_operational():
    assert gdf.BUDGET_SECONDS == 10.0


@pytest.mark.parametrize(
    "outcome, records",
    [
        (("rtsk_" + "a" * 64, "GRADED"), 1),
        (("rtsk_" + "a" * 64, "CANDIDATE_FAILED"), 0),
        (("rtsk_" + "a" * 64, "FAILED"), 0),
        (None, 0),
    ],
)
def test_the_round_that_grades_records_its_detail_at_once(outcome, records):
    """Live 116, 15 Dec 2026: the detail step ran only at a round's start, and a door with nothing more to grade runs no
    next round, so its last grade got no detail (cowos11, warpage10). `run_once` now records right after a GRADED round.
    """
    from carbon.challenge_validator import auto_grade

    grader = object.__new__(auto_grade.AutoGrader)
    calls = []
    grader._run_once = lambda: outcome
    grader._record_grade_details = lambda: calls.append(1)
    assert grader.run_once() == outcome
    assert len(calls) == records


def test_a_graded_task_without_a_detail_is_named_in_the_journal(tmp_path, monkeypatch):
    """No silent outcome: a graded task the step leaves without a detail logs ``grade_detail_none`` with a closed reason."""
    from carbon.battery import intake as battery_intake
    from carbon.challenge_validator import auto_grade

    logged = []
    monkeypatch.setattr(
        battery_intake, "log", lambda event, **fields: logged.append((event, fields))
    )
    auto_grade._log_detail_none("not_reproduced")
    assert logged == [("grade_detail_none", {"reason": "not_reproduced"})]
    assert set(gdf.NONE_REASONS) == {
        "not_graded",
        "other_exam",
        "receipt_invalid",
        "not_reproduced",
        "detail_empty",
    }
