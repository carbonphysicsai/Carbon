# Starter Template — eVTOL DC-Link Film Capacitor Ripple & Electrothermal 1.0 (`evtol-dclink-film-capacitor-ripple-thermal@1.0`)

Contract specification, physical laws, and channel bounds are in `SPEC.md`. Run local preflight before submitting:

```python
from carbon.jax_exam_v3 import auditor_v3, registry_v3

spec = registry_v3.load_spec_file("kits/evtol-dclink-film-capacitor-ripple-thermal-1.0/exam_v3.json")
report = auditor_v3.preflight_kit(spec, "kits/dclink-template-1.0/recipe_v3.json")
assert report["ok"], report
```
