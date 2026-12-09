"""Graph route v2: one Challenge-neutral graph training adapter for every
Challenge's own graph (owner: "No carbon limits please!"; Launchpad sweep
rows L9-L12, LP_GRAPH_ROUTE_V2_BRIEF_20261023).

It sits beside `physical_graph_adapter` (v1), which F08 1.4 and F02 2.3 keep
byte for byte, with its own pinned trainer (`physical_graph_trainer_v2`) and
ensemble state (`physical_graph_state_v2`). What it adds, for each version
registered in `SPECS`:

1. per-output loss weights (`configuration.output_weights`);
2. ensembles whose members each train the miner's graph on a chosen subset of
   the outputs, with their own seed and, optionally, their own training
   settings, combined per output (`configuration.ensemble`);
3. any number of members: only the build's registered resource limits (wall
   time, memory) bound them;
4. training settings bounded only by structure: a finite rate, betas below
   one, a batch no larger than the selected TRAIN rows, a train fraction
   above zero, and the loss, optimizer and learning-rate curve the trainer
   implements.

What stays (keep list): the output dtype, the interface's (`<f4` on F08 and
F02, `<f8` on Motor and Cooling) - the graph's own computation precision is
the miner's (Validator, 2026-10-23); batch at most the
selected TRAIN rows; train_fraction above zero; containment and constant
bytes (the allowlist); no pretrained state (the recipe); identity bindings.
A loss graph over the training batch, with the model's parameters as inputs, may ride
with the forward graph and replaces the menu loss (`level4.loss.check_batch`).

It runs inside the isolated build worker with only its staged modules, so the
Challenge constants are kept here, not imported (a test holds them equal to
each Challenge's TRAIN). Nothing here is an evaluation, a qualification or
LIVE authority; the values are DEVELOPMENT values.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import physical_graph_state_v2
from .construction_recipe import ConstructionRecipe, RecipeRefused, graph_workspace

ADAPTER_SCHEMA = "carbon.physical-graph-training-adapter.v2"
OUTPUT_FORMAT = "carbon.numeric-graph.v1"
PROCEDURE_SCHEMA = "carbon.construction-recipe.v1"
INPUT_NAME = "inputs/features"
TRAINER_MODULE = "carbon.development_session.physical_graph_trainer_v2"
TRAINER_PATH = "carbon/development_session/physical_graph_trainer_v2.py"
#: The v2 trainer's source sha256 (a test re-hashes it). A change to the
#: trainer is a new digest, so a new version.
TRAINER_SHA256 = "8379cbc3b876ed9bc33624ff54a52f26459a34a4791c258c1fa377048e07f543"
TRAINER_PIN = (TRAINER_PATH, TRAINER_SHA256)
#: The v3 trainer (`physical_graph_trainer_v3`: v2 plus the construction-only
#: knobs, every default bit-identical to v2), pinned only by the versions whose
#: Spec names it (`Spec.trainer`). A change to it is a new digest, so a new version.
TRAINER_V3_MODULE = "carbon.development_session.physical_graph_trainer_v3"
TRAINER_V3_PATH = "carbon/development_session/physical_graph_trainer_v3.py"
TRAINER_V3_SHA256 = "460d8678c2df31aba6df9109b49e913fa3ab45e622f313d176729ef94f802875"
TRAINER_V3_PIN = (TRAINER_V3_PATH, TRAINER_V3_SHA256)
#: The v4 trainer (`physical_graph_trainer_v4`, SELF_TRUST H3d-2b): the two-phase trust trainer. It wraps the version's own pinned
#: trainer (v2 or v3) UNCHANGED, so it is named only by a TRUST version's adapter block (`adapter_block()["trust"]`): no other
#: version's block, limits digest or trainer entry moves.
TRAINER_V4_MODULE = "carbon.development_session.physical_graph_trainer_v4"
TRAINER_V4_PATH = "carbon/development_session/physical_graph_trainer_v4.py"
TRAINER_V4_SHA256 = "30670e9b3a457faf588237896c8152e855c3c5c6712ceb2007f44a680eb8a709"
TRAINER_V4_PIN = (TRAINER_V4_PATH, TRAINER_V4_SHA256)
#: The v5 trainer (`physical_graph_trainer_v5`: v3 plus the fill-only column rule, 5 Dec 2026), pinned only by the versions
#: whose Spec names it. v2, v3 and v4 keep their bytes, so no other version's limits digest moves.
TRAINER_V5_MODULE = "carbon.development_session.physical_graph_trainer_v5"
TRAINER_V5_PATH = "carbon/development_session/physical_graph_trainer_v5.py"
TRAINER_V5_SHA256 = "66bac61e3485725195511d434b2cc107c981c1c9d9dcc188ef90989c508539e6"
TRAINER_V5_PIN = (TRAINER_V5_PATH, TRAINER_V5_SHA256)
#: The v6 trainer (`physical_graph_trainer_v6`) and differentiability gate (`grad_gate_v6`), pinned only by versions
#: whose Spec names trainer "v6".
TRAINER_V6_MODULE = "carbon.development_session.physical_graph_trainer_v6"
TRAINER_V6_PATH = "carbon/development_session/physical_graph_trainer_v6.py"
TRAINER_V6_SHA256 = "eba862f387433f75744ac3102762411c545b914e2bd088e54e7ff1499e7022b3"
TRAINER_V6_PIN = (TRAINER_V6_PATH, TRAINER_V6_SHA256)
GRAD_GATE_V6_MODULE = "carbon.development_session.grad_gate_v6"
GRAD_GATE_V6_PATH = "carbon/development_session/grad_gate_v6.py"
GRAD_GATE_V6_SHA256 = "1a254b435f26fdc399a32f1885945caca5a8b594cbf28bfb8bd821a4d7a969f3"
#: Every trainer a Spec may pin: ``{name: (module, path, sha256)}``.
TRAINERS = {
    "v2": (TRAINER_MODULE, TRAINER_PATH, TRAINER_SHA256),
    "v3": (TRAINER_V3_MODULE, TRAINER_V3_PATH, TRAINER_V3_SHA256),
    "v5": (TRAINER_V5_MODULE, TRAINER_V5_PATH, TRAINER_V5_SHA256),
    "v6": (TRAINER_V6_MODULE, TRAINER_V6_PATH, TRAINER_V6_SHA256),
}
#: The trainers with v3's surfaces and row layout (v5/v6 extend v3).
V3_TRAINERS = ("v3", "v5", "v6")
#: What the limits say each trainer standardises targets over: v2 and v3 the seed-dependent selected rows (their text,
#: unchanged), v5 and v6 every public TRAIN row (fixed, so a graph can standardise with the same public constants).
TARGET_STANDARDISATION = {
    "v2": "per_column_selected_train_rows",
    "v3": "per_column_selected_train_rows",
    "v5": "per_column_all_train_rows",
    "v6": "per_column_all_train_rows",
}
CODE = "graph_route_"
#: A graph recipe may carry a loss graph over the whole training batch with the
#: model's parameters as inputs (`carbon.level4.loss.check_batch`); it replaces the
#: menu loss (OWNER-GRAPH-OPS-OPEN-01, Validator row 3: the loss trains on TRAIN
#: only and the grade uses the Challenge's own metric).
LOSS_OVERRIDE = "batch"
#: What the limits say about the trainer's loss.
TRAINER_LOSS_TEXT = (
    "per-output weighted, over the member's outputs, or the recipe's own loss graph "
    "over the training batch (outputs and targets in standardised units, the "
    "batch's inputs, the parameters)"
)

#: Each surface's (kind, default): the structural bound is the kind's.
#:   uint     an integer, at least `low` (steps 1, warmup 0, batch 1)
#:   finite   a finite number of either sign (a rate: zero or below harms no exam
#:            and no grade, only the miner's own result; Validator 2026-10-25)
#:   positive a finite number above zero
#:   nonneg   a finite number, zero or more
#:   below1   a finite number in [0, 1)
#:   unit     a finite number in [0, 1]
#:   choice   one of the listed values
#: `steps` and `warmup_steps` have no cap: the build wall time bounds them
#: (OWNER-REBUILD-TIME-LIMIT-01). `batch_size` is capped by the selected TRAIN
#: rows (`graph_route_batch_exceeds_train`).
TRAIN_SURFACES = {
    "steps": ("uint", 1, 512),
    "batch_size": ("uint", 1, 8),
    "learning_rate": ("finite", None, 0.002),
    "weight_decay": ("nonneg", None, 0.0001),
    "beta1": ("below1", None, 0.9),
    "beta2": ("below1", None, 0.999),
    "adam_epsilon": ("positive", None, 1e-8),
    "warmup_steps": ("uint", 0, 0),
    "loss": ("choice", ("mse", "mae", "huber"), "mse"),
    "huber_delta": ("positive", None, 1.0),
    "optimizer_family": ("choice", ("adamw", "adam", "sgd", "lion"), "adamw"),
    "learning_rate_curve": ("choice", ("constant", "cosine", "linear"), "constant"),
    "min_learning_rate_ratio": ("unit", None, 0.0),
    "clip_norm": ("nonneg", None, 0.0),
}
#: Graph route v2 versions on trainer v3 add these (CV-Motor L12281 (2)(a), L12299
#: (b); Lead 16 Nov 2026). Extra kinds: bool; range (low, high) a finite number
#: inside the closed range; uintrange (low, high) an integer inside it; vector
#: (length) a list of that many finite numbers, none negative, one above zero.
TRAIN_SURFACES_V3_ADDED = {
    "microbatches": ("uintrange", (1, 8), 1),
    "weight_decay_mask": ("choice", ("matrices", "all"), "all"),
    "relative_loss": ("bool", None, False),
    "hard_example_weight": ("range", (0.0, 4.0), 0.0),
    "ema_decay": ("range", (0.0, 0.99999), 0.99),
    "inference_weights": ("choice", ("params", "ema"), "params"),
    "tail_averaging": ("range", (0.0, 0.9), 0.0),
    "polish_steps": ("uintrange", (0, 2000), 0),
    "h1_weight": ("range", (0.0, 10.0), 0.0),
    "h2_weight": ("range", (0.0, 10.0), 0.0),
    "spectral_weight": ("range", (0.0, 10.0), 0.0),
    "time_weighting": ("vector", 60, None),
    "important_region_weight": ("range", (0.0, 10.0), 0.0),
    "important_region_band": ("range", (0.0, 1.0), 0.1),
}
TRAIN_SURFACES_V3 = {**TRAIN_SURFACES, **TRAIN_SURFACES_V3_ADDED}
TRAIN_SURFACES_V6 = {
    **TRAIN_SURFACES_V3,
    "steps": ("uint", 32, 512),
    "learning_rate": ("range", (1e-5, 0.25), 0.002),
}
TRAIN_FRACTION_V6 = ("range", (0.0, 0.85), 0.85)
#: The knobs that shape the menu loss, so cannot meet a recipe's own loss graph.
MENU_LOSS_KNOBS = (
    "relative_loss",
    "hard_example_weight",
    "time_weighting",
    "important_region_weight",
    "h1_weight",
    "h2_weight",
    "spectral_weight",
)
#: A v3 version's still-unserved surfaces: the PDE pair has no Motor definition
#: (CV-Motor L12299 (6)), curriculum is not a public TRAIN-order schedule, and
#: the GPU backend rides the GPU ruling.
UNSERVED_SURFACES_V3 = frozenset(
    {"backend", "curriculum", "pde_weight", "physics_warmup_steps"}
)
#: train_fraction: above zero, at most one (`train_use`).
TRAIN_FRACTION = ("fraction", None, 1.0)
#: Carbon's other registered training surfaces (Burgers' and Battery's train
#: rows): naming one is a capability gap, never the candidate's fault.
UNSERVED_SURFACES = frozenset(
    {
        "backend",
        "curriculum",
        "ema_decay",
        "h1_weight",
        "h2_weight",
        "hard_example_weight",
        "important_region_weight",
        "inference_weights",
        "microbatches",
        "pde_weight",
        "physics_warmup_steps",
        "polish_steps",
        "relative_loss",
        "spectral_weight",
        "tail_averaging",
        "time_weighting",
        "weight_decay_mask",
    }
)
CONFIGURATION_FIELDS = frozenset({"training", "output_weights", "ensemble"})
MEMBER_FIELDS = frozenset({"outputs", "weight", "training"})


@dataclass(frozen=True)
class Spec:
    challenge_id: str
    version: str
    adapter_id: str
    train_use: str
    train_sha256: str
    rows: int
    inputs: int
    outputs: int
    #: The interface dtype of TRAIN, inputs and outputs: "float32" or "float64".
    dtype: str
    #: The predecessor version whose TRAIN, bank and measurement this one
    #: reuses ("predecessor + graph route v2"), recorded, never implied.
    predecessor: str
    #: The trainer this version pins: "v2" or "v3". NO served version pins v3 yet (A18, 16 Nov 2026): moving
    #: Motor 1.8 to v3 moves its construction-limits digest, which would refuse every recipe miners cut
    #: before; v3 opens on a version only with a reviewed legacy-digest route (or on a new version). "v5" (v3 plus the
    #: fill-only column rule, `physical_graph_trainer_v5`) only on a new version.
    trainer: str = "v2"
    #: Trainer v3 or v5 only: the row layout the group-(b) terms read (None = those
    #: surfaces are not offered).
    layout: dict | None = None
    #: Self-trust (SELF_TRUST DESIGN_v2): the number k of trust outputs (derived scored outputs, each with one
    #: log-sigma column) a TRUST interface of this version adds after the `outputs` physics columns. 0 = the version
    #: offers no trust interface: its interface, adapter block and limits bytes are exactly what they were.
    trust_outputs: int = 0
    #: Optional integer-coded discrete input column indices (excluded from continuous differentiability probes under v6).
    discrete_inputs: tuple[int, ...] = ()


#: The graph route v2 versions, each its predecessor's TRAIN and interface
#: (a test holds them equal to the served material). Their train_use ids are
#: the predecessor's TRAIN names: the same TRAIN bytes.
#: Motor 1.8's row: 4 slices x 60 rotor steps (torque, then phase linkages A, B, C)
#: over one 15 deg window; the torque is periodic over it, the linkages are not.
#: `limits` are the public important-limit definition's constraints (a test holds
#: them equal to `motor-important-limit-definition-20261018.json`).
MOTOR_18_LAYOUT = {
    "slices": 4,
    "steps": 60,
    "periodic": [0],
    "spectral_slice": 0,
    "limits": {"min_mean_torque_nm": 4.0, "max_ripple_fraction": 0.3},
}
SPECS = {
    ("f08-ribbed-bracket", "1.5"): Spec(
        "f08-ribbed-bracket",
        "1.5",
        "f08-ribbed-bracket-public-jax-graph-v2",
        "f08-pinned-train-v2",
        "4b28e7490eca34061da1431c6379f0f2e5766ff41aedba968eba41ba84fefe0a",
        287,
        6,
        7,
        "float32",
        "1.4",
    ),
    ("f08-ribbed-bracket", "1.6"): Spec(
        "f08-ribbed-bracket",
        "1.6",
        "f08-ribbed-bracket-public-jax-graph-v2",
        "f08-pinned-train-v2",
        "4b28e7490eca34061da1431c6379f0f2e5766ff41aedba968eba41ba84fefe0a",
        287,
        6,
        7,
        "float32",
        "1.5",
    ),
    ("f08-ribbed-bracket", "1.7"): Spec(
        "f08-ribbed-bracket",
        "1.7",
        "f08-ribbed-bracket-public-jax-graph-v2",
        "f08-pinned-train-v2",
        "4b28e7490eca34061da1431c6379f0f2e5766ff41aedba968eba41ba84fefe0a",
        287,
        6,
        7,
        "float32",
        "1.6",
    ),
    ("f02", "2.4"): Spec(
        "f02",
        "2.4",
        "f02-public-jax-graph-v2",
        "f02-pinned-train40-v2",
        "1201ec5461bfc08ad2ae4522eafc147282f4167e4bb222ed4e798284faa9a4c3",
        40,
        2,
        1,
        "float32",
        "2.3",
    ),
    ("f02", "2.5"): Spec(
        "f02",
        "2.5",
        "f02-public-jax-graph-v2",
        "f02-pinned-train40-v2",
        "1201ec5461bfc08ad2ae4522eafc147282f4167e4bb222ed4e798284faa9a4c3",
        40,
        2,
        1,
        "float32",
        "2.4",
    ),
    ("electric-motor-magnetics", "1.4"): Spec(
        "electric-motor-magnetics",
        "1.4",
        "electric-motor-magnetics-public-jax-graph-v2",
        "motor-dev-train-150-v1",
        "5d27220b8b0c0ccddd013299183118cdce61f205057fe99bceb95c1f52173361",
        150,
        8,
        60,
        "float64",
        "1.3",
    ),
    ("electric-motor-magnetics", "1.5"): Spec(
        "electric-motor-magnetics",
        "1.5",
        "electric-motor-magnetics-public-jax-graph-v2",
        "motor-dev-train-150-v1",
        "5d27220b8b0c0ccddd013299183118cdce61f205057fe99bceb95c1f52173361",
        150,
        8,
        60,
        "float64",
        "1.4",
    ),
    ("electric-motor-magnetics", "1.6"): Spec(
        "electric-motor-magnetics",
        "1.6",
        "electric-motor-magnetics-public-jax-graph-v2",
        "motor-dev-train-150-v1",
        "5d27220b8b0c0ccddd013299183118cdce61f205057fe99bceb95c1f52173361",
        150,
        8,
        60,
        "float64",
        "1.5",
    ),
    ("chip-cold-plate", "1.4"): Spec(
        "chip-cold-plate",
        "1.4",
        "chip-cold-plate-public-jax-graph-v2",
        "cooling-dev-train-400-v2-encoded",
        "2df26b41a2fdba6a6a64921a9d8c357370374d43d313840ea6e8a371920641d0",
        400,
        9,
        32,
        "float64",
        "1.3",
    ),
    ("chip-cold-plate", "1.5"): Spec(
        "chip-cold-plate",
        "1.5",
        "chip-cold-plate-public-jax-graph-v2",
        "cooling-dev-train-400-v2-encoded",
        "2df26b41a2fdba6a6a64921a9d8c357370374d43d313840ea6e8a371920641d0",
        400,
        9,
        32,
        "float64",
        "1.4",
    ),
    ("chip-cold-plate", "1.6"): Spec(
        "chip-cold-plate",
        "1.6",
        "chip-cold-plate-public-jax-graph-v2",
        "cooling-dev-train-400-v2-encoded",
        "2df26b41a2fdba6a6a64921a9d8c357370374d43d313840ea6e8a371920641d0",
        400,
        9,
        32,
        "float64",
        "1.5",
    ),
    ("chip-cold-plate", "1.7"): Spec(
        "chip-cold-plate",
        "1.7",
        "chip-cold-plate-public-jax-graph-v2",
        "cooling-dev-train-400-v2-encoded",
        "2df26b41a2fdba6a6a64921a9d8c357370374d43d313840ea6e8a371920641d0",
        400,
        9,
        32,
        "float64",
        "1.6",
    ),
    ("electric-motor-magnetics", "1.8"): Spec(
        "electric-motor-magnetics",
        "1.8",
        "electric-motor-magnetics-public-jax-graph-v2",
        "motor-dev-train-1p8-v1",
        "de1c73cc3fe22bb5945e02626f982ca83a4f0273a82e6c3d0398c28a2e32fbd4",
        194,
        8,
        240,
        "float64",
        "1.6",
    ),
    # Motor 1.9 (Lead audit #15; exam-motor 5719, 10212; P2): its own 194 public starter designs, 20 inputs (motor19_inputs
    # REV 4: 1.8's 8, br_t, mur_m, magnet_br_scale_1..8, poles, slots) and the 246-wide row (`carbon.motor.row19`: 1.8's
    # 240 curve columns, then six scalars), trainer v3 with the curves on (the 240 curve columns of MOTOR_18_LAYOUT; the
    # scalar tail weighs 1.0) and a 9-output TRUST interface (owner TRUST-REQUIRED-FLOOR0-3EXAMS; model-eval 10253;
    # `physical_graph_trust_registry`).
    ("electric-motor-magnetics", "1.9"): Spec(
        "electric-motor-magnetics",
        "1.9",
        "electric-motor-magnetics-public-jax-graph-v2",
        "motor-dev-train-1p9-v2",
        "ca21e44774d406b8e11d3c83a8879c86843b39913503b159e0450ebc4aa0a787",
        194,
        20,
        246,
        "float64",
        "1.8",
        trainer="v3",
        layout=MOTOR_18_LAYOUT,
        trust_outputs=9,
    ),
    ("chip-cold-plate", "1.8"): Spec(
        "chip-cold-plate",
        "1.8",
        "chip-cold-plate-public-jax-graph-v2",
        "cooling-dev-train-1p8-v1-encoded",
        "5c1e2bed7d381a5ee915fc5c4bb26e43d7c692c9d7dd34d4dfa84a1c327cf223",
        458,
        9,
        32,
        "float64",
        "1.7",
    ),
}
#: The Specs the code declares; every other one comes from the exam registry (`_registered_specs`).
CODE_SPECS = frozenset(SPECS)
#: This module's own tree. A host's has the registry package in it; a build container's has only the staged modules, so
#: which one this is is read from the tree, never from what else a process can import.
_TREE = Path(__file__).resolve().parents[2]
_ON_HOST = (_TREE / "carbon" / "challenge_registry").is_dir()
#: The one file a build container of a registry version is staged with: its Spec (`staged_spec`).
STAGED_SPEC = "graph-spec.json"
_SPEC_FIELDS = (
    "challenge_id",
    "version",
    "adapter_id",
    "train_use",
    "train_sha256",
    "rows",
    "inputs",
    "outputs",
    "dtype",
    "predecessor",
    "trainer",
    "layout",
    "trust_outputs",
)


def staged_spec(spec: Spec) -> bytes:
    """The bytes a build container of a registry version is staged with: exactly its Spec."""
    data = {name: getattr(spec, name) for name in _SPEC_FIELDS}
    if spec.discrete_inputs:
        data["discrete_inputs"] = list(spec.discrete_inputs)
    return json.dumps(
        data,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def _registered_specs() -> dict:
    """The Specs of the versions the exam registry's build rows serve (`exam_build`): on the host, from the rows and the
    version registry; in a build container, which has neither, from the one staged Spec, if any.
    """
    if not _ON_HOST:
        staged = _TREE / STAGED_SPEC
        if not staged.is_file():
            return {}
        fields = json.loads(staged.read_bytes())
        if set(fields) - {"discrete_inputs"} != set(_SPEC_FIELDS):
            raise ValueError("staged graph spec differs")
        if "discrete_inputs" in fields:
            fields["discrete_inputs"] = tuple(fields["discrete_inputs"])
        return {(fields["challenge_id"], fields["version"]): Spec(**fields)}
    from carbon.challenge_kit import version_registry
    from carbon.challenge_registry import exam_build

    found = {}
    for key, row in exam_build.graph_specs().items():
        entry = version_registry.entry(*key)
        row_kwargs = dict(row)
        if "discrete_inputs" in row_kwargs:
            row_kwargs["discrete_inputs"] = tuple(row_kwargs["discrete_inputs"])
        found[key] = Spec(
            *key,
            adapter_id=f"{key[0]}-public-jax-graph-v2",
            train_use=entry.train,
            predecessor=entry.predecessor,
            **row_kwargs,
        )
    return found


# Add-only: a Spec the code declares is never replaced (`exam_build` never reads a row for one). Read once, at import: a
# row refused then has no Spec until the process restarts with a good row, and `spec_for` says so typed.
SPECS.update(
    (key, spec) for key, spec in _registered_specs().items() if key not in CODE_SPECS
)
ADAPTER_IDS = frozenset(spec.adapter_id for spec in SPECS.values())

#: Every closed refusal code this adapter raises: REFUSED (the candidate's),
#: except `graph_route_surface_unserved` and `graph_route_challenge_version_unregistered` (Carbon's GAP: a version
#: with no Spec row is Carbon's missing registration, FAILED_INFRA, never the candidate's; Lead audit #15).
#: Registered in `build_refusal_v2.CODES`.
REFUSED_SUFFIXES = (
    "batch_exceeds_train",
    "ensemble_invalid",
    "input_invalid",
    "loss_unsupported",
    "nonfinite_state",
    "output_unsupported",
    "output_weights_invalid",
    "procedure_invalid",
    "seed_invalid",
    "train_empty",
    "train_invalid",
    "training_field_invalid",
    "training_value_invalid",
    "untrained",
    "v6_forward_latency_exceeded",
    "v6_grad_latency_exceeded",
    "v6_grad_nonfinite",
    "v6_grad_zero",
    "v6_insufficient_calibration_rows",
    "v6_invalid_learning_rate",
    "v6_invalid_steps",
    "v6_jit_compile_timeout",
    "v6_non_float_const_budget_exceeded",
    "v6_param_budget_exceeded",
    "v6_zero_param_movement",
)
GAP_SUFFIXES = ("challenge_version_unregistered", "surface_unserved")


def spec_for(challenge_id: str, version: str) -> Spec:
    """The version's Spec. A version with none is Carbon's gap; one whose registry row is refused raises
    `exam_build.ExamBuildRefused` (Carbon's registration fault, never the candidate's).
    """
    spec = SPECS.get((challenge_id, version))
    if spec is None:
        if _ON_HOST:
            from carbon.challenge_registry import exam_build

            exam_build.block(challenge_id, version)
        raise RecipeRefused(CODE + "challenge_version_unregistered")
    return spec


def selected_rows(spec: Spec, fraction: float) -> int:
    """How many TRAIN rows the trainer selects (`physical_graph_trainer_v2`)."""
    return spec.rows if fraction >= 1.0 else int(spec.rows * fraction)


def _number(value) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _admitted(value, surface) -> bool:
    kind, low, _default = surface
    if kind == "uint":
        return type(value) is int and low <= value < 2**63
    if kind == "finite":
        return _number(value)
    if kind == "positive":
        return _number(value) and value > 0
    if kind == "nonneg":
        return _number(value) and value >= 0
    if kind == "below1":
        return _number(value) and 0 <= value < 1
    if kind == "unit":
        return _number(value) and 0 <= value <= 1
    if kind == "fraction":
        return _number(value) and 0 < value <= 1
    if kind == "bool":
        return type(value) is bool
    if kind == "range":
        return _number(value) and low[0] <= value <= low[1]
    if kind == "uintrange":
        return type(value) is int and low[0] <= value <= low[1]
    if kind == "vector":
        if value is None:
            return True
        return (
            type(value) is list
            and len(value) == low
            and all(_number(v) and v >= 0 for v in value)
            and any(v > 0 for v in value)
        )
    return type(value) is str and value in low


def surfaces_for(spec: Spec) -> dict:
    """The training surfaces a version offers: v2's, v3's, or v6's."""
    if spec.trainer == "v6":
        return TRAIN_SURFACES_V6
    return TRAIN_SURFACES_V3 if spec.trainer in V3_TRAINERS else TRAIN_SURFACES


