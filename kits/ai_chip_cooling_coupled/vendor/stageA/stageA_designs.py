"""AI CHIP COOLING STAGE A designs + the FIXED split (Sat 21 Nov 2026; the Stage A plan).

    python3 -I -B stageA_designs.py OUT_DIR            (writes OUT_DIR/designs.json + OUT_DIR/split.json; prints shas + counts)

THE INPUT BOX is the block of constants right below, fixed BEFORE any draw. PROPOSED_RANGE = a proposal that
may change before the draw (a change = a new labelled draw, never a retune after a solve). The 3.2 rows are checked against the signed
box file at run time (refused if they differ); the density range is re-derived from the public TRAIN v2 file at run time (refused if it
differs). PUBLIC SYNTHETIC DESIGNS ONLY: the seed is public (sha256 of the label), there is no private key and no hidden value.

THE SAMPLER is the receipted 3.0 scrambled Halton: pool_common.halton (Cranley-Patterson rotation of the Halton point by a seeded
shift) with the shift from pool_common.Seeds.uniform, used exactly as f02_stage_plans.draw uses them (point index + 20, the shift
stream "<label>/shift"), pool_common.py sha-checked (d7c1ae14, BT32_GATE_SET_REV2_20261111) and imported from the checked bytes. Two
streams, because pool_common.PRIMES covers 12 dimensions and a 4-spot design has 36: GLOBAL (8 dims, point = design index) and SPOT
(7 dims, point = 4 x design index + slot, all 4 slots drawn for every design so a slot never depends on K). Seeds' HMAC key is
sha256(LABEL) (public), set directly (Seeds normally reads a private key file; there is none here).

Per design: K = 2 + floor(3 u); pulses = 1 if u < 0.5 else 2 (as draw); gap only for 2 pulses; every other input linear over its range;
per spot: side, centre endpoints uniform over the die keeping |c| + side / 2 + EDGE_MARGIN_MM <= 10 mm, speed uniform 0-20 mm/s and
CLAMPED UP to path / window when the path would not fit the burst window (counted), peak density log-uniform over its range
(PROPOSED_RANGE; the range spans 43x), peak_w = density x side^2. Every design must pass f02_deck_stageA.resolve_stageA (else refused,
never dropped). job_id = "a" + sha256("<LABEL>:design:<i>")[:12]. SPLIT: sha256(job_id) ascending, first 14 TRAIN, last 6 HELD_OUT.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import sys
from pathlib import Path

# ===== THE INPUT BOX (fixed before any draw) ==========================================================================================
LABEL = "carbon.joint.stageA.v1"
N_DESIGNS, N_TRAIN, N_HELD_OUT = 20, 14, 6
HALTON_SKIP = 20  # f02_stage_plans.draw: pc.halton(index + 20, ...)
K_VALUES = (2, 3, 4)  # plan section 2
SIDE_MM = (0.5, 4.0)  # plan section 2
SPEED_MM_S = (0.0, 20.0)  # plan section 2; clamped up to path / window when the path would not fit
EDGE_MARGIN_MM = 0.5  # = f02_deck_stageA.EDGE_MARGIN_MM (half the level-1 cell; the selftest checks they agree)
#: REV3 (21 Nov): the TOP is set by TOP RULE below (one rule for the top end at h 33,300, fixed BEFORE the draw); the
#: low end is unchanged. The constants on the next lines are kept for the low end + the record; DENSITY_W_MM2 is rebuilt in build().
#: per-spot PEAK power density, W/mm2: PROPOSED_RANGE (may change before the draw), log-uniform (PROPOSED).
#: low = BT 3.2 public TRAIN v2's smallest per-patch peak density, min((1 - left), left) x peak_w / 64 mm2 = 0.075722387;
#: high = 4 x TRAIN v2's largest per-patch peak density max(left, 1 - left) x peak_w / 64 mm2 = 4 x 0.816443299 = 3.265773196.
#: TRAIN v2 (440 designs): peak_w 47.510348221 .. 58.468712665 W (total over both patches), left 0.500506663 .. 0.899866663; patch 8 x 8 mm.
DENSITY_W_MM2 = (0.075722387, 3.265773196)
DENSITY_STATUS = "low end RULED 18:14:30Z (4); top = TOP RULE (REV3, posted before the draw); no retune after any solve"
DENSITY_TRAIN_HIGH_W_MM2 = 0.816443299
DENSITY_TOP_FACTOR = 4.0
PATCH_AREA_MM2 = 64.0
TRAIN_PEAK_W = (47.510348221, 58.468712665)
#: TOP RULE (REV3, fixed before any draw): top = TOP_RULE_M x q1d*, where q1d* = the 1-D, no-lateral-spreading runaway density
#: of the Stage A stack at H_FIXED: per unit area, steady balance (T - T_cool) / R'' = q + q_leak(T) x t_Si, R'' = t_Si/k_Si +
#: t_TIM/k_TIM + t_Cu/k_Cu + 1/h; q(T) = (T - T_cool)/R'' - q_leak(T) t_Si; q1d* = max of q(T) over the law's range (the fold where a
#: steady state stops existing = runaway onset), or q at the range top if no fold. q_leak = the PUBLIC signed law f3eefda9 (table,
#: linear in T as Elmer's table). k from f02_deck_v3's constants (Si 130, TIM 5, Cu 390 W/mK). 1-D is the HOTTEST case (no spreading),
#: so q1d* is the LOWEST runaway density any spot can have; the largest spots (4 mm) come closest to it, sub-block spots need more,
#: hence TOP_RULE_M = 2 (fixed now). No retune after any solve.
TOP_RULE_M = 2.0
K_SI, K_TIM_W_MK, K_CU = 130.0, 5.0, 390.0
T_SI_M, T_CU_M = 0.5e-3, 2.0e-3
LAW_SHA256 = "f3eefda98fcadd0a14b3b1b57050a166a96c6a2e4fe66d8df49a037a5a42ae35"


TOP_RECORD = {}


def top_density_rule(law_path):
    """(q1d_star_w_mm2, top_w_mm2, T_star_K, folded) by the TOP RULE above; deterministic, public inputs only."""
    raw = Path(law_path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != LAW_SHA256:
        raise SystemExit("refused: the leakage law is not f3eefda9")
    doc = json.loads(raw)
    if doc.get("form") != "table":
        raise SystemExit("refused: the TOP RULE expects the table form of f3eefda9")
    pts = [(float(t), float(q)) for t, q in doc["points"]]
    r = T_SI_M / K_SI + TIM_FIXED * 1e-3 / K_TIM_W_MK + T_CU_M / K_CU + 1.0 / H_FIXED
    t_cool = COOLANT_C + 273.15

    def qleak(t):
        for (t0, q0), (t1, q1) in zip(pts, pts[1:]):
            if t0 <= t <= t1:
                return q0 + (q1 - q0) * (t - t0) / (t1 - t0)
        return pts[-1][1] if t > pts[-1][0] else pts[0][1]

    lo, hi = max(pts[0][0], t_cool), pts[-1][0]
    best_q, best_t, n = -1.0, lo, 20000
    for i in range(n + 1):
        t = lo + (hi - lo) * i / n
        q = (t - t_cool) / r - qleak(t) * T_SI_M
        if q > best_q:
            best_q, best_t = q, t
    folded = best_t < hi - (hi - lo) / n
    q1d = best_q * 1e-6  # W/m2 -> W/mm2
    return q1d, round(TOP_RULE_M * q1d, 9), best_t, folded
#: from BT 3.2's signed box B1T3 (bt32-box-B1T3.json, canonical d620a81f, record OWNER-BT32-BOX-B1T3-SIGNED-01), as 3.2:
ON_TIME_S = (4.0, 8.0)
RAMP_FRACTION = (0.0, 1.0)
PULSES = (1, 2)
GAP_S = (5.0, 15.0)
H_W_M2_K = (3957.7025, 5540.7835)
COOLANT_C = 54.6  # fixed (box coolant_fixed; single-phase Robin here, no boiling curve)
#: RULED 21 Nov: every Stage A design uses the SAME h / t_TIM as the competitor's basis stack (h/TIM variation
#: moves to Stage B), so the strongest competitor has an exact basis and any miss is the nonlinearity A tests. Values = the box centre.
H_FIXED = 33300.0  # W/m2K: CORRECTION 21 Nov: the MEDIAN effective coefficient of the public Cooling 1.8 TRAIN
#   OUTSIDE BT 3.2's box h rows by design (the AI Chip Cooling microchannel class), so check_fixed() checks TIM only.
TIM_FIXED = 0.125  # mm; inside TIM_MM (checked below)
BASIS_T_REF_K = 327.75  # property reference temperature of the basis stack (A3 run_stageA.sh default, same value)
START_OFFSET_C = (0.0, 5.0)  # box initial_c 54.6 .. 59.6 minus the coolant
TIM_MM = (0.1, 0.15)
# =======================================================================================================================================

HERE = Path(__file__).resolve().parent
REPORTS = HERE.parent
DEFAULT_PATHS = {
    "deck_dir": REPORTS / "BT32_REF_RUN_REV2_20261119" / "decks-56e8579e",
    "pool_common": REPORTS / "BT32_GATE_SET_REV2_20261111" / "pool_common.py",
    "train": REPORTS / "BT32_PHYSICS_PROBE_20261121" / "train-v2" / "train-designs-v2.json",
    "box": REPORTS / "BT32_ROUGH_RUN_REV4_20261119" / "bt32-box-B1T3.json",
    "stagea": HERE / "f02_deck_stageA.py",
    "law": REPORTS / "BT31_LAW_SIGNED_20261106" / "leak_bt31_signed.json",
}
FILE_SHA256 = {
    "pool_common": "d7c1ae14deb3d26895fe723e9953aff1f1b3fbb08995032d479af05e072da3e8",
    "train": "fac03d8fcf3177641a6c32fb5b4e16af5339ca5771fef0f12767037e95851ba2",
    "box": "4ba6eb092057524359e51285a82750f4205e7be4a0c4a9a837007de18dedcd68",
}
BOX_CANONICAL = "d620a81f82889d344a7721d4175716fc42ac6c5e5412931e880eb97fdea10799"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical_sha(doc):
    return sha(json.dumps(doc, sort_keys=True, separators=(",", ":")).encode())


def _load_by_path(name, path, want=None):
    raw = Path(path).read_bytes()
    if want is not None and sha(raw) != want:
        raise SystemExit(f"refused: {Path(path).name} is not the pinned file")
    have = sys.modules.get(name)
    if have is not None and getattr(have, "__file__", None) == str(Path(path).resolve()):
        return have
    spec = importlib.util.spec_from_loader(name, loader=None, origin=str(path))
    mod = importlib.util.module_from_spec(spec)
    mod.__file__ = str(Path(path).resolve())
    sys.modules[name] = mod
    exec(compile(raw, str(path), "exec"), mod.__dict__)  # noqa: S102 - sha-checked (pool_common) or the module under review
    return mod


def check_fixed():
    if not (TIM_MM[0] <= TIM_FIXED <= TIM_MM[1]) or H_FIXED != 33300.0:
        raise SystemExit("refused: TIM_FIXED outside the signed box rows, or H_FIXED is not the ruled 33,300")


def check_box(path):
    """The 3.2 rows above must be the signed box file's (sha-checked, canonical d620a81f)."""
    raw = Path(path).read_bytes()
    if sha(raw) != FILE_SHA256["box"]:
        raise SystemExit("refused: the box file is not bt32-box-B1T3.json 4ba6eb09")
    doc = json.loads(raw)
    if doc.get("box_sha256") != BOX_CANONICAL or canonical_sha({k: v for k, v in doc.items() if k != "box_sha256"}) != BOX_CANONICAL:
        raise SystemExit("refused: the box is not the signed B1T3 box")
    ins = doc["inputs"]
    want = {"on_time_s": ON_TIME_S, "ramp_fraction": RAMP_FRACTION, "pulses": PULSES, "gap_s": GAP_S, "h_w_m2_k": H_W_M2_K,
            "tim_thickness_mm": TIM_MM, "initial_c": (COOLANT_C + START_OFFSET_C[0], COOLANT_C + START_OFFSET_C[1])}
    for name, (lo, hi) in want.items():
        if abs(ins[name][0] - lo) > 1e-9 or abs(ins[name][1] - hi) > 1e-9:
            raise SystemExit(f"refused: the box row {name} differs from the signed box")
    if doc["coolant_fixed"]["coolant_c"] != COOLANT_C:
        raise SystemExit("refused: the coolant differs from the signed box")


