"""Ribbed Bracket 2.2's ``cad_mass_kg``: EXACT CAD boolean union mass from the inputs (U = 0).

Extends ``f08_20_mass.py`` to compute the exact OpenCASCADE CAD boolean union volume for ``rib_count`` in ``{2, 3}``,
overlapping rib/fillet junctions on narrow plates (``z_solid(y) = max_k z_above_plate(y, y_k, tr, hr, rf)``, union
envelope rather than summing over ``k``), ``0 < relief_length_mm < 6.0``, and relief-slot cuts intersecting the center
rib / fillets up to ``1.0 mm`` above ``z = t`` (``z in [-1, t + 1]`` cutter extrusion).

Pure Python ``math`` only (piecewise 32-point Gauss-Legendre quadrature over exact breakpoints with analytic endpoint
smoothing).
"""

from __future__ import annotations

import math

#: The deck's fixed relief slot (f08_deck_v2 / rb20_physics_baseline).
RELIEF_W_MM = 20.0
RELIEF_R_MM = 3.0
#: Height above the plate top face (z = t) cleared by the relief-slot cutter (f08_deck_v2: extrude from -1 by t + 2).
RELIEF_CLEAR_Z_MM = 1.0
#: kg/m^3 -> t/mm^3 (f08_deck_v2.KG_M3_TO_T_MM3).
KG_M3_TO_T_MM3 = 1e-12
#: The signed table's rho_kg_m3, by alloy_index (6061-T6, 4130-normalized, Ti-6Al-4V-annealed).
RHO_KG_M3 = (2712.6, 7833.4, 4428.8)
#: The inputs the mass reads, by their interface names.
INPUTS = (
    "length_mm",
    "width_mm",
    "thickness_mm",
    "rib_height_mm",
    "rib_thickness_mm",
    "relief_length_mm",
    "fillet_radius_mm",
    "alloy_index",
    "rib_count",
)


class MassRefused(ValueError):
    """The inputs give no mass (a missing or non-finite input, or alloy_index/rib_count out of range)."""


def _finite(value) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return math.isfinite(value)
    if type(value).__module__ == "numpy" and hasattr(value, "item"):
        try:
            return math.isfinite(float(value.item()))
        except (TypeError, ValueError):
            return False
    return False


def _gauss_legendre_nodes_weights(n: int = 32) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """Compute n-point Gauss-Legendre nodes and weights on [-1, 1] in pure Python math."""
    nodes = [0.0] * n
    weights = [0.0] * n
    m = (n + 1) // 2
    for i in range(m):
        x = math.cos(math.pi * (i + 0.75) / (n + 0.5))
        for _ in range(12):
            p0 = 1.0
            p1 = x
            for k in range(2, n + 1):
                pk = ((2.0 * k - 1.0) * x * p1 - (k - 1.0) * p0) / k
                p0, p1 = p1, pk
            dp = n * (x * p1 - p0) / (x * x - 1.0)
            dx = p1 / dp
            x -= dx
            if abs(dx) <= 1e-16:
                break
        p0 = 1.0
        p1 = x
        for k in range(2, n + 1):
            pk = ((2.0 * k - 1.0) * x * p1 - (k - 1.0) * p0) / k
            p0, p1 = p1, pk
        dp = n * (x * p1 - p0) / (x * x - 1.0)
        w = 2.0 / ((1.0 - x * x) * dp * dp)
        nodes[i] = -x
        nodes[n - 1 - i] = x
        weights[i] = w
        weights[n - 1 - i] = w
    return tuple(nodes), tuple(weights)


_GL32_NODES, _GL32_WEIGHTS = _gauss_legendre_nodes_weights(32)


def _rib_centers(width: float, n_ribs: int) -> tuple[float, ...]:
    if n_ribs == 2:
        return (-0.25 * width, 0.25 * width)
    return (-0.25 * width, 0.0, 0.25 * width)


def z_above_plate(y: float, y_k: float, tr: float, hr: float, rf: float) -> float:
    """Height above z = t contributed by rib k centered at y_k and its two quarter-circle fillets."""
    ay = abs(y - y_k)
    half_tr = 0.5 * tr
    if ay <= half_tr:
        return hr
    d = ay - half_tr
    if rf > 0.0 and d < rf:
        u = rf - d
        return rf - math.sqrt(max(0.0, rf * rf - u * u))
    return 0.0


def z_solid(y: float, rib_centers: tuple[float, ...], tr: float, hr: float, rf: float) -> float:
    """CAD boolean union envelope height above z = t at coordinate y."""
    return max(z_above_plate(y, y_k, tr, hr, rf) for y_k in rib_centers)


def _fillet_antiderivative(u: float, rf: float) -> float:
    """Antiderivative of (rf - sqrt(rf^2 - u^2)) with respect to u in [0, rf]."""
    if rf <= 0.0:
        return 0.0
    u = max(0.0, min(rf, u))
    rad = math.sqrt(max(0.0, rf * rf - u * u))
    ratio = max(-1.0, min(1.0, u / rf))
    return rf * u - 0.5 * (u * rad + rf * rf * math.asin(ratio))


