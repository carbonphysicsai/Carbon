"""AI CHIP COOLING, STAGE A deck (Sat 21 Nov 2026): the pinned BT 3.0 deck with ONE change, the heat source.

PUBLIC SYNTHETIC PROBE MATERIAL ONLY (the Stage A plan). Never exam material, never a registered value.

WHAT IS KEPT (imported UNCHANGED from the pinned deck set 56e8579e, every file sha-checked against PINS before its bytes run):
- f02_deck_v3 (b73a642f): geometry (Si die 20 x 20 x 0.5 mm, TIM 20 x 20 x t_TIM, Cu 30 x 30 x 2 mm), the structured hex mesh and its
  levels, the SIGNED production k(T) / cp(T) tables, the transient + nonlinear solver settings, the uniform single-phase Robin underside
  (h_w_m2_k, coolant_c: the 3.0 path, NO boiling curve), schedule_v3 (the pulse shape), LIMIT_C, observe_v3 / reference_status (the
  log-checked nonlinear convergence and the thermal-runaway rule) and read_scalars. The deck is written by v3.write_case itself
  (production tables, the leakage law in the die) and then edited at three exact-once points, as f02_deck_v32._patch edits it.
- f02_deck_v31 (4e321910): load_v31_law, the signed BT 3.1 law f3eefda9 (OWNER-BT31-LAW-ANCHOR-SIGNED-01), the same law BT 3.2 uses.
- f02_deck_v32 is NOT used (Stage A has no boiling curve). Only its base (idle) power value 7.90 W is copied here (STAGEA_BASE_W, record
  OWNER-BT32-BOX-B1T3-SIGNED-01); the selftest asserts it equals f02_deck_v32.V32_BASE_W.

THE CHANGE (REV3, 21 Nov: option A "TABLE THE SOURCE"): the two fixed 8 x 8 mm top patches (BC 2 / BC 3, each a "Heat
Flux = Variable Time" table) become K moving square spots, written with THE SAME MECHANISM: the die top is split into its mesh cells (level
L: n = 20 L cells per side of h = 1 / L mm; 400 at level 1, 1,600 at level 2), each cell is its own boundary (the die-top quads of v3's own
mesh writer re-tagged 2 + j n + i from their centroids; every cell exactly one quad) and its own Boundary Condition with

    Heat Flux = Variable Time
      Real
        t_n  q_n          (one knot per solver step end; constant runs collapsed; a cell no spot touches has no table)
      End

q_n = sum over spots of [the spot's EXACT time-average power over the step (t_{n-1}, t_n]] x [the overlap of the SHARP spot square, centred
at its step-MIDPOINT position, with the cell] / side^2 / cell area. The solver evaluates the boundary flux at t_n, where the table holds
exactly q_n, so every step injects exactly the integral of the spots' power over that step (sum of overlaps = side^2 for a spot on the die:
the selftest proves it per step). The tables are built on the deck's OWN time grid of each rung (every step boundary, which already
contains every schedule event and the 5 fixed times). The die-top maximum column is SaveScalars' "boundary max" over the BCs carrying
"Die Top Max = Logical True" (Mask Name 2: the BT 3.2 "Underside Max" mask pattern), so no per-cell "boundary int" columns are written.
WHY REV3: the REV1 / REV2 MATC flux was evaluated per node per nonlinear iteration: the A3 smoke s1 (2,857-character expression, level 1)
spent ~3.7 s per nonlinear iteration (1-iteration steps ~3.7-4.0 s, 2-iteration steps ~7.4-7.8 s; the once-per-step probe SaveScalars
~0.2 s at most) and reached t = 28.1 s of 120 s in 3,600 s, where BT 3.2's Variable Time patches run the whole primary in 18-32 min.
NOT bit-equal to v3 at K = 2: v3's patch tables are point values of the schedule at the knots (linear between), the cells carry step
averages (identical on flat parts, they differ inside a ramp step by O(dt)); per patch the cell set is v3's patch quads exactly.

REV4 (box-2 s1: the tabled solve ran in 748 s and wrote mesh/final_t0001.vtu, but the smoke energy check died on a bare StopIteration in
v3.energy_balance): v3's UNMASKED "boundary int" operator writes ONE COLUMN PER BC (s1: 400 columns "over bc 2" .. "over bc 401", none
"over bc 1"; scalars.dat 117 MB), so v3's "bc 1" lookup could never match. The deck now masks that operator (SaveScalars Variable 3,
Mask Name 3 = "Underside Int", flagged on BC 1 only; the v32 mask pattern): ONE column, named by its mask. smoke_energy_balance requires
EXACTLY one boundary-int column, the masked one, and the final VTU where Elmer writes it (mesh/final_t*.vtu; v3.stored_energy_j's glob
is recursive and finds it there), or refuses with a TYPED code (energy_underside_integral_columns_*, energy_final_vtu_count_*). It also
reports heat_in_tables_j: the written tables summed on the solver's own step grid (what the solver is given) vs the schedule integral.
A solver-INTEGRATED applied-flux column does not exist in this toolchain: "Heat Flux" is a BC keyword, not a field, and SaveScalars
integrates fields (v3 integrates only Temperature); the balance's solver side is stored energy (final VTU) + Robin out.

EACH SPOT k: side s_k, straight path (x0, y0) -> (x1, y1) (mm, die-centred), constant speed during its burst window, power P_k(t) =
the deck's own schedule_v3 shape (on_time_s, ramp_fraction, pulses, gap_s shared by all spots) with peak_w = the spot's peak_w and the
base (idle) power split over the spots in proportion to their peak (v3 splits base and peak by left_source_fraction the same way; with
K = 2 fixed spots at the v3 patches this IS v3's split). All spots share the burst window unless start_offset_s is given (shifts that
spot's schedule and travel). The spot sits at (x0, y0) before its window and at (x1, y1) after its travel ends. The designs keep
|centre| + s/2 + EDGE_MARGIN_MM <= 10 mm (unchanged; the tabled source only needs the spot on the die).

OUTPUTS (observe_stageA, from the solved case dir; never a hidden value): state OK / RUNAWAY / REFERENCE_INVALID; on OK:
- peak_burst_c: die-top maximum ("boundary max" SaveScalars column, every solver step) over the burst window [ws, we];
- peak_top_c: the same over the whole horizon (v3);
- time_to_throttle_s: v3's first LIMIT_C (95 C) crossing, interpolated, typed "NOT_REACHED";
- hotspot: (x, y) mm of the hottest die-top probe at the 5 fixed times ws + f (we - ws), f = 0.2 .. 1.0 (each a solver step): REV3 the
  die-top NODES of the level ((n + 1)^2: 21 x 21 at level 1, 41 x 41 at level 2) written as the deck's own "Save Coordinates" (v3 line 962,
  the SaveScalars solver, scalars.dat columns "value: temperature at node N"); argmax over the probe columns of the row at that time (first maximum in probe
  order), reported as the coordinates of the node Elmer sampled (from mesh/mesh.nodes);
- end_of_burst_c: die-top maximum at t = we;
- recovery_s: v3's threshold_recovery_s (last upward to final downward crossing) at RECOVERY_THRESHOLD_C = 85.0 (the threshold the BT
  3.2 reference runner passes to observe_v32, bt32_ref_run.py line 305), typed "NOT_REACHED" / "NOT_RECOVERED".
RUNAWAY (a state, never a number): v3's reference_status "thermal_runaway" (leakage on: iterative-solver error exit after a strictly rising
nonlinear norm, or a step at the iteration limit), or observe_v3's out_of_property_range when the observed temperature left the LEAKAGE
LAW's range (280..500 K for f3eefda9). Leaving only a property table's range stays REFERENCE_INVALID out_of_property_range.

    load_pinned(DECK_DIR)                                   (once per process; sha-checks the 4 pinned files)
    write_case_stageA(case, OUT, leakage_path=LAW, level=1, dt_scale=1.0)
    observe_stageA(OUT, log_path=OUT/solver.log)

case = {"on_time_s", "ramp_fraction", "pulses", ["gap_s" iff pulses == 2], "h_w_m2_k", "coolant_c", "start_offset_c",
        "tim_thickness_mm", "spots": [{"side_mm", "x0_mm", "y0_mm", "x1_mm", "y1_mm", "speed_mm_s", "peak_w", ["start_offset_s"]}]}
"""

