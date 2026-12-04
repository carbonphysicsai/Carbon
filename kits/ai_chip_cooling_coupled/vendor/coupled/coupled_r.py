"""JOINT COUPLED TRUTH RUNNER (exam-joint, 26 Nov 2026; work board stream 2 item 3; model-eval 8690: hand-off H1 with guard, 3 die passes,
0.25 U convergence or NOT_CONVERGED; window: ask 8695, an argument with no default). custody host only (multichannel REV 3 stays on
custody), never the PC. Uses the C8b kit (c8b_deck, c8b_map, c8b_plate, c8b_r of SUMS e2b030dc) and the h-map deck (hmap_deck.py).

    python3 -I -B coupled_r.py --c8b C8B --hmap HMAP_DIR --repo REPO --deck-dir DECKS --stagea STAGEA.py --law LAW.json:SHA \
        --designs designs.json:SHA --window burst|horizon --out OUT --memory-gib N [--lanes 4] [--rung r1]

designs.json: {"designs": [{"design": id, "die_case": <Stage A case>, "flow_lpm": L/min, "inlet_c": C}]}; geometry = the C3 P0 plate
(c8b_plate.P0_INPUTS), hotspot_ratio 1; heat_load_w and flow_lpm_per_kw are set only to give the design flow (plate_inputs_flow),
reachable 0.625 to 3.0 L/min; a flow below 0.625 L/min is outside the plate tool box and is refused.
REV 2 (26 Nov): C9 YES (infra 8902) -> per model-eval 8782 the plate pass is ONE equal-velocity (rev1) solve at the truth rung, no flow
split (--split yes restores the old A, s0, s1, final chain); the steady h-map die map is read by hmap_deck.flux_map_hmap (900 per-BC
columns), never by c8b_map.read_case.
REV 5 (26 Nov): --plate-passes 2 (default, the ruled rule: 3 die passes, CONVERGED iff the last two moved under 0.25 U) or 1 (2 die
passes, verdict ONE_PLATE_PASS_NO_CHECK; only on a model-eval word after the U ladder p2 to p3 moves, my 9589).
REV 4 (26 Nov): every result record carries outcome (the C9 crash, 8848) and a recorded_only block (owner CONTROL-OUTPUTS-RECORDED, bank J1
to J5, treasury J7): the h-map handed to the die per pass, the plate read per pass (outlet bulk, per-channel bulk, dp, face T and its change
from the last pass), the solver reference per pass (nonlinear iterations), the 5 die-top probe series and schedule knots of the final
transient, host, images, rung, mesh level, inlet, warm start, design tags (REV 8: whatever extra keys the designs file carries, no names in code). Never scored, never served.
PER DESIGN, passes k = 1, 2, 3:
  hmap_1 = uniform h 33,300 to T_ext = inlet_c (the TRAIN v1 Robin h, coolant moved to the plate inlet);
  TRANSIENT die with hmap_k -> the Stage A outputs O_k (observe_stageA);
  for k < 3: STEADY die at the window mean with hmap_k -> underside flux q_k (c8b_map, energy bar 1 pct) -> plate chain (A rev1, s0, s1,
  final, the C3 / C8b chain, rung r1 unless --rung r141 for the final) on the mapped table q_k at the design flow -> from the final read:
  H1: T_b(i, j) = inlet + (T_out_j - inlet) x (heat of column j upstream of the cell centre / column total); h_eff = q / (T_face - T_b);
  GUARD: q under 1 pct of the face mean or T_face - T_b under 0.1 K -> the column mean h_eff of its unguarded cells (else the face mean),
  counted; hmap_{k+1} = hmap_deck.plate_to_cells(h_eff, T_b).
  CONVERGED iff every output in the convergence scale table (--u-file, REV 9: a kit argument, no value in this file) moved less than
  0.25 of its scale between the last two die passes, else NOT_CONVERGED (not a truth, counted). A failed solve anywhere = that design
  FAILED_INFRA or typed.
"""

import hashlib
import json
import math
import shutil
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

