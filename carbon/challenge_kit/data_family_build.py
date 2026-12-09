"""The shared build module of a family registered by data: every `exam_build.FUNCTIONS` served from one facts file.

A new family used to need its own build module (``carbon/<family>_build.py``) that mostly restated facts: its TRAIN, names,
units, schemas, physics text and error scale (C4, case-procs NEW_FAMILY_REGISTRY_ROW_PLAN T1). With this module the
version's ``exam_registry.json`` build row names THIS module and its sha256, as any build module, plus
``facts: {path, sha256}``: a JSON document (`FACTS_SCHEMA`) under the repository root. Its sha256 is checked before a
byte of it is read as facts, the same trust rule as the module pin (`exam_build`, `pinned_module`); each file it names
(TRAIN, practice bank, solver evidence) is pinned by its own sha256 and sits in the facts file's directory or below it.

What the facts hold (`_FIELDS`):

- ``scope``: the version's public scope string, ``PUBLIC_..._DEVELOPMENT_ONLY`` style;
- ``schemas``: ``{interface, limits, resources}``, the version's own document schema names;
- ``train``: ``{path, sha256, dtype}``, an npz of ``inputs`` and ``targets`` (`physical_public_train._npz`), ``dtype``
  ``<f4`` or ``<f8``;
- ``practice``: ``{path, sha256}``, an npz of ``inputs`` and ``references``, the public practice bank;
- ``solver_evidence``: ``{path, sha256}``, the practice bank's solver evidence bytes;
- ``inputs`` and ``outputs``: ``{names, units}``;
- ``physics_contract``, ``important_limit_definition``, ``design_objective``: the public role documents as published
  (C4 finding 1: `physical_dual_pack` reads the last two from the build module);
- ``error_scale``: the practice error scale (`direct_campaign.registered`), ``scales`` one per output;
- ``train_format``: the TRAIN file's one-line description;
- ``pool`` (may be left out): what only the family's pool-only exam reads (`carbon.scoring.data_family_pool`, T2);
- ``trust`` (may be left out): the version's self-trust registration, exactly the build row's ``trust`` block
  (``derive`` pin, ``sigma_floor`` one per trust output, ``epochs``, ``learning_rate``), checked as `exam_build` checks
  it; the build row must then carry the same block and ``graph_spec.trust_outputs`` equal to its sigma_floor count, and
  a row without trust must have facts without it. ``sigma_floor`` is a reserved value: a real version keeps HUMAN_INPUT
  there until it is registered, which refuses here (a number is required), so nothing is served on a guess;
- ``practice_measurement`` (may be left out): ``{module, sha256, components}``, a pinned public module whose
  ``summary(predictions, references, train_rows)`` (rows as lists, the version's own outputs order) returns at least
  ``score`` (the aggregate error) and ``components`` (``{name: error}``), and ``components`` the ``[[name, label], ...]``
  it reports, in order. Left out, the measurement below; given, that module's (a Motor practice keeps its own rule);
- ``unit_labels`` (may be left out): ``{unit: label}`` for units of the inputs and outputs that
  `direct_campaign.contracts.UNIT_LABELS` does not name, each label a lower-case clause word (``watt_per_metre_kelvin``);
  `unit_labels` serves it, ``{}`` when left out.

No value is chosen here: a missing or malformed field refuses (`DataFamilyRefused`, Carbon's registration fault, never
the miner's), and the module serves nothing for a version whose build row has no facts. Host side only, as every build
module. The practice measurement is mean and worst of the scaled absolute error, the worst being the aggregate (the
synthetic fixture's form); a family wanting another one keeps its own module.
"""

from __future__ import annotations

import functools
import hashlib
import io
import json
import re
from pathlib import Path, PurePosixPath

import numpy as np

import carbon
from carbon.challenge_registry.exam_build import ExamBuildRefused
from carbon.development_session.profile import canonical, digest

