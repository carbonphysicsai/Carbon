# Ribbed Bracket 2.1: the exam, explained

What the Ribbed Bracket 2.1 exam asks your model to do and how it is graded. The exam uses hidden cases you never see;
held-out designs may lie outside the public training ranges below.

## 1. The part

A ribbed bracket is a flat metal arm, clamped at one end, with stiffening ribs along its top. At its free end it carries a
payload. It is pushed by a load spread over its top face, and it is shaken at its base. Your model predicts how the bracket
bends, how much stress it carries where the ribs meet the plate, and how it vibrates.

How the reference builds one design (the reference solve, CalculiX finite elements):

- **Plate.** A rectangular plate `length_mm` long (x, the arm axis; the root is at x = 0), `width_mm` wide (y, centred on
  y = 0) and `thickness_mm` thick (z, from 0 to the plate's top face).
- **Ribs.** `rib_count` ribs run the full length of the plate on its top face, each `rib_thickness_mm` wide and
  `rib_height_mm` tall. With 2 ribs they are centred at y = -W/4 and +W/4; with 3 ribs at y = -W/4, 0 and +W/4
  (W = `width_mm`).
- **Fillets.** Where each rib meets the plate, both sides of the rib are rounded with radius `fillet_radius_mm`. This is where
  the stress peaks, so the stress outputs are read there.
- **Relief slot.** A slot is cut through the plate at mid-length, centred on y = 0: `relief_length_mm` long along x, 20 mm
  wide, with 3 mm corner radii. It cuts through the plate and through any rib material it meets, up to 1 mm above the plate. `relief_length_mm` = 0 means no slot. A design with 3 ribs has no relief slot; `relief_length_mm` is then 0.
- **Clamp.** The root face (x = 0) is held fixed in all three directions.
- **Material.** `alloy_index` picks one of three alloys, in this order: 0 = 6061-T651 aluminium plate, 1 = 4130 steel
  (normalised), 2 = Ti-6Al-4V titanium (annealed plate). Each is linear elastic and isotropic, with no material damping
  (the damping is `damping_ratio`). The values are:

  | alloy_index | Young's modulus (GPa) | Poisson's ratio | density (kg/m3) |
  |---|---|---|---|
  | 0 | 68.26 | 0.33 | 2712.6 |
  | 1 | 199.95 | 0.32 | 7833.4 |
  | 2 | 110.32 | 0.31 | 4428.8 |
- **Payload.** A mass of `payload_mass_kg` sits on a 5 mm x 10 mm pad at the free end. `load_position_in_gap` (from -1 to
  +1) moves the pad sideways in the clear gap between the ribs: 0 is the centre, -1 and +1 put it 0.5 mm from either rib's
  fillet. With 3 ribs the pad sits on top of the centre rib at the free end (5 mm along x, as wide as the rib, at
  z = `thickness_mm` + `rib_height_mm`), and `load_position_in_gap` has no effect. The payload is a point mass spread
  over the pad's nodes in proportion to their share of the pad area (translational mass only, no rotational inertia, no
  rigid link). It enters the vibration analysis only: gravity is not applied.
- **Tip.** The tip is one point: the centre of the payload pad (2.5 mm from the free end, at the pad's sideways
  position), on the plate's top face with 2 ribs and on the centre rib's top with 3. Its static displacement gives outputs 1, 20 and 21 (z, x, y). Its vertical vibration
  amplitude gives outputs 0 and 5.
- **Load.** A load with a total of 1 N acts on the top face between the ribs. Its direction is in the y-z plane, at
  `load_angle_deg` from straight up (+z) towards +y. How it is spread is the **load map**: the top face between the ribs is
  divided into 8 x 2 cells (8 along the arm from x = `thickness_mm` to the free end, 2 across, split at y = 0; each half is
  inset 0.5 mm from every rib fillet foot, and the rib and fillet area and the area over the slot carry no load), and
  `map_share_00` to `map_share_15` are the shares of the 1 N on each cell (each at least 0, adding up to 1). Cell number
  c = 2 i + j: i is the column counted from the root end (0 to 7), j = 0 is the -y half and j = 1 the +y half. Each
  cell's share is applied as a uniform pressure-like traction over the cell, in the load direction. With 3 ribs the grid
  is the same 8 x 2: 8 cells along x; across, one cell per gap, j = 0 the gap on the -y side of the centre rib and j = 1
  the gap on the +y side, each running between the two ribs' inboard fillet feet, inset 0.5 mm from each.
