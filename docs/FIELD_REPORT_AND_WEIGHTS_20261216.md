# 🔬 Field Report: 12,500+ 3D Continuum Stress Solves vs. Our 12 Sitting Kings (& Updated Weight Allocation)

Overnight, we took all **12 live Crowned Kings** off the leaderboard and put them to work inside Carbon’s full-system differentiable co-design engine — driving **`12,316` coupled hardware + control optimizations** across two flagship engineering stacks and checking their predictions against **`12,507` unique 2-grid 3D `OpenFOAM` / `CalculiX` / `GetDP` continuum truth solves** (`0.15%` median Roache-GCI mesh error):

1. **Stack A (AI Rack Liquid Cooling):** `350–1,400 W` logic dies (`1,271 W` median), up to `2.34x` asymmetric die hotspot skew, 2-way package warpage/TIM bow, 1-to-16 blade `PG25`/`DI` manifolds, 5-year fouling, and N+1 pump failover.
2. **Stack B (Humanoid QDD Robotic Joint):** `12–125 N·m` across `24V`/`48V` buses, coupled 3D motor saturation + AC end-winding eddy heating, strain-wave flexspline ovalization, cross-roller bearing liftoff, structural mount resonance, and `1 kHz` Simplex control.

### Why This Matters for Weights
On Carbon, weights aren't static. When our co-design optimizer pushes designs to real manufacturing & performance limits (e.g., `33.6 µm` TIM bond-lines, `0.34 mm` micro-pin clearances, relaxed `1.5–4.2 µm` bearing preloads, and `48V` `110+ N·m` impact bursts), **any physics blind spot in a sitting King gets exposed immediately by 3D continuum solvers.**

Several Kings generalized remarkably well (`< 0.5%` to `2.7%` field error!) — while the newer coupled fluid, contact, warpage, and closed-loop control frontiers still break down hard in extreme physical corners. **We are routing ~54% of subnet emissions (`100.00%` miner pool, `0%` burn) directly into the 5 frontiers with the largest unsolved 3D physics error:**

| Challenge (`@Version`) | Sitting Crown | 3D Field OOD Error | Worst-Performing Channel (`Err`) | New Weight |
| :--- | :---: | :---: | :--- | :---: |
| `qdd-active-notch-thermal-simplex-policy@1.1` | `0.346` | `14.54%` | `bracket_notch_strain_kue` (`59.7%`) | **`11.23%`** (`1,123 bps`) |
| `chiplet-qdeim-thermal-pump-policy@1.1` | `0.167` | `7.99%` | `pump_cubic_work_scaled` (`75.3%`) | **`11.23%`** (`1,123 bps`) |
| `rack-cdu-manifold-uqd-maldistribution@1.1` | `0.290` | `14.87%` | `collar_suction_kpa` (`38.9%`) | **`11.23%`** (`1,123 bps`) |
| `cross-roller-bearing-tilt-contact@1.1` | `0.517` | `39.01%` | `cross_axis_wobble` / `bore_oval` (`67%+`) | **`10.66%`** (`1,066 bps`) |
| `package-warpage-tim-mechanics@1.0` | `0.441` | `9.52%` | `tim_peak_shear_mpa` (`7.7%`) | **`9.81%`** (`981 bps`) |
| `ai-coldplate-nextstate-twin@1.2` | `0.859` | `9.29%` | `delta_p_kpa` (`100%+` thin-channel) | **`8.40%`** (`840 bps`) |
| `f08-ribbed-bracket@2.3` | `0.653` | `2.60%` | `static` / `dynamic_fillet_stress` (`3.5%–4.6%`) | **`7.47%`** (`747 bps`) |
| `strainwave-flexspline-mechanics@1.0` | `0.769` | `2.77%` | `buckling_load_factor` / `root_fillet` (`1.1%–2.8%`) | **`7.08%`** (`708 bps`) |
| `cowos-pinfin-jet-coldplate@1.1` | `0.731` | `1.42%` | `delta_p_kpa` (`5.0%` @ `0.34 mm` gap) | **`6.26%`** (`626 bps`) |
| `electric-motor-magnetics@1.13` | `0.769` | `0.16%` | `t_endwinding_peak_c` (`0.35%`) | **`5.69%`** (`569 bps`) |
| `qdd-3d-endwinding-and-ac-slot-eddy@1.0` | `0.769` | `0.18%` | `dt_endturn_over_stack_c` (`1.0%`) | **`5.54%`** (`554 bps`) |
| `coupled-actuator-nextstate-twin@2.0` | `0.883` | `0.47%` | `tip_accel_mps2` (`7.3%`) | **`5.40%`** (`540 bps`) |
| **Total (`0%` Burn)** | — | — | — | **`100.00%`** (`10,000 bps`) |

---

### 🎯 Where Current Kings Break in 3D Field Co-Design (Alpha for Miners)