SCOPE = "PUBLIC_DATA_FAMILY_DEVELOPMENT_ONLY"
FACTS_SCHEMA = "carbon.data-family-facts.v1"
PRACTICE_COMPONENTS = (("mean", "Mean error"), ("worst", "Worst error"))
_FIELDS = {
    "schema",
    "challenge",
    "version",
    "scope",
    "schemas",
    "train",
    "practice",
    "solver_evidence",
    "inputs",
    "outputs",
    "physics_contract",
    "important_limit_definition",
    "design_objective",
    "error_scale",
    "train_format",
}
_OPTIONAL = {"pool", "trust", "unit_labels", "practice_measurement", "state_space", "policy"}
_STATESPACE = {"kind", "d_theta", "d_obs0", "d_u", "d_y", "horizon", "dt_s"}
_POLICY = {"kind", "d_theta", "d_obs", "d_ref", "d_u", "d_y", "horizon", "dt_s"}
#: The keys of a facts file's optional pinned practice measurement (`practice_summary`).
_MEASUREMENT = {"module", "sha256", "components"}
_SCHEMAS = {"interface", "limits", "resources"}
_DTYPES = {"<f4": "float32", "<f8": "float64"}
_SHA = re.compile(r"[0-9a-f]{64}")
_SCOPE = re.compile(r"PUBLIC_[A-Z0-9_]+_DEVELOPMENT_ONLY")
_LABEL = re.compile(r"[a-z][a-z0-9_]*")
#: The repository root: a facts path is relative to it (found from the package, importing nothing more).
_ROOT = Path(carbon.__path__[0]).resolve().parent


class DataFamilyRefused(ExamBuildRefused):
    """A data family's facts are missing, malformed or differ from their pin: Carbon's registration fault, refused as
    every build row fault is (`exam_build.ExamBuildRefused`), never a recipe refusal."""


def _need(condition, reason) -> None:
    if not condition:
        raise DataFamilyRefused(reason)


def _inside(base: Path, relative) -> Path:
    _need(type(relative) is str and relative, "facts_path")
    pure = PurePosixPath(relative)
    _need(not pure.is_absolute() and ".." not in pure.parts, "facts_path_outside")
    return base.joinpath(*pure.parts)


def _pinned_bytes(base: Path, block, name) -> bytes:
    _need(
        type(block) is dict
        and set(block) >= {"path", "sha256"}
        and type(block["sha256"]) is str
        and _SHA.fullmatch(block["sha256"]),
        f"facts_{name}_block",
    )
    try:
        raw = _inside(base, block["path"]).read_bytes()
    except OSError as error:
        raise DataFamilyRefused(f"facts_{name}_unreadable") from error
    _need(hashlib.sha256(raw).hexdigest() == block["sha256"], f"facts_{name}_sha256")
    return raw


def _names_units(block, name) -> tuple:
    _need(type(block) is dict and set(block) == {"names", "units"}, f"facts_{name}")
    names, units = block["names"], block["units"]
    _need(
        type(names) is list
        and type(units) is list
        and names
        and len(names) == len(units)
        and len(set(names)) == len(names)
        and all(type(v) is str and v for v in names + units),
        f"facts_{name}",
    )
    # Each name becomes a public clause object id of the version's direct contracts (`direct_campaign.contracts`),
    # which takes only the canonical identifier grammar: refused here, at registration, never at a miner's campaign.
    _need(all(_canonical(v) for v in names), "facts_names_not_canonical")
    return tuple(names), tuple(units)


def _canonical(value: str) -> bool:
    from carbon.registry.model import validate_canonical_identifier

    try:
        validate_canonical_identifier(value, "name")
    except (TypeError, ValueError):
        return False
    return True


def _is_statespace_facts(facts: dict) -> bool:
    return isinstance(facts.get("state_space"), dict)


def _is_policy_facts(facts: dict) -> bool:
    return isinstance(facts.get("policy"), dict)


