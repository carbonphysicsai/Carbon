"""pool_pack.py ``finalize`` (case-procs D3; the K4 REV 5 to 9 seal, door-code 5644, v2 6821): the built pack's draft
manifest is pinned by `evaluation_pack.prepare_pack`, and the dir `copy_issuance` issues from holds the sealed manifest
plus exactly the snapshot's pinned paths at their pinned sha256, never ``sealed-batch.json`` (F15).

Claims:
1. A good pack gives an issue dir of the pinned files plus the sealed manifest; the draft and the pack are untouched.
2. A file the snapshot does not pin, a role pinning the batch, or a pinned file at another sha256, refuses and leaves
   no issue dir behind.
3. An existing issue dir, or a pack without its manifest, refuses before anything is written.
4. REAL PACK (live-ops b8e082c8, family-agnostic): a pack `build` really wrote (the Cooling 1.5 synthetic batch, the
   self-contained pool builder on main) finalizes to exactly the real snapshot's pinned files plus its sealed manifest.

Claims 1 to 3 stand in `prepare_pack` and the pinned-path reader (finalize's own steps); claim 4 runs the real ones.
Every value is a SYNTHETIC fixture.
"""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from carbon.challenge_validator import evaluation_pack, sealed_pack_import

ROOT = Path(__file__).resolve().parents[2]
SEALED = b'{"sealed": true}'
DRAFT = b'{"draft": true}'
ROLE = b"role bytes"


