"""The post-crown exporter (owner CROWNED-KING-R2-EXPORTER): a new king of RB 2.1, AI Chip Cooling 1.1 or Motor 1.10
becomes one drop of exactly the allow-listed files, checked before any byte is uploaded, and uploaded without ever
overwriting an object.

Claims:
1. `prepare_one` builds the drop from the incumbent row, the king's recorded digests, the public board's king and the
   king's development folder only; the receipt has exactly the 7 keys, the total floored to 4 decimals;
2. no king, a crown before ``not_before_utc``, another version, a hotkey or digest mismatch: no drop;
3. `verify_drop` refuses an extra file, an extra or missing receipt key, a bad sum, a renamed document and a symlink;
4. `upload` writes every file under the prefix with a conditional PUT, SHA256SUMS last, marks the drop done, never
   overwrites an existing object (other bytes, or bytes it cannot read, refuse), and retries a transient failure;
5. the credential file must be owner-only and well formed, and a refusal never carries a value from it;
6. the preparer's unit has no network; the uploader's cannot see the receiver and ledger roots.

Synthetic stores, boards and a local fake S3 server only; the graph documents are the public Motor 1.10 starter's.
"""

from __future__ import annotations

import base64
import hashlib
import http.server
import json
import os
import sqlite3
import threading
from pathlib import Path
from typing import ClassVar

import pytest

from carbon.challenge_validator import crowned_king_export as cke
from carbon.level4 import staging

ROOT = Path(__file__).resolve().parents[2]
MOTOR = ("electric-motor-magnetics", "1.10")
TASK = "rtsk_" + "a" * 64
HOTKEY = "5" + "F" * 47
SINCE = 1796000000.0  # 2026-11-30T...Z, after NOT_BEFORE
NOT_BEFORE = "2026-11-01T00:00:00Z"
STATE = b"PK\x03\x04synthetic-state-bytes"


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _submission():
    _digest, raw_manifest, files = staging.read_directory(
        ROOT / "kits/motor-template-1.10/submission"
    )
    return raw_manifest, files


def _recipe(submission, key=MOTOR):
    document = {
        "challenge": {"id": key[0], "version": key[1]},
        "source": {"kind": "graph", "submission_digest": submission},
    }
    return json.dumps(document, sort_keys=True, separators=(",", ":")).encode()


def _door(tmp_path, *, key=MOTOR, since=SINCE, hotkey=HOTKEY, state=STATE):
    """A pool store (incumbent, models, submissions) and the king's development folder."""
    raw_manifest, files = _submission()
    submission = staging.check(raw_manifest, files)
    recipe = _recipe(submission, key)
    store = tmp_path / "pool.sqlite3"
    with sqlite3.connect(store) as db:
        db.executescript(
            "CREATE TABLE incumbent(id INTEGER PRIMARY KEY, model_id TEXT, reason TEXT, since REAL);"
            "CREATE TABLE models(model_id TEXT PRIMARY KEY, recipe_digest TEXT, seed INTEGER, state_digest TEXT,"
            " state BLOB, reconstruction TEXT);"
            "CREATE TABLE submissions(submission_id TEXT PRIMARY KEY, hotkey TEXT);"
            "CREATE TABLE scores(submission_id TEXT, record TEXT);"
        )
        db.execute("INSERT INTO incumbent VALUES(1, ?, 'crowned', ?)", (TASK, since))
        db.execute(
            "INSERT INTO models VALUES(?, ?, 0, ?, ?, '{}')",
            (TASK, "sha256:" + _sha(recipe), "sha256:" + _sha(STATE), STATE),
        )
        db.execute("INSERT INTO submissions VALUES(?, ?)", (TASK, hotkey))
        # a private row the exporter must never read
        db.execute("INSERT INTO scores VALUES(?, 'PRIVATE-RECORD')", (TASK,))
    os.chmod(store, 0o600)
    task = tmp_path / "artifacts" / TASK
    task.mkdir(parents=True)
    (task / "recipe.json").write_bytes(recipe)
    (task / "state.npz").write_bytes(state)
    envelope = staging.envelope(raw_manifest, files)
    (task / "source-envelope.json").write_text(json.dumps(envelope))
    # a private sibling the exporter must never open
    private = tmp_path / "artifacts" / f"{TASK}.evaluation"
    private.mkdir()
    (private / "grade.json").write_text("PRIVATE")
    return {
        "id": key[0],
        "version": key[1],
        "pool_store": str(store),
        "artifacts": str(tmp_path / "artifacts"),
        "board": str(tmp_path / "board.json"),
        "feed_key": "unused",
    }, submission


