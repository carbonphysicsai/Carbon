"""Pinned numeric transport for existing public Motor and Cooling TRAIN records.

The native JSONL remains the source of truth. These DEVELOPMENT-only NPZ files
make the same rows usable by the normal, non-Battery construction tensor codec;
they do not define a loss, a reference exam, or scientific qualification.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import zipfile
from pathlib import Path

import numpy as np

from carbon.challenge_registry import code_served
from carbon.cold_plate import challenge as cooling
from carbon.cold_plate import domain as cooling_domain
from carbon.motor import challenge as motor
from carbon.motor import domain as motor_domain

from . import version_registry

_DATA = Path(__file__).with_name("data")
_SCHEMA = "carbon.physical-public-train.provenance.v1"
_SCOPE = "PUBLIC_DEVELOPMENT_ONLY"
_INPUT_UNITS = {
    motor.CHALLENGE.challenge_id: (
        "millimetre",
        "dimensionless",
        "millimetre",
        "degree",
        "millimetre",
        "millimetre",
        "ampere_per_square_millimetre",
        "degree",
    ),
    cooling.CHALLENGE.challenge_id: (
        "millimetre",
        "millimetre",
        "millimetre",
        "litre_per_minute_per_kilowatt",
        "celsius",
        "watt",
        "dimensionless",
        "millimetre",
        "millimetre",
    ),
}
_SOURCE_SCHEMAS = {
    motor.CHALLENGE.challenge_id: "carbon.motor.reference-record.v1",
    cooling.CHALLENGE.challenge_id: "carbon.cold-plate.reference-record.v1",
}
_ARTIFACTS = {
    motor.CHALLENGE.challenge_id: (
        "motor-dev-train-150-v1.npz",
        "motor-dev-train-150-v1.provenance.json",
    ),
    cooling.CHALLENGE.challenge_id: (
        "cooling-dev-train-400-v1.npz",
        "cooling-dev-train-400-v1.provenance.json",
    ),
}
_PINNED = {
    motor.CHALLENGE.challenge_id: (
        "5d27220b8b0c0ccddd013299183118cdce61f205057fe99bceb95c1f52173361",
        "41f5b570f86f9274b83e89cd7527fa00e46ecfec7ceb6fe72a097e2a2fd115fc",
    ),
    cooling.CHALLENGE.challenge_id: (
        "b8d7839dcbfc777aa8b506a18bb9fc9b216786cb0d3533df18e6fb76ca4ec3bf",
        "47bddd23a1015cf38c1cfbdab393ff2db5289b9879c78406f223392cd55daefb",
    ),
}


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _canonical(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def _pairs(items):
    result = {}
    for name, value in items:
        if name in result:
            raise ValueError("duplicate public TRAIN key")
        result[name] = value
    return result


def _nonfinite(value):
    raise ValueError("nonfinite public TRAIN token: " + value)


def _number(value: object) -> float:
    if type(value) not in (int, float):
        raise ValueError("finite numeric public TRAIN value required")
    try:
        converted = float(value)
    except (OverflowError, ValueError) as error:
        raise ValueError("finite float64 public TRAIN value required") from error
    if not math.isfinite(converted):
        raise ValueError("finite float64 public TRAIN value required")
    return converted


def _source(challenge_id: str):
    if challenge_id == motor.CHALLENGE.challenge_id:
        return motor, motor_domain, motor.TRAIN_CASES
    if challenge_id == cooling.CHALLENGE.challenge_id:
        return cooling, cooling_domain, cooling.TRAIN_CASES
    raise ValueError("unknown public physical TRAIN challenge")


def numeric_interface_document(challenge_id: str, encoding=None) -> dict:
    """Reversible layout of one native case per numeric row, without scaling.

    `encoding` (Cooling only; `cold_plate.output_encoding.ENCODING`) names a
    law-safe output encoding: slots 0 and 31 then hold raw values the decoder
    maps back (peak excess and pressure), and the document records it, so its
    digest differs from the unencoded one."""
    challenge, domain, _ = _source(challenge_id)
    if encoding is not None and (
        challenge_id != cooling.CHALLENGE.challenge_id
        or encoding != _cooling_encoding()
    ):
        raise ValueError("unknown output encoding")
    if challenge_id == motor.CHALLENGE.challenge_id:
        slices = {"torque_nm": [0, domain.ANGLE_STEPS]}
        axis = {
            "name": "rotor_angle_deg",
            "unit": "degree",
            "values": [
                i * domain.PERIOD_DEG / domain.ANGLE_STEPS
                for i in range(domain.ANGLE_STEPS)
            ],
        }
    else:
        slices = {
            "peak_c": [0, 1],
            "profile_c": [1, 1 + domain.PROFILE_SEGMENTS],
            "pressure_drop_pa": [
                1 + domain.PROFILE_SEGMENTS,
                2 + domain.PROFILE_SEGMENTS,
            ],
        }
        axis = {
            "name": "axial_segment",
            "unit": None,
            "values": list(range(domain.PROFILE_SEGMENTS)),
        }
    return {
        "schema": "carbon.physical-public-train.numeric-interface.v1",
        "challenge": {"id": challenge_id, "version": challenge.CHALLENGE.version},
        "native_identity": challenge.IDENTITY,
        "native_interface_sha256": "sha256:"
        + _sha(_canonical(challenge.interface_document())),
        "dtype": "<f8",
        "input_names": list(domain.INPUTS),
        "input_units": list(_INPUT_UNITS[challenge_id]),
        "target_slices": slices,
        "target_units": {
            name: challenge.PUBLIC_OUTPUTS[name]["unit"] for name in domain.PREDICTED
        },
        "target_axis": axis,
        "one_row_per_native_case": True,
        "transform": "native parsed numbers in source row/index order; no scaling or aggregation",
        **(
            {}
            if encoding is None
            else {
                "output_encoding": encoding,
                "transform": (
                    "native parsed numbers in source row/index order; slot 0 "
                    "holds e with peak_c = max(profile_c) + softplus(e), slot "
                    "31 holds q with pressure_drop_pa = softplus(q)"
                ),
            }
        ),
    }


def _cooling_encoding():
    from carbon.cold_plate.output_encoding import ENCODING

    return ENCODING


def _npz(inputs: np.ndarray, targets: np.ndarray) -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as archive:
        for name, array in (("inputs", inputs), ("targets", targets)):
            member = zipfile.ZipInfo(name + ".npy", date_time=(1980, 1, 1, 0, 0, 0))
            member.create_system = 3
            member.external_attr = 0o600 << 16
            with archive.open(member, "w", force_zip64=True) as stream:
                np.lib.format.write_array(stream, array, allow_pickle=False)
    return output.getvalue()


def derive_public_train(challenge_id: str, source_raw: bytes) -> tuple[bytes, dict]:
    """Derive fixed bytes from the exact pinned native public JSONL source."""
    challenge, domain, count = _source(challenge_id)
    if type(source_raw) is not bytes or _sha(source_raw) != challenge.TRAIN_SHA256:
        raise ValueError("public TRAIN source identity differs")
    lines = source_raw.splitlines()
    if len(lines) != count:
        raise ValueError("public TRAIN row count differs")
    layout = numeric_interface_document(challenge_id)
    inputs, targets, case_ids = [], [], []
    for index, line in enumerate(lines):
        row = json.loads(line, object_pairs_hook=_pairs, parse_constant=_nonfinite)
        case_id = f"train-{index:04d}"
        if (
            type(row) is not dict
            or row.get("schema") != _SOURCE_SCHEMAS[challenge_id]
            or row.get("case_id") != case_id
            or row.get("status") != "OK"
            or type(row.get("inputs")) is not dict
            or set(row["inputs"]) != set(domain.INPUTS)
            or type(row.get("outputs")) is not dict
            or not set(domain.PREDICTED) <= set(row["outputs"])
        ):
            raise ValueError("public TRAIN source row differs")
        inputs.append([_number(row["inputs"][name]) for name in domain.INPUTS])
        output = row["outputs"]
        if challenge_id == motor.CHALLENGE.challenge_id:
            curve = output["torque_nm"]
            if type(curve) is not list or len(curve) != domain.ANGLE_STEPS:
                raise ValueError("Motor TRAIN curve differs")
            targets.append([_number(value) for value in curve])
        else:
            profile = output["profile_c"]
            if type(profile) is not list or len(profile) != domain.PROFILE_SEGMENTS:
                raise ValueError("Cooling TRAIN profile differs")
            targets.append(
                [_number(output["peak_c"])]
                + [_number(value) for value in profile]
                + [_number(output["pressure_drop_pa"])]
            )
        case_ids.append(case_id)
    x = np.asarray(inputs, dtype="<f8")
    y = np.asarray(targets, dtype="<f8")
    if x.shape != (count, len(domain.INPUTS)) or y.shape != (
        count,
        max(end for _, end in layout["target_slices"].values()),
    ):
        raise ValueError("public TRAIN numeric shape differs")
    raw = _npz(x, y)
    provenance = {
        "schema": _SCHEMA,
        "scope": _SCOPE,
        "challenge": layout["challenge"],
        "native_identity": challenge.IDENTITY,
        "source_schema": _SOURCE_SCHEMAS[challenge_id],
        "source_sha256": "sha256:" + challenge.TRAIN_SHA256,
        "train_sha256": "sha256:" + _sha(raw),
        "transformation_version": "native-jsonl-to-float64-npz-v1",
        "case_ids": case_ids,
        "numeric_interface": layout,
    }
    return raw, provenance


#: Versions whose TRAIN is the law-safe encoded artifact (Cooling 1.3 and
#: 1.4), derived once from the pinned v1 TRAIN (`derive_encoded_public_train`)
#: and pinned by sha256 so every host reads the same bytes. Read from the
#: version registry, where each version names its TRAIN.
ENCODED_VERSIONS = version_registry.keys(train=version_registry.COOLING_TRAIN_ENCODED)
_ENCODED_ARTIFACTS = {
    cooling.CHALLENGE.challenge_id: (
        "cooling-dev-train-400-v2-encoded.npz",
        "cooling-dev-train-400-v2-encoded.provenance.json",
    ),
}
_ENCODED_PINNED = {
    cooling.CHALLENGE.challenge_id: (
        "2df26b41a2fdba6a6a64921a9d8c357370374d43d313840ea6e8a371920641d0",
        "f6edbb850fb635bdc317df9b87ba1ee09b7539c43db982d9bfcf65fdc0c60c39",
    ),
}
_ENCODED_SCHEMA = "carbon.physical-public-train.encoded-provenance.v1"


def derive_encoded_public_train(challenge_id: str) -> tuple[bytes, dict]:
    """The law-safe encoded TRAIN from the pinned v1 TRAIN: same inputs and
    case order, targets through `output_encoding.encode_targets`."""
    from carbon.cold_plate.output_encoding import encode_targets

    source = load_public_train(challenge_id)
    encoding = _cooling_encoding()
    y = encode_targets(source["targets"])
    raw = _npz(np.asarray(source["inputs"], dtype="<f8"), y.astype("<f8"))
    challenge, _, _ = _source(challenge_id)
    provenance = {
        "schema": _ENCODED_SCHEMA,
        "scope": _SCOPE,
        "challenge": {"id": challenge_id, "version": challenge.CHALLENGE.version},
        "encoding": encoding,
        "source_train_sha256": source["provenance"]["train_sha256"],
        "train_sha256": "sha256:" + _sha(raw),
        "transformation_version": "law-safe-output-encoding-v1",
        "case_ids": list(source["case_ids"]),
        "numeric_interface": numeric_interface_document(challenge_id, encoding),
    }
    return raw, provenance


#: Later public TRAINs, by the TRAIN name a version declares in the version
#: registry (or its host overlay): the Challenge's native rows byte-equal plus
#: added in-box rows, with the SAME numeric interface (Cooling 1.8: peak /
#: profile / pressure; Motor 1.8 is a FRESH lambda TRAIN, `FRESH_LAMBDA`). Each is pinned by
#: sha256 when its TRAIN is frozen; until then every pin is None and loading
#: it refuses (HUMAN_INPUT), never a nearby TRAIN. ``encoded_from`` names the
#: native TRAIN an encoded one is derived from (Cooling's law-safe encoding).
EXTENDED = {
    "cooling-dev-train-1p8-v1": {
        "challenge": cooling.CHALLENGE.challenge_id,
        "encoded_from": None,
        "rows": 458,
        "source_sha256": "bc689332047e8f011228356b5301210e95f5ef6eaeb4b5c7829fa40dcacca1ca",
        "train_sha256": "326cb30187cbb6cc108bbe435ad7dc01851e4459dd4858fb17bc9c26a8ccfeb7",
        "provenance_sha256": "2e5a9b1234bf000e57d03d2ab6b450d312c84eaca634e857c920a21a7238fd94",
    },
    "cooling-dev-train-1p8-v1-encoded": {
        "challenge": cooling.CHALLENGE.challenge_id,
        "encoded_from": "cooling-dev-train-1p8-v1",
        "rows": 458,
        "source_sha256": None,
        "train_sha256": "5c1e2bed7d381a5ee915fc5c4bb26e43d7c692c9d7dd34d4dfa84a1c327cf223",
        "provenance_sha256": "bc0ce49229a19cd30c644480a63ba8ececdf1755b7f6e4db78b74a9942663c9f",
    },
}
#: Where the extended TRAIN files sit (the same data directory; a separate name so a test can point it elsewhere).
_EXTENDED_DATA = _DATA
#: The re-derive tolerance of an extended ENCODED TRAIN's targets: float64 round-off of the same transform on another
#: platform (the measured difference is <= 8.9e-16; this is ~4,500x that and far below any U). Not a science value.
_ENCODED_ROUNDOFF = 4e-12
_EXTENDED_TRANSFORM = "native-plus-added-jsonl-to-float64-npz-v1"
#: The record fields a published added row keeps (allow-listed): no batch,
#: run, wall time, diagnostics or source case id of the custody draw.
_ADDED_FIELDS = ("schema", "kind", "status", "inputs", "outputs", "options", "image")
_NATIVE_TRAIN_NAMES = {
    motor.CHALLENGE.challenge_id: version_registry.MOTOR_TRAIN,
    cooling.CHALLENGE.challenge_id: version_registry.COOLING_TRAIN,
}


#: Motor 1.8's TRAIN (owner 7 Nov ~19:2x "all in" + Carbon Validator-B's
#: ruling ad947355 section 1): the flux linkage is SEEN in TRAIN. Every row
#: comes from the record-now route. The 150 TRAIN rows keep their ids and
#: their torque must be BYTE-EQUAL to the pinned TRAIN 150, else the assembly
#: refuses (STOP). 240 targets: torque_nm[60], then phase_flux_linkage_wb_A /
#: _B / _C [60 each]. Pinned at the freeze; a None pin refuses (HUMAN_INPUT).
FRESH_LAMBDA = {
    "motor-dev-train-1p8-v1": {
        "challenge": motor.CHALLENGE.challenge_id,
        "rows": 194,
        "source_sha256": "efaacc92d96a6e5ea61aeed79db86cc653c1d12e09287e0bab692541fb55949d",
        "train_sha256": "de1c73cc3fe22bb5945e02626f982ca83a4f0273a82e6c3d0398c28a2e32fbd4",
        "provenance_sha256": "ee44b1740fa941df0e02c946b55abf0fd30ef6ec28d5936b17444740604d002f",
    },
}
_LAMBDA_PHASES = ("A", "B", "C")
_FRESH_TRANSFORM = "record-now-jsonl-to-float64-npz-v1"
_FRESH_FIELDS = (
    "schema",
    "kind",
    "status",
    "inputs",
    "outputs",
    "options",
    "image",
    "runner",
)


def motor18_interface_document() -> dict:
    """Motor 1.8's numeric layout: the native torque interface plus the three
    phase flux linkages (record-now's winding-signed per-phase sums), on the
    same rotor axis, unscaled. Its digest differs from the torque-only one."""
    base = numeric_interface_document(motor.CHALLENGE.challenge_id)
    steps = motor_domain.ANGLE_STEPS
    slices = {"torque_nm": [0, steps]}
    units = dict(base["target_units"])
    for i, phase in enumerate(_LAMBDA_PHASES, 1):
        slices[f"phase_flux_linkage_wb_{phase}"] = [i * steps, (i + 1) * steps]
        units[f"phase_flux_linkage_wb_{phase}"] = "weber"
    return {
        **base,
        "schema": "carbon.physical-public-train.numeric-interface.v2-motor-lambda",
        "target_slices": slices,
        "target_units": units,
        "transform": (
            "native parsed numbers in source row/index order: torque_nm, then "
            "phase_flux_linkage_wb A, B, C (record-now, winding-signed per phase); "
            "no scaling or aggregation"
        ),
    }


def _fresh(name: str, challenge_id: str) -> dict:
    spec = FRESH_LAMBDA.get(name)
    if spec is None or spec["challenge"] != challenge_id:
        raise ValueError(
            f"public TRAIN {name!r} is not a fresh lambda TRAIN of {challenge_id}"
        )
    pins = ("rows", "source_sha256", "train_sha256", "provenance_sha256")
    if any(spec[key] is None for key in pins):
        raise ValueError(f"public TRAIN {name!r} is not frozen yet (HUMAN_INPUT)")
    return spec


#: Motor 1.9's TRAIN (owner MAGNET CELLS MOTOR, 21 Nov 2026; model-eval: NOT grown): Motor 1.8's fresh lambda TRAIN,
#: every row and input unchanged, plus ONE target column, ``magnet_min_b_t`` (tesla) at column 240: the `scalar` (the
#: minimum over the 60 rotor steps) of row i of the public LOADED TRAIN solve's magnet table (box3,
#: MOTOR_19_PUBLIC_TRAIN_SOLVES_20261119 out-loaded.tar member RUN/loaded/table/magnet_min_b.json). No npz is
#: committed: the loader derives the TRAIN from the two pinned sources and writes it with this module's canonical
#: writer (`_npz`), whose bytes are pinned here; they equal exam-motor's train241 PUBLIC run byte for byte (release,
#: RECEIPTS 4465, 095a3ef0).
MAGNET_TRAIN = {
    "motor-dev-train-1p9-v1": {
        "challenge": motor.CHALLENGE.challenge_id,
        "base": "motor-dev-train-1p8-v1",
        "rows": 194,
        "magnet_sha256": "6df7394c800d736676a6cb3128ddd08c5a27a0fe5a72cf3b07e59264fe6bdad4",
        "train_sha256": "095a3ef080577afe615cebdc88ab0a52d5d29f5bfc15bd3fd4d55632c5f52a4b",
    },
}
_MAGNET_COLUMN = "magnet_min_b_t"
_MAGNET_TRANSFORM = "fresh-lambda-train-plus-magnet-scalar-column-v1"


def motor19_interface_document() -> dict:
    """Motor 1.9's numeric layout (`carbon.motor.row19`): Motor 1.8's 240 columns, then ``magnet_min_b_t`` (tesla)."""
    base = motor18_interface_document()
    width = len(_LAMBDA_PHASES) * motor_domain.ANGLE_STEPS + motor_domain.ANGLE_STEPS
    return {
        **base,
        "schema": "carbon.physical-public-train.numeric-interface.v3-motor-magnet",
        "target_slices": {**base["target_slices"], _MAGNET_COLUMN: [width, width + 1]},
        "target_units": {**base["target_units"], _MAGNET_COLUMN: "tesla"},
        "transform": base["transform"]
        + "; then magnet_min_b_t (the minimum over the 60 rotor steps of the magnet's flux density)",
    }


def _magnet(name: str, challenge_id: str) -> dict:
    spec = MAGNET_TRAIN.get(name)
    if spec is None or spec["challenge"] != challenge_id:
        raise ValueError(
            f"public TRAIN {name!r} is not a magnet-column TRAIN of {challenge_id}"
        )
    if any(spec[key] is None for key in ("rows", "magnet_sha256", "train_sha256")):
        raise ValueError(f"public TRAIN {name!r} is not frozen yet (HUMAN_INPUT)")
    return spec


def derive_motor19_public_train(name: str, magnet_raw: bytes) -> tuple[dict, dict]:
    """Motor 1.9's TRAIN arrays from Motor 1.8's (loaded and checked as served) and the magnet table: ``{"inputs",
    "targets"}`` (targets 1.8's 240 columns, then the row's magnet scalar) and the provenance. Refuses a table that is
    not exactly one finite float scalar for each TRAIN row index."""
    spec = _magnet(name, motor.CHALLENGE.challenge_id)
    if type(magnet_raw) is not bytes or _sha(magnet_raw) != spec["magnet_sha256"]:
        raise ValueError("Motor 1.9 magnet table identity differs")
    base = _load_fresh(spec["base"], spec["challenge"])
    rows = spec["rows"]
    table = json.loads(magnet_raw, object_pairs_hook=_pairs, parse_constant=_nonfinite)
    if (
        type(table) is not dict
        or set(table) != {str(i) for i in range(rows)}
        or len(base["case_ids"]) != rows
    ):
        raise ValueError("Motor 1.9 magnet table rows differ")
    column = []
    for i in range(rows):
        record = table[str(i)]
        value = record.get("scalar") if type(record) is dict else None
        if type(value) is not float or not math.isfinite(value):
            raise ValueError("Motor 1.9 magnet table rows differ")
        column.append(value)
    targets = np.column_stack([base["targets"], np.asarray(column, dtype="<f8")])
    layout = motor19_interface_document()
    provenance = {
        "schema": _SCHEMA,
        "scope": _SCOPE,
        "challenge": {"id": spec["challenge"], "version": "1.9"},
        "train_name": name,
        "base_train_name": spec["base"],
        "base_train_sha256": "sha256:" + _sha(base["train"]),
        "magnet_source_sha256": "sha256:" + spec["magnet_sha256"],
        "train_sha256": "sha256:" + spec["train_sha256"],
        "transformation_version": _MAGNET_TRANSFORM,
        "case_ids": list(base["case_ids"]),
        "numeric_interface": layout,
    }
    return {"inputs": base["inputs"], "targets": targets}, provenance


def _load_magnet(name: str, challenge_id: str) -> dict:
    spec = _magnet(name, challenge_id)
    magnet_raw = (
        _EXTENDED_DATA / f"{name.removesuffix('-v1')}-magnet-v1.json"
    ).read_bytes()
    want, provenance = derive_motor19_public_train(name, magnet_raw)
    x = np.ascontiguousarray(want["inputs"], dtype="<f8")
    y = np.ascontiguousarray(want["targets"], dtype="<f8")
    train_raw = _npz(x, y)
    if _sha(train_raw) != spec["train_sha256"]:
        raise ValueError("magnet-column public TRAIN differs from its sources")
    x.setflags(write=False)
    y.setflags(write=False)
    return {
        "train": train_raw,
        "inputs": x,
        "targets": y,
        "case_ids": tuple(provenance["case_ids"]),
        "provenance": provenance,
    }


#: Motor 1.9's P2 TRAIN (exam-motor 10212, 10971; custody-ops 10949, 11013): its OWN 194 public starter solves, 20 inputs
#: (`carbon.motor.motor19_inputs`) and the 246-wide row (`carbon.motor.row19`). The 1.8 fresh-TRAIN form (v2 10958): the
#: committed source JSONL (one record per case, ``carbon.motor19.train-source-record.v1``, no host, job, wall, image or
#: runner field), the canonical npz this module derives from it and the provenance, each pinned here; the loader
#: re-derives the npz and provenance from the source and refuses any difference. The npz and provenance were derived
#: once on the gate pod (release 11051, kit m19_train_derive 2cebb63c on 25d80e3f) and committed beside the source.
MOTOR19_TRAIN = {
    "motor-dev-train-1p9-v2": {
        "challenge": motor.CHALLENGE.challenge_id,
        "rows": 194,
        "source_sha256": "0ebb5ed2b282cb2be00d0e752c9146d4339c7cb08c8c49ce7e9e3c54bcc2a117",
        "train_sha256": "ca21e44774d406b8e11d3c83a8879c86843b39913503b159e0450ebc4aa0a787",
        "provenance_sha256": "0fb07589a492a47ee6dbb0aba694d19eda9688222bf999cbc93b606800585fe8",
    },
}
_MOTOR19_SOURCE_SCHEMA = "carbon.motor19.train-source-record.v1"
_MOTOR19_RECORD_KEYS = {
    "case_id",
    "inputs",
    "kind",
    "options",
    "outputs",
    "status",
    "schema",
}
_MOTOR19_TRANSFORM = "motor19-record-jsonl-to-float64-npz-v1"


def motor19_p2_interface_document() -> dict:
    """Motor 1.9's P2 numeric layout: the 20 inputs (`motor19_inputs.all_names`) and the 246-wide row
    (`carbon.motor.row19`: 1.8's 240 curve columns, then its six scalars, one column each).
    """
    from carbon.motor import motor19_inputs, row19

    base = motor18_interface_document()
    width = len(_LAMBDA_PHASES) * motor_domain.ANGLE_STEPS + motor_domain.ANGLE_STEPS
    slices = dict(base["target_slices"])
    units = dict(base["target_units"])
    scalar_units = {
        "magnet_min_b_t": "tesla",
        "magnet_b5_t": "tesla",
        "iron_loss_w_per_m": "watt_per_metre",
        "winding_temp_c": "degree_celsius",
        "magnet_temp_c": "degree_celsius",
        "limit_crossing_j": "ampere_per_square_millimetre",
    }
    for offset, name in enumerate(row19.SCALARS):
        slices[name] = [width + offset, width + offset + 1]
        units[name] = scalar_units[name]
    new_units = (
        ("tesla", "dimensionless")
        + ("dimensionless",) * len(motor19_inputs.SCALE_NAMES)
        + ("count",) * len(motor19_inputs.GEOMETRY_NAMES)
    )
    return {
        **base,
        "schema": "carbon.physical-public-train.numeric-interface.v4-motor-p2",
        "input_names": list(motor19_inputs.all_names(motor_domain.INPUTS)),
        "input_units": list(base["input_units"]) + list(new_units),
        "target_slices": slices,
        "target_units": units,
        "transform": base["transform"]
        + "; then the six 1.9 scalars in row19.SCALARS order, one value per case",
    }


def derive_motor19_p2_public_train(name: str, source_raw: bytes) -> tuple[bytes, dict]:
    """Fixed bytes of Motor 1.9's P2 TRAIN from its record JSONL (exam-motor train_source REV 2 17adb7fc
    `load_records`, as code): x = the 20 inputs in model order, y = the 246-wide row (torque, lambda A, B, C, then the
    six scalars by name). Refuses a header line, another schema or key set, a width, a repeated id or a non-finite value.
    """
    from carbon.motor import motor19_inputs, row19

    spec = MOTOR19_TRAIN.get(name)
    if spec is None:
        raise ValueError(f"public TRAIN {name!r} is not a Motor 1.9 P2 TRAIN")
    if type(source_raw) is not bytes:
        raise ValueError("public TRAIN source must be bytes")
    names = motor19_inputs.all_names(motor_domain.INPUTS)
    steps = motor_domain.ANGLE_STEPS
    inputs, targets, case_ids = [], [], []
    for line in source_raw.splitlines():
        row = json.loads(line, object_pairs_hook=_pairs, parse_constant=_nonfinite)
        if (
            type(row) is not dict
            or set(row) != _MOTOR19_RECORD_KEYS
            or row["schema"] != _MOTOR19_SOURCE_SCHEMA
            or row["status"] != "OK"
            or row["kind"] != "ordinary"
            or row["options"] != {}
            or type(row["inputs"]) is not dict
            or set(row["inputs"]) != set(names)
        ):
            raise ValueError("Motor 1.9 TRAIN record differs")
        out = row["outputs"]
        lam = out.get("phase_flux_linkage_wb") if type(out) is dict else None
        if (
            type(out) is not dict
            or set(out) != {"torque_nm", "phase_flux_linkage_wb", *row19.SCALARS}
            or type(lam) is not dict
            or set(lam) != set(_LAMBDA_PHASES)
            or type(out["torque_nm"]) is not list
            or len(out["torque_nm"]) != steps
            or any(
                type(lam[p]) is not list or len(lam[p]) != steps for p in _LAMBDA_PHASES
            )
        ):
            raise ValueError("Motor 1.9 TRAIN outputs differ")
        y_row = [_number(v) for v in out["torque_nm"]]
        y_row += [_number(v) for p in _LAMBDA_PHASES for v in lam[p]]
        y_row += [_number(out[s]) for s in row19.SCALARS]
        inputs.append([_number(row["inputs"][n]) for n in names])
        targets.append(y_row)
        case_ids.append(row["case_id"])
    if len(case_ids) != spec["rows"] or len(set(case_ids)) != len(case_ids):
        raise ValueError("Motor 1.9 TRAIN rows differ")
    if not all(len(y) == row19.WIDTH for y in targets):
        raise ValueError("Motor 1.9 TRAIN width differs")
    raw = _npz(np.asarray(inputs, dtype="<f8"), np.asarray(targets, dtype="<f8"))
    provenance = {
        "schema": _SCHEMA,
        "scope": _SCOPE,
        "challenge": {"id": spec["challenge"], "version": "1.9"},
        "source_schema": _MOTOR19_SOURCE_SCHEMA,
        "train_name": name,
        "source_sha256": "sha256:" + _sha(source_raw),
        "train_sha256": "sha256:" + _sha(raw),
        "transformation_version": _MOTOR19_TRANSFORM,
        "case_ids": case_ids,
        "numeric_interface": motor19_p2_interface_document(),
    }
    return raw, provenance


def _load_motor19(name: str, challenge_id: str) -> dict:
    spec = MOTOR19_TRAIN.get(name)
    if spec is None or spec["challenge"] != challenge_id:
        raise ValueError(
            f"public TRAIN {name!r} is not a Motor 1.9 P2 TRAIN of {challenge_id}"
        )
    if any(
        spec[k] is None
        for k in ("rows", "source_sha256", "train_sha256", "provenance_sha256")
    ):
        raise ValueError(f"public TRAIN {name!r} is not frozen yet (HUMAN_INPUT)")
    # no npz is committed (CAUTH1: no new numpy payloads): the TRAIN bytes are derived from the committed source on
    # load and must equal the frozen train_sha256, as the provenance must equal the derived one
    provenance_raw = (_EXTENDED_DATA / f"{name}.provenance.json").read_bytes()
    source_raw = (_EXTENDED_DATA / f"{name}.source.jsonl").read_bytes()
    if (
        _sha(provenance_raw) != spec["provenance_sha256"]
        or _sha(source_raw) != spec["source_sha256"]
    ):
        raise ValueError("Motor 1.9 public TRAIN artifact identity differs")
    provenance = json.loads(
        provenance_raw, object_pairs_hook=_pairs, parse_constant=_nonfinite
    )
    train_raw, want = derive_motor19_p2_public_train(name, source_raw)
    if _sha(train_raw) != spec["train_sha256"] or provenance != want:
        raise ValueError("Motor 1.9 public TRAIN provenance differs")
    with np.load(io.BytesIO(train_raw), allow_pickle=False) as data:
        x, y = data["inputs"], data["targets"]
    x.setflags(write=False)
    y.setflags(write=False)
    return {
        "train": train_raw,
        "inputs": x,
        "targets": y,
        "case_ids": tuple(provenance["case_ids"]),
        "provenance": provenance,
    }


#: Carbon Validator-B, 8 Nov 00:44 CST, ruling (1) "M2 TORQUE TWINS": 3 of the 150
#: re-solved TRAIN rows differ from TRAIN 150 by host-order double rounding,
#: max |delta| 4.0e-13 N.m (2 s.f.; measured 4.001e-13), ACCEPTED AS-IS (the row takes torque AND lambda
#: from its record-now record). This allows exactly that and records it; any
#: larger difference, or more rows, still REFUSES (STOP).
TORQUE_ROUNDING_RULING = {
    "source": "Carbon Validator-B 2026-11-08 00:44 CST ruling (1): host-order rounding",
    # the ruling's "4.0e-13" is the measured 4.001e-13 at 2 significant figures (TL-2B 22:47); the bound is that
    # figure's own precision, < 4.05e-13 (confirmed by Carbon Validator-Motor with the freeze pins)
    "max_abs_delta_nm": 4.05e-13,
    "max_rows": 3,
}


def _torque_check(rows_torque, native):
    """{'byte_equal': n, 'host_order_rounding_rows': [...], 'max_abs_delta_nm': x} for the first
    len(native) rows, or a refusal (STOP) beyond the ruling."""
    rounding, worst = [], 0.0
    for i, old in enumerate(native):
        want = [_number(v) for v in old["outputs"]["torque_nm"]]
        got = rows_torque[i]
        if got == want:
            continue
        delta = max(abs(a - b) for a, b in zip(got, want, strict=True))
        if not delta < TORQUE_ROUNDING_RULING["max_abs_delta_nm"]:
            raise ValueError(
                f"train-{i:04d}: torque is not byte-equal to TRAIN 150 (STOP)"
            )
        rounding.append(f"train-{i:04d}")
        worst = max(worst, delta)
    if len(rounding) > TORQUE_ROUNDING_RULING["max_rows"]:
        raise ValueError(
            "more TRAIN 150 rows differ by rounding than the ruling allows (STOP)"
        )
    return {
        "ruling": TORQUE_ROUNDING_RULING["source"],
        "byte_equal_rows": len(native) - len(rounding),
        "host_order_rounding_rows": rounding,
        "max_abs_delta_nm": worst,
    }


def _lambda_of(record):
    lam = (record.get("record_now") or {}).get("phase_flux_linkage_wb")
    if type(lam) is not dict or set(lam) != set(_LAMBDA_PHASES):
        return None
    out = {}
    for phase in _LAMBDA_PHASES:
        values = lam[phase]
        if type(values) is not list or len(values) != motor_domain.ANGLE_STEPS:
            return None
        out[phase] = [_number(v) for v in values]
    return out


def _native_motor_rows():
    raw = (Path(__file__).resolve().parents[2] / motor.TRAIN_PATH).read_bytes()
    if _sha(raw) != motor.TRAIN_SHA256:
        raise ValueError("public TRAIN source identity differs")
    rows = [json.loads(line) for line in raw.splitlines()]
    if len(rows) != motor.TRAIN_CASES:
        raise ValueError("public TRAIN row count differs")
    return rows


def _is_train_id(cid):
    return (
        isinstance(cid, str)
        and len(cid) == 10
        and cid.startswith("train-")
        and cid[6:].isdigit()
    )


def assemble_motor18_source(records) -> bytes:
    """Motor 1.8's public source JSONL from typed-OK RECORD-NOW records.

    Records whose case_id is a TRAIN id (train-NNNN) keep it; the ids must run
    from train-0000 without a gap and cover the 150 TRAIN rows, and rows 0-149
    must equal the pinned TRAIN 150 inputs AND torque byte for byte, else this
    REFUSES (Carbon Validator-B: byte-equal or STOP). Every other record (an
    added row with a custody id) is ordered by the sha256 of its canonical
    inputs and numbered on. Each row keeps the allow-listed fields only, with
    outputs = torque_nm + phase_flux_linkage_wb {A, B, C}. Refuses a non-OK,
    malformed, lambda-less or duplicate-design row."""
    domain = motor_domain
    native = _native_motor_rows()
    kept, added, seen = {}, [], set()
    for record in records:
        if (
            type(record) is not dict
            or record.get("status") != "OK"
            or record.get("schema") != _SOURCE_SCHEMAS[motor.CHALLENGE.challenge_id]
            or type(record.get("inputs")) is not dict
            or set(record["inputs"]) != set(domain.INPUTS)
            or type(record.get("outputs")) is not dict
            or type(record["outputs"].get("torque_nm")) is not list
            or len(record["outputs"]["torque_nm"]) != domain.ANGLE_STEPS
        ):
            raise ValueError(
                "a Motor 1.8 TRAIN record is not a typed-OK reference record"
            )
        lam = _lambda_of(record)
        if lam is None:
            raise ValueError(
                "a Motor 1.8 TRAIN record has no complete phase flux linkage (record-now)"
            )
        inputs = {name: _number(record["inputs"][name]) for name in domain.INPUTS}
        key = _sha(_canonical(inputs))
        if key in seen:
            raise ValueError("a Motor 1.8 TRAIN record repeats a design")
        seen.add(key)
        row = {name: record[name] for name in _FRESH_FIELDS if name in record}
        row["inputs"] = inputs
        row["outputs"] = {
            "torque_nm": [_number(v) for v in record["outputs"]["torque_nm"]],
            "phase_flux_linkage_wb": lam,
        }
        row["kind"] = "ordinary"
        cid = record.get("case_id")
        if _is_train_id(cid):
            if cid in kept:
                raise ValueError("a Motor 1.8 TRAIN id appears twice")
            kept[cid] = row
        else:
            added.append((key, row))
    ids = sorted(kept)
    if ids != [f"train-{i:04d}" for i in range(len(ids))] or len(ids) < len(native):
        raise ValueError(
            "the kept TRAIN ids must run from train-0000 without a gap and cover TRAIN 150"
        )
    for i, old in enumerate(native):
        row = kept[f"train-{i:04d}"]
        if row["inputs"] != {n: _number(v) for n, v in old["inputs"].items()}:
            raise ValueError(f"train-{i:04d}: inputs differ from TRAIN 150")
    _torque_check(
        [kept[f"train-{i:04d}"]["outputs"]["torque_nm"] for i in range(len(native))],
        native,
    )
    out = []
    for cid in ids:
        kept[cid]["case_id"] = cid
        out.append(kept[cid])
    ordered = sorted(added, key=lambda item: item[0])
    for index, (_, row) in enumerate(ordered, len(ids)):
        row["case_id"] = f"train-{index:04d}"
        out.append(row)
    lines = [
        json.dumps(r, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        for r in out
    ]
    return b"\n".join(lines) + b"\n"


def derive_motor18_public_train(name: str, source_raw: bytes) -> tuple[bytes, dict]:
    """Fixed bytes of Motor 1.8's fresh lambda TRAIN from its source JSONL:
    x = the 8 inputs, y = 240 targets (torque, then lambda A, B, C). Re-checks
    the TRAIN 150 byte-equal torque."""
    if name not in FRESH_LAMBDA:
        raise ValueError(f"public TRAIN {name!r} is not a fresh lambda TRAIN")
    if type(source_raw) is not bytes:
        raise ValueError("public TRAIN source must be bytes")
    domain = motor_domain
    native = _native_motor_rows()
    layout = motor18_interface_document()
    inputs, targets, case_ids = [], [], []
    for index, line in enumerate(source_raw.splitlines()):
        row = json.loads(line, object_pairs_hook=_pairs, parse_constant=_nonfinite)
        x_row, torque = _row(
            motor.CHALLENGE.challenge_id, domain, row, f"train-{index:04d}"
        )
        lam = row["outputs"].get("phase_flux_linkage_wb")
        if (
            type(lam) is not dict
            or set(lam) != set(_LAMBDA_PHASES)
            or any(
                type(lam[p]) is not list or len(lam[p]) != domain.ANGLE_STEPS
                for p in _LAMBDA_PHASES
            )
        ):
            raise ValueError("Motor 1.8 TRAIN lambda differs")
        inputs.append(x_row)
        targets.append(torque + [_number(v) for p in _LAMBDA_PHASES for v in lam[p]])
        case_ids.append(row["case_id"])
    if len(case_ids) < len(native):
        raise ValueError("a Motor 1.8 TRAIN covers at least the 150 TRAIN rows")
    torque_vs_train150 = _torque_check(
        [row[: domain.ANGLE_STEPS] for row in targets[: len(native)]], native
    )
    raw = _npz(np.asarray(inputs, dtype="<f8"), np.asarray(targets, dtype="<f8"))
    provenance = {
        "schema": _SCHEMA,
        "scope": _SCOPE,
        "challenge": layout["challenge"],
        "native_identity": motor.IDENTITY,
        "source_schema": _SOURCE_SCHEMAS[motor.CHALLENGE.challenge_id],
        "train_name": name,
        "native_source_sha256": "sha256:" + motor.TRAIN_SHA256,
        "source_sha256": "sha256:" + _sha(source_raw),
        "train_sha256": "sha256:" + _sha(raw),
        "transformation_version": _FRESH_TRANSFORM,
        "torque_vs_train150": torque_vs_train150,
        "case_ids": case_ids,
        "numeric_interface": layout,
    }
    return raw, provenance


def _load_fresh(name: str, challenge_id: str) -> dict:
    spec = _fresh(name, challenge_id)
    train_raw = (_EXTENDED_DATA / f"{name}.npz").read_bytes()
    provenance_raw = (_EXTENDED_DATA / f"{name}.provenance.json").read_bytes()
    source_raw = (_EXTENDED_DATA / f"{name}.source.jsonl").read_bytes()
    if (
        _sha(train_raw) != spec["train_sha256"]
        or _sha(provenance_raw) != spec["provenance_sha256"]
        or _sha(source_raw) != spec["source_sha256"]
    ):
        raise ValueError("fresh public TRAIN artifact identity differs")
    provenance = json.loads(
        provenance_raw, object_pairs_hook=_pairs, parse_constant=_nonfinite
    )
    want_raw, want = derive_motor18_public_train(name, source_raw)
    if (
        want_raw != train_raw
        or provenance != want
        or len(provenance["case_ids"]) != spec["rows"]
    ):
        raise ValueError("fresh public TRAIN provenance differs")
    with np.load(io.BytesIO(train_raw), allow_pickle=False) as data:
        x, y = data["inputs"], data["targets"]
    x.setflags(write=False)
    y.setflags(write=False)
    return {
        "train": train_raw,
        "inputs": x,
        "targets": y,
        "case_ids": tuple(provenance["case_ids"]),
        "provenance": provenance,
    }


def _built(challenge_id: str, version: str):
    """The build module of a version a registry row serves, or None. The exam registry is imported only for a version
    the code does not serve, so this loader touches nothing of it for any version it loads itself.
    """
    if code_served.code_serves(challenge_id, version):
        return None
    from carbon.challenge_registry import exam_build

    return exam_build.module(challenge_id, version)


def _train_name(challenge_id: str, version: str | None):
    """The registered TRAIN name of a version, or None (no version, or one the
    registry does not declare: the native/encoded rule below, as before). A
    registered version naming a TRAIN this loader does not serve REFUSES: it
    is never loaded as the native one."""
    if version is None:
        return None
    entry = version_registry.find(challenge_id, version)
    if entry is None:
        return None
    if _built(challenge_id, version) is not None:
        return entry.train  # its build module serves it (`load_public_train`)
    served = {
        _NATIVE_TRAIN_NAMES.get(challenge_id),
        *EXTENDED,
        *FRESH_LAMBDA,
        *MAGNET_TRAIN,
        *MOTOR19_TRAIN,
    }
    if challenge_id == cooling.CHALLENGE.challenge_id:
        served.add(version_registry.COOLING_TRAIN_ENCODED)
    if entry.train not in served:
        raise ValueError(f"public TRAIN {entry.train!r} is not served by this loader")
    return entry.train


def _extended(name: str, challenge_id: str) -> dict:
    spec = EXTENDED.get(name)
    if spec is None or spec["challenge"] != challenge_id:
        raise ValueError(
            f"public TRAIN {name!r} is not an extended TRAIN of {challenge_id}"
        )
    pins = ("rows", "train_sha256", "provenance_sha256") + (
        () if spec["encoded_from"] else ("source_sha256",)
    )
    if any(spec[key] is None for key in pins):
        raise ValueError(f"public TRAIN {name!r} is not frozen yet (HUMAN_INPUT)")
    return spec


def assemble_extended_source(challenge_id: str, added_records) -> bytes:
    """The public source JSONL of an extended TRAIN: the Challenge's pinned
    native TRAIN lines byte-equal, then each typed-OK added record reduced to
    the allow-listed fields (outputs: the predicted ones only), ordered by the
    sha256 of its canonical inputs (never a draw id) and numbered on from the
    native rows. Refuses a non-OK, duplicate, malformed or native-equal row."""
    challenge, domain, count = _source(challenge_id)
    native = (Path(__file__).resolve().parents[2] / challenge.TRAIN_PATH).read_bytes()
    if _sha(native) != challenge.TRAIN_SHA256:
        raise ValueError("public TRAIN source identity differs")
    lines = native.splitlines()
    if len(lines) != count:
        raise ValueError("public TRAIN row count differs")
    seen = {
        _sha(_canonical({n: _number(v) for n, v in json.loads(line)["inputs"].items()}))
        for line in lines
    }
    rows = []
    for record in added_records:
        if (
            type(record) is not dict
            or record.get("status") != "OK"
            or record.get("schema") != _SOURCE_SCHEMAS[challenge_id]
            or type(record.get("inputs")) is not dict
            or set(record["inputs"]) != set(domain.INPUTS)
            or type(record.get("outputs")) is not dict
            or not set(domain.PREDICTED) <= set(record["outputs"])
        ):
            raise ValueError("an added TRAIN record is not a typed-OK reference record")
        inputs = {name: _number(record["inputs"][name]) for name in domain.INPUTS}
        key = _sha(_canonical(inputs))
        if key in seen:
            raise ValueError("an added TRAIN record repeats a TRAIN design")
        seen.add(key)
        row = {name: record[name] for name in _ADDED_FIELDS if name in record}
        row["inputs"] = inputs
        row["outputs"] = {name: record["outputs"][name] for name in domain.PREDICTED}
        row["kind"] = "ordinary"
        rows.append((key, row))
    if not rows:
        raise ValueError("an extended TRAIN needs at least one added row")
    out = list(lines)
    for index, (_, row) in enumerate(sorted(rows, key=lambda item: item[0]), count):
        row["case_id"] = f"train-{index:04d}"
        out.append(
            json.dumps(
                row, sort_keys=True, separators=(",", ":"), allow_nan=False
            ).encode()
        )
    return b"\n".join(out) + b"\n"


def derive_extended_public_train(name: str, source_raw: bytes) -> tuple[bytes, dict]:
    """Fixed bytes of an extended native TRAIN from its source JSONL (as
    `derive_public_train`, any row count: the native rows first)."""
    spec = EXTENDED.get(name)
    if spec is None or spec["encoded_from"] is not None:
        raise ValueError(f"public TRAIN {name!r} is not an extended native TRAIN")
    challenge_id = spec["challenge"]
    challenge, domain, count = _source(challenge_id)
    if type(source_raw) is not bytes:
        raise ValueError("public TRAIN source must be bytes")
    lines = source_raw.splitlines()
    native = (
        (Path(__file__).resolve().parents[2] / challenge.TRAIN_PATH)
        .read_bytes()
        .splitlines()
    )
    if len(lines) <= count or lines[:count] != native:
        raise ValueError(
            "an extended TRAIN must start with the native TRAIN rows byte-equal"
        )
    layout = numeric_interface_document(challenge_id)
    inputs, targets, case_ids = [], [], []
    for index, line in enumerate(lines):
        row = json.loads(line, object_pairs_hook=_pairs, parse_constant=_nonfinite)
        x_row, y_row = _row(challenge_id, domain, row, f"train-{index:04d}")
        inputs.append(x_row)
        targets.append(y_row)
        case_ids.append(row["case_id"])
    raw = _npz(np.asarray(inputs, dtype="<f8"), np.asarray(targets, dtype="<f8"))
    provenance = {
        "schema": _SCHEMA,
        "scope": _SCOPE,
        "challenge": layout["challenge"],
        "native_identity": challenge.IDENTITY,
        "source_schema": _SOURCE_SCHEMAS[challenge_id],
        "train_name": name,
        "native_source_sha256": "sha256:" + challenge.TRAIN_SHA256,
        "source_sha256": "sha256:" + _sha(source_raw),
        "train_sha256": "sha256:" + _sha(raw),
        "transformation_version": _EXTENDED_TRANSFORM,
        "case_ids": case_ids,
        "numeric_interface": layout,
    }
    return raw, provenance


def derive_extended_encoded_public_train(name: str, native: dict) -> tuple[bytes, dict]:
    """The law-safe encoded form of a loaded extended Cooling TRAIN (as
    `derive_encoded_public_train`)."""
    from carbon.cold_plate.output_encoding import encode_targets

    spec = EXTENDED.get(name)
    if spec is None or spec["encoded_from"] is None:
        raise ValueError(f"public TRAIN {name!r} is not an extended encoded TRAIN")
    encoding = _cooling_encoding()
    y = encode_targets(native["targets"])
    raw = _npz(np.asarray(native["inputs"], dtype="<f8"), y.astype("<f8"))
    provenance = {
        "schema": _ENCODED_SCHEMA,
        "scope": _SCOPE,
        "challenge": native["provenance"]["challenge"],
        "train_name": name,
        "encoding": encoding,
        "source_train_sha256": native["provenance"]["train_sha256"],
        "train_sha256": "sha256:" + _sha(raw),
        "transformation_version": "law-safe-output-encoding-v1",
        "case_ids": list(native["case_ids"]),
        "numeric_interface": numeric_interface_document(spec["challenge"], encoding),
    }
    return raw, provenance


def _row(challenge_id, domain, row, case_id):
    if (
        type(row) is not dict
        or row.get("schema") != _SOURCE_SCHEMAS[challenge_id]
        or row.get("case_id") != case_id
        or row.get("status") != "OK"
        or type(row.get("inputs")) is not dict
        or set(row["inputs"]) != set(domain.INPUTS)
        or type(row.get("outputs")) is not dict
        or not set(domain.PREDICTED) <= set(row["outputs"])
    ):
        raise ValueError("public TRAIN source row differs")
    x_row = [_number(row["inputs"][name]) for name in domain.INPUTS]
    output = row["outputs"]
    if challenge_id == motor.CHALLENGE.challenge_id:
        curve = output["torque_nm"]
        if type(curve) is not list or len(curve) != domain.ANGLE_STEPS:
            raise ValueError("Motor TRAIN curve differs")
        return x_row, [_number(value) for value in curve]
    profile = output["profile_c"]
    if type(profile) is not list or len(profile) != domain.PROFILE_SEGMENTS:
        raise ValueError("Cooling TRAIN profile differs")
    return x_row, (
        [_number(output["peak_c"])]
        + [_number(value) for value in profile]
        + [_number(output["pressure_drop_pa"])]
    )


def _load_extended(name: str, challenge_id: str) -> dict:
    spec = _extended(name, challenge_id)
    train_raw = (_EXTENDED_DATA / f"{name}.npz").read_bytes()
    provenance_raw = (_EXTENDED_DATA / f"{name}.provenance.json").read_bytes()
    if (
        _sha(train_raw) != spec["train_sha256"]
        or _sha(provenance_raw) != spec["provenance_sha256"]
    ):
        raise ValueError("extended public TRAIN artifact identity differs")
    provenance = json.loads(
        provenance_raw, object_pairs_hook=_pairs, parse_constant=_nonfinite
    )
    rows = spec["rows"]
    if spec["encoded_from"] is None:
        source_raw = (_EXTENDED_DATA / f"{name}.source.jsonl").read_bytes()
        if _sha(source_raw) != spec["source_sha256"]:
            raise ValueError("extended public TRAIN source identity differs")
        want_raw, want = derive_extended_public_train(name, source_raw)
        native_x = None
    else:
        native = _load_extended(spec["encoded_from"], challenge_id)
        want_raw, want = derive_extended_encoded_public_train(name, native)
        native_x = native["inputs"]
        # The encoding is a float transform whose last bit varies by platform math (measured 9 Nov: <= 8.9e-16 between
        # the canonical Linux build and Windows, on numpy 2.4.4 AND 2.4.6). The pinned sha256 already fixes the bytes;
        # the re-derive checks the MEANING: the same provenance (bar its own sha line), the same inputs byte for byte,
        # and targets equal to the re-encoded native TRAIN within float64 round-off (`_ENCODED_ROUNDOFF`).
        want = {**want, "train_sha256": "sha256:" + _sha(train_raw)}
        if want_raw != train_raw:
            with (
                np.load(io.BytesIO(train_raw), allow_pickle=False) as got,
                np.load(io.BytesIO(want_raw), allow_pickle=False) as ref,
            ):
                if (
                    set(got.files) != {"inputs", "targets"}
                    or got["inputs"].tobytes() != ref["inputs"].tobytes()
                    or got["targets"].shape != ref["targets"].shape
                    or got["targets"].dtype != ref["targets"].dtype
                    or not np.allclose(
                        got["targets"],
                        ref["targets"],
                        rtol=_ENCODED_ROUNDOFF,
                        atol=_ENCODED_ROUNDOFF,
                    )
                ):
                    raise ValueError("extended public TRAIN provenance differs")
            want_raw = train_raw
    if (
        want_raw != train_raw
        or provenance != want
        or len(provenance["case_ids"]) != rows
    ):
        raise ValueError("extended public TRAIN provenance differs")
    with np.load(io.BytesIO(train_raw), allow_pickle=False) as data:
        x, y = data["inputs"], data["targets"]
    if native_x is not None and not np.array_equal(x, native_x):
        raise ValueError("extended encoded public TRAIN inputs differ")
    x.setflags(write=False)
    y.setflags(write=False)
    return {
        "train": train_raw,
        "inputs": x,
        "targets": y,
        "case_ids": tuple(provenance["case_ids"]),
        "provenance": provenance,
    }


def load_extended_train(name: str, challenge_id: str) -> dict:
    """One extended TRAIN by name (a native one for a sealed adapter's measurement); refuses until it is frozen."""
    if name in FRESH_LAMBDA:
        return _load_fresh(name, challenge_id)
    if name in MAGNET_TRAIN:
        return _load_magnet(name, challenge_id)
    if name in MOTOR19_TRAIN:
        return _load_motor19(name, challenge_id)
    return _load_extended(name, challenge_id)


def load_public_train(challenge_id: str, version: str | None = None) -> dict:
    """Load only pinned DEVELOPMENT bytes; never admit an evaluation role.
    `version` selects the encoded TRAIN where that version uses it
    (`ENCODED_VERSIONS`), an extended TRAIN where it names one (`EXTENDED`),
    otherwise the native TRAIN, as for every version before. Each version
    declares its TRAIN in the version registry, so Cooling 1.4 names 1.3's
    encoded TRAIN itself; a registered version naming a TRAIN this loader does
    not serve refuses. A version a build row serves has that module's TRAIN."""
    if version is not None:
        built = _built(challenge_id, version)
        if built is not None:
            return built.load_public_train(challenge_id, version)
    name = _train_name(challenge_id, version)
    if name in FRESH_LAMBDA:
        return _load_fresh(name, challenge_id)
    if name in MAGNET_TRAIN:
        return _load_magnet(name, challenge_id)
    if name in MOTOR19_TRAIN:
        return _load_motor19(name, challenge_id)
    if name in EXTENDED:
        return _load_extended(name, challenge_id)
    if (challenge_id, version) in ENCODED_VERSIONS:
        return _load_encoded(challenge_id)
    challenge, domain, count = _source(challenge_id)
    train_name, provenance_name = _ARTIFACTS[challenge_id]
    train_raw = (_DATA / train_name).read_bytes()
    provenance_raw = (_DATA / provenance_name).read_bytes()
    train_sha, provenance_sha = _PINNED[challenge_id]
    if _sha(train_raw) != train_sha or _sha(provenance_raw) != provenance_sha:
        raise ValueError("public numeric TRAIN artifact identity differs")
    provenance = json.loads(
        provenance_raw, object_pairs_hook=_pairs, parse_constant=_nonfinite
    )
    if (
        type(provenance) is not dict
        or provenance.get("schema") != _SCHEMA
        or provenance.get("scope") != _SCOPE
        or provenance.get("challenge")
        != {"id": challenge_id, "version": challenge.CHALLENGE.version}
        or provenance.get("native_identity") != challenge.IDENTITY
        or provenance.get("source_schema") != _SOURCE_SCHEMAS[challenge_id]
        or provenance.get("source_sha256") != "sha256:" + challenge.TRAIN_SHA256
        or provenance.get("train_sha256") != "sha256:" + train_sha
        or provenance.get("transformation_version") != "native-jsonl-to-float64-npz-v1"
        or provenance.get("case_ids") != [f"train-{i:04d}" for i in range(count)]
        or provenance.get("numeric_interface")
        != numeric_interface_document(challenge_id)
    ):
        raise ValueError("public numeric TRAIN provenance differs")
    with zipfile.ZipFile(io.BytesIO(train_raw)) as archive:
        members = archive.infolist()
        if (
            len(members) != 2
            or {member.filename for member in members} != {"inputs.npy", "targets.npy"}
            or any(
                member.compress_type != zipfile.ZIP_STORED or member.flag_bits & 1
                for member in members
            )
        ):
            raise ValueError("public numeric TRAIN members differ")
    with np.load(io.BytesIO(train_raw), allow_pickle=False) as data:
        if set(data.files) != {"inputs", "targets"}:
            raise ValueError("public numeric TRAIN arrays differ")
        x, y = data["inputs"], data["targets"]
    width = max(
        end for _, end in provenance["numeric_interface"]["target_slices"].values()
    )
    if (
        x.shape != (count, len(domain.INPUTS))
        or y.shape != (count, width)
        or x.dtype != np.dtype("<f8")
        or y.dtype != np.dtype("<f8")
        or not np.isfinite(x).all()
        or not np.isfinite(y).all()
    ):
        raise ValueError("public numeric TRAIN tensor differs")
    x.setflags(write=False)
    y.setflags(write=False)
    return {
        "train": train_raw,
        "inputs": x,
        "targets": y,
        "case_ids": tuple(provenance["case_ids"]),
        "provenance": provenance,
    }


def _load_encoded(challenge_id: str) -> dict:
    _source(challenge_id)
    train_name, provenance_name = _ENCODED_ARTIFACTS[challenge_id]
    train_raw = (_DATA / train_name).read_bytes()
    provenance_raw = (_DATA / provenance_name).read_bytes()
    train_sha, provenance_sha = _ENCODED_PINNED[challenge_id]
    if _sha(train_raw) != train_sha or _sha(provenance_raw) != provenance_sha:
        raise ValueError("encoded public TRAIN artifact identity differs")
    provenance = json.loads(provenance_raw, object_pairs_hook=_pairs)
    source = load_public_train(challenge_id)
    if (
        type(provenance) is not dict
        or provenance.get("schema") != _ENCODED_SCHEMA
        or provenance.get("encoding") != _cooling_encoding()
        or provenance.get("source_train_sha256") != source["provenance"]["train_sha256"]
        or provenance.get("train_sha256") != "sha256:" + train_sha
        or provenance.get("case_ids") != list(source["case_ids"])
        or provenance.get("numeric_interface")
        != numeric_interface_document(challenge_id, _cooling_encoding())
    ):
        raise ValueError("encoded public TRAIN provenance differs")
    with np.load(io.BytesIO(train_raw), allow_pickle=False) as data:
        if set(data.files) != {"inputs", "targets"}:
            raise ValueError("encoded public TRAIN arrays differ")
        x, y = data["inputs"], data["targets"]
    if (
        x.shape != source["inputs"].shape
        or y.shape != source["targets"].shape
        or x.dtype != np.dtype("<f8")
        or y.dtype != np.dtype("<f8")
        or not np.array_equal(x, source["inputs"])
        or not np.isfinite(y).all()
    ):
        raise ValueError("encoded public TRAIN tensor differs")
    x.setflags(write=False)
    y.setflags(write=False)
    return {
        "train": train_raw,
        "inputs": x,
        "targets": y,
        "case_ids": tuple(provenance["case_ids"]),
        "provenance": provenance,
    }
