# High-Speed Centrifugal Refrigerant Impeller 1.0 (`high-speed-centrifugal-refrigerant-impeller@1.0`) — `ComponentSpec` Contract

## 1. Contract & Budgets (`Carbon-JAX v3.2`, `allowlist v8`)
- **Kind:** `component` (`float64`, `max_nodes = 800`, `float_const_bytes_max = 1,024 B`, `forbid_sub32_float_consts = true`, `oob_nan_margin = 0.15`, `latency_cpu_ms = 2.5 ms`)
- **Public Dataset:** `160` sparse 2-way coupled 3D OpenFOAM MRF rotating-passage + tip-clearance + the annulus towards the diffuser (diffuser vanes and volute enter as loss and pressure effects and are not resolved in 3D), 3D CalculiX `C3D10` centrifugal & aerodynamic blade stress/deflection, cavitation inception, compressible labyrinth seal carryover, and 4-pin exterior `Q-DEIM` cases (`train.npz`) + `32` practice cases (`practice.npz`)
- **Entrypoints (`recipe_v3.py`):** `init(key, kit)` and `forward(params, x_cont, x_disc, kit) -> (y_pred, log_sigma)` (`(16,)`, `(16,)`)

## 2. Input Vector (`18` channels: `17` continuous + `1` discrete alloy/refrigerant pairing)
| Index | Channel | Kind | Bounds / Domain | Unit |
|---:|---|---|---|---|
| `0` | `impeller_tip_dia_mm` | `continuous` | `[26.0, 62.0]` | `mm` |
| `1` | `inducer_hub_ratio` | `continuous` | `[0.28, 0.54]` | `1` |
| `2` | `blade_outlet_width_mm` | `continuous` | `[1.8, 6.2]` | `mm` |
| `3` | `blade_backsweep_deg` | `continuous` | `[18.0, 52.0]` | `deg` |
| `4` | `blade_count_equiv` | `continuous` | `[9.0, 17.0]` | `1` |
| `5` | `blade_root_thickness_mm` | `continuous` | `[0.65, 2.20]` | `mm` |
| `6` | `tip_clearance_mm` | `continuous` | `[0.06, 0.34]` | `mm` |
| `7` | `rotational_speed_krpm` | `continuous` | `[80.0, 120.0]` | `krpm` |
| `8` | `mass_flow_kg_s` | `continuous` | `[0.18, 1.45]` | `kg_per_s` |
| `9` | `suction_pressure_kpa` | `continuous` | `[180.0, 920.0]` | `kPa` |
| `10` | `suction_subcooling_c` | `continuous` | `[1.5, 18.0]` | `degC` |
| `11` | `volute_throat_area_ratio` | `continuous` | `[0.65, 1.45]` | `1` |
| `12` | `labyrinth_tooth_count` | `continuous` | `[3.0, 8.0]` | `1` |
| `13` | `labyrinth_radial_clr_mm` | `continuous` | `[0.04, 0.22]` | `mm` |
| `14` | `surface_roughness_um` | `continuous` | `[0.4, 3.6]` | `um` |
| `15` | `diffuser_vane_gap_ratio` | `continuous` | `[1.04, 1.28]` | `1` |
| `16` | `inlet_prewhirl_deg` | `continuous (signed)` | `[-12.0, 24.0]` | `deg` |
| `17` | `impeller_fluid_alloy_disc` | `discrete {0: Ti-6Al-4V + R1233zd(E), 1: Al 7075-T6 + R134a, 2: 17-4PH SS + R513A}` | `[0.0, 2.0]` | `1` |

### Input definitions (what the reference cases do)
- `inducer_hub_ratio` is not a hub-to-tip ratio, despite its name. It sets the radius of the impeller inlet (eye) as a share of the tip radius, so a higher value means a LARGER inlet and more inlet flow area.
- `suction_pressure_kpa` is the absolute (not gauge) pressure at the impeller inlet.
- `volute_throat_area_ratio` is the volute throat area relative to a reference sized for this impeller. A higher value moves the flow at which the volute matches best to a higher flow; away from that flow, losses and the side load on the bearings grow.
- `inlet_prewhirl_deg` is the swirl angle of the flow entering the impeller. Positive means swirl in the direction of rotation, which lowers the pressure rise; negative means swirl against it.