@pytest.fixture
def board(monkeypatch):
    shown = {"hotkey": HOTKEY, "total": 0.123456789, "crowned_utc": cke._utc(SINCE)}

    def public_king(path, challenge_id, version, feed_key):
        return shown["hotkey"], shown["total"], shown["crowned_utc"]

    monkeypatch.setattr(cke, "public_king", public_king)
    return shown


def _not_before():
    import datetime

    moment = datetime.datetime.strptime(NOT_BEFORE, "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=datetime.UTC
    )
    return moment.timestamp()


def _drop(tmp_path):
    item, submission = _door(tmp_path)
    return cke.prepare_one(item, tmp_path / "spool", _not_before()), submission


# --- 1, 2: prepare ---------------------------------------------------------------------------------------------------


def test_a_new_king_becomes_one_drop_of_exactly_the_allow_listed_files(tmp_path, board):
    drop, submission = _drop(tmp_path)
    assert drop == tmp_path / "spool" / MOTOR[0] / MOTOR[1] / submission[7:]
    files = cke.verify_drop(drop, challenge_id=MOTOR[0], version=MOTOR[1])
    documents = {name for name in files if name.startswith("submission/")}
    assert set(files) - documents == {
        "recipe.json",
        "state.npz",
        "public_receipt.json",
        "SHA256SUMS",
    }
    assert "submission/manifest.json" in documents and len(documents) == 3
    receipt = json.loads(files["public_receipt.json"])
    assert list(receipt) == sorted(cke.RECEIPT_KEYS)
    assert receipt == {
        "challenge_id": MOTOR[0],
        "version": MOTOR[1],
        "submission_digest": submission,
        "state_sha256": _sha(STATE),
        "recipe_digest": "sha256:" + _sha(files["recipe.json"]),
        "crowned_utc": cke._utc(SINCE),
        "public_board_total": 0.1234,  # the board's shown total floored to 4 decimals
    }
    assert files["state.npz"] == STATE
    # nothing private reached the drop
    text = b"".join(files.values())
    assert b"PRIVATE" not in text
    # the same king again leaves the drop as it is
    assert cke.prepare_one(_door_again(tmp_path), tmp_path / "spool", _not_before())
    assert cke.verify_drop(drop) == files


def _door_again(tmp_path):
    return {
        "id": MOTOR[0],
        "version": MOTOR[1],
        "pool_store": str(tmp_path / "pool.sqlite3"),
        "artifacts": str(tmp_path / "artifacts"),
        "board": str(tmp_path / "board.json"),
        "feed_key": "unused",
    }


def test_no_drop_without_a_king_or_for_a_crown_before_the_start(tmp_path, board):
    item, _ = _door(tmp_path, since=1700000000.0)  # 2023: before not_before_utc
    assert cke.prepare_one(item, tmp_path / "spool", _not_before()) is None
    with sqlite3.connect(item["pool_store"]) as db:
        db.execute("DELETE FROM incumbent")
    assert cke.prepare_one(item, tmp_path / "spool", _not_before()) is None
    assert not (tmp_path / "spool").exists()


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ("hotkey", "king_mismatch"),
        ("state", "state_digest_mismatch"),
        ("crowned", "crowned_utc_mismatch"),
        ("version", "version_not_exported"),
    ],
)
def test_a_mismatch_prepares_nothing(tmp_path, board, change, code):
    item, _ = _door(tmp_path)
    if change == "hotkey":
        board["hotkey"] = "5" + "G" * 47
    elif change == "state":
        (Path(item["artifacts"]) / TASK / "state.npz").write_bytes(b"other")
    elif change == "crowned":
        board["crowned_utc"] = "2020-01-01T00:00:00Z"
    else:
        item = {**item, "version": "1.9"}
    with pytest.raises(cke.ExportRefused) as refused:
        cke.prepare_one(item, tmp_path / "spool", _not_before())
    assert refused.value.code == code
    assert not list((tmp_path / "spool").glob("*/*/*"))


