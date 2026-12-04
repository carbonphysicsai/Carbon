"""AI CHIP COOLING C8b RUNNER (25 Nov 2026). PUBLIC TRAIN v1 rows, a Linux host only (multichannel.py
). Runs once; nothing is re-run after an output; a STOP is typed and posted as is.

    python3 -I -B c8b_r.py --repo REPO --deck-dir DECKS --stagea STAGEA.py --law LAW.json:SHA --designs c8b_designs.json:SHA \
        --train TRAIN.jsonl:SHA --window horizon|burst --out OUT --memory-gib N [--lanes 3]

ORDER AND GATES (each gate failing = STOP before the next step; a docker / OS / OOM fault = FAILED_INFRA, one rerun of the SAME solve
by a new row, never here):
  R  REPRODUCE: the eob-cut deck of ONE unchanged TRAIN v1 row (the first eligible row by the pick sha order that is not a C8b
     design) vs its record: |end_of_burst_c diff| and |peak_burst_c diff| each <= 0.1 x U_EOB. Else STOP: a deck fault.
     PUBLIC KIT COPY (the convergence scale is not public): U_EOB holds no value here, so this C8b main path STOPs at R; the public
     coupled runner imports only Run, elmer, FO and ELMER_IMAGE from this file.
  D  per design, 3 die solves (transient, eob, steady at the ruled window): each rc 0, v3.reference_status OK (no runaway, nonlinear
     converged). STEADY GATE: the underside map energy bar (c8b_map, 1 pct). Window burst (REV 3):
     NO die-peak gate, the steady top is printed beside the transient peak as report only (REV 2 run stopped on D1, 177.46 < 211.26 C:
     the mean smears the moving spots; the verdict reads the plate face difference, never the steady die peak). Window horizon (the horizon
     form) keeps steady top in [transient time-mean, transient peak]. The eob map is read with the same reader, report only.
  P  4 plate passes (about 19 lane-h): D1, D2, D3 on their steady maps + D1EOB on the D1 end-of-burst map (report only). Each
     pass = 4 plate runs (C3 chain, r1 only): A = rev1 equal velocity; s0 at A's pressure drop; s1 at dp x m_in / m; final at the
     next dp. Map = the steady underside flux on the 30 x 50 grid (c8b_plate). Per solve: SOLVED (exit 0, 4000 its), fluid T inside PG25
     (else REFERENCE_INVALID), heat check |heat_in_faces_w - map_w| / map_w <= 1 pct (the read uses the table) and the SOLVER energy
     |(enthalpyOut + enthalpyIn) - map_w| / map_w <= 1 pct (signed fluxes, inflow negative) (shows OpenFOAM applied the table; the smoke gate of the mapped q).
records.jsonl holds every solve. (Public kit copy: the C8b read script is not shipped; the coupled runner reads its own records.)
"""

import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import c8b_deck  # noqa: E402
import c8b_map  # noqa: E402
import c8b_pick  # noqa: E402
import c8b_plate  # noqa: E402

ELMER_IMAGE = "sha256:fe8a5b1abebf56bbd9cd1aae2ee08f1825b2991abc0bb14b5be3fae26e6512ec"
U_EOB = None  # PUBLIC KIT COPY: no scale value (the scale is not public); the C8b reproduce gate below refuses without one
REPRO_FRAC = 0.1
N_CHANNELS = 50
ENERGY_REL = 0.01
DIE_TIMEOUT_S = {"transient": 3600, "eob": 3600, "steady": 3600}
PLATE_TIMEOUT_S = 21600
FO = ("massIn", "massOut", "bulkIn", "bulkOut", "pressIn", "pressOut", "enthalpyIn", "enthalpyOut")
WI_OLD, WI_NEW = "writeInterval   2000;", "writeInterval   1000;"
TIMES = ("3000", "4000")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def pinned(spec):
    p, want = spec.rsplit(":", 1)
    if sha(Path(p).read_bytes()) != want:
        raise SystemExit(f"refused: {Path(p).name} sha differs")
    return Path(p)


