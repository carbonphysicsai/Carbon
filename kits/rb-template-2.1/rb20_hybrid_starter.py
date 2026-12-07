"""Ribbed Bracket 2.0 hybrid starter: a calibrated beam model inside the graph, plus a small learned correction.

EXAMPLE ONLY: unscored, never a reference, never on a board. It shows the HYBRID idea: put the physics you can
compute cheaply into the model, and let Carbon's build train only what that physics gets wrong. Change anything.

AS SHIPPED THE CORRECTION IS ON FOR EVERY OUTPUT (CORRECTION_OUTPUTS = None). On the public training data, held-out
rows, no version of this learned correction beat the calibrated beam model on every output: it helped some (above all
the root fillet stresses and several natural frequencies) and made others worse. Also, the beam alone THROUGH Carbon's
build did not match the same beam computed directly on several outputs. To experiment, switch the correction off
(CORRECTION_OUTPUTS = []) or keep it on a list of outputs, and judge it on rows you hold back yourself.

Two files: `rb20_beam_baseline.py` (the physics: an 8-element 3-D beam with the load map, and a closed-form
calibration on public rows) and this one (the learned correction, the uncertainty head, the recipe).

Interface (carbon/challenge_kit/f08_v2_train.py): inputs INPUT_NAMES (29 float32) -> GRADED_OUTPUTS (22), then 22
trust columns (log sigma, native units), one `concatenate` of two operands that share no parameter
(carbon/level4/trust_head.py).

1. BASELINE (fixed in the graph): calibrated beam. No trained weights; a few constants fitted on public TRAIN rows.
2. LEARNED (trained in Carbon's build from the public TRAIN): per output r = a + F.C + tanh(F.W1 + b1).W2 + M.Cm.
   F (the design numbers, geometry ratios, the log of the baseline's three load-free outputs) never sees the load map.
   M (load-map moments and the log of the baseline's four load outputs) reaches ONLY the outputs in MAP_OUTPUTS.
   Positive outputs are y = baseline * exp(r), signed ones y = baseline * (1 + r). a, C, W2 and Cm start at zero, so
   the network starts from the baseline.
   WHY: what physics says holds exactly, so build it in. A natural frequency or a response to base shaking cannot
   depend on where the load sits, and the static tip displacement is linear in the load map. With a correction that
   never sees the map, those stay true after training (the trainer's output scaling is affine, so it keeps them too).
   PER OUTPUT: CORRECTION_OUTPUTS says which outputs may use the correction; the others stay the baseline (only the
   per-output output scaling still trains). Choose it from TRAIN rows you hold back yourself, never from the rows you
   judge the model on. A correction is not free: where the physics is already close, training can make it worse.
   MODES MUST NOT GO DOWN: an RB 2.0 answer whose frequencies decrease from first_mode_hz through modes_hz_10 fails a
   physics validity check and gets no score. The beam fits each mode on its own, so the graph orders them: each mode is
   at least the one below it plus a small gap. The gap matters because Carbon's build rescales every output with the
   mean and spread of the TRAIN rows it picked, after the graph; two equal values could come out the wrong way round.
   The gap is worked out below from the public TRAIN for many such picks, and the 11 mode outputs get NO trained output
   scaling, so the build's pick is the only thing that moves them. Keep both if you change the model.
   STRESSES MUST NOT GO BELOW ZERO (the same kind of check): a very small stress could come out negative after that
   rescaling, so each of the five stress outputs has a small floor in the graph, worked out the same way, and no
   trained output scaling.
   THE PATCH FREQUENCY MUST STAY IN ITS PUBLISHED BAND, 80 to 600 Hz (the same kind of check): with the correction on it
   can leave the band, so the graph's LAST step holds it, after its trained output scaling, inside a range worked out
   the same way. The hold is straight-through: the answer is always inside the band, but training still sees which
   way the unheld value should move, so an answer that overshoots keeps learning (some public TRAIN answers sit
   exactly on 80 or 600 Hz, so answers held at the edge are often right).
3. TRUST: log sigma = log(|prediction| + 0.01 sd) + s + T.V, T = seven features. Carbon trains s and V on the TRAIN
   rows the recipe holds out (train_fraction below 1), few rows, so the head is kept small; the 22 predictions are the
   same with or without it.

Recipe used with it: train_fraction TRAIN_FRACTION, the TRAINING settings below, batch 8.
"""