from __future__ import annotations

import bisect
import hashlib
import importlib.util
import itertools
import json
import math
import re
import shutil
import sys
from pathlib import Path

DECK_VERSION = "stageA.4"  # REV4: + the masked underside integral and the typed energy reader (REV3 decks are not observed here)
STAGE_A_LABEL = "JOINT_STAGE_A_PROBE"  # public synthetic probe deck; never exam material
#: the pinned deck set 56e8579e (BT32_REF_RUN_REV2_20261119/pins-56e8579e.json), byte for byte
PINS = {
    "f02_deck_v3.py": "b73a642f1aa2fcdeedc3877a7e919cc79c0b29e1802326320774a56800d6da8e",
    "f02_deck_v31.py": "4e321910d5b3649f474867b1d172063533ad8735ff4611f4ffb13abcdccd16cd",
    "f02_deck_v32.py": "1f07272418e1cd6d9a6f3f01ed192ecc9d991f5c600e3e84467de748aafde809",
    "f02_v3_production_tables.json": "240a6ea2d400d8159202b79114c01d48191c175ab714f431e7a4976e0697718c",
}
LAW_SHA256 = "f3eefda98fcadd0a14b3b1b57050a166a96c6a2e4fe66d8df49a037a5a42ae35"  # = f02_deck_v31.V31_LAW_SHA256
IMAGE = "sha256:fe8a5b1abebf56bbd9cd1aae2ee08f1825b2991abc0bb14b5be3fae26e6512ec"  # the pinned F02 image (bt32_ref_run.py IMAGE)
#: the 3.2 base (idle) power, W (f02_deck_v32.V32_BASE_W, record OWNER-BT32-BOX-B1T3-SIGNED-01); the TOTAL over all spots
STAGEA_BASE_W = 7.90
STAGEA_BASE_W_RECORD = "OWNER-BT32-BOX-B1T3-SIGNED-01 (f02_deck_v32.V32_BASE_W; asserted equal by the selftest)"

MAX_SPOTS = 4
DIE_HALF_MM = 10.0
EDGE_MARGIN_MM = 0.5  # kept (REV3): the designs keep |c| + s/2 + 0.5 <= 10 mm; the tabled source itself only needs the spot on the die
FIXED_FRACTIONS = (0.2, 0.4, 0.6, 0.8, 1.0)
TOP_MASK = "Die Top Max"  # REV3: the die-top maximum column = boundary max over the BCs carrying this keyword (v32 "Underside Max" pattern)
UNDERSIDE_INT_MASK = "Underside Int"  # REV4: ONE masked boundary int of T over the underside (the Robin loss), v32 mask pattern
PROBE_LAYOUT = "one_point_per_line"  # or "single_line": the smoke decides which the image reads (README)
RECOVERY_THRESHOLD_C = 85.0  # bt32_ref_run.py line 305: observe_v32(threshold_c=85.0, ...)
TIME_TOL_S = 1e-6  # bt32_ref_run.py STEP_TOL_S

#: rungs, limits: bt32_ref_run.py (H2) / (M), unchanged; Stage A uses STAGEA_RUNGS (plan section 1: primary + 2 refinement levels)
RUNG_MAP = {"primary": (1, 1.0), "mesh2": (2, 1.0), "dt0.5": (1, 0.5), "mesh3": (3, 1.0), "dt0.25": (1, 0.25)}
RUNG_TIMEOUT_S = {"primary": 3600, "mesh2": 28800, "dt0.5": 14400, "mesh3": 172800, "dt0.25": 28800}
RUNG_MEM_GIB = {"primary": 2, "mesh2": 2, "dt0.5": 2, "mesh3": 8, "dt0.25": 2}
STAGEA_RUNGS = ("primary", "mesh2", "dt0.5")

CASE_KEYS = {"on_time_s", "ramp_fraction", "pulses", "gap_s", "h_w_m2_k", "coolant_c", "start_offset_c", "tim_thickness_mm", "spots"}
CASE_REQUIRED = CASE_KEYS - {"gap_s"}
SPOT_KEYS = {"side_mm", "x0_mm", "y0_mm", "x1_mm", "y1_mm", "speed_mm_s", "peak_w", "start_offset_s"}
SPOT_REQUIRED = SPOT_KEYS - {"start_offset_s"}
STAGEA_OUTPUT_KEYS = ("state", "peak_burst_c", "peak_top_c", "time_to_throttle_s", "hotspot", "end_of_burst_c", "recovery_s")

_D: dict = {}


