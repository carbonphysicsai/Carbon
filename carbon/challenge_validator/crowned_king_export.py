"""The post-crown exporter (owner CROWNED-KING-R2-EXPORTER, 6 Dec 2026): each NEW king of RB 2.1, AI Chip Cooling 1.1 and
Motor 1.10 goes to the R2 bucket ``carbon-crowned-kings/<challenge_id>/<version>/<submission hex>/`` (a LATER crown of
the same submission with another receipt, e.g. a re-crown after a regrade or on a new pack, to ``<submission
hex>.<crowned stamp>/``, so it is exported and nothing is overwritten) as exactly:

- ``recipe.json``;
- ``submission/manifest.json`` and ``submission/<hex>.json`` (the Level-4 graph documents, `carbon.level4.staging`'s
  directory form);
- ``state.npz`` (the trained state the door built);
- ``public_receipt.json`` with exactly `RECEIPT_KEYS`;
- ``SHA256SUMS`` (``sha256sum`` lines for every file above, not itself).

Two processes, two users, so the one holding the credential and the network can open nothing but the drop:

1. ``prepare`` runs as the door's user, with no network (the unit sets ``PrivateNetwork``) and no credential. It reads
   only: the pool store's ``incumbent`` row, the king's ``models`` digests and admitted hotkey (three SELECTs on a
   read-only connection); the signed PUBLIC board (king hotkey, its shown total, ``crowned_utc``); and from the king's
   development folder exactly ``recipe.json``, ``state.npz`` and ``source-envelope.json``. Every byte is checked
   against the recorded digests, the receipt is built from the allow-list (never by filtering a richer record), the
   drop is verified (`verify_drop`) and only then renamed into the spool, readable by the exporter's group.
2. ``upload`` runs as the exporter's user. It reads the spool and its own state folder, and the credential from the
   operator's env file (path only in its config; owner-only file; values never printed). It verifies each drop again,
   then writes each object with a conditional PUT (``If-None-Match: *``): an existing object is never overwritten (an
   existing object with other bytes refuses the drop), ``SHA256SUMS`` last. Retries back off; a failure is logged and
   retried on the next timer run. Nothing here is in the crown, weights or door path.

The bucket is PRIVATE (owner, 6 Dec). Deploy: the owner keeps the bucket's public access off, its r2.dev URL off and no
custom domain, and places a bucket-scoped write-only key in the env file. Before uploading, `check_private` writes one
probe under ``test/privacy-probe/`` and refuses to start if it reads back without a signature through the S3 endpoint
or any URL base listed in the config's ``public_probe``.

No backfill: a crown decided before the config's ``not_before_utc`` is never exported. carbon-engine's
``verify_crowned_winner_drop`` is not in this repository; `verify_drop` is the same allow-list check, run before upload.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import datetime
import hashlib
import hmac
import http.client
import json
import math
import os
import re
import sqlite3
import stat
import sys
import time
import urllib.parse
from decimal import ROUND_FLOOR, Decimal
from pathlib import Path

PREPARE_SCHEMA = "carbon.crowned-king-export.prepare.v1"
UPLOAD_SCHEMA = "carbon.crowned-king-export.upload.v1"
#: The versions the owner named; a config cannot add another.
EXPORT_VERSIONS = frozenset(
    {
        ("f08-ribbed-bracket", "2.1"),
        ("ai-chip-cooling", "1.1"),
        ("electric-motor-magnetics", "1.10"),
    }
)
RECEIPT_KEYS = (
    "challenge_id",
    "version",
    "submission_digest",
    "state_sha256",
    "recipe_digest",
    "crowned_utc",
    "public_board_total",
)
RECIPE, STATE, RECEIPT, SUMS = (
    "recipe.json",
    "state.npz",
    "public_receipt.json",
    "SHA256SUMS",
)
MANIFEST = "submission/manifest.json"
#: The only pool-store reads: the incumbent row, the king's two model digests (never its state blob), its hotkey.
READS = (
    "SELECT model_id, since FROM incumbent WHERE id=1",
    "SELECT recipe_digest, state_digest FROM models WHERE model_id=?",
    "SELECT hotkey FROM submissions WHERE submission_id=?",
)
#: The development-folder files `prepare` opens, and nothing else there.
SOURCE_FILES = ("recipe.json", "state.npz", "source-envelope.json")
DEFAULT_BUCKET = "carbon-crowned-kings"
#: The receipt total: the board's shown total rounded DOWN to 4 decimals, never a finer or raw number.
TOTAL_GRID = Decimal("0.0001")
MAX_FILE_BYTES = 2 * 1024**3
MAX_SMALL_BYTES = 64 * 1024**2
ATTEMPTS = 4
BACKOFF_SECONDS = 2.0

_HEX = re.compile(r"[0-9a-f]{64}\Z")
#: A drop folder: the submission hex for its first crown, then ``<hex>.<crowned stamp>`` for each LATER crown of the
#: same submission whose receipt differs (a re-crown on a regrade or a new pack: a new crowned_utc, total or state), so
#: a re-crown is exported and the first crown's objects are never overwritten.
_DROP_NAME = re.compile(r"([0-9a-f]{64})(?:\.(\d{8}T\d{6}Z))?\Z")
_DOC = re.compile(r"submission/([0-9a-f]{64})\.json\Z")
_TASK = re.compile(r"rtsk_[0-9a-f]{64}\Z")
_UTC = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z\Z")
_PREFIX = re.compile(r"(test/[a-z0-9][a-z0-9-]{0,62}/)?\Z")
_BUCKET = re.compile(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]\Z")
_ENV_KEY = re.compile(r"[A-Z][A-Z0-9_]{0,63}\Z")
_ACCOUNT = re.compile(r"[0-9a-f]{32}\Z")


class ExportRefused(Exception):
    """A typed refusal; ``code`` is safe to log (it never carries a value read from a file)."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def floor_total(value):
    """``value`` rounded DOWN to 4 decimals (decimal arithmetic on the float's shortest form), in [0, 1]."""
    if (
        type(value) not in (int, float)
        or isinstance(value, bool)
        or math.isnan(value)
        or not 0 <= value <= 1
    ):
        raise ExportRefused("board_total_invalid")
    return float(Decimal(repr(float(value))).quantize(TOTAL_GRID, rounding=ROUND_FLOOR))


