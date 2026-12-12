# QDD 3D End-Winding Overhang & High-Frequency AC Slot Eddy (`1.0`)

**Challenge ID:** `qdd-3d-endwinding-and-ac-slot-eddy` · **Version:** `1.0` · **Contract:** `ComponentSpec` (`float64`) · **Endpoint:** `https://endwinding-1-0.carbonphysics.ai`

Coupled high-frequency AC slot copper loss + 3D potted end-winding overhang thermal surrogate for quasi-direct-drive actuators, predicting AC/DC winding losses, overhang hotspot temperatures, potting shear stress, and 8 polar/axial thermal field harmonics.

## 1. 3-Command Miner Quickstart

```bash
# 1) Local non-short-circuiting Layer-A preflight audit
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits \
  --challenge qdd-3d-endwinding-and-ac-slot-eddy \
  --version 1.0 \
  --kit kits/qdd-3d-endwinding-and-ac-slot-eddy-template-1.0 \
  --json

# 2) Deterministic local train, audit & portable Level-4 export
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli build-and-verify-kit \
  --spec-dir kits \
  --challenge qdd-3d-endwinding-and-ac-slot-eddy \
  --version 1.0 \
  --kit kits/qdd-3d-endwinding-and-ac-slot-eddy-template-1.0 \
  --out-dir /tmp/qdd_verify

# 3) Submit via your running carbon-miner-signer (--enable-fee-burns finney)
CARBON_CHAIN_NETWORK=finney PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/submit_v3_mainnet.py \
  --hotkey <YOUR_REGISTERED_SS58_HOTKEY> \
  --challenge qdd-3d-endwinding-and-ac-slot-eddy \
  --version 1.0 \
  --kit kits/qdd-3d-endwinding-and-ac-slot-eddy-template-1.0
```

## 2. Public Data & Contract Budgets

- **Public Training Set (`train.npz`):** `288` rows (`float64`), SHA-256 `0566f5bfcf6019c08341071f8104b7acb98a36d0c3e3c97866c2613098ab17ea`.
- **Public Practice Set (`practice.npz`):** `48` rows (`float64`), SHA-256 `5d67ec4a0cc2693add704ee313e2b1720d92457e46b091ee9da1d1ed84605c2f`.
- **Graph & Latency Budgets:** `max_nodes <= 800` · `param_bytes <= 131,072 B` (`128 KiB`) · inline float constants `<= 1024 B` (`128` `float64` scalars, `forbid_sub32_float_consts: true`) · warm single-case CPU `forward <= 2.5 ms` & `value_and_grad <= 50.0 ms`.
- **Smoothness & Out-of-Box Domain Safety:** Unbatched single-case `forward(params, x_cont, x_disc, kit) -> (y_phys, log_sigma)` in native physical units; smooth $C^\infty$ graph (`0` banned `SLOP_OPS`); disjoint `params['trust']` head; finite predictions, positive uncertainty, and finite gradients across **`±15%` OOB** perturbations on every continuous input.

## 3. Input Vector (`11` Features)

| Index | Name | Kind | Public Design Bounds (`[min, max]`) | Units |
|---:|---|---|---|---|
| `0` | `stack_length_mm` | `x_cont[0]` (`float64`) | `[12.0, 60.0]` | `millimetre` |
| `1` | `overhang_length_mm` | `x_cont[1]` (`float64`) | `[8.0, 26.0]` | `millimetre` |
| `2` | `strand_height_mm` | `x_cont[2]` (`float64`) | `[0.6, 2.4]` | `millimetre` |
| `3` | `strand_width_mm` | `x_cont[3]` (`float64`) | `[0.8, 3.2]` | `millimetre` |
| `4` | `layers_per_slot` | `x_cont[4]` (`float64`) | `[4.0, 14.0]` | `dimensionless` |
| `5` | `slot_opening_mm` | `x_cont[5]` (`float64`) | `[1.2, 4.2]` | `millimetre` |
| `6` | `potting_k_w_mk` | `x_cont[6]` (`float64`) | `[0.08, 2.6]` | `watt_per_metre_kelvin` |
| `7` | `fundamental_freq_hz` | `x_cont[7]` (`float64`) | `[120.0, 1600.0]` | `hertz` |
| `8` | `pwm_ripple_ratio` | `x_cont[8]` (`float64`) | `[0.02, 0.28]` | `dimensionless` |
| `9` | `current_density_a_mm2` | `x_cont[9]` (`float64`) | `[1.0, 24.0]` | `ampere_per_square_millimetre` |
| `10` | `housing_temp_c` | `x_cont[10]` (`float64`) | `[25.0, 90.0]` | `celsius` |

## 4. Output Vector & `sigma_floor` (`18` Channels)

| Index | Output Name | Units | `sigma_floor` |
|---:|---|---|---:|
| `0` | `k_ac_loss_ratio` | `dimensionless` | `0.003` |
| `1` | `p_cu_dc_w` | `watt` | `0.25` |
| `2` | `p_cu_ac_total_w` | `watt` | `0.35` |
| `3` | `t_active_slot_mean_c` | `celsius` | `0.05` |
| `4` | `t_endwinding_peak_c` | `celsius` | `0.06` |
| `5` | `dt_endturn_over_stack_c` | `celsius` | `0.015` |
| `6` | `axial_housing_heat_fraction` | `dimensionless` | `0.002` |
| `7` | `torque_axial_fringing_factor` | `dimensionless` | `0.0005` |
| `8` | `potting_peak_shear_mpa` | `megapascal` | `0.003` |
| `9` | `r_th_endwinding_k_w` | `kelvin_per_watt` | `0.0008` |
| `10` | `endw_harm_c0_c` | `celsius` | `0.05` |
| `11` | `endw_harm_c1_c` | `celsius` | `0.004` |
| `12` | `endw_harm_s1_c` | `celsius` | `0.003` |
| `13` | `endw_harm_c2_c` | `celsius` | `0.002` |
| `14` | `endw_harm_s2_c` | `celsius` | `0.002` |
| `15` | `endw_harm_c4_c` | `celsius` | `0.002` |
| `16` | `endw_axial_skew_c` | `celsius` | `0.002` |
| `17` | `slot_crown_dt_c` | `celsius` | `0.02` |

## 5. Published `kit` Tensors & Audited Physical Laws

- **Zero-cost published `kit` tensors:** `kit['cu_potting_consts']`.
- **Off-Bank Physical Law Audit (`endwinding_ac_eddy_potting_hierarchy`):**
  - **AC/DC loss hierarchy (`k_ac_loss_ratio >= 1.0`, `p_cu_ac_total_w >= p_cu_dc_w > 0`)**: AC loss ratio and total AC copper loss strictly increase with `fundamental_freq_hz`.
  - **Overhang thermal hierarchy (`t_endwinding_peak_c >= t_active_slot_mean_c >= housing_temp_c`)**: Overhang hotspot peak bounds active slot mean and housing boundary temperatures, with `axial_housing_heat_fraction in (0, 1)` and `torque_axial_fringing_factor in [0.5, 1.0]`.
  - **Potting conduction & current-density laws**: Increasing `potting_k_w_mk` reduces `t_endwinding_peak_c`, `dt_endturn_over_stack_c`, and `r_th_endwinding_k_w` while raising axial heat fraction; increasing `current_density_a_mm2` raises losses and temperatures.
