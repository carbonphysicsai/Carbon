"""The versions the committed exam registry registers by rows, read from the file itself (never through the code under
test), so a test can assert a property over whatever is registered instead of naming one exam (MULTI-EXAM G3).
"""

from __future__ import annotations

import json
from pathlib import Path

from carbon.challenge_registry import exam_registry

_FILE = Path(exam_registry.__file__).with_name("exam_registry.json")


def committed_exams() -> dict:
    """``{"challenge version": row}`` of the committed exam registry."""
    return json.loads(_FILE.read_bytes())["exams"]


def served_exams() -> dict:
    """`committed_exams` as this process serves them: a version the stand-in table lists is absent off an explicitly
    testnet door (path C, v2 16798), by the code's ONE predicate `standin_rows.absent`, never a second list.
    """
    from carbon.challenge_kit import standin_rows

    return {
        name: row
        for name, row in committed_exams().items()
        if not standin_rows.absent(*name.split())
    }


def row_versions() -> frozenset:
    """``{"challenge version"}`` of every version a served build row registers (RB 2.0 is one; a path C stand-in-only
    version is one only on an explicitly testnet door, `served_exams`).
    """
    return frozenset(k for k, row in served_exams().items() if "build" in row)


def committed_row_versions() -> frozenset:
    """``{"challenge version"}`` of every version a COMMITTED build row registers, on every network: for a test that
    reads another committed file (pool_constants) as written.
    """
    return frozenset(k for k, row in committed_exams().items() if "build" in row)


_FAMILIES = (
    Path(__file__).resolve().parents[2]
    / "scripts"
    / "validator_host_classes"
    / "family_registry.json"
)


def committed_families() -> dict:
    """``{family: row}`` of the committed family registry, read from the file."""
    return json.loads(_FAMILIES.read_bytes())["families"]


def served_families() -> dict:
    """`committed_families` as this process serves them: a family every committed version of which is a path C
    stand-in-only version is absent off an explicitly testnet door (`standin_rows.family_absent`, v2 16798).
    """
    from carbon.challenge_kit import standin_rows

    versions = {}
    for name in _overlay_versions():
        challenge, _, version = name.partition(" ")
        versions.setdefault(challenge, []).append(version)
    return {
        name: row
        for name, row in committed_families().items()
        if not standin_rows.family_absent(name, versions.get(name, ()))
    }


def served_version(key) -> bool:
    """Whether ``(challenge, version)`` is served here: a row-served path C stand-in-only version (its committed exam
    row carries a build row) is not, off an explicitly testnet door; a code-served one (Motor 1.9) is still in the
    code's tables and keeps its own off-testnet branch in each test.
    """
    from carbon.challenge_kit import standin_rows

    name = " ".join(key)
    return not (
        standin_rows.absent(*key) and "build" in committed_exams().get(name, {})
    )


_OVERLAY = _FAMILIES.with_name("version_overlay.json")


def _overlay_versions() -> list:
    return list(json.loads(_OVERLAY.read_bytes())["versions"])


def without_committed_families(monkeypatch) -> None:
    """For a test of its own synthetic family rows: the shared tables hold the code's own entries alone (every committed
    family removed), no family is installed, and the grade's batch functions are the code's own (a committed family's
    grader wraps them at import). Everything is restored after the test.
    """
    from carbon.challenge_kit import family_registry, version_overlay
    from carbon.scoring import (
        copy_derivation,
        family_graders,
        physical_adapters,
        pool_version,
        sealed_batch_source,
    )

    names = set(committed_families())
    for module, name in (
        (pool_version, "KINDS"),
        (copy_derivation, "OPAQUE_BY_CHALLENGE"),
        (version_overlay, "SEALED_TARGET"),
        (physical_adapters, "_REGISTERED"),
    ):
        table = getattr(module, name)
        monkeypatch.setattr(
            module, name, {k: v for k, v in table.items() if k not in names}
        )
    for function, original in dict(family_graders._ORIGINAL).items():
        monkeypatch.setattr(sealed_batch_source, function, original)
    monkeypatch.setattr(family_registry, "_INSTALLED", {})
    monkeypatch.setattr(family_registry, "_REFUSED", {})
    monkeypatch.setattr(family_graders, "_SERVED", {})
    monkeypatch.setattr(family_graders, "_ORIGINAL", {})


def pending_challenges() -> frozenset:
    """The Challenges a committed entry row lists as launch pending readiness."""
    return frozenset(
        key.split()[0]
        for key, row in served_exams().items()
        if row.get("entry", {}).get("portfolio") == "launch_pending_readiness"
    )


_ROOT = Path(__file__).resolve().parents[2]


def _named_json(block) -> dict:
    return json.loads((_ROOT / block["path"]).read_bytes())


def published_parts_versions() -> frozenset:
    """``{(challenge, version)}`` whose committed published file is of the accuracy-parts kind, read from that file."""
    return frozenset(
        tuple(key.split())
        for key, row in served_exams().items()
        if "published" in row
        and _named_json(row["published"]).get("kind") == "accuracy_parts"
    )


def synthetic_versions() -> frozenset:
    """``{(challenge, version)}`` of the row families whose pinned facts declare themselves synthetic."""
    return frozenset(
        tuple(key.split())
        for key, row in committed_exams().items()
        if "facts" in row.get("build", {})
        and _named_json(row["build"]["facts"])["scope"].startswith("PUBLIC_SYNTHETIC_")
    )
