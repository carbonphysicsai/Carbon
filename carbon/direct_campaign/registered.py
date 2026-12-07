"""The direct campaign of a version registered by data (owner G-LEAD-61): the shared one, bound to its own pinned module.

A version with a build row (`challenge_registry.exam_build`) and an entry row (`exam_entry`) has a research campaign when its
build module also states its PRACTICE MEASUREMENT, which no code here chooses:

- ``error_scale(challenge_id, version)``: the registered practice error scale, as `practice.error_scale` serves one;
- ``practice_summary(challenge_id, version, rows, material)``: exactly ``{cases, n_scored, aggregate_error, components}``,
  the aggregate practice result on that scale, with exactly the ``PRACTICE_COMPONENTS``. A miner is served those four
  (counts and finite numbers) and what the spec states; any other key, per-case or not, refuses the whole summary;
- ``PRACTICE_COMPONENTS``: ``((name, label), ...)``, the aggregate's components in order;
- optional ``practice_gates(challenge_id, version, rows, material)``: ``{gate: failing answers}`` of the version's
  PUBLISHED physics gates over the public practice answers; the summary then adds ``gate_failures`` (failing gates only, as Battery) and ``eligible``;
- ``train_facts(challenge_id, version)``: public TRAIN's registered facts, as `contracts.train_facts` serves them;
- optional ``UNIT_LABELS`` (units `contracts.UNIT_LABELS` does not name; a module serving many versions gives
  ``unit_labels(challenge_id, version)`` instead, `module_unit_labels`) and ``FACTS`` / ``LABELS`` (the owner-approved
  facts and clause labels, as `facts` keeps them; each one absent is HUMAN_INPUT and fails closed where it is read).

The module is pinned by sha256 in its row, so these values are the row's. A version without a complete, well-formed set has
no campaign and its reason is in `REFUSED`; a nearby version or family is never used in its place. A version the code serves
is never read from a row. The exam's own practice dual grades a version its family's code registers; here it says it is not
available, so practice feedback is the registered aggregate alone.
"""

from __future__ import annotations

import contextvars
import functools
import logging
import math
from dataclasses import dataclass
from types import SimpleNamespace

from carbon.challenge_registry import exam_build, exam_entry, exam_registry

from .spec import HUMAN_INPUT, Spec

_LOG = logging.getLogger(__name__)
#: ``{(challenge id, version): reason}`` of every registered version that gets no campaign.
REFUSED: dict = {}
#: One prefix for every registered version: its identifiers are already scoped by its Challenge key.
PREFIX = "registered"
PRACTICE_PROVENANCE = "REGISTERED_PUBLIC_PRACTICE"
BACKENDS = ("torch_cpu", "jax")
#: What a campaign's build module must define beside `exam_build.FUNCTIONS`.
FUNCTIONS = ("error_scale", "practice_summary", "train_facts")
#: All a module's practice summary may hold.
_SUMMARY = {"cases", "n_scored", "aggregate_error", "components"}
SCORE_MEANING = (
    "Practice error on the Challenge's registered scale: lower is better and 0 means the model matches the reference on "
    "every scored case. It is an error, not a grade, and not an exam score."
)
_TRAIN_FACTS = {
    "train_cases",
    "train_dtype",
    "train_provenance_sha256",
    "file",
    "format",
}


class CampaignRefused(ValueError):
    """A registered version's campaign parts are missing or malformed."""


