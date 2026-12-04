"""Carbon AI Chip Cooling coupled solve kit (public).

The kit solves a COUPLED design (die transient + cooling-plate steady, 3 die passes with the plate cooling map handed back) with
the same solver code as Carbon's reference method, inside the PUBLIC bounds only. Every design passes the public-bounds guard
before any file is written; a design outside the bounds (for example more than 3 spots, a spot density above the top, or a flow
outside 0.625 to 1.5 L/min) is REFUSED with typed codes. Stdlib only; solves need Linux + Docker (Elmer and OpenFOAM images).

    python3 -I -B kit.py verify [--repo CARBON]              every vendored file (and, with --repo, the public repo files) by sha
    python3 -I -B kit.py check DESIGNS.json                   the bounds guard on every design; prints OK or the refusal codes
    python3 -I -B kit.py install-plate --repo CARBON          puts the plate tool (multichannel REV 3) into CARBON/carbon/cold_plate
    python3 -I -B kit.py solve DESIGNS.json --repo CARBON --out OUT --memory-gib N --u-file U.json [--lanes 4] [--rung r1|r141]
                                                              [--elmer-image ID]
    python3 -I -B kit.py read OUT                             per design: verdict, outputs, and the level each output was solved at

DESIGNS.json = {"designs": [{"design": "<your id>", <public design keys>}]}; public design keys are the guard's (vendor/bounds/
public_bounds.py docstring): on_time_s, ramp_fraction, pulses, gap_s (iff pulses is 2), start_offset_c, spots (1 to 3 of side_mm,
x0_mm, y0_mm, x1_mm, y1_mm, speed_mm_s, peak_w), p_total_w, inlet_c, flow_lpm. starter_designs.json (the public starter draw) is
also accepted: its rows are turned back into public designs and the round trip is checked.
LEVEL: --rung r1 (default) is the level of the public TRAIN rows; --rung r141 solves the final plate pass on the finer plate
mesh. read prints the level next to every output, so a model trained on r1 rows knows what it was trained on.
U.json = {"end_of_burst_c": scale, "peak_top_c": scale, ...}, in K: the convergence scales of the coupling rule (CONVERGED iff every
listed output moved under a quarter of its scale between the last two die passes). The kit holds no scale value: choose your own.
"""

import hashlib
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parent
VENDOR = KIT / "vendor"
MANIFEST = KIT / "MANIFEST.json"
WINDOW = "burst"  # the plate-load window of the reference method
RUNGS = {"r1": 1.0, "r141": math.sqrt(2.0)}
BG_SIDE_MM = 19.0
ROUND_TRIP_TOL = 1e-9
PUBLIC_KEYS = ("on_time_s", "ramp_fraction", "pulses", "gap_s", "start_offset_c")


def refuse(msg):
    raise SystemExit(f"refused: {msg}")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def manifest():
    return json.loads(MANIFEST.read_text())


def verify(repo=None, *, need_plate=False):
    """[] when every vendored file (and with repo, every public repo file the kit runs) has its pinned sha, else the mismatches."""
    m = manifest()
    bad = [
        f"vendor/{p}"
        for p, want in sorted(m["vendor"].items())
        if not (VENDOR / p).is_file() or sha(VENDOR / p) != want
    ]
    extra = sorted(
        str(p.relative_to(VENDOR)).replace("\\", "/")
        for p in VENDOR.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    )
    bad += [f"vendor/{p} (not in the manifest)" for p in extra if p not in m["vendor"]]
    if (
        not (KIT / "starter_designs.json").is_file()
        or sha(KIT / "starter_designs.json") != m["starter_designs.json"]
    ):
        bad.append("starter_designs.json")
    if repo is not None:
        r = Path(repo)
        bad += [
            f"repo/{p}"
            for p, want in sorted(m["public_repo"].items())
            if not (r / p).is_file() or sha(r / p) != want
        ]
        plate = r / m["plate_install_path"]
        if need_plate and (
            not plate.is_file() or sha(plate) != m["vendor"]["plate/multichannel.py"]
        ):
            bad.append(
                f"repo/{m['plate_install_path']} (run kit.py install-plate --repo {repo})"
            )
    return bad


