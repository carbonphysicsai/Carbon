"""`GammaPoster`: never spends twice, reconciles by extrinsic identity, tells "nothing sent" from "maybe sent".

Fake chain and fake signer only: no network, no key, nothing real is ever spent.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from hashlib import blake2b

import pytest

from carbon.chain import gamma_poster as gp
from carbon.chain.external_signer import SignerCode, SignerFailure
from carbon.chain.gamma_poster import GammaPostCode, GammaPoster

HOTKEY = "5C4hrfjw9DjXZTzV3MwzrrAr9P1MJhSrvWGWqi1eSuyUpnhM"
SERVICE = gp.SERVICE_HOTKEY
AMOUNT = gp.FEE_GAMMA_UNITS
SIG = bytes(range(64))


@dataclass(frozen=True)
class Spend:
    extrinsic_id: str
    block: int
    extrinsic_hash: str
    hotkey: str = HOTKEY
    service: str = SERVICE
    amount_units: int = AMOUNT
    netuid: int = 116


def _unsigned(call_hex=None, era_current=9_761_534):
    call = gp.spend_call_bytes(service=SERVICE, netuid=116, amount_units=AMOUNT)
    return {
        "call_data": call_hex or "0x" + call.hex(),
        "era": {"period": 128, "current": era_current},
        "nonce": 5,
        "tip": 0,
        "genesis_hash": "0x" + "2f" * 32,
        "era_block_hash": "0x" + "cd" * 32,
        "spec_version": 600,
        "transaction_version": 3,
        "metadata_hash": None,
        "included_in_extrinsic": "0x" + "4500" * 2,
        "included_in_signed_data": "0x" + "00" * 8,
    }


class FakeChain:
    def __init__(self, head=9_761_600):
        self.head = head
        self.blocks: dict[int, list[Spend]] = {}
        self.prepared_calls = 0
        self.broadcasts = []
        self.call_hex = None
        self.outcome = None  # set per test; default FINALIZED in block 9761536
        self.broadcast_raises = False
        self.prepare_raises = False
        self.fee = {"partial_fee_rao": 0, "deposit_rao": 0}
        self.on_broadcast = None

    def finalized_block(self):
        return self.head

    def read_gamma_spends(self, block):
        return tuple(self.blocks.get(block, ()))

    def prepare_and_estimate(self, **kw):
        self.prepared_calls += 1
        if self.prepare_raises:
            raise RuntimeError("rpc down")
        unsigned = _unsigned(self.call_hex)
        return {"unsigned": unsigned, "payload": "0x" + "ab" * 40}, self.fee

    def broadcast(self, prepared, signature):
        self.broadcasts.append((prepared, signature))
        if self.on_broadcast:
            self.on_broadcast()
        if self.broadcast_raises:
            raise OSError("socket dropped")
        return self.outcome or {"outcome": "FINALIZED", "block": 9_761_536}


def _hash_for(unsigned):
    pub = gp._decode_ss58_42(HOTKEY)
    return gp.signed_extrinsic_hash(unsigned, SIG, pub)


def _signer(refusal=None, ceiling=0, code=None):
    state = {"calls": 0}

    def sign(request):
        state["calls"] += 1
        if code is not None:
            raise SignerFailure(code)
        if refusal is not None:
            raise SignerFailure(SignerCode.REFUSED, refusal)
        return {
            "signature": SIG,
            "call": bytes.fromhex(request["unsigned"]["call_data"][2:]),
            "tx_fee_ceiling_rao": ceiling,
        }

    sign.state = state
    return sign


def _poster(tmp_path, chain, sign=None, **kw):
    return GammaPoster(
        hotkey=HOTKEY,
        service=SERVICE,
        netuid=116,
        chain=chain,
        sign=sign or _signer(),
        state_dir=tmp_path,
        verify=lambda payload, signature, hotkey: True,
        **kw,
    )


def _land(chain, block=9_761_536, idx=3, **overrides):
    ext_hash = _hash_for(_unsigned())
    spend = Spend(f"{block}-{idx}", block, ext_hash, **overrides)
    chain.blocks.setdefault(block, []).append(spend)
    return spend


def test_extrinsic_hash_is_blake2_256_of_the_exact_signed_bytes():
    unsigned = _unsigned()
    pub = gp._decode_ss58_42(HOTKEY)
    extra = bytes.fromhex(unsigned["included_in_extrinsic"][2:])
    call = bytes.fromhex(unsigned["call_data"][2:])
    body = b"\x84\x00" + pub + b"\x01" + SIG + extra + call
    assert len(body) < 1 << 14
    expected = blake2b(gp._compact(len(body)) + body, digest_size=32).hexdigest()
    assert gp.signed_extrinsic_hash(unsigned, SIG, pub) == "0x" + expected
    # a different signature or nonce-bearing extra is a different identity
    assert gp.signed_extrinsic_hash(unsigned, bytes(64), pub) != "0x" + expected
    with pytest.raises(ValueError):
        gp.signed_extrinsic_hash(unsigned, b"short", pub)


def test_pays_and_records_a_spend_then_reuses_it(tmp_path):
    chain = FakeChain()
    spend = _land(chain)
    poster = _poster(tmp_path, chain)
    seen = {}
    chain.on_broadcast = lambda: seen.update(record=poster.record())
    out = poster.obtain_extrinsic()
    assert out["code"] == GammaPostCode.SPENT.value
    assert out["extrinsic_id"] == spend.extrinsic_id
    # BROADCAST (with the identity hash) was on disk BEFORE the send
    assert seen["record"]["state"] == "BROADCAST"
    assert seen["record"]["extrinsic_hash"] == spend.extrinsic_hash
    rec = poster.record()
    assert rec["state"] == "SPENT" and rec["unspent"][0]["extrinsic_id"] == "9761536-3"
    assert not poster.has_pending()
    # asking again does not spend again: the unspent receipt is reused
    again = poster.obtain_extrinsic()
    assert again["code"] == GammaPostCode.REUSED_UNSPENT.value
    assert again["extrinsic_id"] == "9761536-3"
    assert chain.prepared_calls == 1 and len(chain.broadcasts) == 1
    # once the door admits it, it is pruned and the next call spends anew
    poster.note_spent("9761536-3")
    assert poster.record()["unspent"] == []


def test_door_reported_unspent_is_reused_without_any_signing(tmp_path):
    chain = FakeChain()
    sign = _signer()
    poster = _poster(tmp_path, chain, sign)
    out = poster.obtain_extrinsic(min_block=9_761_000, server_unspent=["9761500-2"])
    assert out["code"] == GammaPostCode.REUSED_UNSPENT.value
    assert out["extrinsic_id"] == "9761500-2"
    assert sign.state["calls"] == 0 and chain.prepared_calls == 0
    # a malformed or too-old id is not reused
    out = poster.obtain_extrinsic(
        min_block=9_761_600, server_unspent=["9761500-2", "bad", "09761500-2"]
    )
    assert out["code"] != GammaPostCode.REUSED_UNSPENT.value


def test_live_metadata_that_renumbers_the_call_refuses_before_signing(tmp_path):
    chain = FakeChain()
    chain.call_hex = "0x07a9" + "00" * 42  # spend_gamma moved: not the pinned bytes
    sign = _signer()
    poster = _poster(tmp_path, chain, sign)
    out = poster.obtain_extrinsic()
    assert out["code"] == GammaPostCode.METADATA_MISMATCH.value
    assert out["code"] in gp.NOTHING_SENT
    assert sign.state["calls"] == 0 and not chain.broadcasts
    assert poster.record() is None and not poster.has_pending()


@pytest.mark.parametrize(
    "refusal", ["GAMMA_SPEND_DISABLED", "DAILY_BUDGET_EXCEEDED", "NOT_CONFIRMED"]
)
def test_a_signer_failure_means_nothing_was_sent(tmp_path, refusal):
    chain = FakeChain()
    poster = _poster(tmp_path, chain, _signer(refusal=refusal))
    out = poster.obtain_extrinsic()
    assert out["nothing_sent"] is True
    assert out["code"] == "signer_refused_" + refusal.lower()
    assert not chain.broadcasts and poster.record() is None
    assert not poster.has_pending()


@pytest.mark.parametrize(
    "code", [SignerCode.TIMEOUT, SignerCode.NOT_RUNNING, SignerCode.PROTOCOL]
)
def test_a_signer_that_never_answered_also_means_nothing_was_sent(tmp_path, code):
    # no signature reached this process, so nothing can have been broadcast
    chain = FakeChain()
    poster = _poster(tmp_path, chain, _signer(code=code))
    out = poster.obtain_extrinsic()
    assert out["nothing_sent"] is True and out["code"] == code.value
    assert not chain.broadcasts and not poster.has_pending()


def test_chain_unreadable_before_prepare_is_nothing_sent(tmp_path):
    chain = FakeChain()
    chain.prepare_raises = True
    poster = _poster(tmp_path, chain)
    out = poster.obtain_extrinsic()
    assert out["code"] == GammaPostCode.CHAIN_UNAVAILABLE.value
    assert out["code"] in gp.NOTHING_SENT


def test_signature_call_and_fee_checks_each_stop_the_send(tmp_path):
    chain = FakeChain()

    def wrong_call(request):
        return {"signature": SIG, "call": b"\x07\xa8", "tx_fee_ceiling_rao": 0}

    out = _poster(tmp_path, chain, wrong_call).obtain_extrinsic()
    assert out["code"] == GammaPostCode.CALL_MISMATCH.value and not chain.broadcasts

    bad_sig = GammaPoster(
        hotkey=HOTKEY,
        service=SERVICE,
        netuid=116,
        chain=chain,
        sign=_signer(),
        state_dir=tmp_path / "b",
        verify=lambda *a: False,
    )
    out = bad_sig.obtain_extrinsic()
    assert out["code"] == GammaPostCode.SIGNATURE_INVALID.value and not chain.broadcasts

    chain.fee = {"partial_fee_rao": 1, "deposit_rao": 0}
    out = _poster(tmp_path / "c", chain).obtain_extrinsic()
    assert out["code"] == GammaPostCode.FEE_OVER_CEILING.value and not chain.broadcasts

    chain.fee = None
    out = _poster(tmp_path / "d", chain).obtain_extrinsic()
    assert out["code"] == GammaPostCode.FEE_UNKNOWN.value


def test_pool_rejection_and_in_block_failure_are_nothing_spent(tmp_path):
    for outcome, code in (
        (
            {"outcome": "REJECTED", "error": "1010: Invalid Transaction: Payment"},
            GammaPostCode.REJECTED,
        ),
        (
            {
                "outcome": "FAILED",
                "block": 9_761_536,
                "error": "InsufficientGammaBalance",
            },
            GammaPostCode.FAILED,
        ),
    ):
        chain = FakeChain()
        chain.outcome = outcome
        poster = _poster(tmp_path / code.value, chain)
        out = poster.obtain_extrinsic()
        assert out["code"] == code.value and out["code"] in gp.NOTHING_SENT
        assert not poster.has_pending()


def test_a_dropped_broadcast_is_ambiguous_and_never_spends_or_burns_again(tmp_path):
    chain = FakeChain()
    chain.broadcast_raises = True
    sign = _signer()
    poster = _poster(tmp_path, chain, sign)
    first = poster.obtain_extrinsic()
    assert first["code"] == GammaPostCode.AMBIGUOUS.value
    assert first["code"] not in gp.NOTHING_SENT
    assert poster.has_pending()
    # the spend is not on chain (yet): sticky, and no second prepare/sign/broadcast
    chain.broadcast_raises = False
    second = poster.obtain_extrinsic()
    assert second["code"] == GammaPostCode.NOT_OBSERVED.value
    third = poster.obtain_extrinsic()
    assert third["code"] == GammaPostCode.NOT_OBSERVED.value
    assert (
        sign.state["calls"] == 1
        and chain.prepared_calls == 1
        and len(chain.broadcasts) == 1
    )
    assert poster.has_pending()
    # the spend finalizes later: found by its extrinsic hash, now settled
    spend = _land(chain, block=9_761_545, idx=1)
    chain.head = 9_761_600
    fourth = poster.obtain_extrinsic()
    assert fourth["code"] == GammaPostCode.SPENT.value
    assert fourth["extrinsic_id"] == spend.extrinsic_id
    assert not poster.has_pending()
    assert sign.state["calls"] == 1


def test_a_lookalike_spend_with_another_extrinsic_hash_is_never_accepted(tmp_path):
    chain = FakeChain()
    chain.outcome = {"outcome": "FINALIZED", "block": 9_761_536}
    # same hotkey, service, amount, netuid: but a different extrinsic (e.g. spent by another tool)
    chain.blocks[9_761_536] = [Spend("9761536-3", 9_761_536, "0x" + "99" * 32)]
    poster = _poster(tmp_path, chain)
    out = poster.obtain_extrinsic()
    assert out["code"] == GammaPostCode.NOT_OBSERVED.value
    assert poster.record()["state"] == "FINALIZED_UNVERIFIED"
    assert poster.has_pending()
    # and the lookalike is not handed out as ours on later calls either
    again = poster.obtain_extrinsic()
    assert again["code"] == GammaPostCode.NOT_OBSERVED.value
    assert len(chain.broadcasts) == 1


def test_wrong_service_hotkey_amount_or_netuid_in_the_event_is_not_ours(tmp_path):
    for field, value in (
        ("service", HOTKEY),
        ("hotkey", gp.SERVICE_HOTKEY),
        ("amount_units", AMOUNT - 1),
        ("netuid", 115),
    ):
        chain = FakeChain()
        _land(chain, **{field: value})
        poster = _poster(tmp_path / field, chain)
        assert poster.obtain_extrinsic()["code"] == GammaPostCode.NOT_OBSERVED.value


def test_unreadable_record_blocks_everything_and_counts_as_pending(tmp_path):
    chain = FakeChain()
    poster = _poster(tmp_path, chain)
    poster.path.parent.mkdir(parents=True, exist_ok=True)
    poster.path.write_text("{ not json")
    assert poster.has_pending()
    out = poster.obtain_extrinsic()
    assert out["code"] in (
        GammaPostCode.NOT_OBSERVED.value,
        GammaPostCode.AMBIGUOUS.value,
    )
    assert chain.prepared_calls == 0
    poster.path.unlink()
    poster.path.symlink_to(tmp_path / "elsewhere")
    assert poster.has_pending()


@pytest.mark.parametrize(
    "state,pending",
    [
        ("BROADCAST", True),
        ("AMBIGUOUS", True),
        ("FINALIZED_UNVERIFIED", True),
        ("SPENT", False),
        ("FAILED", False),
        ("REJECTED", False),
        ("IDLE", False),
    ],
)
def test_has_pending_by_state(tmp_path, state, pending):
    poster = _poster(tmp_path, FakeChain())
    assert poster.has_pending() is False
    poster._write(state=state)
    assert poster.has_pending() is pending


def test_the_state_is_per_hotkey_and_service_not_per_challenge(tmp_path):
    poster = _poster(tmp_path, FakeChain())
    assert HOTKEY in poster.path.name and SERVICE in poster.path.name
    assert "challenge" not in poster.path.name


def test_a_second_process_holding_the_lock_is_in_flight(tmp_path):
    chain = FakeChain()
    poster = _poster(tmp_path, chain)
    held = threading.Event()
    release = threading.Event()

    def hold():
        with poster._exclusive_guard(blocking=True):
            held.set()
            release.wait(timeout=5)

    thread = threading.Thread(target=hold)
    thread.start()
    assert held.wait(timeout=5)
    other = _poster(tmp_path, chain)
    out = other.obtain_extrinsic()
    release.set()
    thread.join(timeout=5)
    assert out["code"] == GammaPostCode.IN_FLIGHT.value
    assert chain.prepared_calls == 0


def test_bad_amount_is_refused_before_anything(tmp_path):
    chain = FakeChain()
    poster = _poster(tmp_path, chain)
    for bad in (0, -1, "2250000000", None, True):
        out = poster.obtain_extrinsic(amount_units=bad)
        assert out["code"] == GammaPostCode.BAD_REQUEST.value
    assert chain.prepared_calls == 0


def test_confirm_missing_on_chain_only_when_the_reader_finalized_and_saw_nothing(
    tmp_path,
):
    chain = FakeChain(head=9_761_600)
    spend = _land(chain)
    poster = _poster(tmp_path, chain)
    assert poster.confirm_extrinsic_missing_on_chain(spend.extrinsic_id) is False
    assert poster.confirm_extrinsic_missing_on_chain("9761537-1") is True
    chain.head = 9_761_000  # not finalized yet: never "missing"
    assert poster.confirm_extrinsic_missing_on_chain("9761537-1") is False
    chain.head = 9_761_600
    chain.read_gamma_spends = lambda block: (_ for _ in ()).throw(OSError("rpc"))
    assert poster.confirm_extrinsic_missing_on_chain("9761537-1") is False


# --------------------------------------------------------------------------------------
# Facts: when the Gamma rail is allowed at all
# --------------------------------------------------------------------------------------


def _facts(**kw):
    base = {
        "read_ok": True,
        "enabled": True,
        "service_set": True,
        "deposit_units": 5_000_000_000,
        "cap_units": None,
        "can_sign": True,
    }
    base.update(kw)
    return gp.GammaFacts(**base)


@pytest.mark.parametrize(
    "facts,reason",
    [
        (None, "chain_unread"),
        (gp.GammaFacts(read_ok=False), "chain_unread"),
        (_facts(enabled=False), "subnet_gamma_disabled"),
        (_facts(enabled=None), "subnet_gamma_disabled"),
        (_facts(service_set=False), "service_not_set"),
        (_facts(deposit_units=None), "deposit_short"),
        (_facts(deposit_units=2_249_999_999), "deposit_short"),
        (_facts(cap_units=2_249_999_999), "cap_short"),
    ],
)
def test_rail_is_not_allowed_unless_every_fact_says_yes(facts, reason):
    allowed, why = gp.gamma_rail_allowed(facts)
    assert allowed is False and why == reason


def test_rail_is_allowed_with_exactly_enough_and_with_a_cap_that_covers_it():
    assert gp.gamma_rail_allowed(_facts(deposit_units=2_250_000_000)) == (
        True,
        "available",
    )
    assert gp.gamma_rail_allowed(_facts(cap_units=2_250_000_000)) == (True, "available")


def test_the_record_is_valid_json_with_the_identity(tmp_path):
    chain = FakeChain()
    _land(chain)
    poster = _poster(tmp_path, chain)
    poster.obtain_extrinsic()
    row = json.loads(poster.path.read_text())
    assert row["schema"] == gp.SCHEMA
    assert row["hotkey"] == HOTKEY and row["service"] == SERVICE
    assert (poster.path.stat().st_mode & 0o777) == 0o600


# --- Dual-Rail gate list items 11, 13, 15: what counts as "nothing sent" ---------------------------------


class _Err:
    def __init__(self, message, name=None):
        self.message = message
        self.name = name


class _Result:
    def __init__(
        self,
        *,
        success=False,
        block_hash=None,
        extrinsic_id=None,
        error=None,
        message="",
    ):
        self.success = success
        self.block_hash = block_hash
        self.extrinsic_id = extrinsic_id
        self.error = error
        self.message = message


def _sdk_error(text):
    """The error a real SDK 11.1.0 attaches to a pool answer: built by its own mapping from the node's string."""
    from bittensor._transport.errors import SubstrateRequestException
    from bittensor.result import chain_error_from_substrate_request

    return chain_error_from_substrate_request(SubstrateRequestException(text))


