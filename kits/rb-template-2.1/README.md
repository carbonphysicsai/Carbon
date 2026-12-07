# Ribbed Bracket 2.1: the hybrid starter

## What a hybrid model is

A hybrid model has two parts that run as one model. The first is a cheap physics estimate, computed from the same
design inputs your model is given. The second is a learned correction: a small network trained to predict what the
estimate misses. For each output, the correction scales the physics estimate: the network learns by what factor the
estimate is off, and the network starts from the estimate.

The idea is that the physics estimate carries the broad trend, so the learned part has a smaller job. Whether that
helps your model is something to measure. The exam does not give a hybrid any credit for being one: every model is
rebuilt and scored the same way, as *How you're tested* says.

## What the starter is

The folder `kits/rb-template-2.1` holds a complete recipe you can practise as it is. It is a template: the physics
estimate is on, and the learned correction is switched on for every output.

- **The physics estimate:** a coarse beam model of the bracket, built into the graph, with a few constants fitted to
  the published training rows.
- **Three rules built into the model**, each worked out from the public training data:
  - the frequencies from `first_mode_hz` to `modes_hz_10` never go down: each is at least the one below plus a
    small gap;
  - the five stress outputs never go below zero;
  - the patch frequency (`patch_dynamic_frequency_hz`) stays inside its published band, 80 to 600 Hz.

  The 16 frequency and stress outputs get no trained output scaling. The patch frequency keeps its trained output
  scaling and is held inside its band as the graph's last step. The rules are there because Carbon's build rescales
  every output after the model, using figures from the training rows it picks, and that rescaling could otherwise
  break them, so each rule is worked out to hold for any such pick. All three rules are applied after the learned
  correction, so they hold with the correction on. Keep all three if you change the model.
- **The learned correction, switched on:** a small network (a linear term plus one small hidden layer) that reads
  the design numbers and a few of the estimate's own values, and scales the physics estimate for each output. It
  starts from the estimate: before training, every output is the beam estimate. Where the physics says an output
  cannot depend on something, the correction for that output is not given it, so that property holds by
  construction. As shipped, the correction is on for all 22 outputs (`CORRECTION_OUTPUTS = None` in
  `rb20_hybrid_starter.py`), and Carbon's build trains it, the output scaling of the six outputs not among those 16,
  and the confidence values. You can switch the correction off (`CORRECTION_OUTPUTS = []`) or keep it only for
  the outputs you choose (a list of output positions).
- **What it learned from:** the published training set only.
- **Confidence values:** it gives one for each scored output, which this version requires.

It is an example to beat. It is not a floor Carbon promises, and nothing about it says how a model scores on the exam.

## What we found when we built it

We built a hybrid starter: the beam model, fitted to the training data, plus a small learned correction. We tested
it on public training cases that were held out from each fit. We set the pass rule before the run, and the hybrid did
not pass it, so it is not our starter as built.

Compared with the fitted beam model alone, the hybrid's typical (median) error was smaller on 15 of 22 outputs and
larger on 7.

It helped most on the two main fillet stress outputs (`static_fillet_stress_mpa_per_n`,
`dynamic_fillet_stress_mpa_per_n`) and on mode frequencies 1 and 2 (`modes_hz_1`, `modes_hz_2`). It was also
somewhat better on `modes_hz_4` to `modes_hz_10`, the patch frequency (`patch_dynamic_frequency_hz`), both principal
stress outputs (`patch_dynamic_max_principal_at_vm_frequency`, `patch_static_max_principal`) and the fillet stress at
the base (`dynamic_fillet_stress_base_mpa_per_g`).

It made seven outputs worse: `first_mode_hz`, the two worst-band displacement outputs (`worst_dynamic_mm_per_n`,
`worst_dynamic_base_mm_per_g`), the static tip deflection (`static_tip_mm_per_n`), both tip components
(`tip_static_displacement_mm_per_n_0`, `tip_static_displacement_mm_per_n_1`) and `modes_hz_3`. These are outputs
where the fitted beam model alone was already close. (`first_mode_hz` and `modes_hz_1` are different outputs.)

Against the learned model alone, the hybrid was closer on 19 of 22 outputs.

