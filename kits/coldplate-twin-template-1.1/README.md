# Cold-Plate 1.1 Starter Kit (`ai-coldplate-nextstate-twin` v1.1 — Carbon-JAX v3.1)

Native **Carbon-JAX v3.1** `StateSpaceSpec` starter kit for **`ai-coldplate-nextstate-twin` `1.1`**:
- Entrypoint: `kits/coldplate-twin-template-1.1/recipe_v3.py`
- Config: `kits/coldplate-twin-template-1.1/recipe_v3.json` (`steps=320`, `learning_rate=0.012`, `polish_lbfgs_steps=25`, `train_fraction=0.85`, `batch_size=244`)
- Descriptor: `kits/ai_coldplate_nextstate_twin_1_1/exam_v3.json` (`tier="server_cdu"`, `dtype="float64"`, `horizon=50`, `dt_s=0.10`, `d_z_max=24`, `max_nodes=1000`)

## Quick Verification
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \
  --spec-dir kits --challenge ai-coldplate-nextstate-twin --version 1.1 \
  --kit kits/coldplate-twin-template-1.1 --json

PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli build-and-verify-kit \
  --spec-dir kits --challenge ai-coldplate-nextstate-twin --version 1.1 \
  --kit kits/coldplate-twin-template-1.1 --out-dir /tmp/coldplate11_v3_out
```

> **Dataset Note (`dev-fixture.npz` vs `train.npz`):** Always pass `--spec-dir kits` when running `carbon.jax_exam_v3.cli preflight` or `build-and-verify-kit` so your model trains and calibrates on the full official public solver dataset (`kits/<exam_dir>/train.npz`), matching the validator build lane. The small `dev-fixture.npz` inside the template folder is only a lightweight unit-test smoke fixture.
