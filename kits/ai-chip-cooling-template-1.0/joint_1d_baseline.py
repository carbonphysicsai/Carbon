"""AI Chip Cooling hybrid starter: the PHYSICS BASELINE, a 1D thermal resistance network (die + cold plate).

EXAMPLE ONLY: unscored, never a reference, never on a board. Every constant is a textbook value or a number the public
AI Chip Cooling kit and the public cold-plate code already print; none is fitted to a
solve. Simple by choice.

Interface: one row of 50 float32 numbers in INPUT_NAMES order -> 5 outputs in OUTPUTS order (degC, degC, degC, s, K).

The network, from the die top down:
1. TWO HEAT NODES: silicon die (plus half the paste), copper spreader (plus the other half). Die 20 x 20 x 0.5 mm,
   paste 20 x 20 x 0.125 mm, copper 30 x 30 x 2 mm. Leakage heat is read from the kit's law at the die temperature.
2. THE COLD PLATE as one conductance: 50 channels 0.3 x 2.0 mm with 0.3 mm fins under a 1 mm base; laminar developing
   flow (Nu = 6.1 + 0.0668 Gz / (1 + 0.04 Gz^(2/3))), fin efficiency, PG25 at 40 C. It rises with flow.
3. THE COOLANT warms with the burst-mean power (the plate sees the burst mean): the die node cools to inlet + half the
   rise, and a point at die x sees the rise upstream of it (the flow runs along +x).
4. HOT SPOTS: each spot adds the excess of a 45-degree spreading cone (die, paste, copper, film) over the whole-die
   path, times its power now. Its footprint is widened by the 1 mm die mesh cell. The die-top maximum is the average
   plus the worst spot position (spots that overlap add). The centred 19 mm background spot adds no excess.
5. TIME: the pulse shape of the public deck (burst at 20 s; each pulse ramps over ramp_fraction of itself and holds;
   two pulses split the on-time with gap_s between). 225 samples, each step solved exactly for the two nodes, PLUS
   the instants where two spots overlap most (each pair's x and y crossings and the tent maxima between them), where
   the die-top maximum is read with the die node interpolated. Moving spots cross in well under one step, so a fixed
   grid alone misses that peak by chance (check bar G5 failed 1.42 K on 29 Nov with the grid only).

WHAT A CORRECTION MUST KEEP (the AI Chip Cooling physics checks; this baseline holds each by construction):
- SPOT ORDER: the 6 spot slots can be listed in any order. Read spots only through order-free pooling (sums, maxima,
  or features of spot sets), never slot by slot.
- MIRROR IN Y: flipping every spot's y0 and y1 together changes nothing (the plate is symmetric across the flow; it is
  NOT symmetric along x). Use only features that survive that flip (|y|, y gaps, y times y).
- MORE SPOT HEAT never lowers a temperature; MORE FLOW or COLDER INLET never raises one. The easy way: scale the
  baseline's temperature RISE over the inlet by exp(r), where r never reads a peak_w, p_total_w, flow_lpm or inlet_c.
- margin_to_95_c is 95 - peak_top_c exactly. time_to_throttle_s is read off the temperature trace (0.0 if never).
- Physics view, to check on data and not a gate: start_offset_c has no effect on the burst (the die settles in well
  under 1 s and the burst starts at 20 s).
`calibrate` fits 6 constants (offset and slope of the rise, 3 temperature outputs) on the rows it is given: call it
inside each fold.
"""

import jax
import jax.numpy as jnp
import numpy as np

SCHED = ("on_time_s", "ramp_fraction", "pulses", "gap_s", "start_offset_c")
SPOT_FIELDS = ("peak_w", "side_mm", "x0_mm", "y0_mm", "x1_mm", "y1_mm", "speed_mm_s")
N_SLOTS = 6
INPUT_NAMES = (
    *SCHED,
    *(f"s{k}_{f}" for k in range(1, N_SLOTS + 1) for f in SPOT_FIELDS),
    "p_total_w",
    "inlet_c",
    "flow_lpm",
)
OUTPUTS = (
    "end_of_burst_c",
    "peak_burst_c",
    "peak_top_c",
    "time_to_throttle_s",
    "margin_to_95_c",
)
THROTTLE_C = 95.0
TEMPS = 3  # the first three outputs are temperatures

