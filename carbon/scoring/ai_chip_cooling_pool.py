"""AI Chip Cooling 1.0 and 1.1: a pool-only exam of a family registered by data (DEVELOPMENT only).

The model answers end_of_burst_c, peak_top_c and margin_to_95_c from 50 named inputs (the schedule, up to six heat-spot
slots, an unused slot all 0.0, and the coupling inputs). The two gates read one answer: the highest die
temperature is never below the temperature at the end of the burst (within a rounding allowance, D19 G5), and neither
is below the coolant inlet temperature (exact).
Everything else is the facts file this module pins by path and sha256 (`data_family_pool`); no value of any hidden set.
"""

from __future__ import annotations

from carbon.scoring import data_family_pool, family_pool

FACTS = {
    "path": "kits/ai_chip_cooling/facts.json",
    "sha256": "0c7111aeaea0aa4f55a3c2fb69825bb67be05a76ee439b07a1f6a2f23aff6f05",
}
#: AI Chip Cooling 1.1 (relaunch, trainer v5): the same physics and gates, its own facts (version 1.1).
FACTS_1_1 = {
    "path": "kits/ai_chip_cooling/facts_1_1.json",
    "sha256": "fc70d255ac3f908cb0b9aa706b9675b31a262a6696470568ee146107ca449b57",
}


#: D19 G5 (Lead; model-eval VALUES row, 3 Dec 2026): a ROUNDING allowance on the peak rule only. Public truths have a
#: peak equal to the end of the burst, so the peak passes when its rise above the coolant is at least (1 - a) x the
#: end of burst's rise (scale-free). die_not_below_coolant stays exact.
ROUNDING_ALLOWANCE = 1e-3


def _gates(inputs, answer):
    failed = []
    inlet = inputs["inlet_c"]
    peak_rise = answer["peak_top_c"] - inlet
    end_rise = answer["end_of_burst_c"] - inlet
    if not peak_rise >= end_rise - ROUNDING_ALLOWANCE * abs(end_rise):
        failed.append("peak_not_below_end_of_burst")
    if not min(answer["end_of_burst_c"], answer["peak_top_c"]) >= inputs["inlet_c"]:
        failed.append("die_not_below_coolant")
    return tuple(failed)


EXAM = data_family_pool.exam(FACTS, own_file="ai_chip_cooling_pool.py", gates=_gates)
EXAM_1_1 = data_family_pool.exam(
    FACTS_1_1, own_file="ai_chip_cooling_pool.py", gates=_gates
)
GRADER = family_pool.Grader(EXAM, EXAM_1_1)
CHALLENGE, VERSION, KIND = GRADER.CHALLENGE, GRADER.VERSION, GRADER.KIND
VERSIONS, POOL_VERSIONS, FILES = GRADER.VERSIONS, GRADER.POOL_VERSIONS, GRADER.FILES
POOL_GRADED = GRADER.POOL_GRADED
batch, sealed_bank = GRADER.batch, GRADER.sealed_bank
private_roles = GRADER.private_roles
adapter_for_bank, write_sealed_pack = GRADER.adapter_for_bank, GRADER.write_sealed_pack
register_pool = GRADER.register_pool
