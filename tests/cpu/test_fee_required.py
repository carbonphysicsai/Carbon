"""The versions that must charge the submission fee: Mainnet only, and exactly the named launches."""

from __future__ import annotations

import pytest

from carbon.challenge_registry import exam_registry
from carbon.challenge_validator import fee_required, submission_terms

LAUNCHES = (
    ("f08-ribbed-bracket", "2.0"),
    ("f08-ribbed-bracket", "2.1"),
    ("electric-motor-magnetics", "1.9"),
    ("electric-motor-magnetics", "1.10"),
    ("ai-chip-cooling", "1.0"),
    ("ai-chip-cooling", "1.1"),
)


@pytest.mark.parametrize("challenge_id,version", LAUNCHES)
def test_a_named_launch_requires_the_fee_on_mainnet_only(challenge_id, version):
    assert fee_required.required(116, challenge_id, version) is True
    assert fee_required.required(567, challenge_id, version) is False


@pytest.mark.parametrize(
    "challenge_id,version",
    [
        ("electric-motor-magnetics", "1.8"),
        ("f08-ribbed-bracket", "1.7"),
        ("f08-ribbed-bracket", "2.0.1"),
        ("unknown", "2.0"),
    ],
)
def test_no_other_version_is_required(challenge_id, version):
    assert fee_required.required(116, challenge_id, version) is False


def test_the_table_is_exactly_the_launches_with_a_registered_id():
    """The three launches and their three relaunches, each by its registered id and version; adding any row is a
    deliberate change here."""
    assert set(LAUNCHES) == fee_required.REQUIRED_VERSIONS


def _launched_without_the_fee(rows):
    """The (challenge id, version) of every ``{key: row}`` that is launched and not required to charge."""
    return sorted(
        key
        for key, row in rows.items()
        if row.get("launch", {}).get("state") == "launched"
        and key not in fee_required.REQUIRED_VERSIONS
    )


def test_a_launched_row_outside_the_table_is_found():
    rows = {
        ("new-exam", "1.0"): {"launch": {"state": "launched"}},
        ("old-exam", "1.0"): {"launch": {"state": "retired"}},
        ("closed-exam", "1.0"): {},
        LAUNCHES[0]: {"launch": {"state": "launched"}},
    }
    assert _launched_without_the_fee(rows) == [("new-exam", "1.0")]


def test_every_launched_registry_row_requires_the_fee():
    """A version cannot be launched by its registry row and open free: it must join the table in the same change. A
    refused row is not read, so none may exist here."""
    assert exam_registry.refused() == {}
    rows = {key: row for key, (row, _digest) in exam_registry._ROWS.items()}
    assert _launched_without_the_fee(rows) == []


@pytest.mark.parametrize("challenge_id,version", sorted(fee_required.REQUIRED_VERSIONS))
def test_every_version_that_charges_the_fee_is_on_terms_v1(challenge_id, version):
    """The fee's door accepts only the fee-bearing terms, so a charging version on any other would admit nothing."""
    found = submission_terms.required_version(challenge_id, version)
    assert found == "carbon-submission-terms-v1"
    assert submission_terms.PINNED_SHA256[found] == (
        "445a71d4ea982881295fb5f390d27e5d8580fc9f93e14f89743a4ef5d25cabf0"
    )
