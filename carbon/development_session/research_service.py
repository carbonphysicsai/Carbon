"""Real public DEVELOPMENT composition of the existing B-07 provider seams."""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from pathlib import Path

from carbon import measurement, research
from carbon.construction.compiler import SUPPORTED_COMPILER_IDENTITY

from .contracts import strategy_limits
from .profile import CHALLENGE, canonical, digest
from .research_authoring import measurement_contract, population_and_sampling
from .research_catalog import (
    RecipeRejected,
    compile_recipe,
    public_catalog,
    research_contracts,
)
from .research_profile import document
from .research_resources import resources
from .research_tasks import PublicDevelopmentResearchTasks, PublicResearchExecutor


def _practice_dtype(key, *, float64_family: bool):
    """The dtype of a version's practice arrays: the interface's of a version a registry build row serves
    (`exam_build`), else the code-served families' own."""
    import numpy as np

    from carbon.challenge_kit.interface_dtype import output_dtype
    from carbon.challenge_registry import exam_build

    built = exam_build.module(key.challenge_id, key.version)
    if built is not None:
        return np.dtype(
            output_dtype(built.interface_document(key.challenge_id, key.version))
        )
    # F08 and F02 are float32 numeric interfaces; Motor, Cooling and Battery are float64.
    if key.challenge_id in ("f08-ribbed-bracket", "f02"):
        return np.float32
    return np.float64 if float64_family else np.float32


class Compiler(research.B02BCompilationProvider):
    def _compile(self, request):
        # Also check actual installed Model/TrainConfig and architecture-specific
        # applicability. The B-07 public service sanitizes rejected internals.
        if (
            request.challenge_key != getattr(self, "challenge_key", CHALLENGE)
            or request.expected_training_support_ref
            != self._assembly.training_support_ref
        ):
            raise ValueError("research compilation binding differs")
        try:
            return getattr(self, "recipe_compiler", compile_recipe)(request.strategy)[0]
        except RecipeRejected as rejected:
            # Returned, not raised: the protocol reports each named issue as a
            # rejected compile result instead of a generic internal failure.
            return rejected.rejected


#: The B-02B compiler's own code for a strategy naming another Challenge
#: than the one compiled for (`construction.compiler.compile_strategy`).
CHALLENGE_MISMATCH = "strategy.challenge_mismatch"


def names_another_challenge(strategy, challenge):
    """Whether `strategy` names, as a well-formed id, a Challenge other than
    `challenge`. A missing or malformed id is not this: the contract's own
    structural check names it."""
    from carbon.schema.strategy import _IDENTIFIER

    named = strategy.get("challenge_id") if type(strategy) is dict else None
    return (
        type(named) is str
        and _IDENTIFIER.fullmatch(named) is not None
        and named != challenge
    )


def submission_issues(strategy, challenge):
    """Every issue the submission path refuses `strategy` with, for the
    Challenge `challenge`, or () when it would admit it.

    The same compile a submission meets (`challenge_contracts.compile_submission`):
    structural validation, the named Challenge's contract
    (`validate_for_challenge`), then that Challenge's own compiler and its
    backend rules - each issue with the code and path that path names. A
    strategy naming another Challenge is refused as the B-02B compiler
    refuses it (`strategy.challenge_mismatch`), never compiled under that
    other contract. A dry run: it compiles in memory and dispatches, admits,
    scores and stores nothing."""
    from carbon.construction.compiler import _ISSUE_MESSAGES as COMPILE_MESSAGES
    from carbon.construction.compiler import CompileIssue
    from carbon.reconstruction.challenge_contracts import (
        SubmissionRefused,
        compile_submission,
    )

    if names_another_challenge(strategy, challenge):
        return (
            CompileIssue(
                CHALLENGE_MISMATCH,
                "/challenge_id",
                COMPILE_MESSAGES[CHALLENGE_MISMATCH],
            ),
        )
    try:
        compile_submission(strategy)
    except SubmissionRefused as refused:
        return refused.issues
    except RecipeRejected as rejected:
        return rejected.rejected.issues
    return ()


@dataclass(frozen=True)
class RecipeIssue:
    """One issue a catalog version's recipe rule names: a registered code, a
    "/"-separated path and the code's registered text (never the request's
    own words)."""

    code: str
    path: str
    message: str
    #: The settings the place takes, where the refusal names them (Carbon's
    #: own setting names, never the request's).
    allowed: tuple = ()


