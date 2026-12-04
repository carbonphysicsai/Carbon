"""Custody and codec checks for public, Challenge-unbound model artifacts.

This module validates bytes and closed declarations only. It never imports a
declared constructor, loads a model, or asserts that an external receiver ran.
"""

from __future__ import annotations

import argparse
import ast
import base64
import binascii
import contextlib
import hashlib
import io
import json
import math
import re
import struct
import sys
import threading
import zipfile
from pathlib import Path

from carbon.development_session.graph_state_contract import (
    GRAPH_ENSEMBLE_STATE_SCHEMA,
    GRAPH_ENSEMBLE_TRUST_STATE_SCHEMA,
    GRAPH_SOURCE_STATE_SCHEMA,
    GRAPH_SOURCE_STATE_SCHEMAS,
)

SCHEMA = "carbon.scorelab.public-unbound-native-custody.v1"
SCHEMA_V2 = "carbon.scorelab.public-unbound-native-custody.v2"
FIXTURE_SCHEMA = "carbon.development.library-public-fixture.v1"
FIXTURE_SCHEMA_V2 = "carbon.development.library-public-fixture.v2"
MODE = "PUBLIC_SYNTHETIC_UNBOUND"
LEGACY_BINDING = "UNBOUND_SYNTHETIC_DEVELOPMENT"
CODEC = "numpy.npz.numeric.v1"
MAX_STATE_BYTES = 512 * 1024 * 1024
MAX_FIXTURE_BYTES = 128 * 1024 * 1024
MAX_MEMBER_COUNT = 128
MAX_CENTRAL_DIRECTORY_BYTES = 65536
MIN_NPY_MEMBER_NAME_BYTES = 5
MAX_V2_STATE_MEMBER_COUNT = MAX_CENTRAL_DIRECTORY_BYTES // (
    46 + MIN_NPY_MEMBER_NAME_BYTES
)
MAX_ZIP_MEMBER_NAME_BYTES = 128
MAX_MANIFEST_BYTES = 1024 * 1024
MAX_AUXILIARY_ARTIFACTS = 16
MAX_AUXILIARY_JSON_BYTES = 4 * 1024 * 1024
MAX_AUXILIARY_TOTAL_BYTES = 8 * 1024 * 1024
_SHA = re.compile(r"^sha256:[0-9a-f]{64}$")
_FILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\.npz$")
_JSON_FILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\.json$")
_ARRAY = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]{0,127}$")
_AUX_ROLE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_PROOF_AUX_ROLE = {
    "PRODUCER_DECLARATION": "producer_declaration",
    "BUILD_RECEIPT_BYTES": "build_receipt",
    "HOST_INSPECTION_RECEIPT_BYTES": "host_inspection_receipt",
}
_DTYPE_BYTES = {
    "bool": 1,
    "float16": 2,
    "float32": 4,
    "float64": 8,
    "int8": 1,
    "int16": 2,
    "int32": 4,
    "int64": 8,
    "uint8": 1,
    "uint16": 2,
    "uint32": 4,
    "uint64": 8,
    "complex64": 8,
    "complex128": 16,
}
_NPY_DTYPE = re.compile(r"^(?P<endian>[<>=|])(?P<kind>[biufc])(?P<size>16|8|4|2|1)$")


class CustodyRefused(ValueError):
    """The public artifact set is malformed or does not match its declaration."""


def _sha(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _exact_keys(value, keys, label):
    if type(value) is not dict or set(value) != set(keys):
        raise CustodyRefused(f"{label}_fields")


def _digest(value, label):
    if type(value) is not str or not _SHA.fullmatch(value):
        raise CustodyRefused(f"{label}_digest")


def _safe_file(root: Path, name: str, *, json_file: bool = False) -> Path:
    allowed = _JSON_FILE if json_file else _FILE
    if type(name) is not str or not allowed.fullmatch(name):
        raise CustodyRefused("artifact_filename")
    path = root / name
    if path.is_symlink() or not path.is_file() or path.resolve() != path.absolute():
        raise CustodyRefused("artifact_file_not_regular")
    return path


def _artifact_root(value) -> Path:
    root = Path(value)
    if root.is_symlink() or not root.is_dir():
        raise CustodyRefused("artifact_root")
    try:
        return root.resolve(strict=True)
    except OSError as exc:
        raise CustodyRefused("artifact_root") from exc


def _read_bounded(path: Path, limit: int, label: str) -> bytes:
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise CustodyRefused(f"{label}_stat") from exc
    if size <= 0 or size > limit:
        raise CustodyRefused(f"{label}_size")
    try:
        with path.open("rb") as stream:
            data = stream.read(limit + 1)
    except OSError as exc:
        raise CustodyRefused(f"{label}_read") from exc
    if len(data) > limit:
        raise CustodyRefused(f"{label}_size")
    if len(data) != size:
        raise CustodyRefused(f"{label}_size_changed")
    try:
        if path.stat().st_size != len(data):
            raise CustodyRefused(f"{label}_size_changed")
    except OSError as exc:
        raise CustodyRefused(f"{label}_stat") from exc
    return data


def _npy_header(stream):
    if stream.read(6) != b"\x93NUMPY":
        raise CustodyRefused("npz_npy_magic")
    version = stream.read(2)
    if version == b"\x01\x00":
        length = struct.unpack("<H", stream.read(2))[0]
    elif version == b"\x02\x00":
        length = struct.unpack("<I", stream.read(4))[0]
    else:
        raise CustodyRefused("npz_npy_version")
    if not 1 <= length <= 65536:
        raise CustodyRefused("npz_npy_header_size")
    raw_header = stream.read(length)
    if len(raw_header) != length:
        raise CustodyRefused("npz_npy_header_truncated")
    try:
        header = ast.literal_eval(raw_header.decode("ascii").strip())
    except (SyntaxError, ValueError, UnicodeDecodeError) as exc:
        raise CustodyRefused("npz_npy_header") from exc
    if (
        type(header) is not dict
        or set(header) != {"descr", "fortran_order", "shape"}
        or header["fortran_order"] is not False
        or type(header["shape"]) is not tuple
        or len(header["shape"]) > 6
        or any(type(dim) is not int or dim < 1 for dim in header["shape"])
        or type(header["descr"]) is not str
    ):
        raise CustodyRefused("npz_npy_header_fields")
    match = _NPY_DTYPE.fullmatch(header["descr"])
    if match is None:
        raise CustodyRefused("npz_numeric_dtype")
    endian = match["endian"]
    kind = match["kind"]
    size = int(match["size"])
    names = {
        ("b", 1): "bool",
        ("i", 1): "int8",
        ("u", 1): "uint8",
        ("i", 2): "int16",
        ("u", 2): "uint16",
        ("i", 4): "int32",
        ("u", 4): "uint32",
        ("i", 8): "int64",
        ("u", 8): "uint64",
        ("f", 2): "float16",
        ("f", 4): "float32",
        ("f", 8): "float64",
        ("c", 8): "complex64",
        ("c", 16): "complex128",
    }
    dtype = names.get((kind, size))
    if dtype is None or (size == 1 and endian not in "|=<>"):
        raise CustodyRefused("npz_numeric_dtype")
    if size > 1 and endian not in {"=", "<" if sys.byteorder == "little" else ">"}:
        raise CustodyRefused("npz_nonnative_dtype")
    return header["shape"], dtype, size


def _preflight_zip_directory(
    data: bytes,
    *,
    max_bytes: int,
    max_member_count: int = MAX_MEMBER_COUNT,
    allow_graph_header: bool = False,
    max_directory_bytes: int = MAX_CENTRAL_DIRECTORY_BYTES,
) -> None:
    """Bound and validate central-directory records before ZipFile parses them."""
    if not 22 <= len(data) <= max_bytes:
        raise CustodyRefused("npz_archive_size")
    search_start = max(0, len(data) - (22 + 65535))
    eocd_offset = data.rfind(b"PK\x05\x06", search_start)
    if eocd_offset < 0 or eocd_offset + 22 > len(data):
        raise CustodyRefused("npz_eocd")
    (
        _signature,
        disk_number,
        directory_disk,
        entries_on_disk,
        entry_count,
        directory_size,
        directory_offset,
        comment_size,
    ) = struct.unpack_from("<4s4H2LH", data, eocd_offset)
    if (
        eocd_offset + 22 + comment_size != len(data)
        or disk_number != 0
        or directory_disk != 0
        or entries_on_disk != entry_count
        or entry_count in {0, 0xFFFF}
        or entry_count > max_member_count
        or directory_size in {0xFFFFFFFF}
        or directory_offset in {0xFFFFFFFF}
        or directory_size > max_directory_bytes
        or directory_offset + directory_size != eocd_offset
    ):
        raise CustodyRefused("npz_directory_bounds")
    if eocd_offset >= 20 and data[eocd_offset - 20 : eocd_offset - 16] == b"PK\x06\x07":
        # ZipFile treats this adjacent locator as authoritative and can replace
        # the ordinary EOCD bounds above with ZIP64 directory metadata.
        raise CustodyRefused("npz_zip64_locator")

    cursor = directory_offset
    end = directory_offset + directory_size
    names = set()
    expanded_size = 0
    for _ in range(entry_count):
        if cursor + 46 > end:
            raise CustodyRefused("npz_directory_record_truncated")
        (
            signature,
            _version_made,
            _version_needed,
            flags,
            compression,
            _mod_time,
            _mod_date,
            _crc32,
            compressed_size,
            uncompressed_size,
            name_size,
            extra_size,
            member_comment_size,
            disk_start,
            _internal_attributes,
            external_attributes,
            local_header_offset,
        ) = struct.unpack_from("<4s6H3L5H2L", data, cursor)
        record_size = 46 + name_size + extra_size + member_comment_size
        name_start = cursor + 46
        name_end = name_start + name_size
        extra_end = name_end + extra_size
        record_end = cursor + record_size
        if (
            signature != b"PK\x01\x02"
            or record_end > end
            or not 1 <= name_size <= MAX_ZIP_MEMBER_NAME_BYTES
            or extra_size > 4096
            or member_comment_size > 1024
            or flags & (1 | 0x40)
            or compression not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}
            or disk_start != 0
            or compressed_size == 0xFFFFFFFF
            or uncompressed_size == 0xFFFFFFFF
            or local_header_offset == 0xFFFFFFFF
            or local_header_offset >= directory_offset
            or compressed_size > max_bytes
            or uncompressed_size > max_bytes
            or ((external_attributes >> 16) & 0o170000) not in {0, 0o100000}
        ):
            raise CustodyRefused("npz_directory_member")
        try:
            name = data[name_start:name_end].decode("ascii")
        except UnicodeDecodeError as exc:
            raise CustodyRefused("npz_directory_member_name") from exc
        if name in names or not (
            re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}\.npy", name)
            or (allow_graph_header and name == "__header__.npy")
        ):
            raise CustodyRefused("npz_directory_member_name")
        # Reject malformed and ZIP64 extra fields before handing the bytes to ZipFile.
        extra_cursor = name_end
        while extra_cursor < extra_end:
            if extra_cursor + 4 > extra_end:
                raise CustodyRefused("npz_directory_extra")
            extra_id, extra_length = struct.unpack_from("<HH", data, extra_cursor)
            extra_cursor += 4
            if extra_cursor + extra_length > extra_end or extra_id == 0x0001:
                raise CustodyRefused("npz_directory_extra")
            extra_cursor += extra_length
        names.add(name)
        expanded_size += uncompressed_size
        if expanded_size > max_bytes:
            raise CustodyRefused("npz_member_set_or_size")
        cursor = record_end
    if cursor != end:
        raise CustodyRefused("npz_directory_trailing_bytes")


def _array_map(value, *, label: str, max_arrays: int, max_bytes: int):
    if type(value) is not dict or not 1 <= len(value) <= max_arrays:
        raise CustodyRefused(f"{label}_arrays")
    total = 0
    checked = {}
    for name, field in value.items():
        if (
            type(name) is not str
            or not _ARRAY.fullmatch(name)
            or type(field) is not dict
            or set(field) != {"dtype", "shape"}
            or type(field["dtype"]) is not str
            or field["dtype"] not in _DTYPE_BYTES
            or type(field["shape"]) is not list
            or len(field["shape"]) > 6
            or any(
                type(dim) is not int or not 1 <= dim <= 1_000_000
                for dim in field["shape"]
            )
        ):
            raise CustodyRefused(f"{label}_array_descriptor")
        count = 1
        for dimension in field["shape"]:
            count *= dimension
            if count > max_bytes:
                raise CustodyRefused(f"{label}_array_size")
        total += count * _DTYPE_BYTES[field["dtype"]]
        if total > max_bytes:
            raise CustodyRefused(f"{label}_total_size")
        checked[name] = {"dtype": field["dtype"], "shape": list(field["shape"])}
    return checked


def validate_numeric_npz(
    path_or_bytes,
    arrays: dict,
    *,
    max_bytes: int,
    max_member_count: int = MAX_MEMBER_COUNT,
) -> dict:
    """Validate exact descriptors and return raw member digests without unpickling."""
    observed = inspect_numeric_npz(
        path_or_bytes, max_bytes=max_bytes, max_member_count=max_member_count
    )
    if set(observed) != set(arrays):
        raise CustodyRefused("npz_member_set_or_size")
    for name, expected in arrays.items():
        if (
            observed[name]["dtype"] != expected["dtype"]
            or observed[name]["shape"] != expected["shape"]
        ):
            raise CustodyRefused("npz_numeric_descriptor_mismatch")
    return {name: value["raw_sha256"] for name, value in observed.items()}


def inspect_numeric_npz(
    path_or_bytes,
    *,
    max_bytes: int,
    max_member_count: int = MAX_MEMBER_COUNT,
    allow_graph_header: bool = False,
    max_directory_bytes: int = MAX_CENTRAL_DIRECTORY_BYTES,
) -> dict:
    """Discover only bounded numeric descriptors; never materialize array values."""
    try:
        result = {}
        archive_bytes = (
            path_or_bytes
            if type(path_or_bytes) is bytes
            else _read_bounded(Path(path_or_bytes), max_bytes, "npz_archive")
        )
        _preflight_zip_directory(
            archive_bytes,
            max_bytes=max_bytes,
            max_member_count=max_member_count,
            allow_graph_header=allow_graph_header,
            max_directory_bytes=max_directory_bytes,
        )
        source = io.BytesIO(archive_bytes)
        with zipfile.ZipFile(source) as archive:
            entries = archive.infolist()
            if (
                not 1 <= len(entries) <= max_member_count
                or len({entry.filename for entry in entries}) != len(entries)
                or sum(entry.file_size for entry in entries) > max_bytes
            ):
                raise CustodyRefused("npz_member_set_or_size")
            for entry in entries:
                if (
                    entry.is_dir()
                    or entry.flag_bits & 1
                    or not entry.filename.endswith(".npy")
                    or not (
                        re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}\.npy", entry.filename)
                        or (allow_graph_header and entry.filename == "__header__.npy")
                    )
                    or entry.file_size <= 0
                    or entry.file_size > max_bytes
                    or entry.compress_size > max_bytes
                ):
                    raise CustodyRefused("npz_unsafe_member")
                with archive.open(entry) as stream:
                    shape, dtype, itemsize = _npy_header(stream)
                    count = 1
                    for dimension in shape:
                        count *= dimension
                        if count * itemsize > max_bytes:
                            raise CustodyRefused("npz_array_size")
                    if entry.file_size - stream.tell() != count * itemsize:
                        raise CustodyRefused("npz_payload_length")
                    raw_hash = hashlib.sha256()
                    while chunk := stream.read(1024 * 1024):
                        raw_hash.update(chunk)
                    result[entry.filename[:-4]] = {
                        "dtype": dtype,
                        "shape": list(shape),
                        "raw_sha256": "sha256:" + raw_hash.hexdigest(),
                    }
        return result
    except CustodyRefused:
        raise
    except (
        OSError,
        EOFError,
        struct.error,
        ValueError,
        TypeError,
        OverflowError,
        RecursionError,
        zipfile.BadZipFile,
        zipfile.LargeZipFile,
    ) as exc:
        raise CustodyRefused("npz_invalid") from exc


