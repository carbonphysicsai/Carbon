"""DASHBOARD-01 D4: the carbon-dashboard Worker reads the feed as feed.py does.

The Worker re-implements the feed reader in JavaScript so the public board
stays live without redeploys. These tests hold the two equal on every fixture
and every refusal case, in the bytes a validator door serves, and check the
Worker's fail-closed serving: never a FIXTURE build, never the fixture key,
a refused feed keeps the last built board.
"""

from __future__ import annotations

import copy
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from carbon.dashboard import board_v2, build, feed, fixtures

ROOT = Path(__file__).resolve().parents[2]
CHECK = ROOT / "tests" / "cpu" / "dashboard_worker_check.mjs"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed here")


def _public(key):
    return (
        key.public_key()
        .public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        .hex()
    )


def _node(spec, tmp_path):
    path = tmp_path / "spec.json"
    path.write_text(json.dumps(spec), encoding="utf-8")
    result = subprocess.run(
        [NODE, str(CHECK), str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(result.stdout)


def _python(text, trust):
    try:
        return {"board": json.loads(json.dumps(feed.project(json.loads(text), trust)))}
    except feed.FeedRefused as refused:
        return {"code": refused.code}


def _fixture():
    return fixtures.board_document("fixture-challenge-alpha", "gpu:FIXTURE-GPU", seed=1)


def _variants():
    """Unsigned fixture documents, each meant to be refused or accepted."""
    out = [("accepted", _fixture())]

    def edit(name, change):
        body = copy.deepcopy(_fixture())
        change(body)
        out.append((name, body))

    edit("live", lambda b: b.__setitem__("live", {"x": 1}))
    edit("values_live", lambda b: b["values"].__setitem__("live", {"p": 1}))
    edit(
        "unrounded",
        lambda b: b["submissions"][0]["sections"].__setitem__("accuracy", 0.41612),
    )
    edit(
        "unreleased",
        lambda b: b["submissions"][0].__setitem__("windows", ["sha256:" + "0" * 64]),
    )
    edit("labels", lambda b: b.__setitem__("labels", ["TESTNET", "FIXTURE"]))
    edit(
        "mixed",
        lambda b: (
            b.pop("device_class"),
            b["submissions"][0].__setitem__("device_class", "cpu"),
        ),
    )
    edit(
        "markup", lambda b: b["submissions"][0].__setitem__("submission_id", "<b>x</b>")
    )
    edit(
        "rank_float", lambda b: b["leaderboard"]["standing"][0].__setitem__("rank", 1.0)
    )
    edit("history_list", lambda b: b["leaderboard"].__setitem__("history", []))
    edit("standing_dict", lambda b: b["leaderboard"].__setitem__("standing", {}))
    edit("non_ascii", lambda b: b["challenge"].__setitem__("rule", "règle·ü"))
    edit(
        "extra",
        lambda b: (
            b.__setitem__("operator_note", "x"),
            b["submissions"][0].__setitem__("endpoint", "1.2.3.4"),
        ),
    )
    edit("bad_sense", lambda b: b["sections"]["accuracy"].__setitem__("sense", "up"))
    edit("showcase", lambda b: b.__setitem__("showcase", fixtures.unavailable_panel(b)))
    edit(
        "showcase_predicted",
        lambda b: b.__setitem__(
            "showcase",
            {
                **fixtures.unavailable_panel(b),
                "state": "PREDICTED",
                "predictions": {
                    "ev4:D-T5-S0.12:c1=0.5,c2=0.2:0": {
                        "time_to_cv_onset_s": 1800.0,
                        "reach_class": 1,
                        "plating_margin_v": 0.01,
                        "peak_temperature_c": 31.0,
                        "architecture": "x",
                    }
                },
            },
        ),
    )
    edit(
        "showcase_hidden_case",
        lambda b: b.__setitem__(
            "showcase",
            {
                **fixtures.unavailable_panel(b),
                "state": "PREDICTED",
                "predictions": {"hidden:1": {}},
            },
        ),
    )
    return out


@pytest.mark.parametrize("indent", [None, 1])
def test_worker_projection_matches_feed_py(tmp_path, indent):
    trust = fixtures.fixture_trust()
    items, expected = [], []
    for name, body in _variants():
        text = json.dumps(fixtures.sign(body), indent=indent)
        items.append({"text": text, "fixture": True, "keys": sorted(trust.keys)})
        expected.append((name, _python(text, trust)))
    tampered = fixtures.sign(_fixture())
    tampered["version"] = 99
    text = json.dumps(tampered)
    items.append({"text": text, "fixture": True, "keys": sorted(trust.keys)})
    expected.append(("tampered", _python(text, trust)))
    got = _node({"mode": "project", "items": items}, tmp_path)
    for (name, want), have in zip(expected, got, strict=True):
        assert have == want, name
    codes = {name: want.get("code") for name, want in expected}
    assert codes["accepted"] is None and codes["tampered"] == "signature_invalid"
    assert codes["rank_float"] == "leaderboard_invalid"


def _production(document, key):
    text = json.dumps(document).replace("fixture-miner-0", "5" + "G" * 44 + "A")
    body = json.loads(text)
    body["labels"] = [label for label in body["labels"] if label != "FIXTURE"]
    return fixtures.sign(body, key)


def test_worker_projection_matches_for_a_production_key(tmp_path):
    key = Ed25519PrivateKey.generate()
    trust = feed.Trust(keys=frozenset({_public(key)}))
    document = _production(_fixture(), key)
    text = json.dumps(document)
    (have,) = _node(
        {
            "mode": "project",
            "items": [{"text": text, "fixture": False, "keys": [_public(key)]}],
        },
        tmp_path,
    )
    assert have == _python(text, trust)
    assert "board" in have


def _site(tmp_path, documents, trust):
    out = tmp_path / "site"
    build.build(out, documents, trust)
    return str(out)


def _worker(tmp_path, site, env, feeds, requests):
    return _node(
        {
            "mode": "worker",
            "site": site,
            "env": env,
            "feeds": feeds,
            "requests": requests,
        },
        tmp_path,
    )


def test_worker_serves_live_boards_and_keeps_the_last_good_one(tmp_path):
    key = Ed25519PrivateKey.generate()
    trust = feed.Trust(keys=frozenset({_public(key)}))
    built = _production(_fixture(), key)
    site = _site(tmp_path, [built], trust)
    newer = _production({**_fixture(), "version": 9}, key)
    env = {
        "FEED_URLS": "https://validator.example/carbon/v1/feed/a",
        "FEED_KEYS": _public(key),
    }
    url = env["FEED_URLS"]
    index, page = _worker(
        tmp_path, site, env, {url: json.dumps(newer)}, ["/data/index.json", "/"]
    )
    assert index["status"] == 200
    live = json.loads(index["body"])
    assert live["fixture"] is False
    assert [b["version"] for b in live["boards"]] == [9]
    assert page["status"] == 200
    assert "frame-ancestors 'none'" in page["headers"]["content-security-policy"]
    # A refused (tampered) feed keeps the statically built board, marked REFUSED.
    bad = copy.deepcopy(newer)
    bad["version"] = 10
    (index,) = _worker(
        tmp_path, site, env, {url: json.dumps(bad)}, ["/data/index.json"]
    )
    (entry,) = json.loads(index["body"])["boards"]
    assert entry["state"] == "REFUSED" and entry["code"] == "signature_invalid"
    assert entry["version"] == built["version"]


def test_worker_never_serves_a_fixture_build(tmp_path):
    site = _site(tmp_path, fixtures.documents(), fixtures.fixture_trust())
    env = {"FEED_URLS": "https://validator.example/feed", "FEED_KEYS": "ab" * 32}
    for response in _worker(
        tmp_path, site, env, {}, ["/", "/data/index.json", "/showcase/index.json"]
    ):
        assert response["status"] == 503


@pytest.mark.parametrize(
    "env",
    [
        {
            "FEED_URLS": "https://validator.example/feed",
            "FEED_KEYS": feed.FIXTURE_PUBLIC_KEY,
        },
        {"FEED_URLS": "http://validator.example/feed", "FEED_KEYS": "ab" * 32},
        {"FEED_URLS": "", "FEED_KEYS": "ab" * 32},
    ],
)
def test_worker_refuses_unsafe_configuration(tmp_path, env):
    key = Ed25519PrivateKey.generate()
    trust = feed.Trust(keys=frozenset({_public(key)}))
    site = _site(tmp_path, [_production(_fixture(), key)], trust)
    (response,) = _worker(tmp_path, site, env, {}, ["/data/index.json"])
    assert response["status"] == 503


def test_wrangler_config_holds_no_account_or_secret():
    text = (ROOT / "carbon/dashboard/wrangler.dashboard.toml").read_text(
        encoding="utf-8"
    )
    assert "account_id" not in text
    assert "FEED_URLS" not in text.split("[vars]")[1]
    assert "FEED_KEYS" not in text.split("[vars]")[1]
    assert 'binding = "ASSETS"' in text and "run_worker_first = true" in text


# --- DASHBOARD-02 S1: board.v2 parity and serving ---------------------------


def _python_v2(text, trust, now, card):
    try:
        board = feed.project(json.loads(text), trust)
    except feed.FeedRefused as refused:
        return {"code": refused.code}
    return {"board": json.loads(json.dumps(board_v2.project(board, now, card)))}


def _cards(document):
    digest = document["challenge"]["rule_digest"]
    return [
        None,
        {"digest": "sha256:" + "c" * 64, "rule": {"digest": digest}},
        {"digest": "sha256:" + "c" * 64, "rule": {"digest": "sha256:" + "d" * 64}},
    ]


def test_worker_board_v2_matches_board_v2_py(tmp_path):
    trust = fixtures.fixture_trust()
    documents = [fixtures.sign(body) for _, body in _variants()]
    documents += fixtures.documents() + fixtures.phase_documents()
    body = _fixture()
    del body["leaderboard"]["incumbent"]["since_block"]
    body["generated_at"] = "2026-02-30T00:00:00Z"
    documents.append(fixtures.sign(body))
    documents.append(fixtures.sign({**_fixture(), "generated_at": None}))
    for change in (
        {"status": "SEALED_UNTIL_GRAIN"},
        {"displayed_score": None},
        {"displayed_score": 0.12345},
        {"rank": 1.0},
        {"hotkeys": ["fixture-miner-01", "fixture-miner-01"]},
        {"best_submission_id": "<b>"},
        {"best_submission_id": None, "displayed_at_block": None},
        {"displayed_at_block": 2.0},
    ):
        body = fixtures.ladder_document(
            "fixture-challenge-epsilon", "gpu:FIXTURE-GPU", seed=6, sealed=False
        )
        body["leaderboard"]["ladder"]["coldkeys"][0].update(change)
        documents.append(fixtures.sign(body))
    for grain in (None, 0, 2.25, True):
        body = fixtures.ladder_document(
            "fixture-challenge-epsilon", "gpu:FIXTURE-GPU", seed=6, sealed=False
        )
        body["leaderboard"]["ladder"]["grain_pct"] = grain
        documents.append(fixtures.sign(body))
    for status in ("SHOWN", "NO_IMPROVEMENT_BEYOND_GRAIN"):
        body = fixtures.ladder_document(
            "fixture-challenge-epsilon", "gpu:FIXTURE-GPU", seed=6, sealed=False
        )
        body["leaderboard"]["ladder"]["grain_pct"] = None
        for row in body["leaderboard"]["ladder"]["coldkeys"]:
            row["status"] = status
        documents.append(fixtures.sign(body))
    items, expected = [], []
    for document in documents:
        text = json.dumps(document)
        for now in (fixtures.FIXTURE_NOW, fixtures.FIXTURE_NOW + 7_201):
            for card in _cards(document):
                items.append(
                    {
                        "text": text,
                        "fixture": True,
                        "keys": sorted(trust.keys),
                        "now": now,
                        "card": card,
                    }
                )
                expected.append(_python_v2(text, trust, now, card))
    got = _node({"mode": "project_v2", "items": items}, tmp_path)
    assert len(got) == len(expected)
    for index, (have, want) in enumerate(zip(got, expected, strict=True)):
        assert have == want, index
    phases = {w["board"]["phase"] for w in expected if "board" in w}
    assert phases == {"LIVE", "PRE_FIRST_RELEASE", "STALE"}


def _chain_variants():
    """VALIDATOR-33 A feeds (#1143): accepted, older (each field absent),
    edge values, and malformed ones, unsigned (DASHBOARD-02 S1b)."""
    from test_dashboard_chain_fields import MALFORMED, _set

    def body(released_king=True):
        if released_king:
            return fixtures.chain_document(
                "fixture-challenge-eta", "gpu:FIXTURE-GPU", seed=8
            )
        return fixtures.chain_document(
            "fixture-challenge-theta", "cpu", seed=9, released_king=False
        )

    out = [body(), body(released_king=False)]
    for drop in ("as_of_block", "king", "handovers", "target_to_beat"):
        doc = body()
        del doc[drop]
        out.append(doc)
    edits = [
        (("king", "eligible"), False),
        (("king", "share_now"), 0),
        (("king", "share_now"), 1),
        (("king", "share_now"), 0.123457),
        (("king", "next_halving_utc_ms"), None),
        (("king", "crowned_utc_ms"), fixtures.FIXTURE_NOW * 1000 + 1),
        (("king", "uid"), None),
        (("handovers",), []),
        (("handovers", 1, "to_hotkey"), None),
        (("handovers", 1, "utc_ms"), None),
        (("target_to_beat", "score"), None),
        (("target_to_beat", "final_comparison"), None),
        (("target_to_beat", "final_comparison"), {"n_min": 3}),
        (("target_to_beat", "final_margin_rel"), 0.056993107446249414),
        (("target_to_beat", "gates"), None),
        (("release", "next_rotation_block"), None),
        (("release", "next_rotation_block"), 1),
        (("as_of_block", "timestamp_ms"), 1_791_421_200_999),
        (("as_of_block", "timestamp_ms"), 0),
    ]
    for path, value in edits + [(p, v) for p, v, _code in MALFORMED]:
        doc = body()
        _set(doc, path, value)
        out.append(doc)
    return out


def test_worker_matches_feed_py_and_board_v2_py_on_chain_fields(tmp_path):
    """DASHBOARD-02 S1b: the Worker reads #1143's fields as feed.py does, and
    projects them into board.v2 as board_v2.py does."""
    trust = fixtures.fixture_trust()
    items, expected, items_v2, expected_v2 = [], [], [], []
    for document in _chain_variants():
        text = json.dumps(fixtures.sign(document))
        items.append({"text": text, "fixture": True, "keys": sorted(trust.keys)})
        expected.append(_python(text, trust))
        for now in (fixtures.FIXTURE_NOW, fixtures.FIXTURE_NOW + 7_201):
            for card in _cards(document):
                items_v2.append({**items[-1], "now": now, "card": card})
                expected_v2.append(_python_v2(text, trust, now, card))
    got = _node({"mode": "project", "items": items}, tmp_path)
    for index, (have, want) in enumerate(zip(got, expected, strict=True)):
        assert have == want, index
    got = _node({"mode": "project_v2", "items": items_v2}, tmp_path)
    for index, (have, want) in enumerate(zip(got, expected_v2, strict=True)):
        assert have == want, index
    codes = {w.get("code") for w in expected}
    assert None in codes and "target_invalid" in codes and "king_invalid" in codes
    accepted = [w["board"] for w in expected_v2 if "board" in w]
    assert {b["phase"] for b in accepted} >= {"LIVE", "STALE"}
    assert any(b["king"]["share_now"] == 0.5 for b in accepted)


def test_worker_restamps_a_chain_board_as_board_v2_py(tmp_path):
    """A kept board from a #1143 feed keeps measuring its age from chain time."""
    key = Ed25519PrivateKey.generate()
    trust = feed.Trust(keys=frozenset({_public(key)}))
    chain = fixtures.chain_document("fixture-challenge-eta", "gpu:FIXTURE-GPU", seed=8)
    chain = json.loads(
        json.dumps(chain).replace("fixture-coldkey-0", "5" + "C" * 44 + "A")
    )
    built = _production(chain, key)
    site = _site(tmp_path, [built], trust)
    slug = feed.project(built, trust)["slug"]
    env = {
        "FEED_URLS": "https://validator.example/carbon/v1/feed/a",
        "FEED_KEYS": _public(key),
    }
    bad = copy.deepcopy(built)
    bad["version"] = 99
    (page,) = _worker(
        tmp_path,
        site,
        env,
        {env["FEED_URLS"]: json.dumps(bad)},
        [f"/data/v2/{slug}.json"],
    )
    board = json.loads(page["body"])
    assert board["feed_state"] == {"state": "REFUSED", "code": "signature_invalid"}
    assert board["freshness"]["basis"] == "as_of_block"
    assert board["as_of_block"]["number"] == chain["as_of_block"]["number"]


def test_worker_board_v2_matches_for_a_production_key(tmp_path):
    key = Ed25519PrivateKey.generate()
    trust = feed.Trust(keys=frozenset({_public(key)}))
    document = _production(_fixture(), key)
    text = json.dumps(document)
    now = fixtures.FIXTURE_NOW
    (have,) = _node(
        {
            "mode": "project_v2",
            "items": [
                {"text": text, "fixture": False, "keys": [_public(key)], "now": now}
            ],
        },
        tmp_path,
    )
    assert have == _python_v2(text, trust, now, None)
    assert have["board"]["fixture"] is False


def test_worker_serves_board_v2_and_keeps_the_last_good_one(tmp_path):
    key = Ed25519PrivateKey.generate()
    trust = feed.Trust(keys=frozenset({_public(key)}))
    built = _production(_fixture(), key)
    site = _site(tmp_path, [built], trust)
    slug = feed.project(built, trust)["slug"]
    env = {
        "FEED_URLS": "https://validator.example/carbon/v1/feed/a",
        "FEED_KEYS": _public(key),
    }
    url = env["FEED_URLS"]
    newer = _production({**_fixture(), "version": 9}, key)
    (page,) = _worker(
        tmp_path, site, env, {url: json.dumps(newer)}, [f"/data/v2/{slug}.json"]
    )
    assert page["status"] == 200
    board = json.loads(page["body"])
    assert board["schema"] == board_v2.SCHEMA and board["version"] == 9
    assert board["feed_state"] == {"state": "ACCEPTED", "code": None}
    assert board["rules"]["status"] == "UNAVAILABLE"
    bad = copy.deepcopy(newer)
    bad["version"] = 10
    (page,) = _worker(
        tmp_path, site, env, {url: json.dumps(bad)}, [f"/data/v2/{slug}.json"]
    )
    board = json.loads(page["body"])
    assert board["feed_state"] == {"state": "REFUSED", "code": "signature_invalid"}
    assert board["version"] == built["version"]
    (missing,) = _worker(
        tmp_path, site, env, {url: json.dumps(newer)}, ["/data/v2/nobody.json"]
    )
    assert missing["status"] == 404


def test_worker_never_serves_a_fixture_v2_board(tmp_path):
    documents = fixtures.documents() + fixtures.phase_documents()
    site = _site(tmp_path, documents, fixtures.fixture_trust())
    slugs = [feed.project(d, fixtures.fixture_trust())["slug"] for d in documents]
    env = {"FEED_URLS": "https://validator.example/feed", "FEED_KEYS": "ab" * 32}
    requests = [f"/data/v2/{slug}.json" for slug in slugs]
    for response in _worker(tmp_path, site, env, {}, requests):
        assert response["status"] == 503


# --- LP-03: count-only status transport -----------------------------------


def _status_row():
    return {
        "hotkey": "fixture-miner-0",
        "received": 12,
        "scored": 4,
        "refused": {
            "malformed_submission": 2,
            "fixture_unknown_code_canary": 3,
            "unclassified_refusal": 1,
            "__proto__": 2,
            "constructor": 3,
            "toString": 4,
        },
        "name": "fixture_private_name_canary",
        "score": 918273.125,
        "case_id": "fixture_case_payload_canary",
        "window": "fixture_window_payload_canary",
    }


def _status_variants():
    """Unsigned synthetic status cases and their independently expected code."""
    out = [("absent", _fixture(), None)]

    def add(name, raw, code=None, body=None):
        out.append((name, {**(body or _fixture()), "miner_status": raw}, code))

    add("null", None)
    add("empty", [])
    add("counts", [_status_row()])
    add("before_release", [_status_row()], body=fixtures.post_cutover_document())
    add("sorted", [{**_status_row(), "hotkey": "fixture-miner-99"}, _status_row()])
    add(
        "closed_codes",
        [{**_status_row(), "refused": dict.fromkeys(sorted(feed.STATUS_REFUSALS), 1)}],
    )
    add(
        "maximum",
        [
            {
                **_status_row(),
                "received": feed.MAX_STATUS_COUNT,
                "scored": 0,
                "refused": {"other": feed.MAX_STATUS_COUNT},
            }
        ],
    )
    for name, raw in (
        ("mapping", {}),
        ("text", "counts"),
        ("null_row", [None]),
        ("empty_row", [{}]),
        ("duplicate_hotkey", [_status_row(), _status_row()]),
        ("refused_list", [{**_status_row(), "refused": []}]),
        ("refused_null", [{**_status_row(), "refused": None}]),
        (
            "folded_overflow",
            [
                {
                    **_status_row(),
                    "refused": {"other": feed.MAX_STATUS_COUNT, "__proto__": 1},
                }
            ],
        ),
        (
            "total_overflow",
            [
                {
                    **_status_row(),
                    "refused": {
                        "malformed_submission": feed.MAX_STATUS_COUNT,
                        "other": 1,
                    },
                }
            ],
        ),
    ):
        add(name, raw, "miner_status_invalid")
    for field in ("received", "scored", "refused"):
        for value in (
            None,
            True,
            -1,
            1.0,
            0.5,
            1e20,
            "2",
            {},
            feed.MAX_STATUS_COUNT + 1,
        ):
            row = _status_row()
            row[field] = (
                {"malformed_submission": value} if field == "refused" else value
            )
            add(f"{field}={value!r}", [row], "miner_status_invalid")
        row = _status_row()
        del row[field]
        add(f"missing_{field}", [row], "miner_status_invalid")
    add("bad_hotkey", [{**_status_row(), "hotkey": "<private>"}], "hotkey_invalid")
    return out


@pytest.mark.parametrize("indent", [None, 1])
def test_worker_miner_status_matches_python_for_both_boards(tmp_path, indent):
    trust = fixtures.fixture_trust()
    items, expected, items_v2, expected_v2 = [], [], [], []
    for name, body, code in _status_variants():
        text = json.dumps(fixtures.sign(body), indent=indent)
        want = _python(text, trust)
        assert want.get("code") == code, name
        item = {"text": text, "fixture": True, "keys": sorted(trust.keys)}
        items.append(item)
        expected.append((name, want))
        for card in _cards(body):
            items_v2.append({**item, "now": fixtures.FIXTURE_NOW, "card": card})
            expected_v2.append(
                (name, _python_v2(text, trust, fixtures.FIXTURE_NOW, card))
            )
    for mode, cases, wants in (
        ("project", items, expected),
        ("project_v2", items_v2, expected_v2),
    ):
        got = _node({"mode": mode, "items": cases}, tmp_path)
        assert len(got) == len(wants)
        for have, (name, want) in zip(got, wants, strict=True):
            assert have == want, (mode, name)
            if "board" not in have:
                continue
            board = have["board"]
            if name in ("absent", "null"):
                assert "miner_status" not in board
                continue
            status = board["miner_status"]
            if name == "empty":
                assert status == []
            elif name in ("counts", "before_release"):
                assert status == [
                    {
                        "hotkey": "fixture-miner-0",
                        "received": 12,
                        "scored": 4,
                        "refused": {"malformed_submission": 2, "other": 13},
                    }
                ]
            dumped = json.dumps(status)
            for canary in (
                "canary",
                '"score"',
                "918273",
                "case_id",
                '"window"',
                "unclassified_refusal",
                "__proto__",
                "constructor",
                "toString",
            ):
                assert canary not in dumped, (mode, name, canary)


def test_worker_status_v2_copies_only_allowed_fields(tmp_path):
    trust = fixtures.fixture_trust()
    text = json.dumps(fixtures.sign({**_fixture(), "miner_status": [_status_row()]}))
    (have,) = _node(
        {
            "mode": "project_v2",
            "items": [
                {
                    "text": text,
                    "fixture": True,
                    "keys": sorted(trust.keys),
                    "now": fixtures.FIXTURE_NOW,
                    "checkStatusCopy": True,
                }
            ],
        },
        tmp_path,
    )
    assert have == _python_v2(text, trust, fixtures.FIXTURE_NOW, None)
    assert have["board"]["miner_status"][0]["received"] == 12
    assert have["board"]["miner_status"][0]["refused"]["other"] == 13


def test_worker_serves_status_counts_and_keeps_them_when_newer_feed_is_refused(
    tmp_path,
):
    key = Ed25519PrivateKey.generate()
    trust = feed.Trust(keys=frozenset({_public(key)}))
    built = _production({**_fixture(), "miner_status": [_status_row()]}, key)
    site = _site(tmp_path, [built], trust)
    slug = feed.project(built, trust)["slug"]
    env = {"FEED_URLS": "https://validator.example/feed", "FEED_KEYS": _public(key)}
    newer = _production(
        {
            **_fixture(),
            "version": 9,
            "miner_status": [{**_status_row(), "received": 20}],
        },
        key,
    )
    malformed = _production(
        {
            **_fixture(),
            "version": 10,
            "miner_status": [{**_status_row(), "received": True}],
        },
        key,
    )
    tampered = copy.deepcopy(newer)
    tampered["miner_status"][0]["received"] = 99
    paths = [f"/data/boards/{slug}.json", f"/data/v2/{slug}.json"]
    for document, kept, code in (
        (newer, newer, None),
        (malformed, built, "miner_status_invalid"),
        (tampered, built, "signature_invalid"),
    ):
        expected = feed.project(kept, trust)
        pages = _worker(
            tmp_path, site, env, {env["FEED_URLS"]: json.dumps(document)}, paths
        )
        for page in pages:
            assert page["status"] == 200
            board = json.loads(page["body"])
            assert board["version"] == kept["version"]
            assert board["miner_status"] == expected["miner_status"]
            assert board["feed_state"] == {
                "state": "REFUSED" if code else "ACCEPTED",
                "code": code,
            }
            assert set(board["miner_status"][0]) == {
                "hotkey",
                "received",
                "scored",
                "refused",
            }


# --- SN116 v3 catch-up: fees.mjs, miner_bonus.mjs, loyalty.json & web/ ------

FEES_CHECK = ROOT / "tests" / "cpu" / "dashboard_fees_check.mjs"
SN116_CHALLENGES_V3 = {
    "ai-chip-cooling": "1.1",
    "ai-coldplate-nextstate-twin": "1.1",
    "coupled-actuator-nextstate-twin": "1.1",
    "f08-ribbed-bracket": "2.2",
    "electric-motor-magnetics": "1.12",
    "cowos-pinfin-jet-coldplate": "1.0",
    "package-warpage-tim-mechanics": "1.0",
    "strainwave-flexspline-mechanics": "1.0",
    "cycloidal-gear-tooth-elastohydrodynamic-contact": "1.0",
    "bolted-flange-contact-fretting-mechanics": "1.0",
    "high-speed-centrifugal-refrigerant-impeller": "1.0",
}
SN116_V3_DOORS = [
    ("coldplate-1-1.carbonphysics.ai", "ai-coldplate-nextstate-twin", "1.1"),
    ("actuator-1-1.carbonphysics.ai", "coupled-actuator-nextstate-twin", "1.1"),
    ("rb-2-2.carbonphysics.ai", "f08-ribbed-bracket", "2.2"),
    ("motor-1-12.carbonphysics.ai", "electric-motor-magnetics", "1.12"),
    ("cowos-1-0.carbonphysics.ai", "cowos-pinfin-jet-coldplate", "1.0"),
    ("warpage-1-0.carbonphysics.ai", "package-warpage-tim-mechanics", "1.0"),
    ("flexspline-1-0.carbonphysics.ai", "strainwave-flexspline-mechanics", "1.0"),
    (
        "cycloidal-1-0.carbonphysics.ai",
        "cycloidal-gear-tooth-elastohydrodynamic-contact",
        "1.0",
    ),
    ("flange-1-0.carbonphysics.ai", "bolted-flange-contact-fretting-mechanics", "1.0"),
    (
        "impeller-1-0.carbonphysics.ai",
        "high-speed-centrifugal-refrigerant-impeller",
        "1.0",
    ),
]
_B58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def _fees_node(spec, tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / "fees_spec.json"
    path.write_text(json.dumps(spec), encoding="utf-8")
    result = subprocess.run(
        [NODE, str(FEES_CHECK), str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(result.stdout)


def _ss58_decode(address: str) -> bytes:
    n = 0
    for ch in address:
        n = n * 58 + _B58_ALPHABET.index(ch)
    raw = n.to_bytes(35, "big")
    return raw[1:33]


def _scale_compact(value: int) -> bytes:
    if value < 64:
        return bytes([value << 2])
    if value < 16384:
        return ((value << 2) | 1).to_bytes(2, "little")
    if value < 2**30:
        return ((value << 2) | 2).to_bytes(4, "little")
    byte_len = max(4, (value.bit_length() + 7) // 8)
    return bytes([((byte_len - 4) << 2) | 3]) + value.to_bytes(byte_len, "little")


def _encode_dynamic_info(tempo=360, alpha_out_emission=1_000_000_000) -> str:
    buf = bytearray([1])
    buf += _scale_compact(116)
    buf += b"\x00" * 64
    buf += _scale_compact(0)  # name
    buf += _scale_compact(0)  # sym
    for val in (
        tempo,
        9_685_000,
        100,
        alpha_out_emission,
        1,
        1,
        1,
        alpha_out_emission,
        0,
        0,
        0,
        0,
    ):
        buf += _scale_compact(val)
    return "0x" + buf.hex()


def _encode_neurons_lite(neurons: list[dict]) -> str:
    buf = bytearray(_scale_compact(len(neurons)))
    for n in neurons:
        buf += n["hk"]
        buf += n["ck"]
        buf += _scale_compact(n["uid"])
        buf += _scale_compact(116)
        buf += b"\x01"
        buf += b"\x00" * 65
        buf += _scale_compact(1)
        buf += n["ck"]
        buf += _scale_compact(n["stake_rao"])
        for field in (
            0,
            n["emission_rao"],
            n["incentive"],
            0,
            0,
            0,
            0,
            0,
        ):
            buf += _scale_compact(field)
        buf += b"\x00"
        buf += _scale_compact(0)
    return "0x" + buf.hex()


def _sample_chain_state(last_block=9_685_334, *, include_all=True):
    challenges = {}
    for idx, (cid, ver) in enumerate(SN116_CHALLENGES_V3.items()):
        if not include_all and cid == "ai-coldplate-nextstate-twin":
            continue
        burns = 10 + idx
        exam_burns = 8 + idx
        challenges[cid] = {
            "challenge_version": ver,
            "latest_burn_block": last_block - idx,
            "all_time": {
                "paid_burns": burns,
                "tao_burned_rao": burns * 25_000_000,
                "alpha_burned_rao": burns * 1_500_000_000,
                "miner_fps": [f"{idx:02x}" + "a" * 10],
            },
            "exam": {
                "paid_burns": exam_burns,
                "tao_burned_rao": exam_burns * 25_000_000,
                "alpha_burned_rao": exam_burns * 1_400_000_000,
                "miner_fps": [f"{idx:02x}" + "b" * 10],
            },
        }
    return {
        "last_block": last_block,
        "as_of": "2026-12-09T14:55:00Z",
        "checked_ms": 9_999_999_999_999,
        "challenges": challenges,
    }


def test_fees_burn_ledger_uses_v2_state_key_and_five_challenges(tmp_path):
    # Legacy v1 3-key state must be ignored; fresh storage must initialize sn116_chain_state_v2
    # with all 5 SN116 challenge keys and last_block >= 9685334.
    legacy_v1 = {
        "last_block": 9_685_400,
        "as_of": "2026-12-09T14:00:00Z",
        "challenges": {
            k: _sample_chain_state()["challenges"][k]
            for k in (
                "ai-chip-cooling",
                "f08-ribbed-bracket",
                "electric-motor-magnetics",
            )
        },
    }
    fresh = _fees_node(
        {"mode": "ledger", "storage": {"sn116_chain_state_v1": legacy_v1}},
        tmp_path / "fresh",
    )
    assert "sn116_chain_state_v2" in fresh["keysRead"]
    assert "sn116_chain_state_v2" in fresh["keysWritten"]
    assert set(fresh["state"]["challenges"]) == set(SN116_CHALLENGES_V3)
    assert fresh["state"]["last_block"] >= 9_685_334
    for cid, ver in SN116_CHALLENGES_V3.items():
        assert fresh["state"]["challenges"][cid]["challenge_version"] == ver

    # An incomplete v2 state (missing one of the 5 challenge keys) or stale last_block (< seed)
    # must fail isValidChainState and reset to the 5-challenge seed.
    incomplete_v2 = _sample_chain_state(last_block=9_999_999, include_all=False)
    stale_v2 = _sample_chain_state(last_block=9_682_436, include_all=True)
    for label, bad_state in (("incomplete", incomplete_v2), ("stale", stale_v2)):
        got = _fees_node(
            {"mode": "ledger", "storage": {"sn116_chain_state_v2": bad_state}},
            tmp_path / label,
        )
        assert set(got["state"]["challenges"]) == set(SN116_CHALLENGES_V3), label
        assert got["state"]["last_block"] >= 9_685_334, label


def test_fees_v3_doors_fall_back_on_404_and_include_retired_cooling(tmp_path):
    import datetime

    from carbon.challenge_validator import launch_board as lb

    signer = lb.LaunchBoardKey(b"\x11" * 32)
    key = signer.public_key
    trust = feed.Trust(keys=frozenset({key}))
    king_hk = "5" + "H" * 45 + "AA"
    when = datetime.datetime.fromtimestamp(1_800_000_000, datetime.UTC)

    docs = []
    feed_map = {}
    missing_urls = []
    for host, cid, ver in SN116_V3_DOORS:
        doc = lb.build(
            king_document={
                "schema": "carbon.koth.public.v1",
                "challenge_id": cid,
                "challenge_version": ver,
                "exam_version_label": f"{cid}-exam-1",
                "king": {"hotkey": king_hk, "total": 0.65, "since_epoch": 10},
                "margin": 0.02,
                "to_beat": 0.67,
                "baseline_total": None,
            },
            rows=[],
            network="mainnet",
            key=signer,
            version=1,
            now=when,
        )
        docs.append(doc)
        furl = f"https://{host}/carbon/v1/feed/{cid}"
        feed_map[furl] = json.dumps(doc)
        missing_urls.append(f"https://{host}/carbon/v1/fees/{cid}")

    # Direct doorFeesWithFallback check: all 4 v3 doors match isLiveSn116Door, while unknown hosts do not.
    chain_state = _sample_chain_state(last_block=9_686_000)
    items = [
        {"name": cid, "feedUrl": f"https://{host}/carbon/v1/feed/{cid}"}
        for host, cid, _ver in SN116_V3_DOORS
    ] + [
        {
            "name": "unknown_host",
            "feedUrl": "https://unknown-door.example/carbon/v1/feed/electric-motor-magnetics",
        },
        {
            "name": "unknown_cid",
            "feedUrl": "https://motor-1-11.carbonphysics.ai/carbon/v1/feed/not-sn116",
        },
    ]
    door_res = _fees_node(
        {"mode": "door_fallback", "items": items, "burnLedgerState": chain_state},
        tmp_path / "door_fallback",
    )
    for _host, cid, ver in SN116_V3_DOORS:
        assert door_res[cid]["state"] == "ACCEPTED", cid
        assert door_res[cid]["fees"]["challenge_version"] == ver, cid
    assert door_res["unknown_host"]["state"] == "NOT_SERVED"
    assert door_res["unknown_cid"]["state"] == "NOT_SERVED"

    # Full Worker HTTP /data/fees.json & /data/fees/<slug>.json check:
    # 404 on /carbon/v1/fees/<cid> across all 4 v3 doors falls back to DO state and merges retired ai-chip-cooling.
    site = _site(tmp_path, docs, trust)
    env = {
        "FEED_URLS": ",".join(
            f"https://{h}/carbon/v1/feed/{c}" for h, c, _ in SN116_V3_DOORS
        ),
        "FEED_KEYS": key,
        "CACHE_SECONDS": "60",
    }
    responses = {
        "https://api.coingecko.com/api/v3/simple/price?ids=bittensor&vs_currencies=usd": {
            "status": 200,
            "body": json.dumps({"bittensor": {"usd": 200.0}}),
        }
    }
    slug_cp = "ai-coldplate-nextstate-twin-1.1--no-class"
    fees_resp, cp_resp = _node(
        {
            "mode": "worker",
            "site": site,
            "env": env,
            "feeds": feed_map,
            "missing": missing_urls,
            "responses": responses,
            "burnLedgerState": chain_state,
            "requests": ["/data/fees.json", f"/data/fees/{slug_cp}.json"],
        },
        tmp_path,
    )
    assert fees_resp["status"] == 200
    payload = json.loads(fees_resp["body"])
    assert payload["subnet"] is not None
    assert payload["subnet"]["boards_counted"] == 11
    assert "ai-chip-cooling-1.1--no-class" in payload["boards"]
    assert payload["boards"]["ai-chip-cooling-1.1--no-class"]["state"] == "ACCEPTED"
    for _host, cid, ver in SN116_V3_DOORS:
        slug = f"{cid}-{ver}--no-class"
        assert payload["boards"][slug]["state"] == "ACCEPTED", slug
    expected_all_burns = sum(
        chain_state["challenges"][c]["all_time"]["paid_burns"]
        for c in SN116_CHALLENGES_V3
    )
    expected_exam_burns = sum(
        chain_state["challenges"][c]["exam"]["paid_burns"] for c in SN116_CHALLENGES_V3
    )
    assert payload["subnet"]["all_time"]["paid_burns"] == expected_all_burns
    assert payload["subnet"]["exam"]["paid_burns"] == expected_exam_burns
    assert cp_resp["status"] == 200
    assert (
        json.loads(cp_resp["body"])["panel"]["fees"]["challenge_id"]
        == "ai-coldplate-nextstate-twin"
    )


def _encode_stake_availability(entries: list[tuple[bytes, int]]) -> str:
    """Encode StakeInfoRuntimeApi_get_stake_availability_for_coldkeys response for netuid 116."""
    buf = bytearray(_scale_compact(len(entries)))
    for ck_pub, sn116_rao in entries:
        buf += ck_pub
        buf += _scale_compact(1)
        buf += (116).to_bytes(2, "little")
        buf += _scale_compact(sn116_rao)
        buf += _scale_compact(0)
        buf += _scale_compact(sn116_rao)
    return "0x" + buf.hex()


def test_miner_bonus_live_sale_forfeiture_and_monotonic_watermarks(tmp_path):
    """Live StakeInfoRuntimeApi must immediately mark miners who sold all SN116 alpha as 100%
    forfeited (stopping holdDays/epochsCompleted), keep miners who delegated to external validators
    at 0% sold, and persist monotonic watermarks in Sn116BurnLedger so rebuying never un-forfeits.
    """
    seller_ck = "5GNT77U8rC81CAzJu6r2FzkwYHiBFEAtiBnVdSE6WAejoGCd"
    seller_hk = "5HKf8RVX7tzCZGf4vmpSFpmetFNxaRcdd3R36rN6UjQ3CLjx"
    holder_ck = "5CoVPNN6BdrWc8N42hxzTuQB4BNsrdtvKBg1NuayvCwhWnSJ"
    holder_hk = "5Gy39NAbAYnqhLs5bD4oPwMBVZmqY87KVUGn9tKf2HiUrFie"

    keeper_doc = {
        "schema": "carbon.loyalty.snapshot.v1",
        "policy": "mainnet-winner-v11",
        "holdMode": "lot_vest_v1",
        "asOfEpoch": 26903,
        "proveLockEpochs": 600,
        "dripEpochs": 1200,
        "minerBonus": {
            "forfeitedTotalAlpha": 246.63,
            "miners": [
                {
                    "id": "uid-354",
                    "uid": 354,
                    "hotkey": seller_hk,
                    "coldkey": seller_ck,
                    "challenge": "Motor Magnetics",
                    "isCrown": False,
                    "crownEarnedAlpha": 2746.41,
                    "liveStakeAlpha": 2279.03,
                    "soldPct": 17.96,
                    "epochsCompleted": 244,
                    "holdDays": 12,
                    "cleanHoldStartEpoch": 26659,
                    "incentivePct": 0,
                    "emissionPerEpochAlpha": 0,
                    "source": "hold_bonus_ledger_v11",
                },
                {
                    "id": "uid-408",
                    "uid": 408,
                    "hotkey": holder_hk,
                    "coldkey": holder_ck,
                    "challenge": "Chip Cooling",
                    "isCrown": False,
                    "crownEarnedAlpha": 1000.0,
                    "liveStakeAlpha": 1000.0,
                    "soldPct": 0.0,
                    "epochsCompleted": 80,
                    "holdDays": 4,
                    "cleanHoldStartEpoch": 26823,
                    "incentivePct": 0,
                    "emissionPerEpochAlpha": 0,
                    "source": "hold_bonus_ledger_v11",
                },
            ],
        },
    }

    rpc_url = "https://rpc.example/finney"
    neurons_hex = _encode_neurons_lite([])

    def _rpc_for(block_num: int, seller_rao: int, holder_rao: int):
        return {
            rpc_url: {
                "batch": [
                    {"jsonrpc": "2.0", "id": 1, "result": hex(block_num)},
                    {"jsonrpc": "2.0", "id": 2, "result": "0x0"},
                    {"jsonrpc": "2.0", "id": 3, "result": "0x0"},
                    {"jsonrpc": "2.0", "id": 4, "result": "0x0"},
                ],
                "SubnetInfoRuntimeApi_get_dynamic_info": {
                    "jsonrpc": "2.0",
                    "id": 10,
                    "result": _encode_dynamic_info(),
                },
                "NeuronInfoRuntimeApi_get_neurons_lite": {
                    "jsonrpc": "2.0",
                    "id": 11,
                    "result": neurons_hex,
                },
                "StakeInfoRuntimeApi_get_stake_availability_for_coldkeys": {
                    "jsonrpc": "2.0",
                    "id": 200,
                    "result": _encode_stake_availability(
                        [
                            (_ss58_decode(seller_ck), seller_rao),
                            (_ss58_decode(holder_ck), holder_rao),
                        ]
                    ),
                },
            }
        }

    out = _fees_node(
        {
            "mode": "miner_bonus_phases",
            "env": {"FINNEY_RPC_URL": rpc_url},
            "keeperDoc": keeper_doc,
            "phases": [
                {"rpcResponses": _rpc_for(9_709_560, 0, 1_050_000_000_000)},
                {
                    "rpcResponses": _rpc_for(
                        9_710_280, 3_500_000_000_000, 1_050_000_000_000
                    )
                },
            ],
        },
        tmp_path / "mb_phases",
    )
    p1, p2 = out["results"]
    by1 = {m["coldkey"]: m for m in p1["minerBonus"]["miners"]}
    by2 = {m["coldkey"]: m for m in p2["minerBonus"]["miners"]}

    assert by1[seller_ck]["liveStakeAlpha"] == 0.0
    assert by1[seller_ck]["soldPct"] == 100.0
    assert by1[seller_ck]["epochsCompleted"] == 0
    assert by1[seller_ck]["holdDays"] == 0
    assert by1[holder_ck]["liveStakeAlpha"] == 1050.0
    assert by1[holder_ck]["soldPct"] == 0.0
    assert by1[holder_ck]["epochsCompleted"] == (9_709_560 // 360) - 26823
    assert p1["minerBonus"]["minersAtFullRate"] == 1
    assert p1["minerBonus"]["forfeitedTotalAlpha"] >= 1373.0

    assert by2[seller_ck]["liveStakeAlpha"] == 3500.0
    assert by2[seller_ck]["soldPct"] == 100.0
    assert by2[seller_ck]["epochsCompleted"] == 0
    assert (
        out["storageAfter"]["sn116_miner_bonus_watermarks_v1"]["miners"][seller_ck][
            "maxSoldPct"
        ]
        == 100
    )


def test_miner_bonus_serves_v11_loyalty_and_merges_live_metagraph(tmp_path):
    key = Ed25519PrivateKey.generate()
    trust = feed.Trust(keys=frozenset({_public(key)}))
    site = _site(tmp_path, [_production(_fixture(), key)], trust)

    # Construct 24 distinct earned coldkeys (6 active + 18 forfeited) matching loyalty.json contract
    active_ck = "5GNT77U8rC81CAzJu6r2FzkwYHiBFEAtiBnVdSE6WAejoGCd"
    active_hk = "5HKf8RVX7tzCZGf4vmpSFpmetFNxaRcdd3R36rN6UjQ3CLjx"
    new_crown_ck = "5GrwvaEF5zXb26Fz9rcQpDWS57CtERHpNehXCPcNoHGKutQY"
    new_crown_hk = "5FHneW46xGXgs5mUiveU4sbTyGBzmstUspZC92UhjJM694ty"

    def make_ss58(tag_byte: int) -> str:
        import hashlib

        pub = bytes([tag_byte]) + b"\x22" * 31
        payload = bytes([42]) + pub
        chk = hashlib.blake2b(b"SS58PRE" + payload, digest_size=64).digest()[:2]
        n = int.from_bytes(payload + chk, "big")
        out = []
        while n:
            n, r = divmod(n, 58)
            out.append(_B58_ALPHABET[r])
        return "".join(reversed(out))

    miners = [
        {
            "id": "ck-active-0",
            "uid": 354,
            "hotkey": active_hk,
            "coldkey": active_ck,
            "challenge": "Motor",
            "isCrown": True,
            "crownEarnedAlpha": 6288.82,
            "liveStakeAlpha": 2279.03,
            "soldPct": 63.76,
            "epochsCompleted": 244,
            "holdDays": 12,
            "cleanHoldStartEpoch": 26659,
            "incentivePct": 25.0,
            "emissionPerEpochAlpha": 0.5,
            "source": "hold_bonus_ledger_v11",
        }
    ]
    for i in range(1, 6):
        miners.append(
            {
                "id": f"ck-active-{i}",
                "uid": 100 + i,
                "hotkey": make_ss58(10 + i),
                "coldkey": make_ss58(50 + i),
                "challenge": "Ribbed Bracket",
                "isCrown": i < 2,
                "crownEarnedAlpha": 500.0,
                "liveStakeAlpha": 510.0,
                "soldPct": 0.0,
                "epochsCompleted": 100,
                "holdDays": 5,
                "cleanHoldStartEpoch": 26800,
                "incentivePct": 10.0,
                "emissionPerEpochAlpha": 0.2,
                "source": "hold_bonus_ledger_v11",
            }
        )
    for i in range(18):
        miners.append(
            {
                "id": f"ck-forfeit-{i}",
                "uid": None,
                "hotkey": None,
                "coldkey": make_ss58(100 + i),
                "challenge": "Cooling",
                "isCrown": False,
                "crownEarnedAlpha": 200.0,
                "liveStakeAlpha": 0.0,
                "soldPct": 100.0,
                "epochsCompleted": 0,
                "holdDays": 0,
                "cleanHoldStartEpoch": 26660,
                "incentivePct": 0.0,
                "emissionPerEpochAlpha": 0.0,
                "source": "hold_bonus_ledger_v11",
            }
        )
    loyalty_doc = {
        "schema": "carbon.loyalty.snapshot.v1",
        "policy": "mainnet-winner-v11",
        "holdMode": "lot_vest_v1",
        "asOfEpoch": 26903,
        "proveLockEpochs": 600,
        "dripEpochs": 1200,
        "minerBonus": {
            "forfeitedTotalAlpha": 10073.76,
            "miners": miners,
        },
    }
    (Path(site) / "data" / "loyalty.json").write_text(
        json.dumps(loyalty_doc), encoding="utf-8"
    )

    # Stub Finney RPC with updated stake for active_ck (3000.0 alpha) + a newly crowned v3 miner (uid 42)
    neurons_hex = _encode_neurons_lite(
        [
            {
                "hk": _ss58_decode(active_hk),
                "ck": _ss58_decode(active_ck),
                "uid": 354,
                "stake_rao": 3_000_000_000_000,
                "emission_rao": 750_000_000,
                "incentive": 16384,
            },
            {
                "hk": _ss58_decode(new_crown_hk),
                "ck": _ss58_decode(new_crown_ck),
                "uid": 42,
                "stake_rao": 1_250_000_000_000,
                "emission_rao": 600_000_000,
                "incentive": 16384,
            },
        ]
    )
    rpc_url = "https://rpc.example/finney"
    rpc_mock = {
        "batch": [
            {"jsonrpc": "2.0", "id": 1, "result": hex(9_685_440)},
            {"jsonrpc": "2.0", "id": 2, "result": hex(1_000_000_000_000)},
            {"jsonrpc": "2.0", "id": 3, "result": "0x0"},
            {"jsonrpc": "2.0", "id": 4, "result": "0x0"},
        ],
        "SubnetInfoRuntimeApi_get_dynamic_info": {
            "jsonrpc": "2.0",
            "id": 10,
            "result": _encode_dynamic_info(),
        },
        "NeuronInfoRuntimeApi_get_neurons_lite": {
            "jsonrpc": "2.0",
            "id": 11,
            "result": neurons_hex,
        },
    }
    env = {
        "FEED_URLS": "https://validator.example/carbon/v1/feed/a",
        "FEED_KEYS": _public(key),
        "FINNEY_RPC_URL": rpc_url,
    }
    loyalty_resp, bonus_resp = _node(
        {
            "mode": "worker",
            "site": site,
            "env": env,
            "feeds": {},
            "rpcResponses": {rpc_url: rpc_mock},
            "requests": ["/data/loyalty.json", "/api/miner-bonus.json"],
        },
        tmp_path,
    )
    assert loyalty_resp["status"] == 200
    assert bonus_resp["status"] == 200
    bonus = json.loads(bonus_resp["body"])
    assert bonus["policy"] == "mainnet-winner-v11"
    assert bonus["minerBonus"]["forfeitedTotalAlpha"] > 0
    returned = bonus["minerBonus"]["miners"]
    by_ck = {m["coldkey"]: m for m in returned}
    # All 24 keeperDoc coldkeys are present, plus the live metagraph newly-crowned v3 coldkey
    for m in miners:
        assert m["coldkey"] in by_ck
    assert new_crown_ck in by_ck
    # Live metagraph stake/emission refreshed on active_ck
    assert by_ck[active_ck]["liveStakeAlpha"] == 3000.0
    assert by_ck[active_ck]["emissionPerEpochAlpha"] == 0.75


def test_build_copies_loyalty_without_json_in_web_and_web_has_v3_views(tmp_path):
    # SPEC §3.3 & §3.4: loyalty.json must NOT live inside web/ (test_the_web_app_is_plain_files);
    # when carbon/dashboard/loyalty.json exists, build.build copies it to $site/data/loyalty.json.
    web_dir = ROOT / "carbon" / "dashboard" / "web"
    assert not list(web_dir.rglob("*.json"))
    loyalty_src = ROOT / "carbon" / "dashboard" / "loyalty.json"
    if loyalty_src.is_file():
        site = tmp_path / "site"
        build.build(site, fixtures.documents(), fixtures.fixture_trust())
        assert (site / "data" / "loyalty.json").is_file()
        loaded = json.loads(
            (site / "data" / "loyalty.json").read_text(encoding="utf-8")
        )
        assert loaded.get("policy") == "mainnet-winner-v11"

    js = (web_dir / "dashboard.js").read_text(encoding="utf-8")
    for sym in ("minerBonusPage", "submissionsTile", "feesTile"):
        assert sym in js, sym
    assert "ai-coldplate-nextstate-twin" in js

    names = {
        "coupled-actuator-nextstate-twin": {
            "name": "Coupled Actuator Twin",
            "status": "Open: crowns live",
            "door": "https://actuator-2-0.carbonphysics.ai",
            "about": "1,000 Hz EM-thermal actuator twin.",
            "order": 2,
        },
        **json.loads(
            (ROOT / "carbon" / "dashboard" / "names.launch.json").read_text(
                encoding="utf-8"
            )
        ),
    }
    v3_entries = []
    v3_boards = {}
    for _host, cid, ver in SN116_V3_DOORS:
        slug = f"{cid}-{ver}--no-class"
        v3_entries.append(
            {
                "slug": slug,
                "state": "ACCEPTED",
                "code": None,
                "challenge": {"id": cid, "version": ver},
                "device_class": None,
                "labels": ["DEVELOPMENT", "MAINNET"],
                "fixture": False,
                "version": 1,
                "released_through_block": None,
                "incumbent": "5H3gQJ1b" + "A" * 40,
                "miners": 3,
            }
        )
        v3_boards[slug] = {
            "slug": slug,
            "challenge": {"id": cid, "version": ver},
            "device_class": None,
            "labels": ["DEVELOPMENT", "MAINNET"],
            "fixture": False,
            "version": 1,
            "phase": "LIVE",
            "feed_state": {"state": "ACCEPTED", "code": None},
            "freshness": {"age_seconds": 15},
            "king": {"hotkey": "5H3gQJ1b" + "A" * 40, "value": 0.65, "margin": 0.02},
            "launch": {
                "network": "mainnet",
                "counts": {"graded": 4, "scored": 4, "gate_failed": 0, "not_scored": 0},
                "king": {"hotkey": "5H3gQJ1b" + "A" * 40, "total": 0.65},
                "crown_changes": [
                    {
                        "hotkey": "5H3gQJ1b" + "A" * 40,
                        "from_hotkey": "5H3gQJ1b" + "A" * 40,
                        "since_epoch": 26970,
                        "total": 0.65,
                    },
                    {
                        "hotkey": "5H3gQJ1b" + "A" * 40,
                        "from_hotkey": None,
                        "since_epoch": 26960,
                        "total": 0.54,
                    },
                ],
                "margin": 0.02,
                "to_beat": 0.67,
                "unique_designs": 12,
            },
        }
    fees_doc = {
        "tao_usd": 150.0,
        "subnet": {
            "as_of": "2026-12-13T07:00:00Z",
            "boards_counted": 9,
            "latest_burn_block": 9_686_123,
            "all_time": {
                "paid_burns": 200,
                "tao_burned_rao": 5_000_000_000,
                "alpha_burned_rao": 280_000_000_000,
            },
            "exam": {
                "paid_burns": 160,
                "tao_burned_rao": 4_000_000_000,
                "alpha_burned_rao": 220_000_000_000,
            },
        },
        "boards": {},
    }
    rendered = _fees_node(
        {
            "mode": "web_v3",
            "names": names,
            "index": {"fixture": False, "boards": v3_entries},
            "boards": v3_boards,
            "feesDoc": fees_doc,
            "jsText": js,
        },
        tmp_path / "web_v3",
    )
    cooling_names = [
        "Centrifugal Refrigerant Impeller",
        "Ai Coldplate Nextstate Twin",
        "Package Warpage & TIM",
        "Cowos Pinfin Jet Coldplate",
    ]
    actuator_names = [
        "Coupled Actuator Twin",
        "Electric Motor Magnetics",
        "Strainwave Flexspline Mechanics",
        "Cycloidal Gear Tooth EHD Contact",
        "F08 Ribbed Bracket",
        "Bolted Flange Contact & Fretting",
    ]
    # CoWoS 1.1 and Cold-Plate Twin 1.2 are closed: the names files (names.static.json, names.launch.json) hold only the open
    # challenges, as at every earlier swap, so a closed card keeps its old results under the title the page derives from the
    # Challenge id, and the how-to-mine page does not list it
    # Wave B: Ribbed Bracket 2.3 and Strain-Wave Flexspline 1.0 are closed the same way
    # Wave C: Motor 1.13 is closed the same way (its name is gone from the names files; the card title is derived from the id)
    closed_names = [
        "Ai Coldplate Nextstate Twin",
        "Cowos Pinfin Jet Coldplate",
        "Strainwave Flexspline Mechanics",
        "F08 Ribbed Bracket",
        "Electric Motor Magnetics",
    ]
    for display_name in cooling_names + actuator_names:
        if display_name in closed_names:
            continue
        assert display_name in rendered["mineText"], display_name
    # Wave B: what a miner should see on the how-to-mine page: the two new challenges offered under their names,
    # the two closed ones (Ribbed Bracket 2.3, Strain-Wave Flexspline 1.0) not offered
    # Wave C: the three new challenges are offered under their names, Motor 1.13 is not offered
    for new_name in (
        "Dripless UQD Poppet & Cavitation",
        "eVTOL DC-Link Film Capacitor",
        "Sintered-Ag SiC Die-Attach & Delam",
        "Wafer Chuck & Laser Optics",
        "Two-Phase Vapor-Chamber Spreader",
    ):
        assert new_name in rendered["mineText"], new_name
    for closed_name in (
        "Strain-Wave Flexspline",
        "Ribbed Bracket",
        "Electric Motor Magnetics",
    ):
        assert closed_name not in rendered["mineText"], closed_name
    assert rendered["coolingCardTitles"] == cooling_names
    assert rendered["actuatorCardTitles"] == actuator_names

    # Two-system tabs: AI Chip Cooling System default, Robotic Actuator & Motor System second,
    # Challenge Leaderboards first and Learn More About The System They're Improving beneath.
    assert rendered["netTabHrefs"] == []
    assert rendered["routeMainnet"] == {"view": "home"}
    assert rendered["routeTestnet"] == {"view": "home"}
    assert rendered["routeCooling"] == {"view": "home", "sys": "cooling"}
    assert rendered["routeActuator"] == {"view": "home", "sys": "actuator"}
    assert rendered["coolingTabs"] == [
        ["#/cooling", "page", "AI Chip Cooling System"],
        ["#/actuator", None, "Robotic Actuator & Motor System"],
    ]
    assert rendered["actuatorTabs"] == [
        ["#/cooling", None, "AI Chip Cooling System"],
        ["#/actuator", "page", "Robotic Actuator & Motor System"],
    ]
    assert rendered["coolingSvgCount"] == 1
    assert rendered["actuatorSvgCount"] == 1
    assert "Miner Hold Bonus (+50%)" not in rendered["homeText"]
    for tab_text in (rendered["homeText"], rendered["homeActuatorText"]):
        assert "Challenge Leaderboards" in tab_text
        assert "Learn More About The System They're Improving" in tab_text
        assert tab_text.index("Challenge Leaderboards") < tab_text.index(
            "Learn More About The System They're Improving"
        )
    for phrase in (
        "Leaders by System Design",
        "AI Chip & CoWoS Liquid-Cooling Stack",
        "4 Live Challenges",
        "tim_contact_out: r_contact (K·m²/W)",
    ):
        assert phrase in rendered["homeText"], phrase
    for phrase in (
        "Robotic QDD Actuator & Motor Drivetrain",
        "6 Live Challenges",
        "flexspline_wrench_out (N, N·m)",
    ):
        assert phrase in rendered["homeActuatorText"], phrase
    assert "Stage [02] of 3 · Micro-Jet Pin-Fin Cooler" in rendered["boardText"]
    assert "Mandatory v3 exam gates:" in rendered["boardText"]
    assert "Unique models 12" in rendered["boardText"]
    assert "Recorded frontier climb: 0.540 → 0.650" in rendered["boardText"]
    assert rendered["crownSparkCount"] == 1
    assert "Weights re-set daily" in rendered["homeText"]
    assert (
        "% Equal Emission Slot" not in rendered["homeText"]
        and "% SN116 Emission" not in rendered["homeText"]
    )
    assert "2.25 γ ($2.25) Submission Fee" in rendered["homeText"]
    assert "120 Unique Models Graded" in rendered["homeText"]
    assert "Frontier 0.540 → 0.650" in rendered["homeText"]
    assert "Current Exams" in rendered["burnText"]
    assert "Paid Submissions" in rendered["burnText"]
    assert "Fee Volume" in rendered["burnText"]
    assert "280.00 α burned" in rendered["burnText"]
    assert "Since Open" not in rendered["burnText"]
    assert "Spot MTM" not in rendered["burnText"]
    assert "#/b/package-warpage-tim-mechanics-1.0--no-class" in rendered["ctxHrefs"]
    assert "#/b/ai-coldplate-nextstate-twin-1.1--no-class" in rendered["ctxHrefs"]
    for forbidden_ref in (
        "holdernomics",
        "holders.carbonphysics",
        "council",
        "community treasury",
        "loyalty pool",
    ):
        assert forbidden_ref not in rendered["mbText"].lower(), forbidden_ref
        assert forbidden_ref not in js.lower(), forbidden_ref
        assert all(
            forbidden_ref not in h.lower() for h in rendered["mbHrefs"]
        ), forbidden_ref

    toml = (ROOT / "carbon" / "dashboard" / "wrangler.dashboard.toml").read_text(
        encoding="utf-8"
    )
    assert 'name = "BURN_LEDGER"' in toml
    assert 'class_name = "Sn116BurnLedger"' in toml


def test_worker_keeps_last_good_board_on_feed_fetch_failure(tmp_path):
    """OWNER DASHBOARD-KEEP-LAST-GOOD-BOARD-FIX: HTTP 5xx / door restart keeps the board instead of unreadable-N."""
    key = Ed25519PrivateKey.generate()
    trust = feed.Trust(keys=frozenset({_public(key)}))
    built = _production(_fixture(), key)
    site = _site(tmp_path, [built], trust)
    slug = feed.project(built, trust)["slug"]
    cid = built["challenge"]["id"]
    url = f"https://validator.example/carbon/v1/feed/{cid}"
    env = {"FEED_URLS": url, "FEED_KEYS": _public(key)}

    # 1. Cold Worker isolate during door restart (HTTP 502, no document parsed): falls back to built board by challenge_id.
    idx_cold, v2_cold = _worker(
        tmp_path,
        site,
        env,
        {},
        ["/data/index.json", f"/data/v2/{slug}.json"],
    )
    assert idx_cold["status"] == 200 and v2_cold["status"] == 200
    (cold_entry,) = json.loads(idx_cold["body"])["boards"]
    assert cold_entry["slug"] == slug
    assert cold_entry["state"] == "REFUSED" and cold_entry["code"] == "feed_unavailable"
    assert cold_entry["version"] == built["version"]
    assert json.loads(v2_cold["body"])["version"] == built["version"]

    # 2. Warm Worker isolate across a door restart: keeps the latest ACCEPTED live board (version=9), not unreadable-0.
    newer = _production({**_fixture(), "version": 9}, key)
    warm_dir = tmp_path / "warm_phases"
    warm_dir.mkdir()
    phase1, phase2 = _node(
        {
            "mode": "worker",
            "site": site,
            "env": env,
            "phases": [
                {
                    "feeds": {url: json.dumps(newer)},
                    "requests": ["/data/index.json", f"/data/v2/{slug}.json"],
                },
                {
                    "feeds": {},
                    "responses": {url: {"status": 503, "body": "door restarting"}},
                    "requests": ["/data/index.json", f"/data/v2/{slug}.json"],
                },
            ],
        },
        warm_dir,
    )
    assert json.loads(phase1[0]["body"])["boards"][0]["state"] == "ACCEPTED"
    assert json.loads(phase1[0]["body"])["boards"][0]["version"] == 9
    warm_entry = json.loads(phase2[0]["body"])["boards"][0]
    assert warm_entry["slug"] == slug
    assert warm_entry["state"] == "REFUSED" and warm_entry["code"] == "feed_unavailable"
    assert warm_entry["version"] == 9
    warm_v2 = json.loads(phase2[1]["body"])
    assert warm_v2["version"] == 9
    assert warm_v2["feed_state"] == {"state": "REFUSED", "code": "feed_unavailable"}


def test_fees_tracker_has_no_hardcoded_host_list_and_auto_tracks_future_exams(tmp_path):
    """Regression guard: future Mainnet exams on unseen *.carbonphysics.ai hosts and unseen
    challenge IDs must work automatically without any hard-coded LIVE_SN116_HOSTS list or
    FINNEY_WS_URL secret, and the top-right Buyback & Burn panels must stay wired in web/.
    """
    import datetime

    from carbon.challenge_validator import launch_board as lb

    fees_mjs = (ROOT / "carbon" / "dashboard" / "worker" / "fees.mjs").read_text(
        encoding="utf-8"
    )
    js_text = (ROOT / "carbon" / "dashboard" / "web" / "dashboard.js").read_text(
        encoding="utf-8"
    )
    css_text = (ROOT / "carbon" / "dashboard" / "web" / "style.css").read_text(
        encoding="utf-8"
    )
    assert "LIVE_SN116_HOSTS" not in fees_mjs
    assert "MIN_FEE_RAO = 12_500_000" in fees_mjs
    assert "MIN_GAMMA_FEE_UNITS = 2_250_000_000" in fees_mjs
    assert "SN116 Buyback & Burn" in js_text
    assert "2.25 γ ($2.25) Submission Fee" in js_text
    assert "subnetBurnPanel" in js_text
    assert "challengeBurnPanel" in js_text
    assert ".burn-panel" in css_text

    signer = lb.LaunchBoardKey(b"\x22" * 32)
    key = signer.public_key
    trust = feed.Trust(keys=frozenset({key}))
    king_hk = "5" + "H" * 45 + "AA"
    when = datetime.datetime.fromtimestamp(1_800_000_000, datetime.UTC)

    future_cid = "wave4-unseen-multiphysics-twin"
    future_ver = "2.0"
    future_host = "wave4-unseen-2-0.carbonphysics.ai"
    future_url = f"https://{future_host}/carbon/v1/feed/{future_cid}"
    doc = lb.build(
        king_document={
            "schema": "carbon.koth.public.v1",
            "challenge_id": future_cid,
            "challenge_version": future_ver,
            "exam_version_label": "exam",
            "king": {"hotkey": king_hk, "total": 0.81, "since_epoch": 12},
            "margin": 0.0086,
            "to_beat": 0.819,
            "baseline_total": None,
        },
        rows=[],
        network="mainnet",
        key=signer,
        version=1,
        now=when,
    )
    site = _site(tmp_path, [doc], trust)
    chain_state = _sample_chain_state(last_block=9_710_000)
    chain_state["challenges"][future_cid] = {
        "challenge_version": "1.0",
        "latest_burn_block": 9_709_999,
        "all_time": {
            "paid_burns": 17,
            "tao_burned_rao": 425_000_000,
            "alpha_burned_rao": 25_000_000_000,
            "miner_fps": ["aa11bb22cc33", "dd44ee55ff66"],
        },
        "exam": {
            "paid_burns": 17,
            "tao_burned_rao": 425_000_000,
            "alpha_burned_rao": 25_000_000_000,
            "miner_fps": ["aa11bb22cc33", "dd44ee55ff66"],
        },
    }
    slug = f"{future_cid}-{future_ver}--no-class"
    fees_resp, single_resp = _node(
        {
            "mode": "worker",
            "site": site,
            "env": {"FEED_URLS": future_url, "FEED_KEYS": key, "CACHE_SECONDS": "60"},
            "feeds": {future_url: json.dumps(doc)},
            "missing": [f"https://{future_host}/carbon/v1/fees/{future_cid}"],
            "responses": {
                "https://api.coingecko.com/api/v3/simple/price?ids=bittensor&vs_currencies=usd": {
                    "status": 200,
                    "body": json.dumps({"bittensor": {"usd": 150.0}}),
                }
            },
            "burnLedgerState": chain_state,
            "requests": ["/data/fees.json", f"/data/fees/{slug}.json"],
        },
        tmp_path,
    )
    assert fees_resp["status"] == 200
    agg = json.loads(fees_resp["body"])
    assert agg["boards"][slug]["state"] == "ACCEPTED"
    assert agg["boards"][slug]["fees"]["challenge_version"] == future_ver
    assert agg["boards"][slug]["fees"]["all_time"]["paid_burns"] == 17

    assert single_resp["status"] == 200
    single = json.loads(single_resp["body"])
    assert single["panel"]["state"] == "ACCEPTED"
    assert single["panel"]["fees"]["challenge_version"] == future_ver
    assert single["panel"]["fees"]["all_time"]["paid_burns"] == 17


CURRENT_SN116_DOORS = [
    ("coldplate-1-2.carbonphysics.ai", "ai-coldplate-nextstate-twin"),
    ("actuator-2-0.carbonphysics.ai", "coupled-actuator-nextstate-twin"),
    ("rb-2-3.carbonphysics.ai", "f08-ribbed-bracket"),
    ("motor-1-13.carbonphysics.ai", "electric-motor-magnetics"),
    ("cowos-1-0.carbonphysics.ai", "cowos-pinfin-jet-coldplate"),
    ("warpage-1-0.carbonphysics.ai", "package-warpage-tim-mechanics"),
    ("flexspline-1-0.carbonphysics.ai", "strainwave-flexspline-mechanics"),
    (
        "cycloidal-1-0.carbonphysics.ai",
        "cycloidal-gear-tooth-elastohydrodynamic-contact",
    ),
]


def test_fees_all_eight_current_doors_fall_back_to_the_chain_when_down(tmp_path):
    """A door that answers 404, 5xx or not at all is filled in from the chain; a refusal (4xx, bad document) is not."""
    chain_state = _sample_chain_state(last_block=9_686_000)
    items = [
        {"name": cid, "feedUrl": f"https://{host}/carbon/v1/feed/{cid}"}
        for host, cid in CURRENT_SN116_DOORS
    ]
    # 404 (not served yet): all eight current hosts match the SN116 door test
    served = _fees_node(
        {"mode": "door_fallback", "items": items, "burnLedgerState": chain_state},
        tmp_path / "door_404",
    )
    for _host, cid in CURRENT_SN116_DOORS:
        assert served[cid]["state"] == "ACCEPTED", cid
    # 5xx and a door that cannot answer (connection error): still the chain, not UNAVAILABLE (the board is not dropped)
    responses = {
        f"https://{host}/carbon/v1/fees/{cid}": (
            {"throw": True} if status == "throw" else {"status": status, "body": "down"}
        )
        for (host, cid), status in zip(
            CURRENT_SN116_DOORS,
            (500, 502, 503, 504, "throw", "throw", "throw", "throw"),
        )
    }
    down = _fees_node(
        {
            "mode": "door_fallback",
            "items": items,
            "responses": responses,
            "burnLedgerState": chain_state,
        },
        tmp_path / "door_5xx",
    )
    for _host, cid in CURRENT_SN116_DOORS:
        assert down[cid]["state"] == "ACCEPTED", cid
    # a door that refuses (403) is a refusal, not a gap to fill: it stays UNAVAILABLE
    refused_cid = CURRENT_SN116_DOORS[0][1]
    refused = _fees_node(
        {
            "mode": "door_fallback",
            "items": items[:1],
            "responses": {
                f"https://{CURRENT_SN116_DOORS[0][0]}/carbon/v1/fees/{refused_cid}": {
                    "status": 403,
                    "body": "no",
                }
            },
            "burnLedgerState": chain_state,
        },
        tmp_path / "door_403",
    )
    assert refused[refused_cid]["state"] == "UNAVAILABLE"
    assert refused[refused_cid]["code"] == "fees_http_403"


def _closed_version_documents(key):
    old = _fixture()
    old["challenge"]["version"] = "1.1"
    new = _fixture()
    new["challenge"]["version"] = "1.2"
    return _production(old, key), _production(new, key)


def test_worker_keeps_a_closed_version_board_until_the_new_version_is_crowned(tmp_path):
    """The closed version stays visible, marked closed, while the new version has no crown; the first crown drops it."""
    key = Ed25519PrivateKey.generate()
    trust = feed.Trust(keys=frozenset({_public(key)}))
    old, new = _closed_version_documents(key)
    old_slug = feed.project(old, trust)["slug"]
    new_board = feed.project(new, trust)
    assert new_board["slug"] != old_slug and new_board["incumbent"] is not None
    site = tmp_path / "site"
    build.build(site, [old], trust)
    build.write_closed(site, [old])
    cid = old["challenge"]["id"]
    url = f"https://validator.example/carbon/v1/feed/{cid}"
    env = {"FEED_URLS": url, "FEED_KEYS": _public(key)}

    # new door not published yet (404): the closed board is the one board, marked closed
    index, board, v2 = _node(
        {
            "mode": "worker",
            "site": str(site),
            "env": env,
            "feeds": {},
            "missing": [url],
            "requests": [
                "/data/index.json",
                f"/data/boards/{old_slug}.json",
                f"/data/v2/{old_slug}.json",
            ],
        },
        tmp_path,
    )
    assert index["status"] == board["status"] == v2["status"] == 200
    (entry,) = json.loads(index["body"])["boards"]
    assert entry["slug"] == old_slug
    assert entry["state"] == "REFUSED" and entry["code"] == "version_closed"
    assert entry["version"] == old["version"]
    assert json.loads(board["body"])["feed_state"]["code"] == "version_closed"
    assert json.loads(v2["body"])["feed_state"]["code"] == "version_closed"

    # new version accepted and crowned: the closed board is dropped, the new board stands alone
    (index,) = _node(
        {
            "mode": "worker",
            "site": str(site),
            "env": env,
            "feeds": {url: json.dumps(new)},
            "requests": ["/data/index.json"],
        },
        tmp_path,
    )
    slugs = [b["slug"] for b in json.loads(index["body"])["boards"]]
    assert slugs == [new_board["slug"]]


def test_worker_without_closed_json_is_unchanged(tmp_path):
    key = Ed25519PrivateKey.generate()
    trust = feed.Trust(keys=frozenset({_public(key)}))
    old, _new = _closed_version_documents(key)
    site = _site(tmp_path, [old], trust)
    cid = old["challenge"]["id"]
    url = f"https://validator.example/carbon/v1/feed/{cid}"
    (index,) = _node(
        {
            "mode": "worker",
            "site": site,
            "env": {"FEED_URLS": url, "FEED_KEYS": _public(key)},
            "feeds": {},
            "missing": [url],
            "requests": ["/data/index.json"],
        },
        tmp_path,
    )
    assert json.loads(index["body"])["boards"] == []


def test_worker_serves_subtensor_services_and_decodes_gamma_events(tmp_path):
    """Gamma-only ($2.25 / 2.25 gamma) service discovery and event decoding."""
    import struct
    import subprocess

    key = Ed25519PrivateKey.generate()
    trust = feed.Trust(keys=frozenset({_public(key)}))
    doc = _production(_fixture(), key)
    site = _site(tmp_path, [doc], trust)
    cid = doc["challenge"]["id"]
    url = f"https://validator.example/carbon/v1/feed/{cid}"
    names = json.loads(
        (ROOT / "carbon" / "dashboard" / "names.launch.json").read_text(
            encoding="utf-8"
        )
    )
    svc_res, oa_res, pr_res, gb_res = _node(
        {
            "mode": "worker",
            "site": site,
            "env": {
                "FEED_URLS": url,
                "FEED_KEYS": _public(key),
                "CHALLENGE_NAMES": json.dumps(names),
            },
            "feeds": {url: json.dumps(doc)},
            "requests": [
                "/services.json",
                "/services/openapi.json",
                "/services/pricing.json",
                "/api/gamma-balance.json?hotkey=5DDLUnX2yicKLC1T5PN7bkwgU51buJt93XQFV1giqhDsGUTk",
            ],
        },
        tmp_path,
    )
    for res in (svc_res, oa_res, pr_res, gb_res):
        assert res["status"] == 200
        assert res["headers"].get("access-control-allow-origin") == "*"

    svc = json.loads(svc_res["body"])
    assert svc["version"] == 1
    assert svc["publishers"] == [
        {"netuid": 116, "hotkey": "5DDLUnX2yicKLC1T5PN7bkwgU51buJt93XQFV1giqhDsGUTk"}
    ]
    assert svc["payments"][0]["type"] == "gamma"
    assert svc["payments"][0]["signature"] == "btauth/1"

    oa = json.loads(oa_res["body"])
    assert oa["openapi"] == "3.1.0"
    assert (
        oa["components"]["securitySchemes"]["btauth"]["name"] == "X-Bittensor-Signature"
    )

    pr = json.loads(pr_res["body"])
    assert pr["rails"]["gamma"]["amount_gamma"] == "2.25"
    assert pr["rails"]["gamma"]["amount_gamma_units"] == 2_250_000_000
    # Gamma only: the retired TAO burn rail is no longer offered in the pricing document.
    assert set(pr["rails"]) == {"gamma"}
    assert "0.0125" not in json.dumps(pr)
    assert "0.0125" not in svc["description"]
    assert len(pr["challenges"]) == 12

    gb = json.loads(gb_res["body"])
    assert "fallback_fee_tao" not in gb
    assert gb["hotkey"] == "5DDLUnX2yicKLC1T5PN7bkwgU51buJt93XQFV1giqhDsGUTk"
    assert gb["submission_fee_gamma"] == "2.25"
    assert gb["credited_usd"] == "0.00"

    # Verify exact Runtime 600 SCALE decoding for GammaMinted (0x07a0) and GammaSpent (0x07a5)
    fees_path = (ROOT / "carbon" / "dashboard" / "worker" / "fees.mjs").as_uri()
    eidx = 3
    idx_le = struct.pack("<I", eidx).hex()
    net116 = struct.pack("<H", 116).hex()
    cold_hex = "11" * 32
    miner_hex = "22" * 32
    service_hex = "32d17acda5f8986ace23ca8bdd4ba281dfde067451e2b5beebb6efc39fbf4761"
    # Mint 1: TAO mint with Some(cap = 25 gamma), tao = 0.20 TAO, alpha = 12.0, value = 0.20 TAO, gamma = 35.0
    mint1 = (
        "00"
        + idx_le
        + "07a0"
        + net116
        + cold_hex
        + miner_hex
        + "01"
        + struct.pack("<Q", 25_000_000_000).hex()
        + struct.pack("<Q", 200_000_000).hex()
        + struct.pack("<Q", 12_000_000_000).hex()
        + struct.pack("<Q", 200_000_000).hex()
        + struct.pack("<Q", 35_000_000_000).hex()
    )
    # Mint 2: mint_gamma_with_stake with None cap (tao = 0, value = 0.05 TAO, gamma = 8.75)
    mint2 = (
        "00"
        + idx_le
        + "07a0"
        + net116
        + cold_hex
        + miner_hex
        + "00"
        + struct.pack("<Q", 0).hex()
        + struct.pack("<Q", 3_000_000_000).hex()
        + struct.pack("<Q", 50_000_000).hex()
        + struct.pack("<Q", 8_750_000_000).hex()
    )
    # Spend 1: 2.25 gamma to SN116_RECEIVER
    spend_ok = (
        "00"
        + idx_le
        + "07a5"
        + net116
        + miner_hex
        + service_hex
        + struct.pack("<Q", 2_250_000_000).hex()
    )
    # Spend 2: wrong service hotkey -> must be ignored
    spend_other = (
        "00"
        + idx_le
        + "07a5"
        + net116
        + miner_hex
        + ("99" * 32)
        + struct.pack("<Q", 5_000_000_000).hex()
    )
    ev_hex = "0x" + mint1 + mint2 + spend_ok + spend_other + "00" + idx_le + "0000"
    check_js = f"""
      import {{ decodeSn116ExtrinsicEvents, ss58ToPubHex, SN116_RECEIVER, SN116_RECEIVER_PUBHEX }} from {json.dumps(fees_path)};
      if (ss58ToPubHex(SN116_RECEIVER) !== SN116_RECEIVER_PUBHEX) throw new Error("ss58 mismatch");
      const out = decodeSn116ExtrinsicEvents({json.dumps(ev_hex)}, {eidx}, []);
      console.log(JSON.stringify(out));
    """
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", check_js],
        check=True,
        capture_output=True,
        text=True,
    )
    decoded = json.loads(proc.stdout.strip())
    assert len(decoded["gammaMints"]) == 2
    assert decoded["gammaMints"][0]["taoBurned"] == 200_000_000
    assert decoded["gammaMints"][0]["gamma"] == 35_000_000_000
    assert decoded["gammaMints"][1]["taoBurned"] == 50_000_000
    assert decoded["gammaMints"][1]["gamma"] == 8_750_000_000
    assert decoded["gammaSpends"] == [{"hotkeyHex": miner_hex, "amount": 2_250_000_000}]
    assert decoded["stakeBurns"] == []


def test_dashboard_text_names_only_live_parts_after_wave_a() -> None:
    """How to mine, the cooling and actuator headers and drawings, and the Flange stage number."""
    js = (ROOT / "carbon" / "dashboard" / "web" / "dashboard.js").read_text(
        encoding="utf-8"
    )
    command = (
        "--challenge high-speed-centrifugal-refrigerant-impeller "
        "--version 1.0 --kit kits/impeller-template-1.0"
    )
    assert command in js
    assert "coldplate-twin-template-1.1" not in js
    assert "STATE-SPACE LOOP" not in js
    assert "COUPLED ACTUATOR 5.0s ROLLOUT" not in js
    assert "wrapped by a 5.0 s transient state-space twin" not in js
    assert "Stage 8 · Bolted Flange" in js
    assert "Stage 7 · Bolted Flange" not in js
    assert 'specOf(e) === "StateSpaceSpec"' in js
    assert 'specOf(e) === "PolicySpec"' in js
