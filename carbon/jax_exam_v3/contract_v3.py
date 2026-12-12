"""Unbatched In<>Out contracts, <10 ms static jaxpr audit, and Level-4 JSON export."""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import json
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, NamedTuple

import jax
import jax.numpy as jnp
import numpy as np
from carbon.level4 import allowlist as allowlist_mod
from carbon.level4 import graph as l4_graph
from carbon.level4 import interpret as l4_interpret
from carbon.level4 import staging as l4_staging
from carbon.level4.tooling import lower_jax

TIER_PARAM_BYTES: dict[str, int] = {
    "component": 131_072,
    "embedded": 131_072,
    "server_cdu": 262_144,
}
(
    KIT_BYTES_MAX,
    FLOAT_CONST_BYTES_MAX,
    NON_FLOAT_CONST_BYTES_MAX,
    SCAN_LENGTH_MAX,
    LINALG_DIM_MAX,
) = (4096, 8_192, 256, 64, 32)
SLOP_OPS = frozenset(
    {
        "round",
        "floor",
        "ceil",
        "trunc",
        "sign",
        "argmax",
        "argmin",
        "argsort",
        "sort",
        "top_k",
        "searchsorted",
        "clamp_integer",
        "bitcast_convert_type",
        "shift_left",
        "shift_right_arithmetic",
        "shift_right_logical",
        "and",
        "or",
        "xor",
    }
)
CMP_OPS = frozenset({"lt", "le", "gt", "ge", "eq", "ne"})
BOOL_PROP_OPS = frozenset(
    {
        "not",
        "and",
        "or",
        "xor",
        "convert_element_type",
        "broadcast_in_dim",
        "reshape",
        "squeeze",
        "slice",
        "transpose",
        "concatenate",
        "reduce_and",
        "reduce_or",
    }
)
LINALG_OPS = frozenset(
    {
        "cholesky",
        "cholesky_update",
        "eigh",
        "geqrf",
        "lu",
        "ormqr",
        "qr",
        "svd",
        "triangular_solve",
        "tridiagonal_solve",
        "custom_linear_solve",
    }
)


@contextlib.contextmanager
def enable_x64(flag: bool = True):
    prev = bool(jax.config.jax_enable_x64)
    jax.config.update("jax_enable_x64", bool(flag))
    try:
        yield
    finally:
        jax.config.update("jax_enable_x64", prev)


if not hasattr(jax, "enable_x64"):
    jax.enable_x64 = enable_x64


class ContractV3Refused(ValueError):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(code if not detail else f"{code}: {detail}")
        self.code, self.detail = code, detail


@dataclass(frozen=True)
class _BaseSpec:
    challenge_id: str
    version: str
    tier: Literal["component", "embedded", "server_cdu"]
    dtype: Literal["float32", "float64"]

    @property
    def param_bytes_max(self) -> int:
        return TIER_PARAM_BYTES[self.tier]

    @property
    def np_dtype(self) -> np.dtype:
        return np.dtype(self.dtype)

    @property
    def jnp_dtype(self):
        return jnp.float64 if self.dtype == "float64" else jnp.float32


@dataclass(frozen=True)
class ComponentSpec(_BaseSpec):
    cont_indices: tuple[int, ...]
    disc_indices: tuple[int, ...]
    n_inputs: int
    n_outputs: int
    n_trust: int
    bounds: tuple[tuple[float, float], ...]
    kit_tensors: dict[str, np.ndarray] = field(default_factory=dict)
    trust_derive: Callable[[jax.Array], jax.Array] | None = None
    score_transform: Callable[[np.ndarray], dict[str, Any]] | None = None
    law_check: Callable[..., None] | None = None
    record_extractor: (
        Callable[[dict[str, Any]], tuple[np.ndarray, np.ndarray]] | None
    ) = None
    law_scales: tuple[float, ...] | None = None
    physics_law_id: str = "generic"
    latency_cpu_ms: float = 15.0
    status: str = "open"
    train_npz_path: str | None = None
    sigma_floor: tuple[float, ...] | None = None
    ports: tuple[dict[str, Any], ...] = ()
    output_weights: tuple[float, ...] | None = None
    kind: str = "component"
    max_nodes: int | None = None
    float_const_bytes_max: int = FLOAT_CONST_BYTES_MAX
    forbid_sub32_float_consts: bool = False
    oob_nan_margin: float = 0.0
    oob_positivity_floors: tuple[tuple[int, float], ...] = ()


@dataclass(frozen=True)
class StateSpaceSpec(_BaseSpec):
    d_theta: int
    d_obs0: int
    d_u: int
    d_y: int
    d_z_max: int = 64
    horizon: int = 50
    dt_s: float = 0.1
    latency_cpu_ms: float = 3.1
    theta_bounds: tuple[tuple[float, float], ...] = ()
    obs0_bounds: tuple[tuple[float, float], ...] = ()
    u_bounds: tuple[tuple[float, float], ...] = ()
    kit_tensors: dict[str, np.ndarray] = field(default_factory=dict)
    law_check: Callable[..., None] | None = None
    physics_law_id: str = "passive_decay"
    status: str = "open"
    train_npz_path: str | None = None
    sigma_floor: tuple[float, ...] | None = None
    theta_disc_indices: tuple[int, ...] = ()
    ports: tuple[dict[str, Any], ...] = ()
    kind: str = "state_space"
    max_nodes: int | None = None
    score_transform: Callable[[np.ndarray], dict[str, Any]] | None = None
    float_const_bytes_max: int = FLOAT_CONST_BYTES_MAX
    forbid_sub32_float_consts: bool = False
    oob_nan_margin: float = 0.0
    oob_positivity_floors: tuple[tuple[int, float], ...] = ()


class PolicyInputs(NamedTuple):
    theta: Any
    obs_0: Any
    ref_seq: Any