- **Shaking.** The base is shaken along z (the plate normal), and the dynamic answers are swept over 80 to 600 Hz, with
  `damping_ratio` as the damping of every mode. Base shaking is 1 g (9806.65 mm/s2) along z. Outputs 5 and 6 are the
  motion and stress relative to the moving base, from the superposition of the 48 lowest modes.
- **Mesh.** The reference mesh is made with Gmsh 4.15.2: 10-node tetrahedra (C3D10), Algorithm3D 1, RandomSeed 1.
  Element size is `h_mm` = 1.7 mm in the body and `fillet_h_mm` = min(0.5, `fillet_radius_mm` / 3) mm on the fillet
  surfaces. The public training rows were meshed with a fixed 0.5 mm fillet size; this difference was set on purpose
  and is counted in U. Gmsh's high-order optimiser is on (Mesh.HighOrderOptimize 2, mesh revision hoo2). The fillet band keeps `fillet_h_mm` for 2
  elements out from the fillet, then grades to `h_mm` over 3 elements of `h_mm`. Boxes around each rib (the rib plus 1.0
  mm on each side), around the pad and around a probe point keep `h_mm` and grade away over 3.0 mm. The plate away from
  them coarsens up to 12.0 mm. The reference answer for each design is one mesh at these sizes, with no refinement and
  no extrapolation.
  The probe is a 2 mm x 2 mm square imprinted on the plate's top face, centred at x = L/2, y = W/2 - 8 mm
  (z = `thickness_mm`), with a point embedded at its centre; its box keeps `h_mm` 1.0 mm out on each side. It only
  shapes the mesh; no output is read there.
- **Sweep.** The 80 to 600 Hz sweep uses a 0.5 Hz grid plus extra points around each natural frequency, and every peak
  is refined by a golden-section search. A stress amplitude is the largest over 72 phases of the cycle.

Every static or dynamic answer to the load is **per newton** of that 1 N load; every answer to base shaking is **per g**.

## 2. The 29 inputs

In order. Ranges are those of the 219
public training rows (`carbon/challenge_kit/data/f08-dev-train-2p0-v3.source.jsonl`).

| # | Input | Unit | Public TRAIN range | Meaning |
|---|---|---|---|---|
| 0 | length_mm | mm | 180 to 260 | arm length |
| 1 | width_mm | mm | 60 to 100 | plate width |
| 2 | thickness_mm | mm | 4 to 8 | plate thickness |
| 3 | rib_height_mm | mm | 8 to 16 | rib height above the plate |
| 4 | rib_thickness_mm | mm | 3 to 5 | rib width |
| 5 | relief_length_mm | mm | 20 to 60 | relief slot length |
| 6 | fillet_radius_mm | mm | 0.51 to 2.25 | rib-root fillet radius |
| 7 | alloy_index | index | 0, 1 or 2 | alloy (exactly 0.0, 1.0 or 2.0) |
| 8 | payload_mass_kg | kg | 0.056 to 0.994 | payload mass on the end pad |
| 9 | load_angle_deg | degree | 0.18 to 44.96 | load direction, from +z towards +y |
| 10 | load_position_in_gap | none | -0.99 to 0.99 | pad position across the gap between the ribs |
| 11 | damping_ratio | none | 0.0051 to 0.0199 | damping of every mode |
| 12-27 | map_share_00 .. map_share_15 | none | 0 to 1 | share of the 1 N load on each of the 16 cells |
| 28 | rib_count | count | 2 | number of ribs |

## 3. The 22 outputs

In order. After them your graph returns one
confidence column (log sigma) per output, 44 numbers in all. The bracket's mass is computed exactly from the inputs and is
never something your model answers.

