"""Submission fee refusals reach the miner with their own words (PR 1437 fix: CI KEYS, H16, refusal coverage).

Every closed fee code a validator, the miner's fee poster, the miner's own submit client, the miner's signer or the
door probe produces is named here once, tied to its producer, and has its own next step in the one catalog
(`supervisor.NEXT_ACTIONS`, which the MCP door and miner_lookup read), never the generic fallback. A signer's
submission-burn refusal is the closed code ``signer_refused_`` + the refusal in lower case, never ``signer_refused:X``
and never the bare name, whose words are the commitment refusal's.
"""

from __future__ import annotations

import ast
import inspect
from types import SimpleNamespace

import pytest

from carbon.chain import external_signer
from carbon.chain.fee_poster import FeePostCode
from carbon.challenge_validator import submission_fee as fee
from carbon.development_session import direct_submission as ds
from scripts.dev.miner_launchpad import door_probe as dp
from scripts.dev.miner_launchpad import supervisor

#: What the validator answers a fee-carrying submission with (`submission_fee` closed codes).
VALIDATOR = {
    "fee_required": fee.FEE_REQUIRED,
    "fee_fields_invalid": fee.FEE_FIELDS_INVALID,
    "fee_extrinsic_malformed": fee.FEE_EXTRINSIC_MALFORMED,
    "fee_not_finalized": fee.FEE_NOT_FINALIZED,
    "fee_extrinsic_expired": fee.FEE_TOO_OLD,
    "fee_before_policy_min_block": fee.FEE_BEFORE_MIN_BLOCK,
    "fee_burn_not_found": fee.FEE_NOT_FOUND,
    "fee_hotkey_mismatch": fee.FEE_HOTKEY_MISMATCH,
    "fee_challenge_mismatch": fee.FEE_CHALLENGE_MISMATCH,
    "fee_amount_insufficient": fee.FEE_INSUFFICIENT,
    "fee_already_spent": fee.FEE_ALREADY_SPENT,
    "fee_credit_invalid": fee.FEE_CREDIT_INVALID,
    "fee_credit_not_found": fee.FEE_CREDIT_NOT_FOUND,
    "fee_credit_already_spent": fee.FEE_CREDIT_ALREADY_SPENT,
    "fee_policy_unavailable": fee.FEE_POLICY_UNAVAILABLE,
    "fee_verifier_unavailable": fee.FEE_VERIFIER_UNAVAILABLE,
}
#: What the miner's fee poster ends a burn attempt with (`FeePostCode`, other than its two success codes).
POSTER = {
    "fee_burn_bad_request": FeePostCode.BAD_REQUEST,
    "fee_burn_chain_unavailable": FeePostCode.CHAIN_UNAVAILABLE,
    "fee_burn_tx_fee_unknown": FeePostCode.FEE_UNKNOWN,
    "fee_burn_tx_fee_over_ceiling": FeePostCode.FEE_OVER_CEILING,
    "fee_burn_call_mismatch": FeePostCode.CALL_MISMATCH,
    "fee_burn_signature_invalid": FeePostCode.SIGNATURE_INVALID,
    "fee_burn_in_flight": FeePostCode.IN_FLIGHT,
    "fee_burn_ambiguous": FeePostCode.AMBIGUOUS,
    "fee_burn_failed": FeePostCode.FAILED,
    "fee_burn_not_observed": FeePostCode.NOT_OBSERVED,
}
#: What the miner's own submit client refuses with (`direct_submission` literals).
CLIENT = (
    "fee_poster_required",
    "fee_preflight_unavailable",
    "fee_preflight_reply_invalid",
    "fee_not_required_by_door",
    # Gamma only (the TAO burn rail ends at block 9,829,320): refused by the client before it signs or sends a payment.
    "tao_burn_rail_retired",
    "gamma_deposit_required",
)
#: The miner's signer refusing a submission burn: closed code -> the signer's refusal name.
SIGNER = {
    "signer_refused_malformed_request": "MALFORMED_REQUEST",
    "signer_refused_fee_burn_disabled": "FEE_BURN_DISABLED",
    "signer_refused_not_a_fee_burn": "NOT_A_FEE_BURN",
    "signer_refused_bad_challenge": "BAD_CHALLENGE",
    "signer_refused_bad_receiver": "BAD_RECEIVER",
    "signer_refused_bad_amount": "BAD_AMOUNT",
    "signer_refused_amount_over_max": "AMOUNT_OVER_MAX",
    "signer_refused_wrong_netuid": "WRONG_NETUID",
    "signer_refused_wrong_network": "WRONG_NETWORK",
    "signer_refused_nonzero_tip": "NONZERO_TIP",
    "signer_refused_immortal_era": "IMMORTAL_ERA",
    "signer_refused_era_too_long": "ERA_TOO_LONG",
    "signer_refused_payload_mismatch": "PAYLOAD_MISMATCH",
    "signer_refused_fee_unknown": "FEE_UNKNOWN",
    "signer_refused_fee_over_ceiling": "FEE_OVER_CEILING",
    "signer_refused_daily_budget_exceeded": "DAILY_BUDGET_EXCEEDED",
    "signer_refused_stale_chain_context": "STALE_CHAIN_CONTEXT",
    "signer_refused_fee_burn_in_flight": "FEE_BURN_IN_FLIGHT",
    "signer_refused_not_confirmed": "NOT_CONFIRMED",
    "signer_refused_ledger_unavailable": "LEDGER_UNAVAILABLE",
}