@dataclass(frozen=True)
class PolicySpec:
    challenge_id: str
    version: str
    d_theta: int
    d_obs: int
    d_ref: int
    d_u: int
    d_y: int
    d_h_max: int = 64
    horizon: int = 50
    dt_s: float = 0.05
    tier: str = "embedded"
    theta_bounds: tuple[tuple[float, float], ...] = ()
    theta_disc_indices: tuple[int, ...] = ()
    obs_0_bounds: tuple[tuple[float, float], ...] = ()
    ref_bounds: tuple[tuple[float, float], ...] = ()
    u_bounds: tuple[tuple[float, float], ...] = ()
    u_slew_max: tuple[float, ...] | None = None
    delay_steps: int = 1
    obs_noise_std: tuple[float, ...] | None = None
    d_xi: int = 0
    xi_bounds: tuple[tuple[float, float], ...] | None = None
    max_nodes: int = 256
    param_budget_bytes: int = 65536
    latency_budget_ms: float = 15.0
    dtype: str = "float64"
    kit_tensors: dict[str, np.ndarray] = field(default_factory=dict)
    sigma_floor: Any = None
    plant_step_fn: Callable[..., Any] | None = None
    law_check_fn: Callable[..., Any] | None = None
    score_fn: Callable[..., Any] | None = None
    ports: tuple[dict[str, Any], ...] = ()
    status: str = "open"
    train_npz_path: str | None = None
    kind: str = "policy"
    float_const_bytes_max: int = FLOAT_CONST_BYTES_MAX
    forbid_sub32_float_consts: bool = False
    oob_nan_margin: float = 0.0
    oob_positivity_floors: tuple[tuple[int, float], ...] = ()

    def __post_init__(self) -> None:
        if not (1 <= int(self.d_h_max) <= 64):
            raise ContractV3Refused("v3_invalid_d_h_max", f"{self.d_h_max}")
        if int(self.delay_steps) not in (0, 1):
            raise ContractV3Refused("v3_invalid_delay_steps", f"{self.delay_steps}")

    param_bytes_max = property(
        lambda s: min(int(s.param_budget_bytes), TIER_PARAM_BYTES[s.tier])
    )
    latency_cpu_ms = property(lambda s: float(s.latency_budget_ms))
    np_dtype = property(lambda s: np.dtype(s.dtype))
    jnp_dtype = property(lambda s: jnp.float64 if s.dtype == "float64" else jnp.float32)
    law_check = property(lambda s: s.law_check_fn)


V3Spec = ComponentSpec | StateSpaceSpec | PolicySpec


@dataclass
class V3Recipe:
    kind: str
    init: Callable[..., dict[str, Any]]
    forward: Callable[..., tuple[jax.Array, jax.Array]] | None = None
    init_state: Callable[..., jax.Array] | None = None
    step: Callable[..., tuple[jax.Array, jax.Array, jax.Array]] | None = None
    init_policy: Callable[..., jax.Array] | None = None
    act: Callable[..., tuple[jax.Array, jax.Array, jax.Array]] | None = None
    config: dict[str, Any] = field(default_factory=dict)
    graph_docs: dict[str, dict[str, Any]] | None = None
    source_label: str = "<memory>"


def compute_kit_sha256(kit_tensors: Mapping[str, np.ndarray]) -> str:
    h = hashlib.sha256()
    for key in sorted(kit_tensors):
        arr = np.ascontiguousarray(np.asarray(kit_tensors[key]))
        arr_le = arr.astype(arr.dtype.newbyteorder("<"), copy=False)
        h.update(
            json.dumps(
                [str(key), str(arr.dtype), list(arr.shape)], separators=(",", ":")
            ).encode("utf-8")
            + b"\0"
            + arr_le.tobytes(order="C")
            + b"\0"
        )
    return "sha256:" + h.hexdigest()


def compute_recipe_digest(graph_docs: Mapping[str, dict[str, Any]]) -> str:
    h = hashlib.sha256()
    for name in sorted(graph_docs):
        h.update(
            name.encode("utf-8") + b"\0" + l4_graph.dumps(graph_docs[name]) + b"\0"
        )
    return "sha256:" + h.hexdigest()


def build_kit_jax(kit_tensors: Mapping[str, np.ndarray]) -> dict[str, jax.Array]:
    return {k: jnp.asarray(v) for k, v in sorted(kit_tensors.items())}


def _recipe_from_l4_docs(
    docs: dict[str, dict[str, Any]], config: dict[str, Any], label: str
) -> V3Recipe:
    al = allowlist_mod.Allowlist(allowlist_mod.v8_bytes())

    def _make_init(doc):
        ents = doc["graphs"][doc["entry"]]["inputs"]
        ps, ts = [
            (e["shape"], e["dtype"])
            for e in ents
            if e["name"].startswith("params/phys/")
        ], [
            (e["shape"], e["dtype"])
            for e in ents
            if e["name"].startswith("params/trust/")
        ]

        def init_fn(key, _kit):
            keys = jax.random.split(key, max(1, len(ps) + len(ts)))
            return {
                "physics": [
                    0.05 * jax.random.normal(keys[j], s, dtype=getattr(jnp, d))
                    for j, (s, d) in enumerate(ps)
                ],
                "trust": [
                    (
                        jnp.full(s, -3.0, dtype=getattr(jnp, d))
                        if len(s) <= 1
                        else jnp.zeros(s, dtype=getattr(jnp, d))
                    )
                    for s, d in ts
                ],
            }

        return init_fn

    if "forward_graph.json" in docs:
        doc = docs["forward_graph.json"]
        fn, ents = l4_interpret.rebuild(doc, al), doc["graphs"][doc["entry"]]["inputs"]
        k_names, has_disc = [
            e["name"][4:] for e in ents if e["name"].startswith("kit/")
        ], any(e["name"] == "inputs/x_disc" for e in ents)
        fwd_fn = lambda params, x_cont, x_disc, kit: tuple(
            fn(
                *jax.tree_util.tree_leaves(params["physics"]),
                *jax.tree_util.tree_leaves(params["trust"]),
                x_cont,
                *([x_disc] if has_disc else ()),
                *(kit[k] for k in k_names),
            )
        )
        return V3Recipe(
            kind="component",
            init=_make_init(doc),
            forward=fwd_fn,
            config=config,
            graph_docs=docs,
            source_label=label,
        )
    for kind, g1, g2, kw1, kw2, n_step_args in (
        (
            "state_space",
            "init_state_graph.json",
            "step_graph.json",
            "init_state",
            "step",
            3,
        ),
        ("policy", "init_policy_graph.json", "act_graph.json", "init_policy", "act", 4),
    ):
        if g1 in docs and g2 in docs:
            d1, d2 = docs[g1], docs[g2]
            f1, f2 = l4_interpret.rebuild(d1, al), l4_interpret.rebuild(d2, al)
            k1, k2 = [
                e["name"][4:]
                for e in d1["graphs"][d1["entry"]]["inputs"]
                if e["name"].startswith("kit/")
            ], [
                e["name"][4:]
                for e in d2["graphs"][d2["entry"]]["inputs"]
                if e["name"].startswith("kit/")
            ]
            fn_init = lambda p, th, ob, kit, f1=f1, k1=k1: f1(
                *jax.tree_util.tree_leaves(p["physics"]),
                *jax.tree_util.tree_leaves(p["trust"]),
                th,
                ob,
                *(kit[k] for k in k1),
            )[0]
            fn_step = (
                (
                    lambda p, z, u, th, kit, f2=f2, k2=k2: tuple(
                        f2(
                            *jax.tree_util.tree_leaves(p["physics"]),
                            *jax.tree_util.tree_leaves(p["trust"]),
                            z,
                            u,
                            th,
                            *(kit[k] for k in k2),
                        )
                    )
                )
                if n_step_args == 3
                else (
                    lambda p, h, ob, rf, th, kit, f2=f2, k2=k2: tuple(
                        f2(
                            *jax.tree_util.tree_leaves(p["physics"]),
                            *jax.tree_util.tree_leaves(p["trust"]),
                            h,
                            ob,
                            rf,
                            th,
                            *(kit[k] for k in k2),
                        )
                    )
                )
            )
            return V3Recipe(
                kind=kind,
                init=_make_init(d2),
                config=config,
                graph_docs=docs,
                source_label=label,
                **{kw1: fn_init, kw2: fn_step},
            )
    raise ContractV3Refused("v3_recipe_malformed", label)