#: The registered text for each code the recipe rule names. A recipe code is
#: `construction_recipe`'s own; a catalog code is `backbone_catalog.entries`'.
RECIPE_ISSUE_TEXT = {
    "construction_recipe_binding_mismatch": (
        "challenge must be this Challenge version's construction kit exactly: "
        "id, version, train_digest, interface_digest and "
        "construction_limits_digest, as the version's example recipe carries them."
    ),
    "catalog_entry_unknown": (
        "source.catalog_id and source.catalog_digest must name an entry of this "
        "version's backbone catalog."
    ),
    "catalog_setting_unknown": (
        "A procedure setting is not one the chosen catalog entry's settings "
        "schema has. A legacy entry (an id not starting with v2.) takes fewer "
        "settings than the v2.* entries; choose a v2.* entry to set more."
    ),
    "catalog_setting_invalid": (
        "A procedure setting's value is outside what the chosen catalog entry's "
        "settings schema takes. A legacy entry (an id not starting with v2.) takes "
        "fewer values than the v2.* entries; choose a v2.* entry to set more."
    ),
    "catalog_settings_inconsistent": (
        "output.format must be the chosen catalog entry's output format."
    ),
    "catalog_library_not_pinned": (
        "The chosen catalog entry's settings schema is not served here."
    ),
    "catalog_gpu_receipt_pending": (
        "This catalog entry is not yet GPU-checked on the validator, so it cannot be submitted for "
        "official grading yet. Practice is unaffected; choose an entry that is ready, or try again later."
    ),
}
#: Any other recipe code: the document is not a recipe this version takes.
RECIPE_ISSUE_DEFAULT = (
    "Not a carbon.construction-recipe.v1 document this version takes (schema, "
    "challenge, source, procedure, output); the code names the part. A Level 0 "
    "strategy (schema_version, challenge_id, backbone, parameters) is not a "
    "recipe here."
)
_RECIPE_ISSUE_PATH = {
    "construction_recipe_binding_mismatch": "/challenge",
    "construction_recipe_challenge_invalid": "/challenge",
    "construction_recipe_source_invalid": "/source",
    "construction_recipe_procedure_invalid": "/procedure",
    "construction_recipe_output_invalid": "/output",
    "catalog_entry_unknown": "/source",
    "catalog_setting_unknown": "/procedure",
    "catalog_setting_invalid": "/procedure",
    "catalog_settings_inconsistent": "/output",
}


def takes_construction_recipes(key):
    """Whether `key` is a catalog version (Motor 1.2/1.3, Cooling 1.2, F08 1.4,
    F02 2.3: `served_versions.CATALOG`), whose recipes are construction
    recipes, never Level 0 strategies."""
    from carbon.challenge_kit.served_versions import UnregisteredVersion, serves_catalog

    try:
        return serves_catalog(key.challenge_id, key.version)
    except UnregisteredVersion:
        return False


def recipe_source_kinds(key):
    """The construction recipe source kinds catalog version `key` takes, in
    `construction_recipe.SOURCE_KINDS` order: catalog while it serves a tested
    entry, graph where a physical graph training adapter is registered for it
    (`graph_adapters`: v1 or graph route v2). Miner source bundles stay
    closed."""
    from carbon.backbone_catalog import listing

    from . import graph_adapters

    kinds = set()
    if graph_adapters.serves_graph(key.challenge_id, key.version):
        kinds.add("graph")
    if listing.entries(key.challenge_id, key.version):
        kinds.add("catalog")
    return tuple(kind for kind in ("graph", "bundle", "catalog") if kind in kinds)


def construction_recipe_issues(strategy, key):
    """The one recipe rule a catalog version's doors share (S22): the issues
    that refuse `strategy` on `key`, or () when it binds. It binds the
    version's construction kit (`bind_recipe`) and, for a catalog source,
    resolves the named entry and its settings over the tested baseline
    (`backbone_catalog.served.expand`). A dry run: nothing is built."""
    from carbon.backbone_catalog import served
    from carbon.backbone_catalog.entries import CatalogRefused
    from carbon.challenge_kit import physical_material

    from .construction_recipe import RecipeRefused, bind_recipe

    kit = physical_material.construction_kit(key.challenge_id, key.version)
    try:
        recipe = bind_recipe(
            strategy,
            challenge_id=kit["id"],
            challenge_version=kit["version"],
            train_digest=kit["train_digest"],
            interface_digest=kit["interface_digest"],
            construction_limits_digest=kit["construction_limits_digest"],
        )
        document = recipe.to_dict()
        if document["source"]["kind"] == "catalog":
            served.expand(document)
    except (RecipeRefused, CatalogRefused) as refused:
        return (
            RecipeIssue(
                refused.code,
                _RECIPE_ISSUE_PATH.get(refused.code, ""),
                RECIPE_ISSUE_TEXT.get(refused.code, RECIPE_ISSUE_DEFAULT),
                tuple(getattr(refused, "allowed", ())),
            ),
        )
    return ()


class ConstructionRecipeValidation:
    """dry_validate for a catalog version: the recipe rule
    (`construction_recipe_issues`), not the Level 0 strategy compile, which
    refused every recipe the version takes (S22)."""

    __slots__ = ("key",)

    def __init__(self, key):
        self.key = key

    def dry_validate(self, request):
        from carbon.research.service import dry_validation_result

        if type(request) is not research.DryValidateRequest:
            raise TypeError("exact DryValidateRequest required")
        if request.challenge_key != self.key:
            raise ValueError("research validation binding differs")
        return dry_validation_result(
            request, construction_recipe_issues(request.strategy, self.key)
        )


