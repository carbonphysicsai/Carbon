# AI chip cooling 1.1: the physics starter

## What the starter is

The starter is a complete recipe you can practise as it is. It is a physics model with a few trainable numbers: the
one-dimensional thermal network of the die and the cold plate, with 5 of its uncertain constants made trainable
(`cooling_physics_starter.py`, built on `cooling_1d_baseline.py` and `cooling_hybrid_starter.py`).

- **The physics estimate:** a one-dimensional thermal network of the die and the cold plate, built into the graph from
  public constants, with nothing fitted to a solve. It follows the die-top temperature through the burst on a fixed
  time grid, and also at the instants where two hot spots overlap most, so a short overlap is not missed. A
  calibration fitted to the public training rows then maps the network's temperature rise to each output.
- **The trainable part:** 5 positive scale factors on the network's pieces: the plate film and half the copper, the
  die and the paste, the heat capacities, the hot-spot excess, and the coolant warming. Each starts at 1, so the
  untrained starter is exactly the calibrated network. Each is a constant that reads no input, so more heat never
  cools the die and more flow or a colder inlet never heats it. Listing the spots in another order, or mirroring
  every spot across the centre line, changes nothing.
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
- **The recipe (`recipe.json`):** 256 training steps, learning rate 0.01, weight decay 0, batch size 8, train
  fraction 0.973.
- **What it learned from:** the published training set only.
- **Confidence values:** it gives one for each scored output. They are trained on the training rows the recipe holds
  out, which with this recipe is a single row, so treat them as rough.

`cooling_hybrid_starter.py` also holds a learned correction, a small network that is switched off
(`CORRECTION_OUTPUTS = []`). You can switch it on in your own model.

It is an example to beat. It is not a floor Carbon promises, and nothing about it says how a model scores on the exam.

Running this starter unchanged scores 0. The zero line is described in `EXAM_EXPLAINED.md`; the starter is part of it. It is a place to
start, not a result to resubmit.

## What we found when we built it

All numbers here are on the 37 public training rows; there are no other rows to learn from. Held out in 5 folds,
through Carbon's build, at training seeds 0 to 2, the typical (median) absolute error in kelvin was:

- untrained (the calibrated network): 1.48 on the end of burst and 1.61 on the peak;
- this recipe (256 steps): 1.47 to 1.72 on the end of burst and 0.96 to 1.02 on the peak.

Training helps the peak and leaves the end of burst about where it was. Longer training (1,024 and 4,096 steps) did
not do better on rows held out.

These are development results on public training data. They are not an exam result and do not say how any model
would score.

## The per-part tail check

Carbon also measures a per-part tail check on this exam. Until at least 9 December 2026 it is measured, not scored:
it does not change your score. Carbon will say when it starts to count.

## Run it, then change one thing at a time

1. Put the starter's graph in your workspace and practise it on your own machine's CPU, the same way as for the Rib
   Bracket starter (see its guide). Practice needs no wallet and sends nothing to a validator.
2. Read the error for each output. Practice does not run the validity checks on this version, so check your own
   answers against them: on the exam, one answer that breaks a validity check makes the whole submission not
   scored. The practice cases are rows from the published training set, so a model that trained on them is scored
   on its own training data: practice shows your recipe builds and runs, not how it will score.
3. Compare recipes on training rows you hold out: the starter as shipped, other step counts or learning rates, more
   trainable constants, and your own change. Fit the calibration again without the rows you hold out.
4. Keep a note of each change and its held-out errors. When a practice is eligible, freeze it and submit.

## Ways to beat it

- Make the thermal network closer to the reference.
- Train more of the network than the 5 scale factors, keeping the rules true.
- Check that the network survives the build: compare it after the build with the same network computed directly.
- Find a peak-at-least-end gap that is smaller but still holds for every pick of the build's rescaling.
- Keep both rules true by how the model is built, not by hoping training finds them.