def load_recipe(source: Any) -> V3Recipe:
    if isinstance(source, V3Recipe):
        return source
    if isinstance(source, (str, Path)):
        p = Path(source)
        if p.is_dir():
            if (p / "recipe_v3.json").is_file():
                p = p / "recipe_v3.json"
            elif (p / "forward_graph.json").is_file():
                return _recipe_from_l4_docs(
                    {
                        "forward_graph.json": json.loads(
                            (p / "forward_graph.json").read_text("utf-8")
                        )
                    },
                    {},
                    str(p),
                )
            else:
                for g1, g2 in (
                    ("init_state_graph.json", "step_graph.json"),
                    ("init_policy_graph.json", "act_graph.json"),
                ):
                    if (p / g1).is_file() and (p / g2).is_file():
                        return _recipe_from_l4_docs(
                            {
                                k: json.loads((p / k).read_text("utf-8"))
                                for k in (g1, g2)
                            },
                            {},
                            str(p),
                        )
                raise ContractV3Refused("v3_recipe_not_found", str(p))
        if p.suffix == ".py":
            spec = importlib.util.spec_from_file_location(f"_v3_rec_{p.stem}", p)
            if spec is None or spec.loader is None:
                raise ContractV3Refused("v3_recipe_load_failed", str(p))
            mod = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = mod
            spec.loader.exec_module(mod)
            return load_recipe(mod)
        if p.suffix == ".json":
            raw = json.loads(p.read_text("utf-8"))
            if raw.get("schema") == l4_graph.SCHEMA:
                return _recipe_from_l4_docs({"forward_graph.json": raw}, {}, str(p))
            ep = raw.get("entrypoint")
            if not ep:
                raise ContractV3Refused("v3_recipe_missing_entrypoint", str(p))
            rec = load_recipe(p.parent / ep)
            rec.config = {
                **rec.config,
                **(raw.get("training") or raw.get("configuration") or {}),
            }
            return rec
    get = (
        source.get
        if isinstance(source, Mapping)
        else (lambda k, d=None: getattr(source, k, d))
    )
    if isinstance(source, Mapping) and (
        "forward_graph.json" in source
        or ("init_state_graph.json" in source and "step_graph.json" in source)
        or ("init_policy_graph.json" in source and "act_graph.json" in source)
    ):
        return _recipe_from_l4_docs(
            dict(source), dict(source.get("config", {})), "<dict>"
        )
    init_fn = get("init")
    cfg = dict(
        get("config") or get("CONFIG") or get("training") or get("TRAINING") or {}
    )
    lbl = "<dict>" if isinstance(source, Mapping) else str(get("__file__", "<module>"))
    if callable(init_fn) and callable(get("forward")):
        return V3Recipe(
            kind="component",
            init=init_fn,
            forward=get("forward"),
            config=cfg,
            source_label=lbl,
        )
    if callable(init_fn) and callable(get("init_state")) and callable(get("step")):
        return V3Recipe(
            kind="state_space",
            init=init_fn,
            init_state=get("init_state"),
            step=get("step"),
            config=cfg,
            source_label=lbl,
        )
    if callable(init_fn) and callable(get("init_policy")) and callable(get("act")):
        return V3Recipe(
            kind="policy",
            init=init_fn,
            init_policy=get("init_policy"),
            act=get("act"),
            config=cfg,
            source_label=lbl,
        )
    raise ContractV3Refused("v3_recipe_malformed")


def _prep_trace(spec: V3Spec, params: Mapping[str, Any]):
    if (
        not isinstance(params, Mapping)
        or "physics" not in params
        or "trust" not in params
    ):
        raise ContractV3Refused("v3_params_structure_invalid")
    pl, pd = jax.tree_util.tree_flatten(params["physics"])
    tl, td = jax.tree_util.tree_flatten(params["trust"])
    kit_jax = build_kit_jax(spec.kit_tensors)
    kit_keys = sorted(kit_jax)
    np_p, np_t, np_k = len(pl), len(tl), len(kit_keys)
    ps, ts = [jax.ShapeDtypeStruct(a.shape, a.dtype) for a in pl], [
        jax.ShapeDtypeStruct(a.shape, a.dtype) for a in tl
    ]
    ks = [jax.ShapeDtypeStruct(kit_jax[k].shape, kit_jax[k].dtype) for k in kit_keys]
    unflat = lambda a: (
        {
            "physics": jax.tree_util.tree_unflatten(pd, a[:np_p]),
            "trust": jax.tree_util.tree_unflatten(td, a[np_p : np_p + np_t]),
        },
        {n: v for n, v in zip(kit_keys, a[-np_k:] if np_k else ())},
    )
    return pl, tl, ps, ts, ks, kit_keys, unflat


def _const_arr_bytes(arr: np.ndarray, item_b: int) -> tuple[int, int]:
    dt = arr.dtype
    if jnp.issubdtype(dt, jnp.floating) or dt.name == "bfloat16":
        return int(arr.size) * max(int(dt.itemsize), item_b), 0
    return (
        (int(arr.size) * max(int(dt.itemsize), 2 * item_b), 0)
        if np.issubdtype(dt, np.complexfloating)
        else (0, int(arr.nbytes))
    )


def _l4_docs_const_bytes(
    docs: Mapping[str, Any] | None,
    item_b: int,
    forbid_sub32: bool = False,
    errors: list[str] | None = None,
) -> tuple[int, int]:
    cs = [
        c
        for doc in (docs or {}).values()
        for g in doc.get("graphs", {}).values()
        for c in g.get("constants", ())
    ]
    if forbid_sub32:
        for c in cs:
            ds = str(c.get("dtype", ""))
            for cond, code in (
                (ds in ("float16", "bfloat16"), "v3_disallowed_fp16_const"),
                (
                    ds.startswith(("float", "bfloat", "complex"))
                    and len(c.get("shape", ())) >= 2,
                    "v3_disallowed_2d_float_const",
                ),
            ):
                if cond:
                    if errors is None:
                        raise ContractV3Refused(code)
                    if code not in errors:
                        errors.append(code)
    fb = sum(
        max(
            int(c.get("bytes", 0)),
            int(np.prod(c.get("shape", ()), dtype=np.int64))
            * (2 * item_b if str(c.get("dtype", "")).startswith("complex") else item_b),
        )
        for c in cs
        if str(c.get("dtype", "")).startswith(("float", "bfloat", "complex"))
    )
    return fb, sum(
        int(c.get("bytes", 0))
        for c in cs
        if not str(c.get("dtype", "")).startswith(("float", "bfloat", "complex"))
    )


