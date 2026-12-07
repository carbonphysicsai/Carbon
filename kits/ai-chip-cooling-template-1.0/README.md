# AI chip cooling 1.0: the hybrid starter

## What a hybrid model is

A hybrid model has two parts that run as one model. The first is a cheap physics estimate, computed from the same
design inputs your model is given. The second is a learned correction: a small network trained to predict what the
estimate misses. For each temperature, the correction scales the physics estimate, and the network starts from the
estimate.

The idea is that the physics estimate carries the broad trend, so the learned part has a smaller job. Whether that
helps your model is something to measure. The exam gives a hybrid no credit for being one: every model is rebuilt
and scored the same way.

## What the starter is

The starter is a complete recipe you can practise as it is. It is a template: the physics estimate is on, and the
learned correction is included but switched off (`CORRECTION_OUTPUTS = []` in `cooling_hybrid_starter.py`).

- **The physics estimate:** a one-dimensional thermal network of the die and the cold plate, built into the graph from
  public constants, with nothing fitted to a solve. It follows the die-top temperature through the burst on a fixed
  time grid, and also at the instants where two hot spots overlap most, so a short overlap is not missed. A
  calibration fitted to the public training rows then maps the network's temperature rise to each output.
- **Two rules built into the model:**
  - the peak temperature (`peak_top_c`) is never below the end-of-burst temperature (`end_of_burst_c`): the graph
    keeps the peak at least the end plus a small gap. An answer with the peak below the end gets no score;
  - the margin (`margin_to_95_c`) is exactly 95 minus the peak, as it is on every public training row.

  Carbon's build rescales every output after the model, using figures from the training rows it picks. The margin
  rule holds exactly for any such pick. With this recipe (train fraction 0.973) the build picks 36 of the 37
  training rows, so there are 37 possible picks; the peak gap is worked out to hold for every one of them, with 25
  percent room on top, for end temperatures from about half the lowest to one and a half times the highest training
  end; outside that range it can fall short. Neither output gets a trained output gain. Keep both rules if you
  change the model.

  The exam also checks that the end-of-burst and peak temperatures are both at or above the coolant inlet
  temperature (`inlet_c`); an answer below it gets no score. The graph keeps both at or above the inlet, but the
  build's rescaling after it can move a temperature close to the inlet below it; practice does not run that check,
  so check it yourself on your own answers.
- **The learned correction, switched off:** a small network (a linear term plus one small hidden layer). It reads
  the burst schedule and order-free summaries of the hot spots (how many, their sizes, positions, travel and
  speed). It never reads a spot's power, the total power, the coolant flow or the inlet temperature, so more heat
  never cools the die and more flow or a colder inlet never heats it: the calibrated network carries those. Listing
  the spots in another order, or mirroring every spot across the centre line, changes nothing. It scales the
  estimate of each temperature (end of burst and peak) on its own; the margin follows the peak. You can switch it on
  for one temperature or both.
- **What it learned from:** the published training set only.
- **Confidence values:** it gives one for each scored output. They are trained on the training rows the recipe holds
  out, which with this recipe is a single row, so the confidence part is kept small (see below for what that means).

It is an example to beat. It is not a floor Carbon promises, and nothing about it says how a model scores on the exam.

## What we found when we built it

All numbers here are on the 37 public training rows; there are no other rows to learn from.

**The correction.** With the first recipe (train fraction 0.8), held out in 5 folds, the typical (median) absolute
error in kelvin, end of burst / peak, was 1.18 / 1.24 for the thermal network calculated directly, 1.42 / 3.00 for
the same network through Carbon's build, and 1.99 / 2.36 for the hybrid with the correction on. The rule we set
before the run was that the correction ships only if it is lower on both temperatures. It was not, so the starter
ships with the correction off.

**Why the first recipe lost accuracy on the peak, now measured:** with train fraction 0.8, the build's rescaling by
the rows it picks and the peak-at-least-end gap together cost the peak about 3 K at the 90th percentile. Both stay
small when the picked rows are close to all rows.

**This recipe** therefore uses train fraction 0.973: the build picks 36 of the 37 rows. Held out in the same 5
folds, the typical (median) absolute error of the network through the build is 1.19 / 1.10 at training seed 0;
over seeds 0 to 4 it is 1.19 to 1.49 on the end of burst and 0.93 to 1.22 on the peak, close to the network
calculated directly. The 90th-percentile error over those seeds is 3.19 to 3.62 on the end of burst and 4.57 to 4.99
on the peak. A smaller gap that still holds for every pick may help further; measure it.

**The confidence values** train on a single held-out row (the train fraction must stay below 1 for them to train at
all). Held out in folds, over training seeds 0 to 4, about 78 to 89 percent of end-of-burst answers and 57 to 89
percent of peak answers fell within two of their stated standard deviations; the median stated value was 1.5 to 1.8 K
on the end of burst and 0.74 to 2.2 K on the peak. At most seeds the stated value of one output varies more than
1,000-fold over rows (the largest about 15,000 to 20,000 times the smallest). We make no claim that these confidence
values are calibrated: treat them as rough. Better confidence values are an open way to improve the starter.

The two rules held exactly in our checks: no peak below its end, and the margin matched 95 minus the peak to
floating-point rounding. Reordering or mirroring the spots changed nothing.

These are development results on public training data. They are not an exam result and do not say how any model
would score.

## The per-part tail check

Carbon also measures a per-part tail check on this exam. Until at least 9 December 2026 it is measured, not scored:
it does not change your score. Carbon will say when it starts to count.

## Run it, then change one thing at a time

1. Put the starter's graph in your workspace and practise it on your own machine's CPU, the same way as for the Rib
   Bracket starter (see its guide): the larger graph document (221,061 bytes) goes in as 26 pieces of at most 8,700
   bytes, joined by one `run_python`. Practice needs no wallet and sends nothing to a validator.
2. Read the error for each output. Practice does not run the validity checks on this version, so check your own
   answers against them: on the exam, one answer that breaks a validity check makes the whole submission not
   scored. The practice cases are rows from the published training set, so a model that trained on them is scored
   on its own training data: practice shows your recipe builds and runs, not how it will score.
3. Compare recipes on training rows you hold out: the starter as shipped, the correction switched on for one or both
   temperatures, and your own change. Fit the calibration again without the rows you hold out.
4. Keep a note of each change and its held-out errors. When a practice is eligible, freeze it and submit.

## Ways to beat it

- Make the thermal network closer to the reference.
- Check that the network survives the build: compare it after the build with the same network computed directly.
- Find a peak-at-least-end gap that is smaller but still holds for every pick of the build's rescaling.
- Give the correction better inputs, or a better size, and switch it on where it helps on rows you held out.
- Keep both rules true by how the model is built, not by hoping training finds them.
