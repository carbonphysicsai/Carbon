"""Single-file sealed_exam_v3.npz F1 scorer, seal-pack builder, and fail-closed KOTH grader."""
from __future__ import annotations

import hashlib
import json
import math
import shutil
from pathlib import Path
from typing import Any

import numpy as np

from . import contract_v3 as _c
from .auditor_v3 import audit_model
from .contract_v3 import ComponentSpec, ContractV3Refused, PolicySpec, V3Spec
from .trainer_v3 import fill_only, save_v3_state, train_v3

F1_H_MIN, F1_H_LO, F1_FLOOR_U, F1_CELL_LOW, GATE_TIE_RTOL = 2.25, 2.0, 0.03, -1.0, 1e-9
STRATA_NAMES = ("hard", "limit", "transfer")

def _traj_keys(spec: V3Spec) -> tuple[str, ...]:
    return ("theta", "obs_0", "ref_seq") if isinstance(spec, PolicySpec) else ("theta", "obs_0", "u_seq")

def _wrap_traj(spec: V3Spec, arrs: tuple[Any, ...]) -> Any:
    return (*_c.PolicyInputs(*arrs[:3]), *arrs[3:]) if (isinstance(spec, PolicySpec) and len(arrs) > 3) else (_c.PolicyInputs(*arrs) if isinstance(spec, PolicySpec) else arrs)

def _extract_xy(rec: dict[str, Any], spec: V3Spec) -> tuple[Any, np.ndarray]:
    if isinstance(spec, PolicySpec):
        inp = rec["inputs"]; base = tuple(np.asarray(inp[k], spec.np_dtype) for k in ("theta", "obs_0", "ref_seq"))
        extra = (np.asarray(inp["xi"], spec.np_dtype) if "xi" in inp else np.zeros((spec.d_xi,), spec.np_dtype),) if spec.d_xi > 0 else ()
        return (*base, *extra), np.asarray(rec["outputs"], spec.np_dtype)
    if isinstance(spec, _c.StateSpaceSpec):
        inp = rec["inputs"]
        return tuple(np.asarray(inp[k], spec.np_dtype) for k in ("theta", "obs_0", "u_seq")), np.asarray(rec["outputs"], spec.np_dtype)
    if spec.record_extractor is not None: return spec.record_extractor(rec)
    inp, out = rec["inputs"], rec["outputs"]
    return np.asarray(inp if isinstance(inp, list) else list(inp.values()), dtype=spec.np_dtype), np.asarray(out if isinstance(out, list) else list(out.values()), dtype=spec.np_dtype)

def _slice_x(x: Any, idx: np.ndarray) -> Any:
    if isinstance(x, _c.PolicyInputs): return _c.PolicyInputs(*(a[idx] for a in x))
    return tuple(a[idx] for a in x) if isinstance(x, tuple) else x[idx]

def load_records_jsonl(path: Path | str, spec: V3Spec) -> dict[str, Any]:
    xs, ys, strata, classes = [], [], [], []
    smap = {name: i for i, name in enumerate(STRATA_NAMES)}
    with Path(path).open("r", encoding="utf-8") as fh:
        for line in fh:
            if not line.strip(): continue
            rec = json.loads(line); x, y = _extract_xy(rec, spec); xs.append(x); ys.append(y)
            st_idx = smap.get(str(rec.get("stratum") or rec.get("kind") or "hard").lower(), 0)
            strata.append(st_idx); classes.append(str(rec.get("class") or rec.get("cell_class") or STRATA_NAMES[st_idx]))
    x_out: Any = _wrap_traj(spec, tuple(np.stack([x[k] for x in xs], 0) for k in range(len(xs[0])))) if not isinstance(spec, ComponentSpec) else np.stack(xs, 0)
    return {"x": x_out, "y": np.stack(ys, 0), "strata": np.asarray(strata, np.int32), "classes": classes}

