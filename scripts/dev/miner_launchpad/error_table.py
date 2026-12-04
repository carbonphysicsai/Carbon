"""The one error table (miner-ux item 4): what a miner sees, what it means and what to do, whose side it is, and whether
anything was charged.

The words are NOT written here. The "what it means and what to do" column is `supervisor.NEXT_ACTIONS` (a refusal code) or
`projection.GRADE_STATE_WORDS` (a grade state), word for word, so the page, the Launchpad and docs/MINING.md cannot
disagree. This module adds only the two short columns a miner asked for ("ours or yours?", "was I charged?"), each worded
from what that sentence itself says: a refusal whose words do not say whether anything was charged says "Not stated",
never a guess. `render()` writes the markdown block that docs/MINING.md carries between `START` and `END`; a test fails
when the document and this table differ, so editing a sentence means regenerating the block:

    python -m scripts.dev.miner_launchpad.error_table --write docs/MINING.md

A second table, "build and grade failures", is generated from the receiver's own failure classes
(`carbon.development_session.infra_diagnosis.CLASSES` / `public_row`): a new class appears here with no row written by hand.
Its "your daily spot" and "what happens next" cells come from the three failure classes of the owner's failure-handling
rule (OWNER_LINES G-LEAD-10, 20 Nov 2026; `CLASS_TERMS` below), so a class's terms change in one place.

Ordered by what miners actually quote (miner-x, 20 Nov 2026), ours-first within each group. No hidden value, allowance
formula, hardware name or per-output detail appears; the codes are the closed ones a miner already sees.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

START = "<!-- error-table:start (generated: python -m scripts.dev.miner_launchpad.error_table --write docs/MINING.md) -->"
END = "<!-- error-table:end -->"

OURS = "Ours"
YOURS = "Yours"
RULE = "A rule, not a failure"
EITHER = "Either: your connection or the validator"
NOT_STATED = "Not stated"

#: (source, code, whose side, charged?). source "next" = `supervisor.NEXT_ACTIONS`; "grade" = `projection.GRADE_STATE_WORDS`.
ROWS = (
    # --- the validator turned the request away or could not take it: ours ---
    ("next", "TRANSPORT_STALE", OURS, "No: turned away before it was admitted"),
    ("next", "intake_busy", OURS, "No: nothing was sent, charged or graded"),
    ("next", "door_updating", OURS, "No: nothing was charged"),
    ("next", "capacity", OURS, NOT_STATED),
    ("next", "TRANSPORT_CAPACITY", OURS, NOT_STATED),
    # A store failure is raised inside the transport receive, before any request bucket, admission, try or allowance is
    # charged (the door's STORE answer charges no bucket).
    ("next", "TRANSPORT_STORE", OURS, "No: turned away before it was admitted"),
    # raised inside the admission transaction, before its receipt is written: the earlier request stands
    (
        "next",
        "TRANSPORT_CONFLICT",
        NOT_STATED,
        "No: turned away before it was admitted",
    ),
    ("next", "allowance_group_unmapped", OURS, "No graded-exam slot was used"),
    ("next", "allowance_group_unresolved", OURS, "No graded-exam slot was used"),
    ("next", "snapshot_unavailable", OURS, NOT_STATED),
    (
        "next",
        "direct_provider_registration_unavailable",
        "Either: your registration or the validator's chain read",
        NOT_STATED,
    ),
    ("next", "terms_facts_invalid", OURS, "No: nothing was sent, graded or charged"),
    ("next", "terms_unavailable", OURS, "No: nothing was admitted, graded or charged"),
    (
        "next",
        "terms_text_digest_mismatch",
        OURS,
        "No: nothing was sent, graded or charged",
    ),
    ("next", "terms_text_oversized", OURS, "No: nothing was sent, graded or charged"),
    # --- the validator stopped or closed before it ran your submission: ours ---
    ("next", "direct_task_cancelled", OURS, "No: nothing was graded or charged"),
    ("next", "version_closed", OURS, "No: nothing was charged"),
    ("next", "official_version_without_pool", OURS, NOT_STATED),
    ("next", "regrade_case_bank_contract_changed", OURS, NOT_STATED),
    ("grade", "FAILED_INFRA", OURS, "No: a counted slot is given back"),
    (
        "grade",
        "NOT_GRADED",
        NOT_STATED,
        "No: the slot was given back and nothing was charged",
    ),
    # --- a rule of the exam ---
    ("next", "hotkey_submission_waiting", RULE, "No: it used none of your allowance"),
    ("next", "coldkey_submission_waiting", RULE, "No: it used none of your allowance"),
    ("next", "epoch_limit_reached", RULE, "No: it used none of your allowance"),
    (
        "next",
        "exam_daily_allowance_reached",
        RULE,
        "No: it used none of your allowance",
    ),
    (
        "next",
        "same_recipe_already_submitted",
        RULE,
        "No: this final exam is still unused",
    ),
    ("next", "terms_not_accepted", RULE, "No: nothing was sent, graded or charged"),
    ("next", "terms_mismatch", RULE, "No: nothing was graded or charged"),
    ("grade", "ROUND_LIMIT_REACHED", RULE, "Not graded"),
    (
        "grade",
        "SUPERSEDED_BY_OWN_LATER_SUBMIT",
        YOURS + " (your own later submission)",
        "Not graded",
    ),
    # --- yours to fix ---
    ("next", "TRANSPORT_RATE", YOURS + " (too many requests at once)", NOT_STATED),
    ("next", "rate", YOURS + " (too many requests)", NOT_STATED),
    ("next", "fitted_info_over_budget", YOURS, "Nothing was graded"),
    ("next", "candidate_build_refused", YOURS, "Nothing was graded"),
    ("next", "construction_recipe_trust_required", YOURS, "Nothing was graded"),
    ("grade", "RECONSTRUCTION_FAILED", YOURS, "Nothing was graded"),
    ("grade", "CANDIDATE_FAILED", YOURS, "Yes: counted as your try"),
    # --- nothing was sent: the validator does not match this campaign or profile, or its terms could not be read ---
    (
        "next",
        "terms_text_unavailable",
        NOT_STATED,
        "No: nothing was accepted, sent, graded or charged",
    ),
    ("next", "construction_contract_not_registered", NOT_STATED, "Nothing was sent"),
    ("next", "construction_contract_binding_mismatch", NOT_STATED, "Nothing was sent"),
    ("next", "construction_contract_not_served", NOT_STATED, "Nothing was sent"),
    ("next", "construction_intake_challenge_mismatch", NOT_STATED, "Nothing was sent"),
    ("next", "construction_intake_chain_mismatch", NOT_STATED, "Nothing was sent"),
    ("next", "intake_receiver_mismatch", NOT_STATED, "Nothing was sent"),
    # --- could not reach the validator ---
    (
        "next",
        "construction_intake_unavailable",
        EITHER,
        "Not stated; if it got your submission, submitting again returns that result and it is never graded twice",
    ),
    (
        "next",
        "construction_request_deadline",
        EITHER,
        "Not stated; if it got your submission, submitting again returns that result and it is never graded twice",
    ),
)


#: The recipe-side terms of the owner's failure-handling rule (G-LEAD-10, "Go with the table"): the daily spot is used and
#: Carbon does not rebuild. A Carbon-side class carries its own terms in the receiver's class table (`public_row`), so the
#: words and the owner's rule are written once, there.
RECIPE_SIDE = "Yours (your recipe)"
RECIPE_SPOT = "Used: it counts against your daily limit."
RECIPE_NEXT = "Carbon does not rebuild it."
CARBON_SIDE = "Ours (Carbon's)"
CARBON_SPOT = "Returned: it uses none of your daily limit."
#: The recipe-side codes a build or an inference can already end in (the receiver's `failure` observation words), each with
#: the public rule to fit; both are yours and counted as your try, as today.
RECIPE_FAILURES = {
    "WORKER_WALL_LIMIT_REACHED": "Reduce the work so it fits the public time limit (the Challenge's How you're tested page).",
    "WORKER_MEMORY_LIMIT_REACHED": "Reduce memory use so it fits the public memory limit (the Challenge's How you're tested page).",
}


def _sentence(text):
    text = str(text).strip()
    return text[:1].upper() + text[1:] + ("" if text.endswith(".") else ".")


def failure_rows():
    """The failure table rows `(code, what happened, whose side, daily spot, what happens next, what to do)`: the recipe-side
    codes first, then every class of the receiver's own table (`infra_diagnosis.public_row`), the unclassified one last. A
    new class appears here with no row written by hand."""
    from carbon.development_session import infra_diagnosis as diagnosis
    from scripts.dev.miner_launchpad import projection

    rows = []
    for code, todo in RECIPE_FAILURES.items():
        what = "Your recipe's run " + projection.FAILURE_OBSERVATION_WORDS[code] + "."
        rows.append((code, what, RECIPE_SIDE, RECIPE_SPOT, RECIPE_NEXT, todo))
    for code in sorted(
        diagnosis.CLASSES, key=lambda name: (name == diagnosis.UNCLASSIFIED, name)
    ):
        public = diagnosis.public_row(code)
        ours = public["side"] == "carbon"
        rows.append(
            (
                code,
                public["what_happened"],
                CARBON_SIDE if ours else RECIPE_SIDE,
                CARBON_SPOT if not public["charged"] else RECIPE_SPOT,
                _sentence(public["retried_or_owed"]),
                public["next_step"],
            )
        )
    return rows


def _cell(text):
    return re.sub(r"\s+", " ", str(text)).replace("|", "/").strip()


def _words(source, code):
    if source == "next":
        from scripts.dev.miner_launchpad import supervisor

        return supervisor.NEXT_ACTIONS[code]
    from scripts.dev.miner_launchpad import projection

    text = projection.GRADE_STATE_WORDS[code]
    return "Grade state: " + text[:1].upper() + text[1:] + "."


def render():
    """The markdown block (markers included) for docs/MINING.md."""
    lines = [
        START,
        "",
        "#### Refusals, rules and grade states",
        "",
        "| You see | What it means and what to do | Whose side | Charged? |",
        "|---|---|---|---|",
    ]
    for source, code, side, charged in ROWS:
        lines.append(
            f"| `{_cell(code)}` | {_cell(_words(source, code))} | {_cell(side)} | {_cell(charged)} |"
        )
    lines += [
        "",
        "#### Build and grade failures",
        "",
        "| You see | What happened | Whose side | Your daily spot | What happens next | What to do |",
        "|---|---|---|---|---|---|",
    ]
    for row in failure_rows():
        lines.append(
            "| `"
            + _cell(row[0])
            + "` | "
            + " | ".join(_cell(cell) for cell in row[1:])
            + " |"
        )
    lines += [
        "",
        (
            "*Not stated* means that code's own words do not say, so this table does not guess. If a message repeats, "
            "send us the UTC time and the last 4 characters of your hotkey."
        ),
        "",
        END,
    ]
    return "\n".join(lines)


def document_block(text):
    """The marked block inside ``text`` (markers included), or None."""
    start = text.find(START)
    end = text.find(END)
    if start < 0 or end < start:
        return None
    return text[start : end + len(END)]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--write", metavar="MINING_MD", help="rewrite the block in this file"
    )
    args = parser.parse_args(argv)
    block = render()
    if not args.write:
        sys.stdout.write(block + "\n")
        return 0
    path = Path(args.write)
    text = path.read_bytes().decode("utf-8")
    old = document_block(text)
    if old is None:
        sys.stderr.write(
            "the markers are not in the file; add them where the table goes\n"
        )
        return 2
    path.write_bytes(text.replace(old, block).encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