# ---------------------------------------------------------------- constants (SI), none fitted to a solve
BURST_START_S, BASE_W = 20.0, 7.90  # the public deck's burst start and idle power
A_DIE, T_DIE, K_SI, RHO_SI, CP_SI = 4.0e-4, 5.0e-4, 115.0, 2330.0, 750.0
T_TIM, K_TIM, RHO_TIM, CP_TIM = 1.25e-4, 5.0, 2500.0, 1000.0
SIDE_CU, T_CU, K_CU, RHO_CU, CP_CU = 3.0e-2, 2.0e-3, 390.0, 8960.0, 385.0
SIDE_DIE = 2.0e-2
N_CH, W_CH, W_FIN, DEPTH, T_BASE, L_CH = 50, 3.0e-4, 3.0e-4, 2.0e-3, 1.0e-3, 3.0e-2
NU_FD = 6.1  # fully developed laminar, aspect about 0.15 (textbook)
MESH_CELL = 1.0e-3  # the die top is read on a 1 mm mesh at the kit's level
# PG25 at 313.15 K from carbon/cold_plate/domain.py polynomials
T_PROP = 313.15
PG25 = {
    "rho": (
        471.83672241567854,
        5.3710481851085525,
        -0.01615703005055183,
        1.4345731910287373e-05,
    ),
    "cp": (2927.6100828735266, 4.2380574169872585, -0.002916907594152528),
    "kappa": (
        0.33130560354466126,
        -0.0005363884701318896,
        5.322835865529474e-06,
        -6.495569444909945e-09,
    ),
    "mu": (
        11.809225533760118,
        -0.19835015412139706,
        0.0013929060738771873,
        -5.23132660955004e-06,
        1.1076921123177383e-08,
        -1.2533006110289745e-11,
        5.917954657407082e-15,
    ),
}
# the kit's leakage law (vendor/law/leak_bt31_signed.json): die volumetric power, W/m3, at 280..500 K every 10 K
LEAK_T0, LEAK_DT = 280.0, 10.0
LEAK_Q = np.array(
    [
        1524276.0522264717,
        2814461.084868405,
        5000000.0,
        8577827.39552263,
        14256400.62706137,
        23019371.86346979,
        36200210.656430975,
        55567831.07474896,
        83422974.12983812,
        122704805.46391124,
        177106922.89861238,
        251201738.13047725,
        350572008.0693602,
        481948147.4678577,
        653349856.3356652,
        874230541.7267711,
        1155623000.6926715,
        1510284855.1795557,
        1952842285.3332968,
        2499930689.6261444,
        3170331002.9495883,
        3985100522.0430393,
        4967697216.432027,
    ],
    np.float32,
)
V_DIE = A_DIE * T_DIE
# samples per ramp, per hold and in the gap: 225 in all. The 60-sample grid (13, 13, 8) let a 4x finer grid move a
# peak by 0.82 K (check bar G5, 0.5 K; a run of 27 Nov), so the grid is 4x finer.
N_RAMP, N_HOLD, N_GAP = 49, 49, 29
# The 49 grid then failed G5 by 1.42 K against 193 while 13 and 49 (nested grids) agreed: the peak is a spot crossing
# between samples, not the trace. EVENTS adds the crossing instants (the check turns it off only for planted P5).
EVENTS = True


def _prop(name):
    value = 0.0
    for c in reversed(PG25[name]):
        value = value * T_PROP + c
    return value


RHO_F, CP_F, K_F, MU_F = (_prop(n) for n in ("rho", "cp", "kappa", "mu"))


