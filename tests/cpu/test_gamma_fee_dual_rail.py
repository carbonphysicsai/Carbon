"""Dual-Rail Gamma fee (owner DUAL-RAIL-GAMMA-FEES-12-DOORS-SIGNER): real Finney ``spend_gamma`` decode, the
separate arming file, additive shared-ledger migration, one claim space across doors and rails, and preflight wire.

The two Finney blocks under ``tests/fixtures/gamma`` hold real ``spend_gamma`` extrinsics (netuids 24 and 51, read
from public chain RPC); their GammaSpent records below are the event fields those blocks emitted.
"""

from __future__ import annotations

import concurrent.futures
import json
import os
import sqlite3
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from carbon.chain import gamma_spends as gs
from carbon.chain.fee_burns import _encode_ss58_42
from carbon.challenge_validator import gamma_fee as gf
from carbon.challenge_validator import submission_fee as sf

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "gamma"
FINNEY_GENESIS = "0x2f0555cc76fc2840a25a6ea3b9637146806f1f44b090c175ffde2a7e5ab36c03"
SERVICE_116 = gs.GAMMA_SERVICE_BY_NETUID[116]
HOTKEY_1 = "5C4hrfjw9DjXZTzV3MwzrrAr9P1MJhSrvWGWqi1eSuyUpnhM"
HOTKEY_2 = "5GrwvaEF5zXb26Fz9rcQpDWS57CtERHpNehXCPcNoHGKutQY"
RECEIVER_1 = "5DAAnrj7VHTznn2AWBemMuyBwZWs6FNFjdyVXUeYum3PTXFy"
RECEIVER_2 = "5HGjWAeFDfFCWPsjFQdVV2Msvz2XtMktvgocEZcCj68kUMaw"
BHASH = "0x" + "bb" * 32
BLOCK = 9_700_100
CHALLENGE = "electric-motor-magnetics"
VERSION = "1.9"


# --- real-shaped decode -------------------------------------------------------------------------------------------


def _fixture(block: int) -> dict:
    return json.loads((FIXTURES / f"finney_gamma_block_{block}.json").read_bytes())


def _records_for(
    idx: int, *, netuid: int, hotkey: str, service: str, amount: int, extra=()
) -> list[dict]:
    phase = {"ApplyExtrinsic": idx}
    out = [
        {
            "phase": phase,
            "event": {
                "module_id": "SubtensorModule",
                "event_id": "GammaSpent",
                "attributes": {
                    "netuid": netuid,
                    "hotkey": hotkey,
                    "service": service,
                    "amount": amount,
                },
            },
        },
        *extra,
        {
            "phase": phase,
            "event": {
                "module_id": "System",
                "event_id": "ExtrinsicSuccess",
                "attributes": {},
            },
        },
    ]
    return out


@pytest.mark.parametrize(
    ("block", "idx", "netuid", "amount"),
    [(9761583, 10, 24, 10_000_000_000), (9761531, 13, 51, 1_243_000_000_000)],
)
def test_real_finney_spend_gamma_extrinsic_parses_and_extracts(
    block, idx, netuid, amount
):
    fx = _fixture(block)
    signed = gs.parse_signed_spend_gamma(fx["extrinsics"][idx])
    assert signed is not None
    assert (signed.netuid, signed.amount) == (netuid, amount)
    hotkey = _encode_ss58_42(signed.signer)
    service = _encode_ss58_42(signed.service)
    # every other extrinsic of the block is not a standalone spend_gamma
    assert [
        i for i, x in enumerate(fx["extrinsics"]) if gs.parse_signed_spend_gamma(x)
    ] == [idx]
    records = _records_for(
        idx, netuid=netuid, hotkey=hotkey, service=service, amount=amount
    )
    found = gs.extract_block_gamma_spends(
        records,
        fx["extrinsics"],
        block=block,
        block_hash=fx["block_hash"],
        netuid=netuid,
        service=service,
        min_amount_units=1,
    )
    assert len(found) == 1
    spend = found[0]
    assert (spend.extrinsic_id, spend.hotkey, spend.amount_units) == (
        f"{block}-{idx}",
        hotkey,
        amount,
    )
    assert spend.extrinsic_hash.startswith("0x") and len(spend.extrinsic_hash) == 66


@pytest.mark.parametrize(
    ("block", "idx", "netuid"), [(9761583, 10, 24), (9761531, 13, 51)]
)
def test_sdk_decoded_records_of_real_blocks_yield_exactly_the_spend(block, idx, netuid):
    """``sdk_events_<block>.json`` = the full ``System.Events`` of the block as bittensor 11.1.0 ``events()`` decoded
    it through `fee_burns._fetch_finalized_gamma_range` (read on a test box from Finney): event 0x07a5 decodes by name.
    """
    fx = _fixture(block)
    sdk = json.loads((FIXTURES / f"sdk_events_{block}.json").read_bytes())
    assert sdk["block_hash"] == fx["block_hash"]
    signed = gs.parse_signed_spend_gamma(fx["extrinsics"][idx])
    found = gs.extract_block_gamma_spends(
        sdk["records"],
        fx["extrinsics"],
        block=block,
        block_hash=fx["block_hash"],
        netuid=netuid,
        service=_encode_ss58_42(signed.service),
        min_amount_units=1,
    )
    assert [f.extrinsic_id for f in found] == [f"{block}-{idx}"]
    assert found[0].hotkey == _encode_ss58_42(signed.signer)


def test_extract_refuses_failed_doubled_mismatched_or_short():
    fx = _fixture(9761583)
    xts = fx["extrinsics"]
    signed = gs.parse_signed_spend_gamma(xts[10])
    hk, svc = _encode_ss58_42(signed.signer), _encode_ss58_42(signed.service)
    kw = {
        "block": 9761583,
        "block_hash": fx["block_hash"],
        "netuid": 24,
        "service": svc,
    }
    base = {"netuid": 24, "hotkey": hk, "service": svc, "amount": 10_000_000_000}

    def run(records, **over):
        return gs.extract_block_gamma_spends(
            records, xts, **{**kw, "min_amount_units": 1, **over}
        )

    failed = {
        "phase": {"ApplyExtrinsic": 10},
        "event": {
            "module_id": "System",
            "event_id": "ExtrinsicFailed",
            "attributes": {},
        },
    }
    doubled = _records_for(10, **base)[0]
    assert run(_records_for(10, **base, extra=(failed,))) == ()
    assert run(_records_for(10, **base, extra=(doubled,))) == ()
    assert (
        run(_records_for(10, **{**base, "hotkey": HOTKEY_2})) == ()
    )  # event hotkey != signer
    assert (
        run(_records_for(10, **{**base, "amount": 9_999_999_999})) == ()
    )  # event != call amount
    assert run(_records_for(9, **base)) == ()  # event phase on another extrinsic
    assert run(_records_for(10, **base), min_amount_units=10_000_000_001) == ()
    assert run(_records_for(10, **base), service=SERVICE_116) == ()