def _dependencies(values: dict, selected: dict) -> None:
    """Trainer v3's cross-field rules: a supplied field must change the build,
    and a combination the trainer does not define is refused by name."""
    ema = values["inference_weights"] == "ema"
    if "ema_decay" in selected and not ema:
        raise RecipeRefused(CODE + "training_dependency_invalid")
    if values["tail_averaging"] and ema:
        raise RecipeRefused(CODE + "training_dependency_invalid")
    if values["polish_steps"]:
        if ema or values["tail_averaging"]:
            raise RecipeRefused(CODE + "training_dependency_invalid")
        if values["steps"] - values["polish_steps"] < 16:
            raise RecipeRefused(CODE + "training_dependency_invalid")
    if "weight_decay_mask" in selected and (
        values["weight_decay"] == 0
        or values["optimizer_family"] not in ("adamw", "lion")
    ):
        raise RecipeRefused(CODE + "training_dependency_invalid")
    if "important_region_band" in selected and not values["important_region_weight"]:
        raise RecipeRefused(CODE + "training_dependency_invalid")


def _training(selected, base=None, spec=None) -> dict:
    """A training block resolved over `base` (the defaults when None)."""
    if type(selected) is not dict:
        raise RecipeRefused(CODE + "training_field_invalid")
    v3 = spec is not None and spec.trainer in V3_TRAINERS
    v6 = spec is not None and spec.trainer == "v6"
    surfaces = TRAIN_SURFACES_V6 if v6 else (TRAIN_SURFACES_V3 if v3 else TRAIN_SURFACES)
    unserved = UNSERVED_SURFACES_V3 if v3 else UNSERVED_SURFACES
    unknown = set(selected) - set(surfaces)
    if unknown - unserved:
        raise RecipeRefused(CODE + "training_field_invalid")
    if unknown:
        raise RecipeRefused(CODE + "surface_unserved")
    values = (
        {name: row[2] for name, row in surfaces.items()} if base is None else dict(base)
    )
    values.update(selected)
    if v6:
        steps = values["steps"]
        if type(steps) is int and not (32 <= steps <= 512):
            raise RecipeRefused(CODE + "v6_invalid_steps")
        lr = values["learning_rate"]
        if _number(lr) and not (1e-5 <= lr <= 0.25):
            raise RecipeRefused(CODE + "v6_invalid_learning_rate")
    if not all(_admitted(values[name], row) for name, row in surfaces.items()):
        raise RecipeRefused(CODE + "training_value_invalid")
    if v3:
        _dependencies(values, selected)
    return values


