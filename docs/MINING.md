<!-- Living guide (owner, 2026-10-22): keep this plain Markdown so anyone can
edit it. Whoever changes a step a miner sees (an installer flag, a Setup step,
a command, a message) updates this guide in the same change. Re-read it end to
end after each install round until launch. Help contact: the owner's Telegram
(owner, 2026-10-30; Carbon has no Discord). -->

# Mining on Carbon: quick start

Carbon is built to reward miners for fast, accurate physics models. You build them with an AI research agent on your own machine. You practise as often as you like for free. Then you send your best model to a validator, which rebuilds it from your recipe and grades it on an exam you never see.

This guide gets you from a clean machine to your first graded model.

> **You need a machine with 32 GB of memory.** With less, the installer stops at step 1 and says so ("This machine has X GiB of memory. Carbon needs 32 GB to install and practise; with less, the install fails partway. Use a machine with 32 GB or more."). An expert can go on anyway with `--allow-low-memory`; the install may fail partway.

> **SN116 Mainnet `Carbon-JAX v3.2` Starter Kits (12 active challenges · weights re-set daily, see [`WEIGHTS_20261226.md`](WEIGHTS_20261226.md) · `100` tries/day · `2.25 Gamma` fee · `1` in-flight per hotkey):** All twelve active mainnet challenges — **`high-speed-centrifugal-refrigerant-impeller 1.0`**, **`sintered-ag-sic-die-attach-delamination 1.0`**, **`dripless-quick-disconnect-poppet-cavitation 1.0`**, **`thermo-elastic-wafer-chuck-and-laser-optics 1.0`**, **`bolted-flange-contact-fretting-mechanics 1.0`**, **`package-warpage-tim-mechanics 1.1`**, **`evtol-dclink-film-capacitor-ripple-thermal 1.1`**, **`cycloidal-gear-tooth-elastohydrodynamic-contact 1.0`**, **`two-phase-vapor-chamber-wick-spreader 1.0`**, **`two-phase-microchannel-boiling-coldplate 1.0`**, **`rack-cdu-manifold-uqd-maldistribution 1.2`**, and **`cross-roller-bearing-tilt-contact 1.2`** — are in **[`kits/README.md`](../kits/README.md)** with full tensor contracts and local `preflight` commands in **[`SN116_CARBON_JAX_V3_UPGRADE.md`](../SN116_CARBON_JAX_V3_UPGRADE.md)** and the 275-code troubleshooting catalog in **[`REFUSAL_CODES_V3.md`](../REFUSAL_CODES_V3.md)**. When a new version of the same challenge replaces an old one, the old version's last payable King may keep earning under the `Handover` rule below until the new version's first King clears `0.050`. When a different challenge replaces a closed one, nothing carries over.

> **Known limit of the starters for Sintered-Ag SiC Die-Attach 1.0, Thermo-Elastic Wafer Chuck 1.0 and Two-Phase Vapor Chamber 1.0.**
> `log_sigma` must be in the output's own physical units. These three starters leave out the size of each output, so their error estimate is far too small, and preflight prints `Trust is OVERCONFIDENT`. A starter submitted unchanged may fail the self-trust conditions.
>
> To correct it in your own recipe, add one constant per output to `log_sigma` just before `return`: the natural log of the median of `|y|` for that output over the rows of the public `train.npz`.
>
> - Wafer Chuck and Vapor Chamber: all 12 outputs.
> - SiC Die-Attach: every output except index 8 (counting from 0). Add 0 there; most of its values are close to zero, and the starter is already about right for it.
>
> With this change, preflight reads `CALIBRATED` for all three with seeds 0, 1 and 2. That is a local check. It doesn't promise a pass or a score in the official exam.