def _check_policy(pol: dict, n_in: int, n_out: int) -> None:
    _need(
        type(pol) is dict and _POLICY <= set(pol) <= (_POLICY | {"d_xi"}),
        "facts_policy",
    )
    _need(pol["kind"] == "policy", "facts_policy")
    for k in ("d_theta", "d_obs", "d_ref", "d_u", "d_y", "horizon"):
        _need(type(pol[k]) is int and pol[k] > 0, "facts_policy")
    if "d_xi" in pol:
        _need(type(pol["d_xi"]) is int and pol["d_xi"] >= 0, "facts_policy")
    dt = pol["dt_s"]
    _need(
        type(dt) in (int, float)
        and not isinstance(dt, bool)
        and np.isfinite(dt)
        and dt > 0,
        "facts_policy",
    )
    _need(
        n_in == pol["d_theta"] + pol["d_obs"] + pol["d_ref"] and n_out == pol["d_y"],
        "facts_policy_dims",
    )


def _arrays_policy(raw: bytes, target_keys: tuple[str, ...], name: str) -> tuple:
    from carbon.jax_exam_v3.contract_v3 import PolicyInputs

    try:
        with np.load(io.BytesIO(raw), allow_pickle=False) as found:
            files = set(found.files)
            tkey = next((k for k in target_keys if k in files), None)
            _need(
                tkey is not None and files == {"theta", "obs_0", "ref_seq", tkey},
                f"facts_{name}_members",
            )
            return PolicyInputs(found["theta"], found["obs_0"], found["ref_seq"]), found[tkey]
    except (ValueError, OSError) as error:
        raise DataFamilyRefused(f"facts_{name}_npz") from error


def _shaped_policy(
    inputs: tuple,
    targets: np.ndarray,
    pol: dict,
    dtype: str,
    name: str,
    *,
    allow_nan_rows: bool,
) -> None:
    _shaped_statespace(
        inputs,
        targets,
        {
            "d_theta": pol["d_theta"],
            "d_obs0": pol["d_obs"],
            "d_u": pol["d_ref"],
            "d_y": pol["d_y"],
            "horizon": pol["horizon"],
        },
        dtype,
        name,
        allow_nan_rows=allow_nan_rows,
    )


def _check_statespace(ss: dict, n_in: int, n_out: int) -> None:
    _need(type(ss) is dict and set(ss) == _STATESPACE, "facts_state_space")
    _need(ss["kind"] == "state_space", "facts_state_space")
    for k in ("d_theta", "d_obs0", "d_u", "d_y", "horizon"):
        _need(type(ss[k]) is int and ss[k] > 0, "facts_state_space")
    dt = ss["dt_s"]
    _need(
        type(dt) in (int, float)
        and not isinstance(dt, bool)
        and np.isfinite(dt)
        and dt > 0,
        "facts_state_space",
    )
    _need(
        n_in == ss["d_theta"] + ss["d_obs0"] + ss["d_u"] and n_out == ss["d_y"],
        "facts_state_space_dims",
    )


def _arrays_statespace(raw: bytes, target_keys: tuple[str, ...], name: str) -> tuple:
    try:
        with np.load(io.BytesIO(raw), allow_pickle=False) as found:
            files = set(found.files)
            tkey = next((k for k in target_keys if k in files), None)
            _need(
                tkey is not None and files == {"theta", "obs_0", "u_seq", tkey},
                f"facts_{name}_members",
            )
            return (found["theta"], found["obs_0"], found["u_seq"]), found[tkey]
    except (ValueError, OSError) as error:
        raise DataFamilyRefused(f"facts_{name}_npz") from error