def _compute_error_u(spec: V3Spec, pred_y: np.ndarray, true_y: np.ndarray, u_scales: np.ndarray, x_inputs: Any = None) -> tuple[np.ndarray, np.ndarray]:
    if isinstance(spec, PolicySpec) and spec.score_fn is not None:
        out = spec.score_fn(spec, pred_y, true_y, u_scales, x_inputs)
        return out if (isinstance(out, tuple) and len(out) == 2) else (np.asarray(out, np.float64), np.ones_like(out, dtype=bool))
    if not isinstance(spec, ComponentSpec) or spec.score_transform is None:
        err = (np.mean(np.abs(pred_y - true_y), axis=1) if pred_y.ndim == 3 else np.abs(pred_y - true_y)) / u_scales[None, :]
        return err, np.ones_like(err, dtype=bool)
    p_t, t_t = spec.score_transform(pred_y), spec.score_transform(true_y)
    err = np.abs(np.asarray(p_t["scalars"], np.float64) - np.asarray(t_t["scalars"], np.float64)) / u_scales[None, :]
    valid = np.ones_like(err, dtype=bool)
    if "ke_wave" in p_t and "ke_wave" in t_t:
        ke_rms, names = np.sqrt(np.mean((p_t["ke_wave"] - t_t["ke_wave"]) ** 2, axis=-1)), p_t["names"]
        for cname in ("back_emf_open_circuit", "ke_ll_loaded"):
            if cname in names: err[:, names.index(cname)] = ke_rms / u_scales[names.index(cname)]
        if x_inputs is not None and "back_emf_open_circuit" in names and "ke_ll_loaded" in names:
            oc, ld = names.index("back_emf_open_circuit"), names.index("ke_ll_loaded")
            valid[:, oc], valid[:, ld] = x_inputs[:, 6] <= 1e-9, x_inputs[:, 6] > 1e-9
    return err, valid

