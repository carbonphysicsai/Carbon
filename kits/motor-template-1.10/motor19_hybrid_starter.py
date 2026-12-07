"""electric-motor-magnetics 1.10 starter: the textbook torque model plus a small learned ensemble, as one graph.

An example to beat, not a floor Carbon promises. It learns from the public training rows only.

Interface: 20 float64 inputs (the 8 geometry and operating inputs, br_t, mur_m, magnet_br_scale_1..8, poles, slots)
-> the 246-wide row (torque, then the three phase flux linkages, 60 rotor steps each, then six scalars), then 9 trust
columns (log sigma, one per derived output).

1. PHYSICS: a flat torque base from the closed-form surface permanent-magnet model (Carter gap, airgap field,
   fundamental, flux linkage, coil area, T = 1.5 p psi I cos(angle)), with one gain fitted to the training rows. It
   reaches only the mean torque.
2. LEARNED (trained in Carbon's build): per member, coefficients c = a + F.C + tanh(F.W1 + b1).W2 of a few fixed curve
   shapes taken from the training rows; F = the 20 inputs, standardised. A guard keeps a torque curve with current from
   having a negative mean after the build's output scaling.
3. TRUST: log sigma from current density, current angle and magnet height, trained on the rows the recipe holds out.

The recipe in this folder trains four members. CALIBRATION_ROWS = None means every public training row feeds the fixed
constants; set it to the rows you keep when you measure on held-out rows.
"""

import math

import jax
import jax.numpy as jnp
import numpy as np

from carbon.challenge_kit import (
    local_scorer,
    physical_material,
    version_registry,  # noqa: F401  (installs the host's version overlay, which registers this version)
)
from carbon.development_session import motor19_trust_derive as _TD
from carbon.development_session import physical_graph_adapter_v2 as _A

CHALLENGE, VERSION = "electric-motor-magnetics", "1.10"
FRAMEWORK = "jax"
INPUTS = {"inputs/features": ((20,), "float64")}
BATCH = 8
#: Variants of the one line below: the physics mean-torque term, the trainer's curve terms on the 60-step slices
#: (h1 = first differences, spectral = harmonic amplitudes of the torque slice: they make the loss see the torque
#: wave, whose peak to peak is a scored output, not only its level), and the steps. This recipe uses variant b.
VARIANT = "b"
VARIANTS = {
    "a": {"analytic": True, "h1": 0.0, "spectral": 0.0, "steps": 1024},
    "b": {"analytic": True, "h1": 4.0, "spectral": 0.0, "steps": 1024},
    "c": {"analytic": True, "h1": 4.0, "spectral": 1.0, "steps": 2048},
    "plain": {"analytic": False, "h1": 0.0, "spectral": 0.0, "steps": 1024},
}
_V = VARIANTS[VARIANT]
TRAINING = {
    "steps": _V["steps"],
    "batch_size": BATCH,
    "learning_rate": 0.003,
    "weight_decay": 0.0001,
    "optimizer_family": "adamw",
    "learning_rate_curve": "cosine",
    "min_learning_rate_ratio": 0.0,
    "clip_norm": 1.0,
    **({"h1_weight": _V["h1"]} if _V["h1"] else {}),
    **({"spectral_weight": _V["spectral"]} if _V["spectral"] else {}),
}
MEMBERS = 4
CONFIGURATION = {
    "training": TRAINING,
    "ensemble": {"members": [{} for _ in range(MEMBERS)]},
}
TRAIN_FRACTION = 0.973
CALIBRATION_ROWS = None
#: True: the analytic mean torque (carbon/motor/analytic.py, one closed-form gain fitted on the training rows with
#: current) is the flat base of the torque curve, so it reaches ONLY the mean-torque output; the network learns the
#: rest. The features stay the 20 inputs.
ANALYTIC_TORQUE = _V["analytic"]
USE_ANALYTIC = False  # the six analytic numbers as FEATURES: off (the term reaches mean torque only)
DT = jnp.float64
HIDDEN = 64
#: how many fixed shapes decode each 60-step curve: torque, linkage A, B, C
SHAPES = (12, 8, 8, 8)
N_TRUST = 9

