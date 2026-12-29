# Carbon-JAX v3 (`v2 -> Carbon-JAX v3`) Miner Migration Guide

## 1. The 3-Command Miner Workflow

Every `Carbon-JAX v3` submission begins as a single pure-JAX file (`recipe_v3.py`) + training config (`CONFIG` or `recipe_v3.json`):

```bash
# 1. Local non-short-circuiting audit (checks budgets, Smooth-Jaxpr ops, gradients, latency, physics laws & OOF trust)
PYTHONDONTWRITEBYTECODE=1 python -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge ai-coldplate-nextstate-twin --version 1.1 \
  --kit kits/coldplate-twin-template-1.1

# 2. Train, verify & export portable Level-4 graph documents + ready-to-submit source-envelope.json & recipe.json
PYTHONDONTWRITEBYTECODE=1 python -B -m carbon.jax_exam_v3.cli build-and-verify-kit \
  --spec-dir kits --challenge ai-coldplate-nextstate-twin --version 1.1 \
  --kit kits/coldplate-twin-template-1.1 --out-dir /tmp/coldplate10_out

# 3. Submit /tmp/coldplate11_out/source-envelope.json + /tmp/coldplate11_out/recipe.json (auto-bound to exam_registry.json digests) using your hotkey
```

> [!TIP]
> **Never submit without a green `preflight`!** `preflight` runs the exact same static Jaxpr scanner, $C^1$ Taylor derivative probe, per-coordinate gradient check, latency benchmark, and $N = 64$ synthetic physical-law suite that the validator runs.

---

## 2. Exact Pure-JAX Function Contracts

All functions write **unbatched single-example** pure JAX (`auditor_v3` and `trainer_v3` apply `jax.jit(jax.vmap(...))` automatically).

### A. `ComponentSpec` (`f08-ribbed-bracket 2.2`, `electric-motor-magnetics 1.12`, `cowos-pinfin-jet-coldplate 1.0`, `package-warpage-tim-mechanics 1.0`, `strainwave-flexspline-mechanics 1.0`, `qdd-3d-endwinding-and-ac-slot-eddy 1.0`)
```python
def init(key: jax.Array, kit: Mapping[str, jax.Array]) -> dict[str, dict[str, jax.Array]]:
    return {"physics": {...}, "trust": {...}}

def forward(
    params: Mapping[str, Any],
    x_cont: jax.Array,   # continuous inputs, shape (n_cont,)
    x_disc: jax.Array,   # discrete integer indices, shape (n_disc,), dtype int32
    kit: Mapping[str, jax.Array],
) -> tuple[jax.Array, jax.Array]:
    # returns (y_pred, log_sigma) in native physical units
    return y_pred, log_sigma
```

### B. `StateSpaceSpec` (`ai-coldplate-nextstate-twin 1.1`, `coupled-actuator-nextstate-twin 1.1`)
```python
def init(key: jax.Array, kit: Mapping[str, jax.Array]) -> dict[str, dict[str, jax.Array]]:
    return {"physics": {...}, "trust": {...}}

def init_state(
    params: Mapping[str, Any],
    theta: jax.Array,    # static hardware design vector, shape (d_theta,)
    obs_0: jax.Array,    # t=0 initial sensor telemetry, shape (d_obs0,)
    kit: Mapping[str, jax.Array],
) -> jax.Array:
    # returns initial latent/physical state z_0, shape (d_z,) with 1 <= d_z <= d_z_max (24 on Cold-Plate 1.1, 40 on Actuator 1.1)
    return z_0

def step(
    params: Mapping[str, Any],
    z_t: jax.Array,      # current state, shape (d_z,)
    u_t: jax.Array,      # current exogenous drive/control at step t, shape (d_u,)
    theta: jax.Array,    # static hardware design vector, shape (d_theta,)
    kit: Mapping[str, jax.Array],
) -> tuple[jax.Array, jax.Array, jax.Array]:
    # single causal dt transition rolled out over horizon T via jax.lax.scan
    # returns (z_next, y_t, log_sigma_t)
    return z_next, y_t, log_sigma_t
```

---

## 3. Replacing Banned `v2` Ops with Smooth $C^\infty$ Physics (`#1` Migration Rule)

Because `Carbon-JAX v3` models are Differentiable Surrogates consumed directly inside downstream gradient-based hardware co-design (`jax.value_and_grad`), **piecewise, discrete, and lookup primitives are statically refused**. Use these smooth replacements:

| What You Used in `v2` (Refused in `v3`) | Refusal Code | Smooth $C^\infty$ Replacement in `v3` |
| :--- | :--- | :--- |
| `jnp.maximum(x, floor)` / `jnp.clip(x, a, b)` | `v3_disallowed_op_clamp` | Smooth floor: `floor + (1.0 / beta) * jax.nn.softplus(beta * (x - floor))` or `floor + 0.5 * ((x - floor) + jnp.sqrt((x - floor)**2 + 1e-6))` |
| `jnp.where(x > c, a, b)` / `jax.lax.cond` | `v3_disallowed_op_cmp_select` | Smooth blend: `w = jax.nn.sigmoid(k * (x - c))` then `w * a + (1.0 - w) * b` |
| `jnp.abs(x)` *(kink at 0 breaks $C^1$ Taylor)* | `v3_c1_taylor_failed` | Smooth norm: `jnp.sqrt(x * x + 1e-12)` |
| `jnp.round(theta[14]).astype(jnp.int32)` *(discrete alloy/topology in `theta`)* | `v3_disallowed_op_round` | Gaussian RBF weights over `kit["alloy_table"]`: `w = jax.nn.softmax(-6.0 * (theta[14] - jnp.array([0.0, 1.0, 2.0]))**2); props = w @ kit["alloy_table"]` |
| Feeding `params["trust"]` into `y_pred` | `v3_trust_leaks_to_physics` | Strict two-phase isolation: `y_pred` (and `z_next`) may read **only** `params["physics"]`; `params["trust"]` feeds **only** `log_sigma` |
| `train_fraction = 0.98` or `steps = 1` | `v3_insufficient_calibration_rows` / `v3_invalid_steps` | Closed `CONFIG` allowlist: `64 <= steps <= 4000`, `1e-5 <= learning_rate <= 0.25`, `0 <= polish_lbfgs_steps <= 200`, `1 <= n_members <= 3` (total ensemble bytes `<= param_bytes_max`), `float_const_bytes <= 8192` (at exam float size: `8 B`/float on `float64` exams = `1,024` floats max, `4 B`/float on `RB 2.2` = `2,048` floats max, inline literals & all graphs included), `train_fraction <= 0.85` with `>= 32` held-out calibration rows |
| Unused continuous input column | `v3_grad_zero` | Every continuous design/drive input must have genuine nonzero physical sensitivity (`zero_grad_coords == []` in `preflight`) |

> [!NOTE]
> **Level-4 Parameter Re-Initialization Rule:** On the validator, your submission is exported to portable Level-4 JSON graphs (`allowlist_v8`) and **trained from a fresh validator-seeded initialization** (`0.05 * normal` for `physics` tensors, `-3.0` for `trust` biases) using the pinned `train_v3` loop (Phase-1 AdamW + optional L-BFGS on physics; Phase-2 NLL calibration on `trust` over held-out rows). Put any fixed physical unit offsets inside `forward()` / `step()`, never as hand-tuned initial weights inside `init()`, and never index `kit[...]` inside `init()`.

---

## 4. Scoring Formula & Hidden Admission Gates

1. **Zero-Panel Log-Headroom $F_1$ Cell Score:**
   - Hidden evaluation cases are stratified across three out-of-distribution physical regimes: **`hard`**, **`limit`**, and **`transfer`**.
   - Each `(stratum, class, output_j)` cell with classical baseline error anchor $A_c \ge 2.25\,U_j$ is scored in $U$-normalized error units $e_c = \text{mean}(\max(|y - y^\star| / U_j,\, 0.03))$:
     $$S_c = \operatorname{clip}\!\left(\frac{\ln(A_c / e_c)}{\ln(A_c / 0.03)},\; -1.0,\; 1.0\right)$$
   - `total_score` combines the unweighted mean across the three strata (`hard`, `limit`, `transfer`) with a slope score on Challenges whose exam has slope pairs (how well the model's derivatives match; the public scorer's default slope weight is `0.30`, and an exam may set its own), clamped to $[0, 1]$ upon passing all admission gates:
     - Classical 1D/lumped baseline (`e_c = A_c`) $\implies$ **`0.000`**
     - First-Crown minimum (`minimum_total`) $\implies$ total strictly above **`0.05`**
     - Saturation ceiling (`e_c <= 0.03 U`) $\implies$ **`1.000`**
     - KOTH dethrone requirement $\implies$ total above the King's total plus **`0.0086`** (a tie keeps the King; `floor_to_step` only rounds the displayed `to_beat`)
   - **Cadence, Share & Submission Fee (`netuid 116`):** Across all **12 live SN116 challenges** (slot sizes set by the fixed `mainnet-winner-v18` weights), each challenge allows **`100` graded submissions per rolling day** (`1` in-flight waiting submission per hotkey, no per-epoch lock) with the standard **`2.25 Gamma`** submission fee (the former `0.0125 TAO` burn rail ended at block 9,829,320).
2. **Mandatory KOTH Admission Gates (`koth_admitted == True`):**
   - **Tier 1–4 Auditor (`auditor_ok`):** Static Smooth-Jaxpr contract (`float_const_bytes <= 8192` on Doors 1–4; **`<= 1024 B`** with `float16`/`bfloat16` (`v3_disallowed_fp16_const`) & inline `>=2D` float-constant (`v3_disallowed_2d_float_const`) ban and `±15%` OOB `NaN`-immunity (`v3_oob_nonfinite`) on Wave 3A `v3.2` Doors 5–8), total ensemble byte/node budgets, full-ensemble CPU latency limits, $C^1$ Taylor consistency, nonzero input gradients, and $N = 64$ off-bank physical laws.
   - **In-Range Anchor (`in_range_passed`):** 90th-percentile error on hidden ordinary in-distribution designs must satisfy $\text{p90}_j \le 3.0\,U_j$ on every active output channel (prevents gaming OOD cells while breaking ordinary designs).
   - **Self-Trust Calibration (`self_trust_valid`):** Positive finite $\sigma = \exp(\text{log\_sigma})$ calibrated on **both** hidden in-range ($z_{\text{med}} \in [0.25,\, 4.0]$, $\text{p90}(\sigma_{\text{eff}} / U) \le 15.0$) and hidden OOD ($z_{\text{med,OOD}} \in [0.15,\, 12.0]$, $\text{p90}(\sigma_{\text{eff,OOD}} / U) \le 25.0$).
   - **No Stratum Collapse (`strata_floor_passed`):** Every individual stratum mean (`hard`, `limit`, `transfer`) must be $\ge -0.35$.
