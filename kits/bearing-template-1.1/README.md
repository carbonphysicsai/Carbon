# Starter Template — Cross-Roller Bearing Tilt & Contact 1.1 (`cross-roller-bearing-tilt-contact@1.1`)

Contract specification and channel bounds are in `SPEC.md`. Run local preflight before submitting:

```python
from carbon.jax_exam_v3 import auditor_v3, registry_v3

spec = registry_v3.load_spec_file("kits/cross_roller_bearing_tilt_contact_1_1/exam_v3.json")
report = auditor_v3.preflight_kit(spec, "kits/bearing-template-1.1/recipe_v3.json")
assert report["ok"], report
```
