"""One validator host: a receiver service per Challenge, its proxy, its status.

    scripts/install_validator.sh --setup --hotkey SS58 [--challenges current|all|ID@VERSION,...]
                                 (--exam-source FILE | --packs DIR) [--domain NAME]
    scripts/install_validator.sh --status

`install_validator.sh` installs the host and its images, then calls this:

    .venv/bin/python -B -m carbon.challenge_validator.validator_host setup \\
        --installed-state STATE --hotkey SS58 [--challenges ...] \\
        (--exam-source FILE | --packs DIR) [--domain NAME] [--base-port N]
    .venv/bin/python -B -m carbon.challenge_validator.validator_host status \\
        --installed-state STATE

`setup` prepares one receiver per selected Challenge version (each its own
receiver state and loopback port, under STATE/validator/receivers), installs
each as a persistent `systemd --user` service, and records the host's layout
(STATE/validator/host.json, owner-only). Running it again keeps what is there
and adds what is new; the hotkey never changes under a prepared host.

The exams (E4): with `--exam-source FILE` (Carbon's distribution URL and its
receiver hotkey, both public), `setup` fetches
this hotkey's own traceable copy of each Challenge's sealed pack over the
per-hotkey route (`copy_route.PackFetcher`, signed by the validator's own
signer), verifies and imports it (`copy_delivery.sync_copies`) into the
owner-only store STATE/validator/exams, and prepares the receiver with the
canonical pack by its digest (`--pack-store`/`--pack-digest`), re-verified at
use. Every package must be signed by the producer key pinned in this release
(`exam_producer.json`); the exam-source file never supplies a key, so a
tampered one cannot redirect trust (Validator, E4 condition 1), and with no key
registered fetching refuses (`exam_producer_unregistered`). `--packs DIR`
instead selects an operator-built pack at DIR/ID-VERSION, only on an install
with an explicit DEVELOPMENT candidate profile: an operator-built pack never
serves as an official exam (`built_packs_development_only`, condition 2).
Either way a Challenge with no exam is refused
(`evaluation_pack_missing`) before anything is prepared, since a receiver that
cannot grade would spend miners' epoch slots; one with several delivered packs
for its version is refused (`evaluation_pack_ambiguous`): the per-hotkey route
delivers no pack set yet. Nothing here prints or logs the store's contents.

With `--domain`, it writes a Caddy reverse-proxy configuration
(TLS from Caddy's automatic certificates) that serves each receiver at
https://DOMAIN/ID/VERSION, and the matching endpoint entries for Carbon's
published-endpoints list, so miners' Launchpad finds them.

Every receiver `setup` prepares names one host grading lock directory
(STATE/validator/grading), so N receivers on one host take one host lock and its
lanes instead of grading at once on the same cores. `host-check` (with
--installed-state, or --receiver-state for each door on the host) reads the
prepared receivers and refuses a shared port, version or door state, a missing
or differing host lock, or concurrent worker memory above the host's; it reports
each receiver's worker CPUs, memory, scratch, output and free disk.

`status` reports every receiver (`receiver_setup.status`). Nothing here holds
a key: the hotkey is its public ss58 address. DEVELOPMENT only.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import receiver_setup
from .receiver_setup import REPO, SetupRefused

HOST_SCHEMA = "carbon.validator-host.v1"
HOST_FILE = "host.json"
CADDY_FILE = "Caddyfile"
ENDPOINTS_FILE = "published-endpoints-entries.json"
DEFAULT_BASE_PORT = receiver_setup.DEFAULT_PORT
#: The published-endpoints list a miner's Launchpad reads (an entry is added
#: there by pull request).
PUBLISHED = "scripts/dev/miner_launchpad/published_endpoints.json"
EXAM_SOURCE_SCHEMA = "carbon.validator-host.exam-source.v2"
EXAM_PRODUCER = Path(__file__).with_name("exam_producer.json")
EXAM_PRODUCER_SCHEMA = "carbon.validator.exam-producer.v3"
EXAMS_DIRECTORY = "exams"
#: The host's official-grading lock directory every receiver `setup` prepares names (`receiver_setup` --grading-lock-dir),
#: so N receivers on one host take one host lock and its lanes (multi-exam M11).
GRADING_DIRECTORY = "grading"
HOST_CHECK_SCHEMA = "carbon.validator-host.check.v1"


def _host_dir(installed_state: Path) -> Path:
    return installed_state / "validator"


def _write_private(path: Path, raw: bytes) -> None:
    from scripts.dev.miner_launchpad.environment_setup import write_private

    write_private(path, raw)


def _canonical(value) -> bytes:
    from carbon.development_session.profile import canonical

    return canonical(value)


def select(choice: str) -> list[dict]:
    """`current` (each Challenge's newest version), `all`, or ID@VERSION,..."""
    if choice == "current":
        return list(receiver_setup.current())
    if choice == "all":
        return list(receiver_setup.served())
    selected = []
    for item in choice.split(","):
        challenge_id, _, version = item.strip().partition("@")
        found = receiver_setup._challenge(challenge_id, version)
        if found not in selected:
            selected.append(found)
    if not selected:
        raise SetupRefused(
            "challenges_empty", "name at least one Challenge, or `current`."
        )
    return selected


def _slug(challenge: dict) -> str:
    return f"{challenge['id']}-{challenge['version']}"


def read_host(installed_state: Path):
    path = _host_dir(installed_state) / HOST_FILE
    if not path.exists():
        return None
    from carbon.development_session.private_records import private_json

    value = private_json(path)
    if type(value) is not dict or value.get("schema") != HOST_SCHEMA:
        raise SetupRefused(
            "validator_host_record_invalid",
            f"{path} is not a validator host record; move it aside and run "
            "--setup again.",
        )
    return value


def installed_network() -> str:
    """The network this install's receivers bind, as ``NETWORK-NETUID``."""
    from carbon.development_session.chain_onboarding import carbon_testnet_context

    context = carbon_testnet_context()
    return f"{context.network}-{context.netuid}"


def pinned_producer_key(path: Path | None = None, *, network: str | None = None) -> str:
    """The release-pinned producer public key for the installed network, or a
    typed refusal: a key pinned for another network is never trusted.

    The release pins one key per network (schema v3, lock-in rev 4: testnet and
    mainnet doors run the same tree). The installed network's own entry is the
    only one read: no entry refuses ``exam_producer_wrong_network``, an entry
    whose key is not set yet refuses ``exam_producer_unregistered``. A record
    that pins one key for two networks is refused as invalid, so a testnet key
    can never verify a mainnet exam."""
    import re

    def invalid():
        return SetupRefused(
            "exam_producer_registry_invalid",
            "this Carbon release's exam producer record is unreadable; reinstall.",
        )

    try:

        def unique(pairs):
            # a name twice (e.g. two "testnet-567" entries) must never be resolved silently by json's last-wins
            names = [name for name, _ in pairs]
            if len(names) != len(set(names)):
                raise ValueError("duplicate name")
            return dict(pairs)

        value = json.loads(
            Path(EXAM_PRODUCER if path is None else path).read_bytes(),
            object_pairs_hook=unique,
        )
        if (
            type(value) is not dict
            or set(value) != {"schema", "about", "networks"}
            or value["schema"] != EXAM_PRODUCER_SCHEMA
            or type(value["networks"]) is not dict
            or not value["networks"]
        ):
            raise ValueError("malformed")
        for name, entry in value["networks"].items():
            if (
                type(name) is not str
                or not re.fullmatch(r"[a-z]+-[0-9]+", name)
                or type(entry) is not dict
                or set(entry) != {"decision", "producer_public_key"}
                or type(entry["decision"]) is not str
                or not entry["decision"]
            ):
                raise ValueError("malformed")
            key = entry["producer_public_key"]
            if key is not None and (
                type(key) is not str
                or not re.fullmatch(r"[0-9a-f]{64}", key)
                # a set key names the decision that set it, never a placeholder
                or entry["decision"] == "HUMAN_INPUT"
            ):
                raise ValueError("malformed")
        pinned = [
            e["producer_public_key"]
            for e in value["networks"].values()
            if e["producer_public_key"] is not None
        ]
        if len(pinned) != len(set(pinned)):
            raise ValueError("one key pinned for two networks")
    except (OSError, ValueError, KeyError, TypeError):
        raise invalid() from None
    installed = installed_network() if network is None else network
    entry = value["networks"].get(installed)
    if entry is None:
        raise SetupRefused(
            "exam_producer_wrong_network",
            f"this release pins no exam producer key for this install's "
            f"{installed} (it pins {', '.join(sorted(value['networks']))}); "
            "no exam can be verified here.",
        )
    if entry["producer_public_key"] is None:
        raise SetupRefused(
            "exam_producer_unregistered",
            f"no exam producer key is registered for {installed} in this Carbon "
            "release yet, so no exam can be verified; update Carbon when one is "
            "published.",
        )
    return entry["producer_public_key"]


def read_exam_source(path: Path) -> dict:
    """Where the signed exams come from: the URL and the host's hotkey only.
    A file naming a producer key is refused: the key is the release's."""

    from carbon.development_session.intake_targets import ADDRESS, intake_url

    try:
        value = json.loads(Path(path).read_bytes())
    except (OSError, ValueError):
        value = None
    if (
        type(value) is not dict
        or value.get("schema") != EXAM_SOURCE_SCHEMA
        or not {"schema", "url", "receiver"}
        <= set(value)
        <= {"schema", "url", "receiver", "signer_socket", "ca"}
        or not intake_url(value["url"])
        or type(value["receiver"]) is not str
        or not ADDRESS.fullmatch(value["receiver"])
        or any(
            name in value and type(value[name]) is not str
            for name in ("signer_socket", "ca")
        )
    ):
        raise SetupRefused(
            "exam_source_invalid",
            f"{path} must name Carbon's exam distribution: schema "
            f"{EXAM_SOURCE_SCHEMA}, url, receiver (its hotkey), optionally "
            "signer_socket and ca; never a key.",
        )
    return value


def _signer(source: dict, hotkey: str):
    from carbon.chain.external_signer import connect_signer

    socket = source.get("signer_socket")
    return connect_signer(hotkey, socket_path=None if socket is None else Path(socket))


def _set_fetcher(source: dict, hotkey: str):
    """The first route's client: the signed pack-set commitments (digests only)."""
    from .answer_key import Fetcher

    return Fetcher(
        source["url"], _signer(source, hotkey), source["receiver"], ca=source.get("ca")
    )


def _fetcher(source: dict, hotkey: str):
    from carbon.chain.external_signer import connect_signer

    from .copy_route import PackFetcher

    socket = source.get("signer_socket")
    signer = connect_signer(
        hotkey, socket_path=None if socket is None else Path(socket)
    )
    return PackFetcher(source["url"], signer, source["receiver"], ca=source.get("ca"))


def fetch_exams(
    installed_state: Path,
    hotkey: str,
    challenges: list[dict],
    source: dict,
    *,
    fetcher=None,
    sync=None,
    producer_public_key=None,
    set_fetcher=None,
    set_sync=None,
) -> dict:
    """This hotkey's own copy of each Challenge's sealed pack, verified and
    imported; returns ``{"store", "packs", "sets"}``: ``packs`` maps
    ``(id, version)`` to the canonical manifest digest of its one delivered pack,
    ``sets`` maps it to the key of its complete signed pack set (every batch
    delivered as this hotkey's own copy). A set, when there is one, is the exam;
    several batches never fall back to choosing one.

    The set commitment (digests only) comes over the first route; the batches come
    over this hotkey's own per-hotkey route. A caller that passes its own ``fetcher``
    without a ``set_fetcher`` fetches no sets (test seam)."""
    from .answer_key import AnswerKeyRefused
    from .sealed_pack_import import SealedPackStore

    if sync is None:
        from .copy_delivery import sync_copies as sync
    # The trust root is the release's pinned key (tests pass their own).
    key = pinned_producer_key() if producer_public_key is None else producer_public_key
    store_root = _host_dir(installed_state) / EXAMS_DIRECTORY
    store_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    store = SealedPackStore(store_root)
    if producer_public_key is None:
        # verified with THIS network's pinned key: the store serves this network only (V2B 11 Nov, (b))
        try:
            store.bind_network(installed_network())
        except AnswerKeyRefused as refused:
            raise SetupRefused(
                refused.code,
                "this host's exam store holds another network's exams; a door "
                "takes exams only from a store of its own network.",
            ) from None
    real = fetcher is None
    fetcher = fetcher or _fetcher(source, hotkey)
    if set_fetcher is None and real:
        set_fetcher = _set_fetcher(source, hotkey)
    if set_sync is None:
        from .copy_delivery import sync_sets as set_sync
    found, ambiguous, sets, incomplete = {}, [], {}, []
    for challenge_id in dict.fromkeys(c["id"] for c in challenges):
        try:
            listed = sync(
                store,
                fetcher,
                key,
                challenge_id,
                hotkey=hotkey,
            )["packages"]
        except AnswerKeyRefused as refused:
            raise SetupRefused(
                refused.code,
                "the signed exams could not be fetched or verified; nothing was "
                "imported. Check the exam source and your validator permit, then "
                "run --setup again.",
            ) from None
        for challenge in (c for c in challenges if c["id"] == challenge_id):
            if set_fetcher is not None:
                try:
                    listed_sets = set_sync(
                        store, set_fetcher, key, challenge["id"], challenge["version"]
                    )["sets"]
                except AnswerKeyRefused as refused:
                    raise SetupRefused(
                        refused.code,
                        "the signed pack set could not be fetched or verified; "
                        "nothing was imported. Check the exam source and your "
                        "validator permit, then run --setup again.",
                    ) from None
                named = [
                    row["set_key"]
                    for row in listed_sets
                    if row["state"] in ("IMPORTED", "HELD")
                ]
                complete = []
                for set_key in named:
                    try:
                        store.pack_set(set_key, challenge["id"], challenge["version"])
                        complete.append(set_key)
                    except AnswerKeyRefused:
                        pass
                if len(complete) == 1:
                    sets[(challenge["id"], challenge["version"])] = complete[0]
                    continue
                if len(complete) > 1:
                    ambiguous.append(_slug(challenge))
                    continue
                if named:
                    incomplete.append(_slug(challenge))
                    continue
            held = [
                row["fingerprint"]
                for row in listed
                if row["state"] in ("IMPORTED", "HELD")
                and store.delivered(
                    row["fingerprint"], challenge["id"], challenge["version"]
                )
            ]
            if len(held) == 1:
                found[(challenge["id"], challenge["version"])] = held[0]
            elif len(held) > 1:
                ambiguous.append(_slug(challenge))
    if incomplete:
        raise SetupRefused(
            "evaluation_pack_set_incomplete",
            "a signed pack set for " + ", ".join(incomplete) + " names batches "
            "this hotkey has no copy of yet; none is chosen. Ask Carbon to issue "
            "your copies, then run --setup again.",
        )
    if ambiguous:
        raise SetupRefused(
            "evaluation_pack_ambiguous",
            "several delivered exams or sets for " + ", ".join(ambiguous) + "; "
            "none is chosen.",
        )
    return {"store": store_root, "packs": found, "sets": sets}


def _development_install(installed_state: Path) -> bool:
    return receiver_setup.development_install(installed_state, repository=REPO)


def setup(
    *,
    installed_state: Path,
    hotkey: str,
    challenges: list[dict],
    packs: Path | None = None,
    exam_source: dict | None = None,
    domain: str | None = None,
    base_port: int = DEFAULT_BASE_PORT,
    prepare=None,
    service=None,
    fetch=None,
    development=None,
) -> dict:
    """Prepare and start one receiver service per Challenge; return the layout."""
    prepare = prepare or receiver_setup.prepare
    service = service or receiver_setup.service
    fetch = fetch or fetch_exams
    if packs is not None and exam_source is not None:
        raise SetupRefused(
            "exam_choice_conflict",
            "give --exam-source (Carbon's signed exams) or --packs (built "
            "packs), not both.",
        )
    if packs is not None and not (development or _development_install)(installed_state):
        raise SetupRefused(
            "built_packs_development_only",
            "--packs is for development installs only (an explicit DEVELOPMENT "
            "candidate profile); an operator-built pack never serves as an "
            "official exam. Use --exam-source.",
        )
    root = _host_dir(installed_state)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    host = read_host(installed_state) or {
        "schema": HOST_SCHEMA,
        "hotkey": hotkey,
        "receivers": [],
    }
    if host["hotkey"] != hotkey:
        raise SetupRefused(
            "validator_hotkey_differs",
            "this host's receivers belong to another hotkey; use that hotkey, "
            "or a new CARBON_STATE_DIR for a new one.",
        )
    held = {
        (e["challenge"]["id"], e["challenge"]["version"]) for e in host["receivers"]
    }
    new = [c for c in challenges if (c["id"], c["version"]) not in held]
    fetched = (
        fetch(installed_state, hotkey, new, exam_source)
        if exam_source is not None and new
        else None
    )

    def exam(challenge):
        """The prepare arguments selecting this Challenge's exam, or None."""
        if fetched is not None:
            wanted = (challenge["id"], challenge["version"])
            set_key = fetched.get("sets", {}).get(wanted)
            if set_key is not None:
                return {"pack_store": fetched["store"], "pack_set_key": set_key}
            digest = fetched["packs"].get(wanted)
            return (
                None
                if digest is None
                else {"pack_store": fetched["store"], "pack_digest": digest}
            )
        if packs is not None and (packs / _slug(challenge)).is_dir():
            return {"pack": packs / _slug(challenge)}
        return None

    # Every new receiver needs its exam before anything is prepared (E4 (c)).
    missing = [_slug(c) for c in new if exam(c) is None]
    if missing:
        raise SetupRefused(
            "evaluation_pack_missing",
            "no evaluation pack for " + ", ".join(missing) + "; fetch the signed "
            "exams first, or choose --challenges with packs.",
        )
    grading = root / GRADING_DIRECTORY
    grading.mkdir(mode=0o700, exist_ok=True)
    grading.chmod(0o700)
    used = {entry["port"] for entry in host["receivers"]}
    by_challenge = {
        (e["challenge"]["id"], e["challenge"]["version"]): e for e in host["receivers"]
    }
    results = []
    for challenge in challenges:
        key = (challenge["id"], challenge["version"])
        entry = by_challenge.get(key)
        if entry is None:
            port = base_port
            while port in used:
                port += 1
            used.add(port)
            entry = {
                "challenge": challenge,
                "port": port,
                "receiver_state": str(root / "receivers" / _slug(challenge)),
            }
            prepare(
                installed_state=installed_state,
                receiver_state=Path(entry["receiver_state"]),
                challenge=challenge,
                hotkey=hotkey,
                port=port,
                grading_lock_dir=grading,
                **exam(challenge),
            )
            host["receivers"].append(entry)
            by_challenge[key] = entry
            # Recorded before the service starts: a failed start keeps the
            # prepared receiver, and running --setup again starts it.
            _write_private(root / HOST_FILE, _canonical(host))
        started = service(Path(entry["receiver_state"]))
        results.append({**entry, "unit": started["unit"]})
    _write_private(root / HOST_FILE, _canonical(host))
    found = {
        "status": "VALIDATOR_RECEIVERS_ENABLED",
        "hotkey": hotkey,
        "receivers": results,
        "host_record": str(root / HOST_FILE),
    }
    if domain is not None:
        found["proxy"] = write_proxy(installed_state, domain)
    return found


def _domain(value: str) -> str:
    import re

    if type(value) is not str or not re.fullmatch(
        r"(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", value
    ):
        raise SetupRefused(
            "domain_invalid",
            "give the public DNS name that points at this host, e.g. "
            "validator.example.org (lower case, no scheme or path).",
        )
    return value


def write_proxy(installed_state: Path, domain: str) -> dict:
    """A Caddy configuration serving each receiver at https://DOMAIN/ID/VERSION
    (TLS by Caddy's automatic certificates), and the endpoint entries to add to
    Carbon's published-endpoints list. The receivers stay on 127.0.0.1."""
    from carbon.development_session.intake_targets import intake_url

    domain = _domain(domain)
    host = read_host(installed_state)
    if host is None or not host["receivers"]:
        raise SetupRefused(
            "validator_host_not_set_up", "run --setup with --hotkey first."
        )
    lines = [f"{domain} {{"]
    entries = []
    for entry in host["receivers"]:
        challenge = entry["challenge"]
        prefix = f"/{challenge['id']}/{challenge['version']}"
        lines += [
            f"    handle_path {prefix}/* {{",
            f"        reverse_proxy 127.0.0.1:{entry['port']}",
            "    }",
        ]
        network = json.loads(
            (
                Path(entry["receiver_state"]) / "environment" / "miner-network.json"
            ).read_bytes()
        )["context"]
        url = f"https://{domain}{prefix}"
        if not intake_url(url):
            raise SetupRefused("domain_invalid", "the intake URL is not valid.")
        entries.append(
            {
                "network": network["network"],
                "netuid": network["netuid"],
                "challenge": challenge["id"],
                "version": challenge["version"],
                "intake_url": url,
                "receiver_hotkey": host["hotkey"],
            }
        )
    lines += ["    respond 404", "}", ""]
    root = _host_dir(installed_state)
    (root / CADDY_FILE).write_bytes("\n".join(lines).encode("utf-8"))
    _write_private(
        root / ENDPOINTS_FILE,
        _canonical({"add_to": PUBLISHED, "endpoints": entries}),
    )
    return {
        "caddyfile": str(root / CADDY_FILE),
        "endpoint_entries": str(root / ENDPOINTS_FILE),
        "intake_urls": [e["intake_url"] for e in entries],
        "next": (
            "install Caddy, point it at the Caddyfile (sudo caddy run --config "
            "PATH, or copy it to /etc/caddy/Caddyfile), open port 443, then send "
            "the endpoint entries to Carbon to list them for miners."
        ),
    }


def status(installed_state: Path, *, receiver_status=None) -> dict:
    """Every receiver's status (E7); healthy only when all are."""
    receiver_status = receiver_status or receiver_setup.status
    host = read_host(installed_state)
    if host is None:
        raise SetupRefused(
            "validator_host_not_set_up", "run install_validator.sh --setup first."
        )
    rows = []
    for entry in host["receivers"]:
        try:
            rows.append(receiver_status(Path(entry["receiver_state"])))
        except (SetupRefused, ValueError, OSError):
            rows.append(
                {
                    "status": "RECEIVER_NOT_HEALTHY",
                    "challenge": entry["challenge"],
                    "service": "unknown",
                    "intake": "UNREADABLE",
                }
            )
    healthy = bool(rows) and all(r["status"] == "RECEIVER_HEALTHY" for r in rows)
    return {
        "status": "VALIDATOR_HEALTHY" if healthy else "VALIDATOR_NOT_HEALTHY",
        "hotkey": host["hotkey"],
        "receivers": rows,
        # Weights are set by the separate weights service, owner-gated; not here.
        "weights": "NOT_SET_BY_RECEIVERS",
    }


def _worker_budget(challenge: dict) -> dict:
    """One graded or built worker of this Challenge version: its CPUs, memory, scratch and output bytes, as the
    version's construction limits publish them (`served_versions.worker_resources`)."""
    from carbon.challenge_kit.served_versions import worker_resources
    from carbon.reconstruction.worker.model import (
        CPU_COUNT,
        LARGE_MODEL_CPU_COUNT,
        worker_resources_for,
    )

    version = worker_resources(challenge["id"], challenge["version"])
    budget = worker_resources_for(version)
    return {
        "cpus": CPU_COUNT if version is None else LARGE_MODEL_CPU_COUNT,
        "memory_bytes": budget["memory_bytes"],
        "scratch_bytes": budget["scratch_bytes"],
        "output_bytes": budget["output_bytes"],
    }


def _host_memory_bytes() -> int | None:
    """The host's MemTotal (the worker containers run outside the receivers' cgroups), or None when unreadable."""
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


def _host_lanes(host_root) -> int | None:
    """How many local rounds may run at once on this host: the lanes its execution record lists (two-lane mode needs
    a values row too, `grade_lanes.door_lanes`, so this is an upper bound), else 1 (one host lock); None when the
    installed record is broken (every round on this host then refuses)."""
    from carbon.reconstruction.host_execution import HostExecutionRecord
    from carbon.reconstruction.worker.accelerator_runtime import HOST_ROOT
    from carbon.reconstruction.worker.model import WorkerFailure

    root = HOST_ROOT if host_root is None else host_root
    try:
        record = HostExecutionRecord.load(root)
    except WorkerFailure:
        return None
    if record is None or len(record.lanes) < 2:
        return 1
    return len(record.lanes)


def host_check(
    receiver_states: list,
    *,
    memory_bytes=None,
    logical_cpus=None,
    host_root=None,
    disk_free=None,
) -> dict:
    """Whether the prepared receivers can share this host (multi-exam M11), read from their own receiver.json files,
    with each one's budget. Nothing is started or changed.

    Refused (``problems``, closed codes): a Challenge version, port or door state served twice; two or more receivers
    where one holds no host lock (`direct_receiver.grading_lock_dir` None) or where they name different lock
    directories, so rounds would run at once on the same cores; the largest concurrent workers' memory (one per local
    lane) above the host's memory. The lanes pin each round to its own cores (`host_execution.resolve_cpuset`), so a
    shared lock is the CPU budget; per-version worker CPUs, memory, scratch and output and each door state's free disk
    are reported, not judged.
    """
    import os
    import shutil

    from .direct_receiver import grading_lock_dir, load_config

    def free(path):
        # a door state is created at its first start: read the filesystem it will live on
        path = Path(path)
        while not path.exists() and path.parent != path:
            path = path.parent
        return shutil.disk_usage(path).free

    memory_bytes = _host_memory_bytes() if memory_bytes is None else memory_bytes
    logical_cpus = os.cpu_count() if logical_cpus is None else logical_cpus
    disk_free = disk_free or free
    rows, problems = [], []
    for state in receiver_states:
        cfg = load_config(Path(state) / "receiver" / receiver_setup.CONFIG_NAME)
        lock = grading_lock_dir(cfg)
        rows.append(
            {
                "receiver_state": str(state),
                "challenge": cfg["challenge"],
                "port": cfg["port"],
                "root": cfg["root"],
                "grading_lock_dir": None if lock is None else str(lock),
                "worker": _worker_budget(cfg["challenge"]),
                "disk_free_bytes": disk_free(cfg["root"]),
            }
        )

    for code, field in (
        ("challenge_served_twice", "challenge"),
        ("port_shared", "port"),
        ("door_state_shared", "root"),
    ):
        seen = [json.dumps(row[field], sort_keys=True) for row in rows]
        if len(set(seen)) < len(seen):
            problems.append(code)
    locks = {row["grading_lock_dir"] for row in rows}
    if len(rows) > 1 and None in locks:
        problems.append("receiver_without_host_lock")
    elif len(locks) > 1:
        problems.append("grading_lock_dirs_differ")
    lanes = _host_lanes(host_root)
    if lanes is None:
        problems.append("host_execution_record_invalid")
        lanes = 1
    largest = sorted((row["worker"]["memory_bytes"] for row in rows), reverse=True)
    concurrent_memory = sum(largest[:lanes])
    if memory_bytes is None:
        problems.append("host_memory_unreadable")
    elif concurrent_memory > memory_bytes:
        problems.append("host_memory_short")
    return {
        "schema": HOST_CHECK_SCHEMA,
        "status": "HOST_READY" if not problems else "HOST_REFUSED",
        "problems": problems,
        "host": {
            "logical_cpus": logical_cpus,
            "local_lanes": lanes,
            "memory_bytes": memory_bytes,
            "concurrent_worker_memory_bytes": concurrent_memory,
        },
        "receivers": rows,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -B -m carbon.challenge_validator.validator_host"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    up = sub.add_parser("setup")
    up.add_argument("--installed-state", type=Path, required=True)
    up.add_argument("--hotkey", required=True)
    up.add_argument("--challenges", default="current")
    up.add_argument("--packs", type=Path)
    up.add_argument("--exam-source", type=Path)
    up.add_argument("--domain")
    up.add_argument("--base-port", type=int, default=DEFAULT_BASE_PORT)
    proxy = sub.add_parser("proxy")
    proxy.add_argument("--installed-state", type=Path, required=True)
    proxy.add_argument("--domain", required=True)
    shown = sub.add_parser("status")
    shown.add_argument("--installed-state", type=Path, required=True)
    checked = sub.add_parser("host-check")
    where = checked.add_mutually_exclusive_group(required=True)
    where.add_argument("--installed-state", type=Path)
    where.add_argument("--receiver-state", type=Path, action="append")
    args = parser.parse_args(argv)
    try:
        if args.command == "host-check":
            if args.receiver_state is not None:
                states = args.receiver_state
            else:
                host = read_host(args.installed_state)
                if host is None:
                    raise SetupRefused(
                        "validator_host_not_set_up",
                        "run install_validator.sh --setup first.",
                    )
                states = [Path(e["receiver_state"]) for e in host["receivers"]]
            try:
                result = host_check(states)
            except (ValueError, OSError, KeyError):
                raise SetupRefused(
                    "receiver_config_unreadable",
                    "prepare every named receiver state first.",
                ) from None
            print(json.dumps(result, sort_keys=True, indent=2))
            return 0 if result["status"] == "HOST_READY" else 3
        if args.command == "status":
            result = status(args.installed_state)
            print(json.dumps(result, sort_keys=True, indent=2))
            return 0 if result["status"] == "VALIDATOR_HEALTHY" else 3
        if args.command == "proxy":
            result = write_proxy(args.installed_state, args.domain)
        else:
            result = setup(
                installed_state=args.installed_state,
                hotkey=args.hotkey,
                challenges=select(args.challenges),
                packs=args.packs,
                exam_source=(
                    None
                    if args.exam_source is None
                    else read_exam_source(args.exam_source)
                ),
                domain=args.domain,
                base_port=args.base_port,
            )
    except SetupRefused as refusal:
        print(
            json.dumps({"refused": refusal.code, "next": refusal.next_step}),
            file=sys.stderr,
        )
        return 2
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
