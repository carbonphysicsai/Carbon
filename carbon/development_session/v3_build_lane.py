"""Isolated Carbon-JAX v3 build lane pool: Dual-A6000 persistent warm GPU worker pool + SIGKILL-bounded CPU fallback."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import itertools
import json
import math
import os
import pathlib
import shlex
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping
from typing import Any

import numpy as np

_MARKER = b"CARBON_V3_BUILD_RESULT_B64:"
_PING_MAGIC = b"CARBON_V3_PING_V1"
_DEFAULT_LANES_PATH = pathlib.Path(
    os.environ.get("CARBON_V3_BUILD_LANES_JSON", "/var/run/carbon/v3-build-lanes.json")
)
_RR_COUNTER = itertools.count()
_MAX_DAEMON_BUILDS = 48


def _code_fingerprint() -> str:
    root = pathlib.Path(__file__).resolve().parents[2]
    h = hashlib.sha256()
    paths = sorted((root / "carbon" / "jax_exam_v3").glob("*.py")) + [
        pathlib.Path(__file__).resolve()
    ]
    for p in paths:
        if p.is_file():
            h.update(p.name.encode("utf-8") + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()[:24]


def _pack_x(
    prefix: str, x: Any, arrays: dict[str, np.ndarray], meta: dict[str, Any]
) -> None:
    if getattr(x, "_fields", None) == ("theta", "obs_0", "ref_seq"):
        meta[f"{prefix}_kind"] = "policy_named"
        meta[f"{prefix}_len"] = len(x)
        for i, a in enumerate(x):
            arrays[f"{prefix}_{i}"] = np.asarray(a)
    elif isinstance(x, tuple):
        is_pol_ext = (
            len(x) >= 3
            and getattr(x, "_fields", None) is None
            and meta.get("is_policy", False)
        )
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
        elif isinstance(v, (list, tuple)) and all(
            isinstance(x, (int, str, float, bool)) for x in v
        ):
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
        time.sleep(0.05)


def _decode_worker_output(stdout_bytes: bytes) -> dict[str, Any]:
    from carbon.jax_exam_v3.contract_v3 import ContractV3Refused

    if _MARKER not in stdout_bytes:
        raise RuntimeError("v3 worker missing result marker")
    b64_part = stdout_bytes.split(_MARKER)[-1].strip().splitlines()[0].strip()
    raw_npz = base64.b64decode(b64_part, validate=True)
    with np.load(io.BytesIO(raw_npz), allow_pickle=False) as arc:
        meta = json.loads(arc["meta_json"].tobytes().decode("utf-8"))
        if meta.get("status") == "REFUSED":
            code, detail, bdev = (
                str(meta["code"]),
                str(meta.get("detail") or ""),
                str(meta.get("build_device") or ""),
            )
            if bdev == "CPU:local" and code in (
                "v3_grad_latency_exceeded",
                "v3_forward_latency_exceeded",
                "v3_jit_compile_timeout",
            ):
                raise RuntimeError(f"off_reference_timing_on_cpu_local:{code}:{detail}")
            exc = ContractV3Refused(code, detail)
            exc.build_device = bdev  # type: ignore[attr-defined]
            raise exc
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


def _run_subprocess_bounded(
    cmd: list[str],
    payload: bytes,
    *,
    timeout_s: int,
    env: dict[str, str] | None = None,
    mem_limit_bytes: int | None = None,
) -> tuple[int, bytes, bytes]:
    def _preexec() -> None:
        os.setsid()
        if mem_limit_bytes is not None:
            with contextlib.suppress(ImportError, ValueError, OSError):
                import resource

                resource.setrlimit(
                    resource.RLIMIT_AS, (mem_limit_bytes, mem_limit_bytes)
                )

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
    """Execute `build_audit_and_infer_v3` on the Dual-A6000 persistent warm GPU pool or bounded local subprocess."""
    from carbon.jax_exam_v3 import seam_adapter_v3
    from carbon.jax_exam_v3.contract_v3 import ContractV3Refused, PolicySpec

    if os.environ.get("CARBON_V3_INPROC_BUILD") == "1":
        res = seam_adapter_v3.build_audit_and_infer_v3(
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
        lanes_cfg.get("lock_dir")
        or (pathlib.Path(tempfile.gettempdir()) / "carbon_v3_build_locks")
    )
    eff_timeout = max(
        10, min(int(wall_timeout_s), int(lanes_cfg.get("max_wall_timeout_s", 600)))
    )
    gpu_lanes = [
        x
        for x in (lanes_cfg.get("gpu_lanes") or [])
        if isinstance(x, dict) and x.get("ssh_host")
    ]

    # 1. Primary path: Dual-A6000 Persistent Warm GPU Worker Pool (public inputs only; 0 hidden exam bytes).
    # When the advance round started laneless (`grade_lanes.current() is None`), do NOT call `grade_lanes.released()`,
    # which would force a redundant local-lane retake stall after the remote GPU build has already finished everything.
    if gpu_lanes:
        from carbon.reconstruction import grade_lanes

        gpu_wait_s = float(lanes_cfg.get("gpu_queue_wait_s", 180.0))
        unique_hosts = {str(x["ssh_host"]) for x in gpu_lanes}
        tried_hosts: set[str] = set()
        lane_ctx = (
            grade_lanes.released()
            if grade_lanes.current() is not None
            else contextlib.nullcontext()
        )
        with lane_ctx:
            for _attempt in range(min(2, max(1, len(unique_hosts)))):
                try:
                    with _acquire_slot_lock(
                        lock_dir, "gpu_lane", len(gpu_lanes), wait_s=gpu_wait_s
                    ) as slot_idx:
                        lane = gpu_lanes[slot_idx]
                        host = str(lane["ssh_host"])
                        if host in tried_hosts and len(unique_hosts) > 1:
                            continue
                        tried_hosts.add(host)
                        r_py = str(lane.get("python") or "python3")
                        r_repo = str(
                            lane.get("repo")
                            or os.environ.get("CARBON_V3_REMOTE_REPO", ".")
                        )
                        r_cache = str(
                            lane.get("xla_cache")
                            or os.environ.get(
                                "CARBON_V3_REMOTE_XLA_CACHE", "/tmp/carbon_v3_xla_cache"
                            )
                        )
                        r_name = str(lane.get("name") or f"slot{slot_idx}")
                        safe_slot = "".join(
                            ch if ch.isalnum() or ch in "-_" else "_" for ch in r_name
                        )
                        r_sock = str(
                            lane.get("socket")
                            or f"/tmp/carbon_v3_workers/worker_{safe_slot}.sock"
                        )
                        r_audit_lock = str(
                            lane.get("audit_lock")
                            or "/tmp/carbon_v3_workers/gpu_audit.lock"
                        )
                        use_daemon = lane.get("warm_daemon", True) is not False
                        worker_flag = (
                            f"--slot-client {shlex.quote(r_sock)}"
                            if use_daemon
                            else "--worker-stdio"
                        )
                        remote_inner = (
                            f"cd {shlex.quote(r_repo)} && "
                            f"PYTHONDONTWRITEBYTECODE=1 "
                            f"PYTHONPATH={shlex.quote(r_repo)} "
                            f"XLA_PYTHON_CLIENT_PREALLOCATE=false "
                            f"XLA_FLAGS=--xla_gpu_autotune_level=1 "
                            f"JAX_COMPILATION_CACHE_DIR={shlex.quote(r_cache)} "
                            f"CARBON_V3_AUDIT_LOCK_FILE={shlex.quote(r_audit_lock)} "
                            f"CARBON_V3_DEVICE_LABEL={shlex.quote('GPU:' + r_name)} "
                            f"timeout -k 5 {eff_timeout} {shlex.quote(r_py)} -B -m carbon.development_session.v3_build_lane {worker_flag}"
                        )
                        ssh_cmd = [
                            "ssh",
                            "-o",
                            "BatchMode=yes",
                            "-o",
                            "ConnectTimeout=6",
                            host,
                            remote_inner,
                        ]
                        rc, out, _err = _run_subprocess_bounded(
                            ssh_cmd,
                            payload,
                            timeout_s=eff_timeout + 12,
                            env=dict(os.environ),
                        )
                        if rc in (124, 137):
                            raise ContractV3Refused(
                                "v3_build_wall_timeout", f">{eff_timeout}s"
                            )
                        if _MARKER in out:
                            return _decode_worker_output(out)
                except ContractV3Refused:
                    raise
                except Exception:  # noqa: BLE001, S112
                    continue

    # 2. Fallback path: SIGKILL-bounded, Eigen-single-thread local CPU subprocess pool
    from carbon.reconstruction import grade_lanes

    cpu_lanes = max(1, int(lanes_cfg.get("local_fallback_lanes", 2)))
    cpu_cache = str(
        lanes_cfg.get("local_xla_cache")
        or (pathlib.Path(tempfile.gettempdir()) / "carbon_v3_xla_cache")
    )
    repo_root = str(pathlib.Path(__file__).resolve().parents[2])
    child_env = {
        **os.environ,
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": repo_root
        + (
            os.pathsep + os.environ["PYTHONPATH"]
            if os.environ.get("PYTHONPATH")
            else ""
        ),
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "XLA_FLAGS": "--xla_cpu_multi_thread_eigen=false",
        "JAX_PLATFORMS": "cpu",
        "JAX_COMPILATION_CACHE_DIR": cpu_cache,
        "CARBON_V3_DEVICE_LABEL": "CPU:local",
    }
    mem_cap = (
        int(lanes_cfg.get("local_mem_limit_bytes", 16 * 1024**3))
        if os.name == "posix"
        else None
    )
    with (
        grade_lanes.laned(),
        _acquire_slot_lock(
            lock_dir, "cpu_lane", cpu_lanes, wait_s=float(eff_timeout)
        ) as _c_idx,
    ):
        rc, out, err = _run_subprocess_bounded(
            [
                sys.executable,
                "-B",
                "-m",
                "carbon.development_session.v3_build_lane",
                "--worker-stdio",
            ],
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


def _execute_payload_bytes(raw_in: bytes) -> bytes:
    cache_dir = os.environ.get("JAX_COMPILATION_CACHE_DIR", "").strip()
    if cache_dir:
        with contextlib.suppress(OSError):
            pathlib.Path(cache_dir).mkdir(mode=0o700, parents=True, exist_ok=True)
        os.environ["JAX_COMPILATION_CACHE_DIR"] = cache_dir

    from carbon.jax_exam_v3 import seam_adapter_v3
    from carbon.jax_exam_v3.contract_v3 import ContractV3Refused
    from carbon.level4.graph import GraphRefused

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
            dig: arc[f"doc_{i}"].tobytes() for i, dig in enumerate(meta["doc_digests"])
        }
        tr_x = _unpack_x("train_x", arc, meta)
        tr_y = arc["train_targets"].copy()
        in_x = _unpack_x("infer_x", arc, meta)

    actual_door = seam_adapter_v3.v3_door_source_identity(cid, ver)
    if actual_door != expected_door:
        raise RuntimeError(
            f"v3 worker door_source_identity mismatch: {actual_door} != {expected_door}"
        )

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
        resp_meta = {
            "status": "REFUSED",
            "code": "v3_graph_op_not_allowlisted",
            "detail": str(exc)[:160],
            "build_device": os.environ.get("CARBON_V3_DEVICE_LABEL", "WORKER"),
        }
    except ContractV3Refused as exc:
        resp_meta = {
            "status": "REFUSED",
            "code": str(exc.code),
            "detail": str(exc.detail or "")[:160],
            "build_device": os.environ.get("CARBON_V3_DEVICE_LABEL", "WORKER"),
        }

    out_arrays["meta_json"] = np.frombuffer(
        json.dumps(resp_meta, sort_keys=True, separators=(",", ":")).encode("utf-8"),
        dtype=np.uint8,
    )
    buf = io.BytesIO()
    np.savez(buf, **out_arrays)
    return base64.b64encode(buf.getvalue())


def _worker_stdio_main() -> int:
    raw_in = sys.stdin.buffer.read()
    b64 = _execute_payload_bytes(raw_in)
    sys.stdout.buffer.write(b"\n" + _MARKER + b64 + b"\n")
    sys.stdout.buffer.flush()
    return 0


def _recv_exact(conn: socket.socket, n: int) -> bytes:
    chunks: list[bytes] = []
    rem = n
    while rem > 0:
        part = conn.recv(min(65536, rem))
        if not part:
            raise EOFError("unexpected EOF on worker socket")
        chunks.append(part)
        rem -= len(part)
    return b"".join(chunks)


def _send_frame(conn: socket.socket, body: bytes) -> None:
    conn.sendall(struct.pack("!Q", len(body)))
    conn.sendall(body)


def _recv_frame(conn: socket.socket) -> bytes:
    hdr = _recv_exact(conn, 8)
    (size,) = struct.unpack("!Q", hdr)
    if size > 512 * 1024 * 1024:
        raise ValueError(f"worker frame too large: {size}")
    return _recv_exact(conn, size)


def _kill_daemon_pidfile(pid_path: pathlib.Path, sock_path: pathlib.Path) -> None:
    with contextlib.suppress(OSError, ValueError):
        if pid_path.is_file():
            dpid = int(pid_path.read_text(encoding="utf-8").strip())
            if dpid > 1:
                with contextlib.suppress(ProcessLookupError, PermissionError, OSError):
                    os.killpg(dpid, signal.SIGKILL)
                with contextlib.suppress(ProcessLookupError, PermissionError, OSError):
                    os.kill(dpid, signal.SIGKILL)
    with contextlib.suppress(OSError):
        sock_path.unlink(missing_ok=True)
    with contextlib.suppress(OSError):
        pid_path.unlink(missing_ok=True)


def _spawn_daemon_detached(sock_path: pathlib.Path) -> None:
    log_path = pathlib.Path(f"{sock_path}.log")
    log_fd = os.open(str(log_path), os.O_CREAT | os.O_WRONLY | os.O_APPEND, 0o600)
    try:
        subprocess.Popen(
            [
                sys.executable,
                "-B",
                "-m",
                "carbon.development_session.v3_build_lane",
                "--slot-daemon",
                str(sock_path),
            ],
            stdin=subprocess.DEVNULL,
            stdout=log_fd,
            stderr=log_fd,
            env=dict(os.environ),
            start_new_session=True,
            close_fds=True,
        )
    finally:
        with contextlib.suppress(OSError):
            os.close(log_fd)


def _ping_daemon(sock_path: pathlib.Path, timeout_s: float = 1.5) -> str | None:
    if not sock_path.exists():
        return None
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout_s)
            s.connect(str(sock_path))
            _send_frame(s, _PING_MAGIC)
            resp = _recv_frame(s)
            return resp.decode("utf-8")
    except Exception:  # noqa: BLE001
        return None


def _ensure_warm_daemon(sock_path: pathlib.Path, want_fp: str) -> bool:
    sock_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    got_fp = _ping_daemon(sock_path)
    if got_fp == want_fp:
        return True
    lock_path = pathlib.Path(f"{sock_path}.spawn.lock")
    pid_path = pathlib.Path(f"{sock_path}.pid")
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        with contextlib.suppress(ImportError):
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX)
        got_fp = _ping_daemon(sock_path)
        if got_fp == want_fp:
            return True
        _kill_daemon_pidfile(pid_path, sock_path)
        _spawn_daemon_detached(sock_path)
        deadline = time.monotonic() + 20.0
        while time.monotonic() < deadline:
            if _ping_daemon(sock_path, timeout_s=1.0) == want_fp:
                return True
            time.sleep(0.1)
        return False
    finally:
        with contextlib.suppress(ImportError, OSError):
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_UN)
        with contextlib.suppress(OSError):
            os.close(fd)


def _slot_daemon_main(sock_str: str) -> int:
    sock_path = pathlib.Path(sock_str)
    sock_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    pid_path = pathlib.Path(f"{sock_path}.pid")
    fp = _code_fingerprint()

    cache_dir = os.environ.get("JAX_COMPILATION_CACHE_DIR", "").strip()
    if cache_dir:
        with contextlib.suppress(OSError):
            pathlib.Path(cache_dir).mkdir(mode=0o700, parents=True, exist_ok=True)
        os.environ["JAX_COMPILATION_CACHE_DIR"] = cache_dir

    # Pre-warm JAX, Optax, CUDA context, and registry once per persistent daemon
    import jax
    import jax.numpy as jnp
    import optax  # noqa: F401
    from carbon.jax_exam_v3 import seam_adapter_v3  # noqa: F401

    jax.block_until_ready(
        jnp.ones((2, 2), dtype=jnp.float32) @ jnp.ones((2, 2), dtype=jnp.float32)
    )

    with contextlib.suppress(OSError):
        sock_path.unlink(missing_ok=True)
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(str(sock_path))
    os.chmod(str(sock_path), 0o600)
    srv.listen(8)
    pid_path.write_text(str(os.getpid()), encoding="utf-8")
    os.chmod(str(pid_path), 0o600)

    served_builds = 0
    try:
        while True:
            conn, _ = srv.accept()
            recycle_now = False
            with conn:
                req = _recv_frame(conn)
                if req == _PING_MAGIC:
                    _send_frame(conn, fp.encode("utf-8"))
                    continue
                b64 = _execute_payload_bytes(req)
                _send_frame(conn, b64)
                served_builds += 1
                if served_builds >= _MAX_DAEMON_BUILDS:
                    recycle_now = True
            if recycle_now:
                with contextlib.suppress(OSError):
                    srv.close()
                with contextlib.suppress(OSError):
                    sock_path.unlink(missing_ok=True)
                with contextlib.suppress(OSError):
                    pid_path.unlink(missing_ok=True)
                _spawn_daemon_detached(sock_path)
                return 0
    finally:
        with contextlib.suppress(OSError):
            srv.close()
        with contextlib.suppress(OSError):
            if pid_path.is_file() and pid_path.read_text(
                encoding="utf-8"
            ).strip() == str(os.getpid()):
                sock_path.unlink(missing_ok=True)
                pid_path.unlink(missing_ok=True)


def _slot_client_main(sock_str: str) -> int:
    sock_path = pathlib.Path(sock_str)
    pid_path = pathlib.Path(f"{sock_path}.pid")
    raw_in = sys.stdin.buffer.read()
    want_fp = _code_fingerprint()

    def _on_term(_signum, _frame):
        _kill_daemon_pidfile(pid_path, sock_path)
        raise SystemExit(124)

    signal.signal(signal.SIGTERM, _on_term)
    signal.signal(signal.SIGINT, _on_term)

    if _ensure_warm_daemon(sock_path, want_fp):
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.connect(str(sock_path))
                _send_frame(s, raw_in)
                b64 = _recv_frame(s)
            sys.stdout.buffer.write(b"\n" + _MARKER + b64 + b"\n")
            sys.stdout.buffer.flush()
            return 0
        except Exception:  # noqa: BLE001
            _kill_daemon_pidfile(pid_path, sock_path)

    # Resilient fallback: execute directly in-process if socket daemon threw or was killed
    b64 = _execute_payload_bytes(raw_in)
    sys.stdout.buffer.write(b"\n" + _MARKER + b64 + b"\n")
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    if "--slot-daemon" in sys.argv:
        idx = sys.argv.index("--slot-daemon")
        raise SystemExit(_slot_daemon_main(sys.argv[idx + 1]))
    if "--slot-client" in sys.argv:
        idx = sys.argv.index("--slot-client")
        raise SystemExit(_slot_client_main(sys.argv[idx + 1]))
    if "--worker-stdio" in sys.argv:
        raise SystemExit(_worker_stdio_main())
    raise SystemExit(
        "Usage: python -m carbon.development_session.v3_build_lane [--worker-stdio|--slot-client SOCK|--slot-daemon SOCK]"
    )
