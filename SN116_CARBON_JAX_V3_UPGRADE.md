# SN116 `Carbon-JAX v3` Miner Migration Guide & Challenge Specifications

Bittensor Subnet 116 (`finney`, `netuid 116`) runs **`Carbon-JAX v3`** (`carbon.jax-v3.state.v1`, `trainer: "jax_v3"`): pure, $C^\infty$-smooth differentiable physics surrogates and causal state-space twins evaluated against sealed 3D PDE reference packs.

- **Starter Kit Index & 3-Command Quickstart:** [`kits/README.md`](kits/README.md)
- **Live Leaderboard & Validator Feeds:** `https://dashboard.carbonphysics.ai`
- **Complete 264-Code Refusal & Gate Failure Action Guide:** [`REFUSAL_CODES_V3.md`](REFUSAL_CODES_V3.md) (`python3 -B -m carbon.jax_exam_v3.cli explain-refusal <CODE>`)

---

## 1. Active Mainnet Doors (`1/4` = `25.00%` Base Slot Each)

| Door | Challenge ID & Version | Contract | Starter Kit | Public Spec & Training Data | Live Validator Endpoint |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | `ai-coldplate-nextstate-twin` `1.1` | `StateSpaceSpec` | [`kits/coldplate-twin-template-1.1/`](kits/coldplate-twin-template-1.1/) | [`kits/ai_coldplate_nextstate_twin_1_1/`](kits/ai_coldplate_nextstate_twin_1_1/) | `https://coldplate-1-1.carbonphysics.ai` |
| **2** | `coupled-actuator-nextstate-twin` `1.1` | `StateSpaceSpec` | [`kits/actuator-twin-template-1.1/`](kits/actuator-twin-template-1.1/) | [`kits/coupled_actuator_nextstate_twin_1_1/`](kits/coupled_actuator_nextstate_twin_1_1/) | `https://actuator-1-1.carbonphysics.ai` |
| **3** | `f08-ribbed-bracket` `2.2` | `ComponentSpec` | [`kits/rb-template-2.2/`](kits/rb-template-2.2/) | [`kits/f08_ribbed_bracket_2_2/`](kits/f08_ribbed_bracket_2_2/) | `https://rb-2-2.carbonphysics.ai` |
| **4** | `electric-motor-magnetics` `1.12` | `ComponentSpec` | [`kits/motor-template-1.12/`](kits/motor-template-1.12/) | [`kits/motor_1_12/`](kits/motor_1_12/) | `https://motor-1-12.carbonphysics.ai` |

> **Sitting-King `Handover` & Unchanged Tokenomics:** SN116's 4-rung emission waterfall (Rung 1 Challenge Kings, Rung 2 Hold Bonus, Rung 3 Community Treasury Vault `UID 498/499`, Rung 4 Loyalty Vault `UID 250/251`, and `UID 0` burn) and winner decay schedules remain 100% unchanged. Sitting `Cold-Plate 1.0`, `Actuator 1.0`, `Motor 1.11`, and `RB 2.1` Kings remain payable under `mainnet-winner-v13` `Handover` until the first `1.1` / `1.12` / `2.2` King clears `0.050`.

---

## 2. The 3-Command Miner Workflow

Every `Carbon-JAX v3` submission begins as a pure-JAX recipe (`recipe_v3.py`):

```bash
# 1. Local non-short-circuiting audit (checks budgets, Smooth-Jaxpr ops, gradients, latency, physics laws & OOF trust)
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge ai-coldplate-nextstate-twin --version 1.1 \
  --kit kits/coldplate-twin-template-1.1

# 2. Train, verify & export portable Level-4 graph documents + frozen state locally
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli build-and-verify-kit \
  --spec-dir kits --challenge ai-coldplate-nextstate-twin --version 1.1 \
  --kit kits/coldplate-twin-template-1.1 --out-dir /tmp/coldplate11_out

# 3. Export or refresh the validator submission envelope (`recipe.json` + `source-envelope.json` + `submission/`)
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/dev/export_submission_envelope_v3.py \
  --challenge ai-coldplate-nextstate-twin --version 1.1 \
  --kit kits/coldplate-twin-template-1.1 --out-dir /tmp/coldplate11_submit --write-submission-dir
```

