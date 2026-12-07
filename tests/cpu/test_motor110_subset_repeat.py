"""The row-check repeat of the relaunch pool versions (`pool_subset_repeat`; owner hot fixes REMOVE-REPEAT-PASSES-HOTFIX-NOW
and SAME-TINY-CHECK-ALL-3, 7 Dec 2026): no full-bank pair; each version's repeat answers are its registered row check's
fresh keyed re-check, read by its own repeat gate (Motor's), so a cheat on a re-checked row is still caught.
"""

from __future__ import annotations

import hashlib
import inspect
import json
from pathlib import Path

import pytest

from carbon.scoring import motor19_pool_only, physical_dual_pack, pool_menu
from carbon.scoring import pool_subset_repeat as pool

ROOT = Path(__file__).resolve().parents[2]
MOTOR = "electric-motor-magnetics"
RB, COOLING = "f08-ribbed-bracket", "ai-chip-cooling"
ROUTED = {(MOTOR, "1.10"), (RB, "2.1"), (COOLING, "1.1")}


class Refused(Exception):
    pass


def _sha(raw):
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _side(positions, outputs):
    return pool_menu.rowcheck_side_file(positions, outputs)


def _answer(scale=1.0):
    """One whole, finite 1.9 row (246 wide): positive torque and smooth other slices."""
    from carbon.motor import row19

    return [scale * (1.0 + 0.01 * (k % 60)) for k in range(row19.WIDTH)]


# -- the versions and their registration --------------------------------------------------------------------------------


def test_exactly_the_three_relaunch_pool_versions_are_routed():
    assert pool.VERSIONS == ROUTED
    for challenge, version in (
        (MOTOR, "1.8"),
        (MOTOR, "1.9"),
        (RB, "2.0"),
        (COOLING, "1.0"),
    ):
        assert not pool.is_routed_version(challenge, version)


def test_every_routed_version_registers_a_row_check():
    """The repeat IS the row check: a routed version without one could never be graded."""
    constants = ROOT / "scripts" / "validator_host_classes" / "pool_constants.json"
    versions = json.loads(constants.read_text(encoding="utf-8"))["versions"]
    for challenge, version in sorted(ROUTED):
        rule = versions[f"{challenge} {version}"]["row_check"]
        assert type(rule["subset"]) is int and rule["subset"] > 0


def test_the_module_is_in_no_producer_digest_and_the_motor_overlay_pin_holds():
    """No sealed pack moves: this module is in no producer identity, and Motor 1.10's overlay-pinned producer module is
    byte for byte as sealed."""
    from carbon.challenge_kit import version_overlay

    assert "pool_subset_repeat.py" not in physical_dual_pack._SHARED_FILES
    # a producer identity names its files by file name (``FILES``): no module names this one
    naming = {
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "carbon").rglob("*.py")
        if path.name != "pool_subset_repeat.py"
        and "pool_subset_repeat.py" in path.read_text(encoding="utf-8")
    }
    assert naming == set()
    overlay = ROOT / "scripts" / "validator_host_classes" / "version_overlay.json"
    dispatch = json.loads(overlay.read_text(encoding="utf-8"))["versions"][
        f"{MOTOR} 1.10"
    ]["dispatch"]
    assert dispatch["module"] == motor19_pool_only.__name__
    assert dispatch["sha256"] == version_overlay._file_sha256(
        Path(motor19_pool_only.__file__)
    )
    assert "pool_subset_repeat.py" not in motor19_pool_only.FILES


# -- the twins from the row check ---------------------------------------------------------------------------------------


def test_the_twins_are_the_fresh_answers_on_re_checked_rows_and_none_elsewhere():
    fresh = [_answer(2.0), _answer(3.0)]
    twins = pool.rowcheck_twins(_side([4, 1], fresh), 6, Refused)
    assert twins == [None, tuple(fresh[1]), None, None, tuple(fresh[0]), None]


@pytest.mark.parametrize(
    "staged, code",
    [
        (None, "rowcheck_not_staged"),
        (lambda *_: [], "rowcheck_not_staged"),
        (b"{}", "menu_rowcheck_side_file_invalid"),
        (_side([], []), "rowcheck_positions"),
        (_side([1, 1], [[1.0], [1.0]]), "rowcheck_positions"),
        (_side([6], [[1.0]]), "rowcheck_positions"),
    ],
)
def test_a_missing_or_malformed_row_check_is_carbons_gap(staged, code):
    with pytest.raises(Refused) as caught:
        pool.rowcheck_twins(staged, 6, Refused)
    assert str(caught.value) == "dual_repeat_evidence_unavailable:" + code


