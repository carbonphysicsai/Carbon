"""XLA-compiled Phase-1 physics fit, consolidated L-BFGS polish, and Phase-2 self-trust trainer."""

from __future__ import annotations

import hashlib
import json
import math
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import jax
import jax.numpy as jnp
import numpy as np
import optax
from carbon.level4 import graph as l4_graph
from jax.flatten_util import ravel_pytree

from . import contract_v3 as _c
from .contract_v3 import ComponentSpec, ContractV3Refused, PolicySpec, V3Recipe, V3Spec

FILL_RTOL, SD_FLOOR, N_MEMBERS_MAX = 1e-6, 1e-9, 3
(
    STEPS_MIN,
    STEPS_MAX,
    LR_MIN,
    LR_MAX,
    LBFGS_MAX,
    MAX_TRAIN_FRACTION,
    MIN_CALIBRATION_ROWS,
) = (64, 4000, 1e-5, 0.25, 200, 0.85, 32)
_ALLOWED_CFG_KEYS = frozenset(
    {
        "trainer",
        "steps",
        "learning_rate",
        "polish_lbfgs_steps",
        "train_fraction",
        "n_members",
        "optimizer",
        "weight_decay",
        "min_lr_ratio",
        "batch_size",
        "seed",
    }
)
_KERNEL_LOCK, _TRAIN_KERNEL_CACHE = threading.Lock(), OrderedDict()


def _recipe_cache_key(
    spec: V3Spec, recipe: V3Recipe
) -> tuple[str, str, str, str] | None:
    return (
        None
        if recipe.graph_docs is None
        else (
            spec.challenge_id,
            spec.version,
            spec.dtype,
            _c.compute_recipe_digest(recipe.graph_docs),
        )
    )


def _get_train_kernels(
    spec: V3Spec, recipe: V3Recipe, *, run_audit: bool = True
) -> dict[str, Any]:
    ckey = _recipe_cache_key(spec, recipe)
    if ckey is not None:
        with _KERNEL_LOCK:
            if (kb := _TRAIN_KERNEL_CACHE.get(ckey)) is not None and (
                not run_audit or kb["audit"] is not None
            ):
                _TRAIN_KERNEL_CACHE.move_to_end(ckey)
                return kb
    audit = _c.audit_contract_static(spec, recipe) if run_audit else None
    comp, pol = isinstance(spec, ComponentSpec), isinstance(spec, PolicySpec)
    with _c.enable_x64(spec.dtype == "float64"):
        kit_jax = _c.build_kit_jax(spec.kit_tensors)
        tmpl = recipe.init(jax.random.PRNGKey(0), kit_jax)
        ___w_p0, unflat_p = ravel_pytree(tmpl["physics"])
        has_tr = bool(jax.tree_util.tree_leaves(tmpl["trust"]))
        ___w_t0, unflat_t = (
            ravel_pytree(tmpl["trust"]) if has_tr else (jnp.zeros((0,)), None)
        )
        rav_p, rav_t = jax.jit(lambda gt: ravel_pytree(gt)[0]), (
            jax.jit(lambda gt: ravel_pytree(gt)[0]) if has_tr else None
        )

        def _batched_raw(pt, tt, *xs):
            p = {"physics": pt, "trust": tt}
            if comp:
                return jax.vmap(lambda a, b: recipe.forward(p, a, b, kit_jax))(
                    xs[0], xs[1]
                )
            if pol:
                yp, ls, _ = _c.rollout_policy_closed_loop(
                    spec, recipe, p, xs[0], xs[1], xs[2], xs[3], kit_jax
                )
                return yp, ls
            return jax.vmap(
                lambda t, o, u_seq: jax.lax.scan(
                    lambda z, u: (
                        res := recipe.step(p, z, u, t, kit_jax),
                        (res[0], (res[1], res[2])),
                    )[1],
                    recipe.init_state(p, t, o, kit_jax),
                    u_seq,
                )[1]
            )(xs[0], xs[1], xs[2])

        batched_jit, derive_jit = jax.jit(_batched_raw), (
            jax.jit(jax.vmap(spec.trust_derive))
            if (comp and spec.trust_derive is not None)
            else None
        )

        def _phys_loss_dyn(pt, tf, sd_j, lw, tb, *xs):
            err = (_batched_raw(pt, tf, *xs)[0] - tb) / sd_j
            return jnp.sum(jnp.mean(err**2, axis=tuple(range(err.ndim - 1))) * lw)

        phys_vg_jit = jax.jit(jax.value_and_grad(_phys_loss_dyn, argnums=0))
        if has_tr:

            def _nll_dyn(tt, pf, rcal, sf_j, ader, *cxs):
                lse = jnp.clip(_batched_raw(pf, tt, *cxs)[1], -12.0, 8.0)
                sig = jnp.maximum(jnp.exp(lse), sf_j + 1e-6)
                ncol = 0.5 * ((rcal / sig) ** 2 + 2.0 * jnp.log(sig))
                reg = (
                    1e-4 * (lse - jnp.log(jnp.maximum(sf_j, 1e-6))) ** 2 * (1.0 - ader)
                )
                wreg = 0.05 * sum(
                    (
                        jnp.mean(lf**2)
                        for lf in jax.tree_util.tree_leaves(tt)
                        if lf.ndim >= 2
                    ),
                    jnp.asarray(0.0, spec.jnp_dtype),
                )
                ax = tuple(range(ncol.ndim - 1))
                return (
                    jnp.sum(jnp.mean(ncol, axis=ax) * ader)
                    / jnp.maximum(jnp.sum(ader), 1.0)
                    + jnp.sum(jnp.mean(reg, axis=ax))
                    + wreg
                )

            nll_vg_jit = jax.jit(jax.value_and_grad(_nll_dyn, argnums=0))
        else:
            nll_vg_jit = None
    kb = {
        "recipe_ref": recipe,
        "audit": audit,
        "kit_jax": kit_jax,
        "has_trust": has_tr,
        "unflat_phys": unflat_p,
        "unflat_trust": unflat_t,
        "ravel_phys_jit": rav_p,
        "ravel_trust_jit": rav_t,
        "batched_eval_jit": batched_jit,
        "derive_jit": derive_jit,
        "phys_vg_jit": phys_vg_jit,
        "nll_vg_jit": nll_vg_jit,
    }
    if ckey is not None:
        with _KERNEL_LOCK:
            _TRAIN_KERNEL_CACHE[ckey] = kb
            if len(_TRAIN_KERNEL_CACHE) > 16:
                _TRAIN_KERNEL_CACHE.popitem(last=False)
    return kb