import sys
from pathlib import Path

import jax
import jax.numpy as jnp
import numpy as np

from carbon.challenge_kit import f08_v2_train as _T

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rb20_beam_baseline as BEAM

FRAMEWORK = "jax"
INPUTS = {"inputs/features": ((29,), "float32")}
BATCH = 8
TRAINING = {
    "steps": 512,
    "batch_size": BATCH,
    "learning_rate": 0.01,
    "weight_decay": 0.01,
    "optimizer_family": "adamw",
    "learning_rate_curve": "cosine",
    "min_learning_rate_ratio": 0.0,
    "clip_norm": 1.0,
}
TRAIN_FRACTION = 0.95
#: True = the build decodes the graph's outputs with the mean and spread of ALL public TRAIN rows (trainer v5, the relaunch
#: versions; door-code 21105), so the margins below are exact for one pick: all rows. False = the older selected-rows decode
#: (trainer v2), covered for GAP_PICKS seeded picks of int(rows x TRAIN_FRACTION) rows.
DECODE_ALL_TRAIN = True
#: False = the learner alone (the baseline replaced by one constant per output): the ablation that shows what physics adds.
USE_PHYSICS = True
#: None = every public TRAIN row feeds the constants (calibration, scales). A held-out study sets the list of rows
#: it may use, so no constant has seen a row it is scored on.
CALIBRATION_ROWS = None
#: None = every output may use the learned correction; [] = none (the baseline alone, through the build); or the list
#: of output numbers (GRADED_OUTPUTS order) that may. SHIPPED: None (on); see the note at the top.
CORRECTION_OUTPUTS = None

# ---------------------------------------------------------------- the public TRAIN (constants only, no stored answers)
_D = _T.load_public_train()
_X = np.asarray(_D["inputs"], np.float64)
_Y = np.asarray(_D["targets"], np.float64)
N_IN, N_OUT = len(_T.INPUT_NAMES), len(_T.GRADED_OUTPUTS)
if (
    _X.shape[1] != N_IN
    or _Y.shape[1] != N_OUT
    or tuple(_T.GRADED_OUTPUTS) != tuple(BEAM.OUTPUTS)
):
    raise ValueError(
        "this starter is written for the 29-input, 22-output RB 2.0 interface"
    )
SIGNED = np.any(
    _Y <= 0, axis=0
)  # which outputs take both signs (a property of the output, not a fitted value)
if CALIBRATION_ROWS is not None:
    _X, _Y = _X[np.asarray(CALIBRATION_ROWS)], _Y[np.asarray(CALIBRATION_ROWS)]
MU = _Y.mean(axis=0).astype(np.float32)
SD = (_Y.std(axis=0) + 1e-12).astype(np.float32)
LOG_Y_MEAN = np.where(
    SIGNED, 0.0, np.log(np.where(SIGNED, 1.0, np.abs(_Y))).mean(axis=0)
).astype(np.float32)
CONSTANT_BASE = np.where(SIGNED, MU, np.exp(LOG_Y_MEAN)).astype(
    np.float32
)  # the learner-only arm's baseline
X_SAFE = _X[0].astype(
    np.float32
)  # stands in for an all-zero padding row, so padding never produces a NaN
_BEAM_TRAIN = np.asarray(jax.jit(BEAM.physics)(jnp.asarray(_X, jnp.float32)))
CALIBRATION = BEAM.calibrate(_BEAM_TRAIN, _Y, np.asarray(_X, np.float32))
N_CELL = 8
_CELL_I = (np.arange(16) // 2).astype(
    np.float32
)  # cell c = i * 2 + j, i = 0..7 along x
_CELL_SIDE = np.where(np.arange(16) % 2 == 0, -1.0, 1.0).astype(
    np.float32
)  # j = 0 below the centre line


