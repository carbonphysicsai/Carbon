# Coupled Actuator Next-State Twin 1.1 Starter Kit (`Carbon-JAX v3`)

Native **Carbon-JAX v3** `StateSpaceSpec` starter kit for **`coupled-actuator-nextstate-twin` `1.1`** (`tier = "embedded"`):
- Entrypoint: `kits/actuator-twin-template-1.1/recipe_v3.py`
- Config: `kits/actuator-twin-template-1.1/recipe_v3.json`
- Descriptor: `kits/coupled_actuator_nextstate_twin_1_1/exam_v3.json`
- Facts manifest: `kits/coupled_actuator_nextstate_twin_1_1/facts.json`
- Public training set: `kits/coupled_actuator_nextstate_twin_1_1/train.npz` (240 trajectories)

---

## 1. State-Space Interface (`float64`, `horizon = 50`, `dt_s = 0.1`)

```python
init(key, kit) -> {"physics": ..., "trust": ...}
init_state(params, theta, obs_0, kit) -> z_0          # shape (d_z,) with 1 <= d_z <= 64
step(params, z_t, u_t, theta, kit) -> (z_next, y_t, log_sigma_t)
```

### Design & Operating Parameters `theta` — shape `(10,)`, dtype `float64`
| Index | Name | Bounds | Unit |
|---|---|---|---|
| `0` | `stator_stack_len_mm` | `[25.0, 65.4]` | millimetre |
| `1` | `airgap_nom_mm` | `[0.343778, 1.158]` | millimetre |
| `2` | `winding_fill_factor` | `[0.375887, 0.68342]` | dimensionless |
| `3` | `rib_thickness_mm` | `[2.471544, 8.562626]` | millimetre |
| `4` | `bracket_arm_len_mm` | `[128.392285, 291.993085]` | millimetre |
| `5` | `notch_radius_mm` | `[0.49009, 4.54]` | millimetre |
| `6` | `qdd_gear_ratio` | `[4.952219, 18.195147]` | dimensionless |
| `7` | `qdd_torsional_stiffness_scale` | `[0.549525, 1.461668]` | dimensionless |
| `8` | `coolant_flow_lpm` | `[0.8, 12.112]` | litre_per_minute |
| `9` | `pm_remanence_scale` | `[0.688325, 1.160501]` | dimensionless |

### Initial Boundary Observations `obs_0` — shape `(5,)`, dtype `float64`
| Index | Name | Bounds | Unit |
|---|---|---|---|
| `0` | `theta_out_0_rad` | `[-2.04, 2.04]` | radian |
| `1` | `omega_r_0_rad_s` | `[-357.0, 357.0]` | radian_per_second |
| `2` | `t_endwinding_rtd_0_c` | `[18.0, 141.22]` | degree_celsius |
| `3` | `t_housing_ntc_0_c` | `[15.0, 95.8]` | degree_celsius |
| `4` | `torque_out_0_nm` | `[-45.9, 45.9]` | newton_metre |

### Per-Step Drive & Disturbance `u_t` — shape `(4,)`, dtype `float64`
| Index | Name | Bounds | Unit |
|---|---|---|---|
| `0` | `i_d_ref_a` | `[-45.6, 15.6]` | ampere |
| `1` | `i_q_ref_a` | `[-45.9, 45.9]` | ampere |
| `2` | `t_coolant_in_c` | `[15.0, 86.04845]` | degree_celsius |
| `3` | `tau_load_nm` | `[-40.8, 40.8]` | newton_metre |

### Outputs `y_t` & Self-Trust `log_sigma_t` — shape `(8,)`, dtype `float64`
| Index | Name | Unit |
|---|---|---|
| `0` | `theta_out_rad` | radian |
| `1` | `omega_r_rad_s` | radian_per_second |
| `2` | `t_endwinding_rtd_c` | degree_celsius |
| `3` | `t_housing_ntc_c` | degree_celsius |
| `4` | `notch_strain_ue` | microstrain |
| `5` | `tip_accel_mps2` | metre_per_second_squared |
| `6` | `torque_out_nm` | newton_metre |
| `7` | `v_emf_bus_v` | volt |

### Read-Only `kit` Tensors (`240 B <= 4,096 B`)
- `kit["channel_nominal_scales"]` `(8,)`: nominal output channel magnitudes
- `kit["theta_nominal_mid"]` `(10,)`: nominal design parameter midpoints
- `kit["u_nominal_scales"]` `(4,)`: nominal per-step input half-spans
- `kit["sensor_units_code"]` `(8,)`: categorical sensor family codes

---

## 2. Budgets & Quick Verification

- **Param & node budget**: `max_nodes <= 1000`, `params <= 131,072 B` (128 KiB total across `n_members <= 3`)
- **Step CPU latency**: `<= 3.1 ms` per `step`, `value_and_grad <= 50.0 ms`
- **Typed MoE ports**: 6 subsystem ports (`stator_dq_in`, `stator_emf_out`, `jacket_coolant_in`, `actuator_thermal_out`, `output_shaft_wrench_in`, `output_shaft_mechanics_out`)
- **Smooth ops only**: `auditor_v3` scales continuous inputs and bans discrete/comparison control flow (`round`/`floor`/`trunc`/`clip`/`==`).

```bash
# Layer-A Preflight Diagnostics
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge coupled-actuator-nextstate-twin --version 1.1 \
  --kit kits/actuator-twin-template-1.1 --json

# Build + Audit + Verify Kit
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli build-and-verify-kit \
  --spec-dir kits --challenge coupled-actuator-nextstate-twin --version 1.1 \
  --kit kits/actuator-twin-template-1.1 --out-dir /tmp/actuator11_v3_out
```
