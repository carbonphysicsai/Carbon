# Starter Template — Dripless Quick-Disconnect Poppet & Cavitation 1.0 (`dripless-quick-disconnect-poppet-cavitation@1.0`)

Contract specification, physical laws, and channel bounds are in `SPEC.md`. Run local preflight before submitting:

```python
from carbon.jax_exam_v3 import auditor_v3, registry_v3

spec = registry_v3.load_spec_file("kits/dripless-quick-disconnect-poppet-cavitation-1.0/exam_v3.json")
report = auditor_v3.preflight_kit(spec, "kits/uqd-template-1.0/recipe_v3.json")
assert report["ok"], report
```