**🔥 Tier 1 — Primary Frontier Bounties (`9.81% – 11.23%` each | `54.16%` combined)**
* **`cross-roller-bearing-tilt-contact@1.1` (`10.66%` | `39.01%` field OOD err):** Despite climbing to `0.517` overnight, current models miss non-planar ring distortion when **high overturning moment combines with light/relaxed interference preload (`1.5–4.2 µm`) and bulkhead saddle waviness** — `cross_axis_wobble_arcmin` and `bore_oval_rms_um` (`67%+` median channel error in wavy-saddle liftoff corners) are wide open.
* **`rack-cdu-manifold-uqd-maldistribution@1.1` (`11.23%` | `14.87%` field OOD err):** Breaks in 8–16 blade racks when **Venturi baffle blockage interacts with asymmetric blind-mate UQD insertion skew**, missing `collar_suction_kpa` (`~38.9%` error) and `tee_vorticity_p90` (`~38.3%` error) separation on starved distal branches.
* **`qdd-active-notch-thermal-simplex-policy@1.1` (`11.23%` | `14.54%` field OOD err):** Breaks on **`48V` high-torque (`75–125 N·m`) duty cycles** where structural mount modes (`~230–380 Hz`) collide with thermal demagnetization protection — `bracket_notch_strain_kue` (`~59.7%` channel error) spikes during Simplex safety handoffs.
* **`chiplet-qdeim-thermal-pump-policy@1.1` (`11.23%` | `7.99%` field OOD err):** Current policies over-throttle VFD flow rather than exploiting thermal lead time from the 4 exterior `Q-DEIM` sensor pins, leading to **`~75.3%` error/excess on `pump_cubic_work_scaled`** during skewed (`1.7x–2.3x`) chiplet power bursts and glycol aging sweeps.
* **`package-warpage-tim-mechanics@1.0` (`9.81%` | `9.52%` field OOD err):** Across `2,964` 3D `CalculiX` contact solves, our optimizer consistently pushes TIM bond-lines down toward the **`32–36 µm` shop-floor limit** under large `ΔT` and aged void fractions — where current models under-predict **`tim_peak_shear_mpa` (`~7.7%`) and corner liftoff**.

**⚡ Tier 2 — Active Coupled Hardware Frontiers (`6.26% – 8.40%` each | `29.21%` combined)**
* **`ai-coldplate-nextstate-twin@1.2` (`8.40%` | `9.29%` field OOD err):** Thermal trajectory tracking surged to `0.859` overnight, *but* **`delta_p_kpa` still diverges (`100%+` relative error in thin-channel corners)** during coupled warpage-liftoff flow transients.
* **`f08-ribbed-bracket@2.3` (`7.47%` | `2.60%` field OOD err):** Solid overall generalization (`684` 3D solves); remaining tail error (`~3.5%–4.6%`) sits in **root fillet stress (`static` & `dynamic_fillet_stress_mpa_per_n`)** on lightweight waist-thinned mounts under combined off-axis hub moment + shear (`My`, `Fx`).
* **`strainwave-flexspline-mechanics@1.0` (`7.08%` | `2.77%` field OOD err):** Strong across `1,395` 3D `CalculiX` solves; remaining gap is the **high-torque (`90–125 N·m`) thin-wall buckling & alternating root-fillet fatigue knee**.
* **`cowos-pinfin-jet-coldplate@1.1` (`6.26%` | `1.42%` field OOD err):** `21×21` DieTop POD thermal fields held up impressively across `1,966` 3D `OpenFOAM` conjugate heat-transfer solves! Remaining `~5.0%` error is concentrated in **hydraulic `delta_p_kpa` when micro-pin clearance tightens right to the `0.34 mm` skiving/filtration boundary at `1.2–1.4 kW` skewed loads**.

**🛡️ Tier 3 — High-Precision Continuum Leaders (`5.40% – 5.69%` each | `16.63%` combined)**
* **`electric-motor-magnetics@1.13` (`5.69%` | `0.16%` field OOD err across `2,014` solves)**, **`qdd-3d-endwinding-and-ac-slot-eddy@1.0` (`5.54%` | `0.18%` err across `676` solves)**, and **`coupled-actuator-nextstate-twin@2.0` (`5.40%` | `0.47%` err, `0.883` crown)**: Genuinely approaching continuum-solver precision in the field. Remaining room on these three is purely in the extreme tails — deep-saturation `48V` (`19–23 A/mm²`) 3D end-turn thermal coupling (`t_endwinding_peak_c` / `dt_endturn_over_stack_c`) and `1 kHz` reverse-impact **`tip_accel_mps2` (`~7.3%`)** ringing.

No version bumps are needed today — every door is live and actively climbable. If you want maximum emission capture right now, aim your physics architectures at **wavy-saddle bearing liftoff, swirling Venturi/UQD manifold suction, thin-BLT TIM corner shear, and the two closed-loop `1.1` control policies.** Happy hunting. ⚙️
