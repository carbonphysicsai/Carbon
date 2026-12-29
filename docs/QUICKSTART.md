# Carbon quickstart: from zero to your first submit

The full guide is `docs/MINING.md`.

| Challenge | id, version | starter kit | number type |
|---|---|---|---|
| Ribbed Bracket | `f08-ribbed-bracket` 2.1 | `kits/rb-template-2.1` | float32 |
| AI chip cooling | `ai-chip-cooling` 1.1 | `kits/ai-chip-cooling-template-1.1` | float64 |
| Electric motor | `electric-motor-magnetics` 1.10 | `kits/motor-template-1.10` | float64 |

## Read this first

Open your exam's `EXAM_EXPLAINED.md`: the part, the inputs and outputs, the hidden case groups, the score and the gates.

The official spec file for each exam is `kits/f08_ribbed_bracket_2_1/published_exam.json` (Ribbed Bracket), `kits/ai_chip_cooling/published_exam_1_1.json` (AI chip cooling) and `kits/motor_1_10/published_exam.json` (Motor).

- Your total is accuracy only: the mean of three equal parts on hidden cases, **hard**, **limit** and **transfer**. You must also pass an in-range accuracy gate.
- `docs/MINING.md`, **How you're tested**: gates, speed and what stays hidden. Its "0.5 x A + 0.5 x D" line is for other versions.
- `carbon_challenges_v1__describe`: input and output names, number type, training ranges.
- `carbon_challenges_v1__scoring_rules`: formula, parts and gate names.

**Ribbed Bracket 2.1**

- `kits/rb-template-2.1/EXAM_EXPLAINED.md`
- `kits/rb-template-2.1/README.md`: the starter.
- `kits/rb-template-2.1/rb20_beam_baseline.py`: a physics estimate you can copy.
- `carbon/challenge_kit/data/f08-dev-train-2p0-v3.source.jsonl`: the 219 training rows. Practice runs on them.

**AI chip cooling 1.1**

- `kits/ai-chip-cooling-template-1.1/EXAM_EXPLAINED.md`
- `kits/ai-chip-cooling-template-1.1/README.md`: the starter, and a tail check that is measured but not scored.
- `kits/ai-chip-cooling-template-1.1/cooling_1d_baseline.py`: a physics estimate and the 50 inputs (`INPUT_NAMES`).
- `kits/ai_chip_cooling/train.npz` and `practice.npz`: the 37 training rows.
- `docs/MINING.md`, **AI chip cooling 1.1**.

**Electric motor 1.10**

- `kits/motor-template-1.10/EXAM_EXPLAINED.md`
- `kits/motor-template-1.10/README.md`: the starter and the three physics laws.
- `kits/motor-template-1.10/check_physics_laws.py`: run it on your model.
- `carbon/challenge_kit/data/motor-dev-train-1p9-v2.source.jsonl`: the 194 training rows. Practice runs on them.
- `kits/motor/HOW_YOURE_TESTED.md` is for Motor 1.8. Do not use it for 1.10.

## What you submit

A **recipe**, not trained weights: a JAX graph (your model as array operations) and training settings in `recipe.json`. Carbon rebuilds the graph, trains it from scratch on the public training rows, then grades it on hidden cases. Your Python never runs on Carbon's side.

## 1. Install

You need Ubuntu 22.04 or 24.04 (x86-64), 32 GB of memory, 4 CPUs or more, about 150 GiB free disk and Docker. A GPU is optional: add `--gpu` to the install line if you have an NVIDIA one.

```bash
git clone https://github.com/carbonphysicsai/Carbon.git ~/carbon
~/carbon/scripts/install_miner.sh --pytorch --service --network finney
```

Connect your agent (Claude Code here; any MCP agent works):

```bash
claude mcp add carbon --scope user -- ~/carbon/.venv/bin/carbon-mcp --configuration ~/.carbon/development-launchpad/environment/runner-profile.json
```