def _audit_closed_jaxpr(
    closed,
    cont_mask: list[bool],
    trust_mask: list[bool],
    seen: set[int],
    errors: list[str] | None = None,
    cmp_mask: list[bool] | None = None,
    item_b: int = 4,
    forbid_sub32: bool = False,
) -> tuple[list[bool], list[bool], int, int, list[bool]]:
    from jax.extend.core import ClosedJaxpr, Literal

    def _fail(code: str):
        if errors is None:
            raise ContractV3Refused(code)
        if code not in errors:
            errors.append(code)

    jaxpr, consts, fb, nfb = (
        (closed.jaxpr, closed.consts, 0, 0)
        if isinstance(closed, ClosedJaxpr)
        else (closed, (), 0, 0)
    )
    if id(jaxpr) not in seen:
        seen.add(id(jaxpr))
        all_lits = [
            inv.val
            for eq_l in jaxpr.eqns
            for inv in eq_l.invars
            if isinstance(inv, Literal)
        ]
        if forbid_sub32:
            for raw_c in [*consts, *all_lits]:
                arr_c = np.asarray(raw_c)
                dt_n = getattr(raw_c, "dtype", arr_c.dtype).name
                if dt_n in ("float16", "bfloat16"):
                    _fail("v3_disallowed_fp16_const")
                if (
                    jnp.issubdtype(arr_c.dtype, jnp.floating)
                    or dt_n.startswith(("float", "bfloat", "complex"))
                ) and arr_c.ndim >= 2:
                    _fail("v3_disallowed_2d_float_const")
        lits = [np.asarray(v) for v in all_lits if np.asarray(v).size > 1]
        pairs = [_const_arr_bytes(np.asarray(c), item_b) for c in [*consts, *lits]]
        fb, nfb = sum(p[0] for p in pairs), sum(p[1] for p in pairs)

    cv = {v for v, f in zip(jaxpr.invars, cont_mask, strict=True) if f}
    tv = {v for v, f in zip(jaxpr.invars, trust_mask, strict=True) if f}
    cmv = {
        v
        for v, f in zip(
            jaxpr.invars, cmp_mask or [False] * len(jaxpr.invars), strict=True
        )
        if f
    }
    has = lambda a, s: (not isinstance(a, Literal)) and (a in s)

    for eqn in jaxpr.eqns:
        op = eqn.primitive.name.replace("-", "_")
        ic, it, icmp = (
            [has(a, cv) for a in eqn.invars],
            [has(a, tv) for a in eqn.invars],
            [has(a, cmv) for a in eqn.invars],
        )
        ac, at, acmp = any(ic), any(it), any(icmp)
        if op == "scan" and int(eqn.params.get("length", 0)) > SCAN_LENGTH_MAX:
            _fail("v3_scan_length_exceeded")
        if op in LINALG_OPS and any(
            len(getattr(getattr(a, "aval", None), "shape", ())) >= 2
            and max(a.aval.shape[-2:]) > LINALG_DIM_MAX
            for a in eqn.invars
        ):
            _fail("v3_linalg_dim_exceeded")
        if ac and (
            op in SLOP_OPS
            or op == "clamp"
            or (op == "jit" and eqn.params.get("name") == "clip")
        ):
            _fail(f"v3_disallowed_op_{'clamp' if op in ('clamp', 'jit') else op}")
        if (
            ac
            and op == "convert_element_type"
            and not np.issubdtype(np.dtype(eqn.params["new_dtype"]), jnp.floating)
            and any(
                np.issubdtype(np.dtype(a.aval.dtype), jnp.floating)
                for a, f in zip(eqn.invars, ic)
                if f
            )
        ):
            _fail("v3_disallowed_op_convert_element_type")
        if (
            op == "convert_element_type"
            and not np.issubdtype(np.dtype(eqn.params["new_dtype"]), np.bool_)
            and any(
                f and np.issubdtype(np.dtype(a.aval.dtype), np.bool_)
                for a, f in zip(eqn.invars, icmp)
            )
        ):
            _fail("v3_disallowed_op_cmp_cast")
        if op == "select_n" and icmp[0]:
            _fail("v3_disallowed_op_cmp_select_n")
        if op == "cond" and icmp[0]:
            _fail("v3_disallowed_op_cmp_cond")

        oc, ot = [ac] * len(eqn.outvars), [at] * len(eqn.outvars)
        is_nan_self_ne = (
            op == "ne" and len(eqn.invars) == 2 and eqn.invars[0] is eqn.invars[1]
        )
        is_bool_sel = (
            op == "select_n"
            and acmp
            and any(
                np.issubdtype(np.dtype(o.aval.dtype), np.bool_) for o in eqn.outvars
            )
        )
        ocmp = (
            [ac and not is_nan_self_ne] * len(eqn.outvars)
            if op in CMP_OPS
            else (
                [acmp] * len(eqn.outvars)
                if (op in BOOL_PROP_OPS or is_bool_sel)
                else [False] * len(eqn.outvars)
            )
        )

        if (
            op in ("closed_call", "jit", "remat2", "pjit")
            and (eqn.params.get("call_jaxpr") or eqn.params.get("jaxpr")) is not None
        ):
            oc, ot, sf, snf, ocmp = _audit_closed_jaxpr(
                eqn.params.get("call_jaxpr") or eqn.params.get("jaxpr"),
                ic,
                it,
                seen,
                errors,
                icmp,
                item_b,
                forbid_sub32,
            )
            fb += sf
            nfb += snf
        elif op == "scan":
            sub, nc, ncarry = (
                eqn.params["jaxpr"],
                int(eqn.params["num_consts"]),
                int(eqn.params["num_carry"]),
            )
            cc, ct, ccmp = (
                list(ic[nc : nc + ncarry]),
                list(it[nc : nc + ncarry]),
                list(icmp[nc : nc + ncarry]),
            )
            for _ in range(max(2, ncarry + 1)):
                oc, ot, sf, snf, ocmp = _audit_closed_jaxpr(
                    sub,
                    [*ic[:nc], *cc, *ic[nc + ncarry :]],
                    [*it[:nc], *ct, *it[nc + ncarry :]],
                    seen,
                    errors,
                    [*icmp[:nc], *ccmp, *icmp[nc + ncarry :]],
                    item_b,
                    forbid_sub32,
                )
                fb += sf
                nfb += snf
                if oc[:ncarry] == cc and ot[:ncarry] == ct and ocmp[:ncarry] == ccmp:
                    break
                cc = [a or b for a, b in zip(cc, oc[:ncarry])]
                ct = [a or b for a, b in zip(ct, ot[:ncarry])]
                ccmp = [a or b for a, b in zip(ccmp, ocmp[:ncarry])]
        elif op == "cond":
            oc, ot = [ic[0]] * len(eqn.outvars), [it[0]] * len(eqn.outvars)
            for br in eqn.params["branches"]:
                bc, bt, sf, snf, _ = _audit_closed_jaxpr(
                    br, ic[1:], it[1:], seen, errors, icmp[1:], item_b, forbid_sub32
                )
                fb += sf
                nfb += snf
                oc = [a or b for a, b in zip(oc, bc)]
                ot = [a or b for a, b in zip(ot, bt)]
        elif op == "while":
            cj, bj, cn, bn = (
                eqn.params["cond_jaxpr"],
                eqn.params["body_jaxpr"],
                int(eqn.params["cond_nconsts"]),
                int(eqn.params["body_nconsts"]),
            )
            sc, st = list(ic[cn + bn :]), list(it[cn + bn :])
            for _ in range(max(2, len(sc) + 1)):
                cc, ct, sf1, snf1, _ = _audit_closed_jaxpr(
                    cj,
                    [*ic[:cn], *sc],
                    [*it[:cn], *st],
                    seen,
                    errors,
                    None,
                    item_b,
                    forbid_sub32,
                )
                bc, bt, sf2, snf2, _ = _audit_closed_jaxpr(
                    bj,
                    [*ic[cn : cn + bn], *sc],
                    [*it[cn : cn + bn], *st],
                    seen,
                    errors,
                    None,
                    item_b,
                    forbid_sub32,
                )
                fb += sf1 + sf2
                nfb += snf1 + snf2
                nsc, nst = [a or b or cc[0] for a, b in zip(sc, bc)], [
                    a or b or ct[0] for a, b in zip(st, bt)
                ]
                if nsc == sc and nst == st:
                    break
                sc, st = nsc, nst
            oc, ot = sc, st
        elif op in ("custom_jvp_call", "custom_vjp_call"):
            if eqn.params.get("call_jaxpr") is not None:
                oc, ot, sf, snf, ocmp = _audit_closed_jaxpr(
                    eqn.params["call_jaxpr"],
                    ic,
                    it,
                    seen,
                    errors,
                    icmp,
                    item_b,
                    forbid_sub32,
                )
                fb += sf
                nfb += snf
            for ek in ("jvp_jaxpr", "fwd_jaxpr", "bwd_jaxpr"):
                ex = eqn.params.get(ek)
                if ex is not None:
                    _, _, sf, snf, _ = _audit_closed_jaxpr(
                        ex,
                        [False] * len(ex.jaxpr.invars),
                        [False] * len(ex.jaxpr.invars),
                        seen,
                        errors,
                        None,
                        item_b,
                        forbid_sub32,
                    )
                    fb += sf
                    nfb += snf
        if op in ("reduce", "reduce_window", "custom_linear_solve"):
            subs = (
                [eqn.params.get("jaxpr")]
                if op != "custom_linear_solve"
                else (
                    [
                        eqn.params["jaxprs"].matvec,
                        eqn.params["jaxprs"].vecmat,
                        eqn.params["jaxprs"].solve,
                        eqn.params["jaxprs"].transpose_solve,
                    ]
                    if eqn.params.get("jaxprs") is not None
                    else []
                )
            )
            for sub in subs:
                if sub is not None:
                    _, _, sf, snf, _ = _audit_closed_jaxpr(
                        sub,
                        [ac] * len(sub.jaxpr.invars),
                        [at] * len(sub.jaxpr.invars),
                        seen,
                        errors,
                        None,
                        item_b,
                        forbid_sub32,
                    )
                    fb += sf
                    nfb += snf

        for v, fc, ft, fcmp in zip(eqn.outvars, oc, ot, ocmp, strict=True):
            if fc:
                cv.add(v)
            if ft:
                tv.add(v)
            if fcmp:
                cmv.add(v)
    return (
        [has(v, cv) for v in jaxpr.outvars],
        [has(v, tv) for v in jaxpr.outvars],
        fb,
        nfb,
        [has(v, cmv) for v in jaxpr.outvars],
    )


