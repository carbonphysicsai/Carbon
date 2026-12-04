"""AI CHIP COOLING DIE DECK WITH A SPATIAL COOLING MAP (26 Nov 2026). WRAPS the
pinned Stage A deck f02_deck_stageA.py (44d3095a) through c8b_deck (the C8b kit); edits no pinned file. Writes decks only; the solve runs
on a Linux host.

WHAT CHANGES (one thing): the copper underside, boundary 1 of the v3 mesh (30 x 30 mm, bottom of the copper), is split into ONE boundary
per mesh cell of the level (1 mm at level 1: 30 x 30 = 900 cells), each with its own Heat Transfer Coefficient h_c and External
Temperature T_c. Everything else is the Stage A deck byte for byte (die-top tabled source, steps, probes, masks, leakage, tables).
  boundary ids: cell c = j * nu + i (i along x, j along y, both from -15 mm, nu = 30 / cell mm): c = 0 keeps id 1 (BC 1); c >= 1 gets id
  1 + n_top + c, after the n_top = (20 / cell mm)^2 die-top cell ids 2 .. 1 + n_top of Stage A, so the BC numbers stay consecutive.
  Each underside BC carries the "Underside Int" mask flag (Stage A REV 4) so the masked boundary int still covers the whole underside.
MAP INPUT: cell_map(h, text) with h[i][j], text[i][j] on the nu x nu cells, or plate_to_cells(h, text, x_edges, y_edges) from any
rectilinear map in the PLATE frame (X = x + 15, Y = y + 15 mm, see the deck frame): per die cell, the area average of h and of
h x T_ext over the overlapping plate cells, T_c = avg(h T_ext) / avg(h); so the cell heat h_c (T - T_c) equals the plate cells' summed
heat exactly when T is uniform in the cell.
ENERGY (energy_out_w): from the final VTU, sum over underside cells of h_c x the exact bilinear integral of (T - T_c) over the cell (the
FE field is bilinear on each 1 mm quad), W. For a steady deck it must equal the mean source plus leakage; for a transient deck it is the
loss at the final time.
REPRODUCE CHECK (proposed): a CONSTANT map h 33,300, T 54.6 C must reproduce an unchanged TRAIN v1 record within 0.1 U.
"""

import json
import math
import shutil
from pathlib import Path

LABEL = "carbon.joint.hmap.deck.v1"
COPPER_HALF_MM = 15.0
HMAP_TOL = 1e-9

_M = {}


def refuse(msg):
    raise SystemExit(f"refused: {msg}")


def bind(c8b_deck_module):
    """The C8b deck module after its load(deck_dir, stagea): this module uses its pinned Stage A and v3."""
    _M["cd"] = c8b_deck_module
    return c8b_deck_module


def _a():
    if "cd" not in _M:
        refuse("call bind(c8b_deck) after c8b_deck.load(...)")
    return _M["cd"]._a()


def cells_per_side(level=1):
    a = _a()
    h = a.cell_mm(level)
    nu = int(round(2 * COPPER_HALF_MM / h))
    if abs(nu * h - 2 * COPPER_HALF_MM) > 1e-9:
        refuse("copper side is not a whole number of cells")
    return nu, h


def cell_map(h, text, level=1):
    nu, _ = cells_per_side(level)
    if len(h) != nu or len(text) != nu or any(len(r) != nu for r in h) or any(len(r) != nu for r in text):
        refuse(f"map is not {nu} x {nu}")
    for r1, r2 in zip(h, text):
        for hv, tv in zip(r1, r2):
            if not (isinstance(hv, float) and math.isfinite(hv) and hv > 0 and isinstance(tv, float) and math.isfinite(tv)):
                refuse("map value not finite, or h not positive")
    return {"h": h, "text": text, "nu": nu}


def constant_map(h0, t0, level=1):
    nu, _ = cells_per_side(level)
    return cell_map([[float(h0)] * nu for _ in range(nu)], [[float(t0)] * nu for _ in range(nu)], level)


