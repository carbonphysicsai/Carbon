"""Crowns decided on the OFFICIAL grades, with no crown rebuild (owner 14 Nov, verbatim via the Lead: crown rebuilds dropped;
"No protection. New kings win. I don't need a queue of contenders building"; the margin ".0129").

THE DEFAULT FOR EVERY VERSION (owner rule of 14 Nov, every exam; Lead 17 Nov 2026): a receiver always installs it
(`install`). The margin is the version's owner-set row in `REGISTRY` (V2 ruling 17 Nov: never derived). A version with no
row yet still grades and counts exactly as before; only its crown decisions wait (`margin_unset`: `CROWN_MARGIN_UNSET`,
filed like a queued crown and decided by the sweep, in admission order, once the row lands with the next start).

The rule: a contender whose OFFICIAL total is greater than
the sitting king's OFFICIAL total plus the registered margin becomes king at once; a tie (within the margin) keeps the king.
Contenders are decided in queue order by the existing sweep (`crown_pause_sweep`, oldest-first; an undecided earlier one
holds later ones back), each against the king of its moment. That is exactly `bank_promotion.compare_private_pair` on the two
official grades with the margin in the comparator's noise slot; this module only switches off what follows it today:

- the crown multi-rebuild average (`crown_average`: the screening against the king's N-rebuild mean, the N rebuilds of the
  contender and the king's re-measure rebuilds): `install` sets ``crown_average.ACTIVE`` to None for the served version;
- the repeat gate (a second grade of every state the decision read): `bank_promotion.consider_private` applies the crown
  change directly in this mode.

WHICH RECORDED NUMBER RANKS a version (owner G-LEAD-83, 24 Nov 2026) is part of its row: ``"score": "A"`` ranks it by its
accuracy half (`SCORES`), the leg A every private evaluation already keeps beside its total (``model_p.physics_benefit``);
absent, the total, as every row before it. It changes no grade, no evaluation, no key and no old record: a decision reads
another recorded number, with the row's own margin on that number, and its private record says which. Every reader of the
ranked number (the crown decision, the king page, the board, the miner's own Ladder) asks this module; none names a version.

The operator's crown pause, the crown hold and the queue order are unchanged. Only a process that never installs the rule
(a tool, a test) has `ACTIVE` None and the old repeat-gate decision.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

REGISTRY = (
    Path(__file__).resolve().parents[2]
    / "scripts"
    / "validator_host_classes"
    / "crown_official_score.json"
)
SCHEMA = "carbon.crown-official-score.v1"
#: The ``rule`` of an official-score crown's private verification record (filed beside the decision, read by
#: `winner_eligibility._averaged_crown` as the crown's verification in place of an N-rebuild average).
RECORD_RULE = "official_score"


class CrownOfficialInvalid(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


#: ``{"challenge", "version", "margin", "digest"}`` for the version this receiver serves (``margin`` and ``digest`` None
#: while the version has no row: `margin_unset`; plus ``score`` when it is not ranked by its total), or None in a process
#: that never installed it.
ACTIVE = None
#: The recorded number a version is ranked by: the total, or its accuracy half (a row's ``"score"``).
TOTAL, ACCURACY = "total", "A"
SCORES = (TOTAL, ACCURACY)
#: Where an evaluation's ``model_p`` keeps each (`private_evaluation_evidence`).
_FIELD = {TOTAL: "total_score", ACCURACY: "physics_benefit"}
#: The status a scored evaluation reads as where it holds no number it may rank by (`value`): not scored, so it neither wins
#: nor loses a crown.
UNRANKED = "INDETERMINATE_EVIDENCE"
#: What a version ranked by each number adds to its Ladder key, so a change of the number starts a fresh Ladder and no old
#: document is rewritten (`ladder_store.ladder_label`).
_LABEL = {TOTAL: "", ACCURACY: "+accuracy"}
#: The decimals every public place shows a version's number at, rounded DOWN, when it is ranked by each number (owner
#: G-LEAD-91, 24 Nov 2026: two on the accuracy board); None: as the page's own version shows a total.
_SHOWN = {TOTAL: None, ACCURACY: 2}
#: The reason of a crown decision that waits for its version's margin row (filed and swept like a queued crown).
CROWN_MARGIN_UNSET = "crown_margin_unset"
#: The noise slot's digest while no margin is registered: the comparison then only screens (margin 0) which contenders
#: would change the crown, and every such decision waits (`margin_unset`).
UNSET_DIGEST = (
    "sha256:" + hashlib.sha256(b"carbon.crown-official.margin-unset").hexdigest()
)


#: CROWN-CONFIRMATION-SET (owner, filed 2026-11-25T20:10:34Z, verbatim: "approved: new crowns on Motor 1.9, RB 2.0 and
#: joint must also hold on a small confirmation set, fingerprinted at open and published at close; shown scores stay on
#: the open set."). A version under it carries a ``confirmation`` block in its registry row (per pair, so no other door's
#: grading changes, `grading_scope`), ``{"number": "A", "first_crown": "open_rule_only", "tie": ...}`` when ruled; each
#: value is model-eval's ruling (door-code 8314 points (a) and (b), bank 8442), and an absent one makes the crowns it
#: decides wait (fail closed, never the open rule alone): an empty block ``{}`` is the owner's line with nothing ruled
#: yet. The joint exam's row carries one when its Challenge id and version are registered. ``number`` "A": the
#: confirmation number is the version's physics family value on the confirmation rows (`pool_exam`
#: ``capture["confirmation"]``), the only number those rows give. ``first_crown`` "open_rule_only": a first
#: crown (no king, so no king confirmation number) is decided on the open rule alone, the contender's own confirmation
#: record still required; absent, every first crown waits. ``first_crown`` "open_and_confirmation_bar" (owner
#: FIRST-CROWN-NEEDS-CONFIRMATION-TOO, 5 Dec 2026, the relaunch versions): the first crown must also clear the same bar
#: on its confirmation number, max(minimum_total, confirmation_floor + margin) measured on the same confirmation sets
#: (`first_crown_bar`, `CONFIRMATION_FLOOR`); a challenger to a king
#: keeps the comparison with the king.
CONFIRMATION_NUMBERS = ("A",)
CONFIRMATION_FIRST_CROWN = ("open_rule_only", "open_and_confirmation_bar")
#: ``tie``: whether a contender whose confirmation number EQUALS the king's holds (``"confirms"``) or not
#: (``"not_confirmed"``: strictly greater needed). Model-eval's ruling (bank 8442: a table that changes only open-set
#: answers keeps the king's confirmation number exactly, so a tie that confirms can crown it with no real gain); absent,
#: every challenger crown waits.
CONFIRMATION_TIE = ("confirms", "not_confirmed")
#: The reasons a crown decision waits on its confirmation (filed and swept like a queued crown, `crown_pause_sweep`).
CROWN_CONFIRMATION_UNSET = "crown_confirmation_unset"
CROWN_CONFIRMATION_UNAVAILABLE = "crown_confirmation_unavailable"
#: The reason a contender that beat the open rule is not crowned: its confirmation number is below the king's, or its
#: confirmation answers were invalid. Decided, never refiled; the king stays. No number is attached to it anywhere.
CROWN_NOT_CONFIRMED = "crown_not_confirmed"
#: A grade's filed confirmation record (`confirmation_record`, `PoolStore.record_confirmation`).
CONFIRMATION_SCHEMA = "carbon.crown-confirmation.v1"
CONFIRMATION_STATUSES = ("MEASURED", "INVALID", "UNAVAILABLE")
#: A grade's private crown-decision record under the confirmation line (`decision_record`,
#: `PoolStore.record_confirmation_decision`): S3 of bank 8319.
DECISION_SCHEMA = "carbon.crown-confirmation-decision.v1"

#: RETAINED RECORDS (owner, 25 Nov 2026, verbatim: "approved: every new exam (Motor 1.9, RB 2.0, joint) keeps ALL solver
#: outputs of every solve, scored or unscored, in its retained records, as bank 8319 to 8321 and door-code 8330 S3 and S4
#: specify; build S3 and S4 now with the confirmation head."). A version under it carries ``"records": "all"`` in its row
#: (per pair, so no other door's grading changes, `grading_scope`); its door then keeps, beside every grade, S3 the
#: coldkey and the signed receipt block on each graded ledger row (`exam_cap`) and S4 every gate verdict with the gate-set
#: version (`exam_rotation.GATE_VERDICTS_SIDECAR`). Custody only, never served, never a grade input. Absent: as before.
RECORDS = ("all",)

#: SYNTHETIC TESTNET STAND-IN FLOOR (Lead 15399, 29 Nov 2026, for the owner gate N-EXAM-WEIGHTS-PROOF-GATES-2ND-EXAM: the
#: weights dry run must show winners on the synthetic testnet doors). A row may carry ``"testnet_standin_floor"``: Carbon's
#: baseline total for a first crown where none is registered. It is NOT a measurement. It is used only when the receiver
#: installs the rule with ``testnet_synthetic=True``, which it does only for a synthetic_test version that the testnet
#: switch (`registry.testnet_synthetic_versions`, testnet 567 only) names; anywhere else it is dropped at install, so no
#: mainnet row can read it. A registered or pack floor always wins over it.
STANDIN_FLOOR = "testnet_standin_floor"
#: REGISTERED FIRST-CROWN BASELINE FLOOR (model-eval on RB sheet R9, 1 Dec 2026): a row ranked by its total may carry
#: ``"baseline_floor"``, Carbon's baseline total for a first crown when the comparator has none. For the headroom exams
#: it is 0.0: the headroom skill rule gives the best classical panel exactly 0 (E = A_c), so the starting king scores
#: 0 and the noise is the row's own margin (a first crown needs total > floor + margin). A finite number in [0, 1]; a
#: pack or comparator floor still wins over it, and it wins over the synthetic `STANDIN_FLOOR`.
BASELINE_FLOOR = "baseline_floor"
#: The registered MINIMUM TOTAL to hold a crown (the 6 Nov headroom plan's S_crown; relaunch ruling 5 Dec 2026: a first
#: crown needs TOTAL > max(minimum, floor + margin); a challenger needs > king + margin, which keeps every king at or
#: above it). A finite number in [0, 1] on a version ranked by its total; absent = no minimum (every other version).
MINIMUM_TOTAL = "minimum_total"
#: The registered CONFIRMATION FLOOR (owner OUTSIDE-REVIEW-RULINGS 1a FIRST-CROWN-SAME-SET-BAR, 6 Dec 2026): the larger
#: of the owner model's and the shipped starter's confirmation number, measured on the SAME confirmation sets. Under
#: ``first_crown`` "open_and_confirmation_bar" a first crown's confirmation number must exceed max(minimum_total,
#: confirmation_floor + margin) (`first_crown_bar`); the open total keeps its own bar. A finite number in [-1, 1]
#: (a confirmation number is signed).
CONFIRMATION_FLOOR = "confirmation_floor"
#: The two FLOOR MEMBERS the floors are measured from (owner OUTSIDE-REVIEW-RULINGS 2 CROWN-FLOOR-FAIL-CLOSED): exactly
#: ``{"owner_model": m, "shipped_starter": m}``, each m ``{"gates": "PASS", "open_total", "confirmation_total"}`` on that
#: pack. A row whose first crown needs the confirmation bar must carry them; a member that failed any gate, or a
#: floor that is not the larger member's number, refuses the row (fail closed: no crown row is accepted, the receiver
#: does not start on it), so a floor member is never silently dropped.
FLOOR_MEMBERS = "floor_members"
FLOOR_MEMBER_ROLES = ("owner_model", "shipped_starter")
#: A floor member the OWNER RULED OUT of one version's floor (owner MOTOR110-FLOOR-IS-5DEC-REGRADE-WINNER, 6 Dec 2026:
#: a gate-failing owner model is not a floor member). PUBLIC row key: ``{role: owner line}`` naming the owner line for
#: each role it leaves out; only the owner model may be ruled out, never the shipped starter. The private file then
#: carries exactly the kept roles, and the floors are theirs. A member is never dropped silently: without this key both
#: roles are still required (fail closed).
FLOOR_MEMBERS_RULED_OUT = "floor_members_ruled_out"
_OWNER_LINE = re.compile(r"[A-Z0-9][A-Z0-9-]{2,95}")
#: The PRIVATE CROWN FLOOR FILE (owner CROWN-CONFIRMATION-SET: a confirmation score is never shown; v2 ruling 6 Dec
#: 2026): `CONFIRMATION_FLOOR` and `FLOOR_MEMBERS` are numbers on the hidden confirmation sets, so they are never in
#: the public crown file (a public row carrying either refuses). The door reads them from an owner-only operator file
#: (receiver.json ``crown_floor_file``): exactly ``{"schema": PRIVATE_FLOOR_SCHEMA, "challenge", "version", "salt",
#: "confirmation_floor", "floor_members"}``, canonical JSON, for the version the door serves. Missing where the row needs
#: it, or malformed: the row is refused and the receiver does not start (fail closed). Only its sha256 enters the rule
#: digest, which is public; ``salt`` (64 lowercase hex from a CSPRNG, e.g. ``secrets.token_hex(32)``) keeps that sha
#: from being searched back to the few unknown numbers. No value is logged.
PRIVATE_FLOOR_SCHEMA = "carbon.crown-official-private-floor.v1"
PRIVATE_FLOOR_MAX_BYTES = 65536
PRIVATE_FLOOR_SALT_HEX = 64
PRIVATE_FLOOR_KEYS = frozenset(
    {"schema", "challenge", "version", "salt", CONFIRMATION_FLOOR, FLOOR_MEMBERS}
)
#: Every crown row key beside ``margin`` and ``score`` (`registered`). A reader of the rows that keeps its own list (the
#: published exam, `published_exam._ROW_EXTRAS`) must allow each, or a row carrying one would state nothing there.
ROW_EXTRAS = frozenset(
    {
        "confirmation",
        "records",
        STANDIN_FLOOR,
        BASELINE_FLOOR,
        MINIMUM_TOTAL,
        CONFIRMATION_FLOOR,
        FLOOR_MEMBERS,
        FLOOR_MEMBERS_RULED_OUT,
    }
)
#: A rule read from a STAND-IN TESTNET crown row (path C, `standin_rows.crown_versions`; only on an explicitly testnet
#: door). On such a row the testnet crown-proof floor of plan S2 (`STANDIN_FLOOR`: the exam's public physics baseline)
#: is kept at install and wins over `BASELINE_FLOOR` (model-eval 17414: the testnet path proof needs a winner, and the
#: shipped starters may not beat the classical panel). `BASELINE_FLOOR` wins on every real row.
STANDIN_ROW = "testnet_standin_row"


def _confirmation_block(block):
    """The registered confirmation block, or `CrownOfficialInvalid`: ``number`` and ``first_crown`` each optional and
    each one of its registered values. An absent key is an unruled value: the crowns it decides wait.
    """
    if (
        type(block) is not dict
        or not set(block) <= {"number", "first_crown", "tie"}
        or ("number" in block and block["number"] not in CONFIRMATION_NUMBERS)
        or (
            "first_crown" in block
            and block["first_crown"] not in CONFIRMATION_FIRST_CROWN
        )
        or ("tie" in block and block["tie"] not in CONFIRMATION_TIE)
    ):
        raise CrownOfficialInvalid("crown_official_confirmation_malformed")
    return dict(block)


def _entry_digest(key, entry):
    raw = json.dumps([SCHEMA, key, entry], sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(raw.encode()).hexdigest()


def read_private_floor(name, challenge_id, version):
    """The private crown floor file's ``(values, sha256)`` for the served version (`PRIVATE_FLOOR_SCHEMA`), or
    `CrownOfficialInvalid` ``crown_official_private_floor_invalid``: an exact absolute regular owner-only file in an
    owner-only directory, at most `PRIVATE_FLOOR_MAX_BYTES`, canonical JSON with exactly its keys, naming this version,
    with a ``salt`` of `PRIVATE_FLOOR_SALT_HEX` lowercase hex characters.
    """
    selected = Path(name) if type(name) is str else None
    try:
        if (
            selected is None
            or not selected.is_absolute()
            or selected.is_symlink()
            or not selected.is_file()
            or selected.resolve() != selected
            or selected.stat().st_mode & 0o077
            or selected.parent.stat().st_mode & 0o077
            or selected.stat().st_size > PRIVATE_FLOOR_MAX_BYTES
        ):
            raise ValueError
        raw = selected.read_bytes()
        value = json.loads(raw)
        canonical = json.dumps(
            value, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    except (OSError, ValueError):
        raise CrownOfficialInvalid("crown_official_private_floor_invalid") from None
    if (
        canonical != raw
        or type(value) is not dict
        or set(value) != PRIVATE_FLOOR_KEYS
        or value["schema"] != PRIVATE_FLOOR_SCHEMA
        or type(value["salt"]) is not str
        or len(value["salt"]) != PRIVATE_FLOOR_SALT_HEX
        or not set(value["salt"]) <= set("0123456789abcdef")
        or (value["challenge"], value["version"]) != (challenge_id, version)
    ):
        raise CrownOfficialInvalid("crown_official_private_floor_invalid")
    values = {key: value[key] for key in (CONFIRMATION_FLOOR, FLOOR_MEMBERS)}
    return values, hashlib.sha256(raw).hexdigest()


def registered(challenge_id, version, *, path=None, floor_file=None, served=False):
    """The registered official-score rule of ``challenge_id version``: ``{"margin", "digest"}`` (plus ``"score"`` when its
    entry names another number than the total), or None when the version has no entry. A registry that cannot be read, or
    an entry that is not exactly ``{"margin": a finite number in [0, 1)}`` with or without ``"score": "A"``, refuses (`CrownOfficialInvalid`): the receiver does not start on a malformed rule.

    The confirmation floor and its floor members are PRIVATE (`PRIVATE_FLOOR_SCHEMA`): a public entry carrying either
    refuses; ``floor_file`` (the door's private crown floor file) adds them. ``served`` is the receiver's own read
    (`install`): there, and whenever a floor file is given, the floor members are checked and a row whose first crown
    needs them refuses without them (fail closed). A public reader (``served`` False, no file) checks the public row only.
    """
    try:
        document = json.loads(Path(REGISTRY if path is None else path).read_bytes())
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise CrownOfficialInvalid("crown_official_registry_unreadable") from exc
    if (
        type(document) is not dict
        or document.get("schema") != SCHEMA
        or type(document.get("versions")) is not dict
    ):
        raise CrownOfficialInvalid("crown_official_registry_malformed")
    from carbon.challenge_kit import standin_rows

    try:
        # a testnet stand-in crown row: absent off an explicitly testnet door, read without its mark on one (Lead 16966)
        rows = standin_rows.crown_versions(document["versions"])
    except standin_rows.StandinRowRefused as exc:
        raise CrownOfficialInvalid("crown_official_entry_malformed") from exc
    key = f"{challenge_id} {version}"
    entry = rows.get(key)
    if entry is None:
        return None
    if type(entry) is dict and {CONFIRMATION_FLOOR, FLOOR_MEMBERS} & set(entry):
        # scores on the hidden confirmation sets are never public (owner CROWN-CONFIRMATION-SET)
        raise CrownOfficialInvalid("crown_official_confirmation_floor_is_private")
    public, private_sha256 = entry, None
    if floor_file is not None:
        if type(entry) is not dict:
            raise CrownOfficialInvalid("crown_official_entry_malformed")
        private, private_sha256 = read_private_floor(floor_file, challenge_id, version)
        entry = {**entry, **private}
    raw = document["versions"].get(key)
    # a STAND-IN TESTNET row (read here only on an explicitly testnet door): its S2 stand-in floor wins (`comparator`)
    standin_row = type(raw) is dict and standin_rows.STANDIN_MARK in raw
    margin = entry.get("margin") if type(entry) is dict else None
    score = entry.get("score", TOTAL) if type(entry) is dict else None
    confirmation = (
        _confirmation_block(entry["confirmation"])
        if type(entry) is dict and "confirmation" in entry
        else None
    )
    if (
        type(entry) is not dict
        or set(entry) - ROW_EXTRAS not in ({"margin"}, {"margin", "score"})
        or ("records" in entry and entry["records"] not in RECORDS)
        or (STANDIN_FLOOR in entry and not _standin_ok(entry))
        or (BASELINE_FLOOR in entry and not _floor_ok(entry, BASELINE_FLOOR))
        or (MINIMUM_TOTAL in entry and not _floor_ok(entry, MINIMUM_TOTAL))
        or (
            FLOOR_MEMBERS_RULED_OUT in entry
            and not _ruled_out_ok(entry[FLOOR_MEMBERS_RULED_OUT])
        )
        # the total is the absent key, never spelled
        or (("score" in entry) and score != ACCURACY)
        or type(margin) not in (int, float)
        or isinstance(margin, bool)
        or not math.isfinite(margin)
        or not 0 <= margin < 1
    ):
        raise CrownOfficialInvalid("crown_official_entry_malformed")
    if served or floor_file is not None:
        _check_floor_members(entry, confirmation)
    return {
        "margin": float(margin),
        "digest": _entry_digest(
            key,
            (
                public
                if private_sha256 is None
                else {**public, "private_floor_sha256": private_sha256}
            ),
        ),
        **({} if score == TOTAL else {"score": score}),
        # a version under the owner's confirmation line carries its block (empty while unruled: every crown waits)
        **({} if confirmation is None else {"confirmation": confirmation}),
        # a version under the owner's retained-records line (S3 and S4 kept beside every grade)
        **({"records": entry["records"]} if "records" in entry else {}),
        # a synthetic testnet stand-in floor (`STANDIN_FLOOR`): kept by `install` only on the testnet switch
        **(
            {STANDIN_FLOOR: float(entry[STANDIN_FLOOR])}
            if STANDIN_FLOOR in entry
            else {}
        ),
        # the registered first-crown baseline floor (`BASELINE_FLOOR`): read on every network
        **(
            {BASELINE_FLOOR: float(entry[BASELINE_FLOOR])}
            if BASELINE_FLOOR in entry
            else {}
        ),
        # the registered minimum total to hold a crown (`MINIMUM_TOTAL`): read on every network
        **(
            {MINIMUM_TOTAL: float(entry[MINIMUM_TOTAL])}
            if MINIMUM_TOTAL in entry
            else {}
        ),
        # the registered same-set confirmation floor (`CONFIRMATION_FLOOR`) of a first crown under the confirmation bar
        **(
            {CONFIRMATION_FLOOR: float(entry[CONFIRMATION_FLOOR])}
            if CONFIRMATION_FLOOR in entry
            else {}
        ),
        # a STAND-IN TESTNET row (`STANDIN_ROW`): its S2 stand-in floor is kept and wins over `BASELINE_FLOOR`
        **({STANDIN_ROW: True} if standin_row else {}),
    }


def _ruled_out_ok(value):
    """`FLOOR_MEMBERS_RULED_OUT`: exactly ``{"owner_model": owner line}``. The shipped starter is never ruled out (Lead
    6 Dec 2026: a floor set without the starter refuses), so every floor keeps the starter.
    """
    return (
        type(value) is dict
        and set(value) == {"owner_model"}
        and all(type(v) is str and _OWNER_LINE.fullmatch(v) for v in value.values())
    )


def _check_floor_members(entry, confirmation):
    """Refuse (`CrownOfficialInvalid`) a row whose floors are not the two gate-passing members' (owner
    OUTSIDE-REVIEW-RULINGS 2, fail closed): a row whose first crown needs the confirmation bar must carry both
    `FLOOR_MEMBERS` and `CONFIRMATION_FLOOR`; every member must have passed every gate on the pack; `BASELINE_FLOOR`
    must be the larger open total and `CONFIRMATION_FLOOR` the larger confirmation total. A role the owner ruled out
    in the public row (`FLOOR_MEMBERS_RULED_OUT`) must be absent, and the floors are the kept members'.
    """
    needs = (confirmation or {}).get("first_crown") == "open_and_confirmation_bar"
    kept = set(FLOOR_MEMBER_ROLES) - set(entry.get(FLOOR_MEMBERS_RULED_OUT, {}))
    if CONFIRMATION_FLOOR in entry:
        floor = entry[CONFIRMATION_FLOOR]
        if not (
            type(floor) in (int, float)
            and not isinstance(floor, bool)
            and math.isfinite(floor)
            and -1 <= floor <= 1
            and "score" not in entry
        ):
            raise CrownOfficialInvalid("crown_official_entry_malformed")
    if FLOOR_MEMBERS not in entry:
        if needs or CONFIRMATION_FLOOR in entry:
            raise CrownOfficialInvalid("crown_official_floor_members_missing")
        return
    members = entry[FLOOR_MEMBERS]
    if type(members) is not dict or set(members) != kept:
        raise CrownOfficialInvalid("crown_official_floor_members_missing")
    for member in members.values():
        if (
            type(member) is not dict
            or set(member) != {"gates", "open_total", "confirmation_total"}
            or not _finite(member["open_total"])
            or not 0 <= member["open_total"] <= 1
            or not _finite(member["confirmation_total"])
            or not -1 <= member["confirmation_total"] <= 1
        ):
            raise CrownOfficialInvalid("crown_official_entry_malformed")
        if member["gates"] != "PASS":
            # a floor member that failed a gate is never dropped: the row is refused until it is fixed
            raise CrownOfficialInvalid("crown_official_floor_member_failed_gate")
    if BASELINE_FLOOR not in entry or CONFIRMATION_FLOOR not in entry:
        # members without both floors: the row is incomplete, as with no members at all
        raise CrownOfficialInvalid("crown_official_floor_members_missing")
    if entry[BASELINE_FLOOR] != max(m["open_total"] for m in members.values()) or entry[
        CONFIRMATION_FLOOR
    ] != max(m["confirmation_total"] for m in members.values()):
        raise CrownOfficialInvalid("crown_official_floor_not_the_members")


def _standin_ok(entry):
    """A stand-in floor is a finite number in [0, 1] on a version ranked by its total (the floor is a total)."""
    return _floor_ok(entry, STANDIN_FLOOR)


def _floor_ok(entry, name):
    """A floor (``name``) is a finite number in [0, 1] on a version ranked by its total (the floor is a total)."""
    floor = entry[name]
    return (
        type(floor) in (int, float)
        and not isinstance(floor, bool)
        and math.isfinite(floor)
        and 0 <= floor <= 1
        and "score" not in entry
    )


def score_of(challenge_id, version):
    """The recorded number this version is ranked by (`SCORES`): its row's, else the total. Read from the registry, so a
    process that installs nothing (the board operator, a tool) reads the same answer; a malformed registry refuses.
    """
    rule = registered(challenge_id, version)
    return TOTAL if rule is None else rule.get("score", TOTAL)


def value(model, score):
    """The ranked number of one evaluation's ``model_p``, or None when it keeps none or may not rank by it
    (`row_check_unknown`)."""
    if type(model) is not dict or (score == ACCURACY and row_check_unknown(model)):
        return None
    return model.get(_FIELD[score])


def row_check_unknown(model):
    """Whether a kept evaluation does not show that its answers are a function of each design alone (registry-a 7236, v2
    24 Nov 2026). The fresh row check of a menu version is no gate: a model whose answers change with the batch gets a
    design value of exactly 0.0 (`pool_menu.score`, MODEL_ROW_DEPENDENT) and keeps its accuracy half untouched. So a kept
    design value above zero is the record that the check passed; exactly zero (or none) does not say which it was, and
    such a grade is not ranked by its accuracy half: never given a number, never crowned.
    """
    design = model.get("design_benefit")
    return (
        type(design) not in (int, float)
        or isinstance(design, bool)
        or not math.isfinite(design)
        or design <= 0
    )


def reader(challenge_id, version):
    """``value`` of the number this version is ranked by, for the readers that take one; None for the total."""
    score = score_of(challenge_id, version)
    return None if score == TOTAL else lambda model: value(model, score)


def shown_decimals(challenge_id, version):
    """The decimals this version's number is shown at (`_SHOWN`)."""
    return _SHOWN[score_of(challenge_id, version)]