def stamp():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class Run:
    def __init__(self, out, mem_gib):
        self.out, self.mem = Path(out), f"{mem_gib}g"
        self.lock = threading.Lock()
        self.rec_path = self.out / "records.jsonl"

    def write(self, rec):
        with self.lock, self.rec_path.open("a") as f:
            f.write(json.dumps(rec, sort_keys=True) + "\n")
        print(f"{stamp()} {rec['job']} {rec['outcome']} wall {rec.get('wall_s')}", flush=True)

    def stop(self, msg):
        print(f"{stamp()} STOP: {msg}", flush=True)
        (self.out / "STOP").write_text(msg + "\n")
        raise SystemExit(3)


def elmer(run, case_dir, name, timeout_s):
    cmd = ["docker", "run", "--rm", "--name", f"c8b-{name}"[:100], "--network", "none", "--read-only", "--tmpfs", "/tmp", "--cpus", "1",
           "--memory", "2g", "--memory-swap", "2g", "--pids-limit", "16", "--user", f"{os.getuid()}:{os.getgid()}",
           "-v", f"{Path(case_dir).resolve()}:/case", "-w", "/case", ELMER_IMAGE, "bash", "-c", "ElmerSolver case.sif > solver.log 2>&1"]
    t0 = time.monotonic()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
        return ("EXITED", p.returncode, round(time.monotonic() - t0, 1))
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "kill", f"c8b-{name}"[:100]], capture_output=True, check=False)
        return ("TIMEOUT", None, round(time.monotonic() - t0, 1))
    except OSError as e:
        return (f"FAILED_INFRA:{e}"[:80], None, round(time.monotonic() - t0, 1))


def die_solve(run, v3, kind, design, inputs, law, window):
    jid = f"{design}-die-{kind}"
    d = run.out / "work" / jid
    rec = {"job": jid, "design": design, "kind": kind}
    try:
        if kind == "transient":
            c8b_deck.write_transient(inputs, d, law)
        elif kind == "eob":
            c8b_deck.write_eob(inputs, d, law)
        else:
            c8b_deck.write_steady(inputs, d, law, window)
            rec["c8b"] = json.loads((d / "deck.json").read_text())["c8b"]
    except SystemExit as e:
        rec.update(outcome="WRITE_REFUSED", reasons=[str(e)[:300]])
        run.write(rec)
        return rec, d
    state, rc, wall = elmer(run, d, jid.lower(), DIE_TIMEOUT_S[kind])
    rec.update(state=state, exit=rc, wall_s=wall)
    if state != "EXITED":
        rec["outcome"] = "FAILED_INFRA" if state.startswith("FAILED_INFRA") else "TIMEOUT"
        run.write(rec)
        return rec, d
    try:
        ref = v3.reference_status(d, log_path=d / "solver.log")
    except Exception as e:  # noqa: BLE001 - a log the reader cannot verify is typed, never a physics result
        ref = {"status": "REFERENCE_INVALID", "reason": f"{type(e).__name__}: {e}"[:200]}
    rec["reference"] = ref
    rec["outcome"] = "SOLVED" if rc == 0 and ref.get("status") == "OK" else ("RUNAWAY" if ref.get("reason") == "thermal_runaway" else
                                                                            "REFERENCE_INVALID" if rc == 0 else "SOLVER_EXIT_NONZERO")
    if rec["outcome"] == "SOLVED":
        try:
            if kind == "transient":
                rec["top"] = c8b_deck.transient_top_stats(d)
            elif kind == "eob":
                rec["eob"] = c8b_deck.eob_outputs(d)
            if kind in ("eob", "steady"):
                m = c8b_map.read_case(d, v3)
                rec["map"] = m
                if kind == "steady":
                    rec["steady_top_c"] = c8b_deck.steady_top_c(d)
        except SystemExit as e:
            rec.update(outcome="READ_REFUSED", reasons=[str(e)[:300]])
    run.write(rec)
    return rec, d


def plate_reads(mc, analysis, d):
    fo = {t: {k: analysis._surface_value(d, k, t) for k in FO} for t in TIMES}
    times_file = d / "times"
    listed = times_file.read_text()
    rd = {"4000": c8b_plate.read_plate_tabled(mc, d)}
    try:
        times_file.write_text("\n".join(t for t in listed.split() if t != "0" and float(t) <= 3000.0) + "\n")
        rd["3000"] = c8b_plate.read_plate_tabled(mc, d)
    finally:
        times_file.write_text(listed)
    return fo, rd


