# SN116 `Carbon-JAX v3.2` Miner Migration Guide & Challenge Specifications

Bittensor Subnet 116 (`finney`, `netuid 116`) runs **`Carbon-JAX v3`** (`carbon.jax-v3.state.v1`, `trainer: "jax_v3"`): pure, $C^\infty$-smooth differentiable physics surrogates and causal state-space twins evaluated against sealed 3D PDE reference packs.

- **Starter Kit Index & 3-Command Quickstart:** [`kits/README.md`](kits/README.md)
- **Live Leaderboard & Validator Feeds:** `https://dashboard.carbonphysics.ai`
- **Complete 275-Code Refusal & Gate Failure Action Guide:** [`REFUSAL_CODES_V3.md`](REFUSAL_CODES_V3.md) (`python3 -B -m carbon.jax_exam_v3.cli explain-refusal <CODE>`)

---

## 1. Active Mainnet Doors (12 Live Challenges · Weights Re-Set Daily · `100` Tries/Day · `2.25 Gamma` or `0.0125 TAO` Fee · `1` In-Flight/Hotkey)

| Door | Challenge ID & Version | Contract | Starter Kit | Public Spec & Training Data | Live Validator Endpoint |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | `high-speed-centrifugal-refrigerant-impeller` `1.0` | `ComponentSpec` (`v3.2`) | [`kits/impeller-template-1.0/`](kits/impeller-template-1.0/) | [`kits/high-speed-centrifugal-refrigerant-impeller-1.0/`](kits/high-speed-centrifugal-refrigerant-impeller-1.0/) | `https://impeller-1-0.carbonphysics.ai` |
| **2** | `sintered-ag-sic-die-attach-delamination` `1.0` | `ComponentSpec` (`v3.2`) | [`kits/agdie-template-1.0/`](kits/agdie-template-1.0/) | [`kits/sintered-ag-sic-die-attach-delamination-1.0/`](kits/sintered-ag-sic-die-attach-delamination-1.0/) | `https://agdie-1-0.carbonphysics.ai` |
| **3** | `dripless-quick-disconnect-poppet-cavitation` `1.0` | `ComponentSpec` (`v3.2`) | [`kits/uqd-template-1.0/`](kits/uqd-template-1.0/) | [`kits/dripless-quick-disconnect-poppet-cavitation-1.0/`](kits/dripless-quick-disconnect-poppet-cavitation-1.0/) | `https://uqd-1-0.carbonphysics.ai` |
| **4** | `thermo-elastic-wafer-chuck-and-laser-optics` `1.0` | `ComponentSpec` (`v3.2`) | [`kits/chuck-template-1.0/`](kits/chuck-template-1.0/) | [`kits/thermo-elastic-wafer-chuck-and-laser-optics-1.0/`](kits/thermo-elastic-wafer-chuck-and-laser-optics-1.0/) | `https://chuck-1-0.carbonphysics.ai` |
| **5** | `bolted-flange-contact-fretting-mechanics` `1.0` | `ComponentSpec` (`v3.2`) | [`kits/flange-template-1.0/`](kits/flange-template-1.0/) | [`kits/bolted-flange-contact-fretting-mechanics-1.0/`](kits/bolted-flange-contact-fretting-mechanics-1.0/) | `https://flange-1-0.carbonphysics.ai` |
| **6** | `package-warpage-tim-mechanics` `1.1` | `ComponentSpec` (`v3.2`) | [`kits/package-warpage-tim-mechanics-template-1.1/`](kits/package-warpage-tim-mechanics-template-1.1/) | [`kits/package-warpage-tim-mechanics-1.1/`](kits/package-warpage-tim-mechanics-1.1/) | `https://warpage-1-1.carbonphysics.ai` |
| **7** | `evtol-dclink-film-capacitor-ripple-thermal` `1.1` | `ComponentSpec` (`v3.2`) | [`kits/dclink-template-1.1/`](kits/dclink-template-1.1/) | [`kits/evtol-dclink-film-capacitor-ripple-thermal-1.1/`](kits/evtol-dclink-film-capacitor-ripple-thermal-1.1/) | `https://dclink-1-1.carbonphysics.ai` |
| **8** | `cycloidal-gear-tooth-elastohydrodynamic-contact` `1.0` | `ComponentSpec` (`v3.2`) | [`kits/cycloidal-template-1.0/`](kits/cycloidal-template-1.0/) | [`kits/cycloidal-gear-tooth-elastohydrodynamic-contact-1.0/`](kits/cycloidal-gear-tooth-elastohydrodynamic-contact-1.0/) | `https://cycloidal-1-0.carbonphysics.ai` |
| **9** | `two-phase-vapor-chamber-wick-spreader` `1.0` | `ComponentSpec` (`v3.2`) | [`kits/vapor-template-1.0/`](kits/vapor-template-1.0/) | [`kits/two-phase-vapor-chamber-wick-spreader-1.0/`](kits/two-phase-vapor-chamber-wick-spreader-1.0/) | `https://vapor-1-0.carbonphysics.ai` |
| **10** | `two-phase-microchannel-boiling-coldplate` `1.0` | `ComponentSpec` (`v3.2`) | [`kits/boiling-template-1.0/`](kits/boiling-template-1.0/) | [`kits/two-phase-microchannel-boiling-coldplate-1.0/`](kits/two-phase-microchannel-boiling-coldplate-1.0/) | `https://boiling-1-0.carbonphysics.ai` |
| **11** | `rack-cdu-manifold-uqd-maldistribution` `1.2` | `ComponentSpec` (`v3.2`) | [`kits/manifold-template-1.2/`](kits/manifold-template-1.2/) | [`kits/rack_cdu_manifold_uqd_maldistribution_1_2/`](kits/rack_cdu_manifold_uqd_maldistribution_1_2/) | `https://manifold-1-2.carbonphysics.ai` |
| **12** | `cross-roller-bearing-tilt-contact` `1.2` | `ComponentSpec` (`v3.2`) | [`kits/bearing-template-1.2/`](kits/bearing-template-1.2/) | [`kits/cross_roller_bearing_tilt_contact_1_2/`](kits/cross_roller_bearing_tilt_contact_1_2/) | `https://bearing-1-2.carbonphysics.ai` |