U = {}  # REV 9 (v2 10027): the convergence scales come from --u-file (JSON {output: scale}); no value in this file
CONV_FRAC = 0.25
GUARD_Q_FRAC, GUARD_DT_K = 0.01, 0.1
FLOW_HEAT_W = 500.0
H_PASS1 = 33300.0
N_CHANNELS = 50
PLATE_TIMEOUT_S = 43200
WI_OLD, WI_NEW = "writeInterval   2000;", "writeInterval   1000;"
PLATE_PASSES = [2]  # REV 5: --plate-passes 1 only on a model-eval word (the U ladder p2 to p3 moves, my 9589)
SPLIT = [False]  # REV 2: --split keeps the old A, s0, s1, final chain (not the ruled truth after C9 YES)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def pinned(spec):
    p, want = spec.rsplit(":", 1)
    if sha(Path(p).read_bytes()) != want:
        raise SystemExit(f"refused: {Path(p).name} sha differs")
    return Path(p)


def stamp():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def plate_inputs_flow(cp, flow_lpm, inlet_c):
    """The plate tool sets flow = heat_load_w / 1000 x flow_lpm_per_kw inside its box (heat 500 to 1500 W, 1.25 to 2.0 L/min per kW), so
    flow 0.625 to 3.0 L/min is reachable: heat_load_w = flow / 1.25 x 1000 at 1.25 per kW up to 1500 W, then 1500 W with the per-kW
    value raised. heat_load_w is only the flow-law input (the q line it sets is replaced by the table). Below 0.625 L/min the plate tool
    box refuses, so such a flow is refused here."""
    f = float(flow_lpm)
    heat = f / 1.25 * 1000.0
    lpm = 1.25
    if heat > 1500.0:
        heat, lpm = 1500.0, f / 1.5
    if not (500.0 - 1e-9 <= heat <= 1500.0 + 1e-9 and 1.25 - 1e-12 <= lpm <= 2.0 + 1e-12):
        raise SystemExit(f"refused: flow {flow_lpm} L/min is outside what the plate box reaches (0.625 to 3.0)")
    return dict(cp.P0_INPUTS, hotspot_ratio=1.0, heat_load_w=round(heat, 9), flow_lpm_per_kw=round(lpm, 9), inlet_c=float(inlet_c))


def h1_map(cp, q, rd, inlet_c):
    """H1 (8672 / 8690): local bulk T_b and h_eff on the 30 x 50 plate grid, with the guard; returns (h, tb, n_guarded)."""
    nx, ny = cp.NX, cp.NY
    xe = cp.X_EDGES
    tf = rd["face_temperature_c"]
    tout = rd["outlet_bulk_c_last_cell"]
    if len(tf) != nx or any(len(r) != ny for r in tf) or len(tout) != ny:
        raise SystemExit("refused: plate read shape")
    qmean = sum(map(sum, q)) / (nx * ny)
    tb = [[0.0] * ny for _ in range(nx)]
    h = [[None] * ny for _ in range(nx)]
    for j in range(ny):
        col = [q[i][j] * (xe[i + 1] - xe[i]) for i in range(nx)]
        total = sum(col)
        up = 0.0
        for i in range(nx):
            frac = (up + 0.5 * col[i]) / total if total > 0 else (i + 0.5) / nx
            tb[i][j] = inlet_c + (tout[j] - inlet_c) * frac
            up += col[i]
            dt = tf[i][j] - tb[i][j]
            if q[i][j] >= GUARD_Q_FRAC * qmean and dt >= GUARD_DT_K:
                h[i][j] = q[i][j] / dt
    good = [v for r in h for v in r if v is not None]
    if not good:
        raise SystemExit("refused: no unguarded plate cell for h_eff")
    face_mean = sum(good) / len(good)
    n_guard = 0
    for j in range(ny):
        cg = [h[i][j] for i in range(nx) if h[i][j] is not None]
        fill = sum(cg) / len(cg) if cg else face_mean
        for i in range(nx):
            if h[i][j] is None:
                h[i][j] = fill
                n_guard += 1
    return h, tb, n_guard


#: REV 4 J1: the 5 die-top probe sites, die-centred mm, from probe_nodes.py 7da1ba18 (infra 8504, PROBES_SHA 264f80c8) by the 8325 rule;
#: the centre site is under model-eval's KEEP or RELAX (my 8510); --probes "x,y;x,y;..." replaces them when that is ruled
PROBE_SITES_MM = [(0.0, 0.0), (5.0, 8.0), (-8.0, 5.0), (-8.0, -6.0), (6.0, -8.0)]  # REV 6: centre (0, 0) per model-eval R2 ruling (my 8510)


