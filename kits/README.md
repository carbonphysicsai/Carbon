# SN116 Mainnet `Carbon-JAX v3.2` Starter Kits (12 Live Challenges · Weights Re-set Daily)

All twelve active Bittensor Subnet 116 (`finney`, `netuid 116`) challenges run on **`Carbon-JAX v3.2`** (`carbon.jax-v3.state.v1`, `trainer: "jax_v3"`). Challenge weights are re-set daily and published on [`docs/WEIGHTS_20261226.md`](../docs/WEIGHTS_20261226.md) (`100` graded tries/day, `2.25 Gamma` submission fee, `1` in-flight submission per hotkey) under the unchanged SN116 4-rung waterfall & decay mechanism.

> **Notice, 29 Dec 2026 (UTC):** SN116 is Gamma only. The `0.0125 TAO` burn rail ended at block 9,829,320 (about 15:00 UTC, 10:00 AM EST, on 29 Dec 2026), so every submission now costs `2.25 Gamma` from your hotkey's Gamma deposit. Top up with `scripts/topup_gamma.py`, start `carbon-miner-signer` with `--enable-gamma-spends finney`, and check your deposit with `scripts/show_gamma_deposit.py` (steps in [`docs/MINING.md`](../docs/MINING.md)). Update to the current public main before submitting (`git pull origin main`). An older checkout may fail to pay, because the challenges no longer accept a new TAO burn. A TAO burn finalized at or before that block and not yet spent, and any retry credit you hold, still pay for a submission.

## 1. Active Mainnet Starter Kits & Endpoints

| Door | Challenge (`challenge_id` + `version`) | Contract Kind | Starter Kit Directory | Public Spec & Training Data | Live Validator Door |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | **`high-speed-centrifugal-refrigerant-impeller` `1.0`** | `ComponentSpec` (`18 -> 16 + 16`, `float64`, `v3.2`) | [`kits/impeller-template-1.0/`](impeller-template-1.0/) | [`kits/high-speed-centrifugal-refrigerant-impeller-1.0/`](high-speed-centrifugal-refrigerant-impeller-1.0/) | `https://impeller-1-0.carbonphysics.ai` |
| **2** | **`sintered-ag-sic-die-attach-delamination` `1.0`** | `ComponentSpec` (`18 -> 12 + 12`, `float64`, `v3.2`) | [`kits/agdie-template-1.0/`](agdie-template-1.0/) | [`kits/sintered-ag-sic-die-attach-delamination-1.0/`](sintered-ag-sic-die-attach-delamination-1.0/) | `https://agdie-1-0.carbonphysics.ai` |
| **3** | **`dripless-quick-disconnect-poppet-cavitation` `1.0`** | `ComponentSpec` (`18 -> 16 + 16`, `float64`, `v3.2`) | [`kits/uqd-template-1.0/`](uqd-template-1.0/) | [`kits/dripless-quick-disconnect-poppet-cavitation-1.0/`](dripless-quick-disconnect-poppet-cavitation-1.0/) | `https://uqd-1-0.carbonphysics.ai` |
| **4** | **`thermo-elastic-wafer-chuck-and-laser-optics` `1.0`** | `ComponentSpec` (`18 -> 12 + 12`, `float64`, `v3.2`) | [`kits/chuck-template-1.0/`](chuck-template-1.0/) | [`kits/thermo-elastic-wafer-chuck-and-laser-optics-1.0/`](thermo-elastic-wafer-chuck-and-laser-optics-1.0/) | `https://chuck-1-0.carbonphysics.ai` |
| **5** | **`bolted-flange-contact-fretting-mechanics` `1.0`** | `ComponentSpec` (`18 -> 16 + 16`, `float64`, `v3.2`) | [`kits/flange-template-1.0/`](flange-template-1.0/) | [`kits/bolted-flange-contact-fretting-mechanics-1.0/`](bolted-flange-contact-fretting-mechanics-1.0/) | `https://flange-1-0.carbonphysics.ai` |
| **6** | **`package-warpage-tim-mechanics` `1.1`** | `ComponentSpec` (`15 -> 14 + 14`, `float64`, `v3.2`) | [`kits/package-warpage-tim-mechanics-template-1.1/`](package-warpage-tim-mechanics-template-1.1/) | [`kits/package-warpage-tim-mechanics-1.1/`](package-warpage-tim-mechanics-1.1/) | `https://warpage-1-1.carbonphysics.ai` |
| **7** | **`evtol-dclink-film-capacitor-ripple-thermal` `1.1`** | `ComponentSpec` (`18 -> 12 + 12`, `float64`, `v3.2`) | [`kits/dclink-template-1.1/`](dclink-template-1.1/) | [`kits/evtol-dclink-film-capacitor-ripple-thermal-1.1/`](evtol-dclink-film-capacitor-ripple-thermal-1.1/) | `https://dclink-1-1.carbonphysics.ai` |
| **8** | **`cycloidal-gear-tooth-elastohydrodynamic-contact` `1.0`** | `ComponentSpec` (`18 -> 16 + 16`, `float64`, `v3.2`) | [`kits/cycloidal-template-1.0/`](cycloidal-template-1.0/) | [`kits/cycloidal-gear-tooth-elastohydrodynamic-contact-1.0/`](cycloidal-gear-tooth-elastohydrodynamic-contact-1.0/) | `https://cycloidal-1-0.carbonphysics.ai` |
| **9** | **`two-phase-vapor-chamber-wick-spreader` `1.0`** | `ComponentSpec` (`18 -> 12 + 12`, `float64`, `v3.2`) | [`kits/vapor-template-1.0/`](vapor-template-1.0/) | [`kits/two-phase-vapor-chamber-wick-spreader-1.0/`](two-phase-vapor-chamber-wick-spreader-1.0/) | `https://vapor-1-0.carbonphysics.ai` |
| **10** | **`two-phase-microchannel-boiling-coldplate` `1.0`** | `ComponentSpec` (`18 -> 16 + 16`, `float64`, `v3.2`) | [`kits/boiling-template-1.0/`](boiling-template-1.0/) | [`kits/two-phase-microchannel-boiling-coldplate-1.0/`](two-phase-microchannel-boiling-coldplate-1.0/) | `https://boiling-1-0.carbonphysics.ai` |
| **11** | **`rack-cdu-manifold-uqd-maldistribution` `1.2`** | `ComponentSpec` (`19 -> 18 + 18`, `float64`, `v3.2`) | [`kits/manifold-template-1.2/`](manifold-template-1.2/) | [`kits/rack_cdu_manifold_uqd_maldistribution_1_2/`](rack_cdu_manifold_uqd_maldistribution_1_2/) | `https://manifold-1-2.carbonphysics.ai` |
| **12** | **`cross-roller-bearing-tilt-contact` `1.2`** | `ComponentSpec` (`19 -> 16 + 16`, `float64`, `v3.2`) | [`kits/bearing-template-1.2/`](bearing-template-1.2/) | [`kits/cross_roller_bearing_tilt_contact_1_2/`](cross_roller_bearing_tilt_contact_1_2/) | `https://bearing-1-2.carbonphysics.ai` |