#: The one issue compile_strategy answers a catalog version's binding recipe
#: with: it has no Level-0 compile (M1 E2E 2026-10-22, F2).
CATALOG_RECIPE_NOT_COMPILED = "catalog_recipe_not_compiled"
CATALOG_RECIPE_NOT_COMPILED_TEXT = (
    "This Challenge version takes construction recipes "
    "(carbon.construction-recipe.v1), not Level-0 strategies, and has no "
    "strategy compile. This recipe binds the version: practise it with "
    "start_research_task kind=practice (strategy_json is the recipe)."
)


class ConstructionRecipeCompilation:
    """compile_strategy for a catalog version (F2): the recipe rule's issues
    (`construction_recipe_issues`), or, for a recipe that binds, one issue
    saying there is no Level-0 compile and to practise it. The Level-0
    compile refused every recipe the version takes and taught the legacy
    Strategy 1.0 shape instead. Nothing is built."""

    __slots__ = ("key",)

    def __init__(self, key):
        self.key = key

    def compile_strategy(self, request):
        if type(request) is not research.CompileStrategyRequest:
            raise TypeError("exact CompileStrategyRequest required")
        if request.challenge_key != self.key:
            raise ValueError("research compile binding differs")
        issues = construction_recipe_issues(request.strategy, self.key) or (
            RecipeIssue(
                CATALOG_RECIPE_NOT_COMPILED, "", CATALOG_RECIPE_NOT_COMPILED_TEXT
            ),
        )
        return research.CompileStrategyResult(
            False,
            tuple(
                research.CompileIssue(
                    item.code,
                    tuple(part for part in item.path.split("/") if part),
                    item.message,
                )
                for item in issues
            ),
            None,
            None,
            None,
            None,
        )


class ChallengeContractValidation:
    """dry_validate as the named Challenge's submission path answers it
    (RESEARCH-TOOL-USABILITY-01): the issues `submission_issues` names, with
    the codes the authoritative compile refuses with, rather than A2's
    structural check alone, which called valid what that compile refuses."""

    __slots__ = ("key",)

    def __init__(self, key=CHALLENGE):
        self.key = key

    def dry_validate(self, request):
        from carbon.research.service import dry_validation_result

        if type(request) is not research.DryValidateRequest:
            raise TypeError("exact DryValidateRequest required")
        if request.challenge_key != self.key:
            raise ValueError("research validation binding differs")
        return dry_validation_result(
            request, tuple(submission_issues(request.strategy, self.key.challenge_id))
        )


class Discovery:
    def __init__(self, info, manifest, key=CHALLENGE):
        self.info, self.manifest, self.key = info, manifest, key

    def get_challenge_info(self, key):
        if key != self.key:
            raise KeyError("challenge unavailable")
        return self.info

    def get_interaction_manifest(self, key):
        if key != self.key:
            raise KeyError("challenge unavailable")
        return self.manifest


