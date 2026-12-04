"""Selftest for the DRAFT carbon/cold_plate/multichannel.py (AI Chip Cooling stage B, 22 Nov). Runner only (Linux). No solver
run, no hidden data, no numpy."""

import json
import math
import re

import pytest

from carbon.cold_plate import domain, mesh_family, multichannel, openfoam

FAMILIES = [None, mesh_family.GRADED_HOTSPOT_V1]
L = domain.FIXED["footprint_mm"]


def _case(**over):
    c = dict(domain.NOMINAL)
    c["hotspot_y_mm"] = 2.0
    c["hotspot_width_y_mm"] = 1.5
    c.update(over)
    return c


def _vertices(text):
    block = text.split("vertices (", 1)[1].split(");", 1)[0]
    return [tuple(float(v) for v in m.split()) for m in re.findall(r"\(([^()]*)\)", block)]


def _hexes(text):
    return re.findall(r"hex \(([\d ]+)\) (\w+) \((\d+) (\d+) (\d+)\)", text)


def _patches(text):
    found = re.findall(r"^    (\w+) \{ type (\w+); faces \((.*)\); \}$", text, flags=re.M)
    return {
        name: (kind, [[int(i) for i in f.split()] for f in re.findall(r"\(([\d ]+)\)", faces)])
        for name, kind, faces in found
    }


def _area(points):
    d1 = [points[2][i] - points[0][i] for i in range(3)]
    d2 = [points[3][i] - points[1][i] for i in range(3)]
    cross = (d1[1] * d2[2] - d1[2] * d2[1], d1[2] * d2[0] - d1[0] * d2[2], d1[0] * d2[1] - d1[1] * d2[0])
    return 0.5 * math.sqrt(sum(c * c for c in cross))


def _expression(entry):
    """The heated-patch entry as a Python function of (x, y) in metres (test-only translator)."""
    if "uniform" in entry:
        value = float(re.search(r"uniform ([^;]+);", entry).group(1))
        return lambda x, y: value
    names = dict(re.findall(r'"(\w+) = ([^"]+)"', entry))
    body = entry.split("#{", 1)[1].split("#}", 1)[0].strip()
    py = body.replace("pos().x()", "x").replace("pos().y()", "y")
    env = {"__builtins__": {}, "exp": math.exp, "sqr": lambda v: v * v}
    env.update({k: float(v) for k, v in names.items()})
    return eval(compile(f"lambda x, y: {py}", "<q>", "eval"), env)  # noqa: S307 - test-only, own text


def _q_entry(texts):
    text = texts["system/solid/changeDictionaryDict"]
    start = text.index("        heated")
    block = text[start : text.index("kappaMethod", start)]
    return block.split("mode            flux;", 1)[1]


def _simpson(f, a, b, n):
    h = (b - a) / n
    return h / 3 * sum((1 if i in (0, n) else 4 if i % 2 else 2) * f(a + i * h) for i in range(n + 1))


# (1) N = 1 against the counted single cell: physics invariants, not bytes.
@pytest.mark.parametrize("family", FAMILIES)
def test_one_channel_keeps_the_cell_widths_flow_and_heat_load(family):
    c = _case(hotspot_y_mm=0.3)
    texts, record = multichannel.files(c, 1, mesh_family=family)
    w, f = c["channel_width_mm"], c["fin_width_mm"]
    p = w + f
    ys = sorted({v[1] for v in _vertices(texts["system/blockMeshDict"])})
    assert ys == pytest.approx([0.0, f / 2, f / 2 + w, p], abs=1e-9)
    assert ys[2] - ys[1] == pytest.approx(w, abs=1e-9)  # the channel: the counted cell's 2 x half channel
    assert (ys[1] - ys[0]) + (ys[3] - ys[2]) == pytest.approx(f, abs=1e-9)  # fin: 2 x half fin
    verts = _vertices(texts["system/blockMeshDict"])
    kind, heated = _patches(texts["system/blockMeshDict"])["heated"]
    assert kind == "wall"
    assert sum(_area([verts[i] for i in face]) for face in heated) == pytest.approx(L * p, rel=1e-12)
    d = record["derived"]
    base = domain.derived({k: c[k] for k in domain.INPUTS})
    # total plate flow is the counted formula; per-channel velocity is it over N whole channels
    assert d["flow_m3_s"] == pytest.approx(base["flow_m3_s"], rel=1e-15)
    area = w * c["channel_depth_mm"] * 1e-6
    assert record["inlet_velocity_per_channel_m_s"] * 1 * area == pytest.approx(base["flow_m3_s"], rel=1e-12)
    # qavg over the plate footprint L x W carries the whole heat load
    assert d["heat_flux_w_m2"] * L * p * 1e-6 == pytest.approx(c["heat_load_w"], rel=1e-12)
    assert d["absorbed_w"] == c["heat_load_w"]


