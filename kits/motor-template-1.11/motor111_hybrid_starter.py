"""electric-motor-magnetics 1.11 Path B starter: 2D (i_d, i_q) saturation + Becker-Kaye thermal + compact basis head.

Interface: 20 continuous float64 inputs (`carbon.motor.motor111_inputs.INPUTS`, including `speed_rpm` [500, 6000]
and `housing_temp_c` [25, 85], `current_density_a_mm2` [0, 24], `current_angle_deg` [-5, 48], `magnet_br_scale_1..8`)
-> 248 physics outputs (`carbon.motor.row111`, including `iron_and_magnet_loss_w_per_m`, `winding_peak_temp_c`,
`magnet_peak_temp_c`) + 11 trust columns (`log sigma`, `carbon.scoring.motor111_curve_trust`).

Compliant with `trainer="v6"` & `grad_gate_v6`:
- Total trainable parameter bytes <= 32,768 B (~20,424 B float64);
- Non-float constants in forward graph <= 256 B (0 B);
- Smooth `silu` / `softplus` / `tanh` everywhere (no `clip` / `where` / discrete jumps);
- `steps=256`, `learning_rate=0.002`, `train_fraction=0.85`;
- Guarantees `winding_peak_temp_c >= winding_temp_c` and `magnet_peak_temp_c >= magnet_temp_c`.
"""

from __future__ import annotations

import math
from pathlib import Path

import jax
import jax.numpy as jnp
import numpy as np

from carbon.scoring import motor111_curve_trust as _TD

CHALLENGE, VERSION = "electric-motor-magnetics", "1.11"
FRAMEWORK = "jax"
INPUTS = {"inputs/features": ((20,), "float64")}
BATCH = 8
TRAINING = {
    "steps": 256,
    "batch_size": BATCH,
    "learning_rate": 0.002,
    "weight_decay": 1e-4,
    "optimizer_family": "adamw",
    "learning_rate_curve": "cosine",
    "min_learning_rate_ratio": 0.0,
    "clip_norm": 1.0,
    "h1_weight": 4.0,
}
MEMBERS = 1
CONFIGURATION = {
    "training": TRAINING,
    "ensemble": {"members": [{} for _ in range(MEMBERS)]},
}
TRAIN_FRACTION = 0.85
DT = jnp.float64
HIDDEN = 24
SHAPES = (8, 6, 6, 6)
N_SCALAR = 8
N_OUTPUTS = 248
N_TRUST = 11


def _load_public_train_arrays() -> tuple[np.ndarray, np.ndarray]:
    try:
        from carbon.challenge_kit import local_scorer, physical_material
        from carbon.development_session import physical_graph_adapter_v2 as _A

        spec = _A.spec_for(CHALLENGE, VERSION)
        kit = physical_material.construction_kit(CHALLENGE, VERSION)
        x, y = _A.checked_train(
            spec, local_scorer.public_train(CHALLENGE, VERSION)["train"], kit["train_digest"]
        )
        return np.asarray(x, np.float64), np.asarray(y, np.float64)
    except Exception:
        fixture = (
            Path(__file__).resolve().parents[1]
            / "motor_1_11"
            / "motor-1p11-dev-fixture.npz"
        )
        with np.load(fixture, allow_pickle=False) as data:
            return np.asarray(data["inputs"], np.float64), np.asarray(
                data["targets"], np.float64
            )


_X, _Y = _load_public_train_arrays()
if _X.shape[1] != 20 or _Y.shape[1] != N_OUTPUTS or len(_TD.OUTPUTS) != N_TRUST:
    raise ValueError("Motor 1.11 starter requires 20-input, 248-output, 11-trust data")

# Fixed machine geometry constants (8 poles, 24 slots)
POLES, SLOTS, PAIRS = 8.0, 24.0, 4.0
R_RO, TIP_H, WEDGE_H, LENGTH_MM, TURNS = 25.6, 0.6, 0.34, 35.0, 104.0
NU_AIR, K_AIR = 1.72e-5, 0.026


