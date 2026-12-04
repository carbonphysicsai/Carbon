"""The "How you're tested" page of a family registered by data, rendered from its own files (case-procs G2 queue).

    python -I -B scripts/dev/family_page.py --facts kits/<family>/facts.json --published kits/<family>/published_exam.json
        --lines LINES.json

``render(facts, published, lines)`` is a pure function: every name, unit, range and rule on the page comes from the
family's facts file (`data_family_build`), its published file (kind ``accuracy_parts``, `published_exam`) or the
version's "How you are tested" lines (``published_exam.how_you_are_tested``, which already reads the registered rows:
parts, gates, speed ceiling). Nothing is typed here but the page's headings and the words that join the values.

It refuses (``FamilyPageRefused``, naming the field) a facts or published file that is missing a field, a published file
of another kind (a menu-kind page is ``published_exam``'s own), a version that differs between the two files, and an
input with no published range: every input is either in ``sections.limits.inputs`` (two bounds) or in
``sections.limits.fixed_context``, so no miner sees an input without its range (miner-ux C4 walk F1). Development tool;
it decides nothing and publishes nothing.
"""

from __future__ import annotations

import argparse
import json
import sys

ACCURACY_PARTS = "accuracy_parts"


class FamilyPageRefused(ValueError):
    """A family's files cannot make its page: the named field is missing or malformed (the family's fault)."""

    code = "family_page_refused"


def _need(condition, reason) -> None:
    if not condition:
        raise FamilyPageRefused(reason)


def _text(value) -> bool:
    return type(value) is str and bool(value.strip())


def _names_units(facts, side):
    block = facts.get(side)
    _need(type(block) is dict, f"facts_{side}")
    names, units = block.get("names"), block.get("units")
    _need(
        type(names) is list
        and type(units) is list
        and bool(names)
        and len(names) == len(units)
        and all(map(_text, names + units)),
        f"facts_{side}",
    )
    return list(zip(names, units))


def _bounds(value):
    return (
        type(value) is list
        and len(value) == 2
        and all(type(v) in (int, float) for v in value)
    )


def _number(value) -> str:
    return f"{value:g}"


def render(facts: dict, published: dict, lines: list) -> str:
    """The page as markdown, from the family's facts, its published file and its how-tested lines."""
    _need(type(facts) is dict, "facts")
    _need(type(published) is dict, "published")
    challenge, version = facts.get("challenge"), facts.get("version")
    _need(_text(challenge) and _text(version), "facts_version")
    inputs = _names_units(facts, "inputs")
    outputs = _names_units(facts, "outputs")
    _need(_text(facts.get("train_format")), "facts_train_format")
    contract = facts.get("physics_contract")
    _need(
        type(contract) is dict and type(contract.get("definition")) is dict,
        "facts_physics_contract",
    )
    _need(published.get("kind") == ACCURACY_PARTS, "published_kind")
    _need(published.get("version") == f"{challenge} {version}", "published_version")
    limits = (published.get("sections") or {}).get("limits")
    _need(
        type(limits) is dict and type(limits.get("inputs")) is dict, "published_limits"
    )
    ranges = limits["inputs"]
    fixed = limits.get("fixed_context", {})
    _need(type(fixed) is dict, "published_fixed_context")
    for name, _unit in inputs:
        _need(
            (name in ranges and _bounds(ranges[name])) or name in fixed,
            f"input_without_range: {name}",
        )
    _need(
        type(lines) is list
        and bool(lines)
        and all(
            type(line) is dict and _text(line.get("title")) and _text(line.get("text"))
            for line in lines
        ),
        "how_lines",
    )

    page = [f"# {challenge} {version}: how you're tested", "", "## What you model", ""]
    for key, value in contract["definition"].items():
        if _text(value):
            page.append(f"- {key}: {value}")
    page += ["", "| Input | Unit | Range |", "|---|---|---|"]
    for name, unit in inputs:
        if name in ranges:
            low, high = ranges[name]
            page.append(f"| `{name}` | {unit} | {_number(low)} to {_number(high)} |")
        else:
            page.append(f"| `{name}` | {unit} | fixed at {fixed[name]} |")
    page += ["", "| Output | Unit |", "|---|---|"]
    page += [f"| `{name}` | {unit} |" for name, unit in outputs]
    page += ["", f"The training set: {facts['train_format']}.", ""]
    for line in lines:
        page += [f"## {line['title']}", "", line["text"], ""]
    return "\n".join(page)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--facts", required=True)
    parser.add_argument("--published", required=True)
    parser.add_argument("--lines", required=True)
    args = parser.parse_args(argv)
    documents = []
    for path in (args.facts, args.published, args.lines):
        with open(path, encoding="utf-8") as handle:
            documents.append(json.load(handle))
    try:
        sys.stdout.write(render(*documents) + "\n")
    except FamilyPageRefused as refused:
        sys.stderr.write(f"{FamilyPageRefused.code}: {refused}\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
