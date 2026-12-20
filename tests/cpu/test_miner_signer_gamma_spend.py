"""Standalone hotkey-signed Gamma spend (`gamma_spend` op): offline SCALE, pins, budget, ledger, socket.

Dual-Rail Gamma fees (owner line DUAL-RAIL-GAMMA-FEES-12-DOORS-SIGNER). The call indices and the zero
fee are door-code's live Finney read (spec 600); the expected bytes below were computed independently
with ``struct.pack`` by door-code.
"""

from __future__ import annotations

import datetime
import json
import stat
import tempfile
import threading
from hashlib import blake2b
from pathlib import Path

import pytest
from bittensor.keyfiles import Keypair

from carbon.chain.external_signer import (
    GAMMA_SPEND_REFUSALS,
    SignerFailure,
    connect_signer,
    request_gamma_spend,
)
from carbon_miner_signer import commitment as cm
from carbon_miner_signer import fee_burn as fb
from carbon_miner_signer import gamma_spend as gs
from carbon_miner_signer import signer as signer_cli
from carbon_miner_signer.signer import SignerServer

SERVICE = "5DDLUnX2yicKLC1T5PN7bkwgU51buJt93XQFV1giqhDsGUTk"
OTHER_SERVICE = "5GrwvaEF5zXb26Fz9rcQpDWS57CtERHpNehXCPcNoHGKutQY"
FINNEY_GENESIS = "0x2f0555cc76fc2840a25a6ea3b9637146806f1f44b090c175ffde2a7e5ab36c03"
EXPECTED_CALL_HEX = (
    "07a8"
    "32d17acda5f8986ace23ca8bdd4ba281dfde067451e2b5beebb6efc39fbf4761"
    "7400"
    "80461c8600000000"
)


def _build(
    policy: gs.GammaSpendPolicy,
    *,
    era_current: int = 9_761_534,
    era_period: int = 128,
    nonce: int = 7,
    spec_version: int = 600,
    transaction_version: int = 3,
    amount_units: int = 2_250_000_000,
    service: str = SERVICE,
):
    call = (
        bytes([7, 168])
        + fb.decode_ss58_account_id(service)
        + (116).to_bytes(2, "little")
        + amount_units.to_bytes(8, "little")
    )
    stub = {
        "era": {"period": era_period, "current": era_current},
        "nonce": nonce,
        "spec_version": spec_version,
        "transaction_version": transaction_version,
        "era_block_hash": "0x" + "cd" * 32,
    }
    extra, additional = cm._extension_parts(policy, stub)
    preimage = call + extra + additional
    code = blake2b(preimage, digest_size=32).hexdigest()[-8:]
    payload = (
        blake2b(preimage, digest_size=32).digest() if len(preimage) > 256 else preimage
    )
    unsigned = {
        "call_data": "0x" + call.hex(),
        "era": {"period": era_period, "current": era_current},
        "nonce": nonce,
        "tip": 0,
        "genesis_hash": policy.genesis_hash,
        "era_block_hash": "0x" + "cd" * 32,
        "spec_version": spec_version,
        "transaction_version": transaction_version,
        "metadata_hash": None,
        "included_in_extrinsic": "0x" + extra.hex(),
        "included_in_signed_data": "0x" + additional.hex(),
    }
    return unsigned, payload, code


def _request(policy, **kw):
    unsigned, payload, code = _build(policy, **kw)
    request = {
        "netuid": 116,
        "service": kw.get("service", SERVICE),
        "amount_units": kw.get("amount_units", 2_250_000_000),
        "unsigned": unsigned,
        "fee": {"partial_fee_rao": 0, "deposit_rao": 0},
    }
    return request, payload, code


@pytest.fixture
def policy():
    return gs.load_gamma_spend_policy("finney")


class _Served:
    def __init__(self, keypair, **options):
        self.dir = Path(tempfile.mkdtemp(prefix="csg-"))
        self.keypair = keypair
        self.server = SignerServer(
            keypair, self.dir / "s.sock", log=_Sink(), **options
        ).bind()
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.signer = connect_signer(
            keypair.ss58_address, socket_path=self.server.socket_path
        )

    def close(self):
        self.server.close()
        self.thread.join(timeout=3)


