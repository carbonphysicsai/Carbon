# SN116 Mainnet `Carbon-JAX v3 / v3.2` Starter Kits (8 Live Challenges · `1/8` = `12.5%` Equal Share)

All eight active Bittensor Subnet 116 (`finney`, `netuid 116`) challenges run on **`Carbon-JAX v3 / v3.2`** (`carbon.jax-v3.state.v1`, `trainer: "jax_v3"`). Each challenge carries an equal **`1/8` (`12.50%`)** base emission slot (`100` graded tries/day, `0.025 TAO` submission fee, `1` in-flight submission per hotkey) under the unchanged SN116 4-rung waterfall & decay mechanism.

## 1. Active Mainnet Starter Kits & Endpoints

| Door | Challenge (`challenge_id` + `version`) | Contract Kind | Starter Kit Directory | Public Spec & Training Data | Live Validator Door |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | **`ai-coldplate-nextstate-twin` `1.2`** | `StateSpaceSpec` (`50` steps, `dt = 0.05 s`, `float64`, `v3.2`) | [`kits/coldplate-twin-template-1.2/`](coldplate-twin-template-1.2/) | [`kits/ai_coldplate_nextstate_twin_1_2/`](ai_coldplate_nextstate_twin_1_2/) | `https://coldplate-1-2.carbonphysics.ai` |
| **2** | **`coupled-actuator-nextstate-twin` `2.0`** | `StateSpaceSpec` (`64` steps, `dt = 0.001 s`, `float64`, `v3.2`) | [`kits/actuator-twin-template-2.0/`](actuator-twin-template-2.0/) | [`kits/coupled_actuator_nextstate_twin_2_0/`](coupled_actuator_nextstate_twin_2_0/) | `https://actuator-2-0.carbonphysics.ai` |
| **3** | **`f08-ribbed-bracket` `2.2`** | `ComponentSpec` (`29 -> 24 + 24`, `float32`) | [`kits/rb-template-2.2/`](rb-template-2.2/) | [`kits/f08_ribbed_bracket_2_2/`](f08_ribbed_bracket_2_2/) | `https://rb-2-2.carbonphysics.ai` |
| **4** | **`electric-motor-magnetics` `1.12`** | `ComponentSpec` (`24 -> 251 + 14`, `float64`) | [`kits/motor-template-1.12/`](motor-template-1.12/) | [`kits/motor_1_12/`](motor_1_12/) | `https://motor-1-12.carbonphysics.ai` |
| **5** | **`cowos-pinfin-jet-coldplate` `1.0`** | `ComponentSpec` (`12 -> 18 + 18`, `float64`, `v3.2`) | [`kits/cowos-pinfin-jet-coldplate-template-1.0/`](cowos-pinfin-jet-coldplate-template-1.0/) | [`kits/cowos-pinfin-jet-coldplate-1.0/`](cowos-pinfin-jet-coldplate-1.0/) | `https://cowos-1-0.carbonphysics.ai` |
| **6** | **`package-warpage-tim-mechanics` `1.0`** | `ComponentSpec` (`11 -> 12 + 12`, `float64`, `v3.2`) | [`kits/package-warpage-tim-mechanics-template-1.0/`](package-warpage-tim-mechanics-template-1.0/) | [`kits/package-warpage-tim-mechanics-1.0/`](package-warpage-tim-mechanics-1.0/) | `https://warpage-1-0.carbonphysics.ai` |
| **7** | **`strainwave-flexspline-mechanics` `1.0`** | `ComponentSpec` (`10 -> 10 + 10`, `float64`, `v3.2`) | [`kits/strainwave-flexspline-mechanics-template-1.0/`](strainwave-flexspline-mechanics-template-1.0/) | [`kits/strainwave-flexspline-mechanics-1.0/`](strainwave-flexspline-mechanics-1.0/) | `https://flexspline-1-0.carbonphysics.ai` |
| **8** | **`qdd-3d-endwinding-and-ac-slot-eddy` `1.0`** | `ComponentSpec` (`11 -> 18 + 18`, `float64`, `v3.2`) | [`kits/qdd-3d-endwinding-and-ac-slot-eddy-template-1.0/`](qdd-3d-endwinding-and-ac-slot-eddy-template-1.0/) | [`kits/qdd-3d-endwinding-and-ac-slot-eddy-1.0/`](qdd-3d-endwinding-and-ac-slot-eddy-1.0/) | `https://endwinding-1-0.carbonphysics.ai` |