def probe_series(v3, a, case_dir, sites):
    """{"t_s": [...], "sites_mm": sites, "t_c": [[...] per site]}: the die-top node temperature at every solver step, from the deck's own
    probe columns (value: temperature at node N); refuses when a site is not one probe node."""
    import re

    cols, rows = v3.read_scalars(case_dir)
    xy = a._node_xy_mm(case_dir)
    probe_cols = {}
    for i, c in enumerate(cols):
        m = re.search(r"node\s+(\d+)", c) if c.startswith("value: temperature at node") else None
        if m:
            probe_cols[xy.get(int(m.group(1)))] = i
    out = {"t_s": [r[0] for r in rows], "sites_mm": [list(s) for s in sites], "t_c": []}
    for s in sites:
        key = (round(float(s[0]), 6), round(float(s[1]), 6))
        if key not in probe_cols:
            raise SystemExit(f"refused: probe site {s} is not a die-top probe node")
        out["t_c"].append([r[probe_cols[key]] - 273.15 for r in rows])
    return out


def write_plate_case(mc, cp, q, out, inputs, **kw):
    """c8b_plate.write_case_tabled with the design flow and inlet instead of the C8b flow law (same mapped-table edits)."""
    cp.check_map(q)
    p = cp.map_power_w(q)
    rec = mc.write_case(inputs, out, N_CHANNELS, **kw)
    d = mc.derived(inputs, N_CHANNELS, strip_share=kw.get("strip_share", False))
    old = f"q               uniform {d['heat_flux_w_m2']!r};"
    path = Path(out) / "system" / "solid" / "changeDictionaryDict"
    text = path.read_text()
    if text.count(old) != 1:
        raise SystemExit("refused: solid changeDictionaryDict has no single uniform q line")
    path.write_text(text.replace(old, cp.MAPPED_ENTRY))
    pts, vals = cp.table_texts(q)
    for bd in cp.BD_DIRS:
        (Path(out) / bd / "0").mkdir(parents=True, exist_ok=True)
        (Path(out) / bd / "points").write_text(pts)
        (Path(out) / bd / "0" / "q").write_text(vals)
    (Path(out) / cp.QMAP_FILE).write_text(json.dumps({"q_w_m2": q, "map_w": p, "x_edges_mm": cp.X_EDGES, "y_edges_mm": cp.Y_EDGES}) + "\n")
    return rec, p


def plate_one(run, mods, cp, cr, jid, q, inputs, dp, mode, resolution):
    mc, analysis, domain, openfoam = mods
    d, name = run.out / "work" / jid, f"cpl-{jid.lower()}"[:100]
    rec = {"job": jid, "mode": mode, "inlet_dp_pa": dp, "n_channels": N_CHANNELS, "resolution": resolution, "inputs": inputs}
    try:
        case_rec, p_map = write_plate_case(mc, cp, q, d, inputs, resolution=resolution, inlet_dp_pa=dp, strip_share=True)
        rec.update(map_w=p_map, mesh=case_rec.get("mesh"),
                   input_mass_flow_kg_s=mc.derived(inputs, N_CHANNELS, strip_share=True)["mass_flow_kg_s"])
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
            pr = subprocess.run(["docker", "start", "-a", name], capture_output=True, timeout=PLATE_TIMEOUT_S)
            rec["exit"] = pr.returncode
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
        fo = {k: analysis._surface_value(d, k, "4000") for k in cr.FO}
        rd = cp.read_plate_tabled(mc, d)
        rec.update(fo={"4000": fo}, read=rd)
        rec["outcome"] = "SOLVED" if rec.get("exit") == 0 and rec["final_time"] == 4000.0 else "SOLVER_EXIT_NONZERO"
        lo, hi = domain.PG25_VALID_C
        solver_w = float(fo["enthalpyOut"]) + float(fo["enthalpyIn"])
        rec["energy"] = {"heat_check_rel": rd["diagnostics"]["heat_check_rel"], "solver_rel": (solver_w - p_map) / p_map}
        if rec["outcome"] == "SOLVED" and rd["fluid_t_max_c"] > hi:
            rec["outcome"] = "REFERENCE_INVALID"
        elif rec["outcome"] == "SOLVED" and not (abs(rec["energy"]["heat_check_rel"]) <= 0.01 and abs(rec["energy"]["solver_rel"]) <= 0.01):
            rec["outcome"] = "MAP_NOT_APPLIED"
    except Exception as exc:  # noqa: BLE001
        rec.update(outcome="READ_FAILED", reasons=[f"{type(exc).__name__}: {exc}"[:300]])
    shutil.rmtree(d, ignore_errors=True)
    run.write(rec)
    return rec


