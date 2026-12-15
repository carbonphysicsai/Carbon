"""Which public condition a gate-failed v3 grade missed: the miner's own feedback (owner GRADED-FEEDBACK-IMPROVEMENT-GO, 15 Dec 2026).

A Carbon-JAX v3 grade that fails the ``self_trust`` gate says WHICH published condition of that gate failed, and one that fails the
``strata_floor`` gate says WHICH stratum is weakest. Names only:

- ``trust_failed``: the failed conditions, in `TRUST_CONDITIONS` order (``sigma_invalid`` alone when a sigma is missing, not finite or not
  positive, because every other condition is then undefined); None when the self_trust gate passed;
- ``weakest_stratum``: the stratum (`scorer_v3.STRATA_NAMES`) with the lowest stratum mean when the strata_floor gate failed, else None;
- ``strata_bands``: on every graded grade, each stratum's coarse band (`BANDS`) against public values only (owner
  GRADED-FEEDBACK-BANDS-ZERO-AND-KING): zero, and the door's PUBLIC king total (as the king document shows it) with half of it, and
  the Challenge's registered KOTH margin as "near"; before a door has a king, the zero line only. No starter value is used;
- ``weakest_outputs``: on every graded grade, the names of the (at most) 2 registered outputs with the lowest mean cell score, weakest
  first (the output names are public: the pack's public interface ``output.names``); else None.

Published, prospective, for every v3 Challenge (exam-agnostic: the conditions and strata are the scorer's own, not a version's). NEVER
shown: a median, a percentile, a ratio, a stratum or output mean, a threshold, a count, a class, a case. Only closed names leave this
module: a condition name (the conditions are the published rule of the self_trust gate), a stratum name (named in the exam's published
facts), a band name, and a registered output name (in the exam's public interface).

The conditions and the output means are re-derived from the grade's OWN arrays by the scorer's own formula, at grade time, and are
claimed only when they reproduce the scorer's receipt (its four trust statistics and its ``self_trust_valid``; its stratum means): any
difference, and that part is None, never a guess. They are kept per submission in a table of their own beside the Ladder (`grade_detail_v1`), so no stored Ladder
document changes shape and a rollback to code without this module leaves the table unread. They are served only on the v15 feedback reply
(`direct_intake`): older clients never ask for it.
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
import time
from pathlib import Path

from carbon.challenge_validator.ledger import LEDGER_BUSY_SECONDS

#: The published conditions of the v3 self_trust gate, each named for what failed (in range = the in-range set, out of range = the
#: scored set): a predicted sigma invalid; errors too large for the sigma (overconfident); errors too small for the sigma
#: (underconfident); the sigma too wide against the output scale.
TRUST_CONDITIONS = (
    "sigma_invalid",
    "overconfident_in_range",
    "underconfident_in_range",
    "sigma_too_wide_in_range",
    "overconfident_out_of_range",
    "underconfident_out_of_range",
    "sigma_too_wide_out_of_range",
)
#: The scorer's own bars (`scorer_v3.grade_arrays`, self_trust_valid); a test reads them back from the scorer's source, so the two
#: cannot drift apart unseen. Each condition FAILS when its statistic is outside its bar.
_BARS = {
    "overconfident_in_range": ("med_z", "max", 4.0),
    "underconfident_in_range": ("med_z_low", "min", 0.25),
    "sigma_too_wide_in_range": ("p90_su", "max", 15.0),
    "overconfident_out_of_range": ("med_z_ood", "max", 12.0),
    "underconfident_out_of_range": ("med_z_ood_low", "min", 0.15),
    "sigma_too_wide_out_of_range": ("p90_su_ood", "max", 25.0),
}
#: The receipt's public statistic of each re-derived one (`scorer_v3` receipt keys): all four must match before anything is claimed.
_RECEIPT_KEYS = {
    "med_z": "trust_med_z",
    "p90_su": "trust_p90_u",
    "med_z_ood": "trust_med_z_ood",
    "p90_su_ood": "trust_p90_u_ood",
}
#: The coarse band of one stratum mean m against zero and the public king total K > 0, with the registered margin g as "near" (owner
#: GRADED-FEEDBACK-BANDS-ZERO-AND-KING): m < 0: BELOW_ZERO; no king (or K <= 0) and m >= 0: ABOVE_ZERO; m < K/2: ZERO_TO_HALF_KING;
#: m < K - g: HALF_KING_TO_KING; m <= K + g: NEAR_KING; else ABOVE_KING.
BANDS = (
    "BELOW_ZERO",
    "ABOVE_ZERO",
    "ZERO_TO_HALF_KING",
    "HALF_KING_TO_KING",
    "NEAR_KING",
    "ABOVE_KING",
)
_KING_BANDS = frozenset(
    {"ZERO_TO_HALF_KING", "HALF_KING_TO_KING", "NEAR_KING", "ABOVE_KING"}
)
#: How many of the weakest outputs are named (owner GRADED-FEEDBACK-IMPROVEMENT-GO: "the 2 weakest output names").
#: OPERATIONAL (not a scientific value; 15 Dec 2026): the most seconds one grade round spends on details
#: (`auto_grade.AutoGrader._record_grade_details`). A detail not reached is asked again next round; inside `derive` a part not
#: started by the deadline is skipped (None, never a guess).
BUDGET_SECONDS = 10.0

#: OPERATIONAL (15 Dec 2026): the step takes every GRADED grade retained at or after this
#: fixed time (2026-12-15T21:50:00Z, just before the first v15 door move at about 21:52Z), not only those after the
#: receiver's own start, so no restart loses a detail; older retained grades are never walked.
SINCE_EPOCH = 1797371400.0

#: OPERATIONAL: the most details one round derives (each one `scorer_v3.grade_arrays` call), so a backlog after a restart
#: drains over a few rounds and never holds one round past `BUDGET_SECONDS`.
PER_ROUND = 3

#: The retained files of a graded v3 grade (``auto-grade/artifacts/<task>.evaluation/``, written by the grade itself and never
#: changed here): its predictions and sigmas, and its compact receipt.
PREDICTIONS_FILE = "predictions.npz"
RECEIPT_FILE = "v3-grade-receipt.json"
#: the compact receipt's verdicts a re-grade must reproduce before anything is claimed
_REPRODUCED = ("self_trust_valid", "strata_floor_passed", "in_range_passed")

WEAKEST_OUTPUTS = 2
#: A registered output name: the public interface's form (a bound on what may be shown, not a policy value).
_OUTPUT = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,95}")
KEYS = ("trust_failed", "weakest_stratum", "strata_bands", "weakest_outputs")
_SUBMISSION = re.compile(r"rtsk_[0-9a-f]{64}")
_EXAM = re.compile(r"sha256:[0-9a-f]{64}")

DDL = """
CREATE TABLE IF NOT EXISTS grade_detail_v1(
    submission_id TEXT NOT NULL,
    exam_key TEXT NOT NULL,
    detail TEXT NOT NULL,
    PRIMARY KEY(submission_id, exam_key)
);
"""


def _strata_names():
    from carbon.jax_exam_v3.scorer_v3 import STRATA_NAMES

    return tuple(STRATA_NAMES)


def _same(a, b):
    """Whether two statistics are the same number (both NaN counts as the same: an invalid sigma gives NaN on both sides)."""
    if (
        type(a) not in (int, float)
        or type(b) not in (int, float)
        or isinstance(a, bool)
        or isinstance(b, bool)
    ):
        return False
    if math.isnan(a) or math.isnan(b):
        return math.isnan(a) and math.isnan(b)
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)


def _trust_statistics(spec, all_pred, all_sig, pack_dir, sigma_floor):
    """The six self_trust statistics and the sigma check, by the scorer's own formula (`scorer_v3.grade_arrays`), on the same arrays."""
    import numpy as np

    from carbon.jax_exam_v3.contract_v3 import ComponentSpec, PolicySpec
    from carbon.jax_exam_v3.trainer_v3 import fill_only

    with np.load(Path(pack_dir) / "sealed_exam_v3.npz", allow_pickle=False) as arc:
        ir_y, sc_y, u_arr = arc["in_range_y"], arc["scored_y"], arc["u_scales"]
    all_pred, all_sig = np.asarray(all_pred), np.asarray(all_sig)
    n_ir = len(ir_y)
    ir_pred, sc_pred, ir_sig, sc_sig = (
        all_pred[:n_ir],
        all_pred[n_ir:],
        all_sig[:n_ir],
        all_sig[n_ir:],
    )
    if isinstance(spec, ComponentSpec) and spec.trust_derive is not None:
        import jax
        import jax.numpy as jnp

        td_fn = jax.jit(jax.vmap(spec.trust_derive))
        res_ir = np.abs(
            np.asarray(td_fn(jnp.asarray(ir_pred)), np.float64)
            - np.asarray(td_fn(jnp.asarray(ir_y)), np.float64)
        )
        res_sc = np.abs(
            np.asarray(td_fn(jnp.asarray(sc_pred)), np.float64)
            - np.asarray(td_fn(jnp.asarray(sc_y)), np.float64)
        )
        t_all = np.asarray(
            td_fn(jnp.asarray(np.concatenate([ir_y, sc_y], 0))), np.float64
        )
    else:
        res_ir, res_sc = np.abs(ir_pred - ir_y), np.abs(sc_pred - sc_y)
        t_all = np.asarray(np.concatenate([ir_y, sc_y], 0), np.float64)
    sf_np = np.asarray(sigma_floor, np.float64) + 1e-6
    sig_ir, sig_sc = np.maximum(ir_sig, sf_np), np.maximum(sc_sig, sf_np)
    act = (
        np.ones((t_all.shape[-1],), dtype=bool)
        if isinstance(spec, PolicySpec)
        else ~fill_only(t_all.reshape(-1, t_all.shape[-1]))
    )
    u_tr = (
        u_arr
        if len(u_arr) == sig_ir.shape[-1]
        else np.maximum(np.std(t_all.reshape(-1, t_all.shape[-1]), axis=0), 1e-6)
    )
    res_ir_low, res_sc_low = np.maximum(res_ir, sf_np), np.maximum(res_sc, sf_np)
    with np.errstate(all="ignore"):
        if np.any(act):
            stats = {
                "med_z": float(np.median(res_ir[..., act] / sig_ir[..., act])),
                "med_z_low": float(np.median(res_ir_low[..., act] / sig_ir[..., act])),
                "p90_su": float(np.percentile(sig_ir[..., act] / u_tr[act], 90)),
            }
        else:
            stats = {"med_z": 1.0, "med_z_low": 1.0, "p90_su": 0.0}
        if np.any(act) and len(res_sc):
            stats.update(
                med_z_ood=float(np.median(res_sc[..., act] / sig_sc[..., act])),
                med_z_ood_low=float(np.median(res_sc_low[..., act] / sig_sc[..., act])),
                p90_su_ood=float(np.percentile(sig_sc[..., act] / u_tr[act], 90)),
            )
        else:
            stats.update(med_z_ood=1.0, med_z_ood_low=1.0, p90_su_ood=0.0)
    sigma_ok = bool(np.all(np.isfinite(all_sig)) and np.all(all_sig > 0.0))
    return stats, sigma_ok


