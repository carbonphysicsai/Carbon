"""A family's code direct spec serves only the versions its code serves (release 11936 late red 1: the F08 spec listed
RB 2.0, registered by rows, so `direct.describe` read F08's 1.x public module for it).

Claims:
1. Every version of the F08 and F02 code specs is code-served.
2. A version registered by rows (RB 2.0) is in no code spec: its own registered spec serves it, with its build module.
"""

from __future__ import annotations

import pytest

from carbon.challenge_registry.code_served import code_serves
from carbon.direct_campaign import registered
from carbon.direct_campaign import spec as direct_spec


@pytest.mark.parametrize("name", ["F08", "F02"])
def test_a_code_spec_lists_only_code_served_versions(name):
    spec = getattr(direct_spec, name)
    assert spec.versions
    assert all(code_serves(spec.challenge_id, version) for version in spec.versions)


@pytest.mark.parametrize("key", sorted(registered.keys()))
def test_a_row_registered_version_is_in_no_code_spec(key):
    cid, version = key
    for spec in direct_spec.SPECS.values():
        assert not (spec.challenge_id == cid and version in spec.versions)
        if spec.challenge_id == cid:
            with pytest.raises(ValueError, match="direct campaign version required"):
                direct_spec.key_for(spec, version)
    assert registered.spec_for(cid, version).public().__name__ != (
        "carbon.challenge_kit.f08_public"
    )
