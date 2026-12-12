# CoWoS Package Warpage & Compliant TIM Mechanics (`1.0`)

**Challenge ID:** `package-warpage-tim-mechanics` · **Version:** `1.0` · **Contract:** `ComponentSpec` (`float64`) · **Endpoint:** `https://warpage-1-0.carbonphysics.ai`

Coupled 3D thermo-mechanical silicon/substrate/TIM/cold-plate assembly surrogate under bolt clamping and operating thermal excursion, predicting spatial bond-line thickness (`BLT`), contact pressure, liftoff fraction, die tensile stress, and effective/hotspot `R_TIM`.

## 1. 3-Command Miner Quickstart

```bash
# 1) Local non-short-circuiting Layer-A preflight audit
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits \
  --challenge package-warpage-tim-mechanics \
  --version 1.0 \
  --kit kits/package-warpage-tim-mechanics-template-1.0 \
  --json

# 2) Deterministic local train, audit & portable Level-4 export
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli build-and-verify-kit \
  --spec-dir kits \
  --challenge package-warpage-tim-mechanics \
  --version 1.0 \
  --kit kits/package-warpage-tim-mechanics-template-1.0 \
  --out-dir /tmp/package_verify

# 3) Submit via your running carbon-miner-signer (--enable-fee-burns finney)
CARBON_CHAIN_NETWORK=finney PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/submit_v3_mainnet.py \
  --hotkey <YOUR_REGISTERED_SS58_HOTKEY> \
  --challenge package-warpage-tim-mechanics \
  --version 1.0 \
  --kit kits/package-warpage-tim-mechanics-template-1.0
```

## 2. Public Data & Contract Budgets

- **Public Training Set (`train.npz`):** `288` rows (`float64`), SHA-256 `4efb51987daf853cc01cbc15e68d7929c84d62e380b2e8167719d5d3f82bd2a3`.
- **Public Practice Set (`practice.npz`):** `48` rows (`float64`), SHA-256 `8fbfefb1ad20b683b760065e30edc21b9b092a78ae76fc1b099cdbb55c7cb195`.
- **Graph & Latency Budgets:** `max_nodes <= 800` · `param_bytes <= 131,072 B` (`128 KiB`) · inline float constants `<= 1024 B` (`128` `float64` scalars, `forbid_sub32_float_consts: true`) · warm single-case CPU `forward <= 2.5 ms` & `value_and_grad <= 50.0 ms`.
- **Smoothness & Out-of-Box Domain Safety:** Unbatched single-case `forward(params, x_cont, x_disc, kit) -> (y_phys, log_sigma)` in native physical units; smooth $C^\infty$ graph (`0` banned `SLOP_OPS`); disjoint `params['trust']` head; finite predictions, positive uncertainty, and finite gradients across **`±15%` OOB** perturbations on every continuous input.

## 3. Input Vector (`11` Features)

| Index | Name | Kind | Public Design Bounds (`[min, max]`) | Units |
|---:|---|---|---|---|
| `0` | `package_side_mm` | `x_cont[0]` (`float64`) | `[45.0, 85.0]` | `millimetre` |
| `1` | `die_thickness_mm` | `x_cont[1]` (`float64`) | `[0.55, 0.95]` | `millimetre` |
| `2` | `substrate_thickness_mm` | `x_cont[2]` (`float64`) | `[0.9, 2.2]` | `millimetre` |
| `3` | `coldplate_base_mm` | `x_cont[3]` (`float64`) | `[1.0, 3.5]` | `millimetre` |
| `4` | `tim_nominal_blt_um` | `x_cont[4]` (`float64`) | `[30.0, 150.0]` | `micrometre` |
| `5` | `tim_modulus_mpa` | `x_cont[5]` (`float64`) | `[0.8, 12.0]` | `megapascal` |
| `6` | `tim_k_bulk_w_mk` | `x_cont[6]` (`float64`) | `[2.5, 10.0]` | `watt_per_metre_kelvin` |
| `7` | `bolt_preload_n` | `x_cont[7]` (`float64`) | `[120.0, 680.0]` | `newton` |
| `8` | `delta_t_operating_c` | `x_cont[8]` (`float64`) | `[25.0, 85.0]` | `celsius` |
| `9` | `void_area_fraction` | `x_cont[9]` (`float64`) | `[0.0, 0.28]` | `dimensionless` |
| `10` | `substrate_cte_ppm_k` | `x_cont[10]` (`float64`) | `[11.0, 18.5]` | `parts_per_million_per_kelvin` |

## 4. Output Vector & `sigma_floor` (`12` Channels)

| Index | Output Name | Units | `sigma_floor` |
|---:|---|---|---:|
| `0` | `dome_bow_um` | `micrometre` | `0.25` |
| `1` | `blt_center_um` | `micrometre` | `0.2` |
| `2` | `blt_corner_min_um` | `micrometre` | `0.2` |
| `3` | `contact_pressure_mean_mpa` | `megapascal` | `0.003` |
| `4` | `corner_liftoff_fraction` | `dimensionless` | `0.0003` |
| `5` | `tim_peak_shear_mpa` | `megapascal` | `0.003` |
| `6` | `tim_peak_peel_mpa` | `megapascal` | `0.003` |
| `7` | `die_max_tensile_mpa` | `megapascal` | `0.15` |
| `8` | `r_tim_eff_k_m2_w` | `kelvin_square_metre_per_watt` | `2e-07` |
| `9` | `r_tim_hotspot_k_m2_w` | `kelvin_square_metre_per_watt` | `4e-07` |
| `10` | `bow_edge_mid_um` | `micrometre` | `0.15` |
| `11` | `blt_quadrant_skew_um` | `micrometre` | `0.01` |

## 5. Published `kit` Tensors & Audited Physical Laws

- **Zero-cost published `kit` tensors:** `kit['stack_elastic_cte']`.
- **Off-Bank Physical Law Audit (`warpage_tim_blt_preload_monotonicity`):**
  - **Positivity & `R_TIM` hierarchy**: Bow, `BLT`, contact pressure, stresses, and `r_tim_hotspot_k_m2_w >= r_tim_eff_k_m2_w > 0` remain strictly physical, with `corner_liftoff_fraction in [0, 1]`.
  - **Bolt preload compression law**: Increasing `bolt_preload_n` increases mean TIM contact pressure while compressing center `BLT` and lowering `r_tim_eff_k_m2_w`.
  - **Thermal excursion & TIM material laws**: Higher `delta_t_operating_c` increases package bow and TIM shear/die tensile stress; higher `void_area_fraction` raises `R_TIM`, while higher `tim_k_bulk_w_mk` lowers `R_TIM`.
