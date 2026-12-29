"""`scripts/show_gamma_deposit.py`: read-only, no wallet, no key, nothing signed or sent.

Fakes only: no network is touched.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "show_gamma_deposit", ROOT / "scripts" / "show_gamma_deposit.py"
)
show = importlib.util.module_from_spec(spec)
spec.loader.exec_module(show)

HOTKEY = "5C4hrfjw9DjXZTzV3MwzrrAr9P1MJhSrvWGWqi1eSuyUpnhM"


class ReadOnlySubstrate:
    """Has only the read calls: any signing or sending method is simply absent, so using one would raise."""

    def __init__(self, deposit, genesis=None):
        self.deposit = deposit
        self.genesis = genesis or show._network().genesis_hash
        self.queries = []

    async def connect(self):
        return None

    async def block_hash(self, n):
        assert n == 0
        return self.genesis

    async def query(self, module, function, params):
        self.queries.append((module, function, list(params)))
        return self.deposit


def _run(deposit, capsys, **kw):
    chain = ReadOnlySubstrate(deposit, **kw)
    code = show.main(["--hotkey-address", HOTKEY], substrate_factory=lambda: chain)
    out = capsys.readouterr()
    return code, out.out, out.err, chain


def test_it_shows_the_deposit_in_gamma_and_how_many_submissions_it_covers(capsys):
    code, out, _err, chain = _run({"balance": 22_500_000_000}, capsys)
    assert code == 0
    assert "22.500000000 Gamma" in out and "covers         10 submissions" in out
    assert chain.queries == [("SubtensorModule", "GammaDeposits", [116, HOTKEY])]
    last = json.loads(out.strip().splitlines()[-1])
    assert last["deposit_units"] == 22_500_000_000
    assert last["covers_one_submission"] is True and last["cap_units"] is None


def test_a_deposit_below_one_submission_says_to_top_up(capsys):
    code, out, _err, _chain = _run({"balance": 2_249_999_999}, capsys)
    assert code == 0 and "covers         0 submissions" in out
    assert "scripts/topup_gamma.py" in out
    assert json.loads(out.strip().splitlines()[-1])["covers_one_submission"] is False


def test_no_deposit_at_all_reads_as_zero(capsys):
    code, out, _err, _chain = _run(None, capsys)
    assert code == 0 and "0.000000000 Gamma (no deposit found)" in out


def test_a_daily_cap_below_one_submission_is_flagged(capsys):
    deposit = {"balance": 5_000_000_000, "daily_spend_cap": {"cap": 1_000_000_000}}
    code, out, _err, _chain = _run(deposit, capsys)
    assert code == 0 and "1.000000000 Gamma/day" in out
    assert "below one submission" in out
    assert json.loads(out.strip().splitlines()[-1])["cap_units"] == 1_000_000_000


def test_another_chain_is_refused(capsys):
    code, out, err, _chain = _run({"balance": 1}, capsys, genesis="0x" + "00" * 32)
    assert code == 2 and out == "" and "not Finney" in err


def test_a_bad_address_is_refused_before_any_connection(capsys):
    def boom():
        raise AssertionError("no connection for a bad address")

    assert show.main(["--hotkey-address", "nope"], substrate_factory=boom) == 2
    assert "not a valid SS58" in capsys.readouterr().err


def test_the_hotkey_address_is_the_only_argument_and_it_is_required(capsys):
    try:
        show.main([], substrate_factory=lambda: SimpleNamespace())
    except SystemExit as exit_:
        assert exit_.code == 2
    else:
        raise AssertionError("a missing --hotkey-address must be refused")


def test_the_script_has_no_signing_sending_or_key_material():
    text = (ROOT / "scripts" / "show_gamma_deposit.py").read_text().lower()
    for word in (
        "mnemonic",
        "private_key",
        "getpass",
        "secret_seed",
        "unlock_coldkey",
        ".submit(",
        ".compose(",
        "keypair",
    ):
        assert word not in text, word
