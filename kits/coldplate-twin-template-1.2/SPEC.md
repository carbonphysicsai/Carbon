# `ai-coldplate-nextstate-twin` `1.2` — Tensor & Physics Contract

## 1. Dimensions (`StateSpaceSpec`, `float64`)
- `theta` (`12`, discrete index `[7]`): `[channel_width_mm, fin_width_mm, channel_depth_mm, base_thickness_mm, tim_thickness_mm, header_area_ratio, ambient_rack_c, split_flow_topology, bolt_preload_n, fouling_skew, r_contact_mm2_k_w, corner_liftoff_fraction]`
- `obs_0` (`5`): `[t_edge_diode_0_c, t_inlet_0_c, t_outlet_0_c, delta_p_0_kpa, p_total_0_w]`
- `u_seq` (`50 x 6`, `dt_s = 0.05 s`): `[flow_lpm_t, inlet_c_t, p_rail0_w_t, p_rail1_w_t, p_rail2_w_t, p_rail3_w_t]`
- `y_seq` (`50 x 11`): `[t_junction_peak_c, t_die_mean_c, t_channel_margin_min_c, t_outlet_c, delta_p_kpa, p_leakage_w, dt_tim_bow_penalty_c, t_qdeim_pin0_c, t_qdeim_pin1_c, t_qdeim_pin2_c, t_qdeim_pin3_c]`

## 2. `v3.2` Hardening & Speed Budgets
- `d_z_max = 24`, `max_nodes = 800`
- `float_const_bytes_max = 1024`, `forbid_sub32_float_consts = true`, `0` 2D inline float constants
- `oob_nan_margin = 0.15` (`±15%` out-of-box finite value & gradient check with `oob_positivity_floors`)
- `latency_cpu_ms = 2.5` ms per `step` (`0.125 s` per 50-step trajectory)

## 2b. Hardware & Drive Channel Bounds (from `exam_v3.json` & `facts.json`)
| Index | `theta` Channel | Unit | Kind | Bounds |
|---:|---|---|---|---|
| `0` | `channel_width_mm` | `millimetre` | `continuous` | `[0.22, 0.5]` |
| `1` | `fin_width_mm` | `millimetre` | `continuous` | `[0.2, 0.5]` |
| `2` | `channel_depth_mm` | `millimetre` | `continuous` | `[1.0, 3.0]` |
| `3` | `base_thickness_mm` | `millimetre` | `continuous` | `[0.8, 2.5]` |
| `4` | `tim_thickness_mm` | `millimetre` | `continuous` | `[0.03, 0.15]` |
| `5` | `header_area_ratio` | `dimensionless` | `continuous` | `[1.0, 2.5]` |
| `6` | `ambient_rack_c` | `celsius` | `continuous` | `[22.0, 42.0]` |
| `7` | `split_flow_topology` | `index` | `discrete` | `[0.0, 1.0]` |
| `8` | `bolt_preload_n` | `newton` | `continuous` | `[160.0, 620.0]` |
| `9` | `fouling_skew` | `dimensionless` | `continuous` | `[-0.3, 0.3]` |
| `10` | `r_contact_mm2_k_w` | `kelvin_square_millimetre_per_watt` | `continuous` | `[4.0, 95.0]` |
| `11` | `corner_liftoff_fraction` | `dimensionless` | `continuous` | `[0.0, 0.42]` |

- **Exogenous Drive Bounds (`u_seq`):** `flow_lpm_t in [0.8, 5.5]`, `inlet_c_t in [25.0, 44.0]`, `p_rail0_w_t in [2.0, 165.0]`, `p_rail1_w_t in [2.0, 165.0]`, `p_rail2_w_t in [2.0, 165.0]`, `p_rail3_w_t in [2.0, 165.0]`

- **Read-Only Reference Tensors (`kit_tensors`, `0 B` against `float_const_bytes_max`):** `kit['unit_scales']`, `kit['theta_nominal_mid']`, `kit['u_nominal_scales']`, `kit['channel_nominal_scales']`, `kit['qdeim_4pin_xy_mm']`

## 3. Transferable Discrete-Time State-Space Physics, Topology & Passivity

### A. Conserved Multi-Zone Thermo-Hydraulic State Evolution
- **Energy-Conserving Latent Dynamics (`z_{t+1}`):** Models causal discrete-time thermo-hydraulic state evolution driven by time-varying coolant flow, inlet temperature, and four spatially distinct heat sources (`p_rail0_w_t .. p_rail3_w_t`). Generalizable latent states capture multi-node thermal capacitances and lateral conductive-advective spreading modes (normalized via read-only reference scales in `kit`) rather than unconstrained black-box recurrence.
- **Discrete Advection Routing Class (`theta[7] = split_flow_topology in {0, 1}`):** Distinguishes **unidirectional end-to-end advection** (progressive upstream-to-downstream fluid heating skew) from **centrally fed split-return routing** (symmetric center-to-perimeter advection with shortened per-branch hydraulic path length).
- **Electro-Thermal Leakage & Interfacial Bow Coupling:** Elevated silicon temperatures feed back positively into temperature-dependent `p_leakage_w`, while interfacial impedance (`r_contact_mm2_k_w`) and peripheral separation (`corner_liftoff_fraction`) force lateral heat spreading through `base_thickness_mm`, shaping the delayed thermal response observed at the exterior virtual-sensor pin coordinates (`kit["qdeim_4pin_xy_mm"]` -> `t_qdeim_pin0_c .. t_qdeim_pin3_c`).

### B. Thermodynamic Dissipativity & Ordering Invariants
- **Passivity & Causal Ordering:** Discrete-time state transitions remain strictly dissipative and bounded across arbitrary drive sequences and out-of-box `theta` perturbations, preserving `t_junction_peak_c >= t_die_mean_c`, positive hydraulic drop (`delta_p_kpa`), positive leakage dissipation (`p_leakage_w`), non-negative bow penalty (`dt_tim_bow_penalty_c`), and causal step responses.
