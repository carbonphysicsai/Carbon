# Electric motor 1.9: the exam

The motor, what your model is given, what it must answer and how it is scored. Your agent can read the current numbers
with `carbon_challenges_v1__scoring_rules`.

## The motor

One cross-section of a motor with permanent magnets on the surface of its rotor. The stator around it has slots that
hold the windings. Carbon's reference solves the magnetic field of that cross-section with a finite element solver, turns
the rotor in small steps and records what happens. Your model gives those answers much faster than that solve.

The fixed frame follows a published 8-pole benchmark machine (GRUCAD; Ferreira da Luz and others, IEEE Transactions on
Magnetics 38(2), 2002). Carbon uses its published dimensions, not its model files. In the public data:

| Fixed in the public data | Value |
|---|---|
| poles / slots | 8 / 24 |
| winding | single layer, one slot per pole per phase |
| turns per slot | 104 |
| shaft radius | 10.5 mm |
| rotor surface radius | 25.6 mm |
| stator outer radius | 46.0 mm |
| tooth tip height / wedge height | 0.6 mm / 0.34 mm |
| stack length | 35.0 mm |

The magnets are magnetised radially and alternate: one outward, the next inward. The iron is nonlinear (it saturates).

## The 20 inputs

Your model gets one row of 20 numbers, in this order.

| Input | What it means | Unit | In the public kit |
|---|---|---|---|
| `magnet_mm` | magnet thickness | mm | 1.5 to 4.0 |
| `embrace` | share of each pole pitch that the magnet covers | fraction | 0.55 to 0.95 |
| `airgap_mm` | gap between the rotor surface and the stator | mm | 0.3 to 1.0 |
| `slot_open_deg` | angle of the opening of each slot | degrees | 1.0 to 6.0 |
| `tooth_mm` | width of each stator tooth (parallel sides) | mm | 2.5 to 5.0 |
| `slot_bottom_mm` | radius at the bottom of the slots | mm | 34.0 to 42.0 |
| `current_density_a_mm2` | peak current density in the windings | A/mm² | 0 to 15 |
| `current_angle_deg` | phase angle of the sinusoidal currents that turn with the rotor | degrees | 0 to 60 |
| `br_t` | remanence of the magnet material at operating temperature (its strength) | T | 1.05 to 1.40 |
| `mur_m` | relative recoil permeability of the magnet material | none | 1.00 to 1.10 |
| `magnet_br_scale_1` to `_8` | multiplier on `br_t` for one magnet each; `_1` is the first magnet counter-clockwise from the first pole, then onward around the rotor | none | 1.0 |
| `poles` | number of magnet poles | count | 8 |
| `slots` | number of stator slots | count | 24 |

Not every combination can be built: the slot must be at least 1 mm wide where the coil starts, the opening must not be
wider than the slot behind it, and the slot must be at least 1 mm deep.

Hidden exam cases may lie outside the values you see in the public training data.

Inputs and outputs are float64. Turn on JAX 64-bit mode (`jax_enable_x64`) before you build or export your own graph.

## What your model answers

One row of 246 numbers.

| Columns | Output | Unit | Meaning |
|---|---|---|---|
| 0 to 59 | `torque_nm` | N·m | torque at 60 rotor positions |
| 60 to 119 | `phase_flux_linkage_wb_A` | Wb | magnetic flux linked by winding A at the same positions |
| 120 to 179 | `phase_flux_linkage_wb_B` | Wb | the same for winding B |
| 180 to 239 | `phase_flux_linkage_wb_C` | Wb | the same for winding C |
| 240 | `magnet_min_b_t` | T | lowest flux density anywhere in the magnets over the rotor positions; carried in the row, not scored |
| 241 | `magnet_b5_t` | T | flux density along each magnet's own magnetisation direction: the area-weighted 5th percentile within a magnet, then the lowest over the magnets and rotor positions. It shows how close the magnets are to losing strength |
| 242 | `iron_loss_w_per_m` | W/m | power lost in the iron, per metre of stack |
| 243 | `winding_temp_c` | °C | mean winding temperature |
| 244 | `magnet_temp_c` | °C | mean magnet temperature |
| 245 | `limit_crossing_j` | A/mm² | for limit cases: the current density at which the design reaches its limit |