@dataclass(frozen=True)
class RegisteredSpec(Spec):
    """`spec.Spec` for exactly one version registered by data; every value is its module's."""

    #: The digest of the version's registry row: another row is another spec (the shared caches are keyed by it).
    row_digest: str

    @property
    def _key(self):
        return self.challenge_id, self.versions[0]

    def public(self):
        return exam_build.module(*self._key)

    def output_dtype(self):
        from carbon.challenge_kit.interface_dtype import output_dtype

        return output_dtype(self.public().interface_document(*self._key))

    def error_scale(self, version):
        return self.public().error_scale(self.challenge_id, version)

    def components(self):
        return tuple(tuple(item) for item in _components(self.public(), self._key))

    def unit_labels(self):
        return dict(module_unit_labels(self.public(), self._key))

    def fact(self, name):
        return getattr(self.public(), "FACTS", {}).get(name, HUMAN_INPUT)

    def fact_label(self, name):
        return getattr(self.public(), "LABELS", {}).get(name)

    def practice_summary(self, version, rows, material):
        value = self.public().practice_summary(
            self.challenge_id, version, rows, material
        )
        names = tuple(name for name, _label in self.components())
        if (
            type(value) is not dict
            or set(value) != _SUMMARY
            or type(value["cases"]) is not int
            or value["cases"] != len(rows)
            or type(value["n_scored"]) is not int
            or not 0 < value["n_scored"] <= value["cases"]
            or type(value["components"]) is not dict
            or tuple(value["components"]) != names
            or not all(
                type(number) is float and math.isfinite(number)
                for number in (
                    value["aggregate_error"],
                    *value["components"].values(),
                )
            )
        ):
            # a nonfinite, per-case or unnamed value never reaches a miner's feedback
            raise ValueError("registered_practice_summary_invalid")
        return {
            **self._practice_gates(version, rows, material),
            "cases": value["cases"],
            "outputs": list(material["interface_document"]["output"]["names"]),
            "dtype": self.output_dtype(),
            "n_cases": value["cases"],
            "n_scored": value["n_scored"],
            "score": value["aggregate_error"],
            "score_meaning": SCORE_MEANING,
            "aggregate_error": value["aggregate_error"],
            "components": dict(value["components"]),
            "error_scale": self.error_scale(version),
            "status": "aggregate_on_registered_scale",
        }

    def _practice_gates(self, version, rows, material):
        """``{gate_failures, eligible}`` when the module states its PUBLISHED physics gates (optional
        ``practice_gates(challenge_id, version, rows, material)``: ``{gate: failing answers}``), else nothing (as
        before). The grade fails a whole submission on any failing answer, so ``eligible`` is False when any count is
        not 0 (walk 1, 28 Nov 2026: the RB starter failed g3 in its paid grade, practice had not said). Gate names and
        counts over the public practice answers only; any other shape refuses the whole summary.
        """
        gates = getattr(self.public(), "practice_gates", None)
        if gates is None:
            return {}
        counts = gates(self.challenge_id, version, rows, material)
        if (
            type(counts) is not dict
            or not counts
            or any(type(name) is not str or not name for name in counts)
            or any(
                type(n) is not int or not 0 <= n <= len(rows) for n in counts.values()
            )
        ):
            raise ValueError("registered_practice_gates_invalid")
        return {
            # the shared practice name (Battery, Cooling, Motor; the page reads it): failing gates only
            "gate_failures": {name: n for name, n in counts.items() if n},
            "eligible": not any(counts.values()),
        }

    def dual_feedback(self, version):
        from carbon.scoring import practice_dual

        return practice_dual.unavailable_v2(
            self.challenge_id, version, "practice_version_not_registered"
        )


def module_unit_labels(module, key) -> dict:
    """The units a version's module labels beyond `contracts.UNIT_LABELS`: its per-version ``unit_labels(challenge,
    version)`` when it has one (one shared module serving every data family: `data_family_build`, whose facts name
    them), else its static ``UNIT_LABELS`` (``{}`` when it has none), as before for every module without the function.
    """
    per_version = getattr(module, "unit_labels", None)
    if callable(per_version):
        return per_version(*key)
    # as written (never coerced): `_check` refuses a table that is not a dict of strings
    return getattr(module, "UNIT_LABELS", {})


def _components(module, key):
    """A version's practice components: its module's per-version ``practice_components(challenge, version)`` when it has
    one (`data_family_build`, a facts file's pinned measurement), else its static ``PRACTICE_COMPONENTS``, as before.
    """
    per_version = getattr(module, "practice_components", None)
    if callable(per_version):
        return per_version(*key)
    return getattr(module, "PRACTICE_COMPONENTS", None)


