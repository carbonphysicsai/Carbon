"""XLA-compiled Phase-1 physics fit, pure-JAX L-BFGS polish, and vmap Phase-2 self-trust trainer."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import jax
import jax.numpy as jnp
import numpy as np
import optax
from jax.flatten_util import ravel_pytree

from carbon.level4 import graph as l4_graph

from . import contract_v3 as _c
from .contract_v3 import ComponentSpec, ContractV3Refused, PolicySpec, V3Recipe, V3Spec

FILL_RTOL, SD_FLOOR, N_MEMBERS_MAX = 1e-6, 1e-9, 3
STEPS_MIN, STEPS_MAX, LR_MIN, LR_MAX, LBFGS_MAX, MAX_TRAIN_FRACTION, MIN_CALIBRATION_ROWS = 64, 4000, 1e-5, 0.25, 200, 0.85, 32
_ALLOWED_CFG_KEYS = frozenset({"trainer", "steps", "learning_rate", "polish_lbfgs_steps", "train_fraction", "n_members", "optimizer", "weight_decay", "min_lr_ratio", "batch_size", "seed"})


@dataclass
class V3TrainedModel:
    spec: V3Spec; recipe: V3Recipe; members: list[dict[str, Any]]; combine: np.ndarray; mu: np.ndarray; sd: np.ndarray
    sigma_floor: np.ndarray; audit_info: dict[str, Any]; train_metrics: dict[str, Any]
    graph_docs: dict[str, dict[str, Any]]; input_meta: dict[str, list[str]]
    _predict_fn: Any = field(default=None, init=False, repr=False)

    def predict_batched(self, inputs: Any) -> tuple[np.ndarray, np.ndarray]:
        comp, pol = isinstance(self.spec, ComponentSpec), isinstance(self.spec, PolicySpec)
        with _c.enable_x64(self.spec.dtype == "float64"):
            if (fn := self._predict_fn) is None:
                kit_jax = _c.build_kit_jax(self.spec.kit_tensors)
                def _ss(m, th, ob, us):
                    def _st(z, u): zn, yt, lst = self.recipe.step(m, z, u, th, kit_jax); return zn, (yt, lst)
                    return jax.lax.scan(_st, self.recipe.init_state(m, th, ob, kit_jax), us)[1]
                if comp: fn = jax.jit(jax.vmap(lambda m, xc, xd: self.recipe.forward(m, xc, xd, kit_jax), in_axes=(None, 0, 0)))
                elif pol: fn = jax.jit(lambda m, th, ob, rfs, xi: _c.rollout_policy_closed_loop(self.spec, self.recipe, m, th, ob, rfs, xi, kit_jax)[:2])
                else: fn = jax.jit(jax.vmap(_ss, in_axes=(None, 0, 0, 0)))
                object.__setattr__(self, "_predict_fn", fn)
            if comp:
                xa = np.asarray(inputs, dtype=self.spec.np_dtype)
                args: tuple[Any, ...] = (jnp.asarray(xa[:, list(self.spec.cont_indices)], dtype=self.spec.jnp_dtype), jnp.asarray(xa[:, list(self.spec.disc_indices)], dtype=jnp.int32) if self.spec.disc_indices else jnp.zeros((len(xa), 0), dtype=jnp.int32))
            elif pol:
                arrs = [jnp.asarray(a, dtype=self.spec.jnp_dtype) for a in inputs]
                args = (*arrs[:3], arrs[3] if len(arrs) > 3 else jnp.zeros((len(arrs[0]), self.spec.d_xi), dtype=self.spec.jnp_dtype))
            else: args = tuple(jnp.asarray(a, dtype=self.spec.jnp_dtype) for a in inputs)
            res = [fn(m, *args) for m in self.members]
            preds = np.stack([np.asarray(yp, dtype=np.float64) for yp, _ in res], 0)
            sigs = np.exp(np.clip(np.stack([np.asarray(ls, dtype=np.float64) for _, ls in res], 0), -12.0, 8.0))
            return np.sum(preds * self.combine[(slice(None), *((None,) * (preds.ndim - 2)), slice(None))], 0), np.mean(sigs, 0)


def fill_only(targets: np.ndarray) -> np.ndarray:
    arr = np.asarray(targets, dtype=np.float64)
    return np.asarray(arr.std(axis=0) <= FILL_RTOL * np.maximum(np.abs(arr.mean(axis=0)), 1.0), dtype=bool)


def standardisation(targets: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    dt = np.dtype(targets.dtype)
    arr = np.asarray(targets, dtype=np.float64)
    return arr.mean(axis=0).astype(dt), np.where(fill_only(targets), 1.0, arr.std(axis=0) + SD_FLOOR).astype(dt)


def selected_rows(count: int, fraction: float, seed: int) -> np.ndarray:
    return np.sort(np.random.default_rng(seed).permutation(count)[: int(count * fraction)])


def _validate_cfg(cfg: dict[str, Any], n_rows: int, errors: list[str] | None = None) -> tuple[int, float, int, float, int, str, float, float, int]:
    def _fail(code: str, detail: str = ""):
        if errors is None: raise ContractV3Refused(code, detail)
        if code not in errors: errors.append(code)
    for bad_k in sorted(set(cfg) - _ALLOWED_CFG_KEYS): _fail("v3_unknown_config_key", str(bad_k))
    def _iv(k: str, d: int, code: str) -> int:
        v = cfg.get(k, d); ok = not isinstance(v, bool) and isinstance(v, int)
        if not ok: _fail(code, str(v))
        return int(v) if ok else d
    def _fv(k: str, d: float, code: str) -> float:
        v = cfg.get(k, d); ok = not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(float(v))
        if not ok: _fail(code, str(v))
        return float(v) if ok else d
    if "seed" in cfg: _iv("seed", 0, "v3_invalid_seed")
    steps, lr, lbfgs = _iv("steps", 256, "v3_invalid_steps"), _fv("learning_rate", 0.002, "v3_invalid_learning_rate"), _iv("polish_lbfgs_steps", 0, "v3_invalid_lbfgs_steps")
    frac, n_mem = _fv("train_fraction", 0.85, "v3_insufficient_calibration_rows"), _iv("n_members", 1, "v3_invalid_n_members")
    wd, mlr = _fv("weight_decay", 1e-4, "v3_invalid_weight_decay"), _fv("min_lr_ratio", 0.0, "v3_invalid_min_lr_ratio")
    if not (STEPS_MIN <= steps <= STEPS_MAX): _fail("v3_invalid_steps", f"{steps}")
    if not (LR_MIN <= lr <= LR_MAX): _fail("v3_invalid_learning_rate", f"{lr}")
    if not (0 <= lbfgs <= LBFGS_MAX): _fail("v3_invalid_lbfgs_steps", f"{lbfgs}")
    if not (0.0 < frac <= MAX_TRAIN_FRACTION) or (n_rows - int(n_rows * frac) < MIN_CALIBRATION_ROWS): _fail("v3_insufficient_calibration_rows")
    if not (1 <= n_mem <= N_MEMBERS_MAX): _fail("v3_invalid_n_members", f"{n_mem}")
    opt_raw = cfg.get("optimizer", "adamw")
    if not isinstance(opt_raw, str) or opt_raw.lower() not in ("adamw", "adam", "lion"): _fail("v3_invalid_optimizer", str(opt_raw)); opt_name = "adamw"
    else: opt_name = opt_raw.lower()
    if not (0.0 <= wd <= 1.0): _fail("v3_invalid_weight_decay", f"{wd}")
    if not (0.0 <= mlr <= 1.0): _fail("v3_invalid_min_lr_ratio", f"{mlr}")
    ntr = max(1, int(n_rows * min(max(frac, 0.01), 1.0))); bs = _iv("batch_size", ntr, "v3_invalid_batch_size")
    if not (min(16, ntr) <= bs <= n_rows): _fail("v3_invalid_batch_size", f"{bs}")
    return steps, lr, lbfgs, frac, n_mem, opt_name, wd, mlr, bs


def _lbfgs_polish(obj_fn, init_phys, n_steps: int):
    w0, unflatten = ravel_pytree(init_phys)
    dim, m = int(w0.shape[0]), 10
    if dim == 0 or n_steps <= 0: return init_phys, jnp.zeros((0,), dtype=w0.dtype)
    vg = jax.value_and_grad(lambda w: obj_fn(unflatten(w)))

    def two_loop(g, sh, yh, rh, cnt):
        q, alphas = g, jnp.zeros((m,), dtype=g.dtype)
        def bwd(k, c):
            qc, al = c; idx = (cnt - 1 - k) % m; act = k < jnp.minimum(cnt, m)
            ai = jnp.where(act, rh[idx] * jnp.dot(sh[idx], qc), 0.0)
            return qc - ai * yh[idx], al.at[idx].set(ai)
        q, alphas = jax.lax.fori_loop(0, m, bwd, (q, alphas))
        last = (cnt - 1) % m; yy = jnp.dot(yh[last], yh[last]); sy = jnp.dot(sh[last], yh[last])
        gamma = jnp.where((cnt > 0) & (yy > 1e-30), jnp.clip(sy / jnp.maximum(yy, 1e-30), 1e-6, 1e6), 1.0)
        r = jax.lax.fori_loop(0, m, lambda kr, rc: rc + jnp.where((m - 1 - kr) < jnp.minimum(cnt, m), (alphas[(cnt - 1 - (m - 1 - kr)) % m] - rh[(cnt - 1 - (m - 1 - kr)) % m] * jnp.dot(yh[(cnt - 1 - (m - 1 - kr)) % m], rc)) * sh[(cnt - 1 - (m - 1 - kr)) % m], 0.0), gamma * q)
        return jnp.where(jnp.dot(g, -r) < 0.0, -r, -g)

    def step_fn(carry, _):
        w, fv, g, sh, yh, rh, cnt = carry
        d = two_loop(g, sh, yh, rh, cnt); slope = jnp.dot(g, d)
        cond = lambda st: (st[1] < 24) & (st[0] >= 1e-12) & (~(jnp.isfinite(st[2]) & (st[2] <= fv + 1e-4 * st[0] * slope)))
        body = lambda st: (0.5 * st[0], st[1] + 1, obj_fn(unflatten(w + 0.5 * st[0] * d)))
        alpha, _, ft = jax.lax.while_loop(cond, body, (jnp.asarray(1.0, w.dtype), 0, obj_fn(unflatten(w + d))))
        wt = w + alpha * d; fn, gn = vg(wt)
        acc = jnp.isfinite(ft) & (ft <= fv + 1e-4 * alpha * slope) & (alpha >= 1e-12) & jnp.isfinite(fn) & jnp.all(jnp.isfinite(gn))
        sk, yk = wt - w, gn - g; ys = jnp.dot(yk, sk)
        cok = acc & (ys > 1e-12 * jnp.linalg.norm(yk) * jnp.linalg.norm(sk)); slot = cnt % m
        return (jnp.where(acc, wt, w), jnp.where(acc, fn, fv), jnp.where(acc, gn, g), jnp.where(cok, sh.at[slot].set(sk), sh), jnp.where(cok, yh.at[slot].set(yk), yh), jnp.where(cok, rh.at[slot].set(1.0 / jnp.maximum(ys, 1e-30)), rh), jnp.where(cok, cnt + 1, cnt)), fv

    @jax.jit
    def run_lbfgs(ws):
        f0, g0 = vg(ws)
        c0 = (ws, f0, g0, jnp.zeros((m, dim), ws.dtype), jnp.zeros((m, dim), ws.dtype), jnp.zeros((m,), ws.dtype), jnp.asarray(0, jnp.int32))
        return unflatten(jax.lax.scan(step_fn, c0, None, length=n_steps)[0][0]), jnp.zeros((0,), ws.dtype)

    return jax.block_until_ready(run_lbfgs(w0))


def train_v3(spec: V3Spec, recipe_source: Any, inputs: Any, targets: np.ndarray, *, seed: int = 0, config_override: dict[str, Any] | None = None, sigma_floor: np.ndarray | float = 0.0, require_param_movement: bool = True) -> V3TrainedModel:
    recipe = _c.load_recipe(recipe_source); audit = _c.audit_contract_static(spec, recipe)
    cfg, traj = {**recipe.config, **(config_override or {})}, not isinstance(spec, ComponentSpec)
    n_rows = len(inputs[0]) if traj else len(inputs)
    steps, lr, lbfgs_steps, frac, n_members, opt_name, wd, mlr, bs_cfg = _validate_cfg(cfg, n_rows)
    if n_members * audit["param_bytes"] > spec.param_bytes_max: raise ContractV3Refused("v3_param_budget_exceeded", f"{n_members * audit['param_bytes']}>{spec.param_bytes_max}")
    eff_seed = int(cfg.get("seed", seed)); train_idx = selected_rows(n_rows, frac, eff_seed); cal_idx = np.setdiff1d(np.arange(n_rows), train_idx); kit_jax = _c.build_kit_jax(spec.kit_tensors)

    with _c.enable_x64(spec.dtype == "float64"):
        t_arr = np.asarray(targets, dtype=spec.np_dtype)
        flat_t = t_arr.reshape(-1, spec.d_y) if traj else t_arr
        mu, sd = standardisation(flat_t)
        fill_p = np.zeros((spec.d_y,), dtype=bool) if isinstance(spec, PolicySpec) else fill_only(flat_t)
        loss_w = jnp.asarray(np.where(fill_p, 0.0, 1.0) / max(1, int(np.sum(~fill_p))), dtype=spec.jnp_dtype)
        sd_j = jnp.asarray(sd, dtype=spec.jnp_dtype)

        if isinstance(spec, ComponentSpec):
            x_np = np.asarray(inputs, dtype=spec.np_dtype)
            xc_all = x_np[:, list(spec.cont_indices)]
            xd_all = x_np[:, list(spec.disc_indices)].astype(np.int32) if spec.disc_indices else np.zeros((n_rows, 0), np.int32)
            tr_data: tuple[Any, ...] = (jnp.asarray(xc_all[train_idx]), jnp.asarray(xd_all[train_idx]), jnp.asarray(t_arr[train_idx]))
            cal_data: tuple[Any, ...] = (jnp.asarray(xc_all[cal_idx]), jnp.asarray(xd_all[cal_idx]))
            t_cal = t_arr[cal_idx]
        else:
            arrs = [np.asarray(a, dtype=spec.np_dtype) for a in inputs]
            xi_np = arrs[3] if len(arrs) > 3 else np.zeros((n_rows, getattr(spec, "d_xi", 0)), dtype=spec.np_dtype)
            tr_data = (jnp.asarray(arrs[0][train_idx]), jnp.asarray(arrs[1][train_idx]), jnp.asarray(arrs[2][train_idx]), jnp.asarray(xi_np[train_idx]), jnp.asarray(t_arr[train_idx]))
            cal_data = (jnp.asarray(arrs[0][cal_idx]), jnp.asarray(arrs[1][cal_idx]), jnp.asarray(arrs[2][cal_idx]), jnp.asarray(xi_np[cal_idx]))
            t_cal = t_arr[cal_idx]

        if isinstance(spec, ComponentSpec) and spec.trust_derive is not None:
            t_der_all = np.asarray(jax.jit(jax.vmap(spec.trust_derive))(jnp.asarray(flat_t)), dtype=np.float64)
            t_der_cal = jnp.asarray(jax.jit(jax.vmap(spec.trust_derive))(jnp.asarray(t_cal)), dtype=spec.jnp_dtype)
            n_tr_out = spec.n_trust
        else:
            t_der_all = np.asarray(flat_t, dtype=np.float64)
            t_der_cal = jnp.asarray(t_cal, dtype=spec.jnp_dtype)
            n_tr_out = spec.d_y if traj else spec.n_trust

        active_der = jnp.ones((n_tr_out,), dtype=spec.jnp_dtype) if isinstance(spec, PolicySpec) else jnp.asarray(~fill_only(t_der_all), dtype=spec.jnp_dtype)
        sf_arr = np.broadcast_to(np.asarray(sigma_floor, dtype=np.float64), (n_tr_out,)).copy()
        sf_j = jnp.asarray(sf_arr, dtype=spec.jnp_dtype)

        sched = optax.cosine_decay_schedule(lr, steps, alpha=mlr)
        base_opt = optax.lion(sched, weight_decay=wd) if opt_name == "lion" else (optax.adam(sched) if opt_name == "adam" else optax.adamw(sched, weight_decay=wd))
        tx = optax.chain(optax.clip_by_global_norm(1.0), base_opt)
        trust_tx = optax.chain(optax.clip_by_global_norm(1.0), optax.adam(optax.cosine_decay_schedule(0.25, 128, alpha=0.05)))
        bs, everything = min(bs_cfg, len(train_idx)), jnp.arange(len(train_idx))
        members, phys_losses, nll_losses = [], [], []

        def _fit_one(m_idx: int):
            k_init, k_tr = jax.random.split(jax.random.fold_in(jax.random.PRNGKey(seed), m_idx))
            params = recipe.init(k_init, kit_jax)
            p0_np = [np.asarray(a).copy() for a in jax.tree_util.tree_leaves(params["physics"])]

            def _eval_phys(phys_tree, trust_fixed, idx_or_data, is_cal=False):
                p = {"physics": phys_tree, "trust": trust_fixed}
                if isinstance(spec, ComponentSpec):
                    xc, xd = (cal_data[0], cal_data[1]) if is_cal else (tr_data[0][idx_or_data], tr_data[1][idx_or_data])
                    yp, ls = jax.vmap(lambda a, b: recipe.forward(p, a, b, kit_jax))(xc, xd)
                    return ((jax.vmap(spec.trust_derive)(yp) if spec.trust_derive is not None else yp), ls) if is_cal else yp
                if isinstance(spec, PolicySpec):
                    th, ob, rfs, xib = cal_data if is_cal else (tr_data[0][idx_or_data], tr_data[1][idx_or_data], tr_data[2][idx_or_data], tr_data[3][idx_or_data])
                    yp, ls, _ = _c.rollout_policy_closed_loop(spec, recipe, p, th, ob, rfs, xib, kit_jax)
                    return (yp, ls) if is_cal else yp
                th, ob, us = (cal_data[0], cal_data[1], cal_data[2]) if is_cal else (tr_data[0][idx_or_data], tr_data[1][idx_or_data], tr_data[2][idx_or_data])
                def _ep(t, o, u_seq):
                    def _st(z, u): zn, yt, ls = recipe.step(p, z, u, t, kit_jax); return zn, (yt, ls)
                    return jax.lax.scan(_st, recipe.init_state(p, t, o, kit_jax), u_seq)[1]
                yp, ls = jax.vmap(_ep)(th, ob, us)
                return (yp, ls) if is_cal else yp

            def _phys_loss(phys_tree, trust_fixed, idx):
                err = (_eval_phys(phys_tree, trust_fixed, idx) - tr_data[-1][idx]) / sd_j
                return jnp.sum(jnp.mean(err ** 2, axis=tuple(range(err.ndim - 1))) * loss_w)

            @jax.jit
            def _run_adam(p_start, t_fixed, rk):
                def body(carry, _):
                    pc, st, r = carry; r, sub = jax.random.split(r)
                    idx = everything if bs >= len(train_idx) else jax.random.permutation(sub, len(train_idx))[:bs]
                    val, g = jax.value_and_grad(_phys_loss)(pc, t_fixed, idx); upd, st = tx.update(g, st, pc)
                    return (optax.apply_updates(pc, upd), st, r), val
                return jax.lax.scan(body, (p_start, tx.init(p_start), rk), None, length=steps)

            (phys_tr, _, _), adam_hist = jax.block_until_ready(_run_adam(params["physics"], params["trust"], k_tr))
            if lbfgs_steps > 0: phys_tr, _ = _lbfgs_polish(lambda pt: _phys_loss(pt, params["trust"], everything), phys_tr, lbfgs_steps)
            p1_np = [np.asarray(a) for a in jax.tree_util.tree_leaves(phys_tr)]
            disp = math.sqrt(sum(float(np.sum((b.astype(np.float64) - a.astype(np.float64)) ** 2)) for a, b in zip(p0_np, p1_np)))
            if not math.isfinite(disp) or (require_param_movement and disp <= 1e-6): raise ContractV3Refused("v3_zero_param_movement", f"{disp}")
            if jax.tree_util.tree_leaves(params["trust"]):
                res_cal = jax.block_until_ready(jax.jit(lambda pt: jnp.abs(_eval_phys(pt, params["trust"], None, True)[0] - t_der_cal))(phys_tr))
                def _nll(tr_tree):
                    _, ls = _eval_phys(phys_tr, tr_tree, None, True); lse = jnp.clip(ls, -12.0, 8.0)
                    sig = jnp.maximum(jnp.exp(lse), sf_j + 1e-6)
                    nll_col = 0.5 * ((res_cal / sig) ** 2 + 2.0 * jnp.log(sig))
                    reg = 1e-4 * (lse - jnp.log(jnp.maximum(sf_j, 1e-6))) ** 2 * (1.0 - active_der)
                    w_reg = 0.05 * sum((jnp.mean(lf ** 2) for lf in jax.tree_util.tree_leaves(tr_tree) if lf.ndim >= 2), jnp.asarray(0.0, spec.jnp_dtype))
                    ax = tuple(range(nll_col.ndim - 1))
                    return jnp.sum(jnp.mean(nll_col, axis=ax) * active_der) / jnp.maximum(jnp.sum(active_der), 1.0) + jnp.sum(jnp.mean(reg, axis=ax)) + w_reg
                @jax.jit
                def _fit_tr(tr0):
                    def body(c, _):
                        tc, st = c; val, g = jax.value_and_grad(_nll)(tc); u, st = trust_tx.update(g, st, tc)
                        return (optax.apply_updates(tc, u), st), val
                    (te, _), h = jax.lax.scan(body, (tr0, trust_tx.init(tr0)), None, length=128)
                    return te, h[-1]
                trust_tr, _ = jax.block_until_ready(_fit_tr(params["trust"])); trust_tr, _ = _lbfgs_polish(_nll, trust_tr, 24)
                nll_val = float(np.asarray(_nll(trust_tr)))
            else: trust_tr, nll_val = params["trust"], 0.0
            return {"physics": phys_tr, "trust": trust_tr}, float(np.asarray(adam_hist[-1])), nll_val

        for m_idx in range(n_members):
            mem, pl, nl = _fit_one(m_idx); members.append(mem); phys_losses.append(pl); nll_losses.append(nl)

        n_out = spec.d_y if traj else spec.n_outputs
        graph_docs, input_meta = _c.export_portable_graphs(spec, recipe, members[0])
    return V3TrainedModel(spec=spec, recipe=recipe, members=members, combine=np.full((n_members, n_out), 1.0 / n_members, np.float64), mu=mu, sd=sd, sigma_floor=sf_arr, audit_info=audit, train_metrics={"train_rows": len(train_idx), "cal_rows": len(cal_idx), "steps": steps, "polish_lbfgs_steps": lbfgs_steps, "final_phys_loss": float(np.mean(phys_losses)), "final_cal_nll": float(np.mean(nll_losses))}, graph_docs=graph_docs, input_meta=input_meta)


def save_v3_state(model: V3TrainedModel, out_dir: Path | str, *, public_receipt: dict[str, Any] | None = None) -> dict[str, Any]:
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True); spec = model.spec
    phys0, trust0 = jax.tree_util.tree_leaves(model.members[0]["physics"]), jax.tree_util.tree_leaves(model.members[0]["trust"])
    kit_keys, r_dig, k_sha = sorted(spec.kit_tensors), _c.compute_recipe_digest(model.graph_docs), _c.compute_kit_sha256(spec.kit_tensors)
    g_bytes, g_sha = {}, {}
    for fn, doc in sorted(model.graph_docs.items()):
        raw = l4_graph.dumps(doc); g_bytes[fn] = raw; g_sha[fn] = "sha256:" + hashlib.sha256(raw).hexdigest(); (out / fn).write_bytes(raw)
    pbytes = max(sum(int(np.asarray(a).nbytes) for a in [*jax.tree_util.tree_leaves(m["physics"]), *jax.tree_util.tree_leaves(m["trust"])]) for m in model.members)
    if isinstance(spec, ComponentSpec):
        extra: dict[str, Any] = {"has_disc": bool(spec.disc_indices), "cont_indices": list(spec.cont_indices), "disc_indices": list(spec.disc_indices), "n_inputs": spec.n_inputs, "n_outputs": spec.n_outputs, "n_trust": spec.n_trust}
    elif isinstance(spec, PolicySpec):
        extra = {"d_theta": spec.d_theta, "d_obs": spec.d_obs, "d_ref": spec.d_ref, "d_u": spec.d_u, "d_y": spec.d_y, "d_h": model.audit_info["d_h"], "d_xi": spec.d_xi, "horizon": spec.horizon, "dt_s": spec.dt_s, "delay_steps": spec.delay_steps, "u_bounds": [list(b) for b in spec.u_bounds], "u_slew_max": list(spec.u_slew_max) if spec.u_slew_max is not None else None, "obs_noise_std": list(spec.obs_noise_std) if spec.obs_noise_std is not None else None}
    else:
        extra = {"d_theta": spec.d_theta, "d_obs0": spec.d_obs0, "d_u": spec.d_u, "d_y": spec.d_y, "d_z": model.audit_info["d_z"], "horizon": spec.horizon, "dt_s": spec.dt_s}
    if spec.ports: extra["ports"] = [dict(p) for p in spec.ports]
    manifest: dict[str, Any] = {
        "schema": "carbon.jax-v3.state.v1", "trainer": "jax_v3", "challenge_id": spec.challenge_id, "version": spec.version,
        "kind": spec.kind, "tier": spec.tier, "dtype": spec.dtype, "n_members": len(model.members),
        "param_bytes_per_member": pbytes, "param_bytes_max": spec.param_bytes_max,
        "param_phys_keys": [f"phys_{i}" for i in range(len(phys0))], "param_trust_keys": [f"trust_{i}" for i in range(len(trust0))],
        "kit_keys": kit_keys, "mu_shape": list(model.mu.shape), "sd_shape": list(model.sd.shape), "combine_shape": list(model.combine.shape),
        "kit_sha256": k_sha, "recipe_digest": r_dig, "graph_files": sorted(model.graph_docs), "graph_sha256": g_sha, **model.input_meta, **extra,
    }
    mb = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
    arrays: dict[str, np.ndarray] = {"__manifest__": np.frombuffer(mb, np.uint8), "combine": np.asarray(model.combine, np.float64), "mu": np.asarray(model.mu, spec.np_dtype), "sd": np.asarray(model.sd, spec.np_dtype)}
    for k in kit_keys: arrays[f"kit_{k}"] = np.asarray(spec.kit_tensors[k])
    for mi, m in enumerate(model.members):
        for i, a in enumerate(jax.tree_util.tree_leaves(m["physics"])): arrays[f"member{mi:06d}_phys_{i}"] = np.asarray(a)
        for i, a in enumerate(jax.tree_util.tree_leaves(m["trust"])): arrays[f"member{mi:06d}_trust_{i}"] = np.asarray(a)
    for fn, raw in g_bytes.items(): arrays[Path(fn).stem] = np.frombuffer(raw, np.uint8)
    sp = out / "v3_state.npz"; np.savez(sp, **arrays); s_sha = "sha256:" + hashlib.sha256(sp.read_bytes()).hexdigest()
    cm = {**manifest, "state_sha256": s_sha}
    (out / "v3_crown_manifest.json").write_text(json.dumps(cm, indent=2, sort_keys=True) + "\n", "utf-8")
    if public_receipt is not None:
        (out / "public_receipt.json").write_text(json.dumps({**public_receipt, "recipe_digest": r_dig, "state_sha256": s_sha}, indent=2, sort_keys=True) + "\n", "utf-8")
    (out / "SHA256SUMS").write_text("".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in sorted(out.iterdir()) if p.is_file() and p.name != "SHA256SUMS"), "utf-8")
    return cm


def load_v3_state(state_dir: Path | str) -> dict[str, Any]:
    with np.load(Path(state_dir) / "v3_state.npz", allow_pickle=False) as arc:
        return {"manifest": json.loads(arc["__manifest__"].tobytes().decode("utf-8")), "arrays": {k: arc[k].copy() for k in arc.files if k != "__manifest__"}}
