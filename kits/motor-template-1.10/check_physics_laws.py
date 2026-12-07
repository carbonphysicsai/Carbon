"""Check a Motor 1.10 model against the three physics laws on points you choose, on your own machine.

    python check_physics_laws.py KIT_FOLDER [--points POINTS.npz] [--n 400] [--seed 0]

KIT_FOLDER holds recipe.json and submission/ (the starter kit folder, or your own with the same layout). The script
builds and trains your recipe on the public training rows with Carbon's local scorer, predicts at your points, and
reports the three laws:

1. mean torque is positive at every base point (current flows at every base point);
2. averaged over the base points, mean torque rises when current density rises a little;
3. averaged over the base points, mean torque falls when current angle rises a little.

POINTS.npz, if you give it, holds "inputs": one row per base point, the 20 inputs in the interface's order, with current
density between 1 and 13 and current angle between 0.9 and 59.1. Otherwise the script draws its own inside the public
input ranges. The exam draws its own points, which you do not see: a pass here is not a promise about the exam.
"""

import argparse
from pathlib import Path

import numpy as np

from carbon.challenge_kit import (  # noqa: F401  (registers the served versions)
    local_scorer,
    version_registry,
)
from carbon.motor import domain, motor19_inputs
from carbon.scoring import motor_physics

CURRENT = domain.INPUTS.index("current_density_a_mm2")
ANGLE = domain.INPUTS.index("current_angle_deg")
SPANS = {
    i: domain.INPUT_BOUNDS[domain.INPUTS[i]][1]
    - domain.INPUT_BOUNDS[domain.INPUTS[i]][0]
    for i in (CURRENT, ANGLE)
}
STEPS = (
    0.005,
    0.015,
)  # each base point moves by this share of the input's range, drawn per point


def draw_points(count, rng):
    """Base points inside the public ranges, geometries Carbon's validity rule accepts."""
    points = []
    while len(points) < count:
        old = [float(rng.uniform(*domain.INPUT_BOUNDS[name])) for name in domain.INPUTS]
        old[CURRENT] = float(rng.uniform(1.0, 13.0))
        old[ANGLE] = float(rng.uniform(0.9, 59.1))
        if not motor_physics.valid_geometry(old):
            continue
        material = [
            float(rng.uniform(*motor19_inputs.KIT_BOX[name]))
            for name in ("br_t", "mur_m")
        ]
        points.append(old + material + [1.0] * 8 + [8.0, 24.0])
    return np.array(points, dtype=np.float64)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("kit")
    parser.add_argument("--points")
    parser.add_argument("--n", type=int, default=400)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    rng = np.random.default_rng(args.seed)
    if args.points:
        with np.load(args.points, allow_pickle=False) as data:
            base = np.asarray(data["inputs"], dtype=np.float64)
    else:
        base = draw_points(args.n, rng)
    if base.ndim != 2 or base.shape[1] != len(motor19_inputs.all_names(domain.INPUTS)):
        raise SystemExit("the points must be rows of the 20 inputs")
    if not (
        np.all((base[:, CURRENT] >= 1.0) & (base[:, CURRENT] <= 13.0))
        and np.all((base[:, ANGLE] >= 0.9) & (base[:, ANGLE] <= 59.1))
    ):
        raise SystemExit(
            "current density must be between 1 and 13 and current angle between 0.9 and 59.1 at every base point"
        )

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
    if not np.all(np.isfinite(predictions[:, :60])):
        raise SystemExit("FAIL: a predicted torque value is not a finite number")
    mean = predictions[:, :60].mean(axis=1).reshape(5, len(base))
    base_mean = mean[0]

    ok = bool(np.all(base_mean > 0))
    print(
        f"mean torque positive at every base point: {'PASS' if ok else 'FAIL'} ({int(np.sum(base_mean <= 0))} of {len(base)} not positive)"
    )
    if not ok:
        raise SystemExit(1)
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
        print(
            f"mean torque {text}: {'PASS' if passed else 'FAIL'} (average relative slope {slope:+.4f})"
        )
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
