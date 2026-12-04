"""Start ONE rehearsal door for any registered Challenge version on the disposable localnet, then stop it (G2, case-procs
G2 queue item; from the C4 step 6 kit, live-ops REV 5, review-b reads 8830, 9090, 9243, 9377).

    <checkout>/.venv/bin/python -B scripts/dev/rehearsal_door.py start <out> <inputs.json>
    <checkout>/.venv/bin/python -B scripts/dev/rehearsal_door.py stop <out>

Library use:  port = start(out)  ...  stop(out)   (stop in a finally). start(out) reads <out>/door/inputs.json, which the
``start`` command writes from its second argument.

INPUTS (inputs.json; nothing else is read):
- "challenge": [id, version] of a registered Challenge version (its registry rows decide everything else);
- "checkout": a DEVELOPMENT install checkout (``install_miner.sh --development-candidate``), clean; every door command
  runs from it, so ``receiver_setup start`` execs the receiver with its venv;
- "installed_state": that install's state dir; "k1_run": the localnet run dir holding k1-chain.env;
- "copy_file": the signed copy issued for the localnet receiver hotkey; "producer_public_key": the rehearsal producer
  public key (hex); "speed_key_file": an absolute 0600 file, or null (a scratch 32-byte key is made under <out>/door);
- optional "public_floor": a 40-hex public main commit (two-repo door, door-code 9650), written into receiver.json
  before start so the door's start check reads it; absent or null = not written. Pick it per door-code's case notes:
  a PASS floor is an ancestor whose diff to HEAD touches no served grading path, build input or served overlay row
  (never HEAD itself: that skips the ancestry and diff reads); a commit outside HEAD's history for not_an_ancestor; a
  floor before a served grading change for grading_differs. The checkout must be a full clone holding the floor.
WRITES: only <out>/<DOOR_DIR> (pool store, pack store, receiver state, logs, <RESULT_NAME>). A caller that already
reads another layout sets the two module names before start() (case-procs 2b: DOOR_DIR "s6", RESULT_NAME
"RESULT_S6.json"); the result keys it reads are state, port, info_names_family, record_checks, stop, exit_code.
STEPS: localnet binding check (netuid 2) -> init_pool_store -> import_copy -> ``receiver_setup prepare --staging`` (the
landed staging root, G2 D4) with --auto-grade -> receiver.json checks -> the terms text for a terms door (the
checkout's docs/terms/<version>.md, only when its sha256 is the registered pin) -> a scratch rehearsal K_crown as
receiver.json menu_draw key_file (32 random bytes, 0600, never copied off the host) -> start as our own child -> LISTENING
from its own output -> one GET of the public intake facts, which must name the Challenge version.
NEVER: a live door host (refused if a carbon-receiver unit runs here or a live door mark exists), a chain other than
the localnet, a port off 127.0.0.1, an owner value the registry rows lack (allowance_groups, request_buckets,
funder_map_file, version_closed_files, closed_to_new_submissions are never written).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

INFO_PATH = "/carbon/v1/construction/intake"
#: The work dir under <out> and the result file in it; a caller with another layout sets both before start().
DOOR_DIR = "door"
RESULT_NAME = "RESULT.json"
LISTEN_TIMEOUT_S = 900
STOP_TIMEOUT_S = 60
#: Host facts of a live door host (the 116 door root and the weights loop): a rehearsal never runs beside them.
LIVE_MARKS = (Path("/home/carbon/rs116c"), Path("/home/carbon/weights-116"))
OWNER_KEYS = frozenset(
    {
        "allowance_groups",
        "request_buckets",
        "funder_map_file",
        "version_closed_files",
        "closed_to_new_submissions",
    }
)
COUNTED = (
    "rerank_started",
    "rerank_crown",
    "former_registration",
    "Traceback",
    "refused",
)
K1_KEYS = (
    "CARBON_CHAIN_NETWORK",
    "CARBON_LOCALNET_GENESIS",
    "CARBON_LOCALNET_ENDPOINT",
    "CARBON_REHEARSAL_RECEIVER_HOTKEY",
)
_CHILDREN = (
    {}
)  # resolved out dir -> (Popen, log handle) of the receiver this process started

#: Run in the checkout's own venv (argv: checkout, receiver.json, id, version); prints one JSON line.
_TERMS_CHILD = """
import hashlib, json, os, sys
from pathlib import Path
checkout, path, challenge_id, version = sys.argv[1:5]
sys.path.insert(0, checkout)
from carbon.challenge_validator import submission_terms
from carbon.challenge_validator.direct_receiver import load_config
from carbon.development_session.profile import canonical
registered = submission_terms._registered(challenge_id, version)
if registered is None:
    print(json.dumps({"terms_door": False}))
    sys.exit(0)
