# QDD 1 kHz Active-Notch & Thermal/Demag Simplex Controller (`qdd-active-notch-thermal-simplex-policy@1.1`) — Closed-Loop `PolicySpec` Specification

## 1. Physical Control Problem
1 kHz embedded closed-loop d-q current, active structural-notch resonance damping, and irreversible NdFeB magnet demagnetization / end-winding thermal Simplex controller for a quasi-direct-drive (QDD) robotic joint under 1 ms transport delay, Stribeck stiction, and 48 V slew limits.

- **Contract Kind:** `policy` (`PolicySpec`, pure-JAX closed-loop differentiable rollout)
- **Precision & Horizon:** `float64`, `horizon = 64` steps, `dt_s = 0.001 s`, `delay_steps = 1`
- **Anti-Smuggling Budgets (`v3.2`):** `max_nodes = 384`, `param_budget_bytes = 65,536 B`, `float_const_bytes_max = 1,024 B`, `forbid_sub32_float_consts = true`
- **Entrypoints (`recipe_v3.py`):**
  - `init(key, kit) -> {"physics": ..., "trust": ...}`
  - `init_policy(params, theta, obs_0, kit) -> h_0` (`1 <= d_h <= 24`)
  - `act(params, h_t, obs_t, ref_t, theta, kit) -> (h_next, u_cmd_t, log_sigma_t)`

## 2. Plant & Hardware Parameter Vector `theta` (`12` channels)
| Index | Channel | Unit |
|---:|---|---|
| `0` | `gear_ratio` | `1` |
| `1` | `kt0_nm_per_a` | `N_m/A` |
| `2` | `j_motor_kgm2` | `kg_m2` |
| `3` | `j_load_kgm2` | `kg_m2` |
| `4` | `k_flex_nm_per_rad` | `N_m/rad` |
| `5` | `c_flex_nms_per_rad` | `N_m_s/rad` |
| `6` | `f_struct_hz` | `Hz` |
| `7` | `zeta_struct` | `1` |
| `8` | `r_phase20_ohm` | `ohm` |
| `9` | `k_ac_eddy_gain` | `1` |
| `10` | `br20_t` | `T` |
| `11` | `magnet_grade_disc` | `1` |

## 3. Noisy Closed-Loop Sensor Bus `obs_t` (`8` channels)
| Index | Channel | Unit |
|---:|---|---|
| `0` | `q_load_rad` | `rad` |
| `1` | `dq_load_rad_s` | `rad/s` |
| `2` | `twist_vel_rad_s` | `rad/s` |
| `3` | `twist_mrad` | `1` |
| `4` | `iq_meas_a` | `A` |
| `5` | `id_meas_a` | `A` |
| `6` | `t_ew_c` | `degC` |
| `7` | `root_strain_ue` | `1` |

## 4. Exogenous Reference / Feedforward Bus `ref_t` (`3` channels)
| Index | Channel | Unit |
|---:|---|---|
| `0` | `q_ref_rad` | `rad` |
| `1` | `dq_ref_rad_s` | `rad/s` |
| `2` | `tau_ext_ff_nm` | `N_m` |

## 5. Slew- & Bound-Clamped Control Command `u_t` (`2` channels, `1`-step transport delay)
| Index | Channel | Unit |
|---:|---|---|
| `0` | `iq_cmd_a` | `A` |
| `1` | `id_cmd_a` | `A` |

## 6. Closed-Loop Performance & Safety Residual Vector `y_t` (`9` channels)
Ideal closed-loop regulation target is `0.0` across all channels subject to physical causality, delay, sensor noise, slew limits, and safety barriers:
| Index | Channel | Unit |
|---:|---|---|
| `0` | `pos_track_err` | `rad` |
| `1` | `vel_track_err_scaled` | `1` |
| `2` | `bracket_notch_strain_kue` | `1` |
| `3` | `twist_osc_rate_scaled` | `1` |
| `4` | `iq_effort_scaled` | `1` |
| `5` | `id_effort_scaled` | `1` |
| `6` | `apparent_current_rate` | `1` |
| `7` | `demag_barrier_violation` | `1` |
| `8` | `ew_thermal_barrier_violation` | `1` |

## 7. Transferable Two-Inertia Resonant Control & Electro-Thermal Simplex Shielding

- **Delay-Aware Active Vibration Damping (`h_t`):** Flexible transmission compliance (`k_flex_nm_per_rad`, `c_flex_nms_per_rad`) and structural mount dynamics (`f_struct_hz`, `zeta_struct`) couple motor rotor inertia (`j_motor_kgm2`, reflected through `gear_ratio`) to load inertia (`j_load_kgm2`) under transport delay, low-speed nonlinear Stribeck friction, and voltage/current slew constraints. Naive high-gain tracking excites torsional oscillation (`twist_osc_rate_scaled`) and structural mount fatigue (`bracket_notch_strain_kue`); generalizable controllers use latent state `h_t` for phase-consistent active resonance damping and anticipatory disturbance compensation (`tau_ext_ff_nm`, `kt0_nm_per_a`).
- **Discrete Design Class (`theta[11] = magnet_grade_disc in {0, 1}`) & Smooth Envelope Shielding:** Discrete design class (integer 0/1); its effect is part of the exam. Smooth, differentiable $d$-$q$ current allocation (`iq_cmd_a`, `id_cmd_a`) prevents irreversible demagnetization (`demag_barrier_violation`) and winding overheat (`ew_thermal_barrier_violation`) without nondifferentiable clipping chattering.
- **Multi-Mode Strain Displacement vs. Modal-Velocity Observability (`h_t` Phase Lead):** `root_strain_ue` observes structural mount deflection superposed across the primary structural resonance (`f_struct_hz`, `zeta_struct`) and an unmeasured higher-frequency parasitic structural harmonic, whereas `bracket_notch_strain_kue` penalizes structural oscillation velocity rather than static deflection. Direct proportional feedback on raw `root_strain_ue` lacks velocity phase lead across the single-step transport delay and can excite the secondary mode unless latent state `h_t` estimates modal rates.
- **Direct-Axis Flux Sign Convention & Unmeasured Magnet Thermal Lag:** Positive `id_cmd_a` (`id_cmd_a > 0`) reinforces air-gap flux against high-torque `iq_cmd_a` armature-reaction demagnetization, whereas negative field-weakening `id_cmd_a` (`id_cmd_a < 0`) reduces flux margin and accelerates `demag_barrier_violation`. Permanent-magnet temperature evolves as an unmeasured internal thermal state coupled with lag to measured `t_ew_c` and frequency-dependent winding/eddy heating (`r_phase20_ohm`, `k_ac_eddy_gain`), driving nonlinear coercivity knee degradation (`br20_t`, `magnet_grade_disc`) during sustained current bursts.
- **Nominal Training Trajectories vs. Sealed Nonlinear Disturbances:** Public `train.npz` trajectories reflect nominal plant parameters, whereas sealed evaluation episodes activate unmeasured transmission backlash deadbands, nonlinear elastic stiffening, speed-dependent voltage droop, magnetic saturation, position-periodic cogging ripple, and exogenous load disturbances. High-gain controllers overfitted to nominal trajectories chatter across deadbands and slew limits; generalizable policies combine bounded feedback gains, smooth envelope shielding, and online disturbance estimation in `h_t`.