def _check_consts(
    fb: int,
    nfb: int,
    errors: list[str] | None = None,
    flim: int = FLOAT_CONST_BYTES_MAX,
) -> None:
    for val, lim, code in (
        (fb, flim, "v3_float_const_budget_exceeded"),
        (nfb, NON_FLOAT_CONST_BYTES_MAX, "v3_non_float_const_budget_exceeded"),
    ):
        if val > lim:
            if errors is None:
                raise ContractV3Refused(code, f"{val}>{lim}")
            if code not in errors:
                errors.append(code)


def _count_jaxpr_eqns(closed, seen: set[int]) -> int:
    jaxpr = closed.jaxpr if hasattr(closed, "jaxpr") else closed
    if jaxpr is None or id(jaxpr) in seen:
        return 0
    seen.add(id(jaxpr))
    total = len(jaxpr.eqns)
    for eq in jaxpr.eqns:
        for pv in eq.params.values():
            if hasattr(pv, "eqns") or hasattr(pv, "jaxpr"):
                total += _count_jaxpr_eqns(pv, seen)
            elif isinstance(pv, (list, tuple)):
                for item in pv:
                    if hasattr(item, "eqns") or hasattr(item, "jaxpr"):
                        total += _count_jaxpr_eqns(item, seen)
    return total


