"""CPU unit tests for `evtol-dclink-film-capacitor-ripple-thermal@1.1` (`dclink 1.1`, Slot 7 Physics-Density upgrade)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest

from carbon.jax_exam_v3 import auditor_v3, spec_for
from carbon.jax_exam_v3.contract_v3 import ContractV3Refused
from carbon.scoring.v3_plugins import dclink_1_1_v3

REPO_ROOT = Path(__file__).resolve().parents[2]
CID = "evtol-dclink-film-capacitor-ripple-thermal"
VER = "1.1"


def test_dclink_1_1_spec_and_starter_preflight_pass() -> None:
    sp = spec_for(CID, VER)
    assert sp.n_inputs == 18
    assert sp.n_outputs == 12
    assert sp.disc_indices == ()
    assert sp.max_nodes == 192
    assert sp.kit_tensors == {}
    rep = auditor_v3.preflight_kit(
        sp, str(REPO_ROOT / "kits/dclink-template-1.1/recipe_v3.json")
    )
    assert rep["ok"] is True, rep.get("errors")


def test_dclink_1_1_check_laws_accepts_monotone_model_and_refuses_violations() -> None:
    sp = spec_for(CID, VER)

    class _ValidModel:
        def predict_batched(self, x_arr: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            x = np.asarray(x_arr, dtype=np.float64)
            gap = x[:, 5]
            irms = x[:, 8]
            kpot = x[:, 12]
            td = x[:, 15]
            tau_f = 12.0 / (0.8 + kpot)
            tau_s = tau_f + 95.0 / (0.8 + kpot)
            dt_core = 4.0 + 0.14 * irms + 0.8 * td - 1.1 * kpot
            y = np.column_stack(
                [
                    120.0 / (0.5 + kpot),
                    4.0 + 5.5 * gap,
                    0.8 + 0.12 * td,
                    1.05 + 0.08 * gap,
                    tau_f,
                    tau_s,
                    np.maximum(dt_core, 0.5),
                    1.5 + 0.04 * irms,
                    8.0 + 0.11 * irms,
                    0.3 + 0.015 * irms,
                    3.0 + 0.09 * irms,
                    10.0 / (1.0 + 0.02 * irms + 0.08 * td) + 0.25 * kpot,
                ]
            )
            return y, np.zeros_like(y)

    metrics = dclink_1_1_v3.check_laws(
        sp, _ValidModel(), np.zeros((0, 18), dtype=np.float64)
    )
    assert metrics["min_tau_mode_gap_s"] > 0.0
    assert metrics["min_gap_esl_gain_nh"] > 0.0

    class _BadTauOrderModel(_ValidModel):
        def predict_batched(self, x_arr: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            y, s = super().predict_batched(x_arr)
            y[:, 5] = y[:, 4] * 0.9
            return y, s

    with pytest.raises(ContractV3Refused):
        dclink_1_1_v3.check_laws(
            sp, _BadTauOrderModel(), np.zeros((0, 18), dtype=np.float64)
        )

    class _BloatedGraphModel(_ValidModel):
        def __init__(self) -> None:
            self.graph_docs: dict[str, Any] = {
                "forward_graph.json": {
                    "graphs": {
                        "forward": {
                            "inputs": [{"value": 0, "shape": [256, 256]}],
                            "constants": [],
                            "nodes": [
                                {
                                    "op": "exp",
                                    "in": [0],
                                    "out": [{"value": 1, "shape": [256, 256]}],
                                }
                            ],
                        }
                    }
                }
            }

    with pytest.raises(ContractV3Refused):
        dclink_1_1_v3.check_laws(
            sp, _BloatedGraphModel(), np.zeros((0, 18), dtype=np.float64)
        )