@dataclass
class V3TrainedModel:
    spec: V3Spec
    recipe: V3Recipe
    members: list[dict[str, Any]]
    combine: np.ndarray
    mu: np.ndarray
    sd: np.ndarray
    sigma_floor: np.ndarray
    audit_info: dict[str, Any]
    train_metrics: dict[str, Any]
    graph_docs: dict[str, dict[str, Any]]
    input_meta: dict[str, list[str]]
    _predict_fn: Any = field(default=None, init=False, repr=False)

    def predict_batched(self, inputs: Any) -> tuple[np.ndarray, np.ndarray]:
        comp, pol = isinstance(self.spec, ComponentSpec), isinstance(
            self.spec, PolicySpec
        )
        with _c.enable_x64(self.spec.dtype == "float64"):
            if (fn := self._predict_fn) is None:
                raw_jit = _get_train_kernels(self.spec, self.recipe, run_audit=False)[
                    "batched_eval_jit"
                ]
                fn = lambda m, *a: raw_jit(m["physics"], m["trust"], *a)
                object.__setattr__(self, "_predict_fn", fn)
            if comp:
                xa = np.asarray(inputs, dtype=self.spec.np_dtype)
                args: tuple[Any, ...] = (
                    jnp.asarray(
                        xa[:, list(self.spec.cont_indices)], dtype=self.spec.jnp_dtype
                    ),
                    (
                        jnp.asarray(
                            xa[:, list(self.spec.disc_indices)], dtype=jnp.int32
                        )
                        if self.spec.disc_indices
                        else jnp.zeros((len(xa), 0), dtype=jnp.int32)
                    ),
                )
            elif pol:
                arrs = [jnp.asarray(a, dtype=self.spec.jnp_dtype) for a in inputs]
                args = (
                    *arrs[:3],
                    (
                        arrs[3]
                        if len(arrs) > 3
                        else jnp.zeros(
                            (len(arrs[0]), self.spec.d_xi), dtype=self.spec.jnp_dtype
                        )
                    ),
                )
            else:
                args = tuple(
                    jnp.asarray(a, dtype=self.spec.jnp_dtype) for a in inputs[:3]
                )
            res = [fn(m, *args) for m in self.members]
            preds = np.stack([np.asarray(yp, dtype=np.float64) for yp, _ in res], 0)
            sigs = np.exp(
                np.clip(
                    np.stack([np.asarray(ls, dtype=np.float64) for _, ls in res], 0),
                    -12.0,
                    8.0,
                )
            )
            return np.sum(
                preds
                * self.combine[
                    (slice(None), *((None,) * (preds.ndim - 2)), slice(None))
                ],
                0,
            ), np.mean(sigs, 0)


