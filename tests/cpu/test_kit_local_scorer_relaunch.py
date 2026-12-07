"""The kit's local scorer reads the public TRAIN of the relaunch versions (RB 2.1, AI Chip Cooling 1.1, Motor 1.10).

A version a build row serves (`exam_build.module`) takes its TRAIN bytes and input names from its build module, as the
official material does; a data-family TRAIN carries no numeric-interface provenance, so reading one there failed for
Motor 1.10. The names are the build module's served interface, as many as the registered graph spec's inputs; a
data family's TRAIN bytes are the facts file's pinned TRAIN.

Public files only.
"""

from __future__ import annotations

import hashlib

import pytest

from carbon.challenge_kit import local_scorer
from carbon.challenge_registry import exam_build, exam_registry

RELAUNCH = (
    ("f08-ribbed-bracket", "2.1"),
    ("ai-chip-cooling", "1.1"),
    ("electric-motor-magnetics", "1.10"),
)


@pytest.mark.parametrize("key", RELAUNCH)
def test_the_local_scorer_reads_each_relaunch_public_train(key):
    spec = exam_registry.field(*key, "build")["graph_spec"]
    material = local_scorer.public_train(*key)
    assert type(material["train"]) is bytes and material["train"]
    names = material["input_names"]
    assert len(names) == spec["inputs"] == len(set(names))
    assert all(type(name) is str and name for name in names)
    served = exam_build.module(*key).interface_document(*key)
    assert names == list(served["input"]["names"])
    if exam_registry.field(*key, "build")["module"] == exam_build.DATA_MODULE:
        assert hashlib.sha256(material["train"]).hexdigest() == spec["train_sha256"]
