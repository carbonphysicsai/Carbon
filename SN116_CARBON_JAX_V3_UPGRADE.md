# SN116 `Carbon-JAX v3` Miner Migration Guide & Challenge Specifications

Bittensor Subnet 116 (`finney`, `netuid 116`) runs **`Carbon-JAX v3`** (`carbon.jax-v3.state.v1`, `trainer: "jax_v3"`): pure, $C^\infty$-smooth differentiable physics surrogates and causal state-space twins evaluated against sealed 3D PDE reference packs.

- **Starter Kit Index & 3-Command Quickstart:** [`kits/README.md`](kits/README.md)
- **Live Leaderboard & Validator Feeds:** `https://dashboard.carbonphysics.ai`

---

## 1. Active Mainnet Doors (`1/4` = `25.00%` Base Slot Each)

| Door | Challenge ID & Version | Contract | Starter Kit | Public Spec & 240-Row `train.npz` | Live Validator Endpoint |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | `ai-coldplate-nextstate-twin` `1.0` | `StateSpaceSpec` | [`kits/coldplate-twin-template-1.0/`](kits/coldplate-twin-template-1.0/) | [`kits/ai_coldplate_nextstate_twin_1_0/`](kits/ai_coldplate_nextstate_twin_1_0/) | `https://coldplate-1-0.carbonphysics.ai` |
| **2** | `coupled-actuator-nextstate-twin` `1.0` | `StateSpaceSpec` | [`kits/actuator-twin-template-1.0/`](kits/actuator-twin-template-1.0/) | [`kits/coupled_actuator_nextstate_twin_1_0/`](kits/coupled_actuator_nextstate_twin_1_0/) | `https://actuator-1-0.carbonphysics.ai` |
| **3** | `f08-ribbed-bracket` `2.2` | `ComponentSpec` | [`kits/rb-template-2.2/`](kits/rb-template-2.2/) | [`kits/f08_ribbed_bracket_2_2/`](kits/f08_ribbed_bracket_2_2/) | `https://rb-2-2.carbonphysics.ai` |
| **4** | `electric-motor-magnetics` `1.11` | `ComponentSpec` | [`kits/motor-template-1.11/`](kits/motor-template-1.11/) | [`kits/motor_1_11/`](kits/motor_1_11/) | `https://motor-1-11.carbonphysics.ai` |

> **Sitting-King `Handover` & Unchanged Tokenomics:** SN116's 4-rung emission waterfall (Rung 1 Challenge Kings, Rung 2 Hold Bonus, Rung 3 Community Treasury Vault `UID 498/499`, Rung 4 Loyalty Vault `UID 250/251`, and `UID 0` burn) and winner decay schedules remain 100% unchanged. Sitting `RB 2.1` and `Motor 1.10` Kings remain payable under `Handover` until the first `2.2` / `1.11` `v3` King clears `0.050`.

---

## 2. The 3-Command Miner Workflow

Every `Carbon-JAX v3` submission begins as a pure-JAX recipe (`recipe_v3.py`):

```bash
# 1. Local non-short-circuiting audit (checks budgets, Smooth-Jaxpr ops, gradients, latency, physics laws & OOF trust)
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge ai-coldplate-nextstate-twin --version 1.0 \
  --kit kits/coldplate-twin-template-1.0

# 2. Train, verify & export portable Level-4 graph documents + frozen state locally
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli build-and-verify-kit \
  --spec-dir kits --challenge ai-coldplate-nextstate-twin --version 1.0 \
  --kit kits/coldplate-twin-template-1.0 --out-dir /tmp/coldplate10_out

# 3. Export or refresh the validator submission envelope (`recipe.json` + `source-envelope.json` + `submission/`)
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/dev/export_submission_envelope_v3.py \
  --challenge ai-coldplate-nextstate-twin --version 1.0 \
  --kit kits/coldplate-twin-template-1.0 --out-dir /tmp/coldplate10_submit --write-submission-dir
```

### Submitting to the Live SN116 Validator Door

