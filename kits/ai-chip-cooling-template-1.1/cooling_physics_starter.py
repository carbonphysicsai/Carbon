"""AI Chip Cooling 1.1 starter: the physics baseline with 5 trainable scale factors.

The public 1D network (cooling_1d_baseline.py) with 5 of its uncertain constants made TRAINABLE as positive scale
factors exp(theta), theta starting at 0 (step 0 = the calibrated network exactly):
  theta0 plate film + half copper (r2c), theta1 die + paste (r12), theta2 heat capacities (c1, c2),
  theta3 hot-spot excess (r_excess), theta4 coolant warming (rise, so the coolant node and the upstream warming).
Each factor is a positive constant that reads no input, so every physics check the network holds by construction still
holds (more heat never cools, more flow or a colder inlet never heats, spot order and y mirror free). The fixed
calibration (a + b x rise, least squares on TRAIN at theta = 0), the PEAK AT LEAST END gap and the margin rule are the
hybrid starter's (cooling_hybrid_starter.py). TRUST: the hybrid starter's head, reading features of the UNTRAINED
network (theta = 0, no parameter), so the trust operand shares no parameter with the physics operand.
Recipe (recipe.json): 256 steps, learning rate 0.01, weight decay 0, batch 8, train fraction 0.973.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cooling_1d_baseline as PHY
import cooling_hybrid_starter as S
import jax
import jax.numpy as jnp

FRAMEWORK = S.FRAMEWORK
INPUTS = S.INPUTS
DT = S.DT
N_THETA = 5


def physics_raw_theta(x, th):
    """S.physics_raw with the 5 scale factors applied to the network's pieces."""
    e = jnp.exp(jnp.clip(th, -1.5, 1.5))
    q = dict(PHY._pieces(x))
    q["r2c"] = q["r2c"] * e[0]
    q["r12"] = q["r12"] * e[1]
    q["c1"] = q["c1"] * e[2]
    q["c2"] = q["c2"] * e[2]
    q["r_excess"] = q["r_excess"] * e[3]
    q["rise"] = q["rise"] * e[4]
    q["coolant"] = q["inlet"] + 0.5 * q["rise"]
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
    die_e = S._interp_rows(t_e, times, die)
    top_e = (
        die_e
        + (p_e + PHY._leak_w(die_e + 273.15)) * (0.5 * q["r_die"])
        + PHY._hottest(q, t_e, p_e)
    )
    peak = jnp.maximum(jnp.max(top, axis=1), jnp.max(top_e, axis=1))
    peak = jnp.maximum(peak, x[:, S.INLET] + x[:, S.OFFSET])
    return jnp.stack([top[:, -1], peak], axis=1)


def init(key):
    return [
        jnp.zeros((N_THETA,), DT),
        jnp.full((3,), -3.0, DT),
        jnp.zeros((len(S.TRUST_FEATURES), 3), DT),
    ]


def forward(params, x):
    th, s, V = params
    x = S._inputs(x)
    inlet = x[:, S.INLET : S.INLET + 1]
    coef = jnp.asarray(S.CALIBRATION, DT)
    temps = (
        inlet + coef[None, :, 0] + coef[None, :, 1] * (physics_raw_theta(x, th) - inlet)
    )
    end, peak = temps[:, 0], temps[:, 1]
    gap = (
        jnp.maximum(end * S.GAP_SLOPE + S.GAP_OFFSET, 0.0) * S.GAP_ROOM
        + jnp.abs(end) * S.GAP_FLOOR
    )
    peak = jnp.maximum(peak, end + gap)
    z = jnp.stack(
        [
            (end - S.MU[0]) / S.SD[0],
            (peak - S.MU[1]) / S.SD[1],
            -(peak - S.MU[1]) / S.SD[1],
        ],
        axis=1,
    )
    # trust: features of the UNTRAINED network (no parameter), and the operand's own value z
    rise0 = jax.lax.stop_gradient(S._rise(x))
    feats = jnp.clip(
        (S._raw_features(x, rise0) - jnp.asarray(S.FEAT_MEAN, DT))
        / jnp.asarray(S.FEAT_STD, DT),
        -6.0,
        6.0,
    )
    e2, p2 = z[:, 0] * S.SD[0] + S.MU[0], z[:, 1] * S.SD[1] + S.MU[1]
    size = jnp.abs(
        jnp.stack([e2 - x[:, S.INLET], p2 - x[:, S.INLET], p2 - x[:, S.INLET]], axis=1)
    ) + 0.01 * jnp.asarray(S.SD, DT)
    log_sigma = (
        jnp.log(size) + s + jnp.take(feats, jnp.asarray(S.TRUST_FEATURES), axis=1) @ V
    )
    return jnp.concatenate([z, log_sigma], axis=-1)
