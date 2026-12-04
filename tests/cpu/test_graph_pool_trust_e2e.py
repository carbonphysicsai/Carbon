"""A SELF-TRUST graph candidate through the door's retention and COUNTED pool grade (walk 1, 28 Nov 2026).

On the testnet walk a self-trust candidate built and inferred, then the door refused its own evidence wherever a check
demanded the base receipt's exact key set. This drives one trust grade through the same real path as the plain counted
e2e (`test_graph_pool_counted_e2e`): v5 custody of its originals (graded and timed receipts naming ``sigma_digest`` and
``trust_outputs``, the sigma role), the counted regrade on the pool bank (its own graded sigma kept and bound), the
dual producer's saved-inference measurement, the repeat pair read under the per-thread trust opt-in that
`_regrade_retained_entry` enters, the score engine, ExamCap and the pool filing. A key-set check that refuses a trust
candidate's receipts fails this test.

Fixture limits: the sealed pool is Motor 1.5's (the counted pool fixture), and Motor 1.5 offers no trust interface,
so its registered Spec is given ``trust_outputs`` = 2 here (monkeypatch). Its adapter block, limits and kit are then
derived from that Spec, as for a registered trust version. The trust state is the real v3 codec's output over a real
lowered W + k graph with zero parameters. The fit, receipts, sigma values, worker outputs and repeat pair are
synthetic, and no worker, trainer or trust program runs. Nothing here qualifies a trust model, earns a crown or
carries any authority.
"""

# ruff: noqa: F811 (the imported case fixture is received by tests)
from __future__ import annotations

import contextlib
import dataclasses
import json
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("jax")

from test_graph_pool_counted_e2e import OWNER, TASK, _cap_rows, _grade, _setup
from test_physical_dual_pack_end_to_end import _pair
from test_pool_dual_e2e import MOTOR, VERSION, case  # noqa: F401
from test_public_bundle_model_custody import _sha

from carbon.challenge_kit import physical_material
from carbon.challenge_validator import lean_recipe_retention as retention
from carbon.development_session import paired_inference
from scripts.dev.score_lab import public_unbound_custody as custody

#: The trust outputs this fixture's version is given (synthetic; the real trust versions register their own).
K = 2
KEY = (MOTOR, VERSION)


def _trust_producer(monkeypatch):
    """A real trust state: zero parameters of a lowered W + k graph, frozen by the registered trust codec."""
    import jax.numpy as jnp
    from test_graph_route_v2 import _x64

    from carbon.development_session import (
        bundle_graph_state,
        graph_adapters,
        physical_graph_state_v3,
    )
    from carbon.development_session import physical_graph_adapter_v2 as adapter
    from carbon.development_session.construction_recipe import ConstructionRecipe
    from carbon.level4 import allowlist as allowlist_module
    from carbon.level4 import graph, initializers, intake, staging, submission
    from carbon.level4.tooling import through_bprime

    spec = dataclasses.replace(adapter.SPECS[KEY], trust_outputs=K)
    monkeypatch.setitem(adapter.SPECS, KEY, spec)
    material = physical_material.bundle_material(*KEY)
    assert "trust" in material["construction_limits_document"]["graph_training_adapter"]
    allowed = allowlist_module.Allowlist(adapter.served_allowlist_bytes(*KEY))
    hidden, width = 16, spec.outputs + K
    with _x64(KEY):
        dtype = jnp.float64 if spec.dtype == "float64" else jnp.float32

        def forward(w1, b1, w2, b2, x):
            return jnp.tanh(x @ w1 + b1) @ w2 + b2

        _, document, _ = through_bprime(
            forward,
            (
                jnp.zeros((spec.inputs, hidden), dtype),
                jnp.zeros((hidden,), dtype),
                jnp.zeros((hidden, width), dtype),
                jnp.zeros((width,), dtype),
                jnp.ones((8, spec.inputs), dtype),
            ),
            role="forward",
            allowlist=allowed,
            input_names=[
                "params/0",
                "params/1",
                "params/2",
                "params/3",
                adapter.INPUT_NAME,
            ],
            max_bytes=intake.BOUNDS["document_bytes"],
        )

    def parameter(index, initializer, axes):
        return {
            "input": f"params/{index}",
            "initializer": initializer,
            "fan_in_axes": axes[0],
            "fan_out_axes": axes[1],
        }

    manifest, files = submission.build(
        challenge=spec.challenge_id,
        interface=adapter.graph_interface(spec, trust=True).digest(),
        allowlist=allowed,
        forward=document,
        init_spec={
            "schema": initializers.SCHEMA,
            "graph": graph.digest(document),
            "parameters": [
                parameter(0, "glorot_normal", ([0], [1])),
                parameter(1, "zeros", ([], [])),
                parameter(2, "glorot_normal", ([0], [1])),
                parameter(3, "zeros", ([], [])),
            ],
        },
    )
    # the version's own template: it declares self-trust and holds TRAIN rows back for the trust head
    recipe = ConstructionRecipe.from_dict(
        graph_adapters.graph_recipe(*KEY, submission.digest(manifest))
    )
    assert recipe.declares_self_trust
    permitted = allowlist_module.Allowlist(material["allowlist_bytes"])
    doc = graph.parse(
        files[manifest["documents"]["forward"]],
        max_bytes=bundle_graph_state._limits(permitted)[1],
    )
    parameters = [
        np.zeros(entry["shape"], dtype=entry["dtype"])
        for entry in doc["graphs"][doc["entry"]]["inputs"]
        if entry["name"].startswith("params/")
    ]
    dtype = parameters[0].dtype
    state = physical_graph_state_v3.freeze(
        recipe,
        doc,
        [parameters],
        permitted,
        np.zeros(spec.outputs, dtype),
        np.ones(spec.outputs, dtype),
        np.ones((1, spec.outputs), dtype),
        trust_width=K,
    )
    fit = {
        "adapter_id": "synthetic-codec-fixture",
        "trainer_sha256": _sha(b"synthetic-trainer-declaration"),
        "members": 1,
        "steps": [1],
        "train_cases": 1,
        "train_loss": 0.0,
        "member_losses": [0.0],
        "params_sha256": _sha(b"synthetic-parameter-declaration"),
        "recipe_digest": recipe.digest,
        "trust": {"status": "trained", "held_out_rows": 4},
        "trust_trainer_sha256": _sha(b"synthetic-trust-trainer-declaration"),
    }
    return {
        "material": material,
        "recipe": recipe,
        "source": staging.envelope(submission.canonical(manifest), files),
        "state": state,
        "fit": fit,
        "trust_outputs": K,
    }


