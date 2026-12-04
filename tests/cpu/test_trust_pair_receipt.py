"""A self-trust candidate's repeat-pair receipts (walk 1, 28 Nov 2026; review-c): the shared pair reader is unchanged,
and a trust grade opts in per thread with its graded trust count (`carbon.scoring.trust_pair_receipt`).
"""

import json
import threading

import pytest
from test_inference_pair_evidence import change_receipt, fixture, per_case, read

from carbon.scoring import trust_pair_receipt
from carbon.scoring.inference_pair_evidence import PairEvidenceRefused

SIGMA = "sha256:" + "5" * 64


def _trust_pair(k=3, sigma=SIGMA, fields=("sigma_digest", "trust_outputs")):
    """A per-case pair whose two phases carry the trust fields, as `_infer_state` keeps them (seven fields)."""
    packet, kwargs = fixture()
    packet = per_case(packet)
    values = {"sigma_digest": sigma, "trust_outputs": k}
    for name in ("primary", "repeat"):
        change_receipt(
            packet[name], lambda receipt: receipt.update({f: values[f] for f in fields})
        )
    return packet, {**kwargs, "procedure": "per_case"}


def test_a_trust_pair_reads_under_its_graded_count_and_refuses_outside_it():
    packet, kwargs = _trust_pair()
    with pytest.raises(PairEvidenceRefused, match="receipt_shape"):
        read(packet, kwargs)
    with trust_pair_receipt.accepting(3):
        result = read(packet, kwargs)
    assert result.outputs == ((1.0, 2.0, 3.0), (1.0, 2.0, 3.0))
    assert result.timing_s == (None, None)
    # restored after the block
    with pytest.raises(PairEvidenceRefused, match="receipt_shape"):
        read(packet, kwargs)


@pytest.mark.parametrize(
    "change",
    [
        {"k": 4},  # not the graded count
        {"k": True},
        {"sigma": "5" * 64},
        {"sigma": None},
        {"fields": ("trust_outputs",)},
        {"fields": ("sigma_digest",)},
    ],
)
def test_a_trust_pair_it_cannot_bind_still_refuses(change):
    packet, kwargs = _trust_pair(**change)
    with (
        trust_pair_receipt.accepting(3),
        pytest.raises(PairEvidenceRefused, match="receipt_shape"),
    ):
        read(packet, kwargs)


def test_a_plain_pair_and_an_extra_field_read_exactly_as_before_inside_the_block():
    packet, kwargs = fixture()
    plain = per_case(packet)
    with trust_pair_receipt.accepting(3):
        assert read(plain, {**kwargs, "procedure": "per_case"}).timing_s == (
            None,
            None,
        )
        packet, kwargs = _trust_pair()
        change_receipt(packet["repeat"], lambda receipt: receipt.update(note="x"))
        with pytest.raises(PairEvidenceRefused, match="receipt_shape"):
            read(packet, kwargs)


def test_the_opt_in_is_this_threads_only():
    packet, kwargs = _trust_pair()
    seen = []

    def other():
        try:
            read(packet, kwargs)
            seen.append("read")
        except PairEvidenceRefused as exc:
            seen.append(str(exc))

    with trust_pair_receipt.accepting(3):
        thread = threading.Thread(target=other)
        thread.start()
        thread.join()
        read(packet, kwargs)
    assert len(seen) == 1 and "receipt_shape" in seen[0]


def _receipt(**fields):
    base = {
        "schema": "carbon.development.bundle-inference.v1",
        "recipe_digest": SIGMA,
        "state_digest": SIGMA,
        "inputs_digest": SIGMA,
        "predictions_digest": SIGMA,
    }
    return {"inference-receipt.json": json.dumps({**base, **fields}).encode()}


def test_the_graded_count_comes_only_from_a_well_formed_graded_trust_receipt():
    graded = trust_pair_receipt.graded_trust_outputs
    assert graded(_receipt(sigma_digest=SIGMA, trust_outputs=22)) == 22
    assert graded(_receipt()) is None
    assert graded(_receipt(trust_outputs=22)) is None
    assert graded(_receipt(sigma_digest="x", trust_outputs=22)) is None
    assert graded(_receipt(sigma_digest=SIGMA, trust_outputs=0)) is None
    assert graded(_receipt(sigma_digest=SIGMA, trust_outputs=True)) is None
    assert graded({"inference-receipt.json": b"not json"}) is None
    assert graded({}) is None and graded(None) is None


def test_no_count_changes_nothing_and_a_bad_count_refuses():
    packet, kwargs = _trust_pair()
    with (
        trust_pair_receipt.accepting(None),
        pytest.raises(PairEvidenceRefused, match="receipt_shape"),
    ):
        read(packet, kwargs)
    for bad in (0, -1, True, "3"):
        with (
            pytest.raises(ValueError, match="trust_pair_receipt_count"),
            trust_pair_receipt.accepting(bad),
        ):
            pass


def test_a_plain_grade_nested_in_a_trust_grade_reads_strictly_then_the_outer_opt_in_returns():
    """review-c 28 Nov: the crown's repeat of a plain king runs inside the candidate's block on the same thread;
    accepting(None) there must read strictly, and the candidate's opt-in must come back after it.
    """
    packet, kwargs = _trust_pair()
    with trust_pair_receipt.accepting(3):
        read(packet, kwargs)
        with (
            trust_pair_receipt.accepting(None),
            pytest.raises(PairEvidenceRefused, match="receipt_shape"),
        ):
            read(packet, kwargs)
        assert read(packet, kwargs).timing_s == (None, None)
    with pytest.raises(PairEvidenceRefused, match="receipt_shape"):
        read(packet, kwargs)