def _read_regular(path, limit=MAX_FILE_BYTES):
    """The bytes of a regular file (never a symlink), at most ``limit`` bytes."""
    info = os.lstat(path)
    if not stat.S_ISREG(info.st_mode):
        raise ExportRefused("not_a_regular_file")
    if info.st_size > limit:
        raise ExportRefused("file_too_large")
    with open(path, "rb") as handle:
        return handle.read()


def _owner_only(path, code):
    info = os.lstat(path)
    if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
        raise ExportRefused(code)
    if hasattr(os, "geteuid") and info.st_uid != os.geteuid():
        raise ExportRefused(code)


# --- the drop: one folder, checked by the allow-list --------------------------------------------------------------


def sums_text(files):
    """``SHA256SUMS`` for ``files`` (relative name -> bytes): ``sha256sum`` lines, sorted by name."""
    return "".join(f"{_sha(files[name])}  {name}\n" for name in sorted(files)).encode(
        "ascii"
    )


def receipt_bytes(values):
    """The receipt from exactly `RECEIPT_KEYS` (a missing or extra key refuses), canonical JSON."""
    if type(values) is not dict or set(values) != set(RECEIPT_KEYS):
        raise ExportRefused("receipt_keys")
    return (json.dumps(values, sort_keys=True, separators=(",", ":")) + "\n").encode(
        "ascii"
    )


def _drop_files(folder):
    """Relative name -> bytes for every entry under ``folder``; a symlink, a special file or an unexpected folder
    refuses."""
    root = Path(folder)
    files = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        info = os.lstat(path)
        if stat.S_ISDIR(info.st_mode):
            if relative != "submission":
                raise ExportRefused("drop_unexpected_entry")
            continue
        if not stat.S_ISREG(info.st_mode):
            raise ExportRefused("drop_unexpected_entry")
        files[relative] = _read_regular(path)
    return files