def audit_contract_static(
    spec: V3Spec, recipe: V3Recipe, *, collect_errors: bool = False
) -> dict[str, Any]:
    errors: list[str] | None = [] if collect_errors else None

    def _fail(code: str, detail: str = ""):
        if errors is None:
            raise ContractV3Refused(code, detail)
        if code not in errors:
            errors.append(code)

    if recipe.kind != spec.kind:
        _fail("v3_kind_mismatch", f"{recipe.kind}!={spec.kind}")
    kit_bytes = sum(int(np.asarray(v).nbytes) for v in spec.kit_tensors.values())
    if kit_bytes > KIT_BYTES_MAX:
        _fail("v3_kit_budget_exceeded", f"{kit_bytes}>{KIT_BYTES_MAX}")
    fsub = bool(getattr(spec, "forbid_sub32_float_consts", False))
    flim = int(getattr(spec, "float_const_bytes_max", FLOAT_CONST_BYTES_MAX))
    with enable_x64(spec.dtype == "float64"), jax.default_matmul_precision(None):
        kit_jax = build_kit_jax(spec.kit_tensors)
        pl, tl, ps, ts, ks, _, unflat = _prep_trace(
            spec, recipe.init(jax.random.PRNGKey(0), kit_jax)
        )
        pbytes = sum(int(np.asarray(a).nbytes) for a in [*pl, *tl])
        if pbytes > spec.param_bytes_max:
            _fail("v3_param_budget_exceeded", f"{pbytes}>{spec.param_bytes_max}")
        np_p, np_t, np_k, seen = len(ps), len(ts), len(ks), set()
        if isinstance(spec, ComponentSpec):
            xc, xd = jax.ShapeDtypeStruct(
                (len(spec.cont_indices),), spec.jnp_dtype
            ), jax.ShapeDtypeStruct((len(spec.disc_indices),), jnp.int32)
            closed = jax.make_jaxpr(
                lambda *a: recipe.forward(
                    unflat(a)[0], a[np_p + np_t], a[np_p + np_t + 1], unflat(a)[1]
                )
            )(*ps, *ts, xc, xd, *ks)
            if (
                len(closed.out_avals) != 2
                or tuple(closed.out_avals[0].shape) != (spec.n_outputs,)
                or tuple(closed.out_avals[1].shape) != (spec.n_trust,)
            ):
                _fail("v3_shape_mismatch")
            ib = int(spec.np_dtype.itemsize)
            _, ot, fb, nfb, _ = _audit_closed_jaxpr(
                closed,
                [False] * (np_p + np_t) + [True, False] + [False] * np_k,
                [False] * np_p + [True] * np_t + [False] * (2 + np_k),
                seen,
                errors,
                None,
                ib,
                fsub,
            )
            l4_fb, l4_nfb = _l4_docs_const_bytes(recipe.graph_docs, ib, fsub, errors)
            fb, nfb = max(fb, l4_fb), max(nfb, l4_nfb)
            _check_consts(fb, nfb, errors, flim=flim)
            n_nodes = (
                sum(
                    len(g["nodes"])
                    for doc in recipe.graph_docs.values()
                    for g in doc["graphs"].values()
                )
                if recipe.graph_docs
                else _count_jaxpr_eqns(closed, set())
            )
            if spec.max_nodes is not None and n_nodes > spec.max_nodes:
                _fail("v3_max_nodes_exceeded", f"{n_nodes}>{spec.max_nodes}")
            if len(ot) >= 1 and ot[0]:
                _fail("v3_trust_leaks_to_physics")
            if np_t > 0 and (len(ot) < 2 or not ot[1]):
                _fail("v3_trust_disconnected")
            return {
                "param_bytes": pbytes,
                "kit_bytes": kit_bytes,
                "float_const_bytes": fb,
                "non_float_const_bytes": nfb,
                "n_phys": np_p,
                "n_trust": np_t,
                "d_z": 0,
                "n_nodes": n_nodes,
                **({"errors": errors} if errors is not None else {}),
            }
        pol = isinstance(spec, PolicySpec)
        th, ob = jax.ShapeDtypeStruct(
            (spec.d_theta,), spec.jnp_dtype
        ), jax.ShapeDtypeStruct((spec.d_obs if pol else spec.d_obs0,), spec.jnp_dtype)
        fn1 = recipe.init_policy if pol else recipe.init_state
        ci = jax.make_jaxpr(
            lambda *a: fn1(
                unflat(a)[0], a[np_p + np_t], a[np_p + np_t + 1], unflat(a)[1]
            )
        )(*ps, *ts, th, ob, *ks)
        max_s, d_out1 = (spec.d_h_max, spec.d_u) if pol else (spec.d_z_max, spec.d_y)
        if not (
            len(ci.out_avals) == 1
            and len(ci.out_avals[0].shape) == 1
            and (1 <= int(ci.out_avals[0].shape[0]) <= max_s)
        ):
            _fail("v3_shape_mismatch")
        d_s = (
            int(ci.out_avals[0].shape[0])
            if (
                len(ci.out_avals) == 1
                and len(ci.out_avals[0].shape) == 1
                and int(ci.out_avals[0].shape[0]) >= 1
            )
            else 1
        )
        ss = jax.ShapeDtypeStruct((d_s,), spec.jnp_dtype)
        if pol:
            rfs = jax.ShapeDtypeStruct((spec.d_ref,), spec.jnp_dtype)
            cs = jax.make_jaxpr(
                lambda *a: recipe.act(
                    unflat(a)[0],
                    a[np_p + np_t],
                    a[np_p + np_t + 1],
                    a[np_p + np_t + 2],
                    a[np_p + np_t + 3],
                    unflat(a)[1],
                )
            )(*ps, *ts, ss, ob, rfs, th, *ks)
            n_in2 = 4
        else:
            us = jax.ShapeDtypeStruct((spec.d_u,), spec.jnp_dtype)
            cs = jax.make_jaxpr(
                lambda *a: recipe.step(
                    unflat(a)[0],
                    a[np_p + np_t],
                    a[np_p + np_t + 1],
                    a[np_p + np_t + 2],
                    unflat(a)[1],
                )
            )(*ps, *ts, ss, us, th, *ks)
            n_in2 = 3
        if (
            len(cs.out_avals) != 3
            or tuple(cs.out_avals[0].shape) != (d_s,)
            or tuple(cs.out_avals[1].shape) != (d_out1,)
            or tuple(cs.out_avals[2].shape) != (spec.d_y,)
        ):
            _fail("v3_shape_mismatch")
        ib = int(spec.np_dtype.itemsize)
        l4_fb, l4_nfb = _l4_docs_const_bytes(recipe.graph_docs, ib, fsub, errors)
        _, iot, fb1, nfb1, _ = _audit_closed_jaxpr(
            ci,
            [False] * (np_p + np_t) + [True, True] + [False] * np_k,
            [False] * np_p + [True] * np_t + [False] * (2 + np_k),
            seen,
            errors,
            None,
            ib,
            fsub,
        )
        _, sot, fb2, nfb2, _ = _audit_closed_jaxpr(
            cs,
            [False] * (np_p + np_t) + [True] * n_in2 + [False] * np_k,
            [False] * np_p + [True] * np_t + [False] * (n_in2 + np_k),
            seen,
            errors,
            None,
            ib,
            fsub,
        )
        fb_tot, nfb_tot = max(fb1 + fb2, l4_fb), max(nfb1 + nfb2, l4_nfb)
        _check_consts(fb_tot, nfb_tot, errors, flim=flim)
        n_nodes = (
            sum(
                len(g["nodes"])
                for doc in recipe.graph_docs.values()
                for g in doc["graphs"].values()
            )
            if recipe.graph_docs
            else (_count_jaxpr_eqns(ci, set()) + _count_jaxpr_eqns(cs, set()))
        )
        extra_info: dict[str, Any] = {"d_z": 0 if pol else d_s, "n_nodes": n_nodes}
        if pol:
            if n_nodes > spec.max_nodes:
                _fail("v3_node_budget_exceeded", f"{n_nodes}>{spec.max_nodes}")
            extra_info["d_h"] = d_s
        elif spec.max_nodes is not None and n_nodes > spec.max_nodes:
            _fail("v3_max_nodes_exceeded", f"{n_nodes}>{spec.max_nodes}")
        if (iot and iot[0]) or (len(sot) >= 2 and (sot[0] or sot[1])):
            _fail("v3_trust_leaks_to_physics")
        if np_t > 0 and (len(sot) < 3 or not sot[2]):
            _fail("v3_trust_disconnected")
        return {
            "param_bytes": pbytes,
            "kit_bytes": kit_bytes,
            "float_const_bytes": fb_tot,
            "non_float_const_bytes": nfb_tot,
            "n_phys": np_p,
            "n_trust": np_t,
            **extra_info,
            **({"errors": errors} if errors is not None else {}),
        }