# --- arming file --------------------------------------------------------------------------------------------------

SCOPE = f"116:{CHALLENGE} {VERSION}"


def test_arming_file_absent_valid_disarmed_and_strict(tmp_path):
    kw = {"netuid": 116, "challenge_id": CHALLENGE, "version": VERSION}
    assert gf.load_gamma_terms(tmp_path, **kw) is None
    policy_file = tmp_path / sf.POLICY_FILE_NAME
    policy_file.write_bytes(b'{"untouched": true}\n')
    before = policy_file.read_bytes()
    gf.write_gamma_policy(tmp_path, netuid=116, scopes=[SCOPE], enabled=True)
    terms = gf.load_gamma_terms(tmp_path, **kw)
    assert terms == gf.GammaTerms(116, SERVICE_116, 2_250_000_000)
    assert policy_file.read_bytes() == before  # the TAO policy file is never written
    assert (
        gf.load_gamma_terms(tmp_path, netuid=116, challenge_id=CHALLENGE, version="2.0")
        is None
    )
    gf.write_gamma_policy(tmp_path, netuid=116, scopes=[SCOPE], enabled=False)
    assert gf.load_gamma_terms(tmp_path, **kw) is None
    doc = json.loads(gf.gamma_policy_path(tmp_path).read_bytes())
    for bad in (
        {**doc, "enabled": True, "extra": 1},
        {**doc, "enabled": True, "amount_gamma_units": 1},
        {**doc, "enabled": True, "service_hotkey": HOTKEY_1},
        {**doc, "enabled": "yes"},
    ):
        target = gf.gamma_policy_path(tmp_path)
        target.write_bytes(json.dumps(bad).encode())
        os.chmod(target, 0o600)
        assert gf.load_gamma_terms(tmp_path, **kw) is None
    with pytest.raises(ValueError):
        gf.write_gamma_policy(tmp_path, netuid=116, scopes=["117:x 1.0"], enabled=True)


@pytest.mark.skipif(not hasattr(os, "getuid"), reason="POSIX file modes")
def test_arming_file_group_readable_is_off(tmp_path):
    gf.write_gamma_policy(tmp_path, netuid=116, scopes=[SCOPE], enabled=True)
    os.chmod(gf.gamma_policy_path(tmp_path), 0o644)
    assert (
        gf.load_gamma_terms(
            tmp_path, netuid=116, challenge_id=CHALLENGE, version=VERSION
        )
        is None
    )


# --- shared ledger ------------------------------------------------------------------------------------------------


def _ledger(path: Path) -> sf.FeeLedger:
    return sf.FeeLedger(path, expected_netuid=116, expected_genesis_hash=FINNEY_GENESIS)


def _spend(
    idx: int = 3,
    *,
    hotkey: str = HOTKEY_1,
    amount: int = 2_250_000_000,
    block: int = BLOCK,
    service: str = SERVICE_116,
) -> gs.ObservedGammaSpend:
    return gs.ObservedGammaSpend(
        extrinsic_id=f"{block}-{idx}",
        block=block,
        extrinsic_idx=idx,
        block_hash=BHASH,
        extrinsic_hash="0x" + f"{idx:02x}" * 32,
        netuid=116,
        hotkey=hotkey,
        service=service,
        amount_units=amount,
    )


def _policy(gamma: bool = True) -> sf.FeePolicy:
    return sf.FeePolicy(
        policy_version="tao-burn-v1",
        amount_rao=12_500_000,
        netuid=116,
        min_block=9_600_000,
        gamma=gf.GammaTerms(116, SERVICE_116, 2_250_000_000) if gamma else None,
    )


def _index(
    ledger: sf.FeeLedger, *spends: gs.ObservedGammaSpend, block: int = BLOCK
) -> None:
    ledger.record_indexed_block(
        block, []
    )  # the burn sweep read the block (no burns in it)
    ledger.record_gamma_indexed_block(block, list(spends))


def _claim(
    ledger,
    extrinsic_id,
    *,
    hotkey=HOTKEY_1,
    policy=None,
    commit_as=None,
    receiver=RECEIVER_1,
    door="d1",
):
    with ledger.claim_for_admission(
        policy=policy or _policy(),
        payment={"kind": "burn", "extrinsic_id": extrinsic_id},
        hotkey=hotkey,
        receiver=receiver,
        challenge_id=CHALLENGE,
        challenge_version=VERSION,
        known_finalized_head=BLOCK + 5,
        door_id=door,
    ) as commit:
        if commit_as is not None:
            commit(commit_as)


def _table_sql(path: Path) -> dict[str, str]:
    with sqlite3.connect(path) as db:
        return {
            n: s
            for n, s in db.execute(
                "SELECT name, sql FROM sqlite_master WHERE sql IS NOT NULL"
            )
        }


def test_migration_is_additive_and_idempotent(tmp_path):
    path = tmp_path / "fees.sqlite3"
    _ledger(path)
    with sqlite3.connect(path) as db:
        for t in (
            "observed_gamma_spends",
            "gamma_indexed_blocks",
            "gamma_indexer_state",
        ):
            db.execute(f"DROP TABLE {t}")  # a pre-Gamma ledger
    pre = _table_sql(path)
    _ledger(path)
    _ledger(path)
    post = _table_sql(path)
    assert {
        k: v for k, v in post.items() if k in pre
    } == pre  # nothing existing altered
    assert set(post) - set(pre) == {
        "observed_gamma_spends",
        "observed_gamma_spends_hotkey",
        "gamma_indexed_blocks",
        "gamma_indexer_state",
    }
    with sqlite3.connect(path) as db:
        keys = {r[0] for r in db.execute("SELECT key FROM fee_ledger_meta")}
    assert not any(
        "gamma" in k for k in keys
    )  # no meta key an older door could trip on


