# SN116 `Carbon-JAX v3.2` Miner Migration Guide & Challenge Specifications

Bittensor Subnet 116 (`finney`, `netuid 116`) runs **`Carbon-JAX v3`** (`carbon.jax-v3.state.v1`, `trainer: "jax_v3"`): pure, $C^\infty$-smooth differentiable physics surrogates and causal state-space twins evaluated against sealed 3D PDE reference packs.

- **Starter Kit Index & 3-Command Quickstart:** [`kits/README.md`](kits/README.md)
- **Live Leaderboard & Validator Feeds:** `https://dashboard.carbonphysics.ai`
- **Complete 273-Code Refusal & Gate Failure Action Guide:** [`REFUSAL_CODES_V3.md`](REFUSAL_CODES_V3.md) (`python3 -B -m carbon.jax_exam_v3.cli explain-refusal <CODE>`)

---

## 1. Active Mainnet Doors (12 Live Challenges · `mainnet-winner-v18` Fixed Weights · `100` Tries/Day · `0.0125 TAO` Fee · `1` In-Flight/Hotkey)

| Door | Challenge ID & Version | Contract | Starter Kit | Public Spec & Training Data | Live Validator Endpoint |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | `ai-coldplate-nextstate-twin` `1.2` | `StateSpaceSpec` (`v3.2`) | [`kits/coldplate-twin-template-1.2/`](kits/coldplate-twin-template-1.2/) | [`kits/ai_coldplate_nextstate_twin_1_2/`](kits/ai_coldplate_nextstate_twin_1_2/) | `https://coldplate-1-2.carbonphysics.ai` |
| **2** | `sic-power-inverter-electrothermal-busbar` `1.0` | `ComponentSpec` (`v3.2`) | [`kits/sic-inverter-template-1.0/`](kits/sic-inverter-template-1.0/) | [`kits/sic-power-inverter-electrothermal-busbar-1.0/`](kits/sic-power-inverter-electrothermal-busbar-1.0/) | `https://sic-1-0.carbonphysics.ai` |
| **3** | `f08-ribbed-bracket` `2.3` | `ComponentSpec` (`v3.2`) | [`kits/rb-template-2.3/`](kits/rb-template-2.3/) | [`kits/f08_ribbed_bracket_2_3/`](kits/f08_ribbed_bracket_2_3/) | `https://rb-2-3.carbonphysics.ai` |
| **4** | `electric-motor-magnetics` `1.13` | `ComponentSpec` (`v3.2`) | [`kits/motor-template-1.13/`](kits/motor-template-1.13/) | [`kits/motor_1_13/`](kits/motor_1_13/) | `https://motor-1-13.carbonphysics.ai` |
| **5** | `bolted-flange-contact-fretting-mechanics` `1.0` | `ComponentSpec` (`v3.2`) | [`kits/flange-template-1.0/`](kits/flange-template-1.0/) | [`kits/bolted-flange-contact-fretting-mechanics-1.0/`](kits/bolted-flange-contact-fretting-mechanics-1.0/) | `https://flange-1-0.carbonphysics.ai` |
| **6** | `package-warpage-tim-mechanics` `1.1` | `ComponentSpec` (`v3.2`) | [`kits/package-warpage-tim-mechanics-template-1.1/`](kits/package-warpage-tim-mechanics-template-1.1/) | [`kits/package-warpage-tim-mechanics-1.1/`](kits/package-warpage-tim-mechanics-1.1/) | `https://warpage-1-1.carbonphysics.ai` |
| **7** | `strainwave-flexspline-mechanics` `1.0` | `ComponentSpec` (`v3.2`) | [`kits/strainwave-flexspline-mechanics-template-1.0/`](kits/strainwave-flexspline-mechanics-template-1.0/) | [`kits/strainwave-flexspline-mechanics-1.0/`](kits/strainwave-flexspline-mechanics-1.0/) | `https://flexspline-1-0.carbonphysics.ai` |
| **8** | `cycloidal-gear-tooth-elastohydrodynamic-contact` `1.0` | `ComponentSpec` (`v3.2`) | [`kits/cycloidal-template-1.0/`](kits/cycloidal-template-1.0/) | [`kits/cycloidal-gear-tooth-elastohydrodynamic-contact-1.0/`](kits/cycloidal-gear-tooth-elastohydrodynamic-contact-1.0/) | `https://cycloidal-1-0.carbonphysics.ai` |
| **9** | `qdd-active-notch-thermal-simplex-policy` `1.1` | `PolicySpec` (`v3.2`) | [`kits/qdd-policy-template-1.1/`](kits/qdd-policy-template-1.1/) | [`kits/qdd_active_notch_thermal_simplex_policy_1_1/`](kits/qdd_active_notch_thermal_simplex_policy_1_1/) | `https://qdd-policy-1-1.carbonphysics.ai` |
| **10** | `two-phase-microchannel-boiling-coldplate` `1.0` | `ComponentSpec` (`v3.2`) | [`kits/boiling-template-1.0/`](kits/boiling-template-1.0/) | [`kits/two-phase-microchannel-boiling-coldplate-1.0/`](kits/two-phase-microchannel-boiling-coldplate-1.0/) | `https://boiling-1-0.carbonphysics.ai` |
| **11** | `rack-cdu-manifold-uqd-maldistribution` `1.2` | `ComponentSpec` (`v3.2`) | [`kits/manifold-template-1.2/`](kits/manifold-template-1.2/) | [`kits/rack_cdu_manifold_uqd_maldistribution_1_2/`](kits/rack_cdu_manifold_uqd_maldistribution_1_2/) | `https://manifold-1-2.carbonphysics.ai` |
| **12** | `cross-roller-bearing-tilt-contact` `1.2` | `ComponentSpec` (`v3.2`) | [`kits/bearing-template-1.2/`](kits/bearing-template-1.2/) | [`kits/cross_roller_bearing_tilt_contact_1_2/`](kits/cross_roller_bearing_tilt_contact_1_2/) | `https://bearing-1-2.carbonphysics.ai` |