def _output_weights(value, width: int) -> list:
    if value is None:
        return [1.0] * width
    if (
        type(value) is not list
        or len(value) != width
        or not all(_number(w) and w >= 0 for w in value)
        or not any(w > 0 for w in value)
    ):
        raise RecipeRefused(CODE + "output_weights_invalid")
    return [float(w) for w in value]


def _ensemble(value, training: dict, weights: list, width: int, spec=None) -> list:
    """The resolved members: each its sorted outputs, weight and training."""
    if value is None:
        return [{"outputs": list(range(width)), "weight": 1.0, "training": training}]
    members = value.get("members") if type(value) is dict else None
    if (
        type(value) is not dict
        or set(value) != {"members"}
        or type(members) is not list
    ):
        raise RecipeRefused(CODE + "ensemble_invalid")
    if not members:
        raise RecipeRefused(CODE + "ensemble_invalid")
    resolved, covered = [], set()
    for member in members:
        if type(member) is not dict or not set(member) <= MEMBER_FIELDS:
            raise RecipeRefused(CODE + "ensemble_invalid")
        outputs = member.get("outputs", list(range(width)))
        weight = member.get("weight", 1.0)
        if (
            type(outputs) is not list
            or not outputs
            or not all(type(i) is int and 0 <= i < width for i in outputs)
            or len(set(outputs)) != len(outputs)
            or not (_number(weight) and weight > 0)
        ):
            raise RecipeRefused(CODE + "ensemble_invalid")
        if not any(weights[i] > 0 for i in outputs):
            # The member would train on nothing it is weighted on.
            raise RecipeRefused(CODE + "ensemble_invalid")
        own = _training(member.get("training", {}), training, spec)
        if own["batch_size"] != training["batch_size"]:
            # The graph is validated and run at one declared batch.
            raise RecipeRefused(CODE + "ensemble_invalid")
        resolved.append(
            {"outputs": sorted(outputs), "weight": float(weight), "training": own}
        )
        covered.update(outputs)
    if covered != set(range(width)):
        # Every output is predicted by some member.
        raise RecipeRefused(CODE + "ensemble_invalid")
    return resolved


