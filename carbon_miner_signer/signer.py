"""A local signer holding one miner hotkey, reachable only by that miner's user.

Wire protocol, one request per connection, one JSON object per line:

    -> {"protocol": PROTOCOL, "op": "identity"}
    <- {"ok": true, "hotkey": "<ss58>", "crypto_type": 1}

    -> {"protocol": PROTOCOL, "op": "sign", "payload": "<btauth/1 payload>"}
    <- {"ok": true, "signature": "0x<hex>"}
    <- {"ok": false, "refusal": "<Refusal>"}

    -> {"protocol": PROTOCOL, "op": "status_read",
        "payload": "<btauth/1 payload>", "body": "<the request body>"}
    <- {"ok": true, "signature": "0x<hex>"}
    <- {"ok": false, "refusal": "<Refusal>"}

    -> {"protocol": PROTOCOL, "op": "commit", "netuid": 567,
        "digest": "sha256:<64 hex>", "unsigned": {...}, "fee": {...}}
    <- {"ok": true, "signature": "0x<hex>", "call": "0x<hex>",
        "fee_ceiling_rao": <int>, "tempo_index": <int>}
    <- {"ok": false, "refusal": "<CommitRefusal>"}

The ``sign`` payload is the exact ``btauth/1`` byte string the verifier
rebuilds (``bittensor.http_auth.build_payload``). The signer parses it only to
decide whether to sign; that op never signs anything but these bytes.

``status_read`` (LA-F18, module ``status_read``) is the one read-only kind: the same
payload, signed only when the body sent beside it hashes to the payload's
body hash and is exactly one ``battery_status`` request for one submission
id. It is signed without asking only when the body names testnet 567
(auto-confirm's genesis check); on any other chain it is refused, never
prompted. It never touches the commitment policy, ledger or auto-confirm
allow-list, and it can never sign a submission, a commitment or any other
extrinsic.

``commit`` (OWNER-COMMITMENT-POSTER-01) is the one chain extrinsic: a strategy
commitment, rebuilt and checked by ``commitment.check_request``, and signed
only after the miner types the digest's last 8 characters on this process's
own terminal. Nothing on the socket can confirm it. The one exception is
opt-in at start and testnet 567 only (``autoconfirm``,
OWNER-SIGNER-TESTNET-AUTOCONFIRM-01): ``--auto-confirm-commitments`` names an
owner-written allow-list, and a listed hotkey's commitments are signed
without the prompt.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import socket
import stat
import struct
import sys
import threading
import time
from enum import Enum
from pathlib import Path

from . import autoconfirm as ac
from . import commitment as cm
from . import fee_burn as fb
from . import gamma_spend as gs
from . import status_read as sr

PROTOCOL = "carbon.miner-signer.v1"
#: The one request target Carbon's miner session signs for.
PATH = "/carbon/v1/mcp"
#: Every request target this signer can be started for, by kind. A miner's
#: session needs only "mcp", the default. A validator's answer-key fetch
#: (VALIDATOR-19) is "answer-key": opt-in at start, and only for a named
#: receiver, so the default signer never signs it.
REQUEST_PATHS = {"mcp": PATH, "answer-key": "/carbon/v1/answer-key"}
DEFAULT_REQUESTS = ("mcp",)
MAX_REQUEST_BYTES = 4096
#: Connections served at once. Each is answered on its own thread, so one
#: slow or stalled client never holds up Carbon's other requests.
MAX_CONNECTIONS = 32
BACKLOG = 128
#: How old, and how far in the future, a request nonce may be. The verifier's
#: own window is 10 s back and 2 s ahead; this is wider only so clock
#: granularity between the two processes never refuses an honest request.
PAST_WINDOW_NS = 30 * 10**9
FUTURE_WINDOW_NS = 5 * 10**9
CONNECTION_TIMEOUT_S = 5.0
SCHEMES = {0: "ed25519", 1: "sr25519"}
_SS58 = re.compile(r"[1-9A-HJ-NP-Za-km-z]{46,48}")
_HEX64 = re.compile(r"[0-9a-f]{64}")
_NONCE = re.compile(r"[0-9]{1,20}")


class Refusal(str, Enum):
    """Why the signer declined. Closed: nothing else crosses the socket."""

    MALFORMED_REQUEST = "MALFORMED_REQUEST"
    NOT_A_CARBON_REQUEST = "NOT_A_CARBON_REQUEST"
    WRONG_SENDER = "WRONG_SENDER"
    STALE_NONCE = "STALE_NONCE"
    RECEIVER_NOT_ALLOWED = "RECEIVER_NOT_ALLOWED"
    #: A `status_read` whose body is not exactly one `battery_status` read
    #: covered by its payload (LA-F18).
    NOT_A_STATUS_READ = "NOT_A_STATUS_READ"
    #: A status read for another chain than testnet 567: never auto-signed.
    STATUS_READ_NOT_TESTNET = "STATUS_READ_NOT_TESTNET"


def default_socket(hotkey: str) -> Path:
    """Where the signer for ``hotkey`` listens unless told otherwise.

    Carbon derives the same path from the same public hotkey, so neither side
    needs configuring. Kept short: a Unix socket path is limited to ~104 bytes.
    """
    if not _SS58.fullmatch(hotkey):
        raise ValueError("a hotkey ss58 address is required")
    return Path.home() / ".carbon" / "signer" / (hotkey + ".sock")


def refusal_for(
    payload: bytes,
    *,
    hotkey: str,
    scheme: str,
    receivers: frozenset[str] | None,
    now_ns: int,
    paths: frozenset[str] = frozenset({PATH}),
) -> Refusal | None:
    """None when ``payload`` is a Carbon request this signer may sign:
    ``paths`` are the request targets it was started for."""
    try:
        lines = payload.decode("ascii").split("\n")
    except UnicodeDecodeError:
        return Refusal.NOT_A_CARBON_REQUEST
    if len(lines) != 8:
        return Refusal.NOT_A_CARBON_REQUEST
    protocol, signed_scheme, method, path, body_hash, nonce, sender, receiver = lines
    if (
        protocol != "btauth/1"
        or signed_scheme != scheme
        or method != "POST"
        or path not in paths
        or not _HEX64.fullmatch(body_hash)
        or not _NONCE.fullmatch(nonce)
    ):
        return Refusal.NOT_A_CARBON_REQUEST
    if sender != hotkey:
        return Refusal.WRONG_SENDER
    age = now_ns - int(nonce)
    if age > PAST_WINDOW_NS or -age > FUTURE_WINDOW_NS:
        return Refusal.STALE_NONCE
    # An unbound request ("-") could be replayed to any receiver.
    if not _SS58.fullmatch(receiver) or (
        receivers is not None and receiver not in receivers
    ):
        return Refusal.RECEIVER_NOT_ALLOWED
    return None


def _peer_is_this_user(connection: socket.socket) -> bool:
    """Linux reports the connecting process's uid; elsewhere the 0700
    directory is the boundary."""
    option = getattr(socket, "SO_PEERCRED", None)
    if option is None:
        return True
    _pid, uid, _gid = struct.unpack(
        "3i", connection.getsockopt(socket.SOL_SOCKET, option, struct.calcsize("3i"))
    )
    return uid == os.getuid()


class SignerServer:
    """Holds one keypair and signs Carbon request payloads for its owner."""

    def __init__(
        self,
        keypair,
        socket_path: Path,
        *,
        receivers=None,
        requests=DEFAULT_REQUESTS,
        log=None,
        clock=time.time_ns,
        commit_policy=None,
        confirm=None,
        wall_clock=None,
        auto_confirm=None,
        fee_burn_policy=None,
        gamma_spend_policy=None,
    ):
        if keypair.crypto_type not in SCHEMES:
            raise ValueError("unsupported key type")
        self._keypair = keypair
        self.hotkey = keypair.ss58_address
        self.scheme = SCHEMES[keypair.crypto_type]
        self.socket_path = Path(socket_path)
        self.receivers = None if receivers is None else frozenset(receivers)
        requests = tuple(requests)
        if not requests or any(kind not in REQUEST_PATHS for kind in requests):
            raise ValueError("--request takes " + " or ".join(sorted(REQUEST_PATHS)))
        if "answer-key" in requests and not self.receivers:
            raise ValueError(
                "answer-key requests are signed only for a named --receiver"
            )
        self.paths = frozenset(REQUEST_PATHS[kind] for kind in requests)
        self._log = log if log is not None else sys.stderr
        self._clock = clock
        self._listener = None
        self._slots = threading.BoundedSemaphore(MAX_CONNECTIONS)
        self._signing = threading.Lock()
        #: None refuses every commit (COMMITMENT_NOT_PINNED).
        self.commit_policy = commit_policy
        #: Asks the miner on this process's terminal; tests inject one.
        self._confirm = cm.tty_confirm if confirm is None else confirm
        self._now = wall_clock or (lambda: datetime.datetime.now(datetime.UTC))
        #: One commit at a time: a second one while the miner is being asked
        #: is refused, never queued.
        self._committing = threading.Lock()
        #: OWNER-SIGNER-TESTNET-AUTOCONFIRM-01: None (the default) asks on the
        #: terminal; an ``AutoConfirm`` signs allow-listed testnet 567
        #: commitments unasked, and never asks.
        if auto_confirm is not None:
            problem = auto_confirm.startup_problem(commit_policy, self.hotkey)
            if problem is not None:
                raise ValueError(problem)
        self.auto_confirm = auto_confirm
        self.ledger = cm.CommitLedger(
            self.socket_path.parent / (self.hotkey + ".commitments.jsonl")
        )
        #: None refuses every fee_burn (`FEE_BURN_DISABLED`).
        self.fee_burn_policy = fee_burn_policy
        self._fee_burning = threading.Lock()
        self.fee_burn_ledger = fb.FeeBurnLedger(
            self.socket_path.parent / (self.hotkey + ".fee_burns.jsonl")
        )
        #: None refuses every gamma_spend (`GAMMA_SPEND_DISABLED`).
        self.gamma_spend_policy = gamma_spend_policy
        self._gamma_spending = threading.Lock()
        self.gamma_spend_ledger = gs.GammaSpendLedger(
            self.socket_path.parent / (self.hotkey + ".gamma_spends.jsonl")
        )

    def __repr__(self):
        # Never the keypair.
        return f"SignerServer(hotkey={self.hotkey!r}, socket={str(self.socket_path)!r})"

    def bind(self):
        directory = self.socket_path.parent
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
            raise ValueError(f"{directory} must be a directory you own")
        os.chmod(directory, 0o700)
        if self.socket_path.exists() or self.socket_path.is_symlink():
            if not stat.S_ISSOCK(self.socket_path.lstat().st_mode):
                raise ValueError(f"{self.socket_path} exists and is not a socket")
            probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                probe.connect(str(self.socket_path))
            except OSError:
                self.socket_path.unlink()  # a previous signer's, no longer live
            else:
                raise ValueError(
                    "a signer is already running on " + str(self.socket_path)
                )
            finally:
                probe.close()
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        previous = os.umask(0o177)
        try:
            listener.bind(str(self.socket_path))
        finally:
            os.umask(previous)
        listener.listen(BACKLOG)
        self._listener = listener
        return self

    def serve_forever(self):
        while self._listener is not None:
            try:
                connection, _ = self._listener.accept()
            except OSError:
                if self._listener is None:
                    return
                raise
            # At the connection bound, wait for a slot rather than refuse: the
            # client's own deadline decides when waiting has gone on too long.
            self._slots.acquire()
            threading.Thread(
                target=self._serve_and_release, args=(connection,), daemon=True
            ).start()

    def _serve_and_release(self, connection):
        try:
            with connection:
                self.serve_one(connection)
        finally:
            self._slots.release()

    def serve_one(self, connection):
        connection.settimeout(CONNECTION_TIMEOUT_S)
        try:
            if not _peer_is_this_user(connection):
                self._note("refused a connection from another user")
                return
            request = self._read(connection)
            response = self.answer(request)
            connection.sendall(json.dumps(response).encode() + b"\n")
        except (OSError, ValueError):
            return

    def answer(self, request) -> dict:
        if type(request) is not dict or request.get("protocol") != PROTOCOL:
            return self._refuse(Refusal.MALFORMED_REQUEST)
        if request.get("op") == "identity" and set(request) == {"protocol", "op"}:
            return {
                "ok": True,
                "hotkey": self.hotkey,
                "crypto_type": self._keypair.crypto_type,
            }
        if request.get("op") == "commit":
            return self.commit(request)
        if request.get("op") == fb.OP:
            return self.fee_burn(request)
        if request.get("op") == gs.OP:
            return self.gamma_spend(request)
        if request.get("op") == sr.OP:
            return self.status_read(request)
        if (
            request.get("op") != "sign"
            or set(request) != {"protocol", "op", "payload"}
            or type(request["payload"]) is not str
        ):
            return self._refuse(Refusal.MALFORMED_REQUEST)
        payload = request["payload"].encode("utf-8")
        refusal = refusal_for(
            payload,
            hotkey=self.hotkey,
            scheme=self.scheme,
            receivers=self.receivers,
            now_ns=self._clock(),
            paths=self.paths,
        )
        if refusal is not None:
            return self._refuse(refusal)
        with self._signing:
            signature = bytes(self._keypair.sign(payload))
        lines = payload.decode("ascii").split("\n")
        self._note(
            f"signed a Carbon request ({lines[3]}) for receiver {lines[7]}, "
            f"body sha256 {lines[4][:16]}"
        )
        return {"ok": True, "signature": "0x" + signature.hex()}

    def status_read(self, request) -> dict:
        """One `battery_status` read, signed unasked on testnet 567 only
        (LA-F18, `status_read`); refused, never prompted, elsewhere.

        Never the commit path: the commitment policy, ledger, terminal and
        auto-confirm allow-list are not read, and only the MCP request target
        is signed for, never the answer-key fetch."""
        if (
            set(request) != {"protocol", "op", "payload", "body"}
            or type(request["payload"]) is not str
            or type(request["body"]) is not str
        ):
            return self._refuse(Refusal.MALFORMED_REQUEST)
        try:
            payload = request["payload"].encode("ascii")
            body = request["body"].encode("ascii")
        except UnicodeEncodeError:
            return self._refuse(Refusal.NOT_A_CARBON_REQUEST)
        refusal = refusal_for(
            payload,
            hotkey=self.hotkey,
            scheme=self.scheme,
            receivers=self.receivers,
            now_ns=self._clock(),
            paths=self.paths & {PATH},
        )
        if refusal is not None:
            return self._refuse(refusal)
        submission_id = sr.status_read_id(payload, body)
        if submission_id is None:
            return self._refuse(Refusal.NOT_A_STATUS_READ)
        if not sr.on_testnet(body):
            return self._refuse(Refusal.STATUS_READ_NOT_TESTNET)
        with self._signing:
            signature = bytes(self._keypair.sign(payload))
        receiver = payload.decode("ascii").split("\n")[7]
        self._note(f"signed a read-only status read of {submission_id} for {receiver}")
        return {"ok": True, "signature": "0x" + signature.hex()}

    def commit(self, request) -> dict:
        """One strategy commitment: check, ask the miner, record, sign."""
        if not self._committing.acquire(blocking=False):
            return self._refuse(cm.CommitRefusal.COMMIT_IN_FLIGHT)
        try:
            checked = cm.check_request(self.commit_policy, request)
            policy = self.commit_policy
            tempo = self.ledger.check(policy, checked["era_current"])
            now = self._now()
            marks, shown = {}, None
            if self.auto_confirm is None:
                text = cm.prompt_text(
                    policy, self.hotkey, checked, self.ledger.today(now)
                )
                if not self._confirm(text, checked["digest"][-8:]):
                    raise cm.Refused(cm.CommitRefusal.NOT_CONFIRMED)
            else:
                # Never the prompt: an unattended signer has no terminal.
                self.auto_confirm.check(
                    policy, self.hotkey, request["unsigned"]["genesis_hash"]
                )
                shown = ac.shown_text(
                    policy, self.hotkey, checked, self.ledger.today(now)
                )
                marks = {"confirmation": ac.MARK, "network": policy.network}
            self.ledger.append(
                {
                    "digest": checked["digest"],
                    "netuid": policy.netuid,
                    "genesis_hash": policy.genesis_hash,
                    "nonce": checked["nonce"],
                    "era_current": checked["era_current"],
                    "era_period": checked["era_period"],
                    "tempo_index": tempo,
                    "fee_rao": checked["fee_rao"],
                    "signed_at": now.astimezone(datetime.UTC).isoformat(),
                    **marks,
                }
            )
            if shown is not None:
                self._note(shown)
            with self._signing:
                signature = bytes(self._keypair.sign(checked["payload"]))
        except cm.Refused as refused:
            return self._refuse(refused.refusal)
        finally:
            self._committing.release()
        self._note(
            f"signed commitment {checked['digest']} for netuid {policy.netuid}, "
            f"nonce {checked['nonce']}, tempo {tempo}"
        )
        return {
            "ok": True,
            "signature": "0x" + signature.hex(),
            "call": "0x" + checked["call"].hex(),
            "fee_ceiling_rao": policy.fee_ceiling_rao,
            "tempo_index": tempo,
        }

    def fee_burn(self, request) -> dict:
        """One atomic TAO->Alpha submission burn: reconstruct, check budget/TTY, record, sign."""
        if not self._fee_burning.acquire(blocking=False):
            return self._refuse(fb.FeeBurnRefusal.FEE_BURN_IN_FLIGHT)
        try:
            checked = fb.check_request(
                self.fee_burn_policy,
                self.hotkey,
                request,
                allowed_receivers=self.receivers,
            )
            policy = self.fee_burn_policy
            assert policy is not None
            now = self._now()
            count_24h, spent_24h = self.fee_burn_ledger.check_context_and_budget(
                policy,
                era_current=int(checked["era_current"]),
                amount_rao=int(checked["amount_rao"]),
                now=now,
            )
            marks = {}
            if policy.daily_budget_rao is None:
                text = fb.prompt_text(
                    policy, self.hotkey, checked, count_24h, spent_24h
                )
                if not self._confirm(text, str(checked["confirm_code"])):
                    raise fb.FeeBurnRefused(fb.FeeBurnRefusal.NOT_CONFIRMED)
            else:
                marks = {
                    "confirmation": fb.AUTO_BUDGET_MARK,
                    "daily_budget_rao": policy.daily_budget_rao,
                }
            self.fee_burn_ledger.append(
                {
                    "challenge_id": checked["challenge_id"],
                    "receiver": checked["receiver"],
                    "amount_rao": checked["amount_rao"],
                    "limit_price_rao": checked["limit_price_rao"],
                    "remark": checked["remark"],
                    "remark_hash": checked["remark_hash"],
                    "netuid": policy.netuid,
                    "genesis_hash": policy.genesis_hash,
                    "nonce": checked["nonce"],
                    "era_current": checked["era_current"],
                    "era_period": checked["era_period"],
                    "tx_fee_rao": checked["tx_fee_rao"],
                    "signed_at": now.astimezone(datetime.UTC).isoformat(),
                    **marks,
                }
            )
            with self._signing:
                signature = bytes(self._keypair.sign(checked["payload"]))
        except fb.FeeBurnRefused as refused:
            return self._refuse(refused.refusal)
        finally:
            self._fee_burning.release()
        self._note(
            f"signed fee_burn {int(checked['amount_rao']) / 1e9:.9f} TAO on netuid "
            f"{policy.netuid} ({checked['challenge_id']} -> {checked['receiver']}), nonce {checked['nonce']}"
        )
        return {
            "ok": True,
            "signature": "0x" + signature.hex(),
            "call": "0x" + bytes(checked["call"]).hex(),
            "tx_fee_ceiling_rao": policy.tx_fee_ceiling_rao,
            "remark_hash": checked["remark_hash"],
        }

    def gamma_spend(self, request) -> dict:
        """One standalone Gamma spend: reconstruct, check budget/block/TTY, record, sign."""
        if not self._gamma_spending.acquire(blocking=False):
            return self._refuse(gs.GammaSpendRefusal.GAMMA_SPEND_IN_FLIGHT)
        try:
            checked = gs.check_request(self.gamma_spend_policy, self.hotkey, request)
            policy = self.gamma_spend_policy
            assert policy is not None
            now = self._now()
            count_24h, spent_24h = self.gamma_spend_ledger.check_context_and_budget(
                policy,
                era_current=int(checked["era_current"]),
                amount_units=int(checked["amount_units"]),
                now=now,
            )
            marks = {}
            if policy.daily_budget_units is None:
                text = gs.prompt_text(
                    policy, self.hotkey, checked, count_24h, spent_24h
                )
                if not self._confirm(text, str(checked["confirm_code"])):
                    raise gs.GammaSpendRefused(gs.GammaSpendRefusal.NOT_CONFIRMED)
            else:
                marks = {
                    "confirmation": gs.AUTO_BUDGET_MARK,
                    "daily_budget_units": policy.daily_budget_units,
                }
            self.gamma_spend_ledger.append(
                {
                    "service": checked["service"],
                    "amount_units": checked["amount_units"],
                    "netuid": policy.netuid,
                    "genesis_hash": policy.genesis_hash,
                    "nonce": checked["nonce"],
                    "era_current": checked["era_current"],
                    "era_period": checked["era_period"],
                    "tx_fee_rao": checked["tx_fee_rao"],
                    "signed_at": now.astimezone(datetime.UTC).isoformat(),
                    **marks,
                }
            )
            with self._signing:
                signature = bytes(self._keypair.sign(checked["payload"]))
        except gs.GammaSpendRefused as refused:
            return self._refuse(refused.refusal)
        finally:
            self._gamma_spending.release()
        self._note(
            f"signed gamma_spend {int(checked['amount_units']) / gs.UNITS_PER_GAMMA:.9f} gamma on "
            f"netuid {policy.netuid} (-> {checked['service']}), nonce {checked['nonce']}"
        )
        return {
            "ok": True,
            "signature": "0x" + signature.hex(),
            "call": "0x" + bytes(checked["call"]).hex(),
            "tx_fee_ceiling_rao": policy.tx_fee_ceiling_rao,
        }

    def close(self):
        listener, self._listener = self._listener, None
        if listener is not None:
            listener.close()
            try:
                self.socket_path.unlink()
            except FileNotFoundError:
                pass

    def _read(self, connection):
        data = b""
        while b"\n" not in data:
            chunk = connection.recv(1024)
            if not chunk:
                break
            data += chunk
            if len(data) > MAX_REQUEST_BYTES:
                raise ValueError("request too large")
        try:
            return json.loads(data.split(b"\n", 1)[0])
        except ValueError:
            return None

    def _refuse(self, refusal) -> dict:
        self._note("refused a request: " + refusal.value)
        return {"ok": False, "refusal": refusal.value}

    def _note(self, text):
        stamp = datetime.datetime.now(datetime.UTC).strftime("%H:%M:%SZ")
        print(f"{stamp} {text}", file=self._log, flush=True)


def key_path(*, wallet=None, hotkey=None, wallet_path=None, key_file=None) -> Path:
    """The hotkey file the signer opens: ``key_file``, or the wallet's."""
    if key_file is not None:
        return Path(key_file).expanduser()
    from bittensor.wallet import DEFAULT_WALLET_PATH

    root = Path(wallet_path or DEFAULT_WALLET_PATH).expanduser()
    return root / wallet / "hotkeys" / hotkey


