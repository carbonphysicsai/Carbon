"""Differentiability, parameter-budget, and latency gate for graph trainer v6.

Runs both on the host and inside the isolated C-03 construction worker container,
so it imports ONLY the Python standard library, NumPy, and JAX.
"""

from __future__ import annotations

import math
import time

import jax
import jax.numpy as jnp
import numpy as np

PARAM_BYTES_MAX: int = 32768
NON_FLOAT_CONST_BYTES_MAX: int = 256
MIN_PARAM_DISPLACEMENT_L2: float = 1e-6
MIN_CALIBRATION_ROWS: int = 24
MAX_TRAIN_FRACTION: float = 0.85
MAX_JIT_COMPILE_S: float = 15.0
MAX_VALUE_AND_GRAD_MS: float = 50.0
MAX_CPU_FORWARD_MS: float = 15.0

_MIN_GRAD_NORM: float = 1e-12


class GradGateRefused(ValueError):
    """Typed refusal raised by grad_gate_v6; `.code` matches REFUSED_SUFFIXES."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _raw_param_bytes(theta) -> int:
    return sum(
        int(np.asarray(leaf).nbytes) for leaf in jax.tree_util.tree_leaves(theta)
    )


def count_param_bytes(theta) -> int:
    """Return total trainable parameter bytes; refuse if > PARAM_BYTES_MAX."""
    total = _raw_param_bytes(theta)
    if total > PARAM_BYTES_MAX:
        raise GradGateRefused("v6_param_budget_exceeded")
    return total


def _walk_non_float_const_bytes(obj, seen: set[int]) -> int:
    """Recursively accumulate non-floating `consts` bytes across jaxpr & sub-jaxprs."""
    obj_id = id(obj)
    if obj_id in seen:
        return 0
    seen.add(obj_id)

    total = 0
    if hasattr(obj, "consts") and hasattr(obj, "jaxpr"):
        for const in obj.consts:
            arr = np.asarray(const)
            if not jnp.issubdtype(arr.dtype, jnp.floating):
                total += int(arr.nbytes)
        obj = obj.jaxpr
        sub_id = id(obj)
        if sub_id in seen:
            return total
        seen.add(sub_id)

    if hasattr(obj, "eqns"):
        for eqn in obj.eqns:
            for val in eqn.params.values():
                total += _walk_param_value(val, seen)
    return total


def _walk_param_value(val, seen: set[int]) -> int:
    if hasattr(val, "consts") and hasattr(val, "jaxpr"):
        return _walk_non_float_const_bytes(val, seen)
    if hasattr(val, "eqns"):
        return _walk_non_float_const_bytes(val, seen)
    if isinstance(val, (tuple, list)):
        return sum(_walk_param_value(item, seen) for item in val)
    if isinstance(val, dict):
        return sum(_walk_param_value(item, seen) for item in val.values())
    return 0


def _raw_non_float_const_bytes(forward_fn, sample_theta, sample_x) -> int:
    closed = jax.make_jaxpr(forward_fn)(sample_theta, sample_x)
    return _walk_non_float_const_bytes(closed, set())


def count_non_float_const_bytes(forward_fn, sample_theta, sample_x) -> int:
    """Trace `forward_fn(sample_theta, sample_x)` and count non-float const bytes."""
    total = _raw_non_float_const_bytes(forward_fn, sample_theta, sample_x)
    if total > NON_FLOAT_CONST_BYTES_MAX:
        raise GradGateRefused("v6_non_float_const_budget_exceeded")
    return total


def check_param_displacement(theta_init, theta_trained) -> float:
    """Compute float64 L2 parameter movement; refuse if non-finite or <= 1e-6."""
    init_leaves = jax.tree_util.tree_leaves(theta_init)
    trained_leaves = jax.tree_util.tree_leaves(theta_trained)
    if len(init_leaves) != len(trained_leaves):
        raise GradGateRefused("v6_zero_param_movement")
    sq_sum = 0.0
    for a, b in zip(init_leaves, trained_leaves):
        da = np.asarray(a, dtype=np.float64)
        db = np.asarray(b, dtype=np.float64)
        if da.shape != db.shape:
            raise GradGateRefused("v6_zero_param_movement")
        diff = db - da
        if not np.isfinite(diff).all():
            raise GradGateRefused("v6_zero_param_movement")
        sq_sum += float(np.sum(diff * diff))
    disp = math.sqrt(sq_sum)
    if not math.isfinite(disp) or disp <= MIN_PARAM_DISPLACEMENT_L2:
        raise GradGateRefused("v6_zero_param_movement")
    return disp


def _build_probes(
    x_arr: np.ndarray, cont_indices: tuple[int, ...], discrete_inputs: tuple[int, ...]
) -> list[np.ndarray]:
    n_rows = len(x_arr)
    x_dtype = x_arr.dtype
    row_indices: list[int] = []
    for idx in (0, n_rows // 4, n_rows // 2, (3 * n_rows) // 4, min(n_rows - 1, 4)):
        if 0 <= idx < n_rows and idx not in row_indices:
            row_indices.append(idx)

    probes = [x_arr[idx].astype(x_dtype, copy=True) for idx in row_indices]

    median_row = np.median(x_arr, axis=0).astype(x_dtype)
    for d in discrete_inputs:
        median_row[d] = x_arr[0, d]
    probes.append(median_row)

    upper_probe = x_arr[0].astype(x_dtype, copy=True)
    lower_probe = x_arr[0].astype(x_dtype, copy=True)
    for c in cont_indices:
        c_min = float(np.min(x_arr[:, c]))
        c_max = float(np.max(x_arr[:, c]))
        span = max(c_max - c_min, abs(c_max), 1.0)
        upper_probe[c] = x_dtype.type(c_max + 0.01 * span)
        low_val = c_min - 0.01 * span
        if c_min >= 0.0:
            low_val = max(0.0, low_val)
        lower_probe[c] = x_dtype.type(low_val)
    probes.append(upper_probe)
    probes.append(lower_probe)
    return probes


def _extract_row0(raw_out):
    if isinstance(raw_out, (list, tuple)):
        raw_out = raw_out[0]
    row0 = raw_out[0]
    if row0.ndim == 0:
        row0 = row0[None]
    return row0


def verify_differentiability_and_latency(
    forward_fn,
    theta,
    x_train,
    *,
    batch_size: int = 1,
    discrete_inputs: tuple[int, ...] = (),
    dtype=None,
    check_budgets: bool = True,
) -> dict:
    """Verify budgets, smooth differentiability on continuous inputs, and compile/run latency."""
    x_arr = np.asarray(x_train)
    if x_arr.ndim != 2 or len(x_arr) < 1:
        raise ValueError("x_train must be a non-empty 2D array")
    x_dtype = x_arr.dtype if dtype is None else np.dtype(dtype)
    x_arr = np.asarray(x_arr, dtype=x_dtype)

    n_inputs = x_arr.shape[1]
    discrete_set = set(discrete_inputs)
    cont_indices = tuple(i for i in range(n_inputs) if i not in discrete_set)
    if not cont_indices:
        raise GradGateRefused("v6_grad_zero")

    sample_x_np = np.zeros((batch_size, n_inputs), dtype=x_dtype)
    sample_x_np[0] = x_arr[0]
    sample_x = jnp.asarray(sample_x_np)

    if check_budgets:
        param_bytes = count_param_bytes(theta)
        const_bytes = count_non_float_const_bytes(forward_fn, theta, sample_x)
    else:
        param_bytes = _raw_param_bytes(theta)
        const_bytes = _raw_non_float_const_bytes(forward_fn, theta, sample_x)

    probes = _build_probes(x_arr, cont_indices, tuple(sorted(discrete_set)))
    cont_idx_arr = jnp.asarray(cont_indices, dtype=jnp.int32)

    probe_out = _extract_row0(forward_fn(theta, sample_x))
    n_out = int(probe_out.shape[-1])
    w_out = jnp.asarray(
        [
            1.0 + 0.13 * ((j % 17) / 16.0) + 0.03 * math.cos(j + 1.0)
            for j in range(n_out)
        ],
        dtype=probe_out.dtype,
    )

    def loss_probe(x_cont, x_full_template):
        x_row = x_full_template.at[cont_idx_arr].set(x_cont)
        if batch_size == 1:
            x_batch = x_row[None, :]
        else:
            x_batch = jnp.pad(x_row[None, :], [(0, batch_size - 1), (0, 0)])
        out = _extract_row0(forward_fn(theta, x_batch))
        return jnp.sum(out * w_out)

    vg_fn = jax.jit(jax.value_and_grad(loss_probe, argnums=0))

    first_full = jnp.asarray(probes[0])
    first_cont = jnp.asarray(probes[0][list(cont_indices)])
    t0 = time.perf_counter()
    jax.block_until_ready(vg_fn(first_cont, first_full))
    compile_s = time.perf_counter() - t0
    if compile_s > MAX_JIT_COMPILE_S:
        raise GradGateRefused("v6_jit_compile_timeout")

    vg_times_ms: list[float] = []
    min_grad_norm = math.inf
    for probe in probes:
        x_full = jnp.asarray(probe)
        x_cont = jnp.asarray(probe[list(cont_indices)])
        t_start = time.perf_counter()
        val, grad = jax.block_until_ready(vg_fn(x_cont, x_full))
        vg_times_ms.append((time.perf_counter() - t_start) * 1000.0)
        val_np = np.asarray(val)
        grad_np = np.asarray(grad, dtype=np.float64)
        if not (np.isfinite(val_np).all() and np.isfinite(grad_np).all()):
            raise GradGateRefused("v6_grad_nonfinite")
        gnorm = float(np.linalg.norm(grad_np))
        if not math.isfinite(gnorm) or gnorm <= _MIN_GRAD_NORM:
            raise GradGateRefused("v6_grad_zero")
        min_grad_norm = min(min_grad_norm, gnorm)

    vg_median_ms = float(np.median(vg_times_ms))
    if vg_median_ms > MAX_VALUE_AND_GRAD_MS:
        raise GradGateRefused("v6_grad_latency_exceeded")

    fwd_jit = jax.jit(lambda xr: forward_fn(theta, xr))
    jax.block_until_ready(fwd_jit(sample_x))
    fwd_times_ms: list[float] = []
    for _ in range(20):
        t_start = time.perf_counter()
        jax.block_until_ready(fwd_jit(sample_x))
        fwd_times_ms.append((time.perf_counter() - t_start) * 1000.0)
    fwd_median_ms = float(np.median(fwd_times_ms))
    if fwd_median_ms > MAX_CPU_FORWARD_MS:
        raise GradGateRefused("v6_forward_latency_exceeded")

    return {
        "param_bytes": int(param_bytes),
        "non_float_const_bytes": int(const_bytes),
        "compile_s": float(compile_s),
        "vg_median_ms": vg_median_ms,
        "fwd_median_ms": fwd_median_ms,
        "min_grad_norm": float(min_grad_norm),
        "probes_checked": len(probes),
    }