def test_the_store_is_read_only_and_never_a_world_readable_file(tmp_path, board):
    item, _ = _door(tmp_path)
    os.chmod(item["pool_store"], 0o644)
    with pytest.raises(cke.ExportRefused) as refused:
        cke.prepare_one(item, tmp_path / "spool", _not_before())
    assert refused.value.code == "pool_store_not_owner_only"


# --- 3: the allow-list check -----------------------------------------------------------------------------------------


def _rewrite_sums(drop):
    files = {
        path.relative_to(drop).as_posix(): path.read_bytes()
        for path in drop.rglob("*")
        if path.is_file() and path.name != "SHA256SUMS"
    }
    (drop / "SHA256SUMS").write_bytes(cke.sums_text(files))


def _receipt(drop, values):
    (drop / "public_receipt.json").write_bytes(
        (json.dumps(values, sort_keys=True, separators=(",", ":")) + "\n").encode()
    )
    _rewrite_sums(drop)


@pytest.mark.parametrize(
    "case",
    [
        "extra_file",
        "extra_key",
        "missing_key",
        "bad_sum",
        "renamed_document",
        "symlink",
        "raw_total",
    ],
)
def test_a_drop_that_does_not_hold_up_refuses(tmp_path, board, case):
    drop, _ = _drop(tmp_path)
    receipt = json.loads((drop / "public_receipt.json").read_bytes())
    expected = {
        "extra_file": "drop_files",
        "extra_key": "receipt_keys",
        "missing_key": "receipt_keys",
        "bad_sum": "drop_sums",
        "renamed_document": "drop_document_digest",
        "symlink": "drop_unexpected_entry",
        "raw_total": "receipt_total",
    }[case]
    if case == "extra_file":
        (drop / "case_errors.json").write_text("{}")
        _rewrite_sums(drop)
    elif case == "extra_key":
        _receipt(drop, {**receipt, "confirmation_total": 0.1})
    elif case == "missing_key":
        _receipt(drop, {k: v for k, v in receipt.items() if k != "crowned_utc"})
    elif case == "bad_sum":
        # a changed file trips its own receipt digest first; a stale SUMS line is the sums check
        sums = drop / "SHA256SUMS"
        stale = sums.read_bytes().replace(b"  recipe.json", b"  recipe.json.old")
        sums.write_bytes(stale)
    elif case == "renamed_document":
        document = next(drop.glob("submission/[0-9a-f]*.json"))
        document.rename(drop / "submission" / ("0" * 64 + ".json"))
        _rewrite_sums(drop)
    elif case == "symlink":
        if not hasattr(os, "symlink"):
            pytest.skip("no symlinks here")
        os.symlink(drop / "recipe.json", drop / "submission" / "link.json")
    else:
        _receipt(drop, {**receipt, "public_board_total": 0.123456789})
    with pytest.raises(cke.ExportRefused) as refused:
        cke.verify_drop(drop)
    assert refused.value.code == expected


def test_the_receipt_builder_takes_exactly_the_seven_keys():
    values = dict.fromkeys(cke.RECEIPT_KEYS, "x")
    assert json.loads(cke.receipt_bytes(values)) == values
    missing = {k: values[k] for k in list(values)[1:]}
    for bad in ({**values, "floor_members": {}}, missing):
        with pytest.raises(cke.ExportRefused) as refused:
            cke.receipt_bytes(bad)
        assert refused.value.code == "receipt_keys"