def test_the_measure_receives_the_twin_rows_twice_and_nothing_else_changes():
    seen = {}

    class Adapter:
        class Refused(ValueError):
            pass

        @staticmethod
        def measure(**kwargs):
            seen.update(kwargs)
            return {"gates": {}}

    outputs = [_answer(), _answer(2.0)]
    fresh = tuple(_answer(2.0))
    pool.measure_pool_subset(Adapter, outputs=outputs, twins=[None, fresh], x=1)
    assert seen["outputs"] is outputs
    assert seen["repeats"] == [[outputs[0], list(fresh)], [outputs[0], list(fresh)]]
    assert seen["x"] == 1
    with pytest.raises(Adapter.Refused):
        pool.measure_pool_subset(Adapter, outputs=outputs, twins=[None])


# -- Motor's repeat gate on the row check's answers ---------------------------------------------------------------------


def _gate_fails(graded, twin):
    repeat = pool.twin_rows([graded], [twin])
    return motor19_pool_only.RepeatGate.failed(None, graded, [repeat[0], repeat[0]])


def test_an_honest_model_passes_and_an_unchecked_row_compares_with_itself():
    honest = _answer()
    assert not _gate_fails(honest, tuple(honest))
    assert not _gate_fails(honest, None)


def test_a_model_that_answers_a_re_checked_row_differently_is_caught():
    graded = _answer()
    cheat = list(graded)
    cheat[5] *= 1.001  # a torque value well beyond the gate's 32 float32 ulp
    assert _gate_fails(graded, tuple(cheat))


@pytest.mark.parametrize("fresh", [(), (float("nan"),) * 246, tuple(_answer()[:240])])
def test_a_malformed_or_non_finite_fresh_answer_fails_the_gate(fresh):
    assert _gate_fails(_answer(), fresh)


# -- the door -----------------------------------------------------------------------------------------------------------


def test_the_door_start_up_line_names_the_module_and_needs_no_key():
    from carbon.challenge_validator import lean_recipe_retention as retention

    module = Path(pool.__file__).read_bytes().replace(b"\r\n", b"\n")
    for challenge, version in sorted(ROUTED):
        assert retention.subset_repeat_serve_check(
            challenge, version, speed_key=None
        ) == {
            "challenge": challenge,
            "version": version,
            "rowcheck_repeat": True,
            "repeat_module_sha256": _sha(module),
        }
    assert retention.subset_repeat_serve_check(MOTOR, "1.9", speed_key=None) is None


def test_a_routed_grade_runs_no_pair_and_needs_its_row_check():
    from carbon.challenge_validator import lean_recipe_retention as retention

    class Door:
        challenge_id, challenge_version = RB, "2.1"

    class Older:
        challenge_id, challenge_version = RB, "2.0"

    assert retention._rowcheck_repeat_version(Door)
    assert not retention._rowcheck_repeat_version(Older)
    source = inspect.getsource(retention)
    assert (
        "if not rowcheck_repeat:\n            pair_raw = (_subset_repeat_raw" in source
    )
    assert 'raise RetentionUnavailable("rowcheck_repeat_unavailable")' in source
    # the row check runs before the producer reads it
    assert source.index("menu_rowcheck = _menu_rowcheck_raw(") < source.index(
        'raise RetentionUnavailable("rowcheck_repeat_unavailable")'
    )


def test_a_pair_beside_the_row_check_repeat_is_refused():
    source = inspect.getsource(pool._inputs)
    assert 'raise refused("rowcheck_repeat_has_no_pair")' in source
    assert "rowcheck_twins(_staged_rowcheck(), n, refused)" in source


#: sha256 of carbon/scoring/pool_subset_repeat.py read with LF line ends (v2, 7 Dec 2026): the module is in no producer
#: digest, so this pin is what makes a changed repeat procedure fail a test before any land (re-pin with a v2 read).
MODULE_SHA256 = (
    "sha256:b1bb13ccc8c3bd5b0e3d12f96a7abd7f5ae6fd745fd15a5b1d96561ba3a50003"
)


def test_the_repeat_module_bytes_are_pinned():
    module = Path(pool.__file__).read_bytes().replace(b"\r\n", b"\n")
    assert _sha(module) == MODULE_SHA256