- **Live Leaderboard & Feeds:** `https://dashboard.carbonphysics.ai`
- **Full Migration Cookbook & Tensor Contracts:** [`../SN116_CARBON_JAX_V3_UPGRADE.md`](../SN116_CARBON_JAX_V3_UPGRADE.md)
- **270-Code Actionable Refusal & Gate Failure Guide (`cli explain-refusal <CODE>`):** [`../REFUSAL_CODES_V3.md`](../REFUSAL_CODES_V3.md)

---

## 2. 3-Command Miner Quickstart

Every starter kit contains an editable pure-JAX `recipe_v3.py` plus pre-exported Level-4 graph envelopes (`recipe.json`, `source-envelope.json`, `submission/`).

### Step 1 — Run the local `preflight` audit (checks budgets, Smooth-Jaxpr ops, gradients, latency, physics laws & self-trust)

```bash
# Doors 1-4 (Doors 1-2 are v3.2):
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge ai-coldplate-nextstate-twin --version 1.2 --kit kits/coldplate-twin-template-1.2
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge coupled-actuator-nextstate-twin --version 2.0 --kit kits/actuator-twin-template-2.0
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge f08-ribbed-bracket --version 2.2 --kit kits/rb-template-2.2
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge electric-motor-magnetics --version 1.12 --kit kits/motor-template-1.12

# Doors 5-8 (v3.2):
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge cowos-pinfin-jet-coldplate --version 1.0 --kit kits/cowos-pinfin-jet-coldplate-template-1.0
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge package-warpage-tim-mechanics --version 1.0 --kit kits/package-warpage-tim-mechanics-template-1.0
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge strainwave-flexspline-mechanics --version 1.0 --kit kits/strainwave-flexspline-mechanics-template-1.0
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge qdd-3d-endwinding-and-ac-slot-eddy --version 1.0 --kit kits/qdd-3d-endwinding-and-ac-slot-eddy-template-1.0
```

### Step 2 — Train, audit & export a portable Level-4 submission envelope locally

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli build-and-verify-kit \
  --spec-dir kits --challenge cowos-pinfin-jet-coldplate --version 1.0 \
  --kit kits/cowos-pinfin-jet-coldplate-template-1.0 \
  --out-dir /tmp/my_cowos_v32_build
```

### Step 3 — Check live intake / KOTH & submit with your SN116 hotkey

```bash
curl -fsS https://cowos-1-0.carbonphysics.ai/carbon/v1/construction/intake | python3 -m json.tool
curl -fsS https://cowos-1-0.carbonphysics.ai/carbon/v1/koth/cowos-pinfin-jet-coldplate/v3 | python3 -m json.tool

# Submit via your running carbon-miner-signer (--enable-fee-burns finney):
CARBON_CHAIN_NETWORK=finney PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/submit_v3_mainnet.py \
  --hotkey <YOUR_REGISTERED_SS58_HOTKEY> \
  --challenge cowos-pinfin-jet-coldplate --version 1.0 \
  --kit kits/cowos-pinfin-jet-coldplate-template-1.0
```

> **Note:** Build or static-contract refusals on the validator are marked **`RELEASED`** (they do **not** consume your `100`/day exam cap and credit your `0.025 TAO` fee for your next amended submit). Always verify `preflight` passes (`PASS errors=[]`) locally before submitting.
