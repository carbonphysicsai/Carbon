"""The multi-row law gates in a pool grade (GATE_RUNNER_SPLIT_8421: registry-a the pure core `gate_runner`, door-code
the grade integration; door-code 10070 piece 3).

A version opts in by a registered `GateSet` builder (`REGISTERED`, keyed by Challenge and version; RB 2.0 and 2.1, so
every other version's grade is unchanged) and a ``gates`` block in its constants row pinning the two sealed documents the builder
takes from the grade's material (`registered`). For such a version each grade:

1. draws its gate rows from a per-grade custody seed (`grade_seed`: HMAC of the host's key and the grade's id, never a
   value a miner sees or the graded rows decide), with `gate_runner.plan` over the version's box and the scored designs;
2. asks them in the SAME graded inference as the bank rows (the receiver half, `ask` and `split`: the host key is a
   purpose key of the host's K_crown, `install_key` / `host_key`; the plan's rows join the bank rows at keyed positions
   of the one query, and the model's answers are split back by position into the bank answers, graded exactly as
   without gates, and the gate answers, staged to the measure with the seed and the plan's digest, `staged`). That
   joined-query form is unused: the receiver runs the SEPARATE pass instead (owner RB20-L1L3-SEPARATE-GATE-PASS:
   `ask_separate`, `separate_for`, `evidence_of`; one fresh instance answers the plan's rows padded with keyed decoys
   to the graded query's row count, every row at a keyed position (`decoy_layout`, review-c 15485), the graded query is
   untouched, and A is the graded answers of the scored designs; each decoy answer must equal its graded answer under
   the version's registered `GateSet.decoy_rule`);
3. grades them here (`grade`): the plan is re-made from the seed and the grade's own scored designs and must have the
   staged digest (a receiver row-order mismatch refuses, never FAILs an honest model; review-c 11576 B); every gate at
   its registered tol; any FAIL of a gate that is not report-only (`GateSet.report_only`, recorded, never failing a
   grade: v2 11039) fails the one mandatory gate `pool_exam.RELATION_GATE`, so the grade is GATE_FAILED, unranked,
   never a penalty. Gate ids and counts only go into the custody record; never a row, an answer or a margin in any
   public field.

Fail closed: a registered gate with no tol, no host key, a seed that is short, answers of another shape, a plan digest
that differs, or rows the bank's dtype cannot hold refuse the GRADE as Carbon's failure (`pool_exam.ExamRefused`, a
typed code), never the candidate's. A version with a registered GateSet and no staged evidence refuses the same way.
"""

from __future__ import annotations

import contextlib
import contextvars
import hashlib
import hmac
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass

import numpy as np

from carbon.scoring import gate_laws as gl
from carbon.scoring import gate_runner as gr

#: The custody record of one grade's gate rows.
RECORD_SCHEMA = "carbon.exam.relation-gates.v1"
#: The domain tag of the per-grade seed: a change of scheme is a new tag.
SEED_SCHEME = b"carbon.relation-gates.seed.v1"
#: The least host key.
KEY_BYTES = 32
#: The purpose label of the host key (`crown_d.derive_key` of the validator host's K_crown, like the menu draw keys).
KEY_LABEL = "relation-gates"
#: The domain tag of the keyed placement of the gate rows in the graded query.
PLACEMENT_SCHEME = b"carbon.relation-gates.placement.v1"
#: The domain tag of the keyed decoys of the separate gate pass (which scored designs pad the batch, and where every row
#: sits in it; review-c 15485): a change of scheme is a new tag.
DECOY_SCHEME = b"carbon.relation-gates.decoys.v1"
#: The domain tag of the keyed per-grade sample of scored designs the laws base on (`sampled_bases`).
BASE_SAMPLE_SCHEME = b"carbon.relation-gates.base-sample.v1"
#: {(challenge id, version): designs per grade}: the versions whose anchored laws are checked on a keyed per-grade
#: sample of the scored designs, not on every one (owner hot fix REMOVE-REPEAT-PASSES-HOTFIX-NOW, 7 Dec 2026: no full
#: extra pass; Lead: about 66 designs, the size of the 1.8 keyed repeat). Every law, tol and decoy rule is unchanged; any
#: law FAIL in the sample fails the gate. Every other version plans on every design.
BASE_SAMPLE = {("f08-ribbed-bracket", "2.1"): 66, ("f08-ribbed-bracket", "2.2"): 66}
#: The decoy rule kinds a version may register (`GateSet.decoy_rule`).
DECOY_RULE_KINDS = ("exact", "u_tolerance")


