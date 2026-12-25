# Bolted Flange Contact & Fretting Mechanics 1.0 (`bolted-flange-contact-fretting-mechanics@1.0`) — `ComponentSpec` Contract

## 1. Contract & Budgets (`Carbon-JAX v3.2`, `allowlist v8`)
- **Kind:** `component` (`float64`, `max_nodes = 800`, `float_const_bytes_max = 1,024 B`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `latency_cpu_ms = 2.5 ms`, `param_bytes_max = 131,072 B`)
- **Public Dataset:** `160` 3D `CalculiX C3D10` nonlinear contact, bolt pretension, prying, liftoff, Cattaneo-Mindlin micro-slip fretting, cyclic preload loss, and 4-pin exterior strain `Q-DEIM` cases (`train.npz`) + `32` practice cases (`practice.npz`)
- **Entrypoints (`recipe_v3.py`):** `init(key, kit)` and `forward(params, x_cont, x_disc, kit) -> (y_pred, log_sigma)` (`(16,)`, `(16,)`)

## 2. Input Vector (`18` channels: `17` continuous + `1` discrete alloy/gasket class)
| Index | Channel | Kind | Bounds / Domain | Unit |
|---:|---|---|---|---|
| `0` | `flange_od_mm` | `continuous` | `[90.0, 220.0]` | `mm` |
| `1` | `flange_thickness_mm` | `continuous` | `[10.0, 34.0]` | `mm` |
| `2` | `bolt_circle_dia_mm` | `continuous` | `[68.0, 175.0]` | `mm` |
| `3` | `bolt_shank_dia_mm` | `continuous` | `[6.0, 16.0]` | `mm` |
| `4` | `bolt_count_equiv` | `continuous` | `[6.0, 16.0]` | `1` |
| `5` | `initial_bolt_preload_kn` | `continuous` | `[12.0, 85.0]` | `kN` |
| `6` | `external_axial_load_kn` | `continuous` | `[5.0, 140.0]` | `kN` |
| `7` | `external_bending_moment_knm` | `continuous` | `[0.2, 12.5]` | `kN_m` |
| `8` | `cyclic_transverse_shear_kn` | `continuous` | `[0.5, 45.0]` | `kN` |
| `9` | `surface_friction_coeff` | `continuous` | `[0.08, 0.42]` | `1` |
| `10` | `interface_roughness_um` | `continuous` | `[0.4, 4.8]` | `um` |
| `11` | `gasket_compliance_gpa_inv` | `continuous` | `[0.05, 1.80]` | `inv_GPa` |
| `12` | `bolt_edge_distance_ratio` | `continuous` | `[1.25, 2.60]` | `1` |
| `13` | `flange_flatness_crown_um` | `continuous` | `[0.0, 45.0]` | `um` |
| `14` | `operating_delta_t_c` | `continuous` | `[-20.0, 140.0]` | `degC` |
| `15` | `cyclic_load_cycles_log10` | `continuous` | `[3.0, 7.5]` | `1` |
| `16` | `bolt_preload_scatter_frac` | `continuous` | `[0.02, 0.28]` | `1` |
| `17` | `flange_alloy_gasket_disc` | `discrete alloy/gasket class {0: 4340 Steel, 1: 7075-T651 Al, 2: Ti-6Al-4V}` | `[0.0, 2.0]` | `1` |

### Input definitions (what the reference cases do)
- `flange_od_mm` is a nominal size parameter for the flange, not its exact outside diameter. The modelled outer edge always lies outside the bolt holes: it is set by the bolt circle, the bolt size and `bolt_edge_distance_ratio`, with `flange_od_mm` adding to it, and `flange_od_mm` also slightly changes the hub size. When the bolt circle is large compared with `flange_od_mm`, the real edge lies further out than half of `flange_od_mm`; when `flange_od_mm` is large compared with the bolt circle, the edge lies inside half of `flange_od_mm`.
- `bolt_edge_distance_ratio` is a scaling parameter for how much flange material lies outside the bolt holes, scaled by bolt size, with a fixed minimum margin (higher means more material). It is not the measured edge distance divided by the bolt diameter.
- `bolt_count_equiv` is the equivalent number of bolts around the full circle. It scales the total bolt area and clamp force; it does not change the hole pattern.
- `initial_bolt_preload_kn` is the nominal preload of one bolt, not the total. The nominal total clamp force is this value times `bolt_count_equiv`.
- `bolt_preload_scatter_frac` sets how uneven the bolt preloads are around the ring: a smooth pattern, highest on one side and lowest on the opposite side, with the nominal total unchanged.
- `flange_alloy_gasket_disc` selects the flange material and gasket type as one pair: 0 = 4340 steel with a spiral-wound gasket, 1 = 7075-T651 aluminium with a PTFE-filled metal gasket, 2 = Ti-6Al-4V with an Inconel C-ring. The bolts are steel in every class.