def plate_chain(run, mods, cp, cr, tag, q, inputs, final_res):
    """A (rev1), s0, s1 at r1, then the final at final_res; the dp search as C3 / C8b. Returns the final record or None."""
    if not SPLIT[0]:  # REV 2 (C9 YES 8902, model-eval 8782): the flow split is dropped: ONE equal-velocity (rev1) plate solve at final_res
        f = plate_one(run, mods, cp, cr, f"{tag}-A", q, inputs, None, "rev1", final_res)
        return f if f.get("outcome") == "SOLVED" else None
    a = plate_one(run, mods, cp, cr, f"{tag}-A", q, inputs, None, "rev1", 1.0)
    dp = (a.get("read") or {}).get("pressure_drop_pa")
    if a.get("outcome") != "SOLVED" or not isinstance(dp, float) or not dp > 0:
        return None
    m_in = a["input_mass_flow_kg_s"]
    for step in ("s0", "s1"):
        r = plate_one(run, mods, cp, cr, f"{tag}-{step}", q, inputs, dp, "rev2", 1.0)
        mm = ((r.get("fo") or {}).get("4000") or {}).get("massIn")
        if r.get("outcome") != "SOLVED" or not isinstance(mm, float) or not math.isfinite(mm) or mm == 0.0:
            return None
        dp = dp * m_in / abs(mm)
    f = plate_one(run, mods, cp, cr, f"{tag}-final", q, inputs, dp, "rev2", final_res)
    return f if f.get("outcome") == "SOLVED" else None


def die(run, v3, a, hd, cr, cm, kind, jid, case, law, window, cmap, probes=False):
    d = run.out / "work" / jid
    rec = {"job": jid, "kind": kind}
    try:
        if kind == "transient":
            hd.write_transient_hmap(case, d, law, cmap)
        else:
            hd.write_steady_hmap(case, d, law, window, cmap)
    except SystemExit as e:
        rec.update(outcome="WRITE_REFUSED", reasons=[str(e)[:300]])
        run.write(rec)
        return rec
    state, rc, wall = cr.elmer(run, d, f"cpl-{jid.lower()}", 3600)
    rec.update(state=state, exit=rc, wall_s=wall)
    try:
        ref = v3.reference_status(d, log_path=d / "solver.log")
    except Exception as e:  # noqa: BLE001
        ref = {"status": "REFERENCE_INVALID", "reason": f"{type(e).__name__}: {e}"[:200]}
    rec["reference"] = ref
    ok = state == "EXITED" and rc == 0 and ref.get("status") == "OK"
    rec["outcome"] = "SOLVED" if ok else ("FAILED_INFRA" if state.startswith("FAILED_INFRA") else
                                          "RUNAWAY" if ref.get("reason") == "thermal_runaway" else "NOT_SOLVED")
    if ok:
        try:
            if kind == "transient":
                rec["outputs"] = a.public_outputs(a.observe_stageA(d, log_path=d / "solver.log"))
                if probes:  # REV 4 J1: the 5 die-top probe series and the schedule knots (recorded only, never scored)
                    rec["probes"] = probe_series(v3, a, d, PROBE_SITES_MM)
                    rec["schedule_w"] = json.loads((d / "deck.json").read_text()).get("schedule_w")
            else:
                m = hd.flux_map_hmap(d, cm)  # REV 2: an h-map deck has 900 per-BC columns (C9 lesson, 8902)
                rec["q_w_m2"], rec["map_w"], rec["energy_rel"] = m["q_w_m2"], m["map_w"], m["energy_rel"]
        except (SystemExit, Exception) as e:  # noqa: BLE001
            rec.update(outcome="READ_REFUSED", reasons=[f"{type(e).__name__}: {e}"[:300]])
    run.write({k: v for k, v in rec.items() if k != "q_w_m2"})
    return rec