# --- the pinned decks ------------------------------------------------------------------------------------------------------------------


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def load_pinned(deck_dir, pins_path=None, *, with_v32=False):
    """Load f02_deck_v3 and f02_deck_v31 (and f02_deck_v32 only when asked: the selftest's 3.2-base comparison) from DECK_DIR, each
    from bytes whose sha256 is the pin (the runner's load_decks pattern). Refuses any other file. Returns {"v3", "v31", ["v32"]}."""
    deck_dir = Path(deck_dir).resolve()
    if pins_path is not None and json.loads(Path(pins_path).read_text()) != PINS:
        raise SystemExit("refused: the pins file is not the 56e8579e deck set")
    for name, want in PINS.items():
        if _sha((deck_dir / name).read_bytes()) != want:
            raise SystemExit(f"refused: {name} is not the pinned file")
    if str(deck_dir) not in sys.path:
        sys.path.insert(0, str(deck_dir))
    names = ("f02_deck_v3", "f02_deck_v31") + (("f02_deck_v32",) if with_v32 else ())
    for name in names:
        path = deck_dir / f"{name}.py"
        raw = path.read_bytes()
        if _sha(raw) != PINS[f"{name}.py"]:
            raise SystemExit(f"refused: {name}.py changed while loading")
        have = sys.modules.get(name)
        if have is not None:
            if getattr(have, "_stagea_sha", None) != PINS[f"{name}.py"] or getattr(have, "__file__", None) != str(path):
                raise SystemExit(f"refused: another {name} is already imported")
            _D[name] = have
            continue
        spec = importlib.util.spec_from_loader(name, loader=None, origin=str(path))
        mod = importlib.util.module_from_spec(spec)
        mod.__file__ = str(path)
        mod._stagea_sha = PINS[f"{name}.py"]
        sys.modules[name] = mod
        exec(compile(raw, str(path), "exec"), mod.__dict__)  # noqa: S102 - the bytes were sha-checked just above
        _D[name] = mod
    v3 = _D["f02_deck_v3"]
    if v3.TABLES_STATUS != "SIGNED":
        raise SystemExit("refused: the production property tables did not load as SIGNED")
    if _D["f02_deck_v31"].V31_LAW_SHA256 != LAW_SHA256:
        raise SystemExit("refused: the v31 law pin is not f3eefda9")
    out = {"v3": v3, "v31": _D["f02_deck_v31"]}
    if with_v32:
        out["v32"] = _D["f02_deck_v32"]
    return out


def _v3():
    if "f02_deck_v3" not in _D:
        raise SystemExit("refused: call load_pinned(DECK_DIR) first")
    return _D["f02_deck_v3"]


def _refuse(code):
    raise _v3().DeckRefused(code)


def _finite(x):
    return type(x) in (int, float) and not isinstance(x, bool) and math.isfinite(x)


# --- the source --------------------------------------------------------------------------------------------------------------------------


def cell_mm(level):
    """The die-top cell size at a mesh level (v3.mesh: h = 1 / level), refusing a level whose die-top grid is not uniform."""
    v3 = _v3()
    if type(level) is not int or level < 1:
        _refuse("level_invalid")
    h = 1.0 / level
    xs = v3._axis([-15.0, -10.0, -9.0, -1.0, 1.0, 9.0, 10.0, 15.0], h)
    ys = v3._axis([-15.0, -10.0, -4.0, 4.0, 10.0, 15.0], h)
    for axis in (xs, ys):
        die = [p for p in axis if -DIE_HALF_MM - 1e-9 <= p <= DIE_HALF_MM + 1e-9]
        if any(abs((b - a) - h) > 1e-9 for a, b in itertools.pairwise(die)):
            _refuse("die_top_grid_not_uniform")
    return h


def _shape(shared):
    """The v3 schedule_v3 knot times of the shared waveform, each marked base / peak (a sentinel peak tells them apart; the knot values
    of schedule_v3 are only ever its BASE_W or the peak)."""
    v3 = _v3()
    sentinel = v3.BASE_W + 1.0
    probe = {"peak_w": sentinel, "on_time_s": shared["on_time_s"], "ramp_fraction": shared["ramp_fraction"], "pulses": shared["pulses"]}
    if "gap_s" in shared:
        probe["gap_s"] = shared["gap_s"]
    knots = v3.schedule_v3(probe)
    marked = []
    for t, v in knots:
        if v == v3.BASE_W:
            marked.append((t, "base"))
        elif v == sentinel:
            marked.append((t, "peak"))
        else:
            _refuse("schedule_shape_unexpected")
    return marked


def _knots(marked, base_w, peak_w, offset):
    """One spot's piecewise-linear power knots: the shape at its base / peak, the inner knots shifted by its start offset."""
    v3 = _v3()
    inner = [(round(t + offset, 6), peak_w if m == "peak" else base_w) for t, m in marked if 0 < t < v3.HORIZON_S]
    if inner and inner[-1][0] >= v3.HORIZON_S:
        _refuse("waveform_beyond_horizon")
    return [(0, base_w), *inner, (v3.HORIZON_S, base_w)]


def pwl(knots, t):
    """The piecewise-linear value of knots at t (constant beyond the ends)."""
    if t <= knots[0][0]:
        return knots[0][1]
    for (a, pa), (b, pb) in itertools.pairwise(knots):
        if t <= b:
            return pa if b == a else pa + (pb - pa) * (t - a) / (b - a)
    return knots[-1][1]


