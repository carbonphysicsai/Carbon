"""Each miner's private-exam Ladder documents, stored and served
(OWNER-GRADE-FEEDBACK-LADDER-01, the serving lane of
`carbon.scoring.grade_feedback`).

One row per (hotkey, Challenge, exam) holding two documents, each exactly as
the builder emits it: ``best``, the ladder state (`grade_feedback.next_best`,
the last IMPROVED document, or none yet), and ``latest``, what the most recent
graded result showed (`ladder_feedback`, any of the builder's statuses, so a
GATE_FAILED result reaches the miner with its registered gate names). Nothing
else is stored, and nothing else is served: a document leaves this module only
after the builder's own allow-list (`FIELDS`, `SCHEMA`, and IMPROVED for the
best or any of `STATUSES` for the latest) is checked again.

The exam is keyed by the sealed evaluation pack digest, as the exam cap keys
its counts, so a rotated bank starts a fresh ladder even under an unchanged
evaluation version. The document's own ``exam_version`` is the registered
evaluation version.

The step is the builder's, max(eta, the Challenge's registered rebuild
noise): ``record`` takes that registration in the KOTH comparator's own shape
(``{"value", "measurement_digest"}``, KOTH-TAKEOVER-RULE-01 §1) or None when
none is registered, and has no default, so it cannot be left out.

The table sits beside the exam cap's in the receiver's owner-only
`AttemptLedger` file.

Rows are keyed by the sealed evaluation version, not the construction version
(`ladder_feedback_v2`; Validator, no-limits binding, KOTH and Ladder
continuity): a construction-only version bump (graph route v2) keeps a
miner's ladder on the same exam. Rows written before keyed the construction
version (`ladder_feedback`); they keep their meaning, are read through the
version -> evaluation map (`scoring.sealed_versions`) and are never rewritten
or rescored.
"""

from __future__ import annotations

import json
import math
import os
import sqlite3

from carbon.challenge_validator.ledger import LEDGER_BUSY_SECONDS
from carbon.scoring import grade_feedback as gf

DDL = """
CREATE TABLE IF NOT EXISTS ladder_feedback(
    hotkey TEXT NOT NULL,
    challenge_id TEXT NOT NULL,
    challenge_version TEXT NOT NULL,
    exam_key TEXT NOT NULL,
    best TEXT,
    latest TEXT NOT NULL,
    updated_ns INTEGER NOT NULL,
    PRIMARY KEY(hotkey, challenge_id, challenge_version, exam_key)
);
CREATE TABLE IF NOT EXISTS ladder_parts_v4(
    hotkey TEXT NOT NULL,
    challenge_id TEXT NOT NULL,
    evaluation_version TEXT NOT NULL,
    exam_key TEXT NOT NULL,
    parts TEXT NOT NULL,
    updated_ns INTEGER NOT NULL,
    PRIMARY KEY(hotkey, challenge_id, evaluation_version, exam_key)
);
CREATE TABLE IF NOT EXISTS ladder_feedback_v2(
    hotkey TEXT NOT NULL,
    challenge_id TEXT NOT NULL,
    evaluation_version TEXT NOT NULL,
    exam_key TEXT NOT NULL,
    challenge_version TEXT NOT NULL,
    best TEXT,
    latest TEXT NOT NULL,
    updated_ns INTEGER NOT NULL,
    PRIMARY KEY(hotkey, challenge_id, evaluation_version, exam_key)
);
CREATE TABLE IF NOT EXISTS ladder_feedback_history(
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    hotkey TEXT NOT NULL,
    challenge_id TEXT NOT NULL,
    evaluation_version TEXT NOT NULL,
    exam_key TEXT NOT NULL,
    challenge_version TEXT NOT NULL,
    shown TEXT NOT NULL,
    recorded_ns INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ladder_feedback_history_key
    ON ladder_feedback_history(hotkey, challenge_id, evaluation_version, exam_key, seq);
"""

#: DATA plan S8 / gap G10 (bank 21 Nov 2026): every Ladder document a miner was shown is kept APPEND-ONLY
#: (`ladder_feedback_history`, one row per graded result, never updated), beside the best / latest row that serving
#: reads; so 'what did this miner see BEFORE each later try' stays answerable (the B1 feedback_exposed audit).