def trust_failed(stats, sigma_ok):
    """The failed conditions (`TRUST_CONDITIONS` order) of these statistics, or [] when every condition holds."""
    if not sigma_ok:
        return ["sigma_invalid"]
    failed = []
    for name in TRUST_CONDITIONS[1:]:
        key, side, bar = _BARS[name]
        value = stats[key]
        holds = (
            value <= bar if side == "max" else value >= bar
        )  # NaN holds nowhere, as in the scorer
        if not holds:
            failed.append(name)
    return failed


def weakest_stratum(strata_means):
    """The stratum name with the lowest mean (first in `STRATA_NAMES` order on a tie), or None when no mean is a finite number."""
    names = _strata_names()
    if type(strata_means) is not dict:
        return None
    found = [
        (value, names.index(name), name)
        for name, value in strata_means.items()
        if name in names
        and type(value) in (int, float)
        and not isinstance(value, bool)
        and math.isfinite(value)
    ]
    return min(found)[2] if found else None


def band(mean, king, margin):
    """The `BANDS` name of one stratum mean, or None when the mean is not a finite number."""
    if not _finite(mean):
        return None
    if mean < 0.0:
        return "BELOW_ZERO"
    if not _finite(king) or king <= 0.0:
        return "ABOVE_ZERO"
    g = margin if _finite(margin) and margin > 0 else 0.0
    if mean < king / 2.0:
        return "ZERO_TO_HALF_KING"
    if mean < king - g:
        return "HALF_KING_TO_KING"
    if mean <= king + g:
        return "NEAR_KING"
    return "ABOVE_KING"