def resolve_stageA(case):
    """The checked, resolved Stage A case (refuses with a typed DeckRefused code). Returns {"case", "carrier", "spots", "window",
    "fixed_times", "events", "total_knots"}; positions mm, times s, powers W."""
    v3 = _v3()
    if type(case) is not dict:
        _refuse("case_not_a_dict")
    unknown = set(case) - CASE_KEYS
    if unknown:
        _refuse(f"unknown_key:{sorted(unknown)[0]}")
    missing = CASE_REQUIRED - set(case)
    if missing:
        _refuse(f"missing_key:{sorted(missing)[0]}")
    spots_in = case["spots"]
    if type(spots_in) is not list or not 1 <= len(spots_in) <= MAX_SPOTS:
        _refuse("spot_count_invalid")
    for name in ("on_time_s", "ramp_fraction", "h_w_m2_k", "coolant_c", "start_offset_c", "tim_thickness_mm"):
        if not _finite(case[name]):
            _refuse(f"input_invalid:{name}")
    if not case["h_w_m2_k"] > 0 or not case["on_time_s"] > 0:
        _refuse("input_invalid:h_or_on_time")
    shared = {k: case[k] for k in ("on_time_s", "ramp_fraction", "pulses", "gap_s") if k in case}
    marked = _shape(shared)  # schedule_v3's own checks (waveform_invalid, waveform_beyond_horizon)
    peak_times = [t for t, m in marked if m == "peak"]
    pulse_end = max(peak_times)  # the end of the last pulse (the last knot at the peak)
    for s in spots_in:
        if type(s) is not dict:
            _refuse("spot_not_a_dict")
        if set(s) - SPOT_KEYS:
            _refuse(f"unknown_spot_key:{sorted(set(s) - SPOT_KEYS)[0]}")
        if SPOT_REQUIRED - set(s):
            _refuse(f"missing_spot_key:{sorted(SPOT_REQUIRED - set(s))[0]}")
        if not all(_finite(s[k]) for k in s):
            _refuse("spot_value_invalid")
    total_peak = sum(s["peak_w"] for s in spots_in)
    spots = []
    for s in spots_in:
        side = float(s["side_mm"])
        if not 0 < side <= 2 * (DIE_HALF_MM - EDGE_MARGIN_MM):
            _refuse("spot_side_invalid")
        if not s["peak_w"] > 0:
            _refuse("spot_power_invalid")
        if not s["speed_mm_s"] >= 0:
            _refuse("spot_speed_invalid")
        offset = float(s.get("start_offset_s", 0.0))
        if offset < 0 or round(offset, 6) != offset:
            _refuse("spot_start_offset_invalid")
        for c in (s["x0_mm"], s["y0_mm"], s["x1_mm"], s["y1_mm"]):
            if abs(c) + side / 2 + EDGE_MARGIN_MM > DIE_HALF_MM + 1e-9:
                _refuse("spot_off_die")
        base_w = STAGEA_BASE_W * s["peak_w"] / total_peak
        knots = _knots(marked, base_w, float(s["peak_w"]), offset)
        ws = round(v3.BURST_START_S + offset, 6)
        we = round(pulse_end + offset, 6)
        length = math.hypot(s["x1_mm"] - s["x0_mm"], s["y1_mm"] - s["y0_mm"])
        if length == 0:
            ta = tb = ws
        else:
            if s["speed_mm_s"] == 0 or length / s["speed_mm_s"] > (we - ws) + TIME_TOL_S:
                _refuse("spot_travel_exceeds_burst_window")
            ta, tb = ws, min(round(ws + length / s["speed_mm_s"], 6), we)
            if tb <= ta:
                _refuse("spot_travel_shorter_than_a_microsecond")
        spots.append({"side_mm": side, "x0_mm": float(s["x0_mm"]), "y0_mm": float(s["y0_mm"]), "x1_mm": float(s["x1_mm"]),
                      "y1_mm": float(s["y1_mm"]), "speed_mm_s": float(s["speed_mm_s"]), "peak_w": float(s["peak_w"]),
                      "base_w": base_w, "start_offset_s": offset, "window_s": [ws, we], "travel_s": [ta, tb], "knots_w": knots})
    ws_all = min(sp["window_s"][0] for sp in spots)
    we_all = max(sp["window_s"][1] for sp in spots)
    fixed = [round(ws_all + f * (we_all - ws_all), 6) for f in FIXED_FRACTIONS]
    events = {round(t, 6) for sp in spots for t, _ in sp["knots_w"] if 0 < t < v3.HORIZON_S}
    events |= {t for sp in spots for t in sp["travel_s"] if 0 < t < v3.HORIZON_S}
    events |= set(fixed)
    events = sorted(events)
    if max(events) + 10.0 > v3.HORIZON_S:
        _refuse("burst_too_late_for_the_horizon")
    times = sorted({t for sp in spots for t, _ in sp["knots_w"]})
    total = [(t, sum(pwl(sp["knots_w"], t) for sp in spots)) for t in times]
    carrier = {"peak_w": total_peak, "on_time_s": case["on_time_s"], "ramp_fraction": case["ramp_fraction"], "pulses": case["pulses"],
               "left_source_fraction": 0.5, "h_w_m2_k": case["h_w_m2_k"], "coolant_c": case["coolant_c"],
               "start_offset_c": case["start_offset_c"], "tim_thickness_mm": case["tim_thickness_mm"]}
    if "gap_s" in case:
        carrier["gap_s"] = case["gap_s"]
    carrier = v3.resolve_case(carrier)  # start_offset_invalid; initial_c = coolant + offset
    v3.check_tim_mm(carrier["tim_thickness_mm"])
    resolved = {**case, "initial_c": carrier["initial_c"], "spots": [dict(s) for s in spots_in]}
    return {"case": resolved, "carrier": carrier, "spots": spots, "window": [ws_all, we_all], "fixed_times": fixed, "events": events,
            "total_knots": total}


def time_steps_events(events, scale=1.0):
    """v3.time_steps with the event list given (the union of every spot's knots, travel ends and the fixed observation times) instead
    of one schedule's knots: the same 0.1 / 0.02 / 0.1 s plan, every event on a step boundary. Identical code otherwise."""
    v3 = _v3()
    events = sorted({round(t, 6) for t in events if 0 < t < v3.HORIZON_S})
    end = (max(events) + 10.0) if events else v3.BURST_START_S + 10.0
    plan = [(v3.BURST_START_S, 0.1), (end, 0.02), (v3.HORIZON_S, 0.1)]
    sizes, intervals, t = [], [], 0.0
    for stop, dt in plan:
        for s in [e for e in events if t < e < stop] + [stop]:
            span = s - t
            n = max(1, round(span / (dt * scale)))
            sizes.append(span / n)
            intervals.append(n)
            t = s
    return sizes, intervals


def step_times(sizes, intervals):
    """The deck's own solver output times t_1 .. t_N (cumulative sums of the step sizes, as the solver accumulates them)."""
    t, out = 0.0, []
    for s, n in zip(sizes, intervals):
        for _ in range(n):
            t += s
            out.append(t)
    return out


def cells_per_side(level):
    return int(round(2 * DIE_HALF_MM / cell_mm(level)))


def _cum_power(knots, times):
    """F(t) = integral_0^t of the piecewise-linear knots, exact, at each of the ascending times (stdlib)."""
    out, seg, i = [], 0.0, 0
    for t in times:
        while i + 1 < len(knots) and knots[i + 1][0] <= t:
            (a, pa), (b, pb) = knots[i], knots[i + 1]
            seg += (b - a) * (pa + pb) / 2
            i += 1
        if i + 1 < len(knots):
            (a, pa), (b, pb) = knots[i], knots[i + 1]
            p_t = pa if b == a else pa + (pb - pa) * (t - a) / (b - a)
            out.append(seg + (t - a) * (pa + p_t) / 2)
        else:
            a, pa = knots[-1]
            out.append(seg + (t - a) * pa)
    return out


