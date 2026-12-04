"""The hidden-set fingerprint (owner G-LEAD-113: published at open, full set at close; `hidden_set_fingerprint`)."""

from __future__ import annotations

import json

import pytest

from carbon.challenge_kit import hidden_set_fingerprint as hsf

MATERIAL = {
    "sets": [[{"target": "t0", "designs": [[0.5, 1.0]], "raw": [[2.25]]}]],
    "confirmation_sets": [[{"target": "c0", "designs": [[0.25]]}]],
    "in_range_cases": {"cases": [{"inputs": [1.0, 2.0]}]},
    "coverage_plan_sums": "abc  plan.json\n",
    "input_dtype": "<f4",
}


def test_the_fingerprint_is_digests_only_and_binds_every_document():
    published = hsf.fingerprint("x-exam", "1.0", MATERIAL)
    assert set(published) == {
        "schema",
        "challenge",
        "version",
        "documents",
        "fingerprint",
    }
    assert set(published["documents"]) == set(MATERIAL)
    text = json.dumps(published)
    # (quoted where a bare string could also occur inside a hex digest)
    for hidden in ("t0", '"c0"', "2.25", "plan.json", "designs"):
        assert hidden not in text
    # one changed value anywhere moves that document's digest and the fingerprint
    changed = json.loads(json.dumps(MATERIAL))
    changed["sets"][0][0]["raw"][0][0] = 2.5
    other = hsf.fingerprint("x-exam", "1.0", changed)
    assert other["documents"]["sets"] != published["documents"]["sets"]
    assert other["fingerprint"] != published["fingerprint"]
    assert {k: v for k, v in other["documents"].items() if k != "sets"} == {
        k: v for k, v in published["documents"].items() if k != "sets"
    }
    # another exam identity, the same material: another fingerprint
    assert (
        hsf.fingerprint("x-exam", "1.1", MATERIAL)["fingerprint"]
        != published["fingerprint"]
    )
    # key order and JSON spacing never matter
    reordered = json.loads(json.dumps(MATERIAL, sort_keys=False, indent=3))
    assert (
        hsf.fingerprint("x-exam", "1.0", dict(reversed(list(reordered.items()))))
        == published
    )


def test_a_release_checks_each_document_and_reports_what_was_not_released():
    published = hsf.fingerprint("x-exam", "1.0", MATERIAL)
    full = hsf.verify_release(published, json.loads(json.dumps(MATERIAL)))
    assert full["matched"] == sorted(MATERIAL) and full["not_released"] == []
    part = hsf.verify_release(published, {"sets": MATERIAL["sets"]})
    assert part["matched"] == ["sets"] and "confirmation_sets" in part["not_released"]
    tampered = json.loads(json.dumps(MATERIAL))
    tampered["confirmation_sets"][0][0]["designs"][0][0] = 0.26
    with pytest.raises(hsf.FingerprintRefused, match="hidden_set_release_differs"):
        hsf.verify_release(published, tampered)
    with pytest.raises(
        hsf.FingerprintRefused, match="hidden_set_release_unknown_document"
    ):
        hsf.verify_release(published, {"extra": 1})
    forged = {
        **published,
        "documents": {**published["documents"], "sets": "sha256:" + "0" * 64},
    }
    with pytest.raises(hsf.FingerprintRefused, match="hidden_set_fingerprint_differs"):
        hsf.verify_release(forged, {})


@pytest.mark.parametrize(
    "material",
    [{}, None, {"Bad-Name": 1}, {"sets": float("nan")}, {"sets": {1, 2}}],
)
def test_material_it_cannot_hash_canonically_refuses(material):
    with pytest.raises(hsf.FingerprintRefused):
        hsf.fingerprint("x-exam", "1.0", material)


def _cli(tmp_path, released, open_fingerprint):
    return hsf.main(
        [
            "verify",
            "--open-fingerprint",
            open_fingerprint,
            "--published",
            str(tmp_path / "fp.json"),
            "--released",
            str(released),
        ]
    )


def test_the_cli_passes_only_the_complete_set_under_the_open_fingerprint(
    tmp_path, capsys
):
    """review-c 14442 (1): an empty or partial release must not print verified; v2 14444: the open publishes only
    the top fingerprint, so the close check binds the published map to it."""
    published = hsf.fingerprint("x-exam", "1.0", MATERIAL)
    opened = published["fingerprint"]
    (tmp_path / "fp.json").write_text(json.dumps(published))
    released = tmp_path / "released"
    released.mkdir()
    # empty release: incomplete, never verified
    assert _cli(tmp_path, released, opened) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["verified"] is False and out["code"] == "hidden_set_release_incomplete"
    assert out["not_released"] == sorted(MATERIAL)
    # partial release (no sets): incomplete
    for name, value in MATERIAL.items():
        if name != "sets":
            (released / f"{name}.json").write_text(json.dumps(value, indent=2))
    assert _cli(tmp_path, released, opened) == 1
    assert json.loads(capsys.readouterr().out)["not_released"] == ["sets"]
    # the full set: verified
    (released / "sets.json").write_text(json.dumps(MATERIAL["sets"]))
    assert _cli(tmp_path, released, opened) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["verified"] is True and out["complete"] is True
    # a map whose fingerprint is not the one published at the open refuses
    assert _cli(tmp_path, released, "sha256:" + "0" * 64) == 1
    assert json.loads(capsys.readouterr().out) == {
        "code": "hidden_set_fingerprint_is_not_the_one_published_at_open",
        "verified": False,
    }
    # a changed document refuses
    (released / "sets.json").write_text(json.dumps([[]]))
    assert _cli(tmp_path, released, opened) == 1
    assert json.loads(capsys.readouterr().out) == {
        "code": "hidden_set_release_differs",
        "verified": False,
    }
