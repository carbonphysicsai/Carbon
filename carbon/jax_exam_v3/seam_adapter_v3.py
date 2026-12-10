"""Per-recipe Carbon-JAX v3 seam adapter with zero hardcoded challenges and persistent XLA cache."""

from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import io
import json
import os
import tempfile
import threading
from collections import OrderedDict
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np

from . import contract_v3 as _c
from .auditor_v3 import audit_model
from .contract_v3 import ComponentSpec, ContractV3Refused, PolicySpec, load_recipe
from .registry_v3 import serves_v3, spec_for
from .trainer_v3 import save_v3_state, train_v3

_ROOT, _PREDICT_LOCK, _PREDICT_CACHE = (
    Path(__file__).resolve().parents[2],
    threading.Lock(),
    OrderedDict(),
)
_RECIPE_LOCK, _RECIPE_CACHE = threading.Lock(), OrderedDict()


@contextlib.contextmanager
def _exclusive_audit_lock(ex: bool = True):
    lp = os.environ.get("CARBON_V3_AUDIT_LOCK_FILE", "").strip()
    if not lp:
        yield
        return
    try:
        import fcntl
    except ImportError:
        yield
        return
    gf, mf = os.open(lp + ".gate", os.O_CREAT | os.O_RDWR, 0o600), os.open(
        lp, os.O_CREAT | os.O_RDWR, 0o600
    )
    try:
        fcntl.flock(gf, fcntl.LOCK_EX)
        fcntl.flock(mf, fcntl.LOCK_EX if ex else fcntl.LOCK_SH)
        if not ex:
            fcntl.flock(gf, fcntl.LOCK_UN)
            os.close(gf)
            gf = -1
        yield
    finally:
        for fd in (mf, gf):
            if fd >= 0:
                with contextlib.suppress(OSError):
                    fcntl.flock(fd, fcntl.LOCK_UN)
                with contextlib.suppress(OSError):
                    os.close(fd)


def _cached_load_l4_recipe(l4_docs: dict[str, dict[str, Any]]):
    rk = _c.compute_recipe_digest(l4_docs)
    with _RECIPE_LOCK:
        if (rec := _RECIPE_CACHE.get(rk)) is not None:
            _RECIPE_CACHE.move_to_end(rk)
            return dataclasses.replace(rec, config=dict(rec.config))
    rec = load_recipe(l4_docs)
    with _RECIPE_LOCK:
        _RECIPE_CACHE[rk] = rec
        if len(_RECIPE_CACHE) > 24:
            _RECIPE_CACHE.popitem(last=False)
    return dataclasses.replace(rec, config=dict(rec.config))


def v3_door_source_identity(
    challenge_id: str, version: str, *, spec_dirs: list[Path | str] | None = None
) -> str:
    h, seen = hashlib.sha256(), set()
    for py in sorted((_ROOT / "carbon" / "jax_exam_v3").glob("*.py")):
        rel = py.relative_to(_ROOT).as_posix()
        seen.add(rel)
        h.update(rel.encode() + b"\0" + py.read_bytes() + b"\0")
    for d in ([Path(x) for x in spec_dirs] if spec_dirs else [_ROOT / "kits"]):
        for ep in (
            [d / "exam_v3.json"]
            if (d / "exam_v3.json").is_file()
            else sorted(d.glob("*/exam_v3.json"))
        ):
            raw = ep.read_bytes()
            obj = json.loads(raw.decode("utf-8"))
            if (
                obj.get("challenge_id") == challenge_id
                and obj.get("version") == version
            ):
                h.update(
                    (
                        ep.relative_to(_ROOT).as_posix()
                        if ep.is_relative_to(_ROOT)
                        else ep.name
                    ).encode()
                    + b"\0"
                    + raw
                    + b"\0"
                )
                for ref in sorted((obj.get("plugins") or {}).values()):
                    pf = (
                        _ROOT / (ref.split(":", 1)[0].replace(".", "/") + ".py")
                        if isinstance(ref, str) and ":" in ref
                        else None
                    )
                    if (
                        pf
                        and pf.is_file()
                        and (pr := pf.relative_to(_ROOT).as_posix()) not in seen
                    ):
                        seen.add(pr)
                        h.update(pr.encode() + b"\0" + pf.read_bytes() + b"\0")
                return "sha256:" + h.hexdigest()
    raise ContractV3Refused("v3_unknown_exam", f"{challenge_id}@{version}")


