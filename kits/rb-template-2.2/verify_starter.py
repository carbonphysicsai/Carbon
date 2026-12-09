"""Standalone verification script for kits/rb-template-2.2 starter submission & v6 budgets."""

from __future__ import annotations

import importlib.util
import json
import sys
import time
from pathlib import Path

import jax
import jax.numpy as jnp
import numpy as np

from carbon.level4 import staging, trust_head
from carbon.scoring import f08_22_pool
from carbon.scoring.gate_laws import rb_2_2

PARAM_BUDGET_BYTES = 32768
NON_FLOAT_CONST_BUDGET_BYTES = 256
GRAD_STEP_BUDGET_MS = 50.0
FORWARD_BUDGET_MS = 15.0


def _load_starter(starter_path: Path):
    spec = importlib.util.spec_from_file_location("rb22_hybrid_starter", starter_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {starter_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def param_bytes(params) -> int:
    return int(sum(int(arr.size) * int(arr.dtype.itemsize) for arr in jax.tree_util.tree_leaves(params)))


def non_float_const_bytes(fwd_doc: dict) -> int:
    total = 0
    for c in fwd_doc.get("constants", ()):
        dtype = str(c.get("dtype", ""))
        if not dtype.startswith("float"):
            shape = c.get("shape", ())
            count = 1
            for dim in shape:
                count *= int(dim)
            itemsize = 1 if ("bool" in dtype or "int8" in dtype) else 4
            if "64" in dtype:
                itemsize = 8
            elif "16" in dtype:
                itemsize = 2
            total += count * itemsize
    return total


def verify_kit(kit_dir: Path | None = None, *, check_timing: bool = True) -> dict[str, object]:
    root = kit_dir or Path(__file__).resolve().parent
    sub_dir = root / "submission"
    starter = _load_starter(root / "rb22_hybrid_starter.py")
    recipe = json.loads((root / "recipe.json").read_text(encoding="utf-8"))

    sub_digest, raw_manifest, staged_files = staging.read_directory(sub_dir)
    manifest = json.loads(raw_manifest.decode("utf-8"))
    assert recipe["source"]["submission_digest"] == sub_digest
    fwd_doc = json.loads(staged_files[manifest["documents"]["forward"]].decode("utf-8"))
    trust_head.check(fwd_doc, physics_width=24, trust_width=24)

    nfb = non_float_const_bytes(fwd_doc)
    assert nfb <= NON_FLOAT_CONST_BUDGET_BYTES, f"non-float const bytes {nfb} > {NON_FLOAT_CONST_BUDGET_BYTES}"

    params = starter.init(jax.random.PRNGKey(0))
    pb = param_bytes(params)
    assert pb <= PARAM_BUDGET_BYTES, f"param bytes {pb} > {PARAM_BUDGET_BYTES}"

    # Sample synthetic batch covering 2-rib and 3-rib designs
    rng = np.random.default_rng(7)
    x_np = np.zeros((8, 29), dtype=np.float32)
    for i in range(8):
        x_np[i, :12] = [
            200.0 + i * 5.0,
            60.0 + i * 4.0,
            3.5,
            12.0,
            3.5,
            0.0 if i % 2 == 0 else 4.0,
            1.2,
            float(i % 3),
            0.3,
            15.0,
            0.25 * ((-1) ** i),
            0.01,
        ]
        w = rng.dirichlet(np.ones(16))
        x_np[i, 12:28] = w / w.sum()
        x_np[i, 28] = float(2 + (i % 2))
    x = jnp.asarray(x_np)

    fwd_jit = jax.jit(starter.forward)
    y0 = fwd_jit(params, x)
    y0.block_until_ready()
    assert y0.shape == (8, 48)
    assert bool(jnp.all(jnp.isfinite(y0)))

    def loss_fn(p, bx):
        pred = starter.forward(p, bx)
        return jnp.mean(pred[:, :24] ** 2) + 0.01 * jnp.mean(pred[:, 24:] ** 2)

    vag = jax.jit(jax.value_and_grad(loss_fn))
    val, grads = vag(params, x)
    jax.tree_util.tree_map(lambda a: a.block_until_ready(), grads)
    assert bool(jnp.isfinite(val))
    grad_norms = [float(jnp.linalg.norm(g)) for g in jax.tree_util.tree_leaves(grads)]
    assert all(np.isfinite(n) for n in grad_norms)
    assert sum(grad_norms) > 0.0

    # +1% parameter perturbation yields non-zero finite gradient
    p_pert = jax.tree_util.tree_map(lambda a: a * 1.01 + 1e-4, params)
    _, grads_pert = vag(p_pert, x)
    assert sum(float(jnp.linalg.norm(g)) for g in jax.tree_util.tree_leaves(grads_pert)) > 0.0

    # G1..G5 on every row
    for row_idx in range(8):
        failures = f08_22_pool.failed_gates(np.asarray(y0[row_idx, :24], dtype=np.float64).tolist())
        assert not failures, f"Row {row_idx} failed gates {failures}"

    # L1 superposition & L3 load independence on A, B, C = lam*A + (1-lam)*B
    map_a = rng.dirichlet(np.ones(16)).astype(np.float32)
    map_b = rng.dirichlet(np.ones(16)).astype(np.float32)
    lam = np.float32(0.37)
    map_c = lam * map_a + (np.float32(1.0) - lam) * map_b
    triplet = np.repeat(x_np[:1], 3, axis=0)
    triplet[0, 12:28] = map_a
    triplet[1, 12:28] = map_b
    triplet[2, 12:28] = map_c
    y_trip = np.asarray(fwd_jit(params, jnp.asarray(triplet))[:, :24], dtype=np.float64)

    out_names = f08_22_pool.graded_outputs()
    name_to_idx = {n: idx for idx, n in enumerate(out_names)}
    for tip_col in rb_2_2.TIP_OUTPUTS:
        j = name_to_idx[tip_col]
        expected = float(lam) * y_trip[0, j] + (1.0 - float(lam)) * y_trip[1, j]
        assert abs(y_trip[2, j] - expected) <= 1e-5 * max(1.0, abs(expected)), f"L1 fail on {tip_col}"
    for mf_col in rb_2_2.MAP_FREE_OUTPUTS:
        j = name_to_idx[mf_col]
        assert np.allclose(y_trip[:, j], y_trip[0, j], rtol=1e-6, atol=1e-7), f"L3 fail on {mf_col}"

    t0 = time.perf_counter()
    for _ in range(10):
        out_t = fwd_jit(params, x)
        out_t.block_until_ready()
    fwd_ms = (time.perf_counter() - t0) * 100.0

    t1 = time.perf_counter()
    for _ in range(10):
        _, g_t = vag(params, x)
        jax.tree_util.tree_map(lambda a: a.block_until_ready(), g_t)
    grad_ms = (time.perf_counter() - t1) * 100.0

    if check_timing:
        assert fwd_ms <= FORWARD_BUDGET_MS, f"forward latency {fwd_ms:.2f}ms > {FORWARD_BUDGET_MS}ms"
        assert grad_ms <= GRAD_STEP_BUDGET_MS, f"grad latency {grad_ms:.2f}ms > {GRAD_STEP_BUDGET_MS}ms"

    return {
        "submission_digest": sub_digest,
        "param_bytes": pb,
        "non_float_const_bytes": nfb,
        "forward_ms": fwd_ms,
        "grad_ms": grad_ms,
        "l1_l3_g1_g5": "PASSED",
    }


if __name__ == "__main__":
    print(json.dumps(verify_kit(), indent=2, sort_keys=True))