def test_the_board_total_floors_and_never_rounds_up():
    assert cke.floor_total(0.99999) == 0.9999
    assert cke.floor_total(0.1) == 0.1
    assert cke.floor_total(0) == 0.0
    for bad in (float("nan"), -0.01, 1.5, True, "0.1"):
        with pytest.raises(cke.ExportRefused):
            cke.floor_total(bad)


# --- 4: upload -------------------------------------------------------------------------------------------------------


class _FakeS3(http.server.BaseHTTPRequestHandler):
    objects: ClassVar[dict] = {}
    order: ClassVar[list] = []
    head_status = None
    fail_next: ClassVar[list] = []

    def log_message(self, *args):
        pass

    def _key(self):
        return self.path

    def do_PUT(self):
        body = self.rfile.read(int(self.headers["content-length"]))
        assert self.headers["authorization"].startswith("AWS4-HMAC-SHA256 Credential=")
        assert self.headers["x-amz-content-sha256"] == hashlib.sha256(body).hexdigest()
        md5 = base64.b64encode(hashlib.md5(body).digest()).decode()
        assert self.headers["content-md5"] == md5
        if self.fail_next:
            self.send_response(self.fail_next.pop(0))
            self.end_headers()
            return
        if self.headers.get("if-none-match") == "*" and self._key() in self.objects:
            self.send_response(412)
            self.end_headers()
            return
        type(self).objects[self._key()] = body
        type(self).order.append(self._key())
        self.send_response(200)
        self.end_headers()

    public = False

    def do_GET(self):
        # an unsigned read: refused unless the bucket was made public
        signed = "authorization" in self.headers
        body = self.objects.get(self._key())
        status = 200 if (body is not None and (signed or self.public)) else 403
        self.send_response(status)
        self.end_headers()

    def do_HEAD(self):
        if self.head_status is not None:
            self.send_response(self.head_status)
            self.end_headers()
            return
        body = self.objects.get(self._key())
        if body is None:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("ETag", '"' + hashlib.md5(body).hexdigest() + '"')
        self.end_headers()


@pytest.fixture
def s3():
    _FakeS3.objects, _FakeS3.order, _FakeS3.head_status, _FakeS3.fail_next = (
        {},
        [],
        None,
        [],
    )
    _FakeS3.public = False
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _FakeS3)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    credential = {
        "access_key": "TESTKEY",
        "secret": "TESTSECRET",
        "scheme": "http",
        "host": f"127.0.0.1:{server.server_address[1]}",
    }
    yield cke.R2Client(credential, "carbon-crowned-kings"), _FakeS3
    server.shutdown()


def _upload_config(tmp_path, prefix="test/scratch/"):
    return {
        "spool": str(tmp_path / "spool"),
        "state": str(tmp_path / "state"),
        "env_file": "unused",
        "bucket": "carbon-crowned-kings",
        "prefix": prefix,
        "public_probe": [],
    }


def test_upload_writes_every_file_under_the_prefix_sums_last_and_only_once(
    tmp_path, board, s3
):
    client, server = s3
    drop, submission = _drop(tmp_path)
    config = _upload_config(tmp_path)
    done, refused = cke.upload(config, client=client, sleep=lambda s: None)
    assert refused == {} and len(done) == 1
    base = f"/carbon-crowned-kings/test/scratch/{MOTOR[0]}/{MOTOR[1]}/{submission[7:]}/"
    files = cke.verify_drop(drop)
    kings = {key[len(base) :] for key in server.objects if key.startswith(base)}
    assert kings == set(files)
    # besides the drop, only the one privacy probe under the test prefix
    probe = "/carbon-crowned-kings/" + cke.PROBE_PREFIX
    assert [key for key in server.objects if not key.startswith(base)] == [
        key for key in server.objects if key.startswith(probe)
    ]
    assert server.order[-1] == base + "SHA256SUMS"
    for name, raw in files.items():
        assert server.objects[base + name] == raw
    # marked done: the next pass uploads nothing
    server.order.clear()
    assert cke.upload(config, client=client, sleep=lambda s: None) == ([], {})
    assert server.order == []
    # without the marker, every object is already there with these bytes: nothing is overwritten
    for marker in (tmp_path / "state").iterdir():
        marker.unlink()
    assert cke.upload_drop(client, drop, "test/scratch/", sleep=lambda s: None) == {
        name: "same" for name in files
    }
    assert server.order == []