Ask your agent to call `carbon_setup_status` and follow it, or open http://127.0.0.1:8788. You need no wallet to practise. To practise without a wallet, ask your agent to call `carbon_setup_practice` with {"confirm": true}.

## 2. To submit, you also need

- A hotkey registered on the subnet: mainnet is 116, the test network is 567.
- Your signer, running in its own terminal until your submission is rebuilt. Every paid submission burns a fee, so turn fee burns on: `finney` for mainnet, `testnet` for the test network.

```bash
~/carbon/.venv/bin/carbon-miner-signer --wallet <your wallet> --hotkey <your hotkey> --enable-gamma-spends finney
```

## 3. Load the starter

These are your agent's MCP tools.

1. `carbon_launch` with `{"challenge": "<id>", "challenge_version": "<version>", "agent": "none"}`. Keep the campaign id: the 32 characters, without `cmp-`.
2. `carbon_observe` until `state` is `READY`.
3. `carbon_attach_campaign` with `{"campaign": "<id>"}`.
4. Load the graph. The large file goes in pieces.

### Electric motor 1.10

The graph is a manifest and two files in `kits/motor-template-1.10/submission/`.

a. In the `submission` folder, cut the large file into pieces of at most 8,700 bytes. This writes `starter-part-00.bin` to `starter-part-06.bin`:

```python
from pathlib import Path
body = Path('9f3a2e6ace749c03b5b428308baef2d22117b3d408ad5708c8bfedf5cc6d295a.json').read_bytes()
for i in range(0, len(body), 8700):
    Path(f'starter-part-{i // 8700:02d}.bin').write_bytes(body[i:i + 8700])
print(len(body), 'bytes')
```

b. Write each piece with the workspace action `write_file`, under the same name; `content_base64` is the file's bytes in base64. Write `manifest.json` as `starter-manifest.bin`. Write the small file in one piece as `level4-doc-66399a3bb770924267acc2313a0e2f63fc959d0af1a3cb10737bea8f0eb43aba.json`.

c. Join the pieces with one `run_python`:

```python
from pathlib import Path
import hashlib
body = b''.join(p.read_bytes() for p in sorted(Path('.').glob('starter-part-*.bin')))
name = hashlib.sha256(body).hexdigest()
out = Path('../output')
(out / ('level4-doc-' + name + '.json')).write_bytes(body)
(out / 'level4-manifest.json').write_bytes(Path('starter-manifest.bin').read_bytes())
print(len(body), name)
```

d. The result must print `54406` and a name starting `9f3a2e6a`. If not, write the pieces again.

### The other two starters: same steps

| kit | large file (cut it) | small file (write whole, as `level4-doc-<name>.json`) |
|---|---|---|
| `rb-template-2.1` | `318255bc....json`, 231223 bytes | `8e84eaf7....json` |
| `ai-chip-cooling-template-1.1` | `e87865dc....json`, 381376 bytes | `0c93c3f6....json` |

The tool is `carbon_research_v2__start_research_task` with `{"kind": "workspace", "action": "write_file", "arguments": {"name": "<file>", "content_base64": "<base64>", "expected_digest": null}, "hypothesis": "...", "expected_effect": "..."}`, with `hypothesis` and `expected_effect` next to `kind`, `action` and `arguments`. For `run_python` the arguments are `{"source": "<code>", "files": [<the piece names and starter-manifest.bin>], "hypothesis": "...", "expected_effect": "..."}`, and give `hypothesis` and `expected_effect` both inside `arguments` and next to them (a `run_python` without them inside `arguments` is refused). Read a result with `carbon_research_v2__get_research_result` and `{"task_id": "<id>", "poll_sequence": 0}`.

Then call `carbon_detach_campaign`.

## Make your own model

1. Write a Python file like the kit's `*_hybrid_starter.py`. It defines `FRAMEWORK = "jax"`, `INPUTS`, `init(key)` returning the parameters, and `forward(params, *inputs)`. See `docs/MINING.md`, **Writing a graph**.
2. Turn it into a graph. `--interface` is the `interface` field in the kit's `submission/manifest.json`. For the motor:

```bash
cd ~/carbon && JAX_ENABLE_X64=1 JAX_PLATFORMS=cpu PYTHONPATH=.:kits/motor-template-1.10 .venv/bin/python -m carbon.level4.tooling lower kits/motor-template-1.10/motor19_hybrid_starter.py my_submission --challenge electric-motor-magnetics --challenge-version 1.10 --interface sha256:d0681213c43393b1a08785394fcc803c57d42030c5630533caeb6b328215dd75 --batch 8
```

For AI chip cooling, use its folder, file, id and version. For Ribbed Bracket, also leave out `JAX_ENABLE_X64=1`. `--batch` must equal your recipe's `batch_size` (AI chip cooling: at most 36). The command prints your **submission digest** and writes `my_submission/`. The unchanged motor and cooling starters give the shipped digest; the Ribbed Bracket starter gives a different one.

3. Copy the kit's `recipe.json` and set `source.submission_digest` to your digest. You may change `procedure.configuration.training`. Keep `challenge` and `output` unless your inputs or outputs change.
4. Load `my_submission/` as in section 3, then practise. Practice also checks the 32 KiB size limit (`fitted_info_over_budget`).

Your graph returns each scored answer plus a confidence value for it (log sigma). Confidence values are required and add no points.

## 4. Practise

Call `carbon_practice` with `{"campaign": "<id>", "hypothesis": "what this trial tests", "strategy": <the kit's recipe.json>}`, then `carbon_wait` with `{"campaign": "<id>", "wait_seconds": 600}`. Stay connected until it finishes.

- Practice runs on the training rows. It does not predict your exam score.
- Ribbed Bracket practice runs the `physics_pool` checks and names each one that fails. AI chip cooling practice runs **no checks**. Motor practice runs **no physics checks**; `check_physics_laws.py` in the Motor kit covers the three laws on your machine. Check the rest yourself.
- Motor:

```bash
cd ~/carbon && PYTHONPATH=. .venv/bin/python kits/motor-template-1.10/check_physics_laws.py kits/motor-template-1.10
```

## 5. Rules

**All three**

- Use the exam's number type exactly. Motor and cooling: turn on `jax_enable_x64` before you build or export. Ribbed Bracket: do not.
- `train_fraction` must be below 1.
- Batch size at most the rows that train.
- The whole graph, constants included: at most 32 KiB compressed.
- Build and inference: at most 648 seconds each. The whole rebuild has 947 seconds in total, except on Motor 1.10, where it has 1,590 seconds (26 and a half minutes) because its exam banks are larger. Your model is built and run with 4 CPUs, 16 GiB of memory, 4 GiB of scratch space and up to 2 GiB of output.
- **Speed:** at most Ribbed Bracket 2.08 s, AI chip cooling 3.3 s, Motor 3.3 s per design (Ribbed Bracket and Motor: 1/500 of the reference solver). Slower means no score.
- **Row independence:** a case must get the same answer whatever else is in the batch. No batch statistics.
- **In-range accuracy:** pass or fail on hidden cases like the training data. Each exam's limits are published in its `EXAM_EXPLAINED.md`, and practice cannot check them. Hold rows back and test yourself.
- An ensemble is written `{"members": [{}, {}, {}, {}]}` under `procedure.configuration.ensemble`. A bare list is refused (`graph_route_ensemble_invalid`).

**Ribbed Bracket 2.1:** 29 inputs; 22 answers and 22 confidence values. Optimizer adamw, adam, sgd or lion; curve constant, cosine or linear; loss mse, mae or huber. All answers finite; frequencies above 0; mode frequencies not decreasing; stresses not negative; patch frequency inside 80 to 600 Hz (stay a little inside).

**AI chip cooling 1.1:** batch size at most 36 (the starter uses 8). The peak must be at or above the end-of-burst temperature, and both at or above the coolant inlet `inlet_c`. Trainer options: everything listed for trainer v3/v5 is accepted; `backend`, `curriculum`, `pde_weight` and `physics_warmup_steps` are refused (not charged, and you keep your slot).

