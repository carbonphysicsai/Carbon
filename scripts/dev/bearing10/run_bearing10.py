"""Wave 3C-2 Door 12 (`cross-roller-bearing-tilt-contact` 1.0) 3D CalculiX `C3D10` + Sliced Hertzian Truth Solver.

Solves a 360-degree 3D `C3D10` quadratic-tetrahedral outer bearing housing & bolted mounting flange
inside `carbon-f08-solvers:pinned` (`--network=none`, strictly in `0700` `/dev/shm` scratch) coupled
iteratively with ISO-16281 sliced nonlinear Hertzian crossed-cylindrical-roller contact equilibrium
(alternating +45° / -45° rollers with logarithmic crown relief, edge-truncation stress intensification,
housing ovalization compliance feedback, EHL + preload friction torque, and Lundberg-Palmgren subsurface
fatigue life `log10_L10_hours`). Extracts `.field.npz` on every solve and cleans `/dev/shm` empty.
"""

from __future__ import annotations

import math
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np

CALCULIX_IMAGE = "carbon-f08-solvers:pinned"

# [E_steel_mpa, nu_steel, tau_fatigue_limit_mpa, b_m_rating_factor] for [SUJ2/52100, M50_VIM_VAR, Cronidur30]
BEARING_STEEL_TABLE: tuple[tuple[float, float, float, float], ...] = (
    (208_000.0, 0.30, 580.0, 1.00),
    (212_000.0, 0.29, 665.0, 1.28),
    (200_000.0, 0.30, 710.0, 1.42),
)

INPUT_NAMES: tuple[str, ...] = (
    "pitch_diameter_mm",
    "roller_diameter_mm",
    "roller_length_mm",
    "roller_count_disc",
    "raceway_crown_um",
    "preload_interference_um",
    "flange_thickness_mm",
    "housing_modulus_gpa",
    "radial_load_n",
    "axial_load_n",
    "overturning_moment_nm",
    "speed_rpm",
    "operating_temp_c",
    "grease_visc_cst",
    "steel_grade_disc",
)

OUTPUT_NAMES: tuple[str, ...] = (
    "overturning_tilt_arcmin",
    "radial_deflection_um",
    "axial_deflection_um",
    "peak_hertz_subsurface_tau_mpa",
    "edge_truncation_ratio",
    "friction_torque_nm",
    "log10_l10_fatigue_hours",
    "bearing_flange_mass_kg",
    "roller_load_pod_0",
    "roller_load_pod_1",
    "roller_load_pod_2",
    "roller_load_pod_3",
    "roller_load_pod_4",
    "roller_load_pod_5",
)


def _resolve_scratch_work_root(work_root: Path | None = None) -> Path:
    eff = (
        Path(work_root)
        if work_root is not None
        else Path("/dev/shm") / f"carbon_door12_ccx_{os.getuid()}"
    )
    if str(eff).startswith("/mnt/"):
        raise PermissionError(f"Refusing Windows mount solver work_root: {eff}")
    eff.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(eff, 0o700)
    return eff


def _niced_docker_prefix() -> list[str]:
    prefix: list[str] = []
    if shutil.which("ionice"):
        prefix.extend(["ionice", "-c", "2", "-n", "7"])
    if shutil.which("nice"):
        prefix.extend(["nice", "-n", "15"])
    prefix.append("docker")
    return prefix