def test_a_recrown_of_the_same_submission_is_exported_as_its_own_drop(
    tmp_path, board, s3
):
    """A regrade on a new pack re-crowns the SAME submission with a new crowned_utc and total: it must reach the
    bucket as ``<hex>.<crowned stamp>/``, the first crown's drop and objects untouched (never a silent reuse).
    """
    client, server = s3
    first, submission = _drop(tmp_path)
    config = _upload_config(tmp_path)
    assert cke.upload(config, client=client, sleep=lambda s: None)[1] == {}
    before = dict(server.objects)
    old = cke.verify_drop(first)
    later = SINCE + 3600
    with sqlite3.connect(tmp_path / "pool.sqlite3") as db:
        db.execute("UPDATE incumbent SET since=?", (later,))
    board["total"], board["crowned_utc"] = 0.6431, cke._utc(later)
    again = cke.prepare_one(_door_again(tmp_path), tmp_path / "spool", _not_before())
    stamp = cke.crown_stamp(cke._utc(later))
    assert again == first.parent / f"{submission[7:]}.{stamp}"
    receipt = json.loads(cke.verify_drop(again)["public_receipt.json"])
    assert receipt["crowned_utc"] == cke._utc(later)
    assert receipt["public_board_total"] == 0.6431
    assert cke.verify_drop(first) == old  # the first crown's drop is untouched
    # the same re-crown again: the same drop
    assert (
        cke.prepare_one(_door_again(tmp_path), tmp_path / "spool", _not_before())
        == again
    )
    done, refused = cke.upload(config, client=client, sleep=lambda s: None)
    assert refused == {} and done == [f"{MOTOR[0]}/{MOTOR[1]}/{again.name}"]
    base = f"/carbon-crowned-kings/test/scratch/{MOTOR[0]}/{MOTOR[1]}/{again.name}/"
    assert server.objects[base + "public_receipt.json"] == cke.receipt_bytes(receipt)
    assert all(server.objects[key] == raw for key, raw in before.items())
    # a re-crown folder whose stamp is not its receipt's crowned_utc refuses
    wrong = again.parent / f"{submission[7:]}.20990101T000000Z"
    again.rename(wrong)
    with pytest.raises(cke.ExportRefused) as refusal:
        cke.verify_drop(wrong)
    assert refusal.value.code == "drop_folder_name"


def test_an_existing_object_with_other_bytes_or_unreadable_refuses(tmp_path, board, s3):
    client, server = s3
    drop, submission = _drop(tmp_path)
    base = f"/carbon-crowned-kings/{MOTOR[0]}/{MOTOR[1]}/{submission[7:]}/"
    server.objects[base + "recipe.json"] = b"someone else's bytes"
    with pytest.raises(cke.ExportRefused) as refused:
        cke.upload_drop(client, drop, "", sleep=lambda s: None)
    assert refused.value.code == "bucket_object_differs"
    assert server.objects[base + "recipe.json"] == b"someone else's bytes"
    server.head_status = 403  # a write-only key cannot read what is there
    with pytest.raises(cke.ExportRefused) as refused:
        cke.upload_drop(client, drop, "", sleep=lambda s: None)
    assert refused.value.code == "bucket_object_present_unverified"


