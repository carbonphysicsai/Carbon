"""Every registered gate threshold is a finite number above 0 (model-eval, 29 Nov 2026, for every exam before a re-pin):
an infinite or NaN threshold passes every answer, and 0 passes none. A value still unset stays HUMAN_INPUT.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

CONSTANTS = (
    Path(__file__).resolve().parents[2]
    / "scripts/validator_host_classes/pool_constants.json"
)


def _thresholds(node, path=()):
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "gate_threshold":
                yield path, value
            else:
                yield from _thresholds(value, (*path, key))
    elif isinstance(node, list):
        for number, value in enumerate(node):
            yield from _thresholds(value, (*path, number))


def _usable(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def _refused(threshold):
    """The outputs of one registered threshold (one number, or one per output) that are not usable."""
    values = threshold if isinstance(threshold, dict) else {"all": threshold}
    return sorted(
        name
        for name, value in values.items()
        if value != "HUMAN_INPUT" and not _usable(value)
    )


def test_every_registered_gate_threshold_is_finite_and_above_zero():
    found = list(_thresholds(json.loads(CONSTANTS.read_text(encoding="utf-8"))))
    assert found
    assert {
        "/".join(map(str, path)): _refused(threshold)
        for path, threshold in found
        if threshold == {} or _refused(threshold)
    } == {}


def test_the_guard_catches_each_unusable_value():
    for bad in (float("inf"), float("nan"), 0, 0.0, -1.0, None, True, "1.0"):
        assert _refused({"an_output": bad}) == ["an_output"], bad
        assert _refused(bad) == ["all"], bad
    assert _refused({"an_output": 1e-9, "unset": "HUMAN_INPUT"}) == []
