# Ribbed Bracket `2.3` Starter Kit (`Carbon-JAX v3.2`, `float64`)

Editable pure-JAX `ComponentSpec` starter baseline for **`f08-ribbed-bracket` `2.3`** (`https://rb-2-3.carbonphysics.ai`, `31` inputs -> `24` outputs in `float64`).

## Quickstart

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge f08-ribbed-bracket --version 2.3 \
  --kit kits/rb-template-2.3

PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli build-and-verify-kit \
  --spec-dir kits --challenge f08-ribbed-bracket --version 2.3 \
  --kit kits/rb-template-2.3 --out-dir /tmp/my_rb23_build
```
