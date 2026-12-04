"""DRAFT (joint stage B, 22 Nov 2026): Cooling's MULTI-CHANNEL plate case (intended path
carbon/cold_plate/multichannel.py). WRAP, not edit: domain.py, openfoam.py, mesh_family.py and analysis*.py stay
byte-unchanged, so every existing version's bytes and records are untouched. No module global is swapped here.

The case: N whole channel periods side by side across y (N = `n_channels`, task default 8, HUMAN_INPUT for any
version), plate width W = N * p with p = channel_width + fin_width. Layout across y, from the plate edge y = 0:

    half fin (f/2) | channel w | fin f | channel w | ... | channel w | half fin (f/2)

so every channel is whole and both plate edges are solid copper. The outer y faces join the existing `lid` patch
(type wall in blockMesh; solid T zeroGradient in the solid changeDictionaryDict), i.e. they are adiabatic and no field
file needs a new entry. Base / channel / lid layers in z and the flow along x are the counted cell's.

Flow: the plate flow heat_load_w / 1000 * flow_lpm_per_kw / 60000 m^3/s, split equally over the N channels of area
w * depth, one uniform inlet velocity for all channels.

REV 3 (exam-joint, 23 Nov 2026; model-eval 5358 fix (A), root cause exam-joint 5344): OPT-IN STRIP SHARE. With
`strip_share=True` the N-channel strip carries ITS SHARE of the plate: heat and flow x s, s = W / L (W = N p, L = the
footprint), so the strip's heat flux and inlet velocity equal the 1-period domain's (domain.derived). Without it every
text and record is byte-identical to REV 2 (4373e078). read_plate follows the case record's `strip_share`, and adds
the fluid temperature range over EVERY fluid cell (fluid_t_min_c / fluid_t_max_c) for the property-basis gate.

REV 2 (exam-joint J2a, 22 Nov 2026; joint redesign J2a, model-eval 14:55:21Z / 23:24:30Z): OPT-IN common pressure drop.
With `inlet_dp_pa` given, every channel sees the SAME static pressure drop instead of the same inlet velocity: the fluid
inlet U becomes pressureInletOutletVelocity and the inlet p_rgh becomes fixedValue (outlet p_rgh + inlet_dp_pa); the
outlet is unchanged. The flow split then follows each channel's own resistance (mu(T)), which is what J2b measures.
inlet_dp_pa is a CASE input, never a constant here: J2b takes it from the same design's equal-velocity solve
(read_plate pressure_drop_pa), so no new value is set. Without inlet_dp_pa every text and record is byte-identical to
REV 1 (0485da61). read_plate adds `outlet_flow_share_last_cell` (per-channel share of the last-column mass flow).

Heat map: a 2-D Gaussian hot spot over the plate footprint L x W,

    q(x, y) = qavg (1 + a gx(x) gy(y)) / sbar,   qavg = heat_load_w / (L W),
    gx = exp(-((x - xc) / wx)^2 / 2),  gy = exp(-((y - yc) / wy)^2 / 2),
    sbar = 1 + a mean(gx) mean(gy)  (separable, erf closed forms as domain.hotspot_shape),
    a such that max q / qavg = hotspot_ratio (the centre lies on the footprint, so max gx gy = 1).

New inputs: `hotspot_y_mm` (0..W, measured from the plate edge y = 0) and `hotspot_width_y_mm` (PROPOSED box only).

Construction: `block_mesh` writes the blockMeshDict here (same structure as openfoam.block_mesh: grid vertices,
hex blocks, openfoam.CELLS scaled by resolution, same wall gradings; 2N + 1 y intervals). Every OTHER file comes
from openfoam.files (or mesh_family.files) of a 1-period base case with hotspot_ratio forced to 1, and only the text
spots listed in `TEXT_EDITS` are replaced, each by an exact-count string replacement that refuses (ValueError) if the
base text no longer has the expected spot. The solver command list changes in one entry (`COMMANDS`).

`read_plate` is a pure read of a solved case (no OpenFOAM run). The counted `analysis.analyze_case` must NOT be used on
these cases: it hard-codes the half-cell width and half-channel face area (see README).

DEVELOPMENT only: no qualification, LIVE or reward authority. No value here is a production threshold.
"""

from __future__ import annotations

import bisect
import json
import math
from collections import defaultdict
from pathlib import Path

from . import analysis, analysis_graded, domain, openfoam
from . import mesh_family as _mf

