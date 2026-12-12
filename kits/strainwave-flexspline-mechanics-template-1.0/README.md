# Starter Kit Template — Strain-Wave Flexspline Cup Buckling, Fatigue & Torsion (`1.0`)

Minimal, calibrated `Carbon-JAX v3` starter baseline for **`strainwave-flexspline-mechanics` `1.0`** (`https://flexspline-1-0.carbonphysics.ai`).

## Contents

- `recipe.py` / `recipe_v3.py`: Minimal textbook dimensional baseline (`init` + `forward`) returning `(y_phys, log_sigma)` in native physical units with a disjoint `trust` head.
- `recipe_v3.json`: Deterministic `trainer_v3` optimizer, step count, L-BFGS polish, and held-out `train_fraction` settings.
- `dev-fixture.npz`: 64-row local smoke-test slice matching the official `<f8` `train.npz` schema.
- `submission/`, `source-envelope.json` & `recipe.json`: Pre-exported portable Level-4 envelope passing `cli preflight` (`CALIBRATED`).

## Local Preflight & Build

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge strainwave-flexspline-mechanics --version 1.0 --kit kits/strainwave-flexspline-mechanics-template-1.0
```

See [`kits/strainwave-flexspline-mechanics-1.0/README.md`](../strainwave-flexspline-mechanics-1.0/README.md), [`kits/MINER_PLAYBOOK_V3.md`](../MINER_PLAYBOOK_V3.md), and [`REFUSAL_CODES_V3.md`](../../REFUSAL_CODES_V3.md) for full contract budgets and troubleshooting.