# ---------------------------------------------------------------- the public TRAIN (constants only, no stored answers)
_SPEC = _A.spec_for(CHALLENGE, VERSION)
_KIT = physical_material.construction_kit(CHALLENGE, VERSION)
_X, _Y = _A.checked_train(
    _SPEC, local_scorer.public_train(CHALLENGE, VERSION)["train"], _KIT["train_digest"]
)
_X, _Y = np.asarray(_X, np.float64), np.asarray(_Y, np.float64)
if (
    _X.shape[1] != _SPEC.inputs
    or _Y.shape[1] != _SPEC.outputs
    or _SPEC.trust_outputs != N_TRUST
    or len(_TD.outputs(True)) != N_TRUST
):
    raise ValueError(
        "this starter is written for the 20-input, 246-output, 9-trust Motor 1.10 interface"
    )
if CALIBRATION_ROWS is not None:
    _X, _Y = _X[np.asarray(CALIBRATION_ROWS)], _Y[np.asarray(CALIBRATION_ROWS)]
X_SAFE = _X[
    0
].copy()  # stands in for an all-zero padding row, so padding never produces a NaN

# ---------------------------------------------------------------- the classical feature (carbon/motor/analytic.py)
R_RO, TIP_H, WEDGE_H, LENGTH_MM, TURNS = 25.6, 0.6, 0.34, 35.0, 104.0


def analytic(x):
    """(batch, 20) -> (batch, 6): textbook torque, flux linkage, current along and across the axis, fundamental, Carter."""
    h_m, embrace, gap, opening, tooth, r_sb, density, angle = (
        x[:, i] for i in range(8)
    )
    br = x[:, 8] * jnp.mean(x[:, 10:18], axis=1)
    mur, poles, slots = x[:, 9], x[:, 18], x[:, 19]
    pairs = poles / 2.0
    r_si = R_RO + gap
    tau_s = 2.0 * math.pi * r_si / slots
    ratio = r_si * opening * (math.pi / 180.0) / gap
    carter = tau_s / (tau_s - ratio * ratio / (5.0 + ratio) * gap)
    b_g = br * h_m / (h_m + mur * carter * gap)
    b_1 = 4.0 / math.pi * b_g * jnp.sin(embrace * (math.pi / 2.0))
    diameter = 2.0 * (R_RO + gap / 2.0) * 1e-3
    psi = (slots / 6.0 * TURNS) * b_1 * diameter * (LENGTH_MM * 1e-3) / pairs
    # the coil as meshed: the four points where the tooth edges meet the coil's inner and outer radii (shoelace area)
    pitch = 2.0 * math.pi / slots
    r_body = r_si + TIP_H + WEDGE_H
    half = tooth / 2.0
    points = []
    for r, side in ((r_body, -1.0), (r_sb, -1.0), (r_sb, 1.0), (r_body, 1.0)):
        a = 0.5 * pitch + side * pitch / 2.0
        b = a - side * jnp.arcsin(jnp.clip(half / r, -1.0, 1.0))
        points.append((r * jnp.cos(b), r * jnp.sin(b)))
    twice = 0.0
    for i in range(4):
        (x0, y0), (x1, y1) = points[i], points[i - 1]
        twice = twice + x0 * y1 - x1 * y0
    current = density * (jnp.abs(twice) / 2.0) / TURNS
    rad = angle * (math.pi / 180.0)
    along, across = current * jnp.cos(rad), current * jnp.sin(rad)
    torque = 1.5 * pairs * psi * along
    return jnp.stack([torque, psi, along, across, b_1, carter], axis=1)


