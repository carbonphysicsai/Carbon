"""Motor 1.9's public practice measurement on its practice bank (the 194 public TRAIN rows, `motor19_dev_grid.bank`).

model-eval ruling 27 Nov 2026 (answer to registry-a 11610, option (b) with two changes): each 1.9 SCORED output, one
scalar per case, is scored as ``abs(prediction - reference) / s`` with ``s`` that output's population standard deviation
over the public TRAIN rows, the same rule Motor's 1.x practice applies to its torque mean and ripple
(`exam.scales_from_train`). No U is used in practice (Motor's U lives only in the sealed pack).

- scored: ``mean_torque_nm``, ``ripple_pk_pk_nm``, ``back_emf_open_circuit``, ``ke_ll_loaded`` (the RMS of the
  line-line k_e waveform, as the 1.9 trust derive's ``rms`` scalar), ``magnet_b5_t``, ``winding_temp_c`` and
  ``magnet_temp_c``; ``limit_crossing_j`` only when TRAIN varies it;
- ``magnet_min_b_t`` is not scored (withdrawn as a scored output, 10049);
- ``iron_loss_w_per_m`` is REPORT ONLY (its error is shown beside, never in the aggregate);
- a scale of 0 refuses (`PracticeRefused`); it never divides by zero.

The summary has the keys of Motor's 1.x practice summary: ``score`` the mean scored error (Motor's registered
aggregation), ``worst`` beside it, ``components`` the mean error per scored output.
The labels are public: a score on these rows is an in-sample plumbing and interface check, never a predictor of the
hidden grade. Public code only: no sealed module, no hidden value.
"""

from __future__ import annotations

import math

from . import back_emf, row19

#: The scored outputs before the optional ``limit_crossing_j``, in report order.
SCORED = (
    "mean_torque_nm",
    "ripple_pk_pk_nm",
    "back_emf_open_circuit",
    "ke_ll_loaded",
    "magnet_b5_t",
    "winding_temp_c",
    "magnet_temp_c",
)
LIMIT_J = "limit_crossing_j"
REPORT_ONLY = ("iron_loss_w_per_m",)
#: What 1.9 practice says about gates: none runs here (the exam's gate laws run only in the official grade).
GATES_NOT_EVALUATED = "NOT_EVALUATED: no gate runs in Motor 1.9 practice"


class PracticeRefused(ValueError):
    """The practice measurement cannot be computed on this material (Carbon's, never the candidate's)."""


def scalars(row):
    """``{output: one float}`` of one 246-wide 1.9 row, or `PracticeRefused` for any other row."""
    parts = row19.split(row)
    if parts is None:
        raise PracticeRefused("motor19_practice_row_not_1p9")
    torque = parts["torque_nm"]
    a = parts["phase_flux_linkage_wb_A"]
    b = parts["phase_flux_linkage_wb_B"]
    ke = back_emf.derivative([x - y for x, y in zip(a, b, strict=True)])
    emf = math.sqrt(sum(v * v for v in ke) / len(ke))
    out = {
        "mean_torque_nm": sum(torque) / len(torque),
        "ripple_pk_pk_nm": max(torque) - min(torque),
        "back_emf_open_circuit": emf,
        "ke_ll_loaded": emf,
    }
    for name in row19.SCALARS:
        out[name] = parts[name]
    return out


def _pstdev(values):
    mean = sum(values) / len(values)
    return math.sqrt(sum((v - mean) ** 2 for v in values) / len(values))


def scales(train_rows):
    """``{output: s}`` over the public TRAIN rows: every scored and report-only output, ``limit_crossing_j`` only when
    TRAIN varies it. Fewer than two rows, or a scored scale of 0, refuses."""
    derived = [scalars(row) for row in train_rows]
    if len(derived) < 2:
        raise PracticeRefused("motor19_practice_train_too_small")
    found = {}
    for name in (*SCORED, LIMIT_J, *REPORT_ONLY):
        s = _pstdev([d[name] for d in derived])
        if name == LIMIT_J and s == 0.0:
            continue  # TRAIN does not vary it: not scored (model-eval)
        if not (math.isfinite(s) and s > 0.0):
            raise PracticeRefused(f"motor19_practice_scale_zero:{name}")
        found[name] = s
    return found


def summary(predictions, references, train_rows):
    """The practice summary ``{cases, n_scored, aggregate_error, components, report_only}`` of the predictions against
    the references (both lists of 246-wide rows, case by case) on the TRAIN scales."""
    if len(predictions) != len(references) or not references:
        raise PracticeRefused("motor19_practice_rows_differ")
    s = scales(train_rows)
    scored = [name for name in (*SCORED, LIMIT_J) if name in s]
    errors, report = [], {name: [] for name in REPORT_ONLY}
    for prediction, reference in zip(predictions, references, strict=True):
        p, r = scalars(prediction), scalars(reference)
        errors.extend(abs(p[name] - r[name]) / s[name] for name in scored)
        for name in REPORT_ONLY:
            report[name].append(abs(p[name] - r[name]) / s[name])
    n = len(references)
    per_output = {
        name: sum(errors[i] for i in range(k, len(errors), len(scored))) / n
        for k, name in enumerate(scored)
    }
    # the keys of Motor's 1.x practice summary (`exam.aggregate`), so the feedback path reads it unchanged. No gate runs
    # in 1.9 practice, so the gate fields are None and `gates` says so: never an eligible or a no-failure reading
    # (miner-x 11657); `practice_dual.reconcile_eligibility` keeps a non-bool verdict as it is.
    return {
        "n_cases": n,
        "n_scored": n,
        "n_gate_failed": None,
        "n_reference_invalid": 0,
        "n_failed_infra": 0,
        "eligible": None,
        "gates": GATES_NOT_EVALUATED,
        "score": sum(errors) / len(errors),
        "worst": max(errors),
        "components": per_output,
        "important_score": None,
        "n_important": 0,
        "important_mean_bias_nm": None,
        "gate_failures": None,
        "scored_outputs": scored,
        "report_only": {
            name: {"mean": sum(v) / len(v), "worst": max(v)}
            for name, v in report.items()
        },
    }
