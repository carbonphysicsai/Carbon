# Coupled Actuator 2.0 Starter Kit (`coupled-actuator-nextstate-twin` v2.0 — Carbon-JAX v3.2)

Editable pure-JAX **Carbon-JAX v3.2** `StateSpaceSpec` starter kit for **`coupled-actuator-nextstate-twin` `2.0`** (`https://actuator-2-0.carbonphysics.ai`):
- **Entrypoint:** `kits/actuator-twin-template-2.0/recipe_v3.py` (with pre-exported `recipe.json`, `source-envelope.json`, and `submission/`)
- **Descriptor:** `kits/coupled_actuator_nextstate_twin_2_0/exam_v3.json` (`tier="embedded"`, `dtype="float64"`, `horizon=64`, `dt_s=0.001` / `1,000 Hz`, `d_theta=11`, `d_obs0=6`, `d_u=4`, `d_y=11`, `d_z_max=32`, `max_nodes=800`, `float_const_bytes_max=1024`, `forbid_sub32_float_consts=true`, `oob_nan_margin=0.15`, `latency_cpu_ms=2.5`)
- **What's New in `2.0`:** `1,000 Hz` (`dt_s = 1 ms`, `64` steps) trajectory resolving a nominal `~132.4 Hz` cantilevered structural resonance (`kit["unit_scales"] = [0.001, 1000.0, 132.4]`), `theta[10] = mount_stiffness_kn_mm`, `obs_0[5] = tip_disp_0_mm`, and 3-axis mount reaction wrench (`f_mount_x_n`, `f_mount_z_n`, `m_mount_y_nm`), rebuilt on CPU validator build lanes.

## 1. Local Verification & Build

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge coupled-actuator-nextstate-twin --version 2.0 \
  --kit kits/actuator-twin-template-2.0 --json

PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli build-and-verify-kit \
  --spec-dir kits --challenge coupled-actuator-nextstate-twin --version 2.0 \
  --kit kits/actuator-twin-template-2.0 --out-dir /tmp/actuator20_v32_out
```

## 2. Submit to SN116 Mainnet

```bash
# Terminal 1 — keep your external signer running:
carbon-miner-signer --wallet <WALLET_NAME> --hotkey <HOTKEY_NAME> --enable-fee-burns finney

# Terminal 2 — submit to https://actuator-2-0.carbonphysics.ai:
CARBON_CHAIN_NETWORK=finney PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/submit_v3_mainnet.py \
  --hotkey <YOUR_REGISTERED_SS58_HOTKEY> \
  --challenge coupled-actuator-nextstate-twin --version 2.0 \
  --kit kits/actuator-twin-template-2.0
```

> **Dataset Note:** Always pass `--spec-dir kits` when running `carbon.jax_exam_v3.cli preflight` or `build-and-verify-kit` so your model trains and calibrates on the full `288`-trajectory continuum dataset (`kits/coupled_actuator_nextstate_twin_2_0/train.npz`).