def _shaped_statespace(
    inputs: tuple,
    targets: np.ndarray,
    ss: dict,
    dtype: str,
    name: str,
    *,
    allow_nan_rows: bool,
) -> None:
    th, ob, us = inputs
    n = th.shape[0] if th.ndim >= 1 else 0
    _need(
        th.ndim == 2
        and ob.ndim == 2
        and us.ndim == 3
        and targets.ndim == 3
        and n > 0
        and ob.shape == (n, ss["d_obs0"])
        and th.shape == (n, ss["d_theta"])
        and us.shape == (n, ss["horizon"], ss["d_u"])
        and targets.shape == (n, ss["horizon"], ss["d_y"])
        and th.dtype.str == dtype
        and ob.dtype.str == dtype
        and us.dtype.str == dtype
        and targets.dtype.str == dtype
        and np.all(np.isfinite(th))
        and np.all(np.isfinite(ob))
        and np.all(np.isfinite(us)),
        f"facts_{name}_shape",
    )
    if np.all(np.isfinite(targets)):
        return
    _need(allow_nan_rows, f"facts_{name}_shape")
    finite = np.isfinite(targets)
    present = finite.all(axis=(1, 2))
    _need(
        not (finite.any(axis=(1, 2)) != present).any() and present.any(),
        f"facts_{name}_shape",
    )


def _arrays(raw: bytes, first: str, second: str, name: str) -> tuple:
    try:
        with np.load(io.BytesIO(raw), allow_pickle=False) as found:
            _need(set(found.files) == {first, second}, f"facts_{name}_members")
            return found[first], found[second]
    except (ValueError, OSError) as error:
        raise DataFamilyRefused(f"facts_{name}_npz") from error


@functools.lru_cache(maxsize=16)
def _read(path: str, sha256: str) -> dict:
    """The checked facts of one pinned file (read once per pin: the file is add-only by its sha)."""
    facts_file = _inside(_ROOT, path)
    try:
        raw = facts_file.read_bytes()
    except OSError as error:
        raise DataFamilyRefused("facts_unreadable") from error
    _need(hashlib.sha256(raw).hexdigest() == sha256, "facts_sha256")
    try:
        facts = json.loads(raw)
    except ValueError as error:
        raise DataFamilyRefused("facts_not_json") from error
    _need(
        type(facts) is dict and set(facts) - _OPTIONAL == _FIELDS,
        "facts_fields",
    )
    if "trust" in facts:
        _check_trust(facts["trust"])
    if "practice_measurement" in facts:
        _check_measurement(facts["practice_measurement"])
    _need(facts["schema"] == FACTS_SCHEMA, "facts_schema")
    _need(
        type(facts["scope"]) is str and _SCOPE.fullmatch(facts["scope"]), "facts_scope"
    )
    schemas = facts["schemas"]
    _need(
        type(schemas) is dict
        and set(schemas) == _SCHEMAS
        and all(type(v) is str and v for v in schemas.values()),
        "facts_schemas",
    )
    for role in ("physics_contract", "important_limit_definition", "design_objective"):
        _need(type(facts[role]) is dict and facts[role], f"facts_{role}")
    _need(
        type(facts["train_format"]) is str and facts["train_format"],
        "facts_train_format",
    )
    inputs, input_units = _names_units(facts["inputs"], "inputs")
    outputs, output_units = _names_units(facts["outputs"], "outputs")
    labels = facts.get("unit_labels", {})
    _need(
        type(labels) is dict
        and ("unit_labels" not in facts or labels)
        and set(labels) <= set(input_units + output_units)
        and all(type(v) is str and _LABEL.fullmatch(v) for v in labels.values()),
        "facts_unit_labels",
    )
    base = facts_file.parent
    train = facts["train"]
    _need(
        type(train) is dict and set(train) == {"path", "sha256", "dtype"},
        "facts_train_block",
    )
    _need(train["dtype"] in _DTYPES, "facts_train_dtype")
    train_raw = _pinned_bytes(base, train, "train")
    practice = facts["practice"]
    _need(
        type(practice) is dict and set(practice) == {"path", "sha256"},
        "facts_practice_block",
    )
    practice_raw = _pinned_bytes(base, practice, "practice")
    _need(
        not (_is_statespace_facts(facts) and _is_policy_facts(facts)),
        "facts_fields",
    )
    if _is_statespace_facts(facts):
        ss = facts["state_space"]
        _check_statespace(ss, len(inputs), len(outputs))
        x, y = _arrays_statespace(train_raw, ("targets", "y_seq"), "train")
        _shaped_statespace(x, y, ss, train["dtype"], "train", allow_nan_rows=False)
        px, py = _arrays_statespace(practice_raw, ("references",), "practice")
        _shaped_statespace(px, py, ss, train["dtype"], "practice", allow_nan_rows=True)
    elif _is_policy_facts(facts):
        pol = facts["policy"]
        _check_policy(pol, len(inputs), len(outputs))
        x, y = _arrays_policy(train_raw, ("targets", "y_seq"), "train")
        _shaped_policy(x, y, pol, train["dtype"], "train", allow_nan_rows=False)
        px, py = _arrays_policy(practice_raw, ("references",), "practice")
        _shaped_policy(px, py, pol, train["dtype"], "practice", allow_nan_rows=True)
    else:
        x, y = _arrays(train_raw, "inputs", "targets", "train")
        _shaped(x, y, len(inputs), len(outputs), train["dtype"], "train")
        px, py = _arrays(practice_raw, "inputs", "references", "practice")
        _shaped(px, py, len(inputs), len(outputs), train["dtype"], "practice")
    evidence = facts["solver_evidence"]
    _need(
        type(evidence) is dict and set(evidence) == {"path", "sha256"},
        "facts_solver_evidence_block",
    )
    scale = facts["error_scale"]
    scales = scale.get("scales") if type(scale) is dict else None
    _need(
        type(scales) is dict
        and set(scales) == set(outputs)
        and all(
            type(s) is dict
            and type(s.get("value")) in (int, float)
            and not isinstance(s.get("value"), bool)
            and np.isfinite(s["value"])
            and s["value"] > 0
            for s in scales.values()
        ),
        "facts_error_scale",
    )
    return {
        "facts": facts,
        "inputs": inputs,
        "input_units": input_units,
        "outputs": outputs,
        "output_units": output_units,
        "train_raw": train_raw,
        "train": (x, y),
        "practice": (px, py),
        "solver_evidence": _pinned_bytes(base, evidence, "solver_evidence"),
        "scale": np.array([float(scales[name]["value"]) for name in outputs]),
    }


