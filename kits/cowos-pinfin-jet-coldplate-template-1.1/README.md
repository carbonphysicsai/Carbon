# Starter Template — CoWoS Pin-Fin & Impingement-Jet Cold-Plate 1.1 (`cowos-pinfin-jet-coldplate@1.1`)

Contract specification and channel bounds are in `SPEC.md`. Run local preflight before submitting:

```python
from carbon.jax_exam_v3 import auditor_v3, registry_v3

spec = registry_v3.load_spec_file("kits/cowos-pinfin-jet-coldplate-1.1/exam_v3.json")
report = auditor_v3.preflight_kit(spec, "kits/cowos-pinfin-jet-coldplate-template-1.1/recipe_v3.json")
assert report["ok"], report
```
