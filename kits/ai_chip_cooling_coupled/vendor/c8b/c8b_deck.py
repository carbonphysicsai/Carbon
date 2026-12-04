"""AI CHIP COOLING C8b DIE DECKS (25 Nov 2026). WRAPS the pinned Stage A deck f02_deck_stageA.py
(44d3095a) and the pinned v3 deck (b73a642f); edits neither file. Writes decks only: the solve runs on a Linux host.

THREE DECKS per design (each built in OUT.partial and renamed when complete):
  write_transient(case, OUT, law)   the UNCHANGED Stage A transient deck (write_case_stageA): its scalars give the transient time-mean and
                                    peak of the die-top maximum for the steady gate, and its outputs for the reproduce check.
  write_eob(case, OUT, law)         END-OF-BURST ARM (report only): the same transient deck with the time-step list CUT at the burst end
                                    we (we is a step boundary of the deck's own grid: resolve_stageA puts every knot on one). The final
                                    VTU (v3 Solver 3, After Simulation) is then the state at t = we. Causal: the steps up to we are the
                                    same steps, so nothing before we changes. WORKING DECISION: this replaces Output
                                    Intervals, whose per-block semantics in this Elmer image I have not read; the reproduce check
                                    below tests the cut deck against an unchanged TRAIN v1 record on the outputs it carries.
  write_steady(case, OUT, law, window)  M1 VERDICT MAP: v3.write_case(steady=True) (Steady State, Umfpack, the v3 pinned steady mode)
                                    with the Stage A per-cell die-top BCs, each a CONSTANT Heat Flux = the cell's time-mean of the Stage A
                                    tabled source over `window`: "burst" = ws to we of the case (the upper case)
                                    or "horizon" = 0 to 120 s (base 7.9 W included in both). Same physics: production k(T), cp(T)
                                    tables and the signed leakage law f3eefda9, Robin h and coolant as the case has them.
REV 2 (25 Nov, deck selftest FAIL 21 of 24, nothing solved): CUT_TOL_S 1e-6 -> 1e-9 (see the constant).
REPRODUCE CHECK (0.1 U): eob_outputs(cut deck of an unchanged TRAIN v1 row) vs the record: end_of_burst_c and peak_burst_c within
0.1 U each (public kit copy: the scale value is not public and is not in this file).
THE BOUND IS NOT EXACT: k(T) tables and the T-dependent leakage source make the die nonlinear; kform() prints what the deck uses.
"""

import hashlib
import json
import math
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGEA_SHA = "44d3095a95d08f1561f238deb0ec43d26da8f78a499f70c896c5f2e28a0ceb0e"
C8B_LABEL = "carbon.joint.c8b.deck.v1"
CUT_TOL_S = 1e-9  # REV 2: was 1e-6 = the v3 pulse-edge eps knot width, so a burst window took the 1 us sliver step after we (deck selftest FAIL 21 of 24); float error of the step grid is about 1e-12

_M = {}


def refuse(msg):
    raise SystemExit(f"refused: {msg}")