def export_portable_graphs(
    spec: V3Spec, recipe: V3Recipe, params: Mapping[str, Any], allowlist=None
) -> tuple[dict[str, dict[str, Any]], dict[str, list[str]]]:
    pol = isinstance(spec, PolicySpec)
    g1, g2, k1, k2 = (
        (
            "init_policy_graph.json",
            "act_graph.json",
            "init_policy_input_names",
            "act_input_names",
        )
        if pol
        else (
            "init_state_graph.json",
            "step_graph.json",
            "init_state_input_names",
            "step_input_names",
        )
    )
    if recipe.graph_docs is not None:
        docs = recipe.graph_docs
        if isinstance(spec, ComponentSpec) and "forward_graph.json" in docs:
            d = docs["forward_graph.json"]
            return docs, {
                "input_names": [e["name"] for e in d["graphs"][d["entry"]]["inputs"]],
                "init_state_input_names": [],
                "step_input_names": [],
            }
        if not isinstance(spec, ComponentSpec) and g1 in docs and g2 in docs:
            d1, d2 = docs[g1], docs[g2]
            return docs, {
                "input_names": [],
                k1: [e["name"] for e in d1["graphs"][d1["entry"]]["inputs"]],
                k2: [e["name"] for e in d2["graphs"][d2["entry"]]["inputs"]],
            }
    al = allowlist or allowlist_mod.Allowlist(allowlist_mod.v8_bytes())
    _, _, ps, ts, ks, kit_keys, unflat = _prep_trace(spec, params)
    np_p, np_t = len(ps), len(ts)
    base_names, k_names = [f"params/phys/{i}" for i in range(np_p)] + [
        f"params/trust/{i}" for i in range(np_t)
    ], [f"kit/{k}" for k in kit_keys]
    with enable_x64(spec.dtype == "float64"), jax.default_matmul_precision(None):
        if isinstance(spec, ComponentSpec):
            names = base_names + ["inputs/x_cont", "inputs/x_disc"] + k_names
            xc, xd = jax.ShapeDtypeStruct(
                (len(spec.cont_indices),), spec.jnp_dtype
            ), jax.ShapeDtypeStruct((len(spec.disc_indices),), jnp.int32)
            doc = lower_jax.lower(
                lower_jax.trace(
                    lambda *a: recipe.forward(
                        unflat(a)[0], a[np_p + np_t], a[np_p + np_t + 1], unflat(a)[1]
                    ),
                    *ps,
                    *ts,
                    xc,
                    xd,
                    *ks,
                ),
                role="forward",
                allowlist=al,
                input_names=names,
            )
            return {"forward_graph.json": doc}, {
                "input_names": names,
                "init_state_input_names": [],
                "step_input_names": [],
            }
        th, ob = jax.ShapeDtypeStruct(
            (spec.d_theta,), spec.jnp_dtype
        ), jax.ShapeDtypeStruct((spec.d_obs if pol else spec.d_obs0,), spec.jnp_dtype)
        in_names, fn1 = base_names + ["inputs/theta", "inputs/obs_0"] + k_names, (
            recipe.init_policy if pol else recipe.init_state
        )
        ci = lower_jax.trace(
            lambda *a: fn1(
                unflat(a)[0], a[np_p + np_t], a[np_p + np_t + 1], unflat(a)[1]
            ),
            *ps,
            *ts,
            th,
            ob,
            *ks,
        )
        ss = jax.ShapeDtypeStruct((int(ci.out_avals[0].shape[0]),), spec.jnp_dtype)
        if pol:
            st_names = (
                base_names
                + ["inputs/h_t", "inputs/obs_t", "inputs/ref_t", "inputs/theta"]
                + k_names
            )
            cs = lower_jax.trace(
                lambda *a: recipe.act(
                    unflat(a)[0],
                    a[np_p + np_t],
                    a[np_p + np_t + 1],
                    a[np_p + np_t + 2],
                    a[np_p + np_t + 3],
                    unflat(a)[1],
                ),
                *ps,
                *ts,
                ss,
                ob,
                jax.ShapeDtypeStruct((spec.d_ref,), spec.jnp_dtype),
                th,
                *ks,
            )
        else:
            st_names = (
                base_names + ["inputs/z_t", "inputs/u_t", "inputs/theta"] + k_names
            )
            cs = lower_jax.trace(
                lambda *a: recipe.step(
                    unflat(a)[0],
                    a[np_p + np_t],
                    a[np_p + np_t + 1],
                    a[np_p + np_t + 2],
                    unflat(a)[1],
                ),
                *ps,
                *ts,
                ss,
                jax.ShapeDtypeStruct((spec.d_u,), spec.jnp_dtype),
                th,
                *ks,
            )
        return {
            g1: lower_jax.lower(ci, role="forward", allowlist=al, input_names=in_names),
            g2: lower_jax.lower(cs, role="forward", allowlist=al, input_names=st_names),
        }, {"input_names": [], k1: in_names, k2: st_names}


def _policy_obs_noise(
    theta: jax.Array,
    obs_0: jax.Array,
    ref_t: jax.Array,
    t_idx: jax.Array,
    std: jax.Array,
    dt,
) -> jax.Array:
    ia, ib, ic = (
        jnp.arange(1, theta.shape[0] + 1, dtype=dt),
        jnp.arange(1, obs_0.shape[0] + 1, dtype=dt),
        jnp.arange(1, ref_t.shape[0] + 1, dtype=dt),
    )
    mix = (
        jnp.sum(theta * jnp.sin(ia * 1.61803398875)) * 12.9898
        + jnp.sum(obs_0 * jnp.cos(ib * 2.41421356237)) * 78.233
        + jnp.sum(ref_t * jnp.sin(ic * 3.14159265359)) * 37.719
    )
    tf = jnp.asarray(t_idx, dtype=dt) + 1.0
    return std * (
        jnp.sin(mix + tf * (43.123 + 7.919 * ib) + ib * 19.19)
        + jnp.cos(mix * 0.713 + tf * (29.871 + 11.317 * ib) + ib * 31.41)
    )