Its stated confidence was too narrow: ranges meant to hold the answer 90 percent of the time held it 56 to 79
percent of the time, depending on the output.

We then tried a second version that keeps the correction only for outputs where a check inside the training data
showed it helped. We designed it after seeing the first result, so treat it as exploratory. We checked it on new
splits of the same 219 public training cases, and again on the first splits. New splits are not new data.

It did not pass on either: on public training data our hybrid did not beat the fitted beam model by the rule we had
set. Its typical (median) error was smaller than that of the beam model calculated directly on 16 of 22 outputs on
the new splits and on 15 on the first splits, but that is not the pass rule. The first release of this starter
therefore shipped with the learned correction switched off.

This release switches the correction on for every output. Carbon checked the starter as shipped against the exam's
checks before releasing it. We do not publish results on the exam's hidden cases, and that check is not a promise
about how any model scores. The public results in this section are unchanged: on public training data the
correction did not beat the beam model by the rule we had set.

Plan on a learned part: on public held-out rows, the beam model alone has the errors shown above.

We also compared like with like, sending both through the same build, and counting for each output how often the
answer was close enough. On the new splits, the version with the learned correction did better than the beam model
alone on 11 of 22 outputs and worse on 3. On the other 8 the correction was switched off, so the two are the same.
This comparison helps explain the result. It was not the pass rule, and it does not mean you will gain anything.

The build step itself cost accuracy. After the build, the beam model alone did worse than the same model calculated
directly on 12 of 22 outputs, better on 9 and the same on 1. A starter built this way does not reproduce the beam
model calculated directly.

Its stated confidence was still too narrow: ranges meant to hold the answer 90 percent of the time held it 58 to 89
percent of the time.

We make no promise that the correction helps your model, on every output or on some. Check it on cases you have
held out yourself.

These are development results on public training data. They are not an exam result and do not say how any model
would score.

## What we checked on the starter

- **Physics checks, correction on (this release):** none of the exam's physics checks (g1 to g5) failed on the 219
  public training rows, on the same rows with `rib_count` changed from its training value, on 150 load-map tuples,
  or on 3,000 made-up rows that include inputs beyond the public training rows, each with 3 training seeds.
- **Physics checks, correction off (first release):** none of the exam's physics checks (g1 to g5) failed on the 219
  public training rows, on 150 load-map tuples, or on 3,000 made-up rows that include inputs beyond the public
  training rows, each with 3 training seeds; nor on 132 further public rows checked separately.
- **The patch frequency band:** the first release had nothing in the model that kept `patch_dynamic_frequency_hz`
  in its allowed band. With the correction switched on, it left the band on some public and made-up rows, so this
  release holds it inside the band by construction (the third rule above).

The two checks below were made on the first release, with the correction off. We have not repeated them with the
correction on.

- **A check that failed:** our plain-code calculation of the model was meant to match the model Carbon builds within
  0.1 percent. It does not. On the three dynamic stress outputs it differs by up to 1.4 percent, on about 1 percent of
  rows; on a typical row the two agree to about 2 parts in a million. Run in the same 32-bit precision, it still
  differs, and why is not shown. The model Carbon builds is the reference: check your own model through Carbon's
  build, not only in your own code.
- **What the first two rules cost:** measured on the training rows themselves (not held out), median relative error,
  compared with the same beam model without the rules: `dynamic_fillet_stress_mpa_per_n` rose from about 19 to 26
  percent, and `patch_dynamic_max_principal_at_vm_frequency` from about 20 to 27 percent. `patch_static_max_principal`
  improved, from 39 to 34 percent. `first_mode_hz` (0.26 to 0.53 percent) and `modes_hz_3` (1.9 to 2.6 percent) got
  slightly worse; most other outputs changed little or not at all.

## How it fits in a recipe

The whole hybrid is one graph. Both parts are written in the graph, so Carbon checks every operation in them, rebuilds
the graph on its own side and trains it itself; your Python never runs there (see *Writing a graph* in the miner
guide).

## Run it, then change one thing at a time