| # | Output | Unit | Meaning |
|---|---|---|---|
| 0 | worst_dynamic_mm_per_n | mm per N | the largest tip vibration amplitude over the 80-600 Hz sweep |
| 1 | static_tip_mm_per_n | mm per N | static tip deflection, vertical (z) part |
| 2 | static_fillet_stress_mpa_per_n | MPa per N | static von Mises stress of the fillet patch (see below): the highest over the rib-root fillets |
| 3 | dynamic_fillet_stress_mpa_per_n | MPa per N | vibrating von Mises stress amplitude of the fillet patch, the highest over the fillets and the sweep |
| 4 | first_mode_hz | Hz | first natural frequency (from the 48 lowest modes, payload included) |
| 5 | worst_dynamic_base_mm_per_g | mm per g | the largest tip vibration amplitude when the base is shaken |
| 6 | dynamic_fillet_stress_base_mpa_per_g | MPa per g | vibrating von Mises stress amplitude of the fillet patch when the base is shaken, the highest over the fillets and the sweep |
| 7-16 | modes_hz_1 .. modes_hz_10 | Hz | the 2nd to 11th natural frequencies (same solve) |
| 17 | patch_dynamic_frequency_hz | Hz | the frequency in the sweep at which the patch von Mises stress under the 1 N load peaks |
| 18 | patch_dynamic_max_principal_at_vm_frequency | MPa per N | the larger of the largest and minus the smallest principal stress of the patch at that frequency |
| 19 | patch_static_max_principal | MPa per N | the patch's largest static principal stress, signed |
| 20 | tip_static_displacement_mm_per_n_0 | mm per N | static tip deflection along x |
| 21 | tip_static_displacement_mm_per_n_1 | mm per N | static tip deflection along y |

Every fillet stress (outputs 2, 3, 6, 18 and 19) is a **patch** stress: the stress tensor averaged along a 2 mm line going
straight into the material from the fillet surface, then reduced (von Mises for 2, 3 and 6; principal stresses for 18 and
19). The line starts are a grid over each rib-root fillet: 64 positions along the arm from x = `thickness_mm` to the free
end, times 9 positions around the fillet arc; the answer is the highest over all starts and all fillets. This is a fixed
numerical method that makes the answers far less sensitive to the mesh than a peak stress; it is not a fatigue
prediction. The reference's own remaining mesh sensitivity is part of U.

## 4. The case groups

Your model is asked about hidden designs in four groups:

- **In-range**: designs like the public training rows. They test that the model is accurate where it was trained. They give
  no points: they are a gate (section 6).
- **Hard**: designs and loading conditions chosen because the bracket's response is hard to predict there.
- **Limit**: designs near the engineering limits the bracket must meet, where a wrong prediction would change a pass or fail.
- **Transfer**: a held-out family of designs and load maps, to test whether the model carries over to designs it has not
  seen.

## 5. How the total is scored

Ribbed Bracket 2.1 is scored on accuracy alone: **TOTAL = A**, from 0 to 1, higher is better. There is no design-value
half. A is the mean of three parts with equal weight: **hard**, **limit** and **transfer**. A case counts in only one
part. The exam is built to be hard: expect low scores.

Inside a part, scoring uses (class of cases, output) cells where there is real room to do better than known methods.

- **Case error:** your error on a case in units of the reference's uncertainty U, never counted below 0.25 U.
- **Cell error:** the plain (arithmetic) mean of the case errors, so a few big misses count heavily.
- **Zero line:** the best, in that cell, of classical curve fits, a nearest-TRAIN-row lookup, simple physics shortcuts, this starter untrained and as shipped, and one unpublished model of ours; no earlier crowned model.
- **Cell score:** ln(zero-line error / your error) / ln(zero-line error / 0.25), kept between -1 and 1. 0 matches the
  zero line; 1 matches the reference to a quarter of U; below 0 is worse than the zero line and pulls you down.
- **Part score:** the mean of its cells. The total never goes below 0.

Transfer designs have no public training data, on purpose, and are scored. A behaviour can be scored even if it never
shows up in the public training data.

**Crown:** The first crown needs a total above 0.05, and above 0.05 on the hidden confirmation cases too. After that you must beat the king's total by more than 0.0086. A tie keeps the king.

The registered numbers behind this are served by `carbon_challenges_v1__describe`.

The confidence columns and how fast your model learns are never scored. A practice total is computed on public rows and is
never the exam total.

## 6. Gates: what must pass first

A gate is pass or fail. Failing any one gives no score, however good the rest is; the failed gate is named, never the case.

Physics checks on every answer:

- **g1**: the answer is 22 numbers and every one is finite.
- **g2**: every natural frequency and the patch frequency is above zero.
- **g3**: the natural frequencies do not decrease from the first mode to the tenth.
- **g4**: every stress is zero or higher.
- **g5**: the patch frequency lies from 80 to 600 Hz. Some public training rows sit exactly on 80 Hz or 600 Hz, so keep your
  answers a little inside the band.

g3 and g5 allow for rounding, 0.1 percent: a natural frequency may dip up to 0.1 percent below the one before it, and the
band edges are 80 x 0.999 Hz and 600 x 1.001 Hz.

These are checked in practice too, and practice names any that fail.

Exam gates (one graded pass, plus a small keyed re-answer check on a fresh copy):