def _overlaps_1d(c, half, h, n):
    """[(cell index, overlap mm)] of the segment [c - half, c + half] with the cells [-10 + i h, -10 + (i + 1) h], i = 0 .. n - 1."""
    lo, hi = c - half, c + half
    i0 = max(0, int(math.floor((lo + DIE_HALF_MM) / h)))
    i1 = min(n - 1, int(math.floor((hi + DIE_HALF_MM) / h)))
    out = []
    for i in range(i0, i1 + 1):
        a = -DIE_HALF_MM + i * h
        o = min(hi, a + h) - max(lo, a)
        if o > 0:
            out.append((i, o))
    return out


def cell_flux(spots, level, times):
    """REV3 THE TABLED SOURCE. {cell: [q_1 .. q_N]} (W/m2) on the die-top cell grid of the level (n x n cells of h = 1 / level mm; cell
    index = j * n + i, i along x, j along y, both from -10 mm), for the solver steps (t_{n-1}, t_n], t_0 = 0.
    QUADRATURE (fixed): q_n of a cell = sum over spots of [the spot's EXACT time-average power over the step] x [the overlap area of the
    SHARP spot square, centred at its position at the step MIDPOINT, with the cell] / side^2 / cell area. CONSERVATION: a spot inside the
    die overlaps the cells with total area side^2, so sum over cells of q_n x cell area x (t_n - t_{n-1}) = the exact integral of the spots'
    power over the step, for every step (the selftest proves it). Only cells a spot ever touches are returned (others carry no flux)."""
    h = cell_mm(level)
    n = cells_per_side(level)
    area_m2 = (h * 1e-3) ** 2
    nsteps = len(times)
    q = {}
    for sp in spots:
        f = _cum_power(sp["knots_w"], [0.0, *times])
        ta, tb = sp["travel_s"]
        half, side2 = sp["side_mm"] / 2, sp["side_mm"] ** 2
        prev = 0.0
        for k in range(nsteps):
            t1 = times[k]
            dt = t1 - prev
            avg = (f[k + 1] - f[k]) / dt if dt > 0 else 0.0
            mid = (prev + t1) / 2
            prev = t1
            if avg == 0.0:
                continue
            frac = min(1.0, max(0.0, (mid - ta) / (tb - ta))) if tb > ta else 0.0
            cx = sp["x0_mm"] + (sp["x1_mm"] - sp["x0_mm"]) * frac
            cy = sp["y0_mm"] + (sp["y1_mm"] - sp["y0_mm"]) * frac
            scale = avg / side2 / area_m2
            for j, oy in _overlaps_1d(cy, half, h, n):
                for i, ox in _overlaps_1d(cx, half, h, n):
                    row = q.get(j * n + i)
                    if row is None:
                        row = q[j * n + i] = [0.0] * nsteps
                    row[k] += scale * ox * oy
    return q


def cell_table(row, times):
    """One cell's Variable Time table: a knot at every step end with the step's value, the interior of constant runs dropped (exact at
    every step end: the solver evaluates the boundary flux at t_n), and a t = 0 knot with the first step's value."""
    knots = [(0.0, row[0])] if times[0] > 0 else []
    last = len(row) - 1
    for k, v in enumerate(row):
        if 0 < k < last and row[k - 1] == v == row[k + 1]:
            continue
        knots.append((times[k], v))
    return knots


def tabled_bcs(q, level, times):
    """The die-top BC sections: one per cell (BC id = 2 + cell index), each in the "Die Top Max" mask (the die-top maximum column);
    a cell with flux carries its Heat Flux = Variable Time table (the v3 mechanism). Returns (text, stats)."""
    n = cells_per_side(level)
    parts, rows = [], []
    for c in range(n * n):
        i, j = c % n, c // n
        lines = [f"Boundary Condition {2 + c}", f"  Target Boundaries(1) = {2 + c}", f'  Name = "die top cell {i} {j}"',
                 f"  {TOP_MASK} = Logical True"]
        if c in q:
            tab = cell_table(q[c], times)
            rows.append(len(tab))
            lines += ["  Heat Flux = Variable Time", "    Real", "\n".join(f"      {t!r} {float(v)!r}" for t, v in tab), "    End"]
        lines += ["End", ""]
        parts.append("\n".join(lines))
    stats = {"bc_cells": n * n, "cells_with_flux": len(rows), "table_rows_total": sum(rows), "table_rows_max": max(rows) if rows else 0}
    return "".join(parts), stats


def retag_top_cells(out, level):
    """Re-tag the die-top boundary quads of v3's mesh (bc 2 / 3 / 4: the v3 patches and the rest of the die top) to one boundary id per
    cell, 2 + j * n + i, from each quad's centroid (mesh.nodes, m). Refuses unless every cell gets exactly one quad."""
    mdir = Path(out) / "mesh"
    xy = {}
    for line in (mdir / "mesh.nodes").read_text().splitlines():
        p = line.split()
        if len(p) == 5:
            xy[int(p[0])] = (float(p[2]) * 1e3, float(p[3]) * 1e3)
    h, n = cell_mm(level), cells_per_side(level)
    seen = [0] * (n * n)
    lines = []
    for line in (mdir / "mesh.boundary").read_text().splitlines():
        p = line.split()
        if len(p) == 9 and p[1] in ("2", "3", "4"):
            ids = [int(v) for v in p[5:]]
            cx = sum(xy[v][0] for v in ids) / 4
            cy = sum(xy[v][1] for v in ids) / 4
            i, j = int(math.floor((cx + DIE_HALF_MM) / h)), int(math.floor((cy + DIE_HALF_MM) / h))
            if not (0 <= i < n and 0 <= j < n):
                _refuse("top_quad_outside_the_die")
            seen[j * n + i] += 1
            p[1] = str(2 + j * n + i)
            line = " ".join(p)
        lines.append(line)
    if any(s != 1 for s in seen):
        _refuse("top_cells_not_one_quad_each")
    (mdir / "mesh.boundary").write_text("\n".join(lines) + "\n")
    return n * n


def probe_points(z_m, level=1):
    """REV3: the die-top NODES of the level, (n + 1) x (n + 1), row-major: y outer ascending, x inner ascending (m)."""
    h, n = cell_mm(level), cells_per_side(level)
    return [((-DIE_HALF_MM + i * h) * 1e-3, (-DIE_HALF_MM + j * h) * 1e-3, z_m) for j in range(n + 1) for i in range(n + 1)]