def test_gamma_claim_lifecycle_settles_burn_kind_zero_rao(tmp_path):
    ledger = _ledger(tmp_path / "fees.sqlite3")
    _index(ledger, _spend())
    ext = f"{BLOCK}-3"
    _claim(ledger, ext, commit_as="rtsk_" + "1" * 64)
    with sqlite3.connect(ledger.path) as db:
        claim = db.execute(
            "SELECT state, amount_rao, alpha_burned_rao FROM fee_burn_claims WHERE extrinsic_id = ?",
            (ext,),
        ).fetchone()
        settle = db.execute(
            "SELECT payment_kind, payment_ref, amount_rao FROM fee_settlements"
        ).fetchone()
    assert claim == ("SPENT", 0, 0)
    assert settle == ("BURN", ext, 0)
    stats = ledger.public_stats()
    assert stats["admitted_burns"] == 0 and stats["burned_tao_rao"] == 0
    assert (stats["admitted_gamma_spends"], stats["spent_gamma_units"]) == (
        1,
        2_250_000_000,
    )
    assert ledger.is_gamma_payment(116, ext)
    with pytest.raises(sf.FeeRefused) as again:
        _claim(ledger, ext, commit_as="rtsk_" + "2" * 64)
    assert again.value.code == gf.GAMMA_SPEND_ALREADY_CLAIMED


def test_gamma_refusals_are_typed(tmp_path):
    ledger = _ledger(tmp_path / "fees.sqlite3")
    _index(
        ledger,
        _spend(3),
        _spend(4, amount=2_249_999_999),
        _spend(5, hotkey=HOTKEY_2),
        _spend(
            7, service=RECEIVER_2
        ),  # defence in depth: the sweep indexes the pinned service only
    )
    cases = {
        f"{BLOCK}-4": gf.GAMMA_SPEND_AMOUNT_SHORT,
        f"{BLOCK}-5": gf.GAMMA_SPEND_HOTKEY_MISMATCH,
        f"{BLOCK}-7": gf.GAMMA_SPEND_WRONG_SERVICE,
    }
    for ext, code in cases.items():
        with pytest.raises(sf.FeeRefused) as refused:
            _claim(ledger, ext, commit_as="rtsk_" + "3" * 64)
        assert refused.value.code == code
    # an unarmed door never pays from a Gamma spend: the burn rail answers as before
    with pytest.raises(sf.FeeRefused) as off:
        _claim(
            ledger,
            f"{BLOCK}-3",
            policy=_policy(gamma=False),
            commit_as="rtsk_" + "4" * 64,
        )
    assert off.value.code == sf.FEE_NOT_FOUND


def test_gamma_unread_block_is_unavailable_not_not_found(tmp_path):
    ledger = _ledger(tmp_path / "fees.sqlite3")
    ledger.record_indexed_block(
        BLOCK, []
    )  # burns read, Gamma marker missing, no indexer to read it
    with pytest.raises(sf.FeeRefused) as refused:
        _claim(ledger, f"{BLOCK}-3", commit_as="rtsk_" + "5" * 64)
    assert (refused.value.code, refused.value.status) == (
        sf.FEE_VERIFIER_UNAVAILABLE,
        503,
    )


def test_release_then_reclaim_on_another_door(tmp_path):
    path = tmp_path / "fees.sqlite3"
    door_a, door_b = _ledger(path), _ledger(path)
    _index(door_a, _spend())
    ext = f"{BLOCK}-3"
    _claim(door_a, ext, door="dA")  # no commit: evaluation refused -> RELEASED
    _claim(door_b, ext, door="dB", receiver=RECEIVER_2, commit_as="rtsk_" + "6" * 64)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT state, door_id FROM fee_burn_claims").fetchall() == [
            ("SPENT", "dB")
        ]


def test_two_doors_32_threads_one_winner(tmp_path):
    path = tmp_path / "fees.sqlite3"
    doors = [_ledger(path), _ledger(path)]
    _index(doors[0], _spend())
    barrier = threading.Barrier(32)

    def go(i: int) -> str:
        barrier.wait()
        try:
            _claim(
                doors[i % 2], f"{BLOCK}-3", door=f"d{i % 2}", commit_as=f"rtsk_{i:064x}"
            )
            return "ADMITTED"
        except sf.FeeRefused as refused:
            return refused.code

    with concurrent.futures.ThreadPoolExecutor(max_workers=32) as pool:
        outcomes = list(pool.map(go, range(32)))
    assert outcomes.count("ADMITTED") == 1
    assert outcomes.count(gf.GAMMA_SPEND_ALREADY_CLAIMED) == 31


_CLAIMER = r"""
import json, sys, time
from pathlib import Path
from carbon.challenge_validator import submission_fee as sf
path, block, i, hk, rcv, ch, genesis, go = sys.argv[1:9]
ledger = sf.FeeLedger(path, expected_netuid=116, expected_genesis_hash=genesis)
from carbon.challenge_validator import gamma_fee as gf
policy = sf.FeePolicy(policy_version="tao-burn-v1", amount_rao=12_500_000, netuid=116, min_block=9_600_000,
    gamma=gf.GammaTerms(116, "5DDLUnX2yicKLC1T5PN7bkwgU51buJt93XQFV1giqhDsGUTk", 2_250_000_000))
while not Path(go).exists():
    time.sleep(0.001)
try:
    with ledger.claim_for_admission(policy=policy, payment={"kind": "burn", "extrinsic_id": f"{block}-3"}, hotkey=hk,
            receiver=rcv, challenge_id=ch, challenge_version="1.9", known_finalized_head=int(block) + 5,
            door_id=f"p{i}") as commit:
        commit("rtsk_" + i.rjust(64, "0"))
    print("ADMITTED")
except sf.FeeRefused as refused:
    print(refused.code)
"""