def physics(x):
    """(batch, 29) -> (batch, 22): the calibrated beam, native units, no trained weights."""
    return BEAM.apply_calibration(CALIBRATION, BEAM.physics(x), x)


# ---------------------------------------------------------------- modes in order
#: first_mode_hz, then modes_hz_1 to modes_hz_10 (output numbers, lowest first)
MODE_OUTPUTS = (4, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16)
GAP_PICKS = 4096  # how many seeds of the trainer's row pick the gap covers (selected-rows decode only)


def _picks(y):
    """(picks, rows, columns): the TRAIN rows whose mean and spread the build decodes with, one block per pick."""
    if DECODE_ALL_TRAIN:
        return y[None, :, :] if y.ndim == 2 else y[None, :]
    take = int(len(y) * TRAIN_FRACTION)
    return np.stack([y[np.random.default_rng(seed).permutation(len(y))[:take]] for seed in range(GAP_PICKS)])
GAP_ROOM = 1.25  # room on top of the largest gap any of those picks needs
GAP_FLOOR = 5e-4  # and a floor, as a share of the mode below, for float32 rounding


def _mode_gaps():
    """(slope, offset) per neighbouring pair so that mode b >= mode a + max(slope * a + offset, 0) in the graph stays
    in order after the build's output scaling, for every one of GAP_PICKS picks of the held-in TRAIN rows (the build
    takes int(rows x train_fraction) rows by a seeded shuffle and decodes with their mean and spread). For one pick the
    needed gap is linear in a, so the largest over the picks is convex in a and the straight line between its two ends
    is never below it between them. The ends are half the smallest and 1.5 times the largest TRAIN baseline value.
    """
    columns = list(MODE_OUTPUTS)
    y = _Y[:, columns]
    mean, spread = y.mean(axis=0), y.std(axis=0)
    base = np.asarray(
        BEAM.apply_calibration(
            CALIBRATION, jnp.asarray(_BEAM_TRAIN), jnp.asarray(_X, jnp.float32)
        )
    )
    low, high = 0.5 * base[:, columns].min(axis=0), 1.5 * base[:, columns].max(axis=0)
    picked = _picks(y)
    mu, ratio = picked.mean(axis=1), picked.std(axis=1) / spread  # (picks, 11)
    slope, offset = np.zeros(len(columns) - 1), np.zeros(len(columns) - 1)
    for k in range(len(columns) - 1):
        needed = []
        for end in (low[k], high[k]):
            decoded = (
                ratio[:, k] * (end - mean[k]) + mu[:, k]
            )  # mode a after decoding, for every pick
            lowest_b = (
                mean[k + 1] + (decoded - mu[:, k + 1]) / ratio[:, k + 1]
            )  # smallest graph value of mode b
            needed.append(float(np.max(lowest_b - end)))
        slope[k] = (needed[1] - needed[0]) / (high[k] - low[k])
        offset[k] = needed[0] - slope[k] * low[k]
    return slope.astype(np.float32), offset.astype(np.float32)


GAP_SLOPE, GAP_OFFSET = _mode_gaps()

#: the stress outputs the validity check wants at zero or above: three von Mises stresses, two principal stresses
STRESS_OUTPUTS = (2, 3, 6, 18, 19)
STRESS_ROOM = 1.25  # room on top of the largest floor any pick needs
STRESS_TINY = (
    1e-4  # and a floor, as a share of the output's TRAIN mean, for float32 rounding
)


def _stress_floors():
    """The smallest graph value of each stress output that is still zero or above after the build's output scaling, for
    every one of the GAP_PICKS picks: decoded = (value - MEAN) * ratio + mu >= 0 means value >= MEAN - mu / ratio.
    """
    columns = list(STRESS_OUTPUTS)
    y = _Y[:, columns]
    mean, spread = y.mean(axis=0), y.std(axis=0)
    picked = _picks(y)
    needed = np.max(
        mean[None, :] - picked.mean(axis=1) / (picked.std(axis=1) / spread[None, :]),
        axis=0,
    )
    return np.maximum(needed, 0.0).astype(np.float32), np.abs(mean).astype(np.float32)


STRESS_NEEDED, STRESS_MEAN = _stress_floors()

