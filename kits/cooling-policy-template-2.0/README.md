# Starter Template — Cooling Supervisory Policy, Rack CDU with 4 Sleds (`chiplet-qdeim-thermal-pump-policy@2.0`)

Contract specification and channel bounds are in `SPEC.md`. Run local preflight before submitting:

```python
from carbon.jax_exam_v3 import auditor_v3, registry_v3

spec = registry_v3.load_spec_file("kits/chiplet_qdeim_thermal_pump_policy_2_0/exam_v3.json")
report = auditor_v3.preflight_kit(spec, "kits/cooling-policy-template-2.0/recipe_v3.json")
assert report["ok"], report
```

The closed-loop score penalises pump power, junction over-temperature, supply-to-return over-pressure and valve movement. Their weights are set at the door.
