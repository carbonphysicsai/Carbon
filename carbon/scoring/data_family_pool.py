"""A family's pool-only `family_pool.Exam` built from its facts file: the family keeps only its physics as code.

A family registered by data used to restate in its pool module the names, evaluation ids, answer quantity and applied pack
its facts already hold (C4, case-procs NEW_FAMILY_REGISTRY_ROW_PLAN T2). With this file its pinned module is its physics
and one call:

    from carbon.scoring import data_family_pool, family_pool

    FACTS = {"path": "kits/<family>/facts.json", "sha256": "<64 hex>"}

    def _derive(inputs, answer): ...      # optional: the derived outputs beside the answer's own
    def _gates(inputs, answer): ...       # optional: the names of the physics gates that fail

    EXAM = data_family_pool.exam(FACTS, own_file="<family>_pool.py", derive=_derive, gates=_gates)
    GRADER = family_pool.Grader(EXAM)
    ...                                   # the Grader's names, as every family module lists them

- The module names its facts file by path AND sha256 in its own bytes, so the family row's module pin binds the facts:
  a changed fact is a changed module identity. The facts are read through `data_family_build` (T1), which checks the sha
  before reading and refuses a malformed file.
- The facts' optional ``pool`` block holds what only the pool exam reads (`POOL_FIELDS`); the names and units are T1's
  ``inputs`` and ``outputs``. The applied pack is the block's own ``applied`` object, written whole (C4 finding 2: a whole
  dual-score pack body). Nothing is defaulted: no value weight, scope or leg is chosen here.
- ``own_file`` is the family module's file as `physical_dual_pack.producer_digest` reads it, relative to
  ``carbon/scoring``: ``<name>.py`` there, or ``../<package>/.../<name>.py`` for a module elsewhere under ``carbon``
  (case-procs G2 queue item 3); `family_graders` binds the row's module to it by resolved path either way.
- `FILES` are this file and T1's module; `exam` adds them and `family_pool.FILES` to the Exam's producer files, so the
  family's import rule (C4 finding 3, `family_graders`) allows exactly them and a change of either moves its digest.

DEVELOPMENT only: no qualification, weight, reward or LIVE authority.
"""

from __future__ import annotations

import json
import re

from carbon.challenge_kit import data_family_build
from carbon.scoring import family_pool

#: This file and the T1 module it reads facts through (names as `physical_dual_pack.producer_digest` reads them).
FILES = ("data_family_pool.py", "../challenge_kit/data_family_build.py")
#: The ``pool`` block of a facts file.
POOL_FIELDS = {
    "kind",
    "evaluation",
    "case_id",
    "design_names",
    "output",
    "applied",
    "gate_names",
    "minimum_legs",
}
#: ``<name>.py`` in carbon/scoring, or ``../<package>/.../<name>.py`` elsewhere under carbon (never above it).
_OWN_FILE = re.compile(r"(\.\./([a-z_][a-z0-9_]*/)+)?[a-z_][a-z0-9_]*\.py")
_APPLIED = {
    "schema",
    "scope",
    "challenge",
    "legs",
    "value_weight",
    "combination",
    "decision_policy",
}


def _need(condition, reason) -> None:
    if not condition:
        raise data_family_build.DataFamilyRefused(reason)


def _strings(value, name, *, empty=False) -> tuple:
    _need(
        type(value) is list
        and (empty or value)
        and all(type(v) is str and v for v in value)
        and len(set(value)) == len(value),
        f"facts_pool_{name}",
    )
    return tuple(value)


def _identity(_inputs, answer):
    return dict(answer)


def exam(
    facts_pin: dict, *, own_file: str, derive=None, gates=None
) -> family_pool.Exam:
    """The family version's `family_pool.Exam` from its pinned facts; ``derive`` and ``gates`` are its physics (None:
    no derived output beside the answer's own, no gate beyond the finite one)."""
    _need(
        type(facts_pin) is dict and set(facts_pin) == {"path", "sha256"},
        "facts_pin",
    )
    _need(
        type(own_file) is str and _OWN_FILE.fullmatch(own_file) is not None,
        "facts_pool_own_file",
    )
    found = data_family_build._read(facts_pin["path"], facts_pin["sha256"])
    facts = found["facts"]
    pool = facts.get("pool")
    _need(type(pool) is dict and set(pool) == POOL_FIELDS, "facts_pool_fields")
    _need(
        all(
            type(pool[k]) is str and pool[k] for k in ("kind", "evaluation", "case_id")
        ),
        "facts_pool_ids",
    )
    design = _strings(pool["design_names"], "design_names")
    _need(set(design) <= set(found["inputs"]), "facts_pool_design_names")
    output = pool["output"]
    _need(
        type(output) is dict
        and set(output) == {"quantity", "unit"}
        and all(type(v) is str and v for v in output.values()),
        "facts_pool_output",
    )
    applied = pool["applied"]
    _need(
        type(applied) is dict
        and set(applied) == _APPLIED
        and applied["challenge"] == facts["challenge"],
        "facts_pool_applied",
    )
    gate_names = _strings(pool["gate_names"], "gate_names", empty=True)
    _need((gates is None) == (not gate_names), "facts_pool_gates_differ_from_code")
    minimum = _strings(pool["minimum_legs"], "minimum_legs", empty=True)
    _need(derive is None or callable(derive), "facts_pool_derive")
    _need(gates is None or callable(gates), "facts_pool_gates")
    fields = {
        "challenge": facts["challenge"],
        "version": facts["version"],
        "kind": pool["kind"],
        "evaluation": pool["evaluation"],
        "case_id": pool["case_id"],
        "files": (own_file, *FILES, *family_pool.FILES),
        "input_names": found["inputs"],
        "design_names": design,
        "outputs": found["outputs"],
        "output": dict(output),
        "applied": json.loads(json.dumps(applied)),
        "derive": _identity if derive is None else derive,
        "gate_names": gate_names,
        "minimum_legs": minimum,
        # C4 finding 7: the pool material must hold the TRAIN dtype the facts pin
        "input_dtype": facts["train"]["dtype"],
    }
    if gates is not None:
        fields["gates"] = gates
    return family_pool.Exam(**fields)