def _leak_w(t_k):
    """Die leakage power (W) at die temperature t_k (K): the table, linear between points, held flat outside."""
    knots = LEAK_T0 + LEAK_DT * jnp.arange(len(LEAK_Q) - 1, dtype=jnp.float32)
    frac = jnp.clip((t_k[..., None] - knots) / LEAK_DT, 0.0, 1.0)
    steps = jnp.asarray(LEAK_Q[1:] - LEAK_Q[:-1])
    return (LEAK_Q[0] + jnp.sum(frac * steps, axis=-1)) * V_DIE


def _plate_h(flow_lpm):
    """Heat transfer coefficient referred to the 30 x 30 mm face, W/m2K: developing laminar channels with fins."""
    v = jnp.maximum(flow_lpm, 0.1) / 60000.0 / (N_CH * W_CH * DEPTH)
    d_h = 2.0 * W_CH * DEPTH / (W_CH + DEPTH)
    gz = (RHO_F * v * d_h / MU_F) * (MU_F * CP_F / K_F) * d_h / L_CH
    h_ch = (NU_FD + 0.0668 * gz / (1.0 + 0.04 * gz ** (2.0 / 3.0))) * K_F / d_h
    mh = jnp.sqrt(2.0 * h_ch / (K_CU * W_FIN)) * DEPTH
    wetted = (W_CH + 2.0 * DEPTH * jnp.tanh(mh) / mh) / (W_CH + W_FIN)
    return 1.0 / (1.0 / (h_ch * wetted) + T_BASE / K_CU)


def _cone(t, k, a):
    """Resistance of a square 45-degree cone: top side a, height t."""
    return t / (k * a * (a + 2.0 * t))


def _pieces(x):
    """Per-row network constants and spot data."""
    on, ramp, pulses, gap = (x[:, i] for i in range(4))
    spots = x[:, 5 : 5 + 7 * N_SLOTS].reshape(x.shape[0], N_SLOTS, 7)
    p_total, inlet, flow = x[:, 47], x[:, 48], x[:, 49]
    h = _plate_h(flow)
    spread = jnp.sqrt(K_CU * T_CU / h)  # lateral spreading length in the copper
    side_eff = jnp.minimum(SIDE_DIE + spread, SIDE_CU)
    r_die = T_DIE / (K_SI * A_DIE)
    r_tim = T_TIM / (K_TIM * A_DIE)
    r_cu = T_CU / (K_CU * (0.5 * (SIDE_DIE + side_eff)) ** 2)
    r_film = 1.0 / (h * side_eff**2)
    r12 = 0.5 * r_die + r_tim + 0.5 * r_cu
    r2c = 0.5 * r_cu + r_film
    c_tim = RHO_TIM * CP_TIM * A_DIE * T_TIM
    c1 = RHO_SI * CP_SI * V_DIE + 0.5 * c_tim
    c2 = RHO_CU * CP_CU * SIDE_CU**2 * T_CU + 0.5 * c_tim
    # hot spots
    peak, side = spots[:, :, 0], spots[:, :, 1] * 1e-3
    used = peak > 0.0
    a0 = jnp.sqrt(side**2 + MESH_CELL**2)
    a1 = a0 + 2.0 * T_DIE
    a2 = a1 + 2.0 * T_TIM
    a3 = jnp.minimum(a2 + 2.0 * T_CU, SIDE_CU)
    r_local = (
        _cone(T_DIE, K_SI, a0)
        + _cone(T_TIM, K_TIM, a1)
        + _cone(T_CU, K_CU, a2)
        + 1.0 / (h[:, None] * jnp.minimum(a3 + spread[:, None], SIDE_CU) ** 2)
    )
    r_whole = r_die + r_tim + r_cu + r_film
    r_excess = jnp.where(used, jnp.maximum(r_local - r_whole[:, None], 0.0), 0.0)
    # time grid: (ramp, hold) of pulse 1, the gap, (ramp, hold) of pulse 2 (zero long when there is one pulse)
    two = jnp.clip(pulses - 1.0, 0.0, 1.0)
    dur = on / jnp.maximum(pulses, 1.0)
    dur2, gap2 = dur * two, gap * two
    up, held = jnp.linspace(0.0, 1.0, N_RAMP), jnp.linspace(0.0, 1.0, N_HOLD)
    ones, zeros = jnp.ones(N_HOLD), jnp.zeros(N_GAP)

    def pulse(start, length):
        t_up = start[:, None] + length[:, None] * ramp[:, None] * up[None, :]
        t_hold = start[:, None] + length[:, None] * (
            ramp[:, None] + (1.0 - ramp[:, None]) * held[None, :]
        )
        return jnp.concatenate([t_up, t_hold], axis=1)

    start1 = jnp.full_like(on, BURST_START_S)
    end1 = start1 + dur
    start2 = end1 + gap2
    t_gap = end1[:, None] + gap2[:, None] * jnp.linspace(0.0, 1.0, N_GAP)[None, :]
    times = jnp.concatenate(
        [pulse(start1, dur), t_gap, pulse(start2, dur2)], axis=1
    )  # (b, 60)
    shape = jnp.concatenate([up, ones, zeros, up, ones])[None, :]
    shape = jnp.broadcast_to(shape, times.shape)
    end = start2 + dur2
    # the plate sees the burst-mean power
    window = jnp.maximum(end - BURST_START_S, 1e-3)
    energy_up = (p_total - BASE_W) * (dur + dur2) * (1.0 - 0.5 * ramp)
    mean_w = BASE_W + energy_up / window
    mdot = RHO_F * jnp.maximum(flow, 0.1) / 60000.0
    rise = mean_w / (mdot * CP_F)
    return {
        "r_die": r_die,
        "r12": r12,
        "r2c": r2c,
        "c1": c1,
        "c2": c2,
        "spots": spots,
        "used": used,
        "a0": a0,
        "r_excess": r_excess,
        "times": times,
        "shape": shape,
        "p_total": p_total,
        "inlet": inlet,
        "rise": rise,
        "coolant": inlet + 0.5 * rise,
        "end": end,
        "ramp": ramp,
        "dur": dur,
        "start1": start1,
        "start2": start2,
        "dur2": dur2,
    }


