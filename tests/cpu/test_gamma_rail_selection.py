"""Dual-Rail fee: which rail pays, and what happens when Gamma cannot.

Drives the real ``submit_and_wait`` with fake posters, a fake chain and a fake door: no network, no key.
The rules under test: Gamma only when the door's own intake facts AND preflight reply advertise exactly the
pinned terms and the miner's own chain read allows it; TAO is the unchanged fallback, used only when nothing
was sent; a spend that was or may have been sent is never followed by a TAO burn.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from carbon.chain import gamma_poster as gp
from carbon.chain.models import ChainContext
from carbon.challenge_kit.synthetic_linear_field_2d import bundle_material_v5
from carbon.development_session import direct_submission as client
from carbon.development_session.construction_recipe import ConstructionRecipe
from carbon.reconstruction.served_recipe_contract import registered

HOTKEY = "5C4hrfjw9DjXZTzV3MwzrrAr9P1MJhSrvWGWqi1eSuyUpnhM"
RECEIVER = "5DAAnrj7VHTznn2AWBemMuyBwZWs6FNFjdyVXUeYum3PTXFy"
GENESIS = "0x2f0555cc76fc2840a25a6ea3b9637146806f1f44b090c175ffde2a7e5ab36c03"
GAMMA_FEE = {
    "gamma_rail": gp.GAMMA_RAIL,
    "amount_gamma_units": 2_250_000_000,
    "service_hotkey": gp.SERVICE_HOTKEY,
    "gamma_netuid": 116,
}
GOOD_FACTS = gp.GammaFacts(
    read_ok=True,
    enabled=True,
    service_set=True,
    deposit_units=5_000_000_000,
    cap_units=None,
    can_sign=True,
)


class TaoPoster:
    def __init__(self):
        self.calls = []
        self.pruned = []
        self.spent = []

    def obtain_extrinsic(self, *, amount_rao, **_kw):
        self.calls.append(amount_rao)
        return {"code": "fee_burn_finalized", "extrinsic_id": "9600200-4"}

    def prune_unspent(self, ext_id):
        self.pruned.append(ext_id)

    def note_spent(self, ext_id):
        self.spent.append(ext_id)


class GammaPosterFake:
    hotkey = HOTKEY

    def __init__(self, result=None, pending=False, raises=None):
        self.result = result or {
            "code": "gamma_spend_finalized",
            "extrinsic_id": "9600300-7",
        }
        self.pending = pending
        self.raises = raises
        self.calls = []
        self.pruned = []
        self.spent = []
        self.chain = None

    def has_pending(self):
        return self.pending

    def obtain_extrinsic(self, **kw):
        self.calls.append(kw)
        if self.raises is not None:
            raise self.raises
        return dict(self.result)

    def prune_unspent(self, ext_id):
        self.pruned.append(ext_id)

    def note_spent(self, ext_id):
        self.spent.append(ext_id)


class FactsChain:
    def __init__(self, facts):
        self.facts = facts
        self.reads = 0

    def read_facts(self, **kw):
        self.reads += 1
        assert kw["service"] == gp.SERVICE_HOTKEY and kw["netuid"] == 116
        return self.facts


def _env(monkeypatch):
    contract = registered("synthetic-linear-field-2d", "1.3")
    ctx = ChainContext("finney", "wss://chain.example", "finney", GENESIS, 116)
    kit = bundle_material_v5()["construction_kit"]
    recipe = ConstructionRecipe.from_dict(
        {
            "schema": "carbon.construction-recipe.v1",
            "challenge": kit,
            "source": {"kind": "graph", "submission_digest": "sha256:" + "a" * 64},
            "procedure": {
                "entrypoint": None,
                "configuration": {},
                "train_use": {"cases": "all"},
                "initial_state": None,
            },
            "output": {
                "format": "carbon.numeric-graph.v1",
                "interface_digest": kit["interface_digest"],
            },
        }
    )

    class DummySigner:
        def __init__(self, _s):
            pass

        def sign(self, _body, *, receiver, nonce_ns):
            return {"x-bittensor-signature": "0x00"}

    monkeypatch.setattr(client, "BittensorMessageSigner", DummySigner)
    return contract, ctx, recipe


def _run(
    tmp_path,
    monkeypatch,
    *,
    tao=None,
    gamma=None,
    chain=None,
    rail="auto",
    intake_extra=None,
    pf_extra=None,
    pf_fee_extra=None,
    fee_status="BURN_REQUIRED",
    credit_id=None,
    unspent_tao=(),
    unspent_gamma=(),
    submit_script=None,
):
    contract, ctx, recipe = _env(monkeypatch)
    fee = {
        "policy_version": "tao-burn-v1",
        "amount_rao": 12_500_000,
        "netuid": 116,
        "challenge_id": "synthetic-linear-field-2d",
        "receiver": RECEIVER,
        "min_block": 9_600_000,
        "remark_version": "carbon.fee.v2",
        "preflight_tool": "construction_preflight",
    }
    facts = {
        "schema": client.PUBLIC_SCHEMA,
        "network": ctx.network,
        "genesis": ctx.genesis_hash,
        "netuid": ctx.netuid,
        "challenge": {"id": "synthetic-linear-field-2d", "version": "1.3"},
        "receiver": RECEIVER,
        "snapshot": {"id": "snap-1"},
        "discovery_path": client.INFO_PATH,
        "path": client.SUBMIT_PATH,
        "tools": [client.SUBMIT_TOOL, client.STATUS_TOOL],
        "served_contracts": [{"level": 0, "digest": contract.digest}],
        "fee": {**fee, **(intake_extra or {})},
        "score_pack": None,
        "qualification": False,
        "reward": False,
    }
    pinned = {
        "contract_digest": contract.digest,
        "rule_digest": "sha256:" + "b" * 64,
        "implementation_digest": "sha256:" + "c" * 64,
        "identities_digest": "sha256:" + "d" * 64,
    }
    submit_calls = []
    script = list(submit_script or [])

    def send(_url, body, _hdrs):
        msg = json.loads(body)
        if msg["tool"] == "construction_preflight":
            return 200, {
                "schema": "carbon.construction.preflight-reply.v1",
                "admissible": True,
                "fee_status": fee_status,
                "credit_id": credit_id,
                "unspent_extrinsics": list(unspent_tao),
                "fee": {**fee, **(pf_fee_extra or {})},
                **(pf_extra or {}),
                **(
                    {"unspent_gamma_spends": list(unspent_gamma)}
                    if unspent_gamma
                    else {}
                ),
            }
        ext = msg["fields"].get("fee_extrinsic") or msg["fields"].get("fee_credit_id")
        submit_calls.append(ext)
        if script:
            status, answer = script.pop(0)
            if status != 202:
                return status, answer
        return 202, {
            "schema": client.RESULT_SCHEMA,
            "kind": "OUTCOME",
            "code": None,
            "pinned": pinned,
            "outcome": {
                "schema": client.OUTCOME_SCHEMA,
                "submission_id": "rtsk_ok",
                "task_id": "rtsk_ok",
                "challenge": {"id": "synthetic-linear-field-2d", "version": "1.3"},
                "state": "ADMITTED",
                "evidence": contract.evidence_label,
                "qualification": False,
                "reward": False,
            },
            "evidence": "DEVELOPMENT",
            "qualification": False,
            "reward": False,
        }

    clock = [1000.0]
    (tmp_path / "camp").mkdir(parents=True, exist_ok=True)
    try:
        client.submit_and_wait(
            "http://127.0.0.1:9080",
            "signer",
            root=tmp_path / "camp",
            epoch=1,
            recipe=recipe,
            contract_digest=contract.digest,
            receiver=RECEIVER,
            context=ctx,
            read=lambda _u: facts,
            send=send,
            clock=lambda: clock[0],
            sleep=lambda dt: clock.__setitem__(0, clock[0] + dt),
            fee_poster=tao,
            gamma_poster=gamma,
            gamma_chain=chain,
            rail=rail,
            wait_s=0,
        )
    except client.DirectConstructionPending as pending:
        assert pending.task_id == "rtsk_ok"
        return None, submit_calls
    except client.DirectIntakeRefusal as refused:
        return refused, submit_calls
    raise AssertionError("expected the submission to be admitted")


OFFER = {
    "intake_extra": GAMMA_FEE,
    "pf_fee_extra": GAMMA_FEE,
    "pf_extra": {"gamma_rail_status": "AVAILABLE"},
}


def test_a_door_without_gamma_terms_is_paid_in_tao_exactly_as_before(
    tmp_path, monkeypatch
):
    tao, gamma = TaoPoster(), GammaPosterFake()
    refused, submits = _run(
        tmp_path, monkeypatch, tao=tao, gamma=gamma, chain=FactsChain(GOOD_FACTS)
    )
    assert refused is None
    assert tao.calls == [12_500_000] and submits == ["9600200-4"]
    assert gamma.calls == []


def test_gamma_is_used_when_the_door_offers_it_and_the_chain_allows(
    tmp_path, monkeypatch
):
    tao, gamma = TaoPoster(), GammaPosterFake()
    chain = FactsChain(GOOD_FACTS)
    refused, submits = _run(
        tmp_path, monkeypatch, tao=tao, gamma=gamma, chain=chain, **OFFER
    )
    assert refused is None
    assert submits == ["9600300-7"] and gamma.spent == ["9600300-7"]
    assert tao.calls == [] and chain.reads == 1
    assert gamma.calls[0]["amount_units"] == 2_250_000_000


@pytest.mark.parametrize("status", ["AVAILABLE", "UNREAD"])
def test_door_status_that_still_accepts_gamma(tmp_path, monkeypatch, status):
    tao, gamma = TaoPoster(), GammaPosterFake()
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        intake_extra=GAMMA_FEE,
        pf_fee_extra=GAMMA_FEE,
        pf_extra={"gamma_rail_status": status},
    )
    assert refused is None and submits == ["9600300-7"] and tao.calls == []


@pytest.mark.parametrize("status", ["OFF", "CHAIN_DISABLED", None, "unknown"])
def test_door_status_that_does_not_accept_gamma_means_tao(
    tmp_path, monkeypatch, status
):
    tao, gamma = TaoPoster(), GammaPosterFake()
    pf_extra = {} if status is None else {"gamma_rail_status": status}
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        intake_extra=GAMMA_FEE,
        pf_fee_extra=GAMMA_FEE,
        pf_extra=pf_extra,
    )
    assert refused is None and submits == ["9600200-4"]
    assert gamma.calls == []


@pytest.mark.parametrize(
    "intake,pf",
    [
        (GAMMA_FEE, None),  # advertised in intake only
        (None, GAMMA_FEE),  # advertised in the preflight reply only
        ({**GAMMA_FEE, "amount_gamma_units": 2_250_000_001}, GAMMA_FEE),
        (GAMMA_FEE, {**GAMMA_FEE, "amount_gamma_units": 2_249_999_999}),
        (GAMMA_FEE, {**GAMMA_FEE, "amount_gamma_units": True}),
        ({**GAMMA_FEE, "service_hotkey": HOTKEY}, GAMMA_FEE),
        (GAMMA_FEE, {**GAMMA_FEE, "service_hotkey": HOTKEY}),
        (GAMMA_FEE, {**GAMMA_FEE, "gamma_netuid": 115}),
        ({**GAMMA_FEE, "gamma_rail": "carbon.fee.gamma.v2"}, GAMMA_FEE),
    ],
)
def test_terms_that_differ_from_the_pins_mean_tao_and_nothing_is_signed(
    tmp_path, monkeypatch, intake, pf
):
    tao, gamma = TaoPoster(), GammaPosterFake()
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        intake_extra=intake,
        pf_fee_extra=pf,
        pf_extra={"gamma_rail_status": "AVAILABLE"},
    )
    assert refused is None and submits == ["9600200-4"] and gamma.calls == []


@pytest.mark.parametrize(
    "facts",
    [
        None,
        gp.GammaFacts(read_ok=False),
        GOOD_FACTS.__class__(**{**GOOD_FACTS.__dict__, "enabled": False}),
        GOOD_FACTS.__class__(**{**GOOD_FACTS.__dict__, "service_set": False}),
        GOOD_FACTS.__class__(**{**GOOD_FACTS.__dict__, "deposit_units": 2_249_999_999}),
        GOOD_FACTS.__class__(**{**GOOD_FACTS.__dict__, "cap_units": 1}),
    ],
)
def test_chain_facts_that_do_not_allow_gamma_mean_tao(tmp_path, monkeypatch, facts):
    tao, gamma = TaoPoster(), GammaPosterFake()
    refused, submits = _run(
        tmp_path, monkeypatch, tao=tao, gamma=gamma, chain=FactsChain(facts), **OFFER
    )
    assert refused is None and submits == ["9600200-4"]
    assert gamma.calls == []


@pytest.mark.parametrize(
    "code",
    [
        "gamma_spend_metadata_mismatch",
        "gamma_spend_rejected",
        "gamma_spend_failed",
        "gamma_spend_chain_unavailable",
        "signer_refused_gamma_spend_disabled",
        "signer_refused_daily_budget_exceeded",
        "signer_not_running",
    ],
)
def test_a_gamma_attempt_that_certainly_sent_nothing_falls_back_to_tao(
    tmp_path, monkeypatch, code
):
    tao = TaoPoster()
    gamma = GammaPosterFake({"code": code, "nothing_sent": True})
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        **OFFER,
    )
    assert refused is None
    assert (
        len(gamma.calls) == 1 and tao.calls == [12_500_000] and submits == ["9600200-4"]
    )


@pytest.mark.parametrize(
    "code",
    [
        "gamma_spend_ambiguous",
        "gamma_spend_not_observed",
        "gamma_spend_in_flight",
        "gamma_spend_pending",
    ],
)
def test_a_spend_that_may_have_been_sent_is_never_followed_by_a_tao_burn(
    tmp_path, monkeypatch, code
):
    tao = TaoPoster()
    gamma = GammaPosterFake({"code": code, "retry_after_s": 12})
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        **OFFER,
    )
    assert refused is not None and refused.code == code
    assert refused.retry == {"retry_after_s": 12}
    assert tao.calls == [] and submits == []


@pytest.mark.parametrize(
    "code",
    [
        "signer_refused_not_confirmed",
        "signer_timeout",
        "signer_refused_gamma_spend_in_flight",
        "signer_refused_gamma_spend_same_block",
    ],
)
def test_a_miner_decline_or_a_retryable_signer_answer_does_not_switch_rail(
    tmp_path, monkeypatch, code
):
    tao = TaoPoster()
    gamma = GammaPosterFake({"code": code, "nothing_sent": True})
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        **OFFER,
    )
    assert refused is not None and refused.code == code
    assert tao.calls == [] and submits == []


def test_a_pending_gamma_spend_blocks_everything_on_every_door(tmp_path, monkeypatch):
    tao = TaoPoster()
    gamma = GammaPosterFake(pending=True)
    chain = FactsChain(GOOD_FACTS)
    refused, _submits = _run(
        tmp_path, monkeypatch, tao=tao, gamma=gamma, chain=chain, **OFFER
    )
    assert refused is not None and refused.code == "gamma_spend_pending"
    assert gamma.calls == [] and tao.calls == [] and chain.reads == 0


def test_rail_tao_never_touches_gamma_even_when_offered(tmp_path, monkeypatch):
    tao, gamma = TaoPoster(), GammaPosterFake()
    chain = FactsChain(GOOD_FACTS)
    refused, submits = _run(
        tmp_path, monkeypatch, tao=tao, gamma=gamma, chain=chain, rail="tao", **OFFER
    )
    assert refused is None and submits == ["9600200-4"]
    assert gamma.calls == [] and chain.reads == 0


def test_rail_gamma_fails_instead_of_falling_back(tmp_path, monkeypatch):
    # a TAO-only door
    tao, gamma = TaoPoster(), GammaPosterFake()
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        rail="gamma",
    )
    assert refused is not None and refused.code == "gamma_spend_not_available"
    assert tao.calls == [] and submits == []
    # a door that offers it, but the chain says no
    disabled = GOOD_FACTS.__class__(**{**GOOD_FACTS.__dict__, "enabled": False})
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(disabled),
        rail="gamma",
        **OFFER,
    )
    assert refused is not None and refused.code == "gamma_spend_not_available"
    # a spend that sent nothing
    gamma2 = GammaPosterFake({"code": "gamma_spend_rejected", "nothing_sent": True})
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma2,
        chain=FactsChain(GOOD_FACTS),
        rail="gamma",
        **OFFER,
    )
    assert refused is not None and refused.code == "gamma_spend_rejected"
    assert tao.calls == []


def test_an_unknown_rail_is_refused(tmp_path, monkeypatch):
    refused, _ = _run(tmp_path, monkeypatch, tao=TaoPoster(), rail="both")
    assert refused is not None and refused.code == "fee_fields_invalid"


def test_credit_comes_first_then_the_doors_unspent_gamma_then_tao_receipts(
    tmp_path, monkeypatch
):
    tao, gamma = TaoPoster(), GammaPosterFake()
    chain = FactsChain(GOOD_FACTS)
    # a retry credit beats everything
    refused, submits = _run(
        tmp_path / "a",
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=chain,
        fee_status="CREDIT_AVAILABLE",
        credit_id="cr_1",
        unspent_gamma=["9600100-1"],
        **OFFER,
    )
    assert refused is None and submits == ["cr_1"]
    # then an unspent Gamma spend of this hotkey: no new payment on any rail
    refused, submits = _run(
        tmp_path / "b",
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=chain,
        unspent_gamma=["9600100-1"],
        unspent_tao=["9600050-1"],
        **OFFER,
    )
    assert refused is None and submits == ["9600100-1"]
    assert tao.calls == [] and gamma.calls == [] and chain.reads == 0


def test_a_stale_gamma_receipt_is_pruned_and_a_fresh_spend_is_made(
    tmp_path, monkeypatch
):
    class ReusedThenFresh(GammaPosterFake):
        def obtain_extrinsic(self, **kw):
            self.calls.append(kw)
            if len(self.calls) == 1:
                return {
                    "code": "gamma_spend_reused_unspent",
                    "extrinsic_id": "9600050-1",
                }
            return {"code": "gamma_spend_finalized", "extrinsic_id": "9600300-7"}

    gamma = ReusedThenFresh()
    tao = TaoPoster()
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        submit_script=[(409, {"refused": "gamma_spend_already_claimed"})],
        **OFFER,
    )
    assert refused is None
    assert gamma.pruned == ["9600050-1"] and gamma.spent == ["9600300-7"]
    assert submits == ["9600050-1", "9600300-7"] and tao.calls == []


def test_a_freshly_spent_receipt_waits_out_not_finalized_and_is_never_pruned(
    tmp_path, monkeypatch
):
    gamma = GammaPosterFake()
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=TaoPoster(),
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        submit_script=[
            (409, {"refused": "gamma_spend_not_finalized"}),
            (409, {"refused": "gamma_spend_not_finalized"}),
        ],
        **OFFER,
    )
    assert refused is None and submits == ["9600300-7"] * 3
    assert gamma.pruned == [] and gamma.calls and len(gamma.calls) == 1


def test_the_pending_guard_blocks_a_tao_burn_while_a_spend_is_pending(
    tmp_path, monkeypatch
):
    from carbon.chain import external_signer

    class FakeExternal:
        ss58_address = HOTKEY

    monkeypatch.setattr(external_signer, "ExternalSigner", FakeExternal)
    monkeypatch.setenv(gp.DEFAULT_POSTER_DIR_ENV, str(tmp_path / "gamma"))
    ctx = ChainContext("finney", "wss://chain.example", "finney", GENESIS, 116)
    # no record: the guard is quiet
    client._gamma_pending_guard(FakeExternal(), ctx)
    poster = gp.GammaPoster(
        hotkey=HOTKEY, service=gp.SERVICE_HOTKEY, netuid=116, chain=None, sign=None
    )
    poster._write(state="AMBIGUOUS")
    with pytest.raises(client.DirectIntakeRefusal) as refused:
        client._gamma_pending_guard(FakeExternal(), ctx)
    assert refused.value.code == "gamma_spend_pending"
    # a settled record releases it
    poster._write(state="SPENT")
    client._gamma_pending_guard(FakeExternal(), ctx)
    # another network is not this rail's business
    poster._write(state="AMBIGUOUS")
    client._gamma_pending_guard(FakeExternal(), SimpleNamespace(netuid=567))
    # nor is a non-external signer (a test double or a kit with its own poster)
    client._gamma_pending_guard("signer", ctx)


def test_the_tao_path_checks_the_guard_before_it_burns(tmp_path, monkeypatch):
    from carbon.chain import external_signer

    class FakeExternal:
        ss58_address = HOTKEY

    monkeypatch.setattr(external_signer, "ExternalSigner", FakeExternal)
    monkeypatch.setenv(gp.DEFAULT_POSTER_DIR_ENV, str(tmp_path / "gamma"))
    gp.GammaPoster(
        hotkey=HOTKEY, service=gp.SERVICE_HOTKEY, netuid=116, chain=None, sign=None
    )._write(state="BROADCAST")
    tao = TaoPoster()
    refused, submits = _run_with_signer(tmp_path, monkeypatch, FakeExternal(), tao)
    assert refused is not None and refused.code == "gamma_spend_pending"
    assert tao.calls == [] and submits == []


def _run_with_signer(tmp_path, monkeypatch, signer, tao):
    contract, ctx, recipe = _env(monkeypatch)
    facts = {
        "schema": client.PUBLIC_SCHEMA,
        "network": ctx.network,
        "genesis": ctx.genesis_hash,
        "netuid": ctx.netuid,
        "challenge": {"id": "synthetic-linear-field-2d", "version": "1.3"},
        "receiver": RECEIVER,
        "snapshot": {"id": "snap-1"},
        "discovery_path": client.INFO_PATH,
        "path": client.SUBMIT_PATH,
        "tools": [client.SUBMIT_TOOL, client.STATUS_TOOL],
        "served_contracts": [{"level": 0, "digest": contract.digest}],
        "fee": {
            "policy_version": "tao-burn-v1",
            "amount_rao": 12_500_000,
            "netuid": 116,
            "challenge_id": "synthetic-linear-field-2d",
            "receiver": RECEIVER,
            "min_block": 9_600_000,
            "remark_version": "carbon.fee.v2",
            "preflight_tool": "construction_preflight",
        },
        "score_pack": None,
        "qualification": False,
        "reward": False,
    }
    submits = []
    (tmp_path / "camp2").mkdir(parents=True, exist_ok=True)

    def send(_url, body, _hdrs):
        msg = json.loads(body)
        if msg["tool"] == "construction_preflight":
            return 200, {
                "schema": "carbon.construction.preflight-reply.v1",
                "admissible": True,
                "fee_status": "BURN_REQUIRED",
                "credit_id": None,
                "unspent_extrinsics": [],
                "fee": facts["fee"],
            }
        submits.append(msg["fields"].get("fee_extrinsic"))
        return 500, {"refused": "unexpected"}

    try:
        client.submit_and_wait(
            "http://127.0.0.1:9080",
            signer,
            root=tmp_path / "camp2",
            epoch=1,
            recipe=recipe,
            contract_digest=contract.digest,
            receiver=RECEIVER,
            context=ctx,
            read=lambda _u: facts,
            send=send,
            fee_poster=tao,
            wait_s=0,
        )
    except client.DirectIntakeRefusal as refused:
        return refused, submits
    raise AssertionError("expected a refusal")


def test_a_no_tao_hotkey_pays_in_gamma(tmp_path, monkeypatch):
    nobody = GOOD_FACTS.__class__(**{**GOOD_FACTS.__dict__, "can_sign": False})
    tao, gamma = TaoPoster(), GammaPosterFake()
    refused, submits = _run(
        tmp_path, monkeypatch, tao=tao, gamma=gamma, chain=FactsChain(nobody), **OFFER
    )
    assert refused is None and submits == ["9600300-7"] and tao.calls == []


# ---------------------------------------------------------------------------------------------------------------
# Gamma only: the TAO burn rail is retired at block 9,829,320 (about 15:00 UTC on 29 Dec 2026). A door that says so
# (``gamma_only`` true in its intake facts or its preflight reply) is paid in Gamma and nothing else.
# ---------------------------------------------------------------------------------------------------------------

GAMMA_ONLY_OFFER = {
    "intake_extra": {**GAMMA_FEE, "gamma_only": True},
    "pf_fee_extra": {**GAMMA_FEE, "gamma_only": True},
    "pf_extra": {"gamma_rail_status": "AVAILABLE"},
}


def test_gamma_only_door_is_paid_in_gamma_and_never_in_tao(tmp_path, monkeypatch):
    tao, gamma = TaoPoster(), GammaPosterFake()
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        **GAMMA_ONLY_OFFER,
    )
    assert refused is None and submits == ["9600300-7"]
    assert tao.calls == [] and len(gamma.calls) == 1


@pytest.mark.parametrize(
    "intake,pf",
    [
        ({**GAMMA_FEE, "gamma_only": True}, GAMMA_FEE),  # said in the intake facts only
        (
            GAMMA_FEE,
            {**GAMMA_FEE, "gamma_only": True},
        ),  # said in the preflight reply only
    ],
)
def test_gamma_only_said_in_either_document_counts(tmp_path, monkeypatch, intake, pf):
    tao, gamma = TaoPoster(), GammaPosterFake()
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        intake_extra=intake,
        pf_fee_extra=pf,
        pf_extra={"gamma_rail_status": "AVAILABLE"},
    )
    assert refused is None and submits == ["9600300-7"] and tao.calls == []


@pytest.mark.parametrize("value", ["true", 1, "yes", None, False])
def test_only_a_literal_true_makes_a_door_gamma_only(tmp_path, monkeypatch, value):
    tao = TaoPoster()
    gamma = GammaPosterFake({"code": "gamma_spend_rejected", "nothing_sent": True})
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        intake_extra={**GAMMA_FEE, "gamma_only": value},
        pf_fee_extra={**GAMMA_FEE, "gamma_only": value},
        pf_extra={"gamma_rail_status": "AVAILABLE"},
    )
    # Dual-Rail behaviour is unchanged: a Gamma attempt that sent nothing falls back to the TAO burn.
    assert refused is None and submits == ["9600200-4"] and tao.calls == [12_500_000]


@pytest.mark.parametrize("rail", ["auto", "gamma"])
def test_gamma_only_refuses_a_tao_fallback_after_a_gamma_attempt_that_sent_nothing(
    tmp_path, monkeypatch, rail
):
    tao = TaoPoster()
    gamma = GammaPosterFake({"code": "gamma_spend_rejected", "nothing_sent": True})
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        rail=rail,
        **GAMMA_ONLY_OFFER,
    )
    assert refused is not None and refused.code == "gamma_spend_rejected"
    assert tao.calls == [] and submits == []


@pytest.mark.parametrize(
    "where",
    ["intake", "preflight", "both"],
)
def test_gamma_only_refuses_rail_tao_and_signs_and_sends_no_payment(
    tmp_path, monkeypatch, where
):
    tao, gamma = TaoPoster(), GammaPosterFake()
    only = {**GAMMA_FEE, "gamma_only": True}
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        rail="tao",
        intake_extra=only if where in ("intake", "both") else GAMMA_FEE,
        pf_fee_extra=only if where in ("preflight", "both") else GAMMA_FEE,
        pf_extra={"gamma_rail_status": "AVAILABLE"},
    )
    assert refused is not None and refused.code == "tao_burn_rail_retired"
    assert tao.calls == [] and gamma.calls == [] and submits == []


def test_gamma_only_with_a_short_deposit_says_gamma_deposit_required(
    tmp_path, monkeypatch
):
    short = GOOD_FACTS.__class__(
        **{**GOOD_FACTS.__dict__, "deposit_units": 2_249_999_999}
    )
    tao, gamma = TaoPoster(), GammaPosterFake()
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(short),
        **GAMMA_ONLY_OFFER,
    )
    assert refused is not None and refused.code == "gamma_deposit_required"
    assert tao.calls == [] and gamma.calls == [] and submits == []


@pytest.mark.parametrize("status", ["OFF", "CHAIN_DISABLED", None])
def test_gamma_only_with_a_door_that_does_not_accept_gamma_never_means_tao(
    tmp_path, monkeypatch, status
):
    tao, gamma = TaoPoster(), GammaPosterFake()
    pf_extra = {} if status is None else {"gamma_rail_status": status}
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        intake_extra={**GAMMA_FEE, "gamma_only": True},
        pf_fee_extra={**GAMMA_FEE, "gamma_only": True},
        pf_extra=pf_extra,
    )
    assert refused is not None and refused.code == "gamma_spend_not_available"
    assert tao.calls == [] and gamma.calls == [] and submits == []


@pytest.mark.parametrize(
    "facts",
    [
        None,
        gp.GammaFacts(read_ok=False),
        GOOD_FACTS.__class__(**{**GOOD_FACTS.__dict__, "enabled": False}),
        GOOD_FACTS.__class__(**{**GOOD_FACTS.__dict__, "cap_units": 1}),
    ],
)
def test_gamma_only_with_chain_facts_that_do_not_allow_gamma_never_means_tao(
    tmp_path, monkeypatch, facts
):
    tao, gamma = TaoPoster(), GammaPosterFake()
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(facts),
        **GAMMA_ONLY_OFFER,
    )
    assert refused is not None and refused.code == "gamma_spend_not_available"
    assert tao.calls == [] and gamma.calls == [] and submits == []


def test_gamma_only_door_that_does_not_advertise_the_pinned_gamma_terms_never_means_tao(
    tmp_path, monkeypatch
):
    tao, gamma = TaoPoster(), GammaPosterFake()
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        intake_extra={"gamma_only": True},
        pf_fee_extra={"gamma_only": True},
        pf_extra={"gamma_rail_status": "AVAILABLE"},
    )
    assert refused is not None and refused.code == "gamma_spend_not_available"
    assert tao.calls == [] and gamma.calls == [] and submits == []


def test_gamma_only_still_uses_a_credit_the_doors_unspent_gamma_and_an_unspent_pre_cutoff_burn(
    tmp_path, monkeypatch
):
    # 1. a retry credit
    tao, gamma = TaoPoster(), GammaPosterFake()
    refused, submits = _run(
        tmp_path / "a",
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        fee_status="CREDIT_AVAILABLE",
        credit_id="cr_1",
        **GAMMA_ONLY_OFFER,
    )
    assert refused is None and submits == ["cr_1"]
    assert tao.calls == [] and gamma.calls == []
    # 2. the door's own unspent Gamma spend
    tao, gamma = TaoPoster(), GammaPosterFake()
    refused, submits = _run(
        tmp_path / "b",
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        unspent_gamma=("9600111-3",),
        **GAMMA_ONLY_OFFER,
    )
    assert refused is None and submits == ["9600111-3"]
    assert tao.calls == [] and gamma.calls == []
    # 3. a TAO burn finalized before the cutoff and still unspent: reused, nothing new is signed or paid
    tao, gamma = TaoPoster(), GammaPosterFake()
    refused, submits = _run(
        tmp_path / "c",
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        unspent_tao=("9600100-2",),
        **GAMMA_ONLY_OFFER,
    )
    assert refused is None and submits == ["9600100-2"]
    assert tao.calls == [] and gamma.calls == []


def test_gamma_only_builds_no_fee_poster_for_an_external_signer(tmp_path, monkeypatch):
    """With no injected posters a Gamma-only door never reaches the FeePoster construction: a TAO poster class that
    explodes when built is never built."""
    from carbon.chain import fee_poster as fee_poster_module

    def explode(*_a, **_k):
        raise AssertionError("a FeePoster was built on a Gamma-only door")

    monkeypatch.setattr(fee_poster_module, "FeePoster", explode)
    gamma = GammaPosterFake({"code": "gamma_spend_rejected", "nothing_sent": True})
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=None,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        **GAMMA_ONLY_OFFER,
    )
    assert refused is not None and refused.code == "gamma_spend_rejected"
    assert submits == []


def test_gamma_only_door_may_advertise_a_placeholder_tao_amount_and_the_sunset_block(
    tmp_path, monkeypatch
):
    only = {
        **GAMMA_FEE,
        "gamma_only": True,
        "amount_rao": 1,
        "tao_burn_sunset_block": 9_829_320,
    }
    tao, gamma = TaoPoster(), GammaPosterFake()
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        intake_extra=only,
        pf_fee_extra=only,
        pf_extra={"gamma_rail_status": "AVAILABLE"},
    )
    assert refused is None and submits == ["9600300-7"]
    assert tao.calls == [] and len(gamma.calls) == 1


def test_an_armed_sunset_block_alone_changes_nothing_before_the_cutoff(
    tmp_path, monkeypatch
):
    armed = {**GAMMA_FEE, "tao_burn_sunset_block": 9_829_320}
    tao, gamma = TaoPoster(), GammaPosterFake()
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        rail="tao",
        intake_extra=armed,
        pf_fee_extra=armed,
        pf_extra={"gamma_rail_status": "AVAILABLE"},
    )
    # Dual-Rail is unchanged until the door says gamma_only: --rail tao still pays the TAO burn.
    assert refused is None and submits == ["9600200-4"] and tao.calls == [12_500_000]
    assert gamma.calls == []


# Tolerance: the door sends ``gamma_only`` inside ``fee``, but the client also accepts a literal
# ``true`` at the top level of the preflight reply; either place counts, nothing else does.
REPLY_GAMMA_ONLY = {
    "intake_extra": {**GAMMA_FEE, "tao_burn_sunset_block": 9_829_320},
    "pf_fee_extra": {**GAMMA_FEE, "tao_burn_sunset_block": 9_829_320},
    "pf_extra": {"gamma_rail_status": "AVAILABLE", "gamma_only": True},
}


def test_gamma_only_at_the_top_of_the_preflight_reply_is_paid_in_gamma(
    tmp_path, monkeypatch
):
    tao, gamma = TaoPoster(), GammaPosterFake()
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        **REPLY_GAMMA_ONLY,
    )
    assert refused is None and submits == ["9600300-7"]
    assert tao.calls == [] and len(gamma.calls) == 1


def test_gamma_only_at_the_top_of_the_preflight_reply_refuses_rail_tao(
    tmp_path, monkeypatch
):
    tao, gamma = TaoPoster(), GammaPosterFake()
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        rail="tao",
        **REPLY_GAMMA_ONLY,
    )
    assert refused is not None and refused.code == "tao_burn_rail_retired"
    assert tao.calls == [] and gamma.calls == [] and submits == []


def test_gamma_only_at_the_top_of_the_preflight_reply_never_falls_back_to_tao(
    tmp_path, monkeypatch
):
    tao = TaoPoster()
    gamma = GammaPosterFake({"code": "gamma_spend_rejected", "nothing_sent": True})
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        **REPLY_GAMMA_ONLY,
    )
    assert refused is not None and refused.code == "gamma_spend_rejected"
    assert tao.calls == [] and submits == []


def test_gamma_only_at_the_top_of_the_preflight_reply_reuses_an_unspent_tao_burn(
    tmp_path, monkeypatch
):
    tao, gamma = TaoPoster(), GammaPosterFake()
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        unspent_tao=("9600100-2",),
        **REPLY_GAMMA_ONLY,
    )
    assert refused is None and submits == ["9600100-2"]
    assert tao.calls == [] and gamma.calls == []


@pytest.mark.parametrize("value", ["true", 1, None, False])
def test_only_a_literal_true_at_the_top_of_the_reply_counts(
    tmp_path, monkeypatch, value
):
    tao = TaoPoster()
    gamma = GammaPosterFake({"code": "gamma_spend_rejected", "nothing_sent": True})
    refused, submits = _run(
        tmp_path,
        monkeypatch,
        tao=tao,
        gamma=gamma,
        chain=FactsChain(GOOD_FACTS),
        intake_extra=GAMMA_FEE,
        pf_fee_extra=GAMMA_FEE,
        pf_extra={"gamma_rail_status": "AVAILABLE", "gamma_only": value},
    )
    assert refused is None and submits == ["9600200-4"] and tao.calls == [12_500_000]


def _intake_facts_for(contract, ctx):
    return {
        "schema": client.PUBLIC_SCHEMA,
        "network": ctx.network,
        "genesis": ctx.genesis_hash,
        "netuid": ctx.netuid,
        "challenge": {"id": "synthetic-linear-field-2d", "version": "1.3"},
        "receiver": RECEIVER,
        "snapshot": {"id": "snap-1"},
        "discovery_path": client.INFO_PATH,
        "path": client.SUBMIT_PATH,
        "tools": [client.SUBMIT_TOOL, client.STATUS_TOOL],
        "served_contracts": [{"level": 0, "digest": contract.digest}],
        "fee": {
            "policy_version": "tao-burn-v1",
            "amount_rao": 12_500_000,
            "netuid": 116,
            "challenge_id": "synthetic-linear-field-2d",
            "receiver": RECEIVER,
            "min_block": 9_600_000,
            "remark_version": "carbon.fee.v2",
            "preflight_tool": "construction_preflight",
            "tao_burn_sunset_block": 9_829_320,
            **GAMMA_FEE,
        },
        "score_pack": None,
        "qualification": False,
        "reward": False,
    }


@pytest.mark.parametrize(
    "status,code",
    [
        (402, "gamma_deposit_required"),
    ],
)
def test_the_doors_gamma_only_preflight_refusals_reach_the_miner_by_code(
    tmp_path, monkeypatch, status, code
):
    """The door answers these non-200 with ``refused`` = the code: the client stops with that code, pays nothing."""
    contract, ctx, recipe = _env(monkeypatch)
    facts = _intake_facts_for(contract, ctx)
    tao, gamma = TaoPoster(), GammaPosterFake()
    sent = []

    def send(_url, body, _hdrs):
        sent.append(json.loads(body)["tool"])
        return status, {"refused": code, "fee": facts["fee"], "retry_after_s": 60}

    (tmp_path / "camp").mkdir(parents=True, exist_ok=True)
    with pytest.raises(client.DirectIntakeRefusal) as refused:
        client.submit_and_wait(
            "http://127.0.0.1:9080",
            "signer",
            root=tmp_path / "camp",
            epoch=1,
            recipe=recipe,
            contract_digest=contract.digest,
            receiver=RECEIVER,
            context=ctx,
            read=lambda _u: facts,
            send=send,
            fee_poster=tao,
            gamma_poster=gamma,
            gamma_chain=FactsChain(GOOD_FACTS),
            wait_s=0,
        )
    assert refused.value.code == code
    assert sent == ["construction_preflight"]
    assert tao.calls == [] and gamma.calls == []