### Submitting to the Live SN116 Validator Door

Update to the latest `main` (`./scripts/install_miner.sh --update --network finney` for Control Center, or `git pull origin main` for CLI). Both **Control Center** (with all 4 `finney` `netuid 116` `v3` doors pre-registered in `published_endpoints.json`) and the **1-command `scripts/submit_v3_mainnet.py` CLI** submit directly through your running `carbon-miner-signer`:

```bash
# Terminal 1 — keep your external signer running (never pass private keys to scripts):
carbon-miner-signer --wallet <WALLET_NAME> --hotkey <HOTKEY_NAME> --enable-fee-burns finney

# Terminal 2 — export & submit directly to any of the 4 live SN116 v3 doors:
CARBON_CHAIN_NETWORK=finney PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/submit_v3_mainnet.py \
  --hotkey <YOUR_REGISTERED_SS58_HOTKEY> \
  --challenge ai-coldplate-nextstate-twin --version 1.1 \
  --kit kits/coldplate-twin-template-1.1

# Check live door intake status & KOTH target (`to_beat`):
curl -fsSL https://coldplate-1-1.carbonphysics.ai/carbon/v1/construction/intake | python3 -m json.tool
curl -fsSL https://coldplate-1-1.carbonphysics.ai/carbon/v1/koth/ai-coldplate-nextstate-twin/v3 | python3 -m json.tool
```

> **Note on `/carbon/v1/construction/intake` fields:** Every SN116 direct receiver reports `"qualification": false, "reward": false, "score_pack": null` on its public transport metadata endpoint by design (identical to `v2` doors); official hidden-pack grading runs automatically post-build and `mainnet-winner-v13` (`wcycle116`) reads the door's `pool.sqlite3` directly for on-chain SN116 weights.

---

## 3. Exact Pure-JAX Function Contracts

Write **unbatched single-example** pure JAX (`auditor_v3` and `trainer_v3` apply `jax.jit(jax.vmap(...))` automatically).

### A. `ComponentSpec` (`f08-ribbed-bracket 2.2`, `electric-motor-magnetics 1.12`)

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

### B. `StateSpaceSpec` (`ai-coldplate-nextstate-twin 1.1`, `coupled-actuator-nextstate-twin 1.1`)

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
  Admitted `(stratum, class, output_j)` evaluation cells across hidden OOD regimes are scored on a bounded log-headroom scale in `[0.000, 1.000]` relative to simple baseline anchors.
- **First-Crown Minimum:** `0.050` (public starter kits score `~0.141 – 0.229`, leaving `>77%` of the `[0.000, 1.000]` scoreboard open).
- **Takeover Margin:** `+0.0086` above the sitting King's official score (`to_beat` on `/carbon/v1/koth/<challenge>/v3`).
- **Fair Quotas:** Build, Smooth-Jaxpr, allowlist, or physical-law refusals settle as **`REFUSED` / `RELEASED`** and consume **`0`** daily exam tries.

---

## 6. Challenge Specifications

