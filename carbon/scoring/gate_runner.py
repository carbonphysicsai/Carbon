"""The multi-row gate runner's PURE core (GATE_RUNNER_SPLIT_8421; door-code owns the grade integration).

For one grade and a set of `gate_laws.RelationGate`s, with no I/O and no truths (interface agreed with door-code):

- `plan(gates, scored_inputs, box, seed, count, input_dtype)`: per gate, its bases and partner rows (`gate_laws.rows`, checked), and
  the rows to APPEND after the graded query. A scored-base gate takes its bases from the graded designs inside the box
  and reuses each graded answer as its row 0, so it appends only rows 1..k-1; a fresh gate draws ``count`` bases in
  the box keyed by the grade's seed and its own gate id, and appends all k rows. Each gate owns one contiguous slice
  of the appended rows; the keyed order inside the graded inference is door-code's (rowcheck_plan).
- `verdicts(plan, graded_answers, appended_answers)`: per gate ``{"verdict", "failed_bases", "bases",
  "not_applicable", "worst_margin"}`` at its registered tol (`gate_laws.verdicts`, `gate_laws.margins`).
- `plan_digest(plan)`: the sha256 of the canonical plan, for custody.

The seed is the caller's custody seed (never derived from the graded rows); nothing here draws or keeps one. A gate
whose tol is None refuses at `plan`, before any row is asked (fail closed: never a pass). An off-box (G6) gate refuses
until its off-box region is registered: no G6 formula is posted yet, and the runner chooses no region.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

import numpy as np

from carbon.scoring import gate_laws as gl

#: The domain tag of every keyed draw and of the digest: a change of the scheme is a new tag.
SCHEME = b"carbon.gate-runner.v1"
#: The least seed: the caller's custody seed is at least this many bytes.
SEED_BYTES = 16


@dataclass(frozen=True)
class GatePlan:
    """One gate's part of a plan: ``fresh`` drawn bases, then the scored designs it bases on (``base_index`` into the
    graded designs; None where it uses none), its (n, k, d) input rows in that order, and the slice of the appended rows
    it owns. ``anchored_dropped`` counts the scored designs an anchored set could not ask this gate (None: not
    anchored)."""

    gate_id: str
    base: str
    base_index: tuple | None
    inputs: np.ndarray  # (n, k, d), row 0 the base
    start: int
    stop: int
    fresh: int = 0
    anchored_dropped: int | None = None
    #: bases dropped because a partner rounds back onto the base in the input dtype (model-eval 19098); counted, custody
    collapsed_dropped: int = 0


@dataclass(frozen=True)
class Plan:
    """One grade's gate plan: ``rows`` (m, d) is appended after the graded query (in this order, before door-code's
    keyed placement); ``gates`` holds each gate's part, in the order given."""

    rows: np.ndarray
    gates: tuple
    graded: int  # how many graded designs the plan was built on


def _rng(seed: bytes, label: str) -> np.random.Generator:
    digest = hashlib.sha256(
        SCHEME + b"\0" + seed + b"\0" + label.encode("ascii")
    ).digest()
    return np.random.default_rng(np.frombuffer(digest, dtype="<u4"))


def _in_dtype(rows, input_dtype):
    """``rows`` as the bank holds them: rounded to ``input_dtype`` and read back as float64 (None: unchanged)."""
    if input_dtype is None:
        return rows
    return np.asarray(rows, dtype=np.dtype(input_dtype)).astype(float)


def _moved(rows):
    """Per base and partner, whether the partner differs from its base: (n, k - 1)."""
    return np.any(rows[:, 1:, :] != rows[:, :1, :], axis=2)