def test_two_processes_one_winner(tmp_path):
    """Two door processes (fresh interpreters, no fork) race one Gamma payment on one ledger file."""
    path = tmp_path / "fees.sqlite3"
    _index(_ledger(path), _spend())
    go = tmp_path / "go"
    root = Path(__file__).resolve().parents[2]
    env = {**os.environ, "PYTHONPATH": str(root), "PYTHONDONTWRITEBYTECODE": "1"}
    procs = [
        subprocess.Popen(
            [
                sys.executable,
                "-B",
                "-c",
                _CLAIMER,
                str(path),
                str(BLOCK),
                str(i),
                HOTKEY_1,
                RECEIVER_1,
                CHALLENGE,
                FINNEY_GENESIS,
                str(go),
            ],
            env=env,
            cwd=str(root),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for i in (1, 2)
    ]
    go.write_bytes(b"")
    outcomes = sorted(
        p.communicate(timeout=120)[0].strip().splitlines()[-1] for p in procs
    )
    assert outcomes == ["ADMITTED", gf.GAMMA_SPEND_ALREADY_CLAIMED]


def test_burn_and_gamma_share_one_key_space(tmp_path):
    """An id indexed as both a burn and a Gamma spend is refused, never paid twice."""
    from carbon.chain.fee_burns import ObservedFeeBurn, fee_remark_hash

    ledger = _ledger(tmp_path / "fees.sqlite3")
    burn = ObservedFeeBurn(
        extrinsic_id=f"{BLOCK}-3",
        block=BLOCK,
        extrinsic_idx=3,
        block_hash=BHASH,
        netuid=116,
        hotkey=HOTKEY_1,
        payer=HOTKEY_2,
        amount_rao=12_500_000,
        alpha_burned_rao=1,
        remark_hash=fee_remark_hash(116, CHALLENGE, RECEIVER_1, HOTKEY_1),
    )
    ledger.record_indexed_block(BLOCK, [burn])
    ledger.record_gamma_indexed_block(BLOCK, [_spend()])
    with pytest.raises(sf.FeeRefused) as refused:
        _claim(ledger, f"{BLOCK}-3", commit_as="rtsk_" + "7" * 64)
    assert refused.value.code == gf.FEE_ID_AMBIGUOUS


# --- preflight wire -----------------------------------------------------------------------------------------------


def test_preflight_wire_armed_and_unarmed(tmp_path):
    ledger = _ledger(tmp_path / "fees.sqlite3")
    _index(ledger, _spend(3), _spend(4, hotkey=HOTKEY_2), _spend(6, amount=1))
    kw = {
        "ledger": ledger,
        "challenge_id": CHALLENGE,
        "receiver": RECEIVER_1,
        "hotkey": HOTKEY_1,
        "known_finalized_head": BLOCK + 5,
    }
    unarmed = sf.preflight_reply(policy=_policy(gamma=False), **kw)
    assert not {
        "gamma_rail_status",
        "unspent_gamma_spends",
        "gamma_deposit_units",
    } & set(unarmed)
    assert "gamma_rail" not in unarmed["fee"]
    armed = sf.preflight_reply(policy=_policy(), **kw)
    assert (
        armed["fee_status"] == "BURN_REQUIRED"
    )  # 3 values unchanged; Gamma never in unspent_extrinsics
    assert armed["unspent_extrinsics"] == []
    assert armed["unspent_gamma_spends"] == [f"{BLOCK}-3"]
    assert (
        armed["gamma_rail_status"] == gf.GAMMA_STATUS_UNREAD
    )  # no live reader in a unit test
    assert armed["gamma_deposit_units"] is None
    assert armed["fee"]["gamma_rail"] == gf.GAMMA_RAIL
    assert armed["fee"]["amount_gamma_units"] == 2_250_000_000
    assert armed["fee"]["service_hotkey"] == SERVICE_116


def test_chain_facts_cache_and_failure_are_advisory():
    calls = {"rail": 0}
    clock = [0.0]

    def rail():
        calls["rail"] += 1
        return False, False

    facts = gf.GammaChainFacts(rail, lambda hk: 5, clock=lambda: clock[0])
    assert facts.rail_status() == gf.GAMMA_STATUS_CHAIN_DISABLED
    assert facts.rail_status() == gf.GAMMA_STATUS_CHAIN_DISABLED and calls["rail"] == 1
    clock[0] = 61.0
    facts._read_rail = lambda: (_ for _ in ()).throw(OSError("down"))
    assert facts.rail_status() == gf.GAMMA_STATUS_UNREAD
    facts._read_rail = lambda: (True, True)
    clock[0] = 200.0
    assert facts.rail_status() == gf.GAMMA_STATUS_AVAILABLE
    assert facts.deposit_units(HOTKEY_1) == 5


# --- old code against the migrated ledger (gate item 5) -----------------------------------------------------------

OLD_TREE = os.environ.get("CARBON_PRE_GAMMA_TREE")

_OLD_DOOR = r"""
import sys, json
from pathlib import Path
from carbon.challenge_validator import submission_fee as sf
from carbon.chain.fee_burns import ObservedFeeBurn, fee_remark_hash
assert not hasattr(sf, "GammaTerms") and "gamma" not in sf.FeePolicy.__dataclass_fields__
path, block, hk, rcv, ch = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4], sys.argv[5]
led = sf.FeeLedger(path, expected_netuid=116, expected_genesis_hash=sys.argv[6])
pol = sf.FeePolicy(policy_version="tao-burn-v1", amount_rao=12_500_000, netuid=116, min_block=9_600_000)
burn = ObservedFeeBurn(extrinsic_id=f"{block}-7", block=block, extrinsic_idx=7, block_hash="0x" + "bb" * 32,
    netuid=116, hotkey=hk, payer=hk, amount_rao=12_500_000, alpha_burned_rao=1,
    remark_hash=fee_remark_hash(116, ch, rcv, hk))
burn8 = ObservedFeeBurn(extrinsic_id=f"{block}-8", block=block, extrinsic_idx=8, block_hash="0x" + "bb" * 32,
    netuid=116, hotkey=hk, payer=hk, amount_rao=12_500_000, alpha_burned_rao=1,
    remark_hash=fee_remark_hash(116, ch, rcv, hk))
led.record_indexed_block(block, [burn, burn8])
out = {}
for ext in (f"{block}-7", f"{block}-3"):
    try:
        with led.claim_for_admission(policy=pol, payment={"kind": "burn", "extrinsic_id": ext}, hotkey=hk,
                receiver=rcv, challenge_id=ch, challenge_version="1.9", known_finalized_head=block + 5) as c:
            c("rtsk_" + ext.replace("-", "").rjust(64, "0"))
        out[ext] = "ADMITTED"
    except sf.FeeRefused as r:
        out[ext] = r.code
with led.claim_for_admission(policy=pol, payment={"kind": "burn", "extrinsic_id": f"{block}-8"}, hotkey=hk,
        receiver=rcv, challenge_id=ch, challenge_version="1.9", known_finalized_head=block + 5):
    pass  # released: no commit
out["open_settlements"] = len(led.open_settlements(hk))
st = led.open_settlements(hk)[0]
cid = led.issue_infra_credit_for_settlement(int(st["settlement_id"]), leaf_submission_id=str(st["submission_id"]),
    reason="build_failed_infra")
with led.claim_for_admission(policy=pol, payment={"kind": "credit", "credit_id": cid}, hotkey=hk, receiver=rcv,
        challenge_id=ch, challenge_version="1.9", known_finalized_head=block + 5) as c:
    c("rtsk_" + "c" * 64)
out["credit_redeemed"] = led.available_credit(hk, ch) is None
out["stats"] = led.public_stats()
print(json.dumps(out, sort_keys=True))
"""


@pytest.mark.skipif(
    OLD_TREE is None,
    reason="CARBON_PRE_GAMMA_TREE not set (the gate kit sets it to A0 and B0)",
)
def test_pre_gamma_door_code_runs_on_migrated_ledger(tmp_path):
    path = tmp_path / "fees.sqlite3"
    new = _ledger(path)
    _index(new, _spend())
    # the old tree opens, binds, indexes, claims a TAO burn, and never pays from the Gamma spend
    env = {**os.environ, "PYTHONPATH": OLD_TREE, "PYTHONDONTWRITEBYTECODE": "1"}
    got = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            _OLD_DOOR,
            str(path),
            str(BLOCK),
            HOTKEY_1,
            RECEIVER_1,
            CHALLENGE,
            FINNEY_GENESIS,
        ],
        env=env,
        cwd=OLD_TREE,
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    out = json.loads(got.stdout.strip().splitlines()[-1])
    assert out[f"{BLOCK}-7"] == "ADMITTED"
    assert out[f"{BLOCK}-3"] == sf.FEE_NOT_FOUND
    assert out["stats"]["admitted_burns"] == 1
    assert out["open_settlements"] == 1 and out["credit_redeemed"] is True
    assert out["stats"]["credits_issued"] == 1 and out["stats"]["credits_redeemed"] == 1
    # and the new code still pays the Gamma spend after the old door wrote to the same file
    _claim(_ledger(path), f"{BLOCK}-3", commit_as="rtsk_" + "8" * 64)
    assert _ledger(path).public_stats()["admitted_gamma_spends"] == 1