def rollout_policy_closed_loop(
    spec: PolicySpec,
    recipe: V3Recipe,
    member: Mapping[str, Any],
    theta: Any,
    obs_0: Any,
    ref_seq: Any,
    xi: Any = None,
    kit_jax: Mapping[str, jax.Array] | None = None,
) -> tuple[jax.Array, jax.Array, jax.Array]:
    if spec.plant_step_fn is None:
        raise ContractV3Refused("v3_policy_plant_missing")
    dt = spec.jnp_dtype
    kj = build_kit_jax(spec.kit_tensors) if kit_jax is None else kit_jax
    th_j, ob_j, rf_j = (
        jnp.asarray(theta, dtype=dt),
        jnp.asarray(obs_0, dtype=dt),
        jnp.asarray(ref_seq, dtype=dt),
    )
    u_lo = (
        jnp.asarray([b[0] for b in spec.u_bounds], dtype=dt) if spec.u_bounds else None
    )
    u_hi = (
        jnp.asarray([b[1] for b in spec.u_bounds], dtype=dt) if spec.u_bounds else None
    )
    slew = (
        jnp.asarray(spec.u_slew_max, dtype=dt) if spec.u_slew_max is not None else None
    )
    n_std = (
        jnp.asarray(spec.obs_noise_std, dtype=dt)
        if spec.obs_noise_std is not None
        else None
    )
    p_init = getattr(spec.plant_step_fn, "init_plant", None)

    def _one(th, ob0, rfs, xi_i):
        if callable(p_init):
            io_res = p_init(th, ob0, xi_i, kj)
            z0, ob_init = (
                io_res
                if (isinstance(io_res, tuple) and len(io_res) == 2)
                else (io_res, ob0)
            )
        else:
            z0, ob_init = ob0, ob0
        h0, u0 = recipe.init_policy(member, th, ob0, kj), jnp.zeros(
            (spec.d_u,), dtype=dt
        )
        u_idle = jnp.clip(u0, u_lo, u_hi) if u_lo is not None else u0

        def _st(carry, inp):
            zt, obt, ht, up = carry
            ti, rft = inp
            obm = (
                obt + _policy_obs_noise(th, ob0, rft, ti, n_std, dt)
                if n_std is not None
                else obt
            )
            hn, ucmd, lst = recipe.act(member, ht, obm, rft, th, kj)
            ub = jnp.clip(ucmd, u_lo, u_hi) if u_lo is not None else ucmd
            ups = jnp.clip(ub, up - slew, up + slew) if slew is not None else ub
            uap = jnp.where(ti == 0, u_idle, up) if spec.delay_steps == 1 else ups
            zn, obn, yt = spec.plant_step_fn(zt, obt, uap, rft, th, xi_i, kj)
            return (zn, obn, hn, ups), (yt, lst, uap)

        return jax.lax.scan(
            _st, (z0, ob_init, h0, u0), (jnp.arange(rfs.shape[0], dtype=jnp.int32), rfs)
        )[1]

    if th_j.ndim == 1:
        return _one(
            th_j,
            ob_j,
            rf_j,
            (
                jnp.zeros((spec.d_xi,), dtype=dt)
                if xi is None
                else jnp.asarray(xi, dtype=dt)
            ),
        )
    return jax.vmap(_one)(
        th_j,
        ob_j,
        rf_j,
        (
            jnp.zeros((th_j.shape[0], spec.d_xi), dtype=dt)
            if xi is None
            else jnp.asarray(xi, dtype=dt)
        ),
    )


def inspect_legacy_king_v3(
    king_dir: Path | str,
    *,
    total_rows: int | None = None,
    enforce_hyperparams: bool = True,
) -> dict[str, Any]:
    kdir = Path(king_dir)
    rec = json.loads((kdir / "recipe.json").read_text("utf-8"))
    _, raw_manifest, files = l4_staging.read_directory(kdir / "submission")
    fwd_doc = json.loads(
        files[json.loads(raw_manifest.decode("utf-8"))["documents"]["forward"]].decode(
            "utf-8"
        )
    )
    if enforce_hyperparams:
        cfg = rec.get("procedure", {}).get("configuration", {}).get("training", {})
        steps, lr = cfg.get("steps"), cfg.get("learning_rate")
        if type(steps) is not int or not (64 <= steps <= 4000):
            raise ContractV3Refused("v3_invalid_steps", f"steps={steps}")
        if (
            type(lr) not in (int, float)
            or isinstance(lr, bool)
            or not (1e-5 <= float(lr) <= 0.25)
        ):
            raise ContractV3Refused("v3_invalid_learning_rate", f"lr={lr}")
        frac = rec.get("procedure", {}).get("train_use", {}).get("train_fraction", 1.0)
        if not (0.0 < float(frac) <= 0.85) or (
            total_rows is not None and (total_rows - int(total_rows * float(frac))) < 32
        ):
            raise ContractV3Refused("v3_insufficient_calibration_rows")
    main_g = fwd_doc["graphs"][fwd_doc["entry"]]
    pbytes = sum(
        l4_graph.nbytes(i)
        for i in main_g["inputs"]
        if str(i["name"]).startswith("params")
    )
    if pbytes > TIER_PARAM_BYTES["component"]:
        raise ContractV3Refused(
            "v3_param_budget_exceeded", f"{pbytes}>{TIER_PARAM_BYTES['component']}"
        )
    fb = sum(
        c["bytes"]
        for g in fwd_doc["graphs"].values()
        for c in g["constants"]
        if str(c["dtype"]).startswith("float")
    )
    nfb = sum(
        c["bytes"]
        for g in fwd_doc["graphs"].values()
        for c in g["constants"]
        if not str(c["dtype"]).startswith("float")
    )
    _check_consts(fb, nfb, flim=32_768)
    for g in fwd_doc["graphs"].values():
        for node in g["nodes"]:
            op = node["op"].replace("-", "_")
            if op in SLOP_OPS:
                raise ContractV3Refused(f"v3_disallowed_op_{op}")
            if op == "scan" and int(node["params"].get("length", 0)) > SCAN_LENGTH_MAX:
                raise ContractV3Refused("v3_scan_length_exceeded")
    return {
        "param_bytes": pbytes,
        "float_const_bytes": fb,
        "non_float_const_bytes": nfb,
    }