# --- the writer --------------------------------------------------------------------------------------------------------------------------


def _replace_once(text, old, new, code):
    if text.count(old) != 1:
        _refuse(code)
    return text.replace(old, new)


def _patch_sif(text, carrier, dt_scale, sizes, intervals, bcs_text, probes, layout):
    """REV3: the four exact-once edits of v3's case.sif: time steps, the probe coordinates, the die-top maximum's mask, the die-top BCs
    (v3's BC 2 / 3 / 4 -> one BC per cell). Each `old` is rebuilt with the same v3 calls v3.sif made, so an unexpected sif refuses."""
    v3 = _v3()
    old_sizes, old_intervals = v3.time_steps(carrier, dt_scale)
    old_t = (f"  Timestep Sizes({len(old_sizes)}) = {' '.join(repr(s) for s in old_sizes)}\n"
             f"  Timestep Intervals({len(old_intervals)}) = {' '.join(str(n) for n in old_intervals)}\n")
    new_t = (f"  Timestep Sizes({len(sizes)}) = {' '.join(repr(s) for s in sizes)}\n"
             f"  Timestep Intervals({len(intervals)}) = {' '.join(str(n) for n in intervals)}\n")
    text = _replace_once(text, old_t, new_t, "sif_timestep_lines_not_found_exactly_once")
    tim = carrier["tim_thickness_mm"]
    z = round(v3.LAYERS["copper"][1] + tim + v3.LAYERS["die"][1], 9) * v3.MM
    old_p = f"  Save Coordinates(2,3) = {-v3.PATCH_X * v3.MM!r} 0.0 {z!r} {v3.PATCH_X * v3.MM!r} 0.0 {z!r}\n"
    rows = [f"{float(x)!r} {float(y)!r} {float(pz)!r}" for x, y, pz in probes]
    if layout == "one_point_per_line":
        new_p = f"  Save Coordinates({len(rows)},3) = {rows[0]}\n" + "".join(f"    {r}\n" for r in rows[1:])
    elif layout == "single_line":
        new_p = f"  Save Coordinates({len(rows)},3) = {' '.join(rows)}\n"
    else:
        _refuse("probe_layout_unknown")
    text = _replace_once(text, old_p, new_p, "sif_save_coordinates_not_found_exactly_once")
    old_m = "  Variable 2 = Temperature\n  Operator 2 = boundary max\n"
    text = _replace_once(text, old_m, old_m + f"  Mask Name 2 = String {TOP_MASK}\n", "sif_top_max_operator_not_found_exactly_once")
    # REV4: v3's UNMASKED boundary int (Variable 3) becomes the ONE masked underside temperature integral (the Robin loss of the energy
    # balance). Box-2 s1 (REV3) showed the unmasked operator writes one column PER BC - 400 columns "over bc 2" .. "over bc 401", none
    # "over bc 1" - so v3's "bc 1" lookup could never match, and scalars.dat grew to 117 MB. Masked, it is one column named by its mask.
    old_i = "  Variable 3 = Temperature\n  Operator 3 = boundary int\n"
    text = _replace_once(text, old_i, old_i + f"  Mask Name 3 = String {UNDERSIDE_INT_MASK}\n", "sif_underside_int_operator_not_found_exactly_once")
    old_u = 'Boundary Condition 1\n  Target Boundaries(1) = 1\n  Name = "underside"\n'
    text = _replace_once(text, old_u, old_u + f"  {UNDERSIDE_INT_MASK} = Logical True\n", "sif_underside_bc_not_found_exactly_once")
    sched = v3.schedule(carrier)
    left = carrier["left_source_fraction"]
    area = (2 * v3.PATCH_HALF * v3.MM) ** 2
    old_tail = (v3._bc(2, "left patch", 2, flux=[(t, left * p / area) for t, p in sched])
                + v3._bc(3, "right patch", 3, flux=[(t, (1 - left) * p / area) for t, p in sched])
                + v3._bc(4, "die top", 4))
    if text.count("Boundary Condition 2\n") != 1 or not text.endswith(old_tail):
        _refuse("sif_patch_bcs_not_the_v3_tail")
    return text[: -len(old_tail)] + bcs_text


def write_tabled(carrier, out, *, spots, level, dt_scale, sizes, intervals, tables=None, production=True, test_mode=False, leakage=None,
                 probe_layout=PROBE_LAYOUT):
    """v3.write_case(carrier) + the REV3 edits (per-cell tabled flux of `spots`, re-tagged mesh, probe nodes, mask) into OUT.partial,
    renamed to OUT when complete. Shared by the Stage A cases and the A3 basis cases. Returns (meta, stats)."""
    v3 = _v3()
    out = Path(out)
    tmp = out.with_name(out.name + ".partial")
    if out.exists() or tmp.exists():
        _refuse("stagea_out_exists")
    try:
        meta = v3.write_case(carrier, tmp, level=level, dt_scale=dt_scale, tables=tables, production=production, test_mode=test_mode,
                             leakage=leakage)
        times = step_times(sizes, intervals)
        q = cell_flux(spots, level, times)
        bcs_text, stats = tabled_bcs(q, level, times)
        retag_top_cells(tmp, level)
        sif_path = tmp / "case.sif"
        z = round(v3.LAYERS["copper"][1] + carrier["tim_thickness_mm"] + v3.LAYERS["die"][1], 9) * v3.MM
        probes = probe_points(z, level)
        text = _patch_sif(sif_path.read_text(), carrier, dt_scale, sizes, intervals, bcs_text, probes, probe_layout)
        sif_path.write_text(text)
        stats.update(steps=len(times), probes=len(probes), sif_bytes=len(text.encode()), cells_per_side=cells_per_side(level),
                     cell_mm=cell_mm(level), z_m=z)
        meta["steps"] = sum(intervals)
        (tmp / "deck.json").write_text(json.dumps(meta, indent=1) + "\n")
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return meta, stats, tmp


