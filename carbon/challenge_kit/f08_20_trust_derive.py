"""Ribbed Bracket 2.0's trust derive (owner TRUST-REQUIRED-FLOOR0-3EXAMS; door-code 10793): the pinned module its exam
row's build ``trust`` block names.

RB 2.0's scored outputs ARE its 22 native graded columns (`f08_v2_train.GRADED_OUTPUTS`, owner RB20-COLS), so the
derive is the identity on them: one trust output per scored output, in the same order. ``OUTPUTS`` is a literal (the
grade's trust read takes the trust column order from these bytes without importing them, `pool_trust.derive_outputs`);
a test holds it equal to `f08_v2_train.GRADED_OUTPUTS`. This module is staged alone into the trust build container, so
it imports nothing (`exam_build.TRUST_IMPORTS`).
"""

OUTPUTS = (
    "worst_dynamic_mm_per_n",
    "static_tip_mm_per_n",
    "static_fillet_stress_mpa_per_n",
    "dynamic_fillet_stress_mpa_per_n",
    "first_mode_hz",
    "worst_dynamic_base_mm_per_g",
    "dynamic_fillet_stress_base_mpa_per_g",
    "modes_hz_1",
    "modes_hz_2",
    "modes_hz_3",
    "modes_hz_4",
    "modes_hz_5",
    "modes_hz_6",
    "modes_hz_7",
    "modes_hz_8",
    "modes_hz_9",
    "modes_hz_10",
    "patch_dynamic_frequency_hz",
    "patch_dynamic_max_principal_at_vm_frequency",
    "patch_static_max_principal",
    "tip_static_displacement_mm_per_n_0",
    "tip_static_displacement_mm_per_n_1",
)


def derive(rows, inputs):
    """``(n, 22)``: the native graded columns, unchanged (RB 2.0 derives no scored output from them)."""
    return rows[:, :22]