def plate_one(run, mods, design, q, step, dp, mode):
    mc, analysis, domain, openfoam = mods
    jid = f"{design}-plate-{step}-r1"
    d, name = run.out / "work" / jid, f"c8b-{jid.lower()}"
    rec = {"job": jid, "design": design, "step": step, "mode": mode, "rung": "r1", "inlet_dp_pa": dp, "n_channels": N_CHANNELS}
    try:
        case_rec, inputs, p_map = c8b_plate.write_case_tabled(mc, q, d, N_CHANNELS, resolution=1.0, inlet_dp_pa=dp, strip_share=True)
        rec.update(inputs=inputs, map_w=p_map, mesh=case_rec.get("mesh"))
        rec["input_mass_flow_kg_s"] = mc.derived(inputs, N_CHANNELS, strip_share=True)["mass_flow_kg_s"]
        cd = d / "system" / "controlDict"
        text = cd.read_text()
        if text.count(WI_OLD) != 1:
            raise ValueError("controlDict has no single writeInterval 2000")
        cd.write_text(text.replace(WI_OLD, WI_NEW))
    except (Exception, SystemExit) as exc:  # noqa: BLE001
        rec.update(outcome="WRITE_REFUSED", reasons=[f"{type(exc).__name__}: {exc}"[:300]])
        run.write(rec)
        return rec
    script = "set -e; cd /case; " + "; ".join(mc.COMMANDS)
    subprocess.run(["docker", "rm", "-f", name], capture_output=True)
    t0 = time.monotonic()
    c = subprocess.run(["docker", "create", "--name", name, "--network", "none", "--cpus", "1", "--memory", run.mem, "--memory-swap", run.mem,
                        "--user", "0:0", openfoam.IMAGE, "bash", "-lc", script], capture_output=True, text=True)
    if c.returncode != 0:
        rec.update(outcome="FAILED_INFRA", reasons=[c.stderr[-300:]])
        run.write(rec)
        return rec
    try:
        subprocess.run(["docker", "cp", f"{d}/.", f"{name}:/case"], check=True, capture_output=True)
        try:
            p = subprocess.run(["docker", "start", "-a", name], capture_output=True, timeout=PLATE_TIMEOUT_S)
            rec["exit"] = p.returncode
            oom = subprocess.run(["docker", "inspect", "--format", "{{.State.OOMKilled}}", name], capture_output=True, text=True)
            rec["oom_killed"] = oom.stdout.strip() == "true"
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "kill", name], capture_output=True)
            rec.update(outcome="TIMEOUT", wall_s=round(time.monotonic() - t0, 1))
            run.write(rec)
            return rec
        rec["wall_s"] = round(time.monotonic() - t0, 1)
        if rec["exit"] == 137 or rec["oom_killed"]:
            rec.update(outcome="FAILED_INFRA", reasons=["killed (137 / OOM): a machine limit, never a design result"])
            run.write(rec)
            return rec
        shutil.rmtree(d)
        subprocess.run(["docker", "cp", f"{name}:/case", str(d)], check=True, capture_output=True)
    except subprocess.CalledProcessError as exc:
        rec.update(outcome="FAILED_INFRA", reasons=[str(exc.stderr)[-300:]])
        run.write(rec)
        return rec
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)
    times = (d / "times").read_text().split() if (d / "times").is_file() else []
    rec["final_time"] = max((float(t) for t in times if t != "0"), default=None)
    try:
        rec["fo"], rec["reads"] = plate_reads(mc, analysis, d)
        rd = rec["reads"]["4000"]
        rec["outcome"] = "SOLVED" if rec.get("exit") == 0 and rec["final_time"] == 4000.0 else "SOLVER_EXIT_NONZERO"
        lo, hi = domain.PG25_VALID_C
        rec["validity"] = {"fluid_t_min_c": rd["fluid_t_min_c"], "fluid_t_max_c": rd["fluid_t_max_c"], "basis_c": [lo, hi],
                           "max_inside": rd["fluid_t_max_c"] <= hi}
        e4 = rec["fo"]["4000"]
        # signed patch fluxes (inflow negative): C3 P0 at 4000 had In -1220.73, Out 2325.59, sum 1104.86 W vs heat_load 1104.90 W
        solver_w = float(e4["enthalpyOut"]) + float(e4["enthalpyIn"])
        rec["energy"] = {"heat_check_rel": rd["diagnostics"]["heat_check_rel"], "solver_w": solver_w,
                         "solver_rel": (solver_w - p_map) / p_map}
        if rec["outcome"] == "SOLVED" and not rec["validity"]["max_inside"]:
            rec["outcome"] = "REFERENCE_INVALID"
        elif rec["outcome"] == "SOLVED" and not (abs(rec["energy"]["heat_check_rel"]) <= ENERGY_REL
                                                 and abs(rec["energy"]["solver_rel"]) <= ENERGY_REL):
            rec["outcome"] = "MAP_NOT_APPLIED"
    except Exception as exc:  # noqa: BLE001
        rec.update(outcome="READ_FAILED", reasons=[f"{type(exc).__name__}: {exc}"[:300]])
    for f in ("log.chtMultiRegionSimpleFoam", "case.json", "log.changeDictionary.solid"):
        if (d / f).is_file():
            (run.out / "logs").mkdir(exist_ok=True)
            shutil.copyfile(d / f, run.out / "logs" / f"{jid}.{f}")
    shutil.rmtree(d)
    run.write(rec)
    return rec


