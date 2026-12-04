# AI Chip Cooling coupled solve kit: miner guide

This kit solves a coupled chip and cold-plate design yourself, with the same solver code as Carbon's reference method. Use
it to make your own training rows, check a model against real solves, and learn how the die and the plate move each other.

## What a design is

A design is one JSON object. The kit checks every design against the public bounds before it writes any file.

| Key | Meaning | Public bounds |
|---|---|---|
| `on_time_s` | burst on-time, s | 4.0 to 8.0 |
| `ramp_fraction` | share of the on-time spent ramping | 0.0 to 1.0 |
| `pulses` | number of bursts | 1 or 2 |
| `gap_s` | gap between the two bursts, s (only when `pulses` is 2, and then required) | 5.0 to 15.0 |
| `start_offset_c` | die start temperature above the coolant inlet, K | 0.0 to 5.0 |
| `spots` | 1 to 3 moving heat spots (below) | 1 to 3 spots |
| `p_total_w` | total die power, W; the power not in your spots goes to a centred 19 mm background spot | 120 to 240 |
| `inlet_c` | coolant inlet temperature, C | 30 to 45 |
| `flow_lpm` | coolant flow through the plate, L/min | 0.625 to 1.5 |

Each spot is `{"side_mm", "x0_mm", "y0_mm", "x1_mm", "y1_mm", "speed_mm_s", "peak_w"}`. The spot is square, starts at (x0, y0),
travels to (x1, y1) at `speed_mm_s` during the burst, and carries `peak_w` at its peak.

| Spot key | Public bounds |
|---|---|
| `side_mm` | 0.5 to 4.0 |
| `speed_mm_s` | 0.0 to 20.0 |
| peak density `peak_w / side_mm^2` | 0.075722387 to 2.351938737 W/mm2 (the top is recomputed from the signed leakage law each time the kit loads) |
| position | every corner of the spot stays 0.5 mm inside the 20 x 20 mm die, at both ends of its path |
| total | the spot powers add up to less than `p_total_w` |

The cold plate is fixed: 50 parallel copper channels under a 30 x 30 mm footprint. Your design sets its flow and inlet. The plate's
heat comes from the die.

`starter_designs.json` holds 100 public starter designs inside these bounds. `kit.py` accepts that file as it is.

## What a solve returns

The die outputs (Stage A deck), per design:

| Output | Meaning |
|---|---|
| `state` | `OK`, `RUNAWAY` (thermal runaway: a state, never a number) or `REFERENCE_INVALID` |
| `peak_burst_c` | die-top maximum during the burst, C |
| `peak_top_c` | die-top maximum over the whole run, C |
| `end_of_burst_c` | die-top maximum at the end of the burst, C |
| `time_to_throttle_s` | first crossing of 95 C, s, or `NOT_REACHED` |
| `margin_to_95_c` (derived, not printed by the deck) | 95.0 minus `peak_top_c` of the final pass, K; positive means the die stays below 95 C |
| `recovery_s` | time to fall back under 85 C, s, or `NOT_REACHED` / `NOT_RECOVERED` |
| `hotspot` | (x, y) mm of the hottest die-top point at 5 fixed times in the burst |