#: Real strings a Finney node (substrate RPC) answers a submit with, by what they mean for OUR extrinsic.
REFUSED_BEFORE_POOL = [
    "1010: Invalid Transaction: Inability to pay some fees , e.g. account balance too low",
    "1010: Invalid Transaction: Transaction has a bad signature",
    "1010: Invalid Transaction: The call is not expected",
    "1010: Invalid Transaction: Transaction has an ancient birth block",
    "1010: Invalid Transaction: Transaction would exhaust the block limits",
    "1010: Invalid Transaction: Invalid signing address",
    "1010: Invalid Transaction: Transaction did not authorize any origin",
    "1010: Invalid Transaction: Custom error: 255",
    "1010: Invalid Transaction: Custom error: 3",
    "Invalid transaction with custom error: 199",
    "1010: Invalid Transaction: {'Custom': 200}",
    "1010: Invalid Transaction: Custom error: 207",
    "1010: Invalid Transaction: Custom error: 192",
]
MAY_BE_OURS = [
    "1013: Transaction Already Imported",  # SDK name AlreadyImported
    "1010: Invalid Transaction: Transaction is outdated",  # Stale
    "1010: Invalid Transaction: Transaction will be valid in the future",  # Future
    "1014: Priority is too low: (100 vs 100)",  # PriorityTooLow
    "1012: Transaction is temporarily banned",
    "Custom error: 198",
    "Custom error: 9999",
    "connection reset by peer",
    "timed out",
    "extrinsic dropped",
    "extrinsic usurped",
    "extrinsic invalid",
    "extrinsic finalitytimeout",
    "extrinsic retracted",
    "",
]


