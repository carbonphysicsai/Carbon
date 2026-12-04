"""What a pool-only exam of a family registered by data needs and no family owns: its sealed bank, its pool binding, its
adapter and its pack (owner G-LEAD-97; `family_graders` dispatches to it, `pool_only_bank` and `pool_only_pack` do the work).

A family's own pinned module states facts and functions only, as an `Exam`: its names, its derive, how a solver record gives
its truths, its physics gates and its declared applied pack. `Grader` turns them into the two roles a family row names (kit
and grader), so such a module imports nothing but this file and adds no code to the shared grade.

- The module lists `FILES` (this file and the three it runs) and itself in its producer files; a `Grader` without them
  refuses, so a change of any of them moves the family's own digest. The pool grader itself is in no producer identity, as
  for every pool version.
- No scoring rule and no value is here: the physics rule, the menu or row check, the gates' limits and the total are the
  version's `pool_constants.json` row, read by `pool_version` (HUMAN_INPUT until it is there).
- A derived output beside the answer's own is the family's (`Exam.derive`); none is registered as a companion output, because
  that table is shared by every Challenge. So every target's outputs are exactly what `derive` gives, or the bank refuses
  (`TARGET_OUTPUTS`): a target that left one out would refuse every answer, a right one too, as the candidate's failure.

DEVELOPMENT only: no qualification, weight, reward or LIVE authority.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from dataclasses import dataclass

#: The shared producer files of a family that uses this module (names as `physical_dual_pack.producer_digest` reads them).
FILES = (
    "family_pool.py",
    "pool_only_pack.py",
    "sealed_pack_writer.py",
    "../challenge_kit/pool_only_bank.py",
)
#: The one gate every family has: an answer row that is not exactly its outputs, all finite numbers.
FINITE_GATE = "finite_outputs"
#: The schemas of a family's sealed batch and of its evidence.
DOCUMENT_SCHEMA = "carbon.family.sealed-batch-pool-only.v1"
EVIDENCE_SCHEMA = "carbon.family.sealed-batch-pool-only-evidence.v1"
#: A target of the pool material grades other outputs than the family's derive gives (an exam no answer can pass).
TARGET_OUTPUTS = "family_target_outputs_not_the_derived"
#: A solver record whose own outputs fail one of the family's physics gates (a reference fault, never a candidate's).
TRUTH_GATE = "family_truth_fails_its_own_gate"
#: A menu truth that is not what the batch's own record of that design derives.
MENU_TRUTH = "family_menu_truth_differs_from_record"


def _no_gate(_inputs, _answer):
    return ()


@dataclass(frozen=True)
class Exam:
    """One version of a family: facts and functions, all the family's own."""

    challenge: str
    version: str
    #: the family row's ``kind``
    kind: str
    #: the version's sealed evaluation and the pool set case
    evaluation: str
    case_id: str
    #: the producer files: the module's own and `FILES`
    files: tuple
    #: the model row's input names, in order, and the pool box's, a subset of them
    input_names: tuple
    design_names: tuple
    #: the answer row's output names, in order
    outputs: tuple
    #: ``{"quantity", "unit"}`` of the answer, as a pack's accuracy definition states it
    output: dict
    #: the declared applied pack (legs, value weight, combination, decision policy); its own gates are the pool's
    applied: dict
    #: ``(inputs, answer) -> {output: value} | None``: the derived outputs of a finite answer ``{name: value}``; None refuses it
    derive: Callable
    #: the family's physics gates: their names, and ``(inputs, answer) -> the names that fail``
    gate_names: tuple = ()
    gates: Callable = _no_gate
    minimum_legs: tuple = ("A", "D")
    #: the TRAIN input dtype its pool material must hold (C4 finding 7), or None: not checked, as before
    input_dtype: str | None = None


def _answer(exam, raw):
    """``{name: value}`` of a whole finite answer row, or None."""
    try:
        values = [float(v) for v in raw]
    except (TypeError, ValueError):
        return None
    if len(values) != len(exam.outputs) or not all(map(math.isfinite, values)):
        return None
    return dict(zip(exam.outputs, values, strict=True))