def verify_drop(folder, *, challenge_id=None, version=None):
    """The drop's files (name -> bytes) once every check passes, else `ExportRefused`:

    - exactly recipe.json, state.npz, public_receipt.json, SHA256SUMS, submission/manifest.json and at least one
      submission/<hex>.json, nothing else;
    - each document's name is its own sha256, the manifest's sha256 is the receipt's submission digest and the folder's
      name, and the recipe binds that submission to the receipt's Challenge version;
    - the receipt has exactly `RECEIPT_KEYS`, a named version, the state and recipe digests of the files, a UTC time
      and a total on the 4-decimal grid;
    - SHA256SUMS is exactly the sorted ``sha256sum`` lines of every other file.
    """
    files = _drop_files(folder)
    names = set(files)
    documents = {name for name in names if _DOC.fullmatch(name)}
    if names - documents != {RECIPE, STATE, RECEIPT, SUMS, MANIFEST} or not documents:
        raise ExportRefused("drop_files")
    for name in documents:
        if _DOC.fullmatch(name).group(1) != _sha(files[name]):
            raise ExportRefused("drop_document_digest")
    try:
        receipt = json.loads(files[RECEIPT])
        recipe = json.loads(files[RECIPE])
    except ValueError:
        raise ExportRefused("drop_json") from None
    if type(receipt) is not dict or set(receipt) != set(RECEIPT_KEYS):
        raise ExportRefused("receipt_keys")
    if files[RECEIPT] != receipt_bytes(receipt):
        raise ExportRefused("receipt_not_canonical")
    key = (receipt["challenge_id"], receipt["version"])
    if key not in EXPORT_VERSIONS or (
        challenge_id is not None and key != (challenge_id, version)
    ):
        raise ExportRefused("receipt_version")
    submission = "sha256:" + _sha(files[MANIFEST])
    if receipt["submission_digest"] != submission:
        raise ExportRefused("receipt_submission_digest")
    folder_name = _DROP_NAME.fullmatch(Path(folder).name)
    if folder_name is None or folder_name.group(1) != submission[7:]:
        raise ExportRefused("drop_folder_name")
    if receipt["state_sha256"] != _sha(files[STATE]):
        raise ExportRefused("receipt_state_sha256")
    if receipt["recipe_digest"] != "sha256:" + _sha(files[RECIPE]):
        raise ExportRefused("receipt_recipe_digest")
    if type(receipt["crowned_utc"]) is not str or not _UTC.fullmatch(
        receipt["crowned_utc"]
    ):
        raise ExportRefused("receipt_crowned_utc")
    if folder_name.group(2) is not None and folder_name.group(2) != crown_stamp(
        receipt["crowned_utc"]
    ):
        raise ExportRefused("drop_folder_name")
    total = receipt["public_board_total"]
    if type(total) is not float or floor_total(total) != total:
        raise ExportRefused("receipt_total")
    try:
        named = recipe["challenge"]
        bound = recipe["source"]["submission_digest"]
    except (TypeError, KeyError):
        raise ExportRefused("recipe_shape") from None
    if (
        type(named) is not dict
        or (named.get("id"), named.get("version")) != key
        or bound != submission
    ):
        raise ExportRefused("recipe_binding")
    others = {name: raw for name, raw in files.items() if name != SUMS}
    if files[SUMS] != sums_text(others):
        raise ExportRefused("drop_sums")
    return files


# --- prepare: the door's side, no network ---------------------------------------------------------------------------


@contextlib.contextmanager
def _readonly(path):
    """A read-only connection to an existing owner-only pool store (never a symlink; never created or written)."""
    path = Path(path)
    info = os.lstat(path)
    if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
        raise ExportRefused("pool_store_not_owner_only")
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        connection.execute("PRAGMA query_only=ON")
        yield connection
    finally:
        connection.close()


def crown_row(pool_store):
    """The incumbent's ``{model_id, since, recipe_digest, state_digest, hotkey}``, or None with no king. The only
    reads of the pool store: the incumbent row, the king's two model digests (never its state blob) and its admitted
    hotkey."""
    with _readonly(pool_store) as db:
        row = db.execute(READS[0]).fetchone()
        if row is None:
            return None
        model_id, since = row
        digests = db.execute(READS[1], (model_id,)).fetchone()
        hotkey = db.execute(READS[2], (model_id,)).fetchone()
    if type(model_id) is not str or not _TASK.fullmatch(model_id):
        raise ExportRefused("king_not_a_task")
    if digests is None:
        raise ExportRefused("king_state_absent")
    if type(since) not in (int, float) or isinstance(since, bool) or since <= 0:
        raise ExportRefused("king_since_invalid")
    return {
        "model_id": model_id,
        "since": float(since),
        "recipe_digest": digests[0],
        "state_digest": digests[1],
        "hotkey": None if hotkey is None else hotkey[0],
    }


def _utc(seconds):
    return datetime.datetime.fromtimestamp(int(seconds), datetime.UTC).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )


def crown_stamp(crowned_utc):
    """A receipt's ``crowned_utc`` as a folder suffix: ``2026-12-07T00:56:05Z`` -> ``20261207T005605Z``."""
    return crowned_utc.replace("-", "").replace(":", "")


def public_king(board_path, challenge_id, version, feed_key):
    """``(hotkey, shown total, crowned_utc or None)`` from the signed public board, or `ExportRefused`."""
    from . import launch_board_file

    board = launch_board_file.read_board(board_path, challenge_id, feed_key)
    if board is None:
        raise ExportRefused("board_unverified")
    if (board.get("challenge") or {}).get("version") != version:
        raise ExportRefused("board_version")
    section = board.get("king") or {}
    king = section.get("king")
    if type(king) is not dict:
        raise ExportRefused("board_no_king")
    return king["hotkey"], king["total"], section.get("crowned_utc")