def read_facts(pin: dict) -> dict:
    """The checked facts of a pin ``{path, sha256}`` (a repository path), read only: the facts document and the input and
    output names and units. The same checks every served function makes; for tools that check a family before it is
    registered (case-procs T3), so none reads a private function."""
    _need(
        type(pin) is dict
        and set(pin) == {"path", "sha256"}
        and type(pin["path"]) is str
        and type(pin["sha256"]) is str
        and _SHA.fullmatch(pin["sha256"]),
        "facts_pin",
    )
    found = _read(pin["path"], pin["sha256"])
    return {
        "facts": json.loads(json.dumps(found["facts"])),
        "inputs": found["inputs"],
        "input_units": found["input_units"],
        "outputs": found["outputs"],
        "output_units": found["output_units"],
    }


def _check_measurement(measurement) -> None:
    """The facts' pinned practice measurement: exactly its keys, a module whose bytes hash to its pin (not imported here),
    and a non-empty list of distinct ``[name, label]`` components."""
    from carbon.challenge_registry import pinned_module

    _need(
        type(measurement) is dict and set(measurement) == _MEASUREMENT,
        "facts_practice_measurement",
    )
    try:
        pinned_module.check({k: measurement[k] for k in ("module", "sha256")})
    except pinned_module.PinnedModuleRefused as error:
        raise DataFamilyRefused("facts_practice_measurement: " + str(error)) from None
    components = measurement["components"]
    _need(
        type(components) is list
        and components
        and all(
            type(item) is list
            and len(item) == 2
            and all(type(text) is str and text for text in item)
            for item in components
        )
        and len({item[0] for item in components}) == len(components),
        "facts_practice_measurement_components",
    )