class _Adapter:
    """The grader's adapter of one `Exam` (what `physical_dual_pack` and `pool_version.PoolVariant` ask of a module)."""

    POOL_GRADED = True

    def __init__(self, exam):
        from carbon.scoring import pool_only_pack

        self.exam = exam
        self.CHALLENGE, self.VERSION = exam.challenge, exam.version
        self.EVALUATION_VERSION, self.CASE_ID = exam.evaluation, exam.case_id
        self.FILES, self.OUTPUT = exam.files, dict(exam.output)
        self.MINIMUM_LEGS = exam.minimum_legs
        self.Refused = pool_only_pack.Refused
        # one object, so registering the same binding again is a no-op (`pool_version.register_binding`)
        self.binding = self._binding

    @property
    def method(self):
        return f"{self.exam.challenge}-{self.exam.version}-pool-only.v1"

    def input_names(self):
        return list(self.exam.input_names)

    def physics_contract(self):
        """No generated physics contract: the pack's own role is the version's registration."""

    def definition(self, *, bank, train_raw):
        from carbon.scoring import pool_only_pack

        del train_raw
        return pool_only_pack.definition(
            bank, method=self.method, graded_outputs=self.exam.outputs
        )

    def validate_definition(self, definition, *, native_summary_rule=None):
        from carbon.scoring import pool_only_pack

        del native_summary_rule
        return pool_only_pack.validate_definition(
            definition, method=self.method, graded_outputs=self.exam.outputs
        )

    def applied_pack(self, *, bank_rows=(), **_):
        from carbon.scoring import pool_only_pack

        return pool_only_pack.applied_pack(self.exam.applied, bank_rows)

    def measure(self, **arguments):
        from carbon.scoring import pool_only_pack

        return pool_only_pack.measure(**arguments)

    # -- the pool binding

    def derived(self, inputs, raw):
        """The derived outputs of one answer row, or None (an invalid prediction)."""
        answer = _answer(self.exam, raw)
        return None if answer is None else self.exam.derive(dict(inputs), answer)

    def failed(self, inputs, raw):
        answer = _answer(self.exam, raw)
        if answer is None:
            return (FINITE_GATE,)
        return tuple(sorted(self.exam.gates(dict(inputs), answer)))

    def truths(self, inputs, record):
        """The truths a solver record gives: the version's own derive of a row holding the record's outputs."""
        found = self.derived(
            inputs, [record["outputs"][name] for name in self.exam.outputs]
        )
        if found is None:
            raise ValueError("record")
        return found

    def _binding(self):
        """The OFFICIAL pool binding; the proof suite's controls are no part of the official grade, so each refuses."""
        from carbon.scoring import pool_adapters, pool_plugin

        exam = self.exam

        def not_official(*_args, **_kwargs):
            raise pool_adapters.PoolAdapterRefused(
                "proof_suite_input_is_not_part_of_the_official_grade"
            )

        return pool_plugin.ChallengeBinding(
            kind=exam.kind,
            version=exam.version,
            input_names=tuple(exam.input_names),
            design_names=tuple(exam.design_names),
            derive=self.derived,
            raw_u=not_official,
            train_mean_row=not_official,
            serve_good=not_official,
            serve_train=not_official,
            serve_default=not_official,
            train_box=not_official,
            to_model_space=None,
            physics_gates=pool_adapters.PhysicsGates(
                exam.kind,
                exam.version,
                (FINITE_GATE, *exam.gate_names),
                self.failed,
            ),
        )

    def bank_kind(self):
        from carbon.challenge_kit import pool_only_bank

        exam = self.exam
        return pool_only_bank.Kind(
            challenge=exam.challenge,
            version=exam.version,
            kind=exam.kind,
            document_schema=DOCUMENT_SCHEMA,
            evidence_schema=EVIDENCE_SCHEMA,
            population="SEALED_EXAM_POOL_ONLY_FAMILY",
            input_names=tuple(exam.input_names),
            width=len(exam.outputs),
            truths=self.truths,
            record_outputs=tuple(exam.outputs),
            input_dtype=exam.input_dtype,
        )


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _canonical(value):
    from carbon.challenge_kit.physical_pack import _canonical as canonical

    return canonical(value)


