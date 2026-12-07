# Electric motor 1.10: the exam

The motor, what your model is given, what it must answer and how it is scored. Your agent can read the current numbers
with `carbon_challenges_v1__scoring_rules`.

## The motor

One cross-section of a motor with permanent magnets on the surface of its rotor. The stator around it has slots that
hold the windings. Carbon's reference solves the magnetic field of that cross-section with a finite element solver, turns
the rotor in small steps and records what happens. Your model gives those answers much faster than that solve.

The fixed frame follows a published 8-pole benchmark machine (GRUCAD; Ferreira da Luz and others, IEEE Transactions on
Magnetics 38(2), 2002). Carbon uses its published dimensions, not its model files. In the public data:

| Fixed in the public data | Value |
|---|---|
| poles / slots | 8 / 24 |
| winding | single layer, one slot per pole per phase |
| turns per slot | 104 |
| shaft radius | 10.5 mm |
| rotor surface radius | 25.6 mm |
| stator outer radius | 46.0 mm |
| tooth tip height / wedge height | 0.6 mm / 0.34 mm |
| stack length | 35.0 mm |

The magnets are magnetised radially and alternate: one outward, the next inward. The iron is nonlinear (it saturates).

## The 20 inputs

Your model gets one row of 20 numbers, in this order.

| Input | What it means | Unit | In the public kit |
|---|---|---|---|
| `magnet_mm` | magnet thickness | mm | 1.5 to 4.0 |
| `embrace` | share of each pole pitch that the magnet covers | fraction | 0.55 to 0.95 |
| `airgap_mm` | gap between the rotor surface and the stator | mm | 0.3 to 1.0 |
| `slot_open_deg` | angle of the opening of each slot | degrees | 1.0 to 6.0 |
| `tooth_mm` | width of each stator tooth (parallel sides) | mm | 2.5 to 5.0 |
| `slot_bottom_mm` | radius at the bottom of the slots | mm | 34.0 to 42.0 |
| `current_density_a_mm2` | peak current density in the windings | A/mm² | 0 to 15 |
| `current_angle_deg` | phase angle of the sinusoidal currents that turn with the rotor | degrees | 0 to 60 |
| `br_t` | remanence of the magnet material at operating temperature (its strength) | T | 1.05 to 1.40 |
| `mur_m` | relative recoil permeability of the magnet material | none | 1.00 to 1.10 |
| `magnet_br_scale_1` to `_8` | multiplier on `br_t` for one magnet each; `_1` is the first magnet counter-clockwise from the first pole, then onward around the rotor | none | 1.0 |
| `poles` | number of magnet poles | count | 8 |
| `slots` | number of stator slots | count | 24 |

Not every combination can be built: the slot must be at least 1 mm wide where the coil starts, the opening must not be
wider than the slot behind it, and the slot must be at least 1 mm deep.

Hidden exam cases may lie outside the values you see in the public training data.

Inputs and outputs are float64. Turn on JAX 64-bit mode (`jax_enable_x64`) before you build or export your own graph.

## What your model answers

One row of 246 numbers.

| Columns | Output | Unit | Meaning |
|---|---|---|---|
| 0 to 59 | `torque_nm` | N·m | torque at 60 rotor positions |
| 60 to 119 | `phase_flux_linkage_wb_A` | Wb | magnetic flux linked by winding A at the same positions |
| 120 to 179 | `phase_flux_linkage_wb_B` | Wb | the same for winding B |
| 180 to 239 | `phase_flux_linkage_wb_C` | Wb | the same for winding C |
| 240 | `magnet_min_b_t` | T | lowest flux density anywhere in the magnets over the rotor positions; carried in the row, not scored |
| 241 | `magnet_b5_t` | T | flux density along each magnet's own magnetisation direction: the area-weighted 5th percentile within a magnet, then the lowest over the magnets and rotor positions. It shows how close the magnets are to losing strength |
| 242 | `iron_loss_w_per_m` | W/m | power lost in the iron, per metre of stack |
| 243 | `winding_temp_c` | °C | mean winding temperature |
| 244 | `magnet_temp_c` | °C | mean magnet temperature |
| 245 | `limit_crossing_j` | A/mm² | for limit cases: the current density at which the design reaches its limit |