- **In-range accuracy**: on the hidden in-range cases, your error stays within the registered threshold for every output.
  A failure names each failing output.
- **Row independence**: your model answers each case the same way whatever else is in the batch, to 1 part in a million
  per value.
- **Relation laws** (`relation_laws`): two load-map rules. If you blend two load maps, the two tip-displacement answers must blend the same way; and answers that do not depend on the load map must stay the same when only the map changes. Each deviation may be at most 0.25 U. The law checks run on a keyed secret sample of the scored designs each grade, and any law failure in the sample fails the grade.
- **Speed**: each design must be answered in at most 1/500 of the reference solver's time, 2.08 s, after one untimed warm-up call on a public design.
## Checks that refuse a grade

A grade is refused, with no score, if any one check below fails. A good score on the other checks never makes up for it. The board names the
check and its published rule; the rules inside each check are listed here. It never shows which design. One answer that is not a finite number fails `physics_pool` and also `in_range_accuracy`, so the board can name two checks for one cause. Ribbed Bracket practice runs the `physics_pool` checks and names a failed one. Check the rest of these yourself before paying.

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
| `physics_pool`: finite | The answer is 22 numbers, all finite. | exact |
| `physics_pool`: frequencies positive | `first_mode_hz`, `modes_hz_1` to `modes_hz_10` and `patch_dynamic_frequency_hz` are all above zero. | above 0, no allowance |
| `physics_pool`: mode order | `first_mode_hz` is at most `modes_hz_1`, which is at most `modes_hz_2`, and so on up to `modes_hz_10`. | A mode may be below the previous one by at most 0.1 percent of the previous one. |
| `physics_pool`: stresses not negative | `static_fillet_stress_mpa_per_n`, `dynamic_fillet_stress_mpa_per_n`, `dynamic_fillet_stress_base_mpa_per_g`, `patch_dynamic_max_principal_at_vm_frequency` and `patch_static_max_principal` are at least 0. | at least 0, no allowance |
| `physics_pool`: patch frequency in band | `patch_dynamic_frequency_hz` lies in the registered band. | 80 to 600 Hz, each edge widened by 0.1 percent (79.92 to 600.6 Hz) |
| `relation_laws` | Two load-map rules. (1) If you blend two load maps, the two tip-displacement answers blend the same way. (2) Answers that do not depend on the load map stay the same when only the map changes. | Each deviation, in U, at most 0.25 U. Checked on a keyed secret sample of the scored designs each grade; any law failure in the sample fails the grade |
| `speed` | median of 20 single-design calls | at most 2.08 s per design |

A third load-map rule (stresses under a blend lie between those of the two maps) is recorded and shown to the owner but never refuses a
grade.

### In-range limits (p90 of |error| / U), by output

| Output | Limit (U) | Output | Limit (U) |
|---|---|---|---|
| worst_dynamic_mm_per_n | 17.56 | modes_hz_5 | 111.3 |
| static_tip_mm_per_n | 92.03 | modes_hz_6 | 141.7 |
| static_fillet_stress_mpa_per_n | 37.15 | modes_hz_7 | 11.27 |
| dynamic_fillet_stress_mpa_per_n | 37.37 | modes_hz_8 | 37.85 |
| first_mode_hz | 644.4 | modes_hz_9 | 9.289 |
| worst_dynamic_base_mm_per_g | 227.7 | modes_hz_10 | 3.363 |
| dynamic_fillet_stress_base_mpa_per_g | 309 | patch_dynamic_frequency_hz | 1455 |
| modes_hz_1 | 179.8 | patch_dynamic_max_principal_at_vm_frequency | 10.08 |
| modes_hz_2 | 165.8 | patch_static_max_principal | 1.043 |
| modes_hz_3 | 103.8 | tip_static_displacement_mm_per_n_0 | 841.3 |
| modes_hz_4 | 41.17 | tip_static_displacement_mm_per_n_1 | 30.77 |

`cad_mass_kg` is computed exactly from the inputs and has no limit.

## 7. What your graph must look like

29 float32 inputs in, 44 float32 numbers out (22 answers, then 22 confidence columns). Do not turn on JAX 64-bit mode for
Ribbed Bracket. Trainer v5: the trainer v2 options plus trainer v3's additions (microbatches, EMA, tail averaging, polish steps and the rest); the exact list and ranges are in the construction limits document this version serves. The starter in this folder (`kits/rb-template-2.1`) is a working example; see its
README.
