"""Graph route v2, self-trust interface (SELF_TRUST DESIGN_v2, head H2): a version MAY register a trust interface of
`outputs + k` columns beside its base interface. The recipe binds one of the two interface digests; that binding is the
explicit declaration. Every existing version offers none, so its interface, adapter block and limits are unchanged.
"""

from __future__ import annotations

import dataclasses

import pytest

from carbon.development_session import physical_graph_adapter_v2 as v2


def test_a_served_version_offers_a_trust_interface_only_when_it_registered_one():
    # registered in code (Motor 1.9) or by its exam registry build row's trust block (RB 2.0, trust_outputs 22); every
    # other served version offers none
    from carbon.development_session import physical_graph_trust_registry as registry

    for key, spec in v2.SPECS.items():
        registered = (
            key in registry.REGISTRATIONS or registry.registered(*key) is not None
        )
        assert (spec.trust_outputs > 0) == registered, key
    # the served trust versions: Motor 1.9 (in code, owner MOTOR19-TRUST-REGISTRATION) and RB 2.0 (its build row)
    offered = {key for key, spec in v2.SPECS.items() if spec.trust_outputs}
    # the joint's build row registers a trust block too: served (so offered) only on an explicitly testnet door, its
    # rows being path C stand-in-only there (`registry_rows.served_version`)
    import registry_rows

    joint = ("ai-chip-cooling", "1.0")
    # the relaunch versions' build rows each register a trust block (trust_outputs 22, 3, 9)
    relaunch = (
        ("f08-ribbed-bracket", "2.1"),
        ("ai-chip-cooling", "1.1"),
        ("electric-motor-magnetics", "1.10"),
    )
    assert offered == {
        ("electric-motor-magnetics", "1.9"),
        ("f08-ribbed-bracket", "2.0"),
        *((joint,) if registry_rows.served_version(joint) else ()),
        *(key for key in relaunch if registry_rows.served_version(key)),
    }


@pytest.mark.parametrize(
    "key", sorted(key for key, spec in v2.SPECS.items() if not spec.trust_outputs)
)
def test_a_version_without_trust_keeps_its_interface_and_block_exactly(key):
    spec = v2.SPECS[key]
    base = v2.graph_interface(spec)
    assert base.outputs == ((spec.dtype, (spec.outputs,)),)
    assert base.digest() == v2.graph_interface(spec, trust=False).digest()
    assert "trust" not in v2.adapter_block(*key)
    with pytest.raises(ValueError, match="no trust interface"):
        v2.graph_interface(spec, trust=True)


def test_a_trust_version_registers_a_second_wider_interface_with_its_own_digest():
    spec = dataclasses.replace(next(iter(v2.SPECS.values())), trust_outputs=3)
    base, trust = v2.graph_interface(spec), v2.graph_interface(spec, trust=True)
    assert base.outputs == ((spec.dtype, (spec.outputs,)),)
    assert trust.outputs == ((spec.dtype, (spec.outputs + 3,)),)
    assert base.inputs == trust.inputs
    assert base.digest() != trust.digest()
    # the base interface of a trust version is byte-identical to the same version without the field
    plain = dataclasses.replace(spec, trust_outputs=0)
    assert v2.graph_interface(plain).digest() == base.digest()


def test_the_adapter_block_names_the_trust_interface_only_for_a_trust_version(
    monkeypatch,
):
    key, spec = next(iter(v2.SPECS.items()))
    trust_spec = dataclasses.replace(spec, trust_outputs=2)
    monkeypatch.setitem(v2.SPECS, key, trust_spec)
    block = v2.adapter_block(*key)
    trust = block["trust"]
    assert trust["outputs"] == 2
    assert trust["interface_output_shape"] == [spec.outputs + 2]
    assert trust["mode"] == "the interface digest the recipe binds"
    # H3d-2c: the trust trainer and state it uses are named ONLY here, so no other version's block moves
    assert trust["trainer"]["module"] == v2.TRAINER_V4_MODULE
    assert trust["trainer"]["sha256"] == "sha256:" + v2.TRAINER_V4_SHA256
    assert trust["state_schema"] == "carbon.development.graph-ensemble-trust-state.v1"
    without = dict(block)
    del without["trust"]
    monkeypatch.setitem(v2.SPECS, key, spec)
    assert without == v2.adapter_block(*key)
