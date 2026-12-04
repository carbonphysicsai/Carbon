"""Testnet stand-in pool rows (path C: registry-a 16365, v2 16395, joint 14738 (4); door-code 16396).

Claims (v2 16395 conditions):
1. a STAND-IN marked row is absent for every reader off an explicitly testnet door (finney, localnet, unset): the grade
   readers refuse it as unregistered, the listing and describe readers do not see it; on a testnet door it is the row
   without its mark;
2. the mark and the stand-in shas change together: a marked row whose shas differ from its listing, a listed version
   without the mark, a wrong label, or a listed stand-in sha on any unmarked row all refuse;
3. every module that reads pool_constants.json reads it through `constants_document` or `constants_versions`.
Synthetic rows only: no production value.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

from carbon.challenge_kit import standin_rows as standin
from carbon.challenge_validator import crown_card, crown_hold
from carbon.scoring import pool_version

ROOT = Path(__file__).resolve().parents[2]
KEY = "x-standin 1.0"
STANDIN = "ab" * 32
OTHER = "cd" * 32
OFF = [None, "", "finney", "localnet"]


def _row(sha=STANDIN, marked=True):
    row = {
        "pool_only": True,
        "a_multiplier": 1,
        "menu": {"epoch": "E1"},
        "row_check": {"epoch": "E1"},
        "optimizer": {"coverage_class_vocabulary": ["hard_a"]},
        "physics": {"gate_threshold": {"y": 1.0}, "total_rule": "a_only"},
        "fit_breaker": {"separation_read_sha256": sha},
    }
    if marked:
        row[standin.STANDIN_MARK] = standin.STANDIN_LABEL
    return row


@pytest.fixture
def listed(monkeypatch):
    rows = {("x-standin", "1.0"): {"fit_breaker.separation_read_sha256": STANDIN}}
    monkeypatch.setattr(standin, "STANDIN_ROWS", rows)


def _file(tmp_path, versions):
    path = tmp_path / "pool_constants.json"
    document = {"schema": pool_version.SCHEMA, "versions": versions}
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def _network(monkeypatch, value):
    if value is None:
        monkeypatch.delenv(standin.NETWORK_ENVIRONMENT, raising=False)
    else:
        monkeypatch.setenv(standin.NETWORK_ENVIRONMENT, value)


@pytest.mark.parametrize("network", OFF)
def test_off_testnet_the_row_is_absent(listed, monkeypatch, tmp_path, network):
    _network(monkeypatch, network)
    path = _file(tmp_path, {KEY: _row(), "y-real 1.0": _row(OTHER, marked=False)})
    versions = standin.constants_document(path)["versions"]
    assert set(versions) == {"y-real 1.0"}


def test_on_testnet_the_row_is_there_without_its_mark(listed, monkeypatch, tmp_path):
    _network(monkeypatch, "testnet")
    versions = standin.constants_document(_file(tmp_path, {KEY: _row()}))["versions"]
    assert standin.STANDIN_MARK not in versions[KEY]
    assert versions[KEY]["fit_breaker"]["separation_read_sha256"] == STANDIN


@pytest.mark.parametrize(
    ("versions", "code"),
    [
        ({KEY: _row(OTHER)}, "testnet_standin_shas_differ_from_the_listing"),
        ({KEY: _row(marked=False)}, "testnet_standin_row_unmarked"),
        ({"y-real 1.0": _row(marked=False)}, "testnet_standin_sha_on_an_unmarked_row"),
    ],
)
def test_the_mark_and_the_shas_change_together(listed, tmp_path, versions, code):
    if KEY not in versions:
        versions = {**versions, KEY: _row()}
    with pytest.raises(standin.StandinRowRefused) as refused:
        standin.constants_document(_file(tmp_path, versions))
    assert refused.value.args[0] == code


def test_a_wrong_label_or_an_unlisted_mark_refuses(listed, tmp_path):
    wrong = {**_row(), standin.STANDIN_MARK: "stand-in"}
    with pytest.raises(standin.StandinRowRefused):
        standin.constants_document(_file(tmp_path, {KEY: wrong}))
    with pytest.raises(standin.StandinRowRefused):
        standin.constants_document(_file(tmp_path, {"z-other 1.0": _row(OTHER)}))


@pytest.mark.parametrize("network", OFF)
def test_every_reader_refuses_or_does_not_see_the_row_off_testnet(
    listed, monkeypatch, tmp_path, network
):
    _network(monkeypatch, network)
    path = _file(tmp_path, {KEY: _row()})
    grade_readers = (
        pool_version.registered_policies,
        pool_version.registered_a_multiplier,
    )
    for read in grade_readers:
        with pytest.raises(pool_version.PoolConstantsNotRegistered):
            read("x-standin", "1.0", path=path)
    assert pool_version.registered_gates("x-standin", "1.0", path=path) is None
    assert crown_hold.menu_registered("x-standin", "1.0", path=path) is False
    assert crown_hold.row_check_registered("x-standin", "1.0", path=path) is False
    raw = path.read_bytes()
    with pytest.raises(crown_card.KingCardRefused):
        crown_card.public_names(raw, "x-standin", "1.0")
    with pytest.raises(crown_card.KingCardRefused):
        crown_card.accuracy_alone(raw, "x-standin", "1.0")
    sys.path.insert(0, str(ROOT / "scripts" / "dev" / "sealed_exam"))
    import pool_pack

    assert pool_pack.pool_only_registered("x-standin", "1.0", constants=path) is False


def test_on_testnet_the_listing_readers_see_it(listed, monkeypatch, tmp_path):
    _network(monkeypatch, "testnet")
    raw = _file(tmp_path, {KEY: _row()}).read_bytes()
    assert crown_card.public_names(raw, "x-standin", "1.0") == (["y"], ["hard_a"])
    assert crown_card.accuracy_alone(raw, "x-standin", "1.0") is True


#: Files that name the pool constants file and read bytes, and how each reads them. Producer-pinned grading files must
#: not be edited (their digest binds packs): the two baseline dual packs read a pack-local alias, never this file.
_PRODUCER_PINNED = {
    "carbon/scoring/motor_pool_baseline_dual_pack.py",
    "carbon/scoring/cooling_pool_baseline_dual_pack.py",
    # reads the file's bytes and hands them to crown_card.public_names / accuracy_alone, which filter them
    "scripts/dev/king_card_render.py",
}
_NAMES = re.compile(
    r"pool_version\.CONSTANTS|_POOL_CONSTANTS|path=CONSTANTS|CONSTANTS if path"
)
_DIRECT = re.compile(r"(CONSTANTS|constants)\S*\)\.read_bytes\(\)")


def test_every_reader_of_the_file_goes_through_the_loader():
    readers = []
    for base in ("carbon", "scripts"):
        for path in sorted((ROOT / base).rglob("*.py")):
            text = path.read_text(encoding="utf-8")
            name = path.relative_to(ROOT).as_posix()
            if name in _PRODUCER_PINNED or not _NAMES.search(text):
                continue
            if ".read_bytes()" in text or "constants_document" in text:
                readers.append(name)
                routed = "constants_document" in text or "constants_versions" in text
                assert routed, name
                for line in text.splitlines():
                    direct = _DIRECT.search(line)
                    assert not direct or "constants_document" in line, name
    assert "carbon/scoring/pool_version.py" in readers