def seal_pack(
    spec: V3Spec, *, records_jsonl: Path | str, public_train_npz: Path | str, u_scales: np.ndarray | list[float],
    zero_panel_recipes: list[Any], out_dir: Path | str, in_range_jsonl: Path | str | None = None,
    in_range_fraction: float = 0.15, n_min: int = 12, h_min: float = F1_H_MIN, h_lo: float = F1_H_LO, floor_u: float = F1_FLOOR_U,
    in_range_p90_limit: float = 3.0, seed: int = 0, evaluation_pack_snapshot_dir: Path | str | None = None,
) -> dict[str, Any]:
    if not zero_panel_recipes: raise ContractV3Refused("v3_seal_requires_zero_panel")
    out, traj, tkeys = Path(out_dir), not isinstance(spec, ComponentSpec), _traj_keys(spec); out.mkdir(parents=True, exist_ok=True)
    with np.load(public_train_npz, allow_pickle=False) as arc:
        if traj:
            base_tr = tuple(np.asarray(arc[k], spec.np_dtype) for k in tkeys)
            tr_x: Any = _wrap_traj(spec, (*base_tr, np.asarray(arc["xi"], spec.np_dtype)) if "xi" in arc else base_tr)
        else: tr_x = np.asarray(arc["inputs"], spec.np_dtype)
        tr_y = np.asarray(arc["targets"] if "targets" in arc else arc["y_seq"], spec.np_dtype)
    rec = load_records_jsonl(records_jsonl, spec)
    if in_range_jsonl is not None:
        ir = load_records_jsonl(in_range_jsonl, spec)
        ir_x, ir_y, ir_cls, sc_x, sc_y, sc_st, sc_cls = ir["x"], ir["y"], ir["classes"], rec["x"], rec["y"], rec["strata"], rec["classes"]
    else:
        n_tot = len(rec["y"]); n_ir = max(1, round(n_tot * in_range_fraction))
        perm = np.random.default_rng(seed).permutation(n_tot); ii, si = perm[:n_ir], perm[n_ir:]
        ir_x, ir_y, ir_cls = _slice_x(rec["x"], ii), rec["y"][ii], [rec["classes"][i] for i in ii]
        sc_x, sc_y, sc_st, sc_cls = _slice_x(rec["x"], si), rec["y"][si], rec["strata"][si], [rec["classes"][i] for i in si]
    u_arr = np.asarray(u_scales, dtype=np.float64)
    if u_arr.ndim != 1 or np.any(~np.isfinite(u_arr)) or np.any(u_arr <= 0.0) or not (math.isfinite(floor_u) and floor_u > 0.0): raise ContractV3Refused("v3_invalid_u_scales")
    cls_to_id = {c: i for i, c in enumerate(sorted(set(sc_cls)))}
    sc_cid, ir_cid = np.asarray([cls_to_id[c] for c in sc_cls], np.int32), np.asarray([cls_to_id.get(c, -1) for c in ir_cls], np.int32)
    cells = [(st, cid, j) for st in sorted(set(sc_st.tolist())) for cid in sorted(set(sc_cid[sc_st == st].tolist())) for j in range(len(u_arr))]
    zp_errs, zp_digs = [], []
    for r_src in zero_panel_recipes:
        model = train_v3(spec, r_src, tr_x, tr_y, seed=seed, require_param_movement=False)
        try: audit_model(spec, model, tr_x)
        except ContractV3Refused as exc:
            if exc.code != "v3_grad_zero": raise
        pred_sc, _ = model.predict_batched(sc_x); err_u, valid = _compute_error_u(spec, pred_sc, sc_y, u_arr, sc_x)
        ce = np.full(len(cells), np.nan, np.float64)
        for ci, (st, cid, j) in enumerate(cells):
            m = (sc_st == st) & (sc_cid == cid) & valid[:, j]
            if np.any(m): ce[ci] = float(np.mean(np.maximum(err_u[m, j], floor_u)))
        zp_errs.append(ce); zp_digs.append(hashlib.sha256(ce.tobytes()).hexdigest()[:16])
    stack = np.stack(zp_errs, 0)
    anchors = np.where(np.any(np.isfinite(stack), 0), np.nanmin(np.where(np.isfinite(stack), stack, np.inf), 0), np.nan)
    counts = np.asarray([int(np.sum((sc_st == st) & (sc_cid == cid))) for st, cid, _ in cells], np.int32)
    admitted = (counts >= n_min) & np.isfinite(anchors) & (anchors >= h_min)
    if not np.any(admitted): raise ContractV3Refused("v3_no_admitted_cells", f"max_anchor={np.nanmax(anchors):.3f}")
    npz_p = out / "sealed_exam_v3.npz"
    skeys = (*tkeys, "xi") if (traj and len(ir_x) == 4) else tkeys
    x_dict = {f"{p}_{k}": a for p, x in (("in_range", ir_x), ("scored", sc_x)) for k, a in zip(skeys, x)} if traj else {"in_range_x": ir_x, "scored_x": sc_x}
    np.savez(npz_p, **x_dict, in_range_y=ir_y, in_range_classes=ir_cid, scored_y=sc_y, scored_strata=sc_st, scored_classes=sc_cid, u_scales=u_arr, zero_anchors=anchors, admitted_mask=admitted, cell_strata=np.asarray([c[0] for c in cells], np.int32), cell_classes=np.asarray([c[1] for c in cells], np.int32), cell_outputs=np.asarray([c[2] for c in cells], np.int32), cell_counts=counts)
    npz_sha = "sha256:" + hashlib.sha256(npz_p.read_bytes()).hexdigest()
    man = {"schema": "carbon.jax-v3.sealed-pack.v1", "challenge_id": spec.challenge_id, "version": spec.version, "f1_h_min": h_min, "f1_h_lo": h_lo, "floor_u": float(floor_u), "cell_error": "arithmetic", "cell_low": F1_CELL_LOW, "n_min": n_min, "in_range_p90_limit": in_range_p90_limit, "n_in_range": len(ir_y), "n_scored": len(sc_y), "n_cells": len(cells), "n_admitted_cells": int(np.sum(admitted)), "sealed_npz_sha256": npz_sha, "zero_panel_summary": {"members": len(zero_panel_recipes), "panel_max_score": 0.0, "digests": zp_digs}}
    mp = out / "sealed_manifest_v3.json"; mp.write_text(json.dumps(man, indent=2, sort_keys=True) + "\n", "utf-8")
    res = {"sealed_npz_sha256": npz_sha, "sealed_manifest_sha256": "sha256:" + hashlib.sha256(mp.read_bytes()).hexdigest(), "n_cells": len(cells), "n_admitted_cells": int(np.sum(admitted))}
    if evaluation_pack_snapshot_dir is not None:
        priv = Path(evaluation_pack_snapshot_dir) / "private"; priv.mkdir(parents=True, exist_ok=True)
        shutil.copy2(npz_p, priv / "sealed_exam_v3.npz"); shutil.copy2(mp, priv / "sealed_manifest_v3.json")
        cb_dict = {k: np.concatenate([a, b], 0) for k, a, b in zip(tkeys, ir_x[:3], sc_x[:3])} if traj else {"inputs": np.concatenate([ir_x, sc_x], 0)}
        cb = priv / "case_bank.npz"; np.savez(cb, **cb_dict); res["case_bank_sha256"] = "sha256:" + hashlib.sha256(cb.read_bytes()).hexdigest()
    return res