def write_case_stageA(case, out, *, leakage_path=None, level=1, dt_scale=1.0, smoke_no_leakage=False, probe_layout=PROBE_LAYOUT):
    """Write the Stage A deck into OUT (built in OUT.partial, renamed when complete). leakage_path = the signed v31 law file (f3eefda9);
    smoke_no_leakage=True (and no law) writes the leakage-OFF smoke deck for smoke_energy_balance (labelled SMOKE_NO_LEAKAGE)."""
    v31 = _D["f02_deck_v31"]
    v3 = _v3()
    if (leakage_path is None) != bool(smoke_no_leakage):
        _refuse("name_the_signed_law_or_the_smoke_flag")
    if not (_finite(dt_scale) and dt_scale > 0):
        _refuse("dt_scale_invalid")
    leak = None
    if leakage_path is not None:
        leak = v31.load_v31_law(leakage_path)
        if leak["sha256"] != "sha256:" + LAW_SHA256:
            _refuse("law_not_f3eefda9")
    r = resolve_stageA(case)
    cell_mm(level)
    sizes, intervals = time_steps_events(r["events"], dt_scale)
    out = Path(out)
    meta, stats, tmp = write_tabled(r["carrier"], out, spots=r["spots"], level=level, dt_scale=dt_scale, sizes=sizes, intervals=intervals,
                                    leakage=leak, probe_layout=probe_layout)
    try:
        meta["case"] = r["case"]
        meta["schedule_w"] = [list(k) for k in r["total_knots"]]
        meta["deck_label"] = STAGE_A_LABEL
        meta["deck_version"] = DECK_VERSION
        meta["stage_a"] = {
            "exam_material": False,
            "smoke_no_leakage": bool(smoke_no_leakage),
            "pins": PINS, "image": IMAGE,
            "mechanism": "REV3 tabled source: one die-top BC per mesh cell, Heat Flux = Variable Time (the v3 mechanism)",
            "quadrature": "per step: exact time-average spot power x sharp-square cell overlap at the step midpoint",
            "tables": stats, "edge_margin_mm": EDGE_MARGIN_MM,
            "base_w_total": STAGEA_BASE_W, "base_w_record": STAGEA_BASE_W_RECORD,
            "spots": [{k: (list(map(list, v)) if k == "knots_w" else v) for k, v in sp.items()} for sp in r["spots"]],
            "burst_window_s": r["window"], "fixed_fractions": list(FIXED_FRACTIONS), "fixed_times_s": r["fixed_times"],
            "probe": {"n_side": stats["cells_per_side"] + 1, "n": stats["probes"], "pitch_mm": stats["cell_mm"], "z_m": stats["z_m"],
                      "order": "row-major, y outer ascending; the die-top nodes of the level", "layout": probe_layout},
            "top_max_mask": TOP_MASK,
            "recovery_threshold_c": RECOVERY_THRESHOLD_C, "limit_c": v3.LIMIT_C,
        }
        (tmp / "deck.json.tmp").write_text(json.dumps(meta, indent=1) + "\n")
        (tmp / "deck.json.tmp").replace(tmp / "deck.json")
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    tmp.rename(out)
    return meta


# --- the observer ------------------------------------------------------------------------------------------------------------------------


def _node_xy_mm(case_dir):
    xy = {}
    for line in Path(case_dir, "mesh", "mesh.nodes").read_text().splitlines():
        parts = line.split()
        if len(parts) == 5:
            xy[int(parts[0])] = (round(float(parts[2]) * 1e3, 6), round(float(parts[3]) * 1e3, 6))
    return xy


def _row_at(t, when):
    """The row at a fixed time: the NEAREST solver output time, which must lie within TIME_TOL_S (REV2, 21 Nov: the pulse-end eps knot
    row we + 1e-6 is ~1e-6 away and could also fall inside the tolerance by a few ulp; the nearest row, ~1e-12 away, wins)."""
    best = min(range(len(t)), key=lambda i: abs(t[i] - when)) if t else None
    if best is None or abs(t[best] - when) > TIME_TOL_S:
        _refuse("fixed_time_not_a_solver_time")
    return best


def observe_stageA(case_dir, *, log_path):
    """The Stage A outputs of a solved case (module docstring). Refuses (DeckRefused, never a physics verdict) on a deck / solver
    mismatch; the runner types those NOT_FINISHED as it does for v3."""
    v3 = _v3()
    meta = json.loads(Path(case_dir, "deck.json").read_text())
    if meta.get("deck_label") != STAGE_A_LABEL or meta.get("deck_version") != DECK_VERSION:
        _refuse("not_a_stage_a_deck")
    sa = meta["stage_a"]
    obs = v3.observe_v3(case_dir, threshold_c=RECOVERY_THRESHOLD_C, log_path=log_path)
    if obs["status"] != "OK":
        ref = obs.get("reference") or {}
        reason = ref.get("reason")
        if reason == "thermal_runaway":
            return {"state": "RUNAWAY", "runaway": "nonlinear_not_converged_with_leakage", "reference": ref}
        leak = meta.get("leakage")
        if reason == "out_of_property_range" and leak is not None:
            lo, hi = leak["range_k"]
            seen = ref.get("observed_k") or [None, None]
            if seen[1] is not None and (seen[1] > hi or seen[0] < lo):
                return {"state": "RUNAWAY", "runaway": "left_the_leakage_law_range", "reference": ref}
        return {"state": "REFERENCE_INVALID", "reference": ref}
    cols, rows = v3.read_scalars(case_dir)
    i_top = next(i for i, c in enumerate(cols) if c.startswith("boundary max"))
    i_pts = [i for i, c in enumerate(cols) if c.startswith("value: temperature at node")]
    if len(i_pts) != sa["probe"]["n"]:  # REV3: the die-top nodes of the level, (n + 1)^2
        _refuse("probe_columns_mismatch")
    t = [r[0] for r in rows]
    top = [r[i_top] - 273.15 for r in rows]
    ws, we = sa["burst_window_s"]
    inside = [v for ti, v in zip(t, top) if ws - TIME_TOL_S <= ti <= we + TIME_TOL_S]
    if not inside:
        _refuse("burst_window_has_no_row")
    xy = _node_xy_mm(case_dir)
    hotspot = []
    for frac, when in zip(sa["fixed_fractions"], sa["fixed_times_s"]):
        row = rows[_row_at(t, when)]
        best = max(range(len(i_pts)), key=lambda j: row[i_pts[j]])  # first maximum in probe order
        node = int(re.search(r"node\s+(\d+)", cols[i_pts[best]]).group(1))
        if node not in xy:
            _refuse("probe_node_not_in_mesh")
        hotspot.append({"fraction": frac, "t_s": when, "x_mm": xy[node][0], "y_mm": xy[node][1]})
    recovery = obs["threshold_recovery_s"]
    return {
        "state": "OK",
        "peak_burst_c": max(inside),
        "peak_top_c": obs["peak_top_c"],
        "time_to_throttle_s": obs["first_95c_crossing_s"],
        "hotspot": hotspot,
        "end_of_burst_c": top[_row_at(t, we)],
        "recovery_s": "NOT_REACHED" if recovery is None else recovery,
        "recovery_threshold_c": RECOVERY_THRESHOLD_C,
        "limit_c": v3.LIMIT_C,
    }