> **Sitting-King `Handover` & Unchanged Tokenomics:** SN116's 4-rung emission waterfall (Rung 1 Challenge Kings, Rung 2 Hold Bonus, Rung 3 Community Treasury Vault `UID 498/499`, Rung 4 Loyalty Vault `UID 250/251`, and `UID 0` burn) and winner decay schedules remain 100% unchanged. When a new version of the same challenge replaces an old one, the old version's last payable King may keep earning under `Handover` until the new version's first King clears `0.050`. When a different challenge replaces a closed one, nothing carries over.

---

## 2. The 3-Command Miner Workflow

Every `Carbon-JAX v3` submission begins as a pure-JAX recipe (`recipe_v3.py`):

```bash
# 1. Local non-short-circuiting audit (checks budgets, Smooth-Jaxpr ops, gradients, latency, physics laws & OOF trust)
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge bolted-flange-contact-fretting-mechanics --version 1.0 \
  --kit kits/flange-template-1.0

# 2. Train, verify & export portable Level-4 graph documents + frozen state locally
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli build-and-verify-kit \
  --spec-dir kits --challenge bolted-flange-contact-fretting-mechanics --version 1.0 \
  --kit kits/flange-template-1.0 --out-dir /tmp/flange10_out

# 3. Export or refresh the validator submission envelope (`recipe.json` + `source-envelope.json` + `submission/`)
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/dev/export_submission_envelope_v3.py \
  --challenge bolted-flange-contact-fretting-mechanics --version 1.0 \
  --kit kits/flange-template-1.0 --out-dir /tmp/flange10_submit --write-submission-dir
```

### Submitting to the Live SN116 Validator Door

Update to the latest `main` (`./scripts/install_miner.sh --update --network finney` for Control Center, or `git pull origin main` for CLI). Both **Control Center** (with all active `finney` `netuid 116` `v3 / v3.2` doors pre-registered in `published_endpoints.json`) and the **1-command `scripts/submit_v3_mainnet.py` CLI** submit directly through your running `carbon-miner-signer`:

```bash
# Terminal 1 — keep your external signer running (never pass private keys to scripts):
carbon-miner-signer --wallet <WALLET_NAME> --hotkey <HOTKEY_NAME> --enable-fee-burns finney

# Terminal 2 — export & submit directly to any of the live SN116 v3 / v3.2 doors:
CARBON_CHAIN_NETWORK=finney PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/submit_v3_mainnet.py \
  --hotkey <YOUR_REGISTERED_SS58_HOTKEY> \
  --challenge bolted-flange-contact-fretting-mechanics --version 1.0 \
  --kit kits/flange-template-1.0

# Check live door intake status & KOTH target (`to_beat`):
curl -fsSL https://flange-1-0.carbonphysics.ai/carbon/v1/construction/intake | python3 -m json.tool
curl -fsSL https://flange-1-0.carbonphysics.ai/carbon/v1/koth/bolted-flange-contact-fretting-mechanics/v3 | python3 -m json.tool
```

> **Note on `/carbon/v1/construction/intake` fields:** Every SN116 direct receiver reports `"qualification": false, "reward": false, "score_pack": null` on its public transport metadata endpoint by design (identical to `v2` doors); official hidden-pack grading runs automatically post-build and `mainnet-winner-v16` (`wcycle116`) reads the door's `pool.sqlite3` directly for on-chain SN116 weights.

---

## 3. Exact Pure-JAX Function Contracts

Write **unbatched single-example** pure JAX (`auditor_v3` and `trainer_v3` apply `jax.jit(jax.vmap(...))` automatically).

### A. `ComponentSpec` (`high-speed-centrifugal-refrigerant-impeller 1.0`, `sintered-ag-sic-die-attach-delamination 1.0`, `dripless-quick-disconnect-poppet-cavitation 1.0`, `thermo-elastic-wafer-chuck-and-laser-optics 1.0`, `bolted-flange-contact-fretting-mechanics 1.0`, `package-warpage-tim-mechanics 1.1`, `evtol-dclink-film-capacitor-ripple-thermal 1.1`, `cycloidal-gear-tooth-elastohydrodynamic-contact 1.0`, `two-phase-vapor-chamber-wick-spreader 1.0`, `two-phase-microchannel-boiling-coldplate 1.0`, `rack-cdu-manifold-uqd-maldistribution 1.2`, `cross-roller-bearing-tilt-contact 1.2`)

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

### B. `StateSpaceSpec` (`ai-coldplate-nextstate-twin 1.2`, `coupled-actuator-nextstate-twin 2.0`; both closed)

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

### C. `PolicySpec` (`qdd-active-notch-thermal-simplex-policy 1.1`, `chiplet-qdeim-thermal-pump-policy 2.0`; both closed)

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

### Door 1: `high-speed-centrifugal-refrigerant-impeller` `1.0` (`ComponentSpec`, `v3.2`, `float64`)
- **System:** 2-way coupled 3D `OpenFOAM` (`simpleFoam` MRF rotating frame + tip-clearance gap + diffuser annulus) + 3D `CalculiX C3D10` centrifugal & aerodynamic blade stress/deflection, Schnerr-Sauer cavitation inception, compressible labyrinth seal carryover, and 4-pin exterior `Q-DEIM` (`17` continuous + `1` discrete `impeller_fluid_alloy_disc` at index `17` -> `16` outputs + `16` `log_sigma`).
- **Budgets (`v3.2`):** `max_nodes <= 800`, `float_const_bytes_max <= 1024`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `params <= 128 KiB`, `kit <= 4 KiB`, warm `forward <= 2.5 ms` (`CEILING_SECONDS = 0.0025 s`, `SOLVER_SECONDS = 2400 s`).
- **Typed MoE Ports:** `refrigerant_suction_in`, `shaft_drive_in`, `refrigerant_discharge_out`, `qdeim_casing_out`.
- **Audited Laws:** `0 < isentropic_efficiency_pct < 100`, `0 < vapor_void_fraction_peak < 1`, positivity, rotational speed head/stress/power/tongue-p rise & NPSH margin drop, suction pressure & subcooling cavitation laws, labyrinth clearance leakage/efficiency, tip-clearance head/efficiency drop, and blade root thickness stress drop.