@pytest.mark.parametrize("text", REFUSED_BEFORE_POOL)
def test_only_a_typed_pool_refusal_before_inclusion_is_rejected(text):
    error = _sdk_error(text)
    assert gp.is_typed_pool_refusal(error), (text, error.name)
    assert gp.outcome_from_result(_Result(error=error))["outcome"] == "REJECTED"


@pytest.mark.parametrize("text", MAY_BE_OURS)
def test_an_answer_that_may_mean_our_spend_is_already_in_the_pool_is_not_a_refusal(
    text,
):
    error = _sdk_error(text)
    assert not gp.is_typed_pool_refusal(error), (text, error.name)
    assert gp.outcome_from_result(_Result(error=error))["outcome"] == "UNKNOWN"


def test_the_sdk_names_that_the_deny_list_used_to_let_through_are_not_refusals():
    # the real SDK names these, which is why a deny-list of watch statuses was wrong
    assert _sdk_error("1013: Transaction Already Imported").name == "AlreadyImported"
    assert (
        _sdk_error("1010: Invalid Transaction: Transaction is outdated").name == "Stale"
    )
    assert (
        _sdk_error(
            "1010: Invalid Transaction: Transaction will be valid in the future"
        ).name
        == "Future"
    )
    assert (
        _sdk_error("1014: Priority is too low: (100 vs 100)").name == "PriorityTooLow"
    )
    for name in (
        "AlreadyImported",
        "Stale",
        "Future",
        "PriorityTooLow",
        "Dropped",
        "Usurped",
        "SomethingNew",
    ):
        assert not gp.is_typed_pool_refusal(_Err("x", name))
    assert gp.is_typed_pool_refusal(_Err("x", "Payment"))
    assert not gp.is_typed_pool_refusal(None)