_PB = {}


def bounds():
    """The receipted public-bounds guard, loaded from the vendored Stage A kit and the public signed leakage law."""
    if "pb" not in _PB:
        sys.path.insert(0, str(VENDOR / "bounds"))
        import public_bounds as pb

        pb.load(VENDOR / "stageA", VENDOR / "law" / "leak_bt31_signed.json")
        _PB["pb"] = pb
    return _PB["pb"]


def _close(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        return set(a) == set(b) and all(_close(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_close(x, y) for x, y in zip(a, b))
    if (
        isinstance(a, (int, float))
        and isinstance(b, (int, float))
        and not isinstance(a, bool)
        and not isinstance(b, bool)
    ):
        return abs(a - b) <= ROUND_TRIP_TOL * max(1.0, abs(a), abs(b))
    return a == b


def public_from_starter(row):
    """A starter_designs.json row (coupled runner form) back to the public design; refuses unless the guard rebuilds the same die case."""
    case = row["die_case"]
    spots = case["spots"]
    bg = spots[-1] if spots else None
    if (
        not bg
        or bg["side_mm"] != BG_SIDE_MM
        or bg["speed_mm_s"] != 0.0
        or any(bg[k] != 0.0 for k in ("x0_mm", "y0_mm", "x1_mm", "y1_mm"))
    ):
        refuse(
            f"{row.get('design')}: last spot is not the centred still background spot"
        )
    d = {k: case[k] for k in PUBLIC_KEYS if k in case}
    d.update(
        spots=[dict(s) for s in spots[:-1]],
        p_total_w=row["p_total_w"],
        inlet_c=row["inlet_c"],
        flow_lpm=row["flow_lpm"],
    )
    codes = bounds().check(d)
    if codes:
        refuse(f"{row.get('design')}: " + ",".join(codes))
    if not _close(bounds().die_case(d), case):
        refuse(
            f"{row.get('design')}: the guard die case differs from the starter row die case"
        )
    return d


def read_designs(path):
    """[(id, public design)] from a DESIGNS.json or starter_designs.json; ids must be unique and plain."""
    doc = json.loads(Path(path).read_text())
    rows = doc.get("designs") if isinstance(doc, dict) else None
    if not isinstance(rows, list) or not rows:
        refuse("DESIGNS.json needs a non-empty designs list")
    out, seen = [], set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("design"), str):
            refuse("every design needs a string design id")
        did = row["design"]
        if (
            did in seen
            or not did
            or not all(c.isalnum() or c in "-_." for c in did)
            or len(did) > 64
        ):
            refuse(f"design id {did!r} is a repeat or not [A-Za-z0-9._-]{{1,64}}")
        seen.add(did)
        if "die_case" in row:
            out.append((did, public_from_starter(row)))
        else:
            out.append((did, {k: v for k, v in row.items() if k != "design"}))
    return out


def check(path):
    """{id: codes}; codes [] = inside the public bounds."""
    pb = bounds()
    return {did: pb.check(d) for did, d in read_designs(path)}


def plan(designs):
    """The coupled runner designs doc for in-bounds public designs; refuses the WHOLE file if any design is refused."""
    pb = bounds()
    refused = {did: pb.check(d) for did, d in designs}
    refused = {k: v for k, v in refused.items() if v}
    if refused:
        refuse(
            "designs outside the public bounds: "
            + "; ".join(f"{k} {','.join(v)}" for k, v in sorted(refused.items()))
        )
    return {
        "designs": [
            {
                "design": did,
                "die_case": pb.die_case(d),
                "flow_lpm": float(d["flow_lpm"]),
                "inlet_c": float(d["inlet_c"]),
                "p_total_w": float(d["p_total_w"]),
                "public_design": d,
            }
            for did, d in designs
        ]
    }


def install_plate(repo):
    m = manifest()
    dst = Path(repo) / m["plate_install_path"]
    want = m["vendor"]["plate/multichannel.py"]
    if dst.is_file():
        if sha(dst) != want:
            refuse(
                f"{dst} exists with other bytes; the kit runs multichannel REV 3 only"
            )
        return "already installed"
    if not dst.parent.is_dir():
        refuse(f"{dst.parent} is not a Carbon checkout cold_plate package")
    shutil.copyfile(VENDOR / "plate" / "multichannel.py", dst)
    if sha(dst) != want:
        refuse("copy sha differs")
    return "installed"


def live_containers_for(design_ids):
    """Running docker containers whose names belong to these designs. The coupled runner names a container cpl-<job> or
    c8b-cpl-<job> (job = <design>-p<k>-...) and runs docker rm -f on that name before creating it. So a second solve of the same
    design id on the same machine KILLS the first one's live container (found on a Carbon host 26 Nov: exit 137, no OOM).
    """
    p = subprocess.run(
        ["docker", "ps", "--format", "{{.Names}}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if p.returncode != 0:
        refuse(f"docker ps failed: {p.stderr.strip()[:200]}")
    prefixes = tuple(
        f"{pre}{d.lower()}-p" for d in design_ids for pre in ("cpl-", "c8b-cpl-")
    )
    return sorted(n for n in p.stdout.split() if n.startswith(prefixes))


def read_u(path):
    """The convergence scales {output: positive K}; refuses anything else (the kit holds no scale value)."""
    try:
        u = json.loads(Path(path).read_text())
    except (OSError, ValueError) as e:
        refuse(f"--u-file: {e}")
    if (
        not isinstance(u, dict)
        or not u
        or not all(
            isinstance(k, str)
            and isinstance(v, (int, float))
            and not isinstance(v, bool)
            and math.isfinite(v)
            and v > 0
            for k, v in u.items()
        )
    ):
        refuse("--u-file must be a JSON object {output: positive scale in K}")
    return {k: float(v) for k, v in u.items()}


def _opts(argv, need, allowed):
    args = dict(zip(argv[0::2], argv[1::2]))
    if (
        len(argv) % 2
        or any(k not in args for k in need)
        or set(args) - set(need) - set(allowed)
    ):
        print(__doc__)
        raise SystemExit(2)
    return args


def solve(designs_path, argv):
    a = _opts(
        argv,
        ("--repo", "--out", "--memory-gib", "--u-file"),
        ("--lanes", "--rung", "--elmer-image"),
    )
    u = read_u(a["--u-file"])
    rung = a.get("--rung", "r1")
    if rung not in RUNGS:
        refuse("--rung is r1 or r141")
    bad = verify(a["--repo"], need_plate=True)
    if bad:
        refuse("sha mismatch: " + ", ".join(bad))
    p = plan(
        read_designs(designs_path)
    )  # the guard runs on every design before any file is written
    busy = live_containers_for([d["design"] for d in p["designs"]])
    if (
        busy
    ):  # one solve per design id per machine at a time: a second one would kill the first (see live_containers_for)
        refuse(
            "a solve of these design ids is already running on this machine: "
            + ", ".join(busy[:5])
        )
    out = Path(a["--out"])
    if out.exists():
        refuse("OUT exists")
    (out / "plan").mkdir(parents=True)
    plan_path = out / "plan" / "designs.json"
    plan_path.write_text(json.dumps(p, sort_keys=True, indent=1) + "\n")
    u_path = out / "plan" / "u.json"
    u_path.write_text(json.dumps(u, sort_keys=True) + "\n")
    sys.path.insert(0, str(VENDOR / "coupled"))
    sys.path.insert(0, str(VENDOR / "hmap"))
    sys.path.insert(0, str(VENDOR / "c8b"))
    import c8b_r
    import coupled_r

    image = {"pinned": c8b_r.ELMER_IMAGE, "used": c8b_r.ELMER_IMAGE}
    if (
        "--elmer-image" in a
    ):  # an image built locally from the public sources lock: its id can differ from the pinned id
        c8b_r.ELMER_IMAGE = image["used"] = a["--elmer-image"]
        print(
            f"NOTE: Elmer image {image['used']} is not the pinned reference image {image['pinned']}; results carry both ids",
            flush=True,
        )
    (out / "plan" / "kit.json").write_text(
        json.dumps(
            {
                "rung": rung,
                "window": WINDOW,
                "elmer_image": image,
                "kit_manifest_sha256": sha(MANIFEST),
                "u": u,
            },
            sort_keys=True,
        )
        + "\n"
    )
    law = VENDOR / "law" / "leak_bt31_signed.json"
    run_argv = [
        "coupled_r.py",
        "--c8b",
        str(VENDOR / "c8b"),
        "--hmap",
        str(VENDOR / "hmap"),
        "--repo",
        str(Path(a["--repo"]).resolve()),
        "--deck-dir",
        str(Path(a["--repo"]).resolve() / manifest()["deck_dir"]),
        "--stagea",
        str(VENDOR / "stageA" / "f02_deck_stageA.py"),
        "--law",
        f"{law}:{sha(law)}",
        "--designs",
        f"{plan_path}:{sha(plan_path)}",
        "--u-file",
        f"{u_path}:{sha(u_path)}",
        "--window",
        WINDOW,
        "--out",
        str(out / "run"),
        "--memory-gib",
        a["--memory-gib"],
        "--lanes",
        a.get("--lanes", "4"),
        "--rung",
        rung,
    ]
    rc = coupled_r.main(run_argv)
    read(out)
    return rc


def _rung_label(x):
    for k, v in RUNGS.items():
        if isinstance(x, (int, float)) and abs(x - v) < 1e-12:
            return k
    return None


def read(out):
    """OUT/results.json: per design its public inputs, verdict, outputs and the level of every output; prints one line a design."""
    out = Path(out)
    p = json.loads((out / "plan" / "designs.json").read_text())
    kit = json.loads((out / "plan" / "kit.json").read_text())
    inputs = {d["design"]: d["public_design"] for d in p["designs"]}
    res = {}
    recs = out / "run" / "records.jsonl"
    for line in recs.read_text().splitlines() if recs.is_file() else []:
        r = json.loads(line)
        if (
            not str(r.get("job", "")).endswith("-result")
            or r.get("design") not in inputs
        ):
            continue
        ro = r.get("recorded_only") or {}
        rung = _rung_label(ro.get("rung_final"))
        if rung != kit["rung"]:
            refuse(
                f"{r['design']}: record rung {ro.get('rung_final')} is not the kit run rung {kit['rung']}"
            )
        level = {
            "plate_rung": rung,
            "die_mesh_level": ro.get("mesh_level"),
            "window": kit["window"],
            "elmer_image": ro.get("elmer_image"),
            "openfoam_image": ro.get("openfoam_image"),
        }
        outs = r.get("outputs") or {}
        res[r["design"]] = {
            "design": r["design"],
            "inputs": inputs[r["design"]],
            "verdict": r.get("verdict", r.get("outcome")),
            "outputs": {
                k: {"value": v, "level": level} for k, v in sorted(outs.items())
            },
        }
    rows = [
        res.get(
            d, {"design": d, "inputs": inputs[d], "verdict": "NO_RESULT", "outputs": {}}
        )
        for d in inputs
    ]
    (out / "results.json").write_text(
        json.dumps(
            {"rung": kit["rung"], "window": kit["window"], "rows": rows},
            sort_keys=True,
            indent=1,
        )
        + "\n"
    )
    for row in rows:
        vals = " ".join(
            f"{k}={v['value']}@{v['level']['plate_rung']}"
            for k, v in row["outputs"].items()
        )
        print(f"DESIGN {row['design']} {row['verdict']} {vals}", flush=True)
    return rows


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    cmd, rest = argv[1], argv[2:]
    if cmd == "verify":
        a = _opts(rest, (), ("--repo",))
        bad = verify(a.get("--repo"), need_plate="--repo" in a)
        print("KIT VERIFY " + ("OK" if not bad else "FAIL " + ", ".join(bad)))
        return 0 if not bad else 1
    if cmd == "check" and len(rest) == 1:
        res = check(rest[0])
        for did, codes in res.items():
            print(f"{did} " + ("OK" if not codes else "REFUSED " + ",".join(codes)))
        return 0 if not any(res.values()) else 1
    if cmd == "install-plate":
        print("PLATE " + install_plate(_opts(rest, ("--repo",), ())["--repo"]))
        return 0
    if cmd == "solve" and rest:
        return solve(rest[0], rest[1:])
    if cmd == "read" and len(rest) == 1:
        read(rest[0])
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