class DirectFixtureDiscovery:
    """Registered public Challenge facts on the shared service.

    Reads the source bytes again at use, so a changed TRAIN, practice array,
    physics document, or resource fact cannot silently retain its old identity.
    This is DEVELOPMENT discovery, not a qualified Challenge.
    """

    def __init__(
        self,
        material,
        *,
        task_admission=False,
        pack_check=None,
        evaluation_pack_digest=None,
        evaluation_pack_snapshot=None,
        evaluation_pack_public_root=None,
        evaluation_pack_private_root=None,
        evaluation_pack_sealed=False,
    ):
        if type(evaluation_pack_sealed) is not bool:
            raise TypeError("exact sealed delivery selection required")
        if type(task_admission) is not bool:
            raise TypeError("exact direct task admission selection required")
        if evaluation_pack_digest is not None:
            from carbon.challenge_validator.evaluation_pack import (
                EvaluationPackSnapshot,
            )
            from carbon.registry.digest import is_sha256_digest

            if (
                pack_check is None
                or not is_sha256_digest(evaluation_pack_digest)
                or type(evaluation_pack_snapshot) is not EvaluationPackSnapshot
                or evaluation_pack_snapshot.manifest_digest != evaluation_pack_digest
                or not isinstance(evaluation_pack_public_root, Path)
                or not evaluation_pack_public_root.is_absolute()
                or not isinstance(evaluation_pack_private_root, Path)
                or not evaluation_pack_private_root.is_absolute()
            ):
                raise ValueError("verified evaluation pack binding required")
        elif (
            evaluation_pack_snapshot is not None
            or evaluation_pack_public_root is not None
            or evaluation_pack_private_root is not None
        ):
            raise ValueError("verified evaluation pack binding required")
        self._material = material
        self._task_admission = task_admission
        self._pack_check = pack_check
        self.evaluation_pack_digest = evaluation_pack_digest
        self.evaluation_pack_snapshot = evaluation_pack_snapshot
        self.evaluation_pack_public_root = evaluation_pack_public_root
        self.evaluation_pack_private_root = evaluation_pack_private_root
        # True only for a pack delivered through the answer-key route
        # (`SealedPackStore.delivered`), decided by the receiver.
        self.evaluation_pack_sealed = (
            evaluation_pack_sealed and evaluation_pack_snapshot is not None
        )
        self.info, self.manifest = self._snapshot()

    def _snapshot(self):
        import numpy as np

        from carbon.battery import challenge as battery_challenge
        from carbon.battery import construction_material as battery_tensors
        from carbon.battery import domain as battery_domain
        from carbon.battery import practice as battery_practice
        from carbon.battery.construction_bundle_material import (
            bundle_material as battery_bundle_material,
        )
        from carbon.battery.construction_bundle_material import (
            versioned_material as battery_versioned_material,
        )
        from carbon.challenge_kit import physical_material
        from carbon.challenge_kit.synthetic_linear_field_2d import (
            bundle_material,
            bundle_material_v3,
            bundle_material_v4,
            bundle_material_v5,
        )

        material = self._material
        if type(material) is not dict:
            raise ValueError("direct public material must be a dictionary")
        key, kit, train = (
            material.get("challenge_key"),
            material.get("construction_kit"),
            material.get("train"),
        )
        if (
            type(key) is not research.ChallengeKey
            or type(kit) is not dict
            or type(train) is not bytes
            or kit.get("id") != key.challenge_id
            or kit.get("version") != key.version
            or kit.get("train_digest") != digest(train)
            or kit.get("interface_digest")
            != digest(canonical(material.get("interface_document")))
            or kit.get("construction_limits_digest")
            != digest(canonical(material.get("construction_limits_document")))
            or material.get("physics_digest")
            != digest(canonical(material.get("physics_contract")))
        ):
            raise ValueError("direct Challenge kit or fixed public TRAIN differs")
        practice = material.get("practice_inputs")
        reference = material.get("practice_reference")
        train_ids = material.get("train_case_ids")
        practice_ids = material.get("practice_case_ids")
        battery = key == battery_challenge.CHALLENGE
        # Battery 2.0 (step 2) and 2.1 (its catalog version): the bank's rows
        # with the reference_present mask; an absent reference stays NaN (mask
        # interface §3).
        from carbon.challenge_kit import version_registry

        declared = version_registry.find(key.challenge_id, key.version)
        battery_v2 = (
            key.challenge_id == battery_challenge.CHALLENGE.challenge_id
            and declared is not None
            and declared.train == version_registry.BATTERY_TRAIN_V2
        )
        present = material.get("reference_present") if battery_v2 else None
        from carbon.scoring import dev_grid, probe_design

        from .construction_recipe import _inputs_equal

        physical = physical_material.is_registered(key.challenge_id, key.version)
        expected_dtype = _practice_dtype(
            key, float64_family=battery or battery_v2 or physical
        )
        is_ss_practice = (
            physical
            and isinstance(practice, tuple)
            and len(practice) == 3
            and all(type(a) is np.ndarray for a in practice)
        )
        practice_rows = (
            practice[0].shape[0]
            if is_ss_practice
            else (practice.shape[0] if type(practice) is np.ndarray and practice.ndim >= 1 else 0)
        )
        if type(reference) is not np.ndarray or (
            not is_ss_practice and type(practice) is not np.ndarray
        ):
            practice_shape_invalid = True
        elif battery:
            practice_shape_invalid = practice.shape != (
                battery_practice.PRACTICE_CASES,
                len(battery_domain.INPUTS),
            ) or reference.shape != (
                battery_practice.PRACTICE_CASES,
                battery_tensors.OUTPUT_WIDTH,
            )
        elif battery_v2:
            practice_shape_invalid = (
                practice.shape != (practice.shape[0], len(battery_domain.INPUTS))
                or reference.shape != (practice.shape[0], battery_tensors.OUTPUT_WIDTH)
                or type(present) is not tuple
                or len(present) != practice.shape[0]
                or not all(type(p) is bool for p in present)
            )
        elif is_ss_practice:
            practice_shape_invalid = (
                practice[0].ndim != 2
                or practice[1].ndim != 2
                or practice[2].ndim != 3
                or reference.ndim != 3
                or any(a.shape[0] != practice_rows for a in practice)
                or reference.shape[0] != practice_rows
                or practice[2].shape[1] != reference.shape[1]
            )
        elif physical:
            practice_shape_invalid = practice.shape[:1] != reference.shape[:1]
        else:
            practice_shape_invalid = practice.shape != reference.shape
        practice_arrays_ok = (
            all(
                a.dtype == expected_dtype and np.isfinite(a).all()
                for a in practice
            )
            if is_ss_practice
            else (
                type(practice) is np.ndarray
                and practice.dtype == expected_dtype
                and practice.ndim >= 2
                and np.isfinite(practice).all()
            )
        )
        if (
            not practice_arrays_ok
            or type(reference) is not np.ndarray
            or reference.dtype != expected_dtype
            or practice_shape_invalid
            or not (
                all(
                    np.isfinite(row).all() if p else np.isnan(row).all()
                    for p, row in zip(present, reference, strict=True)
                )
                if battery_v2
                else (
                    all(
                        np.isfinite(row).all() or np.isnan(row).all()
                        for row in reference
                    )
                    and any(np.isfinite(row).all() for row in reference)
                    if is_ss_practice
                    else (
                        all(
                            np.isfinite(row).all()
                            or (
                                np.isnan(row).all()
                                and probe_design.is_probe_id(case_id)
                            )
                            for row, case_id in zip(
                                reference, practice_ids, strict=False
                            )
                        )
                        if dev_grid.kind(key.challenge_id, key.version) is not None
                        else np.isfinite(reference).all()
                    )
                )
            )
            or type(train_ids) is not tuple
            or type(practice_ids) is not tuple
            or len(practice_ids) != practice_rows
        ):
            raise ValueError("direct public practice bytes or case IDs differ")
        registered_material = (
            battery_bundle_material
            if battery
            else (
                (lambda: battery_versioned_material(key.version))
                if battery_v2
                else (
                    (
                        lambda: physical_material.bundle_material(
                            key.challenge_id, key.version
                        )
                    )
                    if physical
                    else {
                        "1.0": bundle_material,
                        "1.1": bundle_material_v3,
                        "1.2": bundle_material_v4,
                        "1.3": bundle_material_v5,
                    }.get(key.version)
                )
            )
        )
        if registered_material is None:
            raise ValueError("direct public Challenge version is unregistered")
        if (
            self._task_admission
            and not battery
            and not battery_v2
            and not physical
            and key.version
            not in (
                "1.1",
                "1.2",
                "1.3",
            )
        ):
            raise ValueError("direct task admission requires prospective kit")
        # keyed by the deriving function too, so a different function (a replaced module, a test double) never reads
        # another's entry
        source = (
            battery_bundle_material
            if battery
            else (
                battery_versioned_material
                if battery_v2
                else (
                    physical_material.bundle_material
                    if physical
                    else registered_material
                )
            )
        )
        registered = _registered_once(
            (key.challenge_id, key.version, battery, battery_v2, physical, source),
            registered_material,
        )
        if (
            key != registered["challenge_key"]
            or kit != registered["construction_kit"]
            or train != registered["train"]
            or material.get("allowlist_bytes") != registered["allowlist_bytes"]
            or material.get("allowlist_digest") != registered["allowlist_digest"]
            or train_ids != registered["train_case_ids"]
            or practice_ids != registered["practice_case_ids"]
            or not _inputs_equal(material.get("example"), registered["example"])
            or not _inputs_equal(practice, registered["practice_inputs"])
            # Battery 2.0's absent references are NaN in the same rows, under
            # the same authoritative mask.
            or not np.array_equal(
                reference,
                registered["practice_reference"],
                equal_nan=battery_v2
                or is_ss_practice
                or dev_grid.kind(key.challenge_id, key.version) is not None,
            )
            or (
                battery_v2
                and material.get("reference_present") != registered["reference_present"]
            )
            or material.get("expected_output_shape")
            != registered["expected_output_shape"]
            or any(
                material.get(name) != registered[name]
                for name in (
                    "interface_document",
                    "construction_limits_document",
                    "physics_contract",
                    "resource_facts",
                    "disclosure",
                )
            )
        ):
            raise ValueError("direct public material differs from registered fixture")
        if self._pack_check is not None:
            self._pack_check(material)

        def array_digest(array):
            if isinstance(array, tuple):
                return digest(
                    canonical([
                        {"dtype": str(a.dtype), "shape": list(a.shape)}
                        for a in array
                    ])
                    + b"".join(a.tobytes(order="C") for a in array)
                )
            return digest(
                canonical({"dtype": str(array.dtype), "shape": list(array.shape)})
                + array.tobytes(order="C")
            )

        info = research.DirectChallengeInfo(
            "3.0",
            key,
            key.challenge_id + "-train",
            digest(train),
            train_ids,
            key.challenge_id + "-practice",
            array_digest(practice),
            array_digest(reference),
            practice_ids,
            kit["interface_digest"],
            kit["construction_limits_digest"],
            material["physics_digest"],
            digest(canonical(material.get("resource_facts"))),
            digest(canonical(material.get("disclosure"))),
            research.DisclosureClass.PUBLIC_RESEARCH,
        )
        manifest = research.DirectRecipeManifest(
            "3.0",
            key,
            research.canonical_digest(info),
            digest(canonical(kit)),
            info.public_train_digest,
            info.practice_inputs_digest,
            info.practice_reference_digest,
            info.interface_digest,
            info.construction_limits_digest,
            info.physics_digest,
            info.resource_facts_digest,
            info.disclosure_digest,
            (
                research.DIRECT_RECIPE_SOURCE_TASK_OPERATIONS
                if self._task_admission
                and (battery or physical or key.version == "1.3")
                else (
                    research.DIRECT_RECIPE_TASK_OPERATIONS
                    if self._task_admission
                    else research.DIRECT_RECIPE_OPERATIONS
                )
            ),
            research.PROTOCOL_LIMITS,
        )
        return info, manifest

    def _checked(self, key):
        info, manifest = self._snapshot()
        if key != info.challenge_key or (info, manifest) != (
            self.info,
            self.manifest,
        ):
            raise ValueError("direct public material identity changed")
        return info, manifest

    def graph_adapter_for(self, key):
        """Return the exact registered graph adapter, or no capability.

        Synthetic 1.3, and each registered per-version adapter
        (`graph_adapters`: F08 1.4 / F02 2.3, the Validator, 2026-10-20;
        Battery 2.2, 2026-10-22), each only when the served limits carry that
        adapter's exact block. The selector follows the existing full fixture
        recheck. A caller's recipe or an unverified material flag cannot
        select an adapter.
        """
        from . import graph_adapters

        adapter = (
            graph_adapters.module_for(key.challenge_id, key.version)
            if type(key) is research.ChallengeKey
            else None
        )
        if adapter is not None:
            if key != self.info.challenge_key:
                return None
            self._checked(key)
            spec = adapter.spec_for(key.challenge_id, key.version)
            block = self._material["construction_limits_document"].get(
                "graph_training_adapter"
            )
            expected = adapter.adapter_block(spec.challenge_id, spec.version)
            return spec.adapter_id if block == expected else None
        if (
            type(key) is not research.ChallengeKey
            or key.version != "1.3"
            or key != self.info.challenge_key
        ):
            return None
        self._checked(key)
        adapter = self._material["construction_limits_document"].get(
            "graph_training_adapter"
        )
        expected = {
            "schema": "carbon.synthetic-linear-field-2d.graph-training-adapter.v1",
            "id": "synthetic-linear-field-2d-public-jax-graph-v1",
            "source_kind": "graph",
            "train_use_dataset": "synthetic-linear-field-2d-public-train",
            "procedure_schema": "carbon.construction-recipe.v1",
            "output_format": "carbon.numeric-graph.v1",
            "state_schema": "carbon.development.graph-source-state.v1",
        }
        return expected["id"] if adapter == expected else None

    def get_challenge_info(self, key):
        return self._checked(key)[0]

    def get_interaction_manifest(self, key):
        return self._checked(key)[1]


