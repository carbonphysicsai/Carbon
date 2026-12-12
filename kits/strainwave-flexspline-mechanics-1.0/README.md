# Strain-Wave Flexspline Cup Buckling, Fatigue & Torsion (`1.0`)

**Challenge ID:** `strainwave-flexspline-mechanics` · **Version:** `1.0` · **Contract:** `ComponentSpec` (`float64`) · **Endpoint:** `https://flexspline-1-0.carbonphysics.ai`

Coupled 3D thin-wall cup flexspline structural & buckling surrogate under elliptical wave-generator deflection, transmitted output torque, overturning tilt moment, and housing bore ovalization.

## 1. 3-Command Miner Quickstart

```bash
# 1) Local non-short-circuiting Layer-A preflight audit
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits \
  --challenge strainwave-flexspline-mechanics \
  --version 1.0 \
  --kit kits/strainwave-flexspline-mechanics-template-1.0 \
  --json

# 2) Deterministic local train, audit & portable Level-4 export
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli build-and-verify-kit \
  --spec-dir kits \
  --challenge strainwave-flexspline-mechanics \
  --version 1.0 \
  --kit kits/strainwave-flexspline-mechanics-template-1.0 \
  --out-dir /tmp/strainwave_verify

# 3) Submit via your running carbon-miner-signer (--enable-fee-burns finney)
CARBON_CHAIN_NETWORK=finney PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/submit_v3_mainnet.py \
  --hotkey <YOUR_REGISTERED_SS58_HOTKEY> \
  --challenge strainwave-flexspline-mechanics \
  --version 1.0 \
  --kit kits/strainwave-flexspline-mechanics-template-1.0
```

## 2. Public Data & Contract Budgets

- **Public Training Set (`train.npz`):** `288` rows (`float64`), SHA-256 `1ff434677dc37368a9a0dba7ffb0eaa3a0f026d98fe489dd8c413325ffd472f0`.
- **Public Practice Set (`practice.npz`):** `48` rows (`float64`), SHA-256 `d16156ca1a67e3a7a30fa668f4e0a5fccf794995029c3a33f2c786747f963d7d`.
- **Graph & Latency Budgets:** `max_nodes <= 800` · `param_bytes <= 131,072 B` (`128 KiB`) · inline float constants `<= 1024 B` (`128` `float64` scalars, `forbid_sub32_float_consts: true`) · warm single-case CPU `forward <= 2.5 ms` & `value_and_grad <= 50.0 ms`.
- **Smoothness & Out-of-Box Domain Safety:** Unbatched single-case `forward(params, x_cont, x_disc, kit) -> (y_phys, log_sigma)` in native physical units; smooth $C^\infty$ graph (`0` banned `SLOP_OPS`); disjoint `params['trust']` head; finite predictions, positive uncertainty, and finite gradients across **`±15%` OOB** perturbations on every continuous input.

## 3. Input Vector (`10` Features)

| Index | Name | Kind | Public Design Bounds (`[min, max]`) | Units |
|---:|---|---|---|---|
| `0` | `pitch_radius_mm` | `x_cont[0]` (`float64`) | `[22.0, 55.0]` | `millimetre` |
| `1` | `cup_length_mm` | `x_cont[1]` (`float64`) | `[18.0, 52.0]` | `millimetre` |
| `2` | `wall_thickness_mm` | `x_cont[2]` (`float64`) | `[0.25, 0.68]` | `millimetre` |
| `3` | `rim_thickness_mm` | `x_cont[3]` (`float64`) | `[0.55, 1.4]` | `millimetre` |
| `4` | `diaphragm_fillet_mm` | `x_cont[4]` (`float64`) | `[0.45, 2.2]` | `millimetre` |
| `5` | `radial_cam_deflection_mm` | `x_cont[5]` (`float64`) | `[0.18, 0.62]` | `millimetre` |
| `6` | `transmitted_torque_nm` | `x_cont[6]` (`float64`) | `[5.0, 140.0]` | `newton_metre` |
| `7` | `tilt_moment_nm` | `x_cont[7]` (`float64`) | `[0.0, 45.0]` | `newton_metre` |
| `8` | `bore_ovalization_um` | `x_cont[8]` (`float64`) | `[0.0, 24.0]` | `micrometre` |
| `9` | `steel_grade_index` | `x_disc[0]` (`int32`) | `[0.0, 2.0]` | `index` |

## 4. Output Vector & `sigma_floor` (`10` Channels)

| Index | Output Name | Units | `sigma_floor` |
|---:|---|---|---:|
| `0` | `buckling_load_factor` | `dimensionless` | `0.02` |
| `1` | `root_fillet_alt_vm_mpa` | `megapascal` | `0.8` |
| `2` | `rim_tooth_root_vm_mpa` | `megapascal` | `1.2` |
| `3` | `crossland_fatigue_safety_factor` | `dimensionless` | `0.02` |
| `4` | `k_torsion_nm_per_rad` | `newton_metre_per_radian` | `15.0` |
| `5` | `torsional_windup_arcmin` | `arcminute` | `0.05` |
| `6` | `wave_gen_radial_load_n` | `newton` | `1.5` |
| `7` | `diaphragm_axial_reaction_n` | `newton` | `1.0` |
| `8` | `peak_ovalization_strain` | `dimensionless` | `2e-06` |
| `9` | `friction_hysteresis_loss_w` | `watt` | `0.005` |

## 5. Published `kit` Tensors & Audited Physical Laws

- **Zero-cost published `kit` tensors:** `kit['flex_steel_table']`.
- **Off-Bank Physical Law Audit (`flexspline_buckling_fatigue_windup`):**
  - **Torque scaling laws**: Increasing `transmitted_torque_nm` strictly lowers `buckling_load_factor` and `crossland_fatigue_safety_factor` while increasing rim tooth-root stress and `torsional_windup_arcmin`.
  - **Wall thickness & cam ovalization laws**: Increasing `wall_thickness_mm` raises torsional stiffness, radial bearing load, and buckling load factor; increasing `radial_cam_deflection_mm` raises ovalization strain, radial load, and root-fillet alternating stress.
  - **Steel grade table & positivity**: Discrete `steel_grade_index` (`0..2`) indexes `kit['flex_steel_table']`, and all 10 outputs remain strictly positive across `±15%` OOB probes.