#: the patch frequency the validity check wants inside the published band (gate g5, f08_v2_public.PHYSICS_BAND_HZ)
PATCH_OUTPUT = list(_T.GRADED_OUTPUTS).index("patch_dynamic_frequency_hz")
PATCH_BAND_HZ = (80.0, 600.0)
#: the CLOSED band (door-code 21105: public TRAIN rows sit exactly on 80 and 600 Hz); the gate's 1e-3 rounding allowance
#: (f08_20_dual_pack.ROUNDING_ALLOWANCE) covers float32 rounding at the edges
PATCH_TINY = 0.0 if DECODE_ALL_TRAIN else 1e-4


def _patch_range():
    """The range of the graph's standardised patch frequency z whose value after the build's output scaling stays inside
    the band, for every one of the GAP_PICKS picks: decoded = z * sd + mu (sd, mu of the picked rows) lies in [lo, hi]
    when z lies in [(lo - mu) / sd, (hi - mu) / sd]; the range is the overlap over all picks.
    """
    y = _Y[:, PATCH_OUTPUT]
    picked = _picks(y)
    mu, sd = picked.mean(axis=1), picked.std(axis=1)
    lo, hi = PATCH_BAND_HZ
    margin = PATCH_TINY * (hi - lo)
    low = float(np.max((lo + margin - mu) / sd))
    high = float(np.min((hi - margin - mu) / sd))
    if not low < high:
        raise ValueError(
            "no patch-frequency range survives every pick of the build's output scaling"
        )
    return low, high


#: per-output bounds of the graph's standardised outputs: the patch frequency's range, no bound on the others
Z_LOW, Z_HIGH = np.full(N_OUT, -3e38, np.float32), np.full(N_OUT, 3e38, np.float32)
Z_LOW[PATCH_OUTPUT], Z_HIGH[PATCH_OUTPUT] = _patch_range()
#: 0 for the mode and stress outputs: no trained output gain or offset (see the notes at the top)
SCALED_MASK = (1.0 - np.isin(np.arange(22), MODE_OUTPUTS + STRESS_OUTPUTS)).astype(
    np.float32
)


def ordered_modes(y):
    """(batch, 22) with the mode outputs non-decreasing, each at least the one below plus its gap, and the stress
    outputs at or above their floor."""
    columns = [y[:, j] for j in range(N_OUT)]
    for k, j in enumerate(STRESS_OUTPUTS):
        floor = STRESS_NEEDED[k] * STRESS_ROOM + STRESS_MEAN[k] * STRESS_TINY
        columns[j] = jnp.maximum(columns[j], floor)
    below = columns[MODE_OUTPUTS[0]]
    for k, j in enumerate(MODE_OUTPUTS[1:]):
        gap = (
            jnp.maximum(below * GAP_SLOPE[k] + GAP_OFFSET[k], 0.0) * GAP_ROOM
            + below * GAP_FLOOR
        )
        below = jnp.maximum(columns[j], below + gap)
        columns[j] = below
    return jnp.stack(columns, axis=1)


# ---------------------------------------------------------------- features of the learned part
def design_features(x):
    """(batch, 29) -> (batch, 20) features that do NOT depend on the load map: case numbers and geometry ratios."""
    L, W, t, hr, tr, lr_, rf = (x[:, i] for i in range(7))
    onehot = jnp.maximum(
        1.0 - jnp.abs(x[:, 7:8] - jnp.arange(3, dtype=jnp.float32)[None, :]), 0.0
    )
    ratios = [
        jnp.log(rf / t),
        jnp.log(rf / tr),
        jnp.log(hr / tr),
        jnp.log(L / W),
        jnp.log(hr / t),
        lr_ / L,
    ]
    return jnp.concatenate(
        [x[:, :7], onehot, x[:, 8:11], jnp.log(x[:, 11:12]), jnp.stack(ratios, axis=1)],
        axis=1,
    )