#: The registered public material per (Challenge, version, family) for this process (live 116, 19 Nov 2026: py-spy 18:28Z,
#: every source-upload chunk's `get_challenge_info` re-derived Motor 1.8's public TRAIN and development bank, CPU-bound).
#: The registered material is a pure function of this process's code and the version, so it is derived ONCE; every call
#: still checks the served material against it, field by field, exactly as before.
_REGISTERED: dict = {}
_REGISTERED_LOCKS: dict = {}
_REGISTERED_GUARD = threading.Lock()


def _registered_once(key, derive):
    """``derive()`` for ``key``, computed once per process (single-flight per key; a failure is not kept). Each caller
    gets its OWN deep copy (V2 on 5a226278), so nothing a caller does to it can change the next call's check; bytes
    are immutable and shared, arrays and dicts are copied (far cheaper than the derivation).
    """
    import copy

    found = _REGISTERED.get(key)
    if found is None:
        with _REGISTERED_GUARD:
            lock = _REGISTERED_LOCKS.setdefault(key, threading.Lock())
        with lock:
            found = _REGISTERED.get(key)
            if found is None:
                found = derive()
                _REGISTERED[key] = found
    return copy.deepcopy(found)


class NoPrior:
    def get_prior(self, request):
        raise KeyError("no registered public prior pack")

    def inspect_prior_alignment(self, request):
        raise KeyError("no registered public prior pack")

    def resolve_prior(self, request):
        raise KeyError("no registered public prior pack")


