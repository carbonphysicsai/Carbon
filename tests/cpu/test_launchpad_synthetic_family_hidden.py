"""A synthetic test family never reaches a miner through the Launchpad (Lead 14054; multi-exam-conf 542c4c11).

A real, listed entry is marked ``synthetic_test`` here (nothing else about it changes), so the portfolio is the only
reason it leaves: the setup page's intake list and PyTorch list drop it, and a launch that names its exact id and
version is refused like any id the registry does not serve. The conformance test checks the readers underneath.
"""

from __future__ import annotations

import dataclasses

import pytest

from carbon.challenge_registry import campaigns, registry
from scripts.dev.miner_launchpad import environment_setup


def _flip(monkeypatch, key):
    """Mark the entry for ``key`` synthetic_test in the registry every reader reads; returns the key."""
    real = registry._entries()
    target = next(e for e in real if (e.challenge_id, e.version) == key)
    hidden = dataclasses.replace(target, portfolio=registry.SYNTHETIC_TEST)
    monkeypatch.setattr(
        registry, "_entries", lambda: tuple(hidden if e is target else e for e in real)
    )
    return key


def _keys(listed):
    return {(item["id"], item["version"]) for item in listed}


def _first(listed):
    assert listed, "no listed entry to mark"
    return min(_keys(listed))


def test_an_intake_family_marked_synthetic_leaves_the_setup_list_and_cannot_be_launched(
    monkeypatch,
):
    key = _first(environment_setup.intake_challenges())
    campaigns.campaign_for({"id": key[0], "version": key[1]})  # served before the mark
    _flip(monkeypatch, key)
    assert key not in _keys(environment_setup.intake_challenges())
    with pytest.raises(registry.ResolutionError):
        campaigns.campaign_for({"id": key[0], "version": key[1]})


def test_a_pytorch_family_marked_synthetic_leaves_the_pytorch_list(monkeypatch):
    key = _first(environment_setup.torch_challenges())
    _flip(monkeypatch, key)
    assert key not in _keys(environment_setup.torch_challenges())
