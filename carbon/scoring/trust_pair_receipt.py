"""A self-trust candidate's repeat-pair receipts, read by the unchanged pair reader (walk 1, 28 Nov 2026; review-c).

A self-trust recipe's frozen repeat runs the trust program (`paired_inference._frozen_query` ->
`v2_trust_infer_query`), so each phase's receipt names ``sigma_digest`` and ``trust_outputs`` beside the five base
fields, and `_infer_state` itself requires them. The source-free pair reader (`inference_pair_evidence._phase`) checks
the receipt's key set exactly, so it refused every trust pair (``receipt_shape``). The reader is a shared producer file
(`physical_dual_pack._SHARED_FILES`): its bytes are in every physical dual pack's `producer_digest`, so it is not
edited. A trust grade opts in here instead, as `pair_read_bound` does for the byte ceiling.

The opt-in is per thread: `accepting(k)` names the trust count of THIS grade's graded receipt (`graded_trust_outputs`)
for the code running in this thread only. Inside it, a pair receipt is read by the reader's own check after its two
trust fields are taken off, and only when both are present, ``trust_outputs`` is exactly ``k`` and ``sigma_digest`` is
a sha256; anything else still refuses ``receipt_shape``. Outside it (every other grade, and every other thread at the
same moment), the reader behaves byte for byte as before. Nothing here grades, scores or reads a sigma.
"""

from __future__ import annotations

import contextlib
import json
import re
import threading

#: The two fields a trust receipt carries beyond the base ones (`trust_infer`).
TRUST_FIELDS = frozenset({"sigma_digest", "trust_outputs"})
_DIGEST = re.compile(r"sha256:[0-9a-f]{64}\Z")
_LOCAL = threading.local()
_INSTALL = threading.Lock()


def _well_formed(receipt, trust_k):
    return (
        type(receipt.get("trust_outputs")) is int
        and receipt["trust_outputs"] == trust_k
        and type(receipt.get("sigma_digest")) is str
        and _DIGEST.fullmatch(receipt["sigma_digest"]) is not None
    )


def _install():
    """Wrap the reader's `_shape` once per process; the wrapper defers to the original unless this thread opted in."""
    from carbon.scoring import inference_pair_evidence as reader

    with _INSTALL:
        if getattr(reader._shape, "trust_pair_receipt", False):
            return
        original = reader._shape
        bases = (
            frozenset(reader._RECEIPT),
            frozenset(reader._RECEIPT | {"measurement"}),
        )

        def _shape(value, fields, code):
            trust_k = getattr(_LOCAL, "trust_k", None)
            if (
                trust_k is not None
                and code == "receipt_shape"
                and type(value) is dict
                and frozenset(fields) in bases
                and TRUST_FIELDS & set(value)
            ):
                reader._require(_well_formed(value, trust_k), code)
                value = {k: v for k, v in value.items() if k not in TRUST_FIELDS}
            return original(value, fields, code)

        _shape.trust_pair_receipt = True
        reader._shape = _shape


def graded_trust_outputs(artifacts):
    """The trust count the graded receipt among ``artifacts`` names, or None (not a trust grade, or unreadable: the
    grade's own receipt checks refuse a malformed one)."""
    raw = artifacts.get("inference-receipt.json") if type(artifacts) is dict else None
    if type(raw) is not bytes:
        return None
    try:
        receipt = json.loads(raw)
    except (UnicodeError, ValueError):
        return None
    if type(receipt) is not dict or not TRUST_FIELDS <= set(receipt):
        return None
    trust_k = receipt["trust_outputs"]
    if type(trust_k) is not int or trust_k <= 0 or not _well_formed(receipt, trust_k):
        return None
    return trust_k


@contextlib.contextmanager
def accepting(trust_k):
    """Inside the block, this thread's pair reads accept receipts naming exactly ``trust_k`` trust outputs. None reads
    strictly inside the block even when an outer block opted in (a plain grade nested in a trust grade on the same
    thread, such as the crown's repeat of a plain king, review-c 28 Nov); the outer opt-in is restored after it.
    """
    if trust_k is not None and (type(trust_k) is not int or trust_k <= 0):
        raise ValueError("trust_pair_receipt_count")
    before = getattr(_LOCAL, "trust_k", None)
    if trust_k is None and before is None:
        yield  # nothing opted in on this thread: no change at all
        return
    if trust_k is not None:
        _install()
    _LOCAL.trust_k = trust_k
    try:
        yield
    finally:
        _LOCAL.trust_k = before
