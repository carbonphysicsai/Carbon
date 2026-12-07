"""Ribbed Bracket 2.0 hybrid starter: the PHYSICS BASELINE (an in-graph beam) for the 29-input interface.

EXAMPLE ONLY: unscored, never a reference, never on a board. Textbook factors (Timoshenko kappa = 5/6, thin-rectangle
torsion constant, nominal fillet stress) are examples, not exam science.

Interface (f08_v2_train INPUT_NAMES / GRADED_OUTPUTS): one input row of 29 float32 numbers
(length, width, thickness, rib height, rib thickness, relief length, fillet radius [mm], alloy_index 0/1/2, payload kg,
load angle deg, load position in gap, damping ratio, map_share_00..15, rib_count) -> 22 float32 outputs.

The beam is the REV 4 starter's (exam-rb, 24 Nov: 8 elements, 6 DOF a node, composite section, consistent mass, the
payload as a point mass on the pad, root clamped, modes by Cholesky + eigh, dynamics by modal superposition) with:
1. THE LOAD MAP. The 1 N load is no longer a point force at the pad. Cell c = i x 2 + j covers
   x in [t + i (L - t) / 8, t + (i + 1) (L - t) / 8] and y in [-YG, 0] (j = 0) or [0, YG] (j = 1), with
   YG = W / 4 - tr / 2 - rf - 0.5 mm, on the plate top face z = t, direction (0, sin a, cos a). Each cell carries
   its share as two Gauss points along x at the cell's y centre (work-equivalent nodal loads, Hermite shapes).
2. RIB COUNT. n equal ribs evenly spaced from -W / 4 to +W / 4: area, bending, torsion and mass scale with n.
3. The dynamic grid includes the case's own low modes, so a lightly damped peak is not stepped over.
4. All 22 outputs come from the beam (the 3 patch outputs from principal stresses at the same fillet lines).

THE STRUCTURE A CORRECTION MUST KEEP (the exam's physics checks are exact identities of the physics):
- LINEAR_IN_MAP (static tip and the two tip displacement components) are linear in the map shares. A correction may
  scale them by a factor of the 12 case inputs only (or one factor per map cell), never of the map shares or of any
  map-dependent value.
- MAP_FREE (first mode, modes 1 to 10, the two base-excitation outputs) do not see the load map. A correction to them
  may read only the 12 case inputs and the baseline's own MAP_FREE values.
- rib_count is constant in the public TRAIN: no learned or fitted term may read it (it carries no information there,
  and a min-max scale of it divides by zero). Only the physics reads it.

`calibrate` is a closed-form fit on PUBLIC TRAIN rows that keeps both identities: linear columns get ONE scale factor;
the others get log|y| = c0 + c1 log|beam| (+ 3 fillet ratios for the stress columns).
"""

import jax
import jax.numpy as jnp
import numpy as np

CASE_NAMES = (
    "length_mm",
    "width_mm",
    "thickness_mm",
    "rib_height_mm",
    "rib_thickness_mm",
    "relief_length_mm",
    "fillet_radius_mm",
    "alloy_index",
    "payload_mass_kg",
    "load_angle_deg",
    "load_position_in_gap",
    "damping_ratio",
)
INPUT_NAMES = (*CASE_NAMES, *(f"map_share_{i:02d}" for i in range(16)), "rib_count")
OUTPUTS = (
    "worst_dynamic_mm_per_n",
    "static_tip_mm_per_n",
    "static_fillet_stress_mpa_per_n",
    "dynamic_fillet_stress_mpa_per_n",
    "first_mode_hz",
    "worst_dynamic_base_mm_per_g",
    "dynamic_fillet_stress_base_mpa_per_g",
    *(f"modes_hz_{i}" for i in range(1, 11)),
    "patch_dynamic_frequency_hz",
    "patch_dynamic_max_principal_at_vm_frequency",
    "patch_static_max_principal",
    "tip_static_displacement_mm_per_n_0",
    "tip_static_displacement_mm_per_n_1",
)
LINEAR_IN_MAP = (
    "static_tip_mm_per_n",
    "tip_static_displacement_mm_per_n_0",
    "tip_static_displacement_mm_per_n_1",
)
MAP_FREE = (
    "first_mode_hz",
    "worst_dynamic_base_mm_per_g",
    "dynamic_fillet_stress_base_mpa_per_g",
    *(f"modes_hz_{i}" for i in range(1, 11)),
)
STRESS = (
    "static_fillet_stress_mpa_per_n",
    "dynamic_fillet_stress_mpa_per_n",
    "dynamic_fillet_stress_base_mpa_per_g",
    "patch_dynamic_max_principal_at_vm_frequency",
    "patch_static_max_principal",
)

