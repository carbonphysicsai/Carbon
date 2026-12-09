# SN116 Mainnet `Carbon-JAX v3` Starter Kits (`1/4` Equal-Weight Doors)

All four active Bittensor Subnet 116 (`finney`, `netuid 116`) challenges use the **`Carbon-JAX v3`** contract (`carbon.jax-v3.state.v1`, `trainer: "jax_v3"`). Each challenge carries an equal **`1/4` (`25.00%`)** base emission slot under the unchanged SN116 4-rung waterfall & decay mechanism.

## 1. Active Mainnet Starter Kits & Endpoints

| Challenge (`challenge_id` + `version`) | Contract Kind | Starter Kit Directory | Public Spec & 240-Row `train.npz` | Live Validator Door |
| :--- | :--- | :--- | :--- | :--- |
| **`ai-coldplate-nextstate-twin` `1.0`** | `StateSpaceSpec` (`50` steps, `dt = 0.10 s`, `float64`) | [`kits/coldplate-twin-template-1.0/`](coldplate-twin-template-1.0/) | [`kits/ai_coldplate_nextstate_twin_1_0/`](ai_coldplate_nextstate_twin_1_0/) | `https://coldplate-1-0.carbonphysics.ai` |
| **`coupled-actuator-nextstate-twin` `1.0`** | `StateSpaceSpec` (`50` steps, `dt = 0.05 s`, `float64`) | [`kits/actuator-twin-template-1.0/`](actuator-twin-template-1.0/) | [`kits/coupled_actuator_nextstate_twin_1_0/`](coupled_actuator_nextstate_twin_1_0/) | `https://actuator-1-0.carbonphysics.ai` |
| **`f08-ribbed-bracket` `2.2`** | `ComponentSpec` (`29 -> 24 + 24`, `float32`) | [`kits/rb-template-2.2/`](rb-template-2.2/) | [`kits/f08_ribbed_bracket_2_2/`](f08_ribbed_bracket_2_2/) | `https://rb-2-2.carbonphysics.ai` |
| **`electric-motor-magnetics` `1.11`** | `ComponentSpec` (`20 -> 248 + 11`, `float64`) | [`kits/motor-template-1.11/`](motor-template-1.11/) | [`kits/motor_1_11/`](motor_1_11/) | `https://motor-1-11.carbonphysics.ai` |

- **Live Leaderboard & Feeds:** `https://dashboard.carbonphysics.ai`
- **Full Migration Cookbook & Tensor Contracts:** [`../SN116_CARBON_JAX_V3_UPGRADE.md`](../SN116_CARBON_JAX_V3_UPGRADE.md)

---

## 2. 3-Command Miner Quickstart

Every starter kit contains an editable pure-JAX `recipe_v3.py` plus pre-exported Level-4 graph envelopes (`recipe.json`, `source-envelope.json`, `submission/`).

### Step 1 — Run the 15-second local `preflight` audit (checks budgets, Smooth-Jaxpr ops, gradients, latency, physics laws & self-trust)

```bash
# Door 1: AI Cold-Plate Next-State Twin 1.0
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge ai-coldplate-nextstate-twin --version 1.0 \
  --kit kits/coldplate-twin-template-1.0

# Door 2: Coupled Actuator Next-State Twin 1.0
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge coupled-actuator-nextstate-twin --version 1.0 \
  --kit kits/actuator-twin-template-1.0

# Door 3: Ribbed Bracket 2.2
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge f08-ribbed-bracket --version 2.2 \
  --kit kits/rb-template-2.2

# Door 4: Electric Motor Magnetics 1.11
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge electric-motor-magnetics --version 1.11 \
  --kit kits/motor-template-1.11
```

### Step 2 — Train, audit & export a portable Level-4 submission envelope locally

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli build-and-verify-kit \
  --spec-dir kits --challenge ai-coldplate-nextstate-twin --version 1.0 \
  --kit kits/coldplate-twin-template-1.0 \
  --out-dir /tmp/my_coldplate_v3_build
```

### Step 3 — Check live intake / KOTH & submit with your SN116 hotkey

```bash
curl -fsS https://coldplate-1-0.carbonphysics.ai/carbon/v1/construction/intake | python3 -m json.tool
curl -fsS https://coldplate-1-0.carbonphysics.ai/carbon/v1/koth/ai-coldplate-nextstate-twin | python3 -m json.tool
```

> **Note:** Build or static-contract refusals on the validator are marked **`RELEASED`** (they do **not** consume your daily exam cap). Always verify `preflight` passes (`PASS errors=[]`) locally before submitting.