#: The Burgers unexecuted template, unchanged.
BURGERS_SCAFFOLD = {
    "schema_version": "1.0",
    "challenge_id": CHALLENGE.challenge_id,
    "backbone": "fno",
    "parameters": {
        "steps": 512,
        "width": 24,
        "depth": 2,
        "n_modes": 16,
        "hard_initial_condition": True,
        "enforce_mean": True,
    },
}


class Scaffold:
    def __init__(self, contracts, strategy=None, key=CHALLENGE):
        self.contracts = contracts
        self.strategy = BURGERS_SCAFFOLD if strategy is None else strategy
        self.key = key

    def get_mock_scaffold(self, request):
        if (
            request.challenge_key != self.key
            or request.training_support_ref
            != self.contracts.assembly.training_support_ref
            or request.prior_pack_ref is not None
        ):
            raise ValueError("scaffold binding differs")
        strategy = json.loads(canonical(self.strategy))
        return research.MockScaffold(
            research.MockScaffoldRef(
                self.key, content_digest=digest(canonical(strategy))
            ),
            strategy,
            ("MOCK_ONLY", "UNEXECUTED_TEMPLATE", "NOT_AN_OBSERVED_MODEL_RESULT"),
        )


class ResourceBinding:
    def __init__(self, inspection, key=CHALLENGE):
        self.inspection, self.key = inspection, key

    def validate_resource_request(self, key, policy, resource):
        if (key, policy, resource) != (
            self.key,
            self.inspection.policy_ref,
            self.inspection.resource_class_ref,
        ):
            raise ValueError("resource binding differs")


