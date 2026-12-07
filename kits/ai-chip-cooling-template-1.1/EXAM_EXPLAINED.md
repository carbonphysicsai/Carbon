# AI chip cooling 1.1: the exam explained

What the AI chip cooling 1.1 exam asks your model, what it checks and how it scores. The public data are the 37 training
rows (`kits/ai_chip_cooling/train.npz`). If this page and the exam files disagree, the files win.

## What is being modelled

A square chip die sits on a liquid-cooled cold plate. A burst of power heats the die through a few small hot spots on its top face. Your
model predicts how hot the die top gets. The reference answer for every design is a numerical solve of the die and the cold plate
together, repeated until the die temperatures settle (the public kit method: plate level r1, two plate passes, three die passes).

## The inputs (50 numbers, float64, in this order)

The ranges below are the lowest and highest values in the 37 public training rows. Exam designs may lie outside the public training
values.

**The burst schedule (shared by every hot spot)**

| Input | Unit | Public training range | Meaning |
|---|---|---|---|
| `on_time_s` | s | 4.21 to 7.96 | total power-on time of the burst; with two pulses it is split equally between them |
| `ramp_fraction` | 1 | 0.03 to 0.92 | each pulse ramps its power up linearly over this fraction of its length, then holds its peak |
| `pulses` | count | 1 to 2 | how many pulses the burst has |
| `gap_s` | s | 0 to 14.47 | time between pulses; read only when there is more than one pulse (0 otherwise) |
| `start_offset_c` | K | 0.10 to 4.94 | how far above the coolant inlet temperature the die starts |

The burst starts at 20 s of simulated time. Between and outside the pulses a small idle power stays on.

**The hot spots: six slots, `s1_` to `s6_`**

Each used slot is one square heat source on the die top. Coordinates are in mm from the die centre.

| Input (per slot) | Unit | Public training range (used slots) | Meaning |
|---|---|---|---|
| `sk_peak_w` | W | 0.02 to 23.42 | the spot's power at the top of a pulse |
| `sk_side_mm` | mm | 0.51 to 3.98 | side of the square |
| `sk_x0_mm`, `sk_y0_mm` | mm | about -8.9 to 9.0 | where the spot starts |
| `sk_x1_mm`, `sk_y1_mm` | mm | about -8.4 to 8.1 | where the spot ends |
| `sk_speed_mm_s` | mm/s | 0.51 to 19.91 | how fast it travels |

A spot moves in a straight line from its start point to its end point at constant speed from the start of the burst, then stays at the end
point; it finishes its path within the burst. The die is 20 x 20 mm, and every square stays at least 0.5 mm inside the die edges at both
ends of its path. The power a spot delivers is exact in every solver step. A design has up to 6 hot-spot slots; an unused slot is all zeros. The kit's checks accept 1 to 3 spots.
In the public training rows slots 1 and 2 are used in every row, slot 3 in 23 of the 37 rows, and slots 4 to 6 are unused; the interface
always carries all six slots.

The public training designs use only the first slots: the inputs of slot 4 and above are zero in every training row. A model with its
own weights for each spot slot cannot learn the later slots. Use one shared spot law for all slots instead.

**Total power and cooling**

| Input | Unit | Public training range | Meaning |
|---|---|---|---|
| `p_total_w` | W | 129.4 to 238.4 | total chip power at the pulse peak; what the spots do not carry is a fixed background source covering nearly the whole die top |
| `inlet_c` | degC | 31.1 to 45.0 | coolant temperature at the cold-plate inlet |
| `flow_lpm` | L/min | 0.63 to 1.49 | coolant flow through the cold plate |

## The outputs (3 numbers, float64)

| Output | Unit | Public training range | Meaning |
|---|---|---|---|
| `end_of_burst_c` | degC | 53.2 to 107.0 | hottest die-top temperature at the end of the last pulse |
| `peak_top_c` | degC | 53.4 to 107.0 | hottest die-top temperature over the whole simulated time |
| `margin_to_95_c` | K | -12.0 to 41.6 | 95 minus `peak_top_c` (negative means the die went above 95 degC) |

So `peak_top_c` is never below `end_of_burst_c`, and `margin_to_95_c` is exactly 95 minus `peak_top_c`. A good model keeps both rules.

## Solving a design outside the kit's checks

The kit's own input checks cover a narrower set of designs than the reference solver does. The reference solver accepts a higher
coolant flow (up to 3.0 L/min) than the kit's checks allow, and the exam grades answers to the reference solver. The kit refuses a
design file outside its checks.

## The case groups

The exam's designs come in three scored parts:

- **hard:** hard designs inside the public ranges;
- **limit:** designs near the 95 degC limit;
- **transfer:** transfer designs that go beyond what the public rows show, in range or in accuracy.


