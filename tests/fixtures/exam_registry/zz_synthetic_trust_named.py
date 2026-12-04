"""A synthetic exam's trust derive that names its one trust output (pool trust collection by data). Synthetic, public,
no science."""

from __future__ import annotations

OUTPUTS = ("f_hz",)


def derive(rows, inputs):
    return rows[:, :1]
