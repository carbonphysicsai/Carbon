"""AI CHIP COOLING COUPLED RECORD READ (26 Nov 2026). Stdlib, no solve. Recomputes each design's convergence verdict from the per-pass
die records of a coupled_r.py run, exactly as coupled_r.one_design does (CONVERGED iff end_of_burst_c and peak_top_c moved under 0.25 U
between pass 2 and pass 3). Written because coupled_r REV 3 (f5d1e944, the S000 smoke) writes its final result without the outcome key
and crashes there (a known bug); every die record is written before that, so nothing is lost. Linux host:

    python3 -I -B coupled_read.py RECORDS.jsonl:SHA256 U_FILE.json:SHA256        (U_FILE = JSON {output: scale})
"""

import hashlib
import json
import sys
from pathlib import Path

U = {}  # REV 2: scales from the second argument U_FILE:SHA, no value in this file
CONV_FRAC = 0.25


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    p, want = argv[1].rsplit(":", 1)
    raw = Path(p).read_bytes()
    if hashlib.sha256(raw).hexdigest() != want:
        raise SystemExit("refused: records sha differs")
    uf, uw = argv[2].rsplit(":", 1)
    if hashlib.sha256(Path(uf).read_bytes()).hexdigest() != uw:
        raise SystemExit("refused: U file sha differs")
    U.update({k: float(v) for k, v in json.loads(Path(uf).read_text()).items()})
    recs = {}
    for line in raw.decode().splitlines():
        if line.strip():
            r = json.loads(line)
            recs[r["job"]] = r
    designs = sorted({j.split("-p")[0] for j in recs if "-p1-transient" in j})
    for n in designs:
        outs, status = [], "OK"
        for k in (1, 2, 3):
            r = recs.get(f"{n}-p{k}-transient")
            if r is None or r.get("outcome") != "SOLVED":
                status = f"PASS {k} TRANSIENT {None if r is None else r.get('outcome')}"
                break
            outs.append(r["outputs"])
        if status != "OK":
            print(f"DESIGN {n} {status}")
            continue
        moves = {o: (outs[2][o] - outs[1][o]) / U[o] for o in U}
        conv = all(abs(v) < CONV_FRAC for v in moves.values())
        plates = [recs.get(f"{n}-p{k}-plate-A") for k in (1, 2)]
        print(f"DESIGN {n} {'CONVERGED' if conv else 'NOT_CONVERGED'} moves_u_p2_p3 {json.dumps(moves, sort_keys=True)}")
        for k, o in enumerate(outs, 1):
            print(f"  pass {k} outputs {json.dumps(o, sort_keys=True)}")
        for k, pr in enumerate(plates, 1):
            if pr:
                print(f"  plate pass {k}: {pr.get('outcome')} wall {pr.get('wall_s')} map {pr.get('map_w')} energy {json.dumps(pr.get('energy'))}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