def strata_bands(strata_means, anchors):
    """``{stratum: band}`` of every stratum with a finite mean, or None (no anchors, no stratum). ``anchors`` is
    ``{"king", "margin"}``: the public king total (None before a door has a king) and the registered margin.
    """
    if type(anchors) is not dict or type(strata_means) is not dict:
        return None
    names = _strata_names()
    found = {}
    for name, mean in strata_means.items():
        if name in names:
            named = band(mean, anchors.get("king"), anchors.get("margin"))
            if named is not None:
                found[name] = named
    return found or None


def output_means(spec, all_pred, pack_dir):
    """``({output index: mean cell score}, {stratum name: mean})`` over the admitted cells, by the scorer's own cell formula
    (`scorer_v3.grade_arrays`), on the same arrays. The stratum means are returned so the caller can check them against the receipt.
    """
    import numpy as np

    from carbon.jax_exam_v3 import scorer_v3 as sv
    from carbon.jax_exam_v3.contract_v3 import ComponentSpec

    pack = Path(pack_dir)
    man = json.loads((pack / "sealed_manifest_v3.json").read_text("utf-8"))
    traj, tkeys = not isinstance(spec, ComponentSpec), sv._traj_keys(spec)
    with np.load(pack / "sealed_exam_v3.npz", allow_pickle=False) as arc:
        ir_y, sc_y, sc_st, sc_cls, u_arr, anchors, admitted, c_st, c_cls, c_out = (
            arc[k]
            for k in (
                "in_range_y",
                "scored_y",
                "scored_strata",
                "scored_classes",
                "u_scales",
                "zero_anchors",
                "admitted_mask",
                "cell_strata",
                "cell_classes",
                "cell_outputs",
            )
        )
        skeys = (*tkeys, "xi") if (traj and "in_range_xi" in arc.files) else tkeys
        sc_x = (
            sv._wrap_traj(spec, tuple(arc[f"scored_{k}"] for k in skeys))
            if traj
            else arc["scored_x"]
        )
        has_tan = "tangent_base_idx" in arc.files and len(arc["tangent_base_idx"]) > 0
        tan_pert = arc["tangent_pert_idx"] if has_tan else None
    sc_pred = np.asarray(all_pred)[len(ir_y) :]
    sc_err, sc_valid = sv._compute_error_u(spec, sc_pred, sc_y, u_arr, sc_x)
    fl_u = float(man.get("floor_u", sv.F1_FLOOR_U))
    sc_val_mask = np.ones((len(sc_y),), dtype=bool)
    if tan_pert is not None:
        sc_val_mask[tan_pert] = False
    ow = getattr(spec, "output_weights", None)
    by_stratum, by_output = {}, {}
    for ci in np.flatnonzero(admitted):
        st, cl, j = int(c_st[ci]), int(c_cls[ci]), int(c_out[ci])
        m = (sc_st == st) & (sc_cls == cl) & sc_valid[:, j] & sc_val_mask
        if np.any(m):
            ce, anc = float(np.mean(np.maximum(sc_err[m, j], fl_u))), float(anchors[ci])
            score = float(
                np.clip(math.log(anc / ce) / math.log(anc / fl_u), sv.F1_CELL_LOW, 1.0)
            )
            wj = float(ow[j]) if (ow is not None and j < len(ow)) else 1.0
            by_stratum.setdefault(st, []).append((wj, score))
            by_output.setdefault(j, []).append(score)
    s_means = {
        sv.STRATA_NAMES[k]: float(
            sum(w * x for w, x in v) / max(sum(w for w, _ in v), 1e-12)
        )
        for k, v in sorted(by_stratum.items())
    }
    return {j: float(np.mean(v)) for j, v in by_output.items()}, s_means