def test_a_resend_after_a_lost_answer_cannot_be_read_as_nothing_sent(tmp_path):
    """The case R1 names: the first submit's answer is lost, a second answer says 1013 Already Imported."""
    chain = FakeChain()
    chain.outcome = gp.outcome_from_result(
        _Result(error=_sdk_error("1013: Transaction Already Imported"))
    )
    poster = _poster(tmp_path, chain)
    out = poster.obtain_extrinsic()
    assert (
        out["code"] == GammaPostCode.AMBIGUOUS.value
        and out["code"] not in gp.NOTHING_SENT
    )
    assert poster.has_pending()


def test_outcome_from_result_other_shapes():
    ok = gp.outcome_from_result(_Result(success=True, extrinsic_id="9761536-0003"))
    assert ok == {"outcome": "FINALIZED", "block": 9_761_536}
    # an explicit dispatch error in an included block: nothing spent
    failed = gp.outcome_from_result(
        _Result(
            block_hash="0x" + "11" * 32,
            extrinsic_id="9761536-0003",
            error=_Err("Insufficient gamma balance", "InsufficientGammaBalance"),
        )
    )
    assert failed["outcome"] == "FAILED" and failed["block"] == 9_761_536
    assert gp.outcome_from_result(_Result())["outcome"] == "UNKNOWN"