def test_per_channel_velocity_equals_the_counted_cell_when_n_is_its_channel_count():
    c = _case()
    n = domain.channels({k: c[k] for k in domain.INPUTS})
    c["hotspot_y_mm"] = 1.0
    d = multichannel.derived(c, n)
    assert d["inlet_velocity_m_s"] == pytest.approx(
        domain.derived({k: c[k] for k in domain.INPUTS})["inlet_velocity_m_s"], rel=1e-12
    )


# (2) vertex y planes
@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize("n", [1, 2, 3, 8])
def test_vertex_y_planes_are_the_layout(family, n):
    c = _case(hotspot_y_mm=0.0, channel_width_mm=0.37, fin_width_mm=0.23)
    texts, record = multichannel.files(c, n, mesh_family=family)
    w, f = 0.37, 0.23
    p = w + f
    expected = [0.0]
    for k in range(n):
        expected += [f / 2 + k * p, f / 2 + k * p + w]
    expected.append(n * p)
    ys = sorted({v[1] for v in _vertices(texts["system/blockMeshDict"])})
    assert len(ys) == 2 * n + 2  # 2N + 1 intervals
    assert ys == pytest.approx(expected, abs=1e-9)
    assert record["plate_width_mm"] == pytest.approx(n * p, rel=1e-15)
    assert record["mesh"]["y_planes_mm"] == pytest.approx(expected, abs=1e-12)
    hexes = _hexes(texts["system/blockMeshDict"])
    assert len(hexes) == 3 * (2 * n + 1)


# (3) the q expression integrates to the heat load
@pytest.mark.parametrize(
    "over",
    [
        dict(hotspot_ratio=3.0, hotspot_center_mm=15.0, hotspot_width_mm=1.5, hotspot_y_mm=2.4, hotspot_width_y_mm=1.5),
        dict(hotspot_ratio=2.0, hotspot_center_mm=3.0, hotspot_width_mm=3.5, hotspot_y_mm=0.0, hotspot_width_y_mm=3.5),
        dict(hotspot_ratio=1.5, hotspot_center_mm=27.0, hotspot_width_mm=2.5, hotspot_y_mm=4.8, hotspot_width_y_mm=2.0),
        dict(hotspot_ratio=1.0),
    ],
)
def test_heat_map_integrates_to_the_heat_load_and_peaks_at_the_ratio(over):
    n = 8
    c = _case(**over)
    texts, record = multichannel.files(c, n)
    q = _expression(_q_entry(texts))
    width = record["plate_width_mm"] * 1e-3
    length = L * 1e-3
    total = _simpson(lambda x: _simpson(lambda y: q(x, y), 0.0, width, 300), 0.0, length, 600)
    assert total == pytest.approx(c["heat_load_w"], rel=1e-6)
    qavg = record["derived"]["heat_flux_w_m2"]
    peak = q(c["hotspot_center_mm"] * 1e-3, c["hotspot_y_mm"] * 1e-3)
    assert peak / qavg == pytest.approx(c["hotspot_ratio"], rel=1e-12)
    # the module's own map agrees with the written expression
    assert multichannel.heat_flux_2d(c, n, 7.0, 1.1) == pytest.approx(q(7e-3, 1.1e-3), rel=1e-12)


