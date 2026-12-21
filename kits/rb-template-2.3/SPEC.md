# `f08-ribbed-bracket` `2.3` — Tensor & Physics Contract

## 1. Dimensions (`ComponentSpec`, `float64`)
- `x_cont` (`29`): indices `[0..6, 8..27, 29, 30]` (`length_mm`, `width_mm`, `thickness_mm`, `rib_height_mm`, `rib_thickness_mm`, `relief_length_mm`, `fillet_radius_mm`, `payload_mass_kg`, `load_angle_deg`, `load_position_in_gap`, `damping_ratio`, `map_share_00..15`, `mount_moment_my_nm`, `mount_shear_fx_n`)
- `x_disc` (`2`): indices `[7, 28]` (`alloy_index in {0, 1, 2}`, `rib_count in {2, 3}`)
- `y_phys` (`24`, `float64`) & `log_sigma` (`24`, `float64`): exact `columns24.json` ordering

## 2. `v3.2` Hardening & Speed Budgets
- `max_nodes = 800`, `float_const_bytes_max = 1024`, `forbid_sub32_float_consts = true`, `0` 2D inline float constants
- `oob_nan_margin = 0.15` (`±15%` out-of-box finite value & gradient check with `oob_positivity_floors`)
- `latency_cpu_ms = 2.5` ms (`CEILING_SECONDS = 0.0025 s`, `SOLVER_SECONDS = 2400 s`)

## 2b. Parameter Bounds & Output Channels (from `exam_v3.json` & `facts.json`)
| Index | Channel | Unit | Kind | Bounds |
|---:|---|---|---|---|
| `0` | `length_mm` | `millimetre` | `continuous` | `[160.0, 260.0]` |
| `1` | `width_mm` | `millimetre` | `continuous` | `[40.0, 110.0]` |
| `2` | `thickness_mm` | `millimetre` | `continuous` | `[2.0, 8.0]` |
| `3` | `rib_height_mm` | `millimetre` | `continuous` | `[8.0, 18.0]` |
| `4` | `rib_thickness_mm` | `millimetre` | `continuous` | `[2.5, 5.5]` |
| `5` | `relief_length_mm` | `millimetre` | `continuous` | `[0.0, 60.0]` |
| `6` | `fillet_radius_mm` | `millimetre` | `continuous` | `[0.5, 2.5]` |
| `7` | `alloy_index` | `index` | `discrete` | `[0.0, 2.0]` |
| `8` | `payload_mass_kg` | `kilogram` | `continuous` | `[0.05, 1.0]` |
| `9` | `load_angle_deg` | `degree` | `continuous` | `[0.0, 45.0]` |
| `10` | `load_position_in_gap` | `dimensionless` | `continuous` | `[-1.0, 1.0]` |
| `11` | `damping_ratio` | `dimensionless` | `continuous` | `[0.005, 0.02]` |
| `12` | `map_share_00` | `dimensionless` | `continuous` | `[0.0, 1.0]` |
| `13` | `map_share_01` | `dimensionless` | `continuous` | `[0.0, 1.0]` |
| `14` | `map_share_02` | `dimensionless` | `continuous` | `[0.0, 1.0]` |
| `15` | `map_share_03` | `dimensionless` | `continuous` | `[0.0, 1.0]` |
| `16` | `map_share_04` | `dimensionless` | `continuous` | `[0.0, 1.0]` |
| `17` | `map_share_05` | `dimensionless` | `continuous` | `[0.0, 1.0]` |
| `18` | `map_share_06` | `dimensionless` | `continuous` | `[0.0, 1.0]` |
| `19` | `map_share_07` | `dimensionless` | `continuous` | `[0.0, 1.0]` |
| `20` | `map_share_08` | `dimensionless` | `continuous` | `[0.0, 1.0]` |
| `21` | `map_share_09` | `dimensionless` | `continuous` | `[0.0, 1.0]` |
| `22` | `map_share_10` | `dimensionless` | `continuous` | `[0.0, 1.0]` |
| `23` | `map_share_11` | `dimensionless` | `continuous` | `[0.0, 1.0]` |
| `24` | `map_share_12` | `dimensionless` | `continuous` | `[0.0, 1.0]` |
| `25` | `map_share_13` | `dimensionless` | `continuous` | `[0.0, 1.0]` |
| `26` | `map_share_14` | `dimensionless` | `continuous` | `[0.0, 1.0]` |
| `27` | `map_share_15` | `dimensionless` | `continuous` | `[0.0, 1.0]` |
| `28` | `rib_count` | `count` | `discrete` | `[2.0, 3.0]` |
| `29` | `mount_moment_my_nm` | `newton_metre` | `continuous` | `[-65.0, 65.0]` |
| `30` | `mount_shear_fx_n` | `newton` | `continuous` | `[-45.0, 45.0]` |

