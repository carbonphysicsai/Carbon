# AI chip cooling 1.0: the exam explained

What the AI chip cooling 1.0 exam asks your model, what it checks and how it scores. The public data are the 37 training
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
ends of its path. The power a spot delivers is exact in every solver step. At most 4 of the 6 slots are used; an unused slot is all zeros.
In the public training rows slots 1 and 2 are used in every row, slot 3 in 23 of the 37 rows, and slots 4 to 6 are unused; the interface
always carries all six slots.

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

## The case groups

The exam's designs come in three scored parts:

- **hard:** hard designs inside the public ranges;
- **limit:** designs near the 95 degC limit; on these the margin to 95 degC is also scored;
- **transfer:** transfer designs that go beyond what the public rows show, in range or in accuracy.

Separately, designs inside the training range are used for the **in-range accuracy gate** (below). They are checked, not scored for points.

## The gates (any failed gate means no score)

A gate is pass or fail, and a good score never makes up for a failed gate. Practice on this version runs none of these gates (it reports
each output's error only), so check your own answers against them; the exam tells you which gate failed, never which design.

- `finite_outputs`: every answer is exactly the 3 outputs, all finite numbers.
- `peak_not_below_end_of_burst`: in each answer the peak is at least the end-of-burst temperature (a tiny rounding allowance applies to the
  rise above the coolant inlet, so a correct answer is never refused for the last digits).
- `die_not_below_coolant`: neither temperature in an answer is below the coolant inlet temperature `inlet_c`.
- The shared gates on every launch version: **row independence** (an answer must not depend on which other designs are asked with it),
  **in-range accuracy** (on designs inside the training range your errors must stay under a registered bar; a failed in-range accuracy gate
  names each failing output and why) and **speed**, at most 3.3 s per design (a ceiling registered for this version).

There is no repeat-agreement gate and no physics-law gate on this version.

## How the total is scored

- The total is **accuracy only**, from 0 to 1, higher is better. There is no design-value part on this version.
- Errors are measured against the reference solve, in units of each output's registered measurement uncertainty (errors smaller than
  one uncertainty count as one).
- In each scored part, each scored output gets a skill score: how much smaller your errors are than those of a simple classical model on the
  same designs, on a log scale. `end_of_burst_c` and `peak_top_c` are scored in every part; `margin_to_95_c` is scored on the limit part.
- The parts are weighted equally, and their average is your total.
- To become the first king your total must beat the opening bar by the registered crown margin, and hidden confirmation cases must then
  confirm that first crown; after that a challenger must beat the king by the same margin, and a tie keeps the king.

## Building a model that the exam accepts

- **Number type: float64.** Every input and output of your graph must be float64. Turn on JAX 64-bit mode (`jax_enable_x64`) before you
  build or export; a graph exported in JAX's default float32 is refused (`interface_dtype`).
- **Batch size: at most 36.** Some training rows are always kept back for the confidence values, so at most 36 of the 37 rows train; a
  larger batch size is refused (`graph_route_batch_exceeds_train`). The starter trains on 36 rows with batch size 8.
- **Training options:** this version trains with trainer v2; the trainer v3 options are refused before the build and you are not charged.
- **GPU builds: JAX only.** A bundle asking for the PyTorch GPU runtime is refused (`backend_not_served`).
- **Start from the starter** in this folder (`README.md`, `cooling_hybrid_starter.py`); it is an example to beat, not a floor.

## Practice and the exam

Practice runs on your own machine on rows from the public training set, so a model scored there is scored on its own training data:
practice shows your recipe builds and runs, not how it will score, and it does not run the gates. The exam uses designs you have never
seen.