# (4) one fluid zone block per channel, each exactly a channel interval in the channel layer
@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize("n", [1, 2, 8])
def test_fluid_blocks_are_the_n_channels(family, n):
    c = _case(hotspot_y_mm=0.0)
    texts, record = multichannel.files(c, n, mesh_family=family)
    mesh = texts["system/blockMeshDict"]
    verts = _vertices(mesh)
    hexes = _hexes(mesh)
    fluid = [h for h in hexes if h[1] == "fluid"]
    assert len(fluid) == n
    assert len(record["mesh"]["fluid_blocks_y_mm"]) == n
    w, f = c["channel_width_mm"], c["fin_width_mm"]
    z1 = domain.FIXED["base_mm"]
    z2 = z1 + c["channel_depth_mm"]
    spans = []
    for ids, _zone, *_ in fluid:
        pts = [verts[int(i)] for i in ids.split()]
        assert {p[2] for p in pts} == {z1, z2}
        spans.append((min(p[1] for p in pts), max(p[1] for p in pts)))
    for k, (lo, hi) in enumerate(sorted(spans)):
        assert lo == pytest.approx(f / 2 + k * (w + f), abs=1e-9)
        assert hi - lo == pytest.approx(w, abs=1e-9)
    patches = _patches(mesh)
    assert len(patches["inlet"][1]) == n and len(patches["outlet"][1]) == n


# (5) refusals
@pytest.mark.parametrize("n", [0, -1, True, 2.0, "8"])
def test_refuses_a_bad_channel_count(n):
    with pytest.raises(ValueError):
        multichannel.files(_case(hotspot_y_mm=0.0), n)


@pytest.mark.parametrize("y", [-0.01, 4.81, float("nan"), True])
def test_refuses_a_spot_outside_the_plate(y):
    with pytest.raises(ValueError):
        multichannel.split(_case(hotspot_y_mm=y), 8)  # W = 8 x 0.6 = 4.8 mm


def test_refuses_an_infeasible_ratio():
    # unreachable inside the public box (max mean_gx ~ 0.29 at wx 3.5 mm, ratio <= 3), so tested on the shape itself
    with pytest.raises(ValueError, match="cannot reach"):
        multichannel.hotspot_shape_2d(3.0, 15.0, 30.0, 30.0, 2.4, 30.0, 4.8)
    with pytest.raises(ValueError):
        multichannel.hotspot_shape_2d(2.0, 15.0, 2.0, 30.0, 5.0, 1.5, 4.8)  # centre outside


def test_refuses_a_plate_wider_than_the_proposed_maximum_and_a_y_width_outside_the_proposed_box():
    with pytest.raises(ValueError):
        multichannel.split(_case(hotspot_y_mm=0.0), 51)  # 51 x 0.6 = 30.6 mm
    with pytest.raises(ValueError):
        multichannel.split(_case(hotspot_width_y_mm=0.1), 8)
    with pytest.raises(ValueError):
        multichannel.split({**_case(), "extra": 1.0}, 8)


# Only the declared texts change; the rest is the counted case's, byte for byte.
@pytest.mark.parametrize("family", FAMILIES)
def test_only_the_declared_texts_differ_from_the_base(family):
    c = _case(hotspot_ratio=2.0)
    texts, record = multichannel.files(c, 8, mesh_family=family)
    base = {k: c[k] for k in domain.INPUTS}
    base["hotspot_ratio"] = 1.0
    ref = openfoam.files(base) if family is None else mesh_family.files(base, mesh_family=family)
    assert set(texts) == set(ref[0])
    changed = {k for k in texts if texts[k] != ref[0][k]}
    assert changed == {e[0] for e in multichannel.TEXT_EDITS}
    assert record["text_edits"] == [list(e) for e in multichannel.TEXT_EDITS]
    fluid = texts["system/fluid/changeDictionaryDict"]
    assert fluid.count(f"uniform ({record['inlet_velocity_per_channel_m_s']!r} 0 0)") == 2
    assert "type        expression;" in texts["system/solid/changeDictionaryDict"]
    assert "pos().y()" in texts["system/solid/changeDictionaryDict"]
    # nothing outside the mesh names the counted cell's symmetry patches literally (only the "sym.*" pattern)
    for name, text in texts.items():
        if name not in ("system/blockMeshDict", "case.json"):
            assert "symChannel" not in text and "symFin" not in text
    assert json.loads(texts["case.json"]) == json.loads(json.dumps(record))


