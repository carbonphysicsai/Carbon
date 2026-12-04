"""Every registered self-trust version's receipts through the walk-fixed checks (Lead row, 28 Nov 2026: the owner wants
each walk bug checked on Motor 1.9 and the joint).

Walk 1 (RB 2.0) found the door refusing a trust candidate's receipts wherever a check wanted the base key set (bug 1)
and comparing a single-call stage's trust rows with the whole bank (bug 2, `test_single_call_timing`). The fixes key on
the receipt's own trust fields, never on a version, so they serve every trust version; this file runs each registered
trust version's count k (read from the registry, never a literal list) through them. A version with no trust interface
(the joint today: no registered id, no trust registration) never carries the fields, so its receipts read as before.
"""

import json

import pytest
from test_inference_pair_evidence import change_receipt, fixture, per_case, read

from carbon.development_session import physical_graph_adapter_v2 as v2
from carbon.development_session import physical_graph_trust_registry as registry
from carbon.scoring import bundle_benchmark_core as core
from carbon.scoring import trust_pair_receipt
from carbon.scoring.inference_pair_evidence import PairEvidenceRefused

SIGMA = "sha256:" + "5" * 64
#: (key, k) of every SERVED version that offers a trust interface (RB 2.0 by its build row).
SERVED = {
    key: spec.trust_outputs for key, spec in v2.SPECS.items() if spec.trust_outputs
}
#: (key, k) of every trust TRAINING registration in code whose version is not served on this base yet (Motor 1.9:
#: k = its sigma floor's length, `motor19_trust_derive.OUTPUTS`; review-c 28 Nov: 1.9 is not in SPECS on code/main, so
#: without this no case ran its count). The receipt checks key on the fields alone, so its count runs through them here.
REGISTERED = {
    key: len(entry["sigma_floor"])
    for key, entry in registry.REGISTRATIONS.items()
    if key not in SERVED and type(entry.get("sigma_floor")) is tuple
}
TRUST = sorted({**REGISTERED, **SERVED}.items())
BASE = {
    "schema": "carbon.development.bundle-inference.v1",
    "recipe_digest": SIGMA,
    "state_digest": SIGMA,
    "inputs_digest": SIGMA,
    "predictions_digest": SIGMA,
}


def test_rb_20_is_served_with_trust_motor_19_is_registered_and_no_joint_version_offers_it():
    keys = {key for key, _ in TRUST}
    assert ("f08-ribbed-bracket", "2.0") in SERVED
    # Motor 1.9's trust is registered for training; its count is exercised here whether or not this base serves it
    assert ("electric-motor-magnetics", "1.9") in keys
    assert (
        len({k for _, k in TRUST}) >= 2
    )  # at least two distinct counts run (5 and 22)
    # the joint exam has no registered challenge id or version yet (gate_laws.joint CHALLENGE None), so no trust row
    assert not any("joint" in challenge for challenge, _ in keys)


@pytest.mark.parametrize(("key", "k"), TRUST)
def test_each_trust_versions_graded_and_timed_receipts_pass_the_scoring_core(key, k):
    graded = {**BASE, "sigma_digest": SIGMA, "trust_outputs": k}
    timed = {
        **graded,
        "schema": "carbon.development.bundle-inference.v2",
        "measurement": {},
    }
    assert core._trust_fields(graded) == core._TRUST_RECEIPT_FIELDS
    assert core._trust_fields(timed) == core._TRUST_RECEIPT_FIELDS
    assert core._trust_fields(BASE) == frozenset()
    assert core._trust_fields({**BASE, "trust_outputs": k}) is None
    artifacts = {"inference-receipt.json": json.dumps(graded).encode()}
    assert trust_pair_receipt.graded_trust_outputs(artifacts) == k


@pytest.mark.parametrize(("key", "k"), TRUST)
def test_each_trust_versions_repeat_pair_reads_under_its_own_count_only(key, k):
    packet, kwargs = fixture()
    packet = per_case(packet)
    for name in ("primary", "repeat"):
        change_receipt(
            packet[name],
            lambda receipt: receipt.update(sigma_digest=SIGMA, trust_outputs=k),
        )
    kwargs = {**kwargs, "procedure": "per_case"}
    with trust_pair_receipt.accepting(k):
        assert read(packet, kwargs).timing_s == (None, None)
    with (
        trust_pair_receipt.accepting(k + 1),
        pytest.raises(PairEvidenceRefused, match="receipt_shape"),
    ):
        read(packet, kwargs)