def _shape_at(q, t):
    """Pulse shape (0..1) at times t (batch, m), the same law the grid samples."""
    ramp = q["ramp"][:, None]

    def one(start, length):
        rise = jnp.maximum(length[:, None] * ramp, 1e-9)
        up = jnp.clip((t - start[:, None]) / rise, 0.0, 1.0)
        inside = (
            (t >= start[:, None])
            & (t <= (start + length)[:, None])
            & (length[:, None] > 0.0)
        )
        return jnp.where(inside, up, 0.0)

    return jnp.maximum(one(q["start1"], q["dur"]), one(q["start2"], q["dur2"]))


def _travel(q):
    """Seconds each spot moves after the burst start (batch, 6); it then stays at its end point."""
    spots = q["spots"]
    x0, y0, x1, y1, speed = (spots[:, :, i] for i in (2, 3, 4, 5, 6))
    length = jnp.sqrt((x1 - x0) ** 2 + (y1 - y0) ** 2)
    travel = length / jnp.maximum(speed, 1e-6)
    return jnp.clip(
        jnp.minimum(travel, (q["end"] - BURST_START_S)[:, None]), 1e-6, None
    )


def _hottest(q, times, power):
    """Worst spot position excess over the die-top average at times (batch, m) with total power (batch, m)."""
    spots = q["spots"]
    peak, x0, y0, x1, y1 = (spots[:, :, i] for i in (0, 2, 3, 4, 5))
    travel = _travel(q)
    frac = jnp.clip(
        (times[:, :, None] - BURST_START_S) / travel[:, None, :], 0.0, 1.0
    )  # (b, m, 6)
    px = (x0[:, None, :] + frac * (x1 - x0)[:, None, :]) * 1e-3
    py = (y0[:, None, :] + frac * (y1 - y0)[:, None, :]) * 1e-3
    share = (
        peak / jnp.maximum(q["p_total"], 1.0)[:, None]
    )  # idle power splits over spots as peak power does
    spot_w = share[:, None, :] * power[:, :, None]
    heat = (
        spot_w * q["r_excess"][:, None, :]
    )  # excess rise each spot makes at its own centre, (b, m, 6)
    half = 0.5 * (q["a0"][:, None, :, None] + q["a0"][:, None, None, :])  # (b, 1, 6, 6)
    # at_centre below: all spots seen at centre k, (b, m, 6)
    near_x = jnp.clip(
        1.0 - jnp.abs(px[:, :, :, None] - px[:, :, None, :]) / half, 0.0, 1.0
    )
    near_y = jnp.clip(
        1.0 - jnp.abs(py[:, :, :, None] - py[:, :, None, :]) / half, 0.0, 1.0
    )
    at_centre = jnp.sum(near_x * near_y * heat[:, :, None, :], axis=3)
    bulk = q["rise"][:, None, None] * (
        px / SIDE_CU
    )  # coolant warmer downstream (die x along the flow)
    candidate = jnp.where(q["used"][:, None, :], at_centre + bulk, -1e6)
    background = q["rise"][:, None] * (
        0.5 * SIDE_DIE / SIDE_CU
    )  # the downstream die edge with no spot
    return jnp.maximum(jnp.max(candidate, axis=2), background)