def test_outer_y_faces_are_in_the_adiabatic_lid_wall_and_no_symmetry_patch_remains():
    c = _case(hotspot_y_mm=0.0)
    n = 3
    texts, _ = multichannel.files(c, n)
    mesh = texts["system/blockMeshDict"]
    verts = _vertices(mesh)
    patches = _patches(mesh)
    assert set(patches) == {"inlet", "outlet", "solidEnds", "heated", "lid"}
    assert patches["lid"][0] == "wall"
    width = n * (c["channel_width_mm"] + c["fin_width_mm"])
    edge = [face for face in patches["lid"][1] if len({verts[i][1] for i in face}) == 1]
    assert len(edge) == 2 * 3  # ymin and ymax faces of the 3 z layers
    assert sorted({verts[face[0]][1] for face in edge}) == pytest.approx([0.0, width], abs=1e-9)
    assert '"(solidEnds|lid|inlet|outlet)" { type zeroGradient;' in texts["system/solid/changeDictionaryDict"]


def test_commands_change_only_the_split_line():
    a, b = openfoam.COMMANDS, multichannel.COMMANDS
    assert len(a) == len(b)
    diff = [(x, y) for x, y in zip(a, b) if x != y]
    assert len(diff) == 1
    assert diff[0][1] == diff[0][0].replace("-cellZones -overwrite", "-cellZonesOnly -overwrite")


def test_mesh_cell_counts_scale_the_counted_spacing():
    c = _case(hotspot_y_mm=0.0)
    for family in FAMILIES:
        texts, record = multichannel.files(c, 2, mesh_family=family)
        mesh = record["mesh"]
        r = record["resolution"]
        half_c, half_f = (round(k * r) for k in openfoam.CELLS["y"])
        assert mesh["ny"] == [half_f, 2 * half_c, 2 * half_f, 2 * half_c, half_f]
        assert mesh["nx"] == round(openfoam.CELLS["x"] * r)
        assert mesh["nz"][0] == round((10 if family else openfoam.CELLS["z"][0]) * r)
        assert mesh["cells"] == mesh["nx"] * sum(mesh["ny"]) * sum(mesh["nz"])


def test_write_case_refuses_an_existing_dir(tmp_path):
    with pytest.raises(FileExistsError):
        multichannel.write_case(_case(hotspot_y_mm=0.0), tmp_path, 2)


# read_plate on a synthetic solved case (fabricated ASCII files, no solver)
def _field(path, values, vector):
    kind = "vector" if vector else "scalar"
    body = "\n".join(f"({v[0]!r} {v[1]!r} {v[2]!r})" if vector else repr(v) for v in values)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "FoamFile { version 2.0; format ascii; class volField; object x; }\n"
        f"internalField   nonuniform List<{kind}> \n{len(values)}\n(\n{body}\n)\n;\n"
    )


