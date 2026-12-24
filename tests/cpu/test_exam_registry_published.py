"""A new version's published exam comes from the file its exam registry row names, and no published block moves.

The digests are main's blocks, read before the change. Registry cases use synthetic rows and the synthetic fixture file;
the end-to-end case runs in a fresh interpreter.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from carbon.challenge_registry import exam_registry, speed_gate
from carbon.challenge_registry import published_exam as pe

REPOSITORY = Path(__file__).resolve().parents[2]
FIXTURE = "tests/fixtures/exam_registry/zz_published_exam.json"
KEY = ("zz-synthetic", "0.1")
MOTOR = "electric-motor-magnetics"
COOLING = "chip-cold-plate"
F08 = "f08-ribbed-bracket"
#: main d2c356f5: {key: (sha256 of the canonical block, whether its constants are registered)} (the blocks with a speed
#: line re-pinned when it stopped saying loading is timed: one untimed warm-up call comes first)
BLOCKS = {
    (COOLING, "1.4"): (
        "1b9248793911fc319e24112fce345bf27b6e2b96bc3bf5f576ade33a5c87729e",
        False,
    ),
    (COOLING, "1.5"): (
        "fbc7fbd486d0fd3fa877992fd9f8a9fef845fcccb0dd860daa35915f7d1f4aac",
        False,
    ),
    (COOLING, "1.6"): (
        "324adcffb1d4f516bc52f8c6a18e043a35aa464ebf47358eb2ff220910a1f119",
        True,
    ),
    (COOLING, "1.7"): (
        "e3e9622e39736e3b32282a9a866f73a1374e2b92a22a95975a05fb5ba74d353d",
        False,
    ),
    (COOLING, "1.8"): (
        "b3129bb75248298904797b926d552f2f17d7e93c808c9d000e66b831693fca1d",
        False,
    ),
    (MOTOR, "1.4"): (
        "183571ae6bf19d523ef5b25df1f710b8e9b6aad6366c0b0c5000303b1f8db262",
        False,
    ),
    (MOTOR, "1.5"): (
        "68caf86645b1c3933571845b0a04506e3f29fb5f16cbf3f1e13e0e12df45e430",
        True,
    ),
    (MOTOR, "1.6"): (
        "f9a60768a67a48e7a02888e89f62a363f3dc1affcd8bbd97e0dae002c3a97ec1",
        False,
    ),
    # Motor 1.8 while its crown row names accuracy; its text under the total is pinned in test_published_exam_ranked
    (MOTOR, "1.8"): (
        "b34c748aa0e91ae809465cb0b2a96b3f5b17ac112fd3a5f530b4c5e0943a936a",
        True,
    ),
    ("f02", "2.4"): (
        "5322efb8ff6ca7cab897ffe8c00a1a1238e2eb26b2a9a7babe6a729fff991e74",
        False,
    ),
    ("f02", "2.5"): (
        "71e01c504c2756de5f1c4ca1c9763947bc3439b0a355fb4494463e15f8c64783",
        True,
    ),
    (F08, "1.5"): (
        "70e63cb99b616032071503a29fdf4a4b0077f2c10686aa75d0892b4f4ecf424c",
        False,
    ),
    (F08, "1.6"): (
        "add90082ba7901f81a23d2f215e3b99a76cbc04f7052addcb095d3c2ad1cd6a9",
        False,
    ),
    (F08, "1.7"): (
        "e8fad927a3b97396cdf0f5585e250e28b8614d8d2aace838e67a6c0d1fb7217c",
        True,
    ),
}

_PROGRAM = r"""
import json, sys
from carbon.challenge_kit import version_overlay
from carbon.challenge_registry import exam_registry
version_overlay.install(path=sys.argv[1])
exam_registry.install(sys.argv[2])
from carbon.challenge_registry import published_exam as pe
key = ("zz-synthetic", "0.1")
print(json.dumps({
    "block": pe.for_version(*key),
    "pool": key in pe._POOL_VERSIONS,
    "registered": pe.registered_pool(*key),
    "from_registry": sorted(pe.FROM_REGISTRY),
    "refused": {" ".join(k): v for k, v in pe.REFUSED.items()},
    "others": [list(k) for k in pe.served() if k != key],
}))
"""


def _digest(key):
    body = json.dumps(
        pe.for_version(*key), sort_keys=True, separators=(",", ":"), ensure_ascii=True
    )
    return hashlib.sha256(body.encode()).hexdigest()


def _named(path=FIXTURE):
    raw = (REPOSITORY / path).read_bytes()
    return {"path": path, "sha256": hashlib.sha256(raw).hexdigest()}


def _run(tmp_path, row):
    overlay = tmp_path / "overlay.json"
    entry = {
        "challenge_id": "zz-synthetic",
        "version": "0.1",
        "train": "zz-synthetic-train-v1",
        "allowlist": "v8",
        "step_caps": False,
        "pack_version": "zz-synthetic-normal-construction-development-1",
        "development_evaluation": None,
        "sealed_evaluation": "zz-synthetic-pool-sealed-v1",
        "campaign": "catalog",
    }
    document = {
        "schema": "carbon.challenge-kit.version-overlay.v1",
        "versions": {"zz-synthetic 0.1": entry},
    }
    overlay.write_text(json.dumps(document), encoding="utf-8")
    registry = tmp_path / "exam_registry.json"
    document = {
        "schema": exam_registry.SCHEMA,
        "source": "test",
        "exams": {"zz-synthetic 0.1": row},
    }
    registry.write_text(json.dumps(document), encoding="utf-8")
    done = subprocess.run(
        [sys.executable, "-c", _PROGRAM, str(overlay), str(registry)],
        cwd=REPOSITORY,
        capture_output=True,
        text=True,
        timeout=300,
        check=True,
    )
    out = json.loads(done.stdout.strip().splitlines()[-1])
    assert out["others"] == [list(key) for key in pe.served()]
    return out


def _committed_published():
    """What the committed rows publish from the registry; the child holds them too (`exam_registry.install` is add-only),
    beside its own temporary row.
    """
    return sorted(list(key) for key in pe.FROM_REGISTRY)


@pytest.mark.parametrize("key", sorted(BLOCKS))
def test_every_published_block_is_mains_byte_for_byte(key):
    digest, registered = BLOCKS[key]
    assert _digest(key) == digest
    assert (pe.registered_pool(*key) is not None) == registered
    assert key not in pe.FROM_REGISTRY


def test_the_committed_registry_publishes_no_refused_file():
    assert pe.REFUSED == {}
    # a version is published from a committed registry file, or by the code as a Carbon-JAX v3 mainnet exam
    published = set(exam_registry.keys("published"))
    assert published | set(pe._V3_MAINNET_EXAMS) == pe.FROM_REGISTRY


def test_the_code_registrations_are_the_reading_of_their_constants_rows():
    rows = pe._constants_rows()
    for key in sorted(BLOCKS):
        kind = pe.MENU_HEADROOM if key == (MOTOR, "1.8") else pe.PICK_D
        if not BLOCKS[key][1]:
            continue
        own = pe.registered_pool(*key)
        read = pe.registration(kind, rows[" ".join(key)])
        assert {**own, "source": None} == {**read, "source": None}, key
    assert pe.registration(pe.PICK_D, None) is None
    incomplete = {**rows[f"{MOTOR} 1.8"], "menu": "HUMAN_INPUT"}
    assert pe.registration(pe.MENU_HEADROOM, incomplete) is None


def test_a_rows_file_is_published_under_its_own_sealed_evaluation(tmp_path):
    row = {
        "published": _named(),
        "solver_seconds_per_design": {"value": 100, "source": "synthetic"},
    }
    out = _run(tmp_path, row)
    block = out["block"]
    assert out["from_registry"] == sorted([*_committed_published(), list(KEY)])
    assert out["pool"] and out["refused"] == {}
    assert block["schema"] == pe.SCHEMA_POOL
    assert set(block) <= pe.ALLOWED_FIELDS
    assert block["scope"] == "zz-synthetic 0.1"
    assert block["scoring_version"] == "zz-synthetic-pool-sealed-v1"
    assert [gate["id"] for gate in block["gates"]] == [
        "finite_outputs",
        "physics_pool",
        "speed",
    ]
    assert block["speed_gate"]["solver_seconds_per_design"] == 100
    assert block["speed_gate"]["ceiling_seconds_per_design"] == 0.2
    speed = [line for line in block["how_you_are_tested"] if line["id"] == "speed"]
    assert "0.2 s per design" in speed[0]["text"]
    # no pool-constants row: published, RESERVED, and it grades nothing
    assert out["registered"] is None


@pytest.mark.parametrize(
    "row",
    [
        # no solver seconds: no speed gate, so nothing is published
        {"published": {"path": FIXTURE, "sha256": "FILE"}},
        {"published": {"path": FIXTURE, "sha256": "0" * 64}},
        {"published": {"path": "tests/fixtures/absent.json", "sha256": "0" * 64}},
    ],
)
def test_a_file_that_does_not_hold_up_is_refused_and_its_version_has_no_block(
    tmp_path, row
):
    if row["published"]["sha256"] == "FILE":
        row = {"published": _named()}
    else:
        row = {
            **row,
            "solver_seconds_per_design": {"value": 100, "source": "synthetic"},
        }
    out = _run(tmp_path, row)
    assert out["block"] is None and out["registered"] is None
    assert list(out["refused"]) == ["zz-synthetic 0.1"]
    assert out["from_registry"] == _committed_published()
    # still pool-graded: an unpublished pool version is never read as another kind
    assert out["pool"]


@pytest.mark.parametrize(
    "change",
    [
        {"schema": "other"},
        {"version": "zz-synthetic 0.2"},
        {"kind": "other"},
        {"a_acc": ""},
        {"gates": []},
        {"gates": [{"id": "speed", "passes_when": "x", "value": None}]},
        {"gates": [{"id": "a", "passes_when": "x"}]},
        {"sections": {}},
        {"sections": {"minimums": {"rule": "x"}, "score": {}}},
        {"sections": {"minimums": {"rule": "x"}, "koth": {}}},
        {"extra": 1},
        {"sections": {"minimums": {"rule": float("nan")}}},
        {"sections": {"minimums": {"rule": float("inf")}}},
    ],
)
def test_a_files_shape_is_closed(tmp_path, monkeypatch, change):
    document = json.loads((REPOSITORY / FIXTURE).read_bytes())
    monkeypatch.setattr(pe, "_ROOT", tmp_path)

    def ask(value):
        raw = json.dumps(value).encode()
        (tmp_path / "file.json").write_bytes(raw)
        named = {"path": "file.json", "sha256": hashlib.sha256(raw).hexdigest()}
        return pe._published_file(KEY, named)

    assert ask(document) == document
    with pytest.raises(ValueError, match="^file_"):
        ask({**document, **change})


def test_the_speed_figures_are_the_gates():
    for key in BLOCKS:
        block = pe.for_version(*key)
        if "speed_gate" in block:
            assert block["speed_gate"]["ceiling_seconds_per_design"] == (
                speed_gate.ceiling_seconds(*key)
            )
