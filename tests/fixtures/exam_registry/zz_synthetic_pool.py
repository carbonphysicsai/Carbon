"""A synthetic pool-only exam of a family no code names: kit and grader from facts alone (`carbon.scoring.family_pool`).

Two inputs, two outputs (a sum and a difference), one derived product. Synthetic and public: no science, no sealed material,
no value of any exam. Imported as ``carbon.zz_synthetic_pool`` only by tests that add this directory to the package's path.
"""

from __future__ import annotations

from carbon.scoring import family_pool


def _derive(inputs, answer):
    return {**answer, "product": inputs["a"] * answer["total"]}


def _gates(_inputs, answer):
    return () if answer["total"] >= 0 else ("total_not_negative",)


EXAM = family_pool.Exam(
    challenge="zz-synthetic",
    version="0.1",
    kind="zzsynthetic",
    evaluation="zz-synthetic-pool-sealed-v1",
    case_id="zz-sealed-pool-set",
    files=(
        "../../tests/fixtures/exam_registry/zz_synthetic_pool.py",
        *family_pool.FILES,
    ),
    input_names=("a", "b", "speed"),
    design_names=("a", "b"),
    outputs=("total", "gap"),
    output={"quantity": "zz[total, gap]", "unit": "1"},
    # C4 finding 2: a whole dual-score pack body (`dual_score.register_pack`), written out (the import rule)
    applied={
        "schema": "carbon.scoring.dual-benchmark-pack.v4",
        "scope": "SYNTHETIC_DEVELOPMENT",
        "challenge": "zz-synthetic",
        "legs": {
            leg: {
                "components": [
                    {
                        "metric": metric,
                        "unit": "1",
                        "transform": "unit_benefit",
                        "scale": None,
                        "weight": 1.0,
                    }
                ],
                "minimum": None,
            }
            for leg, metric in (
                ("A", "robust_fidelity_benefit"),
                ("D", "verified_value_benefit"),
            )
        },
        "value_weight": 0.5,
        "combination": "weighted_arithmetic_mean",
        "decision_policy": {
            "VERIFIED_FEASIBLE": {"eligible": True, "maximum_D": 1.0},
            "MISSED_OPPORTUNITY": {"eligible": False, "maximum_D": 0.0},
            "NONE_FEASIBLE": {"eligible": False, "maximum_D": 0.0},
        },
    },
    derive=_derive,
    gate_names=("total_not_negative",),
    gates=_gates,
)
GRADER = family_pool.Grader(EXAM)
CHALLENGE, VERSION, KIND = GRADER.CHALLENGE, GRADER.VERSION, GRADER.KIND
VERSIONS, POOL_VERSIONS, FILES = GRADER.VERSIONS, GRADER.POOL_VERSIONS, GRADER.FILES
POOL_GRADED = GRADER.POOL_GRADED
batch, sealed_bank, private_roles = (
    GRADER.batch,
    GRADER.sealed_bank,
    GRADER.private_roles,
)
adapter_for_bank, write_sealed_pack = GRADER.adapter_for_bank, GRADER.write_sealed_pack
register_pool = GRADER.register_pool