def weakest_outputs(means, names):
    """The names of the (at most) `WEAKEST_OUTPUTS` outputs with the lowest mean, weakest first (lower index first on a tie), never
    every scored output (at least one stronger output stays unnamed); None when there is nothing to name.
    """
    if type(names) is not list or not all(
        type(n) is str and _OUTPUT.fullmatch(n) for n in names
    ):
        return None
    if len(set(names)) != len(names):
        return None
    scored = sorted(
        (v, j) for j, v in means.items() if 0 <= j < len(names) and _finite(v)
    )
    count = min(WEAKEST_OUTPUTS, len(scored) - 1)
    return [names[j] for _v, j in scored[:count]] if count > 0 else None


def derive(
    spec,
    all_pred,
    all_sig,
    pack_dir,
    *,
    sigma_floor,
    receipt,
    anchors=None,
    output_names=None,
    deadline=None,
):
    """The allow-listed detail of a graded v3 grade, or None (nothing to claim).

    ``receipt`` is the scorer's public receipt of the same grade. ``trust_failed`` is filled only when the receipt says the self_trust
    gate failed AND the re-derived statistics reproduce the receipt's four trust statistics; ``weakest_stratum`` only when the receipt
    says the strata_floor gate failed; ``strata_bands`` with ``anchors`` ``{"king", "margin"}`` (public values only); ``weakest_outputs`` only when the re-derived stratum means reproduce the receipt's and ``output_names`` (the public
    interface's ``output.names``) has one name per output. ``deadline`` (a `time.monotonic` value): a re-derivation not started
    by then is skipped (its field None).
    """

    def _in_time():
        return deadline is None or time.monotonic() < deadline

    if type(receipt) is not dict:
        return None
    failed = None
    if receipt.get("self_trust_valid") is False and _in_time():
        stats, sigma_ok = _trust_statistics(
            spec, all_pred, all_sig, pack_dir, sigma_floor
        )
        names = trust_failed(stats, sigma_ok)
        if names and all(
            _same(stats[k], receipt.get(r)) for k, r in _RECEIPT_KEYS.items()
        ):
            failed = names
    strata = receipt.get("strata_means")
    stratum = (
        weakest_stratum(strata) if receipt.get("strata_floor_passed") is False else None
    )
    bands = strata_bands(strata, anchors)
    outputs = None
    if output_names is not None and type(strata) is dict and strata and _in_time():
        means, s_means = output_means(spec, all_pred, pack_dir)
        reproduced = set(s_means) == set(strata) and all(
            _same(s_means[k], strata[k]) for k in strata
        )
        if (
            reproduced
            and type(output_names) is list
            and max(means, default=-1) < len(output_names)
        ):
            outputs = weakest_outputs(means, output_names)
    detail = {
        "trust_failed": failed,
        "weakest_stratum": stratum,
        "strata_bands": bands,
        "weakest_outputs": outputs,
    }
    return detail if valid(detail) else None


