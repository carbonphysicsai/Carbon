"""AI CHIP COOLING C8b DESIGN PICK (25 Nov 2026). Stdlib, no solve. PUBLIC TRAIN v1 rows only.

    python3 -I -B c8b_pick.py TRAIN.jsonl:SHA256 OUT_DIR        (writes OUT_DIR/c8b_designs.json; refuses an OUT_DIR that holds it)

RULE (fixed before any C8b solve, fixed rule): eligible = TRAIN v1 rows with status OK and 1 to 3 spots (one slot is left for the
background spot, deck MAX_SPOTS 4). Order by spot power = sum of the row spot peak_w, highest first, ties by
sha256("carbon.joint.c8b.v1" + case_id) (plain concatenation, hex ascending). Designs 1 and 2 = the 2 highest; design 3 = the first of the
rest in sha order alone. P = 440, 440, 360 W (below the 1-D fold of about 470 W at h 33,300).
DIE CASE (c1_glue form): the row own spots and duty unchanged plus ONE background spot, side 19 mm, centred, still, peak_w = P minus the
row spot power. h 33,300 and coolant 54.6 as the row has them (pass 1 = uniform Robin; the plate answers in pass 2).
"""

import hashlib
import json
import sys
from pathlib import Path

LABEL = "carbon.joint.c8b.v1"
P_W = (440.0, 440.0, 360.0)
BG_SIDE_MM = 19.0
MAX_SPOTS = 4
H_PASS1, COOLANT_C = 33300.0, 54.6


def refuse(msg):
    raise SystemExit(f"refused: {msg}")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def key(case_id):
    return sha((LABEL + case_id).encode())


def load(spec):
    p, want = spec.rsplit(":", 1)
    raw = Path(p).read_bytes()
    if sha(raw) != want:
        refuse(f"{Path(p).name} sha differs")
    rows = [json.loads(line) for line in raw.decode().splitlines() if line.strip()]
    ids = [r["case_id"] for r in rows]
    if len(set(ids)) != len(ids):
        refuse("case_id twice in TRAIN")
    return rows


def spot_w(r):
    return sum(float(s["peak_w"]) for s in r["inputs"]["spots"])


def die_case(inputs, p_w):
    spots = [dict(s) for s in inputs["spots"]]
    if not 1 <= len(spots) <= MAX_SPOTS - 1:
        refuse("no slot left for the background spot")
    if float(inputs["h_w_m2_k"]) != H_PASS1 or float(inputs["coolant_c"]) != COOLANT_C:
        refuse("row h or coolant is not the TRAIN v1 Robin")
    bg = p_w - sum(float(s["peak_w"]) for s in spots)
    if not bg > 0:
        refuse("row spots already exceed P")
    out = {k: v for k, v in inputs.items() if k != "spots"}
    out["spots"] = spots + [{"side_mm": BG_SIDE_MM, "x0_mm": 0.0, "y0_mm": 0.0, "x1_mm": 0.0, "y1_mm": 0.0, "speed_mm_s": 0.0,
                             "peak_w": round(bg, 9)}]
    return out


def pick(rows):
    ok = [r for r in rows if r.get("status") == "OK" and 1 <= len(r["inputs"]["spots"]) <= MAX_SPOTS - 1]
    if len(ok) < 3:
        refuse("fewer than 3 eligible rows")
    by_power = sorted(ok, key=lambda r: (-spot_w(r), key(r["case_id"])))
    top = by_power[:2]
    rest = sorted((r for r in ok if r not in top), key=lambda r: key(r["case_id"]))
    chosen = top + rest[:1]
    designs = []
    for n, (r, p) in enumerate(zip(chosen, P_W), 1):
        designs.append({"design": f"D{n}", "train_case": r["case_id"], "why": "top spot power" if n < 3 else "first by sha order",
                        "spot_w": spot_w(r), "p_w": p, "n_spots": len(r["inputs"]["spots"]), "inputs": die_case(r["inputs"], p),
                        "train_outputs": r["outputs"]})
    return {"eligible": len(ok), "label": LABEL, "designs": designs}


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    out = Path(argv[2])
    if (out / "c8b_designs.json").exists():
        refuse("OUT_DIR already holds c8b_designs.json")
    res = pick(load(argv[1]))
    out.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(res, indent=1, sort_keys=True) + "\n").encode()
    (out / "c8b_designs.json").write_bytes(raw)
    print(f"C8B PICK LAYOUT: eligible {res['eligible']} (status OK, 1 to 3 spots); P {list(P_W)} W; background side {BG_SIDE_MM} mm")
    for d in res["designs"]:
        print(f"  {d['design']} {d['train_case']} {d['why']} spots {d['n_spots']} spot_w {d['spot_w']:.6f} P {d['p_w']} "
              f"background_w {d['inputs']['spots'][-1]['peak_w']}")
    print("c8b_designs.json", sha(raw))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
