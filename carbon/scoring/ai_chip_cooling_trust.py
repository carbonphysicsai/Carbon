"""AI Chip Cooling 1.0's trust derive (owner TRUST-REQUIRED-FLOOR0-3EXAMS): the pinned module its build ``trust`` block
names. One trust output per scored output (end_of_burst_c, peak_top_c, and margin_to_95_c where it is scored), in the
model's own output order, so the derive is the identity on the three outputs. ``OUTPUTS`` is a literal: the grade's trust
read takes the column order from these bytes without importing them (`pool_trust.derive_outputs`). This module is staged
alone into the trust build container, so it imports nothing (`exam_build.TRUST_IMPORTS`).
"""

OUTPUTS = ("end_of_burst_c", "peak_top_c", "margin_to_95_c")


def derive(rows, inputs):
    """``(n, 3)``: the model's own three outputs, unchanged."""
    return rows[:, :3]
