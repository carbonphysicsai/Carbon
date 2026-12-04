"""AI CHIP COOLING PUBLIC KIT BOUNDS GUARD (26 Nov 2026: publish the plate tool with its public domain
bounds; designs outside them are refused). Stdlib + the receipted Stage A draw module for its constants (no value retyped here except
the AI Chip Cooling box rulings below). A design outside the public bounds is REFUSED with typed codes.

PUBLIC DESIGN (what a miner gives the kit): {"on_time_s", "ramp_fraction", "pulses", ["gap_s" iff pulses == 2], "start_offset_c",
"spots": [1 to 3 of {"side_mm", "x0_mm", "y0_mm", "x1_mm", "y1_mm", "speed_mm_s", "peak_w"}], "p_total_w", "inlet_c", "flow_lpm"}.
BOUNDS:
  Stage A box (A1 stageA_designs constants, SUMS 12b49751): on_time_s, ramp_fraction, pulses, gap_s, start_offset_c, spot side, speed;
  spot peak density peak_w / side^2 in [DENSITY low, TOP RULE top] (the TRAIN v1 draw box); every spot on the die with the 0.5 mm margin.
  AI Chip Cooling box: p_total_w in [120, 240], inlet_c in [30, 45]; flow in [0.625, 1.5] L/min; the spot power is below
  p_total_w (the rest is the 19 mm background spot, the c1_glue form).
OUT-OF-BOUNDS CODES (REV 2: neutral words only): spots_out_of_bounds, spot_density_out_of_bounds, flow_out_of_bounds.
"""

import json
import math
import sys
from pathlib import Path

A1_SUMS_SHA = "12b497513644a8ec"
TOP_EXPECT = 2.351938737  # the TOP RULE value the TRAIN v1 draw used (train_designs.py docstring); load() recomputes and checks it
P_BOX = (120.0, 240.0)
INLET_BOX = (30.0, 45.0)
FLOW_BOX = (0.625, 1.5)
DIE_HALF_MM = 10.0
BG_SIDE_MM = 19.0
H_FIXED = 33300.0
TIM_FIXED = 0.125
KEYS = {"on_time_s", "ramp_fraction", "pulses", "gap_s", "start_offset_c", "spots", "p_total_w", "inlet_c", "flow_lpm"}
SPOT_KEYS = {"side_mm", "x0_mm", "y0_mm", "x1_mm", "y1_mm", "speed_mm_s", "peak_w"}

_B = {}


def load(a1_dir, law_path):
    """Read the Stage A constants and recompute the TOP RULE density from the signed law (refuses a different kit or top)."""
    import hashlib

    a1 = Path(a1_dir).resolve()
    if hashlib.sha256((a1 / "SHA256SUMS").read_bytes()).hexdigest()[:16] != A1_SUMS_SHA:
        raise SystemExit("refused: A1 is not the receipted Stage A kit")
    sys.path.insert(0, str(a1))
    import stageA_designs as sd

    top = sd.top_density_rule(law_path)[1]
    if abs(top - TOP_EXPECT) > 1e-9:
        raise SystemExit(f"refused: TOP RULE {top} is not the TRAIN v1 top {TOP_EXPECT}")
    _B.update(on_time=sd.ON_TIME_S, ramp=sd.RAMP_FRACTION, pulses=sd.PULSES, gap=sd.GAP_S, offset=sd.START_OFFSET_C, side=sd.SIDE_MM,
              speed=sd.SPEED_MM_S, d_low=sd.DENSITY_W_MM2[0], d_top=top, margin=sd.EDGE_MARGIN_MM)
    return dict(_B)


def set_bounds(**b):
    """Selftest only: set the Stage A constants without the kit (synthetic)."""
    _B.update(b)


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _in(x, lo_hi):
    return _num(x) and lo_hi[0] - 1e-12 <= x <= lo_hi[1] + 1e-12


