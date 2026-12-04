"""AI Chip Cooling coupled solve kit LOCAL CHECK: what a miner runs to know the kit is whole and solves a coupled design.
Linux; the solve step needs Docker and the two images.

    python3 -I -B local_check.py [--repo CARBON] [--solve DESIGN_ID --out OUT --memory-gib N --u-file U.json [--rung r1|r141]
                                 [--elmer-image ID]]

CHECKS (each prints PASS or FAIL; exit 1 on any FAIL):
  C1 every vendored file has its manifest sha (with --repo: the public repo files and the installed plate tool too);
  C2 every vendored .py compiles;
  C3 the guard loads (Stage A box + the TOP RULE recomputed from the signed law) and accepts all 100 public starter designs, each
     rebuilt from its public form to the same die case;
  C4 the guard REFUSES each out-of-bounds case below with its own code (6 spots, spot density above the top, flow below and
     above the public band, total power above the box, inlet below the box), and a designs file holding one such design is refused whole;
  C5 the vendored selftests pass (bounds guard, coupled runner; with --repo also the plate tool unit tests if pytest is there);
  C6 (--solve only) ONE starter design solved coupled end to end through kit.py solve, and read prints a verdict and every output with
     its level. ESTIMATE about 4 to 5 core-hours at r1.
"""

import copy
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

KIT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(KIT_DIR))
import kit

RESULTS = []


