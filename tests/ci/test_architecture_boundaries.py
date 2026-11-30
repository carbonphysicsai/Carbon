"""Repository hygiene ratchet (owner REPO-SPLIT-OVERNIGHT, Wave 0, 30 Nov 2026).

What exists today is recorded once in `hygiene_baseline.json`; these tests fail only on something NEW:

- a new file under ``Business/`` (business material moves to the private carbon-business repository);
- a new tracked file over 500 KiB, or a new tracked data/binary blob (.npz .gz .jsonl .zip .pt .ckpt);
- a new top-level package under ``carbon/``;
- a new import from a core package (``carbon.level4``, ``carbon.scoring``, ``carbon.development_session``) into a
  challenge package (the dependency must run challenge -> core, never core -> challenge).

Shrinking is always allowed: an entry that no longer exists is fine (tighten the baseline in a later change).
Stdlib only, reads the git index (``git ls-files``) and the source files; it imports no Carbon module.
Run: ``pytest tests/ci/test_architecture_boundaries.py -v --confcutdir=tests/ci``.
"""

from __future__ import annotations

import ast
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASELINE = json.loads(
    Path(__file__).with_name("hygiene_baseline.json").read_text(encoding="utf-8")
)

LARGE_BYTES = 500 * 1024
FORBIDDEN_SUFFIXES = (".npz", ".gz", ".jsonl", ".zip", ".pt", ".ckpt")
CORE_PACKAGES = ("level4", "scoring", "development_session")


def _tracked():
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True
    ).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


def _new(found, recorded):
    return sorted(set(found) - set(recorded))


def test_the_baseline_names_its_rules():
    assert BASELINE["schema"] == "carbon.hygiene-baseline.v1"
    assert BASELINE["large_bytes"] == LARGE_BYTES
    assert tuple(BASELINE["core_packages"]) == CORE_PACKAGES
    assert BASELINE["challenge_packages"], "no challenge packages: nothing is tested"


def test_no_new_business_files():
    found = [p for p in _tracked() if p.startswith("Business/")]
    assert not _new(found, BASELINE["business_files"])


def test_no_new_large_files():
    found = [
        p
        for p in _tracked()
        if (ROOT / p).is_file() and (ROOT / p).stat().st_size > LARGE_BYTES
    ]
    assert not _new(found, BASELINE["large_files"])


def test_no_new_data_or_binary_blobs():
    found = [p for p in _tracked() if p.lower().endswith(FORBIDDEN_SUFFIXES)]
    assert not _new(found, BASELINE["blob_files"])


def test_no_new_top_level_carbon_packages():
    found = {
        p.split("/")[1]
        for p in _tracked()
        if p.startswith("carbon/") and p.count("/") >= 2
    }
    assert not _new(found, BASELINE["carbon_packages"])


def _absolute(module, level, path):
    if not level:
        return module or ""
    parts = Path(path).with_suffix("").parts
    base = parts[: len(parts) - level]
    return ".".join(base + ((module,) if module else ()))


def _challenge_imports(path, challenges):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"), filename=path)
    hits = set()
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            module = _absolute(node.module, node.level, path)
            names = [module] + [f"{module}.{alias.name}" for alias in node.names]
        for name in names:
            parts = name.split(".")
            if len(parts) >= 2 and parts[0] == "carbon" and parts[1] in challenges:
                hits.add(f"{path}::carbon.{parts[1]}")
    return hits


def test_no_new_core_to_challenge_imports():
    challenges = set(BASELINE["challenge_packages"])
    found = set()
    for path in _tracked():
        parts = path.split("/")
        core = len(parts) >= 3 and parts[0] == "carbon" and parts[1] in CORE_PACKAGES
        if core and path.endswith(".py"):
            found |= _challenge_imports(path, challenges)
    assert not _new(found, BASELINE["core_to_challenge_imports"])