def test_an_included_extrinsic_without_an_explicit_dispatch_error_is_never_failed(
    tmp_path,
):
    """SDK `resolve_outcome` can report not-success when no ExtrinsicSuccess/Failed event decoded: verify by hash."""
    for error in (None, _Err("None"), _Err("something odd", None), _Err("x", "")):
        out = gp.outcome_from_result(
            _Result(
                block_hash="0x" + "11" * 32, extrinsic_id="9761536-0003", error=error
            )
        )
        assert out == {"outcome": "FINALIZED", "block": 9_761_536}
    # end to end: it is settled by finding the spend by its extrinsic hash, else it stays pending (never TAO)
    chain = FakeChain()
    chain.outcome = gp.outcome_from_result(
        _Result(
            block_hash="0x" + "11" * 32, extrinsic_id="9761536-0003", error=_Err("None")
        )
    )
    poster = _poster(tmp_path / "found", chain)
    spend = _land(chain)
    done = poster.obtain_extrinsic()
    assert (
        done["code"] == GammaPostCode.SPENT.value
        and done["extrinsic_id"] == spend.extrinsic_id
    )
    chain2 = FakeChain()
    chain2.outcome = chain.outcome
    poster2 = _poster(tmp_path / "missing", chain2)
    out = poster2.obtain_extrinsic()
    assert (
        out["code"] == GammaPostCode.NOT_OBSERVED.value
        and out["code"] not in gp.NOTHING_SENT
    )
    assert poster2.has_pending()