def training_settings(recipe: ConstructionRecipe) -> dict:
    """The recipe's resolved settings, or a closed refusal."""
    if type(recipe) is not ConstructionRecipe:
        raise RecipeRefused("construction_recipe_malformed")
    doc = recipe.to_dict()
    spec = spec_for(doc["challenge"]["id"], doc["challenge"]["version"])
    if doc["source"]["kind"] != "graph" or doc["output"]["format"] != OUTPUT_FORMAT:
        raise RecipeRefused(CODE + "output_unsupported")
    config = doc["procedure"]["configuration"]
    use = doc["procedure"]["train_use"]
    from carbon.jax_exam_v3.seam_adapter_v3 import is_v3_recipe

    if is_v3_recipe(doc["challenge"]["id"], doc["challenge"]["version"], doc):
        from carbon.jax_exam_v3 import trainer_v3
        from carbon.jax_exam_v3.contract_v3 import ContractV3Refused

        if set(use) != {"dataset", "train_fraction"} or use["dataset"] not in (spec.train_use, "public_train"):
            raise RecipeRefused(CODE + "procedure_invalid")
        try:
            steps, lr, lbfgs, frac, n_mem, opt_name, wd, mlr, bs = trainer_v3._validate_cfg(
                {**config, "train_fraction": use["train_fraction"]}, spec.rows
            )
        except ContractV3Refused as exc:
            raise RecipeRefused(exc.code) from None
        return {
            "trainer": "jax_v3",
            "train_fraction": frac,
            "batch_size": bs,
            "steps": steps,
            "learning_rate": lr,
            "polish_lbfgs_steps": lbfgs,
            "n_members": n_mem,
            "optimizer": opt_name,
            "weight_decay": wd,
            "min_lr_ratio": mlr,
        }
    if (
        not set(config) <= CONFIGURATION_FIELDS
        or set(use) != {"dataset", "train_fraction"}
        or use["dataset"] != spec.train_use
    ):
        raise RecipeRefused(CODE + "procedure_invalid")
    training = _training(config.get("training", {}), None, spec)
    if not _admitted(use["train_fraction"], TRAIN_FRACTION):
        raise RecipeRefused(CODE + "training_value_invalid")
    if spec.trainer == "v6" and (
        use["train_fraction"] > 0.85
        or spec.rows - selected_rows(spec, use["train_fraction"]) < 24
    ):
        raise RecipeRefused(CODE + "v6_insufficient_calibration_rows")
    weights = _output_weights(config.get("output_weights"), spec.outputs)
    members = _ensemble(config.get("ensemble"), training, weights, spec.outputs, spec)
    rows = selected_rows(spec, use["train_fraction"])
    if rows < 1:
        raise RecipeRefused(CODE + "train_empty")
    if training["batch_size"] > rows:
        # Never more cases per update than the selected TRAIN rows.
        raise RecipeRefused(CODE + "batch_exceeds_train")
    return {
        "train_fraction": use["train_fraction"],
        "output_weights": weights,
        "ensemble": members,
        # The one batch the graph is validated and every member trains at.
        "batch_size": training["batch_size"],
        # Trainer v3 or v5 only: the row layout the group-(b) terms read.
        **({"layout": spec.layout} if spec.trainer in V3_TRAINERS else {}),
    }


