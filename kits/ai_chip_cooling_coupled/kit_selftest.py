"""Selftest of the kit wrapper and the starter (SYNTHETIC records and rows; no solve, no Docker). Linux host:

python3 -I -B kit_selftest.py        (prints PASS n of n or exits 1)
"""

import json
import math
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit
import starter

OK = []


def t(name, good):
    OK.append((name, bool(good)))
    print(f"{'ok  ' if good else 'FAIL'} {name}", flush=True)


def refused(fn, needle=""):
    try:
        fn()
    except SystemExit as e:
        return str(e).startswith("refused") and needle in str(e)
    return False


def design(p, inlet, flow):
    return {
        "on_time_s": 8.0,
        "ramp_fraction": 0.3,
        "pulses": 1,
        "start_offset_c": 2.0,
        "p_total_w": p,
        "inlet_c": inlet,
        "flow_lpm": flow,
        "spots": [
            {
                "side_mm": 2.0,
                "x0_mm": 0.0,
                "y0_mm": 0.0,
                "x1_mm": 1.0,
                "y1_mm": 1.0,
                "speed_mm_s": 1.0,
                "peak_w": 1.0 + p / 100,
            }
        ],
    }


def fake_out(tmp, rung_label, rung_value):
    out = Path(tmp) / f"out-{rung_label}-{rung_value:.3f}"
    (out / "plan").mkdir(parents=True)
    (out / "run").mkdir()
    d = design(150.0, 35.0, 1.0)
    (out / "plan" / "designs.json").write_text(
        json.dumps(
            {
                "designs": [
                    {"design": "A", "public_design": d},
                    {"design": "B", "public_design": d},
                ]
            }
        )
    )
    (out / "plan" / "kit.json").write_text(
        json.dumps({"rung": rung_label, "window": "burst"})
    )
    rec = {
        "job": "A-result",
        "design": "A",
        "outcome": "CONVERGED",
        "verdict": "CONVERGED",
        "outputs": {"end_of_burst_c": 80.0, "state": "OK"},
        "recorded_only": {
            "rung_final": rung_value,
            "mesh_level": 1,
            "elmer_image": "e",
            "openfoam_image": "o",
        },
    }
    (out / "run" / "records.jsonl").write_text(
        json.dumps({"job": "A-p1-transient", "outcome": "SOLVED"})
        + "\n"
        + json.dumps(rec)
        + "\n"
    )
    return out


def main():
    tmp = tempfile.mkdtemp()
    try:
        # verify: clean kit passes; one flipped byte in a vendored copy is named
        t("verify clean kit", kit.verify() == [])
        vend = Path(tmp) / "vendor"
        shutil.copytree(kit.VENDOR, vend)
        f = vend / "plate" / "multichannel.py"
        f.write_bytes(f.read_bytes() + b"\n")
        real = kit.VENDOR
        kit.VENDOR = vend
        try:
            t(
                "verify names a changed vendored file",
                kit.verify() == ["vendor/plate/multichannel.py"],
            )
        finally:
            kit.VENDOR = real

        # read: the level is printed per output; a record at another rung than the run is refused; a missing design is NO_RESULT
        rows = kit.read(fake_out(tmp, "r1", 1.0))
        a = rows[0]
        t(
            "read level per output",
            a["outputs"]["end_of_burst_c"]["level"]["plate_rung"] == "r1"
            and a["outputs"]["state"]["level"]["window"] == "burst",
        )
        t(
            "read missing design is NO_RESULT",
            rows[1]["verdict"] == "NO_RESULT" and rows[1]["outputs"] == {},
        )
        t(
            "read refuses a rung mismatch",
            refused(lambda: kit.read(fake_out(tmp, "r1", math.sqrt(2.0))), "rung"),
        )
        t(
            "read r141 label",
            kit.read(fake_out(tmp, "r141", math.sqrt(2.0)))[0]["outputs"][
                "end_of_burst_c"
            ]["level"]["plate_rung"]
            == "r141",
        )

        # read_designs: repeated or unsafe ids refused
        p = Path(tmp) / "d.json"
        p.write_text(
            json.dumps(
                {
                    "designs": [
                        dict(design(150, 35, 1), design="x"),
                        dict(design(150, 35, 1), design="x"),
                    ]
                }
            )
        )
        t("repeat id refused", refused(lambda: kit.read_designs(p), "repeat"))
        p.write_text(json.dumps({"designs": [dict(design(150, 35, 1), design="../x")]}))
        t("unsafe id refused", refused(lambda: kit.read_designs(p)))

        # starter: recovers an exact linear law; refuses mixed levels; skips NOT_CONVERGED rows
        def row(p_w, inlet, flow, level="r1", verdict="CONVERGED"):
            y = 5.0 + 0.2 * p_w + 0.9 * inlet + 3.0 / flow
            lv = {"plate_rung": level}
            return {
                "verdict": verdict,
                "inputs": design(p_w, inlet, flow),
                "outputs": {"end_of_burst_c": {"value": y, "level": lv}},
            }

        grid = [
            row(120 + 10 * i, 30 + (i * 7) % 15, 0.625 + 0.07 * ((i * 5) % 12))
            for i in range(13)
        ]
        grid[3]["inputs"]["on_time_s"], grid[5]["inputs"]["pulses"] = 9.0, 2
        grid[7]["inputs"]["spots"].append(
            dict(grid[7]["inputs"]["spots"][0], peak_w=0.5)
        )
        m = starter.fit_rows(grid + [row(200, 40, 1.0, verdict="NOT_CONVERGED")])
        got = starter.predict(m, design(175.0, 37.0, 0.9))["end_of_burst_c"]
        t(
            "starter recovers a linear law",
            abs(got["value"] - (5.0 + 0.2 * 175 + 0.9 * 37 + 3.0 / 0.9)) < 1e-3
            and got["level"] == "r1",
        )
        t(
            "starter refuses mixed levels",
            refused(
                lambda: starter.fit_rows(grid + [row(150, 35, 1.0, level="r141")]),
                "level",
            ),
        )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    n = sum(g for _, g in OK)
    print(f"{'PASS' if n == len(OK) else 'FAIL'} {n} of {len(OK)}")
    return 0 if n == len(OK) else 1


if __name__ == "__main__":
    raise SystemExit(main())