The exam grades 3 outputs, in this order: `end_of_burst_c`, `peak_top_c`, `margin_to_95_c` (the exam's `facts.json`). A
submission answers those 3 for each design. The other outputs are training data only: they are not asked and not graded. A
prediction must keep `peak_top_c` at or above `end_of_burst_c`, and both at or above the coolant inlet temperature.

`kit.py read` writes `results.json`. Each output sits beside its LEVEL: the plate mesh rung (`r1`, or the finer `r141`), the die mesh
level, the plate-load window, and the solver images. Train and compare at one level at a time.

## How the coupling works

Each design runs 3 die passes and 2 plate passes:

1. Die transient with a uniform cooling coefficient at the inlet temperature.
2. Steady die at the burst mean, which gives the heat map on the die underside.
3. Plate solve with that heat map, at your flow and inlet. This gives a local cooling map h(x, y) and T(x, y).
4. Die transient again with the plate's cooling map, then once more after a second plate pass.

The verdict is `CONVERGED` when every output named in your scales file (`--u-file`, JSON `{"end_of_burst_c": K, "peak_top_c": K}`)
moved by less than a quarter of its scale between the last two die passes. Otherwise it is `NOT_CONVERGED`. The kit holds no scale value:
choose your own. A failed solve is typed, for example a runaway or an infrastructure failure, and is
never reported as a number.

## Run it

Linux and Docker are needed. Run these from the kit folder:

```
git clone https://github.com/carbonphysicsai/Carbon.git
cd Carbon/kits/ai_chip_cooling_coupled
CARBON="$(git rev-parse --show-toplevel)"                           # MANIFEST.json pins the files the kit uses
python3 -I -B kit.py install-plate --repo "$CARBON"                    # puts the plate tool in place
python3 -I -B kit.py verify --repo "$CARBON"                           # every pinned file by sha, the plate tool included
bash "$CARBON"/scripts/dev/reference_packages/elmer/build.sh            # Elmer image from its sources lock
docker pull opencfd/openfoam-default@sha256:33fb575aa9980d2bc42fd58c75ae698c489293ba30c991380fe3f899c622f319
python3 -I -B local_check.py --repo "$CARBON"                          # seconds: the kit is whole and the guard works
python3 -I -B kit.py check my_designs.json                          # the guard only
python3 -I -B kit.py solve my_designs.json --repo "$CARBON" --out OUT --memory-gib 8 --u-file u.json --lanes 4 [--rung r141] [--elmer-image ID]
python3 -I -B kit.py read OUT
python3 -I -B starter.py fit OUT/results.json model.json            # a small baseline, one level
python3 -I -B starter.py predict model.json new_designs.json pred.json
```

`my_designs.json` is `{"designs": [{"design": "my-1", ...design keys...}]}`. Design ids use letters, digits, `.`, `_` and `-` only
(at most 64 characters).

Run ONE solve per design id per machine at a time, including two rungs (`r1` and `r141`) of the same design. The solver names its
containers after the design id and clears an old container of that name before it starts. A second solve of the same id would
therefore kill the first one's running container. `kit.py solve` refuses to start while a container of any of its design ids is
running. To solve a second rung beside the first, give the design a different id.

Cost per design: at `r141`, one plate pass MEASURED 20.2 to 20.6 h of wall time with 12 one-core lanes busy on a 16-core desktop
host, so about 41 h a design for its 2 plate passes (README, Levels). At `r1`, about 4 to 5 core-hours (ESTIMATE, idle host); a
loaded host is slower. Each solve uses 1 core, so `--lanes` sets how many designs run at once. Memory is about 1 GiB per plate
solve at `r1`, 2.5 GiB at `r141`, and 2 GiB per die solve.

If you built the Elmer image yourself and its id differs from the pinned one, pass it with `--elmer-image`. The results record both
ids.

## Refusal codes

A file with any refused design is refused whole, before anything runs. The codes are:

| Code | Means |
|---|---|
| `missing_key:<k>`, `unknown_key:<k>`, `design_not_a_dict` | the design's keys are wrong |
| `on_time_outside_box`, `ramp_outside_box`, `pulses_outside_box`, `gap_outside_box`, `start_offset_outside_box` | a burst value is outside its bounds |
| `gap_iff_two_pulses` | `gap_s` was given without 2 pulses, or is missing with 2 |
| `spots_not_a_list`, `spot_fields` | the spot list or a spot's fields are wrong |
| `spots_out_of_bounds` | fewer than 1 or more than 3 spots |
| `spot_side_outside_box`, `spot_speed_outside_box`, `spot_power_not_positive` | a spot value is outside its bounds |
| `spot_density_out_of_bounds` | a spot's peak density is above the top or below the low end |
| `spot_off_die` | a spot comes closer than 0.5 mm to the die edge |
| `p_total_outside_box`, `spots_exceed_p_total` | the total power is outside its bounds, or the spots carry all of it |
| `inlet_outside_box` | the inlet temperature is outside 30 to 45 C |
| `flow_out_of_bounds` | the flow is outside 0.625 to 1.5 L/min |

## What the kit is not

The kit is not the submission format. For submissions see `kits/ai-chip-cooling-template-1.0`. The starter
model is a baseline to replace, not a recommended method.
