"""AI chip cooling 1.0 hybrid starter: the 1D thermal network inside the graph, plus a small learned correction.

EXAMPLE ONLY: unscored, never a reference, never on a board. It shows the HYBRID idea: put the physics you can
compute cheaply into the model, and let Carbon's build train only what that physics gets wrong. Change anything.

AS SHIPPED THE CORRECTION IS OFF (CORRECTION_OUTPUTS = []): the calibrated network goes through Carbon's build alone.
On public TRAIN rows held out in 5 folds, the learned correction did not beat that on both temperatures (37 rows is
little to learn from). TRAIN_FRACTION is 0.973: the build picks 36 of the 37 TRAIN rows and holds 1 out for the
trust head. Measured the same way on the public TRAIN: with fewer rows picked (0.8), the network through the build
was less accurate than the same network called directly, above all on peak_top_c, because the build's rescaling (3.
below) and the PEAK AT LEAST END gap both grow when the picked rows differ more from all rows; at 0.973 both stay
small. Judge every change on rows you hold back yourself.

Two files: `cooling_1d_baseline.py` (the physics: a die and cold-plate network from public constants, nothing fitted
to a solve) and this one (the calibration, the learned correction, the uncertainty head, the recipe).

Interface (the ai-chip-cooling 1.0 facts, served by carbon/challenge_kit/data_family_build.py): 50 inputs (float64,
the baseline's INPUT_NAMES order) -> end_of_burst_c, peak_top_c, margin_to_95_c, then 3 trust columns (log sigma,
native units), one `concatenate` of two operands that share no parameter (carbon/level4/trust_head.py).

1. BASELINE (fixed in the graph): the network's die-top temperature on its 225-sample time grid plus the instants
   where two hot spots overlap most, as `cooling_1d_baseline.trace`, with two changes that leave the numbers the same:
   no final sort by time (the peak is a maximum and the end of the burst is the grid's last sample, so nothing needs
   sorting), and the die temperature at those instants read by a linear interpolation written in plain array ops.
   Then a calibration on public TRAIN rows: per temperature, rise over the inlet = a + b x the network's rise, least
   squares, b at least 0.2. No trained weights.
2. LEARNED (trained in Carbon's build from the public TRAIN): rise x exp(r), r = a + F.C + tanh(F.W1 + b1).W2.
   F = the schedule numbers and order-free pooling of the used spots (count, means and maxima of size, x positions,
   |y|, y0 x y1, travel, speed). F never reads a spot's power, the total power, the flow or the inlet temperature,
   so more heat never cools the die and more flow or a colder inlet never heats it (the calibrated network carries
   those), and listing the spots in another order or mirroring every spot in y changes nothing. a, C and W2 start at
   zero, so training starts from the calibrated network. CORRECTION_OUTPUTS says which temperatures may use it.
3. WHAT THE GRAPH HOLDS AFTER THE BUILD: Carbon's build rescales every output with the mean and spread of the TRAIN
   rows it picks, after the graph. So:
   - PEAK AT LEAST END (a validity check: an answer with peak_top_c below end_of_burst_c gets no score): the graph
     keeps the peak at least the end plus a gap, worked out below from the public TRAIN for many such picks, and
     neither output gets a trained output gain.
   - MARGIN = 95 - PEAK: on every public TRAIN row margin_to_95_c is exactly 95 minus peak_top_c, so the graph's
     standardised margin is minus its standardised peak, and that stays exact after any pick's rescaling.
4. TRUST: log sigma = log(rise + 0.01 sd) + s + T.V, T = the logs of the two calibrated rises. Carbon trains s and V
   on the TRAIN rows the recipe holds out (train_fraction below 1; here 1 row), so the head is kept small; the three
   predictions are the same with or without it.

Recipe used with it: train_fraction TRAIN_FRACTION, the TRAINING settings below, batch 8.
"""

import sys
from pathlib import Path

import jax
import jax.numpy as jnp
import numpy as np

from carbon.challenge_kit import data_family_build as _B

# imported before the TRAIN is read: it installs the host's version overlay, which registers this version
from carbon.challenge_kit import version_registry  # noqa: F401

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cooling_1d_baseline as PHY

CHALLENGE, VERSION = "ai-chip-cooling", "1.0"
FRAMEWORK = "jax"
INPUTS = {"inputs/features": ((50,), "float64")}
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
TRAIN_FRACTION = 0.973
#: None = every public TRAIN row feeds the constants (calibration, scales, gap). A held-out study sets the list of
#: rows it may use, so no constant has seen a row it is scored on.
CALIBRATION_ROWS = None
#: None = both temperatures may use the learned correction; [] = none (the calibrated network alone, through the
#: build); or a list of 0 (end_of_burst_c) and 1 (peak_top_c). The margin follows the peak. SHIPPED: [] (off); see
#: the note at the top.
CORRECTION_OUTPUTS = []
OUTPUT_NAMES = ("end_of_burst_c", "peak_top_c", "margin_to_95_c")
LIMIT_C = PHY.THROTTLE_C  # 95 degrees C
INLET = list(PHY.INPUT_NAMES).index("inlet_c")
OFFSET = list(PHY.INPUT_NAMES).index("start_offset_c")
DT = jnp.float64