1. Get the starter and put its graph in your workspace. `kits/rb-template-2.1` holds the recipe (`recipe.json`), the
   model's source (two `.py` files) and, in `submission/`, the graph: its manifest (`manifest.json`) and two graph
   documents named by their sha256. Practice reads the manifest and the documents from your local workspace, under
   the names `level4-manifest.json` and `level4-doc-<sha256 of the document>.json`.

   With MCP: start a practice campaign (`carbon_launch` with agent `none`; no wallet is needed) and attach it
   (`carbon_attach_campaign` with the 32-character campaign id, without the `cmp-` prefix). A tool call's arguments
   are capped, so a large document goes in pieces: write each piece with the workspace action `write_file` (pieces of
   at most 8,700 bytes), then run one workspace `run_python` that joins them and writes the documents to `../output`
   under the names above. Files written there are exported to your workspace under those names. For the starter's
   larger document, written as pieces `starter-part-00.bin`, `starter-part-01.bin` and so on in order:

   ```python
   from pathlib import Path
   import hashlib
   pieces = sorted(Path('.').glob('starter-part-*.bin'))
   body = b''.join(p.read_bytes() for p in pieces)
   name = hashlib.sha256(body).hexdigest()
   out = Path('../output')
   (out / ('level4-doc-' + name + '.json')).write_bytes(body)
   (out / 'level4-manifest.json').write_bytes(Path('starter-manifest.bin').read_bytes())
   print(len(body), name)
   ```

   The smaller document fits in one `write_file` under its final name. Read the task's result
   (`carbon_research_v2__get_research_result`) and check that the printed digest is the document's. Then detach
   (`carbon_detach_campaign`).
2. Practise it, on your own machine's CPU. Practice needs no wallet and sends nothing to a validator. Run
   `carbon_practice` on that campaign with the starter's recipe.
3. Read the error for each output and each physics check. Practice runs the exam's physics checks on every practice
   answer and names each one that fails, with how many practice answers broke it. On the exam, one broken answer
   makes the whole submission not scored.

   **On this version the practice cases are rows from the published training set.** A model that trained on them is
   being scored on its own training data. Practice shows that your recipe builds, runs and passes its checks. Its
   errors do not predict the exam, and they do not tell you which of two recipes is better.
4. To see what each part is worth, compare recipes on your own machine on training rows you hold out: leave some
   rows out of training, then measure on those. Hold rows out with `train_fraction`, not by passing a smaller set of
   rows to the trainer. The trainer takes each output's mean and spread from every row you pass it, and uses them to
   turn the model's answers back into real values. A smaller set shifts that step, so your held-out errors can
   mislead you. The exam passes the full public training set to the trainer, and `train_fraction` holds rows out of it.
   - the starter as shipped (the beam estimate with the correction on for every output);
   - the starter with the correction switched off (`CORRECTION_OUTPUTS = []`), or on only for the outputs you choose;
   - the learned network alone, with the estimate removed;
   - your own change.

   The estimate's constants are fitted to training rows, so fit them again without the rows you hold out. Choose
   which outputs get the correction on rows you hold back for that, never on the rows you judge the model on.
5. Keep a note of each: what changed, the held-out errors, the checks. If your hybrid does not beat the simpler
   recipes on rows it never saw, find out why before you freeze it. Winning there is still not an exam win.
6. When a practice is eligible, freeze it and submit.

## The zero line and the first crown

**Running the starter unchanged scores about 0.** On each cell the zero line is the best of a fixed set of free
baselines measured on the hidden cases: classical curve fits, a nearest-TRAIN-row lookup, simple physics shortcuts,
this starter (both untrained and as shipped) and one model of our own that is not published. No earlier crowned model
is part of the 2.1 zero line. To score on a cell you have to do better than all of them. The starter is a place to
start, not a result to resubmit.

The first crown needs a total above 0.05, and above 0.05 on the hidden confirmation cases too. After that you must beat the king's total by more than 0.0086. A tie keeps the king.

## Ways to beat it

- Make the physics estimate closer to the reference.
- Check that the estimate survives the build: compare it after the build with the same estimate computed directly.
- Make the correction better at what is left: its inputs, its size and how its output is scaled.
- Keep the physics checks true by how the model is built, not by hoping training finds them. If you change the
  model, keep its three built-in rules.
- Make the confidence values honest: on our held-out rows they were too narrow.
- Fit constants offline on your own solves.