def manifest_from_jno_r2(artifact_root: Path) -> dict:
    """Bind the retained public R2 probe/custody records to e82's closed ABI."""
    artifact_root = _artifact_root(artifact_root)
    probe_path = _safe_file(artifact_root, "jno-probe.json", json_file=True)
    custody_path = _safe_file(artifact_root, "jno-state-custody.json", json_file=True)
    _, probe = _load_json(probe_path, label="jno_probe")
    custody_bytes, custody_record = _load_json(custody_path, label="jno_custody")
    if type(probe) is not dict or type(custody_record) is not dict:
        raise CustodyRefused("jno_r2_receipt_identity")
    identity = probe.get("declared_identity")
    if (
        probe.get("schema") != "carbon.development.jno-public-probe.v1"
        or custody_record.get("schema") != "carbon.development.jno-state-custody.v1"
        or probe.get("evidence") != "SYNTHETIC_DEVELOPMENT_ONLY"
        or probe.get("identity_verification") != "PRODUCT_HOST_RECEIPT_REQUIRED"
        or custody_record.get("identity_verification")
        != "PRODUCT_HOST_RECEIPT_REQUIRED"
        or type(identity) is not dict
        or identity != custody_record.get("declared_identity")
        or type(probe.get("recipe")) is not dict
        or probe.get("seed") != custody_record.get("seed")
        or probe.get("seed") != 11
    ):
        raise CustodyRefused("jno_r2_receipt_identity")

    fixture_path = _safe_file(artifact_root, "jno-fixture.npz")
    state_path = _safe_file(artifact_root, "jno-state.npz")
    fixture_bytes = _read_bounded(fixture_path, MAX_FIXTURE_BYTES, "fixture")
    state_bytes = _read_bounded(state_path, MAX_STATE_BYTES, "state")
    if (
        _sha(fixture_bytes) != probe.get("fixture_sha256")
        or len(fixture_bytes) != probe.get("fixture_bytes")
        or _sha(state_bytes) != probe.get("state_sha256")
        or _sha(state_bytes) != custody_record.get("state_sha256")
        or len(state_bytes) != probe.get("state_bytes")
        or len(state_bytes) != custody_record.get("state_bytes")
    ):
        raise CustodyRefused("jno_r2_artifact_digest")
    fixture_observed = inspect_numeric_npz(fixture_bytes, max_bytes=MAX_FIXTURE_BYTES)
    state_observed = inspect_numeric_npz(state_bytes, max_bytes=MAX_STATE_BYTES)
    if (
        set(fixture_observed) != {"x", "y", "prediction"}
        or set(state_observed) != {f"leaf_{index:04d}" for index in range(6)}
        or len(state_observed) != probe.get("state_leaves")
        or len(state_observed) != custody_record.get("state_leaves")
        or fixture_observed["x"]["raw_sha256"] != probe.get("input_x_sha256")
        or fixture_observed["y"]["raw_sha256"] != probe.get("input_y_sha256")
        or fixture_observed["prediction"]["raw_sha256"]
        != probe.get("prediction_sha256")
        or fixture_observed["prediction"]["shape"] != probe.get("prediction_shape")
        or probe.get("roundtrip_prediction_sha256") != probe.get("prediction_sha256")
        or [16, 1] != probe.get("prediction_shape")
    ):
        raise CustodyRefused("jno_r2_npz_descriptor")

    inputs = {
        key: {
            "dtype": fixture_observed[key]["dtype"],
            "shape": fixture_observed[key]["shape"],
        }
        for key in ("x", "y")
    }
    outputs = {
        "prediction": {
            "dtype": fixture_observed["prediction"]["dtype"],
            "shape": fixture_observed["prediction"]["shape"],
        }
    }
    state_arrays = {
        key: {"dtype": value["dtype"], "shape": value["shape"]}
        for key, value in state_observed.items()
    }
    descriptor = {
        "schema": FIXTURE_SCHEMA,
        "file": fixture_path.name,
        "prediction_file": fixture_path.name,
        "prediction_array": "prediction",
        "inputs": inputs,
        "outputs": outputs,
        "state_arrays": state_arrays,
        "expected_prediction": {
            "array": "prediction",
            "encoding": "C_CONTIGUOUS_RAW_V1",
            "sha256": fixture_observed["prediction"]["raw_sha256"],
            "file_digest": _sha(fixture_bytes),
        },
    }
    recipe_bytes = json.dumps(
        probe["recipe"], sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()
    source_digest = identity.get("source_sha256")
    bundle_digest = identity.get("bundle_digest")
    environment_digest = identity.get("environment_digest")
    image_digest = identity.get("image_id")
    manifest = {
        "schema": SCHEMA,
        "mode": MODE,
        "legacy_binding": LEGACY_BINDING,
        "challenge": None,
        "challenge_version": None,
        "interface_digest": None,
        "interface_authority_verified": False,
        "serving_verified": False,
        "official_eligible": False,
        "stage": "STATE_REPLAY",
        "state_codec": CODEC,
        "fixture": {
            **descriptor,
            "file_digest": _sha(fixture_bytes),
            "descriptor_digest": _sha(
                json.dumps(
                    descriptor, sort_keys=True, separators=(",", ":"), allow_nan=False
                ).encode()
            ),
        },
        "state": {
            "file": state_path.name,
            "file_digest": _sha(state_bytes),
            "arrays": state_arrays,
        },
        "recipe": {
            "constructor_module": "jno",
            "constructor_name": "nn",
            "recipe_digest": _sha(recipe_bytes),
        },
        "lineage": {
            "source_digest": source_digest,
            "bundle_digest": bundle_digest,
            "environment_digest": environment_digest,
            "image_digest": image_digest,
            "producer_receipt_digest": _sha(custody_bytes),
        },
        "producer_prediction": {
            "file": fixture_path.name,
            "array": "prediction",
            "encoding": "C_CONTIGUOUS_RAW_V1",
            "file_digest": _sha(fixture_bytes),
            "raw_sha256": fixture_observed["prediction"]["raw_sha256"],
        },
        "receiver_ack": {
            "state": "PENDING",
            "receipt_file": None,
            "receipt_digest": None,
        },
    }
    _validate_manifest(manifest)
    for key, value in manifest["lineage"].items():
        _digest(value, "lineage_" + key)
    return manifest


def _role_array_map(value, *, label: str, allow_empty: bool):
    if type(value) is not dict:
        raise CustodyRefused(f"{label}_arrays")
    if not value and allow_empty:
        return {}
    return _array_map(
        value,
        label=label,
        max_arrays=MAX_MEMBER_COUNT,
        max_bytes=MAX_FIXTURE_BYTES,
    )


def _validate_v2_manifest(manifest):
    """Validate the prospective role-aware schema without changing v1 rules."""
    _exact_keys(
        manifest,
        {
            "schema",
            "mode",
            "legacy_binding",
            "challenge",
            "challenge_version",
            "interface_digest",
            "interface_authority_verified",
            "serving_verified",
            "official_eligible",
            "stage",
            "state_codec",
            "fixture",
            "state",
            "recipe",
            "lineage",
            "producer_prediction",
            "receiver_ack",
        },
        "manifest_v2",
    )
    if (
        manifest["schema"] != SCHEMA_V2
        or manifest["mode"] != MODE
        or manifest["legacy_binding"] != LEGACY_BINDING
        or manifest["challenge"] is not None
        or manifest["challenge_version"] is not None
        or manifest["interface_digest"] is not None
        or manifest["interface_authority_verified"] is not False
        or manifest["serving_verified"] is not False
        or manifest["official_eligible"] is not False
        or manifest["stage"] != "STATE_REPLAY"
        or manifest["state_codec"] != CODEC
    ):
        raise CustodyRefused("unbound_scope_v2")

    fixture = manifest["fixture"]
    _exact_keys(
        fixture,
        {
            "schema",
            "file",
            "model_inputs",
            "training_targets",
            "original_predictions",
            "auxiliary_artifacts",
            "file_digest",
            "descriptor_digest",
        },
        "fixture_v2",
    )
    if (
        fixture["schema"] != FIXTURE_SCHEMA_V2
        or type(fixture["file"]) is not str
        or not _FILE.fullmatch(fixture["file"])
    ):
        raise CustodyRefused("fixture_identity_v2")
    _digest(fixture["file_digest"], "fixture_file_v2")
    _digest(fixture["descriptor_digest"], "fixture_descriptor_v2")

    model_inputs = _role_array_map(
        fixture["model_inputs"], label="fixture_model_input_v2", allow_empty=False
    )
    training_targets = _role_array_map(
        fixture["training_targets"],
        label="fixture_training_target_v2",
        allow_empty=True,
    )
    original_predictions = _role_array_map(
        fixture["original_predictions"],
        label="fixture_original_prediction_v2",
        allow_empty=False,
    )
    role_names = [set(model_inputs), set(training_targets), set(original_predictions)]
    if any(
        role_names[left] & role_names[right]
        for left in range(3)
        for right in range(left + 1, 3)
    ):
        raise CustodyRefused("fixture_array_role_overlap_v2")

    auxiliary = fixture["auxiliary_artifacts"]
    if type(auxiliary) is not list or len(auxiliary) > MAX_AUXILIARY_ARTIFACTS:
        raise CustodyRefused("auxiliary_artifact_count_v2")
    auxiliary_by_file = {}
    auxiliary_roles = set()
    auxiliary_total_limit = 0
    for item in auxiliary:
        _exact_keys(
            item,
            {"file", "role", "media_type", "max_bytes", "file_digest"},
            "auxiliary_artifact_v2",
        )
        name = item["file"]
        role = item["role"]
        limit = item["max_bytes"]
        if (
            type(name) is not str
            or not _JSON_FILE.fullmatch(name)
            or name in auxiliary_by_file
            or name == fixture["file"]
            or type(role) is not str
            or not _AUX_ROLE.fullmatch(role)
            or role in auxiliary_roles
            or item["media_type"] != "application/json"
            or type(limit) is not int
            or not 1 <= limit <= MAX_AUXILIARY_JSON_BYTES
        ):
            raise CustodyRefused("auxiliary_artifact_descriptor_v2")
        _digest(item["file_digest"], "auxiliary_artifact_file_v2")
        auxiliary_total_limit += limit
        if auxiliary_total_limit > MAX_AUXILIARY_TOTAL_BYTES:
            raise CustodyRefused("auxiliary_artifact_total_size_v2")
        auxiliary_by_file[name] = item
        auxiliary_roles.add(role)

    state = manifest["state"]
    _exact_keys(state, {"file", "file_digest", "arrays"}, "state_v2")
    if (
        type(state["file"]) is not str
        or not _FILE.fullmatch(state["file"])
        or state["file"] == fixture["file"]
    ):
        raise CustodyRefused("replay_state_required_v2")
    _digest(state["file_digest"], "state_file_v2")
    state_arrays = _array_map(
        state["arrays"],
        label="state_v2",
        max_arrays=MAX_V2_STATE_MEMBER_COUNT,
        max_bytes=MAX_STATE_BYTES,
    )

    lineage = manifest["lineage"]
    _exact_keys(lineage, {"source", "bundle", "environment", "image"}, "lineage_v2")
    for label, item in lineage.items():
        _exact_keys(
            item,
            {"digest", "proof_kind", "evidence_file"},
            f"lineage_{label}_v2",
        )
        _digest(item["digest"], f"lineage_{label}_v2")
        if (
            type(item["proof_kind"]) is not str
            or item["proof_kind"] not in _PROOF_AUX_ROLE
            or type(item["evidence_file"]) is not str
            or not _JSON_FILE.fullmatch(item["evidence_file"])
            or item["evidence_file"] not in auxiliary_by_file
            or auxiliary_by_file[item["evidence_file"]]["role"]
            != _PROOF_AUX_ROLE[item["proof_kind"]]
        ):
            raise CustodyRefused(f"lineage_evidence_v2_{label}")

    recipe = manifest["recipe"]
    _exact_keys(
        recipe,
        {"constructor_module", "constructor_name", "recipe_digest"},
        "recipe_v2",
    )
    if any(
        type(recipe[key]) is not str or not _IDENT.fullmatch(recipe[key])
        for key in ("constructor_module", "constructor_name")
    ):
        raise CustodyRefused("recipe_identifier_v2")
    _digest(recipe["recipe_digest"], "recipe_v2")

    prediction = manifest["producer_prediction"]
    _exact_keys(
        prediction,
        {"file", "encoding", "file_digest", "arrays"},
        "producer_prediction_v2",
    )
    if (
        type(prediction["file"]) is not str
        or not _FILE.fullmatch(prediction["file"])
        or prediction["encoding"] != "C_CONTIGUOUS_RAW_V1"
    ):
        raise CustodyRefused("producer_prediction_identity_v2")
    _digest(prediction["file_digest"], "producer_prediction_file_v2")
    prediction_hashes = prediction["arrays"]
    if type(prediction_hashes) is not dict or set(prediction_hashes) != set(
        original_predictions
    ):
        raise CustodyRefused("producer_prediction_arrays_v2")
    for name, digest in prediction_hashes.items():
        _digest(digest, f"producer_prediction_{name}_v2")
    separate_prediction = prediction["file"] != fixture["file"]
    if separate_prediction and prediction["file"] == state["file"]:
        raise CustodyRefused("producer_prediction_state_collision_v2")
    if separate_prediction and prediction["file"] in auxiliary_by_file:
        raise CustodyRefused("producer_prediction_auxiliary_collision_v2")

    ack = manifest["receiver_ack"]
    _exact_keys(ack, {"state", "receipt_file", "receipt_digest"}, "ack_v2")
    if ack != {"state": "PENDING", "receipt_file": None, "receipt_digest": None}:
        raise CustodyRefused("receiver_ack_must_remain_pending_v2")

    return (
        model_inputs,
        training_targets,
        original_predictions,
        state_arrays,
        auxiliary_by_file,
    )


def prepare_custody_v2(artifact_root: Path, manifest: dict) -> dict:
    """Byte-bind a role-aware public R2 artifact set; never runs a model or receiver."""
    artifact_root = _artifact_root(artifact_root)
    (
        model_inputs,
        training_targets,
        original_predictions,
        state_arrays,
        auxiliary,
    ) = _validate_v2_manifest(manifest)
    fixture = manifest["fixture"]
    prediction = manifest["producer_prediction"]
    fixture_path = _safe_file(artifact_root, fixture["file"])
    fixture_bytes = _read_bounded(fixture_path, MAX_FIXTURE_BYTES, "fixture_v2")
    if _sha(fixture_bytes) != fixture["file_digest"]:
        raise CustodyRefused("fixture_file_digest_v2")
    descriptor = {
        key: fixture[key]
        for key in (
            "schema",
            "file",
            "model_inputs",
            "training_targets",
            "original_predictions",
            "auxiliary_artifacts",
        )
    }
    descriptor_digest = _sha(
        json.dumps(
            descriptor, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    )
    if descriptor_digest != fixture["descriptor_digest"]:
        raise CustodyRefused("fixture_descriptor_digest_v2")
    fixture_roles = model_inputs | training_targets
    if prediction["file"] == fixture["file"]:
        fixture_roles |= original_predictions
    observed_fixture = validate_numeric_npz(
        fixture_bytes, fixture_roles, max_bytes=MAX_FIXTURE_BYTES
    )
    if prediction["file"] == fixture["file"]:
        prediction_observed = observed_fixture
        if prediction["file_digest"] != fixture["file_digest"]:
            raise CustodyRefused("producer_prediction_fixture_file_digest_v2")
    else:
        prediction_path = _safe_file(artifact_root, prediction["file"])
        prediction_bytes = _read_bounded(
            prediction_path, MAX_FIXTURE_BYTES, "producer_prediction_v2"
        )
        if _sha(prediction_bytes) != prediction["file_digest"]:
            raise CustodyRefused("producer_prediction_file_digest_v2")
        prediction_observed = validate_numeric_npz(
            prediction_bytes, original_predictions, max_bytes=MAX_FIXTURE_BYTES
        )
    if any(
        prediction_observed[name] != digest
        for name, digest in prediction["arrays"].items()
    ):
        raise CustodyRefused("producer_prediction_raw_digest_v2")

    state = manifest["state"]
    state_path = _safe_file(artifact_root, state["file"])
    state_bytes = _read_bounded(state_path, MAX_STATE_BYTES, "state_v2")
    if _sha(state_bytes) != state["file_digest"]:
        raise CustodyRefused("state_file_digest_v2")
    validate_numeric_npz(
        state_bytes,
        state_arrays,
        max_bytes=MAX_STATE_BYTES,
        max_member_count=MAX_V2_STATE_MEMBER_COUNT,
    )

    observed_auxiliary = []
    for item in manifest["fixture"]["auxiliary_artifacts"]:
        path = _safe_file(artifact_root, item["file"], json_file=True)
        raw = _read_bounded(path, item["max_bytes"], "auxiliary_artifact_v2")
        if _sha(raw) != item["file_digest"]:
            raise CustodyRefused("auxiliary_artifact_digest_v2")
        observed_auxiliary.append(
            {
                "file": item["file"],
                "role": item["role"],
                "media_type": item["media_type"],
                "bytes": len(raw),
                "sha256": _sha(raw),
            }
        )

    receipt = {
        "schema": "carbon.scorelab.public-unbound-custody-receipt.v2",
        "mode": MODE,
        "legacy_binding": LEGACY_BINDING,
        "challenge": None,
        "challenge_version": None,
        "declared_interface_digest": None,
        "interface_authority_verified": False,
        "serving_verified": False,
        "official_eligible": False,
        "stage": "STATE_REPLAY",
        "state_codec": CODEC,
        "fixture_file_digest": fixture["file_digest"],
        "fixture_descriptor_digest": fixture["descriptor_digest"],
        "fixture_array_roles": {
            "model_inputs": sorted(model_inputs),
            "training_targets": sorted(training_targets),
            "original_predictions": sorted(original_predictions),
        },
        "auxiliary_artifacts": observed_auxiliary,
        "native_state_digest": _sha(state_bytes),
        "producer_prediction_raw_sha256": dict(prediction["arrays"]),
        "recipe_digest": manifest["recipe"]["recipe_digest"],
        "identity_evidence": {
            name: {
                **item,
                "evidence_file_digest": auxiliary[item["evidence_file"]]["file_digest"],
                "verification": "DIGEST_BOUND_UNVERIFIED",
            }
            for name, item in manifest["lineage"].items()
        },
        "custody_state": "PUBLIC_BYTES_REHASHED",
        "producer_identity_verification": "PRODUCT_HOST_RECEIPT_REQUIRED",
        "identity_authenticity": "NOT_VERIFIED_BY_THIS_TOOL",
        "lineage_assertion_status": "EVIDENCE_BYTES_BOUND_NOT_AUTHENTICATED",
        "replay_state": "PENDING_EXTERNAL_RECEIVER",
        "receiver_ack_state": "RECEIVER_ACK_PENDING",
        "receiver_ack_authenticity": "NOT_VERIFIED_BY_THIS_TOOL",
    }
    if prediction["file"] != fixture["file"]:
        receipt["producer_prediction_separate_file"] = {
            "file": prediction["file"],
            "file_digest": prediction["file_digest"],
        }
    return receipt


# V3 is a prospective data-only extension of this custody family. Unlike the
# historical unbound formats above, it preserves a producer's real Challenge
# identity. It does not execute the graph or authenticate producer declarations.
GRAPH_CUSTODY_SCHEMA_V3 = "carbon.scorelab.public-model-custody-receipt.v3"
GRAPH_LINEAGE_SCHEMA = "carbon.battery.direct-graph-local-evidence.v1"
GRAPH_SCOPE = "PUBLIC_DEVELOPMENT_LOCAL_C03"
GRAPH_HTTP_SCOPE = "PUBLIC_DEVELOPMENT_LOCAL_C03_NORMAL_LAUNCHPAD_HTTP"
MAX_GRAPH_FILES = 128
MAX_GRAPH_FILE_BYTES = 512 * 1024 * 1024
MAX_GRAPH_TOTAL_BYTES = 768 * 1024 * 1024
#: The most one retained ``.json`` is read at, and the ceiling of ``.py``. A version whose graded query is larger than
#: every live version's (Motor 1.8: a 2564 x 240 bank, `predictions.json` 12.3 MB, `worker-evidence.json` 16.5 MB with the
#: predictions as base64) reads its own retained set under a ceiling sized from ITS bank (`raised_json_bytes`, the caller's
#: `pair_read_bound.pair_bytes`); every other read keeps this 4 MiB.
GRAPH_JSON_FILE_BYTES = 4 * 1024 * 1024
GRAPH_PY_FILE_BYTES = 4 * 1024 * 1024
_JSON_LIMIT_LOCK = threading.RLock()


@contextlib.contextmanager
def raised_json_bytes(limit):
    """Read retained ``.json`` files under ``max(the standing ceiling, limit)`` inside the block (restored after it).

    ``limit`` is a resource cap sized from the registered bank, never a scientific value: a file inside it is read and
    checked exactly as before (its declared sha256, the roles, the receipts), and a file outside it is still refused
    (``graph_artifact_size``). The ceiling is a module constant, so the change is process-global: it happens only under one
    lock that every raise holds, and it is restored however the block ends."""
    global GRAPH_JSON_FILE_BYTES
    if type(limit) is not int or isinstance(limit, bool) or limit < 1:
        raise ValueError("raised_json_bytes_limit")
    with _JSON_LIMIT_LOCK:
        before = GRAPH_JSON_FILE_BYTES
        GRAPH_JSON_FILE_BYTES = max(before, limit)
        try:
            yield GRAPH_JSON_FILE_BYTES
        finally:
            GRAPH_JSON_FILE_BYTES = before


_GRAPH_PATH_PART = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_GRAPH_REQUIRED = frozenset(
    {
        "carrier-receipt.json",
        "image-identity.json",
        "inference-receipt.json",
        "source-envelope.json",
        "stage/recipe.json",
        "stage/train-v1.jsonl.gz",
        "stage/test-inputs.json",
        "output/fit.json",
        "output/predictions.json",
        "output/state.npz",
        "inference/stage/state.npz",
        "inference/output/predictions.json",
        "inference/output/receipt.json",
    }
)


#: A retained file held compressed on the door (`carbon.development_session.data`): ``<name>.gz`` + ``<name>.gz.raw.json``.
_COMPRESSED_SUFFIX = ".gz"
_RAW_NOTE_SUFFIX = ".gz.raw.json"


def _held_compressed(path: Path) -> bool:
    note = path.with_name(path.name + _RAW_NOTE_SUFFIX)
    archive = path.with_name(path.name + _COMPRESSED_SUFFIX)
    return (
        note.is_file()
        and archive.is_file()
        and not note.is_symlink()
        and not archive.is_symlink()
    )


def _read_compressed(path: Path, limit: int) -> bytes:
    from carbon.development_session.data import read_raw

    try:
        return read_raw(path, max_bytes=limit)
    except (OSError, ValueError) as exc:
        raise CustodyRefused("graph_artifact_compressed") from exc


def _graph_file(root: Path, name: str) -> Path:
    if (
        type(name) is not str
        or len(name) > 384
        or not 1 <= len(name.split("/")) <= 4
        or any(
            part in {".", ".."} or not _GRAPH_PATH_PART.fullmatch(part)
            for part in name.split("/")
        )
    ):
        raise CustodyRefused("graph_path")
    path = root
    for part in name.split("/"):
        path = path / part
        if path.is_symlink():
            raise CustodyRefused("graph_symlink")
    if (
        not (path.is_file() or (not path.exists() and _held_compressed(path)))
        or path.resolve() != path.absolute()
    ):
        raise CustodyRefused("graph_file")
    return path


def _graph_json(raw: bytes, label: str) -> dict:
    def refuse_constant(_value):
        raise ValueError("nonfinite JSON constant")

    def finite_float(raw_value):
        value = float(raw_value)
        if not math.isfinite(value):
            raise ValueError("nonfinite JSON float")
        return value

    def unique_pairs(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError("duplicate JSON key")
            value[key] = item
        return value

    try:
        value = json.loads(
            raw.decode("utf-8"),
            parse_constant=refuse_constant,
            parse_float=finite_float,
            object_pairs_hook=unique_pairs,
        )
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise CustodyRefused(f"graph_{label}_json") from exc
    if type(value) is not dict:
        raise CustodyRefused(f"graph_{label}_object")
    return value


def _graph_digest_equal(value, expected, label):
    _digest(value, label)
    if value != expected:
        raise CustodyRefused(f"graph_{label}_mismatch")


def _graph_rehash_inventory(
    root: Path,
    files: dict,
    required: frozenset,
    *,
    lineage_name="lineage.json",
    native_prediction_path=None,
):
    """Share the rooted original-byte inventory checks across custody versions."""
    if (
        type(files) is not dict
        or not required <= set(files)
        or not len(required) <= len(files) <= MAX_GRAPH_FILES
        or (lineage_name is not None and lineage_name in files)
    ):
        raise CustodyRefused("graph_retained_files")
    observed = {}
    raw = {}
    total = 0
    compressed = set()
    for name, declared in sorted(files.items()):
        _digest(declared, "graph_retained")
        file_limit = (
            16 * 1024 * 1024
            if name == native_prediction_path
            else (
                GRAPH_JSON_FILE_BYTES
                if name.endswith(".json")
                else (
                    GRAPH_PY_FILE_BYTES
                    if name.endswith(".py")
                    else (
                        128 * 1024 * 1024
                        if name.endswith(".gz")
                        else MAX_GRAPH_FILE_BYTES
                    )
                )
            )
        )
        path = _graph_file(root, name)
        if not path.exists() and _held_compressed(path):
            # a retained file held COMPRESSED on the door (`data.compress_raw`, DATA 21 Nov 2026): its RAW bytes,
            # read back and checked against its note; the declared digest below binds those raw bytes as before
            body = _read_compressed(path, file_limit)
            compressed.add(name)
        else:
            body = _read_bounded(path, file_limit, "graph_artifact")
        total += len(body)
        if total > MAX_GRAPH_TOTAL_BYTES or _sha(body) != declared:
            raise CustodyRefused("graph_retained_digest_or_size")
        observed[name] = {"sha256": declared, "bytes": len(body)}
        if name in required:
            raw[name] = body
    actual = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file() or path.is_symlink()
    }
    for name in compressed:
        # the compressed pair stands for its one declared raw name
        pair = {name + _COMPRESSED_SUFFIX, name + _RAW_NOTE_SUFFIX}
        if not pair <= actual:
            raise CustodyRefused("graph_undeclared_or_missing_file")
        actual = (actual - pair) | {name}
    if actual != set(files) | ({lineage_name} if lineage_name is not None else set()):
        raise CustodyRefused("graph_undeclared_or_missing_file")
    return observed, raw


def prepare_custody_v3(artifact_root: Path) -> dict:
    """Bind original Challenge-bound public graph bytes; never replay or admit."""
    root = _artifact_root(artifact_root)
    lineage_raw = _read_bounded(
        _graph_file(root, "lineage.json"), MAX_MANIFEST_BYTES, "graph_lineage"
    )
    lineage = _graph_json(lineage_raw, "lineage")
    _exact_keys(
        lineage,
        {
            "schema",
            "scope",
            "graph_digest",
            "image_id",
            "operation",
            "inference_operation",
            "recipe_digest",
            "state_digest",
            "train_digest",
            "inference_predictions_digest",
            "retained_files",
        },
        "graph_lineage",
    )
    if lineage["schema"] != GRAPH_LINEAGE_SCHEMA or lineage["scope"] != GRAPH_SCOPE:
        raise CustodyRefused("graph_scope")
    for field in (
        "graph_digest",
        "image_id",
        "recipe_digest",
        "state_digest",
        "train_digest",
        "inference_predictions_digest",
    ):
        _digest(lineage[field], f"graph_{field}")
    for field in ("operation", "inference_operation"):
        if type(lineage[field]) is not str or not re.fullmatch(
            r"operation-[0-9a-f]{64}", lineage[field]
        ):
            raise CustodyRefused(f"graph_{field}")
    files = lineage["retained_files"]
    observed, raw = _graph_rehash_inventory(root, files, _GRAPH_REQUIRED)

    recipe = _graph_json(raw["stage/recipe.json"], "recipe")
    if recipe.get("schema") != "carbon.construction-recipe.v1":
        raise CustodyRefused("graph_recipe_schema")
    challenge = recipe.get("challenge")
    if (
        type(challenge) is not dict
        or set(challenge)
        != {
            "id",
            "version",
            "interface_digest",
            "train_digest",
            "construction_limits_digest",
        }
        or type(challenge["id"]) is not str
        or not challenge["id"]
        or type(challenge["version"]) is not str
        or not challenge["version"]
        or recipe.get("source")
        != {"kind": "graph", "submission_digest": lineage["graph_digest"]}
    ):
        raise CustodyRefused("graph_challenge_or_source")
    _graph_digest_equal(
        challenge["train_digest"], lineage["train_digest"], "train_identity"
    )
    _digest(challenge["interface_digest"], "graph_interface")
    _digest(challenge["construction_limits_digest"], "graph_limits")
    if _sha(raw["stage/recipe.json"]) != lineage["recipe_digest"]:
        raise CustodyRefused("graph_recipe_digest")
    if _sha(raw["stage/train-v1.jsonl.gz"]) != lineage["train_digest"]:
        raise CustodyRefused("graph_train_bytes")
    envelope = _graph_json(raw["source-envelope.json"], "source_envelope")
    if (
        envelope.get("schema") != "carbon.level4.staging-bundle.v1"
        or envelope.get("submission") != lineage["graph_digest"]
    ):
        raise CustodyRefused("graph_source_envelope")

    fit = _graph_json(raw["output/fit.json"], "fit")
    for key, expected in (
        ("graph_digest", lineage["graph_digest"]),
        ("interface_digest", challenge["interface_digest"]),
        ("recipe_digest", lineage["recipe_digest"]),
        ("state_sha256", lineage["state_digest"]),
        ("train_digest", lineage["train_digest"]),
    ):
        _graph_digest_equal(fit.get(key), expected, f"fit_{key}")
    for state_file in ("output/state.npz", "inference/stage/state.npz"):
        if _sha(raw[state_file]) != lineage["state_digest"]:
            raise CustodyRefused("graph_state_digest")
        state_arrays = inspect_numeric_npz(
            raw[state_file],
            max_bytes=MAX_STATE_BYTES,
            max_member_count=MAX_V2_STATE_MEMBER_COUNT,
            allow_graph_header=True,
        )
        if (
            state_arrays.get("__header__", {}).get("dtype") != "uint8"
            or len(state_arrays["__header__"]["shape"]) != 1
        ):
            raise CustodyRefused("graph_state_header")
    predictions = _graph_json(raw["output/predictions.json"], "predictions")
    inputs = _graph_json(raw["stage/test-inputs.json"], "inputs")
    cases = inputs.get("cases")
    if (
        type(cases) is not list
        or not cases
        or any(
            type(case) is not dict or set(case) != {"case_id", "inputs"}
            for case in cases
        )
        or any(type(case["case_id"]) is not str for case in cases)
        or len({case["case_id"] for case in cases}) != len(cases)
        or set(predictions) != {case["case_id"] for case in cases}
    ):
        raise CustodyRefused("graph_original_case_binding")
    if raw["output/predictions.json"] != raw["inference/output/predictions.json"]:
        raise CustodyRefused("graph_prediction_copy")
    _graph_digest_equal(
        _sha(raw["output/predictions.json"]),
        lineage["inference_predictions_digest"],
        "prediction_bytes",
    )
    inference = _graph_json(raw["inference/output/receipt.json"], "inference")
    if inference.get("schema") != "carbon.battery.direct-graph-inference.v1":
        raise CustodyRefused("graph_inference_schema")
    for key, expected in (
        ("state_digest", lineage["state_digest"]),
        ("recipe_digest", lineage["recipe_digest"]),
        ("predictions_digest", lineage["inference_predictions_digest"]),
        ("inputs_digest", _sha(raw["stage/test-inputs.json"])),
    ):
        _graph_digest_equal(inference.get(key), expected, f"inference_{key}")
    image = _graph_json(raw["image-identity.json"], "image")
    if image.get("schema") != "carbon.c03.worker-image.v1":
        raise CustodyRefused("graph_image_schema")
    _graph_digest_equal(image.get("image_id"), lineage["image_id"], "image_id")

    for name, operation, expected_files, provenance in (
        (
            "carrier-receipt.json",
            lineage["operation"],
            {
                "fit.json": "output/fit.json",
                "predictions.json": "output/predictions.json",
                "state.npz": "output/state.npz",
            },
            "BATTERY_DIRECT_GRAPH_PUBLIC_RECONSTRUCTION",
        ),
        (
            "inference-receipt.json",
            lineage["inference_operation"],
            {
                "predictions.json": "inference/output/predictions.json",
                "receipt.json": "inference/output/receipt.json",
            },
            "BATTERY_DIRECT_GRAPH_PUBLIC_INFERENCE",
        ),
    ):
        carrier = _graph_json(raw[name], "carrier")
        reported = carrier.get("files")
        if (
            type(reported) is not dict
            or any(type(short) is not str for short in reported)
            or any(type(digest) is not str for digest in reported.values())
        ):
            raise CustodyRefused("graph_carrier_files")
        if (
            carrier.get("schema") != "carbon.autoresearch.worker-result.v1"
            or carrier.get("official_eligible") is not False
            or carrier.get("scientific_qualification") is not False
            or carrier.get("operation") != operation
            or carrier.get("provenance") != provenance
            or reported
            != {short: files[path] for short, path in expected_files.items()}
        ):
            raise CustodyRefused("graph_carrier_receipt")
    return {
        "schema": GRAPH_CUSTODY_SCHEMA_V3,
        "source_schema": GRAPH_LINEAGE_SCHEMA,
        "scope": GRAPH_SCOPE,
        "challenge": challenge["id"],
        "challenge_version": challenge["version"],
        "interface_digest": challenge["interface_digest"],
        "train_digest": challenge["train_digest"],
        "source_digest": lineage["graph_digest"],
        "recipe_digest": lineage["recipe_digest"],
        "image_digest": lineage["image_id"],
        "state_digest": lineage["state_digest"],
        "prediction_digest": lineage["inference_predictions_digest"],
        "operations": [lineage["operation"], lineage["inference_operation"]],
        "lineage_sha256": _sha(lineage_raw),
        "original_files": observed,
        "custody_state": "PUBLIC_BYTES_REHASHED",
        "admission_state": "NOT_ADMITTED",
        "score_state": "NOT_COMPUTED",
        "replay_state": "PRODUCER_INFERENCE_BOUND_RECEIVER_REPLAY_NOT_ATTEMPTED",
        "receiver_ack_state": "RECEIVER_ACK_PENDING",
        "identity_authenticity": "DIGEST_BOUND_UNVERIFIED",
        "official_eligible": False,
    }


GRAPH_ROLE_SCHEMA_V1 = "carbon.scorelab.public-model-artifact-roles.v1"
GRAPH_CUSTODY_SCHEMA_V4 = "carbon.scorelab.public-model-custody-receipt.v4"
_GRAPH_V4_ROLE_CODECS = {
    "recipe": "json",
    "train": "raw_bytes",
    "source": "json",
    "image": "json",
    "state": "numeric_npz",
    "inputs": "json",
    "predictions": "json",
    "fit": "json",
    "inference_state": "numeric_npz",
    "inference_predictions": "json",
    "inference_receipt": "json",
    "selected_recipe": "json",
    "feedback": "json",
}
_GRAPH_V4_CORE_ROLES = frozenset(
    {"recipe", "train", "source", "image", "state", "inputs", "predictions"}
)


def prepare_custody_v4(artifact_root: Path, role_manifest_path: Path) -> dict:
    """Rehash original public graph bytes through finite declared artifact roles.

    Optional producer evidence is validated when present. Absence remains
    explicit and never becomes replay, admission, a score, or receiver ACK.
    """
    root = _artifact_root(artifact_root)
    manifest_path = Path(role_manifest_path)
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise CustodyRefused("graph_role_manifest_file")
    manifest_raw = _read_bounded(
        manifest_path, MAX_MANIFEST_BYTES, "graph_role_manifest"
    )
    manifest = _graph_json(manifest_raw, "role_manifest")
    _exact_keys(manifest, {"schema", "source_schema", "scope", "roles"}, "graph_roles")
    if manifest["schema"] != GRAPH_ROLE_SCHEMA_V1:
        raise CustodyRefused("graph_role_schema")
    roles = manifest["roles"]
    if (
        type(roles) is not dict
        or not _GRAPH_V4_CORE_ROLES <= set(roles) <= set(_GRAPH_V4_ROLE_CODECS)
        or len(roles) > len(_GRAPH_V4_ROLE_CODECS)
    ):
        raise CustodyRefused("graph_roles")
    role_paths = {}
    for role, declaration in roles.items():
        _exact_keys(declaration, {"file", "codec"}, f"graph_role_{role}")
        if declaration["codec"] != _GRAPH_V4_ROLE_CODECS[role]:
            raise CustodyRefused("graph_role_codec")
        _graph_file(root, declaration["file"])
        role_paths[role] = declaration["file"]
    if len(set(role_paths.values())) != len(role_paths):
        raise CustodyRefused("graph_role_duplicate_file")

    lineage_raw = _read_bounded(
        _graph_file(root, "lineage.json"), MAX_MANIFEST_BYTES, "graph_lineage"
    )
    lineage = _graph_json(lineage_raw, "lineage")
    if (
        lineage.get("schema") != GRAPH_LINEAGE_SCHEMA
        or lineage.get("scope") != GRAPH_HTTP_SCOPE
        or manifest["source_schema"] != lineage["schema"]
        or manifest["scope"] != lineage["scope"]
        or lineage.get("official_eligible") is not False
    ):
        raise CustodyRefused("graph_role_scope")
    for field in (
        "graph_digest",
        "image_id",
        "recipe_digest",
        "state_digest",
        "train_digest",
    ):
        _digest(lineage.get(field), f"graph_{field}")
    if "inference_predictions_digest" in lineage:
        _digest(lineage["inference_predictions_digest"], "graph_inference_predictions")
    if "feedback_digest" in lineage:
        _digest(lineage["feedback_digest"], "graph_feedback")
    for field in ("build_operation", "inference_operation"):
        if field in lineage and (
            type(lineage[field]) is not str
            or not re.fullmatch(r"operation-[0-9a-f]{64}", lineage[field])
        ):
            raise CustodyRefused(f"graph_{field}")
    if "campaign_id" in lineage and (
        type(lineage["campaign_id"]) is not str
        or not re.fullmatch(r"[0-9a-f]{32}", lineage["campaign_id"])
    ):
        raise CustodyRefused("graph_campaign_id")
    if "task_id" in lineage and (
        type(lineage["task_id"]) is not str
        or not re.fullmatch(r"rtsk_[0-9a-f]{64}", lineage["task_id"])
    ):
        raise CustodyRefused("graph_task_id")
    required = frozenset(role_paths.values())
    observed, raw = _graph_rehash_inventory(
        root, lineage.get("retained_files"), required
    )
    by_role = {role: raw[path] for role, path in role_paths.items()}
    decoded = {
        role: _graph_json(body, role)
        for role, body in by_role.items()
        if _GRAPH_V4_ROLE_CODECS[role] == "json"
    }
    recipe = decoded["recipe"]
    challenge = recipe.get("challenge")
    if (
        recipe.get("schema") != "carbon.construction-recipe.v1"
        or type(challenge) is not dict
        or set(challenge)
        != {
            "id",
            "version",
            "interface_digest",
            "train_digest",
            "construction_limits_digest",
        }
        or type(challenge["id"]) is not str
        or not challenge["id"]
        or type(challenge["version"]) is not str
        or not challenge["version"]
        or recipe.get("source")
        != {"kind": "graph", "submission_digest": lineage["graph_digest"]}
        or decoded["source"].get("schema") != "carbon.level4.staging-bundle.v1"
        or decoded["source"].get("submission") != lineage["graph_digest"]
        or decoded["image"].get("schema") != "carbon.c03.worker-image.v1"
        or decoded["image"].get("image_id") != lineage["image_id"]
    ):
        raise CustodyRefused("graph_role_identity")
    _digest(challenge["interface_digest"], "graph_interface")
    _digest(challenge["construction_limits_digest"], "graph_limits")
    for body, expected, label in (
        (by_role["recipe"], lineage["recipe_digest"], "recipe"),
        (by_role["train"], lineage["train_digest"], "train"),
        (by_role["state"], lineage["state_digest"], "state"),
    ):
        _graph_digest_equal(_sha(body), expected, label)
    _graph_digest_equal(
        challenge["train_digest"], lineage["train_digest"], "train_identity"
    )
    for role in ("state", "inference_state"):
        if role in by_role:
            _graph_digest_equal(_sha(by_role[role]), lineage["state_digest"], role)
            arrays = inspect_numeric_npz(
                by_role[role],
                max_bytes=MAX_STATE_BYTES,
                max_member_count=MAX_V2_STATE_MEMBER_COUNT,
                allow_graph_header=True,
            )
            if (
                arrays.get("__header__", {}).get("dtype") != "uint8"
                or len(arrays["__header__"]["shape"]) != 1
            ):
                raise CustodyRefused("graph_state_header")
    cases = decoded["inputs"].get("cases")
    predictions = decoded["predictions"]
    if (
        type(cases) is not list
        or not cases
        or any(
            type(case) is not dict or set(case) != {"case_id", "inputs"}
            for case in cases
        )
        or any(type(case["case_id"]) is not str for case in cases)
        or len({case["case_id"] for case in cases}) != len(cases)
        or set(predictions) != {case["case_id"] for case in cases}
    ):
        raise CustodyRefused("graph_role_cases")
    if "fit" in decoded:
        for key, expected in (
            ("graph_digest", lineage["graph_digest"]),
            ("interface_digest", challenge["interface_digest"]),
            ("recipe_digest", lineage["recipe_digest"]),
            ("state_sha256", lineage["state_digest"]),
            ("train_digest", lineage["train_digest"]),
        ):
            _graph_digest_equal(decoded["fit"].get(key), expected, f"fit_{key}")
    if "inference_predictions" in by_role:
        if by_role["inference_predictions"] != by_role["predictions"]:
            raise CustodyRefused("graph_role_prediction_copy")
        if "inference_predictions_digest" in lineage:
            _graph_digest_equal(
                _sha(by_role["inference_predictions"]),
                lineage["inference_predictions_digest"],
                "inference_predictions",
            )
    if "inference_receipt" in decoded:
        if not {"inference_state", "inference_predictions"} <= set(by_role):
            raise CustodyRefused("graph_inference_roles")
        receipt = decoded["inference_receipt"]
        if receipt.get("schema") != "carbon.battery.direct-graph-inference.v1":
            raise CustodyRefused("graph_inference_schema")
        for key, expected in (
            ("state_digest", lineage["state_digest"]),
            ("recipe_digest", lineage["recipe_digest"]),
            (
                "predictions_digest",
                _sha(by_role.get("inference_predictions", by_role["predictions"])),
            ),
            ("inputs_digest", _sha(by_role["inputs"])),
        ):
            _graph_digest_equal(receipt.get(key), expected, f"inference_{key}")
    if "selected_recipe" in decoded:
        selected = decoded["selected_recipe"]
        if (
            selected.get("schema") != "carbon.direct-selected-recipe.v1"
            or selected.get("status") != "SELECTED"
            or selected.get("final_evidence") is not False
            or selected.get("used_feedback") is not False
            or selected.get("strategy") != recipe
            or selected.get("strategy_hash") != lineage["recipe_digest"]
            or selected.get("construction_recipe_digest") != lineage["recipe_digest"]
            or selected.get("construction_source_digest") != lineage["graph_digest"]
            or selected.get("source_envelope_digest")
            != observed[role_paths["source"]]["sha256"]
            or selected.get("interface_digest") != challenge["interface_digest"]
            or selected.get("construction_limits_digest")
            != challenge["construction_limits_digest"]
            or selected.get("train_digest") != lineage["train_digest"]
        ):
            raise CustodyRefused("graph_selection")
    if "feedback_digest" in lineage and "feedback" not in decoded:
        raise CustodyRefused("graph_feedback_missing")
    if "feedback" in decoded:
        feedback = decoded["feedback"]
        if "feedback_digest" in lineage:
            _graph_digest_equal(
                _sha(by_role["feedback"]), lineage["feedback_digest"], "feedback"
            )
        worker = feedback.get("worker")
        if (
            feedback.get("schema")
            not in (
                "carbon.battery.direct-practice-feedback.v1",
                # v2 (C13) adds the shared practice_dual block; v1 keeps its meaning.
                "carbon.battery.direct-practice-feedback.v2",
            )
            or feedback.get("provenance") != "BATTERY_PUBLIC_PRACTICE"
            or feedback.get("official_eligible") is not False
            or feedback.get("scientific_qualification") is not False
            or feedback.get("final_exam") is not False
            or feedback.get("challenge") != challenge
            or feedback.get("recipe") != recipe
            or feedback.get("source") != recipe["source"]
            or feedback.get("recipe_digest") != lineage["recipe_digest"]
            or feedback.get("backend")
            != {"image": lineage["image_id"], "kind": "ISOLATED_C03_DIRECT_GRAPH"}
            or type(feedback.get("model")) is not dict
            or feedback["model"].get("sha256") != lineage["state_digest"]
            or type(worker) is not dict
            or worker.get("state_sha256") != lineage["state_digest"]
            or worker.get("build_predictions_sha256") != _sha(by_role["predictions"])
            or worker.get("predictions_sha256")
            != _sha(by_role.get("inference_predictions", by_role["predictions"]))
            or worker.get("provenance") != "BATTERY_DIRECT_GRAPH_PUBLIC_RECONSTRUCTION"
            or (
                "build_operation" in lineage
                and worker.get("operation") != lineage["build_operation"]
            )
            or (
                "inference_operation" in lineage
                and worker.get("inference_operation") != lineage["inference_operation"]
            )
        ):
            raise CustodyRefused("graph_feedback")
    role_records = {
        role: {
            "file": path,
            "codec": roles[role]["codec"],
            "sha256": observed[path]["sha256"],
        }
        for role, path in sorted(role_paths.items())
    }
    return {
        "schema": GRAPH_CUSTODY_SCHEMA_V4,
        "source_schema": lineage["schema"],
        "scope": lineage["scope"],
        "challenge": challenge["id"],
        "challenge_version": challenge["version"],
        "interface_digest": challenge["interface_digest"],
        "train_digest": lineage["train_digest"],
        "source_digest": lineage["graph_digest"],
        "recipe_digest": lineage["recipe_digest"],
        "image_digest": lineage["image_id"],
        "state_digest": lineage["state_digest"],
        "prediction_digest": _sha(by_role["predictions"]),
        "role_manifest_sha256": _sha(manifest_raw),
        "roles": role_records,
        "lineage_sha256": _sha(lineage_raw),
        "original_files": observed,
        "campaign_id": lineage.get("campaign_id"),
        "task_id": lineage.get("task_id"),
        "operations": [
            lineage.get("build_operation"),
            lineage.get("inference_operation"),
        ],
        "evidence_state": {
            "build": (
                "FEEDBACK_BOUND"
                if {"feedback", "fit"} <= set(decoded)
                else "INCOMPLETE"
            ),
            "inference": (
                "RECEIPT_BOUND" if "inference_receipt" in decoded else "INCOMPLETE"
            ),
            "receiver_replay": "NOT_ATTEMPTED",
        },
        "custody_state": "PUBLIC_BYTES_REHASHED",
        "admission_state": "NOT_ADMITTED",
        "score_state": "NOT_COMPUTED",
        "replay_state": "PRODUCER_EVIDENCE_BOUND_RECEIVER_REPLAY_NOT_ATTEMPTED",
        "receiver_ack_state": "RECEIVER_ACK_PENDING",
        "identity_authenticity": "DIGEST_BOUND_UNVERIFIED",
        "official_eligible": False,
    }


BUNDLE_ROLE_SCHEMA_V2 = "carbon.scorelab.public-model-artifact-roles.v2"
GRAPH_ROLE_SCHEMA_V3 = "carbon.scorelab.public-model-artifact-roles.v3"
GRAPH_ROLE_SCHEMA_V4 = "carbon.scorelab.public-model-artifact-roles.v4"
#: v5: a direct graph graded one case at a time (an unmeasured v1 graded
#: receipt), its batched cold query kept as a separate timed receipt, exactly
#: as a bundle's. v3 (a measured batched graded query) stays readable history.
GRAPH_ROLE_SCHEMA_V5 = "carbon.scorelab.public-model-artifact-roles.v5"
BUNDLE_CUSTODY_SCHEMA_V5 = "carbon.scorelab.public-model-custody-receipt.v5"
BUNDLE_STATE_SCHEMA = "carbon.development.bundle-graph-state.v1"
BUNDLE_SCOPE = "PUBLIC_DEVELOPMENT_BUNDLE_MODEL"
_BUNDLE_ROLE_CODECS = {
    "recipe": "json",
    "train": "numeric_npz",
    "fixture": "numeric_npz",
    "state": "bundle_graph_npz",
    "predictions": "json",
    "source": "raw_bytes",
    "environment": "raw_bytes",
    "image": "json",
    "seed": "json",
    "inputs": "numeric_npz",
    "allowlist": "json",
    "build_receipt": "json",
    "inference_receipt": "json",
    "native_predictions": "json",
}
_BUNDLE_CORE_ROLES = frozenset(
    {
        "recipe",
        "train",
        "state",
        "source",
        "environment",
        "image",
    }
)
_GRAPH_ROLE_CODECS = {
    **{
        role: codec
        for role, codec in _BUNDLE_ROLE_CODECS.items()
        if role not in {"environment", "native_predictions"}
    },
    "source": "json",
    "construction_kit": "json",
    "worker_evidence": "json",
    "task_receipt": "raw_bytes",
    "timed_receipt": "json",
    # a self-trust candidate's split-off trust columns (SELF_TRUST H3g R2): present exactly for a trust state
    "sigma": "json",
    # a regrade graded on a receiver's configured graded inference image: that image's identity
    "inference_image": "json",
}
_GRAPH_CORE_ROLES = frozenset(
    {
        "recipe",
        "construction_kit",
        "train",
        "state",
        "source",
        "image",
        "allowlist",
        "build_receipt",
        "worker_evidence",
        "inputs",
        "predictions",
        "inference_receipt",
    }
)
_NATIVE_GRAPH_ROLE_CODECS = {
    "recipe": "json",
    "train": "numeric_npz",
    "state": "bundle_graph_npz",
    "source": "json",
    "inputs": "numeric_npz",
    "predictions": "json",
    "build_receipt": "json",
    "inference_receipt": "json",
    "build_program": "raw_bytes",
    "inference_program": "raw_bytes",
    "inference_recipe": "json",
    "inference_state": "bundle_graph_npz",
}


def _state_archive_bytes(recipe, allowlist) -> int:
    """The state.npz byte bound custody applies: the build's own ceiling (`bundle_graph_state.state_limit`, 64 MiB)
    through allowlist v6. For an uncapped allowlist (owner, 2026-10-21: no model-size cap) the build has no state
    ceiling of its own and the worker's output envelope binds (`worker_resources_for`, the bound the door's retention
    read already uses): custody takes that envelope, up to the retained graph file bound `MAX_GRAPH_FILE_BYTES` of the
    custody inventory this state then enters (live 116, 22 Nov 2026: two Motor 1.8 grades on allowlist v8 refused
    ``npz_archive_size`` here at a fixed 64 MiB, after build and inference had accepted them). A state above that
    file bound is still refused at the record step: widening it changes the retained size per grade (CAPS.md).
    The allowlist resolves as `_bundle_header`'s codec check does (the recipe's registered version when not given);
    unresolvable = the capped bound.
    """
    from carbon.development_session import bundle_graph_state
    from carbon.level4.allowlist import Allowlist
    from carbon.reconstruction.worker.model import worker_resources_for

    try:
        if allowlist is None and recipe is not None:
            from carbon.challenge_kit.served_versions import graph_allowlist_bytes
            from carbon.development_session.construction_recipe import (
                ConstructionRecipe,
            )

            challenge = ConstructionRecipe.from_bytes(recipe).to_dict()["challenge"]
            allowlist = graph_allowlist_bytes(challenge["id"], challenge["version"])
        if allowlist is not None and bundle_graph_state.state_limit(allowlist) is None:
            permitted = (
                allowlist if type(allowlist) is Allowlist else Allowlist(allowlist)
            )
            envelope = worker_resources_for(permitted.version)
            return min(envelope["output_bytes"], MAX_GRAPH_FILE_BYTES)
    except (ValueError, TypeError, KeyError, OverflowError):
        pass
    return bundle_graph_state.MAX_BYTES


def _bundle_header(
    state: bytes, *, graph_source: bool = False, recipe=None, allowlist=None
) -> tuple[dict, dict]:
    """Inspect the producer's inert graph NPZ without loading or executing it."""
    arrays = inspect_numeric_npz(
        state,
        max_bytes=_state_archive_bytes(recipe, allowlist),
        max_member_count=4101 if graph_source else 4098,
        max_directory_bytes=512 * 1024,
        allow_graph_header=True,
    )
    header_descriptor = arrays.get("__header__")
    graph_descriptor = arrays.get("graph")
    if (
        type(header_descriptor) is not dict
        or header_descriptor["dtype"] != "uint8"
        or len(header_descriptor["shape"]) != 1
        or header_descriptor["shape"][0] > 65536
        or type(graph_descriptor) is not dict
        or graph_descriptor["dtype"] != "uint8"
        or len(graph_descriptor["shape"]) != 1
        or graph_descriptor["shape"][0] > 1024 * 1024
    ):
        raise CustodyRefused("bundle_state_members")
    try:
        with zipfile.ZipFile(io.BytesIO(state)) as archive:
            with archive.open("__header__.npy") as stream:
                _npy_header(stream)
                header_raw = stream.read(65537)
            with archive.open("graph.npy") as stream:
                _npy_header(stream)
                graph_raw = stream.read(1024 * 1024 + 1)
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        raise CustodyRefused("bundle_state_members") from exc
    if (
        len(header_raw) != header_descriptor["shape"][0]
        or len(graph_raw) != graph_descriptor["shape"][0]
    ):
        raise CustodyRefused("bundle_state_member_size")
    header = _graph_json(header_raw, "bundle_header")
    source_field = "submission_digest" if graph_source else "bundle_digest"
    source_schema = GRAPH_SOURCE_STATE_SCHEMA if graph_source else BUNDLE_STATE_SCHEMA
    decoded = graph_source and "decoder" in header
    # a self-trust version's ensemble state (SELF_TRUST H3g R1): the ensemble layout plus a `trust` block in the header
    trust = graph_source and header.get("schema") == GRAPH_ENSEMBLE_TRUST_STATE_SCHEMA
    ensemble = trust or (
        graph_source and header.get("schema") == GRAPH_ENSEMBLE_STATE_SCHEMA
    )
    extra_fields = (
        ({"decoder"} if decoded else set())
        | ({"members"} if ensemble else set())
        | ({"trust"} if trust else set())
    )
    count = header.get("parameter_count")
    members = header.get("members", 1)
    # Preserve the existing parameter-array envelope. The ensemble codec's
    # validation path does not allocate empty member lists when count is zero.
    if (
        type(count) is not int
        or not 0 <= count <= 4096
        or type(members) is not int
        or members < 1
        or members * count > 4096
    ):
        raise CustodyRefused("bundle_state_header")
    expected_arrays = {"__header__", "graph"}
    if decoded:
        expected_arrays |= {"decoder_mu", "decoder_sd"}
    if ensemble:
        expected_arrays.add("combine")
        if count:
            expected_arrays |= {
                f"member{member:06d}_parameter{index:04d}"
                for member in range(members)
                for index in range(count)
            }
    else:
        expected_arrays |= {f"parameter{index:04d}" for index in range(count)}
    if (
        set(header)
        != {
            "schema",
            "recipe_digest",
            source_field,
            "train_digest",
            "interface_digest",
            "graph_digest",
            "allowlist_digest",
            "parameter_count",
        }
        | extra_fields
        or header["schema"]
        != (
            GRAPH_ENSEMBLE_TRUST_STATE_SCHEMA
            if trust
            else GRAPH_ENSEMBLE_STATE_SCHEMA if ensemble else source_schema
        )
        or (ensemble and not decoded)
        or set(arrays) != expected_arrays
    ):
        raise CustodyRefused("bundle_state_header")
    for field in (
        "recipe_digest",
        source_field,
        "train_digest",
        "interface_digest",
        "graph_digest",
        "allowlist_digest",
    ):
        _digest(header[field], f"bundle_{field}")
    _graph_digest_equal(_sha(graph_raw), header["graph_digest"], "bundle_graph")
    if trust:
        block = header["trust"]
        if (
            type(block) is not dict
            or set(block) != {"member", "width"}
            or type(block["member"]) is not int
            or block["member"] != 0
            or type(block["width"]) is not int
            or block["width"] < 1
        ):
            raise CustodyRefused("bundle_state_header")
    if decoded:
        decoder = header["decoder"]
        width = decoder.get("width") if type(decoder) is dict else None
        if (
            type(width) is not int
            or width < 1
            or any(
                arrays[name]["shape"] != [width]
                for name in ("decoder_mu", "decoder_sd")
            )
            or (ensemble and arrays["combine"]["shape"] != [members, width])
        ):
            raise CustodyRefused("bundle_state_header")
        # These registered representations contain decoder/combine values,
        # not just descriptors. Reuse their inert codecs; never rebuild or
        # execute the graph, and never duplicate their numeric tolerances.
        from carbon.development_session import (
            physical_graph_state,
            physical_graph_state_v2,
            physical_graph_state_v3,
        )
        from carbon.development_session.construction_recipe import ConstructionRecipe
        from carbon.level4.allowlist import Allowlist

        try:
            bound_recipe = ConstructionRecipe.from_bytes(recipe)
            if allowlist is None:
                # Native local originals predate the retained allowlist role.
                # Only the exact registered Challenge version can supply it.
                from carbon.challenge_kit.served_versions import graph_allowlist_bytes

                challenge = bound_recipe.to_dict()["challenge"]
                allowlist = graph_allowlist_bytes(challenge["id"], challenge["version"])
            permitted = Allowlist(allowlist)
            loader = (
                physical_graph_state_v3.validate
                if trust
                else (
                    physical_graph_state_v2.validate
                    if ensemble
                    else physical_graph_state.load
                )
            )
            loader(state, bound_recipe, permitted)
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            raise CustodyRefused("graph_state_codec") from exc
    return header, arrays


def graph_state_schema(state: bytes, recipe: bytes, allowlist: bytes) -> str:
    """The verified serialization schema of original inert graph bytes."""
    header, _arrays = _bundle_header(
        state, graph_source=True, recipe=recipe, allowlist=allowlist
    )
    return header["schema"]


def _graph_state_source_binding(header, manifest_raw, documents):
    if "decoder" not in header:
        return  # Historical descriptor-only custody remains readable.
    manifest = _graph_json(manifest_raw, "graph_source_manifest")
    slots = manifest.get("documents")
    forward = slots.get("forward") if type(slots) is dict else None
    _digest(forward, "graph_source_forward")
    if forward not in documents:
        raise CustodyRefused("graph_source_forward")
    _graph_digest_equal(header["graph_digest"], forward, "graph_source_forward")


#: Trainer v3's training-curve record (`physical_graph_trainer_v3.curve_block`, DATA D2) that a v3-trainer ensemble's fit
#: receipt carries (`physical_graph_adapter_v2.fit`): a record of the fit, never a score input. A test holds these equal
#: to the trainer's constants (this module imports no trainer).
GRAPH_CURVE_SCHEMA = "carbon.graph-training-curve.v1"
GRAPH_CURVE_POINTS = 256
GRAPH_CURVE_BYTES_MAX = 32 * 1024


def _graph_curve_ok(curve, members):
    """Whether ``curve`` is a closed trainer-v3 curve block for ``members`` members: its schema, a stride >= 1, one main
    series per member and one polish series (or None) per member, each at most `GRAPH_CURVE_POINTS` + 1 values (the
    last step is always kept) of finite numbers or None (a diverged step), the whole within `GRAPH_CURVE_BYTES_MAX`.
    """

    def series(values):
        return (
            type(values) is list
            and len(values) <= GRAPH_CURVE_POINTS + 1
            and all(value is None or _graph_finite_number(value) for value in values)
        )

    if (
        type(curve) is not dict
        or set(curve) != {"schema", "stride", "members", "polish"}
        or curve["schema"] != GRAPH_CURVE_SCHEMA
        or type(curve["stride"]) is not int
        or curve["stride"] < 1
        or type(members) is not int
        or type(curve["members"]) is not list
        or len(curve["members"]) != members
        or type(curve["polish"]) is not list
        or len(curve["polish"]) != members
        or not all(series(values) for values in curve["members"])
        or not all(values is None or series(values) for values in curve["polish"])
    ):
        return False
    try:
        size = len(
            json.dumps(curve, sort_keys=True, separators=(",", ":"), allow_nan=False)
        )
    except (TypeError, ValueError):
        return False
    return size <= GRAPH_CURVE_BYTES_MAX


def _graph_fit_ok(fit, header, recipe_digest):
    if "decoder" not in header:
        return (
            type(fit) is dict
            and 1 <= len(fit) <= 32
            and all(
                type(key) is str
                and re.fullmatch(r"[a-z][a-z0-9_]{0,63}", key) is not None
                and (
                    _graph_finite_number(value)
                    or type(value) is bool
                    or type(value) is str
                    and _SHA.fullmatch(value)
                )
                for key, value in fit.items()
            )
        )
    # The exact receipts emitted by physical_graph_adapter(.v2).fit. These are
    # bound producer declarations, not a scientific acceptance or score.
    trust = header["schema"] == GRAPH_ENSEMBLE_TRUST_STATE_SCHEMA
    ensemble = trust or header["schema"] == GRAPH_ENSEMBLE_STATE_SCHEMA
    # trainer v3's training curve (DATA D2, `_graph_curve_ok`): an ensemble fit MAY carry it, never another layout
    curved = ensemble and type(fit) is dict and "curve" in fit
    fields = (
        {
            "adapter_id",
            "trainer_sha256",
            "steps",
            "train_cases",
            "train_loss",
            "params_sha256",
            "recipe_digest",
        }
        | ({"members", "member_losses"} if ensemble else set())
        | ({"curve"} if curved else set())
        # a trust candidate's fit also records how phase 2 ended and the trust trainer that ran it
        | ({"trust", "trust_trainer_sha256"} if trust else set())
    )
    return (
        type(fit) is dict
        and set(fit) == fields
        and (not curved or _graph_curve_ok(fit["curve"], header["members"]))
        and (
            not trust
            or (
                type(fit["trust"]) is dict
                and set(fit["trust"]) == {"status", "held_out_rows"}
                and fit["trust"]["status"] in ("trained", "no_held_out_rows")
                and type(fit["trust"]["held_out_rows"]) is int
                and fit["trust"]["held_out_rows"] >= 0
                # the status and the count agree: 'no_held_out_rows' exactly when none were held out
                and (fit["trust"]["status"] == "no_held_out_rows")
                == (fit["trust"]["held_out_rows"] == 0)
                and type(fit["trust_trainer_sha256"]) is str
                and _SHA.fullmatch(fit["trust_trainer_sha256"]) is not None
            )
        )
        and type(fit["adapter_id"]) is str
        and bool(fit["adapter_id"])
        and type(fit["train_cases"]) is int
        and fit["train_cases"] > 0
        and _graph_finite_number(fit["train_loss"])
        and (
            type(fit["members"]) is int
            and fit["members"] == header["members"]
            and type(fit["steps"]) is list
            and len(fit["steps"]) == fit["members"]
            and all(type(value) is int and value >= 0 for value in fit["steps"])
            and type(fit["member_losses"]) is list
            and len(fit["member_losses"]) == fit["members"]
            and all(_graph_finite_number(value) for value in fit["member_losses"])
            if ensemble
            else type(fit["steps"]) is int and fit["steps"] >= 0
        )
        and all(
            type(fit[key]) is str and _SHA.fullmatch(fit[key])
            for key in ("trainer_sha256", "params_sha256", "recipe_digest")
        )
        and fit["recipe_digest"] == recipe_digest
    )


def _graph_worker_lane_fields(worker):
    """The optional device declarations written by research_tasks, inert only.

    Retention already checks the GPU image against the admitted receiver's
    lane. Custody binds that original declaration without claiming admission.
    The image role continues to name the separate CPU inference image.
    """
    # exactly retention's rule (`lean_recipe_retention._graph_lane_evidence_ok`, GRAPH_LANE_NOTES): the CPU note
    # 'graph_op_not_gpu_repeatable' comes with its sorted, non-empty op names, and only then (116, 17 Nov)
    from carbon.development_session.graph_gpu_lane import OPS_NOTE

    if "build_device" not in worker:
        if any(
            key in worker for key in ("build_image_id", "gpu_lane_note", "gpu_lane_ops")
        ):
            raise CustodyRefused("graph_worker_lineage")
        return set()
    ops = worker.get("gpu_lane_ops")
    if (worker.get("gpu_lane_note") == OPS_NOTE) != ("gpu_lane_ops" in worker) or (
        ops is not None
        and (
            type(ops) is not list
            or not ops
            or any(type(op) is not str for op in ops)
            or ops != sorted(set(ops))
        )
    ):
        raise CustodyRefused("graph_worker_lineage")
    if worker["build_device"] == "GPU" and "gpu_lane_note" not in worker:
        _digest(worker.get("build_image_id"), "graph_build_image")
        return {"build_device", "build_image_id"}
    if (
        worker["build_device"] == "CPU"
        and "build_image_id" not in worker
        and worker.get("gpu_lane_note")
        in ("graph_gpu_rebuild_not_repeatable", "graph_gpu_attempt_failed", OPS_NOTE)
    ):
        return {"build_device", "gpu_lane_note"} | (
            {"gpu_lane_ops"} if "gpu_lane_ops" in worker else set()
        )
    raise CustodyRefused("graph_worker_lineage")


def _bundle_json(raw: bytes, label: str):
    def refuse_constant(_value):
        raise ValueError("nonfinite JSON constant")

    def finite_float(value):
        parsed = float(value)
        if not math.isfinite(parsed):
            raise ValueError("nonfinite JSON float")
        return parsed

    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result

    try:
        return json.loads(
            raw.decode("utf-8"),
            parse_constant=refuse_constant,
            parse_float=finite_float,
            object_pairs_hook=unique_pairs,
        )
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise CustodyRefused(f"bundle_{label}_json") from exc


def _graph_finite_number(value, *, nonnegative=False):
    if type(value) not in (int, float):
        return False
    try:
        number = float(value)
    except (OverflowError, ValueError):
        return False
    return math.isfinite(number) and (not nonnegative or number >= 0)


def _graph_positive_timing(values):
    if not all(_graph_finite_number(value, nonnegative=True) for value in values):
        return False
    try:
        total = math.fsum(values)
    except (OverflowError, ValueError):
        return False
    return math.isfinite(total) and total > 0


def _graph_prediction_shape(value, shape, dtype):
    if not shape:
        if not _graph_finite_number(value):
            return False
        if dtype.startswith(("int", "uint")):
            bits = int(dtype[4:] if dtype.startswith("uint") else dtype[3:])
            lower = 0 if dtype.startswith("uint") else -(1 << (bits - 1))
            upper = (
                (1 << bits) - 1 if dtype.startswith("uint") else (1 << (bits - 1)) - 1
            )
            return type(value) is int and lower <= value <= upper
        if dtype == "float16":
            magnitude = abs(value)
            return magnitude == 0 or 2**-24 <= magnitude <= 65504
        if dtype == "float32":
            magnitude = abs(value)
            return magnitude == 0 or 2**-149 <= magnitude <= 3.4028234663852886e38
        return True
    return (
        type(value) is list
        and len(value) == shape[0]
        and all(_graph_prediction_shape(item, shape[1:], dtype) for item in value)
    )


def _graph_per_call_ok(value, rows):
    """Absent, or the timed child's single-design seconds: at most one finite
    positive number per covered practice row (the worker's own rule)."""
    if value is None:
        return True
    return (
        type(value) is list
        and len(value) <= rows
        and all(
            type(item) in (int, float) and math.isfinite(item) and item > 0
            for item in value
        )
    )


def _timed_prefix_rows(per_case, measured, full_shape):
    """How many leading practice rows a per-case timed query covers, or None.

    The timed child runs the first `len(example)` practice rows when the
    exported graph's declared batch is smaller than the practice query, so its
    receipt describes that prefix (valV3, 2026-10-27; the receiver's own check
    in `research_tasks` has the same rule). Only the per-case timed receipt may
    say so; a full-size query is the same as no prefix.
    """
    shape = measured.get("input_shape") if type(measured) is dict else None
    if (
        per_case
        and type(shape) is list
        and type(full_shape) is list
        and shape
        and full_shape
        and type(shape[0]) is int
        and 0 < shape[0] <= full_shape[0]
        and shape[1:] == full_shape[1:]
    ):
        return shape[0]
    return None


def _prefix_inputs_digest(inputs_npz, rows):
    """Digest of the worker's serialization of the first `rows` retained inputs."""
    try:
        import numpy as np

        from carbon.development_session.bundle_construction_worker import _tensors

        with np.load(io.BytesIO(inputs_npz), allow_pickle=False) as archive:
            return _sha(_tensors(inputs=np.ascontiguousarray(archive["inputs"][:rows])))
    except Exception as exc:  # any failure is one refusal
        raise CustodyRefused("graph_timed_prefix_inputs") from exc


def _train_codec_matches(role, codec, expected):
    return codec == expected or role == "train" and codec == "raw_bytes"


def _inspect_retained_train(raw, codec, challenge):
    """Keep original Battery gzip identity; decode only its registered bytes."""
    if codec == "numeric_npz":
        return inspect_numeric_npz(raw, max_bytes=MAX_FIXTURE_BYTES)
    if codec != "raw_bytes":
        raise CustodyRefused("train_role_codec")
    from carbon.battery import challenge as battery_challenge

    if (
        challenge["id"] != battery_challenge.CHALLENGE.challenge_id
        or challenge["version"] != battery_challenge.CHALLENGE.version
        or challenge["train_digest"] != "sha256:" + battery_challenge.TRAIN_V1_SHA256
        or _sha(raw) != challenge["train_digest"]
    ):
        raise CustodyRefused("battery_train_identity")
    try:
        from carbon.battery import construction_material

        inputs, targets = construction_material.train_tensors(raw)
    except (ValueError, OSError, EOFError, TypeError, KeyError, ImportError) as exc:
        raise CustodyRefused("battery_train_material") from exc
    return {
        name: {"shape": list(array.shape), "dtype": str(array.dtype)}
        for name, array in (("inputs", inputs), ("targets", targets))
    }


def _validate_native_build(root, build, by_role, observed, state_header):
    """Authenticate native prediction bytes, without asserting export fidelity."""
    if build.get("schema") != "carbon.development.bundle-build.v2":
        if "native_predictions" in by_role:
            raise CustodyRefused("native_predictions_require_build_v2")
        return
    if (
        set(build)
        != {
            "schema",
            "recipe_digest",
            "bundle_digest",
            "train_digest",
            "state_digest",
            "allowlist_digest",
            "framework",
            "example_digest",
            "native_predictions_digest",
            "native_dtype",
            "native_shape",
        }
        or "native_predictions" not in by_role
    ):
        raise CustodyRefused("bundle_native_build_receipt")
    raw = by_role["native_predictions"]
    _graph_digest_equal(
        _sha(raw), build["native_predictions_digest"], "native_predictions"
    )
    _graph_digest_equal(
        build["allowlist_digest"], state_header["allowlist_digest"], "native_allowlist"
    )
    _digest(build["example_digest"], "build_example")
    shape, dtype = build["native_shape"], build["native_dtype"]
    if (
        type(shape) is not list
        or not 1 <= len(shape) <= 16
        or any(type(axis) is not int or axis < 1 for axis in shape)
        or type(dtype) is not str
        or dtype not in _DTYPE_BYTES
        or not dtype.startswith(("float", "int", "uint"))
        or _DTYPE_BYTES[dtype] > 8
        or math.prod(shape) * _DTYPE_BYTES[dtype] > 16 * 1024 * 1024
        or type(build["framework"]) is not str
        or not build["framework"]
        or len(raw) > 16 * 1024 * 1024
    ):
        raise CustodyRefused("bundle_native_prediction_contract")
    prediction = _bundle_json(raw, "native_predictions")
    if not _graph_prediction_shape(prediction, shape, dtype):
        raise CustodyRefused("bundle_native_prediction_shape")
    probes = [
        name
        for name, item in observed.items()
        if item["sha256"] == build["example_digest"]
    ]
    if not probes:
        raise CustodyRefused("bundle_native_example_missing")
    probe = _read_bounded(
        _graph_file(root, probes[0]), MAX_FIXTURE_BYTES, "native_example"
    )
    if _sha(probe) != build["example_digest"]:
        raise CustodyRefused("bundle_native_example_changed")
    arrays = inspect_numeric_npz(probe, max_bytes=MAX_FIXTURE_BYTES)
    if (
        set(arrays) != {"inputs"}
        or not arrays["inputs"]["shape"]
        or arrays["inputs"]["shape"][0] != shape[0]
    ):
        raise CustodyRefused("bundle_native_example_contract")


def _declared_interface_digests(interface_digest):
    """The output interface digests a graph recipe may bind: the version's own, or (self-trust) its derived declaration."""
    from carbon.development_session.construction_recipe import (
        RecipeRefused,
        trust_declaration_digest,
    )

    try:
        return (interface_digest, trust_declaration_digest(interface_digest))
    except RecipeRefused:
        return (interface_digest,)


def _graph_sigma_ok(sigma_raw, predictions_raw, width):
    """A trust candidate's ``sigma.json``: one row of `width` finite numbers per prediction row."""

    def refuse_constant(_value):
        raise ValueError("nonfinite JSON constant")

    try:
        sigma = json.loads(sigma_raw.decode("utf-8"), parse_constant=refuse_constant)
        predictions = json.loads(
            predictions_raw.decode("utf-8"), parse_constant=refuse_constant
        )
    except (UnicodeError, ValueError, RecursionError):
        return False
    return (
        type(sigma) is list
        and type(predictions) is list
        and len(sigma) == len(predictions)
        and all(
            type(row) is list
            and len(row) == width
            and all(_graph_finite_number(value) for value in row)
            for row in sigma
        )
    )


def _prepare_graph_custody_v5(root, manifest_raw, manifest):
    """Bind a measured direct graph without executing its source or state."""
    from carbon.level4 import staging
    from carbon.level4.graph import GraphRefused

    if manifest["source_schema"] not in GRAPH_SOURCE_STATE_SCHEMAS:
        raise CustodyRefused("graph_role_scope")
    per_case = manifest["schema"] == GRAPH_ROLE_SCHEMA_V5
    roles = manifest["roles"]
    if (
        type(roles) is not dict
        or not _GRAPH_CORE_ROLES <= set(roles) <= set(_GRAPH_ROLE_CODECS)
        or (not per_case and "timed_receipt" in roles)
    ):
        raise CustodyRefused("graph_roles")
    role_paths = {}
    for role, declaration in roles.items():
        _exact_keys(declaration, {"file", "codec"}, f"graph_role_{role}")
        if not _train_codec_matches(
            role, declaration["codec"], _GRAPH_ROLE_CODECS[role]
        ):
            raise CustodyRefused("graph_role_codec")
        _graph_file(root, declaration["file"])
        role_paths[role] = declaration["file"]
    if len(set(role_paths.values())) != len(role_paths):
        raise CustodyRefused("graph_role_duplicate_file")
    observed, raw = _graph_rehash_inventory(
        root,
        manifest["retained_files"],
        frozenset(role_paths.values()),
        lineage_name=None,
    )
    by_role = {role: raw[path] for role, path in role_paths.items()}
    recipe = _graph_json(by_role["recipe"], "source_recipe")
    kit = _graph_json(by_role["construction_kit"], "construction_kit")
    challenge = recipe.get("challenge")
    source = recipe.get("source")
    procedure = recipe.get("procedure")
    output = recipe.get("output")
    if (
        set(recipe) != {"schema", "challenge", "source", "procedure", "output"}
        or recipe["schema"] != "carbon.construction-recipe.v1"
        or type(challenge) is not dict
        or set(challenge)
        != {
            "id",
            "version",
            "interface_digest",
            "train_digest",
            "construction_limits_digest",
        }
        or type(challenge["id"]) is not str
        or not challenge["id"]
        or type(challenge["version"]) is not str
        or not challenge["version"]
        or type(source) is not dict
        or set(source) != {"kind", "submission_digest"}
        or source["kind"] != "graph"
        or type(procedure) is not dict
        or set(procedure)
        != {"entrypoint", "configuration", "train_use", "initial_state"}
        or procedure["entrypoint"] is not None
        or procedure["initial_state"] is not None
        or type(procedure["configuration"]) is not dict
        or type(procedure["train_use"]) is not dict
        or type(output) is not dict
        or set(output) != {"format", "interface_digest"}
        or output["format"] != "carbon.numeric-graph.v1"
        or output["interface_digest"]
        not in _declared_interface_digests(challenge["interface_digest"])
        or set(kit)
        != {
            "id",
            "version",
            "train_digest",
            "interface_digest",
            "construction_limits_digest",
        }
        or kit
        != {
            "id": challenge["id"],
            "version": challenge["version"],
            "train_digest": challenge["train_digest"],
            "interface_digest": challenge["interface_digest"],
            "construction_limits_digest": challenge["construction_limits_digest"],
        }
    ):
        raise CustodyRefused("graph_recipe_kit_identity")
    for field in ("train_digest", "interface_digest", "construction_limits_digest"):
        _digest(challenge[field], f"graph_{field}")
    _digest(source["submission_digest"], "graph_submission")
    recipe_canonical = json.dumps(
        recipe,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    if by_role["recipe"] != recipe_canonical:
        raise CustodyRefused("graph_recipe_noncanonical")
    recipe_digest = _sha(recipe_canonical)
    envelope = _graph_json(by_role["source"], "source_envelope")
    try:
        submission_digest, manifest_bytes, documents = staging.from_envelope(envelope)
        canonical_envelope = json.dumps(
            staging.envelope(manifest_bytes, documents),
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (GraphRefused, ValueError, TypeError, UnicodeError) as exc:
        raise CustodyRefused("graph_source_envelope") from exc
    if (
        submission_digest != source["submission_digest"]
        or by_role["source"] != canonical_envelope
    ):
        raise CustodyRefused("graph_source_identity")
    header, state_arrays = _bundle_header(
        by_role["state"],
        graph_source=True,
        recipe=by_role["recipe"],
        allowlist=by_role["allowlist"],
    )
    if header["schema"] != manifest["source_schema"]:
        raise CustodyRefused("graph_role_scope")
    # self-trust (H3g R2): a recipe declares it by its output binding, and exactly then the state is the trust state
    trust = header["schema"] == GRAPH_ENSEMBLE_TRUST_STATE_SCHEMA
    declares = output["interface_digest"] != challenge["interface_digest"]
    if trust != declares or trust != ("sigma" in by_role):
        raise CustodyRefused("graph_trust_declaration")
    _graph_state_source_binding(header, manifest_bytes, documents)
    for value, expected, label in (
        (header["recipe_digest"], recipe_digest, "recipe"),
        (header["submission_digest"], submission_digest, "submission"),
        (header["train_digest"], challenge["train_digest"], "train"),
        (header["train_digest"], _sha(by_role["train"]), "train_bytes"),
        (header["interface_digest"], challenge["interface_digest"], "interface"),
        (header["allowlist_digest"], _sha(by_role["allowlist"]), "allowlist"),
    ):
        _graph_digest_equal(value, expected, label)
    input_arrays = None
    for role in ("train", "inputs", "fixture"):
        if role in by_role:
            arrays = (
                _inspect_retained_train(by_role[role], roles[role]["codec"], challenge)
                if role == "train"
                else inspect_numeric_npz(by_role[role], max_bytes=MAX_FIXTURE_BYTES)
            )
            if role == "inputs" and set(arrays) != {"inputs"}:
                raise CustodyRefused("graph_inputs_members")
            if role == "inputs":
                input_arrays = arrays
    predictions = _bundle_json(by_role["predictions"], "graph_predictions")
    image = _graph_json(by_role["image"], "worker_image")
    image_fields = {
        "image_id",
        "config_digest",
        "source_tree_digest",
        "wheel_digest",
        "lock_digest",
        "base_image_digest",
        "build_recipe_digest",
        "entrypoint_digest",
    }
    if set(image) != image_fields or image["image_id"] != image["config_digest"]:
        raise CustodyRefused("graph_image_identity")
    graded_image = None
    if "inference_image" in by_role:
        graded_image = _graph_json(by_role["inference_image"], "graded_inference_image")
        if (
            set(graded_image) != image_fields
            or any(
                type(graded_image[field]) is not str
                or re.fullmatch(r"sha256:[0-9a-f]{64}", graded_image[field]) is None
                for field in image_fields
            )
            or graded_image["image_id"] != graded_image["config_digest"]
            or graded_image["image_id"] == image["image_id"]
        ):
            raise CustodyRefused("graph_graded_inference_image")
    for field in image_fields:
        _digest(image[field], f"graph_image_{field}")
    build = _graph_json(by_role["build_receipt"], "build_receipt")
    fit = build.get("fit")
    if (
        set(build)
        != {
            "schema",
            "recipe_digest",
            "submission_digest",
            "train_digest",
            "state_digest",
            "allowlist_digest",
            "framework",
            "fit",
        }
        or build["schema"] != "carbon.development.graph-build.v1"
        or build["recipe_digest"] != recipe_digest
        or build["submission_digest"] != submission_digest
        or build["train_digest"] != challenge["train_digest"]
        or build["state_digest"] != _sha(by_role["state"])
        or build["allowlist_digest"] != _sha(by_role["allowlist"])
        or build["framework"] != "jax"
        or not _graph_fit_ok(fit, header, recipe_digest)
    ):
        raise CustodyRefused("graph_build_receipt")
    inference = _graph_json(by_role["inference_receipt"], "inference_receipt")
    timed = None
    if per_case:
        # Graded one case at a time: an unmeasured receipt; timing and shapes
        # come only from the separate timed query, when the task was measured.
        if (
            set(inference)
            != {
                "schema",
                "recipe_digest",
                "state_digest",
                "inputs_digest",
                "predictions_digest",
                *(("sigma_digest", "trust_outputs") if trust else ()),
            }
            or inference["schema"] != "carbon.development.bundle-inference.v1"
            or inference["recipe_digest"] != recipe_digest
            or inference["state_digest"] != _sha(by_role["state"])
            or inference["inputs_digest"] != _sha(by_role["inputs"])
            or inference["predictions_digest"] != _sha(by_role["predictions"])
            or (
                trust
                and (
                    inference["sigma_digest"] != _sha(by_role["sigma"])
                    or type(inference["trust_outputs"]) is not int
                    or inference["trust_outputs"] != header["trust"]["width"]
                    or not _graph_sigma_ok(
                        by_role["sigma"],
                        by_role["predictions"],
                        inference["trust_outputs"],
                    )
                )
            )
        ):
            raise CustodyRefused("graph_per_case_inference_receipt")
        if "timed_receipt" in by_role:
            timed = _graph_json(by_role["timed_receipt"], "timed_receipt")
    measured_receipt = timed if per_case else inference
    measured = None if measured_receipt is None else measured_receipt.get("measurement")
    full_shape = None if input_arrays is None else input_arrays["inputs"]["shape"]
    prefix_rows = _timed_prefix_rows(per_case, measured, full_shape)
    is_prefix = prefix_rows is not None and prefix_rows < full_shape[0]
    # A self-trust candidate's timed query runs its trust split too (`trust_infer`): its receipt names a trust count
    # equal to the graded receipt's and a sigma digest (timing evidence only: that sigma is not retained). Walk 1,
    # 28 Nov 2026: without these keys every finished trust grade was refused.
    timed_trust = (
        ("sigma_digest", "trust_outputs")
        if trust and per_case and measured_receipt is not None
        else ()
    )
    if measured_receipt is not None and (
        set(measured_receipt)
        != {
            "schema",
            "recipe_digest",
            "state_digest",
            "inputs_digest",
            "predictions_digest",
            "measurement",
            *timed_trust,
        }
        or (
            timed_trust
            and (
                type(measured_receipt["trust_outputs"]) is not int
                or measured_receipt["trust_outputs"] != inference["trust_outputs"]
                or type(measured_receipt["sigma_digest"]) is not str
                or re.fullmatch(
                    r"sha256:[0-9a-f]{64}", measured_receipt["sigma_digest"]
                )
                is None
            )
        )
        or measured_receipt["schema"] != "carbon.development.bundle-inference.v2"
        or measured_receipt["recipe_digest"] != recipe_digest
        or measured_receipt["state_digest"] != _sha(by_role["state"])
        or measured_receipt["inputs_digest"]
        != (
            _prefix_inputs_digest(by_role["inputs"], prefix_rows)
            if is_prefix
            else _sha(by_role["inputs"])
        )
        or (
            not per_case
            and measured_receipt["predictions_digest"] != _sha(by_role["predictions"])
        )
        or type(measured) is not dict
        or not {
            "scope",
            "timing_s",
            "input_shape",
            "input_dtype",
            "output_shape",
            "output_dtype",
        }
        <= set(measured)
        <= {
            "scope",
            "timing_s",
            "input_shape",
            "input_dtype",
            "output_shape",
            "output_dtype",
        }
        | ({"per_call_s"} if per_case else set())
        or not _graph_per_call_ok(
            measured.get("per_call_s"),
            full_shape[0] if prefix_rows is None else prefix_rows,
        )
        or measured["scope"]
        != "COLD_SINGLE_WORKER_QUERY_INCLUDES_GRAPH_LOAD_AND_JAX_COMPILE"
        or type(measured["timing_s"]) is not dict
        or set(measured["timing_s"])
        != {"preprocess", "inference", "postprocess", "export"}
        or not _graph_positive_timing(measured["timing_s"].values())
        or any(
            type(measured[field]) is not list
            or not measured[field]
            or len(measured[field]) > 32
            or any(type(n) is not int or n < 1 for n in measured[field])
            for field in ("input_shape", "output_shape")
        )
        or type(measured["input_dtype"]) is not str
        or type(measured["output_dtype"]) is not str
        or measured["output_dtype"]
        not in {
            "float16",
            "float32",
            "float64",
            "int8",
            "int16",
            "int32",
            "int64",
            "uint8",
            "uint16",
            "uint32",
            "uint64",
        }
        or measured["input_dtype"] != input_arrays["inputs"]["dtype"]
        or (measured["input_shape"] != full_shape and prefix_rows is None)
        or not _graph_prediction_shape(
            (
                predictions[:prefix_rows]
                if is_prefix and type(predictions) is list
                else predictions
            ),
            measured["output_shape"],
            measured["output_dtype"],
        )
    ):
        raise CustodyRefused("graph_measured_inference_receipt")
    worker = _graph_json(by_role["worker_evidence"], "worker_evidence")
    worker_fields = (
        {
            "schema",
            "image_id",
            "parent_image_id",
            "inference_image_id",
            "build_operation",
            "inference_operation",
            "build_controls_digest",
            "inference_controls_digest",
            "state_digest",
            "predictions_digest",
            "build_receipt",
            "inference_receipt",
            "submission_digest",
        }
        # v1 carries the graded predictions again as base64; v2 (H2) does not: its predictions role stands
        | (
            {"predictions_raw_base64"}
            if worker.get("schema") != "carbon.direct-private-attempt.graph.v2"
            else set()
        )
        | (
            {"timed_operation", "timed_receipt"}
            | (
                {"timed_controls_digest"}
                if "timed_controls_digest" in worker
                else set()
            )
            if timed is not None
            else set()
        )
        | _graph_worker_lane_fields(worker)
    )
    if timed is not None and (
        worker.get("timed_receipt") != timed
        or type(worker.get("timed_operation")) is not str
        or re.fullmatch(r"operation-[0-9a-f]{64}", worker["timed_operation"]) is None
        or worker["timed_operation"]
        in (worker.get("build_operation"), worker.get("inference_operation"))
    ):
        raise CustodyRefused("graph_worker_timed_query")
    if (
        set(worker) != worker_fields
        or worker["schema"]
        not in (
            "carbon.direct-private-attempt.graph.v1",
            "carbon.direct-private-attempt.graph.v2",
        )
        or any(
            worker[field] != image["image_id"]
            for field in ("image_id", "parent_image_id")
        )
        # The build lineage is the image role's. The inference ran on the build's image, or (a regrade on a receiver's
        # configured `graded_inference_image`, Lead + Validator 17 Nov) on the image the retained ``inference_image``
        # role names, present only when it differs from the build's.
        or worker["inference_image_id"]
        != (image["image_id"] if graded_image is None else graded_image["image_id"])
        or worker["submission_digest"] != submission_digest
        or worker["state_digest"] != _sha(by_role["state"])
        or worker["predictions_digest"] != _sha(by_role["predictions"])
        or worker["build_receipt"] != build
        or worker["inference_receipt"] != inference
        or any(
            type(worker[field]) is not str
            or re.fullmatch(r"operation-[0-9a-f]{64}", worker[field]) is None
            for field in ("build_operation", "inference_operation")
        )
        or worker["build_operation"] == worker["inference_operation"]
    ):
        raise CustodyRefused("graph_worker_lineage")
    for field in ("build_controls_digest", "inference_controls_digest"):
        _digest(worker[field], f"graph_{field}")
    if "timed_controls_digest" in worker:
        _digest(worker["timed_controls_digest"], "graph_timed_controls_digest")
    if worker["schema"] == "carbon.direct-private-attempt.graph.v1":
        try:
            encoded = worker["predictions_raw_base64"].encode("ascii")
            worker_predictions = base64.b64decode(encoded, validate=True)
        except (AttributeError, UnicodeError, ValueError, binascii.Error) as exc:
            raise CustodyRefused("graph_worker_predictions") from exc
        if (
            base64.b64encode(worker_predictions) != encoded
            or worker_predictions != by_role["predictions"]
        ):
            raise CustodyRefused("graph_worker_predictions")
    # v2: the predictions role IS the graded predictions (predictions_digest checked against it above)
    if "seed" in by_role:
        seed = _graph_json(by_role["seed"], "seed")
        if set(seed) != {"seed"} or type(seed["seed"]) is not int or seed["seed"] < 0:
            raise CustodyRefused("graph_seed")
    physics = manifest["physics_contract"]
    if physics is not None:
        _exact_keys(physics, {"version", "definition"}, "graph_physics")
        if (
            type(physics["version"]) is not str
            or not physics["version"]
            or type(physics["definition"]) is not dict
        ):
            raise CustodyRefused("graph_physics")
        physics_digest = _sha(
            json.dumps(
                physics,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
                allow_nan=False,
            ).encode("utf-8")
        )
    else:
        physics_digest = None
    role_records = {
        role: {
            "file": path,
            "codec": roles[role]["codec"],
            "sha256": observed[path]["sha256"],
        }
        for role, path in sorted(role_paths.items())
    }
    return {
        "schema": BUNDLE_CUSTODY_SCHEMA_V5,
        "source_kind": "graph",
        "role_schema": GRAPH_ROLE_SCHEMA_V5 if per_case else GRAPH_ROLE_SCHEMA_V3,
        "source_schema": header["schema"],
        "scope": BUNDLE_SCOPE,
        "challenge": challenge["id"],
        "challenge_version": challenge["version"],
        "interface_digest": challenge["interface_digest"],
        "train_digest": challenge["train_digest"],
        "submission_digest": submission_digest,
        "bundle_digest": None,
        "environment_ref_digest": None,
        "source_digest": _sha(by_role["source"]),
        "environment_digest": None,
        "image_digest": _sha(by_role["image"]),
        "recipe_digest": recipe_digest,
        "state_digest": _sha(by_role["state"]),
        "fixture_digest": _sha(by_role["fixture"]) if "fixture" in by_role else None,
        "fixture_evidence": (
            "BYTE_BOUND_UNVERIFIED" if "fixture" in by_role else "PENDING"
        ),
        "prediction_digest": _sha(by_role["predictions"]),
        "prediction_evidence": "BYTE_BOUND_UNVERIFIED",
        "seed_digest": _sha(by_role["seed"]) if "seed" in by_role else None,
        "seed_provenance": "DECLARED_UNVERIFIED" if "seed" in by_role else "PENDING",
        "physics_contract": {
            "version": physics["version"] if physics else None,
            "definition_digest": physics_digest,
            "authenticity": "DECLARED_UNVERIFIED" if physics else "PENDING",
        },
        "role_manifest_sha256": _sha(manifest_raw),
        "roles": role_records,
        "state_members": {name: state_arrays[name] for name in sorted(state_arrays)},
        "original_files": observed,
        "provenance_state": "TRUSTED_CHALLENGE_AND_PHYSICS_PENDING",
        "custody_state": "PUBLIC_BYTES_REHASHED",
        "admission_state": "NOT_ADMITTED",
        "score_state": "NOT_COMPUTED",
        "receiver_ack_state": "RECEIVER_ACK_PENDING",
        "replay_state": "NOT_ATTEMPTED",
        "official_eligible": False,
    }


def _prepare_native_graph_custody_v5(root, manifest_raw, manifest):
    """Rehash a normal local graph task without inventing worker measurements.

    The installed task retains its original build and inference bytes, but its
    inference receipt is v1 and has no timing. This is custody only: it does
    not turn a local practice result into a measured or admitted model.
    """
    from carbon.level4 import staging
    from carbon.level4.graph import GraphRefused

    if manifest["source_schema"] not in GRAPH_SOURCE_STATE_SCHEMAS:
        raise CustodyRefused("native_graph_source_schema")
    if manifest["physics_contract"] is not None:
        raise CustodyRefused("native_graph_physics_unregistered")
    roles = manifest["roles"]
    if type(roles) is not dict or set(roles) != set(_NATIVE_GRAPH_ROLE_CODECS):
        raise CustodyRefused("native_graph_roles")
    role_paths = {}
    for role, declaration in roles.items():
        _exact_keys(declaration, {"file", "codec"}, f"native_graph_role_{role}")
        if not _train_codec_matches(
            role, declaration["codec"], _NATIVE_GRAPH_ROLE_CODECS[role]
        ):
            raise CustodyRefused("native_graph_role_codec")
        _graph_file(root, declaration["file"])
        role_paths[role] = declaration["file"]
    if len(set(role_paths.values())) != len(role_paths):
        raise CustodyRefused("native_graph_role_duplicate_file")
    observed, raw = _graph_rehash_inventory(
        root,
        manifest["retained_files"],
        frozenset(role_paths.values()),
        lineage_name=None,
    )
    by_role = {role: raw[path] for role, path in role_paths.items()}
    if (
        by_role["recipe"] != by_role["inference_recipe"]
        or by_role["state"] != by_role["inference_state"]
    ):
        raise CustodyRefused("native_graph_build_inference_bytes")

    recipe = _graph_json(by_role["recipe"], "native_recipe")
    challenge = recipe.get("challenge")
    source = recipe.get("source")
    procedure = recipe.get("procedure")
    output = recipe.get("output")
    if (
        set(recipe) != {"schema", "challenge", "source", "procedure", "output"}
        or recipe["schema"] != "carbon.construction-recipe.v1"
        or type(challenge) is not dict
        or set(challenge)
        != {
            "id",
            "version",
            "interface_digest",
            "train_digest",
            "construction_limits_digest",
        }
        or type(challenge["id"]) is not str
        or not challenge["id"]
        or type(challenge["version"]) is not str
        or not challenge["version"]
        or type(source) is not dict
        or set(source) != {"kind", "submission_digest"}
        or source["kind"] != "graph"
        or type(procedure) is not dict
        or set(procedure)
        != {"entrypoint", "configuration", "train_use", "initial_state"}
        or procedure["entrypoint"] is not None
        or procedure["initial_state"] is not None
        or type(procedure["configuration"]) is not dict
        or type(procedure["train_use"]) is not dict
        or type(output) is not dict
        or set(output) != {"format", "interface_digest"}
        or output["format"] != "carbon.numeric-graph.v1"
        or output["interface_digest"] != challenge["interface_digest"]
    ):
        raise CustodyRefused("native_graph_recipe")
    for field in ("interface_digest", "train_digest", "construction_limits_digest"):
        _digest(challenge[field], f"native_graph_{field}")
    _digest(source["submission_digest"], "native_graph_submission")
    recipe_canonical = json.dumps(
        recipe,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    if by_role["recipe"] != recipe_canonical:
        raise CustodyRefused("native_graph_recipe_noncanonical")
    recipe_digest = _sha(recipe_canonical)

    envelope = _graph_json(by_role["source"], "native_source_envelope")
    try:
        submission_digest, manifest_bytes, documents = staging.from_envelope(envelope)
        canonical_envelope = json.dumps(
            staging.envelope(manifest_bytes, documents),
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (GraphRefused, ValueError, TypeError, UnicodeError) as exc:
        raise CustodyRefused("native_graph_source_envelope") from exc
    if (
        submission_digest != source["submission_digest"]
        or by_role["source"] != canonical_envelope
    ):
        raise CustodyRefused("native_graph_source_identity")

    header, state_arrays = _bundle_header(
        by_role["state"], graph_source=True, recipe=by_role["recipe"]
    )
    if header["schema"] != manifest["source_schema"]:
        raise CustodyRefused("native_graph_source_schema")
    _graph_state_source_binding(header, manifest_bytes, documents)
    for value, expected, label in (
        (header["recipe_digest"], recipe_digest, "recipe"),
        (header["submission_digest"], submission_digest, "submission"),
        (header["train_digest"], challenge["train_digest"], "train"),
        (header["train_digest"], _sha(by_role["train"]), "train_bytes"),
        (header["interface_digest"], challenge["interface_digest"], "interface"),
    ):
        _graph_digest_equal(value, expected, label)
    train_arrays = _inspect_retained_train(
        by_role["train"], roles["train"]["codec"], challenge
    )
    input_arrays = inspect_numeric_npz(by_role["inputs"], max_bytes=MAX_FIXTURE_BYTES)
    if not train_arrays or set(input_arrays) != {"inputs"}:
        raise CustodyRefused("native_graph_input_members")
    predictions = _bundle_json(by_role["predictions"], "native_predictions")
    if type(predictions) not in (dict, list) or not predictions:
        raise CustodyRefused("native_graph_predictions")

    build = _graph_json(by_role["build_receipt"], "native_build_receipt")
    if (
        set(build)
        != {
            "schema",
            "recipe_digest",
            "submission_digest",
            "train_digest",
            "state_digest",
            "allowlist_digest",
            "framework",
            "fit",
        }
        or build["schema"] != "carbon.development.graph-build.v1"
        or build["recipe_digest"] != recipe_digest
        or build["submission_digest"] != submission_digest
        or build["train_digest"] != challenge["train_digest"]
        or build["state_digest"] != _sha(by_role["state"])
        or build["framework"] != "jax"
        or type(build["fit"]) is not dict
        or not build["fit"]
        or (
            "decoder" in header
            and not _graph_fit_ok(build["fit"], header, recipe_digest)
        )
    ):
        raise CustodyRefused("native_graph_build_receipt")
    _graph_digest_equal(
        header["allowlist_digest"], build["allowlist_digest"], "allowlist"
    )

    inference = _graph_json(by_role["inference_receipt"], "native_inference_receipt")
    if (
        set(inference)
        != {
            "schema",
            "recipe_digest",
            "state_digest",
            "inputs_digest",
            "predictions_digest",
        }
        or inference["schema"] != "carbon.development.bundle-inference.v1"
        or inference["recipe_digest"] != recipe_digest
        or inference["state_digest"] != _sha(by_role["state"])
        or inference["inputs_digest"] != _sha(by_role["inputs"])
        or inference["predictions_digest"] != _sha(by_role["predictions"])
    ):
        raise CustodyRefused("native_graph_inference_receipt")

    role_records = {
        role: {
            "file": path,
            "codec": roles[role]["codec"],
            "sha256": observed[path]["sha256"],
        }
        for role, path in sorted(role_paths.items())
    }
    return {
        "schema": BUNDLE_CUSTODY_SCHEMA_V5,
        "source_kind": "graph",
        "role_schema": GRAPH_ROLE_SCHEMA_V4,
        "source_schema": header["schema"],
        "scope": BUNDLE_SCOPE,
        "challenge": challenge["id"],
        "challenge_version": challenge["version"],
        "interface_digest": challenge["interface_digest"],
        "train_digest": challenge["train_digest"],
        "submission_digest": submission_digest,
        "bundle_digest": None,
        "environment_ref_digest": None,
        "source_digest": _sha(by_role["source"]),
        "environment_digest": None,
        "image_digest": None,
        "recipe_digest": recipe_digest,
        "state_digest": _sha(by_role["state"]),
        "fixture_digest": None,
        "fixture_evidence": "PENDING",
        "prediction_digest": _sha(by_role["predictions"]),
        "prediction_evidence": "BYTE_BOUND_UNVERIFIED",
        "seed_digest": None,
        "seed_provenance": "PENDING",
        "physics_contract": {
            "version": None,
            "definition_digest": None,
            "authenticity": "PENDING",
        },
        "role_manifest_sha256": _sha(manifest_raw),
        "roles": role_records,
        "state_members": {name: state_arrays[name] for name in sorted(state_arrays)},
        "original_files": observed,
        "provenance_state": "LOCAL_UNBOUND",
        "measurement_state": "NOT_MEASURED",
        "custody_state": "PUBLIC_BYTES_REHASHED",
        "admission_state": "NOT_ADMITTED",
        "score_state": "NOT_COMPUTED",
        "receiver_ack_state": "RECEIVER_ACK_PENDING",
        "replay_state": "NOT_ATTEMPTED",
        "official_eligible": False,
    }


def prepare_custody_v5(artifact_root: Path, role_manifest_path: Path) -> dict:
    """Index original common-bundle bytes; official physics and replay stay pending."""
    root = _artifact_root(artifact_root)
    manifest_file = Path(role_manifest_path)
    if manifest_file.is_symlink() or not manifest_file.is_file():
        raise CustodyRefused("bundle_role_manifest_file")
    manifest_raw = _read_bounded(manifest_file, MAX_MANIFEST_BYTES, "bundle_roles")
    manifest = _graph_json(manifest_raw, "bundle_roles")
    _exact_keys(
        manifest,
        {
            "schema",
            "scope",
            "source_schema",
            "roles",
            "retained_files",
            "physics_contract",
        },
        "bundle_roles",
    )
    if manifest["scope"] != BUNDLE_SCOPE:
        raise CustodyRefused("bundle_role_scope")
    if manifest["schema"] == GRAPH_ROLE_SCHEMA_V4:
        return _prepare_native_graph_custody_v5(root, manifest_raw, manifest)
    if manifest["schema"] in (GRAPH_ROLE_SCHEMA_V3, GRAPH_ROLE_SCHEMA_V5):
        return _prepare_graph_custody_v5(root, manifest_raw, manifest)
    if (
        manifest["schema"] != BUNDLE_ROLE_SCHEMA_V2
        or manifest["source_schema"] != BUNDLE_STATE_SCHEMA
    ):
        raise CustodyRefused("bundle_role_scope")
    roles = manifest["roles"]
    if type(roles) is not dict or not _BUNDLE_CORE_ROLES <= set(roles) <= set(
        _BUNDLE_ROLE_CODECS
    ):
        raise CustodyRefused("bundle_roles")
    if "native_predictions" in roles and "build_receipt" not in roles:
        raise CustodyRefused("native_predictions_require_build_v2")
    role_paths = {}
    for role, declaration in roles.items():
        _exact_keys(declaration, {"file", "codec"}, f"bundle_role_{role}")
        if not _train_codec_matches(
            role, declaration["codec"], _BUNDLE_ROLE_CODECS[role]
        ):
            raise CustodyRefused("bundle_role_codec")
        _graph_file(root, declaration["file"])
        role_paths[role] = declaration["file"]
    if len(set(role_paths.values())) != len(role_paths):
        raise CustodyRefused("bundle_role_duplicate_file")
    observed, raw = _graph_rehash_inventory(
        root,
        manifest["retained_files"],
        frozenset(role_paths.values()),
        lineage_name=None,
        native_prediction_path=role_paths.get("native_predictions"),
    )
    by_role = {role: raw[path] for role, path in role_paths.items()}
    recipe = _graph_json(by_role["recipe"], "bundle_recipe")
    challenge = recipe.get("challenge")
    source = recipe.get("source")
    if (
        recipe.get("schema") != "carbon.construction-recipe.v1"
        or type(challenge) is not dict
        or set(challenge)
        != {
            "id",
            "version",
            "interface_digest",
            "train_digest",
            "construction_limits_digest",
        }
        or type(challenge["id"]) is not str
        or not challenge["id"]
        or type(challenge["version"]) is not str
        or not challenge["version"]
        or type(source) is not dict
        or source.get("kind") != "bundle"
        or type(source.get("bundle_ref")) is not dict
        or source["bundle_ref"].get("schema") != "carbon.library-bundle-ref.v1"
    ):
        raise CustodyRefused("bundle_recipe_identity")
    for field in ("interface_digest", "train_digest", "construction_limits_digest"):
        _digest(challenge[field], f"bundle_{field}")
    bundle_ref = source["bundle_ref"]
    for field in ("bundle_digest", "environment_digest"):
        _digest(bundle_ref.get(field), f"bundle_{field}")
    recipe_digest = _sha(
        json.dumps(
            recipe,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    )
    header, state_arrays = _bundle_header(by_role["state"])
    for value, expected, label in (
        (header["recipe_digest"], recipe_digest, "recipe"),
        (header["bundle_digest"], bundle_ref["bundle_digest"], "bundle"),
        (header["train_digest"], challenge["train_digest"], "train"),
        (header["train_digest"], _sha(by_role["train"]), "train_bytes"),
        (header["interface_digest"], challenge["interface_digest"], "interface"),
    ):
        _graph_digest_equal(value, expected, label)
    _digest(header["allowlist_digest"], "allowlist")
    if "allowlist" in by_role:
        _graph_digest_equal(
            _sha(by_role["allowlist"]), header["allowlist_digest"], "allowlist_bytes"
        )
    for role in ("train", "fixture", "inputs"):
        if role in by_role:
            if role == "train":
                _inspect_retained_train(by_role[role], roles[role]["codec"], challenge)
            else:
                inspect_numeric_npz(by_role[role], max_bytes=MAX_FIXTURE_BYTES)
    for role in ("predictions", "image", "seed", "build_receipt", "inference_receipt"):
        if role in by_role:
            decoded = _bundle_json(by_role[role], role)
            if (
                role in {"image", "seed", "build_receipt", "inference_receipt"}
                and type(decoded) is not dict
            ):
                raise CustodyRefused(f"bundle_{role}_object")
            if role == "seed" and (
                type(decoded) is not dict
                or type(decoded.get("seed")) is not int
                or decoded["seed"] < 0
            ):
                raise CustodyRefused("bundle_seed")
            if role == "predictions" and type(decoded) not in (list, dict):
                raise CustodyRefused("bundle_predictions")
            if role == "build_receipt" and (
                decoded.get("schema")
                not in (
                    "carbon.development.bundle-build.v1",
                    "carbon.development.bundle-build.v2",
                )
                or decoded.get("recipe_digest") != recipe_digest
                or decoded.get("state_digest") != _sha(by_role["state"])
                or decoded.get("train_digest") != challenge["train_digest"]
                or decoded.get("bundle_digest") != bundle_ref["bundle_digest"]
            ):
                raise CustodyRefused("bundle_build_receipt")
            if role == "build_receipt":
                _validate_native_build(root, decoded, by_role, observed, header)
            if role == "inference_receipt" and (
                "predictions" not in by_role
                or decoded.get("schema") != "carbon.development.bundle-inference.v1"
                or decoded.get("recipe_digest") != recipe_digest
                or decoded.get("state_digest") != _sha(by_role["state"])
                or decoded.get("predictions_digest") != _sha(by_role["predictions"])
                or (
                    "inputs" in by_role
                    and decoded.get("inputs_digest") != _sha(by_role["inputs"])
                )
            ):
                raise CustodyRefused("bundle_inference_receipt")
    physics = manifest["physics_contract"]
    if physics is not None:
        _exact_keys(physics, {"version", "definition"}, "bundle_physics")
        if (
            type(physics["version"]) is not str
            or not physics["version"]
            or type(physics["definition"]) is not dict
        ):
            raise CustodyRefused("bundle_physics")
        physics_digest = _sha(
            json.dumps(
                physics,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
                allow_nan=False,
            ).encode("utf-8")
        )
    else:
        physics_digest = None
    role_records = {
        role: {
            "file": path,
            "codec": roles[role]["codec"],
            "sha256": observed[path]["sha256"],
        }
        for role, path in sorted(role_paths.items())
    }
    return {
        "schema": BUNDLE_CUSTODY_SCHEMA_V5,
        "source_schema": BUNDLE_STATE_SCHEMA,
        "scope": BUNDLE_SCOPE,
        "challenge": challenge["id"],
        "challenge_version": challenge["version"],
        "interface_digest": challenge["interface_digest"],
        "train_digest": challenge["train_digest"],
        "bundle_digest": bundle_ref["bundle_digest"],
        "environment_ref_digest": bundle_ref["environment_digest"],
        "source_digest": _sha(by_role["source"]),
        "environment_digest": _sha(by_role["environment"]),
        "image_digest": _sha(by_role["image"]),
        "recipe_digest": recipe_digest,
        "state_digest": _sha(by_role["state"]),
        "fixture_digest": _sha(by_role["fixture"]) if "fixture" in by_role else None,
        "fixture_evidence": (
            "BYTE_BOUND_UNVERIFIED" if "fixture" in by_role else "PENDING"
        ),
        "prediction_digest": (
            _sha(by_role["predictions"]) if "predictions" in by_role else None
        ),
        "prediction_evidence": (
            "BYTE_BOUND_UNVERIFIED" if "predictions" in by_role else "PENDING"
        ),
        "seed_digest": _sha(by_role["seed"]) if "seed" in by_role else None,
        "seed_provenance": "DECLARED_UNVERIFIED" if "seed" in by_role else "PENDING",
        "physics_contract": {
            "version": physics["version"] if physics else None,
            "definition_digest": physics_digest,
            "authenticity": "DECLARED_UNVERIFIED" if physics else "PENDING",
        },
        "role_manifest_sha256": _sha(manifest_raw),
        "roles": role_records,
        "state_members": {name: state_arrays[name] for name in sorted(state_arrays)},
        "original_files": observed,
        "provenance_state": "TRUSTED_CHALLENGE_AND_PHYSICS_PENDING",
        "custody_state": "PUBLIC_BYTES_REHASHED",
        "admission_state": "NOT_ADMITTED",
        "score_state": "NOT_COMPUTED",
        "receiver_ack_state": "RECEIVER_ACK_PENDING",
        "replay_state": (
            "NOT_ATTEMPTED"
            if {"fixture", "predictions"} <= set(by_role)
            else "UNAVAILABLE_PENDING_FIXTURE_OR_PREDICTIONS"
        ),
        "official_eligible": False,
    }


def _validate_manifest(manifest):
    _exact_keys(
        manifest,
        {
            "schema",
            "mode",
            "legacy_binding",
            "challenge",
            "challenge_version",
            "interface_digest",
            "interface_authority_verified",
            "serving_verified",
            "official_eligible",
            "stage",
            "state_codec",
            "fixture",
            "state",
            "recipe",
            "lineage",
            "producer_prediction",
            "receiver_ack",
        },
        "manifest",
    )
    if (
        manifest["schema"] != SCHEMA
        or manifest["mode"] != MODE
        or manifest["legacy_binding"] != LEGACY_BINDING
        or manifest["challenge"] is not None
        or manifest["challenge_version"] is not None
        or manifest["interface_digest"] is not None
        or manifest["interface_authority_verified"] is not False
        or manifest["serving_verified"] is not False
        or manifest["official_eligible"] is not False
        or manifest["state_codec"] != CODEC
        or type(manifest["stage"]) is not str
        or manifest["stage"] not in {"CONSTRUCT_FIT", "STATE_REPLAY"}
    ):
        raise CustodyRefused("unbound_scope")

    fixture = manifest["fixture"]
    _exact_keys(
        fixture,
        {
            "schema",
            "file",
            "prediction_file",
            "prediction_array",
            "inputs",
            "outputs",
            "state_arrays",
            "expected_prediction",
            "file_digest",
            "descriptor_digest",
        },
        "fixture",
    )
    if (
        fixture["schema"] != FIXTURE_SCHEMA
        or type(fixture["file"]) is not str
        or not _FILE.fullmatch(fixture["file"])
    ):
        raise CustodyRefused("fixture_identity")
    _digest(fixture["file_digest"], "fixture_file")
    _digest(fixture["descriptor_digest"], "fixture_descriptor")
    inputs = _array_map(
        fixture["inputs"],
        label="fixture_input",
        max_arrays=16,
        max_bytes=MAX_FIXTURE_BYTES,
    )
    outputs = _array_map(
        fixture["outputs"],
        label="fixture_output",
        max_arrays=16,
        max_bytes=MAX_FIXTURE_BYTES,
    )
    state_arrays = _array_map(
        fixture["state_arrays"],
        label="fixture_state",
        max_arrays=128,
        max_bytes=MAX_STATE_BYTES,
    )
    if (
        type(fixture["prediction_file"]) is not str
        or not _FILE.fullmatch(fixture["prediction_file"])
        or type(fixture["prediction_array"]) is not str
        or not _ARRAY.fullmatch(fixture["prediction_array"])
        or set(inputs) & set(outputs)
        or fixture["prediction_array"] not in outputs
    ):
        raise CustodyRefused("fixture_input_output_roles")
    expected = fixture["expected_prediction"]
    if expected is not None:
        _exact_keys(
            expected,
            {"array", "encoding", "sha256", "file_digest"},
            "expected_prediction",
        )
        if (
            expected["array"] != fixture["prediction_array"]
            or expected["encoding"] != "C_CONTIGUOUS_RAW_V1"
        ):
            raise CustodyRefused("expected_prediction_identity")
        _digest(expected["sha256"], "expected_prediction_raw")
        _digest(expected["file_digest"], "expected_prediction_file")
    if manifest["stage"] == "STATE_REPLAY" and expected is None:
        raise CustodyRefused("replay_expected_prediction_required")
    state = manifest["state"]
    if manifest["stage"] == "CONSTRUCT_FIT":
        _exact_keys(state, {"file", "file_digest", "arrays"}, "state")
        if (
            state["file"] is not None
            or state["file_digest"] is not None
            or state["arrays"] is not None
        ):
            raise CustodyRefused("fit_state_must_be_absent")
        if manifest["producer_prediction"] is not None:
            raise CustodyRefused("fit_prediction_must_be_absent")
        if fixture["expected_prediction"] is not None:
            raise CustodyRefused("fit_fixture_prediction_must_be_absent")
    else:
        _exact_keys(state, {"file", "file_digest", "arrays"}, "state")
        if type(state["file"]) is not str or not _FILE.fullmatch(state["file"]):
            raise CustodyRefused("replay_state_required")
        _digest(state["file_digest"], "state_file")
        state_arrays_observed = _array_map(
            state["arrays"], label="state", max_arrays=128, max_bytes=MAX_STATE_BYTES
        )
        if state_arrays_observed != state_arrays:
            raise CustodyRefused("state_descriptor_differs_from_fixture")
        prediction = manifest["producer_prediction"]
        _exact_keys(
            prediction,
            {"file", "array", "encoding", "file_digest", "raw_sha256"},
            "producer_prediction",
        )
        if (
            type(prediction["file"]) is not str
            or not _FILE.fullmatch(prediction["file"])
            or type(prediction["array"]) is not str
            or not _ARRAY.fullmatch(prediction["array"])
            or prediction["encoding"] != "C_CONTIGUOUS_RAW_V1"
        ):
            raise CustodyRefused("prediction_identity")
        _digest(prediction["file_digest"], "prediction_file")
        _digest(prediction["raw_sha256"], "prediction_raw")

    recipe = manifest["recipe"]
    _exact_keys(
        recipe, {"constructor_module", "constructor_name", "recipe_digest"}, "recipe"
    )
    if any(
        type(recipe[key]) is not str or not _IDENT.fullmatch(recipe[key])
        for key in ("constructor_module", "constructor_name")
    ):
        raise CustodyRefused("recipe_identifier")
    _digest(recipe["recipe_digest"], "recipe")
    lineage = manifest["lineage"]
    _exact_keys(
        lineage,
        {
            "source_digest",
            "bundle_digest",
            "environment_digest",
            "image_digest",
            "producer_receipt_digest",
        },
        "lineage",
    )
    for key, value in lineage.items():
        _digest(value, "lineage_" + key)
    ack = manifest["receiver_ack"]
    _exact_keys(ack, {"state", "receipt_file", "receipt_digest"}, "receiver_ack")
    if type(ack["state"]) is not str or ack["state"] not in {
        "PENDING",
        "RECORDED_UNVERIFIED",
    }:
        raise CustodyRefused("receiver_ack_state")
    if ack["state"] == "PENDING" and (
        ack["receipt_file"] is not None or ack["receipt_digest"] is not None
    ):
        raise CustodyRefused("pending_ack_has_receipt")
    if ack["state"] == "RECORDED_UNVERIFIED" and (
        type(ack["receipt_file"]) is not str
        or not _JSON_FILE.fullmatch(ack["receipt_file"])
    ):
        raise CustodyRefused("ack_receipt_required")
    if ack["state"] == "RECORDED_UNVERIFIED":
        if manifest["stage"] != "STATE_REPLAY":
            raise CustodyRefused("fit_cannot_have_receiver_ack")
        _digest(ack["receipt_digest"], "ack_receipt")
    if manifest["stage"] == "STATE_REPLAY" and state["file"] in {
        fixture["file"],
        fixture["prediction_file"],
    }:
        raise CustodyRefused("state_fixture_files_must_be_distinct")
    return inputs, outputs, state_arrays


def prepare_custody(artifact_root: Path, manifest: dict) -> dict:
    """Rehash exact public files and return a custody receipt, without running a model."""
    artifact_root = _artifact_root(artifact_root)
    inputs, outputs, state_arrays = _validate_manifest(manifest)
    fixture = manifest["fixture"]
    fixture_path = _safe_file(artifact_root, fixture["file"])
    fixture_bytes = _read_bounded(fixture_path, MAX_FIXTURE_BYTES, "fixture")
    if _sha(fixture_bytes) != fixture["file_digest"]:
        raise CustodyRefused("fixture_file_digest")
    # Descriptor hash excludes its own digest and is canonical JSON as in e82.
    descriptor = {
        key: fixture[key]
        for key in (
            "schema",
            "file",
            "prediction_file",
            "prediction_array",
            "inputs",
            "outputs",
            "state_arrays",
            "expected_prediction",
        )
    }
    if (
        _sha(json.dumps(descriptor, sort_keys=True, separators=(",", ":")).encode())
        != fixture["descriptor_digest"]
    ):
        raise CustodyRefused("fixture_descriptor_digest")
    expected = fixture["expected_prediction"]
    fixture_arrays = (
        inputs | outputs
        if expected is not None and fixture["prediction_file"] == fixture["file"]
        else inputs
    )
    validate_numeric_npz(fixture_bytes, fixture_arrays, max_bytes=MAX_FIXTURE_BYTES)

    if expected is not None:
        prediction_path = _safe_file(artifact_root, fixture["prediction_file"])
        prediction_bytes = _read_bounded(
            prediction_path, MAX_FIXTURE_BYTES, "fixture_prediction"
        )
        if _sha(prediction_bytes) != expected["file_digest"]:
            raise CustodyRefused("fixture_prediction_file_digest")
        if fixture["prediction_file"] != fixture["file"]:
            prediction_observed = validate_numeric_npz(
                prediction_bytes, outputs, max_bytes=MAX_FIXTURE_BYTES
            )
        else:
            prediction_observed = validate_numeric_npz(
                prediction_bytes, inputs | outputs, max_bytes=MAX_FIXTURE_BYTES
            )
        if prediction_observed[expected["array"]] != expected["sha256"]:
            raise CustodyRefused("fixture_prediction_raw_digest")

    state = manifest["state"]
    state_digest = None
    if manifest["stage"] == "STATE_REPLAY":
        state_path = _safe_file(artifact_root, state["file"])
        state_bytes = _read_bounded(state_path, MAX_STATE_BYTES, "state")
        if _sha(state_bytes) != state["file_digest"]:
            raise CustodyRefused("state_file_digest")
        validate_numeric_npz(state_bytes, state_arrays, max_bytes=MAX_STATE_BYTES)
        state_digest = _sha(state_bytes)
        prediction = manifest["producer_prediction"]
        if (
            prediction["file"] != fixture["prediction_file"]
            or prediction["array"] != fixture["prediction_array"]
            or prediction["encoding"] != fixture["expected_prediction"]["encoding"]
            or prediction["file_digest"]
            != fixture["expected_prediction"]["file_digest"]
            or prediction["raw_sha256"] != fixture["expected_prediction"]["sha256"]
        ):
            raise CustodyRefused("producer_prediction_not_fixture_bound")

    ack = manifest["receiver_ack"]
    if ack["state"] == "RECORDED_UNVERIFIED":
        ack_path = _safe_file(artifact_root, ack["receipt_file"], json_file=True)
        ack_bytes = _read_bounded(ack_path, MAX_MANIFEST_BYTES, "ack_receipt")
        if _sha(ack_bytes) != ack["receipt_digest"]:
            raise CustodyRefused("ack_receipt_digest")
        ack_doc = _parse_json(ack_bytes, "ack_receipt")
        _exact_keys(
            ack_doc,
            {
                "schema",
                "mode",
                "stage",
                "challenge",
                "fixture_file_digest",
                "state_file_digest",
                "prediction_raw_sha256",
                "receiver_result",
                "receiver_identity",
                "verified_prediction_file_digest",
                "verified_prediction_raw_sha256",
                "source_digest",
                "bundle_digest",
                "environment_digest",
                "image_digest",
            },
            "ack_receipt",
        )
        expected_ack = {
            "schema": "carbon.scorelab.public-unbound-receiver-ack.v1",
            "mode": MODE,
            "stage": "STATE_REPLAY",
            "challenge": None,
            "fixture_file_digest": fixture["file_digest"],
            "state_file_digest": state["file_digest"],
            "prediction_raw_sha256": fixture["expected_prediction"]["sha256"],
            "source_digest": manifest["lineage"]["source_digest"],
            "bundle_digest": manifest["lineage"]["bundle_digest"],
            "environment_digest": manifest["lineage"]["environment_digest"],
            "image_digest": manifest["lineage"]["image_digest"],
        }
        if any(ack_doc.get(key) != value for key, value in expected_ack.items()):
            raise CustodyRefused("ack_receipt_binding")
        if type(ack_doc["receiver_identity"]) is not str or not _IDENT.fullmatch(
            ack_doc["receiver_identity"]
        ):
            raise CustodyRefused("ack_receiver_identity")
        if ack_doc["receiver_result"] != "REPLAY_VERIFIED":
            raise CustodyRefused("ack_receiver_result")
        _digest(ack_doc["verified_prediction_file_digest"], "ack_output_file")
        if (
            ack_doc["verified_prediction_raw_sha256"]
            != fixture["expected_prediction"]["sha256"]
        ):
            raise CustodyRefused("ack_output_prediction_mismatch")

    receiver_state = manifest["receiver_ack"]["state"]
    return {
        "schema": "carbon.scorelab.public-unbound-custody-receipt.v1",
        "mode": MODE,
        "legacy_binding": LEGACY_BINDING,
        "challenge": None,
        "challenge_version": None,
        "declared_interface_digest": None,
        "interface_authority_verified": False,
        "serving_verified": False,
        "official_eligible": False,
        "stage": manifest["stage"],
        "state_codec": CODEC,
        "fixture_file_digest": fixture["file_digest"],
        "fixture_descriptor_digest": fixture["descriptor_digest"],
        "native_state_digest": state_digest,
        "producer_prediction_file_digest": (
            fixture["expected_prediction"]["file_digest"]
            if fixture["expected_prediction"]
            else None
        ),
        "producer_prediction_raw_sha256": (
            fixture["expected_prediction"]["sha256"]
            if fixture["expected_prediction"]
            else None
        ),
        "recipe_digest": manifest["recipe"]["recipe_digest"],
        "lineage": dict(manifest["lineage"]),
        "custody_state": "PUBLIC_BYTES_REHASHED",
        "producer_identity_verification": "PRODUCT_HOST_RECEIPT_REQUIRED",
        "lineage_assertion_status": "PRODUCER_DECLARED_NOT_HOST_VERIFIED",
        "replay_state": "PENDING_EXTERNAL_RECEIVER",
        "receiver_ack_state": (
            "RECEIVER_ACK_PENDING"
            if receiver_state == "PENDING"
            else "RECEIVER_ACK_RECORDED_UNVERIFIED"
        ),
        "receiver_ack_authenticity": "NOT_VERIFIED_BY_THIS_TOOL",
    }


def _parse_json(raw: bytes, label: str):
    try:
        return json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CustodyRefused(f"{label}_json") from exc


def _load_json(path, *, label="manifest"):
    raw = _read_bounded(Path(path), MAX_MANIFEST_BYTES, label)
    return raw, _parse_json(raw, label)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prepare = sub.add_parser(
        "prepare", help="rehash a closed public unbound artifact set"
    )
    prepare.add_argument("--manifest", type=Path, required=True)
    prepare.add_argument("--artifacts", type=Path, required=True)
    prepare.add_argument("--out", type=Path, required=True)
    prepare_v2 = sub.add_parser(
        "prepare-v2",
        help="rehash a role-aware public unbound v2 artifact set",
    )
    prepare_v2.add_argument("--manifest", type=Path, required=True)
    prepare_v2.add_argument("--artifacts", type=Path, required=True)
    prepare_v2.add_argument("--out", type=Path, required=True)
    prepare_bundle = sub.add_parser(
        "prepare-bundle-v5",
        help="rehash inert common-bundle original bytes; score provenance stays pending",
    )
    prepare_bundle.add_argument("--roles", type=Path, required=True)
    prepare_bundle.add_argument("--artifacts", type=Path, required=True)
    prepare_bundle.add_argument("--out", type=Path, required=True)
    jno = sub.add_parser(
        "prepare-jno-r2",
        help="validate retained public jNO R2 bytes and prepare custody",
    )
    jno.add_argument("--artifacts", type=Path, required=True)
    jno.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.out.exists():
        parser.error("output already exists; custody receipts are immutable")
    if args.command == "prepare-bundle-v5" and args.out.resolve().is_relative_to(
        args.artifacts.resolve()
    ):
        parser.error("bundle custody receipt must be outside original artifacts")
    if args.command == "prepare-jno-r2":
        manifest = manifest_from_jno_r2(args.artifacts)
        receipt = prepare_custody(args.artifacts, manifest)
    elif args.command == "prepare-v2":
        _, manifest = _load_json(args.manifest)
        receipt = prepare_custody_v2(args.artifacts, manifest)
    elif args.command == "prepare-bundle-v5":
        receipt = prepare_custody_v5(args.artifacts, args.roles)
    else:
        _, manifest = _load_json(args.manifest)
        receipt = prepare_custody(args.artifacts, manifest)
    raw = (
        json.dumps(receipt, sort_keys=True, indent=2, allow_nan=False) + "\n"
    ).encode()
    with args.out.open("xb") as stream:
        stream.write(raw)
        stream.flush()
    print(json.dumps({"status": "PUBLIC_BYTES_REHASHED", "receipt_sha256": _sha(raw)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
