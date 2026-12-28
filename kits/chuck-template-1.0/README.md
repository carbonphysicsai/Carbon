# Starter Template — Thermo-Elastic Wafer Chuck & Laser Optics 1.0 (`thermo-elastic-wafer-chuck-and-laser-optics@1.0`)

Contract specification, physical laws, and channel bounds are in `SPEC.md`. Run local preflight before submitting:

```python
from carbon.jax_exam_v3 import auditor_v3, registry_v3

spec = registry_v3.load_spec_file("kits/thermo-elastic-wafer-chuck-and-laser-optics-1.0/exam_v3.json")
report = auditor_v3.preflight_kit(spec, "kits/chuck-template-1.0/recipe_v3.json")
assert report["ok"], report
```
