"""An unset matmul precision in a graph runs at HIGHEST on every device (owner GPU-PRECISION-FIX-NOW-ALL-3).

A graph is traced at JAX's default precision (`lower_jax.trace`), so its dot/conv nodes record ``precision=None``. The
interpreter binds primitives directly, and a direct bind never reads ``JAX_DEFAULT_MATMUL_PRECISION``: the door GPU ran
those nodes as XLA DEFAULT (TF32-class Triton GEMMs, ~4e-4 relative) while a CPU ran full f32. RB graphs trained
worse on the door GPU than on CPU; forcing HIGHEST closed the gap (RB A GPU 0.0619 vs CPU 0.0620).

Claims:
- the rebuilt graph's dots, forward and backward, and its convolutions carry HIGHEST, and so does its lowering;
- a precision the graph names stays as written; other nodes are unchanged;
- the cause is real in the pinned JAX: a direct bind of the same node under a HIGHEST process pin stays unset (this
  test would fail if JAX ever applied the pin at bind, and then the override would be redundant, not wrong);
- on CPU the fix changes no bits (a CPU build means what it meant before);
- on a GPU, the rebuilt dot matches float64 to f32 accuracy (skipped without a GPU; run it on a door GPU lane).
"""

from __future__ import annotations

from pathlib import Path

import pytest

jax = pytest.importorskip("jax")

import jax.numpy as jnp
import numpy as np
from jax import lax

from carbon.level4 import allowlist as allowlist_module
from carbon.level4 import graph, interpret, params
from carbon.level4.tooling import lower_jax

V8 = Path(allowlist_module.__file__).with_name("allowlist_v8.json")
DOT = (((1,), (0,)), ((), ()))


def _allowlist():
    return allowlist_module.load(V8)


def _doc(fn, args, allowlist):
    closed = lower_jax.trace(
        fn, *[jax.ShapeDtypeStruct(a.shape, a.dtype) for a in args]
    )
    doc = lower_jax.lower(
        closed,
        role="forward",
        allowlist=allowlist,
        input_names=[f"x{i}" for i in range(len(args))],
    )
    return graph.parse(
        graph.dumps(doc), max_bytes=allowlist_module.CAPS["document_bytes"]
    )


def _nodes(doc, op):
    return [n for g in doc["graphs"].values() for n in g["nodes"] if n["op"] == op]


def _eqns(closed, name):
    found = []
    for eqn in closed.jaxpr.eqns:
        if eqn.primitive.name == name:
            found.append(eqn)
        for value in eqn.params.values():
            inner = getattr(value, "jaxpr", None)
            if inner is not None and hasattr(value, "consts"):
                found.extend(_eqns(value, name))
    return found


def _names(precision):
    if precision is None:
        return None
    return tuple(getattr(v, "name", str(v)) for v in precision)


def _inputs(rows=64, width=29, out=32):
    rng = np.random.default_rng(0)
    x = jnp.asarray(rng.standard_normal((rows, width)), jnp.float32)
    w = jnp.asarray(rng.standard_normal((width, out)), jnp.float32)
    return x, w


def test_an_unset_dot_runs_at_highest_forward_and_backward():
    allowlist = _allowlist()
    x, w = _inputs()
    doc = _doc(lambda a, b: jnp.tanh(a @ b), (x, w), allowlist)
    # the graph itself leaves the precision unset (its meaning is device-free) ...
    assert [n["params"].get("precision") for n in _nodes(doc, "dot_general")] == [None]
    rebuilt = interpret.rebuild(doc, allowlist)
    # ... and the rebuilt function binds it at HIGHEST
    forward = _eqns(jax.make_jaxpr(lambda a, b: rebuilt(a, b))(x, w), "dot_general")
    assert [_names(e.params["precision"]) for e in forward] == [("HIGHEST", "HIGHEST")]
    # the transpose rules carry it into the gradient's dots
    grad = jax.make_jaxpr(jax.grad(lambda b: jnp.sum(rebuilt(x, b)[0] ** 2)))(w)
    backward = _eqns(grad, "dot_general")
    assert backward
    assert {_names(e.params["precision"]) for e in backward} == {("HIGHEST", "HIGHEST")}
    # and the lowering XLA receives names it
    text = jax.jit(lambda a, b: rebuilt(a, b)).lower(x, w).as_text()
    assert "HIGHEST" in text


