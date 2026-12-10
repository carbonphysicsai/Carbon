# Electric Motor Magnetics 1.11 Starter Kit (`Carbon-JAX v3`)

Native **Carbon-JAX v3** starter kit for **`electric-motor-magnetics` `1.11`**:
- Entrypoint: `kits/motor-template-1.11/motor111_v3_starter.py`
- Config: `kits/motor-template-1.11/recipe_v3.json` (`steps=256`, `learning_rate=0.002`, `polish_lbfgs_steps=30`, `train_fraction=0.85`, `batch_size=64`)
- Descriptor: `kits/motor_1_11/exam_v3.json`

> **Note:** Legacy `motor111_hybrid_starter.py` and `recipe.json` remain alongside for backward-compatible legacy tests; all new `v3` submissions use `motor111_v3_starter.py` + `recipe_v3.json`. See [`../MINER_PLAYBOOK_V3.md`](../MINER_PLAYBOOK_V3.md) for the complete 5-tier gate reference.

---

## 1. Exact Unbatched Interface (`float64`)

```python
init(key, kit) -> {"physics": ..., "trust": ...}
forward(params, x_cont, x_disc, kit) -> (y_phys_248, log_sigma_11)
```

### Continuous Inputs `x_cont` — shape `(20,)`, dtype `float64` (`x_disc` shape `(0,)`)
| `x_cont` idx | Name | Bounds | Unit |
|---|---|---|---|
| `0` | `magnet_mm` | `[1.5, 4.0]` | mm |
| `1` | `embrace` | `[0.55, 0.95]` | dimensionless |
| `2` | `airgap_mm` | `[0.3, 1.0]` | mm |
| `3` | `slot_open_deg` | `[1.0, 6.0]` | deg |
| `4` | `tooth_mm` | `[2.5, 5.0]` | mm |
| `5` | `slot_bottom_mm` | `[34.0, 42.0]` | mm |
| `6` | `current_density_a_mm2` | `[0.0, 24.0]` | A/mm² |
| `7` | `current_angle_deg` | `[-5.0, 48.0]` | deg |
| `8` | `br_t` | `[1.05, 1.40]` | T |
| `9` | `mur_m` | `[1.00, 1.10]` | dimensionless |
| `10..17` | `magnet_br_scale_1..8` | `[0.75, 1.05]` | dimensionless |
| `18` | `speed_rpm` | `[500.0, 6000.0]` | rpm |
| `19` | `housing_temp_c` | `[25.0, 85.0]` | °C |

### Read-Only `kit` Tensors (`608 B <= 4,096 B`)
| Key | Shape | Dtype | Contents |
|---|---|---|---|
| `kit["rotor_angles_rad"]` | `(60,)` | `float64` | 60 rotor mechanical angles over `[0, 15 deg)` (`0..0.257436 rad`) |
| `kit["machine_dims"]` | `(7,)` | `float64` | `[poles=8.0, slots=24.0, r_rotor=25.6, tip_h=0.6, wedge_h=0.34, stack_len=35.0, turns=104.0]` |
| `kit["thermal_consts"]` | `(9,)` | `float64` | `[t_ref_c=55.0, rho0_cu=1.724e-8, alpha_cu=0.00393, slot_fill=0.45, k_air=0.026, nu_air=1.72e-5, winding_peak_limit_c=180.0, magnet_peak_limit_c=150.0, magnet_b5_demag_knee_t=0.25]` |

### Physics Outputs `y_phys_248` — shape `(248,)`, dtype `float64` (Native Units)
| Index | Output Name | Unit |
|---|---|---|
| `0..59` | `torque_nm_00..59` | N·m |
| `60..119` | `phase_flux_linkage_wb_a_00..59` | Wb |
| `120..179` | `phase_flux_linkage_wb_b_00..59` | Wb |
| `180..239` | `phase_flux_linkage_wb_c_00..59` | Wb |
| `240` | `magnet_min_b_t` | T |
| `241` | `magnet_b5_t` | T |
| `242` | `iron_and_magnet_loss_w_per_m` | W/m |
| `243` | `winding_temp_c` | °C |
| `244` | `magnet_temp_c` | °C |
| `245` | `limit_crossing_j` | A/mm² (`>= 0`) |
| `246` | `winding_peak_temp_c` | °C |
| `247` | `magnet_peak_temp_c` | °C |

### Trust Head `log_sigma_11` — shape `(11,)`, dtype `float64`
Matches `carbon.scoring.motor111_curve_trust.OUTPUTS` in exact order:
`0: mean_torque_nm`, `1: ripple_pk_pk_nm`, `2: back_emf_open_circuit`, `3: ke_ll_loaded`, `4: magnet_b5_t`, `5: iron_and_magnet_loss_w_per_m`, `6: winding_temp_c`, `7: magnet_temp_c`, `8: limit_crossing_j`, `9: winding_peak_temp_c`, `10: magnet_peak_temp_c`.

---

## 2. Budgets & Quick Verification

- **Param budget**: `<= 131,072 B` (128 KiB; `motor111_v3_starter.py` uses `59,256 B`)
- **Inline float consts**: `<= 8,192 B` at native exam float size (`8 B`/value = `1,024` floats max across all graphs, `float16`/`float32` included) (`0 B` in starter)
- **Inline non-float consts**: `<= 256 B` (`0 B` in starter)
- **Scoring & KOTH**: `in_range p90 <= 3.0 U`, Zero-Panel `F1` (`A_c >= 2.25 U`, `floor_u = 0.03 U`), `0.0086` KOTH margin.

```bash
# Layer-A Preflight (all 5 tiers diagnostics)
PYTHONPATH=. python -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge electric-motor-magnetics --version 1.11 \
  --kit kits/motor-template-1.11 --json

# Build + Audit + Export Portable Level-4 Crown Bundle
PYTHONPATH=. python -m carbon.jax_exam_v3.cli build-and-verify-kit \
  --spec-dir kits --challenge electric-motor-magnetics --version 1.11 \
  --kit kits/motor-template-1.11 --out-dir /tmp/motor111_v3_out
```