## 3. Output Vector (`16` 3D Aero-Hydraulic, Cavitation, Structural, Seal & `Q-DEIM` Channels)
| Index | Channel | Weight | Unit |
|---:|---|---:|---|
| `0` | `pressure_rise_kpa` | `1.0` | `kPa` |
| `1` | `isentropic_efficiency_pct` | `1.0` | `pct` |
| `2` | `npsh_available_m` | `1.0` | `m` |
| `3` | `npsh_cavitation_margin_m` | `1.0` | `m` |
| `4` | `vapor_void_fraction_peak` | `1.0` | `1` |
| `5` | `blade_root_vonmises_mpa` | `1.0` | `MPa` |
| `6` | `shroud_tip_deflection_um` | `1.0` | `um` |
| `7` | `labyrinth_seal_leakage_g_s` | `1.0` | `g_per_s` |
| `8` | `axial_thrust_force_n` | `1.0` | `N` |
| `9` | `shaft_input_power_kw` | `1.0` | `kW` |
| `10` | `first_blade_passing_margin` | `1.0` | `1` |
| `11` | `bearing_radial_unbalance_n` | `1.0` | `N` |
| `12` | `qdeim_pin1_inducer_p_kpa` | `1.0` | `kPa` |
| `13` | `qdeim_pin2_volute_tongue_p_kpa` | `1.0` | `kPa` |
| `14` | `qdeim_pin3_casing_vib_mps2` | `0.35` | `m_per_s2` |
| `15` | `qdeim_pin4_seal_cavity_p_kpa` | `0.35` | `kPa` |

## 4. Typed MoE Ports (`exam_v3.json`)
- `refrigerant_suction_in`: suction mass flow, suction pressure, suction subcooling, and inlet prewhirl angle (`[8, 9, 10, 16]`)
- `shaft_drive_in`: rotational speed and impeller tip diameter (`[0, 7]`)
- `refrigerant_discharge_out`: pressure rise, efficiency, cavitation margin, and shaft power (`[0, 1, 3, 9]`)
- `qdeim_casing_out`: four exterior casing pressure/vibration virtual sensors (`[12, 13, 14, 15]`)

## 5. Audited Physical Conservation & Monotonicity Gates (`impeller_1_0_v3:check_laws`)
1. **Strict Bounds & Positivity:** `0 < isentropic_efficiency_pct < 100`, `0 < vapor_void_fraction_peak < 1`, and strictly positive `pressure_rise_kpa`, `npsh_available_m`, `blade_root_vonmises_mpa`, `shroud_tip_deflection_um`, `labyrinth_seal_leakage_g_s`, `axial_thrust_force_n`, `shaft_input_power_kw`, `first_blade_passing_margin`, `bearing_radial_unbalance_n`, and all four `qdeim_pin*` channels.
2. **Rotational Speed Law:** Increasing `rotational_speed_krpm` strictly increases `pressure_rise_kpa`, `blade_root_vonmises_mpa`, `shaft_input_power_kw`, and `qdeim_pin2_volute_tongue_p_kpa`, while strictly decreasing `npsh_cavitation_margin_m`.
3. **Suction Pressure & Subcooling Cavitation Law:** Increasing `suction_pressure_kpa` or `suction_subcooling_c` strictly increases `npsh_available_m` and `npsh_cavitation_margin_m`, and strictly decreases `vapor_void_fraction_peak`.
4. **Labyrinth Seal Clearance Law:** Increasing `labyrinth_radial_clr_mm` strictly increases `labyrinth_seal_leakage_g_s` and strictly decreases `isentropic_efficiency_pct`.
5. **Tip Clearance Leakage Law:** Increasing `tip_clearance_mm` strictly decreases `pressure_rise_kpa` and `isentropic_efficiency_pct`.
6. **Blade Root Thickness Stress Law:** Increasing `blade_root_thickness_mm` strictly decreases `blade_root_vonmises_mpa`.

## 6. Local Verification
```bash
PYTHONDONTWRITEBYTECODE=1 python -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge high-speed-centrifugal-refrigerant-impeller --version 1.0 \
  --kit kits/impeller-template-1.0
```