def grade_arrays(spec: V3Spec, all_pred: np.ndarray, all_sig: np.ndarray, pack_dir: Path | str, *, sigma_floor: np.ndarray | float = 0.0, auditor_ok: bool = True, auditor_err: str | None = None, auditor_summary: dict[str, Any] | None = None) -> dict[str, Any]:
    pack, traj, tkeys = Path(pack_dir), not isinstance(spec, ComponentSpec), _traj_keys(spec); man = json.loads((pack / "sealed_manifest_v3.json").read_text("utf-8"))
    with np.load(pack / "sealed_exam_v3.npz", allow_pickle=False) as arc:
        ir_y, sc_y, sc_st, sc_cls, u_arr, anchors, admitted, c_st, c_cls, c_out = (arc[k] for k in ("in_range_y", "scored_y", "scored_strata", "scored_classes", "u_scales", "zero_anchors", "admitted_mask", "cell_strata", "cell_classes", "cell_outputs"))
        skeys = (*tkeys, "xi") if (traj and "in_range_xi" in arc.files) else tkeys
        ir_x: Any = _wrap_traj(spec, tuple(arc[f"in_range_{k}"] for k in skeys)) if traj else arc["in_range_x"]
        sc_x: Any = _wrap_traj(spec, tuple(arc[f"scored_{k}"] for k in skeys)) if traj else arc["scored_x"]
    n_ir = len(ir_y); ir_pred, sc_pred, ir_sig, sc_sig = all_pred[:n_ir], all_pred[n_ir:], all_sig[:n_ir], all_sig[n_ir:]
    ir_err, ir_valid = _compute_error_u(spec, ir_pred, ir_y, u_arr, ir_x)
    p90_lim = float(man["in_range_p90_limit"]); p90_vals, ir_pass = [], bool(np.all(np.isfinite(ir_pred)) and np.all(np.isfinite(sc_pred)))
    for j in range(len(u_arr)):
        cv = ir_err[ir_valid[:, j], j]; p90 = float(np.percentile(cv, 90)) if len(cv) else 0.0; p90_vals.append(p90)
        if len(cv) and (not math.isfinite(p90) or p90 > p90_lim * (1.0 + GATE_TIE_RTOL)): ir_pass = False
    sc_err, sc_valid = _compute_error_u(spec, sc_pred, sc_y, u_arr, sc_x); fl_u = float(man.get("floor_u", F1_FLOOR_U))
    ow = getattr(spec, "output_weights", None); strata_scores: dict[int, list[tuple[float, float]]] = {}
    for ci in np.flatnonzero(admitted):
        st, cl, j = int(c_st[ci]), int(c_cls[ci]), int(c_out[ci]); m = (sc_st == st) & (sc_cls == cl) & sc_valid[:, j]
        if np.any(m):
            ce, anc = float(np.mean(np.maximum(sc_err[m, j], fl_u))), float(anchors[ci])
            wj = float(ow[j]) if (ow is not None and j < len(ow)) else 1.0
            strata_scores.setdefault(st, []).append((wj, float(np.clip(math.log(anc / ce) / math.log(anc / fl_u), F1_CELL_LOW, 1.0))))
    s_means = {STRATA_NAMES[k]: float(sum(w * s for w, s in v) / max(sum(w for w, _ in v), 1e-12)) for k, v in sorted(strata_scores.items())}
    tot_raw = float(np.mean(list(s_means.values()))) if s_means else -1.0; tot_score = max(0.0, tot_raw) if math.isfinite(tot_raw) else 0.0
    if isinstance(spec, ComponentSpec) and spec.trust_derive is not None:
        import jax, jax.numpy as jnp
        td_fn = jax.jit(jax.vmap(spec.trust_derive))
        res_ir = np.abs(np.asarray(td_fn(jnp.asarray(ir_pred)), np.float64) - np.asarray(td_fn(jnp.asarray(ir_y)), np.float64))
        res_sc = np.abs(np.asarray(td_fn(jnp.asarray(sc_pred)), np.float64) - np.asarray(td_fn(jnp.asarray(sc_y)), np.float64))
        t_all = np.asarray(td_fn(jnp.asarray(np.concatenate([ir_y, sc_y], 0))), np.float64)
    else:
        res_ir, res_sc, t_all = np.abs(ir_pred - ir_y), np.abs(sc_pred - sc_y), np.asarray(np.concatenate([ir_y, sc_y], 0), np.float64)
    sf_np = np.asarray(sigma_floor, np.float64) + 1e-6; sig_ir, sig_sc = np.maximum(ir_sig, sf_np), np.maximum(sc_sig, sf_np)
    nll_rep = float(np.mean(0.5 * ((res_ir / sig_ir) ** 2 + 2.0 * np.log(sig_ir))))
    act = np.ones((t_all.shape[-1],), dtype=bool) if isinstance(spec, PolicySpec) else ~fill_only(t_all.reshape(-1, t_all.shape[-1]))
    u_tr = u_arr if len(u_arr) == sig_ir.shape[-1] else np.maximum(np.std(t_all.reshape(-1, t_all.shape[-1]), axis=0), 1e-6)
    med_z = float(np.median(res_ir[..., act] / sig_ir[..., act])) if np.any(act) else 1.0
    p90_su = float(np.percentile(sig_ir[..., act] / u_tr[act], 90)) if np.any(act) else 0.0
    med_z_ood = float(np.median(res_sc[..., act] / sig_sc[..., act])) if (np.any(act) and len(res_sc)) else 1.0
    p90_su_ood = float(np.percentile(sig_sc[..., act] / u_tr[act], 90)) if (np.any(act) and len(res_sc)) else 0.0
    self_trust_valid = bool(np.all(np.isfinite(all_sig)) and np.all(all_sig > 0.0) and (0.25 <= med_z <= 4.0) and (p90_su <= 15.0) and (0.15 <= med_z_ood <= 12.0) and (p90_su_ood <= 25.0))
    strata_floor_passed = bool(s_means and min(s_means.values()) >= -0.35)
    koth = bool(auditor_ok and ir_pass and self_trust_valid and strata_floor_passed)
    return {
        "schema": "carbon.jax-v3.public-receipt.v1", "challenge_id": spec.challenge_id, "version": spec.version, "kind": spec.kind, "trainer": "jax_v3",
        "koth_admitted": koth, "total_score": tot_score if koth else 0.0, "total_raw": tot_raw, "strata_means": s_means, "in_range_passed": ir_pass,
        "self_trust_valid": self_trust_valid, "trust_med_z": med_z, "trust_p90_u": p90_su, "trust_med_z_ood": med_z_ood, "trust_p90_u_ood": p90_su_ood,
        "strata_floor_passed": strata_floor_passed, "in_range_max_p90": max(p90_vals, default=0.0), "nll_report": nll_rep, "auditor_error": auditor_err, "auditor_summary": auditor_summary or {},
    }

