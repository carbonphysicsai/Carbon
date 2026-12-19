# Cooling Supervisory Policy, Rack CDU with 4 Sleds (`chiplet-qdeim-thermal-pump-policy@2.0`) — Closed-Loop `PolicySpec` Specification

## 1. Physical Control Problem
Supervisory control of a rack coolant-distribution unit (CDU) that serves four liquid-cooled sleds from one variable-speed secondary pump and four zone valves. The policy sets the pump speed and the valve split every 5 seconds over an 8-minute episode. Sled workloads change, commands take effect one step late, the temperature, pressure and flow sensors are noisy, and the policy sees a 35-second forecast of each sled's power.

- **Contract Kind:** `policy` (`PolicySpec`, pure-JAX closed-loop differentiable rollout)
- **Precision & Horizon:** `float64`, `horizon = 96` steps, `dt_s = 5.0 s`, `delay_steps = 1`
- **Anti-Smuggling Budgets (`v3.2`):** `max_nodes = 384`, `param_budget_bytes = 65,536 B`, `float_const_bytes_max = 1,024 B`, `forbid_sub32_float_consts = true`, `latency_cpu_ms = 10.0 ms`
- **Public Dataset:** `216` training episodes (`train.npz`) + `18` practice episodes (`practice.npz`), `96` steps each
- **Entrypoints (`recipe_v3.py`):**
  - `init(key, kit) -> {"physics": ..., "trust": ...}`
  - `init_policy(params, theta, obs_0, kit) -> h_0` (`1 <= d_h <= 24`)
  - `act(params, h_t, obs_t, ref_t, theta, kit) -> (h_next, u_cmd_t, log_sigma_t)`

## 2. Plant Parameter Vector `theta` (`5` channels)
| Index | Channel | Unit | Bounds |
|---:|---|---|---|
| `0` | `cp` | `W*min/(L*K)` | `[66.33, 69.67]` |
| `1` | `q_max` | `L/min` | `[36.96, 42.0]` |
| `2` | `t_j_lim` | `degC` | `[80.7, 86.7]` |
| `3` | `dp_lim` | `kPa` | `[172.0, 230.0]` |
| `4` | `glycol` | `1` | `[0.0, 0.3]` |

## 3. Noisy Closed-Loop Sensor Bus `obs_t` (`17` channels)
| Index | Channel | Unit |
|---:|---|---|
| `0..3` | `t_j_0 .. t_j_3` (sled junction temperature) | `degC` |
| `4` | `t_ret` (mixed return header temperature) | `degC` |
| `5` | `t_sup` (supply header temperature) | `degC` |
| `6` | `t_fws` (facility water supply temperature) | `degC` |
| `7` | `dp` (supply-to-return pressure difference) | `kPa` |
| `8` | `q_tot` (total coolant flow) | `L/min` |
| `9..12` | `v_pos_0 .. v_pos_3` (valve positions, sum to 1; exact) | `1` |
| `13..16` | `p_now_0 .. p_now_3` (sled power for the coming step; exact) | `W` |

Only the mixed return temperature is measured, not each sled's outlet.

## 4. Exogenous Reference / Forecast Bus `ref_t` (`28` channels)
Sled power for the next 7 steps (35 s), 4 sleds per step, flattened step by step (`p_t1_0 .. p_t1_3`, `p_t2_0 .. p_t7_3`), in `W`.

## 5. Bound-Clamped Control Command `u_t` (`4` channels, `1`-step transport delay)
| Index | Channel | Lower | Upper |
|---:|---|---:|---:|
| `0` | `u_q` (pump speed fraction) | `0.18` | `1.0` |
| `1` | `l_0` (valve logit) | `-12` | `12` |
| `2` | `l_1` (valve logit) | `-12` | `12` |
| `3` | `l_2` (valve logit) | `-12` | `12` |

The four valve fractions come from a softmax over `[l_0, l_1, l_2, 0]`; the plant then limits them to its allowed range and rate of change. At step 0 the plant applies the idle command `[0.18, 0, 0, 0]`; your first command takes effect at step 1.

## 6. Closed-Loop Step Output `y_t` (`6` channels)
| Index | Channel |
|---:|---|
| `0` | `step_cost` |
| `1` | `breach_penalty` |
| `2` | `mean_over_temp` |
| `3` | `over_dp` |
| `4` | `pump_flow_fraction` |
| `5` | `valve_move_norm` |

## 7. Read-Only Reference Tensors (`kit_tensors`, `0 B` against `float_const_bytes_max`)
`kit['th_mid']`, `kit['th_span']`, `kit['ob_mid']`, `kit['ob_span']`, `kit['rf_mid']`, `kit['rf_span']`, `kit['phys']`, `kit['w_f']`; the full list with values is in `exam_v3.json`.

## 8. Transferable Closed-Loop Cooling Principles
- **Flow Split & Manifold Hydraulics:** Each sled's coolant share follows its zone-valve position and the hydraulic conductance of its branch. Total flow follows the pump speed, and the supply-to-return pressure difference (`dp`) rises steeply with flow through the shared manifold, so the pressure ceiling (`dp_lim`) limits how much flow can be pushed through a few open valves.
- **Sled Thermal Response:** A sled's junction temperature rises with its power (`p_now_*`) across the cold-plate interface and falls with its coolant share. It follows a thermal capacitance, so it lags power. Heat leaves through the mixed return header (`t_ret`) into the CDU heat exchanger and the facility water (`t_fws`).
- **Pumping Work vs. Ceiling Margin:** Pump power grows steeply with flow, so a policy holds flow only as high as the junction ceiling (`t_j_lim`) and the pressure ceiling (`dp_lim`) require. The 35-second forecast supports anticipatory flow and valve moves ahead of power bursts, within the one-step delay and the valve rate limit. Crossing either ceiling is penalised (`breach_penalty`).
- **Unmeasured Plant State:** Per-sled outlet temperatures and flow shares are not measured; policies can carry a latent state `h_t` to estimate them from the measured channels over time.
