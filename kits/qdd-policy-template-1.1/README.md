# Starter Template — QDD 1 kHz Active-Notch & Thermal/Demag Simplex Policy 1.1 (`qdd-active-notch-thermal-simplex-policy@1.1`)

Contract specification and channel bounds are in `SPEC.md`. Run local preflight before submitting:

```python
from carbon.jax_exam_v3 import auditor_v3, registry_v3

spec = registry_v3.load_spec_file("kits/qdd_active_notch_thermal_simplex_policy_1_1/exam_v3.json")
report = auditor_v3.preflight_kit(spec, "kits/qdd-policy-template-1.1/recipe_v3.json")
assert report["ok"], report
```
