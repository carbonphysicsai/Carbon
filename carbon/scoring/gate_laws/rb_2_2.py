"""RB 2.2's multi-row law set on the load map (extending RB 2.0/2.1 to 24 outputs with G1/G2 virtual strain gauges).

Each design is a geometry plus a load map. Per base (geometry with its map A) the gate asks the same geometry under a
second map B and under C = lam A + (1 - lam) B, lam drawn uniform in the posted range:
- L1 tip & gauge superposition (exact): tip(C) = lam tip(A) + (1 - lam) tip(B), including
  ``gauge1_root_plate_exx_per_n`` and ``gauge2_rib_top_exx_per_n``.
- L2 triangle bounds (``l2_seminorm_triangle``): recorded in REPORT_ONLY (never fails a grade).
- L3 load independence (exact): the map-free outputs (``first_mode_hz``, ``worst_dynamic_base_mm_per_g``,
  ``dynamic_fillet_stress_base_mpa_per_g``, ``modes_hz_1..10``) are equal across A, B and C.
"""

from __future__ import annotations

from collections.abc import Mapping

from . import rb_2_0

CHALLENGE = "f08-ribbed-bracket"
VERSION = "2.2"

RbFacts = rb_2_0.RbFacts

#: L1 superposition outputs (3 static tip components + 2 virtual axial strain gauges).
TIP_OUTPUTS = (
    "static_tip_mm_per_n",
    "tip_static_displacement_mm_per_n_0",
    "tip_static_displacement_mm_per_n_1",
    "gauge1_root_plate_exx_per_n",
    "gauge2_rib_top_exx_per_n",
)

#: L2 symmetric seminorm outputs (report-only).
SEMINORM_OUTPUTS = (
    "static_fillet_stress_mpa_per_n",
    "dynamic_fillet_stress_mpa_per_n",
    "patch_dynamic_max_principal_at_vm_frequency",
    "patch_static_max_principal",
)

#: L3 map-free outputs (modal frequencies and base-excitation responses).
MAP_FREE_OUTPUTS = (
    "first_mode_hz",
    "worst_dynamic_base_mm_per_g",
    "dynamic_fillet_stress_base_mpa_per_g",
    *(f"modes_hz_{i}" for i in range(1, 11)),
)

GATE_IDS = rb_2_0.GATE_IDS
TOLERANCES = dict(rb_2_0.TOLERANCES)
REPORT_ONLY = frozenset({"l2_seminorm_triangle"})
REPORT_ONLY_BY_VERSION = {VERSION: REPORT_ONLY}


def gates(facts: RbFacts, tols: Mapping):
    """``(built gates, {gate id: refusal code})``; delegates to ``rb_2_0.gates``."""
    return rb_2_0.gates(facts, tols)