_PAIR_I, _PAIR_J = np.triu_indices(N_SLOTS, 1)


def _event_times(q):
    """(batch, 15 pairs x 3 motion pieces x 6) instants in [burst start, end - 1 ms] where a spot pair overlaps most.

    On each piece between the two stop times both spots move straight at fixed speed, so the pair offset is linear in
    time and its overlap tent (1 - |dx|/h)(1 - |dy|/h) peaks at dx = 0, at dy = 0, or at the vertex of one of its 4
    sign pieces. Every candidate is clipped into its piece; extra instants only add true samples of the same curve.
    Built from unordered pairs and both y signs, so slot order and the y mirror leave the set unchanged.
    """
    spots = q["spots"]
    x0, y0, x1, y1 = (spots[:, :, i] for i in (2, 3, 4, 5))
    tau = _travel(q)
    stop = BURST_START_S + tau
    i, j = _PAIR_I, _PAIR_J
    last = jnp.maximum(q["end"] - 1e-3, BURST_START_S)[:, None]
    si, sj = jnp.minimum(stop[:, i], last), jnp.minimum(stop[:, j], last)
    bounds = jnp.stack(
        [
            jnp.broadcast_to(BURST_START_S, si.shape),
            jnp.minimum(si, sj),
            jnp.maximum(si, sj),
            jnp.broadcast_to(last, si.shape),
        ],
        axis=-1,
    )  # (b, 15, 4)
    lo, hi = bounds[..., :3], bounds[..., 1:]
    mid = 0.5 * (lo + hi)

    def at(c0, c1, k, t):  # mm
        f = jnp.clip((t - BURST_START_S) / tau[:, k][..., None], 0.0, 1.0)
        return c0[:, k][..., None] + f * (c1 - c0)[:, k][..., None]

    def vel(c0, c1, k, t):  # mm/s
        return jnp.where(
            t < stop[:, k][..., None], ((c1 - c0) / tau)[:, k][..., None], 0.0
        )

    dx = at(x0, x1, i, lo) - at(x0, x1, j, lo)
    dy = at(y0, y1, i, lo) - at(y0, y1, j, lo)
    vx = vel(x0, x1, i, mid) - vel(x0, x1, j, mid)
    vy = vel(y0, y1, i, mid) - vel(y0, y1, j, mid)
    h = (0.5 * (q["a0"][:, i] + q["a0"][:, j]) * 1e3)[..., None]  # mm

    def safe(v):
        return jnp.where(jnp.abs(v) > 1e-9, v, 1e-9)

    cands = [lo - dx / safe(vx), lo - dy / safe(vy)]
    for sx in (1.0, -1.0):
        for sy in (1.0, -1.0):
            big_a, a = 1.0 - sx * dx / h, -sx * vx / h
            big_b, b = 1.0 - sy * dy / h, -sy * vy / h
            cands.append(lo - (a * big_b + b * big_a) / safe(2.0 * a * b))
    t = jnp.nan_to_num(
        jnp.stack(cands, axis=-1), nan=BURST_START_S, posinf=1e9, neginf=-1e9
    )
    t = jnp.clip(t, lo[..., None], hi[..., None])
    return t.reshape(t.shape[0], -1)