def graph_interface(spec: Spec, *, trust: bool = False):
    """The graph's interface: `outputs` physics columns, or with ``trust`` the version's TRUST interface, `outputs + k`
    columns (k = `spec.trust_outputs`). The recipe binds one of the two interface digests; that binding is the miner's
    explicit self-trust declaration, never the width of a row."""
    from carbon.level4.validate import Interface

    if trust and spec.trust_outputs < 1:
        raise ValueError("this version offers no trust interface")
    width = spec.outputs + (spec.trust_outputs if trust else 0)
    return Interface(
        inputs=((INPUT_NAME, spec.dtype, (spec.inputs,)),),
        outputs=((spec.dtype, (width,)),),
    )


def checked_train(spec: Spec, raw: bytes, expected_digest: str):
    """The Challenge's two public TRAIN tensors, by exact digest and shape."""
    if (
        type(raw) is not bytes
        or expected_digest != "sha256:" + spec.train_sha256
        or "sha256:" + hashlib.sha256(raw).hexdigest() != expected_digest
    ):
        raise RecipeRefused(CODE + "train_invalid")
    try:
        with np.load(io.BytesIO(raw), allow_pickle=False) as archive:
            if set(archive.files) != {"inputs", "targets"}:
                raise RecipeRefused(CODE + "train_invalid")
            inputs = archive["inputs"].copy()
            targets = archive["targets"].copy()
    except (OSError, ValueError, KeyError) as error:
        if type(error) is RecipeRefused:
            raise
        raise RecipeRefused(CODE + "train_invalid") from None
    if (
        inputs.dtype != np.dtype(spec.dtype)
        or targets.dtype != np.dtype(spec.dtype)
        or inputs.shape != (spec.rows, spec.inputs)
        or targets.shape != (spec.rows, spec.outputs)
        or not np.isfinite(inputs).all()
        or not np.isfinite(targets).all()
    ):
        raise RecipeRefused(CODE + "train_invalid")
    return inputs, targets