def _inputs(x):
    """Replace an all-zero padding row (Carbon grades one case per call, zero rows after it) by a fixed safe row."""
    return jnp.where(x[:, :1] > 0.0, x, jnp.asarray(X_SAFE, DT)[None, :])


def _raw_features(x):
    return jnp.concatenate([x, analytic(x)], axis=1) if USE_ANALYTIC else x


_RAW = np.asarray(_raw_features(jnp.asarray(_X)), np.float64)
FEAT_MEAN = _RAW.mean(axis=0)
_STD = _RAW.std(axis=0)
FEAT_STD = np.where(
    _STD < 1e-9 * (np.abs(FEAT_MEAN) + 1.0), 1.0, _STD
)  # a column that never moves in TRAIN: scale 1, so it sits at 0
N_FEAT = _RAW.shape[1]
#: what the trust head reads: the current density, the current angle, and the analytic torque or else the magnet height
TRUST_FEATURES = (6, 7, 20 if USE_ANALYTIC else 0)

# ---------------------------------------------------------------- the fixed curve shapes, in the build's standard units
_MU = _Y.mean(axis=0)
_SD = _Y.std(axis=0)
_SD = np.where(_SD < 1e-12, 1.0, _SD)
_Z = (_Y - _MU) / _SD
J_COLUMN = 6
T_MU, T_SD = _MU[:60], _SD[:60]
# the analytic mean-torque base: one gain by least squares on the TRAIN rows with current (no other fit)
_T_AN = np.asarray(analytic(jnp.asarray(_X)), np.float64)[:, 0]
_ON = _X[:, J_COLUMN] > 0
TORQUE_GAIN = (
    float(np.sum(_T_AN[_ON] * _Y[_ON, :60].mean(axis=1)) / np.sum(_T_AN[_ON] ** 2))
    if ANALYTIC_TORQUE
    else 0.0
)
if ANALYTIC_TORQUE:
    # the torque shapes then describe what the base leaves
    _Z[:, :60] -= ((TORQUE_GAIN * _T_AN)[:, None] - T_MU) / T_SD


def torque_base(x):
    """(batch, 60) standard units: the flat analytic mean torque, or 0 when the term is off."""
    if not ANALYTIC_TORQUE:
        return jnp.zeros((x.shape[0], T_MU.shape[0]), DT)
    t = TORQUE_GAIN * analytic(x)[:, 0]
    return (t[:, None] - jnp.asarray(T_MU, DT)) / jnp.asarray(T_SD, DT)


BLOCKS = ((0, 60), (60, 120), (120, 180), (180, 240))
BASES = []
for (lo, hi), k in zip(BLOCKS, SHAPES):
    _vt = np.linalg.svd(_Z[:, lo:hi], full_matrices=False)[2]
    BASES.append(_vt[:k].astype(np.float32))
N_SCALAR = 246 - 240
N_COEF = sum(SHAPES) + N_SCALAR

# ---------------------------------------------------------------- trust starting values: a tenth of each derived spread
_DERIVED = np.asarray(
    _TD.make_derive("rms", True)(jnp.asarray(_Y), None), np.float64
)  # (rows, 9) in pool order
S0 = np.log(0.1 * _DERIVED.std(axis=0) + 1e-6)

# ---------------------------------------------------------------- the motoring gate, held in the graph
#: Motor's answer check (carbon/motor/exam.py motoring_mean_nonnegative, through the 1.9 derive): with current (J above
#: 0) the period-mean torque may not be negative, or the answer is invalid and gets no score. Carbon's build decodes each
#: output with the mean and spread of the TRAIN rows it picked (int(rows x train_fraction) rows, seeded), AFTER the graph,
#: so a mean just above 0 in the graph could decode below 0. For one pick (spread ratios r_j, means m_j of the 60 torque
#: columns) the decoded mean of a graph curve v = M + w (w its zero-mean shape) is at least 0 when
#: M >= (sum(MU_j r_j - m_j) + max|w| sum|r_j - mean r|) / sum(r_j). FLOOR_BASE and FLOOR_SHAPE are the largest of the
#: two parts over GATE_PICKS picks; the graph lifts a curve with current by the shortfall (its shape unchanged).
GATE_PICKS = 4096
GATE_ROOM = 1.25  # room on top of the largest floor any of those picks needs
GATE_TINY = 1e-4  # N m, and a small absolute margin for rounding


