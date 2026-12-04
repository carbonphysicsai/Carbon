"""The diff rule of a family head: it adds a family by its rows and its own files only, and edits no shared file (MULTI-EXAM).

    python -I -B scripts/dev/family_diff_check.py --family ID [--repo ROOT] BASE HEAD

Reads ``git diff BASE HEAD`` of ROOT (no checkout, nothing written) and allows exactly:
- the five row documents of ``new_family.ROWS``, where every row BASE holds is kept byte-for-byte as JSON, every other
  top-level key is unchanged, and each added row is the family's own (``ID`` in the family table, ``"ID <version>"`` in
  every other table);
- added or changed files under ``kits/<id_>/`` and the family modules ``carbon/scoring/<id_>_pool.py`` and
  ``carbon/scoring/<id_>_trust.py`` (``<id_>`` is ID with ``-`` as ``_``);
- an ADDED test file named for the family, ``tests/cpu/test_<id_>.py`` or ``tests/cpu/test_<id_>_*.py`` (never an edit
  of a file at BASE, so a family id cannot reach a shared test by its prefix).
Anything else (a shared code or test file, a deleted or renamed file, a symlink, another family's row, an edited row) is
a problem. JSON values compare by canonical text, so 1, 1.0 and true differ. When BASE's family table has no row for ID,
every own file must be new (status A): an id such as ``pool`` or ``self`` cannot edit a shared ``pool_trust.py``.
It prints one JSON line ``{ok, family, files, problems}`` and exits 0 only when there is no problem. It decides nothing
about the family itself: ``new_family.py check`` and the conformance test do that.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent


def _new_family():
    spec = importlib.util.spec_from_file_location("new_family", _HERE / "new_family.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_NF = _new_family()
#: path -> (role, table key) of each row document, from the one place that names them.
ROW_FILES = {path: (role, _NF._TABLE[role]) for role, path in _NF.ROWS.items()}


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout


def _document(root: Path, rev: str, path: str):
    return json.loads(_git(root, "show", f"{rev}:{path}"))


def _own_files(family: str) -> tuple:
    stem = family.replace("-", "_")
    return (
        f"kits/{stem}/",
        (f"carbon/scoring/{stem}_pool.py", f"carbon/scoring/{stem}_trust.py"),
    )


def _own_test(family: str, path: str) -> bool:
    """Whether ``path`` is a test file named for the family: ``tests/cpu/test_<id_>.py`` or ``tests/cpu/test_<id_>_*.py``,
    one level down. It may only be ADDED (status A), whatever the base holds: a family named like a shared test's prefix
    (``pool``, ``multi-exam``) can add its own test but never edit ``test_pool_reserved_status.py`` or another file at base.
    """
    stem = family.replace("-", "_")
    name = path.removeprefix("tests/cpu/")
    return (
        name != path
        and "/" not in name
        and (name == f"test_{stem}.py" or name.startswith(f"test_{stem}_"))
        and name.endswith(".py")
    )


def _same(a, b) -> bool:
    """JSON equality by canonical text: 1, 1.0 and true are three different values here (``==`` says they are one)."""
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def _row_problems(root, base, head, path, family) -> list:
    role, table = ROW_FILES[path]
    before, after = _document(root, base, path), _document(root, head, path)
    problems = []
    for key in sorted((set(before) | set(after)) - {table}):
        if (key in before) != (key in after) or not _same(
            before.get(key), after.get(key)
        ):
            problems.append(f"row_document_key_changed: {path} {key}")
    old, new = before.get(table, {}), after.get(table, {})
    if type(old) is not dict or type(new) is not dict:
        return problems + [f"row_table_not_an_object: {path} {table}"]
    for name in sorted(old):
        if name not in new:
            problems.append(f"row_removed: {path} {name}")
        elif not _same(old[name], new[name]):
            problems.append(f"row_edited: {path} {name}")
    for name in sorted(set(new) - set(old)):
        owner = name if role == "family" else name.split(" ", 1)[0]
        whole = name == family if role == "family" else len(name.split(" ")) == 2
        if owner != family or not whole:
            problems.append(f"row_not_the_family_s: {path} {name}")
    return problems


def _is_new_family(root, base, family) -> bool:
    """True when BASE's family table has no row for ``family``: then its own files must all be new (status A), so an id
    such as ``self`` or ``pool`` cannot reach a shared ``self_trust.py`` or ``pool_trust.py`` as an "own" module.
    """
    path = _NF.ROWS["family"]
    return family not in _document(root, base, path).get(_NF._TABLE["family"], {})


def check(family: str, base: str, head: str, root: Path) -> dict:
    kit_dir, modules = _own_files(family)
    new_family = _is_new_family(root, base, family)
    lines = _git(root, "diff", "--no-renames", "--raw", base, head)
    files, problems = {}, []
    for line in lines.splitlines():
        meta, path = line.split("\t", 1)
        new_mode, status = meta.split()[1], meta.split()[4]
        files[path] = status
        if status not in ("A", "M"):
            problems.append(f"file_not_added_or_changed: {status} {path}")
        elif new_mode == "120000":
            problems.append(f"symlink_added: {path}")
        elif path in ROW_FILES:
            if status == "A":
                problems.append(f"row_document_created: {path}")
            else:
                problems.extend(_row_problems(root, base, head, path, family))
        elif _own_test(family, path):
            if status != "A":
                problems.append(f"own_test_exists_at_base: {path}")
        elif not (path.startswith(kit_dir) or path in modules):
            problems.append(f"shared_file_edited: {path}")
        elif new_family and status != "A":
            problems.append(f"own_file_exists_at_base: {path}")
    if not files:
        problems.append("empty_diff")
    return {"ok": not problems, "family": family, "files": files, "problems": problems}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--family", required=True)
    parser.add_argument("--repo", default=str(_HERE.parents[1]))
    parser.add_argument("base")
    parser.add_argument("head")
    arguments = parser.parse_args(argv)
    result = check(
        arguments.family, arguments.base, arguments.head, Path(arguments.repo)
    )
    print(json.dumps(result, sort_keys=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