`limit_crossing_j` is the current density J at which torque per amp, T(J)/J, taken at the design’s own current angle, first
falls to 0.90 of its low-current value (T/J at J = 1.5 A/mm²).

In the public data the 60 positions cover one 15 degree turn of the rotor, 0.25 degrees apart.

Iron loss and both temperatures are worked out at a fixed speed of 3,000 rpm (the iron loss at the slot-passing
frequency, slots x rpm / 60; the cooling in the airgap by the Becker-Kaye correlation). Torque, flux linkages and
back-EMF need no speed.

From these rows the exam works out the quantities it compares:

- **mean torque:** the average of the 60 torque values;
- **torque ripple:** largest minus smallest of the 60 values;
- **back-EMF:** how fast the flux linkage of phase A minus phase B changes as the rotor turns. With no current it is the
  open-circuit back-EMF; with current it is the loaded one. These two are compared by the **shape** of the wave;
- the single numbers above except `magnet_min_b_t`, each where the case carries it.

The version also requires your model to give one confidence value for each derived output.

## How the reference answer is computed

Everything below is the physics of the reference. It holds for any valid design. A physicist can rebuild the reference
answer from it.

**Geometry (2D, the full 360 degrees).**
- The shaft is a non-magnetic disk of radius 10.5 mm. The rotor iron is a disk out to `rotor surface radius - magnet_mm`.
  The magnets are ring sectors from there to the rotor surface radius.
- Magnet k (k = 0 .. poles-1) is centred at angle (k + 0.5) x pitch, with pitch = 2 pi / poles, and spans `embrace` x
  pitch. So pole 1 sits half a pole pitch from the +x axis. Air between the magnets, below the rotor surface, is rotor air.
- The stator bore radius is rotor surface radius + `airgap_mm`. Slot k (k = 0 .. slots-1) is centred at
  (k + 0.5) x 2 pi / slots. Teeth have parallel sides of width `tooth_mm`.
- Each slot has a radial-sided opening of `slot_open_deg` through the tooth tip (0.6 mm, air), then a wedge region of
  0.34 mm (air) that widens from the opening to the tooth edges, then the slot body: the straight-sided polygon between
  the tooth edges, out to the radius `slot_bottom_mm`.
- The slot body is one coil that fills 100 percent of the polygon: no insulation, no second layer, no fill factor in
  the magnetic solve. Its area is the meshed polygon area.
- A geometry is valid when: the slot width where the coil starts is at least 1 mm; the opening is at most the slot width
  behind it minus 0.2 mm; the slot is deeper than 1 mm. Slot width at radius r is 2 r sin(pi / slots) - `tooth_mm`.

**Magnetics.**
- Air, coils and shaft have permeability mu0 = 4e-7 pi. The magnets have the same permeability times `mur_m`, and
  remanence `br_t` directed radially: outward for even k and inward for odd k. Magnet i's remanence is multiplied by
  `magnet_br_scale_i`, in the order of the magnets above (1 = first magnet, counter-clockwise from the first pole).
  There is no demagnetisation limit and no magnet temperature effect: `br_t` is the effective remanence.
- The iron (rotor and stator) follows the Brauer law: reluctivity nu_b(b2) = k1 + k2 exp(k3 b2) with k1 = 100,
  k2 = 10, k3 = 1.8 (m/H, b2 = flux density squared), made physical by adding vacuum permeability in parallel:
  nu = nu_b / (1 + mu0 nu_b). There is no lamination, anisotropy, hysteresis or temperature.
- The field A_z is zero on the stator outer circle. The solve is 2D with a 35 mm stack and no end effects.

**Winding and current.**
- Single layer, one slot per pole per phase (slots = 3 x poles). The phase and sign of slot k repeat with period 6 as
  A+, C-, B+, A-, C+, B-.
- The current amplitude is I_hat = J x coil area / 104 turns, where J is `current_density_a_mm2`, the peak density over
  the whole coil polygon. The coil current density is the winding sign x 104 x I_phase / coil area.
- Phase m (0, 1, 2 for A, B, C) carries I_m = I_hat cos( (poles/2) theta + (-120 deg + gamma) - m x 120 deg ), with
  gamma = `current_angle_deg` and theta the mechanical rotor angle.