def test_a_transient_failure_is_retried_and_a_lasting_one_is_reported(
    tmp_path, board, s3
):
    client, server = s3
    drop, _ = _drop(tmp_path)
    slept = []
    server.fail_next = [503, 500]
    outcome = cke.upload_drop(client, drop, "", sleep=slept.append)
    assert set(outcome.values()) == {"written"} and slept == [2.0, 4.0]
    server.objects.clear()
    server.fail_next = [403]
    with pytest.raises(cke.ExportRefused) as refused:
        cke.upload_drop(client, drop, "", sleep=slept.append)
    assert refused.value.code == "upload_failed_http_403"
    config = _upload_config(tmp_path, "")
    done, failed = cke.upload(config, client=client, sleep=lambda s: None)
    assert done and failed == {}  # the next pass succeeds


def test_a_bucket_readable_without_a_signature_uploads_nothing(tmp_path, board, s3):
    client, server = s3
    _drop(tmp_path)
    server.public = True
    config = _upload_config(tmp_path)
    assert cke.upload(config, client=client, sleep=lambda s: None) == (
        [],
        {"privacy": "bucket_publicly_readable"},
    )
    # only the probe was written, under the test prefix; no king file left the host
    probe = "/carbon-crowned-kings/" + cke.PROBE_PREFIX
    assert server.objects and all(key.startswith(probe) for key in server.objects)
    assert not (tmp_path / "state" / cke.PRIVACY_MARKER).exists()
    # a listed public URL base that answers refuses too
    server.public = False
    seen = []

    def get(url):
        seen.append(url)
        return 200 if url.startswith("https://pub-") else 403

    config = {**config, "public_probe": ["https://pub-example.r2.dev"]}
    assert cke.upload(config, client=client, sleep=lambda s: None, get=get) == (
        [],
        {"privacy": "bucket_publicly_readable"},
    )
    assert seen[-1].startswith("https://pub-example.r2.dev/" + cke.PROBE_PREFIX)
    # private everywhere: the marker is written and the next pass does not probe again
    done, refused = cke.upload(
        {**config, "public_probe": []}, client=client, sleep=lambda s: None
    )
    assert refused == {} and len(done) == 1
    assert (tmp_path / "state" / cke.PRIVACY_MARKER).exists()
    before = len(server.objects)
    cke.upload(config, client=client, sleep=lambda s: None, get=get)
    assert len(server.objects) == before


def test_the_selftest_uploads_one_public_synthetic_drop_to_a_test_prefix_only(
    tmp_path, s3
):
    client, server = s3
    config = _upload_config(tmp_path)
    outcome = cke.selftest(config, client=client, sleep=lambda s: None)
    assert outcome["extra_file_refused"] == "drop_files"
    assert set(outcome["uploaded"].values()) == {"written"}
    king = "/carbon-crowned-kings/test/scratch/electric-motor-magnetics/1.10/"
    assert any(key.startswith(king) for key in server.objects)
    probe = "/carbon-crowned-kings/" + cke.PROBE_PREFIX
    assert all(key.startswith((king, probe)) for key in server.objects)
    with pytest.raises(cke.ExportRefused) as refused:
        cke.selftest({**config, "prefix": ""}, client=client)
    assert refused.value.code == "selftest_needs_test_prefix"


# --- 5: credential and configs ----------------------------------------------------------------------------------------


@pytest.mark.skipif(not hasattr(os, "geteuid"), reason="POSIX file modes")
def test_the_credential_file_is_owner_only_and_its_values_never_appear_in_a_refusal(
    tmp_path,
):
    path = tmp_path / "r2.env"
    secret = "SECRET-VALUE-NEVER-LOGGED"
    path.write_text(
        f"R2_ACCOUNT_ID={'0' * 32}\nR2_ACCESS_KEY_ID=AKID\nR2_SECRET_ACCESS_KEY={secret}\n"
    )
    os.chmod(path, 0o644)
    with pytest.raises(cke.ExportRefused) as refused:
        cke.load_credential(path)
    assert refused.value.code == "credential_not_owner_only"
    os.chmod(path, 0o600)
    credential = cke.load_credential(path)
    assert credential["host"] == "0" * 32 + ".r2.cloudflarestorage.com"
    assert credential["scheme"] == "https"
    path.write_text(path.read_text() + "R2_ENDPOINT=http://example.com\n")
    with pytest.raises(cke.ExportRefused) as refused:
        cke.load_credential(path)
    assert refused.value.code == "credential_endpoint" and secret not in str(
        refused.value
    )
    path.write_text(f"R2_SECRET_ACCESS_KEY={secret}\nEXTRA=1\n")
    with pytest.raises(cke.ExportRefused) as refused:
        cke.load_credential(path)
    assert secret not in str(refused.value)