# --- the Gamma sweep: armed only, its own marker and lease --------------------------------------------------------


def _signed_spend_hex(
    signer_ss58: str, service_ss58: str, netuid: int, amount: int
) -> str:
    """A real-layout signed ``spend_gamma`` extrinsic (signature bytes are not checked by the parser)."""
    from carbon.chain.fee_burns import _decode_ss58_42

    call = (
        bytes([7, 168])
        + _decode_ss58_42(service_ss58)
        + netuid.to_bytes(2, "little")
        + amount.to_bytes(8, "little")
    )
    body = (
        bytes([0x84, 0x00])
        + _decode_ss58_42(signer_ss58)
        + bytes([0x01])
        + b"\x11" * 64
        + b"\x00\x00\x00\x00"
        + call
    )
    assert len(body) < 64 * 4  # two-byte compact length
    n = len(body) << 2 | 1
    return "0x" + (n.to_bytes(2, "little") + body).hex()


def _sweep_fixture(tmp_path, *, armed: bool, on_fetch=None):
    from carbon.chain.fee_burns import ChainFeeBurnReader, FinalizedBurnIndexer
    from carbon.chain.models import ChainContext

    calls = []
    head = BLOCK + 2

    async def fetch_head(_ctx):
        return head

    async def fetch_gamma_range(_ctx, start, end):
        calls.append((start, end))
        if on_fetch is not None:
            on_fetch()
        out = {}
        for blk in range(start, end + 1):
            xts = (
                ["0x00", _signed_spend_hex(HOTKEY_1, SERVICE_116, 116, 2_250_000_000)]
                if blk == BLOCK
                else ["0x00"]
            )
            records = (
                _records_for(
                    1,
                    netuid=116,
                    hotkey=HOTKEY_1,
                    service=SERVICE_116,
                    amount=2_250_000_000,
                )
                if blk == BLOCK
                else []
            )
            out[blk] = (BHASH, records, xts)
        return head, out

    ctx = ChainContext(
        network="finney",
        endpoint="wss://node.example:443",
        provider="opentensor",
        genesis_hash=FINNEY_GENESIS,
        netuid=116,
    )
    reader = ChainFeeBurnReader(
        ctx, fetch_head=fetch_head, fetch_gamma_range=fetch_gamma_range
    )
    ledger = _ledger(tmp_path / "fees.sqlite3")
    ledger.advance_gamma_indexer_cursor(BLOCK - 1)
    if armed:
        gf.write_gamma_policy(tmp_path, netuid=116, scopes=[SCOPE], enabled=True)
    indexer = FinalizedBurnIndexer(reader, ledger, poll_interval_s=0.0)
    return indexer, ledger, calls


def test_gamma_sweep_reads_nothing_until_armed(tmp_path):
    indexer, ledger, calls = _sweep_fixture(tmp_path, armed=False)
    assert indexer.gamma_enabled
    indexer._gamma_tick()
    assert calls == [] and ledger.gamma_indexer_cursor() == BLOCK - 1