def prepare_one(item, spool, not_before):
    """Prepare one Challenge version's current king into ``spool``: the drop's path, or None (no king, or a crown
    decided before ``not_before``); `ExportRefused` on any mismatch. An existing drop of the same crown (the same
    receipt) is left as is; a later crown of the same submission with another receipt (a re-crown after a regrade or on
    a new pack) becomes its own drop ``<hex>.<crowned stamp>``, never a silent reuse of the old one.
    """
    challenge_id, version = item["id"], item["version"]
    if (challenge_id, version) not in EXPORT_VERSIONS:
        raise ExportRefused("version_not_exported")
    crown = crown_row(item["pool_store"])
    if crown is None or crown["since"] < not_before:
        return None
    hotkey, shown, crowned_utc = public_king(
        item["board"], challenge_id, version, item["feed_key"]
    )
    if crown["hotkey"] != hotkey:
        raise ExportRefused("king_mismatch")
    if crowned_utc is not None and crowned_utc != _utc(crown["since"]):
        raise ExportRefused("crowned_utc_mismatch")
    task = Path(item["artifacts"]) / crown["model_id"]
    source = {name: _read_regular(task / name) for name in SOURCE_FILES}
    if "sha256:" + _sha(source[STATE]) != crown["state_digest"]:
        raise ExportRefused("state_digest_mismatch")
    if "sha256:" + _sha(source[RECIPE]) != crown["recipe_digest"]:
        raise ExportRefused("recipe_digest_mismatch")
    from carbon.level4 import graph, staging

    try:
        submission, raw_manifest, documents = staging.from_envelope(
            json.loads(source["source-envelope.json"])
        )
    except (ValueError, graph.GraphRefused):
        raise ExportRefused("source_envelope_invalid") from None
    files = {
        RECIPE: source[RECIPE],
        STATE: source[STATE],
        MANIFEST: raw_manifest,
        **{
            "submission/" + name.split(":", 1)[1] + ".json": raw
            for name, raw in documents.items()
        },
    }
    files[RECEIPT] = receipt_bytes(
        {
            "challenge_id": challenge_id,
            "version": version,
            "submission_digest": submission,
            "state_sha256": _sha(source[STATE]),
            "recipe_digest": crown["recipe_digest"],
            "crowned_utc": _utc(crown["since"]),
            "public_board_total": floor_total(shown),
        }
    )
    files[SUMS] = sums_text(files)
    base = Path(spool) / challenge_id / version
    final = base / submission.split(":", 1)[1]
    if final.exists():
        if (
            verify_drop(final, challenge_id=challenge_id, version=version)[RECEIPT]
            == files[RECEIPT]
        ):
            return final
        # the same submission crowned again with another receipt: its own drop, the first one untouched
        final = base / (final.name + "." + crown_stamp(_utc(crown["since"])))
        if final.exists():
            if (
                verify_drop(final, challenge_id=challenge_id, version=version)[RECEIPT]
                != files[RECEIPT]
            ):
                raise ExportRefused("recrown_drop_differs")
            return final
    import shutil

    incoming = Path(spool) / ".incoming" / str(os.getpid())
    staging_dir = incoming / final.name
    try:
        for name, raw in files.items():
            path = staging_dir / name
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o750)
            with open(path, "xb") as handle:
                handle.write(raw)
            os.chmod(path, 0o640)
        verify_drop(staging_dir, challenge_id=challenge_id, version=version)
        final.parent.mkdir(parents=True, exist_ok=True, mode=0o750)
        os.rename(staging_dir, final)
    finally:
        shutil.rmtree(incoming, ignore_errors=True)
    return final


def load_prepare_config(path):
    _owner_only(path, "config_not_owner_only")
    config = json.loads(_read_regular(path, MAX_SMALL_BYTES))
    if (
        type(config) is not dict
        or set(config) != {"schema", "spool", "not_before_utc", "challenges"}
        or config["schema"] != PREPARE_SCHEMA
        or type(config["challenges"]) is not list
        or type(config["not_before_utc"]) is not str
        or not _UTC.fullmatch(config["not_before_utc"])
    ):
        raise ExportRefused("config_shape")
    for item in config["challenges"]:
        if type(item) is not dict or set(item) != {
            "id",
            "version",
            "pool_store",
            "artifacts",
            "board",
            "feed_key",
        }:
            raise ExportRefused("config_shape")
        if (item["id"], item["version"]) not in EXPORT_VERSIONS:
            raise ExportRefused("version_not_exported")
    return config