class _Sink:
    def __init__(self):
        self.lines = []

    def write(self, text):
        self.lines.append(text)

    def flush(self):
        pass


@pytest.fixture
def served():
    made = []

    def make(**options):
        keypair = Keypair.create_from_uri("//Dave")
        item = _Served(keypair, **options)
        made.append(item)
        return item

    yield make
    for item in made:
        item.close()


# --------------------------------------------------------------------------------------
# Pins and offline SCALE
# --------------------------------------------------------------------------------------


def test_pins_and_golden_call_bytes(policy):
    assert policy.network == "finney"
    assert policy.netuid == 116
    assert policy.genesis_hash == FINNEY_GENESIS
    assert policy.transaction_version == 3
    assert policy.min_spec_version == 600
    assert policy.amount_units == gs.FEE_GAMMA_UNITS == 2_250_000_000
    assert policy.tx_fee_ceiling_rao == 0
    assert policy.service == gs.SERVICE_HOTKEY == SERVICE
    call = gs.gamma_spend_call(policy, service=SERVICE, amount_units=2_250_000_000)
    assert call.hex() == EXPECTED_CALL_HEX
    assert "CheckPqBinding" in policy.extensions
    assert "CheckPqBinding" in policy.zero_sized_extensions
    assert len(policy.extensions) == 14


def test_the_poster_and_signer_pins_agree():
    from carbon.chain import gamma_poster as gp

    policy = gs.load_gamma_spend_policy("finney")
    assert gp.SERVICE_HOTKEY == policy.service
    assert gp.FEE_GAMMA_UNITS == policy.amount_units
    assert gp.GAMMA_NETUID == policy.netuid
    assert (gp.SPEND_PALLET_INDEX, gp.SPEND_CALL_INDEX) == (
        policy.spend_pallet_index,
        policy.spend_call_index,
    )
    assert gp.spend_call_bytes(
        service=SERVICE, netuid=116, amount_units=2_250_000_000
    ) == gs.gamma_spend_call(policy, service=SERVICE, amount_units=2_250_000_000)


def test_every_signer_refusal_is_in_the_clients_closed_vocabulary():
    assert {r.value for r in gs.GammaSpendRefusal} == GAMMA_SPEND_REFUSALS


def test_policy_is_finney_only_and_bounds_are_checked():
    for name in ("testnet", "local", ""):
        with pytest.raises(ValueError):
            gs.load_gamma_spend_policy(name)
    with pytest.raises(ValueError):
        gs.load_gamma_spend_policy("finney", record={"schema": "nope"})
    with pytest.raises(ValueError):  # a budget below one spend can never sign
        gs.load_gamma_spend_policy("finney", daily_budget_units=2_249_999_999)
    with pytest.raises(ValueError):
        gs.load_gamma_spend_policy("finney", daily_budget_units=10_001 * 10**9)
    assert (
        gs.load_gamma_spend_policy(
            "finney", daily_budget_units=2_250_000_000
        ).daily_budget_units
        == 2_250_000_000
    )


def test_the_fee_burn_record_and_constants_are_unchanged():
    # the TAO rail is the fallback and must stay exactly as it was
    fee = fb.load_fee_burn_policy("finney")
    assert fee.max_single_burn_rao == 25_000_000
    assert (fee.burn_pallet_index, fee.burn_call_index) == (7, 132)
    assert (fee.batch_pallet_index, fee.batch_call_index) == (11, 2)
    assert fee.min_spec_version == 501


def test_check_request_accepts_the_one_exact_spend(policy):
    request, payload, code = _request(policy)
    whole = {"protocol": "carbon.miner-signer.v1", "op": "gamma_spend", **request}
    checked = gs.check_request(policy, "5Hotkey", whole)
    assert checked["call"].hex() == EXPECTED_CALL_HEX
    assert checked["payload"] == payload
    assert checked["confirm_code"] == code
    assert checked["tx_fee_rao"] == 0


def _whole(request):
    return {"protocol": "carbon.miner-signer.v1", "op": "gamma_spend", **request}


def _refusal(policy, request):
    with pytest.raises(gs.GammaSpendRefused) as raised:
        gs.check_request(policy, "5Hotkey", _whole(request))
    return raised.value.refusal