def test_armed_gamma_sweep_records_spend_in_its_own_marker(tmp_path):
    indexer, ledger, calls = _sweep_fixture(tmp_path, armed=True)
    indexer._gamma_tick()
    assert calls == [(BLOCK, BLOCK + 2)]
    assert ledger.gamma_indexer_cursor() == BLOCK + 2
    assert all(ledger.is_gamma_block_indexed(b) for b in range(BLOCK, BLOCK + 3))
    assert not ledger.is_block_indexed(
        BLOCK
    )  # the burn marker is the burn sweep's alone
    assert ledger.unspent_gamma_spends_for_hotkey(
        netuid=116, hotkey=HOTKEY_1, min_amount_units=2_250_000_000, min_block=0
    ) == [f"{BLOCK}-1"]
    ledger.record_indexed_block(BLOCK, [])  # the burn sweep read the same block
    _claim(ledger, f"{BLOCK}-1", commit_as="rtsk_" + "9" * 64)
    assert ledger.public_stats()["admitted_gamma_spends"] == 1


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX flock lease")
def test_gamma_sweeps_while_another_process_holds_the_burn_lease(tmp_path):
    from carbon.chain.fee_burns import exclusive_file_lock

    holder: dict = {}
    indexer, ledger, calls = _sweep_fixture(
        tmp_path, armed=True, on_fetch=lambda: holder["ix"]._stop.set()
    )
    holder["ix"] = indexer
    if getattr(indexer, "_lease_path", None) is None:
        pytest.skip("this tree's burn sweep has no lease (one indexer per ledger)")
    with exclusive_file_lock(
        indexer._lease_path, blocking=False
    ):  # an old-code door's sweep lease
        indexer._loop()
    assert not indexer.sweeping
    assert calls and ledger.is_gamma_block_indexed(BLOCK)


# --- gate list items 2, 3, 5, 5b, 6, 7 ----------------------------------------------------------------------------


def test_released_spend_reclaimed_by_another_hotkey_is_refused(tmp_path):
    path = tmp_path / "fees.sqlite3"
    door_a, door_b = _ledger(path), _ledger(path)
    _index(door_a, _spend())
    _claim(door_a, f"{BLOCK}-3", door="dA")  # released
    with pytest.raises(sf.FeeRefused) as refused:
        _claim(
            door_b,
            f"{BLOCK}-3",
            hotkey=HOTKEY_2,
            door="dB",
            commit_as="rtsk_" + "a" * 64,
        )
    assert refused.value.code == gf.GAMMA_SPEND_HOTKEY_MISMATCH


def test_batch_proxy_or_nested_spend_is_never_a_payment():
    from carbon.chain.fee_burns import _decode_ss58_42

    good = bytes.fromhex(
        _signed_spend_hex(HOTKEY_1, SERVICE_116, 116, 2_250_000_000)[2:]
    )
    spend_call = good[-44:]
    assert gs.parse_signed_spend_gamma("0x" + good.hex()) is not None
    wrappers = {
        "utility.batch": bytes([11, 0, 4]) + spend_call,  # Vec len 1
        "utility.batch_all": bytes([11, 2, 4]) + spend_call,
        "proxy.proxy": bytes([16, 0])
        + _decode_ss58_42(HOTKEY_2)
        + b"\x00"
        + spend_call,
        "sudo.sudo": bytes([12, 0]) + spend_call,
    }
    for name, call in wrappers.items():
        body = good[2:-44] + call
        n = len(body) << 2 | 1
        xt = "0x" + (n.to_bytes(2, "little") + body).hex()
        assert gs.parse_signed_spend_gamma(xt) is None, name
        records = _records_for(
            1, netuid=116, hotkey=HOTKEY_1, service=SERVICE_116, amount=2_250_000_000
        )
        found = gs.extract_block_gamma_spends(
            records,
            ["0x00", xt],
            block=BLOCK,
            block_hash=BHASH,
            netuid=116,
            service=SERVICE_116,
            min_amount_units=1,
        )
        assert found == (), name
    # a truncated or trailing-byte extrinsic is not one either
    assert gs.parse_signed_spend_gamma("0x" + good[:-1].hex()) is None
    assert gs.parse_signed_spend_gamma("0x" + good.hex() + "00") is None


def test_lookback_and_finality_are_enforced_for_gamma(tmp_path):
    ledger = _ledger(tmp_path / "fees.sqlite3")
    _index(ledger, _spend())
    policy = _policy()
    for head, code in (
        (BLOCK + policy.max_lookback_blocks + 1, sf.FEE_TOO_OLD),
        (BLOCK - 1, sf.FEE_NOT_FINALIZED),
    ):
        with (
            pytest.raises(sf.FeeRefused) as refused,
            ledger.claim_for_admission(
                policy=policy,
                payment={"kind": "burn", "extrinsic_id": f"{BLOCK}-3"},
                hotkey=HOTKEY_1,
                receiver=RECEIVER_1,
                challenge_id=CHALLENGE,
                challenge_version=VERSION,
                known_finalized_head=head,
            ) as commit,
        ):
            commit("rtsk_" + "b" * 64)
        assert refused.value.code == code


def test_an_id_indexed_as_neither_is_refused(tmp_path):
    ledger = _ledger(tmp_path / "fees.sqlite3")
    _index(ledger, _spend(3))
    with pytest.raises(sf.FeeRefused) as refused:
        _claim(ledger, f"{BLOCK}-9", commit_as="rtsk_" + "c" * 64)
    assert refused.value.code == sf.FEE_NOT_FOUND


