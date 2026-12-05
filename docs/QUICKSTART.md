# Carbon quickstart: from zero to your first submit

The full guide is `docs/MINING.md`.

| Challenge | id, version | starter kit | number type |
|---|---|---|---|
| Ribbed Bracket | `f08-ribbed-bracket` 2.0 | `kits/rb-template-2.0` | float32 |
| AI chip cooling | `ai-chip-cooling` 1.0 | `kits/ai-chip-cooling-template-1.0` | float64 |
| Electric motor | `electric-motor-magnetics` 1.9 | `kits/motor-template-1.9` | float64 |

## Read this first

Open your exam's `EXAM_EXPLAINED.md`: the part, the inputs and outputs, the hidden case groups, the score and the gates.

The official spec file for each exam is `kits/f08_ribbed_bracket_2_0/published_exam.json` (Ribbed Bracket), `kits/ai_chip_cooling/published_exam.json` (AI chip cooling) and `kits/motor_1_9/published_exam.json` (Motor).

- Your total is accuracy only: the mean of three equal parts on hidden cases, **hard**, **limit** and **transfer**. You must also pass an in-range accuracy gate.
- `docs/MINING.md`, **How you're tested**: gates, speed and what stays hidden. Its "0.5 x A + 0.5 x D" line is for other versions.
- `carbon_challenges_v1__describe`: input and output names, number type, training ranges.
- `carbon_challenges_v1__scoring_rules`: formula, parts and gate names.

**Ribbed Bracket 2.0**

- `kits/rb-template-2.0/EXAM_EXPLAINED.md`
- `kits/rb-template-2.0/README.md`: the starter.
- `kits/rb-template-2.0/rb20_beam_baseline.py`: a physics estimate you can copy.
- `carbon/challenge_kit/data/f08-dev-train-2p0-v3.source.jsonl`: the 219 training rows. Practice runs on them.

**AI chip cooling 1.0**

- `kits/ai-chip-cooling-template-1.0/EXAM_EXPLAINED.md`
- `kits/ai-chip-cooling-template-1.0/README.md`: the starter, and a tail check that is measured but not scored.
- `kits/ai-chip-cooling-template-1.0/joint_1d_baseline.py`: a physics estimate and the 50 inputs (`INPUT_NAMES`).
- `kits/ai_chip_cooling/train.npz` and `practice.npz`: the 37 training rows.
- `docs/MINING.md`, **AI chip cooling 1.0**.

**Electric motor 1.9**

- `kits/motor-template-1.9/EXAM_EXPLAINED.md`
- `kits/motor-template-1.9/README.md`: the starter and the three physics laws.
- `kits/motor-template-1.9/check_physics_laws.py`: run it on your model.
- `carbon/challenge_kit/data/motor-dev-train-1p9-v2.source.jsonl`: the 194 training rows. Practice runs on them.
- `kits/motor/HOW_YOURE_TESTED.md` is for Motor 1.8. Do not use it for 1.9.

## What you submit

A **recipe**, not trained weights: a JAX graph (your model as array operations) and training settings in `recipe.json`. Carbon rebuilds the graph, trains it from scratch on the public training rows, then grades it on hidden cases. Your Python never runs on Carbon's side.

## 1. Install

You need Ubuntu 22.04 or 24.04 (x86-64), 32 GB of memory, 4 CPUs or more, about 150 GiB free disk and Docker. A GPU is optional: add `--gpu` to the install line if you have an NVIDIA one.

```bash
git clone https://github.com/carbonphysicsai/Carbon.git ~/carbon
~/carbon/scripts/install_miner.sh --pytorch --service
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
~/carbon/.venv/bin/carbon-miner-signer --wallet <your wallet> --hotkey <your hotkey> --enable-fee-burns finney
```

## 3. Load the starter

These are your agent's MCP tools.

1. `carbon_launch` with `{"challenge": "<id>", "challenge_version": "<version>", "agent": "none"}`. Keep the campaign id: the 32 characters, without `cmp-`.
2. `carbon_observe` until `state` is `READY`.
3. `carbon_attach_campaign` with `{"campaign": "<id>"}`.
4. Load the graph. The large file goes in pieces.

