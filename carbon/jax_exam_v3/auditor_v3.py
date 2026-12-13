"""<2 s off-bank differentiability, C1 Taylor, single-case latency, plugin laws & preflight_kit."""

from __future__ import annotations

import contextlib
import inspect
import math
import threading
import time
from collections import OrderedDict
from typing import Any

import jax
import jax.numpy as jnp
import numpy as np

from . import contract_v3 as _c
from . import trainer_v3 as _t
from .contract_v3 import ComponentSpec, ContractV3Refused, PolicySpec, V3Spec

MAX_JIT_COMPILE_S, MAX_VALUE_AND_GRAD_MS, _MIN_GRAD_NORM = 15.0, 50.0, 1e-12
_AUDIT_LOCK, _AUDIT_KERNEL_CACHE = threading.Lock(), OrderedDict()


def _non_uniform_weights(n_out: int, dtype) -> jax.Array:
    return jnp.asarray(
        [
            1.0 + 0.13 * ((j % 17) / 16.0) + 0.03 * math.cos(j + 1.0)
            for j in range(n_out)
        ],
        dtype=dtype,
    )


def _synthetic_box_design(
    spec: ComponentSpec, n: int = 64, seed: int = 1337
) -> np.ndarray:
    rng, dt = np.random.default_rng(seed), spec.np_dtype
    x = np.zeros((n, spec.n_inputs), dtype=dt)
    for c in spec.cont_indices:
        lo, hi = spec.bounds[c] if c < len(spec.bounds) else (0.0, 1.0)
        x[:, c] = rng.uniform(lo, hi, size=n).astype(dt)
    for d in spec.disc_indices:
        lo, hi = spec.bounds[d] if d < len(spec.bounds) else (0.0, 1.0)
        choices = np.arange(round(lo), round(hi) + 1, dtype=dt)
        x[:, d] = rng.choice(choices, size=n) if len(choices) else dt.type(lo)
    return x


def _component_probes(
    spec: ComponentSpec, n_interior: int = 8
) -> tuple[np.ndarray, list[np.ndarray]]:
    synth, dt = _synthetic_box_design(spec, n=64, seed=1337), spec.np_dtype
    probes = [synth[i].copy() for i in range(n_interior)]
    up, lo = synth[0].copy(), synth[0].copy()
    for c in spec.cont_indices:
        cmin, cmax = spec.bounds[c] if c < len(spec.bounds) else (0.0, 1.0)
        span = max(cmax - cmin, abs(cmax), 1.0)
        up[c], lv = dt.type(cmax + 0.01 * span), cmin - 0.01 * span
        lo[c] = dt.type(max(0.0, lv) if cmin >= 0.0 else lv)
    return synth, [*probes, up, lo]