@dataclass(slots=True)
class EnsembleGraphModel:
    """In-worker trained ensemble and decoder; never a judge-side import."""

    recipe: ConstructionRecipe
    spec: Spec
    forward: dict
    prepared: object
    allowlist: object
    settings: dict
    members: list | None = None
    combine: np.ndarray | None = None
    mu: np.ndarray | None = None
    sd: np.ndarray | None = None
    #: A trust candidate only (`recipe.declares_self_trust`): the indices of the graph parameters that reach the trust operand
    #: (`carbon.level4.trust_head.check`), all in member 0. None for every other candidate, whose fit, state and prediction are
    #: exactly what they were.
    trust_parameters: tuple | None = None
    #: Whether the isolated worker enables JAX x64 (float64 interface or wide dtypes in submission files); used for v6.
    x64: bool | None = None

    def _v6_x64_context(self):
        if self.spec.trainer != "v6":
            return contextlib.nullcontext()
        import jax

        wide = (self.spec.dtype == "float64") if self.x64 is None else self.x64
        stack = contextlib.ExitStack()
        stack.enter_context(jax.enable_x64(wide))
        stack.enter_context(jax.default_matmul_precision(None))
        return stack

    def fit(self, inputs: np.ndarray, targets: np.ndarray, *, seed: int) -> dict:
        if self.spec.trainer == "v6":
            from . import physical_graph_trainer_v6 as trainer
        elif self.spec.trainer == "v5":
            from . import physical_graph_trainer_v5 as trainer
        elif self.spec.trainer == "v3":
            from . import physical_graph_trainer_v3 as trainer
        else:
            from . import physical_graph_trainer_v2 as trainer

        if type(seed) is not int or seed < 0:
            raise RecipeRefused(CODE + "seed_invalid")
        if (
            type(inputs) is not np.ndarray
            or type(targets) is not np.ndarray
            or inputs.dtype != np.dtype(self.spec.dtype)
            or targets.dtype != np.dtype(self.spec.dtype)
            or inputs.shape != (self.spec.rows, self.spec.inputs)
            or targets.shape != (self.spec.rows, self.spec.outputs)
        ):
            raise RecipeRefused(CODE + "train_invalid")
        if (
            self.spec.trainer in V3_TRAINERS
            and getattr(self.prepared, "loss", None)
            and any(
                member["training"][name] != TRAIN_SURFACES_V3[name][2]
                for member in self.settings["ensemble"]
                for name in MENU_LOSS_KNOBS
            )
        ):
            # The menu-loss knobs do not apply to a recipe's own loss graph.
            raise RecipeRefused(CODE + "training_dependency_invalid")
        with self._v6_x64_context():
            if self.trust_parameters is None:
                fitted = trainer.train(
                    self.prepared, inputs, targets, self.settings, seed=seed
                )
            else:
                fitted = self._fit_trust(trainer, inputs, targets, seed)
            if fitted["selected_rows"] < 1:
                raise RecipeRefused(CODE + "train_empty")
            members = fitted["members"]
            if len(members) != len(self.settings["ensemble"]) or not all(
                len(params) == len(self.prepared.parameters)
                and all(np.isfinite(value).all() for value in params)
                for params in members
            ):
                raise RecipeRefused(CODE + "nonfinite_state")
            losses = [fitted["train_loss"], *fitted["member_losses"]]
            if not all(math.isfinite(value) for value in losses):
                raise RecipeRefused(CODE + "nonfinite_state")
            grad_gate_report = None
            if self.spec.trainer == "v6":
                import jax.numpy as jnp

                from . import grad_gate_v6

                combine_j = jnp.asarray(fitted["combine"])
                mu_j = jnp.asarray(fitted["mu"])
                sd_j = jnp.asarray(fitted["sd"])
                width = self.spec.outputs
                out_dtype = jnp.dtype(self.spec.dtype)
                has_trust = self.trust_parameters is not None
                if len(members) == 1:
                    theta_for_gate = [jnp.asarray(v) for v in members[0]]

                    def _assembled_forward(theta_one, x_batch):
                        raw = self.prepared.apply(theta_one, x_batch)[0]
                        physics = (
                            raw[..., :width] * combine_j[0] * sd_j + mu_j
                        ).astype(out_dtype)
                        if has_trust:
                            return jnp.concatenate(
                                [physics, raw[..., width:]], axis=-1
                            )
                        return physics

                    check_budgets = True
                else:
                    theta_for_gate = [
                        [jnp.asarray(v) for v in params] for params in members
                    ]

                    def _assembled_forward(theta_members, x_batch):
                        total = None
                        member0_raw = None
                        for index, params in enumerate(theta_members):
                            raw = self.prepared.apply(params, x_batch)[0]
                            if index == 0:
                                member0_raw = raw
                            term = raw[..., :width] * combine_j[index]
                            total = term if total is None else total + term
                        physics = (total * sd_j + mu_j).astype(out_dtype)
                        if has_trust:
                            return jnp.concatenate(
                                [physics, member0_raw[..., width:]], axis=-1
                            )
                        return physics

                    check_budgets = False

                try:
                    grad_gate_report = grad_gate_v6.verify_differentiability_and_latency(
                        _assembled_forward,
                        theta_for_gate,
                        inputs,
                        batch_size=self.prepared.batch,
                        discrete_inputs=self.spec.discrete_inputs,
                        dtype=self.spec.dtype,
                        check_budgets=check_budgets,
                    )
                except grad_gate_v6.GradGateRefused as refused:
                    raise RecipeRefused(CODE + refused.code) from None
        self.members, self.combine = members, fitted["combine"]
        self.mu, self.sd = fitted["mu"], fitted["sd"]
        blob = b"".join(
            np.ascontiguousarray(value).tobytes()
            for params in members
            for value in params
        )
        return {
            "adapter_id": self.spec.adapter_id,
            "trainer_sha256": "sha256:" + TRAINERS[self.spec.trainer][2],
            "members": len(members),
            "steps": [
                member["training"]["steps"] for member in self.settings["ensemble"]
            ],
            "train_cases": fitted["selected_rows"],
            "train_loss": fitted["train_loss"],
            # trainer v3's training curve (DATA D2); a v2-trainer fit record keeps its bytes (no key)
            **({"curve": fitted["curve"]} if "curve" in fitted else {}),
            **(
                {"grad_gate": grad_gate_report}
                if grad_gate_report is not None
                else {}
            ),
            "member_losses": fitted["member_losses"],
            "params_sha256": "sha256:" + hashlib.sha256(blob).hexdigest(),
            "recipe_digest": self.recipe.digest,
            # a trust candidate only: how phase 2 ended ("trained" / "no_held_out_rows") and the trainer that ran it
            **(
                {
                    "trust": fitted["trust"],
                    "trust_trainer_sha256": "sha256:" + TRAINER_V4_SHA256,
                }
                if "trust" in fitted
                else {}
            ),
        }

    def _fit_trust(self, trainer, inputs, targets, seed):
        """The two-phase fit (`physical_graph_trainer_v4`): the version's own pinned trainer on the W-view, then the trust head on
        the held-out rows. The trust values (derive, sigma floor, epochs, learning rate) are the version's registration
        (`physical_graph_trust_registry`); with none the fit refuses typed and trains nothing.
        """
        from . import physical_graph_trainer_v4 as v4
        from . import physical_graph_trust_registry as registry

        try:
            trust_spec = registry.trust_spec(
                self.spec.challenge_id,
                self.spec.version,
                width=self.spec.outputs,
                outputs=self.spec.trust_outputs,
                trust_parameters=self.trust_parameters,
            )
            return v4.train(
                self.prepared,
                inputs,
                targets,
                self.settings,
                seed=seed,
                base_trainer=trainer,
                spec=trust_spec,
            )
        except v4.TrustRefused as refused:
            raise RecipeRefused(CODE + refused.code) from None

    def predict(self, inputs: np.ndarray, *, isolated: bool = False) -> np.ndarray:
        """`isolated` is the judge's per-case grading: one case per call, row 0."""
        import jax.numpy as jnp

        if self.members is None:
            raise RecipeRefused(CODE + "untrained")
        if (
            type(inputs) is not np.ndarray
            or inputs.dtype != np.dtype(self.spec.dtype)
            or inputs.ndim != 2
            or inputs.shape[1] != self.spec.inputs
            or not len(inputs)
            or not np.isfinite(inputs).all()
        ):
            raise RecipeRefused(CODE + "input_invalid")
        with self._v6_x64_context():
            x = jnp.asarray(inputs)
            normalized = sum(
                np.asarray(
                    self.prepared.predict(
                        [jnp.asarray(value) for value in params], x, isolated=isolated
                    )[0]
                )[..., : self.spec.outputs]
                * self.combine[index]
                for index, params in enumerate(self.members)
            )
            result = (normalized * self.sd + self.mu).astype(self.spec.dtype)
        if result.shape != (len(inputs), self.spec.outputs) or not (
            np.isfinite(result).all()
        ):
            raise RecipeRefused(CODE + "nonfinite_state")
        return result

    def frozen_state(self) -> bytes:
        if self.members is None:
            raise RecipeRefused(CODE + "untrained")
        if self.trust_parameters is not None:
            from . import physical_graph_state_v3

            return physical_graph_state_v3.freeze(
                self.recipe,
                self.forward,
                self.members,
                self.allowlist,
                self.mu,
                self.sd,
                self.combine,
                trust_width=self.spec.trust_outputs,
            )
        return physical_graph_state_v2.freeze(
            self.recipe,
            self.forward,
            self.members,
            self.allowlist,
            self.mu,
            self.sd,
            self.combine,
        )


