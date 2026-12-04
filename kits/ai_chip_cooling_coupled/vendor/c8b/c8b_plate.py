"""AI CHIP COOLING C8b PLATE WITH A TABLED HEAT MAP (25 Nov 2026). WRAPS multichannel.py REV 3 (38f30737, never a
third party); edits neither it nor openfoam.py. Runs inside the C8b runner.

THE MAP: the die's underside flux q[i][j] W/m2 on the C3 read grid (30 X segments of 1.0 mm x 50 channel columns of 0.6 mm; c8b_map.py).
OpenFOAM side: the ONE solid changeDictionary line "q uniform <q>;" (multichannel writes it for hotspot_ratio 1) is replaced by a
PatchFunction1 mappedFile with mapMethod nearest, the table points at the 1,500 cell centres (z 0: a common z shifts every distance
equally, so the nearest point is the cell that holds the face centre). The table is written to constant/boundaryData/heated and to
constant/solid/boundaryData/heated (the smoke shows which one the region solver reads). READ side: multichannel.read_plate with its
heat_flux_map replaced by the same nearest-cell lookup, so the face temperature step and diagnostics.heat_in_faces_w use the table q.
HEAT CHECK: heat_in_faces_w (table q at the heated face centres x face area) vs the table integral; printed, and the C8b read refuses
beyond HEAT_CHECK_REL.

PLATE INPUTS (WORKING DECISION): the C3 P0 design (geometry, inlet_c 36.578), hotspot_ratio 1. The plate
box floors heat_load_w at 500 W and flow_lpm_per_kw at 1.25, and the plate tool uses heat_load_w only for the flow (flow = heat_load_w /
1000 x flow_lpm_per_kw L/min) and the replaced q line. So heat_load_w = 500 is a FLOW-LAW input, and flow_lpm_per_kw =
max(1.25, P_map x 1.428979457 / 500): the C3 P0 flow per kW applied to the map power where the box allows it, the box floor below
(P_map < 437.4 W gets 0.625 L/min, more flow per kW than P0). The true heat is the table.
"""

import json
import math
import threading
from pathlib import Path

_READ_LOCK = threading.Lock()

NX, NY = 30, 50
X_EDGES = [float(i) for i in range(NX + 1)]
Y_EDGES = [round(0.6 * j, 9) for j in range(NY)] + [30.0]
P0_INPUTS = {"channel_depth_mm": 2.0, "channel_width_mm": 0.3, "fin_width_mm": 0.3, "flow_lpm_per_kw": 1.428979457,
             "heat_load_w": 1104.90336524, "hotspot_center_mm": 8.350736953, "hotspot_ratio": 1.532815967, "hotspot_width_mm": 1.601822394,
             "hotspot_width_y_mm": 2.020066432, "hotspot_y_mm": 13.324962367, "inlet_c": 36.578007904}  # C3 records 744176d8, P0
FLOW_HEAT_W = 500.0
LPM_LO, LPM_HI = 1.25, 2.0
HEAT_CHECK_REL = 0.01
QMAP_FILE = "c8b_qmap.json"
BD_DIRS = ("constant/boundaryData/heated", "constant/solid/boundaryData/heated")


def refuse(msg):
    raise SystemExit(f"refused: {msg}")


def check_map(q):
    if len(q) != NX or any(len(r) != NY for r in q):
        refuse(f"map is not {NX} x {NY}")
    if not all(isinstance(v, float) and math.isfinite(v) for r in q for v in r):
        refuse("map value not finite")


def map_power_w(q):
    return sum(q[i][j] * (X_EDGES[i + 1] - X_EDGES[i]) * (Y_EDGES[j + 1] - Y_EDGES[j]) * 1e-6 for i in range(NX) for j in range(NY))


def plate_inputs(p_map_w):
    lpm = max(LPM_LO, round(p_map_w * P0_INPUTS["flow_lpm_per_kw"] / FLOW_HEAT_W, 9))
    if lpm > LPM_HI:
        refuse(f"flow per kW {lpm} above the box {LPM_HI}")
    return dict(P0_INPUTS, hotspot_ratio=1.0, heat_load_w=FLOW_HEAT_W, flow_lpm_per_kw=lpm)


def _bin(edges, v):
    if v <= edges[0]:
        return 0
    for k in range(len(edges) - 1):
        if v < edges[k + 1]:
            return k
    return len(edges) - 2


def lookup(q):
    def f(x_mm, y_mm):
        return q[_bin(X_EDGES, x_mm)][_bin(Y_EDGES, y_mm)]
    return f


MAPPED_ENTRY = ("q\n            {\n                type        mappedFile;\n                mapMethod   nearest;\n"
                "                fieldTable  q;\n            }")


def table_texts(q):
    pts, vals = [], []
    for i in range(NX):
        for j in range(NY):
            x = 0.5 * (X_EDGES[i] + X_EDGES[i + 1]) * 1e-3
            y = 0.5 * (Y_EDGES[j] + Y_EDGES[j + 1]) * 1e-3
            pts.append(f"({x!r} {y!r} 0)")
            vals.append(repr(float(q[i][j])))
    n = len(pts)
    return f"{n}\n(\n" + "\n".join(pts) + "\n)\n", f"{n}\n(\n" + "\n".join(vals) + "\n)\n"


def write_case_tabled(mc, q, out, n_channels, **kw):
    """multichannel.write_case of plate_inputs(map power), then the q line swapped for the mapped table and the table files written."""
    check_map(q)
    p = map_power_w(q)
    inputs = plate_inputs(p)
    rec = mc.write_case(inputs, out, n_channels, **kw)
    d = mc.derived(inputs, n_channels, strip_share=kw.get("strip_share", False))
    old = f"q               uniform {d['heat_flux_w_m2']!r};"
    path = Path(out) / "system" / "solid" / "changeDictionaryDict"
    text = path.read_text()
    if text.count(old) != 1:
        refuse("solid changeDictionaryDict has no single uniform q line")
    path.write_text(text.replace(old, MAPPED_ENTRY))
    pts, vals = table_texts(q)
    for bd in BD_DIRS:
        (Path(out) / bd / "0").mkdir(parents=True, exist_ok=True)
        (Path(out) / bd / "points").write_text(pts)
        (Path(out) / bd / "0" / "q").write_text(vals)
    (Path(out) / QMAP_FILE).write_text(json.dumps({"q_w_m2": q, "map_w": p, "x_edges_mm": X_EDGES, "y_edges_mm": Y_EDGES}) + "\n")
    return rec, inputs, p


def read_plate_tabled(mc, case_dir):
    """multichannel.read_plate with heat_flux_map replaced by the table lookup of the case's own c8b_qmap.json; restores it after."""
    qm = json.loads((Path(case_dir) / QMAP_FILE).read_text())
    q = qm["q_w_m2"]
    check_map(q)
    with _READ_LOCK:  # the runner reads passes from parallel threads; the patched module global must hold ONE table at a time
        orig = mc.heat_flux_map
        mc.heat_flux_map = lambda case, n, strip_share=False: lookup(q)
        try:
            rd = mc.read_plate(case_dir)
        finally:
            mc.heat_flux_map = orig
    rd["diagnostics"]["map_w"] = qm["map_w"]
    rd["diagnostics"]["heat_check_rel"] = (rd["diagnostics"]["heat_in_faces_w"] - qm["map_w"]) / qm["map_w"]
    return rd