### Electric motor 1.9

The graph is a manifest and two files in `kits/motor-template-1.9/submission/`.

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
| `rb-template-2.0` | `b78d15b5....json`, 230924 bytes | `8e84eaf7....json` |
| `ai-chip-cooling-template-1.0` | `28b61c42....json`, 221061 bytes | `c90135ee....json` |

The tool is `carbon_research_v2__start_research_task` with `{"kind": "workspace", "action": "write_file", "arguments": {"name": "<file>", "content_base64": "<base64>", "expected_digest": null}, "hypothesis": "...", "expected_effect": "..."}`. For `run_python` the arguments are `{"source": "<code>", "files": [<the piece names and starter-manifest.bin>], "hypothesis": "...", "expected_effect": "..."}`. Read a result with `carbon_research_v2__get_research_result` and `{"task_id": "<id>", "poll_sequence": 0}`.

Then call `carbon_detach_campaign`.

## Make your own model

1. Write a Python file like the kit's `*_hybrid_starter.py`. It defines `FRAMEWORK = "jax"`, `INPUTS`, `init(key)` returning the parameters, and `forward(params, *inputs)`. See `docs/MINING.md`, **Writing a graph**.
2. Turn it into a graph. `--interface` is the `interface` field in the kit's `submission/manifest.json`. For the motor:

```bash
cd ~/carbon && JAX_ENABLE_X64=1 JAX_PLATFORMS=cpu PYTHONPATH=.:kits/motor-template-1.9 .venv/bin/python -m carbon.level4.tooling lower kits/motor-template-1.9/motor19_hybrid_starter.py my_submission --challenge electric-motor-magnetics --challenge-version 1.9 --interface sha256:d0681213c43393b1a08785394fcc803c57d42030c5630533caeb6b328215dd75 --batch 8
```

For AI chip cooling, use its folder, file, id and version. For Ribbed Bracket, also leave out `JAX_ENABLE_X64=1`. `--batch` must equal your recipe's `batch_size` (AI chip cooling: at most 36). The command prints your **submission digest** and writes `my_submission/`. The unchanged motor and cooling starters give the shipped digest; the Ribbed Bracket starter gives a different one.

3. Copy the kit's `recipe.json` and set `source.submission_digest` to your digest. You may change `procedure.configuration.training`. Keep `challenge` and `output` unless your inputs or outputs change.
4. Load `my_submission/` as in section 3, then practise. Practice also checks the 32 KiB size limit (`fitted_info_over_budget`).

Your graph returns each scored answer plus a confidence value for it (log sigma). Confidence values are required and add no points.

## 4. Practise

Call `carbon_practice` with `{"campaign": "<id>", "hypothesis": "what this trial tests", "strategy": <the kit's recipe.json>}`, then `carbon_wait` with `{"campaign": "<id>", "wait_seconds": 600}`. Stay connected until it finishes.

- Practice runs on the training rows. It does not predict your exam score.
- Ribbed Bracket practice names each failed physics check. Motor and AI chip cooling practice run **no physics checks**: check your model yourself.
- Motor:

```bash
cd ~/carbon && PYTHONPATH=. .venv/bin/python kits/motor-template-1.9/check_physics_laws.py kits/motor-template-1.9
```

## 5. Rules

**All three**

- Use the exam's number type exactly. Motor and cooling: turn on `jax_enable_x64` before you build or export. Ribbed Bracket: do not.
- `train_fraction` must be below 1.
- Batch size at most the rows that train.
- The whole graph, constants included: at most 32 KiB compressed.
- Build and inference: at most 648 seconds each.
- **Speed:** at most Ribbed Bracket 2.08 s, AI chip cooling 3.3 s, Motor 3.3 s per design (Ribbed Bracket and Motor: 1/500 of the reference solver). Slower means no score.
- **Row independence:** a case must get the same answer whatever else is in the batch. No batch statistics.
- **In-range accuracy:** pass or fail on hidden cases like the training data. The limit is not published and practice cannot check it. Hold rows back and test yourself.
- An ensemble is written `{"members": [{}, {}, {}, {}]}` under `procedure.configuration.ensemble`. A bare list is refused (`graph_route_ensemble_invalid`).