def check(d):
    """[] if the design is inside the public bounds, else the sorted list of refusal codes."""
    if not _B:
        raise SystemExit("refused: call load(a1_dir, law) first")
    if type(d) is not dict:
        return ["design_not_a_dict"]
    out = []
    unknown = set(d) - KEYS
    need = KEYS - {"gap_s"}
    if unknown:
        out.append(f"unknown_key:{sorted(unknown)[0]}")
    if need - set(d):
        out.append(f"missing_key:{sorted(need - set(d))[0]}")
        return out
    if not _in(d["on_time_s"], _B["on_time"]):
        out.append("on_time_outside_box")
    if not _in(d["ramp_fraction"], _B["ramp"]):
        out.append("ramp_outside_box")
    if d["pulses"] not in _B["pulses"]:
        out.append("pulses_outside_box")
    if (d["pulses"] == 2) != ("gap_s" in d):
        out.append("gap_iff_two_pulses")
    elif "gap_s" in d and not _in(d["gap_s"], _B["gap"]):
        out.append("gap_outside_box")
    if not _in(d["start_offset_c"], _B["offset"]):
        out.append("start_offset_outside_box")
    spots = d["spots"]
    if type(spots) is not list or not spots:
        out.append("spots_not_a_list")
        return out
    if not 1 <= len(spots) <= 3:
        out.append("spots_out_of_bounds")
    total = 0.0
    for s in spots:
        if type(s) is not dict or set(s) != SPOT_KEYS or not all(_num(s[k]) for k in SPOT_KEYS):
            out.append("spot_fields")
            continue
        if not _in(s["side_mm"], _B["side"]):
            out.append("spot_side_outside_box")
            continue
        if not _in(s["speed_mm_s"], _B["speed"]):
            out.append("spot_speed_outside_box")
        if not s["peak_w"] > 0:
            out.append("spot_power_not_positive")
            continue
        dens = s["peak_w"] / s["side_mm"] ** 2
        if dens > _B["d_top"] + 1e-12:
            out.append("spot_density_out_of_bounds")
        elif dens < _B["d_low"] - 1e-12:
            out.append("spot_density_out_of_bounds")
        for c in (s["x0_mm"], s["y0_mm"], s["x1_mm"], s["y1_mm"]):
            if abs(c) + s["side_mm"] / 2 + _B["margin"] > DIE_HALF_MM + 1e-9:
                out.append("spot_off_die")
                break
        total += s["peak_w"]
    if not _in(d["p_total_w"], P_BOX):
        out.append("p_total_outside_box")
    elif not total < d["p_total_w"]:
        out.append("spots_exceed_p_total")
    if not _in(d["inlet_c"], INLET_BOX):
        out.append("inlet_outside_box")
    if not _num(d["flow_lpm"]) or not (FLOW_BOX[0] - 1e-12 <= d["flow_lpm"] <= FLOW_BOX[1] + 1e-12):
        out.append("flow_out_of_bounds")
    return sorted(set(out))


def die_case(d):
    """The Stage A die case of an in-bounds public design: its spots plus the background spot (P minus the spots), coolant = inlet."""
    codes = check(d)
    if codes:
        raise SystemExit("refused: " + ",".join(codes))
    case = {k: d[k] for k in ("on_time_s", "ramp_fraction", "pulses", "start_offset_c")}
    if "gap_s" in d:
        case["gap_s"] = d["gap_s"]
    case.update(h_w_m2_k=H_FIXED, coolant_c=float(d["inlet_c"]), tim_thickness_mm=TIM_FIXED)
    bg = d["p_total_w"] - sum(s["peak_w"] for s in d["spots"])
    case["spots"] = [dict(s) for s in d["spots"]] + [{"side_mm": BG_SIDE_MM, "x0_mm": 0.0, "y0_mm": 0.0, "x1_mm": 0.0, "y1_mm": 0.0,
                                                     "speed_mm_s": 0.0, "peak_w": round(bg, 9)}]
    return case


if __name__ == "__main__":
    if len(sys.argv) != 4:
        print(__doc__)
        sys.exit(2)
    load(sys.argv[1], sys.argv[2])
    design = json.loads(Path(sys.argv[3]).read_text())
    codes = check(design)
    print("PUBLIC BOUNDS " + ("OK" if not codes else "REFUSED " + ",".join(codes)))
    sys.exit(0 if not codes else 1)