#: The closed reasons a graded task gets no detail (`auto_grade` logs them as ``grade_detail_none``).
NONE_REASONS = (
    "not_graded",
    "other_exam",
    "receipt_invalid",
    "not_reproduced",
    "detail_empty",
)


def derive_retained(
    evaluation_dir,
    spec,
    pack_dir,
    *,
    anchors=None,
    output_names=None,
    deadline=None,
    why=None,
):
    """The detail of a grade from its retained files only, after the grade (owner GRADED-FEEDBACK-IMPROVEMENT-GO), or None.

    Nothing of the grade runs again but the pinned scorer itself: `scorer_v3.grade_arrays` on the retained predictions and sigmas
    with the spec's own sigma floor and the receipt's auditor verdict. The detail is claimed only when that re-grade reproduces
    the retained compact receipt (its total, its stratum means and its gate verdicts); else None. Read only: it never writes the
    evaluation files, the grade, the Ladder or the crown.
    """
    import numpy as np

    from carbon.jax_exam_v3 import scorer_v3

    directory = Path(evaluation_dir)

    def _none(reason):
        if type(why) is list:
            why.append(reason)  # a `NONE_REASONS` code for the caller's log

    saved = json.loads((directory / RECEIPT_FILE).read_bytes())
    if type(saved) is not dict:
        return _none("receipt_invalid")
    with np.load(directory / PREDICTIONS_FILE, allow_pickle=False) as arc:
        pred = np.asarray(arc["predictions"])
        sig = np.asarray(arc["sigma"])
    floor = getattr(spec, "sigma_floor", None)
    sf = np.asarray(0.0 if floor is None else floor, np.float64)
    receipt = scorer_v3.grade_arrays(
        spec,
        pred,
        sig,
        pack_dir,
        sigma_floor=sf,
        auditor_ok=saved.get("auditor_ok") is True,
        auditor_err=saved.get("auditor_error"),
    )
    strata, kept = receipt.get("strata_means"), saved.get("strata_means")
    if not (
        _same(receipt.get("total_score"), saved.get("total_score"))
        and all(
            type(saved.get(k)) is bool and bool(receipt.get(k)) == saved.get(k)
            for k in _REPRODUCED
        )
        and type(strata) is dict
        and type(kept) is dict
        and set(strata) == set(kept)
        and all(_same(strata[k], kept[k]) for k in strata)
    ):
        return _none("not_reproduced")
    detail = derive(
        spec,
        pred,
        sig,
        pack_dir,
        sigma_floor=sf,
        receipt=receipt,
        anchors=anchors,
        output_names=output_names,
        deadline=deadline,
    )
    return detail if detail is not None else _none("detail_empty")


