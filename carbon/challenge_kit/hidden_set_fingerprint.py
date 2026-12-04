"""The hidden-set fingerprint: published at an exam's open, checked against the full set released at its close.

Owner G-LEAD-113 (OWNER_LINES 990, 25 Nov 2026): "hidden-set fingerprint published at open and full set at close"
(also the confirmation set, OWNER_LINES 1089). This module is the pure function both sides run; it reads no hidden
file, network or registry.

- `fingerprint(challenge, version, material)`: custody calls it on a sealed pack's POOL MATERIAL at build time
  (`scripts/dev/sealed_exam/pool_pack.py`, ``record.json`` ``hidden_set_fingerprint``), so it exists before the first
  grade. It is one sha256 per top-level material document (``sets``, the confirmation sets, the in-range cases, the
  scoring cells, the coverage plan, ...) over its canonical JSON, and one ``fingerprint`` over that map with the exam's
  identity. Only digests: no value, row, target or count of the hidden set.
- `verify_release(published, released, open_fingerprint=...)`: anyone runs it at close on the record published then
  (the whole map) and the released documents (``{name: document}``, as published, JSON values). Every released
  document must hash to its digest, the map must hash to its fingerprint, that fingerprint must be the one published
  at the OPEN when given, and a name not in the map refuses. ``complete`` says whether every document was released.
  ``python -m carbon.challenge_kit.hidden_set_fingerprint verify --open-fingerprint sha256:... --published FP.json
  --released DIR`` reads ``DIR/<name>.json`` files and passes (exit 0) only on the COMPLETE set; a partial or empty
  release prints ``hidden_set_release_incomplete`` with the missing names and exits 1 (review-c 14442 (1)).

Disclosure (v2 RULING 14444 on review-c 14442 (2)): at the OPEN only the one top ``fingerprint`` is published; the
per-document digest map stays in custody (the sealed ``record.json``) until CLOSE, published then with the full set.
An unsalted per-document digest of a low-entropy document could be confirmed by hashing guesses, so no per-document
digest goes in any row, page, describe, card or kit before close. No grade reads this module.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

SCHEMA = "carbon.exam.hidden-set-fingerprint.v1"
_DIGEST = re.compile(r"sha256:[0-9a-f]{64}\Z")
_NAME = re.compile(r"[a-z][a-z0-9_]{0,63}\Z")


class FingerprintRefused(ValueError):
    """A material, fingerprint or release this module cannot use; the code names the check, never a value."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _require(condition, code):
    if not condition:
        raise FingerprintRefused(code)


def canonical(value) -> bytes:
    """Sorted, compact, UTF-8 JSON (finite numbers only): the bytes every digest here is taken over."""
    try:
        return json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise FingerprintRefused("hidden_set_document_not_canonical_json") from exc


def digest(value) -> str:
    return "sha256:" + hashlib.sha256(canonical(value)).hexdigest()


def _identity(challenge, version):
    _require(
        type(challenge) is str
        and bool(challenge)
        and type(version) is str
        and bool(version),
        "hidden_set_identity_invalid",
    )


def fingerprint(challenge: str, version: str, material: dict) -> dict:
    """``{schema, challenge, version, documents: {name: sha256}, fingerprint}`` of one pack's pool material."""
    _identity(challenge, version)
    _require(type(material) is dict and bool(material), "hidden_set_material_missing")
    _require(
        all(type(name) is str and _NAME.fullmatch(name) for name in material),
        "hidden_set_document_name_invalid",
    )
    documents = {name: digest(material[name]) for name in sorted(material)}
    body = {
        "schema": SCHEMA,
        "challenge": challenge,
        "version": version,
        "documents": documents,
    }
    return {**body, "fingerprint": digest(body)}


def _published(published):
    _require(
        type(published) is dict
        and set(published)
        == {"schema", "challenge", "version", "documents", "fingerprint"}
        and published["schema"] == SCHEMA,
        "hidden_set_fingerprint_malformed",
    )
    _identity(published["challenge"], published["version"])
    documents = published["documents"]
    _require(
        type(documents) is dict
        and bool(documents)
        and all(
            type(name) is str
            and _NAME.fullmatch(name)
            and type(value) is str
            and _DIGEST.fullmatch(value)
            for name, value in documents.items()
        )
        and type(published["fingerprint"]) is str,
        "hidden_set_fingerprint_malformed",
    )
    body = {k: published[k] for k in ("schema", "challenge", "version", "documents")}
    _require(digest(body) == published["fingerprint"], "hidden_set_fingerprint_differs")
    return documents


def verify_release(
    published: dict, released: dict, *, open_fingerprint: str | None = None
) -> dict:
    """``{"fingerprint", "matched": [names], "not_released": [names], "complete"}`` when every released document hashes
    to its published digest (and the map's fingerprint is ``open_fingerprint``, the one published at the open, when
    given); any mismatch, unknown name or malformed input refuses (`FingerprintRefused`).
    """
    documents = _published(published)
    if open_fingerprint is not None:
        _require(
            open_fingerprint == published["fingerprint"],
            "hidden_set_fingerprint_is_not_the_one_published_at_open",
        )
    _require(type(released) is dict, "hidden_set_release_malformed")
    _require(
        all(name in documents for name in released),
        "hidden_set_release_unknown_document",
    )
    for name, value in released.items():
        _require(digest(value) == documents[name], "hidden_set_release_differs")
    missing = sorted(set(documents) - set(released))
    return {
        "fingerprint": published["fingerprint"],
        "matched": sorted(released),
        "not_released": missing,
        "complete": not missing,
    }


def _read_released(directory):
    released = {}
    for path in sorted(Path(directory).iterdir()):
        _require(
            path.is_file() and not path.is_symlink() and path.suffix == ".json",
            "hidden_set_release_unexpected_entry",
        )
        try:
            released[path.stem] = json.loads(path.read_bytes())
        except (UnicodeError, ValueError) as exc:
            raise FingerprintRefused("hidden_set_release_not_json") from exc
    return released


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser(
        "verify", help="check released documents against a published fingerprint"
    )
    check.add_argument(
        "--open-fingerprint",
        required=True,
        help="the one fingerprint published at the exam's open",
    )
    check.add_argument("--published", type=Path, required=True)
    check.add_argument("--released", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        published = json.loads(args.published.read_bytes())
        result = verify_release(
            published,
            _read_released(args.released),
            open_fingerprint=args.open_fingerprint,
        )
    except FingerprintRefused as refused:
        print(json.dumps({"verified": False, "code": refused.code}, sort_keys=True))
        return 1
    except (OSError, UnicodeError, ValueError):
        print(
            json.dumps(
                {"verified": False, "code": "hidden_set_input_unreadable"},
                sort_keys=True,
            )
        )
        return 1
    if not result["complete"]:
        # a partial or empty release is not the full set the open promised (review-c 14442 (1)): names only
        print(
            json.dumps(
                {
                    "verified": False,
                    "code": "hidden_set_release_incomplete",
                    "not_released": result["not_released"],
                },
                sort_keys=True,
            )
        )
        return 1
    print(json.dumps({"verified": True, **result}, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