@pytest.mark.parametrize(
    "how",
    [
        "connection_drop",
        "timeout",
        "chain_error",
        "untyped_error_result",
        "dropped_status",
    ],
)
def test_an_untyped_end_to_a_send_is_ambiguous_blocks_tao_and_never_resends(
    tmp_path, how
):
    chain = FakeChain()
    sign = _signer()
    if how == "connection_drop":
        chain.broadcast_raises = True
    elif how == "timeout":
        chain.on_broadcast = lambda: (_ for _ in ()).throw(
            TimeoutError("send timed out")
        )
    elif how == "chain_error":
        chain.on_broadcast = lambda: (_ for _ in ()).throw(
            RuntimeError("ChainError: ws closed")
        )
    elif how == "untyped_error_result":
        chain.outcome = gp.outcome_from_result(
            _Result(error=_Err("connection reset by peer"))
        )
    else:
        chain.outcome = gp.outcome_from_result(
            _Result(error=_Err("dropped", "Dropped"))
        )
    poster = _poster(tmp_path, chain, sign)
    out = poster.obtain_extrinsic()
    assert out["code"] == GammaPostCode.AMBIGUOUS.value
    assert out["code"] not in gp.NOTHING_SENT and "nothing_sent" not in out
    assert poster.has_pending()
    # asking again: no new sign, prepare or send, and the same pending answer
    chain.on_broadcast = None
    chain.broadcast_raises = False
    again = poster.obtain_extrinsic()
    assert again["code"] == GammaPostCode.NOT_OBSERVED.value
    assert sign.state["calls"] == 1 and len(chain.broadcasts) == 1