def plate_chain(run, mods, design, q):
    """A, s0, s1, final (C3 chain, r1 only): returns the list of records; stops the chain at the first non-SOLVED."""
    out = []
    a = plate_one(run, mods, design, q, "A", None, "rev1")
    out.append(a)
    dp = (a.get("reads") or {}).get("4000", {}).get("pressure_drop_pa")
    if a.get("outcome") != "SOLVED" or not isinstance(dp, float) or not dp > 0:
        return out
    m_in = a["input_mass_flow_kg_s"]
    for step in ("s0", "s1", "final"):
        r = plate_one(run, mods, design, q, step, dp, "rev2")
        out.append(r)
        mm = ((r.get("fo") or {}).get("4000") or {}).get("massIn")
        if r.get("outcome") != "SOLVED" or not isinstance(mm, float) or not math.isfinite(mm) or mm == 0.0:
            return out
        dp = dp * m_in / abs(mm)
    return out


def main(argv):
    args = dict(zip(argv[1::2], argv[2::2]))
    need = ("--repo", "--deck-dir", "--stagea", "--law", "--designs", "--train", "--window", "--out", "--memory-gib")
    if any(k not in args for k in need):
        print(__doc__)
        return 2
    window = args["--window"]
    if window not in c8b_deck.WINDOWS:
        raise SystemExit(f"refused: --window must be one of {c8b_deck.WINDOWS}")
    if not args["--memory-gib"].isdigit() or int(args["--memory-gib"]) < 1:
        raise SystemExit("refused: --memory-gib N")
    lanes = int(args.get("--lanes", 3))
    out = Path(args["--out"])
    if out.exists():
        raise SystemExit("refused: OUT exists")
    law = str(pinned(args["--law"]))
    designs = json.loads(pinned(args["--designs"]).read_text())
    train = c8b_pick.load(args["--train"])
    if c8b_pick.pick(train) != designs:
        raise SystemExit("refused: c8b_designs.json is not what c8b_pick makes from this TRAIN")
    a = c8b_deck.load(args["--deck-dir"], args["--stagea"])
    v3 = a._v3()
    sys.path.insert(0, str(Path(args["--repo"]).resolve()))
    from carbon.cold_plate import analysis, domain, multichannel, openfoam
    if sha(Path(multichannel.__file__).read_bytes())[:16] != "38f307371b49ceaf":
        raise SystemExit("refused: multichannel.py is not REV 3 38f30737")
    if openfoam.ITERATIONS != 4000:
        raise SystemExit("refused: openfoam.ITERATIONS is not 4000")
    mods = (multichannel, analysis, domain, openfoam)
    (out / "work").mkdir(parents=True)
    run = Run(out, int(args["--memory-gib"]))
    print(f"{stamp()} START window {window} lanes {lanes} designs {[d['train_case'] for d in designs['designs']]} kform "
          + json.dumps(c8b_deck.kform(), sort_keys=True), flush=True)
    # R: reproduce
    chosen = {d["train_case"] for d in designs["designs"]}
    ok = [r for r in train if r.get("status") == "OK" and 1 <= len(r["inputs"]["spots"]) <= c8b_pick.MAX_SPOTS - 1]
    ctrl = sorted((r for r in ok if r["case_id"] not in chosen), key=lambda r: c8b_pick.key(r["case_id"]))[0]
    rec, _ = die_solve(run, v3, "eob", "R-" + ctrl["case_id"], ctrl["inputs"], law, window)
    if rec["outcome"] != "SOLVED":
        run.stop(f"reproduce solve {rec['outcome']}")
    diff = {k: rec["eob"][k] - ctrl["outputs"][k] for k in ("end_of_burst_c", "peak_burst_c")}
    if U_EOB is None:
        run.stop("the C8b reproduce gate needs a scale that the public kit does not carry")
    print(f"{stamp()} REPRODUCE {ctrl['case_id']} diffs K {json.dumps(diff, sort_keys=True)} bar {REPRO_FRAC * U_EOB}", flush=True)
    if any(abs(v) > REPRO_FRAC * U_EOB for v in diff.values()):
        run.stop("reproduce check failed: the cut deck does not reproduce the TRAIN v1 record within 0.1 U (a deck fault)")
    # D: die solves
    jobs = [(k, d["design"], d["inputs"]) for d in designs["designs"] for k in ("steady", "transient", "eob")]
    with ThreadPoolExecutor(lanes) as ex:
        die = list(ex.map(lambda j: die_solve(run, v3, j[0], j[1], j[2], law, window)[0], jobs))
    by = {(r["design"], r["kind"]): r for r in die}
    maps = {}
    for d in designs["designs"]:
        n = d["design"]
        st, tr = by[(n, "steady")], by[(n, "transient")]
        if st["outcome"] != "SOLVED" or tr["outcome"] != "SOLVED":
            print(f"{stamp()} DESIGN {n} die not SOLVED: steady {st['outcome']} transient {tr['outcome']} (FAILED_INFRA = one rerun row)",
                  flush=True)
            continue
        lo_c, hi_c = tr["top"]["time_mean_top_c"], tr["top"]["peak_top_c"]
        print(f"{stamp()} STEADY GATE {n} steady top {st['steady_top_c']:.4f} C, transient mean {lo_c:.4f} peak {hi_c:.4f}, "
              f"map {st['map']['map_w']:.4f} W vs Robin {st['map']['robin_w']:.4f} W", flush=True)
        # REV 3: no die-peak gate for window burst; the line above is report only; the energy bar is in c8b_map
        if window == "horizon" and not lo_c <= st["steady_top_c"] <= hi_c:
            run.stop(f"steady gate {n} (horizon): steady top outside [transient time-mean, transient peak]")
        maps[n] = st["map"]["q_w_m2"]
    if not maps:
        run.stop("no design has a die map")
    # the end-of-burst arm (report only): its plate pass on the highest-power design (D1: P 440 W, first by the pick order)
    eob = by.get(("D1", "eob"))
    if "D1" in maps and eob is not None and eob["outcome"] == "SOLVED":
        maps["D1EOB"] = eob["map"]["q_w_m2"]
    else:
        print(f"{stamp()} EOB ARM not run: D1 eob {None if eob is None else eob['outcome']}", flush=True)
    # P: plate chains
    with ThreadPoolExecutor(min(lanes, len(maps))) as ex:
        chains = list(ex.map(lambda kv: plate_chain(run, mods, kv[0], kv[1]), maps.items()))
    print(f"{stamp()} PLATES DONE " + json.dumps({c[0]["design"]: [r["outcome"] for r in c] for c in chains}, sort_keys=True), flush=True)
    print(f"{stamp()} C8B_SOLVES_DONE", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