**Ribbed Bracket 2.0:** 29 inputs; 22 answers and 22 confidence values. Optimizer adamw, adam, sgd or lion; curve constant, cosine or linear; loss mse, mae or huber. All answers finite; frequencies above 0; mode frequencies not decreasing; stresses not negative; patch frequency inside 80 to 600 Hz (stay a little inside).

**AI chip cooling 1.0:** batch size at most 36 (the starter uses 8). The peak must be at or above the end-of-burst temperature, and both at or above the coolant inlet `inlet_c`. Newer trainer options are refused; you are not charged and keep your slot.

**Electric motor 1.9:** where current flows, mean torque must be positive; on average it must rise with current density and fall with current angle. Torque that does not change over a small step fails.

## 6. Freeze and submit

1. `carbon_freeze_candidate` with `{"campaign": "<id>", "reason": "why this one", "strategy": <the same recipe>}`, then `carbon_wait`.
2. Accept the submission terms the first time (`terms_not_accepted` tells you how).
3. `carbon_submit` with `{"campaign": "<id>", "idempotency_key": "<a new name, 16 to 80 characters>"}`, then `carbon_wait`.

## The bar to beat

Each exam's opening bar was set by a Carbon reference model built in a few hours from the public training data only: hand-built physics features feeding a small ensemble. Beat it by the crown margin to become the first king.

| Challenge | opening bar | crown margin |
|---|---|---|
| Ribbed Bracket 2.0 | 0.2969 | 0.0086 |
| AI chip cooling 1.0 | 0.4411 | 0.0086 |
| Electric motor 1.9 | 0.0608 | 0.0086 |

Ribbed Bracket only: official grades rebuild your model on Carbon's NVIDIA RTX A6000, and a Ribbed Bracket build on any other machine can score noticeably higher or lower, so treat a local Ribbed Bracket total as a guide only.

To take the crown, score more than 0.0086 above the bar, or above the king once there is one.

## 7. Read the result

Call `carbon_check_result`, or press **Check for result** on the page. Every grade shows your total to 0.0001. The result is one of: new best, did not improve, **not eligible** (names the failed gate), or **does not count** (says why).

## Questions

**What does a submission cost?** 0.025 TAO, the same for every exam, burned when you submit. Your signer asks you to confirm each burn unless you set `--max-daily-fee-tao`; that cap counts every burn of the last 24 hours. Practice is free. A refusal before your submission is admitted costs nothing. If Carbon fails, you get a retry credit. A withdrawn or duplicate submission uses up its fee.

**How often can I submit?** One graded exam per exam per round (360 blocks, about 72 minutes), and at the open 3 a day per coldkey group per exam. All hotkeys under one coldkey share that. One submission can wait at a time.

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

**What does my total mean?** 0 to 1, higher is better: the mean of hard, limit and transfer. 0 means no better than the best classical fit; 1 means as accurate as the reference solver. On AI chip cooling the limit part also scores the margin to 95 degrees C. You never see per-case values.

**How do I take the crown, and what does it pay?** Beat the opening bar by more than 0.0086; after that, beat the king by more than 0.0086. A tie keeps the king. Pay: `docs/MINING.md`, **How rewards work**.

**What happens when an exam changes?** It becomes a new version with its rules published first. Old results are never re-scored. A submission still queued for a closed version is not graded and not charged (`version_closed`). Update Carbon and start a new campaign.

**Is Motor 1.8 still open?** No. Motor 1.9 is the Motor exam.

**Is the test network open for these exams?** No: its graders take no submissions. Practise on your own machine; no wallet, no network.

**Help:** Telegram [@RBequette](https://t.me/RBequette). Send the app version (`git -C ~/carbon rev-parse --short HEAD`), the exam, the exact code, and the time.
