# Coldplate 1.0 Starter Kit (`ai-coldplate-nextstate-twin` v1.0 — Native Carbon-JAX v3)

Native **Carbon-JAX v3** `StateSpaceSpec` starter kit for **`ai-coldplate-nextstate-twin` `1.0`**:
- Entrypoint: `kits/coldplate-twin-template-1.0/recipe_v3.py`
- Config: `kits/coldplate-twin-template-1.0/recipe_v3.json` (`steps=256`, `learning_rate=0.004`, `polish_lbfgs_steps=20`, `train_fraction=0.85`, `batch_size=64`)
- Descriptor: `kits/ai_coldplate_nextstate_twin_1_0/exam_v3.json` (`tier="server_cdu"`, `dtype="float64"`, `horizon=50`, `dt_s=0.10`)

---

## 1. Exact Unbatched Interface (`float64`, `StateSpaceSpec`)

```python
init(key, kit) -> {"physics": ..., "trust": ...}
init_state(params, theta, obs_0, kit) -> z_0            # (d_z,) with 1 <= d_z <= 64
step(params, z_t, u_t, theta, kit) -> (z_next, y_t, log_sigma_t)
```

### Design Parameters `theta` — shape `(8,)`, dtype `float64`
| Index | Name | Bounds | Unit |
|---|---|---|---|
| `0` | `channel_width_mm` | `[0.22, 0.50]` | mm |
| `1` | `fin_width_mm` | `[0.20, 0.50]` | mm |
| `2` | `channel_depth_mm` | `[1.0, 3.0]` | mm |
| `3` | `base_thickness_mm` | `[0.8, 2.5]` | mm |
| `4` | `tim_thickness_mm` | `[0.03, 0.15]` | mm |
| `5` | `header_area_ratio` | `[1.0, 2.5]` | dimensionless |
| `6` | `ambient_rack_c` | `[22.0, 42.0]` | degC |
| `7` | `split_flow_topology` | `{0, 1}` (bounds `[0.0, 1.0]`) | index |

### Initial Steady Telemetry `obs_0` — shape `(5,)`, dtype `float64`
`(t_edge_diode_0_c, t_inlet_0_c, t_outlet_0_c, delta_p_0_kpa, p_total_0_w)`

### Exogenous Step Controls `u_t` — shape `(6,)`, `T = 50`, `dt = 0.10 s`
`(flow_lpm_t [0.8, 4.5], inlet_c_t [25.0, 42.0], p_rail0_w_t [2.0, 160.0], p_rail1_w_t [2.0, 160.0], p_rail2_w_t [2.0, 160.0], p_rail3_w_t [2.0, 160.0])`

### Read-Only `kit` Tensors (`328 B <= 4,096 B`)
| Key | Shape | Dtype | Contents |
|---|---|---|---|
| `kit["pg25_poly_coeffs"]` | `(5, 4)` | `float64` | Cubic fits for `rho, cp, kappa, log(mu), nu_fd` |
| `kit["stack_nom_props"]` | `(7,)` | `float64` | `[SIDE_CU_M, SIDE_DIE_M, T_SI_M, K_SI, K_CU, K_TIM_NOM, UQD_K_PA_LPM2]` |
| `kit["rail_and_diode_xy_mm"]` | `(5, 2)` | `float64` | 4-rail centers `(+-4.5, +-4.5)` mm + edge diode `(8.0, 0.0)` mm |
| `kit["bt31_leakage_ref"]` | `(4,)` | `float64` | `[T_base_k=304.15, p0_w=19.8, t_scale_k=21.2, q_max_w=145.0]` |

### Outputs `y_t` & `log_sigma_t` — shape `(6,)`, dtype `float64` (Native Units)
| Index | Name | Unit | Physical Role |
|---|---|---|---|
| `0` | `t_junction_peak_c` | degC | `>= t_die_mean_c`, `>= min(inlet_c) - 0.5` |
| `1` | `t_die_mean_c` | degC | Area-weighted die top mean |
| `2` | `t_edge_diode_c` | degC | Perimeter diode at `(8.0, 0.0)` mm |
| `3` | `t_outlet_c` | degC | Coolant outlet temperature |
| `4` | `delta_p_kpa` | kPa | `>= 0`, `split_flow=1 < split_flow=0` |
| `5` | `p_leakage_w` | W | `>= 0`, BT3.1 temperature-dependent leakage |

---

## 2. Budgets & Quick Verification

- **Param budget**: `<= 262,144 B` (`256 KiB`, `tier="server_cdu"`)
- **Warm `step` CPU latency**: `<= 3.1 ms` (`value_and_grad <= 50.0 ms`)
- **Scoring & KOTH**: `in_range p90 <= 3.0 U`, Zero-Panel `F1` (`h_min = 2.25 U`, `floor_u = 0.25 U`), `0.0086` KOTH margin.

```bash
# Layer-A Preflight (all 5 tiers diagnostics)
PYTHONPATH=. python -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge ai-coldplate-nextstate-twin --version 1.0 \
  --kit kits/coldplate-twin-template-1.0 --json

# Build + Audit + Export Portable Level-4 Crown Bundle
PYTHONPATH=. python -m carbon.jax_exam_v3.cli build-and-verify-kit \
  --spec-dir kits --challenge ai-coldplate-nextstate-twin --version 1.0 \
  --kit kits/coldplate-twin-template-1.0 --out-dir /tmp/coldplate10_v3_out
```