#: Graph route v2 versions whose BUILD runs the compiled forward (`carbon.level4.train.FORWARD_JIT`: the post-fit TRAIN
#: predictions and the kit's local predictions; the training loop is already a jitted scan, and graded inference runs its
#: own registered program). Kept here, Challenge-side: the shared `carbon.level4` modules carry no Challenge literal.
#: Motor 1.8: owner, Sun 15 Nov 2026 via the Lead ("Just don't count it out due to a tiny difference"; item 7 y): on 5 of
#: 5 public models the trained parameters and train_loss equalled eager and the compiled build repeated bit for bit in
#: the same and a fresh process (tests/cpu/test_motor18_build_jit.py).
#: EMPTY since the item 7 revert (Sun 15 Nov 2026, via the Lead: under A14 the same recipe's graded-pass rebuild went
#: from 44-75 s to over 601 s and walled): Motor 1.8 builds eager again, the A13 build behaviour. The compiled-build
#: code stays, unused, for a later ruling.
JIT_BUILD_VERSIONS: frozenset = frozenset()


def build_forward_mode(challenge_id: str, version: str) -> str:
    """The forward a version's build prepares with: compiled for `JIT_BUILD_VERSIONS`, else the shared registry's."""
    from carbon.level4.train import FORWARD_JIT, forward_mode

    if (challenge_id, version) in JIT_BUILD_VERSIONS:
        return FORWARD_JIT
    return forward_mode(challenge_id, version)


_WIDE_DTYPES = (b'"float64"', b'"int64"', b'"uint64"', b'"complex128"')