A design whose reference solve fails, does not converge or gives no result is not part of the exam. It is removed before the exam is
sealed, so no answer is scored against it and no model is penalised for it.
Separately, designs inside the training range are used for the **in-range accuracy gate** (below). They are checked, not scored for points.

## Checks that refuse a grade

A grade is refused, with no score, if any one check below fails. A good score on the other checks never makes up for it. The board names the
check and its published rule; the rules inside each check are listed here. It never shows which design. One answer that is not a finite number fails `physics_pool` and also `in_range_accuracy`, so the board can name two checks for one cause. AI chip cooling practice runs no checks, so check your answers against these yourself before paying.

The checks that run on every exam:

| Check (as shown on the board) | What it checks | Limit |
|---|---|---|
| `physics_pool` | Your answers obey the physics rules listed for the exam below. They are checked on every design asked, inside and outside the public range. | The rules below |
| `in_range_accuracy` | On hidden designs inside the training range, your errors stay small. | For each output, in each in-range class, the 90th percentile of |error| / U must be at most the limit listed for the exam below. U is the reference solver's own uncertainty for that output and design. A value equal to the limit passes. The check fails if any answer there is not a finite number. |
| `row_independence` | An answer does not depend on which other designs are asked with it. Carbon asks a sample of designs again, in another order, on a fresh copy of your model. | Each value must agree within 1e-06 relative (0 absolute). |
| `speed` | Your model is fast. After one untimed warm-up call on a public design (so loading and compile are not timed), Carbon times single-design calls on sample designs and takes the median of 20. | The median per design must be at most the ceiling listed for the exam below. |

### The rules for this exam

| Check | Rule | Limit / allowance |
|---|---|---|
| `physics_pool`: finite | The answer is exactly 3 numbers, all finite. | exact |
| `physics_pool`: peak not below end of burst | `peak_top_c` is not below `end_of_burst_c`. | The rise above `inlet_c` may be lower by at most 0.1 percent of the end-of-burst rise above `inlet_c`. |
| `physics_pool`: die not below coolant | Neither `end_of_burst_c` nor `peak_top_c` is below `inlet_c`. | no allowance |
| `speed` | median of 20 single-design calls | at most 3.3 s per design |

In-range limits (p90 of |error| / U): `end_of_burst_c` 32.03; `peak_top_c` 59.97. `margin_to_95_c` is reported and never gated.
There is no repeat-agreement gate and no physics-law gate on this version.
Practice on this version runs none of these checks (it reports each output's error only), so check your own answers against them.

## How the total is scored
- The total is **accuracy only**, from 0 to 1, higher is better. There is no design-value part on this version.
- Errors are measured against the reference solve, in units of each output's registered measurement uncertainty (U). Each case error is
  never counted below 0.25 U, and the zero line's error is counted as at least 1 U.
- In each scored part, each scored output gets a skill score: how much smaller your errors are than the zero line on the same designs,
  on a log scale. In each cell the zero line is the lowest average error of a fixed set of baselines run on the sealed hidden cases:
  simple fits and a parameter sweep, a nearest-training-design lookup, our public starters untrained and the 1.1 starter as shipped,
  the two models crowned on AI chip cooling 1.0 both untrained and as crowned, and one unpublished model of ours both untrained and
  trained. Each cell score is kept between -1 and 1; below 0 is worse than the zero line; the total never goes below 0.
- `end_of_burst_c` and `peak_top_c` are the two scored outputs, in the hard, limit and transfer parts. No cell is dropped for lack of
  headroom. `margin_to_95_c` is reported to you on every part but is not scored.
- The parts are weighted equally, and their average is your total.
- The first crown needs a total above 0.05, and above 0.05 on the hidden confirmation cases too. After that you must beat the king's
  total by more than 0.0086. A tie keeps the king.

## Building a model that the exam accepts

- **Number type: float64.** Every input and output of your graph must be float64. Turn on JAX 64-bit mode (`jax_enable_x64`) before you
  build or export; a graph exported in JAX's default float32 is refused (`interface_dtype`).
- **Batch size: at most 36.** Some training rows are always kept back for the confidence values, so at most 36 of the 37 rows train; a
  larger batch size is refused (`graph_route_batch_exceeds_train`). The starter trains on 36 rows with batch size 8.
- **Training options:** this version trains with trainer v5.
- **GPU builds: JAX only.** A bundle asking for the PyTorch GPU runtime is refused (`backend_not_served`).
- **Start from the starter** in this folder (`README.md`, `cooling_physics_starter.py`); it is an example to beat, not a floor.

## Practice and the exam

Practice runs on your own machine on rows from the public training set, so a model scored there is scored on its own training data:
practice shows your recipe builds and runs, not how it will score, and it does not run the gates. The exam uses designs you have never
seen.
