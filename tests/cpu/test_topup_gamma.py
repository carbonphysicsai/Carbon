"""`scripts/topup_gamma.py`: explicit amounts only, dry run by default, no key material, call bytes pinned.

Fakes only: no wallet is opened, no network is touched, nothing is ever sent.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "topup_gamma", ROOT / "scripts" / "topup_gamma.py"
)
topup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(topup)

HOTKEY = "5C4hrfjw9DjXZTzV3MwzrrAr9P1MJhSrvWGWqi1eSuyUpnhM"
ORIGIN = "5GrwvaEF5zXb26Fz9rcQpDWS57CtERHpNehXCPcNoHGKutQY"
BASE = ["--hotkey-address", HOTKEY, "--min-gamma-out", "20"]


def _boom(*_a, **_k):
    raise AssertionError("a dry run must not open a wallet or a chain connection")


class FakeKeypair:
    ss58_address = "5FHneW46xGXgs5mUiveU4sbTyGBzmstUspZC92UhjJM694ty"
    crypto_type = 1


class FakeWallet:
    @property
    def coldkey(self):
        return FakeKeypair()


class FakeSubstrate:
    def __init__(self, *, call_hex=None, genesis=None):
        self.composed = []
        self.submitted = []
        self.call_hex = call_hex
        self.genesis = genesis or topup._network().genesis_hash

    async def connect(self):
        return None

    async def block_hash(self, n):
        assert n == 0
        return self.genesis

    async def compose(self, call):
        self.composed.append(call)
        return call

    async def prepare(self, call, *, address, crypto_type):
        function = call[1]
        index = topup.CALL_INDEX[function]
        data = self.call_hex or f"0x{topup.PALLET_INDEX:02x}{index:02x}" + "00" * 8
        return SimpleNamespace(to_dict=lambda: {"call_data": data})

    async def submit(self, call, keypair):
        self.submitted.append((call, keypair.ss58_address))
        return SimpleNamespace(
            success=True, message="Success", extrinsic_id="9761600-3"
        )

    async def query(self, module, function, params):
        return {"balance": 21_000_000_000}


def test_dry_run_prints_the_exact_call_and_touches_nothing(capsys):
    rc = topup.main(
        BASE + ["--from-tao", "0.5"],
        wallet_factory=_boom,
        substrate_factory=_boom,
        ask=_boom,
    )
    out = capsys.readouterr().out
    assert rc == 0 and "DRY RUN" in out
    assert "mint_gamma" in out and "0x07a6" in out and "0.500000000 TAO" in out
    plan = json.loads(out.strip().splitlines()[-1])
    assert plan["dry_run"] is True
    assert plan["params"] == {
        "hotkey": HOTKEY,
        "netuid": 116,
        "amount": 500_000_000,
        "min_amount_out": 20_000_000_000,
        "daily_spend_cap": None,
    }


def test_stake_mode_pins_and_params(capsys):
    rc = topup.main(
        BASE
        + [
            "--from-stake-alpha",
            "12.5",
            "--origin-hotkey",
            ORIGIN,
            "--daily-spend-cap-gamma",
            "9",
        ],
        wallet_factory=_boom,
        substrate_factory=_boom,
    )
    out = capsys.readouterr().out
    assert rc == 0 and "0x07a7" in out
    plan = json.loads(out.strip().splitlines()[-1])
    assert plan["function"] == "mint_gamma_with_stake" and plan["call_index"] == 167
    assert plan["params"] == {
        "origin_hotkey": ORIGIN,
        "destination_hotkey": HOTKEY,
        "netuid": 116,
        "alpha_amount": 12_500_000_000,
        "min_amount_out": 20_000_000_000,
        "daily_spend_cap": 9_000_000_000,
    }


def test_amounts_are_exact_decimals_never_floats():
    args = SimpleNamespace(
        hotkey_address=HOTKEY,
        from_tao="0.1",
        from_stake_alpha=None,
        origin_hotkey=None,
        min_gamma_out="0.000000001",
        daily_spend_cap_gamma=None,
    )
    plan = topup.build_plan(args)
    assert plan["params"]["amount"] == 100_000_000
    assert plan["params"]["min_amount_out"] == 1


@pytest.mark.parametrize(
    "bad", ["0", "-1", "nan", "inf", "abc", "", "0.0000000001", "1e400", "18446744074"]
)
def test_a_bad_amount_is_refused(bad, capsys):
    rc = topup.main(
        BASE + ["--from-tao", bad], wallet_factory=_boom, substrate_factory=_boom
    )
    assert rc == 2 and "refused" in capsys.readouterr().err


@pytest.mark.parametrize("bad", ["0", "-5", "nan", "x"])
def test_the_minimum_out_is_required_and_checked(bad, capsys):
    rc = topup.main(
        ["--hotkey-address", HOTKEY, "--min-gamma-out", bad, "--from-tao", "1"],
        wallet_factory=_boom,
        substrate_factory=_boom,
    )
    assert rc == 2


def test_required_arguments_have_no_defaults():
    for argv in (
        ["--from-tao", "1", "--min-gamma-out", "1"],  # no hotkey
        ["--hotkey-address", HOTKEY, "--from-tao", "1"],  # no minimum
    ):
        with pytest.raises(SystemExit):
            topup.main(argv)
    # neither amount, or both
    assert topup.main(BASE) == 2
    assert (
        topup.main(
            BASE
            + ["--from-tao", "1", "--from-stake-alpha", "1", "--origin-hotkey", ORIGIN]
        )
        == 2
    )
    # stake mode needs its origin hotkey, tao mode refuses one
    assert topup.main(BASE + ["--from-stake-alpha", "1"]) == 2
    assert topup.main(BASE + ["--from-tao", "1", "--origin-hotkey", ORIGIN]) == 2
    assert (
        topup.main(
            ["--hotkey-address", "nope", "--min-gamma-out", "1", "--from-tao", "1"]
        )
        == 2
    )


def test_execute_needs_a_wallet_and_a_typed_confirmation(capsys):
    rc = topup.main(
        BASE + ["--from-tao", "0.5", "--execute"],
        wallet_factory=_boom,
        substrate_factory=_boom,
        ask=_boom,
    )
    assert rc == 2
    for answer in ("", "yes", "0.50", "5"):
        rc = topup.main(
            BASE + ["--from-tao", "0.5", "--wallet", "cold", "--execute"],
            wallet_factory=_boom,
            substrate_factory=_boom,
            ask=lambda _prompt, a=answer: a,
        )
        assert rc == 1
    assert "cancelled" in capsys.readouterr().err


def test_execute_composes_checks_the_pins_and_submits_once(capsys):
    chain = FakeSubstrate()
    rc = topup.main(
        BASE + ["--from-tao", "0.5", "--wallet", "cold", "--execute"],
        wallet_factory=FakeWallet,
        substrate_factory=lambda: chain,
        ask=lambda _prompt: "0.5",
    )
    out = capsys.readouterr().out
    assert rc == 0
    assert chain.composed == [
        (
            "SubtensorModule",
            "mint_gamma",
            {
                "hotkey": HOTKEY,
                "netuid": 116,
                "amount": 500_000_000,
                "min_amount_out": 20_000_000_000,
                "daily_spend_cap": None,
            },
        )
    ]
    assert len(chain.submitted) == 1
    result = json.loads(out.strip().splitlines()[-1])
    assert result["success"] is True and result["deposit_units_after"] == 21_000_000_000


def test_a_renumbered_runtime_sends_nothing(capsys):
    chain = FakeSubstrate(call_hex="0x07a9" + "00" * 8)
    rc = topup.main(
        BASE + ["--from-tao", "0.5", "--wallet", "cold", "--execute"],
        wallet_factory=FakeWallet,
        substrate_factory=lambda: chain,
        ask=lambda _prompt: "0.5",
    )
    assert rc == 2 and chain.submitted == []
    assert "nothing was sent" in capsys.readouterr().err


def test_another_chain_sends_nothing(capsys):
    chain = FakeSubstrate(genesis="0x" + "11" * 32)
    rc = topup.main(
        BASE + ["--from-tao", "0.5", "--wallet", "cold", "--execute"],
        wallet_factory=FakeWallet,
        substrate_factory=lambda: chain,
        ask=lambda _prompt: "0.5",
    )
    assert rc == 2 and chain.submitted == [] and chain.composed == []


def test_the_script_never_prints_or_reads_key_material():
    text = (ROOT / "scripts" / "topup_gamma.py").read_text().lower()
    for word in ("mnemonic", "private_key", "getpass", "secret_seed", "unlock_coldkey"):
        assert word not in text, word


class CapSubstrate(FakeSubstrate):
    def __init__(self, deposit):
        super().__init__()
        self.deposit = deposit

    async def query(self, module, function, params):
        return self.deposit


def _topup_with_cap(chain, cap="9"):
    return topup.main(
        BASE
        + [
            "--from-tao",
            "0.5",
            "--wallet",
            "cold",
            "--execute",
            "--daily-spend-cap-gamma",
            cap,
        ],
        wallet_factory=FakeWallet,
        substrate_factory=lambda: chain,
        ask=lambda _prompt: "0.5",
    )


def test_a_cap_that_differs_from_the_existing_deposits_is_refused_before_sending(
    capsys,
):
    chain = CapSubstrate(
        {"balance": 5, "daily_spend_cap": {"cap": 7_000_000_000, "bucket": 0}}
    )
    assert _topup_with_cap(chain) == 2
    assert (
        chain.submitted == [] and "different daily spend cap" in capsys.readouterr().err
    )
    # a deposit without a cap does not match a requested cap either
    chain = CapSubstrate({"balance": 5, "daily_spend_cap": None})
    assert _topup_with_cap(chain) == 2 and chain.submitted == []


def test_a_cap_equal_to_the_existing_one_or_a_new_deposit_is_sent():
    same = CapSubstrate(
        {"balance": 5, "daily_spend_cap": {"cap": 9_000_000_000, "bucket": 0}}
    )
    assert _topup_with_cap(same) == 0 and len(same.submitted) == 1
    fresh = CapSubstrate(None)
    assert _topup_with_cap(fresh) == 0 and len(fresh.submitted) == 1


def test_no_cap_is_always_allowed_whatever_the_deposit_has():
    chain = CapSubstrate(
        {"balance": 5, "daily_spend_cap": {"cap": 7_000_000_000, "bucket": 0}}
    )
    rc = topup.main(
        BASE + ["--from-tao", "0.5", "--wallet", "cold", "--execute"],
        wallet_factory=FakeWallet,
        substrate_factory=lambda: chain,
        ask=lambda _prompt: "0.5",
    )
    assert rc == 0 and len(chain.submitted) == 1
