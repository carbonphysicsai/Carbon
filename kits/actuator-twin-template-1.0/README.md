# Coupled Actuator Next-State Twin 1.0 Starter Kit (`Carbon-JAX v3`)

Native **Carbon-JAX v3** `StateSpaceSpec` starter kit for **`coupled-actuator-nextstate-twin` `1.0`** (`tier = "embedded"`):
- Entrypoint: `kits/actuator-twin-template-1.0/recipe_v3.py`
- Config: `kits/actuator-twin-template-1.0/recipe_v3.json` (`steps=256`, `learning_rate=0.005`, `polish_lbfgs_steps=15`, `train_fraction=0.85`, `batch_size=64`)
- Descriptor: `kits/coupled_actuator_nextstate_twin_1_0/exam_v3.json`
- Portable staging: `recipe.json` + `submission/` (`init_state` & `step` Level-4 documents)

---

## 1. Exact State-Space Interface (`float64`, `horizon = 50`, `dt_s = 0.05`)

```python
init(key, kit) -> {"physics": ..., "trust": ...}
init_state(params, theta, obs_0, kit) -> z_0          # shape (d_z,) with 1 <= d_z <= 64
step(params, z_t, u_t, theta, kit) -> (z_next, y_t, log_sigma_t)
```

### Hardware Design Vector `theta` — shape `(16,)`, dtype `float64`
| Index | Name | Bounds | Unit |
|---|---|---|---|
| `0` | `magnet_mm` | `[1.5, 4.0]` | mm |
| `1` | `embrace` | `[0.62, 0.88]` | dimensionless |
| `2` | `airgap_mm` | `[0.30, 1.00]` | mm |
| `3` | `tooth_mm` | `[2.5, 4.8]` | mm |
| `4` | `slot_bottom_mm` | `[35.0, 43.0]` | mm |
| `5` | `br_t` | `[1.05, 1.40]` | T |
| `6` | `min_pole_br_scale` | `[0.75, 1.03]` | dimensionless |
| `7` | `length_mm` | `[160.0, 260.0]` | mm |
| `8` | `width_mm` | `[40.0, 110.0]` | mm |
| `9` | `thickness_mm` | `[2.0, 8.0]` | mm |
| `10` | `rib_height_mm` | `[8.0, 18.0]` | mm |
| `11` | `rib_thickness_mm` | `[2.5, 5.5]` | mm |
| `12` | `relief_length_mm` | `[0.0, 58.0]` | mm |
| `13` | `fillet_radius_mm` | `[0.5, 2.4]` | mm |
| `14` | `alloy_index` | `{0, 1, 2}` (`[0.0, 2.0]`) | index (`6061-T6`, `4130`, `Ti-6Al-4V`) |
| `15` | `rib_count` | `{2, 3}` (`[2.0, 3.0]`) | count |

### Initial Observations `obs_0` — shape `(5,)`, dtype `float64`
`(omega_rpm_0, t_stator_ntc_0_c, t_housing_0_c, gauge1_root_exx_0, gauge2_rib_exx_0)`

### Per-Step Drive & Disturbance `u_t` — shape `(5,)`, dtype `float64`
| Index | Name | Bounds | Unit |
|---|---|---|---|
| `0` | `j_cmd_a_mm2_t` | `[0.0, 24.0]` | A/mm² |
| `1` | `gamma_deg_t` | `[-5.0, 48.0]` | deg |
| `2` | `tau_ext_nm_t` | `[-12.0, 12.0]` | N·m |
| `3` | `load_angle_deg_t` | `[0.0, 45.0]` | deg |
| `4` | `housing_temp_c_t` | `[25.0, 85.0]` | °C |

### Outputs `y_t` & Self-Trust `log_sigma_t` — shape `(8,)`, dtype `float64`
`(torque_mean_nm, omega_rpm, t_winding_peak_c, t_magnet_peak_c, magnet_b5_derated_t, tip_dynamic_disp_mm, fillet_dynamic_vm_mpa, gauge1_root_exx)`

### Read-Only `kit` Tensors (`248 B <= 4,096 B`)
- `kit["alloy_table"]` `(3, 4)`: `[E_mpa, nu, rho_kg_m3, k_th_w_mk]`
- `kit["motor_dims"]` `(7,)`: `[poles=8.0, slots=24.0, r_ro=25.6, tip_h=0.5, wedge_h=1.0, length_mm=35.0, turns=24.0]`
- `kit["thermal_tcr_consts"]` `(6,)`: `[t_ref_c=25.0, alpha_cu=0.00393, br_derate_per_c=-0.0011, w_peak_lim=180.0, m_peak_lim=150.0, b5_knee=0.25]`
- `kit["qdd_inertia_consts"]` `(6,)`: `[N_g=9.0, eta_g=0.94, J_limb=0.045, zeta_struct=0.035, k_fill=0.45, k_eddy=0.056]`

---

## 2. Budgets & Quick Verification

- **Param budget**: `<= 131,072 B` (128 KiB; `recipe_v3.py` uses `2,432 B`)
- **Step CPU latency**: `<= 0.31 ms` per `step` (`~0.14 ms` in starter), full rollout `<= 15.0 ms`
- **No discrete ops**: `auditor_v3` scales `1.01 * theta` and statically bans `round`/`floor`/`trunc`/`==`; always use smooth $C^\infty$ RBF/softmax over `alloy_index` & `rib_count`.

```bash
# Layer-A Preflight (all 5 tiers diagnostics)
PYTHONPATH=. python -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge coupled-actuator-nextstate-twin --version 1.0 \
  --kit kits/actuator-twin-template-1.0 --json

# Build + Audit + Export Portable Level-4 Crown Bundle
PYTHONPATH=. python -m carbon.jax_exam_v3.cli build-and-verify-kit \
  --spec-dir kits --challenge coupled-actuator-nextstate-twin --version 1.0 \
  --kit kits/actuator-twin-template-1.0 --out-dir /tmp/actuator10_v3_out
```