def band_anchors(view):
    """``{"king", "margin"}`` for the stratum bands (owner GRADED-FEEDBACK-BANDS-ZERO-AND-KING: public values only), read
    from the receiver's own public king view (``intake.koth_view``, `koth_public.PoolKingView`), the object the public
    king document is built from: ``margin`` is the margin that document shows (``rebuild_noise`` value), ``king`` the
    king's total as it shows it (rounded down to the Ladder step, `koth_public.document`); ``king`` None before the door
    has a king. None when the door has no king view (no bands then: never a "no king" claim it cannot check). Read when
    the detail is derived, right after the grade."""
    from carbon.scoring import grade_feedback

    if view is None:
        return None
    registered = view.rebuild_noise
    noise = registered.get("value") if type(registered) is dict else None
    if not _finite(noise):
        noise = None
    king = view.king()
    total = king.get("total") if type(king) is dict else None
    return {
        "king": grade_feedback.floor_to_step(total, noise) if _finite(total) else None,
        "margin": noise,
    }


def public_output_names(snapshot, public_root):
    """The registered output names of the served pack's PUBLIC interface (``output.names``), or None."""
    interface = snapshot.read_json_role(
        public_root, "public", "interface", max_bytes=65536
    )
    output = interface.get("output") if type(interface) is dict else None
    names = output.get("names") if type(output) is dict else None
    return names if type(names) is list else None