# ---------------------------------------------------------------- the public TRAIN (constants only, no stored answers)
_D = _B.load_public_train(CHALLENGE, VERSION)
_X = np.asarray(_D["inputs"], np.float64)
_Y = np.asarray(_D["targets"], np.float64)
if _X.shape[1] != len(PHY.INPUT_NAMES) or _Y.shape[1] != len(OUTPUT_NAMES):
    raise ValueError(
        "this starter is written for the 50-input, 3-output AI Chip Cooling interface"
    )
if float(np.max(np.abs(_Y[:, 2] - (LIMIT_C - _Y[:, 1])))) > 1e-6:
    raise ValueError(
        "this starter needs TRAIN rows whose margin is exactly 95 - peak_top"
    )
if CALIBRATION_ROWS is not None:
    _X, _Y = _X[np.asarray(CALIBRATION_ROWS)], _Y[np.asarray(CALIBRATION_ROWS)]
MU = _Y.mean(axis=0)
SD = _Y.std(axis=0) + 1e-12
X_SAFE = _X[
    0
].copy()  # stands in for an all-zero padding row, so padding never produces a NaN


# ---------------------------------------------------------------- the network (cooling_1d_baseline.trace, no sort)
def _interp_rows(t, grid, values):
    """Per row, `values` (batch, s) on the non-decreasing `grid` (batch, s) read at times t (batch, m), linear between
    samples; a time no piece holds takes the last sample."""
    lo, hi = grid[:, None, :-1], grid[:, None, 1:]
    v0, v1 = values[:, None, :-1], values[:, None, 1:]
    tt = t[:, :, None]
    inside = (tt >= lo) & (tt < hi)
    frac = (tt - lo) / jnp.where(hi > lo, hi - lo, 1.0)
    read = jnp.sum(jnp.where(inside, v0 + frac * (v1 - v0), 0.0), axis=2)
    return jnp.where(jnp.any(inside, axis=2), read, values[:, -1:])


def physics_raw(x):
    """(batch, 50) -> (batch, 2): end_of_burst_c and peak_top_c of cooling_1d_baseline.physics, not calibrated."""
    q = PHY._pieces(x)
    power = PHY.BASE_W + (q["p_total"][:, None] - PHY.BASE_W) * q["shape"]
    g12 = 1.0 / q["r12"]
    g2c = 1.0 / q["r2c"]
    a11, a12 = -g12 / q["c1"], g12 / q["c1"]
    a21, a22 = g12 / q["c2"], -(g12 + g2c) / q["c2"]
    tr, det = a11 + a22, a11 * a22 - a12 * a21
    root = jnp.sqrt(jnp.maximum(tr**2 / 4.0 - det, 1e-12))
    lam_a, lam_b = tr / 2.0 + root, tr / 2.0 - root
    r12, r2c, cool = q["r12"], q["r2c"], q["coolant"]

    def steady(u):
        return cool + u * (r2c + r12), cool + u * r2c

    t1, t2 = steady(power[:, 0])
    for _ in range(4):
        t1, t2 = steady(power[:, 0] + PHY._leak_w(t1 + 273.15))

    def step(state, inputs):
        s1, s2 = state
        dt, p_mid = inputs
        u = p_mid + PHY._leak_w(s1 + 273.15)
        e1, e2 = steady(u)
        d1, d2 = s1 - e1, s2 - e2
        ea, eb = jnp.exp(lam_a * dt), jnp.exp(lam_b * dt)
        k = (ea - eb) / (lam_a - lam_b)
        n1 = e1 + eb * d1 + k * ((a11 - lam_b) * d1 + a12 * d2)
        n2 = e2 + eb * d2 + k * (a21 * d1 + (a22 - lam_b) * d2)
        return (n1, n2), n1

    times = q["times"]
    dts = jnp.maximum(times[:, 1:] - times[:, :-1], 0.0)
    mids = 0.5 * (power[:, 1:] + power[:, :-1])
    _, later = jax.lax.scan(
        step, (t1, t2), (jnp.swapaxes(dts, 0, 1), jnp.swapaxes(mids, 0, 1))
    )
    die = jnp.concatenate([t1[:, None], jnp.swapaxes(later, 0, 1)], axis=1)
    top = (
        die
        + (power + PHY._leak_w(die + 273.15)) * (0.5 * q["r_die"])
        + PHY._hottest(q, times, power)
    )
    t_e = PHY._event_times(q)
    p_e = PHY.BASE_W + (q["p_total"][:, None] - PHY.BASE_W) * PHY._shape_at(q, t_e)
    die_e = _interp_rows(t_e, times, die)
    top_e = (
        die_e
        + (p_e + PHY._leak_w(die_e + 273.15)) * (0.5 * q["r_die"])
        + PHY._hottest(q, t_e, p_e)
    )
    peak = jnp.maximum(jnp.max(top, axis=1), jnp.max(top_e, axis=1))
    peak = jnp.maximum(peak, x[:, INLET] + x[:, OFFSET])
    return jnp.stack([top[:, -1], peak], axis=1)