Update to the latest `main` (`./scripts/install_miner.sh --update --network finney` for Control Center, or `git pull origin main` for CLI). Both **Control Center** (with all 4 `finney` `netuid 116` `v3` doors pre-registered in `published_endpoints.json`) and the **1-command `scripts/submit_v3_mainnet.py` CLI** submit directly through your running `carbon-miner-signer`:

```bash
# Terminal 1 — keep your external signer running (never pass private keys to scripts):
carbon-miner-signer --wallet <WALLET_NAME> --hotkey <HOTKEY_NAME> --enable-fee-burns finney

# Terminal 2 — export & submit directly to any of the 4 live SN116 v3 doors:
CARBON_CHAIN_NETWORK=finney PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/submit_v3_mainnet.py \
  --hotkey <YOUR_REGISTERED_SS58_HOTKEY> \
  --challenge ai-coldplate-nextstate-twin --version 1.0 \
  --kit kits/coldplate-twin-template-1.0

# Check live door intake status & KOTH target (`to_beat`):
curl -fsSL https://coldplate-1-0.carbonphysics.ai/carbon/v1/construction/intake | python3 -m json.tool
curl -fsSL https://coldplate-1-0.carbonphysics.ai/carbon/v1/koth/ai-coldplate-nextstate-twin/v3 | python3 -m json.tool
```

> **Note on `/carbon/v1/construction/intake` fields:** Every SN116 direct receiver reports `"qualification": false, "reward": false, "score_pack": null` on its public transport metadata endpoint by design (identical to `v2` doors); official hidden-pack grading runs automatically post-build and `mainnet-winner-v11` (`wcycle116`) reads the door's `pool.sqlite3` directly for on-chain SN116 weights.

---

## 3. Exact Pure-JAX Function Contracts

Write **unbatched single-example** pure JAX (`auditor_v3` and `trainer_v3` apply `jax.jit(jax.vmap(...))` automatically).

### A. `ComponentSpec` (`f08-ribbed-bracket 2.2`, `electric-motor-magnetics 1.11`)

```python
def init(key: jax.Array, kit: Mapping[str, jax.Array]) -> dict[str, dict[str, jax.Array]]:
    return {"physics": {...}, "trust": {...}}

def forward(
    params: Mapping[str, Any],
    x_cont: jax.Array,   # continuous inputs, shape (n_cont,)
    x_disc: jax.Array,   # discrete integer indices, shape (n_disc,), dtype int32
    kit: Mapping[str, jax.Array],
) -> tuple[jax.Array, jax.Array]:
    return y_pred, log_sigma
```

### B. `StateSpaceSpec` (`ai-coldplate-nextstate-twin 1.0`, `coupled-actuator-nextstate-twin 1.0`)

```python
def init(key: jax.Array, kit: Mapping[str, jax.Array]) -> dict[str, dict[str, jax.Array]]:
    return {"physics": {...}, "trust": {...}}

def init_state(
    params: Mapping[str, Any],
    theta: jax.Array,    # static hardware design vector, shape (d_theta,)
    obs_0: jax.Array,    # t=0 initial sensor telemetry, shape (d_obs0,)
    kit: Mapping[str, jax.Array],
) -> jax.Array:
    return z_0           # shape (d_z,), 1 <= d_z <= 64

def step(
    params: Mapping[str, Any],
    z_t: jax.Array,      # current state, shape (d_z,)
    u_t: jax.Array,      # current exogenous drive/control at step t, shape (d_u,)
    theta: jax.Array,    # static hardware design vector, shape (d_theta,)
    kit: Mapping[str, jax.Array],
) -> tuple[jax.Array, jax.Array, jax.Array]:
    return z_next, y_t, log_sigma_t
```

---

## 4. Smooth-Jaxpr Rules (Replacing Piecewise `v2` Operations)

Because `Carbon-JAX v3` surrogates are differentiated directly inside downstream hardware co-design (`jax.value_and_grad`), piecewise branching and lookup tables are statically refused at the Jaxpr level:

| Legacy `v2` Pattern (Refused) | Refusal Code | Smooth $C^\infty$ Replacement in `v3` |
| :--- | :--- | :--- |
| `jnp.maximum(x, floor)` / `jnp.clip(x, a, b)` | `v3_disallowed_op_clamp` | `floor + (1.0 / beta) * jax.nn.softplus(beta * (x - floor))` |
| `jnp.where(x > c, a, b)` / `jax.lax.cond` | `v3_disallowed_op_cmp_select` | `w = jax.nn.sigmoid(k * (x - c))` then `w * a + (1.0 - w) * b` |
| `jnp.abs(x)` | `v3_c1_taylor_failed` | `jnp.sqrt(x * x + 1e-12)` |
| `jnp.round(theta[14]).astype(jnp.int32)` | `v3_disallowed_op_round` | `w = jax.nn.softmax(-6.0 * (theta[14] - jnp.array([0.0, 1.0, 2.0]))**2); props = w @ kit["alloy_table"]` |
| `params["trust"]` feeding `y_pred` | `v3_trust_leaks_to_physics` | `y_pred` / `z_next` read **only** `params["physics"]`; `params["trust"]` feeds **only** `log_sigma` |
| Unused continuous input column | `v3_grad_zero` | Every continuous design/drive coordinate must have nonzero physical sensitivity (`zero_grad_coords == []`) |

---

## 5. Scoring & King-of-the-Hill Rules

- **Zero-Panel Log-Headroom $F_1$ Score (`[0.000, 1.000]`):**
  Each admitted `(stratum, class, output_j)` cell across hidden `hard`, `limit`, and `transfer` OOD regimes is anchored against classical 1D/lumped analytical baselines ($A_c \ge 2.25\,U_j$) with floor $f_u = 0.03\,U_j$:
  $$S_c = \operatorname{clip}\!\left(\frac{\ln(A_c / e_c)}{\ln(A_c / f_u)},\; -1.0,\; 1.0\right)$$
- **First-Crown Minimum:** `0.050` (public starter kits score `~0.141 – 0.229`, leaving `>77%` of the `[0.000, 1.000]` scoreboard open).
- **Takeover Margin:** `+0.0086` above the sitting King's official score (`to_beat` on `/carbon/v1/koth/<challenge>/v3`).
- **Fair Quotas:** Build, Smooth-Jaxpr, allowlist, or physical-law refusals settle as **`REFUSED` / `RELEASED`** and consume **`0`** daily exam tries.

---

## 6. Challenge Specifications

### Door 1: `ai-coldplate-nextstate-twin` `1.0` (`StateSpaceSpec`)
- **System:** 50-step (`dt = 0.10 s`, `5.0 s`, `float64`) transient 3D liquid-cooled AI microchannel cold plate (`20x20 mm` 4-rail silicon die on `35x35 mm` copper cold plate with PG25 coolant and temperature-dependent silicon leakage).
- **Budgets:** `params <= 256 KiB`, `kit <= 4 KiB`, `1 <= d_z <= 64`, warm `step <= 3.1 ms` CPU.
- **Inputs:** `theta (8,)` (`channel_width_mm`, `fin_width_mm`, `channel_depth_mm`, `base_thickness_mm`, `tim_thickness_mm`, `header_area_ratio`, `ambient_rack_c`, `split_flow_topology`), `obs_0 (5,)` (`t_edge_diode_0_c`, `t_inlet_0_c`, `t_outlet_0_c`, `delta_p_0_kpa`, `p_total_0_w`), `u_t (6,)` (`flow_lpm_t`, `inlet_c_t`, `p_rail0..3_w_t`).
- **Outputs `y_t` & `log_sigma_t` `(6,)`:** `t_junction_peak_c`, `t_die_mean_c`, `t_edge_diode_c`, `t_outlet_c`, `delta_p_kpa`, `p_leakage_w`.
- **Audited Laws:** `delta_p_kpa >= 0`, `p_leakage_w >= 0`, `t_junction_peak_c >= t_die_mean_c`, idle dissipative relaxation, coolant-flow monotonicity, rail-heating monotonicity, and `split_flow_topology = 1 < 0` pressure-drop ordering.