def plate_to_cells(hp, tp, x_edges, y_edges, level=1):
    """Plate-frame map (hp[i][j] over x_edges[i]..[i+1], y_edges[j]..[j+1], mm, 0..30) -> die cells: area averages of h and h T."""
    nu, cmm = cells_per_side(level)
    if abs(x_edges[0]) > 1e-9 or abs(y_edges[0]) > 1e-9 or abs(x_edges[-1] - 30.0) > 1e-9 or abs(y_edges[-1] - 30.0) > 1e-9:
        refuse("plate map does not span 0 to 30 mm")
    H = [[0.0] * nu for _ in range(nu)]
    HT = [[0.0] * nu for _ in range(nu)]
    for i in range(nu):
        xa, xb = i * cmm, (i + 1) * cmm
        for j in range(nu):
            ya, yb = j * cmm, (j + 1) * cmm
            for p in range(len(x_edges) - 1):
                ox = min(xb, x_edges[p + 1]) - max(xa, x_edges[p])
                if ox <= 0:
                    continue
                for q in range(len(y_edges) - 1):
                    oy = min(yb, y_edges[q + 1]) - max(ya, y_edges[q])
                    if oy <= 0:
                        continue
                    H[i][j] += hp[p][q] * ox * oy
                    HT[i][j] += hp[p][q] * tp[p][q] * ox * oy
    area = cmm * cmm
    h = [[H[i][j] / area for j in range(nu)] for i in range(nu)]
    t = [[HT[i][j] / H[i][j] for j in range(nu)] for i in range(nu)]
    return cell_map(h, t, level)


def _retag_underside(case_dir, level, n_top):
    """Underside quads (bc 1) -> one id per cell from each quad centroid (mesh.nodes, m); refuses unless each cell gets one quad."""
    nu, cmm = cells_per_side(level)
    mdir = Path(case_dir) / "mesh"
    xy = {}
    for line in (mdir / "mesh.nodes").read_text().splitlines():
        p = line.split()
        if len(p) == 5:
            xy[int(p[0])] = (float(p[2]) * 1e3, float(p[3]) * 1e3)
    seen = [0] * (nu * nu)
    lines = []
    for line in (mdir / "mesh.boundary").read_text().splitlines():
        p = line.split()
        if len(p) == 9 and p[1] == "1":
            ids = [int(v) for v in p[5:]]
            cx = sum(xy[v][0] for v in ids) / 4
            cy = sum(xy[v][1] for v in ids) / 4
            i, j = int(math.floor((cx + COPPER_HALF_MM) / cmm)), int(math.floor((cy + COPPER_HALF_MM) / cmm))
            if not (0 <= i < nu and 0 <= j < nu):
                refuse("underside quad outside the copper")
            c = j * nu + i
            seen[c] += 1
            p[1] = "1" if c == 0 else str(1 + n_top + c)
            line = " ".join(p)
        lines.append(line)
    if any(s != 1 for s in seen):
        refuse("underside cells not one quad each")
    (mdir / "mesh.boundary").write_text("\n".join(lines) + "\n")


def _bc1_text(case):
    """The Stage A BC 1 block exactly as written (v3._bc(1, ..., robin) plus the Stage A Underside Int line after the Name)."""
    a = _a()
    v3 = a._v3()
    text = v3._bc(1, "underside", 1, robin=(case["h_w_m2_k"], case["coolant_c"] + 273.15))
    old = 'Boundary Condition 1\n  Target Boundaries(1) = 1\n  Name = "underside"\n'
    if not text.startswith(old):
        refuse("v3 BC 1 text not as read")
    return text.replace(old, old + f"  {a.UNDERSIDE_INT_MASK} = Logical True\n", 1)


def _cell_bc(index, target, i, j, h, t_c):
    a = _a()
    return "\n".join([f"Boundary Condition {index}", f"  Target Boundaries(1) = {target}", f'  Name = "underside cell {i} {j}"',
                      f"  {a.UNDERSIDE_INT_MASK} = Logical True", f"  Heat Transfer Coefficient = {float(h)!r}",
                      f"  External Temperature = {float(t_c) + 273.15!r}", "  Save Scalars = Logical True", "End", ""])  # as v3 BC 1


