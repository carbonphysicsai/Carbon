"""Selftest of coupled_r.py H1 hand-off and flow mapping (26 Nov 2026). SYNTHETIC data only. Linux host:

    python3 -I -B coupled_selftest.py C8B_DIR        (prints PASS n of n or exits 1)
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import c8b_plate as cp  # noqa: E402
import coupled_r as cr  # noqa: E402

OK = []


def t(name, good):
    OK.append((name, bool(good)))


def refused(fn):
    try:
        fn()
    except SystemExit as e:
        return str(e).startswith("refused")
    return False


f = cr.plate_inputs_flow(cp, 0.625, 35.0)
t("flow 0.625 = 500 W x 1.25", f["heat_load_w"] == 500.0 and f["flow_lpm_per_kw"] == 1.25 and f["inlet_c"] == 35.0)
f = cr.plate_inputs_flow(cp, 1.5, 35.0)
t("flow 1.5 = 1200 W x 1.25", abs(f["heat_load_w"] - 1200.0) < 1e-9 and f["flow_lpm_per_kw"] == 1.25)
f = cr.plate_inputs_flow(cp, 2.0, 35.0)
t("flow 2.0 = 1500 W x 1.3333", f["heat_load_w"] == 1500.0 and abs(f["flow_lpm_per_kw"] - 2.0 / 1.5) < 1e-9)
t("every flow gives heat x per-kW / 1000 = flow", all(abs(cr.plate_inputs_flow(cp, x, 35.0)["heat_load_w"] / 1000.0
                                                         * cr.plate_inputs_flow(cp, x, 35.0)["flow_lpm_per_kw"] - x) < 1e-6
                                                     for x in (0.625, 0.8, 1.0, 1.5, 1.875, 2.5, 3.0)))
t("flow 0.40 refused (plate box)", refused(lambda: cr.plate_inputs_flow(cp, 0.40, 35.0)))
t("flow 3.5 refused", refused(lambda: cr.plate_inputs_flow(cp, 3.5, 35.0)))
t("hotspot ratio 1 and P0 geometry", f["hotspot_ratio"] == 1.0 and f["channel_width_mm"] == cp.P0_INPUTS["channel_width_mm"])

NX, NY = cp.NX, cp.NY
q = [[1.0e5] * NY for _ in range(NX)]
tin = 30.0
tout = [40.0] * NY
# uniform q: T_b at cell i centre = tin + 10 x (i + 0.5) / 30; face T = T_b + 5 -> h_eff = 1e5 / 5 = 2e4 everywhere
tf = [[tin + 10.0 * (i + 0.5) / NX + 5.0] * NY for i in range(NX)]
h, tb, ng = cr.h1_map(cp, q, {"face_temperature_c": tf, "outlet_bulk_c_last_cell": tout}, tin)
t("H1 local bulk at cell centres", all(abs(tb[i][0] - (tin + 10.0 * (i + 0.5) / NX)) < 1e-9 for i in range(NX)))
t("H1 h_eff = q / (T_face - T_b)", all(abs(v - 2.0e4) < 1e-6 for r in h for v in r) and ng == 0)
q2 = [r[:] for r in q]
q2[3][7] = 0.0  # a cell with no heat: guarded, takes the mean of the unguarded cells of its column
h2, tb2, ng2 = cr.h1_map(cp, q2, {"face_temperature_c": tf, "outlet_bulk_c_last_cell": tout}, tin)
rest = [h2[i][7] for i in range(NX) if i != 3]
t("H1 q guard: 1 cell, column mean of the rest", ng2 == 1 and abs(h2[3][7] - sum(rest) / len(rest)) < 1e-9 * h2[0][7])
tf3 = [r[:] for r in tf]
tf3[10][7] = tb[10][7] + 0.05  # uniform q, so tb is unchanged: T_face - T_b = 0.05 K, under 0.1 K
h3, _, ng3 = cr.h1_map(cp, q, {"face_temperature_c": tf3, "outlet_bulk_c_last_cell": tout}, tin)
t("H1 dT guard: 1 cell, column mean of the rest", ng3 == 1 and abs(h3[10][7] - 2.0e4) < 1e-6)
t("H1 bad read shape refused", refused(lambda: cr.h1_map(cp, q, {"face_temperature_c": tf[:-1], "outlet_bulk_c_last_cell": tout}, tin)))
t("H1 all guarded refused", refused(lambda: cr.h1_map(cp, q, {"face_temperature_c": [r[:] for r in tb], "outlet_bulk_c_last_cell": tout},
                                                      tin)))

for name, good in OK:
    print(("PASS " if good else "FAIL ") + name)
n = sum(1 for _, g in OK if g)
print(f"COUPLED SELFTEST {'PASS' if n == len(OK) else 'FAIL'} {n} of {len(OK)}")
sys.exit(0 if n == len(OK) else 1)