def _integrate_z_above_plate_one_side(a: float, b: float, tr: float, hr: float, rf: float) -> float:
    """Exact integral of z_above_plate(y_k + s) over s in [a, b] where 0 <= a <= b."""
    if b <= a:
        return 0.0
    total = 0.0
    half_tr = 0.5 * tr
    # Rib flat region [0, half_tr]
    r0, r1 = max(a, 0.0), min(b, half_tr)
    if r1 > r0:
        total += hr * (r1 - r0)
    # Fillet region [half_tr, half_tr + rf]
    f0, f1 = max(a, half_tr), min(b, half_tr + rf)
    if f1 > f0 and rf > 0.0:
        d0 = f0 - half_tr
        d1 = f1 - half_tr
        u0 = rf - d1
        u1 = rf - d0
        total += _fillet_antiderivative(u1, rf) - _fillet_antiderivative(u0, rf)
    return total


def _solid_volume_mm3(
    length: float,
    width: float,
    thickness: float,
    hr: float,
    tr: float,
    rf: float,
    n_ribs: int,
) -> float:
    """Exact CAD union solid volume before cutting the relief slot."""
    centers = _rib_centers(width, n_ribs)
    half_tr = 0.5 * tr
    # Fast exact path when ribs and fillets do not overlap each other or the plate edges
    min_gap = width / 4.0 if n_ribs == 3 else width / 2.0
    no_overlap = (min_gap >= tr + 2.0 * rf) and (0.25 * width + half_tr + rf <= 0.5 * width)
    if no_overlap:
        return (
            length * width * thickness
            + n_ribs * length * tr * hr
            + 2.0 * n_ribs * length * (1.0 - math.pi / 4.0) * rf * rf
        )

    # General exact Voronoi union integration over [-W/2, W/2]
    boundaries = [-0.5 * width]
    for i in range(len(centers) - 1):
        boundaries.append(0.5 * (centers[i] + centers[i + 1]))
    boundaries.append(0.5 * width)

    above_area = 0.0
    for k, y_k in enumerate(centers):
        cell_lo, cell_hi = boundaries[k], boundaries[k + 1]
        if cell_hi <= cell_lo:
            continue
        # Left of y_k: [cell_lo, min(cell_hi, y_k)] -> d in [y_k - hi, y_k - lo]
        if cell_lo < y_k:
            hi_l = min(cell_hi, y_k)
            above_area += _integrate_z_above_plate_one_side(y_k - hi_l, y_k - cell_lo, tr, hr, rf)
        # Right of y_k: [max(cell_lo, y_k), cell_hi] -> d in [lo - y_k, hi - y_k]
        if cell_hi > y_k:
            lo_r = max(cell_lo, y_k)
            above_area += _integrate_z_above_plate_one_side(lo_r - y_k, cell_hi - y_k, tr, hr, rf)

    return length * (width * thickness + above_area)


def _slot_x_chord(y: float, length: float, lr: float, b: float, r_corner: float) -> float:
    """Exact x-chord of the rounded-rectangle relief slot centered at (L/2, 0), clipped to [0, L]."""
    ay = abs(y)
    if ay >= b:
        return 0.0
    if ay <= b - r_corner:
        hx = 0.5 * lr
    else:
        dy = ay - (b - r_corner)
        hx = (0.5 * lr - r_corner) + math.sqrt(max(0.0, r_corner * r_corner - dy * dy))
    x0 = max(0.0, 0.5 * length - hx)
    x1 = min(length, 0.5 * length + hx)
    return max(0.0, x1 - x0)


def _gl32_sin_subinterval(fn, a: float, b: float) -> float:
    """32-point Gauss-Legendre with analytic sine endpoint transform y = mid + half*sin(pi/2 * s).

    Eliminates sqrt(y - a) / sqrt(b - y) endpoint derivative singularities so GL-32 achieves ~1e-15 accuracy.
    """
    mid = 0.5 * (a + b)
    half = 0.5 * (b - a)
    half_pi = 0.5 * math.pi
    acc = 0.0
    for s_i, w_i in zip(_GL32_NODES, _GL32_WEIGHTS):
        angle = half_pi * s_i
        y = mid + half * math.sin(angle)
        jac = half * half_pi * math.cos(angle)
        acc += w_i * jac * fn(y)
    return acc


