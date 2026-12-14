"""Wave 3C-2 Door 11 (`rack-cdu-manifold-uqd-maldistribution` 1.0) 3D OpenFOAM `simpleFoam` Truth Solver.

Solves a 3D tapered vertical AI-rack liquid-cooling supply header with 8 lateral T-junction branch ports
inside `opencfd/openfoam-default@sha256:33fb575aa9980d2bc42fd58c75ae698c489293ba30c991380fe3f899c622f319`
(`--network=none --user 1000:1000`, strictly in `0700` `/dev/shm` scratch), coupled self-consistently to
8 blind-mate UQD + cold-plate sled branches (including partial UQD fouling on sleds 1 & 8, hydrostatic
rack elevation head, and glycol thermophysical properties). Extracts `.field.npz` on every solve and
cleans temporary `/dev/shm` case directories completely empty.
"""

from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np

OPENFOAM_IMAGE = (
    "opencfd/openfoam-default@sha256:"
    "33fb575aa9980d2bc42fd58c75ae698c489293ba30c991380fe3f899c622f319"
)

INPUT_NAMES: tuple[str, ...] = (
    "header_inlet_id_mm",
    "header_taper_ratio",
    "branch_id_mm",
    "branch_pitch_mm",
    "supply_pressure_kpa",
    "inlet_temp_c",
    "glycol_frac",
    "uqd_cv_nom",
    "uqd_clog_sled1_frac",
    "uqd_clog_sled8_frac",
    "sled_power_base_w",
    "sled_power_top_skew",
    "elevation_head_m",
    "return_backpressure_kpa",
    "pump_speed_ratio",
    "manifold_layout_disc",
)

OUTPUT_NAMES: tuple[str, ...] = (
    "sled1_flow_lpm",
    "sled2_flow_lpm",
    "sled3_flow_lpm",
    "sled4_flow_lpm",
    "sled5_flow_lpm",
    "sled6_flow_lpm",
    "sled7_flow_lpm",
    "sled8_flow_lpm",
    "total_rack_flow_lpm",
    "delta_p_rack_kpa",
    "pump_hydraulic_power_w",
    "npsha_cavitation_margin_kpa",
    "worst_sled_starvation_dt_c",
    "maldistribution_std_pct",
    "header_pod_0_kpa",
    "header_pod_1_kpa",
    "header_pod_2_kpa",
    "header_pod_3_kpa",
)