def test_each_tampered_field_has_its_own_closed_refusal(policy):
    request, _, _ = _request(policy)

    def variant(**top):
        return {**request, **top}

    def with_unsigned(**changes):
        return {**request, "unsigned": {**request["unsigned"], **changes}}

    R = gs.GammaSpendRefusal
    assert _refusal(policy, variant(service=OTHER_SERVICE)) == R.BAD_SERVICE
    assert _refusal(policy, variant(amount_units=2_249_999_999)) == R.BAD_AMOUNT
    assert _refusal(policy, variant(amount_units=2_250_000_001)) == R.BAD_AMOUNT
    assert _refusal(policy, variant(amount_units=True)) == R.BAD_AMOUNT
    assert _refusal(policy, variant(netuid=115)) == R.WRONG_NETUID
    assert _refusal(policy, variant(netuid=True)) == R.WRONG_NETUID
    assert (
        _refusal(policy, with_unsigned(genesis_hash="0x" + "00" * 32))
        == R.WRONG_NETWORK
    )
    assert _refusal(policy, with_unsigned(tip=1)) == R.NONZERO_TIP
    assert _refusal(policy, with_unsigned(era="Immortal")) == R.IMMORTAL_ERA
    assert (
        _refusal(policy, with_unsigned(era={"period": 256, "current": 5}))
        == R.ERA_TOO_LONG
    )
    assert (
        _refusal(policy, with_unsigned(era={"period": 100, "current": 5}))
        == R.MALFORMED_REQUEST
    )
    assert _refusal(policy, with_unsigned(transaction_version=2)) == R.PAYLOAD_MISMATCH
    assert _refusal(policy, with_unsigned(spec_version=599)) == R.PAYLOAD_MISMATCH
    assert (
        _refusal(policy, with_unsigned(metadata_hash="0x" + "11" * 32))
        == R.MALFORMED_REQUEST
    )
    assert (
        _refusal(
            policy,
            with_unsigned(call_data="0x0784" + request["unsigned"]["call_data"][6:]),
        )
        == R.NOT_A_GAMMA_SPEND
    )
    # a wrapped call (batch_all around the spend) is not the standalone call
    inner = request["unsigned"]["call_data"][2:]
    assert (
        _refusal(policy, with_unsigned(call_data="0x0b0204" + inner))
        == R.NOT_A_GAMMA_SPEND
    )
    assert (
        _refusal(policy, with_unsigned(included_in_extrinsic="0x00"))
        == R.PAYLOAD_MISMATCH
    )
    assert (
        _refusal(policy, with_unsigned(included_in_signed_data="0x00"))
        == R.PAYLOAD_MISMATCH
    )
    # the call is spend_gamma(...), never a transfer-shaped extra byte
    assert (
        _refusal(
            policy, with_unsigned(call_data=request["unsigned"]["call_data"] + "00")
        )
        == R.NOT_A_GAMMA_SPEND
    )
    # a fee, even one rao, is over the pinned ceiling of 0
    assert (
        _refusal(policy, {**request, "fee": {"partial_fee_rao": 1, "deposit_rao": 0}})
        == R.FEE_OVER_CEILING
    )
    assert (
        _refusal(policy, {**request, "fee": {"partial_fee_rao": -1, "deposit_rao": 0}})
        == R.FEE_UNKNOWN
    )
    # malformed shapes
    assert (
        _refusal(policy, {k: v for k, v in request.items() if k != "fee"})
        == R.MALFORMED_REQUEST
    )
    assert _refusal(policy, {**request, "extra": 1}) == R.MALFORMED_REQUEST
    assert _refusal(policy, {**request, "unsigned": []}) == R.MALFORMED_REQUEST
    with pytest.raises(gs.GammaSpendRefused) as raised:
        gs.check_request(policy, "5Hotkey", "not a dict")
    assert raised.value.refusal == R.MALFORMED_REQUEST


def test_a_signer_without_the_flag_refuses_every_spend(policy):
    request, _, _ = _request(policy)
    with pytest.raises(gs.GammaSpendRefused) as raised:
        gs.check_request(None, "5Hotkey", _whole(request))
    assert raised.value.refusal == gs.GammaSpendRefusal.GAMMA_SPEND_DISABLED