def _regrade_root(fixture):
    (root,) = [
        path
        for path in fixture.base.iterdir()
        if path.is_dir() and path.name != TASK and not path.name.endswith(".evaluation")
    ]
    return root


def test_a_self_trust_grade_is_retained_counted_and_filed_like_the_plain_one(
    case, tmp_path, monkeypatch
):
    fixture = _setup(case, tmp_path, monkeypatch, trust=_trust_producer(monkeypatch))
    manifest = json.loads((fixture.base / (TASK + ".roles.json")).read_bytes())
    assert manifest["source_schema"] == custody.GRAPH_ENSEMBLE_TRUST_STATE_SCHEMA
    assert manifest["roles"]["sigma"] == {"file": "sigma.json", "codec": "json"}
    graded = json.loads(fixture.artifacts["inference-receipt.json"])
    timed = json.loads(fixture.artifacts["timed-query-receipt.json"])
    assert graded["trust_outputs"] == timed["trust_outputs"] == K
    assert graded["sigma_digest"] == _sha(fixture.artifacts["sigma.json"])
    result = _grade(fixture, counted=True)
    assert result["private_evaluation_state"] == "BOUND_DEVELOPMENT_ONLY", result
    assert fixture.calls == ["bank", "pair", "single"]
    assert _cap_rows(fixture) == [
        (TASK, "GRADED", "COUNTED", "SCORED_DEVELOPMENT_CANDIDATE", OWNER, 7)
    ]
    assert result["ladder_feedback_state"] == "RECORDED"
    assert result["koth_comparison"]["outcome"] == "UNAVAILABLE"
    assert fixture.store.incumbent() is None
    assert fixture.store.submission(TASK)["state"] == "RECONSTRUCTED"
    assert result["official_eligible"] is False
    # the counted regrade keeps its OWN graded sigma, bound to its own receipt, as a custody role
    regrade = _regrade_root(fixture)
    receipt = json.loads((regrade / "inference-receipt.json").read_bytes())
    assert receipt["trust_outputs"] == K
    assert receipt["sigma_digest"] == _sha((regrade / "sigma.json").read_bytes())
    roles = json.loads((fixture.base / (regrade.name + ".roles.json")).read_bytes())
    assert roles["roles"]["sigma"] == {"file": "sigma.json", "codec": "json"}


@pytest.mark.parametrize("refusal", ["repeat_trust_count_differs", "no_trust_opt_in"])
def test_a_trust_repeat_pair_off_the_graded_count_refuses_typed(
    case, tmp_path, monkeypatch, refusal
):
    fixture = _setup(case, tmp_path, monkeypatch, trust=_trust_producer(monkeypatch))
    if refusal == "repeat_trust_count_differs":
        receipt = {**fixture.worker["inference_receipt"], "trust_outputs": K + 1}
        outputs = json.loads(fixture.artifacts["predictions.json"])
        monkeypatch.setattr(
            paired_inference,
            "infer_frozen_pair",
            lambda _ledger, **_kwargs: SimpleNamespace(
                evidence=json.loads(_pair(receipt, [outputs, outputs]))
            ),
        )
    else:
        # the regression this test guards: without the per-thread opt-in the shared reader refuses every trust pair
        from carbon.scoring import trust_pair_receipt

        monkeypatch.setattr(
            trust_pair_receipt, "accepting", lambda _k: contextlib.nullcontext()
        )
    with pytest.raises(retention.RetentionUnavailable) as raised:
        _grade(fixture, counted=True)
    assert raised.value.code == "dual_repeat_evidence_unavailable:receipt_shape"
    assert [(row[2], row[3]) for row in _cap_rows(fixture)] == [
        ("RELEASED", "UNAVAILABLE")
    ]
    assert fixture.store.incumbent() is None