def test_a_crash_right_after_the_broadcast_record_is_found_by_hash_next_time(tmp_path):
    """The process dies inside the send: the BROADCAST record (with the extrinsic hash) is already on disk."""

    class Crash(BaseException):
        pass

    chain = FakeChain()
    poster = _poster(tmp_path, chain)

    def die():
        raise Crash

    chain.on_broadcast = die
    with pytest.raises(Crash):
        poster.obtain_extrinsic()
    # a fresh process: same state dir, pending, no resend
    chain.on_broadcast = None
    fresh = _poster(tmp_path, chain)
    assert fresh.has_pending()
    assert fresh.record()["state"] == "BROADCAST"
    # the spend never landed: sticky, nothing is signed or sent again
    first = fresh.obtain_extrinsic()
    assert first["code"] == GammaPostCode.NOT_OBSERVED.value
    assert len(chain.broadcasts) == 1 and chain.prepared_calls == 1
    # it lands later: found by its identity
    spend = _land(chain, block=9_761_545, idx=2)
    done = fresh.obtain_extrinsic()
    assert done["code"] == GammaPostCode.SPENT.value
    assert done["extrinsic_id"] == spend.extrinsic_id


def test_a_second_unrelated_spend_with_the_same_hotkey_and_amount_never_reconciles(
    tmp_path,
):
    chain = FakeChain()
    chain.broadcast_raises = True
    poster = _poster(tmp_path, chain)
    assert poster.obtain_extrinsic()["code"] == GammaPostCode.AMBIGUOUS.value
    # same hotkey, service, netuid and amount, another extrinsic
    chain.blocks.setdefault(9_761_540, []).append(
        Spend("9761540-1", 9_761_540, "0x" + "99" * 32)
    )
    chain.broadcast_raises = False
    assert poster.obtain_extrinsic()["code"] == GammaPostCode.NOT_OBSERVED.value
    assert poster.has_pending()