### Offline-Fitted Constants (`init` vs `forward`/`step`) & `v16` King Carry-Over Rules
- **Validator From-Scratch Rebuild (`B5`):** Every `Carbon-JAX v3` submission is lowered to portable Level-4 JSON graphs and **re-initialized from scratch** on the validator (`0.05 * normal` for `physics` leaves, `-3.0` for `trust` 1D biases) before `train_v3` runs on the official public `train.npz`. Pre-fitted weights placed inside `init()` are discarded at Level-4 rebuild, and `init()` must not index `kit[...]`. Trainable capacity belongs in `params` (`<= 131,072 B` on `component`/`embedded`, `<= 262,144 B` on `server_cdu`), while small fixed analytical/physical constants in `forward()`/`init_state()`/`step()` must fit within **`<= 1,024 B`** (`float64`-only, 1D-only) across all 8 `v3.2` Doors 1–8 (or read zero-cost published `kit` tensors).
- **King Carry-Over Across Version Upgrades (`mainnet-winner-v16` `Handover`):** When a challenge rotates to a new version (past examples, all closed now: `Cold-Plate 1.1 -> 1.2`, `Actuator 1.1 -> 2.0`, `Ribbed Bracket 2.2 -> 2.3`, `Motor 1.12 -> 1.13`, `DC-Link 1.0 -> 1.1`), the sitting King on the closing version **continues earning its share of the challenge emission (sized by the day's weights schedule)** via `Handover` until the first eligible challenger crowns on the new version door (`total_score` strictly above `0.05` with all admission gates passed). Previous-version graphs are not auto-ported onto the new board because physical input/output dimensions expanded (`e.g. 24 -> 26 inputs on Motor 1.13 and 29 -> 31 inputs on Ribbed Bracket 2.3`; both are closed). Unspent submission-fee retry credits (`CREDIT_AVAILABLE`) automatically carry across versions of the same `challenge_id` for the same hotkey. They never carry to a different challenge. A challenge replaced by a different challenge is not a version change: nothing carries over, the closed challenge's last King stops earning once weights switch, and the new challenge's share goes to the Carbon Loyalty Vault until its first King clears `0.050` (this is what happened when Flange 1.0 and Impeller 1.0 replaced CoWoS 1.1 and AI Cold-Plate Twin 1.2, and when UQD 1.0 and DC-Link 1.0 replaced Ribbed Bracket 2.3 and Strain-Wave Flexspline 1.0). Two-Phase Boiling Cold-Plate 1.0, 800V SiC Power Inverter & Busbar 1.0, and Cycloidal Gear Tooth EHD Contact 1.0 each start as new challenges with no king (nothing carries over from the retired Cooling 2.0 or Coupled Actuator Twin 2.0 boards). The retired QDD 3D End-Winding & Eddy 1.0 is not on the current weights schedule, so its last King no longer earns.

> **Mainnet starts clean.** Nothing from testnet carries over to mainnet: not registrations, scores, submissions, frontier standing or any other record. Plan to register and submit again.

---

## What you need

- **A Linux machine** (x86-64; see [Supported setup](#supported-setup): 32 GB of RAM and 4 CPUs), or Windows with WSL2. It needs Docker ([install Docker Engine](https://docs.docker.com/engine/install/), start it, add yourself to the `docker` group and **log out of every session for this user and in again** so the group applies; on a server, a login alone is not enough if your user's service manager is already running: run `sudo systemctl restart user@$(id -u).service` (it may print a failed-job line and still restart) or reboot, then run the installer again) and free disk for Carbon's images; the installer checks the space first and says how much it needs. A GPU is optional; to practise on this machine's GPU, install the [NVIDIA driver](https://www.nvidia.com/en-us/drivers/) and the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html), then install with `--gpu`.
- **To practise: nothing to register.** You can run your agent and practise on any Challenge without a wallet, a registration or a signer (see **Just want to practise?** in step 4).
- **To freeze and submit: a Bittensor wallet with a hotkey registered on the subnet of the Challenge you submit to** (subnet 116 on mainnet for every Challenge, for example Centrifugal Refrigerant Impeller 1.0, Sintered-Ag SiC Die-Attach & Delam 1.0, Dripless UQD Poppet & Cavitation 1.0, Wafer Chuck & Laser Optics 1.0, Bolted Flange Contact & Fretting 1.0, Package Warpage & TIM 1.1, eVTOL DC-Link Film Capacitor 1.0, Cycloidal Gear Tooth EHD Contact 1.0, Two-Phase Vapor-Chamber Spreader 1.0, Two-Phase Boiling Cold-Plate 1.0, Rack CDU Manifold & UQD 1.2, and Cross-Roller Bearing Contact 1.2). Carbon never asks for your keys or seed phrase. Your hotkey stays in your own wallet.
- **A model key from a provider**, if you want Carbon's agent (Graphite) or Hermes to do the research. Setup lists the providers each agent can use. Save the key in a file only you can read; Carbon reads it from that file. Skip this if you bring your own agent, e.g. Claude Code, which uses its own model.

---

## Supported setup

Carbon's launch supports **one** setup, and a run on it is guaranteed:

| | Supported |
|---|---|
| Operating system | Ubuntu 22.04 or 24.04, x86-64 |
| Docker | Docker 29 (the installer may install it) |
| Memory | **32 GB of RAM** (a 32 GB machine reports about 31 GiB; the install stops below 28 GiB, unless you add `--allow-low-memory`, which may fail). Practice runs its worker with a 16 GiB limit and needs Docker to see at least 17 GiB, so a 16 GB machine (about 15.6 GiB) cannot run it |
| CPUs | at least 4 |
| Disk | about 150 GiB free |
| GPU | optional; any NVIDIA GPU with driver **580.65.06 or newer** |
| Validator GPU | Carbon rebuilds models for the open Challenges on an **NVIDIA RTX A6000**. Your own GPU does not change the grade |

**Minimum NVIDIA driver.** Carbon's GPU builds (the PyTorch and JAX runtimes) are built on CUDA 13.0, and NVIDIA's table of the driver each toolkit needs gives CUDA 13.0 on Linux x86-64 as 580.65.06 or newer (later CUDA 13.x runs on any 580 driver). Source: [NVIDIA CUDA Toolkit 13.0 release notes](https://docs.nvidia.com/cuda/archive/13.0.0/cuda-toolkit-release-notes/index.html). An older driver is not blocked; a GPU practice that cannot start on it says "driver too old" and practises on CPU.

**Where a practice runs.** A practice always runs on your own machine, never on a validator's. It runs under the practice worker's limits (memory 16 GiB; see Supported setup) and its time limit (shown for each Challenge in its kit document), so a recipe that rebuilds in under a minute on the validator's GPU can still hit them on a CPU-only machine, and then the practice ends `practice_candidate_failed` (nothing is scored, the attempt's reservation is used). That is the recipe meeting this machine's limit, not a problem with the recipe on the validator: make it lighter, or, for your own graph, practise with GPU compute (a catalog entry's practice always runs on the CPU). For timings close to the grade's, practise on a GPU like the validator's: an NVIDIA RTX 4090-class card. The official grade always rebuilds on the validator's GPU.

**Submitting and the signer.** A submit is queued, not finished. Keep your signer running until the result shows reconstructed; if you stop it first, the queued submit is lost (`signer_not_running`) and you submit again.

**CPU practice and the official grade.** The official grade always rebuilds your model on the validator's GPU. A practice that ran on CPU says so under its result ("You practised on CPU. The official grade rebuilds your model on the validator's GPU, and close to a physics check the result can differ."): close to a physics check, a CPU result can pass where the GPU rebuild fails, or the other way round. Where this machine has a usable GPU, the page recommends practising on it; choose GPU practice under Compute in Setup. This is a note only: it changes no grade and no gate.

**Any other setup gets a warning, not a block, except memory:** under 32 GB the install stops (see the memory row above). **For every other difference** the installer, and a note at the top of the Control Center, say: *this is not a supported setup yet; it may work. Use the supported setup for a guaranteed run*, and list what differs (system, Docker, memory, CPUs, disk, driver) and anything it could not check. Other Docker versions and other Linux distributions are planned after launch.

**A rented GPU pod (for example Lium).** Measured on three different pods (RTX 3090, RTX 5070 Ti, RTX 6000 Ada), which all behave the same way:
- A "PyTorch (CUDA + DinD)" pod runs Docker inside a container and cannot bind-mount anything under `/root` (even a plain `docker run -v /root/x:/input:ro` fails with a `runc` "change mount propagation" error); `/tmp`, `/mnt`, `/run` and `/dev/shm` work. Carbon stages each worker's input under its state directory, so install with the state directory off `/root`, for example `CARBON_STATE_DIR=/mnt/carbon ~/carbon/scripts/install_miner.sh --gpu ...`. Otherwise every practice ends "practice could not run" with a worker start failure.
- Such a pod shows Docker 27, so setup prints the "not a supported setup yet" warning. It is a warning, not a block: everything else works.
- A pod has no systemd, so there is no `--service`; the Control Center runs in the foreground of the install command.
- The GPU check is per Challenge: when setup is driven through the page's door, name the Challenge with the compute choice.
- A catalog practice still runs on the CPU on a GPU machine (see What runs on the GPU, in Set up): the GPU speeds up your own graph's practice, not the catalog entries.
- A 16 GB machine cannot run practice; Docker must see at least 17 GiB (see above).

---

## 1. Install

```bash
git clone https://github.com/carbonphysicsai/Carbon.git ~/carbon
~/carbon/scripts/install_miner.sh --pytorch --service
```

Add `--gpu` if the machine has an NVIDIA GPU. Any NVIDIA GPU works, whatever the model, driver string or count: a field the GPU does not report (a virtual GPU's capability, for one) is recorded as unknown and never refuses the machine; with several GPUs setup uses the first usable one, prints which, and `--device` picks another.

The installer checks your machine, sets up Carbon's environment, builds the images your practice runs use, and starts the **Control Center**, the web page where you run everything. It never asks for a key or password.

**How long it takes** (measured on a clean 16-vCPU, 30 GiB Ubuntu 24.04 machine): the installer about 4 minutes; then, after you save your settings in Setup, the model catalog installs itself in the background: **about 10 to 40 minutes on 8 or more CPUs (10.5 minutes measured on 8 vCPUs), about 2 hours on 4 CPUs; 8 or more are recommended, 4 stays the minimum** for all 241 entries (measured: 15 to 20 minutes on 16 cores, about 115 minutes on 4). Each Challenge's starting backbone (its kernel-ridge baseline, marked recommended in the picker) installs first, so a first practice can run within a few minutes of saving. You can open the page and finish Setup while it runs. **A practice on a backbone that is not installed yet is refused** (the page says "This backbone is not installed on this machine yet"): the Overview shows how far the install is, and the backbone picker marks an entry "not installed yet" once the page has measured. Pick an installed one or wait; nothing is lost.

**If your network drops during the install.** The steps that download (the locked environment, the released images, the image builds) are tried once more on their own if the network or the registry times out. If it is still down, the installer stops with: "Carbon install paused: your network dropped while downloading (step ...). Nothing is broken; run the same command again and it continues." Run the same command again; it picks up where it stopped. Any other failure is shown as it was.

**Run it as a normal user** (in the `docker` group), not as root: as root it prints a warning and may not work. The catalog installs the entry each Challenge starts on first, so a first practice can run a minute or two after you save your settings; the rest follows in the background.

**Updating.** Run `~/carbon/scripts/install_miner.sh --update --pytorch`, repeating the other options you installed with (e.g. `--gpu`). If the disk is short, it lists Carbon's own images from earlier installs that this install no longer uses, and asks before removing them; nothing else is touched. To say yes up front, add `--remove-old-images`. If the disk is still short, an update then offers the catalog images it has now, which it builds again over the new worker (that rebuild takes about as long as the first catalog install); it asks its own yes, and `--remove-catalog-images` says yes up front. If the disk is still short after that, the message says how many GiB more are needed and what frees them. Carbon removes only its own images, never Docker's build cache or another project's images; `docker system df` shows what Docker keeps, and what to clear there is your call. An update checks your setup's compute again, rewrites your runner profile, and says what changed. If it can't (for example, it rebuilt images your compute check named), it sets the check and your runner profile aside and says so in its **Next** lines: check Compute again on the page, or from your agent or `carbon-mcp` with `carbon_setup_recheck {confirm: true}`, then review.

**btcli version.** If you use `btcli` for registration, pin **bittensor-cli 9.23.2**: it is the version registration on subnet 567 was run with. In a fresh install, `btcli subnets show` and `btcli subnets metagraph` fail on the test network **and on mainnet**, on every release we tried (9.8.7 to 9.23.2), so this is btcli's own problem and not the test network's: 9.21.0 and newer stop with "storage function SubtensorModule.RootClaimType not found", and 9.20.1 and older stop with "int() argument ... not 'list'" and then wrongly say the subnet does not exist. Neither command is part of the register step.

### No wallet yet?

Skip this if you already have a Bittensor wallet with a hotkey. Practising only? Skip it too: you need a wallet only to freeze and submit.

Carbon has a small helper that makes a wallet on your own machine. It is its own program, separate from the Control Center, and Carbon never sees your keys, your recovery phrase or your passwords.

1. **Start the helper.** In a terminal on the machine you mine from:

   <!-- human-step: wallet helper -->
   ```bash
   ~/carbon/.venv/bin/carbon-miner-identity
   ```

   It prints a link that works on this computer only, such as `http://127.0.0.1:<port>/#t=...`. Open it in your browser on the same machine. (On a rented server, forward the port the same way as for the Control Center, below, then open the link on your own computer.) `--hotkey <name>` names the hotkey (it is `default` if you leave it out) and `--wallet-path <folder>` picks the wallets folder (the Bittensor default if you leave it out). Nothing is sent anywhere, and the helper closes itself after 30 minutes without use.
2. **On the helper's page, five steps.**
   1. Give the wallet a name. A name that already exists here is refused: the helper never overwrites a wallet.
   2. **Write down the 12-word recovery phrase on paper**, in order. It is shown once, with no copy button. It is the only way back to your funds if you lose the password or the computer. Do not photograph it or keep it in a file.
   3. Type back the three words the page asks for, to prove you wrote it down.
   4. Choose **two different passwords**, each at least 10 characters: a **money password** for your coldkey, which guards your funds, and a **mining password** for your hotkey, which unlocks the key that signs your submissions and cannot move your funds.
   5. Done. The page shows your **hotkey address** (public, safe to share) and your **coldkey address** (public), and the folder to back up.
3. **Where the passwords go.** Only into the helper's own page, in your own browser. They are never typed into the Control Center, never put in a file, an environment variable or a link, and never logged. Your hotkey has no recovery phrase of its own, so **back up the whole wallet folder** it names. The folder stays locked by your mining password.
4. **Close the helper's window.** Then copy your **hotkey address** into the Control Center's Setup. Carbon carries nothing across for you.
5. **Fund the coldkey, then register your hotkey on subnet 116 (mainnet) in your own wallet tool.** Joining is paid in TAO from the coldkey (on the test network, subnet 567, it is free test TAO; see **Join Carbon mining** in Setup, below). With `btcli` at the pinned version above:

   <!-- human-step: registration signing -->
   ```bash
   btcli subnets register --netuid 116 --wallet-name <your wallet> --hotkey <your hotkey> --network finney
   ```

   `btcli` asks for your money password in its own prompt. Carbon neither charges nor receives this payment.
6. **Start your signer** (the next section) with that wallet and hotkey. It asks for your mining password in its own terminal prompt.

## 2. Start your signer

Practising only? Skip this step: you need the signer only to freeze and submit.

Your signer signs your submissions with your hotkey. Keys stay in your wallet. In its own terminal:

<!-- human-step: signer start -->
```bash
~/carbon/.venv/bin/carbon-miner-signer --wallet <your wallet> --hotkey <your hotkey> --enable-gamma-spends finney
```

Leave it running. This is the mainnet form: Gamma spends work on mainnet only, so there is no testnet form. On the test network (subnet 567), pass `--enable-fee-burns testnet` instead; where a test Challenge requires an official submission burn, each paid submission burns 0.0125 test TAO. There the signer enforces a per-submission cap (`--max-single-fee-tao`, default `0.025` TAO, which is also the most it can be set to) and asks you to confirm each burn in its terminal unless you set a rolling 24-hour budget (`--max-daily-fee-tao <TAO>`) for unattended agent runs. Local burn state and unspent burn receipts are stored in `~/.carbon/fee-burns` (`python -m carbon.chain.fee_poster status` inspects them, and `python -m carbon.chain.fee_poster clear` resets an expired record after you verify on-chain).

> **Notice, 29 Dec 2026 (UTC): SN116 is Gamma only.** The 0.0125 TAO burn rail ended at block 9,829,320 (about 15:00 UTC, 10:00 AM EST, on 29 Dec 2026). Every submission now costs 2.25 Gamma. With an up-to-date checkout, `--rail tao` is refused (`tao_burn_rail_retired`) before anything is signed, and a hotkey with less than 2.25 Gamma is refused (`gamma_deposit_required`) before any payment, so no TAO is burned. **Update to the current public main before submitting (`git pull origin main`). An older checkout may fail to pay, because the challenges no longer accept a new TAO burn.** A TAO burn finalized at or before that block and not yet spent, and any retry credit you hold, still pay for a submission: leave the rail on its default `--rail auto` and your submit command uses them.

**How a submission is paid.** Each paid submission costs **2.25 Gamma**, paid from the Gamma deposit at your miner hotkey on subnet 116: the signer signs one `spend_gamma` from your hotkey. It costs no TAO and no transaction fee. The spend is read back from the finalized chain before the door accepts it. Your own withdrawal of a submission, and a duplicate submission, use up its fee. When a submission fails on Carbon's side, you get a retry credit for it, never also a free re-run.

Without `--max-daily-gamma <GAMMA>` the signer asks you to confirm each Gamma spend in its terminal; for unattended agent runs, `--max-daily-gamma` sets a rolling 24-hour Gamma budget instead. The default is `--rail auto`, which pays Gamma (or uses an unspent pre-cutoff burn or a retry credit you already hold); a forced `--rail gamma` stops with a plain refusal rather than paying any other way.

**Never both.** If a Gamma spend is still unconfirmed (sent, but not yet seen finalized), the submitter pays nothing new for that hotkey until the spend is settled or shown not to have landed, so you are never charged twice. Check it with `python -m carbon.chain.gamma_poster status`. Local Gamma spend records live in `~/.carbon/gamma-spends`; do not delete them, and do not run `python -m carbon.chain.gamma_poster clear` until you have checked the chain yourself.

**Getting Gamma.** The Gamma you spend is a deposit held at your miner hotkey on subnet 116. `scripts/topup_gamma.py` converts TAO (`--from-tao`), or Alpha you already stake (`--from-stake-alpha` with `--origin-hotkey`), into Gamma at that hotkey. It is a **dry run by default**: it prints exactly what it would send and sends nothing. Only `--execute` with your **coldkey** wallet (`--wallet`) sends, and it asks you to type the amount back first; your coldkey signs in your own terminal and the script never sees the key or its password. You must give `--hotkey-address` (your miner hotkey) and `--min-gamma-out` (the least Gamma you accept back; there is no default), so a bad price cannot spend more than you named. Top up a chunk of Gamma in one go, enough for many submissions (for example 22.5 Gamma covers 10), rather than 2.25 Gamma at a time: each submission then pays straight from your deposit with no coldkey step in between. If you set a daily spend cap on the deposit (`--daily-spend-cap-gamma`), set it to at least what you plan to spend in a day, and never below 2.25 Gamma, or the Gamma rail will not be used. Check what the conversion costs on the day before you run it; this page states no price.

```bash
python3 scripts/topup_gamma.py --hotkey-address <your hotkey address> --from-tao <TAO> --min-gamma-out <GAMMA>
```

**Check your Gamma deposit (read-only).** This reads the chain only: no wallet, no key, nothing is signed or sent. It prints the Gamma held at your miner hotkey (in Gamma), the deposit's daily spend cap if it has one, and how many 2.25 Gamma submissions it covers:

```bash
python3 scripts/show_gamma_deposit.py --hotkey-address <your hotkey address>
```

## 3. Open the Control Center

On the same machine, open **http://127.0.0.1:8788**.

**On a rented server?** Run this on your own computer, then open the same address in your browser:

```bash
ssh -N -L 8788:127.0.0.1:8788 <you>@<your server's address>
```

The installer's last line, in a terminal, is the page's link with your **session token** in it. Otherwise the page asks for the token the first time. It is kept in your state folder, and an update or restart keeps the same one. Show it with:

```bash
cat ~/.carbon/development-launchpad/session-token
```

## 4. Set up (on the page)

The **Setup** page walks you through six steps. Each one is checked before you go on.

**Just want to practise?** At the first step, choose **Practise without registering**. You skip the signer and the registration. Setup makes a **practice identity** for this machine: a key kept in a file only you can read, registered nowhere and never sent. Carbon uses it to sign your practice locally. Then set up who researches, your AI model and your compute as usual, save your settings, and practise on any Challenge. Nothing from your practice is sent to Carbon or to a validator: your agent's model calls go to your own provider, and practice runs on your own compute.

In practice-only mode, **Freeze**, **Submit**, **Commit** and **Check for result** say *registration required*. Graphite can research and practise: launch it in **Research** mode, or with its submission policy set to retain only (`retain_only_v1`), when it plans and practises and then stops, *registration required*, where it would pick its final candidate. The launch wizard ticks that retain-only choice for you when you practise without registering, and when you set a model-spend ceiling it starts Graphite's research share high enough that one model call fits (a smaller share would be refused *research share too small*); a share you type is never changed. To unlock freezing and submitting later, register your hotkey in your own wallet, then:
1. confirm it at Setup's first step (**Join Carbon mining**);
2. start your signer;
3. choose **Who researches** again, so Setup checks your signer;
4. **Review and launch** again.

The other steps you checked are kept. Your practice campaigns stay on the page and readable, but to freeze and submit, start a new campaign.

1. **Start your signer.** Your signer holds your mining key on this machine; Carbon never sees your key.
2. **Join Carbon mining.** It confirms your hotkey's registration from the chain. You sign any registration in your own wallet.
   - **Fund your wallet first.** Joining is paid in TAO from your money key (the coldkey), so put a little TAO there before you join. **On mainnet (subnet 116) joining costs real TAO. On the test network (subnet 567) it is test TAO: free, with no money value and no price, from the test network's faucet or from the Carbon team, never bought, and no dollar amount is shown.** Paste your money-key address (public) into the **Get some test TAO** box (**Put some TAO in your wallet** on a real-money network): it shows the address to copy and as a QR code, and **Check my balance** reads your balance and the current joining cost from the chain, in TAO, with the block it was read at. It says **Ready to join** when your balance covers the cost, before transaction fees; your wallet shows the exact cost again when you sign, and that figure is the one that counts. The page only reads: it never moves your funds, and it never asks for a key, password or phrase. **How do I get test TAO?** says where to ask for it. On a real-money network **How do I buy TAO?** lists the steps instead, with Coinbase and Kraken as plain links (examples only; Carbon has no link or share in either).
3. **Who researches.** Choose one of three:
   - **Graphite**, Carbon's research agent, running on your model key.
   - **Your own agent**, e.g. Claude Code or Codex, connected over MCP (see below). **No agent and no model key?** Choose this too, finish Setup, and pick **Manual** when you launch: you run each practice from the page and no model is called.
   - **Hermes**, Nous Research's open agent (see below).
4. **AI model.** Pick a provider and model, give the path to your key file, and agree to the small, quoted cost of a test call.
5. **Compute.** Where practice runs: this machine's CPU, this machine's GPU, or a GPU machine you rent yourself. With a GPU, **Test my GPU** runs each GPU framework (JAX and PyTorch) once on your GPU, about a minute each, on synthetic data it makes itself; it shows the exact commands first and runs only when you agree. You get a plain answer per framework (works, or doesn't, with what to fix, e.g. an NVIDIA driver too old for the worker). It writes no score. With several GPUs, setup asks you to choose one (`--device GPU-<uuid>`, from `nvidia-smi -L`); it never picks for you. `carbon_accelerator.py doctor --miner-lane` exits 0 when your own practice is ready, and shows `miner_lane_ready`: a grant or approval it lists as blocked is for owner-authorised runs and does not stop your own practice. Your agent can offer the same step: `carbon_setup_test_gpu`, with the consent `carbon_setup_status` lists under `test_gpu`. **What runs on the GPU.** Your own graph's practice (its build, its inference and the speed query) runs on your GPU. A catalog entry (the starting recipes Carbon serves) has no GPU build yet, so a catalog practice runs on its CPU build and says so in its result ("Ran on CPU: this catalog entry has no GPU build yet"); start from your own graph to use the GPU. On Motor and Cooling the served example is the JAX **bcat** entry: its GPU rebuild is repeatable (bit-identical across runs). The PyTorch **CNO1d** entries stay in the catalog, but on a GPU machine they rebuild on the CPU (their GPU build is not repeatable), and the result says so.
6. **Review and launch.** **Save my settings** saves your settings and loads them. Carbon's own grader is used for each Challenge where one is published. To use your own, open **Advanced: where a Challenge's grader runs** and give its **grading address** and **the grader's mining key address** (public, starts with 5…; never a key, password or seed phrase).

Once you save your settings through the page or your connected agent, the model catalog (the ready-made model types you can build from) installs itself in the background, and setup shows how far it has got. A Challenge can practise a catalog model as soon as that entry is installed. If it stops or could not start, setup offers a retry and its log says what the job recorded; you can also install it yourself:

Installed counts require intact pinned material, a receipt for the current
construction parent, and that exact child image in Docker. If an image was
removed, the entry reads missing again; retrying the catalog install rebuilds
it from the pinned material. An unreachable Docker engine cannot establish
readiness. Reading setup or catalog status never starts a build.

```bash
cd ~/carbon && .venv/bin/python -B -m scripts.dev.catalog_install --state-dir ~/.carbon/development-launchpad
```

## 5. Pick a Challenge and start a campaign

A **Challenge** is a physics task, e.g. motor magnetics, a chip cold plate or a ribbed bracket. Open **Challenges**, read one, and click **Use for a new campaign**. The launch step then asks who researches (**Manual** needs no agent and no model key), your compute and your limits.

Cooling 1.6 removes the temperature-rise
sign check against hotspot ratio and that sensitivity's fitted exponent; the
other checks and ordinary output accuracy still apply. Older versions keep
their original rules.

**Cooling: start with MeshGraphNet until `prior_krr` is restored.** The kernel-ridge baseline `prior_krr` is not available for Cooling at launch; practise Cooling on the MeshGraphNet backbone first.

With Graphite you set your limits up front: how many model calls, how many dollars, how much time. Graphite uses them to the end: near your money or time limit it shortens its last calls to fit what is left, and stops only when not even one short call fits (about 2 minutes, or a 512-token reply). The page then says which limit stopped it (money, model calls, practice runs or time) and what to raise next time. Graphite plans, builds models, practises them, and picks the best.

## 6. Practise, freeze, submit

**What the practice number is.** The number a practice shows (it may be labelled `score` in a result file) is a **practice total from 0 to 1, higher is better**: `0.5 * A + 0.5 * D`, the same formula as the exam (see *What the exam tests*), computed on public practice cases. On Motor 1.8 the exam's score is accuracy alone, so there the practice total is not the exam's score. On a version whose score is accuracy alone in separate parts, practice shows the accuracy and the checks, with no design value and no total. Beside it you see the error details: for each output, its error divided by its spread in the public TRAIN data, where 0 means the model matches the reference exactly and 1 means an error as large as that spread. A first example recipe can score low or show an error above 1; improve it. A practice total is never an exam score or grade: the exam is graded on hidden cases and shows nothing of them.

- **Practise.** Pick a tested model type under **Backbone** and, if you like, **Training steps** and **Learning rate** (leave them empty for its tested default); the whole recipe is under **Advanced: the recipe as JSON** if you want to edit it by hand. Each practice trains a model from your recipe and scores it on public practice cases: one graded total from 0 to 1, higher is better, with its error details beside it. A practice that breaks a physics rule is marked **not eligible**, however good its error. Practice applies the exam's published score-part minimums and names a part below its minimum; until a version's minimums are set it says "minimums not yet set". A practice result is never an exam grade. Practice costs no exam and has no limit on how often you run it. It runs on your own compute, and if an AI agent researches for you, its model calls are billed to your model key.
- **Your own model.** A tested backbone is a ready-made starting point and a baseline: run it first, then compare it with a graph recipe of your own (see *Build a neural operator*) on the same practice, one change at a time. The exam grades every model the same way, whatever it is built from; a practice number tells you which of your own recipes to freeze, never how the exam will grade.
- **Freeze.** When you have a good, eligible practice, freeze it. That fixes the exact recipe you'll send.
- **Submit.** The validator rebuilds your model from the recipe, then grades it on a hidden exam.
- Uploads run at about 4 KiB per second: a 1 MiB graph document takes about 4 minutes, so keep documents small or stage early.
- **Rebuild resources.** On the newer versions (Motor 1.3 to 1.5, Motor 1.8, Motor 1.9 and 1.10, Cooling 1.2 to 1.4, Cooling 1.6, Ribbed Bracket 1.4 to 1.5, Ribbed Bracket 1.7, Ribbed Bracket 2.0 to 2.1, AI chip cooling 1.0 to 1.1, Burst Thermal 2.3 to 2.5), your model is built and run with 4 CPUs, 16 GiB of memory, 4 GiB of scratch space and up to 2 GiB of output; earlier versions keep 2 CPUs and 4 GiB of memory. There is no limit on model size: only these resources and the time limit bind.
- **Build time limit.** On Motor 1.4 and 1.5, Motor 1.8, Motor 1.9 and 1.10, Cooling 1.4 and 1.6, Ribbed Bracket 1.5 and 1.7, Ribbed Bracket 2.0 and 2.1, AI chip cooling 1.0 and 1.1, and Burst Thermal 2.4 and 2.5, your model's build and its inference may each take up to 648 seconds (a little under 11 minutes); earlier versions keep 10 minutes each. The whole rebuild has 947 seconds (about 15 and a half minutes) in total, except on Motor 1.8 to 1.10, where it has 1,590 seconds (26 and a half minutes): their exam banks are larger, and the build and the inference are still limited to 648 seconds each. Each limit counts from your program's own start: the time Carbon's machine takes to set up your run is not counted against it.

Your **grade** runs from 0 to 1, and **higher is better**. Some versions are scored on accuracy alone, Motor 1.8 among them; such a version's *How you're tested* page says so. On a version scored 0.5 x A + 0.5 x D, half of the grade is accuracy and half is design value: how well the model supports real design decisions. You can make at most one graded submission per Challenge per round (one epoch, about 72 minutes; the page says round), up to a daily allowance per Challenge that depends on validator capacity (at least one a day). Resubmitting the same recipe returns its earlier grade; a failed build or an infrastructure failure doesn't use your allowance. A graded submission reads one of four ways: a new best, did not improve on your best, **not eligible** (it names the mandatory gate that failed), or **does not count**, which shows no total and says why: **not admitted** (an invalid result, an ineligible design decision, or a named score part below its required minimum) or **not graded** (an infrastructure problem or indeterminate evidence, which doesn't use your allowance). When a mandatory gate fails, the result reads *graded: not admitted: failed the mandatory gate(s) <names>*, with the names the Ladder itself reports; a leg below its minimum names the leg only. **Not admitted** covers a leg minimum, an invalid candidate and an ineligible decision, and **not graded** covers an infrastructure problem and indeterminate evidence: these reasons are a closed list.

## What the exam tests

The exam is not a surprise: you can read what it measures and what passes. What stays private is the hidden material it is graded on. The same text is served as structured fields by the describe tool (`published_exam`); each value below is Carbon's registered value for that version at the time of writing, and where a value is not registered yet this page says **not yet registered**. The four launch versions are Motor 1.5, Cooling 1.6, Ribbed Bracket 1.7 and Burst Thermal 2.5.

**The score** on those four versions is `TOTAL = 0.5 * A + 0.5 * D`. A version scored on accuracy alone has its own *How you're tested* page, and that page replaces the score lines here (Motor 1.8: `kits/motor/HOW_YOURE_TESTED.md`).

- **A** (accuracy and physics) is the mean of four legs, each tightened as 1 / (1 + 3 x) of its normalised error x: *A_acc* (accuracy), *A_robust* (the same accuracy on the worse of two groups of cases: nearer the main limit and further from it), *A_law* (how far your model's outputs break the measured physics laws, as an equivalent normalised output error) and *A_response* (how far your model's sensitivity to each input departs from the slope fitted on public TRAIN, in the same units). The final **A** is the mean of that value and *A_gen*, the same accuracy on a held-back slice of cases with its own scale, which the design search never sees.
- **D** (design value) is the mean of one value per design target, kept at or below *C*. For each target Carbon runs its fixed optimizer (CMA-ES): it asks your model for **60** designs' outputs per target, from a first step of 0.25 of the normalised design box, takes the best design your model predicts to be feasible, and looks that design's true outputs up; nothing is solved at grading time. The target's value is 0 if the pick is not feasible. Otherwise it is *q* times *h*: *q* (closeness) is how near the pick's objective is to the best known, measured from the median feasible design, so a typical design scores 0 and only near-optimal ones score well; *h* (honesty) is exp(-*e* / *s_h*) with *s_h* = 1, which falls as your model's own error *e* at the pick grows. *C* is how well your model predicts the decision margins of every candidate design, and it caps D. The same model and the same seed give an identical score. You can copy this search for practice; it never enters the grade.
- **Minimums.** Each score part has a minimum set from Carbon's baseline; a result below a minimum is *not eligible* (equal passes). Until a version's minimums are set, the page says so.
- **Gates come before the score.** A failed gate is never made up for by a good score. Physics laws marked *gated* below fail a model; laws marked *measured* count in *A_law* but are **not yet registered as gate margins**. A gate that fails is named; which design failed is not. A failed in-range accuracy gate also names each failing output and why (over the limit, or an invalid answer): the gate is checked per hidden in-range class and per output, and one invalid answer fails that class.
- **Two gates on every launch version.** The Challenge's physics gates must hold on every design your model answers in the exam, inside and outside the training range. And your model must answer each design in at most the ceiling per design for its version, measured on the validator's machine as the median time of single-design calls, each a separate call after one untimed warm-up call on a public design (the model's loading and compile are not timed); a slower model fails the gate and gets no score. Ceilings per design: Ribbed Bracket 2.0 and 2.1 2.08 s and Motor 1.9 and 1.10 3.3 s (1/500 of the reference solver time), AI chip cooling 1.0 and 1.1 3.3 s (a ceiling registered for those versions) (older versions: Burst Thermal 0.38 s, Cooling 2.84 s).
- **Practice and exam.** Practice uses the public bank; its totals are not exam totals.
- **King of the hill.** The best total wins. A challenger must beat the king by the registered margin, a tie keeps the king, and the first king needs a total above 0.05. On Ribbed Bracket 2.1, AI chip cooling 1.1 and Motor 1.10 the first king's total must be above 0.05 on the hidden confirmation cases too, and after that a challenger must beat the king's total by more than 0.0086. Each version registers its own margin; a version whose margin is not registered yet pauses takeovers until it is. On Motor 1.8 the margin is 0.0129 and takeovers are live. How a king is paid: see *How rewards work*.

### Ribbed Bracket 1.7

This version applies the owner's frequency-band correction: answers must have the correct seven-value width, finite values, non-negative compliance and strictly positive peak frequencies. The 80–600 Hz band no longer gates individual answers; a frequency overshoot is an accuracy error in A. Dynamic peaks must still be at least the static compliance and ordered by damping; design feasibility limits are unchanged. Versions through 1.6 keep their original band gate; historical grades retain their meaning.

Official submissions for this version go to https://ribbed-bracket-door.carbonphysics.ai. The installer update puts that address in your profile; you type nothing.

- **Hard gates:** `finite_native_summary`, `paired_repeat` (the graded run and the two fresh repeats are identical, per case), `complete_accepted_reference`, `verified_pick_feasible` (the model's pick is feasible by the references; otherwise D = 0), `physics_laws`, and the two gates above
- **Physics laws (gated):** `peak_not_below_static`: the peak dynamic compliance is at least the static compliance at every damping level; `peaks_ordered_by_damping`: the peak at zeta 0.005 is at least the peak at 0.01, which is at least the peak at 0.02
- **Physics laws (measured, not yet gate margins):** damping_scaling_005_010 (peak at 0.005 = 2 x peak at 0.01, the 1/zeta peak scaling); damping_scaling_010_020 (peak at 0.01 = 2 x peak at 0.02); frequency_independence_005_010 (peak frequency at 0.005 = at 0.01); frequency_independence_010_020 (peak frequency at 0.01 = at 0.02)
- **Sign laws:** static tip compliance rises with length and falls with width, thickness, rib height and rib thickness; peak frequency falls with length and rises with rib height
- **Design-value scales:** static margin 0.003 mm/N, dynamic margin 0.015 mm/N, resonance 10.0 Hz, objective D scale 0.01 mm/N
- **A_gen scales:** static_tip_mm_per_n 0.000126, worst_dynamic_mm_per_n 0.0122, cad_mass_kg 0.00255
- **Limits:** `mass_kg_max` = 0.45, `static_tip_mm_per_n_max` = 0.03, `dynamic_tip_mm_per_n_max` = 0.15
- **Input ranges:** length 180–260, width 60–100, thickness 4–8, rib_height 8–16, rib_thickness 3–5, relief_length 20–60
- **Registered measurement uncertainty U:** static_tip_mm_per_n = 6.7e-07, worst_dynamic_mm_per_n = 3.9e-05, mass = not yet registered

### Burst Thermal 2.5

Official submissions for this version go to https://burst-thermal-door.carbonphysics.ai. The installer update puts that address in your profile; you type nothing.

- **Hard gates:** `finite_peak`, `paired_repeat`, `reference_acceptance`, `verified_pick` (the model's pick is feasible by the references, peak top c max 95.0), `physics_laws`, and the two gates above
- **Physics laws (gated):** `peak_not_below_initial`: every predicted peak is at least the initial temperature (40.0 degC)
- **Physics laws (measured, not yet gate margins):** affine_in_power (the peak is affine in power at fixed on-time)
- **Sign laws:** the temperature rise over the initial rises with peak power and with on-time
- **Design-value scales:** value scale 100.0 J, margin scale 1.0 degC
- **A_gen scales:** peak_top_c 0.501, extra_energy_j 15.07
- **Limits:** `peak_top_c_max` = 95.0
- **Input ranges:** peak_w 70.0–100.0, on_time_s 4.0–6.0
- **Registered measurement uncertainty U:** peak_top_c = 0.012

### Motor 1.5

Motor 1.5 and Motor 1.8 are no longer graded, and Motor 1.13, the last Motor exam, is closed. The gates and laws below are Motor 1.5's, kept for reference.

- **Hard gates:** `native_motor_valid`, `complete_fixed_coverage`, `physics_laws`, `schema_finite` (the torque curve has 60 finite values), `motoring_mean_nonnegative` (mean(torque) is at least -(1e-3 x max|torque| + 1e-3 N.m)), `paired_repeat` (within 32 float32 ulp), and the two gates above
- **Physics laws (gated):** `mean_torque_positive`: the mean torque of the predicted curve is positive wherever the current density exceeds 1 A/mm^2
- **Physics laws (measured, not yet gate margins):** linear_in_current (mean torque scales with current density, K = 1.5); zero_current_torque (mean torque tends to 0 as current density tends to 0)
- **Sign laws:** mean torque rises with current density and falls with current angle
- **Design-value scales:** torque margin 0.1 N.m, ripple margin 0.01 ripple fraction, objective D scale 0.01 ripple fraction
- **A_gen scales:** mean_torque_nm 0.0743, ripple_fraction 0.0868
- **Limits:** `min_mean_torque_nm` = 4.0, `max_ripple_fraction` = 0.3
- **Input ranges:** magnet_mm 1.5–4.0, embrace 0.55–0.95, airgap_mm 0.3–1.0, slot_open_deg 1.0–6.0, tooth_mm 2.5–5.0, slot_bottom_mm 34.0–42.0, current_density_a_mm2 0.0–15.0, current_angle_deg 0.0–60.0
- **Registered measurement uncertainty U:** mean_torque_nm = 0.0052, ripple_fraction = 0.026

### Cooling 1.6

This version drops the temperature-rise sign check against hotspot ratio and that sensitivity's fitted exponent; the other checks apply.

Crowns are not open for this version: no crown rule is registered for it, so no crown changes hands.

- **Hard gates:** `native_cold_plate`, `complete_grid_common_mask`, `selected_design_verified_feasible` (the pick is feasible by the references at every condition: die peak c max 100.0, hydraulic power w max 0.25), `physics_laws`, `schema_finite` (peak, the 30-value profile and the pressure drop are finite), `face_above_inlet`, `peak_bounds_profile` (within 32 float32 ulp), `pressure_drop_positive`, `paired_repeat` (within 32 float32 ulp), and the two gates above
- **Physics laws (gated):** `peak_above_profile`, `profile_above_inlet`, `pressure_positive`
- **Physics laws (measured, not yet gate margins):** inlet_shift_temperatures (moving only the inlet by 5 degC moves the peak and every profile segment by the same amount); pressure_ignores_hotspot (mirroring only the hotspot inputs leaves the pressure drop unchanged)
- **Sign laws:** the temperature rise falls with flow and rises with heat load; the pressure drop rises with flow and falls with channel width and depth
- **Design-value scales:** die margin 1.0 degC, hydraulic margin 0.025 W, objective D scale 0.025 W
- **A_gen scales:** die_peak_c 0.414, hydraulic_w 0.00608
- **Limits:** `die_peak_c_max` = 100.0, `hydraulic_power_w_max` = 0.25
- **Input ranges:** channel_width_mm 0.2–0.5, fin_width_mm 0.2–0.5, channel_depth_mm 1.0–3.0, flow_lpm_per_kw 1.25–2.0, inlet_c 30.0–45.0, heat_load_w 500.0–1500.0, hotspot_ratio 1.0–3.0, hotspot_center_mm 3.0–27.0, hotspot_width_mm 1.5–3.5
- **Registered measurement uncertainty U:** die_peak_c = 0.037, hydraulic_w = 3 % of the value

### AI chip cooling 1.1

- **What the model answers:** `end_of_burst_c`, `peak_top_c` and `margin_to_95_c` (degC) for one chip design and burst schedule, from 50 named inputs. The public training set has 37 rows. `margin_to_95_c` is reported to you and is not scored.
- **Checks that refuse a grade (every answer, inside and outside the training range):** `physics_pool` (the answer is exactly the 3 outputs, all finite; the peak is not below the end-of-burst temperature, within 0.1 percent of the rise above the coolant inlet; neither temperature is below the coolant inlet `inlet_c`); `in_range_accuracy`; `row_independence`; and `speed` (3.3 s per design). A failed check is no score. There is no repeat-agreement check and no physics-law check on this version. Each limit is listed in `kits/ai-chip-cooling-template-1.1/EXAM_EXPLAINED.md`.
- **Number type: float64.** Every input and output of your graph must be float64, exactly; a graph with 32-bit inputs or outputs is refused (`interface_dtype`). Turn on JAX 64-bit mode (jax_enable_x64) before you build or export your own graph.
- **Batch size: at most 36.** At most 36 of the 37 rows train; a larger batch size is refused (`graph_route_batch_exceeds_train`). The starter trains on 36 rows with batch size 8.
- **Training options.** This version trains with trainer v5, which offers the same options as trainer v3. A recipe that names `backend`, `curriculum`, `pde_weight` or `physics_warmup_steps` is refused before the build with `graph_route_surface_unserved`: you are not charged and the submission slot is given back. An unknown key is refused with `graph_route_training_field_invalid`, and an undefined combination (for example `ema_decay` without `inference_weights` set to ema) with `graph_route_training_dependency_invalid`.
- **GPU builds: JAX only.** A bundle that asks for the PyTorch GPU runtime is refused (`backend_not_served`); a PyTorch CPU bundle builds on CPU.
- **Starter:** `kits/ai-chip-cooling-template-1.1` (the physics starter and its README); an example to beat, not a floor.

### AI chip cooling 1.0

- **What the model answers:** `end_of_burst_c`, `peak_top_c` and `margin_to_95_c` (degC) for one chip design and burst schedule, from 50 named inputs. The public training set has 37 rows.
- **Hard gates (every answer, inside and outside the training range):** `finite_outputs` (the answer is exactly the 3 outputs, all finite); `peak_not_below_end_of_burst` (the peak is at least the end-of-burst temperature); `die_not_below_coolant` (neither temperature is below the coolant inlet temperature `inlet_c`). A failed gate is no score. There is no repeat-agreement gate and no physics-law gate on this version; the shared gates (row independence, in-range accuracy and speed) apply as on every launch version.
- **Number type: float64.** Every input and output of your graph must be 64-bit floating point (float64), exactly; a graph with 32-bit inputs or outputs is refused (`interface_dtype`). Turn on JAX 64-bit mode (jax_enable_x64) before you build or export your own graph; a graph exported in JAX default float32 is refused. (Motor 1.9 is also float64; Ribbed Bracket 2.0 is float32.)
- **Batch size: at most 36.** Every launch version keeps some training rows back for the confidence values, so at most 36 of the 37 rows train; a batch size larger than the rows used for training is refused (`graph_route_batch_exceeds_train`). The starter trains on 36 of the 37 rows with batch size 8.
- **Training options.** This version trains with trainer v2. These trainer v3 options are not served: ema_decay, microbatches, polish_steps, h1_weight, h2_weight, spectral_weight, time_weighting, relative_loss, inference_weights, tail_averaging, weight_decay_mask (and backend, curriculum, hard_example_weight, important_region_weight, pde_weight, physics_warmup_steps). A recipe that names one is refused before the build with `graph_route_surface_unserved`: you are not charged and the submission slot is given back.
- **GPU builds: JAX only.** A bundle that asks for the PyTorch GPU runtime is refused (`backend_not_served`); a PyTorch CPU bundle builds on CPU. No catalog backbone is listed for this version.
- **Starter:** `kits/ai-chip-cooling-template-1.0` (the hybrid starter and its README); an example to beat, not a floor.

**Current kings** (Overview): for each Challenge whose grader you use, who holds it now (their mining key address and score on this exam version), and the **score to beat**. Where the grader serves the newer king document (`/v2`), the card shows the conservative bar: *score above this to be sure to take the crown*; the exact bar may be up to one Ladder step lower, because the shown king score is rounded down to the step and the bar adds one step and the margin on top of it (rounded up to three places). An older grader still shows the king's score plus the registered margin. With no king yet, you need to beat Carbon's baseline. Until the margin has been measured, the card says **Takeovers paused** and shows no score to beat. The card never shows anyone's recipe.

---

## How you're tested

Motor 1.8's own lines are in `kits/motor/HOW_YOURE_TESTED.md`: its score is accuracy alone. This is how a version graded by the new exam is tested; `describe` serves the same lines as `published_exam.how_you_are_tested`, and the Launchpad page shows them under the Challenge's **How you're tested**. Nothing hidden is listed here: not the targets, where the extended range ends, how far the limits move, or the optimizer's starting points.

**A version scored on accuracy alone** has its own page, and where that page differs from the lines below, that page is the rule for it. It has no design value, so what the lines below say about design value does not apply to it.

- **The grade.** Your grade is 0.5 x A + 0.5 x D, from 0 to 1, higher is better. A is accuracy and physics. D is design value.
- **Inverse design.** Design value is inverse design. Carbon's own fixed optimizer (CMA-ES) uses your model to search for designs that meet each hidden target's limits, within a fixed number of model queries, and picks one design from a set Carbon has already solved. A pick that does not meet the limits scores 0 for that target; otherwise it scores how close it is to the best known design, times how honest your model's prediction was at that pick. You cannot change the search. The query budget is not yet registered.
- **The search, to copy.** You may copy this search for your own practice; it never enters the grade. In each target, CMA-ES proposes points in the normalised design box and each proposal snaps to the nearest solved design not yet queried; your model predicts that design's outputs; designs are ranked first by whether they are predicted to meet the limits and then by the predicted objective. After the fixed number of queries the pick is the best predicted-feasible design among those queried, and its true outputs are looked up. A pick that is not feasible scores 0. Otherwise the target scores closeness times honesty, where closeness = (objective of the pick - median feasible objective) / (best known objective - median feasible objective), clipped to 0..1, and honesty = exp(-e / s), with e your model's uncertainty-normalised error at the pick. D is the mean over the targets, limited by C. The query budget, the step size and s are not yet registered.
- **Tighter and looser limits.** Some targets are tighter or looser versions of the base problem: the same design question with its limits moved. A model that only works for the base limits loses there. How far the limits move is not published.
- **Outside the training range.** Some exam questions lie just outside the range your training data covers. They count: accuracy there, inverse-design picks there, and the physics gates there. How far that range extends, and where its questions are, is not published.
- **Physics gates.** The physics gates that check a single answer run on every answer your model gives, inside and outside the range. Failing any gate means no score at all, however good the rest. You are told which gate failed, never which design. The in-range accuracy gate is checked per hidden in-range class and per output, and one invalid answer fails that class. When it fails, the grade names each failing output and why: over the limit, or an invalid answer. It never shows the error values, the class or the cases.
- **Speed.** Your model must answer each design in at most 1/500 of the time the reference solver needs for one design. The time is measured on the validator's machine as the median time of single-design calls, each a separate call. Carbon first makes one untimed warm-up call on a public design, so the model's loading and compile are not timed. Failing it is a failed gate (speed), and no score. Some versions have their own registered ceiling instead of the 1/500 rule: AI chip cooling 1.0 and 1.1, 3.3 s. The ceilings per design are: Ribbed Bracket 2.0 and 2.1 2.08 s, AI chip cooling 1.0 and 1.1 3.3 s, Motor 1.9 and 1.10 3.3 s (older versions: Burst Thermal 0.38 s, Cooling 2.84 s).
- **Repeat tolerance.** On Ribbed Bracket 2.0, AI chip cooling 1.0 and Motor 1.9 a repeated run must give each answer within 1e-6 of the larger of the two values (a graded 0 needs an exact 0). A difference beyond that fails the row check. Ribbed Bracket 2.1, AI chip cooling 1.1 and Motor 1.10 are graded in one pass, with no full repeat run. Then a fresh copy of your model re-answers a keyed sample of 48 designs, and each re-answer must match the graded answer within the row check's tolerance; on Motor 1.10 each torque value must also agree within 3.8147e-06 x max(1, |value|) N.m (32 float32 steps). Any mismatch fails the grade.

  | Challenge | Repeat tolerance |
  |---|---|
  | Motor | not yet published |
  | Cooling | not yet published |
  | Ribbed Bracket | not yet published |
  | Burst Thermal | not yet published |

- **Minimums.** Each score part also has a minimum, set from Carbon's own baseline on the exam. A part below its minimum makes the submission not eligible, and the part is named. Until a version's minimums are registered, the page says minimums are not yet set.
- **Practice.** Practice runs on the public bank and shows what it can of A, the gates and the minimums. It never touches the exam's hidden targets or its out-of-range questions, and a practice total is not an exam total.

**Motor 1.5: the values the owner has registered.** The search asks the model 60 times per target, from a first step of 0.25 of the normalised design box. Honesty is exp(-e / s) with s = 1, and e is the largest uncertainty-normalised error over the outputs at the pick. Each of the four accuracy parts of A is tightened as 1 / (1 + 3 x) of its normalised error x. A_gen is scored the same way on its own slice with a scale of 0.03 x the training spread of each output (mean_torque_nm 0.0743, ripple_fraction 0.0868), and the final A is the mean of A and A_gen. D is limited by C: it is the smaller of the two. Targets and seeds stay private.

Your agent can read these rules as data: `carbon_challenges_v1__scoring_rules` with the Challenge id and version returns the formula, the legs, the gate names, the minimums (or "not yet registered"), the speed gate's ceiling per design, and the lines above, from the same published block `describe` serves. It refuses a version that publishes no exam rules, with the next step.

## What your feedback tells you about a graded submission

When your submission is graded on a Carbon-JAX v3 challenge, the exam feedback reply (`exam_feedback`, reply `v15`) adds a `grade_detail` block for your own submission. It contains **names only, never numbers**.

| Field | When it is filled | What it says |
|---|---|---|
| `trust_failed` | Your grade failed the **self_trust** gate | Which of the published self-trust conditions failed (list below). |
| `weakest_stratum` | Your grade failed the **strata_floor** gate | The stratum (`hard`, `limit` or `transfer`) with the lowest score. |
| `strata_bands` | Every graded submission | For each stratum, a coarse band against zero and this challenge's public king total. |
| `weakest_outputs` | Every graded submission, when the exam has more than one scored output | The names of your weakest outputs, at most 2, taken from the exam's published output names. It never names every output. |

A field is `null` when it does not apply, or when Carbon cannot reproduce it exactly from your grade. It is never a guess.

**Self-trust conditions (`trust_failed`).**

- `sigma_invalid`: a predicted sigma is missing, not finite, or not positive. When this is listed, it is the only one listed.
- `overconfident_in_range` and `overconfident_out_of_range`: your errors are too large for the sigma you predicted.
- `underconfident_in_range` and `underconfident_out_of_range`: your errors are too small for the sigma you predicted.
- `sigma_too_wide_in_range` and `sigma_too_wide_out_of_range`: your predicted sigma is too wide against the output scale.

"In range" is the exam's in-range set; "out of range" is the scored set.

**Stratum bands (`strata_bands`).** Each stratum's mean score is placed in one band:

| Band | Meaning |
|---|---|
| `BELOW_ZERO` | below 0 |
| `ZERO_TO_HALF_KING` | from 0 up to half of the king's total |
| `HALF_KING_TO_KING` | from half of the king's total up to the king's total minus the margin |
| `NEAR_KING` | within the published margin of the king's total |
| `ABOVE_KING` | above the king's total plus the margin |
| `ABOVE_ZERO` | 0 or more, on a challenge that has no king yet (only the zero line applies) |

The king total and margin are the ones the public king page shows for this challenge, read when your submission was graded.

**What is never shown.** Any number from your grade: no stratum or output score, no statistic behind a condition, no threshold, count, class or case. Only names leave the validator.

**Using it.** The client in this release (public main `20aceb7b` and later) asks for reply `v15` where a challenge offers it. A challenge that has not been updated yet, or an older kit, keeps its current reply unchanged. `grade_detail` appears only for your own submissions.

## Writing a graph

A graph recipe is a JAX program. Carbon lowers it on your machine, checks every operation, rebuilds it on its own side and trains it itself; your Python never runs there. The launch versions (Motor 1.5, Motor 1.9, Cooling 1.6, Ribbed Bracket 1.7, Ribbed Bracket 2.0, Burst Thermal 2.5, AI chip cooling 1.0) take graphs on the open operation set (allowlist v8).

- **Operations.** Every pure, deterministic array operation JAX has is allowed: elementwise math (inverse trigonometric and hyperbolic functions, special functions, rounding), comparisons and bit operations, reductions and cumulative operations, sorting and `top_k`, pooling windows, gathers and scatters (`.at[].add` and the rest), FFTs, convolutions, dense linear algebra (`cholesky`, triangular solves, LU, QR, `eigh`, `eig`, `svd`, and through `jnp.linalg` also `solve`, `inv`, `det`), `scan` with a static length, `cond` and `switch`, `jax.checkpoint`, the matmul `precision` argument, and your own `custom_jvp` and `custom_vjp` rules, which Carbon carries and runs as you wrote them. Debug prints and sharding hints are dropped. Randomness comes only from Carbon's init key, in the init graph, and an init graph may build any structured table (identity, DFT, orthogonal bases).
- **Still refused**, with the operation named in the refusal: host callbacks (`pure_callback`, `io_callback`), `custom_call` and foreign-function calls, infeed and outfeed, collectives and device placement, hardware or unkeyed random numbers, and uninitialised memory. `while` loops are not served yet; use `scan` with a fixed length.
- **What Carbon does to your data.** It standardises each target column to zero mean and unit deviation from the selected TRAIN rows, trains in those units and decodes the outputs back. It does not standardise the inputs: normalise them inside your graph (the TRAIN box is in `describe`). Training runs in the interface's dtype (float32 on Ribbed Bracket and Burst Thermal, float64 on Motor and Cooling); your graph may compute in float64 inside, and Carbon turns 64-bit mode on when it holds a 64-bit value, with the outputs staying in the interface's dtype.
- **Your own loss.** A spec may define `loss(params, pred, target, *inputs)` returning one scalar over the whole training batch; Carbon trains with it in place of the menu loss (`mse`, `mae`, `huber` and the per-output weights are then unused). `pred` and `target` are in the units Carbon trains in (standardised), `inputs` are the batch's inputs, `params` are the model's parameters, so a loss can weigh cases against each other or regularise. It is a graph like the rest: every operation in it is checked, and the exam never uses it (the exam grades with the Challenge's own metric).
- **Constants and static values.** Your whole graph, counted together, must fit one 32 KiB budget, measured as its compressed (zlib level 9) size: the operations, their wiring, shapes, constants and every static value in your ops' parameters (slice and gather indices, padding, strides, shapes, permutations, a scan's length) all count. A regular architecture with repeated layers compresses far below its raw size; numbers carried in the graph, such as pasted tables or fitted constants, do not compress away. Build structure in the graph (`iota`, comparisons, one-hot products) rather than pasting tables.
- **The seed.** Your official grade builds your graph at seed 0. On Motor 1.8 the crown is decided on that official grade, with no averaging over seeds or rebuilds.

## Build a neural operator

A neural operator is a model that learns the mapping from a design's inputs to a whole output, such as a torque curve over rotor angle or a temperature profile, and does it in one pass. On Carbon it is a graph recipe (see *Writing a graph*): a JAX program that Carbon lowers, checks, rebuilds on its own side and trains itself. This section builds one step by step. It teaches the method; it does not say which model wins. The tested backbones are the baseline you compare it with, not a rival the exam prefers: every model is graded the same way.

**Before you start.** Run `describe` for your Challenge version (or read the page's **How you're tested**). Note the interface: how many inputs, how many outputs, the dtype, the TRAIN box, and which outputs are single numbers and which are curves or fields. A version's practice runs on public data and shows what it can of the gates and score-part minimums, so a practice that clears the gates and minimums it shows is the first thing to aim for, before any score.

### 1. Start from a fit, not from nothing

A model that has to learn everything from a few hundred examples is slow to train and easy to break. Give it a head start with a simple fit, then let the network learn only what the fit misses:

> prediction = fit(inputs) + residual(inputs)

- **The fit** can be a linear response surface (`inputs @ W + b`, with `W` and `b` trained with the rest of the graph), or a closed form you know from the physics. A formula is a legitimate starting point; it is part of your graph, so every operation in it is checked like the rest. Physics code and constants you fitted offline on your own solver data may sit in the graph, inside the 32 KiB constants budget (see *Writing a graph*). Numbers you fitted offline may also be the STARTING VALUES of parameters Carbon trains: on a version whose graph allowlist is `level4-allowlist-v8` (Motor 1.8), your init graph may return a constant table as a trained parameter's start, inside the same 32 KiB budget, and Carbon's training continues from it. The recipe's `initial_state` field stays empty: starting values travel only in the init graph. Fixed constants (never trained) and constant starting values (trained on from there) both count toward the budget.
- **The residual** is the neural operator. For a few scalar outputs a one-hidden-layer network is enough. For a curve or a field (many outputs along an axis such as angle or position), use a spectral block: lift the inputs to a few channels along the output axis, take `jnp.fft.rfft` along that axis, multiply the lowest few modes by trainable complex weights (build them with `jax.lax.complex` from two real weight arrays), go back with `jnp.fft.irfft`, add a pointwise mix of the channels, pass through `tanh`, and project to one channel. This is the Fourier-neural-operator pattern. Keep the number of modes small (8 is a sensible start).
- **A DeepONet-style variant** replaces the spectral block with two small networks: one reads the inputs (the branch), one reads the position along the output axis (the trunk), and the prediction at each position is their dot product. Build the position table inside the graph with `iota` rather than pasting numbers.

### 2. Normalise inside the graph

Carbon standardises your **targets**, never your inputs. A raw input in millimetres or degrees next to one in the hundreds makes training diverge: subtract the TRAIN mean and divide by the TRAIN spread yourself, inside the graph, using the TRAIN box from `describe`. The constants count against the 32 KiB budget (see *Writing a graph*), which a mean and a spread per input easily fit.

### 3. Keep predictions physical

The physics gates run on every answer. Two traps show up often:

- **Outputs that must be positive.** An unbounded linear term can go negative away from the training points, and a gate for a non-negative or positive output then fails the whole submission. For strictly positive outputs, work in log space: fit `log(output)` against `log(inputs)` and return `exp(...)`, so the prediction is positive for any weights.
- **A quadratic term on raw inputs** can make training diverge. Put a nonlinear term after the standardisation, or let the residual carry the curvature.

Practice tells you which gate failed and never which design, so read the failing gate's name and fix the cause in the graph. On the exam, a failed in-range accuracy gate also names each failing output and why: over the limit means the output's error is too large on some hidden in-range class; an invalid answer means your model gave an invalid answer (for example a non-finite or malformed value) on a hidden in-range class, and one invalid answer fails that class for every output it holds.

### 4. Train, practise, read the result

Training steps and learning rate are recipe settings; leave them at the tested default first. Run a practice (`carbon_practice`, or **Practise** on the page) and read the practice total, the error details beside it, and the gates and minimums. Compare four things on your own recipe, one change at a time: the tested backbone (the baseline), the fit alone, the fit plus a plain MLP residual, and the fit plus your operator residual. Keep a short note of each practice (what changed, the total, the gates) so you can see which change helped. If the operator does not beat the simpler two on public practice, it is unlikely to beat them in range on the exam; the reverse is not guaranteed either, because a practice win is not an exam win.

- **Time.** Practice runs on your own compute and has a time budget; a graph too slow to finish in it can never be frozen. The exam rebuild has its own limits (see *Practise, freeze, submit*: build time and inference time each up to 648 seconds on the newer versions, 947 seconds in total), and the speed gate bounds the answer time per design. A large spectral block with many channels costs time in all three.
- **Loops.** Use `scan` with a fixed length for anything iterative. `while` loops are not served yet.
- **Seed.** Your grade builds your graph at seed 0. On Motor 1.8 the crown is decided on that official grade, with no averaging over seeds or rebuilds.

### 5. Freeze and submit

When a practice is eligible and clears the minimums, freeze it and submit. The validator rebuilds your graph from the recipe and grades it on the hidden exam; the practice total is never the exam grade.

**What practice cannot tell you.** Practice never touches the exam's hidden targets or its out-of-range questions. A model that fits the public cases closely can still fail outside the training range or at tighter and looser limits. Test your graph on inputs near the edge of the TRAIN box, and prefer a graph whose fit extrapolates sensibly over one that only memorises.

## Bring your own agent

Any agent that speaks MCP can drive Carbon with the same tools the page uses: launch, practise, freeze, submit and check your result. The page shows everything your agent does, live, and you can message it from the campaign's Conversation box.

**Claude Code** (needs the `claude` command line tool; if you do not have it, install it first, or use your agent's own MCP configuration with the same command and `--configuration` file as shown below):

```bash
claude mcp add carbon --scope user -- ~/carbon/.venv/bin/carbon-mcp --configuration ~/.carbon/development-launchpad/environment/runner-profile.json
```

Then ask it, for example: *"Launch a Carbon campaign on chip-cold-plate 1.6 with agent none, run two practices, freeze the better eligible one, submit it, and check the result."*

Your agent can set up practice-only too: `carbon_setup_status` lists `practice_choice` (the call is `carbon_setup_practice` with `{"confirm": true}`). An agent should offer it and take it only when you choose it.

**Hermes:** choose **Hermes** in Setup step 3. Setup writes a ready Hermes profile called `carbon`. Then run:

```bash
hermes -p carbon chat
```

Hermes asks you before each action that changes something (launch, practise, freeze, submit). To let it run unattended, set `trust: full` for the `carbon` server in `~/.hermes/profiles/carbon/config.yaml`, then run `hermes gateway stop` once.

**A first practice, as an agent does it over MCP.** The tools are the page's own operations:

1. `carbon_setup_status` until Setup is complete, then `carbon_launch` with `{"challenge": ..., "challenge_version": ..., "agent": "none"}`. It returns the campaign id. Then `carbon_observe` until its `state` is READY: a `carbon_practice` sent before that returns `campaign_not_prepared` ("The campaign is still being prepared"); observe again and retry.
2. `carbon_practice` with `{"campaign": <id>, "strategy": <a recipe object>, "hypothesis": "what this trial tests"}`. `mode: "smoke"` is the short trial where the Challenge offers one. The recipe is the Challenge's ready recipe, with `source.catalog_id` naming the backbone. **The backbone must be installed on this machine**: the catalog installs itself in the background after you save your settings (20 minutes to 2 hours by machine, for all of it); the Control Center's Overview shows how far it is, and the page marks entries not installed yet. Start on the entry the Control Center's picker recommends once it shows as installed.
3. `carbon_observe` with the campaign id and read `state`, the practice results and `refusals`. **A practice that is refused still returns a normal campaign state**: check `refusals` for a `correction_code` before you assume it started. `catalog_entry_not_installed` means that backbone is not installed yet: pick an installed one or wait.
4. `carbon_freeze_candidate` for the practice you want to keep, then `carbon_submit`, then `carbon_observe` for the result.


---

## When something goes wrong

| You see | Do this |
|---|---|
| The page asks for your token | Show it with the `cat` command in step 3; an update keeps the same token. |
| Setup says **your compute check no longer matches this install** | Do the step it names next (check Compute again, or run the installer's update). |
| After an update, Setup says **an update set your compute check aside** | Check Compute again. An update re-checks your compute; this is shown when that could not finish. |
| `carbon-mcp` says **your runner profile cannot be used here** | It is serving setup instead, so your agent can fix it: call `carbon_setup_status`, then `carbon_setup_recheck {confirm: true}` (re-checks compute and writes your profile again). Once the profile is written, `carbon_launch` appears. |
| Submit says your receiver **could not be reached, or did not answer** | Start your tunnel if the receiver is on this machine, or wait, then submit again. If it did get your submission, you get that result back; it is never graded twice. |
| A submission says **rebuilt, not graded yet** | Click **Check for result** on the page (an agent runs `check_result`): that reads the latest grade from the validator; the campaign view shows the one last read. A grade from another of your submissions is shown apart and is not this one's. |
| A campaign says **Interrupted** | Click **Resume**. Your work is kept. |
| A practice says it **needs more time than the campaign has left** (time limit reached) | It is your own time limit, not a failure: each practice reserves its whole build-and-run allowance before it starts. Launch a new campaign with a larger time limit (`budget.elapsed_seconds`, or leave it out), or leave more of the time for practice (a long planning stage uses it up). |
| Setup or a practice says your GPU machine's **NVIDIA driver is older** than a GPU worker's CUDA runtime | Update the driver on your GPU machine (`nvidia-smi` shows the newest CUDA it runs), then check Compute again. Until then that backend practises on CPU; the other backend's GPU worker may still run. |
| A practice ends **practice_could_not_run** (no result, nothing counts against you) | An infrastructure problem (not your recipe): a host check, the build, or a step after it stopped. Check Setup (`carbon_setup_status`) and that Docker and the worker images are present, then practise again. **If it fails the same way twice, report it:** the cause may be a Carbon error that Setup and Docker cannot fix, and it is written only in the operation folder's `failure-<stage>.json`, which names the stage (and, for a known cause, a closed reason such as `REQUIRED_LOCAL_IMAGE_ABSENT`). |
| A practice ends **practice_host_too_small** (it names the memory and CPUs Docker sees and the worker needs) | This machine is too small for the practice worker: Docker must see at least 17 GiB of memory and 4 CPUs (a 16 GB machine shows about 15.6 GiB). Nothing ran and nothing counts against you. Use the [supported setup](#supported-setup) (32 GB of RAM), or practise on a bigger machine. `docker info` shows what Docker sees (MemTotal, NCPU). |
| A practice says it **could not run on this machine** (a catalog entry with no CPU build here, whose GPU build did not run) | Fix the reason it names: update an NVIDIA driver that is too old for the worker, or pull the pinned uv image GPU builds prepare with (the command is in the message; the installer pulls it with `--gpu`). Or choose a catalog entry that has a CPU build. Nothing was scored. |
| A practice says **not eligible** | It broke a physics rule; the card says which one. Try another recipe. |
| Freeze, submit, commit or check for result says **registration required** | You set up to practise without registering. Register, then follow the four steps under **Just want to practise?**. |
| A campaign says **practised without registering** and takes no new work | It was made with your practice identity before you registered. It stays readable; start a new campaign to practise, freeze and submit. |
| Setup or a campaign says your **practice identity** is missing, damaged or not readable by you alone | Run `chmod 600` on it if it is only readable by others, otherwise choose **Practise without registering** again at Setup's first step, then **Review and launch**. |
| Submit says the validator doesn't serve this Challenge | No validator grades that Challenge yet. Practise it now; submit when one appears. |

### Every code, in one table

The words in the middle column are the ones the Launchpad and the command line show, copied from the same source, so the table cannot drift from them.

<!-- error-table:start (generated: python -m scripts.dev.miner_launchpad.error_table --write docs/MINING.md) -->

#### Refusals, rules and grade states

| You see | What it means and what to do | Whose side | Charged? |
|---|---|---|---|
| `TRANSPORT_STALE` | The validator turned this request away before admitting it, even after Carbon sent it again a few times. This is on the validator's side, not your machine's clock. Submit again shortly; the request is rebuilt and signed afresh, and the frozen candidate is kept. | Ours | No: turned away before it was admitted |
| `intake_busy` | The validator is busy and turned your submit away before reading it, even after several tries. Nothing was sent, charged or graded, and the frozen candidate is kept. Wait a minute and submit again. | Ours | No: nothing was sent, charged or graded |
| `door_updating` | Carbon is upgrading the validator; please retry shortly. Nothing was built or graded for this request and nothing was charged. The Launchpad's Your place in line card shows when the validator is back. Your frozen candidate is kept. | Ours | No: nothing was charged |
| `capacity` | The validator intake is busy. Submit again in a few minutes; the frozen candidate is kept. | Ours | Not stated |
| `TRANSPORT_CAPACITY` | The validator's receipt journal is full; that is on its side. Submit again later; the frozen candidate is kept. | Ours | Not stated |
| `TRANSPORT_STORE` | The validator could not record the request; that is on its side. Nothing was admitted or charged. Submit again; the frozen candidate is kept. | Ours | No: turned away before it was admitted |
| `TRANSPORT_CONFLICT` | The validator already has a request with this id from your hotkey, and this one differs from it, so it was not taken. Nothing was admitted or charged. Start a new submit; your earlier one stands. | Not stated | No: turned away before it was admitted |
| `allowance_group_unmapped` | This is not a mistake on your side. The validator cannot yet place your coldkey in its list for graded exams, so it cannot grade this submission yet. No graded-exam slot was used for it. Try again later; if it keeps happening, send us the UTC time and the last 4 characters of your hotkey. Your frozen candidate is kept. | Ours | No graded-exam slot was used |
| `allowance_group_unresolved` | This is not a mistake on your side. The validator cannot yet match your hotkey to its coldkey, so it cannot take or grade this submission yet. No graded-exam slot was used for it. Try again later; if it keeps happening, send us the UTC time and the last 4 characters of your hotkey. Your frozen candidate is kept. | Ours | No graded-exam slot was used |
| `snapshot_unavailable` | The validator cannot read the chain right now; that is on its side. Submit again in a few minutes; the frozen candidate is kept. | Ours | Not stated |
| `direct_provider_registration_unavailable` | The validator could not confirm your hotkey's registration on this subnet from a fresh chain read. Check that your hotkey is registered (carbon_onboarding_status), then submit again in a few minutes. If it keeps happening, send us the UTC time and the last 4 characters of your hotkey. Your frozen candidate is kept. | Either: your registration or the validator's chain read | Not stated |
| `terms_facts_invalid` | The validator named its submission terms in a form this client cannot read, so nothing was sent, graded or charged. This is on Carbon's side. Update Carbon and try again; if it persists, send us the UTC time and the last 4 characters of your hotkey. Your frozen candidate is kept. | Ours | No: nothing was sent, graded or charged |
| `terms_unavailable` | The validator cannot take submissions under its terms just now. This is on Carbon's side: nothing was admitted, graded or charged, and it does not count against you. Try again later. Your frozen candidate is kept. | Ours | No: nothing was admitted, graded or charged |
| `terms_text_digest_mismatch` | The submission terms the validator served do not match the version it named, so they were not shown or accepted. This is on Carbon's side; nothing was sent, graded or charged. Send us the UTC time and the last 4 characters of your hotkey. Your frozen candidate is kept. | Ours | No: nothing was sent, graded or charged |
| `terms_text_oversized` | The submission terms the validator served are larger than this client reads, so they were not shown or accepted. This is on Carbon's side; nothing was sent, graded or charged. Send us the UTC time and the last 4 characters of your hotkey. Your frozen candidate is kept. | Ours | No: nothing was sent, graded or charged |
| `direct_task_cancelled` | The validator stopped before it ran this submission and cancelled it, twice. This is on our side, not a result about your candidate, and nothing was graded or charged. Your frozen candidate is kept. Check for the result later; if it still shows cancelled, send us the UTC time and the last 4 characters of your hotkey. | Ours | No: nothing was graded or charged |
| `version_closed` | This submission was still queued when its version of the Challenge closed, so it was closed, not graded, and nothing was charged. This is not a result about your model. | Ours | No: nothing was charged |
| `official_version_without_pool` | The validator knows this version, but its graded exam is not set up yet, so it could not grade this submission. This is on Carbon's side and is not a result about your model. Submit again once the version is announced as open. Your frozen candidate is kept. | Ours | Not stated |
| `regrade_case_bank_contract_changed` | The validator's grading material for this version does not match the form the version declares, so the grade could not run. This is on Carbon's side and is not a result about your model. If it persists, send us the UTC time and the last 4 characters of your hotkey. Your frozen candidate is kept. | Ours | Not stated |
| `FAILED_INFRA` | Grade state: The validator's side failed: it is not your result, and a counted slot is given back. | Ours | No: a counted slot is given back |
| `NOT_GRADED` | Grade state: Not graded: the slot was given back and nothing was charged. | Not stated | No: the slot was given back and nothing was charged |
| `hotkey_submission_waiting` | One waiting submission per hotkey on this Challenge: this hotkey already has a submission queued, building or waiting for its grade on this validator. Nothing was built or graded for this submission and it used none of your allowance. Submit again once that submission has its result, or withdraw it while it is still queued, if this validator offers withdrawal (withdraw command). To submit a different model now, use Withdraw (while queued) on the waiting one in the Launchpad first. Your frozen candidate is kept. | A rule, not a failure | No: it used none of your allowance |
| `coldkey_submission_waiting` | One waiting submission per coldkey on this Challenge: a submission from a hotkey of this coldkey is already queued, building or waiting for its grade on this validator. Nothing was built or graded for this submission and it used none of your allowance. Submit again once that submission has its result. Another hotkey under your coldkey may be the one waiting; a submission still queued can be withdrawn from the Launchpad that made it (Withdraw (while queued)). The live SN116 challenges do not count waiting submissions per coldkey: they allow one waiting submission per hotkey (hotkey_submission_waiting), but your daily graded tries are still shared by all hotkeys under one coldkey. Your frozen candidate is kept. | A rule, not a failure | No: it used none of your allowance |
| `epoch_limit_reached` | One graded exam per Challenge per round, and your graded exam for this round is already used or in progress. Nothing was built or graded for this submission and it used none of your allowance. Your frozen candidate is kept: submit it again when the next round opens (a round is 360 blocks, about 72 minutes; the receiver's answer names the block and the time). | A rule, not a failure | No: it used none of your allowance |
| `exam_daily_allowance_reached` | You have used your graded exams for the day on this Challenge. Nothing was built or graded for this submission and it used none of your allowance. Your frozen candidate is kept: a slot frees as earlier graded exams age past one day, so submit it again in a later round. | A rule, not a failure | No: it used none of your allowance |
| `same_recipe_already_submitted` | You already submitted this exact recipe and it was graded on the current exam set, so it was not graded again and this final exam is still unused. Its result is the one shown where you first submitted it (Check for result reads it again). Your frozen candidate is kept. To use this exam, submit a different recipe (a new campaign, since this one keeps its frozen candidate), or wait for a new exam set: then this same recipe is graded again. | A rule, not a failure | No: this final exam is still unused |
| `terms_not_accepted` | This version of the Challenge needs you to accept the Carbon submission terms before you submit. Read them and accept them in the Launchpad (Submission terms), or run: python -m carbon.development_session.submission_terms --door <the validator's URL>. Nothing was sent, graded or charged. Your frozen candidate is kept. | A rule, not a failure | No: nothing was sent, graded or charged |
| `terms_mismatch` | The validator's submission terms changed since you accepted them. Read and accept the current version in the Launchpad (Submission terms), or run: python -m carbon.development_session.submission_terms --door <the validator's URL>, then submit again. Nothing was graded or charged. Your frozen candidate is kept. | A rule, not a failure | No: nothing was graded or charged |
| `ROUND_LIMIT_REACHED` | Grade state: Not graded: your key's graded exams for this round or this day were already used. | A rule, not a failure | Not graded |
| `SUPERSEDED_BY_OWN_LATER_SUBMIT` | Grade state: Not graded: your own later submission took this round's graded slot. | Yours (your own later submission) | Not graded |
| `TRANSPORT_RATE` | Too many requests reached the validator from your hotkey at once. Wait a moment, then submit again; the frozen candidate is kept. | Yours (too many requests at once) | Not stated |
| `rate` | The validator intake is limiting requests from your address. Wait a minute, then submit again; the frozen candidate is kept. | Yours (too many requests) | Not stated |
| `fitted_info_over_budget` | Your graph is over the 32 KiB size limit. It is counted as the compressed (zlib level 9) size of the whole graph, in bytes, not tokens or characters: the operations, wiring, shapes, constants and every static value in your ops' parameters all count. Nothing was graded. Your frozen candidate is kept; the kit's rules for your graph say what counts, and a graph with repeated layers compresses far below pasted numbers. | Yours | Nothing was graded |
| `candidate_build_refused` | Carbon's build refused your graph because of something in it (not a feature Carbon is missing): for example a malformed graph, a limit the kit names, or a policy rule. One thing to check first is the 32 KiB size limit: the compressed (zlib level 9) size of the whole graph, in bytes, not tokens. Nothing was graded. Your frozen candidate is kept. | Yours | Nothing was graded |
| `construction_recipe_trust_required` | This version requires one confidence value for each scored output, and this recipe does not declare them (its output binds the version's base interface, not its trust interface), so it was refused before anything was built or graded. Make your model give the confidence outputs and bind the recipe's output to the trust interface the version describes, then submit again. Your frozen candidate is kept. | Yours | Nothing was graded |
| `RECONSTRUCTION_FAILED` | Grade state: Your recipe's own run failed before it could be graded: nothing was graded. | Yours | Nothing was graded |
| `CANDIDATE_FAILED` | Grade state: Counted as your try: your model's own run failed while it was being graded. | Yours | Yes: counted as your try |
| `terms_text_unavailable` | The validator's submission terms could not be read just now, so nothing was accepted, sent, graded or charged. Try again shortly. Your frozen candidate is kept. | Not stated | No: nothing was accepted, sent, graded or charged |
| `construction_contract_not_registered` | This Carbon does not register this Challenge version's recipe contract, so nothing was sent. The frozen candidate is kept. Update Carbon (scripts/install_miner.sh --update), then start a campaign on the version offered. | Not stated | Nothing was sent |
| `construction_contract_binding_mismatch` | The recipe's Challenge binding differs from the contract this Carbon registers for that version, so nothing was sent. The frozen candidate is kept. Update Carbon, then start a campaign on the version offered. | Not stated | Nothing was sent |
| `construction_contract_not_served` | The intake serves this Challenge but not this campaign's construction contract, so nothing was signed or sent; the frozen candidate is kept. The intake may run another Carbon version: check it, or use an intake that serves this version, then submit again. | Not stated | Nothing was sent |
| `construction_intake_challenge_mismatch` | The intake this campaign submits to serves another Challenge: each validator intake serves exactly one Challenge version, so nothing was signed or sent, and the frozen candidate is kept. Read your setup (carbon_setup_status, which changes nothing): it shows which Challenge each intake serves. If none serves this Challenge and version, no receiver serves it for you yet: practise it now, and add one when it is published (setup review, which rewrites the profile), then submit again. | Not stated | Nothing was sent |
| `construction_intake_chain_mismatch` | The intake this campaign submits to serves another chain or subnet, so nothing was signed or sent; the frozen candidate is kept. Check the intake address under Set up your environment, then submit again. | Not stated | Nothing was sent |
| `intake_receiver_mismatch` | The validator intake reports another receiver hotkey than the one your profile pins for this Challenge, so nothing was signed or sent; the frozen candidate is kept. Read your setup (carbon_setup_status, which changes nothing) to see the intake address and the receiver hotkey your profile pins; to change either, the miner reviews setup again, which rewrites the profile. Then submit again. | Not stated | Nothing was sent |
| `construction_intake_unavailable` | Your construction receiver is configured but could not be reached, or did not answer. The frozen candidate is kept. If the receiver did get your submission, submitting again returns that submission's result; it is never graded twice. For a receiver on this machine's loopback (a tunnel), start the tunnel; otherwise the receiver may be down, so ask its operator or wait. Then submit again. | Either: your connection or the validator | Not stated; if it got your submission, submitting again returns that result and it is never graded twice |
| `construction_request_deadline` | Your construction receiver did not answer before the submit's deadline. The frozen candidate is kept. If the receiver did get your submission, submitting again returns that submission's result; it is never graded twice. Submit again later. | Either: your connection or the validator | Not stated; if it got your submission, submitting again returns that result and it is never graded twice |

#### Build and grade failures

| You see | What happened | Whose side | Your daily spot | What happens next | What to do |
|---|---|---|---|---|---|
| `WORKER_WALL_LIMIT_REACHED` | Your recipe's run ran into the time limit. | Yours (your recipe) | Used: it counts against your daily limit. | Carbon does not rebuild it. | Reduce the work so it fits the public time limit (the Challenge's How you're tested page). |
| `WORKER_MEMORY_LIMIT_REACHED` | Your recipe's run reached the memory limit. | Yours (your recipe) | Used: it counts against your daily limit. | Carbon does not rebuild it. | Reduce memory use so it fits the public memory limit (the Challenge's How you're tested page). |
| `carbon_box_link_lost` | Carbon lost its connection to the build machine during your build. | Ours (Carbon's) | Returned: it uses none of your daily limit. | Rebuilt once automatically on a Carbon machine that is not busy, unless you submit again first. | Nothing to do: Carbon rebuilds it once. This attempt used none of your daily allowance. |
| `carbon_box_unavailable` | No Carbon build machine was available to run your build. | Ours (Carbon's) | Returned: it uses none of your daily limit. | Rebuilt once automatically on a Carbon machine that is not busy, unless you submit again first. | Nothing to do: Carbon rebuilds it once. This attempt used none of your daily allowance. |
| `carbon_build_wall_busy_host` | Your build reached its time limit because Carbon's build machine was busy with other builds. | Ours (Carbon's) | Returned: it uses none of your daily limit. | Rebuilt once automatically on a Carbon machine that is not busy, unless you submit again first. | Nothing to do: Carbon rebuilds it once. This attempt used none of your daily allowance. |
| `carbon_build_wall_credited` | Your build reached its time limit on Carbon's GPU build machine while the machine was not busy. For this exam a build stopped at its time limit is never counted against you. | Ours (Carbon's) | Returned: it uses none of your daily limit. | Not rebuilt automatically: a rebuild would most likely run out of time the same way. | Nothing was charged and this used none of your daily allowance. Make the build train faster (fewer steps or a smaller graph) so it fits the time limit. |
| `carbon_cleanup_uncertain` | Carbon could not confirm the cleanup after your build. | Ours (Carbon's) | Returned: it uses none of your daily limit. | Rebuilt once automatically on a Carbon machine that is not busy, unless you submit again first. | Nothing to do: Carbon rebuilds it once. This attempt used none of your daily allowance. |
| `carbon_construction_deadline` | Your build and inference ran out of their combined time on a busy Carbon machine. | Ours (Carbon's) | Returned: it uses none of your daily limit. | Rebuilt once automatically on a Carbon machine that is not busy, unless you submit again first. | Nothing to do: Carbon rebuilds it once. This attempt used none of your daily allowance. |
| `carbon_cpu_worker_wall` | Your model's check inference reached its time limit on Carbon's CPU worker, which is too slow for it. | Ours (Carbon's) | Returned: it uses none of your daily limit. | Rebuilt once automatically on a Carbon machine that is not busy, unless you submit again first. | Nothing to do: Carbon rebuilds it once. This attempt used none of your daily allowance. |
| `carbon_dependency_unavailable` | A Carbon image or file your build needs was not available. | Ours (Carbon's) | Returned: it uses none of your daily limit. | Rebuilt once automatically on a Carbon machine that is not busy, unless you submit again first. | Nothing to do: Carbon rebuilds it once. This attempt used none of your daily allowance. |
| `carbon_docker_command_timeout` | A Carbon container command did not answer in time during your build. | Ours (Carbon's) | Returned: it uses none of your daily limit. | Rebuilt once automatically on a Carbon machine that is not busy, unless you submit again first. | Nothing to do: Carbon rebuilds it once. This attempt used none of your daily allowance. |
| `carbon_gpu_compile_retry_wall` | Carbon's GPU build machine could not compile one of Carbon's own training steps for your graph, so Carbon rebuilt it with a safer compiler setting, and that rebuild ran out of time. This is Carbon's failure. | Ours (Carbon's) | Returned: it uses none of your daily limit. | Not rebuilt automatically: a rebuild would run out of time the same way. | Nothing was charged and this used none of your daily allowance. A smaller graph that trains faster fits the time limit with Carbon's rebuild. |
| `carbon_inference_wall_busy_host` | Your model's inference reached its time limit because Carbon's machine was busy. | Ours (Carbon's) | Returned: it uses none of your daily limit. | Rebuilt once automatically on a Carbon machine that is not busy, unless you submit again first. | Nothing to do: Carbon rebuilds it once. This attempt used none of your daily allowance. |
| `carbon_program_setup_slow` | Carbon's machine took too long to set up your build or inference, so it stopped before your full time limit. | Ours (Carbon's) | Returned: it uses none of your daily limit. | Rebuilt once automatically on a Carbon machine that is not busy, unless you submit again first. | Nothing to do: Carbon rebuilds it once. This attempt used none of your daily allowance. |
| `carbon_restart_lost` | Carbon restarted while your build ran and could not recover it. | Ours (Carbon's) | Returned: it uses none of your daily limit. | Rebuilt once automatically on a Carbon machine that is not busy, unless you submit again first. | Nothing to do: Carbon rebuilds it once. This attempt used none of your daily allowance. |
| `carbon_state_conflict` | Carbon's own records for your build did not agree, so Carbon stopped it. | Ours (Carbon's) | Returned: it uses none of your daily limit. | Rebuilt once automatically on a Carbon machine that is not busy, unless you submit again first. | Nothing to do: Carbon rebuilds it once. This attempt used none of your daily allowance. |
| `carbon_worker_killed` | Carbon stopped the worker running your build (a restart or maintenance). | Ours (Carbon's) | Returned: it uses none of your daily limit. | Rebuilt once automatically on a Carbon machine that is not busy, unless you submit again first. | Nothing to do: Carbon rebuilds it once. This attempt used none of your daily allowance. |
| `carbon_unclassified` | Your build failed and Carbon could not tell why, so it is treated as Carbon's failure. | Ours (Carbon's) | Returned: it uses none of your daily limit. | Not rebuilt automatically. | Resubmit your recipe when you are ready. This attempt used none of your daily allowance. |

*Not stated* means that code's own words do not say, so this table does not guess. If a message repeats, send us the UTC time and the last 4 characters of your hotkey.

<!-- error-table:end -->

#### Gamma payment words

These come with the Gamma rail and are shown by the Launchpad and the command line like the words above.

- `gamma_spend_hotkey_mismatch`, `gamma_spend_wrong_service`, `gamma_spend_amount_short`: the spend you pointed at was made by a different hotkey, went to a service other than Carbon's fee service, or is smaller than 2.25 Gamma. Submit again and let the submitter make a new spend.
- `gamma_spend_already_claimed`: that spend already paid for another submission.
- `gamma_spend_not_finalized`, `fee_not_finalized`: the chain has not finalized it yet. Wait about 24 seconds (two blocks) and submit again; nothing is lost.
- `gamma_deposit_required`: your hotkey's Gamma deposit is below the 2.25 Gamma a submission costs, so the door (or your submitter, before it sent anything) refused before any payment. Nothing was paid or burned. Top up (see **Getting Gamma** above), check it with `scripts/show_gamma_deposit.py`, then submit again.
- `tao_burn_rail_retired`: the 0.0125 TAO burn rail ended at block 9,829,320. Either you asked for `--rail tao` (an up-to-date submitter refuses that before anything is signed), or a TAO burn came too late to be accepted as a fee: such a burn was signed and sent, so that TAO is already spent on chain, and it does not pay for a submission. Update to the current public main first (`git pull origin main`). Then submit again without `--rail tao` (the default `auto` pays 2.25 Gamma, and uses a TAO burn finalized at or before that block and still unspent, or a retry credit you hold).
- `gamma_spend_not_available`: Gamma cannot be used right now: the door does not offer it, the chain has Gamma or the Carbon service switched off, your hotkey's Gamma deposit is below 2.25 Gamma, the deposit's daily spend cap is below 2.25 Gamma, or the chain could not be read. Nothing was sent. Top up your Gamma deposit (see **Getting Gamma** above), then submit again.
- `signer_refused_gamma_spend_disabled`: your signer was started without `--enable-gamma-spends finney`, so it signed nothing and nothing was spent. Restart it with that flag, then submit again.
- `gamma_spend_pending`, `gamma_spend_ambiguous`, `gamma_spend_not_observed`: a spend may have gone out and has not been seen finalized. Do not pay again. Wait a minute, submit again, and if it persists run `python -m carbon.chain.gamma_poster status`.
- `gamma_spend_rejected`, `gamma_spend_failed`: the chain refused the spend or included it and it failed, so no Gamma was spent. Check that your hotkey's Gamma deposit holds at least 2.25 Gamma, then submit again.
- `fee_id_ambiguous`: the door could not tell whether a fee receipt is a TAO burn or a Gamma spend, so nothing was admitted. Submit again.

**Need help?** Message the Carbon team on Telegram: [@RBequette](https://t.me/RBequette).

---

## How rewards work

Each Challenge has its own slot in the miner reward pool, sized by the daily weights (the current schedule is on [`WEIGHTS_20261226.md`](WEIGHTS_20261226.md)), and all twelve are open today (see the Active Mainnet Doors table in `SN116_CARBON_JAX_V3_UPGRADE.md`). The king of each Challenge, the miner whose model holds the crown on its sealed exam, earns that Challenge's full slot for the first 24 hours after taking the crown, then half, then a quarter, halving every 24 hours; taking the crown again restarts the 24 hours. Only crowns graded on the sealed exam packs this reward policy names count. Motor has one slot: when it moves to a new version, its sitting king keeps the slot until the first king of the new version takes it (see Handover above). The part of a king's slot that halving releases funds the Miner Hold Bonus: after you hold your mined Alpha for 30 days, each day's crown reward earns up to 50 percent more, paid over the next 60 days; you may sell up to 20 percent of what you mined without losing any bonus, the bonus shrinks between 20 and 50 percent sold, and stops at 50 percent. Unused reward (a Challenge with no king, what the bonus does not use) goes to the holder loyalty vault.

## Moving to mainnet

Ribbed Bracket 2.1, AI chip cooling 1.1 and Motor 1.10 run on mainnet (subnet 116), each opening once it passes its checks; other Challenges have no mainnet date yet. This section says what changes when a Challenge moves to mainnet, what you
do, and what stays the same.

**What changes**

- **The subnet.** Mainnet is subnet **116** on Bittensor's main network
  (`--network finney` in `btcli`), not subnet 567 on the test network.
- **Real TAO.** Joining is paid in real TAO from your coldkey, and the cost
  is set by the chain. **Check my balance** shows the live cost before you
  sign; your wallet shows the exact figure again when you sign, and that is
  the one that counts. Carbon never handles your money, your keys or your
  recovery phrase.
- **Where submissions go.** Each Challenge has its own mainnet grader. Setup
  writes each grader's address into your profile once it is published and your
  profile is on mainnet.
- **Which versions open.** Motor 1.8 is retired and closed to new
  submissions. Each new version opens once it passes its checks and is
  announced here first, with its own *How you're tested* page; its rules and
  values are published there, not before.
- **Mainnet starts clean.** Nothing from the test network carries over: no
  registration, crown, score, submission or frontier standing. Test network
  results are rehearsal only.
- **The validator machine.** The official grade rebuilds your model on an
  NVIDIA RTX A6000. On Ribbed Bracket 2.0, AI chip cooling 1.0 and Motor 1.9 a repeated answer
  must match within 1e-6 of the larger of the two values, per value (a graded
  0 needs an exact 0). Ribbed Bracket 2.1, AI chip cooling 1.1 and Motor 1.10 are
  graded in one pass, then a keyed sample of 48 designs is re-asked on a fresh copy.

**What stays the same**

- You practise for free on your own machine, with no wallet, exactly as now.
- The scoring rules of a version are the ones on its *How you're tested*
  page. Scoring changes only ever arrive as a new version; results already
  given are never re-scored.
- Your keys stay in your own wallet. Carbon never asks for them.

**What you do (if you mine on the test network now)**

1. Update Carbon: `~/carbon/scripts/install_miner.sh --update`, with the
   options you installed with.
2. Put some TAO in your coldkey, then register your hotkey on the mainnet
   subnet in your own wallet tool:

   ```bash
   btcli subnets register --netuid 116 --wallet-name <your wallet> --hotkey <your hotkey> --network finney
   ```

   You can use the same wallet as on the test network; registration is
   separate on each network.
3. Move your install to mainnet by running the installer again with the
   network named, with the options you installed with:

   ```bash
   ~/carbon/scripts/install_miner.sh --update --network finney
   ```

   (add `--service` if the Control Center runs as a systemd user service).
   It points the Control Center, and with `--service` its unit, at subnet
   116, and it prints your signer command and the command to start the
   Control Center again, each with the network set. Restart your signer with
   the command it printed. A later `--update` keeps a service that runs
   mainnet on mainnet; `--network testnet` moves it back to the test
   network. If you start Carbon's MCP server from your own agent, set
   `CARBON_CHAIN_NETWORK=finney` in that server's environment as well. A
   process started without the network is on the test network and cannot
   reach the mainnet grader.
4. Open **Setup**: **Join Carbon mining** confirms your registration from the
   chain.
5. Submit again. Nothing from the test network counts on mainnet.

**Notices and changes**

- We list changes that affect miners under *Changes* below, newest first,
  with the date, what changed and what you need to do; the dashboard's
  Updates page carries the same changes.
- Mainnet launch notice and outage notices: posted on Telegram **@RBequette** and the dashboard Updates page.

### Changes

| Date | What changed | What you do |
|---|---|---|
| Relaunch | Mainnet opens: subnet 116, Ribbed Bracket 2.1, AI chip cooling 1.1 and Motor 1.10, each once it passes its checks | Steps 1–5 above |

## Report a problem

Telegram: **@RBequette**, on the test network and on mainnet. Please send:

- the app version (run `git -C ~/carbon rev-parse --short HEAD` and send what it prints),
- the Challenge you were on,
- the error code or message shown, word for word,
- the time it happened (with your time zone).

Before you write, check [Known issues](KNOWN_ISSUES.md): your problem may already be listed with a workaround.

**How fixes work.** On the test network, a fix for broken behaviour ships within a day, and you get it by running the installer's update (`~/carbon/scripts/install_miner.sh --update`, repeating the options you installed with). Changes to scoring are different: they only ever arrive as a new exam version, and results already given are never re-scored.

---

## Questions miners ask

**Can I carry what I learn from my own data into my recipe, and hardcode fitted constants or tables in a Level 4 graph?**

Yes to design choices, and yes to a small amount of fitted numbers, as fixed constants or as starting values for parameters Carbon trains.

- **Design choices: yes.** What you learn from your own data can shape the recipe: the structure of the model, your own loss, the hyperparameters, the priors you build in. The validator rebuilds your recipe and trains it with Carbon's trainer, so whatever you carry in has to be in the recipe.
- **Fitted constants and small tables inside the graph: yes, inside the 32 KiB budget.** Numbers written into the graph, and the static values in its op parameters, count toward one 32 KiB budget for the whole submission, measured as its compressed (zlib level 9) size (see **Constants and static values** under *Writing a graph*). Build structure in the graph (`iota`, comparisons, one-hot products) rather than pasting float tables; numbers carried in the graph do not compress away.
- **A small fixed correction network: yes, as constants.** Constants you fit yourself and write into your graph as fixed values are allowed in Motor 1.8, including the weights of a small fixed correction network; they count toward the 32 KiB recipe budget. Carbon's training never updates them.
- **Constant starting values for parameters Carbon trains: yes, inside the budget.** On a version whose graph allowlist is `level4-allowlist-v8` (Motor 1.8), your init graph may set a trained parameter's starting value from a constant table you fitted yourself, inside the 32 KiB budget; Carbon then trains it in the rebuild. The exam, not a code rule, is what rewards a model that learns. The recipe's separate `initial_state` field is still refused: starting values come only from the init graph.
