# What `coupled-actuator-nextstate-twin` `2.0` Upgrades Over `1.1`

1. **`1,000 Hz` High-Rate Dynamics (`dt_s = 0.001 s`, `H = 64`):** Resolves fast QDD step-reversals and cantilevered structural mount resonance above `100 Hz` (`500 Hz` Nyquist vs `5 Hz` in `1.1`).
2. **Mount Compliance & Initial Tip Deflection (`theta[10]`, `obs_0[5]`):** Explicit `mount_stiffness_kn_mm` (`85..260 kN/mm`) and initial tip deflection `tip_disp_0_mm` (`-15..15 mm`).
3. **3-Axis Root Reaction Wrench (`y[8..10]`):** Predicts `f_mount_x_n`, `f_mount_z_n`, and `m_mount_y_nm` alongside the 8 core electromechanical/thermal/strain channels.
- **Crown Rule (`netuid 116`):** Equal `12.5%` (`1/8`) challenge emission share; `0.0125 TAO` submission fee; static, build and physical-law refusals use `0` tries and leave your fee reusable. First crown requires `total_score` strictly above `0.05` with all admission gates passed; dethroning an incumbent King requires a total above the King's total plus `0.0086` (a tie keeps the King; `floor_to_step` only rounds the `to_beat` value the door displays). Until the first `2.0` crown, the sitting `1.1` King, if there is one, keeps this challenge's share (no rescore).