def grade_submission(spec: V3Spec, model: Any, sealed_pack_dir: Path | str, *, train_inputs: Any, out_dir: Path | str | None = None) -> dict[str, Any]:
    pack, traj, tkeys = Path(sealed_pack_dir), not isinstance(spec, ComponentSpec), _traj_keys(spec); auditor_ok, auditor_err = True, None
    try: auditor_summary = audit_model(spec, model, train_inputs)
    except ContractV3Refused as exc: auditor_ok, auditor_err, auditor_summary = False, exc.code, {"physics_laws": f"FAILED:{exc.code}"}
    with np.load(pack / "sealed_exam_v3.npz", allow_pickle=False) as arc:
        skeys = (*tkeys, "xi") if (traj and "in_range_xi" in arc.files) else tkeys
        all_x: Any = _wrap_traj(spec, tuple(np.concatenate([arc[f"in_range_{k}"], arc[f"scored_{k}"]], 0) for k in skeys)) if traj else np.concatenate([arc["in_range_x"], arc["scored_x"]], 0)
    all_pred, all_sig = model.predict_batched(all_x)
    receipt = grade_arrays(spec, all_pred, all_sig, pack, sigma_floor=model.sigma_floor, auditor_ok=auditor_ok, auditor_err=auditor_err, auditor_summary=auditor_summary)
    if out_dir is not None: save_v3_state(model, out_dir, public_receipt=receipt)
    return receipt