`limit_crossing_j` is the current density J at which torque per amp, T(J)/J, taken at the design’s own current angle, first
falls to 0.90 of its low-current value (T/J at J = 1.5 A/mm²).

In the public data the 60 positions cover one 15 degree turn of the rotor, 0.25 degrees apart.

Iron loss and both temperatures are worked out at a fixed speed of 3,000 rpm (the iron loss at the slot-passing
frequency, slots x rpm / 60; the cooling in the airgap by the Becker-Kaye correlation). Torque, flux linkages and
back-EMF need no speed.

From these rows the exam works out the quantities it compares:

- **mean torque:** the average of the 60 torque values;
- **torque ripple:** largest minus smallest of the 60 values;
- **back-EMF:** how fast the flux linkage of phase A minus phase B changes as the rotor turns. With no current it is the
  open-circuit back-EMF; with current it is the loaded one. These two are compared by the **shape** of the wave;
- the single numbers above except `magnet_min_b_t`, each where the case carries it.

The version also requires your model to give one confidence value for each derived output.

## The groups of hidden cases

| Group | What it holds | What it does to your score |
|---|---|---|
| in-range | familiar designs, like the training data | a gate only: you must pass it, it adds no points |
| hard | designs and operating points chosen because the motor's response is hard to predict there | one third of the score |
| transfer | a held-out family of designs | one third of the score |
| limit | designs near the motor's duty limits, where a wrong prediction would change a pass or fail | one third of the score |

Which cases they are and how they were chosen is not published.

## How the total is scored

- The total is accuracy alone, from 0 to 1. Higher is better. There is no design-search half on this version.
- It is the mean of the three parts **hard**, **transfer** and **limit**, with equal weight. A case counts in one part
  only.
- A part is scored in *cells*: one group of cases and one output. Only cells where Carbon's own classical curve fits are
  clearly weak are scored.
- In each cell your error is measured in units of **U**, the reference solver's own uncertainty, and combined over the
  cases (geometric mean, with errors below 1 U counted as 1 U).
- A cell scores **0** when you are no better than the best classical fit and **1** when you are as accurate as the
  reference itself.
- To take the crown your total must beat the bar by the registered margin, and Carbon's hidden confirmation cases must
  then confirm it.

The practice total on your machine is computed on public cases. It is not an exam total.

## The gates

Fail any gate and there is no score, however good the rest is. You are told which gate failed, never which case.

| Gate | Passes when |
|---|---|
| finite answers | the torque curve is there with 60 finite values |
| motoring mean | the mean torque is not meaningfully below zero (a small tolerance applies) |
| physics laws | the three laws below hold, and no other physics check on your answers fails |
| in-range accuracy | on hidden familiar cases your error stays within the registered limit for every output; a failure names the output |
| repeat agreement | the same case asked twice gets the same answer |
| row independence | a case is answered the same way whatever else is asked with it |
| speed | one design takes at most 3.3 seconds, measured on the validator's machine, one design per call, model loading included |

## The three physics laws, and how to check them

1. Wherever current flows, the mean torque is positive.
2. On average, the mean torque rises when current density rises a little.
3. On average, the mean torque falls when current angle rises a little.

A model whose answer does not change at all over a small step (for example, one that looks up the nearest training row)
fails. Practice on this version does **not** run the physics checks, so run them yourself:

```bash
python check_physics_laws.py KIT_FOLDER
```

`KIT_FOLDER` is this folder, or your own folder with the same layout (`recipe.json` and `submission/`). The script
builds and trains your recipe with Carbon's local scorer, draws its own points, and prints PASS or FAIL for each law.
Add `--n 1000` for more points, `--seed` for a different draw, or `--points POINTS.npz` for points you choose (an array
`inputs`, one row of the 20 inputs each, current density between 1 and 13 and current angle between 0.9 and 59.1).
The exam uses its own points, so a pass here is not a promise about the exam.

## Where to start

The starter in this folder is a complete recipe: see [README.md](README.md).
