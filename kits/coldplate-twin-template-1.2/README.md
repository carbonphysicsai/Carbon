# Cold-Plate 1.2 Starter Kit (`ai-coldplate-nextstate-twin` v1.2 — Carbon-JAX v3.2)

Editable pure-JAX **Carbon-JAX v3.2** `StateSpaceSpec` starter kit for **`ai-coldplate-nextstate-twin` `1.2`** (`https://coldplate-1-2.carbonphysics.ai`):
- **Entrypoint:** `kits/coldplate-twin-template-1.2/recipe_v3.py` (with pre-exported `recipe.json`, `source-envelope.json`, and `submission/`)
- **Descriptor:** `kits/ai_coldplate_nextstate_twin_1_2/exam_v3.json` (`tier="server_cdu"`, `dtype="float64"`, `horizon=50`, `dt_s=0.05`, `d_theta=12`, `theta_disc_indices=[7]`, `d_obs0=5`, `d_u=6`, `d_y=11`, `d_z_max=24`, `max_nodes=800`, `float_const_bytes_max=1024`, `forbid_sub32_float_consts=true`, `oob_nan_margin=0.15`, `latency_cpu_ms=2.5`)
- **What's New in `1.2`:** `50 ms` sub-advection transient sampling (`dt_s = 0.05 s`), bowed-TIM `warpage_tim_contact_in` coupling (`theta[10] = r_contact_mm2_k_w`, `theta[11] = corner_liftoff_fraction`), and `4`-pin `Q-DEIM` virtual sensor pins (`y[7..10]` at `kit["qdeim_4pin_xy_mm"]`), rebuilt on CPU validator build lanes.

## 1. Local Verification & Build

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge ai-coldplate-nextstate-twin --version 1.2 \
  --kit kits/coldplate-twin-template-1.2 --json

PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli build-and-verify-kit \
  --spec-dir kits --challenge ai-coldplate-nextstate-twin --version 1.2 \
  --kit kits/coldplate-twin-template-1.2 --out-dir /tmp/coldplate12_v32_out
```

## 2. Submit to SN116 Mainnet

```bash
# Terminal 1 — keep your external signer running:
carbon-miner-signer --wallet <WALLET_NAME> --hotkey <HOTKEY_NAME> --enable-fee-burns finney

# Terminal 2 — submit to https://coldplate-1-2.carbonphysics.ai:
CARBON_CHAIN_NETWORK=finney PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/submit_v3_mainnet.py \
  --hotkey <YOUR_REGISTERED_SS58_HOTKEY> \
  --challenge ai-coldplate-nextstate-twin --version 1.2 \
  --kit kits/coldplate-twin-template-1.2
```

> **Dataset Note:** Always pass `--spec-dir kits` when running `carbon.jax_exam_v3.cli preflight` or `build-and-verify-kit` so your model trains and calibrates on the full `288`-trajectory continuum dataset (`kits/ai_coldplate_nextstate_twin_1_2/train.npz`).
