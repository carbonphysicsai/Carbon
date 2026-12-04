"""`scripts/dev/family_diff_check.py`: a family head adds its rows and its own files and edits no shared file (MULTI-EXAM).

NOT RUN where it was written: that PC runs no Python (compile-only there). Its first run is the gate's.

Each case builds a throwaway git repository holding the five row documents at their committed paths (one existing row
each) and one shared code file, commits it as BASE, applies one head diff and commits it as HEAD. Synthetic names only.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "family_diff_check", ROOT / "scripts" / "dev" / "family_diff_check.py"
)
fdc = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(fdc)

FAMILY = "zz-plate"
OLD = {"family": "zz-old", "row": "zz-old 1.0"}
SHARED = "carbon/scoring/shared_reader.py"


def _git(repo, *args):
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        check=True,
        capture_output=True,
    )


def _write(repo, path, value):
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(value, str):
        target.write_text(value)
    else:
        target.write_text(json.dumps(value, indent=2))


def _base(repo, extra=()):
    _git(repo, "init", "-q")
    for path, (role, table) in fdc.ROW_FILES.items():
        name = OLD["family"] if role == "family" else OLD["row"]
        _write(
            repo, path, {"schema": role, "source": "s", "n": 1, table: {name: {"v": 1}}}
        )
    _write(repo, SHARED, "X = 1\n")
    for path in extra:
        _write(repo, path, "BASE = 1\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    return _rev(repo)


def _rev(repo):
    return subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _add_rows(repo, family=FAMILY, version="0.1"):
    for path, (role, table) in fdc.ROW_FILES.items():
        document = json.loads((repo / path).read_text())
        name = family if role == "family" else f"{family} {version}"
        document[table][name] = {"v": 2}
        _write(repo, path, document)


def _head(repo, base, change):
    change(repo)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "head")
    return fdc.check(FAMILY, base, _rev(repo), repo)


def _family_files(repo):
    _add_rows(repo)
    _write(repo, "kits/zz_plate/facts.json", {"synthetic": True})
    _write(repo, "carbon/scoring/zz_plate_pool.py", "EXAM = None\n")
    _write(repo, "carbon/scoring/zz_plate_trust.py", "TRUST = None\n")


def test_rows_plus_the_family_s_own_files_pass(tmp_path):
    base = _base(tmp_path)
    result = _head(tmp_path, base, _family_files)
    assert result["problems"] == [] and result["ok"] is True
    assert set(result["files"]) == set(fdc.ROW_FILES) | {
        "kits/zz_plate/facts.json",
        "carbon/scoring/zz_plate_pool.py",
        "carbon/scoring/zz_plate_trust.py",
    }


def _then(edit):
    def change(repo):
        _family_files(repo)
        edit(repo)

    return change


def _edit_row(path, key):
    def edit(repo):
        role, table = fdc.ROW_FILES[path]
        document = json.loads((repo / path).read_text())
        if key == "remove":
            del document[table][OLD["family"] if role == "family" else OLD["row"]]
        elif key == "edit":
            document[table][OLD["family"] if role == "family" else OLD["row"]] = {
                "v": 9
            }
        else:
            document[key] = "changed"
        _write(repo, path, document)

    return edit


EXAM = "carbon/challenge_registry/exam_registry.json"
FAMILY_ROWS = "scripts/validator_host_classes/family_registry.json"


@pytest.mark.parametrize(
    "edit, problem",
    [
        (
            lambda repo: _write(repo, SHARED, "X = 2\n"),
            f"shared_file_edited: {SHARED}",
        ),
        (
            lambda repo: _write(repo, "tests/cpu/test_zz.py", "A = 1\n"),
            "shared_file_edited: tests/cpu/test_zz.py",
        ),
        (
            lambda repo: (repo / SHARED).unlink(),
            f"file_not_added_or_changed: D {SHARED}",
        ),
        (
            lambda repo: _write(repo, "kits/zz_other/facts.json", {}),
            "shared_file_edited: kits/zz_other/facts.json",
        ),
        (
            lambda repo: _write(repo, "carbon/scoring/zz_plate_extra.py", "Y = 1\n"),
            "shared_file_edited: carbon/scoring/zz_plate_extra.py",
        ),
        (_edit_row(EXAM, "edit"), f"row_edited: {EXAM} {OLD['row']}"),
        (_edit_row(EXAM, "remove"), f"row_removed: {EXAM} {OLD['row']}"),
        (_edit_row(EXAM, "source"), f"row_document_key_changed: {EXAM} source"),
        (
            _edit_row(FAMILY_ROWS, "edit"),
            f"row_edited: {FAMILY_ROWS} {OLD['family']}",
        ),
        (
            lambda repo: _add_rows(repo, family="zz-other"),
            f"row_not_the_family_s: {EXAM} zz-other 0.1",
        ),
        (
            lambda repo: _add_rows(repo, version="0.2 extra"),
            f"row_not_the_family_s: {EXAM} {FAMILY} 0.2 extra",
        ),
    ],
)
def test_anything_else_is_a_problem_by_its_name(tmp_path, edit, problem):
    base = _base(tmp_path)
    result = _head(tmp_path, base, _then(edit))
    assert result["ok"] is False
    assert problem in result["problems"]


def _retype(path, where, value):
    def edit(repo):
        role, table = fdc.ROW_FILES[path]
        document = json.loads((repo / path).read_text())
        if where == "row":
            name = OLD["family"] if role == "family" else OLD["row"]
            document[table][name] = {"v": value}
        else:
            document["n"] = value
        _write(repo, path, document)

    return edit


@pytest.mark.parametrize("value", [1.0, True])
def test_a_value_that_only_changes_type_is_an_edit(tmp_path, value):
    # review-c 13674 (1): 1 == 1.0 == True in Python, never in a row
    for where, problem in (
        ("row", f"row_edited: {EXAM} {OLD['row']}"),
        ("top", f"row_document_key_changed: {EXAM} n"),
    ):
        repo = tmp_path / where
        repo.mkdir()
        base = _base(repo)
        result = _head(repo, base, _then(_retype(EXAM, where, value)))
        assert problem in result["problems"]


OWN_TRUST = "carbon/scoring/zz_plate_trust.py"


def test_a_new_family_may_not_edit_a_file_already_at_base(tmp_path):
    # review-c 13674 (2): for an id like "pool" the "own" module pool_trust.py is a shared file
    base = _base(tmp_path, extra=(OWN_TRUST,))
    result = _head(tmp_path, base, _family_files)
    assert result["ok"] is False
    assert f"own_file_exists_at_base: {OWN_TRUST}" in result["problems"]


def test_a_registered_family_may_change_its_own_files(tmp_path):
    _base(tmp_path, extra=(OWN_TRUST,))

    def change(repo):
        # the family's row is in BASE: commit it there first, then change only its own module
        document = json.loads((repo / FAMILY_ROWS).read_text())
        document["families"][FAMILY] = {"v": 2}
        _write(repo, FAMILY_ROWS, document)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "family registered")

    change(tmp_path)
    registered = _rev(tmp_path)
    result = _head(
        tmp_path, registered, lambda repo: _write(repo, OWN_TRUST, "TRUST = 2\n")
    )
    assert result["problems"] == [] and result["ok"] is True


OWN_TEST = "tests/cpu/test_zz_plate_family_files.py"


def test_a_family_may_add_a_test_named_for_it(tmp_path):
    # the joint's family files head 011e827f adds tests/cpu/test_ai_chip_cooling_family_files.py
    base = _base(tmp_path)
    result = _head(
        tmp_path, base, _then(lambda repo: _write(repo, OWN_TEST, "A = 1\n"))
    )
    assert result["problems"] == [] and result["ok"] is True
    assert result["files"][OWN_TEST] == "A"


def test_a_family_test_at_base_is_never_edited_even_by_a_registered_family(tmp_path):
    # a family id is a test-name prefix ("pool" -> test_pool_reserved_status.py): it may add, never edit
    _base(tmp_path, extra=(OWN_TEST,))
    document = json.loads((tmp_path / FAMILY_ROWS).read_text())
    document["families"][FAMILY] = {"v": 2}
    _write(tmp_path, FAMILY_ROWS, document)
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "family registered")
    registered = _rev(tmp_path)
    result = _head(tmp_path, registered, lambda repo: _write(repo, OWN_TEST, "A = 2\n"))
    assert result["ok"] is False
    assert f"own_test_exists_at_base: {OWN_TEST}" in result["problems"]


@pytest.mark.parametrize(
    "path",
    [
        "tests/cpu/test_zz_platex.py",
        "tests/cpu/sub/test_zz_plate_x.py",
        "tests/gpu/test_zz_plate_x.py",
        "tests/cpu/test_zz_plate_x.txt",
        "tests/cpu/conftest_zz_plate.py",
    ],
)
def test_a_test_path_not_named_for_the_family_is_shared(tmp_path, path):
    base = _base(tmp_path)
    result = _head(tmp_path, base, _then(lambda repo: _write(repo, path, "A = 1\n")))
    assert f"shared_file_edited: {path}" in result["problems"]


def test_a_symlink_is_refused(tmp_path):
    base = _base(tmp_path)

    def edit(repo):
        (repo / "kits/zz_plate").mkdir(parents=True, exist_ok=True)
        (repo / "kits/zz_plate/link").symlink_to(
            "../../carbon/scoring/shared_reader.py"
        )

    result = _head(tmp_path, base, _then(edit))
    assert "symlink_added: kits/zz_plate/link" in result["problems"]


def test_an_empty_diff_is_not_a_family_head(tmp_path):
    base = _base(tmp_path)
    assert fdc.check(FAMILY, base, base, tmp_path)["problems"] == ["empty_diff"]


def test_the_row_files_are_new_family_s_five_documents():
    assert set(fdc.ROW_FILES) == set(fdc._NF.ROWS.values())
    assert len(fdc.ROW_FILES) == 5