### Door 2: `coupled-actuator-nextstate-twin` `1.0` (`StateSpaceSpec`, `embedded` Tier)
- **System:** 50-step (`dt = 0.05 s`, `2.5 s`, `float64`) coupled QDD robotics actuator (`9:1` gear stage, `8`-pole/`24`-slot PMSM bolted to a ribbed structural limb bracket).
- **Budgets:** `params <= 128 KiB`, `kit <= 4 KiB`, `1 <= d_z <= 64`, warm `step <= 3.1 ms` CPU.
- **Inputs:** `theta (16,)` (7 motor geometry/magnet params + 9 bracket geometry/alloy/rib params), `obs_0 (5,)` (`omega_rpm_0`, `t_stator_ntc_0_c`, `t_housing_0_c`, `gauge1_root_exx_0`, `gauge2_rib_exx_0`), `u_t (5,)` (`j_cmd_a_mm2_t`, `gamma_deg_t`, `tau_ext_nm_t`, `load_angle_deg_t`, `housing_temp_c_t`).
- **Outputs `y_t` & `log_sigma_t` `(8,)`:** `torque_mean_nm`, `omega_rpm`, `t_winding_peak_c`, `t_magnet_peak_c`, `magnet_b5_derated_t`, `tip_dynamic_disp_mm`, `fillet_dynamic_vm_mpa`, `gauge1_root_exx`.
- **Audited Laws:** Non-negative dynamic displacement & stress, winding/magnet thermal lower bound vs housing, zero-drive dissipative passivity, `j_cmd = 0` exact `gamma_deg` invariance, current-to-torque & copper-heating monotonicity, hot field-weakening demagnetization monotonicity, and `4130 < 6061-T6` tip compliance ordering.

### Door 3: `f08-ribbed-bracket` `2.2` (`ComponentSpec`)
- **System:** 3D CalculiX `C3D10` ribbed aerospace/robotics structural bracket (`29` inputs: `27` continuous + `2` discrete `[alloy_index, rib_count]`, `float32`) predicting `24` structural/modal/patch/strain outputs + `24` `log_sigma` channels (`gauge1_root_plate_exx_per_n` and `gauge2_rib_top_exx_per_n` added at `cols 22..23`).
- **Budgets:** `params <= 128 KiB`, `kit <= 4 KiB`, warm `forward <= 15.0 ms` CPU.
- **Audited Laws:** `G1–G5` finite/frequency/modal-order/nonnegative-stress/`[80, 600] Hz` patch band, `L1` linear load-map superposition (`cols [1, 20..23]`), `L2` triangle inequality (`cols [0, 2, 3, 19]`), `L3` modal load-map independence (`cols [4..16]`), `4130 < 6061-T6` static tip deflection, and damping monotonicity (`cols [0, 3]`).

### Door 4: `electric-motor-magnetics` `1.11` (`ComponentSpec`)
- **System:** Coupled 2D GetDP PMSM nonlinear magnetics + rotor/stator eddy loss + thermal network (`poles = 8, slots = 24`, all `20` continuous `float64` inputs including `speed_rpm [500, 6000]` and `housing_temp_c [25, 85]`) predicting `248` raw waveform/scalar outputs + `11` derived `log_sigma` channels.
- **Budgets:** `params <= 128 KiB`, `kit <= 4 KiB`, warm `forward <= 15.0 ms` CPU.
- **Audited Laws:** Positive & `J`-monotone mean torque, field-weakening torque decrease, `J = 0` zero-cogging-mean & exact `current_angle_deg` invariance, `magnet_b5_t >= magnet_min_b_t`, `speed_rpm` iron/magnet eddy loss monotonicity, `J` Joule-heating monotonicity, peak >= mean >= housing thermal hierarchy, and `limit_crossing_j` thermal headroom monotonicity.