> **Sitting-King `Handover` & Unchanged Tokenomics:** SN116's 4-rung emission waterfall (Rung 1 Challenge Kings, Rung 2 Hold Bonus, Rung 3 Community Treasury Vault `UID 498/499`, Rung 4 Loyalty Vault `UID 250/251`, and `UID 0` burn) and winner decay schedules remain 100% unchanged. Sitting `Cold-Plate 1.1`, `Actuator 1.1`, `RB 2.2`, and `Motor 1.12` Kings remain payable under `mainnet-winner-v16` `Handover` until the first `1.2` / `2.0` / `2.3` / `1.13` King clears `0.050`.

---

## 2. The 3-Command Miner Workflow

Every `Carbon-JAX v3` submission begins as a pure-JAX recipe (`recipe_v3.py`):

```bash
# 1. Local non-short-circuiting audit (checks budgets, Smooth-Jaxpr ops, gradients, latency, physics laws & OOF trust)
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge ai-coldplate-nextstate-twin --version 1.2 \
  --kit kits/coldplate-twin-template-1.2

# 2. Train, verify & export portable Level-4 graph documents + frozen state locally
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli build-and-verify-kit \
  --spec-dir kits --challenge ai-coldplate-nextstate-twin --version 1.2 \
  --kit kits/coldplate-twin-template-1.2 --out-dir /tmp/coldplate12_out

# 3. Export or refresh the validator submission envelope (`recipe.json` + `source-envelope.json` + `submission/`)
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/dev/export_submission_envelope_v3.py \
  --challenge ai-coldplate-nextstate-twin --version 1.2 \
  --kit kits/coldplate-twin-template-1.2 --out-dir /tmp/coldplate12_submit --write-submission-dir
```

### Submitting to the Live SN116 Validator Door

Update to the latest `main` (`./scripts/install_miner.sh --update --network finney` for Control Center, or `git pull origin main` for CLI). Both **Control Center** (with all 8 active `finney` `netuid 116` `v3 / v3.2` doors pre-registered in `published_endpoints.json`) and the **1-command `scripts/submit_v3_mainnet.py` CLI** submit directly through your running `carbon-miner-signer`:

```bash
# Terminal 1 — keep your external signer running (never pass private keys to scripts):
carbon-miner-signer --wallet <WALLET_NAME> --hotkey <HOTKEY_NAME> --enable-fee-burns finney

# Terminal 2 — export & submit directly to any of the 8 live SN116 v3 / v3.2 doors:
CARBON_CHAIN_NETWORK=finney PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/submit_v3_mainnet.py \
  --hotkey <YOUR_REGISTERED_SS58_HOTKEY> \
  --challenge ai-coldplate-nextstate-twin --version 1.2 \
  --kit kits/coldplate-twin-template-1.2

# Check live door intake status & KOTH target (`to_beat`):
curl -fsSL https://coldplate-1-2.carbonphysics.ai/carbon/v1/construction/intake | python3 -m json.tool
curl -fsSL https://coldplate-1-2.carbonphysics.ai/carbon/v1/koth/ai-coldplate-nextstate-twin/v3 | python3 -m json.tool
```

> **Note on `/carbon/v1/construction/intake` fields:** Every SN116 direct receiver reports `"qualification": false, "reward": false, "score_pack": null` on its public transport metadata endpoint by design (identical to `v2` doors); official hidden-pack grading runs automatically post-build and `mainnet-winner-v16` (`wcycle116`) reads the door's `pool.sqlite3` directly for on-chain SN116 weights.

---

## 3. Exact Pure-JAX Function Contracts

Write **unbatched single-example** pure JAX (`auditor_v3` and `trainer_v3` apply `jax.jit(jax.vmap(...))` automatically).

### A. `ComponentSpec` (`f08-ribbed-bracket 2.2`, `electric-motor-magnetics 1.12`, `cowos-pinfin-jet-coldplate 1.1`, `package-warpage-tim-mechanics 1.1`, `strainwave-flexspline-mechanics 1.0`, `qdd-3d-endwinding-and-ac-slot-eddy 1.0`)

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

### B. `StateSpaceSpec` (`ai-coldplate-nextstate-twin 1.2`, `coupled-actuator-nextstate-twin 2.0`)

```python
def init(key: jax.Array, kit: Mapping[str, jax.Array]) -> dict[str, dict[str, jax.Array]]:
    return {"physics": {...}, "trust": {...}}

def init_state(
    params: Mapping[str, Any],
    theta: jax.Array,    # static hardware design vector, shape (d_theta,)
    obs_0: jax.Array,    # t=0 initial sensor telemetry, shape (d_obs0,)
    kit: Mapping[str, jax.Array],
) -> jax.Array:
    return z_0           # shape (d_z,), 1 <= d_z <= d_z_max (per challenge, see its Budgets line)

def step(
    params: Mapping[str, Any],
    z_t: jax.Array,      # current state, shape (d_z,)
    u_t: jax.Array,      # current exogenous drive/control at step t, shape (d_u,)
    theta: jax.Array,    # static hardware design vector, shape (d_theta,)
    kit: Mapping[str, jax.Array],
) -> tuple[jax.Array, jax.Array, jax.Array]:
    return z_next, y_t, log_sigma_t
```

### C. `PolicySpec` (`qdd-active-notch-thermal-simplex-policy 1.1`, `chiplet-qdeim-thermal-pump-policy 2.0`)