def one_design(run, ctx, dsg):
    v3, a, hd, cr, cm, cp, mods, law, window, final_res = ctx
    n, case = dsg["design"], dict(dsg["die_case"], coolant_c=float(dsg["inlet_c"]))
    inputs = plate_inputs_flow(cp, dsg["flow_lpm"], dsg["inlet_c"])
    cmap = hd.constant_map(H_PASS1, float(dsg["inlet_c"]))
    outs, guards = [], []
    rec_only = {"hmap_by_pass": [], "plate_by_pass": [], "reference_by_pass": [], "probes": None, "schedule_w": None,
                "rung_final": final_res, "mesh_level": 1, "host": socket.gethostname(), "elmer_image": cr.ELMER_IMAGE,
                "openfoam_image": mods[3].IMAGE, "inlet_c": float(dsg["inlet_c"]), "warm_start": False,
                "design_tags": {k: v for k, v in dsg.items() if k not in ("design", "die_case", "p_total_w", "inlet_c", "flow_lpm")}}  # REV 8 (v2 9865): no hidden-set names in code

    design_inputs = {k: dsg.get(k) for k in ("die_case", "p_total_w", "inlet_c", "flow_lpm")}  # REV 7 (registry-b 9733): inputs in the record

    def fail(msg):
        r = {"design": n, "verdict": msg, "inputs": design_inputs, "recorded_only": rec_only}
        run.write({"job": f"{n}-result", "outcome": msg, **r})
        return r

    prev_face = None
    npp = PLATE_PASSES[0]
    for k in range(1, npp + 2):  # REV 5: npp plate passes = npp + 1 die passes (default 2 = the ruled 3 die passes)
        rec_only["hmap_by_pass"].append({"h_w_m2_k": cmap["h"], "text_c": cmap["text"]})  # J7: the map handed to the die, this pass
        t = die(run, v3, a, hd, cr, cm, "transient", f"{n}-p{k}-transient", case, law, window, cmap, probes=k == npp + 1)
        rec_only["reference_by_pass"].append(t.get("reference"))
        if t["outcome"] != "SOLVED":
            return fail(f"PASS {k} TRANSIENT {t['outcome']}")
        outs.append(t["outputs"])
        if k == npp + 1:
            rec_only["probes"], rec_only["schedule_w"] = t.get("probes"), t.get("schedule_w")
            break
        s = die(run, v3, a, hd, cr, cm, "steady", f"{n}-p{k}-steady", case, law, window, cmap)
        if s["outcome"] != "SOLVED":
            return fail(f"PASS {k} STEADY {s['outcome']}")
        f = plate_chain(run, mods, cp, cr, f"{n}-p{k}-plate", s["q_w_m2"], inputs, final_res)
        if f is None:
            return fail(f"PASS {k} PLATE NOT SOLVED")
        rd = f["read"]
        face = rd["face_temperature_c"]
        change = None if prev_face is None else max(abs(face[i][j] - prev_face[i][j]) for i in range(cp.NX) for j in range(cp.NY))
        prev_face = face
        rec_only["plate_by_pass"].append({"outlet_bulk_c_plate": rd.get("outlet_bulk_c_plate"), "inlet_c": float(dsg["inlet_c"]),
                                          "outlet_bulk_c_last_cell": rd.get("outlet_bulk_c_last_cell"),
                                          "pressure_drop_pa": rd.get("pressure_drop_pa"), "face_temperature_c": face,
                                          "face_change_from_last_pass_k": change, "map_w": f.get("map_w"),
                                          "wall_s": f.get("wall_s"), "energy": f.get("energy")})
        h, tb, ng = h1_map(cp, s["q_w_m2"], rd, float(dsg["inlet_c"]))
        guards.append(ng)
        cmap = hd.plate_to_cells(h, tb, cp.X_EDGES, cp.Y_EDGES)
    moves = ({o: (outs[-1][o] - outs[-2][o]) / U[o] for o in U if isinstance(outs[-1].get(o), float) and isinstance(outs[-2].get(o), float)}
             if npp >= 2 else {})
    conv = len(moves) == len(U) and all(abs(v) < CONV_FRAC for v in moves.values())
    verdict = ("CONVERGED" if conv else "NOT_CONVERGED") if npp >= 2 else "ONE_PLATE_PASS_NO_CHECK"
    rec_only["pass_count"] = npp + 1
    res = {"design": n, "verdict": verdict, "inputs": design_inputs, "outputs": outs[-1], "outputs_by_pass": outs, "moves_u_last_two": moves,
           "guarded_cells_by_pass": guards, "recorded_only": rec_only}
    run.write({"job": f"{n}-result", "outcome": verdict, **res})  # REV 4: Run.write prints rec outcome (the C9 crash, 8848)
    return res