### Retired Reference — `coupled-actuator-nextstate-twin` `2.0` (`StateSpaceSpec`, `embedded` Tier, `v3.2`)
- **System:** 64-step (`dt = 0.001 s` / `1,000 Hz`, `64 ms`, `float64`) coupled electromagnetic-thermal PM actuator, compliant QDD gear stage, and cantilevered ribbed mounting bracket resolving a nominal `~132.4 Hz` structural resonance and 3-axis mount reaction wrench under partial initial observability (`d_obs0 = 6 < d_y = 11`).
- **Budgets (`v3.2`):** `max_nodes <= 800`, `float_const_bytes_max <= 1024`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `params <= 128 KiB`, `kit <= 4 KiB`, `1 <= d_z <= 32`, warm `step <= 2.5 ms` (`0.160 s` / trajectory) & `value_and_grad <= 50.0 ms` reference CPU.
- **Inputs:** `theta (11,)` (`stator_stack_len_mm`, `airgap_nom_mm`, `winding_fill_factor`, `rib_thickness_mm`, `bracket_arm_len_mm`, `notch_radius_mm`, `qdd_gear_ratio`, `qdd_torsional_stiffness_scale`, `coolant_flow_lpm`, `pm_remanence_scale`, `mount_stiffness_kn_mm`), `obs_0 (6,)` (`theta_out_0_rad`, `omega_r_0_rad_s`, `t_endwinding_rtd_0_c`, `t_housing_ntc_0_c`, `torque_out_0_nm`, `tip_disp_0_mm`), `u_t (4,)` (`i_d_ref_a`, `i_q_ref_a`, `t_coolant_in_c`, `tau_load_nm`).
- **Outputs `y_t` & `log_sigma_t` `(11,)`:** `theta_out_rad`, `omega_r_rad_s`, `t_endwinding_rtd_c`, `t_housing_ntc_c`, `notch_strain_ue`, `tip_accel_mps2`, `torque_out_nm`, `v_emf_bus_v`, `f_mount_x_n`, `f_mount_z_n`, `m_mount_y_nm`.
- **Typed MoE Ports:** `stator_dq_in`, `stator_emf_out`, `actuator_thermal_out`, `mount_reaction_wrench_out`.
- **Audited Laws:** finite `(64, 64, 11)` rollouts, quiescent passivity (from rest with zero drive, `|omega_r_rad_s| <= 20` and `|torque_out_nm| <= 10`), Joule heating (`i_d = -10 A`, `i_q = +38 A` raises `t_endwinding_rtd_c` above quiescent by step `64`), and bilateral velocity, torque & `m_mount_y_nm` polarity under `i_q = +26 A` vs `-26 A`.

### Door 3: `dripless-quick-disconnect-poppet-cavitation` `1.0` (`ComponentSpec`, `v3.2`, `float64`)
- **System:** 3D `CalculiX C3D10` thermo-structural blind-mate valve body, poppet guide webs, locking-ball raceway & elastomer gland coupled with a 2D `(s, theta)` finite-volume annular vena-contracta & Schnerr-Sauer cavitation solver and 4-pin exterior strain `Q-DEIM` (`17` continuous + `1` discrete `uqd_seal_fluid_disc` at index `17` -> `16` outputs + `16` `log_sigma`).
- **Budgets (`v3.2`):** `max_nodes <= 800`, `float_const_bytes_max <= 1024`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `params <= 128 KiB`, `kit <= 4 KiB`, warm `forward <= 2.5 ms` (`CEILING_SECONDS = 0.0025 s`, `SOLVER_SECONDS = 2400 s`).
- **Typed MoE Ports:** `coolant_stream_in`, `mechanical_coupling_in`, `uqd_hydraulic_seal_out`, `qdeim_strain_out`.
- **Audited Laws:** `0 < cavitation_vapor_void_peak < 1`, `0 < oring_retained_contact_frac <= 1`, strict positivity, flow-rate cavitation/dissipation/choking laws, supply-pressure cavitation suppression & throat hoop-strain laws, off-axis hose bending cocking/inclusion/stress/seal-contact laws, and bore-diameter capacity laws.