def _motoring_floor():
    y = _Y[:, :60]
    take = int(len(y) * TRAIN_FRACTION)
    base, shape = 0.0, 0.0
    for seed in range(GATE_PICKS):
        picked = y[np.random.default_rng(seed).permutation(len(y))[:take]]
        r = picked.std(axis=0) / T_SD
        base = max(base, float(np.sum(T_MU * r - picked.mean(axis=0)) / np.sum(r)))
        shape = max(shape, float(np.sum(np.abs(r - r.mean())) / np.sum(r)))
    return base, shape


FLOOR_BASE, FLOOR_SHAPE = _motoring_floor()


def motoring_guard(z, x):
    """(batch, 246) standard units -> the same with each torque curve with current lifted so its decoded mean is >= 0."""
    t = z[:, :60] * jnp.asarray(T_SD, DT) + jnp.asarray(T_MU, DT)  # native N m
    mean = jnp.mean(t, axis=1)
    shape = jnp.max(jnp.abs(t - mean[:, None]), axis=1)
    need = GATE_ROOM * (FLOOR_BASE + FLOOR_SHAPE * shape) + GATE_TINY
    lift = jnp.where(x[:, J_COLUMN] > 0.0, jnp.maximum(need - mean, 0.0), 0.0)
    torque = z[:, :60] + lift[:, None] / jnp.asarray(T_SD, DT)[None, :]
    return jnp.concatenate([torque, z[:, 60:]], axis=1)


def features(x):
    raw = _raw_features(_inputs(x))
    return jnp.clip(
        (raw - jnp.asarray(FEAT_MEAN, DT)) / jnp.asarray(FEAT_STD, DT), -6.0, 6.0
    )


def decode(coef):
    """(batch, N_COEF) -> (batch, 246) in the build's standard units: each curve from its shapes, the scalars direct."""
    parts, at = [], 0
    for basis, k in zip(BASES, SHAPES):
        parts.append(coef[:, at : at + k] @ jnp.asarray(basis).astype(DT))
        at += k
    parts.append(coef[:, at:])
    return jnp.concatenate(parts, axis=1)


# ---------------------------------------------------------------- the model
def init(key):
    k1 = jax.random.split(key, 2)[0]
    return [
        jnp.zeros((N_COEF,), DT),  # 0: a
        jnp.zeros((N_FEAT, N_COEF), DT),  # 1: C
        jax.random.normal(k1, (N_FEAT, HIDDEN), DT) * 0.3,  # 2: W1
        jnp.zeros((HIDDEN,), DT),  # 3: b1
        jnp.zeros((HIDDEN, N_COEF), DT),  # 4: W2
        jnp.asarray(S0, DT),  # 5: TRUST s (log sigma per derived output)
        jnp.zeros((len(TRUST_FEATURES), N_TRUST), DT),  # 6: TRUST V
    ]


def forward(params, x):
    a, C, w1, b1, w2, s, V = params
    f = features(x)
    coef = a + f @ C + jnp.tanh(f @ w1 + b1) @ w2
    xs = _inputs(x)
    z = decode(coef)
    z = jnp.concatenate([z[:, :60] + torque_base(xs), z[:, 60:]], axis=1)
    z = motoring_guard(z, xs)
    # the trust operand reads only the physics operand's VALUE (z) and the features, which carry no parameter
    trust_in = jnp.take(f, jnp.asarray(TRUST_FEATURES), axis=1)
    log_sigma = s[None, :] + trust_in @ V + 0.0 * z[:, :N_TRUST]
    return jnp.concatenate([z, log_sigma], axis=-1)