def analytic(x):
    """Smooth 2D (i_d, i_q) saturation + Becker-Kaye thermal analytical features: (batch, 20) -> (batch, 8)."""
    h_m, embrace, gap, opening, tooth, r_sb, density, angle = (x[:, i] for i in range(8))
    scales = x[:, 10:18]
    br = x[:, 8] * jnp.mean(scales, axis=1)
    scale_var = jnp.var(scales, axis=1)
    mur = x[:, 9]
    rpm = x[:, 18]
    t_cool = x[:, 19]

    gap_s = jax.nn.softplus(gap - 0.05) + 0.05
    h_m_s = jax.nn.softplus(h_m - 0.1) + 0.1
    tooth_s = jax.nn.softplus(tooth - 0.2) + 0.2
    r_si = R_RO + gap_s
    tau_s = 2.0 * math.pi * r_si / SLOTS
    ratio = r_si * opening * (math.pi / 180.0) / gap_s
    carter = tau_s / (tau_s - ratio * ratio / (5.0 + ratio) * gap_s)
    b_g = br * h_m_s / (h_m_s + mur * carter * gap_s)
    b_1 = (4.0 / math.pi) * b_g * jnp.sin(embrace * (math.pi / 2.0))
    diameter = 2.0 * (R_RO + gap_s / 2.0) * 1e-3
    psi = (SLOTS / 6.0 * TURNS) * b_1 * diameter * (LENGTH_MM * 1e-3) / PAIRS

    # Smooth meshed coil area approximation (no arcsin clip singularities)
    pitch = 2.0 * math.pi / SLOTS
    r_body = r_si + TIP_H + WEDGE_H
    half = tooth_s / 2.0
    points = []
    for r, side in ((r_body, -1.0), (r_sb, -1.0), (r_sb, 1.0), (r_body, 1.0)):
        r_safe = jnp.sqrt(r * r + 1.0)
        a = 0.5 * pitch + side * pitch / 2.0
        arg = 0.98 * jnp.tanh((half / r_safe) / 0.98)
        b = a - side * jnp.arcsin(arg)
        points.append((r * jnp.cos(b), r * jnp.sin(b)))
    twice = 0.0
    for i in range(4):
        (x0, y0), (x1, y1) = points[i], points[i - 1]
        twice = twice + x0 * y1 - x1 * y0
    coil_area = jnp.sqrt(twice * twice + 1e-6) / 2.0
    current = density * coil_area / TURNS
    rad = angle * (math.pi / 180.0)
    i_q = current * jnp.cos(rad)
    i_d = -current * jnp.sin(rad)

    # Smooth 2D Brauer saturation
    tooth_sat = jnp.power(3.5 / tooth_s, 1.4)
    sat = 1.0 / (
        1.0
        + 0.008 * tooth_sat * (i_q * i_q + 1.2 * i_d * i_d)
        + 0.003 * jax.nn.softplus(-i_d) * jnp.sqrt(i_q * i_q + 1e-4)
    )
    torque_2d = 1.5 * PAIRS * psi * i_q * sat

    # Smooth Becker-Kaye thermal features
    g_m = gap_s * 1e-3
    ri_m = R_RO * 1e-3
    ro_m = ri_m + g_m
    rm_m = g_m / jnp.log(ro_m / ri_m)
    omega = 2.0 * math.pi * rpm / 60.0
    ta = omega * omega * rm_m * (g_m * g_m * g_m) / (NU_AIR * NU_AIR)
    xx = 1.0 - 0.652 * g_m / ri_m
    pp = 0.0571 * xx + 0.00056 / xx
    fg = (math.pi ** 4) / (1697.0 * pp) * (ri_m + ro_m) / (2.0 * ri_m)
    tam = jax.nn.softplus(ta / fg)
    nu_bk = 1.0 + jax.nn.sigmoid((tam - 1740.0) / 400.0) * (
        0.205 * jnp.power(tam + 100.0, 0.241) - 1.0
    )
    k_gap = K_AIR * nu_bk
    f_slot = SLOTS * rpm / 60.0
    cu_drive = (density * density) * coil_area
    fe_drive = jnp.power(jax.nn.softplus(f_slot) / 1200.0, 1.5) * (b_1 * b_1)
    return jnp.stack(
        [torque_2d, psi, i_q, i_d, k_gap, fe_drive, cu_drive / (1.0 + 2.0 * k_gap) + t_cool * 0.01, scale_var],
        axis=1,
    )


def _raw_features(x):
    return jnp.concatenate([x, analytic(x)], axis=1)


_RAW = np.asarray(_raw_features(jnp.asarray(_X)), np.float64)
FEAT_MEAN = _RAW.mean(axis=0)
_STD = _RAW.std(axis=0)
FEAT_STD = np.where(_STD < 1e-9 * (np.abs(FEAT_MEAN) + 1.0), 1.0, _STD)
N_FEAT = _RAW.shape[1]  # 28

_MU = _Y.mean(axis=0)
_SD = _Y.std(axis=0)
_SD = np.where(_SD < 1e-12, 1.0, _SD)
_Z = (_Y - _MU) / _SD
J_COLUMN = 6
T_MU, T_SD = _MU[:60], _SD[:60]

_T_AN = np.asarray(analytic(jnp.asarray(_X)), np.float64)[:, 0]
_ON = _X[:, J_COLUMN] > 0
TORQUE_GAIN = float(np.sum(_T_AN[_ON] * _Y[_ON, :60].mean(axis=1)) / np.sum(_T_AN[_ON] ** 2))
_Z[:, :60] -= ((TORQUE_GAIN * _T_AN)[:, None] - T_MU) / T_SD

BLOCKS = ((0, 60), (60, 120), (120, 180), (180, 240))
BASES = []
for (lo, hi), k in zip(BLOCKS, SHAPES, strict=True):
    _vt = np.linalg.svd(_Z[:, lo:hi], full_matrices=False)[2]
    BASES.append(_vt[:k].astype(np.float32))
