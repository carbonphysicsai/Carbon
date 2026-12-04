"""A door whose served version grades with K_crown draws refuses to start without its key file (door-code 17375).

RB C1b (custody-ops 17372): the RB 2.0 real-pack door started with no receiver.json ``menu_draw``; every grade
then ended FAILED_INFRA menu_rowcheck_unavailable, retried every 10 minutes, and never graded. Claims: a version with a
registered menu, row check or multi-row gate set is not served without the key file; with it, or for any other version,
the start passes unchanged. Synthetic registrations only.
"""

from __future__ import annotations

import pytest

from carbon.challenge_validator import crown_hold, direct_receiver
from carbon.scoring import relation_gate_grade

KEYED = {"menu_draw": {"key_file": "/var/lib/carbon/keys/k_crown"}}


@pytest.fixture
def registrations(monkeypatch):
    """Which synthetic versions register what: menu (m 1.0), row check (r 1.0), gate set (g 1.0), nothing (n 1.0)."""
    monkeypatch.setattr(
        crown_hold,
        "menu_registered",
        lambda cid, version: (cid, version) == ("m", "1.0"),
    )
    monkeypatch.setattr(
        crown_hold,
        "row_check_registered",
        lambda cid, version: (cid, version) == ("r", "1.0"),
    )
    monkeypatch.setattr(
        relation_gate_grade, "REGISTERED", {("g", "1.0"): lambda *_args: None}
    )


@pytest.mark.parametrize("challenge_id", ["m", "r", "g"])
def test_a_k_crown_version_without_its_key_file_refuses_at_start(
    registrations, challenge_id
):
    with pytest.raises(direct_receiver.ReceiverUnavailable) as refused:
        direct_receiver._require_crown_key({}, challenge_id, "1.0")
    assert "menu_draw_key_required_for_served_version" in str(refused.value)


@pytest.mark.parametrize("challenge_id", ["m", "r", "g"])
def test_a_k_crown_version_with_its_key_file_starts(registrations, challenge_id):
    direct_receiver._require_crown_key(KEYED, challenge_id, "1.0")


def test_any_other_version_starts_with_or_without_the_key_file(registrations):
    direct_receiver._require_crown_key({}, "n", "1.0")
    direct_receiver._require_crown_key(KEYED, "n", "1.0")
