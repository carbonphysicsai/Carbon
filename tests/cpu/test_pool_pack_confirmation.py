"""pool_pack.py ``build --confirmation-dir`` (owner CROWN-CONFIRMATION-SET; door-code 10070 piece 2): a version whose pool
row registers a confirmation set carries its sealed sets in the pack material, hashed to the registered ``sets_sha256``.

Claims:
1. A version with no registered confirmation builds as before, and refuses a confirmation directory.
2. A version with one refuses a build without the directory.
3. The directory's groups enter the material only when they hash to the registered ``sets_sha256``; any other groups
   refuse.

The registry and the set-directory reader are stood in (both have their own tests); every value is a SYNTHETIC fixture.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from carbon.scoring import pool_version

ROOT = Path(__file__).resolve().parents[2]
GROUPS = [[{"stand_in": "confirmation-document"}]]
MATERIAL = {"input_dtype": "<f8", "sets": [[{"stand_in": "open-document"}]]}


def _pool_pack():
    spec = importlib.util.spec_from_file_location(
        "pool_pack_confirmation_under_test",
        ROOT / "scripts/dev/sealed_exam/pool_pack.py",
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def registry(monkeypatch):
    state = {"rule": None, "asked": []}
    monkeypatch.setattr(
        pool_version,
        "registered_policies",
        lambda challenge, version: SimpleNamespace(confirmation=state["rule"]),
    )
    monkeypatch.setitem(pool_version.KINDS, "zz-family", "synthetic")

    def from_dir(path, **kwargs):
        state["asked"].append((path, kwargs))
        return {"sets": GROUPS}

    monkeypatch.setattr(pool_version, "material_from_set_dir", from_dir)
    monkeypatch.setattr(pool_version, "check_material", lambda material: material)
    monkeypatch.setattr(pool_version, "confirmation_sets", lambda material, rule: ())
    return state


def _call(confirmation_dir):
    return _pool_pack()._with_confirmation(
        "zz-family", "1.0", dict(MATERIAL), confirmation_dir
    )


def test_a_version_with_no_confirmation_builds_as_before(registry):
    assert _call(None) == MATERIAL
    with pytest.raises(SystemExit, match="registers no confirmation"):
        _call(Path("/custody/confirmation"))


def test_a_version_with_one_needs_the_directory(registry):
    registry["rule"] = {"sets_sha256": pool_version.confirmation_sets_sha256(GROUPS)}
    with pytest.raises(SystemExit, match="give --confirmation-dir"):
        _call(None)


def test_the_registered_sets_enter_the_material(registry):
    registry["rule"] = {"sets_sha256": pool_version.confirmation_sets_sha256(GROUPS)}
    material = _call(Path("/custody/confirmation"))
    assert material[pool_version.CONFIRMATION_SETS] == GROUPS
    assert material["sets"] == MATERIAL["sets"]
    ((path, kwargs),) = registry["asked"]
    assert path == Path("/custody/confirmation")
    assert kwargs["input_dtype"] == "<f8" and kwargs["kind"] == "synthetic"


def test_other_sets_refuse(registry):
    registry["rule"] = {"sets_sha256": "0" * 64}
    with pytest.raises(SystemExit, match="not the registered ones"):
        _call(Path("/custody/confirmation"))


def test_the_cli_and_the_record_name_it():
    source = (ROOT / "scripts/dev/sealed_exam/pool_pack.py").read_text(encoding="utf-8")
    assert '"--confirmation-dir"' in source
    assert "confirmation_dir=args.confirmation_dir" in source
    assert '"confirmation_sets_sha256": (' in source