# --------------------------------------------------------------------------------------
# Signer over a real socket
# --------------------------------------------------------------------------------------


def test_default_signer_refuses_gamma_spend_disabled(served, policy):
    item = served()
    request, _, _ = _request(policy)
    with pytest.raises(SignerFailure) as exc:
        request_gamma_spend(item.signer, request)
    assert exc.value.refusal == "GAMMA_SPEND_DISABLED"
    assert exc.value.closed_code == "signer_refused_gamma_spend_disabled"


def test_tty_confirm_signs_the_exact_payload_and_records_the_spend(served, policy):
    code_holder = {}
    item = served(
        gamma_spend_policy=policy,
        confirm=lambda text, code: code_holder.setdefault("seen", (text, code))[1]
        == code,
    )
    request, payload, code = _request(policy, era_current=9_761_600)
    signed = request_gamma_spend(item.signer, request)
    assert item.keypair.verify(payload, signed["signature"])
    assert signed["call"].hex() == EXPECTED_CALL_HEX
    assert signed["tx_fee_ceiling_rao"] == 0
    text, shown_code = code_holder["seen"]
    assert shown_code == code
    assert "2.250000000 gamma" in text and SERVICE in text
    ledger = item.server.gamma_spend_ledger
    rows = ledger.entries()
    assert len(rows) == 1
    assert rows[0]["amount_units"] == 2_250_000_000
    assert rows[0]["era_current"] == 9_761_600
    assert stat.S_IMODE(ledger.path.stat().st_mode) == 0o600


def test_wrong_confirmation_code_signs_nothing_and_records_nothing(served, policy):
    item = served(gamma_spend_policy=policy, confirm=lambda text, code: False)
    request, _, _ = _request(policy)
    with pytest.raises(SignerFailure) as exc:
        request_gamma_spend(item.signer, request)
    assert exc.value.refusal == "NOT_CONFIRMED"
    assert item.server.gamma_spend_ledger.entries() == []


def test_one_spend_per_block_and_stale_context(served, policy):
    item = served(gamma_spend_policy=policy, confirm=lambda text, code: True)
    first, _, _ = _request(policy, era_current=9_761_600, nonce=7)
    request_gamma_spend(item.signer, first)
    # a second spend prepared in the same block is refused, never signed
    same_block, _, _ = _request(policy, era_current=9_761_600, nonce=8)
    with pytest.raises(SignerFailure) as exc:
        request_gamma_spend(item.signer, same_block)
    assert exc.value.refusal == "GAMMA_SPEND_SAME_BLOCK"
    # an older chain view than one already signed is refused too
    older, _, _ = _request(policy, era_current=9_761_500, nonce=9)
    with pytest.raises(SignerFailure) as exc:
        request_gamma_spend(item.signer, older)
    assert exc.value.refusal == "STALE_CHAIN_CONTEXT"
    # the next block is fine
    later, payload, _ = _request(policy, era_current=9_761_601, nonce=8)
    signed = request_gamma_spend(item.signer, later)
    assert item.keypair.verify(payload, signed["signature"])
    assert len(item.server.gamma_spend_ledger.entries()) == 2


def test_only_one_spend_in_flight_at_a_time(served, policy):
    release = threading.Event()
    entered = threading.Event()

    def slow_confirm(text, code):
        entered.set()
        release.wait(timeout=5)
        return True

    item = served(gamma_spend_policy=policy, confirm=slow_confirm)
    first, _, _ = _request(policy, era_current=9_761_600, nonce=7)
    second, _, _ = _request(policy, era_current=9_761_601, nonce=8)
    results = {}

    def first_call():
        results["first"] = request_gamma_spend(item.signer, first)

    thread = threading.Thread(target=first_call)
    thread.start()
    assert entered.wait(timeout=5)
    with pytest.raises(SignerFailure) as exc:
        request_gamma_spend(item.signer, second)
    assert exc.value.refusal == "GAMMA_SPEND_IN_FLIGHT"
    release.set()
    thread.join(timeout=5)
    assert "first" in results