def label(challenge_id, version):
    """What this version adds to its Ladder key (`_LABEL`)."""
    return _LABEL[score_of(challenge_id, version)]


def ranked_row(graded, challenge_id, version):
    """The graded score row as the miner's own Ladder reads it: unchanged for a version ranked by its total; else a copy
    whose ``score`` is the ranked leg. A row with no score keeps none, and a scored row that may not rank by that leg
    (`value`) is one that does not count (`UNRANKED`): no number is shown and no improvement recorded.
    """
    score = score_of(challenge_id, version)
    if score == TOTAL or type(graded) is not dict or graded.get("score") is None:
        return graded
    legs = graded.get("legs")
    legs = legs if type(legs) is dict else {}
    ranked = value(
        {"physics_benefit": legs.get("A"), "design_benefit": legs.get("D")}, score
    )
    if ranked is None:
        return {**graded, "status": UNRANKED, "score": None}
    return {**graded, "score": ranked}


def decided_by(evidence):
    """The number a crown decision on this evaluation compares: the installed rule's, for every evaluation of the Challenge
    this receiver serves (a king carried from an earlier construction version is compared on the same number as the
    contender he meets, never on another)."""
    if (
        ACTIVE is None
        or type(evidence) is not dict
        or evidence.get("challenge") != ACTIVE["challenge"]
    ):
        return TOTAL
    return ACTIVE.get("score", TOTAL)