def _finite(value):
    return (
        type(value) in (int, float)
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def valid(detail):
    """Whether ``detail`` is exactly what `derive` emits (a closed shape): the four `KEYS`, at least one not None;
    ``trust_failed`` None or a non-empty list of distinct `TRUST_CONDITIONS` in that order (``sigma_invalid`` only alone);
    ``weakest_stratum`` None or one of the scorer's stratum names; ``strata_bands`` None or a non-empty ``{stratum name: band}``
    (no ABOVE_ZERO beside a king band); ``weakest_outputs`` None or 1..`WEAKEST_OUTPUTS` distinct output names. No number anywhere.
    """
    if type(detail) is not dict or set(detail) != set(KEYS):
        return False
    failed, stratum = detail["trust_failed"], detail["weakest_stratum"]
    bands, outputs = detail["strata_bands"], detail["weakest_outputs"]
    if failed is None and stratum is None and bands is None and outputs is None:
        return False
    if failed is not None:
        if (
            type(failed) is not list
            or not failed
            or any(type(n) is not str or n not in TRUST_CONDITIONS for n in failed)
        ):
            return False
        if failed != sorted(set(failed), key=TRUST_CONDITIONS.index):
            return False
        if "sigma_invalid" in failed and len(failed) != 1:
            return False
    strata = _strata_names()
    if stratum is not None and (type(stratum) is not str or stratum not in strata):
        return False
    if bands is not None:
        if type(bands) is not dict or not bands:
            return False
        if any(
            type(k) is not str
            or k not in strata
            or type(v) is not str
            or v not in BANDS
            for k, v in bands.items()
        ):
            return False
        if "ABOVE_ZERO" in bands.values() and _KING_BANDS & set(bands.values()):
            return False
    if outputs is not None:
        if (
            type(outputs) is not list
            or not 1 <= len(outputs) <= WEAKEST_OUTPUTS
            or len(set(outputs)) != len(outputs)
        ):
            return False
        if any(type(n) is not str or not _OUTPUT.fullmatch(n) for n in outputs):
            return False
    return True


def _canonical(detail):
    return json.dumps(detail, sort_keys=True, separators=(",", ":"))


def ensure(ledger):
    """Create the table beside the Ladder's in the receiver's ledger file (a no-op when it exists), once per process per ledger file
    (`ledger.prepared_once`), as `gate_failure_feedback.ensure` does."""
    from carbon.challenge_validator.ledger import prepared_once

    def prepare():
        db = sqlite3.connect(
            ledger.path, isolation_level=None, timeout=LEDGER_BUSY_SECONDS
        )
        try:
            db.executescript(DDL)
        finally:
            db.close()

    prepared_once(ledger, "grade_detail_v1", prepare)


def record(ledger, submission_id, exam_key, detail):
    """Store a gate-failed grade's ``detail`` once per (submission, exam); the same detail again is a no-op, another refuses."""
    if (
        type(submission_id) is not str
        or not _SUBMISSION.fullmatch(submission_id)
        or type(exam_key) is not str
        or not _EXAM.fullmatch(exam_key)
        or not valid(detail)
    ):
        raise ValueError("grade_detail_invalid")
    ensure(ledger)
    body = _canonical(detail)
    with ledger._db() as db:
        row = db.execute(
            "SELECT detail FROM grade_detail_v1 WHERE submission_id=? AND exam_key=?",
            (submission_id, exam_key),
        ).fetchone()
        if row is None:
            db.execute(
                "INSERT INTO grade_detail_v1(submission_id, exam_key, detail) VALUES(?,?,?)",
                (submission_id, exam_key, body),
            )
        elif row[0] != body:
            raise ValueError("grade_detail_changed")


def read(ledger, submission_id, exam_key):
    """The stored detail of this submission on this exam, or None (not gate-failed on these gates, an older grade, no table yet).
    A read on a snapshot, never the ledger's write lock."""
    from carbon.challenge_validator.ledger import read_snapshot

    try:
        with read_snapshot(ledger) as db:
            row = db.execute(
                "SELECT detail FROM grade_detail_v1 WHERE submission_id=? AND exam_key=?",
                (submission_id, exam_key),
            ).fetchone()
    except sqlite3.OperationalError:
        return None  # the table is created at the first recorded grade
    if row is None:
        return None
    found = json.loads(row[0])
    return found if valid(found) else None
