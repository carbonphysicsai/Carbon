"""A self-trust candidate's inference container binds its recipe with the host's trust decision (miner-x walk F6).

Claims:
1. A trust candidate's control binding carries ``offers_self_trust: True``; any other binding is the same object.
2. With it, `bind_recipe` accepts a trust-declaring recipe even where the graph adapter registry is absent (as in the
   inference container), and refuses it without it (the failure the walk met).
3. The inference control is built through `inference_binding` (one control site).

The binding and the recipe are synthetic.
"""

from __future__ import annotations

import inspect

import pytest

from carbon.development_session import bundle_construction_worker as worker
from carbon.development_session import construction_recipe as cr

BINDING = {
    "challenge_id": "synthetic-challenge",
    "challenge_version": "9.9",
    "train_digest": "sha256:" + "1" * 64,
    "interface_digest": "sha256:" + "2" * 64,
    "construction_limits_digest": "sha256:" + "3" * 64,
}


def _declaring_recipe():
    return {
        "schema": "carbon.construction-recipe.v1",
        "challenge": {
            "id": BINDING["challenge_id"],
            "version": BINDING["challenge_version"],
            "train_digest": BINDING["train_digest"],
            "interface_digest": BINDING["interface_digest"],
            "construction_limits_digest": BINDING["construction_limits_digest"],
        },
        "source": {"kind": "graph", "submission_digest": "sha256:" + "0" * 64},
        "procedure": {
            "entrypoint": None,
            "configuration": {"training": {}},
            "train_use": {"dataset": "synthetic", "train_fraction": 0.8},
            "initial_state": None,
        },
        "output": {
            "format": "synthetic",
            "interface_digest": cr.trust_declaration_digest(
                BINDING["interface_digest"]
            ),
        },
    }


def test_a_trust_candidate_carries_the_host_decision_and_others_are_unchanged():
    assert worker.inference_binding(BINDING, 3) == {
        **BINDING,
        "offers_self_trust": True,
    }
    assert worker.inference_binding(BINDING, 0) is BINDING


def test_the_container_binds_a_declaring_recipe_only_with_the_host_decision(
    monkeypatch,
):
    # the inference container has no graph adapter registry: the registry read answers "offers none"
    monkeypatch.setattr(cr, "_version_offers_self_trust", lambda *_: False)
    recipe = _declaring_recipe()
    with pytest.raises(cr.RecipeRefused, match="construction_recipe_output_invalid"):
        cr.bind_recipe(recipe, **BINDING)
    bound = cr.bind_recipe(recipe, **worker.inference_binding(BINDING, 3))
    assert bound.declares_self_trust


def test_the_inference_control_is_built_through_inference_binding():
    source = inspect.getsource(worker)
    assert source.count('"binding": inference_binding(binding, trust_outputs),') == 1