def test_an_unset_convolution_runs_at_highest():
    allowlist = _allowlist()
    rng = np.random.default_rng(1)
    x = jnp.asarray(rng.standard_normal((2, 1, 16)), jnp.float32)
    k = jnp.asarray(rng.standard_normal((1, 1, 3)), jnp.float32)

    def conv(a, b):
        return lax.conv_general_dilated(a, b, (1,), "SAME")

    doc = _doc(conv, (x, k), allowlist)
    assert _nodes(doc, "conv_general_dilated")
    rebuilt = interpret.rebuild(doc, allowlist)
    convs = _eqns(
        jax.make_jaxpr(lambda a, b: rebuilt(a, b))(x, k), "conv_general_dilated"
    )
    assert [_names(e.params["precision"]) for e in convs] == [("HIGHEST", "HIGHEST")]


def test_a_named_precision_stays_as_written_and_other_nodes_are_unchanged():
    for op in sorted(interpret.FULL_PRECISION_OPS):
        named = {"precision": (lax.Precision.DEFAULT, lax.Precision.HIGH), "k": 1}
        assert interpret._at_full_precision(op, named) is named
        unset = {"precision": None, "k": 1}
        assert interpret._at_full_precision(op, unset) == {
            "precision": (lax.Precision.HIGHEST, lax.Precision.HIGHEST),
            "k": 1,
        }
        assert unset == {"precision": None, "k": 1}  # the decoded node is not mutated
    other = {"precision": None}
    assert interpret._at_full_precision("reduce_precision", other) is other
    assert interpret._at_full_precision("add", {}) == {}
    # a graph that names its precision (v8 admits the pair JAX records) is bound as written
    allowlist = _allowlist()
    x, w = _inputs()
    doc = _doc(
        lambda a, b: lax.dot_general(
            a, b, DOT, precision=(lax.Precision.HIGH, lax.Precision.HIGH)
        ),
        (x, w),
        allowlist,
    )
    rebuilt = interpret.rebuild(doc, allowlist)
    dots = _eqns(jax.make_jaxpr(lambda a, b: rebuilt(a, b))(x, w), "dot_general")
    assert [_names(e.params["precision"]) for e in dots] == [("HIGH", "HIGH")]


def _raw_bind(doc, allowlist, x, w):
    """The node bound as the interpreter did before the fix: decoded parameters, straight to the primitive."""
    (node,) = _nodes(doc, "dot_general")
    bound = params.decode(allowlist.ops["dot_general"]["params"], node["params"])
    return interpret._primitives()["dot_general"].bind(x, w, **bound)


def test_the_cause_a_direct_bind_ignores_the_process_pin():
    allowlist = _allowlist()
    x, w = _inputs()
    doc = _doc(lambda a, b: a @ b, (x, w), allowlist)
    previous = jax.config.jax_default_matmul_precision
    jax.config.update("jax_default_matmul_precision", "highest")
    try:
        raw = jax.make_jaxpr(lambda a, b: _raw_bind(doc, allowlist, a, b))(x, w)
        wrapped = jax.make_jaxpr(lambda a, b: lax.dot_general(a, b, DOT))(x, w)
    finally:
        jax.config.update("jax_default_matmul_precision", previous)
    # the lax wrapper applies the pin; a direct bind does not
    pinned = _eqns(wrapped, "dot_general")[0].params["precision"]
    assert _names(pinned) == ("HIGHEST", "HIGHEST")
    assert _eqns(raw, "dot_general")[0].params["precision"] is None


@pytest.mark.skipif(jax.default_backend() != "cpu", reason="the CPU meaning")
def test_on_cpu_the_fix_changes_no_bits():
    allowlist = _allowlist()
    x, w = _inputs(rows=256)
    doc = _doc(lambda a, b: a @ b, (x, w), allowlist)
    rebuilt = interpret.rebuild(doc, allowlist)
    before = jax.jit(lambda a, b: _raw_bind(doc, allowlist, a, b))(x, w)
    after = jax.jit(lambda a, b: rebuilt(a, b)[0])(x, w)
    assert np.asarray(before).tobytes() == np.asarray(after).tobytes()


@pytest.mark.skipif(
    not any(d.platform == "gpu" for d in jax.devices()), reason="needs a GPU"
)
def test_on_a_gpu_the_rebuilt_dot_is_full_f32():
    allowlist = _allowlist()
    x, w = _inputs(rows=2048, width=29, out=256)
    doc = _doc(lambda a, b: a @ b, (x, w), allowlist)
    rebuilt = interpret.rebuild(doc, allowlist)
    got = np.asarray(jax.jit(lambda a, b: rebuilt(a, b)[0])(x, w), np.float64)
    want = np.asarray(x, np.float64) @ np.asarray(w, np.float64)
    # f32 accumulation over 29 terms: ~1e-7 relative; TF32 is ~4e-4 (custody's door-image measurement)
    assert np.max(np.abs(got - want)) / np.max(np.abs(want)) < 1e-5