def public_outputs(observed):
    """Only the Stage A output keys (a RUNAWAY / REFERENCE_INVALID record carries its state and no number)."""
    if observed.get("state") != "OK":
        return {"state": observed.get("state")}
    return {k: observed[k] for k in STAGEA_OUTPUT_KEYS}


def sif_flux_tables(case_dir):
    """{bc id: [(t, q)]}: every Heat Flux = Variable Time table of a written case.sif (the tables the solver reads)."""
    out = {}
    for chunk in Path(case_dir, "case.sif").read_text().split("\nBoundary Condition ")[1:]:
        head, _, body = chunk.partition("\n")
        if not head.strip().isdigit():
            continue
        block = body.split("\nEnd\n", 1)[0]
        if "Heat Flux = Variable Time" in block:
            rows = block.split("    Real\n", 1)[1].split("\n    End", 1)[0]
            out[int(head)] = [tuple(map(float, ln.split())) for ln in rows.splitlines()]
    return out


def _table_value(keys, tab, t):
    """Piecewise-linear lookup (constant beyond the ends), as the solver reads a Variable Time table."""
    if t <= tab[0][0]:
        return tab[0][1]
    k = bisect.bisect_left(keys, t)
    if k >= len(tab):
        return tab[-1][1]
    (a, qa), (b, qb) = tab[k - 1], tab[k]
    if t == b:
        return qb
    return qa if b == a else qa + (qb - qa) * (t - a) / (b - a)


def table_heat_in_j(case_dir, times):
    """The energy the written tables inject on the solver's OWN step grid `times` (t_1 .. t_N, as scalars.dat records them): sum over
    steps of [sum over cell tables of q(t_n) x cell area] x (t_n - t_{n-1}) (the solver evaluates the boundary flux at t_n)."""
    meta = json.loads(Path(case_dir, "deck.json").read_text())
    sa = meta.get("stage_a") or meta.get("stage_a_basis") or {}
    cell_m = sa["tables"]["cell_mm"] * 1e-3
    tabs = [([a for a, _ in tab], tab) for tab in sif_flux_tables(case_dir).values()]
    total, prev = 0.0, 0.0
    for t in times:
        total += sum(_table_value(keys, tab, t) for keys, tab in tabs) * cell_m * cell_m * (t - prev)
        prev = t
    return total


def smoke_energy_balance(case_dir):
    """REV4: the A3 smoke energy check of a leakage-OFF Stage A deck, every input FOUND or REFUSED with a typed code (REV3 called
    v3.energy_balance, whose two next() lookups - the "boundary int ... bc 1" column and the final*.vtu - raise a bare StopIteration).
    heat_in_j = the schedule integral (schedule_w, exact); heat_in_tables_j = the written tables on the solver's own step grid (what the
    solver is given; tables_vs_schedule_rel must be ~0); robin_out_j = h x the underside integral of (T - T_coolant) per step (the
    ONE masked "Underside Int" boundary-int column, the only boundary-int column of a REV4 deck); stored_j = v3.stored_energy_j (the final
    VTU). residual_rel = (heat_in - stored - robin_out) / heat_in, exactly v3.energy_balance's definition."""
    v3 = _v3()
    meta = json.loads(Path(case_dir, "deck.json").read_text())
    if not (meta.get("stage_a") or {}).get("smoke_no_leakage") or meta.get("leakage") is not None:
        _refuse("energy_balance_needs_the_leakage_off_smoke_deck")
    cols, rows = v3.read_scalars(case_dir)
    if not rows:
        _refuse("energy_scalars_empty")
    ints = [i for i, c in enumerate(cols) if c.startswith("boundary int")]
    # REV5 (box-2 run 2 s1, 22 Nov): with the mask, Elmer labels the ONE column by the flagged BC's index ('boundary int: temperature
    # over bc 1'), not by the mask name; BC 1 is the underside and the ONLY BC carrying the 'Underside Int' flag (tabled_ok checks it)
    masked = [i for i in ints if cols[i].endswith(UNDERSIDE_INT_MASK.lower()) or cols[i].endswith("temperature over bc 1")]
    if len(ints) != 1 or len(masked) != 1:  # EXACTLY one boundary-int column: the masked underside one (mask-name or 'over bc 1' label)
        _refuse(f"energy_underside_integral_columns_{len(masked)}_of_{len(ints)}:" + ";".join(cols[i] for i in ints[:3]))
    # Elmer writes the ResultOutput VTU next to the mesh (box-2 s1: mesh/final_t0001.vtu); v3.stored_energy_j reads it with a RECURSIVE
    # glob of the case dir, so it is found there; this check names the file it will read, or refuses typed
    vtus = sorted(Path(case_dir, "mesh").glob("final_t*.vtu")) or sorted(Path(case_dir).rglob("final*.vtu"))
    if len(vtus) != 1:
        _refuse(f"energy_final_vtu_count_{len(vtus)}:" + (",".join(str(p.relative_to(case_dir)) for p in sorted(Path(case_dir).rglob("*.vtu")))[:80]
                                                         or "no_vtu_at_all"))
    i_b = masked[0]
    h, tc = meta["case"]["h_w_m2_k"], meta["case"]["coolant_c"] + 273.15
    area = (2 * v3.LAYERS["copper"][0] * v3.MM) ** 2
    out, prev = 0.0, 0.0
    for r in rows:
        out += (r[0] - prev) * h * (r[i_b] - tc * area)
        prev = r[0]
    sched = meta["schedule_w"]
    heat_in = sum((b - a) * (pa + pb) / 2 for (a, pa), (b, pb) in itertools.pairwise(sched))
    heat_tab = table_heat_in_j(case_dir, [r[0] for r in rows])
    stored = v3.stored_energy_j(case_dir)
    return {"heat_in_j": heat_in, "heat_in_tables_j": heat_tab, "tables_vs_schedule_rel": (heat_tab - heat_in) / heat_in,
            "stored_j": stored, "robin_out_j": out, "residual_rel": (heat_in - stored - out) / heat_in,
            "underside_column": cols[i_b], "boundary_int_columns": len(ints), "vtu": str(vtus[0].relative_to(case_dir))}
