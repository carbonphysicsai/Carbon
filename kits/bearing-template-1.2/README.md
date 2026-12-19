# Starter Template — Cross-Roller Bearing Contact 1.2 (`cross-roller-bearing-tilt-contact@1.2`)

Contract specification, physical laws, and channel bounds are in `SPEC.md`. Run local preflight before submitting:

```python
from carbon.jax_exam_v3 import auditor_v3, registry_v3

spec = registry_v3.load_spec_file("kits/cross_roller_bearing_tilt_contact_1_2/exam_v3.json")
report = auditor_v3.preflight_kit(spec, "kits/bearing-template-1.2/recipe_v3.json")
assert report["ok"], report
```