def _model_row(adapter, pool, inputs):
    """``inputs`` as the delivered query holds them: in the model's order, in the bank's dtype."""
    import numpy as np

    kind = np.dtype(pool["input_dtype"]).type
    return {name: float(kind(inputs[name])) for name in adapter.exam.input_names}


class Grader:
    """A family's kit and grader over its `Exam`s (one per version). Its module names these attributes as its own."""

    POOL_GRADED = True

    def __init__(self, *exams):
        _require(exams and all(type(e) is Exam for e in exams), "a Grader takes Exams")
        _require(
            len({(e.challenge, e.kind) for e in exams}) == 1
            and len({e.version for e in exams}) == len(exams),
            "one family and one Exam per version",
        )
        for exam in exams:
            _require(
                set(FILES) <= set(exam.files), "an Exam's files must hold FILES whole"
            )
            _require(
                set(exam.design_names) <= set(exam.input_names)
                and len(set(exam.input_names)) == len(exam.input_names)
                and len(set(exam.outputs)) == len(exam.outputs)
                and FINITE_GATE not in exam.gate_names,
                "an Exam's names",
            )
        self._exams = {e.version: _Adapter(e) for e in exams}
        self.CHALLENGE, self.KIND = exams[0].challenge, exams[0].kind
        self.VERSION = exams[-1].version
        self.VERSIONS = {e.version: (e.evaluation, e.case_id) for e in exams}
        self.POOL_VERSIONS = dict(self.VERSIONS)
        self.FILES = tuple(dict.fromkeys(n for e in exams for n in e.files))

    def register_pool(self):
        """Register each version's pool binding (`pool_version.register_binding`: add-only)."""
        from carbon.scoring import pool_version

        for version, adapter in self._exams.items():
            pool_version.register_binding(self.KIND, version, adapter.binding)

    def _of(self, version):
        from carbon.challenge_kit import pool_only_bank

        adapter = self._exams.get(version)
        if adapter is None:
            raise pool_only_bank.PoolOnlyBankRefused("pool_only_version")
        return adapter

    # -- the kit

    def batch(self, rows, *, version, level_rule_sha256=None):
        """``(document, records)`` of ``rows`` (``[(inputs, outputs)]``) in the one form `sealed_bank` takes."""
        from carbon.challenge_kit import pool_only_bank

        return pool_only_bank.batch(
            self._of(version).bank_kind(), rows, level_rule_sha256=level_rule_sha256
        )

    def sealed_bank(self, document, records, *, version, pool=None):
        from carbon.challenge_kit import pool_only_bank

        adapter = self._of(version)
        bank = pool_only_bank.sealed_bank(
            adapter.bank_kind(), document, records, pool=pool
        )
        answers = self._check_targets(adapter, document, records, pool)
        unchecked = self._check_menu(adapter, pool, answers)
        if unchecked is None:
            return bank
        # said in the pack's private evidence: how many menu designs no record of this batch checks
        evidence = {
            **json.loads(bank["solver_evidence"]),
            "menu_designs_without_record": unchecked,
        }
        return {**bank, "solver_evidence": _canonical(evidence)}

    @staticmethod
    def _check_targets(adapter, document, records, pool):
        """Every record's own answer passes the family's physics gates and is one every target grades
        (`pool_grader.graded_answer`, as the grade's validity gate asks it), else the exam is refused before any answer is.
        The gates are asked at the model row the bank holds (its dtype), as the grade asks them. Returns ``{row: derived
        answer}``."""
        from carbon.challenge_kit import pool_only_bank
        from carbon.scoring import pool_grader

        specs = [pool_grader.load_pool(d) for group in pool["sets"] for d in group]
        by_case = {record["case_id"]: record for record in records}
        answers = {}
        for design in document["designs"]:  # (read whole by `sealed_bank`)
            inputs, record = design["inputs"], by_case[design["case_id"]]
            row = _model_row(adapter, pool, inputs)
            raw = [record["outputs"][name] for name in adapter.exam.outputs]
            if adapter.failed(row, raw):
                raise pool_only_bank.PoolOnlyBankRefused(TRUTH_GATE)
            try:
                answer = adapter.truths(inputs, record)
            except (ValueError, KeyError, TypeError):
                raise pool_only_bank.PoolOnlyBankRefused(
                    "pool_only_record_unreadable"
                ) from None
            for spec in specs:
                core = pool_grader.core_prediction(answer, spec)
                if pool_grader.graded_answer(core, spec.outputs) is None:
                    raise pool_only_bank.PoolOnlyBankRefused(TARGET_OUTPUTS)
            answers[tuple(row.values())] = answer
        return answers

    @staticmethod
    def _check_menu(adapter, pool, answers):
        """Every menu design the batch has a record of carries that record's derived answer as its truth, to the accuracy
        truths' own tolerance (`pool_only_bank.TRUTH_REL`), else the exam is refused. A menu design with no record is bound
        by its registered record sha alone: the count of those is returned (None: the version has no menu).
        """
        from carbon.challenge_kit import pool_only_bank
        from carbon.scoring import pool_menu, pool_version

        if pool_version.MENU not in pool:
            return None
        exam = adapter.exam
        tasks = pool_version.menu_tasks(
            pool, pool_version.registered_menu(exam.challenge, exam.version)
        )
        unchecked = set()
        for task in tasks:
            rows, index = pool_menu.task_rows(task, pool["design_names"])
            for inputs, (design_id, duty) in zip(rows, index, strict=True):
                row = _model_row(adapter, pool, inputs)
                answer = answers.get(tuple(row.values()))
                if answer is None:
                    unchecked.add((task.problem.target_id, design_id))
                    continue
                for output, value in task.record.pool[design_id]["truth"].items():
                    # (a task of several duties names its outputs "<duty>/<output>")
                    of, name = output.split("/", 1) if duty else ("", output)
                    if of == duty and not (
                        name in answer and pool_only_bank._same(value, answer[name])
                    ):
                        raise pool_only_bank.PoolOnlyBankRefused(MENU_TRUTH)
        return len(unchecked)

    @staticmethod
    def private_roles(bank):
        """The bank's private roles, byte for byte as every sealed pack's."""
        from carbon.challenge_kit.f02_sealed_pack import private_roles as roles

        return roles(bank)

    # -- the grader

    def adapter(self, version):
        """The pool-graded adapter of exactly ``version``, or None."""
        from carbon.scoring import pool_version

        adapter = self._exams.get(version)
        if adapter is None:
            return None
        return pool_version.variant(
            adapter, version, *self.POOL_VERSIONS[version], challenge_id=self.CHALLENGE
        )

    def adapter_for_bank(self, bank, version):
        from carbon.scoring import pool_only_pack

        if not pool_only_pack.is_pool_bank(bank):
            raise pool_only_pack.Refused("family_bank_population")
        return self.adapter(version)

    def write_sealed_pack(self, root, bank, *, version, **platform):
        """The version's receiver pack: the pool rows only, under this grader."""
        from carbon.scoring import pool_only_pack, sealed_pack_writer

        return sealed_pack_writer.write(
            self.adapter(version),
            self,
            root,
            bank,
            challenge=self.CHALLENGE,
            version=version,
            is_sealed_bank=pool_only_pack.is_pool_bank,
            refusal=pool_only_pack.Refused("family_bank_population"),
            pack_suffix="-pool-only",
            **platform,
        )


__all__ = [
    "DOCUMENT_SCHEMA",
    "FILES",
    "FINITE_GATE",
    "MENU_TRUTH",
    "TARGET_OUTPUTS",
    "TRUTH_GATE",
    "Exam",
    "Grader",
]