def derive_density(path):
    """The density range from the PUBLIC TRAIN v2 designs (sha-checked): refuses if it is not the constants above."""
    raw = Path(path).read_bytes()
    if sha(raw) != FILE_SHA256["train"]:
        raise SystemExit("refused: the TRAIN file is not train-designs-v2.json fac03d8f")
    rows = [d["inputs"] for d in json.loads(raw)["designs"]]
    low = min(min(r["left_source_fraction"], 1 - r["left_source_fraction"]) * r["peak_w"] / PATCH_AREA_MM2 for r in rows)
    high = max(max(r["left_source_fraction"], 1 - r["left_source_fraction"]) * r["peak_w"] / PATCH_AREA_MM2 for r in rows)
    peaks = [r["peak_w"] for r in rows]
    if abs(low - DENSITY_W_MM2[0]) > 5e-10 or abs(high - DENSITY_TRAIN_HIGH_W_MM2) > 5e-10:
        raise SystemExit("refused: the TRAIN-derived density differs from the stated constants")
    if abs(min(peaks) - TRAIN_PEAK_W[0]) > 5e-10 or abs(max(peaks) - TRAIN_PEAK_W[1]) > 5e-10:
        raise SystemExit("refused: the TRAIN peak_w span differs from the stated constants")
    return {"train_designs": len(rows), "train_sha256": FILE_SHA256["train"], "peak_w": [min(peaks), max(peaks)],
            "patch_area_mm2": PATCH_AREA_MM2, "density_low_w_mm2": low, "density_train_high_w_mm2": high}


