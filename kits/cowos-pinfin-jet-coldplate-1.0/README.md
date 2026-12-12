# CoWoS Pin-Fin & Multi-Slot Jet Cold-Plate (`1.0`)

**Challenge ID:** `cowos-pinfin-jet-coldplate` · **Version:** `1.0` · **Contract:** `ComponentSpec` (`float64`) · **Endpoint:** `https://cowos-1-0.carbonphysics.ai`

Coupled 3D liquid-cooled multi-die CoWoS Logic + HBM4 thermal-hydraulic component surrogate predicting scalar junction/coolant metrics and 8 orthonormal 2D `21x21` `DieTop` POD spatial temperature modes.

## 1. 3-Command Miner Quickstart

```bash
# 1) Local non-short-circuiting Layer-A preflight audit
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits \
  --challenge cowos-pinfin-jet-coldplate \
  --version 1.0 \
  --kit kits/cowos-pinfin-jet-coldplate-template-1.0 \
  --json

# 2) Deterministic local train, audit & portable Level-4 export
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli build-and-verify-kit \
  --spec-dir kits \
  --challenge cowos-pinfin-jet-coldplate \
  --version 1.0 \
  --kit kits/cowos-pinfin-jet-coldplate-template-1.0 \
  --out-dir /tmp/cowos_verify

# 3) Submit via your running carbon-miner-signer (--enable-fee-burns finney)
CARBON_CHAIN_NETWORK=finney PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/submit_v3_mainnet.py \
  --hotkey <YOUR_REGISTERED_SS58_HOTKEY> \
  --challenge cowos-pinfin-jet-coldplate \
  --version 1.0 \
  --kit kits/cowos-pinfin-jet-coldplate-template-1.0
```

## 2. Public Data & Contract Budgets

- **Public Training Set (`train.npz`):** `288` rows (`float64`), SHA-256 `b029074fb6cc9817b97754d014b3220f5bca627fff5e1922f9597f135d5611f5`.
- **Public Practice Set (`practice.npz`):** `48` rows (`float64`), SHA-256 `7c88bc276044f515dec2417861b4171f89962563454187c16c8fd954b02e2d1c`.
- **Graph & Latency Budgets:** `max_nodes <= 800` · `param_bytes <= 131,072 B` (`128 KiB`) · inline float constants `<= 1024 B` (`128` `float64` scalars, `forbid_sub32_float_consts: true`) · warm single-case CPU `forward <= 2.5 ms` & `value_and_grad <= 50.0 ms`.
- **Smoothness & Out-of-Box Domain Safety:** Unbatched single-case `forward(params, x_cont, x_disc, kit) -> (y_phys, log_sigma)` in native physical units; smooth $C^\infty$ graph (`0` banned `SLOP_OPS`); disjoint `params['trust']` head; finite predictions, positive uncertainty, and finite gradients across **`±15%` OOB** perturbations on every continuous input.

## 3. Input Vector (`12` Features)

| Index | Name | Kind | Public Design Bounds (`[min, max]`) | Units |
|---:|---|---|---|---|
| `0` | `logic_power_w` | `x_cont[0]` (`float64`) | `[350.0, 1400.0]` | `watt` |
| `1` | `hbm4_total_power_w` | `x_cont[1]` (`float64`) | `[80.0, 360.0]` | `watt` |
| `2` | `flow_lpm` | `x_cont[2]` (`float64`) | `[1.2, 6.0]` | `litre_per_minute` |
| `3` | `inlet_temp_c` | `x_cont[3]` (`float64`) | `[25.0, 45.0]` | `celsius` |
| `4` | `pin_diameter_mm` | `x_cont[4]` (`float64`) | `[0.3, 0.9]` | `millimetre` |
| `5` | `pin_pitch_mm` | `x_cont[5]` (`float64`) | `[0.65, 1.8]` | `millimetre` |
| `6` | `pin_height_mm` | `x_cont[6]` (`float64`) | `[1.2, 3.8]` | `millimetre` |
| `7` | `jet_slot_width_mm` | `x_cont[7]` (`float64`) | `[0.8, 2.8]` | `millimetre` |
| `8` | `base_thickness_mm` | `x_cont[8]` (`float64`) | `[0.8, 2.6]` | `millimetre` |
| `9` | `r_tim_k_m2_w` | `x_cont[9]` (`float64`) | `[1.5e-05, 9e-05]` | `kelvin_square_metre_per_watt` |
| `10` | `logic_hotspot_skew` | `x_cont[10]` (`float64`) | `[1.0, 2.4]` | `dimensionless` |
| `11` | `hbm_gap_mm` | `x_cont[11]` (`float64`) | `[0.4, 2.2]` | `millimetre` |

## 4. Output Vector & `sigma_floor` (`18` Channels)

| Index | Output Name | Units | `sigma_floor` |
|---:|---|---|---:|
| `0` | `t_logic_peak_c` | `celsius` | `0.05` |
| `1` | `t_logic_mean_c` | `celsius` | `0.05` |
| `2` | `t_hbm4_max_c` | `celsius` | `0.05` |
| `3` | `delta_p_kpa` | `kilopascal` | `0.08` |
| `4` | `dt_jet_to_perimeter_c` | `celsius` | `0.05` |
| `5` | `h_eff_pinbank_w_m2k` | `watt_per_square_metre_kelvin` | `15.0` |
| `6` | `r_th_logic_k_w` | `kelvin_per_watt` | `0.0001` |
| `7` | `r_bleed_logic_to_hbm_k_w` | `kelvin_per_watt` | `5e-05` |
| `8` | `t_fluid_out_c` | `celsius` | `0.03` |
| `9` | `q_flux_logic_w_m2` | `watt_per_square_metre` | `500.0` |
| `10` | `dietop_pod_0_c` | `celsius` | `0.04` |
| `11` | `dietop_pod_1_c` | `celsius` | `0.04` |
| `12` | `dietop_pod_2_c` | `celsius` | `0.04` |
| `13` | `dietop_pod_3_c` | `celsius` | `0.04` |
| `14` | `dietop_pod_4_c` | `celsius` | `0.04` |
| `15` | `dietop_pod_5_c` | `celsius` | `0.04` |
| `16` | `dietop_pod_6_c` | `celsius` | `0.04` |
| `17` | `dietop_pod_7_c` | `celsius` | `0.04` |

## 5. Published `kit` Tensors & Audited Physical Laws

- **Zero-cost published `kit` tensors:** `kit['cowos_footprint_mm']`, `kit['dietop_pod_1d']`, `kit['pg25_ref_props']`.
- **Off-Bank Physical Law Audit (`cowos_jet_pinfin_bleed_passivity`):**
  - **Thermal hierarchy (`T_peak >= T_mean`, temperatures bounded by `T_inlet`)**: Peak Logic die temperature strictly bounds mean die temperature across the design box.
  - **Coolant flow monotonicity**: Increasing `flow_lpm` strictly increases hydraulic pressure drop & effective heat-transfer coefficient while reducing Logic, HBM4, and outlet coolant temperatures.
  - **Power & `R_TIM` monotonicity**: Increasing `logic_power_w` or `r_tim_k_m2_w` monotonically raises Logic junction temperature and thermal resistance.