### Door 4: `thermo-elastic-wafer-chuck-and-laser-optics` `1.0` (`ComponentSpec`, `v3.2`, `float64`)
- **System:** 3D dual-zone spiral microchannel CHT + rarefied Knudsen Helium backside conductance FVM + 3D `CalculiX C3D10` kinematic-ring electrostatic wafer chuck & laser mirror sub-micron optical bow (`18` continuous physical & constitutive `float64` inputs, `0` discrete enums -> `12` physics-dense outputs + `12` `log_sigma`).
- **Budgets (`v3.2`):** `max_nodes <= 192`, `hw_cycles <= 12000`, `float_const_bytes_max <= 1024`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `params <= 128 KiB`, `kit <= 4 KiB`, warm `forward <= 2.5 ms` (`CEILING_SECONDS = 0.0025 s`, `SOLVER_SECONDS = 2400 s`).
- **Typed MoE Ports:** `plasma_optical_flux_in`, `chiller_coolant_in`, `chuck_hydraulic_seal_out`, `chuck_optical_modal_out`.
- **Audited Laws:** Hardware cycle budget (`<= 12000`), C2 curvature smoothness (`kink_ratio <= 18.0`), `0 < tau_fast_3d_s < tau_slow_3d_s`, `0 < local_dechuck_leak_fraction < 1`, strict positivity, thermal-load bow/wavefront laws, coolant-flow hydraulic & CHT laws, Helium Knudsen conductance laws, and electrostatic clamp seal laws.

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

### Door 7: `evtol-dclink-film-capacitor-ripple-thermal` `1.1` (`ComponentSpec`, `v3.2`, `float64`)
- **System:** Coupled 2D perforated-busbar multi-harmonic (`16-72 kHz`, `h in {1, 2, 4}`) complex Helmholtz eddy-crowding & LC anti-resonance PDE + 3D orthotropic nonlinear electrothermal FVM + 3D `CalculiX C3D10` schoopage/potting delamination (`18` continuous physical & dielectric constitutive `float64` inputs, `0` discrete enums -> `12` physics-dense outputs + `12` `log_sigma`).
- **Budgets (`v3.2`):** `max_nodes <= 192`, `hw_cycles <= 12000`, `float_const_bytes_max <= 1024`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `params <= 128 KiB`, `kit <= 4 KiB`, warm `forward <= 2.5 ms` (`CEILING_SECONDS = 0.0025 s`, `SOLVER_SECONDS = 2400 s`).
- **Typed MoE Ports:** `inverter_ripple_in`, `coldplate_mount_in`, `dclink_impedance_thermal_out`, `dclink_modal_spatial_out`.
- **Audited Laws:** Hardware cycle budget (`<= 12000`), C2 curvature smoothness (`kink_ratio <= 18.0`), `0 < tau_fast_3d_s < tau_slow_3d_s`, `current_sharing_skew_ratio > 1`, strict positivity, RMS ripple current heating/ripple/stress/delamination/safety laws, busbar dielectric gap 3D ESL law, dielectric `tan_delta` dissipation heating law, and potting thermal conductivity cooling & eigen-tau relief laws.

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
- **King Carry-Over Across Version Upgrades (`mainnet-winner-v16` `Handover`):** When a challenge rotates to a new version (past examples, all closed now: `Cold-Plate 1.1 -> 1.2`, `Actuator 1.1 -> 2.0`, `Ribbed Bracket 2.2 -> 2.3`, `Motor 1.12 -> 1.13`, `DC-Link 1.0 -> 1.1`), the sitting King on the closing version **continues earning its share of the challenge emission (sized by the day's weights schedule)** via `Handover` until the first eligible challenger crowns on the new version door (`total_score` strictly above `0.05` with all admission gates passed). Previous-version graphs are not auto-ported onto the new board because physical input/output dimensions expanded (`e.g. 24 -> 26 inputs on Motor 1.13 and 29 -> 31 inputs on Ribbed Bracket 2.3`; both are closed). Unspent submission-fee retry credits (`CREDIT_AVAILABLE`) automatically carry across versions of the same `challenge_id` for the same hotkey. They never carry to a different challenge. A challenge replaced by a different challenge is not a version change: nothing carries over, the closed challenge's last King stops earning once weights switch, and the new challenge's share goes to the Carbon Loyalty Vault until its first King clears `0.050` (this is what happened when Flange 1.0 and Impeller 1.0 replaced CoWoS 1.1 and AI Cold-Plate Twin 1.2, and when UQD 1.0 and DC-Link 1.0 replaced Ribbed Bracket 2.3 and Strain-Wave Flexspline 1.0). Nothing from the paused Cooling Policy 1.0/1.1 carries over; Cooling 2.0 starts with no king.
