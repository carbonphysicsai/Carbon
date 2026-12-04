"""`published_exam.install_constants` switches which pool-constants file a grading module reads, so only tests and
rehearsals may call it: a door reads its own checkout file (review-c 9760; the judge-authority line of door-code 9501).
"""

from __future__ import annotations

from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[2]
DEFINED_IN = REPOSITORY / "carbon" / "challenge_registry" / "published_exam.py"


def test_no_carbon_or_scripts_module_calls_install_constants():
    callers = []
    for top in ("carbon", "scripts"):
        for path in sorted((REPOSITORY / top).rglob("*.py")):
            if path == DEFINED_IN:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            if "install_constants(" in text:
                callers.append(str(path.relative_to(REPOSITORY)))
    assert callers == []


def test_it_is_defined_once_where_it_is_read():
    text = DEFINED_IN.read_text(encoding="utf-8")
    assert text.count("def install_constants(") == 1