def prepare(config):
    """One pass over every configured version; returns (prepared paths, refusal codes by version)."""
    not_before = datetime.datetime.strptime(
        config["not_before_utc"], "%Y-%m-%dT%H:%M:%SZ"
    ).replace(tzinfo=datetime.UTC)
    prepared, refused = [], {}
    for item in config["challenges"]:
        try:
            drop = prepare_one(item, config["spool"], not_before.timestamp())
        except ExportRefused as refusal:
            refused[f"{item['id']} {item['version']}"] = refusal.code
            continue
        except (OSError, sqlite3.Error):
            refused[f"{item['id']} {item['version']}"] = "source_unreadable"
            continue
        if drop is not None:
            prepared.append(drop)
    return prepared, refused


# --- upload: the exporter's side ------------------------------------------------------------------------------------


def load_credential(path):
    """The R2 credential from the operator's env file (owner-only, this user's): ``R2_ACCOUNT_ID``,
    ``R2_ACCESS_KEY_ID``, ``R2_SECRET_ACCESS_KEY`` and optionally ``R2_ENDPOINT``. Values are never logged.
    """
    _owner_only(path, "credential_not_owner_only")
    values = {}
    for line in _read_regular(path, 65536).decode("utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, sep, value = line.partition("=")
        name = name.strip()
        if not sep or not _ENV_KEY.fullmatch(name) or name in values:
            raise ExportRefused("credential_shape")
        values[name] = value.strip().strip('"').strip("'")
    required = {"R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY"}
    if not required <= set(values) or set(values) - required - {"R2_ENDPOINT"}:
        raise ExportRefused("credential_shape")
    if not _ACCOUNT.fullmatch(values["R2_ACCOUNT_ID"]):
        raise ExportRefused("credential_shape")
    endpoint = values.get(
        "R2_ENDPOINT", f"https://{values['R2_ACCOUNT_ID']}.r2.cloudflarestorage.com"
    )
    parsed = urllib.parse.urlsplit(endpoint)
    local = parsed.hostname in ("127.0.0.1", "localhost")
    if (
        parsed.scheme not in ("https", "http")
        or (parsed.scheme == "http" and not local)
        or parsed.path not in ("", "/")
        or parsed.query
    ):
        raise ExportRefused("credential_endpoint")
    return {
        "access_key": values["R2_ACCESS_KEY_ID"],
        "secret": values["R2_SECRET_ACCESS_KEY"],
        "scheme": parsed.scheme,
        "host": parsed.netloc,
    }


class R2Client:
    """The S3-compatible API of R2, signed with AWS Signature V4 (region ``auto``), path-style; stdlib only."""

    def __init__(self, credential, bucket, *, clock=time.time, connect=None):
        self.credential = credential
        self.bucket = bucket
        self.clock = clock
        self._connect = connect or self._default_connect

    def _default_connect(self):
        kind = (
            http.client.HTTPSConnection
            if self.credential["scheme"] == "https"
            else http.client.HTTPConnection
        )
        return kind(self.credential["host"], timeout=120)

    def _path(self, key):
        parts = [self.bucket, *key.split("/")]
        return "/" + "/".join(urllib.parse.quote(part, safe="-_.~") for part in parts)

    def _signed(self, method, key, body, extra):
        moment = datetime.datetime.fromtimestamp(self.clock(), datetime.UTC)
        stamp, day = moment.strftime("%Y%m%dT%H%M%SZ"), moment.strftime("%Y%m%d")
        payload = _sha(body)
        headers = {
            "host": self.credential["host"],
            "x-amz-content-sha256": payload,
            "x-amz-date": stamp,
        }
        signed = ";".join(sorted(headers))
        canonical = "\n".join(
            [
                method,
                self._path(key),
                "",
                "".join(f"{name}:{headers[name]}\n" for name in sorted(headers)),
                signed,
                payload,
            ]
        )
        scope = f"{day}/auto/s3/aws4_request"
        to_sign = "\n".join(
            ["AWS4-HMAC-SHA256", stamp, scope, _sha(canonical.encode("utf-8"))]
        )
        secret = ("AWS4" + self.credential["secret"]).encode("utf-8")
        signing = secret
        for part in (day, "auto", "s3", "aws4_request"):
            signing = hmac.new(signing, part.encode("utf-8"), hashlib.sha256).digest()
        signature = hmac.new(
            signing, to_sign.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        headers["authorization"] = (
            f"AWS4-HMAC-SHA256 Credential={self.credential['access_key']}/{scope}, "
            f"SignedHeaders={signed}, Signature={signature}"
        )
        headers.update(extra)
        return headers

    def request(self, method, key, body=b"", extra=None):
        """``(status, headers)``; a connection failure raises OSError."""
        headers = self._signed(method, key, body, extra or {})
        connection = self._connect()
        try:
            connection.request(method, self._path(key), body=body, headers=headers)
            response = connection.getresponse()
            response.read()
            return response.status, {k.lower(): v for k, v in response.getheaders()}
        finally:
            connection.close()

    def put_new(self, key, body):
        """Write ``key`` only if absent: "written", "same" (present with these bytes) or `ExportRefused`."""
        md5 = hashlib.md5(body, usedforsecurity=False)
        status, _ = self.request(
            "PUT",
            key,
            body,
            {
                "if-none-match": "*",
                "content-md5": base64.b64encode(md5.digest()).decode("ascii"),
                "content-length": str(len(body)),
            },
        )
        if status in (200, 201):
            return "written"
        if status != 412:
            raise _Status(status)
        status, headers = self.request("HEAD", key)
        if status != 200:
            # present, but this key cannot read it: never overwrite, never assume it is ours
            raise ExportRefused("bucket_object_present_unverified")
        if headers.get("etag", "").strip('"') != md5.hexdigest():
            raise ExportRefused("bucket_object_differs")
        return "same"


class _Status(Exception):
    def __init__(self, status):
        super().__init__(status)
        self.status = status


def _with_retry(action, *, sleep=time.sleep):
    for attempt in range(ATTEMPTS):
        try:
            return action()
        except (OSError, _Status) as failure:
            transient = not isinstance(failure, _Status) or failure.status in (
                429,
                500,
                502,
                503,
                504,
            )
            if not transient or attempt == ATTEMPTS - 1:
                code = (
                    f"http_{failure.status}"
                    if isinstance(failure, _Status)
                    else "network"
                )
                raise ExportRefused(f"upload_failed_{code}") from None
            sleep(BACKOFF_SECONDS * 2**attempt)
    raise AssertionError("unreachable")


def upload_drop(client, folder, prefix, *, sleep=time.sleep):
    """Upload one verified drop under ``prefix``, ``SHA256SUMS`` last; returns {name: "written" | "same"}."""
    files = verify_drop(folder)
    receipt = json.loads(files[RECEIPT])
    # the verified folder name: the submission hex, or ``<hex>.<crowned stamp>`` for a re-crown (`verify_drop`)
    base = (
        f"{prefix}{receipt['challenge_id']}/{receipt['version']}/{Path(folder).name}/"
    )
    order = sorted(name for name in files if name != SUMS) + [SUMS]
    outcome = {}
    for name in order:
        outcome[name] = _with_retry(
            lambda name=name: client.put_new(base + name, files[name]), sleep=sleep
        )
    return outcome


#: The bucket is private (owner, 6 Dec: "It's not public"). Before any upload the exporter writes one probe object under
#: this TEST prefix and reads it back UNSIGNED through the S3 endpoint and every public URL base the operator lists (the
#: bucket's r2.dev URL or a custom domain, if one was ever made): any answer below 400 refuses to start. Re-checked
#: once a day. The key stays write-only: a probe object it cannot delete is the cost.
PROBE_PREFIX = "test/privacy-probe/"
PRIVACY_MARKER = "privacy.ok"
PRIVACY_MAX_AGE_SECONDS = 24 * 3600


def anonymous_get(url, *, timeout=20):
    """The HTTP status of one UNSIGNED GET of ``url`` (no redirect followed), or None when nothing answers."""
    parsed = urllib.parse.urlsplit(url)
    kind = (
        http.client.HTTPSConnection
        if parsed.scheme == "https"
        else http.client.HTTPConnection
    )
    connection = kind(parsed.netloc, timeout=timeout)
    try:
        connection.request("GET", parsed.path or "/")
        response = connection.getresponse()
        response.read(1024)
        return response.status
    except OSError:
        return None
    finally:
        connection.close()


def check_private(client, public_bases, state, *, clock=time.time, get=anonymous_get):
    """Refuse (`ExportRefused` ``bucket_publicly_readable``) when a fresh probe object is readable without a signature;
    a fresh ``privacy.ok`` marker skips the probe."""
    marker = Path(state) / PRIVACY_MARKER
    with contextlib.suppress(OSError):
        if clock() - marker.stat().st_mtime < PRIVACY_MAX_AGE_SECONDS:
            return
    key = f"{PROBE_PREFIX}{int(clock())}-{os.getpid()}.txt"
    _with_retry(lambda: client.put_new(key, b"carbon private bucket probe\n"))
    endpoint = f"{client.credential['scheme']}://{client.credential['host']}"
    urls = [f"{endpoint}{client._path(key)}"] + [
        base.rstrip("/") + "/" + key for base in public_bases
    ]
    for url in urls:
        status = get(url)
        if status is not None and status < 400:
            raise ExportRefused("bucket_publicly_readable")
    Path(state).mkdir(parents=True, exist_ok=True, mode=0o700)
    marker.write_text(f"{int(clock())}\n", encoding="ascii")


def load_upload_config(path):
    _owner_only(path, "config_not_owner_only")
    config = json.loads(_read_regular(path, MAX_SMALL_BYTES))
    keys = {"schema", "spool", "state", "env_file", "bucket", "prefix", "public_probe"}
    if (
        type(config) is not dict
        or set(config) != keys
        or config["schema"] != UPLOAD_SCHEMA
        or type(config["bucket"]) is not str
        or not _BUCKET.fullmatch(config["bucket"])
        or type(config["prefix"]) is not str
        or not _PREFIX.fullmatch(config["prefix"])
        or type(config["public_probe"]) is not list
        or not all(
            type(base) is str and base.startswith("https://")
            for base in config["public_probe"]
        )
    ):
        raise ExportRefused("config_shape")
    return config


def ready_drops(spool):
    """Every drop folder under ``spool`` (``<challenge>/<version>/<hex>``), sorted."""
    root = Path(spool)
    found = []
    for challenge_id, version in sorted(EXPORT_VERSIONS):
        base = root / challenge_id / version
        if base.is_dir():
            found.extend(
                path
                for path in sorted(base.iterdir())
                if path.is_dir() and _DROP_NAME.fullmatch(path.name)
            )
    return found


def upload(config, *, client=None, sleep=time.sleep, get=anonymous_get):
    """One pass: upload each drop not yet marked done in the state folder; returns (done, refusal codes by drop). A
    bucket readable without a signature uploads nothing (refusal key ``privacy``)."""
    if client is None:
        client = R2Client(load_credential(config["env_file"]), config["bucket"])
    state = Path(config["state"])
    try:
        check_private(client, config.get("public_probe", []), state, get=get)
    except ExportRefused as refusal:
        return [], {"privacy": refusal.code}
    done, refused = [], {}
    for drop in ready_drops(config["spool"]):
        label = f"{drop.parent.parent.name}/{drop.parent.name}/{drop.name}"
        marker = state / (
            hashlib.sha256((config["prefix"] + label).encode()).hexdigest() + ".done"
        )
        if marker.exists():
            continue
        try:
            upload_drop(client, drop, config["prefix"], sleep=sleep)
        except ExportRefused as refusal:
            refused[label] = refusal.code
            continue
        state.mkdir(parents=True, exist_ok=True, mode=0o700)
        marker.write_text(label + "\n", encoding="ascii")
        done.append(label)
    return done, refused


# --- deployment ----------------------------------------------------------------------------------------------------


def systemd_units(
    *,
    python,
    checkout,
    prepare_config,
    upload_config,
    door_user,
    exporter_user,
    spool,
    state,
    inaccessible,
    pool_dirs,
    seconds=60,
):
    """The four unit files (name -> text): a no-network oneshot preparer as the door's user and an uploader as the
    exporter's user that can read only the spool (``inaccessible`` lists the receiver and ledger roots), each on a
    timer. The preparer's filesystem is read-only but for the spool and ``pool_dirs`` (each pool store's folder).
    """
    module = "carbon.challenge_validator.crowned_king_export"
    hidden = " ".join(str(path) for path in inaccessible)
    if isinstance(pool_dirs, (str, bytes)) or not pool_dirs:
        raise ValueError("crowned_king_units_pool_dirs")
    writable = " ".join([str(spool), *(str(path) for path in pool_dirs)])
    common = (
        "Type=oneshot\nNoNewPrivileges=yes\nPrivateTmp=yes\n"
        f"WorkingDirectory={checkout}\nEnvironment=PYTHONPATH={checkout}\n"
    )
    # the preparer is the door's own user with no network; a read-only reader of a WAL pool store still writes SQLite's
    # -shm beside it, so its read-only filesystem keeps exactly the spool and each pool store's folder writable
    prepare_unit = (
        "[Unit]\nDescription=Carbon crowned-king export: prepare (no network)\n\n[Service]\n"
        f"{common}ProtectSystem=strict\nProtectHome=read-only\nReadWritePaths={writable}\n"
        f"User={door_user}\nGroup={exporter_user}\nUMask=0027\nPrivateNetwork=yes\n"
        f"ExecStart={python} -m {module} prepare --config {prepare_config}\n"
    )
    upload_unit = (
        "[Unit]\nDescription=Carbon crowned-king export: upload\nAfter=network-online.target\n\n[Service]\n"
        f"{common}ProtectSystem=strict\nProtectHome=read-only\n"
        f"User={exporter_user}\nUMask=0077\nReadOnlyPaths={spool}\nReadWritePaths={state}\n"
        f"InaccessiblePaths={hidden}\nExecStart={python} -m {module} upload --config {upload_config}\n"
    )

    def timer(name):
        return (
            f"[Unit]\nDescription=Carbon crowned-king export: {name} timer\n\n[Timer]\n"
            f"OnBootSec={seconds}\nOnUnitActiveSec={seconds}\n\n[Install]\nWantedBy=timers.target\n"
        )

    return {
        "carbon-crowned-king-prepare.service": prepare_unit,
        "carbon-crowned-king-prepare.timer": timer("prepare"),
        "carbon-crowned-king-upload.service": upload_unit,
        "carbon-crowned-king-upload.timer": timer("upload"),
    }


#: The self-test's public material: the Motor 1.10 starter's recipe and graph (no door data).
SELFTEST_KIT = Path(__file__).resolve().parents[2] / "kits" / "motor-template-1.10"


def synthetic_drop(root, *, clock=time.time):
    """A drop built from the public Motor 1.10 starter only (its recipe and graph documents, a synthetic state), in
    ``root``; never a door's king."""
    from carbon.level4 import staging

    submission, raw_manifest, documents = staging.read_directory(
        SELFTEST_KIT / "submission"
    )
    recipe = _read_regular(SELFTEST_KIT / "recipe.json", MAX_SMALL_BYTES)
    state = b"carbon crowned-king exporter self-test state\n"
    files = {
        RECIPE: recipe,
        STATE: state,
        MANIFEST: raw_manifest,
        **{
            "submission/" + name.split(":", 1)[1] + ".json": raw
            for name, raw in documents.items()
        },
    }
    files[RECEIPT] = receipt_bytes(
        {
            "challenge_id": "electric-motor-magnetics",
            "version": "1.10",
            "submission_digest": submission,
            "state_sha256": _sha(state),
            "recipe_digest": "sha256:" + _sha(recipe),
            "crowned_utc": _utc(clock()),
            "public_board_total": 0.0,
        }
    )
    files[SUMS] = sums_text(files)
    folder = Path(root) / submission.split(":", 1)[1]
    for name, raw in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(raw)
    return folder


def selftest(config, *, client=None, sleep=time.sleep, get=anonymous_get):
    """The scratch check: the privacy probe, one synthetic drop uploaded under the config's TEST prefix, and one
    refusal (the same drop with an extra file). Refuses to run on a non-test prefix. Returns the outcome.
    """
    import shutil
    import tempfile

    if not config["prefix"].startswith("test/"):
        raise ExportRefused("selftest_needs_test_prefix")
    if client is None:
        client = R2Client(load_credential(config["env_file"]), config["bucket"])
    check_private(client, config["public_probe"], config["state"], get=get)
    work = Path(tempfile.mkdtemp(prefix="crowned-selftest-"))
    try:
        drop = synthetic_drop(work / "drop")
        uploaded = upload_drop(client, drop, config["prefix"], sleep=sleep)
        extra = work / "extra" / drop.name
        shutil.copytree(drop, extra)
        (extra / "case_errors.json").write_text("{}", encoding="ascii")
        try:
            verify_drop(extra)
        except ExportRefused as refusal:
            refused = refusal.code
        else:
            raise ExportRefused("selftest_extra_file_not_refused")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return {"uploaded": uploaded, "extra_file_refused": refused}


def main(argv=None):
    parser = argparse.ArgumentParser(prog="crowned_king_export")
    parser.add_argument("command", choices=("prepare", "upload", "verify", "selftest"))
    parser.add_argument("--config")
    parser.add_argument("--drop")
    args = parser.parse_args(argv)
    try:
        if args.command == "verify":
            verify_drop(args.drop)
            print(json.dumps({"verified": True}))
            return 0
        if args.command == "selftest":
            print(json.dumps(selftest(load_upload_config(args.config)), sort_keys=True))
            return 0
        if args.command == "prepare":
            prepared, refused = prepare(load_prepare_config(args.config))
            result = {"prepared": [str(p) for p in prepared], "refused": refused}
        else:
            done, refused = upload(load_upload_config(args.config))
            result = {"uploaded": done, "refused": refused}
    except ExportRefused as refusal:
        print(json.dumps({"refused": refusal.code}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 1 if result["refused"] else 0


if __name__ == "__main__":
    sys.exit(main())
