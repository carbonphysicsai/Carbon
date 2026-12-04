"""`dev_grid.pool_only_adapter`: a POOL-ONLY overlay version (RB 2.0: no dev grid, no development evaluation) gets the pool
grader its dispatch installed in the Challenge's sealed module, so `physical_adapters.adapter` is not None for it while
`physical_adapters.py` (a producer file of Cooling 1.7) keeps its bytes.

Claims:
1. A pool-only overlay version's adapter is its sealed module's ``adapter(version)``, through `physical_adapters` too.
2. It is None when the version is not an overlay version, has a development evaluation, has no sealed evaluation, or
   its dispatch has not added it to the sealed module's ``POOL_VERSIONS`` (or that module is not loaded).
3. A 1.x F08 version still gets `f08_dual_pack`'s own adapter.

Every version, module and adapter here is a synthetic fixture.
"""

from __future__ import annotations

import sys
import types
from dataclasses import dataclass

import pytest

from carbon.challenge_kit import version_overlay, version_registry
from carbon.scoring import dev_grid, f08_dual_pack, physical_adapters

F08 = f08_dual_pack.CHALLENGE
VERSION = "9.7"
SENTINEL = object()


@dataclass(frozen=True)
class _Entry:
    development_evaluation: object
    sealed_evaluation: object


@pytest.fixture
def overlay(monkeypatch):
    """A synthetic, loaded sealed module for F08 whose dispatch added ``VERSION``; the version is an overlay version."""
    sealed = types.ModuleType("synthetic_f08_sealed_for_test")
    sealed.POOL_VERSIONS = {VERSION: ("synthetic-pool-sealed-v1", "synthetic-case")}
    sealed.adapter = lambda version: SENTINEL if version == VERSION else None
    monkeypatch.setitem(sys.modules, sealed.__name__, sealed)
    monkeypatch.setitem(version_overlay.SEALED_TARGET, F08, sealed.__name__)
    monkeypatch.setattr(
        version_overlay,
        "is_overlay",
        lambda cid, version: (cid, version) == (F08, VERSION),
    )
    entries = {(F08, VERSION): _Entry(None, "synthetic-pool-sealed-v1")}
    original = version_registry.entry
    monkeypatch.setattr(
        version_registry,
        "entry",
        lambda cid, version: entries.get((cid, version)) or original(cid, version),
    )
    return sealed, entries


def test_a_pool_only_overlay_version_gets_its_dispatched_pool_grader(overlay):
    assert dev_grid.pool_only_adapter(F08, VERSION) is SENTINEL
    assert dev_grid.adapter(F08, VERSION) is SENTINEL
    assert physical_adapters.adapter(F08, VERSION) is SENTINEL


def test_anything_else_gets_none(overlay, monkeypatch):
    sealed, entries = overlay
    # not an overlay version
    assert dev_grid.pool_only_adapter(F08, "9.8") is None
    entries[(F08, VERSION)] = _Entry(("dev-eval", "dev-case"), "synthetic-pool")
    assert dev_grid.pool_only_adapter(F08, VERSION) is None
    entries[(F08, VERSION)] = _Entry(None, None)
    assert dev_grid.pool_only_adapter(F08, VERSION) is None
    entries[(F08, VERSION)] = _Entry(None, "synthetic-pool-sealed-v1")
    monkeypatch.setattr(sealed, "POOL_VERSIONS", {})
    assert dev_grid.pool_only_adapter(F08, VERSION) is None
    monkeypatch.delitem(sys.modules, sealed.__name__)
    assert dev_grid.pool_only_adapter(F08, VERSION) is None


def test_a_1x_f08_version_keeps_its_own_adapter():
    assert physical_adapters.adapter(F08, "1.0") is f08_dual_pack.adapter(version="1.0")
