# Electric motor 1.10: the hybrid starter

## What a hybrid model is

A hybrid model has two parts that run as one model. The first is a cheap physics estimate, computed from the same
design inputs your model is given. The second is a learned part: a small network trained on what the estimate misses.

The idea is that the physics estimate carries the broad trend, so the learned part has a smaller job. Whether that
helps your model is something to measure. The exam gives a hybrid no credit for being one: every model is rebuilt
and scored the same way.

## What the starter is

The starter is a complete recipe you can practise as it is.

- **The physics estimate:** the textbook closed-form model of a surface permanent-magnet motor, with one gain fitted
  to the published training rows. It is a flat starting value for the torque curve, so it reaches only the mean torque.
- **The learned part:** an ensemble of four small networks. Each one reads the 20 inputs and sets the weights of a few
  fixed curve shapes taken from the training rows, for the torque and the three phase flux linkages, and the six
  single-number outputs directly.
- **One rule built into the model:** on a row with current, the graph does not let the mean torque go negative, with
  room for the way Carbon's build rescales every output after the model.
- **Confidence values:** it gives one for each derived output, which this version requires. They are trained on the
  training rows the recipe holds out, which with this recipe is 6 rows, so treat them as rough.
- **What it learned from:** the published training set only (194 rows).

**Running the starter unchanged scores 0.** The zero line is, in each cell, the lowest average error of a fixed set of baselines run on the sealed hidden cases: simple fits and a parameter sweep, a nearest-training-design lookup, our public starter both untrained and as shipped, the two models crowned on Motor 1.9 run without any training, and one unpublished model of ours run without training. No model crowned on a version before 1.9 is included. To score on a cell you must do better than all of them. The starter is a place to start, not a result to resubmit.

It is an example to beat. It is not a floor Carbon promises, and nothing about it says how a model scores on the exam.

## What we found when we built it

One test, on public training cases only: the recipe was built with train fraction 0.8, so 39 of the 194 rows were held
out, once, with one training seed. The table gives the typical (median) and 90th percentile absolute error, each
divided by that output's standard deviation over all 194 training rows. Each row gives one number per output: mean
torque is the mean of the 60 torque values; ripple is their largest minus their smallest; the back-EMF is the root mean
square of the line back-EMF, taken from the derivative of the phase A minus phase B flux linkage over the 60 steps (so
it does not measure the shape of the waveform). For comparison, the last column always answers the training average.

| Output | Starter, median / p90 | Training average, median / p90 |
|---|---|---|
| mean torque | 0.03 / 0.09 | 0.79 / 1.29 |
| torque ripple (peak to peak) | 0.59 / 1.70 | 1.06 / 2.49 |
| back-EMF (root mean square) | 0.36 / 0.68 | 0.50 / 1.30 |
| lowest magnet flux density (b5) | 0.14 / 0.45 | 0.83 / 1.42 |
| iron loss | 0.27 / 0.62 | 0.66 / 1.64 |
| winding temperature | 0.23 / 0.47 | 0.79 / 1.06 |
| magnet temperature | 0.25 / 0.45 | 0.73 / 1.01 |

Torque ripple is the clearly weak output, and the back-EMF is next. We have not measured whether the physics
estimate or the ensemble is what helps. The recipe as shipped differs from the tested one in its train fraction: 0.973,
which holds out 6 rows from the networks' training, and its fixed constants are fitted on all 194 rows. This table does
not measure the shipped recipe.

These are development results on public training data. They are not an exam result and do not say how any model
would score. We make no claim that the starter passes the exam's accuracy check. We graded this starter on a Carbon testnet trial pack (not the exam), and it did not pass the accuracy check on familiar designs there.

## What we checked on the starter

- Carbon's build admits the recipe. It uses 14,867 of the 32,768 bytes of the model information limit.
- Practice runs it on the 194 published training rows. On this version practice runs **no physics checks**, so a clean
  practice run does not show that a model passes them.
- We checked the three physics laws ourselves, on points we drew inside the public input ranges: with current, the
  mean torque is positive; on average it rises with current density; on average it falls with current angle. The
  starter passed. The exam uses its own points, so this is not a promise for the exam, and not for a changed model.

## The physics laws: check them yourself

On the exam, a model that fails a physics check gets no score, however good the rest is. Before you submit a changed
model, draw your own operating points inside the public input ranges and check that:

1. the mean torque is positive wherever current flows;
2. averaged over your points, the mean torque rises when current density rises a little;
3. averaged over your points, the mean torque falls when current angle rises a little.

Use small steps (about 1 percent of the input's range). A model that looks up the nearest training row does not
change over a small step, and a change of zero fails.

## How it fits in a recipe

The whole starter is one graph. Both parts are written in the graph, so Carbon checks every operation in them,
rebuilds the graph on its own side and trains it itself; your Python never runs there (see *Writing a graph* in the
miner guide). The recipe trains four members for 1,024 steps each.
Motor 1.10 inputs and outputs are float64, so turn on JAX 64-bit mode (jax_enable_x64) before you build or export your own graph; a graph exported in JAX default float32 is refused.

## Run it, then change one thing at a time

1. Get the starter. `kits/motor-template-1.10` holds the recipe (`recipe.json`), the model's source
   (`motor19_hybrid_starter.py`) and, in `submission/`, the graph: its manifest (`manifest.json`) and two graph
   documents named by their sha256. Practice reads the manifest and the documents from your local workspace, under
   the names `level4-manifest.json` and `level4-doc-<sha256 of the document>.json`. The larger document (54,406 bytes)
   goes in as 7 pieces of at most 8,700 bytes, joined by one `run_python`, the same way as for the Rib Bracket starter
   (see its guide).
2. Practise it, on your own machine's CPU. Practice needs no wallet and sends nothing to a validator.
3. Read the error for each output. The practice cases are rows from the published training set, so a model that
   trained on them is scored on its own training data: practice shows that your recipe builds and runs, not how it
   will score.
4. Compare recipes on training rows you hold out: set `CALIBRATION_ROWS` in the source to the rows you keep, so that
   no fixed constant has seen a row you judge on.
5. Keep a note of each change and its held-out errors. Run the physics law check above. When a practice is eligible,
   freeze it and submit.

## Ways to beat it

- Model torque ripple better: it is where the starter is weakest.
- Let physics reach more than the mean torque: the flux linkages, the temperatures, the losses.
- Make the confidence values honest.
- Keep the physics laws true by how the model is built, not by hoping training finds them.
- Fit constants offline on your own solves.