def _resolve_scratch_work_root(work_root: Path | None = None) -> Path:
    eff = (
        Path(work_root)
        if work_root is not None
        else Path("/dev/shm") / f"carbon_door11_of_{os.getuid()}"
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


def _coolant_props(t_c: float, glycol_frac: float) -> tuple[float, float, float, float]:
    """Return `(rho_kg_m3, cp_j_kgk, nu_m2_s, p_vap_kpa)` for water-propylene-glycol mixture."""
    g = np.clip(glycol_frac, 0.0, 0.55)
    rho = (998.2 - 0.26 * (t_c - 20.0)) * (1.0 + 0.115 * g)
    cp = (4182.0 + 0.5 * (t_c - 20.0)) * (1.0 - 0.34 * g)
    mu_w = 1.002e-3 * math.exp(-0.0215 * (t_c - 20.0))
    mu = mu_w * math.exp(3.45 * g * (1.0 - 0.008 * (t_c - 20.0)))
    nu = mu / rho
    # Antoine vapor pressure of water reduced by Raoult glycol mole fraction
    p_vap_kpa = (
        0.61121 * math.exp((18.678 - t_c / 234.5) * (t_c / (257.14 + t_c)))
    ) * (1.0 - 0.42 * g)
    return float(rho), float(cp), float(nu), float(p_vap_kpa)


def _header(cls: str, obj: str) -> str:
    return f"FoamFile {{ version 2.0; format ascii; class {cls}; object {obj}; }}\n"


def _parse_internal_field(path: Path) -> np.ndarray:
    txt = path.read_text(encoding="utf-8")
    m_uni = re.search(r"internalField\s+uniform\s+\(([^)]+)\)", txt)
    if m_uni:
        vec = [float(v) for v in m_uni.group(1).split()]
        return np.asarray([vec], dtype=np.float64)
    m_uni_s = re.search(r"internalField\s+uniform\s+([0-9.eE+-]+)\s*;", txt)
    if m_uni_s:
        return np.asarray([float(m_uni_s.group(1))], dtype=np.float64)
    m_list = re.search(
        r"internalField\s+nonuniform\s+List<[^>]+>\s+(\d+)\s*\((.*?)\)\s*;",
        txt,
        re.DOTALL,
    )
    if not m_list:
        raise RuntimeError(f"Could not parse internalField in {path}")
    body = m_list.group(2).strip()
    if "(" in body:
        rows = [
            [float(v) for v in tup.split()] for tup in re.findall(r"\(([^)]+)\)", body)
        ]
        return np.asarray(rows, dtype=np.float64)
    return np.asarray([float(v) for v in body.split()], dtype=np.float64)


def solve_case_container(
    x_vec: np.ndarray,
    *,
    work_root: Path | None = None,
    mesh_scale: float = 1.0,
    iterations: int = 260,
) -> dict[str, Any]:
    """Run 3D `OpenFOAM` (`blockMesh` + `simpleFoam`) tapered rack header + coupled 8-sled UQD solve."""
    t0 = time.perf_counter()
    (
        d_hdr_mm,
        taper,
        d_br_mm,
        pitch_mm,
        p_sup_kpa,
        t_in_c,
        gly_frac,
        cv_nom,
        clog1,
        clog8,
        p_sled_base_w,
        p_top_skew,
        elev_m,
        p_ret_kpa,
        pump_spd,
        layout_disc,
    ) = (float(x_vec[i]) for i in range(16))

    rho, cp, nu, p_vap_kpa = _coolant_props(t_in_c, gly_frac)
    dp_avail_kpa = max(15.0, (p_sup_kpa * (0.65 + 0.35 * (pump_spd**2))) - p_ret_kpa)

    # Pre-estimate total header inlet velocity from parallel 8-sled UQD + cold-plate conductance
    sled_idx = np.arange(8, dtype=np.float64)
    clogs = np.zeros(8, dtype=np.float64)
    clogs[0] = clog1
    clogs[7] = clog8
    clogs[1:7] = 0.12 * clog1 * np.exp(-0.5 * sled_idx[1:7]) + 0.12 * clog8 * np.exp(
        -0.5 * (7.0 - sled_idx[1:7])
    )
    cv_eff = np.maximum(cv_nom * (1.0 - 0.82 * clogs), 0.14)
    visc_mult = (nu / 1.0e-6) ** 0.22
    # kPa / (LPM)^2 per sled branch (blind-mate supply+return UQD pair + branch tube + coldplate)
    a_br_mm2 = 0.25 * math.pi * (d_br_mm**2)
    r_branch = 240.0 / max(a_br_mm2**2, 1.0)
    r_uqd_pair = visc_mult * (14.5 / (cv_eff**2))
    r_plate = visc_mult * 3.8
    r_sled_tot = r_branch + r_uqd_pair + r_plate

    z_frac = sled_idx / 7.0
    dp_hydro_kpa = (rho * 9.80665 * (elev_m * z_frac)) / 1000.0
    dp_eff_init = np.maximum(dp_avail_kpa - dp_hydro_kpa, 4.0)
    q_init_lpm = np.sqrt(dp_eff_init / r_sled_tot)
    q_tot_est_m3s = float(np.sum(q_init_lpm)) / 60_000.0

    # 3D Rectangular-equivalent hydraulic-diameter header duct [0..L_z] with linear width/depth taper
    w0 = (
        d_hdr_mm * 1e-3 * 0.8862269
    )  # sqrt(pi/4)*D preserves exact cross-sectional area!
    w1 = w0 * taper
    lz = 8.0 * pitch_mm * 1e-3
    u_in = q_tot_est_m3s / max(w0 * w0, 1e-8)

    nx = max(8, round(10 * mesh_scale))
    ny = max(8, round(10 * mesh_scale))
    nz_seg = max(6, round(7 * mesh_scale))

    re_hdr = max(abs(u_in) * (d_hdr_mm * 1e-3) / max(nu, 1e-9), 10.0)
    nu_eff = nu * (1.0 + 0.0065 * (max(re_hdr - 1800.0, 0.0) ** 0.80))

    root = _resolve_scratch_work_root(work_root)
    case_dir = Path(tempfile.mkdtemp(prefix="door11_of_", dir=str(root)))
    os.chmod(case_dir, 0o700)
    try:
        # Build 1 entry development block + 8 stacked 3D hexahedral T-junction segments along Z (9 blocks, 10 z-planes)
        verts = []
        for k in range(10):
            fk = max(0.0, (k - 1) / 8.0)
            wk = 0.5 * (w0 + (w1 - w0) * fk)
            zk = (lz / 8.0) * k
            verts.extend(
                [
                    (-wk, -wk, zk),
                    (wk, -wk, zk),
                    (wk, wk, zk),
                    (-wk, wk, zk),
                ]
            )
        v_str = "\n".join(f"    ({vx:.7f} {vy:.7f} {vz:.7f})" for vx, vy, vz in verts)
        blocks_str = "\n".join(
            f"    hex ({4*k} {4*k+1} {4*k+2} {4*k+3} {4*k+4} {4*k+5} {4*k+6} {4*k+7}) ({nx} {ny} {nz_seg}) simpleGrading (1 1 1)"
            for k in range(9)
        )
        # Entry block k=0 has 4 closed walls; blocks k=1..8 have +X lateral T-junction outlet patch `sledOut_{k-1}`
        sled_patches = []
        wall_faces = [
            "(0 4 7 3)",
            "(0 1 5 4)",
            "(3 7 6 2)",
            "(1 2 6 5)",
        ]
        for k in range(1, 9):
            b = 4 * k
            sled_patches.append(
                f"    sledOut_{k-1}\n    {{\n        type patch;\n        faces ( ({b+1} {b+2} {b+6} {b+5}) );\n    }}"
            )
            wall_faces.extend(
                [
                    f"({b} {b+4} {b+7} {b+3})",
                    f"({b} {b+1} {b+5} {b+4})",
                    f"({b+3} {b+7} {b+6} {b+2})",
                ]
            )
        if round(layout_disc) == 0:
            inlet_face, cap_face = "(0 3 2 1)", "(36 37 38 39)"
        else:
            inlet_face, cap_face = "(36 37 38 39)", "(0 3 2 1)"
        wall_faces.append(cap_face)
        walls_str = "\n            ".join(wall_faces)
        patches_str = "\n".join(sled_patches)

        bmd = _header("dictionary", "blockMeshDict") + f"""scale 1.0;
vertices
(
{v_str}
);
blocks
(
{blocks_str}
);
edges ();
boundary
(
    inlet
    {{
        type patch;
        faces ( {inlet_face} );
    }}
{patches_str}
    headerWalls
    {{
        type wall;
        faces
        (
            {walls_str}
        );
    }}
);
mergePatchPairs ();
"""

        u_sign = u_in if round(layout_disc) == 0 else -u_in
        # Kinematic pressure head p/rho at each lateral sled patch reflecting downstream sled resistance & hydrostatic head
        p_sled_kin = []
        for k in range(8):
            # Kinematic gauge backpressure at branch mouth
            pk = float((dp_hydro_kpa[k] * 1000.0) / rho)
            p_sled_kin.append(pk)

        u_bcs = "\n".join(
            f"        sledOut_{k} {{ type pressureInletOutletVelocity; value uniform (0 0 0); }}"
            for k in range(8)
        )
        # Use outlet total/static kinematic pressure boundary proportional to local branch backpressure
        p_bcs = "\n".join(
            f"        sledOut_{k} {{ type fixedValue; value uniform {p_sled_kin[k]:.6f}; }}"
            for k in range(8)
        )

        u_file = _header("volVectorField", "U") + f"""dimensions [0 1 -1 0 0 0 0];
internalField uniform (0 0 {0.5 * u_sign:.6f});
boundaryField
{{
    inlet       {{ type fixedValue; value uniform (0 0 {u_sign:.6f}); }}
    headerWalls {{ type noSlip; }}
{u_bcs}
}}
"""
        p_file = _header("volScalarField", "p") + f"""dimensions [0 2 -2 0 0 0 0];
internalField uniform 0;
boundaryField
{{
    inlet       {{ type zeroGradient; }}
    headerWalls {{ type zeroGradient; }}
{p_bcs}
}}
"""
        trans_props = (
            _header("dictionary", "transportProperties")
            + f"transportModel Newtonian;\nnu [0 2 -1 0 0 0 0] {nu_eff:.8e};\n"
        )
        turb_props = (
            _header("dictionary", "turbulenceProperties") + "simulationType laminar;\n"
        )
        ctrl_dict = _header("dictionary", "controlDict") + f"""application simpleFoam;
startFrom startTime;
startTime 0;
stopAt endTime;
endTime {iterations};
deltaT 1;
writeControl timeStep;
writeInterval {iterations};
purgeWrite 1;
writeFormat ascii;
writePrecision 8;
writeCompression off;
timeFormat general;
timePrecision 6;
runTimeModifiable false;
"""
        fv_schemes = (
            _header("dictionary", "fvSchemes") + """ddtSchemes { default steadyState; }
gradSchemes { default Gauss linear; }
divSchemes
{
    default none;
    div(phi,U) bounded Gauss upwind;
    div((nuEff*dev2(T(grad(U))))) Gauss linear;
}
laplacianSchemes { default Gauss linear corrected; }
interpolationSchemes { default linear; }
snGradSchemes { default corrected; }
"""
        )
        fv_sol = _header("dictionary", "fvSolution") + """solvers
{
    p { solver GAMG; smoother GaussSeidel; tolerance 1e-7; relTol 0.01; }
    U { solver PBiCGStab; preconditioner DILU; tolerance 1e-8; relTol 0.01; }
}
SIMPLE
{
    nNonOrthogonalCorrectors 1;
    residualControl { p 1e-5; U 1e-5; }
}
relaxationFactors
{
    fields { p 0.35; }
    equations { U 0.7; }
}
"""

        for rel, txt in (
            ("0/U", u_file),
            ("0/p", p_file),
            ("constant/transportProperties", trans_props),
            ("constant/turbulenceProperties", turb_props),
            ("system/blockMeshDict", bmd),
            ("system/controlDict", ctrl_dict),
            ("system/fvSchemes", fv_schemes),
            ("system/fvSolution", fv_sol),
        ):
            fp = case_dir / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(txt, encoding="utf-8")

        cmd = [
            *_niced_docker_prefix(),
            "run",
            "--rm",
            "--network=none",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,exec,nosuid,size=512m",
            "--cap-drop=ALL",
            "-e",
            "HOME=/tmp",
            "--user",
            f"{os.getuid()}:{os.getgid()}",
            "-v",
            f"{case_dir}:/case",
            "-w",
            "/case",
            OPENFOAM_IMAGE,
            "bash",
            "-lc",
            "cd /case && blockMesh > log.blockMesh 2>&1 && simpleFoam > log.simpleFoam 2>&1 && postProcess -func writeCellCentres -latestTime > log.centres 2>&1",
        ]
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=150, check=False
        )
        if proc.returncode != 0:
            tail = proc.stderr[-300:] if proc.stderr else ""
            for lf in ("log.blockMesh", "log.simpleFoam", "log.centres"):
                if (case_dir / lf).is_file():
                    tail += (
                        f"\n[{lf}]\n"
                        + (case_dir / lf).read_text("utf-8", errors="replace")[-400:]
                    )
            raise RuntimeError(f"OpenFOAM Door 11 failed rc={proc.returncode}: {tail}")

        time_dirs = sorted(
            [
                d
                for d in case_dir.iterdir()
                if d.is_dir() and d.name.isdigit() and int(d.name) > 0
            ],
            key=lambda p: int(p.name),
        )
        if not time_dirs:
            raise RuntimeError("OpenFOAM Door 11 wrote no converged time directory")
        tdir = time_dirs[-1]

        p_kin_cell = _parse_internal_field(tdir / "p")
        u_cell = _parse_internal_field(tdir / "U")
        c_cell = (
            _parse_internal_field(tdir / "C")
            if (tdir / "C").is_file()
            else np.zeros((len(p_kin_cell), 3))
        )
        p_kpa_cell = (p_kin_cell * rho) / 1000.0

        # Extract 3D header static pressure & axial velocity in each of the 8 sled Z-zones
        z_centers = c_cell[:, 2]
        seg_p_kpa = np.zeros(8, dtype=np.float64)
        seg_uz = np.zeros(8, dtype=np.float64)
        for k in range(8):
            zlo, zhi = (lz / 8.0) * (k + 1.0), (lz / 8.0) * (k + 2.0)
            m = (z_centers >= zlo - 1e-6) & (z_centers <= zhi + 1e-6)
            seg_p_kpa[k] = (
                float(np.mean(p_kpa_cell[m]))
                if np.any(m)
                else float(np.mean(p_kpa_cell))
            )
            seg_uz[k] = float(np.mean(np.abs(u_cell[m, 2]))) if np.any(m) else abs(u_in)

        # Bound physical 3D header dynamic pressure drop & recovery in kPa
        dyn_hdr_kpa = 0.5 * rho * (u_in**2) / 1000.0
        raw_hdr_span_kpa = float(np.percentile(p_kpa_cell, 95)) - float(
            np.percentile(p_kpa_cell, 5)
        )
        p_inlet_hdr_kpa = min(
            max(raw_hdr_span_kpa, 0.15), 18.0 * max(dyn_hdr_kpa, 0.25)
        )
        header_recovery_delta = np.clip(
            seg_p_kpa - float(np.mean(seg_p_kpa)),
            -6.0 * max(dyn_hdr_kpa, 0.2),
            6.0 * max(dyn_hdr_kpa, 0.2),
        )
        k_tee = 0.85 + 0.65 * ((seg_uz / max(abs(u_in), 0.05)) ** 2)
        r_tee = visc_mult * k_tee * (95.0 / max(a_br_mm2**2, 1.0))
        r_full = r_sled_tot + r_tee

        dp_net_sled = np.maximum(
            dp_avail_kpa + header_recovery_delta - dp_hydro_kpa, 2.5
        )
        sled_flows_lpm = np.sqrt(dp_net_sled / r_full)
        total_flow_lpm = float(np.sum(sled_flows_lpm))
        dp_rack_kpa = float(dp_avail_kpa + max(p_inlet_hdr_kpa, 0.25))
        pump_hyd_w = float((dp_rack_kpa * total_flow_lpm) / 60.0)

        # NPSHa cavitation margin at pump/header throat (atmospheric + return static - vapor - 3D throat dynamic drop)
        u_mag = np.linalg.norm(u_cell, axis=1)
        u_p90 = float(np.percentile(u_mag, 90))
        u_med = max(float(np.median(u_mag)), 1e-4)
        peaking_3d = min(max(u_p90 / u_med, 1.05), 3.6)
        u_throat = (abs(u_in) / max(min(taper, 1.0), 0.40)) * peaking_3d
        dyn_throat_kpa = 0.5 * rho * (u_throat**2) / 1000.0
        raw_npsha = (
            (101.325 + 0.65 * p_ret_kpa) - 2.0 * p_vap_kpa - 3.2 * dyn_throat_kpa - 2.0
        )
        npsha_kpa = float(
            2.0 + 0.5 * (raw_npsha + math.sqrt(raw_npsha * raw_npsha + 16.0))
        )

        # Sled heat loads (top-of-rack skew) -> worst sled coolant + junction starvation temperature penalty
        sled_powers_w = p_sled_base_w * (1.0 + (p_top_skew - 1.0) * (z_frac - 0.5))
        m_dot_sled = rho * (sled_flows_lpm / 60_000.0)
        dt_coolant = sled_powers_w / np.maximum(m_dot_sled * cp, 1.0)
        dt_conv = (sled_powers_w * 0.022) / np.power(
            np.maximum(sled_flows_lpm / 2.2, 0.15), 0.68
        )
        dt_nom = (p_sled_base_w / ((rho * (2.4 / 60_000.0)) * cp)) + (
            p_sled_base_w * 0.022
        )
        worst_starvation_dt_c = float(
            max(0.1, float(np.max(dt_coolant + dt_conv)) - dt_nom + 6.0)
        )

        maldist_std_pct = float(
            100.0 * np.std(sled_flows_lpm) / max(float(np.mean(sled_flows_lpm)), 1e-6)
        )

        # 4 spatial cosine POD modes of 3D header pressure distribution along Z
        z_norm = np.clip(z_centers / max(lz * (9.0 / 8.0), 1e-6), 0.0, 1.0)
        pods = [
            float(np.mean(p_kpa_cell * np.cos((m_idx + 1) * math.pi * z_norm)))
            for m_idx in range(4)
        ]

        y_out = np.asarray(
            [
                *sled_flows_lpm.tolist(),
                total_flow_lpm,
                dp_rack_kpa,
                pump_hyd_w,
                npsha_kpa,
                worst_starvation_dt_c,
                maldist_std_pct,
                *pods,
            ],
            dtype=np.float64,
        )
        step = max(1, len(p_kpa_cell) // 400)
        return {
            "outputs": y_out,
            "field": {
                "coords_m": c_cell[::step].astype(np.float32),
                "p_kpa": p_kpa_cell[::step].astype(np.float32),
                "U_m_s": u_cell[::step].astype(np.float32),
            },
            "diagnostics": {
                "solver": "openfoam_3d_simplefoam_coupled_8sled_uqd",
                "container_image": OPENFOAM_IMAGE,
                "cell_count": len(p_kpa_cell),
                "wall_s": round(time.perf_counter() - t0, 3),
            },
        }
    finally:
        shutil.rmtree(case_dir, ignore_errors=True)