def calibrate(raw, y, x):
    """(2, 2) offset and slope of the rise over the inlet per temperature, least squares on the rows given, slope
    kept at 0.2 or more (a positive slope keeps every physics check)."""
    raw, y = np.asarray(raw, np.float64), np.asarray(y, np.float64)
    inlet = np.asarray(x, np.float64)[:, INLET]
    coef = np.zeros((2, 2))
    for c in range(2):
        u, v = raw[:, c] - inlet, y[:, c] - inlet
        a, b = np.linalg.lstsq(np.stack([np.ones(len(u)), u], axis=1), v, rcond=None)[0]
        if b < 0.2:
            b = 0.2
            a = float(np.mean(v - b * u))
        coef[c] = a, b
    return coef


_RAW_TRAIN = np.asarray(jax.jit(physics_raw)(jnp.asarray(_X, DT)))
CALIBRATION = calibrate(_RAW_TRAIN, _Y, _X)


def physics(x):
    """(batch, 50) -> (batch, 2): the calibrated network, end_of_burst_c and peak_top_c, no trained weights."""
    inlet = x[:, INLET : INLET + 1]
    coef = jnp.asarray(CALIBRATION, DT)
    return inlet + coef[None, :, 0] + coef[None, :, 1] * (physics_raw(x) - inlet)


# ---------------------------------------------------------------- peak at least end, after the build's scaling
GAP_PICKS = 4096  # how many seeds of the trainer's row pick the gap covers
GAP_ROOM = 1.25  # room on top of the largest gap any of those picks needs
GAP_FLOOR = 1e-6  # and a floor, as a share of the end temperature, for rounding


def _nest_gap():
    """(slope, offset) so that peak >= end + max(slope * end + offset, 0) in the graph stays peak >= end after the
    build's output scaling, for every one of GAP_PICKS picks of the held-in TRAIN rows (the build takes
    int(rows x train_fraction) rows by a seeded shuffle and decodes with their mean and spread). For one pick the
    needed gap is linear in end, so the largest over the picks is convex and the straight line between its two ends
    is never below it between them. The ends are half the smallest and 1.5 times the largest calibrated end on TRAIN.
    """
    y = _Y[:, :2]
    mean, spread = y.mean(axis=0), y.std(axis=0)
    inlet = _X[:, INLET]
    base = inlet + CALIBRATION[0, 0] + CALIBRATION[0, 1] * (_RAW_TRAIN[:, 0] - inlet)
    low, high = 0.5 * float(base.min()), 1.5 * float(base.max())
    take = int(len(y) * TRAIN_FRACTION)
    picked = np.stack(
        [
            y[np.random.default_rng(seed).permutation(len(y))[:take]]
            for seed in range(GAP_PICKS)
        ]
    )
    mu, ratio = picked.mean(axis=1), picked.std(axis=1) / spread
    needed = []
    for end in (low, high):
        decoded = ratio[:, 0] * (end - mean[0]) + mu[:, 0]
        lowest_peak = mean[1] + (decoded - mu[:, 1]) / ratio[:, 1]
        needed.append(float(np.max(lowest_peak - end)))
    slope = (needed[1] - needed[0]) / (high - low)
    return slope, needed[0] - slope * low


GAP_SLOPE, GAP_OFFSET = _nest_gap()


# ---------------------------------------------------------------- features of the learned part
def spot_features(x):
    """(batch, 50) -> (batch, 24): the schedule and an order-free, y-mirror-free pooling of the used spots. Never a
    power, the flow or the inlet temperature."""
    spots = x[:, 5:47].reshape(x.shape[0], PHY.N_SLOTS, 7)
    used = spots[:, :, 0] > 0.0
    weight = jnp.where(used, 1.0, 0.0)
    side, x0, y0, x1, y1, speed = (spots[:, :, i] for i in range(1, 7))
    per = [
        side,
        x0,
        x1,
        jnp.abs(y0),
        jnp.abs(y1),
        y0 * y1,
        jnp.abs(x1 - x0),
        jnp.abs(y1 - y0),
        speed,
    ]
    count = jnp.sum(weight, axis=1)
    pooled = [count]
    for value in per:
        pooled.append(jnp.sum(value * weight, axis=1) / jnp.maximum(count, 1.0))
        top = jnp.max(jnp.where(used, value, -1e9), axis=1)
        pooled.append(jnp.where(count > 0.0, top, 0.0))
    return jnp.concatenate([x[:, :5], jnp.stack(pooled, axis=1)], axis=1)