def load_hotkey(*, wallet=None, hotkey=None, wallet_path=None, key_file=None):
    """Unlock the miner's hotkey with the Bittensor SDK.

    If the file is encrypted the SDK asks for the password on this terminal
    (or reads the SDK's own ``BT_PW_*`` environment variable if the miner set
    one). Errors are reduced to a fixed message so no key material or password
    can surface in a traceback.
    """
    try:
        from bittensor.keyfiles import Keyfile

        path = key_path(
            wallet=wallet, hotkey=hotkey, wallet_path=wallet_path, key_file=key_file
        )
        keypair = Keyfile(path).get_keypair()
    except KeyboardInterrupt:
        raise
    except Exception:  # noqa: BLE001 - never show the SDK's error text
        keypair = None
    if keypair is None:
        raise SystemExit(
            "could not unlock the hotkey (wrong password, or no such key file)"
        )
    return keypair


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="carbon-miner-signer",
        description=(
            "Hold your hotkey and sign Carbon's requests with it, so Carbon never "
            "has your key or its password. Leave it running while you mine."
        ),
    )
    parser.add_argument("--wallet", help="Bittensor wallet name")
    parser.add_argument("--hotkey", help="hotkey name within the wallet")
    parser.add_argument(
        "--wallet-path", help="wallets directory (the SDK default if omitted)"
    )
    parser.add_argument(
        "--key-file", type=Path, help="a hotkey file, instead of --wallet/--hotkey"
    )
    parser.add_argument(
        "--expect", help="refuse to start unless the hotkey has this ss58 address"
    )
    parser.add_argument(
        "--receiver",
        action="append",
        help="only sign requests addressed to this validator hotkey (repeatable)",
    )
    parser.add_argument(
        "--request",
        action="append",
        choices=sorted(REQUEST_PATHS),
        help=(
            "which Carbon requests to sign (repeatable): mcp, a miner's session "
            "(the default); answer-key, a validator's answer-key fetch, which "
            "needs --receiver"
        ),
    )
    parser.add_argument(
        "--socket", type=Path, help="socket path (derived from the hotkey if omitted)"
    )
    parser.add_argument(
        "--auto-confirm-commitments",
        type=Path,
        metavar="ALLOWLIST_FILE",
        help=(
            "testnet 567 only: sign strategy commitments without asking, for a "
            "hotkey in this owner-written allow-list (read once, at start)"
        ),
    )
    parser.add_argument(
        "--enable-fee-burns",
        choices=("testnet", "finney"),
        help=(
            "allow signing atomic TAO->Alpha submission burns on the named network "
            "(prompts on terminal unless --max-daily-fee-tao is set)"
        ),
    )
    parser.add_argument(
        "--max-daily-fee-tao",
        type=float,
        metavar="TAO",
        help=(
            "rolling 24h TAO budget cap for unattended agent submission burns "
            "(requires --enable-fee-burns)"
        ),
    )
    parser.add_argument(
        "--max-single-fee-tao",
        type=float,
        metavar="TAO",
        help=(
            "largest single submission burn this signer signs, in TAO (default 0.025; "
            "it cannot be set above 0.025)"
        ),
    )
    parser.add_argument(
        "--enable-gamma-spends",
        choices=("finney",),
        help=(
            "allow signing the standalone hotkey-signed SN116 Gamma spend (2.25 gamma, "
            "no TAO, no gas) on the named network (prompts on terminal unless "
            "--max-daily-gamma is set)"
        ),
    )
    parser.add_argument(
        "--max-daily-gamma",
        type=float,
        metavar="GAMMA",
        help=(
            "rolling 24h Gamma budget for unattended agent submission spends "
            "(requires --enable-gamma-spends)"
        ),
    )
    args = parser.parse_args(argv)
    if (args.key_file is None) == (args.wallet is None or args.hotkey is None):
        parser.error("give either --wallet and --hotkey, or --key-file")
    requests = tuple(args.request or DEFAULT_REQUESTS)
    if "answer-key" in requests and not args.receiver:
        parser.error("--request answer-key needs --receiver")
    # `N3` / `M4`: Validate fee-burn CLI flags and build `fee_policy` BEFORE
    # touching or unlocking any key file so invalid fee caps exit immediately.
    import math

    if args.max_daily_fee_tao is not None:
        if args.enable_fee_burns is None:
            parser.error("--max-daily-fee-tao requires --enable-fee-burns")
        if not math.isfinite(args.max_daily_fee_tao) or args.max_daily_fee_tao <= 0:
            parser.error("--max-daily-fee-tao must be a positive finite TAO amount")
    if args.max_single_fee_tao is not None:
        if args.enable_fee_burns is None:
            parser.error("--max-single-fee-tao requires --enable-fee-burns")
        if (
            not math.isfinite(args.max_single_fee_tao)
            or args.max_single_fee_tao <= 0
            or round(args.max_single_fee_tao * 1_000_000_000) > fb.MAX_SINGLE_BURN_RAO
        ):
            parser.error(
                "--max-single-fee-tao must be a finite TAO amount in (0, 0.025]"
            )
    if args.max_daily_gamma is not None:
        if args.enable_gamma_spends is None:
            parser.error("--max-daily-gamma requires --enable-gamma-spends")
        if not math.isfinite(args.max_daily_gamma) or args.max_daily_gamma <= 0:
            parser.error("--max-daily-gamma must be a positive finite gamma amount")
    gamma_policy = None
    if args.enable_gamma_spends is not None:
        daily_units = (
            None
            if args.max_daily_gamma is None
            else round(args.max_daily_gamma * gs.UNITS_PER_GAMMA)
        )
        try:
            gamma_policy = gs.load_gamma_spend_policy(
                args.enable_gamma_spends, daily_budget_units=daily_units
            )
        except ValueError as problem:
            parser.error(str(problem))
    fee_policy = None
    if args.enable_fee_burns is not None:
        daily_rao = (
            None
            if args.max_daily_fee_tao is None
            else round(args.max_daily_fee_tao * 1_000_000_000)
        )
        single_rao = (
            fb.DEFAULT_CLI_SINGLE_BURN_RAO
            if args.max_single_fee_tao is None
            else round(args.max_single_fee_tao * 1_000_000_000)
        )
        try:
            fee_policy = fb.load_fee_burn_policy(
                args.enable_fee_burns,
                daily_budget_rao=daily_rao,
                max_single_burn_rao=single_rao,
            )
        except ValueError as problem:
            parser.error(str(problem))
    # D8: refuse a key file others can read, before it is opened.
    problem = cm.key_file_problem(
        key_path(
            wallet=args.wallet,
            hotkey=args.hotkey,
            wallet_path=args.wallet_path,
            key_file=args.key_file,
        )
    )
    if problem is not None:
        raise SystemExit(problem)
    # The network, netuid and every commit bound are fixed here, at start.
    policy, unpinned = cm.load_policy()
    auto = None
    if args.auto_confirm_commitments is not None:
        # OWNER-SIGNER-TESTNET-AUTOCONFIRM-01: refused at start unless the
        # allow-list is sound and the record is testnet 567's.
        try:
            auto = ac.load_allowlist(args.auto_confirm_commitments)
        except ac.AllowListProblem as problem:
            raise SystemExit(str(problem)) from None
        # Before the key is unlocked: the network, and --expect if given
        # (without it, a listed hotkey stands in and only the network is
        # checked here; the loaded key is checked below).
        probe = args.expect if args.expect is not None else min(auto.hotkeys)
        problem = auto.startup_problem(policy, probe)
        if problem is not None:
            raise SystemExit(problem)
    keypair = load_hotkey(
        wallet=args.wallet,
        hotkey=args.hotkey,
        wallet_path=args.wallet_path,
        key_file=args.key_file,
    )
    if args.expect is not None and keypair.ss58_address != args.expect:
        raise SystemExit("this key file holds a different hotkey than --expect")
    if auto is not None:
        problem = auto.startup_problem(policy, keypair.ss58_address)
        if problem is not None:
            raise SystemExit(problem)
    server = SignerServer(
        keypair,
        args.socket or default_socket(keypair.ss58_address),
        receivers=args.receiver,
        requests=requests,
        commit_policy=policy,
        auto_confirm=auto,
        fee_burn_policy=fee_policy,
        gamma_spend_policy=gamma_policy,
    )
    del keypair
    server.bind()
    print(
        f"Carbon miner signer for hotkey {server.hotkey}\n"
        f"listening on {server.socket_path}\n"
        f"signing: {', '.join(sorted(server.paths))}\n"
        "Carbon's requests are signed here and each one is shown below. "
        "Ctrl-C stops signing.",
        flush=True,
    )
    if policy is None:
        print(
            "On-chain commitments are off until these are recorded: "
            + ", ".join(unpinned),
            flush=True,
        )
    elif auto is None:
        print(
            f"On-chain commitments: {policy.network} netuid {policy.netuid}; each "
            "one asks you here first.",
            flush=True,
        )
    else:
        print(
            f"On-chain commitments: {policy.network} netuid {policy.netuid}; "
            f"{ac.MARK}: each one is signed without asking and shown here. "
            f"Allow-list {auto.path}, read once: restart to change it.",
            flush=True,
        )
    if fee_policy is None:
        print(
            "Submission fee burns: off (pass --enable-fee-burns testnet|finney to enable).",
            flush=True,
        )
    elif fee_policy.daily_budget_rao is None:
        print(
            f"Submission fee burns: {fee_policy.network} netuid {fee_policy.netuid} "
            f"(max {fee_policy.max_single_burn_rao / 1e9:.9f} TAO/submit); "
            "each paid submission asks you to confirm on this terminal.",
            flush=True,
        )
    else:
        print(
            f"Submission fee burns: {fee_policy.network} netuid {fee_policy.netuid} "
            f"(max {fee_policy.max_single_burn_rao / 1e9:.9f} TAO/submit); "
            f"rolling 24h auto-confirm budget {fee_policy.daily_budget_rao / 1e9:.9f} TAO.",
            flush=True,
        )
    if gamma_policy is None:
        print(
            "Gamma spends: off (pass --enable-gamma-spends finney to enable).",
            flush=True,
        )
    elif gamma_policy.daily_budget_units is None:
        print(
            f"Gamma spends: {gamma_policy.network} netuid {gamma_policy.netuid} "
            f"({gamma_policy.amount_units / gs.UNITS_PER_GAMMA:.9f} gamma/submit, no TAO, no gas); "
            "each paid submission asks you to confirm on this terminal.",
            flush=True,
        )
    else:
        print(
            f"Gamma spends: {gamma_policy.network} netuid {gamma_policy.netuid} "
            f"({gamma_policy.amount_units / gs.UNITS_PER_GAMMA:.9f} gamma/submit); "
            f"rolling 24h auto-confirm budget {gamma_policy.daily_budget_units / gs.UNITS_PER_GAMMA:.9f} gamma.",
            flush=True,
        )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.close()
    return 0