@pytest.mark.parametrize("code", [192, 199, 200, 207])
def test_a_chain_refusal_before_the_block_is_nothing_sent(tmp_path, code):
    chain = FakeChain()
    chain.outcome = gp.outcome_from_result(
        _Result(error=_sdk_error(f"Invalid transaction with custom error: {code}"))
    )
    poster = _poster(tmp_path, chain)
    out = poster.obtain_extrinsic()
    assert (
        out["code"] == GammaPostCode.REJECTED.value and out["code"] in gp.NOTHING_SENT
    )
    assert not poster.has_pending()


def test_the_live_compose_check_runs_before_prepare_and_before_any_signature(
    monkeypatch,
):
    import asyncio

    class Call:
        data = bytes.fromhex("07a9" + "00" * 42)

    class Substrate:
        def __init__(self, *a, **k):
            self.prepared = False

        async def connect(self):
            return None

        async def block_hash(self, n):
            return "0x" + "11" * 32

        async def compose(self, call):
            return Call()

        async def prepare(self, *a, **k):
            self.prepared = True
            raise AssertionError("prepare must not run after a compose mismatch")

        async def close(self):
            return None

    import bittensor as bt

    from carbon.chain.models import ChainContext

    ctx = ChainContext("finney", "wss://x", "finney", "0x" + "11" * 32, 116)
    chain = gp.SdkGammaChain.__new__(gp.SdkGammaChain)
    chain.context = ctx
    monkeypatch.setattr(bt, "RpcSubstrate", Substrate)
    monkeypatch.setattr(gp, "hash256", lambda value: value)
    with pytest.raises(gp.MetadataMismatch):
        asyncio.run(
            chain._prepare_async(
                hotkey=HOTKEY,
                service=SERVICE,
                netuid=116,
                amount_units=AMOUNT,
                era_period=128,
            )
        )


def test_a_hotkey_with_no_providers_still_uses_the_rail():
    """Finney validates a spend_gamma from a signer with providers == sufficients == 0 (read-only
    validate_transaction check), so the missing TAO account is not a reason to refuse Gamma.
    """
    allowed, reason = gp.gamma_rail_allowed(_facts(can_sign=False), AMOUNT)
    assert (allowed, reason) == (True, "available")


def test_every_gamma_poster_code_string_is_pinned():
    """The miner-facing codes are a contract (they have launchpad words): pin each exact string."""
    assert {c.name: c.value for c in GammaPostCode} == {
        "SPENT": "gamma_spend_finalized",
        "REUSED_UNSPENT": "gamma_spend_reused_unspent",
        "BAD_REQUEST": "gamma_spend_bad_request",
        "CHAIN_UNAVAILABLE": "gamma_spend_chain_unavailable",
        "METADATA_MISMATCH": "gamma_spend_metadata_mismatch",
        "FEE_UNKNOWN": "gamma_spend_tx_fee_unknown",
        "FEE_OVER_CEILING": "gamma_spend_tx_fee_over_ceiling",
        "CALL_MISMATCH": "gamma_spend_call_mismatch",
        "SIGNATURE_INVALID": "gamma_spend_signature_invalid",
        "REJECTED": "gamma_spend_rejected",
        "FAILED": "gamma_spend_failed",
        "NOT_AVAILABLE": "gamma_spend_not_available",
        "IN_FLIGHT": "gamma_spend_in_flight",
        "AMBIGUOUS": "gamma_spend_ambiguous",
        "NOT_OBSERVED": "gamma_spend_not_observed",
        "PENDING": "gamma_spend_pending",
    }