```python
def init(key: jax.Array, kit: Mapping[str, jax.Array]) -> dict[str, list[jax.Array]]:
    return {"physics": [...], "trust": [...]}

def init_policy(
    params: Mapping[str, Any],
    theta: jax.Array,    # plant hardware parameter vector, shape (d_theta,)
    obs_0: jax.Array,    # initial noisy sensor vector at t=0, shape (d_obs,)
    kit: Mapping[str, jax.Array],
) -> jax.Array:
    return h_0           # controller recurrent memory state, shape (d_h,), 1 <= d_h <= d_h_max

def act(
    params: Mapping[str, Any],
    h_t: jax.Array,      # recurrent controller state, shape (d_h,)
    obs_t: jax.Array,    # noisy closed-loop plant telemetry, shape (d_obs,)
    ref_t: jax.Array,    # exogenous command / power trajectory at step t, shape (d_ref,)
    theta: jax.Array,    # plant hardware parameter vector, shape (d_theta,)
    kit: Mapping[str, jax.Array],
) -> tuple[jax.Array, jax.Array, jax.Array]:
    return h_next, u_cmd_t, log_sigma_t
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
| Inline `float16` / `bfloat16` literal (`v3.2` Doors 1–8) | `v3_disallowed_fp16_const` | Keep constants in native `float64` (`<= 1,024 B` total) or read zero-cost `kit` tensors |
| Inline `>=2D` float matrix literal (`v3.2` Doors 1–8) | `v3_disallowed_2d_float_const` | Put trainable 2D matrices in `params["physics"]` or read 2D physical tables from `kit` |
| Unguarded `sqrt(x - c)` / denominator at `±15%` OOB (`v3.2` Doors 1–8) | `v3_oob_nonfinite` | Guard square roots and denominators smoothly (`jnp.sqrt(u * u + 1e-6)` or `softplus`) |

---

## 5. Scoring & King-of-the-Hill Rules

- **Zero-Panel Log-Headroom $F_1$ Score (`[0.000, 1.000]`):**
  Admitted `(stratum, class, output_j)` evaluation cells across hidden OOD regimes are scored on a bounded log-headroom scale in `[0.000, 1.000]` relative to simple baseline anchors.
- **First-Crown Minimum:** `0.050`.
- **Takeover Margin:** `+0.0086` above the sitting King's official score (`to_beat` on `/carbon/v1/koth/<challenge>/v3`).
- **Fair Quotas:** Build, Smooth-Jaxpr, allowlist, or physical-law refusals settle as **`REFUSED` / `RELEASED`** and consume **`0`** daily exam tries.

---

## 6. Challenge Specifications

### Door 1: `ai-coldplate-nextstate-twin` `1.2` (`StateSpaceSpec`, `server_cdu` Tier, `v3.2`)
- **System:** 50-step (`dt = 0.05 s`, `2.50 s`, `float64`) sub-advection 3D transient liquid-cooled AI microchannel cold plate with bowed-TIM contact inputs (`warpage_tim_contact_in`) and `4`-pin `Q-DEIM` virtual sensor pins (`kit["qdeim_4pin_xy_mm"]`).
- **Budgets (`v3.2`):** `max_nodes <= 800`, `float_const_bytes_max <= 1024`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `params <= 256 KiB`, `kit <= 4 KiB`, `1 <= d_z <= 24`, warm `step <= 2.5 ms` (`0.125 s` / trajectory) & `value_and_grad <= 50.0 ms` reference CPU.
- **Inputs:** `theta (12,)` (`channel_width_mm`, `fin_width_mm`, `channel_depth_mm`, `base_thickness_mm`, `tim_thickness_mm`, `header_area_ratio`, `ambient_rack_c`, `split_flow_topology` discrete at index `7`, `bolt_preload_n`, `fouling_skew`, `r_contact_mm2_k_w`, `corner_liftoff_fraction`), `obs_0 (5,)` (`t_edge_diode_0_c`, `t_inlet_0_c`, `t_outlet_0_c`, `delta_p_0_kpa`, `p_total_0_w`), `u_t (6,)` (`flow_lpm_t`, `inlet_c_t`, `p_rail0..3_w_t`).
- **Outputs `y_t` & `log_sigma_t` `(11,)`:** `t_junction_peak_c`, `t_die_mean_c`, `t_channel_margin_min_c`, `t_outlet_c`, `delta_p_kpa`, `p_leakage_w`, `dt_tim_bow_penalty_c`, `t_qdeim_pin0_c`, `t_qdeim_pin1_c`, `t_qdeim_pin2_c`, `t_qdeim_pin3_c`.
- **Typed MoE Ports:** `warpage_tim_contact_in`, `die_thermal_out`, `coolant_in`, `coolant_out`.
- **Audited Laws:** finite rollouts, `delta_p_kpa >= 0`, `p_leakage_w >= 0`, `dt_tim_bow_penalty_c >= 0`, coolant-flow (`1.0 -> 4.5 LPM`) junction cooling, `delta_p` & channel-margin monotonicity, rail-power (`8 -> 150 W/rail`) heating & margin monotonicity, `warpage_tim_contact_in` (`r_contact_mm2_k_w`, `corner_liftoff_fraction`) junction-heating & bow-penalty monotonicity, and every Q-DEIM pin `y[7..10]` at most `1.0 °C` above `t_junction_peak_c`.

### Door 2: `coupled-actuator-nextstate-twin` `2.0` (`StateSpaceSpec`, `embedded` Tier, `v3.2`)
- **System:** 64-step (`dt = 0.001 s` / `1,000 Hz`, `64 ms`, `float64`) coupled electromagnetic-thermal PM actuator, compliant QDD gear stage, and cantilevered ribbed mounting bracket resolving a nominal `~132.4 Hz` structural resonance and 3-axis mount reaction wrench under partial initial observability (`d_obs0 = 6 < d_y = 11`).
- **Budgets (`v3.2`):** `max_nodes <= 800`, `float_const_bytes_max <= 1024`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `params <= 128 KiB`, `kit <= 4 KiB`, `1 <= d_z <= 32`, warm `step <= 2.5 ms` (`0.160 s` / trajectory) & `value_and_grad <= 50.0 ms` reference CPU.
- **Inputs:** `theta (11,)` (`stator_stack_len_mm`, `airgap_nom_mm`, `winding_fill_factor`, `rib_thickness_mm`, `bracket_arm_len_mm`, `notch_radius_mm`, `qdd_gear_ratio`, `qdd_torsional_stiffness_scale`, `coolant_flow_lpm`, `pm_remanence_scale`, `mount_stiffness_kn_mm`), `obs_0 (6,)` (`theta_out_0_rad`, `omega_r_0_rad_s`, `t_endwinding_rtd_0_c`, `t_housing_ntc_0_c`, `torque_out_0_nm`, `tip_disp_0_mm`), `u_t (4,)` (`i_d_ref_a`, `i_q_ref_a`, `t_coolant_in_c`, `tau_load_nm`).
- **Outputs `y_t` & `log_sigma_t` `(11,)`:** `theta_out_rad`, `omega_r_rad_s`, `t_endwinding_rtd_c`, `t_housing_ntc_c`, `notch_strain_ue`, `tip_accel_mps2`, `torque_out_nm`, `v_emf_bus_v`, `f_mount_x_n`, `f_mount_z_n`, `m_mount_y_nm`.
- **Typed MoE Ports:** `stator_dq_in`, `stator_emf_out`, `actuator_thermal_out`, `mount_reaction_wrench_out`.
- **Audited Laws:** finite `(64, 64, 11)` rollouts, quiescent passivity (from rest with zero drive, `|omega_r_rad_s| <= 20` and `|torque_out_nm| <= 10`), Joule heating (`i_d = -10 A`, `i_q = +38 A` raises `t_endwinding_rtd_c` above quiescent by step `64`), and bilateral velocity, torque & `m_mount_y_nm` polarity under `i_q = +26 A` vs `-26 A`.

### Door 3: `f08-ribbed-bracket` `2.3` (`ComponentSpec`, `v3.2`, `float64`)
- **System:** 3D locking-free `B-bar`/`ANS` `float64` cantilevered ribbed structural bracket (`31` inputs: `29` continuous + `2` discrete `[alloy_index, rib_count]` at `[7, 28]`, adding `29: mount_moment_my_nm [-65, 65] N*m` and `30: mount_shear_fx_n [-45, 45] N` aligned with `Actuator 2.0`'s hub reaction wrench) predicting `24` structural/modal/FRF/patch/strain outputs + `24` `log_sigma` channels in `float64`.
- **Budgets (`v3.2`):** `max_nodes <= 800`, `float_const_bytes_max <= 1024`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `params <= 128 KiB`, `kit <= 4 KiB`, warm `forward <= 2.5 ms` (`CEILING_SECONDS = 0.0025 s`, `SOLVER_SECONDS = 2400 s`).
- **Typed MoE Ports:** `actuator_hub_wrench_in`, `bracket_structural_wrench_out`.
- **Audited Laws:** `G1–G5` finite/frequency/modal-order/nonnegative-stress/`[80, 600] Hz` patch band, `L1` affine load-map superposition (`cols [1, 20..23]`) plus off-axis hub moment (`±55 N*m`) & shear (`±40 N`) `G1` (`col 22`) strain coupling, `L2` triangle convexity (`cols [0, 2, 3, 19]`), `L3` modal load- & wrench-independence (`cols [4..16]`), `4130 < 6061-T6` stiffness at zero external wrench, and damping monotonicity (`cols [0, 3]`).

### Door 4: `electric-motor-magnetics` `1.13` (`ComponentSpec`, `v3.2`, `float64`)
- **System:** Coupled 4-physics `8`-pole / `24`-slot nonlinear M19 saturating PM motor magnetics + strand-resolved complex Helmholtz AC eddy loss + 2D `(r, z)` axisymmetric Maxwell-Garnett voided potted overhang thermal PDE (`26` continuous `float64` inputs: `24` Motor 1.12 inputs plus `24: overhang_len_mm [8.0, 26.0]` and `25: endturn_void_fraction [0.02, 0.28]` aligned with Door 8 `QDD End-Winding & Eddy 1.0`) predicting `251` waveform/scalar outputs + `14` derived `log_sigma` channels.
- **Budgets (`v3.2`):** `max_nodes <= 900`, `float_const_bytes_max <= 1024`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `params <= 128 KiB`, `kit <= 4 KiB`, warm `forward <= 2.5 ms` (`CEILING_SECONDS = 0.0025 s`, `SOLVER_SECONDS = 2700 s`).
- **Typed MoE Ports:** `em_drive_in`, `em_torque_flux_out`, `thermal_boundary_in`, `thermal_hotspot_out`.
- **Audited Laws:** All Motor 1.12 laws (`J = 0` zero-cogging & exact `current_angle_deg` invariance, `J`-monotone torque & Joule heating, field-weakening torque decrease, `magnet_b5_t >= magnet_min_b_t`, `speed_rpm` loss & `k_ac_slot_eddy_ratio >= 1.0` monotonicity, `strand_height_mm` eddy monotonicity, `potting_k_w_mk` cooling, and `0.5 <= torque_axial_fringing_factor <= 1.0` stack monotonicity) plus `overhang_len_mm` (`9 -> 25 mm`) and `endturn_void_fraction` (`0.03 -> 0.26`) `t_endwinding_peak_c` heating & `limit_crossing_j` thermal-limit monotonicity.

### Door 5: `bolted-flange-contact-fretting-mechanics` `1.0` (`ComponentSpec`, `v3.2`, `float64`)
- **System:** 2-step nonlinear geometric 3D `CalculiX C3D10` bolted-flange joint under preload scatter, differential thermal expansion, flatness crown, axial load, bending moment, and cyclic transverse shear coupled with Cattaneo-Mindlin micro-slip fretting and 4-pin exterior strain `Q-DEIM` (`17` continuous + `1` discrete `flange_alloy_gasket_disc` at index `17` -> `16` outputs + `16` `log_sigma`).
- **Budgets (`v3.2`):** `max_nodes <= 800`, `float_const_bytes_max <= 1024`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `params <= 128 KiB`, `kit <= 4 KiB`, warm `forward <= 2.5 ms` (`CEILING_SECONDS = 0.0025 s`, `SOLVER_SECONDS = 2400 s`).
- **Typed MoE Ports:** `joint_wrench_in`, `thermal_clamp_in`, `flange_compliance_out`, `qdeim_strain_out`.
- **Audited Laws:** `prying_force_ratio > 1`, `0 < contact_area_retained_frac <= 1`, strict positivity, bending moment & axial load liftoff/stress/contact/fatigue laws, bolt preload clamping, cyclic shear fretting dissipation & preload-loss laws, and flange thickness stiffness/prying laws.

### Door 6: `package-warpage-tim-mechanics` `1.1` (`ComponentSpec`, `v3.2`)
- **System:** Coupled thermo-mechanical CoWoS silicon/substrate/copper-cold-plate warpage and nonlinear Winkler compliant TIM bondline compression with localized micro-void degradation (`11` continuous `float64` inputs -> `12` `float64` outputs + `12` `log_sigma` channels, including `bow_edge_mid_um` and `blt_quadrant_skew_um`).
- **Budgets (`v3.2`):** `max_nodes <= 800`, `float_const_bytes_max <= 1024`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `params <= 128 KiB`, `kit <= 4 KiB` (`96 B`), warm `forward <= 2.5 ms` & `value_and_grad <= 50.0 ms` reference CPU.
- **Typed MoE Ports:** `die_heat_in`, `tim_contact_out` (unit-matched to Door 5 `die_thermal_in` via `r_contact_k_m2_w`), `clamp_wrench_in`, `warpage_wrench_out`.
- **Audited Laws:** Positivity, `0 <= corner_liftoff_fraction <= 1`, `r_tim_hotspot_k_m2_w >= r_tim_eff_k_m2_w > 0`, bolt-preload BLT compression & TIM resistance drop, `delta_t_operating_c` warpage/stress rise, and TIM void/conductivity monotonicity.

### Door 7: `strainwave-flexspline-mechanics` `1.0` (`ComponentSpec`, `v3.2`)
- **System:** Cylindrical cup orthotropic harmonic-drive flexspline shell buckling, circular-spline tooth contact stiffness, overturning tilt moment, bore ovalization, Crossland multiaxial fatigue, and hysteresis loss (`9` continuous `float64` inputs + `1` discrete `steel_grade_index in {0, 1, 2}` indexing `kit["flex_steel_table"]` -> `10` `float64` outputs + `10` `log_sigma` channels).
- **Budgets (`v3.2`):** `max_nodes <= 800`, `float_const_bytes_max <= 1024`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `params <= 128 KiB`, `kit <= 4 KiB` (`96 B`), warm `forward <= 2.5 ms` & `value_and_grad <= 50.0 ms` reference CPU.
- **Typed MoE Ports:** `wavegen_wrench_in`, `flexspline_wrench_out` (6-channel SI `mechanical_wrench`), `hysteresis_thermal_out`.
- **Audited Laws:** Strict positivity across all 10 outputs, torque loading buckling/fatigue drop & windup/stress rise, wall-thickness torsional stiffness & buckling rise, and wave-generator cam radial deflection strain/load/stress monotonicity.

### Door 8: `cycloidal-gear-tooth-elastohydrodynamic-contact` `1.0` (`ComponentSpec`, `v3.2`)
- **System:** Coupled 3D-sliced multi-tooth cycloid-pin unilateral Signorini contact + 2D starved thermal-elastohydrodynamic (TEHD) Reynolds + Greenwood-Williamson mixed lubrication + conjugate energy + Boussinesq subsurface shear (`17` continuous `float64` inputs + `1` discrete `steel_lube_class_disc in {0, 1, 2}` indexing `kit["cycloid_steel_lube_table"]` -> `16` `float64` outputs + `16` `log_sigma` channels, including 4 exterior Q-DEIM flange virtual sensors). *(Replaces retired `qdd-3d-endwinding-and-ac-slot-eddy 1.0` as Door 8; that challenge is not on the current weights schedule, so its last King no longer earns.)*
- **Budgets (`v3.2`):** `max_nodes <= 800`, `float_const_bytes_max <= 1024`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `params <= 128 KiB`, `kit <= 4 KiB` (`544 B`), warm `forward <= 2.5 ms` (`CEILING_SECONDS = 0.0025 s`, `SOLVER_SECONDS = 2400 s`).
- **Typed MoE Ports:** `em_drive_wrench_in`, `bearing_tilt_thermal_in`, `reducer_joint_sensor_out`, `housing_thermal_out`.
- **Audited Laws:** Strict positivity across positive channels (`0 < asperity_load_share_frac < 1`, `flash_contact_peak_temp_c > max(20.0, housing_bulk_temp_c)`), torque/shock pressure/shear/temp/strain rise & fatigue/survival drop, speed/viscosity film & lambda rise & asperity drop, roughness mixed-lubrication derating, meniscus starvation film drop & heating, housing bulk thermal rise, overturning tilt pressure/shear rise, pin pitch error ripple rise, and housing stiffness torsion monotonicity.

### Retired Reference — `qdd-3d-endwinding-and-ac-slot-eddy` `1.0` (`ComponentSpec`, `v3.2`)
- **System:** Two-stage coupled QDD stator 2D harmonic AC slot Helmholtz eddy-current loss ($k_{\text{AC}}$ under fundamental + PWM ripple) and 3D potted overhang thermal conduction (`11` continuous `float64` inputs -> `18` `float64` outputs + `18` `log_sigma` channels, including `8` circumferential/axial overhang & slot-crown thermal modes).
- **Budgets (`v3.2`):** `max_nodes <= 800`, `float_const_bytes_max <= 1024`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `params <= 128 KiB`, `kit <= 4 KiB` (`56 B`), warm `forward <= 2.5 ms` & `value_and_grad <= 50.0 ms` reference CPU.
- **Typed MoE Ports:** `phase_drive_in`, `slot_ac_em_out` (7-channel `electromagnetic`), `endwinding_thermal_out`.
- **Audited Laws:** `k_ac_loss_ratio >= 1.0`, `p_cu_ac_total_w >= p_cu_dc_w > 0`, `t_endwinding_peak_c >= t_active_slot_mean_c >= housing_temp_c`, `0 < axial_housing_heat_fraction < 1`, `0.5 <= torque_axial_fringing_factor <= 1.0`, frequency skin/proximity loss & temperature rise, potting conductivity cooling, and current-density Joule heating monotonicity.

### Offline-Fitted Constants (`init` vs `forward`/`step`) & `v16` King Carry-Over Rules
- **Validator From-Scratch Rebuild (`B5`):** Every `Carbon-JAX v3` submission is lowered to portable Level-4 JSON graphs and **re-initialized from scratch** on the validator (`0.05 * normal` for `physics` leaves, `-3.0` for `trust` 1D biases) before `train_v3` runs on the official public `train.npz`. Pre-fitted weights placed inside `init()` are discarded at Level-4 rebuild, and `init()` must not index `kit[...]`. Trainable capacity belongs in `params` (`<= 131,072 B` on `component`/`embedded`, `<= 262,144 B` on `server_cdu`), while small fixed analytical/physical constants in `forward()`/`init_state()`/`step()` must fit within **`<= 1,024 B`** (`float64`-only, 1D-only) across all 8 `v3.2` Doors 1–8 (or read zero-cost published `kit` tensors).
- **King Carry-Over Across Version Upgrades (`mainnet-winner-v16` `Handover`):** When a challenge rotates to a new version (`Cold-Plate 1.1 -> 1.2`, `Actuator 1.1 -> 2.0`, `Ribbed Bracket 2.2 -> 2.3`, `Motor 1.12 -> 1.13`), the sitting King on the closing version **continues earning its share of the challenge emission (weighted by the `mainnet-winner-v18` fixed 12-door emission schedule)** via `Handover` until the first eligible challenger crowns on the new version door (`total_score` strictly above `0.05` with all admission gates passed). Previous-version graphs are not auto-ported onto the new board because physical input/output dimensions expanded (`e.g. 24 -> 26 inputs on Motor 1.13 and 29 -> 31 inputs on Ribbed Bracket 2.3`). Unspent submission-fee retry credits (`CREDIT_AVAILABLE`) automatically carry across versions of the same `challenge_id` for the same hotkey. Nothing from the paused Cooling Policy 1.0/1.1 carries over; Cooling 2.0 starts with no king.