## 3. Output Vector (`16` 3D Bolted-Joint Contact, Fretting & Virtual-Strain Channels)
| Index | Channel | Weight | Unit |
|---:|---|---:|---|
| `0` | `prying_force_ratio` | `1.0` | `1` |
| `1` | `flange_max_liftoff_gap_um` | `1.0` | `um` |
| `2` | `contact_area_retained_frac` | `1.0` | `1` |
| `3` | `microslip_annulus_radius_mm` | `1.0` | `mm` |
| `4` | `fretting_damping_loss_factor` | `1.0` | `1` |
| `5` | `fretting_energy_per_cycle_mj` | `1.0` | `mJ` |
| `6` | `bolt_preload_loss_pct` | `1.0` | `pct` |
| `7` | `bolt_peak_bending_stress_mpa` | `1.0` | `MPa` |
| `8` | `flange_fillet_vonmises_mpa` | `1.0` | `MPa` |
| `9` | `joint_axial_stiffness_gn_m` | `1.0` | `GN_per_m` |
| `10` | `joint_bending_stiffness_mnm_rad` | `1.0` | `MN_m_per_rad` |
| `11` | `fretting_fatigue_margin` | `1.0` | `1` |
| `12` | `qdeim_pin1_heel_strain_ue` | `1.0` | `1` |
| `13` | `qdeim_pin2_toe_strain_ue` | `1.0` | `1` |
| `14` | `qdeim_pin3_bolt_shank_strain_ue` | `0.35` | `1` |
| `15` | `qdeim_pin4_saddle_shear_strain_ue` | `0.35` | `1` |

## 4. Typed MoE Ports (`exam_v3.json`)
- `joint_wrench_in`: `external_axial_load_kn`, `external_bending_moment_knm`, `cyclic_transverse_shear_kn`
- `thermal_clamp_in`: `initial_bolt_preload_kn`, `operating_delta_t_c`, `bolt_preload_scatter_frac`
- `flange_compliance_out`: `prying_force_ratio`, `flange_max_liftoff_gap_um`, `contact_area_retained_frac`, `joint_axial_stiffness_gn_m`, `joint_bending_stiffness_mnm_rad`
- `qdeim_strain_out`: `qdeim_pin1_heel_strain_ue`, `qdeim_pin2_toe_strain_ue`, `qdeim_pin3_bolt_shank_strain_ue`, `qdeim_pin4_saddle_shear_strain_ue`

## 5. Audited Physical Conservation & Monotonicity Gates (`flange_1_0_v3:check_laws`)
1. **Physical Bounds & Positivity:** `prying_force_ratio > 1.0`, `0 < contact_area_retained_frac <= 1.0`, `bolt_preload_loss_pct > 0`, and all remaining outputs strictly positive and finite (`±15%` OOB finite on all valid inputs, guarding signed `operating_delta_t_c` smoothly).
2. **Bending Moment & Axial Load Prying/Liftoff Law:** Increasing `external_bending_moment_knm` (`1.5 -> 11.0 kN_m`) or `external_axial_load_kn` (`10.0 -> 125.0 kN`) strictly increases `flange_max_liftoff_gap_um`, `bolt_peak_bending_stress_mpa`, `flange_fillet_vonmises_mpa`, and `qdeim_pin2_toe_strain_ue`, while strictly reducing `contact_area_retained_frac` and `fretting_fatigue_margin`.
3. **Bolt Preload Clamping Law:** Increasing `initial_bolt_preload_kn` (`15.0 -> 78.0 kN`) strictly increases `contact_area_retained_frac` and strictly decreases `flange_max_liftoff_gap_um`.
4. **Cyclic Transverse Shear Fretting Law:** Increasing `cyclic_transverse_shear_kn` (`2.0 -> 40.0 kN`) strictly increases `fretting_energy_per_cycle_mj`, `bolt_preload_loss_pct`, and `qdeim_pin4_saddle_shear_strain_ue`.
5. **Flange Flexural Thickness Law:** Increasing `flange_thickness_mm` (`12.0 -> 32.0 mm`) strictly increases `joint_bending_stiffness_mnm_rad` and strictly decreases `prying_force_ratio`.

## 6. Local Verification
```bash
PYTHONDONTWRITEBYTECODE=1 python -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge bolted-flange-contact-fretting-mechanics --version 1.0 \
  --kit kits/flange-template-1.0
```