HOTSPOT_Y = "hotspot_y_mm"
HOTSPOT_WIDTH_Y = "hotspot_width_y_mm"
INPUTS = domain.INPUTS + (HOTSPOT_Y, HOTSPOT_WIDTH_Y)
#: The task's default channel count. HUMAN_INPUT: no version value is registered.
N_CHANNELS_DEFAULT = 8
#: PROPOSED only (reuses the axial spot-width box of domain.INPUT_BOUNDS). HUMAN_INPUT for any version.
HOTSPOT_WIDTH_Y_BOUNDS_PROPOSED = domain.INPUT_BOUNDS["hotspot_width_mm"]
#: PROPOSED only: the plate may not be wider than the 30 mm die footprint. HUMAN_INPUT for any version.
PLATE_WIDTH_MAX_MM_PROPOSED = domain.FIXED["footprint_mm"]
CASE_SCHEMA = "carbon.cold-plate.openfoam-multichannel-case.v0-draft"
READ_SCHEMA = "carbon.cold-plate.multichannel-read.v0-draft"
#: y-plane match tolerance (m) for read_plate: planes are >= ~1e-5 m apart, 12-digit ASCII points ~1e-15 m off.
PLANE_TOLERANCE_M = analysis_graded.COLUMN_TOLERANCE_M

_SPLIT_OLD = "splitMeshRegions -cellZones -overwrite"
_SPLIT_NEW = "splitMeshRegions -cellZonesOnly -overwrite"


def _commands():
    """openfoam.COMMANDS with the split by cellZones ONLY: the fluid cellZone is N disconnected channels, and
    `-cellZones` also splits on connectivity (one region per channel, names not `fluid`). OPEN ITEM: confirm on the
    pinned image (README)."""
    hits = [c for c in openfoam.COMMANDS if _SPLIT_OLD in c]
    if len(hits) != 1:
        raise ValueError("openfoam.COMMANDS no longer has exactly one splitMeshRegions -cellZones line")
    return tuple(c.replace(_SPLIT_OLD, _SPLIT_NEW) for c in openfoam.COMMANDS)


COMMANDS = _commands()

#: Every change made to the base case's texts, in order (also written into the record).
TEXT_EDITS = (
    ("system/blockMeshDict", "replaced whole by multichannel.block_mesh (N periods, outer y faces in `lid`)"),
    ("system/fluid/changeDictionaryDict", "U_IN (2 spots: internalField and inlet) -> per-channel plate velocity"),
    ("system/solid/changeDictionaryDict", "heated `q uniform <base qavg>;` (1 spot) -> the 2-D map over L x W"),
    ("case.json", "rewritten from the multichannel record (schema, inputs, derived, mesh, n_channels, edits)"),
)
#: REV 2: the two extra fluid changeDictionaryDict edits, made only when inlet_dp_pa is given (also in the record).
TEXT_EDITS_COMMON_DP = (
    ("system/fluid/changeDictionaryDict", "U inlet fixedValue -> pressureInletOutletVelocity (1 spot)"),
    ("system/fluid/changeDictionaryDict", "p_rgh inlet fixedFluxPressure -> fixedValue p_out + inlet_dp_pa (1 spot)"),
)
#: the base text's outlet p_rgh (openfoam._FLUID_CHANGE); checked in the text before it is used.
_P_OUT = "1e5"