def install(
    challenge_id,
    version,
    *,
    path=None,
    log=None,
    testnet_synthetic=False,
    floor_file=None,
):
    """At receiver start, for the version it ACTUALLY serves: turn the official-score rule ON (and the crown average OFF),
    for every version: with its registered margin, or, with no row yet, margin None (`margin_unset`: its crowns wait).
    Logs ``crown_official_score=true margin=<value|unset>``. ``testnet_synthetic`` is the receiver's answer to whether
    this is a synthetic_test version the testnet switch names: only then is a row's `STANDIN_FLOOR` kept.
    ``floor_file`` is receiver.json's ``crown_floor_file`` (`read_private_floor`): the private confirmation floor and its
    floor members; a row whose first crown needs them refuses without it (fail closed).
    """
    global ACTIVE
    from carbon.challenge_validator import crown_average

    rule = registered(
        challenge_id, version, path=path, floor_file=floor_file, served=True
    ) or {
        "margin": None,
        "digest": None,
    }
    if testnet_synthetic is not True and rule.get(STANDIN_ROW) is not True:
        rule.pop(STANDIN_FLOOR, None)
    ACTIVE = {"challenge": challenge_id, "version": version, **rule}
    # no crown rebuild of any kind: no screening vs a rebuild mean, no N-rebuild decision, no re-measure
    crown_average.ACTIVE = None
    say = log or (lambda line: print(line, flush=True))
    say(
        "crown_official_score=true"
        f" margin={'unset' if ACTIVE['margin'] is None else ACTIVE['margin']}"
        + (f" score={ACTIVE['score']}" if "score" in ACTIVE else "")
        + (
            f" confirmation={'on' if ACTIVE['confirmation'] else 'unset'}"
            if "confirmation" in ACTIVE
            else ""
        )
        + (f" records={ACTIVE['records']}" if "records" in ACTIVE else "")
        + (
            f" {STANDIN_FLOOR}={ACTIVE[STANDIN_FLOOR]}"
            if STANDIN_FLOOR in ACTIVE
            else ""
        )
        + (
            f" {BASELINE_FLOOR}={ACTIVE[BASELINE_FLOOR]}"
            if BASELINE_FLOOR in ACTIVE
            else ""
        )
        + (
            f" {MINIMUM_TOTAL}={ACTIVE[MINIMUM_TOTAL]}"
            if MINIMUM_TOTAL in ACTIVE
            else ""
        )
    )
    return ACTIVE