def load(deck_dir, stagea_path):
    """Load the pinned Stage A module (sha-checked) and its pinned decks (its own load_pinned sha-checks the 4 v3-family files)."""
    import importlib.util
    import sys

    raw = Path(stagea_path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != STAGEA_SHA:
        refuse("f02_deck_stageA.py is not 44d3095a")
    # as stageA_run.load_decks (A3): exec the sha-checked bytes, registered under its own name
    spec = importlib.util.spec_from_loader("f02_deck_stageA", loader=None, origin=str(stagea_path))
    a = importlib.util.module_from_spec(spec)
    a.__file__ = str(Path(stagea_path).resolve())
    sys.modules["f02_deck_stageA"] = a
    exec(compile(raw, str(stagea_path), "exec"), a.__dict__)  # noqa: S102 - bytes sha-checked above
    a.load_pinned(deck_dir)
    _M["a"] = a
    return a


def _a():
    if "a" not in _M:
        refuse("call load(deck_dir, stagea_path) first")
    return _M["a"]


def _law(path):
    a = _a()
    leak = a._D["f02_deck_v31"].load_v31_law(path)
    if leak["sha256"] != "sha256:" + a.LAW_SHA256:
        refuse("law_not_f3eefda9")
    return leak


def kform():
    """What conductivity the deck uses per layer: a constant or a T table (then the max-principle bound is NOT exact)."""
    v3 = _a()._v3()
    mats, label = v3.resolve_materials(None, production=True, test_mode=False)
    out = {n: ("T table, %d knots" % len(mats[n]["k"])) if v3.is_table(mats[n]["k"]) else ("constant %r" % mats[n]["k"]) for n in v3.NAMES}
    return {"tables": label, "k": out, "leakage": "T-dependent volumetric source in the die (law f3eefda9)",
            "k_is_t_table": any(v3.is_table(mats[n]["k"]) for n in v3.NAMES),
            "bound_exact": False}  # never exact here: the leakage source depends on T even when every k is constant


def write_transient(case, out, law):
    a = _a()
    meta = a.write_case_stageA(case, out, leakage_path=law)
    _tag(out, "transient")
    return meta


def write_eob(case, out, law):
    """The Stage A transient deck with the step list cut at we (module docstring)."""
    a = _a()
    out = Path(out)
    tmp = out.with_name(out.name + ".partial")
    if out.exists() or tmp.exists():
        refuse("eob_out_exists")
    a.write_case_stageA(case, tmp, leakage_path=law)
    try:
        r = a.resolve_stageA(case)
        we = r["window"][1]
        sizes, intervals = a.time_steps_events(r["events"], 1.0)
        t, keep = 0.0, None
        for k, (s, n) in enumerate(zip(sizes, intervals)):
            t += s * n
            if abs(t - we) <= CUT_TOL_S:
                keep = k + 1
                break
        if keep is None:
            refuse("burst_end_is_not_a_block_boundary")
        old = (f"  Timestep Sizes({len(sizes)}) = {' '.join(repr(s) for s in sizes)}\n"
               f"  Timestep Intervals({len(intervals)}) = {' '.join(str(n) for n in intervals)}\n")
        new = (f"  Timestep Sizes({keep}) = {' '.join(repr(s) for s in sizes[:keep])}\n"
               f"  Timestep Intervals({keep}) = {' '.join(str(n) for n in intervals[:keep])}\n")
        p = tmp / "case.sif"
        text = p.read_text()
        if text.count(old) != 1:
            refuse("eob_timestep_lines_not_found_exactly_once")
        p.write_text(text.replace(old, new))
        meta = json.loads((tmp / "deck.json").read_text())
        meta["steps"] = sum(intervals[:keep])
        meta["c8b"] = {"label": C8B_LABEL, "kind": "eob", "cut_at_s": we, "cut_blocks": keep, "blocks_full": len(sizes)}
        (tmp / "deck.json").write_text(json.dumps(meta, indent=1) + "\n")
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    tmp.rename(out)
    return meta


WINDOWS = ("horizon", "burst")  # which window is ruled; no default


def _sched_integral(knots, lo, hi):
    """Exact integral of piecewise-linear knots over [lo, hi]."""
    a = _a()
    tot = 0.0
    pts = sorted({lo, hi, *(t for t, _ in knots if lo < t < hi)})
    for t0, t1 in zip(pts, pts[1:]):
        tot += (t1 - t0) * (a.pwl(knots, t0) + a.pwl(knots, t1)) / 2
    return tot


def mean_cell_flux(case, window, level=1):
    """{cell: q_mean W/m2}: the time-mean over `window` of the Stage A tabled source (exact on the deck's own step grid: sum of q_n dt_n
    over the steps inside the window / its length; "horizon" = 0 to 120 s, "burst" = ws to we of the case, both step boundaries), and
    the mean power W both from the cells and from the schedule (the selftest checks they agree)."""
    if window not in WINDOWS:
        refuse(f"window {window!r} is not one of {WINDOWS}")
    a = _a()
    v3 = a._v3()
    r = a.resolve_stageA(case)
    sizes, intervals = a.time_steps_events(r["events"], 1.0)
    times = a.step_times(sizes, intervals)
    if abs(times[-1] - v3.HORIZON_S) > CUT_TOL_S:
        refuse("step grid does not end at the horizon")
    lo, hi = (0.0, times[-1]) if window == "horizon" else tuple(r["window"])
    starts = [0.0, *times[:-1]]
    for edge in (lo, hi):
        if edge > 0 and not any(abs(t - edge) <= CUT_TOL_S for t in times):
            refuse(f"window edge {edge} is not a step boundary")
    inside = [k for k, (t0, t1) in enumerate(zip(starts, times)) if t0 >= lo - CUT_TOL_S and t1 <= hi + CUT_TOL_S]
    span = hi - lo
    q = a.cell_flux(r["spots"], level, times)
    qm = {c: sum(row[k] * (times[k] - starts[k]) for k in inside) / span for c, row in q.items()}
    qm = {c: v for c, v in qm.items() if v != 0.0}
    cell_m2 = (a.cell_mm(level) * 1e-3) ** 2
    p_sched = _sched_integral(r["total_knots"], lo, hi) / span
    return qm, {"window": window, "window_s": [lo, hi], "mean_power_w_cells": sum(qm.values()) * cell_m2,
                "mean_power_w_schedule": p_sched, "cells_with_flux": len(qm)}


def _const_bcs(qm, level):
    a = _a()
    n = a.cells_per_side(level)
    parts = []
    for c in range(n * n):
        i, j = c % n, c // n
        lines = [f"Boundary Condition {2 + c}", f"  Target Boundaries(1) = {2 + c}", f'  Name = "die top cell {i} {j}"',
                 f"  {a.TOP_MASK} = Logical True"]
        if c in qm:
            lines.append(f"  Heat Flux = {float(qm[c])!r}")
        lines += ["End", ""]
        parts.append("\n".join(lines))
    return "".join(parts)


def write_steady(case, out, law, window, level=1):
    """M1: the steady verdict deck (module docstring). The four Stage A sif edits are made against the v3 STEADY sif (no time-step
    lines; the v3 steady tail carries the constant v3 BASE_W on its two patches, which the per-cell BCs replace)."""
    a = _a()
    v3 = a._v3()
    leak = _law(law)
    r = a.resolve_stageA(case)
    qm, stats = mean_cell_flux(case, window, level)
    out = Path(out)
    tmp = out.with_name(out.name + ".partial")
    if out.exists() or tmp.exists():
        refuse("steady_out_exists")
    try:
        carrier = r["carrier"]
        meta = v3.write_case(carrier, tmp, level=level, steady=True, production=True, leakage=leak)
        a.retag_top_cells(tmp, level)
        p = tmp / "case.sif"
        text = p.read_text()
        if "Simulation Type = Steady State" not in text or "Timestep Sizes" in text:
            refuse("v3 steady sif not as read")
        tim = carrier["tim_thickness_mm"]
        z = round(v3.LAYERS["copper"][1] + tim + v3.LAYERS["die"][1], 9) * v3.MM
        old_p = f"  Save Coordinates(2,3) = {-v3.PATCH_X * v3.MM!r} 0.0 {z!r} {v3.PATCH_X * v3.MM!r} 0.0 {z!r}\n"
        probes = a.probe_points(z, level)
        rows = [f"{float(x)!r} {float(y)!r} {float(pz)!r}" for x, y, pz in probes]
        new_p = f"  Save Coordinates({len(rows)},3) = {rows[0]}\n" + "".join(f"    {row}\n" for row in rows[1:])
        text = a._replace_once(text, old_p, new_p, "steady_save_coordinates")
        old_m = "  Variable 2 = Temperature\n  Operator 2 = boundary max\n"
        text = a._replace_once(text, old_m, old_m + f"  Mask Name 2 = String {a.TOP_MASK}\n", "steady_top_max")
        old_i = "  Variable 3 = Temperature\n  Operator 3 = boundary int\n"
        text = a._replace_once(text, old_i, old_i + f"  Mask Name 3 = String {a.UNDERSIDE_INT_MASK}\n", "steady_underside_int")
        old_u = 'Boundary Condition 1\n  Target Boundaries(1) = 1\n  Name = "underside"\n'
        text = a._replace_once(text, old_u, old_u + f"  {a.UNDERSIDE_INT_MASK} = Logical True\n", "steady_underside_bc")
        sched = [(0, v3.BASE_W), (v3.HORIZON_S, v3.BASE_W)]
        left = carrier["left_source_fraction"]
        area = (2 * v3.PATCH_HALF * v3.MM) ** 2
        old_tail = (v3._bc(2, "left patch", 2, flux=[(t, left * pw / area) for t, pw in sched])
                    + v3._bc(3, "right patch", 3, flux=[(t, (1 - left) * pw / area) for t, pw in sched])
                    + v3._bc(4, "die top", 4))
        if text.count("Boundary Condition 2\n") != 1 or not text.endswith(old_tail):
            refuse("steady_tail_not_the_v3_steady_tail")
        text = text[: -len(old_tail)] + _const_bcs(qm, level)
        p.write_text(text)
        meta["case"] = r["case"]
        meta["c8b"] = {"label": C8B_LABEL, "kind": "steady_mean", **stats,
                       "probe_n": len(probes), "top_max_mask": a.TOP_MASK, "stagea_sha": STAGEA_SHA}
        (tmp / "deck.json").write_text(json.dumps(meta, indent=1) + "\n")
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    tmp.rename(out)
    return meta


def _tag(out, kind):
    p = Path(out) / "deck.json"
    meta = json.loads(p.read_text())
    meta["c8b"] = {"label": C8B_LABEL, "kind": kind}
    p.write_text(json.dumps(meta, indent=1) + "\n")


def _scalars(case_dir):
    v3 = _a()._v3()
    cols, rows = v3.read_scalars(case_dir)
    if not rows:
        refuse("scalars empty")
    i_top = [i for i, c in enumerate(cols) if c.startswith("boundary max")]
    if len(i_top) != 1:
        refuse("top max column count")
    return cols, rows, i_top[0]


def transient_top_stats(case_dir):
    """Time-mean (trapezoid over the solver rows, from t = 0 at the start state) and peak of the die-top maximum, C."""
    meta = json.loads(Path(case_dir, "deck.json").read_text())
    _, rows, i = _scalars(case_dir)
    t0, y0 = 0.0, meta["case"]["initial_c"]
    acc = 0.0
    for r in rows:
        y = r[i] - 273.15
        acc += (r[0] - t0) * (y0 + y) / 2
        t0, y0 = r[0], y
    return {"time_mean_top_c": acc / t0, "peak_top_c": max(r[i] for r in rows) - 273.15, "t_end_s": t0}


def eob_outputs(case_dir):
    """end_of_burst_c (last row, which must sit at we) and peak_burst_c (max over [ws, we]) of a cut deck, C."""
    a = _a()
    meta = json.loads(Path(case_dir, "deck.json").read_text())
    if (meta.get("c8b") or {}).get("kind") != "eob":
        refuse("not an eob deck")
    ws, we = meta["stage_a"]["burst_window_s"]
    _, rows, i = _scalars(case_dir)
    if abs(rows[-1][0] - we) > a.TIME_TOL_S:
        refuse("last row is not at we")
    inside = [r[i] - 273.15 for r in rows if ws - a.TIME_TOL_S <= r[0] <= we + a.TIME_TOL_S]
    return {"end_of_burst_c": rows[-1][i] - 273.15, "peak_burst_c": max(inside)}


def steady_top_c(case_dir):
    _, rows, i = _scalars(case_dir)
    return rows[-1][i] - 273.15


def finite(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
