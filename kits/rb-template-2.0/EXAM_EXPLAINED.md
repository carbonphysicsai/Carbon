# Ribbed Bracket 2.0: the exam, explained

What the Ribbed Bracket 2.0 exam asks your model to do and how it is graded. The exam uses hidden cases you never see;
held-out designs may lie outside the public training ranges below.

## 1. The part

A ribbed bracket is a flat metal arm, clamped at one end, with stiffening ribs along its top. At its free end it carries a
payload. It is pushed by a load spread over its top face, and it is shaken at its base. Your model predicts how the bracket
bends, how much stress it carries where the ribs meet the plate, and how it vibrates.

How the reference builds one design (the reference solve, CalculiX finite elements):

- **Plate.** A rectangular plate `length_mm` long (x, the arm axis; the root is at x = 0), `width_mm` wide (y, centred on
  y = 0) and `thickness_mm` thick (z, from 0 to the plate's top face).
- **Ribs.** `rib_count` ribs run the full length of the plate on its top face, each `rib_thickness_mm` wide and
  `rib_height_mm` tall, evenly spaced from y = -W/4 to y = +W/4 (W = `width_mm`); with 2 ribs they sit at y = -W/4 and +W/4.
- **Fillets.** Where each rib meets the plate, both sides of the rib are rounded with radius `fillet_radius_mm`. This is where
  the stress peaks, so the stress outputs are read there.
- **Relief slot.** A slot is cut through the plate at mid-length, centred on y = 0: `relief_length_mm` long along x, 20 mm
  wide, with 3 mm corner radii. It cuts through the plate and through any rib material it meets, up to 1 mm above the plate.
- **Clamp.** The root face (x = 0) is held fixed in all three directions.
- **Material.** `alloy_index` picks one of three alloys, in this order: 0 = 6061-T6 aluminium, 1 = 4130 steel (normalised),
  2 = Ti-6Al-4V titanium (annealed).
- **Payload.** A mass of `payload_mass_kg` sits on a 5 mm x 10 mm pad at the free end. `load_position_in_gap` (from -1 to
  +1) moves the pad sideways in the clear gap between the ribs: 0 is the centre, -1 and +1 put it 0.5 mm from either rib's
  fillet. Where a rib occupies the centre of the free end, the pad sits on top of that rib instead, and then
  `load_position_in_gap` has no effect.
- **Load.** A load with a total of 1 N acts on the top face between the ribs. Its direction is in the y-z plane, at
  `load_angle_deg` from straight up (+z) towards +y. How it is spread is the **load map**: the top face between the ribs is
  divided into 8 x 2 cells (8 along the arm from x = `thickness_mm` to the free end, 2 across, split at y = 0; each half is
  inset 0.5 mm from every rib fillet foot, and the rib and fillet area and the area over the slot carry no load), and
  `map_share_00` to `map_share_15` are the shares of the 1 N on each cell (each at least 0, adding up to 1). Cell number
  c = 2 i + j: i is the column counted from the root end (0 to 7), j = 0 is the -y half and j = 1 the +y half.
- **Shaking.** The base is shaken along z (the plate normal), and the dynamic answers are swept over 80 to 600 Hz, with
  `damping_ratio` as the damping of every mode.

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
| 2 | static_fillet_stress_mpa_per_n | MPa per N | highest static von Mises stress in the rib-root fillets |
| 3 | dynamic_fillet_stress_mpa_per_n | MPa per N | highest vibrating von Mises stress amplitude in the fillets over the sweep |
| 4 | first_mode_hz | Hz | first natural frequency |
| 5 | worst_dynamic_base_mm_per_g | mm per g | the largest tip vibration amplitude when the base is shaken |
| 6 | dynamic_fillet_stress_base_mpa_per_g | MPa per g | the largest fillet stress amplitude when the base is shaken |
| 7-16 | modes_hz_1 .. modes_hz_10 | Hz | the 2nd to 11th natural frequencies |
| 17 | patch_dynamic_frequency_hz | Hz | the frequency in the sweep at which the fillet patch stress peaks |
| 18 | patch_dynamic_max_principal_at_vm_frequency | MPa per N | the patch's largest principal stress amplitude at that frequency |
| 19 | patch_static_max_principal | MPa per N | the patch's largest static principal stress |
| 20 | tip_static_displacement_mm_per_n_0 | mm per N | static tip deflection along x |
| 21 | tip_static_displacement_mm_per_n_1 | mm per N | static tip deflection along y |

The **patch** stresses (17-19) are averaged along a short line going into the material from the fillet surface (a fixed
critical-distance method), so they do not depend on the mesh.

## 4. The case groups

Your model is asked about hidden designs in four groups:

- **In-range**: designs like the public training rows. They test that the model is accurate where it was trained. They give
  no points: they are a gate (section 6).
- **Hard**: designs and loading conditions chosen because the bracket's response is hard to predict there.
- **Limit**: designs near the engineering limits the bracket must meet, where a wrong prediction would change a pass or fail.
- **Transfer**: a held-out family of designs and load maps, to test whether the model carries over to designs it has not
  seen.

## 5. How the total is scored

Ribbed Bracket 2.0 is scored on accuracy alone: **TOTAL = A**, from 0 to 1, higher is better. There is no design-value half.
A is the mean of three parts with equal weight: **hard**, **limit** and **transfer**. A case counts in only one part.

Inside a part, the score is kept to the places where accuracy is hard: (class of cases, output) cells where Carbon's own
classical fits are measurably weak. In each cell your error on each case is measured in units of the reference's own
uncertainty U (and never counted below 1 U), the cell's score runs from 0 (no better than the best classical fit) to 1 (as
accurate as the reference itself), and a part's score is the mean of its cells. The registered numbers
behind this are served by `carbon_challenges_v1__describe`.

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

Exam gates:

- **In-range accuracy**: on the hidden in-range cases, your error stays within the registered threshold for every output.
  A failure names each failing output.
- **Row independence**: your model answers each case the same way whatever else is in the batch, to 1 part in a million
  per value.
- **Speed**: each design must be answered in at most 1/500 of the reference solver's time, 2.08 s.
- **Load-map laws**: under a blend of two load maps, the tip answer is the same blend
  of the two tip answers; and the answers that do not depend on the load map stay the same when only the map changes. A third
  law (stresses under a blended map lie between the two maps' stresses) is recorded, never failed.

## 7. What your graph must look like

29 float32 inputs in, 44 float32 numbers out (22 answers, then 22 confidence columns). Do not turn on JAX 64-bit mode for
Ribbed Bracket. Trainer v2 options only. The starter in this folder (`kits/rb-template-2.0`) is a working example; see its
README.
