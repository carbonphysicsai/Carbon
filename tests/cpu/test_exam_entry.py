"""The catalog entry of a version registered by data: offered as a pool version is, retired by one word, live entries unmoved."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from carbon.challenge_kit import standin_rows, version_registry
from carbon.challenge_registry import (
    exam_build,
    exam_entry,
    exam_registry,
    published_exam,
    registry,
)

KEY = ("zz-synthetic", "0.1")
ROW = {
    "title": "Synthetic exam",
    "portfolio": "launch_pending_readiness",
    "status": "open",
}
#: main fe148ac4: the sha256 of each live entry's summary on a host with no facts, read before this change.
LIVE = {
    (
        "electric-motor-magnetics",
        "1.8",
    ): "3fb28df925846fa046b949ae8ca4f505fce51656c3574a1d0d4031005a70971a",
    (
        "chip-cold-plate",
        "1.8",
    ): "6fdfdfdedc5730036b67b3dd9e5996790e48297ab14759275f434e1dd32c6e06",
    (
        "f08-ribbed-bracket",
        "1.7",
    ): "da82d675fe1d20a45aa7bf8d14627b52f64d53067e8f78e75f14be9cc941b34e",
    ("f02", "2.5"): "ea9cbadf71668ef7d2e656d0180b1a7c74126ee591cda0f61631ba098c445f33",
}


@pytest.fixture
def rows(monkeypatch):
    """One synthetic entry row with a good build row; the test changes what it holds."""
    held = {"entry": dict(ROW), "build": {"graph_spec": {"rows": 8}}, "key": KEY}
    monkeypatch.setattr(exam_entry, "REFUSED", {})
    exam_entry._serving.cache_clear()
    monkeypatch.setattr(
        exam_registry,
        "keys",
        lambda name: (held["key"],) if name == "entry" and held["entry"] else (),
    )
    monkeypatch.setattr(exam_registry, "field", lambda *asked: dict(held["entry"]))
    real = exam_build.code_serves
    monkeypatch.setattr(
        exam_build, "code_serves", lambda *key: key != KEY and real(*key)
    )

    def block(*key):
        if isinstance(held["build"], Exception):
            raise held["build"]
        return held["build"]

    monkeypatch.setattr(exam_build, "block", block)
    yield held
    exam_entry._serving.cache_clear()


def _entry():
    found = [e for e in registry.entries() if (e.challenge_id, e.version) == KEY]
    return found[0] if found else None


def _digest(entry):
    body = json.dumps(
        entry.summary(registry.HostFacts()), sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(body.encode()).hexdigest()


#: The committed rows that may carry a ``launch`` block, kept BY HAND (review-c 12724): a launched row is paid by
#: `build_weight_policy --from-registry`, so a name is added only with the owner's own line. None today.
LAUNCHED: frozenset = frozenset()


def test_only_hand_named_rows_carry_a_launch_block():
    """Deriving the other pins from the committed file means a new row needs no test edit; this is the one human stop:
    a committed ``launch`` key that is not named here fails (review-c 12684, 12724).
    """
    document = json.loads(
        Path(exam_registry.__file__).with_name("exam_registry.json").read_bytes()
    )
    launched = {k for k, row in document["exams"].items() if "launch" in row}
    assert launched <= LAUNCHED, sorted(launched - LAUNCHED)


def test_the_committed_rows_add_exactly_their_entries():
    # the entries the rows add are exactly the committed entry rows (read from the file, not the code under test), each
    # reserved until its exam is published; RB 2.0 (the first, published with its parts file) is one; every code
    # entry is unchanged
    rb20 = ("f08-ribbed-bracket", "2.0")
    document = json.loads(
        Path(exam_registry.__file__).with_name("exam_registry.json").read_bytes()
    )
    committed = {
        tuple(key.rsplit(" ", 1))
        for key, row in document["exams"].items()
        if "entry" in row and not standin_rows.absent(*key.rsplit(" ", 1))
    }
    assert rb20 in committed and set(exam_entry.rows()) == committed
    code = registry._code_entries()
    entries = registry.entries()
    assert [e for e in entries if e in code] == list(code)
    added = {(e.challenge_id, e.version): e for e in entries if e not in code}
    assert set(added) == committed
    # RB 2.0 left RESERVED when its parts file was published beside its pool row
    assert added[rb20].status == registry.IMPLEMENTED
    for key, entry in added.items():
        if published_exam.for_version(*key) is None:
            assert entry.status == registry.RESERVED, key


@pytest.mark.parametrize("key", sorted(LIVE))
def test_every_live_entry_is_mains(key):
    (entry,) = [e for e in registry.entries() if (e.challenge_id, e.version) == key]
    assert _digest(entry) == LIVE[key]


def test_an_open_row_is_reserved_until_its_constants_are_published(rows, monkeypatch):
    entry = _entry()
    assert (entry.title, entry.portfolio) == (ROW["title"], ROW["portfolio"])
    assert entry.status == registry.RESERVED
    with pytest.raises(registry.ChallengeNotImplemented):
        registry._find(*KEY)
    real = published_exam.registered_pool
    monkeypatch.setattr(
        published_exam,
        "registered_pool",
        lambda *key: {"kind": "any"} if key == KEY else real(*key),
    )
    assert _entry().status == registry.IMPLEMENTED
    assert registry._find(*KEY).version == KEY[1]
    listed = registry.catalog(registry.HostFacts())["challenges"]
    mine = [c for c in listed if (c["challenge_id"], c["version"]) == KEY]
    assert len(mine) == 1 and registry.is_offered(mine[0])


def test_a_retired_row_is_listed_and_never_selected_whatever_its_constants_say(
    rows, monkeypatch
):
    before = {(e.challenge_id, e.version): _digest(e) for e in registry._code_entries()}
    real = published_exam.registered_pool
    monkeypatch.setattr(
        published_exam,
        "registered_pool",
        lambda *key: {"kind": "any"} if key == KEY else real(*key),
    )
    rows["entry"]["status"] = "retired"
    assert _entry().status == registry.RETIRED
    for ask in (
        lambda: registry._find(*KEY),
        lambda: registry.resolve(*KEY, registry.CPU_RESEARCH),
        lambda: registry.describe(*KEY),
        lambda: registry.published_description(*KEY),
    ):
        with pytest.raises(registry.ChallengeRetired):
            ask()
    # dropping it moves nothing else
    after = {
        (e.challenge_id, e.version): _digest(e)
        for e in registry.entries()
        if (e.challenge_id, e.version) != KEY
    }
    assert after == before


def test_a_row_that_gives_no_entry_leaves_the_version_unknown(rows):
    for build in (
        None,
        exam_build.ExamBuildRefused("build_block_fields"),
        {"graph_spec": None},
    ):
        exam_entry._serving.cache_clear()
        exam_entry.REFUSED.clear()
        rows["build"] = build
        assert _entry() is None and KEY in exam_entry.REFUSED
        with pytest.raises(registry.UnknownChallenge):
            registry._find(*KEY)


def test_a_version_without_the_graph_route_has_no_entry(rows):
    """Its profile and description would be the graph route's, which it does not serve."""
    rows["build"] = {"graph_spec": None}
    assert _entry() is None
    assert exam_entry.REFUSED[KEY] == "entry_needs_the_graph_route"