def trace(x):
    """(batch, 50) -> (times (batch, s) s, die-top maximum (batch, s) degC), sorted in time;
    s = 2 (N_RAMP + N_HOLD) + N_GAP grid samples, plus 270 spot crossing instants when EVENTS.
    """
    q = _pieces(x)
    power = (
        BASE_W + (q["p_total"][:, None] - BASE_W) * q["shape"]
    )  # total electrical power at each sample
    g12 = 1.0 / q["r12"]
    g2c = 1.0 / q["r2c"]
    a11, a12 = -g12 / q["c1"], g12 / q["c1"]
    a21, a22 = g12 / q["c2"], -(g12 + g2c) / q["c2"]
    tr, det = a11 + a22, a11 * a22 - a12 * a21
    root = jnp.sqrt(jnp.maximum(tr**2 / 4.0 - det, 1e-12))
    lam_a, lam_b = tr / 2.0 + root, tr / 2.0 - root  # both negative, lam_a the slow one
    r12, r2c, cool = q["r12"], q["r2c"], q["coolant"]

    def steady(u):
        return cool + u * (r2c + r12), cool + u * r2c

    t1, t2 = steady(power[:, 0])
    for _ in range(4):  # idle power plus leakage at the idle die temperature
        t1, t2 = steady(power[:, 0] + _leak_w(t1 + 273.15))

    def step(state, inputs):
        s1, s2 = state
        dt, p_mid = inputs
        u = p_mid + _leak_w(s1 + 273.15)
        e1, e2 = steady(u)
        d1, d2 = s1 - e1, s2 - e2
        ea, eb = jnp.exp(lam_a * dt), jnp.exp(lam_b * dt)
        k = (ea - eb) / (lam_a - lam_b)  # exp(A dt) = eb I + k (A - lam_b I)
        n1 = e1 + eb * d1 + k * ((a11 - lam_b) * d1 + a12 * d2)
        n2 = e2 + eb * d2 + k * (a21 * d1 + (a22 - lam_b) * d2)
        return (n1, n2), n1

    dts = jnp.maximum(q["times"][:, 1:] - q["times"][:, :-1], 0.0)
    mids = 0.5 * (power[:, 1:] + power[:, :-1])
    _, later = jax.lax.scan(
        step, (t1, t2), (jnp.swapaxes(dts, 0, 1), jnp.swapaxes(mids, 0, 1))
    )
    die = jnp.concatenate([t1[:, None], jnp.swapaxes(later, 0, 1)], axis=1)  # (b, s)
    top_avg = die + (power + _leak_w(die + 273.15)) * (0.5 * q["r_die"])
    times, top = q["times"], top_avg + _hottest(q, q["times"], power)
    if not EVENTS:
        return times, top
    # spot crossing instants: die node interpolated on the grid, power from the same pulse law
    t_e = _event_times(q)
    p_e = BASE_W + (q["p_total"][:, None] - BASE_W) * _shape_at(q, t_e)
    die_e = jax.vmap(jnp.interp)(t_e, times, die)
    top_e = (
        die_e
        + (p_e + _leak_w(die_e + 273.15)) * (0.5 * q["r_die"])
        + _hottest(q, t_e, p_e)
    )
    all_t = jnp.concatenate([times, t_e], axis=1)
    all_top = jnp.concatenate([top, top_e], axis=1)
    # events sit before end - 1 ms, so the last sample stays the grid end (end_of_burst unchanged)
    order = jnp.argsort(all_t, axis=1, stable=True)
    return jnp.take_along_axis(all_t, order, axis=1), jnp.take_along_axis(
        all_top, order, axis=1
    )