- **Output Channel Order (`y_phys[0..23]`):** `0: worst_dynamic_mm_per_n`, `1: static_tip_mm_per_n`, `2: static_fillet_stress_mpa_per_n`, `3: dynamic_fillet_stress_mpa_per_n`, `4: first_mode_hz`, `5: worst_dynamic_base_mm_per_g`, `6: dynamic_fillet_stress_base_mpa_per_g`, `7: modes_hz_1`, `8: modes_hz_2`, `9: modes_hz_3`, `10: modes_hz_4`, `11: modes_hz_5`, `12: modes_hz_6`, `13: modes_hz_7`, `14: modes_hz_8`, `15: modes_hz_9`, `16: modes_hz_10`, `17: patch_dynamic_frequency_hz`, `18: patch_dynamic_max_principal_at_vm_frequency`, `19: patch_static_max_principal`, `20: tip_static_displacement_mm_per_n_0`, `21: tip_static_displacement_mm_per_n_1`, `22: gauge1_root_plate_exx_per_n`, `23: gauge2_rib_top_exx_per_n`

- **Read-Only Reference Tensors (`kit_tensors`, `0 B` against `float_const_bytes_max`):** `kit['alloy_table']`

## 3. Transferable Thin-Walled Structural Mechanics, Modal Invariance & Wrench Superposition

### A. Scale-Invariant Composite Section, Fillet Concentration & Material Scaling
- **Composite Bending-Torsion-Shear Load Sharing:** Structural response of a thin-walled ribbed cantilever is governed by composite section flexural/torsional rigidity and shear-web load partitioning (`rib_count in {2, 3}`, `length_mm`, `width_mm`, `thickness_mm`, `rib_height_mm`, `rib_thickness_mm`, web relief cutout `relief_length_mm`), localized stress concentration at rib-to-plate junctions (`fillet_radius_mm`), distributed surface load centroid and skew (`map_share_00..15` on the unit simplex), tip payload inertia (`payload_mass_kg`), load vector orientation (`load_angle_deg`, `load_position_in_gap`), and external interface wrenches (`mount_moment_my_nm`, `mount_shear_fx_n`).
- **Discrete Alloy Scaling (`alloy_index in {0, 1, 2}`):** Indexes read-only isotropic elastic modulus, Poisson ratio, density, and strength properties in `kit["alloy_table"]`.

- **Root Web-Relief Cutout & Open-Section Warping Torsion:** Extending the root web relief cutout (`relief_length_mm`) removes rib shear-web continuity near the clamped boundary, transitioning the root region from a stiff ribbed section toward a compliant flat-plate hinge (`thickness_mm`, `width_mm`). Under eccentric surface loading (`load_position_in_gap`, `load_angle_deg`, skewed `map_share_00 .. map_share_15`) and combined biaxial interface wrenches (`mount_moment_my_nm`, `mount_shear_fx_n`), open-section warping torsion and root-plate bending amplify `gauge1_root_plate_exx_per_n`, `patch_static_max_principal`, and tip deflections nonlinearly relative to `gauge2_rib_top_exx_per_n`.
- **Localized Fillet Notch Concentration:** As `fillet_radius_mm` approaches its lower geometric bound relative to `rib_thickness_mm` and `thickness_mm`, localized multiaxial stress concentration at the rib-to-plate and root-collar junctions (`static_fillet_stress_mpa_per_n`, `dynamic_fillet_stress_mpa_per_n`, `patch_dynamic_max_principal_at_vm_frequency`) intensifies sharply even when global flexural compliance (`static_tip_mm_per_n`) shifts modestly.
- **Bending-Torsion-Plate Mode Veering & Peak-Frequency Switching:** Across outer-regime combinations of slender ribs (`rib_height_mm`, `rib_thickness_mm`, `rib_count`), thin baseplates (`thickness_mm`), and tip payload inertia (`payload_mass_kg`), global cantilever bending, warping torsion, and local rib or plate flapping modes veer and exchange order across `modes_hz_1 .. modes_hz_10`. Consequently, the dominant resonant patch frequency (`patch_dynamic_frequency_hz`) and peak dynamic response (`worst_dynamic_mm_per_n`, `worst_dynamic_base_mm_per_g`) can transition smoothly across higher structural modes rather than tracking `first_mode_hz` alone.

### B. Structural & Modal Invariants
- **Modal Ordering & Static-Load Invariance:** Natural vibration frequencies remain strictly positive, monotonically ordered across modes (`first_mode_hz`, `modes_hz_1 .. modes_hz_10`), governed by structural stiffness-to-inertia scaling, and **physically invariant to static external force and interface wrench magnitudes** (`mount_moment_my_nm`, `mount_shear_fx_n`).
- **Elastic Superposition, Convexity & Resonant Damping:** Static displacements, root micro-strains, and principal/von-Mises stresses obey linear-elastic wrench superposition and load-simplex convexity, while dynamic resonant amplification decreases monotonically with `damping_ratio`.