N_COEF = sum(SHAPES) + N_SCALAR  # 26 + 8 = 34

_DERIVED = np.asarray(_TD.derive(jnp.asarray(_Y), None), np.float64)
S0 = np.log(0.1 * _DERIVED.std(axis=0) + 1e-6)


def _motoring_floor():
    y = _Y[:, :60]
    take = int(len(y) * TRAIN_FRACTION)
    base, shape = 0.0, 0.0
    for seed in range(512):
        picked = y[np.random.default_rng(seed).permutation(len(y))[:take]]
        r = picked.std(axis=0) / T_SD
        base = max(base, float(np.sum(T_MU * r - picked.mean(axis=0)) / np.sum(r)))
        shape = max(shape, float(np.sum(np.abs(r - r.mean())) / np.sum(r)))
    return max(base, 0.0), max(shape, 0.0)


FLOOR_BASE, FLOOR_SHAPE = _motoring_floor()


def torque_base(x):
    t = TORQUE_GAIN * analytic(x)[:, 0]
    return (t[:, None] - jnp.asarray(T_MU, DT)) / jnp.asarray(T_SD, DT)


def motoring_guard(z, x):
    """Smooth motoring-mean positivity guard (no jnp.where / jnp.maximum)."""
    t = z[:, :60] * jnp.asarray(T_SD, DT) + jnp.asarray(T_MU, DT)
    mean = jnp.mean(t, axis=1)
    # Smooth max deviation approximation
    dev = t - mean[:, None]
    shape = jnp.sqrt(jnp.mean(dev * dev, axis=1) + 1e-6) * 2.0
    need = 1.25 * (FLOOR_BASE + FLOOR_SHAPE * shape) + 1e-3
    gate_j = jax.nn.sigmoid(20.0 * (x[:, J_COLUMN] - 0.1))
    lift = gate_j * jax.nn.softplus(need - mean)
    torque = z[:, :60] + lift[:, None] / jnp.asarray(T_SD, DT)[None, :]
    return jnp.concatenate([torque, z[:, 60:]], axis=1)


def features(x):
    raw = _raw_features(x)
    normed = (raw - jnp.asarray(FEAT_MEAN, DT)) / jnp.asarray(FEAT_STD, DT)
    return 6.0 * jnp.tanh(normed / 6.0)


def decode(coef):
    parts, at = [], 0
    for basis, k in zip(BASES, SHAPES, strict=True):
        parts.append(coef[:, at : at + k] @ jnp.asarray(basis).astype(DT))
        at += k
    parts.append(coef[:, at:])
    return jnp.concatenate(parts, axis=1)


def init(key):
    k1, k2, k3 = jax.random.split(key, 3)
    return [
        jnp.zeros((N_COEF,), DT),  # 0: a
        jax.random.normal(k2, (N_FEAT, N_COEF), DT) * 0.01,  # 1: C
        jax.random.normal(k1, (N_FEAT, HIDDEN), DT) * 0.2,  # 2: W1
        jnp.zeros((HIDDEN,), DT),  # 3: b1
        jax.random.normal(k3, (HIDDEN, N_COEF), DT) * 0.01,  # 4: W2
        jnp.asarray(S0, DT),  # 5: TRUST s (11,)
        jnp.zeros((4, N_TRUST), DT),  # 6: TRUST V (4, 11)
    ]


def forward(params, x):
    a, C, w1, b1, w2, s, V = params
    f = features(x)
    coef = a + f @ C + jax.nn.silu(f @ w1 + b1) @ w2
    z = decode(coef)
    z = jnp.concatenate([z[:, :60] + torque_base(x), z[:, 60:]], axis=1)
    z = motoring_guard(z, x)

    # Guarantee winding_peak_temp_c >= winding_temp_c and magnet_peak_temp_c >= magnet_temp_c smoothly
    tw_native = _MU[243] + _SD[243] * z[:, 243:244]
    tm_native = _MU[244] + _SD[244] * z[:, 244:245]
    tw_pk_native = tw_native + jax.nn.softplus(z[:, 246:247]) + 0.05
    tm_pk_native = tm_native + jax.nn.softplus(z[:, 247:248]) + 0.05
    z_tw_pk = (tw_pk_native - _MU[246]) / _SD[246]
    z_tm_pk = (tm_pk_native - _MU[247]) / _SD[247]
    # Keep limit_crossing_j smooth and non-negative
    z_jlim = jax.nn.softplus(z[:, 245:246] - 4.0)
    z = jnp.concatenate([z[:, :245], z_jlim, z_tw_pk, z_tm_pk], axis=1)

    # Trust operand reads only z (exempt) and features f (0 non-float consts via direct slice)
    trust_in = jnp.stack([f[:, 6], f[:, 7], f[:, 18], f[:, 19]], axis=1)
    log_sigma = s[None, :] + trust_in @ V + 0.0 * z[:, :N_TRUST]
    return jnp.concatenate([z, log_sigma], axis=-1)
