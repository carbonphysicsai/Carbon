#!/usr/bin/env python3
"""Build a pool-graded version's sealed pack in custody (M3; Validator V8_RULINGS section 11).

    python scripts/dev/sealed_exam/pool_pack.py build \
        --challenge electric-motor-magnetics --version 1.5 \
        --batch-dir CUSTODY/motor-grid-batch  --set-dir CUSTODY/phase1-sets/motor-phase1-set \
        --out-dir OUT --inference-image-id sha256:... [--set-digest sha256:...]

``--batch-dir`` holds the Challenge's sealed A batch exactly as the current launch version carries it:
`sealed-batch.json` (document and terminal records; the canonical form is fine, it is canonicalised again here).
``--set-dir`` is the custody Phase-1 set directory (`pool-source-<tid>.json` per target and `sets.json`).

It writes under ``--out-dir``:

- ``pack/``: the complete receiver pack (the canonical bank: sealed cells, private probes and every pool row in
  one seeded interleaving; the pool material rides in the carried batch, never in a public file) with its
  ``sealed-batch.json`` (canonical, pool included) beside the roles;
- ``record.json``: digests and counts only (pack manifest digest, batch fingerprints, set digest, row counts, and the
  hidden-set fingerprint of the sealed pool material, `carbon.challenge_kit.hidden_set_fingerprint`, G-LEAD-113).

Nothing here signs or issues a copy: the signed copy is the Lead's `copy_issuance` step on the canonical pack. The
truths stay in custody inside the pack's private files.

    python scripts/dev/sealed_exam/pool_pack.py finalize         --challenge ID --version V --pack-dir OUT/pack --issue-dir ISSUE

``finalize`` (case-procs D3; the K4 REV 5 to 9 seal, door-code 5644, v2 6821) turns the built ``pack/`` into the dir
`copy_issuance` issues from: `evaluation_pack.prepare_pack` pins the draft manifest (the draft is never rewritten),
the sealed manifest bytes go into the issue dir only, ``sealed-batch.json`` stays out of it (F15), and the issue dir's
files must be exactly the snapshot's pinned paths plus the manifest, each at its pinned sha256. It is built beside
``--issue-dir`` and renamed into place only when every check passes (owner-only: dirs 0700, files 0600); an existing
``--issue-dir``, a pack file no role pins, or a role pinning the batch or the manifest refuses. It prints digests and
counts only.

A MENU-D version (its pool_constants registration carries a ``menu`` block) also takes:

- ``--menu-dir``: design-optimum's sealed menus, ``<task>.menu.json`` (carbon.d-menu.v1) + ``<task>.problem.json``
  per task, in its own ``<output>@<duty>`` naming. They are renamed to the door's ``<duty>/<output>``
  (`pool_menu.menu_material`), checked by the door's own loader, and ride in the pool material (``menu``), so every
  (menu design x duty) becomes a plain pool row of the bank. ``menu-shas`` prints the record shas to register FIRST
  (the build refuses unless the registration names exactly these shas).
- ``--crown-key-file``: the validator host's K_crown file (owner-private), read only to derive the menu draw and
  re-check keys for the in-pack baseline's own graded measure; a fresh run of the baseline answers the keyed re-check
  subset (Carbon's model, never a miner's). Nothing is written from it.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _writer(challenge):
    if challenge == "electric-motor-magnetics":
        from carbon.scoring import motor_sealed_dual_pack as module
    elif challenge == "f08-ribbed-bracket":
        from carbon.scoring import f08_sealed_dual_pack as module
    elif challenge == "f02":
        from carbon.scoring import f02_sealed_dual_pack as module
    elif challenge == "chip-cold-plate":
        from carbon.scoring import cooling_encoded_dual_pack as module
    else:
        # a family registered by data: its own grader (`family_graders`), None for a Challenge nothing serves
        from carbon.scoring import family_graders

        family_graders.install()
        module = family_graders.grader(challenge)
        if not hasattr(module, "write_sealed_pack"):
            raise SystemExit("no pool pack writer for this Challenge")
    return module


#: The sealed documents a version's raw registration asks for: (material key, CLI flag, the registration leaf that
#: requires it, how the file is read). A leaf present with any value but null (HUMAN_INPUT counts: a registration still
#: to fill) requires the document; a document whose leaf is absent or null refuses. These are the grader's own rules
#: (pool_exam.attach_coverage_plan / attach_physics / attach_variant_starts and the cells attach under it), checked
#: here before a pack is written, so a 1.8 pack can no longer leave them out (mc-exam-B, Wed 11 Nov 2026, blocker B2).
SEALED_DOCUMENTS = (
    ("coverage_plan", "coverage-plan", ("optimizer", "coverage_plan_sha256"), "json"),
    (
        "coverage_plan_sums",
        "coverage-plan-sums",
        ("optimizer", "coverage_plan_sums_sha256"),
        "text",
    ),
    ("scoring_cells", "scoring-cells", ("physics",), "json"),
    ("in_range_cases", "in-range-cases", ("physics", "in_range_cases_sha256"), "json"),
    ("variant_starts", "variant-starts", ("optimizer", "variant_rule"), "json"),
    ("region", "region", ("physics", "region_sha256"), "json"),
    ("gate_facts", "gate-facts", ("gates", "facts_sha256"), "json"),
    ("gate_sampler", "gate-sampler", ("gates", "sampler_sha256"), "json"),
)


def _registered_leaf(entry, path):
    value = entry
    for key in path:
        if type(value) is not dict or key not in value:
            return False
        value = value[key]
    return value is not None


def read_document(path, kind):
    """One sealed document file: exact text (the plan's SHA256SUMS) or JSON."""
    text = Path(path).read_text(encoding="utf-8")
    return text if kind == "text" else json.loads(text)


def _testnet_added_leaves(challenge, version):
    """The sealed-document leaves a testnet pin set ADDS for this version on an EXPLICITLY testnet process (the grade's
    own rule, `testnet_fixture_admission.bound_pins` ``ADDED_FIELDS``: RB 2.0's public in-range set), so the pack carries
    the document the testnet grade binds (exam-rb 12715). Empty on every other network and version: mainnet reads the
    raw registration only, unchanged."""
    from carbon.scoring import testnet_fixture_admission as fixture

    pins = fixture.testnet_pins().get((challenge, version), {})
    if not fixture.explicit_testnet():
        return frozenset()
    return frozenset(
        ("physics", field) for field in fixture.ADDED_FIELDS if field in pins
    )


def _with_documents(challenge, version, material, documents, *, constants=None):
    """``material`` with the version's registered sealed documents added (``documents``: material key -> document or
    None), or SystemExit naming the flag. Reads only the raw registration (as crown_hold does).
    """
    from carbon.challenge_kit import standin_rows
    from carbon.scoring import pool_version

    keys = {
        pool_version.COVERAGE_PLAN,
        pool_version.COVERAGE_PLAN_SUMS,
        pool_version.SCORING_CELLS,
        pool_version.IN_RANGE_CASES,
        pool_version.VARIANT_STARTS,
        pool_version.REGION,
        pool_version.GATE_FACTS,
        pool_version.GATE_SAMPLER,
    }
    if keys != {row[0] for row in SEALED_DOCUMENTS}:
        raise SystemExit(
            "pool_pack's sealed-document table differs from pool_version's material keys"
        )
    documents = dict(documents or {})
    unknown = set(documents) - keys
    if unknown:
        raise SystemExit(f"unknown sealed document(s): {sorted(unknown)}")
    try:
        raw = standin_rows.constants_document(constants or pool_version.CONSTANTS)
        entry = raw["versions"].get(f"{challenge} {version}")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise SystemExit("the pool constants registration is unreadable") from None
    entry = entry if type(entry) is dict else {}
    added = dict(material)
    testnet_added = _testnet_added_leaves(challenge, version)
    for key, flag, leaf, _kind in SEALED_DOCUMENTS:
        given = documents.get(key) is not None
        required = _registered_leaf(entry, leaf) or leaf in testnet_added
        if required and not given:
            raise SystemExit(
                f"{challenge} {version} registers {'.'.join(leaf)}: give --{flag}"
            )
        if given and not required:
            raise SystemExit(
                f"{challenge} {version} does not register {'.'.join(leaf)}: --{flag} refused"
            )
        if given:
            added[key] = documents[key]
    return pool_version.check_material(added)


def pool_only_registered(challenge, version, *, constants=None):
    """Whether the version's raw registration is pool-only (the literal ``"pool_only": true``; no other constant read)."""
    from carbon.challenge_kit import standin_rows
    from carbon.scoring import pool_version

    try:
        raw = standin_rows.constants_document(constants or pool_version.CONSTANTS)
        entry = raw["versions"].get(f"{challenge} {version}")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise SystemExit("the pool constants registration is unreadable") from None
    value = entry.get("pool_only") if type(entry) is dict else None
    if value is not None and value is not True:
        raise SystemExit(f"{challenge} {version}: pool_only is not registered")
    return value is True


def _pool_only_kind(challenge, version):
    """The `pool_only_bank.Kind` of a pool-only version whose material must carry its batch's law probes, or None. Every
    Motor version on the 1.9 batch form is one (`motor_pool_only_pack.kind` of that version, law_probes set: 1.9, and
    1.10 versioned on the same sealed batch); a family registered by data carries none (`family_pool` bank kinds name no
    law probes)."""
    from carbon.challenge_kit import motor_pool_only_pack as motor

    if challenge == motor.CHALLENGE and version in motor._versions():
        return motor.kind(version)
    return None


def _with_law_probes(challenge, version, material, document):
    """A pool-only version's material with ``law_probes`` = the kind's own law probes of THIS batch's designs
    (`pool_only_bank.law_probes`, the exact value `pool_only_bank.sealed_bank` compares), attached when the material
    has none (exam-motor 17536: `--set-dir` never attached them, so every Motor 1.9 build refused
    pool_only_law_probes_not_the_batchs). A material that already carries them is returned unchanged (the bank check
    still compares them with the batch's); a version whose kind has no law probes is unchanged
    too."""
    from carbon.challenge_kit import pool_only_bank
    from carbon.scoring import pool_version

    kind = _pool_only_kind(challenge, version)
    if kind is None or material.get(pool_version.LAW_PROBES) is not None:
        return material
    probes = pool_only_bank.law_probes(kind, document)
    if probes is None:
        return material
    return pool_version.check_material({**material, pool_version.LAW_PROBES: probes})


def _check_level_rule(challenge, version, document, *, constants=None):
    """A version that registers ``provisional.level_rule_sha256`` (the rule every reference row was solved by) builds only
    from a batch that names exactly that rule; a batch that names one without a registration refuses.
    """
    from carbon.challenge_kit import standin_rows
    from carbon.scoring import pool_version

    try:
        raw = standin_rows.constants_document(constants or pool_version.CONSTANTS)
        entry = raw["versions"].get(f"{challenge} {version}")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise SystemExit("the pool constants registration is unreadable") from None
    notes = entry.get("provisional") if type(entry) is dict else None
    registered = notes.get("level_rule_sha256") if type(notes) is dict else None
    named = document.get("level_rule_sha256")
    if named != registered:
        raise SystemExit(
            f"{challenge} {version}: the batch's level rule is not the registered one"
        )


def _check_parts(challenge, version, material, *, constants=None):
    """A version that registers ``physics.parts``: its sealed cells and targets checked here, by the grade's own rules, so a
    part with no admitted cell or too few designs refuses the BUILD by name. Nothing for any other version.
    """
    from carbon.challenge_kit import standin_rows
    from carbon.scoring import pool_exam, pool_grader, pool_version

    try:
        raw = standin_rows.constants_document(constants or pool_version.CONSTANTS)
        entry = raw["versions"].get(f"{challenge} {version}")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise SystemExit("the pool constants registration is unreadable") from None
    physics = entry.get("physics") if type(entry) is dict else None
    if type(physics) is not dict or "parts" not in physics:
        return
    try:
        policies = pool_version.registered_policies(challenge, version)
        sets = tuple(
            tuple(pool_grader.load_pool(document) for document in group)
            for group in material["sets"]
        )
        policies = pool_exam.attach_coverage_plan(
            policies,
            material.get(pool_version.COVERAGE_PLAN),
            material.get(pool_version.COVERAGE_PLAN_SUMS),
            sets,
        )
        policies = pool_exam.attach_physics(
            policies,
            material.get(pool_version.SCORING_CELLS),
            sets,
            (
                None
                if policies.row_check is not None
                else pool_version.registered_a_multiplier(challenge, version)
            ),
            material.get(pool_version.IN_RANGE_CASES),
        )
        pool_exam.check_class_designs(policies, sets)
    except (pool_exam.ExamRefused, pool_grader.PoolRefused) as refused:
        raise SystemExit(
            f"the exam's structure refuses: {getattr(refused, 'code', refused)}"
        ) from None


def _with_confirmation(challenge, version, material, confirmation_dir):
    """``material`` with the version's sealed confirmation sets (owner CROWN-CONFIRMATION-SET; door-code 10070 piece 2),
    or SystemExit naming what is wrong. A version whose pool row registers a ``confirmation`` needs ``confirmation_dir``,
    a custody set directory in ``--set-dir``'s form (``pool-source-<tid>.json`` per target and ``sets.json``); its groups
    must hash to the registered ``sets_sha256`` (`pool_version.confirmation_sets_sha256`), the fingerprint published at
    open. Their designs become plain pool rows of the bank (`rows_from_material`), answered in the same inference. A
    version that registers none refuses a directory."""
    from carbon.scoring import pool_exam, pool_version

    try:
        policies = pool_version.registered_policies(challenge, version)
    except pool_exam.ExamRefused:
        policies = None
    rule = getattr(policies, "confirmation", None)
    if rule is None:
        if confirmation_dir is not None:
            raise SystemExit(
                f"{challenge} {version} registers no confirmation: --confirmation-dir refused"
            )
        return material
    if confirmation_dir is None:
        raise SystemExit(
            f"{challenge} {version} registers a confirmation: give --confirmation-dir"
        )
    groups = pool_version.material_from_set_dir(
        confirmation_dir,
        kind=pool_version.KINDS[challenge],
        version=version,
        input_dtype=material["input_dtype"],
    )["sets"]
    if pool_version.confirmation_sets_sha256(groups) != rule["sets_sha256"]:
        raise SystemExit(
            "the confirmation sets are not the registered ones (sets_sha256)"
        )
    material = pool_version.check_material(
        {**material, pool_version.CONFIRMATION_SETS: groups}
    )
    try:
        pool_version.confirmation_sets(material, rule)
    except pool_exam.ExamRefused as refused:
        raise SystemExit(f"the confirmation sets refuse: {refused.code}") from None
    return material


def _with_decision(challenge, version, material, decision_dir):
    """``material`` with the version's sealed decision sets (owner DECISION-SET-SEALED; bank 10156 GAP 2), or SystemExit
    naming what is wrong: `_with_confirmation`'s pattern. A version whose pool row registers a ``decision`` needs
    ``decision_dir``, a custody set directory in ``--set-dir``'s form (``pool-source-<tid>.json`` per target and
    ``sets.json``); its groups must hash to the registered ``sets_sha256`` (`pool_version.decision_sets_sha256`, the
    grade's own check). Their designs become plain pool rows of the bank (`rows_from_material`), answered in the same
    inference and kept only as per-case errors. A version that registers none refuses a directory.
    """
    from carbon.scoring import pool_exam, pool_version

    try:
        policies = pool_version.registered_policies(challenge, version)
    except pool_exam.ExamRefused:
        policies = None
    rule = getattr(policies, "decision", None)
    if rule is None:
        if decision_dir is not None:
            raise SystemExit(
                f"{challenge} {version} registers no decision: --decision-dir refused"
            )
        return material
    if decision_dir is None:
        raise SystemExit(
            f"{challenge} {version} registers a decision: give --decision-dir"
        )
    groups = pool_version.material_from_set_dir(
        decision_dir,
        kind=pool_version.KINDS[challenge],
        version=version,
        input_dtype=material["input_dtype"],
    )["sets"]
    if pool_version.decision_sets_sha256(groups) != rule["sets_sha256"]:
        raise SystemExit("the decision sets are not the registered ones (sets_sha256)")
    material = pool_version.check_material(
        {**material, pool_version.DECISION_SETS: groups}
    )
    try:
        pool_version.decision_sets(material, rule)
    except pool_exam.ExamRefused as refused:
        raise SystemExit(f"the decision sets refuse: {refused.code}") from None
    return material


def build(
    *,
    challenge,
    version,
    batch_dir,
    out_dir,
    inference_image_id,
    set_dir=None,
    set_digest=None,
    material=None,
    calibration=False,
    response_reference=None,
    baseline_binding_raw=None,
    calibration_pack_root=None,
    baseline_floor_total=None,
    menu_dir=None,
    crown_key_file=None,
    documents=None,
    input_dtype=None,
    confirmation_dir=None,
    decision_dir=None,
):
    """The pool pack and its record. ``material`` (a ready `pool_version` material) replaces ``--set-dir``.

    The leg minimums are the registered baseline's own graded legs (two builds): ``calibration`` writes the
    minimum-free calibration pack; ``baseline_binding_raw`` (the baseline's retained binding, graded under that
    calibration pack) with ``calibration_pack_root`` writes the judge pack with those minimums. Neither: the adapter's own
    (Motor, F08 and F02 pool versions carry none; Cooling's in-pack baseline sets them, and from 1.7 it is graded through
    ``pool_exam.measure_pool`` like a miner, see ``cooling_pool_baseline_dual_pack``).
    """
    from carbon.challenge_kit import hidden_set_fingerprint
    from carbon.challenge_kit.version_registry import find
    from carbon.scoring import copy_package, family_graders, pool_exam, pool_version
    from carbon.scoring import sealed_batch_source as source

    family_graders.install()  # a family registered by data (nothing without a row)
    module = _writer(challenge)
    if version not in module.POOL_VERSIONS:
        raise SystemExit(f"{challenge} {version} is not a pool-graded version")
    kit = source._kit(challenge)
    carried = source.read_batch(batch_dir)
    if carried is None:
        raise SystemExit("--batch-dir has no sealed-batch.json")
    document, records = carried
    if "pool" in document:
        raise SystemExit("the A batch already carries a pool: give the plain A batch")
    pool_only = pool_only_registered(challenge, version)
    if pool_only:
        # a pool-only version has no plain A batch to take the bank's dtype from: the caller names it
        if material is None and input_dtype is None:
            raise SystemExit(f"{challenge} {version} is pool-only: give --input-dtype")
    else:
        if input_dtype is not None:
            raise SystemExit(
                "--input-dtype is a pool-only version's: the A batch has it"
            )
        predecessor = find(challenge, version).predecessor
        # A scoring successor can follow another pool version (Cooling 1.6).
        # The input here is the plain A batch, so its native-grid ancestor supplies
        # the shape/dtype before this version's pool is attached below.
        while source._pool_graded(challenge, predecessor):
            predecessor = find(challenge, predecessor).predecessor
        plain = source._build(challenge, kit, document, records, predecessor)
        input_dtype = plain["inputs"].dtype.str
    if material is None:
        material = pool_version.material_from_set_dir(
            set_dir,
            kind=pool_version.KINDS[challenge],
            version=version,
            input_dtype=input_dtype,
            set_digest=set_digest,
        )
    if response_reference is not None:
        # F02 2.5: the solver's local slope per sealed probe group (`f02_response_reference.py`), in the material
        material = pool_version.check_material(
            {**material, pool_version.RESPONSE_REFERENCE: response_reference}
        )
    if pool_only:
        # the batch's own law probes, as the pool-only bank check reads them (exam-motor 17536)
        material = _with_law_probes(challenge, version, material, document)
    material = _with_documents(challenge, version, material, documents)
    material = _with_confirmation(challenge, version, material, confirmation_dir)
    material = _with_decision(challenge, version, material, decision_dir)
    menu_shas = None
    if menu_dir is not None:
        material, menu_shas = _with_menu(challenge, version, material, menu_dir)
    else:
        from carbon.challenge_validator.crown_hold import menu_registered

        # the raw registration's `menu` key (no other constant read): a menu version never builds without its menu
        if menu_registered(challenge, version):
            raise SystemExit(f"{challenge} {version} registers a menu: give --menu-dir")
    _check_parts(challenge, version, material)
    _check_level_rule(challenge, version, document)
    with_pool = {**document, "pool": material}
    raw, source_fp, canonical_fp = copy_package.canonical_batch(
        challenge, version, with_pool, records
    )
    canonical = json.loads(raw)
    bank = source._build(
        challenge, kit, canonical["document"], canonical["records"], version
    )
    if (baseline_binding_raw is None) != (calibration_pack_root is None):
        raise SystemExit("--baseline-binding and --calibration-pack go together")
    if calibration and baseline_binding_raw is not None:
        raise SystemExit("a calibration pack takes no baseline binding")
    out = Path(out_dir)
    pack_root = out / "pack"
    minimums = (
        {
            "baseline_binding_raw": baseline_binding_raw,
            "calibration_pack_root": Path(calibration_pack_root),
        }
        if baseline_binding_raw is not None
        else {}
    )
    with _menu_keys(module, menu_shas, crown_key_file):
        manifest_path = module.write_sealed_pack(
            pack_root,
            bank,
            version=version,
            inference_image_id=inference_image_id,
            calibration=calibration,
            **minimums,
            # the crown floor (option B), a measured number; only versions whose writer registers one take it (Motor 1.6)
            **(
                {"baseline_floor_total": baseline_floor_total}
                if baseline_floor_total is not None
                else {}
            ),
        )
    (pack_root / source.SEALED_BATCH_FILE).write_bytes(raw)
    cohorts = list(bank["cohorts"])
    accounting = pool_version.row_accounting(
        material, dtype=material["input_dtype"], challenge=challenge
    )
    record = {
        "schema": "carbon.pool-pack.record.v1",
        "challenge": challenge,
        "version": version,
        "pack_manifest_sha256": "sha256:"
        + hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        "batch_source_fingerprint": source_fp,
        "batch_canonical_fingerprint": canonical_fp,
        "set_digest": material["set_digest"],
        "input_dtype": material["input_dtype"],
        "pool_accounting": accounting,
        # the registered fingerprint of the sealed confirmation sets the pack carries (None: the version has none)
        "confirmation_sets_sha256": (
            pool_version.confirmation_sets_sha256(
                material[pool_version.CONFIRMATION_SETS]
            )
            if pool_version.CONFIRMATION_SETS in material
            else None
        ),
        # the registered fingerprint of the sealed decision sets the pack carries (None: the version has none)
        "decision_sets_sha256": (
            pool_version.decision_sets_sha256(material[pool_version.DECISION_SETS])
            if pool_version.DECISION_SETS in material
            else None
        ),
        # a menu version: the registered record shas (shas and counts only, never a menu value)
        **(
            {}
            if menu_shas is None
            else {"menu": {"tasks": len(menu_shas), "records_sha256": menu_shas}}
        ),
        # G-LEAD-113: the hidden-set fingerprint of the pool material exactly as sealed in the pack (digests only),
        # made here so it exists before the first grade; published at open, checked against the set at close
        # The sealed decision sets are NEVER shown (owner DECISION-SET-SEALED): they stay out of the published fingerprint
        # and the close release (v2 RULING 29 Nov, option a); their integrity is their own custody-only digest,
        # "decision_sets_sha256" above, checked against the row's registered key.
        "hidden_set_fingerprint": hidden_set_fingerprint.fingerprint(
            challenge,
            version,
            {
                key: value
                for key, value in canonical["document"]["pool"].items()
                if key != pool_version.DECISION_SETS
            },
        ),
        "rows": {
            "total": len(cohorts),
            "pool": cohorts.count(pool_exam.POOL_COHORT),
            "probes": cohorts.count("probe_response"),
            "cells": len(cohorts)
            - cohorts.count(pool_exam.POOL_COHORT)
            - cohorts.count("probe_response"),
        },
    }
    (out / "record.json").write_text(
        json.dumps(record, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
    return record


def _menu_pairs(menu_dir):
    """``[(problem_doc, record_doc)]`` of a menu directory: one ``<task>.problem.json`` per ``<task>.menu.json``."""
    folder = Path(menu_dir)
    records = sorted(folder.glob("*.menu.json"))
    if not records:
        raise SystemExit("--menu-dir has no <task>.menu.json")
    pairs = []
    for path in records:
        stem = path.name[: -len(".menu.json")]
        problem = folder / f"{stem}.problem.json"
        if not problem.is_file():
            raise SystemExit(f"--menu-dir: {stem}.menu.json has no {stem}.problem.json")
        pairs.append(
            (
                json.loads(problem.read_text(encoding="utf-8")),
                json.loads(path.read_text(encoding="utf-8")),
            )
        )
    extra = {p.name for p in folder.glob("*.problem.json")} - {
        r.name[: -len(".menu.json")] + ".problem.json" for r in records
    }
    if extra:
        raise SystemExit(f"--menu-dir: problem files with no menu: {sorted(extra)}")
    return pairs


def menu_shas(challenge, version, menu_dir, limit_band=None):
    """The door-form record shas of a menu directory (what pool_constants registers), shas only, checked under
    ``limit_band`` (`menu_score.LIMIT_BANDS`; None = today's ``none``). The shas do not depend on the band.
    """
    from carbon.scoring import pool_menu, pool_version

    _writer(
        challenge
    )  # importing the sealed grader applies the version's overlay dispatch
    # the version's own binding, as the grade reads it (an overlay version registers it: `pool_version.register_binding`)
    binding = pool_version.official_binding(pool_version.KINDS[challenge], version)
    band = {} if limit_band is None else {"limit_band": limit_band}
    _material, shas = pool_menu.menu_material(
        _menu_pairs(menu_dir),
        input_names=list(binding.input_names),
        design_names=list(binding.design_names),
        **band,
    )
    return shas


def _with_menu(challenge, version, material, menu_dir):
    """The pool material with the sealed menu, refused unless the registration names exactly its record shas."""
    from carbon.scoring import pool_exam, pool_menu, pool_version

    try:
        rule = pool_version.registered_menu(challenge, version)
        menu, shas = pool_menu.menu_material(
            _menu_pairs(menu_dir),
            input_names=material["input_names"],
            design_names=material["design_names"],
            # the registered band (a menu checked under a band other than its version's would refuse at grade time)
            **({} if rule is None else {"limit_band": rule.limit_band}),
        )
    except (pool_exam.ExamRefused, pool_version.PoolConstantsNotRegistered) as exc:
        raise SystemExit(f"menu refused: {getattr(exc, 'code', exc)}") from exc
    if rule is None or dict(rule.records_sha256) != shas:
        raise SystemExit(
            "register these menu record shas in pool_constants first: "
            + json.dumps(shas, sort_keys=True)
        )
    return pool_version.check_material({**material, pool_version.MENU: menu}), shas


def _baseline_recheck(module):
    """The in-pack baseline's re-check source: a FRESH run of the writer's own ``pool_baseline`` on the keyed subset."""
    import inspect

    baseline = getattr(module, "pool_baseline", None)
    if baseline is None:
        # A writer with no in-pack baseline (Motor 1.8 and Cooling 1.8 write through sealed_pack_writer, which grades
        # none) never asks for the re-check; if anything does, it refuses here, loudly, instead of answering it.
        def unavailable(positions, bank_rows, names):
            raise SystemExit(
                "the in-pack re-check was asked for, but this version's writer has no pool_baseline to answer it"
            )

        return unavailable
    takes_names = "names" in inspect.signature(baseline).parameters

    def recheck(positions, bank_rows, names):
        rows = [bank_rows[i] for i in positions]
        outputs, _seconds = baseline(
            bank_rows=rows,
            sample_count=1,
            **({"names": names} if takes_names else {}),
        )
        return [list(row) for row in outputs]

    return recheck


@contextlib.contextmanager
def _menu_keys(module, menu_shas, crown_key_file):
    """For a menu version only: the draw + re-check keys from K_crown and the baseline's fresh re-check, staged for the
    in-pack baseline's graded measure; both are cleared on exit. Nothing for any other version.
    """
    if menu_shas is None:
        yield
        return
    if crown_key_file is None:
        raise SystemExit(
            "a menu version's pack needs --crown-key-file (the in-pack baseline is graded on the menu)"
        )
    from carbon.challenge_validator.crown_average_host import read_crown_key
    from carbon.scoring import pool_menu

    pool_menu.install_key(read_crown_key(str(Path(crown_key_file).resolve())))
    try:
        with pool_menu.staged_rowcheck(_baseline_recheck(module)):
            yield
    finally:
        pool_menu.install_key(None)


#: The draft manifest `build` writes and the file `finalize` keeps out of the issue dir (F15).
MANIFEST = "evaluation-pack.json"
SEALED_BATCH = "sealed-batch.json"


def finalize(challenge, version, pack_dir, issue_dir):
    """The sealed issue dir of a built pack (see the module doc), or SystemExit naming the failed check."""
    import os
    import shutil

    from carbon.challenge_validator import evaluation_pack, sealed_pack_import

    pack, issue = Path(pack_dir), Path(issue_dir)
    if not (pack / MANIFEST).is_file():
        raise SystemExit("--pack-dir has no " + MANIFEST)
    if os.path.lexists(issue):
        raise SystemExit("--issue-dir exists: finalize writes a new dir only")
    building = issue.with_name(issue.name + ".building")
    if os.path.lexists(building):
        raise SystemExit("a partial issue dir is left beside --issue-dir: remove it")
    prepared = evaluation_pack.prepare_pack(
        pack,
        MANIFEST,
        public_root=pack,
        private_root=pack,
        challenge_id=challenge,
        challenge_version=version,
    )
    pinned = sealed_pack_import._pinned_paths(prepared.snapshot)
    if SEALED_BATCH in pinned or MANIFEST in pinned:
        raise SystemExit("a role pins the batch or the manifest itself")
    present = {
        entry.relative_to(pack).as_posix()
        for entry in pack.rglob("*")
        if entry.is_file() or entry.is_symlink()
    }
    unpinned = present - set(pinned) - {MANIFEST, SEALED_BATCH}
    if unpinned:
        # nothing unpinned is dropped silently (live-ops b8e082c8); the count only, never a custody path
        raise SystemExit(f"{len(unpinned)} pack file(s) no role pins")
    try:
        shutil.copytree(
            pack,
            building,
            ignore=lambda folder, names: (
                [SEALED_BATCH] if Path(folder) == pack and SEALED_BATCH in names else []
            ),
        )
        (building / MANIFEST).write_bytes(prepared.sealed_bytes)
        have = {
            entry.relative_to(building).as_posix()
            for entry in building.rglob("*")
            if entry.is_file() or entry.is_symlink()
        }
        if have != set(pinned) | {MANIFEST}:
            raise SystemExit(
                "the issue dir is not exactly the pinned paths plus the manifest"
            )
        for path, digest in pinned.items():
            entry = building / path
            data = None if entry.is_symlink() else entry.read_bytes()
            want = str(digest).removeprefix("sha256:")
            if data is None or hashlib.sha256(data).hexdigest() != want:
                raise SystemExit("a pinned file differs from its pinned sha256")
        for entry in building.rglob("*"):
            entry.chmod(0o700 if entry.is_dir() else 0o600)
        building.chmod(0o700)
        building.rename(issue)
    except BaseException:
        shutil.rmtree(building, ignore_errors=True)
        raise
    return {
        "snapshot_digest": str(getattr(prepared.snapshot, "manifest_digest", "")),
        "draft_digest": str(prepared.draft_digest),
        "sealed_manifest_sha256": "sha256:"
        + hashlib.sha256(prepared.sealed_bytes).hexdigest(),
        "pinned_files": len(pinned),
        "sealed_batch_in_issue_dir": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("build")
    for flag in ("challenge", "version", "batch-dir", "set-dir", "out-dir"):
        one.add_argument("--" + flag, required=True)
    one.add_argument("--inference-image-id", required=True)
    one.add_argument("--set-digest")
    one.add_argument(
        "--input-dtype",
        help="a pool-only version: the bank's input dtype (every other version reads it from its A batch)",
    )
    one.add_argument(
        "--response-reference",
        help="F02 2.5: the f02_response_reference.py build output (JSON), carried in the pool material",
    )
    one.add_argument("--calibration", action="store_true")
    one.add_argument(
        "--baseline-binding",
        type=Path,
        help="the baseline's retained binding, graded under the calibration pack (needs --calibration-pack)",
    )
    one.add_argument(
        "--calibration-pack",
        type=Path,
        help="the calibration pack directory the baseline was graded under (its `pack/`)",
    )
    one.add_argument(
        "--baseline-floor-total",
        type=float,
        help="Motor 1.6: the crown floor (a MEASURED number: the best catalog entry's official total), carried in the score pack",
    )
    one.add_argument(
        "--menu-dir",
        type=Path,
        help="a menu-D version: design-optimum's sealed <task>.menu.json + <task>.problem.json",
    )
    one.add_argument(
        "--confirmation-dir",
        type=Path,
        help="a version with a confirmation set: its sealed sets in --set-dir's form, hashed to the registered sets_sha256",
    )
    one.add_argument(
        "--decision-dir",
        type=Path,
        help="a version with a sealed decision set: its sealed sets in --set-dir's form, hashed to the registered sets_sha256",
    )
    one.add_argument(
        "--crown-key-file",
        type=Path,
        help="a menu-D version: the validator host's K_crown file (owner-private; keys derived, nothing written)",
    )
    for key, flag, leaf, kind in SEALED_DOCUMENTS:
        one.add_argument(
            "--" + flag,
            type=Path,
            help=f"required when the version registers {'.'.join(leaf)} ({kind}); carried in the sealed material",
        )
    shas = sub.add_parser("menu-shas")
    for flag in ("challenge", "version", "menu-dir"):
        shas.add_argument("--" + flag, required=True)
    shas.add_argument(
        "--limit-band",
        help="the band the version will register (none, the default, or borderline_1u); the shas do not depend on it",
    )
    fin = sub.add_parser("finalize")
    for flag in ("challenge", "version", "pack-dir", "issue-dir"):
        fin.add_argument("--" + flag, required=True)
    acc = sub.add_parser("accounting")
    for flag in ("challenge", "version", "set-dir", "input-dtype"):
        acc.add_argument("--" + flag, required=True)
    acc.add_argument("--set-digest")
    args = parser.parse_args(argv)
    if args.command == "menu-shas":
        print(
            json.dumps(
                menu_shas(args.challenge, args.version, args.menu_dir, args.limit_band),
                sort_keys=True,
                indent=2,
            )
        )
        return 0
    if args.command == "finalize":
        print(
            json.dumps(
                finalize(args.challenge, args.version, args.pack_dir, args.issue_dir),
                sort_keys=True,
                indent=2,
            )
        )
        return 0
    if args.command == "accounting":
        from carbon.scoring import pool_version

        material = pool_version.material_from_set_dir(
            args.set_dir,
            kind=pool_version.KINDS[args.challenge],
            version=args.version,
            input_dtype=args.input_dtype,
            set_digest=args.set_digest,
        )
        print(
            json.dumps(
                pool_version.row_accounting(material, dtype=args.input_dtype),
                sort_keys=True,
                indent=2,
            )
        )
        return 0
    record = build(
        challenge=args.challenge,
        version=args.version,
        batch_dir=args.batch_dir,
        out_dir=args.out_dir,
        inference_image_id=args.inference_image_id,
        set_dir=args.set_dir,
        set_digest=args.set_digest,
        input_dtype=args.input_dtype,
        calibration=args.calibration,
        baseline_binding_raw=(
            args.baseline_binding.read_bytes() if args.baseline_binding else None
        ),
        calibration_pack_root=args.calibration_pack,
        baseline_floor_total=args.baseline_floor_total,
        menu_dir=args.menu_dir,
        confirmation_dir=args.confirmation_dir,
        decision_dir=args.decision_dir,
        crown_key_file=args.crown_key_file,
        documents={
            key: read_document(getattr(args, flag.replace("-", "_")), kind)
            for key, flag, _leaf, kind in SEALED_DOCUMENTS
            if getattr(args, flag.replace("-", "_")) is not None
        },
        response_reference=(
            json.loads(Path(args.response_reference).read_text(encoding="utf-8"))
            if args.response_reference
            else None
        ),
    )
    print(json.dumps(record, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