- **Live Leaderboard & Feeds:** `https://dashboard.carbonphysics.ai`
- **Full Migration Cookbook & Tensor Contracts:** [`../SN116_CARBON_JAX_V3_UPGRADE.md`](../SN116_CARBON_JAX_V3_UPGRADE.md)
- **275-Code Actionable Refusal & Gate Failure Guide (`cli explain-refusal <CODE>`):** [`../REFUSAL_CODES_V3.md`](../REFUSAL_CODES_V3.md)

---

## 2. 3-Command Miner Quickstart

Every starter kit contains an editable pure-JAX `recipe_v3.py` plus pre-exported Level-4 graph envelopes (`recipe.json`, `source-envelope.json`, `submission/`).

The preflight needs Python 3.11+ with JAX and NumPy. If you have not set that up, run Carbon's installer first (`~/carbon/scripts/install_miner.sh`, see section 1 of [`docs/MINING.md`](../docs/MINING.md)) or install them yourself; a bare Python stops with `No module named 'numpy'`.

### Step 1 — Run the local `preflight` audit (checks budgets, Smooth-Jaxpr ops, gradients, latency, physics laws & self-trust)

```bash
# Doors 1-4 (v3.2):
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge high-speed-centrifugal-refrigerant-impeller --version 1.0 --kit kits/impeller-template-1.0
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge sintered-ag-sic-die-attach-delamination --version 1.0 --kit kits/agdie-template-1.0
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge dripless-quick-disconnect-poppet-cavitation --version 1.0 --kit kits/uqd-template-1.0
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge thermo-elastic-wafer-chuck-and-laser-optics --version 1.0 --kit kits/chuck-template-1.0

# Doors 5-8 (v3.2):
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge bolted-flange-contact-fretting-mechanics --version 1.0 --kit kits/flange-template-1.0
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge package-warpage-tim-mechanics --version 1.1 --kit kits/package-warpage-tim-mechanics-template-1.1
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge evtol-dclink-film-capacitor-ripple-thermal --version 1.1 --kit kits/dclink-template-1.1
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge cycloidal-gear-tooth-elastohydrodynamic-contact --version 1.0 --kit kits/cycloidal-template-1.0

# Doors 9-12 (Wave 3C v3.2):
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge two-phase-vapor-chamber-wick-spreader --version 1.0 --kit kits/vapor-template-1.0
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge two-phase-microchannel-boiling-coldplate --version 1.0 --kit kits/boiling-template-1.0
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge rack-cdu-manifold-uqd-maldistribution --version 1.2 --kit kits/manifold-template-1.2
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge cross-roller-bearing-tilt-contact --version 1.2 --kit kits/bearing-template-1.2
```

### Step 2 — Train, audit & export a portable Level-4 submission envelope locally

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli build-and-verify-kit \
  --spec-dir kits --challenge bolted-flange-contact-fretting-mechanics --version 1.0 \
  --kit kits/flange-template-1.0 \
  --out-dir /tmp/my_flange_v32_build
```

### Step 3 — Check live intake / KOTH & submit with your SN116 hotkey

```bash
curl -fsS https://flange-1-0.carbonphysics.ai/carbon/v1/construction/intake | python3 -m json.tool
curl -fsS https://flange-1-0.carbonphysics.ai/carbon/v1/koth/bolted-flange-contact-fretting-mechanics/v3 | python3 -m json.tool

# Submit via your running carbon-miner-signer (--enable-gamma-spends finney):
CARBON_CHAIN_NETWORK=finney PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/submit_v3_mainnet.py \
  --hotkey <YOUR_REGISTERED_SS58_HOTKEY> \
  --challenge bolted-flange-contact-fretting-mechanics --version 1.0 \
  --kit kits/flange-template-1.0
```

> **Note:** Build or static-contract refusals on the validator are marked **`RELEASED`** (they do **not** consume your `100`/day exam cap and credit your fee (`2.25 Gamma`, or a `0.0125 TAO` burn finalized at or before block 9,829,320 that is still unspent) for your next amended submit). Always verify `preflight` passes (`PASS errors=[]`) locally before submitting.