def test_the_upload_prefix_is_the_root_or_a_test_prefix_and_versions_are_fixed():
    for good in ("", "test/scratch/"):
        assert cke._PREFIX.fullmatch(good)
    for bad in ("kings/", "test/", "../", "test/a/b/"):
        assert not cke._PREFIX.fullmatch(bad)
    assert cke.EXPORT_VERSIONS == {
        ("f08-ribbed-bracket", "2.1"),
        ("ai-chip-cooling", "1.1"),
        ("electric-motor-magnetics", "1.10"),
    }


# --- 6: deployment and reads -----------------------------------------------------------------------------------------


def test_the_preparer_has_no_network_and_the_uploader_cannot_see_the_door():
    units = cke.systemd_units(
        python="/opt/carbon/bin/python",
        checkout="/opt/carbon/checkout",
        prepare_config="/etc/carbon/crowned_king_prepare.json",
        upload_config="/etc/carbon/crowned_king_upload.json",
        door_user="carbon",
        exporter_user="carbon-exporter",
        spool="/var/lib/carbon-export/spool",
        state="/var/lib/carbon-export/state",
        inaccessible=["/srv/carbon/receiver", "/srv/carbon/ledger"],
        pool_dirs=["/srv/carbon/doors/rb21", "/srv/carbon/doors/cool11"],
    )
    prepare = units["carbon-crowned-king-prepare.service"]
    upload = units["carbon-crowned-king-upload.service"]
    assert "PrivateNetwork=yes" in prepare and "User=carbon\n" in prepare
    # read-only but for the spool and each pool store's folder (SQLite's -shm beside a WAL store)
    assert "ProtectSystem=strict\nProtectHome=read-only\n" in prepare
    assert (
        "ReadWritePaths=/var/lib/carbon-export/spool /srv/carbon/doors/rb21 /srv/carbon/doors/cool11\n"
        in prepare
    )
    for empty in ([], "/srv/carbon/doors/rb21"):
        with pytest.raises(ValueError, match="crowned_king_units_pool_dirs"):
            cke.systemd_units(
                python="/p",
                checkout="/c",
                prepare_config="/a",
                upload_config="/b",
                door_user="carbon",
                exporter_user="carbon-exporter",
                spool="/s",
                state="/t",
                inaccessible=[],
                pool_dirs=empty,
            )
    assert "User=carbon-exporter" in upload and "PrivateNetwork" not in upload
    assert "InaccessiblePaths=/srv/carbon/receiver /srv/carbon/ledger" in upload
    assert "ReadOnlyPaths=/var/lib/carbon-export/spool" in upload


def test_the_exporter_opens_only_its_named_files_and_tables():
    source = Path(cke.__file__).read_text(encoding="utf-8")
    assert cke.SOURCE_FILES == ("recipe.json", "state.npz", "source-envelope.json")
    private = (
        "accuracy-record",
        "case-errors",
        "grade-breakdown",
        "evaluation-binding",
    )
    assert not [name for name in private if name in source]
    assert cke.READS == (
        "SELECT model_id, since FROM incumbent WHERE id=1",
        "SELECT recipe_digest, state_digest FROM models WHERE model_id=?",
        "SELECT hotkey FROM submissions WHERE submission_id=?",
    )
    # no other query in the module
    assert source.count('"SELECT ') == len(cke.READS)
    assert "db.execute(READS[" in source and source.count("db.execute(") == 3