def is_v3_recipe(challenge_id: str, version: str, recipe: Any) -> bool:
    d = recipe.to_dict() if hasattr(recipe, "to_dict") else recipe
    return bool(
        isinstance(d, Mapping)
        and serves_v3(challenge_id, version)
        and (
            d.get("procedure", {}).get("configuration", {}).get("trainer") == "jax_v3"
            or d.get("output", {}).get("format") == "carbon.jax-v3.state.v1"
        )
    )


def build_audit_and_infer_v3(
    challenge_id: str,
    version: str,
    cfg: Mapping[str, Any],
    documents: Mapping[str, bytes],
    manifest_bytes: bytes,
    *,
    train_inputs: np.ndarray,
    train_targets: np.ndarray,
    infer_inputs: Any,
    seed: int = 0,
    extra_manifest: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    from carbon.level4.graph import GraphRefused

    spec, doc_map = spec_for(challenge_id, version), json.loads(
        manifest_bytes.decode("utf-8")
    ).get("documents", {})
    l4_docs = {
        f"{k}_graph.json": json.loads(documents[dig].decode("utf-8"))
        for k, dig in doc_map.items()
        if k in ("forward", "init_state", "step", "init_policy", "act")
        and dig in documents
    }
    sf = np.asarray(
        spec.sigma_floor if spec.sigma_floor is not None else 0.0, np.float64
    )
    try:
        with _c.enable_x64(spec.dtype == "float64"):
            with _exclusive_audit_lock(False):
                model = train_v3(
                    spec,
                    _cached_load_l4_recipe(l4_docs),
                    train_inputs,
                    train_targets,
                    seed=seed,
                    config_override=dict(cfg),
                    sigma_floor=sf,
                )
            audit = audit_model(
                spec, model, train_inputs, timing_lock=_exclusive_audit_lock
            )
            with _exclusive_audit_lock(False):
                preds, sigs = model.predict_batched(infer_inputs)
            if not (np.all(np.isfinite(preds)) and np.all(np.isfinite(sigs))):
                raise ContractV3Refused("v3_nonfinite_output", "nonfinite_predictions")
    except GraphRefused as exc:
        raise ContractV3Refused("v3_graph_op_not_allowlisted", str(exc)) from exc
    with tempfile.TemporaryDirectory() as td:
        save_v3_state(model, td)
        raw_state = (Path(td) / "v3_state.npz").read_bytes()
    if extra_manifest:
        with np.load(io.BytesIO(raw_state), allow_pickle=False) as arc:
            arrs = {k: arc[k].copy() for k in arc.files}
        arrs["__manifest__"] = np.frombuffer(
            json.dumps(
                {
                    **json.loads(arrs["__manifest__"].tobytes().decode("utf-8")),
                    **extra_manifest,
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8"),
            np.uint8,
        )
        buf = io.BytesIO()
        np.savez(buf, **arrs)
        raw_state = buf.getvalue()
    return {
        "spec": spec,
        "model": model,
        "audit": audit,
        "predictions": preds,
        "sigma": sigs,
        "state_bytes": raw_state,
        "door_source_identity": v3_door_source_identity(challenge_id, version),
    }


def predict_v3_state(
    state_bytes: bytes, inputs: Any, *, state_digest: str | None = None
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    import jax
    import jax.numpy as jnp

    key = state_digest or ("sha256:" + hashlib.sha256(state_bytes).hexdigest())
    with _PREDICT_LOCK:
        if (cached := _PREDICT_CACHE.get(key)) is not None:
            _PREDICT_CACHE.move_to_end(key)
    if cached is None:
        with np.load(io.BytesIO(state_bytes), allow_pickle=False) as arc:
            man = json.loads(arc["__manifest__"].tobytes().decode("utf-8"))
            spec = spec_for(man["challenge_id"], man["version"])
            recipe = load_recipe(
                {
                    fn: json.loads(arc[Path(fn).stem].tobytes().decode("utf-8"))
                    for fn in man["graph_files"]
                }
            )
            with _c.enable_x64(spec.dtype == "float64"):
                combine, kit_jax = jnp.asarray(arc["combine"]), {
                    k: jnp.asarray(arc[f"kit_{k}"]) for k in man["kit_keys"]
                }
                members = [
                    {
                        "physics": [
                            jnp.asarray(arc[f"member{mi:06d}_{pk}"])
                            for pk in man["param_phys_keys"]
                        ],
                        "trust": [
                            jnp.asarray(arc[f"member{mi:06d}_{tk}"])
                            for tk in man["param_trust_keys"]
                        ],
                    }
                    for mi in range(int(man["n_members"]))
                ]

        def _ep(m, t, o, us):
            def _st(z, u):
                zn, yt, ls = recipe.step(m, z, u, t, kit_jax)
                return zn, (yt, ls)

            return jax.lax.scan(_st, recipe.init_state(m, t, o, kit_jax), us)[1]

        def _agg(res, axes):
            return jnp.sum(
                jnp.stack([x[0] for x in res], 0) * combine[axes], 0
            ), jnp.mean(
                jnp.exp(jnp.clip(jnp.stack([x[1] for x in res], 0), -12.0, 8.0)), 0
            )

        if isinstance(spec, ComponentSpec):
            fn = jax.jit(
                lambda xc, xd: _agg(
                    [
                        jax.vmap(lambda a, b, m=m: recipe.forward(m, a, b, kit_jax))(
                            xc, xd
                        )
                        for m in members
                    ],
                    (slice(None), None, slice(None)),
                )
            )
        elif isinstance(spec, PolicySpec):
            fn = jax.jit(
                lambda th, ob, rfs, xi: _agg(
                    [
                        _c.rollout_policy_closed_loop(
                            spec, recipe, m, th, ob, rfs, xi, kit_jax
                        )[:2]
                        for m in members
                    ],
                    (slice(None), None, None, slice(None)),
                )
            )
        else:
            fn = jax.jit(
                lambda th, ob, us: _agg(
                    [
                        jax.vmap(lambda t, o, u, m=m: _ep(m, t, o, u))(th, ob, us)
                        for m in members
                    ],
                    (slice(None), None, None, slice(None)),
                )
            )
        cached = (man, spec, fn)
        with _PREDICT_LOCK:
            _PREDICT_CACHE[key] = cached
            if len(_PREDICT_CACHE) > 32:
                _PREDICT_CACHE.popitem(last=False)
    man, spec, fn = cached
    with _c.enable_x64(spec.dtype == "float64"):
        if isinstance(spec, ComponentSpec):
            xa = np.asarray(inputs, dtype=spec.np_dtype)
            yp, sig = fn(
                jnp.asarray(xa[:, list(spec.cont_indices)], dtype=spec.jnp_dtype),
                (
                    jnp.asarray(xa[:, list(spec.disc_indices)], dtype=jnp.int32)
                    if spec.disc_indices
                    else jnp.zeros((len(xa), 0), dtype=jnp.int32)
                ),
            )
        elif isinstance(spec, PolicySpec):
            arrs = [jnp.asarray(a, dtype=spec.jnp_dtype) for a in inputs]
            yp, sig = fn(
                *arrs[:3],
                (
                    arrs[3]
                    if len(arrs) > 3
                    else jnp.zeros((len(arrs[0]), spec.d_xi), dtype=spec.jnp_dtype)
                ),
            )
        else:
            yp, sig = fn(*(jnp.asarray(a, dtype=spec.jnp_dtype) for a in inputs))
        return np.asarray(yp, dtype=np.float64), np.asarray(sig, dtype=np.float64), man