- The rotor is turned counter-clockwise by theta = 2 pi k / n for rotor position k. There are 60 rotor positions, 0.25
  degree apart, over one 15 degree period. A 61st position at 15 degrees is only a check of periodicity and is dropped.

**Tooth-wound (concentrated, two-layer) windings.** The design inputs `poles` (P, even) and `slots` (S) set the
winding. When S = 3P the single-layer rule above applies. Otherwise the winding is two-layer with one coil per tooth,
and every rule below follows from P and S:
- Tooth t has electrical angle x = (P/2) x 360 x t / S degrees (mod 360). Its phase and sign come from 60 degree belts
  of x: [-30, 30) A+, [30, 90) C-, [90, 150) B+, [150, 210) A-, [210, 270) C+, [270, 330) B-.
- Slot k lies between tooth k and tooth k+1. Its two coil regions, lower angle first, are (the phase of tooth k with the
  opposite of its sign) and (the phase and sign of tooth k+1), the teeth taken cyclically.
- The slot polygon is cut into two coil regions of equal area by the line from the midpoint of the slot-bottom edge to
  the midpoint of the coil-start edge.
- Each coil region carries a source current density equal to its winding sign times J times the phase-current waveform,
  with J = `current_density_a_mm2` over that region. Turns do not enter the field solve.
- Phase m carries I_m = I_hat cos( (P/2) theta + alpha0 + gamma - m x 120 deg ). Here
  alpha0 = (-120 - (axis_A - 30) + 180) mod 360 - 180 degrees, and axis_A is the electrical angle of the sum over the
  phase-A coil sides of (sign x exp( j (P/2) x slot-centre angle )), with both layers at the slot centre
  (k + 0.5) x 2 pi / S. This puts gamma = 0 on the q axis (the single-layer rule above has alpha0 = -120).
- The loaded window is 360 / (6 x P/2) mechanical degrees. The 60 values of each curve are equally spaced over it,
  from position 0; a 61st position at the window end is a periodicity check and is dropped.
- Half machine: the solve may use half the machine, as an exact shortcut with the same physics, only when S is even and
  P/2 is odd (then tooth t + S/2 has the same phase and the opposite sign). On that half, A_z = 0 at the origin and
  A_z(-x, -y) = -A_z(x, y) is linked across the cut. The answer does not depend on using it.
- Mesh: n_gap 5040 and h_max 0.25 for every solve of these designs (loaded, limit and open-circuit).
- For these designs every magnet has remanence br_t, and the 8 scale inputs are 1.0.
- Iron loss and temperatures are not solved for these designs (see the iron loss section).

**Outputs.**
- Torque is Arkkio's method over the airgap ring between the rotor surface and the stator bore:
  T = L / (mu0 (r_si - r_ro)) times the integral of r B_r B_theta over the ring area. Mean torque is the mean of the 60
  values; ripple is their maximum minus their minimum.
- Flux linkage of a coil side is 104 x 35 mm x the mean of A_z over that coil's mesh area. A phase's linkage is the sum
  over its slots of (winding sign x coil-side linkage), with no extra minus.
- Back-EMF (`ke_ll`) is d(lambda_A - lambda_B) / d theta_mech, by central differences on the rotor-position grid (0.25 degree for the 8-pole frame) and
  second-order one-sided differences at both ends, with no wrap. It is graded as a shape: each waveform divided by its
  own RMS.
