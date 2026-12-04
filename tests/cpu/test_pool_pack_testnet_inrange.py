"""pool_pack asks for the testnet in-range document exactly when the testnet grade binds one (exam-rb 12715).

Claims:
1. On an EXPLICITLY testnet process, RB 2.0's pack requires ``--in-range-cases`` (the testnet pin set ADDS the public
   in-range set, `testnet_fixture_admission.ADDED_FIELDS`) though the raw registration names none.
2. On every other network (unset, empty, finney) nothing is added: the raw registration alone decides, unchanged.
3. A version without a testnet pin set adds nothing on testnet.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from carbon.scoring import testnet_fixture_admission as fixture

ROOT = Path(__file__).resolve().parents[2]
ENV = fixture.NETWORK_ENVIRONMENT
LEAF = ("physics", "in_range_cases_sha256")


@pytest.fixture(autouse=True)
def path_a(monkeypatch):
    """The path A mechanism on RB 2.0's RETIRED pins (the live registry is empty since 1 Dec 2026)."""
    monkeypatch.setattr(
        fixture, "testnet_pins", lambda: {fixture.RB20: fixture.retired_rb20_pins()}
    )


def _pool_pack():
    spec = importlib.util.spec_from_file_location(
        "pool_pack_testnet_inrange_under_test",
        ROOT / "scripts/dev/sealed_exam/pool_pack.py",
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_an_explicit_testnet_rb_pack_requires_the_in_range_document(monkeypatch):
    monkeypatch.setenv(ENV, "testnet")
    pool_pack = _pool_pack()
    assert "in_range_cases_sha256" in fixture.testnet_pins()[fixture.RB20]
    assert LEAF in pool_pack._testnet_added_leaves(*fixture.RB20)
    assert any(row[2] == LEAF for row in pool_pack.SEALED_DOCUMENTS)


@pytest.mark.parametrize("network", [None, "", "finney", "Testnet"])
def test_no_other_network_adds_a_leaf(network, monkeypatch):
    if network is None:
        monkeypatch.delenv(ENV, raising=False)
    else:
        monkeypatch.setenv(ENV, network)
    assert _pool_pack()._testnet_added_leaves(*fixture.RB20) == frozenset()


def test_a_version_without_a_testnet_pin_set_adds_nothing(monkeypatch):
    monkeypatch.setenv(ENV, "testnet")
    pool_pack = _pool_pack()
    assert pool_pack._testnet_added_leaves("chip-cold-plate", "9.9") == frozenset()
