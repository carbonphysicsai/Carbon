"""Isolated Carbon-JAX v3 build lane pool: Dual-A6000 SSH GPU offload + SIGKILL-bounded CPU subprocess fallback."""

from __future__ import annotations

import base64
import contextlib
import io
import itertools
import json
import math
import os
import pathlib
import shlex
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping
from typing import Any

import numpy as np

_MARKER = b"CARBON_V3_BUILD_RESULT_B64:"
_DEFAULT_LANES_PATH = pathlib.Path("/home/carbon/doors116/v3-build-lanes.json")
_RR_COUNTER = itertools.count()


def _pack_x(prefix: str, x: Any, arrays: dict[str, np.ndarray], meta: dict[str, Any]) -> None:
    if getattr(x, "_fields", None) == ("theta", "obs_0", "ref_seq"):
        meta[f"{prefix}_kind"] = "policy_named"
        meta[f"{prefix}_len"] = len(x)
        for i, a in enumerate(x):
            arrays[f"{prefix}_{i}"] = np.asarray(a)
    elif isinstance(x, tuple):
        is_pol_ext = len(x) >= 3 and getattr(x, "_fields", None) is None and meta.get("is_policy", False)
        meta[f"{prefix}_kind"] = "policy_tuple" if is_pol_ext else "tuple"
        meta[f"{prefix}_len"] = len(x)
        for i, a in enumerate(x):
            arrays[f"{prefix}_{i}"] = np.asarray(a)
    else:
        meta[f"{prefix}_kind"] = "ndarray"
        meta[f"{prefix}_len"] = 1
        arrays[f"{prefix}_0"] = np.asarray(x)


def _unpack_x(prefix: str, arc: Any, meta: Mapping[str, Any]) -> Any:
    from carbon.jax_exam_v3.contract_v3 import PolicyInputs

    kind = meta[f"{prefix}_kind"]
    n = int(meta[f"{prefix}_len"])
    if kind == "ndarray":
        return arc[f"{prefix}_0"].copy()
    items = tuple(arc[f"{prefix}_{i}"].copy() for i in range(n))
    if kind == "policy_named":
        return PolicyInputs(*items[:3])
    if kind == "policy_tuple":
        return (*PolicyInputs(*items[:3]), *items[3:])
    return items


def _serialize_request(
    challenge_id: str,
    version: str,
    cfg: Mapping[str, Any],
    documents: Mapping[str, bytes],
    manifest_bytes: bytes,
    *,
    train_inputs: Any,
    train_targets: np.ndarray,
    infer_inputs: Any,
    seed: int,
    extra_manifest: Mapping[str, Any] | None,
    expected_door_source_identity: str,
    is_policy: bool,
) -> bytes:
    doc_digests = sorted(documents.keys())
    meta: dict[str, Any] = {
        "challenge_id": challenge_id,
        "version": version,
        "cfg": dict(cfg),
        "seed": int(seed),
        "extra_manifest": dict(extra_manifest) if extra_manifest else None,
        "expected_door_source_identity": expected_door_source_identity,
        "doc_digests": doc_digests,
        "is_policy": bool(is_policy),
    }
    arrays: dict[str, np.ndarray] = {
        "manifest_bytes": np.frombuffer(manifest_bytes, dtype=np.uint8),
        "train_targets": np.asarray(train_targets),
    }
    for i, dig in enumerate(doc_digests):
        arrays[f"doc_{i}"] = np.frombuffer(documents[dig], dtype=np.uint8)
    _pack_x("train_x", train_inputs, arrays, meta)
    _pack_x("infer_x", infer_inputs, arrays, meta)
    arrays["meta_json"] = np.frombuffer(
        json.dumps(meta, sort_keys=True, separators=(",", ":")).encode("utf-8"),
        dtype=np.uint8,
    )
    buf = io.BytesIO()
    np.savez(buf, **arrays)
    return buf.getvalue()