def main(argv):
    args = dict(zip(argv[1::2], argv[2::2]))
    need = ("--c8b", "--hmap", "--repo", "--deck-dir", "--stagea", "--law", "--designs", "--window", "--out", "--memory-gib")
    if any(k not in args for k in need):
        print(__doc__)
        return 2
    sys.path.insert(0, str(Path(args["--c8b"]).resolve()))
    sys.path.insert(0, str(Path(args["--hmap"]).resolve()))
    import c8b_deck
    import c8b_map as cm
    import c8b_plate as cp
    import c8b_r as cr
    import hmap_deck as hd

    window = args["--window"]
    if window not in c8b_deck.WINDOWS:
        raise SystemExit("refused: --window must be ruled (8695)")
    final_res = {"r1": 1.0, "r141": math.sqrt(2.0)}[args.get("--rung", "r1")]
    SPLIT[0] = args.get("--split", "no") == "yes"
    PLATE_PASSES[0] = int(args.get("--plate-passes", "2"))
    if "--u-file" not in args:  # REV 9: the convergence scales are a kit argument, refused when absent
        raise SystemExit("refused: --u-file FILE:SHA (JSON {output: scale}) is required for the convergence rule")
    uf, uw = args["--u-file"].rsplit(":", 1)
    if sha(Path(uf).read_bytes()) != uw:
        raise SystemExit("refused: --u-file sha differs")
    U.update({k: float(v) for k, v in json.loads(Path(uf).read_text()).items()})
    if not U or any(not v > 0 for v in U.values()):
        raise SystemExit("refused: --u-file needs at least one positive scale")
    if PLATE_PASSES[0] not in (1, 2):
        raise SystemExit("refused: --plate-passes must be 1 or 2")
    if "--probes" in args:  # REV 4: the ruled probe sites (model-eval KEEP or RELAX on 8510), die-centred mm
        PROBE_SITES_MM[:] = [tuple(float(v) for v in p.split(",")) for p in args["--probes"].split(";")]
        if len(PROBE_SITES_MM) != 5:
            raise SystemExit("refused: --probes needs 5 sites")
    out = Path(args["--out"])
    if out.exists():
        raise SystemExit("refused: OUT exists")
    law = str(pinned(args["--law"]))
    designs = json.loads(pinned(args["--designs"]).read_text())["designs"]
    if "--only" in args:  # REV 3: run named designs only (the smoke: S000)
        only = set(args["--only"].split(","))
        designs = [dsg for dsg in designs if dsg["design"] in only]
        if len(designs) != len(only):
            raise SystemExit("refused: --only names a design that is not in the designs file")
    a = c8b_deck.load(args["--deck-dir"], args["--stagea"])
    hd.bind(c8b_deck)
    v3 = a._v3()
    sys.path.insert(0, str(Path(args["--repo"]).resolve()))
    from carbon.cold_plate import analysis, domain, multichannel, openfoam
    if sha(Path(multichannel.__file__).read_bytes())[:16] != "38f307371b49ceaf":
        raise SystemExit("refused: multichannel.py is not REV 3 38f30737")
    for dsg in designs:  # refuse a bad design before any solve
        plate_inputs_flow(cp, dsg["flow_lpm"], dsg["inlet_c"])
    (out / "work").mkdir(parents=True)
    run = cr.Run(out, int(args["--memory-gib"]))
    ctx = (v3, a, hd, cr, cm, cp, (multichannel, analysis, domain, openfoam), law, window, final_res)
    print(f"{stamp()} START coupled window {window} final rung {args.get('--rung', 'r1')} designs {len(designs)}", flush=True)
    with ThreadPoolExecutor(int(args.get("--lanes", 4))) as ex:
        res = list(ex.map(lambda dsg: one_design(run, ctx, dsg), designs))
    for r in res:
        print(f"{stamp()} DESIGN {r['design']} {r['verdict']} " + json.dumps(r.get("moves_u_last_two", {}), sort_keys=True), flush=True)
    print(f"{stamp()} COUPLED DONE converged {sum(1 for r in res if r['verdict'] == 'CONVERGED')} of {len(res)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