def _relief_cut_volume_mm3(
    length: float,
    width: float,
    thickness: float,
    hr: float,
    tr: float,
    relief_l: float,
    rf: float,
    n_ribs: int,
) -> float:
    """Exact volume removed by the relief-slot cutter (extruded over z in [-1, t + 1])."""
    if relief_l <= 0.0 or length <= 0.0 or width <= 0.0 or thickness <= 0.0:
        return 0.0
    lr = min(relief_l, length)
    b = 0.5 * RELIEF_W_MM
    r_corner = min(RELIEF_R_MM, 0.5 * lr, b)
    y_lim = min(b, 0.5 * width)
    centers = _rib_centers(width, n_ribs)
    half_tr = 0.5 * tr

    plate_inside = (b <= 0.5 * width) and (relief_l <= length)
    if plate_inside:
        plate_cut = (lr * RELIEF_W_MM - (4.0 - math.pi) * r_corner * r_corner) * thickness
    else:
        plate_cut = 0.0

    # Check if the slot stays completely clear of all ribs and fillets
    slot_misses_ribs = all(abs(y_k) - half_tr - rf >= y_lim for y_k in centers)
    if plate_inside and slot_misses_ribs:
        return plate_cut

    # Collect exact sorted breakpoints inside [-y_lim, y_lim]
    raw_pts = [-y_lim, 0.0, y_lim, -(b - r_corner), b - r_corner]
    for i in range(len(centers) - 1):
        raw_pts.append(0.5 * (centers[i] + centers[i + 1]))
    for y_k in centers:
        raw_pts.extend(
            (
                y_k,
                y_k - half_tr,
                y_k + half_tr,
                y_k - half_tr - rf,
                y_k + half_tr + rf,
            )
        )
        if rf > RELIEF_CLEAR_Z_MM and hr > RELIEF_CLEAR_Z_MM:
            d_cap = rf - math.sqrt(max(0.0, 2.0 * rf * RELIEF_CLEAR_Z_MM - RELIEF_CLEAR_Z_MM * RELIEF_CLEAR_Z_MM))
            raw_pts.extend((y_k - half_tr - d_cap, y_k + half_tr + d_cap))

    tol = 1e-13 * max(1.0, y_lim)
    pts = sorted(p for p in raw_pts if -y_lim - tol <= p <= y_lim + tol)
    clean_pts = [-y_lim]
    for p in pts:
        pc = max(-y_lim, min(y_lim, p))
        if pc - clean_pts[-1] > tol:
            clean_pts.append(pc)
    if y_lim - clean_pts[-1] > tol:
        clean_pts.append(y_lim)
    elif len(clean_pts) > 1:
        clean_pts[-1] = y_lim

    if plate_inside:
        def integrand(y: float) -> float:
            z_cut = min(RELIEF_CLEAR_Z_MM, z_solid(y, centers, tr, hr, rf))
            if z_cut <= 0.0:
                return 0.0
            return _slot_x_chord(y, length, lr, b, r_corner) * z_cut

        rib_cut = sum(
            _gl32_sin_subinterval(integrand, clean_pts[i], clean_pts[i + 1])
            for i in range(len(clean_pts) - 1)
        )
        return plate_cut + rib_cut

    def full_integrand(y: float) -> float:
        z_cut = thickness + min(RELIEF_CLEAR_Z_MM, z_solid(y, centers, tr, hr, rf))
        return _slot_x_chord(y, length, lr, b, r_corner) * z_cut

    return sum(
        _gl32_sin_subinterval(full_integrand, clean_pts[i], clean_pts[i + 1])
        for i in range(len(clean_pts) - 1)
    )


def cad_mass_kg(inputs) -> float:
    """Exact ``cad_mass_kg`` of one 2.2 design, ``inputs`` = {interface name: value} (extra names are ignored)."""
    if type(inputs) is not dict:
        raise MassRefused("mass_inputs_malformed")
    for name in INPUTS:
        if not _finite(inputs.get(name)):
            raise MassRefused("mass_input_missing_" + name)
    alloy = float(inputs["alloy_index"])
    if alloy not in (0.0, 1.0, 2.0):
        raise MassRefused("mass_alloy_index")
    ribs = float(inputs["rib_count"])
    if ribs not in (2.0, 3.0):
        raise MassRefused("mass_rib_count")
    length, width, thickness, rib_h, rib_t, relief_l, fillet = (
        float(inputs[name]) for name in INPUTS[:7]
    )
    n_ribs = int(ribs)
    vol = _solid_volume_mm3(length, width, thickness, rib_h, rib_t, fillet, n_ribs)
    if relief_l > 0.0:
        vol -= _relief_cut_volume_mm3(length, width, thickness, rib_h, rib_t, relief_l, fillet, n_ribs)
    rho = RHO_KG_M3[int(alloy)] * KG_M3_TO_T_MM3
    return rho * vol * 1000.0


__all__ = [
    "INPUTS",
    "KG_M3_TO_T_MM3",
    "RELIEF_CLEAR_Z_MM",
    "RELIEF_R_MM",
    "RELIEF_W_MM",
    "RHO_KG_M3",
    "MassRefused",
    "cad_mass_kg",
    "z_above_plate",
    "z_solid",
]