def _check_trust(trust) -> None:
    """The facts' trust block, as `exam_build` checks a build row's (its count is its own sigma_floor's)."""
    from carbon.challenge_registry import exam_build

    floor = trust.get("sigma_floor") if type(trust) is dict else None
    _need(type(floor) is list and len(floor) >= 1, "facts_trust")
    try:
        exam_build._check_trust(trust, len(floor))
    except exam_build.ExamBuildRefused as error:
        raise DataFamilyRefused("facts_trust: " + str(error)) from None


def _shaped(inputs, targets, n_in, n_out, dtype, name) -> None:
    _need(
        inputs.ndim == 2
        and targets.ndim == 2
        and inputs.shape[0] == targets.shape[0] > 0
        and inputs.shape[1] == n_in
        and targets.shape[1] == n_out
        and inputs.dtype.str == dtype
        and targets.dtype.str == dtype
        and np.all(np.isfinite(inputs))
        and np.all(np.isfinite(targets)),
        f"facts_{name}_shape",
    )


def _of(challenge_id: str, version: str) -> dict:
    """The version's checked facts: its build row must name this module and a facts pin, and the facts its own key."""
    from carbon.challenge_registry import exam_build

    block = exam_build.block(challenge_id, version)
    _need(block is not None and "facts" in block, "facts_not_registered")
    found = _read(block["facts"]["path"], block["facts"]["sha256"])
    facts = found["facts"]
    _need(
        (facts["challenge"], facts["version"]) == (challenge_id, version), "facts_key"
    )
    spec = block["graph_spec"]
    if spec is not None:
        x, y = found["train"]
        if _is_statespace_facts(facts):
            ss = facts["state_space"]
            _need(
                spec.get("kind") == "state_space"
                and spec["train_sha256"] == facts["train"]["sha256"]
                and (
                    spec["rows"],
                    spec["d_theta"],
                    spec["d_obs0"],
                    spec["d_u"],
                    spec["d_y"],
                    spec["horizon"],
                    float(spec["dt_s"]),
                )
                == (
                    x[0].shape[0],
                    ss["d_theta"],
                    ss["d_obs0"],
                    ss["d_u"],
                    ss["d_y"],
                    ss["horizon"],
                    float(ss["dt_s"]),
                )
                and spec["dtype"] == _DTYPES[facts["train"]["dtype"]],
                "facts_differ_from_graph_spec",
            )
        elif _is_policy_facts(facts):
            pol = facts["policy"]
            _need(
                spec.get("kind") == "policy"
                and spec["train_sha256"] == facts["train"]["sha256"]
                and (
                    spec["rows"],
                    spec["d_theta"],
                    spec["d_obs"],
                    spec["d_ref"],
                    spec["d_u"],
                    spec["d_y"],
                    spec["horizon"],
                    float(spec["dt_s"]),
                )
                == (
                    x[0].shape[0],
                    pol["d_theta"],
                    pol["d_obs"],
                    pol["d_ref"],
                    pol["d_u"],
                    pol["d_y"],
                    pol["horizon"],
                    float(pol["dt_s"]),
                )
                and spec["dtype"] == _DTYPES[facts["train"]["dtype"]],
                "facts_differ_from_graph_spec",
            )
        else:
            _need(
                spec.get("kind") not in ("state_space", "policy")
                and spec["train_sha256"] == facts["train"]["sha256"]
                and (spec["rows"], spec["inputs"], spec["outputs"])
                == (x.shape[0], x.shape[1], y.shape[1])
                and spec["dtype"] == _DTYPES[facts["train"]["dtype"]],
                "facts_differ_from_graph_spec",
            )
    trust = facts.get("trust")
    trust_outputs = 0 if spec is None else spec["trust_outputs"]
    _need(
        block.get("trust") == trust
        and trust_outputs == (0 if trust is None else len(trust["sigma_floor"])),
        "facts_trust_differs_from_build_row",
    )
    return found


def _train_digest(found) -> str:
    return "sha256:" + found["facts"]["train"]["sha256"]