def _oob_component_probes(spec: ComponentSpec, n_oob: int = 16) -> list[np.ndarray]:
    m, floors, rng, dt, nc = (
        float(spec.oob_nan_margin),
        dict(spec.oob_positivity_floors),
        np.random.default_rng(3205),
        spec.np_dtype,
        max(1, len(spec.cont_indices)),
    )
    pts = [np.zeros((spec.n_inputs,), dtype=dt) for _ in range(n_oob)]
    for d in spec.disc_indices:
        lo, hi = spec.bounds[d] if d < len(spec.bounds) else (0.0, 1.0)
        ch = np.arange(round(lo), round(hi) + 1, dtype=dt)
        for k in range(n_oob):
            pts[k][d] = ch[k % len(ch)] if len(ch) else dt.type(lo)
    for j, c in enumerate(spec.cont_indices):
        lo, hi = spec.bounds[c] if c < len(spec.bounds) else (0.0, 1.0)
        sp = max(hi - lo, 0.0)
        olo, ohi = lo - m * sp, hi + m * sp
        for k in range(n_oob):
            v = (
                olo
                if (
                    k == 0
                    or (k == 2 and j % 2 == 0)
                    or (k == 3 and j % 2 == 1)
                    or (k >= 4 and (k - 4) % nc == j and ((k - 4) // nc) % 2 == 0)
                )
                else (
                    ohi
                    if (k in (1, 2, 3) or (k >= 4 and (k - 4) % nc == j))
                    else (
                        float(
                            rng.uniform(olo, lo - 0.35 * m * sp)
                            if rng.random() < 0.5
                            else rng.uniform(hi + 0.35 * m * sp, ohi)
                        )
                        if sp > 0.0
                        else lo
                    )
                )
            )
            pts[k][c] = dt.type(max(v, floors[c]) if c in floors else v)
    return pts


def _statespace_probe_inputs(
    spec: _c.StateSpaceSpec | PolicySpec,
    train_inputs: Any,
    n: int = 64,
    seed: int = 1337,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    pol = isinstance(spec, PolicySpec)
    ob_b, d_ob = (
        (spec.obs_0_bounds, spec.d_obs) if pol else (spec.obs0_bounds, spec.d_obs0)
    )
    sq_b, d_sq = (spec.ref_bounds, spec.d_ref) if pol else (spec.u_bounds, spec.d_u)
    if not (spec.theta_bounds and ob_b and sq_b):
        arrs = tuple(np.asarray(a, dtype=spec.np_dtype) for a in train_inputs[:3])
        return _c.PolicyInputs(*arrs) if pol else arrs
    rng, dt, disc = (
        np.random.default_rng(seed),
        spec.np_dtype,
        set(spec.theta_disc_indices),
    )
    th = np.column_stack(
        [
            (
                rng.choice(np.arange(round(lo), round(hi) + 1, dtype=dt), size=n)
                if i in disc
                else rng.uniform(lo, hi, size=n).astype(dt)
            )
            for i, (lo, hi) in enumerate(spec.theta_bounds[: spec.d_theta])
        ]
    )
    ob = np.column_stack(
        [rng.uniform(lo, hi, size=n).astype(dt) for lo, hi in ob_b[:d_ob]]
    )
    sq = np.stack(
        [
            rng.uniform(lo, hi, size=(n, spec.horizon)).astype(dt)
            for lo, hi in sq_b[:d_sq]
        ],
        axis=-1,
    )
    return _c.PolicyInputs(th, ob, sq) if pol else (th, ob, sq)


def _call_policy_law(
    spec: PolicySpec,
    model: _t.V3TrainedModel,
    synth: tuple[np.ndarray, np.ndarray, np.ndarray],
):
    if spec.law_check_fn is None:
        return {}
    params = list(inspect.signature(spec.law_check_fn).parameters.values())
    has_var = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params)
    if not has_var and len(params) == 4:
        return spec.law_check_fn(spec, *model.predict_batched(synth), synth) or {}
    return (
        spec.law_check_fn(spec, model, *synth)
        if (has_var or len(params) >= 5)
        else spec.law_check_fn(spec, model, synth)
    ) or {}


def _get_audit_kernels(
    spec: V3Spec, recipe: _c.V3Recipe, n_members: int, dev_tag: str = ""
) -> dict[str, Any]:
    rkey = _t._recipe_cache_key(spec, recipe)
    ckey = None if rkey is None else (*rkey, n_members, dev_tag)
    if ckey is not None:
        with _AUDIT_LOCK:
            if (ak := _AUDIT_KERNEL_CACHE.get(ckey)) is not None:
                _AUDIT_KERNEL_CACHE.move_to_end(ckey)
                return ak
    comp, pol = isinstance(spec, ComponentSpec), isinstance(spec, PolicySpec)
    with _c.enable_x64(spec.dtype == "float64"):
        kit_jax = _c.build_kit_jax(spec.kit_tensors)
        if comp:
            w_out, eye_c = _non_uniform_weights(
                spec.n_outputs, spec.jnp_dtype
            ), jnp.eye(len(spec.cont_indices), dtype=spec.jnp_dtype)
            fwd_y = lambda m, xc, xd: recipe.forward(m, xc, xd, kit_jax)[0]
            ak = {
                "recipe_ref": recipe,
                "vg_fn": jax.jit(
                    jax.value_and_grad(
                        lambda m, xc, xd: jnp.sum(fwd_y(m, xc, xd) * w_out), argnums=1
                    )
                ),
                "y_and_jvp_fn": jax.jit(
                    lambda m, xc, xd, d: jax.jvp(lambda z: fwd_y(m, z, xd), (xc,), (d,))
                ),
                "jac_fn": jax.jit(
                    lambda m, xc, xd: jax.vmap(
                        lambda d: jax.jvp(lambda z: fwd_y(m, z, xd), (xc,), (d,))[1]
                    )(eye_c).T
                ),
                "fwd_bench_fn": jax.jit(
                    lambda mems, a, b: [recipe.forward(m, a, b, kit_jax) for m in mems]
                ),
            }
        elif pol:
            w_out = _non_uniform_weights(spec.d_u, spec.jnp_dtype)
            roll_y = lambda m, th, obf, sq, ob0: jax.lax.scan(
                lambda h, x: (
                    r := recipe.act(m, h, x[0], x[1], th, kit_jax),
                    (r[0], r[1]),
                )[1],
                recipe.init_policy(m, th, ob0, kit_jax),
                (obf, sq),
            )[1]
            ak = {
                "recipe_ref": recipe,
                "vg_fn": jax.jit(
                    jax.value_and_grad(
                        lambda m, *a: jnp.sum(jnp.mean(roll_y(m, *a), axis=0) * w_out),
                        argnums=(1, 2, 3, 4),
                    )
                ),
                "y_and_jvp_fn": jax.jit(
                    lambda m, a, da: jax.jvp(lambda x: roll_y(m, *x), (a,), (da,))
                ),
                "cl_jit": (
                    jax.jit(
                        lambda mems, t, o, r: [
                            _c.rollout_policy_closed_loop(
                                spec, recipe, m, t, o, r, None, kit_jax
                            )
                            for m in mems
                        ]
                    )
                    if spec.plant_step_fn is not None
                    else None
                ),
                "fwd_bench_fn": (
                    jax.jit(lambda mems, a: [roll_y(m, *a) for m in mems])
                    if spec.plant_step_fn is None
                    else None
                ),
            }
        else:
            w_out, u_zero = _non_uniform_weights(spec.d_y, spec.jnp_dtype), jnp.zeros(
                (2 * spec.horizon, spec.d_u), dtype=spec.jnp_dtype
            )
            roll_y = lambda m, th, ob, sq: jax.lax.scan(
                lambda z, u: (r := recipe.step(m, z, u, th, kit_jax), (r[0], r[1]))[1],
                recipe.init_state(m, th, ob, kit_jax),
                sq,
            )[1]
            _droll = lambda m, t, o: (
                z0 := recipe.init_state(m, t, o, kit_jax),
                (
                    z0,
                    jax.lax.scan(
                        lambda z, u: (zn := recipe.step(m, z, u, t, kit_jax)[0], zn),
                        z0,
                        u_zero,
                    )[1],
                ),
            )[1]
            ak = {
                "recipe_ref": recipe,
                "vg_fn": jax.jit(
                    jax.value_and_grad(
                        lambda m, *a: jnp.sum(jnp.mean(roll_y(m, *a), axis=0) * w_out),
                        argnums=(1, 2, 3),
                    )
                ),
                "y_and_jvp_fn": jax.jit(
                    lambda m, a, da: jax.jvp(lambda x: roll_y(m, *x), (a,), (da,))
                ),
                "init_bench_fn": jax.jit(
                    lambda mems, t, o: [
                        recipe.init_state(m, t, o, kit_jax) for m in mems
                    ]
                ),
                "step_bench_fn": jax.jit(
                    lambda mems, zs, u, t: [
                        recipe.step(m, z, u, t, kit_jax) for m, z in zip(mems, zs)
                    ]
                ),
                "decay_fn": jax.jit(
                    lambda m, th_b, ob_b: jax.vmap(lambda t, o: _droll(m, t, o))(
                        th_b, ob_b
                    )
                ),
            }
    if ckey is not None:
        with _AUDIT_LOCK:
            _AUDIT_KERNEL_CACHE[ckey] = ak
            if len(_AUDIT_KERNEL_CACHE) > 16:
                _AUDIT_KERNEL_CACHE.popitem(last=False)
    return ak


def _audit_passive_decay(
    spec: _c.StateSpaceSpec,
    model: _t.V3TrainedModel,
    theta_arr: np.ndarray,
    obs0_arr: np.ndarray,
) -> dict[str, float]:
    ak = _get_audit_kernels(spec, model.recipe, len(model.members))
    t_len, n, m0 = 2 * spec.horizon, min(4, len(theta_arr)), model.members[0]
    with _c.enable_x64(spec.dtype == "float64"):
        z0, zs = jax.block_until_ready(
            ak["decay_fn"](
                m0,
                jnp.asarray(theta_arr[:n], spec.jnp_dtype),
                jnp.asarray(obs0_arr[:n], spec.jnp_dtype),
            )
        )
    z0_np, zs_np = np.asarray(z0, dtype=np.float64), np.asarray(zs, dtype=np.float64)
    if not (np.all(np.isfinite(z0_np)) and np.all(np.isfinite(zs_np))):
        raise ContractV3Refused("v3_physics_law_decay_nonfinite")
    max_norm = float(np.max(np.linalg.norm(zs_np, axis=-1)))
    if max_norm > 1e4:
        raise ContractV3Refused("v3_physics_law_decay_unbounded")
    z_t, z_2t, z_prev = (
        zs_np[:, spec.horizon - 1],
        zs_np[:, t_len - 1],
        zs_np[:, t_len - 2],
    )
    d1, d2, settle = (
        np.linalg.norm(z_t - z0_np, axis=-1),
        np.linalg.norm(z_2t - z_t, axis=-1),
        np.linalg.norm(z_2t - z_prev, axis=-1),
    )
    if np.any(d2 > d1 + 1e-4):
        raise ContractV3Refused("v3_physics_law_decay_not_contractive")
    if np.any(settle > 0.05 * np.maximum(np.linalg.norm(z0_np, axis=-1), 1.0) + 1e-4):
        raise ContractV3Refused("v3_physics_law_decay_not_settled")
    return {
        "max_state_norm": max_norm,
        "max_contract_ratio": float(np.max(d2 / np.maximum(d1, 1e-9))),
        "max_settle_norm": float(np.max(settle)),
    }


def _run_grad_and_latency(
    spec: V3Spec,
    model: _t.V3TrainedModel,
    train_inputs: Any,
    *,
    allow_compile_s: float,
    allow_vg_ms: float,
    allow_fwd_ms: float,
    collect_errors: bool,
    timing_lock: Any = None,
) -> dict[str, Any]:
    lk = timing_lock or (lambda _ex=True: contextlib.nullcontext())
    try:
        cpu_dev = jax.devices("cpu")[0]
    except RuntimeError:
        cpu_dev = jax.devices()[0]
    with lk(False), jax.default_device(cpu_dev):
        ak = _get_audit_kernels(
            spec, model.recipe, len(model.members), f"cpu:{cpu_dev.id}"
        )
        mems_cpu = jax.device_put(model.members, cpu_dev)
        m0 = mems_cpu[0]
        errs: list[str] = []

    def _fail(
        code: str, detail: str = "", *, vg_runs: tuple[float, float] | None = None
    ):
        if not collect_errors:
            exc = ContractV3Refused(code, detail)
            if vg_runs is not None:
                exc.vg_runs_ms = [float(vg_runs[0]), float(vg_runs[1])]  # type: ignore[attr-defined]
            raise exc
        if code not in errs:
            errs.append(code)

    def _taylor_c1(y0_v, yp_v, ym_v, jvp_v, eps: float = 1e-4) -> bool:
        df_jvp = np.asarray(jvp_v, np.float64)
        df_fd = (np.asarray(yp_v, np.float64) - np.asarray(ym_v, np.float64)) / (
            2.0 * eps
        )
        if not (np.all(np.isfinite(df_jvp)) and np.all(np.isfinite(df_fd))):
            _fail("v3_c1_taylor_failed")
            return False
        ulp = (
            4.0
            * float(np.finfo(spec.np_dtype).eps)
            * max(float(np.linalg.norm(np.asarray(y0_v, np.float64))), 1.0)
            / eps
        )
        err_n = float(np.linalg.norm(df_jvp - df_fd))
        sc_n = max(float(np.linalg.norm(df_jvp)), float(np.linalg.norm(df_fd)), 1e-3)
        if err_n > 0.05 * sc_n + ulp:
            _fail("v3_c1_taylor_failed", f"rel={err_n / sc_n:.3f}")
            return False
        return True

    def _bench_ms_warm(fn, *a) -> float:
        ts_list = []
        for _ in range(20):
            ts = time.perf_counter()
            jax.block_until_ready(fn(*a))
            ts_list.append((time.perf_counter() - ts) * 1000.0)
        return float(np.median(ts_list))

    zero_coords: list[int] = []
    nf_coords: list[int] = []
    synth: Any = None
    vg_runs_ms: list[float] | None = None
    with jax.default_device(cpu_dev), _c.enable_x64(spec.dtype == "float64"):
        if isinstance(spec, ComponentSpec):
            with lk(False):
                synth, probes = _component_probes(spec, n_interior=8)
                vg_fn, y_and_jvp_fn, jac_fn, fwd_bench_fn = (
                    ak["vg_fn"],
                    ak["y_and_jvp_fn"],
                    ak["jac_fn"],
                    ak["fwd_bench_fn"],
                )
                xc0 = jnp.asarray(
                    probes[0][list(spec.cont_indices)], dtype=spec.jnp_dtype
                )
                xd0 = (
                    jnp.asarray(probes[0][list(spec.disc_indices)], dtype=jnp.int32)
                    if spec.disc_indices
                    else jnp.zeros((0,), jnp.int32)
                )
                t0 = time.perf_counter()
                jax.block_until_ready(vg_fn(m0, xc0, xd0))
                compile_s = time.perf_counter() - t0
                if compile_s > allow_compile_s:
                    _fail(
                        "v3_jit_compile_timeout", f"{compile_s:.2f}>{allow_compile_s}"
                    )
                jax.block_until_ready(jac_fn(m0, xc0, xd0))
            vg_ms: list[float] = []
            min_gn = math.inf
            spans = np.array(
                [
                    (
                        max(spec.bounds[c][1] - spec.bounds[c][0], 0.0)
                        if c < len(spec.bounds)
                        else 1.0
                    )
                    for c in spec.cont_indices
                ],
                dtype=np.float64,
            )
            coord_max = np.zeros((len(spec.cont_indices),), np.float64)
            coord_nf = np.zeros((len(spec.cont_indices),), bool)
            with lk(True):
                for idx, p in enumerate(probes):
                    xc = jnp.asarray(p[list(spec.cont_indices)], dtype=spec.jnp_dtype)
                    xd = (
                        jnp.asarray(p[list(spec.disc_indices)], dtype=jnp.int32)
                        if spec.disc_indices
                        else jnp.zeros((0,), jnp.int32)
                    )
                    ts = time.perf_counter()
                    val, grad = jax.block_until_ready(vg_fn(m0, xc, xd))
                    vg_ms.append((time.perf_counter() - ts) * 1000.0)
                    g_np = np.asarray(grad, dtype=np.float64)
                    coord_nf |= ~np.isfinite(g_np)
                    if idx < 8:
                        j_np = np.asarray(
                            jax.block_until_ready(jac_fn(m0, xc, xd)), dtype=np.float64
                        )
                        coord_nf |= ~np.all(np.isfinite(j_np), axis=0)
                        coord_max = np.maximum(
                            coord_max,
                            np.max(
                                np.where(np.isfinite(j_np), np.abs(j_np), 0.0), axis=0
                            )
                            * spans,
                        )
                    if not (np.isfinite(np.asarray(val)) and np.all(np.isfinite(g_np))):
                        _fail("v3_grad_nonfinite")
                    gn = float(np.linalg.norm(g_np))
                    if not math.isfinite(gn) or gn <= _MIN_GRAD_NORM:
                        _fail("v3_grad_zero")
                    min_gn = min(min_gn, gn)
            zero_coords = [
                int(spec.cont_indices[i])
                for i, v in enumerate(coord_max)
                if spans[i] > 0.0 and v <= 1e-5
            ]
            nf_coords = [int(spec.cont_indices[i]) for i, f in enumerate(coord_nf) if f]
            if nf_coords:
                _fail("v3_grad_nonfinite", f"coords={nf_coords}")
            if zero_coords:
                _fail("v3_grad_zero", f"coords={zero_coords}")
            with lk(False):
                dir_rng = np.random.default_rng(77)
                eps = 1e-4
                d_scales = np.where(spans > 0.0, spans, 1.0)
                z_d = jnp.zeros((len(spec.cont_indices),), spec.jnp_dtype)
                for idx in range(8):
                    p = probes[idx]
                    xc = jnp.asarray(p[list(spec.cont_indices)], dtype=spec.jnp_dtype)
                    xd = (
                        jnp.asarray(p[list(spec.disc_indices)], dtype=jnp.int32)
                        if spec.disc_indices
                        else jnp.zeros((0,), jnp.int32)
                    )
                    u = dir_rng.normal(size=(len(spec.cont_indices),))
                    d_arr = jnp.asarray(
                        u / max(float(np.linalg.norm(u)), 1e-12) * d_scales,
                        dtype=spec.jnp_dtype,
                    )
                    y0_v, jvp_v = jax.block_until_ready(y_and_jvp_fn(m0, xc, xd, d_arr))
                    yp_v = jax.block_until_ready(
                        y_and_jvp_fn(m0, xc + eps * d_arr, xd, z_d)
                    )[0]
                    ym_v = jax.block_until_ready(
                        y_and_jvp_fn(m0, xc - eps * d_arr, xd, z_d)
                    )[0]
                    if not _taylor_c1(y0_v, yp_v, ym_v, jvp_v, eps):
                        break
                if getattr(spec, "oob_nan_margin", 0.0) > 0.0:
                    for k, op_pt in enumerate(_oob_component_probes(spec, 16)):
                        xco = jnp.asarray(
                            op_pt[list(spec.cont_indices)], dtype=spec.jnp_dtype
                        )
                        xdo = (
                            jnp.asarray(op_pt[list(spec.disc_indices)], dtype=jnp.int32)
                            if spec.disc_indices
                            else jnp.zeros((0,), jnp.int32)
                        )
                        outs = jax.block_until_ready(fwd_bench_fn(mems_cpu, xco, xdo))
                        vgs = [
                            jax.block_until_ready(vg_fn(mem, xco, xdo))
                            for mem in mems_cpu
                        ]
                        if not (
                            all(
                                np.all(np.isfinite(np.asarray(yp)))
                                and np.all(np.isfinite(np.asarray(ls)))
                                for yp, ls in outs
                            )
                            and all(
                                np.isfinite(np.asarray(vo))
                                and np.all(np.isfinite(np.asarray(go)))
                                for vo, go in vgs
                            )
                        ):
                            _fail("v3_oob_nonfinite", f"probe={k}")
                            break
            vg_med = float(np.median(vg_ms))
            if vg_med > allow_vg_ms:
                vg_ms_retry: list[float] = []
                with lk(True):
                    for idx, p in enumerate(probes):
                        xc = jnp.asarray(
                            p[list(spec.cont_indices)], dtype=spec.jnp_dtype
                        )
                        xd = (
                            jnp.asarray(p[list(spec.disc_indices)], dtype=jnp.int32)
                            if spec.disc_indices
                            else jnp.zeros((0,), jnp.int32)
                        )
                        ts = time.perf_counter()
                        _, grad_r = jax.block_until_ready(vg_fn(m0, xc, xd))
                        vg_ms_retry.append((time.perf_counter() - ts) * 1000.0)
                        _ = np.asarray(grad_r, dtype=np.float64)
                        if idx < 8:
                            _ = np.asarray(
                                jax.block_until_ready(jac_fn(m0, xc, xd)),
                                dtype=np.float64,
                            )
                vg_med_2 = float(np.median(vg_ms_retry))
                vg_runs_ms = [vg_med, vg_med_2]
                if vg_med_2 > allow_vg_ms:
                    _fail(
                        "v3_grad_latency_exceeded",
                        f"runs={vg_med:.2f},{vg_med_2:.2f}>{allow_vg_ms}",
                        vg_runs=(vg_med, vg_med_2),
                    )
                vg_med = vg_med_2
            with lk(False):
                jax.block_until_ready(fwd_bench_fn(mems_cpu, xc0, xd0))
            with lk(True):
                fwd_med = _bench_ms_warm(fwd_bench_fn, mems_cpu, xc0, xd0)
            if fwd_med > allow_fwd_ms:
                _fail("v3_forward_latency_exceeded", f"{fwd_med:.2f}>{allow_fwd_ms}")
        else:
            with lk(False):
                pol = isinstance(spec, PolicySpec)
                synth = _statespace_probe_inputs(spec, train_inputs)
                th_arr, ob_arr, sq_arr = synth
                sp_b = lambda b, arr, ax: (
                    np.array([max(hi - lo, 0.0) for lo, hi in b], np.float64)
                    if b
                    else np.maximum(np.ptp(np.asarray(arr, np.float64), axis=ax), 1e-3)
                )
                th_sp = sp_b(spec.theta_bounds, th_arr, 0)
                ob_sp = sp_b(spec.obs_0_bounds if pol else spec.obs0_bounds, ob_arr, 0)
                sq_sp = sp_b(spec.ref_bounds if pol else spec.u_bounds, sq_arr, (0, 1))
                if pol:
                    fb_rng = np.random.default_rng(2027)
                    if spec.obs_0_bounds:
                        ob_fb = np.stack(
                            [
                                fb_rng.uniform(
                                    lo, hi, size=(len(th_arr), spec.horizon)
                                ).astype(spec.np_dtype)
                                for lo, hi in spec.obs_0_bounds[: spec.d_obs]
                            ],
                            -1,
                        )
                    else:
                        ob_fb = np.repeat(
                            ob_arr[:, None, :], spec.horizon, 1
                        ) + fb_rng.normal(
                            0.0, 0.1, size=(len(th_arr), spec.horizon, spec.d_obs)
                        ).astype(
                            spec.np_dtype
                        )
                    p_arrs: tuple[Any, ...] = (th_arr, ob_fb, sq_arr, ob_arr)
                    p_sps: tuple[Any, ...] = (th_sp, ob_sp, sq_sp, ob_sp)
                else:
                    p_arrs, p_sps = (th_arr, ob_arr, sq_arr), (th_sp, ob_sp, sq_sp)
                vg_fn, y_and_jvp_fn = ak["vg_fn"], ak["y_and_jvp_fn"]
                t0 = time.perf_counter()
                jax.block_until_ready(vg_fn(m0, *(jnp.asarray(a[0]) for a in p_arrs)))
                compile_s = time.perf_counter() - t0
                if compile_s > allow_compile_s:
                    _fail(
                        "v3_jit_compile_timeout", f"{compile_s:.2f}>{allow_compile_s}"
                    )
            vg_ms = []
            min_gn = math.inf
            dir_rng = np.random.default_rng(77)
            eps = 1e-4
            disc_mask = np.isin(np.arange(spec.d_theta), spec.theta_disc_indices)
            th_max, ob_max, sq_max = (
                np.zeros_like(th_sp),
                np.zeros_like(ob_sp),
                np.zeros_like(sq_sp),
            )
            probe_indices = (0, len(th_arr) // 2, len(th_arr) - 1)
            with lk(True):
                for idx in probe_indices:
                    for sc in (1.0, 1.01):
                        ai = tuple(
                            jnp.asarray(
                                a[idx]
                                * (np.where(disc_mask, 1.0, sc) if j == 0 else sc)
                            )
                            for j, a in enumerate(p_arrs)
                        )
                        ts = time.perf_counter()
                        val, grads = jax.block_until_ready(vg_fn(m0, *ai))
                        vg_ms.append((time.perf_counter() - ts) * 1000.0)
                        gn_list = [np.asarray(g, np.float64) for g in grads]
                        if not (
                            np.isfinite(np.asarray(val))
                            and all(np.all(np.isfinite(g)) for g in gn_list)
                        ):
                            _fail("v3_grad_nonfinite")
                        gt_n, go_n, gsq_n = gn_list[0], gn_list[1], gn_list[2]
                        th_max = np.maximum(th_max, np.abs(gt_n) * th_sp)
                        ob_max = np.maximum(
                            ob_max,
                            (
                                np.max(np.abs(go_n), 0)
                                if go_n.ndim == 2
                                else np.abs(go_n)
                            )
                            * ob_sp,
                        )
                        sq_max = np.maximum(sq_max, np.max(np.abs(gsq_n), 0) * sq_sp)
                        gn = min(
                            (
                                float(np.linalg.norm(gt_n[~disc_mask]))
                                if np.any(~disc_mask)
                                else 1.0
                            ),
                            float(np.linalg.norm(go_n)),
                            float(np.linalg.norm(gsq_n)),
                        )
                        if not math.isfinite(gn) or gn <= _MIN_GRAD_NORM:
                            _fail("v3_grad_zero")
                        min_gn = min(min_gn, gn)
            zero_coords = [
                int(i)
                for i in np.flatnonzero((th_sp > 0.0) & (~disc_mask) & (th_max <= 1e-5))
            ]
            if (
                zero_coords
                or np.any((ob_sp > 0.0) & (ob_max <= 1e-5))
                or np.any((sq_sp > 0.0) & (sq_max <= 1e-5))
            ):
                _fail("v3_grad_zero", f"coords={zero_coords}")

            def _rd(shp, s, mask=None):
                d = dir_rng.normal(size=shp) * (1.0 if mask is None else mask)
                return jnp.asarray(
                    d / max(float(np.linalg.norm(d)), 1e-12) * s, spec.jnp_dtype
                )

            with lk(False):
                z_da = tuple(jnp.zeros_like(jnp.asarray(a[0])) for a in p_arrs)
                for k in range(8):
                    idx = (k * max(1, len(th_arr) // 8)) % len(th_arr)
                    ai = tuple(jnp.asarray(a[idx]) for a in p_arrs)
                    da = tuple(
                        _rd(
                            x.shape,
                            (
                                np.where(disc_mask, 0.0, np.where(s > 0, s, 1.0))
                                if j == 0
                                else np.where(s > 0, s, 1.0)
                            ),
                            (~disc_mask).astype(np.float64) if j == 0 else None,
                        )
                        for j, (x, s) in enumerate(zip(ai, p_sps))
                    )
                    y0_v, jvp_v = jax.block_until_ready(y_and_jvp_fn(m0, ai, da))
                    yp_v = jax.block_until_ready(
                        y_and_jvp_fn(
                            m0, tuple(x + eps * d for x, d in zip(ai, da)), z_da
                        )
                    )[0]
                    ym_v = jax.block_until_ready(
                        y_and_jvp_fn(
                            m0, tuple(x - eps * d for x, d in zip(ai, da)), z_da
                        )
                    )[0]
                    if not _taylor_c1(y0_v, yp_v, ym_v, jvp_v, eps):
                        break
            vg_med = float(np.median(vg_ms))
            if vg_med > allow_vg_ms:
                vg_ms_retry = []
                with lk(True):
                    for idx in probe_indices:
                        for sc in (1.0, 1.01):
                            ai = tuple(
                                jnp.asarray(
                                    a[idx]
                                    * (np.where(disc_mask, 1.0, sc) if j == 0 else sc)
                                )
                                for j, a in enumerate(p_arrs)
                            )
                            ts = time.perf_counter()
                            _, grads_r = jax.block_until_ready(vg_fn(m0, *ai))
                            vg_ms_retry.append((time.perf_counter() - ts) * 1000.0)
                            _ = [np.asarray(g, np.float64) for g in grads_r]
                vg_med_2 = float(np.median(vg_ms_retry))
                vg_runs_ms = [vg_med, vg_med_2]
                if vg_med_2 > allow_vg_ms:
                    _fail(
                        "v3_grad_latency_exceeded",
                        f"runs={vg_med:.2f},{vg_med_2:.2f}>{allow_vg_ms}",
                        vg_runs=(vg_med, vg_med_2),
                    )
                vg_med = vg_med_2
            if pol and spec.plant_step_fn is not None:
                with lk(False):
                    cl_jit, th0, ob0_s, rf0 = (
                        ak["cl_jit"],
                        jnp.asarray(th_arr[0]),
                        jnp.asarray(ob_arr[0]),
                        jnp.asarray(sq_arr[0]),
                    )
                    r1 = jax.block_until_ready(cl_jit(mems_cpu, th0, ob0_s, rf0))
                    r2 = jax.block_until_ready(cl_jit(mems_cpu, th0, ob0_s, rf0))
                    if not all(
                        np.all(np.isfinite(np.asarray(a))) for mr in r1 for a in mr
                    ):
                        _fail("v3_policy_rollout_nonfinite")
                    if not all(
                        np.array_equal(np.asarray(a), np.asarray(b))
                        for mr1, mr2 in zip(r1, r2)
                        for a, b in zip(mr1, mr2)
                    ):
                        _fail("v3_policy_nondeterministic")
                with lk(True):
                    fwd_med = _bench_ms_warm(cl_jit, mems_cpu, th0, ob0_s, rf0)
            elif pol:
                with lk(False):
                    a0_t = tuple(jnp.asarray(a[0]) for a in p_arrs)
                    jax.block_until_ready(ak["fwd_bench_fn"](mems_cpu, a0_t))
                with lk(True):
                    fwd_med = _bench_ms_warm(ak["fwd_bench_fn"], mems_cpu, a0_t)
            else:
                with lk(False):
                    th0, ob0_s, u0_s = (
                        jnp.asarray(th_arr[0]),
                        jnp.asarray(ob_arr[0]),
                        jnp.asarray(sq_arr[0, 0]),
                    )
                    z0_s = jax.block_until_ready(
                        ak["init_bench_fn"](mems_cpu, th0, ob0_s)
                    )
                    jax.block_until_ready(
                        ak["step_bench_fn"](mems_cpu, z0_s, u0_s, th0)
                    )
                with lk(True):
                    fwd_med = _bench_ms_warm(
                        ak["step_bench_fn"], mems_cpu, z0_s, u0_s, th0
                    )
            if fwd_med > allow_fwd_ms:
                _fail("v3_forward_latency_exceeded", f"{fwd_med:.2f}>{allow_fwd_ms}")
    out_res: dict[str, Any] = {
        "compile_s": float(compile_s),
        "vg_median_ms": vg_med,
        "fwd_median_ms": fwd_med,
        "min_grad_norm": float(min_gn),
        "zero_grad_coords": zero_coords,
        "nonfinite_grad_coords": nf_coords,
        "synth": synth,
        "errors": errs,
    }
    if vg_runs_ms is not None:
        out_res["vg_runs_ms"] = vg_runs_ms
    return out_res


def audit_laws_only(
    spec: V3Spec, model: _t.V3TrainedModel, train_inputs: Any
) -> dict[str, Any]:
    if isinstance(spec, ComponentSpec):
        if spec.law_check is not None:
            spec.law_check(spec, model, _component_probes(spec)[0])
    elif isinstance(spec, PolicySpec):
        _call_policy_law(spec, model, _statespace_probe_inputs(spec, train_inputs))
    else:
        th_arr, ob_arr, _ = _statespace_probe_inputs(spec, train_inputs)
        if spec.law_check is not None:
            spec.law_check(spec, model, th_arr, ob_arr)
        elif spec.physics_law_id == "passive_decay":
            _audit_passive_decay(spec, model, th_arr, ob_arr)
    return {"physics_laws": "PASSED"}


def audit_model(
    spec: V3Spec,
    model: _t.V3TrainedModel,
    train_inputs: Any,
    *,
    allow_compile_s: float = MAX_JIT_COMPILE_S,
    allow_vg_ms: float = MAX_VALUE_AND_GRAD_MS,
    allow_fwd_ms: float | None = None,
    timing_lock: Any = None,
) -> dict[str, Any]:
    lk = timing_lock or (lambda _ex=True: contextlib.nullcontext())
    res = _run_grad_and_latency(
        spec,
        model,
        train_inputs,
        allow_compile_s=allow_compile_s,
        allow_vg_ms=allow_vg_ms,
        allow_fwd_ms=spec.latency_cpu_ms if allow_fwd_ms is None else allow_fwd_ms,
        collect_errors=False,
        timing_lock=lk,
    )
    synth = res.pop("synth")
    with lk(False):
        if isinstance(spec, ComponentSpec):
            if spec.law_check is not None:
                spec.law_check(spec, model, synth)
        elif isinstance(spec, PolicySpec):
            _call_policy_law(spec, model, synth)
        else:
            th_arr, ob_arr, _ = synth
            if spec.law_check is not None:
                spec.law_check(spec, model, th_arr, ob_arr)
            elif spec.physics_law_id == "passive_decay":
                _audit_passive_decay(spec, model, th_arr, ob_arr)
    return {**res, "physics_laws": "PASSED"}


def preflight_kit(
    spec: V3Spec,
    recipe_source: Any,
    *,
    train_inputs: Any = None,
    train_targets: np.ndarray | None = None,
    sigma_floor: np.ndarray | float = 0.0,
    seed: int = 0,
) -> dict[str, Any]:
    if train_inputs is None or train_targets is None:
        from .registry_v3 import default_train_data

        train_inputs, train_targets, sigma_floor = default_train_data(spec)
    recipe = _c.load_recipe(recipe_source)
    cfg, traj = dict(recipe.config), not isinstance(spec, ComponentSpec)
    n_rows = len(train_inputs[0]) if traj else len(train_inputs)
    static = _c.audit_contract_static(spec, recipe, collect_errors=True)
    all_errors: list[str] = list(static["errors"])
    flim = int(getattr(spec, "float_const_bytes_max", _c.FLOAT_CONST_BYTES_MAX))
    float_const_bytes = int(static["float_const_bytes"])
    non_float_const_bytes = int(static["non_float_const_bytes"])
    if not recipe.graph_docs:
        # A door builds the submitted Level-4 graph docs, and its static audit counts their listed constants
        # (max of the jaxpr and the docs). A kit recipe loaded from Python carries no docs, so preflight exports the
        # same portable graphs here and counts them the same way; otherwise preflight passes what the door refuses
        # (v2 B9: RB 2.3 1496 B and Motor 1.13 1936 B of listed float constants against a 1024 B limit).
        try:
            with _c.enable_x64(spec.dtype == "float64"):
                p_init = recipe.init(
                    jax.random.PRNGKey(seed), _c.build_kit_jax(spec.kit_tensors)
                )
                l4_docs, _ = _c.export_portable_graphs(spec, recipe, p_init)
        except ContractV3Refused as exc:
            if exc.code not in all_errors:
                all_errors.append(exc.code)
        else:
            l4_fb, l4_nfb = _c._l4_docs_const_bytes(
                l4_docs,
                int(spec.np_dtype.itemsize),
                bool(getattr(spec, "forbid_sub32_float_consts", False)),
                all_errors,
            )
            float_const_bytes = max(float_const_bytes, int(l4_fb))
            non_float_const_bytes = max(non_float_const_bytes, int(l4_nfb))
            _c._check_consts(
                float_const_bytes, non_float_const_bytes, all_errors, flim=flim
            )
    steps, lr, lbfgs, frac, n_mem, _, _, _, _ = _t._validate_cfg(
        cfg, n_rows, all_errors
    )
    if (
        n_mem * static["param_bytes"] > spec.param_bytes_max
        and "v3_param_budget_exceeded" not in all_errors
    ):
        all_errors.append("v3_param_budget_exceeded")
    model, train_err = None, None
    try:
        model = _t.train_v3(
            spec,
            recipe,
            train_inputs,
            train_targets,
            seed=seed,
            sigma_floor=sigma_floor,
        )
    except ContractV3Refused as exc:
        train_err = exc.code
        if exc.code not in all_errors:
            all_errors.append(exc.code)
        if (
            "v3_shape_mismatch" not in all_errors
            and "v3_kind_mismatch" not in all_errors
        ):
            with _c.enable_x64(spec.dtype == "float64"):
                p0 = recipe.init(
                    jax.random.PRNGKey(seed), _c.build_kit_jax(spec.kit_tensors)
                )
                t_arr = np.asarray(train_targets, dtype=spec.np_dtype)
                mu, sd = _t.standardisation(
                    t_arr.reshape(-1, spec.d_y) if traj else t_arr
                )
                n_out, n_tr = (
                    (spec.d_y, spec.d_y) if traj else (spec.n_outputs, spec.n_trust)
                )
                gdocs, imeta = _c.export_portable_graphs(spec, recipe, p0)
                model = _t.V3TrainedModel(
                    spec,
                    recipe,
                    [p0],
                    np.full((1, n_out), 1.0),
                    mu,
                    sd,
                    np.broadcast_to(
                        np.asarray(sigma_floor, np.float64), (n_tr,)
                    ).copy(),
                    static,
                    {"final_cal_nll": float("nan")},
                    gdocs,
                    imeta,
                )
    timing_res: dict[str, Any] = {
        "compile_s": None,
        "fwd_median_ms": None,
        "vg_median_ms": None,
        "min_grad_norm": None,
        "zero_grad_coords": [],
        "nonfinite_grad_coords": [],
        "synth": None,
        "errors": [],
    }
    law_ok, law_err, law_margins, oof_rmse, oof_nrmse, cal_n, trust_bucket, mean_z2 = (
        False,
        "untested",
        {},
        float("nan"),
        float("nan"),
        0,
        "UNCALIBRATED",
        float("nan"),
    )
    if model is not None:
        try:
            timing_res = _run_grad_and_latency(
                spec,
                model,
                train_inputs,
                allow_compile_s=MAX_JIT_COMPILE_S,
                allow_vg_ms=MAX_VALUE_AND_GRAD_MS,
                allow_fwd_ms=spec.latency_cpu_ms,
                collect_errors=True,
            )
            for c in timing_res["errors"]:
                if c not in all_errors:
                    all_errors.append(c)
        except (ContractV3Refused, ValueError, TypeError, RuntimeError) as exc:
            all_errors.append(getattr(exc, "code", "v3_grad_probe_failed"))
        try:
            if isinstance(spec, ComponentSpec):
                law_margins = (
                    (
                        spec.law_check(
                            spec,
                            model,
                            (
                                timing_res.get("synth")
                                if timing_res.get("synth") is not None
                                else _synthetic_box_design(spec)
                            ),
                        )
                        or {}
                    )
                    if spec.law_check
                    else {}
                )
            elif isinstance(spec, PolicySpec):
                law_margins = _call_policy_law(
                    spec,
                    model,
                    (
                        timing_res.get("synth")
                        if timing_res.get("synth") is not None
                        else _statespace_probe_inputs(spec, train_inputs)
                    ),
                )
            else:
                th_a, ob_a, _ = (
                    timing_res.get("synth")
                    if timing_res.get("synth") is not None
                    else _statespace_probe_inputs(spec, train_inputs)
                )
                if spec.law_check:
                    law_margins = spec.law_check(spec, model, th_a, ob_a) or {}
                elif spec.physics_law_id == "passive_decay":
                    law_margins = _audit_passive_decay(spec, model, th_a, ob_a)
            law_ok, law_err = True, None
        except ContractV3Refused as exc:
            law_ok, law_err = False, exc.code
            if exc.code not in all_errors:
                all_errors.append(exc.code)
        cal_idx = np.setdiff1d(
            np.arange(n_rows),
            _t.selected_rows(n_rows, min(max(frac, 0.01), 0.99), seed),
        )
        if len(cal_idx) > 0:
            cal_n, cal_in, y_cal = (
                len(cal_idx),
                (
                    tuple(a[cal_idx] for a in train_inputs)
                    if traj
                    else train_inputs[cal_idx]
                ),
                np.asarray(train_targets[cal_idx], dtype=np.float64),
            )
            yp_cal, sig_cal = model.predict_batched(cal_in)
            if np.all(np.isfinite(yp_cal)):
                oof_rmse, oof_nrmse = float(
                    np.sqrt(np.mean((yp_cal - y_cal) ** 2))
                ), float(
                    np.sqrt(
                        np.mean(
                            ((yp_cal - y_cal) / np.where(model.sd > 0, model.sd, 1.0))
                            ** 2
                        )
                    )
                )
                if isinstance(spec, ComponentSpec) and spec.trust_derive is not None:
                    dv = jax.jit(jax.vmap(spec.trust_derive))
                    yp_d, yt_d, t_all_d = (
                        np.asarray(dv(jnp.asarray(yp_cal)), np.float64),
                        np.asarray(dv(jnp.asarray(y_cal)), np.float64),
                        np.asarray(dv(jnp.asarray(train_targets)), np.float64),
                    )
                else:
                    yp_d, yt_d, t_all_d = (
                        yp_cal,
                        y_cal,
                        np.asarray(train_targets, np.float64),
                    )
                active = ~_t.fill_only(t_all_d.reshape(-1, t_all_d.shape[-1]))
                if np.any(active):
                    sf_cal = model.sigma_floor + 1e-6
                    sig_eff_cal = np.maximum(sig_cal, sf_cal)
                    res_cal = np.abs(yp_d - yt_d)
                    z = res_cal[..., active] / sig_eff_cal[..., active]
                    z_low = (
                        np.maximum(res_cal, sf_cal)[..., active]
                        / sig_eff_cal[..., active]
                    )
                    mean_z2 = float(np.mean(z**2))
                    mean_z2_low = float(np.mean(z_low**2))
                    trust_bucket = (
                        "OVERCONFIDENT"
                        if mean_z2 > 2.0
                        else ("UNDERCONFIDENT" if mean_z2_low < 0.4 else "CALIBRATED")
                    )
    hint_map = {
        "v3_param_budget_exceeded": f"Reduce trainable params <= {spec.param_bytes_max} B",
        "v3_kit_budget_exceeded": f"Reduce kit_tensors <= {_c.KIT_BYTES_MAX} B",
        "v3_float_const_budget_exceeded": f"Reduce inline float consts <= {flim} B",
        "v3_non_float_const_budget_exceeded": f"Reduce inline non-float consts <= {_c.NON_FLOAT_CONST_BYTES_MAX} B",
        "v3_disallowed_fp16_const": "Remove float16/bfloat16 inline constants; put weights in params['physics']",
        "v3_disallowed_2d_float_const": "Move 2D float matrices out of inline constants into params['physics'] or kit_tensors",
        "v3_oob_nonfinite": "Guard sqrt/log/divisions smoothly for ±15% out-of-box probes",
        "v3_trust_leaks_to_physics": "Isolate params['trust'] from physics outputs",
        "v3_trust_disconnected": "Connect params['trust'] to log_sigma",
        "v3_insufficient_calibration_rows": "Set train_fraction <= 0.85 (>= 32 cal rows)",
        "v3_c1_taylor_failed": "Fix C1 discontinuity/custom_jvp mismatch",
    }
    hints = [hint_map[e] for e in all_errors if e in hint_map]
    if any(e.startswith("v3_disallowed_op_") for e in all_errors):
        hints.append("Replace disallowed clamp/cmp/piecewise ops with smooth ops")
    if timing_res["zero_grad_coords"]:
        hints.append(f"Fix zero sensitivity on coords {timing_res['zero_grad_coords']}")
    if trust_bucket in ("OVERCONFIDENT", "UNDERCONFIDENT"):
        hints.append(f"Trust is {trust_bucket} (z2={mean_z2:.2f})")
    return {
        "ok": len(all_errors) == 0,
        "challenge_id": spec.challenge_id,
        "version": spec.version,
        "errors": all_errors,
        "train_error": train_err,
        "budgets": {
            "param_bytes": static["param_bytes"],
            "param_bytes_max": spec.param_bytes_max,
            "kit_bytes": static["kit_bytes"],
            "kit_bytes_max": _c.KIT_BYTES_MAX,
            "float_const_bytes": float_const_bytes,
            "float_const_bytes_max": flim,
            "non_float_const_bytes": non_float_const_bytes,
            "non_float_const_bytes_max": _c.NON_FLOAT_CONST_BYTES_MAX,
        },
        "hyperparams": {
            "steps": steps,
            "learning_rate": lr,
            "polish_lbfgs_steps": lbfgs,
            "train_fraction": frac,
        },
        "timing": {
            "compile_s": timing_res["compile_s"],
            "fwd_median_ms": timing_res["fwd_median_ms"],
            "fwd_limit_ms": spec.latency_cpu_ms,
            "vg_median_ms": timing_res["vg_median_ms"],
            "vg_limit_ms": MAX_VALUE_AND_GRAD_MS,
        },
        "gradients": {
            "min_grad_norm": timing_res["min_grad_norm"],
            "zero_grad_coords": timing_res["zero_grad_coords"],
            "nonfinite_grad_coords": timing_res["nonfinite_grad_coords"],
        },
        "laws": {"passed": law_ok, "error": law_err, "margins": law_margins},
        "public_accuracy": {
            "cal_rows": cal_n,
            "oof_rmse": oof_rmse,
            "oof_norm_rmse": oof_nrmse,
        },
        "self_trust": {
            "bucket": trust_bucket,
            "mean_z2": mean_z2,
            "cal_nll": model.train_metrics.get("final_cal_nll") if model else None,
        },
        "hints": hints,
    }
