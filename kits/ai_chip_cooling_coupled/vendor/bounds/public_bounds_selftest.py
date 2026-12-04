"""Selftest of public_bounds.py (26 Nov 2026). SYNTHETIC designs; the Stage A constants are set by hand to the A1 values
(ON_TIME_S 4 to 8, RAMP 0 to 1, PULSES 1 or 2, GAP 5 to 15, START_OFFSET 0 to 5, SIDE 0.5 to 4, SPEED 0 to 20, density low 0.075722387,
top 2.351938737, margin 0.5) so it runs without the kit; load() on the host checks the same numbers against A1. Host only:

    python3 -I -B public_bounds_selftest.py        (prints PASS n of n or exits 1)
"""

import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import public_bounds as pb  # noqa: E402

pb.set_bounds(on_time=(4.0, 8.0), ramp=(0.0, 1.0), pulses=(1, 2), gap=(5.0, 15.0), offset=(0.0, 5.0), side=(0.5, 4.0),
              speed=(0.0, 20.0), d_low=0.075722387, d_top=2.351938737, margin=0.5)
OK = []


def t(name, good):
    OK.append((name, bool(good)))


def spot(peak=5.0, side=2.0, x0=-3.0, x1=3.0):
    return {"side_mm": side, "x0_mm": x0, "y0_mm": 0.0, "x1_mm": x1, "y1_mm": 0.0, "speed_mm_s": 5.0, "peak_w": peak}


BASE = {"on_time_s": 6.0, "ramp_fraction": 0.5, "pulses": 1, "start_offset_c": 2.0, "spots": [spot(), spot(3.0, 1.5, 4.0, -4.0)],
        "p_total_w": 180.0, "inlet_c": 38.0, "flow_lpm": 1.0}


def with_(**kw):
    d = copy.deepcopy(BASE)
    d.update(kw)
    return d


t("in-box design passes", pb.check(BASE) == [])
case = pb.die_case(BASE)
t("die case: spots + background P minus spots, coolant = inlet", len(case["spots"]) == 3 and abs(case["spots"][-1]["peak_w"] - 172.0)
  < 1e-9 and case["spots"][-1]["side_mm"] == 19.0 and case["coolant_c"] == 38.0 and case["h_w_m2_k"] == 33300.0)
t("4 spots refused", "spots_out_of_bounds" in pb.check(with_(spots=[spot(1.0, 2.0)] * 4)))
t("density above top refused", "spot_density_out_of_bounds" in pb.check(with_(spots=[spot(2.36 * 4.0, 2.0)])))
t("density exactly at top passes", pb.check(with_(spots=[spot(2.351938737 * 4.0, 2.0)])) == [])
t("density below low refused", "spot_density_out_of_bounds" in pb.check(with_(spots=[spot(0.07 * 4.0, 2.0)])))
t("flow 0.5 refused", "flow_out_of_bounds" in pb.check(with_(flow_lpm=0.5)))
t("flow 1.6 refused", "flow_out_of_bounds" in pb.check(with_(flow_lpm=1.6)))
t("flow 0.625 and 1.5 pass", pb.check(with_(flow_lpm=0.625)) == [] and pb.check(with_(flow_lpm=1.5)) == [])
t("P 119 refused, 120 and 240 pass", "p_total_outside_box" in pb.check(with_(p_total_w=119.0)) and pb.check(with_(p_total_w=120.0)) == []
  and pb.check(with_(p_total_w=240.0)) == [])
t("inlet 29 refused", "inlet_outside_box" in pb.check(with_(inlet_c=29.0)))
# (spots above P cannot occur in the box: 3 spots at the top density of the largest side carry at most 3 x 2.352 x 16 = 112.9 W < 120 W)
t("gap without 2 pulses refused", "gap_iff_two_pulses" in pb.check(with_(gap_s=8.0)))
t("2 pulses without gap refused", "gap_iff_two_pulses" in pb.check(with_(pulses=2)))
t("2 pulses with gap passes", pb.check(with_(pulses=2, gap_s=8.0)) == [])
t("spot off die refused", "spot_off_die" in pb.check(with_(spots=[spot(5.0, 2.0, -9.0, 3.0)])))
t("on_time 9 refused", "on_time_outside_box" in pb.check(with_(on_time_s=9.0)))
t("unknown key refused", any(c.startswith("unknown_key") for c in pb.check(with_(h_w_m2_k=33300.0))))
t("missing key refused", any(c.startswith("missing_key") for c in pb.check({k: v for k, v in BASE.items() if k != "flow_lpm"})))
try:
    pb.die_case(with_(flow_lpm=2.0))
    t("die_case refuses an out-of-box design", False)
except SystemExit as e:
    t("die_case refuses an out-of-box design", "flow_out_of_bounds" in str(e))

for name, good in OK:
    print(("PASS " if good else "FAIL ") + name)
n = sum(1 for _, g in OK if g)
print(f"PUBLIC BOUNDS SELFTEST {'PASS' if n == len(OK) else 'FAIL'} {n} of {len(OK)}")
sys.exit(0 if n == len(OK) else 1)