def load_public_train(challenge_id: str, version: str) -> dict:
    found = _of(challenge_id, version)
    inputs, targets = found["train"]
    if isinstance(inputs, tuple):
        copied = (
            type(inputs)(*(a.copy() for a in inputs))
            if hasattr(inputs, "_fields")
            else tuple(a.copy() for a in inputs)
        )
        n_rows = inputs[0].shape[0]
    else:
        copied = inputs.copy()
        n_rows = inputs.shape[0]
    return {
        "train": found["train_raw"],
        "inputs": copied,
        "targets": targets.copy(),
        "case_ids": tuple(f"train-{index:04d}" for index in range(n_rows)),
        "provenance": {"train_sha256": _train_digest(found)},
    }


def interface_document(challenge_id: str, version: str) -> dict:
    found = _of(challenge_id, version)
    facts = found["facts"]
    return {
        "schema": facts["schemas"]["interface"],
        "challenge": {"id": challenge_id, "version": version},
        "train_dtype": facts["train"]["dtype"],
        "input": {
            "names": list(found["inputs"]),
            "units": list(found["input_units"]),
            "shape": [len(found["inputs"])],
        },
        "output": {
            "names": list(found["outputs"]),
            "units": list(found["output_units"]),
            "shape": [len(found["outputs"])],
        },
    }


def construction_limits_document(challenge_id: str, version: str) -> dict:
    from carbon.challenge_kit import served_versions, version_registry
    from carbon.challenge_kit.task_wall_overrides import total_wall_seconds
    from carbon.development_session import graph_adapters
    from carbon.development_session.research_carrier import (
        LIBRARY_BUILD_PROVENANCE,
        _worker_profile,
    )

    found = _of(challenge_id, version)
    facts = found["facts"]
    wall = version_registry.entry(challenge_id, version).rebuild_wall_seconds
    profile = _worker_profile(
        None,
        LIBRARY_BUILD_PROVENANCE,
        served_versions.worker_resources(challenge_id, version),
        rebuild_wall_seconds=wall,
    ).body
    return {
        "schema": facts["schemas"]["limits"],
        "scope": facts["scope"],
        "challenge": {"id": challenge_id, "version": version},
        "train_cases": int(
            (
                found["train"][0][0]
                if isinstance(found["train"][0], tuple)
                else found["train"][0]
            ).shape[0]
        ),
        "train_dtype": facts["train"]["dtype"],
        "reconstruction_resource_policy": {
            "schema": facts["schemas"]["resources"],
            "cpu_count_max": profile["cpu"]["count"],
            "memory_bytes_max": profile["memory"]["bytes"],
            "swap_bytes_max": profile["memory"]["swap_bytes"],
            "pids_max": profile["pids"],
            "nofile_max": profile["nofile_per_process"],
            "scratch_bytes_max": profile["scratch"]["bytes"],
            "scratch_inodes_max": profile["scratch"]["inodes"],
            "build_wall_seconds_max": profile["deadline_seconds"],
            "inference_wall_seconds_max": profile["deadline_seconds"],
            "total_reconstruction_wall_seconds_max": total_wall_seconds(
                challenge_id, version, wall
            ),
            "network": profile["security"]["network"],
            "cleanup_required": True,
        },
        "graph_training_adapter": graph_adapters.adapter_block(challenge_id, version),
        "training_step_cap": None,
        "training_limit": "build_wall_seconds_max",
        "accuracy_gate": None,
        "live_eligible": False,
    }


def construction_kit(challenge_id: str, version: str) -> dict:
    return {
        "id": challenge_id,
        "version": version,
        "train_digest": _train_digest(_of(challenge_id, version)),
        "interface_digest": digest(
            canonical(interface_document(challenge_id, version))
        ),
        "construction_limits_digest": digest(
            canonical(construction_limits_document(challenge_id, version))
        ),
    }


def trusted_material(challenge_id: str, version: str) -> dict:
    facts = _of(challenge_id, version)["facts"]
    return {
        "limits_document": construction_limits_document(challenge_id, version),
        "limits_schema": facts["schemas"]["limits"],
        "scope": facts["scope"],
        "resource_schema": facts["schemas"]["resources"],
    }