class RelationGateRefused(ValueError):
    """The gate rows cannot grade: Carbon's failure (pool_exam turns it into ExamRefused)."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class GateSet:
    """One version's registered multi-row laws: the gates (each with its registered tol), the public input box in the
    version's input order, and the fresh bases per gate (``count``). An off-box gate refuses at plan until its region
    is registered (`gate_runner.plan`). ``report_only`` names gates whose verdict is recorded and never fails a grade
    (a gate that fails no planted cheater, model-eval 8646 / 11007); every name must be one of the gates. ``anchored``:
    every gate also bases on every scored design, and ``count`` is their number (`gate_runner.plan`; model-eval 11116,
    13157, 13490). ``decoy_rule`` is the version's REGISTERED rule for the separate pass's decoys (review-c 15485):
    ``{"kind": "exact"}`` (every decoy answer equals its graded answer) or ``{"kind": "u_tolerance", "tol_u": t,
    "u": [U per output]}`` (every output within ``t`` of its graded answer in units of that output's U, ``t`` finite and
    positive, each U finite and positive, in the version's output order); None (no registered rule) refuses the
    separate pass as Carbon's gap (``relation_gate_decoy_rule_unregistered``), never a default.
    """

    gates: tuple
    box: gl.Box
    count: int
    report_only: frozenset = frozenset()
    anchored: bool = False
    decoy_rule: Mapping | None = None
    #: the keyed per-grade sample of scored designs an anchored plan bases on (`BASE_SAMPLE`, `sampled_bases`); None:
    #: every scored design
    base_sample: int | None = None


def _rb_2_0(facts, sampler):
    """RB 2.0's builder, imported when a grade asks (the gate-law modules import this one)."""
    from carbon.scoring.gate_laws import rb_2_0_gate_set

    return rb_2_0_gate_set.build(facts, sampler)


def _rb_2_1(facts, sampler):
    """RB 2.1's builder: RB 2.0's laws, facts form and sampler, with every law graded (L2 included)."""
    from carbon.scoring.gate_laws import rb_2_0_gate_set

    return rb_2_0_gate_set.build(facts, sampler, version="2.1")


def _rb_2_2(facts, sampler):
    """RB 2.2's builder: 24-output laws (L1 tip + gauges, L3 map-free, L2 report-only)."""
    from carbon.scoring.gate_laws import rb_2_2_gate_set

    return rb_2_2_gate_set.build(facts, sampler, version="2.2")


#: {(challenge id, version): (facts, sampler) -> GateSet}. No version grades multi-row laws until its gates, facts and
#: tols are registered (registry-a facts head; model-eval tols, owner veto). A builder gets the grade's two SEALED
#: documents (`pool_version.GATE_FACTS`, `pool_version.GATE_SAMPLER`), each checked against the sha its version's
#: constants row registers (``gates.facts_sha256``, ``gates.sampler_sha256``; door-code 13169), never a default.
#: RB 2.0: L1 and L3 graded, L2 report only (model-eval 18189 (2), exam-rb 18208 and 18280). RB 2.1: L1, L2 and L3
#: graded (owner RELAUNCH-REMOVE-HARD-CASE-SOFTENERS (3)), on its own row's facts and sampler shas.
REGISTERED: Mapping[tuple, Callable[[dict, dict], GateSet]] = {
    ("f08-ribbed-bracket", "2.0"): _rb_2_0,
    ("f08-ribbed-bracket", "2.1"): _rb_2_1,
    ("f08-ribbed-bracket", "2.2"): _rb_2_2,
}


def _sealed(material, key, registered_sha, missing, mismatch, sha256):
    """The grade's sealed document ``key``, checked against its registered sha, or `RelationGateRefused`."""
    if key not in material or material[key] is None:
        raise RelationGateRefused(missing)
    document = material[key]
    try:
        found = sha256(document)
    except (TypeError, ValueError):
        raise RelationGateRefused(mismatch) from None
    if not hmac.compare_digest(found, registered_sha):
        raise RelationGateRefused(mismatch)
    return document


def _override_without_gates(challenge_id, version):
    """Whether this process reads the version's TESTNET OVERRIDE row (`standin_rows.STANDIN_OVERRIDES`, only on an
    explicitly testnet door), which replaces its real row there: a public stand-in pack has no sealed gate documents, so
    that row registers no ``gates`` block and its stand-in grade is the gate-free one. Anywhere else a registered builder
    without a block refuses."""
    from carbon.challenge_kit import standin_rows

    return (
        standin_rows.explicit_testnet()
        and (challenge_id, version) in standin_rows.STANDIN_OVERRIDES
    )


def registered(challenge_id, version, material=None):
    """The version's `GateSet` built from the grade's sealed ``material``, or None: its constants row registers no
    ``gates`` block and no builder is registered (its grade is unchanged). Refuses (`RelationGateRefused`, Carbon's) a
    builder without a registered block (``gate_facts_unregistered``: never built from defaults), a block without a
    builder, gate documents in a version that registers none, and a missing, mismatched or malformed document.
    """
    from carbon.scoring import pool_exam, pool_version

    build = REGISTERED.get((challenge_id, version))
    material = {} if material is None else material
    try:
        gates = pool_version.registered_gates(challenge_id, version)
    except pool_exam.ExamRefused as refused:
        raise RelationGateRefused(refused.code) from None
    if gates is None:
        if build is not None and not _override_without_gates(challenge_id, version):
            raise RelationGateRefused("gate_facts_unregistered")
        if (
            material.get(pool_version.GATE_FACTS) is not None
            or material.get(pool_version.GATE_SAMPLER) is not None
        ):
            raise RelationGateRefused("gate_documents_without_a_registration")
        return None
    if build is None:
        raise RelationGateRefused("relation_gate_builder_unregistered")
    facts = _sealed(
        material,
        pool_version.GATE_FACTS,
        gates["facts_sha256"],
        "gate_facts_missing",
        "gate_facts_sha_mismatch",
        pool_version.gate_document_sha256,
    )
    if not pool_version.gate_facts_ok(facts):
        raise RelationGateRefused("gate_facts_malformed")
    sampler = _sealed(
        material,
        pool_version.GATE_SAMPLER,
        gates["sampler_sha256"],
        "gate_sampler_missing",
        "gate_sampler_sha_mismatch",
        pool_version.gate_document_sha256,
    )
    if not pool_version.gate_sampler_ok(sampler):
        raise RelationGateRefused("gate_sampler_malformed")
    gate_set = build(facts, sampler)
    if not isinstance(gate_set, GateSet):
        raise RelationGateRefused("relation_gate_set_invalid")
    sample = BASE_SAMPLE.get((challenge_id, version))
    if sample is not None:
        import dataclasses

        gate_set = dataclasses.replace(gate_set, base_sample=sample)
    return gate_set


def grade_seed(key: bytes, grade_id: str) -> bytes:
    """The per-grade custody seed: HMAC-SHA256(host key, scheme | grade id). Custody only."""
    if type(key) is not bytes or len(key) < KEY_BYTES:
        raise RelationGateRefused("relation_gate_key_unavailable")
    if type(grade_id) is not str or not grade_id or not grade_id.isascii():
        raise RelationGateRefused("relation_gate_grade_id_invalid")
    return hmac.new(
        key, SEED_SCHEME + b"\0" + grade_id.encode("ascii"), hashlib.sha256
    ).digest()


_HOST_KEY = None


def install_key(k_crown):
    """Install the host key from the validator host's K_crown (receiver start, beside the menu draw keys):
    ``crown_d.derive_key(K_crown, KEY_LABEL)``. ``None`` turns it off. Held in this process only, never written.
    """
    global _HOST_KEY
    if k_crown is None:
        _HOST_KEY = None
        return
    from carbon.scoring import crown_d

    try:
        _HOST_KEY = crown_d.derive_key(k_crown, KEY_LABEL)
    except crown_d.CrownDRefused:
        _HOST_KEY = None
        raise RelationGateRefused("relation_gate_key_invalid") from None


def host_key():
    """The installed host key, or `RelationGateRefused("relation_gate_key_unavailable")` (Carbon's gap; never a
    default key)."""
    if type(_HOST_KEY) is not bytes or len(_HOST_KEY) < KEY_BYTES:
        raise RelationGateRefused("relation_gate_key_unavailable")
    return _HOST_KEY


def sampled_bases(seed: bytes, scored_count: int, size: int) -> np.ndarray:
    """The grade's keyed sample of scored designs an anchored plan bases on: ``min(size, scored_count)`` distinct
    indices, ascending, drawn from the per-grade custody seed (`BASE_SAMPLE_SCHEME`), so no miner can know which designs
    a grade's laws are checked on. Custody only."""
    if not (_count(scored_count) and type(size) is int and size >= 1):
        raise RelationGateRefused("relation_gate_base_sample_invalid")
    if type(seed) is not bytes or len(seed) < KEY_BYTES:
        raise RelationGateRefused("relation_gate_seed_invalid")
    digest = hashlib.sha256(BASE_SAMPLE_SCHEME + b"\0" + seed).digest()
    rng = np.random.default_rng(np.frombuffer(digest, dtype="<u4"))
    take = min(size, scored_count)
    return np.sort(rng.choice(scored_count, size=take, replace=False))


def plan(gate_set: GateSet, seed: bytes, scored_rows, input_dtype=None):
    """The grade's gate plan (`gate_runner.plan`): ``rows`` is what the receiver appends to the graded query, rounded to
    the bank's ``input_dtype`` (the receiver passes the same one the grade is given, or the plans differ); every
    refusal is Carbon's (`RelationGateRefused`).

    A version with a registered ``base_sample`` (`BASE_SAMPLE`; owner hot fix, 7 Dec 2026) plans its anchored laws on
    a keyed per-grade sample of the scored designs (`sampled_bases`) with as many fresh bases, in place of every design:
    the plan is made on the sampled designs and its base indices are mapped back to the full scored list, so every
    reader (the receiver's ask, the grade's re-made plan, the graded answers by base index) is unchanged.
    """
    import dataclasses

    sample = gate_set.base_sample
    try:
        if sample is None:
            return gr.plan(
                gate_set.gates,
                scored_rows,
                gate_set.box,
                seed,
                gate_set.count,
                input_dtype,
                anchored=gate_set.anchored,
            )
        if not gate_set.anchored:
            raise RelationGateRefused("relation_gate_base_sample_needs_anchored")
        scored = np.asarray(scored_rows, dtype=float)
        if scored.ndim != 2:
            raise gl.GateRefused("scored_inputs", None)
        chosen = sampled_bases(seed, scored.shape[0], sample)
        made = gr.plan(
            gate_set.gates,
            scored[chosen],
            gate_set.box,
            seed,
            len(chosen),
            input_dtype,
            anchored=True,
        )
    except gl.GateRefused as refused:
        raise RelationGateRefused("relation_gate_refused_" + refused.code) from None
    return dataclasses.replace(
        made,
        graded=int(scored.shape[0]),
        gates=tuple(
            dataclasses.replace(
                part,
                base_index=(
                    None
                    if part.base_index is None
                    else tuple(int(chosen[i]) for i in part.base_index)
                ),
            )
            for part in made.gates
        ),
    )


def representable(plan_, input_dtype):
    """True when every appended gate row survives the bank's input dtype unchanged (a rounded partner row would grade
    a law on rows the model was never asked). None: no rounding."""
    if input_dtype is None:
        return True
    rows = np.asarray(plan_.rows, dtype=float)
    return bool(np.array_equal(rows.astype(np.dtype(input_dtype)).astype(float), rows))


@dataclass(frozen=True)
class Asked:
    """One grade's graded query with its gate rows placed in it (`ask`): ``query`` is what the ONE graded inference
    asks; ``bank_positions[i]`` is the query position of bank row i and ``gate_positions[j]`` that of ``plan.rows[j]``.
    Custody only (the positions, the seed and the digest never reach a miner surface).
    """

    query: np.ndarray
    bank_positions: np.ndarray
    gate_positions: np.ndarray
    seed: bytes
    plan_digest: str


def _placement(seed, rows):
    """A keyed permutation of ``rows`` query positions: query position p holds combined row ``order[p]`` (the bank rows
    first, then the plan's rows)."""
    digest = hmac.new(seed, PLACEMENT_SCHEME, hashlib.sha256).digest()
    return np.random.default_rng(np.frombuffer(digest, dtype="<u4")).permutation(rows)


def ask(gate_set: GateSet, key, grade_id, bank, scored_rows, input_dtype=None):
    """The joined-query receiver half (unused: the receiver runs `ask_separate`): the grade's `Asked` query. ``key``
    is the host key (`host_key`), ``grade_id`` the grade's id (one per grade attempt, so a retry re-makes the same plan), ``bank`` the bank rows (n, d) in the version's input
    order, exactly as the graded inference would ask them, ``scored_rows`` the graded designs the measure grades on and
    ``input_dtype`` the pack material's input dtype (the same the measure is given, or the plans differ and the grade
    refuses on the digest). Every refusal is Carbon's (`RelationGateRefused`)."""
    seed = grade_seed(key, grade_id)
    plan_ = plan(gate_set, seed, scored_rows, input_dtype)
    if not representable(plan_, input_dtype):
        raise RelationGateRefused("relation_gate_rows_not_representable")
    if not isinstance(bank, np.ndarray) or bank.ndim != 2 or not len(bank):
        raise RelationGateRefused("relation_gate_query_unreadable")
    rows = np.asarray(plan_.rows, dtype=float)
    if rows.shape[1] != bank.shape[1] or (
        input_dtype is not None and bank.dtype != np.dtype(input_dtype)
    ):
        raise RelationGateRefused("relation_gate_query_contract_changed")
    if not representable(plan_, bank.dtype):
        raise RelationGateRefused("relation_gate_rows_not_representable")
    n, m = len(bank), len(rows)
    order = _placement(seed, n + m)
    query = np.concatenate([bank, rows.astype(bank.dtype)], axis=0)[order]
    where = np.empty(n + m, dtype=np.int64)
    where[order] = np.arange(n + m)
    return Asked(
        query=query,
        bank_positions=where[:n],
        gate_positions=where[n:],
        seed=seed,
        plan_digest=gr.plan_digest(plan_),
    )


def ask_for(
    challenge_id, version, material, grade_id, bank, scored_rows, input_dtype=None
):
    """The receiver's one call per grade: None for a version that registers no GateSet (its query, its answers and its
    grade are unchanged, nothing is staged and no key is read), else its `ask` with the installed host key. Every
    refusal is Carbon's (`RelationGateRefused`)."""
    gate_set = registered(challenge_id, version, material)
    if gate_set is None:
        return None
    return ask(gate_set, host_key(), grade_id, bank, scored_rows, input_dtype)


def split(asked: Asked, answers):
    """``(bank answers, evidence)`` of the one graded inference's ``answers`` to ``asked.query``: the bank answers in
    bank order (graded exactly as a grade without gates), and the staged evidence ``{"seed", "answers", "plan_digest"}``
    with the gate answers in ``plan.rows`` order. Answers of another length refuse (Carbon's).
    """
    try:
        found = np.asarray(answers, dtype=float)
    except (TypeError, ValueError):
        raise RelationGateRefused("relation_gate_answers_unreadable") from None
    if found.ndim < 1 or found.shape[0] != len(asked.query):
        raise RelationGateRefused("relation_gate_answers_split")
    return found[asked.bank_positions], {
        "seed": asked.seed,
        "answers": found[asked.gate_positions].tolist(),
        "plan_digest": asked.plan_digest,
    }


def _count(value):
    return type(value) is int and value >= 0


#: The least decoys every batch of a separate pass holds (review-c 19096 (2): no batch may be all gate rows): structural,
#: not a science value: model-eval may register a larger number; any number changes only how many batches are asked.
MIN_DECOYS_PER_BATCH = 1


def gate_batches(plan_rows_count, graded_count):
    """How many separate batches of exactly ``graded_count`` rows one grade's gate pass asks: the fewest that hold the
    plan while leaving `MIN_DECOYS_PER_BATCH` decoys in every batch, at least one (B12, Lead 19082: an anchored plan is
    many times the graded query; each batch keeps the graded query's own size, review-c 15485). A plan with rows and a
    graded query too small to hold a gate row beside the decoys refuses (Carbon's)."""
    if not (_count(plan_rows_count) and _count(graded_count)):
        raise RelationGateRefused("relation_gate_batch_count_invalid")
    if not plan_rows_count:
        return 1
    room = graded_count - MIN_DECOYS_PER_BATCH
    if room < 1:
        raise RelationGateRefused("relation_gate_batch_count_invalid")
    return -(-plan_rows_count // room)


def batch_decoys(order, plan_rows_count, graded_count):
    """The decoys in each batch of a layout's ``order`` (`decoy_layout`), in batch order: custody counts."""
    order = np.asarray(order)
    if not graded_count:
        return [0]
    counts = []
    for b in range(max(1, len(order) // graded_count)):
        batch = order[b * graded_count : (b + 1) * graded_count]
        counts.append(int(np.sum(batch >= plan_rows_count)))
    return counts


def decoy_layout(seed, plan_rows_count, scored_count, graded_count):
    """``(decoy_indices, order)`` of one grade's padded separate pass (review-c 15485), keyed by the custody seed (HMAC
    with `DECOY_SCHEME`, as `_placement`). The pass is `gate_batches` batches of exactly ``graded_count`` rows each, the
    graded query's row count, so ``total = batches x graded_count`` positions: ``decoy_indices`` are the
    ``total - plan_rows_count`` scored designs (indices into the scored rows; distinct when there are enough, else drawn
    with replacement) that pad the plan, and ``order`` the layout: position p holds combined row ``order[p]`` (the
    plan's rows first, then the decoys), and batch b is positions ``[b x graded_count, (b + 1) x graded_count)``.

    One batch: ``order`` is a keyed permutation of its positions, the same draws as always. More batches: the plan rows
    are dealt to the batches in a keyed order as evenly as possible (the batches that take one more are keyed), so every
    batch holds at least `MIN_DECOYS_PER_BATCH` decoys (review-c 19096 (2)); a base and its partners may sit in
    different batches (model-eval 19098 accepted (3)); each batch's rows are then a keyed permutation of its positions.
    Pure; every refusal is Carbon's.
    """
    if type(seed) is not bytes or not seed:
        raise RelationGateRefused("relation_gate_seed_invalid")
    if not (_count(plan_rows_count) and _count(scored_count) and _count(graded_count)):
        raise RelationGateRefused("relation_gate_batch_count_invalid")
    batches = gate_batches(plan_rows_count, graded_count)
    total = batches * graded_count
    decoys = total - plan_rows_count
    if decoys and not scored_count:
        raise RelationGateRefused("relation_gate_decoys_unavailable")
    digest = hmac.new(seed, DECOY_SCHEME, hashlib.sha256).digest()
    rng = np.random.default_rng(np.frombuffer(digest, dtype="<u4"))
    if decoys <= scored_count:
        indices = rng.permutation(scored_count)[:decoys]
    else:
        indices = rng.integers(0, scored_count, size=decoys)
    if batches == 1:
        order = rng.permutation(total)
        return np.asarray(indices, dtype=np.int64), np.asarray(order, dtype=np.int64)
    share, extra = divmod(plan_rows_count, batches)
    plus = np.zeros(batches, dtype=bool)
    plus[rng.permutation(batches)[:extra]] = True
    dealt = rng.permutation(plan_rows_count)
    order = np.empty(total, dtype=np.int64)
    taken_plan = taken_decoys = 0
    for b in range(batches):
        gate_rows = share + int(plus[b])
        decoy_rows = graded_count - gate_rows
        members = np.concatenate(
            [
                dealt[taken_plan : taken_plan + gate_rows],
                plan_rows_count + np.arange(taken_decoys, taken_decoys + decoy_rows),
            ]
        )
        taken_plan += gate_rows
        taken_decoys += decoy_rows
        order[b * graded_count : (b + 1) * graded_count] = members[
            rng.permutation(graded_count)
        ]
    return np.asarray(indices, dtype=np.int64), order


def _positions(order, plan_rows_count):
    """``(gate_positions, decoy_positions)`` of a layout's ``order``: the batch position of each plan row, in plan
    order, and of each decoy, in decoy order."""
    where = np.empty(len(order), dtype=np.int64)
    where[order] = np.arange(len(order))
    return where[:plan_rows_count], where[plan_rows_count:]


def _decoy_rule(rule):
    """``(kind, tol_u, u)`` of a registered decoy rule (`GateSet.decoy_rule`), or `RelationGateRefused` (Carbon's): no
    rule is ``relation_gate_decoy_rule_unregistered``, a rule of another shape ``relation_gate_decoy_rule_invalid``.
    """
    if rule is None:
        raise RelationGateRefused("relation_gate_decoy_rule_unregistered")
    if not isinstance(rule, Mapping) or rule.get("kind") not in DECOY_RULE_KINDS:
        raise RelationGateRefused("relation_gate_decoy_rule_invalid")
    if rule["kind"] == "exact":
        if set(rule) != {"kind"}:
            raise RelationGateRefused("relation_gate_decoy_rule_invalid")
        return "exact", None, None
    tol, u = rule.get("tol_u"), rule.get("u")
    ok = (
        set(rule) == {"kind", "tol_u", "u"}
        and type(tol) in (int, float)
        and math.isfinite(tol)
        and tol > 0
        and isinstance(u, (list, tuple))
        and len(u) > 0
        and all(type(v) in (int, float) and math.isfinite(v) and v > 0 for v in u)
    )
    if not ok:
        raise RelationGateRefused("relation_gate_decoy_rule_invalid")
    return "u_tolerance", float(tol), np.asarray(u, dtype=float)


@dataclass(frozen=True)
class SeparateAsk:
    """One grade's SEPARATE gate pass (owner RB20-L1L3-SEPARATE-GATE-PASS): ``rows`` is what fresh instances of the
    built model are asked, in the bank's input dtype: the plan's rows padded with keyed decoys (scored designs, whose
    answers must equal their graded answers under the version's decoy rule) to `batches` batches of exactly
    ``graded_count`` rows each, the graded query's row count, every row at a keyed position (`decoy_layout`; review-c
    15485: a batch-aware model cannot tell a gate batch from the graded one by its size). Batch b is
    ``rows[b * graded_count:(b + 1) * graded_count]``, asked of its own fresh instance; the answers are joined in
    ``rows`` order. ``gate_positions[j]`` is the position of ``plan.rows[j]``, ``decoy_positions[i]`` that of decoy i,
    the scored design ``decoy_indices[i]``. The graded query is untouched, and the gates' A rows are the graded answers
    of the scored designs (`grade`). Custody only (the rows, positions, indices, the seed and the digest never reach a
    miner surface).
    """

    rows: np.ndarray
    seed: bytes
    plan_digest: str
    gate_positions: np.ndarray
    decoy_positions: np.ndarray
    decoy_indices: np.ndarray
    graded_count: int

    @property
    def batches(self):
        """How many batches of ``graded_count`` rows ``rows`` holds (`gate_batches`)."""
        return len(self.rows) // self.graded_count if self.graded_count else 1

    def batch(self, index):
        """Batch ``index``: ``graded_count`` consecutive rows of ``rows``."""
        if not (type(index) is int and 0 <= index < self.batches):
            raise RelationGateRefused("relation_gate_batch_index_invalid")
        size = self.graded_count
        return self.rows[index * size : (index + 1) * size]


def ask_separate(
    gate_set: GateSet, key, grade_id, scored_rows, graded_count, input_dtype=None
):
    """The separate-pass receiver half: the grade's `SeparateAsk`. ``key`` is the host key (`host_key`), ``grade_id``
    the grade's id (stable across a retry, so the plan is re-made the same), ``scored_rows`` the graded designs the
    measure grades on (`pool_exam.relation_scored_rows`), ``graded_count`` the graded query's row count (the padded
    batch's size) and ``input_dtype`` the pack material's input dtype (the same the measure is given, or the plans
    differ and the grade refuses on the digest). A set with no registered decoy rule refuses before anything is asked
    (``relation_gate_decoy_rule_unregistered``). Every refusal is Carbon's (`RelationGateRefused`).
    """
    _decoy_rule(gate_set.decoy_rule)
    seed = grade_seed(key, grade_id)
    plan_ = plan(gate_set, seed, scored_rows, input_dtype)
    if not representable(plan_, input_dtype):
        raise RelationGateRefused("relation_gate_rows_not_representable")
    rows = np.asarray(plan_.rows, dtype=float)
    scored = np.asarray(scored_rows, dtype=float)
    if rows.ndim != 2 or scored.ndim != 2 or scored.shape[1] != rows.shape[1]:
        raise RelationGateRefused("relation_gate_query_unreadable")
    indices, order = decoy_layout(seed, len(rows), len(scored), graded_count)
    batch = np.concatenate([rows, scored[indices]], axis=0)
    if input_dtype is not None:
        cast = batch.astype(np.dtype(input_dtype))
        if not np.array_equal(cast.astype(float), batch):
            raise RelationGateRefused("relation_gate_rows_not_representable")
        batch = cast
    gate_positions, decoy_positions = _positions(order, len(rows))
    return SeparateAsk(
        rows=np.ascontiguousarray(batch[order]),
        seed=seed,
        plan_digest=gr.plan_digest(plan_),
        gate_positions=gate_positions,
        decoy_positions=decoy_positions,
        decoy_indices=indices,
        graded_count=graded_count,
    )


def separate_for(
    challenge_id,
    version,
    material,
    grade_id,
    scored_rows,
    graded_count,
    input_dtype=None,
):
    """The receiver's one call per grade in the separate-pass form: None for a version that registers no GateSet
    (nothing is asked or staged and no key is read), else its `ask_separate` with the installed host key. Every
    refusal is Carbon's (`RelationGateRefused`)."""
    gate_set = registered(challenge_id, version, material)
    if gate_set is None:
        return None
    return ask_separate(
        gate_set, host_key(), grade_id, scored_rows, graded_count, input_dtype
    )


def evidence_of(asked: SeparateAsk, answers):
    """The staged evidence ``{"seed", "answers", "plan_digest", "decoys": {"answers"}, "graded_count"}`` of the separate
    pass's ``answers`` to ``asked.rows`` (in batch order): the gate answers in ``plan.rows`` order and the decoy answers
    in decoy order. Answers of another row count refuse (Carbon's)."""
    try:
        found = np.asarray(answers, dtype=float)
    except (TypeError, ValueError):
        raise RelationGateRefused("relation_gate_answers_unreadable") from None
    if found.ndim < 1 or found.shape[0] != asked.rows.shape[0]:
        raise RelationGateRefused("relation_gate_answers_split")
    return {
        "seed": asked.seed,
        "answers": found[asked.gate_positions].tolist(),
        "plan_digest": asked.plan_digest,
        "decoys": {"answers": found[asked.decoy_positions].tolist()},
        "graded_count": int(asked.graded_count),
    }


_STAGED = contextvars.ContextVar("carbon_relation_gate_evidence", default=None)


@contextlib.contextmanager
def staged(evidence):
    """Stage one grade's gate evidence ``{"seed": bytes, "answers": [[float]], "plan_digest": str}`` (the model's raw
    answers to the plan's rows, in ``plan.rows`` order, and the digest of the plan the receiver asked, `split`) for the
    measure; None stages nothing (every version without gates).
    """
    token = _STAGED.set(evidence)
    try:
        yield
    finally:
        _STAGED.reset(token)


def take():
    """The staged evidence, or None."""
    return _STAGED.get()


def _finite_or_none(value):
    return value if value is None or math.isfinite(value) else None


_JOINED_EVIDENCE = frozenset({"seed", "answers", "plan_digest"})
_SEPARATE_EVIDENCE = _JOINED_EVIDENCE | {"decoys", "graded_count"}


def _decoys_mismatched(rule, decoy_answers, expected):
    """The number of decoys whose answer is not its graded answer under the registered ``rule`` (a non-finite decoy
    answer never matches). A registered ``u`` covers the graded outputs then one trust column each; an answer exactly
    half that wide (the graded outputs only, which the interface also admits) is compared on the first half of ``u``
    (review-c 19103). Any other width refuses (Carbon's)."""
    kind, tol, u = rule
    finite = np.all(np.isfinite(decoy_answers), axis=1)
    if kind == "exact":
        same = np.all(decoy_answers == expected, axis=1)
    else:
        width = decoy_answers.shape[1]
        if u.shape == (2 * width,):
            u = u[:width]
        if u.shape != (width,):
            raise RelationGateRefused("relation_gate_decoy_rule_invalid")
        with np.errstate(invalid="ignore"):
            same = np.all(np.abs(decoy_answers - expected) / u <= tol, axis=1)
    return int(np.count_nonzero(~(finite & same)))


def grade(
    gate_set: GateSet,
    evidence,
    scored_rows,
    graded_answers,
    input_dtype=None,
    graded_count=None,
):
    """``(passed, record)`` of one grade's gate rows. ``scored_rows`` are the graded designs as asked and
    ``graded_answers`` the model's raw answers to them from the graded inference (a scored gate's row 0). ``record`` is
    custody only: per gate id its verdict, failed, total and not-applicable base counts and its worst margin in tol
    units (None when no base applied or the margin is unbounded, ``margin_unbounded`` saying which; an anchored set also
    counts the scored designs each gate could and could not use), plus the plan's digest, and the sorted report-only
    gate ids when the set has any (recorded, never deciding ``passed``). Refuses
    (`RelationGateRefused`) on missing or malformed evidence, a plan whose digest is not the staged one (the receiver
    asked other rows or another order: ``relation_gate_plan_digest_mismatch``), a report-only name that is no gate,
    and any gate refusal.

    Separate-pass evidence (``decoys`` and ``graded_count``, `evidence_of`; review-c 15485): the decoy layout is re-made
    from the seed, the plan, the scored rows and the staged ``graded_count`` (which must be ``graded_count`` when the
    measure gives one: ``relation_gate_batch_count_mismatch``), and every decoy answer must equal the graded answer of
    its scored design under the set's registered ``decoy_rule``; any mismatch (a NaN included) FAILs the set, recorded
    as ``record["decoys"] = {"checked", "mismatched"}`` (counts only). A set with no registered rule refuses such
    evidence (``relation_gate_decoy_rule_unregistered``), a set with one refuses evidence without decoys or with
    malformed decoys (``relation_gate_decoy_evidence_unavailable``): Carbon's, never the candidate's.
    """
    if (
        type(evidence) is not dict
        or set(evidence) not in (_JOINED_EVIDENCE, _SEPARATE_EVIDENCE)
        or type(evidence["seed"]) is not bytes
        or type(evidence["plan_digest"]) is not str
    ):
        raise RelationGateRefused("relation_gate_evidence_unavailable")
    separate = "decoys" in evidence
    rule = None
    if separate or gate_set.decoy_rule is not None:
        rule = _decoy_rule(gate_set.decoy_rule)
        staged_count = evidence.get("graded_count")
        if (
            not separate
            or type(evidence["decoys"]) is not dict
            or set(evidence["decoys"]) != {"answers"}
            or not _count(staged_count)
        ):
            raise RelationGateRefused("relation_gate_decoy_evidence_unavailable")
        if graded_count is not None and staged_count != graded_count:
            raise RelationGateRefused("relation_gate_batch_count_mismatch")
    report_only = gate_set.report_only
    if not isinstance(report_only, frozenset) or not report_only <= {
        g.gate_id for g in gate_set.gates
    }:
        raise RelationGateRefused("relation_gate_report_only_unknown")
    plan_ = plan(gate_set, evidence["seed"], scored_rows, input_dtype)
    if not representable(plan_, input_dtype):
        raise RelationGateRefused("relation_gate_rows_not_representable")
    if not hmac.compare_digest(
        evidence["plan_digest"].encode("ascii", "replace"),
        gr.plan_digest(plan_).encode("ascii"),
    ):
        raise RelationGateRefused("relation_gate_plan_digest_mismatch")
    try:
        answers = np.asarray(evidence["answers"], dtype=float)
        graded = np.asarray(graded_answers, dtype=float)
    except (TypeError, ValueError):
        raise RelationGateRefused("relation_gate_answers_unreadable") from None
    if answers.size == 0 and plan_.rows.shape[0] == 0:
        answers = answers.reshape(0, graded.shape[1] if graded.ndim == 2 else 0)
    try:
        found = gr.verdicts(plan_, gate_set.gates, graded, answers)
    except gl.GateRefused as refused:
        raise RelationGateRefused("relation_gate_refused_" + refused.code) from None
    gates = {}
    for gate_id, one in found.items():
        worst = one["worst_margin"]
        gates[gate_id] = {
            "verdict": _VERDICT_NAMES[one["verdict"]],
            "failed_bases": one["failed_bases"],
            "bases": one["bases"],
            "not_applicable": one["not_applicable"],
            "worst_margin": _finite_or_none(worst),
            "margin_unbounded": worst is not None and not math.isfinite(worst),
        }
        for count_key in (
            "anchored_applicable",
            "anchored_not_applicable",
            "collapsed_dropped",
        ):
            if count_key in one:
                gates[gate_id][count_key] = one[count_key]
    record = {
        "schema": RECORD_SCHEMA,
        "plan_sha256": gr.plan_digest(plan_),
        "rows": int(plan_.rows.shape[0]),
        "gates": gates,
    }
    if report_only:
        record["report_only"] = sorted(report_only)
    passed = all(
        one["verdict"] != "FAIL"
        for gate_id, one in gates.items()
        if gate_id not in report_only
    )
    if rule is not None:
        scored_count = len(np.asarray(scored_rows, dtype=float))
        indices, order = decoy_layout(
            evidence["seed"],
            int(plan_.rows.shape[0]),
            scored_count,
            evidence["graded_count"],
        )
        # custody only (review-c 19096, model-eval 19098): how many batches the pass asked, and the decoys in each
        record["batches"] = {
            "count": gate_batches(int(plan_.rows.shape[0]), evidence["graded_count"]),
            "decoys": batch_decoys(
                order, int(plan_.rows.shape[0]), evidence["graded_count"]
            ),
        }
        if graded.ndim != 2 or graded.shape[0] != scored_count:
            raise RelationGateRefused("relation_gate_answers_split")
        try:
            decoy_answers = np.asarray(evidence["decoys"]["answers"], dtype=float)
        except (TypeError, ValueError):
            raise RelationGateRefused(
                "relation_gate_decoy_evidence_unavailable"
            ) from None
        if decoy_answers.size == 0 and not len(indices):
            decoy_answers = decoy_answers.reshape(0, graded.shape[1])
        if decoy_answers.shape != (len(indices), graded.shape[1]):
            raise RelationGateRefused("relation_gate_decoy_evidence_unavailable")
        mismatched = _decoys_mismatched(rule, decoy_answers, graded[indices])
        record["decoys"] = {"checked": len(indices), "mismatched": mismatched}
        passed = passed and mismatched == 0
    return passed, record


_VERDICT_NAMES = {gl.PASS: "PASS", gl.FAIL: "FAIL", gl.NOT_APPLICABLE: "NOT_APPLICABLE"}
