"""The private crown floor file (`crown_official.read_private_floor`; owner CROWN-CONFIRMATION-SET).

Claims:
1. a public crown row carrying the confirmation floor or its floor members refuses (those are scores on the hidden
   confirmation sets, never public);
2. the door reads them from an owner-only canonical file naming the served version; a missing, malformed, loose-mode,
   non-canonical, extra-key or other-version file refuses (fail closed);
3. only the file's sha256 enters the rule digest (public), salted by a required 64-hex CSPRNG ``salt`` so it cannot be
   searched back to the few unknown numbers; the install log carries no confirmation value;
4. served without the file, a row whose first crown needs the confirmation bar refuses; a public reader of the same
   row (not served, no file) reads the public row.

Synthetic fixtures only.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest
from test_crown_baseline_floor import (  # noqa: F401  (restore is a fixture)
    FLOOR,
    MARGIN,
    _registry,
    restore,
)
from test_crown_minimum_total import BOTH, _members, floor_file

from carbon.challenge_validator import crown_official

CONF = crown_official.CONFIRMATION_FLOOR
MEMBERS = crown_official.FLOOR_MEMBERS
MINIMUM = crown_official.MINIMUM_TOTAL
NAME, VERSION = "f08-ribbed-bracket", "2.0"
# a synthetic confirmation floor whose digits are easy to search for in a log
SECRET = -0.0123456789
PUBLIC = {
    "margin": MARGIN,
    FLOOR: 0.2,
    MINIMUM: 0.05,
    "confirmation": BOTH,
}
PRIVATE = {CONF: SECRET, MEMBERS: _members(0.2, SECRET)}

posix_modes = pytest.mark.skipif(
    os.name != "posix", reason="owner-only mode bits are POSIX"
)


def _read(tmp_path, found, served=True):
    return crown_official.registered(
        NAME, VERSION, path=_registry(tmp_path, PUBLIC), floor_file=found, served=served
    )


def _invalid(tmp_path, found):
    with pytest.raises(crown_official.CrownOfficialInvalid) as caught:
        _read(tmp_path, found)
    return caught.value.args[0]


@pytest.mark.parametrize("key", [CONF, MEMBERS])
def test_a_public_row_carrying_a_confirmation_number_refuses(tmp_path, key):
    entry = {**PUBLIC, key: PRIVATE[key]}
    for served in (False, True):
        with pytest.raises(crown_official.CrownOfficialInvalid) as caught:
            crown_official.registered(
                NAME, VERSION, path=_registry(tmp_path, entry), served=served
            )
        assert caught.value.args[0] == "crown_official_confirmation_floor_is_private"


@posix_modes
def test_the_door_reads_the_private_values_from_the_file(tmp_path):
    rule = _read(tmp_path, floor_file(tmp_path, PRIVATE))
    assert rule[CONF] == pytest.approx(SECRET)
    assert rule[FLOOR] == 0.2


@posix_modes
def test_only_the_file_digest_enters_the_rule_digest(tmp_path):
    found = floor_file(tmp_path, PRIVATE)
    raw = Path(found).read_bytes()
    rule = _read(tmp_path, found)
    expected = crown_official._entry_digest(
        f"{NAME} {VERSION}",
        {**PUBLIC, "private_floor_sha256": hashlib.sha256(raw).hexdigest()},
    )
    assert rule["digest"] == expected
    # the same values under a fresh salt give another digest: the public digest cannot be searched back to the values
    again = _read(tmp_path, floor_file(tmp_path, PRIVATE))
    assert again["digest"] != expected
    assert again[CONF] == rule[CONF]


@posix_modes
def test_the_install_log_carries_no_confirmation_value(tmp_path, restore):  # noqa: F811
    lines = []
    crown_official.install(
        NAME,
        VERSION,
        path=_registry(tmp_path, PUBLIC),
        log=lines.append,
        floor_file=floor_file(tmp_path, PRIVATE),
    )
    text = "\n".join(lines)
    assert "0123456789" not in text and CONF not in text and MEMBERS not in text


def test_served_without_the_file_a_row_that_needs_it_refuses(tmp_path):
    assert _invalid(tmp_path, None) == "crown_official_floor_members_missing"
    # a public reader of the same row reads the public row
    assert _read(tmp_path, None, served=False)[FLOOR] == 0.2


@posix_modes
@pytest.mark.parametrize(
    "spoil",
    [
        "missing",
        "relative",
        "loose_file",
        "loose_folder",
        "not_canonical",
        "extra_key",
        "missing_key",
        "other_version",
        "other_challenge",
        "other_schema",
        "no_salt",
        "short_salt",
        "upper_salt",
        "number_salt",
        "not_json",
        "too_big",
        "symlink",
    ],
)
def test_a_bad_floor_file_refuses(tmp_path, spoil):
    found = floor_file(tmp_path, PRIVATE)
    document = json.loads(Path(found).read_bytes())

    def rewrite(value, **dump):
        os.chmod(found, 0o600)
        with open(found, "wb") as out:
            out.write(
                value if type(value) is bytes else json.dumps(value, **dump).encode()
            )
        os.chmod(found, 0o600)

    canonical = {"sort_keys": True, "separators": (",", ":")}
    if spoil == "missing":
        os.remove(found)
    elif spoil == "relative":
        found = os.path.relpath(found)
    elif spoil == "loose_file":
        os.chmod(found, 0o640)
    elif spoil == "loose_folder":
        os.chmod(os.path.dirname(found), 0o750)
    elif spoil == "not_canonical":
        rewrite(document, indent=1, sort_keys=True)
    elif spoil == "extra_key":
        rewrite({**document, "note": "x"}, **canonical)
    elif spoil == "missing_key":
        rewrite({k: v for k, v in document.items() if k != MEMBERS}, **canonical)
    elif spoil == "other_version":
        rewrite({**document, "version": "1.9"}, **canonical)
    elif spoil == "other_challenge":
        rewrite({**document, "challenge": "ai-chip-cooling"}, **canonical)
    elif spoil == "other_schema":
        rewrite({**document, "schema": "carbon.other.v1"}, **canonical)
    elif spoil == "no_salt":
        rewrite({k: v for k, v in document.items() if k != "salt"}, **canonical)
    elif spoil == "short_salt":
        rewrite({**document, "salt": document["salt"][:32]}, **canonical)
    elif spoil == "upper_salt":
        rewrite({**document, "salt": "AB" * 32}, **canonical)
    elif spoil == "number_salt":
        rewrite({**document, "salt": 7}, **canonical)
    elif spoil == "not_json":
        rewrite(b"{not json")
    elif spoil == "too_big":
        rewrite(b" " * (crown_official.PRIVATE_FLOOR_MAX_BYTES + 1))
    elif spoil == "symlink":
        link = os.path.join(os.path.dirname(found), "link.json")
        os.symlink(found, link)
        found = link
    assert _invalid(tmp_path, found) == "crown_official_private_floor_invalid"


@posix_modes
def test_floor_members_in_the_file_are_still_checked(tmp_path):
    failed = {CONF: SECRET, MEMBERS: _members(0.2, SECRET, gates="FAIL")}
    found = _invalid(tmp_path, floor_file(tmp_path, failed))
    assert found == "crown_official_floor_member_failed_gate"
    lowered = {CONF: SECRET - 0.01, MEMBERS: _members(0.2, SECRET)}
    found = _invalid(tmp_path, floor_file(tmp_path, lowered))
    assert found == "crown_official_floor_not_the_members"
