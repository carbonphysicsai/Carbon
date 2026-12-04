"""Walk bug 1 for every registered trust version: the timed receipt's trust keys bind by the version's own count (MULTI-EXAM).

Testnet walk 1, 28 Nov 2026 (live-ops 13571, fix cf1abeda): a self-trust candidate's timed receipt names
``sigma_digest`` and ``trust_outputs``; the retained-evidence check wanted exactly six keys, so every trust grade failed
after a finished build. Owner standing rule (Lead 13712): a walk bug's fix is proven for every exam, not the one it hit.

No family is named here. The versions are every graph spec the adapter serves (code tables and registry rows,
`physical_graph_adapter_v2.SPECS`) whose ``trust_outputs`` is above zero, each with its own count k. The check under test
reads only k and the receipt's keys, so each case runs the existing retained-evidence fixture
(`test_direct_v3_durable_tasks._measured_success`) with that k; it does not build the family's own graph.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_direct_v3_durable_tasks import _measured_success, _trust_timed

from carbon.development_session import physical_graph_adapter_v2 as adapter

TRUST = sorted(
    (key, spec.trust_outputs)
    for key, spec in adapter.SPECS.items()
    if spec.trust_outputs
)


def _id(case):
    (challenge, version), k = case
    return f"{challenge} {version} k={k}"


def test_some_registered_version_collects_trust():
    # else every case below would be vacuous
    assert TRUST


@pytest.mark.parametrize("case", TRUST, ids=_id)
def test_walk_bug_1_the_version_s_trust_timed_receipt_is_accepted(
    tmp_path, monkeypatch, case
):
    _, k = case
    provider, task_id = _measured_success(
        tmp_path,
        monkeypatch,
        rows=None,
        per_call=None,
        corrupt=lambda timed: _trust_timed(timed, k=k),
        graded_trust=k,
    )
    reopened = provider()  # restoring verifies the retained evidence
    try:
        assert reopened.public_result(reopened._views[task_id.value]) is not None
    finally:
        reopened.close()


@pytest.mark.parametrize("case", TRUST, ids=_id)
@pytest.mark.parametrize("timed_k", ["other count", "no graded trust"])
def test_walk_bug_1_a_receipt_off_the_version_s_count_still_refuses(
    tmp_path, monkeypatch, case, timed_k
):
    _, k = case
    provider, _ = _measured_success(
        tmp_path,
        monkeypatch,
        rows=None,
        per_call=None,
        corrupt=lambda timed: _trust_timed(
            timed, k=k + 1 if timed_k == "other count" else k
        ),
        graded_trust=k if timed_k == "other count" else None,
    )
    with pytest.raises(ValueError, match="retained direct timed query differs"):
        provider()