class Queue:
    def enqueue(self, task):
        # Durable provider owns QUEUED state. The supervised tool bridge runs it
        # once and waits without calling the model for status polls.
        pass


@dataclass
class ResearchComposition:
    service: research.LocalResearchService
    tasks: PublicDevelopmentResearchTasks
    executor: PublicResearchExecutor
    discovery: Discovery
    inspection: object
    contracts: object
    population: object
    sampling: object
    measurements: object
    #: The Challenge this composition serves. Every request it answers must
    #: name exactly this key; there is no fallback to another Challenge.
    challenge: object = CHALLENGE


@dataclass(frozen=True)
class ChallengeParts:
    """What one Challenge contributes to the shared B-07 composition.

    The composition itself - compiler seam, discovery, scaffold, resource
    binding, durable tasks, executor and the twelve operations - is shared.
    A Challenge supplies only these, from its own executable registrations.
    """

    key: object
    contracts: object
    recipe_compiler: object
    #: compiler -> (inspection, forecast, policy, resource class)
    resources: object
    population: object
    sampling: object
    measurements: object
    score_document: object
    strategy_schema: object
    practice_scope: object
    scaffold_catalog: object
    scaffold_strategy: dict
    implementation_files: tuple
    disclosure: bytes = b"carbon.autoresearch.public-result.v1"
    on_inspection: object = None
    #: dry_validate answers with the Challenge's submission path
    #: (`ChallengeContractValidation`). False keeps A2's structural check:
    #: the GPU practice composition, whose recipes are its own catalogue's,
    #: not submissions under the Challenge contract.
    contract_validation: bool = True


def make_research_service(
    *,
    root,
    ledger,
    owner,
    image,
    public_material,
    practice,
    julia_image=None,
    cleanup_only=False,
    demand=None,
):
    from .gpu_research import PublicGPUPractice, gpu_catalog
    from .julia_research import JuliaPublicMaterial

    gpu = type(practice) is PublicGPUPractice
    if gpu and (practice.data.ledger is not ledger or practice.data.owner != owner):
        raise ValueError("GPU callback principal/ledger differs")
    scaffold_catalog = (
        public_material.catalogue()
        if type(public_material) is JuliaPublicMaterial
        else public_catalog()
    )
    implementation_files = sorted(Path(__file__).parent.glob("research_*.py"))
    if type(public_material) is JuliaPublicMaterial:
        implementation_files.append(Path(__file__).with_name("julia_research.py"))
    if julia_image is not None:
        implementation_files.append(Path(__file__).with_name("julia_analysis.py"))
    if gpu:
        from .advection_research import PublicAdvectionMaterial
        from .julia_envelope import JuliaEnvelopeMaterial

        scientific_catalogue = (
            public_material.catalogue()
            if type(public_material) in (JuliaPublicMaterial, JuliaEnvelopeMaterial)
            else None
        )
        if type(public_material) is PublicAdvectionMaterial:
            scientific_catalogue = {"scientific_tasks": [public_material.scope]}
        scaffold_catalog = {
            "schema": "carbon.gpu-scientific-scaffold.v1",
            "recipes": gpu_catalog(),
            "scientific_catalogue": scientific_catalogue,
        }
        practice.scaffold_digest = digest(canonical(scaffold_catalog))
        implementation_files.append(Path(__file__).with_name("gpu_research.py"))
    contracts = practice.contracts if gpu else research_contracts()
    population, sampling = population_and_sampling()
    parts = ChallengeParts(
        key=CHALLENGE,
        contracts=contracts,
        recipe_compiler=practice.compile if gpu else compile_recipe,
        resources=lambda compiler: resources(contracts, compiler, gpu=gpu),
        population=population,
        sampling=sampling,
        measurements=measurement_contract(),
        score_document=(
            {"score": None, "scope": practice.scope}
            if gpu
            else document()["objective_math"]
        ),
        strategy_schema=gpu_catalog() if gpu else public_catalog(),
        practice_scope=document(),
        scaffold_catalog=scaffold_catalog,
        scaffold_strategy=BURGERS_SCAFFOLD,
        implementation_files=tuple(implementation_files),
        on_inspection=(
            (lambda inspection: setattr(practice, "inspection", inspection))
            if gpu
            else None
        ),
        contract_validation=not gpu,
    )
    return compose_research_service(
        parts,
        root=root,
        ledger=ledger,
        owner=owner,
        image=image,
        public_material=public_material,
        practice=practice,
        julia_image=julia_image,
        cleanup_only=cleanup_only,
        demand=demand,
    )