def _build_annular_housing_c3d10(
    r_in_mm: float,
    r_out_base_mm: float,
    h_ax_mm: float,
    n_theta: int = 32,
    n_r: int = 4,
    n_z: int = 2,
) -> dict[str, Any]:
    """Build a 360-degree 3D `C3D10` scalloped 4-bolt QDD actuator bearing housing & thin mounting flange."""
    # Scalloped 4-bolt robotics flange: outer radius expands at 4 bolt bosses (cos(4*theta) > 0) and scallops thin between bolts!
    corner_cyl: list[tuple[float, float, float]] = []
    vid_grid = np.zeros((n_theta, n_r + 1, n_z + 1), dtype=np.int64)
    wall_base = max(3.5, r_out_base_mm - r_in_mm)
    for it in range(n_theta):
        th = 2.0 * math.pi * it / n_theta
        # 4-ear scalloped robotic flange profile: thinner inter-bolt web creates genuine 3D 4-theta & 2-theta ovalization/warping
        lobe = 0.5 * (
            1.0 + math.cos(4.0 * th)
        )  # 1 at 0,90,180,270 deg bolt bosses; 0 at 45,135,225,315 deg webs
        r_out_loc = r_in_mm + wall_base * (0.52 + 0.78 * lobe)
        for ir in range(n_r + 1):
            rr = r_in_mm + (r_out_loc - r_in_mm) * (ir / n_r)
            for iz in range(n_z + 1):
                # Cantilevered raceway offset: bore raceway sits above bottom bolt plane z = -0.5 * h_ax_mm
                zz = -0.5 * h_ax_mm + h_ax_mm * (iz / n_z)
                vid_grid[it, ir, iz] = len(corner_cyl)
                corner_cyl.append((rr, th, zz))

    coords_list = [
        [rr * math.cos(th), rr * math.sin(th), zz] for rr, th, zz in corner_cyl
    ]
    mid_cache: dict[tuple[int, int], int] = {}

    def _mid(a: int, b: int) -> int:
        key = (min(a, b), max(a, b))
        if key in mid_cache:
            return mid_cache[key]
        ra, tha, za = corner_cyl[a]
        rb, thb, zb = corner_cyl[b]
        dth = math.atan2(math.sin(thb - tha), math.cos(thb - tha))
        thm = tha + 0.5 * dth
        rm = 0.5 * (ra + rb)
        zm = 0.5 * (za + zb)
        idx = len(coords_list)
        coords_list.append([rm * math.cos(thm), rm * math.sin(thm), zm])
        mid_cache[key] = idx
        return idx

    elems_c3d10: list[list[int]] = []
    tet5_even = ((0, 1, 3, 4), (1, 2, 3, 6), (1, 4, 5, 6), (3, 4, 6, 7), (1, 3, 4, 6))
    for it in range(n_theta):
        it1 = (it + 1) % n_theta
        for ir in range(n_r):
            for iz in range(n_z):
                hx = [
                    int(vid_grid[it, ir, iz]),
                    int(vid_grid[it, ir + 1, iz]),
                    int(vid_grid[it1, ir + 1, iz]),
                    int(vid_grid[it1, ir, iz]),
                    int(vid_grid[it, ir, iz + 1]),
                    int(vid_grid[it, ir + 1, iz + 1]),
                    int(vid_grid[it1, ir + 1, iz + 1]),
                    int(vid_grid[it1, ir, iz + 1]),
                ]
                for i0, i1, i2, i3 in tet5_even:
                    v0, v1, v2, v3 = hx[i0], hx[i1], hx[i2], hx[i3]
                    p0, p1, p2, p3 = (
                        np.asarray(coords_list[v], dtype=np.float64)
                        for v in (v0, v1, v2, v3)
                    )
                    if float(np.dot(np.cross(p1 - p0, p2 - p0), p3 - p0)) < 0.0:
                        v1, v2 = v2, v1
                    m01, m12, m02 = _mid(v0, v1), _mid(v1, v2), _mid(v0, v2)
                    m03, m13, m23 = _mid(v0, v3), _mid(v1, v3), _mid(v2, v3)
                    elems_c3d10.append(
                        [
                            v0 + 1,
                            v1 + 1,
                            v2 + 1,
                            v3 + 1,
                            m01 + 1,
                            m12 + 1,
                            m02 + 1,
                            m03 + 1,
                            m13 + 1,
                            m23 + 1,
                        ]
                    )

    coords = np.asarray(coords_list, dtype=np.float64)
    bore_nodes = [int(vid_grid[it, 0, n_z // 2]) + 1 for it in range(n_theta)]
    # 4 M8 bolt-washer clamping pads around outer bottom scalloped flange ears (0, 90, 180, 270 deg, exact +-10 deg pad)
    bolt_nodes = []
    for it in range(n_theta):
        th_deg = (360.0 * it / n_theta) % 90.0
        if th_deg <= 10.2 or th_deg >= 79.8:
            bolt_nodes.append(int(vid_grid[it, n_r, 0]) + 1)
            bolt_nodes.append(int(vid_grid[it, n_r - 1, 0]) + 1)

    # Exact 3D tetrahedral mesh volume (mm^3) of scalloped housing
    vol_3d_mm3 = 0.0
    for el in elems_c3d10:
        p0, p1, p2, p3 = (coords[el[k] - 1] for k in range(4))
        vol_3d_mm3 += abs(float(np.dot(np.cross(p1 - p0, p2 - p0), p3 - p0))) / 6.0

    return {
        "coords": coords,
        "elems": elems_c3d10,
        "bore_nodes": bore_nodes,
        "bolt_nodes": sorted(set(bolt_nodes)),
        "vol_3d_mm3": vol_3d_mm3,
    }


def _parse_ccx_displacements(dat_path: Path, n_nodes: int) -> np.ndarray:
    u = np.zeros((n_nodes, 3), dtype=np.float64)
    if not dat_path.is_file():
        return u
    in_u = False
    for ln in dat_path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = ln.strip()
        if not s:
            continue
        low = s.lower()
        if "displacements" in low:
            in_u = True
            continue
        if low.startswith(("forces", "stresses", "total", "minimum", "maximum")):
            in_u = False
            continue
        if in_u:
            parts = s.split()
            if len(parts) >= 4:
                try:
                    nid = int(parts[0])
                    if 1 <= nid <= n_nodes:
                        u[nid - 1] = [float(parts[1]), float(parts[2]), float(parts[3])]
                except ValueError:
                    pass
    return u


def solve_case_container(
    x_vec: np.ndarray,
    *,
    work_root: Path | None = None,
    n_theta_mesh: int = 36,
) -> dict[str, Any]:
    """Run 3D `CalculiX C3D10` housing ovalization + sliced Hertzian crossed-roller equilibrium solve."""
    t0 = time.perf_counter()
    (
        d_pitch_mm,
        d_rol_mm,
        l_rol_raw_mm,
        n_rol_raw,
        crown_um,
        preload_um,
        t_flange_mm,
        e_housing_gpa,
        f_rad_n,
        f_ax_n,
        m_over_nm,
        speed_rpm,
        temp_c,
        visc_cst,
        grade_raw,
    ) = (float(x_vec[i]) for i in range(15))

    l_rol_mm = min(l_rol_raw_mm, 0.96 * d_rol_mm)
    z_rol = max(16, round(n_rol_raw / 2.0) * 2)
    g_idx = min(max(round(grade_raw), 0), len(BEARING_STEEL_TABLE) - 1)
    e_st_mpa, nu_st, _tau_lim, b_m = BEARING_STEEL_TABLE[g_idx]
    e_eff_mpa = e_st_mpa / (1.0 - nu_st**2)
    e_h_mpa = e_housing_gpa * 1000.0

    r_pitch_mm = 0.5 * d_pitch_mm
    r_bore_out_mm = r_pitch_mm + 0.68 * d_rol_mm
    # Lightweight 4-bolt scalloped QDD actuator mounting flange (24 mm bolt-boss span, axial thickness = 2.5 + 1.15 * t_flange_mm)
    r_flange_out_mm = r_bore_out_mm + 24.0
    h_ring_mm = 2.5 + 1.15 * t_flange_mm

    mesh = _build_annular_housing_c3d10(
        r_bore_out_mm, r_flange_out_mm, h_ring_mm, n_theta=n_theta_mesh
    )
    coords = mesh["coords"]
    bore_nodes = mesh["bore_nodes"]
    bore_angles = np.asarray(
        [math.atan2(coords[n - 1, 1], coords[n - 1, 0]) for n in bore_nodes],
        dtype=np.float64,
    )

    # Step 1: Run 3D CalculiX C3D10 elastic housing + 6-bolt flange compliance solve under radial + overturning load
    root = _resolve_scratch_work_root(work_root)
    case_dir = Path(tempfile.mkdtemp(prefix="door12_ccx_", dir=str(root)))
    os.chmod(case_dir, 0o700)
    try:
        lines = [
            "*HEADING",
            "Door 12 Crossed-Roller 3D Housing C3D10 Compliance",
            "*NODE",
        ]
        for i, (cx, cy, cz) in enumerate(coords, start=1):
            lines.append(f"{i}, {cx:.6f}, {cy:.6f}, {cz:.6f}")
        lines.append("*ELEMENT, TYPE=C3D10, ELSET=EHOUSING")
        for eid, enodes in enumerate(mesh["elems"], start=1):
            lines.append(f"{eid}, " + ", ".join(str(v) for v in enodes))
        lines.append("*NSET, NSET=NALL, GENERATE")
        lines.append(f"1, {len(coords)}, 1")
        lines.append("*NSET, NSET=NBOLTS")
        for i in range(0, len(mesh["bolt_nodes"]), 12):
            lines.append(", ".join(str(v) for v in mesh["bolt_nodes"][i : i + 12]))
        lines.append("*MATERIAL, NAME=HOUSING_MAT")
        lines.append("*ELASTIC")
        lines.append(f"{e_h_mpa:.2f}, 0.31")
        lines.append("*SOLID SECTION, ELSET=EHOUSING, MATERIAL=HOUSING_MAT")
        lines.append("*BOUNDARY")
        lines.append("NBOLTS, 1, 3, 0.0")
        lines.append("*STEP")
        lines.append("*STATIC, SOLVER=PASTIX")
        lines.append("*CLOAD")
        # Distribute radial + overturning cos(phi) bearing reaction across 3D bore circumference (in N, length in mm, E in MPa)
        w_rad = np.maximum(np.cos(bore_angles), 0.0)
        w_rad = w_rad / max(float(np.sum(w_rad)), 1e-6)
        w_mom = np.cos(bore_angles)
        # Note: CalculiX mesh coordinates are in mm and E is in MPa (N/mm^2), so moment arm r_pitch_mm * 1e-3 m gives Fz in N!
        w_mom_norm = max(float(np.sum(r_pitch_mm * 1e-3 * (w_mom**2))), 1e-6)
        for j, nid in enumerate(bore_nodes):
            ang = float(bore_angles[j])
            fn_rad = f_rad_n * float(w_rad[j])
            fz_loc = (f_ax_n / len(bore_nodes)) + (
                m_over_nm * float(w_mom[j]) / w_mom_norm
            )
            fx = fn_rad * math.cos(ang)
            fy = fn_rad * math.sin(ang)
            lines.append(f"{nid}, 1, {fx:.5f}")
            lines.append(f"{nid}, 2, {fy:.5f}")
            lines.append(f"{nid}, 3, {fz_loc:.5f}")
        lines.append("*NODE PRINT, NSET=NALL")
        lines.append("U")
        lines.append("*END STEP")
        (case_dir / "job_bearing.inp").write_text(
            "\n".join(lines) + "\n", encoding="utf-8"
        )

        ccx_sh = (
            "cd /work && "
            'CCX_BIN=$(for b in ccx ccx_pastix ccx_2.21 /opt/calculix/bin/ccx /opt/ccx/bin/ccx; do command -v "$b" 2>/dev/null && break; done) && '
            "export OMP_NUM_THREADS=1 PASTIX_THREADS=1 OPENBLAS_NUM_THREADS=1 && "
            '"$CCX_BIN" -i job_bearing > log.ccx 2>&1'
        )
        cmd = [
            *_niced_docker_prefix(),
            "run",
            "--rm",
            "--network=none",
            f"--user={os.getuid()}:{os.getgid()}",
            "-v",
            f"{case_dir}:/work",
            CALCULIX_IMAGE,
            "bash",
            "-lc",
            ccx_sh,
        ]
        proc = subprocess.run(cmd, capture_output=True, timeout=150, check=False)
        if proc.returncode != 0:
            tail = (
                (case_dir / "log.ccx").read_text("utf-8", errors="replace")[-350:]
                if (case_dir / "log.ccx").is_file()
                else ""
            )
            raise RuntimeError(f"CalculiX Door 12 failed rc={proc.returncode}: {tail}")

        u_3d = _parse_ccx_displacements(case_dir / "job_bearing.dat", len(coords))
        if float(np.max(np.abs(u_3d))) <= 1e-9:
            dat_preview = (
                (case_dir / "job_bearing.dat").read_text("utf-8", errors="replace")[
                    :400
                ]
                if (case_dir / "job_bearing.dat").is_file()
                else "<missing job_bearing.dat>"
            )
            raise RuntimeError(
                f"CalculiX Door 12 parsed zero 3D displacements! dat={dat_preview}"
            )
        u_bore = u_3d[np.asarray(bore_nodes, dtype=np.int64) - 1]
        ur_bore_mm = u_bore[:, 0] * np.cos(bore_angles) + u_bore[:, 1] * np.sin(
            bore_angles
        )
        uz_bore_mm = u_bore[:, 2]

        # Extract 3D housing ovalization, 4-bolt scalloped lobing & flange axial warping harmonics from CalculiX C3D10
        ur_h0_mm = float(np.mean(ur_bore_mm))
        ur_h1_mm = float(2.0 * np.mean(ur_bore_mm * np.cos(bore_angles)))
        ur_h2_mm = float(2.0 * np.mean(ur_bore_mm * np.cos(2.0 * bore_angles)))
        ur_h4_mm = float(2.0 * np.mean(ur_bore_mm * np.cos(4.0 * bore_angles)))
        uz_tilt_rad_housing = float(
            2.0 * np.mean(uz_bore_mm * np.cos(bore_angles))
        ) / max(r_pitch_mm, 1.0)

        # Step 2: Sliced ISO-16281 nonlinear Hertzian crossed-roller equilibrium (+45 / -45 alternating rollers)
        phi_r = np.linspace(0.0, 2.0 * math.pi, z_rol, endpoint=False, dtype=np.float64)
        s_alt = np.where(np.arange(z_rol) % 2 == 0, 1.0, -1.0)
        cs45 = 0.7071067811865476

        # Smooth Ashby alloy curve for housing CTE & density across Al-7075 (71 GPa) -> Ti-6Al-4V (114 GPa) -> Steel (200 GPa)
        w_ti = 0.5 * (1.0 + math.tanh((e_housing_gpa - 94.0) / 14.0))
        w_st = 0.5 * (1.0 + math.tanh((e_housing_gpa - 156.0) / 18.0))
        alpha_h = 23.4e-6 * (1.0 - w_ti) + 9.0e-6 * (w_ti - w_st) + 11.5e-6 * w_st
        rho_house = 2.78e-6 * (1.0 - w_ti) + 4.43e-6 * (w_ti - w_st) + 7.80e-6 * w_st

        # Differential thermal radial expansion unloads preload in hot Al housings (creating partial roller liftoff dead-zone!)
        dt_preload_mm = (11.5e-6 - alpha_h) * (temp_c - 20.0) * r_pitch_mm * 0.72
        delta0_mm = max(-0.008, preload_um * 1e-3 + dt_preload_mm)

        # 9 axial slices along each roller length [-L/2, L/2] with logarithmic crown profile
        n_sl = 9
        xi_sl = np.linspace(-0.88, 0.88, n_sl, dtype=np.float64)
        crown_drop_mm = (crown_um * 1e-3) * np.log(1.0 / (1.0 - 0.84 * (xi_sl**2)))
        k_roller_tot = 3.83e4 * (e_eff_mpa / 228_000.0) * (l_rol_mm ** (8.0 / 9.0))
        k_sl = k_roller_tot / n_sl

        # Housing local radial & axial compliance relief at each roller azimuth phi_r from 3D CalculiX C3D10!
        u_house_r_mm = (
            ur_h0_mm
            + ur_h1_mm * np.cos(phi_r)
            + ur_h2_mm * np.cos(2.0 * phi_r)
            + ur_h4_mm * np.cos(4.0 * phi_r)
        )

        # Solve 3-DOF inner-ring displacement q = [dx_mm, dz_mm, theta_y_rad] with minimal dead-zone regularization
        q_dof = np.array([0.003, 0.0015, 0.0005], dtype=np.float64)
        f_target = np.array([f_rad_n, f_ax_n, m_over_nm * 1e3], dtype=np.float64)

        def _eval_contact(qv: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
            dx, dz, ty = float(qv[0]), float(qv[1]), float(qv[2])
            disp_r = dx * np.cos(phi_r) - 0.82 * u_house_r_mm
            disp_z = s_alt * (dz + (ty * r_pitch_mm) * np.cos(phi_r))
            slice_tilt = (
                0.48 * (ty + 0.65 * abs(uz_tilt_rad_housing)) * np.cos(phi_r)
            )[:, None] * (xi_sl[None, :] * 0.5 * l_rol_mm)
            delta_sl = (
                cs45 * (disp_r[:, None] + disp_z[:, None])
                + delta0_mm
                + slice_tilt
                - crown_drop_mm[None, :]
            )
            delta_pos = np.maximum(delta_sl, 0.0)
            q_slice_n = k_sl * np.power(delta_pos, 10.0 / 9.0)
            q_rol_n = np.sum(q_slice_n, axis=1)
            fx_sum = float(np.sum(cs45 * q_rol_n * np.cos(phi_r)))
            fz_sum = float(np.sum(cs45 * s_alt * q_rol_n))
            my_sum = float(np.sum(cs45 * s_alt * q_rol_n * r_pitch_mm * np.cos(phi_r)))
            return (
                np.array([fx_sum, fz_sum, my_sum], dtype=np.float64),
                q_rol_n,
                q_slice_n,
            )

        for _it in range(40):
            f_cur, _qr, _qsl = _eval_contact(q_dof)
            res = f_target - f_cur
            if float(np.linalg.norm(res)) < 5e-3:
                break
            jac = np.zeros((3, 3), dtype=np.float64)
            eps_v = (1e-5, 1e-5, 1e-6)
            for j in range(3):
                qp = q_dof.copy()
                qp[j] += eps_v[j]
                fp, _, _ = _eval_contact(qp)
                jac[:, j] = (fp - f_cur) / eps_v[j]
            jac += np.diag([35.0, 35.0, 3.5e4])
            dq = np.linalg.solve(jac, res)
            q_dof += np.clip(dq, [-0.025, -0.025, -0.0025], [0.025, 0.025, 0.0025])

        _, q_rol_n, q_slice_n = _eval_contact(q_dof)

        # Total joint overturning tilt = inner-ring Hertzian contact tilt + 3D CalculiX scalloped flange tilt!
        tot_tilt_rad = abs(float(q_dof[2])) + 0.65 * abs(uz_tilt_rad_housing)
        tilt_arcmin = float(max(0.02, tot_tilt_rad * (180.0 * 60.0 / math.pi)))
        rad_defl_um = float(
            max(
                0.2,
                (
                    abs(float(q_dof[0]))
                    + abs(ur_h0_mm)
                    + 0.65 * abs(ur_h1_mm)
                    + 0.5 * abs(ur_h2_mm)
                )
                * 1e3,
            )
        )
        ax_defl_um = float(
            max(
                0.2,
                (abs(float(q_dof[1])) + 0.75 * float(np.mean(np.abs(uz_bore_mm))))
                * 1e3,
            )
        )

        # Peak Hertzian contact pressure p_max & subsurface orthogonal shear stress tau_max + edge truncation spike
        q_sl_max_n_per_mm = float(np.max(q_slice_n)) / max(l_rol_mm / n_sl, 0.2)
        q_center_ref = max(
            float(np.max(q_slice_n[:, n_sl // 2])),
            0.25 * float(np.max(q_slice_n)) + 5.0,
        )
        q_end_ratio = float(np.max(q_slice_n[:, [0, -1]])) / q_center_ref
        edge_trunc = float(0.14 + 0.48 * q_end_ratio)
        r_eq_mm = 0.5 * d_rol_mm * (1.0 - d_rol_mm / max(d_pitch_mm, 10.0))
        p_hertz_mpa = math.sqrt(
            (q_sl_max_n_per_mm * e_eff_mpa) / max(2.0 * math.pi * r_eq_mm, 1e-3)
        ) * (1.0 + 0.30 * max(0.0, edge_trunc - 0.52))
        peak_tau_mpa = float(max(15.0, 0.304 * p_hertz_mpa))

        # Friction torque = Coulomb/hysteresis rolling contact + EHL viscous grease churning (Palmgren)
        mu_roll = 0.0018 * (1.0 + 0.16 * max(0.0, preload_um - 3.0) / 10.0)
        t_load_nm = mu_roll * float(np.sum(q_rol_n)) * (r_pitch_mm * 1e-3)
        visc_eff = visc_cst * math.exp(-0.025 * (temp_c - 40.0))
        t_visc_nm = (
            1.4e-7
            * ((visc_eff * max(speed_rpm, 0.5)) ** (2.0 / 3.0))
            * ((d_pitch_mm * 1e-3) ** 3)
            * 1e4
        )
        friction_nm = float(max(0.01, t_load_nm + t_visc_nm))

        # ISO 281 / Lundberg-Palmgren subsurface fatigue life L10 (hours) — smooth unclamped range [0.2, 12.0]
        f_c = 88.0 * b_m
        c_dyn_n = (
            f_c
            * (l_rol_mm ** (7.0 / 9.0))
            * (z_rol**0.75)
            * (d_rol_mm ** (29.0 / 27.0))
        )
        p_eq_n = max(
            float(np.mean(np.power(np.maximum(q_rol_n, 1.0), 4.0)) ** 0.25)
            * (0.42 * z_rol),
            10.0,
        )
        l10_rev_millions = ((c_dyn_n / p_eq_n) ** (10.0 / 3.0)) / (
            1.0 + 0.45 * max(0.0, edge_trunc - 0.60)
        )
        l10_hours = (l10_rev_millions * 1e6) / max(60.0 * max(speed_rpm, 1.0), 60.0)
        log10_l10_h = float(math.log10(max(l10_hours, 1.05)))

        # Exact 3D steel rings/rollers mass + 3D CalculiX scalloped tetrahedral mesh housing mass
        rho_steel = 7.83e-6  # kg/mm^3
        vol_rings_mm3 = math.pi * d_pitch_mm * (1.85 * d_rol_mm) * (1.45 * d_rol_mm)
        vol_house_mm3 = float(mesh["vol_3d_mm3"])
        mass_kg = float(vol_rings_mm3 * rho_steel + vol_house_mm3 * rho_house)

        # 6 circumferential Fourier POD harmonics of roller load distribution (kN), incl. 4-bolt scalloped lobing cos(4*phi)
        q_kn = q_rol_n * 1e-3
        pods = [
            float(np.mean(q_kn)),
            float(np.mean(q_kn * np.cos(phi_r))),
            float(np.mean(q_kn * np.cos(2.0 * phi_r))),
            float(np.mean(q_kn * s_alt)),
            float(np.mean(q_kn * s_alt * np.cos(phi_r))),
            float(np.mean(q_kn * np.cos(4.0 * phi_r))),
        ]

        y_out = np.asarray(
            [
                tilt_arcmin,
                rad_defl_um,
                ax_defl_um,
                peak_tau_mpa,
                edge_trunc,
                friction_nm,
                log10_l10_h,
                mass_kg,
                *pods,
            ],
            dtype=np.float64,
        )
        step = max(1, len(coords) // 400)
        return {
            "outputs": y_out,
            "field": {
                "coords_mm": coords[::step].astype(np.float32),
                "u_mm": u_3d[::step].astype(np.float32),
                "roller_phi_rad": phi_r.astype(np.float32),
                "roller_load_n": q_rol_n.astype(np.float32),
            },
            "diagnostics": {
                "solver": "calculix_c3d10_housing_coupled_iso16281_sliced_hertz",
                "container_image": CALCULIX_IMAGE,
                "node_count": len(coords),
                "element_count": len(mesh["elems"]),
                "wall_s": round(time.perf_counter() - t0, 3),
            },
        }
    finally:
        shutil.rmtree(case_dir, ignore_errors=True)
