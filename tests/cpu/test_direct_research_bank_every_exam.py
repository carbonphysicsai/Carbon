"""The research bank step runs for EVERY registered direct exam (BUG research bank tuple, Finney SN116).

`direct_campaign.research.bank` read ``.shape`` / ``.dtype`` / ``.tobytes()`` off the practice inputs, but a next-state
twin (Cold-Plate twin 1.0 / 1.1, Coupled-Actuator twin 1.0 / 1.1) serves them as a tuple of three arrays, so a miner's
research campaign on one stopped with ``AttributeError``. No test served the research material of a version registered
by rows. This one serves every public research document of every direct campaign, from the registries, so a new exam
or a new input form cannot be missed.
"""

from __future__ import annotations

import hashlib
from types import SimpleNamespace

import numpy as np
import pytest

from carbon.challenge_kit import physical_material
from carbon.direct_campaign import registered
from carbon.direct_campaign import research as direct_research
from carbon.direct_campaign import spec as direct_spec

#: Direct campaigns whose public material is not served, each with its reason. A key leaves this list only by being served.
UNSERVED = {
    # Battery is out of launch (OWNER-BATTERY-OUT-OF-LAUNCH-01) and 2.2 was never completed: not registered.
    ("battery-fastcharge-ageing-development-v1", "2.2"),
}


def _keys():
    code = {
        (spec.challenge_id, version)
        for spec in direct_spec.SPECS.values()
        for version in spec.versions
    }
    return sorted(code | set(registered.keys()))


KEYS = _keys()


def _spec(key):
    served = registered.keys()  # the module's function, not a dict
    if key in served:
        return registered.spec_for(*key)
    return direct_spec.SPECS[key[0]]


def _legacy(inputs):
    # the one-array bank's fields exactly as 7642d36d8 computed them
    return {
        "cases": int(inputs.shape[0]),
        "inputs_dtype": inputs.dtype.str,
        "inputs_shape": list(inputs.shape),
        "inputs_sha256": "sha256:"
        + hashlib.sha256(inputs.tobytes(order="C")).hexdigest(),
    }


def test_the_registries_name_the_tuple_exams():
    served = {key for key in KEYS if key not in UNSERVED}
    assert {
        ("ai-coldplate-nextstate-twin", "1.0"),
        ("ai-coldplate-nextstate-twin", "1.1"),
        ("coupled-actuator-nextstate-twin", "1.0"),
        ("coupled-actuator-nextstate-twin", "1.1"),
    } <= served


@pytest.mark.parametrize("key", KEYS, ids="@".join)
def test_every_direct_exam_serves_its_research_material(key):
    spec = _spec(key)
    if key in UNSERVED:
        assert not physical_material.is_registered(*key)
        with pytest.raises(ValueError, match="unregistered"):
            direct_research.DirectPublicMaterial(spec, key[1])("practice_data", None)
        return
    material = physical_material.bundle_material(*key)
    inputs = material["practice_inputs"]
    stored = {}
    workspace = SimpleNamespace(put=lambda name, body: stored.__setitem__(name, body))
    public = direct_research.DirectPublicMaterial(spec, key[1])
    practice = public("practice_data", workspace)["document"]
    assert practice["labels"] == direct_spec.HUMAN_INPUT
    assert practice["cases"] == len(material["practice_case_ids"])
    assert practice["role"] == "EXPOSED_DEVELOPMENT_DECISION_BANK"
    fields = {k: practice[k] for k in _legacy(np.zeros((1, 1)))}
    if type(inputs) is np.ndarray:
        assert fields == _legacy(inputs)
    else:
        parts = tuple(inputs)
        assert fields == {
            "cases": len(parts[0]),
            "inputs_dtype": [a.dtype.str for a in parts],
            "inputs_shape": [list(a.shape) for a in parts],
            "inputs_sha256": "sha256:"
            + hashlib.sha256(b"".join(a.tobytes(order="C") for a in parts)).hexdigest(),
        }
    # the rest of the research step: every public document and the composed parts
    for name in direct_research.NAMES:
        public(name, workspace)
    parts = direct_research.challenge_parts(spec, key[1])
    assert parts.key == direct_spec.key_for(spec, key[1])
    text = b"".join(v for k, v in stored.items() if k.endswith(".json")).decode()
    assert not any(case_id in text for case_id in material["practice_case_ids"])


def _bank(monkeypatch, inputs):
    spec = direct_spec.F08
    key = direct_spec.key_for(spec, spec.versions[0])
    material = {
        "practice_inputs": inputs,
        "disclosure": {"practice_role": "EXPOSED_DEVELOPMENT_DECISION_BANK"},
    }
    monkeypatch.setattr(physical_material, "bundle_material", lambda *key: material)
    with direct_spec.keyed(spec, key):
        return direct_research.bank(spec)


def test_a_tuple_bank_digests_its_parts_in_order(monkeypatch):
    a = np.arange(6.0).reshape(3, 2)
    b = np.arange(3.0).reshape(3, 1)
    forward = _bank(monkeypatch, (a, b))
    assert forward["cases"] == 3
    assert forward["inputs_dtype"] == ["<f8", "<f8"]
    assert forward["inputs_shape"] == [[3, 2], [3, 1]]
    joined = a.tobytes(order="C") + b.tobytes(order="C")
    assert forward["inputs_sha256"] == "sha256:" + hashlib.sha256(joined).hexdigest()
    assert _bank(monkeypatch, (b, a))["inputs_sha256"] != forward["inputs_sha256"]


def test_a_one_array_bank_keeps_its_fields(monkeypatch):
    a = np.arange(8, dtype=np.float32).reshape(4, 2)
    assert _bank(monkeypatch, a) == {
        **_legacy(a),
        "role": "EXPOSED_DEVELOPMENT_DECISION_BANK",
    }


@pytest.mark.parametrize(
    "inputs",
    [
        (),
        (np.zeros((3, 2)), np.zeros((4, 2))),
        (np.zeros((3, 2)), [[0.0]] * 3),
        (np.zeros((3, 2)), np.float64(1.0)),
        {"theta": np.zeros((3, 2))},
        [[0.0, 1.0]],
    ],
    ids=["empty", "rows-differ", "list-part", "scalar-part", "dict", "list"],
)
def test_another_bank_form_is_refused(monkeypatch, inputs):
    with pytest.raises(ValueError, match="practice inputs form not supported"):
        _bank(monkeypatch, inputs)