def _throttle_time(times, top):
    """First crossing of 95 C, linear between samples (absolute deck time, s); 0.0 when never reached."""
    over = top >= THROTTLE_C
    first = jnp.argmax(over, axis=1)
    before = jnp.maximum(first - 1, 0)
    pick = lambda a, i: jnp.take_along_axis(a, i[:, None], axis=1)[:, 0]
    t1, t0 = pick(times, first), pick(times, before)
    v1, v0 = pick(top, first), pick(top, before)
    span = jnp.where(v1 > v0, v1 - v0, 1.0)
    cross = t0 + jnp.clip((THROTTLE_C - v0) / span, 0.0, 1.0) * (t1 - t0)
    return jnp.where(jnp.any(over, axis=1), jnp.where(first == 0, t1, cross), 0.0)


def _outputs(x, times, top):
    initial = x[:, 48] + x[:, 4]
    end_of_burst = top[:, -1]
    peak_burst = jnp.max(top, axis=1)
    peak_top = jnp.maximum(peak_burst, initial)
    return jnp.stack(
        [
            end_of_burst,
            peak_burst,
            peak_top,
            _throttle_time(times, top),
            THROTTLE_C - peak_top,
        ],
        axis=1,
    )


def physics(x):
    """(batch, 50) -> (batch, 5), no fitted or trained weights."""
    times, top = trace(x)
    return _outputs(x, times, top)


def calibrate(base, y, x):
    """Fit on the rows given (call it inside each fold): base (n, 5) = physics(x), y (n, 5) truth, x (n, 50).

    For each temperature output: y - inlet = a + b (base - inlet), least squares, b kept >= 0.2 (a positive slope keeps
    every physics check). The time and margin truths are 0.0 fills off the limit part, so they are never fitted.
    """
    base, y, inlet = (
        np.asarray(base, np.float64),
        np.asarray(y, np.float64),
        np.asarray(x, np.float64)[:, 48],
    )
    coef = np.zeros((TEMPS, 2))
    for c in range(TEMPS):
        u, v = base[:, c] - inlet, y[:, c] - inlet
        design = np.stack([np.ones(len(u)), u], axis=1)
        a, b = np.linalg.lstsq(design, v, rcond=None)[0]
        if b < 0.2:
            b = 0.2
            a = float(np.mean(v - b * u))
        coef[c] = a, b
    return {"coef": coef.astype(np.float32)}


def _calibrated(cal, x, times, top):
    coef = jnp.asarray(cal["coef"])
    inlet = x[:, 48]
    raw = _outputs(x, times, top)
    temps = (
        inlet[:, None]
        + coef[None, :, 0]
        + coef[None, :, 1] * (raw[:, :TEMPS] - inlet[:, None])
    )
    curve = (
        inlet[:, None] + coef[1, 0] + coef[1, 1] * (top - inlet[:, None])
    )  # peak_burst's constants on the trace
    return jnp.stack(
        [
            temps[:, 0],
            temps[:, 1],
            temps[:, 2],
            _throttle_time(times, curve),
            THROTTLE_C - temps[:, 2],
        ],
        axis=1,
    )


def apply_calibration(cal, base, x):
    """The calibrated baseline (batch, 5). `base` is accepted for the RB file's shape; the trace is recomputed because
    the throttle time is read off the calibrated trace."""
    del base
    return _calibrated(cal, x, *trace(x))


def baseline(cal, x):
    """(batch, 50) -> (batch, 5): the calibrated network, solving the trace once."""
    return _calibrated(cal, x, *trace(x))
