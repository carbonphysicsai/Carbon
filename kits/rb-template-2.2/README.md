# RB 2.2 Starter Kit (`f08-ribbed-bracket` v2.2 — Native Carbon-JAX v3)

Native **Carbon-JAX v3** starter kit for **`f08-ribbed-bracket` `2.2`**:
- Entrypoint: `kits/rb-template-2.2/rb22_v3_starter.py`
- Config: `kits/rb-template-2.2/recipe_v3.json` (`steps=256`, `learning_rate=0.002`, `polish_lbfgs_steps=30`, `train_fraction=0.85`, `batch_size=64`)
- Descriptor: `kits/f08_ribbed_bracket_2_2/exam_v3.json`

> **Note:** Legacy `rb22_hybrid_starter.py` and `recipe.json` remain alongside for backward-compatible legacy tests; all new `v3` submissions use `rb22_v3_starter.py` + `recipe_v3.json`. See [`../../SN116_CARBON_JAX_V3_UPGRADE.md`](../../SN116_CARBON_JAX_V3_UPGRADE.md) and [`../../REFUSAL_CODES_V3.md`](../../REFUSAL_CODES_V3.md) for the complete 5-tier gate and refusal reference.

---

## 1. Exact Unbatched Interface (`float32`)

```python
init(key, kit) -> {"physics": ..., "trust": ...}
forward(params, x_cont, x_disc, kit) -> (y_phys_24, log_sigma_24)
```

### Continuous Inputs `x_cont` — shape `(27,)`, dtype `float32`
| `x_cont` idx | Raw col | Name | Bounds | Unit |
|---|---|---|---|---|
| `0` | `0` | `length_mm` | `[160.0, 260.0]` | mm |
| `1` | `1` | `width_mm` | `[40.0, 110.0]` | mm |
| `2` | `2` | `thickness_mm` | `[2.0, 8.0]` | mm |
| `3` | `3` | `rib_height_mm` | `[8.0, 18.0]` | mm |
| `4` | `4` | `rib_thickness_mm` | `[2.5, 5.5]` | mm |
| `5` | `5` | `relief_length_mm` | `[0.0, 60.0]` | mm |
| `6` | `6` | `fillet_radius_mm` | `[0.5, 2.5]` | mm |
| `7` | `8` | `payload_mass_kg` | `[0.05, 1.0]` | kg |
| `8` | `9` | `load_angle_deg` | `[0.0, 45.0]` | deg |
| `9` | `10` | `load_position_in_gap` | `[-1.0, 1.0]` | dimensionless |
| `10` | `11` | `damping_ratio` | `[0.005, 0.02]` | dimensionless |
| `11..26` | `12..27` | `map_share_00..15` | `[0.0, 1.0]` (simplex) | dimensionless |

### Discrete Inputs `x_disc` — shape `(2,)`, dtype `int32`
| `x_disc` idx | Raw col | Name | Values |
|---|---|---|---|
| `0` | `7` | `alloy_index` | `{0, 1, 2}` (Al 6061-T6, Steel 4130, Ti-6Al-4V) |
| `1` | `28` | `rib_count` | `{2, 3}` |

### Read-Only `kit` Tensors (`48 B <= 4,096 B`)
| Key | Shape | Dtype | Columns |
|---|---|---|---|
| `kit["alloy_table"]` | `(3, 4)` | `float32` | `[E_mpa, nu, rho_kg_m3, yield_mpa]` for alloys `{0, 1, 2}` |

### Outputs `y_phys_24` & `log_sigma_24` — shape `(24,)`, dtype `float32` (Native Units)
| Index | Output Name | Unit | Law Role |
|---|---|---|---|
| `0` | `worst_dynamic_mm_per_n` | mm/N | `G1, G4, L2, damping` |
| `1` | `static_tip_mm_per_n` | mm/N | `G1, L1, alloy_stiffness` |
| `2` | `static_fillet_stress_mpa_per_n` | MPa/N | `G1, G4, L2` |
| `3` | `dynamic_fillet_stress_mpa_per_n` | MPa/N | `G1, G4, L2, damping` |
| `4` | `first_mode_hz` | Hz | `G1, G2, G3, L3` |
| `5` | `worst_dynamic_base_mm_per_g` | mm/g | `G1, L3` |
| `6` | `dynamic_fillet_stress_base_mpa_per_g` | MPa/g | `G1, G4, L3` |
| `7..16` | `modes_hz_1..10` | Hz | `G1, G2, G3, L3` |
| `17` | `patch_dynamic_frequency_hz` | Hz | `G1, G2, G5 (80..600 Hz)` |
| `18` | `patch_dynamic_max_principal_at_vm_frequency` | MPa/N | `G1, G4` |
| `19` | `patch_static_max_principal` | MPa/N | `G1, G4, L2` |
| `20` | `tip_static_displacement_mm_per_n_0` | mm/N | `G1, L1` |
| `21` | `tip_static_displacement_mm_per_n_1` | mm/N | `G1, L1` |
| `22` | `gauge1_root_plate_exx_per_n` | 1/N | `G1, L1` (virtual gauge @ `(0.25*L, 0, 0)`) |
| `23` | `gauge2_rib_top_exx_per_n` | 1/N | `G1, L1` (virtual gauge @ `(0.25*L, +W/4, t+hr)`) |

---

## 2. Budgets & Quick Verification

- **Param budget**: `<= 131,072 B` (128 KiB; `rb22_v3_starter.py` uses `45,304 B`)
- **Inline float consts**: `<= 8,192 B` at native exam float size (`4 B`/value = `2,048` floats max across all graphs, `float16`/`float32` included; `0 B` in starter)
- **Inline non-float consts**: `<= 256 B` (`0 B` in starter)
- **Scoring & KOTH**: `in_range p90 <= 3.0 U`, Zero-Panel `F1` (`A_c >= 2.25 U`, `floor_u = 0.03 U`), `0.0086` KOTH margin.

```bash
# Layer-A Preflight (all 5 tiers diagnostics)
PYTHONPATH=. python -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge f08-ribbed-bracket --version 2.2 \
  --kit kits/rb-template-2.2 --json

# Build + Audit + Export Portable Level-4 Crown Bundle
PYTHONPATH=. python -m carbon.jax_exam_v3.cli build-and-verify-kit \
  --spec-dir kits --challenge f08-ribbed-bracket --version 2.2 \
  --kit kits/rb-template-2.2 --out-dir /tmp/rb22_v3_out
```