### Door 1: `ai-coldplate-nextstate-twin` `1.1` (`StateSpaceSpec`, `server_cdu` Tier)
- **System:** 50-step (`dt = 0.10 s`, `5.0 s`, `float64`) coupled 3D transient liquid-cooled AI microchannel cold plate (`20×20 mm` 4-rail silicon die + perimeter diode at `(16.0, 0.0) mm` on a `35×35 mm` copper cold plate, capturing header/channel flow distribution, clamping-dependent TIM interface resistance, and temperature-dependent die leakage).
- **Budgets:** `max_nodes <= 1000`, `params <= 256 KiB`, `kit <= 4 KiB`, `1 <= d_z <= 24`, warm `step <= 3.1 ms` & `value_and_grad <= 50.0 ms` reference CPU.
- **Inputs:** `theta (10,)` (`channel_width_mm`, `fin_width_mm`, `channel_depth_mm`, `base_thickness_mm`, `tim_thickness_mm`, `header_area_ratio`, `ambient_rack_c`, `split_flow_topology`, `bolt_preload_n`, `fouling_skew`), `obs_0 (5,)` (`t_edge_diode_0_c`, `t_inlet_0_c`, `t_outlet_0_c`, `delta_p_0_kpa`, `p_total_0_w`), `u_t (6,)` (`flow_lpm_t`, `inlet_c_t`, `p_rail0..3_w_t`).
- **Outputs `y_t` & `log_sigma_t` `(8,)`:** `t_junction_peak_c`, `t_die_mean_c`, `t_channel_margin_min_c`, `t_outlet_c`, `delta_p_kpa`, `p_leakage_w`, `dt_tim_bow_penalty_c`, `t_edge_diode_c`.
- **Typed MoE Ports:** `die_thermal_in`, `die_thermal_out`, `coolant_in`, `coolant_out`.
- **Audited Laws:** `delta_p_kpa >= 0`, `p_leakage_w >= 0`, `dt_tim_bow_penalty_c >= 0`, `t_junction_peak_c >= t_die_mean_c`, idle dissipative relaxation from `85 °C`, coolant-flow monotonicity (raises `delta_p` & `t_channel_margin_min_c`, cools `t_outlet_c` & `t_junction_peak_c`), rail-heating monotonicity, `split_flow_topology = 1 < 0` pressure drop, and `600 N < 170 N` bolt-preload TIM bow & junction cooling.

### Door 2: `coupled-actuator-nextstate-twin` `1.1` (`StateSpaceSpec`, `embedded` Tier)
- **System:** 50-step (`dt = 0.10 s`, `5.0 s`, `float64`) coupled electromagnetic-thermal PM actuator, compliant QDD gear stage, and cantilevered ribbed mounting bracket with active cooling jacket and relief notch under partial initial observability (`d_obs0 = 5 < d_y = 8`).
- **Budgets:** `max_nodes <= 1000`, `params <= 128 KiB`, `kit <= 4 KiB` (`240 B`), `1 <= d_z <= 64`, warm `step <= 3.1 ms` & `value_and_grad <= 50.0 ms` reference CPU.
- **Inputs:** `theta (10,)` (`stator_stack_len_mm`, `airgap_nom_mm`, `winding_fill_factor`, `rib_thickness_mm`, `bracket_arm_len_mm`, `notch_radius_mm`, `qdd_gear_ratio`, `qdd_torsional_stiffness_scale`, `coolant_flow_lpm`, `pm_remanence_scale`), `obs_0 (5,)` (`theta_out_0_rad`, `omega_r_0_rad_s`, `t_endwinding_rtd_0_c`, `t_housing_ntc_0_c`, `torque_out_0_nm`), `u_t (4,)` (`i_d_ref_a`, `i_q_ref_a`, `t_coolant_in_c`, `tau_load_nm`).
- **Outputs `y_t` & `log_sigma_t` `(8,)`:** `theta_out_rad`, `omega_r_rad_s`, `t_endwinding_rtd_c`, `t_housing_ntc_c`, `notch_strain_ue`, `tip_accel_mps2`, `torque_out_nm`, `v_emf_bus_v`.
- **Typed MoE Ports (6):** `stator_dq_in`, `stator_emf_out`, `jacket_coolant_in`, `actuator_thermal_out`, `output_shaft_wrench_in`, `output_shaft_mechanics_out`.
- **Audited Laws:** Quiescent zero-drive passivity (`i_d = i_q = tau_load = 0`), sustained `|i_q|` thermal heating monotonicity on end-winding RTD & housing NTC, `±i_q` torque & velocity sign polarity, and active strain / bus EMF / `Delta theta_out / dt` kinematic gear-ratio consistency.

### Door 3: `f08-ribbed-bracket` `2.2` (`ComponentSpec`)
- **System:** 3D CalculiX `C3D10` ribbed aerospace/robotics structural bracket (`29` inputs: `27` continuous + `2` discrete `[alloy_index, rib_count]`, `float32`) predicting `24` structural/modal/patch/strain outputs + `24` `log_sigma` channels (`gauge1_root_plate_exx_per_n` and `gauge2_rib_top_exx_per_n` added at `cols 22..23`).
- **Budgets:** `params <= 128 KiB`, `kit <= 4 KiB`, warm `forward <= 15.0 ms` CPU.
- **Audited Laws:** `G1–G5` finite/frequency/modal-order/nonnegative-stress/`[80, 600] Hz` patch band, `L1` linear load-map superposition (`cols [1, 20..23]`), `L2` triangle inequality (`cols [0, 2, 3, 19]`), `L3` modal load-map independence (`cols [4..16]`), `4130 < 6061-T6` static tip deflection, and damping monotonicity (`cols [0, 3]`).