def records_all(challenge_id=None, version=None):
    """Whether the served version keeps every retained record (`RECORDS`); with ``challenge_id`` and ``version``, only
    when they are the served pair. False in a process that never installed the rule."""
    if ACTIVE is None or ACTIVE.get("records") != "all":
        return False
    return challenge_id is None or (
        (challenge_id, version) == (ACTIVE["challenge"], ACTIVE["version"])
    )


def confirmation_rule():
    """The served version's confirmation block (`_confirmation_block`), or None when its crowns need none."""
    return None if ACTIVE is None else ACTIVE.get("confirmation")


def first_crown_bar():
    """The bar a first crown's confirmation number must exceed under ``first_crown`` "open_and_confirmation_bar": the
    same-set bar max(minimum_total, confirmation_floor + margin) (owner OUTSIDE-REVIEW-RULINGS 1a: the floor members
    measured on the SAME confirmation sets); None while the row has no margin or no confirmation floor (that first
    crown waits)."""
    if (
        ACTIVE is None
        or ACTIVE["margin"] is None
        or ACTIVE.get("score", TOTAL) != TOTAL
        or CONFIRMATION_FLOOR not in ACTIVE
    ):
        return None
    bar = ACTIVE[CONFIRMATION_FLOOR] + ACTIVE["margin"]
    if MINIMUM_TOTAL in ACTIVE:
        bar = max(bar, ACTIVE[MINIMUM_TOTAL])
    return bar