**Electric motor 1.10:** on average over designs Carbon keeps private, mean torque must be positive; on every answer the mean of the torque curve may not be meaningfully below zero where current flows (a small tolerance applies). On average it must rise with current density and fall with current angle. Torque that does not change over a small step fails.

## 6. Freeze and submit

1. `carbon_freeze_candidate` with `{"campaign": "<id>", "reason": "why this one", "strategy": <the same recipe>}`, then `carbon_wait`.
2. Accept the submission terms the first time (`terms_not_accepted` tells you how).
3. `carbon_submit` with `{"campaign": "<id>", "idempotency_key": "<a new name, 16 to 80 characters>"}`, then `carbon_wait`.

## 6b. Checks that refuse a grade

A grade is refused, with no score, if any one check below fails. A good score on the other checks never makes up for it. The board names the
check and its published rule; the rules inside each check are listed here. It never shows which design. One answer that is not a finite number fails `physics_pool` and also `in_range_accuracy`, so the board can name two checks for one cause. Practice checks differ by exam: Ribbed Bracket practice runs the `physics_pool` checks and names a failed one; AI chip cooling practice runs no checks; Motor practice runs no physics checks, and `check_physics_laws.py` covers the laws on your machine. Check your answers against these yourself before paying.

The checks that run on every exam:

| Check (as shown on the board) | What it checks | Limit |
|---|---|---|
| `physics_pool` | Your answers obey the physics rules listed in the exam's `EXAM_EXPLAINED.md`. They are checked on every design asked, inside and outside the public range. | Listed there |
| `in_range_accuracy` | On hidden designs inside the training range, your errors stay small. | For each output, in each in-range class, the 90th percentile of |error| / U must be at most the limit listed in the exam's `EXAM_EXPLAINED.md`. On Carbon-JAX v3 exams, U is each output's published unit scale (population standard deviation over the public TRAIN reference outputs in facts.json; on earlier v2 exams, U is the reference solver's uncertainty). A value equal to the limit passes. The check fails if any answer there is not a finite number. |
| `row_independence` | An answer does not depend on which other designs are asked with it. Carbon asks a sample of designs again, in another order, on a fresh copy of your model. | Each value must agree within 1e-06 relative (0 absolute). |
| `speed` | Your model is fast. After one untimed warm-up call on a public design (so loading and compile are not timed), Carbon times single-design calls on sample designs and takes the median of 20. | The median per design must be at most the ceiling listed in the exam's `EXAM_EXPLAINED.md`. |

Each exam's `EXAM_EXPLAINED.md` lists its own physics rules, in-range limits and speed ceiling.

## The bar to beat

On every exam: The first crown needs a total above 0.05, and above 0.05 on the hidden confirmation cases too. After that you must beat the king's total by more than 0.0086. A tie keeps the king. The leader of the regrade of the 5 December submissions becomes the first king when a version opens, and needs the same first-crown bar.

Ribbed Bracket 2.1: official grades rebuild and train your model from scratch on Carbon's NVIDIA RTX A6000 (float32; do not turn on `jax_enable_x64`). Training on any other machine, including another GPU or a CPU, can give noticeably different weights and a different score, so treat a local Ribbed Bracket total as a guide only. The build and the inference may each take at most 648 seconds, and each design must be answered in at most 2.08 s (1/500 of the reference solver's 1040 s). Slower means no score.

To take the crown from a king, score more than 0.0086 above the king's total.

## 7. Read the result

Call `carbon_check_result`, or press **Check for result** on the page. Every grade shows your total to 0.0001. The result is one of: new best, did not improve, **not eligible** (names the failed gate), or **does not count** (says why).

## Questions

