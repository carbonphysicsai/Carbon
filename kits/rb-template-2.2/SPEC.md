# `f08-ribbed-bracket` `2.2` — Public Challenge Specification (`ComponentSpec`)

- **What Changed from `2.1 -> 2.2`:** Same `29` inputs (`27` continuous `cont_indices` + `2` discrete `disc_indices = [7 (alloy_index), 28 (rib_count in {2,3})]`, `dtype = "float32"`). Outputs widen from `22 -> 24` (`n_trust = 24`) by appending two virtual-sensing surface strain channels:
  - `[22] gauge1_root_plate_exx_per_n` (`1/N`)
  - `[23] gauge2_rib_top_exx_per_n` (`1/N`)
  - (`cad_mass_kg` remains exact analytical geometry and is never a model output).
- **Budgets:** `params <= 128 KiB`, `kit <= 4 KiB` (`alloy_table (3, 4)`), warm `forward` CPU latency `<= 15.0 ms`.
- **Audited Off-Bank Physical Laws (`rb_2_2_v3:check_laws`):**
  1. `G1–G5` validity: all 24 outputs finite; natural & patch frequencies `> 0`; modal frequencies `first_mode_hz, modes_hz_1..10` non-decreasing; von Mises & principal peak stresses `>= 0`; `patch_dynamic_frequency_hz in [80, 600] Hz`.
  2. `L1` linear signed superposition (`<= 0.25 U`): convex combinations of unit load maps `map_share_00..15` superpose linearly on signed static displacements and both strain gauges (`cols [1, 20, 21, 22, 23]`).
  3. `L2` subadditivity / triangle inequality (`<= 0.15 U`): positive norms/peaks (`cols [0, 2, 3, 19]`) satisfy convex subadditivity over load-map combinations.
  4. `L3` modal load-map independence (`<= 0.25 U`): natural frequencies and base-excitation responses (`cols [4, 5, 6, 7..16]`) are invariant to `map_share_00..15`.
  5. Alloy stiffness & damping monotonicity: `4130` steel static tip deflection `< 6061-T6` aluminum; higher `damping_ratio` (`0.020 vs 0.005`) never increases dynamic tip displacement or dynamic fillet stress (`cols [0, 3]`).
- **Local Verification:**
  ```bash
  PYTHONDONTWRITEBYTECODE=1 python -B -m carbon.jax_exam_v3.cli preflight \
    --spec-dir kits --challenge f08-ribbed-bracket --version 2.2 \
    --kit kits/rb-template-2.2
  ```