@pytest.mark.parametrize("rail", ["tao", "gamma"])
def test_lifecycle_and_retry_credit_are_the_same_on_both_rails(tmp_path, rail):
    from carbon.chain.fee_burns import ObservedFeeBurn, fee_remark_hash

    ledger = _ledger(tmp_path / "fees.sqlite3")
    if rail == "tao":
        burn = ObservedFeeBurn(
            extrinsic_id=f"{BLOCK}-3",
            block=BLOCK,
            extrinsic_idx=3,
            block_hash=BHASH,
            netuid=116,
            hotkey=HOTKEY_1,
            payer=HOTKEY_1,
            amount_rao=12_500_000,
            alpha_burned_rao=1,
            remark_hash=fee_remark_hash(116, CHALLENGE, RECEIVER_1, HOTKEY_1),
        )
        ledger.record_indexed_block(BLOCK, [burn])
        ledger.record_gamma_indexed_block(BLOCK, [])
    else:
        _index(ledger, _spend())
    ext = f"{BLOCK}-3"
    _claim(ledger, ext)  # RESERVED -> RELEASED (no commit)
    with sqlite3.connect(ledger.path) as db:
        assert db.execute("SELECT COUNT(*) FROM fee_burn_claims").fetchone()[0] == 0
    sub = "rtsk_" + "d" * 64
    _claim(ledger, ext, commit_as=sub)  # RESERVED -> SPENT
    with sqlite3.connect(ledger.path) as db:
        assert db.execute("SELECT state FROM fee_burn_claims").fetchone()[0] == "SPENT"
    settlement = ledger.open_settlements(HOTKEY_1)[0]
    credit_id = ledger.issue_infra_credit_for_settlement(
        int(settlement["settlement_id"]),
        leaf_submission_id=sub,
        reason="build_failed_infra",
    )
    assert credit_id is not None
    assert ledger.available_credit(HOTKEY_1, CHALLENGE) == credit_id
    # the credit pays a later submission on either rail's door
    with ledger.claim_for_admission(
        policy=_policy(),
        payment={"kind": "credit", "credit_id": credit_id},
        hotkey=HOTKEY_1,
        receiver=RECEIVER_1,
        challenge_id=CHALLENGE,
        challenge_version=VERSION,
        known_finalized_head=BLOCK + 5,
    ) as commit:
        commit("rtsk_" + "e" * 64)
    assert ledger.available_credit(HOTKEY_1, CHALLENGE) is None
    with pytest.raises(sf.FeeRefused) as again:
        _claim(ledger, ext, commit_as="rtsk_" + "f" * 64)
    assert again.value.code == (
        gf.GAMMA_SPEND_ALREADY_CLAIMED if rail == "gamma" else sf.FEE_ALREADY_SPENT
    )


def test_arming_file_unparseable_unknown_schema_and_disarm_keeps_file(tmp_path):
    kw = {"netuid": 116, "challenge_id": CHALLENGE, "version": VERSION}
    target = gf.gamma_policy_path(tmp_path)
    gf.write_gamma_policy(tmp_path, netuid=116, scopes=[SCOPE], enabled=True)
    doc = json.loads(target.read_bytes())
    for raw in (
        b"{not json",
        json.dumps({**doc, "schema": "carbon.exam.gamma-fee-policy.v2"}).encode(),
        b"",
    ):
        target.write_bytes(raw)
        os.chmod(target, 0o600)
        assert gf.load_gamma_terms(tmp_path, **kw) is None
    gf.write_gamma_policy(tmp_path, netuid=116, scopes=[SCOPE], enabled=True)
    assert gf._main(["disarm", "--state-dir", str(tmp_path)]) == 0
    assert target.exists()
    after = json.loads(target.read_bytes())
    assert after["enabled"] is False and after["scopes"] == [SCOPE]
    assert gf.load_gamma_terms(tmp_path, **kw) is None


def test_arming_file_is_never_read_partial(tmp_path):
    gf.write_gamma_policy(tmp_path, netuid=116, scopes=[SCOPE], enabled=True)
    target = gf.gamma_policy_path(tmp_path)
    stop = threading.Event()
    bad = []

    def reader():
        while not stop.is_set():
            if gf.read_gamma_policy(target) is None:
                bad.append(1)

    t = threading.Thread(target=reader)
    t.start()
    try:
        for i in range(200):
            gf.write_gamma_policy(
                tmp_path, netuid=116, scopes=[SCOPE], enabled=bool(i % 2)
            )
    finally:
        stop.set()
        t.join()
    assert bad == []


def test_current_client_accepts_armed_fee_facts(tmp_path):
    """The miner client as shipped today validates an armed door's ``fee`` facts unchanged (extra keys ignored)."""
    from types import SimpleNamespace

    from carbon.development_session import direct_submission as client

    ledger = _ledger(tmp_path / "fees.sqlite3")
    armed = sf.preflight_reply(
        policy=_policy(),
        ledger=ledger,
        challenge_id=CHALLENGE,
        receiver=RECEIVER_1,
        hotkey=HOTKEY_1,
    )
    unarmed = sf.preflight_reply(
        policy=_policy(gamma=False),
        ledger=ledger,
        challenge_id=CHALLENGE,
        receiver=RECEIVER_1,
        hotkey=HOTKEY_1,
    )
    ctx = SimpleNamespace(netuid=116)
    challenge = SimpleNamespace(challenge_id=CHALLENGE)
    got = client._validate_fee_facts(
        {"fee": armed["fee"]}, ctx, challenge, receiver=RECEIVER_1
    )
    assert got == armed["fee"]
    extra = {"gamma_rail_status", "unspent_gamma_spends", "gamma_deposit_units"}
    base = {k: v for k, v in armed.items() if k not in extra}
    base["fee"] = {
        k: v
        for k, v in armed["fee"].items()
        if k not in gf.GammaTerms(116, SERVICE_116, 1).facts()
    }
    assert (
        base == unarmed
    )  # without the additive keys, an armed door answers exactly as before


_OLD_POLICY = r"""
import json, sys
from carbon.challenge_validator import submission_fee as sf
assert not hasattr(sf, "GammaTerms")
path = sys.argv[1]
p = sf.for_door("electric-motor-magnetics", "1.9", expected_netuid=116, path=path)
print(json.dumps(None if p is None else [p.policy_version, p.amount_rao, p.netuid, p.min_block, p.ready]))
"""


@pytest.mark.skipif(
    OLD_TREE is None, reason="CARBON_PRE_GAMMA_TREE not set (the gate kit sets it)"
)
def test_pre_gamma_policy_load_is_identical_before_and_after_arming(tmp_path):
    policy_file = tmp_path / sf.POLICY_FILE_NAME
    sf.update_policy_row(
        path=policy_file,
        scope="116:electric-motor-magnetics 1.9",
        enabled=True,
        amount_rao=12_500_000,
        min_block=9_600_000,
        policy_version="tao-burn-v1",
        source="gate-fixture",
    )
    env = {**os.environ, "PYTHONPATH": OLD_TREE, "PYTHONDONTWRITEBYTECODE": "1"}

    def old_load() -> str:
        return (
            subprocess.run(
                [sys.executable, "-B", "-c", _OLD_POLICY, str(policy_file)],
                env=env,
                cwd=OLD_TREE,
                capture_output=True,
                text=True,
                timeout=120,
                check=True,
            )
            .stdout.strip()
            .splitlines()[-1]
        )

    raw_before = policy_file.read_bytes()
    before = old_load()
    gf.write_gamma_policy(tmp_path, netuid=116, scopes=[SCOPE], enabled=True)
    assert old_load() == before
    gf.write_gamma_policy(tmp_path, netuid=116, scopes=[SCOPE], enabled=False)
    assert old_load() == before
    assert policy_file.read_bytes() == raw_before
    assert json.loads(before)[4] is True