def confirm(first, candidate, incumbent):
    """The confirmation verdict of an official-score crown change, or None when the served version needs none.

    ``first`` is true for a crown with no king number to hold against (a first crown, or a challenger to a king that
    failed a mandatory gate), false for a challenger to a scored king; a plain dethrone never reads it. ``candidate`` /
    ``incumbent`` are each grade's filed confirmation record (`confirmation_record`, already checked by `bound_to`) or
    None. Returns ``(verdict, reason)``: ``("CONFIRMED", None)``; ``("WAIT", reason)`` for Carbon's gap
    (an unruled value, a record missing or unavailable: never the candidate's); ``("NOT_CONFIRMED",
    CROWN_NOT_CONFIRMED)`` when the contender's confirmation answers were invalid or its number is below the king's (or
    equal to it, unless the registered ``tie`` is ``"confirms"``).
    """
    rule = confirmation_rule()
    if rule is None:
        return None
    if rule.get("number") not in CONFIRMATION_NUMBERS:
        return "WAIT", CROWN_CONFIRMATION_UNSET
    if first and rule.get("first_crown") not in CONFIRMATION_FIRST_CROWN:
        return "WAIT", CROWN_CONFIRMATION_UNSET
    if not first and rule.get("tie") not in CONFIRMATION_TIE:
        return "WAIT", CROWN_CONFIRMATION_UNSET
    mine = _confirmation_status(candidate)
    if mine == "INVALID":
        return "NOT_CONFIRMED", CROWN_NOT_CONFIRMED
    if mine != "MEASURED":
        return "WAIT", CROWN_CONFIRMATION_UNAVAILABLE
    if first and rule["first_crown"] == "open_and_confirmation_bar":
        bar = first_crown_bar()
        if bar is None:
            return "WAIT", CROWN_CONFIRMATION_UNSET
        if candidate["value"] > bar:
            return "CONFIRMED", None
        return "NOT_CONFIRMED", CROWN_NOT_CONFIRMED
    if first:
        return "CONFIRMED", None
    if _confirmation_status(incumbent) != "MEASURED":
        # the king's own record is missing or holds no number (his regrade on this pack files it): Carbon's, so it waits
        return "WAIT", CROWN_CONFIRMATION_UNAVAILABLE
    own, king = candidate["value"], incumbent["value"]
    if own > king or (own == king and rule["tie"] == "confirms"):
        return "CONFIRMED", None
    return "NOT_CONFIRMED", CROWN_NOT_CONFIRMED