def apply_map(case_dir, case, cmap, level=1):
    """Edit a written Stage A case dir in place: retag the underside and replace BC 1 by the per-cell BCs (cell 0 keeps BC 1)."""
    a = _a()
    n_top = a.cells_per_side(level) ** 2
    nu = cmap["nu"]
    _retag_underside(case_dir, level, n_top)
    p = Path(case_dir) / "case.sif"
    text = p.read_text()
    old = _bc1_text(case)
    if text.count(old) != 1:
        refuse("Stage A BC 1 block not found exactly once")
    first = _cell_bc(1, 1, 0, 0, cmap["h"][0][0], cmap["text"][0][0])
    text = text.replace(old, first)
    rest = "".join(_cell_bc(1 + n_top + c, 1 + n_top + c, c % nu, c // nu, cmap["h"][c % nu][c // nu], cmap["text"][c % nu][c // nu])
                   for c in range(1, nu * nu))
    if not text.endswith("End\n"):
        refuse("sif does not end with a BC block")
    p.write_text(text + rest)
    meta = json.loads((Path(case_dir) / "deck.json").read_text())
    meta["hmap"] = {"label": LABEL, "level": level, "cells_per_side": nu, "n_top": n_top, "h_w_m2_k": cmap["h"], "text_c": cmap["text"],
                    "h_area_w_k": sum(map(sum, cmap["h"])) * (a.cell_mm(level) * 1e-3) ** 2}
    (Path(case_dir) / "deck.json").write_text(json.dumps(meta, indent=1) + "\n")
    return meta["hmap"]


def write_transient_hmap(case, out, law, cmap, level=1, cut_at_we=False):
    """The Stage A transient deck (or its eob cut, c8b decision 1) with the map applied; built in OUT.partial, renamed when complete."""
    cd = _M["cd"]
    out = Path(out)
    tmp = out.with_name(out.name + ".partial")
    if out.exists() or tmp.exists():
        refuse("hmap out exists")
    (cd.write_eob if cut_at_we else cd.write_transient)(case, tmp, law)
    try:
        apply_map(tmp, case, cmap, level)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    tmp.rename(out)
    return json.loads((out / "deck.json").read_text())


def write_steady_hmap(case, out, law, window, cmap, level=1):
    cd = _M["cd"]
    out = Path(out)
    tmp = out.with_name(out.name + ".partial")
    if out.exists() or tmp.exists():
        refuse("hmap out exists")
    cd.write_steady(case, tmp, law, window, level)
    try:
        apply_map(tmp, case, cmap, level)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    tmp.rename(out)
    return json.loads((out / "deck.json").read_text())


def energy_out_w(case_dir, c8b_map_module):
    """Sum over underside cells of h_c x exact integral of (T - T_c) on the final VTU, W (plate frame via c8b_map.underside_grid)."""
    a = _a()
    v3 = a._v3()
    meta = json.loads((Path(case_dir) / "deck.json").read_text())
    hm = meta["hmap"]
    nu, cmm = hm["cells_per_side"], 2 * COPPER_HALF_MM / hm["cells_per_side"]
    xyz, temp, _, _ = v3._vtu_arrays(case_dir, meta.get("tim_thickness_mm", v3.TIM_MM_DEFAULT))
    xs, ys, T = c8b_map_module.underside_grid(xyz, temp)
    tot = 0.0
    for i in range(nu):
        for j in range(nu):
            integ = c8b_map_module.cell_integral(xs, ys, T, i * cmm, (i + 1) * cmm, j * cmm, (j + 1) * cmm)  # mm2 K
            tot += hm["h_w_m2_k"][i][j] * (integ - (hm["text_c"][i][j] + 273.15) * cmm * cmm) * 1e-6
    return tot


def robin_from_bc_columns(case_dir, row=-1):
    """REV 2 (hmap run 1: the Underside Int mask on 900 BCs gives ONE boundary-int column PER BC, labelled 'over bc N'):
    the solver-side heat out = sum over underside cells of h_c x (column_c - T_c x cell area), W, at the scalars row `row`. Refuses
    unless there is exactly one column per underside cell and no other boundary-int column."""
    import re

    a = _a()
    v3 = a._v3()
    meta = json.loads((Path(case_dir) / "deck.json").read_text())
    hm = meta["hmap"]
    nu, n_top = hm["cells_per_side"], hm["n_top"]
    cell_m2 = (2 * COPPER_HALF_MM / nu * 1e-3) ** 2
    cols, rows = v3.read_scalars(case_dir)
    ints = [i for i, c in enumerate(cols) if c.startswith("boundary int")]
    found = {}
    for i in ints:
        m = re.search(r"over bc (\d+)\s*$", cols[i])
        if not m:
            refuse(f"boundary int column without a bc index: {cols[i][:60]}")
        n = int(m.group(1))
        c = 0 if n == 1 else n - 1 - n_top
        if not (0 <= c < nu * nu) or (n != 1 and n < 2 + n_top) or c in found:
            refuse(f"boundary int column for bc {n} is not one underside cell")
        found[c] = i
    if len(found) != nu * nu:
        refuse(f"underside columns {len(found)} of {nu * nu}")
    tot = 0.0
    for c, i in found.items():
        ii, jj = c % nu, c // nu
        tot += hm["h_w_m2_k"][ii][jj] * (rows[row][i] - (hm["text_c"][ii][jj] + 273.15) * cell_m2)
    return tot


def flux_map_hmap(case_dir, c8b_map_module, energy_rel=0.01):
    """REV 3 (26 Nov): the plate-grid flux map of a solved h-map deck with ANY map: per plate cell, the exact integral of
    h_c (T - T_c) over its pieces cut by the die-cell lines (h_c, T_c the die cell's), / the plate cell area, W/m2; energy bar against
    the solver per-BC Robin (robin_from_bc_columns), else refuse. c8b_map.read_case must never be used on an h-map deck (900 columns)."""
    cm = c8b_map_module
    meta = json.loads((Path(case_dir) / "deck.json").read_text())
    hm = meta["hmap"]
    nu = hm["cells_per_side"]
    cmm = 2 * COPPER_HALF_MM / nu
    a = _a()
    v3 = a._v3()
    vtus = sorted(Path(case_dir).rglob("final*.vtu"))
    if len(vtus) != 1:
        refuse(f"final vtu count {len(vtus)}")
    xyz, temp, _, _ = v3._vtu_arrays(case_dir, meta.get("tim_thickness_mm", v3.TIM_MM_DEFAULT))
    xs, ys, T = cm.underside_grid(xyz, temp)
    die_edges = [k * cmm for k in range(nu + 1)]
    q, total = [], 0.0
    for i in range(cm.NX):
        row = []
        xa, xb = cm.X_EDGES[i], cm.X_EDGES[i + 1]
        for j in range(cm.NY):
            ya, yb = cm.Y_EDGES[j], cm.Y_EDGES[j + 1]
            heat = 0.0  # W
            for x0, x1 in zip(cm._cuts(die_edges, xa, xb), cm._cuts(die_edges, xa, xb)[1:]):
                ci = min(nu - 1, int((0.5 * (x0 + x1)) // cmm))
                for y0, y1 in zip(cm._cuts(die_edges, ya, yb), cm._cuts(die_edges, ya, yb)[1:]):
                    cj = min(nu - 1, int((0.5 * (y0 + y1)) // cmm))
                    integ = cm.cell_integral(xs, ys, T, x0, x1, y0, y1)  # mm2 K
                    heat += hm["h_w_m2_k"][ci][cj] * (integ - (hm["text_c"][ci][cj] + 273.15) * (x1 - x0) * (y1 - y0)) * 1e-6
            area_m2 = (xb - xa) * (yb - ya) * 1e-6
            row.append(heat / area_m2)
            total += heat
        q.append(row)
    rob = robin_from_bc_columns(case_dir)
    rel = (total - rob) / rob
    if not abs(rel) <= energy_rel:
        refuse(f"energy bar: map {total:.6f} W vs per-BC Robin {rob:.6f} W, rel {rel:.3e}")
    return {"q_w_m2": q, "map_w": total, "robin_w": rob, "energy_rel": rel}