def compose_research_service(
    parts,
    *,
    root,
    ledger,
    owner,
    image,
    public_material,
    practice,
    julia_image=None,
    cleanup_only=False,
    demand=None,
):
    """The shared B-07 composition over one Challenge's parts."""
    if type(parts) is not ChallengeParts:
        raise TypeError("ChallengeParts are required")
    key, contracts = parts.key, parts.contracts
    compiler = Compiler(
        candidate_assembly=contracts.assembly,
        candidate_assembly_ref=contracts.assembly.to_ref(),
        parameter_catalog=contracts.catalog,
        parameter_catalog_ref=contracts.catalog.to_ref(
            candidate_assembly=contracts.assembly
        ),
        authoring_origin=contracts.origin,
        authoring_artifacts=contracts.artifacts,
        compiler_identity=SUPPORTED_COMPILER_IDENTITY,
        strategy_limits=strategy_limits(),
    )
    compiler.recipe_compiler = parts.recipe_compiler
    compiler.challenge_key = key
    inspection, forecast, _policy, _resource = parts.resources(compiler)
    if parts.on_inspection is not None:
        parts.on_inspection(inspection)
    population, sampling = parts.population, parts.sampling
    measurements = parts.measurements
    measure_ref = measurement.measurement_ref(measurements)
    score = research.PublicScorePolicyRef(
        key, content_digest=digest(canonical(parts.score_document))
    )
    info = research.ChallengeInfo(
        research.RESEARCH_SCHEMA_VERSION,
        key,
        key.version,
        contracts.assembly.physical_system_ref,
        contracts.assembly.candidate_output_ref,
        population.to_ref(),
        sampling.to_ref(),
        contracts.assembly.training_support_ref,
        measure_ref,
        score,
        research.DisclosureClass.PUBLIC_RESEARCH,
    )
    manifest = research.InteractionManifest(
        research.RESEARCH_SCHEMA_VERSION,
        key,
        info.to_ref(),
        info.physical_system_ref,
        info.candidate_output_ref,
        info.instance_distribution_ref,
        info.sampling_plan_ref,
        info.training_support_ref,
        info.measurement_contract_ref,
        info.public_score_policy_ref,
        contracts.assembly.to_ref(),
        research.StrategySchemaRef(
            key, content_digest=digest(canonical(parts.strategy_schema))
        ),
        contracts.catalog.to_ref(candidate_assembly=contracts.assembly),
        research.CompilerIdentity(
            SUPPORTED_COMPILER_IDENTITY.compiler_id,
            SUPPORTED_COMPILER_IDENTITY.compiler_version,
            SUPPORTED_COMPILER_IDENTITY.implementation_digest,
            research.CompilerEnvironmentRef(
                key,
                content_digest=contracts.assembly.environment_pins[0].content_digest,
            ),
        ),
        (),
        research.PracticeScopeStatementRef(
            key, content_digest=digest(canonical(parts.practice_scope))
        ),
        (),
        research.PublicScaffoldCatalogRef(
            key, content_digest=digest(canonical(parts.scaffold_catalog))
        ),
        research.NoPriorAvailability(),
        inspection.policy_ref,
        research.DisclosurePolicyRef(key, content_digest=digest(parts.disclosure)),
        research.SUPPORTED_OPERATIONS,
        research.PROTOCOL_LIMITS,
        (),
    )
    discovery = Discovery(info, manifest, key)
    prior = NoPrior()
    executor = PublicResearchExecutor(
        demand=demand,
        cleanup_only=cleanup_only,
        julia_image=julia_image,
        ledger=ledger,
        owner=owner,
        image=image,
        public_material=public_material,
        practice=practice,
    )
    tasks = PublicDevelopmentResearchTasks(
        root=root,
        requester=owner,
        challenge_catalog_provider=discovery,
        manifest_provider=discovery,
        compilation_resolver=compiler,
        prior_resolver=prior,
        resource_resolver=ResourceBinding(inspection, key),
        executor=executor,
        task_queue=Queue(),
        worker_implementation_digest=digest(
            canonical(
                {
                    name.name: digest(name.read_bytes())
                    for name in parts.implementation_files
                }
            )
        ),
        environment_digest=contracts.assembly.environment_pins[0].content_digest,
        receipt_limitations=(
            "LOCAL_RESEARCH_ONLY",
            "NOT_OFFICIAL_EVIDENCE",
            "NOT_SCIENTIFICALLY_QUALIFIED",
            "NO_LEARNED_AGGREGATION_AUTHORITY",
        ),
    )
    executor.request_resolver = tasks.request_for_execution
    service = research.LocalResearchService(
        research.ExternalPublicResearchContext(
            discovery,
            discovery,
            prior,
            Scaffold(contracts, parts.scaffold_strategy, key),
            (
                ConstructionRecipeValidation(key)
                if takes_construction_recipes(key)
                else (
                    ChallengeContractValidation(key)
                    if parts.contract_validation
                    else research.A2ValidationProvider()
                )
            ),
            (
                ConstructionRecipeCompilation(key)
                if takes_construction_recipes(key)
                else compiler
            ),
            prior,
            inspection,
            forecast,
            tasks,
        )
    )
    return ResearchComposition(
        service,
        tasks,
        executor,
        discovery,
        inspection,
        contracts,
        population,
        sampling,
        measurements,
        key,
    )
