"""Which Challenge versions must charge the submission fee, so that one never opens free by a missing policy file.

The fee's price and every other value live in the validator host's own policy file, outside the repository. This table
holds no value: it only names the versions whose fee is ON at their Mainnet launch (owner, 28 Nov 2026:
"We want the submission fee active at challenge launch and active for all 3 challenges."). The door treats a required
version with no usable policy row as an unreadable policy and refuses; it is never free.

The third, AI Chip Cooling 1.0 (`ai-chip-cooling`, owner 28 Nov 2026), has no registry row yet; it is named here so it
can never open free. This entry is private: the public table names it only from its announcement.
"""

from __future__ import annotations

#: The one network the requirement holds on: Mainnet.
REQUIRED_NETUID = 116
#: (challenge id, version) of every version launched with the fee on: 3 launches and their 3 relaunches.
REQUIRED_VERSIONS = frozenset(
    {
        ("ai-chip-cooling", "1.0"),
        ("ai-chip-cooling", "1.1"),
        ("electric-motor-magnetics", "1.10"),
        ("electric-motor-magnetics", "1.9"),
        ("f08-ribbed-bracket", "2.0"),
        ("f08-ribbed-bracket", "2.1"),
    }
)


def required(netuid: int, challenge_id: str, version: str) -> bool:
    """Whether a door on ``netuid`` serving this version must refuse unless its fee policy row is usable."""
    return netuid == REQUIRED_NETUID and (challenge_id, version) in REQUIRED_VERSIONS
