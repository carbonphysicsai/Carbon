# CoWoS 4-Pin Q-DEIM & Bowed-TIM CDU Thermal-Pump Simplex Controller (`chiplet-qdeim-thermal-pump-policy@1.1`) — Closed-Loop `PolicySpec` Specification

## 1. Physical Control Problem
20 Hz server CDU / cold-plate predictive flow and jet/HBM4 split-valve controller observing only 4 noisy perimeter Q-DEIM diodes (±0.25 °C) and loop hydraulic/rail-power telemetry (true interior 4-quadrant logic and HBM4 peaks hidden) under asymmetric AI prefill bursts and bowed-TIM liftoff.

- **Contract Kind:** `policy` (`PolicySpec`, pure-JAX closed-loop differentiable rollout)
- **Precision & Horizon:** `float64`, `horizon = 50` steps, `dt_s = 0.05 s`, `delay_steps = 1`
- **Anti-Smuggling Budgets (`v3.2`):** `max_nodes = 384`, `param_budget_bytes = 65,536 B`, `float_const_bytes_max = 1,024 B`, `forbid_sub32_float_consts = true`
- **Entrypoints (`recipe_v3.py`):**
  - `init(key, kit) -> {"physics": ..., "trust": ...}`
  - `init_policy(params, theta, obs_0, kit) -> h_0` (`1 <= d_h <= 24`)
  - `act(params, h_t, obs_t, ref_t, theta, kit) -> (h_next, u_cmd_t, log_sigma_t)`

## 2. Plant & Hardware Parameter Vector `theta` (`10` channels)
| Index | Channel | Unit |
|---:|---|---|
| `0` | `r_tim_eff_mm2_k_w` | `1` |
| `1` | `corner_liftoff_ratio` | `1` |
| `2` | `k_hyd_plate_kpa_lpm2` | `1` |
| `3` | `uqd_cv_factor` | `1` |
| `4` | `h_jet_gain_kw_m2k` | `1` |
| `5` | `c_silicon_j_per_k` | `J/K` |
| `6` | `glycol_frac` | `1` |
| `7` | `t_inlet_nom_c` | `degC` |
| `8` | `leak_base_w` | `W` |
| `9` | `coldplate_arch_disc` | `1` |

## 3. Noisy Closed-Loop Sensor Bus `obs_t` (`10` channels)
| Index | Channel | Unit |
|---:|---|---|
| `0` | `diode_ne_c` | `degC` |
| `1` | `diode_nw_c` | `degC` |
| `2` | `diode_sw_c` | `degC` |
| `3` | `diode_se_c` | `degC` |
| `4` | `t_in_c` | `degC` |
| `5` | `t_out_c` | `degC` |
| `6` | `dp_sled_kpa` | `kPa` |
| `7` | `flow_lpm` | `1` |
| `8` | `split_pos` | `1` |
| `9` | `bow_proxy` | `1` |

## 4. Exogenous Reference / Feedforward Bus `ref_t` (`5` channels)
| Index | Channel | Unit |
|---:|---|---|
| `0` | `p_q1_w` | `W` |
| `1` | `p_q2_w` | `W` |
| `2` | `p_q3_w` | `W` |
| `3` | `p_q4_w` | `W` |
| `4` | `t_logic_target_c` | `degC` |

## 5. Slew- & Bound-Clamped Control Command `u_t` (`2` channels, `1`-step transport delay)
| Index | Channel | Unit |
|---:|---|---|
| `0` | `flow_cmd_lpm` | `1` |
| `1` | `jet_hbm_split_valve` | `1` |

## 6. Closed-Loop Performance & Safety Residual Vector `y_t` (`9` channels)
Ideal closed-loop regulation target is `0.0` across all channels subject to physical causality, delay, sensor noise, slew limits, and safety barriers:
| Index | Channel | Unit |
|---:|---|---|
| `0` | `logic_peak_headroom_err` | `1` |
| `1` | `hbm4_peak_headroom_err` | `1` |
| `2` | `quadrant_skew_grad_scaled` | `1` |
| `3` | `pump_cubic_work_scaled` | `1` |
| `4` | `flow_effort_scaled` | `1` |
| `5` | `split_valve_center_dev` | `1` |
| `6` | `logic_88c_ceiling_violation` | `1` |
| `7` | `hbm4_82c_ceiling_violation` | `1` |
| `8` | `sled_240kpa_dp_violation` | `1` |

## 7. Transferable Closed-Loop Observer & Predictive Control Principles

- **Causal Latent Hotspot State Estimation (`h_t`):** Peak interior logic and memory temperatures are unmeasured directly; transferable policies use `h_t` as a **causal physical state observer** fusing noisy exterior perimeter diodes (`diode_ne .. diode_se`), sensible coolant enthalpy rise across the loop (`flow_lpm`, `t_in_c`, `t_out_c`), hydraulic loop impedance (`dp_sled_kpa`), and thermo-mechanical deformation (`bow_proxy`) with quadrant power disturbances (`p_q1_w .. p_q4_w`).
- **Plant Routing Adaptation (`theta[9] = coldplate_arch_disc in {0, 1}`):** Distinguishes **distributed crossflow channel architecture** (`0`, broader conductive zone coupling and higher baseline hydraulic resistance) from **targeted impingement split-flow architecture** (`1`, stronger `jet_hbm_split_valve` authority to steer coolant selectively between central logic and peripheral memory zones).
- **Transport-Delayed Barrier Shielding vs. Nonlinear Pumping Work:** Because hydraulic pumping power grows steeply with flow while actuator commands experience transport delay and slew-rate limits, purely reactive high-gain feedback induces oscillatory overshoot and hydraulic pressure violations. Policies that generalize across plant variations combine anticipatory thermal-capacitance pre-cooling with smooth, differentiable safety-margin regulation.
