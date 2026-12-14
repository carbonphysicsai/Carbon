# Starter Template — CoWoS 4-Pin Q-DEIM & Bowed-TIM CDU Thermal-Pump Simplex Controller (`chiplet-qdeim-thermal-pump-policy@1.0`)

Run local preflight before submitting:
```python
from carbon.jax_exam_v3 import auditor_v3, registry_v3
spec = registry_v3.load_spec_file("kits/chiplet_qdeim_thermal_pump_policy_1_0/exam_v3.json")
report = auditor_v3.preflight_kit(spec, "kits/cooling-policy-template-1.0/recipe_v3.json")
assert report["ok"], report
```