def _check(key) -> None:
    """The version's module states a complete practice measurement, in the interface the shared campaign serves."""
    import numpy as np

    from carbon.challenge_kit.interface_dtype import output_dtype

    from .contracts import PRECISION, UNIT_LABELS

    module = exam_build.module(*key)
    missing = [name for name in FUNCTIONS if not callable(getattr(module, name, None))]
    components = _components(module, key)
    if missing or type(components) is not tuple or not components:
        raise CampaignRefused("campaign_needs_its_practice_measurement")
    if not all(
        type(item) is tuple
        and len(item) == 2
        and all(type(text) is str and text for text in item)
        for item in components
    ) or len({name for name, _label in components}) != len(components):
        raise CampaignRefused("campaign_components_malformed")
    units = module_unit_labels(module, key)
    facts, labels = (getattr(module, name, {}) for name in ("FACTS", "LABELS"))
    if not all(
        type(table) is dict
        and all(type(text) is str and text for item in table.items() for text in item)
        for table in (units, facts, labels)
    ):
        raise CampaignRefused("campaign_facts_malformed")
    # a label is a stated fact's; the one fact a clause always needs a label for has one
    if any(name.split(".")[0] not in facts for name in labels) or (
        "known_limitation" in facts and "known_limitation" not in labels
    ):
        raise CampaignRefused("campaign_facts_malformed")
    interface = module.interface_document(*key)
    try:
        fields = [
            unit
            for side in ("input", "output")
            for _name, unit in zip(
                interface[side]["names"], interface[side]["units"], strict=True
            )
        ]
        declared = output_dtype(interface)
        train = module.train_facts(*key)
        wanted = exam_build.block(*key)["graph_spec"]["dtype"]
        if not (
            fields
            and all(unit in UNIT_LABELS or unit in units for unit in fields)
            and interface["train_dtype"] in PRECISION
            and np.dtype(declared) == np.dtype(wanted)
            and (wanted != "float32" or declared == "<f4")
            and _TRAIN_FACTS <= set(train)
            and train["train_dtype"] == interface["train_dtype"]
        ):
            raise CampaignRefused("campaign_interface_unserved")
    except (KeyError, TypeError, ValueError) as error:
        raise CampaignRefused("campaign_interface_unserved") from error


def _refuse(key, reason) -> None:
    if REFUSED.get(key) != reason:
        REFUSED[key] = reason
        _LOG.warning("exam registry campaign %r refused: %s", key, reason)


def keys() -> tuple:
    """Every registered version that has a campaign; a retired one has none. Read once per set of rows (add-only)."""
    return _serving(
        tuple(
            (key, exam_registry.digest(*key))
            for key, row in sorted(exam_entry.rows().items())
            if row["status"] != "retired"
        )
    )


@functools.lru_cache(maxsize=4)
def _serving(named) -> tuple:
    found = []
    for key, _digest in named:
        try:
            _check(key)
        except (CampaignRefused, exam_build.ExamBuildRefused) as refused:
            _refuse(key, str(refused))
            continue
        except Exception as error:  # noqa: BLE001
            # its module's own failure is this version's alone: it never takes another campaign down with it
            _refuse(key, "campaign_module_failed: " + type(error).__name__)
            continue
        found.append(key)
    return tuple(found)


def spec_for(challenge_id: str, version: str) -> RegisteredSpec:
    """The version's spec, one per row (its research key is one variable), or a refusal: it has no campaign."""
    if (challenge_id, version) not in keys():
        raise ValueError("registered direct campaign version required")
    return _spec(challenge_id, version, exam_registry.digest(challenge_id, version))


@functools.lru_cache(maxsize=64)
def _spec(challenge_id, version, row_digest):
    return RegisteredSpec(
        challenge_id,
        PREFIX,
        exam_registry.field(challenge_id, version, "entry")["title"],
        (version,),
        "",
        PRACTICE_PROVENANCE,
        contextvars.ContextVar("carbon_registered_research_key", default=None),
        row_digest,
    )


def campaign(challenge_id: str, version: str) -> SimpleNamespace:
    """What `challenge_registry.campaigns._direct` composes: the key, hooks and view one family package holds each."""
    from . import campaign as shared
    from . import research_view, spec

    own = spec_for(challenge_id, version)

    async def evaluate_frozen(prepared, epoch, strategy):
        return await shared.evaluate_frozen(
            own, prepared, epoch, strategy, record=shared.record_verdict
        )

    return SimpleNamespace(
        SPEC=own,
        PRACTICE_PROVENANCE=PRACTICE_PROVENANCE,
        FEEDBACK_MODES=shared.FEEDBACK_MODES,
        BACKENDS=BACKENDS,
        key_for=functools.partial(spec.key_for, own),
        keyed=functools.partial(spec.keyed, own),
        research_key=functools.partial(spec.research_key, own),
        manifest_document=functools.partial(shared.manifest_document, own),
        check_attached=functools.partial(shared.check_attached, own),
        compose=functools.partial(shared.compose, own),
        prepare_registered=functools.partial(shared.prepare, own),
        evaluate_frozen=evaluate_frozen,
        record_verdict=shared.record_verdict,
        agent_observation=functools.partial(shared.agent_observation, own),
        research_view=functools.partial(research_view.research_view, own),
    )