class LadderStoreRefused(ValueError):
    """A key or document the store refuses; ``code`` is the closed reason."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _text(value, code):
    if type(value) is not str or not value or len(value) > 512:
        raise LadderStoreRefused(code)
    return value


def _is_v1(raw):
    try:
        return json.loads(raw).get("schema") == gf.SCHEMA_V1
    except (ValueError, AttributeError, TypeError):
        return False


def _unit(value):
    return (
        type(value) in (int, float)
        and not isinstance(value, bool)
        and math.isfinite(value)
        and 0 <= value <= 1
    )


def _check_v4(document):
    """A v4 document's content, by status (PART_FEEDBACK_GRANULARITY section 1):
    a result that counts carries its total, parts and gates; a failed gate carries
    its gates and no number; a result that does not count carries no number and no
    gates. Every shown part is a plain number in 0..1, every gate "pass" or "fail"
    and every missed minimum a name."""
    status, parts, gates = document["status"], document["parts"], document["gates"]
    missed = document["minimums_missed"]
    bad = LadderStoreRefused("ladder_document")
    if type(missed) is not list or not all(type(n) is str and n for n in missed):
        raise bad
    if gates is not None and (
        type(gates) is not dict
        or not gates
        or not all(type(n) is str and v in gf.GATE_VERDICTS for n, v in gates.items())
    ):
        raise bad
    if parts is not None and (
        type(parts) is not dict
        or set(parts) != gf.PARTS_FIELDS
        or not _unit(parts["A"])
        or not _unit(parts["D"])
        or type(parts["components"]) is not dict
        or not all(type(n) is str and _unit(v) for n, v in parts["components"].items())
    ):
        raise bad
    if status in ("IMPROVED", "NO_IMPROVEMENT"):
        if parts is None or gates is None or not _unit(document["total"]):
            raise bad
        if document["gate_names"] != []:
            raise bad
    elif status == "GATE_FAILED":
        failed = sorted(n for n, v in (gates or {}).items() if v == "fail")
        if (
            parts is not None
            or gates is None
            or document["total"] is not None
            or not failed
            or document["gate_names"] != failed
        ):
            raise bad
    else:  # NOT_SCORED
        if (
            parts is not None
            or gates is not None
            or document["total"] is not None
            or document["gate_names"] != []
        ):
            raise bad


def checked(document, *, latest=False):
    """``document`` when it is exactly as the builder emits it (its
    allow-listed fields and schema, and status IMPROVED for a best document
    or any of the builder's statuses for a ``latest`` one); else refused."""
    statuses = gf.STATUSES if latest else ("IMPROVED",)
    version = gf.shape(document)
    if (
        version is None
        or document["status"] not in statuses
        or type(document["exam_version"]) is not str
        or type(document["gate_names"]) is not list
    ):
        raise LadderStoreRefused("ladder_document")
    if version == gf.SCHEMA_V4:
        _check_v4(document)
        fields = (
            gf.FIELDS_V4_NOT_SCORED
            if document["status"] == "NOT_SCORED"
            else gf.FIELDS_V4
        )
        return {name: document[name] for name in sorted(fields)}
    if version == gf.SCHEMA_V6:
        # owner BELOW-ZERO-FEEDBACK-RAW-PRIVATE: a scored v5 document plus the miner's own raw block (shape checked it)
        if (
            type(document["recipe_digest"]) is not str
            or type(document["epoch"]) is not int
        ):
            raise LadderStoreRefused("ladder_document")
        fields = gf.FIELDS_V3 | gf.V5_ADDED | gf.V6_ADDED
        return {name: document[name] for name in sorted(fields)}
    if version == gf.SCHEMA_V5:
        # owner G14: v3's fields plus the stage and the closed gate report (`grade_feedback.shape` checked both)
        if (
            type(document["recipe_digest"]) is not str
            or type(document["epoch"]) is not int
        ):
            raise LadderStoreRefused("ladder_document")
        base = gf.FIELDS_V3_NOT_SCORED if "reason" in document else gf.FIELDS_V3
        return {name: document[name] for name in sorted(base | gf.V5_ADDED)}
    if version == gf.SCHEMA_V3 and (
        type(document["recipe_digest"]) is not str
        or type(document["epoch"]) is not int
        or document["epoch"] < 0
    ):
        raise LadderStoreRefused("ladder_document")
    fields = gf.FIELDS_V3 if version == gf.SCHEMA_V3 else gf.FIELDS
    if "reason" in document:
        fields = gf.FIELDS_V3_NOT_SCORED
    return {name: document[name] for name in sorted(fields)}


def _noise_value(rebuild_noise):
    """The registered rebuild noise's value, or None when none is registered."""
    if rebuild_noise is None:
        return None
    if (
        type(rebuild_noise) is not dict
        or set(rebuild_noise) != {"value", "measurement_digest"}
        or type(rebuild_noise["measurement_digest"]) is not str
        or not rebuild_noise["measurement_digest"].startswith("sha256:")
    ):
        raise LadderStoreRefused("ladder_rebuild_noise")
    return rebuild_noise["value"]


def _raw(document, *, latest=False):
    if document is None:
        return None
    return json.dumps(
        checked(document, latest=latest), sort_keys=True, separators=(",", ":")
    )


def ladder_label(challenge_id, version):
    """The Ladder's evaluation key of a version: its sealed evaluation (`sealed_versions.ladder_key`), and what the number
    it is ranked by adds (`crown_official.label`): a version that starts to rank by another recorded number starts a fresh
    Ladder, and the documents of the old one stay as they are."""
    from carbon.challenge_validator import crown_official
    from carbon.scoring.sealed_versions import ladder_key

    return ladder_key(challenge_id, version) + crown_official.label(
        challenge_id, version
    )


class LadderStore:
    """Best and latest Ladder documents in the receiver's attempt ledger."""

    def __init__(self, ledger):
        self.ledger = ledger
        from carbon.challenge_validator.ledger import prepared_once

        def prepare():
            db = sqlite3.connect(
                ledger.path, isolation_level=None, timeout=LEDGER_BUSY_SECONDS
            )
            try:
                db.executescript(DDL)
            finally:
                db.close()

        # once per process per ledger file (LOCK + CACHE AUDIT #6): every feedback request built one
        prepared_once(ledger, "ladder_store", prepare)

    @staticmethod
    def _key(hotkey, challenge, exam_key):
        """(hotkey, Challenge id, evaluation key, exam key, construction
        version): the row's key, then the version it was graded on."""
        hotkey = _text(hotkey, "ladder_hotkey")
        challenge_id = _text(
            getattr(challenge, "challenge_id", None), "ladder_challenge"
        )
        version = _text(getattr(challenge, "version", None), "ladder_challenge")
        exam_key = _text(exam_key, "ladder_exam_key")
        return (
            hotkey,
            challenge_id,
            ladder_label(challenge_id, version),
            exam_key,
        ), version

    def _row(self, key):
        """The current row for `key`: the evaluation-keyed one, else the most
        recent row written before under a construction version that maps to
        the same evaluation key (read only, never rewritten)."""
        from carbon.challenge_validator.ledger import read_snapshot
        from carbon.scoring.sealed_versions import ladder_key

        hotkey, challenge_id, evaluation, exam_key = key
        with read_snapshot(self.ledger) as db:
            row = db.execute(
                "SELECT best, latest FROM ladder_feedback_v2 WHERE hotkey=?"
                " AND challenge_id=? AND evaluation_version=? AND exam_key=?",
                key,
            ).fetchone()
            if row is not None:
                return row
            earlier = db.execute(
                "SELECT challenge_version, best, latest FROM ladder_feedback"
                " WHERE hotkey=? AND challenge_id=? AND exam_key=?"
                " ORDER BY updated_ns DESC",
                (hotkey, challenge_id, exam_key),
            ).fetchall()
        # rows written before under a construction version hold totals: only a Ladder of totals continues them
        for version, best, latest in earlier:
            if ladder_key(challenge_id, version) == evaluation:
                return best, latest
        return None

    def _documents(self, key):
        row = self._row(key)
        if row is None:
            return None, None
        best, latest = row
        if _is_v1(latest):
            # A v1 document (it showed A and D) is not served; the next grade
            # starts this miner's ladder afresh under v2.
            return None, None
        return (
            None if best is None else checked(json.loads(best)),
            checked(json.loads(latest), latest=True),
        )

    def record(
        self,
        hotkey,
        challenge,
        exam_key,
        graded,
        *,
        exam_version,
        gates,
        rebuild_noise,
        recipe_digest=None,
        epoch=None,
        leg_minimums=None,
        parts_registry=None,
        published_rules=None,
        raw=None,
        raw_parts=False,
    ):
        """Apply one graded private-exam result (the score row) and return the
        document it shows: stored as the latest, and as the best only when it
        improved. ``rebuild_noise`` is the Challenge's registration or None.

        With ``parts_registry`` (the score pack's registered component names per
        leg) the document is v4 and the miner's last shown parts, kept per hotkey
        and exam key, are the hysteresis state; a result that does not count leaves
        that state as it was."""
        key, version = self._key(hotkey, challenge, exam_key)
        noise = _noise_value(rebuild_noise)
        best, _ = self._documents(key)
        parts_state = None if parts_registry is None else self._parts_state(key)
        shown = gf.ladder_feedback(
            graded,
            best=best,
            exam_version=exam_version,
            gate_registry=gates,
            rebuild_noise=noise,
            recipe_digest=recipe_digest,
            epoch=epoch,
            leg_minimums=leg_minimums,
            parts_registry=parts_registry,
            parts_state=parts_state,
            published_rules=published_rules,
            raw=raw,
            raw_parts=raw_parts,
        )
        kept = gf.next_best(best, shown)
        with self.ledger._db() as db:
            # append-only: what this result showed the miner (never updated or deleted), in the same transaction
            db.execute(
                "INSERT INTO ladder_feedback_history(hotkey, challenge_id, evaluation_version, exam_key,"
                " challenge_version, shown, recorded_ns) VALUES(?,?,?,?,?,?,?)",
                (*key, version, _raw(shown, latest=True), int(self.ledger.clock())),
            )
            db.execute(
                "INSERT INTO ladder_feedback_v2(hotkey, challenge_id,"
                " evaluation_version, exam_key, challenge_version, best, latest,"
                " updated_ns) VALUES(?,?,?,?,?,?,?,?)"
                " ON CONFLICT(hotkey, challenge_id, evaluation_version, exam_key)"
                " DO UPDATE SET challenge_version=excluded.challenge_version,"
                " best=excluded.best, latest=excluded.latest,"
                " updated_ns=excluded.updated_ns",
                (
                    *key,
                    version,
                    _raw(kept),
                    _raw(shown, latest=True),
                    int(self.ledger.clock()),
                ),
            )
            if shown.get("parts") is not None:
                db.execute(
                    "INSERT INTO ladder_parts_v4(hotkey, challenge_id,"
                    " evaluation_version, exam_key, parts, updated_ns)"
                    " VALUES(?,?,?,?,?,?)"
                    " ON CONFLICT(hotkey, challenge_id, evaluation_version, exam_key)"
                    " DO UPDATE SET parts=excluded.parts,"
                    " updated_ns=excluded.updated_ns",
                    (
                        *key,
                        json.dumps(
                            shown["parts"], sort_keys=True, separators=(",", ":")
                        ),
                        int(self.ledger.clock()),
                    ),
                )
        return shown

    def _parts_state(self, key):
        """The miner's last shown ``parts`` for this exam (None before the first)."""
        from carbon.challenge_validator.ledger import read_snapshot

        with read_snapshot(self.ledger) as db:
            row = db.execute(
                "SELECT parts FROM ladder_parts_v4 WHERE hotkey=? AND challenge_id=?"
                " AND evaluation_version=? AND exam_key=?",
                key,
            ).fetchone()
        return None if row is None else json.loads(row[0])

    def history(self, hotkey, challenge, exam_key):
        """Every Ladder document this hotkey was shown for this exam, oldest first (``ladder_feedback_history``):
        ``[(recorded_ns, document), ...]``. Custody / audit reading only, never a miner surface.
        """
        key, _version = self._key(hotkey, challenge, exam_key)
        with self.ledger._db() as db:
            rows = db.execute(
                "SELECT recorded_ns, shown FROM ladder_feedback_history WHERE hotkey=? AND challenge_id=?"
                " AND evaluation_version=? AND exam_key=? ORDER BY seq",
                key,
            ).fetchall()
        return [(recorded, json.loads(raw)) for recorded, raw in rows]

    def served(self, hotkey, challenge, exam_key):
        """What the miner may read for this exam: ``{"best", "latest"}``, each
        a builder document or None."""
        best, latest = self._documents(self._key(hotkey, challenge, exam_key)[0])
        return {"best": best, "latest": latest}


def _readonly(path):
    """A read-only connection to the receiver's ledger file, or None when there is no
    ledger yet. Never opens it for writing and never creates it."""
    if not os.path.exists(path):
        return None
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


class LadderUnavailable(ValueError):
    """The Ladder could not be read (a locked or busy ledger, an I/O error): never an empty Ladder. A ValueError, so the
    board operator refuses THAT board (its last good board stays served) and goes on with the others.
    """

    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _no_ladder_tables(failure):
    """Whether a read failed only because the receiver has not created the Ladder's tables yet. Any other sqlite
    failure is NOT an empty Ladder (`LadderUnavailable`), so an empty signed board never replaces a real one
    (CAPS.md section 3)."""
    return str(failure).startswith("no such table")


def _identity(challenge):
    from carbon.scoring.sealed_versions import ladder_key

    challenge_id = _text(getattr(challenge, "challenge_id", None), "ladder_challenge")
    evaluation = ladder_label(
        challenge_id, _text(getattr(challenge, "version", None), "ladder_challenge")
    )
    return challenge_id, evaluation, ladder_key


def latest_exam_key(path, challenge):
    """The exam key (sealed evaluation pack digest) of the exam this Challenge's most
    recent graded result was recorded on, or None when nothing is graded yet: the
    operator's default for `board_rows`, so a rotated bank moves the board to its new
    exam (a fresh ladder) without a config change."""
    challenge_id, evaluation, ladder_key = _identity(challenge)
    db = _readonly(path)
    if db is None:
        return None
    try:
        candidates = db.execute(
            "SELECT exam_key, updated_ns FROM ladder_feedback_v2"
            " WHERE challenge_id=? AND evaluation_version=?",
            (challenge_id, evaluation),
        ).fetchall()
        candidates += [
            (exam_key, updated_ns)
            for exam_key, version, updated_ns in db.execute(
                "SELECT exam_key, challenge_version, updated_ns FROM ladder_feedback"
                " WHERE challenge_id=?",
                (challenge_id,),
            ).fetchall()
            if ladder_key(challenge_id, version) == evaluation
        ]
    except sqlite3.OperationalError as failure:
        if not _no_ladder_tables(failure):
            raise LadderUnavailable("ladder_ledger_unreadable") from failure
        return None  # the receiver has not created the Ladder's tables yet
    finally:
        db.close()
    return max(candidates, key=lambda row: row[1])[0] if candidates else None


def board_rows(path, challenge, exam_key):
    """``[(hotkey, best, latest)]`` for every hotkey graded on this exam, each
    document exactly as the Ladder serves it (`checked`), read from the receiver's
    ledger file *read-only* (the public launch board's source; it never opens the
    ledger for writing and never creates it). No ledger or no Ladder tables yet is
    an empty list. A v1 row, which showed A and D, is skipped, as
    `LadderStore.served` skips it."""
    challenge_id, evaluation, ladder_key = _identity(challenge)
    exam_key = _text(exam_key, "ladder_exam_key")
    db = _readonly(path)
    if db is None:
        return []
    try:
        rows = db.execute(
            "SELECT hotkey, best, latest FROM ladder_feedback_v2"
            " WHERE challenge_id=? AND evaluation_version=? AND exam_key=?",
            (challenge_id, evaluation, exam_key),
        ).fetchall()
        known = {hotkey for hotkey, _, _ in rows}
        for hotkey, version, best, latest in db.execute(
            "SELECT hotkey, challenge_version, best, latest FROM ladder_feedback"
            " WHERE challenge_id=? AND exam_key=? ORDER BY updated_ns DESC",
            (challenge_id, exam_key),
        ).fetchall():
            if hotkey not in known and ladder_key(challenge_id, version) == evaluation:
                known.add(hotkey)
                rows.append((hotkey, best, latest))
    except sqlite3.OperationalError as failure:
        if not _no_ladder_tables(failure):
            raise LadderUnavailable("ladder_ledger_unreadable") from failure
        return []  # the receiver has not created the Ladder's tables yet
    finally:
        db.close()
    out = []
    for hotkey, best, latest in sorted(rows):
        if _is_v1(latest):
            continue
        out.append(
            (
                hotkey,
                None if best is None else _public(checked(json.loads(best))),
                _public(checked(json.loads(latest), latest=True)),
            )
        )
    return out


def _public(document):
    """A document as a PUBLIC page may read it: a v6 document's own raw block (the miner's private below-zero
    feedback, owner BELOW-ZERO-FEEDBACK-RAW-PRIVATE) is dropped, leaving its v5 document.
    """
    if gf.shape(document) != gf.SCHEMA_V6:
        return document
    base = {name: value for name, value in document.items() if name not in gf.V6_ADDED}
    return {**base, "schema": gf.SCHEMA_V5}