def test_a_catalog_call_checks_the_build_rows_once(rows, monkeypatch):
    asked = []
    real = exam_build.block
    monkeypatch.setattr(
        exam_build, "block", lambda *key: asked.append(key) or real(*key)
    )
    for _ in range(3):
        assert _entry().title == ROW["title"]
    assert asked.count(KEY) == 1


def test_a_version_the_code_serves_keeps_its_own_entry(rows):
    rows["key"] = ("electric-motor-magnetics", "1.8")
    assert exam_entry.rows() == {}
    assert exam_entry.REFUSED[rows["key"]] == "entry_version_is_code_served"
    assert registry.entries() == registry._code_entries()


@pytest.mark.parametrize(
    "change",
    [
        {"title": ""},
        {"title": "x" * 121},
        {"title": "<b>bold</b>"},
        {"title": 1},
        {"portfolio": "other"},
        {"portfolio": ["launch"]},
        {"status": "live"},
        {"extra": 1},
    ],
)
def test_the_row_s_shape_is_closed(change):
    check = exam_registry.FIELDS["entry"]
    assert check(ROW)
    assert not check({**ROW, **change})
    assert not check({name: ROW[name] for name in ("title", "status")})


def test_the_description_holds_only_what_the_build_module_serves(rows, monkeypatch):
    served = {
        "interface_document": {"schema": "i"},
        "construction_kit": {"id": KEY[0], "version": KEY[1]},
        "construction_limits_document": {"schema": "l"},
        "load_public_train": {"case_ids": ("a", "b")},
    }
    module = SimpleNamespace(
        **{name: (lambda *key, value=value: value) for name, value in served.items()}
    )
    monkeypatch.setattr(exam_build, "module", lambda *key: module)
    monkeypatch.setattr(
        version_registry, "entry", lambda *key: SimpleNamespace(train="zz-train")
    )
    described = exam_entry.describe(*KEY)
    assert described["interface"] == {"schema": "i"}
    assert described["construction_kit"] == {"id": KEY[0], "version": KEY[1]}
    assert described["construction_limits"] == {"schema": "l"}
    assert described["public_material"] == {"train": {"name": "zz-train", "cases": 2}}
    assert json.loads(json.dumps(described)) == described