terms_version, pinned = registered
text_file = Path(checkout) / "docs" / "terms" / (terms_version + ".md")
if pinned is None or not text_file.is_file() or hashlib.sha256(text_file.read_bytes()).hexdigest() != pinned:
    print("terms_text_mismatch: the registered terms text is absent, unpinned or another text")
    sys.exit(3)
cfg = json.loads(open(path, "rb").read())
if "submission_terms_text" in cfg:
    print("terms_step_refused: receiver.json already names a terms text")
    sys.exit(4)
cfg["submission_terms_text"] = str(text_file.absolute())
tmp = path + ".terms.tmp"
fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, os.stat(path).st_mode & 0o777)
with os.fdopen(fd, "wb") as handle:
    handle.write(canonical(cfg))
os.replace(tmp, path)
load_config(Path(path))
print(json.dumps({"terms_door": True, "terms_version": terms_version, "terms_sha256": pinned}))
"""


_BOUND_CHECK = (
    "from carbon.chain import networks as n; b = n.BOUND; "
    "assert (b.network, b.netuid) == ('localnet', 2), b; print('bound', b.network, b.netuid)"
)


_HEX40 = re.compile(r"[0-9a-f]{40}")

#: Run in the checkout's own venv (argv: checkout, receiver.json, floor); prints one JSON line. The door's start check
#: (direct_receiver public_floor_refusal, door-code 9650) then reads it at serve, against the git checkout it runs from.
_FLOOR_CHILD = """
import json, os, sys
from pathlib import Path
checkout, path, floor = sys.argv[1:4]
sys.path.insert(0, checkout)
from carbon.challenge_validator.direct_receiver import load_config
from carbon.development_session.profile import canonical
cfg = json.loads(open(path, "rb").read())
if "public_floor" in cfg:
    print("floor_step_refused: receiver.json already names a public_floor")
    sys.exit(4)
cfg["public_floor"] = floor
tmp = path + ".floor.tmp"
fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, os.stat(path).st_mode & 0o777)
with os.fdopen(fd, "wb") as handle:
    handle.write(canonical(cfg))
os.replace(tmp, path)
load_config(Path(path))
print(json.dumps({"public_floor": floor}))
"""

#: Run in the checkout's own venv (argv: checkout, receiver.json, key file); prints one JSON line.
_MENU_CHILD = """
import json, os, sys
from pathlib import Path
checkout, path, key_file = sys.argv[1:4]
sys.path.insert(0, checkout)
from carbon.challenge_validator.direct_receiver import load_config
from carbon.development_session.profile import canonical
cfg = json.loads(open(path, "rb").read())
if "menu_draw" in cfg:
    print("menu_step_refused: receiver.json already names a menu_draw key")
    sys.exit(4)
cfg["menu_draw"] = {"key_file": key_file}
tmp = path + ".menu.tmp"
fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, os.stat(path).st_mode & 0o777)
with os.fdopen(fd, "wb") as handle:
    handle.write(canonical(cfg))
