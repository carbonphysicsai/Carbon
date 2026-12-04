"""AI Chip Cooling coupled solve kit STARTER: a small baseline a miner can run, read and replace. Stdlib only. It is NOT a good model and it is
NOT the submission format (the door's local scorer row form is separate); it shows the loop: solve designs with the kit, train on
the rows, predict new public designs.

    python3 -I -B starter.py fit RESULTS.json [RESULTS.json ...] MODEL.json     (rows = kit.py read output, CONVERGED rows only)
    python3 -I -B starter.py predict MODEL.json DESIGNS.json PRED.json         (DESIGNS = the kit.py designs form; guard first)

MODEL: per output, ridge least squares on FEATURES of the public design (below), fitted on rows of ONE level only (the level is kept in
the model and printed: a model fitted on r1 rows predicts r1 values, not r141 values).
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit

RIDGE = 1e-6  # a tiny ridge so a constant feature over a small set stays solvable; the miner tunes or replaces this
FEATURES = (
    "one",
    "p_total_w",
    "inlet_c",
    "flow_lpm",
    "inv_flow",
    "spot_w",
    "max_density",
    "n_spots",
    "on_time_s",
    "pulses",
)


def features(d):
    spots = d["spots"]
    return [
        1.0,
        float(d["p_total_w"]),
        float(d["inlet_c"]),
        float(d["flow_lpm"]),
        1.0 / float(d["flow_lpm"]),
        sum(s["peak_w"] for s in spots),
        max(s["peak_w"] / s["side_mm"] ** 2 for s in spots),
        float(len(spots)),
        float(d["on_time_s"]),
        float(d["pulses"]),
    ]


def solve_linear(a, b):
    """Gaussian elimination with partial pivoting; a is n x n."""
    n = len(a)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(m[r][c]))
        if abs(m[p][c]) < 1e-300:
            raise SystemExit("refused: singular normal equations")
        m[c], m[p] = m[p], m[c]
        for r in range(n):
            if r != c:
                f = m[r][c] / m[c][c]
                m[r] = [x - f * y for x, y in zip(m[r], m[c])]
    return [m[i][n] / m[i][i] for i in range(n)]


def fit_rows(rows):
    """{"level", "features", "outputs": {name: {"coef", "mean", "scale"}}} from kit results rows (CONVERGED, one level, finite values)."""
    use = [r for r in rows if r.get("verdict") == "CONVERGED"]
    levels = {v["level"]["plate_rung"] for r in use for v in r["outputs"].values()}
    if len(levels) != 1:
        raise SystemExit(
            f"refused: fit one level at a time, rows hold {sorted(levels)}"
        )
    names = sorted(
        {
            k
            for r in use
            for k, v in r["outputs"].items()
            if isinstance(v["value"], (int, float)) and not isinstance(v["value"], bool)
        }
    )
    x_all = [features(r["inputs"]) for r in use]
    k = len(FEATURES)
    mean = [sum(x[j] for x in x_all) / len(x_all) for j in range(k)]
    scale = [max(abs(x[j] - mean[j]) for x in x_all) or 1.0 for j in range(k)]
    mean[0], scale[0] = 0.0, 1.0
    model = {
        "level": levels.pop(),
        "features": list(FEATURES),
        "mean": mean,
        "scale": scale,
        "outputs": {},
    }
    for name in names:
        pairs = [
            (
                [(x[j] - mean[j]) / scale[j] for j in range(k)],
                r["outputs"][name]["value"],
            )
            for x, r in zip(x_all, use)
            if name in r["outputs"]
            and isinstance(r["outputs"][name]["value"], (int, float))
        ]
        if len(pairs) < k:
            continue
        ata = [
            [
                sum(z[i] * z[j] for z, _ in pairs) + (RIDGE if i == j else 0.0)
                for j in range(k)
            ]
            for i in range(k)
        ]
        atb = [sum(z[i] * y for z, y in pairs) for i in range(k)]
        model["outputs"][name] = {"coef": solve_linear(ata, atb), "n_rows": len(pairs)}
    return model


def predict(model, d):
    x = features(d)
    z = [(x[j] - model["mean"][j]) / model["scale"][j] for j in range(len(x))]
    return {
        name: {
            "value": sum(c * v for c, v in zip(m["coef"], z)),
            "level": model["level"],
        }
        for name, m in sorted(model["outputs"].items())
    }


def main(argv):
    if len(argv) >= 4 and argv[1] == "fit":
        rows = [r for p in argv[2:-1] for r in json.loads(Path(p).read_text())["rows"]]
        model = fit_rows(rows)
        Path(argv[-1]).write_text(json.dumps(model, sort_keys=True, indent=1) + "\n")
        print(
            f"STARTER FIT level {model['level']} outputs {sorted(model['outputs'])} rows {len(rows)}"
        )
        return 0
    if len(argv) == 5 and argv[1] == "predict":
        model = json.loads(Path(argv[2]).read_text())
        designs = kit.read_designs(argv[3])
        kit.plan(
            designs
        )  # the guard: a design outside the public bounds is refused, never predicted
        pred = {
            "level": model["level"],
            "rows": [
                {"design": did, "outputs": predict(model, d)} for did, d in designs
            ],
        }
        Path(argv[4]).write_text(json.dumps(pred, sort_keys=True, indent=1) + "\n")
        print(f"STARTER PREDICT {len(designs)} designs at level {model['level']}")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