def _finite(name, value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    return float(value)


def split(case, n_channels=N_CHANNELS_DEFAULT):
    """(the 9 counted inputs checked against the public box, the 2 new inputs, plate width mm). Refuses N < 1 or not
    an int, a plate wider than the proposed maximum, a spot centre outside [0, W], a y width outside the
    PROPOSED box."""
    if set(case) != set(INPUTS):
        raise ValueError("inputs must be exactly " + ", ".join(INPUTS) + f"; got {sorted(case)}")
    base = domain.check_inputs({k: case[k] for k in domain.INPUTS})
    if type(n_channels) is not int or n_channels < 1:
        raise ValueError(f"n_channels must be an int >= 1; got {n_channels!r}")
    width = n_channels * (base["channel_width_mm"] + base["fin_width_mm"])
    if width > PLATE_WIDTH_MAX_MM_PROPOSED + 1e-9:
        raise ValueError(f"plate width {width:.6g} mm exceeds {PLATE_WIDTH_MAX_MM_PROPOSED} mm (PROPOSED)")
    extra = {name: _finite(name, case[name]) for name in (HOTSPOT_Y, HOTSPOT_WIDTH_Y)}
    if not 0.0 <= extra[HOTSPOT_Y] <= width:
        raise ValueError(f"{HOTSPOT_Y}={extra[HOTSPOT_Y]} is outside the plate [0, {width:.6g}]")
    lo, hi = HOTSPOT_WIDTH_Y_BOUNDS_PROPOSED
    if not lo <= extra[HOTSPOT_WIDTH_Y] <= hi:
        raise ValueError(f"{HOTSPOT_WIDTH_Y}={extra[HOTSPOT_WIDTH_Y]} is outside [{lo}, {hi}] (PROPOSED)")
    return base, extra, width


def mean_gaussian(centre, width, span):
    """mean over [0, span] of exp(-((s - centre) / width)^2 / 2), closed form (as domain.hotspot_shape)."""
    root = width * math.sqrt(2.0)
    return (
        width
        * math.sqrt(math.pi / 2.0)
        / span
        * (math.erf((span - centre) / root) + math.erf(centre / root))
    )


def hotspot_shape_2d(ratio, xc, wx, length, yc, wy, width):
    """(a, sbar, mean_gx, mean_gy) for q = qavg (1 + a gx gy) / sbar over [0, length] x [0, width]. Refuses a centre
    outside the footprint, a non-positive width, and a ratio the spot cannot reach (ratio * mean_gx * mean_gy >= 1)."""
    if not (0.0 <= xc <= length and 0.0 <= yc <= width):
        raise ValueError("the hot spot centre lies outside the plate footprint")
    if wx <= 0.0 or wy <= 0.0 or length <= 0.0 or width <= 0.0:
        raise ValueError("spot widths and footprint must be positive")
    if ratio < 1.0:
        raise ValueError("hotspot_ratio must be >= 1")
    mx, my = mean_gaussian(xc, wx, length), mean_gaussian(yc, wy, width)
    m = mx * my
    if ratio * m >= 1.0:
        raise ValueError("this hot spot cannot reach that ratio")
    a = (ratio - 1.0) / (1.0 - ratio * m)
    return a, 1.0 + a * m, mx, my


def derived(case, n_channels=N_CHANNELS_DEFAULT, *, strip_share=False):
    """The plate's derived quantities (the multichannel analogue of domain.derived). REV 3: strip_share=True scales
    the heat (and so the flow, which is per kW) by s = W / L."""
    base, extra, width = split(case, n_channels)
    length = domain.FIXED["footprint_mm"]
    share = width / length if strip_share else 1.0
    heat = base["heat_load_w"] * share
    flow = heat / 1000.0 * base["flow_lpm_per_kw"] / 60000.0
    area = base["channel_width_mm"] * base["channel_depth_mm"] * 1e-6
    t_in = domain.K0 + base["inlet_c"]
    a, sbar, mx, my = hotspot_shape_2d(
        base["hotspot_ratio"],
        base["hotspot_center_mm"],
        base["hotspot_width_mm"],
        length,
        extra[HOTSPOT_Y],
        extra[HOTSPOT_WIDTH_Y],
        width,
    )
    return {
        "channels": n_channels,
        "plate_width_mm": width,
        "flow_m3_s": flow,
        "inlet_velocity_m_s": flow / (n_channels * area),
        "mass_flow_kg_s": domain.pg25("rho", t_in) * flow,
        "heat_flux_w_m2": heat / (length * width * 1e-6),
        # The whole footprint L x W is heated, so the coolant absorbs the whole (strip) load.
        "absorbed_w": heat,
        "hotspot_amplitude": a,
        "hotspot_mean_shape": sbar,
        "hotspot_mean_gx": mx,
        "hotspot_mean_gy": my,
        **({"strip_share": share} if strip_share else {}),
    }


def heat_flux_map(case, n_channels, *, strip_share=False):
    """The map as a function (x_mm, y_mm) -> W/m^2 (x from the inlet, y from the plate edge); derived once."""
    d = derived(case, n_channels, strip_share=strip_share)
    q_avg, a, sbar = d["heat_flux_w_m2"], d["hotspot_amplitude"], d["hotspot_mean_shape"]
    xc, wx = case["hotspot_center_mm"], case["hotspot_width_mm"]
    yc, wy = case[HOTSPOT_Y], case[HOTSPOT_WIDTH_Y]

    def q(x_mm, y_mm):
        gx = math.exp(-0.5 * ((x_mm - xc) / wx) ** 2)
        gy = math.exp(-0.5 * ((y_mm - yc) / wy) ** 2)
        return q_avg * (1.0 + a * gx * gy) / sbar

    return q


def heat_flux_2d(case, n_channels, x_mm, y_mm):
    """The map's heat flux, W/m^2, at (x_mm, y_mm) (x from the inlet, y from the plate edge)."""
    return heat_flux_map(case, n_channels)(x_mm, y_mm)


def heat_flux_entry(case, n_channels=N_CHANNELS_DEFAULT, *, strip_share=False):
    """`q` for the heated patch, the same `type expression;` form as openfoam._heat_flux_entry with pos().y() added.
    Uniform for a ratio of 1."""
    d = derived(case, n_channels, strip_share=strip_share)
    q_avg = d["heat_flux_w_m2"]
    if d["hotspot_amplitude"] == 0.0:
        return f"q               uniform {q_avg!r};"
    return (
        "q\n"
        "            {\n"
        "                type        expression;\n"
        "                variables\n"
        "                (\n"
        f'                    "qavg = {q_avg!r}"\n'
        f'                    "amp = {d["hotspot_amplitude"]!r}"\n'
        f'                    "sbar = {d["hotspot_mean_shape"]!r}"\n'
        f'                    "xc = {case["hotspot_center_mm"] * 1e-3!r}"\n'
        f'                    "wx = {case["hotspot_width_mm"] * 1e-3!r}"\n'
        f'                    "yc = {case[HOTSPOT_Y] * 1e-3!r}"\n'
        f'                    "wy = {case[HOTSPOT_WIDTH_Y] * 1e-3!r}"\n'
        "                );\n"
        "                expression\n"
        "                #{\n"
        "                    qavg*(1 + amp*exp(-0.5*sqr((pos().x() - xc)/wx))"
        "*exp(-0.5*sqr((pos().y() - yc)/wy)))/sbar\n"
        "                #};\n"
        "            }"
    )


def y_planes_mm(channel_width, fin_width, n_channels):
    """The 2N + 2 y planes (mm): 0, then each channel's two walls, then W. Computed per plane, not accumulated."""
    period = channel_width + fin_width
    ys = [0.0]
    for c in range(n_channels):
        start = fin_width / 2 + c * period
        ys += [start, start + channel_width]
    ys.append(n_channels * period)
    return ys


def _both(g):
    return "1" if g == 1.0 else f"((0.5 0.5 {g:.12g}) (0.5 0.5 {1 / g:.12g}))"


def _toward_end(g):  # last cell smallest: wall at the interval's end
    return "1" if g == 1.0 else f"{1 / g:.12g}"


def _toward_start(g):  # first cell smallest: wall at the interval's start
    return "1" if g == 1.0 else f"{g:.12g}"


def block_mesh(g, n_channels, r, grading, *, family=None, centre_mm=None, width_mm=None):
    """The multichannel blockMeshDict and its mesh record. Structure as openfoam.block_mesh (a vertex grid xs x ys x
    zs, one hex per (y interval, z layer), wall-graded toward every solid-fluid wall, uniform along x), with:
    - y: 2N + 1 intervals; half fins at the edges hold CELLS y[1] r cells graded toward their wall, every whole channel
      and fin 2 x the half count graded toward both walls (the counted half-cell spacing on each side);
    - fluid zone where (y interval is a channel) and (z layer is the channel layer);
    - no symmetry patch: the outer y faces (all solid) join `lid` (wall);
    - `family=graded-hotspot-v1`: the mesh_family changes (base 10 r cells graded toward both faces, x sections from
      mesh_family.x_grading), written here directly instead of by swapping module globals.
    Vertices are written to 12 significant digits (openfoam.block_mesh writes 6)."""
    if family not in (None, _mf.GRADED_HOTSPOT_V1):
        raise ValueError(f"unknown mesh_family {family!r}")
    w, f = g["channel_width"], g["fin_width"]
    xs = (0.0, g["length"])
    ys = y_planes_mm(w, f, n_channels)
    z1 = g["base_thickness"]
    z2 = z1 + g["channel_height"]
    zs = (0.0, z1, z2, z2 + g["lid_thickness"])
    cells = openfoam.CELLS
    nx = round(cells["x"] * r)
    base_cells = 10 if family else cells["z"][0]
    nz = [round(n * r) for n in (base_cells, *cells["z"][1:])]
    half_channel, half_fin = (round(n * r) for n in cells["y"])
    last = len(ys) - 2  # index of the last y interval (2N)
    ny, y_grade, kinds_y = [], [], []
    for j in range(last + 1):
        if j == 0:
            ny.append(half_fin)
            y_grade.append(_toward_end(grading))
            kinds_y.append("half_fin")
        elif j == last:
            ny.append(half_fin)
            y_grade.append(_toward_start(grading))
            kinds_y.append("half_fin")
        elif j % 2 == 1:
            ny.append(2 * half_channel)
            y_grade.append(_both(grading))
            kinds_y.append("channel")
        else:
            ny.append(2 * half_fin)
            y_grade.append(_both(grading))
            kinds_y.append("fin")
    z_grade = [
        _both(grading) if family else _toward_end(grading),
        _both(grading),
        _toward_start(grading),
    ]
    xg = _mf.x_grading(g["length"], nx, centre_mm, width_mm) if family else "1"

    def v(i, j, k):
        return (k * len(ys) + j) * len(xs) + i

    vertices = [(x, y, z) for z in zs for y in ys for x in xs]
    blocks = []
    patches = {"inlet": [], "outlet": [], "solidEnds": [], "heated": [], "lid": []}
    fluid_blocks = []
    for k in range(3):
        for j in range(last + 1):
            h = [
                v(0, j, k),
                v(1, j, k),
                v(1, j + 1, k),
                v(0, j + 1, k),
                v(0, j, k + 1),
                v(1, j, k + 1),
                v(1, j + 1, k + 1),
                v(0, j + 1, k + 1),
            ]
            zone = "fluid" if (kinds_y[j] == "channel" and k == 1) else "solid"
            if zone == "fluid":
                fluid_blocks.append((ys[j], ys[j + 1]))
            blocks.append(
                f"hex ({' '.join(map(str, h))}) {zone} ({nx} {ny[j]} {nz[k]}) "
                f"simpleGrading ({xg} {y_grade[j]} {z_grade[k]})"
            )
            face = {
                "xmin": (h[0], h[4], h[7], h[3]),
                "xmax": (h[1], h[2], h[6], h[5]),
                "ymin": (h[0], h[1], h[5], h[4]),
                "ymax": (h[3], h[7], h[6], h[2]),
                "zmin": (h[0], h[3], h[2], h[1]),
                "zmax": (h[4], h[5], h[6], h[7]),
            }
            patches["inlet" if zone == "fluid" else "solidEnds"].append(face["xmin"])
            patches["outlet" if zone == "fluid" else "solidEnds"].append(face["xmax"])
            if j == 0:
                patches["lid"].append(face["ymin"])  # plate edge: adiabatic wall
            if j == last:
                patches["lid"].append(face["ymax"])  # plate edge: adiabatic wall
            if k == 0:
                patches["heated"].append(face["zmin"])
            if k == 2:
                patches["lid"].append(face["zmax"])
    kinds = {"inlet": "patch", "outlet": "patch"}

    def fmt(face):
        return "(" + " ".join(map(str, face)) + ")"

    lines = [
        "FoamFile { version 2.0; format ascii; class dictionary; object blockMeshDict; }",
        "scale 0.001;  // millimetres",
        "vertices (",
        *[f"    ({x:.12g} {y:.12g} {z:.12g})" for x, y, z in vertices],
        ");",
        "blocks (",
        *["    " + b for b in blocks],
        ");",
        "boundary (",
        *[
            f"    {name} {{ type {kinds.get(name, 'wall')}; "
            f"faces ({' '.join(map(fmt, faces))}); }}"
            for name, faces in patches.items()
        ],
        ");",
    ]
    mesh = {
        "nx": nx,
        "ny": ny,
        "nz": nz,
        "cells": nx * sum(ny) * sum(nz),
        "n_channels": n_channels,
        "y_planes_mm": ys,
        "fluid_blocks_y_mm": fluid_blocks,
        "vertex_digits": 12,
    }
    if family:
        mesh.update(family=family, x_grading=xg)
    return "\n".join(lines) + "\n", mesh


def _replace_exactly(text, old, new, count, where):
    found = text.count(old)
    if found != count:
        raise ValueError(f"{where}: expected {count} x {old!r}, found {found}; base text changed, refusing to guess")
    return text.replace(old, new)


def files(case, n_channels=N_CHANNELS_DEFAULT, *, mesh_family=None, inlet_dp_pa=None, strip_share=False, **options):
    """Every file of the multichannel case, as {relative path: text}, and its record. `options` are openfoam.files'
    (resolution, grading, iterations, fluid_model). inlet_dp_pa (REV 2): None = equal inlet velocity (REV 1 bytes);
    a finite number > 0 = a common static pressure drop, Pa, across every channel."""
    if inlet_dp_pa is not None and (_finite("inlet_dp_pa", inlet_dp_pa) <= 0.0):
        raise ValueError("inlet_dp_pa must be > 0")
    base, extra, width = split(case, n_channels)
    d = derived(case, n_channels, strip_share=strip_share)
    # The base: the counted 1-period case with a uniform map, so its heated entry is the one-line `q uniform` form
    # (and a ratio that only the 2-D map can reach is never refused by the 1-D shape).
    uniform = dict(base, hotspot_ratio=1.0)
    if mesh_family is None:
        texts, base_record = openfoam.files(uniform, **options)
    else:
        texts, base_record = _mf.files(uniform, mesh_family=mesh_family, **options)
    texts = dict(texts)
    mesh_text, mesh = block_mesh(
        openfoam.geometry_mm(base),
        n_channels,
        base_record["resolution"],
        base_record["wall_grading"],
        family=mesh_family,
        centre_mm=base["hotspot_center_mm"],
        width_mm=base["hotspot_width_mm"],
    )
    texts["system/blockMeshDict"] = mesh_text
    u_old = base_record["derived"]["inlet_velocity_m_s"]
    u_new = d["inlet_velocity_m_s"]
    texts["system/fluid/changeDictionaryDict"] = _replace_exactly(
        texts["system/fluid/changeDictionaryDict"],
        f"uniform ({u_old!r} 0 0)",
        f"uniform ({u_new!r} 0 0)",
        2,
        "fluid changeDictionaryDict",
    )
    if inlet_dp_pa is not None:
        fluid = texts["system/fluid/changeDictionaryDict"]
        fluid = _replace_exactly(
            fluid,
            f"inlet         {{ type fixedValue; value uniform ({u_new!r} 0 0); }}",
            f"inlet         {{ type pressureInletOutletVelocity; value uniform ({u_new!r} 0 0); }}",
            1,
            "fluid changeDictionaryDict (U inlet)",
        )
        out_p = f"outlet        {{ type fixedValue; value uniform {_P_OUT}; }}"
        _replace_exactly(fluid, out_p, "", 1, "fluid outlet p_rgh")  # check only: the base outlet is still 1e5
        p_in = float(_P_OUT) + float(inlet_dp_pa)
        texts["system/fluid/changeDictionaryDict"] = _replace_exactly(
            fluid,
            f"inlet         {{ type fixedFluxPressure; value uniform {_P_OUT}; }}",
            f"inlet         {{ type fixedValue; value uniform {p_in!r}; }}",
            1,
            "fluid changeDictionaryDict (p_rgh inlet)",
        )
    q_old = base_record["derived"]["heat_flux_w_m2"]
    texts["system/solid/changeDictionaryDict"] = _replace_exactly(
        texts["system/solid/changeDictionaryDict"],
        f"q               uniform {q_old!r};",
        heat_flux_entry(case, n_channels, strip_share=strip_share),
        1,
        "solid changeDictionaryDict",
    )
    record = {
        **base_record,
        "schema": CASE_SCHEMA,
        "base_schema": base_record["schema"],
        "inputs": {**base, **extra},
        "derived": d,
        "mesh": mesh,
        "n_channels": n_channels,
        "plate_width_mm": width,
        "inlet_velocity_per_channel_m_s": u_new,
        "hotspot_2d": {
            "xc_mm": base["hotspot_center_mm"],
            "wx_mm": base["hotspot_width_mm"],
            "yc_mm": extra[HOTSPOT_Y],
            "wy_mm": extra[HOTSPOT_WIDTH_Y],
            "ratio": base["hotspot_ratio"],
            "amplitude": d["hotspot_amplitude"],
            "mean_shape": d["hotspot_mean_shape"],
            "mean_gx": d["hotspot_mean_gx"],
            "mean_gy": d["hotspot_mean_gy"],
        },
        "commands": list(COMMANDS),
        "text_edits": [list(e) for e in TEXT_EDITS],
        "development_only": True,
    }
    if strip_share:
        record["strip_share"] = d["strip_share"]
    if inlet_dp_pa is not None:
        record["inlet_mode"] = "common_dp"
        record["inlet_dp_pa"] = float(inlet_dp_pa)
        record["text_edits"] += [list(e) for e in TEXT_EDITS_COMMON_DP]
    texts["case.json"] = json.dumps(record, indent=2, sort_keys=True) + "\n"
    return texts, record


def write_case(case, out, n_channels=N_CHANNELS_DEFAULT, *, mesh_family=None, inlet_dp_pa=None, strip_share=False, **options):
    """Write the case into `out`, which must not exist. Returns its record."""
    out = Path(out)
    if out.exists():
        raise FileExistsError(f"{out} exists; refusing to overwrite")
    texts, record = files(case, n_channels, mesh_family=mesh_family, inlet_dp_pa=inlet_dp_pa, strip_share=strip_share, **options)
    for relative, text in texts.items():
        path = out / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    out.chmod(0o700)
    return record


# --------------------------------------------------------------------------------------------------------------- reads


def _planes(values, tol=PLANE_TOLERANCE_M):
    """Distinct coordinate planes (first of each cluster closer than tol)."""
    vs = sorted(values)
    return [vs[0]] + [b for a, b in zip(vs, vs[1:]) if b - a > tol] if vs else []


def _match(planes, target, tol=PLANE_TOLERANCE_M):
    i = bisect.bisect_left(planes, target)
    near = [p for p in planes[max(0, i - 1) : i + 1] if abs(p - target) <= tol]
    if not near:
        raise ValueError(f"no mesh plane at {target!r} m")
    return near[0]


def _bin(edges, value):
    j = bisect.bisect_right(edges, value) - 1
    if not 0 <= j < len(edges) - 1:
        raise ValueError(f"a cell centre {value!r} lies outside the mesh planes")
    return j


def _final_time(case_dir):
    times = sorted((t for t in (case_dir / "times").read_text().split() if t != "0"), key=float)
    if not times:
        raise ValueError("no written time")
    return times[-1]


def read_plate(case_dir):
    """Per-channel and binned reads of a solved multichannel case; pure, no OpenFOAM run, no outcome judgement.

    - heated-face temperature (first solid cell T plus the local flux over half a cell, the counted read's step),
      binned into (x interval between consecutive solid x planes) x (channel column c = [c p, (c + 1) p], edges are
      the solid y planes at the fin centres), cell-volume weighted, then mapped to the 30 equal x segments by length
      overlap (the a1_taperread plane-binning principle; never face-centre keys);
    - peak face temperature and its cell centre (x, y) mm;
    - per-channel outlet bulk temperature: mass-weighted mean over the LAST fluid cell column per channel
      (cell-centre approximation, half a cell upstream of the outlet face; NOT the solver's phi-weighted face value,
      which exists only for the whole outlet patch as `bulkOut`);
    - the whole-plate bulkOut / pressure drop from the solver's own function objects;
    - heat-in diagnostics on the heated faces (map at face centres x face area) and the heated area vs L x W.
    """
    case_dir = Path(case_dir)
    record = json.loads((case_dir / "case.json").read_text())
    if record.get("schema") != CASE_SCHEMA:
        raise ValueError(f"not a multichannel case: schema {record.get('schema')!r}")
    inputs, n = record["inputs"], record["n_channels"]
    length = domain.FIXED["footprint_mm"] * 1e-3
    period = (inputs["channel_width_mm"] + inputs["fin_width_mm"]) * 1e-3
    width = n * period
    t = _final_time(case_dir)
    k0 = domain.K0
    strip = "strip_share" in record
    q_mm = heat_flux_map(inputs, n, strip_share=strip)

    def q(x_m, y_m):
        return q_mm(x_m * 1e3, y_m * 1e3)

    poly = case_dir / "constant" / "solid" / "polyMesh"
    points = analysis_graded._points(poly / "points")
    x_edges = _planes([p[0] for p in points])
    y_planes = _planes([p[1] for p in points])
    nx = record["mesh"]["nx"]
    if len(x_edges) - 1 != nx:
        raise ValueError(f"x planes {len(x_edges)} vs nx {nx}")
    col_edges = [_match(y_planes, c * period) for c in range(n + 1)]

    faces = analysis_graded._faces(poly / "faces")
    start, count = analysis_graded._patch(poly / "boundary", "heated")
    heat_in = area = 0.0
    for face in faces[start : start + count]:
        centre, a = analysis_graded.centre_and_area([points[i] for i in face])
        heat_in += q(centre[0], centre[1]) * a
        area += a

    k_s = domain.FIXED["copper_k_w_mk"]
    solid = list(
        zip(
            analysis.internal_field(case_dir / t / "solid" / "C"),
            analysis.internal_field(case_dir / t / "solid" / "T"),
            analysis.internal_field(case_dir / t / "solid" / "V"),
        )
    )
    z_first = min(c[0][2] for c in solid)
    bins = defaultdict(lambda: [0.0, 0.0])
    peak = None
    for c, tt, vol in solid:
        if abs(c[2] - z_first) >= 1e-12:
            continue
        face_t = tt + q(c[0], c[1]) * z_first / k_s
        key = (_bin(x_edges, c[0]), _bin(col_edges, c[1]))
        bins[key][0] += face_t * vol
        bins[key][1] += vol
        if peak is None or face_t > peak[0]:
            peak = (face_t, c[0], c[1])
    if len(bins) != nx * n:
        raise ValueError(f"bins with cells {len(bins)} vs {nx} x {n}")
    segments = domain.PROFILE_SEGMENTS
    seg = length / segments
    face_c = []  # [segment][channel column]
    for s in range(segments):
        lo, hi = s * seg, (s + 1) * seg
        row = []
        for col in range(n):
            tot = wsum = 0.0
            for j in range(nx):
                ov = min(hi, x_edges[j + 1]) - max(lo, x_edges[j])
                if ov > 0:
                    tot += bins[(j, col)][0] / bins[(j, col)][1] * ov
                    wsum += ov
            row.append(tot / wsum - k0)
        face_c.append(row)

    rho, _kappa = analysis._fluid(record)
    fluid = list(
        zip(
            analysis.internal_field(case_dir / t / "fluid" / "C"),
            analysis.internal_field(case_dir / t / "fluid" / "T"),
            analysis.internal_field(case_dir / t / "fluid" / "U"),
            analysis.internal_field(case_dir / t / "fluid" / "V"),
        )
    )
    x_last = max(c[0][0] for c in fluid)
    out_sums = defaultdict(lambda: [0.0, 0.0])
    for c, tt, u, vol in fluid:
        if abs(c[0] - x_last) >= PLANE_TOLERANCE_M:
            continue
        m = rho(tt) * u[0] * vol  # within one x column V is proportional to the cell's x-face area
        col = _bin(col_edges, c[1])
        out_sums[col][0] += m * tt
        out_sums[col][1] += m
    if sorted(out_sums) != list(range(n)):
        raise ValueError(f"outlet cells found in columns {sorted(out_sums)}, expected {n}")
    return {
        "schema": READ_SCHEMA,
        "time": t,
        "n_channels": n,
        "face_temperature_c": face_c,
        "segment_edges_mm": [s * seg * 1e3 for s in range(segments + 1)],
        "channel_column_edges_mm": [e * 1e3 for e in col_edges],
        "peak_c": peak[0] - k0,
        "peak_x_mm": peak[1] * 1e3,
        "peak_y_mm": peak[2] * 1e3,
        "outlet_bulk_c_last_cell": [out_sums[c][0] / out_sums[c][1] - k0 for c in range(n)],
        # REV 2: per-channel share of the last-column mass flow (same x column, so rho u V is proportional to the flow)
        "outlet_flow_share_last_cell": [out_sums[c][1] / sum(out_sums[k][1] for k in range(n)) for c in range(n)],
        # REV 3: the fluid T range over EVERY fluid cell at the read time (the property-basis gate, lesson 64)
        "fluid_t_min_c": min(c[1] for c in fluid) - k0,
        "fluid_t_max_c": max(c[1] for c in fluid) - k0,
        "outlet_bulk_c_plate": analysis._surface_value(case_dir, "bulkOut", t) - k0,
        "pressure_drop_pa": analysis._surface_value(case_dir, "pressIn", t)
        - analysis._surface_value(case_dir, "pressOut", t),
        "diagnostics": {
            "heat_in_faces_w": heat_in,
            "heat_load_w": inputs["heat_load_w"] * (record["strip_share"] if strip else 1.0),
            "heated_area_rel": area / (length * width) - 1,
            "x_planes": len(x_edges),
            "y_planes": len(y_planes),
        },
        "note": "DEVELOPMENT read; no reference checks or outcome are defined for multichannel cases (HUMAN_INPUT)",
    }


__all__ = [
    "COMMANDS",
    "INPUTS",
    "N_CHANNELS_DEFAULT",
    "TEXT_EDITS",
    "TEXT_EDITS_COMMON_DP",
    "block_mesh",
    "derived",
    "files",
    "heat_flux_2d",
    "heat_flux_entry",
    "heat_flux_map",
    "hotspot_shape_2d",
    "read_plate",
    "split",
    "write_case",
    "y_planes_mm",
]
