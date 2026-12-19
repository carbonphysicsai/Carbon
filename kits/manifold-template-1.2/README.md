# Starter Template — Rack CDU Manifold & UQD 1.2 (`rack-cdu-manifold-uqd-maldistribution@1.2`)

Contract specification, physical laws, and channel bounds are in `SPEC.md`. Run local preflight before submitting:

```python
from carbon.jax_exam_v3 import auditor_v3, registry_v3

spec = registry_v3.load_spec_file("kits/rack_cdu_manifold_uqd_maldistribution_1_2/exam_v3.json")
report = auditor_v3.preflight_kit(spec, "kits/manifold-template-1.2/recipe_v3.json")
assert report["ok"], report
```