def _pool_pack():
    spec = importlib.util.spec_from_file_location(
        "pool_pack_finalize_under_test", ROOT / "scripts/dev/sealed_exam/pool_pack.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _sha(raw):
    return "sha256:" + hashlib.sha256(raw).hexdigest()


@pytest.fixture
def built(tmp_path, monkeypatch):
    pack = tmp_path / "pack"
    (pack / "roles").mkdir(parents=True)
    (pack / "evaluation-pack.json").write_bytes(DRAFT)
    (pack / "sealed-batch.json").write_bytes(b"custody batch")
    (pack / "roles" / "a.bin").write_bytes(ROLE)
    pinned = {"roles/a.bin": _sha(ROLE)}
    seen = {}

    def prepare(root, relative, **kwargs):
        seen.update(root=root, relative=relative, **kwargs)
        return SimpleNamespace(
            sealed_bytes=SEALED,
            snapshot=SimpleNamespace(manifest_digest="sha256:" + "5" * 64),
            draft_digest=_sha(DRAFT),
        )

    monkeypatch.setattr(evaluation_pack, "prepare_pack", prepare)
    monkeypatch.setattr(sealed_pack_import, "_pinned_paths", lambda snap: pinned)
    return SimpleNamespace(
        pack=pack, issue=tmp_path / "issue", pinned=pinned, seen=seen
    )


def _files(root):
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


# ---------------------------------------------------------------- 1. a good pack


def test_a_good_pack_gives_the_pinned_files_and_the_sealed_manifest(built):
    record = _pool_pack().finalize("synthetic-family", "1.0", built.pack, built.issue)
    assert _files(built.issue) == {"roles/a.bin", "evaluation-pack.json"}
    assert (built.issue / "evaluation-pack.json").read_bytes() == SEALED
    assert not (built.issue / "sealed-batch.json").exists()
    # the draft and the custody batch stay as they were
    assert (built.pack / "evaluation-pack.json").read_bytes() == DRAFT
    assert (built.pack / "sealed-batch.json").exists()
    assert built.seen["challenge_id"] == "synthetic-family"
    assert built.seen["challenge_version"] == "1.0"
    assert built.seen["public_root"] == built.seen["private_root"] == built.pack
    assert record["pinned_files"] == 1
    assert record["sealed_manifest_sha256"] == _sha(SEALED)
    assert record["sealed_batch_in_issue_dir"] is False
    assert not built.issue.with_name("issue.building").exists()


# ---------------------------------------------------------------- 2. refusals that leave nothing


def test_a_file_the_snapshot_does_not_pin_refuses_and_leaves_nothing(built):
    (built.pack / "roles" / "extra.bin").write_bytes(b"not pinned")
    with pytest.raises(SystemExit, match="1 pack file"):
        _pool_pack().finalize("synthetic-family", "1.0", built.pack, built.issue)
    assert not built.issue.exists()
    assert not built.issue.with_name("issue.building").exists()


def test_a_role_pinning_the_batch_refuses(built):
    built.pinned["sealed-batch.json"] = "sha256:" + "0" * 64
    with pytest.raises(SystemExit, match="pins the batch"):
        _pool_pack().finalize("synthetic-family", "1.0", built.pack, built.issue)
    assert not built.issue.exists()


def test_a_pinned_file_at_another_sha_refuses_and_leaves_nothing(built):
    (built.pack / "roles" / "a.bin").write_bytes(b"changed after the pin")
    with pytest.raises(SystemExit, match="pinned sha256"):
        _pool_pack().finalize("synthetic-family", "1.0", built.pack, built.issue)
    assert not built.issue.exists()
    assert not built.issue.with_name("issue.building").exists()


# ---------------------------------------------------------------- 3. refusals before any write


def test_an_existing_issue_dir_refuses(built):
    built.issue.mkdir()
    with pytest.raises(SystemExit, match="exists"):
        _pool_pack().finalize("synthetic-family", "1.0", built.pack, built.issue)
    assert not built.seen


def test_a_pack_without_its_manifest_refuses(built):
    (built.pack / "evaluation-pack.json").unlink()
    with pytest.raises(SystemExit, match="has no evaluation-pack.json"):
        _pool_pack().finalize("synthetic-family", "1.0", built.pack, built.issue)
    assert not built.issue.exists()


def test_the_cli_names_the_command():
    source = (ROOT / "scripts/dev/sealed_exam/pool_pack.py").read_text(encoding="utf-8")
    assert 'sub.add_parser("finalize")' in source


# ---------------------------------------------------------------- 4. a pack build really wrote


def test_finalize_on_a_really_built_pack_is_exactly_its_pinned_set(tmp_path):
    import random
    import sys

    sys.path.insert(0, str(ROOT / "tests" / "cpu"))
    import test_pool_pack_cooling as cooling
    from test_cooling_hidden_family import document as grid_document
    from test_cooling_hidden_family import ok_record

    from carbon.cold_plate_exam import population
    from carbon.scoring import sealed_batch_source as source

    builder = _pool_pack()
    # the Cooling batch exactly as test_pool_pack_cooling's fixture builds it
    document = grid_document(population.draw(random.Random(2), 16)[0])
    records = []
    for i, case in enumerate(document["cases"]):
        record = ok_record(case["case_id"], case["inputs"], peak=60.0)
        record["outputs"]["pressure_drop_pa"] = 40.0 + 3.0 * i
        record["wall_s"] = 1.5
        records.append(record)
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / source.SEALED_BATCH_FILE).write_bytes(
        source.batch_bytes(document, records)
    )
    builder.build(
        challenge=cooling.COOLING,
        version=cooling.VERSION,
        batch_dir=plain,
        out_dir=tmp_path / "out",
        inference_image_id="sha256:" + "1" * 64,
        material=cooling.material(cooling.VERSION),
    )
    pack, issue = tmp_path / "out" / "pack", tmp_path / "out" / "issue"
    draft = (pack / "evaluation-pack.json").read_bytes()
    record = builder.finalize(cooling.COOLING, cooling.VERSION, pack, issue)
    prepared = evaluation_pack.prepare_pack(
        pack,
        "evaluation-pack.json",
        public_root=pack,
        private_root=pack,
        challenge_id=cooling.COOLING,
        challenge_version=cooling.VERSION,
    )
    pinned = sealed_pack_import._pinned_paths(prepared.snapshot)
    assert _files(issue) == set(pinned) | {"evaluation-pack.json"}
    assert (issue / "evaluation-pack.json").read_bytes() == prepared.sealed_bytes
    assert not (issue / source.SEALED_BATCH_FILE).exists()
    assert (pack / "evaluation-pack.json").read_bytes() == draft
    assert record["pinned_files"] == len(pinned) > 0
    assert record["draft_digest"] == str(prepared.draft_digest)