def test_read_plate_bins_on_mesh_planes(tmp_path):
    n = 2
    c = _case(hotspot_y_mm=0.6)  # ratio 1: uniform map
    case_dir = tmp_path / "case"
    record = multichannel.write_case(c, case_dir, n)
    nx = record["mesh"]["nx"]
    w, f = c["channel_width_mm"], c["fin_width_mm"]
    p = w + f
    ys_mm = sorted(set(multichannel.y_planes_mm(w, f, n)) | {k * p for k in range(n + 1)})
    xs = [i * L / nx * 1e-3 for i in range(nx + 1)]
    ys = [y * 1e-3 for y in ys_mm]
    points = [(x, y, 0.0) for y in ys for x in xs]
    pid = {(i, j): j * len(xs) + i for j in range(len(ys)) for i in range(len(xs))}
    faces = [
        (pid[(i, j)], pid[(i, j + 1)], pid[(i + 1, j + 1)], pid[(i + 1, j)])
        for j in range(len(ys) - 1)
        for i in range(nx)
    ]
    poly = case_dir / "constant" / "solid" / "polyMesh"
    poly.mkdir(parents=True)
    head = "FoamFile { version 2.0; format ascii; class x; object x; }\n"
    (poly / "points").write_text(
        head + f"{len(points)}\n(\n" + "\n".join(f"({a!r} {b!r} {z!r})" for a, b, z in points) + "\n)\n"
    )
    (poly / "faces").write_text(
        head + f"{len(faces)}\n(\n" + "\n".join("4(" + " ".join(map(str, fc)) + ")" for fc in faces) + "\n)\n"
    )
    boundary = f"1\n(\n    heated\n    {{\n        type wall;\n        nFaces {len(faces)};\n        startFace 0;\n    }}\n)\n"
    (poly / "boundary").write_text(head + boundary)
    k0 = domain.K0
    z_first = 0.25e-3
    col_of = lambda y: int(y // (p * 1e-3))  # noqa: E731
    solid_c, solid_t, solid_v = [], [], []
    for layer, z in ((0, z_first), (1, 3 * z_first)):
        for j in range(len(ys) - 1):
            for i in range(nx):
                xc, yc = (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2
                solid_c.append((xc, yc, z))
                hot = 5.0 if (i == 37 and j == 3 and layer == 0) else 0.0
                solid_t.append(k0 + 50.0 + col_of(yc) + hot + 100.0 * layer)
                solid_v.append((xs[i + 1] - xs[i]) * (ys[j + 1] - ys[j]) * 2 * z_first)
    fluid_c, fluid_t, fluid_u, fluid_v = [], [], [], []
    for k in range(n):
        lo = (f / 2 + k * p) * 1e-3
        for i in range(nx):
            for s in range(2):
                fluid_c.append(((xs[i] + xs[i + 1]) / 2, lo + (s + 0.5) * w / 2 * 1e-3, 2e-3))
                fluid_t.append(k0 + 60.0 + k + (0.5 if s else -0.5))
                fluid_u.append((1.0, 0.0, 0.0))
                fluid_v.append(1e-12)
    t = "4000"
    for name, vals, vec in (("C", solid_c, True), ("T", solid_t, False), ("V", solid_v, False)):
        _field(case_dir / t / "solid" / name, vals, vec)
    for name, vals, vec in (("C", fluid_c, True), ("T", fluid_t, False), ("U", fluid_u, True), ("V", fluid_v, False)):
        _field(case_dir / t / "fluid" / name, vals, vec)
    (case_dir / "times").write_text("0\n2000\n4000\n")
    for name, value in (("bulkOut", k0 + 60.5), ("pressIn", 1e5 + 1234.0), ("pressOut", 1e5)):
        d = case_dir / "postProcessing" / "fluid" / name / "0"
        d.mkdir(parents=True)
        (d / "surfaceFieldValue.dat").write_text(f"# Time value\n2000 0\n4000 {value!r}\n")

    out = multichannel.read_plate(case_dir)
    step = record["derived"]["heat_flux_w_m2"] * z_first / domain.FIXED["copper_k_w_mk"]
    grid = out["face_temperature_c"]
    assert len(grid) == domain.PROFILE_SEGMENTS and all(len(row) == n for row in grid)
    for s, row in enumerate(grid):
        for col, value in enumerate(row):
            if s == 11 and col == 1:  # x interval 37 (11.1-11.4 mm), y interval 3 (column 1) holds the +5 K cell
                continue
            assert value == pytest.approx(50.0 + col + step, abs=1e-9)
    assert grid[11][1] > 51.0 + step
    assert out["peak_c"] == pytest.approx(56.0 + step, abs=1e-9)
    assert out["peak_x_mm"] == pytest.approx((xs[37] + xs[38]) / 2 * 1e3, abs=1e-9)
    assert out["peak_y_mm"] == pytest.approx((ys[3] + ys[4]) / 2 * 1e3, abs=1e-9)
    assert out["channel_column_edges_mm"] == pytest.approx([0.0, p, 2 * p], abs=1e-9)
    assert out["outlet_bulk_c_last_cell"] == pytest.approx([60.0, 61.0], abs=1e-3)
    assert out["outlet_bulk_c_plate"] == pytest.approx(60.5, abs=1e-9)
    assert out["pressure_drop_pa"] == pytest.approx(1234.0, abs=1e-6)
    share = out["outlet_flow_share_last_cell"]  # REV 2
    assert len(share) == n and all(v > 0 for v in share) and sum(share) == pytest.approx(1.0, abs=1e-12)
    assert out["diagnostics"]["heat_in_faces_w"] == pytest.approx(c["heat_load_w"], rel=1e-9)
    assert abs(out["diagnostics"]["heated_area_rel"]) < 1e-9


def test_read_plate_refuses_a_counted_case(tmp_path):
    case_dir = tmp_path / "counted"
    openfoam.write_case(dict(domain.NOMINAL), case_dir)
    with pytest.raises(ValueError, match="not a multichannel case"):
        multichannel.read_plate(case_dir)


# REV 2 (J2a): opt-in common pressure drop. Default = REV 1 bytes; with inlet_dp_pa exactly 2 fluid spots change.
@pytest.mark.parametrize("family", FAMILIES)
def test_default_inlet_is_rev1_and_common_dp_changes_only_two_fluid_spots(family):
    c = _case(hotspot_ratio=2.0)
    eq_texts, eq_record = multichannel.files(c, 8, mesh_family=family)
    assert "inlet_mode" not in eq_record and "inlet_dp_pa" not in eq_record
    dp = 1234.5
    texts, record = multichannel.files(c, 8, mesh_family=family, inlet_dp_pa=dp)
    assert {k for k in texts if texts[k] != eq_texts[k]} == {"system/fluid/changeDictionaryDict", "case.json"}
    assert record["inlet_mode"] == "common_dp" and record["inlet_dp_pa"] == dp
    assert record["text_edits"] == [list(e) for e in multichannel.TEXT_EDITS + multichannel.TEXT_EDITS_COMMON_DP]
    u = record["inlet_velocity_per_channel_m_s"]
    fluid, eq_fluid = texts["system/fluid/changeDictionaryDict"], eq_texts["system/fluid/changeDictionaryDict"]
    assert f"inlet         {{ type pressureInletOutletVelocity; value uniform ({u!r} 0 0); }}" in fluid
    assert f"inlet         {{ type fixedValue; value uniform ({u!r} 0 0); }}" not in fluid
    assert f"inlet         {{ type fixedValue; value uniform {1e5 + dp!r}; }}" in fluid
    assert "outlet        { type fixedValue; value uniform 1e5; }" in fluid
    changed = [(a, b) for a, b in zip(eq_fluid.splitlines(), fluid.splitlines()) if a != b]
    assert len(eq_fluid.splitlines()) == len(fluid.splitlines()) and len(changed) == 2
    assert json.loads(texts["case.json"]) == json.loads(json.dumps(record))


@pytest.mark.parametrize("dp", [0.0, -1.0, float("nan"), float("inf"), True, "100"])
def test_common_dp_refuses_a_bad_pressure_drop(dp):
    with pytest.raises(ValueError):
        multichannel.files(_case(), 8, inlet_dp_pa=dp)


# REV 3 (fix (A)): opt-in strip share. Default = REV 2 bytes; with strip_share the strip's
# heat flux and inlet velocity equal the 1-period domain's.
@pytest.mark.parametrize("n", [1, 8])
def test_strip_share_matches_the_domain_flux_and_velocity(n):
    c = _case(hotspot_y_mm=0.5, heat_load_w=1500.0, flow_lpm_per_kw=1.25)
    base = domain.derived({k: c[k] for k in domain.INPUTS})
    d = multichannel.derived(c, n, strip_share=True)
    p = c["channel_width_mm"] + c["fin_width_mm"]
    assert d["strip_share"] == pytest.approx(n * p / L, rel=1e-12)
    assert d["heat_flux_w_m2"] == pytest.approx(base["heat_flux_w_m2"], rel=1e-12)
    assert d["inlet_velocity_m_s"] == pytest.approx(base["inlet_velocity_m_s"], rel=1e-12)
    assert d["absorbed_w"] == pytest.approx(c["heat_load_w"] * n * p / L, rel=1e-12)


@pytest.mark.parametrize("dp", [None, 1234.5])
def test_strip_share_default_is_rev2_bytes_and_opt_in_changes_only_heat_and_velocity(dp):
    c = _case()
    t2, r2 = multichannel.files(c, 8, inlet_dp_pa=dp)
    t0, r0 = multichannel.files(c, 8, inlet_dp_pa=dp, strip_share=False)
    assert t0 == t2 and "strip_share" not in r0
    t3, r3 = multichannel.files(c, 8, inlet_dp_pa=dp, strip_share=True)
    changed = sorted(k for k in t2 if t2[k] != t3[k])
    assert changed == ["case.json", "system/fluid/changeDictionaryDict", "system/solid/changeDictionaryDict"]
    assert r3["strip_share"] == pytest.approx(8 * 0.6 / L, rel=1e-12)
    assert r3["inlet_velocity_per_channel_m_s"] == pytest.approx(r2["inlet_velocity_per_channel_m_s"] * r3["strip_share"], rel=1e-12)