def map_moments(x):
    """(batch, 29) -> (batch, 3): where the load sits along the beam, how spread out it is, which side of the line."""
    L, t = x[:, 0], x[:, 2]
    share = x[:, 12:28]
    pos = (
        t[:, None] + (jnp.asarray(_CELL_I)[None, :] + 0.5) * (L - t)[:, None] / N_CELL
    ) / L[:, None]
    xbar = jnp.sum(share * pos, axis=1)
    spread = jnp.sqrt(
        jnp.maximum(jnp.sum(share * (pos - xbar[:, None]) ** 2, axis=1), 0.0) + 1e-6
    )
    ybar = jnp.sum(share * jnp.asarray(_CELL_SIDE)[None, :], axis=1)
    return jnp.stack([xbar, spread, ybar], axis=1)


# output columns of the baseline: those that cannot depend on the load map, and those the load drives
LOG_FREE = (4, 5, 6)  # first mode, base-shaking displacement, base-shaking stress
LOG_LOAD = (0, 1, 2, 3)  # worst dynamic, static tip, static and dynamic fillet stress
#: the only outputs whose correction may read the load map: the dynamic, fillet and patch ones. NOT the static tip or
#: the tip displacement components (linear in the map), NOT frequencies or base-shaking outputs (map-free).
MAP_OUTPUTS = (0, 2, 3, 17, 18, 19)
N_FREE = 20 + len(LOG_FREE)
N_MAP = 3 + len(LOG_LOAD)
N_FEAT = N_FREE + N_MAP


def _log_columns(p, columns):
    return jnp.log(
        jnp.maximum(jnp.abs(jnp.stack([p[:, j] for j in columns], axis=1)), 1e-12)
    )


def _raw_features(x, p):
    """(batch, N_FEAT): the load-free block first, then the load block. `p` = baseline outputs, or None."""
    if p is None:
        free_log = jnp.zeros((x.shape[0], len(LOG_FREE)), jnp.float32)
        load_log = jnp.zeros((x.shape[0], len(LOG_LOAD)), jnp.float32)
    else:
        free_log, load_log = _log_columns(p, LOG_FREE), _log_columns(p, LOG_LOAD)
    return jnp.concatenate(
        [design_features(x), free_log, map_moments(x), load_log], axis=1
    )


def _train_scales():
    """Mean and spread of every feature over the calibration rows (computed once, when the file loads)."""
    xs = jnp.asarray(_X, jnp.float32)
    base = BEAM.apply_calibration(CALIBRATION, jnp.asarray(_BEAM_TRAIN), xs)
    f = np.asarray(_raw_features(xs, base)).astype(np.float64)
    mean, std = f.mean(axis=0), f.std(axis=0)
    flat = (
        std < 1e-6
    )  # a column that never moves in TRAIN carries nothing: scale 1, so it stays at 0 there
    return mean.astype(np.float32), np.where(flat, 1.0, std).astype(np.float32)


FEAT_MEAN, FEAT_STD = _train_scales()
HIDDEN = 16
# With the beam, the hidden layer and the linear term see only the load-free block, and M reaches MAP_OUTPUTS alone.
# The learner-only ablation has no beam to carry the load, so there everything may read the map.
N_NET = N_FREE if USE_PHYSICS else N_FEAT
MAP_MASK = (
    np.isin(np.arange(N_OUT), MAP_OUTPUTS).astype(np.float32)
    if USE_PHYSICS
    else np.ones(N_OUT, np.float32)
)
CORRECTION_MASK = (
    np.ones(N_OUT, np.float32)
    if CORRECTION_OUTPUTS is None
    else np.isin(
        np.arange(N_OUT), np.asarray(CORRECTION_OUTPUTS, dtype=np.int64)
    ).astype(np.float32)
)
#: what the uncertainty head reads: log damping, the logs of the three load-free baseline outputs, the load-map moments
TRUST_FEATURES = (13, 20, 21, 22, 23, 24, 25)


def _inputs(x):
    """Replace an all-zero padding row (Carbon grades one case per call, zero rows after it) by a fixed safe row."""
    return jnp.where(x[:, :1] > 0.0, x, jnp.asarray(X_SAFE)[None, :])


