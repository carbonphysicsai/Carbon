"""An armed overlay dispatch is never applied into a module that is still mid-import (a circular import: the sealed module
or the dispatch module in ``sys.modules`` with ``__spec__._initializing`` true). The key is held and applied exactly once
when both modules have finished importing; a module whose import fails leaves it unapplied (fail closed). With no module
mid-import the dispatch is applied at once, as before. Synthetic modules only: no Challenge module is imported.
"""

from __future__ import annotations

import importlib.machinery
import sys
import types

import pytest

from carbon.challenge_kit import version_overlay as overlay

KEY = ("synthetic-family", "9.9")
TARGET = "synthetic_sealed_initializing"
DISPATCH = "synthetic_dispatch_initializing"


@pytest.fixture
def scene(monkeypatch):
    monkeypatch.setattr(overlay, "_APPLIED", set())
    monkeypatch.setattr(overlay, "_ARMED", {})
    monkeypatch.setattr(overlay, "_WAITING", {})
    monkeypatch.setattr(overlay, "_DEFERRED", set())
    monkeypatch.setitem(overlay.SEALED_TARGET, KEY[0], TARGET)
    calls = []

    target = types.ModuleType(TARGET)
    target.__spec__ = importlib.machinery.ModuleSpec(TARGET, None)
    target.POOL_VERSIONS = {"1.0": ("pool-v1", "set")}
    target.adapter = lambda version: ("original", version)

    dispatch_module = types.ModuleType(DISPATCH)
    dispatch_module.__spec__ = importlib.machinery.ModuleSpec(DISPATCH, None)

    def dispatch(config):
        calls.append(config)
        return {
            "challenge": KEY[0],
            "version": KEY[1],
            "pool_versions": ("pool-v2", "set"),
            "adapter": lambda version: ("mine", version),
        }

    dispatch_module.dispatch = dispatch
    monkeypatch.setitem(sys.modules, TARGET, target)
    monkeypatch.setitem(sys.modules, DISPATCH, dispatch_module)
    block = {"module": DISPATCH, "config": {"k": 1}}
    return target, dispatch_module, block, calls


def _loading(module):
    """What the import system does when it starts a module's import."""
    module.__spec__._initializing = True


def _finished(module):
    """What the import system does when the module's import ends (its `_load_unlocked` finally)."""
    module.__spec__._initializing = False


def _applied(target):
    return "9.9" in target.POOL_VERSIONS and target.adapter("9.9") == ("mine", "9.9")


def test_no_module_mid_import_applies_at_once_as_before(scene):
    target, dispatch_module, block, calls = scene
    overlay._arm(KEY, block)
    assert _applied(target)
    assert calls == [{"k": 1}]
    assert KEY in overlay._APPLIED and not overlay._DEFERRED
    # no spec was touched
    assert type(target.__spec__) is importlib.machinery.ModuleSpec
    assert type(dispatch_module.__spec__) is importlib.machinery.ModuleSpec
    assert target.adapter("1.0") == ("original", "1.0")


def test_a_dispatch_module_mid_import_is_not_applied_until_it_finishes(scene):
    target, dispatch_module, block, calls = scene
    _loading(dispatch_module)
    overlay._arm(KEY, block)
    assert not calls and "9.9" not in target.POOL_VERSIONS
    assert target.adapter("9.9") == ("original", "9.9")
    assert KEY in overlay._ARMED and KEY not in overlay._APPLIED
    assert KEY in overlay._DEFERRED
    _finished(dispatch_module)
    assert _applied(target)
    assert calls == [{"k": 1}]
    assert KEY in overlay._APPLIED and not overlay._DEFERRED
    assert type(dispatch_module.__spec__) is importlib.machinery.ModuleSpec
    # exactly once: a later finish, retry or install of the same key applies nothing again
    _finished(dispatch_module)
    overlay._retry()
    overlay._apply_pending(TARGET, target)
    assert calls == [{"k": 1}]


def test_a_sealed_module_mid_import_is_not_extended_until_it_finishes(scene):
    target, _dispatch_module, block, calls = scene
    _loading(target)
    overlay._arm(KEY, block)
    assert not calls and "9.9" not in target.POOL_VERSIONS
    assert KEY in overlay._DEFERRED and KEY not in overlay._APPLIED
    _finished(target)
    assert _applied(target)
    assert calls == [{"k": 1}]
    overlay._retry()
    assert calls == [{"k": 1}]


def test_both_mid_import_waits_for_the_last_one(scene):
    target, dispatch_module, block, calls = scene
    _loading(target)
    _loading(dispatch_module)
    overlay._arm(KEY, block)
    _finished(target)
    # the dispatch module is still loading
    assert not calls and KEY in overlay._DEFERRED
    _finished(dispatch_module)
    assert _applied(target)
    assert calls == [{"k": 1}]
    assert KEY in overlay._APPLIED and not overlay._DEFERRED


def test_the_sealed_import_hook_after_its_code_ran_still_waits_for_a_loading_dispatch(
    scene,
):
    target, dispatch_module, block, calls = scene
    overlay._ARMED[KEY] = block
    # the `_After` hook runs inside the target's import, after its code ran
    _loading(target)
    _loading(dispatch_module)
    overlay._apply_pending(TARGET, target, ran=True)
    assert not calls and KEY in overlay._DEFERRED
    _finished(dispatch_module)  # the target is still marked loading: not extended yet
    assert not calls
    _finished(target)
    assert _applied(target) and calls == [{"k": 1}]


def test_a_failed_import_leaves_the_version_unapplied(scene, monkeypatch):
    target, dispatch_module, block, calls = scene
    _loading(dispatch_module)
    overlay._arm(KEY, block)
    # the import system drops a module whose code raised
    monkeypatch.delitem(sys.modules, DISPATCH)
    _finished(dispatch_module)
    assert not calls
    assert "9.9" not in target.POOL_VERSIONS
    assert target.adapter("9.9") == ("original", "9.9")  # never a wrong grader
    assert KEY in overlay._ARMED and KEY not in overlay._APPLIED
