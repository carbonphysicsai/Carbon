"""A miner whose graph breaks a physics law is told WHICH law, through the public client only (option B, v2).

The code lives in ``carbon/development_session/law_explain_v3.py`` and the submit script; nothing under
``carbon/jax_exam_v3`` is added or edited, so no exam's door source identity moves.

Runs the real local preflight command on a kit for the live Cycloidal exam:
- the unchanged starter kit passes and names no law;
- the same kit with one response inverted (a stiffer housing LOWERS the torsional stiffness) is refused, and the
  report names ``cycloidal10_housing_stiffness_torsion_law`` with its plain sentence, in text and in ``--json``.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

from carbon.development_session import law_explain_v3 as lx

ROOT = Path(__file__).resolve().parents[2]
KIT = ROOT / "kits" / "cycloidal-template-1.0"
CHALLENGE, VERSION = "cycloidal-gear-tooth-elastohydrodynamic-contact", "1.0"
GOOD_TERM = "(xp[15] * k_tooth) / (c[6] * xp[15] + k_tooth + c[7]),"
BAD_TERM = "c[2] / (xp[15] + c[7]),"


def _preflight(kit: Path, *extra: str) -> int:
    return lx.main(
        [
            "preflight",
            "--challenge",
            CHALLENGE,
            "--version",
            VERSION,
            "--kit",
            str(kit),
            "--spec-dir",
            str(ROOT / "kits"),
            *extra,
        ]
    )


@pytest.fixture(scope="module")
def broken_kit(tmp_path_factory) -> Path:
    dst = tmp_path_factory.mktemp("cyc_broken_kit") / "kit"
    shutil.copytree(KIT, dst)
    src = (dst / "recipe_v3.py").read_text(encoding="utf-8")
    assert src.count(GOOD_TERM) == 1, "starter kit changed; update this test's anchor"
    (dst / "recipe_v3.py").write_text(
        src.replace(GOOD_TERM, BAD_TERM), encoding="utf-8"
    )
    return dst


def test_starter_kit_passes_and_names_no_law(capsys):
    assert _preflight(KIT, "--json") == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["ok"] is True
    assert rep["laws"]["passed"] is True
    assert "law" not in rep["laws"]


def test_broken_law_is_named_in_the_text_report(broken_kit, capsys):
    assert _preflight(broken_kit) == 2
    out = capsys.readouterr().out
    assert "FAIL" in out and "v3_refused" in out
    assert "Law:     cycloidal10_housing_stiffness_torsion_law" in out
    assert "A stiffer housing must raise the torsional stiffness" in out


def test_broken_law_is_named_in_the_json_report(broken_kit, capsys):
    assert _preflight(broken_kit, "--json") == 2
    rep = json.loads(capsys.readouterr().out)
    assert rep["ok"] is False
    assert rep["laws"]["error"] == "v3_refused"
    assert rep["laws"]["law"] == "cycloidal10_housing_stiffness_torsion_law"


def test_every_cycloidal_law_the_plugin_can_raise_has_a_plain_row():
    plugin = ROOT / "carbon" / "scoring" / "v3_plugins" / "cycloidal_1_0_v3.py"
    raised = set(re.findall(r'"(cycloidal10_[a-z_]+)"', plugin.read_text("utf-8")))
    assert raised, "no law names found in the plugin"
    assert raised <= set(lx.LAW_ROWS), sorted(raised - set(lx.LAW_ROWS))


def test_unknown_law_still_prints_its_name():
    lines = lx.law_lines("someexam10_new_law")
    assert any("someexam10_new_law" in x for x in lines)
    assert not any(x.startswith("  Meaning:") for x in lines)


def _submit_args(kit: Path | None):
    import argparse

    return argparse.Namespace(challenge=CHALLENGE, version=VERSION, kit=kit)


def test_submit_script_names_the_law_after_a_bare_door_refusal(broken_kit, capsys):
    from scripts import submit_v3_mainnet as sub

    sub._print_law_name("v3_refused", _submit_args(broken_kit))
    err = capsys.readouterr().err
    assert "Law:     cycloidal10_housing_stiffness_torsion_law" in err
    assert "A stiffer housing must raise the torsional stiffness" in err
    assert "law_explain_v3 preflight" in err


def test_submit_script_prints_nothing_for_other_refusals_or_no_kit(broken_kit, capsys):
    from scripts import submit_v3_mainnet as sub

    sub._print_law_name("v3_forward_latency_exceeded", _submit_args(broken_kit))
    sub._print_law_name("v3_refused", _submit_args(None))
    assert capsys.readouterr().err == ""


def test_submit_script_says_so_when_the_local_check_does_not_reproduce(capsys):
    from scripts import submit_v3_mainnet as sub

    sub._print_law_name("v3_refused", _submit_args(KIT))
    err = capsys.readouterr().err
    assert "did not reproduce a law failure" in err
    assert "Law:" not in err


def test_nothing_under_jax_exam_v3_mentions_the_law_helper():
    """The door source identity hashes every ``carbon/jax_exam_v3/*.py``; the helper must stay outside it."""
    folder = ROOT / "carbon" / "jax_exam_v3"
    assert not list(folder.glob("*law_explain*"))
    assert all(
        "law_explain" not in p.read_text(encoding="utf-8") for p in folder.glob("*.py")
    )
    assert Path(lx.__file__).resolve().parent.name == "development_session"