# --- v2 changes 1, 2, 7 -------------------------------------------------------------------------------------------


def _positional(records):
    """The block's GammaSpent with positional (undecodable) attributes: the door never guesses field order."""
    for record in records:
        if record["event"]["event_id"] == "GammaSpent":
            a = record["event"]["attributes"]
            record["event"]["attributes"] = [
                a["netuid"],
                a["hotkey"],
                a["service"],
                a["amount"],
            ]
    return records


def test_undecodable_gamma_event_leaves_block_unmarked_and_claim_unavailable(tmp_path):
    from carbon.chain.fee_burns import FeeBurnUnavailable

    xt = _signed_spend_hex(HOTKEY_1, SERVICE_116, 116, 2_250_000_000)
    bad = _positional(
        _records_for(
            1, netuid=116, hotkey=HOTKEY_1, service=SERVICE_116, amount=2_250_000_000
        )
    )
    with pytest.raises(FeeBurnUnavailable, match="fee_gamma_event_undecodable"):
        gs.extract_block_gamma_spends(
            bad,
            ["0x00", xt],
            block=BLOCK,
            block_hash=BHASH,
            netuid=116,
            service=SERVICE_116,
            min_amount_units=1,
        )

    indexer, ledger, calls = _sweep_fixture(tmp_path, armed=True)
    good_fetch = indexer.reader._custom_fetch_gamma_range

    async def fetch(ctx, start, end):
        head, out = await good_fetch(ctx, start, end)
        for blk, (bhash, records, xts) in out.items():
            out[blk] = (bhash, _positional(records), xts)
        return head, out

    indexer.reader._custom_fetch_gamma_range = fetch
    indexer.ensure_running = lambda: None
    indexer._gamma_tick()  # the sweep: logged, nothing marked, cursor kept
    assert calls and indexer.gamma_consecutive_failures == 1
    assert not any(ledger.is_gamma_block_indexed(b) for b in range(BLOCK, BLOCK + 3))
    assert ledger.gamma_indexer_cursor() == BLOCK - 1
    # claim-time on-demand read: same reader and rules, so a retryable 503 and still no marker
    ledger.record_indexed_block(BLOCK, [])
    with (
        pytest.raises(sf.FeeRefused) as refused,
        ledger.claim_for_admission(
            policy=_policy(),
            payment={"kind": "burn", "extrinsic_id": f"{BLOCK}-1"},
            hotkey=HOTKEY_1,
            receiver=RECEIVER_1,
            challenge_id=CHALLENGE,
            challenge_version=VERSION,
            known_finalized_head=BLOCK + 2,
            indexer=indexer,
        ) as commit,
    ):
        commit("rtsk_" + "7" * 64)
    assert (refused.value.code, refused.value.status) == (
        sf.FEE_VERIFIER_UNAVAILABLE,
        503,
    )
    assert not ledger.is_gamma_block_indexed(BLOCK)
    # once the chain read decodes, the same spend pays
    indexer.reader._custom_fetch_gamma_range = good_fetch
    with ledger.claim_for_admission(
        policy=_policy(),
        payment={"kind": "burn", "extrinsic_id": f"{BLOCK}-1"},
        hotkey=HOTKEY_1,
        receiver=RECEIVER_1,
        challenge_id=CHALLENGE,
        challenge_version=VERSION,
        known_finalized_head=BLOCK + 2,
        indexer=indexer,
    ) as commit:
        commit("rtsk_" + "8" * 64)
    assert ledger.public_stats()["admitted_gamma_spends"] == 1


def test_observed_gamma_spends_are_never_pruned_so_a_settlement_keeps_its_rail(
    tmp_path,
):
    ledger = _ledger(tmp_path / "fees.sqlite3")
    _index(ledger, _spend())
    _claim(ledger, f"{BLOCK}-3", commit_as="rtsk_" + "a" * 64)
    assert ledger.prune_gamma_indexed_blocks(BLOCK + 10_000_000) >= 1
    assert ledger.prune_indexed_blocks(BLOCK + 10_000_000) >= 0
    assert not ledger.is_gamma_block_indexed(BLOCK)  # the marker is pruned ...
    assert ledger.is_gamma_payment(
        116, f"{BLOCK}-3"
    )  # ... the observed spend, and so the rail, is not
    with sqlite3.connect(ledger.path) as db:
        assert (
            db.execute("SELECT COUNT(*) FROM observed_gamma_spends").fetchone()[0] == 1
        )
    assert ledger.public_stats()["admitted_gamma_spends"] == 1
    assert ledger.public_stats()["spent_gamma_units"] == 2_250_000_000


def test_deposit_read_is_cached_one_block_per_hotkey_and_a_timeout_is_null():
    now = [0.0]
    reads = []

    def read_deposit(hotkey):
        reads.append(hotkey)
        if hotkey == HOTKEY_2:
            raise TimeoutError("rpc")
        return 7

    facts = gf.GammaChainFacts(lambda: (True, True), read_deposit, clock=lambda: now[0])
    assert gf.DEPOSIT_TTL_S == 12.0
    for _ in range(500):  # a preflight flood for one hotkey inside one block
        assert facts.deposit_units(HOTKEY_1) == 7
    assert reads == [HOTKEY_1]
    now[0] = 11.9
    assert facts.deposit_units(HOTKEY_1) == 7 and reads == [HOTKEY_1]
    now[0] = 12.0
    assert facts.deposit_units(HOTKEY_1) == 7 and reads == [HOTKEY_1, HOTKEY_1]
    assert (
        facts.deposit_units(HOTKEY_2) is None
    )  # a timeout is null, never a preflight failure
    assert facts.deposit_units(HOTKEY_2) is None and reads.count(HOTKEY_2) == 1
