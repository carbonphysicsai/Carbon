"""Exhaustive AST & build_refusal_v2 conformance tests for refusal_catalog_v3 and REFUSAL_CODES_V3.md."""

from __future__ import annotations

import ast
import base64
import io
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from carbon.development_session import (
    build_refusal_v2,
    research_tasks,
    v3_build_lane,
)
from carbon.development_session import (
    refusal_catalog_v3 as rc,
)
from carbon.jax_exam_v3 import seam_adapter_v3
from carbon.jax_exam_v3.contract_v3 import ContractV3Refused

ROOT = Path(__file__).resolve().parents[2]


def test_all_build_refusal_v2_v3_codes_documented_and_closed():
    for code in build_refusal_v2._V3_REFUSED_CODES:
        assert code in rc.CATALOG, f"Missing {code} from refusal_catalog_v3.CATALOG"
        assert build_refusal_v2.outcome(code) == build_refusal_v2.REFUSED
        assert research_tasks.closed_refusal_detail(code) == code


def test_all_ast_contract_v3_and_intake_refusals_documented():
    found: set[str] = set()
    for py in (ROOT / "carbon").rglob("*.py"):
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                fn = (
                    node.func.id
                    if isinstance(node.func, ast.Name)
                    else (
                        node.func.attr if isinstance(node.func, ast.Attribute) else ""
                    )
                )
                if fn in ("ContractV3Refused", "DirectIntakeRefusal") and node.args:
                    a0 = node.args[0]
                    if isinstance(a0, ast.Constant) and isinstance(a0.value, str):
                        found.add(a0.value)
    missing = sorted(found - set(rc.CATALOG))
    assert not missing, f"Undocumented refusal codes in carbon/: {missing}"
    # Every candidate ContractV3Refused must pass closed_refusal_detail
    for code in found:
        entry = rc.CATALOG[code]
        if (
            code.startswith(("v3_", "law_"))
            and entry.fault == "MINER_FIX_REQUIRED"
            and code not in ("v3_exam_retired", "v3_train_npz_missing")
        ):
            assert (
                research_tasks.closed_refusal_detail(code) == code
            ), f"{code} missing from build_refusal_v2.CODES"


def test_refusal_codes_markdown_in_sync_and_cli_explain():
    md_path = ROOT / "REFUSAL_CODES_V3.md"
    assert md_path.is_file()
    assert md_path.read_text(encoding="utf-8") == rc.render_markdown_guide()
    proc = subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "carbon.jax_exam_v3.cli",
            "explain-refusal",
            "v3_c1_taylor_failed",
            "--json",
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert '"code": "v3_c1_taylor_failed"' in proc.stdout
    assert '"how_to_fix":' in proc.stdout


def test_off_reference_cpu_local_timing_becomes_failed_infra_and_gpu_carries_detail(
    tmp_path, monkeypatch
):
    def _pack_refused(code: str, detail: str, build_device: str) -> bytes:
        meta = {
            "status": "REFUSED",
            "code": code,
            "detail": detail,
            "build_device": build_device,
        }
        buf = io.BytesIO()
        np.savez(
            buf,
            meta_json=np.frombuffer(json.dumps(meta).encode("utf-8"), dtype=np.uint8),
        )
        return b"\n" + v3_build_lane._MARKER + base64.b64encode(buf.getvalue()) + b"\n"

    # 1. Off-reference CPU:local timing failure must raise RuntimeError (FAILED_INFRA / requeue), never candidate refusal
    with pytest.raises(
        RuntimeError, match="off_reference_timing_on_cpu_local:v3_grad_latency_exceeded"
    ):
        v3_build_lane._decode_worker_output(
            _pack_refused("v3_grad_latency_exceeded", "54.20>50.0", "CPU:local")
        )

    # 2. Non-timing candidate error on CPU:local remains ContractV3Refused
    with pytest.raises(ContractV3Refused) as ei_law:
        v3_build_lane._decode_worker_output(
            _pack_refused("v3_grad_zero", "coords=[0]", "CPU:local")
        )
    assert ei_law.value.code == "v3_grad_zero"
    assert getattr(ei_law.value, "build_device", "") == "CPU:local"

    # 3. Reference timing refusal from GPU worker slot carries detail and build_device
    with pytest.raises(ContractV3Refused) as ei_gpu:
        v3_build_lane._decode_worker_output(
            _pack_refused("v3_grad_latency_exceeded", "61.50>50.0", "GPU:a6000-1-s0")
        )
    assert ei_gpu.value.code == "v3_grad_latency_exceeded"
    assert ei_gpu.value.detail == "61.50>50.0"
    assert getattr(ei_gpu.value, "build_device", "") == "GPU:a6000-1-s0"

    # 4. Shared/exclusive device lock works cleanly without deadlock
    lp = str(tmp_path / "gpu_audit.lock")
    monkeypatch.setenv("CARBON_V3_AUDIT_LOCK_FILE", lp)
    with seam_adapter_v3._exclusive_audit_lock(False):
        pass
    with seam_adapter_v3._exclusive_audit_lock(True):
        pass