def _clean_scalars(mapping: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in mapping.items():
        if isinstance(v, (bool, str, int)):
            out[k] = v
        elif isinstance(v, float):
            if math.isfinite(v):
                out[k] = v
        elif isinstance(v, (list, tuple)) and all(isinstance(x, (int, str, float, bool)) for x in v):
            out[k] = list(v)
    return out


@contextlib.contextmanager
def _acquire_slot_lock(lock_dir: pathlib.Path, prefix: str, count: int, wait_s: float):
    lock_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        import fcntl
    except ImportError:
        yield 0
        return

    start_idx = (os.getpid() + next(_RR_COUNTER)) % max(1, count)
    deadline = time.monotonic() + max(0.1, wait_s)
    while True:
        for offset in range(count):
            idx = (start_idx + offset) % count
            lpath = lock_dir / f"{prefix}_{idx}.lock"
            fd = os.open(str(lpath), os.O_CREAT | os.O_RDWR, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                os.close(fd)
                continue
            try:
                yield idx
            finally:
                with contextlib.suppress(OSError):
                    fcntl.flock(fd, fcntl.LOCK_UN)
                with contextlib.suppress(OSError):
                    os.close(fd)
            return
        if time.monotonic() >= deadline:
            raise TimeoutError(f"no {prefix} slot free within {wait_s}s")
        time.sleep(0.2)


def _decode_worker_output(stdout_bytes: bytes) -> dict[str, Any]:
    from carbon.jax_exam_v3.contract_v3 import ContractV3Refused

    if _MARKER not in stdout_bytes:
        raise RuntimeError("v3 worker missing result marker")
    b64_part = stdout_bytes.split(_MARKER)[-1].strip().splitlines()[0].strip()
    raw_npz = base64.b64decode(b64_part, validate=True)
    with np.load(io.BytesIO(raw_npz), allow_pickle=False) as arc:
        meta = json.loads(arc["meta_json"].tobytes().decode("utf-8"))
        if meta.get("status") == "REFUSED":
            raise ContractV3Refused(str(meta["code"]), str(meta.get("detail") or ""))
        if meta.get("status") != "OK":
            raise RuntimeError(f"v3 worker unexpected status: {meta.get('status')}")
        return {
            "train_metrics": dict(meta.get("train_metrics") or {}),
            "audit": dict(meta.get("audit") or {}),
            "predictions": arc["predictions"].copy(),
            "sigma": arc["sigma"].copy(),
            "state_bytes": arc["state_bytes"].tobytes(),
            "door_source_identity": str(meta["door_source_identity"]),
            "build_device": str(meta.get("build_device") or "CPU"),
        }


def _run_subprocess_bounded(cmd: list[str], payload: bytes, *, timeout_s: int, env: dict[str, str] | None = None, mem_limit_bytes: int | None = None) -> tuple[int, bytes, bytes]:
    def _preexec() -> None:
        os.setsid()
        if mem_limit_bytes is not None:
            with contextlib.suppress(ImportError, ValueError, OSError):
                import resource
                resource.setrlimit(resource.RLIMIT_AS, (mem_limit_bytes, mem_limit_bytes))

    popen_kw: dict[str, Any] = {
        "stdin": subprocess.PIPE,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "env": env,
    }
    if os.name == "posix":
        popen_kw["preexec_fn"] = _preexec
    else:
        popen_kw["start_new_session"] = True

    proc = subprocess.Popen(cmd, **popen_kw)
    try:
        out, err = proc.communicate(input=payload, timeout=max(5, int(timeout_s)))
        return int(proc.returncode), out, err
    except subprocess.TimeoutExpired:
        if os.name == "posix":
            with contextlib.suppress(ProcessLookupError, PermissionError, OSError):
                os.killpg(proc.pid, signal.SIGKILL)
        with contextlib.suppress(OSError):
            proc.kill()
        with contextlib.suppress(Exception):
            proc.communicate(timeout=3)
        return 124, b"", b"v3_build_wall_timeout"


def _load_lanes_config() -> dict[str, Any]:
    env_p = os.environ.get("CARBON_V3_BUILD_LANES_JSON", "").strip()
    cfg_path = pathlib.Path(env_p) if env_p else _DEFAULT_LANES_PATH
    if cfg_path.is_file():
        with contextlib.suppress(OSError, ValueError):
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    return {}


def run_v3_build_isolated(
    challenge_id: str,
    version: str,
    cfg: Mapping[str, Any],
    documents: Mapping[str, bytes],
    manifest_bytes: bytes,
    *,
    train_inputs: Any,
    train_targets: np.ndarray,
    infer_inputs: Any,
    seed: int = 0,
    extra_manifest: Mapping[str, Any] | None = None,
    wall_timeout_s: int = 300,
) -> dict[str, Any]:
    """Execute `build_audit_and_infer_v3` on the Dual-A6000 GPU pool or bounded local subprocess."""
    from carbon.jax_exam_v3 import seam_adapter_v3
    from carbon.jax_exam_v3.contract_v3 import ContractV3Refused, PolicySpec

    if os.environ.get("CARBON_V3_INPROC_BUILD") == "1":
        res = seam_adapter_v3.build_audit_and_infer_v3(
            challenge_id, version, cfg, documents, manifest_bytes,
            train_inputs=train_inputs, train_targets=train_targets,
            infer_inputs=infer_inputs, seed=seed, extra_manifest=extra_manifest,
        )
        return {
            "train_metrics": _clean_scalars(res["model"].train_metrics),
            "audit": _clean_scalars(res["audit"]),
            "predictions": res["predictions"],
            "sigma": res["sigma"],
            "state_bytes": res["state_bytes"],
            "door_source_identity": res["door_source_identity"],
            "build_device": "INPROC",
        }

    spec = seam_adapter_v3.spec_for(challenge_id, version)
    door_id = seam_adapter_v3.v3_door_source_identity(challenge_id, version)
    payload = _serialize_request(
        challenge_id,
        version,
        cfg,
        documents,
        manifest_bytes,
        train_inputs=train_inputs,
        train_targets=train_targets,
        infer_inputs=infer_inputs,
        seed=seed,
        extra_manifest=extra_manifest,
        expected_door_source_identity=door_id,
        is_policy=isinstance(spec, PolicySpec),
    )

    lanes_cfg = _load_lanes_config()
    lock_dir = pathlib.Path(
        lanes_cfg.get("lock_dir") or (pathlib.Path(tempfile.gettempdir()) / "carbon_v3_build_locks")
    )
    eff_timeout = max(10, min(int(wall_timeout_s), int(lanes_cfg.get("max_wall_timeout_s", 600))))
    gpu_lanes = [x for x in (lanes_cfg.get("gpu_lanes") or []) if isinstance(x, dict) and x.get("ssh_host")]

    # 1. Primary path: Dual-A6000 SSH GPU Worker Pool (public inputs only; 0 hidden exam bytes)
    if gpu_lanes:
        gpu_wait_s = float(lanes_cfg.get("gpu_queue_wait_s", 120.0))
        tried_hosts: set[str] = set()
        for _attempt in range(min(2, len(gpu_lanes))):
            try:
                with _acquire_slot_lock(lock_dir, "gpu_lane", len(gpu_lanes), wait_s=gpu_wait_s) as slot_idx:
                    lane = gpu_lanes[slot_idx]
                    host = str(lane["ssh_host"])
                    if host in tried_hosts and len(gpu_lanes) > 1:
                        lane = gpu_lanes[(slot_idx + 1) % len(gpu_lanes)]
                        host = str(lane["ssh_host"])
                    tried_hosts.add(host)
                    r_py = str(lane.get("python") or "python3")
                    r_repo = str(lane.get("repo") or "/home/carbon-grade/carbon-v3")
                    r_cache = str(lane.get("xla_cache") or "/home/carbon-grade/xla_cache")
                    r_name = str(lane.get("name") or host)
                    remote_inner = (
                        f"cd {shlex.quote(r_repo)} && "
                        f"PYTHONDONTWRITEBYTECODE=1 "
                        f"PYTHONPATH={shlex.quote(r_repo)} "
                        f"XLA_PYTHON_CLIENT_PREALLOCATE=false "
                        f"JAX_COMPILATION_CACHE_DIR={shlex.quote(r_cache)} "
                        f"CARBON_V3_DEVICE_LABEL={shlex.quote('GPU:' + r_name)} "
                        f"timeout -k 5 {eff_timeout} {shlex.quote(r_py)} -B -m carbon.development_session.v3_build_lane --worker-stdio"
                    )
                    ssh_cmd = [
                        "ssh",
                        "-o", "BatchMode=yes",
                        "-o", "ConnectTimeout=6",
                        host,
                        remote_inner,
                    ]
                    rc, out, _err = _run_subprocess_bounded(
                        ssh_cmd, payload, timeout_s=eff_timeout + 12, env=dict(os.environ)
                    )
                    if rc in (124, 137):
                        raise ContractV3Refused("v3_build_wall_timeout", f">{eff_timeout}s")
                    if _MARKER in out:
                        return _decode_worker_output(out)
            except ContractV3Refused:
                raise
            except Exception:
                continue

    # 2. Fallback path: SIGKILL-bounded, Eigen-single-thread local CPU subprocess pool
    cpu_lanes = max(1, int(lanes_cfg.get("local_fallback_lanes", 2)))
    cpu_cache = str(
        lanes_cfg.get("local_xla_cache")
        or (pathlib.Path(tempfile.gettempdir()) / "carbon_v3_xla_cache")
    )
    repo_root = str(pathlib.Path(__file__).resolve().parents[2])
    child_env = {
        **os.environ,
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": repo_root + (os.pathsep + os.environ["PYTHONPATH"] if os.environ.get("PYTHONPATH") else ""),
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "XLA_FLAGS": "--xla_cpu_multi_thread_eigen=false",
        "JAX_PLATFORMS": "cpu",
        "JAX_COMPILATION_CACHE_DIR": cpu_cache,
        "CARBON_V3_DEVICE_LABEL": "CPU:local",
    }
    mem_cap = int(lanes_cfg.get("local_mem_limit_bytes", 16 * 1024**3)) if os.name == "posix" else None
    with _acquire_slot_lock(lock_dir, "cpu_lane", cpu_lanes, wait_s=float(eff_timeout)) as _c_idx:
        rc, out, err = _run_subprocess_bounded(
            [sys.executable, "-B", "-m", "carbon.development_session.v3_build_lane", "--worker-stdio"],
            payload,
            timeout_s=eff_timeout,
            env=child_env,
            mem_limit_bytes=mem_cap,
        )
    if rc in (124, 137):
        raise ContractV3Refused("v3_build_wall_timeout", f">{eff_timeout}s")
    if _MARKER in out:
        return _decode_worker_output(out)
    err_tail = err.decode("utf-8", errors="replace").strip()[-240:]
    if "MemoryError" in err_tail or rc == -9:
        raise ContractV3Refused("v3_build_memory_exceeded", err_tail[:80])
    raise RuntimeError(f"v3 build worker failed rc={rc}: {err_tail}")


def _worker_stdio_main() -> int:
    cache_dir = os.environ.get("JAX_COMPILATION_CACHE_DIR", "").strip()
    if cache_dir:
        with contextlib.suppress(OSError):
            pathlib.Path(cache_dir).mkdir(mode=0o700, parents=True, exist_ok=True)
        os.environ["JAX_COMPILATION_CACHE_DIR"] = cache_dir

    from carbon.jax_exam_v3 import seam_adapter_v3
    from carbon.jax_exam_v3.contract_v3 import ContractV3Refused
    from carbon.level4.graph import GraphRefused

    raw_in = sys.stdin.buffer.read()
    with np.load(io.BytesIO(raw_in), allow_pickle=False) as arc:
        meta = json.loads(arc["meta_json"].tobytes().decode("utf-8"))
        cid = str(meta["challenge_id"])
        ver = str(meta["version"])
        cfg = dict(meta["cfg"])
        seed = int(meta["seed"])
        extra_manifest = meta.get("extra_manifest")
        expected_door = str(meta["expected_door_source_identity"])
        manifest_bytes = arc["manifest_bytes"].tobytes()
        documents = {
            dig: arc[f"doc_{i}"].tobytes()
            for i, dig in enumerate(meta["doc_digests"])
        }
        tr_x = _unpack_x("train_x", arc, meta)
        tr_y = arc["train_targets"].copy()
        in_x = _unpack_x("infer_x", arc, meta)

    actual_door = seam_adapter_v3.v3_door_source_identity(cid, ver)
    if actual_door != expected_door:
        raise RuntimeError(f"v3 worker door_source_identity mismatch: {actual_door} != {expected_door}")

    out_arrays: dict[str, np.ndarray] = {}
    try:
        res = seam_adapter_v3.build_audit_and_infer_v3(
            cid,
            ver,
            cfg,
            documents,
            manifest_bytes,
            train_inputs=tr_x,
            train_targets=tr_y,
            infer_inputs=in_x,
            seed=seed,
            extra_manifest=extra_manifest,
        )
        resp_meta = {
            "status": "OK",
            "train_metrics": _clean_scalars(res["model"].train_metrics),
            "audit": _clean_scalars(res["audit"]),
            "door_source_identity": res["door_source_identity"],
            "build_device": os.environ.get("CARBON_V3_DEVICE_LABEL", "WORKER"),
        }
        out_arrays["predictions"] = np.asarray(res["predictions"])
        out_arrays["sigma"] = np.asarray(res["sigma"])
        out_arrays["state_bytes"] = np.frombuffer(res["state_bytes"], dtype=np.uint8)
    except GraphRefused as exc:
        resp_meta = {"status": "REFUSED", "code": "v3_graph_op_not_allowlisted", "detail": str(exc)[:160]}
    except ContractV3Refused as exc:
        resp_meta = {"status": "REFUSED", "code": str(exc.code), "detail": str(exc.detail or "")[:160]}

    out_arrays["meta_json"] = np.frombuffer(
        json.dumps(resp_meta, sort_keys=True, separators=(",", ":")).encode("utf-8"),
        dtype=np.uint8,
    )
    buf = io.BytesIO()
    np.savez(buf, **out_arrays)
    b64 = base64.b64encode(buf.getvalue())
    sys.stdout.buffer.write(b"\n" + _MARKER + b64 + b"\n")
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    if "--worker-stdio" in sys.argv:
        raise SystemExit(_worker_stdio_main())
    raise SystemExit("Usage: python -m carbon.development_session.v3_build_lane --worker-stdio")