# ---------------------------------------------------------------- fixed physics constants
NE, NN = 8, 9
NDOF = 6 * NN
NX, NY, NCELL = 8, 2, 16
ALLOY = np.array(
    [
        [68.26e3, 0.33, 2712.6e-12],
        [199.95e3, 0.32, 7833.4e-12],
        [110.32e3, 0.31, 4428.8e-12],
    ],
    np.float32,
)
KAPPA, RELIEF_W, PAD_Y, PAD_MARGIN, G_ACC = 5.0 / 6.0, 20.0, 10.0, 0.5, 9806.65
GRID = (2.0 * np.pi * np.geomspace(80.0, 600.0, 240)).astype(np.float32)  # rad/s
N_PEAK_MODES = 16
PHASES = np.linspace(0.0, 2.0 * np.pi, 32, endpoint=False).astype(np.float32)
GAUSS = np.array([-0.5, 0.5], np.float32) / np.sqrt(
    np.float32(3.0)
)  # in units of the cell length


def _embed():
    """Constant one-hot maps: element block -> element 12 DOFs, element -> global DOFs."""
    blocks = {}
    for name, dofs in (("ax", (0,)), ("tor", (5,)), ("lat", (1, 2)), ("ver", (3, 4))):
        idx = [d for d in dofs] + [6 + d for d in dofs]
        e = np.zeros((len(idx), 12), np.float32)
        e[np.arange(len(idx)), idx] = 1.0
        blocks[name] = e
    p = np.zeros((NE, 12, NDOF), np.float32)
    for k in range(NE):
        p[k, np.arange(12), 6 * k + np.arange(12)] = 1.0
    return blocks, p