def fill_only(targets: np.ndarray) -> np.ndarray:
    arr = np.asarray(targets, dtype=np.float64)
    return np.asarray(
        arr.std(axis=0) <= FILL_RTOL * np.maximum(np.abs(arr.mean(axis=0)), 1.0),
        dtype=bool,
    )


def standardisation(targets: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    dt, arr = np.dtype(targets.dtype), np.asarray(targets, dtype=np.float64)
    return arr.mean(axis=0).astype(dt), np.where(
        fill_only(targets), 1.0, arr.std(axis=0) + SD_FLOOR
    ).astype(dt)


def selected_rows(count: int, fraction: float, seed: int) -> np.ndarray:
    return np.sort(
        np.random.default_rng(seed).permutation(count)[: int(count * fraction)]
    )


def _validate_cfg(
    cfg: dict[str, Any], n_rows: int, errors: list[str] | None = None
) -> tuple[int, float, int, float, int, str, float, float, int]:
    def _fail(code: str, detail: str = ""):
        if errors is None:
            raise ContractV3Refused(code, detail)
        if code not in errors:
            errors.append(code)

    for bad_k in sorted(set(cfg) - _ALLOWED_CFG_KEYS):
        _fail("v3_unknown_config_key", str(bad_k))

    def _iv(k: str, d: int, code: str) -> int:
        v = cfg.get(k, d)
        ok = not isinstance(v, bool) and isinstance(v, int)
        if not ok:
            _fail(code, str(v))
        return int(v) if ok else d

    def _fv(k: str, d: float, code: str) -> float:
        v = cfg.get(k, d)
        ok = (
            not isinstance(v, bool)
            and isinstance(v, (int, float))
            and math.isfinite(float(v))
        )
        if not ok:
            _fail(code, str(v))
        return float(v) if ok else d

    if "seed" in cfg:
        _iv("seed", 0, "v3_invalid_seed")
    steps, lr, lbfgs = (
        _iv("steps", 256, "v3_invalid_steps"),
        _fv("learning_rate", 0.002, "v3_invalid_learning_rate"),
        _iv("polish_lbfgs_steps", 0, "v3_invalid_lbfgs_steps"),
    )
    frac, n_mem, wd, mlr = (
        _fv("train_fraction", 0.85, "v3_insufficient_calibration_rows"),
        _iv("n_members", 1, "v3_invalid_n_members"),
        _fv("weight_decay", 1e-4, "v3_invalid_weight_decay"),
        _fv("min_lr_ratio", 0.0, "v3_invalid_min_lr_ratio"),
    )
    for cond, code, det in (
        (not (STEPS_MIN <= steps <= STEPS_MAX), "v3_invalid_steps", f"{steps}"),
        (not (LR_MIN <= lr <= LR_MAX), "v3_invalid_learning_rate", f"{lr}"),
        (not (0 <= lbfgs <= LBFGS_MAX), "v3_invalid_lbfgs_steps", f"{lbfgs}"),
        (
            not (0.0 < frac <= MAX_TRAIN_FRACTION)
            or (n_rows - int(n_rows * frac) < MIN_CALIBRATION_ROWS),
            "v3_insufficient_calibration_rows",
            "",
        ),
        (not (1 <= n_mem <= N_MEMBERS_MAX), "v3_invalid_n_members", f"{n_mem}"),
        (not (0.0 <= wd <= 1.0), "v3_invalid_weight_decay", f"{wd}"),
        (not (0.0 <= mlr <= 1.0), "v3_invalid_min_lr_ratio", f"{mlr}"),
    ):
        if cond:
            _fail(code, det)
    opt_raw = cfg.get("optimizer", "adamw")
    if not isinstance(opt_raw, str) or opt_raw.lower() not in ("adamw", "adam", "lion"):
        _fail("v3_invalid_optimizer", str(opt_raw))
        opt_name = "adamw"
    else:
        opt_name = opt_raw.lower()
    ntr = max(1, int(n_rows * min(max(frac, 0.01), 1.0)))
    bs = _iv("batch_size", ntr, "v3_invalid_batch_size")
    if not (min(16, ntr) <= bs <= n_rows):
        _fail("v3_invalid_batch_size", f"{bs}")
    return steps, lr, lbfgs, frac, n_mem, opt_name, wd, mlr, bs


@jax.jit
def _lbfgs_direction(
    g: jax.Array, sh: jax.Array, yh: jax.Array, rh: jax.Array, cnt: jax.Array
) -> tuple[jax.Array, jax.Array]:
    m, q, alphas = 10, g, jnp.zeros((10,), dtype=g.dtype)

    def bwd(k, c):
        qc, al = c
        idx = (cnt - 1 - k) % m
        ai = jnp.where(k < jnp.minimum(cnt, m), rh[idx] * jnp.dot(sh[idx], qc), 0.0)
        return qc - ai * yh[idx], al.at[idx].set(ai)

    q, alphas = jax.lax.fori_loop(0, m, bwd, (q, alphas))
    last = (cnt - 1) % m
    yy, sy = jnp.dot(yh[last], yh[last]), jnp.dot(sh[last], yh[last])
    gamma = jnp.where(
        (cnt > 0) & (yy > 1e-30), jnp.clip(sy / jnp.maximum(yy, 1e-30), 1e-6, 1e6), 1.0
    )
    r = jax.lax.fori_loop(
        0,
        m,
        lambda kr, rc: rc
        + jnp.where(
            (m - 1 - kr) < jnp.minimum(cnt, m),
            (
                alphas[(cnt - 1 - (m - 1 - kr)) % m]
                - rh[(cnt - 1 - (m - 1 - kr)) % m]
                * jnp.dot(yh[(cnt - 1 - (m - 1 - kr)) % m], rc)
            )
            * sh[(cnt - 1 - (m - 1 - kr)) % m],
            0.0,
        ),
        gamma * q,
    )
    d = jnp.where(jnp.dot(g, -r) < 0.0, -r, -g)
    return d, jnp.dot(g, d)


@jax.jit
def _lbfgs_accept(w, fv, g, wt, fn, gn, alpha, slope, sh, yh, rh, cnt):
    m = 10
    acc = (
        jnp.isfinite(fn)
        & (fn <= fv + 1e-4 * alpha * slope)
        & (alpha >= 1e-12)
        & jnp.all(jnp.isfinite(gn))
    )
    sk, yk = wt - w, gn - g
    ys = jnp.dot(yk, sk)
    cok = acc & (ys > 1e-12 * jnp.linalg.norm(yk) * jnp.linalg.norm(sk))
    slot = cnt % m
    return (
        jnp.where(acc, wt, w),
        jnp.where(acc, fn, fv),
        jnp.where(acc, gn, g),
        jnp.where(cok, sh.at[slot].set(sk), sh),
        jnp.where(cok, yh.at[slot].set(yk), yh),
        jnp.where(cok, rh.at[slot].set(1.0 / jnp.maximum(ys, 1e-30)), rh),
        jnp.where(cok, cnt + 1, cnt),
        acc,
    )


def _lbfgs_polish_shared(
    init_tree: Any,
    n_steps: int,
    *,
    unflat_fn: Any,
    ravel_jit: Any,
    tree_vg_fn: Any,
    extra_args: tuple[Any, ...],
) -> tuple[Any, jax.Array]:
    w = ravel_jit(init_tree)
    dim, m = int(w.shape[0]), 10
    if dim == 0 or n_steps <= 0:
        return init_tree, jnp.zeros((0,), dtype=w.dtype)
    fv, g_tree = tree_vg_fn(init_tree, *extra_args)
    g = ravel_jit(g_tree)
    fv_f = float(np.asarray(fv))
    if not (math.isfinite(fv_f) and bool(jnp.all(jnp.isfinite(g)))):
        return init_tree, fv
    sh, yh, rh, cnt = (
        jnp.zeros((m, dim), w.dtype),
        jnp.zeros((m, dim), w.dtype),
        jnp.zeros((m,), w.dtype),
        jnp.asarray(0, jnp.int32),
    )
    for _ in range(n_steps):
        d, slope_j = _lbfgs_direction(g, sh, yh, rh, cnt)
        slope_f, alpha_f, wt = float(np.asarray(slope_j)), 1.0, w + d
        fn, gn_tree = tree_vg_fn(unflat_fn(wt), *extra_args)
        fn_f, ls_it = float(np.asarray(fn)), 0
        while (
            ls_it < 24
            and alpha_f >= 1e-12
            and not (math.isfinite(fn_f) and fn_f <= fv_f + 1e-4 * alpha_f * slope_f)
        ):
            alpha_f *= 0.5
            ls_it += 1
            wt = w + jnp.asarray(alpha_f, w.dtype) * d
            fn, gn_tree = tree_vg_fn(unflat_fn(wt), *extra_args)
            fn_f = float(np.asarray(fn))
        w, fv, g, sh, yh, rh, cnt, acc_j = _lbfgs_accept(
            w,
            fv,
            g,
            wt,
            fn,
            ravel_jit(gn_tree),
            jnp.asarray(alpha_f, w.dtype),
            slope_j,
            sh,
            yh,
            rh,
            cnt,
        )
        if not bool(np.asarray(acc_j)):
            break
        fv_f = float(np.asarray(fv))
    return unflat_fn(jax.block_until_ready(w)), fv


def _lbfgs_polish(obj_fn, init_phys, n_steps: int):
    w0, unflatten = ravel_pytree(init_phys)
    if int(w0.shape[0]) == 0 or n_steps <= 0:
        return init_phys, jnp.zeros((0,), dtype=w0.dtype)
    return _lbfgs_polish_shared(
        init_phys,
        n_steps,
        unflat_fn=unflatten,
        ravel_jit=jax.jit(lambda gt: ravel_pytree(gt)[0]),
        tree_vg_fn=jax.jit(jax.value_and_grad(obj_fn)),
        extra_args=(),
    )[0], jnp.zeros((0,), dtype=w0.dtype)


def train_v3(
    spec: V3Spec,
    recipe_source: Any,
    inputs: Any,
    targets: np.ndarray,
    *,
    seed: int = 0,
    config_override: dict[str, Any] | None = None,
    sigma_floor: np.ndarray | float = 0.0,
    require_param_movement: bool = True,
) -> V3TrainedModel:
    recipe = _c.load_recipe(recipe_source)
    kb = _get_train_kernels(spec, recipe)
    audit, kit_jax = kb["audit"], kb["kit_jax"]
    comp, pol = isinstance(spec, ComponentSpec), isinstance(spec, PolicySpec)
    cfg, traj = {**recipe.config, **(config_override or {})}, not comp
    n_rows = len(inputs[0]) if traj else len(inputs)
    steps, lr, lbfgs_steps, frac, n_members, opt_name, wd, mlr, bs_cfg = _validate_cfg(
        cfg, n_rows
    )
    if n_members * audit["param_bytes"] > spec.param_bytes_max:
        raise ContractV3Refused(
            "v3_param_budget_exceeded",
            f"{n_members * audit['param_bytes']}>{spec.param_bytes_max}",
        )
    eff_seed = int(cfg.get("seed", seed))
    train_idx = selected_rows(n_rows, frac, eff_seed)
    cal_idx = np.setdiff1d(np.arange(n_rows), train_idx)

    with _c.enable_x64(spec.dtype == "float64"):
        t_arr = np.asarray(targets, dtype=spec.np_dtype)
        flat_t = t_arr.reshape(-1, spec.d_y) if traj else t_arr
        mu, sd = standardisation(flat_t)
        fill_p = np.zeros((spec.d_y,), dtype=bool) if pol else fill_only(flat_t)
        loss_w, sd_j = jnp.asarray(
            np.where(fill_p, 0.0, 1.0) / max(1, int(np.sum(~fill_p))),
            dtype=spec.jnp_dtype,
        ), jnp.asarray(sd, dtype=spec.jnp_dtype)
        if comp:
            x_np = np.asarray(inputs, dtype=spec.np_dtype)
            xc_all = x_np[:, list(spec.cont_indices)]
            xd_all = (
                x_np[:, list(spec.disc_indices)].astype(np.int32)
                if spec.disc_indices
                else np.zeros((n_rows, 0), np.int32)
            )
            tr_xs, cal_xs = (
                jnp.asarray(xc_all[train_idx]),
                jnp.asarray(xd_all[train_idx]),
            ), (jnp.asarray(xc_all[cal_idx]), jnp.asarray(xd_all[cal_idx]))
        elif pol:
            arrs = [np.asarray(a, dtype=spec.np_dtype) for a in inputs]
            xi_np = (
                arrs[3]
                if len(arrs) > 3
                else np.zeros((n_rows, getattr(spec, "d_xi", 0)), dtype=spec.np_dtype)
            )
            tr_xs, cal_xs = (
                jnp.asarray(arrs[0][train_idx]),
                jnp.asarray(arrs[1][train_idx]),
                jnp.asarray(arrs[2][train_idx]),
                jnp.asarray(xi_np[train_idx]),
            ), (
                jnp.asarray(arrs[0][cal_idx]),
                jnp.asarray(arrs[1][cal_idx]),
                jnp.asarray(arrs[2][cal_idx]),
                jnp.asarray(xi_np[cal_idx]),
            )
        else:
            arrs = [np.asarray(a, dtype=spec.np_dtype) for a in inputs]
            tr_xs, cal_xs = (
                jnp.asarray(arrs[0][train_idx]),
                jnp.asarray(arrs[1][train_idx]),
                jnp.asarray(arrs[2][train_idx]),
            ), (
                jnp.asarray(arrs[0][cal_idx]),
                jnp.asarray(arrs[1][cal_idx]),
                jnp.asarray(arrs[2][cal_idx]),
            )
        tr_y, t_cal, derive_jit = (
            jnp.asarray(t_arr[train_idx]),
            t_arr[cal_idx],
            kb["derive_jit"],
        )
        if derive_jit is not None:
            t_der_all, t_der_cal, n_tr_out = (
                np.asarray(derive_jit(jnp.asarray(flat_t)), np.float64),
                jnp.asarray(derive_jit(jnp.asarray(t_cal)), spec.jnp_dtype),
                spec.n_trust,
            )
        else:
            t_der_all, t_der_cal, n_tr_out = (
                np.asarray(flat_t, np.float64),
                jnp.asarray(t_cal, spec.jnp_dtype),
                (spec.d_y if traj else spec.n_trust),
            )
        active_der = (
            jnp.ones((n_tr_out,), dtype=spec.jnp_dtype)
            if pol
            else jnp.asarray(~fill_only(t_der_all), dtype=spec.jnp_dtype)
        )
        sf_arr = np.broadcast_to(
            np.asarray(sigma_floor, dtype=np.float64), (n_tr_out,)
        ).copy()
        sf_j = jnp.asarray(sf_arr, dtype=spec.jnp_dtype)
        sched = optax.cosine_decay_schedule(lr, steps, alpha=mlr)
        base_opt = (
            optax.lion(sched, weight_decay=wd)
            if opt_name == "lion"
            else (
                optax.adam(sched)
                if opt_name == "adam"
                else optax.adamw(sched, weight_decay=wd)
            )
        )
        tx, trust_tx = optax.chain(
            optax.clip_by_global_norm(1.0), base_opt
        ), optax.chain(
            optax.clip_by_global_norm(1.0),
            optax.adam(optax.cosine_decay_schedule(0.25, 128, alpha=0.05)),
        )
        apply_phys, has_trust = (
            jax.jit(
                lambda g, st, pc: (
                    u := tx.update(g, st, pc),
                    (optax.apply_updates(pc, u[0]), u[1]),
                )[1]
            ),
            kb["has_trust"],
        )
        apply_trust = (
            jax.jit(
                lambda g, st, tc: (
                    u := trust_tx.update(g, st, tc),
                    (optax.apply_updates(tc, u[0]), u[1]),
                )[1]
            )
            if has_trust
            else None
        )
        bs = min(bs_cfg, len(train_idx))
        full_batch = bs >= len(train_idx)
        phys_vg_jit, batched_eval_jit, nll_vg_jit = (
            kb["phys_vg_jit"],
            kb["batched_eval_jit"],
            kb["nll_vg_jit"],
        )
        members, phys_losses, nll_losses = [], [], []
        for m_idx in range(n_members):
            k_init, k_tr = jax.random.split(
                jax.random.fold_in(jax.random.PRNGKey(seed), m_idx)
            )
            params = recipe.init(k_init, kit_jax)
            t_fixed = params["trust"]
            p0_np, pc, st, r, last_val = (
                [
                    np.asarray(a).copy()
                    for a in jax.tree_util.tree_leaves(params["physics"])
                ],
                params["physics"],
                tx.init(params["physics"]),
                k_tr,
                jnp.asarray(0.0, spec.jnp_dtype),
            )
            for _ in range(steps):
                if full_batch:
                    b_xs, b_y = tr_xs, tr_y
                else:
                    r, sub = jax.random.split(r)
                    idx = jax.random.permutation(sub, len(train_idx))[:bs]
                    b_xs, b_y = tuple(x[idx] for x in tr_xs), tr_y[idx]
                last_val, g = phys_vg_jit(pc, t_fixed, sd_j, loss_w, b_y, *b_xs)
                pc, st = apply_phys(g, st, pc)
            phys_tr, pl = jax.block_until_ready(pc), float(np.asarray(last_val))
            if lbfgs_steps > 0:
                phys_tr, _ = _lbfgs_polish_shared(
                    phys_tr,
                    lbfgs_steps,
                    unflat_fn=kb["unflat_phys"],
                    ravel_jit=kb["ravel_phys_jit"],
                    tree_vg_fn=phys_vg_jit,
                    extra_args=(t_fixed, sd_j, loss_w, tr_y, *tr_xs),
                )
            disp = math.sqrt(
                sum(
                    float(
                        np.sum(
                            (np.asarray(b).astype(np.float64) - a.astype(np.float64))
                            ** 2
                        )
                    )
                    for a, b in zip(p0_np, jax.tree_util.tree_leaves(phys_tr))
                )
            )
            if not math.isfinite(disp) or (require_param_movement and disp <= 1e-6):
                raise ContractV3Refused("v3_zero_param_movement", f"{disp}")
            if has_trust:
                yp_cal, _ = batched_eval_jit(phys_tr, t_fixed, *cal_xs)
                if derive_jit is not None:
                    yp_cal = derive_jit(yp_cal)
                res_cal = jax.block_until_ready(jnp.abs(yp_cal - t_der_cal))
                nll_extra = (phys_tr, res_cal, sf_j, active_der, *cal_xs)
                tc, tst = t_fixed, trust_tx.init(t_fixed)
                for _ in range(128):
                    _, tg = nll_vg_jit(tc, *nll_extra)
                    tc, tst = apply_trust(tg, tst, tc)
                trust_tr, nll_fin = _lbfgs_polish_shared(
                    jax.block_until_ready(tc),
                    24,
                    unflat_fn=kb["unflat_trust"],
                    ravel_jit=kb["ravel_trust_jit"],
                    tree_vg_fn=nll_vg_jit,
                    extra_args=nll_extra,
                )
                nl = float(np.asarray(nll_fin))
            else:
                trust_tr, nl = t_fixed, 0.0
            members.append({"physics": phys_tr, "trust": trust_tr})
            phys_losses.append(pl)
            nll_losses.append(nl)
        n_out = spec.d_y if traj else spec.n_outputs
        graph_docs, input_meta = _c.export_portable_graphs(spec, recipe, members[0])
    model = V3TrainedModel(
        spec=spec,
        recipe=recipe,
        members=members,
        combine=np.full((n_members, n_out), 1.0 / n_members, np.float64),
        mu=mu,
        sd=sd,
        sigma_floor=sf_arr,
        audit_info=audit,
        train_metrics={
            "train_rows": len(train_idx),
            "cal_rows": len(cal_idx),
            "steps": steps,
            "polish_lbfgs_steps": lbfgs_steps,
            "final_phys_loss": float(np.mean(phys_losses)),
            "final_cal_nll": float(np.mean(nll_losses)),
        },
        graph_docs=graph_docs,
        input_meta=input_meta,
    )
    object.__setattr__(
        model,
        "_predict_fn",
        lambda m, *a, _f=batched_eval_jit: _f(m["physics"], m["trust"], *a),
    )
    return model


def save_v3_state(
    model: V3TrainedModel,
    out_dir: Path | str,
    *,
    public_receipt: dict[str, Any] | None = None,
) -> dict[str, Any]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    spec = model.spec
    phys0, trust0 = jax.tree_util.tree_leaves(
        model.members[0]["physics"]
    ), jax.tree_util.tree_leaves(model.members[0]["trust"])
    kit_keys, r_dig, k_sha = (
        sorted(spec.kit_tensors),
        _c.compute_recipe_digest(model.graph_docs),
        _c.compute_kit_sha256(spec.kit_tensors),
    )
    g_bytes, g_sha = {}, {}
    for fn, doc in sorted(model.graph_docs.items()):
        raw = l4_graph.dumps(doc)
        g_bytes[fn] = raw
        g_sha[fn] = "sha256:" + hashlib.sha256(raw).hexdigest()
        (out / fn).write_bytes(raw)
    pbytes = max(
        sum(
            int(np.asarray(a).nbytes)
            for a in [
                *jax.tree_util.tree_leaves(m["physics"]),
                *jax.tree_util.tree_leaves(m["trust"]),
            ]
        )
        for m in model.members
    )
    if isinstance(spec, ComponentSpec):
        extra: dict[str, Any] = {
            "has_disc": bool(spec.disc_indices),
            "cont_indices": list(spec.cont_indices),
            "disc_indices": list(spec.disc_indices),
            "n_inputs": spec.n_inputs,
            "n_outputs": spec.n_outputs,
            "n_trust": spec.n_trust,
        }
    elif isinstance(spec, PolicySpec):
        extra = {
            "d_theta": spec.d_theta,
            "d_obs": spec.d_obs,
            "d_ref": spec.d_ref,
            "d_u": spec.d_u,
            "d_y": spec.d_y,
            "d_h": model.audit_info["d_h"],
            "d_xi": spec.d_xi,
            "horizon": spec.horizon,
            "dt_s": spec.dt_s,
            "delay_steps": spec.delay_steps,
            "u_bounds": [list(b) for b in spec.u_bounds],
            "u_slew_max": (
                list(spec.u_slew_max) if spec.u_slew_max is not None else None
            ),
            "obs_noise_std": (
                list(spec.obs_noise_std) if spec.obs_noise_std is not None else None
            ),
        }
    else:
        extra = {
            "d_theta": spec.d_theta,
            "d_obs0": spec.d_obs0,
            "d_u": spec.d_u,
            "d_y": spec.d_y,
            "d_z": model.audit_info["d_z"],
            "horizon": spec.horizon,
            "dt_s": spec.dt_s,
        }
    if spec.ports:
        extra["ports"] = [dict(p) for p in spec.ports]
    manifest: dict[str, Any] = {
        "schema": "carbon.jax-v3.state.v1",
        "trainer": "jax_v3",
        "challenge_id": spec.challenge_id,
        "version": spec.version,
        "kind": spec.kind,
        "tier": spec.tier,
        "dtype": spec.dtype,
        "n_members": len(model.members),
        "param_bytes_per_member": pbytes,
        "param_bytes_max": spec.param_bytes_max,
        "param_phys_keys": [f"phys_{i}" for i in range(len(phys0))],
        "param_trust_keys": [f"trust_{i}" for i in range(len(trust0))],
        "kit_keys": kit_keys,
        "mu_shape": list(model.mu.shape),
        "sd_shape": list(model.sd.shape),
        "combine_shape": list(model.combine.shape),
        "kit_sha256": k_sha,
        "recipe_digest": r_dig,
        "graph_files": sorted(model.graph_docs),
        "graph_sha256": g_sha,
        **model.input_meta,
        **extra,
    }
    mb = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
    arrays: dict[str, np.ndarray] = {
        "__manifest__": np.frombuffer(mb, np.uint8),
        "combine": np.asarray(model.combine, np.float64),
        "mu": np.asarray(model.mu, spec.np_dtype),
        "sd": np.asarray(model.sd, spec.np_dtype),
    }
    for k in kit_keys:
        arrays[f"kit_{k}"] = np.asarray(spec.kit_tensors[k])
    for mi, m in enumerate(model.members):
        for i, a in enumerate(jax.tree_util.tree_leaves(m["physics"])):
            arrays[f"member{mi:06d}_phys_{i}"] = np.asarray(a)
        for i, a in enumerate(jax.tree_util.tree_leaves(m["trust"])):
            arrays[f"member{mi:06d}_trust_{i}"] = np.asarray(a)
    for fn, raw in g_bytes.items():
        arrays[Path(fn).stem] = np.frombuffer(raw, np.uint8)
    sp = out / "v3_state.npz"
    np.savez(sp, **arrays)
    s_sha = "sha256:" + hashlib.sha256(sp.read_bytes()).hexdigest()
    cm = {**manifest, "state_sha256": s_sha}
    (out / "v3_crown_manifest.json").write_text(
        json.dumps(cm, indent=2, sort_keys=True) + "\n", "utf-8"
    )
    if public_receipt is not None:
        (out / "public_receipt.json").write_text(
            json.dumps(
                {**public_receipt, "recipe_digest": r_dig, "state_sha256": s_sha},
                indent=2,
                sort_keys=True,
            )
            + "\n",
            "utf-8",
        )
    (out / "SHA256SUMS").write_text(
        "".join(
            f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n"
            for p in sorted(out.iterdir())
            if p.is_file() and p.name != "SHA256SUMS"
        ),
        "utf-8",
    )
    return cm


def load_v3_state(state_dir: Path | str) -> dict[str, Any]:
    with np.load(Path(state_dir) / "v3_state.npz", allow_pickle=False) as arc:
        return {
            "manifest": json.loads(arc["__manifest__"].tobytes().decode("utf-8")),
            "arrays": {k: arc[k].copy() for k in arc.files if k != "__manifest__"},
        }