def _lerp(rng, u):
    return rng[0] + u * (rng[1] - rng[0])


def _floor9(x):
    return math.floor(x * 1e9) / 1e9


def build(paths=None):
    """(designs_doc, split_doc): deterministic, no file written."""
    paths = {**DEFAULT_PATHS, **(paths or {})}
    check_box(paths["box"])
    check_fixed()
    derived = derive_density(paths["train"])
    global DENSITY_W_MM2
    q1d, top, t_star, folded = top_density_rule(paths["law"])
    if not top > 10 * DENSITY_W_MM2[0]:
        raise SystemExit("refused: the TOP RULE gives a top within 10x of the low end (check the law / stack)")
    DENSITY_W_MM2 = (DENSITY_W_MM2[0], top)
    TOP_RECORD.update(q1d_star_w_mm2=round(q1d, 9), top_w_mm2=top, t_star_k=round(t_star, 4), folded=folded, m=TOP_RULE_M,
                      h_w_m2_k=H_FIXED, law_sha256=LAW_SHA256)
    pc = _load_by_path("pool_common", paths["pool_common"], FILE_SHA256["pool_common"])
    sa = _load_by_path("f02_deck_stageA", paths["stagea"])
    sa.load_pinned(paths["deck_dir"])
    if sa.EDGE_MARGIN_MM != EDGE_MARGIN_MM:
        raise SystemExit("refused: EDGE_MARGIN_MM differs from the deck's")
    seeds = object.__new__(pc.Seeds)
    seeds._root = hashlib.sha256(LABEL.encode()).digest()  # PUBLIC key: sha256 of the label
    g_shift = seeds.uniform(f"{LABEL}/global/shift", 8)
    s_shift = seeds.uniform(f"{LABEL}/spot/shift", 7)
    designs, clamped = [], 0
    for i in range(N_DESIGNS):
        u = pc.halton(i + HALTON_SKIP, 8, g_shift)
        k_count = K_VALUES[min(len(K_VALUES) - 1, int(u[0] * len(K_VALUES)))]
        pulses = 1 if u[3] < 0.5 else 2
        inputs = {"on_time_s": round(_lerp(ON_TIME_S, u[1]), 9), "ramp_fraction": round(_lerp(RAMP_FRACTION, u[2]), 9), "pulses": pulses,
                  "h_w_m2_k": H_FIXED, "coolant_c": COOLANT_C,  # ONE h / t_TIM = the basis stack
                  "start_offset_c": round(_lerp(START_OFFSET_C, u[6]), 9), "tim_thickness_mm": TIM_FIXED}
        if pulses == 2:
            inputs["gap_s"] = round(_lerp(GAP_S, u[4]), 9)
        ws, we = sa.resolve_stageA({**inputs, "spots": [{"side_mm": 1.0, "x0_mm": 0.0, "y0_mm": 0.0, "x1_mm": 0.0, "y1_mm": 0.0,
                                                          "speed_mm_s": 0.0, "peak_w": 1.0}]})["window"]
        window = we - ws
        spots = []
        for k in range(k_count):
            v = pc.halton(4 * i + k + HALTON_SKIP, 7, s_shift)
            side = round(_lerp(SIDE_MM, v[0]), 9)
            reach = _floor9(sa.DIE_HALF_MM - side / 2 - EDGE_MARGIN_MM)
            ends = [min(reach, max(-reach, round(-reach + 2 * reach * x, 9))) for x in v[1:5]]
            speed = round(_lerp(SPEED_MM_S, v[5]), 9)
            length = math.hypot(ends[2] - ends[0], ends[3] - ends[1])
            if length > 0 and (speed == 0 or length / speed > window):
                speed = math.ceil(length / window * 1e9) / 1e9
                clamped += 1
            density = math.exp(_lerp((math.log(DENSITY_W_MM2[0]), math.log(DENSITY_W_MM2[1])), v[6]))
            spots.append({"side_mm": side, "x0_mm": ends[0], "y0_mm": ends[1], "x1_mm": ends[2], "y1_mm": ends[3], "speed_mm_s": speed,
                          "peak_w": round(density * side * side, 9)})
        inputs["spots"] = spots
        sa.resolve_stageA(inputs)  # refuses (never drops) a design the deck would not write
        designs.append({"job_id": "a" + sha(f"{LABEL}:design:{i:02d}".encode())[:12], "inputs": inputs})
    counts = {"designs": len(designs), "spots": sum(len(d["inputs"]["spots"]) for d in designs), "speed_clamped": clamped,
              "K": {str(k): sum(1 for d in designs if len(d["inputs"]["spots"]) == k) for k in K_VALUES},
              "pulses": {str(p): sum(1 for d in designs if d["inputs"]["pulses"] == p) for p in PULSES}}
    doc = {
        "schema": "carbon.joint.stageA.designs.v1",
        "label": LABEL,
        "public_synthetic": True,
        "seed": {"rule": "HMAC key = sha256(label), public", "key_sha256_hex": hashlib.sha256(LABEL.encode()).hexdigest()},
        "sampler": {"what": "pool_common.halton + Seeds.uniform shift, as f02_stage_plans.draw (index + 20)",
                    "pool_common_sha256": FILE_SHA256["pool_common"], "streams": {"global": 8, "spot": 7}},
        "box": {
            "K": list(K_VALUES), "side_mm": list(SIDE_MM), "speed_mm_s": list(SPEED_MM_S), "edge_margin_mm": EDGE_MARGIN_MM,
            "peak_density_w_mm2": {"range": list(DENSITY_W_MM2), "top_rule": dict(TOP_RECORD), "status": DENSITY_STATUS, "sampling": "log-uniform (RULED 18:14:30Z (4))"},
            "on_time_s": list(ON_TIME_S), "ramp_fraction": list(RAMP_FRACTION), "pulses": list(PULSES), "gap_s": list(GAP_S),
            "h_w_m2_k": {"fixed": H_FIXED, "ruling": "2026-11-21"}, "coolant_c": COOLANT_C, "start_offset_c": list(START_OFFSET_C), "tim_thickness_mm": {"fixed": TIM_FIXED, "ruling": "2026-11-21"},
            "from_signed_box": {"file_sha256": FILE_SHA256["box"], "canonical": BOX_CANONICAL},
        },
        "derived_from_public_train": derived,
        "counts": counts,
        "designs": designs,
    }
    designs_text = json.dumps(doc, indent=1, sort_keys=True) + "\n"
    ordered = sorted((d["job_id"] for d in designs), key=lambda j: sha(j.encode()))
    split = {"schema": "carbon.joint.stageA.split.v1", "label": LABEL, "designs_sha256": sha(designs_text.encode()),
             "rule": "sha256(job_id) ascending; first 14 TRAIN, last 6 HELD_OUT (the half_split rule)",
             "train": ordered[:N_TRAIN], "held_out": ordered[N_TRAIN:]}
    if len(split["train"]) != N_TRAIN or len(split["held_out"]) != N_HELD_OUT or set(split["train"]) & set(split["held_out"]):
        raise SystemExit("refused: the split is not 14 / 6 disjoint")
    return doc, split


def texts(paths=None):
    doc, split = build(paths)
    return json.dumps(doc, indent=1, sort_keys=True) + "\n", json.dumps(split, indent=1, sort_keys=True) + "\n"


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        raise SystemExit(__doc__)
    out = Path(argv[0])
    if (out / "designs.json").exists() or (out / "split.json").exists():
        raise SystemExit("refused: OUT_DIR already holds designs.json / split.json")
    designs_text, split_text = texts()
    out.mkdir(parents=True, exist_ok=True)
    (out / "designs.json").write_bytes(designs_text.encode())
    (out / "split.json").write_bytes(split_text.encode())
    counts = json.loads(designs_text)["counts"]
    print(f"designs.json sha256 {sha(designs_text.encode())}")
    print(f"split.json   sha256 {sha(split_text.encode())}")
    print(f"counts: designs {counts['designs']} spots {counts['spots']} K {counts['K']} pulses {counts['pulses']} "
          f"speed_clamped {counts['speed_clamped']} train {N_TRAIN} held_out {N_HELD_OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