def baseline_and_features(x):
    x = _inputs(x)
    if USE_PHYSICS:
        base = physics(x)
        raw = _raw_features(x, base)
    else:
        base = jnp.broadcast_to(
            jnp.asarray(CONSTANT_BASE)[None, :], (x.shape[0], N_OUT)
        )
        raw = _raw_features(x, None)
    scaled = jnp.clip((raw - jnp.asarray(FEAT_MEAN)) / jnp.asarray(FEAT_STD), -6.0, 6.0)
    if (
        not USE_PHYSICS
    ):  # no baseline outputs: their feature columns are zero, not "minus the TRAIN mean"
        used = np.ones(N_FEAT, np.float32)
        used[20:N_FREE] = 0.0
        used[N_FREE + 3 :] = 0.0
        scaled = scaled * jnp.asarray(used)
    return base, scaled


# ---------------------------------------------------------------- the model
def init(key):
    k1 = jax.random.split(key, 2)[0]
    return [
        jnp.zeros((N_OUT,), jnp.float32),  # 0: a
        jnp.zeros((N_NET, N_OUT), jnp.float32),  # 1: C
        jax.random.normal(k1, (N_NET, HIDDEN), jnp.float32) * 0.2,  # 2: W1
        jnp.zeros((HIDDEN,), jnp.float32),  # 3: b1
        jnp.zeros((HIDDEN, N_OUT), jnp.float32),  # 4: W2
        jnp.zeros(
            (N_MAP, N_OUT), jnp.float32
        ),  # 5: Cm (the load block, masked to MAP_OUTPUTS)
        jnp.ones((N_OUT,), jnp.float32),  # 6: gain of the standardised output
        jnp.zeros((N_OUT,), jnp.float32),  # 7: offset of the standardised output
        jnp.full(
            (N_OUT,), -3.0, jnp.float32
        ),  # 8: TRUST s (starts at about 5 percent of the prediction)
        jnp.zeros((len(TRUST_FEATURES), N_OUT), jnp.float32),  # 9: TRUST V
    ]


def predict_native(params, x):
    """(batch, 22) predictions in native units from the physics parameters 0..5."""
    a, C, w1, b1, w2, Cm = params[:6]
    base, feats = baseline_and_features(x)
    base = jax.lax.stop_gradient(base)
    net = feats[:, :N_NET]
    r = (
        a
        + net @ C
        + jnp.tanh(net @ w1 + b1) @ w2
        + (feats[:, N_FREE:] @ Cm) * jnp.asarray(MAP_MASK)
    )
    r = r * jnp.asarray(CORRECTION_MASK)
    positive = base * jnp.exp(jnp.clip(r, -8.0, 8.0))
    signed = base * (1.0 + r) if USE_PHYSICS else base + jnp.asarray(SD) * r
    return jnp.where(jnp.asarray(SIGNED)[None, :], signed, positive), feats


def forward(params, x):
    y, feats = predict_native(params, x)
    gain, offset, s, V = params[6:]
    y = ordered_modes(y)
    standard = (y - jnp.asarray(MU)) / jnp.asarray(SD)
    # the trained gain and offset reach every output but the modes and stresses, which keep exactly the standardised value
    z = standard + jnp.asarray(SCALED_MASK) * ((gain - 1.0) * standard + offset)
    # last: the patch frequency held inside its band after the build's output scaling (see the notes at the top).
    # STRAIGHT-THROUGH: the value is exactly the clamped one (the band always holds), but training sees the gradient
    # of the unclamped value, so a row that overshoots the band is still pulled back toward its answer (a plain clamp
    # gives such a row no gradient at all, and training could not fix it).
    held = jnp.minimum(jnp.maximum(z, jnp.asarray(Z_LOW)), jnp.asarray(Z_HIGH))
    z = z + jax.lax.stop_gradient(held - z)
    # the trust operand reads only the physics operand's VALUE (z) and the features, which carry no parameter
    size = jnp.abs(z * jnp.asarray(SD) + jnp.asarray(MU)) + 0.01 * jnp.asarray(SD)
    log_sigma = (
        jnp.log(size) + s + jnp.take(feats, jnp.asarray(TRUST_FEATURES), axis=1) @ V
    )
    return jnp.concatenate([z, log_sigma], axis=-1)