def development_bank(challenge_id: str, version: str) -> dict:
    found = _of(challenge_id, version)
    inputs, references = found["practice"]
    if isinstance(inputs, tuple):
        copied = (
            type(inputs)(*(a.copy() for a in inputs))
            if hasattr(inputs, "_fields")
            else tuple(a.copy() for a in inputs)
        )
        rows = inputs[0].shape[0]
    else:
        copied = inputs.copy()
        rows = inputs.shape[0]
    return {
        "case_ids": tuple(f"practice-{index:04d}" for index in range(rows)),
        "cohorts": ("practice",) * rows,
        "inputs": copied,
        "references": references.copy(),
        "reference_records": [{"status": "OK"}] * rows,
        "solver_evidence": found["solver_evidence"],
    }


def unit_labels(challenge_id: str, version: str) -> dict:
    """The version's own unit labels ``{unit: label}`` (the facts' ``unit_labels``, ``{}`` when left out): the units its
    names use that `contracts.UNIT_LABELS` does not (read by `registered`)."""
    return dict(_of(challenge_id, version)["facts"].get("unit_labels", {}))


def physics_contract(challenge_id: str, version: str) -> dict:
    return json.loads(
        json.dumps(_of(challenge_id, version)["facts"]["physics_contract"])
    )


def public_roles(challenge_id: str, version: str) -> dict:
    found = _of(challenge_id, version)
    facts = found["facts"]
    return {
        "construction_kit": canonical(construction_kit(challenge_id, version)),
        "interface": canonical(interface_document(challenge_id, version)),
        "train": found["train_raw"],
        "physics_contract": canonical(facts["physics_contract"]),
        "important_limit_definition": canonical(facts["important_limit_definition"]),
        "design_objective": canonical(facts["design_objective"]),
    }


# -- the practice measurement (`direct_campaign.registered.FUNCTIONS`)


def train_facts(challenge_id: str, version: str) -> dict:
    found = _of(challenge_id, version)
    facts = found["facts"]
    return {
        "train_cases": int(
            (
                found["train"][0][0]
                if isinstance(found["train"][0], tuple)
                else found["train"][0]
            ).shape[0]
        ),
        "train_dtype": facts["train"]["dtype"],
        "train_provenance_sha256": _train_digest(found),
        "file": "train.npz",
        "format": facts["train_format"],
    }


def error_scale(challenge_id: str, version: str) -> dict:
    return json.loads(json.dumps(_of(challenge_id, version)["facts"]["error_scale"]))


def practice_components(challenge_id: str, version: str) -> tuple:
    """The version's practice components ``((name, label), ...)``: its pinned measurement's, else `PRACTICE_COMPONENTS`."""
    measurement = _of(challenge_id, version)["facts"].get("practice_measurement")
    if measurement is None:
        return PRACTICE_COMPONENTS
    return tuple(tuple(item) for item in measurement["components"])


def practice_summary(challenge_id: str, version: str, rows, material: dict) -> dict:
    found = _of(challenge_id, version)
    measurement = found["facts"].get("practice_measurement")
    if measurement is not None:
        from carbon.challenge_registry import pinned_module

        module = pinned_module.load({k: measurement[k] for k in ("module", "sha256")})
        result = module.summary(
            [[float(v) for v in row] for row in rows],
            [[float(v) for v in row] for row in material["practice_reference"]],
            [[float(v) for v in row] for row in found["train"][1]],
        )
        return {
            "cases": len(rows),
            "n_scored": len(rows),
            "aggregate_error": float(result["score"]),
            "components": {
                name: float(result["components"][name])
                for name, _label in measurement["components"]
            },
        }
    errors = np.abs(np.asarray(rows) - material["practice_reference"]) / found["scale"]
    components = {"mean": float(errors.mean()), "worst": float(errors.max())}
    return {
        "cases": len(rows),
        "n_scored": len(rows),
        "aggregate_error": components["worst"],
        "components": components,
    }