**What does a submission cost?** 2.25 Gamma, the same for every exam, paid from the Gamma deposit at your miner hotkey as one hotkey-signed spend when you submit (no TAO, no gas). Your signer asks you to confirm each spend unless you set `--max-daily-gamma`. **Notice, 29 Dec 2026 (UTC):** the old 0.0125 TAO burn rail ended at block 9,829,320 (about 15:00 UTC, 10:00 AM EST, on 29 Dec 2026); Gamma is now the only way to pay. Top up your hotkey with `scripts/topup_gamma.py` (a dry run until you add `--execute` with your coldkey wallet), start your signer with `--enable-gamma-spends finney`, and check your deposit with `scripts/show_gamma_deposit.py`; the steps are in [Mining on Carbon](MINING.md). Update to the current public main before submitting (`git pull origin main`). An older checkout may fail to pay, because the challenges no longer accept a new TAO burn. A TAO burn finalized at or before that block and not yet spent, and any retry credit you hold, still pay for a submission. Practice is free. A refusal before your submission is admitted costs nothing. If Carbon fails, you get a retry credit. A withdrawn or duplicate submission uses up its fee.

**Why is my score 0?** A score of 0 means your model is at or below the free baselines, such as the public starter and classical fits; the best of them on each case sets the zero line. To score, you have to beat them. Your private feedback also shows the raw total before it is floored at 0, which can be negative. Use it to track your progress.

**I submitted on 5 December. What happens to my submission?** It was graded again on the new version before that version opened, under the same hotkey, with no new fee. It is ranked on the new board, and the leader there is the first king when the version opens. Ties go to the earlier submission. We also fixed a build-time problem: the published 648 seconds now count from the start of your program, and affected builds were run again. If your submission cannot build on the new version, or its build goes over the time limit, it is not ranked there. The reason is not shown; the operator can confirm it on request. A regraded submission does not also get a retry credit. If your hotkey was deregistered when the regrade ran, its submissions are regraded if you register it again. 

**How do I hold out rows to test an idea on Ribbed Bracket 2.1?** Use `train_fraction`. Do not pass a smaller set of rows to the trainer. The trainer takes each output's mean and spread from every row you pass it, so a smaller set shifts how answers are turned back into real values, and your local errors can mislead you, badly for a fixed-physics graph. The exam passes the full public training set to the trainer, and `train_fraction` holds rows out of it.

**Does my local run match my official score?** Not exactly. Your own hardware never changes your grade: the official grade always rebuilds your model from the recipe on the validator's machine, under the same limits for everyone (4 CPUs, 16 GiB, 648 seconds to build and 648 seconds to run). Practice runs on your machine. On CPU a practice can train to a slightly different model than the rebuild, so your local score may not match your official score, and near a physics check a CPU practice can pass where the rebuild fails, or the other way round. The page says "You practised on CPU" when that applies; it is a note only and changes no gate. Use your local scorer to find bugs and compare ideas, not as a promise of your official score. Use GPU practice if you have one.

**What number type does my graph use, and how exact are results?** The number type is fixed per exam and checked exactly: Ribbed Bracket is float32, Motor and AI chip cooling are float64, and a graph with the wrong type is refused (`interface_dtype`). Carbon does not promise identical results between CPU and GPU. It promises repeatability on the validator. Every relaunch exam is graded in one pass, with no full repeat run. Then a keyed sample of 48 designs is asked again on a fresh copy of your model, and each answer must match the graded one within the row check's tolerance. On Motor 1.10 each torque value must also agree within 32 float32 steps (3.8147e-06 x max(1, |value|) N.m). Any mismatch fails the grade.

**What does my feedback show?** Two numbers, each to four decimal places:

- **Official score** (`total`): your total, never below 0. This is the one that counts, and the one the public board shows.
- **Raw total** (`raw.total`): the total before it is floored at 0. It can be below 0. Only you see it.

**How often can I submit?** One graded exam per exam per round (360 blocks, about 72 minutes), and at the open 3 a day per coldkey group per exam. All hotkeys under one coldkey share that. One submission can wait at a time.