N_NET = 24
TRUST_FEATURES = (24, 25)  # the logs of the two calibrated rises


def _raw_features(x, rise):
    return jnp.concatenate([spot_features(x), jnp.log(rise)], axis=1)


def _rise(x):
    return jnp.maximum(physics(x) - x[:, INLET : INLET + 1], 1e-3)


def _train_scales():
    """Mean and spread of every feature over the calibration rows (computed once, when the file loads)."""
    xs = jnp.asarray(_X, DT)
    f = np.asarray(_raw_features(xs, _rise(xs)), np.float64)
    mean, std = f.mean(axis=0), f.std(axis=0)
    return mean, np.where(std < 1e-9, 1.0, std)


FEAT_MEAN, FEAT_STD = _train_scales()
HIDDEN = 8
CORRECTION_MASK = (
    np.ones(2)
    if CORRECTION_OUTPUTS is None
    else np.isin(np.arange(2), np.asarray(CORRECTION_OUTPUTS, dtype=np.int64)).astype(
        np.float64
    )
)


def _inputs(x):
    """Replace an all-zero padding row (Carbon grades one case per call, zero rows after it) by a fixed safe row."""
    return jnp.where(x[:, :1] > 0.0, x, jnp.asarray(X_SAFE, DT)[None, :])


# ---------------------------------------------------------------- the model
def init(key):
    k1 = jax.random.split(key, 2)[0]
    return [
        jnp.zeros((2,), DT),  # 0: a
        jnp.zeros((N_NET, 2), DT),  # 1: C
        jax.random.normal(k1, (N_NET, HIDDEN), DT) * 0.2,  # 2: W1
        jnp.zeros((HIDDEN,), DT),  # 3: b1
        jnp.zeros((HIDDEN, 2), DT),  # 4: W2
        jnp.full((3,), -3.0, DT),  # 5: TRUST s (starts at about 5 percent of the rise)
        jnp.zeros((len(TRUST_FEATURES), 3), DT),  # 6: TRUST V
    ]


def predict_native(params, x):
    """(batch, 3) predictions in native units from the parameters 0..4, and the scaled features."""
    a, C, w1, b1, w2 = params[:5]
    x = _inputs(x)
    inlet = x[:, INLET : INLET + 1]
    rise = jax.lax.stop_gradient(_rise(x))
    feats = jnp.clip(
        (_raw_features(x, rise) - jnp.asarray(FEAT_MEAN, DT))
        / jnp.asarray(FEAT_STD, DT),
        -6.0,
        6.0,
    )
    net = feats[:, :N_NET]
    r = (a + net @ C + jnp.tanh(net @ w1 + b1) @ w2) * jnp.asarray(CORRECTION_MASK, DT)
    temps = inlet + rise * jnp.exp(jnp.clip(r, -2.0, 2.0))
    end, peak = temps[:, 0], temps[:, 1]
    gap = (
        jnp.maximum(end * GAP_SLOPE + GAP_OFFSET, 0.0) * GAP_ROOM
        + jnp.abs(end) * GAP_FLOOR
    )
    peak = jnp.maximum(peak, end + gap)
    return jnp.stack([end, peak, LIMIT_C - peak], axis=1), feats


def forward(params, x):
    y, feats = predict_native(params, x)
    s, V = params[5:]
    z_end = (y[:, 0] - MU[0]) / SD[0]
    z_peak = (y[:, 1] - MU[1]) / SD[1]
    # the margin is minus the peak in standard units: exact after any pick's rescaling (see the notes at the top)
    z = jnp.stack([z_end, z_peak, -z_peak], axis=1)
    # the trust operand reads only the physics operand's VALUE (z) and the features, which carry no parameter
    inlet = _inputs(x)[:, INLET]
    # read from z itself, never from z_end or z_peak: a value computed before the operand carries its parameters
    end, peak = z[:, 0] * SD[0] + MU[0], z[:, 1] * SD[1] + MU[1]
    size = jnp.abs(
        jnp.stack([end - inlet, peak - inlet, peak - inlet], axis=1)
    ) + 0.01 * jnp.asarray(SD, DT)
    log_sigma = (
        jnp.log(size) + s + jnp.take(feats, jnp.asarray(TRUST_FEATURES), axis=1) @ V
    )
    return jnp.concatenate([z, log_sigma], axis=-1)