def build_validated_graph(
    recipe: ConstructionRecipe,
    raw_manifest: bytes,
    files: dict,
    *,
    allowlist_bytes: bytes,
    train_cases: int,
) -> EnsembleGraphModel:
    """Verify graph bytes, G0/G3/G4 and the exact interface before fit.

    `allowlist_bytes` must be the version's served graph allowlist; the host
    checks it (`served_allowlist_bytes`) before staging, and the worker checks
    the staged bytes' digest against the host's control."""
    from carbon.level4 import intake, validate
    from carbon.level4.allowlist import Allowlist
    from carbon.level4.train import prepare

    settings = training_settings(recipe)
    named = recipe.to_dict()["challenge"]
    spec = spec_for(named["id"], named["version"])
    if type(train_cases) is not int or train_cases != spec.rows:
        raise RecipeRefused(CODE + "train_invalid")
    allowed = Allowlist(allowlist_bytes)
    graph_workspace(
        recipe,
        raw_manifest,
        files,
        max_bytes=intake.bounds_for(allowed)["submission_bytes"],
    )
    # The recipe's output binding is the explicit declaration: a trust-declaring recipe is validated against the version's
    # trust interface (outputs + k) and a version that offers none refuses it; never the width of a graph decides.
    trust = recipe.declares_self_trust
    if trust and spec.trust_outputs < 1:
        raise RecipeRefused(CODE + "trust_interface_not_offered")
    interface = graph_interface(spec, trust=trust)
    # V2 09:10:14Z: no miner batch-loss graph on a trust interface (the trainer feeds W columns, a loss graph would take W + k):
    # the override is withheld, so intake refuses a submission that carries one (the typed `loss_override` refusal).
    loss_override = None if trust else LOSS_OVERRIDE
    _, parsed = intake.intake(
        raw_manifest,
        files,
        allowlist=allowed,
        challenge=spec.challenge_id,
        interface=interface.digest(),
        loss_override=loss_override,
    )
    verdict = validate.validate_submission(
        parsed,
        allowed,
        interface=interface,
        batch=settings["batch_size"],
        loss_override=loss_override,
    )
    if verdict["status"] != "admitted":
        raise intake.IntakeBlocked("graph validation did not admit")
    trust_parameters = None
    if trust:
        # the structural trust-head rule (`carbon.level4.trust_head`): one concatenate of a physics operand and a trust operand
        # whose parameter sets are disjoint; the trust operand's parameter indices are what phase 2 may update
        from carbon.level4 import trust_head
        from carbon.level4.graph import GraphRefused

        try:
            trust_parameters = tuple(
                trust_head.check(
                    parsed["forward"],
                    physics_width=spec.outputs,
                    trust_width=spec.trust_outputs,
                )["trust_parameters"]
            )
        except GraphRefused as refused:
            raise RecipeRefused(CODE + refused.code) from None
    x64 = spec.dtype == "float64" or any(
        wide in raw for raw in files.values() for wide in _WIDE_DTYPES
    )
    return EnsembleGraphModel(
        recipe,
        spec,
        parsed["forward"],
        prepare(
            parsed,
            allowed,
            verdict=verdict,
            loss_override=loss_override,
            forward=build_forward_mode(named["id"], named["version"]),
        ),
        allowed,
        settings,
        trust_parameters=trust_parameters,
        x64=x64,
    )


# --- Host side (never called inside the worker) ------------------------------------


def served_allowlist_bytes(challenge_id: str, version: str) -> bytes:
    """The version's served graph allowlist (`served_versions`)."""
    from carbon.challenge_kit.served_versions import graph_allowlist_bytes

    spec_for(challenge_id, version)
    return graph_allowlist_bytes(challenge_id, version)


def trainer_source(spec: Spec | None = None) -> bytes:
    """The version's trainer's exact bytes (v2's unless the Spec names v3 or v5), or
    ValueError if they moved."""
    _module, path, pinned = TRAINERS["v2" if spec is None else spec.trainer]
    raw = (Path(__file__).resolve().parents[2] / path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != pinned:
        raise ValueError("pinned physical graph trainer bytes differ")
    return raw


def trust_trainer_source() -> bytes:
    """The trust trainer's (v4) exact bytes, or ValueError if they moved: a trust version's build stages them."""
    raw = (Path(__file__).resolve().parents[2] / TRAINER_V4_PATH).read_bytes()
    if hashlib.sha256(raw).hexdigest() != TRAINER_V4_SHA256:
        raise ValueError("pinned physical graph trust trainer bytes differ")
    return raw


def grad_gate_source() -> bytes:
    """The v6 differentiability gate's exact bytes, or ValueError if they moved."""
    raw = (Path(__file__).resolve().parents[2] / GRAD_GATE_V6_PATH).read_bytes()
    if hashlib.sha256(raw).hexdigest() != GRAD_GATE_V6_SHA256:
        raise ValueError("pinned grad gate v6 bytes differ")
    return raw


def _surface(row) -> dict:
    kind, low, default = row
    return {
        "kind": kind,
        **({"choices": list(low)} if kind == "choice" else {}),
        **({"low": low} if kind == "uint" else {}),
        **({"range": list(low)} if kind in ("range", "uintrange") else {}),
        **({"length": low} if kind == "vector" else {}),
        "default": default,
    }


def adapter_block(challenge_id: str, version: str) -> dict:
    """The `graph_training_adapter` block of a graph route v2 version's limits."""
    spec = spec_for(challenge_id, version)
    return {
        "schema": ADAPTER_SCHEMA,
        "id": spec.adapter_id,
        "source_kind": "graph",
        "train_use_dataset": spec.train_use,
        "train_use_fields": ["dataset", "train_fraction"],
        "procedure_schema": PROCEDURE_SCHEMA,
        "configuration_fields": sorted(CONFIGURATION_FIELDS),
        "output_format": OUTPUT_FORMAT,
        "state_schema": physical_graph_state_v2.ENSEMBLE_SCHEMA,
        "state_decoder_schema": physical_graph_state_v2.DECODER_SCHEMA,
        "interface": {
            "input": INPUT_NAME,
            "dtype": spec.dtype,
            "input_shape": [spec.inputs],
            "output_shape": [spec.outputs],
        },
        "train_surfaces": {
            name: _surface(row) for name, row in sorted(surfaces_for(spec).items())
        },
        "train_fraction": _surface(
            TRAIN_FRACTION_V6 if spec.trainer == "v6" else TRAIN_FRACTION
        ),
        "batch_size_limit": "selected_train_rows",
        "precision": "the output is the interface dtype; computation is the graph's",
        "output_weights": {
            "length": spec.outputs,
            "kind": "nonneg",
            "default": "1 for every output",
            "rule": "at least one above zero",
        },
        "ensemble": {
            "member_fields": sorted(MEMBER_FIELDS),
            "member_training": "any surface but batch_size (the graph's one batch)",
            "members": "one or more; no cap beyond the build's resource limits",
            "default": "one member on every output",
            "outputs": "distinct output indices; every output in some member",
            "combine": "per output, the weight-weighted mean of its members",
            "member_seed": "carbon.level4.train.keys folded with the member index",
        },
        "trainer": {
            "module": TRAINERS[spec.trainer][0],
            "sha256": "sha256:" + TRAINERS[spec.trainer][2],
            "target_standardisation": TARGET_STANDARDISATION[spec.trainer],
            "loss": TRAINER_LOSS_TEXT,
            "seed": "carbon.level4.train.keys",
        },
        "predecessor": spec.predecessor,
        "inference": "one_isolated_case_per_call",
        "value_status": "DEVELOPMENT",
        # Only a version that offers a trust interface carries this key; every other version's block is unchanged.
        **(
            {
                "trust": {
                    "outputs": spec.trust_outputs,
                    "interface_output_shape": [spec.outputs + spec.trust_outputs],
                    "mode": "the interface digest the recipe binds",
                    "trainer": {
                        "module": TRAINER_V4_MODULE,
                        "sha256": "sha256:" + TRAINER_V4_SHA256,
                        "phases": "the version's own trainer on the physics columns, then the trust head on the held-out rows",
                    },
                    "state_schema": "carbon.development.graph-ensemble-trust-state.v1",
                }
            }
            if spec.trust_outputs
            else {}
        ),
    }