os.replace(tmp, path)
load_config(Path(path))
print(json.dumps({"menu_draw": True}))
"""


class RehearsalRefused(RuntimeError):
    """A typed stop: the code is the result, nothing is retried."""

    def __init__(self, code, detail=""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail = code, detail


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _door(out):
    return Path(out).resolve() / DOOR_DIR


def _result(out, **fields):
    path = _door(out) / RESULT_NAME
    body = (
        json.loads(path.read_text())
        if path.is_file()
        else {"schema": "carbon.rehearsal-door.v1"}
    )
    body.update(fields)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
    os.replace(tmp, path)
    return body


def chain_env(k1_run):
    """KEY=VALUE pairs of k1-chain.env (export lines), nothing executed; the localnet and its four keys or refused."""
    env = {}
    for line in (Path(k1_run) / "k1-chain.env").read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        line = line.removeprefix("export ")
        key, _, value = line.partition("=")
        env[key.strip()] = value.strip().strip("'\"")
    for need in K1_KEYS:
        if not env.get(need):
            raise RehearsalRefused("k1_env_incomplete", need)
    if env["CARBON_CHAIN_NETWORK"] != "localnet":
        raise RehearsalRefused("k1_env_not_localnet", env["CARBON_CHAIN_NETWORK"])
    return {key: env[key] for key in K1_KEYS}


def read_inputs(path):
    """The inputs document, every key present and of its kind, or refused (nothing is defaulted)."""
    inputs = json.loads(Path(path).read_text())
    want = {
        "challenge",
        "checkout",
        "installed_state",
        "k1_run",
        "copy_file",
        "producer_public_key",
        "speed_key_file",
    }
    # optional (two-repo door rehearsal, door-code 9650): public_floor, a 40-hex public main commit or null
    if type(inputs) is not dict or set(inputs) - {"public_floor"} != want:
        raise RehearsalRefused(
            "inputs_keys",
            ",".join(
                sorted(
                    want
                    ^ (set(inputs if type(inputs) is dict else {}) - {"public_floor"})
                )
            ),
        )
    challenge = inputs["challenge"]
    if (
        type(challenge) is not list
        or len(challenge) != 2
        or not all(type(v) is str and v for v in challenge)
    ):
        raise RehearsalRefused("inputs_challenge")
    floor = inputs.setdefault("public_floor", None)
    if floor is not None and (type(floor) is not str or not _HEX40.fullmatch(floor)):
        raise RehearsalRefused("inputs_public_floor")
    for key in ("checkout", "installed_state", "k1_run", "copy_file"):
        if type(inputs[key]) is not str or not Path(inputs[key]).is_absolute():
            raise RehearsalRefused("inputs_path", key)
    speed = inputs["speed_key_file"]
    if speed is not None and (type(speed) is not str or not Path(speed).is_absolute()):
        raise RehearsalRefused("inputs_path", "speed_key_file")
    return inputs


def _run(cmd, *, env, cwd, log, timeout=600):
    with open(log, "w") as handle:
        done = subprocess.run(
            cmd,
            env=env,
            cwd=cwd,
            stdout=handle,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            check=False,
        )
    return done.returncode, Path(log).read_text(errors="replace")


def typed(text):
    """The typed code of a refusal: the "refused" key of a JSON line, else a lowercase code line, else the last line."""
    lines = text.strip().splitlines()
    for line in reversed(lines):
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict) and obj.get("refused"):
            return str(obj["refused"])[:120]
    for line in reversed(lines):
        head = line.split(":", 1)[0].strip()
        if head and head.replace("_", "").isalnum() and head.islower():
            return head
    return (lines or ["no_output"])[-1][:120]


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _git(checkout, *args):
    return subprocess.run(
        ["git", "-C", str(checkout), *args], capture_output=True, text=True, check=True
    ).stdout


def _guards(checkout, py):
    for mark in LIVE_MARKS:
        if mark.exists():
            raise RehearsalRefused("live_door_host", str(mark))
    units = subprocess.run(
        [
            "systemctl",
            "--user",
            "list-units",
            "--no-legend",
            "--plain",
            "carbon-receiver-*",
        ],
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    if units.strip():
        raise RehearsalRefused(
            "receiver_unit_on_this_host", "a carbon-receiver unit runs here"
        )
    status = _git(checkout, "status", "--porcelain", "--untracked-files=all")
    if status.strip():
        raise RehearsalRefused(
            "checkout_not_clean", f"{len(status.splitlines())} paths"
        )
    if not Path(py).is_file():
        raise RehearsalRefused("checkout_has_no_venv")
    return _git(checkout, "rev-parse", "HEAD").strip()


def start(out):
    """Import, prepare (staging root) and start the rehearsal receiver; return its 127.0.0.1 port once LISTENING."""
    out = Path(out).resolve()
    door = _door(out)
    inputs = read_inputs(door / "inputs.json")
    challenge_id, version = inputs["challenge"]
    checkout = Path(inputs["checkout"])
    py = str(checkout / ".venv" / "bin" / "python")
    _result(out, started=_now(), state="STARTING", challenge=[challenge_id, version])
    head = _guards(checkout, py)
    chain = chain_env(inputs["k1_run"])
    hotkey = chain["CARBON_REHEARSAL_RECEIVER_HOTKEY"]
    env = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(door),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": str(checkout),
    }
    env.update(chain)
    _result(
        out,
        checkout=str(checkout),
        checkout_head=head,
        copy_sha256=_sha(inputs["copy_file"]),
    )

    rc, text = _run(
        [py, "-B", "-c", _BOUND_CHECK],
        env=env, cwd=checkout, log=door / "bound.log", timeout=60,
    )  # fmt: skip
    if rc:
        raise RehearsalRefused("not_bound_to_the_localnet", typed(text))

    pool = door / "pool"
    pool.mkdir(mode=0o700)
    rc, text = _run(
        [py, "-B", "scripts/dev/sealed_exam/init_pool_store.py", "--path", str(pool / "lean-pool.sqlite3")],
        env=env, cwd=checkout, log=door / "pool.log", timeout=120,
    )  # fmt: skip
    if rc:
        raise RehearsalRefused("pool_store_refused", typed(text))

    speed = inputs["speed_key_file"]
    if speed is None:
        speed = door / "scratch-kspeed.key"
        fd = os.open(speed, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(os.urandom(32))
    speed = str(Path(speed).resolve())

    store = door / "pack-store"
    rc, text = _run(
        [py, "-B", "scripts/dev/sealed_exam/import_copy.py", "--store", str(store), "--copy", inputs["copy_file"],
         "--hotkey", hotkey, "--producer-public-key", inputs["producer_public_key"]],
        env=env, cwd=checkout, log=door / "import.log", timeout=600,
    )  # fmt: skip
    if rc:
        raise RehearsalRefused("import_copy_refused", typed(text))
    digest = json.loads(text.strip().splitlines()[-1])["canonical_digest"]
    _result(out, pack_canonical_digest=digest)

    port = _free_port()
    state = door / "receiver-state"
    rc, text = _run(
        [py, "-B", "-m", "carbon.challenge_validator.receiver_setup", "prepare", "--staging",
         "--installed-state", inputs["installed_state"], "--receiver-state", str(state), "--hotkey", hotkey,
         "--challenge", challenge_id, version, "--pack-store", str(store), "--pack-digest", digest,
         "--speed-sample-key-file", speed, "--auto-grade", "--auto-grade-pool-store", str(pool / "lean-pool.sqlite3"),
         "--port", str(port)],
        env=env, cwd=checkout, log=door / "prepare.log", timeout=900,
    )  # fmt: skip
    if rc:
        raise RehearsalRefused("prepare_refused", typed(text))

    config_path = state / "receiver" / "receiver.json"
    cfg = json.loads(config_path.read_text())
    net = cfg.get("chain_network") or {}
    checks = {
        "localnet": net.get("network") == "localnet"
        and net.get("genesis") == chain["CARBON_LOCALNET_GENESIS"],
        "staging root": (state / "receiver" / "STAGING").is_file(),
        "host 127.0.0.1": cfg.get("host") == "127.0.0.1",
        "port ours": cfg.get("port") == port,
        "challenge": (cfg.get("challenge") or {}).get("id") == challenge_id
        and (cfg.get("challenge") or {}).get("version") == version,
        "no owner key written": not OWNER_KEYS & set(cfg),
    }
    _result(out, receiver_json_keys=sorted(cfg), record_checks=checks)
    if not all(checks.values()):
        raise RehearsalRefused(
            "receiver_record_wrong", ",".join(k for k, v in checks.items() if not v)
        )

    # a SCRATCH rehearsal K_crown (32 random bytes, 0600, under <out>/<DOOR_DIR>, never copied off the host) as
    # receiver.json menu_draw key_file, so crown_average_host.install installs the row-check key a pool family's row
    # check needs (C4 run 9 menu_rowcheck_unavailable); prepare --crown-key-file is the landed form once it lands
    kcrown = door / "scratch-kcrown.key"
    fd = os.open(kcrown, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(os.urandom(32))
    rc, text = _run(
        [py, "-B", "-c", _MENU_CHILD, str(checkout), str(config_path), str(kcrown.resolve())],
        env=env, cwd=checkout, log=door / "menu.log", timeout=120,
    )  # fmt: skip
    if rc:
        raise RehearsalRefused("menu_step_refused", typed(text))
    _result(out, menu_draw="scratch rehearsal K_crown, 32 bytes, 0600")

    if (
        inputs["public_floor"] is not None
    ):  # two-repo door: the floor the door's start check reads
        rc, text = _run(
            [py, "-B", "-c", _FLOOR_CHILD, str(checkout), str(config_path), inputs["public_floor"]],
            env=env, cwd=checkout, log=door / "floor.log", timeout=120,
        )  # fmt: skip
        if rc:
            raise RehearsalRefused("floor_step_refused", typed(text))
        _result(out, public_floor=inputs["public_floor"])

    rc, text = _run(
        [py, "-B", "-c", _TERMS_CHILD, str(checkout), str(config_path), challenge_id, version],
        env=env, cwd=checkout, log=door / "terms.log", timeout=120,
    )  # fmt: skip
    if rc:
        raise RehearsalRefused(
            (
                "terms_text_mismatch"
                if "terms_text_mismatch" in text
                else "terms_step_refused"
            ),
            typed(text),
        )
    _result(out, terms=json.loads(text.strip().splitlines()[-1]))

    receiver_log = door / "receiver.log"
    log = open(receiver_log, "w")  # noqa: SIM115 - the child holds it
    child = subprocess.Popen(
        [py, "-B", "-m", "carbon.challenge_validator.receiver_setup", "start", "--receiver-state", str(state)],
        env=env, cwd=checkout, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
    )  # fmt: skip
    _CHILDREN[str(out)] = (child, log)
    (door / "receiver.pid").write_text(f"{child.pid}\n")
    began = time.monotonic()
    while time.monotonic() - began < LISTEN_TIMEOUT_S:
        if child.poll() is not None:
            raise RehearsalRefused(
                "receiver_exited_before_listening",
                typed((door / "receiver.log").read_text(errors="replace")),
            )
        if '"LISTENING"' in (door / "receiver.log").read_text(errors="replace"):
            break
        time.sleep(2)
    else:
        stop(out)
        raise RehearsalRefused("listening_timeout", f"{LISTEN_TIMEOUT_S} s")
    seconds = round(time.monotonic() - began, 1)

    with urllib.request.urlopen(
        f"http://127.0.0.1:{port}{INFO_PATH}", timeout=30
    ) as reply:
        info = json.loads(reply.read(1024 * 1024))
    names = challenge_id in json.dumps(info) and version in json.dumps(info)
    _result(
        out,
        state="LISTENING",
        port=port,
        listening_seconds=seconds,
        info_top_keys=sorted(info),
        info_names_family=names,
    )
    if not names:
        stop(out)
        raise RehearsalRefused("info_does_not_name_the_challenge")
    return port


def stop(out):
    """SIGTERM the receiver group, SIGKILL after STOP_TIMEOUT_S; reap it; record its exit code and log line counts.
    A second call after a recorded stop keeps the first record."""
    door = _door(out)
    pid_file = door / "receiver.pid"
    if not pid_file.is_file():
        path = door / RESULT_NAME
        body = json.loads(path.read_text()) if path.is_file() else {}
        if body.get("stopped"):
            return body
        return _result(out, stopped=_now(), stop="no_receiver")
    pid = int(pid_file.read_text())
    child, log = _CHILDREN.pop(str(Path(out).resolve()), (None, None))
    how, code = "sigterm", None
    try:
        os.killpg(pid, signal.SIGTERM)
    except ProcessLookupError:
        how = "already_exited"
    if child is not None:
        try:
            code = child.wait(timeout=STOP_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            code = child.wait(timeout=30)
            how = "sigkill"
        log.close()
    else:
        for _ in range(STOP_TIMEOUT_S):
            try:
                done, status = os.waitpid(pid, os.WNOHANG)
                if done:
                    code = os.waitstatus_to_exitcode(status)
                    break
            except ChildProcessError:
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    break
            time.sleep(1)
        else:
            try:
                os.killpg(pid, signal.SIGKILL)
                how = "sigkill"
            except ProcessLookupError:
                pass
    pid_file.unlink()
    text = (
        (door / "receiver.log").read_text(errors="replace")
        if (door / "receiver.log").is_file()
        else ""
    )
    return _result(
        out,
        stopped=_now(),
        stop=how,
        exit_code=code,
        log_counts={k: text.count(k) for k in COUNTED},
    )


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["stop"] and len(argv) == 2:
        print(json.dumps(stop(argv[1]), sort_keys=True))
        return 0
    if argv[:1] != ["start"] or len(argv) != 3:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    out = Path(argv[1]).resolve()
    door = _door(out)
    door.mkdir(mode=0o700, parents=True)  # must not exist: one rehearsal per out dir
    (door / "inputs.json").write_bytes(Path(argv[2]).read_bytes())
    code = 0
    try:
        print("REHEARSAL DOOR LISTENING on 127.0.0.1 port", start(out))
    except RehearsalRefused as refusal:
        _result(
            out,
            state="REFUSED",
            refusal=refusal.code,
            refusal_detail=refusal.detail[:200],
        )
        print("REHEARSAL DOOR REFUSED", refusal.code)
        code = 1
    except Exception as error:  # noqa: BLE001 - any other error is a typed stop too
        _result(
            out,
            state="REFUSED",
            refusal="untyped_error",
            refusal_detail=type(error).__name__,
        )
        print("REHEARSAL DOOR REFUSED untyped_error", type(error).__name__)
        code = 1
    return code


if __name__ == "__main__":
    raise SystemExit(main())