**What does "one graded exam per round" mean?** Each hotkey gets one graded exam per exam in each round (an epoch of 360 blocks, about 72 minutes). If yours is already used or in progress, the answer is `epoch_limit_reached` or `hotkey_window_used`. Nothing is built or graded for that send. The message tells you when the next round or window opens: a block number, and the approximate time when it is known. Send again then.

**Can I send several at once?** Send one submission at a time. The door limits how fast each hotkey can send. A 429 `rate` answer means you were too fast: nothing was charged, so wait a little and send it again.

**I was refused. Can I just resend?** Yes, once you have fixed what the refusal names. You no longer get an extra `TRANSPORT_CONFLICT` on the next run.

**What if I get 503 `fee_verifier_unavailable`?** The chain read failed before any claim was made. Your burn is still unclaimed, so resend the same submission with the same burn later.

**How do I accept the terms without a terminal?** Read the terms text, then run the same terms command with `--accept <sha256>`, using the value it prints. Run without a terminal, it tells you this and records nothing.

**I was refused. What now?**

| You see | Do this |
|---|---|
| `epoch_limit_reached` | Wait for the next round. Nothing used. |
| `exam_daily_allowance_reached` | Wait until your earlier exams are a day old. Nothing used. |
| `hotkey_submission_waiting`, `coldkey_submission_waiting` | Wait for the waiting one to get its result. Nothing used. |
| `same_recipe_already_submitted` | Change the recipe and start a new campaign. |
| `signer_refused_not_confirmed` | The fee code was not typed correctly. Nothing spent. Submit again. |
| `signer_not_running` | Start your signer, keep it running, submit again. |
| `terms_not_accepted` | Accept the terms, submit again. |
| `interface_dtype` | Use the exam's number type. |
| `graph_route_batch_exceeds_train` | Lower the batch size. |
| `graph_route_surface_unserved` | Remove the trainer option it names. Not charged. |
| `graph_route_ensemble_invalid` | Write the ensemble as `{"members": [...]}`. |
| `construction_recipe_trust_required` | Give a confidence value for each scored output. |
| `fitted_info_over_budget` | Make the graph smaller (32 KiB compressed). |
| `construction_recipe_binding_mismatch` | Take `challenge` and `output` from this version's recipe; update Carbon. |
| `FAILED_INFRA`, `NOT_GRADED`, any `carbon_...` code | Carbon's fault. You keep your slot. |
| Time limit hit while **building** | Carbon's fault: you keep your slot and the fee is credited. |
| `WORKER_MEMORY_LIMIT_REACHED`, or time limit while your model is **answering** | Your model is too large or too slow. It counts against your day. |
| Failed gate `speed` or `row_independence` | Make the model faster; remove anything that mixes cases in a batch. |
| Not eligible on Ribbed Bracket | Often the patch frequency left 80 to 600 Hz. Stay a little inside. |

**"Not eligible" or "does not count"?** Not eligible: your model failed a required check; you are told which check, never which case. Does not count: no total, and the reason is given. An infrastructure problem does not use your allowance.

**What does my total mean?** 0 to 1, higher is better: the mean of hard, limit and transfer. 0 means no better than the zero line (the best of a fixed set of free baselines on the same cases); 1 means as accurate as the reference solver. You never see per-case values.

**How do I take the crown, and what does it pay?** The first crown needs a total above 0.05, and above 0.05 on the hidden confirmation cases too. After that you must beat the king's total by more than 0.0086. A tie keeps the king. Pay: `docs/MINING.md`, **How rewards work**.

**What happens when an exam changes?** It becomes a new version with its rules published first. Old grades never change. A submission still queued for a closed version is not graded and not charged (`version_closed`). Update Carbon and start a new campaign.

**Is Motor 1.8 still open?** No. Motor 1.10 is the Motor exam.

**Is the test network open for these exams?** No: its graders take no submissions. Practise on your own machine; no wallet, no network.

**Help:** Telegram [@RBequette](https://t.me/RBequette). Send the app version (`git -C ~/carbon rev-parse --short HEAD`), the exam, the exact code, and the time.