### Door 4: `electric-motor-magnetics` `1.12` (`ComponentSpec`)
- **System:** Coupled nonlinear `8`-pole / `24`-slot PM motor magnetics + high-frequency AC slot copper eddy loss + finite-stack axial fringing + end-winding hotspot thermal coupling (`24` continuous `float64` inputs: `20` Motor 1.11 inputs with `speed_rpm` widened to `[500, 12000]` and `magnet_br_scale_1..8` widened to `[0.75, 1.05]`, plus `stack_length_mm [15, 60]`, `strand_height_mm [0.6, 2.4]`, `potting_k_w_mk [0.08, 2.60]`, and `pwm_freq_khz [8, 32]`) predicting `251` raw waveform/scalar outputs (`248` Motor 1.11 outputs + `k_ac_slot_eddy_ratio`, `t_endwinding_peak_c`, `torque_axial_fringing_factor`) + `14` derived `log_sigma` channels.
- **Budgets:** `max_nodes <= 1200`, `params <= 128 KiB`, `kit <= 4 KiB` (`576 B`), warm `forward <= 15.0 ms` reference CPU.
- **Typed MoE Ports:** `em_drive_in`, `em_torque_flux_out`, `thermal_boundary_in`, `thermal_hotspot_out`.
- **Audited Laws:** All Motor 1.11 laws (`J = 0` zero-cogging mean & exact `current_angle_deg` invariance, `J`-monotone torque & Joule heating, field-weakening torque decrease, `magnet_b5_t >= magnet_min_b_t`, `speed_rpm` iron/magnet loss monotonicity, peak >= mean >= housing thermal hierarchy, `limit_crossing_j` headroom) plus `k_ac_slot_eddy_ratio >= 1.0` increasing with `speed_rpm` & `strand_height_mm`, `t_endwinding_peak_c >= winding_temp_c` decreasing with `potting_k_w_mk`, and `0.5 <= torque_axial_fringing_factor <= 1.0` increasing with `stack_length_mm`.

### Offline-Fitted Constants (`init` vs `forward`/`step`) & `v13` King Carry-Over Rules
- **Validator From-Scratch Rebuild (`B5`):** Every `Carbon-JAX v3` submission is lowered to portable Level-4 JSON graphs and **re-initialized from scratch** on the validator (`0.05 * normal` for `physics` leaves, `-3.0` for `trust` 1D biases) before `train_v3` runs on the official public `train.npz`. Pre-fitted weights placed inside `init()` are discarded at Level-4 rebuild, and `init()` must not index `kit[...]`. Trainable capacity belongs in `params` (`<= 131,072 B` on `component`/`embedded`, `<= 262,144 B` on `server_cdu`), while small fixed analytical/physical constants in `forward()`/`init_state()`/`step()` must fit within the `<= 8,192 B` inline float constant budget (charged at the exam's native float precision: `8 B`/value = `1,024` floats max on `float64` exams, `4 B`/value = `2,048` floats max on `float32` RB 2.2, inline literal arrays and all graphs included) (or read zero-cost published `kit` tensors).
- **King Carry-Over Across Version Upgrades (`mainnet-winner-v13` `Handover`):** When a challenge rotates to a new version (`Cold-Plate 1.0 -> 1.1`, `Actuator 1.0 -> 1.1`, `Motor 1.11 -> 1.12`), the sitting King on the closing version **continues earning its `25%` emission slot** via `Handover` until the first eligible challenger crowns on the new version door (`total_score >= 0.050` with all admission gates passed). Previous-version graphs are not auto-ported onto the new board because physical input/output dimensions expanded (`e.g. 20 -> 24 inputs and 248 -> 251 outputs on Motor 1.12`). Unspent submission-fee retry credits (`CREDIT_AVAILABLE`) automatically carry across versions of the same `challenge_id` for the same hotkey.
