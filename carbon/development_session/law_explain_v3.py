"""Name the physics law behind a bare ``v3_refused`` or ``v3_nonfinite_output`` refusal (public client only).

The door and the worker only ever pass the refusal *code* back, so a miner whose graph breaks one of an exam's
physics laws reads ``v3_refused`` and nothing about which law. The exam's own law check is public code in this
repository and it already names the law in ``ContractV3Refused.detail``; this module runs that same public check
on the miner's own kit, on the miner's own machine, and prints the name with one plain sentence.

Nothing here talks to a door, reads a seal, or touches a pinned worker file. It lives outside ``carbon/jax_exam_v3``
on purpose: every file in that folder is part of each exam's door source identity, so adding or editing one there
would move every exam. It never changes a verdict: it only explains the one the miner already has. When an exam
has no row below, the law name itself is still printed.

Local command (same arguments as ``python -m carbon.jax_exam_v3.cli preflight``)::

    python -m carbon.development_session.law_explain_v3 preflight --challenge ID --version V --kit DIR \\
        --spec-dir kits [--seed N] [--json]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from carbon.jax_exam_v3.contract_v3 import ComponentSpec, ContractV3Refused

#: The two refusal codes whose cause is "which law", never printed by the door.
LAW_REFUSAL_CODES: tuple[str, ...] = ("v3_refused", "v3_nonfinite_output")

_PROBE_NOTE = (
    "The check moves one input at a time from a base design and compares the outputs; "
    "it names the first law that failed on at least one of those public probe designs."
)

#: One plain sentence per law, keyed by the exact detail string the exam plugin raises. A law without a row still
#: prints its name (see ``law_lines``), so a new exam needs no row here to be covered.
LAW_ROWS: dict[str, str] = {
    "cycloidal10_nonfinite": (
        "The model returned a NaN, an infinity, or the wrong number of outputs on a probe design."
    ),
    "cycloidal10_positivity_bounds": (
        "A quantity that must stay above zero (pressure, film thickness, lambda ratio, subsurface shear, "
        "fatigue life, shock margin, torque ripple, stiffness, churning loss, ring strain or mesh "
        "acceleration) was zero or negative on a probe design."
    ),
    "cycloidal10_asperity_fraction_bounds": (
        "The asperity load share must stay strictly between 0 and 1; it did not on a probe design."
    ),
    "cycloidal10_temperature_bounds": (
        "The flash temperature must stay above the housing bulk temperature, and the flash and two pin "
        "flange temperatures must stay above 20 C; one of them did not on a probe design."
    ),
    "cycloidal10_torque_fatigue_shock_law": (
        "More transmitted torque must raise the peak pressure, subsurface shear, flash temperature and "
        "drive-flange temperature, and lower the fatigue life and shock margin. One of these went the "
        "wrong way."
    ),
    "cycloidal10_shock_overload_law": (
        "A higher shock overload factor must raise the peak pressure, subsurface shear, flash temperature "
        "and drive-flange temperature, and lower the fatigue life and shock margin. One went the wrong way."
    ),
    "cycloidal10_speed_entrainment_ehd_law": (
        "A higher input speed must thicken the film and raise the lambda ratio, and lower the asperity "
        "share. One went the wrong way."
    ),
    "cycloidal10_viscosity_film_ehd_law": (
        "A higher lubricant viscosity must thicken the film and raise the lambda ratio, and lower the "
        "asperity share. One went the wrong way."
    ),
    "cycloidal10_roughness_mixed_lubrication_law": (
        "A rougher surface must lower the lambda ratio and the fatigue life, and raise the asperity share. "
        "One went the wrong way."
    ),
    "cycloidal10_meniscus_starvation_law": (
        "A fuller inlet meniscus must thicken the film, raise the lambda ratio, and lower both the asperity "
        "share and the flash temperature. One went the wrong way."
    ),
    "cycloidal10_housing_bulk_thermal_law": (
        "A hotter housing must raise the pin-flange and flash temperatures and thin the film. One went the "
        "wrong way."
    ),
    "cycloidal10_overturning_tilt_edge_law": (
        "More overturning tilt must raise the peak pressure and the subsurface shear. One went the wrong way."
    ),
    "cycloidal10_pin_pitch_error_ripple_law": (
        "A larger pin pitch error must raise the torque ripple; it did not."
    ),
    "cycloidal10_housing_stiffness_torsion_law": (
        "A stiffer housing must raise the torsional stiffness; it did not."
    ),
}


def law_row(detail: str) -> str:
    """The plain sentence for ``detail``, or an empty string when the exam has no row for it yet."""
    return LAW_ROWS.get(detail, "")


def find_law_failure(
    spec: Any, kit: Path | str, *, seed: int = 0
) -> ContractV3Refused | None:
    """Run the exam's public law check on the miner's kit and return the refusal it raises, if any.

    Same training data, seed and probe designs as the public preflight, so it reproduces the preflight's own
    law verdict. Returns ``None`` when the laws pass, when the kit cannot be trained or loaded (preflight already
    reports that), or for an exam shape this helper does not cover (it covers component exams).
    """
    if not isinstance(spec, ComponentSpec) or spec.law_check is None:
        return None
    from carbon.jax_exam_v3 import auditor_v3 as _a
    from carbon.jax_exam_v3 import contract_v3 as _c
    from carbon.jax_exam_v3 import trainer_v3 as _t
    from carbon.jax_exam_v3.registry_v3 import default_train_data

    try:
        recipe = _c.load_recipe(kit)
        train_inputs, train_targets, sigma_floor = default_train_data(spec)
        model = _t.train_v3(
            spec,
            recipe,
            train_inputs,
            train_targets,
            seed=seed,
            sigma_floor=sigma_floor,
        )
    except (ContractV3Refused, ValueError, TypeError, RuntimeError, OSError):
        return None
    try:
        _a.audit_laws_only(spec, model, train_inputs)
    except ContractV3Refused as exc:
        return exc
    return None


def law_lines(detail: str) -> list[str]:
    """Plain terminal lines naming the law ``detail`` (the string a refusal carries)."""
    lines = [f"  Law:     {detail or '(no law name given)'}"]
    row = law_row(detail)
    if row:
        lines.append(f"  Meaning: {row}")
    lines.append(f"  Note:    {_PROBE_NOTE}")
    return lines


def main(argv: list[str] | None = None) -> int:
    """``preflight``: the public preflight report, plus the law name when the law verdict is a bare code."""
    p = argparse.ArgumentParser(
        prog="python -m carbon.development_session.law_explain_v3"
    )
    sub = p.add_subparsers(dest="cmd", required=True)
    pf = sub.add_parser("preflight")
    pf.add_argument("--challenge", required=True)
    pf.add_argument("--version", required=True)
    pf.add_argument("--kit", required=True, type=Path)
    pf.add_argument("--spec-dir", action="append", type=Path)
    pf.add_argument("--seed", type=int, default=0)
    pf.add_argument("--json", action="store_true")
    args = p.parse_args(argv)

    from carbon.jax_exam_v3 import cli
    from carbon.jax_exam_v3.auditor_v3 import preflight_kit
    from carbon.jax_exam_v3.registry_v3 import spec_for

    try:
        spec = spec_for(args.challenge, args.version, spec_dirs=args.spec_dir)
        rep = preflight_kit(spec, args.kit, seed=args.seed)
    except (ContractV3Refused, FileNotFoundError, ValueError) as err:
        print(f"preflight refused: {err}")
        return 2
    found = None
    if rep["laws"].get("error") in LAW_REFUSAL_CODES:
        found = find_law_failure(spec, args.kit, seed=args.seed)
        if found is not None and found.detail:
            rep["laws"]["law"] = found.detail
    if args.json:
        print(json.dumps(rep, indent=2, sort_keys=True))
    else:
        cli._print_preflight(rep, False)
        if found is not None:
            print("\n".join(law_lines(found.detail)))
    return 0 if rep["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