def plan(
    gates, scored_inputs, box, seed: bytes, count: int, input_dtype=None, anchored=False
) -> Plan:
    """The grade's gate plan. Refuses (`gate_laws.GateRefused`) on a repeated gate id, a short seed, an unset tol, an
    off-box gate, a scored gate with no graded design inside the box, or any row `gate_laws.rows` refuses.

    ``input_dtype`` is the bank's input dtype (the pack's ``input_dtype``): fresh bases are rounded to it before a law
    makes its partners, and the partners are rounded after, so the planned rows are exactly the rows the model is asked
    and a law's check reads its relation from them, never from the float64 draws. A base with a partner the rounding
    makes equal to it is dropped from that law with its whole group and counted (``collapsed_dropped``; model-eval
    19098): the law would be checked on a step the model never saw. Only a law every base of which collapses refuses
    (``rows_collapse_in_dtype``: its step is below the dtype).

    ``anchored`` (model-eval 11116, 13157, 13280, 13490): every gate also bases on every scored design with all its
    inputs, so a fresh gate takes ``count`` drawn bases plus one per design, in equal halves (``count`` must be the
    number of designs: ``count_not_anchored_count``). A design counts for a gate only when each partner input equals
    its own value or lies in the box (`gate_laws.askable`); otherwise it is never asked for that gate, and counted. A
    design's graded answer is its row 0, so no scored row is asked twice.
    """
    gates = tuple(gates)
    if not gates or not all(isinstance(g, gl.RelationGate) for g in gates):
        raise gl.GateRefused("gates", None)
    if len({g.gate_id for g in gates}) != len(gates):
        raise gl.GateRefused("gate_id_repeated", None)
    if type(seed) is not bytes or len(seed) < SEED_BYTES:
        raise gl.GateRefused("seed", None)
    if not isinstance(box, gl.Box):
        raise gl.GateRefused("box", None)
    if type(count) is not int or count < 1:
        raise gl.GateRefused("count", None)
    d = len(box.lower)
    scored = np.asarray(scored_inputs, dtype=float)
    if scored.ndim != 2 or scored.shape[1] != d or not np.all(np.isfinite(scored)):
        raise gl.GateRefused("scored_inputs", None)
    if anchored and count != scored.shape[0]:
        raise gl.GateRefused("count_not_anchored_count", None)
    inside = np.flatnonzero(box.contains(scored))
    every = np.arange(scored.shape[0])
    parts, chunks, start = [], [], 0
    for gate in gates:
        gid = gate.gate_id
        if gate.tol is None:
            raise gl.GateRefused("tol_unset", gid)
        if gate.base == "offbox":
            raise gl.GateRefused("offbox_region_unregistered", gid)
        if gate.base == "scored":
            chosen = every if anchored else inside
            if chosen.size == 0:
                raise gl.GateRefused("no_scored_base_in_box", gid)
            fresh = 0
            base = scored[chosen]
        else:
            chosen = every if anchored else every[:0]
            fresh = count
            drawn = box.lo + _rng(seed, "bases:" + gid).random((count, d)) * box.width
            base = np.concatenate([_in_dtype(drawn, input_dtype), scored[chosen]])
        loose = chosen.size if anchored else 0
        # one call for both halves: a law that draws without repeating (a sealed sampler) never repeats across them
        made = gl.rows(gate, _rng(seed, "partners:" + gid), base, box, anchored=loose)
        keep = np.ones(len(base), dtype=bool)
        if anchored:
            keep[fresh:] = gl.askable(made[fresh:], box)
            chosen = chosen[keep[fresh:]]
            made = made[keep]
            if gate.base == "scored" and not chosen.size:
                raise gl.GateRefused("no_scored_base_in_box", gid)
        inputs = _in_dtype(made, input_dtype)
        if not np.all(np.isfinite(inputs)):
            raise gl.GateRefused("partners_nonfinite", gid)
        # a base whose partner rounds back onto it in the input dtype is a step the model never saw (model-eval 19098):
        # that base's whole group is dropped from this law and counted (`collapsed_dropped`), never the whole grade.
        # Only a law EVERY base of which collapses refuses: its step is below the dtype (a registration fault).
        collapsed = np.any(_moved(made) & ~_moved(inputs), axis=1)
        if collapsed.size and np.all(collapsed):
            raise gl.GateRefused("rows_collapse_in_dtype", gid)
        reused = gate.base == "scored" or anchored
        if np.any(collapsed):
            held = ~collapsed
            if reused:
                chosen = chosen[held[fresh:]]
            fresh = int(np.sum(held[:fresh]))
            made, inputs = made[held], inputs[held]
            if gate.base == "scored" and not chosen.size:
                raise gl.GateRefused("no_scored_base_in_box", gid)
        index = tuple(int(i) for i in chosen) if reused else None
        chunk = np.concatenate(
            [
                inputs[:fresh].reshape(-1, d),
                inputs[fresh:, 1:, :].reshape(-1, d),
            ]
        )
        dropped = int(loose - chosen.size) if anchored else None
        parts.append(
            GatePlan(
                gid,
                gate.base,
                index,
                inputs,
                start,
                start + len(chunk),
                fresh=fresh,
                anchored_dropped=dropped,
                collapsed_dropped=int(np.sum(collapsed)),
            )
        )
        chunks.append(chunk)
        start += len(chunk)
    rows = np.concatenate(chunks, axis=0) if start else np.zeros((0, d))
    return Plan(rows=rows, gates=tuple(parts), graded=int(scored.shape[0]))