def confirmation_record(captured, exam_key, dual_measurement_sha256):
    """One grade's private confirmation record from its measure's capture (`pool_exam` ``capture["confirmation"]``),
    bound to the grade's exam key and dual measurement; None when the measure kept none (no confirmation set). A capture
    that is not one of the measure's shapes is UNAVAILABLE, so the crown waits (Carbon's, never the candidate's).
    """
    found = captured.get("confirmation") if type(captured) is dict else None
    if found is None:
        return None
    found = found if type(found) is dict else {}
    status, value = found.get("status"), found.get("value")
    if status not in CONFIRMATION_STATUSES or (
        status == "MEASURED" and not _finite(value)
    ):
        status = "UNAVAILABLE"
    reason = found.get("reason")
    return {
        "schema": CONFIRMATION_SCHEMA,
        "exam_key": exam_key,
        "dual_measurement_sha256": dual_measurement_sha256,
        "status": status,
        "value": float(value) if status == "MEASURED" else None,
        "sets_sha256": found.get("sets_sha256"),
        **({} if reason is None else {"reason": str(reason)}),
    }


def decision_record(first, verdict, candidate, incumbent, open_numbers):
    """The private record of one decided confirmation (S3 of bank 8319: per crown the open number, both confirmation
    numbers and the answer), filed beside the decision for the readers of the probe watch and REV 5; never served.

    ``verdict`` is `confirm`'s ``(verdict, reason)`` (CONFIRMED or NOT_CONFIRMED; a wait files nothing), ``candidate`` /
    ``incumbent`` each grade's bound confirmation record or None, ``open_numbers`` the two ranked open numbers
    ``(candidate, incumbent)`` the decision compared."""

    def kept(record):
        if type(record) is not dict:
            return None
        return {
            "status": record.get("status"),
            "value": record.get("value"),
            "sets_sha256": record.get("sets_sha256"),
        }

    return {
        "schema": DECISION_SCHEMA,
        "rule": dict(confirmation_rule() or {}),
        "first": bool(first),
        "verdict": verdict[0],
        "reason": verdict[1],
        "candidate_open": open_numbers[0],
        "incumbent_open": open_numbers[1],
        "candidate_confirmation": kept(candidate),
        "incumbent_confirmation": kept(incumbent),
    }


