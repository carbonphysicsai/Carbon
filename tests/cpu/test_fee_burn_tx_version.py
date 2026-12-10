"""The fee signer's transaction_version pin (miner-x 15459, Lead 15460, 29 Nov 2026; moved to 3 on 10 Dec 2026).

The signer pinned transaction_version 1 while both chains ran 2 (29 Nov), then 2 while both ran 3 (spec 501), so
every fee burn was refused PAYLOAD_MISMATCH. Re-read 2026-12-10 by state_getRuntimeVersion: Finney #9694360 and
Testnet, spec 501, tx 3. Earlier: spec 497, tx 2 (29 Nov 2026).

Claims: both networks pin the read value; a request built for that value passes the signer's check; any other
transaction_version is PAYLOAD_MISMATCH; a record without its runtime pins refuses to load (no typed fallback).
"""

from __future__ import annotations

import copy

import pytest

from carbon_miner_signer import fee_burn as fb
from tests.cpu.test_miner_signer_fee_burn import (
    LIVE_MEASURED_HOTKEY,
    RECEIVER_ALICE,
    _unsigned_and_payload,
)

#: The live read above (both chains).
READ_SPEC, READ_TX = 501, 3
NETUIDS = {"finney": 116, "testnet": 567}


def _request(network, transaction_version):
    policy = fb.load_fee_burn_policy(network)
    unsigned, _, _, _ = _unsigned_and_payload(
        policy, LIVE_MEASURED_HOTKEY, transaction_version=transaction_version
    )
    return policy, {
        "protocol": "carbon.miner-signer.v1",
        "op": "fee_burn",
        "netuid": NETUIDS[network],
        "challenge_id": "electric-motor-magnetics",
        "receiver": RECEIVER_ALICE,
        "amount_rao": 25_000_000,
        "limit_price_rao": None,
        "unsigned": unsigned,
        "fee": {"partial_fee_rao": 150_000, "deposit_rao": 0},
    }


@pytest.mark.parametrize("network", sorted(NETUIDS))
def test_both_networks_pin_the_read_runtime(network):
    policy = fb.load_fee_burn_policy(network)
    assert policy.transaction_version == READ_TX
    assert policy.min_spec_version == READ_SPEC


@pytest.mark.parametrize("network", sorted(NETUIDS))
def test_a_request_at_the_read_version_passes_the_check(network):
    policy, request = _request(network, READ_TX)
    checked = fb.check_request(policy, LIVE_MEASURED_HOTKEY, request)
    assert checked["amount_rao"] == 25_000_000 and len(checked["confirm_code"]) == 8


@pytest.mark.parametrize("network", sorted(NETUIDS))
@pytest.mark.parametrize("other", [1, 2, 4])
def test_any_other_version_is_a_payload_mismatch(network, other):
    policy, request = _request(network, other)
    with pytest.raises(fb.FeeBurnRefused) as refused:
        fb.check_request(policy, LIVE_MEASURED_HOTKEY, request)
    assert refused.value.refusal == fb.FeeBurnRefusal.PAYLOAD_MISMATCH


@pytest.mark.parametrize("missing", ["transaction_version", "min_spec_version"])
def test_a_record_without_its_runtime_pin_refuses_to_load(missing):
    record = copy.deepcopy(fb.DEFAULT_RECORD)
    del record["runtime"][missing]
    with pytest.raises(ValueError, match="invalid runtime version pins"):
        fb.load_fee_burn_policy("finney", record=record)