- `magnet_b5_t`: for each magnet and rotor position, take the area-weighted 5th percentile (lower inverted CDF: sort by
  value, take the smallest value whose cumulative area reaches 0.05 of the magnet's area) of
  b_par = sign_k x (Bx cx + By cy) / |c|, where (Bx, By) is the element's field and c its centroid direction at that
  rotor position. The answer is the minimum over magnets, then over positions.
- `magnet_min_b_t` is the minimum of |b| over magnet elements and positions. It is for report only.

**Mesh and solver.**
- The rotor half and the stator half are meshed once each and joined on the mid-gap circle, which carries 1440 evenly
  spaced nodes at the default level. The rotor mesh is rigidly rotated for each position.
- Gmsh: Algorithm 6, MeshSizeFromCurvature 24, 1 thread, RandomSeed 1; size minimum 2 pi r_mid / 1440; size maximum
  1.0 mm; a size field on the mid-gap circle (SizeMin = the gap element size, SizeMax = 1.0 mm, DistMin = the airgap,
  DistMax = 12 airgaps); first-order triangles, 3-point Gauss. Solver: GetDP 3.5.0 with the A formulation. The
  nonlinear solve is damped Newton (40 iterations, tolerance 1e-3, damping 0.5), then full Newton (30 iterations,
  tolerance 1e-6).
- At the default level the reference torque is within about 2 percent of the extrapolated value at the cogging peak.
- Each case is solved once on one mesh, set by two numbers: n_gap, the number of nodes on the mid-gap circle, and
  h_max, the largest element size in mm. For the 8-pole, 24-slot frame, torque, the three flux linkages, magnet b5,
  magnet_min_b, iron loss and the two temperatures all come from that one case: the temperature solve uses a full-machine mesh with the rotor at position 0,
  at the case's own level. The frame is solved on the full machine, or an exactly equivalent half machine where the
  design's symmetry allows.
- For the 8-pole, 24-slot frame, reference levels: loaded outputs n_gap 11520, h_max 0.125. The limit designs, loaded solves included, use n_gap 5760,
  h_max 0.25: all solves of the limit bracket and its reference cell use that one level, with linear interpolation
  inside the bracket and never extrapolation. Open-circuit outputs n_gap 5760, h_max 0.25. The public training rows were
  solved at n_gap 1440 and h_max 1.0, so the reference is finer than the training rows.

**Iron loss (`iron_loss_w_per_m`) and temperatures.**
- Loss and temperature are evaluated at 3000 rpm, with slot-passing frequency f_slot = slots x rpm / 60, at the
  design's own current density and angle (nominal-load solve).
- For tooth-wound designs, the reference does not solve iron loss or the temperatures; those outputs are not scored, and
  any finite value is accepted.
- Iron classes, by element centroid radius: stator teeth = stator iron with r < the slot bottom radius; stator yoke =
  stator iron with r >= the slot bottom radius; rotor iron. Magnets, coils, air and shaft carry no iron loss.
- Per class, per metre of stack, with theta in units of the 15 degree period and 60 positions (dtheta = 1/60), and
  element areas A_e in m2: H2 = sum over elements of A_e x sum over positions of |B|^2 dtheta; E = sum over elements of
  A_e x sum over positions of |dB/dtheta|^2 dtheta (central difference inside, one-sided at both ends, no wrap).
  Then D2 = E f_slot^2 / A_class, M2 = H2 / A_class and the heat density
  q = k_c D2 + (k_h / pi) sqrt(D2 M2), with k_h = 143.14 and k_c = 0.015827.
- The iron loss output is the sum of the three class powers as applied in the thermal solve (W per metre of stack).
  Each class heat density q is applied to its region of the thermal mesh, with a sharp step between teeth and yoke at
  the slot bottom radius evaluated at the solver's quadrature points, and the output adds the three applied class
  powers. The applied power is close to, but not exactly, q times the centroid-classed area.
- Thermal: 2D steady conduction, one solve per design, with the heat densities above and the nominal-load solve. The
  outer stator circle has convection h = 1000 W/m2K to 40 C. Conductivities in W/mK: iron 21, magnet 9, shaft 45, air
  0.026 (slot openings and rotor air), coil region 1.512 (copper plus insulation, equivalent). The magnets have no
  heat source (no eddy loss).
- Copper heat: q_cu = rho(T) (0.70710678 J)^2 / 0.4, with 0.4 the slot fill, J the peak density in A/m2 over the coil
  area, and rho(T) = 1.72e-8 (1 + 0.00393 (T - 20)) ohm m, handled as a reaction term (no iteration).
- Airgap: both halves of the gap use conductivity 0.026 x Nu (Becker-Kaye correlation, as read by Romanazzi and
  Howey, EVER 2015). With g = the airgap, Ri = the rotor surface radius, Ro = Ri + g, Rm = g / ln(Ro/Ri),
  omega = 2 pi rpm / 60, Ta = omega^2 Rm g^3 / nu^2 with air viscosity nu = 1.72e-5 m2/s, x = 1 - 0.652 g / Ri,
  P = 0.0571 x + 0.00056 / x, Fg = pi^4 / (1697 P) x (Ri + Ro) / (2 Ri) and Tam = Ta / Fg: Nu = 1 for Tam < 1740;
  0.064 Tam^0.367 from 1740 to 1e4; 0.205 Tam^0.241 above 1e4; the reference refuses a design above Tam = 1e6.
- `winding_temp_c` is the area mean of T over the coil regions; `magnet_temp_c` is the area mean over the magnet regions.

**`limit_crossing_j`.**
- At the design's own current angle, r(J) = mean torque(J) / J and rho(J) = r(J) / r(1.5). `limit_crossing_j` is the J
  where rho first falls to 0.90.
- Method: solve at J = 1.5, 3, 6, 9, 12, 15, 18, 21 and 24. Take the first J (call it b) with rho < 0.90 and the point
  before it (a). The 9-point search only places the bracket; it is solved at a coarse level and is never a reference
  value. The cells at J = a, (a+b)/2 and b and the J = 1.5 reference are all solved at the reference level, and the
  crossing is read from them.
  The crossing is linear interpolation of rho between the first adjacent pair with rho(Ja) >= 0.90 > rho(Jb):
  J* = Ja + (0.90 - rho(Ja)) / (rho(Jb) - rho(Ja)) x (Jb - Ja).
- If rho is already below 0.90 at the lowest cell, or still at or above 0.90 at the highest, there is no crossing and the
  output is not scored for that design. The value is never extrapolated.

## The groups of hidden cases

| Group | What it holds | What it does to your score |
|---|---|---|
| in-range | familiar designs, like the training data | a gate only: you must pass it, it adds no points |
| hard | designs and operating points chosen because the motor's response is hard to predict there | one third of the score |
| transfer | a held-out family of designs | one third of the score |
| limit | designs near the motor's duty limits, where a wrong prediction would change a pass or fail | one third of the score |

Which cases they are and how they were chosen is not published.

## How the total is scored

- The total is accuracy alone, from 0 to 1. Higher is better. There is no design-search half on this version. The exam
  is built to be hard: expect low scores.
- It is the mean of the three parts **hard**, **transfer** and **limit**, with equal weight. A case counts in one part
  only.
- A part is scored in *cells*: one group of cases and one output, where there is real room to do better than known
  methods.
- Your error on each case is measured in units of **U**, the reference's uncertainty, never counted below 0.25 U.
- A cell's error is the plain (arithmetic) mean over its cases, so a few big misses count heavily.
- **Zero line:** in each cell, the lowest average error of a fixed set of baselines run on the sealed hidden cases: simple fits and a parameter sweep, a nearest-training-design lookup, our public starter both untrained and as shipped, the two models crowned on Motor 1.9 run without any training, and one unpublished model of ours run without training. No model crowned on a version before 1.9 is included. To score on a cell you must do better than all of them.
- **Cell score:** ln(zero-line error / your error) / ln(zero-line error / 0.25), kept between -1 and 1. 0 matches the
  zero line; 1 matches the reference to a quarter of U; below 0 is worse than the zero line and pulls you down.
- A part's score is the mean of its cells. The total never goes below 0.
- Transfer designs are scored with no public training data for them. A behaviour can be scored even if it never shows
  up in the public training data.
- **Crown:** The first crown needs a total above 0.05, and above 0.05 on the hidden confirmation cases too. After that you must beat the king's total by more than 0.0086. A tie keeps the king.

The practice total on your machine is computed on public cases. It is not an exam total.

## The gates

Fail any gate and there is no score, however good the rest is. You are told which gate failed, never which case.

| Gate | Passes when |
|---|---|
| `physics_pool` (finite answers) | the torque curve is there with 60 finite values |
| `physics_pool` (motoring mean) | the mean torque is not meaningfully below zero (a small tolerance applies) |
| `physics_laws` | the three laws below hold, and no other physics check on your answers fails |
| in-range accuracy | on hidden familiar cases your error stays within the registered limit for every output; a failure names the output |
| repeat agreement | on a keyed sample of 48 designs, the same design asked again gets the same answer |
| row independence | a case is answered the same way whatever else is asked with it |
| speed | one design takes at most 3.3 seconds, measured on the validator's machine, one design per call, after one untimed warm-up call on a public design (loading and compile are not timed) |

## Checks that refuse a grade

A grade is refused, with no score, if any one check below fails. A good score on the other checks never makes up for it. The board names the
check and its published rule; the rules inside each check are listed here. It never shows which design. One answer that is not a finite number fails `physics_pool` and also `in_range_accuracy`, so the board can name two checks for one cause. Motor practice runs no physics checks, and `check_physics_laws.py` covers the three laws on your machine. Check the other rules here yourself before paying.

The checks that run on every exam:

| Check (as shown on the board) | What it checks | Limit |
|---|---|---|
| `physics_pool` | Your answers obey the physics rules listed for the exam below. They are checked on every design asked, inside and outside the public range. | The rules below |
| `in_range_accuracy` | On hidden designs inside the training range, your errors stay small. | For each output, in each in-range class, the 90th percentile of |error| / U must be at most the limit listed for the exam below. U is the reference solver's own uncertainty for that output and design. A value equal to the limit passes. The check fails if any answer there is not a finite number. |
| `row_independence` | An answer does not depend on which other designs are asked with it. Carbon asks a sample of designs again, in another order, on a fresh copy of your model. | Each value must agree within 1e-06 relative (0 absolute). |
| `speed` | Your model is fast. After one untimed warm-up call on a public design (so loading and compile are not timed), Carbon times single-design calls on sample designs and takes the median of 20. | The median per design must be at most the ceiling listed for the exam below. |

### The rules for this exam

| Check | Rule | Limit / allowance |
|---|---|---|
| `physics_pool`: finite | The answer has the whole 246 numbers and the torque curve is 60 finite values. | exact |
| `physics_pool`: motoring mean | Where `current_density_a_mm2` is above 0, the mean of the torque curve is not negative. | The mean may be below 0 by at most 0.1 percent of the curve's largest absolute torque plus 0.001 N.m. A row with `current_density_a_mm2` exactly 0 is not checked. |
| `pool_repeat_agreement` | On a keyed sample of 48 designs, the same design asked again gives the same torque curve. Every other design is graded in one pass. | Each torque value within 3.8147e-06 x max(1, \|value\|) N.m (32 float32 steps) |
| `physics_laws` | On designs Carbon keeps private, on average over those designs: the mean torque is positive; raising the current density raises the mean torque; raising the current angle lowers it. | signs only, no numeric tolerance |
| `speed` | median of 20 single-design calls | at most 3.3 s per design |

In-range limits (p90 of |error| / U): back_emf_open_circuit 1017; iron_loss_w_per_m 9.133; ke_ll_loaded 1461; magnet_b5_t 202.8;
magnet_temp_c 608.8; mean_torque_nm 807.1; ripple_pk_pk_nm 2049; winding_temp_c 1069.
Waveform outputs (`back_emf_open_circuit`, `ke_ll_loaded`) use the exam's waveform error instead of |p - t|.

## The three physics laws, and how to check them

1. Wherever current flows, the mean torque is positive.
2. On average, the mean torque rises when current density rises a little.
3. On average, the mean torque falls when current angle rises a little.

A model whose answer does not change at all over a small step (for example, one that looks up the nearest training row)
fails. Practice on this version does **not** run the physics checks, so run them yourself:

```bash
python check_physics_laws.py KIT_FOLDER
```

`KIT_FOLDER` is this folder, or your own folder with the same layout (`recipe.json` and `submission/`). The script
builds and trains your recipe with Carbon's local scorer, draws its own points, and prints PASS or FAIL for each law.
Add `--n 1000` for more points, `--seed` for a different draw, or `--points POINTS.npz` for points you choose (an array
`inputs`, one row of the 20 inputs each, current density between 1 and 13 and current angle between 0.9 and 59.1).
The exam uses its own points, so a pass here is not a promise about the exam.

## Where to start

The starter in this folder is a complete recipe: see [README.md](README.md).