def bound_to(record, evidence):
    """``record`` when it is the confirmation record of exactly the grade ``evidence`` binds (its dual measurement and
    its pack), else None: a record of another grade never stands in."""
    if (
        type(record) is not dict
        or type(evidence) is not dict
        or record.get("schema") != CONFIRMATION_SCHEMA
        or record.get("dual_measurement_sha256") is None
        or record.get("dual_measurement_sha256")
        != evidence.get("dual_measurement_receipt_sha256")
        or record.get("exam_key") != evidence.get("evaluation_pack_digest")
    ):
        return None
    return record


def _finite(value):
    return (
        type(value) in (int, float)
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _confirmation_status(record):
    if type(record) is not dict:
        return None
    status = record.get("status")
    if status == "MEASURED" and not _finite(record.get("value")):
        return None
    return status


def margin_unset():
    """Whether the rule is installed and the served version has no margin row yet: its crown decisions wait."""
    return ACTIVE is not None and ACTIVE["margin"] is None


def comparator(registered_comparator):
    """The comparator the official-score rule decides with: the registered one with the rule's margin in its noise slot
    (``{"value": margin, "measurement_digest": the rule entry's digest}``), or None when the rule is off. (A receiver serves
    one version, the one `install` read the rule for; `bank_promotion._comparator` still checks the comparator is this
    evaluation's.)"""
    if ACTIVE is None or type(registered_comparator) is not dict:
        return None
    if ACTIVE["margin"] is None:
        # no row yet: margin 0 only SCREENS which contenders would change the crown; each such decision waits
        noise = {"value": 0.0, "measurement_digest": UNSET_DIGEST}
    else:
        noise = {"value": ACTIVE["margin"], "measurement_digest": ACTIVE["digest"]}
    ranked = {**registered_comparator, "rebuild_noise": noise}
    if ACTIVE.get("score", TOTAL) != TOTAL:
        # Carbon's baseline is a total: never compared with another number, so a first crown waits (no floor registered)
        ranked["baseline_total"] = None
    elif (
        ranked.get("baseline_total") is None
        and ACTIVE.get(STANDIN_ROW) is True
        and STANDIN_FLOOR in ACTIVE
    ):
        # PRECEDENCE (model-eval 17414): on a STAND-IN TESTNET row the S2 stand-in floor wins over `BASELINE_FLOOR`
        ranked["baseline_total"] = ACTIVE[STANDIN_FLOOR]
    elif ranked.get("baseline_total") is None and BASELINE_FLOOR in ACTIVE:
        # the row's registered first-crown floor (`BASELINE_FLOOR`): a pack or comparator floor still wins over it
        ranked["baseline_total"] = ACTIVE[BASELINE_FLOOR]
    elif ranked.get("baseline_total") is None and STANDIN_FLOOR in ACTIVE:
        # synthetic testnet stand-in only (`STANDIN_FLOOR`): never on a mainnet row, never over a registered floor
        ranked["baseline_total"] = ACTIVE[STANDIN_FLOOR]
    if (
        MINIMUM_TOTAL in ACTIVE
        and ACTIVE["margin"] is not None
        and ACTIVE.get("score", TOTAL) == TOTAL
        and ranked.get("baseline_total") is not None
    ):
        # the registered minimum (`MINIMUM_TOTAL`): a first crown needs total > max(minimum, floor + margin), so the bar
        # the comparator adds the margin to is never below minimum - margin (with no floor at all, crowns still wait)
        least = ACTIVE[MINIMUM_TOTAL] - ACTIVE["margin"]
        ranked["baseline_total"] = max(ranked["baseline_total"], least)
    return ranked


__all__ = [
    "ACCURACY",
    "ACTIVE",
    "BASELINE_FLOOR",
    "CONFIRMATION_FIRST_CROWN",
    "CONFIRMATION_FLOOR",
    "CONFIRMATION_NUMBERS",
    "CONFIRMATION_SCHEMA",
    "CONFIRMATION_TIE",
    "CROWN_CONFIRMATION_UNAVAILABLE",
    "CROWN_CONFIRMATION_UNSET",
    "CROWN_MARGIN_UNSET",
    "CROWN_NOT_CONFIRMED",
    "DECISION_SCHEMA",
    "FLOOR_MEMBERS",
    "FLOOR_MEMBER_ROLES",
    "MINIMUM_TOTAL",
    "RECORDS",
    "RECORD_RULE",
    "REGISTRY",
    "ROW_EXTRAS",
    "SCHEMA",
    "SCORES",
    "TOTAL",
    "UNRANKED",
    "UNSET_DIGEST",
    "CrownOfficialInvalid",
    "bound_to",
    "comparator",
    "confirm",
    "confirmation_record",
    "confirmation_rule",
    "decided_by",
    "decision_record",
    "first_crown_bar",
    "install",
    "label",
    "margin_unset",
    "ranked_row",
    "reader",
    "records_all",
    "registered",
    "row_check_unknown",
    "score_of",
    "shown_decimals",
    "value",
]