_BLK, _P = _embed()
_TIP_ROWS = np.eye(NDOF, dtype=np.float32)[6 * (NN - 1) : 6 * NN]
_RZ = np.zeros(NDOF - 6, np.float32)
_RZ[3::6] = 1.0  # rigid z translation of the free nodes (base excitation)
_CELL_I = (np.arange(NCELL) // NY).astype(np.float32)  # c = i x 2 + j
_CELL_J = (np.arange(NCELL) % NY).astype(np.float32)
# Hermite bending blocks as sums of h powers: K = EI/((1+ph) h^3) (K0 + h K1 + h^2 (K2 + ph Q2)), M = m h/420 sum h^p Mp
_K0 = np.array(
    [[12, 0, -12, 0], [0, 0, 0, 0], [-12, 0, 12, 0], [0, 0, 0, 0]], np.float32
)
_K1 = np.array([[0, 6, 0, 6], [6, 0, -6, 0], [0, -6, 0, -6], [6, 0, -6, 0]], np.float32)
_K2 = np.array([[0, 0, 0, 0], [0, 4, 0, 2], [0, 0, 0, 0], [0, 2, 0, 4]], np.float32)
_Q2 = np.array([[0, 0, 0, 0], [0, 1, 0, -1], [0, 0, 0, 0], [0, -1, 0, 1]], np.float32)
_M0 = np.array(
    [[156, 0, 54, 0], [0, 0, 0, 0], [54, 0, 156, 0], [0, 0, 0, 0]], np.float32
)
_M1 = np.array(
    [[0, 22, 0, -13], [22, 0, 13, 0], [0, 13, 0, -22], [-13, 0, -22, 0]], np.float32
)
_M2 = np.array([[0, 0, 0, 0], [0, 4, 0, -3], [0, 0, 0, 0], [0, -3, 0, 4]], np.float32)
_BAR_K = np.array([[1, -1], [-1, 1]], np.float32)
_BAR_M = np.array([[2, 1], [1, 2]], np.float32) / 6.0


def _thin(a, b):
    lo, hi = jnp.minimum(a, b), jnp.maximum(a, b)
    return hi * lo**3 * (1.0 / 3.0 - 0.21 * (lo / hi) * (1.0 - lo**4 / (12.0 * hi**4)))


def _section(W, t, hr, tr, n, relief):
    """Composite section (batch): area, centroid z, I_y, I_z, J. relief = plate narrowed by the 20 mm slot."""
    pw = W - RELIEF_W if relief else W
    a_p, a_r = pw * t, tr * hr
    area = a_p + n * a_r
    zb = (a_p * t / 2.0 + n * a_r * (t + hr / 2.0)) / area
    iy = (
        pw * t**3 / 12.0
        + a_p * (t / 2.0 - zb) ** 2
        + n * (tr * hr**3 / 12.0 + a_r * (t + hr / 2.0 - zb) ** 2)
    )
    if relief:
        side = (W - RELIEF_W) / 2.0
        yc = RELIEF_W / 2.0 + side / 2.0
        iz = 2.0 * (t * side**3 / 12.0 + side * t * yc**2)
    else:
        iz = t * W**3 / 12.0
    # ONE spacing rule for every rib count, the plain beam default: n equal ribs evenly spaced over [-W/4, W/4]
    # (one rib sits at 0). The sum of their squared offsets is (W/4)^2 x n (n + 1) / (3 (n - 1)) for n >= 2.
    spread = jnp.where(n > 1.5, n * (n + 1.0) / (3.0 * jnp.maximum(n - 1.0, 1.0)), 0.0)
    iz = iz + n * (hr * tr**3 / 12.0) + a_r * (W / 4.0) ** 2 * spread
    J = _thin(pw, t) + n * _thin(tr, hr)
    return area, zb, iy, iz, J


def load_from_points(xp, yp, weight, h, dz, angle):
    """Work-equivalent nodal load (batch, NDOF) of point loads weight x (0, sin a, cos a) at (xp, yp, z = t).

    xp, yp, weight: (batch, points). h: (batch,) element length. dz: (batch,) t - centroid z. angle: (batch,) rad.
    Linear in ``weight``.
    """
    sa, ca = jnp.sin(angle)[:, None, None], jnp.cos(angle)[:, None, None]
    k = jnp.arange(NE, dtype=jnp.float32)[None, None, :]
    s = (xp / h[:, None])[:, :, None] - k  # (b, p, NE)
    inside = (s >= 0.0) & ((s < 1.0) | (k >= NE - 1.5))
    mask = jnp.where(inside, 1.0, 0.0)
    hh = h[:, None, None]
    n1 = 1.0 - 3.0 * s**2 + 2.0 * s**3
    n2 = hh * (s - 2.0 * s**2 + s**3)
    n3 = 3.0 * s**2 - 2.0 * s**3
    n4 = hh * (s**3 - s**2)
    twist = ca * yp[:, :, None] - sa * dz[:, None, None]
    zero = jnp.zeros_like(s)
    row = jnp.stack(
        [
            zero,
            sa * n1,
            sa * n2,
            ca * n1,
            ca * n2,
            twist * (1.0 - s),
            zero,
            sa * n3,
            sa * n4,
            ca * n3,
            ca * n4,
            twist * s,
        ],
        axis=3,
    )  # (b, p, NE, 12)
    elem = jnp.sum(
        row * (weight[:, :, None] * mask)[:, :, :, None], axis=1
    )  # (b, NE, 12)
    return jnp.einsum("bki,kij->bj", elem, jnp.asarray(_P))


def map_points(L, W, t, tr, rf, shares):
    """The 32 load points of the 16-cell map: (xp, yp, weight), each (batch, 32)."""
    dx = (L - t) / NX
    yg = W / 4.0 - tr / 2.0 - rf - PAD_MARGIN
    ci, cj = jnp.asarray(_CELL_I), jnp.asarray(_CELL_J)
    xc = t[:, None] + dx[:, None] * (ci[None, :] + 0.5)
    yc = (cj[None, :] - 0.5) * yg[:, None]
    xp = jnp.concatenate([xc + float(g) * dx[:, None] for g in GAUSS], axis=1)
    yp = jnp.concatenate([yc, yc], axis=1)
    return xp, yp, jnp.concatenate([shares, shares], axis=1) / 2.0


def physics(x):
    """(batch, 29) -> (batch, 22) beam outputs in real units (no fitted or trained weights)."""
    L, W, t, hr, tr, lr, rf = (x[:, i] for i in range(7))
    onehot = jnp.maximum(
        1.0 - jnp.abs(x[:, 7:8] - jnp.arange(3, dtype=jnp.float32)[None, :]), 0.0
    )  # exact 0/1/2
    props = onehot @ jnp.asarray(ALLOY)
    E, nu, rho = props[:, 0], props[:, 1], props[:, 2]
    payload, ang, gpos, zeta = (
        x[:, 8] / 1000.0,
        jnp.deg2rad(x[:, 9]),
        x[:, 10],
        x[:, 11],
    )
    shares, ribs = x[:, 12:28], x[:, 28]
    G = E / (2.0 * (1.0 + nu))
    h = L / NE
    A, zb, iy, iz, J = _section(W, t, hr, tr, ribs, False)
    Ar, _, iyr, izr, Jr = _section(W, t, hr, tr, ribs, True)
    fil = 2.0 * ribs * (1.0 - jnp.pi / 4.0) * rf**2
    # relief coverage fraction of each element (stiffness blended by compliance, mass linearly)
    x0 = h[:, None] * jnp.arange(NE, dtype=jnp.float32)[None, :]
    a_, b_ = (L - lr)[:, None] / 2.0, (L + lr)[:, None] / 2.0
    f = (
        jnp.clip(jnp.minimum(x0 + h[:, None], b_) - jnp.maximum(x0, a_), 0.0, None)
        / h[:, None]
    )

    def blend(full, rel):
        return 1.0 / ((1.0 - f) / full[:, None] + f / rel[:, None])

    EA, GJ = E[:, None] * blend(A, Ar), G[:, None] * blend(J, Jr)
    EIy, EIz = E[:, None] * blend(iy, iyr), E[:, None] * blend(iz, izr)
    m = rho[:, None] * ((1.0 - f) * (A + fil)[:, None] + f * (Ar + fil)[:, None])
    ip = rho[:, None] * ((1.0 - f) * (iy + iz)[:, None] + f * (iyr + izr)[:, None])
    hh = h[:, None, None, None]

    def bend(EI, Ash):
        ph = (12.0 * EI / (KAPPA * G[:, None] * Ash[:, None] * h[:, None] ** 2))[
            ..., None, None
        ]
        core = _K0 + hh * _K1 + hh**2 * (_K2 + ph * _Q2)
        return (EI[..., None, None] / ((1.0 + ph) * hh**3)) * core

    mb = (m[..., None, None] * hh / 420.0) * (_M0 + hh * _M1 + hh**2 * _M2)
    kel = (
        jnp.einsum("bk,ia,ij,jc->bkac", EA / h[:, None], _BLK["ax"], _BAR_K, _BLK["ax"])
        + jnp.einsum(
            "bk,ia,ij,jc->bkac", GJ / h[:, None], _BLK["tor"], _BAR_K, _BLK["tor"]
        )
        + jnp.einsum("bkij,ia,jc->bkac", bend(EIz, A), _BLK["lat"], _BLK["lat"])
        + jnp.einsum("bkij,ia,jc->bkac", bend(EIy, A), _BLK["ver"], _BLK["ver"])
    )
    mel = (
        jnp.einsum("bk,ia,ij,jc->bkac", m * h[:, None], _BLK["ax"], _BAR_M, _BLK["ax"])
        + jnp.einsum(
            "bk,ia,ij,jc->bkac", ip * h[:, None], _BLK["tor"], _BAR_M, _BLK["tor"]
        )
        + jnp.einsum("bkij,ia,jc->bkac", mb, _BLK["lat"], _BLK["lat"])
        + jnp.einsum("bkij,ia,jc->bkac", mb, _BLK["ver"], _BLK["ver"])
    )
    K = jnp.einsum("kai,zkab,kbj->zij", _P, kel, _P)
    M = jnp.einsum("kai,zkab,kbj->zij", _P, mel, _P)
    # payload mass at the pad (the pad sits where load_position_in_gap puts it; the LOAD is the map, not the pad)
    ypad = gpos * (W / 4.0 - tr / 2.0 - rf - PAD_Y / 2.0 - PAD_MARGIN)
    dz = t - zb
    e_ = jnp.asarray(_TIP_ROWS)  # constant unit rows of the tip node's 6 DOFs
    T0 = e_[0][None, :] - dz[:, None] * e_[4][None, :] - ypad[:, None] * e_[2][None, :]
    T1 = e_[1][None, :] - dz[:, None] * e_[5][None, :]
    T2 = e_[3][None, :] + ypad[:, None] * e_[5][None, :]
    M = M + payload[:, None, None] * (
        T0[:, :, None] * T0[:, None, :]
        + T1[:, :, None] * T1[:, None, :]
        + T2[:, :, None] * T2[:, None, :]
    )
    Kf, Mf = K[:, 6:, 6:], M[:, 6:, 6:]  # root node clamped
    # FLEXIBILITY form (float32-safe for the low modes): K = Lk Lk^T, C = Lk^-1 M Lk^-T, C y = mu y, omega^2 = 1/mu.
    Lk = jnp.linalg.cholesky(Kf)
    Li = jnp.linalg.solve(
        Lk, jnp.broadcast_to(jnp.eye(NDOF - 6, dtype=jnp.float32), Kf.shape)
    )
    mu, Y = jnp.linalg.eigh(Li @ Mf @ jnp.swapaxes(Li, 1, 2))
    mu = jnp.maximum(mu, 1e-30)
    Phi = (jnp.swapaxes(Li, 1, 2) @ Y) / jnp.sqrt(mu)[
        :, None, :
    ]  # mass-normalised modes
    w = 1.0 / jnp.sqrt(mu)  # eigh gives mu ascending, so w is DESCENDING
    w_up = w[:, ::-1]
    xp, yp, wp = map_points(L, W, t, tr, rf, shares)
    force = load_from_points(xp, yp, wp, h, dz, ang)[:, 6:]
    q = jnp.einsum("bji,bjk,bk->bi", Li, Li, force)  # K^-1 f = Li^T Li f
    static_tip = jnp.sum(T2[:, 6:] * q, axis=1)
    tip_x = jnp.sum(T0[:, 6:] * q, axis=1)
    tip_y = jnp.sum(T1[:, 6:] * q, axis=1)
    # stress at the patch start x = t inside element 0 (node 0 clamped: only node-1 DOFs move)
    xi = t / h
    d2 = jnp.stack(
        [(6.0 - 12.0 * xi) / h**2, (-2.0 + 6.0 * xi) / h], axis=1
    )  # N3'', N4'' for (w2, w2')
    yf = jnp.stack(
        [W / 4.0 - tr / 2.0, W / 4.0 + tr / 2.0], axis=1
    )  # |y| of the outer fillet lines

    def stress_ops(vec):  # vec: (b, free) -> sigma (b, 4) and tau (b,) per unit of vec
        u, v, sv, wv, sw, phi = (vec[:, k] for k in range(6))
        sig_ax = E * u / h
        curv_w = d2[:, 0] * wv + d2[:, 1] * sw
        curv_v = d2[:, 0] * v + d2[:, 1] * sv
        sig = (
            sig_ax[:, None]
            - E[:, None] * dz[:, None] * curv_w[:, None]
            + jnp.concatenate(
                [-E[:, None] * yf * curv_v[:, None], E[:, None] * yf * curv_v[:, None]],
                axis=1,
            )
        )
        return sig, G * phi / h * t

    st_sig, st_tau = stress_ops(q)
    vm_static = jnp.max(jnp.sqrt(st_sig**2 + 3.0 * st_tau[:, None] ** 2), axis=1)
    # the largest principal MAGNITUDE over the four fillets. The signed form s/2 + sqrt(s^2/4 + tau^2) cancels to 0 in
    # float32 when every fillet is in compression with little torsion; a beam also cannot say where the patch is in tension.
    pr_static = jnp.max(
        jnp.abs(st_sig) / 2.0 + jnp.sqrt(st_sig**2 / 4.0 + st_tau[:, None] ** 2), axis=1
    )
    PhiT = jnp.swapaxes(Phi, 1, 2)  # (b, modes, free)
    gam_f = jnp.einsum("bmf,bf->bm", PhiT, force)
    gam_b = -G_ACC * jnp.einsum("bmf,bfg,g->bm", PhiT, Mf, jnp.asarray(_RZ))
    tipz = jnp.einsum("bf,bfm->bm", T2[:, 6:], Phi)
    s_m, t_m = jax.vmap(stress_ops, in_axes=2, out_axes=(2, 1))(
        Phi
    )  # (b, 4, modes), (b, modes)
    # frequency grid: the fixed band grid plus the case's own low modes, clipped into the band
    own = jnp.clip(w_up[:, :N_PEAK_MODES], float(GRID[0]), float(GRID[-1]))
    om = jnp.concatenate(
        [jnp.broadcast_to(jnp.asarray(GRID), (x.shape[0], GRID.shape[0])), own], axis=1
    )
    den = (w[:, None, :] ** 2 - om[:, :, None] ** 2) ** 2 + (
        2.0 * zeta[:, None, None] * w[:, None, :] * om[:, :, None]
    ) ** 2
    hre = (w[:, None, :] ** 2 - om[:, :, None] ** 2) / den  # (b, grid, modes)
    him = -(2.0 * zeta[:, None, None] * w[:, None, :] * om[:, :, None]) / den

    def tip_peak(gam):
        re, im = jnp.einsum("bgm,bm->bg", hre, gam * tipz), jnp.einsum(
            "bgm,bm->bg", him, gam * tipz
        )
        return jnp.max(jnp.sqrt(re**2 + im**2), axis=1)

    def stress_response(gam):
        sr = jnp.einsum("bgm,bsm->bgs", hre, s_m * gam[:, None, :])
        si = jnp.einsum("bgm,bsm->bgs", him, s_m * gam[:, None, :])
        qr = jnp.einsum("bgm,bm->bg", hre, t_m * gam)
        qi = jnp.einsum("bgm,bm->bg", him, t_m * gam)
        a = sr**2 + 3.0 * qr[..., None] ** 2
        c = si**2 + 3.0 * qi[..., None] ** 2
        bb = -(sr * si + 3.0 * (qr * qi)[..., None])
        lam_max = (a + c) / 2.0 + jnp.sqrt(
            ((a - c) / 2.0) ** 2 + bb**2
        )  # worst over phase
        per_freq = jnp.max(jnp.sqrt(lam_max), axis=2)  # (b, grid)
        return per_freq, sr, si, qr, qi

    vm_f, sr, si, qr, qi = stress_response(gam_f)
    peak = jnp.argmax(vm_f, axis=1)
    pick = peak[:, None]
    dyn_freq = jnp.take_along_axis(om, pick, axis=1)[:, 0] / (2.0 * jnp.pi)
    sr_k = jnp.take_along_axis(sr, pick[:, :, None], axis=1)[:, 0, :]  # (b, 4)
    si_k = jnp.take_along_axis(si, pick[:, :, None], axis=1)[:, 0, :]
    qr_k = jnp.take_along_axis(qr, pick, axis=1)
    qi_k = jnp.take_along_axis(qi, pick, axis=1)
    cth, sth = jnp.cos(jnp.asarray(PHASES)), jnp.sin(jnp.asarray(PHASES))
    sig_th = (
        sr_k[:, :, None] * cth[None, None, :] - si_k[:, :, None] * sth[None, None, :]
    )  # (b, 4, phases)
    tau_th = (qr_k * cth[None, :] - qi_k * sth[None, :])[:, None, :]
    pr_dyn = jnp.max(sig_th / 2.0 + jnp.sqrt(sig_th**2 / 4.0 + tau_th**2), axis=(1, 2))
    vm_b = stress_response(gam_b)[0]
    freqs = w_up / (2.0 * jnp.pi)
    deck = [
        tip_peak(gam_f),
        static_tip,
        vm_static,
        jnp.max(vm_f, axis=1),
        freqs[:, 0],
        tip_peak(gam_b),
        jnp.max(vm_b, axis=1),
    ]
    return jnp.stack(
        [
            *deck,
            *(freqs[:, i] for i in range(1, 11)),
            dyn_freq,
            pr_dyn,
            pr_static,
            tip_x,
            tip_y,
        ],
        axis=1,
    )


# ---------------------------------------------------------------- closed-form calibration on PUBLIC TRAIN
def _kt(x):
    t, hr, tr, rf = x[:, 2], x[:, 3], x[:, 4], x[:, 6]
    return jnp.stack([jnp.log(rf / t), jnp.log(rf / tr), jnp.log(hr / tr)], axis=1)


def calibrate(beam, y, x):
    """Fit on public rows: beam (n, 22) = physics(x), y (n, 22) real units, x (n, 29). Deterministic numpy.

    Returns {"coef": (22, 5) float32, "scale": (22,) float32, "linear": (22,) bool}.
    """
    beam = np.asarray(beam, np.float64)
    y = np.asarray(y, np.float64)
    kt = np.asarray(_kt(jnp.asarray(x, jnp.float32)), np.float64)
    coef = np.zeros((len(OUTPUTS), 5))
    scale = np.ones(len(OUTPUTS))
    linear = np.array([name in LINEAR_IN_MAP for name in OUTPUTS])
    for c, name in enumerate(OUTPUTS):
        p, v = beam[:, c], y[:, c]
        if linear[c]:
            use = np.abs(p) > 1e-12 * np.median(np.abs(p))
            scale[c] = np.median(
                v[use] / p[use]
            )  # ONE factor: keeps the column linear in the map
            continue
        if not (np.all(p > 0) and np.all(v > 0)):
            raise ValueError("a log-calibrated column is not positive: " + name)
        cols = [np.ones(len(v)), np.log(p)]
        if name in STRESS:
            cols += [kt[:, 0], kt[:, 1], kt[:, 2]]
        design = np.stack(cols, axis=1)
        sol, *_ = np.linalg.lstsq(design, np.log(v), rcond=None)
        coef[c, : len(sol)] = sol
    return {
        "coef": coef.astype(np.float32),
        "scale": scale.astype(np.float32),
        "linear": linear,
    }


def apply_calibration(cal, beam, x):
    """The calibrated baseline (batch, 22), jax-traceable."""
    coef, linear = jnp.asarray(cal["coef"]), jnp.asarray(cal["linear"])
    lp = jnp.log(jnp.maximum(jnp.where(linear[None, :], 1.0, beam), 1e-20))
    z = coef[None, :, 0] + coef[None, :, 1] * lp + _kt(x) @ coef[:, 2:5].T
    return jnp.where(
        linear[None, :], beam * jnp.asarray(cal["scale"])[None, :], jnp.exp(z)
    )


def baseline(cal, x):
    """(batch, 29) -> (batch, 22): the calibrated beam. This is the hybrid's physics part."""
    return apply_calibration(cal, physics(x), x)
