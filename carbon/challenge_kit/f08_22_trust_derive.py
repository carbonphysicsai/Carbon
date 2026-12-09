"""Ribbed Bracket 2.2's trust derive: 24 graded outputs including virtual strain gauges G1 and G2.

This module is staged alone into the trust build container, so it imports ONLY from ``exam_build.TRUST_IMPORTS``.
``OUTPUTS`` is a literal tuple matching ``kits/f08_ribbed_bracket_2_2/columns24.json`` in exact order.
"""

from __future__ import annotations

WIDTH = 24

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
    "gauge1_root_plate_exx_per_n",
    "gauge2_rib_top_exx_per_n",
)


def derive(rows, inputs):
    """``(n, 24)``: the 24 native graded columns, unchanged."""
    del inputs
    return rows[:, :WIDTH]