def report(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(
        f"{'PASS' if ok else 'FAIL'} {name}" + (f": {detail}" if detail else ""),
        flush=True,
    )


def refused_with(design, code):
    return code in kit.bounds().check(design)


def c4_cases(base):
    """(name, design, expected code): each out-of-bounds case from one in-bounds starter design."""
    top = kit.bounds()._B["d_top"]
    six = copy.deepcopy(base)
    while len(six["spots"]) < 6:
        six["spots"].append(dict(six["spots"][0]))
    dense = copy.deepcopy(base)
    s = dense["spots"][0]
    s["peak_w"] = top * 1.01 * s["side_mm"] ** 2
    dense["p_total_w"] = max(
        dense["p_total_w"], sum(x["peak_w"] for x in dense["spots"]) + 1.0
    )
    out = [
        ("six_spots", six, "spots_out_of_bounds"),
        ("spot_density_above_top", dense, "spot_density_out_of_bounds"),
    ]
    for name, key, val, code in (
        ("flow_below", "flow_lpm", 0.5, "flow_out_of_bounds"),
        ("flow_above", "flow_lpm", 1.6, "flow_out_of_bounds"),
        ("p_total_above", "p_total_w", 250.0, "p_total_outside_box"),
        ("inlet_below", "inlet_c", 29.0, "inlet_outside_box"),
    ):
        d = copy.deepcopy(base)
        d[key] = val
        out.append((name, d, code))
    return out


def run_selftest(name, argv):
    p = subprocess.run(
        [sys.executable, "-I", "-B", *argv], capture_output=True, text=True, check=False
    )
    last = (p.stdout.strip().splitlines() or [""])[-1]
    m = re.search(
        r"\bPASS (\d+) of (\d+)$", last
    )  # the selftests print "<NAME> PASS n of n" (run1: a bare startswith failed)
    report(
        f"C5 {name}",
        p.returncode == 0 and bool(m) and m.group(1) == m.group(2),
        last or p.stderr.strip()[-200:],
    )


def main(argv):
    a = dict(zip(argv[1::2], argv[2::2]))
    if len(argv[1:]) % 2 or set(a) - {
        "--repo",
        "--solve",
        "--out",
        "--memory-gib",
        "--u-file",
        "--rung",
        "--elmer-image",
    }:
        print(__doc__)
        return 2
    repo = a.get("--repo")
    bad = kit.verify(repo, need_plate=repo is not None)
    report("C1 manifest", not bad, ", ".join(bad))
    if bad:
        print("LOCAL CHECK FAIL (fix C1 first)")
        return 1
    errs = []
    for p in sorted(kit.VENDOR.rglob("*.py")) + [
        KIT_DIR / "kit.py",
        KIT_DIR / "starter.py",
        Path(__file__),
    ]:
        try:
            compile(p.read_bytes(), str(p), "exec")
        except SyntaxError as e:
            errs.append(f"{p.name}: {e}")
    report("C2 compile", not errs, "; ".join(errs))

    starter = json.loads((KIT_DIR / "starter_designs.json").read_text())["designs"]
    pubs, fails = [], []
    for row in starter:
        try:
            pubs.append(kit.public_from_starter(row))
        except SystemExit as e:
            fails.append(str(e))
    report(
        "C3 starter designs inside the bounds",
        bool(starter) and len(pubs) == len(starter) and not fails,
        f"{len(pubs)} of {len(starter)}" + (f"; {fails[0]}" if fails else ""),
    )

    base = pubs[0] if pubs else None
    if base is not None:
        for name, d, code in c4_cases(base):
            report(
                f"C4 refuses {name}",
                refused_with(d, code),
                ",".join(kit.bounds().check(d)),
            )
        try:
            kit.plan([("ok", base), ("out", c4_cases(base)[0][1])])
            report("C4 a file with one out-of-bounds design is refused whole", False)
        except SystemExit as e:
            report(
                "C4 a file with one out-of-bounds design is refused whole",
                "spots_out_of_bounds" in str(e),
                str(e)[:120],
            )

    v = kit.VENDOR
    run_selftest("bounds guard", [str(v / "bounds" / "public_bounds_selftest.py")])
    run_selftest(
        "coupled runner", [str(v / "coupled" / "coupled_selftest.py"), str(v / "c8b")]
    )
    if repo is not None:
        if importlib.util.find_spec("pytest") is None:
            print("SKIP C5 plate tool unit tests (pytest not installed)")
        else:
            p = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    "-m",
                    "pytest",
                    "-q",
                    "-p",
                    "no:cacheprovider",
                    str(v / "plate" / "test_multichannel.py"),
                ],
                capture_output=True,
                text=True,
                cwd=repo,
                check=False,
            )
            report(
                "C5 plate tool unit tests",
                p.returncode == 0,
                (p.stdout.strip().splitlines() or [""])[-1],
            )

    if "--solve" in a:
        if (
            repo is None
            or "--out" not in a
            or "--memory-gib" not in a
            or "--u-file" not in a
        ):
            print(__doc__)
            return 2
        pick = [r for r in starter if r["design"] == a["--solve"]]
        if len(pick) != 1:
            report("C6 solve", False, f"{a['--solve']} is not a starter design id")
        else:
            out = Path(a["--out"])
            out.mkdir(parents=True, exist_ok=False)
            one = out / "one_design.json"
            one.write_text(json.dumps({"designs": pick}) + "\n")
            extra = [
                x for k in ("--rung", "--elmer-image") if k in a for x in (k, a[k])
            ]
            kit.solve(
                str(one),
                [
                    "--repo",
                    repo,
                    "--out",
                    str(out / "kit"),
                    "--memory-gib",
                    a["--memory-gib"],
                    "--u-file",
                    a["--u-file"],
                    "--lanes",
                    "1",
                    *extra,
                ],
            )
            rows = json.loads((out / "kit" / "results.json").read_text())["rows"]
            r = rows[0] if rows else {}
            levels = {v["level"]["plate_rung"] for v in r.get("outputs", {}).values()}
            report(
                "C6 solve",
                r.get("verdict") in ("CONVERGED", "NOT_CONVERGED")
                and r.get("outputs")
                and levels == {a.get("--rung", "r1")},
                f"{r.get('design')} {r.get('verdict')} outputs {len(r.get('outputs', {}))} levels {sorted(levels)}",
            )
    ok = all(RESULTS)
    print(f"LOCAL CHECK {'PASS' if ok else 'FAIL'} {sum(RESULTS)} of {len(RESULTS)}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
