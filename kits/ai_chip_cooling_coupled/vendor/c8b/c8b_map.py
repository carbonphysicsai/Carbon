"""AI CHIP COOLING C8b UNDERSIDE MAP (25 Nov 2026). Stdlib. Reads a SOLVED steady or eob die case on a
a Linux host: the flux the die hands the plate, q(x, y) = h (T_underside - T_coolant), averaged over each cell of the plate face grid.

FRAME (WORKING DECISION, printed by the read): die deck x, y in [-15, 15] mm (copper centred) -> plate face X = x + 15 (along
the channels, from the inlet), Y = y + 15 (across the channels); so the die x axis runs along the flow. The plate grid = the C3 read grid:
30 X segments of 1.0 mm x 50 channel columns of 0.6 mm (multichannel REV 3 read.face_temperature_c layout, [i over X][j over Y]).
QUADRATURE: the underside nodes of the deck mesh form a rectilinear grid; T is bilinear on each node quad (trilinear hexes), so each plate
cell is split at the node lines and integrated by 2 x 2 Gauss on every piece: exact for the FE field. ENERGY BAR (fixed): the map
integral sum(q dA) must lie within 1 percent of the deck Robin loss h (int T dA - T_c A) from the masked Underside Int scalars column at the
same time row; else refuse.
"""

import json
import math
from pathlib import Path

NX, NY = 30, 50
X_EDGES = [float(i) for i in range(NX + 1)]
Y_EDGES = [round(0.6 * j, 9) for j in range(NY)] + [30.0]
FRAME_SHIFT_MM = 15.0
ENERGY_BAR_REL = 0.01
G = (0.5 - 0.5 / math.sqrt(3.0), 0.5 + 0.5 / math.sqrt(3.0))


def refuse(msg):
    raise SystemExit(f"refused: {msg}")


def underside_grid(xyz, temp, z_tol=1e-9):
    """(xs_mm, ys_mm, T[ix][iy] K) of the nodes at z = 0, in the plate frame; refuses unless they form a full rectilinear grid."""
    pts = {}
    for (x, y, z), t in zip(xyz, temp):
        if abs(z) <= z_tol:
            k = (round(x * 1e3 + FRAME_SHIFT_MM, 6), round(y * 1e3 + FRAME_SHIFT_MM, 6))
            if k in pts and abs(pts[k] - t) > 1e-9:
                refuse("two underside nodes at one point disagree")
            pts[k] = t
    xs = sorted({k[0] for k in pts})
    ys = sorted({k[1] for k in pts})
    if len(pts) != len(xs) * len(ys):
        refuse("underside nodes are not a full rectilinear grid")
    if abs(xs[0]) > 1e-6 or abs(ys[0]) > 1e-6 or abs(xs[-1] - 30.0) > 1e-6 or abs(ys[-1] - 30.0) > 1e-6:
        refuse("underside is not the 30 x 30 mm copper face")
    return xs, ys, [[pts[(x, y)] for y in ys] for x in xs]


def _locate(edges, v):
    lo, hi = 0, len(edges) - 2
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if edges[mid] <= v:
            lo = mid
        else:
            hi = mid - 1
    return lo


def _bilinear(xs, ys, T, x, y):
    i, j = _locate(xs, x), _locate(ys, y)
    u = (x - xs[i]) / (xs[i + 1] - xs[i])
    v = (y - ys[j]) / (ys[j + 1] - ys[j])
    return ((1 - u) * (1 - v) * T[i][j] + u * (1 - v) * T[i + 1][j] + (1 - u) * v * T[i][j + 1] + u * v * T[i + 1][j + 1])


def _cuts(edges, a, b):
    return [a] + [e for e in edges if a < e < b] + [b]


def cell_integral(xs, ys, T, xa, xb, ya, yb):
    """Exact integral of the bilinear field over [xa, xb] x [ya, yb] (mm2 x K)."""
    tot = 0.0
    cx, cy = _cuts(xs, xa, xb), _cuts(ys, ya, yb)
    for x0, x1 in zip(cx, cx[1:]):
        for y0, y1 in zip(cy, cy[1:]):
            w = (x1 - x0) * (y1 - y0) / 4.0
            for gx in G:
                for gy in G:
                    tot += w * _bilinear(xs, ys, T, x0 + gx * (x1 - x0), y0 + gy * (y1 - y0))
    return tot


def flux_map(xs, ys, T, h, tc_k):
    """q[i][j] W/m2 on the plate grid, and the map integral W."""
    q, total = [], 0.0
    for i in range(NX):
        row = []
        for j in range(NY):
            xa, xb, ya, yb = X_EDGES[i], X_EDGES[i + 1], Y_EDGES[j], Y_EDGES[j + 1]
            area_mm2 = (xb - xa) * (yb - ya)
            mean_t = cell_integral(xs, ys, T, xa, xb, ya, yb) / area_mm2
            qq = h * (mean_t - tc_k)
            row.append(qq)
            total += qq * area_mm2 * 1e-6
        q.append(row)
    return q, total


def robin_w(case_dir, v3, row=-1):
    cols, rows = v3.read_scalars(case_dir)
    ints = [i for i, c in enumerate(cols) if c.startswith("boundary int")]
    if len(ints) != 1:
        refuse(f"underside int columns {len(ints)}")
    meta = json.loads(Path(case_dir, "deck.json").read_text())
    h, tc = meta["case"]["h_w_m2_k"], meta["case"]["coolant_c"] + 273.15
    area = (2 * v3.LAYERS["copper"][0] * v3.MM) ** 2
    return h * (rows[row][ints[0]] - tc * area), rows[row][0]


def read_case(case_dir, v3):
    """The plate-grid flux map of a solved die case, with the energy bar applied."""
    vtus = sorted(Path(case_dir).rglob("final*.vtu"))
    if len(vtus) != 1:
        refuse(f"final vtu count {len(vtus)}")
    meta = json.loads(Path(case_dir, "deck.json").read_text())
    xyz, temp, _, _ = v3._vtu_arrays(case_dir, meta.get("tim_thickness_mm", v3.TIM_MM_DEFAULT))
    xs, ys, T = underside_grid(xyz, temp)
    h, tc = meta["case"]["h_w_m2_k"], meta["case"]["coolant_c"] + 273.15
    q, total = flux_map(xs, ys, T, h, tc)
    rob, t_row = robin_w(case_dir, v3)
    rel = (total - rob) / rob
    if not abs(rel) <= ENERGY_BAR_REL:
        refuse(f"energy bar: map {total:.6f} W vs Robin {rob:.6f} W, rel {rel:.3e}")
    return {"q_w_m2": q, "map_w": total, "robin_w": rob, "energy_rel": rel, "row_t_s": t_row, "h_w_m2_k": h, "coolant_c": tc - 273.15,
            "x_edges_mm": X_EDGES, "y_edges_mm": Y_EDGES, "nodes": [len(xs), len(ys)],
            "frame": "plate X = die x + 15 mm (along the flow, from the inlet), plate Y = die y + 15 mm"}