#: The Gamma spend rail (Dual-Rail fee): its poster codes (`GammaPostCode`, bar the two success codes), the door's
#: Gamma receipt refusals, and the signer's Gamma refusals that do not share a name with a burn refusal.
GAMMA_SIGNER_ONLY = {
    "signer_refused_gamma_spend_disabled": "GAMMA_SPEND_DISABLED",
    "signer_refused_not_a_gamma_spend": "NOT_A_GAMMA_SPEND",
    "signer_refused_bad_service": "BAD_SERVICE",
    "signer_refused_gamma_spend_in_flight": "GAMMA_SPEND_IN_FLIGHT",
    "signer_refused_gamma_spend_same_block": "GAMMA_SPEND_SAME_BLOCK",
}
GAMMA_DOOR = (
    "gamma_spend_not_finalized",
    "gamma_spend_already_claimed",
    "gamma_spend_hotkey_mismatch",
    "gamma_spend_wrong_service",
    "gamma_spend_amount_short",
    "fee_id_ambiguous",
)


def _has_own_words(code):
    assert code in supervisor.NEXT_ACTIONS, code
    assert supervisor.next_action(code) == supervisor.NEXT_ACTIONS[code]
    assert supervisor.FALLBACK_ACTION not in supervisor.NEXT_ACTIONS[code]
    # a closed code is kept, never folded into operation_refused
    assert supervisor.refusal(code)["code"] == code


@pytest.mark.parametrize("code", sorted({**VALIDATOR, **POSTER}))
def test_each_validator_and_poster_fee_code_has_its_own_words(code):
    assert {**VALIDATOR, **POSTER}[code] == code
    _has_own_words(code)


def test_the_poster_codes_named_here_are_every_one_it_can_fail_with():
    done = {FeePostCode.BURNED.value, FeePostCode.REUSED_UNSPENT.value}
    assert {c.value for c in FeePostCode} - done == set(POSTER)


def test_invalid_fee_facts_are_refused_by_name_and_have_words():
    with pytest.raises(ds.DirectIntakeRefusal) as refused:
        ds._validate_fee_facts(
            {"fee": {"policy_version": ""}},
            SimpleNamespace(netuid=567),
            SimpleNamespace(challenge_id="f08-ribbed-bracket"),
        )
    assert refused.value.code == "fee_facts_invalid"
    _has_own_words("fee_facts_invalid")


@pytest.mark.parametrize("code", CLIENT)
def test_each_client_fee_refusal_is_raised_by_name_in_the_submit_client(code):
    """Named by its producer (a literal the submit client raises or defaults to); the flow itself is exercised by the
    PR's own red-team tests."""
    named = {
        node.value
        for node in ast.walk(ast.parse(inspect.getsource(ds)))
        if isinstance(node, ast.Constant) and type(node.value) is str
    }
    assert code in named
    _has_own_words(code)


def test_every_signer_burn_refusal_has_one_closed_code_with_its_own_words():
    assert set(SIGNER.values()) == external_signer.FEE_BURN_REFUSALS
    for code, refusal in SIGNER.items():
        assert code == "signer_refused_" + refusal.lower()
        _has_own_words(code)
        # the bare name is the commitment refusal's (or none): never a burn's words
        assert "burn" not in supervisor.NEXT_ACTIONS.get(refusal, "")


def test_the_door_probe_never_spends_on_a_paid_door():
    outcome = dp.r13_resubmit(
        None,
        None,
        recipe=None,
        contract_digest=None,
        receiver=None,
        context=None,
        facts_before={"fee": {"amount_rao": 1}},
        root=None,
        send=None,
    )
    assert outcome == {"outcome": "refused", "code": "door_probe_refuses_paid_door"}
    _has_own_words("door_probe_refuses_paid_door")


def test_fee_words_state_only_the_owner_values():
    """Price and cap 0.025 TAO (owner fee values, 28 Nov 2026); no other amount or lookback is stated."""
    for code, text in supervisor.NEXT_ACTIONS.items():
        if code.startswith(("fee_", "signer_refused_")):
            for unset in ("0.10", "1.0 TAO", "~72"):
                assert unset not in text, code


def test_every_gamma_poster_code_has_its_own_words():
    from carbon.chain.gamma_poster import GammaPostCode

    done = {GammaPostCode.SPENT.value, GammaPostCode.REUSED_UNSPENT.value}
    for code in {c.value for c in GammaPostCode} - done:
        _has_own_words(code)


@pytest.mark.parametrize("code", GAMMA_DOOR)
def test_the_doors_gamma_receipt_refusals_have_their_own_words(code):
    _has_own_words(code)
    if code == "gamma_spend_already_claimed":
        assert code in ds.STALE_BURN_REFUSALS


def test_every_gamma_signer_refusal_has_closed_words():
    refusals = external_signer.GAMMA_SPEND_REFUSALS
    shared = set(SIGNER.values())
    assert set(GAMMA_SIGNER_ONLY.values()) == refusals - shared
    for code, refusal in GAMMA_SIGNER_ONLY.items():
        assert code == "signer_refused_" + refusal.lower()
        _has_own_words(code)
    # a refusal the two rails share is worded for both
    for refusal in refusals & shared:
        _has_own_words("signer_refused_" + refusal.lower())
    for code in (
        "signer_refused_not_confirmed",
        "signer_refused_daily_budget_exceeded",
    ):
        assert (
            "Gamma" in supervisor.NEXT_ACTIONS[code]
            or "--max-daily-gamma" in supervisor.NEXT_ACTIONS[code]
        )
