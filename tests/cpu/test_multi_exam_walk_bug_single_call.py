"""Walk bug 2 for every registered trust version: a single-call speed stage has one trust row per timed call (MULTI-EXAM).

Testnet walk 1 submit 2, 28 Nov 2026 (live-ops 13694, fix door-code b242a4fe): the stage answers the sampled rows of a
larger graded query, and the host compared the trust rows with every graded row, so every self-trust grade failed
``single_call_stage_incomplete``. Owner standing rule (Lead 13712): a walk bug's fix is proven for every exam.

No family is named here. The versions are every graph spec the adapter serves (code tables and registry rows,
`physical_graph_adapter_v2.SPECS`) whose ``trust_outputs`` is above zero, each with its own count k. The length check
under test reads only k and row counts, so each case runs door-code's single-call stand-in
(`test_single_call_timing._trust_single_call_runner`, nothing executed by it) on the synthetic graph with that k; it does
not build the family's own graph.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("jax")

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_single_call_timing import (  # a fixture: built
    _trust_single_call_runner,
    built,  # noqa: F401
    posix,
)

from carbon.development_session import bundle_construction_worker as worker
from carbon.development_session import physical_graph_adapter_v2 as adapter
from carbon.development_session import single_call_timing as sct
from carbon.development_session.bundle_construction_worker import (
    INFER_PROGRAM,
    _digest,
)

TRUST = sorted(
    (key, spec.trust_outputs)
    for key, spec in adapter.SPECS.items()
    if spec.trust_outputs
)


def _id(case):
    (challenge, version), k = case
    return f"{challenge} {version} k={k}"


def _common(fixture, k):
    return {
        "owner": "o",
        "identity": "i",
        "inference_image": None,
        "recipe": fixture.recipe,
        "binding": fixture.binding,
        "state": fixture.state,
        "state_digest": _digest(fixture.state),
        "inputs": fixture.rows,
        "expected_output_shape": (sct.SAMPLE, *fixture.rows.shape[1:]),
        "allowlist_bytes": fixture.material["allowlist_bytes"],
        "expected_output_dtype": "float32",
        "input_name": "inputs/forcing",
        "program": sct.program(INFER_PROGRAM),
        "single_call": {"indices": list(range(2, 22)), "warmup": fixture.warmup},
        "trust_outputs": k,
    }


def test_some_registered_version_collects_trust():
    assert TRUST


@posix
@pytest.mark.parametrize("case", TRUST, ids=_id)
def test_walk_bug_2_the_version_s_single_call_stage_takes_one_trust_row_per_call(
    built, tmp_path, case  # noqa: F811
):
    _, k = case
    common = _common(built, k)
    # the regression needs a graded query larger than the sample
    assert len(built.rows) != sct.SAMPLE
    calls = []
    result = worker._infer_state(
        SimpleNamespace(root=tmp_path / "ok"),
        runner=_trust_single_call_runner(calls, k=k),
        **common,
    )
    assert calls[0]["trust_outputs"] == k
    assert result.receipt["trust_outputs"] == k
    assert len(result.receipt["single_call"]["call_s"]) == sct.SAMPLE
    # one trust row per graded row (not per timed call) still refuses
    with pytest.raises(ValueError, match="bundle inference output identity differs"):
        worker._infer_state(
            SimpleNamespace(root=tmp_path / "bank"),
            runner=_trust_single_call_runner([], sigma_rows=len(built.rows), k=k),
            **common,
        )
