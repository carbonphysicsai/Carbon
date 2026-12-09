"""Check a Motor 1.11 model against the physics laws on points you choose, on your own machine.

    python check_physics_laws.py KIT_FOLDER [--points POINTS.npz] [--n 200] [--seed 0]
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from carbon.challenge_kit import (  # noqa: F401
    local_scorer,
    version_registry,
)
from carbon.motor import domain, motor111_inputs
from carbon.scoring import motor111_pool

CURRENT = motor111_inputs.INPUTS.index("current_density_a_mm2")
ANGLE = motor111_inputs.INPUTS.index("current_angle_deg")
SPANS = {
    i: motor111_pool.INPUT_BOUNDS[motor111_inputs.INPUTS[i]][1]
    - motor111_pool.INPUT_BOUNDS[motor111_inputs.INPUTS[i]][0]
    for i in (CURRENT, ANGLE)
}
STEPS = (0.005, 0.015)


def draw_points(count: int, rng: np.random.Generator) -> np.ndarray:
    points = []
    while len(points) < count:
        row = [
            float(rng.uniform(*motor111_pool.INPUT_BOUNDS[name]))
            for name in motor111_inputs.INPUTS
        ]
        row[CURRENT] = float(rng.uniform(1.0, 16.0))
        row[ANGLE] = float(rng.uniform(1.0, 46.0))
        case8 = dict(zip(domain.INPUTS, row[:8], strict=True))
        case8["current_density_a_mm2"] = domain.NOMINAL["current_density_a_mm2"]
        case8["current_angle_deg"] = domain.NOMINAL["current_angle_deg"]
        if domain.validity(case8):
            continue
        points.append(row)
    return np.array(points, dtype=np.float64)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("kit")
    parser.add_argument("--points")
    parser.add_argument("--n", type=int, default=200)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    rng = np.random.default_rng(args.seed)
    if args.points:
        with np.load(args.points, allow_pickle=False) as data:
            base = np.asarray(data["inputs"], dtype=np.float64)
    else:
        base = draw_points(args.n, rng)
    if base.ndim != 2 or base.shape[1] != len(motor111_inputs.INPUTS):
        raise SystemExit("the points must be rows of the 20 inputs")

    rows = [base]
    for index in (CURRENT, ANGLE):
        step = rng.uniform(*STEPS, size=len(base)) * SPANS[index]
        for sign in (1.0, -1.0):
            moved = base.copy()
            moved[:, index] += sign * step
            rows.append(moved)

    kit = Path(args.kit)
    files = {
        "sha256:" + path.stem: path.read_bytes()
        for path in (kit / "submission").glob("*.json")
        if path.name != "manifest.json"
    }
    result = local_scorer.build_and_predict(
        (kit / "recipe.json").read_bytes(),
        (kit / "submission" / "manifest.json").read_bytes(),
        files,
        np.concatenate(rows),
    )
    if result["admission"].get("state") != "ADMITTED":
        raise SystemExit(f"the recipe was not admitted: {result['admission']}")
    predictions = np.asarray(result["predictions"], dtype=np.float64)
    if not np.all(np.isfinite(predictions[:, :248])):
        raise SystemExit("FAIL: non-finite prediction")
    mean = predictions[:, :60].mean(axis=1).reshape(5, len(base))
    base_mean = mean[0]
    ok = bool(np.all(base_mean > 0))
    print(f"mean torque positive: {'PASS' if ok else 'FAIL'}")
    if not ok:
        return 1
    for number, (index, sign, text) in enumerate(
        (
            (CURRENT, 1.0, "rises with current density"),
            (ANGLE, -1.0, "falls with current angle"),
        )
    ):
        plus, minus = rows[1 + 2 * number], rows[2 + 2 * number]
        change = (mean[1 + 2 * number] - mean[2 + 2 * number]) / base_mean
        moved = (plus[:, index] - minus[:, index]) / base[:, index]
        slope = float(np.mean(change / moved))
        passed = slope * sign > 0
        ok = ok and passed
        print(f"mean torque {text}: {'PASS' if passed else 'FAIL'} ({slope:+.4f})")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