def test_rolling_24h_budget_auto_confirm_and_window(served):
    now = [datetime.datetime(2026, 12, 20, 6, 0, tzinfo=datetime.UTC)]
    policy = gs.load_gamma_spend_policy("finney", daily_budget_units=4_500_000_000)
    item = served(gamma_spend_policy=policy, wall_clock=lambda: now[0])
    for index in range(2):
        request, payload, _ = _request(
            policy, era_current=9_761_600 + index, nonce=7 + index
        )
        signed = request_gamma_spend(item.signer, request)
        assert item.keypair.verify(payload, signed["signature"])
    rows = item.server.gamma_spend_ledger.entries()
    assert [row["confirmation"] for row in rows] == [gs.AUTO_BUDGET_MARK] * 2
    third, _, _ = _request(policy, era_current=9_761_610, nonce=9)
    with pytest.raises(SignerFailure) as exc:
        request_gamma_spend(item.signer, third)
    assert exc.value.refusal == "DAILY_BUDGET_EXCEEDED"
    # 24 hours later the window has rolled
    now[0] += datetime.timedelta(hours=24, minutes=1)
    fourth, payload, _ = _request(policy, era_current=9_771_000, nonce=9)
    assert item.keypair.verify(
        payload, request_gamma_spend(item.signer, fourth)["signature"]
    )


def test_a_corrupt_ledger_signs_nothing(served, policy):
    item = served(gamma_spend_policy=policy, confirm=lambda text, code: True)
    item.server.gamma_spend_ledger.path.write_text("not json\n")
    request, _, _ = _request(policy)
    with pytest.raises(SignerFailure) as exc:
        request_gamma_spend(item.signer, request)
    assert exc.value.refusal == "LEDGER_UNAVAILABLE"
    item.server.gamma_spend_ledger.path.write_text(
        json.dumps({"schema": "other"}) + "\n"
    )
    with pytest.raises(SignerFailure) as exc:
        request_gamma_spend(item.signer, request)
    assert exc.value.refusal == "LEDGER_UNAVAILABLE"


def test_gamma_ledger_is_separate_from_the_fee_burn_ledger(served, policy):
    item = served(gamma_spend_policy=policy, confirm=lambda text, code: True)
    assert item.server.gamma_spend_ledger.path.name.endswith(".gamma_spends.jsonl")
    assert item.server.fee_burn_ledger.path.name.endswith(".fee_burns.jsonl")
    request, _, _ = _request(policy)
    request_gamma_spend(item.signer, request)
    assert item.server.fee_burn_ledger.entries() == []


def test_a_fee_burn_request_never_reaches_the_gamma_op(served, policy):
    item = served(gamma_spend_policy=policy, confirm=lambda text, code: True)
    request, _, _ = _request(policy)
    from carbon.chain.external_signer import request_fee_burn

    with pytest.raises(SignerFailure) as exc:
        request_fee_burn(item.signer, request)  # wrong request shape for fee_burn
    assert exc.value.refusal in {"MALFORMED_REQUEST", "FEE_BURN_DISABLED"}
    assert item.server.gamma_spend_ledger.entries() == []


# --------------------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------------------


def test_cli_rejects_bad_gamma_flags_before_any_key_is_touched(monkeypatch):
    monkeypatch.setattr(
        signer_cli,
        "load_hotkey",
        lambda **_kw: (_ for _ in ()).throw(AssertionError("key loaded first")),
    )
    monkeypatch.setattr(
        cm,
        "key_file_problem",
        lambda _p: (_ for _ in ()).throw(AssertionError("key checked first")),
    )
    base = ["--wallet", "w", "--hotkey", "h"]
    for extra in (
        ["--max-daily-gamma", "50"],  # needs --enable-gamma-spends
        ["--enable-gamma-spends", "finney", "--max-daily-gamma", "nan"],
        ["--enable-gamma-spends", "finney", "--max-daily-gamma", "inf"],
        ["--enable-gamma-spends", "finney", "--max-daily-gamma", "0"],
        ["--enable-gamma-spends", "finney", "--max-daily-gamma", "-1"],
        [
            "--enable-gamma-spends",
            "finney",
            "--max-daily-gamma",
            "2.24",
        ],  # below one spend
        ["--enable-gamma-spends", "finney", "--max-daily-gamma", "10001"],
        ["--enable-gamma-spends", "testnet"],  # Finney only
    ):
        with pytest.raises(SystemExit):
            signer_cli.main(base + extra)