def _outputs(part, graded, appended):
    """The (n, k, m) answers of one gate: its fresh bases' rows as appended, then each scored base's graded answer
    (row 0) with its appended partners."""
    k = part.inputs.shape[1]
    own = appended[part.start : part.stop]
    width = graded.shape[1]
    head = own[: part.fresh * k].reshape(part.fresh, k, width)
    if part.base_index is None:
        return head
    first = graded[np.array(part.base_index, dtype=int)][:, None, :]
    rest = own[part.fresh * k :].reshape(len(part.base_index), k - 1, width)
    return np.concatenate([head, np.concatenate([first, rest], axis=1)], axis=0)


def verdicts(plan_: Plan, gates, graded_answers, appended_answers) -> dict:
    """Per gate ``{"verdict", "failed_bases", "bases", "not_applicable", "worst_margin"}``: FAIL when any base fails
    (a non-finite answer fails), PASS when no base fails and one applies, NOT_APPLICABLE when none applies;
    ``worst_margin`` in tol units for custody (inf for a non-finite answer, None when no base applies). An anchored
    plan adds ``anchored_applicable`` and ``anchored_not_applicable`` (scored designs, per gate).
    """
    by_id = {g.gate_id: g for g in gates}
    if set(by_id) != {p.gate_id for p in plan_.gates}:
        raise gl.GateRefused("gates_differ_from_plan", None)
    graded = np.asarray(graded_answers, dtype=float)
    appended = np.asarray(appended_answers, dtype=float)
    if (
        graded.ndim != 2
        or graded.shape[0] != plan_.graded
        or appended.ndim != 2
        or appended.shape[0] != plan_.rows.shape[0]
        or (appended.shape[0] and appended.shape[1] != graded.shape[1])
    ):
        raise gl.GateRefused("answers_shape", None)
    found = {}
    for part in plan_.gates:
        gate = by_id[part.gate_id]
        outputs = _outputs(part, graded, appended)
        v = gl.verdicts(gate, part.inputs, outputs)
        m = gl.margins(gate, part.inputs, outputs)
        applied = v != gl.NOT_APPLICABLE
        failed = int(np.sum(v == gl.FAIL))
        verdict = (
            gl.FAIL if failed else (gl.PASS if np.any(applied) else gl.NOT_APPLICABLE)
        )
        found[part.gate_id] = {
            "verdict": int(verdict),
            "failed_bases": failed,
            "bases": int(v.size),
            "not_applicable": int(np.sum(~applied)),
            "worst_margin": float(np.max(m[applied])) if np.any(applied) else None,
        }
        if part.collapsed_dropped:
            # custody only (model-eval 19098): bases dropped because a partner collapsed in the input dtype
            found[part.gate_id]["collapsed_dropped"] = int(part.collapsed_dropped)
        if part.anchored_dropped is not None:
            # custody only (13490): a design this law could not be asked, or does not apply to, is not applicable
            held = applied[part.fresh :]
            found[part.gate_id]["anchored_applicable"] = int(np.sum(held))
            found[part.gate_id]["anchored_not_applicable"] = (
                part.anchored_dropped + int(np.sum(~held))
            )
    return found


def plan_digest(plan_: Plan) -> str:
    """``sha256:<hex>`` of the canonical plan: the scheme, the graded count, each gate's id, base, base indices and
    slice, then the appended rows as little-endian float64."""
    head = json.dumps(
        {
            "graded": plan_.graded,
            "gates": [
                [p.gate_id, p.base, list(p.base_index or ()), p.start, p.stop]
                for p in plan_.gates
            ],
            "rows": list(plan_.rows.shape),
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("ascii")
    body = np.ascontiguousarray(plan_.rows, dtype="<f8").tobytes()
    return "sha256:" + hashlib.sha256(SCHEME + b"\0" + head + b"\0" + body).hexdigest()
