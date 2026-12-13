# Electric Motor Magnetics `1.13` Starter Kit (`Carbon-JAX v3.2`, `float64`)

Editable pure-JAX `ComponentSpec` starter baseline for **`electric-motor-magnetics` `1.13`** (`https://motor-1-13.carbonphysics.ai`, `26` inputs -> `251` outputs, `14` derived trust scalars).

## Quickstart

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge electric-motor-magnetics --version 1.13 \
  --kit kits/motor-template-1.13

PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli build-and-verify-kit \
  --spec-dir kits --challenge electric-motor-magnetics --version 1.13 \
  --kit kits/motor-template-1.13 --out-dir /tmp/my_motor113_build
```
